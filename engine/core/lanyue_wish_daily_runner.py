"""Daily wish: claim prior rewards, optionally replenish explicitly selected
current-period targets using only official spirit costs. No retries, paid
currency or persistent raw-response logs."""
import copy
import json
import math
import random
import time
from lanyue_reward_claim_runner import _fail, _read, _refresh, _wallet, claim_wish

MODES = ("claim", "ranked", "random")
COUNTS = ("1", "max")
POOL = "scene.activityHandler.getWishPoolInfo"
WISH = "scene.activityHandler.wish"


def _natural(value, positive=False):
    if isinstance(value, str) and value.isascii() and value.isdecimal() and len(value)<=16:
        value=int(value)
    if type(value) is not int or value < int(positive):
        raise ValueError("许愿池数字字段无效")
    return value


def _policy():
    from game_version import latest_config_folder
    folder=latest_config_folder()
    if folder is None:
        raise RuntimeError("缺少最新官方许愿配置")
    def load(name):
        data=json.loads((folder/(name+".json")).read_text(encoding="utf-8-sig"))
        if not isinstance(data,dict):
            raise ValueError("许愿池配置格式异常")
        return data
    return load("Wish"), load("WishCommon")["1"]


def _period_positions(info,key,flow):
    weekly=info.get("everyWeekSetting")
    if not isinstance(weekly,dict):
        _fail(flow,"许愿池每周记录缺失")
    # Reference official hasMyPrevReward uses sparse empty map for accounts
    # that have not yet wished. Present but malformed fields are not empty.
    records=weekly.get("wish",{})
    if not isinstance(records,dict):
        _fail(flow,"许愿池本期记录格式异常")
    if key not in records:
        return {}
    row=records[key]
    if not isinstance(row,dict) or not isinstance(row.get("pos"),dict):
        _fail(flow,"许愿池本期格位格式异常")
    try:
        positions={}
        for pos,cnt in row["pos"].items():
            n=_natural(pos,True);q=_natural(cnt,True)
            if n in positions:
                raise ValueError("重复格位")
            positions[n]=q
        return positions
    except ValueError:
        _fail(flow,"许愿池本期格位计数格式异常")


def _row_for(cell,pos,table):
    if not isinstance(cell,dict):
        raise ValueError("许愿格位格式异常")
    wid=_natural(cell.get("id"),True)
    row=table.get(str(wid))
    if not isinstance(row,dict) or _natural(row.get("id"),True)!=wid or _natural(row.get("wishPos"),True)!=pos:
        raise ValueError("许愿池格位与官方配置不符")
    return wid,row


