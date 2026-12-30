"""所有游戏连接共用的场景拾取过滤；直接发放的奖励不能选择拒收。"""
import sys
import os
_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _root not in sys.path:
    sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path


# 原有的基础垃圾黑名单（萝卜/蟠桃/蓝瓶/蓝壶）
IGNORE_IDS = {'101014001', '101014002', '101014003', '101014004'}

def _config_module():
    """优先读已加载的 daily_auto（它已按绝对路径加载 gui_config）；
    以 `python daily_auto.py` 方式运行时模块名是 __main__，也要兼容。"""
    for name in ('daily_auto', '__main__'):
        module = sys.modules.get(name)
        if module is not None and hasattr(module, 'PICKUP_SUPPLIES'):
            return module
    return None


def get_config_attr(name, default=False):
    module = _config_module()
    if module is None:
        return default
    return bool(getattr(module, name, default))

_activity_keeper = None


def _keeps_activity_drop(drop):
    """活动怪掉的东西不受「精英关只捡强化石」限制。

    判据由活动域自己给（本期产物 id 或本期活动怪号段）；读不到活动模块时按普通掉落处理。
    """
    global _activity_keeper
    if _activity_keeper is None:
        try:
            from activity_monster_config import keep_in_elite
        except ImportError:
            keep_in_elite = False
        _activity_keeper = keep_in_elite
    return bool(_activity_keeper) and _activity_keeper(drop)


def excluded(flow, drop):
    if not isinstance(drop, dict) or drop.get('type') != 'item':
        return False
        
    item_id = str(drop.get('subType'))
    
    if item_id in IGNORE_IDS:
        return True
        
    if get_config_attr('ONLY_STONE_ELITE', False) and getattr(flow, 'is_elite', False):
        if not item_id.startswith('101005') and not _keeps_activity_drop(drop):
            return True 
            
    return False

def before(flow, route, data):
    if get_config_attr('PICKUP_SUPPLIES', False) and not getattr(flow, 'is_elite', False):
        return None

    drop = None
    if route == 'scene.copyHandler.syncDropInfo':
        scene = getattr(flow, '_supply_scene', None)
        if scene and 'index' in data and 'key' in data:
            client, server, drops = scene
            index = (int(data['index']) ^ (server ^ client)) - (int(data['key']) ^ client)
            drop = next((d for i, d in enumerate(drops)
                         if int(d.get('dropIndex', i)) == index), None)
    elif route == 'scene.copyHandler.getDungeonTreasureReward':
        drops = getattr(flow, '_supply_chest', [])
        index = int(data.get('i', -1))
        drop = next((d for i, d in enumerate(drops)
                     if int(d.get('dropIndex', i)) == index), None)
                     
    if excluded(flow, drop):
        item_id = str(drop.get('subType'))
        count = int(drop.get('count', 0))
        
        # 👇 核心修改：不打印，而是记录到 flow 的暂存字典里
        if item_id not in IGNORE_IDS:
            if not hasattr(flow, '_filtered_drops'):
                flow._filtered_drops = {}
            flow._filtered_drops[item_id] = flow._filtered_drops.get(item_id, 0) + count
        
        return {'code': 200, 'give': [], 'filtered': True}
    return None

def after(flow, route, data, reply):
    if not isinstance(reply, dict) or reply.get('code') != 200:
        return
    if 'drops' in reply and 'rnd' in reply and 'rnd' in data:
        flow._supply_scene = (int(data['rnd']), int(reply['rnd']), reply.get('drops') or [])
    if route == 'scene.copyHandler.getDungeonTreasureDrop':
        flow._supply_chest = reply.get('drop') or []
        
    # 👇 核心修改：当一局打完(finishSingleCopy)或重新进存档(entry)时，统一打印并清空
    if route.endswith('finishSingleCopy') or route.endswith('entry'):
        flow._supply_scene = None
        flow._supply_chest = []
        
        # 打印本局拦截汇总
        if hasattr(flow, '_filtered_drops') and flow._filtered_drops:
            # 将字典格式化变成：101006012×2、101004004×1 这样的字符串
            items_str = "、".join([f"{iid}×{cnt}" for iid, cnt in flow._filtered_drops.items()])
            print('[精英拾取过滤] 本局跳过: ' + items_str, flush=True)
            flow._filtered_drops.clear() # 清空桶，为下一次副本做准备