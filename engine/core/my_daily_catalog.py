"""我的日常附加任务，复用趣味活动设置，不进入主日常任务页。"""
import math
DEFINITIONS=(
 ('RUN_FUN_BLACK_MARKET','黑市灵魂日常','black','黑市','仅买灵魂商品，并使用VIP剩余免费刷新；不花点券'),
 ('RUN_FUN_COLLECT_REWARD','领取采集奖励','reward','宠物采集','普通领取原页面选中位置；未完成或已领取时跳过'),
 ('RUN_FUN_COLLECT_START','派遣宠物采集','start','宠物采集','沿用位置、材料和时长；宠物优先页面已选，未查询时运行时自动选第一只空闲宠物；无空闲则跳过'),
 ('RUN_FUN_MONSTER_CARD','妖王帖免费抽取','card','妖王帖','自动抽完当天剩余免费次数'),
 ('RUN_FUN_CARD_CAVE','藏宝洞免费挑战','cave','藏宝洞','沿用模式、次数和间隔；指定码在运行时自动核验，未填或格式无效时改按推荐最高守备强度；仅免费次数'),
 ('RUN_FUN_CAVE_PUBLISH','领取藏宝洞已发布收益','publish','藏宝洞','查询本人已发布关卡并逐个领取仙魄；核对到账且点券、元宝、挑战次数不变；无已发布关卡跳过'),
 ('RUN_FUN_FAIRY_FEED','幻兽喂养','feed','幻兽喂养','沿用喂养角色、方式和次数；优先已选或缓存的幻兽，否则默认该角色身上的，喂不了再选等级最低的'),
)
BY_KEY={r[0]:r for r in DEFINITIONS}
PURE_TASKS=(
 ('RUN_RIVER_ROB','通天河 · 抢船','免费副本','任务 1','周末限时抢船'),
 ('RUN_HALO_SOLO','十绝阵 · 单账号协议领奖','单人协议结算','周常副本／领奖','按服务器当前关卡与剩余奖励次数，最多5局；只选1000或3000分档'),
 ('RUN_ELITE_FREE','精英副本 · 免费重复执法','免费副本','日常副本','已通关精英关支持起点到目标逐关执行；默认协议通关并翻首张免费牌，可选不翻牌或耗能速通；不购买'),
 ('RUN_ADVANCED_ELITE','绝煞副本','免费副本','日常副本','已通关麒麟崖，按共享免费宝箱额度执行'),
 ('RUN_NIGHTMARE_FREE','噩梦副本 · 免费共享宝箱','免费副本','日常副本','只打已通关噩梦关；免费领取共享宝箱，可选不翻牌或免费首翻，不扫荡不买次数'),
 ('RUN_CLOUD_LADDER','登云梯 · 免费投掷与档位领奖','限时活动','活动副本','只领已达档位；可选免费投掷，仅用每日免费与格内赠送次数，逐次核对钱包、消耗和进度，不购买'),
 ('RUN_ANCIENT_FORMULA','炼制丹方 · 免费炼制与任务领奖','限时活动','活动副本','只领已完成任务；可按官方配比用现有材料炼制一次，不升炉、不购买、不自动出售，异常不重发'),
 ('RUN_PET_TOWER','灵宠试炼 · 每日六关与免费重置','免费副本','灵宠试炼','只清当前周天今日剩余六关；可选在服务器明确未用尽免费重置时重置一次再清一轮，不升层、不购买'),
 ('RUN_ELITE_STONE','精英翻牌 · 每日免费首翻与奖励保留','免费副本','日常副本','只用每日免费首翻机会，最多4次；保留全部物品不自动出售，逐次核对次数、钱包和实际入包，不拾取场景掉落、不购买'),
 ('RUN_ACT_GM','GM切磋 · 免费挑战与活动道具','限时活动','活动副本','普通或噩梦自选，共享每日免费次数最多2场；只拾取三种活动道具并保留，逐场核对次数与入包，不购买'),
 ('RUN_ACT_XTANG','邪·唐僧 · 镜像首领免费挑战','限时活动','活动副本','普通或噩梦自选，共享每日免费1次；只拾取当期邪僧宝箱与幻之精华并保留，逐场核对双栏入包，不购买'),
 ('RUN_ACT_XLONG','邪·龙女 · 镜像首领免费挑战','限时活动','活动副本','普通或噩梦自选，共享每日免费1次；只拾取当期邪龙宝箱与万能强化石并保留，逐场核对双栏入包，不购买'),
 ('RUN_ACT_XBAILONG','邪·白龙 · 镜像首领免费挑战','限时活动','活动副本','普通或噩梦自选，共享每日免费1次；只拾取当期邪白龙宝箱、速通水晶并保留，逐场核对双栏入包，不购买'),
 ('RUN_ACT_XBAJIE','邪·八戒 · 镜像首领免费挑战','限时活动','活动副本','普通或噩梦自选，共享每日免费1次；只拾取当期邪猪宝箱、流心草并保留，逐场核对双栏入包，不购买'),
 ('RUN_DEMON_TOWER2','镇妖塔 · 免费挑战与灵符符魂领取','免费副本','周常副本','最高纪录层段每轮五场；末场完成时可以无耗同层重新选组，保留中途进度；分场核对灵符、符魂入包，不购买'),
 ('RUN_MANHUANG','蛮荒 · 单人版免费宝箱与材料领取','免费副本','周常副本','只走单人版最高已通关；逐轮领取共享宝箱并按配置核对全部材料入包，不邀请队友、不购买次数'),
 ('RUN_SKY','天树王 · 每日免费手打与物品入包','免费副本','周常副本','三档共享每日免费2次，可选档位与最多两场；只逐件拾取白名单物品并核对入包和计数，跳过资源，不出售不购买'),
 ('RUN_FREE_MAZE','造梦迷宫 · 高通过率自由挑战与任务领奖','免费副本','周常副本','公开榜严格样本至少100且通过率高于95%的其他玩家迷宫；每日任务最多三次协议通关，逐局回读进度，满目标仅领一次奖'),
 ('RUN_ARENA_REWARD','竞技场 · 仅领上届奖励','上届领奖','周常副本／领奖','只领上届奖励；不报名、不挑战、不购买，核对领奖标记、钱包和回包奖励'),
 ('RUN_PET_ARENA_REWARD','斗宠大会 · 仅领上届奖励','上届领奖','周常副本／领奖','只领上届奖励；不报名、不布阵、不挑战、不购买，核对领奖标记、钱包和回包奖励'),
 ('RUN_WISH_POOL_REWARD','许愿池','上期领奖','趣味活动','读取上期结果并领奖；可选使用已有灵魂按官方价格许愿，不购买点券、不重发'),
 ('RUN_ARENA_SIGNUP','竞技场 · 每周报名确认','每周报名','周常副本／领奖','仅确认本周报名；报名时段内且未确认已报名才发一次，无消耗且回读标志成功，不对战不购买'),
 ('RUN_PET_ARENA_SIGNUP','斗宠大会 · 每周报名确认','每周报名','周常副本／领奖','仅确认本周斗宠报名；阵容已设置且报名时段内未确认已报名才发一次，不布阵不对战不购买'),
 ('RUN_GROWTH_ACCEPTALL','成长挑战 · 免费PvE任务接取','任务册','成长挑战','只接官方35项免费PvE任务，排除每日祝福与12项祖巫世界首领；逐项核对，不战斗、不领奖、不购买'),
 ('RUN_NOVICE_GIFT','新手有礼 · 已达标任务与礼包领取','任务册','新手成长','只领服务器明确可领的新手任务与当天礼包，核对状态和实际物品入包；不接取、不补做、不购买'),
 ('RUN_GROWTH_DUNGEON','成长挑战 · 主线免费通关与领奖','任务册','成长挑战','只推进官方16项主线免费战斗至各自目标并领取一次官方成长经验与物品；沿用进度，异常即停，不购买'),
 ('RUN_GROWTH_MANHUANG','成长挑战 · 蛮荒单人免费5次与领奖','任务册','成长挑战','只推进官方4项成长蛮荒任务对应的单人副本，各至多累计5次并领一次官方成长经验与材料箱；不领共享宝箱不邀队友'),
 ('RUN_ARENA','竞技场 · 每日免费对战与结算','免费对战','竞技对战','仅本周已报名且有今日免费次数；从现成推荐选对手，逐场核对结算、次数与竞技币，不花点券续战不重试'),
 ('RUN_PET_ARENA','斗宠大会 · 每日免费对战与结算','免费对战','竞技对战','仅本周已报名、已有斗宠阵容且有今日免费次数；从现成推荐选对手，逐场核对结算、次数与竞技币，不花点券续战不重试'),
 ('RUN_ACCEPT_DAILY_TASKS','精英每日任务 · 可选接取','任务册','日常精英','只从官方77项精英日常接取可选任务，受VIP每日次数约束；逐项核对钱包背包及其它任务不变，不战斗不领奖不购买'),
 ('RUN_GROWTH_DAN','成长挑战 · 免费炼丹与领奖','任务册','成长挑战','只推进官方九项炼丹成长任务；仅用已有丹引和可置换高阶材料，逐次核对实际材料、产物、经验与奖励，不购买不升炉不出售'),
 ('RUN_GROWTH_HALO','成长挑战 · 十绝阵免费补打与领奖','任务册','成长挑战','只推进已接取官方六项十绝阵成长任务；仅用现有奖励次数，逐场核对次数、累计进度、结算币与官方奖励入包；不接取不补购不重试'),
 ('RUN_XIANJING_CLAIM','仙晶任务','每日领奖','每日领取','按角色活动领取服务器标记已完成的普通任务、等级/主线星数/战力奖励，逐项核对物品与装备入包；不购买、不补做、不领未确认解锁至尊奖励'),
 ('RUN_WHITE_DRAGON','八部天龙 · 已达标单物品任务领奖','任务册','新手与登录','仅领当期开放且奖励可独立核对的八项单物品已达标任务，逐项核对实际入包；不补做不购买不重试'),
 ('RUN_CELEBRATION','限时盛典 · 已完成任务与免费普通档领奖','活动领奖','限时活动','只领服务器标记已完成的盛典任务积分和已解锁免费普通档，逐项核对积分、记录与实际入包；不补做在线或战斗、不碰高级档、不购买、异常即停'),
 ('RUN_ACT_CHRISTMAS','圣诞魔人 · 活动首领免费挑战','限时活动','活动副本','普通或噩梦自选，每次运行最多1场且只打剩余免费次数；按最新配置核对活动/关卡/掉落，只拾取活动掉落并保留，不购买'),
 ('RUN_REBIRTH_TRIAL','轮回试炼 · 免费逐层挑战与阶段领奖','限时活动','活动副本','当期开放时按战力免费逐层挑战至多13层并领已达标阶段奖励；期次与次数逐次核对，不伪造战报不购买，异常即停不重发'),
 ('RUN_TIME_ENERGY','时光之舟 · 免费寻回与能量补次数','日常副本','日常副本','只做免费普通寻回，或明确选择后用现有能量补回今日已消耗次数；不双倍不购买，逐次核对扣费、周次数、今日已用次数与实际恢复，异常即停不重试'),
 ('RUN_LANDING_NEW','新成长登录有礼 · 每日免费一档领奖','登录有礼','新手与登录','只按新版活动1840存档进度领当前下一档，逐项核对物品净增、容量和分类；不跳档不补签不购买，第二档含羽毛暂不领取，异常即停不重试'),
 ('RUN_FAIRY_FEED','幻兽灵魂喂养 · 当前出战宠升级','幻兽养成','日常副本','仅给当前已出战幻兽按官方等级价消耗已有灵魂，受每日/VIP免费额度和可选次数约束，逐次核对净经验、扣魂、计数及钱包；不喂妖元不买点券，异常即停'),
 ('RUN_PET_COLLECT','灵宠采集 · 到期材料免费领取','日常副本','日常副本','免费领取三档已到期材料，可选全部或单档及原配置续采一次，逐档核对入包、容量、灵符、钱包及采集状态；不召回、不花点券，异常即停'),
)
def catalog(base):return list(base)+[(label,key,False,False,note) for key,label,kind,page,note in DEFINITIONS]+[(label,key,False,False,note) for key,label,kind,page,note in PURE_TASKS]

