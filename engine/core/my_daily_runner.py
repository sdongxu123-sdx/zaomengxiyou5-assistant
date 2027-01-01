"""我的日常：共享连接逐项执行、失败隔离与结果汇总。"""
import argparse
import json
import contextlib
from collections import deque
import sys
from datetime import datetime
from pathlib import Path
from my_daily_execution import TaskFlow, BatchFatal, TaskLocalStop, TaskRecoveryStop, check_manual_stop, manual_stop_requested, FATAL_EXIT, load_shops, run_tasks, classify_task_output


def run_selected(da, keys, tasks, jobs=(), *, login=None, report_dir=None, plan_errors=None):
    from my_daily_policy import configure
    from my_daily_catalog import BY_KEY, DEFINITIONS, log_task_name
    from activity_availability import disabled_reason, rebirth_task_window, availability_snapshot
    folder = Path(report_dir) if report_dir else Path(__file__).resolve().parent / 'my_daily_reports'
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (datetime.now().strftime('%Y%m%d_%H%M%S_%f') + '.json')
    base_labels = {r[1]: r[0] for r in tasks}
    def log_windows():
        # Presentation-only lookup should never prevent a task from reaching
        # its existing execution-time availability validation.
        try:return availability_snapshot()
        except Exception:return {}
    initial_windows = log_windows()
    labels = {key: log_task_name(key, base_labels.get(key,key), initial_windows) for key in keys}
    plan_errors = dict(plan_errors or {})
    job_map = {}
    for row in DEFINITIONS:
        matches = [job for job in jobs if job.get('kind') == row[2] and job.get('label') == row[1]]
        if len(matches) == 1:job_map[row[0]] = matches[0]
    original_login = da.login
    source_login = login or original_login
    guard = None
    bound_rid = None
    running_key = None
    reported_role_title = None
    identity = (str(da.UID), int(da.RECORD_INDEX))

    def save(report):
        payload = dict(report, uid=identity[0], slot=identity[1])
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')

    def shared_login(*args, **kwargs):
        nonlocal guard, bound_rid, reported_role_title
        check_manual_stop()
        if (str(da.UID), int(da.RECORD_INDEX)) != identity:
            raise BatchFatal('账号或存档设置发生变化')
        for attempt in range(2):
            if guard is None:
                shops = load_shops()
                try:
                    check_manual_stop()
                    raw, _ = source_login(*args, **kwargs)
                except (Exception, SystemExit) as exc:
                    raise BatchFatal('登录失败，未执行后续项目：' + str(exc)) from exc
                guard = TaskFlow(raw, shops, identity[0], recovery_enabled=True)
            try:
                reply = guard.request('connector.entryHandler.entry', {'index': identity[1], 'userAgent': guard.user_agent})
                if reply.get('error') or reply.get('code', 200) != 200 or not isinstance(reply.get('info'), dict):
                    raise RuntimeError('当前存档刷新失败')
                current_rid = reply['info'].get('_id') or reply['info'].get('rid')
                if bound_rid is not None and bound_rid != current_rid:
                    guard.halted = True
                    raise BatchFatal('重连后的实际存档发生变化')
                bound_rid = current_rid
                guard.checkpoint()
                try:
                    from lanyue_xianjing_runner import activity_title
                    title=activity_title(reply['info'])
                    if title!=reported_role_title:
                        print('__XIANJING_ACTIVITY_TITLE__'+title,flush=True)
                        reported_role_title=title
                    if running_key=='RUN_XIANJING_CLAIM':
                        labels[running_key]=title
                        print('[我的日常] 执行：'+title,flush=True)
                except Exception:pass
                return guard, reply['info']
            except BatchFatal:
                raise
            except Exception:
                if guard.halted or attempt:
                    raise
                guard.close()
                guard = None
                print('[我的日常] 只读刷新失败，重连一次；不重发变更或结算请求。', flush=True)

    class TaskOutput:
        def __init__(self, stream):
            self.stream = stream
            self.tail = ''
            self.pending = ''
            self.failure_lines=deque(maxlen=24)
            self.skip_lines=deque(maxlen=24)
        def write(self, value):
            self.tail = (self.tail + value)[-16384:]
            parts=(self.pending+value).split('\n');self.pending=parts.pop()[-16384:]
            for line in parts:
                msg=line.strip()
                if not msg or msg.startswith('__'):continue
                decision=classify_task_output(msg,0)
                if decision['status']=='skipped':self.skip_lines.append(msg)
                elif decision['message']!='未检测到可核实的执行或跳过结果，请检查本项条件与日志。':self.failure_lines.append(msg)
            return self.stream.write(value)
        def classification_text(self):
            return '\n'.join([*self.skip_lines,*self.failure_lines,self.tail])
        def flush(self):
            return self.stream.flush()
        def __getattr__(self, name):
            return getattr(self.stream, name)

    def execute(key):
        nonlocal guard, running_key
        running_key=key
        check_manual_stop()
        labels[key] = log_task_name(key, base_labels.get(key,key), log_windows())
        if key in plan_errors or (key in BY_KEY and key not in job_map):
            reason = plan_errors.get(key, '原页面未设置或未确认当前存档的目标')
            print('[我的日常] 设置不足，跳过本项：' + labels.get(key,key) + '：' + reason, flush=True)
            return {'status':'skipped','message':reason}
        reason = (rebirth_task_window().get("reason","")
                  if key=="RUN_REBIRTH_TRIAL" else disabled_reason(key))
        if reason:
            print('[我的日常] 跳过：' + reason, flush=True)
            return {'status': 'skipped', 'message': reason}
        configure(da, [key], tasks)
        da.MAIN_CUSTOM_MID = 0
        da.MAIN_CUSTOM_TIMES = 0
        da.MY_DAILY_FUN_JOBS = [job_map[key]] if key in job_map else []
        da.RUN_MY_DAILY_FUN = bool(da.MY_DAILY_FUN_JOBS)
        if guard is not None:
            guard.begin_task()
        if key!='RUN_XIANJING_CLAIM':print('[我的日常] 执行：' + labels.get(key, key), flush=True)
        output = TaskOutput(sys.stdout)
        try:
            with contextlib.redirect_stdout(output):
                da.main()
        except BatchFatal:
            raise
        except Exception as exc:
            if guard is None or guard.batch_halted:
                raise
            if not guard.halted:
                if not guard.write_attempts:raise
                try:guard.deny_recover('本项运行异常：'+str(exc))
                except TaskRecoveryStop:pass
        # Legacy _step wrappers can log an exception without propagating it.
        # A failed task after a write may leave a partially opened game session.
        # Never take the next task on that session; use the same checkpoint
        # recovery as an explicit adapter error, without resubmitting.
        if guard is not None and not guard.halted and guard.write_attempts:
            provisional=classify_task_output(output.classification_text(),guard.writes,guard.errors,guard.skips)
            if provisional['status']=='failed':
                try:guard.deny_recover(provisional['message'])
                except TaskRecoveryStop:pass
        if guard is not None and guard.batch_halted:
            raise BatchFatal(guard.halt_reason or '请求未确认或触发付费保护')
        if guard is not None and guard.recover_required:
            reason=guard.halt_reason or '本项回包未确认'
            checkpoint=guard.wallet_checkpoint
            print('[我的日常] '+labels.get(key,key)+'：停止本项，不重发；重新连接只读核对存档和余额。',flush=True)
            try:guard.close()
            except Exception:pass
            guard=None
            try:
                fresh,_=shared_login()
                after=fresh.wallet_checkpoint
                if checkpoint is None or after is None or any(a<b for a,b in zip(after,checkpoint)):
                    raise BatchFatal('重连后点券或元宝扣减或无法确认，停止整批')
            except Exception as exc:
                raise BatchFatal('无法安全恢复后续任务：'+str(exc)) from exc
            print('[我的日常] 已核对原账号/存档与点券元宝无扣减；保留本项失败记录，继续后续任务。',flush=True)
            return {'status':'failed','message':reason+'；已重新核对存档及余额，未重发，后续任务继续'}
        if guard is not None and guard.halted:
            reason=guard.halt_reason or '本项保护条件未满足'
            status=guard.local_status
            # Discard the stopped task's connection; a subsequent task must
            # perform a fresh login and confirm the same account/save identity.
            try:guard.close()
            except Exception:pass
            guard=None
            return {'status':status,'message':reason}
        return classify_task_output(output.classification_text(),guard.writes if guard is not None else 0,
                                    guard.errors if guard is not None else (),
                                    guard.skips if guard is not None else ())

    da.login = shared_login
    try:
        report = run_tasks(keys, execute, halted=lambda: guard is not None and guard.batch_halted, save=save)
        counts = {name: sum(r['status'] == name for r in report['tasks']) for name in ('complete', 'skipped', 'failed', 'fatal', 'stopped')}
        print('[我的日常汇总] 成功{complete}、跳过{skipped}、失败{failed}、中止{fatal}、手动停止{stopped}；未执行{n}项。记录：{path}'.format(**counts, n=len(report['unexecuted']), path=path), flush=True)
        problems = [r for r in report['tasks'] if r['status'] in ('failed', 'fatal', 'stopped')]
        if problems or report['unexecuted']:
            print('[我的日常] 以下项目未完成，请补提交后再运行：', flush=True)
            for row in problems:
                print('  - %s（%s）：%s' % (labels.get(row.get('key'), row.get('key')), {'failed':'失败','fatal':'中止','stopped':'已停止'}[row['status']], row.get('message') or '无详细信息'), flush=True)
            for key in report['unexecuted']:
                print('  - %s（未执行）：%s' % (labels.get(key, key), '手动停止后未执行' if manual_stop_requested() else '上一项中止后未执行'), flush=True)
        else:
            print('[我的日常] 所有项目已完成或正常跳过，无需补提交。', flush=True)
        return report
    finally:
        da.login = original_login
        if guard is not None:
            guard.close()


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--tasks', required=True)
    p.add_argument('--fun-plan')
    a = p.parse_args()
    import daily_auto as da
    from gui import TASKS
    from my_daily_catalog import catalog, prepare_plan
    from my_daily_policy import configure
    keys = json.loads(a.tasks)
    if not isinstance(keys, list) or not all(isinstance(k, str) for k in keys):
        raise ValueError('任务列表无效')
    tasks = catalog(TASKS)
    jobs, errors = prepare_plan(set(keys), json.loads(a.fun_plan) if a.fun_plan else None, da.UID, da.RECORD_INDEX)
    configure(da, keys, tasks)
    report = run_selected(da, keys, tasks, jobs, plan_errors=errors)
    return FATAL_EXIT if report['status'] == 'stopped' else (1 if report['status'] == 'complete_with_failures' else 0)

if __name__ == '__main__':
    raise SystemExit(main())
