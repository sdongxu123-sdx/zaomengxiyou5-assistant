# -*- coding: utf-8 -*-
"""一键日常(均已对真实服验证):
  登录: cookie -> fetch_game_token -> queryEntry -> auth -> connector.entryHandler.entry
  领VIP礼包 / 联盟贡献 / 竞技场扫荡 / 斗宠扫荡 / 神秘商店 / 藏宝洞 / 活跃里程碑
  自选关卡副本(森林/十殿/天树王/九宫玄塔): 默认自动打【最高已通关关卡】, 界面可选【最高已解锁关】
     (已通关+1, 下一关未通关); 也可用 STAGE_OVERRIDE 指定关卡; 每日免费次数为同组共享,
     用尽即停(超出会静默扣点券/ticket!)。
  跳过战斗: create{mid,rnd} -> finish{win:1,rnd,star:3}; 噩梦额外开共享宝箱 getDungeonTreasureDrop。
     ★所有会扣票/扣点券的 create 前都先按服务器存档 dailyCount 算免费剩余, 用尽即停。
  战斗层: 九宫玄塔(全塔共享3次/天, 默认重复打最高关)、镇妖塔、灵宠试炼、活动Boss、十绝阵/蛮荒。

反作弊: 游戏有 playerCheat 上报。单次、限速、别多号同节奏, 防封号。
"""
import time, random, json, os, ssl, sys, unicodedata
import re as _re
from collections import defaultdict
_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _root not in sys.path:
    sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path

if __name__ == "__main__":
    # 以脚本运行时本模块叫 __main__；其它模块再 import daily_auto 会重新执行一遍模块体，
    # 出现两份全局状态（RECORD_INDEX、配置）并重复打印。这里把两个名字绑到同一模块对象。
    sys.modules.setdefault("daily_auto", sys.modules["__main__"])

from game_version import (XIE_ROLE_SWITCHES, active_xie_names, active_xie_switches,
                          effective_version, version_source)
from daily_task_quota import quota_from_info
import game_config
import activity_boss_config
import item_labels
import stop_control
import weekend_online
import weekly_unlock
from pypomelo.endpoints import GATE_IPS as _GATE_IPS, GATE_PORT
from pypomelo.login4399 import fetch_game_token
from pypomelo.flow import GameLoginFlow
from session import PROTO_CACHE_FILE

import attach

# 账号来源(优先级): account.enc -> account.local.json -> 运行时交互输入
def _prompt_account():
    print("\n=== 账号登录方式 ===")
    print("  1) 账密直登 (输4399账号/密码, 自动拿cookie)")
    print("  2) 手动粘贴 cookie (从浏览器 F12->Cookies->ptlogin.4399.com 复制)")
    mode = input("选 1 或 2 (回车默认2): ").strip() or "2"
    if mode == "1":
        import getpass
        from ptlogin_login import login_by_password
        username = input("4399登录账号/手机号: ").strip()
        password = getpass.getpass("密码(输入不显示): ").strip()
        res = login_by_password(username, password)
        if res.get("need_captcha"):
            print("[!] 该账号触发验证码/异地校验, 自动登录无法过验证码, 请改用方式2。")
            return _prompt_account()
        if not res.get("ok"):
            print("[!] 登录失败:", res.get("error"))
            return _prompt_account()
        cks = res["cookies"]
        uid = res.get("uid") or input("数字uid (自动解析失败, 请手输): ").strip()
        idx = input("存档槽位(0-7, 回车默认0, 主存档不在1号位就填它所在槽): ").strip()
        acc = {"uid": uid, "username": cks.get("Puser") or username,
               "record_index": int(idx) if idx.isdigit() else 0, "cookies": cks}
        print("账密登录成功: uid=%s, USESSIONID=%s ..." % (uid, cks.get("USESSIONID", "")[:8]))
    else:
        print("\n请输入你自己的账号(从浏览器F12->Cookies->ptlogin.4399.com复制):")
        uid = input("数字uid (如 266089266): ").strip()
        username = input("登录账号 (Puser): ").strip()
        print("—— 以下 Cookie 值整串粘贴 ——")
        uses = input("USESSIONID: ").strip()
        uauth = input("Uauth: ").strip()
        pauth = input("Pauth: ").strip()
        xauth = input("Xauth: ").strip()
        idx = input("存档槽位(0-7, 回车默认0, 主存档不在1号位就填它所在槽): ").strip()
        acc = {"uid": uid, "username": username, "record_index": int(idx) if idx.isdigit() else 0,
               "cookies": {"USESSIONID": uses, "Uauth": uauth, "Pauth": pauth,
                           "Puser": username, "Xauth": xauth}}
    if input("是否保存到 account.local.json 下次免输? (y/N): ").strip().lower() == "y":
        from runtime_paths import config_path
        with open(config_path("account.local.json"), "w", encoding="utf-8") as f:
            json.dump(acc, f, ensure_ascii=False, indent=2)
        print("已保存 account.local.json")
    return acc


def _load_account():
    from runtime_paths import RES_DIR, IS_SECONDARY, config_path
    # 打包资源里可能带着随包的 account.enc；双开窗口只能用自己数据目录里的账号，
    # 否则二号窗口会不声不响登成一号那个号，把对方顶下线。
    candidates = [config_path("account.enc")]
    if not IS_SECONDARY:
        candidates.append(os.path.join(RES_DIR, "account.enc"))
    enc = next((p for p in candidates if os.path.exists(p)), candidates[0])
    if os.path.exists(enc):
        pwd = os.environ.get("ACCOUNT_PASSWORD")
        if not pwd:
            import getpass
            pwd = getpass.getpass("输入账号加密密码: ")
        from account_crypto import decrypt_bytes
        return json.loads(decrypt_bytes(open(enc, "rb").read(), pwd).decode("utf-8"))
    local = config_path("account.local.json")
    if os.path.exists(local):
        with open(local, encoding="utf-8") as f:
            return json.load(f)
    return _prompt_account()

_ACC = _load_account()
COOKIES = _ACC["cookies"]
UID = _ACC["uid"]; USERNAME = _ACC["username"]
GATE_IPS = list(_GATE_IPS)
PORT = GATE_PORT
RECORD_INDEX = int(_ACC.get("record_index", 0))  # 存档槽位(0起), 在账号文件 account.enc/local.json 里配 "record_index"

RUN_VIP_GIFT = True
RUN_MONTHCARD_REWARD = False
RUN_SHANFA_LIKE = False
RUN_WISH_POOL_REWARD = False
RUN_FAIRY_REWARD = False
RUN_FAIRY_FEED = False   # 只喂装备位幻兽，用完今日剩余免费灵魂次数
RUN_PET_COLLECT = True   # 灵宠采集：到期档位逐个领取，领完按原档位原宠物再采一次；不花点券
ELITE_AUTO_TOP4 = False   # 自动接取并刷取倒序前 N 关精英任务（N=VIP 日接取上限 3/4/5）；按存档已通关进度选关
ELITE_PUSH_FRONTIER = False  # 推精英关至主线进度：逐关打到主线最高已通关关对应的精英关为止
ELITE_STONE_AUTO = False     # 按装备强化等级自动勾选强化石关卡：每个存档槽按自己的装备算
ELITE_STONE_OFF = []         # 界面上本轮手动取消的强化石关，自动选关时跳过
RUN_DEVOTE = True
RUN_APPRENTICE_LEARN = True  # 学艺只使用每日免费次数
RUN_APPRENTICE_TEACH = True  # 授课每日一次
RUN_ARENA = True
RUN_PET_ARENA = True
RUN_ARENA_REWARD = False       # 竞技场上届领奖：仅领取上一届排名奖励
RUN_PET_ARENA_REWARD = False   # 斗宠大会上届领奖：仅领取上一届排名奖励
RUN_PET_PVE = True             # 万兽秘境：免费首通+重复，次数以服务器剩余为准，不花点券
ARENA_MODE = "fixed"       # fixed=随机选一人连续挑战; refresh=每场重新获取推荐对手
PET_ARENA_MODE = "fixed"
ARENA_REFRESH_INTERVAL = 5  # refresh 模式每场结算后的最短间隔(秒)
RUN_FOREST = True
FOREST_MODE = "manual"  # manual=固定关卡手打; sweep=消耗速通能量; preview=只查看材料
AUTO_RECOMMEND = False  # 界面「执行参数」勾选：进档后按本存档养成推荐自动选关
RUN_MYSTERY_SHOP = True
MYSTERY_BUY_TIMES = 10
RUN_MONSTER_CARD_LOTTERY = True  # 妖王·普通招募：次数按存档VIP免费额度，只用免费次数，不消耗招募券
RUN_BLACK_MARKET_SPIRIT = True  # 普通黑市：只买灵魂商品，不花点券；每天6:00刷新
RUN_CARD_CAVE = True
CARD_CAVE_TIMES = 5        # 本次最多挑战1–5次；仅使用每日剩余免费次数
RUN_HALO = True
HALO_TARGET_SCORE = 3000  # 十绝阵奖励档位：1000 或 3000
# 十绝阵奖励次数每天恢复1次，最多存5次；执行时以服务器返回的剩余次数为准。
DEMON_TOWER_TARGET_LAYER = 0  # 0=最高已解锁层段；1=1-5、2=11-15、...、16=151-155
RUN_MANHUANG = True
# 蛮荒副本列表(按解锁顺序): 荒蛇->白泽->饕餮->混沌->穷奇->诸怀->烛龙->鲲鹏->...->北冥鲲
# 默认自动打最高已解锁关; 也可在 gui_config.py 用 MANHUANG_MID 指定具体关卡
MANHUANG_MIDS = [
    (1400101, "九江穴"), (1400102, "瑶碧山"), (1400103, "太山"),
    (1400104, "鹿吴之山"), (1400105, "谯明之河"), (1400106, "小次之山"),
    (1400107, "极渊"), (1400108, "北极柜山"), (1400109, "荒域"),
    (1400110, "圭阝山"), (1400111, "钩吾山谷"), (1400112, "洪蒙金山"),
    (1400113, "北冥"),
]
MANHUANG_MID = 0  # 0=自动选最高已解锁, 否则指定具体mid
# 蛮荒副本模式: multi=多人版(1400xxx, 宝箱掉2~4个), solo=单人版(1410xxx, 宝箱掉1~3个)
# 多人版掉落更多, 默认多人版; gui_config.py 可覆盖 MANHUANG_MODE
MANHUANG_MODE = "multi"
RUN_FLUSHOU = True
FLUSHOU_MODE = "all"       # all=用完剩余免费次数；once=每项本次仅执行一次
FLUSHOU_MIDS = [(200101, "福"), (200201, "禄"), (200301, "寿")]
# 灵魂爆刷：紧跟福禄寿执行，趁双倍 buff 窗口连刷主线最高已通关关。
#   禄星积分100~999 -> 灵魂+100% 持续30分钟（BuffReward 200201 -> BuffScene 102010）
#   周末在线第1档   -> 灵魂+100% 持续90分钟（OnlineReward 960001，周五/六/日）
RUN_SOUL_FARM = True
SOUL_FARM_ROUNDS = 20      # 主线普通关无次数限制，但 dailyCount 涨太快有封号风险，别拉满
RUN_LANDING15_REWARD = False  # 15天登录领奖：一键领取免费档已达标天数；不自动激活高级档
RUN_ACTIVITY = True
ACTIVE_XIE_SWITCHES = active_xie_switches()
ACTIVITY_PREFER = "hard"    # hard=免费次数优先噩梦; normal=普通 shared=共享
# 各活动独立开关
RUN_ACT_XINGTIAN = True  # 刑天：普通/噩梦每日共享2次免费
RUN_ACT_MONKIAN = False
RUN_ACT_DRAGON = False
RUN_ACT_GM = True
RUN_ACT_GM2 = False
RUN_ACT_CHRISTMAS = False
RUN_ACT_ZHONGYUAN = False
RUN_ACT_XWUKONG = "RUN_ACT_XWUKONG" in ACTIVE_XIE_SWITCHES
RUN_ACT_XYAOYAO = "RUN_ACT_XYAOYAO" in ACTIVE_XIE_SWITCHES
RUN_ACT_XTANG = "RUN_ACT_XTANG" in ACTIVE_XIE_SWITCHES
RUN_ACT_XLONG = "RUN_ACT_XLONG" in ACTIVE_XIE_SWITCHES
RUN_ACT_XYANGJIAN = "RUN_ACT_XYANGJIAN" in ACTIVE_XIE_SWITCHES
RUN_ACT_XBAJIE = "RUN_ACT_XBAJIE" in ACTIVE_XIE_SWITCHES
RUN_ACT_XSHASENG = "RUN_ACT_XSHASENG" in ACTIVE_XIE_SWITCHES
RUN_ACT_XBAILONG = "RUN_ACT_XBAILONG" in ACTIVE_XIE_SWITCHES
RUN_NINE_TOWER = True
RUN_XUANTA_EVENT = True  # 限时任务「玄塔有灵」：接取、免费通关一次、领奖
RUN_SKY = True            # 天树王：按界面「副本与关卡」选择，每日共享免费2次
RUN_ELITE = True           # 精英关：只刷 ELITE_MULTI_MIDS 选中的关卡，每关每天最多免费2次
ELITE_MULTI_MIDS = []      # 只刷界面明确选中的精英关
ELITE_CLAIM_FREE_CARD = True  # 每次通关后先取牌面，再翻一次免费牌
ELITE_SELL_TASK_REWARDS = False  # 精英任务领奖后出售本次发放的道具：只卖背包原本没有的新种类，已有存货与强化石保留
RUN_TEN = True             # 十殿阎罗/五毒炼狱：每日合计共享3次
RUN_NIGHTMARE_SKY = False  # 噩梦天树王：每周2次，独立于日常天树王
RUN_SKY = False
RUN_DEMON_TOWER = True
RUN_DEMON_TOWER2 = True  # 镇妖塔，独立于噩梦关卡
# 周本「本次次数」：界面可选，缺省保持原来的执行量；每次都会以服务器剩余次数封顶
MANHUANG_MAX_RUNS = 1        # 蛮荒：共享宝箱消耗次数
HALO_MAX_RUNS = 1            # 十绝阵：奖励结算次数
DEMON_TOWER_MAX_RUNS = 5     # 镇妖塔：本轮把所选层段完整打几遍（1 遍 = 从该段第1层起连打5层，扣1次）
DEMON_TOWER_FLOORS = 5       # 一次挑战固定连打5层（Tips 649/980），层数取服务器 towerIds 长度优先
DEMON_TOWER_REPLAY_WAIT = 5  # 同一层段打第2遍前先等服务器落定上一轮的推进，再重新进档选组
NIGHTMARE_SKY_MAX_RUNS = 2   # 噩梦天树王：本周免费次数
NIGHTMARE_CLAIM_FREE_CARD = True
NIGHTMARE_CARD_PAID = False  # 显式开启才允许消耗翡翠钥匙额外翻牌
NIGHTMARE_CARD_STRATEGY = 'dynamic'  # free / static / dynamic，默认动态策略
RUN_PET_TOWER = True
RUN_FREE_MAZE = True       # 造梦迷宫：每日活跃任务最多3次
FREE_MAZE_MODE = "high"   # high=高挑战次数/高通关率，low=高挑战次数/低通关率
RUN_LIVENESS = True
RUN_PERMANENT_FASHION = True
RUN_WHITE_DRAGON = True
RUN_GROWTH_BLESS = False  # 成长祝福：每日领取2小时双倍 buff；界面默认不勾选
RUN_TONGTIAN_BLESS = False  # 通天祝福：掉宝率+灵魂/经验200% buff；界面默认不勾选
RUN_CELEBRATION = False
RUN_WEEKEND_ONLINE = True  # 周末在线奖励: 仅周五/六/日, 只领 status=2
WEEKEND_WAIT_ONLINE = False  # 周末在线: 收尾等待在线时长, 领满 5 档与累计奖励
RUN_CLIMB_HIGH = True  # 重阳采菊：100分，剩余免费次数
CLIMB_HIGH_SCORE = 100
RUN_STAR_MAZE = True       # 星斗幻境: 一次通关三大层(只走免费, 不花点券/ticket)
RUN_MID_AUTUMN = True     # 中秋博饼: 免费掷骰
RUN_JIN_QIU = True        # 金秋送福: 金秋蜜意红包每日免费开箱1次
RUN_DRAGON_TREASURE_TASKS = True  # 龙宫夺宝: 领取已完成任务奖励, 不投骰
RUN_CLOUD_LADDER = True   # 夺宝云梯: 免费1次
RUN_MAGIC_RABBIT = False  # 主线追加魔玉兔，每日活动次数上限2
RUN_ACTIVITY_MONSTER = False  # 副本偶遇活动怪（火鸡烤盘/魔法水晶球…每期换皮）：标签/判据/上限全表驱动
RUN_THANK_DAY_LOGIN = False  # 感恩节-5天登录：查询与领取同一路由，只发一次，day/lastGetTime 核对
RUN_CYCLIC_TRIAL = False  # 轮回试炼：按当前存档战力逐层挑战，最多天阶伍重
PICKUP_SUPPLIES = False  # 全局逐件拾取：默认不领取萝卜/蟠桃/蓝瓶/蓝壶
RUN_RELIC_TREASURE = True  # 遗迹寻宝: 任务领奖+全图提交胜利挖宝, 只花免费残页, 窗口自动跟随配置
RUN_STOVE = True          # 聚灵池/炼丹炉: 免费炼制
RUN_WANXIANG = False        # 万象古树(1400600): 每天免费2次, 开共享宝箱
# 竞技场/斗宠大会分别控制免费次数用尽后的点券续战(20点券/场)。
# 默认均关闭; 开启时按各自次数上限执行。
ARENA_PAID_EXTRA = False
ARENA_PAID_EXTRA_TIMES = 0   # 0=不限场次, 打到点券不足为止; 也可设为具体次数上限
PET_ARENA_PAID_EXTRA = False
PET_ARENA_PAID_EXTRA_TIMES = 0
PAID_CONFIRM_BITS = "000"  # 三个确认框必须恰好为 101，点券续战才可执行

# ===== 自选关卡: None=自动最高已通关, STAGE_NEXT=自动最高已解锁关, 其它=手动指定关卡mid =====
# 判定: 服务器存档 info.dungeon[mid].passNum>0 视为已通关, 取组内最大mid。
STAGE_NEXT = -1  # 界面「自动最高已解锁关」: 已通关最高关的下一关(未通关), 全组通关后停在最高关
STAGE_OVERRIDE = {
    "forest": None,     # 神兽森林(300101~300112), 每日共享4次
    "ten": None,        # 十殿阎罗(400101~401501), 每日共享3次
    "sky": None,        # 天树王(700101/700201/700301), 每日共享2次
    "nine": None,       # 九宫玄塔(全塔), 每日共享3次, 都打在最高关
    "wanxiang": 300113, # 万象古树目前只有丹熏山
    "elite": None,      # 旧版精英单选配置；现由 ELITE_MULTI_MIDS 控制
}

# 各组关卡顺序(用于挑最高解锁关)与共享免费池
_FOREST = list(range(300101, 300113))
_TEN = [400101 + i * 100 for i in range(0, 15)]
_SKY = [700101, 700201, 700301]
# 天树王主关卡通关后还有独立BOSS房，必须进入BOSS房再结算；金鹏羽丝只在700302的10023组里
_SKY_BOSS = {700101: 700102, 700201: 700202, 700301: 700302}
_NINE_POOL = [100011, 100021, 100031, 100041, 100051, 100061, 100071, 100081, 100091,
              100101, 100102, 100103, 100104, 100105, 100106, 100107, 100108, 100109,
              100201, 100202, 100203, 100204, 100301, 100302, 100303]
NINE_TOWER_MAX = 3
# 精英/主线组: id 末位为0(30010碧玉径…30800七星殿…), 每关独立 dailyCountMax=2、不共享; BOSS关(末位1/2)不计
ELITE_STAGES = list(range(30010, 30801, 10))
ELITE_MAX = 2
# 自选关卡组: stages=可挑关卡, shared=共享计数池, max=每日免费上限, chest=是否开共享宝箱
FARM_GROUPS = [
    {"key": "forest", "stages": _FOREST, "shared": _FOREST, "max": 4, "prefix": "神兽森林", "chest": False},
    {"key": "ten",    "stages": _TEN,    "shared": _TEN,    "max": 3, "prefix": "十殿阎罗/五毒炼狱", "chest": False},
    {"key": "sky",    "stages": _SKY,    "shared": _SKY,    "max": 2, "prefix": "天树王",   "chest": False},
]
# 噩梦关卡自选: 0=自动选当前存档最高已通关噩梦关, 界面配置可覆盖
NIGHTMARE_MID = 40270
NIGHTMARE_STAGES = list(range(40010, 40271, 10))
DEVOTE_TIERS = [1]
MAX_TIMES = 30
SLEEP = 1.2
TASK_GAP = 2.0     # 小任务之间的人手模拟间隔
FIGHT_DELAY = True  # 模拟战斗延迟(2-3秒), 降低联机检测风险; 界面可关

# 界面覆盖配置：必须按运行期绝对路径加载。
# 冻结态如果用 `import gui_config`，PyInstaller 会把打包机上的旧配置编进包体，
# 导致界面勾选全部失效、只跑打包时那份配置（日常任务全不做）。
_GUI_CONFIG_PATH = None


def _load_gui_config():
    global _GUI_CONFIG_PATH
    candidates = []
    env_path = os.environ.get("ZM5_GUI_CONFIG")
    if env_path:
        candidates.append(env_path)
    if getattr(sys, "frozen", False):
        candidates.append(os.path.join(
            os.path.dirname(os.path.abspath(sys.executable)), "config", "gui_config.py"))
    candidates.append(os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "config", "gui_config.py"))
    import importlib.util
    for path in candidates:
        if not os.path.isfile(path):
            continue
        try:
            spec = importlib.util.spec_from_file_location("gui_config", path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        except Exception as exc:
            print("[配置] gui_config 加载失败(%s): %s" % (path, exc), flush=True)
            continue
        for _k in dir(module):
            if _k.isupper():
                globals()[_k] = getattr(module, _k)
        _GUI_CONFIG_PATH = path
        return
    print("[配置] 未找到 gui_config.py，按默认开关执行", flush=True)


_load_gui_config()

# 旧配置也不能启动过期活动；服务器实况优先的活动（SERVER_GATED_KEYS）不在这里
# 强制关，等执行前拿到进档状态再判：有下发用服务器，没下发回落配置包窗口。
from activity_availability import (WINDOWS as _ACTIVITY_WINDOWS,
                                   SERVER_GATED_KEYS as _SERVER_GATED_KEYS,
                                   disabled_reason as _activity_disabled_reason,
                                   window_state as _activity_window_state)
for _activity_key in _ACTIVITY_WINDOWS:
    if _activity_key in _SERVER_GATED_KEYS:
        continue
    if _activity_disabled_reason(_activity_key):
        globals()[_activity_key] = False

# 配置文件保留用户对本轮活动的勾选，但不能让旧版本配置误开其他轮换组。
# 轮换版本变了（含没有版本标记的旧配置）就按本轮默认重算：开放即勾选，
# 避免上一轮遗留的 false 让新轮换的角色一直不执行。
_CONFIG_XIE_VERSION = str(globals().get("XIE_ROTATION_VERSION", "") or "").strip()
_XIE_ROTATION_CHANGED = _CONFIG_XIE_VERSION != str(effective_version())
for _xie_key in XIE_ROLE_SWITCHES:
    if _xie_key not in ACTIVE_XIE_SWITCHES:
        globals()[_xie_key] = False
    elif _XIE_ROTATION_CHANGED:
        globals()[_xie_key] = True
    else:
        globals()[_xie_key] = bool(globals().get(_xie_key, False))

# 账号级执行由 account_run.py 逐槽拉起，覆盖 gui_config 里的固定槽位。
_slot_override = os.environ.get("ZM5_RECORD_INDEX")
if _slot_override not in (None, ""):
    _configured_slot = RECORD_INDEX
    RECORD_INDEX = int(_slot_override)
    if RECORD_INDEX != _configured_slot:
        print("[存档] 本次按账号执行改用槽 %d（配置里写的是 %d）"
              % (RECORD_INDEX, _configured_slot), flush=True)


def _display_width(text):
    """按终端显示宽度计列数：中日韩全角字符占两格，表格竖线才对得齐。"""
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in str(text))


def _pad(text, width):
    text = str(text)
    return text + " " * max(0, width - _display_width(text))


def _print_table(header, rows, prefix=""):
    """打印 `a | b | c` 对齐表格；最后一列不补空格。"""
    widths = [max(_display_width(row[i]) for row in [header] + rows)
              for i in range(len(header) - 1)]

    def line(row):
        print(prefix + " | ".join([_pad(row[i], widths[i]) for i in range(len(widths))]
                                  + [row[-1]]))

    line(header)
    for row in rows:
        line(row)


def _role_text(role):
    if not isinstance(role, dict) or not role:
        return "-"
    return "%s Lv%s" % (role.get("name"), role.get("level"))


def _role_identity(role):
    """(名字, 等级) 用于核对实际进入的存档；缺少名字时返回 None。"""
    if not isinstance(role, dict):
        return None
    name = role.get("name")
    if not name:
        return None
    return (str(name), str(role.get("level", "")))


def _same_role(expected, entered):
    """名字必须一致；任一侧缺等级时只比名字。"""
    if expected is None or entered is None or expected[0] != entered[0]:
        return False
    return not expected[1] or not entered[1] or expected[1] == entered[1]


def _format_ids(ids):
    return " / ".join("Lv%s %s" % (level, name) if level else name
                      for name, level in sorted(ids, key=lambda row: row[0]))


def list_slots(flow, record_index=None, quiet=False):
    """枚举账号全部存档槽(connector.roleHandler.getUserInfo), 打印表格, 返回 {index: {p1,p2,status}}。
    0=空槽 1=有角色 3=冻结; p1/p2 为该槽双角色位。
    quiet=True 时不打印表格（长连接复用模式下存档列表每次都一样，没必要刷屏）。"""
    r = flow.request("connector.roleHandler.getUserInfo", {})
    u = r.get("user", r) if isinstance(r, dict) else {}
    records = u.get("records") or []
    selected = RECORD_INDEX if record_index is None else int(record_index)
    name = u.get("name")
    slots = {}
    rows = []
    for rec in records:
        st = {0: "空", 1: "有", 3: "冻结"}.get(rec.get("status"), str(rec.get("status")))
        p1, p2 = rec.get("p1"), rec.get("p2")
        slots[rec.get("index")] = {"p1": _role_text(p1), "p2": _role_text(p2),
                                   "p1_name": p1.get("name") if isinstance(p1, dict) else None,
                                   "p2_name": p2.get("name") if isinstance(p2, dict) else None,
                                   "p1_id": _role_identity(p1), "p2_id": _role_identity(p2),
                                   "status": rec.get("status")}
        current = str(rec.get("index")) == str(selected)
        rows.append((str(rec.get("index")), _role_text(p1), _role_text(p2),
                     st + (" ← 本次" if current else "")))
    if not quiet:
        print("== 存档列表（%s%d 槽）==" % ("%s · " % name if name else "", len(records)))
        _print_table(("槽位", "角色1", "角色2", "状态"), rows)
    return slots


