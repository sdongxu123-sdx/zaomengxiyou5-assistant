"""我的日常：限定任务范围，拦截点券入口和不明结果后的继续提交。"""
import re

MAZE_BREAD_IDS = ("5001", "5002", "5003")  # 星斗幻境：星币购买的体力馒头
FLAG_ALIASES = {"RUN_HALO_SOLO": "RUN_HALO"}


def is_readonly_route(route):
    """get前缀不保证只读：领取buff、礼包、掉落和移除邮件都会改状态。"""
    name = route.rsplit('.', 1)[-1].lower()
    return (name.startswith(('get', 'query', 'entry', 'auth'))
            and not any(word in name for word in
                        ('reward', 'claim', 'commit', 'buffer', 'gift', 'remove',
                         'receive', 'lottery', 'drop', 'award')))

def configure(module,keys,catalog):
    allowed={row[1] for row in catalog if not row[3] and row[1].startswith('RUN_')}
    selected=set(keys)
    if not selected or not selected<=allowed:raise ValueError('包含不存在或付费的任务')
    if 'RUN_ELITE' in selected:selected.add('RUN_ACCEPT_DAILY_TASKS')
    flags={FLAG_ALIASES.get(key,key) for key in selected}
    for key,value in list(vars(module).items()):
        if key.startswith('RUN_') and isinstance(value,bool):setattr(module,key,key in flags)
    for key in ('ARENA_PAID_EXTRA','PET_ARENA_PAID_EXTRA','NIGHTMARE_CARD_PAID'):
        setattr(module,key,False)
    module.RUN_ACTIVITY=any(k.startswith('RUN_ACT_') for k in selected)
    module.ARENA_PAID_EXTRA_TIMES=0;module.PET_ARENA_PAID_EXTRA_TIMES=0
    module.PAID_CONFIRM_BITS='000'
    if getattr(module,'NIGHTMARE_CARD_STRATEGY','free') not in ('free','static','dynamic'):
        module.NIGHTMARE_CARD_STRATEGY='free'
    # 独立免费精英入口不设置旧 RUN_ELITE，避免切入接日常/拾取/出售分支。
    module.ELITE_FREE_ADAPTER='RUN_ELITE_FREE' in selected
    module.ADVANCED_ELITE_ADAPTER='RUN_ADVANCED_ELITE' in selected
    module.ADVANCED_ELITE_MID=30810
    module.ADVANCED_ELITE_MODE='card'
    module.ADVANCED_ELITE_TIMES=1
    # 独立噩梦入口不设置旧 RUN_DEMON_TOWER，固定只走免费共享宝箱适配器。
    module.NIGHTMARE_FREE_ADAPTER='RUN_NIGHTMARE_FREE' in selected
    # 登云梯只由严格适配器接管；旧 RUN_CLOUD_LADDER 路由不再获得执行机会。
    module.CLOUD_LADDER_ADAPTER='RUN_CLOUD_LADDER' in selected
    # 上古丹方同样只走独立适配器；旧全炼、升炉、售丹分支不获得执行机会。
    module.FORMULA_ADAPTER='RUN_ANCIENT_FORMULA' in selected
    # 凶兽入侵复用旧键，但只允许产品严格适配器；旧 turkey_activity 分支不执行。
    module.BEAST_INVASION_ADAPTER='RUN_BEAST_INVASION' in selected
    # 灵宠试炼只走严格适配器；旧 _pet_clear_layer 的本地记账分支不执行。
    module.PET_TOWER_ADAPTER='RUN_PET_TOWER' in selected
    # 精英免费翻牌只走严格适配器；旧工具自动出售、吞错继续的分支不执行。
    module.ELITE_STONE_ADAPTER='RUN_ELITE_STONE' in selected
    # GM切磋只走独立免费适配器；旧通用活动循环不得再按本地记账对同一键发开局。
    module.GM_ADAPTER='RUN_ACT_GM' in selected
    module.RUN_ACT_GM=False
    # 镜像首领只走共享严格适配器；旧活动循环不得对同一项开局。
    module.XTANG_ADAPTER='RUN_ACT_XTANG' in selected
    module.XLONG_ADAPTER='RUN_ACT_XLONG' in selected
    module.RUN_ACT_XTANG=False
    module.XBAJIE_ADAPTER='RUN_ACT_XBAJIE' in selected
    module.RUN_ACT_XBAJIE=False
    module.XBAILONG_ADAPTER='RUN_ACT_XBAILONG' in selected
    module.RUN_ACT_XBAILONG=False
    module.XWUKONG_ADAPTER='RUN_ACT_XWUKONG' in selected
    module.XYAOYAO_ADAPTER='RUN_ACT_XYAOYAO' in selected
    module.XYANGJIAN_ADAPTER='RUN_ACT_XYANGJIAN' in selected
    module.XSHASENG_ADAPTER='RUN_ACT_XSHASENG' in selected
    module.DRAGON_ADAPTER='RUN_ACT_DRAGON' in selected
    module.FIGHT_GM_ADAPTER='RUN_ACT_FIGHT_GM' in selected
    module.CHRISTMAS_ADAPTER='RUN_ACT_CHRISTMAS' in selected
    for _legacy_key in ('RUN_ACT_XWUKONG','RUN_ACT_XYAOYAO','RUN_ACT_XYANGJIAN',
                        'RUN_ACT_XSHASENG','RUN_ACT_DRAGON','RUN_ACT_FIGHT_GM','RUN_ACT_CHRISTMAS',
                        'RUN_ACT_XINGTIAN','RUN_ACT_MONKIAN'):
        setattr(module,_legacy_key,False)
    module.REBIRTH_TRIAL_ADAPTER='RUN_REBIRTH_TRIAL' in selected
    module.RUN_REBIRTH_TRIAL=False
    module.RUN_ACT_XLONG=False
    # 周常免费 PvE 批只走独立严格适配器；旧蛮荒组队/吞错与旧塔切层/购买分支不执行。
    module.DEMON_TOWER_ADAPTER='RUN_DEMON_TOWER2' in selected
    module.MANHUANG_ADAPTER='RUN_MANHUANG' in selected
    module.RUN_DEMON_TOWER2=False
    module.RUN_MANHUANG=False
    # v0.47 天树王与造梦迷宫只由独立严格适配器接管。
    module.SKY_ADAPTER='RUN_SKY' in selected
    module.MAZE_ADAPTER='RUN_FREE_MAZE' in selected
    module.RUN_SKY=False
    module.RUN_FREE_MAZE=False
    # v0.48 两个报名入口只发一次免费报名并回读；旧自动对战/本地推断分支关闭。
    module.ARENA_SIGNUP_ADAPTER='RUN_ARENA_SIGNUP' in selected
    module.PET_ARENA_SIGNUP_ADAPTER='RUN_PET_ARENA_SIGNUP' in selected
    module.RUN_ARENA_SIGNUP=False
    module.RUN_PET_ARENA_SIGNUP=False
    # v0.49 任务册：只接免费PvE成长任务、只领已完成新手奖励；旧宽松分支隔离。
    module.TASKBOOK_GROWTH_ADAPTER='RUN_GROWTH_ACCEPTALL' in selected
    module.TASKBOOK_NOVICE_ADAPTER='RUN_NOVICE_GIFT' in selected
    module.RUN_GROWTH_ACCEPTALL=False
    module.RUN_NOVICE_GIFT=False
    # v0.50 成长主线与单人蛮荒：只走严格战斗适配器，旧吞错/通用主线和蛮荒成长分支隔离。
    module.GROWTH_MAIN_COMBAT_ADAPTER='RUN_GROWTH_DUNGEON' in selected
    module.GROWTH_MANHUANG_COMBAT_ADAPTER='RUN_GROWTH_MANHUANG' in selected
    module.RUN_GROWTH_DUNGEON=False
    module.RUN_GROWTH_MANHUANG=False
    # v0.51 免费实际对战：旧分支的无报名继续/限流重试/点券续战一律隔离。
    module.ARENA_BATTLE_ADAPTER='RUN_ARENA' in selected
    module.PET_ARENA_BATTLE_ADAPTER='RUN_PET_ARENA' in selected
    module.RUN_ARENA=False
    module.RUN_PET_ARENA=False
    # v0.52 精英每日任务只走独立接取适配器；不因旧 RUN_ELITE 扩权或沿用本地额度。
    module.DAILY_ACCEPT_ADAPTER='RUN_ACCEPT_DAILY_TASKS' in selected
    module.RUN_ACCEPT_DAILY_TASKS=False
    # v0.53 成长炼丹只走独立严格适配器；旧宽松任务/置换/领奖分支隔离。
    module.GROWTH_DAN_ADAPTER='RUN_GROWTH_DAN' in selected
    module.RUN_GROWTH_DAN=False
    # v0.54 成长十绝阵只走独立严格适配器；旧宽松任务/战斗/领奖分支不执行。
    module.GROWTH_HALO_ADAPTER='RUN_GROWTH_HALO' in selected
    module.RUN_GROWTH_HALO=False
    # v0.55 八部天龙只走独立领奖适配器；旧白龙日常、密码流程及购买分支隔离。
    module.WHITE_DRAGON_CLAIM_ADAPTER='RUN_WHITE_DRAGON' in selected
    module.RUN_WHITE_DRAGON=False
    # v0.56 秋枫盛典只领已完成积分与免费普通档；旧补做、在线等待、密码和高级档分支隔离。
    module.CELEBRATION_CLAIM_ADAPTER='RUN_CELEBRATION' in selected
    module.RUN_CELEBRATION=False
    module.RUN_CELEBRATION_ONLINE=False
    # v0.57 时光之舟是全新独立入口；新旧链路均不放开付费双倍或购买能量。
    module.TIME_ENERGY_ADAPTER='RUN_TIME_ENERGY' in selected
    module.TIME_ENERGY_ACTION='gift'
    module.TIME_ENERGY_TARGET='auto'
    module.TIME_ENERGY_COUNT='all'
    # v0.58 新成长登录有礼只走独立严格日档适配器；旧宽松和备份分支均不执行。
    module.LANDING_REWARD_ADAPTER='RUN_LANDING_NEW' in selected
    module.RUN_LANDING_NEW=False
    module.RUN_LANDING_LEGACY=False
    # v0.59 幻兽派遣只走独立严格适配器；旧宽松领奖、点券刷新与重派分支隔离。
    module.FAIRY_DISPATCH_ADAPTER='RUN_FAIRY_REWARD' in selected
    module.FAIRY_DISPATCH_CLAIM_FIRST=True
    module.FAIRY_DISPATCH_PREFERENCES=None
    module.RUN_FAIRY_REWARD=False
    # v0.60 幻兽灵魂喂养是独立新键；只喂当前出战幻兽，旧辅助自由入口不开放。
    module.FAIRY_FEED_ADAPTER='RUN_FAIRY_FEED' in selected
    module.FAIRY_FEED_SCOPE='both'
    module.FAIRY_FEED_COUNT='all'
    # v0.61 灵宠采集是独立新键；只领到期材料，不双倍、不召回、不重派。
    module.PET_COLLECT_ADAPTER='RUN_PET_COLLECT' in selected
    module.PET_COLLECT_POSITION='all'
    module.PET_COLLECT_MODE='claim'
    # Reset every time, then restore only the validated, per-run selections.
    # Never inherit a stale selection from a different task or GUI session.
    settings = getattr(getattr(module, '_gc', None), '_settings', None)
    module.PET_PVE_TARGET=0
    if type(settings) is dict:
        if 'RUN_PET_PVE_DAILY' in selected:
            mode=settings.get('PET_PVE_MODE','manual');target=settings.get('PET_PVE_TARGET',0)
            if mode not in ('manual','sweep','first','first_then_manual','first_then_sweep') or type(target) is not int or target not in (0,*range(2200101,2200107)):
                raise ValueError('万兽秘境关卡或执行方式无效')
            module.PET_PVE_MODE, module.PET_PVE_TARGET=mode,target
        if module.ADVANCED_ELITE_ADAPTER:
            mid,mode,times=(settings.get(k) for k in ("ADVANCED_ELITE_MID","ADVANCED_ELITE_MODE","ADVANCED_ELITE_TIMES"))
            from version_adaptation import stage_ids
            if type(mid) is not int or mid not in stage_ids("advanced") or mode not in ("card","stone","manual","sweep") or type(times) is not int or not 1<=times<=6:
                raise ValueError("绝煞副本设置无效")
            module.ADVANCED_ELITE_MID, module.ADVANCED_ELITE_MODE, module.ADVANCED_ELITE_TIMES=mid,mode,times
        if module.PET_COLLECT_ADAPTER:
            position = settings.get('PET_COLLECT_POSITION')
            if position not in ('all','1','2','3'):
                raise ValueError('请重新选择灵宠采集档位')
            module.PET_COLLECT_POSITION = position
            mode = settings.get('PET_COLLECT_MODE','claim')
            if mode not in ('claim','renew'):
                raise ValueError('请重新选择灵宠采集执行方式')
            module.PET_COLLECT_MODE = mode
        if module.FAIRY_FEED_ADAPTER:
            scope = settings.get('FAIRY_FEED_SCOPE')
            count = settings.get('FAIRY_FEED_COUNT')
            if scope not in ('main','secondary','both') or count not in ('1','2','3','5','all'):
                raise ValueError('幻兽喂养范围或次数无效')
            module.FAIRY_FEED_SCOPE, module.FAIRY_FEED_COUNT = scope, count
        if module.FAIRY_DISPATCH_ADAPTER:
            first = settings.get('FAIRY_DISPATCH_CLAIM_FIRST')
            if type(first) is not bool:
                raise ValueError('幻兽派遣领取设置缺失')
            module.FAIRY_DISPATCH_CLAIM_FIRST = first
            from lanyue_fairy_preference_policy import normalize
            module.FAIRY_DISPATCH_PREFERENCES = normalize(settings.get("FAIRY_DISPATCH_PREFERENCES"))
        if module.TIME_ENERGY_ADAPTER and settings.get('TIME_ENERGY_ACTION') != 'gift':
            raise ValueError('日常只支持免费寻回；兑换请前往时光之舟单独核对')
    # 三项纯领奖只走独立严格适配器；旧模块的自动报名/对局/许愿分支不执行。
    module.REWARD_CLAIM_ADAPTER=any(k in selected for k in
                                    ('RUN_ARENA_REWARD','RUN_PET_ARENA_REWARD','RUN_WISH_POOL_REWARD'))
    return selected

