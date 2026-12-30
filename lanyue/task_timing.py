# Static bindings only. Each run has its own bridge subprocess.
# task: (field, title, default seconds, minimum, module, attribute)
TIMINGS = {
    'RUN_STAR_MAZE': [
        ('layer_limit','换层冷却最多等（秒）',180,0,'star_maze','MAX_LAYER_WAIT'),
        ('layer_buffer','换层冷却后额外等待（秒）',2,0,'star_maze','LAYER_BUFFER'),
        ('step_seconds','移动间隔（秒）',1,1,'star_maze','SLEEP')],
    'RUN_FREE_MAZE': [
        ('settle_seconds','结算前等待（秒）',30,1,'lanyue_free_maze_runner','WAIT'),
        ('round_seconds','两局间隔（秒）',5,1,'lanyue_free_maze_runner','GAP')],
    'RUN_PET_TOWER': [('settle_seconds','结算前等待（秒）',2,1,'lanyue_pet_tower_runner','SETTLE_DELAY')],
    'RUN_BEAST_INVASION': [('pickup_seconds','拾取后等待（秒）',5,5,'lanyue_beast_runner','PICKUP_WAIT')],
    'RUN_NIGHTMARE_FREE': [('settle_seconds','结算前等待（秒）',25,1,'lanyue_nightmare_runner','SETTLE_DELAY')],
    'RUN_ELITE_STONE': [('settle_seconds','结算前等待（秒）',25,1,'lanyue_elite_stone_runner','SETTLE_DELAY')],
    'RUN_ELITE_FREE': [('pickup_seconds','拾取前等待（秒）',25,1,'lanyue_elite_runner','CARD_DELAY')],
    'RUN_CLOUD_LADDER': [('roll_ms','掷骰间隔（毫秒）',1200,1000,'lanyue_cloud_ladder_runner','ROLL_DELAY')],
}
for key, kind, battle, gap in [('RUN_ARENA','arena',22,22),('RUN_PET_ARENA','petArena',2,8)]:
    TIMINGS[key] = [('battle_seconds','战斗等待（秒）',battle,1,'lanyue_arena_battle_runner',kind+'.battle_wait'),
                    ('round_seconds','两场间隔（秒）',gap,1,'lanyue_arena_battle_runner',kind+'.round_wait')]


def apply_timings(keys, options):
    from importlib import import_module
    for task in keys:
        values = (options or {}).get(task) or {}
        for field, label, default, minimum, module, attr in TIMINGS.get(task, ()):
            value = values.get(field, default)
            ms = field.endswith('_ms')
            if type(value) is not int or not minimum <= value <= (60000 if ms else 600):
                raise ValueError(label+'超出范围')
            if value == default:
                continue
            target = import_module(module)
            if '.' in attr:
                kind, name = attr.split('.')
                target.KINDS[kind][name] = value
            else:
                if not hasattr(target, attr):
                    raise ValueError(label+'不适用于当前版本')
                setattr(target, attr, value / 1000 if ms else value)