# Presentation vocabulary; internal DEFINITIONS still identify saved jobs,
# and immutable task keys still select execution functions.
_LOG_NAMES = {
    'RUN_ACCEPT_DAILY_TASKS': '精英每日任务',
    'RUN_ACT_GM': 'GM切磋',
    'RUN_ACT_XBAILONG': '邪·白龙',
    'RUN_ACT_XBAJIE': '邪·八戒',
    'RUN_ACT_XLONG': '邪·龙女',
    'RUN_ACT_XTANG': '邪·唐僧',
    'RUN_ADVANCED_ELITE': '绝煞副本',
    'RUN_ANCIENT_FORMULA': '炼制丹方',
    'RUN_APPRENTICE_LEARN': '学艺',
    'RUN_APPRENTICE_TEACH': '授课',
    'RUN_ARENA': '竞技场',
    'RUN_ARENA_REWARD': '竞技场领奖',
    'RUN_ARENA_SIGNUP': '竞技场报名',
    'RUN_BEAST_INVASION': '凶兽入侵',
    'RUN_CELEBRATION': '限时盛典',
    'RUN_CELEBRATION_ONLINE': '限时盛典在线领奖',
    'RUN_CLIMB_HIGH': '限时登高活动',
    'RUN_JIN_QIU': '限时送福活动',
    'RUN_DRAGON_TREASURE_TASKS': '限时寻宝任务',
    'RUN_ACT_CHRISTMAS': '圣诞魔人',
    'RUN_CLOUD_LADDER': '登云梯',
    'RUN_DEMON_TOWER2': '镇妖塔',
    'RUN_DEVOTE': '联盟贡献',
    'RUN_DOG_CARD': '限时集卡',
    'RUN_ELITE_FREE': '精英副本',
    'RUN_FAIRY_FEED': '幻兽灵魂喂养',
    'RUN_FAIRY_REWARD': '幻兽派遣',
    'RUN_FASHION_ONLINE': '时装在线领奖',
    'RUN_FLUSHOU': '福禄寿',
    'RUN_FOREST': '神兽森林',
    'RUN_FREE_MAZE': '造梦迷宫',
    'RUN_FUN_BLACK_MARKET': '黑市',
    'RUN_FUN_CARD_CAVE': '藏宝洞',
    'RUN_FUN_MONSTER_CARD': '妖王帖免费抽取',
    'RUN_GROWTH_ACCEPTALL': '接取免费任务',
    'RUN_GROWTH_DAN': '免费炼丹与领奖',
    'RUN_GROWTH_DUNGEON': '主线通关与领奖',
    'RUN_GROWTH_HALO': '十绝阵补打与领奖',
    'RUN_GROWTH_MANHUANG': '蛮荒单人与领奖',
    'RUN_GROWTH_POINT': '积分档位领奖',
    'RUN_HALO_SOLO': '十绝阵',
    'RUN_LIVENESS': '每日活跃',
    'RUN_XIANJING_CLAIM': '仙晶任务',
    'RUN_MAGIC_CRYSTAL': '限时水晶球',
    'RUN_MANHUANG': '上古蛮荒',
    'RUN_MONTHCARD_REWARD': '月卡领奖',
    'RUN_NIGHTMARE_FREE': '噩梦副本',
    'RUN_NIGHTMARE_SKY': '噩梦天树王',
    'RUN_NINE_TOWER': '九宫玄塔',
    'RUN_PET_ARENA': '斗宠大会',
    'RUN_PET_ARENA_REWARD': '斗宠大会领奖',
    'RUN_PET_ARENA_SIGNUP': '斗宠大会报名',
    'RUN_PET_COLLECT': '灵宠采集',
    'RUN_PET_PVE_DAILY': '万兽秘境',
    'RUN_PET_PVE_FIRST': '万兽秘境首通',
    'RUN_PET_TOWER': '灵宠试炼',
    'RUN_RELIC_TREASURE': '遗迹寻宝',
    'RUN_RIVER_ROB': '通天河（周末限时）',
    'RUN_SHANFA_LIKE': '善法堂点赞',
    'RUN_SKY': '天树王',
    'RUN_STAR_MAZE': '星斗幻境',
    'RUN_STOVE': '聚灵池',
    'RUN_TEN': '十殿阎罗/五毒炼狱',
    'RUN_THANKSGIVING_LOGIN': '节日登录有礼',
    'RUN_TIME_ENERGY': '时光之舟',
    'RUN_TURKEY_BOUNTY': '限时悬赏',
    'RUN_VIP_GIFT': 'VIP礼包',
    'RUN_WANXIANG': '万象古树',
    'RUN_WEEKEND_BUFF': '周末加成礼包',
    'RUN_WEEKEND_ONLINE': '周末在线领奖',
    'RUN_WISH_POOL_REWARD': '许愿池',
}
_ROTATING_NAMES = frozenset({
    'RUN_THANKSGIVING_LOGIN','RUN_ANCIENT_FORMULA','RUN_BEAST_INVASION',
    'RUN_TURKEY_BOUNTY','RUN_DOG_CARD','RUN_MAGIC_CRYSTAL',
    'RUN_CELEBRATION','RUN_CELEBRATION_ONLINE','RUN_CLIMB_HIGH',
    'RUN_JIN_QIU','RUN_DRAGON_TREASURE_TASKS','RUN_CLOUD_LADDER',
    'RUN_RELIC_TREASURE','RUN_ACT_CHRISTMAS',
})

