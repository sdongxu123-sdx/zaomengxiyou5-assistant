"""灵宠塔 PVE 只读探针：读取 petPve 数据并打印，不匹配、不进副本、不上报结算。

4.80 客户端新增灵宠塔玩法（getPetPVPInfo 带 type=2），这里只做字段观测，
用于确认 count/maxCopyId/sysLv 等语义，不参与任何战斗流程。
"""

import argparse
import json
import sys
from pathlib import Path

import os

_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _root not in sys.path:
    sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path

from game_config import table
from teacher_trial import connect

R_INFO = "scene.petPvpHandler.getPetPVPInfo"
PVE_TYPE = 2


def _checked(result, name):
    if not isinstance(result, dict) or result.get("code") != 200 or result.get("error"):
        detail = result.get("error") or result.get("code") if isinstance(result, dict) else result
        raise RuntimeError("%s：%s" % (name, detail))
    return result


def _section(info):
    entry = (info or {}).get("petPve")
    return entry if isinstance(entry, dict) else {}


def _helper():
    rows = table("PetBattleHelperPve")
    return rows.get("1") or {}


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _print_summary(info):
    pve = _section(info)
    helper = _helper()
    if not pve:
        print("[灵宠塔] 回包里没有 petPve 节点，可能服务端未开放该玩法", flush=True)
        return
    day_max = _int(helper.get("dayNumMax"))
    ticket = _int(helper.get("challengeTicket"))
    used = _int(pve.get("count"))
    print("[灵宠塔] 每日上限 %s，已用 %s，剩余 %s"
          % (day_max, used, day_max - used if day_max is not None and used is not None else "?"),
          flush=True)
    print("[灵宠塔] 最高副本 maxCopyId=%s，灵宠库等级 sysLv=%s"
          % (pve.get("maxCopyId"), pve.get("sysLv")), flush=True)
    copy = pve.get("copy")
    if isinstance(copy, dict) and copy:
        passed = sorted(int(key) for key in copy if str(key).isdigit())
        print("[灵宠塔] 有记录的副本：%s" % "、".join(str(key) for key in passed), flush=True)
    else:
        print("[灵宠塔] 有记录的副本：无", flush=True)
    pet = pve.get("pet") or {}
    battle_pets = pet.get("btlPet") if isinstance(pet, dict) else None
    if isinstance(battle_pets, (list, dict)):
        print("[灵宠塔] 出战宠物数量：%d" % len(battle_pets), flush=True)
    if ticket is not None and day_max is not None and used is not None and used >= day_max:
        print("[灵宠塔] 今日次数已用完，再挑战将消耗 %d 点券/次（服务端扣除）" % ticket,
              flush=True)


def main():
    parser = argparse.ArgumentParser(description="灵宠塔 PVE 数据只读探针")
    parser.add_argument("--json", action="store_true", help="额外打印 petPve 原始 JSON")
    args = parser.parse_args()
    flow = None
    try:
        from runtime_paths import config_path
        path = Path(config_path("account.local.json"))
        with path.open(encoding="utf-8") as stream:
            account = json.load(stream)
        slot = int(account.get("record_index", 0))
        flow, _ = connect(account, slot)
        print("[灵宠塔] 使用存档槽 %d" % slot, flush=True)
        info = _checked(flow.request(R_INFO, {"type": PVE_TYPE}), "读取灵宠塔数据")
        _print_summary(info)
        if args.json:
            print(json.dumps(_section(info), ensure_ascii=False, indent=2), flush=True)
    except RuntimeError as exc:
        print("[灵宠塔] %s" % exc, flush=True)
        return 1
    finally:
        if flow:
            flow.disconnect()
    return 0


if __name__ == "__main__":
    sys.exit(main())
