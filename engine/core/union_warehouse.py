"""联盟仓库：查询、蛮荒材料捐献和仓库购买。"""

import argparse
import os

import json

from pathlib import Path

from game_version import feature_config_path



HERE = Path(__file__).resolve().parent

STONE, JADE = 101026007, 101026013



class WarehouseError(RuntimeError):
    """Fixed, user-facing diagnostic without raw game response or account values."""


def integer(value,label,empty=False):
    if value is None and empty:return 0
    if isinstance(value,str) and value.isascii() and value.isdecimal() and len(value)<=18:
        value=int(value)
    if type(value) is float and value.is_integer() and 0<=value<=10**18:
        value=int(value)
    if type(value) is not int or not 0<=value<=10**18:
        raise WarehouseError(label+"格式异常")
    return value


def catalog():
    try:
        with feature_config_path("UnionWarehouse").open(encoding="utf-8-sig") as f:
            rows=json.load(f)
        values=rows.values() if isinstance(rows,dict) else rows
        out={}
        for row in values:
            ident=integer(row["id"],"材料编号")
            if not ident or ident in out or not isinstance(row["name"],str):raise ValueError
            for k in ("itemId","buy_count","sell_count","unionMoney","buyMaxDayNum","sellMaxDayNum","unionMoneyBuyMaxDayNum"):
                integer(row[k],"仓库配置"+k)
            buy_cost(row,1,0)
            out[ident]=row
        if not out:raise ValueError
        return out
    except (OSError,KeyError,TypeError,ValueError,WarehouseError) as exc:
        raise WarehouseError("联盟仓库配置不可用，请同步游戏配置后重新读取") from None


def quantity(info,item_id):
    bag=info.get("bag")
    if bag is None:return 0
    if not isinstance(bag,dict):raise WarehouseError("背包资料未返回")
    items=bag.get("item",{})
    if not isinstance(items,dict):raise WarehouseError("背包材料资料格式异常")
    total=0
    for key,item in items.items():
        if isinstance(item,dict):
            ident=item.get("id",key)
            if str(ident)==str(item_id):
                total+=integer(item.get("count"),"背包材料数量")
        elif str(key)==str(item_id):
            total+=integer(item,"背包材料数量")
    return total


def league_id(info):
    league=info.get("league") or {}
    if not isinstance(league,dict):raise WarehouseError("联盟资料格式异常")
    return league.get("leagueId") or league.get("id") or info.get("leagueId")


def checked(reply,action):
    if not isinstance(reply,dict):raise WarehouseError(action+"：服务器回包格式异常")
    if reply.get("error") or reply.get("code",200) not in (200,"200"):
        raise WarehouseError(action+"：服务器拒绝请求")
    return reply


def _stock(raw):
    # The client iterates warehouse as an object from itemId to count.
    if raw==[]:return {}
    if not isinstance(raw,dict):raise WarehouseError("服务器未返回联盟仓库库存")
    stock={}
    for key,value in raw.items():
        ident=str(integer(key,"仓库材料编号"))
        if isinstance(value,dict):
            # Compatible with an explicit count object, but never infer a
            # count from an arbitrary object or a mismatched embedded ID.
            if "id" in value and str(value["id"])!=ident:raise WarehouseError("仓库材料编号不一致")
            value=value.get("count")
        count=integer(value,"仓库库存数量")
        if ident in stock:raise WarehouseError("仓库库存编号重复")
        stock[ident]=count
    return stock


def _role_limit(flow,info,lid):
    """Official UnionManager.getMyBuyNumber: default 20 if no jobSetting;
    otherwise myUnion.jobSetting.buyItemLimit[leagueJob]. Unknown is not 20."""
    league=info.get("league") or {}
    settings=league.get("jobSetting")
    if settings is None:
        try:
            r=checked(flow.request("league.leagueHandler.getLeagueInfo",{"leagueId":lid}),"读取联盟职务额度")
            fresh=r.get("league")
            if not isinstance(fresh,dict):return None
            if str(fresh.get("id",fresh.get("leagueId",lid)))!=str(lid):return None
            settings=fresh.get("jobSetting")
        except (RuntimeError,ValueError,TypeError,KeyError,OSError):return None
    if settings is None:return 20
    if not isinstance(settings,dict):return None
    limits=settings.get("buyItemLimit")
    if limits is None:return 20
    try:
        job=integer(league.get("leagueJob"),"联盟职务")
        if isinstance(limits,list):return integer(limits[job],"联盟职务购买额度")
        if isinstance(limits,dict):return integer(limits.get(str(job),limits.get(job)),"联盟职务购买额度")
    except (WarehouseError,IndexError,TypeError):pass
    return None


