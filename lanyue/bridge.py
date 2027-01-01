"""真实执行子进程入口：装载原工具箱模块并输出带前缀的进度事件。

由 ``lanyue.engine.LegacyEngine`` 启动。stdout 的每一行只用于本桥接协议，
原脚本的普通 print 会被重定向为 ``{"type":"log"}`` 事件；账号 Cookie 不在此
模块中序列化。父进程可在任意阶段终止本进程。
"""

from __future__ import annotations

import json
import ast
import os
import re
import sys
from pathlib import Path

PREFIX = "@@LANYUE@@"
_SECRET_PATTERNS = (
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+"), "Bearer [已隐藏]"),
    (re.compile(r"(?i)\b(USESSIONID|Uauth|Pauth|Xauth|Puser|SESSION|sessionid|authorization|access_token|refresh_token|accessToken|refreshToken|token)\b['\"]?(\s*[:=：]\s*)['\"]?[^\s,;\"'}]+"), r"\1\2[已隐藏]"),
    (re.compile(r"(?i)(password|passwd|cookie|密码)(\s*[:=：]\s*)\S+"), r"\1\2[已隐藏]"),
)


def _redact(text):
    value = str(text).replace("\r", "")
    for pattern, replacement in _SECRET_PATTERNS:
        value = pattern.sub(replacement, value)
    return value


