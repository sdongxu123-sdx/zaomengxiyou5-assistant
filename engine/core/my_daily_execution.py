"""日常逐项执行：普通失败继续，未知消耗与账号变化停止。"""
import json
import os
import re
from my_daily_policy import FreeDailyFlow, is_readonly_route

FATAL_EXIT = 20
PREPARE = ('RUN_FLUSHOU', 'RUN_GROWTH_BUFF', 'RUN_WEEKEND_BUFF', 'RUN_GROWTH_ACCEPTALL', 'RUN_ACCEPT_DAILY_TASKS')
FINISH = ('RUN_CELEBRATION', 'RUN_WEEKEND_ONLINE', 'RUN_WHITE_DRAGON',
          'RUN_CELEBRATION_ONLINE', 'RUN_PERMANENT_FASHION', 'RUN_FASHION_ONLINE',
          'RUN_RELIC_TREASURE', 'RUN_XIANJING_CLAIM', 'RUN_LIVENESS')  # 遗迹在其他任务后，活跃领奖仍最后；在线时长类置底（15/20分钟），活跃奖励仍最后领取

UNKNOWN_RESULT = ('无法确认','无法核对','无法读取','缺少','缺失','格式异常','格式不明','格式无效',
    '格式畸形','字段异常','配置无效','设置无效','不在支持列表','尚未核对','尚未确认',
    '未确认','未核实','未返回','未能确认','读取失败','查询失败','刷新失败','不一致','异常','不明','未取得确认')
EXPECTED_SKIP = ('未完成','没有完成','已完成','已领取','已经领取','已领过','已全部领取','今天已领过',
    '领取奖励已领取','任务已接受','已接取','次数已用尽','次数已用完','次数用完','次数用尽',
    '免费已用完','免费次数已满','次数已满','次数不足','次数超',
    '已用尽','已达上限','达到上限','已达每日贡献次数上限','已达限购','尚未通关','前置关卡未通关',
    '未解锁','不满足条件','条件不足','条件未满足','等级不足','未达标','未到领奖','未到开放',
    '任务不存在','不存在该任务','没有该任务','未接受','未接取','不能接取','未开启','暂未开放',
    '未开放','已结束','尚未报名','未设置阵容','阵容未设置','没有VIP等级','当前没有徒弟','当前没有师父',
    '没有可领','没有可领取','没有到期','没有可用','今日已签到','今日已授课','当前已是至尊等级',
    '灵魂不足','材料不足','丹引不足','玉珠不足','活跃点数不足','战力不足',
    '需各预留','预留1个','预留一个','格子数必须大于','daily_limit',
    '没有符合条件的已通关候选关','没有已通关且仍有免费次数的关','没有可安全领取',
    '没有可免费翻牌的机会','没有可安全喂养的目标','炉仍在冷却','没有可安全完成的炼丹任务',
    '没有可安全推进或领取的任务','没有选中且到期、空位足够的采集档位',
    '本存档未参与上期','当前没有待接取的免费 PvE 任务','当前六关已完成','免费重置已用尽',
    '未设置出战幻兽','已达角色等级上限','没有到期可领取','没有可领取的采集奖励',
    '当前没有可安全领取、派遣或免费刷新的项目','当前未下发在线任务','所选档位未下发','阵容为空','层段未解锁','已有中途进度','未在最高纪录起点','免费次数或执行上限已用尽',
    '速通能量不足','扫荡能量不足','星级或战力不足','已有报名记录','已在榜单中','当前不在参考报名时段',
    '尚无服务器通关记录','没有已通关的官方关卡记录','所选关没有通关记录','所选关尚未首通',
    '没有空闲宠物','本周已买满','当前存档未开放','没有新版登录有礼进度','本存档无可领取的上期期次',
    '没有符合条件的公开迷宫','当前没有可领取的迷宫任务奖励','没有可用的推荐对手')

