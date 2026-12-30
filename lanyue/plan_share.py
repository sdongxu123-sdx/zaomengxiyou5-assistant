"""Portable daily-plan codes: only validated task choices, never local identity."""
import base64
import binascii
import hashlib
import hmac
import json
import re

from .catalog import TASKS, default_options, normalize_options, task_view

PREFIX = "LANYUE1"
MAX_CODE = 48000
PORTABLE_TYPES = frozenset(("choice", "select", "number", "toggle", "multi"))
# This free-text field is actually a documented official stage/count list.
# All other free text is local-only, even if a task does not have known secrets.
STAGE_LIST = ("RUN_ELITE_FREE", "sweep_list")
PRIVATE_MODES = {
    "RUN_FUN_CARD_CAVE": ("mode", "recommend"),
    "RUN_FAIRY_REWARD": ("reward_mode", "default"),
}

def _schema(key):
    return {o["key"]: o for o in task_view(key)["options"]}

def _public_field(key, field, spec):
    return spec["type"] in PORTABLE_TYPES or (key,field)==STAGE_LIST

def _safe_list(value):
    if not isinstance(value,str) or len(value)>2000:
        raise ValueError("逐关清单格式无效。")
    if not value.strip():
        return ""
    parts=re.split(r"[,，;；\r\n]+", value.strip())
    out=[]
    for part in parts:
        m=re.fullmatch(r"([0-9]{5})[ \t]*[:：][ \t]*([0-9]{1,3})", part.strip())
        if m is None or int(m[2])<=0:
            raise ValueError("逐关清单仅支持关卡编号和次数。")
        out.append(f"{int(m[1])}:{int(m[2])}")
    return ",".join(out)

def _portable_options(key, value, *, strict):
    if not isinstance(value,dict):
        raise ValueError("任务设置格式无效。")
    schema=_schema(key)
    if strict:
        if not all(field in schema and _public_field(key,field,schema[field]) for field in value):
            raise ValueError("分享码含本机专用或未知选项，未导入。")
        if key in PRIVATE_MODES:
            field, default=PRIVATE_MODES[key]
            if value.get(field,default)!=default:
                raise ValueError("分享码含需本机重新配置的选项，未导入。")
    data={field:val for field,val in value.items() if field in schema and _public_field(key,field,schema[field])}
    if key in PRIVATE_MODES:
        field,default=PRIVATE_MODES[key]
        data[field]=default
    if (key,"sweep_list")==STAGE_LIST and "sweep_list" in data:
        data["sweep_list"]=_safe_list(data["sweep_list"])
    normalized=normalize_options(key,data)
    portable={field:val for field,val in normalized.items() if _public_field(key,field,schema[field])}
    if strict and any(portable.get(field)!=val for field,val in data.items()):
        raise ValueError("分享码含已不适用的设置，未导入。")
    return portable

def export_plan(plan, options, allowed):
    if not isinstance(plan,list) or not isinstance(options,dict):
        raise ValueError("该方案格式无效。")
    selected=[]
    settings={}
    review=[]
    for key in plan:
        if key not in allowed or key not in TASKS:
            continue
        if key not in selected:
            selected.append(key)
    for key in sorted(set(selected)|set(options)):
        if key not in allowed or key not in TASKS:
            continue
        original=options.get(key,default_options(key))
        if not isinstance(original,dict):
            raise ValueError("方案任务设置无效。")
        schema=_schema(key)
        local_only=any(field in schema and not _public_field(key,field,schema[field])
                       and val!=schema[field]["default"] for field,val in original.items())
        if key in PRIVATE_MODES:
            field,default=PRIVATE_MODES[key]
            local_only=local_only or original.get(field,default)!=default
        portable=_portable_options(key,original,strict=False)
        defaults=_portable_options(key,default_options(key),strict=False)
        if key=="RUN_REBIRTH_TRIAL" and key in selected and portable.get("mode")!="claim_only" and not portable.get("target_layer"):
            local_only=True
        if local_only:
            # Never run a changed target/strategy just because a local-only
            # field was excluded; require the importer to explicitly select it.
            review.append(key)
            if key in selected:
                selected.remove(key)
        if portable!=defaults or key in selected:
            settings[key]=portable
    payload={"v":1,"plan":selected,"options":settings,"review":review}
    raw=json.dumps(payload,ensure_ascii=True,separators=(",",":"),sort_keys=True).encode("ascii")
    b64=base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    result=PREFIX+"."+b64+"."+hashlib.sha256(raw).hexdigest()[:16]
    if len(result)>MAX_CODE:
        raise ValueError("方案分享码过长，未生成。")
    return {"code":result,"review":review,"count":len(selected)}

def _unique_pairs(pairs):
    out={}
    for key,value in pairs:
        if key in out:
            raise ValueError("分享码含重复字段。")
        out[key]=value
    return out

def import_plan(code, allowed):
    if not isinstance(code,str):
        raise ValueError("请输入分享码。")
    code=code.strip()
    if len(code)>MAX_CODE:
        raise ValueError("分享码过长。")
    match=re.fullmatch(r"LANYUE1\.([A-Za-z0-9_-]+)\.([0-9a-f]{16})",code)
    if match is None:
        raise ValueError("分享码格式不正确。")
    try:
        b64=match[1]
        raw=base64.b64decode(b64+"="*((-len(b64))%4),altchars=b"-_",validate=True)
        if not hmac.compare_digest(hashlib.sha256(raw).hexdigest()[:16],match[2]):
            raise ValueError("分享码校验失败，请复制完整内容。")
        payload=json.loads(raw.decode("utf-8"),object_pairs_hook=_unique_pairs)
        if not isinstance(payload,dict) or set(payload)!={"v","plan","options","review"} or type(payload["v"]) is not int or payload["v"]!=1:
            raise ValueError("分享码版本或字段不支持。")
        plan,options,review=payload["plan"],payload["options"],payload["review"]
        if not isinstance(plan,list) or not isinstance(options,dict) or not isinstance(review,list):
            raise ValueError("分享码任务格式无效。")
        for keys in (plan,review,list(options)):
            if (len(keys)>len(TASKS) or not all(isinstance(k,str) and k in allowed and k in TASKS for k in keys)
                    or len(keys)!=len(set(keys))):
                raise ValueError("分享码包含重复或当前版本不支持的任务。")
        if set(plan)&set(review):
            raise ValueError("本机专用任务不能在导入后自动勾选。")
        normalized={}
        for key in set(plan)|set(options):
            values=options.get(key,{})
            normalized[key]=normalize_options(key,_portable_options(key,values,strict=True))
        return {"plan":plan,"task_options":normalized,"review":review}
    except (UnicodeError,binascii.Error,RecursionError,TypeError,KeyError) as exc:
        raise ValueError("分享码格式或字段不正确。") from exc