def _display_log(value, current_task=""):
    """Human-facing daily log only; the runner still sees the original output.
    Known state packets are for other page protocols, not a user's running log."""
    text = str(value).strip()
    marker = "__BLACK_MARKET_STATE__"
    if text.startswith(marker):
        try:
            packet = json.loads(text[len(marker):])
            count = packet.get("free_remaining")
            if type(count) is int and count >= 0:
                return "[黑市] 当前剩余免费刷新 %d 次。" % count
        except (ValueError, TypeError, AttributeError):
            pass
        return "[黑市] 免费刷新次数暂无法读取。"
    if text.startswith("__PET_UTILITY_STATE__"):
        return "[灵宠] 状态已更新。"
    marker = "__FASHION_ONLINE_STATE__"
    if text.startswith(marker):
        try:
            packet = json.loads(text[len(marker):])
            elapsed, target = packet.get("estimated_seconds"), packet.get("target_seconds")
            if type(elapsed) is int and type(target) is int and 0 <= elapsed <= target and target > 0:
                state = "已领取" if packet.get("claimed") is True else "可领取" if packet.get("ready") is True else "未达到领取条件"
                return "[时装在线领奖] 当前在线 %d / %d 秒 · %s。" % (elapsed, target, state)
        except (ValueError, TypeError, AttributeError):
            pass
        return "[时装在线领奖] 在线进度暂无法读取。"
    if text.startswith("== 存档列表 ("):
        count = re.search(r"共(\d+)槽\) ==$", text)
        return "== 存档列表 · 共%s个槽位 ==" % count.group(1) if count else "== 存档列表 =="
    # Existing diagnostics keep their original reasons. Only names and
    # absolute report paths are replaced in the presentation event.
    text = text.replace("上古丹方", "炼制丹方")
    # Legacy _step prints a generic continuation line even when the policy
    # stopped the whole batch. Keep the verified reason, never promise a retry.
    generic="；已跳过本项，继续后续任务"
    if generic in text and "已停止整批请求" in text:
        text=text.replace(generic,"；请核对后再继续")
    elif generic in text and "待重新核对" in text:
        text=text.replace(generic,"；核对后决定是否继续")
    elif generic in text and "已停止本项请求" in text:
        text=text.replace(generic,"；其他任务继续")
        if "本次无可用次数" in text:
            text=text.replace("执行失败：","正常跳过：",1)
    aliases = {
        "黑市日常":"黑市", "懒月黑市":"黑市", "趣味活动":"任务", "宠物采集":"灵宠采集",
        "宠物塔":"灵宠试炼", "恶魔塔":"镇妖塔", "镇妖塔免费周常":"镇妖塔",
        "蛮荒":"上古蛮荒", "蛮荒自选关卡":"上古蛮荒",
        "遗迹宝藏":"遗迹寻宝", "遗迹每日任务领奖":"遗迹寻宝",
        "闪法点赞":"善法堂点赞", "贡献":"联盟贡献",
        "斗宠报名":"斗宠大会报名", "斗宠上届领奖":"斗宠大会领奖",
        "竞技场上届领奖":"竞技场领奖", "竞技场免费对战":"竞技场",
        "斗宠大会免费对战":"斗宠大会", "许愿池上期领奖":"许愿池领奖",
        "幻兽派遣日常":"幻兽派遣", "幻兽奖励":"幻兽派遣",
        "幻兽派遣领奖与免费派领":"幻兽派遣", "灵宠采集到期材料领取":"灵宠采集",
        "新手有礼任务册":"新手有礼", "白龙日常":"八部天龙", "八部天龙已达标领奖":"八部天龙",
        "精英每日任务接取":"精英每日任务", "接日常任务":"精英每日任务",
        "成长加速":"成长双倍buff（每日祝福）", "成长PvE接取":"接取免费任务",
        "成长主线免费战斗":"主线通关与领奖", "成长蛮荒免费战斗":"蛮荒单人与领奖",
        "成长十绝阵免费补打":"十绝阵补打与领奖", "成长炼丹免费炼制":"免费炼丹与领奖",
        "成长积分":"积分档位领奖", "时装在线":"时装在线领奖",
        "成长通关":"主线通关与领奖", "成长主线":"主线通关与领奖",
        "成长蛮荒":"蛮荒单人与领奖", "成长十绝阵":"十绝阵补打与领奖",
        "成长炼丹":"免费炼丹与领奖", "重阳采菊":"限时登高活动",
        "金秋送福":"限时送福活动", "火鸡悬赏令":"限时悬赏",
        "抽狗卡":"限时集卡", "魔法水晶球":"限时水晶球",
        "时光之舟免费寻回或能量补次数":"时光之舟",
        "节日登录":"节日登录有礼", "盛典已完成任务与免费普通档领奖":"限时盛典",
    }
    match = re.match(r"^\[([^\]]+)\]", text)
    if match:
        prefix=match.group(1)
        name=aliases.get(prefix,prefix)
        if prefix in ("节日登录","节日登录有礼","感恩节五日登录") and current_task:
            name=current_task
        elif prefix in ("盛典","盛典福利","限时盛典","庆典日常","盛典已完成任务与免费普通档领奖") and current_task:
            name=current_task
        elif prefix in ("重阳采菊","金秋送福","火鸡悬赏令","抽狗卡","魔法水晶球") and current_task:
            name=current_task
        elif prefix=="圣诞魔人" and current_task and "圣诞魔人" in current_task:
            name=current_task
        elif prefix=="遗迹宝藏" and current_task and "遗迹" in current_task:
            name=current_task
        elif prefix=="炼丹炉" and current_task=="聚灵池":
            name=current_task
        elif prefix in ("周末在线","周末加成") and current_task in ("周末加成礼包","周末在线领奖"):
            name=current_task
        elif prefix.startswith("蛮荒·") or prefix.startswith("蛮荒-"):
            name="上古"+prefix
        if name!=prefix:
            text="["+name+"]"+text[match.end():]
    # Display-only: convert explicit dungeon IDs and the confirmed pool
    # success reward list using official local tables. Unknown fields retain
    # their original identifiers, never invented names/quantities.
    if text.startswith("[主线通关与领奖]"):
        try:
            from lanyue_reward_names import stage_name
            text=re.sub(r"\(mid=(\d+)\)",lambda m:"（"+stage_name(m.group(1))+"）",text)
        except (ImportError, OSError, ValueError):
            pass
    if text.startswith("[聚灵池] 免费聚灵成功") and "；奖励" in text:
        prefix,payload=text.rsplit("；奖励",1)
        try:
            rows=ast.literal_eval(payload)
            from lanyue_reward_names import reward_name
            if isinstance(rows,list) and all(isinstance(r,dict) and isinstance(r.get("type"),str)
                    and type(r.get("subType")) in (str,int) and type(r.get("count")) is int
                    and r["count"]>0 for r in rows):
                rewards="、".join("%s×%s"%(reward_name(r["type"],r["subType"]),r["count"]) for r in rows)
                text=prefix+"；奖励："+(rewards or "无返回奖励")
        except (ImportError, OSError, ValueError, SyntaxError, TypeError):
            pass
    if text.startswith("[我的日常汇总]") and "。记录：" in text:
        text = text.split("。记录：", 1)[0] + "。"
    elif any(text.startswith(f"[{label}] 报告{sep}") for label in ("任务", "黑市", "我的日常") for sep in ("：", ":")):
        text = text.split("报告",1)[0] + "报告已保存。"
    return _redact(text)


