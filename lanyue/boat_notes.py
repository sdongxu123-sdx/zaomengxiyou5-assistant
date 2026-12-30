"""Local cost worksheet only. Contains no login, transport or task dispatch."""
import json
import os
import uuid
import hashlib


def _file(root, scope):
    return root / ("boat-notes-" + hashlib.sha256(scope.encode()).hexdigest() + ".json")


def _check(boat, budget, counts):
    items = boat["items"]
    if type(budget) is not int or not 0 <= budget <= boat["energy"]:
        raise ValueError("budget")
    if not isinstance(counts, dict) or set(counts) != {r["name"] for r in items}:
        raise ValueError("projects")
    spent = 0
    for row in items:
        n = counts[row["name"]]
        if type(n) is not int or not 0 <= n <= (row["cap"] or 0):
            raise ValueError("quantity")
        spent += n * row["cost"]
    if spent > budget:
        raise ValueError("over budget")
    return dict(budget=budget, counts=dict(counts), spent=spent, remaining=boat["energy"]-spent)


def with_notes(root, scope, boat):
    result = dict(boat, scope=scope, snapshot=uuid.uuid4().hex, saved=None)
    if scope:
        try:
            old = json.loads(_file(root, scope).read_text("utf8"))
            saved = _check(boat, old["budget"], old["counts"])
            if old["costs"] != {r["name"]: r["cost"] for r in boat["items"]}:
                raise ValueError("changed costs")
            result["saved"] = saved
        except FileNotFoundError:
            pass
        except (KeyError, TypeError, ValueError, OSError):
            result["stale"] = True
    return result


def store_notes(root, boat, body):
    if (not boat.get("scope") or set(body) != {"snapshot","budget","counts"}
            or body["snapshot"] != boat["snapshot"]):
        raise ValueError("scope")
    saved = _check(boat, body["budget"], body["counts"])
    file = _file(root, boat["scope"])
    temp = file.with_suffix("." + uuid.uuid4().hex + ".tmp")
    try:
        costs = {r["name"]: r["cost"] for r in boat["items"]}
        temp.write_text(json.dumps(dict(saved,costs=costs),ensure_ascii=False),encoding="utf8")
        os.replace(temp,file)
    finally:
        temp.unlink(missing_ok=True)
    return saved


def consume_notes(root, scope):
    """Retire a saved worksheet once its batch starts; missing means already consumed."""
    if not scope:
        return False
    try:
        _file(root, scope).unlink()
        return True
    except FileNotFoundError:
        return False
