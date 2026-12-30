# -*- coding: utf-8 -*-
"""任务适配器注册表。"""
from . import arena, gameplay, teacher_trial

ADAPTERS = {
    "teacher_trial": teacher_trial,
    "arena_signup": arena,
    "pet_arena_signup": arena,
    "arena_battle": arena,
    "pet_arena_battle": arena,
    "arena_reward": arena,
    "pet_arena_reward": arena,
    "union_devote": gameplay,
    "union_boss": gameplay,
    "world_boss": gameplay,
    "tongtian_rob": gameplay,
    "tongtian_escort": gameplay,
    "star_maze": gameplay,
    "doushen": gameplay,
    "pet_riot": gameplay,
    "pet_pve": gameplay,
    "brawl_shop": gameplay,
}
