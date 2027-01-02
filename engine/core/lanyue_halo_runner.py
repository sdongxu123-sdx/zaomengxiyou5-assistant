"""十绝阵：单账号协议流程的有界、可测试编排器。

真正发送房间、战斗服结算与领奖请求的是内置 halo_solo 适配器。本模块只
决定服务器当前关卡、所选奖励档位和本次最多尝试几局，并在局与局之间使用
最新服务器次数；不购买次数、不切换账号或存档。
"""
from lanyue_reward_names import stage_name
import time
import re

SCORE_CHOICES = (1000, 3000)
MAX_ROUNDS = 5
ROUND_DELAY = 2


def run_rounds(flow, info, record_index, target_score, times, *, runner=None, sleep=time.sleep):
    """按服务器剩余奖励次数最多执行指定局数。

    返回 True 表示每局均确认成功，或次数已用完而正常停止；任一局未确认
    成功则立即返回 False，且不会自动重试该局。
    """
    if type(target_score) is not int or target_score not in SCORE_CHOICES:
        print("[十绝阵] 执行失败：奖励档位只能是1000或3000分，未发送请求")
        return False
    if type(times) is not int or not 1 <= times <= MAX_ROUNDS:
        print("[十绝阵] 执行失败：本次局数须为1至5的整数，未发送请求")
        return False
    if type(record_index) is not int or not 0 <= record_index <= 7:
        print("[十绝阵] 执行失败：当前存档槽位无效，未发送请求")
        return False
    if not isinstance(info, dict):
        print("[十绝阵] 执行失败：没有当前服务器的存档快照，未发送请求")
        return False
    if runner is None:
        from halo_solo import run_halo_solo as runner
    try:
        gate = flow.request("scene.haloHandler.getDungeonId", {})
    except Exception:
        print("[十绝阵] 执行失败：无法从服务器读取当前十绝阵关卡，尚未建房")
        return False
    if not isinstance(gate, dict) or gate.get("error") or gate.get("code", 200) != 200:
        print("[十绝阵] 执行失败：服务器未返回可用的十绝阵关卡，尚未建房")
        return False
    dungeon_id = gate.get("dungeonId")
    # The live gate returns a decimal string; older captures returned an int.
    # Normalize only a plain positive decimal wire value before handing it to
    # the room requests, which expect an integer dungeonId.
    if type(dungeon_id) is str and re.fullmatch(r"[1-9][0-9]*", dungeon_id):
        dungeon_id = int(dungeon_id)
    if type(dungeon_id) is not int or dungeon_id <= 0:
        print("[十绝阵] 执行失败：当前十绝阵关卡标识无效，尚未建房")
        return False
    for index in range(times):
        halo = info.get("halo")
        remain = halo.get("haloRewardCnt") if isinstance(halo, dict) else None
        if type(remain) is not int or remain < 0:
            print("[十绝阵] 执行失败：服务器未返回有效的奖励次数，停止后续局")
            return False
        if remain == 0:
            from game_version import extra_notice
            extra_notice("RUN_HALO_SOLO",flow,info)
            print("[十绝阵] 当前奖励次数已用完，本次实际执行%d局后正常停止" % index)
            return True
        print("[十绝阵] 第%d/%d局；当前关卡%s，%s分档，服务器奖励次数%s"
              % (index + 1, times, stage_name(dungeon_id), target_score, remain), flush=True)
        try:
            ok = runner(flow, info, dungeon_id, record_index, target_score)
        except Exception:
            print("[十绝阵] 执行失败：第%d局流程异常，已停止且不自动重试" % (index + 1))
            return False
        if ok is not True:
            print("[十绝阵] 执行失败：第%d局未确认完成，已停止且不自动重试" % (index + 1))
            return False
        if index + 1 < times:
            latest = info.get("halo")
            next_count = latest.get("haloRewardCnt") if isinstance(latest, dict) else None
            if type(next_count) is not int or next_count <= 0:
                # 正常用完次数时不再空等；异常/缺失值交由下一轮统一拒绝。
                if type(next_count) is int and next_count == 0:
                    from game_version import extra_notice
                    extra_notice("RUN_HALO_SOLO",flow,info)
                    print("[十绝阵] 已用完服务器奖励次数，本次实际完成%d局" % (index + 1))
                    return True
                continue
            sleep(ROUND_DELAY)
    return True
