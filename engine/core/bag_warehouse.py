"""道具背包、个人仓库与超级仓库存取；按服务器状态核对，不自动重试。"""
import argparse,json,os
from pathlib import Path
from datetime import datetime,timezone,timedelta

ROOT=Path(__file__).resolve().parent
TABLES={'bag':'item','warehouse':'warehouseItem','super':'superWareHouseItem'}
ROUTES={('bag','warehouse'):'scene.recordHandler.bagToWarehouse',
        ('warehouse','bag'):'scene.recordHandler.warehouseToBag',
        ('bag','super'):'scene.recordHandler.bagToSuperWarehouse',
        ('super','bag'):'scene.recordHandler.superWarehouseToBag'}

def _config_table(name):
    """读取配置表；旧版安装包可能漏带该文件，回退到 feature_config 或任一包含同名表的配置目录。"""
    from game_version import feature_config_path
    path=feature_config_path(name)
    if path.is_file():return json.loads(path.read_text(encoding='utf-8-sig'))
    raise FileNotFoundError('缺少配置 %s，安装包不完整；请重新解压完整版本，或把该文件补到对应配置目录'%path)

def super_rules():return _config_table('SuperWarehouse.json')

def props():return _config_table('Prop.json')
def entries(info,location):return ((info.get('bag') or {}).get(TABLES[location]) or {})
def quantity(info,location,item_id):
    return sum(int(v.get('count') or 0) for k,v in entries(info,location).items() if str(v.get('id',k))==str(item_id))
def is_consume(item,config):
    value=item.get('isConsume',config.get('isConsume',0))
    return str(value).lower() in ('1','true')

def lock_state(item):
    """返回明确的锁定标记；缺失或无法识别时为 None，不把缺字段当成未锁定。"""
    if not isinstance(item,dict) or 'lock' not in item or item.get('lock') is None:
        return None
    value=item.get('lock')
    if value is True or value==1 or (isinstance(value,str) and value.strip().lower() in ('1','true')):
        return True
    if value is False or value==0 or (isinstance(value,str) and value.strip().lower() in ('0','false')):
        return False
    return None

def stock_lock_state(item, cfg, pid):
    """普通材料、消耗品不具有装备锁定功能；配置确认的 item 缺锁字段时可正常操作。"""
    if (isinstance(item, dict) and isinstance(cfg, dict)
            and cfg.get("type") == "item" and str(cfg.get("id")) == str(pid)
            and item.get("lock") is None):
        return False
    # Keep any explicit lock and all malformed or unclassified values fail-closed.
    return lock_state(item)


def rune_entries(info):
    # 与洗练共用属性及战力展示；优先排除镶嵌对象，不提供卸符或出售已镶嵌灵符。
    from wash_data import list_runes
    rows=[]
    for row in list_runes(info):
        if row['location']!='背包':continue
        row=dict(row)
        row['locked']=str(row.get('lock',0)).lower() in ('1','true')
        rows.append(row)
    return rows

def equipment_rows(bag):
    if not isinstance(bag.get("equip"),dict):
        return None
    try:
        table=_config_table("Equipment.json")
    except (OSError,ValueError):
        table={}
    rows=[]
    for obj in bag["equip"].values():
        if not isinstance(obj,dict) or not str(obj.get("id","")).isdigit():
            continue
        pid=str(obj["id"])
        name=(table.get(pid) or {}).get("name") or obj.get("name") or ("装备 "+pid)
        row = {"name":name,"locked":lock_state(obj)}
        if (table.get(pid) or {}).get("part") in {"weapon_1", "armor_1", "helmet_1", "ornament_1"}:
            row["kind"] = "仙装"
        rows.append(row)
    return rows