def warehouse_status(flow,info,config=None):
    config=catalog() if config is None else config
    lid=league_id(info)
    if lid in (None,0,"0",""):raise WarehouseError("当前存档未加入联盟")
    reply=checked(flow.request("league.leagueHandler.getLeagueWarehouse",{"leagueId":lid}),"读取联盟仓库")
    stock=_stock(reply.get("warehouse"))
    if not isinstance(info.get("bag"),dict):raise WarehouseError("背包资料未返回")
    daily=info.get("everyDaySetting") or {}
    league=info.get("league") or {}
    if not isinstance(daily,dict):raise WarehouseError("今日仓库额度资料异常")
    buy=integer(daily.get("leagueBuyItemCnt"),"今日材料已购",True)
    contribution_used=integer(daily.get("unionMoneyBuyMaxDayNum"),"今日贡献已购",True)
    sell=integer(daily.get("leagueSellItemCnt"),"今日捐献",True)
    contribution=league.get("unionMoney",info.get("unionMoney"))
    contribution=None if contribution is None else integer(contribution,"联盟贡献")
    limit=_role_limit(flow,info,lid)
    rows=[];bag=[]
    for item_id,row in sorted(config.items()):
        currency=integer(row["itemId"],"兑换币种")
        buy_max=integer(row["buyMaxDayNum"],"材料购买上限")
        sell_max=integer(row["sellMaxDayNum"],"捐献上限")
        sell_count=integer(row["sell_count"],"捐献所得")
        if currency not in (STONE,JADE):continue
        if stock.get(str(item_id),0)>0:
            rows.append({"id":item_id,"name":row["name"],"stock":stock[str(item_id)],
                "currency":currency,"buyCount":integer(row["buy_count"],"原价"),
                "currentCost":buy_cost(row,1,buy),"sellCount":sell_count,
                "unionMoney":integer(row["unionMoney"],"贡献价格"),
                "buyMax":min(buy_max,limit) if limit is not None else buy_max,
                "contributionBuyMax":integer(row["unionMoneyBuyMaxDayNum"],"贡献购买上限"),"sellMax":sell_max})
        count=quantity(info,item_id)
        if count>0:bag.append({"id":item_id,"name":row["name"],"count":count,"currency":currency,"sellCount":sell_count,"sellMax":sell_max})
    return {"name":info.get("name"),"leagueId":lid,"stone":quantity(info,STONE),"jade":quantity(info,JADE),
        "contribution":contribution,"buyUsed":buy,"contributionBuyUsed":contribution_used,"sellUsed":sell,
        "materialBuyMax":limit,"stock":stock,"rows":rows,"bag":bag}


def buy_cost(row,count,used):
    from decimal import Decimal,InvalidOperation
    try:
        count=integer(count,"购买数量");used=integer(used,"已购数量")
        discount_count,factor=row["dayBuy"].split(";")
        discount_count=integer(discount_count,"优惠件数");factor=Decimal(factor)
        base=integer(row["buy_count"],"材料原价")
        if not factor.is_finite() or not 0<factor<=1:raise ValueError
        discounted=max(0,min(count,discount_count-used))
        cost=Decimal(base)*(discounted*factor+count-discounted)
        if cost!=cost.to_integral_value():raise ValueError
        return int(cost)
    except (AttributeError,KeyError,TypeError,ValueError,InvalidOperation,WarehouseError):
        raise WarehouseError("联盟仓库价格配置异常，未执行") from None