def log_task_name(key, fallback='', windows=None):
    """Resolve the currently linked official activity; unknown windows use
    the stable task vocabulary rather than a historical seasonal name."""
    if key in _ROTATING_NAMES and windows is not None:
        row = windows.get(key) or {}
        status = row.get('state', row.get('status'))
        official = row.get('name')
        if status in ('open', 'weekday_closed') and isinstance(official, str) and official.strip():
            official = ' '.join(official.split())[:80]
            return official + (' · 在线领奖' if key == 'RUN_CELEBRATION_ONLINE' else '')
    return _LOG_NAMES.get(key) or str(fallback or key).split(' · ', 1)[0]

def pages(base):
    moved=tuple(k for k in ('RUN_WISH_POOL_REWARD','RUN_WISH_POOL_RANDOM') if k not in BY_KEY)
    out={**base,'趣味活动':tuple(BY_KEY)+moved}
    if moved and '活动副本' in out:out['活动副本']=tuple(k for k in out['活动副本'] if k not in moved)
    return out
def build_plan(app,keys,account,slot):
    jobs=[];errors={}
    for key,label,kind,page,note in DEFINITIONS:
        if key not in keys:continue
        try:jobs.extend(app.fun_batch_page.build([label],account,slot,auto=True)['jobs'])
        except (ValueError,KeyError,TypeError) as exc:errors[key]=str(exc)
    if not jobs and not errors:return None
    return {'uid':str(account['uid']),'slot':slot,'jobs':jobs,'errors':errors}


