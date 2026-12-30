"""Pure planner for normalized inputs, not a live save parser.
policy = {stages: [(stage_id, rounds), ...], budget: int}
state = {revision: scope-bound str, energy: int,
         stages: {stage_id: {passed: bool, available: int}}}
available excludes purchases and unverified bonuses.
"""
from dataclasses import dataclass
from hashlib import sha256
import json
import re

try:
    from .version_adaptation import stage_ids
except ImportError:
    from version_adaptation import stage_ids
STAGES = frozenset(stage_ids("elite"))
MAX_DAILY = 2
COST = 10
SWEEP_TEXT_MAX = 2000


@dataclass(frozen=True)
class Plan:
    steps: tuple  # stage IDs, one per round
    total: int
    budget: int
    spent: int
    energy_left: int
    budget_left: int
    fingerprint: str


def require(ok, message):
    if not ok:
        raise ValueError(message)


def natural(n):
    return type(n) is int and n >= 0


def parse_sweep_list(text):
    """Parse the saved, ordered ``关卡:次数`` text without touching a save.

    Accepts five-digit official stage IDs and decimal run counts.  This is a
    convenience parser for configuration, not evidence that a stage is
    cleared or that attempts remain.  Those checks belong to build_plan.
    """
    require(type(text) is str, "逐关清单必须是文本")
    require(len(text) <= SWEEP_TEXT_MAX, "逐关清单过长")
    text = text.strip()
    require(bool(text), "请至少填写一关及次数")
    parts = re.split(r"[,，;；\r\n]+", text)
    rows, seen = [], set()
    for part in parts:
        token = part.strip()
        match = re.fullmatch(r"(\d{5})\s*[:：]\s*(\d+)", token)
        require(match is not None, "清单格式应为 关卡:次数（如 30010:1,30040:2）")
        mid, n = int(match.group(1)), int(match.group(2))
        require(mid in STAGES, "清单含未知精英关卡：" + match.group(1))
        require(mid not in seen, "清单中关卡重复：" + match.group(1))
        require(n <= MAX_DAILY, "每关次数不能超过已核实的每日上限 2")
        seen.add(mid)
        rows.append((mid, n))
    require(any(n > 0 for _, n in rows), "清单至少需要一关正次数")
    return rows


def build_plan(policy, state):
    require(type(policy) is dict and set(policy) == {"stages","budget"}, "策略字段异常")
    require(type(state) is dict and set(state) == {"revision","energy","stages"}, "快照字段异常")
    require(type(state["revision"]) is str and state["revision"].strip(), "快照版本未知")
    budget, energy = policy["budget"], state["energy"]
    require(natural(budget) and natural(energy) and budget <= energy, "余额或预算无效")
    rows, records = policy["stages"], state["stages"]
    require(type(rows) is list and type(records) is dict, "清单或快照格式无效")
    for mid, rec in records.items():
        require(type(mid) is int and mid in STAGES, "快照含未知关卡")
        require(type(rec) is dict and set(rec) == {"passed","available"}, "关卡字段不完整")
        require(type(rec["passed"]) is bool and natural(rec["available"])
                and rec["available"] <= MAX_DAILY, "通关或可用次数不明")
    seen, steps = set(), []
    for row in rows:
        require(type(row) in (list,tuple) and len(row) == 2, "关卡与次数格式错误")
        mid, n = row
        require(type(mid) is int and mid in records, "关卡不存在或没有快照")
        require(mid not in seen, "关卡重复")
        seen.add(mid)
        require(records[mid]["passed"], "未通关")
        require(natural(n) and n <= records[mid]["available"], "超出已确认可用次数")
        steps.extend([mid] * n)
    spent = len(steps) * COST
    require(spent <= budget, "超出预算，拒绝整份计划")
    basis = json.dumps([policy,state,COST,MAX_DAILY], sort_keys=True, separators=(",",":"))
    return Plan(tuple(steps), len(steps), budget, spent, energy-spent, budget-spent,
                sha256(basis.encode()).hexdigest())


def revalidate(plan, policy, state, *, trusted_fingerprint):
    """Caller retains the original fingerprint separately from untrusted data.
    Always return the rebuilt plan, never supplied steps.
    """
    fresh = build_plan(policy, state)
    require(type(trusted_fingerprint) is str and fresh.fingerprint == trusted_fingerprint
            and type(plan) is Plan and plan == fresh and type(plan.steps) is tuple
            and all(type(mid) is int for mid in plan.steps)
            and all(natural(v) for v in (plan.total, plan.budget, plan.spent,
                                         plan.energy_left, plan.budget_left)),
            "预览、策略或快照变化，请重新核对")
    return fresh