# User must clear inventory before these tasks can resume; do not hide them among normal exhausted-quota skips.
ACTION_REQUIRED = ('背包已满','背包空间不足','背包容量不足','背包不足','仓库已满','腾出至少','背包空位不足','奖励背包空间不足','背包空间不够','背包对应栏格不足','背包对应栏空位不足','背包格不足','普通栏空位不足','普通背包空位不足','没有足够预留格','没有可用的背包格','仓库空间不足','仓库容量不足')

# These exact lines are emitted by the corresponding runners only after
# reading the official quota and the actual current count.  Validate the
# numerator as well: a generic 'skip' or an unconfirmed count is not evidence.
_QUOTA_SKIP_PATTERNS = (
    (re.compile(r"(?:\[真实\] )?\[聚灵池\] VIP[0-9]+免费次数([0-9]+)/([0-9]+)，跳过（不消耗聚灵石或点券）"), True),
    (re.compile(r"(?:\[真实\] )?\[凶兽入侵\] 今日已夺回([0-9]+)/([0-9]+)，已达每日上限，跳过"), False),
    (re.compile(r"(?:\[真实\] )?\[(?:GM切磋|天树王|邪·白龙|邪·八戒|邪·唐僧|邪·龙女|邪·悟空|邪·瑶瑶|邪·二郎神|邪·沙僧|魔龙|挑战GM|圣诞魔人)\] 今日共享免费次数已用([0-9]+)/([0-9]+)，跳过(?:，不购买)?"), False),
)


def is_expected_skip(message):
    msg=str(message).strip()
    if any(marker in msg for marker in UNKNOWN_RESULT + ACTION_REQUIRED):
        return False
    # The runner emits this only after verifying the server weekly reward ledger.
    if re.fullmatch(r"(?:\[真实\] )?\[星斗幻境\] 本周已领满，跳过挑战和重置", msg):
        return True
    # Advanced elite requires a verified first-clear record before repetition.
    if re.fullmatch(r"(?:\[真实\] )?\[绝煞\]\s*绝煞尚未首通，跳过(?:；请先在一键绝煞中核对首通记录)?", msg):
        return True
    # An explicit Manhuang choice may be valid but not yet cleared. This
    # exact runner message follows a validated save read; never treat a
    # generic missing/unknown record or an arbitrary "skip" as success.
    if re.fullmatch(r"(?:\[真实\] )?\[(?:上古)?蛮荒·单人版\] 所选关卡“[^”\r\n]+”尚无通关记录，未开局；请先在(?:游戏内通关|「一键刷图 → 副本首通」完成对应首通或在游戏内通关)，不自动切换其他关卡", msg):
        return True
    for pattern, zero_allowed in _QUOTA_SKIP_PATTERNS:
        match=pattern.fullmatch(msg)
        if match:
            used,limit=map(int,match.groups())
            return used>=limit and (zero_allowed or limit>0)
    return any(marker in msg for marker in EXPECTED_SKIP)

def classify_task_output(output, writes, errors=(), skips=()):
    if errors:
        return {'status':'failed','message':'；'.join(dict.fromkeys(map(str,errors)))[:400]}
    failures=('操作异常','执行失败','异常停止','异常跳过','已停止本轮日常','本项停止',
              '入场失败','结算失败','未成功','未能完成','未能确认','失败：','失败:','无法确认','无法核对','未返回','缺少','缺失','格式异常','配置无效','设置无效','不在支持列表') + ACTION_REQUIRED
    failures += ('结果未确认','回包未确认','核对不一致','字段不一致','校验失败','核对失败','读取失败','查询失败','刷新失败','身份变化','计数异常')
    reasons=[]
    expected=[]
    for line in str(output).splitlines():
        msg=line.strip()
        if not msg or msg.startswith('__') or msg.startswith('[我的日常] 只读刷新失败，重连一次；'):continue
        if is_expected_skip(msg):
            if msg not in expected:expected.append(msg)
        elif any(marker in msg for marker in failures) and msg not in reasons:
            reasons.append(msg)
    if reasons:
        return {'status':'failed','message':'；'.join(reasons[-3:])[:400]}
    if writes:
        return {'status':'complete','message':''}
    actual=list(dict.fromkeys([*map(str,skips),*expected]))
    if actual:
        return {'status':'skipped','message':'；'.join(actual[-3:])[:400]}
    return {'status':'failed','message':'未检测到可核实的执行或跳过结果，请检查本项条件与日志。'}