def item_terms(pid,cfg,discount):
    from decimal import Decimal
    base=cfg.get("price")
    price=None
    if type(base) in (int,float) and 0<base<=10**12 and type(discount) in (int,float) and 0<discount<=1:
        price=int(Decimal(str(base))*Decimal(str(discount)))
    gain=None
    if (pid in ("101012001","101012002","101012003","101012004") and str(cfg.get("id"))==pid
        and cfg.get("isUse")==1 and cfg.get("isConsume")==1 and cfg.get("userLevel")==1
        and cfg.get("attributeT1")=="coin" and cfg.get("attributeV1")=="spirit"
        and cfg.get("attributeT2")=="direct" and str(cfg.get("attributeT3"))=="0"
        and str(cfg.get("attributeV2","")).isdigit()):
        gain=int(cfg["attributeV2"])
    return price,gain


def pack_terms(pid,config):
    cfg=config.get(pid) or {}
    if cfg.get("roleConditions",0)!=0 or cfg.get("isBattle",0)!=0 or str(cfg.get("attributeV3","0"))!="0":
        return None
    expiry=str(cfg.get("usefulLife","-1"))
    if expiry!="-1":
        try:
            zone=timezone(timedelta(hours=8))
            if datetime.now(zone)>=datetime.strptime(expiry,"%Y/%m/%d-%H:%M:%S").replace(tzinfo=zone):
                return None
        except ValueError:
            return None
    import re
    for y,m,d in re.findall(r"(\d{4})年(\d{1,2})月(\d{1,2})日(?:之前使用|前使用|24时后自动删除)",str(cfg.get("describe",""))):
        if datetime.now(timezone(timedelta(hours=8))).date()>=datetime(int(y),int(m),int(d)).date():
            return None
    if (pid in ("101096001","101096002","101096003") and str(cfg.get("id"))==pid
            and cfg.get("type")=="item" and cfg.get("isUse")==cfg.get("isConsume")==cfg.get("userLevel")==1
            and cfg.get("attributeT1")=="rewardId" and cfg.get("attributeT2")=="weight" and str(cfg.get("attributeT3"))=="0"):
        try:
            rewards=_config_table("Reward.json")
            drops={}
            for rid in cfg["attributeV1"].split(";"):
                reward=rewards[rid]
                key=str(reward["subType"])
                row=config[key]
                qty=int(reward["count"])
                if reward["type"]!="item" or row["type"]!="item" or qty<1 or key==pid:return None
                entry=drops.setdefault(key,dict(name=row["name"],kind="消耗品" if row.get("isConsume")==1 else "材料",sizes=[]))
                entry["sizes"].append(qty)
            if any(sorted(x["sizes"]) not in ([1],[1,5],[12],[2]) for x in drops.values()):return None
            return dict(mode="weight",drops=drops)
        except (KeyError,ValueError,TypeError,OSError,AttributeError):
            return None
    currencies={"arenaMoney":"竞技币","petArenaMoney":"斗宠积分","fairyMoney":"仙魄","yuanbao":"元宝","haloMoney":"光玉","jingshu":"经书","sweepEnergy":"速通能量"}
    key=cfg.get("attributeV1")
    if (str(cfg.get("id"))==pid and cfg.get("type")=="item" and cfg.get("isConsume")==1
            and cfg.get("isUse")==1 and cfg.get("userLevel")==1 and cfg.get("attributeT1")=="coin"
            and cfg.get("attributeT2")=="direct" and str(cfg.get("attributeT3"))=="0"
            and key in currencies and str(cfg.get("attributeV2")).isdigit() and 0<int(cfg["attributeV2"])<=100000000):
        return dict(mode="direct",currency=key,drops={key:dict(name=currencies[key],qty=int(cfg["attributeV2"]),kind="资源")})
    if (str(cfg.get("id"))!=pid or cfg.get("type")!="item" or cfg.get("isConsume")!=1
            or cfg.get("isUse")!=1 or cfg.get("userLevel")!=1 or cfg.get("attributeT1")!="item"
            or cfg.get("attributeT2") not in ("direct","weight") or str(cfg.get("attributeT3"))!="0"
            or "测试" in str(cfg.get("name"))):
        return None
    ids=str(cfg.get("attributeV1","")).split(";")
    amounts=str(cfg.get("attributeV2","")).split(";")
    if not 1<=len(ids)==len(amounts)<=60 or pid in ids:
        return None
    drops={}
    for key,num in zip(ids,amounts):
        row=config.get(key) or {}
        if (not key.isdigit() or str(row.get("id"))!=key or row.get("type")!="item"
                or not row.get("name") or not num.isdigit() or not 0<int(num)<=100000000):
            return None
        entry=drops.setdefault(key,dict(name=row["name"],qty=0,kind="消耗品" if row.get("isConsume")==1 else "材料"))
        entry["qty"]+=int(num)
    return dict(mode=cfg["attributeT2"],drops=drops)