def transact(flow,info,action,item_id,count,pay="material",password="",*,config=None,before=None):
    config=catalog() if config is None else config
    if type(item_id) is not int or item_id not in config:raise WarehouseError("仅支持配置表内的蛮荒材料")
    if type(count) is not int or not 1<=count<=2147483647:raise WarehouseError("数量必须是正整数")
    if action not in ("buy","donate") or pay not in ("material","contribution"):raise WarehouseError("未知仓库操作")
    row=config[item_id]
    before=warehouse_status(flow,info,config) if before is None else before
    if action=="donate":
        if quantity(info,item_id)<count:raise WarehouseError("背包材料不足")
        if before["sellUsed"]+count>integer(row["sellMaxDayNum"],"捐献上限"):raise WarehouseError("超过今日捐献上限")
        route="scene.leagueHandler.sellItem"
        payload={"itemId":item_id,"count":count,"type":"whSell","buyType":0}
    else:
        if before["stock"].get(str(item_id),0)<count:raise WarehouseError("联盟仓库库存不足")
        if pay=="material":
            limit=before.get("materialBuyMax")
            if limit is None:raise WarehouseError("职务购买额度未核实，请重新读取")
            if before["buyUsed"]+count>min(limit,integer(row["buyMaxDayNum"],"购买上限")):raise WarehouseError("超过今日材料购买上限")
            currency=integer(row["itemId"],"兑换币种")
            cost=buy_cost(row,count,before["buyUsed"])
            if currency not in (STONE,JADE) or quantity(info,currency)<cost:raise WarehouseError("蛮荒魂石或魂玉余额不足")
            route="scene.leagueHandler.buyItem";buy_type=0
        else:
            if before["contributionBuyUsed"]+count>integer(row["unionMoneyBuyMaxDayNum"],"贡献购买上限"):raise WarehouseError("今日贡献购买次数不足")
            if before["contribution"] is None:raise WarehouseError("无法读取联盟贡献余额")
            if before["contribution"]<count*integer(row["unionMoney"],"贡献价格"):raise WarehouseError("联盟贡献不足")
            route="scene.leagueHandler.buyItemByUnionMoney";buy_type=1
        payload={"itemId":item_id,"count":count,"type":"whBuy","buyType":buy_type}
    payload["password"]=password or ""
    try:reply=flow.request(route,payload)
    except Exception:raise WarehouseError("请求结果未确认，请核对游戏内库存和余额，未重发") from None
    if isinstance(reply,dict) and reply.get("code") in (502,"502"):
        raise WarehouseError("二级密码未通过，请在游戏设置核对，未重发")
    return before,checked(reply,"仓库操作")


def verified_transact(flow,info,refresh,action,item_id,count,pay="material",password="",*,config=None,before=None):
    """One confirmed write, followed by a fresh server readback. Shared
    warehouse total may change concurrently; personal quantities must match."""
    config=catalog() if config is None else config
    before=warehouse_status(flow,info,config) if before is None else before
    def wallet():
        r=checked(flow.request("connector.roleHandler.getUserInfo",{}),"读取钱包").get("user")
        if not isinstance(r,dict):raise WarehouseError("钱包资料未返回")
        return tuple(integer(r.get(k),"钱包余额") for k in ("ticket","yuanbao"))
    old_wallet=wallet()
    old_item=quantity(info,item_id)
    before,reply=transact(flow,info,action,item_id,count,pay,password,config=config,before=before)
    row=config[item_id]
    try:
        fresh=refresh()
        after=warehouse_status(flow,fresh,config)
        good=after["leagueId"]==before["leagueId"] and wallet()==old_wallet
        good=good and fresh.get("uid")==info.get("uid") and (fresh.get("_id") or fresh.get("rid"))==(info.get("_id") or info.get("rid"))
        good=good and (fresh.get("everyDaySetting") or {}).get("resetTime")== (info.get("everyDaySetting") or {}).get("resetTime")
        expected={k:before[k] for k in ("stone","jade","contribution","buyUsed","contributionBuyUsed","sellUsed")}
        currency="stone" if integer(row["itemId"],"兑换币种")==STONE else "jade"
        if action=="donate":
            expected[currency]+=count*integer(row["sell_count"],"捐献所得")
            expected["sellUsed"]+=count
            desired=old_item-count
        else:
            desired=old_item+count
            if pay=="material":
                expected[currency]-=buy_cost(row,count,before["buyUsed"]);expected["buyUsed"]+=count
            else:
                expected["contribution"]-=count*integer(row["unionMoney"],"贡献价格");expected["contributionBuyUsed"]+=count
        good=good and quantity(fresh,item_id)==desired and all(after[k]==v for k,v in expected.items())
    except Exception:good=False
    if not good:raise WarehouseError("仓库操作已提交，但个人库存、余额或额度未确认；未重发，请在游戏内核对")
    return fresh,after


