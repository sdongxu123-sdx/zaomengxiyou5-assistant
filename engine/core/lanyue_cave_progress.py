"""Read current save's daily cave counter and inventory only."""
import json
from pathlib import Path
from bag_warehouse import quantity

def progress(info):
    day=info.get("everyDaySetting")
    if not isinstance(day,dict) or not isinstance((info.get("bag") or {}).get("item"),dict):
        raise ValueError("存档字段不完整")
    used=day.get("landformChallengeCnt",0)
    if not str(used).isdigit():
        raise ValueError("挑战次数异常")
    return {"used":int(used),"owned":quantity(info,"bag",101029001)}

if __name__=="__main__":
    from teacher_trial import connect
    account=json.loads(Path(__file__).with_name("account.local.json").read_text("utf-8-sig"))
    flow,info=connect(account,int(account["record_index"]))
    try:
        print("__CAVE_PROGRESS__"+json.dumps(progress(info)),flush=True)
    finally:
        flow.disconnect()