def _snapshot_report(report):
    if not isinstance(report, dict):
        return None
    rows = []
    for row in report.get("tasks") or []:
        if isinstance(row, dict):
            rows.append({
                "key": str(row.get("key", ""))[:100],
                "status": str(row.get("status", ""))[:30],
                "message": _display_log(row.get("message", ""))[:400],
            })
    return {
        "status": str(report.get("status", "running"))[:40],
        "tasks": rows,
        "unexecuted": [str(k)[:100] for k in report.get("unexecuted") or []][:200],
    }


def _sanitize_report_dir(reports_dir):
    """原执行器可能直接落盘自己构造的 report；交付前再次脱敏本次目录内的文本。"""

    for path in reports_dir.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in {".json", ".jsonl", ".log", ".txt"}:
            continue
        try:
            raw = path.read_text(encoding="utf-8")
            clean = _redact(raw)
            if clean != raw:
                path.write_text(clean, encoding="utf-8")
        except (OSError, UnicodeError):
            # 不跟随符号链接；无法读写的报告由上层按"无结果汇总"处理。
            continue


class _Session:
    def __init__(self, raw_out):
        self.raw_out = raw_out
        self.serial = 0

    def emit(self, payload):
        self.serial += 1
        line = PREFIX + json.dumps({"seq": self.serial, **payload}, ensure_ascii=False, separators=(",", ":")) + "\n"
        self.raw_out.write(line)
        self.raw_out.flush()


class _ProtocolWriter:
    """把原脚本无序的 stdout/stderr 文本变成一行一个日志事件。"""

    def __init__(self, session):
        self.session = session
        self.buffer = ""
        self.current_task = ""
        self.encoding = "utf-8"
        self.errors = "replace"

    def write(self, value):
        if not isinstance(value, str):
            value = str(value)
        self.buffer += value
        while "\n" in self.buffer:
            line, self.buffer = self.buffer.split("\n", 1)
            self._line(line)
        if len(self.buffer) > 8000 and not self.buffer.startswith(("__BLACK_MARKET_STATE__", "__PET_UTILITY_STATE__", "__FASHION_ONLINE_STATE__")):
            self._line(self.buffer)
            self.buffer = ""
        return len(value)

    def flush(self):
        if self.buffer.strip():
            self._line(self.buffer)
        self.buffer = ""

    def isatty(self):
        return False

    def _line(self, value):
        raw = str(value).strip()
        if raw.startswith("__XIANJING_ACTIVITY_TITLE__"):
            title=raw.removeprefix("__XIANJING_ACTIVITY_TITLE__")
            if title in ("斗战胜佛","旃檀功德佛","瞬影天龙","显圣真君","净坛使者","金身罗汉","八部天龙","九尾圣狐","仙晶任务"):self.session.emit({"type":"xianjing_title","title":title})
            return
        if raw.startswith("[我的日常] 执行："):
            self.current_task = raw.split("执行：",1)[1].strip()
        text = _display_log(raw, self.current_task)
        if text:
            self.session.emit({"type": "log", "text": text[:4000]})

    def __getattr__(self, name):
        return getattr(self.session.raw_out, name)


def _cave_daily_args(options):
    """把已保存选项收窄成藏宝洞原版任务可接受的参数。"""
    if options is None:
        options = {}
    if not isinstance(options, dict) or not set(options) <= {"mode", "times", "wait", "code"}:
        raise ValueError("藏宝洞任务选项格式无效。")
    mode = options.get("mode", "recommend")
    times = options.get("times", "5")
    wait = options.get("wait", 2)
    code = options.get("code", "")
    if not isinstance(mode, str) or mode not in {"recommend", "specified"}:
        raise ValueError("藏宝洞对手选择无效。")
    if not isinstance(times, str) or times not in {"1", "2", "3", "4", "5"}:
        raise ValueError("藏宝洞本次局数无效。")
    if type(wait) is not int or not 0 <= wait <= 3600:
        raise ValueError("藏宝洞结算间隔无效。")
    if not isinstance(code, str):
        raise ValueError("藏宝洞挑战码格式无效。")
    if mode == "specified" and not re.fullmatch(r"\d+_r\d+_\d+", code):
        raise ValueError("藏宝洞指定挑战码格式应为 UID_r编号_展位编号。")
    return {"matches": int(times), "wait": float(wait), "mode": mode,
            "code": code if mode == "specified" else "", "fingerprint": ""}