def login(record_index=None):
    slot_index = RECORD_INDEX if record_index is None else int(record_index)
    if not 0 <= slot_index <= 7:
        raise ValueError("存档槽位须为 0～7")
    flow = attach.resident_flow(UID)
    resident = flow is not None
    if not resident:
        token = fetch_game_token(UID, USERNAME, COOKIES)
        flow = GameLoginFlow(uid=UID, token=token, proto_cache_path=PROTO_CACHE_FILE)
    for ip in GATE_IPS:
        try:
            host, port = flow.query_entry(ip, PORT)
            flow.auth(host, port)
            # 先确定号+存档, 再进对应槽位；复用长连接时列表与上次相同，不重复打印
            table = list_slots(flow, slot_index, quiet=resident)
            ent = flow.request("connector.entryHandler.entry",
                               {"index": slot_index, "userAgent": flow.user_agent})
            if not isinstance(ent, dict) or not isinstance(ent.get("info"), dict) \
                    or ent.get("error") or ent.get("code", 200) != 200:
                raise RuntimeError("进入存档槽位 %d 失败: %s" % (slot_index, ent))
            info = ent["info"]
            # 在线类任务的服务器进度只含往日已结算时长，本局时长按进游戏起点补算
            flow.session_start = time.monotonic()
            expected = table.get(slot_index) or {}
            expected_ids = {expected.get("p1_id"), expected.get("p2_id")} - {None}
            entered_ids = {_role_identity(info.get("p1")),
                           _role_identity(info.get("p2"))} - {None}
            if expected_ids and entered_ids:
                if not any(_same_role(want, got)
                           for want in expected_ids for got in entered_ids):
                    message = ("[存档校验] 槽位不一致：请求槽位 %d 应为 %s，实际进入 %s。"
                               "已停止该槽，避免操作错存档。"
                               % (slot_index, _format_ids(expected_ids),
                                  _format_ids(entered_ids)))
                    print(message, flush=True)
                    raise SystemExit(message)
            else:
                expected_names = {expected.get("p1_name"), expected.get("p2_name")} - {None, ""}
                entered_name = info.get("name")
                if expected_names and entered_name:
                    if entered_name not in expected_names:
                        message = ("[存档校验] 槽位不一致：请求槽位 %d 应为 %s，"
                                   "实际存档名为 %s。已停止该槽，避免操作错存档。"
                                   % (slot_index, " / ".join(sorted(expected_names)),
                                      entered_name))
                        print(message, flush=True)
                        raise SystemExit(message)
                else:
                    print("[存档校验] 槽位 %d 缺少角色信息，无法核对，请人工确认。"
                          % slot_index)
            roles = " / ".join(
                text for text in (_role_text(info.get("p1")), _role_text(info.get("p2")))
                if text != "-")
            print("%s已进入存档槽 %d：%s"
                  % ("复用已挂连接，" if resident else "", slot_index,
                     roles or info.get("name") or "未知角色"),
                  flush=True)
            return flow, info
        except Exception as e:
            print(ip, "失败:", e); flow.disconnect()
    raise SystemExit("登录失败")


def account_slot_details():
    """认证后读取存档列表，返回状态为“有角色”的槽位明细；不进任何存档。"""
    flow = attach.resident_flow(UID)
    if flow is None:
        token = fetch_game_token(UID, USERNAME, COOKIES)
        flow = GameLoginFlow(uid=UID, token=token, proto_cache_path=PROTO_CACHE_FILE)
    try:
        for ip in GATE_IPS:
            try:
                host, port = flow.query_entry(ip, PORT)
                flow.auth(host, port)
                result = flow.request("connector.roleHandler.getUserInfo", {})
                user = result.get("user", result) if isinstance(result, dict) else {}
                records = user.get("records") or []
                print("[账号执行] 账号 %s · %d 个存档槽"
                      % (user.get("name") or USERNAME, len(records)))
                available = []
                rows = []
                for rec in sorted(records, key=lambda row: int(row.get("index") or 0)):
                    index = rec.get("index")
                    if index is None:
                        continue
                    status = rec.get("status")
                    state = {0: "空", 1: "有角色", 3: "冻结"}.get(status, str(status))
                    p1, p2 = rec.get("p1") or {}, rec.get("p2") or {}
                    rows.append((str(index), _role_text(p1), _role_text(p2), state))
                    if status == 1:
                        available.append({"index": int(index), "p1": p1, "p2": p2,
                                          "status": status})
                _print_table(("槽位", "角色1", "角色2", "状态"), rows, "[账号执行] ")
                return available
            except Exception as e:
                print(ip, "失败:", e)
                flow.disconnect()
        raise RuntimeError("连接游戏服失败")
    finally:
        try:
            flow.disconnect()
        except Exception:
            pass


def _dungeon_rec(info, mid):
    rec = info.get("dungeon", {}).get(str(mid))
    return rec if isinstance(rec, dict) else None


def _dungeon_dcount(info, mid):
    rec = _dungeon_rec(info, mid)
    return rec.get("dailyCount", 0) if rec else 0


def quota_remain(info, shared, free_max):
    """共享池剩余免费次数; free_max<0 表示无上限(返回 None)。"""
    if free_max is None or free_max < 0:
        return None
    return free_max - sum(_dungeon_dcount(info, m) for m in shared)


def pick_highest_cleared(info, stages):
    """组内 passNum>0(已解锁可打) 的最高关卡; 一个都没打过就回退第一关。"""
    avail = [m for m in stages if (lambda r: r and r.get("passNum", 0) > 0)(_dungeon_rec(info, m))]
    return max(avail) if avail else stages[0]


def pick_next_stage(info, stages):
    """最高已解锁关: 已通关最高关的下一关; 一关未过取第一关, 全组通关停在最高关。"""
    cleared = [m for m in stages if ((_dungeon_rec(info, m) or {}).get("passNum") or 0) > 0]
    if not cleared:
        return stages[0]
    return stages[min(stages.index(max(cleared)) + 1, len(stages) - 1)]


def resolve_stage_pick(info, stages, value):
    """界面选关值 -> 本轮关卡: 0/None=最高已通关, STAGE_NEXT=最高已解锁, 其它=指定关。"""
    if int(value or 0) == STAGE_NEXT:
        return pick_next_stage(info, stages)
    return int(value) if value else pick_highest_cleared(info, stages)


def _selected_equipment_hit(flow, row):
    """今日第一关选中部位是否命中装备缺口；读不到一律回落材料关（fail-safe）。"""
    parts = {p["slot"] for p in (row.get("parts") or []) if p.get("short")}
    stage_id = str(row.get("stageId") or "")
    if flow is None or not parts:
        return False
    try:
        import pet_overview_data as pod
    except Exception as exc:
        print("[自动推荐] 载入宠物数据失败，改打材料关：%s" % exc, flush=True)
        return False
    selected = None
    for attempt in range(1, 3):
        try:
            response = flow.request("scene.copyHandler.getSelectMonster", {})
        except Exception as exc:
            print("[自动推荐] 读取神兽森林今日选中怪异常(第%d次)：%s" % (attempt, exc),
                  flush=True)
            response = None
        chosen = response.get("selectMonster") if isinstance(response, dict) else None
        if isinstance(chosen, dict) and chosen:
            selected = chosen
            break
    if selected is None:
        print("[自动推荐] 今日选中怪回包为空，改打材料关", flush=True)
        return False
    today = pod.selected_parts(selected, stage_id)
    hit = parts & today
    if hit:
        labels = "、".join(pod.SLOT_LABELS.get(slot, slot) for slot in sorted(hit))
        print("[自动推荐] 今日第一关选中部位命中装备缺口：%s" % labels, flush=True)
        return True
    labels = "、".join(pod.SLOT_LABELS.get(slot, slot) for slot in sorted(today))
    print("[自动推荐] 今日第一关选中%s，与装备缺口不符，改打材料关"
          % (labels or "完全体（不掉装备）"), flush=True)
    return False


def apply_auto_recommend(info, flow=None):
    """按本存档的养成推荐覆盖本轮已启用任务的自选关卡（只改参数，不改变勾选）。

    推荐与界面同源：神兽森林优先补装备缺口（前三只空部位且背包无备件时打第一关，
    执行前用 getSelectMonster 核对今日选中部位）。材料关按战力顺序逐只补最低阶装备：
    背包够的先自动进阶，按回包更新后重算，仍不足才打对应材料关。
    十殿阎罗取有推荐且等级可进的第一个角色，九宫玄塔取法宝缺口首选。
    读不到推荐或等级不够的组沿用界面选择，日志里一行说清。
    """
    enabled = {k for k in globals() if k.startswith("RUN_") and globals().get(k) is True}
    applied = []

    if "RUN_FOREST" in enabled:
        try:
            import pet_overview_run
            if flow is not None:
                import pet_equipment_advance
                info, advance_result = pet_equipment_advance.auto_advance_ready(flow, info)
                if advance_result["advanced"]:
                    applied.append("灵宠装备自动进阶 %d 件" % len(advance_result["advanced"]))
                if advance_result.get("stopped"):
                    print("[自动推荐] 灵宠进阶未能确认全部完成，本轮森林不选关：%s"
                          % "；".join(advance_result["failed"]), flush=True)
                    if applied:
                        print("[自动推荐] " + "；".join(applied), flush=True)
                    STAGE_OVERRIDE["forest"] = 0
                    return applied
            payload = pet_overview_run.state_only(info, RECORD_INDEX) or {}
            rows = ((payload.get("plan") or {}).get("recommend")) or []
            picked = None
            for row in rows:
                if not (row.get("levelOk") and row.get("stageId")):
                    continue
                if row.get("kind") == "equipment" and not _selected_equipment_hit(flow, row):
                    continue
                picked = row
                break
            if picked:
                STAGE_OVERRIDE["forest"] = int(picked["stageId"])
                if picked.get("kind") == "equipment":
                    detail = "、".join("%s缺%d" % (p["slotLabel"], p["short"])
                                      for p in picked.get("parts") or [])
                    applied.append("神兽森林 %s（装备优先：%s）"
                                   % (picked.get("stageName"), detail))
                else:
                    applied.append("神兽森林 %s（最低阶：%s）"
                                   % (picked.get("stageName"),
                                      "、".join(picked.get("petNames") or [])))
        except Exception as exc:
            print("[自动推荐] 神兽森林推荐计算失败，本轮森林不选关：%s" % exc, flush=True)
            if applied:
                print("[自动推荐] " + "；".join(applied), flush=True)
            STAGE_OVERRIDE["forest"] = 0
            return applied

    if "RUN_TEN" in enabled:
        try:
            import heart_data
            roles = (heart_data.state(info, RECORD_INDEX) or {}).get("roles") or []
            for role in roles:
                rec = role.get("recommendTen") or {}
                if rec.get("stageId") and rec.get("levelOk"):
                    STAGE_OVERRIDE["ten"] = int(rec["stageId"])
                    applied.append("十殿阎罗 %s" % rec.get("stageName"))
                    break
        except Exception as exc:
            print("[自动推荐] 十殿阎罗推荐计算失败，沿用界面选择：%s" % exc, flush=True)

    if "RUN_NINE_TOWER" in enabled:
        try:
            import magicweapon_run
            payload = magicweapon_run.state_only(info, RECORD_INDEX) or {}
            primary = (payload.get("nineRecommend") or {}).get("primary")
            if primary and primary.get("stageId"):
                STAGE_OVERRIDE["nine"] = int(primary["stageId"])
                applied.append("九宫玄塔 %s" % primary.get("stageName"))
        except Exception as exc:
            print("[自动推荐] 九宫玄塔推荐计算失败，沿用界面选择：%s" % exc, flush=True)

    if applied:
        print("[自动推荐] 存档槽 %d 本轮按养成推荐选关：%s" % (int(RECORD_INDEX), "、".join(applied)),
              flush=True)
    else:
        print("[自动推荐] 本存档没有可用的养成推荐，自选关卡沿用界面选择。", flush=True)


_ELITE_TASK_ROWS = None


def _elite_task_rows():
    global _ELITE_TASK_ROWS
    if _ELITE_TASK_ROWS is None:
        try:
            from runtime_paths import static_table
            with open(static_table("elite_daily_tasks.json"), encoding="utf-8-sig") as stream:
                _ELITE_TASK_ROWS = json.load(stream)
        except Exception as exc:
            print("[精英任务] 读取任务关卡表失败: %s" % exc)
            _ELITE_TASK_ROWS = []
    return _ELITE_TASK_ROWS


def _elite_task_mids():
    """有日常任务的精英关。自动选关只在这些关里挑，接了才做得了。"""
    return {int(row["mid"]) for row in _elite_task_rows()}


def _elite_task_name(mid):
    for row in _elite_task_rows():
        if int(row["mid"]) == int(mid):
            return row.get("name") or ""
    return ""


_ELITE_STAGE_NAMES = None


def _elite_stage_name(mid):
    """关卡名表包含 1–80 全部精英关；日常任务表只有第 4 关起，推图日志要用关卡名。"""
    global _ELITE_STAGE_NAMES
    if _ELITE_STAGE_NAMES is None:
        try:
            from toolbox_core import _ELITE_STAGES as rows
            _ELITE_STAGE_NAMES = {int(row["mid"]): row.get("name") or "" for row in rows}
        except Exception:
            _ELITE_STAGE_NAMES = {}
    return _ELITE_STAGE_NAMES.get(int(mid), "")


