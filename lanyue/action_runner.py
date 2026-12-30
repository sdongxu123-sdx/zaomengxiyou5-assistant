"""隔离的受控领奖子进程入口。

由 ``ControlledActionRunner`` 启动。这里复用原工具箱的登录与领奖函数，
在它们之间放置一个只允许“核对余额”和“提交一次领奖”的请求边界。
原脚本的标准输出只作为脱敏日志；协议事件只包含阶段、状态与白名单字段。
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


class _Session:
    def __init__(self, raw_out):
        self.raw_out = raw_out
        self.serial = 0

    def emit(self, payload):
        self.serial += 1
        line = "@@LANYUE_ACTION@@" + json.dumps(
            {"seq": self.serial, **payload}, ensure_ascii=False, separators=(",", ":")
        ) + "\n"
        self.raw_out.write(line)
        self.raw_out.flush()


class _ProtocolWriter:
    """Capture original print/stderr output as sanitized log events."""

    def __init__(self, session, redact):
        self.session = session
        self.redact = redact
        self.buffer = ""
        self.encoding = "utf-8"
        self.errors = "replace"

    def write(self, value):
        text = value if isinstance(value, str) else str(value)
        self.buffer += text
        while "\n" in self.buffer:
            line, self.buffer = self.buffer.split("\n", 1)
            self._line(line)
        if len(self.buffer) > 8000:
            self._line(self.buffer)
            self.buffer = ""
        return len(text)

    def flush(self):
        if self.buffer.strip():
            self._line(self.buffer)
        self.buffer = ""

    def isatty(self):
        return False

    def _line(self, value):
        try:
            clean = self.redact(value, 1800).strip()
        except Exception:
            clean = "原脚本输出了一行内容，已省略。"
        if clean:
            self.session.emit({"type": "log", "text": clean})

    def __getattr__(self, name):
        return getattr(self.session.raw_out, name)


def _plain_reward(reward):
    if not isinstance(reward, dict):
        return None
    name = str(reward.get("name") or "")[:20]
    count = reward.get("count")
    if not name or isinstance(count, bool) or not isinstance(count, int) or count <= 0:
        return None
    return {"name": name, "count": count}


def _plain_progress(state):
    if not isinstance(state, dict):
        return None
    day, total = state.get("day"), state.get("total")
    if any(isinstance(v, bool) or not isinstance(v, int) or v < 0 for v in (day, total)):
        return None
    if day > total or total <= 0:
        return None
    last = state.get("last_date")
    return {
        "day": day,
        "total": total,
        "last_date": str(last)[:10] if isinstance(last, str) else None,
        "next_reward": _plain_reward(state.get("next_reward")),
    }


def _emit_result(session, result):
    if not isinstance(result, dict):
        raise ValueError("原脚本没有返回可识别的领奖结果")
    before = _plain_progress(result.get("before"))
    if before is None:
        raise ValueError("原脚本的领取前记录格式异常")
    if result.get("skipped"):
        facts = [
            {"label": "今日进度", "value": f"第 {before['day']} / {before['total']} 天"},
        ]
        session.emit({
            "type": "result", "status": "skipped",
            "summary": "今日已领取或奖励已全部领完，本次未提交领奖请求。",
            "facts": facts, "rows": [],
            "note": "原脚本判断当前记录不允许再次领取，已直接返回；没有发送领奖请求。",
        })
        return
    after = _plain_progress(result.get("after"))
    reward = _plain_reward(result.get("reward"))
    actual = result.get("actual")
    if after is None or reward is None or isinstance(actual, bool) or not isinstance(actual, int):
        raise ValueError("领奖回执字段不完整，无法确认到账")
    if actual <= 0 or actual > 1000000:
        raise ValueError("实际到账数量异常，需人工核对")
    session.emit({
        "type": "result", "status": "done",
        "summary": f"第 {after['day']} / {after['total']} 天奖励已到账：{reward['name']} +{actual}",
        "facts": [
            {"label": "领取后天数", "value": f"第 {after['day']} / {after['total']} 天"},
            {"label": "本次奖励", "value": f"{reward['name']} ×{actual}"},
            {"label": "钱包复核", "value": "点券与元宝变动符合预期"},
        ],
        "rows": [],
        "note": "原脚本已确认天数推进、实际到账与点券/元宝变动。仅提交一次，结果来自原脚本复核。",
    })


def _plain_period_key(value):
    """Only expose an ordinary server period id in a result caption."""
    if not isinstance(value, str) or not 1 <= len(value) <= 40:
        return None
    allowed = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-")
    return value if all(char in allowed for char in value) else None


def _wish_preview(value):
    """Validate the original status preview without emitting positions or ids."""
    if not isinstance(value, dict) or not value:
        return None
    counts = {"reward": 0, "bak": 0}
    for marker in value.values():
        if not isinstance(marker, (tuple, list)) or len(marker) != 2 or marker[0] not in counts:
            return None
        counts[marker[0]] += 1
    return {"slots": len(value), **counts}


def _emit_rebirth_done(session, before, after, layer, rid):
    session.emit({
        "type": "result", "status": "done",
        "summary": f"已确认领取轮回试炼第 {layer} 层阶段奖励（1 份）。",
        "facts": [
            {"label": "服务器层数", "value": f"领取前 {before['cur']} 层 → 领取后 {after['cur']} 层"},
            {"label": "本次核对阶段", "value": f"第 {layer} 层"},
            {"label": "奖励标记", "value": "可领取 → 已领取"},
            {"label": "钱包复核", "value": "点券与元宝未发生变动"},
        ],
        "rows": [],
        "note": "服务器奖励标记与钱包回读通过：仅提交这一层的领取请求，不创建挑战、不提交战斗、不批量领取。",
    })


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    raw_out = sys.stdout
    session = _Session(raw_out)
    project_root = Path(__file__).resolve().parent.parent
    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))
    from lanyue.engine import redact_text

    writer = _ProtocolWriter(session, redact_text)
    sys.stdout = writer
    sys.stderr = writer
    flow = None
    proxy = None
    try:
        if len(args) != 1:
            session.emit({"type": "error", "message": "受控领奖缺少运行请求。"})
            return 2
        request_path = Path(args[0]).resolve()
        request = json.loads(request_path.read_text(encoding="utf-8"))
        action_id = request.get("action_id")
        if action_id not in ("old_login_reward", "rebirth_reward", "wish_prev_reward","rebirth_vote"):
            raise ValueError("未知的受控领奖动作。")
        runtime_dir = Path(request["runtime_dir"]).resolve()
        app_dir = Path(request["app_dir"]).resolve()
        deps_dir = Path(os.environ.get("LANYUE_DEPS_DIR", str(project_root / ".deps"))).resolve()
        if not runtime_dir.is_dir() or not app_dir.is_dir() or not deps_dir.is_dir():
            raise RuntimeError("隔离运行目录、内置组件或依赖目录不完整。")
        if (app_dir / "account.enc").exists():
            raise RuntimeError("检测到加密账号；本版受控领奖不读取密码输入。")
        account = json.loads((app_dir / "account.local.json").read_text(encoding="utf-8-sig"))
        if not isinstance(account, dict) or not account.get("uid"):
            raise ValueError("本机账号或存档槽位无效。")
        slot = int(account.get("record_index", 0))
        if not 0 <= slot <= 7:
            raise ValueError("本机账号或存档槽位无效。")

        for entry in (str(app_dir), str(deps_dir), str(project_root), str(runtime_dir)):
            while entry in sys.path:
                sys.path.remove(entry)
        sys.path[:0] = [str(runtime_dir), str(project_root), str(deps_dir), str(app_dir)]
        os.chdir(runtime_dir)
        import teacher_trial as trial_module

        if action_id=="rebirth_vote":
            import lanyue_rebirth_vote as voting
            import lanyue_rebirth_policy as policy_module
            vote=request.get("vote")
            if not isinstance(vote,dict) or vote.get("slot")!=slot:
                raise RuntimeError("投票确认的存档槽位已变化")
            policy=policy_module.load_policy()
            session.emit({"type":"stage","stage":"connecting","text":"正在连接账号，核对投票资格。"})
            flow,initial=trial_module.connect(account,slot)
            before=trial_module.enter(flow,slot)
            uid=before.get("uid");role=before.get("_id") or before.get("rid")
            if not uid or initial.get("uid")!=uid:
                raise RuntimeError("存档身份无法确认")
            def refresh():
                fresh=trial_module.enter(flow,slot)
                if fresh.get("uid")!=uid or (fresh.get("_id") or fresh.get("rid"))!=role:
                    raise RuntimeError("存档身份变化，请核对")
                return fresh
            session.emit({"type":"stage","stage":"checking","text":"正在核对官方候选、活动期次及已投票标记。"})
            result=voting.submit(flow,before,refresh,policy,vote.get("selection"),vote.get("fingerprint"),vote.get("period"),
                on_boundary=lambda:session.emit({"type":"stage","stage":"submitting","text":"只提交一次用户确认的投票。"}),
                on_verify=lambda:session.emit({"type":"stage","stage":"verifying","text":"已收到投票回执，正在重新读取投票状态。"}))
            writer.flush()
            session.emit({"type":"result","status":"done","summary":"下期妖王投票已确认提交。",
                         "facts":[{"label":"已投候选","value":"、".join(result["names"][i] for i in vote["selection"])}],
                         "rows":[],"note":"已回读已投票标记与票数；不重复投票。"})
            return 0

        if action_id == "old_login_reward":
            import old_login_reward as reward_module

            session.emit({"type": "stage", "stage": "connecting", "text": "正在连接内置引擎账号，准备读取领奖前状态。"})
            flow, info = trial_module.connect(account, slot)
            if not isinstance(info, dict):
                raise RuntimeError("登录后没有取得角色资料。")

            class FlowBoundary:
                """Only wallet reads and one audited reward submission may pass."""

                def __init__(self, raw_flow):
                    self.raw_flow = raw_flow
                    self.target_calls = 0

                def request(self, route, payload):
                    if route == "connector.roleHandler.getUserInfo" and payload == {}:
                        return self.raw_flow.request(route, payload)
                    if route == reward_module.ROUTE and payload == {}:
                        if self.target_calls:
                            raise RuntimeError("受控边界拒绝第二次领奖提交，未重发。")
                        self.target_calls += 1
                        # This is the last point before the server may change state.
                        session.emit({"type": "stage", "stage": "submitting", "text": "已到达提交边界：只发送一次五日登录领奖请求。"})
                        reply = self.raw_flow.request(route, payload)
                        session.emit({"type": "stage", "stage": "verifying", "text": "领奖请求已有回包，正在核对天数、实际到账与钱包。"})
                        return reply
                    raise RuntimeError("受控边界拒绝了未审计的请求路由。")

            proxy = FlowBoundary(flow)
            session.emit({"type": "stage", "stage": "checking", "text": "正在核对今日领取记录、奖励档位与点券元宝余额。"})
            result = reward_module.execute(
                proxy, info, claim=True, refresh=lambda: trial_module.enter(flow, slot)
            )
            writer.flush()
            _emit_result(session, result)
            return 0

        if action_id == "wish_prev_reward":
            import rebirth_trial as wallet_module
            import wish_pool_api as wish_api
            import wish_pool_run as wish_module

            session.emit({"type": "stage", "stage": "connecting", "text": "正在连接内置引擎账号，准备读取上期许愿记录。"})
            flow, initial_info = trial_module.connect(account, slot)
            if not isinstance(initial_info, dict):
                raise RuntimeError("登录后没有取得角色资料。")

            class WishBoundary:
                """Allow wish reads, wallet reads, and exactly one previous reward."""

                def __init__(self, raw_flow):
                    self.raw_flow = raw_flow
                    self.target_calls = 0

                def request(self, route, payload):
                    if route in ("connector.roleHandler.getUserInfo", wish_api.ROUTE_GET_INFO) and payload == {}:
                        return self.raw_flow.request(route, payload)
                    if route == wish_api.ROUTE_GET_REWARD and payload == {}:
                        if self.target_calls:
                            raise RuntimeError("受控边界拒绝第二次上期许愿领奖提交，未重发。")
                        self.target_calls += 1
                        session.emit({
                            "type": "stage", "stage": "submitting",
                            "text": "已到达提交边界：只发送一次上期许愿奖励结算请求，不参与本期许愿。",
                        })
                        reply = self.raw_flow.request(route, payload)
                        session.emit({
                            "type": "stage", "stage": "verifying",
                            "text": "上期结算已有回包，正在复核许愿记录 reward 标记与钱包。",
                        })
                        return reply
                    raise RuntimeError("受控边界拒绝了未审计的许愿请求路由。")

            proxy = WishBoundary(flow)
            session.emit({"type": "stage", "stage": "checking", "text": "正在核对上期参许格数、领奖资格与结算预览。"})
            before_info = trial_module.enter(flow, slot)
            if not isinstance(before_info, dict):
                raise RuntimeError("刷新后没有取得角色资料。")
            before = wish_module.get_status(proxy, before_info)
            if not isinstance(before, dict) or not isinstance(before.get("canClaimPrev"), bool):
                raise RuntimeError("上期许愿资格状态格式异常。")
            cur_key = _plain_period_key(before.get("curKey"))
            last_key = _plain_period_key(before.get("lastKey"))
            if before["canClaimPrev"] is False:
                session.emit({
                    "type": "result", "status": "skipped",
                    "summary": "上一期没有可领取的许愿奖励，本次未提交领奖请求。",
                    "facts": [
                        {"label": "本期期次", "value": cur_key or "未取得"},
                        {"label": "上期资格", "value": "无可领取记录"},
                    ],
                    "rows": [],
                    "note": "原脚本核对到上期未参与、记录缺失或已领过；已直接结束，没有发送 getWishReward 请求，也没有参与本期许愿。",
                })
                return 0
            if cur_key is None or last_key is None:
                raise RuntimeError("上期许愿期次格式异常，无法建立提交前后对照。")
            preview = _wish_preview(before.get("prevResult"))
            if preview is None:
                raise RuntimeError("上期许愿结果预览格式异常，无法核对可领格位。")
            wallet_before = wallet_module.wallet(proxy)
            session.emit({"type": "stage", "stage": "checking", "text": f"上期 {last_key} 显示可领；记录与钱包已核对，尚未提交。"})

            ok, _helper_message, reply = wish_module.claim_prev(proxy, before_info)
            if proxy.target_calls != 1 or ok is not True:
                # The original helper catches request errors and returns False.
                # Once the boundary was crossed that False is NOT a safe skip.
                raise RuntimeError("上期奖励提交未返回可确认的成功回执。")
            if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
                raise RuntimeError("上期奖励回执未明确成功。")
            if reply.get("consume") not in (None, {}, []):
                raise RuntimeError("上期奖励回执包含非空消耗，无法按免费结算确认。")
            wallet_after = wallet_module.wallet(proxy)
            if wallet_after != wallet_before:
                raise RuntimeError("上期奖励结算后点券或元宝发生变化，无法按免费结算确认。")
            after_info = trial_module.enter(flow, slot)
            if not isinstance(after_info, dict):
                raise RuntimeError("结算后刷新没有取得角色资料。")
            after = wish_module.get_status(proxy, after_info)
            if not isinstance(after, dict) or after.get("curKey") != cur_key or after.get("lastKey") != last_key:
                raise RuntimeError("上期奖励结算后许愿池期次发生变化，无法确认结果对应关系。")
            if after.get("canClaimPrev") is not False:
                raise RuntimeError("结算后资格仍可领取，无法确认上期奖励已入记录。")
            weekly = (after_info.get("everyWeekSetting") or {}).get("wish") or {}
            record = weekly.get(last_key) if isinstance(weekly, dict) else None
            if not isinstance(record, dict) or "reward" not in record:
                raise RuntimeError("结算后上期记录缺少 reward 标记，无法确认领奖完成。")
            writer.flush()
            session.emit({
                "type": "result", "status": "done",
                "summary": "已确认领取上期许愿奖励，服务器结算记录已更新。",
                "facts": [
                    {"label": "上期期次", "value": last_key},
                    {"label": "上期参与格数", "value": f"{preview['slots']} 格（中奖标记 {preview['reward']} · 保底标记 {preview['bak']}）"},
                    {"label": "结算标记", "value": "可领取 → 已出现 reward 记录"},
                    {"label": "钱包复核", "value": "点券与元宝未发生变动"},
                ],
                "rows": [],
                "note": "仅确认一次免费上期结算与记录标记；格位分类是领奖前预览，不代表具体奖励数量。点券、元宝及本期许愿记录未变，未购买次数或消耗灵魂。",
            })
            return 0

        import activity_availability
        import rebirth_trial as tower_module

        session.emit({"type": "stage", "stage": "checking", "text": "正在核对轮回试炼活动窗口与奖励规则。"})
        activity_availability.require_open("RUN_REBIRTH_REWARD")
        session.emit({"type": "stage", "stage": "connecting", "text": "正在连接内置引擎账号，准备读取轮回试炼进度与钱包。"})
        flow, initial_info = trial_module.connect(account, slot)
        if not isinstance(initial_info, dict):
            raise RuntimeError("登录后没有取得角色资料。")

        # Refresh once before choosing a target. Nothing has been submitted yet.
        before_info = trial_module.enter(flow, slot)
        before = tower_module.state(before_info)
        cur = before.get("cur")
        reward_flags = before.get("reward")
        if isinstance(cur, bool) or not isinstance(cur, int) or cur < 0 or not isinstance(reward_flags, dict):
            raise RuntimeError("服务器的轮回试炼进度或奖励标记格式异常。")
        if "actId" not in before:
            raise RuntimeError("服务器未提供轮回试炼活动期次，无法建立提交前后对照。")

        policy = tower_module.load_policy()
        tower_module._assert_period(before,policy)
        claimable = [
            layer for layer in tower_module.reward_layers(policy)
            if cur >= layer and reward_flags.get(str(policy["rewards"][layer]["id"])) == 1
        ]
        if not claimable:
            session.emit({
                "type": "result", "status": "skipped",
                "summary": "当前没有可领取的轮回试炼阶段奖励，本次未提交领奖请求。",
                "facts": [
                    {"label": "服务器层数", "value": f"{cur} 层"},
                    {"label": "可领取阶段", "value": "无"},
                ],
                "rows": [],
                "note": "服务器当前层数范围内没有标记为可领取的阶段，已直接结束；没有发送任何领奖请求。",
            })
            return 0

        layer = claimable[0]
        reward = policy["rewards"][layer]
        rid = str(reward["id"])
        from lanyue_taskbook_runner import _inventory, _has_room
        totals,free,runes = _inventory(before_info,flow)
        pid,qty,kind = reward["pid"],reward["count"],reward["kind"]
        if not _has_room(totals,free,{pid:kind}):
            raise RuntimeError("背包空间不足，未领取阶段奖励。")
        wallet_before = tower_module.wallet(flow)

        class RebirthBoundary:
            """Allow balance reads and exactly one reward for the chosen stage."""

            def __init__(self, raw_flow, expected_id):
                self.raw_flow = raw_flow
                self.expected_id = expected_id
                self.target_calls = 0

            def request(self, route, payload):
                if route == "connector.roleHandler.getUserInfo" and payload == {}:
                    return self.raw_flow.request(route, payload)
                if route == "scene.rebirthTowerHandler.getReward" and payload == {"id": int(self.expected_id)}:
                    if self.target_calls:
                        raise RuntimeError("受控边界拒绝第二次领奖提交，未重发。")
                    self.target_calls += 1
                    session.emit({
                        "type": "stage", "stage": "submitting",
                        "text": f"已到达提交边界：只发送一次轮回试炼第 {layer} 层奖励领取请求。",
                    })
                    reply = self.raw_flow.request(route, payload)
                    session.emit({
                        "type": "stage", "stage": "verifying",
                        "text": "领奖请求已有回包，正在核对阶段奖励标记、活动期次与钱包。",
                    })
                    return reply
                raise RuntimeError("受控边界拒绝了未审计的请求路由。")

        proxy = RebirthBoundary(flow, rid)
        session.emit({"type": "stage", "stage": "checking", "text": f"准备仅领取第 {layer} 层奖励；等待服务器回执后再确认。"})
        reply = tower_module.checked(proxy.request("scene.rebirthTowerHandler.getReward", {"id": int(rid)}))
        if reply.get("consume"):
            raise RuntimeError("领奖回执包含非空消耗，不能按免费奖励确认。")
        wallet_after = tower_module.wallet(proxy)
        after_info = trial_module.enter(flow, slot)
        after = tower_module.state(after_info)
        if not isinstance(after, dict) or after.get("actId") != before.get("actId"):
            raise RuntimeError("领取后活动期次发生变化，无法确认结果对应关系。")
        after_cur = after.get("cur")
        after_flags = after.get("reward")
        if isinstance(after_cur, bool) or not isinstance(after_cur, int) or after_cur < layer:
            raise RuntimeError("领取后服务器层数无法证明该阶段仍已解锁。")
        if not isinstance(after_flags, dict) or after_flags.get(rid) not in (0,2):
            raise RuntimeError("领取后阶段奖励标记仍为可领取或缺失，无法确认到账。")
        if wallet_after != wallet_before:
            raise RuntimeError("领取后点券或元宝发生变化，无法按免费奖励确认。")
        latest,new_free,new_runes = _inventory(after_info,flow)
        expected = totals.copy();expected[pid]+=qty
        space = dict(free)
        if totals[pid]==0:space[kind]-=1
        if latest!=expected or new_free!=space or new_runes!=runes:
            raise RuntimeError("阶段奖励背包增量或容量未确认，停止且不重发")
        if after_info.get("uid")!=before_info.get("uid") or (after_info.get("_id") or after_info.get("rid"))!=(before_info.get("_id") or before_info.get("rid")):
            raise RuntimeError("刷新存档身份变化，停止且不重发")
        writer.flush()
        _emit_rebirth_done(session, before, after, layer, rid)
        return 0
    except BaseException as exc:
        try:
            writer.flush()
        except Exception:
            pass
        stage = "unknown"
        if proxy is not None:
            stage = "after_submit" if proxy.target_calls else "before_submit"
        try:
            message = redact_text(f"{type(exc).__name__}: {exc}", 320)
        except Exception:
            message = "受控领奖适配器出现异常。"
        try:
            session.emit({"type": "error", "stage": stage, "message": message})
        except Exception:
            pass
        return 1
    finally:
        if flow is not None:
            try:
                flow.disconnect()
            except Exception:
                pass


if __name__ == "__main__":
    raise SystemExit(main())
