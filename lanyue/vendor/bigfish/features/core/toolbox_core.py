# -*- coding: utf-8 -*-
"""主工具箱共享定义：任务 / 关卡目录与账号凭据读写，供 Web UI 和后端复用。"""
import base64
import json
import os

from game_version import XIE_ROLE_SWITCHES, active_xie_switches

from runtime_paths import config_path, static_table

# 账号凭据属于本机配置，统一落在数据目录的 config/ 下
ACCOUNT_FILE = config_path("account.local.json")
PWD_FILE = config_path("accounts.pwd")

# 账密本地加密存储 (AES-GCM)
try:
    from Crypto.Cipher import AES
    from Crypto.Hash import SHA256
    from Crypto.Random import get_random_bytes
    HAS_CRYPTO = True
except Exception:
    HAS_CRYPTO = False

_PWD_KEY = SHA256.new(b"zm-daily-v3-local").digest() if HAS_CRYPTO else None


def _enc_pwd(s):
    if not HAS_CRYPTO:
        return s
    nonce = get_random_bytes(12)
    c = AES.new(_PWD_KEY, AES.MODE_GCM, nonce=nonce)
    ct, tag = c.encrypt_and_digest(s.encode("utf-8"))
    return base64.b64encode(nonce + tag + ct).decode("ascii")


def _dec_pwd(s):
    if not HAS_CRYPTO:
        return s
    try:
        raw = base64.b64decode(s)
        nonce, tag, ct = raw[:12], raw[12:28], raw[28:]
        c = AES.new(_PWD_KEY, AES.MODE_GCM, nonce=nonce)
        return c.decrypt_and_verify(ct, tag).decode("utf-8")
    except Exception:
        return ""


def load_credentials():
    if not HAS_CRYPTO or not os.path.exists(PWD_FILE):
        return {}
    try:
        with open(PWD_FILE, encoding="utf-8") as f:
            data = json.load(f)
        return {u: _dec_pwd(p) for u, p in data.items()}
    except Exception:
        return {}


def save_credential(username, password):
    try:
        creds = load_credentials()
        creds[username] = password
        with open(PWD_FILE, "w", encoding="utf-8") as f:
            json.dump({u: _enc_pwd(p) for u, p in creds.items()}, f, ensure_ascii=False)
        return True
    except Exception:
        return False


with open(static_table("stage_names.json"), encoding="utf-8") as _f:
    _SN = json.load(_f)
for _k in _SN:
    _SN[_k] = list(reversed(_SN[_k]))
with open(static_table("elite_stages.json"), encoding="utf-8") as _f:
    _ELITE_STAGES = list(reversed(json.load(_f)))
with open(static_table("elite_daily_tasks.json"), encoding="utf-8-sig") as _f:
    _ELITE_DAILY_TASKS = {int(row["id"]): row for row in json.load(_f)}
with open(static_table("main_custom_stages.json"), encoding="utf-8") as _f:
    _MAIN_CUSTOM_STAGES = list(reversed(json.load(_f)))
with open(static_table("main_boss_routes.json"), encoding="utf-8") as _f:
    _MAIN_BOSS_ROUTES = json.load(_f)
with open(static_table("boss_catalog.json"), encoding="utf-8") as _f:
    _BOSS_CATALOG = json.load(_f)
with open(static_table("time_energy_catalog.json"), encoding="utf-8") as _f:
    _TIME_ENERGY_CATALOG = json.load(_f)
with open(static_table("nightmare_stages.json"), encoding="utf-8") as _f:
    _NM_STAGES = list(reversed([(int(k), v) for k, v in json.load(_f).items()]))
with open(static_table("national_day_2026.json"), encoding="utf-8") as _f:
    _NATIONAL_DAY_CHOICES = json.load(_f)

# 蛮荒副本列表(与 daily_auto.MANHUANG_MIDS 保持一致, 倒序排列最新在前)
MANHUANG_MIDS = list(reversed([
    (1400101, "九江穴"), (1400102, "瑶碧山"), (1400103, "太山"),
    (1400104, "鹿吴之山"), (1400105, "谯明之河"), (1400106, "小次之山"),
    (1400107, "极渊"), (1400108, "北极柜山"), (1400109, "荒域"),
    (1400110, "圭阝山"), (1400111, "钩吾山谷"), (1400112, "洪蒙金山"),
    (1400113, "北冥"),
]))
DEMON_TOWER_RANGES = [
    f"{(layer - 1) * 10 + 1}-{(layer - 1) * 10 + 5}层"
    for layer in range(16, 0, -1)
]