class FreeDailyFlow:
    def __init__(self,flow,shops):self.flow=flow;self.shops=shops;self.halted=False;self._mystery_stall=None;self._maze_bread=set()
    def __getattr__(self,name):return getattr(self.flow,name)
    def deny(self,message):
        self.halted=True;raise RuntimeError('[我的日常] '+message+'；已停止后续请求')
    def deny_preflight(self,message):
        # This request has not reached the transport. Standalone workflows
        # retain their original fail-closed behavior.
        self.deny(message)
    def deny_global(self,message):
        self.deny(message)
    def before_transport(self,readonly):
        pass
    def request(self,route,params=None,*args,**kwargs):
        if self.halted:raise RuntimeError('[我的日常] 上一请求未确认或触发付费拦截，禁止继续请求')
        data=params or {};name=route.rsplit('.',1)[-1].lower()
        if any(x in name for x in ('withticket','withgem','fastbuy','pay','ticket')):
            self.deny_preflight('已拦截点券/付费路由：'+route)
        for key in ('costGem','costTicket','useTicket','ticket','costYuanbao','useYuanbao','yuanbao','pay','double','must'):
            try:positive=float(data.get(key,0) or 0)>0
            except (TypeError,ValueError):positive=True
            if positive:self.deny_preflight('已拦截付费参数：'+key)
        if 'buy' in name or 'purchase' in name:
            verified_maze_bread=False
            if route=='scene.mazeHandler.buy':
                # 星斗幻境的普通商店只买本轮 getShopData 已确认的体力馒头。
                # 只允许单次指定 index；回包若出现点券/宝石消耗由下方统一拦截。
                index=data.get('index')
                if set(data)!={'index'} or type(index) is not int or index not in self._maze_bread:
                    self.deny_preflight('星斗幻境商店仅允许经列表确认的星币馒头')
                self._maze_bread.discard(index)
                shop={'_verified_maze_bread':True}
                verified_maze_bread=True
            elif route in ('scene.shopHandler.buyBlackMarket','scene.shopHandler.buyBlackMarket_activity'):
                from black_market import config
                _,active,table,_,_=config()
                expected='scene.shopHandler.buyBlackMarket'+('_activity' if active else '')
                shop=table.get(str(data.get('shopId')))
                if route!=expected or not shop or shop.get('consume_type')!='coin' or shop.get('consume_subType')!='spirit':self.deny_preflight('黑市仅允许当前配置的灵魂商品')
            elif route=='scene.shopHandler.buyMysteryShop':
                # 只能购买本连接最近一次查询确认的格位；每次购买后必须重新查询。
                stall=self._mystery_stall;self._mystery_stall=None
                if set(data)!={'stallNum'} or not isinstance(data.get('stallNum'),int) or isinstance(data['stallNum'],bool):
                    self.deny_preflight('神秘商店购买参数未确认')
                item=(stall or {}).get(str(data['stallNum']))
                if item is None:self.deny_preflight('神秘商店格位尚未查询确认')
                import json
                from game_version import latest_config_folder
                root=latest_config_folder()
                if root is None:self.deny_preflight('神秘商店配置未知')
                table=json.loads((root/'MysteryShop.json').read_text(encoding='utf-8-sig'))
                shop=table.get(str(item))
                if (not shop or shop.get('consume_type')!='coin' or shop.get('consume_subType')!='spirit'
                        or int(shop.get('stallNum',-1))!=data['stallNum'] or float(shop.get('consume_count',0))<=0):
                    self.deny_preflight('神秘商店仅允许已确认的灵魂商品')
            elif route=='scene.shopHandler.buy':shop=self.shops.get(str(data.get('shopId')))
            else:self.deny_preflight('此购买入口未经我的日常确认：'+route)
            if not verified_maze_bread:
                if not shop:self.deny_preflight('商品价格配置未知')
                if shop.get('consume_type') not in ('coin','item') or not str(shop.get('consume_subType','')):
                    self.deny_preflight('商品货币类型未知')
                if str(shop.get('consume_subType','')).lower() in ('ticket','gem') or str(shop.get('consume_type','')).lower() in ('ticket','gem') or float(shop.get('extTicket') or 0)>0:
                    self.deny_preflight('商品需要点券')
        if route=='scene.shopHandler.getMysteryShop':self._mystery_stall=None
        if route=='scene.mazeHandler.getShopData':self._maze_bread=set()
        readonly=is_readonly_route(route)
        self.before_transport(readonly)
        try:reply=self.flow.request(route,params,*args,**kwargs)
        except Exception:
            if not readonly:self.halted=True
            raise
        if isinstance(reply,dict):
            if route=='scene.mazeHandler.getShopData' and reply.get('code')==200 and not reply.get('error'):
                rows=reply.get('shop')
                if isinstance(rows,list):
                    self._maze_bread={
                        i for i,item in enumerate(rows)
                        if isinstance(item,dict) and str(item.get('id')) in MAZE_BREAD_IDS
                    }
            if route=='scene.shopHandler.getMysteryShop' and reply.get('code')==200 and not reply.get('error'):
                stall=(reply.get('mysteryShop') or {}).get('stall')
                if isinstance(stall,dict):self._mystery_stall=dict(stall)
            raw_costs=reply.get('consume')
            costs=[] if raw_costs is None else raw_costs
            if not isinstance(costs,list) or any(not isinstance(cost,dict) for cost in costs):
                self.deny_global('回包消耗字段格式不明，请核查记录')
            for cost in costs:
                if str(cost.get('subType','')).lower() in ('ticket','gem','yuanbao'):
                    # An explicit numeric zero echo is not a charge. Missing,
                    # malformed or positive paid amounts still fail closed.
                    if type(cost.get('count')) is int and cost['count']==0:continue
                    self.deny_global('回包出现非预期'+('元宝' if str(cost.get('subType','')).lower()=='yuanbao' else '点券')+'消耗，请核查记录')
        return reply