def prepare_plan(keys,plan,uid,slot):
    jobs=[];errors={}
    for key,label,kind,page,note in DEFINITIONS:
        if key not in keys:continue
        try:
            if not isinstance(plan,dict):raise ValueError('原页面未生成当前存档的设置')
            if key in plan.get('errors',{}):raise ValueError(plan['errors'][key])
            matching=[j for j in plan.get('jobs',[]) if j.get('kind')==kind and j.get('label')==label]
            if len(matching)!=1:raise ValueError('本项设置缺失或重复')
            single={'uid':plan.get('uid'),'slot':plan.get('slot'),'jobs':matching}
            jobs.extend(validate_plan([key],single,uid,slot))
        except (ValueError,TypeError,KeyError) as exc:errors[key]=str(exc)
    return jobs,errors

def validate_plan(keys,plan,uid,slot):
    selected=[row for row in DEFINITIONS if row[0] in keys]
    if not selected:
        if plan and plan.get('jobs'):raise ValueError('存在未选择的趣味活动计划')
        return []
    if not isinstance(plan,dict) or str(plan.get('uid'))!=str(uid) or plan.get('slot')!=slot:raise ValueError('趣味活动计划的账号或存档不符')
    jobs=plan.get('jobs')
    if not isinstance(jobs,list) or len(jobs)!=len(selected):raise ValueError('趣味活动计划数量不符')
    fields={'black':set(),'reward':{'pos'},'start':{'pos','collect_id','entity','gear'},'card':{'count'},'cave':{'matches','wait','mode','code','fingerprint'},'publish':set()}
    for job,(_,label,kind,_,_) in zip(jobs,selected):
        if job.get('kind')!=kind or job.get('label')!=label or not isinstance(job.get('args'),dict):raise ValueError('包含未选择或不支持的趣味活动')
        a=job['args']
        if kind=='feed':
            if set(a)-{'times','use_item','role','entity_id','ordinal','auto'} or not {'times','use_item'}<=set(a):raise ValueError('幻兽喂养参数无效')
            if 'auto' in a:
                if a['auto'] is not True or 'entity_id' in a or 'ordinal' in a:raise ValueError('幻兽喂养参数无效')
            elif ('entity_id' in a)==('ordinal' in a):raise ValueError('幻兽喂养须指定幻兽或序号')
        elif kind=='card':
            if set(a)=={'auto'}:
                if a['auto'] is not True:raise ValueError('免费妖王帖参数无效')
            elif set(a)=={'count'}:
                if type(a['count'])!=int or a['count']<0:raise ValueError('免费妖王帖次数无效')
            else:raise ValueError('包含未选择或不支持的趣味活动')
        elif kind!='start' and set(a)!=fields[kind]:raise ValueError('包含未选择或不支持的趣味活动')
        if kind in ('reward','start') and (type(a['pos'])!=int or not 0<=a['pos']<=2):raise ValueError('采集位置无效')
        if kind=='start':
            if not {'pos','collect_id','gear'}<=set(a) or set(a)-{'pos','collect_id','gear','entity','auto'}:raise ValueError('采集派遣参数无效')
            if 'auto' in a:
                if a['auto'] is not True or 'entity' in a:raise ValueError('采集派遣参数无效')
            elif not isinstance(a.get('entity'),str) or not a.get('entity'):raise ValueError('采集派遣参数无效')
            if type(a['collect_id'])!=int or a['collect_id']<=0 or type(a['gear'])!=int or not 0<=a['gear']<=2:raise ValueError('采集派遣参数无效')
        if kind=='cave':
            if type(a['matches'])!=int or not 1<=a['matches']<=5 or not math.isfinite(float(a['wait'])) or not 0<=float(a['wait'])<=3600 or a['mode'] not in ('recommend','specified'):raise ValueError('藏宝洞参数无效')
            if a['mode']=='specified' and (not isinstance(a['code'],str) or not a['code'] or not isinstance(a['fingerprint'],str)):raise ValueError('指定藏宝洞挑战码无效')
        if kind=='feed':
            if type(a['use_item'])!=bool or (a['times'] is not None and (type(a['times'])!=int or a['times']<=0)) or ('role' in a and a['role'] not in (0,1)):raise ValueError('幻兽喂养参数无效')
            if 'entity_id' in a and (not isinstance(a['entity_id'],str) or not a['entity_id']):raise ValueError('幻兽喂养参数无效')
            if 'ordinal' in a and (type(a['ordinal'])!=int or a['ordinal']<1):raise ValueError('幻兽喂养参数无效')
    return jobs