def state(info,user=None,config=None):
    try:
        discount=_config_table("Common.json")["1"]["sellDiscount"]
    except (OSError,ValueError,KeyError,TypeError):
        discount=None
    config=config if config is not None else props();bag=info.get('bag') or {};rows=[];capacity={}
    for location in TABLES:
        used={'材料':0,'消耗品':0}
        for key,item in entries(info,location).items():
            pid=str(item.get('id',key));count=int(item.get('count') or 0)
            if count<=0:continue
            cfg=config.get(pid,{})
            kind='消耗品' if is_consume(item,cfg) else '材料';used[kind]+=1
            price,gain=item_terms(pid,cfg,discount)
            extract=item.get("extract") or {}
            extracted=not isinstance(extract,dict) or any(extract.get(k,0) not in (0,"0") for k in ("level","exp"))
            bound=any(item.get(k) not in (None,0,False,"0") for k in ("bind","bound","isBind","isBound"))
            rows.append({'batch':cfg.get('isBatch')==1,'pack':pack_terms(pid,config) if location=='bag' and kind=='消耗品' else None,'spirit_gain':gain,'bound':bound,'extracted':extracted,'location':location,'id':pid,'name':cfg.get('name') or item.get('name') or pid,'kind':kind,'count':count,'sellable':str(cfg.get('isSell',0))=='1','price':price,'description':cfg.get('describe',''),'quality':cfg.get('quality'),'locked':stock_lock_state(item,cfg,pid)})
        if location!='super':
            suffix='BagMax' if location=='bag' else 'WarehouseMax'
            capacity[location]={kind:{'used':used[kind],'max':bag.get(prefix+suffix)} for kind,prefix in [('材料','item'),('消耗品','consumables')]}
        else:capacity[location]={'材料':{'used':used['材料'],'max':bag.get('superWareHouseItemBagMax')},'消耗品':{'used':used['消耗品'],'max':bag.get('superWareHouseConsumablesBagMax')}}
    capacity['rune']={'灵符':{'used':len(bag.get('rune') or {}),'max':bag.get('runeBagMax')}}
    return {'equipment':equipment_rows(bag),'equip_max':bag.get('equipBagMax'),'spirit':info.get('spirit'),'rows':rows,'runes':rune_entries(info),'capacity':capacity,'ticket':(user or {}).get('ticket'),
            'spacePointUsed':(info.get('everyWeekSetting') or {}).get('spacePoint'),
            'secondPasswordConfigured':((user or {}).get('secondPassword') or {}).get('havePwd')}

