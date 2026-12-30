"""Tests-only wish protocol stand-in. No game networking is present."""

ROUTE_GET_INFO = "scene.activityHandler.getWishPoolInfo"
ROUTE_WISH = "scene.activityHandler.wish"
ROUTE_GET_REWARD = "scene.activityHandler.getWishReward"


def get_pool_info(flow):
    reply = flow.request(ROUTE_GET_INFO, {})
    if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
        raise RuntimeError("模拟 getWishPoolInfo 失败 token=wish-info-secret")
    return reply


def claim_prev_reward(flow):
    reply = flow.request(ROUTE_GET_REWARD, {})
    if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
        raise RuntimeError("模拟 getWishReward 失败 token=reply-secret")
    return reply