def _read_current(flow,info,slot,table,common):
    _refresh(flow,info,slot)
    home=_read(flow,POOL,{},"无法读取本期许愿池")
    key=home.get("curKey")
    if not isinstance(key,str) or not key or not isinstance(home.get("cur"),dict):
        _fail(flow,"本期许愿池期次或格位缺失")
    try:
        maximum=_natural(common.get("wishMax"),True)
        maxlevel=_natural(common.get("maxLevel"),True)
        if maximum>20 or maxlevel>10:
            raise ValueError("官方许愿上限异常")
        level=_natural((info.get("p1") or {}).get("level"),True)
        spirit=_natural(info.get("spirit"))
        league=info.get("league") or {}
        if not isinstance(league,dict):
            raise ValueError("联盟阵营格式异常")
        camp=_natural(league.get("camp",0))
        if camp>4:
            raise ValueError("联盟阵营无效")
        positions=_period_positions(info,key,flow)
        cells={};seen=set()
        for raw,cell in home["cur"].items():
            pos=_natural(raw,True)
            if pos in seen:
                raise ValueError("当前格位编号重复")
            seen.add(pos)
            wid,row=_row_for(cell,pos,table)
            # Official client filters visible pools: 彻悟/无量 per world,
            # plus own-camp 轮回/圆满 when the account belongs to that camp.
            title=row.get("name")
            union=_natural(row.get("unionType"))
            visible=(pos in (3,4) and union==0 and title in ("彻悟池","无量池"))
            visible=visible or (bool(league.get("leagueId")) and camp and
                                 pos//10==camp and pos%10 in (3,4) and union==10+camp
                                 and title in ("轮回池","圆满池"))
            if not visible:
                continue
            if row.get("consume_type")!="coin" or row.get("consume_subType")!="spirit":
                raise ValueError("官方许愿费用并非灵魂")
            raw_cost=row.get("consume_count")
            if not isinstance(raw_cost,str):
                raise ValueError("官方灵魂费用配置缺失")
            costs=[_natural(x,True) for x in raw_cost.split(",")]
            divisor=_natural(row.get("wishCount"),True)
            cap=min(maxlevel,len(costs),max(1,math.ceil(level/divisor)-2))
            if pos in positions and positions[pos]>len(costs):
                raise ValueError("本期已许愿次数超出官方配置")
            cells[pos]={"pos":pos,"wishId":wid,"pool":title,"target":cap,"costs":costs,
                       "item":{"base":{"subType":_natural(row.get("base_subType"),True)},
                                "reward":{"subType":_natural(row.get("reward_subType"),True)}}}
        if not cells or len(positions)>maximum:
            raise ValueError("许愿池可见格位或官方名额异常")
        identity=(info.get("uid"),info.get("_id") or info.get("rid"))
        if not all(identity):
            raise ValueError("许愿池存档身份缺失")
    except (TypeError,ValueError,KeyError,AttributeError) as exc:
        _fail(flow,"许愿池配置或存档格式异常："+str(exc)[:80])
    bag=info.get("bag")
    if not isinstance(bag,dict) or not isinstance(bag.get("item"),dict):
        _fail(flow,"许愿前后背包资料缺失，停止且不重发")
    # The authoritative entry refresh must account for goods as well as coins.
    # Preserve the whole bag (including non-item sections) for exact comparison.
    return {"key":key,"identity":identity,"positions":positions,"cells":cells,
            "maximum":maximum,"spirit":spirit,"wallet":_wallet(flow),
            "bag":copy.deepcopy(bag),
            "records":copy.deepcopy((info.get("everyWeekSetting") or {}).get("wish",{}))}


def _select_targets(state,mode,count,rng=random):
    positions=state["positions"]
    existing=[];new=[]
    if mode=="ranked":
        import wish_pool_order as order
        ranking=order.load_order(create=False)
        ranks=ranking["ranks"]
        if not ranks:
            raise RuntimeError("缺少许愿排序表，请先在许愿池配置优先级")
        limit=ranking["maxRank"]
    for pos,cell in state["cells"].items():
        cap=cell["target"]
        if mode=="ranked":
            ev=order.evaluate(cell,ranks)
            if (ev["bigMissing"] and ev["smallMissing"]) or (limit>0 and ev["bestRank"]>=limit):
                continue
            cap=min(cap,ev["suggest"])
            priority=(ev["bestRank"],ev["bigRank"],pos)
        else:
            priority=pos
        if count=="1":cap=min(cap,1)
        used=positions.get(pos,0)
        if used>=cap:
            continue
        target=(priority,pos,cell["wishId"],cap)
        (existing if used else new).append(target)
    if mode=="ranked":
        existing.sort();new.sort()
    else:
        rng.shuffle(new)
    return [(pos,wid,goal) for _,pos,wid,goal in existing+new[:max(0,state["maximum"]-len(positions))]]


def _validate_wish_effect_reply(flow,reply,cost):
    """The reference wish protocol allows omitted consume detail. A successful
    status is not by itself proof of purchase: the caller always verifies the
    actual spirit debit, exact selected-slot increase, wallet and bag readback.
    Explicit contradictory or malformed nonempty details are still fatal.
    """
    given=reply.get("give")
    if given not in (None,[]):
        _fail(flow,"许愿回包含非空奖励或格式异常，停止且不重发")
    consume=reply.get("consume")
    if consume is None or (type(consume) is list and not consume):
        return False
    if not isinstance(consume,list) or len(consume)!=1 or not isinstance(consume[0],dict):
        _fail(flow,"许愿消耗回包不是唯一明确记录，停止且不重发")
    row=consume[0]
    if row.get("type")!="coin" or row.get("subType")!="spirit":
        _fail(flow,"许愿回包包含非灵魂消耗，停止且不重发")
    try:
        amount=_natural(row.get("count"),True)
    except ValueError:
        _fail(flow,"许愿回包消耗数量格式异常，停止且不重发")
    if amount!=cost:
        _fail(flow,"许愿回包灵魂消耗与官方费用不一致（应扣%d，回包%d），停止且不重发" % (cost,amount))
    return True


