"""Thin adapters for the bundled zm5-toolbox modules. No account or game requests."""
from .storage import SCOPE_KEY
from .updater import _modules, CORE_DIR


def _favorite_sets(root, scope, catalog):
    from engine.core.my_daily_ui import WEEKLY_PAGES
    if not isinstance(scope, str) or not SCOPE_KEY.fullmatch(scope):
        raise ValueError("请先选择存档")
    base = root / "favorites" / scope.replace(":", "-")
    for weekly, name in ((False, "my_daily_favorites.json"), (True, "my_weekly_favorites.json")):
        keys = {key for g in catalog["groups"] if (g["original_title"] in WEEKLY_PAGES) == weekly
                for key in g["tasks"]}
        yield base / name, keys


def favorites(root, scope, catalog, change=None):
    from engine.core.my_daily_ui import load_favorites, save_favorites
    combined = []
    changed = False
    for path, keys in _favorite_sets(root, scope, catalog):
        current = load_favorites(path, keys)
        if change and change["key"] in keys:
            key = change["key"]
            if change["on"] and key not in current:
                current.append(key)
            if not change["on"] and key in current:
                current.remove(key)
            path.parent.mkdir(parents=True, exist_ok=True)
            save_favorites(path, current)
            current = load_favorites(path, keys)
            if (key in current) != change["on"]:
                raise OSError("收藏保存失败")
            changed = True
        combined.extend(current)
    if change and not changed:
        raise ValueError("任务不可用")
    return combined


def lookup(topic, camp):
    version, _ = _modules()
    folder = version.latest_config_folder(CORE_DIR)
    if not folder:
        raise ValueError("没有完整配置，请先同步")
    from engine.core import fairy_data, wish_pool_data
    source = str(folder)
    result = {"version": folder.name.removeprefix("cg_config_out_"), "stale": version.config_is_stale(folder)}
    if topic == "fairy":
        tasks = list(fairy_data.load_tasks(source).values())
        rewards = fairy_data.load_rewards({rid for task in tasks for rid in task["rewardIds"]}, source)
        result["tasks"] = [{**t, "rewards": [rewards[i]["items"] for i in t["rewardIds"] if i in rewards]}
                           for t in tasks]
    elif topic == "wish" and camp in ("0", "1", "2", "3", "4"):
        stages = wish_pool_data.build_stages(source)
        pools = wish_pool_data.visible_pools(stages, int(camp))
        from engine.core import wish_pool_order
        import json
        props = json.loads((folder / "Prop.json").read_text("utf-8-sig"))
        priority = wish_pool_order.default_items(stages, props)
        ranks = {item["id"]: index for index, item in enumerate(priority)}
        for _, entries, _ in pools:
            for item in entries:
                for side in ("reward", "base"):
                    node = item[side]
                    node["name"] = wish_pool_order.item_name(node["subType"], props)
                decision = wish_pool_order.evaluate({"item": item}, ranks)
                item["rank"] = decision["bestRank"]
                item["suggest"] = decision["suggest"]
        result["pools"] = [{"title": name, "entries": entries} for name, entries, _ in pools]
    else:
        raise ValueError("未支持的配置项")
    return result



def favorite_pins():
    from engine.core.my_daily_ui import PINNED_TASKS
    return sorted(PINNED_TASKS)


def move_favorite(root, scope, catalog, key, other, expected):
    """Same visible-neighbour swap as MyDailyWindow.move; never reorder hidden rows."""
    from engine.core.my_daily_ui import PINNED_TASKS, load_favorites, save_favorites
    if (not isinstance(other, str) or key == other or {key, other} & PINNED_TASKS
            or favorites(root, scope, catalog) != expected):
        raise ValueError("收藏列表已变化，或试图移动固定项")
    for path, keys in _favorite_sets(root, scope, catalog):
        if key not in keys or other not in keys:
            continue
        current = load_favorites(path, keys)
        left, right = current.index(key), current.index(other)
        current[left], current[right] = current[right], current[left]
        save_favorites(path, current)
        if load_favorites(path, keys) != current:
            raise OSError("收藏顺序未保存")
        return favorites(root, scope, catalog)
    raise ValueError("日常与周常不能互换")


def favorite_batch(root, scope, catalog, saved, tasks, body):
    """Recheck the visible subset against the saved plan, scope and original favorite files."""
    from engine.core.my_daily_ui import ordered_favorites
    tab = body.get("tab")
    confirmed = body.get("confirmed")
    if (tab not in ("routine", "weekly", "limited") or not isinstance(confirmed, list)
            or not confirmed or any(not isinstance(k, str) for k in confirmed)
            or set(body) - {"task_options"} != {"tab", "revision", "favorites", "confirmed", "windows"}):
        raise ValueError("收藏批次格式无效")
    marks = favorites(root, scope, catalog)
    if body["favorites"] != marks:
        raise ValueError("收藏已变化")
    order = ordered_favorites(k for k in marks if k in saved and k in confirmed)
    if order != confirmed:
        raise ValueError("收藏选择或顺序已变化")
    for key in order:
        t = tasks[key]
        group = t.get("group_id")
        actual = {"weekly":"weekly", "limited-events":"limited"}.get(group, "routine")
        if key == "RUN_WISH_POOL_REWARD":
            actual = "routine"
        if t.get("paid") or group == "growth-tasks" or actual != tab:
            raise ValueError("收藏批次不能跨页或包含点券任务")
    return order