def error_kind(exc):
    reason=str(exc)
    if "未加入联盟" in reason:return "not_member"
    if "配置" in reason:return "config"
    if "仓库库存" in reason or "仓库材料" in reason:return "stock"
    if "背包" in reason:return "bag"
    if "服务器拒绝" in reason:return "server"
    if "额度" in reason or "贡献" in reason:return "quota"
    return "invalid"


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument('--action',choices=['status','donate','buy'],default='status')

    parser.add_argument('--item',type=int)

    parser.add_argument('--count',type=int,default=1)

    parser.add_argument('--pay',choices=['material','contribution'],default='material')

    parser.add_argument('--password',default=os.environ.pop('ZM5_UNION_WAREHOUSE_PASSWORD',''))

    parser.add_argument('--auto-fund',type=int,action='append',metavar='DONOR_ITEM',help='余额不足时最少售出此材料补足，仅支持材料购买')

    parser.add_argument('--account-file',help=argparse.SUPPRESS)

    parser.add_argument('--slot',type=int,default=None,help=argparse.SUPPRESS)

    args = parser.parse_args()

    if args.action != 'status' and args.item is None:

        parser.error('捐献或购买必须指定材料ID')

    if args.auto_fund is not None and (args.action!='buy' or args.pay!='material'):

        parser.error('自动售出补足仅支持蛮荒魂石/魂玉购买')

    if args.account_file:

        from teacher_trial import connect, enter

        account = json.loads(Path(args.account_file).read_text(encoding='utf-8-sig'))

        slot = 0 if args.slot is None else args.slot

        flow, info = connect(account,slot)

        reload_info = lambda: enter(flow,slot)

    else:

        import daily_auto as da

        flow, info = da.login()

        reload_info = lambda: checked(flow.request('connector.entryHandler.entry',

                              {'index':da.RECORD_INDEX,'userAgent':flow.user_agent}),'重新读取存档').get('info')

    try:

        if args.auto_fund is not None:

            from union_warehouse_auto import run

            info=run(flow,info,reload_info,args.item,args.count,args.auto_fund,args.password)

        elif args.action != 'status':

            info,status=verified_transact(flow,info,reload_info,args.action,args.item,args.count,args.pay,args.password)
            print('操作已核实：%s 材料%d × %d' % (args.action,args.item,args.count))

        status = warehouse_status(flow,info)

        print('角色：%s；蛮荒魂石 %d；蛮荒魂玉 %d；联盟贡献 %s' %

              (status['name'],status['stone'],status['jade'],status['contribution']))

        print('今日购买 %d 次；捐献 %d 次；仓库材料 %d 种' %

              (status['buyUsed'],status['sellUsed'],len(status['rows'])))

        for row in status['rows']:

            print('%s（%d）：仓库 %d；当前单件价 %d×%s；背包 %d' %

                  (row['name'],row['id'],row['stock'],row['currentCost'],

                   '魂石' if row['currency']==STONE else '魂玉',quantity(info,row['id'])))

        print('__UNION_STATUS__'+json.dumps(status,ensure_ascii=False))

    except WarehouseError as exc:
        if args.action=='status':
            print('__UNION_STATUS__'+json.dumps({'error_kind':error_kind(exc)},ensure_ascii=False),flush=True)
        else:raise

    finally:

        flow.disconnect()



if __name__ == '__main__':

    main()