TASKS = [
    ("噩梦天树王", "RUN_NIGHTMARE_SKY", False, False, "每周2次·不买次数"),
    ("十殿阎罗/五毒炼狱", "RUN_TEN", True, False, "全组共享每日次数，在「副本与关卡」选关"),
    ("VIP礼包",          "RUN_VIP_GIFT",      True,  False, "免费领"),
    ("联盟贡献",          "RUN_DEVOTE",        True,  False, "需加联盟"),
    ("学艺",              "RUN_APPRENTICE_LEARN", True,  False, "有师父时每日免费1次"),
    ("授课",              "RUN_APPRENTICE_TEACH", True,  False, "有徒弟时每日1次"),
    ("竞技场(创建战斗)",   "RUN_ARENA",        True,  False, "按当天免费次数挑战"),
    ("竞技场点券续战",     "ARENA_PAID_EXTRA",  False, True,  "20点券/次"),
    ("竞技场上届领奖",     "RUN_ARENA_REWARD",  False, False, "仅领取上一届排名奖励；没有奖励时跳过"),
    ("斗宠大会(创建战斗)", "RUN_PET_ARENA",   True,  False, "按当天免费次数挑战"),
    ("斗宠大会点券续战", "PET_ARENA_PAID_EXTRA", False, True, "20点券/次"),
    ("斗宠大会上届领奖",   "RUN_PET_ARENA_REWARD", False, False, "仅领取上一届排名奖励；没有奖励时跳过"),
    ("万兽秘境",          "RUN_PET_PVE",       True,  False, "每日2次免费·首通不扣次数"),
    ("神兽森林",          "RUN_FOREST",        True,  False, "选择扫荡、固定关卡手打或材料预览"),
    ("神秘商店",          "RUN_MYSTERY_SHOP",  True,  False, "花灵魂"),
    ("妖王帖普通招募",           "RUN_MONSTER_CARD_LOTTERY", True, False, "只用免费次数"),
    ("黑市灵魂商品",      "RUN_BLACK_MARKET_SPIRIT", False, False, "只买灵魂·不花点券"),
    ("藏宝洞",           "RUN_CARD_CAVE",     True,  False, "本次可选1–5次，只用免费次数"),
    ("十绝阵",           "RUN_HALO",          True,  False, "每天+1次，最多存5次"),
    ("蛮荒",             "RUN_MANHUANG",      True,  False, "共享宝箱每日+2，最多存10次"),
    ("福禄寿",           "RUN_FLUSHOU",       True,  False, "VIP3及以上2次"),
    ("灵魂爆刷",         "RUN_SOUL_FARM",     True,  False, "禄星/周末双倍窗口内连刷主线最高已通关（默认20轮）"),
    ("挑战刑天", "RUN_ACT_XINGTIAN", True, False, "普通/噩梦共享2次"),
    ("牛魔王",           "RUN_ACT_MONKIAN",  True,  False, "免费2次"),
    ("魔龙",             "RUN_ACT_DRAGON",   True,  False, "免费2次"),
    ("挑战GM",           "RUN_ACT_GM",       False, False, "每日免费3次，萌哥/汪汪由服务器决定"),
    ("GM切磋",           "RUN_ACT_GM2",      False, False, "每日免费2次，GM商店"),
    ("圣诞魔人",         "RUN_ACT_CHRISTMAS", False, False, "普通/噩梦共享免费次数"),
    ("黑白无常",         "RUN_ACT_ZHONGYUAN", False, False, "普通/噩梦共享免费次数"),
    ("邪悟空",           "RUN_ACT_XWUKONG",  False, False, "免费1次"),
    ("邪瑶瑶",           "RUN_ACT_XYAOYAO",  False, False, "免费1次"),
    ("邪唐僧",           "RUN_ACT_XTANG",    False, False, "免费1次"),
    ("邪龙女",           "RUN_ACT_XLONG",    False, False, "免费1次"),
    ("邪二郎神",         "RUN_ACT_XYANGJIAN", False, False, "免费1次"),
    ("邪八戒",           "RUN_ACT_XBAJIE",   True,  False, "免费1次"),
    ("邪沙僧",           "RUN_ACT_XSHASENG", False, False, "免费1次"),
    ("邪白龙",           "RUN_ACT_XBAILONG", True,  False, "免费1次"),
    ("九宫玄塔",         "RUN_NINE_TOWER",    True,  False, "共享3次/天"),
    ("玄塔有灵",         "RUN_XUANTA_EVENT",  True,  False, "限时任务；免费打一场玄塔并领奖"),
    ("天树王", "RUN_SKY", False, False, "三关共享2次"),
    ("精英关卡",          "RUN_ELITE",         True,  False, "每关免费2次"),
    ("噩梦关卡",         "RUN_DEMON_TOWER",   True,  False, "只用现有共享宝箱次数，不兑换机会"),
    ("镇妖塔",           "RUN_DEMON_TOWER2",  True,  False, "每天+1次，最多存5次"),
    ("灵宠试炼",         "RUN_PET_TOWER",     True,  False, "每日重置"),
    ("星斗幻境",         "RUN_STAR_MAZE",     True,  False, "3大层全通；层间强制间隔3分钟"),
    ("金秋送福（金秋蜜意）", "RUN_JIN_QIU",    True,  False, "每日免费开箱1次"),
    ("龙宫夺宝任务领奖", "RUN_DRAGON_TREASURE_TASKS", True, False, "只领已完成奖励"),
    ("中秋博饼",         "RUN_MID_AUTUMN",    True,  False, "免费掷骰"),
    ("云梯夺宝", "RUN_CLOUD_LADDER", True, False, "每天1次免费投掷，自动领取已达档位"),
    ("魔玉兔", "RUN_MAGIC_RABBIT", False, False, "每日2次·需背包空间"),
    ("活动怪", "RUN_ACTIVITY_MONSTER", False, False, "副本偶遇活动怪·每期自动跟随配置·排在最后补到今日上限"),
    ("感恩节登录礼", "RUN_THANK_DAY_LOGIN", False, False, "每日1次·连领5天·领完自动停"),
    ("遗迹寻宝", "RUN_RELIC_TREASURE", True, False, "任务领奖+全图挖宝·只花免费残页·挖完即停"),
    ("轮回试炼", "RUN_CYCLIC_TRIAL", False, False, "不限次数·打到天阶伍重"),
    ("聚灵池",           "RUN_STOVE",         True,  False, "VIP6免费1次"),
    ("万象古树",         "RUN_WANXIANG",      True,  False, "免费2次/天"),
    ("迷宫挑战",         "RUN_FREE_MAZE",     True,  False, "每日需通关3次"),
    ("每日活跃",         "RUN_LIVENESS",      True,  False, "领任务+里程碑"),
    ("永久时装（玉珠）", "RUN_PERMANENT_FASHION", False, False, "签到＋在线20分钟"),
    ("八部天龙等（仙晶）", "RUN_WHITE_DRAGON", False, False, "只用免费次数"),
    ("成长祝福", "RUN_GROWTH_BLESS", False, False, "每日双倍·开头先领·默认不勾"),
    ("通天祝福", "RUN_TONGTIAN_BLESS", False, False, "掉宝率+灵魂/经验200%·开头先领·默认不勾"),
    ("庆典每日任务", "RUN_CELEBRATION", False, False, ""),
    ("周末在线奖励", "RUN_WEEKEND_ONLINE", True, False, "周五/六/日"),
    ("登录15天领好礼", "RUN_LANDING15_REWARD", False, False, ""),
    ("重阳采菊", "RUN_CLIMB_HIGH", True, False, "默认100分·不花点券"),
]