class BatchFatal(RuntimeError):
    pass

class ManualStop(BaseException):
    """Unwind legacy catch-all Exception handlers to the batch boundary.

    No new request may be sent after a manual stop; a request already sent
    can still have taken effect and is never automatically replayed.
    """


def manual_stop_requested():
    return os.path.isfile(os.environ.get("LANYUE_STOP_FILE", ""))


def check_play_session():
    from pypomelo import session_guard
    try:
        session_guard.check()
    except session_guard.SessionInvalidated as exc:
        raise BatchFatal(str(exc)) from None

def check_manual_stop():
    if manual_stop_requested():
        raise ManualStop("已手动停止本项；已发送请求不会撤销，请核对游戏进度后再执行。")


class TaskLocalStop(RuntimeError):
    pass

class TaskRecoveryStop(TaskLocalStop):
    """This task stopped; before the next task a fresh read-only connection must verify its checkpoint."""


def ordered_tasks(keys):
    keys = list(dict.fromkeys(keys))
    pinned = set(PREPARE + FINISH)
    return ([k for k in PREPARE if k in keys]
            + [k for k in keys if k not in pinned]
            + [k for k in FINISH if k in keys])


def load_shops():
    from game_version import feature_config_path
    return json.loads(feature_config_path('Shop').read_text(encoding='utf-8-sig'))