def daily_jobs(keys, uid, slot, task_options=None):
    from my_daily_catalog import DEFINITIONS, prepare_plan
    supported = {"RUN_FUN_BLACK_MARKET":"black","RUN_FUN_MONSTER_CARD":"card",
                 "RUN_FUN_CARD_CAVE":"cave"}
    requested = {k for k in keys if k.startswith("RUN_FUN_")}
    if not requested <= supported.keys():
        raise ValueError("未声明的附加作业")
    if task_options is not None and not isinstance(task_options, dict):
        raise ValueError("附加任务选项格式无效。")
    jobs = []
    for key, label, kind, _, _ in DEFINITIONS:
        if key not in requested or supported.get(key) != kind:
            continue
        args = {"auto": True} if kind == "card" else {}
        if kind == "cave":
            args = _cave_daily_args((task_options or {}).get(key))
        jobs.append(dict(kind=kind, label=label, args=args))
    plan = dict(uid=str(uid),slot=slot,jobs=jobs)
    checked, errors = prepare_plan(set(keys), plan, uid, slot)
    if errors or checked != jobs or len(checked)!=len(requested):
        raise ValueError("日常附加任务与当前方案不符")
    return checked

class _QuotaSecondaryRejected(RuntimeError):
    pass


def _quota_request(flow, route, payload, secondary=""):
    # Matched exactly against the official SecondPassword route hashes.
    protected = {
        "scene.copyHandler.copyBuyCount",
        "scene.demonTowerHandler.buyChallengeNum",
        "scene.copyHandler.buyDungeonTreasureCnt",
    }
    return flow.request(route, {**payload, "password": secondary} if secondary and route in protected else payload)