ACTIVE_XIE_SWITCHES = active_xie_switches()
TASKS += [
    ('月卡领奖', 'RUN_MONTHCARD_REWARD', False, False, '当前存档；仅领取'),
    ('善法堂免费点赞', 'RUN_SHANFA_LIKE', False, False, '免费点赞一次'),
    ('许愿池上期领奖', 'RUN_WISH_POOL_REWARD', False, False, '仅领上期奖励'),
    ('幻兽派遣领奖', 'RUN_FAIRY_REWARD', False, False, '领取已完成派遣'),
    ('喂养幻兽（装备位）', 'RUN_FAIRY_FEED', False, False, '只喂身上那只'),
    ('灵宠采集', 'RUN_PET_COLLECT', True, False, '不花点券'),
]
TASKS = [
    (name, key,
     key in ACTIVE_XIE_SWITCHES,
     paid,
     "本轮开放·免费1次" if key in ACTIVE_XIE_SWITCHES else "本游戏版本未开放")
    if key in XIE_ROLE_SWITCHES else (name, key, default, paid, note)
    for name, key, default, paid, note in TASKS
]

TASK_PAGES = {
    "日常任务": (
        "RUN_FLUSHOU", "RUN_SOUL_FARM", "RUN_VIP_GIFT", "RUN_DEVOTE", "RUN_MONTHCARD_REWARD", "RUN_SHANFA_LIKE", "RUN_WISH_POOL_REWARD", "RUN_FAIRY_REWARD",
        "RUN_FAIRY_FEED", "RUN_PET_COLLECT",
        "RUN_ARENA", "ARENA_PAID_EXTRA", "RUN_ARENA_REWARD",
        "RUN_PET_ARENA", "PET_ARENA_PAID_EXTRA", "RUN_PET_ARENA_REWARD",
        "RUN_PET_PVE",
        "RUN_MYSTERY_SHOP", "RUN_MONSTER_CARD_LOTTERY",
        "RUN_BLACK_MARKET_SPIRIT", "RUN_CARD_CAVE",
        "RUN_STOVE", "RUN_FREE_MAZE", "RUN_APPRENTICE_LEARN", "RUN_APPRENTICE_TEACH",
        "RUN_LIVENESS", "RUN_PERMANENT_FASHION", "RUN_WHITE_DRAGON",
        "RUN_GROWTH_BLESS", "RUN_TONGTIAN_BLESS",
    ),
    "日常副本": (
        "RUN_FOREST", "RUN_NINE_TOWER", "RUN_TEN",
        "RUN_ELITE", "RUN_SKY", "RUN_DEMON_TOWER",
        "RUN_WANXIANG", "RUN_PET_TOWER",
    ),
    "活动副本": (
        "RUN_CLOUD_LADDER", "RUN_JIN_QIU", "RUN_MID_AUTUMN",
        "RUN_MAGIC_RABBIT", "RUN_ACTIVITY_MONSTER", "RUN_THANK_DAY_LOGIN", "RUN_RELIC_TREASURE", "RUN_CYCLIC_TRIAL", "RUN_CELEBRATION", "RUN_WEEKEND_ONLINE", "RUN_CLIMB_HIGH",
        "RUN_LANDING15_REWARD",
        "RUN_XUANTA_EVENT",
        "RUN_DRAGON_TREASURE_TASKS",
        "RUN_ACT_XINGTIAN", "RUN_ACT_MONKIAN", "RUN_ACT_DRAGON", "RUN_ACT_GM", "RUN_ACT_GM2",
        "RUN_ACT_CHRISTMAS", "RUN_ACT_ZHONGYUAN", "RUN_ACT_XWUKONG",
        "RUN_ACT_XYAOYAO", "RUN_ACT_XTANG", "RUN_ACT_XLONG",
        "RUN_ACT_XYANGJIAN", "RUN_ACT_XBAJIE", "RUN_ACT_XSHASENG",
        "RUN_ACT_XBAILONG",
    ),
    "周常副本": ("RUN_MANHUANG", "RUN_HALO", "RUN_DEMON_TOWER2", "RUN_STAR_MAZE", "RUN_NIGHTMARE_SKY"),
}