class TaskFlow(FreeDailyFlow):
    def __init__(self, flow, shops, uid, *, recovery_enabled=False):
        super().__init__(flow, shops)
        self.recovery_enabled = recovery_enabled
        self.uid = str(uid)
        self.rid = None
        self.begin_task()

    @property
    def batch_halted(self):
        return self.halted and self.halt_scope not in ('task','recover')

    @property
    def recover_required(self):
        return self.halted and self.halt_scope == 'recover'

    @staticmethod
    def wallet_values(reply):
        user=reply.get('user') if isinstance(reply,dict) and reply.get('code',200)==200 and not reply.get('error') else None
        if not isinstance(user,dict):return None
        fields=tuple(user.get(key) for key in ('ticket','yuanbao'))
        return fields if all(type(x) is int and x>=0 for x in fields) else None

    def checkpoint(self):
        # Best-effort read-only checkpoint, never a game write. A missing
        # checkpoint leaves the original fail-closed behavior in place.
        if not self.recovery_enabled or self.checkpoint_attempted:return self.wallet_checkpoint
        self.checkpoint_attempted=True
        ne,ns=len(self.errors),len(self.skips)
        try:
            values=self.wallet_values(self.request('connector.roleHandler.getUserInfo',{}))
            if values is not None:self.wallet_checkpoint=values
        except BatchFatal:raise
        except Exception:pass
        finally:
            del self.errors[ne:];del self.skips[ns:]
        return self.wallet_checkpoint

    def begin_task(self):
        if getattr(self,'halt_scope',None)=='recover':
            raise BatchFatal('上一项恢复尚未完成')
        if getattr(self,'halt_scope',None)=='task':
            self.halted=False
        self.halt_scope = 'batch' if self.halted else None
        self.halt_reason = ''
        self.errors = []
        self.skips = []
        self.writes = 0
        self.write_attempts = 0
        self.local_status = 'failed'
        self.wallet_checkpoint = None
        self.checkpoint_attempted = False

    def before_transport(self,readonly):
        check_play_session()
        check_manual_stop()  # Last boundary before an actual game request.
        if not readonly:self.write_attempts += 1

    def deny_task(self,message, *, status="failed"):
        # A verified task-local condition may stop this task without
        # authorizing any more requests inside it.
        if self.batch_halted:
            raise BatchFatal(self.halt_reason or str(message))
        if self.recover_required:
            raise TaskRecoveryStop(self.halt_reason or str(message))
        self.halt_scope='task'
        self.local_status=status
        self.halt_reason=str(message)
        self.halted=True
        raise TaskLocalStop('[我的日常] '+str(message)+'；已停止本项请求')

    def deny_preflight(self,message):
        self.deny_task(message)

    def deny_global(self,message):
        self.halt_scope='batch'
        self.halt_reason=str(message)
        self.halted=True
        raise BatchFatal('[我的日常] '+str(message)+'；已停止整批请求')

    def deny_recover(self,message):
        # No replay: discard this connection and resume only after a fresh
        # entry verifies the same save and its paid-currency checkpoint.
        if self.batch_halted or not self.recovery_enabled or self.wallet_checkpoint is None or not self.rid:
            self.deny_global(message)
        self.halt_scope='recover'
        self.halt_reason=str(message)
        self.halted=True
        raise TaskRecoveryStop('[我的日常] '+str(message)+'；已停止本项请求，待重新核对存档和余额')

    def deny(self,message):
        if self.batch_halted:
            self.deny_global(self.halt_reason or message)
        if self.recover_required:
            raise TaskRecoveryStop(self.halt_reason or str(message))
        if self.write_attempts:
            self.deny_recover(message)
        self.deny_task(message)

    def disconnect(self):
        # daily_auto.main每项都会断开；真正关闭由批量执行器统一负责。
        pass

    def close(self):
        self.flow.disconnect()

    def request(self, route, params=None, *args, **kwargs):
        check_play_session()
        check_manual_stop()
        readonly = is_readonly_route(route)
        if self.halted:
            if self.batch_halted:raise BatchFatal((self.halt_reason or '上一请求未确认，停止整批')+'；禁止继续请求')
            if self.recover_required:raise TaskRecoveryStop((self.halt_reason or '本项待重新核对')+'；禁止继续请求')
            raise TaskLocalStop(self.halt_reason or '本项已停止，禁止继续请求')
        try:
            reply = super().request(route, params, *args, **kwargs)
        except (TaskLocalStop,BatchFatal):
            raise
        except Exception as exc:
            if self.halted:
                # Raw write response was lost. Do not replay it, but a new
                # authenticated read-only checkpoint can isolate this task.
                self.halted=False
                self.deny_recover('本项请求返回中断：'+str(exc))
            self.errors.append(str(exc))
            raise
        if not isinstance(reply, dict):
            if not readonly:
                self.deny_recover('变更请求返回格式不明：' + route)
            self.errors.append('查询回包无效：' + route)
            raise RuntimeError('查询回包无效：' + route)
        # Official game response 502 is secondary-password rejection, not HTTP 502.
        if not readonly and reply.get('code') in (502, '502'):
            if all(reply.get(field) in (None, []) for field in ('consume','give','drops')):
                self.deny_task('游戏二级密码校验失败（502），本项已停止；请核对游戏与配置中的密码，本次不重发')
            self.deny_recover('游戏二级密码失败（502）且回包包含变更字段，需先核对；本次不重发')
        if reply.get('error') or reply.get('code', 200) not in (None, 200):
            message = str(reply.get('error') or reply.get('code'))
            (self.skips if is_expected_skip(message) else self.errors).append(message)
            # A definitive rejection of the very first change is local for ALL
            # daily entries. No earlier mutation is awaiting reconciliation;
            # paid/malformed consumption and transport loss are handled above.
            # Do not apply this rule to a partial run or a generic server error.
            error=reply.get('error')
            if (not readonly and self.write_attempts==1 and self.writes==0
                    and type(reply.get('code')) is int and 400<=reply['code']<500
                    and isinstance(error,str)
                    and all(reply.get(field) in (None,[]) for field in ('consume','give','drops'))):
                error=error.strip().rstrip('！!。')
                if re.fullmatch(r'(?:普通|普通物品|物品|消耗品|道具|装备|灵符|宠物)?背包(?:空间不足|空位不足|容量不足|已满|不足)|仓库已满',error):
                    self.deny_task('服务端明确拒绝：'+error+'；请清理后单独执行，不重试')
                if error in ('daily_limit','次数已用尽','次数已用完','免费次数已用完','免费次数已用尽','今日次数已用完','今日免费次数已用完'):
                    self.deny_task('服务端明确拒绝：'+error+'；本次无可用次数',status='skipped')
        elif not readonly:
            self.writes += 1
        if route == 'connector.entryHandler.entry' and not reply.get('error') and reply.get('code', 200) == 200:
            info = reply.get('info') or {}
            rid = info.get('_id') or info.get('rid')
            if str(info.get('uid')) != self.uid or not rid or (self.rid is not None and self.rid != rid):
                self.deny_global('账号或实际存档已变化')
            self.rid = rid
        if route=='connector.roleHandler.getUserInfo' and self.wallet_checkpoint is not None:
            values=self.wallet_values(reply)
            if values is not None:
                if any(a<b for a,b in zip(values,self.wallet_checkpoint)):
                    self.deny_global('检测到点券或元宝扣减，停止整批并请核对')
                self.wallet_checkpoint=values
        return reply


