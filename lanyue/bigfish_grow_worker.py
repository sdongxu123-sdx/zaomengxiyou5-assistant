# -*- coding: utf-8 -*-
"""懒月 × 大肥鱼：真实存档读取与法宝单次操作。

只在新子进程中运行。只读数据与校验直接复用原版 data 层；不导入网页/账号配置，
不输出原始回包、口令或账号资料。本文件只负责一次请求，永不自动重试。
"""
from __future__ import annotations

import io
import importlib
import json
import os
import re
import sys
from pathlib import Path

PREFIX = "@@DSGROW@@"
HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
APP = PROJECT / "engine" / "core"
VENDOR = HERE / "vendor" / "bigfish"
FEATURES = {
    "petOverview": "pet_overview_data",
    "gearAdvance": "gear_advance_data",
    "heartOverview": "heart_data",
    "magicWeapon": "magicweapon_data",
    "monthlyCard": "monthcard_data",
    "activityWelfare": "activity_welfare_data",
    "featherBag": "bag_warehouse_run",
    "runeBag": "bag_warehouse_run",
    "stove": "stove_data",
}


def _emit(obj):
    sys.__stdout__.write(PREFIX + json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n")
    sys.__stdout__.flush()


def _int(value, name):
    if type(value) is not int:
        raise ValueError("参数无效：" + name)
    return value


def _entity(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9A-Za-z:_-]{1,64}", value):
        raise ValueError("法宝标识无效，请重新读取后再选。")
    return value


def _ok(reply):
    return isinstance(reply, dict) and not reply.get("error") and reply.get("code", 200) == 200


# Official SecondPassword.json (cg1_20261228_2), hashed by
# SecondPasswordCmd.isNeedPassword, contains these four routes.
PROTECTED_GROWTH = {
    ("gearAdvance", "advance"): "scene.equipHandler.advance",
    ("gearAdvance", "wash"): "scene.equipHandler.reset",
    ("magicWeapon", "upgrade"): "scene.magicWeaponHandler.upgrade",
    ("featherBag", "discard"): "scene.wingHandler.discard",
}


def _secondary_preflight(flow, feature, action, params):
    """Check current game's protection before *any* material exchange or write.
    One read-only wallet query and no password testing or write retry."""
    if (feature, action) not in PROTECTED_GROWTH:
        return
    reply = flow.request("connector.roleHandler.getUserInfo", {})
    if not isinstance(reply, dict) or reply.get("error") or reply.get("code") not in (200, "200"):
        raise ValueError("未能核对当前游戏账号二级密码状态，未提交任何材料兑换或写操作。")
    user = reply.get("user")
    if not isinstance(user, dict):
        raise ValueError("未能读取游戏账号的二级密码状态，未提交任何写操作。")
    setting = user.get("secondPassword")
    if setting is None:
        required = False  # official client defaults to false when absent
    elif isinstance(setting, dict):
        value = setting.get("havePwd")
        if type(value) not in (bool, int, str) or value not in (True, False, 1, 0, "1", "0"):
            raise ValueError("游戏二级密码状态格式异常，未提交任何写操作。")
        required = value in (True, 1, "1")
    else:
        raise ValueError("游戏二级密码状态格式异常，未提交任何写操作。")
    password = params.get("password", "")
    if not isinstance(password, str) or len(password) > 128 or any(ord(c) < 32 for c in password):
        raise ValueError("二级密码格式无效，未提交任何写操作。")
    if required and not password:
        raise ValueError("当前游戏账号启用了二级密码。请在游戏与配置中启用已保存密码，或在本次确认框输入正确密码；尚未兑换或消耗任何材料。")
    if not required:
        params["password"] = ""  # don't send a saved secret to an unprotected account


def _detail(reply):
    if isinstance(reply, dict):
        value = reply.get("error", reply.get("code", "未确认"))
        return str(value)[:160]
    return "回包格式异常"


def _refresh(flow, slot):
    reply = flow.request("connector.entryHandler.entry", {"index": slot, "userAgent": flow.user_agent})
    if isinstance(reply, dict) and isinstance(reply.get("info"), dict) and _ok(reply):
        return reply["info"]
    if _ok(reply):
        return reply
    raise RuntimeError("重新读取存档失败：" + _detail(reply))


def _activate_vendor():
    """让纯数据层使用自己的同依赖模块，不让产品登录期已缓存的同名模块串入。

    本函数只改本一次性子进程的 import 路径与模块缓存，不改产品进程或游戏连接。
    pypomelo 保持已加载对象，避免影响连接实现。
    """
    names = {"bootstrap_paths", "runtime_paths"}
    features = VENDOR / "features"
    names.update(path.stem for path in features.rglob("*.py") if path.stem != "__init__")
    names.update(path.name for path in features.iterdir() if path.is_dir() and path.name != "pypomelo")
    for name in list(sys.modules):
        if name.split(".", 1)[0] in names:
            sys.modules.pop(name, None)
    sys.path.insert(0, str(VENDOR))
    importlib.invalidate_caches()
    import bootstrap_paths  # noqa: F401  原版注册数据域路径


def _extra_state(feature, module, info, slot):
    """大肥鱼原版只读资料：月卡、活动配置、羽毛/灵符明细；不发送写请求。"""
    if feature == "monthlyCard":
        state = module.claim_state(info)
        try:
            buff = module.load_sweep_buff()
        except Exception:
            buff = {}
        return {"claim": state, "sweepBuff": buff}
    if feature == "activityWelfare":
        return {"weekly": module.weekly_products(), "loginRewards": module.login_rewards(),
                "loginTotal": module.login_total(), "version": str(module.config_version())}
    if feature == "featherBag":
        return {"rows": module.feather_items(info)}
    if feature == "runeBag":
        return {"rows": module.rune_items(info)}
    raise ValueError("未接入的读取项目。")


def _magic_action(flow, info, slot, mw, request, gate):
    action = request.get("action")
    if action not in {"equip", "unequip", "upgrade"}:
        raise ValueError("不支持的法宝操作。")
    entity = _entity(request.get("entityId"))
    payload = mw.state(info, slot)
    row = mw.find(payload, entity)
    if row is None:
        raise ValueError("当前存档找不到这件法宝，请重新读取。")

    if action == "equip":
        role = _int(request.get("role"), "角色")
        if role not in (0, 1):
            raise ValueError("请选择角色 1 或角色 2。")
        if not row.get("canEquip"):
            raise ValueError("这件法宝已经穿在" + str(row.get("equippedText") or "角色") + "身上。")
        if not any(r.get("index") == role for r in mw.roles(info)):
            raise ValueError("当前存档没有这个角色。")
        equipped = mw.equipped_node(info, role) or {}
        if int(equipped.get("cd") or 0) > 0:
            raise ValueError("该角色身上的法宝还在冷却，暂时不能替换。")
        body = mw.equip_args(row, role)
        route = "scene.characterHandler.putOnEquip"
        label = "装备 " + str(row.get("name") or "法宝") + " 到角色" + str(role + 1)
    elif action == "unequip":
        if row.get("equipped") is None:
            raise ValueError("这件法宝没有穿在身上，无需卸下。")
        role = int(row["equipped"])
        if int((mw.equipped_node(info, role) or {}).get("cd") or 0) > 0:
            raise ValueError("该角色身上的法宝还在冷却，暂时不能卸下。")
        body = mw.unequip_args(row, role)
        route = "scene.characterHandler.takeOffEquip"
        label = "卸下角色" + str(role + 1) + "的" + str(row.get("name") or "法宝")
    else:
        up = row.get("upgrade") or {}
        if up.get("maxed"):
            raise ValueError(str(up.get("reason") or "法宝已满级，不能升级。"))
        if up.get("paid"):
            raise ValueError("这次升级含点券消耗；本入口只执行普通材料升级，请重新读取确认。")
        if not up.get("enough"):
            raise ValueError("材料或灵魂不足；未提交升级。请先重新读取核对缺口。")
        password = request.get("password", "")
        if not isinstance(password, str) or len(password) > 128:
            raise ValueError("二级密码格式无效。")
        # 二级密码只进入本次内存请求体，不写入请求日志或状态。
        body = {"entityId": row["entityId"], "password": password}
        route = "scene.magicWeaponHandler.upgrade"
        label = "升级 " + str(row.get("name") or "法宝")

    _emit({"progress": "已核对材料与条件，将向游戏服务器发送一次：" + label})
    try:
        gate["sent"] = True
        reply = flow.request(route, body)
    except Exception:
        raise RuntimeError("提交后连接异常，游戏端是否生效未确认；不会自动重发。")
    if not isinstance(reply, dict):
        raise RuntimeError("提交后回包格式异常，结果未确认；不会自动重发。")
    if reply.get("code") in (502, "502"):
        result = {"ok": False, "confirmed": True,
                  "message": "游戏二级密码校验失败（502）。请核对游戏与配置中的密码，或临时输入正确密码；未继续，不会自动重试。"}
        try:
            latest = _refresh(flow, slot)
            if (info.get("uid") is None or latest.get("uid") == info.get("uid")):
                result["state"] = mw.state(latest, slot)
        except Exception:
            pass
        return result
    if not _ok(reply):
        detail = _detail(reply)
        password = request.get("password")
        if isinstance(password, str) and password:
            detail = detail.replace(password, "[二级密码已隐藏]")
        return {"ok": False, "confirmed": True, "message": "游戏拒绝本次操作：" + detail + "。未自动重试。"}
    try:
        latest = _refresh(flow, slot)
        return {"ok": True, "confirmed": True, "message": "游戏已接受：" + label + "。已重新读取存档。", "state": mw.state(latest, slot)}
    except Exception as exc:
        return {"ok": True, "confirmed": True, "message": "游戏已接受：" + label + "，但回读失败（" + str(exc)[:100] + "）。请手动重新读取；不要自动重发。"}


def _stove_checked(reply, action):
    """沿用原版 stove_run 的消耗与返回校验，不把原始回包送回页面。"""
    if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
        raise RuntimeError(action + "被拒绝或回包异常：" + _detail(reply))
    if any(isinstance(x, dict) and x.get("subType") == "ticket" for x in (reply.get("consume") or [])):
        raise RuntimeError(action + "出现点券消耗，立即停止。")
    return reply


def _stove_ticket(flow):
    reply = flow.request("connector.roleHandler.getUserInfo", {})
    if not _ok(reply) or not isinstance(reply.get("user"), dict) or reply["user"].get("ticket") is None:
        raise RuntimeError("无法确认点券余额，未炼制。")
    return int(reply["user"]["ticket"])


def _stove_action(flow, info, slot, sd, hr, request, gate):
    """整批预检，按原版间隔逐次提交，不重发结果不明的请求。"""
    import time
    count = request.get("count")
    if request.get("action") != "craft" or type(count) is not int or not 1 <= count <= 99:
        raise ValueError("炼制次数应为 1 至 99 的整数。")
    cid = _int(request.get("composeId"), "配方")
    if not 0 < cid <= 999999999:
        raise ValueError("配方编号无效。")
    items = [{"composeId": cid, "count": count}]
    plan, err = sd.plan_for_items(info, items)
    if err:
        return {"ok": False, "confirmed": True, "message": err + "；未提交炼制请求。"}
    if (not isinstance(plan, dict) or len(plan.get("items") or []) != 1
            or plan["items"][0].get("composeId") != cid or plan["items"][0].get("count") != count
            or not plan["items"][0].get("mats")):
        return {"ok": False, "confirmed": True, "message": "当前配方计划未能确认本批材料；未提交炼制请求。"}
    try:
        before_ticket = _stove_ticket(flow)
    except Exception as exc:
        return {"ok": False, "confirmed": True, "message": str(exc)[:140]}
    bag = hr._bag_counts(info)
    exs = plan.get("exchanges") or []
    written = False
    for ex in exs:
        if not isinstance(ex, dict):
            raise RuntimeError("本次材料替换计划格式异常，未执行替换。")
        if int(bag.get(ex.get("sId"), 0)) < int(ex.get("num") or 0):
            if written:
                raise RuntimeError("材料替换进行中库存变化；本次结果未确认，请重新读取。")
            return {"ok": False, "confirmed": True, "message": "用于同部位等价替换的小材料库存发生变化；未提交炼制。"}
        _emit({"progress": "正在按配方等价替换小材料（不消耗点券）…"})
        written = True
        gate["sent"] = True
        reply = _stove_checked(flow.request("scene.itemHandler.propExchange",
                                            {"tId": ex["tId"], "sId": ex["sId"], "num": ex["num"]}), "材料兑换")
        bag[ex["sId"]] = int(bag.get(ex["sId"], 0)) - int(ex["num"])
        bag[ex["tId"]] = int(bag.get(ex["tId"], 0)) + int(ex["num"])
    for done in range(count):
        if done or exs:
            time.sleep(1)
        _emit({"progress": "正在炼制 %d / %d，已确认 %d 次" % (done+1, count, done)})
        gate["sent"] = True
        try:
            reply = flow.request("scene.itemHandler.compose", {"composeId": cid})
            _stove_checked(reply, "炼制")
        except Exception as exc:
            raise RuntimeError("已确认 %d/%d 次，第 %d 次异常，已停止且不会重试，请核对背包：%s" %
                               (done, count, done+1, str(exc)[:100])) from exc
    latest = _refresh(flow, slot)
    try:
        after_ticket = _stove_ticket(flow)
    except Exception:
        raise RuntimeError("炼制回包已接受，但点券复核失败；请手动重新读取，不要直接重发。")
    if after_ticket != before_ticket:
        raise RuntimeError("点券余额发生变化，已停止；请重新读取存档核对，不会自动重发。")
    return {"ok": True, "confirmed": True,
            "message": "游戏已接受 %d 次炼制请求；已重新读取存档，实际产出以背包为准。" % count,
            "state": sd.state(latest, slot)}


def main():
    real_out = sys.__stdout__
    real_in = sys.__stdin__
    sys.stdout = io.StringIO()
    sys.stderr = io.StringIO()
    flow = None
    gate = {"sent": False}
    try:
        request = json.loads(real_in.read())
        if not isinstance(request, dict):
            raise ValueError("请求格式无效。")
        action_kind = request.get("action")
        feature = request.get("feature")
        if feature not in FEATURES:
            raise ValueError("未接入的读取项目。")
        if action_kind and feature not in {"magicWeapon", "stove", "petOverview", "gearAdvance", "featherBag"}:
            raise ValueError("这个养成项目没有提交动作。")
        slot = _int(request.get("slot"), "存档")
        if not 0 <= slot <= 7:
            raise ValueError("存档槽位无效。")
        if (APP / "account.enc").exists() and not (APP / "account.local.json").exists():
            raise RuntimeError("当前账号需要密码解锁；本模块尚未接入密码输入。")
        account = json.loads((APP / "account.local.json").read_text(encoding="utf-8-sig"))
        if not isinstance(account, dict):
            raise RuntimeError("本机账号资料格式异常。")

        # 产品原版登录与 socket 已先导入；之后才让大肥鱼原版数据模块可见。
        for entry in (str(APP), str(PROJECT / ".deps"), str(PROJECT), str(HERE)):
            while entry in sys.path:
                sys.path.remove(entry)
        sys.path[:0] = [str(APP), str(PROJECT / ".deps"), str(PROJECT), str(HERE)]
        import teacher_trial
        _emit({"progress": "正在连接当前账号与存档，读取游戏当前资料…"})
        flow, info = teacher_trial.connect(account, slot)
        if not isinstance(info, dict):
            raise RuntimeError("登录后未取得当前存档。")
        _activate_vendor()
        if feature == "stove":
            from lanyue.updater import CORE_DIR, _modules
            import game_config
            version, _ = _modules()
            folder = version.latest_config_folder(CORE_DIR)
            if folder and all((folder / (t + ".json")).is_file() for t in ("Compose","Medical","Heart","Common")):
                game_config.CONFIG_DIRS = [str(folder), *game_config.CONFIG_DIRS]
        module = __import__(FEATURES[feature])
        if feature in ("petOverview", "gearAdvance", "featherBag"):
            from lanyue import forge
            if action_kind:
                params = request.get("verified") or {}
                if params.get("action") != action_kind:
                    raise ValueError("操作不匹配。")
                # The freshly loaded save remains usable if preflight determines
                # no write may be sent (e.g. configured password is missing).
                gate["verified_info"] = info
                _secondary_preflight(flow, feature, action_kind, params)
                result = forge.run(feature, module, info, slot, params, flow, gate, _refresh,
                                   lambda text: _emit({"progress": text}))
                result.update(feature=feature, action=action_kind)
            else:
                result = {"ok": True, "feature": feature, "state": forge.state(feature, module, info, slot)}
            _emit({"result": result})
            return 0
        if action_kind:
            if feature == "magicWeapon":
                gate["verified_info"] = info
                _secondary_preflight(flow, feature, action_kind, request)
                result = _magic_action(flow, info, slot, module, request, gate)
            else:
                import heart_data
                result = _stove_action(flow, info, slot, module, heart_data, request, gate)
            result["feature"] = feature
            result["action"] = action_kind
            _emit({"result": result})
            return 0
        _emit({"progress": "读取完成，正在整理当前进度…"})
        if feature in {"monthlyCard", "activityWelfare", "featherBag", "runeBag"}:
            state = _extra_state(feature, module, info, slot)
        else:
            state = module.state(info, slot)
        _emit({"result": {"ok": True, "feature": feature, "state": state}})
        return 0
    except BaseException as exc:
        message = str(exc) if isinstance(exc, Exception) else type(exc).__name__
        if isinstance(locals().get("request"), dict):
            verified = request.get("verified")
            secret = request.get("password") or (verified.get("password") if isinstance(verified, dict) else "")
            if isinstance(secret, str) and secret:
                message = message.replace(secret, "[二级密码已隐藏]")
        # For the verified single-session forge operations, a completed readback
        # may prove an exchange/step succeeded even when the next step is refused.
        # Keep only the freshly reconstructed display state, never a stale pre-write
        # snapshot after an ambiguous write.
        uncertain = bool(gate.get("pending", gate["sent"]))
        error = {"message": message[:240], "uncertain": uncertain, "feature": feature if "feature" in locals() else ""}
        if not uncertain and "verified_info" in gate:
            try:
                if feature in ("petOverview", "gearAdvance", "featherBag"):
                    error["state"] = forge.state(feature, module, gate["verified_info"], slot)
                elif feature == "magicWeapon":
                    error["state"] = module.state(gate["verified_info"], slot)
            except Exception:
                pass
        _emit({"error": error})
        return 1
    finally:
        if flow is not None:
            try:
                flow.disconnect()
            except Exception:
                pass
        try:
            real_out.flush()
        except Exception:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