def move(flow,info,user,source,target,item_id,count,password='',refresh=None):
    if (source,target) not in ROUTES:raise ValueError('仅支持背包与个人仓库/超级仓库之间存取')
    if type(count) is not int or count<=0:raise ValueError('数量必须是正整数')
    if quantity(info,source,item_id)<count:raise ValueError('来源道具数量不足')
    if user.get('ticket') is None:raise ValueError('无法确认点券余额，未发送存取请求')
    if refresh is None:raise ValueError('必须提供服务器状态刷新函数')
    if 'super' in (source,target) and str(item_id) not in super_rules():
        raise ValueError('该道具不在超级仓库支持列表中')
    before={loc:quantity(info,loc,item_id) for loc in TABLES}
    params={'itemId':int(item_id),'count':count,'password':password or ''}
    route=ROUTES[source,target]
    reply=flow.request(route,params)
    after_info=refresh()
    wallet=flow.request('connector.roleHandler.getUserInfo',{})
    if wallet.get('code')!=200 or wallet.get('error') or (wallet.get('user') or {}).get('ticket') is None:
        raise RuntimeError('请求已发送，但货币核对失败；未重发，请刷新状态')
    after_user=wallet['user'];after={loc:quantity(after_info,loc,item_id) for loc in TABLES}
    ok=reply.get('code')==200 and not reply.get('error')
    expected=dict(before);expected[source]-=count;expected[target]+=count
    verified=ok and after==expected and user['ticket']==after_user['ticket']
    result={'route':route,'params':{'itemId':int(item_id),'count':count},'password_supplied':bool(password),
            'reply':reply,'before':before,'after':after,'ticket_before':user['ticket'],'ticket_after':after_user['ticket'],
            'space_before':(info.get('everyWeekSetting') or {}).get('spacePoint'),
            'space_after':(after_info.get('everyWeekSetting') or {}).get('spacePoint'),
            'needs_password':reply.get('code')==502,'verified':verified}
    return result,after_info,after_user

# Official one-key merge moves *every* common item. Before using it, prove
# its complete affected set equals the exact list the user confirmed.
SYNC_ROUTE = "scene.recordHandler.syncBagAndWarehouse"
SYNC_DIRECTIONS = {("bag","warehouse"):1, ("warehouse","bag"):2}

def stock_totals(info):
    """Strict read-only map for all three locations, including unrelated stacks."""
    bag=info.get("bag")
    if not isinstance(bag,dict):
        raise ValueError("未读到有效库存")
    totals={}
    for loc,table in TABLES.items():
        raw=bag.get(table,{})
        if not isinstance(raw,dict):
            raise ValueError("库存格式异常")
        sums={}
        for key,row in raw.items():
            if not isinstance(row,dict):
                raise ValueError("库存道具格式异常")
            pid=str(row.get("id",key))
            count=row.get("count",0)
            if not pid.isascii() or not pid.isdecimal() or pid.startswith("0") or type(count) not in (str,int) or not str(count).isascii() or not str(count).isdecimal():
                raise ValueError("库存编号或数量格式异常")
            count=int(count)
            if count:
                sums[pid]=sums.get(pid,0)+count
        totals[loc]=sums
    return totals

def exact_merge_plan(info, source, target):
    if (source,target) not in SYNC_DIRECTIONS:
        raise ValueError("合并只支持背包与个人仓库")
    totals=stock_totals(info)
    return sorted([[pid,qty,totals[target][pid]] for pid,qty in totals[source].items() if pid in totals[target]])

