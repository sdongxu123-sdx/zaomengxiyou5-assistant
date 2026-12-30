"""限时活动开放时间：按官方最新活动配置，统一使用北京时间。"""
from datetime import datetime, timezone, timedelta
from game_version import XIE_ROLE_SWITCHES, active_xie_switches

# 手写窗口只保留官方配置包没有对应 case 的活动；龙宫夺宝（game45）和
# 魔玉兔悬赏（跟随中秋 midAutFight）已改为官方配置驱动。
# 玄塔有灵：最新官方 Activity 表没有对应行，4.79 客户端也没有该活动内容，
# 保留最后一次已知窗口（已过期），不编造新日期，等官方公告或人工更新。
WINDOWS = {'RUN_XUANTA_EVENT': ('2026-09-01T00:00:00', '2026-10-07T23:59:59')}

# 这些键的窗口可由进档后的服务器实况覆盖：有下发用服务器的，没下发回落配置包。
# 界面上以最近一次进档缓存判定；执行子进程不加载时就强制关，改在执行前用进档状态判。
SERVER_GATED_KEYS = frozenset({'RUN_LANDING15_REWARD'})
# 以下手写窗口已弃用（2026-11-03 起改由官方配置包驱动，与服务器实况保持一致）：
# 'RUN_ACT_MONKIAN': ('2026-09-08T23:59:59', '2026-10-04T23:59:59'),     # bullKing 周年挑战牛魔王
# 'RUN_ACT_DRAGON': ('2026-09-22T23:59:59', '2026-10-18T23:59:59'),     # moLong 挑战魔龙
# 'RUN_ACT_XINGTIAN': ('2026-10-15T23:59:59', '2026-11-08T23:59:59'),   # xingTian 挑战刑天
# 'RUN_JIN_QIU': ('2026-09-22T23:59:59', '2026-10-18T23:59:59'),        # redPacket__2 金秋送福
# 'RUN_MID_AUTUMN': ('2026-09-14T23:59:59', '2026-10-11T23:59:59'),     # midAutFight 中秋挑战
# 'RUN_CLOUD_LADDER': ('2026-10-13T23:59:59', '2026-11-29T23:59:59'),   # cloudLadder 登云梯
# 'RUN_RELIC_TREASURE': ('2026-09-02T23:59:59', '2026-09-27T23:59:59'), # relicTreasure 遗迹寻宝
# 'RUN_CLIMB_HIGH': ('2026-10-09T23:59:59', '2026-11-01T23:59:59'),     # gameHighJump 登高采菊
# 'RUN_HALLOWMAS_WITCH': ('2026-10-19T23:59:59', '2026-11-15T23:59:59'),# hallowmas 万圣节
# 'RUN_CYCLIC_TRIAL': ('2026-10-19T23:59:59', '2026-11-01T23:59:59'),   # cyclicTrial 轮回试炼（2070 行）
# 'RUN_ACT_GM': ('2026-11-03T00:00:00', '2026-11-22T23:59:59'),         # fightGm 公告日期；服务器 11-03 已回「活动已经结束」
# 'RUN_ACT_GM2': ('2026-09-30T23:59:59', '2026-11-01T23:59:59'),        # fightGm2 GM切磋
# 'RUN_ACT_XTANG': ('2026-10-20T00:14:00', '2026-10-26T23:59:59'),      # xieTangSeng 邪唐僧
# 'RUN_ACT_XLONG': ('2026-10-20T00:14:00', '2026-10-26T23:59:59'),      # xieLongnv 邪龙女


def _official_merge(windows):
    """官方配置包里的窗口覆盖手写值（挑战GM/GM切磋/邪角色/牛魔王/魔龙/刑天/云梯/登高/万圣/轮回/遗迹/中秋/金秋等）。

    官方这一期已结束、手写窗口还没到期时，认为新配置包还没发，保留手写值
    （避免把新一期公告日期抹成上一期的结束日）。没有手写窗口的键不受该
    保留规则影响：官方行过期就直接判过期。
    """
    now = datetime.now(timezone(timedelta(hours=8))).replace(tzinfo=None)
    for key, window in windows.items():
        current = WINDOWS.get(key)
        if current:
            end = datetime.fromisoformat(window[1])
            if end < now and datetime.fromisoformat(current[1]) >= end:
                continue
        WINDOWS[key] = window


try:
    from activity_config_source import activity_windows as _official_windows
except Exception:
    _official_windows = None

if _official_windows:
    try:
        _official_merge(_official_windows())
    except Exception:
        pass

# 魔玉兔悬赏只在官方中秋活动（midAutFight）期间开放，日期跟官方行同步。
if 'RUN_MID_AUTUMN' in WINDOWS:
    WINDOWS['RUN_MAGIC_RABBIT'] = WINDOWS['RUN_MID_AUTUMN']

# 活动 230「周末在线奖励」只在周五、六、日出现；非开放日连入口都不渲染。
# 元组是 Python weekday：周一=0，周五=4，周六=5，周日=6。
WEEKDAY_WINDOWS = {'RUN_WEEKEND_ONLINE': (4, 5, 6)}
WEEKDAY_NAMES = ('周一', '周二', '周三', '周四', '周五', '周六', '周日')

# 十一许愿签到已结束；代码保留，改为 True 可在 Tk / Web 界面重新显示入口。
NATIONAL_DAY_WISH_ENABLED = False

def _window_range(key, now=None):
    if key not in WINDOWS:
        return None
    now = now or datetime.now(timezone(timedelta(hours=8)))
    if now.tzinfo is not None:
        now = now.astimezone(timezone(timedelta(hours=8))).replace(tzinfo=None)
    start, end = (datetime.fromisoformat(value) for value in WINDOWS[key])
    return now, start, end


def window_state(key, now=None):
    """活动窗口状态：expired / pending / open；没有配置窗口的返回空串。"""
    bounds = _window_range(key, now)
    if not bounds:
        return ""
    now, start, end = bounds
    if now > end:
        return "expired"
    if now < start:
        return "pending"
    return "open"


def window_reason(key, now=None):
    """只看开放时间窗口，不看版本轮换。"""
    bounds = _window_range(key, now)
    if not bounds:
        return ""
    now, start, end = bounds
    if now > end:
        return "已过期（%s结束）" % end.strftime("%Y-%m-%d")
    if now < start:
        return "尚未开放（%s开始）" % start.strftime("%Y-%m-%d")
    return ""


def _weekday_now(now=None):
    now = now or datetime.now(timezone(timedelta(hours=8)))
    if now.tzinfo is not None:
        return now.astimezone(timezone(timedelta(hours=8))).replace(tzinfo=None)
    return now


def weekday_reason(key, now=None):
    """只在固定星期开放的任务：非开放日返回原因，开放日返回空串。"""
    days = WEEKDAY_WINDOWS.get(key)
    if not days:
        return ""
    now = _weekday_now(now)
    if now.weekday() in days:
        return ""
    return "仅周五、六、日开放（今天%s）" % WEEKDAY_NAMES[now.weekday()]


def task_visible(key, now=None):
    """非开放日直接不渲染；没有星期限制的任务始终可见。"""
    return not weekday_reason(key, now)


def disabled_reason(key, now=None):
    if key in XIE_ROLE_SWITCHES and key not in active_xie_switches():
        return "本游戏版本未开放"
    return weekday_reason(key, now) or window_reason(key, now)