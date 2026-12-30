"""Pure validated preference policy shared by catalog and free dispatch worker."""
import re

REWARDS = {"1级宝石盒":"101098001", "幻之精华":"101035002", "妖元":"101035001",
           "天清气":"101042005", "地浊气":"101042006", "土灵参":"101042001",
           "火灵参":"101042002", "风灵参":"101042003", "水灵参":"101042004"}
MODES = ("default", "top", "fill", "any")
SCOPES = ("all", "1", "2", "3")

def normalize(value=None):
    if value is None:
        value = {"mode":"default", "groups":[[],[],[]], "fallback":False, "scope":"all"}
    if not isinstance(value,dict) or set(value) != {"mode","groups","fallback","scope"}:
        raise ValueError("幻兽派遣奖励偏好无效")
    mode,groups,fallback,scope = (value[k] for k in ("mode","groups","fallback","scope"))
    if mode not in MODES or scope not in SCOPES or type(fallback) is not bool:
        raise ValueError("幻兽派遣策略或档位无效")
    if not isinstance(groups,list) or len(groups)!=3 or any(not isinstance(g,list) for g in groups):
        raise ValueError("奖励偏好须为三个档位")
    names=[name for group in groups for name in group]
    if any(not isinstance(name,str) or name not in REWARDS for name in names) or len(set(names))!=len(names):
        raise ValueError("奖励名称无效或重复；每种奖励只能填写一次")
    if mode!="default" and not names:
        raise ValueError("启用奖励偏好后至少填写一种奖励")
    if mode=="default":groups=[[],[],[]];fallback=False
    return {"mode":mode,"groups":[list(g) for g in groups],"fallback":fallback,"scope":scope}

def from_options(options):
    mode=options.get("reward_mode","default")
    groups=[]
    for i in range(1,4):
        raw=options.get("reward_tier_"+str(i),"幻之精华" if i==1 else "")
        if not isinstance(raw,str) or len(raw)>100:
            raise ValueError("幻兽奖励偏好文本无效")
        groups.append([x for x in re.split(r"[\s,，、;；]+",raw.strip()) if x] if mode!="default" else [])
    return normalize({"mode":mode,"groups":groups,"fallback":options.get("reward_fallback",False),
                      "scope":options.get("dispatch_scope","all")})

def rank(rewards, preferences):
    matches=[(tier,index) for tier,group in enumerate(preferences["groups"])
             for index,name in enumerate(group) if REWARDS[name] in rewards]
    return min(matches) if matches else None

def positions(preferences):
    return (0,1,2) if preferences["scope"]=="all" else (int(preferences["scope"])-1,)
