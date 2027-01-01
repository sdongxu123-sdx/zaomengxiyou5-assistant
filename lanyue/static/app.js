(() => {
  'use strict';

  // ───────────────────────────── Icons & static data ─────────────────────────────
  const PATHS = {
    today: '<rect x="5" y="4" width="14" height="17" rx="2.5"/><path d="M9 4V3h6v1M8.5 11l2.3 2.3 4.6-4.6"/>',
    history: '<path d="M3.5 12a8.5 8.5 0 1 0 2.6-6.1L3.5 8.3"/><path d="M3.5 3.5v4.8h4.8M12 7.5V12l3 2"/>',
    gift: '<rect x="3.5" y="8" width="17" height="4" rx="1"/><path d="M5 12v7.5h14V12M12 8v11.5"/><path d="M12 8H8.2a2.1 2.1 0 1 1 0-4.2C10.5 3.8 12 8 12 8Zm0 0h3.8a2.1 2.1 0 1 0 0-4.2C13.5 3.8 12 8 12 8Z"/>',
    ticket: '<path d="M3.5 7.5A1.5 1.5 0 0 1 5 6h14a1.5 1.5 0 0 1 1.5 1.5V9a3 3 0 0 0 0 6v1.5A1.5 1.5 0 0 1 19 18H5a1.5 1.5 0 0 1-1.5-1.5V15a3 3 0 0 0 0-6V7.5ZM9 9v1M9 12v1M9 15v1"/>',
    sprout: '<path d="M12 21v-8M12 13C12 8.5 8.5 6 4 6c0 4.5 3 7 8 7Zm0-1c0-4 3-7 8-7 0 4.2-3 7-8 7Z"/>',
    paw: '<circle cx="6.2" cy="10.5" r="1.8"/><circle cx="9.8" cy="6.4" r="1.9"/><circle cx="14.2" cy="6.4" r="1.9"/><circle cx="17.8" cy="10.5" r="1.8"/><path d="M7 17.3c0-2.8 2.3-4.8 5-4.8s5 2 5 4.8c0 2.1-1.7 3.2-3.4 2.6a5 5 0 0 0-3.2 0C8.7 20.5 7 19.4 7 17.3Z"/>',
    shield: '<path d="M12 3 4.5 6v5.4c0 4.6 3.1 7.8 7.5 9.6 4.4-1.8 7.5-5 7.5-9.6V6L12 3Z"/><path d="m9 12 2.1 2.1 4.2-4.4"/>',
    calendar: '<rect x="3.5" y="5" width="17" height="15.5" rx="2.5"/><path d="M7.5 3v4M16.5 3v4M3.5 10h17M8 14h.01M12 14h.01M16 14h.01M8 17.5h.01M12 17.5h.01"/>',
    crown: '<path d="m3.5 8 4.2 4L12 5l4.3 7 4.2-4-1.8 10.5H5.3L3.5 8Z"/><path d="M6 20h12"/>',
    swords: '<path d="m14.5 6.5 3-3 3 3-3 3M17.5 3.5l3 3M9.5 6.5l-3-3-3 3 3 3M6.5 3.5l-3 3M10 14l-6.5 6.5M14 14l6.5 6.5M8 12l4 4M16 12l-4 4"/>',
    skull: '<path d="M5 11a7 7 0 1 1 14 0c0 2.4-1.2 4-2.5 5v2.5h-9V16C6.2 15 5 13.4 5 11Z"/><circle cx="9" cy="11" r="1.2" fill="currentColor" stroke="none"/><circle cx="15" cy="11" r="1.2" fill="currentColor" stroke="none"/><path d="M10.5 15v3M13.5 15v3"/>',
    waves: '<path d="M3 8c2-2 4-2 6 0s4 2 6 0 4-2 6 0M3 13c2-2 4-2 6 0s4 2 6 0 4-2 6 0M3 18c2-2 4-2 6 0s4 2 6 0 4-2 6 0"/>',
    sailboat: '<path d="M4 15h16l-2.5 4.5h-11L4 15ZM12 3v12M12 5l6 8h-6V5ZM10 8 5 13h5V8Z"/>',
    map: '<path d="m3.5 6 5.5-2 6 2 5.5-2v14l-5.5 2-6-2-5.5 2V6ZM9 4v14M15 6v14"/>',
    flame: '<path d="M12 3c.8 3.6 4.2 5.2 5.6 8.5 2.1 5-1.7 9.5-5.6 9.5-4.2 0-7.5-3-6.7-7 .3-1.9 1.6-3.2 2.9-4.5.2 1.8.9 2.8 1.8 3.4.5-3.1 1.3-6.2 2-9.9Z"/><path d="M12 13c1.3 1.4 2.2 2.5 2.2 4a2.2 2.2 0 0 1-4.4 0c0-1.5.9-2.6 2.2-4Z"/>',
    swap: '<path d="M4 8h14M14 4l4 4-4 4M20 16H6M10 12l-4 4 4 4"/>',
    gamepad: '<path d="M7 8h10a4 4 0 0 1 3.8 5.2l-1 3.1a2 2 0 0 1-3.4.8L14.5 15h-5l-1.9 2.1a2 2 0 0 1-3.4-.8l-1-3.1A4 4 0 0 1 7 8Z"/><path d="M8 11v3M6.5 12.5h3M15.5 11.5h.01M17.5 13.5h.01"/>',
    wrench: '<path d="M14.5 6.5a4.5 4.5 0 0 0-6 6L3 18l3 3 5.5-5.5a4.5 4.5 0 0 0 6-6l-3 3-2.5-2.5 2.5-3.5Z"/>',
    sliders: '<path d="M4 7h8M16 7h4M4 17h3M15 17h5M14 5v4M12 15v4"/><circle cx="14" cy="7" r="2"/><circle cx="11" cy="17" r="2"/>',
    search: '<circle cx="10.8" cy="10.8" r="6.5"/><path d="m16 16 4.5 4.5"/>',
    chevronRight: '<path d="m9 5 7 7-7 7"/>',
    chevronDown: '<path d="m5 9 7 7 7-7"/>',
    chevronUp: '<path d="m5 15 7-7 7 7"/>',
    close: '<path d="M6 6l12 12M18 6 6 18"/>',
    check: '<path d="m5 12.5 4.5 4.5L19 6.8"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
    lock: '<rect x="5" y="10" width="14" height="10" rx="2.5"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/>',
    trash: '<path d="M4 7h16M9 7V4h6v3M6.5 7l1 13h9l1-13M10 11v5M14 11v5"/>',
    download: '<path d="M12 3v12M7.5 11l4.5 4.5 4.5-4.5M4 20h16"/>',
    list: '<path d="M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01"/>',
    layers: '<path d="m12 3 9 5-9 5-9-5 9-5ZM3.5 12 12 16.8 20.5 12M3.5 16 12 20.8 20.5 16"/>',
    gem: '<path d="m12 3 7 6-7 12L5 9l7-6ZM5 9h14M9.5 9 12 21M14.5 9 12 21M12 3 9.5 9M12 3l2.5 6"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.2 2"/>',
    book: '<path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v16H6.5A2.5 2.5 0 0 0 4 21.5v-16ZM4 19a2.5 2.5 0 0 1 2.5-2.5H20"/>',
    sparkles: '<path d="m12 3 1.7 4.8L18.5 9.5l-4.8 1.7L12 16l-1.7-4.8-4.8-1.7 4.8-1.7L12 3ZM19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8L19 15ZM5 14l.7 1.8 1.8.7-1.8.7L5 19l-.7-1.8-1.8-.7 1.8-.7L5 14Z"/>',
    folder: '<path d="M3.5 7A2.5 2.5 0 0 1 6 4.5h4l2 2.5h6A2.5 2.5 0 0 1 20.5 9.5v8A2.5 2.5 0 0 1 18 20H6a2.5 2.5 0 0 1-2.5-2.5v-10.5Z"/>',
    terminal: '<rect x="3" y="4.5" width="18" height="15" rx="2.5"/><path d="m7 9 3 3-3 3M12.5 15H17"/>',
    rotate: '<path d="M4 4v6h6M5 15a8 8 0 1 0 .8-8L4 10"/>',
    play: '<path d="M7 4.5v15l12.5-7.5L7 4.5Z" fill="currentColor" stroke="none"/>',
    stop: '<rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor" stroke="none"/>',
    user: '<circle cx="12" cy="8" r="3.6"/><path d="M4.5 20a7.5 7.5 0 0 1 15 0"/>',
    bolt: '<path d="m13.5 2.5-8 11h6l-1 8 8-11h-6l1-8Z"/>',
    circleCheck: '<circle cx="12" cy="12" r="9"/><path d="m8 12.2 2.7 2.7 5.3-5.5"/>',
    alert: '<path d="M12 3.5 2.8 19.5h18.4L12 3.5Z"/><path d="M12 9.5v4.5M12 17h.01"/>',
    target: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1.3" fill="currentColor" stroke="none"/>',
    minus: '<path d="M5 12h14"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    up: '<path d="m6 14 6-6 6 6"/>',
    down: '<path d="m6 10 6 6 6-6"/>',
    arrowRight: '<path d="M4 12h16M14 6l6 6-6 6"/>',
    mail: '<rect x="3.5" y="5.5" width="17" height="13" rx="2.5"/><path d="m4.5 7.5 7.5 5.5 7.5-5.5"/>',
  };

  function icon(name, size = 20, extra = '') {
    return `<svg class="ico ${extra}" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${PATHS[name] || PATHS.info}</svg>`;
  }

  // Game protocol and data-slot attributes remain zero-based (0..7).
  // Only what the player reads is shifted to save slots 1..8.
  function displaySlot(index) {
    return Number.isInteger(index) && index >= 0 && index <= 7 ? index + 1 : '—';
  }

  const TASK_ICONS = ['gift', 'ticket', 'sprout', 'shield', 'sparkles', 'crown'];
  const TASK_TONES = ['blue', 'sky', 'mint', 'indigo', 'violet', 'amber'];

  // Sub-branches inside each original task page. This keeps a 31-switch page
  // readable without hiding any of the original switches.
  const SUBSECTIONS = {
    'daily-1': [
      { id: 'daily', label: '福利与日常', keys: ['RUN_FLUSHOU', 'RUN_WEEKEND_BUFF', 'RUN_WEEKEND_ONLINE', 'RUN_DEVOTE', 'RUN_SHANFA_LIKE', 'RUN_MYSTERY_SHOP', 'RUN_STOVE', 'RUN_ACCEPT_DAILY_TASKS'] },
      { id: 'arena', label: '竞技与迷宫', keys: ['RUN_ARENA', 'RUN_PET_ARENA', 'RUN_FREE_MAZE'] },
      { id: 'master', label: '师徒日常', keys: ['RUN_APPRENTICE_LEARN', 'RUN_APPRENTICE_TEACH'] },
    ],
    'growth-tasks': [
      { id: 'newbie', label: '新手与登录', keys: ['RUN_GROWTH_BUFF', 'RUN_LANDING_NEW', 'RUN_LANDING_LEGACY', 'RUN_NOVICE_GIFT', 'RUN_NOVICE_CHECK', 'RUN_WHITE_DRAGON'] },
      { id: 'fashion', label: '永久时装', keys: ['RUN_PERMANENT_FASHION', 'RUN_FASHION_SIGNIN', 'RUN_FASHION_ONLINE', 'RUN_FASHION_SHOP'] },
      { id: 'challenge', label: '成长挑战 · 接取与通关', keys: ['RUN_GROWTH_ACCEPTALL', 'RUN_GROWTH_ACCEPT', 'RUN_GROWTH_FREE', 'RUN_GROWTH_DUNGEON', 'RUN_GROWTH_MANHUANG', 'RUN_GROWTH_HALO', 'RUN_GROWTH_DAN'] },
      { id: 'reward', label: '成长挑战 · 领奖与特权', keys: ['RUN_GROWTH_POINT', 'RUN_GROWTH_CLAIM_ONLY', 'RUN_GROWTH_BUY_VIP'] },
    ],
    'daily-dungeons': [
      { id: 'regular', label: '常规日常', keys: ['RUN_FOREST', 'RUN_NINE_TOWER', 'RUN_TEN', 'RUN_SKY', 'RUN_WANXIANG'] },
      { id: 'advanced', label: '精英与噩梦', keys: ['RUN_ELITE_FREE', 'RUN_NIGHTMARE_FREE', 'RUN_ELITE', 'RUN_ELITE_STONE', 'RUN_DEMON_TOWER'] },
      { id: 'pets', label: '灵宠试炼', keys: ['RUN_PET_TOWER', 'RUN_PET_PVE_FIRST', 'RUN_PET_PVE_DAILY'] },
    ],
    'limited-events': [
      { id: 'festival', label: '节日签到与礼包', keys: ['RUN_JIN_QIU', 'RUN_MID_AUTUMN', 'RUN_THANKSGIVING_LOGIN', 'RUN_CELEBRATION', 'RUN_CELEBRATION_ONLINE', 'RUN_CLIMB_HIGH'] },
      { id: 'treasure', label: '抽奖与寻宝', keys: ['RUN_CLOUD_LADDER', 'RUN_DOG_CARD', 'RUN_WISH_POOL_REWARD', 'RUN_WISH_POOL_RANDOM', 'RUN_XUANTA_EVENT', 'RUN_DRAGON_TREASURE_TASKS', 'RUN_RELIC_TREASURE'] },
      { id: 'timed', label: '限时挑战', keys: ['RUN_ANCIENT_FORMULA', 'RUN_BEAST_INVASION', 'RUN_ACT_GM', 'RUN_TURKEY_BOUNTY', 'RUN_MAGIC_RABBIT', 'RUN_MAGIC_CRYSTAL'] },
      { id: 'evil', label: '邪角色挑战', keys: ['RUN_ACT_XINGTIAN', 'RUN_ACT_MONKIAN', 'RUN_ACT_DRAGON', 'RUN_ACT_FIGHT_GM', 'RUN_ACT_XWUKONG', 'RUN_ACT_XYAOYAO', 'RUN_ACT_XTANG', 'RUN_ACT_XLONG', 'RUN_ACT_XYANGJIAN', 'RUN_ACT_XBAJIE', 'RUN_ACT_XSHASENG', 'RUN_ACT_XBAILONG'] },
    ],
    'weekly': [
      { id: 'arena', label: '竞技报名与对战', keys: ['RUN_ARENA', 'RUN_PET_ARENA', 'RUN_ARENA_SIGNUP', 'RUN_PET_ARENA_SIGNUP', 'RUN_ARENA_REWARD', 'RUN_PET_ARENA_REWARD'] },
      { id: 'dungeons', label: '周常副本', keys: ['RUN_MANHUANG', 'RUN_HALO', 'RUN_DEMON_TOWER2', 'RUN_STAR_MAZE', 'RUN_NIGHTMARE_SKY'] },
    ],
  };
  // Keep the original page branches mutually exhaustive even if a future
  // catalog update adds a switch. Unknown keys fall into an "其他" chip.
  const SUBSECTION_LABELS = {
    'daily-2': [{ id: 'benefits', label: '每日领取', keys: ['RUN_VIP_GIFT', 'RUN_MONTHCARD_REWARD', 'RUN_FAIRY_REWARD', 'RUN_LIVENESS'] }],
  };

  const OPTION_UI = {
    RUN_FLUSHOU: {
      intro: '三个福神分别计算免费次数。先选执行次数，再查看固定规则。',
      sections: [
        { id: 'count', label: '执行次数', icon: 'target', keys: ['mode'] },
        { id: 'rules', label: '固定规则', icon: 'book', kind: 'rules' },
      ],
    },
    RUN_FAIRY_REWARD: {
      intro: '只处理已到期的派遣奖励和空闲槽位：默认先领奖，再用现有幻兽匹配；当前没有直接可派的任务且仍有两个可用幻兽时，才使用每日免费刷新。逐次核对次数、幻兽、奖励与背包，异常即停；不花点券购买刷新或次数。',
      sections: [
        { id: 'order', label: '领取与重派', icon: 'layers', keys: ['claim_first'] },
        { id: 'rules', label: '固定规则', icon: 'book', kind: 'rules' },
      ],
    },
    RUN_FOREST: {
      intro: '速通、手打或只看材料。先选本轮做法，再按需要进入手打关卡或查看固定规则。',
      sections: [
        { id: 'mode', label: '本轮做法', icon: 'target', keys: ['mode', 'sweep_use_all'] },
        { id: 'manual', label: '手打关卡与次数', icon: 'map', keys: ['stage', 'manual_limit'] },
        { id: 'rules', label: '固定规则', icon: 'book', kind: 'rules' },
      ],
    },
    RUN_PET_TOWER: {
      intro: '只打当前周天今天尚未通关的六关。可选免费重置后再打一轮；只有服务器明确给出未用尽的免费重置计数才会重置，不切层、不改阵容、不购买。',
      sections: [
        { id: 'rounds', label: '本轮做法', icon: 'target', keys: ['rounds'] },
        { id: 'rules', label: '固定规则', icon: 'book', kind: 'rules' },
      ],
    },
    RUN_ELITE_STONE: {
      intro: '只使用每日免费首翻机会打开已通关精英关的牌面，不拾取场景掉落、不续翻。奖励全部保留，不自动出售；逐次核对次数、钱包和实际入包，结果不明即停。',
      sections: [
        { id: 'rounds', label: '免费翻牌次数', icon: 'target', keys: ['rounds'] },
        { id: 'rules', label: '固定规则', icon: 'book', kind: 'rules' },
      ],
    },
    RUN_ACT_GM: {
      intro: '只走当期开放的GM切磋免费活动。普通与噩梦共享每日免费次数，可选难度和本次最多场数；经验跳过，三种活动道具逐件拾取并保留，不购买、不自动出售，次数或入包不明即停。',
      sections: [
        { id: 'difficulty', label: '选择切磋难度', icon: 'target', keys: ['difficulty'] },
        { id: 'rounds', label: '本次最多场数', icon: 'layers', keys: ['rounds'] },
        { id: 'rules', label: '免费与入包边界', icon: 'shield', kind: 'rules' },
      ],
    },
    RUN_ACT_XTANG: {
      intro: '只挑战当期开放的邪·唐僧镜像首领。普通与噩梦共享每日免费1次，可选难度；跳过经验，只拾取当期邪僧宝箱与幻之精华并保留，不自动开箱或出售，普通与消耗品格位均核对，次数、钱包或入包不明即停。',
      sections: [
        { id: 'difficulty', label: '选择挑战难度', icon: 'target', keys: ['difficulty'] },
        { id: 'rules', label: '免费、双栏与停止边界', icon: 'shield', kind: 'rules' },
      ],
    },
    RUN_ACT_XLONG: {
      intro: '只挑战当期开放的邪·龙女镜像首领。普通与噩梦共享每日免费1次，可选难度；跳过经验，只拾取当期邪龙宝箱与万能强化石并保留，不自动开箱或出售，普通与消耗品格位均核对，次数、钱包或入包不明即停。',
      sections: [
        { id: 'difficulty', label: '选择挑战难度', icon: 'target', keys: ['difficulty'] },
        { id: 'rules', label: '免费、双栏与停止边界', icon: 'shield', kind: 'rules' },
      ],
    },
    RUN_ARENA_REWARD: {
      intro: '只领取竞技场上届奖励。上届领奖时间缺失时不盲发；不报名、不挑战、不购买次数，领奖后核对记录、钱包和奖励。',
      sections: [{ id: 'rules', label: '领奖与停止边界', icon: 'shield', kind: 'rules' }],
    },
    RUN_PET_ARENA_REWARD: {
      intro: '只领取斗宠大会上届奖励。上届领奖时间缺失时不盲发；不报名、不布阵、不挑战、不购买次数，领奖后核对记录、钱包和奖励。',
      sections: [{ id: 'rules', label: '领奖与停止边界', icon: 'shield', kind: 'rules' }],
    },
    RUN_WISH_POOL_REWARD: {
      intro: '只领取许愿池上期奖励。没有参与记录或已有领奖字段时跳过；不许愿、不参与本期。目前只核实领奖标记，具体奖品的真实到账结构尚未逐项验收。',
      sections: [{ id: 'rules', label: '领奖与证据边界', icon: 'shield', kind: 'rules' }],
    },
    RUN_TEN: {
      intro: '本次只选一关。自动选择最高已通关关卡，不会从第一关连续推进。扫荡另耗速通能量。',
      sections: [
        { id: 'stage', label: '选择十殿／炼狱关卡', icon: 'map', keys: ['stage'] },
        { id: 'mode', label: '本轮做法', icon: 'sliders', keys: ['mode'] },
        { id: 'rules', label: '次数、能量与奖励边界', icon: 'shield', kind: 'rules' },
      ],
    },
    RUN_NINE_TOWER: {
      intro: '九宫玄塔普通九层、精英九层、四象宝塔四位天王、七宝玲珑塔三层均可选。每次只选一个目标，不连续爬塔。',
      sections: [
        { id: 'stage', label: '选择宝塔与层数', icon: 'map', keys: ['stage'] },
        { id: 'mode', label: '本轮做法', icon: 'sliders', keys: ['mode'] },
        { id: 'rules', label: '次数、能量与奖励边界', icon: 'shield', kind: 'rules' },
      ],
    },
    RUN_ELITE: {
      intro: '精英关卡最长 79 关，按「起点 → 推进上限 → 体力保护」三步配置。',
      sections: [
        { id: 'start', label: '推进起点', icon: 'flag', keys: ['start'] },
        { id: 'limit', label: '推进上限', icon: 'layers', keys: ['max_stages'] },
        { id: 'stamina', label: '体力保护', icon: 'shield', keys: ['stamina_stop'] },
        { id: 'rules', label: '固定规则', icon: 'book', kind: 'rules' },
      ],
    },
    RUN_ELITE_FREE: {
      intro: '可选多个已通关精英关并分别设置次数，按填写顺序执行耗能扫荡；也可保留旧的起点到终点范围。默认协议通关并翻首张免费牌，不使用速通能量。逐关清单只用于速通扫荡，不购买次数。',
      sections: [
        { id: 'stage', label: '起点到终点', icon: 'map', keys: ['stage', 'end'], intro: '自动选关只逐关向下补齐；显式起点和终点必须是内置精英关，终点不能早于起点。未通关的关会跳过。' },
        { id: 'mode', label: '本轮做法', icon: 'sliders', keys: ['mode'] },
        { id: 'custom', label: '自选关卡', icon: 'layers', keys: ['sweep_list', 'sweep_budget'], intro: '做法选“速通能量扫荡”时生效。清单按填写顺序执行，每关可分别设 0、1、2 次；预算不足整单拒绝，不自动少打或改用点券。留空则沿用上方旧范围设置。' },
        { id: 'times', label: '每关轮数', icon: 'layers', keys: ['times'] },
        { id: 'rules', label: '规则', icon: 'shield', kind: 'rules' },
      ],
    },
    RUN_NIGHTMARE_FREE: {
      intro: '只打已通关的噩梦关，每天共享免费宝箱额度。先选具体关卡，再决定免费首翻或不翻牌及本次轮数。',
      sections: [
        { id: 'stage', label: '噩梦关卡', icon: 'map', keys: ['stage'] },
        { id: 'flip', label: '翻牌做法', icon: 'sliders', keys: ['flip'] },
        { id: 'times', label: '本次轮数', icon: 'layers', keys: ['times'] },
        { id: 'rules', label: '免费与奖励边界', icon: 'shield', kind: 'rules' },
      ],
    },
    RUN_CLOUD_LADDER: {
      intro: '登云梯只处理免费领奖与免费投掷。默认只领取已达进度且未领的档位；选择投掷后先领奖，再逐次核对钱包、消耗和服务器进度。',
      sections: [
        { id: 'mode', label: '本轮做法', icon: 'sliders', keys: ['mode', 'rolls'], intro: '免费投掷仅含每日免费次数与当前格赠送次数；上限12轮只是本次安全边界，不购买次数、积分或再次挑战。' },
        { id: 'rules', label: '免费与奖励边界', icon: 'shield', kind: 'rules' },
      ],
    },
    RUN_ANCIENT_FORMULA: {
      intro: '炼制丹方只处理已完成任务领奖，以及按官方配比用现有材料炼制一次。默认只领奖；不运行旧脚本的全炼、升炉或售丹。',
      sections: [
        { id: 'mode', label: '本轮做法', icon: 'sliders', keys: ['mode', 'recipe'], intro: '炼制最多一次，只选当前炉阶与火候匹配、未完成且四种材料足额的配方；冷却中、条件不符或未成均不重试。' },
        { id: 'rules', label: '免费与奖励边界', icon: 'shield', kind: 'rules' },
      ],
    },
    RUN_BEAST_INVASION: {
      intro: '凶兽入侵是在免费普通主线里偶遇活动怪。先选关卡和本次最多尝试场数；只领服务器下发的本期凶兽宝箱，逐场回读活动计数，不运行旧火鸡流程。',
      sections: [
        { id: 'stage', label: '寻宝关卡', icon: 'map', keys: ['stage'], intro: '官方当期38个普通主线候选可按存档选择；自动选择只在已通关候选中按出现率×掉落率择优。' },
        { id: 'attempts', label: '尝试场数', icon: 'layers', keys: ['attempts'], intro: '场数是本次免费尝试上限，不是购买次数；达到本期每日上限会提前停止，不故意漏捡来卡上限。' },
        { id: 'rules', label: '免费与奖励边界', icon: 'shield', kind: 'rules' },
      ],
    },
    RUN_DEMON_TOWER: {
      intro: '先定战斗方式和关卡次数，再设置扫荡后的噩梦币保护线。',
      sections: [
        { id: 'mode', label: '战斗方式', icon: 'swords', keys: ['mode', 'fallback_manual'] },
        { id: 'stage', label: '关卡与次数', icon: 'map', keys: ['stage', 'runs'] },
        { id: 'coin', label: '噩梦币保护', icon: 'shield', keys: ['coin_floor'] },
        { id: 'rules', label: '固定规则', icon: 'book', kind: 'rules' },
      ],
    },
    RUN_HALO: {
      intro: '分别设置完成次数和点亮后的翻牌方式。',
      sections: [
        { id: 'runs', label: '次数与翻牌', icon: 'layers', keys: ['runs', 'flip'] },
        { id: 'rules', label: '固定规则', icon: 'book', kind: 'rules' },
      ],
    },
    RUN_DEMON_TOWER2: {
      intro: '只打服务器最高纪录层段，且当前必须已在该层段起点。每轮固定五场内置协议挑战，逐场领奖；只选本次最多轮数，不切层、不跳层、不购买。',
      sections: [
        { id: 'rounds', label: '本次轮数', icon: 'layers', keys: ['rounds'] },
        { id: 'rules', label: '固定规则', icon: 'book', kind: 'rules' },
      ],
    },
    RUN_MANHUANG: {
      intro: '单人周常 · 共享宝箱次数，不购买。',
      sectionHints: {rounds:'首通请在游戏内挑战，再刷新进度。'},
      sections: [
        { id: 'rounds', label: '关卡与次数', icon: 'gift', keys: ['goal','rounds'] },
        { id: 'rules', label: '固定规则', icon: 'book', kind: 'rules' },
      ],
    },
    RUN_SKY: {
      intro: '只处理当期官方配置的三档天树王，自选档位或最高已通关档位。每场按协议进入入口与首领房，只逐件拾取白名单物品并核对入包、免费共享次数和钱包；不拾取非物品资源、不出售、不购买。',
      sections: [
        { id: 'strategy', label: '档位与次数', icon: 'target', keys: ['stage', 'rounds'] },
        { id: 'rules', label: '固定规则', icon: 'book', kind: 'rules' },
      ],
    },
    RUN_FREE_MAZE: {
      intro: '只从公开自由迷宫榜选其他玩家高通关率迷宫，每次进图前重新核对详情。按协议开局、等待并结算每日任务进度，满三次后只领一次任务奖；不降级使用低通过率或固定样本。',
      sections: [
        { id: 'rounds', label: '本次挑战次数', icon: 'layers', keys: ['rounds'] },
        { id: 'rules', label: '固定规则', icon: 'book', kind: 'rules' },
      ],
    },
    RUN_ARENA_SIGNUP: {
      intro: '只确认竞技场本周报名：刷新存档未报名且在参考时段内，才发送一次免费报名；不对战、不领奖、不购买。',
      sections: [{ id: 'rules', label: '固定规则', icon: 'book', kind: 'rules' }],
    },
    RUN_PET_ARENA_SIGNUP: {
      intro: '只确认斗宠大会本周报名：阵容已设置、刷新存档未报名且在参考时段内，才发送一次免费报名；不布阵、不对战、不领奖、不购买。',
      sections: [{ id: 'rules', label: '固定规则', icon: 'book', kind: 'rules' }],
    },
    RUN_GROWTH_ACCEPTALL: {
      intro: '只接取官方免费PvE成长任务，排除每日祝福与祖巫世界首领；逐项核对任务集合、钱包和背包，不战斗、不领奖、不购买。',
      sections: [{ id: 'rules', label: '固定规则', icon: 'book', kind: 'rules' }],
    },
    RUN_NOVICE_GIFT: {
      intro: '只领取服务器明确可领的新手任务与当天礼包；先核对物品空位，逐项核对奖励和实际入包。不接取、不补做、不购买。',
      sections: [{ id: 'rules', label: '固定规则', icon: 'book', kind: 'rules' }],
    },
    RUN_GROWTH_DUNGEON: {
      intro: '只推进官方成长挑战的16项主线免费战斗任务，沿用服务器进度，免费协议通关至目标并仅领一次对应官方成长经验与物品；不接世界首领、不扫荡、不购买。',
      sections: [
        { id: 'strategy', label: '任务与场数', icon: 'layers', keys: ['task', 'battles'] },
        { id: 'rules', label: '固定规则', icon: 'book', kind: 'rules' },
      ],
    },
    RUN_GROWTH_MANHUANG: {
      intro: '只推进官方成长挑战的四项蛮荒战斗任务：固定对应单人副本、各关累计至5次，达标后仅领取一次对应官方成长经验与材料箱。沿用进度，不邀队友、不领共享宝箱、不购买。',
      sections: [
        { id: 'strategy', label: '任务与场数', icon: 'layers', keys: ['task', 'battles'] },
        { id: 'rules', label: '固定规则', icon: 'book', kind: 'rules' },
      ],
    },
    RUN_WHITE_DRAGON: {
      intro: '只领取当期官方八部天龙活动里、服务器已标记达标且奖励为已知单物品的任务。不补做在线时长或副本，不碰装备与 buff 类奖励，不购买次数；逐项检查实际入包，异常即停。',
      sections: [
        { id: 'rules', label: '固定规则', icon: 'book', kind: 'rules' },
      ],
    },
    RUN_ARENA: {
      intro: '只使用竞技场当日剩余免费次数，从首页现成推荐中选对手，逐场核对结算、次数与竞技币。不自动报名、不刷新对手、不花点券续战、不扫荡、不保证胜利。',
      sections: [
        { id: 'strategy', label: '对手与场数', icon: 'layers', keys: ['opponent', 'rounds'] },
        { id: 'rules', label: '固定规则', icon: 'book', kind: 'rules' },
      ],
    },
    RUN_PET_ARENA: {
      intro: '只在本周已报名、已配置斗宠阵容且当日仍有免费次数时，从首页现成推荐中选对手，逐场核对结算、次数与斗宠币。不布阵、不重新报名、不花点券续战、不保证胜利。',
      sections: [
        { id: 'strategy', label: '对手与场数', icon: 'layers', keys: ['opponent', 'rounds'] },
        { id: 'rules', label: '固定规则', icon: 'book', kind: 'rules' },
      ],
    },
    RUN_ACCEPT_DAILY_TASKS: {
      intro: '只从官方77项精英每日任务中选择并接取，受当前VIP每日免费接取额度约束。逐项核对回包、次数、钱包和背包，已有任务跳过；不代为战斗、不领奖、不购买次数。',
      sections: [
        { id: 'strategy', label: '任务与数量', icon: 'layers', keys: ['task', 'count', 'tasks'] },
        { id: 'rules', label: '固定规则', icon: 'book', kind: 'rules' },
      ],
    },
    RUN_GROWTH_DAN: {
      intro: '只处理官方九项炼丹成长任务：从已有丹引和官方属性置换补足材料，逐次核对接取、置换、炼制、经验与奖励入包。不购买、不升炉、不出售；异常或不明确即停。',
      sections: [
        { id: 'strategy', label: '任务与材料', icon: 'layers', keys: ['task', 'material'] },
        { id: 'rules', label: '固定规则', icon: 'book', kind: 'rules' },
      ],
    },
    RUN_GROWTH_HALO: {
      intro: '只处理已接取的官方六项十绝阵成长任务：先领已达标奖励，再用存档已有的十绝阵奖励次数逐场补打并核对累计进度、结算币和奖励入包。不接取、不补购、不花点券、不保证胜利；异常或不明确即停。',
      sections: [
        { id: 'strategy', label: '本次场数', icon: 'layers', keys: ['rounds'] },
        { id: 'rules', label: '固定规则', icon: 'book', kind: 'rules' },
      ],
    },
    RUN_CELEBRATION: {
      intro: '只领取当前服务器存档仍开放的盛典福利：先领已完成任务积分，再按累计积分领取已解锁的免费普通档。所有奖励逐项核对回包、积分记录、钱包及实际入包；不接取或补做任务、不等待在线、不购买或领取高级档，异常即停。',
      sections: [
        { id: 'strategy', label: '领取范围', icon: 'layers', keys: ['scope'] },
        { id: 'rules', label: '固定规则', icon: 'book', kind: 'rules' },
      ],
    },
    RUN_TIME_ENERGY: {
      intro: '默认只做免费普通寻回，不带双倍、不花点券。选择能量补次数后，才用当前已有的时光能量补回今日已消耗的副本次数；可自动选项目或指定玩法并限制次数，不购买能量、不进入副本。每次写入后回读核对能量、周额度与次数恢复，异常即停。',
      sections: [
        { id: 'strategy', label: '寻回与补回策略', icon: 'layers', keys: ['action', 'target', 'count'] },
        { id: 'rules', label: '固定规则', icon: 'book', kind: 'rules' },
      ],
    },
    RUN_FAIRY_FEED: {
      intro: '只给主副角色当前已出战的幻兽消耗游戏内已有灵魂升级，每个角色独立按本次上限计数。每次写前重查等级价、每日/VIP免费额度与余额，写后核对实际总经验、灵魂与计数；不买点券、不喂妖元物品、不去背包换宠，异常即停。',
      sections: [
        { id: 'strategy', label: '本次喂养范围', icon: 'layers', keys: ['scope', 'count'] },
        { id: 'rules', label: '固定规则', icon: 'book', kind: 'rules' },
      ],
    },
    RUN_PET_COLLECT: {
      intro: '只领取三档灵宠采集中已经到期、符合免费普通领取条件的材料，可选择全部或仅一个档位，也可选择领取后继续采集。每次写前核对档位和背包空位，写后核对产量、领奖标记、实际入包、容量、灵符与钱包；续采沿用原配置且不花点券，不双倍、不召回、不立即完成，异常即停。',
      sections: [
        { id: 'strategy', label: '执行方式与档位', icon: 'layers', keys: ['mode','position'] },
        { id: 'rules', label: '固定规则', icon: 'book', kind: 'rules' },
      ],
    },
  };

  const PACE_OPTIONS = [
    { value: 'fast', label: '快速', seconds: '0.45 秒 / 项', description: '适合快速检查编排与日志，不改变任务策略。' },
    { value: 'standard', label: '标准', seconds: '1 秒 / 项', description: '默认节奏，逐项观察演练状态。' },
    { value: 'slow', label: '慢速', seconds: '1.8 秒 / 项', description: '放慢切换，便于核对每个任务的摘要。' },
  ];
  const PACE_LABELS = { fast: '快速', standard: '标准', slow: '慢速' };

  const TOOL_DRAFT_REVISION = 'original-controls-2026-12-19-v1';
  // Inferred BOSS/backup/tool drafts were withdrawn: real-only product has no local drafts.
  const TOOLS = Object.freeze([]);
  const TOOLS_BY_ID = Object.fromEntries(TOOLS.map(t => [t.id, t]));
  const TOOL_KEYS = new Set(['flag', 'layers', 'target', 'book', 'map', 'sliders', 'shield', 'swords', 'user', 'gift']);
  // A couple of decorative icon names map to existing glyphs.
  PATHS.flag = '<path d="M6 21V4M6 4h11l-2 4 2 4H6"/>';

  // ───────────────────────────── App state ─────────────────────────────
  const $ = s => document.querySelector(s);
  const PREFS_KEY = 'lanyue.workbench.toolbox.v03';
  const ui = {
    boot: null,
    taskMap: new Map(),
    groupMap: new Map(),
    view: parseHash(),
    busy: false,
    drawer: null,
    modal: null,
    filters: {},
    toolPanes: {},
    logsOpen: false,
    toastTimer: null,
    pollTimer: null,
    farmDraft: null,
    manhuangDraft: null,
    clearTab: 'main',
    todayCategory: 'all',
    todayScope: 'selected',
    todayQuery: '',
    prefs: loadPrefs(),
  };

  function loadPrefs() {
    try {
      const raw = JSON.parse(localStorage.getItem(PREFS_KEY) || '{}');
      if (!raw || typeof raw !== 'object') return {};
      // 旧版进阶页的字段是推测稿，不能迁移成看似真实的配置。
      if (raw.toolRevision !== TOOL_DRAFT_REVISION) {
        delete raw.tools;
        delete raw.toolRevision;
      }
      return raw;
    } catch (_) { return {}; }
  }
  function savePrefs() {
    try { ui.prefs.toolRevision = TOOL_DRAFT_REVISION; localStorage.setItem(PREFS_KEY, JSON.stringify(ui.prefs)); } catch (_) { /* private mode: session-only */ }
  }

  function parseHash() {
    const h = (location.hash || '').replace(/^#/, '');
    if (h.startsWith('task/')) return { kind: 'task', id: h.slice(5) };
    if (h.startsWith('tool/')) return { kind: 'tool', id: h.slice(5) };
    if (h.startsWith('action/')) return { kind: 'action', id: h.slice(7) };
    if (h === 'history') return { kind: 'history', id: 'history' };
    return { kind: 'today', id: 'today' };
  }
  function viewHash(view) {
    if (view.kind === 'task') return '#task/' + view.id;
    if (view.kind === 'tool') return '#tool/' + view.id;
    if (view.kind === 'action') return '#action/' + view.id;
    if (view.kind === 'history') return '#history';
    return '#today';
  }
  function navigate(view) {
    if (ui.view.kind === view.kind && ui.view.id === view.id) return;
    const hash = viewHash(view);
    if (location.hash !== hash) history.pushState(null, '', hash);
    ui.view = view;
    closeOverlays();
    renderAll();
    $('#main').scrollTop = 0;
  }
  function openViewFromHash() {
    ui.view = parseHash();
    closeOverlays();
    renderAll();
  }

  async function api(path, options = {}) {
    const opts = { method: options.method || 'GET', headers: {} };
    if (options.body !== undefined) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(options.body);
    }
    const response = await fetch(path, opts);
    let data = null;
    try { data = await response.json(); } catch (_) { /* empty */ }
    if (!response.ok) {
      const err = new Error(data?.error?.message || `请求失败（${response.status}）`);
      err.code = data?.error?.code;
      err.status = response.status;
      throw err;
    }
    return data;
  }

  function isRunning() { return !!ui.boot?.active_run; }
  function realProduct() { return ui.boot?.real_only === true; }
  function farmRunning() { return ui.boot?.farm?.status === 'running'; }
  function farmCatalog() { return ui.boot?.farm_catalog || { available: false, stages: [], loots: [], progress: [], defaults: {} }; }
  function currentMode() { return realProduct() || ui.boot?.settings?.mode === 'real' ? 'real' : 'demo'; }
  function engineInfo() {
    return ui.boot?.engine || { ready: false, issues: ['尚未取得执行环境状态'], real_tasks: [], starter_plan: [], account: null, execution_order: { prepare: [], finish: [] }, exclusive_groups: [] };
  }
  function realKeys() { return new Set(engineInfo().real_tasks || []); }
  function realSupported(key) { return realKeys().has(key); }
  function activeReal() { return ui.boot?.active_run?.mode === 'legacy_real'; }
  function queryRunning() { return ui.boot?.query?.status === 'running'; }
  const ACTION_RUNNING_STATES = new Set(['running', 'submitting', 'verifying']);
  function actionRunning() { return ACTION_RUNNING_STATES.has(ui.boot?.action?.status); }
  const BOAT_RUNNING_STATES = new Set(['checking', 'submitting', 'verifying']);
  function boatRunning() { return BOAT_RUNNING_STATES.has(ui.boot?.boat_execution?.record?.status); }
  const BOAT_STATUS_META = {
    checking: ['准备中', 'running'], submitting: ['逐笔提交中', 'submitting'], verifying: ['回读核对中', 'verifying'],
    done: ['已核对完成', 'done'], unknown: ['结果未知', 'unknown'], failed: ['核对未通过', 'failed'], stopped: ['已取消', 'stopped'],
  };
  const INVENTORY_RUNNING_STATES = new Set(['checking', 'submitting', 'verifying']);
  function inventoryRunning() { return INVENTORY_RUNNING_STATES.has(ui.boot?.inventory_execution?.record?.status); }
  const INVENTORY_STATUS_META = {
    checking: ['使用前核对中', 'running'], submitting: ['唯一使用请求提交中', 'submitting'], verifying: ['回读核对中', 'verifying'],
    done: ['已核对使用完成', 'done'], unknown: ['结果未知 · 先到游戏核对', 'unknown'], failed: ['未确认使用 · 查看原因', 'failed'], stopped: ['已取消 · 未提交', 'stopped'],
  };
  const MARKET_RUNNING_STATES = new Set(['checking', 'submitting', 'verifying']);
  function marketRunning() { return MARKET_RUNNING_STATES.has(ui.boot?.market_execution?.record?.status); }
  const MARKET_STATUS_META = {
    checking: ['准备与只读核对', 'running'], submitting: ['唯一请求已提交 · 等待回包', 'submitting'], verifying: ['回读核对中', 'verifying'],
    done: ['单笔已核对完成', 'done'], unknown: ['结果未知', 'unknown'], failed: ['未提交 · 核对未通过', 'failed'], stopped: ['已取消 · 未提交', 'stopped'],
  };
  const MANHUANG_TEAM_RUNNING_STATES = new Set(['checking', 'submitting', 'verifying']);
  function manhuangTeamRunning() { return MANHUANG_TEAM_RUNNING_STATES.has(ui.boot?.manhuang_team?.record?.status); }
  const MANHUANG_TEAM_STATUS_META = {
    checking: ['提交前核对', 'running'], submitting: ['逐轮组队与核对中', 'submitting'], verifying: ['逐成员回读核对中', 'verifying'],
    done: ['已核对完成', 'done'], unknown: ['结果未知 · 先核对各账号', 'unknown'], failed: ['未提交 · 核对未通过', 'failed'], stopped: ['已停止', 'stopped'],
  };
  function manhuangTeamDraft() {
    const ex = ui.boot?.manhuang_team || {};
    if (!ui.manhuangDraft) ui.manhuangDraft = { mid: '', rounds: '1', profiles: [] };
    const d = ui.manhuangDraft, known = new Set((ex.profiles || []).map(p => p.id));
    if (d.mid !== '' && !(ex.stages || []).some(s => s.mid === d.mid)) d.mid = '';
    d.profiles = [...new Set((d.profiles || []).filter(id => known.has(id)))].slice(0, 3);
    return d;
  }
  function manhuangTeamIssue(d = manhuangTeamDraft()) {
    const ex = ui.boot?.manhuang_team || {};
    if (!(ex.stages || []).some(s => s.mid === d.mid)) return '请选择一个官方蛮荒多人关卡。';
    if (!/^[1-5]$/.test(String(d.rounds))) return '本次最多轮数必须是 1 至 5 的整数。';
    const known = new Set((ex.profiles || []).map(p => p.id));
    if (d.profiles.length < 2 || d.profiles.length > 3 || new Set(d.profiles).size !== d.profiles.length || d.profiles.some(id => !known.has(id))) {
      return '请选择两个或三个不同的本机已保存存档。';
    }
    return '';
  }
  function controlledActions() { return engineInfo().controlled_actions || []; }
  function latestUnknownAction(id) {
    const latest = (ui.boot?.actions || []).find(row => row.action_id === id);
    return latest?.status === 'unknown' ? latest : null;
  }
  function latestAction(id) {
    const state = ui.boot?.action;
    if (state && state.action_id === id) return state;
    return (ui.boot?.actions || []).find(row => row.action_id === id) || null;
  }
  // 原批量执行器有前置组与收尾组；真实执行时清单与确认弹窗必须如实反映。
  function realExecutionGroups() {
    return engineInfo().execution_order || { prepare: ['RUN_FLUSHOU'], finish: [] };
  }
  function realOrderedPlan(list) {
    const keys = [...new Set(list || [])];
    const groups = realExecutionGroups();
    const prepare = groups.prepare || [];
    const finish = groups.finish || [];
    const front = prepare.filter(key => keys.includes(key));
    const back = finish.filter(key => keys.includes(key));
    const pinned = new Set([...front, ...back]);
    return [...front, ...keys.filter(key => !pinned.has(key)), ...back];
  }
  function realExclusiveGroups() { return engineInfo().exclusive_groups || []; }
  function realConflictNotes(keys) {
    const selected = new Set(keys || []);
    return realExclusiveGroups().flatMap((group, index) => {
      if (!(group.keys || []).every(key => selected.has(key))) return [];
      const names = group.keys.map(key => `「${ui.taskMap.get(key)?.label || key}」`).join('与');
      return [{ index, keys: group.keys, message: `${names}不要同时选择：${group.note || '两项内容重叠'}，保留其中一项即可。` }];
    });
  }
  function realConflictFor(key) {
    if (currentMode() !== 'real') return null;
    return realConflictNotes(ui.boot?.plan).find(item => item.keys.includes(key)) || null;
  }
  function displayedPlan() {
    if (ui.boot?.active_run?.tasks) return ui.boot.active_run.tasks.map(task => task.key);
    return currentMode() === 'real' ? realOrderedPlan(ui.boot?.plan) : [...(ui.boot?.plan || [])];
  }
  const RUN_STATUS_TEXT = { pending: '待执行', active: '正在执行', done: '已完成', skipped: '已跳过', failed: '失败', stopped: '已停止' };
  const ACTION_STATUS_META = {
    running: { label: '准备中', tone: 'running', icon: 'search', eyebrow: '核对阶段 · 尚未提交' },
    submitting: { label: '已发送', tone: 'submitting', icon: 'bolt', eyebrow: '已到提交边界 · 请求发出中' },
    verifying: { label: '复核中', tone: 'verifying', icon: 'shield', eyebrow: '已有回包 · 正在核对到账' },
    done: { label: '已确认', tone: 'done', icon: 'circleCheck', eyebrow: '回读与复核完成 · 仅一次提交' },
    skipped: { label: '无需领取', tone: 'skipped', icon: 'info', eyebrow: '当前没有可领取项 · 未提交' },
    unknown: { label: '结果未知', tone: 'unknown', icon: 'alert', eyebrow: '需要人工核对 · 不会自动重发' },
    failed: { label: '核对未通过', tone: 'failed', icon: 'alert', eyebrow: '未提交 · 未发送领奖请求' },
    stopped: { label: '已取消', tone: 'stopped', icon: 'stop', eyebrow: '提交前停止 · 未发送请求' },
  };
  function bootFrom(data) {
    if (ui.boot && ui.boot.clear_execution?.scope !== data.clear_execution?.scope) {
      ui.farmDraft = ui.clearMainDraft = null;
      ui.manhuangDraft = null;
      if (ui.drawer?.type==='options') ui.drawer=null;
      if (['clear-elite-confirm','farm-confirm'].includes(ui.modal?.type)) ui.modal=null;
    }
    ui.boot = data;
    if (data.version) $('#versionTag').textContent = 'v' + data.version;
    if (data.version) $('#versionFoot').textContent = 'v' + data.version;
    if (window.__LANYUE_DESKTOP__) document.title = '懒月工作台 · 桌面版';
    rebuildCatalog(data.catalog);
  }
  function rebuildCatalog(catalog) {
    ui.taskMap = new Map(catalog.tasks.map(t => [t.key, t]));
    ui.groupMap = new Map(catalog.groups.map(g => [g.id, g]));
  }
  function planSet() { return new Set(ui.boot?.plan || []); }
  function showToast(message, type = 'info') {
    const el = $('#toast');
    el.textContent = message;
    el.className = `toast show ${type}`;
    clearTimeout(ui.toastTimer);
    ui.toastTimer = setTimeout(() => { el.className = 'toast'; }, 2800);
  }
  function handleError(error) {
    if (error?.status === 409) refreshBoot();
    showToast(error?.message || '操作没有完成，请稍后重试。', 'error');
  }
  function esc(value) {
    return String(value ?? '').replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
  }

  // ───────────────────────────── Option helpers ─────────────────────────────
  function defaultOptions(task) {
    const values = {};
    for (const opt of task.options || []) values[opt.key] = opt.default;
    return values;
  }
  function savedOptions(task) {
    return { ...defaultOptions(task), ...(ui.boot.task_options[task.key] || {}) };
  }
  function isVisible(opt, values) {
    return !(opt.visible_if || []).some(rule => !(rule.in || []).includes(values[rule.key]));
  }
  function visibleOptions(task, values) {
    return (task.options || []).filter(opt => isVisible(opt, values));
  }
  function normalizeDraft(task, values) {
    const result = {};
    for (const opt of visibleOptions(task, values)) {
      const raw = values[opt.key];
      if (opt.type === 'number') {
        let n = Number(raw);
        if (!Number.isFinite(n)) n = opt.default;
        n = Math.round(n);
        result[opt.key] = Math.max(opt.min, Math.min(opt.max, n));
      } else if (opt.type === 'toggle') {
        result[opt.key] = !!raw;
      } else if (opt.type === 'multi') {
        const allowed = new Set((opt.choices || []).map(c => String(c.value)));
        result[opt.key] = [...new Set((Array.isArray(raw) ? raw : []).map(String).filter(v => allowed.has(v)))];
      } else {
        result[opt.key] = String(raw ?? opt.default);
      }
    }
    return result;
  }
  function choiceDisplay(opt, value, stripPrefix = false) {
    const found = (opt.choices || []).find(c => String(c.value) === String(value));
    let label = found ? found.label : String(value);
    if (stripPrefix) {
      if (opt.key === 'stage' || opt.key === 'start' || opt.key === 'end') {
        const at = label.indexOf(' ');
        if (at > 0) label = label.slice(at + 1);
      }
      if (opt.key === 'task') label = label.replace(/^\d+\s*·\s*/, '');
      if (label.startsWith('自动：')) label = label.slice(3);
    }
    return label;
  }
  // Local display safeguards. Nothing here starts a request or edits the account plan.
  // Editor uses the original saved text representation, never a second plan.
  function eliteRows(task, v) {
    const options = task.options.find(o => o.key === 'stage').choices.filter(c => c.value !== 'auto');
    const names = new Map(options.map(c => [c.value, c.label.replace(/^\d+\s*/, '')]));
    const text = String(v.sweep_list ?? '').trim(), rows = new Map();
    let error = '';
    if (text) for (const token of text.split(/[,，;；\r\n]+/)) {
      const m = token.trim().match(/^(\d{5})\s*[:：]\s*(\d+)$/);
      if (!m || !names.has(m[1]) || Number(m[2]) > 2 || rows.has(m[1])) {
        error = '清单有重复或无效关卡，请修正编号或清空重选。'; break;
      }
      rows.set(m[1], Number(m[2]));
    }
    const picked = [...rows].filter(([,n]) => n);
    const rounds = picked.reduce((a,[,n]) => a+n, 0), cost = rounds*10;
    const budget = Number(v.sweep_budget);
    const issue = error || (!rounds ? '至少选一关，或切回范围扫荡。' :
      !Number.isInteger(budget) || budget < cost || budget > 1000 || budget%10 ?
      (cost>1000 ? '超出 1000 点上限，请减少次数。' : '预计耗能 '+cost+' 点，请设置足够的预算（10 的倍数）。') : '');
    return {names, rows, picked, cost, rounds, error, issue,
      line:picked.map(([mid,n]) => names.get(mid)+' ×'+n).join(' → ')};
  }
  function eliteListMode(v) {
    return v.mode === 'sweep' && (String(v.sweep_list || '').trim() || v.picking === true);
  }
  function elitePicker(task, v) {
    const p=eliteRows(task,v);
    const item=([id,name]) => `<div class="ep-row" data-ep-id="${id}">
      <span><small>${id}</small> ${esc(name)}</span>
      <div role="group" aria-label="${esc(name)} 次数">${[0,1,2].map(n=>`<button type="button" data-ep="pick" data-mid="${id}" data-n="${n}" aria-pressed="${(p.rows.get(id)||0)===n}">${n||'跳过'}</button>`).join('')}</div></div>`;
    return `<div class="ep">
      <div class="ep-bar"><strong>按点选顺序扫荡</strong><button data-ep="range">改用范围</button></div>
      <div class="ep-hint">仅已通关 · 每次 10 能量 · 不翻牌 · 开始前核对次数</div>
      ${!p.error ? `<div class="ep-bar"><input type="search" data-ep-search placeholder="搜关卡名或编号" aria-label="搜索精英关卡"><button data-ep="clear">清空</button></div>
      <div class="ep-grid">${[...p.names].map(item).join('')}<div data-ep-none hidden>没有匹配的关卡</div></div>
      <div class="ep-selected">${p.picked.map(([id,n],i)=>`<button data-ep="remove" data-mid="${id}" title="移除这一关">${i+1}. ${esc(p.names.get(id))} ×${n}　×</button>`).join('')}</div>
      <div class="ep-bar"><strong>${p.picked.length} 关 · ${p.rounds} 次 · 耗能 ${p.cost}</strong>
      <button data-ep="fit" ${!p.cost || p.cost>1000?'disabled':''}>预算设为 ${p.cost}</button></div>
      <label class="ep-budget">能量预算 <input data-ep-budget type="number" step="10" min="0" max="1000" value="${esc(v.sweep_budget??0)}"> 点</label>` :
      '<button data-ep="clear">清空重选</button>'}
      <details ${p.error?'open':''}><summary>按编号编辑</summary><textarea data-ep-text aria-label="关卡编号与次数" maxlength="2000" placeholder="30010:1,30040:2">${esc(v.sweep_list||'')}</textarea></details>
      </div>`;
  }
  function filterElite(input) {
    let count=0;
    for (const row of document.querySelectorAll('.ep-row')) {
      row.hidden=!row.firstElementChild.textContent.includes(input.value.trim());
      if(!row.hidden)count++;
    }
    $('[data-ep-none]').hidden=!!count;
  }
  function pickElite(btn) {
    if (btn.disabled || ui.busy || clearAnythingRunning()) return;
    const key='RUN_ELITE_FREE', task=ui.taskMap.get(key);
    if (!task) return;
    const action=btn.dataset.ep;
    if (action==='open') {
      openOptions(key);
      if(ui.drawer?.taskKey!==key)return;
    }
    const d=ui.drawer;
    if(d?.taskKey!==key)return;
    const v=d.draft, p=eliteRows(task,v);
    const search=$('[data-ep-search]')?.value || '', scroll=$('.ep-grid')?.scrollTop||0;
    const outer=$('#drawerBody')?.scrollTop||0;
    if (action==='open'||action==='choose') {
      v.mode='sweep';v.picking=true;d.activeSection='custom';
    } else if(action==='range') {
      v.picking=false;v.sweep_list='';v.sweep_budget=0;d.activeSection='stage';
    } else if(action==='fit') {
      v.sweep_budget=p.cost;
    } else if(action==='clear') {
      v.picking=true;v.sweep_list='';v.sweep_budget=0;
    } else if((action==='pick'||action==='remove')&&!p.error) {
      const n=Number(btn.dataset.n||0), id=btn.dataset.mid;
      if(n)p.rows.set(id,n);else p.rows.delete(id);
      v.picking=true;
      v.sweep_list=[...p.rows].map(([mid,count])=>mid+':'+count).join(',');
    }
    renderDrawer();
    const input=$('[data-ep-search]');
    if(input && action!=='clear'){
      input.value=search;filterElite(input);$('.ep-grid').scrollTop=scroll;
    }
    if(!['open','range','choose'].includes(action))$('#drawerBody').scrollTop=outer;
  }
  function eliteInput(el) {
    if (ui.drawer?.taskKey!=='RUN_ELITE_FREE') return;
    const v=ui.drawer.draft;
    if(el.matches('[data-ep-search]')) {filterElite(el);return;}
    if(el.matches('[data-ep-budget]')) v.sweep_budget=el.valueAsNumber;
    else {v.sweep_list=el.value;v.picking=true;}
    const task=ui.taskMap.get('RUN_ELITE_FREE'), p=eliteRows(task,v);
    const issue = forestIssue(task,v);
    $('#optionPreview').textContent=issue || clientSummary(task,v);
    const save=$('#drawer [data-action="save-options"]');
    save.disabled=!!issue;save.textContent='保存并应用';
    $('.summary-banner span').textContent='未保存';
    if(el.matches('[data-ep-text]')) {
      const panel=$('.ep'), rebuilt=document.createElement('div');
      rebuilt.innerHTML=elitePicker(task,v);
      const details=el.closest('details');
      rebuilt.querySelector('details').remove();
      for(const node of [...panel.children])if(node!==details)node.remove();
      details.before(...rebuilt.querySelector('.ep').children);
    }
  }


  function forestIssue(task, v) {
    if (task.key==='RUN_ACCEPT_DAILY_TASKS' && v.task==='custom' && !v.tasks?.length) return '请选择至少一项任务';
    if (realProduct() && task.key==='RUN_TIME_ENERGY' && v.action==='exchange')
      return '日常不自动兑换。请切换为免费寻回，或将此项移出今日任务。';
    if (task.key === 'RUN_ELITE_FREE') {
      if (eliteListMode(v)) return eliteRows(task,v).issue;
      if (v.end !== 'same' && (v.stage === 'auto'|| Number(v.end)<Number(v.stage))) return '请选择有效的起止关卡。';
    }
    if (!realProduct() || task.key !== 'RUN_FOREST') return '';
    if (v.mode === 'manual' && v.manual_limit !== 4)
      return '神兽森林：手打上限仅支持 4 次。当前设置无法执行，原方案未改动。';
    if (v.mode === 'sweep' && v.sweep_use_all !== true)
      return '神兽森林：不支持只扫 1 次。可改选其他方式，原方案未改动。';
    return '';
  }
  function scopeHint(task, v) {
    if (!realProduct()) return '';
    if (task.key==='RUN_ELITE_FREE' && eliteListMode(v)) return '';
    const hints = {
      RUN_FOREST: v.mode === 'sweep' ? '仅已通关关卡能扫荡。自动选择的关卡未通关时先挑战 1 次，占用共享次数；剩余每次扫荡需 10 点速通能量。' : '',
      RUN_NINE_TOWER: '只选一个目标。“3 次”是共享次数上限，不是连续打 3 层。',
      RUN_TEN: '只选一关。“3 次”是共享次数上限，不是连续打 3 关。',
      RUN_PET_PVE_DAILY: v.mode === 'sweep' ? '只扫已首通的第 6 关。次数免费，仍会消耗速通能量。' : '',
      RUN_ELITE_FREE: (v.mode === 'sweep' && String(v.sweep_list || '').trim()
        ? '按逐关清单顺序执行，逐关次数独立；预算不足整单不启动，不购买次数。'
        : (v.stage === 'auto' || v.end === 'same' || v.stage === v.end ? '单关。' : '范围包含起点和终点，仅处理符合条件的关卡。')) +
        ({card: '计划仅翻免费首张，不代表已到账。', manual: '不主动翻牌。', sweep: '每轮耗 10 点速通能量，不主动翻牌。'}[v.mode] || ''),
    };
    return hints[task.key] ? '<div class="ly-scope" role="note">' + esc(hints[task.key]) + '</div>' : '';
  }
  function energyReview(keys) {
    const rows = [];
    const plan = realOrderedPlan(keys || ui.boot.plan);
    for (const key of plan) {
      const task = ui.taskMap.get(key);
      if (!task || savedOptions(task).mode !== 'sweep') continue;
      rows.push(task.label);
    }
    if (!rows.length) return null;
    const id = JSON.stringify([plan, ui.boot.task_options, ui.boot.routine_scope, engineInfo().account?.label]);
    return { id, rows };
  }
  function modalEnergyReview() {
    const taskKey = ui.modal?.taskKey;
    return energyReview(taskKey ? [taskKey] : undefined);
  }
  function energyNotice(review, accepted) {
    ui.modal.energyShown = review?.id || null;
    if (!accepted) ui.modal.energyAck = null;
    if (!review) return '';
    return '<div class="ly-energy"><strong>确认速通能量消耗 · ' + review.rows.length + ' 项</strong>' +
      '<small>' + review.rows.map(esc).join('、') + '</small>' +
      '<label><input type="checkbox" id="energyAck" ' + (accepted ? 'checked' : '') +
      '>我已核对本次扫荡，确认允许消耗速通能量</label></div>';
  }

  function clientSummary(task, values) {
    const v = { ...defaultOptions(task), ...values };
    switch (task.key) {
      case 'RUN_FLUSHOU': return v.mode === 'all' ? '每项用完免费次数' : '每项只打 1 次';
      case 'RUN_FAIRY_REWARD': return v.claim_first
        ? '先领已达标奖励 · 用现有幻兽免费刷新与派遣 · 不花点券'
        : '跳过领奖 · 只用现有幻兽免费刷新与派遣 · 不花点券';
      case 'RUN_FOREST': {
        if (v.mode === 'sweep') return '自动扫荡（每次耗10能量） · ' + (v.sweep_use_all ? '未通关先挑战 · 共享最多4次' : '只扫 1 次');
        if (v.mode === 'manual') {
          const opt = task.options.find(o => o.key === 'stage');
          const stage = choiceDisplay(opt, v.stage, true);
          return `手打 · ${stage} · 最多 ${v.manual_limit} 次`;
        }
        return '只看怪物和材料 · 不消耗次数';
      }
      case 'RUN_TEN':
      case 'RUN_NINE_TOWER': {
        const opt = task.options.find(o => o.key === 'stage');
        const stage = v.stage === 'auto' ? '自动选关' : choiceDisplay(opt, v.stage, true);
        const method = v.mode === 'sweep' ? '速通扫荡（每次耗10能量）' : '协议通关';
        return `${stage} · ${method} · 同一目标 · 免费共享≤3次`;
      }
      case 'RUN_PET_TOWER': {
        return v.rounds === '1' ? '只打今日剩余六关' : '今日剩余 → 可核实免费重置再一轮';
      }
      case 'RUN_ELITE_STONE': {
        return `最多${v.rounds || '4'}次免费首翻 · 保留全部奖励`;
      }
      case 'RUN_ACT_GM': {
        return `${v.difficulty === 'hard' ? '噩梦' : '普通'} · 最多${v.rounds || '2'}场 · 只拾取活动道具并保留`;
      }
      case 'RUN_ACT_XTANG':
      case 'RUN_ACT_XLONG': {
        return `${v.difficulty === 'hard' ? '噩梦' : '普通'} · 每日免费共享1次 · 只拾取活动掉落并保留`;
      }
      case 'RUN_ARENA_REWARD': return '只领上届奖励 · 不报名不挑战';
      case 'RUN_PET_ARENA_REWARD': return '只领上届奖励 · 不报名不挑战';
      case 'RUN_WISH_POOL_REWARD': return '只领上期奖励 · 不参与本期许愿';
      case 'RUN_ELITE': {
        const opt = task.options.find(o => o.key === 'start');
        const start = choiceDisplay(opt, v.start, true);
        const stop = { below20: '体力<20停', below10: '体力<10停', never: '不设体力线' }[v.stamina_stop];
        return `${start} 起 · ≤${v.max_stages} 关 · ${stop}`;
      }
      case 'RUN_ELITE_FREE': {
        if (v.mode === 'sweep' && String(v.sweep_list || '').trim()) {
          const p = eliteRows(task,v);
          return p.issue || `扫荡 ${p.picked.length} 关 · ${p.rounds} 次 · 耗能 ${p.cost} / 预算 ${v.sweep_budget} · 不翻牌`;
        }
        const opt = task.options.find(o => o.key === 'stage');
        const endOpt = task.options.find(o => o.key === 'end');
        let stage = v.stage === 'auto' ? '自动选关（有次数的最高已通关单关）' : choiceDisplay(opt, v.stage, true);
        if (v.stage !== 'auto' && v.end !== 'same') stage += ' → ' + choiceDisplay(endOpt, v.end, true);
        const method = { card: '协议通关 + 免费首翻', manual: '协议通关不翻牌', sweep: '速通扫荡（每次耗10能量）· 不主动翻牌' }[v.mode];
        return `${stage} · ${method} · 每关最多${v.times}轮`;
      }
      case 'RUN_NIGHTMARE_FREE': {
        const opt = task.options.find(o => o.key === 'stage');
        const stage = v.stage === 'auto' ? '自动选关（最高已通关）' : choiceDisplay(opt, v.stage, true);
        const flip = v.flip === 'free' ? '免费首翻' : '不翻牌';
        return `${stage} · ${flip} · 最多${v.times}次`;
      }
      case 'RUN_CLOUD_LADDER':
        return v.mode === 'claim' ? '只领已达档位 · 不投掷' : `先领奖再免费投掷 · 最多${v.rolls}次`;
      case 'RUN_ANCIENT_FORMULA': {
        if (v.mode === 'claim') return '只领已完成任务 · 不炼制';
        const opt = task.options.find(o => o.key === 'recipe');
        const recipe = v.recipe === 'auto' ? '自动选可炼配方' : choiceDisplay(opt, v.recipe, true);
        return `领奖后 → ${recipe} · 最多炼制1次`;
      }
      case 'RUN_BEAST_INVASION': {
        const opt = task.options.find(o => o.key === 'stage');
        const stage = v.stage === 'auto' ? '自动择优' : choiceDisplay(opt, v.stage, true).split('（')[0];
        return `${stage} · 最多${v.attempts}场 · 只捡凶兽宝箱`;
      }
      case 'RUN_DEMON_TOWER': {
        const opt = task.options.find(o => o.key === 'stage');
        const stage = choiceDisplay(opt, v.stage, true);
        if (v.mode === 'manual') return `${stage} · ${v.runs} 次 · 只手打`;
        return `${stage} · ${v.runs} 次 · 扫荡${v.fallback_manual ? '→手打' : ''} · 留币≥${v.coin_floor}`;
      }
      case 'RUN_HALO': return `${v.runs} 次 · ${{ all: '全翻', free: '只翻免费牌', none: '不翻牌' }[v.flip]}`;
      case 'RUN_HALO_SOLO': return `单人协议结算 · ${v.score}分档 · 本次最多${v.attempts}局`;
      case 'RUN_PET_PVE_FIRST': return '未首通关卡至第6关 · 仅首通 · 不购买次数';
      case 'RUN_PET_PVE_DAILY': return v.mode === 'sweep'
        ? '第6关 · 耗能扫荡 · 使用剩余次数和速通能量'
        : '协议挑战 · 逐场核对次数与钱包 · 用完免费额度';
      case 'RUN_DEMON_TOWER2': {
        return `最高已解锁层段 · 最多${v.rounds || '1'}轮 · 每轮5层免费挑战`;
      }
      case 'RUN_MANHUANG': {
        if(v.goal && v.goal!=='auto') return choiceDisplay(task.options.find(o=>o.key==='goal'),v.goal)+' · 最多 '+(v.rounds||'1')+' 轮';
        return `单人版最高已通关 · 最多${v.rounds || '1'}轮 · 只领共享宝箱材料`;
      }
      case 'RUN_SKY': {
        const opt = task.options.find(o => o.key === 'stage');
        const stage = v.stage === 'auto' ? '自动选最高已通关档位' : choiceDisplay(opt, v.stage, true);
        return `${stage} · 最多${v.rounds || '1'}次 · 只拾取物品入包`;
      }
      case 'RUN_FREE_MAZE': {
        return `公开高通关率迷宫 · 最多${v.rounds || '3'}次 · 满3次仅领一次任务奖`;
      }
      case 'RUN_ARENA_SIGNUP':
        return '仅确认本周报名 · 不布阵不对战不领奖';
      case 'RUN_PET_ARENA_SIGNUP':
        return '仅确认本周斗宠报名 · 不布阵不对战不领奖';
      case 'RUN_GROWTH_ACCEPTALL':
        return '只接免费PvE任务 · 世界首领不接取 · 不战斗不领奖不购买';
      case 'RUN_NOVICE_GIFT':
        return '只领已达标任务与当天礼包 · 核对标记和物品入包 · 不补做不购买';
      case 'RUN_GROWTH_DUNGEON': {
        const opt = task.options.find(o => o.key === 'task');
        const chosen = v.task === 'all' ? '全部可推进主线任务' : choiceDisplay(opt, v.task, true);
        return `${chosen} · 最多${v.battles || '16'}场 · 逐次免费挑战并领官方奖励`;
      }
      case 'RUN_GROWTH_MANHUANG': {
        const opt = task.options.find(o => o.key === 'task');
        const chosen = v.task === 'all' ? '全部4项蛮荒成长任务' : choiceDisplay(opt, v.task, true);
        return `${chosen} · 最多${v.battles || '20'}场 · 只打单人版并领官方奖励`;
      }
      case 'RUN_ARENA':
      case 'RUN_PET_ARENA': {
        const round = task.options.find(o => o.key === 'rounds');
        const opp = task.options.find(o => o.key === 'opponent');
        const rounds = v.rounds === 'all' ? '全部剩余免费次数' : `最多${v.rounds || 'all'}场`;
        const tail = task.key === 'RUN_PET_ARENA' ? '需已报名且有阵容' : '不花点券续战';
        return `${rounds} · ${choiceDisplay(opp, v.opponent || 'lowest', true)} · ${tail}`;
      }
      case 'RUN_ACCEPT_DAILY_TASKS': {
        const taskOpt = task.options.find(o => o.key === 'task');
        if (v.task === 'custom') {
          const picked = Array.isArray(v.tasks) ? [...new Set(v.tasks.map(String))] : [];
          return picked.length ? `自选 ${picked.length} 项` : '自选精英日常 · 请至少勾选1项';
        }
        if (v.task && v.task !== 'all') return `${choiceDisplay(taskOpt, v.task, true)}`;
        return v.count && v.count!=='all' ? `全部可接取 · 最多 ${esc(v.count)} 项` : '全部可接取';
      }
      case 'RUN_GROWTH_DAN': {
        const taskOpt = task.options.find(o => o.key === 'task');
        const matOpt = task.options.find(o => o.key === 'material');
        const title = v.task && v.task !== 'all' ? choiceDisplay(taskOpt, v.task, true) : '全部可安全完成的炼丹任务';
        return `${title} · ${choiceDisplay(matOpt, v.material || 'exchange', true)} · 不购买不升炉`;
      }
      case 'RUN_WHITE_DRAGON':
        return '仅领已达标单物品任务 · 不接取不补打不买次数';
      case 'RUN_GROWTH_HALO': {
        const roundsOpt = task.options.find(o => o.key === 'rounds');
        return `${choiceDisplay(roundsOpt, v.rounds || 'all', true)} · 只推进已接取成长任务 · 不花点券不补购`;
      }
      case 'RUN_CELEBRATION': {
        const scopeOpt = task.options.find(o => o.key === 'scope');
        const scope = choiceDisplay(scopeOpt, v.scope || 'all', true);
        return `${scope} · 不补做不碰高级档`;
      }
      case 'RUN_TIME_ENERGY': {
        if ((v.action || 'gift') === 'gift') return '免费普通寻回时光能量 · 不双倍不花点券';
        if(realProduct()) return '兑换已移至时光之舟，请修改旧方案';
        const targetOpt = task.options.find(o => o.key === 'target');
        const countOpt = task.options.find(o => o.key === 'count');
        const target = choiceDisplay(targetOpt, v.target || 'auto', true);
        const count = choiceDisplay(countOpt, v.count || 'all', true);
        return `${target} · ${count} · 只用已有能量不购买`;
      }
      case 'RUN_LANDING_NEW':
        return '每日仅领当前一档 · 逐项核对物品入包 · 羽毛日暂不领';
      case 'RUN_FAIRY_FEED': {
        const scopeOpt = task.options.find(o => o.key === 'scope');
        const countOpt = task.options.find(o => o.key === 'count');
        const scope = choiceDisplay(scopeOpt, v.scope || 'both', true);
        const count = choiceDisplay(countOpt, v.count || 'all', true);
        return `${scope} · ${count} · 仅用灵魂不花点券`;
      }
      case 'RUN_PET_COLLECT': {
        const position = choiceDisplay(task.options.find(o => o.key === 'position'), v.position || 'all', true);
        return `${position} · ${v.mode==='renew'?'领取后继续采集':'免费领取不双倍不重派'}`;
      }
      default: return task.short_summary || task.note || '按默认策略执行';
    }
  }

  // ───────────────────────────── Navigation & chrome ─────────────────────────────
  function showTeamTool() {
    const ex = ui.boot?.manhuang_team;
    return !!(ex?.record || ex?.history?.length || (ex?.enabled && ex.runner_available && ex.stages?.length));
  }
  function navItems() {
    const { catalog, plan, runs } = ui.boot;
    const selected = new Set(plan);
    const product = realProduct();
    const advanced = product
      ? [{ id: 'tool/clear', label: '一键通关', icon: 'swords' }, { id: 'tool/boat', label: '时光之舟', icon: 'sailboat' }, { id: 'tool/halo', label: '十绝阵', icon: 'shield' }, { id: 'tool/farm', label: '主线刷图', icon: 'map' }, { id: 'tool/manhuang-team', label: ui.boot?.manhuang_team?.enabled ? '蛮荒组队' : '组队记录', icon: 'gamepad' }, { id: 'tool/inspect', label: '状态查询', icon: 'search' }, { id: 'tool/release', label: '版本与限时活动', icon: 'calendar' }]
      : [
          { id: 'tool/inspect', label: '状态查询', icon: 'search' },
          { id: 'action/old_login_reward', label: '五日登录领奖', icon: 'gift' },
          { id: 'action/rebirth_reward', label: '轮回试炼领奖', icon: 'crown' },
          { id: 'action/wish_prev_reward', label: '许愿上期领奖', icon: 'sparkles' },
          ...TOOLS.map(tool => ({ id: 'tool/' + tool.id, label: tool.label, icon: tool.icon })),
        ];
    if (product && catalog.groups.length) {
      const tool = id => advanced.find(item => item.id === 'tool/' + id);
      return [
        {title:'今日与玩法', items:[
          {id:'today', label:'今日任务', icon:'today', count:plan.length},
          tool('farm'), tool('clear'), ...(ui.taskMap.has('RUN_HALO_SOLO') ? [tool('halo')] : []), ...(showTeamTool() ? [tool('manhuang-team')] : []), tool('boat')
        ]},
        {title:'查询与记录', items:[tool('inspect'),tool('release'),{id:'history',label:'执行记录',icon:'history'}]}
      ];
    }
    return [
      {
        title: '工作台',
        items: [
          { id: 'today', label: '今日任务', icon: 'today', count: plan.length },
          { id: 'history', label: '执行记录', icon: 'history', count: runs.length || null },
        ],
      },
      {
        title: '任务与关卡',
        items: catalog.groups.map((group, index) => ({
          id: 'task/' + group.id, label: group.original_title || group.title, icon: TASK_ICONS[index % TASK_ICONS.length],
          count: group.tasks.filter(k => selected.has(k)).length + '/' + group.tasks.length,
          ratio: true,
        })),
      },
      {
        title: product ? '账号数据' : '进阶玩法',
        items: advanced,
      },
    ];
  }
  function renderNav() {
    const active = ['task', 'tool', 'action'].includes(ui.view.kind) ? ui.view.kind + '/' + ui.view.id : ui.view.kind;
    $('#sideNav').innerHTML = navItems().map(section => `
      <div class="nav-group">
        <div class="nav-group-title">${esc(section.title)}</div>
        ${section.items.map(item => `
          <button type="button" class="nav-item ${active === item.id ? 'is-active' : ''}" title="${esc(item.label)}" data-nav="${esc(item.id)}" ${active === item.id ? 'aria-current="page"' : ''}>
            ${icon(item.icon, 20)}
            <span class="nav-label">${esc(item.label)}</span>
            ${item.count !== null && item.count !== undefined ? `<span class="nav-badge ${item.ratio ? 'ratio' : ''}">${esc(item.count)}</span>` : ''}
          </button>`).join('')}
      </div>`).join('');
  }

  function runStatus() {
    const run = ui.boot.active_run;
    if (run) {
      const real = run.mode === 'legacy_real';
      return { tone: 'running', title: real ? '真实执行中' : '正在演练', sub: real ? `${run.completed} / ${run.total} 项 · 请勿操作同一账号` : `${run.completed} / ${run.total} 项`, running: true };
    }
    const last = ui.boot.logs[ui.boot.logs.length - 1];
    const record = ui.boot.runs[0];
    if (queryRunning()) {
      return { tone: 'running', title: '只读查询中', sub: `${ui.boot.query.label} · 不改存档`, running: false, querying: true };
    }
    if (farmRunning()) {
      const farm = ui.boot.farm;
      return { tone: 'running', title: '真实主线刷图中', sub: `${farm.stage.name} · 已确认 ${farm.completed} / ${farm.total} 次 · 请勿操作同一账号`, running: true };
    }
    if (actionRunning()) {
      const action = ui.boot.action;
      const sub = action.status === 'running' ? '核对领取前状态 · 尚未提交' : action.status === 'submitting' ? '已发送一次请求 · 请勿重复操作' : actionKind(action) === 'rebirth' ? '已收到回包 · 正在核对阶段标记' : actionKind(action) === 'wish' ? '已收到回包 · 正在核对结算记录' : '已收到回包 · 正在核对到账';
      return { tone: 'running', title: '受控领奖处理中', sub: `${action.label} · ${sub}`, running: false, acting: true };
    }
    const viewedAction = ui.view.kind === 'action' ? latestAction(ui.view.id) : ui.boot.action;
    if (viewedAction && ['done', 'skipped', 'unknown', 'failed', 'stopped'].includes(viewedAction.status)) {
      const action = viewedAction;
      if (action.status === 'done') return { tone: 'done', title: actionKind(action) === 'wish' ? '上期结算已确认' : '受控领奖完成', sub: actionKind(action) === 'rebirth' ? '阶段奖励标记已复核' : actionKind(action) === 'wish' ? '许愿记录 reward 标记已复核' : '奖励到账并已复核', running: false };
      if (action.status === 'skipped') return { tone: 'ready', title: '本次无需领取', sub: '没有发送领奖请求', running: false };
      if (action.status === 'unknown') return { tone: 'error', title: '领奖结果未知', sub: '请先核对游戏内记录，不要连续重试', running: false };
      if (action.status === 'failed') return { tone: 'error', title: '受控领奖未提交', sub: '领取前核对未通过', running: false };
      if (action.status === 'stopped') return { tone: 'stopped', title: '受控领奖已停止', sub: '在提交前取消，未发送请求', running: false };
    }
    if (last?.level === 'success' && last.message.includes('本地演练完成')) {
      return { tone: 'done', title: '演练完成', sub: record ? `${record.completed} 项已走完` : '本轮已走完', running: false };
    }
    if (last?.level === 'success' && last.message.includes('[真实] 本轮结束')) {
      return { tone: 'done', title: '执行完成', sub: record ? `${record.completed} / ${record.total} 项已处理` : '本轮已结束', running: false };
    }
    if (last?.level === 'warn' && last.message.includes('本轮结束') && last.message.includes('失败')) {
      return { tone: 'warn', title: '执行完成 · 有异常', sub: '请核对逐项结果与日志', running: false };
    }
    if (last?.level === 'warn' && last.message.includes('手动停止')) {
      return { tone: 'stopped', title: record?.mode === 'legacy_real' ? '真实执行已停止' : '演练已停止', sub: '进度已记录', running: false };
    }
    if (last?.level === 'warn' && last.message.includes('安全中止')) {
      return { tone: 'stopped', title: '已安全中止', sub: '原执行器保护已触发', running: false };
    }
    if (last?.level === 'error' && last.message.includes('[真实]')) {
      return { tone: 'error', title: '真实执行出错', sub: '请展开运行日志查看原因', running: false };
    }
    if (currentMode() === 'real') {
      const eng = engineInfo();
      return eng.ready
        ? { tone: 'ready', title: '准备就绪', sub: eng.account?.label || '本机账号已就绪', running: false }
        : { tone: 'error', title: '真实模式未就绪', sub: '打开执行设置查看原因', running: false };
    }
    return { tone: 'ready', title: '准备就绪', sub: '尚未开始', running: false };
  }
  function renderSidebarAccount() {
    const btn = $('#accountTrigger');
    if (!btn) return;
    const eng = engineInfo();
    const accounts = ui.boot?.accounts || {};
    const profiles = accounts.profiles || [];
    const label = eng.account?.label || profiles.find(profile => profile.active)?.label || '';
    const available = realProduct() ? accounts.available === true && profiles.length > 0 : true;
    const avatar = $('#accountTriggerAvatar');
    // The compact account card is also the brand anchor: keep the original
    // crescent-and-star mark, painted from a vector at the native DPI.
    if (avatar) avatar.innerHTML = '<svg viewBox="0 0 48 48" width="24" height="24" aria-hidden="true"><path d="M34.5 27.6A13.3 13.3 0 0 1 19 12a13.4 13.4 0 1 0 15.5 15.6Z" fill="currentColor"/><circle cx="31.5" cy="15" r="2" fill="currentColor" opacity=".78"/></svg>';
    const arrow = $('#accountTriggerChevron');
    if (arrow) arrow.innerHTML = icon('chevronRight', 15);
    const splitAt = label.indexOf(' · ');
    const accountName = splitAt > 0 ? label.slice(0, splitAt) : label;
    const accountContext = splitAt > 0 ? label.slice(splitAt + 3) : '';
    const product = realProduct();
    $('#sidebarAccount').textContent = product
      ? (label || (eng.ready ? '未检测到账号' : '等待内置引擎'))
      : (accountName || (eng.ready ? '未检测到账号' : '等待内置引擎'));
    btn.querySelector('.account-trigger-kicker').textContent = product
      ? '懒月工作台 · 当前账号'
      : (accountContext ? `当前账号 · ${accountContext}` : '当前账号');
    btn.disabled = !available;
    btn.classList.toggle('is-offline', !eng.ready || !label);
    btn.setAttribute('aria-label', available ? `当前账号 ${label || '本机账号'}，打开账号中心切换` : '账号中心暂不可用');
    btn.title = available ? '本机已保存的登录会话 · 点击切换账号' : (accounts.reason || '尚未读取本机账号');
    const foot = $('#engineFootLabel');
    if (foot) foot.textContent = realProduct() ? (eng.ready ? '内置引擎在线' : '内置引擎未就绪') : '工作台';
  }
  function renderTopbar() {
    const status = runStatus();
    const realMode = currentMode() === 'real';
    const runningMode = ui.boot.active_run?.mode;
    $('#versionTag').textContent = 'v' + ui.boot.version;
    $('#versionFoot').textContent = 'v' + ui.boot.version;
    $('#modeName').textContent = realMode ? '真实执行' : '本地演练';
    $('#footMode').textContent = realMode ? '真实模式' : '本地演练';
    $('#modeIcon').innerHTML = icon(realMode ? 'bolt' : 'shield', 21);
    $('#modeIcon').classList.toggle('is-real', realMode);
    $('#settingsIco').innerHTML = icon('sliders', 18);
    renderSidebarAccount();
    $('#stateDot').className = 'state-dot ' + status.tone;
    $('#stateTitle').textContent = status.title;
    $('#stateSub').textContent = status.sub;
    const start = $('#startBtn');
    start.classList.toggle('btn-danger', status.running);
    start.classList.toggle('btn-primary', !status.running);
    start.classList.toggle('btn-real', realMode && !status.running);
    $('#startIco').innerHTML = icon(status.running ? 'stop' : 'play', 18);
    const realRunning = runningMode === 'legacy_real';
    const stopLabel = realRunning ? '停止真实执行' : '停止演练';
    const goLabel = realMode ? `开始今日任务 · ${(ui.boot.plan || []).length} 项` : '开始执行';
    $('#startLabel').textContent = status.running ? stopLabel : goLabel;
    start.disabled = !!status.querying || !!status.acting;
    // Execution starts from the current task desk only. While something is
    // already running, keep the stop control reachable from every page.
    start.hidden = !status.running && !['today', 'task'].includes(ui.view.kind);
    if (status.querying) $('#startLabel').textContent = '只读查询中';
    if (status.acting) $('#startLabel').textContent = '受控领奖中';
    start.setAttribute('aria-label', status.querying || status.acting ? `${status.title}，暂时不能启动任务` : status.running ? stopLabel : goLabel);
  }

  function renderAll() {
    if (realProduct()) {
      const { kind, id } = ui.view;
          const valid = (kind === 'task' && ui.groupMap.has(id)) || kind === 'history' || (kind === 'tool' && (['inspect', 'farm', 'release', 'clear', 'boat', 'manhuang-team'].includes(id) && (id !== 'manhuang-team' || showTeamTool()) || (id === 'halo' && ui.taskMap.has('RUN_HALO_SOLO'))));
      if (!valid) {
        ui.view = { kind: 'today', id: 'today' };
        if (location.hash !== '#today') history.replaceState(null, '', '#today');
      }
    }
    renderNav();
    renderTopbar();
    renderMain();
    renderLogDock();
    renderDrawer();
    if (ui.modal) renderModal();
  }
  function renderChromeOnly() {
    renderNav();
    renderTopbar();
    renderLogDock();
  }

  // ───────────────────────────── Today page ─────────────────────────────
  // The daily desk is intentionally derived from task keys, not from the
  // historical internal groups (日常1/日常2/成长任务…). Those groups stay in
  // the bootstrap API for compatibility, while the player sees game-facing
  // sections that work for both the saved plan and the complete catalogue.
  const TASK_DESK_SECTIONS = Object.freeze([
    { id: 'gift', label: '福利领取', icon: 'gift', tone: 'blue', hint: '签到、祝福与免费礼包',
      keys: ['RUN_FLUSHOU', 'RUN_VIP_GIFT', 'RUN_MONTHCARD_REWARD', 'RUN_FAIRY_REWARD', 'RUN_LIVENESS', 'RUN_DEVOTE', 'RUN_SHANFA_LIKE', 'RUN_WEEKEND_BUFF', 'RUN_WEEKEND_ONLINE', 'RUN_LANDING_NEW', 'RUN_NOVICE_GIFT', 'RUN_GROWTH_BUFF', 'RUN_PERMANENT_FASHION', 'RUN_FASHION_ONLINE'] },
    { id: 'growth', label: '养成与成长', icon: 'sprout', tone: 'mint', hint: '炼丹、派遣、师徒与成长任务',
      keys: ['RUN_STOVE', 'RUN_APPRENTICE_LEARN', 'RUN_APPRENTICE_TEACH', 'RUN_ACCEPT_DAILY_TASKS', 'RUN_TIME_ENERGY', 'RUN_FAIRY_FEED', 'RUN_PET_COLLECT', 'RUN_GROWTH_DUNGEON', 'RUN_GROWTH_MANHUANG', 'RUN_GROWTH_HALO', 'RUN_GROWTH_DAN', 'RUN_GROWTH_POINT', 'RUN_GROWTH_ACCEPTALL', 'RUN_GROWTH_CLAIM_ONLY', 'RUN_WHITE_DRAGON'] },
    { id: 'dungeons', label: '日常副本', icon: 'swords', tone: 'sky', hint: '每日免费次数与常规副本',
      keys: ['RUN_FOREST', 'RUN_WANXIANG', 'RUN_NINE_TOWER', 'RUN_PET_TOWER', 'RUN_TEN', 'RUN_SKY', 'RUN_PET_PVE_FIRST', 'RUN_PET_PVE_DAILY', 'RUN_ELITE_STONE', 'RUN_ELITE_FREE', 'RUN_NIGHTMARE_FREE', 'RUN_FREE_MAZE'] },
    { id: 'weekly', label: '周常挑战', icon: 'shield', tone: 'indigo', hint: '蛮荒、十绝阵、星斗与镇妖塔',
      keys: ['RUN_MANHUANG', 'RUN_HALO_SOLO', 'RUN_DEMON_TOWER2', 'RUN_STAR_MAZE', 'RUN_NIGHTMARE_SKY'] },
    { id: 'events', label: '限时活动', icon: 'flame', tone: 'amber', hint: '随官方版本开放的挑战与领奖',
      keys: ['RUN_ACT_GM', 'RUN_ACT_XTANG', 'RUN_ACT_XLONG', 'RUN_BEAST_INVASION', 'RUN_ANCIENT_FORMULA', 'RUN_RELIC_TREASURE', 'RUN_CELEBRATION'] },
    { id: 'arena', label: '竞技对战', icon: 'target', tone: 'violet', hint: '竞技场、斗宠与每周报名',
      keys: ['RUN_ARENA', 'RUN_PET_ARENA', 'RUN_ARENA_SIGNUP', 'RUN_PET_ARENA_SIGNUP', 'RUN_ARENA_REWARD', 'RUN_PET_ARENA_REWARD'] },
    { id: 'draw', label: '抽奖与许愿', icon: 'gem', tone: 'rose', hint: '免费档位的抽奖与结算',
      keys: ['RUN_CLOUD_LADDER', 'RUN_WISH_POOL_REWARD'] },
  ]);
  const TASK_DESK_OTHER = Object.freeze({ id: 'other', label: '更多任务', icon: 'layers', tone: 'slate', hint: '等待归类的游戏任务', keys: [] });
  function taskDeskSection(key) {
    return TASK_DESK_SECTIONS.find(section => section.keys.includes(key)) || TASK_DESK_OTHER;
  }
  function taskDeskMatches(task, query) {
    if (!query) return true;
    return [displayTaskName(task), task.label, task.original_name, task.note, task.original_note, task.key, task.short_summary]
      .some(value => String(value || '').toLowerCase().includes(query));
  }
  const TASK_LAST_RESULT = {
    done: ['上次已完成', 'done'], skipped: ['上次已跳过', 'skipped'], failed: ['上次未完成', 'failed'],
    stopped: ['上次已停止', 'stopped'], pending: ['上次未执行', 'pending']
  };
  function taskDeskLastResult(key) {
    const run = (ui.boot?.runs || []).find(item => (item.tasks || []).some(task => task.key === key));
    const row = run?.tasks?.find(task => task.key === key);
    const meta = row && TASK_LAST_RESULT[row.status];
    if (!meta) return '';
    return `<small class="tc-last-result is-${meta[1]}" title="最近一次包含该任务的执行记录">${meta[0]}</small>`;
  }
  function taskDeskRowsHTML(tasks) {
    const selected = planSet();
    const running = isRunning();
    const realMode = currentMode() === 'real';
    const supported = realKeys();
    const activeTasks = running ? (ui.boot.active_run?.tasks || []) : [];
    const queueKeys = running ? displayedPlan() : [];
    const statusLabels = { pending: '待执行', active: '执行中', done: '已完成', skipped: '已跳过', failed: '未完成', stopped: '已停止' };
    return tasks.map(task => {
      const key = task.key;
      const on = selected.has(key);
      const section = taskDeskSection(key);
      const conflict = on ? realConflictFor(key) : null;
      const unavailable = realMode && !supported.has(key);
      const warning = task.paid || /点券|付费|元宝|消耗材料/.test(task.note || '');
      const locked = running || (!on && unavailable);
      const description = conciseTasks[key]?.[1] || task.short_summary || task.note || '按官方规则处理';
      const policy = policyButton(task, true) || '<span class="tc-policy-default">官方默认设置</span>';
      const runTask = running ? activeTasks[queueKeys.indexOf(key)] : null;
      const runLabel = runTask ? statusLabels[runTask.status] || '' : '';
      let runControl = '<span class="tc-run-muted" aria-hidden="true">—</span>';
      if (running) {
        if (runTask) runControl = `<span class="tc-run-state is-${esc(runTask.status)}"><i></i>${esc(runLabel || '已排队')}</span>`;
      } else if (on) {
        const runTitle = unavailable ? `「${displayTaskName(task)}」尚未适配真实执行` : `只运行「${displayTaskName(task)}」并按当前策略执行，不会带上其他已勾选任务`;
        runControl = `<div class="tc-run-cell"><button type="button" class="tc-run-btn" data-action="run-single" data-key="${esc(key)}" title="${esc(runTitle)}" ${unavailable ? 'disabled' : ''}>${icon('play', 12)}<span>单项执行</span></button>${taskDeskLastResult(key)}</div>`;
      }
      return `<div class="tc-row ${on ? 'is-selected' : ''} ${conflict ? 'has-conflict' : ''} ${task.paid ? 'has-cost' : ''}" data-task-key="${esc(key)}">
        <span class="tc-row-icon tc-tone-${section.tone}" title="${esc(section.label)}">${icon(section.icon, 18)}</span>
        <div class="tc-task-copy">
          <div class="tc-task-title"><strong>${esc(displayTaskName(task))}</strong>
            ${task.paid ? '<span class="tc-badge tc-badge-cost">可能耗点券</span>' : warning && !realProduct() ? '<span class="tc-badge tc-badge-soft">留意消耗</span>' : ''}
            ${realMode ? (supported.has(key) ? (conflict ? '<span class="tc-badge tc-badge-warn">需二选一</span>' : '') : '<span class="tc-badge tc-badge-muted">仅演练</span>') : ''}
            ${runLabel ? `<span class="tc-badge tc-badge-run">${esc(runLabel)}</span>` : ''}
          </div>
          <p title="${esc(description)}">${esc(description)}</p>
          ${conflict ? `<p class="tc-row-note">${icon('alert', 12)}<span>${esc(conflict.message)}</span></p>` : ''}
        </div>
        <div class="tc-task-policy" title="点击可查看或修改这一项的策略">${policy}</div>
        <div class="tc-task-run">${runControl}</div>
        <div class="tc-task-switch">${switchButton(key, on, locked ? 'is-locked' : '')}</div>
      </div>`;
    }).join('');
  }
  function taskDeskListHTML() {
    const query = String(ui.todayQuery || '').trim().toLowerCase();
    const source = ui.todayScope === 'all'
      ? (ui.boot.catalog.tasks || []).map(task => ui.taskMap.get(task.key) || task)
      : (ui.boot.plan || []).map(key => ui.taskMap.get(key)).filter(Boolean);
    const tasks = source.filter(task => (ui.todayCategory === 'all' || taskDeskSection(task.key).id === ui.todayCategory) && taskDeskMatches(task, query));
    if (tasks.length) {
      // Keep related gameplay together even though the saved plan is stored as
      // a flat, orderable list. Filtering a category shows just that section.
      const picked = planSet();
      return [...TASK_DESK_SECTIONS, TASK_DESK_OTHER].map(section => {
        const grouped = tasks.filter(task => taskDeskSection(task.key).id === section.id);
        if (!grouped.length) return '';
        const countLabel = query ? `${grouped.length} 项结果`
          : ui.todayScope === 'selected' ? `${grouped.length} 项已安排`
          : `${grouped.filter(task => picked.has(task.key)).length}/${grouped.length} 已选`;
        return `<section class="tc-group tc-tone-${section.tone}" aria-label="${esc(section.label)}">
          <header class="tc-group-head">${icon(section.icon, 14)}<strong>${esc(section.label)}</strong><span>${esc(section.hint)}</span><b>${esc(countLabel)}</b></header>
          ${taskDeskRowsHTML(grouped)}
        </section>`;
      }).join('');
    }
    const chosen = ui.todayCategory === 'all' ? null : TASK_DESK_SECTIONS.find(section => section.id === ui.todayCategory);
    const emptyTitle = query ? '没有找到相符的任务' : ui.todayScope === 'selected' ? (chosen ? `${chosen.label}还没有安排任务` : '今天的清单还是空的') : '这个分区暂时没有任务';
    return `<div class="tc-empty">
      <span class="tc-empty-icon">${icon(query ? 'search' : 'list', 26)}</span>
      <h3>${esc(emptyTitle)}</h3>
      <p>${query ? '换一个关键词，或切换到“全部任务”继续查找。' : '在全部任务里开启需要的玩法，它会自动加入今日计划。'}</p>
      <div class="tc-empty-actions">
        ${ui.todayScope === 'selected' ? `<button type="button" class="tc-btn tc-btn-soft" data-action="tc-show-all">${icon('layers', 15)}查看全部任务</button>` : ''}
        ${!query && !(ui.boot.plan || []).length ? '<button type="button" class="tc-btn tc-btn-soft" data-action="preset" data-preset="default">载入推荐方案</button>' : ''}
      </div>
    </div>`;
  }
  function renderTaskDesk() {
    const tasks = ui.boot.catalog.tasks || [];
    const plan = ui.boot.plan || [];
    const picked = new Set(plan);
    if (!['selected', 'all'].includes(ui.todayScope)) ui.todayScope = 'selected';
    if (ui.todayCategory !== 'all' && !TASK_DESK_SECTIONS.some(section => section.id === ui.todayCategory)) ui.todayCategory = 'all';
    const total = tasks.length;
    const percent = total ? Math.max(0, Math.min(100, Math.round(plan.length / total * 100))) : 0;
    const countFor = keys => {
      const present = keys.filter(key => ui.taskMap.has(key));
      return { picked: present.filter(key => picked.has(key)).length, total: present.length };
    };
    const allCounts = countFor(tasks.map(task => task.key));
    const categoryButtons = [{ id: 'all', label: '全部', icon: 'layers', tone: 'slate', count: allCounts }, ...TASK_DESK_SECTIONS.map(section => ({ ...section, count: countFor(section.keys) }))].map(section => `
      <button type="button" class="tc-cat ${ui.todayCategory === section.id ? 'is-active' : ''} tc-tone-${section.tone}" data-action="tc-category" data-category="${esc(section.id)}" aria-pressed="${ui.todayCategory === section.id}">
        ${icon(section.icon, 15)}<span>${esc(section.label)}</span><b>${section.count.picked}/${section.count.total}</b>
      </button>`).join('');
    const otherPresent = tasks.some(task => taskDeskSection(task.key).id === 'other');
    const initialRow = taskDeskListHTML();
    const scope = ui.todayScope;
    const env = engineInfo();
    return `
      <div class="page tc-page">
        <header class="tc-hero">
          <div class="tc-hero-copy">
            <div class="tc-eyebrow"><span></span>DAILY DESK · 今日安排</div>
            <h2>今日任务</h2>
            <p>${ui.boot.routine_scope?.active ? `存档 ${displaySlot(ui.boot.routine_scope.slot)} · ` : ''}勾选今天要做的玩法，设置次数或关卡。可以只执行一项，也可以从右上角开始整份计划；执行前都会再次确认。</p>
          </div>
          <div class="tc-day-meter" aria-label="今日计划已选 ${plan.length} 项，共 ${total} 项">
            <div class="tc-ring" style="--p:${percent}%"><span>${plan.length}</span></div>
            <div class="tc-ring-copy"><strong>今日已安排</strong><span>共 ${total} 项可选玩法</span></div>
          </div>
        </header>
        <section class="tc-board" aria-label="任务计划">
          <div class="tc-toolbar">
            <div class="tc-scope" role="tablist" aria-label="任务范围">
              <button type="button" role="tab" aria-selected="${scope === 'selected'}" class="tc-scope-btn ${scope === 'selected' ? 'is-active' : ''}" data-action="tc-scope" data-scope="selected">${icon('circleCheck', 16)}今日计划<b>${plan.length}</b></button>
              <button type="button" role="tab" aria-selected="${scope === 'all'}" class="tc-scope-btn ${scope === 'all' ? 'is-active' : ''}" data-action="tc-scope" data-scope="all">${icon('list', 16)}全部任务<b>${total}</b></button>
            </div>
            <label class="tc-search">${icon('search', 17)}<input type="search" id="taskCenterSearch" value="${esc(ui.todayQuery)}" placeholder="搜索任务、副本或策略…" autocomplete="off" aria-label="搜索当前范围内的任务"></label>
            <label class="tc-plan-picker">
              <span class="sr-only">快速方案</span>
              ${icon('sparkles', 15)}
              <select data-plan-preset aria-label="快速方案">
                <option value="" selected>快速方案</option>
                <option value="default">恢复推荐方案 · ${ui.boot.catalog.default_plan?.length || 0} 项</option>
                <option value="original">推荐默认方案 · ${ui.boot.catalog.original_default_plan?.length || 0} 项</option>
                ${env.starter_plan?.length ? `<option value="realstarter">真实上手方案 · ${env.starter_plan.length} 项</option>` : ''}
                <option value="none">清空今日计划</option>
              </select>
              ${icon('chevronDown', 13)}
            </label>
          </div>
          <div class="tc-cats" role="group" aria-label="按游戏玩法筛选">
            ${categoryButtons}
            ${otherPresent ? `<button type="button" class="tc-cat tc-tone-slate ${ui.todayCategory === 'other' ? 'is-active' : ''}" data-action="tc-category" data-category="other">${icon('layers', 15)}<span>更多任务</span><b>${tasks.filter(task => taskDeskSection(task.key).id === 'other' && picked.has(task.key)).length}/${tasks.filter(task => taskDeskSection(task.key).id === 'other').length}</b></button>` : ''}
          </div>
          <div class="tc-list-head" aria-hidden="true"><span>玩法</span><span>当前策略</span><span>单项执行</span><span>启用</span></div>
          <div class="tc-list" id="taskCenterList">${initialRow}</div>
          <footer class="tc-board-foot">
            <span class="tc-saved-dot"></span><span>计划已随当前角色保存</span>
            <i></i><span>${scope === 'selected' ? `正在查看今日已选 ${plan.length} 项` : `正在查看全部 ${total} 项，开启即加入计划`}</span>
            <span class="tc-foot-tip">${icon('shield', 14)}单项执行只运行该项；可能产生消耗的项目会单独标明</span>
          </footer>
        </section>
      </div>`;
  }
  function renderToday() { return renderTaskDesk(); }

  function briefNote(task) {
    if (!task.note) return '';
    if (!task.options?.length || task.paid || /点券|付费|元宝|消耗材料/.test(task.note))
      return `<p class="card-note">${esc(task.note)}</p>`;
    return `<details class="ly-note"><summary>说明</summary>${esc(task.note)}</details>`;
  }
  const conciseTasks = {
    RUN_WEEKEND_BUFF:['周末双倍加成','周五至周日 · 第 1 档，90 分钟'],
    RUN_WEEKEND_ONLINE:['周末在线领奖','周五至周日 · 2 / 5 / 10 / 20 分钟及累计礼包'],
    RUN_ARENA:['竞技场','需本周已报名 · 仅免费次数'],
    RUN_PET_ARENA:['斗宠大会','需已报名、已布阵 · 仅免费次数'],
    RUN_RELIC_TREASURE:['遗迹寻宝领奖','仅领已完成任务，不消耗残页'],
    RUN_STAR_MAZE:['星斗幻境','免费翡翠周箱'],
    RUN_FASHION_ONLINE:['永久时装领奖','在线满 20 分钟'],
    RUN_TIME_ENERGY:['时光能量寻回','免费普通寻回'],
    RUN_ARENA_SIGNUP:['竞技场报名','仅报名，不挑战'],
    RUN_PET_ARENA_SIGNUP:['斗宠大会报名','需已布阵 · 仅报名']
  };
  function displayTaskName(task) {
    if (realProduct() && conciseTasks[task.key]) return conciseTasks[task.key][0];
    if (task.key==='RUN_ACCEPT_DAILY_TASKS') return '精英每日任务';
    if (task.key==='RUN_TIME_ENERGY' && realProduct()) return '时光能量寻回';
    if (task.key==='RUN_MANHUANG') return '蛮荒 · 单人宝箱';
    return task.label;
  }
  function policyButton(task, compact = false) {
    if(realProduct() && task.key==='RUN_TIME_ENERGY' && savedOptions(task).action!=='exchange')
      return '<span class="policy-fixed">免费寻回</span>';
    if (task.options?.length) {
      const summary = clientSummary(task, savedOptions(task));
      return `<button type="button" class="policy-btn ${compact ? 'compact' : ''}" data-action="open-options" data-key="${esc(task.key)}" title="展开策略：${esc(summary)}">
        ${icon('sliders', 14)}<span>${compact ? '' : '策略：'}${esc(summary)}</span>${icon('chevronRight', 13)}
      </button>`;
    }
    const policyText = task.short_summary || '固定执行策略';
    // A fixed task already shows its original description above. Do not print
    // the very same sentence a second time as a pretend "policy" strip.
    if (policyText.trim() === String(task.note || '').trim()) return '';
    return `<span class="policy-fixed ${compact ? 'compact' : ''}" title="${esc(policyText)}">${icon('shield', 13)}<span>${esc(policyText)}</span></span>`;
  }
  function switchButton(taskKey, on, extraClass = '') {
    return `<button type="button" class="switch ${on ? 'is-on' : ''} ${extraClass}" data-action="toggle-task" data-key="${esc(taskKey)}" role="switch" aria-checked="${on ? 'true' : 'false'}" aria-label="${on ? '从计划移除' : '加入计划'}：${esc(ui.taskMap.get(taskKey)?.label || taskKey)}"><span></span></button>`;
  }
  function renderTodayLegacy() {
    const { plan, catalog } = ui.boot;
    const selected = new Set(plan);
    const running = isRunning();
    const realMode = currentMode() === 'real';
    const eng = engineInfo();
    const supported = realKeys();
    const realCount = plan.filter(key => supported.has(key)).length;
    const conflicts = realMode ? realConflictNotes(plan) : [];
    const locked = running ? 'is-locked' : '';
    const byGroup = catalog.groups.map((g, gi) => ({ group: g, gi, tasks: plan.map(k => ui.taskMap.get(k)).filter(t => t && t.group_id === g.id) })).filter(x => x.tasks.length);
    const groupsHTML = byGroup.length ? byGroup.map(({ group, gi, tasks }) => `
      <section class="task-group">
        <header class="group-head">
          <span class="mini-icon tone-${TASK_TONES[gi % 6]}">${icon(TASK_ICONS[gi % 6], 18)}</span>
          <h3>${esc(group.original_title)}</h3>
          <span class="group-count">${tasks.length} 项已选</span>
          <button type="button" class="link-btn" data-nav="task/${group.id}">管理本页 ${icon('chevronRight', 13)}</button>
        </header>
        <div class="task-rows">
          ${tasks.map(task => {
            const conflict = conflicts.find(item => item.keys.includes(task.key));
            return `
            <div class="task-row ${conflict ? 'has-conflict' : ''}">
              <div class="task-copy">
                <div class="task-title-line"><strong>${esc(displayTaskName(task))}</strong>${realMode ? (supported.has(task.key) ? `${conflict ? '<span class="cap-tag conflict">需二选一</span>' : ''}` : '<span class="cap-tag muted">仅演练</span>') : ''}</div>
                ${briefNote(task)}
                ${conflict ? `<div class="task-conflict">${icon('alert', 14)}<span>${esc(conflict.message)}</span></div>` : ''}
                ${policyButton(task) ? `<div class="task-foot">${policyButton(task)}</div>` : ''}
              </div>
              ${switchButton(task.key, true, locked)}
            </div>`;
          }).join('')}
        </div>
      </section>`).join('') : `
      <section class="panel empty-plan">
        <span class="empty-icon">${icon('list', 28)}</span>
        <h3>今天的清单还是空的</h3>
        <p>先从任务库里挑几项，或者一键载入推荐方案。</p>
        <div class="empty-actions"><button type="button" class="btn btn-primary btn-small" data-nav="task/daily-1">去任务库挑选</button><button type="button" class="btn btn-secondary btn-small" data-action="preset" data-preset="default">载入推荐组合</button></div>
      </section>`;

    const queuePlan = displayedPlan();
    const pinGroups = realExecutionGroups();
    const pinnedKeys = new Set(realMode && !running ? [...(pinGroups.prepare || []), ...(pinGroups.finish || [])] : []);
    const movablePlan = queuePlan.filter(key => !pinnedKeys.has(key));
    const queueHTML = queuePlan.map((key, index) => {
      const task = ui.taskMap.get(key);
      const runTask = ui.boot.active_run?.tasks?.[index];
      const state = runTask ? ({ active: 'is-active', done: 'is-done', stopped: 'is-stopped', skipped: 'is-skipped', failed: 'is-failed' }[runTask.status] || '') : '';
      const detail = runTask && ['failed', 'skipped'].includes(runTask.status) && runTask.message ? ` · ${runTask.message}` : '';
      const sub = clientSummary(task, savedOptions(task)) + detail;
      const movable = movablePlan.includes(key);
      const moveIndex = movablePlan.indexOf(key);
      return `<div class="queue-item ${state}" ${runTask?.message ? `title="${esc(runTask.message)}"` : ''}>
        <span class="q-num">${String(index + 1).padStart(2, '0')}</span>
        <div class="q-copy"><strong>${esc(task.label)}</strong><span>${esc(sub)}</span></div>
        ${running ? '' : `<div class="q-actions" ${pinnedKeys.has(key) ? 'title="原执行器固定顺序项，不能在此调整"' : ''}><button type="button" data-action="move-task" data-key="${esc(key)}" data-dir="-1" aria-label="上移 ${esc(task.label)}" ${!movable || moveIndex === 0 ? 'disabled' : ''}>${icon('up', 15)}</button><button type="button" data-action="move-task" data-key="${esc(key)}" data-dir="1" aria-label="下移 ${esc(task.label)}" ${!movable || moveIndex === movablePlan.length - 1 ? 'disabled' : ''}>${icon('down', 15)}</button></div>`}
      </div>`;
    }).join('') || `<div class="queue-empty"><span>${icon('list', 24)}</span><p>还没有排队项目</p></div>`;

    return `
      <div class="page today-page">
        <div class="page-head">
          <div class="page-heading">

            <h2>今日任务</h2>
            <p>${realProduct() ? `${ui.boot.routine_scope?.active?'存档 '+displaySlot(ui.boot.routine_scope.slot)+' · ':''}所有账号与存档共享` : realMode ? `已选 ${realCount} 项可真实执行、${plan.length - realCount} 项仅演练；每个策略单独保存。` : `从原版 ${catalog.tasks.length} 项开关里挑出今天的组合；每个策略单独保存，右侧按顺序查看。`}</p>
          </div>
          <div class="count-pill">${icon('circleCheck', 18)}<span>已选 <strong>${plan.length}</strong> 项</span><i>/</i><span>共 ${catalog.tasks.length} 项</span></div>
        </div>
        <div class="plan-toolbar">
          <div class="preset-bar">
            <span class="toolbar-caption">快速方案</span>
            <button type="button" class="soft-chip" data-action="preset" data-preset="default">${icon('sparkles', 14)}推荐上手 · ${catalog.default_plan.length}</button>
            <button type="button" class="soft-chip" data-action="preset" data-preset="original">${icon('book', 14)}推荐默认 · ${catalog.original_default_plan.length}</button>
            ${realMode ? `<button type="button" class="soft-chip real-preset" data-action="preset" data-preset="realstarter">${icon('bolt', 14)}真实上手 · ${eng.starter_plan?.length || 0}</button>` : ''}
            <button type="button" class="soft-chip ghost" data-action="preset" data-preset="none">${icon('rotate', 14)}清空</button>
          </div>

        </div>
        ${conflicts.length ? `<div class="plan-warning" role="status">${icon('alert', 18)}<div><strong>真实执行前，有 ${conflicts.length} 组重叠项需要二选一</strong>${conflicts.map(item => `<p>${esc(item.message)}</p>`).join('')}</div></div>` : ''}
        <div class="today-grid">
          <div class="stack">${groupsHTML}</div>
          <aside class="queue-panel" aria-label="执行清单">
            <div class="queue-head">
              <div class="queue-title">${icon('list', 20)}<h3>执行清单</h3></div>
              <span class="queue-count">${plan.length} 项</span>
            </div>
            <p class="queue-sub">${running ? (activeReal() ? `${realProduct() ? '真实引擎' : '任务引擎'}正在按顺序处理` : '正在按顺序演练') : plan.length ? (realMode ? '前置项最先、收尾项最后；只需调整中间项' : '将按以下顺序执行，可上下调整') : '从左侧或任务库添加项目'}</p>
            <div class="queue-list ${running ? 'running' : ''}">${queueHTML}</div>
            <div class="tip-box ${realMode ? 'real-tip' : ''}">
              <span class="tip-icon">${icon('info', 17)}</span>
              ${realMode ? `<div><strong>使用当前角色</strong><p>${eng.ready ? (running ? `正在使用${realProduct() ? '内置真实引擎' : '任务执行器'}处理任务；请勿同时操作同一账号。` : realProduct() ? `开始前请核对角色与消耗。` : `仅 ${eng.real_tasks?.length || 0} 项已适配真实执行；会登录本机账号并发送游戏请求。未适配项请移除或切回演练。`) : `${realProduct() ? '内置真实引擎' : '真实执行环境'}尚未就绪：${esc((eng.issues || []).join('；') || '请打开执行设置检查。')}`}</p></div>` : `<div><strong>当前为本地演练</strong><p>${running ? '正在走演练队列，不会连接游戏或消耗点券。' : '“开始执行”只检查顺序、状态与日志。需要操作真实任务时，可在执行设置中切换为真实执行。'}</p></div>`}
            </div>
          </aside>
        </div>
      </div>`;
  }

  // ───────────────────────────── Task library pages ─────────────────────────────
  function ensureFilter(groupId) {
    if (!ui.filters[groupId]) ui.filters[groupId] = { sub: 'all', q: '' };
    return ui.filters[groupId];
  }
  function subsectionsFor(groupId, allKeys) {
    let subs = SUBSECTIONS[groupId] || SUBSECTION_LABELS[groupId] || [];
    const assigned = new Set(subs.flatMap(s => s.keys));
    const missing = allKeys.filter(k => !assigned.has(k));
    const data = subs.map(s => ({ ...s, keys: s.keys.filter(k => allKeys.includes(k)) }));
    if (missing.length) data.push({ id: 'other', label: '其他', keys: missing });
    return data.filter(s=>s.keys.length);
  }
  const quickTasks = new Set(['RUN_FLUSHOU','RUN_PET_TOWER','RUN_DEMON_TOWER2','RUN_NIGHTMARE_SKY','RUN_ACT_XTANG','RUN_ACT_XLONG']);
  function quickOption(task) {
    if (!task || !quickTasks.has(task.key) || task.paid || task.options?.length !== 1) return;
    const opt = task.options[0];
    if (opt.type === 'choice' && !opt.visible_if?.length && opt.choices?.length &&
        opt.choices.some(c=>String(c.value) === String(savedOptions(task)[opt.key]))) return opt;
  }
  function pickOptions(task, warning) {
    if (realProduct() && task.key==='RUN_TIME_ENERGY' && savedOptions(task).action!=='exchange') return '免费普通寻回';
    if (realProduct() && !task.options?.length && conciseTasks[task.key]) return esc(conciseTasks[task.key][1]);
    const opt = quickOption(task);
    if (!opt) return task.options?.length ? policyButton(task,true)
      : esc(!warning && task.note || task.short_summary || '固定规则');
    const value = savedOptions(task)[opt.key];
    return `<div class="pick-quick"><select data-quick-choice="${esc(task.key)}" aria-label="${esc(task.label+' · '+opt.label+'，选择后保存')}" ${isRunning() || actionRunning() ? 'disabled':''}>
      ${opt.choices.map(c=>`<option value="${esc(c.value)}" ${String(c.value)===String(value)?'selected':''}>${esc(c.label)}</option>`).join('')}
      </select></div>`;
  }
  function visibleTaskKeys(group) {
    const f = ensureFilter(group.id);
    const eligible = group.tasks.filter(k=>!realProduct() || realSupported(k) || ui.boot.plan.includes(k));
    const subs = subsectionsFor(group.id, eligible);
    if (subs.length <= 1 || !subs.some(sub=>sub.id===f.sub)) f.sub='all';
    let keys = eligible;
    if (f.sub !== 'all') keys = subs.find(s => s.id === f.sub)?.keys || [];
    const q = f.q.trim().toLowerCase();
    if (q) keys = keys.filter(k => {
      const t = ui.taskMap.get(k);
      return [displayTaskName(t), t.label, t.original_name, t.note, t.original_note, t.key, t.short_summary].some(v => String(v || '').toLowerCase().includes(q));
    });
    return f.only ? keys.filter(k => ui.boot.plan.includes(k)) : keys;
  }
  function taskCardsHTML(group) {
    const keys = visibleTaskKeys(group);
    const selected = planSet();
    const only = ensureFilter(group.id).only;
    if (!keys.length) return `<div class="empty-card"><h3>${only ? '当前范围没有已选任务' : '没有匹配的任务'}</h3><button class="link-btn" type="button" data-action="reset-task-filter">显示本组全部任务</button></div>`;
    return `<div class="pick-head"><span>任务名称 · ${keys.length}</span><span>任务选项</span><span>状态</span></div>` + keys.map(key => {
      const task = ui.taskMap.get(key);
      const on = selected.has(key);
      const conflict = on && realConflictFor(key);
      const unavailable = currentMode() === 'real' && !realSupported(key);
      const locked = isRunning() || (!on && unavailable);
      const warning = task.paid || (!conciseTasks[key] && /点券|付费|元宝|消耗材料/.test(task.note || ''));
      return `<article class="pick-row ${on?'picked':''}">
        <div><button type="button" class="pick-task" role="checkbox" aria-checked="${on}" data-key="${esc(key)}" data-action="toggle-task" ${locked?'disabled':''}>
        <i aria-hidden="true">${on ? icon('check',15):''}</i><span>${esc(displayTaskName(task))}</span></button>
        ${task.paid?'<span class="paid-tag">可能耗点券 · 单独勾选</span>':''}
        ${warning && task.note ? `<p class="pick-warning">${esc(task.note)}</p>`:''}
        ${conflict ? `<p class="pick-warning">${esc(conflict.message)}</p>`:''}</div>
        <div class="pick-option" title="${esc(conciseTasks[key] && key!=='RUN_TIME_ENERGY'?task.note || '':'')}">${unavailable?'已停用':pickOptions(task,warning)}</div>
        <span class="pick-status ${conflict || unavailable?'warn':''}">${conflict?'需二选一':unavailable?(on?'请移除':'不可执行'):on?'已加入':'未选'}</span>
      </article>`;
    }).join('');
  }
  function taskChipsHTML(group) {
    const f = ensureFilter(group.id);
    const eligible = group.tasks.filter(k=>!realProduct() || realSupported(k) || ui.boot.plan.includes(k));
    const subs = subsectionsFor(group.id, eligible);
    if (!subs.some(sub=>sub.id===f.sub)) f.sub='all';
    const selected = planSet();
    if (subs.length <= 1) {
      // Keep daily-2 clean: no artificial sub-navigation for four items.
      return '';
    }
    const totalOn = group.tasks.filter(k => selected.has(k)).length;
    return `<button type="button" class="filter-chip ${f.sub === 'all' ? 'is-active' : ''}" data-action="filter-sub" data-group="${group.id}" data-sub="all">全部 <b>${totalOn}/${eligible.length}</b></button>` +
      subs.map(sub => {
        const on = sub.keys.filter(k => selected.has(k)).length;
        return `<button type="button" class="filter-chip ${f.sub === sub.id ? 'is-active' : ''}" data-action="filter-sub" data-group="${group.id}" data-sub="${sub.id}">${esc(sub.label)} <b>${on}/${sub.keys.length}</b></button>`;
      }).join('');
  }
  function renderTaskPage(group) { return renderTaskDesk(); }
  function renderTaskPageLegacy(group) {
    const f = ensureFilter(group.id);
    const selected = planSet();
    const tabs = ui.boot.catalog.groups.filter(g=>!realProduct() || g.tasks.some(k=>realSupported(k)||selected.has(k))).map(g => {
      const label = ({'daily-1':'日常任务','daily-2':'福利与派遣',weekly:'周常与领奖'})[g.id] || g.original_title || g.title;
      return `<button type="button" data-nav="task/${esc(g.id)}" ${group.id === g.id?'aria-current="page"':''}>${esc(label)} <b>${g.tasks.filter(k=>selected.has(k)).length}</b></button>`;
    }).join('');
    return `
      <div class="page task-page">
        <div class="pick-title"><h2>一键日常</h2><button type="button" class="link-btn" data-nav="today">查看今日任务 · ${ui.boot.plan.length} 项 ${icon('chevronRight',14)}</button></div>
        <nav class="pick-tabs" aria-label="日常分类">${tabs}</nav>
        <div class="task-toolbar">
          <button type="button" class="filter-chip ${f.only?'is-active':''}" aria-pressed="${!!f.only}" data-action="only-picked">只看已选</button>
          <label class="search-box">${icon('search', 18)}<input type="search" id="taskSearch" data-search-group="${group.id}" value="${esc(f.q)}" placeholder="搜索任务名称、说明或编号…" aria-label="搜索本页任务" autocomplete="off"></label>
          <button type="button" class="btn btn-secondary btn-small" data-action="select-group" data-group="${group.id}" data-mode="all">${icon('check', 16)}全选可用项</button>
          <button type="button" class="btn btn-secondary btn-small subtle" data-action="select-group" data-group="${group.id}" data-mode="none">${icon('rotate', 15)}取消勾选</button>
        </div>
        <div class="filter-row" id="taskChips">${taskChipsHTML(group)}</div>
        
        <div class="pick-grid" id="taskGrid">${taskCardsHTML(group)}</div>
      </div>`;
  }

  // ───────────────────────────── History page ─────────────────────────────
  function fmtDate(iso, withDate = true) {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return '--:--:--';
    const p = n => String(n).padStart(2, '0');
    const time = `${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
    return withDate ? `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${time}` : time;
  }
  function runDuration(run) {
    if (!run.ended_at) return '进行中';
    const ms = new Date(run.ended_at).getTime() - new Date(run.started_at).getTime();
    return Number.isFinite(ms) ? (Math.max(0, ms) / 1000).toFixed(1) + ' 秒' : '—';
  }
  function renderHistory() {
    const runs = ui.boot.runs;
    const cards = runs.map(run => {
      const real = run.mode === 'legacy_real';
      let label = '进行中', tone = 'running', iconName = 'play';
      if (run.status === 'completed' && run.result === 'completed_with_issues') {
        label = '完成 · 有异常'; tone = 'warn'; iconName = 'alert';
      } else if (run.status === 'completed') {
        label = real ? '执行完成' : '演练完成'; tone = 'done'; iconName = 'circleCheck';
      } else if (run.status === 'stopped') {
        label = run.result === 'blocked' ? '安全中止' : '已停止'; tone = 'stopped'; iconName = 'stop';
      } else if (run.status === 'failed') {
        label = '执行失败'; tone = 'error'; iconName = 'alert';
      }
      const chips = run.tasks.map(task => {
        const statusText = real ? (RUN_STATUS_TEXT[task.status] || task.status) : '';
        const statusClass = real ? `real-${esc(task.status)}` : '';
        return `<span class="strategy-chip ${statusClass}" ${task.message ? `title="${esc(task.message)}"` : ''}>${esc(task.label)} · ${esc(task.summary)}${statusText ? ` <b>· ${esc(statusText)}</b>` : ''}</span>`;
      }).join('');
      return `<article class="run-card">
        <span class="run-status-icon ${tone}">${icon(iconName, 22)}</span>
        <div class="run-main">
          <div class="run-headline"><h3>${real ? '真实执行' : '本地演练'} · ${run.total} 项</h3><span class="run-chip ${tone}">${label}</span></div>
          <p class="run-meta">${fmtDate(run.started_at)} <i>·</i> ${real ? '处理' : '完成'} ${run.completed} / ${run.total} <i>·</i> 用时 ${runDuration(run)} <i>·</i> ${real ? (realProduct() ? '内置真实引擎' : '任务执行器') : `节奏：${esc(PACE_LABELS[run.pace] || run.pace)}`}</p>
          ${run.error ? `<p class="run-error-line">${icon('alert', 14)}<span>${esc(run.error)}</span></p>` : ''}
          <div class="run-tasks">${chips}</div>
        </div>
      </article>`;
    }).join('');
    return `
      <div class="page history-page">
        <div class="page-head">
          <div class="page-heading"><div class="page-eyebrow">WORKBENCH · 本机记录</div><h2>执行记录</h2><p>查看本机演练或真实执行的结果与当时采用的策略；记录只保存在当前电脑。</p></div>
          <div class="count-pill">${icon('history', 18)}<span>共 <strong>${runs.length}</strong> 次执行</span></div>
        </div>
        <div class="history-toolbar"><span>最多保留最近 20 次记录</span>${runs.length ? `<button type="button" class="text-danger-btn" data-action="clear-history">${icon('trash', 15)}清空记录</button>` : ''}</div>
        ${runs.length ? `<div class="history-list">${cards}</div>` : `<div class="panel empty-plan"><span class="empty-icon">${icon('history', 28)}</span><h3>还没有执行记录</h3><p>在“今日任务”里选好项目并确认执行，这里会留下每次采用的策略与逐项结果。</p><button type="button" class="btn btn-primary btn-small" data-nav="today">回到今日任务</button></div>`}
      </div>`;
  }

  // ───────────────────────────── Advanced tool pages (local drafts) ─────────────────────────────
  function prefValues(tool) {
    if (!ui.prefs.tools) ui.prefs.tools = {};
    return ui.prefs.tools[tool.id] || (ui.prefs.tools[tool.id] = {});
  }
  function toolValue(tool, control) {
    const values = prefValues(tool);
    return Object.prototype.hasOwnProperty.call(values, control.key) ? values[control.key] : control.default;
  }
  function setToolValue(tool, key, value) {
    prefValues(tool)[key] = value;
    savePrefs();
  }
  function toolControlHTML(tool, pane, control, index) {
    if (control.kind === 'info') {
      return `<div class="rule-box info-rule"><div class="rule-title">${icon('info', 16)}<strong>${esc(control.title || '固定规则')}</strong></div><ul>${control.items.map(item => `<li>${esc(item)}</li>`).join('')}</ul></div>`;
    }
    const value = toolValue(tool, control);
    let input = '';
    if (control.kind === 'select') {
      input = `<select class="select-input compact" data-pref-select data-tool="${tool.id}" data-key="${control.key}" aria-label="${esc(control.label)}">${control.choices.map(([val, label]) => `<option value="${esc(val)}" ${String(value) === String(val) ? 'selected' : ''}>${esc(label)}</option>`).join('')}</select>`;
    } else if (control.kind === 'toggle') {
      input = `<button type="button" class="switch ${value ? 'is-on' : ''}" role="switch" aria-checked="${value ? 'true' : 'false'}" data-action="pref-toggle" data-pref-toggle data-tool="${tool.id}" data-key="${control.key}" aria-label="${esc(control.label)}"><span></span></button>`;
    } else if (control.kind === 'number') {
      input = `<div class="number-wrap"><button type="button" class="step-btn" data-action="pref-step" data-pref-step data-tool="${tool.id}" data-key="${control.key}" data-delta="-1" aria-label="减少${esc(control.label)}">${icon('minus', 15)}</button><output>${esc(value)}</output><button type="button" class="step-btn" data-action="pref-step" data-pref-step data-tool="${tool.id}" data-key="${control.key}" data-delta="1" aria-label="增加${esc(control.label)}">${icon('plus', 15)}</button><span class="unit">${esc(control.unit || '')}</span></div>`;
    } else if (control.kind === 'radio') {
      input = `<div class="tool-radio-list" role="radiogroup" aria-label="${esc(control.label)}">${control.choices.map(([val, label]) => `<label class="tool-radio ${String(value) === String(val) ? 'is-checked' : ''}"><input type="radio" name="tool-${esc(tool.id)}-${esc(control.key)}" value="${esc(val)}" data-pref-radio data-tool="${esc(tool.id)}" data-key="${esc(control.key)}" ${String(value) === String(val) ? 'checked' : ''}><span class="radio-dot"></span><span>${esc(label)}</span></label>`).join('')}</div>`;
    }
    return `<div class="pref-row ${control.kind === 'select' || control.kind === 'radio' ? 'is-stacked' : ''}">
      <div class="pref-copy"><strong>${esc(control.label)}</strong><p>${esc(control.help || '')}</p></div>
      <div class="pref-control">${input}</div>
    </div>`;
  }
  function renderToolPage(tool) {
    const paneId = ui.toolPanes[tool.id] || tool.panes[0].id;
    const pane = tool.panes.find(p => p.id === paneId) || tool.panes[0];
    const editable = tool.verified && pane.controls.some(c => c.kind !== 'info');
    const queryIds = new Set((engineInfo().read_only_tools || []).filter(q => q.available).map(q => q.id));
    const liveButtons = (pane.queries || []).filter(q => queryIds.has(q.id)).map(q =>
      `<button type="button" class="btn btn-secondary btn-small live-query-btn" data-action="query-open" data-query="${esc(q.id)}" title="只读实查，不发送兑换、使用水晶或执行请求">${icon('search', 14)}${esc(q.label)}</button>`).join('');
    const configActions = editable || liveButtons ? `<div class="config-actions">${liveButtons}${editable ? `<button type="button" class="text-btn" data-action="reset-tool" data-tool="${tool.id}">${icon('rotate', 14)}恢复原版初始值</button>` : ''}</div>` : '';
    return `
      <div class="page tool-page">
        <div class="page-head">
          <div class="page-heading with-icon">
            <span class="page-icon tone-${tool.tone === 'violet' ? 'indigo' : tool.tone === 'teal' ? 'mint' : tool.tone === 'sky' ? 'sky' : tool.tone === 'amber' ? 'amber' : tool.tone === 'slate' ? 'slate' : 'blue'}">${icon(tool.icon, 24)}</span>
            <div><div class="page-eyebrow">${tool.verified ? '原版界面核对 · 控件与选项' : '原版入口核对 · 详情待审计'}</div><h2>${esc(tool.title)}</h2><p>${esc(tool.intro)}</p></div>
          </div>
          <span class="draft-badge">${icon('layers', 15)}${tool.verified ? '按原版对照 · 不执行' : '入口已确认 · 不填猜测项'}</span>
        </div>
        <div class="tool-tabs" role="tablist" aria-label="${esc(tool.title)} 配置分区">
          ${tool.panes.map((p, i) => `<button type="button" role="tab" aria-selected="${p.id === pane.id}" class="tool-tab ${p.id === pane.id ? 'is-active' : ''}" data-action="tool-tab" data-tool-tab data-tool="${tool.id}" data-pane="${p.id}"><span>${String(i + 1).padStart(2, '0')}</span>${esc(p.label)}</button>`).join('')}
        </div>
        <div class="tool-layout">
          <section class="config-card">
            <header class="config-head"><div><span class="config-kicker">${esc(tool.label)} · ${esc(pane.label)}</span><h3>${esc(pane.desc)}</h3></div>${configActions}</header>
            <div class="pref-list">${pane.controls.map((c, i) => toolControlHTML(tool, pane, c, i)).join('')}</div>
          </section>
          <aside class="tool-aside">
            <div class="tip-box blue"><span class="tip-icon">${icon('info', 17)}</span><div><strong>${tool.verified ? '按原版核对，不按猜测补全' : '宁缺毋滥，不编造选项'}</strong><p>${tool.verified ? '左侧仅列截图或原版源码能确认的控件、选项与初始值。可调项只保存在本机浏览器，便于对照原版；不会启动原版、读取账号或发送请求。' : '这一入口在原版中确实存在，但完整控件尚未核对。旧版无依据的默认值和策略已移除；核对完成前不提供可操作的假设置。'}</p></div></div>
            <div class="tool-map">
              <h4>模块分区</h4>
              ${tool.panes.map((p, i) => `<div class="tool-map-row ${p.id === pane.id ? 'is-active' : ''}"><span>${String(i + 1).padStart(2, '0')}</span><div><strong>${esc(p.label)}</strong><p>${esc(p.desc)}</p></div></div>`).join('')}
            </div>
            ${editable ? `<div class="local-save">${icon('circleCheck', 15)}<span>原版对照草稿仅存此浏览器 · 不是真实执行计划</span></div>` : `<div class="local-save">${icon('shield', 15)}<span>本页没有可提交的游戏操作</span></div>`}
          </aside>
        </div>
      </div>`;
  }

  // ───────────────────────────── Read-only live inspection ─────────────────────────────
  const QUERY_ICONS = {
    wish_pool: 'sparkles', time_crystal: 'clock', time_energy_exchange: 'sailboat', elite_stone_status: 'gem', mail_list: 'mail', card_rank: 'crown',
    bag_warehouse: 'layers', role_records: 'layers', fairy_feed: 'sprout', pet_collect_status: 'paw', pet_roster_status: 'crown', wash_free: 'waves', rebirth_trial: 'history', relic_explore: 'map', main_stage_status: 'map', activity_calendar: 'calendar',
    pvp_status: 'swords', liveness_status: 'gift', stove_recipes: 'flame', material_exchange: 'swap',
    fashion_online: 'crown', union_warehouse: 'shield', black_market_status: 'gem',
  };


  // Keep filters in this result panel only; no persistence and no network.

  function boatExecutionHTML(boat) {
    const ex = ui.boot?.boat_execution || { enabled: false, runner_available: false, record: null, history: [] };
    const record = ex.record, running = boatRunning();
    if ((!ex.enabled || !ex.runner_available) && !record && !ex.history?.length) return '';
    const meta = record ? (BOAT_STATUS_META[record.status] || [record.status || '状态待核对', 'failed']) : null;
    const ack = record?.status === 'unknown';
    const ready = !!(ex.enabled && ex.runner_available && engineInfo().ready && realProduct() && !running && boat.saved && !boat.stale && boat.scope);
    let reason = '';
    if (!ex.enabled) reason = '真实写入通道默认关闭。可试算、保存本地预算和只读实查；当前不会出现或发送兑换请求。';
    else if (!realProduct()) reason = '逐项兑换只在独立真实产品中可用。';
    else if (!ex.runner_available) reason = '受控工作进程或本机账号绑定尚不可用，请先核对引擎状态。';
    else if (running) reason = '本批已进入独占处理中，请等待逐笔核对完成；停止不会自动重发。';
    else if (ack) reason = '上次结果仍未知：请先到游戏核对消耗，再重新只读读取、保存预算并在确认框明确确认后尝试。';
    else if (!boat.saved || boat.stale) reason = '先只读读取当前存档并保存一份有效预算，才会出现确认执行按钮。';
    else reason = '仅执行下面已保存的逐项明细。保存预算与点击下方按钮是两步；提交后不会自动重试。';
    const facts = (record?.facts || []).map(f => `<span><small>${esc(f.label)}</small><b>${esc(f.value)}</b></span>`).join('');
    return `<div class="boat-execution" data-boat-execution>
      <div class="boat-execution-head"><strong>${icon('shield', 16)}真实逐项兑换</strong><span class="boat-exec-badge ${ex.enabled ? 'is-armed' : ''}">${ex.enabled ? '写入通道已显式启用 · 仍需逐批确认' : '写入通道默认关闭'}</span></div>
      ${record ? `<div class="boat-exec-record tone-${meta[1]}" data-boat-record-status="${esc(record.status || '')}">
        <div class="boat-exec-status"><span class="boat-status-dot"></span><strong>${esc(meta[0])}</strong><small>${record.status === 'unknown' ? '不要连续重试' : '本批状态 · 以逐笔回读为准'}</small></div>
        <p>${esc(record.summary || '')}</p>${record.message ? `<p class="boat-exec-message">${esc(record.message)}</p>` : ''}
        ${facts ? `<div class="boat-exec-facts">${facts}</div>` : ''}${record.note ? `<small class="boat-exec-note">${esc(record.note)}</small>` : ''}
      </div>` : ''}
      <div class="boat-exec-controls">${running
        ? `<button type="button" class="btn btn-secondary btn-small" data-boat-stop>${icon('stop', 14)}请求停止本批</button>`
        : `<button type="button" class="btn btn-small ${ack ? 'btn-action-warn' : 'btn-action-danger'}" data-boat-start ${ready ? '' : 'disabled'}>${icon('shield', 14)}${ack ? '核对后重新尝试' : '确认真实执行'}</button>`}</div>
      <p class="boat-exec-reason">${esc(reason)}</p>
      <p class="boat-exec-fine">点券、元宝不用于本入口；不免费寻回、不双倍、不自动重派、不重发。实际变化只在逐笔回读成功后报告。</p>
    </div>`;
  }
  function boatPanel(boat) {
    const ex = ui.boot?.boat_execution || {};
    const exchange = !!(ex.enabled && ex.runner_available && realProduct());
    const directBase = !!(ex.enabled && ex.runner_available && realProduct() && engineInfo().ready && !clearAnythingRunning() && boat.scope);
    const entries = boat.items.map((item,i) => {
      const cap = Number.isSafeInteger(item.cap) ? item.cap : 0;
      const direct = directBase && cap > 0 && item.cost <= boat.energy;
      const reason = !ex.enabled ? '真实兑换写入通道默认关闭，当前仅能只读核对和本地试算。' : !ex.runner_available ? '受控执行环境尚未就绪。' : !boat.scope ? '请先绑定当前存档后再兑换。' : cap <= 0 ? (Number.isSafeInteger(item.cap) ? '当前没有可补次数，不需要兑换。' : '今日或周次数尚未核对，暂不可兑换。') : item.cost > boat.energy ? '当前时光能量不足。' : `直接兑换「${item.name}」1 次，将消耗 ${item.cost} 点时光能量。`;
      return {item,i,cap,direct,reason};
    });
    const directRows = entries.map(({item,i,direct,reason}) => `<article class="boat-direct-row${direct ? ' is-ready' : ''}">
      <span class="boat-direct-mark">${icon('sailboat', 18)}</span>
      <div class="boat-direct-main"><strong>${esc(item.name)}</strong><p>单次 <b>${item.cost}</b> 能量<span>·</span>本周 ${item.week_used} / ${item.week_max}<span>·</span>今日已用 ${item.today ?? '—'}<span>·</span>可补 <b>${item.cap ?? '—'}</b> 次</p><small>${esc(reason)}</small></div>
      <button type="button" class="boat-direct-btn" data-boat-direct="${i}" ${direct ? '' : 'disabled'} title="${esc(reason)}">${icon('sailboat', 13)}兑换次数</button>
    </article>`).join('');
    const rows = entries.map(({item,i,cap}) => {
      const choices = Array.from({length:cap+1},(_,n)=>'<option'+(boat.saved?.counts?.[item.name]===n?' selected':'')+'>'+n+'</option>').join('');
      return `<tr><th scope="row">${esc(item.name)}<small>${esc(item.reason)}</small></th>
        <td>${item.cost}</td><td>${item.week_used} / ${item.week_max}</td><td>${item.today ?? '—'}</td>
        <td><b>${item.cap ?? '—'}</b></td><td><select data-boat-row="${i}" aria-label="${esc(item.name)}试算次数" ${item.cap ? '' : 'disabled'}>${choices}</select></td></tr>`;
    }).join('');
    return `<section class="boat-box" aria-label="时光之舟试算">
      <header><strong>时光之舟 · 能量兑换次数</strong><span>时光能量 ${boat.energy}</span></header>
      <p class="boat-direct-intro">${exchange?'单次兑换需确认，消耗时光能量。':'只读 · 试算不会消耗能量'}</p>
      ${exchange ? `<div class="boat-direct-list" aria-label="逐项直接兑换">${directRows}</div>` : ''}
      <details class="boat-advanced" ${exchange ? '' : 'open'}><summary>能量试算</summary>
        <label class="boat-limit">总能量预算 <input type="number" inputmode="numeric" min="0" max="${boat.energy}" value="${boat.saved?.budget ?? boat.energy}" data-limit> <span>0 次表示不选 · 共用当前余额</span></label>
        <div class="boat-scroll"><table><thead><tr><th>项目</th><th>单耗</th><th>周用 / 限</th><th>今日已用</th><th>可补</th><th>试算次数</th></tr></thead><tbody>${rows}</tbody></table></div>
        <footer><output aria-live="polite">${boat.saved ? '已存 · 耗能 '+boat.saved.spent+' · 剩余能量 '+boat.saved.remaining : '未选次数 · 剩余能量 '+boat.energy}</output><button type="button" data-boat-reset>清空选择</button><button type="button" data-note-save ${boat.scope?'':'disabled'}>保存本地预算</button></footer>
      </details>
      <div class="boat-feedback" role="status">${boat.stale?'上次预算已失效，原文件未覆盖。':!boat.scope?'未绑定存档，仅可试算。':''}</div>
      ${boatExecutionHTML(boat)}
      <p>预算按账号和存档保存；保存本身不会执行兑换，也不会修改日常任务。— 表示待核对。</p></section>`;
  }
  async function updateBoat(event) {
    const el=event.target, reset=el.hasAttribute('data-boat-reset');
    const save=el.hasAttribute('data-note-save') && event.type==='click';
    if (!save && !(reset && event.type==='click') && !(event.type==='change' && el.hasAttribute('data-boat-row')) && !(event.type==='input' && el.hasAttribute('data-limit'))) return;
    const box=el.closest('.boat-box'), boat=ui.boot?.query?.boat;
    if (!box || !boat) return;
    const limit=box.querySelector('[data-limit]').valueAsNumber;
    const msg=box.querySelector('.boat-feedback'), btn=box.querySelector('[data-note-save]');
    const counts={};
    let total=0, spent=0;
    for(const sel of box.querySelectorAll('[data-boat-row]')) {
      if(reset) sel.selectedIndex=0;
      const count=Number(sel.value);
      counts[boat.items[Number(sel.dataset.boatRow)].name]=count;
      total+=count; spent+=boat.items[Number(sel.dataset.boatRow)].cost*count;
    }
    const left=boat.energy-spent, out=box.querySelector('output');
    out.classList.toggle('over',left<0);
    out.textContent=total ? `共 ${total} 次 · 耗能 ${spent} · ${left<0?'还差 '+(-left)+' 能量':'剩余能量 '+left}` : '未选次数 · 剩余能量 '+boat.energy;
    const problem=!Number.isSafeInteger(limit)||limit<0||limit>boat.energy?'预算须为 0 至当前余额之间的整数':spent>limit?'超预算 '+(spent-limit)+' 能量，请减少次数':'';
    btn.disabled=!!problem || !boat.scope || !!box.dataset.saving || boatRunning();
    msg.textContent=problem || (!boat.scope?'未绑定存档，仅可试算。':'未保存 · 预算剩余 '+(limit-spent));
    if (!save || btn.disabled) return;
    btn.disabled=true;box.dataset.saving='yes';
    const controls=box.querySelectorAll('select,input,[data-boat-reset]');
    const states=Array.from(controls,c=>c.disabled);
    controls.forEach(c=>c.disabled=true);
    try {
      const data=await api('/api/local/boat-notes',{method:'PUT',body:{snapshot:boat.snapshot,budget:limit,counts}});
      if(data.saved.spent!==spent || data.saved.remaining!==left) throw Error('预算回读不一致，请重新核对');
      boat.saved=data.saved;boat.stale=false;
      msg.textContent='已保存到当前存档 · 未执行兑换';
      renderMain();
    } catch(e) { msg.textContent=e.message || '保存失败，未重试'; }
    finally { controls.forEach((c,i)=>c.disabled=states[i]); delete box.dataset.saving;btn.disabled=false; }
  }
  function bagPanel(rows, union=false) {
    if (!rows.length) return '<p class="query-no-rows">本次查询成功，未返回可列出的物品。未返回不代表未解锁的仓库为空。</p>';
    const places = union ? ['联盟仓库','我的材料'] : ['背包', '个人仓库', '超级仓库'];
    const counts = places.map(place => rows.filter(r => r.title.startsWith(place + ' · ')).length);
    return `<section class="stock-panel" aria-label="持有物品">
      <div class="stock-tabs">${['全部', ...places].map((p,i) =>
        `<button type="button" data-place="${i ? p : ''}" aria-pressed="${!i}">${p} <b>${i ? counts[i-1] : rows.length}</b></button>`).join('')}</div>
      <div class="stock-tools"><input type="search" aria-label="搜索物品" placeholder="搜索物品名称" maxlength="60">
      <select aria-label="物品类型" ${union?"hidden":""}><option value="">全部类型</option><option>材料</option><option>消耗品</option><option>道具</option></select>
      <label ${union?'style="display:none"':""}><input type="checkbox"> 仅明确已锁定</label><button type="button" data-reset>清空筛选</button></div>
      <div class="stock-results">${bagPage(rows,0)}</div></section>`;
  }
  function bagPage(rows,page) {
    const size=10, pages=Math.max(1,Math.ceil(rows.length/size));
    page=Math.max(0,Math.min(page,pages-1));
    const visible=rows.slice(page*size,(page+1)*size);
    return `<div class="stock-pager" data-page="${page}">
      <strong aria-live="polite">匹配 ${rows.length} 条</strong>
      <button type="button" data-step="-1" ${page===0?'disabled':''}>上一页</button>
      <span>${page+1} / ${pages}</span>
      <button type="button" data-step="1" ${page+1===pages?'disabled':''}>下一页</button></div>
      ${visible.length ? '<div class="query-rows"><ol>'+visible.map((r,i) =>
        `<li><span class="query-row-num">${page*size+i+1}</span><div><strong>${esc(r.title)}</strong><small>${esc(r.detail)}</small></div></li>`).join('')+'</ol></div>'
        : '<p class="query-no-rows">没有匹配的物品，试试清空筛选。</p>'}`;
  }
  function updateBag(event) {
    const el=event.target, box=el.closest('.stock-panel');
    if (!box || !['bag_warehouse','union_warehouse'].includes(ui.boot?.query?.id) || ui.boot.query.status !== 'done') return;
    const search=box.querySelector('[type=search]'), type=box.querySelector('select'), locked=box.querySelector('[type=checkbox]');
    let page=0;
    if (event.type==='click') {
      const btn=el.closest('button'); if (!btn) return;
      if (btn.hasAttribute('data-reset')) {
        search.value=''; type.value=''; locked.checked=false;
      }
      if (btn.hasAttribute('data-place') || btn.hasAttribute('data-reset')) {
        box.querySelectorAll('[data-place]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.place===(btn.dataset.place||''))));
      }
      if (btn.dataset.step) page=Number(box.querySelector('[data-page]').dataset.page)+Number(btn.dataset.step);
    }
    const place=box.querySelector('[aria-pressed=true]').dataset.place;
    const needle=search.value.trim().toLowerCase();
    const rows=ui.boot.query.rows.filter(r=>
      (!place || r.title.startsWith(place+' · ')) && (!type.value || r.detail.startsWith(type.value+' · ')) &&
      (!locked.checked || r.detail.endsWith(' · 已锁定')) && r.title.toLowerCase().includes(needle));
    box.querySelector('.stock-results').innerHTML=bagPage(rows,page);
  }
  function marketTarget(m, action, shopId) {
    if (!m || m.consumed || !m.scope || !m.policy_id || !m.observed_at) return null;
    if (action === 'buy') {
      return (m.offers || []).find(item => item.id === shopId && item.currency === '灵魂' && item.buyable && item.eligible_now && !item.bought && item.affordable === true && !item.four_fold_ticket) || null;
    }
    if (action === 'free_refresh') return m.free_known === true && m.free_remaining > 0 ? { action } : null;
    return null;
  }
  function marketExecutionHTML(m) {
    const ex = ui.boot?.market_execution || { enabled: false, runner_available: false, record: null, history: [] };
    const record = ex.record, running = marketRunning();
    if ((!ex.enabled || !ex.runner_available) && !record && !ex.history?.length) return '';
    const meta = record ? (MARKET_STATUS_META[record.status] || [record.status || '状态待核对', 'failed']) : null;
    const ack = record?.status === 'unknown';
    const eligible = (m.offers || []).filter(item => item.currency === '灵魂' && item.eligible_now && !item.bought && item.buyable && item.affordable === true && !item.four_fold_ticket);
    const freeReady = m.free_known === true && m.free_remaining > 0;
    const ready = !!(ex.enabled && ex.runner_available && engineInfo().ready && realProduct() && !running && !m.consumed && m.scope && m.policy_id && m.observed_at);
    let reason = '';
    if (!ex.enabled) reason = '真实黑市写入通道默认关闭。当前只读行情、灵魂可购判断与余额展示均不会购买或免费刷新。';
    else if (!realProduct()) reason = '受控黑市写入只在独立真实产品中可用。';
    else if (!ex.runner_available) reason = '受控黑市工作进程或本机账号绑定尚不可用，请先核对引擎状态。';
    else if (running) reason = '本笔黑市操作正在独占处理中，请等待回读核对；停止或超时不会自动补发。';
    else if (ack) reason = '上次结果仍未知：请先到游戏核对。重新只读读取后，可打开新的确认并明确知悉再次尝试的风险。';
    else if (m.consumed) reason = '这份只读快照已经提交过一次确认，现已作废。请重新读取最新行情、余额与刷新次数后再决定。';
    else if (!m.scope || !m.policy_id || !m.observed_at) reason = '这份行情缺少绑定当前存档或策略的完整信息，请重新只读查询。';
    else reason = '一次确认只提交一笔：购买一件当前可购的灵魂标价商品，或使用一次已知可用的 VIP 免费刷新。';
    const buttons = [];
    if (ready) {
      if (freeReady) buttons.push(`<button type="button" class="btn btn-small btn-action-warn" data-market-start data-market-action="free_refresh">${icon('rotate', 14)}免费刷新 1 次</button>`);
      for (const item of eligible) buttons.push(`<button type="button" class="btn btn-small btn-action-danger" data-market-start data-market-action="buy" data-market-shop="${esc(item.id)}">${icon('shield', 14)}购买「${esc(item.name)}」· ${esc(item.price)} 灵魂</button>`);
      if (!buttons.length) reason = '本次快照没有可购的灵魂标价商品，也没有已知可用的免费刷新次数；没有可确认的操作。';
    }
    const facts = (record?.facts || []).map(f => `<span><small>${esc(f.label)}</small><b>${esc(f.value)}</b></span>`).join('');
    return `<div class="boat-execution market-execution" data-market-execution>
      <div class="boat-execution-head"><strong>${icon('shield', 16)}受控黑市写入</strong><span class="boat-exec-badge ${ex.enabled ? 'is-armed' : ''}">${ex.enabled ? '写入通道已显式启用 · 单笔逐次确认' : '写入通道默认关闭'}</span></div>
      ${record ? `<div class="boat-exec-record tone-${meta[1]}" data-market-record-status="${esc(record.status || '')}">
        <div class="boat-exec-status"><span class="boat-status-dot"></span><strong>${esc(meta[0])}</strong><small>${ack ? '不要连续重试' : '本笔状态 · 以实际回读为准'}</small></div>
        <p>${esc(record.summary || '')}</p>${record.message ? `<p class="boat-exec-message">${esc(record.message)}</p>` : ''}
        ${facts ? `<div class="boat-exec-facts">${facts}</div>` : ''}${record.note ? `<small class="boat-exec-note">${esc(record.note)}</small>` : ''}
      </div>` : ''}
      <div class="boat-exec-controls">${running
        ? `<button type="button" class="btn btn-secondary btn-small" data-market-stop>${icon('stop', 14)}请求停止本笔</button>`
        : buttons.join('')}</div>
      <p class="boat-exec-reason">${esc(reason)}</p>
      <p class="boat-exec-fine">不可自动回滚：不开放点券或折扣商品购买、出售、使用或领取物品，不自动重试、不保证刷新收益。上方只是确认前快照；实际扣费、库存或次数变化只认下方单笔核对报告。</p>
    </div>`;
  }
  function marketPanel(m) {
    const marketWrite = ui.boot?.market_execution?.enabled === true;
    const offers = m.offers || [];
    const free = m.free_known ? `${m.free_used} / ${m.free_limit} 已用 · 剩 ${m.free_remaining}` : '存档未返回 · 保持未知';
    const cards = offers.map((item, index) => {
      const ticket = item.currency === '点券';
      const state = ticket ? '仅展示' : item.bought ? '本批已购' : item.eligible_now ? '当前可购' : '当前不可购';
      const tone = ticket ? 'display' : item.bought ? 'muted' : item.eligible_now ? 'ready' : 'muted';
      const detail = item.new_slot_needed ? '需要新格位' + (item.has_slot_room ? ' · 容量尚可' : ' · 容量不足') : '已有堆叠 · 无需新格位';
      return `<article class="market-offer tone-${tone}" data-market-offer="${esc(item.id)}">
        <span class="market-offer-index">${String(index + 1).padStart(2, '0')}</span>
        <div class="market-offer-main"><div class="market-offer-title"><strong>${esc(item.name)}</strong><span class="market-tag ${tone}">${state}</span></div>
          <small>商品 ${esc(item.id)} · 一次获得 ×${esc(item.count)}${item.four_fold_ticket ? ' · 官方表识别四折点券标价' : ''}</small>
          <p>持有 ${esc(item.inventory)}（${esc(item.inventory_kind)}） · ${detail}${ticket ? ' · 本入口不开放点券购买' : item.affordable === false ? ' · 灵魂不足' : ''}</p></div>
        <div class="market-price"><small>${esc(item.currency)}标价</small><strong>${esc(item.price)}</strong><span>${ticket ? '仅查看，不可下单' : item.eligible_now ? '本次只读判定可购' : '本次不满足购买条件'}</span></div>
      </article>`;
    }).join('');
    return `<div class="market-panel" data-market-panel>
      <div class="market-overview"><div><span class="market-kicker">${icon('gem', 15)}黑市快照 · 官方配置 ${esc(m.config_version)}</span><p class="query-summary" style="margin:0">${esc(m.offer_summary || '')}</p></div><span class="market-readonly-seal">${icon('shield', 15)}${marketWrite ? '行情快照只读 · 写入另行确认' : '只读 · 写入通道关闭'}</span></div>
      <div class="market-wallet">
        <div><small>灵魂余额</small><strong>${esc(m.spirit)}</strong><span>仅可用于判定灵魂标价商品是否买得起</span></div>
        <div><small>点券余额</small><strong>${esc(m.ticket)}</strong><span>仅展示 · 不用于本入口</span></div>
        <div><small>元宝余额</small><strong>${esc(m.yuanbao)}</strong><span>仅展示 · 不用于本入口</span></div>
        <div><small>VIP ${esc(m.vip_level)} · 今日免费刷新</small><strong>${m.free_known ? esc(m.free_used) + ' / ' + esc(m.free_limit) : '未知'}</strong><span>${esc(free)}</span></div>
      </div>
      <div class="market-offer-head"><div><strong>黑市商品 · ${offers.length} 项</strong><small>当前可购 ${esc(m.eligible_count)} 项 · 已购 ${esc(m.bought_count)} 项 · 仅灵魂标价可进入未来受控入口</small></div><small>${icon('clock', 13)}观察 ${esc(m.observed_at)}</small></div>
      <div class="market-offers">${cards}</div>
      <div class="market-meta">${icon('info', 15)}<span>背包上限：材料 ${esc(m.bag_limits['材料'])} 格 · 消耗品 ${esc(m.bag_limits['消耗品'])} 格。快照来自本次只读回执；当前可购不代表已下单或到账。</span></div>
      ${marketExecutionHTML(m)}
      <div class="query-read-note">${icon('shield', 15)}<span>${marketWrite ? '行情区域始终只读；真实购买或免费刷新只能在下方受控写入区逐笔核对、一次性确认。' : '只读行情面板：没有购买、刷新、出售或使用物品的按钮，也不发送这些请求。'}免费刷新计数缺失时不推断为 0；刷新或购买后的实际变化以单笔回读报告和游戏内状态为准。</span></div>
    </div>`;
  }
  function inventoryPanel() {
    const ex = ui.boot?.inventory_execution || { enabled: false, runner_available: false, preview: {}, record: null, history: [] };
    const preview = ex.preview || {}, record = ex.record, running = inventoryRunning();
    if ((!ex.enabled || !ex.runner_available) && !record && !ex.history?.length) return '';
    const meta = record ? (INVENTORY_STATUS_META[record.status] || [record.status || '状态待核对', 'failed']) : null;
    let reason = '';
    if (!ex.enabled) reason = '真实材料使用默认关闭；下面的只读数量仍可核对，不会发送使用请求。';
    else if (!realProduct()) reason = '仅在独立真实产品中可用。';
    else if (!ex.runner_available) reason = '隔离库存工作进程或本机账号绑定尚不可用。';
    else if (running) reason = '有一项已确认的材料使用正在独占处理中，不重发，也不自动续用。';
    else if (!preview.available) reason = preview.reason || '当前没有可用于确认的只读快照，请先重新实查。';
    else reason = '核对本次只使用 1 个持有的时光水晶，不购买，按当前账号的二级密码设置提交；结果未知时不自动重试。';
    const ready = !!(ex.enabled && ex.runner_available && realProduct() && engineInfo().ready && preview.available && !clearAnythingRunning());
    const facts = (record?.facts || []).map(f => `<span><small>${esc(f.label)}</small><b>${esc(f.value)}</b></span>`).join('');
    return `<div class="inventory-use-box" data-inventory-panel>
      <div class="inventory-use-head"><strong>${icon('clock', 16)}材料使用 · 单次确认</strong><span class="${ex.enabled ? 'is-armed' : ''}">${ex.enabled ? '写入通道已显式启用' : '写入通道默认关闭'}</span></div>
      ${record ? `<div class="inventory-use-record tone-${meta[1]}" data-inventory-record-status="${esc(record.status || '')}">
        <strong>${esc(meta[0])}</strong><p>${esc(record.summary || '')}</p>${record.message ? `<p class="inventory-use-message">${esc(record.message)}</p>` : ''}
        ${facts ? `<div class="inventory-use-facts">${facts}</div>` : ''}${record.note ? `<small>${esc(record.note)}</small>` : ''}</div>` : ''}
      ${preview.available ? `<div class="inventory-use-quote"><span>当前已持有 <b>${esc(preview.expected.crystals_before)}</b> 个水晶 · 时光能量 <b>${esc(preview.expected.energy_before)}</b></span><small>${esc(preview.summary || '')}</small></div>` : ''}
      <div class="inventory-use-actions">${running
        ? `<button type="button" class="btn btn-secondary btn-small" data-inventory-stop>${icon('stop', 14)}请求停止</button>`
        : `<button type="button" class="btn btn-small btn-action-danger" data-inventory-use ${ready ? '' : 'disabled'}>${icon('clock', 14)}核对后使用 1 个</button>`}</div>
      <p class="inventory-use-reason">${esc(reason)}</p>
    </div>`;
  }
  function queryResultHTML(query) {
    if (!query) {
      return `
        <section class="query-result is-idle" id="queryResult">
          <div class="query-result-head"><span class="query-seal">${icon('shield', 21)}</span><div><div class="query-eyebrow">本次会话 · 尚无结果</div><h3>等待一次明确的只读查询</h3></div></div>
          <div class="query-empty-art">${icon('search', 38)}</div>
          <strong>先看状态，再决定下一步</strong>
          <p>从左侧选择一个查询并确认。工作台只把内置只读逻辑取得的状态整理显示在这里。</p>
          <ul class="query-promises"><li>${icon('check', 14)}不领奖、不抽取、不洗练、不消耗资源</li><li>${icon('check', 14)}不返回 Cookie、令牌或原始报文</li><li>${icon('check', 14)}结果只留在此次工作台进程内</li></ul>
        </section>`;
    }
    const tone = query.status === 'done' ? 'done' : query.status === 'running' ? 'running' : query.status === 'stopped' ? 'stopped' : 'failed';
    const stateIcon = tone === 'running' ? 'search' : tone === 'done' ? 'circleCheck' : tone === 'stopped' ? 'stop' : 'alert';
    const stateText = tone === 'running' ? '只读查询进行中' : tone === 'done' ? '最近一次只读结果' : tone === 'stopped' ? '查询已停止' : '本次查询未完成';
    let inner = '';
    if (tone === 'running') {
      inner = `<div class="query-progress"><span></span></div><p class="query-running-copy">${esc(query.summary)}</p><p class="query-small">${query.local_only ? '内置只读适配器正在读取本机官方配置，不登录游戏账号、不发送网络请求。' : '内置只读适配器正在读取当前账号状态。'}此时不启动每日任务；需要中止可随时停止本次查询进程。</p><div class="query-actions"><button type="button" class="btn btn-secondary btn-small" data-action="stop-query">${icon('stop', 15)}停止查询</button></div>`;
    } else if (tone === 'failed') {
      inner = `<div class="query-message error">${icon('alert', 17)}<span>${esc(query.message || '本次查询未返回可用结果。')}</span></div><p class="query-small">不会自动重试；查询分支不提交写操作，失败也不表示账号存档没有变化。请核对内置引擎报告、活动状态或账号连接后再手动查询。</p>`;
    } else if (tone === 'stopped') {
      inner = `<div class="query-message stopped">${icon('stop', 17)}<span>${esc(query.summary || '查询已手动停止。')}${query.message ? ' ' + esc(query.message) : ''}</span></div><p class="query-small">已终止本次工作台启动的查询进程，没有重新请求。</p>`;
    } else {
      const facts = (query.facts || []).map(f => `<div class="query-fact"><span>${esc(f.label)}</span><strong>${esc(f.value)}</strong></div>`).join('');
      const inventory = ['bag_warehouse','union_warehouse'].includes(query.id);
      const rows = inventory ? '' : (query.rows || []).map((row, index) => `<li><span class="query-row-num">${String(index + 1).padStart(2, '0')}</span><div><strong>${esc(row.title)}</strong><small>${esc(row.detail || '')}</small></div></li>`).join('');
      if (query.id === 'time_crystal') {
        inner = `<p class="query-summary">${esc(query.summary)}</p>${facts ? `<div class="query-facts">${facts}</div>` : ''}${inventoryPanel()}${query.note ? `<div class="query-read-note">${icon('shield', 15)}<span>${esc(query.note)}</span></div>` : ''}`;
      } else if (query.id === 'time_energy_exchange' && query.boat?.items?.length === 11) {
        inner = boatPanel(query.boat);
      } else if (query.id === 'black_market_status' && query.market?.offers?.length) {
        inner = marketPanel({...query.market, offer_summary: query.summary});
      } else {
      inner = `<p class="query-summary">${esc(query.summary)}</p>${facts ? `<div class="query-facts">${facts}</div>` : ''}${inventory ? bagPanel(query.rows || [], query.id === "union_warehouse") : rows ? `<div class="query-rows-title"><span>读取明细</span><b>${query.rows.length} 条</b></div><div class="query-rows"><ol>${rows}</ol></div>` : '<div class="query-no-rows">本次返回没有可列出的明细。</div>'}${query.truncated ? `<p class="query-truncated">${icon('info', 14)}结果较多，只展示前一部分。请以游戏内实际状态为准。</p>` : ''}${query.note ? `<div class="query-read-note">${icon('shield', 15)}<span>${esc(query.note)}</span></div>` : ''}`;
      }
    }
    return `
      <section class="query-result tone-${tone}${query.id === 'black_market_status' && tone === 'done' ? ' market-result' : ''}" id="queryResult" data-status="${esc(query.status)}">
        <div class="query-result-head"><span class="query-seal">${icon(stateIcon, 21)}</span><div><div class="query-eyebrow">${icon('bolt', 12)}${stateText}</div><h3>${esc(query.label)}</h3></div><span class="query-state-pill ${tone}">${tone === 'running' ? '读取中' : tone === 'done' ? '已取得结果' : tone === 'stopped' ? '已停止' : '未完成'}</span></div>
        ${inner}
        <div class="query-result-foot">${fmtDate(query.started_at)} <i>·</i> 仅本次会话 · 不写入执行记录</div>
      </section>`;
  }

  function progressName(id) {
    return id==='keep'?'刷图不计通关':id==='increase'?'尝试推进通关进度':'尚未选择';
  }
  function clearMainConfig() {
    return { ...((farmCatalog().defaults) || {}), ...(ui.clearMainDraft || {}) };
  }
  function runBossSummary(stage) {
    if (!stage) return '等待选择关卡';
    if (stage?.normal_boss && stage?.hidden_boss) return '普通 + 隐藏 Boss 路线';
    if (stage?.hidden_boss) return '隐藏 Boss 路线';
    if (stage?.normal_boss) return '普通 Boss 路线';
    return '无 Boss 路线';
  }
  function runMapPickerHTML(cat, cfg, kind) {
    const stages = cat.stages || [], maps = cat.maps || [];
    const selected = stages.find(s => s.mid === Number(cfg.mid));
    const active = maps.find(m => m.id === selected?.map_id) || maps[0] || null;
    const scoped = active ? stages.filter(s => s.map_id === active.id) : stages;
    const isFarm = kind === 'farm';
    const mapOptions = maps.map(m => `<option value="${esc(m.id)}" ${active?.id === m.id ? 'selected' : ''}>${esc(m.label)} · ${Number(m.count || 0)} 关</option>`).join('');
    const stageOptions = scoped.map(s => `<option value="${s.mid}" ${Number(cfg.mid) === s.mid ? 'selected' : ''}>${esc(s.mid)} · ${esc(s.name)} · ${esc(runBossSummary(s))}${s.mid === 64 ? ' · 首次通关仅支持保持进度' : ''}</option>`).join('');
    const clearLocked = clearAnythingRunning() || ui.busy;
    const mapSelect = isFarm
      ? `<select id="farmMap" data-farm-map ${maps.length ? '' : 'disabled'}>${mapOptions || '<option value="">暂无地图</option>'}</select>`
      : `<select id="rwClearMap" data-clear-main-map ${clearLocked || !maps.length ? 'disabled' : ''}>${mapOptions || '<option value="">暂无地图</option>'}</select>`;
    const stageSelect = isFarm
      ? `<select id="farmMid" data-farm-field="mid">${stageOptions || '<option value="">暂无关卡</option>'}</select>`
      : `<select id="rwClearMid" data-clear-main-field="mid" ${clearLocked || !stageOptions ? 'disabled' : ''}>${stageOptions || '<option>暂无关卡</option>'}</select>`;
    return `<div class="rw-picker-grid">
      <div class="rw-block"><label class="rw-label" for="${isFarm ? 'farmMap' : 'rwClearMap'}">所属地图 <small>${maps.length} 个区域 · 按官方地图归类</small></label>
        <div class="rw-select-wrap">${icon('map', 17)}${mapSelect}${icon('chevronDown', 16)}</div></div>
      <div class="rw-block"><label class="rw-label" for="${isFarm ? 'farmMid' : 'rwClearMid'}">${isFarm ? 'Boss 关卡' : '选择关卡'} <small>${active ? esc(active.label) + ' · ' : ''}${scoped.length} 关可选</small></label>
        <div class="rw-select-wrap">${icon('target', 17)}${stageSelect}${icon('chevronDown', 16)}</div></div>
    </div>`;
  }
  function clearAnythingRunning() {
    return isRunning() || queryRunning() || actionRunning() || boatRunning() || marketRunning() || farmRunning() || inventoryRunning() || manhuangTeamRunning();
  }
  function openClearMainConfirm() {
    if (ui.busy || clearAnythingRunning()) return;
    const cat = farmCatalog();
    const cfg = clearMainConfig();
    const normalized = {
      ...cfg, mid: Number(cfg.mid), times: Number(cfg.times),
      base_seconds: Number(cfg.base_seconds), boss_seconds: Number(cfg.boss_seconds),
      round_seconds: Number(cfg.round_seconds), allow_supplies: cfg.allow_supplies === true,
    };
    if (!engineInfo().ready || !cat.available) { showToast('主线真实环境尚未就绪，本次没有启动通关。', 'error'); return; }
    if (!Number.isInteger(normalized.mid) || !(cat.stages || []).some(s => s.mid === normalized.mid)) { showToast('请选择有效的主线关卡。', 'error'); return; }
    if (!Number.isInteger(normalized.times) || normalized.times < 1 || normalized.times > 200) { showToast('主线执行次数须为 1–200 的整数。', 'error'); return; }
    if (!(cat.progress || []).some(p => p.id === normalized.progress) || !(cat.loots || []).some(l => l.id === normalized.loot)) { showToast('主线结算或拾取默认策略不可用，请打开高级参数核对。', 'error'); return; }
    for (const k of ['base_seconds', 'boss_seconds', 'round_seconds']) if (!Number.isFinite(normalized[k]) || normalized[k] < 0 || normalized[k] > 300) { showToast('主线等待时间须在 0–300 秒内。', 'error'); return; }
    ui.farmDraft = normalized;
    ui.modal = { type: 'farm-confirm', config: normalized };
    renderMain(); renderModal();
  }
  function openClearEliteConfirm() {
    if (ui.busy || clearAnythingRunning()) return;
    const ex = ui.boot?.clear_execution || {};
    if (!realProduct() || !engineInfo().ready || !ex.available || !ex.scope || !ex.fingerprint) {
      showToast(ex.reason || '精英通关环境或策略尚未就绪，本次没有启动通关。', 'error'); return;
    }
    ui.modal = { type: 'clear-elite-confirm', fingerprint: ex.fingerprint, scope: ex.scope };
    renderModal();
  }
  async function startEliteClear() {
    if (ui.busy || ui.modal?.type !== 'clear-elite-confirm' || ui.modal.fingerprint !== ui.boot?.clear_execution?.fingerprint || ui.modal.scope !== ui.boot?.clear_execution?.scope) return;
    if ($('#clearEliteCheck')?.checked !== true) return;
    const button = $('#confirmClearEliteBtn');
    if (button) { button.disabled = true; button.textContent = '正在确认存档与策略…'; }
    ui.busy = true; document.body.classList.add('is-busy');
    try {
      const data = await api('/api/clear/elite/start', { method: 'POST', body: { scope: ui.modal.scope, fingerprint: ui.modal.fingerprint, confirm: true } });
      closeModal(); ui.logsOpen = false; acceptBoot(data);
      showToast('已提交精英任务，可在执行记录查看结果。', 'info');
    } catch (error) { closeModal(); handleError(error); }
    finally { ui.busy = false; document.body.classList.remove('is-busy'); }
  }
  const RUN_LOOT_TITLES = {
    small: '仅小材料',
    boss: '小材料 + 普通 Boss',
    hidden: '小材料 + 隐藏 Boss',
    currency: '仅角色 / 宠物经验和灵魂',
    spiritPet: '仅灵魂 + 宠物经验',
  };
  function runLootName(cat, id) {
    const current = (cat.loots || []).find(item => item.id === id);
    return RUN_LOOT_TITLES[id] || current?.label || '请选择拾取范围';
  }
  function renderClearPage() {
    const cat = farmCatalog();
    const cfg = clearMainConfig();
    const farm = ui.boot?.farm || { status: 'idle' };
    const ex = ui.boot?.clear_execution || {};
    const active = ui.boot?.active_run || null;
    const runs = ui.boot?.runs || [];
    const isElite = ui.clearTab === 'elite';
    const latestElite = active?.oneclick === 'elite' ? active : runs.find(r => r.oneclick === 'elite');
    const busy = clearAnythingRunning();
    const ready = realProduct() && engineInfo().ready === true;
    const modeIcon = ex.mode === 'sweep' ? 'bolt' : ex.mode === 'manual' ? 'shield' : 'sparkles';
    const statusMeta = { running: ['执行中', 'running'], completed: ['本批结束', 'done'], stopped: ['已停止', 'stopped'], failed: ['未完成 · 请核对', 'failed'] };
    const eliteStatus = latestElite ? (statusMeta[latestElite.status] || statusMeta.failed) : null;
    const eliteRow = latestElite?.tasks?.find(t => t.key === 'RUN_ELITE_FREE');
    const farmStatus = { idle: ['尚未启动', 'idle'], running: ['真实刷图中', 'running'], done: ['本批完成', 'done'], failed: ['失败 · 请核对', 'failed'], stopped: ['已请求停止', 'stopped'] }[farm.status] || ['失败 · 请核对', 'failed'];
    const task = ui.taskMap.get('RUN_ELITE_FREE');
    const opts = ex.options || {}, custom = task && eliteListMode(opts) ? eliteRows(task, opts) : null;
    const eliteProblem = custom?.issue || (!ex.available || !ex.fingerprint || !ex.scope ? ex.reason || '请先选择角色存档' : '');
    const lootName = runLootName(cat, cfg.loot);
    const stage = cat.stages?.find(s => s.mid === Number(cfg.mid));
    const mainProblem = !cat.available || !stage ? '请检查主线关卡' : !(cat.loots || []).some(l => l.id === cfg.loot) || !(cat.progress || []).some(p => p.id === cfg.progress) ? '请检查结算与拾取参数' :
      cfg.progress === 'increase' && (stage.first_clear_blocked || stage.mid === 64) ? '该关不支持自动推进进度，请选择其他关卡或改为保持进度。' :
      cfg.loot === 'boss' && !stage.normal_boss ? '此关没有普通 Boss，请调整拾取范围。' :
      cfg.loot === 'hidden' && !stage.hidden_boss ? '此关没有隐藏 Boss，请调整拾取范围。' : '';
    const frozen = busy || !ready;
    const bits = custom ? custom.line : ex.summary?.replaceAll('协议通关', '通关').replace('自动选关（有次数的最高已通关单关）', '自动选关');
    const farmRecord = farm.status === 'idle' ? '暂无主线记录' : `${farmStatus[0]}${farm.stage?.name ? ' · ' + farm.stage.name : ''}${farm.total ? ' · 已提交 ' + Number(farm.completed || 0) + ' / ' + Number(farm.total) : ''}`;
    const hero = isElite ? (eliteStatus || ['尚未启动', 'idle']) : farmStatus;
    const heroIcon = hero[1] === 'running' ? 'swords' : isElite ? 'crown' : hero[1] === 'done' ? 'circleCheck' : 'map';
    const eliteCost = custom ? `预计 ${custom.cost} / 预算 ${opts.sweep_budget} 点` : ex.mode === 'sweep' ? '每次 10 点速通能量' : ex.mode === 'manual' ? '不翻牌' : '仅免费首翻';
    const eliteDesc = ex.mode === 'sweep' ? '消耗速通能量，不翻牌，不购买次数。' : '仅处理已通关关卡，不购买次数。';
    const eliteRecord = eliteStatus ? `${eliteStatus[0]} · ${fmtDate(latestElite.started_at)}${eliteRow?.message ? ' · ' + eliteRow.message : ''}` : '暂无精英记录';

    const mainPanel = `<section class="tc-board rw-panel rw-clear-panel" id="rwPanelMain" role="tabpanel" aria-labelledby="rwTabMain">
      <div class="rw-panel-head">
        <span class="rw-head-icon is-blue">${icon('map', 20)}</span>
        <div><h3>主线关卡</h3><p>快速选择关卡与次数，结算和拾取沿用主线刷图的设置。</p></div>
        <button type="button" class="rw-text-link" data-nav="tool/farm">详细参数 ${icon('chevronRight', 14)}</button>
      </div>
      <div class="rw-clear-body">
        <div class="rw-clear-config">
          ${runMapPickerHTML(cat, cfg, 'clear')}
          <div class="rw-count-row">
            <div class="rw-block">
              <label class="rw-label" for="rwClearTimes">执行次数 <small>1–200 次</small></label>
              <div class="rw-number-wrap"><input id="rwClearTimes" data-clear-main-field="times" type="number" min="1" max="200" step="1" value="${esc(cfg.times)}" ${busy ? 'disabled' : ''}><span>次</span></div>
            </div>
            <div class="rw-quick-wrap"><span>快捷次数</span><div class="rw-quick-list">${[1, 3, 5, 10].map(n => `<button type="button" class="rw-quick" data-fast-times="${n}" ${busy ? 'disabled' : ''}>${n} 次</button>`).join('')}</div></div>
          </div>
          <div class="rw-picked-policy">
            <div class="rw-picked-item"><span>${icon('target', 16)}</span><div><small>结算方式</small><strong>${esc(progressName(cfg.progress))}</strong></div></div>
            <div class="rw-picked-item"><span>${icon('layers', 16)}</span><div><small>拾取范围</small><strong>${esc(lootName)}</strong></div></div>
            <div class="rw-picked-item"><span>${icon('swords', 16)}</span><div><small>地图与 Boss 路线</small><strong>${esc(stage?.map_name || '未归类')} · ${esc(runBossSummary(stage))}</strong></div></div>
            ${cfg.allow_supplies ? `<div class="rw-picked-item"><span>${icon('gift', 16)}</span><div><small>额外拾取</small><strong>恢复类消耗品</strong></div></div>` : ''}
          </div>
          ${mainProblem ? `<p class="rw-problem">${icon('alert', 15)}<span>${esc(mainProblem)}</span></p>` : ''}
        </div>
        <div class="rw-launch">
          <div class="rw-launch-head"><span class="rw-launch-icon">${icon('play', 18)}</span><div><small>本次执行</small><h3 id="rwClearRunTitle">${esc(stage?.name || '等待选择关卡')} · ${esc(cfg.times)} 次</h3></div></div>
          <p>${cfg.progress === 'keep' ? '只刷图，不推进通关进度。' : '尝试通关并推进通关进度。'}开始前会再次确认，只执行本次。</p>
          <button type="button" class="btn btn-primary rw-start-btn" data-action="clear-main-open" ${frozen || mainProblem ? 'disabled' : ''}>${icon('play', 16)} ${cfg.progress === 'keep' ? '开始刷图' : '开始主线通关'}</button>
          <div class="rw-record">${icon('history', 14)}<span>${esc(farmRecord)}</span></div>
        </div>
      </div>
    </section>`;

    const elitePanel = `<section class="tc-board rw-panel rw-clear-panel" id="rwPanelElite" role="tabpanel" aria-labelledby="rwTabElite">
      <div class="rw-panel-head">
        <span class="rw-head-icon is-indigo">${icon('crown', 20)}</span>
        <div><h3>精英通关</h3><p>按当前方案处理已通关关卡；需要指定副本时，可改为自选扫荡。</p></div>
        <button type="button" class="rw-text-link" data-action="open-options" data-key="RUN_ELITE_FREE" ${busy || !task ? 'disabled' : ''}>调整通关方案 ${icon('chevronRight', 14)}</button>
      </div>
      <div class="rw-clear-body">
        <div class="rw-clear-config">
          <div class="rw-policy-card ${custom ? 'is-custom' : ''}">
            <span class="rw-policy-icon">${icon(modeIcon, 21)}</span>
            <div><small>${custom ? `已选 ${custom.picked.length} 关 · 共 ${custom.rounds} 次` : '当前生效方案'}</small><strong>${esc(bits || '暂无可用方案')}</strong></div>
          </div>
          <div class="rw-elite-tools">
            <div class="rw-cost-pill ${custom || ex.mode === 'sweep' ? 'is-warn' : ''}">${icon(ex.mode === 'sweep' ? 'bolt' : 'shield', 14)}<span>${esc(eliteCost)}</span></div>
            <button type="button" class="rw-soft-btn" data-ep="open" ${busy || !task ? 'disabled' : ''}>${icon('layers', 15)} 自选关卡扫荡</button>
          </div>
          <p class="rw-elite-note">${icon('info', 14)}<span>${esc(eliteDesc)}</span></p>
          ${eliteProblem ? `<p class="rw-problem">${icon('alert', 15)}<span>${esc(eliteProblem)}</span></p>` : ''}
        </div>
        <div class="rw-launch is-elite">
          <div class="rw-launch-head"><span class="rw-launch-icon is-indigo">${icon('crown', 18)}</span><div><small>本次执行</small><h3>${custom ? '按已选关卡扫荡' : '按当前方案通关'}</h3></div></div>
          <p>只执行这一批，不修改今日任务；开始前还会核对存档与范围。</p>
          <button type="button" class="btn btn-primary rw-start-btn" data-action="clear-elite-open" ${frozen || eliteProblem ? 'disabled' : ''}>${icon('play', 16)} 开始精英通关</button>
          <div class="rw-record">${icon('history', 14)}<span>${esc(eliteRecord)}</span></div>
        </div>
      </div>
    </section>`;

    return `<div class="page tc-page rw-page rw-clear-page">
      <header class="tc-hero rw-hero">
        <div class="tc-hero-copy"><div class="tc-eyebrow"><span></span>QUICK RUN · 快捷通关</div><h2>一键通关</h2><p>挑一种要处理的内容，核对方案和次数后再开始。主线与精英各自独立执行，不会自动修改今日安排。</p></div>
        <div class="rw-hero-tools"><button type="button" class="rw-boat-link" data-nav="tool/boat">${icon('sailboat', 15)} 时光之舟</button><span class="rw-chip is-${hero[1]}"><span class="rw-chip-icon">${icon(heroIcon, 18)}</span><span><small>${isElite ? '精英通关状态' : '主线刷图状态'}</small><strong>${esc(hero[0])}</strong></span></span></div>
      </header>
      ${!ready || busy ? `<div class="rw-notice">${icon('info', 16)}<span>${!ready ? '请先检查账号与存档。' : '其他任务正在进行，结束后再开始。'}</span></div>` : ''}
      <div class="rw-tabs" role="tablist" aria-label="通关类型">
        <button type="button" role="tab" id="rwTabMain" aria-controls="rwPanelMain" aria-selected="${!isElite}" class="rw-tab ${!isElite ? 'is-active' : ''}" data-rw-tab="main"><span class="rw-tab-icon">${icon('map', 20)}</span><span><strong>主线关卡</strong><small>自选关卡 · 刷图或推进进度</small></span><em>${icon('arrowRight', 16)}</em></button>
        <button type="button" role="tab" id="rwTabElite" aria-controls="rwPanelElite" aria-selected="${isElite}" class="rw-tab ${isElite ? 'is-active' : ''}" data-rw-tab="elite"><span class="rw-tab-icon">${icon('crown', 20)}</span><span><strong>精英通关</strong><small>当前方案 · 免费首翻或自选扫荡</small></span><em>${icon('arrowRight', 16)}</em></button>
      </div>
      ${isElite ? elitePanel : mainPanel}
      <div class="rw-footnote">${icon('shield', 15)}<span>开始前会再次确认，只执行本次。需要长期调整时，再进入详细参数或通关方案。</span></div>
    </div>`;
  }

  function renderFarmPage() {
    const cat = farmCatalog();
    const farm = ui.boot?.farm || { status: 'idle', lines: [], completed: 0, total: 0 };
    const eng = engineInfo();
    const cfg = clearMainConfig();
    const busyElsewhere = !farmRunning() && clearAnythingRunning();
    const running = farmRunning();
    const statusMeta = { idle: ['尚未启动', 'idle'], running: ['真实刷图中', 'running'], done: ['本批完成', 'done'], failed: ['失败 · 需核对', 'failed'], stopped: ['已请求停止', 'stopped'] };
    const status = statusMeta[farm.status] || statusMeta.failed;
    const pct = farm.total ? Math.min(100, Math.round(farm.completed / farm.total * 100)) : 0;
    const loots = (cat.loots || []).map(l => `<label class="farm-radio rw-option ${cfg.loot === l.id ? 'active' : ''}"><input type="radio" name="farmLoot" value="${esc(l.id)}" ${cfg.loot === l.id ? 'checked' : ''}><span><strong>${esc(runLootName(cat, l.id))}</strong><small>${esc(l.help || '')}</small></span></label>`).join('');
    const progress = (cat.progress || []).map(p => {
      const title = p.id === 'increase' ? '推进通关进度' : p.id === 'keep' ? '只刷图，不推进进度' : p.label;
      return `<label class="farm-radio rw-option ${cfg.progress === p.id ? 'active' : ''}"><input type="radio" name="farmProgress" value="${esc(p.id)}" ${cfg.progress === p.id ? 'checked' : ''}><span><strong>${esc(title)}</strong><small>${esc(p.help)}</small></span></label>`;
    }).join('');
    const lines = (farm.lines || []).map(line => `<div class="farm-log-line">${esc(line)}</div>`).join('') || '<span class="rw-empty-log">尚无真实刷图日志。开始后，这里只显示脱敏后的执行进度。</span>';
    const stage = (cat.stages || []).find(s => s.mid === Number(cfg.mid));
    const lootName = runLootName(cat, cfg.loot);
    const startDisabled = running || busyElsewhere || !eng.ready || !cat.available;
    const blocked = startDisabled && !running ? (!eng.ready ? '内置引擎尚未就绪，暂时不能开始。' : !cat.available ? '主线关卡配置暂不可用。' : busyElsewhere ? '其他真实写入任务正在进行，结束后再开始。' : '') : '';
    const statusIcon = running ? 'swords' : status[1] === 'done' ? 'check' : status[1] === 'failed' || status[1] === 'stopped' ? 'alert' : 'map';
    const statusName = farm.stage?.name || (running ? '正在进入副本' : stage?.name || '等待选择关卡');
    return `<div class="page tc-page rw-page rw-farm-page">
      <header class="tc-hero rw-hero">
        <div class="tc-hero-copy"><div class="tc-eyebrow"><span></span>MAIN STORY · 主线挑战</div><h2>主线刷图</h2><p>挑一个主线关卡，按次数、结算方式和拾取范围完成一批真实战斗。参数改动只影响确认后的下一批，不会自动续跑。</p></div>
        <span class="rw-chip is-${status[1]}"><span class="rw-chip-icon">${icon(statusIcon, 18)}</span><span><small>主线刷图状态</small><strong>${esc(status[0])}</strong></span></span>
      </header>
      <div class="rw-farm-layout">
        <div class="rw-farm-main">
          <section class="tc-board rw-panel">
            <div class="rw-panel-head"><span class="rw-section-num">01</span><div><h3>地图与 Boss 关卡</h3><p>先按所属地图找 Boss，再选具体关卡与次数；只提交所选关卡，不会自动改选下一关。</p></div></div>
            <div class="rw-panel-body">
              ${runMapPickerHTML(cat, cfg, 'farm')}
              <p class="rw-hint">${icon('info', 13)} 已载入 ${cat.stages?.length || 0} 关官方配置；需先满足该关前置条件，Boss 路线仅说明此关是否含对应房间。</p>
              <div class="rw-count-row">
                <div class="rw-block"><label class="rw-label" for="farmTimes">执行次数 <small>1–200 次</small></label><div class="rw-number-wrap"><input id="farmTimes" data-farm-field="times" type="number" min="1" max="200" step="1" value="${esc(cfg.times)}"><span>次</span></div></div>
              </div>
            </div>
          </section>

          <section class="tc-board rw-panel">
            <div class="rw-panel-head"><span class="rw-section-num">02</span><div><h3>结算与拾取</h3><p>决定这一批怎样结算、顺路拿哪些掉落。</p></div></div>
            <div class="rw-panel-body">
              <div class="rw-subsection"><div class="rw-subhead"><h4>结算方式</h4><span>决定是否推进主线通关进度</span></div><div class="rw-options">${progress}</div></div>
              <div class="rw-subsection"><div class="rw-subhead"><h4>拾取范围</h4><span>按关卡路线选择，材料只拾取不自动使用</span></div><div class="rw-options is-loot">${loots}</div></div>
              <label class="farm-check rw-supplies"><input type="checkbox" id="farmSupplies" ${cfg.allow_supplies ? 'checked' : ''}><span><strong>顺手拾取恢复类消耗品</strong><small>包括萝卜、蟠桃、蓝瓶、蓝壶；只拾取，不自动使用。</small></span></label>
              <details class="rw-advanced"><summary>${icon('clock', 17)}<span><strong>等待节奏</strong><small>当前为 ${esc(cfg.base_seconds)} / ${esc(cfg.boss_seconds)} / ${esc(cfg.round_seconds)} 秒 · 熟悉后再调整</small></span>${icon('chevronDown', 16)}</summary>
                <div class="rw-timing-grid">
                  <label class="rw-mini-field"><span>小怪阶段 <em>秒</em></span><input data-farm-field="base_seconds" type="number" min="0" max="300" value="${esc(cfg.base_seconds)}"><small>0–300 秒，按本机关卡进度设置。</small></label>
                  <label class="rw-mini-field"><span>Boss 房 <em>秒</em></span><input data-farm-field="boss_seconds" type="number" min="0" max="300" value="${esc(cfg.boss_seconds)}"><small>仅路线进入 Boss 房时生效。</small></label>
                  <label class="rw-mini-field"><span>回合间隔 <em>秒</em></span><input data-farm-field="round_seconds" type="number" min="0" max="300" value="${esc(cfg.round_seconds)}"><small>每轮之间等待，0–300 秒。</small></label>
                </div>
              </details>
            </div>
          </section>
        </div>

        <aside class="rw-side">
          <section class="tc-board rw-status is-${status[1]}">
            <div class="rw-status-head"><div><small>主线刷图 · ${esc(status[0])}</small><h3>${esc(statusName)}</h3></div><span class="rw-status-seal">${icon(statusIcon, 21)}</span></div>
            ${farm.status === 'idle'
              ? `<div class="rw-summary"><div><span>关卡</span><strong>${esc(cfg.mid)} · ${esc(stage?.name || '未选择')}</strong></div><div><span>所属地图</span><strong>${esc(stage?.map_name || '未归类')}</strong></div><div><span>Boss 路线</span><strong>${esc(runBossSummary(stage))}</strong></div><div><span>次数</span><strong>${esc(cfg.times)} 次</strong></div><div><span>结算</span><strong>${esc(progressName(cfg.progress))}</strong></div><div><span>拾取</span><strong>${esc(lootName)}${cfg.allow_supplies ? '，另拾取恢复品' : ''}</strong></div></div>`
              : `<div class="rw-progress"><div><strong>已确认提交 ${Number(farm.completed || 0)} / ${Number(farm.total || farm.times || 0)} 次</strong><span>${pct}%</span></div><i><b style="width:${pct}%"></b></i></div><p class="rw-summary-text">${esc(farm.summary || '')}</p>${farm.error ? `<p class="rw-problem">${icon('alert', 15)}<span>${esc(farm.error)}</span></p>` : ''}${farm.partial ? `<div class="rw-live-warning">${icon('alert', 15)}<span>已发生部分真实操作，停止或失败都不代表角色、背包和关卡进度已恢复。</span></div>` : ''}<div class="rw-live-logs"><div class="rw-live-title">脱敏执行进度</div>${lines}</div>`}
            <div class="rw-cta">${running ? `<button type="button" class="btn btn-danger rw-start-btn" data-action="farm-stop" ${ui.busy ? 'disabled' : ''}>${icon('stop', 16)}停止真实刷图</button>` : `<button type="button" class="btn btn-primary rw-start-btn" data-action="farm-open" ${startDisabled ? 'disabled' : ''}>${icon('play', 16)}开始真实刷图</button>`}</div>
            ${blocked ? `<p class="rw-blocked">${esc(blocked)}</p>` : ''}
            <div class="rw-safety">${icon(running ? 'alert' : 'shield', 15)}<span>${running ? '正在真实操作账号，请勿同时在游戏内使用同一角色。停止会在当前请求或结算后生效，已完成次数不会回滚。' : '会真实进入副本、战斗并改变背包或进度，不是预览。开始前会再次确认，只执行这一批；失败不会自动重发。'}</span></div>
          </section>
          <div class="rw-side-tip">${icon('clock', 15)}<span>每次确认只跑一批。中途异常请先到游戏核对角色、背包与关卡进度。</span></div>
        </aside>
      </div>
    </div>`;
  }

  // ───────────────────────────── Weekly: 十绝阵 ─────────────────────────────
  // A focused single-run desk. It saves only this task's two documented
  // options and never starts a run without the existing real confirmation.
  function haloChoices(key) {
    const task = ui.taskMap.get('RUN_HALO_SOLO');
    const opt = task?.options?.find(o => o.key === key);
    return (opt?.choices || []).map(c => ({ value: String(c.value), label: String(c.label || c.value), description: String(c.description || '') }));
  }
  function haloScoreTitle(value) {
    if (String(value) === '3000') return '三席档 · 3000 分';
    if (String(value) === '1000') return '单席档 · 1000 分';
    return haloChoices('score').find(c => c.value === String(value))?.label || '奖励档位待核对';
  }
  async function setHaloChoice(key, value) {
    const task = ui.taskMap.get('RUN_HALO_SOLO');
    if (!task || ui.busy || isRunning() || queryRunning() || actionRunning() || farmRunning() || boatRunning() || marketRunning() || inventoryRunning() || manhuangTeamRunning()) return;
    if (!['score', 'attempts'].includes(key)) return;
    value = String(value);
    if (!haloChoices(key).some(c => c.value === value)) return;
    const current = savedOptions(task);
    if (String(current[key]) === value) return;
    const next = { ...current, [key]: value };
    const data = await mutate('/api/task-options/RUN_HALO_SOLO', 'PUT', { options: next });
    if (data) showToast(key === 'score' ? `十绝阵奖励档位已保存为 ${haloScoreTitle(value)}。` : `十绝阵本次最多执行 ${value} 局已保存。`, 'success');
  }
  function renderHaloPage() {
    const task = ui.taskMap.get('RUN_HALO_SOLO');
    const eng = engineInfo();
    const supported = !!task && realProduct() && realSupported('RUN_HALO_SOLO');
    const values = task ? savedOptions(task) : {};
    const score = String(values.score ?? '3000');
    const attempts = String(values.attempts ?? '1');
    const scores = haloChoices('score');
    const counts = haloChoices('attempts');
    const activeRun = ui.boot?.active_run || null;
    const recentRuns = [activeRun, ...(ui.boot?.runs || [])].filter(Boolean);
    const haloRun = recentRuns.find(r => Array.isArray(r.tasks) && r.tasks.some(t => t?.key === 'RUN_HALO_SOLO'));
    const activeHaloTask = activeRun?.tasks?.find(t => t?.key === 'RUN_HALO_SOLO');
    const haloTask = activeHaloTask || haloRun?.tasks?.find(t => t?.key === 'RUN_HALO_SOLO');
    const haloActive = !!activeHaloTask;
    const blockers = [isRunning(), queryRunning(), actionRunning(), farmRunning(), boatRunning(), marketRunning(), inventoryRunning(), manhuangTeamRunning()];
    const otherBusy = blockers.some(Boolean);
    const editLocked = ui.busy || otherBusy;
    const execDisabled = editLocked || !eng.ready || !supported;
    const state = haloActive ? ['十绝阵执行中', 'running'] : otherBusy || ui.busy ? ['其他操作进行中', 'running'] : !supported ? ['当前版本未开放', 'failed'] : !eng.ready ? ['环境未就绪', 'failed'] : ['等待开始', 'idle'];
    const stateIcon = state[1] === 'running' ? 'flame' : state[1] === 'failed' ? 'alert' : 'shield';
    const tier = haloScoreTitle(score);
    const chosenCount = counts.find(c => c.value === attempts);
    const countLabel = chosenCount?.label || `${attempts} 局`;
    const tierCards = scores.map(choice => {
      const selected = choice.value === score;
      const isTarget = choice.value === '3000';
      const title = haloScoreTitle(choice.value);
      const copyText = isTarget ? '单账号提交三席结算，目标为更高奖励档。' : '单账号提交单席结算，可先用于核对流程。';
      return `<button type="button" role="radio" aria-checked="${selected}" class="halo-tier ${selected ? 'is-selected' : ''} ${isTarget ? 'is-target' : ''}" data-action="set-halo-option" data-key="score" data-value="${esc(choice.value)}" ${editLocked ? 'disabled' : ''}>
        <span class="halo-tier-icon">${icon(isTarget ? 'crown' : 'target', 20)}</span>
        <span class="halo-tier-copy"><span class="halo-tier-title"><strong>${esc(title)}</strong>${isTarget ? '<em>多人档目标</em>' : '<em>基础档位</em>'}</span><small>${esc(copyText)}</small></span>
        <span class="halo-radio">${selected ? icon('check', 12) : ''}</span>
      </button>`;
    }).join('');
    const countButtons = counts.map(choice => `<button type="button" class="halo-count ${choice.value === attempts ? 'is-selected' : ''}" aria-pressed="${choice.value === attempts}" data-action="set-halo-option" data-key="attempts" data-value="${esc(choice.value)}" ${editLocked ? 'disabled' : ''}>${esc(choice.label)}</button>`).join('');
    const q = ui.boot?.query;
    const queryingThis = q?.id === 'main_stage_status' && q.status === 'running';
    const snap = q?.id === 'main_stage_status' && q.status === 'done' && q.halo && Number.isInteger(q.halo.remain) && q.halo.remain >= 0 ? q.halo.remain : null;
    const readOnlyDisabled = editLocked || queryRunning() || !eng.ready;
    const blocked = supported && eng.ready && !execDisabled ? '' : !task ? '当前版本目录中没有十绝阵入口。' : !supported ? '当前版本尚未放行十绝阵真实执行。' : !eng.ready ? '执行环境尚未就绪，请先检查账号与存档。' : haloActive ? '十绝阵正在执行，可在右上角停止本次真实执行。' : '其他操作正在进行，请稍后再开始。';
    const taskStatusMeta = { done: ['已完成', 'done'], running: ['执行中', 'running'], pending: ['等待执行', 'idle'], failed: ['未完成', 'failed'], skipped: ['已跳过', 'idle'], stopped: ['已停止', 'stopped'] };
    const recentMeta = haloTask ? (taskStatusMeta[haloTask.status] || ['已有记录', 'idle']) : null;
    const recentHTML = haloTask
      ? `<div class="halo-recent-row"><span class="tone-dot is-${recentMeta[1]}"></span><div><strong>最近一次 · ${esc(recentMeta[0])}</strong><small>${esc(haloRun.ended_at || haloRun.started_at ? fmtDate(haloRun.ended_at || haloRun.started_at) : '本次运行')} · 执行记录不等于到账确认，以游戏内次数与背包为准。</small></div></div>`
      : `<div class="halo-recent-row"><span class="tone-dot"></span><div><strong>尚无十绝阵执行记录</strong><small>这里只显示本机执行记录，当前不会自动运行。</small></div></div>`;
    return `<div class="page tc-page rw-page halo-page">
      <header class="tc-hero rw-hero">
        <div class="tc-hero-copy"><div class="tc-eyebrow"><span></span>WEEKLY CHALLENGE · 周常挑战</div><h2>十绝阵</h2><p>用当前角色单独处理一档奖励。选好目标档位与本次局数，核对后只执行这一次，不改动今日任务安排。</p></div>
        <div class="rw-hero-tools"><button type="button" class="rw-boat-link" data-nav="tool/clear">${icon('swords', 15)} 一键通关</button><span class="rw-chip is-${state[1]}"><span class="rw-chip-icon">${icon(stateIcon, 18)}</span><span><small>十绝阵状态</small><strong>${esc(state[0])}</strong></span></span></div>
      </header>
      <div class="halo-note">${icon('info', 15)}<span>单账号提交结算，不邀请队友；目标是三席档奖励，<strong>是否达成档位与最终到账均由服务器判定</strong>。</span></div>
      <div class="rw-farm-layout halo-layout">
        <div class="rw-farm-main">
          <section class="tc-board rw-panel">
            <div class="rw-panel-head"><span class="rw-section-num">01</span><div><h3>选择奖励档位</h3><p>档位决定本次提交的结算规模；3000 分档是本功能的优先验证目标。</p></div></div>
            <div class="rw-panel-body">
              <div class="halo-tiers" role="radiogroup" aria-label="十绝阵奖励档位">${tierCards || '<span class="rw-empty-log">当前版本未提供奖励档位。</span>'}</div>
              <p class="rw-hint">${icon('shield', 13)} 档位只影响本次十绝阵结算，不会改动其他任务、不会购买翻倍或额外奖励。${scores.some(c => c.value === '3000') ? '三席档是优先验证的多人档方案，实际档位与奖励以服务器结算为准。' : ''}</p>
            </div>
          </section>
          <section class="tc-board rw-panel">
            <div class="rw-panel-head"><span class="rw-section-num">02</span><div><h3>本次最多执行几局</h3><p>每一局都按存档里已有的免费奖励次数来，不预支、不购买。</p></div></div>
            <div class="rw-panel-body">
              <div class="halo-counts" role="group" aria-label="本次最多执行局数">${countButtons || '<span class="rw-empty-log">当前版本未提供局数设置。</span>'}</div>
              <div class="halo-count-explain">${icon('layers', 15)}<span>当前选择：<strong>${esc(countLabel)}</strong>。一局完成并核对后才进入下一局；次数用完即停，任一局未确认完成就停止，不自动重试。</span></div>
              <div class="halo-readonly ${snap !== null ? 'has-count' : ''}">
                <div class="halo-readonly-copy"><span class="halo-readonly-icon">${icon('search', 17)}</span><div><small>角色次数快照 · 只读</small><strong>${queryingThis ? '正在读取存档…' : snap !== null ? `已存奖励次数 ${snap} 次` : '尚未读取当前剩余次数'}</strong><p>${snap !== null ? `${esc(fmtDate(q.ended_at))} 读取。快照可能过时，开始后仍会重新核对；只读不会消耗次数。` : '可以先只读核对存档里的剩余次数，不会建房、战斗或领奖。'}</p></div></div>
                <button type="button" class="halo-quiet-btn" data-action="query-open" data-query="main_stage_status" ${readOnlyDisabled ? 'disabled' : ''}>${icon(queryingThis ? 'rotate' : 'search', 14)}${queryingThis ? '读取中…' : snap !== null ? '重新核对' : '核对剩余次数'}</button>
              </div>
            </div>
          </section>
        </div>
        <aside class="rw-side">
          <section class="tc-board rw-status halo-status is-${state[1]}">
            <div class="rw-status-head"><div><small>本次执行 · ${esc(state[0])}</small><h3>${esc(tier)}</h3></div><span class="rw-status-seal">${icon('flame', 21)}</span></div>
            <div class="rw-summary"><div><span>奖励档位</span><strong>${esc(score === '3000' ? '三席档 / 3000 分' : score === '1000' ? '单席档 / 1000 分' : tier)}</strong></div><div><span>本次上限</span><strong>${esc(countLabel)}</strong></div><div><span>次数来源</span><strong>仅用已存奖励次数</strong></div><div><span>额外消耗</span><strong>不购买次数、不翻倍</strong></div></div>
            <div class="rw-cta"><button type="button" class="btn btn-primary rw-start-btn halo-launch" data-action="open-halo-run" ${execDisabled ? 'disabled' : ''}>${icon(haloActive ? 'flame' : 'play', 16)}${haloActive ? '十绝阵执行中…' : '单独执行十绝阵'}</button></div>
            ${blocked ? `<p class="rw-blocked">${icon('info', 14)}<span>${esc(blocked)}</span></p>` : ''}
            <div class="rw-safety">${icon('alert', 15)}<span>会真实操作当前账号并可能扣除奖励次数、改变背包。开始前仍需确认；若结算或回读异常会停止，请先到游戏核对，不连续重试。</span></div>
            <div class="halo-recent">${recentHTML}</div>
          </section>
          <div class="rw-side-tip">${icon('shield', 15)}<span>想先核对流程可从 1000 分档开始；3000 分档用于验证单账号拿多人档奖励。</span></div>
        </aside>
      </div>
    </div>`;
  }
  function renderManhuangTeamPage() {
    const ex = ui.boot?.manhuang_team || {}, stages = ex.stages || [], profiles = ex.profiles || [], rec = ex.record || null;
    const eng = engineInfo(), d = manhuangTeamDraft(), issue = manhuangTeamIssue(d);
    const running = manhuangTeamRunning(), otherRunning = clearAnythingRunning() && !running;
    const editingDisabled = running || otherRunning || ui.busy;
    const modeReady = !!(ex.enabled && ex.runner_available && realProduct() && eng.ready);
    const meta = rec ? (MANHUANG_TEAM_STATUS_META[rec.status] || ['已保存记录', 'done']) : ['尚未开始', 'ready'];
    const stage = stages.find(s => s.mid === d.mid);
    const stageOptions = `<option value="">请选择本次多人关卡</option>` + stages.map(s => `<option value="${s.mid}" ${d.mid === s.mid ? 'selected' : ''}>${esc(String(s.mid).slice(1, 3))} · ${esc(s.name)}（${esc(s.mid)}）</option>`).join('');
    const profileRows = profiles.map(p => {
      const checked = d.profiles.includes(p.id);
      return `<label class="mh-profile ${checked ? 'is-picked' : ''}"><input type="checkbox" data-manhuang-profile="${esc(p.id)}" ${checked ? 'checked' : ''} ${editingDisabled ? 'disabled' : ''}><span class="mh-profile-avatar">${icon('user', 18)}</span><span class="mh-profile-copy"><strong>${esc(p.label || '已保存存档')}</strong><small>${p.active ? '当前展示存档' : '本机已保存账号'} · 存档 ${esc(displaySlot(p.slot))} · 仅提交脱敏编号</small></span></label>`;
    }).join('');
    const profilesHTML = profileRows || `<div class="mh-empty-profiles">${icon('user', 20)}<div><strong>还没有可选择的已保存账号</strong><p>请先在账号面板登录并保存至少两个不同账号；本工具不会向页面、日志或历史记录写入密码与 Cookie。</p><button type="button" class="btn btn-secondary" data-action="open-accounts">${icon('user', 15)}打开账号面板</button></div></div>`;
    const logLines = (ui.boot?.logs || []).filter(row => String(row.message || '').startsWith('[蛮荒组队]')).slice(-12).map(row => `<div class="farm-log-line">${esc(row.message)}</div>`).join('');
    const facts = (rec?.facts || []).map(row => `<div class="mh-fact"><small>${esc(row.label)}</small><strong>${esc(row.value)}</strong></div>`).join('');
    const history = (ex.history || []).slice(1, 6).map(row => {
      const hm = MANHUANG_TEAM_STATUS_META[row.status] || ['历史记录', 'done'];
      return `<div class="mh-history-row"><span>${esc(fmtDate(row.started_at))}</span><b>${esc(row.stage_name || '蛮荒组队')}</b><em class="tone-${esc(hm[1])}">${esc(hm[0])}</em></div>`;
    }).join('');
    const gateHTML = !ex.enabled
      ? `<div class="mh-gate closed">${icon('lock', 16)}<span><strong>真实多人写入默认关闭</strong> 当前可查看关卡与已保存账号。只有本机所有者启用 <code>LANYUE_MANHUANG_TEAM_LIVE_WRITE=1</code> 并重新打开工作台后，才会开放真实提交；这里不会自动连接游戏。</span></div>`
      : !modeReady ? `<div class="mh-gate closed">${icon('alert', 16)}<span><strong>执行环境尚未就绪</strong> ${esc(!realProduct() ? '仅独立真实产品可用。' : !eng.ready ? '真实引擎尚未就绪。' : '多人蛮荒隔离进程组件不可用。')}</span></div>`
      : `<div class="mh-gate ready">${icon('shield', 16)}<span><strong>真实多人通道已启用</strong> 仍需选择两名或三名成员、确认关卡与轮数，并在弹窗中再次勾选确认；不会自动开始。</span></div>`;
    return `<div class="page mh-team-page">
      <div class="page-head"><div class="page-heading with-icon"><span class="page-icon tone-mint">${icon('gamepad', 25)}</span><div><div class="page-eyebrow">独立工具 · 真实多人奖励</div><h2>蛮荒组队</h2><p>两位或三位已保存角色依次加入同一房间、共同结算，并逐位核对各自实际到包的共享宝箱奖励。</p></div></div><span class="result-badge ${running ? 'running' : modeReady ? 'ready' : 'idle'}">${running ? '真实多人流程进行中' : modeReady ? '多人通道已启用' : '真实写入默认关闭'}</span></div>
      <div class="farm-broadcast ${running ? 'real' : ''}">${icon(running ? 'alert' : 'shield', 18)}<div><strong>${running ? '正在真实操作多个账号，请勿同时在游戏内操作这些角色。' : '这里不是单账号日常任务的隐藏分支：多人奖励会真实建房、进入战斗副本、结算并分别领取。'}</strong><span>只按本次确认的关卡与最多轮数执行一次。若任一成员次数不足或背包无空位，提交前整队拒绝；一旦开始，异常或结果不明立即停止，不自动重试、不自动切换成员或关卡。</span></div></div>
      <div class="farm-layout"><div class="farm-main">
        <section class="query-board"><div class="board-head"><div><div class="eyebrow">本次真实多人计划</div><h3>选择关卡、轮数与队友存档</h3></div><span class="farm-note">${icon(running ? 'alert' : 'shield', 13)}${running ? '独占执行中' : '多账号真实写入'}</span></div>
          <div class="farm-grid mh-team-fields">
            <label class="farm-field"><span>官方蛮荒关卡</span><select id="manhuangTeamMid" data-manhuang-field="mid" ${editingDisabled ? 'disabled' : ''}>${stageOptions}</select><small>仅 13 个官方多人关卡（1400101–1400113）。不会自动改选更高关。</small></label>
            <label class="farm-field"><span>本次最多执行轮数</span><input id="manhuangTeamRounds" data-manhuang-field="rounds" type="number" min="1" max="5" step="1" value="${esc(d.rounds)}" ${editingDisabled ? 'disabled' : ''}><small>1–5 轮；实际轮数还受服务器已存共享次数最少的成员限制，不购买次数。</small></label>
          </div>
          <div class="mh-team-pick-head"><div><strong>选择 2 位或 3 位不同成员</strong><small>按勾选顺序入队，第一位负责建房；只显示脱敏编号与掩码昵称。</small></div><span class="mh-pick-count ${d.profiles.length >= 2 && d.profiles.length <= 3 ? 'ok' : ''}">已选 ${d.profiles.length} / 3</span></div>
          <div class="mh-team-profiles">${profilesHTML}</div>
          <div class="mh-team-gate">${gateHTML}${issue && profiles.length >= 2 ? `<div class="mh-draft-issue">${icon('info', 15)}<span>${esc(issue)}</span></div>` : ''}</div>
          <div class="farm-actions"><button type="button" class="btn btn-real btn-lg" data-manhuang-open ${!modeReady || !!issue || running || otherRunning || ui.busy ? 'disabled' : ''}>${icon('gamepad', 17)}开始真实多人组队</button>${running ? `<button type="button" class="btn btn-danger" data-manhuang-stop ${ui.busy ? 'disabled' : ''}>${icon('stop', 16)}停止多人流程</button>` : `<button type="button" class="btn btn-secondary" data-action="open-accounts">${icon('user', 15)}管理已保存账号</button>`}</div>
        </section>
        <section class="query-board mh-team-rules"><div class="board-head"><div><div class="eyebrow">提交前后分别核对什么</div><h3>严格多人结算边界</h3></div><span class="mh-rules-icon">${icon('layers', 20)}</span></div>
          <div class="mh-rule-grid">
            <div><span>01</span><strong>连接后只读预检</strong><p>核对全部成员的官方关卡、通关与剩余共享次数、钱包及普通背包空格。任一不满足或未连接成功，不建房。</p></div>
            <div><span>02</span><strong>同一房间与实例</strong><p>确认成员集合完全一致、全部登录同一战斗实例后再进入。每次只走一轮确认计划，不并发多批、不重领。</p></div>
            <div><span>03</span><strong>每位成员分别结算</strong><p>按每位成员实际掉落索引逐项领取；只接受本关配置的材料，不自动合并、出售或使用奖励。</p></div>
            <div><span>04</span><strong>回读不符即停止</strong><p>逐位刷新，核对共享次数恰减 1、实际入包等于本次全部奖励且钱包未变。异常会记为结果未知，请先到游戏核对。</p></div>
          </div>
        </section>
      </div><aside class="farm-aside"><section class="result-panel farm-status mh-team-status"><div class="result-head"><span class="result-icon ${meta[1]}">${icon(meta[1] === 'running' || meta[1] === 'submitting' || meta[1] === 'verifying' ? 'gamepad' : meta[1] === 'done' ? 'check' : 'alert', 20)}</span><div><small>蛮荒组队 · ${esc(meta[0])}</small><h3>${esc(rec?.stage_name || stage?.name || '等待选择关卡与成员')}</h3></div></div>
        ${!rec ? `<p class="farm-muted">尚未启动多人蛮荒。左侧选择关卡、轮数和成员后，还要在确认弹窗中再次勾选。当前准备状态不会登录或发送任何游戏请求。</p>` : `<p class="farm-summary">${esc(rec.summary || '')}</p>${rec.message ? `<p class="farm-error">${esc(rec.message)}</p>` : ''}${rec.status === 'unknown' ? `<div class="farm-partial">${icon('alert', 15)}<span>上次可能已执行部分或全部轮次。请分别核对每位成员的共享宝箱次数、背包和钱包；没有确认前不要连续重试。</span></div>` : ''}${facts ? `<div class="mh-facts">${facts}</div>` : ''}${rec.note ? `<p class="mh-record-note">${icon('info', 14)}<span>${esc(rec.note)}</span></p>` : ''}${running || logLines ? `<div class="farm-log"><div class="farm-log-title">脱敏执行进度</div>${logLines || '<span class="farm-log-empty">隔离进程即将输出核对进度；不会显示账号、Cookie 或底层凭据。</span>'}</div>` : ''}`}
        ${history ? `<div class="mh-history"><div class="farm-log-title">本机最近记录</div>${history}</div>` : ''}
      </section></aside></div>
    </div>`;
  }
  function renderInspectPage() {
    const eng = engineInfo();
    // Boat redemption is a standalone tool beside the other real-write workspaces.
    // Keep its backend branch, but do not bury it among the generic read-only cards.
    const defs = (eng.read_only_tools || []).filter(item => item.id !== 'time_energy_exchange').filter(item=>item.available || ui.boot.query?.id===item.id);
    const query = ui.boot.query || null;
    const locked = isRunning() || actionRunning() || boatRunning() || marketRunning() || inventoryRunning() || manhuangTeamRunning();
    const cards = defs.map(item => {
      const isCurrent = query && query.id === item.id && query.status === 'running';
      const hasResult = query && query.id === item.id && query.status === 'done';
      const unavailable = !item.available || !eng.ready;
      const disabled = unavailable || locked || queryRunning();
      const label = isCurrent ? '查询中…' : hasResult ? '刷新' : '查询';
      const issue = !eng.ready ? '真实环境尚未就绪' : item.issue || '';
      return `
        <article class="query-card ${hasResult ? 'has-result' : ''} ${unavailable ? 'is-unavailable' : ''}" data-query-card="${esc(item.id)}">
          <span class="query-card-icon tone-${esc(item.id)}">${icon(QUERY_ICONS[item.id] || 'search', 22)}</span>
          <div class="query-card-copy">
            ${hasResult?'<small>最近查询</small>':''}
            <h3>${esc(item.label)}</h3>
            ${issue?`<small>${esc(issue)}</small>`:''}

          </div>
          <button type="button" class="btn btn-small query-run-btn ${disabled ? '' : 'btn-primary'}" data-action="query-open" data-query="${esc(item.id)}" ${disabled ? 'disabled' : ''} title="${esc(issue || `只读查询：${item.label}`)}">${icon(isCurrent ? 'search' : 'play', 14)}${label}</button>
        </article>`;
    }).join('');
    return `
      <div class="page inspect-page">
        <div class="page-head">
          <div class="page-heading with-icon">
            <span class="page-icon tone-blue">${icon('search', 24)}</span>
            <div><h2>状态查询</h2><p>只读查询，不修改存档。</p></div>
          </div>
          <span class="live-badge ${eng.ready?'is-ready':''}">${eng.ready?'已就绪':'环境未就绪'}</span>
        </div>
        <div class="inspect-layout">
          <section class="query-board">
            <div class="query-board-head"><div><span>选择查询</span><h3>${defs.length} 项状态读取</h3></div><small>${locked ? '真实写入处理中，暂不可开始新查询' : queryRunning() ? '一项查询进行中，其余卡片暂时锁定' : '需要时再查 · 不自动轮询真实接口'}</small></div>
            <div class="query-list">${cards || `<div class="panel empty-plan"><p>当前执行环境未提供可核对的只读查询。</p></div>`}</div>

          </section>
          ${queryResultHTML(query)}
        </div>
      </div>`;
  }

  // Standalone Boat workspace. It reuses the audited read-only query and
  // single-redemption worker, but owns its navigation instead of living in
  // Today/task cards or in the generic inspect board.
  function renderBoatPage() {
    const eng = engineInfo();
    const def = (eng.read_only_tools || []).find(item => item.id === 'time_energy_exchange');
    const query = ui.boot?.query?.id === 'time_energy_exchange' ? ui.boot.query : null;
    const locked = isRunning() || actionRunning() || boatRunning() || marketRunning() || inventoryRunning() || manhuangTeamRunning();
    const running = queryRunning();
    const unavailable = !eng.ready || !def?.available;
    const disabled = locked || running || unavailable;
    const label = query?.status === 'running' ? '只读核对中…' : query?.status === 'done' ? '重新核对' : '只读核对';
    // 默认关闭真实写入，按实际能力展示入口。
    const exchange = ui.boot?.boat_execution?.enabled && ui.boot.boat_execution.runner_available;
    const idle = `<section class="query-result boat-idle" id="queryResult">
      <strong>${unavailable ? esc(def?.issue || '请先检查账号及查询环境') : '查看时光能量与本周剩余额度'}</strong></section>`;
    return `<div class="page boat-page">
      <div class="page-head"><div class="page-heading with-icon"><div><h2 aria-label="独立工具 · 时光之舟">时光之舟</h2><p>${exchange?'能量查询与兑换':'查询余额与额度，仅试算'}</p></div></div>
      <button type="button" class="btn btn-primary" data-action="query-open" data-query="time_energy_exchange" ${disabled ? 'disabled' : ''}>${icon('search', 15)}${label}</button></div>
      <div class="boat-page-shell">${query ? queryResultHTML(query) : idle}</div>
    </div>`;
  }

  // ───────────────────────────── One audited real write ─────────────────────────────
  function actionKind(action) {
    const id = typeof action === 'string' ? action : action?.action_id || action?.id;
    return id === 'rebirth_reward' ? 'rebirth' : id === 'wish_prev_reward' ? 'wish' : 'login';
  }
  function actionIsRebirth(action) { return actionKind(action) === 'rebirth'; }
  function actionIsWish(action) { return actionKind(action) === 'wish'; }
  function actionJournalName(action) {
    return actionKind(action) === 'rebirth' ? '轮回试炼' : actionKind(action) === 'wish' ? '许愿上期结算' : '五日登录';
  }
  function actionPreviewGates(id) {
    if (actionKind(id) === 'rebirth') return [['只读核对', '窗口 · 层数 · 标记'], ['单次提交', '只选最低可领层'], ['回读复核', '标记 · 期次 · 钱包']];
    if (actionKind(id) === 'wish') return [['只读核对', '期次 · 上期资格 · 钱包'], ['单次提交', '只结算上期奖励'], ['回读复核', 'reward 记录 · 余额']];
    return [['只读核对', '记录 · 档位 · 钱包'], ['单次提交', '只走固定领奖路由'], ['回读复核', '天数 · 实际到账']];
  }
  function actionGateHTML(action) {
    const stage = action.status === 'running' ? 0 : action.status === 'submitting' ? 1 : 2;
    const labels = actionPreviewGates(action.action_id);
    return `<div class="action-gate" aria-label="受控领奖当前阶段">${labels.map((row, index) => `
      <div class="action-gate-step ${index < stage ? 'is-done' : index === stage ? 'is-current' : ''}">
        <span>${index < stage ? icon('check', 13) : String(index + 1).padStart(2, '0')}</span>
        <div><strong>${row[0]}</strong><small>${row[1]}</small></div>
      </div>`).join('')}</div>`;
  }
  function actionFactsHTML(facts) {
    return `<div class="action-facts">${(facts || []).map(f => `<div class="query-fact"><span>${esc(f.label)}</span><strong>${esc(f.value)}</strong></div>`).join('')}</div>`;
  }
  function actionResultHTML(action, selected) {
    if (!action) {
      if (actionIsWish(selected)) {
        return `
        <section class="action-result is-idle" id="actionResult">
          <div class="query-result-head"><span class="query-seal">${icon('shield', 21)}</span><div><div class="query-eyebrow">本次会话 · 尚无结算动作</div><h3>等待一次明确的许愿上期结算</h3></div></div>
          <div class="action-empty-art">${icon('sparkles', 38)}</div>
          <strong>先核对上期资格，再结算一次</strong>
          <p>确认后才登录原账号。提交前核对期次、上期参与格数、可领标记与钱包，不参与本期许愿或购买次数；只有原脚本确认可领才发出这一次空参请求。</p>
          <ul class="query-promises action-promises"><li>${icon('check', 14)}固定上期结算，只领取 1 格奖励</li><li>${icon('check', 14)}不参与本期、不购买次数、不自动重发</li><li>${icon('check', 14)}回包不明确时如实标为“未知”</li></ul>
        </section>`;
      }
      return `
        <section class="action-result is-idle" id="actionResult">
          <div class="query-result-head"><span class="query-seal">${icon('shield', 21)}</span><div><div class="query-eyebrow">本次会话 · 尚无领奖动作</div><h3>等待一次明确的受控领取</h3></div></div>
          <div class="action-empty-art">${icon('gift', 38)}</div>
          <strong>先核对，再提交一次</strong>
          <p>确认后才登录原账号。领取前发现不满足条件会直接停止；只有核对通过才发送这一次免费领奖请求。</p>
          <ul class="query-promises action-promises"><li>${icon('check', 14)}固定一个动作，只领取 1 次</li><li>${icon('check', 14)}不自动重发、不批量循环</li><li>${icon('check', 14)}回包不明确时如实标为“未知”</li></ul>
        </section>`;
    }
    const meta = ACTION_STATUS_META[action.status] || ACTION_STATUS_META.failed;
    const tone = meta.tone;
    const active = ACTION_RUNNING_STATES.has(action.status);
    let inner = '';
    if (active) {
      const submitted = action.status !== 'running';
      const stopLabel = submitted ? '停止等待（结果可能未知）' : '停止本次领奖（尚未提交）';
      inner = `
        <div class="action-progress"><span></span></div>
        <p class="action-live-summary">${esc(action.summary)}</p>
        ${actionGateHTML(action)}
        <p class="action-stage-note">${submitted ? '请求已经发出。此时只做回读复核，不会第二次提交；请稍候或停止等待。' : '还在领取前核对，尚未发送任何领奖请求。核对不满足时会直接结束。'}</p>
        ${submitted ? `<div class="action-stop-warning">${icon('alert', 15)}<span>现在停止只会结束本地进程，已发请求的结果可能无法确认，将记为“未知”，不会自动重发。</span></div>` : ''}
        <div class="action-result-actions"><button type="button" class="btn btn-secondary btn-small" data-action="stop-action">${icon('stop', 15)}${stopLabel}</button></div>`;
    } else if (tone === 'unknown') {
      inner = `
        <div class="action-unknown-alert">${icon('alert', 19)}<div><strong>不要把“未知”当作失败，也不要连续重试。</strong><p>${esc(action.message || '请求可能已经到达服务端，但尚未取得可确认的结果。')}</p></div></div>
        <div class="action-verify-box"><strong>${icon('search', 15)}请先在游戏内核对</strong><ol>${actionIsRebirth(action)
          ? '<li>查看轮回试炼的当前服务器层数、各阶段奖励标记（可领取是否变为已领取），以及点券、元宝余额。</li><li>若已有可领取阶段变成已领取，或余额相应增加：<b>不要重试</b>，保留这条未知记录，工作台不会擅自改成“已完成”。</li><li>若确认奖励仍可领取、余额未变，再使用下方入口，先明确确认已核对，再决定是否重新尝试。</li>'
          : actionIsWish(action)
            ? '<li>查看许愿池上期记录是否已出现 reward 结算标记、上期资格是否已变为不可领取，以及点券、元宝余额是否变化。</li><li>若已出现结算记录或资格已变为不可领取：<b>不要重试</b>，保留这条未知记录，工作台不会擅自改成“已完成”。</li><li>若确认上期奖励仍未结算、余额未变，再使用下方入口，先明确确认已核对，再决定是否重新尝试。</li>'
            : '<li>查看五日登录活动的当前天数，以及宝券、点券、元宝余额是否变化。</li><li>若已经到账或领取天数已推进：<b>不要重试</b>，保留这条未知记录，工作台不会擅自改成“已完成”。</li><li>若确认领取没有生效，再使用下方入口，先明确确认已核对，再决定是否重新尝试。</li>'}</ol></div>
        <div class="action-result-actions"><button type="button" class="btn btn-action-warn btn-small" data-action="action-open">${icon('shield', 15)}我已核对，处理未知结果</button></div>`;
    } else {
      const facts = (action.facts || []).length ? actionFactsHTML(action.facts) : '';
      const messageClass = tone === 'failed' ? 'error' : tone === 'stopped' ? 'stopped' : '';
      const message = action.message ? `<div class="query-message ${messageClass}">${icon(tone === 'failed' ? 'alert' : 'info', 17)}<span>${esc(action.message)}</span></div>` : '';
      const safeNote = action.note ? `<div class="query-read-note action-read-note">${icon('shield', 15)}<span>${esc(action.note)}</span></div>` : '';
      const skippedHint = tone === 'skipped' ? `<p class="action-stage-note">${actionIsRebirth(action) ? '服务器当前层数范围内没有可领取的阶段奖励；不是网络失败，也没有提交领奖请求。' : actionIsWish(action) ? '上期没有可领取的许愿奖励：未参与、记录缺失或已领过；不是网络失败，也没有提交结算请求。' : '这表示当前记录不允许再次领取，或奖励已全部领完；不是网络失败，也没有提交领奖请求。'}</p>` : '';
      inner = `<p class="query-summary action-result-summary">${esc(action.summary)}</p>${facts}${message}${skippedHint}${safeNote}`;
    }
    const duration = action.ended_at ? `用时 ${runDuration(action)}` : '原进程处理中';
    return `
      <section class="action-result tone-${tone} ${active ? 'is-active' : ''}" id="actionResult" data-status="${esc(action.status)}">
        <div class="query-result-head"><span class="query-seal">${icon(meta.icon, 21)}</span><div><div class="query-eyebrow">${icon(tone === 'unknown' || tone === 'failed' ? 'alert' : active ? 'bolt' : 'shield', 12)}${esc(action.status === 'verifying' && actionIsWish(action) ? '已有回包 · 正在核对 reward 记录' : meta.eyebrow)}</div><h3>${esc(action.label)}</h3></div><span class="query-state-pill ${tone}">${esc(meta.label)}</span></div>
        ${inner}
        <div class="query-result-foot">${fmtDate(action.started_at)} <i>·</i> ${esc(duration)} <i>·</i> 受控进程 · 内置查询</div>
      </section>`;
  }
  function actionJournalHTML(rows, selected) {
    if (!rows.length) return `<div class="action-journal-empty">${icon('history', 18)}<span>${actionIsWish(selected) ? '还没有许愿上期结算记录。每次尝试都会单独保留，不并入本地演练历史。' : '还没有受控领奖记录。每次尝试都会单独保留，不并入本地演练历史。'}</span></div>`;
    return `<div class="action-journal-list">${rows.map((row, index) => {
      const meta = ACTION_STATUS_META[row.status] || ACTION_STATUS_META.failed;
      const detail = row.message || row.summary || '';
      return `<div class="action-journal-row tone-${meta.tone}" data-action-status="${esc(row.status)}">
        <span class="action-journal-icon">${icon(meta.icon, 16)}</span>
        <div class="action-journal-copy"><strong>${index === 0 ? '最近一次' : '受控尝试'} · <span>${actionJournalName(row)}</span> · ${fmtDate(row.started_at)}</strong><p title="${esc(detail)}">${esc(detail)}</p></div>
        <span class="action-journal-pill ${meta.tone}">${esc(meta.label)}</span>
      </div>`;
    }).join('')}</div>`;
  }
  function renderActionPage() {
    const eng = engineInfo();
    const defs = controlledActions();
    const item = defs.find(row => row.id === ui.view.id) || null;
    const latestOverall = ui.boot.action || null;
    const action = item ? (latestOverall?.action_id === item.id ? latestOverall : latestAction(item.id)) : latestOverall;
    const gates = actionPreviewGates(item?.id);
    const wishPage = actionIsWish(item);
    const actionIcon = actionKind(item) === 'rebirth' ? 'history' : wishPage ? 'sparkles' : 'gift';
    const journal = ui.boot.actions || [];
    const runningAny = actionRunning();
    const activeHere = runningAny && latestOverall?.action_id === item?.id;
    const busyElsewhere = isRunning() || queryRunning() || (runningAny && !activeHere);
    const unavailable = !item || !item.available || !eng.ready;
    const unknown = item ? latestUnknownAction(item.id) : null;
    const issue = !eng.ready ? '真实环境尚未就绪' : item?.issue || '工作台缺少这个受控动作所需的内置文件。';
    const label = activeHere ? ({ running: '核对中…', submitting: '提交中…', verifying: '复核中…' }[action.status] || '处理中…') : unknown ? '处理未知结果' : actionIsWish(item) ? '受控结算 1 次' : `受控领取 1 ${actionIsRebirth(item) ? '份' : '次'}`;
    const btnClass = unavailable || busyElsewhere || activeHere ? '' : unknown ? 'btn-action-warn' : 'btn-real';
    const actionCard = item ? `
      <article class="controlled-card ${activeHere ? 'is-active' : ''} ${unknown ? 'has-unknown' : ''}" data-controlled-action="${esc(item.id)}">
        <div class="controlled-card-head">
          <span class="controlled-icon">${icon(actionIcon, 28)}</span>
          <div><div class="controlled-eyebrow">${icon('bolt', 12)}${esc(item.eyebrow || '真实写入 · 受控单次')}</div><h3>${esc(item.label)}</h3></div>
        </div>
        <p class="controlled-desc">${esc(item.description || '')}</p>
        <div class="controlled-gates" aria-label="安全边界">
          <div><span>01</span><strong>${gates[0][0]}</strong><small>${gates[0][1]}</small></div><i>${icon('arrowRight', 15)}</i>
          <div><span>02</span><strong>${gates[1][0]}</strong><small>${gates[1][1]}</small></div><i>${icon('arrowRight', 15)}</i>
          <div><span>03</span><strong>${gates[2][0]}</strong><small>${gates[2][1]}</small></div>
        </div>
        <div class="controlled-boundary">${icon('shield', 16)}<span>${esc(unavailable ? issue : item.boundary || '只调用已审计的单次领奖路径。')}</span></div>
        <div class="controlled-card-foot">
          <small>${icon('alert', 13)}不是演练：确认后会真实登录并可能写存档</small>
          <button type="button" class="btn btn-small controlled-run-btn ${btnClass}" data-action="action-open" ${unavailable || busyElsewhere || activeHere ? 'disabled' : ''} title="${esc(unavailable ? issue : unknown ? '先核对上一次未知结果' : '打开真实写入确认')}">${icon(activeHere ? 'search' : unknown ? 'shield' : actionIcon, 15)}${label}</button>
        </div>
      </article>` : `<div class="panel empty-plan"><p>当前执行环境没有提供这个受控动作。</p></div>`;
    return `
      <div class="page action-page">
        <div class="page-head">
          <div class="page-heading with-icon">
            <span class="page-icon tone-action">${icon(wishPage ? 'sparkles' : 'gift', 24)}</span>
            <div><div class="page-eyebrow">进阶模块 · 真实受控写入</div><h2>${wishPage ? '许愿上期结算' : '受控领奖'}</h2><p>${wishPage ? '只把一次已经核对过上期资格与领奖标记的结算，做成可确认、可停止、可追溯的单步动作。' : '只把一次已经核对过的免费奖励领取，做成可确认、可停止、可追溯的单步动作。'}</p></div>
          </div>
          <span class="live-badge action-badge ${eng.ready && item?.available ? 'is-ready' : ''}">${icon(eng.ready && item?.available ? 'circleCheck' : 'alert', 15)}${eng.ready && item?.available ? `写入通道就绪 · ${defs.length} 项` : '受控通道未就绪'}</span>
        </div>
        <div class="action-boundary">
          <span class="action-boundary-icon">${icon('alert', 18)}</span>
          <div><strong>${wishPage ? '这里会真实提交一次上期许愿结算' : '这里会真实写入：一次确认，最多一次提交'}</strong><p>${wishPage ? '与“只读实查”不同，许愿上期结算会在原脚本核对通过后发送一次真实结算请求，不参与本期许愿或购买次数。每次只处理这一项；<b>不会自动重发、不会改成演练，也不会把结果未知说成成功</b>。' : '与“只读实查”不同，受控领奖会在核对通过后发送真实领奖请求。每次只处理一个固定动作；<b>不会自动重发、不会改成演练，也不会把结果未知说成成功</b>。'}</p></div>
        </div>
        <div class="action-layout">
          <section class="action-board">
            <div class="query-board-head"><div><span>受控动作</span><h3>${defs.length} 项单次写入</h3></div><small>${busyElsewhere ? `另一项任务或受控动作正在执行，暂不可${wishPage ? '提交结算' : '领奖'}` : activeHere ? `${wishPage ? '许愿上期结算处理中' : '受控领奖进行中'}，本次通道已锁定` : '固定动作与固定参数 · 不接受任意脚本'}</small></div>
            ${actionCard}
            <section class="action-journal">
              <div class="action-journal-head"><div><span>${icon('history', 15)}本机动作记录</span><h3>每次提交与核对都单独留痕</h3></div><b>最近 ${journal.length} 次</b></div>
              ${actionJournalHTML(journal, item)}
              <p class="action-journal-note">${icon('info', 13)}最多保留最近 50 次；清空运行日志或演练记录不会删除这里。刷新页面后未确认的结果仍会保留。</p>
            </section>
            <div class="query-board-foot">${icon('info', 14)}${wishPage ? '上期结算状态以游戏内许愿记录与服务端回包为准；工作台只展示原脚本允许确认的字段。' : '领取状态以游戏内记录和服务端回包为准；工作台只展示原脚本允许确认的字段。'}</div>
          </section>
          ${actionResultHTML(action, item)}
        </div>
      </div>`;
  }

  const radarFilter = { mode: 'all', query: '' };
  function filterActivities() {
    const board = document.querySelector('.release-activity-board');
    if (!board || !board.querySelector('#radarQuery')) return;
    const needle = radarFilter.query.trim().toLowerCase();
    let count = 0;
    for (const row of board.querySelectorAll('.release-activity')) {
      const match = radarFilter.mode === 'all' || (radarFilter.mode === 'today'
        ? row.classList.contains('open') : !!row.querySelector('.release-capability.linked'));
      row.hidden = !match || !row.querySelector('.release-activity-copy').textContent.toLowerCase().includes(needle);
      if (!row.hidden) row.querySelector('.release-activity-index').textContent = String(++count).padStart(2, '0');
    }
    for (const btn of board.querySelectorAll('[data-radar]')) {
      btn.setAttribute('aria-pressed', String(btn.dataset.radar === radarFilter.mode));
    }
    board.querySelector('[data-radar-total]').textContent = count + ' 项';
    board.querySelector('[data-radar-empty]').hidden = count !== 0;
  }
  document.addEventListener('input', e => {
    if (e.target.id !== 'radarQuery') return;
    radarFilter.query = e.target.value;
    filterActivities();
  });
  document.addEventListener('click', e => {
    const button = e.target.closest('[data-radar], [data-radar-reset]');
    if (!button) return;
    radarFilter.mode = button.dataset.radar || 'all';
    if (!button.dataset.radar) {
      radarFilter.query = '';
      $('#radarQuery').value = '';
      $('#radarQuery').focus();
    }
    filterActivities();
  });

  function renderReleasePage() {
    const release = ui.boot?.game_release || {};
    const monitor = release.monitor || {};
    const current = monitor.current || null;
    const local = release.local_config || {};
    const radar = release.radar || {};
    const rows = Array.isArray(monitor.releases) ? monitor.releases : [];
    const activities = Array.isArray(radar.activities) ? radar.activities : [];
    const lastSync = release.last_config_sync || null;
    const releaseInfo = current?.release || current || {};
    const version = releaseInfo.release_version || releaseInfo.official_version || '';
    const gamedataLabel = releaseInfo.version_literal || (releaseInfo.gamedata_version ? `v ${releaseInfo.gamedata_version}` : '');
    const busy = ui.busy;
    const firstSeen = current?.first_seen || releaseInfo.first_seen || rows[0]?.first_seen || rows[0]?.release?.first_seen || '';
    const lastSeen = current?.last_seen || releaseInfo.last_seen || rows[0]?.last_seen || rows[0]?.release?.last_seen || '';
    const radarError = radar.error || '';
    const monitorError = monitor.last_error || '';
    const configIssue = local.issue || '';
    const ledger = release.activity_ledger || {};
    const ledgerCurrent = ledger.current || null;
    const ledgerRowsData = Array.isArray(ledger.history) ? ledger.history : [];
    const ledgerError = ledger.error || '';
    const coverageErrors = Array.isArray(radar.coverage_errors) ? radar.coverage_errors : [];
    const statusLabel = status => status === 'open' ? '今日开放' : status === 'upcoming' ? '即将开始' : status === 'weekday_closed' ? '今日不是开放日' : '等待核对';
    const capabilityHTML = row => {
      const cap = row.capability || {};
      if (cap.state === 'linked' && Array.isArray(cap.task_labels) && cap.task_labels.length) {
        return `<div class="release-capability linked" title="${esc(cap.note || '')}"><span class="release-capability-mark">${icon('circleCheck', 12)}${esc(cap.badge || '可执行')}</span>${cap.task_labels.map(label => `<strong>${esc(label)}</strong>`).join('')}</div>`;
      }
      const badge = cap.badge || (cap.state === 'unknown' ? '任务关联待核对' : '未接入自动执行');
      const sub = cap.state === 'unknown' ? '本次未能核对官方关联' : (cap.category === 'benefit' ? '不自动领取/付费' : cap.category === 'overview' ? '无独立入口' : '仅展示官方窗口');
      return `<div class="release-capability ${cap.state === 'unknown' ? 'unknown' : 'unreviewed'}" title="${esc(cap.note || '')}"><span class="release-capability-mark">${icon(cap.state === 'unknown' ? 'alert' : 'info', 12)}${esc(badge)}</span><small>${esc(sub)}</small></div>`;
    };
    const activityRows = activities.map((row, index) => `
      <article class="release-activity ${esc(row.status)}">
        <span class="release-activity-index">${String(index + 1).padStart(2, '0')}</span>
        <div class="release-activity-copy"><h4>${esc(row.name)}</h4><small>活动编号 ${esc(row.id)}</small>${capabilityHTML(row)}</div>
        <div class="release-activity-time"><span>${icon('calendar', 14)}${esc(fmtDate(row.start))}</span><i>至</i><span>${esc(fmtDate(row.end))}</span></div>
        <em class="release-activity-state ${esc(row.status)}">${icon(row.status === 'open' ? 'circleCheck' : 'clock', 13)}${statusLabel(row.status)}</em>
      </article>`).join('');
    const historyRows = rows.map((row, index) => {
      const item = row.release || row || {};
      return `
        <article class="release-history-row ${index === 0 ? 'is-current' : ''}">
          <div class="release-history-version"><span>${item.release_version || item.official_version ? 'v' + esc(item.release_version || item.official_version) : '未知'}</span><small>${index === 0 ? '最近发现' : '历史版本'}</small></div>
          <div class="release-history-copy"><strong>${esc(item.swf_file || '')}${item.gamedata_version ? ` · 内嵌 GameData v${esc(item.gamedata_version)}` : ''}</strong><small title="${esc(item.swf_sha256 || '')}">SHA-256 ${esc(String(item.swf_sha256 || '').slice(0, 16))}… · ${esc(Number(item.swf_bytes || 0).toLocaleString())} 字节</small></div>
          <div class="release-history-time"><span>首次 ${esc(fmtDate(row.first_seen))}</span><small>最近 ${esc(fmtDate(row.last_seen))}</small></div>
        </article>`;
    }).join('');
    const ledgerStateLabel = ledger.status === 'changed' ? '发现配置变更' : ledger.status === 'baseline' ? '已建立初始档案' : ledger.status === 'same' ? '当前配置与档案一致' : ledger.status === 'unavailable' ? '本次未能观察' : '等待首次观察';
    const ledgerHistoryRows = ledgerRowsData.map(row => {
      const change = row.change || {};
      const counts = change.counts || {};
      const isCurrent = !!ledgerCurrent && row.fingerprint === ledgerCurrent.fingerprint;
      let headline = '首次建档', detail = `收录 ${Number(row.total_limited || 0)} 条限时记录（含已结束）`;
      if (change.kind === 'changed') {
        headline = isCurrent ? '本次发现变更' : '配置发生变更';
        detail = `新增 ${Number(counts.added || 0)} 项 · 移除 ${Number(counts.removed || 0)} 项 · 调整 ${Number(counts.changed || 0)} 项`;
        const names = [
          ...(Array.isArray(change.added) ? change.added.map(item => `＋ ${item.name}`) : []),
          ...(Array.isArray(change.removed) ? change.removed.map(item => `－ ${item.name}`) : []),
          ...(Array.isArray(change.changed) ? change.changed.map(item => `≈ ${item.name}`) : []),
        ];
        if (names.length) detail += ` · ${names.slice(0, 4).join(' / ')}`;
      }
      return `
        <article class="release-ledger-row ${isCurrent ? 'is-current' : ''}">
          <div class="release-ledger-row-head"><strong>${esc(row.version || '未知配置')}</strong><span>${isCurrent ? '当前观察' : '历史快照'}</span></div>
          <p><b>${esc(headline)}</b>${esc(detail)}</p>
          <small>${esc(fmtDate(row.recorded_at))} · 内容指纹 ${esc(String(row.fingerprint || '').slice(0, 12))}…</small>
        </article>`;
    }).join('');
    const ledgerCounts = ledgerCurrent?.status_counts || {};
    return `
      <div class="page release-page">
        <div class="page-head">
          <div class="page-heading with-icon">
            <span class="page-icon tone-blue">${icon('calendar', 24)}</span>
            <div><div class="page-eyebrow">官方公开信息 · 自动跟踪版本</div><h2>版本与限时活动</h2><p>游戏版本与本机活动配置分别核对。</p></div>
          </div>
          <span class="live-badge ${current ? 'is-ready' : ''}">${icon(current ? 'circleCheck' : 'clock', 15)}${current ? `已发现官方 v${esc(version)}` : '等待首次官方核对'}</span>
        </div>
        <section class="release-hero">
          <div class="release-hero-main">
            <div class="release-kicker"><i></i> 官方游戏发布号</div>
            <div class="release-version-line"><strong>${version ? 'v' + esc(version) : '待核对'}</strong>${releaseInfo.swf_file ? `<span title="版本化游戏文件">${esc(releaseInfo.swf_file)}</span>` : ''}</div>
            <p>${monitorError ? '本次核对失败，请参考上次记录。' : !current ? '核对官方版本无需登录游戏。' : monitor.last_result === 'changed' ? '发现新版，请核对本机活动配置。' : monitor.last_result === 'baseline' ? '首次记录游戏版本。' : '与上次记录一致。'}</p>
            <div class="release-chip-row">${current ? `<span>${icon('book', 14)}内嵌 GameData ${esc(gamedataLabel || '未知')}</span><span>${icon('clock', 14)}首次发现 ${esc(fmtDate(firstSeen))}</span><span>${icon('history', 14)}最近确认 ${esc(fmtDate(lastSeen))}</span>` : `<span>${icon('shield', 14)}仅请求官方公开资源</span>`}</div>
          </div>
          <div class="release-hero-actions">
            <button type="button" class="btn btn-primary release-refresh-btn" data-action="release-refresh" ${busy ? 'disabled' : ''}>${icon('rotate', 17)}${busy ? '正在核对…' : '立即核对官方版本'}</button>
            <small>${icon('shield', 13)}不登录、不读取账号，不发送游戏操作</small>
          </div>
        </section>
        ${monitorError ? `<div class="release-error">${icon('alert', 17)}<div><strong>本次核对未完成</strong><span>${esc(monitorError)}${current ? ' 下方保留上次成功取得的版本。' : ''}</span></div></div>` : ''}
        <div class="release-stats">
          <div class="release-stat"><span class="tone-blue">${icon('gamepad', 19)}</span><small>官方游戏发布号</small><strong>${current ? 'v' + esc(version) : '待核对'}</strong><em>${current ? `按发布文件名 · 内嵌标识另列` : '尚无成功记录'}</em></div>
          <div class="release-stat"><span class="tone-mint">${icon('book', 19)}</span><small>官方配置表</small><strong>${local.ready ? esc(local.version || '已就绪') : '待更新'}</strong><em>${local.ready ? `${esc(local.tables || 0)} 张表 · 日期雷达来源` : '尚未取得完整配置'}</em></div>
          <div class="release-stat"><span class="tone-violet">${icon('sparkles', 19)}</span><small>今日开放</small><strong>${radarError ? '待核对' : `${Number(radar.open_count || 0)} 项`}</strong><em>${radarError ? '配置暂不可读' : `即将开始 ${Number(radar.upcoming_count || 0)} 项 · 档案 ${Number(ledger.stored || 0)} 份`}</em></div>
          <div class="release-stat"><span class="tone-amber">${icon('history', 19)}</span><small>已发现版本记录</small><strong>${rows.length} 个</strong><em>${monitor.last_success_at ? '最近成功 ' + esc(fmtDate(monitor.last_success_at)) : '等待首次核对'}</em></div>
        </div>
        <div class="release-layout">
          <section class="release-card release-activity-board">
            <div class="release-card-head"><div><span class="release-step">01</span><div><h3>限时活动雷达</h3><p>${radar.version ? `当前读取 ${esc(radar.version)} · 观察时间 ${esc(fmtDate(radar.observed_at))}` : '等待本机官方配置'}</p></div></div><span class="release-count-pill">${icon('calendar', 14)}${radarError ? '配置未就绪' : `正在开放 ${Number(radar.open_count || 0)} 项`}</span></div>
            <div class="release-note">${icon('info', 15)}<span>按本机配置显示开放时间，不代表当前角色可参与或领奖。已关联仅指有对应任务，不会自动执行。</span></div>
            ${coverageErrors.length ? `<div class="release-coverage-warning">有 ${coverageErrors.length} 项任务关联待核对。</div>` : ''}
            ${!radarError && activities.length ? `<div class="radar-tools">
              <div role="group" aria-label="活动筛选"><button type="button" data-radar="all">全部</button><button type="button" data-radar="today">今日开放</button><button type="button" data-radar="linked">已关联</button></div>
              <input id="radarQuery" type="search" value="${esc(radarFilter.query)}" aria-label="搜索活动名称、编号或任务" placeholder="活动名、编号或任务">
              <span data-radar-total aria-live="polite"></span></div>
              <div data-radar-empty hidden>没有匹配的活动。<button type="button" data-radar-reset>清除筛选</button></div>` : ''}
            ${radarError ? `<div class="release-empty">${icon('alert', 28)}<strong>暂时无法生成活动雷达</strong><p>${esc(radarError)}</p></div>` : activities.length ? `<div class="release-activity-list">${activityRows}</div>` : `<div class="release-empty">${icon('calendar', 28)}<strong>当前配置日期窗口内没有限时活动</strong><p>官方配置更新后，这里会按新的活动起止时间重新计算。</p></div>`}
            <div class="release-card-foot">${icon('clock', 14)}日期按北京时间显示；“已接入真实任务”只表示存在可配置的受控入口，不等于本次活动全部玩法已完成或账号当前可参与。</div>
          </section>
          <aside class="release-side">
            <section class="release-card release-config-card">
              <div class="release-card-head"><div><span class="release-step">02</span><div><h3>官方配置同步</h3><p>版本活动依赖最新公开数据表</p></div></div></div>
              <div class="release-config-body">
                <div class="release-config-status"><span class="tone-${local.ready ? 'mint' : 'amber'}">${icon(local.ready ? 'circleCheck' : 'download', 20)}</span><div><strong>${local.ready ? '本机官方配置可用' : '本机官方配置待补齐'}</strong><small>${esc(local.version || '尚未发现完整配置目录')}${local.date ? ' · ' + esc(local.date) : ''}</small></div></div>
                ${configIssue ? `<div class="release-config-issue">${esc(configIssue)}</div>` : ''}
                <button type="button" class="btn btn-secondary release-sync-btn" data-action="release-sync-config" ${busy ? 'disabled' : ''}>${icon('download', 16)}${busy ? '正在处理…' : '检查并更新官方配置'}</button>
                ${lastSync ? `<div class="release-sync-result ${lastSync.ok ? 'ok' : 'warn'}">${icon(lastSync.ok ? 'info' : 'alert', 15)}<span>${esc(lastSync.ok ? (lastSync.updated ? `已取得新配置 ${lastSync.version || ''}` : (lastSync.paused_until ? `官方源暂不可用，已暂停到 ${fmtDate(lastSync.paused_until)}` : `配置已是最新 ${lastSync.version || ''}`)) : (lastSync.issue || '本次配置更新未完成'))}</span></div>` : ''}
                <p>只下载公开活动、商城、道具等配置表到本机，不更新或上传账号存档。</p>
              </div>
            </section>
            <section class="release-card release-history-card">
              <div class="release-card-head"><div><span class="release-step">03</span><div><h3>版本变更记录</h3><p>记录官方发布号；内嵌 GameData 常量仅辅助标识</p></div></div><span class="release-count-pill">${rows.length} 条</span></div>
              <div class="release-history-list">${historyRows || `<div class="release-empty small">${icon('history', 28)}<strong>尚无官方版本记录</strong><p>首次核对成功后，会记录版本、文件和发现时间。</p></div>`}</div>
              <div class="release-card-foot">${icon('shield', 14)}按官方版本化文件的 SHA-256 与发布号判断变化；游戏发布号与内嵌开发常量分栏核对。</div>
            </section>
            <section class="release-card release-ledger-card">
              <div class="release-card-head"><div><span class="release-step">04</span><div><h3>活动配置版本档案</h3><p>按官方内容指纹留存，同内容不重复写档</p></div></div><span class="release-count-pill">${icon('layers', 14)}已存 ${Number(ledger.stored || 0)} 份</span></div>
              <div class="release-ledger-body">
                ${ledgerError ? `<div class="release-config-issue">${esc(ledgerError)}</div>` : ''}
                ${ledgerCurrent ? `<div class="release-ledger-current ${esc(ledger.status || '')}"><div><small>${ledger.status === 'unavailable' ? '上次确认的配置档案' : '当前观察的配置档案'}</small><strong>${esc(ledgerCurrent.version || '')}</strong><span>首次记录 ${esc(fmtDate(ledgerCurrent.recorded_at))}</span></div><em>${esc(ledgerStateLabel)}</em></div>
                <div class="release-ledger-counts"><span>建档时开放 <b>${Number(ledgerCounts.open || 0)}</b></span><span>即将开始 <b>${Number(ledgerCounts.upcoming || 0)}</b></span><span>非开放日 <b>${Number(ledgerCounts.weekday_closed || 0)}</b></span><span>已结束 <b>${Number(ledgerCounts.expired || 0)}</b></span><small>共 ${Number(ledgerCurrent.total_limited || 0)} 条官方限时记录（含历史行）</small></div>` : `<div class="release-empty small">${icon('layers', 28)}<strong>尚未生成活动配置档案</strong><p>取得完整官方活动表后，会自动留下首份快照。</p></div>`}
                <div class="release-ledger-list">${ledgerHistoryRows}</div>
                <p class="release-ledger-note">${icon('shield', 14)}<span>${esc(ledger.notice || '仅记录官方配置观察，不代表账号资格或到账。')} 最近保留 ${Number(ledger.limit || 12)} 份不同快照；新增、移除、改名、改期或开放星期变化会记入新快照。</span></p>
              </div>
            </section>
          </aside>
        </div>
      </div>`;
  }

  async function refreshGameRelease(action) {
    if (ui.busy) return;
    ui.busy = true;
    const button = document.querySelector(`[data-action="${action}"]`);
    let old = '';
    if (button) { old = button.innerHTML; button.disabled = true; button.textContent = action === 'release-refresh' ? '正在核对官方版本…' : '正在同步官方配置…'; }
    try {
      const data = await api(action === 'release-refresh' ? '/api/game-release/refresh' : '/api/game-release/sync-config', { method: 'POST', body: {} });
      acceptBoot(data);
      const monitor = data.game_release?.monitor || {};
      if (action === 'release-refresh') {
        const observed = monitor.current?.release || monitor.current || {};
        if (monitor.last_error) showToast(monitor.last_error, 'error');
        else showToast(monitor.last_result === 'changed' ? `发现新官方版本 v${observed.release_version || observed.official_version || ''}，已写入变更记录。` : `官方游戏发布号已确认为 v${observed.release_version || observed.official_version || ''}。`, 'success');
      } else {
        const result = data.game_release?.last_config_sync || {};
        showToast(result.ok ? (result.updated ? '已取得新的官方配置表。' : result.paused_until ? '官方配置源暂时不可用，已保留现有配置并进入暂停。' : '本机官方配置已是最新。') : (result.issue || '官方配置更新未完成。'), result.ok ? 'success' : 'error');
      }
    } catch (error) { handleError(error); }
    finally {
      ui.busy = false;
      if (button && button.isConnected) { button.disabled = false; button.innerHTML = old; }
      else if (ui.view.kind === 'tool' && ui.view.id === 'release') renderAll();
    }
  }

  function renderMain() {
    const { kind, id } = ui.view;
    if (realProduct()) {
      // Old bookmarks/history must not reopen the retired rehearsal actions or
      // option-only drafts.  The single read-only data page and real task
      // groups remain addressable.
      const validTask = kind === 'task' && ui.groupMap.has(id);
      const valid = validTask || kind === 'history' || (kind === 'tool' && (['inspect', 'farm', 'release', 'clear', 'boat', 'manhuang-team'].includes(id) && (id !== 'manhuang-team' || showTeamTool()) || (id === 'halo' && ui.taskMap.has('RUN_HALO_SOLO'))));
      if (!valid) {
        ui.view = { kind: 'today', id: 'today' };
        if (location.hash !== '#today') history.replaceState(null, '', '#today');
      }
    }
    const current = ui.view;
    const viewKind = current.kind;
    const viewId = current.id;
    let html;
    if (viewKind === 'task') {
      const group = ui.groupMap.get(viewId);
      html = group ? renderTaskPage(group) : renderToday();
    } else if (viewKind === 'history') html = renderHistory();
    else if (viewKind === 'action') html = renderActionPage();
    else if (viewKind === 'tool') {
      if (viewId === 'inspect') html = renderInspectPage();
      else if (viewId === 'boat') html = renderBoatPage();
      else if (viewId === 'farm') html = renderFarmPage();
      else if (viewId === 'manhuang-team') html = renderManhuangTeamPage();
      else if (viewId === 'release') html = renderReleasePage();
      else if (viewId === 'clear') html = renderClearPage();
      else if (viewId === 'halo') html = renderHaloPage();
      else {
      const tool = TOOLS_BY_ID[viewId];
      html = tool ? renderToolPage(tool) : renderToday();
      }
    } else html = renderToday();
    $('#main').innerHTML = html;
    if (document.querySelector('#radarQuery')) filterActivities();
    const logBody = $('#logBody');
    if (logBody) logBody.scrollTop = logBody.scrollHeight;
  }

  // ───────────────────────────── Log dock ─────────────────────────────
  function renderLogDock() {
    const { logs, active_run: run } = ui.boot;
    const last = logs[logs.length - 1];
    const latest = last ? last.message : '暂无记录';
    const status = runStatus();
    const rows = logs.map(entry => `<div class="log-line ${esc(entry.level)}"><time>${fmtDate(entry.ts, false)}</time><span class="log-dot"></span><span>${esc(entry.message)}</span></div>`).join('');
    $('#logDock').className = 'log-dock ' + (ui.logsOpen ? 'is-open' : '');
    $('#logDock').innerHTML = `
      <div class="log-head">
        <button type="button" class="log-toggle" data-action="log-toggle" aria-expanded="${ui.logsOpen ? 'true' : 'false'}">
          <span class="log-icon">${icon('terminal', 19)}</span>
          <span class="log-title">运行日志</span><span class="log-sep">|</span>
          <span class="log-latest">${esc(latest)}</span>
        </button>
        <div class="log-tools">
          ${run ? `<span class="log-live ${activeReal() ? 'real' : ''}">${icon('bolt', 13)}${activeReal() ? '真实执行中' : '演练中'}</span>` : farmRunning() ? `<span class="log-live real">${icon('map', 13)}真实刷图中</span>` : actionRunning() ? `<span class="log-live action">${icon('gift', 13)}受控领奖中</span>` : ''}
          <span class="log-count">本机 ${logs.length} 条</span>
          <button type="button" class="log-tool-btn" data-action="export-log" ${logs.length ? '' : 'disabled'}>导出</button>
          <button type="button" class="log-tool-btn danger" data-action="clear-log" ${logs.length && !run && !actionRunning() ? '' : 'disabled'}>清空</button>
          <button type="button" class="log-chevron" data-action="log-toggle" aria-label="${ui.logsOpen ? '收起运行日志' : '展开运行日志'}" aria-expanded="${ui.logsOpen ? 'true' : 'false'}">${ui.logsOpen ? '收起' : '展开'} ${icon(ui.logsOpen ? 'chevronUp' : 'chevronDown', 15)}</button>
        </div>
      </div>
      <div class="log-body" id="logBody" ${ui.logsOpen ? '' : 'hidden'}>${rows || '<div class="log-empty">暂无运行日志。开始演练、真实执行或受控领奖后，每个步骤与结果都会记录在这里。</div>'}</div>`;
    const body = $('#logBody');
    if (body) body.scrollTop = body.scrollHeight;
  }

  // ───────────────────────────── Drawer: task options / settings ─────────────────────────────
  function closeOverlays() {
    ui.drawer = null;
    ui.modal = null;
    const drawer = $('#drawer'), ds = $('#drawerScrim'), modal = $('#modal'), ms = $('#modalScrim');
    if (drawer) drawer.hidden = true;
    if (ds) ds.hidden = true;
    if (modal) modal.hidden = true;
    if (ms) ms.hidden = true;
  }
  function openOptions(key) {
    const task = ui.taskMap.get(key);
    if (!task?.options?.length) return;
    if (isRunning() || actionRunning()) { showToast(isRunning() ? '任务执行中，暂时不能修改任务策略。' : '受控领奖处理中，暂时不能修改任务策略。', 'error'); return; }
    const draft = { ...defaultOptions(task), ...(ui.boot.task_options[key] || {}) };
    ui.drawer = { type: 'options', taskKey: key, draft, activeSection: null };
    renderDrawer();
  }
  function openSettings() {
    if (isRunning() || actionRunning()) { showToast(isRunning() ? '任务执行中，暂时不能修改执行设置。' : '受控领奖处理中，暂时不能修改执行设置。', 'error'); return; }
    ui.drawer = { type: 'settings', draftPace: ui.boot.settings.pace, draftMode: currentMode() };
    renderDrawer();
  }
  function optionMeta(task) {
    if(realProduct() && task.key==='RUN_TIME_ENERGY')
      return {intro:'兑换请在时光之舟单独核对。',sections:[{id:'strategy',label:'免费寻回',keys:['action']}]};
    return OPTION_UI[task.key] || {
      intro: '调整这一项的执行偏好，保存后会写入右侧执行清单和运行日志。',
      sections: [
        ...(task.options || []).map(opt => ({ id: 'opt-' + opt.key, label: opt.label, icon: 'sliders', keys: [opt.key] })),
        { id: 'rules', label: '固定规则', icon: 'book', kind: 'rules' },
      ],
    };
  }
  function optionSections(task, draft) {
    if (task.key==='RUN_ELITE_FREE') {
      const sections=optionMeta(task).sections;
      const keys=eliteListMode(draft)?['mode','custom','rules']:['mode','stage','times','custom','rules'];
      return keys.filter(k=>k!=='custom'||draft.mode==='sweep').map(k=>sections.find(o=>o.id===k));
    }
    const visible = new Set(visibleOptions(task, draft).map(o => o.key));
    return optionMeta(task).sections.filter(section => section.kind === 'rules' || section.keys.some(k => visible.has(k)));
  }
  function controlHTML(task, opt, draft) {
    const value = draft[opt.key];
    if(realProduct() && task.key==='RUN_TIME_ENERGY') {
      if(opt.key!=='action') return '';
      return '<div class="control-card"><strong>免费寻回时光能量</strong><p class="control-help">不双倍，不买次数。兑换请在「时光之舟」单独核对。</p>' +
        (draft.action==='exchange'?'<button class="btn btn-secondary" data-ep-gift>改为免费寻回</button>':'')+'</div>';
    }
    if (realProduct() && task.key === 'RUN_FOREST' && !forestIssue(task, draft)) {
      const fixed = { sweep_use_all: '挑战与扫荡每日共享最多 4 次；能量不足 10 点时停止扫荡，不购买。不能指定只扫一次。', manual_limit: '手打上限固定为 4 次，实际受剩余次数限制。指定关卡战力不足时不自动降关。' }[opt.key];
      if (fixed) return '<div class="control-card"><strong>当前限制</strong><p class="control-help">' + fixed + '</p></div>';
    }
    const accept = task.key === 'RUN_ACCEPT_DAILY_TASKS';
    const help = !accept && opt.help && /消耗|点券|元宝|扣除|付费|购买|不可逆/.test(opt.help) && !(task.key==='RUN_ELITE_FREE' && opt.key==='mode') ? `<p class="control-help">${esc(opt.help)}</p>` : '';
    if (opt.type === 'toggle') {
      return `<div class="control-card toggle-card"><div class="toggle-copy"><strong>${esc(opt.label)}</strong>${help}</div><button type="button" class="switch ${value ? 'is-on' : ''}" role="switch" aria-checked="${value ? 'true' : 'false'}" data-action="option-toggle" data-opt="${opt.key}" aria-label="${esc(opt.label)}"><span></span></button></div>`;
    }
    if (opt.type === 'number') {
      const unit = opt.unit || '次';
      return `<div class="control-card"><div class="control-heading"><strong>${esc(opt.label)}</strong>${help}</div>
        <div class="number-row"><span class="range-hint">范围 ${opt.min}–${opt.max} ${esc(unit)}</span><div class="stepper"><button type="button" data-action="option-step" data-opt="${opt.key}" data-delta="-1" aria-label="减少${esc(opt.label)}" ${value <= opt.min ? 'disabled' : ''}>${icon('minus', 16)}</button><input type="number" inputmode="numeric" data-opt-number="${opt.key}" value="${esc(value)}" min="${opt.min}" max="${opt.max}" step="${opt.step || 1}" aria-label="${esc(opt.label)}"><span>${esc(unit)}</span><button type="button" data-action="option-step" data-opt="${opt.key}" data-delta="1" aria-label="增加${esc(opt.label)}" ${value >= opt.max ? 'disabled' : ''}>${icon('plus', 16)}</button></div></div></div>`;
    }
    if (opt.type === 'text') {
      return `<div class="control-card"><label class="control-heading" for="optText-${esc(opt.key)}"><strong>${esc(opt.label)}</strong>${help}</label>
        <textarea id="optText-${esc(opt.key)}" class="elite-sweep-text" data-opt-text="${esc(opt.key)}" rows="4" maxlength="${opt.max_length || 2000}" placeholder="${esc(opt.placeholder || '')}" spellcheck="false">${esc(value)}</textarea></div>`;
    }
    let choices = opt.choices || [];
    if (opt.type === 'multi') {
      const selected = new Set(Array.isArray(value) ? value.map(String) : []);
      return `<div class="control-card mini-list"><div class="control-heading">${accept?'':`<strong>${esc(opt.label)}</strong>`}${help}
        <div class="multi-choice-tools"><span>已选 <b>${selected.size}</b> 项</span><button type="button" class="btn btn-ghost btn-small" data-action="multi-all" data-opt="${esc(opt.key)}">全选</button><button type="button" class="btn btn-ghost btn-small" data-action="multi-none" data-opt="${esc(opt.key)}">清空</button></div></div>
        <div class="multi-choice-list" role="group" aria-label="${esc(opt.label)}">${choices.map(c => {
          const checked = selected.has(String(c.value));
          return `<label class="multi-choice-card ${checked ? 'is-checked' : ''}"><input type="checkbox" value="${esc(c.value)}" data-opt-multi="${esc(opt.key)}" ${checked ? 'checked' : ''}><span class="multi-check">${icon('check', 13)}</span><span class="choice-copy"><strong>${esc(c.label)}</strong>${!accept && c.description && /付费|消耗|扣除|点券|元宝|购买|不可逆/.test(c.description) ? `<span>${esc(c.description)}</span>` : ''}</span></label>`;
        }).join('')}</div></div>`;
    }

    if (task.key === 'RUN_MANHUANG' && opt.key === 'goal') {
      const q = ui.boot.query;
      const counts = q?.id === 'main_stage_status' && q.status === 'done' ? q.manhuang : null;
      choices = choices.map(c => {
        if (c.value === 'auto') return c;
        const n = counts?.[Number(c.value) - 1410101];
        const status = Number.isInteger(n) && n >= 0 ? (n === 0 ? '未通关' : '已通关 '+n+' 次') : '待核对';
        return {...c, label:c.label+' · '+status};
      });
    }
    if (accept) {
      choices = choices.map(c=>({...c,label:c.value==='all' ? (opt.key==='task'?'全部可接取':'剩余免费次数') : c.value==='custom'?'自选任务':c.label.replace(/^最多接取/,'')}));
    }
    if (choices.length > 5 || opt.type === 'select' || (opt.type === 'choice' && !task.paid && !choices.some(c=>/付费|消耗|扣除|点券|元宝|购买|不可逆/.test(c.description || '')))) {
      return `<div class="control-card simple-select"><label class="control-heading" for="optSelect-${esc(opt.key)}"><strong>${esc(accept ? (opt.key==='task'?'接取任务':'数量上限') : opt.label)}</strong>${help}</label>
        <div class="select-wrap"><select id="optSelect-${esc(opt.key)}" class="select-input" data-opt-select="${opt.key}">${choices.map(c => `<option value="${esc(c.value)}" ${String(value) === String(c.value) ? 'selected' : ''}>${esc(c.label)}</option>`).join('')}</select>${icon('chevronDown', 17)}</div></div>`;
    }
    return `<div class="control-card"><div class="control-heading"><strong>${esc(opt.label)}</strong>${help}</div>
      <div class="choice-list" role="radiogroup" aria-label="${esc(opt.label)}">${choices.map(c => {
        const checked = String(value) === String(c.value);
        return `<label class="choice-card ${checked ? 'is-checked' : ''}"><input type="radio" name="opt-${esc(opt.key)}" value="${esc(c.value)}" data-opt-radio="${opt.key}" ${checked ? 'checked' : ''}><span class="radio-dot"></span><span class="choice-copy"><span class="choice-title"><strong>${esc(c.label)}</strong>${c.badge ? `<em>${esc(c.badge)}</em>` : ''}</span>${!accept && c.description && /付费|消耗|扣除|点券|元宝|购买|不可逆/.test(c.description) ? `<span>${esc(c.description)}</span>` : ''}</span></label>`;
      }).join('')}</div></div>`;
  }
  function manhuangGuide(task, goal) {
    const q = ui.boot.query;
    const snap = q?.id === 'main_stage_status' && q.status === 'done' ? q : null;
    const left = snap?.mh_extra?.remain;
    const balance = Number.isInteger(left) && left >= 0 ? '剩余 '+left+' 次' : '待核对';
    let body = '<div class="control-heading"><strong>共享宝箱</strong><span>'+balance+'</span></div>';
    if (goal && goal !== 'auto') {
      const i = Number(goal)-1410101;
      const row = task.guide?.stages?.[goal];
      if (!row) return '<div class="control-card">'+body+'关卡配置待核对</div>';
      const current = snap?.manhuang?.[i];
      const prev = i === 0 ? snap?.mh_extra?.main48 : snap?.manhuang?.[i-1];
      const prefix = i === 0 ? '主线 48 · ' : '';
      const hint = current > 0 ? '已有通关记录' : prev === 0 ? '先通关 '+prefix+row.prev :
        prev > 0 ? '前置已通关 · '+row.prev : '前置待核对 · '+prefix+row.prev;
      body += '<p class="control-help">'+esc(hint)+'</p>'+
        '<details><summary>宝箱可能掉落 · '+row.materials.length+' 种</summary>'+
        '<p class="control-help">'+esc(row.materials.join('、'))+'</p></details>';
    }
    return '<div class="control-card" data-mh-guide>'+body+'</div>';
  }

  function renderOptionsDrawer(drawer) {
    const task = ui.taskMap.get(drawer.taskKey);
    const sections = optionSections(task, drawer.draft).filter(s => s && s.kind !== 'rules');
    if (!sections.some(s => s.id === drawer.activeSection)) drawer.activeSection = sections[0]?.id;
    const active = sections.find(s => s.id === drawer.activeSection) || sections[0];
    const visible = new Set(visibleOptions(task, drawer.draft).map(o => o.key));
    const compact = normalizeDraft(task, drawer.draft);
    const saved = normalizeDraft(task, ui.boot.task_options[task.key] || defaultOptions(task));
    const dirty = JSON.stringify(compact) !== JSON.stringify(saved);
    const issue = forestIssue(task, drawer.draft);
    const title = task.key==='RUN_ACCEPT_DAILY_TASKS'?'精英每日任务':task.label.split(' · ')[0];
    let panelHTML = '';
    if (task.key==='RUN_ELITE_FREE' && active?.id==='custom') {
      panelHTML=elitePicker(task,drawer.draft);
    } else {
      panelHTML = (active?.keys || []).filter(k => visible.has(k)).map(k => controlHTML(task, task.options.find(o => o.key === k), drawer.draft)).join('');
      if(task.key==='RUN_MANHUANG'){
        panelHTML += manhuangGuide(task,drawer.draft.goal);
        panelHTML+='<button type="button" class="next-section-link" data-action="query-open" data-query="main_stage_status" '+(dirty?'disabled':'')+'>'+(dirty?'保存后可查进度':'刷新蛮荒与主线进度 →')+'</button>';
      }
      if (task.key==='RUN_ELITE_FREE' && active.id==='mode') {
        panelHTML += '<button class="next-section-link" data-ep="choose">逐关挑选扫荡 · 10 点 / 次 →</button>';
      }
    }
    const tabs = sections.length < 2 ? '' : `<div class="section-tabs" role="tablist" aria-label="任务设置">${sections.map(s => `<button type="button" role="tab" aria-selected="${s.id===active.id}" class="section-tab ${s.id===active.id?'is-active':''}" data-action="drawer-section" data-section="${esc(s.id)}">${esc(s.label)}</button>`).join('')}</div>`;
    return `<header class="drawer-head">
      <div class="drawer-heading"><h2 id="drawerTitle">${esc(title)}</h2></div>
      <button type="button" class="drawer-close" data-action="close-drawer" aria-label="关闭">${icon('close',18)}</button>
      </header><div class="drawer-body" id="drawerBody">
      ${tabs}
      ${task.paid?'<p class="pick-warning">可能消耗点券</p>':''}
      <div class="option-panel">${panelHTML}</div>
      ${task.key==='RUN_ELITE_FREE' && drawer.draft.mode==='card' ? '' : scopeHint(task,drawer.draft)}
      ${task.key==='RUN_MANHUANG' && drawer.draft.goal && drawer.draft.goal!=='auto' ? '<p class="pick-warning">未通关会跳过，不会改选其他关卡。</p>':''}
      ${issue?`<div class="pick-warning" role="alert">${esc(issue)}</div>`:''}
      </div>
      <footer class="drawer-foot"><button type="button" class="link-btn" data-action="reset-options">恢复默认</button>
      <button type="button" class="btn btn-secondary" data-action="close-drawer">取消</button>
      <button type="button" class="btn btn-primary" data-action="save-options" ${issue||!dirty?'disabled':''}>保存</button></footer>`;
  }

  function renderSettingsDrawer(drawer) {
    const plan = ui.boot.plan.length;
    const product = realProduct();
    const accountState = ui.boot.accounts || { available: false, profiles: [], reason: '尚未读取本机账号。' };
    const real = drawer.draftMode === 'real';
    const eng = engineInfo();
    const account = eng.account?.label ? `本机账号 ${eng.account.label}` : '未检测到本机账号';
    const realNames = (eng.real_tasks || []).map(key => ui.taskMap.get(key)?.label || key);
    const exclusiveNotes = realExclusiveGroups().map(group => {
      const names = (group.keys || []).map(key => `「${ui.taskMap.get(key)?.label || key}」`).join('与');
      return `${names}不要同时选：${group.note || '两项内容重叠'}。`;
    });
    const envState = eng.ready
      ? `<div class="engine-state is-ready">${icon('circleCheck', 18)}<div><strong>${product ? '内置真实引擎已就绪' : '原版执行环境已就绪'}</strong><span>${esc(account)} · 已适配 ${eng.real_tasks?.length || 0} 项真实任务</span></div></div>`
      : `<div class="engine-state is-blocked">${icon('alert', 18)}<div><strong>${product ? '内置真实引擎尚未就绪' : '原版执行环境尚未就绪'}</strong><ul>${(eng.issues || ['执行环境未返回状态']).map(i => `<li>${esc(i)}</li>`).join('')}</ul></div></div>`;
    const productSection = `
      <div class="drawer-section-title"><span>01</span><div><h3>真实账号执行</h3><p>本产品只连接真实账号，不提供演练或虚构任务开关。</p></div></div>
      <div class="engine-card ${eng.ready ? 'is-ready' : 'is-blocked'}">${envState}<p class="engine-meta">只读检查本地账号、内置引擎与配置，不发送游戏请求。执行期间请勿同时操作同一账号。</p></div>`;
    const demoModeSection = `
      <div class="drawer-section-title"><span>01</span><div><h3>运行方式</h3><p>演练只写本机记录；真实执行会在工作台内处理游戏请求。</p></div></div>
      <div class="choice-list mode-list" role="radiogroup" aria-label="运行方式">
        <label class="choice-card ${!real ? 'is-checked' : ''}"><input type="radio" name="mode" value="demo" data-mode-radio ${!real ? 'checked' : ''}><span class="radio-dot"></span><span class="choice-copy"><span class="choice-title"><strong>本地演练</strong><em>默认</em></span><span>只核对任务顺序、策略摘要与日志；不登录游戏、不发送请求。</span></span></label>
        <label class="choice-card ${real ? 'is-checked' : ''}"><input type="radio" name="mode" value="real" data-mode-radio ${real ? 'checked' : ''}><span class="radio-dot"></span><span class="choice-copy"><span class="choice-title"><strong>真实执行</strong><em class="real-em">内置引擎</em></span><span>使用工作台的内置引擎登录账号并处理任务；仅放行已核对策略的免费项目。</span></span></label>
      </div>
      <div class="engine-card ${eng.ready ? 'is-ready' : 'is-blocked'}">${envState}<p class="engine-meta">只读检查本地账号与依赖，不发送游戏请求。真实执行期间请勿同时操作同一账号。</p></div>`;
    const modeSection = product ? productSection : demoModeSection;
    const realSection = `
      <div class="drawer-section-title"><span>02</span><div><h3>真实执行边界</h3><p>${product ? '内置真实引擎独立处理任务，懒月工作台负责选任务、保存策略与展示结果。' : '任务引擎负责实际执行，懒月工作台负责选任务、保存策略与展示结果。'}</p></div></div>
      <div class="rule-box real-rule"><div class="rule-title">${icon('shield', 16)}<strong>${eng.ready ? `已就绪 · ${realNames.length} 项免费任务` : '尚未就绪'} </strong></div><ul>
        <li>可真实执行（${realNames.length} 项）：${esc(realNames.join('、') || '执行环境尚未返回可用项目')}。</li>
        ${exclusiveNotes.length ? `<li>重叠项必须二选一：${esc(exclusiveNotes.join(' '))}</li>` : ''}
        <li>森林仅支持默认速通、手打上限 4 次，或只查看材料；其它参数会被明确拒绝，不会悄悄改写。</li>
        ${product ? '<li>任务库只列出已接入真实引擎的项目；尚未完成适配的原版功能不会伪装成可运行开关。</li>' : '<li>其它任务继续保留在任务库，但真实模式下会被拦截；需要体验时切回本地演练。</li>'}
        <li>不会静默启用点券消耗、付费竞技场或后台定时循环；真实运行保留原执行器的停止与安全中止机制。</li>
      </ul></div>`;
    const paceSection = `
      <div class="drawer-section-title"><span>${real ? '03' : '02'}</span><div><h3>演练节奏</h3><p>只影响本地演练时每个任务的停留时间。</p></div></div>
      <div class="choice-list pace-list" role="radiogroup" aria-label="演练节奏">${PACE_OPTIONS.map(p => `<label class="choice-card ${drawer.draftPace === p.value ? 'is-checked' : ''}"><input type="radio" name="pace" value="${p.value}" data-pace-radio ${drawer.draftPace === p.value ? 'checked' : ''}><span class="radio-dot"></span><span class="choice-copy"><span class="choice-title"><strong>${p.label}</strong><em>${p.seconds}</em></span><span>${p.description}</span></span></label>`).join('')}</div>`;
    const manageSection = `
      <div class="drawer-section-title"><span>${real ? '03' : '03'}</span><div><h3>计划管理</h3><p>当前已选 ${plan} / ${ui.boot.catalog.tasks.length} 项，可一键套用常用组合。</p></div></div>
      <div class="manage-list">
        ${product ? `<button type="button" class="manage-card account-manage" data-action="open-accounts"><span class="manage-icon blue">${icon('user', 18)}</span><span><strong>账号中心 · 读取与登录</strong><small>${accountState.available ? `已保存 ${accountState.profiles.length} 个账号 · 当前 ${esc(eng.account?.label || accountState.profiles.find(p => p.active)?.label || '未识别')}` : esc(accountState.reason || '尚未保存本机会话，可粘贴 Cookie 登录')}。切换本机会话，或校验并添加真实登录。</small></span>${icon('chevronRight', 16)}</button>` : ''}
        ${real && eng.ready ? `<button type="button" class="manage-card real-manage" data-action="preset" data-preset="realstarter"><span class="manage-icon mint">${icon('bolt', 18)}</span><span><strong>换用真实上手组合</strong><small>${eng.starter_plan.length} 项已适配的免费日常，不含其它任务</small></span>${icon('chevronRight', 16)}</button>` : ''}
        <button type="button" class="manage-card" data-action="preset" data-preset="default"><span class="manage-icon blue">${icon('sparkles', 18)}</span><span><strong>恢复推荐组合</strong><small>${ui.boot.catalog.default_plan.length} 项，覆盖福利、日常与副本</small></span>${icon('chevronRight', 16)}</button>
        <button type="button" class="manage-card" data-action="preset" data-preset="original"><span class="manage-icon mint">${icon('book', 18)}</span><span><strong>采用初始默认计划</strong><small>${ui.boot.catalog.original_default_plan.length} 项，与内置引擎初始开关一致</small></span>${icon('chevronRight', 16)}</button>
        <button type="button" class="manage-card" data-action="preset" data-preset="none"><span class="manage-icon amber">${icon('rotate', 18)}</span><span><strong>清空已选任务</strong><small>从空白清单重新开始挑任务</small></span>${icon('chevronRight', 16)}</button>
      </div>`;
    const body = `
      <header class="drawer-head">
        <span class="drawer-icon ${real ? 'is-real' : ''}">${icon(real ? 'bolt' : 'sliders', 21)}</span>
        <div class="drawer-heading"><h2 id="drawerTitle">执行设置</h2><p>${product ? '懒月工作台 · 独立真实引擎' : `工作台 · ${real ? '真实执行' : '本地演练'}`}</p></div>
        <button type="button" class="drawer-close" data-action="close-drawer" aria-label="关闭执行设置">${icon('close', 19)}</button>
      </header>
      <div class="drawer-body">
        <p class="drawer-intro">${product ? '选择常用任务并保存策略。开始真实执行前会再次核对账号、配置与冲突项。' : '先选这一轮是演练还是真实执行，再设置节奏与常用计划。不会改动任务的原版固定规则。'}</p>
        <div class="summary-banner ${real ? 'is-real' : ''}"><span>${product ? '真实引擎状态' : '即将保存的运行方式'}</span><strong>${product ? `${eng.ready ? '真实执行可用' : '环境未就绪'} · ${plan} 项已选` : real ? `真实执行 · ${eng.ready ? `${eng.real_tasks?.length || 0} 项可用` : '环境未就绪'}` : `本地演练 · ${esc(PACE_LABELS[drawer.draftPace] || drawer.draftPace)}`}</strong></div>
        ${modeSection}
        ${real ? realSection : (product ? '' : paceSection)}
        ${manageSection}
        ${real ? `<div class="rule-box info-rule settings-rule"><div class="rule-title">${icon('info', 16)}<strong>记录与恢复</strong></div><ul><li>日志、计划和策略保存在本机，最多保留最近 20 次执行记录。</li><li>执行结果由${product ? '内置真实引擎' : '任务引擎'}报告；被跳过或失败的任务会保留原因。</li>${product ? '<li>真实任务不可伪装为演练成功；未接入功能不显示为可运行开关。</li>' : '<li>切回本地演练不会删除任务配置或历史。</li>'}</ul></div>` : `<div class="rule-box info-rule settings-rule"><div class="rule-title">${icon('info', 16)}<strong>演练边界</strong></div><ul><li>“开始执行”只按顺序模拟任务状态，不登录游戏、不发送游戏请求。</li><li>日志、计划和每项策略保存在本机，最多保留最近 20 次记录。</li><li>需要处理真实任务时，可在上方切换为“真实执行”。</li></ul></div>`}
      </div>
      <footer class="drawer-foot"><button type="button" class="btn btn-secondary flex1" data-action="close-drawer">暂不保存</button><button type="button" class="btn btn-primary flex1" data-action="save-settings">${product ? '保存并应用' : real ? '保存并启用真实模式' : '保存设置'}</button></footer>`;
    return body;
  }
  function renderDrawer() {
    const drawerEl = $('#drawer'), scrim = $('#drawerScrim');
    if (!ui.drawer) { drawerEl.hidden = true; scrim.hidden = true; return; }
    const listTop = drawerEl.querySelector('.multi-choice-list')?.scrollTop || 0;
    const body = ui.drawer.type === 'options' ? renderOptionsDrawer(ui.drawer) : renderSettingsDrawer(ui.drawer);
    drawerEl.innerHTML = body;
    drawerEl.hidden = false;
    scrim.hidden = false;
    drawerEl.dataset.type = ui.drawer.type;
    const list = drawerEl.querySelector('.multi-choice-list');
    if (list) list.scrollTop = listTop;
  }

  // ───────────────────────────── Confirmation modal ─────────────────────────────
  function renderModal() {
    const modal = $('#modal'), scrim = $('#modalScrim');
    if (!ui.modal) { modal.hidden = true; scrim.hidden = true; modal.classList.remove('real-confirm', 'inspect-confirm', 'action-confirm', 'action-ack', 'farm-confirm', 'boat-confirm', 'boat-direct-confirm', 'market-confirm', 'clear-elite-confirm', 'inventory-confirm', 'manhuang-team-confirm'); return; }
    modal.classList.toggle('real-confirm', ui.modal.type === 'start-real');
    modal.classList.toggle('inspect-confirm', ui.modal.type === 'query-confirm');
    modal.classList.toggle('action-confirm', ui.modal.type === 'action-confirm');
    modal.classList.toggle('action-ack', ui.modal.type === 'action-ack');
    modal.classList.toggle('farm-confirm', ui.modal.type === 'farm-confirm');
    modal.classList.toggle('boat-confirm', ui.modal.type === 'boat-confirm');
    modal.classList.toggle('boat-direct-confirm', ui.modal.type === 'boat-direct-confirm');
    modal.classList.toggle('market-confirm', ui.modal.type === 'market-confirm');
    modal.classList.toggle('clear-elite-confirm', ui.modal.type === 'clear-elite-confirm');
    modal.classList.toggle('accounts-modal', ui.modal.type === 'accounts');
    modal.classList.toggle('inventory-confirm', ui.modal.type === 'inventory-use-confirm');
    modal.classList.toggle('manhuang-team-confirm', ui.modal.type === 'manhuang-team-confirm');
    if (ui.modal.type === 'manhuang-team-confirm') {
      const ex = ui.boot?.manhuang_team || {}, profiles = ex.profiles || [], stages = ex.stages || [];
      const unknown = ex.record?.status === 'unknown';
      const ids = Array.isArray(ui.modal.profiles) ? ui.modal.profiles : [];
      const known = new Map(profiles.map(p => [p.id, p]));
      const members = ids.map(id => known.get(id));
      const stage = stages.find(s => s.mid === ui.modal.mid);
      const valid = !!(ex.enabled && ex.runner_available && realProduct() && engineInfo().ready && !clearAnythingRunning() && !ui.busy
        && unknown === (ui.modal.ack === true) && stage && /^[1-5]$/.test(String(ui.modal.rounds))
        && ids.length >= 2 && ids.length <= 3 && new Set(ids).size === ids.length && members.every(Boolean));
      if (!valid) { closeModal(); return; }
      const rounds = Number(ui.modal.rounds), names = members.map(p => p.label || '已保存存档').join('、');
      modal.innerHTML = `<div class="modal-head action ${unknown ? 'is-unknown' : ''}"><span class="modal-icon ${unknown ? 'unknown' : 'action'}">${icon(unknown ? 'alert' : 'gamepad', 24)}</span><div><h2 id="modalTitle">${unknown ? '核对上次未知组队后，再确认一次' : '确认真实多人蛮荒组队与领奖'}</h2><p>下方只绑定本次选择的关卡、最多轮数和成员。再勾选并确认一次，才会启动独占隔离进程连接这些账号；不是试算或本地演练。</p></div></div>
        ${unknown ? `<div class="action-ack-warning"><strong>${icon('alert', 17)}上一次多人蛮荒记录：结果未知</strong><p>${esc(ex.record?.message || '上次可能已执行部分或全部轮次，但未取得可确认的完整结果。')}</p><p><b>请先分别到游戏核对每位成员的共享宝箱次数、背包与钱包。</b>即使核对后重新确认，上次也可能已经成功；本次只按新确认的计划再次真实提交，不能撤销上次或自动补发。</p></div>` : ''}
        <div class="confirm-box"><div class="confirm-caption"><span>本次真实多人计划 · 仅此一批</span><b>${esc(stage.name)} · 最多 ${esc(rounds)} 轮 · ${esc(members.length)} 人队伍</b></div>
          <div class="confirm-list"><div class="confirm-item"><span>01</span><div><strong>${esc(stage.name)}　${esc(stage.mid)}</strong><small>只执行所选官方多人关卡；不会自动换关。实际轮数取 ${esc(rounds)} 与所有成员当前共享剩余次数的最小值，不花点券或元宝购买次数。</small></div></div>
          <div class="confirm-item"><span>02</span><div><strong>${esc(names)}</strong><small>按所列顺序由第一位建房，其余成员依次加入同一房间。仅用所选已保存账号，不切换当前展示存档，不邀请其他玩家。</small></div></div></div></div>
        <div class="modal-note real-note">${icon('alert', 17)}<div><p><strong>这会真实建房、进入多人副本、造成各成员共享次数与背包材料变化，不能自动回滚。</strong></p><ul><li>提交前重新连接每位成员，核对全部账号的关卡通关记录、共享剩余次数、钱包与所需背包空格；任一不满足则整队不建房。</li><li>每轮共同进入同一战斗实例，并由每位成员分别领取自己的共享宝箱。不会只给队长领奖，也不会漏领其他成员。</li><li>逐成员回读：共享剩余次数恰减 1、实际入包等于本次奖励合计、点券与元宝不变，全部通过才计完成；奖励不合并、不出售、不自动使用。</li><li>只要开始建房，中途断线、回包异常或回读不符就停止并记为结果未知，不自动重发。请先到游戏分别核对，不要连续点击确认。</li></ul></div></div>
        <label class="action-ack-check boat-confirm-check"><input type="checkbox" id="manhuangTeamConfirmCheck" data-manhuang-team-check><span>${icon('check', 14)}</span><b>${unknown ? `我已分别核对上次未知结果，仍确认让 ${esc(names)} 再次真实组队「${esc(stage.name)}」，最多 ${esc(rounds)} 轮` : `我已核对成员、关卡与次数，确认让 ${esc(names)} 真实组队「${esc(stage.name)}」，最多 ${esc(rounds)} 轮并分别领奖`}</b></label>
        <div class="modal-actions"><button type="button" class="btn btn-secondary" data-action="close-modal">${unknown ? '先不重试' : '取消，不提交'}</button><button type="button" class="btn ${unknown ? 'btn-action-warn' : 'btn-action-danger'}" id="confirmManhuangTeamBtn" data-action="confirm-manhuang-team" disabled>${icon('gamepad', 17)}${unknown ? '核对后再次真实组队' : '确认并开始真实多人组队'}</button></div>`;
      modal.hidden = false; scrim.hidden = false; return;
    }
    if (ui.modal.type === 'inventory-use-confirm') {
      const ex = ui.boot?.inventory_execution || {}, preview = ex.preview || {}, q = ui.boot?.query;
      const valid = !!(ex.enabled && ex.runner_available && realProduct() && engineInfo().ready && preview.available
        && !clearAnythingRunning() && ui.modal.scope === preview.scope && ui.modal.fingerprint === preview.fingerprint
        && q?.id === 'time_crystal' && q?.status === 'done' && Number.isSafeInteger(preview.expected?.crystals_before) && preview.expected.crystals_before >= 1);
      if (!valid) { closeModal(); return; }
      const left = preview.expected.energy_before + 1, afterCrystal = preview.expected.crystals_before - 1;
      modal.innerHTML = `<div class="modal-head real"><span class="modal-icon real">${icon('clock', 24)}</span><div><h2 id="modalTitle">确认真实使用 1 个时光水晶</h2><p>只读取当前确认所绑定的一次材料使用，不保存批量计划，也不启动日常任务。</p></div></div>
        <div class="confirm-box"><div class="confirm-caption"><span>本次唯一动作</span><b>只使用 1 个 · 不自动追加 · 不重发</b></div>
          <div class="confirm-list"><div class="confirm-item"><span>01</span><div><strong>${esc(preview.label || '使用 1 个时光水晶')}</strong><small>持有数量 ${esc(preview.expected.crystals_before)} → ${esc(afterCrystal)} 个时光水晶；时光能量 ${esc(preview.expected.energy_before)} → 预计 ${esc(left)}。存档作用域 ${esc(preview.scope)} · 指纹 ${esc(String(preview.fingerprint).slice(0, 12))}…</small></div></div></div></div>
        <div class="modal-note real-note">${icon('alert', 17)}<div><p><strong>这次会真实扣除 1 个时光水晶并提交使用请求，不能自动回滚。</strong></p><ul><li>只允许使用已持有的 1 个时光水晶（ID 101027001，背包索引 0）；不购买、不兑换、不出售、不改用其他道具。</li><li>启动前会重新只读核对当前存档、水晶数量和时光能量。若与本次快照不同，会在提交前停止。</li><li>提交后回读水晶、能量、点券、元宝、灵力和速通能量；其他钱包有任何变化或未取得完整核验结果时不会报告完成。结果未知请先到游戏核对，不要连续重试。</li></ul></div></div>
        <label class="action-ack-check boat-confirm-check"><input type="checkbox" id="inventoryUseCheck" data-inventory-use-check><span>${icon('check', 14)}</span><b>我已核对：现在真实使用 1 个时光水晶，持有 ${esc(preview.expected.crystals_before)} → ${esc(afterCrystal)}，预计时光能量 ${esc(preview.expected.energy_before)} → ${esc(left)}。</b></label>
        <div class="modal-actions"><button type="button" class="btn btn-secondary" data-action="close-modal">取消，不使用</button><button type="button" class="btn btn-action-danger" id="confirmInventoryUseBtn" data-inventory-use-submit disabled>${icon('clock', 17)}确认使用 1 个</button></div>`;
      modal.hidden = false; scrim.hidden = false; return;
    }
    if (ui.modal.type === 'clear-elite-confirm') {
      const ex = ui.boot?.clear_execution || {};
      const blocker = clearAnythingRunning() || ui.busy;
      if (!realProduct() || !engineInfo().ready || !ex.available || !ex.fingerprint || !ex.scope
          || blocker || ex.fingerprint !== ui.modal.fingerprint || ex.scope !== ui.modal.scope) { closeModal(); return; }
      const opts = ex.options || {};
      const mode = opts.mode === 'sweep' ? 'sweep' : opts.mode === 'manual' ? 'manual' : 'card';

      const isList=eliteListMode(opts);
      const picked=isList ? eliteRows(ui.taskMap.get('RUN_ELITE_FREE'),opts) : null;
      if (picked?.issue) { closeModal(); showToast(picked.issue,'error');return; }
      const special = mode === 'sweep'
        ? `<li>耗能扫荡，每轮 10 点，不翻牌，不购买。${picked?'次数或预算不足时整单不启动。':'次数用尽会跳过，能量不足即停。'}</li>`
        : mode === 'manual' ? '<li>不领取场景掉落，不翻牌，不接取日常。</li>' : '<li>只翻首张免费牌，不使用点券或钥匙。</li>';
      const slot = displaySlot(Number(String(ex.scope).split(':').pop()));
      modal.innerHTML = `<div class="modal-head real"><span class="modal-icon real">${icon('crown',24)}</span><div><h2 id="modalTitle">确认精英通关</h2><p>${esc(engineInfo().account?.label||'当前账号')} · 存档 ${esc(slot)} · 只运行本轮</p></div></div>
        <div class="confirm-box"><strong>${esc(picked ? clientSummary(ui.taskMap.get('RUN_ELITE_FREE'),opts) : ex.summary)}</strong>
          ${picked?`<div class="ep-confirm">${esc(picked.line)}</div>`:''}</div>
        <div class="modal-note real-note">${icon('alert',17)}<div><ul>${special}<li>仅处理已通关关卡。结果不明即停，不重试。已产生的消耗不会退回。</li><li>运行期间请勿同时操作同一账号。</li></ul></div></div>
        <label class="market-ack clear-ack"><input type="checkbox" id="clearEliteCheck" data-clear-elite-check><span>我已核对方案和消耗，确认对当前角色执行。</span></label>
        <div class="modal-actions"><button type="button" class="btn btn-secondary" data-action="close-modal">取消</button><button type="button" class="btn btn-real" id="confirmClearEliteBtn" data-action="confirm-clear-elite" disabled>${icon('play', 17)}确认并开始真实精英通关</button></div>`;
      modal.hidden = false; scrim.hidden = false; return;
    }
    if (ui.modal.type === 'market-confirm') {
      const ex = ui.boot?.market_execution || {}, m = ui.boot?.query?.market;
      const action = ui.modal.action, shopId = ui.modal.shop_id;
      const target = marketTarget(m, action, shopId);
      const blocker = isRunning() || queryRunning() || actionRunning() || farmRunning() || boatRunning() || marketRunning() || inventoryRunning() || manhuangTeamRunning() || ui.busy;
      if (!m || !target || !ex.enabled || !ex.runner_available || !engineInfo().ready || !realProduct() || blocker) { closeModal(); return; }
      const ack = ui.modal.ack === true && ex.record?.status === 'unknown';
      if (ex.record?.status === 'unknown' && !ack) { closeModal(); return; }
      const buy = action === 'buy';
      if (buy && (m.spirit < target.price || m.spirit - target.price < 0)) { closeModal(); return; }
      if (!buy && !(m.free_known === true && m.free_remaining > 0)) { closeModal(); return; }
      const name = buy ? target.name : 'VIP 免费刷新一次';
      const title = ack ? '核对上次未知结果后确认本笔黑市操作' : buy ? '确认真实购买一件黑市商品' : '确认真实使用一次 VIP 免费刷新';
      const where = buy ? '灵魂余额、该商品本次已购标记、对应背包库存，以及点券和元宝余额' : '今日免费刷新的已用与剩余次数、商店列表，以及灵魂、点券和元宝余额';
      const mainRow = buy
        ? `<div class="confirm-item"><span>01</span><div><strong>${esc(target.name)} × ${esc(target.count)}</strong><small>商品 ${esc(target.id)} · 灵魂标价 ${esc(target.price)} 点 · 当前对应库存 ${esc(target.inventory)}（${esc(target.inventory_kind)}）</small></div></div>`
        : `<div class="confirm-item"><span>01</span><div><strong>使用 1 次 VIP 免费刷新</strong><small>读时今日已用 ${esc(m.free_used)} / ${esc(m.free_limit)}，可用 ${esc(m.free_remaining)} 次 · 不扣灵魂、点券或元宝</small></div></div>`;
      const totals = buy
        ? `<span><small>获得数量</small><b>× ${esc(target.count)}</b></span><span><small>灵魂标价</small><b>${esc(target.price)} 点</b></span><span><small>读时灵魂</small><b>${esc(m.spirit)} 点</b></span><span><small>核验后预计灵魂</small><b>${esc(m.spirit - target.price)} 点</b></span>`
        : `<span><small>今日已用</small><b>${esc(m.free_used)} / ${esc(m.free_limit)}</b></span><span><small>读时可用</small><b>${esc(m.free_remaining)} 次</b></span><span><small>本次消耗</small><b>免费额度 1 次</b></span><span><small>核验后预计剩余</small><b>${esc(m.free_remaining - 1)} 次</b></span>`;
      modal.innerHTML = `<div class="modal-head action ${ack ? 'is-unknown' : ''}"><span class="modal-icon ${ack ? 'unknown' : 'action'}">${icon(ack ? 'alert' : buy ? 'shield' : 'rotate', 24)}</span><div><h2 id="modalTitle">${esc(title)}</h2><p>下方只绑定本次只读行情里的一项操作。再勾选并确认一次，才会启动独占进程向当前账号提交唯一一笔真实请求；不是试算或本地演练。</p></div></div>
        ${ack ? `<div class="action-ack-warning"><strong>${icon('alert', 17)}上一次黑市记录：结果未知</strong><p>${esc(ex.record?.message || '上次可能已提交，但未取得可确认的回执。')}</p><p><b>请先到游戏核对。</b>在核对前不要继续。即使核对后重试，上一次也可能已经成功；本次只按新的只读快照提交一笔，不能把上次改成成功或自动撤销。</p></div>` : ''}
        <div class="boat-confirm-scope"><span>${icon('user', 15)}${esc(engineInfo().account?.label || '当前本机账号')}</span><code>存档作用域 ${esc(m.scope)} · 官方策略 ${esc(m.policy_id)} · 读时 ${esc(m.observed_at)}</code></div>
        <div class="confirm-box"><div class="confirm-caption"><span>本次真实提交 · 仅此一笔</span><b>${buy ? '购买 1 件 · 灵魂标价商品' : '免费刷新 1 次 · 不花货币'}</b></div><div class="confirm-list">${mainRow}</div></div>
        <div class="boat-confirm-totals">${totals}</div>
        <div class="modal-note real-note">${icon('alert', 17)}<div><p><strong>${buy ? '这会消耗灵魂并改变商品已购标记与背包库存' : '这会消耗 1 次免费刷新额度并改变黑市商品列表'}，不能自动回滚。</strong></p><ul><li>只提交这一笔。${buy ? '不会购买点券或折扣展示项，不会连续购买、消耗、出售或使用得到的物品。' : '不使用点券或元宝刷新，不保证出现稀有商品，也不保证任何收益。'}不执行日常任务、不自动重试或补发。</li><li>启动前由隔离工作进程重新读取当前存档核对该黑市策略、快照观察时间、钱包、商品库存或免费次数；任何不一致会拒绝提交，零写入。</li><li>唯一请求成功后须核对${buy ? '灵魂精确减少标价、对应库存精确增加标称数量、点券与元宝未变' : '今日已用与剩余次数精确变化、钱包未变'}，回读不一致也不会视为完成。</li><li>若已到达提交边界但回包、断线或回读异常，记录为“结果未知”，不会重发。请到游戏核对${esc(where)}，重新只读后再明确决定是否尝试。</li></ul></div></div>
        <label class="action-ack-check boat-confirm-check"><input type="checkbox" id="marketConfirmCheck" data-market-confirm-check><span>${icon('check', 14)}</span><b>${ack ? `我已先在游戏内核对上次未知结果，理解本笔可能再次真实消耗且不能撤销，并确认按新快照尝试：${buy ? `花费 ${esc(target.price)} 灵魂购买「${esc(name)}」` : '使用 1 次 VIP 免费刷新'}` : `我已核对商品、存档与次数，并确认真实提交本笔${buy ? `购买：花费 ${esc(target.price)} 灵魂，获得 ${esc(target.count)} 个「${esc(name)}」` : '免费刷新：消耗 1 次今日免费额度，不花灵魂、点券或元宝'}`}</b></label>
        <div class="modal-actions"><button type="button" class="btn btn-secondary" data-action="close-modal">${ack ? '先不重试' : '取消，不提交'}</button><button type="button" class="btn ${buy ? 'btn-action-danger' : 'btn-action-warn'}" id="confirmMarketBtn" data-action="confirm-market" disabled>${icon('shield', 17)}${ack ? '已核对，重新尝试一笔' : buy ? `确认花费 ${esc(target.price)} 灵魂购买 1 件` : '确认使用 1 次免费刷新'}</button></div>`;
      modal.hidden = false;
      scrim.hidden = false;
      return;
    }
    if (ui.modal.type === 'boat-direct-confirm') {
      const ex = ui.boot?.boat_execution || {}, boat = ui.boot?.query?.boat;
      const item = boat?.items?.[Number(ui.modal.index)];
      const cap = Number.isSafeInteger(item?.cap) ? item.cap : 0;
      if (!boat || !item || !(ex.enabled && ex.runner_available && realProduct() && engineInfo().ready && boat.scope) || boat.stale || cap <= 0 || item.cost > boat.energy || isRunning() || queryRunning() || actionRunning() || farmRunning() || boatRunning() || marketRunning() || inventoryRunning() || manhuangTeamRunning() || ui.busy) { closeModal(); return; }
      const ack = ui.modal.ack === true && ex.record?.status === 'unknown';
      const left = boat.energy - item.cost;
      modal.innerHTML = `<div class="modal-head action ${ack ? 'is-unknown' : ''}"><span class="modal-icon ${ack ? 'unknown' : 'action'}">${icon(ack ? 'alert' : 'sailboat', 24)}</span><div><h2 id="modalTitle">${ack ? '核对上次未知结果后，再兑换一次' : '确认兑换本次副本次数'}</h2><p>不用先保存预算或启动任务。这里直接核对这一项；勾选并确认后，才会向当前真实账号提交 1 次兑换。</p></div></div>
        ${ack ? `<div class="action-ack-warning"><strong>${icon('alert', 17)}上一次兑换记录仍为结果未知</strong><p>${esc(ex.record?.message || '上次可能已经提交，但未取得可确认的回执。')}</p><p><b>请先到游戏核对时光能量和该项目的今日、本周次数。</b> 如果上次已成功，本次再次确认会再消耗一次能量，不能自动撤销。</p></div>` : ''}
        <div class="boat-confirm-scope"><span>${icon('user', 15)}${esc(engineInfo().account?.label || '当前本机账号')}</span><code>存档作用域 ${esc(boat.scope)} · 实时快照 ${esc(String(boat.snapshot || '').slice(0, 12))}…</code></div>
        <div class="confirm-box"><div class="confirm-caption"><span>本次只兑这一项 · 直接补次数</span><b>${esc(item.name)} × 1 次</b></div>
          <div class="boat-direct-facts"><span><small>本次消耗</small><b>${item.cost} 能量</b></span><span><small>读时余额</small><b>${boat.energy} → ${left} 能量</b></span><span><small>本周已兑 / 上限</small><b>${item.week_used} / ${item.week_max}</b></span><span><small>现在最多可补</small><b>${cap} 次</b></span></div>
          <p class="boat-direct-basis">${icon('info', 15)}${esc(item.name)}单次消耗 ${item.cost} 点时光能量。当前最多可补 ${cap} 次，由今日已消耗、本周剩余兑换额度和能量余额共同限制。本次固定只兑 1 次；兑来的次数通常要先在游戏里用完，才能继续补。</p></div>
        <div class="modal-note real-note">${icon('alert', 17)}<div><p><strong>这次是真实游戏兑换，会扣除时光能量并改变该项目的可兑次数，不能自动回滚。</strong></p><ul><li>只提交「${esc(item.name)}」1 次兑换；不买能量、不花点券或元宝、不双倍寻回、不领取其他奖励，也不启动日常任务或保存的执行计划。</li><li>执行器会重新登录并核对当前存档；若项目已有购买未打、今日已用不足、周额度变化、余额不足或存档切换，会在提交前拒绝。</li><li>提交后以回读的时光能量、该项目的周次数与今日状态严格核对。若断线或回包不明，会记为结果未知且不自动重发；请先到游戏核对，不要连续点击。</li></ul></div></div>
        <label class="action-ack-check boat-confirm-check"><input type="checkbox" id="boatDirectConfirmCheck" data-boat-direct-check><span>${icon('check', 14)}</span><b>${ack ? `我已在游戏内核对上次结果，仍确认再用 ${esc(item.cost)} 能量兑换「${esc(item.name)}」1 次` : `我已核对：现在真实兑换「${esc(item.name)}」1 次，消耗 ${esc(item.cost)} 点时光能量，读时余额 ${esc(boat.energy)} → ${esc(left)}`}</b></label>
        <div class="modal-actions"><button type="button" class="btn btn-secondary" data-action="close-modal">${ack ? '先不重试' : '取消，不兑换'}</button><button type="button" class="btn ${ack ? 'btn-action-warn' : 'btn-action-danger'}" id="confirmBoatDirectBtn" data-boat-direct-submit disabled>${icon('sailboat', 17)}${ack ? '核对后兑换 1 次' : '确认兑换 1 次'}</button></div>`;
      modal.hidden = false;
      scrim.hidden = false;
      return;
    }
    if (ui.modal.type === 'boat-confirm') {
      const ex = ui.boot?.boat_execution || {}, boat = ui.boot?.query?.boat, saved = boat?.saved;
      if (!boat || !saved || !ex.enabled || !ex.runner_available || boat.stale || !boat.scope || !engineInfo().ready || !realProduct() || isRunning() || queryRunning() || actionRunning() || farmRunning() || boatRunning() || marketRunning() || inventoryRunning() || manhuangTeamRunning() || ui.busy) { closeModal(); return; }
      const ack = ui.modal.ack === true && ex.record?.status === 'unknown';
      const projects = (boat.items || []).filter(item => saved.counts?.[item.name] > 0);
      const total = Object.values(saved.counts || {}).reduce((sum, n) => sum + n, 0);
      const rows = projects.map((item, index) => `<div class="confirm-item"><span>${String(index + 1).padStart(2, '0')}</span><div><strong>${esc(item.name)} × ${saved.counts[item.name]}</strong><small>逐项兑换 ${saved.counts[item.name]} 次 · 单项 ${item.cost} 能量 · 共 ${saved.counts[item.name] * item.cost} 能量${item.max_buy !== undefined ? ` · 本次已试算可补上限 ${item.max_buy}` : ''}</small></div></div>`).join('');
      if (!rows) { closeModal(); return; }
      modal.innerHTML = `<div class="modal-head action ${ack ? 'is-unknown' : ''}"><span class="modal-icon ${ack ? 'unknown' : 'action'}">${icon(ack ? 'alert' : 'shield', 24)}</span><div><h2 id="modalTitle">${ack ? '核对上次未知结果后重新尝试' : '确认真实逐项兑换'}</h2><p>下面只列出已经保存的预算明细。再确认一次才会启动独占工作进程，向当前账号真实提交这些兑换；不是试算或本地演练。</p></div></div>
        ${ack ? `<div class="action-ack-warning"><strong>${icon('alert', 17)}上一次记录：${esc(BOAT_STATUS_META.unknown[0])}</strong><p>${esc(ex.record?.message || '上次可能已经提交，但未取得可确认的回执。')}</p><p><b>先到游戏核对精力／能量余额与已用次数。</b>在核对前不要继续。即使核对后重试，上一次可能已成功；本次只能重新只读读取并确认一个新明细，无法把上次改成成功或自动撤销。</p></div>` : ''}
        <div class="boat-confirm-scope"><span>${icon('user', 15)}${esc(engineInfo().account?.label || '当前本机账号')}</span><code>存档作用域 ${esc(boat.scope)} · 快照 ${esc(String(saved.snapshot || boat.snapshot || '').slice(0, 12))}…</code></div>
        <div class="confirm-box"><div class="confirm-caption"><span>本次真实提交明细 · 顺序固定</span><b>${projects.length} 个项目 · ${total} 次逐项兑换</b></div><div class="confirm-list">${rows}</div></div>
        <div class="boat-confirm-totals"><span><small>总预算上限</small><b>${saved.budget} 能量</b></span><span><small>预计消耗</small><b>${saved.spent} 能量</b></span><span><small>读时余额</small><b>${boat.energy} 能量</b></span><span><small>预计剩余</small><b>${saved.remaining} 能量</b></span></div>
        <div class="modal-note real-note">${icon('alert', 17)}<div><p><strong>这会真实改变账号的兑换次数与能量余额，而且不能自动回滚。</strong></p><ul><li>只执行上方已保存的逐项兑换明细；不会执行免费寻回、每日任务、赠送、双倍或点券购买，也不会自动重派或重试失败步骤。</li><li>启动前重新只读核对存档作用域、快照、能量与各项已用次数；任何不一致或预算不足会拒绝整批，零提交。</li><li>每笔提交前再次核对；回包与刷新后的能量余额、目标已用次数及周钟必须严格符合预计，才会报告该项通过。后续任一步异常立即停止。</li><li>若已经提交但回包、断线或刷新异常，整批记为“结果未知”，不会自动补发。请先到游戏核对，刷新新状态后再决定是否重新尝试。</li></ul></div></div>
        <label class="action-ack-check boat-confirm-check"><input type="checkbox" id="boatConfirmCheck" data-boat-confirm-check><span>${icon('check', 14)}</span><b>${ack ? '我已先在游戏内核对上次结果，理解重试可能再次消耗，并确认按本次读取明细重新尝试' : '我已核对账号、上述项目与次数，并确认真实提交这批逐项兑换'}</b></label>
        <div class="modal-actions"><button type="button" class="btn btn-secondary" data-action="close-modal">${ack ? '先不重试' : '取消，不提交'}</button><button type="button" class="btn ${ack ? 'btn-action-warn' : 'btn-action-danger'}" id="confirmBoatBtn" disabled>${icon('shield', 17)}${ack ? '已核对，重新尝试一次' : `确认提交 ${total} 笔真实兑换`}</button></div>`;
      modal.hidden = false;
      scrim.hidden = false;
      return;
    }
    if (ui.modal.type === 'farm-confirm') {
      const cat = farmCatalog();
      const cfg = ui.modal.config;
      const stage = cat.stages.find(s => s.mid === cfg.mid);
      const prog = cat.progress.find(p => p.id === cfg.progress);
      const loot = cat.loots.find(l => l.id === cfg.loot);
      if (!stage || !prog || !loot || farmRunning() || isRunning() || queryRunning() || actionRunning()) { closeModal(); return; }
      modal.innerHTML = `<div class="modal-head real"><span class="modal-icon real">${icon('swords', 24)}</span><div><h2 id="modalTitle">确认主线刷图</h2><p>${esc(engineInfo().account?.label||'当前角色')} · 存档 ${displaySlot(ui.boot.routine_scope?.slot)}</p></div></div>
        <div class="confirm-box"><div class="confirm-caption"><span>本次提交内容</span><b>只执行本轮</b></div><div class="confirm-list">
          <div class="confirm-item"><span>01</span><div><strong>${esc(stage.mid)} · ${esc(stage.name)} × ${cfg.times} 次</strong><small>${esc(progressName(cfg.progress))}</small></div></div>
          <div class="confirm-item"><span>02</span><div><strong>${esc(loot.label)}</strong><small>等待：小怪 ${cfg.base_seconds} 秒 / Boss ${cfg.boss_seconds} 秒 / 间隔 ${cfg.round_seconds} 秒 · ${cfg.allow_supplies ? '拾取萝卜、蟠桃、蓝瓶、蓝壶' : '跳过萝卜、蟠桃、蓝瓶、蓝壶'}</small></div></div>
        </div></div>
        <div class="modal-note real-note">${icon('alert', 17)}<div><p><strong>本轮会改变角色数据和背包，停止不会退回已消耗的资源。</strong></p><ul><li>先核对进度，前一关未通关则不启动。</li><li>运行时请勿同时操作同一账号。结果不明即停，不重试。</li></ul></div></div>
        <div class="modal-actions"><button type="button" class="btn btn-secondary" data-action="close-modal">取消</button><button type="button" class="btn btn-real" data-action="confirm-farm" ${ui.busy ? 'disabled' : ''}>${icon('play', 17)}确认真实开始</button></div>`;
      modal.hidden = false; scrim.hidden = false; return;
    }
    if (ui.modal.type === 'action-confirm' || ui.modal.type === 'action-ack') {
      const item = controlledActions().find(row => row.id === ui.modal.id);
      if (!item || !item.available || !engineInfo().ready) { closeModal(); return; }
      const ack = ui.modal.type === 'action-ack';
      const previous = ack ? latestUnknownAction(item.id) : null;
      const kind = actionKind(item);
      const rebirth = kind === 'rebirth';
      const wish = kind === 'wish';
      const confirmTitle = ack ? '重新尝试受控领奖' : rebirth ? '确认领取轮回试炼阶段奖励' : wish ? '确认结算上期许愿奖励' : '确认领取五日登录奖励';
      const confirmSub = ack ? '上一次结果仍然未知。请先把游戏内核对结果当作重新尝试的前提。' : `这会发出一次真实${wish ? '结算' : '领奖'}请求。核对与回读都通过，工作台才会报告“${wish ? '已确认结算' : rebirth ? '已确认领取' : '已到账'}”。`;
      const modalIcon = rebirth ? 'history' : wish ? 'sparkles' : 'gift';
      modal.innerHTML = `
        <div class="modal-head action ${ack ? 'is-unknown' : ''}"><span class="modal-icon ${ack ? 'unknown' : 'action'}">${icon(ack ? 'alert' : modalIcon, 24)}</span><div><h2 id="modalTitle">${confirmTitle}</h2><p>${confirmSub}</p></div></div>
        ${ack ? `<div class="action-ack-warning"><strong>${icon('alert', 17)}上一次记录：结果未知</strong><p>${esc(previous?.message || '上次已提交，但未取得可确认的回包。')}</p><p>如果${wish ? '上期奖励已经结算' : '奖励已经到账'}，重新尝试可能只会得到“无需领取”，也可能产生无法确认的响应。工作台不会自动重试，也不会把旧记录改成成功。</p></div>` : ''}
        <div class="action-confirm-card"><span class="controlled-icon">${icon(modalIcon, 25)}</span><div><small>${esc(item.eyebrow || '真实写入 · 受控单次')}</small><strong>${esc(item.label)}</strong><p>${esc(item.description || '')}</p></div></div>
        <div class="action-three-gates">${actionGateHTML({ status: 'running', action_id: item.id })}</div>
        <div class="query-scope-box action-scope"><strong>${icon('shield', 16)}本次允许做什么</strong><p>${esc(item.boundary || '固定动作 · 单次提交 · 回读确认。')}</p><code>${esc(item.script || 'old_login_reward.py')} · 每次最多 1 次提交</code></div>
        <div class="modal-note real-note"><div><p><strong>确认后会真实登录、读取并可能写入本机账号存档。</strong></p><ul><li>登录：${esc(engineInfo().account?.label || '当前账号')}。请勿同时在游戏或其他工具操作同一账号。</li><li>${rebirth ? '领取前只核对活动窗口、服务器层数与阶段奖励标记，不创建挑战或提交战斗；核对不通过会直接停止。' : wish ? '提交前只核对许愿池期次、上期参与格数、可领标记与钱包，不参与本期许愿或购买次数；核对不通过会直接停止。' : '领取前核对不通过会直接停止，不发领奖请求；'}若已提交但错误、超时或中断，一律记为“结果未知”。</li><li>不会自动重发、批量领取${wish ? '、参与本期许愿' : ''}或扣点券购买次数。未知结果必须先核对，不能直接当成成功。</li></ul></div></div>
        ${ack ? `<label class="action-ack-check"><input type="checkbox" id="actionAckCheck" data-action-ack-check><span>${icon('check', 14)}</span><b>我已先在游戏内核对，并理解需要重新尝试一次</b></label>` : ''}
        <div class="modal-actions"><button type="button" class="btn btn-secondary" data-action="close-modal">${ack ? '先不重试' : '取消'}</button><button type="button" class="btn ${ack ? 'btn-action-warn' : 'btn-action-danger'}" id="confirmActionBtn" data-action="confirm-action" data-controlled="${esc(item.id)}" data-ack="${ack ? 'true' : 'false'}" ${ack ? 'disabled' : ''}>${icon(ack ? 'shield' : modalIcon, 17)}${ack ? '已核对，重新尝试一次' : rebirth ? '确认领取 1 份' : wish ? '确认结算 1 次' : '确认领取 1 次'}</button></div>`;
      modal.hidden = false;
      scrim.hidden = false;
      return;
    }
    if (ui.modal.type === 'accounts') {
      const state = ui.boot.accounts || { available: false, profiles: [], reason: '尚未读取本机账号。' };
      const adding = ui.modal.add === true;
      const mode = ui.modal.mode === 'cookie' ? 'cookie' : 'password';
      const awaitingCaptcha = adding && mode === 'password' && Boolean(ui.modal.challenge);
      const blocked = ui.busy || isRunning() || queryRunning() || actionRunning() || farmRunning();
      const creating = !adding && ui.modal.creating === true;
      if (creating) {
        const roleOptions = [['2001', '孙悟空'], ['2002', '唐三藏'], ['2003', '小龙女'], ['2004', '二郎神'], ['2005', '猪八戒'], ['2006', '沙悟净'], ['2007', '小白龙'], ['2008', '瑶瑶']];
        const pickedRole = roleOptions.some(([id]) => id === String(ui.modal.role || '2008')) ? String(ui.modal.role || '2008') : '2008';
        const creationError = ui.accountLoginError ? `<p class="account-login-error" role="alert">${icon('alert', 14)}<span>${esc(ui.accountLoginError)}</span></p>` : '';
        modal.innerHTML = `
          <div class="modal-head query"><span class="modal-icon query">${icon('plus', 24)}</span><div><h2 id="modalTitle">新建存档角色</h2><p>请在下方核对空槽与职业。只有点击底部确认按钮，才会向服务器发送一次真实创建请求。</p></div></div>
          <div class="query-scope-box action-scope"><strong>${icon('alert', 16)}即将写入账号 ${esc(engineInfo().account?.label || '当前账号')}</strong><p>目标：存档 ${displaySlot(ui.modal.slot)} · 创建 1 个新角色。这一步不是只读查询，也不是本地预演。</p></div>
          ${creationError}
          <div class="account-password-form">
            <label for="createRoleSelect"><strong>新角色职业</strong><small>职业由你选择；工作台不会替你自动开荒、推关、领取奖励或消费货币。</small></label>
            <select id="createRoleSelect" class="account-text-input" ${ui.busy ? 'disabled' : ''}>${roleOptions.map(([id, name]) => `<option value="${id}" ${pickedRole === id ? 'selected' : ''}>${name}</option>`).join('')}</select>
          </div>
          <div class="modal-note real-note"><div><p><strong>确认后可能立即改变服务器存档。</strong></p><ul><li>只会在刚刚由服务器列表确认的空槽创建角色；若列表状态变化或无法再确认空槽，会停止，不会覆盖已有角色。</li><li>创建是真实写入，可能消耗服务器规则规定的建号资格或物品；本工作台不承诺建号条件、次数或可否撤销。</li><li>若提交后超时、断线或提示未确认，结果可能已创建也可能未创建。请先刷新存档列表核对，不要连续重复点击。</li><li>创建成功且列表确认后，本机当前存档会切到这个新角色；不会自动进入副本或挂机。</li></ul></div></div>
          <div class="modal-actions"><button type="button" class="btn btn-secondary" data-action="cancel-role-create" ${ui.busy ? 'disabled' : ''}>返回，不创建</button><button type="button" class="btn btn-action-danger" data-action="confirm-role-create" data-slot="${Number(ui.modal.slot)}" ${ui.busy ? 'disabled' : ''}>${icon('plus', 17)}确认在存档 ${displaySlot(ui.modal.slot)} 新建角色</button></div>`;
        modal.hidden = false;
        scrim.hidden = false;
        return;
      }
      const slotsFor = selected => Array.from({length: 8}, (_, i) => `<option value="${i}" ${Number(selected || 0) === i ? 'selected' : ''}>存档 ${displaySlot(i)}</option>`).join('');
      const slots = slotsFor(ui.modal.slot);
      const loginError = (ui.accountLoginError || ui.modal.notice) ? `<p class="account-login-error" role="alert">${icon('alert', 14)}<span>${esc(ui.accountLoginError || ui.modal.notice)}</span></p>` : '';
      const tabs = adding ? `<div class="account-login-tabs" role="tablist" aria-label="登录方式"><button type="button" role="tab" aria-selected="${mode === 'password'}" class="${mode === 'password' ? 'is-active' : ''}" data-action="account-login-mode" data-mode="password" ${ui.busy ? 'disabled' : ''}>${icon('user', 15)}账号密码登录</button><button type="button" role="tab" aria-selected="${mode === 'cookie'}" class="${mode === 'cookie' ? 'is-active' : ''}" data-action="account-login-mode" data-mode="cookie" ${ui.busy ? 'disabled' : ''}>${icon('shield', 15)}粘贴 Cookie</button></div>` : '';
      const passwordForm = awaitingCaptcha ? `
          <div class="account-captcha-step">
            <div><strong>输入图片验证码</strong><small>账号 ${esc(ui.modal.username || '')} · 只保存到本机槽位 ${displaySlot(ui.modal.slot || 0)}。密码已从页面输入框清除。</small></div>
            <img id="loginCaptchaImage" class="account-captcha-image" src="/api/accounts/password/captcha?challenge=${encodeURIComponent(ui.modal.challenge)}&amp;t=${Number(ui.modal.captchaTick || 0)}" alt="4399 登录图片验证码" draggable="false">
            ${loginError}
            <label for="loginCaptcha"><strong>图片验证码</strong><small>按图片中的字符填写，不区分大小写以 4399 校验为准。</small></label>
            <input id="loginCaptcha" class="account-text-input account-captcha-input" type="text" autocomplete="off" autocapitalize="off" autocorrect="off" spellcheck="false" maxlength="32" placeholder="输入上方图片中的字符" ${ui.busy ? 'disabled' : ''}>
            <div class="account-captcha-actions"><button type="button" class="btn btn-secondary" data-action="cancel-password-login" ${ui.busy ? 'disabled' : ''}>取消本次登录</button><button type="button" class="btn ${blocked ? 'btn-secondary' : 'btn-primary'} account-login-submit" data-action="submit-captcha" ${blocked ? 'disabled' : ''}>${icon('shield', 16)}${blocked ? '当前有任务或操作进行中' : '提交验证码并登录'}</button></div>
          </div>` : `
          <div class="account-password-form">
            ${loginError}
            <label for="loginUsername"><strong>4399 账号</strong><small>输入登录游戏的 4399 用户名，不是游戏角色名。</small></label>
            <input id="loginUsername" class="account-text-input" type="text" autocomplete="off" autocapitalize="off" autocorrect="off" spellcheck="false" maxlength="128" value="${esc(ui.modal.username || '')}" placeholder="4399 账号" ${ui.busy ? 'disabled' : ''}>
            <label for="loginPassword"><strong>4399 密码</strong><small>仅用于本次官方登录；页面不保存密码，提交后立即清空输入框。</small></label>
            <input id="loginPassword" class="account-text-input" type="password" autocomplete="off" autocapitalize="off" autocorrect="off" spellcheck="false" maxlength="256" placeholder="登录密码" ${ui.busy ? 'disabled' : ''}>
            <div class="account-add-row"><label for="loginSlot">存到本机槽位</label><select id="loginSlot" ${ui.busy ? 'disabled' : ''}>${slotsFor(ui.modal.slot)}</select><span>角色存档 1–8 可稍后切换</span></div>
            <div class="modal-note real-note"><div><p><strong>这是官方账密登录，不是绕过验证码。</strong></p><ul><li>账号密码只发往 4399 登录服务。密码不会写入账号文件、任务日志、聊天或交付物，只在后台内存保留到本次登录完成、取消或过期（3 分钟）。</li><li>若 4399 要求图片验证码，会先显示验证码再继续；若要求短信、手机或其他安全验证，请按官方提示处理，本工作台不会代替完成。</li><li>登录成功后只保存 4399 返回的必要会话并设为当前账号；旧会话保留。不会自动启动游戏任务。</li></ul></div></div>
            <button type="button" class="btn ${blocked ? 'btn-secondary' : 'btn-primary'} account-login-submit" data-action="submit-password" ${blocked ? 'disabled' : ''}>${icon('lock', 16)}${blocked ? '当前有任务或操作进行中' : '登录 4399 并保存到本机'}</button>
          </div>`;
      const cookieForm = `
          <div class="account-cookie-form">
            ${loginError}
            <label for="cookieInput"><strong>4399 登录 Cookie</strong><small>在浏览器登录要添加的 4399 账号，打开开发者工具 → 网络，刷新造梦西游5页面，寻找 user_auth 或 save.api.4399.com 请求；复制其“请求标头”的完整 Cookie，不要使用 document.cookie。</small></label>
            <textarea id="cookieInput" class="account-cookie-input" autocomplete="off" autocapitalize="off" autocorrect="off" spellcheck="false" maxlength="16384" placeholder="Pauth=…; Uauth=…; Xauth=…; USESSIONID=…" ${ui.busy ? 'disabled' : ''}></textarea>
            <div class="account-add-row"><label for="cookieSlot">存到本机槽位</label><select id="cookieSlot" ${ui.busy ? 'disabled' : ''}>${slots}</select><span>需要 Pauth、Uauth、Xauth、USESSIONID 四项</span></div>
            <div class="modal-note real-note"><div><p><strong>验证通过后会替换当前账号会话。</strong></p><ul><li>只向 4399 登录服务校验一次会话，不启动每日任务、不创建副本、不领取或发送游戏写入。</li><li>Cookie 等同登录凭据，只粘贴到你自己的本机；保存位置属于本机内置引擎，不会显示完整账号或 Cookie。</li><li>新会话校验通过前不会覆盖原账号；成功后旧会话保留在账号列表，可随时切回。</li></ul></div></div>
            <button type="button" class="btn ${blocked ? 'btn-secondary' : 'btn-primary'} account-login-submit" data-action="import-cookie" ${blocked ? 'disabled' : ''}>${icon('shield', 16)}${blocked ? '当前有任务或操作进行中' : '校验并保存为当前账号'}</button>
          </div>`;
      const saves = ui.roleSaves || { loading: false, data: null, error: '' };
      const saveRows = Array.isArray(saves.data?.slots) ? saves.data.slots.slice().sort((a, b) => a.index - b.index) : [];
      const savesBody = saves.loading ? `<div class="account-saves-loading">${icon('rotate', 16)}<span>正在只读核对服务器上的角色存档…</span></div>` : saves.error ? `<div class="account-saves-error"><span>${icon('alert', 15)}${esc(saves.error)}</span><button type="button" class="btn btn-secondary btn-sm" data-action="refresh-role-saves" ${blocked ? 'disabled' : ''}>重新读取</button></div>` : saveRows.length ? `<div class="account-save-grid">${saveRows.map(row => {
        const occupied = row.status === 1;
        const empty = row.status === 0;
        const current = occupied && row.index === saves.data.active_slot;
        const main = row.p1 ? `${row.p1.name}${row.p1.level !== null && row.p1.level !== undefined ? ` Lv.${row.p1.level}` : ''}` : '';
        const sub = row.p2 ? `副角色 ${row.p2.name}${row.p2.level !== null && row.p2.level !== undefined ? ` Lv.${row.p2.level}` : ''}` : '';
        const detail = occupied ? (main || '服务器未返回角色摘要') + (sub ? ` · ${sub}` : '') : empty ? '空槽 · 尚未创建角色' : row.status === 3 ? '冻结或特殊状态 · 不操作' : `状态 ${row.status ?? '未知'} · 不操作`;
        const control = current ? '<em>当前使用</em>' : occupied ? `<button type="button" class="btn btn-primary btn-sm" data-action="switch-role-save" data-slot="${row.index}" ${blocked ? 'disabled' : ''}>切换到存档 ${displaySlot(row.index)}</button>` : empty ? `<button type="button" class="btn btn-secondary btn-sm save-create-btn" data-action="open-role-create" data-slot="${row.index}" ${blocked ? 'disabled' : ''}>${icon('plus', 13)}新建角色</button>` : '';
        return `<div class="account-save-slot ${current ? 'is-current' : ''} ${empty ? 'is-empty' : ''}"><div class="save-slot-copy"><small>存档 ${displaySlot(row.index)}${current ? ' · 本机当前槽位' : ''}</small><strong>${esc(detail)}</strong></div>${control}</div>`;
      }).join('')}</div>` : `<div class="account-saves-empty">尚无槽位快照，请读取服务器存档列表。</div>`;
      modal.innerHTML = `
        <div class="modal-head query"><span class="modal-icon query">${icon('user', 24)}</span><div><h2 id="modalTitle">账号中心</h2><p>${adding ? '使用 4399 账号密码或已有登录会话，为本机添加真实账号。' : '读取已保存会话并切换；也可直接登录 4399 或粘贴 Cookie 添加账号。'}</p></div></div>
        <div class="account-summary"><strong>${icon('shield', 16)}${state.available ? `已保存 ${state.profiles.length} 个可用会话` : '尚未读取到本机可用会话'}</strong><span>${state.available ? `当前：${esc(engineInfo().account?.label || '未识别')}` : esc(state.reason || '可粘贴已有登录会话')}</span></div>
        ${!adding && loginError ? loginError : ''}
        ${state.profiles.length ? `<div class="account-list">
          ${state.profiles.map((profile, index) => `<div class="account-card ${profile.active ? 'is-active' : ''}"><span class="account-avatar">${icon(profile.active ? 'circleCheck' : 'user', 20)}</span><div><small>本机存档 ${String(index + 1).padStart(2, '0')}</small><strong>${esc(profile.label)}</strong><p>${profile.active ? '当前正在使用这个账号' : '已保存会话 · 可切换'}</p></div>${profile.active ? '<em>当前账号</em>' : `<button type="button" class="btn btn-primary btn-sm" data-action="switch-account" data-account="${esc(profile.id)}" ${blocked ? 'disabled' : ''}>切换</button>`}</div>`).join('')}
        </div>` : ''}
        ${!adding ? `<section class="account-saves" aria-label="角色存档"><div class="account-saves-head"><div><strong>${icon('layers', 16)}角色存档</strong><small>${saveRows.length ? `服务器返回 ${saveRows.length} 个槽位 · 本机当前槽位 ${displaySlot(saves.data.active_slot)}` : '读取此账号在 4399 服务器的真实槽位'}</small></div><button type="button" class="btn btn-secondary btn-sm" data-action="refresh-role-saves" ${saves.loading || blocked ? 'disabled' : ''}>${icon('rotate', 14)}刷新列表</button></div>${savesBody}<p class="account-saves-hint">界面按存档 1–8 编号，游戏通信仍使用原槽位序号；切换只改本机选中的服务器已有槽位，新建角色是真实写入，仅在再次确认后提交一次。</p></section>` : ''}
        ${adding ? `<div class="account-add-form">${tabs}
          ${!blocked ? `<div class="account-add-status">${icon('shield', 15)}<span>凭据只交给本机内置引擎校验，不写入任务日志或聊天；读取后立即清空输入框。</span></div>` : ''}
          ${mode === 'cookie' ? cookieForm : passwordForm}
        </div>` : `<div class="account-add-entry"><div><strong>要多账号或刷新已过期会话？</strong><small>可直接用 4399 账号密码登录（按官方要求输入图片验证码），也可粘贴浏览器中已有的真实登录会话。</small></div><button type="button" class="btn btn-primary btn-sm" data-action="show-cookie-form" ${blocked ? 'disabled' : ''}>${icon('plus', 15)}登录 / 添加账号</button></div>`}
        <div class="modal-note"><div><p><strong>${adding ? '登录与切换都不会自动运行游戏任务。' : '切换已保存账号不发送游戏请求；角色槽位操作不同。'}</strong></p><ul><li>${adding ? '账密登录会真实请求 4399 官方登录服务；图片验证码由你填写，遇到其他安全验证请在官方页面完成。' : '读取或切换角色存档会查询真实服务器；只有点击“新建角色”并再次确认，才会发送一次创建写入。'}</li><li>开始游戏任务前请确认没有其他操作正在执行。请勿把密码、Cookie 或验证码发给他人或粘贴到非本机来源的页面。</li></ul></div></div>
        <div class="modal-actions"><button type="button" class="btn btn-secondary" data-action="${adding ? 'cancel-cookie-form' : 'close-modal'}">${adding ? '返回账号列表' : '关闭'}</button></div>`;
      modal.hidden = false;
      scrim.hidden = false;
      return;
    }
    if (ui.modal.type === 'query-confirm') {
      const item = (engineInfo().read_only_tools || []).find(row => row.id === ui.modal.id);
      if (!item) { closeModal(); return; }
      modal.innerHTML = `
        <div class="modal-head query"><span class="modal-icon query">${icon(QUERY_ICONS[item.id] || 'search', 24)}</span><div><h2 id="modalTitle">确认只读查询</h2><p>只调用内置引擎的「${esc(item.label)}」只读分支，并把结果整理到工作台。</p></div></div>
        <div class="query-confirm-card"><span class="query-card-icon tone-${esc(item.id)}">${icon(QUERY_ICONS[item.id] || 'search', 21)}</span><div><small>${esc(item.eyebrow || '只读查询')}</small><strong>${esc(item.label)}</strong><p>${esc(item.description || '')}</p></div></div>
        <div class="query-scope-box"><strong>${icon('shield', 16)}本次允许做什么</strong><p>${esc(item.boundary || '仅读取当前状态，不写入。')}</p><code>${esc(item.script || '内置只读查询')} · 固定只读参数</code></div>
        <div class="modal-note real-note">${icon(item.local_only ? 'shield' : 'bolt', 17)}<div><p><strong>${item.local_only ? '本次只读取本机官方配置，不登录、不发游戏请求。' : '确认后会真实登录并读取当前账号。'}</strong></p><ul>${item.local_only
          ? '<li>只核对内置官方活动排期与本地时间，不读取角色存档或游戏资格，不代表可以参加、通关或领奖。</li><li>不连接 4399、不发送任何网络请求，打开此确认框不会改变账号或游戏状态。</li><li>结果使用独立本地进程计算并校验；不会自动参加、挑战、领取或连续查询。</li>'
          : `<li>账号：${esc(engineInfo().account?.label || '本机内置引擎账号')}。只发送这一项查询需要的读请求。</li><li>不会执行领取、抽取、挑战、洗练、喂养、炼丹、材料置换、购买或其他写操作，也不会自动连续查询。</li><li>查询使用独立进程；可随时停止。原始报文、Cookie 与令牌不会显示在此处。</li>`}</ul></div></div>
        <div class="modal-actions"><button type="button" class="btn btn-secondary" data-action="close-modal">取消</button><button type="button" class="btn btn-primary" data-action="confirm-query" data-query="${esc(item.id)}">${icon(item.local_only ? 'calendar' : 'search', 17)}${item.local_only ? '确认并本地读取日程' : '确认并只读查询'}</button></div>`;
      modal.hidden = false;
      scrim.hidden = false;
      return;
    }
    if (ui.modal.type === 'blocked') {
      modal.innerHTML = `
        <div class="modal-head"><span class="modal-icon blocked">${icon('alert', 24)}</span><div><h2 id="modalTitle">还不能开始真实执行</h2><p>真实执行只放行已经核对过的免费任务与策略，不会偷偷跳过或以演练冒充。</p></div></div>
        <div class="blocked-box"><strong>需要先处理</strong>${ui.modal.reasons.map(reason => `<p>${icon('arrowRight', 14)}<span>${esc(reason)}</span></p>`).join('')}</div>
        <div class="modal-note real-note">${icon('info', 17)}<p>本次没有启动执行器，也没有登录账号或发送任何请求。你可以切回本地演练体验未适配任务，或到执行设置采用“真实上手”组合。</p></div>
        <div class="modal-actions"><button type="button" class="btn btn-secondary" data-action="close-modal">我知道了</button><button type="button" class="btn btn-primary" data-action="open-settings-from-modal">${icon('sliders', 17)}打开执行设置</button></div>`;
      modal.hidden = false;
      scrim.hidden = false;
      return;
    }
    const real = ui.modal.type === 'start-real';
    const singleKey = ui.modal.taskKey || null;
    const singleTask = singleKey ? ui.taskMap.get(singleKey) : null;
    const singleName = singleTask ? displayTaskName(singleTask) : '';
    if (ui.modal.type === 'start') {
      const plan = singleKey ? [singleKey] : ui.boot.plan;
      const rows = plan.map((key, i) => {
        const task = ui.taskMap.get(key);
        return `<div class="confirm-item"><span>${String(i + 1).padStart(2, '0')}</span><div><strong>${esc(task.label)}</strong><small>${esc(clientSummary(task, savedOptions(task)))}</small></div></div>`;
      }).join('');
      modal.innerHTML = `
        <div class="modal-head"><span class="modal-icon">${icon('shield', 24)}</span><div><h2 id="modalTitle">${singleKey ? '确认单项演练' : '开始本地演练'}</h2><p>${singleKey ? `本次只演练「${esc(singleName)}」，不会运行今日计划中的其他任务，也不会改动已保存的勾选与策略。` : '按右侧执行清单走一遍，每个任务会采用下方保存的策略。'}</p></div></div>
        <div class="confirm-box"><div class="confirm-caption"><span>${singleKey ? '本次只演练这一项' : '将按顺序经过'}</span><b>${plan.length} 项</b></div><div class="confirm-list">${rows}</div></div>
        <div class="modal-note">${icon('info', 17)}<p>当前仍是本地演练：不会连接游戏、发送请求或消耗点券；会把这里显示的策略摘要记录到日志和本次历史里。</p></div>
        <div class="modal-actions"><button type="button" class="btn btn-secondary" data-action="close-modal">取消</button><button type="button" class="btn btn-primary" data-action="confirm-start">${icon('play', 17)}${singleKey ? '开始单项演练' : '开始演练'}</button></div>`;
    } else {
      const plan = singleKey ? [singleKey] : realOrderedPlan(ui.boot.plan);
      const eng = engineInfo();
      const energy = modalEnergyReview();
      const accepted = energy && ui.modal.energyAck === energy.id;
      const groups = realExecutionGroups();
      const hasPrepare = (groups.prepare || []).some(key => plan.includes(key));
      const hasFinish = (groups.finish || []).some(key => plan.includes(key));
      const fixedLabel = [hasPrepare ? '前置项' : '', hasFinish ? '收尾项' : ''].filter(Boolean).join('与');
      const movedNote = fixedLabel
        ? `${fixedLabel}由原执行器排在固定位置，其他中间项保持你的顺序。`
        : '';
      const rows = plan.map((key, i) => {
        const task = ui.taskMap.get(key);
        return `<div class="confirm-item"><span>${String(i + 1).padStart(2, '0')}</span><div><strong>${esc(task.label)}${task.paid ? '<em class="paid-tag">可能耗点券</em>' : ''}</strong><small>${esc(clientSummary(task, savedOptions(task)))}</small></div></div>`;
      }).join('');
      modal.innerHTML = `
        <div class="modal-head real"><span class="modal-icon real">${icon('bolt', 24)}</span><div><h2 id="modalTitle">${singleKey ? '确认单项真实执行' : '确认开始真实执行'}</h2><p>${singleKey ? `将交由${realProduct() ? '内置真实引擎' : '本机任务引擎'}，只运行「${esc(singleName)}」。今日计划中的另外 ${Math.max(0, (ui.boot.plan || []).length - 1)} 项不会随本次启动。` : `将交由${realProduct() ? '内置真实引擎' : '本机任务引擎'}，按下方顺序处理 ${plan.length} 项任务。${esc(movedNote)}`}</p></div></div>
        <div class="confirm-box"><div class="confirm-caption"><span>${singleKey ? '本次只运行这一项' : '本次真实执行清单'}</span><b>${singleKey ? '1 项 · 不携带其他任务' : `${plan.length} 项 · 均已适配`}</b></div><div class="confirm-list">${rows}</div></div>
        ${energyNotice(energy, accepted)}
        <div class="modal-note real-note">${icon('alert', 17)}<div><p><strong>这会操作真实账号并发送游戏请求。</strong></p><ul>${singleKey ? '<li>本次只运行这一项，后续不会接着执行其他已选任务；今日计划与已保存策略保持原样。</li>' : ''}<li>登录：${esc(eng.account?.label || '当前已保存的真实账号')}；执行期间请勿同时在游戏${realProduct() ? '' : '或任务引擎'}操作同一账号。</li><li>免费次数不等于零消耗。请核对速通能量、体力和材料；不购买额外次数。结果以${realProduct() ? '内置引擎回读与执行报告' : '任务引擎报告'}为准。</li><li>需要停止时点击右上角“停止真实执行”；内置引擎的保护触发时会记录为“安全中止”。</li></ul></div></div>
        <div class="modal-actions"><button type="button" class="btn btn-secondary" data-action="close-modal">取消</button><button type="button" class="btn btn-real" data-action="confirm-start" ${energy && !accepted ? "disabled" : ""}>${icon('play', 17)}${singleKey ? '确认执行这一项' : '开始真实执行'}</button></div>`;
    }
    modal.hidden = false;
    scrim.hidden = false;
  }
  function openConfirm() {
    if (!ui.boot.plan.length) { showToast('还没有选择任务，先在任务库里挑几项。', 'info'); return; }
    if (currentMode() === 'real') {
      const eng = engineInfo();
      const unsupported = ui.boot.plan.filter(key => !realSupported(key)).map(key => ui.taskMap.get(key)?.label || key);
      const reasons = [];
      for (const key of ui.boot.plan) {
        const task = ui.taskMap.get(key);
        if (task) {
          const issue = forestIssue(task, savedOptions(task));
          if (issue) reasons.push(issue);
        }
      }
      if (!eng.ready) reasons.push(`执行环境未就绪：${(eng.issues || []).join('；') || `请检查${realProduct() ? '内置引擎' : '任务引擎'}、账号与 Python 依赖`}`);
      if (unsupported.length) reasons.push(`以下 ${unsupported.length} 项尚未适配真实执行：${unsupported.join('、')}`);
      for (const conflict of realConflictNotes(ui.boot.plan)) reasons.push(conflict.message);
      if (reasons.length) { ui.modal = { type: 'blocked', reasons }; renderModal(); return; }
      ui.modal = { type: 'start-real' };
    } else ui.modal = { type: 'start' };
    renderModal();
  }
  function openSingleConfirm(key, standalone = false) {
    if (ui.busy || isRunning()) { showToast(isRunning() ? '已有一轮任务正在执行，请等待结束或先停止。' : '正在处理上一项操作，请稍候。', 'info'); return; }
    const task = ui.taskMap.get(key);
    if (!task || (!standalone && !planSet().has(key))) { showToast('只能执行已保存在今日计划中的任务，请先勾选该任务。', 'info'); return; }
    if (currentMode() === 'real') {
      const eng = engineInfo();
      const reasons = [];
      if (!realSupported(key)) reasons.push(`「${displayTaskName(task)}」尚未适配真实执行，本次不会启动。`);
      const issue = forestIssue(task, savedOptions(task));
      if (issue) reasons.push(issue);
      if (!eng.ready) reasons.push(`执行环境未就绪：${(eng.issues || []).join('；') || `请检查${realProduct() ? '内置引擎' : '任务引擎'}、账号与 Python 依赖`}`);
      if (reasons.length) { ui.modal = { type: 'blocked', reasons, taskKey: key }; renderModal(); return; }
      ui.modal = { type: 'start-real', taskKey: key };
    } else ui.modal = { type: 'start', taskKey: key };
    renderModal();
  }
  function closeModal() {
    if (ui.modal?.type === 'accounts' && ui.modal.challenge && !ui.busy) {
      const challenge = ui.modal.challenge;
      api('/api/accounts/password/cancel', { method: 'POST', body: { challenge } }).catch(() => {});
    }
    ui.modal = null;
    $('#modal').hidden = true;
    $('#modalScrim').hidden = true;
  }
  function openBoatConfirm() {
    const ex = ui.boot?.boat_execution || {}, boat = ui.boot?.query?.boat;
    if (ui.busy || isRunning() || queryRunning() || actionRunning() || farmRunning() || boatRunning() || marketRunning() || inventoryRunning() || manhuangTeamRunning()) return;
    if (!ex.enabled) { showToast('真实逐项兑换通道默认关闭；当前仅可试算与保存本地预算。', 'info'); return; }
    if (!realProduct() || !engineInfo().ready || !ex.runner_available) { showToast('真实执行环境尚未就绪，未创建任何兑换请求。', 'error'); return; }
    if (!boat?.saved || boat.stale || !boat.scope) { showToast('请先重新只读读取并保存有效的预算明细。', 'error'); return; }
    ui.modal = { type: 'boat-confirm', ack: ex.record?.status === 'unknown' };
    renderModal();
  }
  function openBoatDirect(index) {
    const ex = ui.boot?.boat_execution || {}, boat = ui.boot?.query?.boat;
    const item = boat?.items?.[index];
    if (ui.busy || isRunning() || queryRunning() || actionRunning() || farmRunning() || boatRunning() || marketRunning() || inventoryRunning() || manhuangTeamRunning()) return;
    if (!ex.enabled) { showToast('真实兑换写入通道默认关闭；当前只读核对结果仍可用于判断哪些项目值得兑换。', 'info'); return; }
    if (!realProduct() || !engineInfo().ready || !ex.runner_available || !boat?.scope) { showToast('真实执行环境或当前存档尚未就绪，未创建兑换请求。', 'error'); return; }
    if (!item || !Number.isSafeInteger(item.cap) || item.cap <= 0) { showToast('这个项目当前没有可补次数，或今日状态还未核对。', 'info'); return; }
    if (!Number.isSafeInteger(item.cost) || item.cost <= 0 || item.cost > boat.energy) { showToast('当前时光能量不足，不能兑换这一项。', 'info'); return; }
    ui.modal = { type: 'boat-direct-confirm', index, ack: ex.record?.status === 'unknown' };
    renderModal();
  }
  async function startBoatExecution(ack) {
    if (ui.busy || boatRunning() || ui.modal?.type !== 'boat-confirm') return;
    const boat = ui.boot?.query?.boat, saved = boat?.saved;
    if (!boat || !saved || !boat.scope) return;
    const steps = Object.values(saved.counts || {}).reduce((sum, n) => sum + n, 0);
    const body = { scope: boat.scope, snapshot: saved.snapshot || boat.snapshot, steps, spent: saved.spent, budget: saved.budget, remaining: saved.remaining, acknowledge_unknown: ack === true };
    ui.busy = true; document.body.classList.add('is-busy');
    const button = $('#confirmBoatBtn');
    if (button) { button.disabled = true; button.textContent = '正在只读核对并启动独占进程…'; }
    try {
      const data = await api('/api/boat-execution/start', { method: 'POST', body });
      closeModal(); acceptBoot(data);
      showToast('已确认并启动逐项兑换。先只读核对，再逐笔提交；结果未知时请勿重复操作。', 'info');
    } catch (error) { closeModal(); handleError(error); }
    finally { ui.busy = false; document.body.classList.remove('is-busy'); }
  }
  async function stopBoatExecution() {
    if (ui.busy) return;
    ui.busy = true; document.body.classList.add('is-busy');
    try {
      const data = await api('/api/boat-execution/stop', { method: 'POST', body: {} });
      acceptBoot(data);
      const status = data.boat_execution?.record?.status;
      showToast(status === 'unknown' ? '已请求停止。已有提交边界记录，结果未知，请先到游戏核对，不要立即重试。' : '已请求停止逐项兑换，等待独占进程退出并核对。', status === 'unknown' ? 'error' : 'info');
    } catch (error) { handleError(error); }
    finally { ui.busy = false; document.body.classList.remove('is-busy'); }
  }
  async function startBoatDirect() {
    if (ui.busy || boatRunning() || ui.modal?.type !== 'boat-direct-confirm') return;
    const ex = ui.boot?.boat_execution || {}, boat = ui.boot?.query?.boat;
    const item = boat?.items?.[Number(ui.modal.index)];
    const cap = Number.isSafeInteger(item?.cap) ? item.cap : 0;
    if (!boat || !item || !boat.scope || !boat.snapshot || !(ex.enabled && ex.runner_available && realProduct() && engineInfo().ready) || boat.stale || cap <= 0 || !Number.isSafeInteger(item.cost) || item.cost <= 0 || item.cost > boat.energy) { closeModal(); return; }
    const ack = ui.modal.ack === true && ex.record?.status === 'unknown';
    const counts = {}, cost = item.cost;
    for (const entry of boat.items) counts[entry.name] = 0;
    counts[item.name] = 1;
    ui.busy = true; document.body.classList.add('is-busy');
    const button = $('#confirmBoatDirectBtn');
    if (button) { button.disabled = true; button.textContent = '正在核对存档并提交这一项…'; }
    try {
      // Saving this one-item choice is local only. The server then checks the
      // fresh snapshot, exact price and bound scope again before arming the
      // same single-purpose worker used by the controlled batch path.
      const prepared = await api('/api/local/boat-notes', { method: 'PUT', body: { snapshot: boat.snapshot, budget: cost, counts } });
      const saved = prepared.saved;
      if (!saved || saved.spent !== cost || saved.remaining !== boat.energy - cost || saved.budget !== cost || saved.snapshot !== boat.snapshot || Object.values(saved.counts || {}).reduce((sum, n) => sum + n, 0) !== 1) throw Error('单项兑换预算回读不一致，未发送游戏请求。');
      const body = { scope: boat.scope, snapshot: saved.snapshot, steps: 1, spent: cost, budget: cost, remaining: saved.remaining, acknowledge_unknown: ack };
      const data = await api('/api/boat-execution/start', { method: 'POST', body });
      closeModal(); acceptBoot(data);
      showToast(`已确认直接兑换「${item.name}」1 次。先只读核对当前存档，再提交这一项；不自动重试。`, 'info');
    } catch (error) {
      closeModal();
      try { acceptBoot(await api('/api/bootstrap')); } catch (_) { /* the original error is the useful one */ }
      handleError(error);
    } finally { ui.busy = false; document.body.classList.remove('is-busy'); }
  }
  function openInventoryConfirm() {
    const ex = ui.boot?.inventory_execution || {}, preview = ex.preview || {}, q = ui.boot?.query;
    if (ui.busy || clearAnythingRunning()) return;
    if (!ex.enabled) { showToast('真实材料使用通道默认关闭；当前只读数量仍可核对，没有发送使用请求。', 'info'); return; }
    if (!realProduct() || !engineInfo().ready || !ex.runner_available) { showToast('真实库存执行环境尚未就绪，未创建材料使用请求。', 'error'); return; }
    if (!preview.available || !Number.isSafeInteger(preview.expected?.crystals_before) || preview.expected.crystals_before < 1 || q?.id !== 'time_crystal' || q?.status !== 'done') { showToast(preview.reason || '请先重新只读核对持有的时光水晶与时光能量。', 'info'); return; }
    ui.modal = { type: 'inventory-use-confirm', scope: preview.scope, fingerprint: preview.fingerprint };
    renderModal();
  }
  async function startInventoryUse() {
    if (ui.busy || inventoryRunning() || ui.modal?.type !== 'inventory-use-confirm') return;
    const ex = ui.boot?.inventory_execution || {}, preview = ex.preview || {}, q = ui.boot?.query;
    if (!(ex.enabled && ex.runner_available && realProduct() && engineInfo().ready && preview.available && !clearAnythingRunning())
        || ui.modal.scope !== preview.scope || ui.modal.fingerprint !== preview.fingerprint || q?.id !== 'time_crystal' || q?.status !== 'done') { closeModal(); return; }
    // The checklist is a deliberate second gesture; the server still requires
    // its own literal confirm:true and a still-matching quote fingerprint.
    if ($('#inventoryUseCheck')?.checked !== true) return;
    ui.busy = true; document.body.classList.add('is-busy');
    const button = $('#confirmInventoryUseBtn');
    if (button) { button.disabled = true; button.textContent = '正在核对并启动独占库存进程…'; }
    try {
      const data = await api('/api/inventory-execution/start', { method: 'POST', body: { scope: preview.scope, action: preview.action, fingerprint: preview.fingerprint, confirm: true } });
      closeModal(); acceptBoot(data);
      showToast('已确认本次使用 1 个时光水晶。先只读核对，再提交唯一一次请求；不会自动追加或重试。', 'info');
    } catch (error) {
      closeModal();
      try { acceptBoot(await api('/api/bootstrap')); } catch (_) { /* retain the original error */ }
      handleError(error);
    } finally { ui.busy = false; document.body.classList.remove('is-busy'); }
  }
  async function stopInventoryUse() {
    if (ui.busy) return;
    ui.busy = true; document.body.classList.add('is-busy');
    try {
      const data = await api('/api/inventory-execution/stop', { method: 'POST', body: {} });
      acceptBoot(data);
      const status = data.inventory_execution?.record?.status;
      showToast(status === 'unknown' ? '已请求停止。已到达过提交边界，结果未确认，请先到游戏核对，不要立即重试。' : '已请求停止材料使用；未到提交边界时不会发送请求。', status === 'unknown' ? 'error' : 'info');
    } catch (error) { handleError(error); }
    finally { ui.busy = false; document.body.classList.remove('is-busy'); }
  }
  function openMarketConfirm(action, shopId) {
    const ex = ui.boot?.market_execution || {}, m = ui.boot?.query?.market;
    if (ui.busy || isRunning() || queryRunning() || actionRunning() || farmRunning() || boatRunning() || marketRunning() || inventoryRunning() || manhuangTeamRunning()) return;
    if (!ex.enabled) { showToast('真实黑市写入通道默认关闭；当前只显示只读行情，不会购买或刷新。', 'info'); return; }
    if (!realProduct() || !engineInfo().ready || !ex.runner_available) { showToast('真实受控黑市环境尚未就绪，未创建任何写入请求。', 'error'); return; }
    if (!marketTarget(m, action, shopId)) { showToast('这份只读快照已不能提交该操作，请重新只读查询后再核对。', 'info'); return; }
    ui.modal = { type: 'market-confirm', action, shop_id: action === 'buy' ? shopId : null, ack: ex.record?.status === 'unknown' };
    renderModal();
  }
  async function startMarketExecution(ack) {
    if (ui.busy || marketRunning() || ui.modal?.type !== 'market-confirm') return;
    const m = ui.boot?.query?.market, action = ui.modal.action, shopId = ui.modal.action === 'buy' ? ui.modal.shop_id : null;
    if (!marketTarget(m, action, shopId) || $('#marketConfirmCheck')?.checked !== true) return;
    const body = { scope: m.scope, action, shop_id: shopId, policy_id: m.policy_id, observed_at: m.observed_at, confirm: true, acknowledge_unknown: ack === true };
    ui.busy = true; document.body.classList.add('is-busy');
    const button = $('#confirmMarketBtn');
    if (button) { button.disabled = true; button.textContent = '正在启动独占核对并提交唯一请求…'; }
    try {
      const data = await api('/api/market-execution/start', { method: 'POST', body });
      closeModal(); acceptBoot(data);
      showToast(action === 'buy' ? '已确认一件灵魂标价商品。只提交一笔并回读扣费与库存；结果未知时请勿重复操作。' : '已确认一次 VIP 免费刷新。只提交一笔并回读今日次数；结果未知时请勿重复操作。', 'info');
    } catch (error) { closeModal(); handleError(error); }
    finally { ui.busy = false; document.body.classList.remove('is-busy'); }
  }
  async function stopMarketExecution() {
    if (ui.busy) return;
    ui.busy = true; document.body.classList.add('is-busy');
    try {
      const data = await api('/api/market-execution/stop', { method: 'POST', body: {} });
      acceptBoot(data);
      const status = data.market_execution?.record?.status;
      showToast(status === 'unknown' ? '已请求停止。已经到达提交边界，结果未知，请先到游戏核对，不要立即重试。' : '已请求停止黑市操作，等待独占进程退出并核对本次结果。', status === 'unknown' ? 'error' : 'info');
    } catch (error) { handleError(error); }
    finally { ui.busy = false; document.body.classList.remove('is-busy'); }
  }
  function openManhuangTeamConfirm() {
    if (ui.busy || clearAnythingRunning()) return;
    const ex = ui.boot?.manhuang_team || {}, d = manhuangTeamDraft(), issue = manhuangTeamIssue(d);
    if (!ex.enabled) { showToast('真实多人蛮荒写入默认关闭；当前可以选择关卡和查看已保存存档，不会连接游戏。', 'info'); return; }
    if (!realProduct() || !engineInfo().ready || !ex.runner_available) { showToast('真实多人执行环境尚未就绪，未创建组队请求。', 'error'); return; }
    if (issue) { showToast(issue, 'info'); return; }
    ui.modal = { type: 'manhuang-team-confirm', mid: d.mid, rounds: Number(d.rounds), profiles: [...d.profiles], ack: ex.record?.status === 'unknown' };
    renderModal();
  }
  async function startManhuangTeam() {
    if (ui.busy || manhuangTeamRunning() || ui.modal?.type !== 'manhuang-team-confirm') return;
    const ex = ui.boot?.manhuang_team || {}, plan = ui.modal;
    const stages = ex.stages || [], known = new Set((ex.profiles || []).map(p => p.id));
    const valid = !!(ex.enabled && ex.runner_available && realProduct() && engineInfo().ready && !clearAnythingRunning()
      && stages.some(s => s.mid === plan.mid) && /^[1-5]$/.test(String(plan.rounds))
      && Array.isArray(plan.profiles) && plan.profiles.length >= 2 && plan.profiles.length <= 3
      && new Set(plan.profiles).size === plan.profiles.length && plan.profiles.every(id => known.has(id)));
    if (!valid || $('#manhuangTeamConfirmCheck')?.checked !== true) { if (!valid) closeModal(); return; }
    const body = { mid: plan.mid, rounds: plan.rounds, profiles: plan.profiles.map(id => ({ profile_id: id })), confirm: true, acknowledge_unknown: plan.ack === true };
    ui.busy = true; document.body.classList.add('is-busy');
    const button = $('#confirmManhuangTeamBtn');
    if (button) { button.disabled = true; button.textContent = '正在冻结本次计划并启动隔离多人进程…'; }
    try {
      const data = await api('/api/manhuang-team/start', { method: 'POST', body });
      closeModal(); acceptBoot(data);
      showToast('已确认本次多人蛮荒计划。先连接全部成员并只读预检；到达建房边界后异常会记为结果未知，不会自动重发。', 'info');
    } catch (error) {
      closeModal();
      try { acceptBoot(await api('/api/bootstrap')); } catch (_) { /* retain the original error */ }
      handleError(error);
    } finally { ui.busy = false; document.body.classList.remove('is-busy'); }
  }
  async function stopManhuangTeam() {
    if (ui.busy) return;
    ui.busy = true; document.body.classList.add('is-busy');
    try {
      const data = await api('/api/manhuang-team/stop', { method: 'POST', body: {} });
      acceptBoot(data);
      const status = data.manhuang_team?.record?.status;
      showToast(status === 'unknown' ? '已请求停止。若已开始建房或领奖，结果可能未知；请分别到游戏核对各成员，不要立即重试。' : '已请求停止多人蛮荒流程，等待隔离进程退出并核对本次边界。', status === 'unknown' ? 'error' : 'info');
    } catch (error) { handleError(error); }
    finally { ui.busy = false; document.body.classList.remove('is-busy'); }
  }

  // ───────────────────────────── API actions ─────────────────────────────
  function acceptBoot(data) {
    bootFrom(data);
    renderAll();
    syncPolling();
  }
  async function refreshBoot(silent = true) {
    try {
      const data = await api('/api/bootstrap');
      bootFrom(data);
      const boatActive = BOAT_RUNNING_STATES.has(data.boat_execution?.record?.status);
      const marketActive = MARKET_RUNNING_STATES.has(data.market_execution?.record?.status);
      const inventoryActive = INVENTORY_RUNNING_STATES.has(data.inventory_execution?.record?.status);
      const manhuangActive = MANHUANG_TEAM_RUNNING_STATES.has(data.manhuang_team?.record?.status);
      if (data.active_run || data.farm?.status === 'running' || boatActive || marketActive || inventoryActive || manhuangActive) {
        renderChromeOnly();
        if (['today', 'history'].includes(ui.view.kind) || (ui.view.kind === 'tool' && ui.view.id === 'farm') || (manhuangActive && ui.view.kind === 'tool' && ui.view.id === 'manhuang-team') || ((boatActive || marketActive || inventoryActive) && ui.view.kind === 'tool' && ui.view.id === 'inspect')) renderMain();
        if (ui.drawer) renderDrawer();
      } else if (ACTION_RUNNING_STATES.has(data.action?.status)) {
        renderChromeOnly();
        renderMain();
        if (ui.drawer) renderDrawer();
      } else {
        renderAll();
        syncPolling();
      }
    } catch (error) {
      if (!silent) handleError(error);
    }
  }
  function syncPolling() {
    if ((isRunning() || queryRunning() || actionRunning() || farmRunning() || boatRunning() || marketRunning() || inventoryRunning() || manhuangTeamRunning()) && !ui.pollTimer) {
      ui.pollTimer = setInterval(() => { refreshBoot(true); }, 320);
    } else if (!isRunning() && !queryRunning() && !actionRunning() && !farmRunning() && !boatRunning() && !marketRunning() && !inventoryRunning() && !manhuangTeamRunning() && ui.pollTimer) {
      clearInterval(ui.pollTimer);
      ui.pollTimer = null;
    }
  }
  async function mutate(path, method, body) {
    if (ui.busy) return;
    ui.busy = true;
    document.body.classList.add('is-busy');
    try {
      const data = await api(path, { method, body });
      acceptBoot(data);
      return data;
    } catch (error) {
      handleError(error);
      return null;
    } finally {
      ui.busy = false;
      document.body.classList.remove('is-busy');
    }
  }
  async function toggleTask(key) {
    if (isRunning()) { showToast('任务执行中，暂时不能修改任务计划。', 'error'); return; }
    const plan = ui.boot.plan;
    const next = plan.includes(key) ? plan.filter(k => k !== key) : [...plan, key];
    const data = await mutate('/api/plan', 'PUT', { plan: next });
    if (data) {
      const task = ui.taskMap.get(key);
      if (next.includes(key)) {
        const conflict = realConflictFor(key);
        showToast(conflict ? `已加入：${task.label}。注意：它与另一项内容重叠，真实执行前需二选一。` : `已加入：${task.label}`, conflict ? 'info' : 'success');
      } else showToast(`已移出：${task.label}`, 'success');
    }
  }
  async function applyPreset(name) {
    if (isRunning()) { showToast('任务执行中，暂时不能更换任务计划。', 'error'); return; }
    let next = [];
    if (name === 'default') next = [...ui.boot.catalog.default_plan];
    else if (name === 'original') next = [...ui.boot.catalog.original_default_plan];
    else if (name === 'realstarter') next = [...(engineInfo().starter_plan || [])];
    else if (name !== 'none') return;
    if (name === 'realstarter' && !next.length) { showToast('执行环境尚未就绪，暂时无法套用真实上手组合。', 'error'); return; }
    const data = await mutate('/api/plan', 'PUT', { plan: next });
    if (data) {
      const text = name === 'default' ? '已恢复推荐组合' : name === 'original' ? '已采用推荐默认计划' : name === 'realstarter' ? `已换成真实上手组合：${next.length} 项` : '已清空任务计划';
      showToast(text, 'success');
      if (ui.drawer?.type === 'settings') renderDrawer();
    }
  }
  async function bulkGroup(groupId, mode) {
    if (isRunning()) { showToast('任务执行中，暂时不能修改任务计划。', 'error'); return; }
    const group = ui.groupMap.get(groupId);
    if (!group) return;
    const visible = visibleTaskKeys(group);
    const plan = new Set(ui.boot.plan);
    const real = currentMode() === 'real';
    const conflicts = real ? realExclusiveGroups() : [];
    let skipped = 0;
    for (const key of visible) {
      if (mode === 'none') { plan.delete(key); continue; }
      if (plan.has(key)) continue;
      if (ui.taskMap.get(key).paid || (real && !realSupported(key)) ||
          conflicts.some(g => g.keys?.includes(key) && g.keys.every(k => k === key || plan.has(k)))) {
        skipped++; continue;
      }
      plan.add(key);
    }
    const changed = Math.abs(plan.size - ui.boot.plan.length);
    const note = skipped ? `，跳过 ${skipped} 项（付费、不可用或冲突）` : '';
    if (!changed) { showToast('选择未变' + note, 'info'); return; }
    const data = await mutate('/api/plan', 'PUT', { plan: [...plan] });
    if (data) showToast((mode === 'all' ? '已加入 ' : '已移出 ') + changed + ' 项' + note, 'success');
  }
  async function moveTask(key, dir) {
    if (isRunning()) { showToast('任务执行中，暂时不能调整顺序。', 'error'); return; }
    let plan = currentMode() === 'real' ? realOrderedPlan(ui.boot.plan) : [...ui.boot.plan];
    if (currentMode() === 'real') {
      const groups = realExecutionGroups();
      const front = (groups.prepare || []).filter(k => plan.includes(k));
      const back = (groups.finish || []).filter(k => plan.includes(k));
      const pinned = new Set([...front, ...back]);
      if (pinned.has(key)) { showToast('这一项由原执行器固定顺序，不能在这里上下移动。', 'info'); return; }
      const movable = plan.filter(k => !pinned.has(k));
      const from = movable.indexOf(key), to = from + Number(dir);
      if (from < 0 || to < 0 || to >= movable.length) return;
      [movable[from], movable[to]] = [movable[to], movable[from]];
      plan = [...front, ...movable, ...back];
    } else {
      const from = plan.indexOf(key), to = from + Number(dir);
      if (from < 0 || to < 0 || to >= plan.length) return;
      [plan[from], plan[to]] = [plan[to], plan[from]];
    }
    await mutate('/api/plan', 'PUT', { plan });
  }
  async function saveOptions() {
    if (!ui.drawer || ui.drawer.type !== 'options' || isRunning()) return;
    const task = ui.taskMap.get(ui.drawer.taskKey);
    const compact = normalizeDraft(task, ui.drawer.draft);
    if (task.key==='RUN_ELITE_FREE' && eliteListMode(ui.drawer.draft)) {
      if(forestIssue(task,ui.drawer.draft))return;
      if (compact.end!=='same' && (compact.stage==='auto' || Number(compact.end)<Number(compact.stage)))
        compact.end='same';
    }
    const saved = normalizeDraft(task, ui.boot.task_options[task.key] || defaultOptions(task));
    if (JSON.stringify(compact) === JSON.stringify(saved)) { showToast('当前策略没有变化。', 'info'); return; }
    const issue = forestIssue(task, ui.drawer.draft);
    if (issue) { showToast(issue, 'info'); return; }
    const key = task.key;
    const data = await mutate('/api/task-options/' + encodeURIComponent(key), 'PUT', { options: compact });
    if (data) {
      ui.drawer = null;
      renderAll();
      showToast(`已保存「${task.label}」策略`, 'success');
    }
  }
  async function setDraftOption(key, value) {
    if (!ui.drawer || ui.drawer.type !== 'options') return;
    ui.drawer.draft[key] = value;
    if(ui.drawer.taskKey==='RUN_ELITE_FREE' && key==='mode' && value==='sweep'){
      ui.drawer.activeSection=eliteListMode(ui.drawer.draft)?'custom':'stage';
    }
    renderDrawer();
  }
  async function setDraftText(key, value) {
    if (!ui.drawer || ui.drawer.type !== 'options') return;
    ui.drawer.draft[key] = value;
    const task = ui.taskMap.get(ui.drawer.taskKey);
    const save = $('#drawer [data-action="save-options"]');
    if (!task || !save) return;
    const saved = normalizeDraft(task, savedOptions(task));
    save.disabled = !!forestIssue(task,ui.drawer.draft) || JSON.stringify(normalizeDraft(task,ui.drawer.draft))===JSON.stringify(saved);
  }
  async function stepOption(key, delta) {
    if (!ui.drawer || ui.drawer.type !== 'options') return;
    const task = ui.taskMap.get(ui.drawer.taskKey);
    const opt = task.options.find(o => o.key === key);
    const current = normalizeDraft(task, ui.drawer.draft)[key];
    const increment = Number(opt.step) || 1;
    const requested = current + Number(delta) * increment;
    const next = Math.max(opt.min, Math.min(opt.max, requested));
    if (next === current) {
      if (requested < opt.min || requested > opt.max) showToast(`「${opt.label}」的范围是 ${opt.min}–${opt.max}。`, 'info');
      return;
    }
    setDraftOption(key, next);
  }
  async function saveSettings() {
    if (!ui.drawer || ui.drawer.type !== 'settings' || isRunning()) return;
    const pace = ui.drawer.draftPace;
    const mode = ui.drawer.draftMode;
    const payload = realProduct() ? { mode: 'real' } : { pace, mode };
    const data = await mutate('/api/settings', 'PATCH', payload);
    if (data) {
      ui.drawer = null;
      renderAll();
      showToast(realProduct() ? '设置已保存；开始前会再次核对真实账号、任务与策略。' : mode === 'real' ? '已切换为真实执行模式；开始前会再次核对任务与策略。' : `已切换为本地演练，节奏「${PACE_LABELS[pace]}」。`, mode === 'real' ? 'info' : 'success');
    }
  }
  async function startRun(taskKeys = null) {
    if (ui.busy) return;
    ui.busy = true;
    document.body.classList.add('is-busy');
    try {
      const single = Array.isArray(taskKeys) && taskKeys.length === 1;
      const data = await api('/api/runs', { method: 'POST', body: single ? { task_keys: taskKeys } : {} });
      ui.modal = null;
      ui.logsOpen = !single;
      acceptBoot(data);
      showToast(data.active_run?.mode === 'legacy_real'
        ? (single ? `已交给${realProduct() ? '内置真实引擎' : '任务引擎'}单项执行；本次只运行这一项，请勿同时操作同一账号。` : `已交给${realProduct() ? '内置真实引擎' : '任务引擎'}执行；请勿同时操作同一账号。`)
        : (single ? '已开始单项本地演练，不会操作游戏。' : '已开始本地演练，不会操作游戏。'), 'info');
    } catch (error) {
      if (currentMode() === 'real' && error?.status === 400) {
        ui.modal = { type: 'blocked', reasons: String(error.message || '真实执行前检查未通过。').split('\n').filter(Boolean) };
        renderModal();
      } else handleError(error);
    }
    finally { ui.busy = false; document.body.classList.remove('is-busy'); }
  }
  async function stopRun() {
    if (ui.busy) return;
    const real = activeReal();
    const data = await mutate('/api/runs/stop', 'POST', {});
    if (data) showToast(real ? '已请求停止真实执行，正在等待原执行器收尾。' : '已请求停止本轮演练。', 'info');
  }
  function openQueryConfirm(id) {
    if (isRunning()) { showToast('任务正在执行，暂时不能开始只读查询。', 'error'); return; }
    if (actionRunning()) { showToast('受控领奖正在处理，请等待结束或先停止。', 'error'); return; }
    if (queryRunning()) { showToast('已有一项只读查询正在执行，请等待完成或先停止。', 'info'); return; }
    const item = (engineInfo().read_only_tools || []).find(row => row.id === id);
    if (!item || !item.available || !engineInfo().ready) { showToast(item?.issue || '真实查询环境尚未就绪。', 'error'); return; }
    ui.modal = { type: 'query-confirm', id };
    renderModal();
  }
  async function startQuery(id) {
    if (ui.busy || isRunning() || queryRunning()) return;
    ui.busy = true;
    document.body.classList.add('is-busy');
    try {
      const data = await api('/api/queries', { method: 'POST', body: { id } });
      ui.modal = null;
      acceptBoot(data);
      navigate({ kind: 'tool', id: id === 'time_energy_exchange' ? 'boat' : 'inspect' });
      showToast('已启动只读查询；只读取状态，不改存档。', 'info');
    } catch (error) { closeModal(); handleError(error); }
    finally { ui.busy = false; document.body.classList.remove('is-busy'); }
  }
  async function stopQuery() {
    if (ui.busy) return;
    ui.busy = true;
    document.body.classList.add('is-busy');
    try {
      const data = await api('/api/queries/stop', { method: 'POST', body: {} });
      acceptBoot(data);
      showToast('已停止只读查询，原查询进程已结束。', 'info');
    } catch (error) { handleError(error); }
    finally { ui.busy = false; document.body.classList.remove('is-busy'); }
  }
  function openActionRequest(id) {
    const eng = engineInfo();
    const item = controlledActions().find(row => row.id === id);
    if (isRunning()) { showToast('每日任务正在执行，暂时不能开始受控领奖。', 'error'); return; }
    if (queryRunning()) { showToast('只读查询正在执行，请等待完成或先停止。', 'info'); return; }
    if (actionRunning()) { showToast('已有一项受控领奖正在处理，请勿重复点击。', 'info'); return; }
    if (!item || !item.available || !eng.ready) { showToast(item?.issue || '受控领奖环境尚未就绪。', 'error'); return; }
    ui.modal = { type: latestUnknownAction(id) ? 'action-ack' : 'action-confirm', id };
    renderModal();
  }

  function openAccounts() {
    if (!realProduct()) return;
    ui.accountLoginError = '';
    ui.modal = { type: 'accounts' };
    renderModal();
    loadRoleSaves();
  }

  async function loadRoleSaves() {
    if (ui.busy) return;
    ui.roleSaves = { loading: true, data: null, error: '' };
    if (ui.modal?.type === 'accounts' && !ui.modal.add && !ui.modal.creating) renderModal();
    try {
      const data = await api('/api/accounts/saves');
      ui.roleSaves = { loading: false, data, error: '' };
    } catch (error) {
      ui.roleSaves = { loading: false, data: null, error: error.message || '暂时无法读取服务器存档列表。' };
    }
    if (ui.modal?.type === 'accounts' && !ui.modal.add && !ui.modal.creating) renderModal();
  }

  async function switchRoleSave(slot) {
    if (ui.busy || isRunning() || queryRunning() || actionRunning() || farmRunning()) return;
    if (!Number.isInteger(slot) || slot < 0 || slot > 7) return;
    const row = ui.roleSaves?.data?.slots?.find(item => item.index === slot);
    if (!row || row.status !== 1) { showToast('请先用服务器列表核对这个存档已有角色。', 'error'); return; }
    ui.busy = true; ui.accountLoginError = '';
    document.body.classList.add('is-busy');
    const button = document.querySelector(`[data-action="switch-role-save"][data-slot="${slot}"]`);
    if (button) { button.disabled = true; button.textContent = '正在核对并切换…'; }
    try {
      const data = await api('/api/accounts/saves/switch', { method: 'POST', body: { slot } });
      ui.modal = { type: 'accounts' };
      ui.roleSaves = { loading: false, data: data.saves, error: '' };
      acceptBoot(data.workbench);
      showToast(data.already_selected ? `当前已经选择存档 ${displaySlot(slot)}。` : `已切换到存档 ${displaySlot(slot)}，已载入这个存档自己的日常方案；仅更新本机选择，没有发送游戏写入。`, 'success');
    } catch (error) {
      ui.accountLoginError = error.message || '未能切换存档，本机选择未更改。';
    } finally {
      ui.busy = false; document.body.classList.remove('is-busy');
      if (ui.modal?.type === 'accounts' && !ui.modal.add && !ui.modal.creating) renderModal();
    }
  }

  function openRoleCreate(slot) {
    if (ui.busy || isRunning() || queryRunning() || actionRunning() || farmRunning()) return;
    const row = ui.roleSaves?.data?.slots?.find(item => item.index === slot);
    if (!row || row.status !== 0) { showToast('只能对服务器明确返回的空槽发起新建；请先刷新列表。', 'error'); return; }
    ui.accountLoginError = '';
    ui.modal = { type: 'accounts', creating: true, slot, role: '2008' };
    renderModal();
  }

  async function confirmRoleCreate() {
    if (ui.busy || isRunning() || queryRunning() || actionRunning() || farmRunning()) return;
    const slot = Number(ui.modal?.slot);
    const select = document.getElementById('createRoleSelect');
    const role = Number(select?.value || 0);
    if (!Number.isInteger(slot) || slot < 0 || slot > 7 || ![2001, 2002, 2003, 2004, 2005, 2006, 2007, 2008].includes(role)) return;
    ui.modal.role = String(role);
    ui.busy = true; ui.accountLoginError = '';
    document.body.classList.add('is-busy');
    const button = document.querySelector('[data-action="confirm-role-create"]');
    if (button) { button.disabled = true; button.textContent = '正在提交一次创建请求，请勿重复操作…'; }
    try {
      const data = await api('/api/accounts/saves/create', { method: 'POST', body: { slot, role, confirm_create: true } });
      ui.modal = { type: 'accounts' };
      ui.roleSaves = { loading: false, data: data.saves, error: '' };
      acceptBoot(data.workbench);
      showToast(`已在存档 ${displaySlot(slot)} 创建角色 ${data.role_name}；已切换到该存档，未自动进入游戏玩法。`, 'success');
    } catch (error) {
      ui.accountLoginError = error.message || '创建结果未确认，请返回刷新列表核对，不要连续重试。';
      ui.modal = { type: 'accounts', creating: true, slot, role: String(role) };
    } finally {
      ui.busy = false; document.body.classList.remove('is-busy');
      if (ui.modal?.type === 'accounts') renderModal();
    }
  }

  async function importCookieSession() {
    if (ui.busy || isRunning() || queryRunning() || actionRunning() || farmRunning()) return;
    const input = document.getElementById('cookieInput');
    const slotSelect = document.getElementById('cookieSlot');
    if (!input) return;
    const raw = input.value;
    const slot = Number(slotSelect?.value || 0);
    input.value = '';
    if (!raw.trim()) { ui.accountLoginError = '请先粘贴完整的 4399 登录 Cookie。'; renderModal(); return; }
    ui.busy = true; document.body.classList.add('is-busy'); ui.accountLoginError = '';
    const button = document.querySelector('[data-action="import-cookie"]');
    if (button) { button.disabled = true; button.textContent = '正在校验会话，请稍候…'; }
    try {
      const data = await api('/api/accounts/cookie', { method: 'POST', body: { cookie: raw, slot } });
      ui.modal = null; ui.drawer = null; ui.accountLoginError = '';
      ui.roleSaves = null;
      acceptBoot(data.workbench);
      showToast('会话校验通过，已保存并设为当前账号；尚未执行游戏任务。', 'success');
    } catch (error) {
      ui.accountLoginError = error.message || '会话校验未通过，未保存。';
      ui.modal = { type: 'accounts', add: true, slot };
      renderModal();
    } finally {
      ui.busy = false; document.body.classList.remove('is-busy');
      if (ui.modal?.type === 'accounts') renderModal();
    }
  }

  function cancelPasswordChallenge() {
    const challenge = ui.modal?.type === 'accounts' ? ui.modal.challenge : null;
    if (challenge) api('/api/accounts/password/cancel', { method: 'POST', body: { challenge } }).catch(() => {});
  }

  async function submitPasswordLogin() {
    if (ui.busy || isRunning() || queryRunning() || actionRunning() || farmRunning()) return;
    const userInput = document.getElementById('loginUsername');
    const passwordInput = document.getElementById('loginPassword');
    const slotSelect = document.getElementById('loginSlot');
    if (!userInput || !passwordInput) return;
    const username = userInput.value;
    const password = passwordInput.value;
    const slot = Number(slotSelect?.value || 0);
    passwordInput.value = '';
    if (!username.trim() || !password) { ui.accountLoginError = '请输入 4399 账号和密码。'; ui.modal = { type: 'accounts', add: true, mode: 'password', slot, username: username.trim() }; renderModal(); return; }
    ui.busy = true; document.body.classList.add('is-busy'); ui.accountLoginError = '';
    const button = document.querySelector('[data-action="submit-password"]');
    if (button) { button.disabled = true; button.textContent = '正在向 4399 登录，请稍候…'; }
    try {
      const result = await api('/api/accounts/password/start', { method: 'POST', body: { username, password, slot } });
      if (result.status === 'captcha_required' && result.challenge) {
        ui.modal = { type: 'accounts', add: true, mode: 'password', slot, username: username.trim(), challenge: result.challenge, notice: result.message, captchaTick: Date.now() };
        ui.accountLoginError = '';
        ui.busy = false;
        renderModal();
        const captcha = document.getElementById('loginCaptcha');
        if (captcha) captcha.focus();
        return;
      }
      if (!result.login?.ok || !result.workbench) throw new Error(result.message || '登录未完成，未保存会话。');
      ui.modal = null; ui.drawer = null; ui.accountLoginError = '';
      acceptBoot(result.workbench);
      showToast('4399 登录成功，新会话已保存并设为当前账号；尚未执行游戏任务。', 'success');
    } catch (error) {
      ui.accountLoginError = error.message || '登录未完成，未保存会话。';
      ui.modal = { type: 'accounts', add: true, mode: 'password', slot, username: username.trim() };
      renderModal();
    } finally {
      ui.busy = false; document.body.classList.remove('is-busy');
      if (ui.modal?.type === 'accounts') {
        const nextPassword = document.getElementById('loginPassword');
        if (nextPassword) nextPassword.value = '';
        if (document.querySelector('[data-action="submit-password"]')) renderModal();
      }
    }
  }

  async function submitPasswordCaptcha() {
    if (ui.busy || isRunning() || queryRunning() || actionRunning() || farmRunning()) return;
    if (ui.modal?.type !== 'accounts' || !ui.modal.challenge) return;
    const input = document.getElementById('loginCaptcha');
    if (!input) return;
    const captcha = input.value;
    input.value = '';
    if (!captcha.trim()) { ui.modal.notice = '请输入图片中的验证码字符。'; ui.accountLoginError = ''; renderModal(); return; }
    const challenge = ui.modal.challenge;
    ui.busy = true; document.body.classList.add('is-busy'); ui.accountLoginError = ''; ui.modal.notice = '';
    const button = document.querySelector('[data-action="submit-captcha"]');
    if (button) { button.disabled = true; button.textContent = '正在校验验证码…'; }
    try {
      const result = await api('/api/accounts/password/captcha', { method: 'POST', body: { challenge, captcha } });
      if (result.status === 'captcha_required' && result.challenge) {
        ui.modal = { ...ui.modal, challenge: result.challenge, notice: result.message, captchaTick: Date.now() };
        ui.busy = false;
        renderModal();
        const next = document.getElementById('loginCaptcha');
        if (next) next.focus();
        return;
      }
      if (!result.login?.ok || !result.workbench) throw new Error(result.message || '登录未完成，未保存会话。');
      ui.modal = null; ui.drawer = null; ui.accountLoginError = '';
      acceptBoot(result.workbench);
      showToast('4399 登录成功，新会话已保存并设为当前账号；尚未执行游戏任务。', 'success');
    } catch (error) {
      ui.accountLoginError = error.message || '登录未完成，未保存会话。';
      ui.modal = { type: 'accounts', add: true, mode: 'password', slot: Number(ui.modal?.slot || 0), username: ui.modal?.username || '' };
      renderModal();
    } finally {
      ui.busy = false; document.body.classList.remove('is-busy');
      if (ui.modal?.type === 'accounts' && document.querySelector('[data-action="submit-captcha"]')) renderModal();
    }
  }

  async function abandonPasswordChallenge() {
    if (ui.busy) return;
    const challenge = ui.modal?.challenge;
    ui.accountLoginError = ''; ui.modal = { type: 'accounts' };
    renderModal();
    if (challenge) { try { await api('/api/accounts/password/cancel', { method: 'POST', body: { challenge } }); } catch (_) { /* already expired */ } }
  }

  async function switchAccount(id) {
    if (ui.busy || isRunning() || queryRunning() || actionRunning() || farmRunning()) return;
    ui.busy = true;
    document.body.classList.add('is-busy');
    try {
      const data = await api('/api/accounts/switch', { method: 'POST', body: { id } });
      ui.modal = null;
      ui.drawer = null;
      acceptBoot(data);
      const label = engineInfo().account?.label || '所选账号';
      showToast(`已切换到 ${label}，保留当前共享日常方案；仅切换本机会话，未发送游戏请求。`, 'success');
    } catch (error) { closeModal(); handleError(error); }
    finally { ui.busy = false; document.body.classList.remove('is-busy'); }
  }
  async function startAction(id, acknowledge = false) {
    if (ui.busy || isRunning() || queryRunning() || actionRunning()) return;
    ui.busy = true;
    document.body.classList.add('is-busy');
    try {
      const body = acknowledge ? { id, acknowledge_unknown: true } : { id };
      const data = await api('/api/actions', { method: 'POST', body });
      ui.modal = null;
      ui.logsOpen = true;
      acceptBoot(data);
      showToast(acknowledge ? '已明确确认，重新尝试一次；请勿重复操作。' : '已启动受控领奖。先核对，只有通过后才提交一次。', 'info');
    } catch (error) { closeModal(); handleError(error); }
    finally { ui.busy = false; document.body.classList.remove('is-busy'); }
  }
  async function stopAction() {
    if (ui.busy) return;
    ui.busy = true;
    document.body.classList.add('is-busy');
    try {
      const data = await api('/api/actions/stop', { method: 'POST', body: {} });
      acceptBoot(data);
      const current = data.action;
      showToast(current?.status === 'unknown' ? '已停止等待。请求已经发出，结果记为未知，请先核对。' : '已在提交前停止，没有发送领奖请求。', current?.status === 'unknown' ? 'error' : 'info');
    } catch (error) { handleError(error); }
    finally { ui.busy = false; document.body.classList.remove('is-busy'); }
  }
  function readFarmForm() {
    const mid = Number($('#farmMid')?.value), times = Number($('#farmTimes')?.value);
    const num = key => Number($(`[data-farm-field="${key}"]`)?.value);
    return { mid, times, progress: document.querySelector('input[name="farmProgress"]:checked')?.value, loot: document.querySelector('input[name="farmLoot"]:checked')?.value, base_seconds: num('base_seconds'), boss_seconds: num('boss_seconds'), round_seconds: num('round_seconds'), allow_supplies: $('#farmSupplies')?.checked === true };
  }
  function openFarmConfirm() {
    if (ui.busy || isRunning() || queryRunning() || actionRunning() || farmRunning()) return;
    if (!engineInfo().ready) { showToast('内置引擎尚未就绪，不能开始刷图。', 'error'); return; }
    const cfg = readFarmForm();
    if (!Number.isInteger(cfg.mid) || !farmCatalog().stages.some(s => s.mid === cfg.mid)) { showToast('请选择有效的主线关卡。', 'error'); return; }
    if (!Number.isInteger(cfg.times) || cfg.times < 1 || cfg.times > 200) { showToast('执行次数须为 1–200 的整数。', 'error'); return; }
    if (!farmCatalog().progress.some(p => p.id === cfg.progress) || !farmCatalog().loots.some(l => l.id === cfg.loot)) { showToast('请选择结算方式与拾取范围。', 'error'); return; }
    for (const k of ['base_seconds', 'boss_seconds', 'round_seconds']) if (!Number.isFinite(cfg[k]) || cfg[k] < 0 || cfg[k] > 300) { showToast('三个等待时间均须在 0–300 秒内。', 'error'); return; }
    ui.farmDraft = cfg;
    ui.modal = { type: 'farm-confirm', config: cfg };
    renderMain(); renderModal();
  }
  async function startFarm() {
    if (ui.busy || farmRunning() || !ui.modal || ui.modal.type !== 'farm-confirm') return;
    ui.busy = true; document.body.classList.add('is-busy');
    const confirmButton = document.querySelector('[data-action="confirm-farm"]');
    if (confirmButton) { confirmButton.disabled = true; confirmButton.textContent = '正在只读核对主线进度…'; }
    try {
      const data = await api('/api/farm/start', { method: 'POST', body: { ...ui.modal.config, confirm: true } });
      ui.modal = null; ui.logsOpen = false; acceptBoot(data);
      showToast('已开始真实主线刷图。请勿同时操作同一账号，中途不会自动重试。', 'info');
    } catch (error) { closeModal(); handleError(error); }
    finally { ui.busy = false; document.body.classList.remove('is-busy'); }
  }
  async function stopFarm() {
    if (ui.busy) return;
    ui.busy = true; document.body.classList.add('is-busy');
    try {
      const data = await api('/api/farm/stop', { method: 'POST', body: {} }); acceptBoot(data);
      showToast(data.farm?.status === 'running' ? '已请求停止，等待当前步骤退出。已经执行的次数不会回滚。' : '刷图进程已停止。请核对游戏内已经发生的改动。', 'info');
    } catch (error) { handleError(error); }
    finally { ui.busy = false; document.body.classList.remove('is-busy'); }
  }

  // ───────────────────────────── Events ─────────────────────────────
  async function onClick(event) {
    if(event.target.closest('[data-ep-gift]') && ui.drawer?.taskKey==='RUN_TIME_ENERGY'){
      await setDraftOption('action','gift');return;
    }
    const ep=event.target.closest('[data-ep]');
    if(ep){pickElite(ep);return;}
    const manhuangButton = event.target.closest('[data-manhuang-open], [data-manhuang-stop], [data-action="confirm-manhuang-team"]');
    if (manhuangButton) {
      if (manhuangButton.disabled) return;
      if (manhuangButton.hasAttribute('data-manhuang-open')) openManhuangTeamConfirm();
      else if (manhuangButton.hasAttribute('data-manhuang-stop')) await stopManhuangTeam();
      else await startManhuangTeam();
      return;
    }
    const runTab = event.target.closest('[data-rw-tab]');
    if (runTab && !runTab.disabled) {
      ui.clearTab = runTab.dataset.rwTab === 'elite' ? 'elite' : 'main';
      renderMain();
      return;
    }
    const quick=event.target.closest('[data-fast-times]');
    if(quick&&!quick.disabled){
      const input=$('[data-clear-main-field="times"]');
      input.value=quick.dataset.fastTimes;
      input.dispatchEvent(new Event('input',{bubbles:true}));
      renderMain();
      return;
    }
    const nav = event.target.closest('[data-nav]');
    if (nav) {
      const id = nav.dataset.nav;
      if (id === 'today' || id === 'history') navigate({ kind: id, id });
      else {
        const [kind, target] = id.split('/');
        if (kind === 'task' || kind === 'tool' || kind === 'action') navigate({ kind, id: target });
      }
      return;
    }
    const inventoryButton = event.target.closest('[data-inventory-use], [data-inventory-use-submit], [data-inventory-stop]');
    if (inventoryButton) {
      if (inventoryButton.disabled) return;
      if (inventoryButton.hasAttribute('data-inventory-stop')) await stopInventoryUse();
      else if (inventoryButton.hasAttribute('data-inventory-use-submit')) await startInventoryUse();
      else openInventoryConfirm();
      return;
    }
    const boatDirectButton = event.target.closest('[data-boat-direct], [data-boat-direct-submit]');
    if (boatDirectButton) {
      if (boatDirectButton.disabled) return;
      if (boatDirectButton.hasAttribute('data-boat-direct-submit')) await startBoatDirect();
      else openBoatDirect(Number(boatDirectButton.dataset.boatDirect));
      return;
    }
    const boatButton = event.target.closest('[data-boat-start], [data-boat-stop]');
    if (boatButton) {
      if (boatButton.disabled) return;
      if (boatButton.hasAttribute('data-boat-stop')) await stopBoatExecution();
      else openBoatConfirm();
      return;
    }
    const marketButton = event.target.closest('[data-market-start], [data-market-stop]');
    if (marketButton) {
      if (marketButton.disabled) return;
      if (marketButton.hasAttribute('data-market-stop')) await stopMarketExecution();
      else openMarketConfirm(marketButton.dataset.marketAction, marketButton.dataset.marketShop || null);
      return;
    }
    const el = event.target.closest('[data-action]');
    if (!el) return;
    const action = el.dataset.action;
    if (action === 'tc-scope') { ui.todayScope = el.dataset.scope === 'all' ? 'all' : 'selected'; renderMain(); return; }
    if (action === 'tc-category') { ui.todayCategory = el.dataset.category || 'all'; renderMain(); return; }
    if (action === 'tc-show-all') { ui.todayScope = 'all'; renderMain(); return; }
    if (action === 'run-single') { if (!el.disabled) openSingleConfirm(el.dataset.key); return; }
    if (action === 'set-halo-option') { if (!el.disabled) await setHaloChoice(el.dataset.key, el.dataset.value); return; }
    if (action === 'open-halo-run') { if (!el.disabled) openSingleConfirm('RUN_HALO_SOLO', true); return; }
    if (action === 'confirm-market') { await startMarketExecution(ui.modal?.ack === true); return; }
    if (action === 'clear-main-open') { openClearMainConfirm(); return; }
    if (action === 'clear-elite-open') { openClearEliteConfirm(); return; }
    if (action === 'confirm-clear-elite') { await startEliteClear(); return; }
    if (action === 'release-refresh') { await refreshGameRelease(action); return; }
    if (action === 'release-sync-config') { await refreshGameRelease(action); return; }
    if (action === 'toggle-task') { await toggleTask(el.dataset.key); return; }
    if (action === 'open-options') { openOptions(el.dataset.key); return; }
    if (action === 'move-task') { await moveTask(el.dataset.key, Number(el.dataset.dir)); return; }
    if (action === 'preset') { await applyPreset(el.dataset.preset); return; }
    if (action === 'only-picked' || action === 'reset-task-filter') {
      const f = ensureFilter(ui.view.id);
      if (action === 'only-picked') f.only = !f.only;
      else Object.assign(f, {q:'',sub:'all',only:false});
      renderMain();
      return;
    }
    if (action === 'filter-sub') {
      const f = ensureFilter(el.dataset.group); f.sub = el.dataset.sub;
      const group = ui.groupMap.get(el.dataset.group);
      const chips = $('#taskChips'); if (chips) chips.innerHTML = taskChipsHTML(group);
      const grid = $('#taskGrid'); if (grid) grid.innerHTML = taskCardsHTML(group);
      return;
    }
    if (action === 'select-group') { await bulkGroup(el.dataset.group, el.dataset.mode); return; }
    if (action === 'log-toggle') { ui.logsOpen = !ui.logsOpen; renderLogDock(); return; }
    if (action === 'clear-log') {
      if (isRunning() || actionRunning()) { showToast(isRunning() ? '任务执行中，暂时不能清空日志。' : '受控领奖处理中，暂时不能清空日志。', 'error'); return; }
      const data = await mutate('/api/logs', 'DELETE'); if (data) showToast('运行日志已清空。', 'success'); return;
    }
    if (action === 'export-log') { exportLogs(); return; }
    if (action === 'clear-history') {
      if (isRunning()) { showToast('任务执行中，暂时不能清空历史。', 'error'); return; }
      const data = await mutate('/api/runs', 'DELETE'); if (data) showToast('执行记录已清空。', 'success'); return;
    }
    if (action === 'close-drawer') { ui.drawer = null; renderDrawer(); return; }
    if (action === 'close-modal') { closeModal(); return; }
    if (action === 'open-settings-from-modal') { closeModal(); openSettings(); return; }
    if (action === 'drawer-section') { if (ui.drawer?.type === 'options') { ui.drawer.activeSection = el.dataset.section; renderDrawer(); } return; }
    if (action === 'option-toggle') {
      if (!ui.drawer) return; await setDraftOption(el.dataset.opt, !ui.drawer.draft[el.dataset.opt]); return;
    }
    if (action === 'option-step') { await stepOption(el.dataset.opt, Number(el.dataset.delta)); return; }
    if (action === 'multi-all' || action === 'multi-none') {
      if (!ui.drawer || ui.drawer.type !== 'options') return;
      const task = ui.taskMap.get(ui.drawer.taskKey);
      const opt = task && task.options.find(o => o.key === el.dataset.opt);
      if (!opt) return;
      await setDraftOption(opt.key, action === 'multi-all' ? opt.choices.map(c => String(c.value)) : []); return;
    }
    if (action === 'reset-options') {
      if (!ui.drawer) return; const task = ui.taskMap.get(ui.drawer.taskKey);
      ui.drawer.draft = defaultOptions(task); renderDrawer(); return;
    }
    if (action === 'save-options') { await saveOptions(); return; }
    if (action === 'save-settings') { await saveSettings(); return; }
    if (action === 'open-accounts') { openAccounts(); return; }
    if (action === 'switch-account') { await switchAccount(el.dataset.account); return; }
    if (action === 'show-cookie-form') { if (!ui.busy) { ui.accountLoginError = ''; ui.modal = { type: 'accounts', add: true, mode: 'password', slot: 0 }; renderModal(); } return; }
    if (action === 'account-login-mode') {
      if (ui.busy) return;
      cancelPasswordChallenge(); ui.accountLoginError = '';
      ui.modal = { type: 'accounts', add: true, mode: el.dataset.mode === 'cookie' ? 'cookie' : 'password', slot: Number(ui.modal?.slot || 0), username: ui.modal?.username || '' }; renderModal(); return;
    }
    if (action === 'submit-password') { await submitPasswordLogin(); return; }
    if (action === 'submit-captcha') { await submitPasswordCaptcha(); return; }
    if (action === 'cancel-password-login') { await abandonPasswordChallenge(); return; }
    if (action === 'cancel-cookie-form') { if (ui.busy) return; cancelPasswordChallenge(); ui.accountLoginError = ''; ui.modal = { type: 'accounts' }; renderModal(); return; }
    if (action === 'import-cookie') { await importCookieSession(); return; }
    if (action === 'refresh-role-saves') { await loadRoleSaves(); return; }
    if (action === 'switch-role-save') { await switchRoleSave(Number(el.dataset.slot)); return; }
    if (action === 'open-role-create') { openRoleCreate(Number(el.dataset.slot)); return; }
    if (action === 'cancel-role-create') { if (!ui.busy) { ui.accountLoginError = ''; ui.modal = { type: 'accounts' }; renderModal(); } return; }
    if (action === 'confirm-role-create') { await confirmRoleCreate(); return; }
    if (action === 'confirm-start') {
      if (currentMode() === 'real') {
        if (ui.modal?.type !== 'start-real') return;
        const review = modalEnergyReview();
        if (review && (ui.modal.energyAck !== review.id || !$('#energyAck')?.checked)) {
          ui.modal.energyAck = null;
          renderModal();
          return;
        }
      }
      const taskKey = ui.modal?.taskKey || null;
      closeModal(); await startRun(taskKey ? [taskKey] : null); return;
    }
    if (action === 'query-open') { openQueryConfirm(el.dataset.query); return; }
    if (action === 'confirm-query') { closeModal(); await startQuery(el.dataset.query); return; }
    if (action === 'stop-query') { await stopQuery(); return; }
    if (action === 'action-open') { openActionRequest(el.dataset.controlledAction || ui.view.id); return; }
    if (action === 'confirm-action') { if (el.disabled) return; closeModal(); await startAction(el.dataset.controlled || ui.view.id, el.dataset.ack === 'true'); return; }
    if (action === 'stop-action') { await stopAction(); return; }
    if (action === 'farm-open') { openFarmConfirm(); return; }
    if (action === 'confirm-farm') { if (!el.disabled) await startFarm(); return; }
    if (action === 'farm-stop') { await stopFarm(); return; }
    if (action === 'tool-tab') { ui.toolPanes[el.dataset.tool] = el.dataset.pane; renderMain(); return; }
    if (action === 'reset-tool') {
      const tool = TOOLS_BY_ID[el.dataset.tool]; if (!tool) return;
      delete ui.prefs.tools?.[tool.id]; savePrefs(); renderMain(); showToast(`已恢复「${tool.label}」的默认初始值`, 'success'); return;
    }
    if (action === 'pref-step') {
      const tool = TOOLS_BY_ID[el.dataset.tool]; const pane = tool?.panes.find(p => p.id === (ui.toolPanes[tool.id] || tool.panes[0].id));
      const control = pane?.controls.find(c => c.key === el.dataset.key); if (!control) return;
      const next = Math.max(control.min, Math.min(control.max, Number(toolValue(tool, control)) + Number(el.dataset.delta)));
      setToolValue(tool, control.key, next); renderMain(); return;
    }
    if (action === 'pref-toggle') {
      const tool = TOOLS_BY_ID[el.dataset.tool]; const pane = tool?.panes.find(p => p.id === (ui.toolPanes[tool.id] || tool.panes[0].id));
      const control = pane?.controls.find(c => c.key === el.dataset.key); if (!control) return;
      setToolValue(tool, control.key, !toolValue(tool, control)); renderMain(); return;
    }
  }

  function exportLogs() {
    const logs = ui.boot.logs;
    if (!logs.length) { showToast('还没有可导出的日志。', 'info'); return; }
    const lines = logs.map(entry => `${fmtDate(entry.ts)}  ${entry.message}`);
    const blob = new Blob([lines.join('\r\n') + '\r\n'], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    const d = new Date(), p = n => String(n).padStart(2, '0');
    a.href = url; a.download = `lanyue-log-${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}-${p(d.getHours())}${p(d.getMinutes())}.txt`;
    document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
    showToast('日志已导出到本机。', 'success');
  }

  async function onChange(event) {
    const el = event.target;
    if (el.matches('[data-plan-preset]')) {
      const preset = el.value;
      el.value = '';
      if (preset) await applyPreset(preset);
      return;
    }
    if (el.matches('[data-quick-choice]')) {
      const task = ui.taskMap.get(el.dataset.quickChoice);
      const opt = quickOption(task);
      const choice = opt?.choices.find(c => String(c.value) === el.value);
      if (!choice || ui.busy || ui.drawer || isRunning() || actionRunning()) {
        if (opt) el.value = savedOptions(task)[opt.key];
        return;
      }
      const draft = {...savedOptions(task), [opt.key]:el.value};
      const issue = forestIssue(task,draft);
      if (issue) { el.value = savedOptions(task)[opt.key]; showToast(issue,'info'); return; }
      el.disabled = true;
      try {
        const data = await mutate('/api/task-options/' + encodeURIComponent(task.key), 'PUT',
          { options: normalizeDraft(task,draft) });
        if (data) showToast('已保存：' + choice.label, 'success');
        else el.value = savedOptions(task)[opt.key];
      } finally { el.disabled = false; }
      return;
    }
    if (el.matches('[data-manhuang-field], [data-manhuang-profile]')) {
      if (el.disabled || ui.busy || manhuangTeamRunning() || (clearAnythingRunning() && !manhuangTeamRunning())) return;
      const d = manhuangTeamDraft();
      if (el.hasAttribute('data-manhuang-profile')) {
        const id = el.dataset.manhuangProfile;
        if (el.checked) {
          if (!d.profiles.includes(id) && d.profiles.length >= 3) {
            el.checked = false;
            showToast('多人蛮荒最多同时选择 3 位不同成员；请先取消一位再选。', 'info');
          } else if (!d.profiles.includes(id)) d.profiles.push(id);
        } else d.profiles = d.profiles.filter(value => value !== id);
      } else if (el.dataset.manhuangField === 'mid') {
        d.mid = el.value === '' ? '' : Number(el.value);
      } else if (el.dataset.manhuangField === 'rounds') {
        d.rounds = el.value;
      }
      renderMain();
      return;
    }
    if (el.matches('[data-manhuang-team-check]')) {
      const button = $('#confirmManhuangTeamBtn');
      if (button) button.disabled = !el.checked;
      return;
    }
    if (el.matches('[data-farm-map]')) {
      const first = (farmCatalog().stages || []).find(s => s.map_id === el.value);
      if (first) {
        ui.clearMainDraft = { ...readFarmForm(), mid: first.mid };
        renderMain();
      }
      return;
    }
    if (el.matches('[data-clear-main-map]')) {
      const first = (farmCatalog().stages || []).find(s => s.map_id === el.value);
      if (first) {
        ui.clearMainDraft = { ...clearMainConfig(), mid: first.mid };
        renderMain();
      }
      return;
    }
    if(el.matches('[data-farm-field], [name="farmLoot"], [name="farmProgress"], #farmSupplies')) {
      ui.clearMainDraft=readFarmForm();
      document.querySelectorAll('.farm-radio').forEach(label=>label.classList.toggle('active',!!label.querySelector('input:checked')));
      renderMain();
      return;
    }
    if (el.matches('[data-clear-elite-check]')) {
      const button = $('#confirmClearEliteBtn');
      if (button) button.disabled = !el.checked;
      return;
    }
    if (el.matches('[data-clear-main-field]')) {
      const field = el.dataset.clearMainField;
      if (field === 'mid' || field === 'times') ui.clearMainDraft = { ...clearMainConfig(), [field]: Number(el.value) };
      if(field==='mid' || field==='times')renderMain();
      return;
    }
    if (el.id === 'energyAck' && ui.modal?.type === 'start-real') {
      const review = modalEnergyReview();
      if (!review || ui.modal.energyShown !== review.id) {
        ui.modal.energyAck = null; renderModal(); return;
      }
      ui.modal.energyAck = el.checked ? review.id : null;
      const btn = $('#modal [data-action="confirm-start"]');
      if (btn) btn.disabled = !el.checked;
      return;
    }
    if (el.matches('[data-action-ack-check]')) {
      const button = $('#confirmActionBtn');
      if (button) button.disabled = !el.checked;
      return;
    }
    if (el.matches('[data-boat-confirm-check]')) {
      const button = $('#confirmBoatBtn');
      if (button) button.disabled = !el.checked;
      return;
    }
    if (el.matches('[data-boat-direct-check]')) {
      const button = $('#confirmBoatDirectBtn');
      if (button) button.disabled = !el.checked;
      return;
    }
    if (el.matches('[data-inventory-use-check]')) {
      const button = $('#confirmInventoryUseBtn');
      if (button) button.disabled = !el.checked;
      return;
    }
    if (el.matches('[data-market-confirm-check]')) {
      const button = $('#confirmMarketBtn');
      if (button) button.disabled = !el.checked;
      return;
    }
    if (el.matches('[data-opt-radio]')) {
      if (!ui.drawer || ui.drawer.type !== 'options') return;
      await setDraftOption(el.dataset.optRadio, el.value); return;
    }
    if (el.matches('[data-opt-multi]')) {
      if (!ui.drawer || ui.drawer.type !== 'options') return;
      const key = el.dataset.optMulti;
      const task = ui.taskMap.get(ui.drawer.taskKey);
      const opt = task && task.options.find(o => o.key === key);
      if (!opt) return;
      const chosen = new Set((Array.isArray(ui.drawer.draft[key]) ? ui.drawer.draft[key] : []).map(String));
      if (el.checked) chosen.add(String(el.value)); else chosen.delete(String(el.value));
      // Stable official-catalog order, independent of click sequence.
      await setDraftOption(key, (opt.choices || []).map(c => String(c.value)).filter(v => chosen.has(v))); return;
    }
    if (el.matches('[data-opt-select]')) {
      if (!ui.drawer || ui.drawer.type !== 'options') return;
      await setDraftOption(el.dataset.optSelect, el.value); return;
    }
    if (el.matches('[data-opt-number]')) {
      if (!ui.drawer || ui.drawer.type !== 'options') return;
      const task = ui.taskMap.get(ui.drawer.taskKey);
      const opt = task.options.find(o => o.key === el.dataset.optNumber);
      let raw = Number(el.value);
      if (!Number.isFinite(raw)) raw = opt.default;
      raw = Math.round(raw);
      const value = Math.max(opt.min, Math.min(opt.max, raw));
      if (value !== raw) showToast(`「${opt.label}」的范围是 ${opt.min}–${opt.max}，已调整到 ${value}。`, 'info');
      await setDraftOption(opt.key, value); return;
    }
    if (el.matches('[data-opt-text]')) {
      await setDraftText(el.dataset.optText, el.value); return;
    }
    if (el.matches('[data-pace-radio]')) {
      if (!ui.drawer || ui.drawer.type !== 'settings') return;
      ui.drawer.draftPace = el.value; renderDrawer(); return;
    }
    if (el.matches('[data-mode-radio]')) {
      if (!ui.drawer || ui.drawer.type !== 'settings') return;
      ui.drawer.draftMode = el.value === 'real' ? 'real' : 'demo'; renderDrawer(); return;
    }
    if (el.matches('[data-pref-select]')) {
      const tool = TOOLS_BY_ID[el.dataset.tool]; if (!tool) return;
      setToolValue(tool, el.dataset.key, el.value); renderMain(); return;
    }
    if (el.matches('[data-pref-radio]')) {
      const tool = TOOLS_BY_ID[el.dataset.tool]; if (!tool) return;
      setToolValue(tool, el.dataset.key, el.value); renderMain(); return;
    }
    if (el.matches('[data-pref-toggle]')) {
      const tool = TOOLS_BY_ID[el.dataset.tool]; if (!tool) return;
      const pane = tool.panes.find(p => p.id === (ui.toolPanes[tool.id] || tool.panes[0].id));
      const control = pane.controls.find(c => c.key === el.dataset.key); if (!control) return;
      setToolValue(tool, control.key, !toolValue(tool, control)); renderMain(); return;
    }
  }

  function onInput(event) {
    if (event.target.matches('[data-ep-search],[data-ep-budget],[data-ep-text]')) {eliteInput(event.target);return;}
    const el = event.target;
    if (el.matches('[data-clear-main-field]')) {
      const field = el.dataset.clearMainField;
      if (field === 'mid' || field === 'times') ui.clearMainDraft = { ...clearMainConfig(), [field]: Number(el.value) };
      if (field === 'times') {
        const title = $('#rwClearRunTitle');
        if (title) {
          const times = Number(el.value);
          const stage = (farmCatalog().stages || []).find(s => Number(s.mid) === Number(ui.clearMainDraft?.mid));
          title.textContent = `${stage?.name || '等待选择关卡'} · ${Number.isFinite(times) && times > 0 ? times : '…'} 次`;
        }
      }
      return;
    }
    if (el.matches('[data-opt-text]')) {
      setDraftText(el.dataset.optText, el.value); return;
    }
    if (el.id === 'taskCenterSearch') {
      ui.todayQuery = el.value;
      const list = $('#taskCenterList');
      if (list) list.innerHTML = taskDeskListHTML();
      return;
    }
    if (el.matches('[data-search-group]')) {
      const groupId = el.dataset.searchGroup; const f = ensureFilter(groupId); f.q = el.value;
      const group = ui.groupMap.get(groupId); const grid = $('#taskGrid'); if (grid) grid.innerHTML = taskCardsHTML(group);
    }
  }

  function initStaticHandlers() {
    document.addEventListener('click', updateBoat);
    document.addEventListener('change', updateBoat);
    document.addEventListener('input', updateBoat);
    document.addEventListener('click', updateBag);
    document.addEventListener('input', updateBag);
    document.addEventListener('click', event => { onClick(event).catch(handleError); });
    document.addEventListener('change', event => { onChange(event).catch(handleError); });
    document.addEventListener('input', onInput);
    $('#startBtn').addEventListener('click', () => {
      if (isRunning()) stopRun().catch(handleError); else openConfirm();
    });
    $('#settingsBtn').addEventListener('click', openSettings);
    $('#drawerScrim').addEventListener('click', () => { ui.drawer = null; renderDrawer(); });
    $('#modalScrim').addEventListener('click', closeModal);
    document.addEventListener('keydown', event => {
      if (event.key !== 'Escape') return;
      if (ui.modal) closeModal();
      else if (ui.drawer) { ui.drawer = null; renderDrawer(); }
    });
    window.addEventListener('popstate', openViewFromHash);
  }

  async function boot() {
    initStaticHandlers();
    try {
      const data = await api('/api/bootstrap');
      acceptBoot(data);
    } catch (error) {
      $('#main').innerHTML = `<div class="panel empty-plan"><span class="empty-icon">${icon('alert', 28)}</span><h3>工作台暂时没有连接上</h3><p>请确认本机服务仍在运行，然后重新载入。</p></div>`;
      showToast(error?.message || '初始化失败', 'error');
    }
  }

  boot();
})();
