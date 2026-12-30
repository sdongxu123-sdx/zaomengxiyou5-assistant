"""Tests-only catalog shape."""

DEFINITIONS = (
    ("RUN_FUN_BLACK_MARKET","黑市","black","",""),
    ("RUN_FUN_MONSTER_CARD","妖王帖","card","",""),
    ("RUN_FUN_CARD_CAVE","藏宝洞","cave","",""),
)
FUN_KEYS = tuple(row[0] for row in DEFINITIONS)


def catalog(base):
    return list(base)


def prepare_plan(keys, unknown, uid, record_index):
    expected={row[2] for row in DEFINITIONS if row[0] in keys}
    jobs=unknown["jobs"]
    assert {job["kind"] for job in jobs}==expected and len(jobs)==len(expected)
    return jobs, {}