def run_wish_daily(flow,info,record_index,mode="claim",count="1",*,sleep=time.sleep):
    if mode not in MODES or count not in COUNTS or (mode=="claim" and count!="1"):
        raise ValueError("许愿池日常设置无效")
    claimed=claim_wish(flow,info,record_index)
    if mode=="claim":
        return claimed
    table,common=_policy()
    state=_read_current(flow,info,record_index,table,common)
    baseline=state["wallet"]
    identity,key=state["identity"],state["key"]
    targets=_select_targets(state,mode,count)
    planned=sum(sum(state["cells"][pos]["costs"][state["positions"].get(pos,0):goal]) for pos,wid,goal in targets)
    print("[许愿池] 本期（下期揭晓）计划按官方费用消耗已有灵魂至多%d，不使用点券或元宝" % planned,flush=True)
    done=0;spent=0
    for pos,wid,goal in targets:
        while True:
            cell=state["cells"].get(pos)
            if state["identity"]!=identity or state["key"]!=key or not cell or cell["wishId"]!=wid or state["wallet"]!=baseline:
                _fail(flow,"许愿池期次、存档、钱包或所选格位变化，停止且不重发")
            used=state["positions"].get(pos,0)
            target=min(goal,cell["target"])
            if used>=target:
                break
            if pos not in state["positions"] and len(state["positions"])>=state["maximum"]:
                print("[许愿池] 本期可参与格位次数已用完，停止许愿",flush=True)
                return {"claim":claimed,"wishes":done,"spirit_spent":spent}
            cost=cell["costs"][used]
            if state["spirit"]<cost:
                print("[许愿池] 灵魂不足，剩余%d，本次需%d；停止许愿，不购买" % (state["spirit"],cost),flush=True)
                return {"claim":claimed,"wishes":done,"spirit_spent":spent}
            try:
                reply=flow.request(WISH,{"wishId":wid})
            except Exception:
                if getattr(flow,"halted",False):
                    raise
                _fail(flow,"许愿结果不明，停止且不重发")
            if not isinstance(reply,dict) or reply.get("code")!=200 or reply.get("error"):
                _fail(flow,"许愿回包未确认成功，停止且不重发")
            has_consume_detail=_validate_wish_effect_reply(flow,reply,cost)
            after=_read_current(flow,info,record_index,table,common)
            expected=dict(state["positions"]);expected[pos]=used+1
            prior_except={k:v for k,v in state["records"].items() if k!=key}
            after_except={k:v for k,v in after["records"].items() if k!=key}
            if after["identity"]!=identity or after["key"]!=key:
                _fail(flow,"许愿后存档或期次变化，停止且不重发")
            if after["positions"]!=expected or prior_except!=after_except:
                _fail(flow,"许愿后格位计数或往期记录与预期不符，停止且不重发")
            if after["wallet"]!=state["wallet"]:
                _fail(flow,"许愿后点券或元宝变化，停止且不重发")
            if after["spirit"]!=state["spirit"]-cost:
                _fail(flow,"许愿后实际灵魂扣除与官方费用不符（应扣%d，实扣%d），停止且不重发" %
                      (cost,state["spirit"]-after["spirit"]))
            if after["bag"]!=state["bag"]:
                _fail(flow,"许愿后背包变化与仅扣灵魂预期不符，停止且不重发")
            if not has_consume_detail:
                print("[许愿池] 本次回包未列消耗明细，已通过存档回读核对次数、灵魂、点券、元宝与背包",flush=True)
            done+=1;spent+=cost;state=after
            print("[许愿池] %s已许愿%d/%d次，灵魂-%d" % (cell["pool"],used+1,target,cost),flush=True)
            if used+1<target:
                sleep(2)
    if not done:
        print("[许愿池] 本期所选池均已完成目标或没有可用新格位，不重复许愿",flush=True)
    return {"claim":claimed,"wishes":done,"spirit_spent":spent}