def merge_confirmed(flow,info,user,source,target,plan,password="",refresh=None):
    """Exactly one official merge request; reconcile all counts and wallet.
    Caller supplies the previously confirmed, lock-checked complete plan."""
    if refresh is None or type(user.get("ticket")) is not int:
        raise ValueError("库存或点券未核实，未合并")
    before=stock_totals(info)
    if not plan or plan!=exact_merge_plan(info,source,target):
        raise ValueError("官方合并范围与确认的清单不同，未发送请求")
    # Recheck lock, type and single-stack identity here as well as in the UI bridge.
    rows=state(info,user)["rows"]
    from collections import Counter
    for pid,count,existing in plan:
        targets=[r for r in rows if r["id"]==pid and r["location"] in (source,target)]
        if (len(targets)!=2 or Counter(r["location"] for r in targets)!={source:1,target:1}
                or any(r["locked"] is not False or r.get("bound") or r.get("extracted") for r in targets)
                or targets[0]["kind"]!=targets[1]["kind"]):
            raise ValueError("同物状态存在锁定或歧义，未合并")
    expected={loc:dict(counts) for loc,counts in before.items()}
    for pid,count,existing in plan:
        expected[source].pop(pid)
        expected[target][pid]=existing+count
    params={"operateType":SYNC_DIRECTIONS[source,target]}
    if password:params["password"]=password
    reply=None
    unknown=False
    try:
        reply=flow.request(SYNC_ROUTE,params)
    except Exception:
        unknown=True
    if isinstance(reply,dict) and reply.get("code")==502:
        return {"verified":False,"reason":"服务器要求二级密码，本次未执行，请检查设置。"},info,user
    try:
        after_info=refresh()
        wallet=flow.request("connector.roleHandler.getUserInfo",{})
        after_user=wallet.get("user") if isinstance(wallet,dict) and wallet.get("code")==200 and not wallet.get("error") else None
        if not isinstance(after_user,dict):
            raise ValueError("余额回读失败")
        actual=stock_totals(after_info)
    except Exception:
        return {"verified":False,"reason":"合并请求已经提交，但库存或余额回读失败。请刷新核对，不要重复提交。"},info,user
    wallet_ok=after_user.get("ticket")==user["ticket"]
    for key in ("yuanbao","spirit"):
        left=user.get(key,info.get(key));right=after_user.get(key,after_info.get(key))
        if left is not None and left!=right:wallet_ok=False
    success=isinstance(reply,dict) and reply.get("code")==200 and not reply.get("error") and not unknown
    moved=reply.get("moved") if success else None
    actual_moved=[]
    if isinstance(moved,list):
        for row in moved:
            if not isinstance(row,dict) or type(row.get("count")) not in (str,int) or not str(row["count"]).isascii() or not str(row["count"]).isdecimal():
                actual_moved=None;break
            actual_moved.append([str(row.get("id")),int(row["count"])])
    else:actual_moved=None
    moved_ok=actual_moved is not None and sorted(actual_moved)==[[pid,count] for pid,count,_ in plan]
    direction_ok=success and ("operateType" not in reply or str(reply["operateType"])==str(params["operateType"]))
    verified=success and direction_ok and moved_ok and wallet_ok and actual==expected
    reason=("请求结果未知，已回读但不可确认，请手动核对，未重发。" if unknown else
            "服务器未确认合并，已回读核对，未重发。" if not success else
            "实际转移范围、数量、方向或余额与确认不符，请手动核对，未重发。" if not verified else "")
    return {"verified":bool(verified),"reason":reason},after_info,after_user


def sell(flow,info,user,item_id,count,password='',refresh=None):
    cfg=props().get(str(item_id),{})
    item=next((v for k,v in entries(info,'bag').items() if str(v.get('id',k))==str(item_id)),{})
    if str(cfg.get('isSell',0))!='1':raise ValueError('配置标记该物品不可出售')
    if item.get('lock'):raise ValueError('锁定物品不可出售')
    extract=item.get('extract') or {}
    if extract.get('level',0)>0 or extract.get('exp',0)>0:raise ValueError('已提炼物品不可出售')
    if type(count) is not int or count<=0 or quantity(info,'bag',item_id)<count:raise ValueError('出售数量无效')
    if refresh is None or user.get('ticket') is None:raise ValueError('无法核对状态，未出售')
    before={loc:quantity(info,loc,item_id) for loc in TABLES}
    reply=flow.request('scene.itemHandler.sellObject',{'type':'item','id':str(item_id),'count':count,'password':password or ''})
    after_info=refresh();wallet=flow.request('connector.roleHandler.getUserInfo',{})
    if wallet.get('code')!=200 or wallet.get('error') or (wallet.get('user') or {}).get('ticket') is None:raise RuntimeError('出售已发送但余额核对失败，请刷新；未重试')
    after_user=wallet['user'];after={loc:quantity(after_info,loc,item_id) for loc in TABLES}
    expected=dict(before);expected['bag']-=count
    result={'route':'scene.itemHandler.sellObject','params':{'type':'item','id':str(item_id),'count':count},'reply':reply,
            'before':before,'after':after,'ticket_before':user['ticket'],'ticket_after':after_user['ticket'],
            'yuanbao_before':user.get('yuanbao'),'yuanbao_after':after_user.get('yuanbao'),
            'spirit_before':user.get('spirit',info.get('spirit')),
            'spirit_after':after_user.get('spirit',after_info.get('spirit')),
            'needs_password':reply.get('code')==502,
            'verified':reply.get('code')==200 and not reply.get('error') and after==expected and user['ticket']==after_user['ticket']}
    return result,after_info,after_user