def confirmed_login(da, order, options, secondary=""):
    # Reuse the session for the normal task, never reuse the spending approval.
    import time
    import game_version as gv
    from teacher_trial import enter
    from lanyue_nightmare_runner import _wallet, _choose_stage
    from my_daily_execution import ManualStop, check_manual_stop
    original = da.login
    used = False

    def login(*args, **kwargs):
        nonlocal used
        if used:
            raise RuntimeError("补次授权已经使用，禁止重发")
        check_manual_stop()
        used = True
        flow, info = original(*args, **kwargs)
        sent = False
        try:
            key = order["key"]
            share, limit, field = {"RUN_FAIRY_REWARD":("fairy",1,None),"RUN_FOREST":("forest",4,"manual_limit" if options.get("mode")=="manual" else "sweep_limit"),
                                   "RUN_HALO_SOLO":("halo",1,"attempts"),"RUN_NIGHTMARE_SKY":("wing",1,"times"),
                                   "RUN_WANXIANG":(1400600,2,"times"),"RUN_NIGHTMARE_FREE":(1400200,99,"times"),
                                   "RUN_DEMON_TOWER2":(None,5,"rounds"),"RUN_MANHUANG":(1400100,5,"rounds")}[key]
            qty, price, total = order["qty"], order["price"], order["total"]
            slot = int(da.RECORD_INDEX)
            if (slot != order["slot"] or not order["actor"] or gv.quota_actor(info)!=order["actor"]
                    or str(info.get("uid")) != str(da.UID) or str(flow.uid)!=str(da.UID)):
                raise ValueError("账号或角色已变化")
            folder = gv.latest_config_folder()
            if not folder or gv.config_is_stale(folder):
                raise ValueError("游戏配表已过期，请先更新")
            if isinstance(share,str):
                row={"id":share,"purchaseTicket":gv.extra_quote(key,folder,info)}
            elif share is None:
                common=json.loads((folder/"Common.json").read_text(encoding="utf-8-sig"))["1"]
                row={"id":None,"purchaseTicket":common["demonTowerChallengeTicket"]}
            else:
                row = json.loads((folder/"DungeonTreasureShare.json").read_text(encoding="utf-8-sig"))[str(share)]
            if (any(type(v) is not int or v<=0 for v in (qty,price,total,row["purchaseTicket"]))
                    or qty>limit or (field and str(qty)!=str(options[field])) or row["id"]!=share
                    or price!=row["purchaseTicket"] or qty*price!=total):
                raise ValueError("补次数量或价格已变化")
            if share=="fairy":
                import lanyue_fairy_dispatch_runner as fairy
                policy=fairy._policy_default()
                if not fairy._choose(flow,fairy._snapshot(flow,info,policy),policy):
                    raise ValueError("没有可立即派遣的空位和合适幻兽")
            elif share=="forest":
                from forest_auto import highest_opened
                top=highest_opened(info,da._FOREST)
                target=int(da.STAGE_OVERRIDE.get("forest") or top)
                if (target not in da._FOREST or target>top or da.FOREST_MODE not in ("sweep","manual")
                        or da.FOREST_MODE!=options["mode"] or info["dungeon"].get(str(target),{}).get("passNum",0)<=0):
                    raise ValueError("森林关卡未通关或设置变化")
                if not da.activity_bag_ready(info,"神兽森林"):
                    raise ValueError("背包空间不足")
            elif share=="wing":
                from nightmare_sky import _weekly_gate
                if not _weekly_gate(info)[0] or not da.activity_bag_ready(info,"噩梦天树王"):
                    raise ValueError("请核对周挑战条件与背包空间")
            elif share=="halo":
                gate=flow.request("scene.haloHandler.getDungeonId",{})
                if gate.get("code")!=200 or gate.get("error") or not str(gate.get("dungeonId","")).isdigit() or int(gate["dungeonId"])<=0:
                    raise ValueError("十绝阵未开放")
            elif share is None:
                import lanyue_weekly_pve_runner as tower
                state=tower._tower_state(info)
                layer=options.get("layer","best")
                goal=state["target"] if layer=="best" else state["layer"] if layer=="current" else int(layer)
                if state["index"]!=-1 or goal>state["target"] or goal!=state["layer"]:
                    raise ValueError("请先切到已解锁的目标层段起点")
                chosen=tower._policy()["layers"][str(goal)]
                runes,cap=tower._rune_bag(info,flow)
                if cap-len(runes)<chosen["required_runes"] or not tower._has_room(chosen["items"],*tower._inventory(info,flow),flow):
                    raise ValueError("镇妖塔奖励空间不足")
            elif share==1400600:
                if getattr(da,"WANXIANG_MODE",None)!="manual" or int(da.STAGE_OVERRIDE.get("wanxiang") or 300113)!=300113:
                    raise ValueError("万象古树任务已变化")
                if info.get("dungeon",{}).get("300113",{}).get("passNum",0)<=0:
                    raise ValueError("丹熏山通关记录未确认")
            elif share==1400200:
                stage=options.get("stage","auto")
                _,rec=_choose_stage(info,0 if stage=="auto" else int(stage))
                if not rec or rec["passNum"]<=0:
                    raise ValueError("噩梦关卡未通关")
            else:
                import lanyue_weekly_pve_runner as mh
                policy=mh._policy_manhuang()
                mh._man_state(info,flow)
                chosen=mh._choose_manhuang(info,policy,flow)
                goal=options.get("goal","auto")
                if goal!="auto":
                    if info["dungeon"].get(goal,{}).get("passNum",0)<=0:
                        raise ValueError("蛮荒关卡未通关")
                    chosen=policy["stages"][goal]
                if not chosen or not mh._has_room(chosen["classes"],*mh._inventory(info,flow),flow):
                    raise ValueError("关卡或背包空间不足")
            def remaining(record):
                if share=="fairy":
                    used=record["everyDaySetting"]["fairySendDayNum"]
                    if type(used) is not int or used<0:
                        raise ValueError("幻兽派遣次数异常")
                    return policy["help"]["send"]-used
                if share=="forest":
                    counts=[record["dungeon"].get(str(m),{}).get("dailyCount",0) for m in da._FOREST]
                    if any(type(x) is not int or x<0 for x in counts):
                        raise ValueError("森林次数异常")
                    return 4-sum(counts)
                if share=="wing":
                    status=flow.request("scene.copyHandler.getDungeonWingId",{})
                    if status.get("code")!=200 or status.get("error") or type(status.get("cnt")) is not int:
                        raise ValueError("周次数无法确认")
                    return status["cnt"]
                if share=="halo":
                    value=record["halo"]["haloRewardCnt"]
                    if type(value) is not int:
                        raise ValueError("十绝阵奖励次数异常")
                    return value
                if share is None:
                    latest=tower._tower_state(record)
                    if any(latest[k]!=state[k] for k in ("layer","index","target","marker")):
                        raise ValueError("镇妖塔进度已变化")
                    return latest["count"]
                value=record["dungeonTreasure"][str(share)]["remainCnt"]
                if type(value) is not int or value<0:
                    raise ValueError("次数记录无效")
                return value
            if remaining(info)!=0:
                raise ValueError("已有可用次数，请重新执行任务")
            before=_wallet(flow)
            if before["ticket"]<total or before["ticket"]!=order["balance"]:
                raise ValueError("点券不足或余额已变化")
            if time.monotonic()>=order["expires"] or order["stamp"]!=gv.beijing_now().date().isoformat():
                raise ValueError("补次确认已过期")
            check_manual_stop()
            sent=True
            if share=="fairy":
                reply=flow.request("scene.fairyHandler.buyCollectCount",{})
            elif share=="forest":
                reply=_quota_request(flow,"scene.copyHandler.copyBuyCount",{"buyNum":qty},secondary)
            elif share=="wing":
                reply=flow.request("scene.copyHandler.buyDungeonWingCnt",{"ticket":1})
            elif share=="halo":
                reply=flow.request("scene.haloHandler.buyHaloRewardCnt",{"id":1,"money":price})
            elif share is None:
                reply=_quota_request(flow,"scene.demonTowerHandler.buyChallengeNum",{"buyNum":qty},secondary)
            else:
                reply=_quota_request(flow,"scene.copyHandler.buyDungeonTreasureCnt",{"id":share,"num":qty},secondary)
            if isinstance(reply,dict) and reply.get("code") in (502,"502"):
                raise _QuotaSecondaryRejected()
            if not isinstance(reply,dict) or reply.get("code")!=200 or reply.get("error"):
                raise RuntimeError("购买未确认")
            fresh=enter(flow,slot)
            after=_wallet(flow)
            if (gv.quota_actor(fresh)!=order["actor"] or remaining(fresh)!=qty
                    or before["ticket"]-after["ticket"]!=total or before["yuanbao"]!=after["yuanbao"]):
                raise RuntimeError("到账或扣款不符")
            print("已核对购买 %d 次，消耗 %d 点券，继续当前任务。" % (qty,total),flush=True)
            return flow,fresh
        except ManualStop:
            try:
                flow.disconnect()
            except Exception:
                pass
            raise
        except Exception as exc:
            try:
                flow.disconnect()
            except Exception:
                pass
            if isinstance(exc, _QuotaSecondaryRejected):
                raise RuntimeError("补次请求被游戏二级密码校验拒绝（502）；已停止且不会重发，请核对游戏与配置中的密码、点券与次数。") from None
            if sent:
                raise RuntimeError("购买结果未核实，已停止且不会重发，请核对点券和剩余次数。") from None
            raise RuntimeError("未提交购买："+(str(exc) if type(exc) is ValueError else "当前资料核验失败")) from None
    return login


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    raw_out = sys.stdout
    session = _Session(raw_out)
    writer = _ProtocolWriter(session)
    sys.stdout = writer
    sys.stderr = writer
    try:
        buying = len(args)==2 and args[1]=="--confirmed-quota"
        secondary = ""
        if buying:
            approved=json.loads(sys.stdin.readline(4096))
            secondary=approved.pop("_secondary","")
            if not isinstance(secondary,str) or len(secondary)>128:
                raise ValueError("补次二级密码参数异常")
        if not buying and len(args) != 1:
            session.emit({"type": "failed", "code": "bad_invocation", "message": "执行器缺少运行请求。"})
            return 2
        request_path = Path(args[0]).resolve()
        request = json.loads(request_path.read_text(encoding="utf-8"))
        run_id = str(request.get("run_id", ""))[:80]
        runtime_dir = Path(request["runtime_dir"]).resolve()
        reports_dir = Path(request["reports_dir"]).resolve()
        app_dir = Path(request["app_dir"]).resolve()
        deps_dir = Path(os.environ.get("LANYUE_DEPS_DIR", str(Path(__file__).resolve().parent.parent / ".deps"))).resolve()
        keys = request.get("keys")
        if not isinstance(keys, list) or not keys or not all(isinstance(key, str) and key.startswith("RUN_") for key in keys):
            raise ValueError("任务列表格式无效。")
        if not runtime_dir.is_dir() or not app_dir.is_dir() or not deps_dir.is_dir():
            raise RuntimeError("运行目录、原应用目录或隔离依赖目录不存在。")
        session.emit({"type": "hello", "schema": 1, "run_id": run_id, "pid": os.getpid()})

        # runtime 必须位于原 app 之前，避免误载入原目录的 gui_config.py 或缓存。
        for entry in (str(app_dir), str(deps_dir), str(runtime_dir)):
            while entry in sys.path:
                sys.path.remove(entry)
        sys.path[:0] = [str(runtime_dir), str(deps_dir), str(app_dir)]
        os.chdir(runtime_dir)
        reports_dir.mkdir(parents=True, exist_ok=True)

        import daily_auto as da
        import my_daily_runner as runner
        from my_daily_catalog import catalog, prepare_plan

        # 原脚本的掉落审计文件也落在本次运行目录，不写回原工具箱。
        da.DROPS_LOG = str(runtime_dir / "drops.jsonl")
        if not hasattr(da, "UID") or not hasattr(da, "RECORD_INDEX"):
            raise RuntimeError("原执行器未提供账号身份信息。")
        catalog_rows = json.loads((Path(__file__).resolve().parent / "catalog.json").read_text(encoding="utf-8"))["tasks"]
        base_tasks = [(str(row["name"]), str(row["key"]), False, False, str(row.get("note") or "")) for row in catalog_rows]
        tasks = catalog(base_tasks)
        # Execution flags and keys stay unchanged; labels come from today's
        # workbench vocabulary, not the old reference-toolbox catalog.
        product_root = str(Path(__file__).resolve().parent.parent)
        if product_root not in sys.path:
            sys.path.append(product_root)
        from lanyue.catalog import TASKS as product_tasks
        tasks = [(product_tasks.get(row[1], {}).get("label") or row[0], *row[1:]) for row in tasks]
        jobs, plan_errors = daily_jobs(keys, da.UID, da.RECORD_INDEX, request.get("task_options")), {}
        if __package__:
            from .task_timing import apply_timings
        else:
            from task_timing import apply_timings
        apply_timings(keys, request.get("task_options"))
        original_run_tasks = runner.run_tasks

        def monitored(ordered_keys, execute, *, halted=lambda: False, save=lambda report: None, log=print):
            def report_progress(report):
                snapshot = _snapshot_report(report)
                if snapshot is not None:
                    session.emit({"type": "report", "report": snapshot})
                    # 不把原执行器的原始异常文本（可能含凭据）写进报告文件。
                    save(snapshot)
            return original_run_tasks(ordered_keys, execute, halted=halted, save=report_progress, log=log)

        runner.run_tasks = monitored
        paid_login = None
        if buying:
            if keys != [approved["key"]]:
                raise ValueError("购买目标不一致，已停止")
            paid_login = confirmed_login(da, approved, request["task_options"][keys[0]], secondary)
        report = runner.run_selected(da, keys, tasks, jobs, login=paid_login, report_dir=str(reports_dir), plan_errors=plan_errors)
        writer.flush()
        snapshot = _snapshot_report(report)
        if snapshot is None:
            raise RuntimeError("原执行器未返回结果汇总。")
        _sanitize_report_dir(reports_dir)
        session.emit({"type": "finished", "report": snapshot})
        return 0
    except BaseException as exc:
        try:
            writer.flush()
        except Exception:
            pass
        message = _display_log(f"{type(exc).__name__}: {exc}")[:500]
        try:
            session.emit({"type": "failed", "code": "bridge_exception", "message": message})
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