def run_tasks(keys, execute, *, halted=lambda: False, save=lambda report: None, log=print):
    report = {'status': 'running', 'tasks': [], 'unexecuted': []}
    keys = ordered_tasks(keys)
    stop_file=os.environ.get("LANYUE_STOP_FILE","")
    if stop_file:
        from pathlib import Path
        Path(stop_file).with_name("stop.ready").touch()
    for index, key in enumerate(keys):
        if manual_stop_requested():
            report.update(status="stopped",unexecuted=keys[index:])
            save(report)
            return report
        row = {'key': key, 'status': 'running'}
        report['tasks'].append(row)
        save(report)
        try:
            check_play_session()
            if halted():
                raise BatchFatal('上一操作结果不明，停止后续项目')
            result = execute(key) or {}
            check_play_session()
            if halted():
                raise BatchFatal('本项存在未确认请求或付费拦截')
            row.update(result)
            row.setdefault('message', '')
            if row['status'] == 'running':
                row['status'] = 'complete'
        except ManualStop as exc:
            row.update(status='stopped', message=str(exc))
            report.update(status='stopped', unexecuted=keys[index + 1:])
            log('[我的日常] ' + str(exc))
            save(report)
            return report
        except BatchFatal as exc:
            row.update(status='fatal', message=str(exc))
            report.update(status='stopped', unexecuted=keys[index + 1:])
            log('[我的日常] 必须停止：' + str(exc))
            save(report)
            return report
        except Exception as exc:
            # Attribute a revoked game connection to the current task.
            revoked=False
            try: check_play_session()
            except BatchFatal as invalid: revoked=True;exc=invalid
            # Attribute an actual fatal condition to the task that caused it,
            # not to the next task which was never attempted.
            if revoked or halted():
                row.update(status='fatal',message=str(exc))
                report.update(status='stopped',unexecuted=keys[index+1:])
                log('[我的日常] 必须停止：'+str(exc))
                save(report)
                return report
            row.update(status='failed', message=str(exc))
            log('[我的日常] 本项失败，继续后续：' + key + '：' + str(exc))
        save(report)
        if manual_stop_requested():
            report.update(status='stopped', unexecuted=keys[index + 1:])
            save(report)
            return report
    report['status'] = 'complete_with_failures' if any(r['status'] == 'failed' for r in report['tasks']) else 'complete'
    save(report)
    return report