# 任务键改名后，读旧存档勾选时按别名迁移（新键 -> 旧键），避免用户重勾
# 「小魔女水晶球」→「活动怪」（2026-11-24 起活动怪任务全表驱动，键随之通用化）
TASK_KEY_ALIASES = {"RUN_ACTIVITY_MONSTER": "RUN_HALLOWMAS_WITCH"}
assert {key for keys in TASK_PAGES.values() for key in keys} == {task[1] for task in TASKS}

TIMES_TASKS = [
    ("神秘商店购买次数", "MYSTERY_BUY_TIMES", 1, 10, 10),
    ("竞技场点券续战次数", "ARENA_PAID_EXTRA_TIMES", 0, 50, 0),
    ("斗宠大会点券续战次数", "PET_ARENA_PAID_EXTRA_TIMES", 0, 50, 0),
    ("藏宝洞本次挑战次数", "CARD_CAVE_TIMES", 1, 5, 5),
    ("灵魂爆刷轮数", "SOUL_FARM_ROUNDS", 1, 200, 20),
]

STAGE_LABELS = [
    ("神兽森林", "forest", _SN["forest"]),
    ("十殿阎罗/五毒炼狱", "ten", _SN["ten"]),
    ("天树王", "sky", _SN["sky"]),
    ("九宫玄塔", "nine", _SN["nine"]),
    ("万象古树", "wanxiang", [(300113, "丹熏山")]),
    # 精英、噩梦的设置直接放在日常副本页
]
