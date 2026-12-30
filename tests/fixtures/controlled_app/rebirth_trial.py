"""Tests-only tower stub. It never performs network or real account access."""

REWARDS = (3, 6, 9, 11, 13)


def checked(reply):
    if not isinstance(reply, dict):
        raise RuntimeError("模拟回执不是对象")
    if reply.get("code") != 200 or reply.get("error"):
        raise RuntimeError("模拟轮回回执异常 token=reply-secret")
    return reply


def state(info):
    tower = info.get("rebirthTower") if isinstance(info, dict) else None
    if not isinstance(tower, dict) or "cur" not in tower:
        raise RuntimeError("模拟奖励状态缺失 token=rebirth-check-secret")
    return {
        "cur": tower["cur"],
        "score": tower.get("score", 0),
        "actId": tower.get("actId"),
        "reward": dict(tower.get("reward") or {}),
    }


def wallet(flow):
    user = checked(flow.request("connector.roleHandler.getUserInfo", {})).get("user")
    if not isinstance(user, dict) or user.get("ticket") is None or user.get("yuanbao") is None:
        raise RuntimeError("模拟钱包字段缺失 token=rebirth-check-secret")
    return {"ticket": user["ticket"], "yuanbao": user["yuanbao"]}