def _elite_label(mid):
    name = _elite_task_name(mid) or _elite_stage_name(mid)
    if name.startswith("精英"):
        name = name[2:]
    return "%s %s" % ((int(mid) - 30000) // 10, name) if name else str(mid)


def elite_progress(info):
    """按存档 dungeon[mid].passNum>0 判断精英进度；整张表都没有记录时算「读不到」。"""
    dungeon = info.get("dungeon") or {}
    cleared = [m for m in ELITE_STAGES
               if int((_dungeon_rec(info, m) or {}).get("passNum") or 0) > 0]
    return {"cleared": len(cleared), "total": len(ELITE_STAGES),
            "highest": cleared[-1] if cleared else 0,
            "clearedMids": cleared,
            "unknown": not any(str(m) in dungeon for m in ELITE_STAGES)}


_STONE_MIDS_CACHE = {}


def stone_elite_mids(info):
    """按当前存档的装备强化等级选强化石关；同一次执行每个槽只算一次。

    账号级执行时每个槽各用各的存档，不能沿用界面上当前槽的选关。
    """
    key = int(globals().get("RECORD_INDEX") or 0)
    if key in _STONE_MIDS_CACHE:
        return _STONE_MIDS_CACHE[key]
    mids = []
    if ELITE_STONE_AUTO:
        try:
            from refine_stone_data import state as refine_stone_state
            report = refine_stone_state(info, key)
            off = {int(mid) for mid in ELITE_STONE_OFF or []}
            mids = [int(mid) for mid in (report.get("mids") or []) if int(mid) not in off]
            if mids:
                print("[精英] 强化石自动选关（按本槽装备）：%d 关" % len(mids), flush=True)
            elif report.get("reason"):
                print("[精英] 强化石自动选关：" + str(report["reason"]), flush=True)
        except Exception as exc:
            print("[精英] 强化石选关计算失败：%s" % type(exc).__name__, flush=True)
    _STONE_MIDS_CACHE[key] = mids
    return mids


def elite_push_plan(info):
    """精英推图区间：主线第 N 关对应精英 30000+10N，精英只解锁到主线进度。

    mids 是该区间内尚未通关的关（升序）：精英是逐关解锁的，必须从低往高打。
    主线记录读不到时 unknown=True，不猜区间。
    """
    try:
        from main_progress import MIDS as main_mids, state as main_state
    except Exception as exc:
        return {"frontier": 0, "mainMax": 0, "mids": [], "unknown": True,
                "reason": "读取主线关卡表失败：%s" % type(exc).__name__}
    dungeon = info.get("dungeon") or {}
    if not any(str(mid) in dungeon for mid in main_mids):
        return {"frontier": 0, "mainMax": 0, "mids": [], "unknown": True,
                "reason": "存档没有主线通关记录"}
    cleared = main_state(info)["cleared"]
    if not cleared:
        return {"frontier": 0, "mainMax": 0, "mids": [], "unknown": False,
                "reason": ""}
    main_max = max(main_mids.index(mid) + 1 for mid in cleared)
    frontier = 30000 + 10 * main_max
    mids = [mid for mid in ELITE_STAGES if mid <= frontier
            and int((_dungeon_rec(info, mid) or {}).get("passNum") or 0) <= 0]
    return {"frontier": frontier, "mainMax": main_max, "mids": mids,
            "unknown": False, "reason": ""}


def auto_elite_plan(info, limit=None):
    """倒序挑出本轮自动接取/刷取的精英关，同时记下被今日次数挡掉的关。

    N 与 VIP 每日任务接取上限同源（3/4/5 关），接取机会够几关就选几关；
    次数用完的关仍按原规则跳过，但回传给界面，说明为什么没有从最高关开始。
    """
    n = int(limit) if limit is not None else quota_from_info(info)["limit"]
    if n <= 0:
        return {"limit": 0, "picked": [], "skipped": []}
    task_mids = _elite_task_mids()
    picked, skipped = [], []
    for mid in reversed(ELITE_STAGES):
        if len(picked) >= n:
            break
        if mid not in task_mids:
            continue
        if int((_dungeon_rec(info, mid) or {}).get("passNum") or 0) <= 0:
            continue
        if _dungeon_dcount(info, mid) >= ELITE_MAX:
            skipped.append(mid)
            continue
        picked.append(mid)
    return {"limit": n, "picked": picked, "skipped": skipped}


def auto_elite_mids(info, limit=None):
    """自动选关结果（已跳过今日次数用尽的关）；limit 为空时按 VIP 接取上限。

    次数用尽的关跳过，重复执行时会自然顺延到下一关，不会接一个做不完的任务。
    """
    return auto_elite_plan(info, limit)["picked"]


NIGHTMARE_CHEST_MAX = 2  # 噩梦共享宝箱本轮最多打 2 次
WANXIANG_MAX = 2         # 万象古树共享宝箱免费 2 次/天


def _treasure_remain(info, treasure_id):
    rec = (info.get("dungeonTreasure") or {}).get(str(treasure_id)) or {}
    return int(rec.get("remainCnt") or 0)


def _pool_used(info, shared):
    return sum(_dungeon_dcount(info, mid) for mid in shared)


def daily_quota_report(info, selection=None):
    """只读存档数据，算出日常副本今日免费次数与本轮真正会打的关卡，一条请求都不发。

    selection 是界面当前的选择：{"elite_mids": [...], "stages": {组key: mid},
    "nightmare_mid": int}；mid<=0 表示自动选关：0 按本存档最高已通关关卡解析，
    -1（STAGE_NEXT）按最高已解锁关（已通关+1）解析。
    计数口径与执行时完全一致：共享池看 dungeon[mid].dailyCount，噩梦与万象看
    dungeonTreasure.remainCnt，灵宠试炼看 petDungeonSetting.dungeonHistory。

    autoMid 是留空时本存档的自动选关结果，nextMid 是「已解锁关」的结果；
    界面改选关卡时用这两个字段本地重算展示，不需要重新进入存档。
    """
    sel = selection or {}
    picked = sel.get("stages") or {}
    report = {}

    groups = [(g["key"], "RUN_" + g["key"].upper(), g["stages"], g["shared"], g["max"])
              for g in FARM_GROUPS]
    # 九宫玄塔的任务键不是 RUN_NINE，单独给出
    groups.append(("nine", "RUN_NINE_TOWER", _NINE_POOL, _NINE_POOL, NINE_TOWER_MAX))
    for key, task_key, stages, shared, cap in groups:
        mid = int(picked.get(key) or 0)
        auto_mid = pick_highest_cleared(info, stages)
        next_mid = pick_next_stage(info, stages)
        report[task_key] = {
            "remain": max(0, cap - _pool_used(info, shared)),
            "max": cap, "unit": "次",
            "mid": resolve_stage_pick(info, stages, mid), "auto": mid <= 0,
            "autoMid": auto_mid, "nextMid": next_mid,
        }

    mids = [int(m) for m in (sel.get("elite_mids") or [])]
    progress = elite_progress(info)
    plan = auto_elite_plan(info)
    push = elite_push_plan(info)
    push_ready = [mid for mid in push["mids"] if _dungeon_dcount(info, mid) < ELITE_MAX]
    push_skipped = [mid for mid in push["mids"] if _dungeon_dcount(info, mid) >= ELITE_MAX]
    report["RUN_ELITE"] = {
        "remain": sum(max(0, ELITE_MAX - _dungeon_dcount(info, m)) for m in mids),
        "max": ELITE_MAX * len(mids), "unit": "次",
        "stageMax": ELITE_MAX,
        "stageRemain": {str(m): max(0, ELITE_MAX - _dungeon_dcount(info, m))
                        for m in ELITE_STAGES},
        # 进度与自动选关都来自同一次存档读取，界面不必再为勾选变化重新登录
        "cleared": progress["cleared"], "total": progress["total"],
        "highest": progress["highest"], "progressUnknown": progress["unknown"],
        "clearedMids": progress["clearedMids"],
        # 自动选关数量与 VIP 接取上限一致；skipped 是今日次数用完被跳过的关
        "autoMids": plan["picked"], "autoLimit": plan["limit"],
        "autoSkipped": plan["skipped"],
        # 推图区间来自主线进度：frontier 是主线最高通关关对应的精英关
        "pushMids": push_ready, "pushSkipped": push_skipped,
        "pushFrontier": push["frontier"], "pushMainMax": push["mainMax"],
        "pushUnknown": push["unknown"], "pushReason": push["reason"],
    }

    nightmare_mid = int(sel.get("nightmare_mid") or 0)
    auto_nightmare = next((m for m in reversed(NIGHTMARE_STAGES)
                           if (_dungeon_rec(info, m) or {}).get("passNum", 0) > 0), 0)
    next_nightmare = pick_next_stage(info, NIGHTMARE_STAGES)
    report["RUN_DEMON_TOWER"] = {
        "remain": min(NIGHTMARE_CHEST_MAX, _treasure_remain(info, 1400200)),
        "max": NIGHTMARE_CHEST_MAX, "unit": "次",
        "mid": resolve_stage_pick(info, NIGHTMARE_STAGES, nightmare_mid),
        "auto": nightmare_mid <= 0,
        "autoMid": auto_nightmare, "nextMid": next_nightmare,
    }

    wanxiang_mid = int(picked.get("wanxiang") or 0)
    report["RUN_WANXIANG"] = {
        "remain": min(WANXIANG_MAX, _treasure_remain(info, 1400600)),
        "max": WANXIANG_MAX, "unit": "次",
        "mid": wanxiang_mid if wanxiang_mid > 0 else 300113,
        "auto": wanxiang_mid <= 0,
        "autoMid": 300113, "nextMid": 300113,
    }

    pet = info.get("petDungeonSetting") or {}
    layer = int(pet.get("layerId") or 1)
    hist = pet.get("dungeonHistory") or {}
    report["RUN_PET_TOWER"] = {
        "remain": len([s for s in _pet_layer_stages(layer)
                       if int((hist.get(str(s)) or {}).get("dailyCnt") or 0) <= 0]),
        "max": 6, "unit": "关", "layer": layer,
    }

    # 副本偶遇活动怪：dungeonActivityCnt 是所有「副本偶遇活动怪」共用的今日计数，
    # 稀疏字典缺键 = 今日 0 个。上限和活动怪在同一批配置表里，表没跟上本期活动时
    # daily_max() 返回 None，这时只报已夺回数量，不拿旧上限算剩余。
    if _activity_window_state("RUN_ACTIVITY_MONSTER") == "open":
        from activity_monster_config import daily_max as _activity_daily_max
        cnt = int((info.get("everyDaySetting") or {}).get("dungeonActivityCnt") or 0)
        cap = _activity_daily_max()
        item = {"cnt": cnt, "unit": "个"}
        if cap is not None:
            item.update(max=cap, remain=max(0, cap - cnt),
                        text="已夺回 %d/%d 个" % (cnt, cap))
        else:
            item["text"] = "已夺回 %d 个" % cnt
        report["RUN_ACTIVITY_MONSTER"] = item

    # 轮回试炼：进度与战力都来自同一次进档；没有每日次数，显示已通层数、
    # 下一层的战力门槛和可领奖励数，执行时再按同一口径逐层判断。
    if _activity_window_state("RUN_CYCLIC_TRIAL") == "open":
        from cyclic_trial import report as _cyclic_report
        report["RUN_CYCLIC_TRIAL"] = _cyclic_report(info)

    # 妖王普通招募：次数 n 由 VIP 等级决定，界面拿它显示「普通招募n次」。
    # entry 的 everyDaySetting 是稀疏的：今日没招募过时不带 monsterCardLottery，
    # 客户端 EveryDaySetting/MCLPropView 也用 `|| 0` 兜底，所以缺失按今日 0 次。
    counts = (info.get("everyDaySetting") or {}).get("monsterCardLottery")
    counts = counts if isinstance(counts, dict) else {}
    try:
        vip, quota = _vip_free_quota(info)
    except RuntimeError:
        vip = quota = None
    if quota is not None:
        used = int(counts.get("freeNum_1") or 0)
        report["RUN_MONSTER_CARD_LOTTERY"] = {
            "remain": max(0, quota - used), "max": quota, "unit": "次",
            "vip": vip, "used": used,
            "totalUsed": int(counts.get("limit_1") or 0),
        }
    return report


_SKY_NEED_LEVEL = None


def _sky_need_levels():
    """天树王三关的进入等级(来自 feature_config/Dungeon.json 的 needLevel)。"""
    global _SKY_NEED_LEVEL
    if _SKY_NEED_LEVEL is None:
        from runtime_paths import find_table
        path = find_table("feature_config", "Dungeon.json")
        try:
            with open(path, encoding="utf-8") as f:
                cfg = json.load(f)
            _SKY_NEED_LEVEL = {mid: int((cfg.get(str(mid)) or {}).get("needLevel") or 0)
                               for mid in _SKY}
        except (OSError, ValueError, TypeError):
            _SKY_NEED_LEVEL = {}
    return _SKY_NEED_LEVEL


def pick_sky_stages(info):
    """天树王选关: 已通关或等级达标的关卡, 按 mid 从高到低返回(供失败降级)。"""
    levels = _sky_need_levels()
    level = max(int((info.get(p) or {}).get("level") or 0) for p in ("p1", "p2"))
    picked = [mid for mid in _SKY
              if int((_dungeon_rec(info, mid) or {}).get("passNum") or 0) > 0
              or (mid in levels and level >= levels[mid])]
    return sorted(picked, reverse=True) if picked else [_SKY[0]]


_NEED_LEVEL = None


def _need_level(mid):
    """单关进入等级（feature_config/Dungeon.json 的 needLevel）；读不到按 0 处理。"""
    global _NEED_LEVEL
    if _NEED_LEVEL is None:
        from runtime_paths import find_table
        try:
            with open(find_table("feature_config", "Dungeon.json"), encoding="utf-8") as f:
                cfg = json.load(f)
            _NEED_LEVEL = {int(key): int((row or {}).get("needLevel") or 0)
                           for key, row in cfg.items() if str(key).isdigit()}
        except (OSError, ValueError, TypeError):
            _NEED_LEVEL = {}
    return _NEED_LEVEL.get(int(mid), 0)


def forest_selected_materials(flow):
    """读取本轮选中怪物，只显示当前选中的奖励位置和材料。"""
    response = flow.request("scene.copyHandler.getSelectMonster", {})
    selected = response.get("selectMonster") if isinstance(response, dict) else None
    if not isinstance(selected, dict):
        print("[神兽森林] 读取选中怪物失败: %s" % response)
        return
    from runtime_paths import static_table
    catalog_path = static_table("forest_rewards.json")
    try:
        with open(catalog_path, encoding="utf-8") as f:
            catalog = json.load(f)
    except (OSError, ValueError) as exc:
        print("[神兽森林] 材料对照表读取失败: %s" % exc)
        return
    for mid in _FOREST:
        row = catalog.get(str(mid), {})
        positions = row.get("positions") or []
        chosen = selected.get(str(mid)) or {}
        fixed_rewards = ("护盔", "护甲", "爪套", "蹄甲", "全强化石（无固定装备）")
        current = [(index, pos) for index, pos in enumerate(positions[:5], 1)
                   if pos.get("monster_id") in chosen]
        if not current:
            print("[神兽森林] %s %s：未返回当前奖励位置" % (mid, row.get("name", "")))
            continue
        for index, pos in current:
            materials = "、".join(item["name"] for item in pos.get("materials") or []) or "配置未列出"
            part = (pos.get("position") or "").split("-", 1)[-1] or pos.get("monster_id")
            if index == 5:
                part = "完全体"
            print("[神兽森林] %s %s：位置%d %s [%s]，材料：%s" %
                  (mid, row.get("name", ""), index, part,
                   fixed_rewards[index - 1], materials))
    print("[神兽森林] 提示：只有通关一次或者每日刷新后，才能更新该位置的掉落。")


def sweep_forest(flow, info, mid):
    """只使用已有速通能量和神兽森林剩余免费次数。"""
    rec = _dungeon_rec(info, mid)
    if not rec or int(rec.get("passNum") or 0) <= 0:
        print("[神兽森林] %s 尚未通关，不能扫荡" % mid)
        return {}
    energy = int(info.get("sweepEnergy") or 0)
    completed = 0
    bag = defaultdict(int)
    while quota_remain(info, _FOREST, 4) > 0:
        if energy < 10:
            print("[神兽森林] 速通能量不足10，停止扫荡（不使用点券补足）")
            break
        result = flow.request("scene.copyHandler.sweep",
                              {"mid": mid, "type": 0, "passNum": rec["passNum"]})
        if not isinstance(result, dict) or result.get("code") != 200 or result.get("error"):
            print("[神兽森林] 扫荡停止: %s" % result)
            break
        consume = result.get("consume") or []
        if any(item.get("subType") == "ticket" for item in consume if isinstance(item, dict)):
            raise RuntimeError("[神兽森林] 扫荡出现非预期点券消耗，已停止")
        server_rec = result.get("dungeon") or {}
        if server_rec.get("id") == mid:
            rec.update(server_rec)
        else:
            rec["dailyCount"] = int(rec.get("dailyCount") or 0) + 1
        energy_left = next((item.get("remian") for item in consume
                            if isinstance(item, dict) and item.get("subType") == "sweepEnergy"
                            and item.get("remian") is not None), None)
        energy = int(energy_left) if energy_left is not None else energy - 10
        info["sweepEnergy"] = energy
        completed += 1
        _agg_drops(bag, result.get("give"))
        print("[神兽森林] 第%d次扫荡成功，剩余速通能量%d，奖励=%s" %
              (completed, energy, result.get("give") or result.get("drops")))
        time.sleep(SLEEP)
    print("[神兽森林] 本次扫荡%d次" % completed)
    return dict(bag)


def claim_vip_gift(flow, info):
    level = int((info.get("vip") or {}).get("level") or 0)
    if level <= 0:
        print("[VIP礼包] 当前没有VIP等级，跳过")
        return
    from runtime_paths import find_table
    with open(find_table("feature_config", "VIP.json"), encoding="utf-8") as stream:
        row = json.load(stream).get(str(level)) or {}
    gift_id = int(row.get("giftBagId") or 0)
    if gift_id <= 0:
        raise RuntimeError("VIP%s未配置每日礼包ID" % level)
    print("[VIP礼包] level=%s 每日giftId=%s" % (level, gift_id))
    reply = flow.request("scene.giftHandler.getGift", {"giftId": gift_id})
    if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
        print("[VIP礼包] 领取未成功：%s" % (reply.get("error") if isinstance(reply, dict) else reply))
        return
    print("[VIP礼包] 领取成功：%s" % reply.get("give"))
    for key in ("everyDaySetting", "everyWeekSetting", "gift"):
        if isinstance(reply.get(key), dict):
            info.setdefault(key, {}).update(reply[key])
    return reply


def do_devote(flow):
    for tid in DEVOTE_TIERS:
        for _ in range(MAX_TIMES):
            r = flow.request("scene.leagueHandler.leagueDevote", {"devoteId": tid})
            err = r.get("error") if isinstance(r, dict) else None
            if err:
                print("[贡献] 档%s 停止: %s" % (tid, err)); break
            print("[贡献] 档%s 成功: %s" % (tid, r.get("give")))
            time.sleep(SLEEP)


def _is_money_err(r):
    """是否命中点券/ticket/元宝等付费扣费错误(命中即停, 绝不静默扣费)。"""
    if not isinstance(r, dict):
        return False
    err = r.get("error")
    return err is not None and any(h in str(err) for h in ("点券", "ticket", "票", "元宝", "支付", "扣费"))


ARENA_MONEY_FIELDS = {"arena": "arenaMoney", "petArena": "petArenaMoney"}


def claim_arena_reward(flow, handler, label, info):
    """竞技场/斗宠大会上届领奖：只发一次 getReward，不重发、不中断日常。

    give 为空是"上届没有奖励"的正常回包；有发放时按 give 打印名次与奖励，
    并重读一次存档核对对抗币余额，余额没对上只标记未确认，不再次领取。
    """
    reply = flow.request("scene.%sHandler.getReward" % handler, {})
    if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
        detail = reply.get("error") or reply.get("code") if isinstance(reply, dict) else reply
        print("[%s] WARN 上届领奖未完成：%s；本轮不重试" % (label, detail), flush=True)
        return
    give = reply.get("give") or []
    if not give:
        print("[%s] WARN 上届没有奖励" % label, flush=True)
        return
    field = ARENA_MONEY_FIELDS[handler]
    rank, money, rewards = None, 0, []
    for item in give:
        if not isinstance(item, dict):
            continue
        if item.get("type") == "prevRank":
            try:
                rank = int(item.get("count"))
            except (TypeError, ValueError):
                pass
            continue
        rewards.append("%s×%s" % (item_labels.reward_name(item.get("subType", item.get("id"))),
                                  item.get("count")))
        if item.get("type") == "coin" and item.get("subType") == field:
            money += int(item.get("count") or 0)
    season = ""
    try:
        home = flow.request("scene.%sHandler.getArenaInfo" % handler, {})
        if isinstance(home, dict) and int(home.get("index") or 0) > 0:
            season = "（第%d届）" % (int(home["index"]) - 1)
    except Exception:
        pass
    print("[%s] 上届%s领奖：排名%s，奖励 %s" % (
        label, season, "第%s" % rank if rank is not None else "未知",
        "、".join(rewards) or "无"), flush=True)
    if not money:
        return
    try:
        fresh = flow.request("connector.entryHandler.entry",
                             {"index": RECORD_INDEX, "userAgent": flow.user_agent})
        after = (fresh.get("info") or {}).get(field) if isinstance(fresh, dict) else None
    except Exception:
        after = None
    before = info.get(field) if isinstance(info, dict) else None
    if after is None:
        print("[%s] WARN 奖励回包 +%d，但重读存档失败，货币余额未核对" % (label, money), flush=True)
    elif before is None:
        print("[%s] 奖励回包 +%d，存档余额 %s（无领取前数值可比）" % (label, money, after), flush=True)
    elif int(after) >= int(before) + money:
        print("[%s] 货币余额 %s → %s（+%d）"
              % (label, before, after, int(after) - int(before)), flush=True)
    else:
        print("[%s] WARN 奖励回包 +%d，但余额 %s → %s 未核对上；不重发领取请求"
              % (label, money, before, after), flush=True)


def battle_arena(flow, handler="arena", label="竞技场"):
    """竞技场/斗宠大会: 不用扫荡, 走"创建战斗->立即结算"快速通关。
    每日免费次数 = Challenge.jjcChallengeNum 按星期(10;5;5;5;5;10;10,
    顺序为 周日~周六: 周日10/周一5/周二5/周三5/周四5/周五10/周六10, 即周567=10)。
    预检: 用 getArenaInfo 的 jjcChallengeNum 当天值做免费上限;
    免费段只调 beginArenaBattle/endArenaBattle, 付费续战仅在开关启用后执行。"""
    import datetime
    info = flow.request("scene.%sHandler.getArenaInfo" % handler, {})
    recs = info.get("recommend", [])
    if not recs:
        print("[%s] 无推荐对手" % label); return
    mode = (ARENA_MODE if handler == "arena" else PET_ARENA_MODE)
    mode = mode if mode in ("fixed", "refresh") else "fixed"
    rid = random.choice(recs)["rid"]
    cfg = str(info.get("jjcChallengeNum") or "10;5;5;5;5;10;10").split(";")
    # 配置按 周日~周六 排列: index0=周日。datetime.weekday(): 周一=0, 周日=6 → (w+1)%7
    limit = int(cfg[(datetime.datetime.now().weekday() + 1) % len(cfg)])
    print("[%s] %s, 今日免费挑战上限 %d 次(不扫荡, 创建战斗快速通关)"
          % (label, "固定对手 %s" % rid if mode == "fixed" else "每场重新获取推荐对手", limit))
    n = 0
    free_stop = ""  # 免费段停止原因(用于判断是否进入点券续战)

    def _req(route, body):
        """请求, 遇"请勿频繁请求"限流等待重试(最多10次/共约30秒), 其它错误原样返回。"""
        for _ in range(10):
            r = flow.request(route, body)
            err = r.get("error") if isinstance(r, dict) else None
            if err and "频繁" in str(err):
                time.sleep(3); continue
            return r
        return r

    previous_rid = None
    for round_index in range(limit):
        if mode == "refresh" and round_index:
            info = _req("scene.%sHandler.getArenaInfo" % handler, {})
            if not isinstance(info, dict) or info.get("error"):
                print("[%s] 刷新推荐对手失败: %s" % (label, info)); break
            recs = [r for r in info.get("recommend", []) if r.get("rid")]
            if not recs:
                print("[%s] 刷新后无推荐对手, 停止" % label); break
            choices = [r for r in recs if r["rid"] != previous_rid] or recs
            rid = random.choice(choices)["rid"]
        print("[%s] 第%d场对手: %s" % (label, round_index + 1, rid))
        if handler == "arena":
            b = _req("scene.arenaHandler.beginArenaBattle", {"targetId": rid})
        else:
            b = _req("scene.petArenaHandler.beginArenaBattle", {})
        if _is_money_err(b):
            print("[%s] 创建战斗触发付费, 立即停止: %s" % (label, b.get("error"))); break
        if not (isinstance(b, dict) and b.get("code") == 200):
            free_stop = str(b.get("error") if isinstance(b, dict) else b)
            print("[%s] 创建战斗停止: %s" % (label, free_stop)); break
        if FIGHT_DELAY:
            time.sleep(2.5)  # 模拟战斗时长, 降低联机检测风险
        actual_rid = (b.get("userData") or {}).get("rid") or rid
        e = _req("scene.%sHandler.endArenaBattle" % handler,
                 {"targetId": actual_rid, "win": 1})
        if _is_money_err(e):
            print("[%s] 结算触发付费, 立即停止: %s" % (label, e.get("error"))); break
        err = e.get("error") if isinstance(e, dict) else None
        if err:
            free_stop = str(err)
            print("[%s] 结算停止: %s" % (label, err)); break
        n += 1
        previous_rid = actual_rid
        print("[%s] 第%d场通关: %s" % (label, n, e.get("give") if isinstance(e, dict) else e))
        if round_index + 1 < limit:
            time.sleep(max(SLEEP, ARENA_REFRESH_INTERVAL) if mode == "refresh" else SLEEP)
    print("[%s] 共快速通关 %d/%d 次(免费)" % (label, n, limit))

    # ---- 点券续战: 免费打满后, 20点券(ticket)/场, 每次打印消耗与余额, 不足即停 ----
    paid_enabled = ARENA_PAID_EXTRA if handler == "arena" else PET_ARENA_PAID_EXTRA
    paid_limit = ARENA_PAID_EXTRA_TIMES if handler == "arena" else PET_ARENA_PAID_EXTRA_TIMES
    if not paid_enabled:
        return
    if PAID_CONFIRM_BITS != "101":
        print("[%s] 点券续战已勾选，但三项确认不是 101；已跳过付费战斗" % label)
        return
    # 进入续战条件: 免费已打满, 或免费段因"次数用尽"停止(包括本轮之前已被外部打满的情形)
    if n < limit and "次数" not in free_stop:
        return  # 免费未打满且非次数用尽(其它错误), 不花点券
    print("[%s] 免费次数已用尽, 尝试点券续战(20点券/场)" % label)
    paid = 0
    while True:
        if paid_limit and paid >= paid_limit:
            print("[%s] 已到点券续战上限(%d场), 停止" % (label, paid_limit)); break
        if mode == "refresh":
            fresh = _req("scene.%sHandler.getArenaInfo" % handler, {})
            if not isinstance(fresh, dict) or fresh.get("error"):
                print("[%s] 续战刷新推荐对手失败: %s" % (label, fresh)); break
            choices = [r for r in fresh.get("recommend", []) if r.get("rid")]
            if not choices:
                print("[%s] 续战刷新后无推荐对手, 停止" % label); break
            alternatives = [r for r in choices if r["rid"] != previous_rid] or choices
            rid = random.choice(alternatives)["rid"]
            print("[%s] 点券续战第%d场对手: %s" % (label, paid + 1, rid))
        if handler == "arena":
            b = _req("scene.arenaHandler.beginArenaBattleWithTicket", {"targetId": rid})
        else:
            b = _req("scene.petArenaHandler.beginArenaBattleWithTicket", {"targetId": rid})
        if _is_money_err(b):
            print("[%s] 点券续战被拦截(点券不足/付费错误): %s, 停止"
                  % (label, b.get("error") if isinstance(b, dict) else b)); break
        if not (isinstance(b, dict) and b.get("code") == 200):
            print("[%s] 点券续战创建失败: %s" % (label, b.get("error") if isinstance(b, dict) else b)); break
        cons = b.get("consume") or []
        rem = None
        if cons and isinstance(cons[0], dict):
            rem = cons[0].get("remian")  # 服务器拼写 remain, 剩余点券
        if rem is not None and rem < 20:
            print("[%s] 点券不足(剩%d<20), 停止续战" % (label, rem)); break
        # 结算目标: 优先用付费创建返回的对手 userData.rid(可能与本局推荐rid不同)
        tid = rid
        ud = b.get("userData") or {}
        if ud.get("rid"):
            tid = ud["rid"]
        if FIGHT_DELAY:
            time.sleep(2.5)  # 模拟战斗时长
        e = _req("scene.%sHandler.endArenaBattle" % handler, {"targetId": tid, "win": 1})
        if _is_money_err(e):
            print("[%s] 结算被拦截: %s, 停止" % (label, e.get("error") if isinstance(e, dict) else e)); break
        err = e.get("error") if isinstance(e, dict) else None
        if err:
            print("[%s] 点券续战结算失败: %s, 停止" % (label, err)); break
        paid += 1
        previous_rid = tid
        print("[%s] 点券续战第%d场: -20点券(剩%s) %s"
              % (label, paid, rem, e.get("give") if isinstance(e, dict) else e))
        time.sleep(max(SLEEP, ARENA_REFRESH_INTERVAL) if mode == "refresh" else SLEEP)
    print("[%s] 点券续战共 %d 场" % (label, paid))


def battle_jjc(flow):
    battle_arena(flow, "arena", "竞技场")


def battle_pet_arena(flow):
    battle_arena(flow, "petArena", "斗宠大会")


def _agg_drops(bag, drops):
    for d in (drops or []):
        key = item_labels.drop_label(d.get("subType") or d.get("type"))
        bag[key] += d.get("count", 0)


def _drop_text(drops):
    """把一批掉落回包聚合成 {中文名: 数量}，只用于日志显示。"""
    bag = defaultdict(int)
    _agg_drops(bag, drops)
    return dict(bag) or "无"


_LAST_CREATE_FAILED = False


# ===== 结算统计：怪物数按配置算，连击/法宝/变身卡按合理分布随机 =====
_MONSTER_TOTAL_CACHE = {}


def dungeon_monster_total(mid):
    """关卡小怪总数：Dungeon.json 的 monsterNum 按分号求和；读不到返回 0。"""
    key = str(mid)
    if key not in _MONSTER_TOTAL_CACHE:
        row = game_config.table("Dungeon").get(key) or {}
        parts = str(row.get("monsterNum") or "").replace(" ", "").split(";")
        _MONSTER_TOTAL_CACHE[key] = sum(int(p) for p in parts if p.isdigit())
    return _MONSTER_TOTAL_CACHE[key]


def drop_monster_total(drops):
    """进关卡回包下发的掉落表里，本次真实生成了多少只怪。

    每只怪实例占一个 (monsterId, index) 组合——同一个 monsterId 带多个 index
    就是分波刷出来的多只。注意掉落表只含有掉落的怪：Dungeon.json 里 dropId=-1
    的怪会刷但永不掉落，所以它是真实怪数的下界，不能单独当准。
    """
    seen = set()
    for d in (drops or []):
        mid = d.get("monsterId")
        if mid in (None, "", 0, "0"):
            continue
        seen.add((str(mid), d.get("index")))
    return len(seen)


def combat_stats(mid, boss_mid=None, kills=None, magic_min=0, drops=None, boss_card=0):
    """生成 finishSingleCopy 等结算路由用的战斗统计。

    - killMonsterCnt：默认取 Dungeon.json monsterNum 求和（带 BOSS 房再叠加），
      并用掉落表本次实例数兜底取大——随机刷怪组的关配置是全量候选，求和会偏高，
      而带 dropId=-1 的怪掉落表看不见，所以两边取大最接近真实清场数；
      kills 显式传入时按传入值，用于只打部分目标的关卡；
      两者都没有时 20~80 随机
    - maxCombo：三角分布 50~250、集中在 120 附近，比均匀随机更像真人
      （DungeonGrade.star_hitCombo 全表为 0/-1，没有关卡用连击评星，不会和 starInfo 冲突）
    - useMagicWeaponCnt：副本关闭法宝时为 0，否则 2~4 加权随机，且不低于 magic_min
      （「使用法宝N次」类任务的门槛，报低了当天任务会卡在差 1 个）
    - useBossCardCnt：默认 0。计数点是玩家真的触发怪物卡变身(BattleMapBase.as:3408)，
      脚本从不变身；canTakeMonsterCard 只决定本关能否捕获卡、不代表会用卡。
      boss_card=1 时按用了一张妖王贴上报（灵魂爆刷用）
    """
    row = game_config.table("Dungeon").get(str(mid)) or {}
    if kills is None:
        kills = dungeon_monster_total(mid)
        if boss_mid:
            kills += dungeon_monster_total(boss_mid)
        kills = max(kills, drop_monster_total(drops))
    if kills <= 0:
        kills = random.randint(20, 80)
    magic = 0 if int(row.get("closeMagicWeapon") or 0) \
        else max(int(magic_min), random.choice((2, 2, 3, 3, 4)))
    return {
        "maxCombo": int(random.triangular(50, 250, 120)),
        "killMonsterCnt": int(kills),
        "useMagicWeaponCnt": magic,
        "useBossCardCnt": int(boss_card),
    }


def clear_dungeon(flow, info, mid, label, open_chest=False, quota=None, claim_card=False,
                  max_runs=None):
    global _LAST_CREATE_FAILED
    _LAST_CREATE_FAILED = False
    if mid in _NINE_POOL[:9]:
        from nine_tower import clear
        return clear(flow, info, mid, label, max_runs=max_runs)
    # create->(噩梦开宝箱)->finish; quota=(共享池,上限) 指定免费次数, 用尽即停(防静默扣点券/ticket)
    if quota is None:
        quota = ([mid], -1)
    shared, free_max = quota
    dun = info.setdefault("dungeon", {})
    bag = defaultdict(int)
    n = 0
    for _ in range(MAX_TIMES if max_runs is None else max_runs):
        remain = quota_remain(info, shared, free_max)
        if remain is not None and remain <= 0:
            used = sum(_dungeon_dcount(info, m) for m in shared)
            print("[%s] 免费次数已满(%d/%s), 停止(不花点券)" % (label, used, free_max)); break
        my_rnd = random.randint(0, 9999)
        # 神兽森林(300101~300112): create 必须带 costGem=0, 且只打 getSelectMonster 选中的那一个怪
        is_forest = 300101 <= mid <= 300112
        cparam = {"mid": mid, "rnd": my_rnd}
        if is_forest:
            cparam["costGem"] = 0
        r1 = flow.request("scene.copyHandler.createSinglePlayerCopy", cparam)
        if isinstance(r1, dict) and r1.get("error"):
            _LAST_CREATE_FAILED = True
            print("[%s] 停止: %s" % (label, r1.get("error"))); break
        if FIGHT_DELAY:
            time.sleep(20 if claim_card else 2)

        # 神兽森林: 取本关服务器指定要打的目标怪(固定一只), 只捡它的掉落
        target_mids = None
        if is_forest:
            for attempt in range(1, 3):
                try:
                    gsm = flow.request("scene.copyHandler.getSelectMonster", {})
                    sel = (gsm.get("selectMonster") or {}).get(str(mid)) or {}
                    target_mids = set(str(k) for k in sel.keys())
                except Exception as exc:
                    target_mids = None
                    print("[%s] 读取选中怪异常(第%d次): %s" % (label, attempt, exc))
                else:
                    if target_mids:
                        break
                    print("[%s] 选中怪为空(第%d次)" % (label, attempt))
                if attempt < 2:
                    time.sleep(SLEEP)
            if not target_mids:
                # fail closed: 读不到选中怪就一件都不捡, 避免把整关掉落误领进包
                print("[%s] 读取选中怪失败，本轮放弃拾取" % label)
                try:
                    flow.request("scene.copyHandler.finishSingleCopy",
                                 {"win": 0, "rnd": r1["rnd"] ^ my_rnd, "star": 0})
                except Exception:
                    pass
                break
        # 森林只打选中的那一只，击杀数不能按整关满怪报
        run_kills = max(1, len(target_mids)) if target_mids else None
        run_drops = list(r1.get("drops") or [])

        # 真手打掉落链路 syncDropInfo, code=200 则 give 真进包
        # 公式(AS3 PickUpDropItemCmd, + 优先级高于 ^):
        #   index = (DropIndex + ceil(random*10000)) ^ (ServerRand ^ MyRand)
        #   key   = ceil(random*10000) ^ MyRand ; DropIndex=掉落全局数组索引
        server_rand = r1["rnd"]
        xor = server_rand ^ my_rnd
        for i, d in enumerate(r1.get("drops") or []):
            if is_forest and target_mids is not None \
                    and str(d.get("monsterId")) not in target_mids:
                continue  # 神兽森林: 非选中怪的掉落不能捡, 否则报怪物数据异常
            rand = random.randint(1, 10000)
            idx = (i + rand) ^ xor
            key = rand ^ my_rnd
            try:
                sr = flow.request("scene.copyHandler.syncDropInfo", {"index": idx, "key": key})
            except Exception:
                if claim_card:
                    raise
                continue
            if isinstance(sr, dict) and sr.get("code") == 200:
                _agg_drops(bag, sr.get("give"))
            elif claim_card:
                raise RuntimeError("[%s] 场景掉落领取失败: %s" % (label, sr))

        # 天树王: 主关卡后进入独立BOSS房(700102/700202/700302)，最后结算BOSS房。
        # 金鹏羽丝(101006303)只在700302的10023组里，不进入BOSS房永远拿不到。
        finish_xor = r1["rnd"] ^ my_rnd
        boss_mid = _SKY_BOSS.get(mid)
        if boss_mid:
            if FIGHT_DELAY:
                time.sleep(2)
            boss_rnd = random.randint(0, 9999)
            boss_created = flow.request("scene.copyHandler.createSinglePlayerCopy",
                                        {"mid": boss_mid, "rnd": boss_rnd})
            if (isinstance(boss_created, dict) and not boss_created.get("error")
                    and boss_created.get("rnd") is not None):
                boss_xor = int(boss_created["rnd"]) ^ boss_rnd
                run_drops += list(boss_created.get("drops") or [])
                boss_bag = defaultdict(int)
                boss_miss = 0
                for i, d in enumerate(boss_created.get("drops") or []):
                    rand = random.randint(1, 10000)
                    idx = (int(d.get("dropIndex", i)) + rand) ^ boss_xor
                    try:
                        sr = flow.request("scene.copyHandler.syncDropInfo",
                                          {"index": idx, "key": rand ^ boss_rnd})
                    except Exception as exc:
                        boss_miss += 1
                        print("[%s] BOSS房掉落未拾取(%s×%s): %s"
                              % (label, item_labels.drop_label(d.get("subType")),
                                 d.get("count"), exc))
                        continue
                    if isinstance(sr, dict) and sr.get("code") == 200:
                        _agg_drops(bag, sr.get("give"))
                        _agg_drops(boss_bag, sr.get("give"))
                    else:
                        boss_miss += 1
                        print("[%s] BOSS房掉落未拾取(%s×%s): %s"
                              % (label, item_labels.drop_label(d.get("subType")),
                                 d.get("count"), sr))
                print("[%s] 第%d次 BOSS房%s掉落: %s%s"
                      % (label, n + 1, boss_mid, dict(boss_bag) or "无",
                         "（%d件未拾取）" % boss_miss if boss_miss else ""))
                finish_xor = boss_xor
            else:
                print("[%s] BOSS房%s创建失败，改为直接结算主关卡: %s"
                      % (label, boss_mid, boss_created))
                boss_mid = None

        chest_drop = None
        if open_chest:
            chest = flow.request("scene.copyHandler.getDungeonTreasureDrop", {})
            chest_drop = chest.get("drop") or []
            if not chest_drop:
                cr0 = r1["rnd"] ^ my_rnd
                empty_args = {"win": 1, "rnd": cr0, "star": 3}
                empty_args.update(combat_stats(mid, kills=run_kills, drops=r1.get("drops")))
                flow.request("scene.copyHandler.finishSingleCopy", empty_args)
                print("[%s] 共享宝箱已空, 停止" % label); break
            _agg_drops(bag, chest_drop)

        finish_args = {"win": 1, "rnd": finish_xor, "star": 3}
        finish_args.update(combat_stats(mid, boss_mid, kills=run_kills, drops=run_drops))
        if claim_card:
            finish_args.update({"starInfo": 7, "sceneBuffScore": 0})
        r2 = flow.request("scene.copyHandler.finishSingleCopy", finish_args)
        if not isinstance(r2, dict) or r2.get("code") != 200 or r2.get("error"):
            print("[%s] 停止: %s" % (label, r2)); break
        rec = dun.setdefault(str(mid), {"id": mid, "dailyCount": 0})
        rec["dailyCount"] = rec.get("dailyCount", 0) + 1
        n += 1
        if claim_card:
            cards = flow.request("scene.copyHandler.getCard", {})
            if not isinstance(cards, dict) or cards.get("code") != 200 or not cards.get("items"):
                raise RuntimeError("[%s] 取牌面失败，已停止后续精英关: %s" % (label, cards))
            turned = flow.request("scene.copyHandler.turnCard", {})
            if not isinstance(turned, dict) or turned.get("code") != 200:
                raise RuntimeError("[%s] 免费翻牌失败，已停止后续精英关: %s" % (label, turned))
            if turned.get("consume"):
                raise RuntimeError("[%s] 翻牌出现非预期消耗，已停止后续精英关: %s"
                                   % (label, turned.get("consume")))
            _agg_drops(bag, turned.get("give"))
            print("[%s] 第%d次免费翻牌: %s" % (label, n, _drop_text(turned.get("give"))))
        print("[%s] 第%d次通关 宝箱%d件" % (label, n, len(chest_drop or [])))
        time.sleep(SLEEP)
    if bag:
        print("[%s] 累计掉落: %s" % (label, dict(bag)))
    return n, dict(bag)


def _resolve_nightmare_mid(info):
    """0=最高已通关; STAGE_NEXT=最高已解锁(已通关+1); 其它=指定关。无已通关关时返回 None。"""
    mid = int(NIGHTMARE_MID)
    if mid == STAGE_NEXT:
        picked = pick_next_stage(info, NIGHTMARE_STAGES)
        print("[噩梦] 自动选择最高已解锁关卡: %s" % picked)
        return picked
    if mid != 0:
        return mid
    for mid in reversed(NIGHTMARE_STAGES):
        rec = _dungeon_rec(info, mid)
        if rec and int(rec.get("passNum") or 0) > 0:
            print("[噩梦] 自动选择最高已通关关卡: %s" % mid)
            return mid
    return None


def run_nightmare(flow, info):
    """只用噩梦共享宝箱的现有次数，逐件领取并核对免费翻牌。"""
    mid = _resolve_nightmare_mid(info)
    if mid is None:
        print("[噩梦] 当前存档没有已通关的噩梦关卡，自动选关跳过")
        return
    if mid not in NIGHTMARE_STAGES:
        print("[噩梦] 关卡设置无效，跳过: %s" % mid)
        return
    rec = _dungeon_rec(info, mid)
    if int(NIGHTMARE_MID) != STAGE_NEXT \
            and (not rec or int(rec.get("passNum") or 0) <= 0):
        print("[噩梦] %s 尚未通关解锁，跳过" % mid)
        return
    available = int(((info.get("dungeonTreasure") or {}).get("1400200") or {}).get("remainCnt") or 0)
    planned = min(available, 2)
    print("[噩梦] 关卡=%s，当前共享宝箱=%s次，本轮执行=%s次" % (mid, available, planned))
    for number in range(1, planned + 1):
        if NIGHTMARE_CLAIM_FREE_CARD and NIGHTMARE_CARD_STRATEGY != 'free':
            refreshed = flow.request('connector.entryHandler.entry',
                                     {'index': RECORD_INDEX, 'userAgent': flow.user_agent})
            if refreshed.get('code') != 200 or not isinstance(refreshed.get('info'), dict):
                print('[噩梦] 无法刷新钥匙余额，停止本轮'); break
            info.update(refreshed['info'])
        my_rnd = random.randint(0, 9999)
        created = flow.request("scene.copyHandler.createSinglePlayerCopy",
                               {"mid": mid, "rnd": my_rnd})
        if not isinstance(created, dict) or created.get("code") != 200 or created.get("error"):
            print("[噩梦] 第%s次创建失败: %s" % (number, created)); break
        finished = False
        try:
            xor = int(created["rnd"]) ^ my_rnd
            for ordinal, drop in enumerate(created.get("drops") or []):
                if drop.get("type") == "coin" and drop.get("subType") == "exp":
                    continue
                salt = random.randint(1, 10000)
                claim = flow.request("scene.copyHandler.syncDropInfo", {
                    "index": (int(drop.get("dropIndex", ordinal)) + salt) ^ xor,
                    "key": salt ^ my_rnd})
                if claim.get("code") != 200 or claim.get("error"):
                    raise RuntimeError("场景掉落领取失败: %s" % claim)
            chest = flow.request("scene.copyHandler.getDungeonTreasureDrop", {})
            drops = (chest or {}).get("drop") or []
            if chest.get("code") != 200 or chest.get("error") or chest.get("consume") or not drops:
                raise RuntimeError("共享宝箱无免费奖励: %s" % chest)
            chest_rewards = defaultdict(int)
            for ordinal, drop in enumerate(drops):
                if drop.get("type") == "coin" and drop.get("subType") == "exp":
                    continue
                index = int(drop.get("dropIndex", ordinal))
                claim = flow.request("scene.copyHandler.getDungeonTreasureReward", {"i": index})
                if claim.get("code") != 200 or claim.get("error") or claim.get("consume"):
                    raise RuntimeError("共享宝箱第%s件领取失败: %s" % (index, claim))
                _agg_drops(chest_rewards, claim.get("give"))
            if FIGHT_DELAY:
                time.sleep(25)
            finish_args = {"win": 1, "rnd": xor, "star": 3, "starInfo": 7,
                           "sceneBuffScore": 0}
            finish_args.update(combat_stats(mid, drops=created.get("drops")))
            finish = flow.request("scene.copyHandler.finishSingleCopy", finish_args)
            if finish.get("code") != 200 or finish.get("error"):
                raise RuntimeError("结算失败: %s" % finish)
            finished = True
            card_reward = None
            if NIGHTMARE_CLAIM_FREE_CARD:
                from nightmare_cards import claim_cards_gem
                card_reward = claim_cards_gem(flow, info, strategy=NIGHTMARE_CARD_STRATEGY)
            info["dungeon"][str(mid)] = finish.get("dungeon") or info["dungeon"].get(str(mid), {})
            info["dungeonTreasure"]["1400200"]["remainCnt"] -= 1
            print("[噩梦] 第%s次通关；宝箱=%s；翻牌=%s" %
                  (number, dict(chest_rewards), card_reward))
            time.sleep(SLEEP)
        except Exception as exc:
            print("[噩梦] 第%s次停止: %s" % (number, exc))
            if not finished:
                try:
                    flow.request("scene.copyHandler.finishSingleCopy",
                                 {"win": 0, "rnd": int(created["rnd"]) ^ my_rnd,
                                  "star": 0})
                except Exception:
                    pass
            break


def _elite_quest_map(flow):
    """读取任务→日常任务里的精英关卡任务（taskClass=2）。"""
    catalog = _elite_task_rows()
    out = {row["mid"]: [{"id": row["id"], "taskClass": 2, "status": 0}]
           for row in catalog}
    try:
        r = flow.request("scene.questHandler.getQuestList", {})
        if r.get("code") != 200 or r.get("error"):
            raise RuntimeError(r.get("error") or r)
        for q in (r.get("quest") or []):
            qid = q.get("id")
            if q.get("taskClass") != 2 or not isinstance(qid, int):
                continue
            for row in catalog:
                if row["id"] == qid:
                    out[row["mid"]] = [q]
                    break
    except Exception as e:
        print("[精英任务] 查询失败: %s" % e)
        return {}
    return out


def _sell_quest_rewards(flow, mid, reply):
    """精英任务领奖后出售本次发放的道具（只卖背包原本没有的新种类）。

    按服务器回包 give 里 type=="item" 的道具 id 与发放数量逐条发 sellObject：
    出售前重进档拿基准数量，背包里原本已有这种物品的保留本次发放（不卖），
    原本没有的才卖；强化石与配置表 isSell!=1 的不参与此逻辑、一律保留。
    每种道具只发一次请求、不自动重试；出售前重进档拿基准数量（登录时的
    info 快照可能已旧），全部发完后重进档核对每种已售道具的剩余量。
    """
    from bag_warehouse_run import reenter, inventory, _prop_catalog

    granted = defaultdict(int)
    for g in reply.get("give") or []:
        if not isinstance(g, dict) or g.get("type") != "item":
            continue
        item_id = g.get("subType") or g.get("id")
        if not item_id:
            continue
        count = int(g.get("count") or 0)
        if count > 0:
            granted[str(item_id)] += count
    if not granted:
        return
    catalog = _prop_catalog()
    names = {str(item_id): (item_labels.name_of(str(item_id)) or str(item_id))
             for item_id in granted}
    kept = [str(item_id) for item_id in granted
            if str(item_id).startswith("101005")
            or str(catalog.get(str(item_id), {}).get("isSell")) != "1"]
    if kept:
        print("[精英任务] 关%s 保留强化石/不可售：%s" % (mid, "、".join(
            "%s×%d" % (names[i], granted[i]) for i in kept)), flush=True)
    to_sell = [(item_id, granted[item_id]) for item_id in granted
               if item_id not in set(kept)]
    if not to_sell:
        return
    try:
        base = reenter(flow, RECORD_INDEX)
    except Exception as exc:
        print("[精英任务] WARN 出售前重进档失败，本次不卖：%s" % exc, flush=True)
        return
    before = inventory(base).get("bag") or {}
    own_kept, sell_list = [], []
    for item_id, count in to_sell:
        if int(before.get(item_id, 0)) - count > 0:
            own_kept.append("%s×%d" % (names[item_id], count))
        else:
            sell_list.append((item_id, count))
    if own_kept:
        print("[精英任务] 关%s 背包原有该物品，保留本次发放：%s"
              % (mid, "、".join(own_kept)), flush=True)
    if not sell_list:
        return
    sold = {}
    stopped = False
    for item_id, count in sell_list:
        if stopped:
            print("[精英任务] WARN 已停止后续出售：%s×%d 保留在背包"
                  % (names[item_id], count), flush=True)
            continue
        try:
            r = flow.request("scene.itemHandler.sellObject",
                             {"id": item_id, "count": count, "type": "item"}, timeout=15)
            time.sleep(SLEEP)
        except Exception as exc:
            print("[精英任务] WARN 出售 %s×%d 请求异常：%s" % (names[item_id], count, exc))
            if _link_lost(exc):
                raise
            continue
        code = r.get("code") if isinstance(r, dict) else None
        err = r.get("error") if isinstance(r, dict) else None
        if code == 502:
            print("[精英任务] WARN 出售需要二级密码，本次未执行，后续不再出售")
            stopped = True
            continue
        if code != 200 or err:
            print("[精英任务] WARN 出售 %s×%d 未成功：%s"
                  % (names[item_id], count, err or r))
            continue
        sold[item_id] = count
        print("[精英任务] 出售任务奖励 %s×%d" % (names[item_id], count), flush=True)
    if not sold:
        return
    try:
        fresh = reenter(flow, RECORD_INDEX)
        after = inventory(fresh).get("bag") or {}
        for item_id, count in sold.items():
            expected = before.get(item_id, 0) - count
            actual = after.get(item_id, 0)
            if actual != expected:
                print("[精英任务] WARN %s 出售核对不上：应剩 %d，实际 %d"
                      % (names[item_id], expected, actual), flush=True)
            else:
                print("[精英任务] 出售核对通过：%s 剩 %d" % (names[item_id], expected),
                      flush=True)
    except Exception as exc:
        print("[精英任务] WARN 出售后重进档核对失败：%s" % exc, flush=True)


def _claim_elite_quests(flow, mids):
    """通关后重读任务状态，只领取 status=2 的精英任务。"""
    elite_tasks = _elite_quest_map(flow)
    for mid in mids:
        for q in elite_tasks.get(mid, []):
            qid = q.get("id")
            if q.get("status") != 2:
                continue
            try:
                r = flow.request("scene.questHandler.commitQuest", {"qId": qid})
                err = r.get("error") if isinstance(r, dict) else None
                if err:
                    print("[精英任务] 关%s 任务%s %s" % (mid, qid, err))
                else:
                    print("[精英任务] 关%s 任务%s 领取成功: %s"
                          % (mid, qid, json.dumps(r, ensure_ascii=False)[:120]))
                    if ELITE_SELL_TASK_REWARDS:
                        _sell_quest_rewards(flow, mid, r)
            except Exception as e:
                print("[精英任务] 关%s 任务%s 异常: %s" % (mid, qid, e))
            time.sleep(SLEEP)


def run_dungeons(flow, info):
    # 自选关卡组: None=最高已通关, STAGE_NEXT=最高已解锁(已通关+1), 也可指定关卡; 次数共享, 用尽即停
    for grp in FARM_GROUPS:
        stop_control.check()
        if grp["key"] == "forest":
            continue  # 神兽森林由三分支入口单独处理
        if not globals().get("RUN_" + grp["key"].upper(), False):
            continue
        ov = STAGE_OVERRIDE.get(grp["key"])
        if ov:
            candidates = [resolve_stage_pick(info, grp["stages"], ov)]
            pick_text = "已解锁关" if int(ov) == STAGE_NEXT else "自选"
        elif grp["key"] == "sky":
            candidates = pick_sky_stages(info)
            pick_text = "最高关"
        else:
            candidates = [pick_highest_cleared(info, grp["stages"])]
            pick_text = "最高关"
        remain = quota_remain(info, grp["shared"], grp["max"])
        print("[%s] 选关=%s 今日免费剩余=%s"
              % (grp["prefix"], "→".join(str(m) for m in candidates), remain))
        for pos, mid in enumerate(candidates):
            label = "%s·%s(%s)" % (grp["prefix"], mid, pick_text)
            ran = clear_dungeon(flow, info, mid, label, grp["chest"],
                                quota=(grp["shared"], grp["max"]))[0]
            # 只有在 create 被服务器拒绝(未解锁/等级不足)时才降级, 避免重复消耗次数
            if ran or not _LAST_CREATE_FAILED:
                break
            remain = quota_remain(info, grp["shared"], grp["max"])
            if remain is not None and remain <= 0:
                break
            if pos + 1 < len(candidates):
                print("[%s] %s 未能进入，降级尝试 %s"
                      % (grp["prefix"], mid, candidates[pos + 1]))
    # 精英/主线: 每关【独立】2次/天, 不共享
    stop_control.check()
    if RUN_ELITE and ELITE_PUSH_FRONTIER:
        push = elite_push_plan(info)
        if push["unknown"]:
            print("[精英推图] 跳过：%s" % push["reason"])
        elif not push["frontier"]:
            print("[精英推图] 主线还没有通关进度，跳过")
        elif not push["mids"]:
            print("[精英推图] 已推到主线进度（可推至 %s），没有待推关卡"
                  % _elite_label(push["frontier"]))
        else:
            print("[精英推图] 主线已通关到第 %d 关，精英可推至 %s；本轮 %d 关：%s"
                  % (push["mainMax"], _elite_label(push["frontier"]),
                     len(push["mids"]),
                     " → ".join(_elite_label(mid) for mid in push["mids"])), flush=True)
            flow.is_elite = True
            try:
                for emid in push["mids"]:
                    elabel = "精英推图·%s" % _elite_label(emid)
                    remain = quota_remain(info, [emid], ELITE_MAX)
                    if remain is not None and remain <= 0:
                        print("[精英推图] %s 今日次数已用完, 跳过" % elabel)
                        continue
                    # 推图关打满当天免费次数并翻牌；不接日常任务，不占接取额度
                    clear_dungeon(flow, info, emid, elabel, False,
                                  quota=([emid], ELITE_MAX),
                                  claim_card=ELITE_CLAIM_FREE_CARD)
                    if _LAST_CREATE_FAILED:
                        print("[精英推图] %s 未能进入，后面关卡不再尝试" % elabel)
                        break
            except RuntimeError as exc:
                print("[精英推图] WARN 翻牌异常，已停止推图（未花点券）：%s" % exc)
            finally:
                flow.is_elite = False
    if RUN_ELITE:
        auto = bool(ELITE_AUTO_TOP4)
        multi_mids = sorted({int(mid) for mid in ELITE_MULTI_MIDS if int(mid) in ELITE_STAGES}
                            | set(stone_elite_mids(info)), reverse=auto)
        if multi_mids:
            flow.is_elite = True 
            # 多选模式：接取在日常任务阶段完成；通关后重新查询任务状态并领奖。
            for emid in multi_mids:
                elabel = "精英·%s" % _elite_label(emid)
                remain = quota_remain(info, [emid], ELITE_MAX)
                print("[精英多选] 选关=%s 本关今日剩余=%s(每关独立2次)" % (elabel, remain))
                if remain is not None and remain <= 0:
                    print("[精英多选] %s 次数已满, 跳过" % elabel)
                    continue
                clear_dungeon(flow, info, emid, elabel, False,
                              quota=([emid], ELITE_MAX),
                              claim_card=ELITE_CLAIM_FREE_CARD)
                _claim_elite_quests(flow, [emid])
            flow.is_elite = False     
        elif auto:
            print("[精英] 自动选关为空：没有已通关且今日仍有免费次数的精英关，跳过")
        else:
            print("[精英] 未勾选关卡，跳过")

    # 主线自定义刷取(无次数限制, 注意 dailycount 封号风险)
    stop_control.check()
    custom_mid = globals().get("MAIN_CUSTOM_MID", 0)
    custom_times = globals().get("MAIN_CUSTOM_TIMES", 0)
    if custom_mid and custom_times > 0:
        dun = info.get("dungeon", {}).get(str(custom_mid), {})
        dc = dun.get("dailyCount", 0)
        print("[主线自定义] mid=%s 次数=%d 当前dailyCount=%d (⚠ 过高会封号)"
              % (custom_mid, custom_times, dc))
        cbag = defaultdict(int)
        done = 0
        for i in range(custom_times):
            my_rnd = random.randint(0, 9999)
            r1 = flow.request("scene.copyHandler.createSinglePlayerCopy",
                              {"mid": custom_mid, "rnd": my_rnd})
            if isinstance(r1, dict) and r1.get("error"):
                print("[主线自定义] 第%d次 创建失败: %s" % (i+1, r1.get("error")))
                break
            time.sleep(0.5)
            finish_args = {"win": 1, "rnd": r1["rnd"] ^ my_rnd, "star": 3}
            finish_args.update(combat_stats(custom_mid, drops=r1.get("drops")))
            r2 = flow.request("scene.copyHandler.finishSingleCopy", finish_args)
            _agg_drops(cbag, r1.get("drops"))
            done += 1
            print("[主线自定义] 第%d/%d次 完成 掉落: %s" % (done, custom_times, dict(cbag)))
            time.sleep(SLEEP)
        # 刷新 dailyCount
        dun2 = info.get("dungeon", {}).get(str(custom_mid), {})
        print("[主线自定义] 完成%d次(计划%d次), dailyCount: %d -> %d, 掉落: %s"
              % (done, custom_times, dc, dun2.get("dailyCount", 0), dict(cbag)))


def run_forest(flow, info):
    mode = FOREST_MODE if FOREST_MODE in ("manual", "sweep", "preview") else "manual"
    if mode == "preview":
        forest_selected_materials(flow)
        return
    mid = resolve_stage_pick(info, _FOREST, STAGE_OVERRIDE.get("forest"))
    mid = int(mid)
    if mid not in _FOREST:
        print("[神兽森林] 关卡设置无效: %s" % mid)
        return
    if mode == "sweep":
        sweep_forest(flow, info, mid)
    else:
        print("[神兽森林] 固定关卡 %s，最多手打4次（只用剩余免费次数）" % mid)
        clear_dungeon(flow, info, mid, "神兽森林·%s" % mid,
                      quota=(_FOREST, 4))


def clear_activity_once(flow, mid, label):
    my_rnd = random.randint(0, 9999)
    r1 = flow.request("scene.copyHandler.createSinglePlayerCopy",
                      {"mid": mid, "rnd": my_rnd})
    if isinstance(r1, dict) and r1.get("error"):
        return False, {}, r1.get("error")
    bag = defaultdict(int)
    if mid in (500112, 500113):
        # 挑战GM：普通 906301~906305，噩梦 906311~906315（Monster.json）
        gm_names = {"906301": "萌哥", "906302": "萌哥", "906303": "汪汪", "906304": "萌哥", "906305": "萌哥-礼盒", "906311": "萌哥", "906312": "萌哥", "906313": "汪汪", "906314": "萌哥", "906315": "萌哥-礼盒"}
        selected = list(dict.fromkeys(gm_names[str(d.get("monsterId"))] for d in (r1.get("drops") or []) if str(d.get("monsterId")) in gm_names))
        print("[挑战GM] 本场服务器掉落对应：%s；按实际掉落拾取" % "、".join(selected))
    elif mid in (500120, 500127):
        # GM切磋：普通 906701~906704，噩梦 906705~906708（Monster.json）
        gm_names = {"906701": "汪汪", "906702": "造梦玄女", "906703": "造梦萌哥", "906704": "造梦教主",
                    "906705": "汪汪", "906706": "造梦玄女", "906707": "造梦萌哥", "906708": "造梦教主"}
        selected = list(dict.fromkeys(gm_names[str(d.get("monsterId"))] for d in (r1.get("drops") or []) if str(d.get("monsterId")) in gm_names))
        print("[GM切磋] 本场服务器掉落对应：%s；按实际掉落拾取" % "、".join(selected))
    server_rnd = int(r1["rnd"])
    for ordinal, drop in enumerate(r1.get("drops") or []):
        # 正常单人副本的物品由 syncDropInfo 逐个确认拾取；create 返回的 drops 只是地面掉落列表。
        # 客户端遇到经验直接本地处理，其余普通掉落按 DropIndex + 双随机数生成校验参数。
        if drop.get("type") == "exp":
            continue
        drop_index = int(drop.get("dropIndex", ordinal))
        salt = random.randint(1, 10000)
        payload = {
            "index": (drop_index + salt) ^ (server_rnd ^ my_rnd),
            "key": salt ^ my_rnd,
        }
        picked = flow.request("scene.copyHandler.syncDropInfo", payload)
        if (not isinstance(picked, dict) or picked.get("error")
                or picked.get("code") != 200):
            print("[活动] %s 掉落拾取失败(index=%s): %s"
                  % (label, drop_index, picked.get("error", picked) if isinstance(picked, dict) else picked))
            continue
        _agg_drops(bag, picked.get("give"))
        time.sleep(SLEEP)
    finish_args = {"win": 1, "rnd": server_rnd ^ my_rnd, "star": 3}
    finish_args.update(combat_stats(mid, drops=r1.get("drops")))
    r2 = flow.request("scene.copyHandler.finishSingleCopy", finish_args)
    if isinstance(r2, dict) and r2.get("error"):
        return False, dict(bag), r2.get("error")
    return True, dict(bag), None


def bag_reserve_state(info, label, reserve=5):
    """检查活动掉落要预留的两栏空格。返回 True=够用、False=不足、None=容量读不到。

    活动掉落同时会进材料栏和消耗品栏，两栏各自都要预留 reserve 格。
    """
    bag = info.get("bag") or {}
    capacity = bag.get("itemBagMax")
    items = bag.get("item")
    consumable_capacity = bag.get("consumablesBagMax")
    if not isinstance(items, dict) or not isinstance(capacity, (int, float)) \
            or not isinstance(consumable_capacity, (int, float)):
        print("[背包检查] %s 无法确认背包容量，跳过入场，请重新登录后检查背包" % label)
        return None
    used = [0, 0]
    for row in items.values():
        if isinstance(row, dict) and int(row.get("count", 0)) > 0:
            used[int(bool(int(row.get("isConsume", 0) or 0)))] += 1
    ready = True
    for kind, count, maximum in (("普通材料", used[0], int(capacity)),
                                 ("消耗品", used[1], int(consumable_capacity))):
        free = max(0, maximum - count)
        print("[背包检查] %s %s栏 %s/%s，剩余%s格" % (label, kind, count, maximum, free))
        if free < reserve:
            print("[背包空间不足] %s %s栏至少预留%s格" % (label, kind, reserve))
            ready = False
    return ready


def activity_bag_ready(info, label, reserve=5):
    """只读判断，不整理背包；需要自动存仓库时用 ensure_activity_bag_space。"""
    return bag_reserve_state(info, label, reserve) is True


def store_bag_to_warehouse(flow, info, slot):
    """执行一次“一键存仓库”（背包→普通仓库），返回整理后重新进入存档的 info。

    只发送一次 syncBagAndWarehouse，失败、超时或 502 都不重发；返回 None 表示
    没能拿到整理后的背包状态。
    """
    from bag_warehouse_run import merge, reenter

    holder = {}

    def reload_info():
        fresh = reenter(flow, slot)
        holder["info"] = fresh
        return fresh

    try:
        merge(flow, info, int(slot), "bag-to-warehouse", "", reload_info)
    except Exception as exc:
        print("[背包整理] 一键存仓库失败：%s；不重发" % exc)
        return None
    return holder.get("info")


def ensure_activity_bag_space(flow, info, label, slot, reserve=5):
    """入场前保证两栏各有 reserve 格：不足时先做一次一键存仓库，再复查。

    返回 (可否入场, 最新 info)。容量读不到时不发写请求，直接走原有跳过逻辑。
    """
    state = bag_reserve_state(info, label, reserve)
    if state is not False:
        return state is True, info
    print("[背包整理] %s 空间不足，先执行一次一键存仓库再复查" % label)
    fresh = store_bag_to_warehouse(flow, info, slot)
    if fresh is None:
        print("[背包整理] 未取到整理后的背包状态，本项未入场")
        return False, info
    info.clear()
    info.update(fresh)
    return bag_reserve_state(info, "%s（整理后）" % label, reserve) is True, info


def run_activity(flow, info):
    dun = info.setdefault("dungeon", {})
    print("[活动] 游戏版本 v%s（%s），本轮邪角色：%s"
          % (effective_version(),
             "线上检测" if version_source() == "online" else "内置版本",
             "、".join(active_xie_names())))
    for key, act in activity_boss_config.catalog().items():
        stop_control.check()
        if not globals().get(key, False):
            continue
        name = act["name"]
        reason = _activity_disabled_reason(key) or act["error"]
        if reason:
            print("[活动] %s %s，跳过" % (name, reason))
            continue
        max_n = act["max"]
        remain = quota_remain(info, act["shared"], max_n)
        if remain is not None and remain <= 0:
            print("[活动] %s 免费次数已满(%d/%d), 跳过(不花点券)"
                  % (name, max_n, max_n))
            continue
        order = ([(act["hard"], "-噩梦"), (act["normal"], "-普通")]
                 if ACTIVITY_PREFER == "hard"
                 else [(act["normal"], "-普通"), (act["hard"], "-噩梦")])
        # 只执行剩余免费次数, 避免已有使用次数后把后续请求变成付费场次
        rounds = max_n if remain is None else min(max_n, max(0, remain))
        done_n = 0
        for round_i in range(rounds):
            got = False
            for mid, suffix in order:
                label = name + suffix
                refreshed = flow.request("connector.entryHandler.entry",
                                         {"index": RECORD_INDEX, "userAgent": flow.user_agent})
                fresh_info = refreshed.get("info") if isinstance(refreshed, dict) else None
                if not isinstance(fresh_info, dict):
                    print("[活动] %s 背包检查未通过，停止本项；请查看上方提示" % label)
                    break
                if not ensure_activity_bag_space(flow, fresh_info, label, RECORD_INDEX)[0]:
                    print("[活动] %s 背包检查未通过（已尝试一键存仓库），停止本项；请查看上方提示" % label)
                    break
                if quota_remain(fresh_info, act["shared"], max_n) <= 0:
                    print("[活动] %s 最新免费次数不足，停止本项" % label)
                    break
                ok, drops, err = clear_activity_once(flow, mid, label)
                if ok:
                    print("[活动] %s 第%d次通关: %s" % (label, round_i+1, drops or "无掉落"))
                    rec = dun.setdefault(str(mid), {"id": mid, "dailyCount": 0})
                    rec["dailyCount"] = rec.get("dailyCount", 0) + 1
                    got = True
                    done_n += 1
                    break
                print("[活动] %s 不可打: %s" % (label, err))
                if "点券" in str(err) or "票" in str(err):
                    break
                time.sleep(SLEEP)
            if not got:
                break
            time.sleep(SLEEP)
        if done_n == 0:
            print("[活动] %s 今日跳过(未开放/不满足条件)" % name)
        else:
            print("[活动] %s 共打 %d/%d 次" % (name, done_n, max_n))
        time.sleep(TASK_GAP)


def run_card_cave(flow, info):
    """按用户次数使用免费 beginBattle，逐次核验计数和点券余额。"""
    requested = int(CARD_CAVE_TIMES)
    if not 1 <= requested <= 5:
        print("[藏宝洞] 设置次数须为1–5，跳过")
        return
    used = int((info.get("everyDaySetting") or {}).get("landformChallengeCnt") or 0)
    planned = min(requested, max(0, 5 - used))
    print("[藏宝洞] 今日已用%s/5次免费挑战；本轮最多%s次" % (used, planned))
    if planned <= 0:
        return

    def ticket_balance():
        result = flow.request("connector.roleHandler.getUserInfo", {})
        user = result.get("user") if isinstance(result, dict) else None
        if not isinstance(user, dict) or user.get("ticket") is None:
            raise RuntimeError("无法读取点券余额，停止挑战")
        return int(user["ticket"])

    ticket_before = ticket_balance()
    n = 0
    for turn in range(planned):
        current = flow.request("connector.entryHandler.entry",
                               {"index": RECORD_INDEX, "userAgent": flow.user_agent})
        current_info = current.get("info") if isinstance(current, dict) else None
        if not isinstance(current_info, dict):
            print("[藏宝洞] 无法复核免费次数，停止"); break
        count = int((current_info.get("everyDaySetting") or {}).get("landformChallengeCnt") or 0)
        if count >= 5 or count < used:
            print("[藏宝洞] 免费次数已满或状态异常，停止"); break
        if ticket_balance() != ticket_before:
            print("[藏宝洞] 点券余额发生变化，停止"); break
        recommended = flow.request("scene.cardHandler.getRecommend", {})
        rec = recommended.get("recommend") if isinstance(recommended, dict) else None
        if not rec:
            print("[藏宝洞] 无推荐目标，停止"); break
        tgt = rec[turn % len(rec)]
        eid = tgt.get("entityId")
        if not eid:
            print("[藏宝洞] 推荐目标缺少entityId，停止"); break
        b = flow.request("scene.cardHandler.beginBattle", {"entityId": eid})
        if not isinstance(b, dict) or b.get("code") != 200 or b.get("error") or b.get("consume"):
            print("[藏宝洞] %s 免费开战失败或出现消耗: %s" % (eid, b)); break
        if FIGHT_DELAY:
            time.sleep(2)
        e = flow.request("scene.cardHandler.endBattle", {"entityId": eid, "win": 1})
        if not isinstance(e, dict) or e.get("code") != 200 or e.get("error") or e.get("consume"):
            print("[藏宝洞] %s 结算失败或出现消耗: %s" % (eid, e)); break
        after_ticket = ticket_balance()
        if after_ticket != ticket_before:
            raise RuntimeError("[藏宝洞] 点券余额变化 %s→%s，已停止" %
                               (ticket_before, after_ticket))
        refreshed = flow.request("connector.entryHandler.entry",
                                 {"index": RECORD_INDEX, "userAgent": flow.user_agent})
        fresh_info = refreshed.get("info") if isinstance(refreshed, dict) else None
        fresh_count = int(((fresh_info or {}).get("everyDaySetting") or {}).get("landformChallengeCnt") or 0)
        if fresh_count != count + 1:
            print("[藏宝洞] 免费次数变化异常 %s→%s，停止" % (count, fresh_count)); break
        bag = defaultdict(int)
        _agg_drops(bag, e.get("give"))
        n += 1
        used = fresh_count
        print("[藏宝洞] 第%d次 %s 胜利: %s；免费次数%s/5，点券%s" %
              (n, eid, dict(bag), used, after_ticket))
        time.sleep(SLEEP)
    print("[藏宝洞] 共胜利 %d/%d 次；点券 %s→%s" %
          (n, planned, ticket_before, ticket_balance()))


def clear_copy_once(flow, mid, label):
    my_rnd = random.randint(0, 9999)
    r1 = flow.request("scene.copyHandler.createSinglePlayerCopy",
                      {"mid": mid, "rnd": my_rnd})
    if isinstance(r1, dict) and r1.get("error"):
        print("[%s] mid=%s 失败: %s" % (label, mid, r1.get("error"))); return False
    bag = defaultdict(int)
    _agg_drops(bag, r1.get("drops"))
    finish_args = {"win": 1, "rnd": r1["rnd"] ^ my_rnd, "star": 3}
    finish_args.update(combat_stats(mid, drops=r1.get("drops")))
    r2 = flow.request("scene.copyHandler.finishSingleCopy", finish_args)
    if isinstance(r2, dict) and r2.get("error"):
        print("[%s] mid=%s 结算失败: %s" % (label, mid, r2.get("error"))); return False
    print("[%s] mid=%s 通关 dailyCount=%s 掉落=%s"
          % (label, mid, r2.get("dungeon", {}).get("dailyCount"),
             dict(bag) or "无(首通/任务奖另行结算)"))
    return True


def run_halo(flow, info):
    from halo_solo import run_halo_solo
    target = max(1, int(HALO_MAX_RUNS or 1))
    done = 0
    for index in range(1, target + 1):
        # run_halo_solo 会重新进档并更新 info，所以每轮都按最新的剩余次数判断
        check = weekly_unlock.halo_unlock(info)
        if check["state"] != "open":
            print("[十绝阵] %s，跳过（不发请求）" % check["reason"]); break
        g = flow.request("scene.haloHandler.getDungeonId", {})
        did = g.get("dungeonId")
        if did is None:
            print("[十绝阵] 未取到 dungeonId:", g.get("error") or g); break
        did = int(did)
        print("[十绝阵] 第 %d/%d 次：当前关卡 %s, 选择 %s 分档, 奖励剩余 %s 次"
              % (index, target, did, HALO_TARGET_SCORE,
                 (info.get("halo") or {}).get("haloRewardCnt", 0)))
        if not run_halo_solo(flow, info, did, RECORD_INDEX, HALO_TARGET_SCORE):
            break
        done += 1
        if index < target:
            time.sleep(SLEEP)
    if target > 1:
        print("[十绝阵] 本次完成 %d/%d 次" % (done, target))


def run_manhuang(flow, info):
    """按界面选的本次次数打蛮荒；每次前重新进档，以最新的共享宝箱剩余次数为准。"""
    target = max(1, int(MANHUANG_MAX_RUNS or 1))
    done = 0
    for index in range(1, target + 1):
        if index > 1:
            fresh = flow.request("connector.entryHandler.entry",
                                 {"index": RECORD_INDEX, "userAgent": flow.user_agent})
            if not isinstance(fresh, dict) or fresh.get("code") != 200 \
                    or fresh.get("error") or not isinstance(fresh.get("info"), dict):
                print("[蛮荒] 第 %d 次前刷新存档失败，停止本项: %s" % (index, fresh))
                break
            info.clear(); info.update(fresh["info"])
        if not _manhuang_once(flow, info):
            break
        done += 1
    if target > 1:
        print("[蛮荒] 本次完成 %d/%d 次" % (done, target))


def _manhuang_once(flow, info):
    overall = weekly_unlock.manhuang_unlock(info)
    if overall["state"] != "open":
        print("[蛮荒] %s，跳过（不发请求）" % overall["reason"]); return False
    power = weekly_unlock.active_power(info)
    # 确定目标关卡: MANHUANG_MID>0 用指定的, 否则自动选战力达标且已通关的最高关
    if MANHUANG_MID and MANHUANG_MID > 0:
        target_mid = MANHUANG_MID
        check = weekly_unlock.manhuang_stage_unlock(info, target_mid)
        if check["state"] != "open":
            print("[蛮荒] 指定关卡 %s 不可打：%s，跳过（不发请求）"
                  % (MANHUANG_MID, check["reason"])); return False
    else:
        target_mid = weekly_unlock.manhuang_auto_mid(info)
        if target_mid is None:
            print("[蛮荒] 没有战力达标且已通关的关卡（出战战力 %s），跳过（不发请求）"
                  % weekly_unlock.format_power(power)); return False
    row = weekly_unlock.manhuang_stage(target_mid)
    target_name = row[1] if row else str(target_mid)
    need_power = row[3] if row else None

    # 根据模式转换mid: 多人版1400xxx, 单人版1410xxx(+10000)
    mode_label = "多人版" if MANHUANG_MODE == "multi" else "单人版"
    actual_mid = target_mid if MANHUANG_MODE == "multi" else target_mid + 10000

    # 登录/重新进存档时已有共享宝箱次数；getDungeonTreasureDrop 只在 BOSS 死后调用。
    # 不为了查询次数额外发该请求，避免改变当前副本的宝箱状态。
    treasure = info.get("dungeonTreasure") or {}
    record = treasure.get("1400100") or treasure.get(1400100) or {}
    remain = int(record.get("remainCnt", 0))
    print("[蛮荒] 目标=%s(%s, mid=%s) 出战战力=%s/需%s 共享宝箱剩余=%s次"
          "(所有副本共享, 用尽即停不扣点券)"
          % (target_name, mode_label, actual_mid,
             weekly_unlock.format_power(power),
             weekly_unlock.format_power(need_power), remain))
    if remain <= 0:
        print("[蛮荒] 今日共享宝箱次数已用完, 跳过(不发请求不扣点券)"); return False

    # 蛮荒完整流程: 创建→BOSS死(查看宝箱getDungeonTreasureDrop)→领取(getDungeonTreasureReward)→结算
    my_rnd = random.randint(0, 9999)
    r1 = flow.request("scene.copyHandler.createSinglePlayerCopy",
                      {"mid": actual_mid, "rnd": my_rnd})
    if not isinstance(r1, dict) or r1.get("error") or r1.get("code") not in (None, 200) \
            or "rnd" not in r1:
        print("[蛮荒-%s] 创建失败: %s" % (target_name, r1)); return False

    # BOSS死亡时查看宝箱掉落(必须在结算前调用)
    chest_bag = defaultdict(int)
    try:
        cd = flow.request("scene.copyHandler.getDungeonTreasureDrop", {})
        if not isinstance(cd, dict) or cd.get("error") or cd.get("code") not in (None, 200):
            raise ValueError("查询宝箱失败: %s" % cd)
        chest_drops = cd.get("drop") or []
        # 客户端按每件掉落的 dropIndex 发送 {"i": index}，不能用空参数一次领取。
        for i, drop in enumerate(chest_drops):
            if not isinstance(drop, dict):
                continue
            index = drop.get("dropIndex", i)
            cr = flow.request("scene.copyHandler.getDungeonTreasureReward", {"i": index})
            if not isinstance(cr, dict) or cr.get("error") or cr.get("code") != 200:
                print("[蛮荒-%s] 宝箱第%s件领取失败: %s" % (target_name, index, cr))
                continue
            give = cr.get("give") or []
            if isinstance(give, dict):
                give = [give]
            _agg_drops(chest_bag, give)
        if not chest_drops:
            print("[蛮荒-%s] 宝箱无掉落" % target_name)
    except Exception as e:
        print("[蛮荒-%s] 宝箱异常: %s" % (target_name, e))

    # 最后结算
    finish_args = {"win": 1, "rnd": r1["rnd"] ^ my_rnd, "star": 3}
    finish_args.update(combat_stats(actual_mid, drops=r1.get("drops")))
    r2 = flow.request("scene.copyHandler.finishSingleCopy", finish_args)
    if not isinstance(r2, dict) or r2.get("error") or r2.get("code") not in (None, 200):
        print("[蛮荒-%s] 结算失败: %s" % (target_name, r2)); return False
    print("[蛮荒-%s] 通关 dailyCount=%s 宝箱材料=%s"
          % (target_name, r2.get("dungeon", {}).get("dailyCount"),
             dict(chest_bag) or "无"))
    time.sleep(SLEEP)
    return True


def _fls_unlock_week(flow, mid, name):
    my_rnd = random.randint(0, 9999)
    r1 = flow.request("scene.copyHandler.createSinglePlayerCopy",
                      {"mid": mid, "rnd": my_rnd})
    
    # 拦截创建扣费
    if r1.get("error"):
        print("[福禄寿-%s] 解锁create失败: %s" % (name, r1.get("error"))); return False
    if r1.get("consume"):
        cons_str = str(r1.get("consume"))
        if "ticket" in cons_str or "点券" in cons_str:
            print("[福禄寿-%s] 警告！创建副本触发了点券消耗，已强制拦截: %s" % (name, cons_str))
            return False

    finish_args = {"win": 1, "rnd": r1["rnd"] ^ my_rnd, "star": 3,
                   "sceneBuffScore": 120}
    finish_args.update(combat_stats(mid, drops=r1.get("drops")))
    r2 = flow.request("scene.copyHandler.finishSingleCopy", finish_args)
                       
    # 拦截结算扣费
    if r2.get("error"):
        print("[福禄寿-%s] 解锁finish失败: %s" % (name, r2.get("error"))); return False
    if r2.get("consume"):
        cons_str = str(r2.get("consume"))
        if "ticket" in cons_str or "点券" in cons_str:
            print("[福禄寿-%s] 警告！结算触发了点券消耗，已强制拦截: %s" % (name, cons_str))
            return False

    print("[福禄寿-%s] 真打成功" % name)
    time.sleep(SLEEP)
    return True

def _flushou_free_max(mid, vip):
    """每日免费挑战次数 = Dungeon.dailyCountMax + 该 VIP 档的 vipCountMax。

    福/禄/寿三关的 vipCountMax 都是 "0;0;0;1;1;1;1;1;1"：基础 1 次，VIP3 起 +1 次。
    读不到配表时退回旧口径（2 if vip>=3 else 1），保持可用。
    """
    row = (game_config.table("Dungeon") or {}).get(str(mid)) or {}
    try:
        base = int(row.get("dailyCountMax") or 0)
        extra_list = [int(x) for x in str(row.get("vipCountMax") or "").split(";") if x.strip()]
    except (TypeError, ValueError):
        base, extra_list = 0, []
    if base <= 0 or not extra_list:
        return 2 if vip >= 3 else 1
    extra = extra_list[vip] if 0 <= vip < len(extra_list) else extra_list[-1]
    return base + max(0, extra)


def _flushou_can_sweep(vip):
    """VIP.flsSweep：该等级是否解锁福禄寿扫荡（VIP3 起）。读不到表时退回 vip>=3。"""
    row = (game_config.table("VIP") or {}).get(str(vip)) or {}
    try:
        return bool(int(row.get("flsSweep") or 0))
    except (TypeError, ValueError):
        return vip >= 3


def run_flushou(flow, info):
    if FLUSHOU_MODE not in ("all", "once"):
        raise ValueError("福禄寿执行模式无效")
    vip = int((info.get("vip") or {}).get("level") or 0)
    can_sweep = _flushou_can_sweep(vip)
    dun = info.setdefault("dungeon", {})
    if not can_sweep:
        print("[福禄寿] VIP%s 未解锁扫荡(flsSweep=0)，按免费次数直接真打" % vip)

    for mid, name in FLUSHOU_MIDS:
        free_max = _flushou_free_max(mid, vip)
        used = _dungeon_dcount(info, mid)

        # 无论高低VIP，只要当前记录次数已满，直接跳过
        if used >= free_max:
            print("[福禄寿-%s] 今日免费已用完(%d/%d), 跳过(不花点券)" % (name, used, free_max))
            continue

        target_used = free_max if FLUSHOU_MODE == "all" else min(free_max, used + 1)
        unlock_tried = False

        while used < target_used:
            # 双重循环守卫：防止因意外跳出导致死循环扣费
            if used >= free_max:
                break

            # 低VIP（flsSweep=0）不发必然被拒的扫荡请求，直接真打
            if not can_sweep:
                unlock_tried = True
                if _fls_unlock_week(flow, mid, name):
                    used += 1
                    rec = dun.setdefault(str(mid), {"id": mid, "dailyCount": 0})
                    rec["dailyCount"] = used
                    time.sleep(SLEEP)
                    continue
                break

            # 高VIP走这里基本100%成功，低VIP会报错进入下方分支
            r = flow.request("scene.copyHandler.sweepBuffCopy", {"mid": mid})
            err = r.get("error") if isinstance(r, dict) else "返回格式异常"

            # 1. 扫荡成功
            if not err:
                used += 1
                rec = dun.setdefault(str(mid), {"id": mid, "dailyCount": 0})
                rec["dailyCount"] = used
                buffs = r.get("buffs")
                print("[福禄寿-%s] 免费扫荡成功(%d/%d) buff数=%s"
                      % (name, used, free_max, len(buffs) if buffs else 0))
                time.sleep(SLEEP)
                continue

            # 2. 积分不足，打一次攒积分（每个星每次运行最多一次）
            if "积分" in str(err) and not unlock_tried:
                unlock_tried = True
                if _fls_unlock_week(flow, mid, name):
                    used += 1
                    rec = dun.setdefault(str(mid), {"id": mid, "dailyCount": 0})
                    rec["dailyCount"] = used
                    time.sleep(SLEEP)
                    continue
                break

            # 3. 配表说已解锁但服务端仍以 VIP 拦下：降级真打一次，不再重复真打
            if "VIP" in str(err) and not unlock_tried:
                unlock_tried = True
                print("[福禄寿-%s] VIP%s 扫荡被服务端拦下，降级真打一次（已开启防扣费保护）..."
                      % (name, vip))
                if _fls_unlock_week(flow, mid, name):
                    used += 1
                    rec = dun.setdefault(str(mid), {"id": mid, "dailyCount": 0})
                    rec["dailyCount"] = used
                    time.sleep(SLEEP)
                    continue
                break

            # 4. 其他未知错误
            print("[福禄寿-%s] 今日跳过: %s" % (name, err))
            break


def _soul_farm_mid(info):
    """主线最高已通关普通关（主线顺序解锁，通关记录取最靠后的一关）；没有记录返回 None。"""
    try:
        from main_progress import MIDS as main_mids, state as main_state
    except Exception:
        return None
    cleared = main_state(info).get("cleared") or []
    if not cleared:
        return None
    return max(cleared, key=lambda m: main_mids.index(m) if m in main_mids else -1)


def run_soul_farm(flow, info):
    """双倍灵魂窗口内连刷主线最高已通关关。

    灵魂加成全部由服务器结算（finishSingleCopy 回包 buffs），本地不模拟：
      - 福禄寿禄星 sceneBuffScore=120 落满档 -> 灵魂+100%，持续30分钟
      - 周五/六/日周末在线第1档（在线0分钟即领）-> 灵魂+100%，持续90分钟
    灵魂/经验等 coin 类由 finish 结算入账，不走地面拾取；
    地面材料逐件 syncDropInfo 捡进背包（公式同 clear_dungeon），
    结算统计按用了一张妖王贴上报（useBossCardCnt=1）。
    捡到的道具在最后一轮后统一处理一次：背包原本就有的（合并）保留，
    原本没有的新材料出售；强化石与不可售道具一律保留。
    """
    rounds = max(0, int(SOUL_FARM_ROUNDS))
    if rounds <= 0:
        print("[灵魂爆刷] 轮数配置为 0，跳过")
        return
    mid = _soul_farm_mid(info)
    if not mid:
        print("[灵魂爆刷] 存档没有主线通关记录，跳过")
        return
    dc = int((info.get("dungeon", {}).get(str(mid)) or {}).get("dailyCount") or 0)
    print("[灵魂爆刷] 关卡=%s 本轮=%d次 当前dailyCount=%d（禄星/周末双倍窗口内收益×2）"
          % (mid, rounds, dc))
    picked = defaultdict(int)   # 本次捡到的道具(type=="item")，最后一轮后统一判断出售
    soul_total = 0              # 灵魂由 finish 结算入账，不在 give 里，单独累计
    done = 0
    for i in range(rounds):
        stop_control.check()
        my_rnd = random.randint(0, 9999)
        r1 = flow.request("scene.copyHandler.createSinglePlayerCopy",
                          {"mid": mid, "rnd": my_rnd})
        if isinstance(r1, dict) and r1.get("error"):
            print("[灵魂爆刷] 第%d次创建失败: %s" % (i + 1, r1.get("error")))
            break
        xor = r1["rnd"] ^ my_rnd
        round_soul = 0
        picked_cnt = 0
        for d_i, d in enumerate(r1.get("drops") or []):
            if d.get("type") == "coin":
                if d.get("subType") == "spirit":
                    try:
                        round_soul += int(d.get("count") or 0)
                    except (TypeError, ValueError):
                        pass
                continue  # 灵魂/经验/金币由结算入账，不做地面拾取
            rand = random.randint(1, 10000)
            try:
                sr = flow.request("scene.copyHandler.syncDropInfo",
                                  {"index": (d_i + rand) ^ xor, "key": rand ^ my_rnd})
            except Exception as exc:
                print("[灵魂爆刷] 掉落拾取异常(第%d件): %s" % (d_i + 1, exc))
                continue
            if not (isinstance(sr, dict) and sr.get("code") == 200):
                continue
            gives = sr.get("give") or []
            for g in gives:
                if isinstance(g, dict) and g.get("type") == "item":
                    item_id = str(g.get("subType") or g.get("id"))
                    if item_id:
                        try:
                            picked[item_id] += int(g.get("count") or 0)
                        except (TypeError, ValueError):
                            pass
                        picked_cnt += 1
        finish_args = {"win": 1, "rnd": xor, "star": 3}
        finish_args.update(combat_stats(mid, drops=r1.get("drops"), boss_card=1))
        r2 = flow.request("scene.copyHandler.finishSingleCopy", finish_args)
        if not isinstance(r2, dict) or r2.get("code") != 200 or r2.get("error"):
            print("[灵魂爆刷] 第%d次结算失败: %s" % (i + 1, r2))
            break
        done += 1
        soul_total += round_soul
        print("[灵魂爆刷] 第%d/%d次 本轮灵魂≈%d 捡取%d件 累计灵魂≈%d"
              % (i + 1, rounds, round_soul, picked_cnt, soul_total))
        time.sleep(SLEEP)
    if picked:
        # 最后一次出售：新材料（背包原本没有的）统一卖，合并进已有存货的保留
        _sell_soul_farm_items(flow, picked)
    print("[灵魂爆刷] 完成%d/%d次，预估灵魂≈%d（双倍buff下按×2结算，以服务器为准）"
          % (done, rounds, soul_total))


def _sell_soul_farm_items(flow, picked):
    """灵魂爆刷捡到的道具在最后一轮后统一处理（判断口径同精英任务出售）。

    出售前重进档拿背包实况：原背包数量-本次捡到数量 > 0 视为「背包原有，
    合并保留」；否则视为新材料出售。强化石(101005*)与配置 isSell!=1 不参与，
    一律保留。每种道具只发一次 sellObject、不自动重试；502=二级密码拦截。
    """
    from bag_warehouse_run import reenter, inventory, _prop_catalog

    catalog = _prop_catalog()
    names = {iid: (item_labels.name_of(iid) or iid) for iid in picked}
    kept = [iid for iid in picked
            if iid.startswith("101005")
            or str(catalog.get(iid, {}).get("isSell")) != "1"]
    if kept:
        print("[灵魂爆刷] 保留强化石/不可售：%s" % "、".join(
            "%s×%d" % (names[iid], picked[iid]) for iid in kept), flush=True)
    to_sell = [iid for iid in picked if iid not in set(kept)]
    if not to_sell:
        return
    try:
        fresh = reenter(flow, RECORD_INDEX)
    except Exception as exc:
        print("[灵魂爆刷] WARN 出售前重进档失败，本次不卖：%s" % exc, flush=True)
        return
    bag_now = inventory(fresh).get("bag") or {}
    merged, sell_list = [], []
    for iid in to_sell:
        if int(bag_now.get(iid, 0)) - int(picked[iid]) > 0:
            merged.append("%s×%d" % (names[iid], picked[iid]))
        else:
            sell_list.append((iid, int(picked[iid])))
    if merged:
        print("[灵魂爆刷] 背包原有该材料，保留合并：%s" % "、".join(merged), flush=True)
    if not sell_list:
        return
    sold = {}
    stopped = False
    for iid, count in sell_list:
        if stopped:
            print("[灵魂爆刷] WARN 已停止后续出售：%s×%d 保留在背包"
                  % (names[iid], count))
            continue
        try:
            r = flow.request("scene.itemHandler.sellObject",
                             {"id": iid, "count": count, "type": "item"}, timeout=15)
            time.sleep(SLEEP)
        except Exception as exc:
            print("[灵魂爆刷] WARN 出售 %s×%d 请求异常：%s" % (names[iid], count, exc))
            if _link_lost(exc):
                raise
            continue
        code = r.get("code") if isinstance(r, dict) else None
        err = r.get("error") if isinstance(r, dict) else None
        if code == 502:
            print("[灵魂爆刷] WARN 出售需要二级密码，本次未执行，后续不再出售")
            stopped = True
            continue
        if code != 200 or err:
            print("[灵魂爆刷] WARN 出售 %s×%d 未成功：%s"
                  % (names[iid], count, err or r))
            continue
        sold[iid] = count
        print("[灵魂爆刷] 出售新材料 %s×%d" % (names[iid], count), flush=True)
    if not sold:
        return
    try:
        fresh2 = reenter(flow, RECORD_INDEX)
        after = inventory(fresh2).get("bag") or {}
        for iid, count in sold.items():
            expected = int(bag_now.get(iid, 0)) - count
            actual = int(after.get(iid, 0))
            if actual != expected:
                print("[灵魂爆刷] WARN %s 出售核对不上：应剩 %d，实际 %d"
                      % (names[iid], expected, actual))
            else:
                print("[灵魂爆刷] 出售核对通过：%s 剩 %d" % (names[iid], actual),
                      flush=True)
    except Exception as exc:
        print("[灵魂爆刷] WARN 出售后重进档核对失败：%s" % exc, flush=True)


def run_mid_autumn(flow, info):
    # 中秋博饼: 明确只发免费类型, 每日计数预检, 单次请求不重试。
    daily = info.get("everyDaySetting") if isinstance(info, dict) else None
    if not isinstance(daily, dict):
        print("[中秋博饼] 缺少每日状态，无法确认免费次数，跳过")
        return
    try:
        used = int(daily.get("boCakeCnt", 0) or 0)
    except (TypeError, ValueError):
        print("[中秋博饼] 免费次数格式异常，跳过")
        return
    if used >= 1:
        print("[中秋博饼] 今日免费次数已用完(%d/1)，跳过" % used)
        return
    try:
        r = flow.request("scene.activityHandler.midBoCake", {"type": 0})
    except Exception as e:
        print("[中秋博饼] 免费试掷异常(不重试): %s" % e)
        return
    err = r.get("error") if isinstance(r, dict) else "返回格式异常"
    if err:
        print("[中秋博饼] 免费试掷失败(不重试): %s" % err)
        return
    updated_daily = r.get("everyDaySetting")
    if isinstance(updated_daily, dict):
        daily.update(updated_daily)
    elif "boCakeCnt" in r:
        daily["boCakeCnt"] = r["boCakeCnt"]
    print("[中秋博饼] 免费试掷完成，饼档=%s 积分=%s 奖励=%s"
          % (r.get("bcId"), r.get("points"), r.get("give") or []))


JIN_QIU_ACTIVITY_ID = 2051
JIN_QIU_FREE_MAX = 1


def _jin_qiu_free_reward_id(info, activity_id):
    """Mirror RedPacketManager.getRecId: latest unclaimed recharge record, or empty string."""
    rows = info.get("rechargeActivity") or {}
    if isinstance(rows, dict):
        rows = rows.values()
    elif not isinstance(rows, (list, tuple)):
        return ""
    reward_id = ""
    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            matches_activity = int(row.get("activityId", -1)) == int(activity_id)
        except (TypeError, ValueError):
            matches_activity = False
        if matches_activity and str(row.get("status")) != "2":
            reward_id = str(row.get("id") or "")
    return reward_id


def run_jin_qiu(flow, info):
    """Claim only 金秋送福's one daily free 金秋蜜意 box; never use paid types."""
    if not isinstance(info, dict):
        print("[金秋送福] 缺少存档信息，无法确认免费状态，跳过")
        return False
    daily = info.get("everyDaySetting")
    red_packet = info.get("redPacket")
    if not isinstance(daily, dict) or not isinstance(red_packet, dict):
        print("[金秋送福] 服务器未返回红包/每日状态，跳过")
        return False
    try:
        activity_id = int(red_packet.get("id", -1))
    except (TypeError, ValueError):
        activity_id = -1
    if activity_id != JIN_QIU_ACTIVITY_ID:
        print("[金秋送福] 当前红包活动ID=%s，不是本期金秋送福(%d)，跳过"
              % (red_packet.get("id"), JIN_QIU_ACTIVITY_ID))
        return False
    # Flash EveryDaySetting initializes omitted counters to zero.
    try:
        used = int(daily.get("redPacketFreeGiftDayNum", 0) or 0)
    except (TypeError, ValueError):
        print("[金秋送福] 每日免费次数格式异常，跳过")
        return False
    if used >= JIN_QIU_FREE_MAX:
        print("[金秋送福] 今日免费开箱已用完(%d/%d)，跳过"
              % (used, JIN_QIU_FREE_MAX))
        return False

    # The client sends the current eligible recharge-record id; this is empty
    # when there is no recharge record, which is normal for the free type=0.
    reward_id = _jin_qiu_free_reward_id(info, activity_id)
    try:
        result = flow.request("scene.activityHandler.getRedPacketReward",
                              {"type": 0, "id": reward_id})
    except Exception as e:
        print("[金秋送福] 免费开箱请求异常(不重试): %s" % e)
        return False
    if not isinstance(result, dict):
        print("[金秋送福] 返回格式异常(不重试)，避免重复请求")
        return False
    error = result.get("error")
    if error:
        print("[金秋送福] 免费开箱失败(不重试): %s" % error)
        return False

    updated_daily = result.get("everyDaySetting")
    if isinstance(updated_daily, dict):
        daily.update(updated_daily)
    elif "redPacketFreeGiftDayNum" in result:
        daily["redPacketFreeGiftDayNum"] = result["redPacketFreeGiftDayNum"]
    used_after = daily.get("redPacketFreeGiftDayNum", used + 1)
    give = result.get("give") or result.get("drops") or []
    print("[金秋送福] 金秋蜜意免费开箱完成，今日次数=%s/%d，奖励=%s"
          % (used_after, JIN_QIU_FREE_MAX, give))
    return True


def run_cloud_ladder(flow, info):
    """使用当天免费机会，处理额外免费投掷，并领取已到达档位。"""
    thresholds = (6, 40, 80, 120)  # CloudLadderHelp: 奖励索引 0–3
    ladder = info.get("cloudLadder") or {}
    daily = info.get("everyDaySetting") or {}

    def claim_eligible(state):
        pos = int(state.get("pos") or 0)
        claimed = state.get("reward") or {}
        for index, threshold in enumerate(thresholds):
            if pos < threshold or str(index) in claimed or index in claimed:
                continue
            reward = flow.request("scene.activityHandler.getCloudLadderReward", {"i": index})
            if not isinstance(reward, dict) or reward.get("code") != 200 or reward.get("error") or reward.get("consume"):
                print("[云梯夺宝] 档位%s领奖失败: %s" % (index, reward))
                break
            print("[云梯夺宝] 领取达到%s格的奖励: %s" % (threshold, reward.get("give")))
            state = reward.get("cloudLadder") or state
            claimed = state.get("reward") or claimed
        return state

    ladder = claim_eligible(ladder)
    used = int(daily.get("cloudLadderCount") or 0)
    if used >= 1 and int(ladder.get("event") or 0) != 1:
        print("[云梯夺宝] 今日免费投掷已用完，跳过付费投掷")
        return
    # 格子事件1会给予额外免费投掷；次数上限防止异常响应导致循环。
    for roll_num in range(1, 13):
        if used >= 1 and int(ladder.get("event") or 0) != 1:
            break
        response = flow.request("scene.activityHandler.cloudLadder", {})
        if not isinstance(response, dict) or response.get("code") != 200 or response.get("error") or response.get("consume"):
            print("[云梯夺宝] 第%s次免费投掷停止: %s" % (roll_num, response))
            break
        operations = response.get("operate") or []
        ladder = response.get("cloudLadder") or ladder
        updated = response.get("everyDaySetting") or {}
        used = int(updated.get("cloudLadderCount", used))
        print("[云梯夺宝] 第%s次投掷，服务器点数=%s，当前位置=%s，格子奖励=%s" %
              (roll_num, [row.get("point") for row in operations],
               ladder.get("pos"), [row.get("give") for row in operations]))
        ladder = claim_eligible(ladder)
        if int(ladder.get("pos") or 0) >= 120:
            break
        time.sleep(SLEEP)
    info["cloudLadder"] = ladder
    daily["cloudLadderCount"] = used


def run_stove(flow, info=None):
    """普通聚灵池：只使用VIP免费聚灵次数，不消费聚灵石。"""
    def checked(reply, action):
        if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
            raise RuntimeError("[聚灵池] %s失败：%s" % (action, reply))
        return reply
    def refresh():
        return checked(flow.request("connector.entryHandler.entry", {
            "index": RECORD_INDEX, "userAgent": flow.user_agent}), "读取存档")["info"]
    def ticket():
        user = checked(flow.request("connector.roleHandler.getUserInfo", {}), "读取点券").get("user") or {}
        if user.get("ticket") is None:
            raise RuntimeError("[聚灵池] 无法确认点券余额")
        return int(user["ticket"])
    from runtime_paths import find_table
    with open(find_table("feature_config", "PetElfLottery.json"), encoding="utf-8") as stream:
        row = json.load(stream)["1"]
    info = refresh()
    vip = int((info.get("vip") or {}).get("level") or 0)
    quotas = [int(x) for x in row["vipFreeNum"].split(";")]
    if not 0 <= vip < len(quotas):
        raise RuntimeError("[聚灵池] VIP等级不在配置范围")
    daily = info.get("everyDaySetting")
    if not isinstance(daily, dict):
        raise RuntimeError("[聚灵池] 缺少每日状态，停止")
    counts = daily.get("petElfLottery", {})
    if not isinstance(counts, dict):
        raise RuntimeError("[聚灵池] 每日次数格式异常，停止")
    used = int(counts.get("1", 0))
    if used < 0:
        raise RuntimeError("[聚灵池] 每日次数异常，停止")
    if quotas[vip] <= used:
        print("[聚灵池] VIP%s免费次数%s/%s，跳过（不消耗聚灵石或点券）" % (vip, used, quotas[vip]))
        return
    before_ticket = ticket()
    reply = checked(flow.request("scene.petHandler.petElfLottery", {"id": 1}), "免费聚灵")
    if reply.get("consume"):
        raise RuntimeError("[聚灵池] 免费聚灵出现非预期消耗：%s" % reply["consume"])
    after = refresh()
    after_used = int(((after.get("everyDaySetting") or {}).get("petElfLottery") or {}).get("1", 0))
    after_ticket = ticket()
    if after_used != used + 1 or after_ticket != before_ticket:
        raise RuntimeError("[聚灵池] 核对异常：次数%s→%s；点券%s→%s" % (used, after_used, before_ticket, after_ticket))
    print("[聚灵池] 免费聚灵成功；次数%s→%s；点券%s→%s；奖励%s" %
          (used, after_used, before_ticket, after_ticket, reply.get("give")))
    return reply


def buy_mystery_shop(flow):
    # 买 MYSTERY_BUY_TIMES 次; 先 getMysteryShop 拿到各格位商品, 按格位号【靠后优先】买, 买完自动刷新下一批
    bought = 0
    while bought < MYSTERY_BUY_TIMES:
        r = flow.request("scene.shopHandler.getMysteryShop", {})
        stall = ((r or {}).get("mysteryShop") or {}).get("stall") or {}
        if not stall:
            print("[神秘商店] 当前无在售商品, 停止"); break
        progressed = False
        for sn in sorted(stall.keys(), key=lambda s: int(s), reverse=True):  # 格位号降序
            if bought >= MYSTERY_BUY_TIMES:
                break
            buy = flow.request("scene.shopHandler.buyMysteryShop", {"stallNum": int(sn)})
            err = buy.get("error") if isinstance(buy, dict) else None
            if err:
                print("[神秘商店] 买格位%s(商品%s)跳过: %s" % (sn, stall.get(sn), err)); continue
            cost = (buy.get("consume") or [{}])[0].get("count")
            bought += 1
            progressed = True
            print("[神秘商店] 第%d次(格位%s 商品%s) 花灵魂%s -> %s"
                  % (bought, sn, stall.get(sn), cost, buy.get("give")))
            time.sleep(SLEEP)
        if not progressed:
            break  # 这一轮一格都没买成(都已售/报错), 不再死循环
    print("[神秘商店] 共购买 %d 次(目标%d次)" % (bought, MYSTERY_BUY_TIMES))


LOTTERY_ROUTE = "scene.monsterCardHandler.lottery"  # 妖王招募：{"id":1}=普通，{"id":2}=精英
LOTTERY_TICKET_ID = "101039001"                     # 普通招募券；本项只走免费次数，绝不消耗它


def _lottery_row(row_id):
    """读 MonsterCardLottery 配置行：feature_config 里是副本，附件是完整表。"""
    from runtime_paths import find_table, res_roots
    candidates = [find_table("feature_config", "MonsterCardLottery.json")]
    candidates += [os.path.join(d, "MonsterCardLottery.json")
                   for d in res_roots("附件", "配置表_20261012_1")]
    for path in candidates:
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8-sig") as stream:
                data = json.load(stream)
        except (OSError, ValueError):
            continue
        row = data.get(str(row_id)) if isinstance(data, dict) else None
        if isinstance(row, dict):
            return row
    raise RuntimeError("[妖王招募] 读不到 MonsterCardLottery.json 第%s行" % row_id)


def _vip_free_quota(info):
    """(VIP等级, 普通招募免费额度)；配置表缺失时抛 RuntimeError。"""
    row = _lottery_row(1)
    vip = int(((info or {}).get("vip") or {}).get("level") or 0)
    quotas = [int(x) for x in str(row.get("vipFreeNum") or "").split(";") if x.strip()]
    if not quotas:
        raise RuntimeError("[妖王招募] 配置缺少 vipFreeNum")
    return vip, (quotas[vip] if 0 <= vip < len(quotas) else quotas[-1])


def run_monster_card_lottery(flow, info=None, target=0):
    """妖王·普通招募：招募 n 次，n 由存档 VIP 等级决定，只使用免费次数。

    n = MonsterCardLottery.json[1].vipFreeNum[VIP等级]（VIP0=1、VIP1–2=2、VIP3–8=3）；
    n 次用完立即停止，不用招募券补齐。次数字段：info.everyDaySetting.monsterCardLottery
    ["freeNum_1"]=已用免费次数，["limit_1"]=今日已招募总次数。
    日志只写结果与奖励，原样回包不打印。
    """
    if info is None:
        reply = flow.request("connector.entryHandler.entry",
                             {"index": RECORD_INDEX, "userAgent": flow.user_agent})
        if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
            print("[妖王招募] 读取存档失败：%s；跳过" % reply, flush=True)
            return
        info = reply.get("info") or {}
    vip, free_quota = _vip_free_quota(info)
    n = min(free_quota, target) if target > 0 else free_quota
    counts = (info.get("everyDaySetting") or {}).get("monsterCardLottery")
    if not isinstance(counts, dict):
        # entry 的 everyDaySetting 稀疏：没带这个字段就是今日还没招募过（客户端同样按 0 处理）
        print("[妖王招募] 存档未带今日招募次数，按 0 次处理；首次招募后按回包核对", flush=True)
        counts = {}
    free_used = int(counts.get("freeNum_1") or 0)
    total_used = int(counts.get("limit_1") or 0)
    todo = min(max(0, n - free_used), max(0, n - total_used))
    if todo <= 0:
        if total_used >= n:
            print("[妖王招募] 今日已招募 %d 次（VIP%s 目标 %d），跳过" % (total_used, vip, n), flush=True)
        else:
            print("[妖王招募] VIP%s 今日免费次数已用完（%d/%d），跳过；不消耗普通招募券"
                  % (vip, free_used, free_quota), flush=True)
        return
    done = 0
    suspect_ticket = False
    for i in range(1, todo + 1):
        try:
            reply = flow.request(LOTTERY_ROUTE, {"id": 1})
        except Exception as exc:
            print("[!] 妖王招募 第%d次请求异常：%s；未重试" % (i, exc), flush=True)
            break
        if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
            detail = reply.get("error") or reply if isinstance(reply, dict) else reply
            print("[!] 妖王招募 第%d次失败：%s；未重试" % (i, detail), flush=True)
            break
        done += 1
        updated = (reply.get("everyDaySetting") or {}).get("monsterCardLottery")
        updated = updated if isinstance(updated, dict) else {}
        known = updated.get("freeNum_1") is not None
        prev_free = free_used
        free_used = int(updated.get("freeNum_1", free_used + 1))
        total_used = int(updated.get("limit_1", total_used + 1))
        print("[妖王招募] 第%d次（免费）成功：%s；今日 %d/%d，免费 %d/%d%s"
              % (i, item_labels.give_text(reply.get("give")), total_used, n,
                 free_used, free_quota, "" if known else "（回包未带次数）"), flush=True)
        if reply.get("consume") or (known and free_used <= prev_free):
            suspect_ticket = True
            print("[!] 妖王招募 第%d次没有走免费次数（freeNum %d→%d，消耗 %s）；"
                  "可能动了普通招募券(道具%s)，立即停止"
                  % (i, prev_free, free_used, reply.get("consume"), LOTTERY_TICKET_ID),
                  flush=True)
            break
        if i < todo:
            time.sleep(SLEEP)
    if suspect_ticket:
        print("[!] 妖王招募 本次完成 %d 次；最后一次未按免费计数，请核对背包普通招募券"
              % done, flush=True)
    else:
        print("[妖王招募] 本次完成 %d 次（VIP%s 目标 %d），未使用普通招募券"
              % (done, vip, n), flush=True)


def run_wanxiang(flow, info):
    """丹熏山免费次数来自共享宝箱，不使用历史 dailyCount 判断。"""
    mid = int(resolve_stage_pick(info, [300113], STAGE_OVERRIDE.get("wanxiang")))
    if mid != 300113:
        raise ValueError("万象古树目前只支持丹熏山(300113)")
    # 服务器按角色等级放行（当前需要 130）；低级存档先判掉，免得把整次日常跑崩
    need = _need_level(mid)
    level = max(int((info.get(p) or {}).get("level") or 0) for p in ("p1", "p2"))
    if need and level < need:
        print("[万象古树] 角色等级 %d 不足（需要 %d），本项跳过" % (level, need))
        return
    def checked(reply, action):
        if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
            raise RuntimeError("[万象古树] %s失败：%s" % (action, reply))
        return reply
    def points():
        user = checked(flow.request("connector.roleHandler.getUserInfo", {}), "读取点券").get("user") or {}
        if user.get("ticket") is None:
            raise RuntimeError("[万象古树] 无法读取点券余额")
        return int(user["ticket"])
    before_ticket = points()
    for number in range(1, min(MAX_TIMES, 2) + 1):
        info = checked(flow.request("connector.entryHandler.entry", {
            "index": RECORD_INDEX, "userAgent": flow.user_agent}), "读取存档").get("info") or {}
        record = (info.get("dungeonTreasure") or {}).get("1400600") or {}
        remain = int(record.get("remainCnt") or 0)
        if remain <= 0:
            print("[万象古树] 共享宝箱免费次数已用完，停止（不花点券）")
            break
        client_rnd = random.randint(0, 9999)
        reply = flow.request("scene.copyHandler.createSinglePlayerCopy", {
            "mid": mid, "rnd": client_rnd})
        if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
            error = reply.get("error") if isinstance(reply, dict) else reply
            print("[万象古树] 创建副本失败：%s；本项停止（不花点券）" % error)
            break
        created = reply
        if created.get("rnd") is None:
            print("[万象古树] 创建副本未返回结算随机数；本项停止")
            break
        xor = int(created["rnd"]) ^ client_rnd
        finished = False
        bag = defaultdict(int)
        try:
            if created.get("consume"):
                raise RuntimeError("[万象古树] 免费创建出现非预期消耗：%s" % created["consume"])
            for ordinal, drop in enumerate(created.get("drops") or []):
                if drop.get("type") == "exp":
                    continue
                salt = random.randint(1, 10000)
                reply = checked(flow.request("scene.copyHandler.syncDropInfo", {
                    "index": (int(drop.get("dropIndex", ordinal)) + salt) ^ xor,
                    "key": salt ^ client_rnd}), "拾取掉落")
                _agg_drops(bag, reply.get("give"))
            chest = checked(flow.request("scene.copyHandler.getDungeonTreasureDrop", {}), "读取免费宝箱")
            if chest.get("consume") or not chest.get("drop"):
                raise RuntimeError("[万象古树] 未取得免费宝箱奖励，停止")
            for ordinal, drop in enumerate(chest["drop"]):
                if drop.get("type") == "coin" and drop.get("subType") == "exp":
                    continue
                reward = checked(flow.request("scene.copyHandler.getDungeonTreasureReward", {
                    "i": int(drop.get("dropIndex", ordinal))}), "领取宝箱奖励")
                if reward.get("consume"):
                    raise RuntimeError("[万象古树] 宝箱出现非预期消耗")
                _agg_drops(bag, reward.get("give"))
            if FIGHT_DELAY:
                time.sleep(25)
            checked(flow.request("scene.copyHandler.finishSingleCopy",
                                 dict({"win": 1, "rnd": xor, "star": 3},
                                      **combat_stats(mid, drops=created.get("drops")))), "结算")
            finished = True
            after = checked(flow.request("connector.entryHandler.entry", {
                "index": RECORD_INDEX, "userAgent": flow.user_agent}), "核对存档").get("info") or {}
            after_remain = int(((after.get("dungeonTreasure") or {}).get("1400600") or {}).get("remainCnt") or 0)
            after_ticket = points()
            if after_ticket != before_ticket or after_remain != remain - 1:
                raise RuntimeError("[万象古树] 核对异常：点券%s→%s；次数%s→%s" %
                                   (before_ticket, after_ticket, remain, after_remain))
            print("[万象古树] 第%s次通关；免费次数%s→%s；点券%s；领取%s" %
                  (number, remain, after_remain, after_ticket, dict(bag)))
        finally:
            if not finished:
                try:
                    flow.request("scene.copyHandler.finishSingleCopy", {"win": 0, "rnd": xor, "star": 0})
                except Exception:
                    pass


def run_nine_tower(flow, info):
    # 九宫玄塔全塔共享 NINE_TOWER_MAX=3 次/天; 自动选最高已通关/已解锁层, 把3次都打在这一层(预检防扣ticket)
    value = STAGE_OVERRIDE.get("nine")
    target = resolve_stage_pick(info, _NINE_POOL, value)
    remain = quota_remain(info, _NINE_POOL, NINE_TOWER_MAX)
    print("[九宫玄塔] 选层=%s 今日免费剩余=%s" % (target, remain))
    # 服务器还会校验逐层前置（例如四层 100041 要求主线 21「雷罚殿」）和角色等级；
    # 自动选层只按塔内通关数推算，可能选中还进不去的层。创建被拒不会扣次数，
    # 所以自动模式下按层从高到低退一档重试，都进不去就跳过本项。
    fallbacks = []
    if value == STAGE_NEXT:
        fallbacks = sorted(
            (mid for mid in _NINE_POOL[:9]
             if mid < target and int((_dungeon_rec(info, mid) or {}).get("passNum") or 0) > 0),
            reverse=True)
    candidates = [target] + fallbacks
    for index, mid in enumerate(candidates):
        label = "九宫玄塔·%s(%s)" % (mid, "已解锁层" if value == STAGE_NEXT
                                     else ("自选" if value else "最高层"))
        try:
            clear_dungeon(flow, info, mid, label, False,
                          quota=(_NINE_POOL, NINE_TOWER_MAX))
            return
        except RuntimeError as exc:
            text = str(exc)
            if "前置关卡" not in text and "等级不足" not in text:
                raise
            reason = text.rsplit(": ", 1)[-1]
            if index + 1 < len(candidates):
                print("[九宫玄塔] 第%s层暂不可进（%s），改打下一低层" % (mid, reason))
            else:
                print("[九宫玄塔] 第%s层暂不可进（%s），本项跳过" % (mid, reason))


def run_xuanta_event(flow, info):
    """限时任务玄塔有灵：只使用一次免费九宫玄塔挑战。"""
    qid = 2014

    def task_state():
        response = flow.request("scene.questHandler.getQuestList", {})
        if not isinstance(response, dict) or response.get("code") != 200:
            print("[玄塔有灵] 读取任务失败: %s" % response)
            return None
        return next((q for q in response.get("quest", []) if q.get("id") == qid), {})

    quest = task_state()
    if quest is None:
        return False
    if not quest:
        accepted = flow.request("scene.questHandler.acceptQuest", {"qId": qid})
        if accepted.get("code") != 200 or accepted.get("error"):
            print("[玄塔有灵] 接取失败或活动未开放: %s" % (accepted.get("error") or accepted))
            return False
        quest = accepted.get("quest") or {}
        print("[玄塔有灵] 限时任务接取成功")
    if quest.get("status") == 3:
        print("[玄塔有灵] 任务奖励已领取")
        return False
    used_tower = False
    if quest.get("status") == 1:
        remain = quota_remain(info, _NINE_POOL, NINE_TOWER_MAX)
        if remain is not None and remain <= 0:
            print("[玄塔有灵] 九宫玄塔免费次数已用完，等待下次再完成")
            return False
        target = resolve_stage_pick(info, _NINE_POOL, STAGE_OVERRIDE.get("nine"))
        if target not in _NINE_POOL:
            print("[玄塔有灵] 所选九宫玄塔关卡不在任务范围内")
            return False
        count, _ = clear_dungeon(flow, info, target, "玄塔有灵·%s" % target,
                                 False, quota=(_NINE_POOL, NINE_TOWER_MAX), max_runs=1)
        used_tower = count == 1
        if not used_tower:
            print("[玄塔有灵] 未完成本次九宫玄塔挑战")
            return False
        quest = task_state()
        if quest is None:
            return used_tower
    if quest.get("status") == 2:
        reward = flow.request("scene.questHandler.commitQuest", {"qId": qid})
        if reward.get("code") == 200 and not reward.get("error"):
            verified = task_state()
            if verified and verified.get("status") == 3:
                print("[玄塔有灵] 奖励领取成功并已核对: %s" % (reward.get("give") or []))
            else:
                print("[玄塔有灵] 领奖返回成功，但任务状态未核对为已领")
        else:
            print("[玄塔有灵] 奖励领取失败: %s" % (reward.get("error") or reward))
    else:
        print("[玄塔有灵] 当前任务状态%s，暂不可领奖" % quest.get("status"))
    return used_tower


def select_demon_tower_layer(flow, info, chosen_layer):
    """按战力选组并逐组切换；返回服务器当前 demonTower 状态，失败返回 None。"""
    choice = weekly_unlock.demon_tower_target(info, chosen_layer)
    if choice["state"] != "open":
        print("[镇妖塔] %s，跳过（不发请求）" % choice["reason"])
        return None
    target = choice["target"]
    need = choice["needPower"]
    power = choice["power"]
    if choice["fellBack"]:
        print("[镇妖塔] 第%d组战力不足，自动改打第%d组（出战战力 %s，需高于 %s）"
              % (choice["unlocked"], target, weekly_unlock.format_power(power),
                 weekly_unlock.format_power(need)))
    else:
        print("[镇妖塔] 目标第%d组（出战战力 %s，需高于 %s）"
              % (target, weekly_unlock.format_power(power),
                 weekly_unlock.format_power(need)))
    tower = info.get("demonTower") or {}
    cur = tower.get("cur") or {}
    layer = int(cur.get("layer") or 0)
    for _ in range(36):
        if layer == target:
            index = cur.get("index")
            try:
                passed_in_group = int(index)
            except (TypeError, ValueError):
                passed_in_group = -1
            state_text = ("本轮尚未开打" if passed_in_group < 0
                          else "组内进度 index=%d（本轮已打 %d 场）"
                          % (passed_in_group, passed_in_group + 1))
            print("[镇妖塔] 已选第%d组（第%d层起），%s"
                  % (target, (target - 1) * 10 + 1, state_text))
            return tower
        next_layer = layer + (1 if target > layer else -1 if target < layer else 0)
        if not (1 <= next_layer <= 16):
            break
        reply = flow.request("scene.demonTowerHandler.switchToLayer",
                             {"layer": next_layer})
        if not isinstance(reply, dict):
            print("[镇妖塔] 切层回包异常: %s" % reply); return None
        code = reply.get("code")
        if code == 501:
            print("[镇妖塔] WARN 切层请求被服务器拒绝（501）"); return None
        if code != 200 or reply.get("error"):
            print("[镇妖塔] 切换到第%s组失败: %s" %
                  (next_layer, reply.get("error") or code))
            return None
        new_tower = reply.get("demonTower") or {}
        new_cur = new_tower.get("cur") or {}
        new_layer = int(new_cur.get("layer") or 0)
        if not (1 <= new_layer <= 16) or \
                (new_layer == layer and new_cur.get("index") == cur.get("index")):
            print("[镇妖塔] 切层未推进，停止以免循环")
            return None
        print("[镇妖塔] 切层请求%s，服务器当前第%s组 index=%s" %
              (next_layer, new_layer, new_cur.get("index")))
        tower, cur, layer = new_tower, new_cur, new_layer
    print("[镇妖塔] 未能到达所选层段，停止挑战")
    return None


def _demon_tower_count(reply):
    count = ((reply or {}).get("demonTower") or {}).get("count") \
        if isinstance(reply, dict) else None
    return count if isinstance(count, int) else None


def run_demon_tower(flow, info):
    # 镇妖塔: info.demonTower.count = 今日【剩余挑战次数】。
    # 1 次挑战 = 从所选层段第1层起连打满5层（不中断），只扣 1 次；
    # 「本次次数」= 把这整段打完几遍。掉落按 dropIndex 逐件领取，不重试。
    remain = (info.get("demonTower") or {}).get("count", 0)
    if remain is None or remain <= 0:
        print("[镇妖塔] 今日挑战次数为0, 跳过(不花点券)")
        return
    chosen = select_demon_tower_layer(flow, info, DEMON_TOWER_TARGET_LAYER)
    if chosen is None:
        return
    remain = chosen.get("count", remain)
    planned = max(1, min(int(DEMON_TOWER_MAX_RUNS or 1), MAX_TIMES))
    if isinstance(remain, int) and remain > 0:
        planned = min(planned, remain)
    tower_ids = (chosen.get("cur") or {}).get("towerIds")
    floors = len(tower_ids) if isinstance(tower_ids, list) and 1 <= len(tower_ids) <= 5 \
        else DEMON_TOWER_FLOORS
    try:
        target_layer = int((chosen.get("cur") or {}).get("layer"))
    except (TypeError, ValueError):
        print("[镇妖塔] 读不到当前组号，停止")
        return
    print("[镇妖塔] 今日剩余挑战次数=%s, 本次计划完整挑战 %d 次（每次%d层）"
          % (remain, planned, floors))

    def route_ok(reply, label):
        if not isinstance(reply, dict):
            print("[镇妖塔] %s回包异常: %s" % (label, reply)); return False
        code = reply.get("code")
        if code == 501:
            print("[镇妖塔] WARN %s被服务器拒绝（501）" % label); return False
        if code != 200 or reply.get("error"):
            print("[镇妖塔] %s失败: %s" % (label, reply.get("error") or code))
            return False
        if reply.get("consume"):
            print("[镇妖塔] %s出现非预期消耗，停止: %s" % (label, reply.get("consume")))
            return False
        return True

    count_now = remain if isinstance(remain, int) else None

    def refresh_count():
        reply = flow.request("scene.demonTowerHandler.switchToLayer", {"layer": 0})
        if not isinstance(reply, dict) or reply.get("code") != 200 \
                or reply.get("error"):
            return None
        return _demon_tower_count(reply)

    before_bag = info.get("bag") or {}
    before_soul = int(((before_bag.get("item") or {}).get("101026006") or {}).get("count", 0))
    before_runes = len(before_bag.get("rune") or {})
    runs_done = 0
    floors_done = 0
    stop = False
    for run in range(1, planned + 1):
        if count_now is not None and count_now <= 0:
            print("[镇妖塔] 剩余挑战次数为0，停止")
            break
        if run > 1:
            # 打满 5 层后服务器会把 cur 推进到下一组（2026-11-06 实测：第1组打完回包 cur.layer=2）。
            # 紧接着直接 switchToLayer 回原组会被服务器忽略、回包仍是推进后的组，
            # 于是只能打 1 次就停。这里按客户端重新打开面板的流程先重新进档，再重新选组。
            time.sleep(max(SLEEP, DEMON_TOWER_REPLAY_WAIT))
            refreshed = flow.request("connector.entryHandler.entry",
                                     {"index": RECORD_INDEX, "userAgent": flow.user_agent})
            fresh_info = refreshed.get("info") if isinstance(refreshed, dict) else None
            if not isinstance(fresh_info, dict):
                print("[镇妖塔] 第%d次挑战前重新进档失败，停止（剩余次数保留）" % run)
                break
            info.clear()
            info.update(fresh_info)
            chosen = select_demon_tower_layer(flow, info, DEMON_TOWER_TARGET_LAYER)
            if chosen is None:
                time.sleep(SLEEP)
                chosen = select_demon_tower_layer(flow, info, DEMON_TOWER_TARGET_LAYER)
            if chosen is None:
                print("[镇妖塔] 第%d次挑战前无法回到目标层段，停止（剩余次数保留）" % run)
                break
            try:
                target_layer = int((chosen.get("cur") or {}).get("layer"))
            except (TypeError, ValueError):
                print("[镇妖塔] 第%d次挑战前读不到当前组号，停止" % run)
                break
            tower_ids = (chosen.get("cur") or {}).get("towerIds")
            floors = len(tower_ids) if isinstance(tower_ids, list) and 1 <= len(tower_ids) <= 5 \
                else DEMON_TOWER_FLOORS
            latest = chosen.get("count")
            if isinstance(latest, int):
                count_now = latest
            if count_now is not None and count_now <= 0:
                print("[镇妖塔] 剩余挑战次数为0，停止")
                break
        # 客户端每次打开面板都会发 switchToLayer(当前组)（DTProxy.getInfo ← setInitData），
        # 服务器据此把本轮进度复位到该组第1层；不发这条，已打满的组会报「已达到最后一层」。
        sel = flow.request("scene.demonTowerHandler.switchToLayer", {"layer": target_layer})
        if not route_ok(sel, "第%d次挑战选组" % run):
            break
        sel_cur = (sel.get("demonTower") or {}).get("cur") or {}
        try:
            sel_layer = int(sel_cur.get("layer"))
        except (TypeError, ValueError):
            sel_layer = 0
        if sel_layer != target_layer:
            print("[镇妖塔] WARN 选组回包为第%s组（预期第%d组），停止" % (sel_layer, target_layer))
            break
        latest = _demon_tower_count(sel)
        if latest is not None:
            count_now = latest
        if sel_cur.get("index") not in (None, -1):
            print("[镇妖塔] 注意：选组后组内 index=%s 未复位，若开战被拒请到游戏内确认"
                  % sel_cur.get("index"))
        before_run = count_now
        run_floors = 0
        for floor in range(1, floors + 1):
            b = flow.request("scene.demonTowerHandler.beginChallenge", {"type": 0})
            if not route_ok(b, "第%d次挑战第%d层开战" % (run, floor)):
                if floor == 1:
                    print("[镇妖塔] 提示：该组可能已打满或未复位，客户端里重新打开镇妖塔面板再试")
                stop = True
                break
            latest = _demon_tower_count(b)
            if latest is not None:
                count_now = latest
            # 镇妖塔没有 Dungeon.json 关卡配置，怪物数按层内波次给 50~120 随机
            stats = combat_stats(0, kills=random.randint(50, 120))
            e = flow.request("scene.demonTowerHandler.endChallenge",
                             dict({"win": 1}, **stats))
            if not route_ok(e, "第%d次挑战第%d层结算" % (run, floor)):
                print("[镇妖塔] WARN 已开战但结算失败，本次挑战次数可能已消耗，请到游戏内核对")
                stop = True
                break
            latest = _demon_tower_count(e)
            if latest is not None:
                count_now = latest
            bag = defaultdict(int)
            claim_failed = False
            for drop in e.get("give") or []:
                index = drop.get("dropIndex")
                if index is None:
                    print("[镇妖塔] 掉落缺少拾取序号，停止:", drop)
                    claim_failed = True
                    break
                picked = flow.request("scene.demonTowerHandler.getReward", {"index": index})
                if not isinstance(picked, dict) or picked.get("code") != 200 \
                        or picked.get("error"):
                    print("[镇妖塔] 拾取失败，序号%s: %s" %
                          (index, (picked or {}).get("error") if isinstance(picked, dict)
                           else picked))
                    claim_failed = True
                    break
                _agg_drops(bag, picked.get("give"))
            floors_done += 1
            run_floors += 1
            cur = (e.get("demonTower") or {}).get("cur") or {}
            print("[镇妖塔] 第%d次挑战 第%d/%d层：进度 layer=%s index=%s 已领取=%s"
                  % (run, floor, floors, cur.get("layer"), cur.get("index"), dict(bag)))
            if claim_failed:
                stop = True
                break
            time.sleep(SLEEP)
        if run_floors == floors:
            runs_done += 1
        if run_floors == 0 or stop:
            break
        # 整段只该扣 1 次；回包没带次数就用查层(layer=0)核对一次
        if count_now is None or count_now == before_run:
            probed = refresh_count()
            if probed is not None:
                count_now = probed
        if before_run is None or count_now is None:
            print("[镇妖塔] WARN 读不到挑战次数，打完本次后停止以免异常消耗")
            break
        used = before_run - count_now
        if used > 1:
            print("[镇妖塔] WARN 本次整段扣了 %d 次（预期1次），停止以免继续消耗" % used)
            break
        if used <= 0:
            print("[镇妖塔] WARN 本次整段次数未减少（%s→%s），继续但请到游戏内核对"
                  % (before_run, count_now))
    fresh = flow.request("connector.entryHandler.entry",
                         {"index": RECORD_INDEX, "userAgent": flow.user_agent}).get("info") or {}
    new_remain = (fresh.get("demonTower") or {}).get("count")
    new_cur = (fresh.get("demonTower") or {}).get("cur") or {}
    after_bag = fresh.get("bag") or {}
    after_soul = int(((after_bag.get("item") or {}).get("101026006") or {}).get("count", 0))
    after_runes = len(after_bag.get("rune") or {})
    print("[镇妖塔] 本次完成 %d 次完整挑战、共 %d 层；挑战次数 %s→%s；进度 layer=%s index=%s"
          % (runs_done, floors_done, remain, new_remain,
             new_cur.get("layer"), new_cur.get("index")))
    print("[镇妖塔] 背包核对: 符魂 %s→%s，灵符 %s→%s"
          % (before_soul, after_soul, before_runes, after_runes))


PET_FREE_RESET_MAX = 1   # 灵宠试炼每天免费重置次数(resetNumber=1); 再重置 resetTicket=400, 不做
PET_LAYER_MAX_DEFAULT = 21  # 周天上限兜底值, 运行时以 Common.json PetChallengeLayerMax 为准


def _pet_layer_stages(layer):
    # 每个"周天"6关: 周天L 的关卡id = 6*(L-1)+1 .. 6*L
    return list(range(6 * (layer - 1) + 1, 6 * layer + 1))


def _pet_clear_layer(flow, info, layer, tag=""):
    # 顺序通关当前周天内今日未打(dailyCnt=0)的关卡, 返回通关数
    pds = info.setdefault("petDungeonSetting", {})
    hist = pds.setdefault("dungeonHistory", {})
    n = 0
    for sid in _pet_layer_stages(layer):
        if (hist.get(str(sid)) or {}).get("dailyCnt", 0) > 0:
            continue
        b = flow.request("scene.petHandler.beginChallengeDungeon",
                         {"petDungeonId": sid})
        if isinstance(b, dict) and b.get("error"):
            print("[灵宠试炼%s] 第%d关停止: %s" % (tag, sid, b.get("error"))); break
        e = flow.request("scene.petHandler.endChallengeDugeon", {"win": 1})
        if isinstance(e, dict) and e.get("error"):
            print("[灵宠试炼%s] 第%d关结算失败: %s" % (tag, sid, e.get("error"))); break
        hist.setdefault(str(sid), {})["dailyCnt"] = 1
        n += 1
        print("[灵宠试炼%s] 周天%d 第%d关通关: %s"
              % (tag, layer, sid, e.get("give") or "ok"))
        time.sleep(SLEEP)
    return n


def run_pet_tower(flow, info):
    # 灵宠试炼: 每周天6关, 每天自然打一轮(dailyCnt); 还可【免费重置1次】再打一轮,
    # 超出免费重置要 resetTicket=400, 用 everyDaySetting.petDungeonResetCnt 预检, 绝不付费重置。
    pds = info.setdefault("petDungeonSetting", {})
    layer = int(pds.get("layerId") or 1)
    print("[灵宠试炼] 当前=第%d周天(关卡%s), 先打今日未通关卡"
          % (layer, _pet_layer_stages(layer)))
    total = _pet_clear_layer(flow, info, layer)

    eds = info.setdefault("everyDaySetting", {})
    reset_used = int(eds.get("petDungeonResetCnt", 0) or 0)
    if reset_used >= PET_FREE_RESET_MAX:
        print("[灵宠试炼] 今日免费重置已用(%d/%d), 不再重置(避免花ticket)"
              % (reset_used, PET_FREE_RESET_MAX))
    else:
        hist = pds.setdefault("dungeonHistory", {})
        frontier = next((s for s in _pet_layer_stages(layer)
                         if (hist.get(str(s)) or {}).get("dailyCnt", 0) == 0),
                        _pet_layer_stages(layer)[-1])
        r = flow.request("scene.petHandler.resetPetChallengeDungeon",
                         {"petDungeonId": frontier})
        err = r.get("error") if isinstance(r, dict) else None
        if err:
            print("[灵宠试炼] 免费重置失败(不重试, 避免付费): %s" % err)
        else:
            if isinstance(r, dict):
                if r.get("petDungeonSetting"):
                    info["petDungeonSetting"] = r["petDungeonSetting"]
                if r.get("everyDaySetting"):
                    eds.update(r["everyDaySetting"])
            print("[灵宠试炼] 免费重置成功(今日 %d/%d), 再打一轮"
                  % (int(eds.get("petDungeonResetCnt", reset_used + 1) or reset_used + 1),
                     PET_FREE_RESET_MAX))
            total += _pet_clear_layer(flow, info, layer, tag="-重置")
    print("[灵宠试炼] 第%d周天 本次共通关 %d 关" % (layer, total))
    _pet_try_next_layer(flow, info, layer)


def _pet_team_stats(info):
    """灵宠试炼出战队伍（petDungeonTeam）的总战力与最高等级；读不到返回 None。

    客户端 PetTowerModule.fightPower/maxLevel 同口径：队伍宠物战力求和、等级取最大。
    宠物要合并身上装备+背包两处（pet_collect_data.pets_map，与 PetHorseManager 一致）。
    """
    try:
        import pet_collect_data as pcd
    except Exception:
        return None
    team = [str(x) for x in (info.get("petDungeonTeam") or [])
            if str(x) not in ("", "-1")]
    pets = pcd.pets_map(info)
    powers, levels = [], []
    for entity_id in team:
        pet = pets.get(entity_id)
        if isinstance(pet, dict):
            if pet.get("fightPower") is not None:
                powers.append(int(pet["fightPower"]))
            if pet.get("level") is not None:
                levels.append(int(pet["level"]))
    if not powers or not levels:
        return None
    return sum(powers), max(levels)


def _pet_try_next_layer(flow, info, layer):
    # 镜像客户端口径(PetTowerManager.canGoNextLayer): 当前周天6关今日全通才允许升。
    # 升周天是手动按钮(toNextLayer), 自动化补上这一步; 除全通条件外还预检客户端
    # 显示的两项门槛(PetChallengeLayer 行: powerLimit战力/maxPetLevel宠等级),
    # 未满足不发送, 服务器仍会兜底拒绝。
    hist = info.get("petDungeonSetting", {}).get("dungeonHistory") or {}
    if not all((hist.get(str(sid)) or {}).get("dailyCnt", 0) > 0
               for sid in _pet_layer_stages(layer)):
        print("[灵宠试炼] 第%d周天未全通, 不升周天" % layer)
        return
    layer_row = None
    for cfg in game_config.table("PetChallengeLayer").values():
        if isinstance(cfg, dict) and int(cfg.get("id") or 0) == layer:
            layer_row = cfg
            break
    stats = _pet_team_stats(info)
    if layer_row and stats:
        power, level = stats
        need_power = int(layer_row.get("powerLimit") or 0)
        need_level = int(layer_row.get("maxPetLevel") or 0)
        if power < need_power or level < need_level:
            print("[灵宠试炼] 升周天条件未满足, 保持第%d周天"
                  "(出战总战力 %d/%d, 出战最高宠等级 %d/%d)"
                  % (layer, power, need_power, level, need_level))
            return
    elif layer_row and stats is None:
        print("[灵宠试炼] 读不到出战宠物数据, 跳过战力/等级预检, 由服务器把关")
    layer_max = PET_LAYER_MAX_DEFAULT
    for row in game_config.table("Common").values():
        if isinstance(row, dict) and row.get("PetChallengeLayerMax"):
            layer_max = int(row["PetChallengeLayerMax"])
            break
    if layer >= layer_max:
        print("[灵宠试炼] 已是最高周天(%d/%d), 无需升级" % (layer, layer_max))
        return
    r = flow.request("scene.petHandler.toNextLayer", {})
    err = r.get("error") if isinstance(r, dict) else None
    if err:
        print("[灵宠试炼] 升周天被拒(保持第%d周天, 不重试): %s" % (layer, err))
        return
    new_setting = (r or {}).get("petDungeonSetting") if isinstance(r, dict) else None
    new_layer = int((new_setting or {}).get("layerId") or layer + 1)
    if isinstance(new_setting, dict) and new_setting:
        info["petDungeonSetting"] = new_setting
    print("[灵宠试炼] 升周天成功: 第%d周天 -> 第%d周天 (上限%d)"
          % (layer, new_layer, layer_max))


def claim_dragon_treasure_tasks(flow, info):
    """Claim only completed Dragon Treasure quests (TaskDataVo label 91 / status 2)."""
    if not isinstance(info, dict) or not isinstance(info.get("dragonTreasure"), dict):
        print("[龙宫夺宝] 当前存档没有活动数据，跳过")
        return 0
    active_id = info["dragonTreasure"].get("activeId")
    if not active_id:
        print("[龙宫夺宝] 当前没有开放中的活动，跳过")
        return 0
    # info 是登录快照；龙宫任务可能在进档后才变成可领，先拉一次最新列表，失败退回快照
    quests = _fresh_quests(flow, "龙宫夺宝") or info.get("quest")
    if not isinstance(quests, list):
        print("[龙宫夺宝] 服务器未返回任务列表，跳过")
        return 0

    # The game groups these quests under label 91; status 2 is the claim button.
    ready = []
    for quest in quests:
        if not isinstance(quest, dict):
            continue
        try:
            qid = int(quest.get("id", 0))
            status = int(quest.get("status", 0))
        except (TypeError, ValueError):
            continue
        if str(qid).startswith("91") and status == 2:
            ready.append(qid)

    if not ready:
        print("[龙宫夺宝] 没有已完成待领取的任务")
        return 0

    claimed = 0
    for qid in ready:
        try:
            result = flow.request("scene.questHandler.commitQuest", {"qId": qid})
        except Exception as e:
            print("[龙宫夺宝] 任务%s领取异常(不重试): %s" % (qid, e))
            continue
        if not isinstance(result, dict):
            print("[龙宫夺宝] 任务%s返回格式异常(不重试)" % qid)
            continue
        error = result.get("error")
        if error:
            print("[龙宫夺宝] 任务%s领取失败: %s" % (qid, error))
            continue
        claimed += 1
        give = result.get("give") or result.get("drops") or []
        print("[龙宫夺宝] 任务%s奖励已领取: %s" % (qid, give))
        time.sleep(SLEEP)
    print("[龙宫夺宝] 已领取%d/%d个已完成任务" % (claimed, len(ready)))
    return claimed

def _liveness_state(info):
    """今日/本周活跃度与已领里程碑台账；登录回包里已经带了，不需要额外请求。"""
    daily = (info or {}).get("everyDaySetting") or {}
    weekly = (info or {}).get("everyWeekSetting") or {}
    return {
        "daily": int(daily.get("activePoint") or 0),
        "weekly": int(weekly.get("activePoint") or 0),
        "daily_claimed": {str(key) for key in (daily.get("livenessReward") or {})},
        "weekly_claimed": {str(key) for key in (weekly.get("livenessReward") or {})},
    }


def _liveness_sync(state, reply, add_point=0):
    """客户端领里程碑的回包会整包替换两套 setting（GrowthProxy.getRewardBack）。

    领任务的回包不带 setting，就沿用客户端的本地累加口径（GrowthProxy.commitBack），
    否则刚加完活跃度也判不出下一档够不够。
    """
    for key, name in (("everyDaySetting", "daily"), ("everyWeekSetting", "weekly")):
        node = (reply or {}).get(key)
        if isinstance(node, dict):
            state[name] = int(node.get("activePoint") or 0)
            state[name + "_claimed"] = {str(item) for item in (node.get("livenessReward") or {})}
        else:
            state[name] += int(add_point or 0)


def _fresh_quests(flow, tag="活跃"):
    """重新拉任务列表；登录快照里的任务状态在跑完其他任务后已过期。"""
    try:
        reply = flow.request("scene.questHandler.getQuestList", {})
    except Exception as exc:
        print("[%s] 刷新任务列表失败，按登录快照领取：%s" % (tag, exc))
        return None
    if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
        reason = (reply.get("error") or reply.get("code")) if isinstance(reply, dict) else reply
        print("[%s] 刷新任务列表失败，按登录快照领取：%s" % (tag, reason))
        return None
    quests = reply.get("quest")
    if not isinstance(quests, list):
        print("[%s] 刷新任务列表回包异常，按登录快照领取" % tag)
        return None
    return quests


def claim_liveness(flow, info=None):
    """领每日活跃任务与活跃度里程碑；只领回包里状态=2 的任务和已达分未领的档位。

    旧实现盲扫 990001~990032 逐个试领，并把「回复里没有 error」当成领取成功；
    服务器对未达标请求可以只回 code=501 而不带 error，那种回复不能报成成功。
    """
    tasks_cfg = game_config.table("Liveness")
    tiers_cfg = game_config.table("LivenessReward")
    quests = (info or {}).get("quest")
    state = _liveness_state(info)
    if not isinstance(quests, list):
        print("[活跃] 存档回包没有任务列表，跳过（不盲扫试领）")
        return
    # 收尾时大量活跃任务是本轮跑任务过程中才达标的，登录快照还是 status=1；
    # 先重新拉一次任务列表再判「可领」，拉不到才退回快照。
    fresh = _fresh_quests(flow)
    if fresh is not None:
        quests = fresh
    ready, pending, done = [], 0, 0
    for quest in quests:
        if not isinstance(quest, dict):
            continue
        qid = str(quest.get("id"))
        if not qid.isdigit() or qid[:2] != "99":
            continue
        status = int(quest.get("status") or 0)
        if status == 2:
            ready.append(int(qid))
        elif status == 1:
            pending += 1
        elif status == 3:
            done += 1
    print("[活跃] 今日活跃度%d、本周活跃度%d；活跃任务可领%d、未完成%d、已领%d"
          % (state["daily"], state["weekly"], len(ready), pending, done))

    claimed = 0
    for qid in sorted(ready):
        cfg = tasks_cfg.get(str(qid)) or {}
        name = cfg.get("name") or ("任务%s" % qid)
        reply = flow.request("scene.questHandler.commitQuest", {"qId": qid})
        if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
            reason = (reply.get("error") or reply.get("code")) if isinstance(reply, dict) else reply
            print("[活跃任务] %s WARN 未领到：%s" % (name, reason))
            continue
        claimed += 1
        point = int(cfg.get("activePoint") or 0)
        _liveness_sync(state, reply, point)
        print("[活跃任务] %s 领取：活跃度+%d，到手 %s"
              % (name, point, item_labels.give_text(reply.get("give"))))
        time.sleep(SLEEP)
    print("[活跃任务] 本次领取%d/%d个已达标的任务" % (claimed, len(ready)))

    if not tiers_cfg:
        print("[活跃里程碑] 本地缺少 LivenessReward 配置表，跳过")
        return
    tiers = sorted((row for row in tiers_cfg.values() if isinstance(row, dict)),
                   key=lambda row: int(row.get("id") or 0))
    reach = []
    for row in tiers:
        weekly = int(row.get("livenessType") or 0) == 1
        rid = str(row.get("id"))
        if rid in state["weekly_claimed" if weekly else "daily_claimed"]:
            continue
        if state["weekly" if weekly else "daily"] >= int(row.get("activePoint") or 0):
            reach.append(row)
    if not reach:
        print("[活跃里程碑] 没有已达分且未领取的档位")
        return
    got = 0
    for row in reach:
        rid = int(row.get("id"))
        label = "第%s档（%s）" % (rid, row.get("describe") or "活跃度里程碑")
        reply = flow.request("scene.livenessHandler.getReward", {"rewardId": rid})
        if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
            reason = (reply.get("error") or reply.get("code")) if isinstance(reply, dict) else reply
            print("[活跃里程碑] %s WARN 未领到：%s" % (label, reason))
            continue
        got += 1
        key = "weekly_claimed" if int(row.get("livenessType") or 0) == 1 else "daily_claimed"
        state[key].add(str(rid))
        _liveness_sync(state, reply)
        print("[活跃里程碑] %s 领取：到手 %s" % (label, item_labels.give_text(reply.get("give"))))
        time.sleep(SLEEP)
    print("[活跃里程碑] 本次领取%d/%d档" % (got, len(reach)))


ELITE_TASK_STATUS = {1: "已接取", 2: "可领取", 3: "已领取"}


def accept_daily_tasks(flow, info):
    """接取精英每日任务（taskClass=2），再把选关交给刷取阶段。

    选中关卡 = 自动选关 ∪ 手动勾选：自动关按存档进度倒序、数量取 VIP 接取上限，
    手动勾选始终保留不被覆盖；先接任务再打关。接取只发一次请求，回包核对
    任务 id/taskClass/status，不重试。
    """
    manual = sorted({int(m) for m in ELITE_MULTI_MIDS if int(m) in ELITE_STAGES},
                    reverse=True)
    # 接取余量按本槽存档判断：账号级执行时各槽互不相同
    quota = quota_from_info(info)
    if quota["remaining"] <= 0:
        print("[精英任务] VIP%d 今日接取次数已用完，自动接取暂不生效" % quota["vip"])
        return 0
    plan = auto_elite_plan(info)
    stones = stone_elite_mids(info)
    targets = sorted(set(plan["picked"]) | set(manual) | set(stones), reverse=True)
    globals()["ELITE_MULTI_MIDS"] = targets   # 接取与刷取必须用同一份选关
    progress = elite_progress(info)
    if plan["picked"]:
        print("[精英任务] 自动选关（VIP%d 可接 %d 关）：%s" % (
            quota_from_info(info)["vip"], plan["limit"], " → ".join(
                "%s（剩%d次）" % (_elite_label(mid),
                                 max(0, ELITE_MAX - _dungeon_dcount(info, mid)))
                for mid in plan["picked"])), flush=True)
    elif progress["unknown"]:
        print("[精英任务] WARN 存档没有精英通关记录，读不到进度，跳过自动选关")
    elif not progress["cleared"]:
        print("[精英任务] WARN 还没有已通关的精英关，跳过自动选关")
    else:
        print("[精英任务] WARN 已通关的精英关今日免费次数都已用完，自动选关为空")
    if plan["skipped"]:
        print("[精英任务] 今日次数已用完，自动跳过：%s" % "、".join(
            _elite_label(mid) for mid in plan["skipped"]))
    if manual:
        print("[精英任务] 手动追加：%s" % "、".join(
            _elite_label(mid) for mid in manual))
    if stones:
        print("[精英任务] 强化石选关追加：%s" % "、".join(
            _elite_label(mid) for mid in stones))
    if not targets:
        return 0
    tasks = _elite_quest_map(flow)
    accepted = 0
    print("[精英任务] VIP%d 今日接取 %d/%d 次，剩余 %d 次" %
          (quota["vip"], quota["used"], quota["limit"], quota["remaining"]))
    for mid in targets:
        remain = max(0, ELITE_MAX - _dungeon_dcount(info, mid))
        if remain <= 0:
            print("[精英任务] %s 今日免费次数已用完，不接取" % _elite_label(mid))
            continue
        entries = tasks.get(mid) or []
        if not entries:
            print("[精英任务] %s 查不到对应日常任务，跳过" % _elite_label(mid))
            continue
        for task in entries:
            qid = task.get("id")
            status = task.get("status")
            if status != 0:
                print("[精英任务] %s：%s，跳过接取"
                      % (_elite_label(mid), ELITE_TASK_STATUS.get(status, "状态%s" % status)))
                continue
            if quota["remaining"] <= 0:
                print("[精英任务] 今日接取机会已用完，停止接取")
                break
            result = flow.request("scene.questHandler.acceptQuest", {"qId": qid})
            if not isinstance(result, dict) or result.get("error") or result.get("code") != 200:
                print("[精英任务] WARN %s 接取失败：%s" % (
                    _elite_label(mid), (result.get("error") or result.get("code"))
                    if isinstance(result, dict) else result))
                continue
            quest = result.get("quest") or {}
            if quest.get("id") != qid or quest.get("taskClass") != 2 or quest.get("status") != 1:
                print("[精英任务] WARN %s 接取回包状态异常，任务未生效" % _elite_label(mid))
                continue
            accepted += 1
            quota["used"] += 1
            quota["remaining"] -= 1
            if isinstance(result.get("everyDaySetting"), dict):
                info["everyDaySetting"] = result["everyDaySetting"]
                quota = quota_from_info(info)
            print("[精英任务] %s 接取成功" % _elite_label(mid))
            time.sleep(SLEEP)
        if quota["remaining"] <= 0:
            print("[精英任务] 今日接取机会已用完，停止接取")
            break
    print("[精英任务] 本次接取 %d 项" % accepted)
    return accepted


def run_apprenticeship(flow, info, *, learn=True, teach=True):
    """Read current relationship and consume only the free daily actions."""
    result = flow.request("scene.apprenticeshipHandler.getApprenticeshipData", {})
    if not isinstance(result, dict) or result.get("error") or result.get("code", 200) != 200:
        print("[师徒] 读取状态失败: %s" % result)
        return
    daily = info.setdefault("everyDaySetting", {})
    if isinstance(result.get("everyDaySetting"), dict):
        daily.update(result["everyDaySetting"])

    students = result.get("my")
    teacher = result.get("master")
    if teach:
        pupil_count = len((students or {}).get("apprentice") or {}) if isinstance(students, dict) else 0
        if pupil_count and int(daily.get("giveLessonCnt") or 0) < 1:
            response = flow.request("scene.apprenticeshipHandler.giveLessons", {})
            if isinstance(response, dict) and not response.get("error") and response.get("code", 200) == 200:
                print("[师徒] 授课成功")
                daily.update(response.get("everyDaySetting") or {})
            else:
                print("[师徒] 授课失败: %s" % response)
        else:
            print("[师徒] 授课跳过：%s" % ("今日已授课" if pupil_count else "当前没有徒弟"))

    if learn:
        if not isinstance(teacher, dict):
            print("[师徒] 学艺跳过：当前没有师父")
        elif int(daily.get("personFreeLearnNum") or 0) >= 1:
            print("[师徒] 学艺跳过：今日免费次数已用完")
        else:
            pupils = teacher.get("apprentice") or {}
            liking = sum(int((entry or {}).get("liking") or 0) for entry in pupils.values()) if isinstance(pupils, dict) else 0
            tier = 1 if liking <= 499 else 2 if liking <= 1249 else 3
            response = flow.request("scene.apprenticeshipHandler.getBuffer", {"type": 0, "id": tier})
            if isinstance(response, dict) and not response.get("error") and response.get("code", 200) == 200:
                print("[师徒] 免费学艺成功（档位%d）" % tier)
                daily.update(response.get("everyDaySetting") or {})
            else:
                print("[师徒] 免费学艺失败: %s" % response)


_task_gap_armed = False


def _task_pace():
    global _task_gap_armed
    stop_control.check()
    if _task_gap_armed:
        time.sleep(TASK_GAP)
        # 间隔这 2 秒里也可能按下「做完本项停」，睡醒后再确认一次
        stop_control.check()
    _task_gap_armed = True


def _emit_save_state(flow):
    """结束后在同一条已鉴权连接上回读一次存档，把次数与周常直接回传界面。

    界面拿到这份快照就不用再为补读重新登录（少换票、query_entry、auth 三轮）。
    任何一步失败都只打一行提示，界面会自己退回一次完整补读。
    """
    import save_snapshot
    from teacher_trial import enter
    try:
        info = enter(flow, RECORD_INDEX)
    except Exception as exc:
        print("[存档] 结束后回读存档失败：%s；界面会再补读一次" % exc, flush=True)
        return
    try:
        wing = flow.request("scene.copyHandler.getDungeonWingId", {})
    except Exception as exc:
        wing = {"error": "请求异常：%s" % type(exc).__name__}
    try:
        elite = save_snapshot.elite_state(flow, info)
    except Exception as exc:
        print("[存档] 结束后读取任务列表失败：%s；界面会再补读一次" % exc, flush=True)
        elite = None
    try:
        payload = save_snapshot.build(info, RECORD_INDEX, daily_quota_report,
                                      wing, save_snapshot.selection(), elite)
    except Exception as exc:
        print("[存档] 结束后整理次数失败：%s；界面会再补读一次" % exc, flush=True)
        return
    save_snapshot.emit(payload)


_active_flow = None


def _close_run(flow):
    """本轮统一收尾：按需回传结束快照，再断开连接。"""
    if os.environ.get("ZM5_EMIT_SAVE_STATE") == "1":
        _emit_save_state(flow)
    try:
        flow.disconnect()
    except Exception:
        pass


def _link_lost(exc):
    """连接层中断（TLS 被关、连接被重置、等响应超时）：剩下的任务都发不出去。"""
    if isinstance(exc, (ssl.SSLError, ConnectionError, TimeoutError)):
        return True
    return isinstance(exc, OSError) and exc.errno in (32, 104, 110, 111,
                                                      10053, 10054, 10060, 10061)


def _link_lost_reason(exc):
    if isinstance(exc, ssl.SSLEOFError):
        return "服务器关掉了连接（SSL EOF），常见于同账号在别处登录、网络切换或服务器维护"
    if isinstance(exc, ssl.SSLError):
        return "TLS 连接异常：%s" % exc
    if isinstance(exc, TimeoutError):
        return "等待服务器响应超时（15 秒）"
    if isinstance(exc, ConnectionError):
        return "连接被重置或断开"
    return "网络错误：%s" % exc


_TASK_NAMES = None


def _task_name(key):
    """RUN_ 开关对应的界面任务名；活动副本执行器在任务目录里没有条目，单独补。"""
    global _TASK_NAMES
    if _TASK_NAMES is None:
        from toolbox_core import TASKS
        _TASK_NAMES = {row[1]: row[0] for row in TASKS}
        _TASK_NAMES.setdefault("RUN_ACTIVITY", "活动副本")
    return _TASK_NAMES.get(key, key)


# ---- 账号级任务运行统计 ----------------------------------------------------
# 原理：任务块自己打的日志都带 [任务名] 标签。在 stdout 前面挂一个只读不改
# 语的旁路扫描器，按标签把「执行了 / 跳过（原因）」记进台账，存档槽切换用
# 「进入存档槽 N」的日志跟随。窗口过期的任务在导入期就被关闸，块根本不跑、
# 没有输出，用 disabled_reason 做预检补进台账。
_LEDGER_SKIP_HINTS = ('跳过', '用完', '不足', '未开放', '已过期', '异常', '失败',
                      '不再执行', '暂未', '本轮到此')
_LEDGER_EXTRA_TAGS = {'成长祝福': 'RUN_GROWTH_BLESS', '通天祝福': 'RUN_TONGTIAN_BLESS',
                      '周末在线': 'RUN_WEEKEND_ONLINE', '新手活动': 'RUN_PERMANENT_FASHION',
                      '新手任务': 'RUN_PERMANENT_FASHION', '永久时装': 'RUN_PERMANENT_FASHION',
                      '庆典任务': 'RUN_CELEBRATION', '庆典档位': 'RUN_CELEBRATION',
                      '庆典': 'RUN_CELEBRATION', '15天登录': 'RUN_LANDING15_REWARD'}
_RUN_LEDGER = []           # {'slot','key','name','status','reason'}
_LEDGER_SEEN = set()       # 已记账的 key，一个任务只记第一条输出
_LEDGER_SLOT = {'slot': str(RECORD_INDEX)}


def _ledger_key_by_tag(tag):
    """日志标签 -> 任务 key；标签是名字前缀或全名（活动怪·火鸡烤盘 这类动态名）。"""
    from toolbox_core import TASKS
    for name, key, *_rest in TASKS:
        base = name.split('（')[0]
        if tag == name or tag == base or \
                (len(tag) >= 2 and (tag.startswith(base) or base.startswith(tag))):
            return key
    return _LEDGER_EXTRA_TAGS.get(tag)


def _ledger_scan_activity(rest):
    """[活动] 是活动副本执行器的统一标签，行内带具体活动名时记到该活动头上。

    版本横幅（游戏版本 v…本轮邪角色：…）不含动作，直接忽略，避免把横幅里
    的邪角色名字误记成已执行。
    """
    if not rest or rest.startswith('游戏版本'):
        return
    compact = rest.replace('·', '')
    from activity_boss_config import catalog
    for key, act in catalog().items():
        name = act.get('name') or ''
        if name and name.replace('·', '') in compact and key not in _LEDGER_SEEN:
            _LEDGER_SEEN.add(key)
            status = 'skip' if any(h in rest[:40] for h in _LEDGER_SKIP_HINTS) else 'done'
            _RUN_LEDGER.append({'slot': _LEDGER_SLOT['slot'], 'key': key,
                                'name': name, 'status': status, 'reason': rest[:70]})
            return


def _ledger_scan(line):
    line = line.strip()
    slot = _re.search(r'进入存档槽\s*(\d+)', line)
    if slot:
        _LEDGER_SLOT['slot'] = slot.group(1)
        return
    tag = _re.match(r'^\[([^\[\]]{2,14})\]', line)
    if not tag:
        return
    if tag.group(1) == '活动':
        _ledger_scan_activity(line[tag.end():].strip())
        return
    key = _ledger_key_by_tag(tag.group(1))
    if not key or key in _LEDGER_SEEN:
        return
    _LEDGER_SEEN.add(key)
    rest = line[tag.end():].strip()
    status = 'skip' if any(h in rest[:40] for h in _LEDGER_SKIP_HINTS) else 'done'
    _RUN_LEDGER.append({'slot': _LEDGER_SLOT['slot'], 'key': key,
                        'name': _task_name(key), 'status': status,
                        'reason': rest[:70]})


class _LedgerTee(object):
    """stdout 旁路：原样透传给真实 stdout（runner 抓取不受影响），只顺路扫描记账。"""

    def __init__(self, stream):
        self._stream = stream
        self._buf = ''

    def write(self, text):
        try:
            self._buf += text
            while '\n' in self._buf:
                line, self._buf = self._buf.split('\n', 1)
                if line.strip():
                    _ledger_scan(line)
        except Exception:
            pass
        return self._stream.write(text)

    def flush(self):
        return self._stream.flush()

    def __getattr__(self, name):
        return getattr(self._stream, name)


def _ledger_preflight(enabled):
    """导入期已被窗口关闸/星期限制挡掉的勾选项：块不执行也没有输出，预检补账。"""
    for key in enabled:
        if key in _LEDGER_SEEN:
            continue
        reason = _activity_disabled_reason(key) or (
            '仅周五、六、日开放' if key == 'RUN_WEEKEND_ONLINE'
            and not globals().get('weekend_online_active') else '')
        if reason:
            _LEDGER_SEEN.add(key)
            _RUN_LEDGER.append({'slot': '-', 'key': key, 'name': _task_name(key),
                                'status': 'skip', 'reason': reason[:70]})


_LEDGER_ABNORMAL_HINTS = ('异常', '失败', '错误', 'Traceback', '配置缺失', '未领到',
                          '无法', '连接中断', '超时')
_LEDGER_COUNT_HINTS = ('用完', '次数剩余', '剩余0', '已领过', '已领完', '已领取',
                       '已过期', '已完成', '次数已用', '免费次数')


def _print_run_summary():
    """账号级统计：次数用完类跳过属于正常不显示；只列真异常和其他原因跳过。"""
    abnormal, skipped = [], []
    for entry in _RUN_LEDGER:
        text = (entry['reason'] or '')
        if any(h in text for h in _LEDGER_ABNORMAL_HINTS):
            abnormal.append(entry)
        elif entry['status'] == 'skip' and not any(h in text for h in _LEDGER_COUNT_HINTS):
            skipped.append(entry)
    print('=' * 16 + ' 本轮任务统计 ' + '=' * 16, flush=True)
    if not abnormal and not skipped:
        print('[统计] 本轮全部正常（次数用完类跳过不计入）', flush=True)
    else:
        for entry in abnormal:
            head = '账号级' if entry['slot'] == '-' else '存档 %s' % entry['slot']
            print('[统计] %s：%s（异常）：%s'
                  % (head, entry['name'], entry['reason'] or '执行异常'), flush=True)
        for entry in skipped:
            head = '账号级' if entry['slot'] == '-' else '存档 %s' % entry['slot']
            print('[统计] %s：%s（跳过）：%s'
                  % (head, entry['name'], entry['reason'] or '条件不满足'), flush=True)
    print('=' * 44, flush=True)


sys.stdout = _LedgerTee(sys.stdout)


def main():
    # 「本轮任务」清单按界面任务注册顺序展示（=子任务运行顺序），不再按字母序；
    # 不在 TASKS 目录里的键（活动副本等）排在最后
    from toolbox_core import TASKS as _task_rows
    _task_order = {row[1]: i for i, row in enumerate(_task_rows)}
    enabled = sorted((k for k in globals()
                      if k.startswith("RUN_") and globals().get(k) is True),
                     key=lambda k: _task_order.get(k, 10 ** 6))
    if not enabled:
        print("[!] 本次没有任何勾选任务，请检查界面勾选后再执行", flush=True)
        return
    _ledger_preflight(enabled)
    if not _GUI_CONFIG_PATH:
        print("[配置] 未找到 gui_config.py，使用默认开关", flush=True)
    flow, info = None, None
    for attempt in range(3):
        try:
            flow, info = login()
            break
        except Exception as exc:
            text = str(exc).lower()
            network = isinstance(exc, (OSError, TimeoutError)) or \
                "timed out" in text or "urlopen error" in text or "connection" in text
            if network and attempt < 2:
                print("[!] 登录失败（第%d次）：%s；5 秒后重试" % (attempt + 1, exc), flush=True)
                time.sleep(5)
                continue
            print("[!] 登录失败：%s" % exc, flush=True)
            raise SystemExit(1)
    print("本轮任务：%s" % "、".join(_task_name(key) for key in enabled), flush=True)
    if AUTO_RECOMMEND:
        apply_auto_recommend(info, flow)
    global _active_flow
    _active_flow = flow
    # 先执行项：两个祝福登录后最先领，让双倍/200%加成覆盖整轮任务；只在开头领一次
    if RUN_GROWTH_BLESS:
        _task_pace()
        try:
            from growth_bless import run as run_growth_bless
            run_growth_bless(flow)
        except Exception as exc:
            print("[成长祝福] 领取异常，继续其他任务：%s" % exc, flush=True)
    if RUN_TONGTIAN_BLESS:
        _task_pace()
        try:
            from tongtian_bless import run as run_tongtian_bless
            run_tongtian_bless(flow)
        except Exception as exc:
            print("[通天祝福] 领取异常，继续其他任务：%s" % exc, flush=True)
    # 周末在线奖励：非周五/六/日一律不执行，哪怕界面存了勾选
    weekend_online_active = bool(RUN_WEEKEND_ONLINE)
    if weekend_online_active:
        reason = weekend_online.open_reason(info)
        if reason:
            print("[周末在线] %s，本地配置即使勾选也不执行" % reason, flush=True)
            weekend_online_active = False
    if weekend_online_active:
        _task_pace()
        try:
            weekend_online.run(flow, info, final=False)
        except Exception as exc:
            print("[周末在线] 首轮领取异常，继续其他任务：%s" % exc, flush=True)
    if RUN_FLUSHOU:
        _task_pace()
        run_flushou(flow, info)
    # 灵魂爆刷必须紧跟福禄寿/周末在线：禄星祝福只有30分钟，窗口越早用越满
    if RUN_SOUL_FARM:
        _task_pace()
        try:
            run_soul_farm(flow, info)
        except Exception as exc:
            print("[灵魂爆刷] 异常停止本项：%s" % exc, flush=True)
    if RUN_VIP_GIFT:
        _task_pace()
        claim_vip_gift(flow, info)
    if RUN_DEVOTE:
        _task_pace()
        do_devote(flow)
    if RUN_LANDING15_REWARD:
        _task_pace()
        try:
            from landing15_run import execute as _landing15_execute
            from landing15_run import state_window as _landing15_state_window
            def _landing15_refresh():
                fresh = flow.request('connector.entryHandler.entry',
                                     {'index': RECORD_INDEX, 'userAgent': flow.user_agent})
                if not isinstance(fresh, dict) or fresh.get('code', 200) != 200 or fresh.get('error'):
                    return None
                return fresh.get('info')
            _sw = _landing15_state_window(info)
            if _sw is not None:
                if _sw['state'] == 'expired':
                    print("[15天登录] 服务器实况：本期已结束（截止%s）；未发送请求"
                          % _sw['end'], flush=True)
                else:
                    _landing15_execute(flow, info, claim=True, refresh=_landing15_refresh)
            elif _activity_window_state('RUN_LANDING15_REWARD') == 'expired':
                print("[15天登录] 服务器未下发本期状态，配置包显示已结束；跳过", flush=True)
            else:
                _landing15_execute(flow, info, claim=True, refresh=_landing15_refresh)
        except Exception as exc:
            print("[15天登录] 异常停止本项：%s" % exc, flush=True)
    # 扩展日常任务共用一次进档读取：这一组里只有「幻兽派遣领奖 → 喂养」存在写后依赖，
    # 把唯一一次重读放在整组前面，取到的就是福禄寿打完本之后的存档。
    # 重读失败时退回登录进档那份（同一槽位、几分钟内），不让整组任务空跑。
    ext_keys = (RUN_MONTHCARD_REWARD, RUN_SHANFA_LIKE, RUN_WISH_POOL_REWARD,
                RUN_FAIRY_REWARD, RUN_FAIRY_FEED, RUN_PET_COLLECT)
    ext_info = info
    if any(ext_keys):
        try:
            fresh = flow.request('connector.entryHandler.entry',
                                 {'index': RECORD_INDEX, 'userAgent': flow.user_agent})
            if fresh.get('code', 200) != 200 or fresh.get('error'):
                raise RuntimeError(str(fresh))
            ext_info = fresh.get('info', fresh)
        except Exception as exc:
            print('[扩展日常] 本轮进档重读失败：%s；改用登录进档那份存档' % exc, flush=True)
    for enabled, module_name, action in [
        (RUN_MONTHCARD_REWARD, 'monthcard_run', 'do_claim'),
        (RUN_SHANFA_LIKE, 'shanfa_run', 'like_in_shanfa'),
        (RUN_WISH_POOL_REWARD, 'wish_pool_run', 'claim_prev'),
        (RUN_FAIRY_REWARD, 'fairy_run', 'do_reward'),
        (RUN_FAIRY_FEED, 'fairy_feed_run', 'do_feed_equipped'),
        (RUN_PET_COLLECT, 'pet_collect_run', 'do_daily'),
    ]:
        if enabled:
            _task_pace()
            try:
                import importlib
                module = importlib.import_module(module_name)
                kwargs = {'apply': True} if action in (
                    'like_in_shanfa', 'do_reward', 'do_feed_equipped', 'do_daily') else {}
                ok, message, _ = getattr(module, action)(flow, ext_info, **kwargs)
                print(('[OK] ' if ok else '[--] ') + message)
            except Exception as exc:
                print('[扩展日常] %s 执行失败：%s' % (module_name, exc))
    if RUN_APPRENTICE_LEARN or RUN_APPRENTICE_TEACH:
        _task_pace()
        try:
            run_apprenticeship(flow, info, learn=RUN_APPRENTICE_LEARN,
                               teach=RUN_APPRENTICE_TEACH)
        except Exception as exc:
            print("[师徒] 操作异常，继续其他任务: %s" % exc)
    if RUN_ARENA_REWARD:
        _task_pace()
        claim_arena_reward(flow, "arena", "竞技场", info)
    if RUN_PET_ARENA_REWARD:
        _task_pace()
        claim_arena_reward(flow, "petArena", "斗宠大会", info)
    if RUN_ARENA:
        _task_pace()
        battle_jjc(flow)
    if RUN_PET_ARENA:
        _task_pace()
        battle_pet_arena(flow)
    if RUN_PET_PVE:
        _task_pace()
        try:
            from pet_pve import run as run_pet_pve
            run_pet_pve(flow)
        except Exception as exc:
            print("[万兽秘境] 本项停止：%s" % exc, flush=True)
            if _link_lost(exc):
                raise
    if RUN_MYSTERY_SHOP:
        _task_pace()
        buy_mystery_shop(flow)
    if RUN_MONSTER_CARD_LOTTERY:
        _task_pace()
        try:
            run_monster_card_lottery(flow, info)
        except Exception as exc:
            print("[妖王招募] 本项停止：%s" % exc, flush=True)
    if RUN_BLACK_MARKET_SPIRIT:
        _task_pace()
        try:
            from black_market_run import buy_spirit_for_current
            result = buy_spirit_for_current(flow, RECORD_INDEX)
            if any(result.get(key) for key in ("purchased", "failed", "skipped")):
                print("[黑市] 本项汇总：成功 %d 件，失败 %d 件，跳过 %d 件"
                      % (result.get("purchased", 0), result.get("failed", 0),
                         result.get("skipped", 0)), flush=True)
        except Exception as exc:
            print("[黑市] 本项停止：%s" % exc, flush=True)
    if RUN_CARD_CAVE:
        _task_pace()
        run_card_cave(flow, info)
    if RUN_HALO:
        _task_pace()
        run_halo(flow, info)
    if RUN_MANHUANG:
        _task_pace()
        run_manhuang(flow, info)
    if RUN_FOREST:
        _task_pace()
        run_forest(flow, info)
    if RUN_THANK_DAY_LOGIN:
        # 感恩节-5天登录：查询即领取，模块内只发一次请求，靠响应 day/lastGetTime 核对
        _task_pace()
        from thank_day_login import run as run_thank_day
        try:
            run_thank_day(flow)
        except Exception as exc:
            print("[感恩节登录礼] 本项异常停止：%s" % exc, flush=True)
            if _link_lost(exc):
                raise
    if RUN_ACTIVITY_MONSTER:
        # 必须排在精英/日常副本之前：那些副本也会刷出活动怪并一键全捡，
        # 顶到常规上限再捡满就把今天钉死；本项自己刷才能卡出上限+1。
        # 每期换皮（小魔女/火鸡烤盘…）不需要改这里：标签、判据、上限全表驱动。
        _task_pace()
        from activity_monster_config import CurrentMonster
        level = max(int((info.get(p) or {}).get("level") or 0) for p in ("p1", "p2"))
        try:
            # 卡上限要多打一场（留 1 个、下一场冲上限+1），尝试上限放宽到 60
            CurrentMonster(info, level=level, max_runs=60).run(flow, RECORD_INDEX)
        except Exception as exc:
            print("[活动怪] 本项异常停止：%s" % exc, flush=True)
            if _link_lost(exc):
                raise
    if RUN_ELITE and ELITE_AUTO_TOP4:
        _task_pace()
        accept_daily_tasks(flow, info)
    if RUN_ELITE or RUN_SKY or RUN_TEN or MAIN_CUSTOM_MID:
        _task_pace()
        run_dungeons(flow, info)
    # 万象古树/丹熏山(mid=300113, 独立副本, 每天免费2次)
    if RUN_WANXIANG:
        _task_pace()
        try:
            run_wanxiang(flow, info)
        except Exception as exc:
            print('[万象古树] 本项异常停止：%s' % exc, flush=True)
            if _link_lost(exc):
                raise
    if RUN_NIGHTMARE_SKY:
        _task_pace()
        try:
            from nightmare_sky import run as run_nightmare_sky
            run_nightmare_sky(flow, info, RECORD_INDEX, NIGHTMARE_SKY_MAX_RUNS)
        except Exception as exc:
            print('[噩梦天树王] 异常停止本项：%s' % exc)
    if RUN_ACTIVITY:
        _task_pace()
        run_activity(flow, info)
    xuanta_used_tower = False
    if RUN_XUANTA_EVENT:
        _task_pace()
        try:
            xuanta_used_tower = run_xuanta_event(flow, info)
        except Exception as exc:
            print('[玄塔有灵] 本项异常停止：%s' % exc, flush=True)
            if _link_lost(exc):
                raise
    if RUN_NINE_TOWER and not xuanta_used_tower:
        _task_pace()
        try:
            run_nine_tower(flow, info)
        except Exception as exc:
            print('[九宫玄塔] 本项异常停止：%s' % exc, flush=True)
            if _link_lost(exc):
                raise
    elif RUN_NINE_TOWER and xuanta_used_tower:
        print("[九宫玄塔] 玄塔有灵已挑战一次，本轮跳过普通九宫玄塔刷取")
    if RUN_DEMON_TOWER:
        _task_pace()
        try:
            run_nightmare(flow, info)
        except Exception as exc:
            print('[噩梦关卡] 本项异常停止：%s' % exc, flush=True)
            if _link_lost(exc):
                raise
    if RUN_DEMON_TOWER2:
        _task_pace()
        try:
            run_demon_tower(flow, info)
        except Exception as exc:
            print('[镇妖塔] 本项异常停止：%s' % exc, flush=True)
            if _link_lost(exc):
                raise
    if RUN_PET_TOWER:
        _task_pace()
        try:
            run_pet_tower(flow, info)
        except Exception as exc:
            print('[灵宠试炼] 本项异常停止：%s' % exc, flush=True)
            if _link_lost(exc):
                raise
    if RUN_STAR_MAZE:
        _task_pace()
        try:
            from star_maze import run_star_maze
            run_star_maze(flow, info, RECORD_INDEX)
        except Exception as _e:
            print('[星斗幻境] 异常跳过: %r' % (_e,))
    if RUN_MID_AUTUMN:
        _task_pace()
        run_mid_autumn(flow, info)
    if RUN_JIN_QIU:
        _task_pace()
        run_jin_qiu(flow, info)
    if RUN_DRAGON_TREASURE_TASKS:
        _task_pace()
        claim_dragon_treasure_tasks(flow, info)
    if RUN_CLOUD_LADDER:
        _task_pace()
        run_cloud_ladder(flow, info)
    if RUN_CLIMB_HIGH:
        _task_pace()
        try:
            from climb_high import run as run_climb_high
            run_climb_high(flow, info, RECORD_INDEX, CLIMB_HIGH_SCORE)
        except Exception as exc:
            print('[重阳采菊] 异常停止本项：%s' % exc)
    if RUN_MAGIC_RABBIT:
        _task_pace()
        from activity_monster_config import MagicRabbit
        try:
            MagicRabbit(info).run(flow, RECORD_INDEX)
        except Exception as exc:
            print("[魔玉兔] 本项异常停止：%s" % exc, flush=True)
            if _link_lost(exc):
                raise
    if RUN_CYCLIC_TRIAL:
        _task_pace()
        from cyclic_trial import run as run_cyclic_trial
        try:
            run_cyclic_trial(flow, info, RECORD_INDEX, FIGHT_DELAY)
        except Exception as exc:
            print("[轮回试炼] 本项异常停止：%s" % exc, flush=True)
            if _link_lost(exc):
                raise
    if RUN_RELIC_TREASURE:
        # 遗迹寻宝：先领本期任务（残页主要来源），再全图提交胜利挖宝；只花免费残页
        _task_pace()
        try:
            from relic_treasure_run import run as run_relic_hunt
            run_relic_hunt(flow, info)
        except Exception as exc:
            print("[遗迹寻宝] 本项异常停止：%s" % exc, flush=True)
            if _link_lost(exc):
                raise
    if RUN_STOVE:
        _task_pace()
        run_stove(flow, info)
    if RUN_FREE_MAZE:
        _task_pace()
        try:
            from free_maze_daily import run_free_maze
            run_free_maze(flow, FREE_MAZE_MODE, UID)
        except Exception as _e:
            print("[迷宫活跃] 异常跳过: %s" % _e)
    if RUN_CELEBRATION:
        _task_pace()
        from celebration_daily import run as run_celebration_daily
        try:
            run_celebration_daily(flow, info, RECORD_INDEX)
        except Exception as _e:
            print("[庆典] 异常跳过: %s" % _e)
    if RUN_LIVENESS:
        _task_pace()
        claim_liveness(flow, info)
    from new_player_rewards import run as run_new_player_rewards
    if RUN_PERMANENT_FASHION:
        _task_pace()
        run_new_player_rewards(flow, info, RECORD_INDEX, 'fashion')
    if RUN_WHITE_DRAGON:
        _task_pace()
        from new_player_daily import run as run_new_player_daily
        run_new_player_daily(flow, info, RECORD_INDEX)
    if weekend_online_active:
        _task_pace()
        try:
            weekend_online.run(flow, None, final=True, wait_online=WEEKEND_WAIT_ONLINE)
        except Exception as exc:
            print("[周末在线] 收尾领取异常：%s" % exc, flush=True)
    if RUN_PERMANENT_FASHION:
        # 「在线20分钟」任务开场往往不够时长：整轮任务跑完后在线时长已自然
        # 累积，收尾再判一次；仍不够就留给明天开场领取，不阻塞等待挂机
        _task_pace()
        try:
            from new_player_rewards import final_online_pass
            final_online_pass(flow, RECORD_INDEX)
        except Exception as exc:
            print("[永久时装] 收尾在线任务核对异常：%s" % exc, flush=True)
            if _link_lost(exc):
                raise
    _close_run(flow)
    print("[存档] 存档槽 %d 结束" % RECORD_INDEX, flush=True)
    _print_run_summary()


if __name__ == "__main__":
    try:
        main()
    except stop_control.StopAfterTask:
        print("[*] 已按「做完本项停」结束本轮：后面的任务不再执行。", flush=True)
        if _active_flow is not None:
            _close_run(_active_flow)
        print("[存档] 存档槽 %d 结束" % RECORD_INDEX, flush=True)
        _print_run_summary()
    except OSError as exc:
        if not _link_lost(exc):
            raise
        print("[!] 与服务器连接中断：%s" % _link_lost_reason(exc), flush=True)
        print("[!] 本轮到此停止。已做完的任务在服务器上已经生效，重新执行会按剩余免费次数继续；"
              "若刚在网页/客户端登录过同一账号，先退出那边再重跑", flush=True)
        _print_run_summary()
        raise SystemExit(3)
