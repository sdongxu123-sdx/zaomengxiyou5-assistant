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
    'RUN_ELITE_FREE': [
        ('pickup_seconds','拾取前等待（秒）',25,1,'lanyue_elite_runner','CARD_DELAY'),
        ('round_ms','两轮间隔（毫秒）',1200,1200,'lanyue_elite_runner','ROUND_DELAY'),
        ('settle_extra_seconds','结算前额外等待（秒）',0,0,'lanyue_elite_runner','SETTLE_EXTRA_DELAY')],
    'RUN_ADVANCED_ELITE': [
        ('round_ms','两轮间隔（毫秒）',1200,1200,'lanyue_advanced_elite_runner','ROUND_DELAY'),
        ('settle_extra_seconds','结算前额外等待（秒）',0,0,'lanyue_advanced_elite_runner','SETTLE_EXTRA_DELAY')],
    'RUN_CLOUD_LADDER': [('roll_ms','掷骰间隔（毫秒）',1200,1000,'lanyue_cloud_ladder_runner','ROLL_DELAY')],
}
# Existing protocol and readback waits retain their original minimum.
# New controls are bound per task/mode and never change results or attempt limits.
TIMINGS['RUN_NIGHTMARE_FREE'].append(('round_ms','两轮间隔（毫秒）',1200,1200,'lanyue_nightmare_runner','ROUND_DELAY'))
TIMINGS['RUN_PET_TOWER'].append(('round_ms','关卡之间间隔（毫秒）',1200,1200,'lanyue_pet_tower_runner','POST_DELAY'))
TIMINGS['RUN_BEAST_INVASION'].append(('round_ms','两场间隔（毫秒）',1200,1200,'lanyue_beast_runner','ROUND_DELAY'))
TIMINGS.update({
    'RUN_HALO_SOLO': [('round_seconds','两局间隔（秒）',2,2,'lanyue_halo_runner','ROUND_DELAY')],
    'RUN_SKY': [
        ('pickup_ms','物品拾取间隔（毫秒）',1200,1200,'lanyue_sky_tree_runner','PICKUP_DELAY'),
        ('round_ms','两场间隔（毫秒）',1200,1200,'lanyue_sky_tree_runner','ROUND_DELAY')],
    'RUN_DEMON_TOWER2': [
        ('pickup_ms','奖励拾取间隔（毫秒）',1200,1200,'lanyue_weekly_pve_runner','TOWER_PICKUP_DELAY'),
        ('battle_wait_ms','每场结算后等待（毫秒）',1200,1200,'lanyue_weekly_pve_runner','TOWER_BATTLE_DELAY')],
    'RUN_MANHUANG': [
        ('pickup_ms','宝箱拾取间隔（毫秒）',1200,1200,'lanyue_weekly_pve_runner','MANHUANG_PICKUP_DELAY'),
        ('round_ms','两轮间隔（毫秒）',1200,1200,'lanyue_weekly_pve_runner','MANHUANG_ROUND_DELAY')],
    'RUN_ACT_GM': [
        ('pickup_ms','物品拾取间隔（毫秒）',1200,1200,'lanyue_gm_activity_runner','PICKUP_DELAY'),
        ('round_ms','两场间隔（毫秒）',1200,1200,'lanyue_gm_activity_runner','ROUND_DELAY')],
    'RUN_NIGHTMARE_SKY': [
        ('pickup_wait_seconds','专用宝箱拾取前等待（秒）',25,25,'nightmare_sky','PICKUP_WAIT'),
        ('pickup_interval_seconds','宝箱拾取间隔（秒）',1,1,'nightmare_sky','PICKUP_INTERVAL')],
    'RUN_PET_PVE_DAILY': [
        ('round_seconds','挑战回合间隔（秒）',3,3,'pet_pve_daily','ROUND_DELAY'),
        ('sweep_round_seconds','扫荡回合间隔（秒）',2,2,'new_sweep','PET_ROUND_DELAY')],
})
for key, boss in (
    ('RUN_ACT_XBAILONG','xbailong'), ('RUN_ACT_XBAJIE','xbajie'), ('RUN_ACT_XTANG','xtang'),
    ('RUN_ACT_XLONG','xlong'), ('RUN_ACT_XWUKONG','xwukong'), ('RUN_ACT_XYAOYAO','xyaoyao'),
    ('RUN_ACT_XYANGJIAN','xyangjian'), ('RUN_ACT_XSHASENG','xshaseng'), ('RUN_ACT_DRAGON','dragon'),
    ('RUN_ACT_FIGHT_GM','fightgm'), ('RUN_ACT_CHRISTMAS','christmas'),
):
    TIMINGS[key] = [
        ('pickup_ms','物品拾取间隔（毫秒）',1200,1200,'lanyue_mirror_boss_runner',boss+'.pickup_wait'),
        ('round_ms','两场间隔（毫秒）',1200,1200,'lanyue_mirror_boss_runner',boss+'.round_wait')]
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
                target.KINDS[kind][name] = value / 1000 if ms else value
            else:
                if not hasattr(target, attr):
                    raise ValueError(label+'不适用于当前版本')
                setattr(target, attr, value / 1000 if ms else value)