def sale_rejected_without_change(result):
    """A rejected password-protected sale can be skipped only after exact readback.

    Other statuses (including missing/timeout responses) remain uncertain.
    """
    if not isinstance(result,dict) or result.get("verified") is not False:
        return False
    reply=result.get("reply")
    if not isinstance(reply,dict) or reply.get("code")!=502:
        return False
    if any(reply.get(k) not in (None,[]) for k in ("consume","give")):
        return False
    before,after=result.get("before"),result.get("after")
    if not isinstance(before,dict) or set(before)!=set(TABLES) or before!=after:
        return False
    if not all(type(n) is int and n>=0 for n in before.values()):
        return False
    for name in ("ticket","yuanbao"):
        a,b=result.get(name+"_before"),result.get(name+"_after")
        if type(a) is not int or a<0 or type(b) is not int or a!=b:
            return False
    # Spirit is also a currency affected by sale; accept only a full exact
    # readback rather than treating unavailable values as unchanged.
    a,b=result.get("spirit_before"),result.get("spirit_after")
    return type(a) is int and a>=0 and type(b) is int and a==b


def sell_rune(flow,info,user,entity_id,password='',refresh=None):
    rows={r['entityId']:r for r in rune_entries(info)}
    row=rows.get(entity_id)
    if not row:raise ValueError('所选灵符不在当前背包或已经镶嵌，请刷新')
    if row['locked']:raise ValueError('锁定灵符不能出售')
    if refresh is None or user.get('ticket') is None or user.get('yuanbao') is None:
        raise ValueError('缺少状态刷新或余额，未出售')
    before=set((info.get('bag') or {}).get('rune') or {})
    if entity_id not in before:raise ValueError('所选灵符不在背包')
    ticket_before,yuanbao_before=user['ticket'],user['yuanbao']
    spirit_before=int(info.get('spirit') or 0)
    params={'type':'rune','id':entity_id,'count':1}
    reply=flow.request('scene.itemHandler.sellObject',{**params,'password':password or ''})
    after_info=refresh()
    wallet=flow.request('connector.roleHandler.getUserInfo',{})
    if wallet.get('code')!=200 or wallet.get('error'):
        raise RuntimeError('出售已发送，余额核对失败；未重发，请刷新状态')
    after_user=wallet.get('user') or {}
    after=set((after_info.get('bag') or {}).get('rune') or {})
    spirit_gain=sum(int(g.get('count') or 0) for g in reply.get('give') or []
                    if g.get('type')=='coin' and g.get('subType')=='spirit')
    verified=(reply.get('code')==200 and not reply.get('error') and
              after==before-{entity_id} and
              ticket_before==after_user.get('ticket') and yuanbao_before==after_user.get('yuanbao') and
              int(after_info.get('spirit') or 0)-spirit_before==spirit_gain)
    result={'route':'scene.itemHandler.sellObject','params':params,'name':row['name'],
            'reply':reply,'verified':verified,'needs_password':reply.get('code')==502,
            'ticket_before':ticket_before,'ticket_after':after_user.get('ticket'),
            'yuanbao_before':yuanbao_before,'yuanbao_after':after_user.get('yuanbao'),
            'spirit_gain':spirit_gain,'runes_before':len(before),'runes_after':len(after)}
    return result,after_info,after_user

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',choices=list(TABLES),default='bag')
    parser.add_argument('--target',choices=list(TABLES))
    parser.add_argument('--sell',action='store_true')
    parser.add_argument('--item',type=int)
    parser.add_argument('--count',type=int,default=1)
    parser.add_argument('--sell-rune',action='append',default=[],metavar='ENTITY_ID')
    args=parser.parse_args()
    if args.sell_rune and (args.sell or args.target or args.item is not None):
        parser.error('灵符出售不能与材料出售或存取混用')
    if len(args.sell_rune)!=len(set(args.sell_rune)):
        parser.error('不能重复选择同一张灵符')
    from teacher_trial import connect,enter,checked
    account=json.loads((ROOT/'account.local.json').read_text(encoding='utf-8-sig'))
    slot=int(account.get('record_index',0));password=os.environ.pop('ZM5_WAREHOUSE_PASSWORD','');flow=None
    try:
        flow,info=connect(account,slot)
        user=checked(flow.request('connector.roleHandler.getUserInfo',{}),'读取账号余额')['user']
        if args.sell_rune:
            # 整批先检查，防止选入锁定/镶嵌对象后先卖掉前几张。
            rows={r['entityId']:r for r in rune_entries(info)}
            for entity_id in args.sell_rune:
                if entity_id not in rows or rows[entity_id]['locked']:
                    raise ValueError('选中灵符已不在背包或被锁定，请刷新后重新选择')
            folder=ROOT/'bag_warehouse_reports';folder.mkdir(exist_ok=True)
            path=folder/(datetime.now(timezone(timedelta(hours=8))).strftime('%Y%m%d_%H%M%S_%f')+'_runes.json')
            report={'slot':slot,'selected':args.sell_rune,'results':[],'status':'running'}
            def journal():path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
            for entity_id in args.sell_rune:
                report['pending']=entity_id;journal()
                try:
                    result,info,user=sell_rune(flow,info,user,entity_id,password,lambda:enter(flow,slot))
                except Exception as exc:
                    report.update(status='uncertain',error_type=type(exc).__name__);journal();raise
                report['results'].append(result);report['pending']=None;journal()
                if not result['verified']:
                    report['status']='stopped';journal()
                    print('[灵符背包] '+('服务器要求二级密码，请填写后重新查询再选择出售。' if result['needs_password'] else '出售未通过核对，请刷新状态检查。')+'已停止后续出售，未自动重试。',flush=True)
                    break
            else:report['status']='verified';journal()
            print('[灵符背包] 已核对出售%s/%s张；报告：%s' %
                  (sum(r['verified'] for r in report['results']),len(args.sell_rune),path),flush=True)
        if args.target or args.sell:
            if args.item is None:raise ValueError('请选择道具')
            if args.sell:
                result,info,user=sell(flow,info,user,args.item,args.count,password,lambda:enter(flow,slot))
            else:
                result,info,user=move(flow,info,user,args.source,args.target,args.item,args.count,password,lambda:enter(flow,slot))
            folder=ROOT/'bag_warehouse_reports';folder.mkdir(exist_ok=True)
            path=folder/(datetime.now(timezone(timedelta(hours=8))).strftime('%Y%m%d_%H%M%S_%f')+'.json')
            path.write_text(json.dumps({'slot':slot,**result},ensure_ascii=False,indent=2),encoding='utf-8')
            print('[背包/仓库] '+json.dumps(result,ensure_ascii=False),flush=True)
            print('[背包/仓库] 报告：'+str(path),flush=True)
            if result['needs_password']:print('[背包/仓库] 服务器要求二级密码，请填写后再手动执行；未自动重试。',flush=True)
            elif not result['verified']:print('[背包/仓库] 操作未通过到账核对，请查看服务器回复；未自动重试。',flush=True)
        view=state(info,user);view['account']=str(account.get('username',''));view['slot']=slot
        print('__BAG_STATE__'+json.dumps(view,ensure_ascii=False),flush=True)
    finally:
        if flow:flow.disconnect()

if __name__=='__main__':main()
