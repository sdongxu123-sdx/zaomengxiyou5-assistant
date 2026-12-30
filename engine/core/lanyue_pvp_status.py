"""懒月内置只读：斗神大会每日任务/赛季摘要与灵宠乱斗战绩。

只调用 enter 取得 info，再读取一次 petPvpHandler.getPetPVPInfo。
不导入或调用任何匹配、房间、按键、结算、领奖、购买或逃跑函数。
输出只含白名单里的计数和配置名称，不包含原始响应、账号、角色名或战报。
"""
import contextlib
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TASK_ID = 990013
REFERENCE_DAILY_TARGET = 3
PET_INFO_ROUTE = "scene.petPvpHandler.getPetPVPInfo"


def _count(value, maximum=1_000_000_000):
    if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= maximum:
        return value
    return None


def _latest_table(name):
    candidates = sorted(
        (path for path in ROOT.glob("cg_config_out_cg1_*") if path.is_dir()),
        key=lambda path: path.name, reverse=True,
    )
    for directory in candidates:
        path = directory / (name + ".json")
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            continue
        if isinstance(data, dict):
            return data
    return {}


def _daily(source):
    if not isinstance(source, dict) or not isinstance(source.get("everyDaySetting"), dict):
        return None
    return _count(source["everyDaySetting"].get("addPetPvpM"), 1_000_000)


def _limits():
    helper = _latest_table("PetBattleHelper")
    entry = helper.get("1") if isinstance(helper.get("1"), dict) else {}
    daily = _count(entry.get("petBattleMoneyDayNum"), 10_000)
    if not daily:
        daily = 20
    grades = {}
    for key, row in _latest_table("PvpGrade").items():
        if isinstance(row, dict) and isinstance(row.get("name"), str) and row["name"].strip():
            grades[str(key)] = row["name"].strip()[:40]
    return daily, grades


def _pvp_section(info, daily_limit):
    quests = info.get("quest") if isinstance(info.get("quest"), list) else []
    task = next((row for row in quests if isinstance(row, dict) and str(row.get("id")) == str(TASK_ID)), None)
    found = task is not None
    status = _count(task.get("status"), 10_000) if found else None
    progress = task.get("progress") if found and isinstance(task.get("progress"), dict) else None
    reported = progress is not None and "0" in progress
    raw_steps = _count(progress.get("0"), 10_000) if reported else None
    if not found:
        steps = None
    elif reported and raw_steps is None:
        steps = None
    elif status == REFERENCE_DAILY_TARGET:
        steps = REFERENCE_DAILY_TARGET
    else:
        steps = min(REFERENCE_DAILY_TARGET, raw_steps or 0)
    season = info.get("pvpSeason") if isinstance(info.get("pvpSeason"), dict) else {}
    wins, losses = _count(season.get("win")), _count(season.get("fail"))
    escape = _count(season.get("escape"))
    played = season.get("pvpNum")
    if isinstance(played, list) and played:
        reported_matches = _count(played[0])
    elif isinstance(played, dict):
        reported_matches = _count(played.get("0", played.get(0)))
    else:
        reported_matches = None
    settled = wins + losses if wins is not None and losses is not None else None
    matches = max(reported_matches, settled) if reported_matches is not None and settled is not None else (reported_matches if reported_matches is not None else settled)
    return {
        "task_found": found, "task_status": status, "task_progress_reported": reported,
        "task_progress": steps, "daily_earned": _daily(info), "daily_limit": daily_limit,
        "season_present": bool(season), "matches": matches, "wins": wins, "losses": losses, "escape": escape,
    }


def _pet_section(reply, info, daily_limit, grades):
    if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
        return None
    container = reply.get("petPvp")
    if not isinstance(container, dict):
        return None
    entry = container.get("2")
    if not isinstance(entry, dict):
        entry = next((row for row in container.values() if isinstance(row, dict) and any(key in row for key in ("score", "level", "win", "fail"))), None)
    if not isinstance(entry, dict):
        return None
    level = _count(entry.get("level"), 10_000)
    if level is not None and level < 1:
        level = None
    daily = _daily(info)
    if daily is None:
        daily = _daily(reply)
    return {
        "grade_name": grades.get(str(level), "未识别段位") if level is not None else "未识别段位",
        "level": level, "score": _count(entry.get("score"), 1_000_000_000_000),
        "wins": _count(entry.get("win")), "losses": _count(entry.get("fail")), "escape": _count(entry.get("escape")),
        "daily_earned": daily, "daily_limit": daily_limit, "coins": _count(info.get("petBtlM"), 1_000_000_000_000),
    }


def payload():
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        from teacher_trial import connect
        account = json.loads((ROOT / "account.local.json").read_text(encoding="utf-8"))
        slot = int(account.get("record_index", 0))
        if not 0 <= slot <= 7:
            raise ValueError("invalid slot")
        flow, info = connect(account, slot)
    try:
        if not isinstance(info, dict):
            raise ValueError("invalid info")
        daily_limit, grades = _limits()
        pvp = _pvp_section(info, daily_limit)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            reply = flow.request(PET_INFO_ROUTE, {})
        pet = _pet_section(reply, info, daily_limit, grades)
        return {"pvp": pvp, "pet": pet}
    finally:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            flow.disconnect()


def main(argv):
    if argv:
        return 2
    try:
        data = payload()
        sys.stdout.write("__PVP_STATUS_STATE__" + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n")
        sys.stdout.flush()
        return 0
    except Exception:
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
