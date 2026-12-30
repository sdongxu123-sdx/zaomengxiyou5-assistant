"""Pure classification of Manhuang locked/first-clear/repeat eligibility."""
import json
try:
    from .game_version import config_table_path
    from .lanyue_first_clear import main_pass_count
except ImportError:
    from game_version import config_table_path
    from lanyue_first_clear import main_pass_count

def unlock_state(info, mid, table=None):
    if table is None:
        try:
            table=json.loads(config_table_path("Dungeon").read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            return "unknown"
    if not isinstance(table,dict) or type(mid) is not int:
        return "unknown"
    row=table.get(str(mid))
    if not isinstance(row,dict) or row.get("id")!=mid or row.get("onlineCopy")!=1 or row.get("teamMinNum")!=2:
        return "unknown"
    previous=str(row.get("prevId","")).split(";")
    if not previous or any(not x.isascii() or not x.isdigit() or int(x)<=0 for x in previous):
        return "unknown"
    counts=[main_pass_count(info,int(x)) for x in previous]
    if any(n is None for n in counts):
        return "unknown"
    return "unlocked" if all(n>0 for n in counts) else "locked"
