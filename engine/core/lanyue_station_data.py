"""Read-only projections for the desktop game tools. No raw account or game replies leave the worker."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import html
import json
import math
import re
import time

import bag_warehouse as bag
import material_exchange as swap
import stove_tool as stove
import wash_data as wd

KINDS = ("mail_list", "wash_free", "stove_recipes", "material_exchange")
ZONE = timezone(timedelta(hours=8))
ATTRS = {
    'hpMax':'生命','mpMax':'魔法','atk':'攻击','phyDef':'防御','hit':'命中',
    'dodge':'闪避','critical':'暴击','toughness':'韧性','lucky':'幸运',
    'guardian':'守护','reHP':'回血','reMP':'回魔','growthRate':'成长率',
    'magDef':'魔防','power':'力量','intelligence':'智力','agility':'敏捷',
}
COINS = {"ticket":"点券", "yuanbao":"元宝", "spirit":"灵魂", "petArenaMoney":"斗宠币",
         "arenaMoney":"竞技币","rechargeMoney":"充值额度"}
MARK = "__LANYUE_STATION_READ__"


def number(value):
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,15}", value):
        value = int(value)
    return value if type(value) is int and 0 <= value <= 10**15 else None


def text(value, size=60):
    if type(value) not in (str, int, float):
        return ""
    clean = re.sub(r"<[^>]*>", " ", html.unescape(str(value)))
    return re.sub(r"[\x00-\x20\x7f]+", " ", clean).strip()[:size]


def digest(value):
    data = json.dumps(value, ensure_ascii=True, sort_keys=True, allow_nan=False,
                      separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def checked(response):
    if not isinstance(response,dict) or response.get("code") != 200 or response.get("error"):
        raise ValueError("unexpected response")
    return response


def wallet(flow):
    user = checked(flow.request("connector.roleHandler.getUserInfo", {}))["user"]
    if not isinstance(user, dict):
        raise ValueError("no wallet")
    return user


def mail_list(flow):
    mails = checked(flow.request("scene.mailHandler.getAllMail", {}))["mails"]
    if not isinstance(mails,list) or any(not isinstance(m,dict) for m in mails):
        raise ValueError("malformed mailbox")
    return mails


def role(info):
    """Bind offers to one slot and role. Never return player identifiers to the UI."""
    if not isinstance(info,dict) or not info.get("uid"):
        raise ValueError("invalid role")
    return digest([str(info["uid"]),info.get("name"),[
        [(info.get(p) or {}).get(k) for k in ("name","id","roleId")] for p in ("p1","p2")]])


def stamp(value):
    n = number(value)
    if n and 10**9 <= n < 10**10:
        n *= 1000
    return n if n and 10**12 <= n < 5*10**12 else None


def date_text(ms):
    if ms is None:
        return "未提供"
    return datetime.fromtimestamp(ms/1000, ZONE).strftime("%Y-%m-%d %H:%M")


def attrs(node):
    if not isinstance(node,dict):
        return {}
    values = node.get("attributeValues") if isinstance(node.get("attributeValues"),dict) else node
    result = {}
    for key, label in ATTRS.items():
        v = values.get(key)
        if type(v) in (float,int) and math.isfinite(v):
            result[label] = str(v)
        elif isinstance(v,str) and re.fullmatch(r"-?\d{1,14}(?:\.\d{1,10})?", v):
            result[label] = v
    raw = node.get("fiveElements")
    if raw and re.fullmatch(r"[\[\]0-9;, ]{1,40}",str(raw)):
        result["五行"] = wd.five_elements_text(raw)
    return result


def wash_catalog(info):
    formation = wd.list_formation_items(info)
    lists = dict(magic=wd.list_amulets(info),rune=wd.list_runes(info),feather=wd.list_feathers(info),
                 jingpo=formation["jingpo"],zhenyan=formation["zhenyan"])
    return wd.wash_quota(info), lists


def safe_to_use(info, pid):
    rows = [i for k,i in bag.entries(info,"bag").items() if str(i.get('id',k))==str(pid)]
    # Several older tables omit lock entirely. Reject an explicit lock or an unrecognised value.
    return bool(rows) and all('lock' not in i or bag.lock_state(i) is False for i in rows)


def space_for(info, props, pid):
    if bag.quantity(info,"bag",pid)>0:
        return True
    cfg = props.get(str(pid))
    if not cfg:
        return False
    consume = bag.is_consume({},cfg)
    used = sum(1 for k,i in bag.entries(info,"bag").items()
               if (number(i.get("count")) or 0)>0 and
               bag.is_consume(i,props.get(str(i.get("id",k)),{}))==consume)
    limit = number(info["bag"].get("consumablesBagMax" if consume else "itemBagMax"))
    return limit is not None and used < limit


def decode_items(mail, props, types):
    """Recognise only attachment rows with matching, explicit positive counts."""
    def parts(value):
        return [v.strip() for v in re.split(r"[,;]", str(value or "")) if v.strip()]
    codes, counts = parts(mail.get("subType")), parts(mail.get("count"))
    valid = bool(codes) and len(codes)==len(counts) and len(codes)<=20
    items = []
    for i,code in enumerate(codes[:20]):
        count = number(counts[i]) if i < len(counts) else None
        ot = types.get(code) or {}
        pid = number(code) or number(ot.get("propId"))
        title = (props.get(str(pid)) or {}).get("name") or ot.get("describe") or COINS.get(code)
        if not count or not title:
            valid = False
        name = text(title) or ("道具 "+str(pid) if pid else "未识别附件")
        items.append((code,count,name,pid))
    return items, valid


class Snapshot:
    """The client gets display fields and choice ordinals, never the command parameters."""
    def __init__(self, kind, scope, info, user):
        if kind not in KINDS:
            raise ValueError("unknown tool")
        self.kind, self.scope, self.info, self.user = kind, scope, info, user
        self.identity = role(info)
        self.balances = [number(user.get("ticket")), number(user.get("yuanbao"))]
        self.data = dict(scope=scope,kind=kind,summary="",facts=[],items=[],options=[],cut=False)
        self.commands = {}

    def fact(self,label,value):
        self.data["facts"].append([label, str(value)])

    def row(self,name,group,sub,tag,lines,blocked="",note=""):
        item = dict(name=name,group=group,sub=sub,tag=tag,lines=lines,blocked=blocked,
                    note=note,offers=[])
        self.data["items"].append(item)
        return item

    def offer(self,item,label,detail,job,limit=1,checks=None):
        if item["blocked"]:
            return
        if None in self.balances:
            item["blocked"]="点券或元宝余额未返回，无法核对。"
            return
        if len(self.data["options"])>=1800:
            self.data["cut"]=True
            if not item["offers"]:
                item["blocked"]="本次可选项目已达上限。"
            return
        # Everything which can affect the decision must still match on the second read.
        offer=dict(label=label,detail=detail,limit=limit)
        day=datetime.now(ZONE).strftime("%Y-%m-%d")
        key=digest([self.kind,self.scope,self.identity,day,self.balances,job,checks,
                    {k:v for k,v in item.items() if k!="offers"},offer])
        if key in self.commands:
            raise ValueError("ambiguous target")
        self.commands[key]=dict(job,limit=limit)
        item["offers"].append(dict(offer,index=len(self.data["options"])))
        self.data["options"].append(dict(token=key,limit=limit))

    def inbox(self,mails,props,object_types):
        types={str(x["subType"]):x for x in object_types.values() if x.get("subType")}
        ids=Counter(str(m.get("id","")) for m in mails)
        now=stamp(self.info.get("serverTime")) or int(time.time()*1000)
        count=0
        for m in mails[:300]:
            mid=str(m.get("id",""))
            items, valid=decode_items(m,props,types)
            count+=int(bool(items))
            expiry,created=stamp(m.get("expireTime")),stamp(m.get("createTime"))
            lines=[[name, "× "+(str(n) if n else "数量未知")] for _,n,name,_ in items]
            error=""
            if not items:
                error="无可识别附件。此处不会删除普通邮件。"
            elif not valid:
                error="附件名称或数量不完整，请在游戏内核对。"
            elif not re.fullmatch(r"[A-Za-z0-9_|-]{1,40}",mid) or ids[mid]!=1 or not m.get("id"):
                error="邮件标识缺失或重复，请刷新。"
            elif not expiry or expiry<=max(now,int(time.time()*1000)):
                error="邮件已过期或到期时间不明。"
            elif any(not pid and number(self.user.get(code,self.info.get(code))) is None for code,_,_,pid in items):
                error="附件对应的余额未返回，无法核对。"
            elif not all(not pid or space_for(self.info, props,pid) for _,_,_,pid in items):
                error="背包空间不足或容量不明，请先在游戏内检查。"
            title = text(m.get("title")) or "无标题邮件"
            sub = text(m.get("sender"),30) or "发件人未标明"
            group = "有附件" if items else "无附件"
            tag = "已过期" if expiry and expiry<=now else (f"{len(items)} 项附件" if items else "通知")
            row=self.row(title,group,sub,tag,lines,error,
                         "发出 "+date_text(created)+"　到期 "+date_text(expiry))
            self.offer(row, "领取附件并删除此信", "仅这一封，删除后无法恢复。",dict(
                mid=mid,items=items,expiry=expiry),checks=[created,m.get("type"),m.get("status")])
        self.data["cut"]=len(mails)>300
        self.fact("收件箱",f"{len(mails)} 封")
        self.fact("有附件",f"{count} 封")
        self.data["summary"]=f"收件箱共 {len(mails)} 封邮件"

    def wash(self,quotas,lists):
        settings=self.info.get("everyDaySetting")
        protected=(self.user.get("secondPassword") or {}).get("havePwd")
        self.data["needs_secondary"]=protected not in (None,False,0,"0")
        if not isinstance(settings,dict):
            raise ValueError("wash counters missing")
        active=0
        ids=Counter(str(row.get("entityId","")) for rows in lists.values() for row in rows)
        for key,label in wd.SYSTEMS.items():
            quota=quotas[key]
            total,used,left=[number(quota[x]) for x in ("freeTotal","freeUsed","freeLeft")]
            field=quota["usedField"]
            raw=settings.get(field)
            valid=(None not in (total,used,left) and used<=total and total-used==left
                   and (field not in settings or number(raw)==used))
            if valid:
                active+=left
            self.fact(label.replace("洗练",""),f"剩 {left} / {total}" if valid else "额度未知")
            for idx,obj in enumerate(lists[key]):
                if len(self.data['items'])>=500:
                    self.data['cut']=True
                    break
                eid=obj.get("entityId")
                location=text(obj.get("location") or obj.get("pos"),42)
                if key=="magic":
                    location="已装备" if obj.get("equipped") else "背包"
                values=attrs(obj)
                lines=[[name,value] for name,value in values.items()]
                if number(obj.get("fightPower")) is not None:
                    lines.append(["当前战力",str(obj["fightPower"])])
                bad=""
                if not valid or not left or number((self.info.get("vip") or {}).get("level")) is None:
                    bad="当前没有可确认的免费次数。"
                elif self.data["needs_secondary"] and not getattr(self,"accept_secondary",False):
                    bad="请先在「游戏与配置」启用二级密码，再刷新。"
                elif not isinstance(eid,(str,int)) or isinstance(eid,bool) or not eid or ids[str(eid)]!=1:
                    bad="无法唯一确认目标。"
                elif obj.get("lock") not in (None,False,0,"0"):
                    bad="目标存在锁定标记，请在游戏内核对。"
                elif not values:
                    bad="没有可供比较的当前属性，不进行洗练。"
                hint=("法宝免费洗练直接替换原属性，无法撤销。" if key=="magic" else
                      "羽毛可能直接替换，能否保留由服务器决定。" if key=="feather" else
                      "先查看新旧属性，再选择保留或替换。")
                sub=f"{location or '未标位置'} · {label} #{idx+1}"
                row=self.row(text(obj.get("name")) or label,label[:-2],sub,
                             f"剩 {left} 次" if valid else "待核对",lines,bad,hint)
                if wd.can_lock(key):
                    attrs_to_lock=obj.get("lockable") or obj.get("attributes") or []
                    if not isinstance(attrs_to_lock,list):
                        attrs_to_lock=str(attrs_to_lock).split(";")
                    row["lockable"]=list(dict.fromkeys(x for x in attrs_to_lock if isinstance(x,str) and x.strip()))
                self.offer(row,"免费洗练 1 次",hint,dict(system=key,eid=eid,old=values,lockable=row.get("lockable",[]),
                           field=field,used=used,total=total),checks=[obj.get("id"),obj.get("part"),
                           obj.get("quality"),obj.get("level"),obj.get("washNum"),obj.get("attributeValues")])
        total_objects=len(self.data["items"])
        mats=[[text(m["name"]),f"持有 {m['count']}"] for m in wd.materials(self.info).values() if m["count"]>0]
        if mats and total_objects<500:
            self.row("洗练材料","材料","当前存档背包",f"{len(mats)} 种",mats,"此处仅盘点，不会使用这些材料。")
        self.data["summary"]=f"今日免费洗练剩 {active} 次 · 可洗对象 {total_objects} 个"

    def alchemy(self,recipes,props):
        level=number((self.info.get("compose") or {}).get("level"))
        if level is None:
            raise ValueError("missing furnace")
        ordered=sorted(recipes.values(), key=lambda r:(int(r["composeLevel"]),int(r.get("order",0)),int(r["id"])))
        for recipe in ordered:
            required=int(recipe["composeLevel"])
            if required>level:
                continue
            if len(self.data["items"])>=400:
                self.data["cut"]=True
                break
            pid=number(recipe.get("targetId"))
            needs=stove.materials(recipe)
            lines=[]
            counts=[]
            enough=bool(needs)
            unlocked=True
            for mat,need in needs:
                have=bag.quantity(self.info,"bag",mat)
                ok=have>=need>0
                values=f"持有 {have} / 需 {need}"+(f" · 缺 {need-have}" if have<need else "")
                lines.append([text(props.get(str(mat),{}).get("name")) or "未知材料",values])
                counts.append([mat,need,have])
                enough=enough and ok
                unlocked=unlocked and str(mat) in props and safe_to_use(self.info,mat)
            stage=int(recipe.get("dungeonId", -1))
            cleared=stage==-1 or (number(((self.info.get("dungeon") or {}).get(str(stage)) or {}).get("passNum")) or 0)>0
            rate=recipe.get("succRate")
            error=""
            if not cleared:
                error=f"未核实前置关卡 {stage} 已通关。"
            elif recipe.get("consume_type")!="item" or recipe.get("targetType")!="item" or not pid or str(pid) not in props or recipe.get("roleConditions",0)!=0:
                error="仅支持普通道具配方，装备和特殊配方请在游戏内处理。"
            elif rate!=1 or recipe.get("specialRate",0)!=0:
                error="含概率或特殊产出，此处仅展示，不自动炼制。"
            elif not enough:
                error="背包材料不足，不会自动补买或置换。"
            elif not unlocked or len(set(m for m,_ in needs))!=len(needs) or pid in {m for m,_ in needs}:
                error="有材料锁定或配方无法核对。"
            elif not space_for(self.info,props,pid):
                error="请检查目标物品的背包容量。"
            chance=(f"{100*rate:g}%" if type(rate) in (float,int) and 0<=rate<=1 else "未知")
            name=text(recipe.get("name")) or "未命名丹方"
            row=self.row(name,text(recipe.get("labelName")) or "其他",f"炉境 {required} 重 · 成功率 {chance}",
                         "可炼" if not error else ("缺材料" if not enough else "仅查看"),lines,error,
                         "仅炼制一次，消耗清单中的背包材料，不购买或自动置换。")
            self.offer(row,"炼制 1 次","只提交当前配方。",dict(
                recipe=int(recipe["id"]),mats=counts,target=pid,before=bag.quantity(self.info,"bag",pid)),
                checks=[level,recipe])
        self.data["items"].sort(key=lambda r:not r["offers"])
        n=sum(bool(r["offers"]) for r in self.data["items"])
        self.data["summary"]=f"炼丹炉 {level} 重 · 可炼 {n} 种"
        self.fact("当前炉境",f"{level} 重")
        exp=number(self.info["compose"].get("exp"))
        if exp is not None:
            self.fact("炉经验",exp)
        self.fact("配方",len(self.data["items"]))
        self.fact("可炼",n)

    def exchange(self,config,props):
        stock=0
        for source in sorted(config.values(),key=lambda x:(int(x["type"]),-int(x["level"]))):
            sid=int(source["id"])
            count=bag.quantity(self.info,"bag",sid)
            targets=swap.targets(sid,config)
            if count<1 or not targets or source["type"] not in swap.KINDS:
                continue
            if len(self.data["items"])>=300:
                self.data["cut"]=True
                break
            stock+=count
            spirit=number(self.info.get("spirit"))
            error=""
            if spirit is None:
                error="灵魂余额未返回，无法核对。"
            elif not safe_to_use(self.info,sid):
                error="原材料有锁定标记。"
            row=self.row(text(source["name"]),swap.KINDS[source["type"]],f"材料等级 {source['level']}",
                         f"持有 {count}",[["背包持有",str(count)],["置换比例","同组高换低 · 1 : 1"]],error,
                         "不支持反向兑换。只使用当前存档背包材料，不动仓库。")
            for target in reversed(targets):
                tid=int(target["id"])
                if (target["type"]!=source["type"] or int(target["level"])>=int(source["level"]) or
                        not space_for(self.info,props,tid)):
                    continue
                before=bag.quantity(self.info,"bag",tid)
                self.offer(row,text(target["name"]),f"等级 {target['level']} · 已有 {before} 件",
                           dict(source=sid,target=tid,before=count,other=before,spirit=spirit),
                           min(count,9999),[source["level"],target["level"],source["type"]])
            if not row["offers"] and not row["blocked"]:
                row["blocked"]="没有可确认背包容量的低阶目标。"
        self.data["summary"]=f"背包可核对的高阶材料 {len(self.data['items'])} 种"
        self.fact("原料种类",len(self.data["items"]))
        self.fact("库存总量",f"{stock} 件")
        self.fact("可选组合",len(self.data["options"]))
        if self.balances[0] is not None:
            self.fact("点券",self.balances[0])
        if number(self.info.get("spirit")) is not None:
            self.fact("灵魂",self.info["spirit"])

    def build(self,flow):
        if self.kind=="mail_list":
            self.inbox(mail_list(flow),stove.table("Prop"),stove.table("ObjectType"))
        elif self.kind=="wash_free":
            self.wash(*wash_catalog(self.info))
        elif self.kind=="stove_recipes":
            self.alchemy(stove.table("Compose"),stove.table("Prop"))
        elif self.kind=="material_exchange":
            self.exchange(swap.catalog(),stove.table("Prop"))
        return self


def read(flow,info,scope,kind,accept_secondary=False):
    snap=Snapshot(kind,scope,info,wallet(flow))
    snap.accept_secondary=accept_secondary
    return snap.build(flow)
