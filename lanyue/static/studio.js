window.lyAsk = (message,title='确认操作',ok='确认') => new Promise(resolve=>{
 if(document.querySelector('dialog.ly-question'))return resolve(false);
 const el=document.createElement('dialog');
 el.className='ly-question'; el.setAttribute('aria-labelledby','ly-question-title');
 el.innerHTML='<header><span aria-hidden="true"><svg viewBox="0 0 24 24" width="21" height="21" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round"><path d="M10 3a9 9 0 1 0 11 11A8 8 0 0 1 10 3Z"/><path d="M18 3v6m-3-3h6"/></svg></span><strong id="ly-question-title"></strong></header><section></section><footer><button type="button" class="lx-btn outline" autofocus>取消</button><button type="button" class="lx-btn primary"></button></footer>';
 el.querySelector('strong').textContent=title;el.querySelector('section').textContent=message;
 const [no,yes]=el.querySelectorAll('button');yes.textContent=ok;
 const previous=document.activeElement,route=location.hash;
 let closed=false;
 const done=answer=>{
   if(closed)return;closed=true;
   window.removeEventListener('keydown',key,true);window.removeEventListener('hashchange',cancel);
   if(el.open)el.close();el.remove();if(previous?.isConnected)previous.focus({preventScroll:true});
   resolve(answer&&location.hash===route)
 };
 const cancel=()=>done(false);
 const key=e=>{if(e.key==='Escape'){e.stopImmediatePropagation();e.preventDefault();cancel()}};
 no.onclick=cancel;yes.onclick=()=>done(true);el.oncancel=cancel;el.onclose=cancel;
 window.addEventListener('keydown',key,true);window.addEventListener('hashchange',cancel);
 document.body.append(el);
 if(typeof el.showModal!=='function')return cancel();
 el.showModal();no.focus({preventScroll:true});
});


/* 懒月工作台 · 参考助手蓝白界面
 * 已接入：本机账号库、4399 账密/图片验证码登录、Cookie 导入、账号切换、存档槽摘要与本机槽位切换。
 * 登录复用本机服务的既有实现；本文件不保存密码、Cookie 或验证码，也不向第三方站点发请求。
 * 日常目录、计划、执行与回执来自本机服务。 */
(function () {
  'use strict';

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const esc = value => String(value).replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));

  const ICON_PATHS = {
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M4.9 4.9l1.4 1.4m11.4 11.4 1.4 1.4m0-14.2-1.4 1.4M6.3 17.7l-1.4 1.4"/>',
    moon: '<path d="M20.2 14.2A8.6 8.6 0 0 1 9.8 3.8 8.8 8.8 0 1 0 20.2 14.2Z"/><path d="M17.5 4.2v3M16 5.7h3"/>',
    calendar: '<rect x="3.5" y="5" width="17" height="16" rx="3"/><path d="M7.5 3v4M16.5 3v4M3.5 10.2h17M8.3 15.3l2.5 2.5 4.8-5"/>',
    map: '<path d="m9 4-5.5 2v14L9 18l6 2 5.5-2V4L15 6 9 4Z"/><path d="M9 4v14M15 6v14"/>',
    shield: '<path d="M12 3 4.5 6v5.8c0 4.7 7.5 8.6 7.5 8.6s7.5-3.9 7.5-8.6V6L12 3Z"/><path d="m8.7 12 2.2 2.2 4.4-4.7"/>',
    gift: '<rect x="3.5" y="8" width="17" height="4" rx="1"/><path d="M5.5 12v7.5h13V12M12 8v11.5"/><path d="M12 8H8.8a2.4 2.4 0 1 1 2.4-2.4V8ZM12 8h3.2a2.4 2.4 0 1 0-2.4-2.4V8Z"/>',
    paw: '<circle cx="6.3" cy="10.2" r="1.5"/><circle cx="9.3" cy="6.2" r="1.6"/><circle cx="14.8" cy="6.2" r="1.6"/><circle cx="17.7" cy="10.2" r="1.5"/><path d="M12 10.1c-2.9 0-5.5 3.2-5.5 5.5 0 1.4 1 2.2 2.4 2.2 1.1 0 2-.6 3.1-.6s2 .6 3.1.6c1.4 0 2.4-.8 2.4-2.2 0-2.3-2.6-5.5-5.5-5.5Z"/>',
    hammer: '<path d="m13.5 5.2 5.3 5.3M11.9 6.9l5.2 5.2-2.7 2.7-5.2-5.2 2.7-2.7ZM11.5 11.6l-7 7 2 2 7-7"/>',
    layers: '<path d="m12 3.2-9 4.6 9 4.6 9-4.6-9-4.6Z"/><path d="m3 12 9 4.6 9-4.6M3 16l9 4.6 9-4.6"/>',
    store: '<path d="M4.2 10.3 6 4.8h12l1.8 5.5M5 10.2v9.3h14v-9.3M9.5 19.5v-6h5v6"/>',
    sparkles: '<path d="m12 3 1.9 5.3L19 10l-5.1 1.7L12 17l-1.9-5.3L5 10l5.1-1.7L12 3ZM19 16.5l.6 1.7 1.7.6-1.7.6-.6 1.7-.6-1.7-1.7-.6 1.7-.6.6-1.7Z"/>',
    settings: '<path d="M4 7h8M17 7h3M4 17h3M12 17h8"/><circle cx="14.5" cy="7" r="2.3"/><circle cx="9.5" cy="17" r="2.3"/>',
    list: '<path d="m4 6.5 1.5 1.5L8 5.5M11 7h9M4 12l1.5 1.5L8 11M11 12.5h9M4 17.5l1.5 1.5L8 16.5M11 18h9"/>',
    clock: '<circle cx="12" cy="12" r="8.8"/><path d="M12 7v5.4l3.3 2"/>',
    history: '<path d="M3.2 12a8.8 8.8 0 1 0 2.6-6.2L3.2 8.3M3.2 3.8v4.5h4.5M12 7.2v5.2l3.1 1.9"/>',
    terminal: '<path d="m5 7 5 5-5 5M12.5 17.5h6"/>',
    search: '<circle cx="10.8" cy="10.8" r="6.7"/><path d="m16 16 4.3 4.3"/>',
    refresh: '<path d="M20 7.5v4.7h-4.7M4 16.5v-4.7h4.7M6.2 8.3a6.6 6.6 0 0 1 11.2-1.2L20 12.2M4 11.8l2.6 5.1a6.6 6.6 0 0 0 11.2-1.2"/>',
    chevronDown: '<path d="m6 9 6 6 6-6"/>',
    play: '<path d="M8 5.2v13.6L19 12 8 5.2Z" fill="currentColor" stroke="none"/>',
    stop: '<rect x="6" y="6" width="12" height="12" rx="1.5" fill="currentColor" stroke="none"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    pencil: '<path d="m14.5 5 4.5 4.5M4.5 19.5l1-4.6L15.8 4.6a1.4 1.4 0 0 1 2 0l1.6 1.6a1.4 1.4 0 0 1 0 2L9.1 18.5l-4.6 1Z"/>',
    trash: '<path d="M4.5 7h15M9.5 7V4.5h5V7M6.7 7l.8 12h9l.8-12M10 10.5v5M14 10.5v5"/>',
    info: '<circle cx="12" cy="12" r="8.8"/><path d="M12 10.7v5.5M12 7.7h.01"/>',
    lock: '<rect x="5" y="10" width="14" height="10" rx="2.5"/><path d="M8 10V7.5a4 4 0 0 1 8 0V10M12 14v2.5"/>',
    key: '<circle cx="8" cy="15.5" r="3.6"/><path d="m10.7 13 8.2-8.2M15.5 8.2l2.4 2.4M13.2 10.5l1.9 1.9"/>',
    eye: '<path d="M2.8 12s3.3-6 9.2-6 9.2 6 9.2 6-3.3 6-9.2 6-9.2-6-9.2-6Z"/><circle cx="12" cy="12" r="2.8"/>',
    eyeOff: '<path d="m3 3 18 18M10.5 6.2c.5-.1 1-.2 1.5-.2 5.9 0 9.2 6 9.2 6a15 15 0 0 1-2.3 3.1M6.4 7.2A15.5 15.5 0 0 0 2.8 12s3.3 6 9.2 6c1.6 0 3-.3 4.3-.9M9.8 9.7a3 3 0 0 0 4.5 4.5"/>',
    check: '<path d="m5 12.5 4.4 4.4L19 6.8"/>',
    checkCircle: '<circle cx="12" cy="12" r="9"/><path d="m8 12.2 2.7 2.7 5.4-5.5"/>',
    circle: '<circle cx="12" cy="12" r="8.5"/>',
    chevronRight: '<path d="m9 6 6 6-6 6"/>',
    arrowRight: '<path d="M4.5 12h15M14 6.5l5.5 5.5-5.5 5.5"/>',
    filter: '<path d="M4 6h16L14 13v5l-4 2v-7L4 6Z"/>',
    folder: '<path d="M3.5 7a2 2 0 0 1 2-2h4l2 2h7a2 2 0 0 1 2 2v8.4a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2V7Z"/>',
    download: '<path d="M12 3.8v11M7.8 10.8 12 15l4.2-4.2M4.5 16.7v3.2h15v-3.2"/>',
    upload: '<path d="M12 15V4M7.8 8.2 12 4l4.2 4.2M4.5 16.7v3.2h15v-3.2"/>',
    pause: '<path d="M8 5.5v13M16 5.5v13"/>',
    monitor: '<rect x="3.5" y="4.5" width="17" height="12" rx="2"/><path d="M8.5 20h7M12 16.5V20"/>',
    sliders: '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
    book: '<path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v15H6.5A2.5 2.5 0 0 0 4 20.5v-15ZM4 20.5A2.5 2.5 0 0 1 6.5 18H20v3H6.5A2.5 2.5 0 0 1 4 20.5Z"/>',
    coins: '<ellipse cx="12" cy="6.5" rx="7.5" ry="3"/><path d="M4.5 6.5v5c0 1.7 3.4 3 7.5 3s7.5-1.3 7.5-3v-5M4.5 11.5v5c0 1.7 3.4 3 7.5 3s7.5-1.3 7.5-3v-5"/>',
    box: '<path d="m12 3 8 4.2v9.6L12 21l-8-4.2V7.2L12 3Z"/><path d="m4.3 7.4 7.7 4 7.7-4M12 11.4V21"/>',
    note: '<path d="M5 3.5h14v17H5zM8 8h8M8 12h8M8 16h5"/>',
    zap: '<path d="M13.2 2.8 5 13.5h6l-.5 7.7L19 10h-6.3l.5-7.2Z"/>',
    crown: '<path d="m3.5 7 4.4 4.1L12 4.5l4.1 6.6L20.5 7 18.8 18H5.2L3.5 7ZM5.7 20h12.6"/>',
    user: '<circle cx="12" cy="8" r="3.8"/><path d="M4.5 20a7.5 7.5 0 0 1 15 0"/>',
    pin: '<path d="M12 21s6.5-5.7 6.5-11A6.5 6.5 0 0 0 5.5 10c0 5.3 6.5 11 6.5 11Z"/><circle cx="12" cy="10" r="2.2"/>',
    feather: '<path d="M19.5 4.5c-3.9-.8-8.2.6-10.8 3.3L4 12.5V19l4.8-5.1M7 16l6.5-1.4M11 11.5l4.5-.5M4 20l3.5-3.5"/>',
  };
  function icon(name, size = 18, cls = '') {
    return `<svg class="lx-ico ${cls}" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICON_PATHS[name] || ICON_PATHS.circle}</svg>`;
  }

  // 左侧只展开当前玩法。二级菜单和面包屑使用同一份定义。
  const pageLink=(label,route)=>({label,route});
  const reportLink=(label,...tools)=>({label,route:'inspect',tools});
  const byTask=(label,group)=>({label,route:'today',group});
  const sections=[
    {id:'maps',label:'关卡副本',icon:'map',links:[
      pageLink('关卡选择','stages'),
      reportLink('通关与奖励进度','main_stage_status','elite_stone_status','rebirth_trial')
    ]},
    {id:'daily',label:'一键日常',icon:'calendar',links:[
      byTask('全部任务',''),byTask('每日必做','daily'),byTask('日常副本','daily-dungeons'),
      byTask('周常副本','weekly'),byTask('限时活动','limited-events'),byTask('礼包福利','benefits')
    ]},
    {id:'resources',label:'资源玩法',icon:'gift',links:[
      pageLink('许愿池奖励表','wish'),byTask('资源任务','resource-tasks'),reportLink('本期许愿进度','wish_pool'),
      reportLink('时光之舟','time_energy_exchange'),reportLink('遗迹寻宝','relic_explore')
    ]},
    {id:'bag',label:'背包管理',icon:'layers',links:[
      reportLink('背包与仓库','bag_warehouse','union_warehouse'),
      reportLink('邮件','mail_list'),reportLink('黑市','black_market_status')
    ]},
    {id:'growth',label:'角色养成',icon:'sparkles',links:[
      pageLink('幻兽派遣表','fairy'),byTask('幻兽与灵宠日常','pets'),byTask('成长任务','growth-tasks'),
      reportLink('幻兽状态','fairy_dispatch','fairy_feed'),
      reportLink('灵宠状态','pet_roster_status','pet_collect_status'),
      reportLink('洗练与炼丹','wash_free','stove_recipes'),
      reportLink('活跃与时装进度','liveness_status','fashion_online'),reportLink('角色存档','role_records')
    ]},
    {id:'battle',label:'竞技排行',icon:'shield',links:[
      reportLink('世界BOSS','boss_status'),reportLink('通天河','river_status'),reportLink('擂台竞猜','cup_status'),
      reportLink('竞技状态','pvp_status'),byTask('竞技场','arena'),byTask('斗宠大会','pet-arena')
    ]},
    {id:'updates',label:'版本与活动',icon:'clock',links:[
      pageLink('版本动态','release'),reportLink('活动排期','activity_calendar')
    ]},
    {id:'logs',label:'运行记录',icon:'history',links:[pageLink('执行日志','logs')]}
  ];
  // 游戏内容按工作台的页签顺序；一键日常仍是独立的方案入口。
  const GAME_PAGES=[
    ['first','日常任务','calendar'],
    ['stages','关卡设置','sliders'],
    ['second','日常任务 2','gift'],
    ['dungeons','日常副本','layers'],
    ['limited','限时活动','clock'],
    ['weekly','周常副本 / 领奖','crown'],
    ['battle','斗神大会','shield'],
    ['brawl','灵宠乱斗','paw'],
    ['boss','世界BOSS','zap'],
    ['leagueBoss','联盟BOSS','crown'],
    ['river','通天河','map'],
    ['cup','擂台竞猜','coins'],
    ['brush','一键刷图','map'],
    ['fun','趣味活动','sparkles'],
    ['backup','更多功能','box'],
    ['newbie','新手任务','book'],
    ['wash','免费洗练','feather'],
    ['mail','邮件','note']
  ];
  const tailOrder=['boss','leagueBoss','battle','brawl','cup'];
  GAME_PAGES.sort((a,b)=>tailOrder.indexOf(a[0])-tailOrder.indexOf(b[0]));
  // 挂机对战共用左侧一个可折叠入口；原有 #/boss 等路由不变，
  // 这样原版战斗页、擂台竞猜提交与它们的书签都继续走原入口。
  const REF_PVP_TABS=[['boss','世界BOSS'],['leagueBoss','联盟BOSS'],['battle','斗神大会'],['brawl','灵宠乱斗'],['cup','擂台竞猜']];
  const pvpNavRoutes=new Set(REF_PVP_TABS.map(([id])=>id));
  const REFERENCE_NAV=[
    {id:'daily',label:'一键日常',icon:'calendar',route:'daily',group:'基本功能'},
    {id:'tools',label:'游戏工具',icon:'box',route:'tools',group:'基本功能'},
    ...GAME_PAGES.filter(([id])=>!pvpNavRoutes.has(id)).map(([id,label,icon,off])=>({id,label,icon,off,route:id,group:'游戏内容'})),
    {id:'pvp',label:'挂机对战',icon:'shield',route:'boss',group:'游戏内容'},
    {id:'settings',label:'游戏与配置',icon:'settings',route:'settings',group:'设置'},
    {id:'logs',label:'运行记录',icon:'history',route:'logs',group:'设置'}
  ];
  // 2026-12-27：按玩法分类重组左侧导航，只改入口的层级与名称。
  // 叶子仍落到原有路由和真实处理器，避免重写、遮蔽 Codex 已接好的功能。
  const GROWTH_ROUTES=['petOverview','gearAdvance','heartOverview','magicWeapon','stove','monthlyCard','featherBag','runeBag'];
  const NAV_TREE=[
    {id:'dailyRun',label:'日常刷取',icon:'calendar',group:'玩法',children:[
      {id:'daily',label:'一键日常',route:'daily'},
      {id:'first',label:'日常任务',route:'first'},
      {id:'second',label:'日常任务 2',route:'second'},
      {id:'limited',label:'活动副本',route:'limited'},
      {id:'weekly',label:'周常副本 / 领奖',route:'weekly'},
      {id:'brush',label:'一键刷图',route:'brush'}
    ]},
    {id:'dailyMust',label:'每日必做',icon:'checkCircle',group:'玩法',children:[
      {id:'market',label:'黑市',route:'backup',sub:'market'},
      {id:'monthlyCard',label:'月卡 / 善法堂',route:'monthlyCard'},
      {id:'wash',label:'免费洗练',route:'wash'},
      {id:'wish',label:'许愿池',route:'backup',sub:'wish'}
    ]},
    {id:'growthNav',label:'角色养成',icon:'sparkles',group:'玩法',children:[
      {id:'magicWeapon',label:'法宝',route:'magicWeapon'},
      {id:'heartOverview',label:'心法',route:'heartOverview'},
      {id:'stove',label:'炼丹炉',route:'stove'},
      {id:'gearAdvance',label:'一键打造',route:'gearAdvance'},
      {id:'rebirthTrial',label:'轮回试炼',route:'rebirthTrial'}
    ]},
    {id:'otherGrowthNav',label:'其他养成',icon:'paw',group:'玩法',children:[
      {id:'fairyDispatch',label:'幻兽派遣',route:'fun',sub:'dispatch'},
      {id:'fairyFeed',label:'幻兽喂养',route:'fun',sub:'feed'},
      {id:'petOverview',label:'宠物一览',route:'petOverview'},
      {id:'collect',label:'灵宠采集',route:'fun',sub:'collect'},
      {id:'quick',label:'宠物捕捉',route:'fun',sub:'quick'}
    ]},
    {id:'newbieNav',label:'新手福利',icon:'gift',group:'玩法',children:[
      {id:'buff',label:'成长双倍buff',route:'newbie',sub:'buff'},
      {id:'fashion',label:'永久时装',route:'newbie',sub:'fashion'}
    ]},
    {id:'inventoryNav',label:'背包整理',icon:'box',group:'玩法',children:[
      {id:'bag',label:'背包 / 仓库',route:'bag'},
      {id:'featherBag',label:'羽毛背包',route:'featherBag'},
      {id:'runeBag',label:'灵符背包',route:'runeBag'}
    ]},
    {id:'idleBattle',label:'挂机对战',icon:'shield',group:'玩法',children:[
      {id:'battle',label:'斗神大会',route:'battle'},
      {id:'brawl',label:'灵宠乱斗',route:'brawl'},
      {id:'boss',label:'世界BOSS',route:'boss'},
      {id:'leagueBoss',label:'联盟BOSS',route:'leagueBoss'},
      {id:'cup',label:'擂台竞猜',route:'cup'}
    ]},
    {id:'resources',label:'资源玩法',icon:'moon',group:'玩法',children:[
      {id:'caveShop',label:'藏宝仙魄商店',route:'fun',sub:'caveShop'},
      {id:'river',label:'通天河',route:'river'},
      {id:'boat',label:'时光之舟',route:'tools',sub:'boat'}
    ]},
    {id:'unionNav',label:'联盟',icon:'user',group:'玩法',children:[
      {id:'union',label:'联盟仓库',route:'backup',sub:'union'}
    ]},
    {id:'mail',label:'邮件',icon:'note',group:'玩法',route:'mail'},
    {id:'account',label:'账号与存档',icon:'user',group:'设置',route:'account'},
    {id:'settings',label:'游戏与配置',icon:'settings',group:'设置',route:'settings'},
    {id:'logs',label:'运行记录',icon:'history',group:'设置',route:'logs'}
  ];
  const NAV_LEAVES=new Map();
  (function indexNav(nodes){nodes.forEach(n=>{if(n.children)indexNav(n.children);else NAV_LEAVES.set(n.id,n);});})(NAV_TREE);
  const branches=new Map();
  (function index(nodes){for(const n of nodes)if(n.children){branches.set(n.id,n);index(n.children)}})(NAV_TREE);
  const leaves=n=>n.children?n.children.flatMap(leaves):[n];
  let navOpen={};
  let navRoute='';
  function navLeafActive(n){return state.route===n.route&&(n.sub===undefined||gameSub[n.route]===n.sub);}
  function navBranchActive(n){return n.id===state.route||(n.children?n.children.some(navBranchActive):navLeafActive(n));}
  const roots=new Set([...branches.keys(),'account','schedule','legacy','paw','tasks','craft','bag','rebirthTrial',...GROWTH_ROUTES,...pvpNavRoutes,...sections.flatMap(s=>s.links.map(x=>x.route)),...REFERENCE_NAV.filter(x=>!x.off).map(x=>x.route)]);

  const reportGroups=sections.flatMap(s=>s.links.filter(x=>x.tools));
  const taskGroup=t=>{
    if(!t)return '';
    if(['RUN_FAIRY_REWARD','RUN_FAIRY_FEED','RUN_PET_COLLECT'].includes(t.key))return 'pets';
    if(['RUN_TIME_ENERGY','RUN_WISH_POOL_REWARD','RUN_RELIC_TREASURE','RUN_STOVE'].includes(t.key))return 'resource-tasks';
    if(['RUN_VIP_GIFT','RUN_MONTHCARD_REWARD','RUN_WEEKEND_ONLINE','RUN_WEEKEND_BUFF','RUN_XIANJING_CLAIM','RUN_LIVENESS'].includes(t.key))return 'benefits';
    if(['RUN_ARENA','RUN_ARENA_SIGNUP','RUN_ARENA_REWARD'].includes(t.key))return 'arena';
    if(['RUN_PET_ARENA','RUN_PET_ARENA_SIGNUP','RUN_PET_ARENA_REWARD'].includes(t.key))return 'pet-arena';
    return ['daily-1','daily-2'].includes(t.group_id)?'daily':t.group_id;
  };
  function isCurrent(item){
    if(state.route!==item.route)return false;
    if(item.tools)return item.tools.includes(extra.tool);
    return item.route!=='today'||desk.group===item.group;
  }
  function availableTools(item){
    return item.tools.filter(id=>runtime.boot?.engine?.read_only_tools?.some(t=>t.id===id&&t.available));
  }
  function navLinks(section){
    return section.links.filter(x=>x.tools?availableTools(x).length:!x.group||desk.tasks.some(t=>taskGroup(t)===x.group));
  }
  function currentSection(){return sections.find(s=>s.links.some(isCurrent));}
  const refActive=item=>(item.id==='pvp'?pvpNavRoutes.has(state.route):item.route===state.route)||(item.route==='daily'&&state.route==='today');
  function currentRef(){return REFERENCE_NAV.find(refActive)||null;}
  let collapsed=false;
  function revealMenu(){
    const nav=$('.lx-nav');
    if(!nav)return;
    // 只在当前入口确实不在可视区时滚动，绝不把第一个展开的分组当成焦点。
    const focus=$('[data-nav-leaf][aria-current="page"]',nav);
    if(!focus)return;
    const box=nav.getBoundingClientRect(),item=focus.getBoundingClientRect();
    if(item.top>=box.top&&item.bottom<=box.bottom)return;
    focus.scrollIntoView({block:'nearest'});
  }
  function renderNavigation(){
    if(navRoute!==state.route){
      navRoute=state.route;
      const open=nodes=>nodes.forEach(n=>{if(n.children&&navBranchActive(n)){navOpen[n.id]=true;open(n.children);}});
      open(NAV_TREE);
    }
    const leaf=n=>`<button type="button" class="nav-leaf ${navLeafActive(n)?'is-active':''}" data-nav-leaf="${n.id}" ${navLeafActive(n)?'aria-current="page"':''}>${esc(n.label)}</button>`;
    const branch=n=>{
      const active=navBranchActive(n),opened=!!navOpen[n.id];
      const head=icon(n.icon,17)+'<span>'+esc(n.label)+'</span>';
      if(!n.children){
        return `<button type="button" class="lx-nav-item ${active?'is-active':''}" data-nav-leaf="${n.id}" ${active?'aria-current="page"':''} title="${esc(n.label)}">${head}</button>`;
      }
      return `<div class="nav-expanded">
        <button type="button" class="lx-nav-item nav-branch ${active?'is-active':''}" data-nav-group="${n.id}" aria-expanded="${opened}" title="${esc(n.label)}">
          ${head}<span class="nav-caret">${icon('chevronRight',14)}</span>
        </button>
        ${opened?`<div id="nav-${n.id}" class="nav-children" role="group" aria-label="${esc(n.label)}">${n.children.map(leaf).join('')}</div>`:''}
      </div>`;
    };
    return [...new Set(NAV_TREE.map(x=>x.group))].map(group=>
      `<div class="lx-nav-group"><div class="lx-nav-label">${group}</div>${NAV_TREE.filter(x=>x.group===group).map(branch).join('')}</div>`).join('');
  }
  let foldNav=false;
  function goSection(id){
    const item=REFERENCE_NAV.find(x=>x.id===id);
    if(!item||item.off||desk.busy||auth.busy||auth.pending)return;
    if(refActive(item)){
      if(pageChildren(id).length){foldNav=!foldNav;renderApp();revealMenu();}
      return;
    }
    foldNav=false;
    if(id==='tools')gameSub.tools='home';
    extra.filter='';
    if(item.route==='daily'){desk.query='';desk.group='';state.taskFilter='all';}
    state.route=item.route;
    history.replaceState(null,'','#/'+state.route);
    renderApp(false);
    const main=$('.lx-main');if(main)main.scrollTop=0;
  }
  function navHash(leaf,group=''){
    const params=new URLSearchParams();
    if(leaf.sub!==undefined)params.set('leaf',leaf.id);
    if(group)params.set('group',group);
    return '#/'+leaf.route+(params.size?'?'+params.toString():'');
  }
  function navGroupView(){
    const params=new URLSearchParams(location.hash.split('?')[1]||'');
    const group=branches.get(params.get('group'));
    const leaf=group?.children.find(navLeafActive);
    return leaf?{group,leaf}:null;
  }
  function goNavLeaf(id,groupId=''){
    const leaf=NAV_LEAVES.get(id);
    if(!leaf||desk.busy||auth.busy||auth.pending)return;
    if(groupId&&!branches.get(groupId)?.children.some(n=>n.id===id))return;
    if(id==='daily'&&isLegacyDesk()){desk.group='';desk.query='';state.taskFilter='all';state.dailyTab='all';}
    if(leaf.sub!==undefined&&Object.hasOwn(gameSub,leaf.route))gameSub[leaf.route]=leaf.sub;
    if(groupId)navOpen[groupId]=true;
    trail.length=0;extra.filter='';state.route=leaf.route;
    history.replaceState(null,'',navHash(leaf,groupId));renderApp(false);
    const main=$('.lx-main');if(main)main.scrollTop=0;
  }
  // Group-specific navigation is injected into the existing card header;
  // operation tabs and the underlying renderer remain exactly as before.
  function applyNavGroup(){
    const view=navGroupView();if(!view)return;
    const main=$('.lx-main-inner');if(!main)return;
    let header=main.querySelector('.ref-card-head');
    if(!header){
      const card=main.firstElementChild;
      // Async feature slots supply their own header after data mounts. For
      // a real, headerless card use a small generic parent header instead.
      if(!card||!card.childElementCount)return;
      card.insertAdjacentHTML('afterbegin',`<header class="ref-card-head"><span class="ref-card-icon">${icon(view.group.icon,19)}</span><h1>${esc(view.group.label)}</h1></header>`);
      header=card.firstElementChild;
    }
    let h=header.querySelector('h1');
    if(!h){header.insertAdjacentHTML('afterbegin',`<h1>${esc(view.group.label)}</h1>`);h=header.querySelector('h1');}
    if(h.textContent!==view.group.label)h.textContent=view.group.label;
    if(!header.classList.contains('group-card-head')){
      header.classList.add('group-card-head');const mark=header.querySelector('.ref-card-icon');if(mark)mark.innerHTML=icon(view.group.icon,19);
    }
    const next=header.nextElementSibling;
    // Some hybrid pages replace their first card asynchronously; discard any
    // old rail that belonged to a previous header rather than duplicating it.
    for(const rail of main.querySelectorAll('[data-nav-group-tabs]'))if(rail!==next)rail.remove();
    if(next?.dataset.navGroupTabs===view.group.id&&next.dataset.navActive===view.leaf.id)return;
    if(next?.hasAttribute('data-nav-group-tabs'))next.remove();
    header.insertAdjacentHTML('afterend',`<div class="dgr-tabs nav-group-tabs" role="tablist" aria-label="${esc(view.group.label)}" data-nav-group-tabs="${view.group.id}" data-nav-active="${view.leaf.id}">${view.group.children.map(n=>`<button type="button" role="tab" aria-selected="${n.id===view.leaf.id}" class="${n.id===view.leaf.id?'is-active':''}" data-nav-group-leaf="${n.id}">${esc(n.label)}</button>`).join('')}</div>`);
  }


  const state = {route:'today',taskFilter:'all',dailyTab:'all',modal:null,logs:[],toastTimer:null};

  /* ── 本机服务与账号会话（仅内存；秘密只从输入框直接送到同源 API） ── */
  const runtime = { phase: 'loading', error: '', boot: null, logStatus:null, logEpoch:0 };
  const auth = {
    tab: 'password',
    busy: false,
    pending: null,
    captchaRevision: 0,
    notice: null,
    saves: null,
    savesError: '',
    savesBusy: false,
  };

  function isConnected() { return runtime.phase === 'ready' && !!runtime.boot; }
  function accountLibrary() {
    const accounts = isConnected() && runtime.boot.accounts;
    return accounts && Array.isArray(accounts.profiles) ? accounts : null;
  }
  function activeProfile() {
    const accounts = accountLibrary();
    return accounts ? accounts.profiles.find(item => item && item.active === true) || null : null;
  }
  const playSession = (b=runtime.boot) => b?.play_session || {ready:true,state:'legacy'};
  const playReady = (b=runtime.boot) => !playSession(b).enabled || playSession(b).ready===true;
  const playLabel = (b=runtime.boot) => playSession(b).state==='invalid'?'重新载入':playSession(b).state==='working'?'执行中':playReady(b)?'已载入':'待载入';
  function shortError(error) {
    const message = error && typeof error.message === 'string' ? error.message : '';
    return message.trim().slice(0, 500) || '本机服务暂未返回原因，请稍后重试。';
  }
  function setNotice(tone, text) { auth.notice = text ? { tone, text } : null; }

  async function apiJson(path, options = {}) {
    const method = options.method || 'GET';
    const init = { method, credentials: 'same-origin', cache: 'no-store', headers: { 'Accept': 'application/json' } };
    if (options.keepalive===true) init.keepalive=true;
    if (options.body !== undefined) {
      init.headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(options.body);
    }
    let response;
    try {
      response = await fetch(path, init);
    } catch (_) {
      throw new Error('无法连接本机工作台服务，请确认程序仍在运行；本次操作未完成。');
    }
    let data = null;
    try { data = await response.json(); } catch (_) { data = null; }
    if (!response.ok) {
      const message = data && data.error && typeof data.error.message === 'string'
        ? data.error.message : `本机服务返回错误（${response.status}），本次操作未完成。`;
      const error = new Error(message);
      error.status = response.status;
      error.code = data && data.error ? data.error.code : '';
      throw error;
    }
    if (!data || typeof data !== 'object' || Array.isArray(data)) {
      throw new Error('本机服务返回内容不完整，请刷新后重试。');
    }
    return data;
  }

  // 只更新根元素与主题控件；不重绘表单，不切换账号或中断正在进行的任务。
  const systemDark=window.matchMedia('(prefers-color-scheme: dark)');
  const themes={light:['#3972e8','蓝白'],mist:['#d0d4da','云雾'],bamboo:['#69927c','青竹'],sky:['#7194b4','晴空'],iris:['#9585b4','鸢尾'],tea:['#b08869','暖茶'],dark:['#202636','深色'],system:['monitor','跟随系统']};
  let preferredTheme=document.documentElement.dataset.theme||'system', themeSaving=false;
  const appearance=()=>preferredTheme==='system'?(systemDark.matches?'dark':'light'):preferredTheme;
  function themeButton(){
    const dark=appearance()==='dark';
    const tip='当前：'+themes[preferredTheme][1]+'，切换至'+(dark?'浅色':'深色')+'主题';
    return `<div class="ly-theme">
      <button type="button" data-theme-toggle title="${tip}" aria-label="${tip}" ${themeSaving?'disabled':''}>${icon(dark?'moon':'sun',17)}</button>
      <button type="button" data-theme-menu title="选择外观主题" aria-label="选择主题" aria-expanded="false" aria-controls="lyThemes">${icon('chevronDown',12)}</button>
      <div id="lyThemes" role="group" aria-label="外观主题" hidden>
        ${Object.entries(themes).map(([id,[mark,text]])=>`<button type="button" data-theme-choice="${id}" aria-pressed="${id===preferredTheme}" ${themeSaving?'disabled':''}>${id==='system'?icon(mark,16):'<i class="ly-swatch" style="background:'+mark+'"></i>'}${text}${id===preferredTheme?icon('check',15):''}</button>`).join('')}
      </div></div>`;
  }
  function applyTheme(){
    const root=document.documentElement;
    root.dataset.theme=preferredTheme;
    root.dataset.appearance=appearance()==='dark'?'dark':'light';
    const el=$('.ly-theme');
    if(el){
      const focus=el.contains(document.activeElement);
      el.outerHTML=themeButton();
      if(focus)$(themeSaving?'[data-theme-menu]':'[data-theme-toggle]').focus({preventScroll:true});
    }
  }
  function closeThemeMenu(focus=false){
    const menu=$('#lyThemes');
    if(!menu||menu.hidden)return;
    menu.hidden=true;
    const trigger=$('[data-theme-menu]');
    trigger.setAttribute('aria-expanded','false');
    if(focus)trigger.focus({preventScroll:true});
  }
  async function chooseTheme(next){
    closeThemeMenu(true);
    if(themeSaving||preferredTheme===next)return;
    const old=preferredTheme;
    preferredTheme=next;
    themeSaving=true;
    applyTheme();
    try{
      const reply=await apiJson('/api/local/theme',{method:'PUT',body:{theme:next}});
      if(reply.theme!==next)throw Error('设置未确认');
    }catch(e){
      preferredTheme=old;
      showToast('主题未能保存，请检查本机服务后重试');
    }finally{
      themeSaving=false;
      applyTheme();
    }
  }
  systemDark.addEventListener('change',()=>{if(preferredTheme==='system')applyTheme();});
  document.addEventListener('focusin',e=>{if(!e.target.closest('.ly-theme'))closeThemeMenu();});
  applyTheme();


  function adoptBootstrap(boot) {
    if (!boot || typeof boot !== 'object' || Array.isArray(boot) || !boot.accounts || !Array.isArray(boot.accounts.profiles)) {
      throw new Error('本机服务返回的账号信息不完整，未更新当前界面。');
    }
    if(scopeId(boot)!==scopeId(runtime.boot)){
      auth.saves=null;auth.savesError='';closePick();window.dispatchEvent(new Event('ly-scope-reset'));
    }
    resetView(boot,runtime.boot);
    adoptDesk(boot);
    runtime.boot = boot;
    runtime.logEpoch++;runtime.logStatus=null;
    if(boot.quota_note)setTimeout(showQuota,0);
    runtime.phase = 'ready';
    runtime.error = '';
  }

  async function refreshBootstrap(initial = false) {
    if (auth.busy) return;
    const hadBoot = !!runtime.boot;
    if (!hadBoot) runtime.phase = 'loading';
    runtime.error = '';
    if (initial) renderApp(false);
    try {
      const boot = await apiJson('/api/bootstrap');
      adoptBootstrap(boot);
      auth.saves = null;
      auth.savesError = '';
      if (initial) {

        state.logs = [{ time: nowTime(), level: 'INFO', text: `本机服务已连接（${boot.real_only ? '真实模式' : '演示模式'}）。` }];
      } else if (auth.notice && auth.notice.tone === 'error') {
        setNotice('success', '已重新读取本机账号库。');
      }
    } catch (error) {
      runtime.phase = 'error';
      runtime.error = shortError(error);
      if (initial) state.logs = [{ time: nowTime(), level: 'INFO', text: '未连接本机服务。' }];
    }
    renderApp(false);
  }

  function nowTime() {
    const d = new Date();
    return [d.getHours(), d.getMinutes()].map(n => String(n).padStart(2, '0')).join(':');
  }



  function renderSidebar() {
    const profile = activeProfile();
    const library = accountLibrary();
    let saveTitle = '正在读取本机账号…';
    let saveSub = '正在连接本机服务';
    if (runtime.phase === 'error') { saveTitle = '本机服务未连接'; saveSub = '点击查看账号与登录'; }
    else if (isConnected()) {
      if (!runtime.boot.real_only) { saveTitle = '当前为演示模式'; saveSub = '真实登录未启用'; }
      else if (!library) { saveTitle = '账号库暂不可读'; saveSub = '点击查看账号与登录'; }
      else if (profile) { const slot=auth.saves?.slots?.find(x=>x.index===profile.slot);
        saveTitle=slotName(profile.slot)+([slot?.p1?.name,slot?.p2?.name].filter(Boolean).length?' · '+[slot?.p1?.name,slot?.p2?.name].filter(Boolean).join(' / '):'');
        saveSub=profile.note||profile.label.replace(/\s*·\s*存档\s*\d+$/,'');
        if(playSession().enabled){saveSub=saveSub+' · '+saveTitle;saveTitle=playLabel();} }
      else { saveTitle = '尚未载入账号'; saveSub = '点击登录或导入会话'; }
    }
    const footLabel = isConnected() ? '本机服务已连接' : runtime.phase === 'error' ? '本机服务未连接' : '正在连接本机服务';
    const footVersion = isConnected() && runtime.boot.version ? `v${runtime.boot.version}` : 'v1.0';
    return `<aside class="lx-sidebar" aria-label="主导航">
      <div class="lx-brand">
        <div class="lx-logo">${icon('moon', 23)}</div>
        <div class="lx-brand-copy"><div class="lx-brand-title">懒月工作台</div><div class="lx-brand-sub">LANYUE WORKBENCH</div></div>
      </div>
      <div class="ly-announce-tools"><button type="button" class="ly-announcement-open" data-announcements aria-haspopup="dialog">${icon("book",16)}<span>更新公告</span></button><button type="button" class="ly-new-version" data-new-version data-route="settings" ${softwareUpdate.info?.available?"":"hidden"}>${icon("download",16)}<span>新版本更新</span></button></div>
      <nav class="lx-nav" aria-label="功能模块">
        ${renderNavigation()}
      </nav>
      <div class="lx-sidebar-bottom">
        <button type="button" class="lx-save-card ${profile&&playReady() ? 'is-loaded' : ''}" data-quick-pick="saves" aria-haspopup="dialog" aria-expanded="false" aria-label="选择游戏存档">
          <span class="lx-save-icon">${icon(profile ? 'user' : 'sparkles', 16)}</span>
          <span class="lx-save-copy"><strong>${esc(saveTitle)}</strong><small>${esc(saveSub)}</small></span>
          ${icon('chevronDown', 14)}
        </button>
        <div class="lx-side-foot"><span class="lx-pip ${isConnected() ? 'is-online' : ''}"></span><span>${esc(footLabel)}</span><span class="lx-foot-right">${esc(footVersion)}</span></div>
      </div>
    </aside>`;
  }

  // Plans are shared; execution identity still protects stale writes.
  const auto={timer:null,promise:null,error:'',waiting:false};
  function saveState(){
    if(auto.error)return '<button data-save-retry title="'+esc(auto.error)+'">'+(desk.uncertain?'刷新核对':'保存失败，重试')+'</button>';
    return auto.promise||dirty()?'自动保存中…':icon('check',14)+' 已自动保存';
  }
  function planStrip(){
    const book=runtime.boot?.plan_tabs;
    if(state.route==='fun'&&gameSub.fun==='caveShop')return '';
    if(['collect','fashion'].includes(native.quick)&&currentTool()===native.quick)return '';
    if((state.route==='backup'&&['stove','union'].includes(gameSub.backup)))return '';
    if(!book||!(['daily','today','legacy','first','second','newbie','dungeons','limited','weekly','fun','backup','craft','tasks','paw'].includes(state.route)||
        (state.route==='brush'&&['common','elite'].includes(refView.brushTab))))return '';
    const off=disabled(!canEdit());
    return `<section class="plan-strip" aria-label="所有账号与存档共享的日常方案"><div class="plan-list">
      ${book.items.map(({id,name})=>`<div class="plan-tab ${book.active===id?'current':''}">
        <button data-plan-switch="${id}" title="${esc(name)}" aria-pressed="${book.active===id}" ${off}>${icon('calendar',16)}<span>${esc(name)}</span></button>
        <button data-plan-op="rename" data-id="${id}" aria-label="重命名 ${esc(name)}" title="重命名" ${off}>${icon('pencil',13)}</button>
        ${book.items.length>1?`<button data-plan-op="delete" data-id="${id}" aria-label="删除 ${esc(name)}" title="删除方案" ${off}>${icon('trash',14)}</button>`:''}
      </div>`).join('')}
      </div><button data-plan-op="create" data-id="${book.active}" aria-label="新建方案" title="新建或复制方案" ${off}>${icon('plus',19)}</button>
      <button type="button" data-plan-op="share" data-id="${book.active}" aria-label="分享或导入方案" title="复制分享码 / 导入方案" ${off}>分享</button>
      <span data-save-state aria-live="polite">${saveState()}</span></section>`;
  }
  function showSave(){
    const el=$('[data-save-state]');if(el)el.innerHTML=saveState();
  }
  function scheduleSave(){
    clearTimeout(auto.timer);
    if(canEdit()&&dirty()&&!auto.promise&&!auto.error)auto.timer=setTimeout(flushPlan,300);
  }
  async function saveLoop(){
    try{
      while(dirty()){
        if(!canEdit())throw Error('请核对当前存档后重试');
        const boot=runtime.boot, plan=[...desk.plan], changes=JSON.stringify(desk.edits);
        const next=await apiJson('/api/plan',{method:'PUT',body:{plan,changes:JSON.parse(changes),revision:boot.daily_revision,event_periods:boot.event_periods||{},preserve_saved_plan:true}});
        const sameKeys=(a,b)=>JSON.stringify([...a].sort())===JSON.stringify([...b].sort());
        const projected=dailyPlan(next).filter(findTask),trial='RUN_REBIRTH_TRIAL',trialEdit=JSON.parse(changes)[trial];
        // A previously unconfigured trial may become eligible for auto-selection
        // when its draft is saved. Accept only that exact projection change.
        const trialActivated=!!(trialEdit&&(trialEdit.mode==='claim_only'||trialEdit.target_layer)&&
          !plan.includes(trial)&&projected.includes(trial)&&
          sameKeys(projected.filter(k=>k!==trial),plan)&&
          boot.event_periods?.[trial]&&boot.event_periods[trial]===next.event_periods?.[trial]);
        if(boot!==runtime.boot||scopeId(next)!==scopeId(boot)||!next.daily_revision||
          next.plan_tabs?.active!==boot.plan_tabs?.active||(!sameKeys(projected,plan)&&!trialActivated)){
          desk.uncertain=true;throw Error('方案状态已变化，请刷新核对');
        }
        // Edits made during the request (including reverting to the old value) must survive.
        const pending=new Map();
        if(changes!==JSON.stringify(desk.edits)){
          for(const key of Object.keys({...JSON.parse(changes),...desk.edits}))pending.set(key,values(findTask(key)));
        }
        // Preserve explicit checkbox edits made while the previous save was
        // in flight; use the returned projection order for everything else.
        const sent=new Set(plan),now=new Set(desk.plan);
        desk.plan=new Set(dailyPlan(next).filter(k=>findTask(k)&&(!sent.has(k)||now.has(k))));
        for(const k of now)if(!sent.has(k))desk.plan.add(k);
        runtime.boot=next;
        desk.edits={};
        for(const [key,v] of pending)putEdit(findTask(key),v);
        desk.warning='';
        if(trialActivated)renderApp(true);
      }
      return true;
    }catch(e){
      if(e.status===409)desk.uncertain=true;
      desk.warning=auto.error=shortError(e);
      showToast(auto.error);
      return false;
    }
  }
  function flushPlan(){
    clearTimeout(auto.timer);
    if(auto.promise)return auto.promise;
    if(!dirty())return Promise.resolve(!desk.uncertain);
    auto.error='';
    auto.promise=saveLoop().finally(()=>{auto.promise=null;showSave();});
    showSave();
    return auto.promise;
  }

  function shareDialog(m,host){
    host.innerHTML='<dialog class="lx-modal dy-dialog plan-dialog plan-share-dialog" aria-label="分享或导入方案"><form>'
      +'<div class="lx-modal-head"><h2>分享 / 导入方案</h2><button type="button" class="lx-icon-btn" data-modal-close aria-label="关闭">×</button></div>'
      +'<div class="lx-modal-body"><section class="plan-share-part"><h3>分享当前方案</h3><p>分享码仅包含可携带的任务勾选与设置，不包含账号、存档、原方案名及本机专用数据。</p>'
      +'<label for="lyShareOut">当前方案分享码</label><textarea id="lyShareOut" data-share-out readonly rows="3" placeholder="正在生成分享码…"></textarea>'
      +'<button type="button" class="lx-btn outline sm" data-share-copy disabled>复制分享码</button><p data-share-note aria-live="polite"></p></section>'
      +'<section class="plan-share-part"><h3>导入其他方案</h3><label for="lyShareIn">粘贴分享码</label><textarea id="lyShareIn" data-share-in rows="3" maxlength="48000" placeholder="LANYUE1.…"></textarea>'
      +'<label for="lyShareName">新方案名称（可不填）</label><input id="lyShareName" data-plan-name maxlength="20" placeholder="导入方案">'
      +'<p>导入会新建并切换到独立方案，同名自动加序号，不覆盖已保存方案。需本机配置的项目导入后不会自动勾选。</p></section><div class="dy-error" role="alert"></div></div>'
      +'<div class="lx-modal-foot"><button type="button" class="lx-btn outline sm" data-modal-close>关闭</button><button class="lx-btn primary sm" data-share-import>导入并新建</button></div></form></dialog>';
    const dialog=$('dialog',host),out=$('[data-share-out]',dialog),copy=$('[data-share-copy]',dialog),note=$('[data-share-note]',dialog),err=$('[role=alert]',dialog);
    const reviewNames=keys=>(keys||[]).map(k=>findTask(k)?.label||k).join('、');
    dialog.oncancel=e=>{if(auto.waiting)e.preventDefault();else state.modal=null;};
    dialog.showModal();
    let loaded=false;
    async function prepare(){
      if(auto.waiting||loaded)return;
      auto.waiting=true;err.textContent='';
      try{
        if(!await flushPlan())throw Error(auto.error||'无法保存，请先刷新方案');
        const reply=await apiJson('/api/plan-tabs',{method:'PUT',body:{action:'export',id:m.id,revision:runtime.boot.daily_revision}});
        if(typeof reply.code!=='string'||!reply.code.startsWith('LANYUE1.'))throw Error('未生成有效分享码');
        if(state.modal!==m)return;
        out.value=reply.code;loaded=true;copy.disabled=false;
        note.textContent=reply.review?.length?'以下本机专用设置不分享，导入后请重新核对：'+reviewNames(reply.review):'已生成 '+reply.count+' 个已选任务的分享码。';
      }catch(e){err.textContent=shortError(e);out.placeholder='分享码生成失败；请关闭后刷新重试';}
      finally{auto.waiting=false;}
    }
    copy.onclick=async()=>{
      if(!loaded||!out.value)return;
      let done=false;
      try{if(navigator.clipboard?.writeText){await navigator.clipboard.writeText(out.value);done=true;}}catch(_){}
      if(!done){try{out.focus();out.select();out.setSelectionRange(0,out.value.length);done=document.execCommand('copy');}catch(_){}}
      showToast(done?'已复制分享码':'已选中分享码，请长按或使用系统复制');
    };
    $('form',dialog).onsubmit=async e=>{
      e.preventDefault();
      if(auto.waiting||!canEdit())return;
      const code=$('[data-share-in]',dialog).value.trim(), name=$('[data-plan-name]',dialog).value.trim();
      if(!code){err.textContent='请粘贴完整分享码';return;}
      auto.waiting=true;dialog.inert=true;const app=$('.lx-app');app.inert=true;
      try{
        if(!await flushPlan())throw Error(auto.error||'无法保存，请先刷新方案');
        desk.busy=true;
        const reply=await apiJson('/api/plan-tabs',{method:'PUT',body:{action:'import',code,name,revision:runtime.boot.daily_revision}});
        if(!reply.plan_tabs||scopeId(reply)!==scopeId(runtime.boot)||!reply.plan_import||reply.plan_tabs.active!==reply.plan_import.id)throw Error('请刷新核对导入结果，勿重复提交');
        const receipt=reply.plan_import;
        adoptBootstrap(reply);state.modal=null;desk.busy=false;renderApp();
        showToast('已新建并切换至「'+receipt.name+'」'+(receipt.review?.length?'，本机专用项目请重新设置':''));
      }catch(e){
        if(e.status===409||!e.status||e.status>=500){desk.uncertain=true;auto.error='方案状态待核对，请刷新';showSave();}
        err.textContent=shortError(e);
      }finally{dialog.inert=false;app.inert=false;desk.busy=false;auto.waiting=false;}
    };
    void prepare();
  }
  function schemeDialog(m,host){
    if(m.op==='share'){shareDialog(m,host);return;}
    const del=m.op==='delete',add=m.op==='create', title=del?'删除方案':add?'新建方案':'重命名方案';
    host.innerHTML=`<dialog class="lx-modal dy-dialog plan-dialog" aria-label="${title}"><form>
      <div class="lx-modal-head"><h2>${title}</h2><button type="button" class="lx-icon-btn" data-modal-close aria-label="关闭">×</button></div>
      <div class="lx-modal-body">${del?`删除「${esc(m.name)}」及其勾选和任务设置？此操作不可撤销。`:
      `<label>方案名称<input data-plan-name required maxlength="20" value="${esc(add?'':m.name)}" placeholder="例如：平日、周末"></label>
      ${add?'<label class="v-check"><input type="checkbox" data-plan-copy>复制当前方案的勾选和任务设置</label>':''}`}
      <div class="dy-error" role="alert"></div></div>
      <div class="lx-modal-foot"><button type="button" class="lx-btn outline sm" data-modal-close>取消</button><button class="lx-btn primary sm" data-plan-submit>${del?'确认删除':add?'创建并切换':'确定'}</button></div>
      </form></dialog>`;
    $('form',host).onsubmit=e=>{
      e.preventDefault();
      const name=$('[data-plan-name]',host)?.value.trim()||'';
      if(!del&&!name){$('[role=alert]',host).textContent='请输入方案名称';return;}
      void editPlan($('[data-plan-copy]',host)?.checked?'copy':m.op,m.id,name);
    };
    const dialog=$('dialog',host);
    dialog.oncancel=e=>{if(auto.waiting)e.preventDefault();else state.modal=null;};
    dialog.showModal();
    if(del)$('form .lx-modal-foot [data-modal-close]',host).focus();
    else $('[data-plan-name]',host).select();
  }
  async function editPlan(action,id,name=''){
    if(auto.waiting||!canEdit())return;
    auto.waiting=true;
    const dialog=$('.plan-dialog');
    if(dialog)dialog.inert=true;
    const list=$('.lx-app');list.inert=true;
    try{
      if(!await flushPlan()){
        if(dialog)$('[role=alert]',dialog).textContent=auto.error||'无法保存，请先刷新方案';
        return;
      }
      desk.busy=true;
      const b=await apiJson('/api/plan-tabs',{method:'PUT',body:{action,id,name,revision:runtime.boot.daily_revision}});
      if(!b.plan_tabs||scopeId(b)!==scopeId(runtime.boot))throw Error('请刷新后核对方案');
      adoptBootstrap(b);state.modal=null;
      desk.busy=false;renderApp();
    }catch(e){
      if(e.status===409||!e.status||e.status>=500){
        desk.uncertain=true;auto.error='方案状态待核对，请刷新';showSave();
      }
      if(dialog)$('[role=alert]',dialog).textContent=shortError(e);
      else showToast(shortError(e));
    }finally{
      if(dialog)dialog.inert=false;
      list.inert=false;desk.busy=false;auto.waiting=false;
    }
  }

  const trail=[];
  const scrollAreas=['.lx-nav','.lx-main','.v-body','.lx-daily-body','.rt','.plan-list'];
  function rememberPage(){
    const prev={route:state.route,hash:location.hash,group:desk.group,query:desk.query,filter:state.taskFilter,tab:state.dailyTab,
      tool:extra.tool,search:extra.filter,sub:{...gameSub},brush:refView.brushTab,label:currentRef()?.label||'上一级',
      scroll:scrollAreas.map(s=>$(s)?.scrollTop||0),left:$('.plan-list')?.scrollLeft||0};
    trail.push(prev);
    queueMicrotask(()=>{
      if(trail.at(-1)===prev&&prev.route===state.route&&prev.tool===extra.tool&&prev.brush===refView.brushTab&&prev.query===desk.query)trail.pop();
      if(trail.length>30)trail.shift();
    });
  }
  function backControl(){
    const name=trail.at(-1)?.label||(state.route==='tools'&&gameSub.tools!=='home'?'游戏工具':'')||(['inspect','release','wish','fairy','bag','craft','tasks','paw'].includes(state.route)?'游戏与配置':'');
    return !name?'':`<button class="lx-top-tool plan-back" data-go-back title="返回${esc(name)}">${icon('arrowRight',15)}返回</button>`;
  }
  function backPage(){
    if(desk.busy||auth.busy||auth.pending)return;
    foldNav=false;
    if(!trail.length&&state.route==='tools'){gameSub.tools='home';renderApp(false);return;}
    const p=trail.pop();
    state.route=p?.route||'settings';
    if(p){
      desk.group=p.group;desk.query=p.query;state.taskFilter=p.filter;state.dailyTab=p.tab;
      extra.tool=p.tool;extra.filter=p.search;Object.assign(gameSub,p.sub);refView.brushTab=p.brush;
    }
    history.replaceState(null,'',p?.hash||'#/'+state.route);renderApp(false);
    if(p&&$('.plan-list'))$('.plan-list').scrollLeft=p.left;
    if(p)scrollAreas.forEach((sel,i)=>{const el=$(sel);if(el)el.scrollTop=p.scroll[i];});
  }


  function renderTopbar() {
    const nav=currentRef();
    const extraCrumb={wish:['更多功能','许愿池奖励表'],fairy:['趣味活动','幻兽派遣表'],paw:['趣味活动','灵宠与幻兽'],bag:['游戏工具','背包/仓库'],craft:['新手任务','炼丹与养成'],tasks:['基本功能','任务管理'],inspect:['功能','数据核对'],release:['功能','版本动态'],logs:['功能','运行记录'],legacy:['基本功能','全部任务'],account:['设置','账号与存档'],petOverview:['角色养成','灵宠一览'],gearAdvance:['角色养成','一键打造'],heartOverview:['角色养成','心法'],magicWeapon:['角色养成','法宝'],stove:['角色养成','炼丹炉']}[state.route];
    const part=nav&&pageChildren(nav.id).find(([key])=>key===(nav.id==='brush'?refView.brushTab:nav.id==='pvp'?state.route:gameSub[nav.id]));
    const owner=NAV_TREE.find(n=>n.children&&navBranchActive(n)),activeLeaf=owner&&leaves(owner).find(navLeafActive);
    const page=activeLeaf?{group:owner.label,label:activeLeaf.label}:branches.get(state.route)?{group:'玩法',label:branches.get(state.route).label}:part?{group:nav.label,label:part[1]}:nav?{group:nav.group,label:nav.label}:{group:extraCrumb?.[0]||'账号',label:extraCrumb?.[1]||'账号与登录'};
    const profile = activeProfile();
    const pillClass = runtime.phase === 'error' ? 'is-error' : runtime.phase === 'loading' ? 'is-loading' : '';
    const pillText = isConnected() ? (runtime.boot.real_only ? `真实模式${profile ? ' · '+(playSession().enabled?playLabel():'已载入账号') : ' · 等待登录'}` : '演示模式 · 未启用真实登录') : runtime.phase === 'error' ? '本机服务未连接' : '正在连接本机服务';
    const accountText = isConnected() && runtime.boot.real_only ? (profile ? (playSession().enabled&&!playReady()?playLabel()+' · ':'')+(profile.note || profile.label.replace(/\s*·\s*存档\s*\d+$/,'')) : '尚未载入账号') : runtime.phase === 'error' ? '连接已断开' : '账号读取中';
    const plans=planStrip();
    return `<header class="lx-topbar">${backControl()}
      ${plans||`
      <div class="lx-crumb"><span class="lx-crumb-parent">${page.group}</span><span class="lx-crumb-sep">/</span><strong>${esc(page.label)}</strong></div>
      <div class="lx-top-spacer"></div>`}
      ${logTrigger()}
      ${state.route==='legacy'
        ?`<button type="button" class="lx-top-tool" data-route="daily">${icon('calendar',14)}返回一键日常</button>`
        :`<button type="button" class="lx-top-tool" data-route="legacy" title="按分类查看全部任务，包含养成项目">${icon('list',14)}全部任务</button>`}
      ${!['legacy','daily','today'].includes(state.route)&&profile?`<button type="button" class="lx-btn primary sm" data-run-all title="直接执行「${esc(runtime.boot.plan_tabs?.items.find(x=>x.id===runtime.boot.plan_tabs.active)?.name||'默认方案')}」全部勾选项，可能消耗次数、灵魂或材料" ${disabled(!canRun()||!queueKeys().length)}>${icon('play',13)}执行方案 · ${queueKeys().length}</button>`:''}
      <span class="lx-preview-pill ${pillClass}"><i></i>${esc(pillText)}</span>

      ${themeButton()}
      <span class="lx-top-rule"></span>
      <button type="button" class="lx-top-account ${profile&&playReady() ? 'is-loaded' : ''}" data-play-session="${playSession().enabled?esc(playLabel()):''}" data-selected-save="${profile?esc(slotName(profile.slot)):''}" title="${profile&&playSession().enabled?esc(playSession().message||playLabel()):'选择游戏账号'}" data-quick-pick="accounts" aria-haspopup="dialog" aria-expanded="false" aria-label="选择游戏账号">
        <span class="lx-top-account-avatar">${icon('user', 15)}</span><strong>${esc(accountText)}</strong>${icon('chevronDown', 13)}
      </button>
    </header>`;
  }

  function pageHead(title, desc, actions = '') {
    return `<div class="lx-page-head ref-card-head"><span class="ref-card-icon">${icon('user',16)}</span><div><h1>${title}</h1>${desc ? `<p>${desc}</p>` : ''}</div>${actions ? `<div class="lx-page-head-actions">${actions}</div>` : ''}</div>`;
  }

  function softEmpty(iconName, title, text, btn = '') {
    return `<div class="lx-empty"><div class="lx-empty-icon">${icon(iconName, 22)}</div><strong>${title}</strong><p>${text}</p>${btn || ''}</div>`;
  }

  /* ── 账号与登录（真实本机 API） ─────────────────────────────────── */
  function slotName(index) { return `存档 ${Number(index) + 1}`; }

  function renderAuthNotice() {
    if (!auth.notice) return '';
    const tone = auth.notice.tone === 'success' ? 'success' : auth.notice.tone === 'error' ? 'error' : 'info';
    return `<div class="lx-auth-notice is-${tone}" role="${tone === 'error' ? 'alert' : 'status'}">${icon(tone === 'success' ? 'checkCircle' : tone === 'error' ? 'info' : 'info', 16)}<span>${esc(auth.notice.text)}</span></div>`;
  }

  function renderPasswordPane(canLogin) {
    const locked = !canLogin || auth.busy;
    if (auth.pending) {
      const image = `/api/accounts/password/captcha?challenge=${encodeURIComponent(auth.pending.challenge)}&v=${auth.captchaRevision}`;
      return `<form class="lx-auth-form" data-auth-form="password" autocomplete="off" novalidate>
        <div class="lx-captcha-panel">
          <div class="lx-captcha-copy"><span class="lx-badge blue">需要验证码</span><strong>输入图片中的字符</strong><p>4399 要求完成图片验证。原登录会话还在本机内存中；验证通过后才会保存账号。</p></div>
          <img class="lx-captcha-image" src="${image}" width="132" height="48" alt="4399 图片验证码，看不清可取消后重试">
        </div>
        <div class="lx-field"><label for="lxCaptcha">图片验证码</label><div class="lx-auth-input-row"><input class="lx-input lg" id="lxCaptcha" name="lx-captcha-answer" type="text" inputmode="text" maxlength="32" autocomplete="off" spellcheck="false" placeholder="输入上方图片中的字符" ${auth.busy ? 'disabled' : ''}><button type="submit" class="lx-btn primary lg" ${auth.busy ? 'disabled' : ''}>${auth.busy ? '验证中…' : '验证并登录'}</button></div></div>
        <div class="lx-auth-captcha-foot"><span>${icon('clock', 14)}验证码 3 分钟内有效；未通过会换一张新图片。</span><button type="button" class="lx-btn outline sm" data-auth-cancel ${auth.busy ? 'disabled' : ''}>取消本次登录</button></div>
      </form>`;
    }
    const disabled = locked ? 'disabled' : '';
    return `<form class="lx-auth-form" data-auth-form="password" autocomplete="off" novalidate>
      <div class="lx-auth-fields">
        <div class="lx-field"><label for="lxLoginUser">4399 账号</label><input class="lx-input lg" id="lxLoginUser" name="lx-4399-account" type="text" maxlength="128" autocomplete="off" autocapitalize="none" spellcheck="false" placeholder="账号或用户名" ${disabled}></div>
        <div class="lx-field"><label for="lxLoginPassword">密码</label><div class="lx-auth-input-row"><input class="lx-input lg lx-secret-input" id="lxLoginPassword" name="lx-4399-password" type="password" maxlength="512" autocomplete="new-password" spellcheck="false" placeholder="仅用于本次登录，不在页面保存" ${disabled}><button type="button" class="lx-input-reveal" data-auth-eye="lxLoginPassword" aria-label="显示或隐藏密码" aria-pressed="false" ${disabled}>${icon('eye', 17)}</button></div></div>
        <div class="lx-field"><label for="lxLoginSlot">保存到本机存档位</label><select class="lx-select lg lx-auth-slot" id="lxLoginSlot" name="lx-4399-slot" ${disabled}>${Array.from({ length: 8 }, (_, i) => `<option value="${i}">${slotName(i)}</option>`).join('')}</select><small class="lx-field-hint">只预选账号的默认存档位，不创建角色，也不进入游戏。</small></div>
      </div>
      <button type="submit" class="lx-btn primary lg lx-auth-submit" ${disabled}>${auth.busy ? '正在验证账号…' : '登录并保存账号'}</button>
      <div class="lx-auth-safe">${icon('lock', 14)}<span>密码只送交本机服务用于本次登录，输入框随后清空；不写日志、不存浏览器，也不自动执行任何任务。</span></div>
    </form>`;
  }

  function renderCookiePane(canLogin) {
    const disabled = !canLogin || auth.busy ? 'disabled' : '';
    return `<form class="lx-auth-form" data-auth-form="cookie" autocomplete="off" novalidate>
      <p class="lx-auth-tab-desc">账密登录需要图片验证码时的备用方式：粘贴已登录会话的完整 Cookie 串。先由本机服务向官方验证，成功后才保存到账号库。</p>
      <div class="lx-field"><label for="lxCookieInput">Cookie 整串</label><div class="lx-auth-input-row"><input class="lx-input lg lx-secret-input" id="lxCookieInput" name="lx-session-cookie" type="password" maxlength="16384" autocomplete="off" autocapitalize="none" spellcheck="false" placeholder="在此粘贴整条 Cookie 会话" ${disabled}><button type="button" class="lx-input-reveal" data-auth-eye="lxCookieInput" aria-label="显示或隐藏 Cookie" aria-pressed="false" ${disabled}>${icon('eye', 17)}</button></div></div>
      <div class="lx-field lx-cookie-slot"><label for="lxCookieSlot">保存到本机存档位</label><select class="lx-select lg lx-auth-slot" id="lxCookieSlot" name="lx-cookie-slot" ${disabled}>${Array.from({ length: 8 }, (_, i) => `<option value="${i}">${slotName(i)}</option>`).join('')}</select><small class="lx-field-hint">仅记录默认选择；不会创建角色，也不会切换当前账号，直到验证成功。</small></div>
      <button type="submit" class="lx-btn primary lg lx-auth-submit" ${disabled}>${auth.busy ? '正在验证会话…' : '验证并保存会话'}</button>
      <div class="lx-auth-safe">${icon('lock', 14)}<span>整串 Cookie 属于登录凭据：提交后输入框立即清空，不写日志、不存浏览器；无效会话不会覆盖当前账号。</span></div>
    </form>`;
  }

  function renderSavedAccounts(accounts, profile, canLogin) {
    if (!isConnected()) {
      return softEmpty(runtime.phase === 'error' ? 'info' : 'clock', runtime.phase === 'error' ? '本机服务未连接' : '正在读取账号库…', runtime.phase === 'error' ? esc(runtime.error) : '正在从本机工作台读取已保存的脱敏账号列表。');
    }
    if (!runtime.boot.real_only) return softEmpty('monitor', '演示模式不启用真实登录', '请从已有的懒月工作台桌面程序进入；独立真实产品才开放账号库与 4399 登录。');
    if (!accounts) return softEmpty('lock', '账号库暂不可读', '本机服务没有返回账号库；请刷新账号库后重试。');
    if (!accounts.profiles.length) {
      const reason = accounts.available === true ? '' : (typeof accounts.reason === 'string' && accounts.reason.trim() ? accounts.reason.trim() : '尚未保存本机账号。');
      return softEmpty('user', '还没有已保存的账号', `${esc(reason)} 请添加账号。`);
    }
    const locked = auth.busy || !!auth.pending;
    return `<div class="lx-profile-list">${accounts.profiles.map(item => {
      const active = item.active === true;
      const disabled = (active&&playReady()) || locked;
      return `<div class="home-person"><button type="button" class="lx-profile ${active ? 'is-active' : ''}" data-auth-profile="${esc(item.id)}" ${disabled ? 'disabled' : ''}>
        <span class="lx-profile-avatar">${icon(active ? 'checkCircle' : 'user', 18)}</span>
        <span class="lx-profile-copy"><strong>${esc(item.note||item.label)}</strong><small>${item.note?esc(item.label):'未设置备注'}</small></span>
        <span class="lx-badge ${active?'green':'blue'}">${active?(playReady()?'当前':'载入'):'选择'}</span>
      </button><button type="button" class="home-edit" data-note-edit="${esc(item.id)}" title="编辑备注" aria-label="编辑备注" ${locked?'disabled':''}>${icon('pencil',15)}备注</button></div>`;
    }).join('')}</div>`;
  }

  function editAccountNote(id){
    const item=accountLibrary()?.profiles.find(x=>x.id===id);
    if(!item||auth.busy||auth.pending)return;
    const dialog=document.createElement('dialog');
    dialog.className='home-note';
    dialog.setAttribute('aria-label','账号备注');
    dialog.innerHTML=`<form><h2>账号备注</h2><p>${esc(item.label)}</p>
      <input class="lx-input" maxlength="24" aria-label="备注名称" placeholder="例如：主号、沙僧" autocomplete="off">
      <small>仅保存在本机，留空保存可删除备注。</small>
      <div role="alert"></div><footer><button type="button" class="lx-btn outline">取消</button><button type="submit" class="lx-btn primary">保存</button></footer></form>`;
    const input=dialog.querySelector('input'),save=dialog.querySelector('[type=submit]');
    input.value=item.note||'';
    dialog.querySelector('[type=button]').onclick=()=>dialog.close();
    dialog.onclose=()=>dialog.remove();
    dialog.querySelector('form').onsubmit=async e=>{
      e.preventDefault();e.stopPropagation();if(save.disabled)return;
      save.disabled=true;
      try{
        const data=await apiJson('/api/accounts/note',{method:'POST',body:{id,note:input.value.trim()}});
        const row=accountLibrary()?.profiles.find(p=>p.id===id);
        if(row)row.note=data.note;
        dialog.close();renderApp();showToast(data.note?'已保存备注':'已清除备注');
      }catch(err){dialog.querySelector('[role=alert]').textContent=shortError(err);save.disabled=false;}
    };
    document.body.append(dialog);dialog.showModal();input.select();
  }

  // 账号选择与存档选择分开；浮层不替换当前工作区。
  const qp={kind:'',slot:null,reading:false,seq:0,owner:''};
  const mobileQuickPick=()=>!!$('.lx-app.mobile-shell');
  // Android has a single visible account/save trigger. Desktop maintains
  // its original independent sidebar and top-bar buttons.
  const pickTrigger=kind=>mobileQuickPick()?$('.mobile-shell .lx-top-account'):$('[data-quick-pick="'+kind+'"]');
  function closePick(focus=false){
    const trigger=qp.kind&&pickTrigger(qp.kind);
    if(trigger){trigger.setAttribute('aria-expanded','false');if(focus)trigger.focus({preventScroll:true});}
    qp.kind='';qp.slot=null;qp.seq++;qp.reading=false;
    $('#quickPick')?.remove();
  }
  function placePick(){
    const el=$('#quickPick'),b=pickTrigger(qp.kind);
    if(!el||!b)return;
    const r=b.getBoundingClientRect(),up=qp.kind==='saves';
    el.style.maxHeight=Math.max(100,up?r.top-18:innerHeight-r.bottom-18)+'px';
    el.style.left=Math.min(innerWidth-el.offsetWidth-9,Math.max(9,up?r.left:r.right-el.offsetWidth))+'px';
    el.style.top=(up?r.top-8-el.offsetHeight:r.bottom+8)+'px';
  }
  const pickLocked=()=>rebirthVoteRunning()||auth.busy||auth.pending||desk.busy||auto.promise||dirty()||native.pending||native.view?.busy||runtime.boot?.active_run||queryBusy()||farmRunning()||stationBusy()||activeQuote()||boatExecRunning();
  function showPick(){
    if(!qp.kind)return;
    if(qp.owner!==(activeProfile()?.id||'')){closePick();return;}
    let el=$('#quickPick');
    if(!el){
      el=document.createElement('section');el.id='quickPick';el.setAttribute('role','dialog');
      document.body.append(el);
    }
    const accounts=qp.kind==='accounts',p=activeProfile(),list=accountLibrary()?.profiles||[],mobile=mobileQuickPick();
    const title=accounts?'游戏账号 · '+list.length:mobile?'快捷切换存档':'选择游戏存档 · 共 8 个位置';
    el.setAttribute('aria-label',title);
    const off=!!pickLocked(),lock=disabled(off),snap=auth.saves;
    let body='';
    if(accounts){
      body=`<button data-qp-add class="qp-add" ${lock}>${icon('plus',17)}添加游戏账号</button>`;
      body+=list.map(x=>{
        const label=String(x.label||'').replace(/\s*·\s*存档\s*\d+$/,'');
        return `<div class="qp-person"><button class="qp-row ${x.active?'qp-on':''}" data-qp-profile="${esc(x.id)}" ${disabled(off||(x.active&&playReady()))}>
          <i>${x.note?esc(Array.from(x.note)[0]):icon('user',18)}</i><span><b>${esc(x.note||label)}</b><small>${esc(x.note?label+' · ':'')}${slotName(x.slot)}</small></span>${x.active?(playReady()?icon('check',16):'载入'):''}</button>
          <button class="qp-edit" data-qp-note="${esc(x.id)}" aria-label="编辑账号备注" title="编辑备注" ${lock}>${icon('pencil',15)}</button></div>`;
      }).join('');
    }else if(!p){
      body='<button class="qp-add" data-qp-accounts>请先选择游戏账号</button>';
    }else if(!playReady())body=`<p>${esc(playSession().message||'尚未载入游戏会话。')}</p><button data-qp-load class="qp-add" ${lock}>${icon('refresh',17)}${playLabel()==='重新载入'?'重新载入当前账号':'载入当前账号'}</button>`;
    else if(qp.reading)body='<p role="status">正在读取当前账号的存档…</p>';
    else if(qp.slot!==null){
      body=`<div class="qp-create"><b>${slotName(qp.slot)} · 创建角色</b>
      <select aria-label="选择角色" class="lx-select" data-qp-role>${options(['孙悟空','唐三藏','小龙女','二郎神','猪八戒','沙悟净','小白龙','瑶瑶'].map((n,i)=>[2001+i,n]),2001)}</select>
      <small>创建将写入游戏存档，并切换到新角色。</small>
      <div><button data-qp-back class="lx-btn outline sm">返回</button><button data-qp-create class="lx-btn primary sm" ${lock}>核对并创建</button></div></div>`;
    }else if(!snap)body=`<p>${esc(auth.savesError||'暂未读取，请点击右上角刷新。')}</p>`;
    else body=Array.from({length:8},(_,index)=>index).filter(index=>!mobile||snap.slots.some(row=>row.index===index&&row.status===1)).map(index=>{
      const row=snap.slots.find(x=>x.index===index),filled=row?.status===1,empty=row?.status===0,current=filled&&index===snap.active_slot;
      const names=[row?.p1?.name,row?.p2?.name].filter(Boolean).join(' / ');
      const info=[row?.p1,row?.p2].map((v,i)=>Number.isFinite(v?.level)?(i+1)+'P Lv.'+v.level:'').filter(Boolean).join(' · ');
      const name=filled?names||'已有角色':empty?'无存档':row?.status===3?'已冻结':'未确认';
      return `<button class="qp-row ${current?'qp-on':''} ${filled?'':'qp-empty'}" ${empty?'data-qp-new':'data-qp-slot'}="${index}" ${disabled(off||current||(!filled&&!empty))}>
        <span><b>${slotName(index)} · ${esc(name)}</b>${filled&&info?'<small>'+esc(info)+'</small>':''}</span>
        ${current?icon('check',16):empty?icon('plus',17):!filled?icon('lock',14):''}</button>`;
    }).join('')||(mobile?'<p>当前账号没有已读取的角色存档，请刷新或前往账号与存档管理。</p>':'');
    el.innerHTML=`<header>${title}<button data-qp-refresh aria-label="刷新列表" title="刷新列表" ${disabled(off||qp.reading||(!accounts&&!p))}>${icon('refresh',15)}</button></header>
      <div class="qp-list">${body}</div>${off?'<small class="qp-wait">操作进行中或方案尚未保存，请稍后再切换。</small>':''}
      ${mobile&&!accounts&&p?`<button class="qp-manage" data-qp-accounts ${lock}>切换游戏账号 ${icon('chevronRight',13)}</button>`:''}
      <button class="qp-manage" data-qp-manage ${lock}>账号与存档管理 ${icon('chevronRight',13)}</button>`;
    pickTrigger(qp.kind)?.setAttribute('aria-expanded','true');
    placePick();
  }
  async function openPick(kind,refresh=false){
    if(qp.kind===kind&&!refresh){closePick();return;}
    closePick();qp.kind=kind;qp.owner=activeProfile()?.id||'';
    const seq=qp.seq;
    if(kind==='saves'&&qp.owner&&playReady()&&!pickLocked()&&refresh){
      qp.reading=true;showPick();
      try{
        const data=await apiJson('/api/accounts/saves');
        if(seq!==qp.seq||activeProfile()?.id!==qp.owner)return;
        if(!validSavesSnapshot(data)||data.active_slot!==activeProfile().slot)throw Error('当前存档已变化，请刷新账号库。');
        auth.saves=data;auth.savesError='';
        const current=data.slots.find(r=>r.index===data.active_slot&&r.status===1);
        const names=[current?.p1?.name,current?.p2?.name].filter(Boolean).join(' / ');
        const title=$('.lx-save-card strong');
        if(title)title.textContent=slotName(data.active_slot)+(names?' · '+names:'');
      }catch(e){if(seq===qp.seq){auth.saves=null;auth.savesError=shortError(e)}}
      finally{if(seq===qp.seq){qp.reading=false;showPick()}}
    }else showPick();
  }
  async function pickAction(b){
    const d=b.dataset;
    if('qpAccounts' in d)return openPick('accounts');
    if('qpBack' in d){qp.slot=null;showPick();return;}
    if(pickLocked()){showToast('请等待当前操作和方案保存完成');return;}
    if('qpLoad' in d){closePick();await loadSavedSession();return;}
    if('qpRefresh' in d){
      if(qp.kind==='saves'&&!playReady()){closePick();await loadSavedSession();return;}
      if(qp.kind==='saves'){qp.slot=null;return openPick('saves',true)}
      await refreshAccountLibrary();showPick();return;
    }
    if('qpAdd' in d||'qpManage' in d){
      closePick();auth.adding='qpAdd' in d;goNavLeaf('account');return;
    }
    if(d.qpNote){closePick();editAccountNote(d.qpNote);return;}
    if(d.qpNew!=null){qp.slot=Number(d.qpNew);showPick();return;}
    if('qpCreate' in d){
      const slot=qp.slot,sel=$('[data-qp-role]'),role=Number(sel.value);
      if(!await window.lyAsk(activeProfile().label+' · '+slotName(slot)+'\n确认在游戏中创建「'+sel.selectedOptions[0].text+'」并切换到该存档？这是真实写入。'))return;
      closePick();auth.busy=true;auth.saves=null;renderApp();
      try{
        const r=await apiJson('/api/accounts/saves/create',{method:'POST',body:{slot,role,confirm_create:true}});
        if(!r.created||!validSavesSnapshot(r.saves)||r.saves.active_slot!==slot)throw Error('创建结果未确认，请刷新核对');
        adoptBootstrap(r.workbench);auth.saves=r.saves;showToast('已创建并切换到'+slotName(slot));
      }catch(e){showToast(shortError(e)+'，未重试，请刷新核对');}
      finally{auth.busy=false;renderApp();}
      return;
    }
    closePick();
    if(d.qpProfile)await switchSavedAccount(d.qpProfile);
    else if(d.qpSlot!=null)await chooseRoleSave(Number(d.qpSlot));
    if(auth.notice)showToast(auth.notice.tone==='error'?auth.notice.text:'已切换至 '+(activeProfile()?.note||'当前账号')+' · '+slotName(activeProfile()?.slot));
  }
  document.addEventListener('click',e=>{
    const toggle=e.target.closest('[data-quick-pick]');
    if(toggle){e.stopPropagation();closeThemeMenu();void openPick(toggle.dataset.quickPick);return;}
    if(!qp.kind)return;
    if(e.target.closest('#quickPick')){
      e.stopPropagation();const b=e.target.closest('button');if(b&&!b.disabled)void pickAction(b);
    }else closePick();
  },true);
  document.addEventListener('keydown',e=>{if(qp.kind&&e.key==='Escape'){e.stopPropagation();closePick(true);}},true);
  window.addEventListener('resize',placePick);
  window.addEventListener('hashchange',()=>closePick());


  function roleMemberText(member) {
    if (!member || typeof member !== 'object') return '';
    const level = Number.isFinite(member.level) ? ` · Lv.${member.level}` : '';
    return `${String(member.name || '')}${level}`;
  }

  function renderRoleSaves(profile, canLogin) {
    if (!isConnected() || !runtime.boot.real_only) return softEmpty('folder', '存档槽待账号库就绪', '真实模式登录账号后，可在这里读取服务器确认的八个存档槽摘要。');
    if (!profile) return softEmpty('folder', '先登录或选择一个账号', '存档摘要属于当前账号。没有活动账号时，本页不会猜测或展示示例存档。');
    const locked = !canLogin || auth.busy || !!auth.pending;
    if(!playReady())return statusBar({state:'idle',title:'游戏会话',kind:'本机已保存',text:playSession().message||'尚未载入游戏会话。',stop:`<button class="lx-btn primary sm" data-auth-load ${disabled(locked)}>${icon('refresh',14)}载入当前账号</button>`});
    const readButton = `<button type="button" class="lx-btn ${auth.saves ? 'outline' : 'read'} sm" data-auth-read-saves ${locked ? 'disabled' : ''}>${icon('refresh', 14)}${auth.saves ? '重新读取' : '读取存档'}</button>`;
    let body = '';
    if (!auth.saves) {
      body = auth.savesBusy
        ? softEmpty('folder','正在读取存档摘要','读取服务器确认的槽位摘要，请稍候。')
        : softEmpty('folder','尚未读取存档', auth.savesError ? '本次读取未完成。' : '读取后可查看角色、等级和当前存档位。');
    } else {
      const occupied = auth.saves.slots.filter(row => row.status === 1).length;
      body = `<div class="lx-save-slot-head"><span>服务器存档摘要</span><span>已有角色 ${occupied} 槽 · 当前 ${slotName(auth.saves.active_slot)}</span></div><div class="lx-save-slot-list">${auth.saves.slots.slice().sort((a, b) => a.index - b.index).map(row => {
        const current = row.index === auth.saves.active_slot;
        let title = slotName(row.index);
        let detail = '';
        let badge = '';
        let action = '';
        if (row.status === 1) {
          const main = roleMemberText(row.p1);
          const sub = roleMemberText(row.p2);
          detail = main || sub ? `${main ? `主角色 ${main}` : ''}${main && sub ? ' · ' : ''}${sub ? `副角色 ${sub}` : ''}` : '服务器标记已有角色，但未返回角色摘要';
          if (current) { badge = '<span class="lx-badge green">当前槽位</span>'; }
          else { action = `<button type="button" class="lx-btn soft sm" data-auth-pick-save="${row.index}" ${locked ? 'disabled' : ''}>设为当前</button>`; }
        } else if (row.status === 0) { detail = '空槽 · 只查看，不创建角色'; badge = '<span class="lx-badge grey">空槽</span>'; }
        else if (row.status === 3) { detail = '冻结或特殊状态 · 不切换'; badge = '<span class="lx-badge grey">冻结</span>'; }
        else { detail = '状态未知 · 不切换'; badge = '<span class="lx-badge grey">未知</span>'; }
        return `<div class="lx-save-slot ${current ? 'is-current' : ''} ${row.status === 0 ? 'is-empty' : ''}"><span class="lx-save-slot-icon">${icon(row.status === 1 ? 'user' : row.status === 0 ? 'plus' : 'lock', 15)}</span><span class="lx-save-slot-copy"><strong>${title}</strong><small>${esc(detail)}</small></span>${badge}${action}</div>`;
      }).join('')}</div>`;
    }
    let bar;
    if (auth.savesBusy) {
      bar = statusBar({state:'running',title:'存档槽',kind:'真实存档查询',text:'正在处理当前存档。',note:'正在连接当前账号与存档，读取服务器槽位摘要…'});
    } else if (auth.savesError && !auth.saves) {
      bar = statusBar({state:'failed',title:'存档槽',kind:'真实存档查询',text:auth.savesError,stop:readButton});
    } else if (auth.saves) {
      bar = statusBar({state:'done',title:'存档槽',kind:'真实存档查询',text:'已读取当前账号的服务器存档槽位摘要。',stop:readButton});
    } else {
      bar = statusBar({state:'idle',title:'存档槽',kind:'真实存档查询',text:'读取当前存档后，可查看服务器确认的存档槽摘要。',stop:readButton});
    }
    return `${bar}${body}<p class="lx-auth-footnote">${icon('info', 13)}读取只查询槽位摘要；「设为当前」只修改本机账号库的默认槽位，不创建角色、不进入存档、不执行任务。</p>`;
  }

  function renderAccount() {
    if(farmRunning())return card('user','账号与存档',farmReceipt(),'',msg('刷图期间不能切换账号。')+stopFarm());
    const connected = isConnected();
    const real = connected && runtime.boot.real_only === true;
    const canLogin = real && !auth.busy && !auth.pending;
    const accounts = accountLibrary();
    const profile = activeProfile();
    const adding=!!auth.pending||auth.adding||!profile;
    const refresh = `<button type="button" class="lx-btn outline sm" data-auth-refresh ${auth.busy || auth.pending ? 'disabled' : ''}>${icon('refresh', 15)}刷新账号库</button>`;
    const tabs = `<div class="lx-auth-tabs"><div class="lx-tabs" role="tablist" aria-label="登录方式"><button type="button" role="tab" aria-selected="${auth.tab === 'password'}" class="lx-tab ${auth.tab === 'password' ? 'is-active' : ''}" data-auth-tab="password" ${auth.pending || auth.busy ? 'disabled' : ''}>${icon('lock', 14)}账密登录<span>最常用</span></button><button type="button" role="tab" aria-selected="${auth.tab === 'cookie'}" class="lx-tab ${auth.tab === 'cookie' ? 'is-active' : ''}" data-auth-tab="cookie" ${auth.pending || auth.busy ? 'disabled' : ''}>${icon('key', 14)}Cookie 登录<span>验证码备用</span></button></div><span class="lx-auth-official"><i></i>4399 官方登录通道</span></div>`;
    const files = accounts && Array.isArray(accounts.profiles) ? accounts.profiles.length : 0;
    return `<div class="lx-page lx-auth-page">
      ${pageHead('账号与存档','',refresh+(profile?btn('data-home-toggle',adding?'返回存档':'添加账号',adding?'folder':'plus','primary sm',auth.busy||auth.pending):''))}
      ${renderAuthNotice()}
      <div class="lx-auth-grid">
        ${adding?`<section class="lx-board lx-auth-login" aria-label="登录与添加账号">
          <div class="lx-board-title"><span class="lx-auth-mark">${icon('user', 19)}</span><div><h2>登录 / 添加账号</h2><p>登录 4399 账号或保存已有会话，成功后载入本机账号与默认存档位。</p></div></div>
          ${tabs}
          <div class="lx-auth-body">${!real && connected ? `<div class="lx-notice lx-mb14">${icon('info', 15)}<span>演示模式没有真实账号库，以下表单不会发送请求。</span></div>` : ''}${auth.tab === 'password' ? renderPasswordPane(real) : renderCookiePane(real)}</div>
        </section>`:''}
        <div class="lx-auth-side">
          <section class="lx-board lx-auth-library" aria-label="已保存账号">
            <div class="lx-board-title"><span class="lx-title-icon">${icon('layers', 17)}</span><h2>已保存账号</h2><span class="lx-title-tail"><span class="lx-badge ${files ? 'blue' : 'grey'}">${files} 个</span></span></div>
            <div class="lx-auth-library-body">${renderSavedAccounts(accounts, profile, canLogin)}</div>
          </section>
          ${adding?'':`<section class="lx-board lx-auth-saves" aria-label="当前账号存档槽">
            <div class="lx-board-title"><span class="lx-title-icon teal">${icon('layers', 17)}</span><h2>存档槽</h2><span class="lx-title-tail"><span class="lx-badge ${profile ? 'blue' : 'grey'}">${esc(profile?.note||profile?.label||'等待账号')}</span></span></div>
            <div class="lx-auth-library-body">${renderRoleSaves(profile, real && !auth.busy && !auth.pending)}</div>
          </section>`}
        </div>
      </div>
    </div>`;
  }

  /* ── 今日任务 ───────────────────────────────────────────────────── */
  // 方案全局共享；切换执行对象时重新读取已保存方案。
  const desk = { tasks: [], plan: new Set(), edits: {}, group: '', query: '', busy: false, stopPending: '', stopEpoch: 0,
    warning: '', timer: null, logQuery: '', logKind: 'all', uncertain: false };
  const disabled = yes => yes ? 'disabled' : '';
  const selected = yes => yes ? 'selected' : '';
  const checked = yes => yes ? 'checked' : '';
  const scopeId = b => b?.routine_scope?.active ? b.routine_scope.profile_id + ':' + b.routine_scope.slot : '';
  const findTask = key => desk.tasks.find(t => t.key === key);
  const dailyPlan = b => b.daily_plan ?? b.plan ?? [];
  const dirty = () => !!runtime.boot?.daily_revision && (Object.keys(desk.edits).length || JSON.stringify([...desk.plan]) !== JSON.stringify(dailyPlan(runtime.boot).filter(findTask)));

  function adoptDesk(b) {
    const keep=runtime.boot && scopeId(b)===scopeId(runtime.boot) && b.plan_tabs?.active===runtime.boot.plan_tabs?.active &&
      b.daily_revision && b.daily_revision===runtime.boot.daily_revision && dirty();
    if(!keep)auto.error='';
    clearTimeout(auto.timer);
    if(scopeId(b)!==scopeId(runtime.boot)) {trail.length=0;tb.map='';tb.stage='';tb.camp='0';}
    const allowed = new Set(b.engine?.real_tasks || []);
    desk.tasks = b.real_only && Array.isArray(b.catalog?.tasks) ? b.catalog.tasks.filter(t => allowed.has(t.key)) : [];
    const current=b.game_release?.windows?.RUN_CELEBRATION;
    if(current?.name && current.state==='open'){
      desk.tasks=desk.tasks.map(t=>t.key==='RUN_CELEBRATION'?{...t,label:current.name+' · 已完成任务与免费普通档领奖'}:t);
    }
    if(!keep){
      desk.plan = new Set(dailyPlan(b).filter(findTask));
      desk.edits = {};
    }else scheduleSave();
    desk.warning = desk.plan.size !== dailyPlan(b).length ? '方案包含当前不可用项，已保留原设置。' : '';
    desk.uncertain = false;
    if (!desk.tasks.some(t => taskGroup(t) === desk.group)) desk.group = '';
    clearTimeout(desk.timer);
    if(b.query?.operation?.status==='running')desk.timer=setTimeout(pollRun,900);
    else if (b.active_run || b.query?.status==='running'||b.farm?.status==='running'||boatExecRunning(b)||activeQuote(b)||rebirthVoteRunning(b)) desk.timer = setTimeout(pollRun, 1800);
    else desk.timer=setTimeout(pollVersion,60000);
  }
  const rebirthVoteRunning=(b=runtime.boot)=>b?.action?.action_id==="rebirth_vote"&&["running","submitting","verifying"].includes(b.action.status);
  const canEdit = () => !rebirthVoteRunning()&&isConnected() && runtime.boot?.daily_revision && scopeId(runtime.boot) &&
    activeProfile()?.id === runtime.boot.routine_scope.profile_id && activeProfile()?.slot === runtime.boot.routine_scope.slot && !runtime.boot.active_run && !queryBusy() && !farmRunning() &&
    !stationBusy() && !activeQuote() && !boatExecRunning() && !boatExecUi.busy && !desk.busy && !auth.busy && !auth.pending && !desk.uncertain;
  const DAILY_TABS=[{id:'all',label:'全部项目'},{id:'routine',label:'日常任务'},{id:'growth',label:'成长福利'},{id:'weekly',label:'周常副本'},{id:'limited',label:'限时活动'},{id:'queue',label:'执行清单'}];
  const growthTask=t=>t?.group_id==='growth-tasks';
  const dailyTabOf=t=>growthTask(t)?'growth':t?.key==='RUN_WISH_POOL_REWARD'?'routine':t?.group_id==='weekly'?'weekly':t?.group_id==='limited-events'?'limited':'routine';
  const dailyTab=()=>DAILY_TABS.some(x=>x.id===state.dailyTab)?state.dailyTab:'all';
  const eventWindow=key=>runtime.boot?.game_release?.windows?.[key];
  const timedTask=t=>t.group_id==='limited-events'&&t.key!=='RUN_WISH_POOL_REWARD';
  const liveEvent=t=>timedTask(t)&&eventWindow(t.key)?.state==='open';
  // Preserve inactive selections in storage; show them for removal in the daily desk.
  const routineTasks=()=>desk.tasks.filter(t=>!['RUN_TIME_ENERGY','RUN_GROWTH_ACCEPTALL'].includes(t.key)&&(!timedTask(t)||liveEvent(t)));
  const isLegacyDesk=()=>state.route==='legacy';
  // 只调整日常展示，不改变收藏、方案和执行队列的顺序。
  const dailyExtras=new Set(['RUN_GROWTH_BUFF','RUN_DEMON_TOWER2','RUN_STAR_MAZE','RUN_MANHUANG']);
  const routineOrder=new Map([
    'RUN_FLUSHOU','RUN_GROWTH_BUFF','RUN_WEEKEND_BUFF','RUN_GROWTH_ACCEPTALL','RUN_ACCEPT_DAILY_TASKS','RUN_ARENA','RUN_PET_ARENA',
    'RUN_DEMON_TOWER2','RUN_CLOUD_LADDER','RUN_FUN_CARD_CAVE',
    'RUN_DEVOTE','RUN_FUN_BLACK_MARKET','RUN_APPRENTICE_LEARN',
    'RUN_APPRENTICE_TEACH','RUN_PET_TOWER','RUN_FAIRY_FEED','RUN_FAIRY_REWARD',
    'RUN_WISH_POOL_REWARD','RUN_SHANFA_LIKE','RUN_VIP_GIFT','RUN_MONTHCARD_REWARD',
    'RUN_FUN_MONSTER_CARD','RUN_STOVE','RUN_NIGHTMARE_FREE','RUN_MANHUANG',
    'RUN_NINE_TOWER','RUN_FOREST','RUN_TEN','RUN_PET_PVE_FIRST',
    'RUN_PET_PVE_DAILY','RUN_RIVER_ROB',
  ].map((key,index)=>[key,index]));
  const dailyEnd=['RUN_ELITE_FREE','RUN_ADVANCED_ELITE','RUN_PET_COLLECT'];
  // 纯领奖/礼包在挑战之后、每周一次项目之前；混合挑战与派遣保留原顺序。
  const rewardOrder=['RUN_WISH_POOL_REWARD','RUN_VIP_GIFT','RUN_MONTHCARD_REWARD','RUN_NOVICE_GIFT','RUN_PERMANENT_FASHION','RUN_FASHION_ONLINE','RUN_WEEKEND_ONLINE','RUN_THANKSGIVING_LOGIN','RUN_RELIC_TREASURE','RUN_CELEBRATION','RUN_XIANJING_CLAIM','RUN_LIVENESS'];
  const lowPriority=new Set(['RUN_ARENA_SIGNUP','RUN_PET_ARENA_SIGNUP','RUN_ARENA_REWARD','RUN_PET_ARENA_REWARD','RUN_NIGHTMARE_SKY','RUN_STAR_MAZE','RUN_FREE_MAZE']);
  const dailyRank=t=>routineOrder.get(t.key)??routineOrder.size;
  const onDailyTab=(t,tab)=>tab==='all'?true:tab==='queue'?desk.plan.has(t.key)&&!blocked(t.key):dailyTabOf(t)===tab||(tab==='limited'&&t.key==='RUN_RIVER_ROB')||(tab==='routine'&&(liveEvent(t)||dailyExtras.has(t.key)));
  const exclusivePairs=()=>runtime.boot?.engine?.exclusive_groups?.map(g=>g.keys).filter(p=>Array.isArray(p)&&p.length===2)||[['RUN_GROWTH_CLAIM_ONLY','RUN_GROWTH_POINT'],['RUN_PERMANENT_FASHION','RUN_FASHION_ONLINE']];
  const selectionCovered=(t,items)=>desk.plan.has(t.key)||exclusivePairs().some(p=>p.includes(t.key)&&p.some(k=>k!==t.key&&desk.plan.has(k)&&items.some(x=>x.key===k)));
  const allGroups=()=>[...new Map(desk.tasks.map(t=>[t.group_id,t.group])).entries()];
  const fullList=()=>state.catalogGroup?desk.tasks.filter(t=>t.group_id===state.catalogGroup):desk.tasks;
  function queueKeys(){return [...desk.plan].filter(k=>findTask(k)&&!blocked(k));}
  // Both daily tabs use the same catalog order, including stable ties.
  // The execution engine still owns preparation/settlement sequencing.
  function sortDailyTasks(tasks){
    const prep=runtime.boot?.engine?.execution_order?.prepare||[];
    const rank=t=>prep.includes(t.key)?prep.indexOf(t.key):lowPriority.has(t.key)?4000+[...lowPriority].indexOf(t.key):rewardOrder.includes(t.key)?3000+rewardOrder.indexOf(t.key):timedTask(t)?2000+dailyRank(t):t.key==='RUN_RIVER_ROB'?3500:dailyEnd.includes(t.key)?1000+dailyEnd.indexOf(t.key):100+dailyRank(t);
    return [...tasks].sort((a,b)=>rank(a)-rank(b));
  }
  function queueRows(){
    const keys=new Set(queueKeys());
    return sortDailyTasks(desk.tasks.filter(t=>keys.has(t.key)));
  }
  const scopeTasks=()=>isLegacyDesk()?fullList():dailyTab()==='all'?routineTasks():dailyTab()==='queue'?queueRows():routineTasks().filter(t=>
    state.taskFilter==='marks'?dailyTabOf(t)===dailyTab():onDailyTab(t,dailyTab()));
  const savedPlanKeys=queueKeys;
  const DAILY_NAMES={
    RUN_GROWTH_ACCEPTALL:'接取免费任务',RUN_GROWTH_DUNGEON:'主线通关与领奖',RUN_GROWTH_MANHUANG:'蛮荒单人与领奖',
    RUN_GROWTH_HALO:'十绝阵补打与领奖',RUN_GROWTH_DAN:'免费炼丹与领奖',RUN_GROWTH_POINT:'积分档位领奖',
    RUN_FASHION_ONLINE:'时装在线领奖',
    RUN_VIP_GIFT:'VIP礼包',RUN_MONTHCARD_REWARD:'月卡领奖',RUN_FLUSHOU:'福禄寿',RUN_SHANFA_LIKE:'善法堂点赞',
    RUN_DEVOTE:'联盟贡献',RUN_APPRENTICE_LEARN:'学艺',RUN_APPRENTICE_TEACH:'授课',RUN_STOVE:'聚灵池',
    RUN_FAIRY_REWARD:'幻兽派遣',RUN_FOREST:'神兽森林',RUN_PET_TOWER:'灵宠试炼',RUN_DEMON_TOWER2:'镇妖塔',
    RUN_MANHUANG:'上古蛮荒',RUN_NIGHTMARE_SKY:'噩梦天树王',RUN_TEN:'十殿阎罗/五毒炼狱',RUN_ACCEPT_DAILY_TASKS:'精英每日任务',
    RUN_ARENA:'竞技场',RUN_PET_ARENA:'斗宠大会',RUN_WEEKEND_BUFF:'周末加成礼包',RUN_RIVER_ROB:'通天河（周末限时）',RUN_WEEKEND_ONLINE:'周末在线领奖',
    RUN_ACT_GM:'GM切磋',RUN_ACT_XBAJIE:'邪·八戒',RUN_ACT_XBAILONG:'邪·白龙',RUN_ACT_XTANG:'邪·唐僧',RUN_ACT_XLONG:'邪·龙女',RUN_NINE_TOWER:'九宫玄塔',RUN_SKY:'天树王',
    RUN_PET_PVE_FIRST:'万兽秘境首通',RUN_PET_PVE_DAILY:'万兽秘境',RUN_STAR_MAZE:'星斗幻境',
    RUN_CLOUD_LADDER:'登云梯',RUN_BEAST_INVASION:'凶兽入侵',RUN_ANCIENT_FORMULA:'炼制丹方',
    RUN_XIANJING_CLAIM:'仙晶任务',RUN_RELIC_TREASURE:'遗迹寻宝',RUN_WANXIANG:'万象古树',RUN_FREE_MAZE:'造梦迷宫',RUN_LIVENESS:'每日活跃',
    RUN_CELEBRATION:'盛典奖励',RUN_ARENA_SIGNUP:'竞技场报名',RUN_PET_ARENA_SIGNUP:'斗宠大会报名',
    RUN_ARENA_REWARD:'竞技场领奖',RUN_PET_ARENA_REWARD:'斗宠大会领奖',RUN_WISH_POOL_REWARD:'许愿池',
    RUN_HALO_SOLO:'十绝阵',RUN_ELITE_FREE:'精英副本',RUN_ADVANCED_ELITE:'绝煞副本',RUN_NIGHTMARE_FREE:'噩梦副本',RUN_TIME_ENERGY:'时光之舟',
    RUN_FAIRY_FEED:'幻兽灵魂喂养',RUN_PET_COLLECT:'灵宠采集',RUN_FUN_CARD_CAVE:'藏宝洞'
  };
  function xianjingDisplay(t){
    if(t?.key!=='RUN_XIANJING_CLAIM')return '';
    const profile=activeProfile(),snap=auth.saves;
    if(snap&&profile&&snap.active_slot===profile.slot){
      const row=snap.slots?.find(x=>x.index===profile.slot&&x.status===1);
      const members=[row?.p1,row?.p2].filter(Boolean);
      const names=new Set(members.map(m=>m.activity_name||'仙晶任务'));
      if(names.size===1)return [...names][0];
      if(members.length)return '仙晶任务';
    }
    return t.display_name||'仙晶任务';
  }
  const shortTaskName=t=>xianjingDisplay(t)||t?.display_name||(t?.key==='RUN_CELEBRATION'?eventWindow(t.key)?.name||String(t.label).split(' · ')[0]:'')||DAILY_NAMES[t?.key]||String(t?.label||'').split(' · ')[0];
  function taskGlyph(t){
    if(['RUN_VIP_GIFT','RUN_MONTHCARD_REWARD','RUN_RELIC_TREASURE'].includes(t.key))return ['gift','gold'];
    if(t.key==='RUN_LIVENESS')return ['calendar','blue'];
    if(['RUN_WEEKEND_BUFF','RUN_WEEKEND_ONLINE'].includes(t.key))return ['clock','blue'];
    if(t.key.startsWith('RUN_ACT_'))return ['zap','rose'];
    if(t.group_id==='limited-events')return ['clock','rose'];
    if(t.group_id==='daily-dungeons'||t.key==='RUN_FREE_MAZE')return ['layers','mint'];
    if(t.group_id==='weekly')return ['shield','violet'];
    if(/^RUN_(FAIRY|PET)_/.test(t.key))return ['paw','violet'];
    if(/^RUN_ARENA/.test(t.key))return ['shield','violet'];
    return ['sparkles','blue'];
  }
  const canRun = () => canEdit() && playReady() && runtime.boot.engine.ready;
  const myWindow=()=>!isLegacyDesk()&&['today','daily'].includes(state.route)&&state.taskFilter==='marks';
  const activePlanKeys=()=>myWindow()?visibleTasks().filter(t=>desk.plan.has(t.key)&&!t.paid).map(t=>t.key):savedPlanKeys();
  const foldKeys=new Set();
  function favoriteRow(t,i,rows){
    const pins=runtime.boot?.favorite_pinned||[];
    const moving=(step,label,arrow)=>{
      const other=rows[i+step],off=!other||pins.includes(other.key)||!canEdit()||!runtime.boot?.favorite_pinned;
      return `<button type="button" aria-label="${label}${esc(shortTaskName(t))}" title="${label}" data-move-key="${esc(t.key)}" data-swap="${esc(other?.key||'')}" ${disabled(off)}>${arrow}</button>`;
    };
    const v=values(t),open=foldKeys.has(t.key),pinned=pins.includes(t.key);
    const line=fields(t,v).map(o=>o.label+'：'+describe(o,v[o.key])).join('　·　');
    const detail=t.note||t.short_summary||'';
    const summary=t.paid?'涉及点券，不随收藏批量执行':blocked(t.key)||(open?'':line||detail);
    const settings=fields(t,v).some(o=>!fixed(t,o)&&(t.key!=='RUN_ACCEPT_DAILY_TASKS'||o.key==='tasks'))&&canEdit();
    return `<section class="my-favorite">${dailyRow(t)}
      <div class="my-controls">
       <button type="button" data-fold="${esc(t.key)}" aria-expanded="${open}">${open?'收起':'查看'}策略 ${open?'▴':'▾'}</button>
       <span>${esc(summary)}</span>
       ${pinned?'<small>固定顺序</small>':moving(-1,'上移','↑')+moving(1,'下移','↓')}
      </div>
      ${open?`<div class="my-detail">${line?`<strong>${esc(line)}</strong>`:''}${esc(detail)}${settings?btn('data-options="'+esc(t.key)+'"','打开设置','','outline sm'):''}</div>`:''}
      </section>`;
  }
  function favoriteClick(el){
    const hit=el.closest('[data-fold],[data-fold-all],[data-move-key]');
    if(!hit||!myWindow())return false;
    const rows=visibleTasks(),k=hit.dataset;
    if(k.moveKey){
      if(k.swap&&canEdit())void star(k.moveKey,k.swap);
    }else{
      for(const key of k.fold?[k.fold]:rows.map(t=>t.key)){
        if(k.fold?!foldKeys.has(key):k.foldAll==='open')foldKeys.add(key);
        else foldKeys.delete(key);
      }
      renderApp();
    }
    return true;
  }

  function visibleTasks() {
    const s = desk.query.trim().toLowerCase();
    const pool=scopeTasks();
    const source=state.taskFilter==='marks'?marks().map(k=>pool.find(t=>t.key===k)).filter(Boolean):pool;
    return source.filter(t => (!desk.group || taskGroup(t) === desk.group)
      && (state.taskFilter !== 'selected' || desk.plan.has(t.key))
      && [t.label,shortTaskName(t),eventWindow(t.key)?.name,t.note,t.short_summary].join(' ').toLowerCase().includes(s));
  }
  function values(t) {
    return {...Object.fromEntries(t.options.map(o => [o.key,o.default])),
      ...(desk.edits[t.key] || runtime.boot.task_options?.[t.key])};
  }
  function fields(t,v) {
    return t.options.filter(o => (o.visible_if || []).every(c => c.in.includes(v[c.key])));
  }
  function putEdit(t,v) {
    auto.error="";
    const fold = x => Object.fromEntries(fields(t,x).map(o => [o.key,x[o.key]]));
    const stored = {...Object.fromEntries(t.options.map(o => [o.key,o.default])), ...runtime.boot.task_options?.[t.key]};
    if (JSON.stringify(fold(v)) === JSON.stringify(fold(stored))) delete desk.edits[t.key];
    else desk.edits[t.key] = fold(v);
  }
  function describe(o,v) {
    if(o.manual_count && v!=='all')return String(v)+(o.label==='本次通关数'?' 关':' 次')+(countNote(o,v)?'（'+countNote(o,v)+'）':'');
    const label = x => o.choices?.find(c => c.value === x)?.label ?? String(x);
    if (o.type === 'toggle') return v ? '开启' : '关闭';
    return Array.isArray(v) ? v.map(label).join('、') : label(v);
  }
  const fixed = (t,o) => t.key === 'RUN_FOREST' && o.key==='sweep_use_all';
  function stepCount(input,step){
    if(!input||input.disabled||!canEdit())return;
    const t=findTask(input.dataset.owner),o=t?.options.find(x=>x.key===input.dataset.field);
    if(!o||!countField(o))return;
    const limit=Number(o.max)||(choiceCount(o)?Math.max(...o.choices.map(c=>Number(c.value))):2147483647);
    const n=Number(input.value.trim());
    input.value=String(Number.isSafeInteger(n)&&n>0?Math.max(1,Math.min(limit,n+step)):1);
    input.dispatchEvent(new Event('change',{bubbles:true}));
  }
  document.addEventListener('keydown',e=>{
    if(!e.isComposing&&e.target.matches?.('[data-manual]')&&['ArrowUp','ArrowDown'].includes(e.key)){
      e.preventDefault();stepCount(e.target,e.key==='ArrowUp'?1:-1);return;
    }
    if(e.key==='Enter'&&!e.isComposing&&e.target.matches?.('[data-manual]')){
      e.preventDefault();e.target.blur();
    }
  });
  document.addEventListener('focusin',e=>{
    if(e.target.matches?.('[data-manual]'))e.target.select();
  });
  const choiceCount=o=>!!o.choices?.length&&o.choices.every(c=>/^[1-9]\d*$/.test(c.value))&&/次数|最多挑战|几局|几场|几轮|场数|轮数/.test(o.label);
  const dailyCountContext=()=>['daily','today','legacy'].includes(state.route);
  const countField = o => o.manual_count||choiceCount(o);
  function countNote(o,v){
    if(o.label==='本次通关数')return '按关计数';
    return o.batch_window&&Number(v)>o.batch_window?'本批最多 '+o.batch_window+' 次':'';
  }
  function picker(t,o,v,inline=false) {
    const attrs = `data-field="${esc(o.key)}" data-owner="${esc(t.key)}" aria-label="${esc(t.label+' '+o.label)}" ${disabled(!canEdit())}`;
    if(dailyCountContext()&&o.daily_complete_mode){
      const cap=t.key==='RUN_PET_TOWER'&&values(t).rounds==='1'?6:Number(o.daily_numeric_default);
      const nums=Array.from({length:cap},(_,i)=>String(i+1));
      if(v!=='all'&&!nums.includes(String(v)))nums.push(String(v));
      return `<div class="ly-number dy-number-only dy-quota" title="全部：只执行当前剩余免费次数；也可选择指定次数"><div>
        <select class="lx-select" data-quota-mode ${attrs}>${[['all','全部'],...nums.map(x=>[x,x])].map(([key,label])=>`<option value="${esc(key)}" ${selected(String(v)===key)}>${esc(label)}</option>`).join('')}</select>
        </div><small>${countNote(o,v)}</small></div>`;
    }
    if(o.manual_count||(dailyCountContext()&&choiceCount(o))){
      const all=o.choices?.some(c=>c.value==='all');
      const dailyCount=dailyCountContext();
      const shown=dailyCount&&v==='all'&&o.daily_numeric_default?String(o.daily_numeric_default):v;
      const hint=o.label+' · 以实际可用次数为准'+(o.boss_count?' · 当前免费上限 '+o.max+' 次':'');
      return `<div class="ly-number ${dailyCount?'dy-number-only':''}" title="${esc(hint)}">
        <div><span class="ly-step-field"><input class="lx-input" type="text" inputmode="numeric" data-manual ${attrs} value="${shown==='all'?'':esc(shown)}" placeholder="${dailyCount?'次数':all?'全部':'次数'}">
          <span class="ly-arrows">${[1,-1].map(step=>`<button type="button" data-count-step="${step}" aria-label="${step>0?'增加一次':'减少一次'}" title="${step>0?'增加一次':'减少一次'}" ${disabled(!canEdit())}></button>`).join('')}</span></span>
        ${all&&!dailyCount?`<button type="button" title="使用全部可用次数" aria-label="全部可用次数" aria-pressed="${v==='all'}" data-count-all ${disabled(!canEdit())}>全</button>`:''}</div>
        <small>${countNote(o,v)}</small></div>`;
    }
    if (o.type === 'multi') return `<div class="dy-pick"><input class="lx-input" data-find-elite type="search" placeholder="输入关卡名称或编号"><span data-picked>已选 ${v.length} 项</span></div><div class="dy-multi">${o.choices.map(c=>`<label><input type="checkbox" ${attrs} value="${esc(c.value)}" ${checked(v.includes(c.value))}>${esc(c.label)}</label>`).join('')}</div>`;
    if (o.type === 'text') return `<textarea class="lx-input" ${attrs} maxlength="${o.max_length||2000}" placeholder="${esc(o.placeholder||'')}">${esc(v)}</textarea>`;
    if (o.type === 'number') return `<input class="lx-input" ${attrs} type="number" required min="${o.min}" max="${o.max}" step="${o.step}" value="${v}">`;
    if (o.type === 'toggle') return `<input type="checkbox" ${attrs} ${checked(v)}>`;
    return `<select class="lx-select" ${attrs} title="${esc(o.label+'：'+describe(o,v))}">${o.choices.filter(c=>t.key!=='RUN_ACCEPT_DAILY_TASKS'||o.key!=='task'||['all','custom',v].includes(c.value)).map(c=>{
      let name = c.label;
      if(inline && c.value==='auto' && o.key==='stage')name='自动选关';
      if(inline && t.key==='RUN_ACCEPT_DAILY_TASKS' && o.key==='task') name = ({all:'全部可接',custom:'自选任务'})[c.value] || name;
      if(inline && t.key==="RUN_PET_TOWER"&&o.key==='rounds') name=c.value==="2"?"含重置":"仅余次";
      else if(inline && countField(o)) name = c.value==='all' ? '全部可用' : /^\d+$/.test(c.value) && /次|轮|场|局|项/.test(c.label) ? c.value+c.label.match(/次|轮|场|局|项/)[0] : name;
      return `<option value="${esc(c.value)}" ${selected(c.value===v)} title="${esc(c.label)}">${esc(name)}</option>`;
    }).join('')}</select>`;
  }
  const progress = {active:'执行中', running:'执行中', done:'已执行', completed:'已结束', pending:'排队中', failed:'失败', stopped:'已停止', skipped:'已跳过', interrupted:'中断'};
  const receipt = b => (b.active_run?.routine_scope===scopeId(b)?b.active_run:null) || b.runs?.find(r=>r.mode==='legacy_real' && r.routine_scope===scopeId(b));
  const taskBrief={
    RUN_WEEKEND_BUFF:'领取掉宝、灵魂与经验加成',RUN_WEEKEND_ONLINE:'领取已达标的在线礼包',
    RUN_DEVOTE:'已加入联盟时提交贡献',RUN_VIP_GIFT:'领取每日免费礼包',RUN_MONTHCARD_REWARD:'领取已开通的月卡奖励',
    RUN_APPRENTICE_LEARN:'向师父学艺 1 次',RUN_APPRENTICE_TEACH:'给徒弟授课 1 次',RUN_STOVE:'VIP6 起免费聚灵 1 次',
    RUN_XIANJING_CLAIM:'领取已完成普通任务与可领奖励',RUN_LIVENESS:'领取任务与活跃度奖励',RUN_SHANFA_LIKE:'免费点赞 1 次',RUN_PET_PVE_FIRST:'挑战尚未通关的关卡',
    RUN_WISH_POOL_REWARD:'读取上期结果及领取奖励，选中许愿模式才消耗灵魂',RUN_GROWTH_BUFF:'领取 2 小时双倍加成',RUN_ARENA_SIGNUP:'仅报名本周竞技场',
    RUN_PET_ARENA_SIGNUP:'仅报名本周斗宠大会',RUN_FUN_MONSTER_CARD:'免费抽取妖王帖',RUN_RELIC_TREASURE:'领取已完成的日常奖励'
  };
  function bossNote(t,v){
    const limit=t.boss_limit;
    if(!limit)return '';
    const price=limit.prices?.[v.difficulty];
    return '两档共享 · 每日免费 '+limit.free+' 次'+(price?' · 配表 '+price+' 点券/次':'')+' · 本项仅免费';
  }
  function dailySettingPreview(t,other,v) {
    const technical=o=>/(?:^|_)(?:cd|wait|delay|timeout|buffer|interval|seconds|sleep|retry|cooldown|search)(?:_|$)/i.test(o.key)||/等待|延迟|冷却|间隔|缓冲|搜索时限|重试|CD/i.test(o.label);
    const labels={stage:'关卡',end:'终点',mode:'做法',flip:'翻牌',goal:'关卡',claim_first:'先领奖',dispatch_scope:'档位',reward_mode:'奖励偏好',reward_tier_1:'第一偏好',reward_tier_2:'第二偏好',reward_tier_3:'第三偏好',reward_fallback:'非偏好补位',full:'满额奖励',chain:'连抢海舰',sweep_list:'逐关清单',sweep_budget:'预算',tasks:'任务'};
    const parts=[];
    for(const o of other){
      if(technical(o)||o.key==='end'&&v[o.key]==='same')continue;
      const val=v[o.key];if(val==null||val==='')continue;
      const name=labels[o.key]||o.label.replace(/[（(].*?[）)]/g,'').trim();
      let display;
      if(o.type==='multi')display=Array.isArray(val)?(val.length?val.length+'项（'+val.slice(0,2).map(x=>o.choices?.find(c=>c.value===x)?.label||x).join('、')+(val.length>2?'…':'')+'）':'未选'):'未选';
      else if(o.key==='sweep_list')display=String(val).split(/[,，;；\n]+/).filter(x=>x.trim()).length+'关';
      else if(o.type==='toggle')display=val?'开启':'关闭';
      else if(o.type==='number')display=String(val)+(o.unit||'');
      else display=describe(o,val);
      parts.push(name+'：'+display);
    }
    return {text:parts.slice(0,2).join(' · '),full:parts.join(' · ')};
  }
  const planSelection={locked:document.documentElement.dataset.planLocked==='true',saving:false};
  const selectionLocked=()=>planSelection.locked;
  function planLockButton(mobile=false){
    const locked=selectionLocked(),label=locked?'解锁勾选':'锁定勾选';
    return `<button type="button" class="lx-filter-chip dy-plan-lock ${mobile?'dy-plan-lock-mobile':'dy-plan-lock-desktop'} ${locked?'is-active':''}" data-plan-lock aria-pressed="${locked}" aria-label="${label}（${locked?'勾选已锁定':'防误触'}）" title="${locked?'已锁定日常勾选，点击解锁':'锁定日常任务勾选，设置和执行仍可用'}" ${disabled(planSelection.saving)}>${icon('lock',14)}<span>${label}</span></button>`;
  }
  async function togglePlanSelectionLock(){
    if(planSelection.saving)return;
    const value=!selectionLocked();
    planSelection.locked=value;planSelection.saving=true;
    document.documentElement.dataset.planLocked=String(value);
    renderApp(true);
    try{
      const result=await apiJson('/api/local/plan-lock',{method:'PUT',body:{locked:value}});
      if(result?.locked!==value)throw Error('本机保存未确认');
      showToast(value?'勾选已锁定，仍可设置和执行':'已解锁，可以调整日常勾选');
    }catch(_){showToast('本次'+(value?'已锁定':'已解锁')+'，但未能记住下次启动的状态。');}
    finally{planSelection.saving=false;renderApp(true);}
  }
  function dailyRow(t) {
    const closed=blocked(t.key);
    const key=esc(t.key), v=values(t), on=desk.plan.has(t.key);
    const listMode=t.key==='RUN_ELITE_FREE'&&v.mode==='sweep'&&String(v.sweep_list||'').trim();
    const opts=fields(t,v).filter(o=>!fixed(t,o)), count=listMode?null:(t.key==='RUN_WISH_POOL_REWARD'?opts.find(o=>o.key==='wish_count'):opts.find(countField));
    const main=['RUN_ELITE_FREE','RUN_ADVANCED_ELITE'].includes(t.key)?opts.find(o=>o.key==='mode'):opts.find(o=>o!==count && o.choices && o.type!=='multi');
    const other=opts.filter(o=>o!==count && o!==main);
    const rec=receipt(runtime.boot), row=rec?.tasks?.find(a=>a.key===t.key);
    const status=row?.message==='手动停止后未执行'?'未执行':row && !runtime.boot.active_run && ['pending','active'].includes(row.status) ? '未完成' : progress[row?.status];
    const name=shortTaskName(t);
    const [mark,tone]=taskGlyph(t);
    const brief=taskBrief[t.key]||t.short_summary||name;
    const preview=dailySettingPreview(t,other,v);
    const action=other.length?(preview.text||'设置'):brief;
    const actionClass=(main?'':' dy-more-quiet')+(preview.text?' dy-more-preview':'');
    const actionTitle=preview.full?preview.full+' · 打开详细设置':other.length?`打开「${name}」的详细设置`:brief;
    return `<div class="lx-daily-row ${on?'is-on':''}" data-key="${key}">
      <input type="checkbox" id="dy-${key}" data-task-toggle="${key}" aria-label="选择 ${esc(t.label)}" ${checked(on)} ${disabled(selectionLocked()||!canEdit()||(!on&&closed))} title="${selectionLocked()?'勾选已锁定':''}">
      <div class="lx-task-cell"><button data-mark="${key}" aria-pressed="${marks().includes(t.key)}" title="${marks().includes(t.key)?'取消收藏':'收藏'}" aria-label="收藏 ${esc(t.label)}" ${disabled(!canEdit()||!Array.isArray(runtime.boot.favorites))}>${marks().includes(t.key)?'★':'☆'}</button><span class="lx-task-bubble ${tone}" aria-hidden="true">${icon(mark,15)}</span><label for="dy-${key}" title="${esc(t.note?t.label+'：'+t.note:t.label)}" class="lx-task-name">${esc(name)}</label>${t.paid?'<span class="lx-cost">点券</span>':''}</div>
      <div class="dy-choice">${closed ? `<span class="dy-error">${esc(closed)}</span>` : main ? picker(t,main,v[main.key],true) : ''}
        ${closed||(main&&!other.length) ? '' : !opts.length ? '<span>'+esc(brief)+'</span>' : `<button type="button" class="dy-more${actionClass}" data-options="${key}" title="${esc(actionTitle)}" aria-label="${esc(name+' '+actionTitle)}" ${disabled(!canEdit())}> <span>${esc(action)}</span>${icon('chevronRight',11)}</button>`}</div>
      ${!closed && count ? picker(t,count,v[count.key],true) : !closed&&listMode?`<button type="button" class="dy-more" data-options="${key}">逐关清单</button>`:'<span class="dy-none">—</span>'}
      <span class="lx-daily-state ${row?.status==='failed'?'dy-error':''}" title="${esc(row?.message||'')}">${esc(status || (on?'待执行':'—'))}</span>
      <button class="lx-row-run" data-one="${key}" ${disabled(closed||rebirthNeedTarget(key)||(!on&&t.paid)||!canRun())}>${icon('play',11)}执行</button>
    </div>`;
  }
  function renderToday() {
    const b=runtime.boot, legacy=isLegacyDesk(), pool=legacy?desk.tasks:routineTasks(), all=scopeTasks(), tasks=visibleTasks(), scopedPlan=activePlanKeys(), n=scopedPlan.length, mine=myWindow(), expanded=tasks.every(t=>foldKeys.has(t.key));
    const tabs=legacy?`<header class="catalog-title">${icon('list',18)}<strong>全部任务</strong>
      <select class="lx-select" aria-label="按任务分类筛选" data-catalog-group>${options([['','全部分类 · '+desk.tasks.length],...allGroups().map(([key,name])=>[key,name+' · '+desk.tasks.filter(t=>t.group_id===key).length])],state.catalogGroup||'')}</select>
      <small>与一键日常共用方案，筛选不改变执行范围</small></header>`:`<div class="lx-daily-tabs" role="tablist" aria-label="任务分类">${DAILY_TABS.map(item=>{
      const list=pool.filter(t=>onDailyTab(t,item.id)), chosen=list.filter(t=>desk.plan.has(t.key)).length, active=item.id===dailyTab();
      return `<button type="button" role="tab" aria-selected="${active}" class="lx-daily-tab ${active?'is-active':''} ${chosen?'is-chosen':''}" data-daily-tab="${item.id}" title="${item.label} · 共 ${list.length} 项${chosen?`，已选 ${chosen} 项`:''}">${item.label}<b>${list.length}</b></button>`;
    }).join('')}</div>`;
    const withLive=!legacy&&!mine&&dailyTab()==='routine';
    const sorted=sortDailyTasks(tasks);
    const events=withLive?sorted.filter(t=>liveEvent(t)&&!rewardOrder.includes(t.key)):[];
    const low=withLive?sorted.filter(t=>lowPriority.has(t.key)):[];
    const rewards=withLive?sorted.filter(t=>rewardOrder.includes(t.key)):[];
    const riverTail=withLive?sorted.filter(t=>t.key==='RUN_RIVER_ROB'):[];
    const rows=withLive?sorted.filter(t=>!events.includes(t)&&!low.includes(t)&&!rewards.includes(t)&&!riverTail.includes(t)):!legacy&&!mine&&dailyTab()!=='queue'?sorted:tasks;
    const open=!!desk.query||!state.foldLive;
    const liveBlock=events.length?`<section class="dy-live">
      <button type="button" data-fold-live aria-expanded="${open}">
        ${icon('clock',14)} 限时活动 <strong>已选 ${events.filter(t=>desk.plan.has(t.key)).length} / ${events.length}</strong>
        <small>当期免费活动默认加入，可取消勾选</small><span>${open?'收起':'展开'} ${icon('chevronRight',13)}</span>
      </button>${open?events.map(dailyRow).join(''):''}</section>`:'';
    const content=rows.map(mine?favoriteRow:dailyRow).join('')+liveBlock+rewards.map(dailyRow).join('')+riverTail.map(dailyRow).join('')+low.map(dailyRow).join('');
    const visibleKeys=tasks.filter(t=>!blocked(t.key)||desk.plan.has(t.key));
    const unavailable=scopedPlan.filter(blocked);
    const running=b?.active_run;
    const reason=farmRunning()?'主线刷图中':runtime.phase==='loading'?'加载中…':runtime.error||desk.warning||(queryBusy()?"正在读取数据":unavailable.length?"请取消不可用项："+unavailable.map(k=>findTask(k).label.split(" · ")[0]).join("、"):"")||
      (!b?.daily_revision ? '请重启工作台以更新服务' : !scopeId(b) ? '登录并选择存档后可保存方案' :
      running ? `执行进度 ${running.completed} / ${running.total}` : !playReady()?'请点击账号菜单载入当前账号': !b.engine.ready ? b.engine.issues?.[0]||'执行环境未就绪' :
      '');
    const skip=desk.plan.size-queueKeys().length;
    const scopeNote=legacy?'':mine?'仅执行本页已选的非点券任务':(skip>0?'跳过未开放 '+skip+' 项 · ':'')+'跨分类执行，可能消耗次数、灵魂或材料';
    return `<section class="lx-board lx-daily-board">
      ${legacy?'':`<header class="ref-card-head"><span class="ref-card-icon">${icon('calendar',16)}</span><h1>一键日常</h1><small>已选 ${desk.plan.size} 项</small></header>`}
      ${legacy?tabs+`<div class="run-summary"><button data-open-queue>${icon('list',15)} 执行清单 · ${queueKeys().length} 项 ${icon('chevronRight',13)}</button>
        <span>${desk.plan.size>queueKeys().length?'未开放跳过 '+(desk.plan.size-queueKeys().length)+' 项 · ':''}一次执行跨分类勾选项，可能消耗次数、灵魂或材料</span></div>`:`<div class="ly-tools">${tabs}`}
      <div class="lx-daily-toolbar">
        <div class="lx-daily-search lx-search-wrap">${icon('search',15)}<input data-search class="lx-input" type="search" value="${esc(desk.query)}" placeholder="搜索任务或副本" aria-label="搜索任务"></div>
        ${[['all','全部',all.filter(t=>!desk.group||taskGroup(t)===desk.group).length],['selected','已选',all.filter(t=>(!desk.group||taskGroup(t)===desk.group)&&desk.plan.has(t.key)).length],['marks','收藏',all.filter(t=>marks().includes(t.key)).length]].filter(([id])=>id!=='marks'||legacy||!['queue','growth','all'].includes(dailyTab())).map(([id,label,num])=>`<button class="lx-filter-chip ${state.taskFilter===id?'is-active':''}" data-task-filter="${id}">${label}<b>${num}</b></button>`).join('')}
        ${planLockButton()}<button data-sync class="lx-icon-btn lx-right" aria-label="刷新" title="刷新" ${disabled(desk.busy)}>${icon('refresh',16)}</button>
      </div>${legacy?'':'</div>'}
      <div class="lx-daily-body">
        ${mine?`<div class="my-window"><strong>${dailyTab()==='weekly'?'我的周常':dailyTab()==='limited'?'活动收藏':'我的日常'}</strong> · 只执行列表中已勾选的非点券任务
          ${tasks.length?`<button type="button" data-fold-all="${expanded?'close':'open'}">${expanded?'全部收起':'全部展开'}</button>`:''}</div>`:''}
        <div class="lx-daily-head"><input type="checkbox" aria-label="全选当前列表" data-all ${disabled(selectionLocked()||!canEdit()||!visibleKeys.length)} title="${selectionLocked()?'勾选已锁定':'全选当前列表'}" ${checked(visibleKeys.length&&visibleKeys.every(t=>selectionCovered(t,visibleKeys)))}><span>任务名称</span><span>玩法选项</span><span>执行次数</span><span>${running?'执行状态':'最近一轮'}</span><span>操作</span>${planLockButton(true)}</div>
        ${content || (liveBlock?'':mine?softEmpty('search',desk.query?'没有匹配的收藏':'本页还没有收藏',desk.query?'换个关键词试试':'在「全部」中点击任务名前的星标，即可加入。'):softEmpty('search',all.length?'没有匹配的任务':'暂无可用任务',all.length?'换个关键词或分类试试。':''))}
      </div>
      <div class="lx-daily-foot"><b>${mine?"本页将执行":"方案共选"} ${n} 项${!mine&&n>tasks.filter(t=>desk.plan.has(t.key)).length?`（含 ${n-tasks.filter(t=>desk.plan.has(t.key)).length} 项未显示）`:""}</b><span class="lx-foot-note ${desk.warning?'dy-error':''}">${esc(reason||scopeNote)}</span>
        <div class="lx-daily-foot-actions">
          ${!scopeId(b)?'<button class="lx-btn primary sm" data-route="account">账号与登录</button>':`${running?`<button class="lx-btn outline sm" data-stop ${disabled(stoppingDaily(b))}>${stoppingDaily(b)?'正在停止…':'停止'}</button>`:`<button class="lx-btn primary sm" data-batch ${disabled(!canRun()||!n||unavailable.length||(mine&&!b.favorite_pinned))}>${icon('play',13)}${mine?'执行本页所选':'一键执行 · '+n+' 项'}</button>`}`}
        </div></div></section>`;
  }
  function renderLogs() {
    const b=runtime.boot;
    const runs=[b?.active_run,...(b?.runs||[])].filter(r=>r?.mode==='legacy_real' && r.routine_scope===scopeId(b));
    return `<section class="lx-board dy-history"><header class="ref-card-head"><span class="ref-card-icon">${icon('history',16)}</span><h1>运行记录</h1><small>当前存档 · ${runs.length} 批</small><button class="lx-btn outline sm lx-right" data-sync>${icon('refresh',15)}刷新</button></header>
      ${stationHistory(b)}
      ${runs.map((r,i)=>`<details ${i===0?'open':''}><summary>${esc(new Date(r.started_at).toLocaleString())}　${r.total} 项　${r.result==='completed_with_issues'?'部分失败':esc(progress[r.status]||'未确认')}</summary>
        ${r.tasks.map(t=>`<p><b>${esc(t.label)}　${esc(progress[t.status]||'未确认')}</b><br>${esc(t.summary||'')} ${esc(t.message||'')}</p>`).join('')}</details>`).join('')||(stationHistory(b)?'':softEmpty('history','暂无本存档的运行记录',''))}
    </section>`;
  }
  // 读取和执行分开；选择分类、切页、搜索不触发账号请求。

  const extra={tool:'main_stage_status', period:'open', filter:'', action:'', focus:''};
  const queryBusy=()=>runtime.boot?.query?.status==='running';
  const blocked=key=> {
    const w=runtime.boot?.game_release?.windows?.[key];
    if(!w)return findTask(key)&&timedTask(findTask(key))?'排期待核对':'';
    if(w.state==='open')return '';
    return ({expired:'已结束',future:'未开始',weekday_closed:'今日关闭'})[w.state]||'待核对';
  };
  const pendingChange=()=>activeQuote()?'交易核对中':stationBusy()?'单次操作处理中':farmRunning()?'主线刷图中':runtime.boot?.active_run?'日常执行中':queryBusy()?'正在读取数据':auth.pending||auth.busy?'请先完成登录':'';
  const stamp=x=>{
    const d=new Date(x||'');
    return Number.isFinite(+d)?d.toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false,month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'}):'—';
  };
  function infoRow(name,value,action=''){
    return `<div class="rt-row"><strong>${esc(name)}</strong><span>${esc(value)}</span>${action}</div>`;
  }
  function reportRows(q){
    if(!q) return softEmpty('book','尚未读取','');
    if(q.status!=='done')return softEmpty('refresh',q.status==='running'?'读取中…':esc(q.summary||'未取得结果'),esc(q.message||''));
    const mh=runtime.boot.manhuang_team?.stages||[];
    const fact=(k,v)=>`<span>${esc(k)} <b>${esc(v)}</b></span>`;
    const main=q.id==='main_stage_status',calendar=q.id==='activity_calendar';
    const shown=calendar?[...new Map(q.rows.map(r=>[JSON.stringify([r.title,r.detail]),r])).values()]:q.rows||[];
    const fields=(q.facts||[]).filter(f=>(!main||!/^蛮荒|^十绝阵/.test(f.label))&&(!calendar||f.label==='官方配置'));
    const amount=v=>Number.isInteger(v)&&v>=0?v+' 次':'待核对';
    const special=main?`<div class="rt-facts">${fact('蛮荒共享宝箱剩余',amount(q.mh_extra?.remain))}${fact('十绝阵奖励剩余',amount(q.halo?.remain))}</div>
      ${q.manhuang?.length===13?`<details><summary>蛮荒 · 13 关通关记录</summary>${q.manhuang.map((n,i)=>infoRow(mh[i]?.name||('第 '+(i+1)+' 关'),amount(n))).join('')}</details>`:''}`:'';
    return `<div class="rt-summary">${calendar?'活动排期 · 同名同时段已合并':esc(q.summary)} <small>${stamp(q.ended_at)} 读取</small></div>
      <div class="rt-facts">${fields.map(f=>fact(f.label,f.value)).join('')}</div>${special}
      <div class="rt-sub">${main?'主线 · 累计通关记录':'明细'} <input type="search" class="lx-input" data-find-result placeholder="筛选结果" value="${esc(extra.filter)}"></div>
      <div data-results>${shown.map(r=>infoRow(r.title,r.detail)).join('')}</div>
      <p class="rt-empty" data-no-results hidden>没有匹配的记录</p>
      ${q.truncated?'<p class="rt-empty">仅显示部分结果</p>':''}
      ${q.note?`<details><summary>数据说明</summary>${esc(q.note)}</details>`:''}`;
  }
  // 读取只产生可选清单，手动操作永不进入日常队列。
  const stationMeta={
    mail_list:['邮件','note','读取收件箱','核对发件人、附件和到期时间。领取会同时删除这封邮件。','筛选标题、发件人或附件','附件明细'],
    wash_free:['免费洗练','feather','读取可洗对象','查看 5 类目标和今日剩余次数。按系统选择可锁词条，只用免费档，不自动购买。','筛选名称、位置或属性','当前属性'],
    stove_recipes:['炼丹炉','hammer','读取丹方','按当前炉境、通关条件和背包材料筛选可炼配方。','筛选丹方或所需材料','所需材料'],
    material_exchange:['材料置换','layers','读取材料','按背包持有量选择同组低阶材料，核对 1 : 1 置换数量。','筛选原料或目标','置换清单']
  };
  const stationBusy=(b=runtime.boot)=>['running','review'].includes(b?.query?.operation?.status);
  let growthWashGroup='';
  const stationView={id:'',group:'',only:false,term:'',row:-1,target:-1,count:1,scroll:0};
  let stationTimer;
  function stationFacts(q){
    return `<div class="st-facts">${q.facts.map(f=>`<span>${esc(f.label)} <b>${esc(f.value)}</b></span>`).join('')}
      <small>${q.truncated?'部分结果 · ':''}${esc(stamp(q.ended_at))} 读取</small></div>`;
  }
  function stationLines(rows){
    return `<dl class="st-lines">${rows.map(([name,val])=>`<div><dt>${esc(name)}</dt><dd>${esc(val)}</dd></div>`).join('')}</dl>`;
  }
  function stationFocus(q){
    const s=stationView, row=q?.station?.items[s.row], offer=row?.offers.find(o=>o.index===s.target);
    return {row,offer};
  }
  function stationFilter(q){
    const s=stationView, term=s.term.trim().toLowerCase();
    const visible=[];
    q.station.items.forEach((r,i)=>{
      if((s.group&&s.group!==r.group)||(s.only&&!r.offers.length))return;
      if(term&&![r.name,r.sub,r.group,r.tag,...r.lines.flat(),...r.offers.map(o=>o.label)]
            .some(v=>v.toLowerCase().includes(term)))return;
      visible.push(i);
    });
    if(!visible.includes(s.row)){
      s.row=visible[0]??-1;s.count=1;
      s.target=q.id==='material_exchange'?-1:q.station.items[s.row]?.offers[0]?.index??-1;
    }
    return visible;
  }
  function stationResult(q){
    const op=q.operation;
    const lines=op.lines||[];
    if(op.status==='review'){
      return `<div class="st-review"><h2>选择本次洗练结果</h2>
        <p>${esc(op.label)} · 免费洗练已提交。请于 <b data-st-clock></b> 内选择，超时不自动替换。</p>
        <table><thead><tr><th>属性</th><th>原属性</th><th>洗出属性</th></tr></thead><tbody>
        ${op.comparison.map(([k,a,b])=>`<tr><td>${esc(k)}</td><td>${esc(a)}</td><td class="${Number(b)>Number(a)?'gain':Number(b)<Number(a)?'loss':''}">${esc(b)}</td></tr>`).join('')}
        </tbody></table><div class="st-controls">
        ${btn('data-st-review="keep"','保留原属性','shield','outline',desk.busy)}
        ${btn('data-st-review="replace"','使用新属性…','check','primary',desk.busy)}</div></div>`;
    }
    const live=op.status==='running',ok=op.status==='done';
    return `<div class="st-receipt ${ok?'done':live?'working':'issue'}" role="status">
      <b>${icon(ok?'checkCircle':live?'clock':'info',17)}${ok?'已核实':live?'正在处理':op.status==='failed'?'未提交':'请到游戏内核对'}</b>
      <p>${esc(op.label)}</p><p>${esc(op.summary)}</p>${lines.length?stationLines(lines):''}
      ${!live?'<small>本次清单已失效。请重新读取后再选择。</small>':''}</div>`;
  }
  function stationDetail(q){
    const s=stationView,{row,offer}=stationFocus(q);
    if(q.operation)return stationResult(q);
    if(!row)return `<p class="st-muted">${q.station.items.length?'没有匹配的项目，请修改筛选条件。':q.id==='mail_list'?'收件箱为空。':'本次未找到对应项目。'}</p>`;
    const swap=q.id==='material_exchange';
    const expired=Date.now()>=q.station_expires;
    const title=q.id==='wash_free'&&row.group==='材料'?'背包盘点':stationMeta[q.id][5];
    const action=swap?'确认置换':offer?.label;
    const warn=row.blocked||(!row.offers.length?'没有可提交的选项。':'');
    return `<div class="st-intro"><b>${esc(row.name)}</b><span>${esc(row.sub)}</span></div>
      <h3>${title}</h3>${row.lines.length?stationLines(row.lines):'<p class="st-muted">没有明细。</p>'}
      ${swap&&row.offers.length?`<div class="st-target"><label>换成
          <select class="lx-select" data-st-target>${options([[-1,'请选择低阶目标'],...row.offers.map(o=>[o.index,o.label+' · '+o.detail])],s.target)}</select></label>
          <label>数量<input class="lx-input" data-st-count type="number" step="1" min="1" max="${offer?.limit||1}" value="${esc(s.count)}" ${disabled(!offer)}></label></div>
          ${offer?`<div class="st-sum" data-st-sum></div>`:''}`:''}
      ${q.id==='wash_free'&&row.lockable?.length>1&&offer?`<h3>锁定词条 · 至少留一项洗练</h3><div class="ot-checks">${row.lockable.map(x=>`<label class="v-check"><input type="checkbox" data-wlock value="${esc(x)}">${esc(({atk:'攻击',hpMax:'生命',mpMax:'魔法',phyDef:'防御',hit:'命中',dodge:'闪避',critical:'暴击',toughness:'韧性',lucky:'幸运',guardian:'守护',reHP:'回血',reMP:'回魔'})[x.replace(/Add$/,'')]||x)}</label>`).join('')}</div>`:''}
      <p class="st-note">${esc(row.note)}</p>
      ${warn?`<p class="st-warn">${esc(warn)}</p>`:`<div class="st-controls"><small data-st-clock></small>
        ${btn('data-st-open',action+'…',swap?'arrowRight':'check','primary',!canEdit()||!offer||expired)}</div>`}`;
  }
  function stationPanels(q){
    const s=stationView,visible=stationFilter(q);
    return `<div class="st-list" aria-label="可选项目">${visible.map(i=>{
      const r=q.station.items[i];
      return `<button type="button" data-st-row="${i}" aria-pressed="${i===s.row}" ${disabled(!!q.operation)}>
        <span><b>${esc(r.name)}</b><small>${esc(q.id==='wash_free'?r.sub.replace(/\s*·\s*[^·]*洗练\s*#\d+$/,''):r.sub)}</small></span>
        <em class="${r.offers.length?'enabled':''}">${esc(r.tag)}</em></button>`;
      }).join('')||'<p class="st-muted">没有可显示的项目。</p>'}</div>
      <article class="st-right">${stationDetail(q)}</article>`;
  }
  function stationPage(key,siblings=[]){
    const [title,mark,read,hint,placeholder]=stationMeta[key],q=scopedQuery(key);
    const s=stationView, issue=workIssue(), active=stationBusy();
    const selector=siblings.length>1?`<select class="lx-select st-siblings" data-tool aria-label="查询项目" ${disabled(active)}>${options(siblings.map(id=>[id,stationMeta[id]?.[0]||id]),key)}</select>`:'';
    const head=selector+(active?'':readBtn(key,q?.status==='done'?'重新读取':read));
    let content;
    if(q?.status==='done'&&q.station){
      if(s.id!==q.request_id)Object.assign(s,{id:q.request_id,group:'',only:false,term:'',row:-1,target:-1,count:1,scroll:0});
      if(key==='wash_free'&&growthWashGroup){
        Object.assign(s,{group:growthWashGroup,row:-1,target:-1,term:'',only:false,scroll:0});
        growthWashGroup='';
      }
      const groups=[...new Set(q.station.items.map(x=>x.group))];
      const off=disabled(!!q.operation);
      const washing=key==='wash_free';
      const tabs=['','法宝','灵符','羽毛','精魄','阵眼','材料',...groups];
      const washTabs=`<div class="wash-tabs">${[...new Set(tabs)].map(g=>{
        const fact=q.facts?.find(x=>x.label===g);
        return `<button type="button" data-wash-group="${esc(g)}" aria-pressed="${s.group===g}" ${off}>${esc(g||'全部')}${fact?`<small>${esc(fact.value)}</small>`:''}</button>`;
      }).join('')}</div>`;
      const last=q.last_operation;
      const receipt=last?.status==='done'&&!q.operation?`<div class="st-receipt done" role="status">
        <b>${icon('checkCircle',17)} 已核实 · 清单已自动更新</b><p>${esc(last.label||'')}${last.label?' · ':''}${esc(last.summary||'')}</p>
        ${last.lines?.length?stationLines(last.lines):''}</div>`:'';
      content=receipt+(washing?washTabs:stationFacts(q))+`<div class="st-filter">
        <label class="st-search">${icon('search',15)}<input data-st-find type="search" aria-label="筛选" placeholder="${placeholder}" value="${esc(s.term)}" ${off}></label>
        <select aria-label="分类" class="lx-select" ${washing?`hidden style="display:none"`:""} data-st-group ${off}>${options([['','全部分类'],...groups.map(g=>[g,g])],s.group)}</select>
        <label class="v-check"><input type="checkbox" data-st-only ${checked(s.only)} ${off}>只看可操作</label>
        </div><div class="st-panels">${stationPanels(q)}</div>`;
    }else if(q?.status==='done'){
      content=reportRows(q);
    }else{
      const reading=q?.status==='running';
      content=!q?pgBrief(key):`<div class="st-empty">${icon(mark,32)}<strong>${reading?'正在读取当前存档…':q?.status==='failed'?'读取失败':q?.status==='stopped'?'已停止读取':'尚未读取'+title}</strong>
        <p>${esc(q?.message||hint)}</p></div>`;
    }
    const info=desk.warning||(q?.operation?.status==='review'?'请在倒计时结束前选择保留或替换。':issue)||(!hasTool(key)?'当前引擎未提供此功能':q?.operation?'本页显示操作前清单，结果以核对记录为准。':q?.previous_unknown?'上次结果未核实，请先到游戏内确认。':hint);
    const bar=queryBar(key,{title,idle:`读取当前存档后，可查看并核对当前存档的「${title}」清单。`,done:q=>q.station&&q.status==='done'?`已读取当前存档，共 ${q.station.items.length} 项可核对。`:''});
    return card(mark,title,`<section class="${q?'station':'pg-station'}" data-station="${key}">${content}</section>`,head,
      msg(info,desk.warning?'dy-error':'')+(desk.uncertain||!activeProfile()?fallbackButtons():''),bar);
  }
  function stationCount(q){
    const input=$('[data-st-count]'),sum=$('[data-st-sum]');
    if(!input||!sum)return;
    const {row,offer}=stationFocus(q);
    if(!offer)return;
    const n=input.valueAsNumber;
    const valid=Number.isSafeInteger(n)&&n>=1&&n<=offer.limit;
    sum.textContent=valid?row.name+' × '+n+'　→　'+offer.label+' × '+n:'请输入 1 到 '+offer.limit+' 的整数';
    sum.classList.toggle('invalid',!valid);
    const button=$('[data-st-open]');
    if(button)button.disabled=!valid||Date.now()>=q.station_expires||!canEdit();
  }
  function stationClock(){
    clearTimeout(stationTimer);
    const q=runtime.boot?.query;
    if(!q?.station)return;
    const clock=$('[data-st-clock]');
    const review=q.operation?.status==='review';
    if(!review&&!clock)return;
    const seconds=Math.max(0,Math.ceil(((review?q.operation.expires:q.station_expires)-Date.now())/1000));
    if(clock)clock.textContent=review?seconds+' 秒':seconds?'清单有效 '+Math.floor(seconds/60)+':'+String(seconds%60).padStart(2,'0'):'清单已过期，请重新读取';
    if(!seconds){
      for(const el of $$('[data-st-open],[data-st-review],[data-st-submit]'))el.disabled=true;
      if(review&&!desk.busy)stationTimer=setTimeout(()=>{if(runtime.boot?.query===q){if(state.modal?.kind==='station')state.modal=null;void syncDaily();}},750);
      return;
    }
    stationTimer=setTimeout(stationClock,1000);
  }
  function stationAfter(){
    const q=runtime.boot?.query;
    const list=$('.st-list');if(list)list.scrollTop=stationView.scroll;
    stationCount(q);stationClock();
  }
  function stationRefresh(reset=true){
    const q=runtime.boot?.query,panels=$('.st-panels');
    if(!panels||!q?.station||q.operation)return;
    stationView.scroll=reset?0:$('.st-list').scrollTop;
    panels.innerHTML=stationPanels(q);
    stationAfter();
  }
  // 操作只绑定本次读取的报价，刷新、切换存档或成交后不可继续沿用。
  const quotePaths={
    market:['/api/market-execution/start','/api/market-execution/stop'],
    inventory:['/api/inventory-execution/start','/api/inventory-execution/stop']
  };
  const channel=(type,b=runtime.boot)=>b?.[type+'_execution']||{};
  const activeQuote=(b=runtime.boot)=>Object.keys(quotePaths).find(type=>
    ['checking','submitting','verifying'].includes(channel(type,b).record?.status));
  function quoteDock(){
    const type=activeQuote();
    if(!type)return '';
    return `<div class="v-running">${esc(channel(type).record.summary)}${btn(`data-q-stop="${type}"`,'停止','stop','outline sm',desk.busy)}</div>`;
  }
  let acknowledgedSale='';

  function canAcknowledgeSale(r){
    const q=scopedQuery('bag_warehouse');
    return r?.kind==='sell_material'&&r.status==='unknown'&&r.scope===scopeId(runtime.boot)&&q?.scope===r.scope&&q.status==='done'&&!!q.inventory_sale;
  }
  function quoteReceipt(type,kind){
    const r=channel(type).record;
    if(!r||(type==='inventory'&&r.kind!==kind)||r.scope!==scopeId(runtime.boot))return '';
    if(type==='inventory'&&r.kind==='sell_material'&&r.status==='unknown'&&r.id===acknowledgedSale)return '';
    const label=({done:'已核对',failed:'失败',unknown:'结果未明，请先回游戏核对',stopped:'已停止'})[r.status]||'处理中';
    return `<div class="st-receipt q-receipt ${r.status==='done'?'done':activeQuote()===type?'working':''}" data-q-status="${esc(r.status)}">
      <strong>${type==='market'?'黑市':'库存'} · ${label}</strong>　${esc(r.summary||'')}
      ${r.message?`<div>${esc(r.message)}</div>`:''}
      ${(r.facts||[]).map(x=>`<span>${esc(x.label)}：${esc(x.value)}</span>`).join('')}${type==='inventory'&&canAcknowledgeSale(r)?btn('data-q-ack-sale','已回游戏核对，关闭提示','','outline sm'):''}</div>`;
  }
  function quoteFor(action,id=''){
    const type=['buy','free_refresh'].includes(action)?'market':'inventory',ex=channel(type);
    const target=type==='market'?'black_market_status':['sell_material','use_potion','use_pack'].includes(action)?'bag_warehouse':'time_crystal';
    const q=scopedQuery(target);
    if(q?.status!=='done'||!ex.enabled||!ex.runner_available||!runtime.boot.real_only)return;
    const m={kind:'quote',type,id,action,request:q.request_id,scope:q.scope,body:{ack:ex.record?.status==='unknown'&&!(type==='inventory'&&ex.record?.kind==='sell_material'&&ex.record?.id===acknowledgedSale)},lines:[]};
    if(type==='market'){
      const v=q.market;
      if(!v||v.scope!==q.scope||v.consumed||!v.policy_id||!v.observed_at)return;
      const buy=action==='buy';
      if(buy){
        const x=v.offers.find(o=>o.id===id);
        if(!x||x.currency!=='灵魂'||!x.buyable||x.four_fold_ticket!==false||x.bought!==false||!x.eligible_now||!x.affordable||!x.has_slot_room||v.spirit<x.price)return;
        m.title='确认购买';m.subject=x.name+' × '+x.count;m.sub='花费 '+x.price+' 灵魂';
        m.lines=[['灵魂余额',v.spirit+' → '+(v.spirit-x.price)],['当前持有',x.inventory+' 件']];
        m.risk='只购买这一组商品，不使用点券或元宝。购买后不能撤销。';
      }else{
        if(v.free_known!==true||!(v.free_remaining>0))return;
        m.title='确认免费刷新';m.subject='更换本轮黑市商品';m.sub='今日免费次数 '+v.free_remaining+' → '+(v.free_remaining-1);
        m.risk='当前未购买的商品可能消失。没有免费次数时停止，不转为付费刷新。';
      }
      m.payload={scope:q.scope,action,shop_id:buy?id:null,policy_id:v.policy_id,observed_at:v.observed_at,confirm:true,acknowledge_unknown:m.body.ack};
    }else{
      const sale=action==='sell_material', potion=action==='use_potion'||action==='use_pack';
      if(!sale&&!potion&&action!=='use_time_crystal')return;
      const p=(sale||potion)?ex.sale_previews?.find(x=>x.id===id&&x.action===action):ex.preview;
      if(!p?.available||!p.fingerprint||p.scope!==q.scope||p.action!==action)return;
      m.title=sale?'确认出售':'确认使用';m.subject=p.label;m.sub=p.summary;
      m.risk=sale?'只出售背包中的这件物品，不动仓库。出售不可撤销。':action==='use_pack'?'只使用 1 件，不自动使用获得的道具，也不花点券。':potion?'消耗 1 瓶药水，不购买、不连续使用。':'实际消耗 1 个水晶，不购买、不连续使用。';
      if((potion||sale)&&p.limit>1){
        m.batch={max:Math.min(2147483647,p.limit),total:p.expected.bag_before,terms:p.expected.pack,gain:p.price,verb:sale?"出售":"使用"};
        m.subject=p.label.replace(/^(使用|出售) 1 个/,'');
        m.risk=sale?'仅出售背包所选数量，不动仓库。出售不可撤销，不自动重试。':'仅按所选数量提交一次，不购买、不自动重试。';
      }
      m.payload={scope:p.scope,action,fingerprint:p.fingerprint,confirm:true};
    }
    return m;
  }
  function quoteBtn(action,label,id=''){
    if(!quoteFor(action,id))return '';
    return btn(`data-q-open="${action}" data-q-id="${esc(id)}"`,label,'','outline sm',!canEdit());
  }
  function quotePanel(id,q){
    const market=id==='black_market_status';
    if(!market&&id!=='time_crystal')return '';
    const type=market?'market':'inventory',ex=channel(type),r=quoteReceipt(type,'use_time_crystal');
    if(!q||q.status!=='done')return r;
    if(!ex.enabled||!ex.runner_available)return r+msg('当前仅可查看，请核对账号与执行环境。');
    if(!market){
      const p=ex.preview;
      return r+`<div class="q-strip">${esc(p?.available?p.summary:q.crystal?p?.reason:'本次读数已使用，请重新读取。')}${quoteBtn('use_time_crystal','使用 1 个')}</div>`;
    }
    const v=q.market;
    if(!v||v.consumed)return r+msg('本轮报价已失效，请重新读取。');
    return r+`<div class="q-strip"><b>灵魂　${esc(v.spirit)}</b><span>免费刷新剩余 ${v.free_known?v.free_remaining:'待核对'} 次</span>${quoteBtn('free_refresh','免费刷新一次')}</div>
      <div class="q-grid">${(v.offers||[]).map(x=>`<div><span><strong>${esc(x.name)} × ${esc(x.count)}</strong><small>${esc(x.price)} ${esc(x.currency)} · 持有 ${esc(x.inventory??'—')}</small></span>
        ${quoteBtn('buy','购买',x.id)||`<small>${x.bought?'已购':x.currency!=='灵魂'||x.four_fold_ticket?'仅展示':!x.affordable?'余额不足':!x.has_slot_room?'格位不足':'不可购买'}</small>`}</div>`).join('')}</div>`;
  }
  function updateQuantity(input){
    const m=state.modal,b=m?.batch;
    if(!b)return;
    const n=Number(input.value),valid=/^[1-9][0-9]*$/.test(input.value)&&n<=b.max;
    let text='请输入 1 至 '+b.max+' 的整数';
    if(valid){
      const t=b.terms;
      const reward=!t?(BigInt(b.gain)*BigInt(n))+' 灵魂':t.mode==='weight'
        ?'随机获得 '+n+' 组，范围：'+Object.values(t.drops).map(x=>x.name+(x.sizes?' × '+x.sizes.join('/'):'')).join('、')
        :Object.values(t.drops).map(x=>x.name+' × '+(BigInt(x.qty)*BigInt(n))).join('、');
      text=b.verb+' '+n+' 件，剩余 '+(b.total-n)+' 件。预计获得：'+reward;
    }
    $('[data-use-result]').textContent=text;
    const ack=$('[data-st-ack]');
    ack.checked=false;ack.disabled=!valid;
    $('[data-st-submit]').disabled=true;
    input.setAttribute('aria-invalid',String(!valid));
    input.closest('.ly-use-qty').querySelectorAll('button').forEach(btn=>{
      btn.disabled=valid&&(btn.dataset.useStep==='-1'?n===1:n===b.max);
    });
  }
  document.addEventListener('input',e=>{
    if(e.target.matches('[data-use-qty]'))updateQuantity(e.target);
  });
  function quoteClick(target){
    if(target.closest('[data-q-ack-sale]')){
      const r=channel('inventory').record;if(canAcknowledgeSale(r)){acknowledgedSale=r.id;renderApp(false);}
      return true;
    }
    const adjust=target.closest('[data-use-step]');
    if(adjust&&state.modal?.batch){
      const field=$('[data-use-qty]'),max=state.modal.batch.max;
      const step=adjust.dataset.useStep;
      field.value=String(step==='all'?max:Math.max(1,Math.min(max,(Number(field.value)||0)+Number(step))));
      updateQuantity(field);
      return true;
    }
    const stop=target.closest('[data-q-stop]'),open=target.closest('[data-q-open]');
    if(stop){
      const type=activeQuote();
      if(type===stop.dataset.qStop&&!desk.busy)void syncDaily(quotePaths[type][1],'POST',{});
      return true;
    }
    if(open){
      const m=quoteFor(open.dataset.qOpen,open.dataset.qId);
      if(m&&canEdit()){state.modal=m;renderModal();}
      return true;
    }
    const m=state.modal;
    if(m?.kind!=='quote'||!target.closest('[data-st-submit]'))return false;
    if(!$('[data-st-ack]')?.checked||!canEdit())return true;
    const quantity=m.batch?Number($('[data-use-qty]')?.value):1;
    if(m.batch&&(!Number.isSafeInteger(quantity)||quantity<1||quantity>m.batch.max))return true;
    const latest=quoteFor(m.action,m.id);
    state.modal=null;renderModal();
    if(!latest||JSON.stringify(latest)!==JSON.stringify(m)){showToast('清单已变化，请重新读取并确认');return true;}
    void syncDaily(quotePaths[m.type][0],'POST',m.batch?{...m.payload,quantity}:m.payload);
    return true;
  }


  function stationDialog(m){
    const host=$('#lxOverlay');
    host.innerHTML=`<dialog class="lx-modal dy-dialog st-confirm" aria-label="${esc(m.title)}">
      <div class="lx-modal-head"><h2>${esc(m.title)}</h2><button class="lx-icon-btn" data-modal-close aria-label="关闭">×</button></div>
      <div class="lx-modal-body"><p>${esc(activeProfile()?.label)}</p>
        <div class="dy-confirm"><b>${esc(m.subject)}</b>${m.batch?`<div class="ly-use-qty"><label for="lyUseQty">${esc(m.batch.verb)}数量</label>
        <button type="button" data-use-step="-1" aria-label="减少一件" disabled>−</button>
        <input id="lyUseQty" class="lx-input" data-use-qty inputmode="numeric" value="1">
        <button type="button" data-use-step="1" aria-label="增加一件">＋</button>
        <button type="button" data-use-step="all">全部</button><small>可用 ${m.batch.max} 件</small></div>`:''}
        <p data-use-result aria-live="polite">${esc(m.sub)}</p>${stationLines(m.lines)}</div>
        <p class="st-warn">${esc(m.risk)}</p>
        ${m.body.ack?'<p class="dy-error">上次操作结果未知。如未在游戏中核实，请取消。</p>':''}
        <label class="v-check"><input data-st-ack type="checkbox">${m.body.ack?(m.type==='inventory'?'我已在游戏中核对上次实际结果，并确认本次操作':'我已核对上次未成功，并确认本次操作'):'我已核对存档、目标和消耗，确认只操作一次'}</label>
      </div><div class="lx-modal-foot">${btn('data-modal-close','取消')+btn('data-st-submit',m.title,'check','primary',true)}</div>
    </dialog>`;
    const dlg=$('dialog',host);
    dlg.addEventListener('cancel',()=>{state.modal=null;});dlg.showModal();
  }
  function stationClick(target){
    const el=target.closest('[data-st-row],[data-st-open],[data-st-submit],[data-st-review]');
    if(!el)return false;
    const q=runtime.boot?.query,s=stationView;
    if(!q?.station||s.id!==q.request_id||desk.busy||el.disabled||q.scope!==scopeId(runtime.boot))return true;
    if(el.hasAttribute('data-st-row')&&!q.operation){
      s.row=Number(el.dataset.stRow);s.count=1;
      s.target=q.id==='material_exchange'?-1:q.station.items[s.row]?.offers[0]?.index??-1;
      stationRefresh(false);return true;
    }
    const base={scope:q.scope,kind:q.id,request_id:q.request_id,confirmed:true};
    if(el.dataset.stReview&&q.operation?.status==='review'){
      const op=q.operation;
      if(op.expires<=Date.now())return true;
      const body={...base,decision:el.dataset.stReview,action:op.action};
      if(body.decision==='keep'){
        void syncDaily('/api/station','POST',body);return true;
      }
      state.modal={kind:'station',title:'替换为新属性',subject:op.label,sub:'原属性 → 新属性',
        lines:op.comparison.map(([k,a,b])=>[k,a+' → '+b]),risk:'确认后会用新属性覆盖旧属性，无法撤回。',body};
      renderModal();return true;
    }
    if(el.hasAttribute('data-st-open')){
      if(!canEdit()||q.operation||dirty()||Date.now()>=q.station_expires)return true;
      const {row,offer}=stationFocus(q),swap=q.id==='material_exchange';
      if(!offer)return true;
      const count=swap?$('[data-st-count]')?.valueAsNumber:1;
      if(!Number.isSafeInteger(count)||count<1||count>offer.limit)return true;
      const title=swap?'置换 '+count+' 件':offer.label;
      const subject=swap?row.name+' × '+count+' → '+offer.label+' × '+count:row.name;
      const locks=Array.from(document.querySelectorAll('[data-wlock]:checked'),e=>e.value);
      if(locks.length&&locks.length>=row.lockable.length){showToast('至少保留一个词条参与洗练');return true;}
      const risk={mail_list:'领取会同时删除这封邮件，无法撤销。其他邮件不受影响。',
        wash_free:row.note+' 使用一次免费额度，不自动购买。'+(locks.length?'锁定 '+locks.join('、')+'；对应消耗可能增加到 '+(1+locks.length)+' 倍。':'不锁词条。'),
        stove_recipes:'将消耗上列配方所需数量，仅炼制 1 次。不会自动购买或置换。',
        material_exchange:'只从背包扣除原料，等量换成低阶材料。不能反向置换。'}[q.id];
      const body={...base,index:offer.index,count,ack:!!q.previous_unknown};
      if(locks.length)body.locks=locks;
      state.modal={kind:'station',title,subject,sub:row.sub+(q.id==='mail_list'?' · '+row.note:''),lines:row.lines,risk,body};
      renderModal();return true;
    }
    if(el.hasAttribute('data-st-submit')){
      const m=state.modal;
      if(m?.kind!=='station'||!$('[data-st-ack]')?.checked)return true;
      state.modal=null;
      if(m.body.request_id!==q.request_id||m.body.scope!==q.scope||
         (m.body.decision?(q.operation?.action!==m.body.action||q.operation.status!=='review'||Date.now()>=q.operation.expires):
          (q.operation||!canEdit()||Date.now()>=q.station_expires))){
        renderApp();showToast('清单已变化或过期，请重新核对');return true;
      }
      void syncDaily('/api/station','POST',m.body);
    }
    return true;
  }
  function stationField(t){
    const s=stationView;
    if(t.matches('[data-st-ack]')){const submit=$('[data-st-submit]');if(submit)submit.disabled=!t.checked;return true;}
    if(t.matches('[data-st-find]'))s.term=t.value;
    else if(t.matches('[data-st-only]'))s.only=t.checked;
    else if(t.matches('[data-st-group]'))s.group=t.value;
    else if(t.matches('[data-st-target]')){s.target=Number(t.value);s.count=1;stationRefresh(false);return true;}
    else if(t.matches('[data-st-count]')){s.count=t.value;stationCount(runtime.boot?.query);return true;}
    else return false;
    s.row=-1;stationRefresh();return true;
  }
  function stationDock(){
    const q=runtime.boot?.query;
    if(!stationBusy())return '';
    const key=q.id,review=q.operation.status==='review';
    const route=state.route==='inspect'?extra.tool:
      state.route==='wash'?'wash_free':state.route==='mail'?'mail_list':
      state.route==='backup'&&gameSub.backup==='stove'?'stove_recipes':'';
    if(route===key)return '';
    return `<div class="v-running">${stationMeta[key][0]} · ${review?'等待你选择属性':'处理中…'}
      ${btn(`data-inspect="${key}"`,review?'去确认':'查看','arrowRight','outline sm',desk.busy)}</div>`;
  }
  function stationHistory(b){
    const rows=(b?.actions||[]).filter(a=>a.mode==='station'&&a.scope===scopeId(b));
    if(!rows.length)return '';
    return `<div class="st-history"><b>单次操作 · ${rows.length} 笔</b>
      ${rows.map(a=>`<details><summary>${esc(stamp(a.started_at))}　${esc(a.label)}　${esc(({done:'已核实',failed:'未提交',running:'处理中',unknown:'待核对'})[a.status]||'待核对')}</summary>
        <p>${esc(a.summary)}</p>${stationLines((a.rows||[]).map(r=>[r.title,r.detail]))}</details>`).join('')}</div>`;
  }


  function renderInspect(fixedId){
    const b=runtime.boot, tools=(b?.engine?.read_only_tools||[]).filter(t=>t.available&&t.id!=='material_exchange');
    const available=id=>tools.some(t=>t.id===id);
    const groups=reportGroups.map(item=>[item.label,...item.tools.filter(available)]).filter(g=>g.length>1);
    if(!groups.length)return softEmpty('book','暂无可用查询',esc(runtime.error||''));
    const selectedId=fixedId||(available(extra.tool)?extra.tool:groups[0][1]);
    const group=fixedId?['',fixedId]:groups.find(g=>g.includes(selectedId))||groups[0];
    const tool=tools.find(t=>t.id===selectedId);
    if(stationMeta[selectedId])return stationPage(selectedId,group.slice(1));
    let q=b.query?.id===tool.id && (tool.local_only || (scopeId(b)&&b.query.scope===scopeId(b)))?b.query:null;
    const versus=fixedId==='pvp_status'?REF_PVP_TABS.find(([id])=>id===state.route)?.[1]:'';
    if(versus&&q?.status==='done'){
      const pet=state.route==='brawl';
      q={...q,summary:versus+' · 只读战况',
        rows:(q.rows||[]).filter(x=>x.title.startsWith(versus)),
        facts:(q.facts||[]).filter(x=>x.label.startsWith('今日共享')||x.label.startsWith(pet?'灵宠乱斗':'斗神'))};
    }
    const issue=pendingChange() || (!tool.local_only && (!scopeId(b)||!activeProfile())?'请先选择账号与存档':!tool.local_only&&!b.engine.ready?'查询环境未就绪':'');
    const ownRun=q?.status==='running',otherRun=queryBusy()&&!ownRun?`其他页面正在读取：${b.query?.label||b.query?.id||''}`:'';
    const bar=queryBar(selectedId,{title:versus||tool.label,idle:tool.local_only?'读取本地活动日程与配置，不访问游戏账号。':'读取当前存档后查看本项查询结果。'});
    return `<section class="lx-board rt">

      <div class="rt-bar">${group.length===2?`<b>${esc(versus||tool.label)}</b>`:`<select data-tool class="lx-select" aria-label="查询项目">${group.slice(1).map(id=>`<option value="${id}" ${selected(id===tool.id)}>${id==='activity_calendar'?'活动排期':id==='main_stage_status'?'主线、蛮荒与十绝阵':esc(tools.find(t=>t.id===id).label)}</option>`).join('')}</select>`}
        <small>${esc(otherRun || issue || (tool.local_only?'仅本地配置':['black_market_status','time_crystal'].includes(selectedId)?'手动确认 · '+slotName(b.routine_scope.slot):'只读 · '+slotName(b.routine_scope.slot)))}</small>
        ${ownRun?'':`<button data-query="${tool.id}" title="${esc(tool.boundary)}" class="lx-btn primary sm" ${disabled(issue||desk.busy||queryBusy())}>${icon('refresh',14)}读取</button>`}
      </div>${bar}${desk.warning?`<p class="rt-empty dy-error">${esc(desk.warning)}</p>`:''}
      ${quotePanel(selectedId,q)}${q?reportRows(q):pgBrief(selectedId)}</section>`;
  }
  function releaseTaskKeys(a){
    const g=runtime.boot?.game_release||{};
    if(a.capability?.state!=='linked')return [];
    return (a.capability?.task_keys||[]).filter(k=>{
      const w=g.windows?.[k];
      return findTask(k)&&!blocked(k)&&w?.state==='open';
    });
  }
  function releaseRowSummary(a){
    const cap=a.capability||{};
    const labels=cap.state==='linked'?(cap.task_labels||[]):[];
    return stamp(a.start)+' — '+stamp(a.end)+(labels.length?' · 对应任务：'+labels.join('、'):'');
  }
  function releaseCapAction(a){
    const cap=a.capability||{}, keys=releaseTaskKeys(a);
    if(cap.state==='linked'){
      const note=esc(cap.note||'');
      const badge=keys.length
        ?`<small style="color:#2165b4;font-weight:700" title="${note}">可执行</small>`
        :`<small style="color:#2165b4" title="${note}">可执行任务 · 当前窗口未开放</small>`;
      const btns=keys.slice(0,3).map(k=>`<button type="button" class="lx-row-run" data-one="${esc(k)}" ${disabled(!canRun())} title="核对选项后执行：${esc(findTask(k)?.label||k)}">${icon('play',11)}执行</button>`).join('');
      const editable=keys.find(k=>{const t=findTask(k);return t&&fields(t,values(t)).some(o=>!fixed(t,o));});
      const setBtn=editable&&canEdit()?`<button type="button" class="lx-btn outline sm" data-open-task="${esc(editable)}" title="调整难度与选项">设置</button>`:'';
      return `<div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:flex-end;gap:5px">${badge}${btns}${setBtn}</div>`;
    }
    const label=cap.badge||(cap.state==='unknown'?'待核对':'未接入自动执行');
    return `<small title="${esc(cap.note||'')}">${esc(label)}</small>`;
  }
  function renderRelease(){
    const g=runtime.boot?.game_release||{},m=g.monitor||{},l=g.local_config||{},r=g.radar||{};
    const latest=m.current?.release||m.current||{},sync=g.last_config_sync,change=g.activity_ledger?.current?.change,off=l.official||{};
    const list=r.activities||[],issue=pendingChange(),locked=!!issue||desk.busy||!isConnected();
    const adapt=g.adaptation||{},adaptGroups=adapt.groups||[],candidates=adapt.candidates||[];
    const messages=[desk.warning,m.last_error,r.error,l.issue,l.stale?'表格过期，请同步配置':'',sync&&!sync.ok?('上次同步失败：'+(sync.message||'未确认更新')):''].filter(Boolean);
    const states=[['open','开放中'],['upcoming','即将开放'],['weekday_closed','今日关闭']];
    const view=list.filter(a=>a.status===extra.period);
    const counts={open:r.open_count,upcoming:r.upcoming_count};
    return `<section class="lx-board rt">
      <div class="rt-bar"><b>游戏版本　${latest.release_version?'v'+esc(latest.release_version):'未检测'}</b><small>${esc(issue||('最近检测 '+stamp(m.last_success_at)))}</small>
      <button data-check class="lx-btn outline sm" ${disabled(locked)}>${extra.action==='check'?'检测中…':'检查版本'}</button></div>
      <div class="rt-bar"><b>本地配置　${esc(l.version||'未安装')}</b><small>${esc(l.tables||0)} 张表${sync?.ok?` · ${sync.updated?'已同步':'已核对'} ${esc(sync.version||l.version||'')}${sync.release?` · 游戏 v${esc(sync.release)}`:''}`:(off.manifest?` · 已按清单 ${esc(off.manifest)} 核对`: '')}</small>
      <button data-update class="lx-btn primary sm" ${disabled(locked)}>${extra.action==='update'?'同步中…':'同步配置'}</button></div>
      ${off.manifest?`<div class="rt-bar"><b>官方资源清单　${esc(off.manifest)}</b><small>${off.release?'游戏 v'+esc(off.release)+' · ':''}${off.checked_at?'上次核对 '+esc(stamp(off.checked_at)):''}</small></div>`:''}
      ${messages.length?`<p class="rt-empty dy-error">${esc(messages.join(' · '))}</p>`:''}
      ${change?.kind==='changed'&&change.counts?`<details><summary>配置变动 · 新增 ${change.counts.added}　调整 ${change.counts.changed}　移除 ${change.counts.removed}</summary>${[['added','新增'],['changed','调整'],['removed','移除']].map(([k,v])=>(change[k]||[]).map(t=>infoRow(v,t.name)).join('')).join('')}</details>`:''}
      ${adapt.source?`<div class="rt-bar"><b>版本适配</b><small>${adaptGroups.map(k=>esc(k.label+' '+k.count+'关')).join(' · ')} · 待核验 ${adapt.candidate_count||0} 项</small></div>
      ${adapt.error?`<p class="rt-empty dy-error">${esc(adapt.error)}</p>`:''}
      ${adaptGroups.some(k=>k.added?.length)?`<details open><summary>已自动接入的新关卡</summary>${adaptGroups.flatMap(k=>(k.added||[]).map(s=>infoRow(k.label,s.mid+' '+s.name,'<small>已匹配现有规则</small>'))).join('')}</details>`:''}
      ${candidates.length?`<details open><summary>新增玩法候选 · 未启用自动执行</summary>${candidates.map(s=>infoRow((s.category?s.category+' · ':'')+s.mid+' '+s.name,s.reason,'<small>待核验</small>')).join('')}</details>`:''}`:''}
      <div class="rt-tabs">${states.map(([k,name])=>`<button data-period="${k}" class="lx-filter-chip ${k===extra.period?'is-active':''}">${name} <b>${counts[k]??list.filter(t=>t.status===k).length}</b></button>`).join('')}<small>配置日程 · 北京时间</small></div>
      ${(counts[extra.period]||0)>view.length?`<p class="rt-empty">仅显示前 ${view.length} 项</p>`:''}${view.map(a=>{
        return infoRow(a.name,releaseRowSummary(a),releaseCapAction(a));
      }).join('')||softEmpty('clock','暂无对应活动','')}
    </section>`;
  }
  function filterReport(){
    const rows=$$('[data-results] .rt-row');
    rows.forEach(row=>row.hidden=!row.textContent.toLowerCase().includes(extra.filter.toLowerCase()));
    const empty=$('[data-no-results]');
    if(empty)empty.hidden=rows.some(row=>!row.hidden);
  }
  function toolsClick(el){
    const btn=el.closest('[data-period],[data-open-task],[data-inspect],[data-check],[data-update],[data-query],[data-query-stop]');
    if(!btn)return false;
    const d=btn.dataset;
    if(d.period){extra.period=d.period;renderApp(false);}
    else if(d.openTask){
      const t=findTask(d.openTask);
      if(!t||blocked(t.key)){showToast('当前环境没有可用的对应任务。');return true;}
      if(t&&!blocked(t.key)){
        if(!canEdit())return true;
        state.modal={task:t,v:values(t)};renderModal();
      }
    }else if(d.inspect){
      if(desk.busy||auth.pending||auth.busy)return true;
      extra.tool=d.inspect;extra.filter='';state.route='inspect';
      history.replaceState(null,'','#/inspect');renderApp(false);
    }
    else if(desk.busy||dirty()||auth.pending||auth.busy||runtime.boot?.active_run||farmRunning())return true;
    else if(btn.hasAttribute('data-query-stop')&&queryBusy()){
      // 只停止按钮所对应且仍在执行的这一笔查询，过期按钮不误停新请求。
      const rid=btn.dataset.queryStop||'';
      if(!rid||rid!==runtime.boot.query.request_id)return true;
      void syncDaily('/api/queries/stop','POST',{request_id:rid});
    }else if(!queryBusy()){
      if(d.query){
        const tool=runtime.boot.engine.read_only_tools.find(t=>t.id===d.query&&t.available);
        if(!tool || (!tool.local_only&&!scopeId(runtime.boot)))return true;
        extra.filter='';
        void syncDaily('/api/queries','POST',{id:tool.id,scope:scopeId(runtime.boot)});
      }else{
        const update=btn.hasAttribute('data-update');
        extra.action=update?'update':'check';
        void syncDaily(update?'/api/game-release/sync-config':'/api/game-release/refresh','POST',{});
      }
    }
    return true;
  }


  const tb={tab:'story',map:'',stage:'',grade:'',order:'rank',camp:'0',pool:'',request:0,guide:null,key:'',error:''};
  const marks=()=>runtime.boot?.favorites||[];
  async function star(key,swap){
    if(!canEdit()||!findTask(key))return;
    const btn=$('[data-mark="'+key+'"]');
    desk.busy=true;
    if(btn)btn.disabled=true;renderApp();
    try{
      const r=await apiJson('/api/favorites',{method:'PUT',body:{key,revision:runtime.boot.daily_revision,...(swap?{swap,expected:marks()}:{on:!marks().includes(key)})}});
      if(!Array.isArray(r.favorites))throw Error('收藏未保存');
      runtime.boot.favorites=r.favorites;
    }catch(e){showToast(shortError(e));}
    finally{desk.busy=false;renderApp();}
  }
  function tbSelect(id,label,items,current){
    return `<label>${label}<select class="lx-select" data-pick="${id}">${items.map(([value,name])=>`<option value="${esc(value)}" ${selected(String(value)===String(current))}>${esc(name)}</option>`).join('')}</select></label>`;
  }
  function stageTabs(){
    return `<div class="rt-tabs">${[['story','主线关卡'],['daily','常用副本'],['elite','精英副本'],['advanced','绝煞副本'],['night','噩梦副本']].map(([id,title])=>`<button data-stage-tab="${id}" class="lx-filter-chip ${tb.tab===id?'is-active':''}">${title}</button>`).join('')}${btn('data-game-brush="main"','主线拾取设置','sliders','outline sm')}</div>`;
  }
  function joinDaily(t,compact=false){
    if(!t||t.paid)return '';
    const on=desk.plan.has(t.key);
    return `<label class="v-check ${compact?'plan-compact':'v-planned'}"><input type="checkbox" data-task-toggle="${esc(t.key)}" aria-label="${esc(shortTaskName(t))} 加入日常方案" ${checked(on)} ${disabled(selectionLocked()||!canEdit()||(!on&&blocked(t.key)))} title="${selectionLocked()?'勾选已锁定，请在一键日常解锁':''}">加入日常方案</label>`;
  }
  function shortcut(key){
    const t=findTask(key);
    return t?`<div class="rt-plan-actions">${joinDaily(t,true)}<button class="lx-row-run" data-locate="${key}">任务设置</button></div>`:'';
  }
  function queryLink(key){
    return runtime.boot?.engine?.read_only_tools?.some(t=>t.available&&t.id===key)?`<button data-preview="${key}" class="lx-btn outline sm">查看存档进度</button>`:'';
  }
  function renderStages(){
    const b=runtime.boot,c=b?.farm_catalog;
    let body='',qbar='';
    if(tb.tab==='story'){
      if(!c?.available||!c.maps?.length)return `<section class="lx-board rt">${stageTabs()}${softEmpty('map','暂无主线关卡数据','')}</section>`;
      const region=c.maps.find(m=>m.id===tb.map)||c.maps[0];
      const rows=c.stages.filter(s=>s.map_id===region.id);
      const active=rows.find(r=>String(r.mid)===tb.stage)||rows[0];
      const q=b.query?.id==='main_stage_status'&&b.query.scope===scopeId(b)&&scopeId(b)?b.query:null;
      const passes=q?.status==='done'?q.passes:{};
      const read= b.engine?.read_only_tools?.some(t=>t.available&&t.id==='main_stage_status');
      const reason=pendingChange()||(!scopeId(b)?'请选择存档':!read||!b.engine.ready?'查询未就绪':q?.status==='failed'?q.message||q.summary:q?.status==='done'?'读取于 '+stamp(q.ended_at):'');
      const ownRun=q?.status==='running';
      qbar=queryBar('main_stage_status',{title:'关卡设置',idle:'读取当前存档后可查看各关卡的累计通关次数。',done:'已读取当前存档并整理最新关卡进度。'});
      const source=(c.map_source||'').replace('cg_config_out_','');
      body=`<div class="tb-fields">${tbSelect('map','地图',c.maps.map(m=>[m.id,m.label]),region.id)}
        ${tbSelect('stage','关卡',rows.map(s=>[s.mid,s.mid+' · '+s.name]),active.mid)}
        <small>${esc(reason)}</small>${ownRun?'':`<button class="lx-btn primary sm" data-query="main_stage_status" ${disabled(!read||!canEdit()||!b.engine.ready||queryBusy())}>读取进度</button>`}</div>
        <div class="rt-sub">${esc(region.label)} · ${rows.length} 关 <small>${esc(source)}</small></div>
        <div class="tb-table"><div class="tb-tr tb-th"><span>关卡</span><span>普通首领</span><span>隐藏首领</span><span>累计通关</span></div>
        ${rows.map(s=>`<button data-mid="${s.mid}" class="tb-tr ${s.mid===active.mid?'tb-active':''}">
        <span>${s.mid}　${esc(s.name)}</span><span>${s.normal_boss?'有':'—'}</span><span>${s.hidden_boss?'有':'—'}</span>
        <span>${Number.isInteger(passes?.[s.mid])?passes[s.mid]+' 次':'未读取'}</span></button>`).join('')}</div>`;
    }else if(tb.tab==='daily'){
      body=desk.tasks.filter(t=>taskGroup(t)==='daily-dungeons'&&!['RUN_ELITE_FREE','RUN_ADVANCED_ELITE','RUN_NIGHTMARE_FREE'].includes(t.key))
        .map(t=>infoRow(shortTaskName(t),blocked(t.key)||t.note,shortcut(t.key))).join('');
    }else{
      const t=findTask(tb.tab==='elite'?'RUN_ELITE_FREE':tb.tab==='advanced'?'RUN_ADVANCED_ELITE':'RUN_NIGHTMARE_FREE');
      if(t){
        const v=values(t);
        const opts=fields(t,v).filter(o=>o.choices);
        body=`<div class="tb-fields">${opts.map(o=>`<label>${esc(o.label)}${picker(t,o,v[o.key])}</label>`).join('')}</div>
        <div class="rt-bar"><small>${esc(!scopeId(b)?'请先登录并选择存档':t.note)}</small>${t.key==='RUN_ELITE_FREE'&&v.mode==='sweep'?`<button data-options="RUN_ELITE_FREE" class="lx-row-run" ${disabled(!canEdit())}>逐关清单</button>`:''}
        ${shortcut(t.key)}</div>
        `;
      }
    }
    return `<section class="lx-board rt tb-stage">${stageTabs()}${qbar}${body||softEmpty('map','暂无可用副本','')}</section>`;
  }

  function guideTopic(){return state.route==='fun'&&gameSub.fun==='dispatch'?'fairy':state.route;}
  function loadGuide(){
    const route=guideTopic();
    if(!['fairy','wish'].includes(route)||!isConnected())return;
    const camp=route==='wish'?tb.camp:'0';
    const key=[route,camp,runtime.boot.game_release?.local_config?.version].join(':');
    if(key===tb.key)return;
    tb.key=key;tb.guide=null;tb.error='';
    const request=++tb.request;
    apiJson('/api/toolbox?topic='+route+'&camp='+camp).then(data=>{
      if(request===tb.request)tb.guide=data;
    }).catch(e=>{if(request===tb.request)tb.error=shortError(e);}).finally(()=>{
      if(request===tb.request&&route===guideTopic())renderApp(false);
    });
  }
  function renderGuide(){
    const g=tb.guide;
    if(!g)return `<section class="lx-board rt">${softEmpty('book',esc(tb.error||runtime.error||'读取配置中…'),'',tb.error?'<button data-reload-guide class="lx-btn outline sm">重新读取</button>':'')}</section>`;
    const wish=state.route==='wish',pools=g.pools||[];
    const pool=pools.find(p=>p.title===tb.pool)||pools[0];
    const rows=wish?[...(pool?.entries||[])]:(g.tasks||[]).filter(t=>!tb.grade||t.grade===tb.grade);
    if(wish&&tb.order==='rank')rows.sort((a,b)=>a.rank-b.rank);
    const filter=wish?tbSelect('camp','阵营',[['0','无阵营'],...[1,2,3,4].map(i=>[i,'阵营 '+i])],tb.camp)+tbSelect('pool','奖池',pools.map(p=>[p.title,p.title]),pool?.title)+tbSelect('order','排序',[['rank','推荐优先级'],['pos','原始位置']],tb.order):
      tbSelect('grade','任务等级',[['','全部等级'],...[...new Set(g.tasks.map(t=>t.grade))].map(s=>[s,s+' 级'])],tb.grade);
    const head=wish?['大愿望','小愿望 · 保底','首笔消耗','选择建议']:['任务','派遣条件','时长','奖励池'];
    const line=row=>{
      const items=wish? [row.reward.name+' × '+row.reward.count,row.base.name+' × '+row.base.count,
        (row.consumeSub==='spirit'?'灵魂':row.consumeSub)+' '+(row.consumeCosts[0]??'—'),row.suggest+' 次']:
        [row.grade+' · '+row.name,row.describe.split(String.fromCharCode(10)).join(' + '),row.cdText,
         row.rewards.map(group=>group.map(x=>x.name+' × '+x.count).join('、')).join(' / ')||'待核对'];
      return `<div class="tb-tr tb-entry">${items.map(x=>`<span>${esc(x)}</span>`).join('')}</div>`;
    };
    return `<section class="lx-board rt"><div class="tb-fields">${filter}
      <label>搜索<input class="lx-input" data-guide-find type="search" placeholder="${wish?'物品名称':'任务、条件或奖励'}"></label>
      ${queryLink(wish?'wish_pool':'fairy_dispatch')}</div>
      <div class="rt-sub">配置参考 · ${rows.length} 项 <small>${esc(g.version)} ${g.stale?' · 配置待同步':''}</small>${shortcut(wish?'RUN_WISH_POOL_REWARD':'RUN_FAIRY_REWARD')}</div>
      <div class="tb-table ${wish?'tb-wish':'tb-fairy'}"><div class="tb-tr tb-th">${head.map(h=>`<span>${h}</span>`).join('')}</div>
        ${rows.map(line).join('')}<p class="rt-empty" data-guide-zero ${rows.length?'hidden':''}>没有匹配项</p></div></section>`;
  }
  function bridgeClick(el){
    const btn=el.closest('[data-mark],[data-locate],[data-preview],[data-mid],[data-stage-tab],[data-reload-guide]');
    if(!btn)return false;
    if(auth.busy||desk.busy)return true;
    const d=btn.dataset;
    if(d.mark){void star(d.mark);return true;}
    if(d.locate){
      const t=findTask(d.locate);if(!t)return true;
      state.dailyTab=dailyTabOf(t);desk.group='';desk.query=t.label;state.taskFilter='all';state.route='daily';
      history.replaceState(null,'','#/daily');
    }else if(d.preview){
      extra.tool=d.preview;extra.filter='';state.route='inspect';history.replaceState(null,'','#/inspect');
    }else if(d.mid)tb.stage=d.mid;
    else if(d.stageTab)tb.tab=d.stageTab;
    else tb.key='';
    renderApp(!!d.mid);return true;
  }
  function bridgeChange(input){
    if(!input.matches('[data-pick]'))return false;
    const key=input.dataset.pick;
    if(['map','stage','camp','grade','pool','order'].includes(key))tb[key]=input.value;
    if(key==='map')tb.stage='';
    renderApp(false);
    if(key==='stage')$('.tb-active')?.scrollIntoView({block:'nearest'});
    return true;
  }


  /* 1.1 · 配置与确认分离。页面切换只读本机快照，不启动任何任务。 */
  const refView={brushTab:'main', common:'RUN_FOREST', dungeonKind:'elite', dungeonMid:30010, dungeonFirstClear:true, dungeonTimes:1, start:0, end:0, missing:false, waitOpen:false,
    draft:null, preference:null, bagKind:'全部', store:'warehouse', bagFind:'', bagLock:false, page:[0,0]};
  const FARM_WAITS=[['base_seconds','主图等待'],['boss_seconds','Boss 房等待'],['round_seconds','每回合之间']];
  const FIRST_CLEAR_64_WARNING='穹顶宫（第 64 关）首次通关曾被参考工具注释记录过封禁风险；本版已按要求开放该关首通，请自行确认风险，仅在明确同意时执行。';
  const FIRST_CLEAR_STATES={pending:'待开始',challenging:'挑战中',awaiting_sync:'已获胜，等待记录同步',confirmed:'首通已确认',failed:'挑战失败',unverified:'结果待核实',skipped:'已有通关记录，跳过首通',stopped:'已停止'};
  const waitNumber=value=>typeof value==='number'&&Number.isFinite(value)?String(Math.round(value*1000)/1000):'—';
  const waitSummary=d=>FARM_WAITS.map(([key,label])=>`${label} ${waitNumber(d[key])} 秒`).join(' · ');
  const REF_BRUSH_TABS=[['main','主线刷图'],['common','常用副本'],['clear','通关路线'],['dungeon','副本首通 · 刷图'],['elite','一键精英'],['advanced','一键绝煞'],['stones','万能强化石']];
  const farmRunning=()=>runtime.boot?.farm?.status==='running';
  const scopedQuery=id=>{
    const b=runtime.boot;
    return b?.query?.id===id&&scopeId(b)&&b.query.scope===scopeId(b)?b.query:null;
  };
  const mainStages=()=>runtime.boot?.farm_catalog?.stages||[];
  const hasTool=id=>runtime.boot?.engine?.read_only_tools?.some(t=>t.available&&t.id===id);
  const btn=(args,label,symbol='',kind='outline',off=false)=>`<button type="button" class="lx-btn ${kind}" ${args} ${disabled(off)}>${symbol?icon(symbol,15):''}${esc(label)}</button>`;
  const card=(mark,title,body,tail='',foot='',bar='')=>`<section class="lx-board ref-card v11">
    <header class="ref-card-head"><span class="ref-card-icon">${icon(mark,19)}</span><h1>${esc(title)}</h1><div class="v-tail">${tail}</div></header>
    <div class="v-body">${bar}${body}</div>${foot?`<footer class="v-foot">${foot}</footer>`:''}</section>`;
  const msg=(text,tone='')=>`<span class="v-msg ${tone}" role="status">${esc(text)}</span>`;
  const options=(items,value)=>items.map(([id,label,off])=>`<option value="${esc(id)}" ${selected(String(id)===String(value))} ${disabled(off)}>${esc(label)}</option>`).join('');
  const selectField=(id,label,items,value,off=false)=>`<label class="v-field"><span>${esc(label)}</span><select class="lx-select" data-vpick="${id}" ${disabled(off)}>${options(items,value)}</select></label>`;
  const accountBtn=()=>btn('data-route="account"','账号与登录','user','primary');

  const stoppingDaily=(b=runtime.boot)=>!!(b?.active_run&&(b.active_run.stop_requested||desk.stopPending===b.active_run.id));
  const stopDaily=()=>btn('data-stop',stoppingDaily()?'正在停止…':'停止任务','stop','outline',stoppingDaily());
  const stoppingFarm=(b=runtime.boot)=>!!(b?.farm?.status==='running'&&(b.farm.stop_requested||desk.stopPending===b.farm.id));
  const stopFarm=()=>btn('data-farm-stop',stoppingFarm()?'正在停止…':'停止刷图','stop','outline',stoppingFarm());
  const syncBtn=()=>btn('data-sync','刷新状态','refresh','outline sm',desk.busy);
  function workIssue(){
    const b=runtime.boot;
    return runtime.error||(desk.uncertain&&desk.warning)||(!isConnected()?'正在连接本机服务':desk.uncertain?'请先刷新核对':
      !scopeId(b)||!activeProfile()?'请先选择账号与存档':b.active_run?'日常任务执行中':farmRunning()?'主线刷图中':!playReady()?'请先载入当前账号':
      activeQuote()?'交易处理中，请等待核对完成':stationBusy()?'单次操作处理中，请等待核对完成':boatExecRunning()?'逐项兑换处理中，请先核对本批结果':boatExecUi.busy?'正在处理兑换操作…':
      queryBusy()?'读取中…':!b.engine?.ready?b.engine?.issues?.[0]||'引擎未就绪':
      auth.busy||auth.pending?'请先完成登录':desk.busy?'处理中…':'');
  }
  /* 全站存档读取状态栏：复用 growth.css 的 .dgr-record，各页把自身数据源映射成统一状态。 */
  const BAR_LABEL={idle:'待读取',running:'读取中',done:'已完成',failed:'未完成',stopped:'已停止',unknown:'未确认·先核对',stale:'上次读取'};
  function statusBar(o){
    const state=o.state||'idle';
    const tone=o.tone!==undefined?o.tone:({done:'good',failed:'warn',unknown:'warn',running:''}[state]??'muted');
    return `<div class="dgr-record lx-status ${tone}" data-lx-status="${esc(state)}" role="status"><div><strong>${esc(o.title)} · ${esc(o.label||BAR_LABEL[state]||state)}${o.kind?` · ${esc(o.kind)}`:''}</strong><p>${esc(o.text||'')}</p>${o.note?`<small>${esc(o.note)}</small>`:''}</div>${o.stop||''}</div>`;
  }
  const queryTool=id=>runtime.boot?.engine?.read_only_tools?.find(t=>t.id===id)||null;
  function queryFor(id,area){
    const b=runtime.boot,q=b?.query;
    if(!q||q.id!==id)return null;
    const tool=queryTool(id),sc=scopeId(b);
    // 只认当前账号存档 scope 的同一笔查询；local_only 查询不绑定存档。
    if(!tool?.local_only&&(!sc||q.scope!==sc))return null;
    if(area!==undefined&&q.area!==area)return null;
    return q;
  }
  const stopQueryBtn=q=>q?.request_id?`<button type="button" class="lx-btn sm" data-query-stop="${esc(q.request_id)}" ${disabled(desk.busy)}>停止本次</button>`:'';
  function queryBar(id,o={}){
    const b=runtime.boot,tool=queryTool(id),local=!!tool?.local_only,title=o.title||tool?.label||'存档查询',kind=local?'本地配置':'真实存档查询';
    const q=queryFor(id,o.area),running=b?.query?.status==='running'&&!q?b.query:null;
    const base={title,kind};
    if(!tool||!tool.available)return statusBar({...base,state:'blocked',label:'查询未就绪',text:tool?.issue||'当前引擎未提供这次查询，请检查游戏与配置。'});
    if(!local&&(!scopeId(b)||!activeProfile()))return statusBar({...base,state:'blocked',label:'未连接账号',text:'请先在「账号与登录」连接当前账号与存档，再读取本页。'});
    if(!local&&!b?.engine?.ready)return statusBar({...base,state:'blocked',label:'查询未就绪',text:(b?.engine?.issues||[]).join('；')||'真实查询环境尚未就绪，请检查游戏与配置。'});
    if(q?.status==='running')return statusBar({...base,state:'running',text:o.running||'正在处理当前存档。',note:local?'正在读取本地活动日程与配置，不访问游戏账号。':'正在连接当前账号与存档，读取游戏当前资料…',stop:stopQueryBtn(q)});
    if(q?.status==='done'){
      if(o.valid===false)return statusBar({...base,state:'failed',text:o.invalid||'本次返回的结果与当前存档不一致或已失效，请重新读取。'});
      const custom=typeof o.done==='function'?o.done(q):o.done;
      return statusBar({...base,state:'done',text:custom||'已读取当前存档并整理最新进度。',note:q.truncated?'已取得部分结果，完整内容以游戏内为准。':''});
    }
    if(q?.status==='failed')return statusBar({...base,state:'failed',text:q.message||q.summary||'本次查询未取得结果，请重新读取。'});
    if(q?.status==='stopped')return statusBar({...base,state:'stopped',text:q.summary||'已手动停止本次读取，没有采用本次结果；可重新读取。'});
    return statusBar({...base,state:'idle',text:(running?`其他页面正在读取「${running.label||running.id}」，本页尚未读取当前存档。`:'')+(o.idle||'读取当前存档后查看结果。')});
  }
  function queriesBar(ids,o={}){
    const list=ids.filter(Boolean),hit=list.map(id=>queryFor(id,o.area)).find(q=>q&&['running','done','failed','stopped'].includes(q.status));
    if(hit)return queryBar(hit.id,o);
    const pick=list.find(id=>queryTool(id))||list[0];
    return pick?queryBar(pick,o):'';
  }
  const nativeCmdText=cmd=>cmd&&cmd!=='read'?'真实游戏操作':'真实存档查询';
  function nativeBar(k,o={}){
    const title=o.title||(toolPages[k]?.[0])||'游戏工具',v=validTool(k),b=runtime.boot;
    if(!scopeId(b)||!activeProfile())return statusBar({title,state:'blocked',label:'未连接账号',kind:'真实存档查询',text:'请先在「账号与登录」连接当前账号与存档，再读取本页。'});
    if(!b?.engine?.ready)return statusBar({title,state:'blocked',label:'查询未就绪',kind:'真实存档查询',text:(b.engine.issues||[]).join('；')||'游戏环境尚未就绪，请检查游戏与配置。'});
    if(v?.busy){
      const action=v.cmd&&v.cmd!=='read';
      return statusBar({title,state:'running',label:action?'操作中':'读取中',kind:nativeCmdText(v.cmd),text:v.message||(action?'正在提交本次操作。':'正在处理当前存档。'),note:action?'已发送的请求不会因点击停止而撤销，请等待核对结果。':'正在连接当前账号与存档，读取游戏当前资料…',stop:v.id?'<button type="button" class="lx-btn sm" data-native-stop>停止本次</button>':''});
    }
    if(native.pending){
      if((native.pendingPage||currentTool())===k){
        const cmd=native.pendingCmd||'read',action=cmd!=='read';
        return statusBar({title,state:'running',label:action?'操作中':'读取中',kind:nativeCmdText(cmd),text:action?'正在提交本次操作。':'正在处理当前存档。',note:action?'已发送的请求不会因点击停止而撤销，请等待核对结果。':'正在连接当前账号与存档，读取游戏当前资料…'});
      }
      return statusBar({title,state:'idle',kind:'真实存档查询',text:`其他工具页正在处理「${toolPages[native.pendingPage]?.[0]||'存档'}」，本页尚未读取当前存档。`});
    }
    if(v?.ready){
      const action=v.cmd&&v.cmd!=='read';
      return statusBar({title,state:'done',kind:nativeCmdText(v.cmd),text:v.message||(action?'操作完成，结果已回读。':'已读取当前存档并整理最新进度。')});
    }
    if(v){
      const action=v.cmd&&v.cmd!=='read',stopped=/^已停止/.test(v.message||'');
      return statusBar({title,state:stopped?'stopped':'failed',kind:nativeCmdText(v.cmd),text:v.message||'未取得结果，请重新读取当前存档。'});
    }
    const view=native.view?.scope===scopeId(b)?native.view:null;
    const other=view?.busy&&view.page!==k?`其他工具页正在处理「${toolPages[view.page]?.[0]||'存档'}」，本页尚未读取当前存档。`:'';
    return statusBar({title,state:'idle',kind:'真实存档查询',text:other+(o.idle||'读取当前存档后查看结果。')});
  }
  function readBtn(id,label='读取进度'){
    if(!hasTool(id))return '';
    // 读取中由页面状态栏统一给出停止入口，原读取按钮不重复出现。
    if(queryFor(id)?.status==='running')return '';
    return btn(`data-query="${id}"`,label,'refresh','outline sm',!canEdit()||!runtime.boot?.engine?.ready||queryBusy());
  }
  function quickTools(ids){
    const items=runtime.boot?.engine?.read_only_tools||[];
    return ids.map(id=>items.find(t=>t.id===id&&t.available)).filter(Boolean)
      .map(t=>btn(`data-inspect="${esc(t.id)}"`,t.label,'search','outline sm')).join('');
  }
  function fallbackButtons(){
    if(desk.uncertain)return syncBtn();
    if(farmRunning())return stopFarm();
    if(runtime.boot?.active_run)return stopDaily();
    if(!scopeId(runtime.boot)||!activeProfile())return accountBtn();

    return '';
  }
  function resetView(b,old){
    const changed=scopeId(b)!==scopeId(old);
    if(changed){
      packing='';packKind='全部';
      desk.query='';extra.filter='';desk.logQuery='';desk.logKind='all';
      Object.assign(refView,{draft:null,preference:null,waitOpen:false,start:0,end:0,missing:false,common:'RUN_FOREST',dungeonKind:'elite',dungeonMid:30010,dungeonFirstClear:true,dungeonTimes:1,
        bagKind:'全部',store:'warehouse',bagFind:'',bagLock:false,page:[0,0]});
      state.modal=null;
    }
    if(b.query?.request_id!==old?.query?.request_id)refView.page=[0,0];
    const c=b.farm_catalog;
    if(!c?.available)return;
    const p=b.farm_preference||c.defaults;
    const createdDraft=!refView.draft||JSON.stringify(refView.preference)!==JSON.stringify(b.farm_preference)||!c.stages.some(r=>r.mid===refView.draft.mid);
    if(createdDraft){
      const prefPickup=p.pickup?structuredClone(p.pickup):{base:true,hero:p.loot!=="spiritPet",pet:true,spirit:true,drops:!["currency","spiritPet"].includes(p.loot),mode:"all",ids:[]};
      if(prefPickup.mode==='only')prefPickup.mode='all';
      prefPickup.ids=[];
      refView.draft={pickup:prefPickup,mid:p.mid,times:p.times,loot:p.loot,progress:p.progress,allow_supplies:false,first_clear:typeof p.first_clear==='boolean'?p.first_clear:null,
        base_seconds:p.base_seconds??c.defaults.base_seconds,boss_seconds:p.boss_seconds??c.defaults.boss_seconds,round_seconds:p.round_seconds??c.defaults.round_seconds};
      refView.preference=b.farm_preference;
    }
    const wasAutoFirst=refView.draft.first_clear!==true;
    if(b.query?.status==='done'&&b.query.id==='main_stage_status')autoFirstClear(refView.draft);
    // 默认方案第一次进入无记录已解锁关卡：默认只做首次挑战（重复 0 场），避免额外多打一场。
    if(createdDraft&&wasAutoFirst&&!b.farm_preference&&refView.draft.first_clear===true&&refView.draft.progress==='increase')refView.draft.times=0;
    if(b.farm?.status==='running'&&b.farm.config&&!b.farm.config.dungeon_kind){
      for(const k of Object.keys(refView.draft))if(b.farm.config[k]!==undefined)refView.draft[k]=b.farm.config[k];
    }
  }
  function lootAllowed(stage,id){
    return id==='boss'?stage.normal_boss:id==='hidden'?stage.hidden_boss:true;
  }
  function firstClearBlock(s){
    if(!s)return '请先选择关卡';
    if(s.first_clear_blocked)return '穹顶宫开启首通保护，不支持自动首通';
    const n=passNumber(s.mid);
    if(n===null)return '尚未读取到本关通关记录，请先读取进度';
    if(n>0)return '本关已有通关记录，重复挑战将跳过首通';
    if(s.mid>1){
      const prev=passNumber(s.mid-1);
      if(prev===null)return '尚未读取到前置关卡记录，请先读取进度';
      if(prev===0)return `前置第 ${s.mid-1} 关尚未通关，本关未解锁`;
    }
    return '';
  }
  function firstClearEligible(s){return !!s&&passNumber(s.mid)===0&&!firstClearBlock(s);}
  function firstClearPlan(d){return d?.first_clear===true?(d.times>0?`首通 1 场 + 重复 ${d.times} 场`:'仅首通 1 场（不重复）'):'';}
  function autoFirstClear(d){
    const s=mainStages().find(r=>r.mid===d?.mid);
    if(!s||!d||d.first_clear===false)return;
    if(passNumber(s.mid)===null)return;
    if(firstClearEligible(s)){d.first_clear=true;d.progress='increase';}
    else if(passNumber(s.mid)===0){d.first_clear=false;if(d.progress==='increase')d.progress='keep';}
    else{d.first_clear=false;if(passNumber(s.mid)>0&&!(Number.isInteger(d.times)&&d.times>=1))d.times=1;}
  }
  function setStage(mid){
    const d=refView.draft,s=mainStages().find(r=>r.mid===mid);
    if(!s||!d)return;
    const changed=s.mid!==d.mid;
    d.mid=s.mid;
    if(!lootAllowed(s,d.loot)){d.loot='small';d.pickup.base=true;showToast('本关无对应首领，已切换为仅小材料');}
    if(changed){
      d.first_clear=null;
      autoFirstClear(d);
      if(d.first_clear===true)d.times=0;
      else if(!(Number.isInteger(d.times)&&d.times>=1))d.times=1;
    }else autoFirstClear(d);
    if(s.first_clear_blocked&&d.progress==='increase'&&d.first_clear!==true){d.progress='keep';showToast('该关受首通保护，已切换为不增加进度');}
    if(d.first_clear!==true&&passNumber(s.mid)===0&&d.progress==='increase'){d.progress='keep';showToast('本关尚无通关记录：勾选「首次挑战（首通）」后才提交通关结算');}
  }
  const progressText=id=>id==='increase'?'通关结算 · 增加进度':'失败结算 · 不加进度';
  const stageTitle=s=>`${String(s.mid).padStart(2,'0')} · ${s.name}`;
  function passNumber(mid){
    const q=scopedQuery('main_stage_status'), n=q?.passes?.[mid];
    if(q?.status!=='done'||!Number.isInteger(n)||n<0)return null;
    if(runtime.boot?.farm?.started_at && !(Date.parse(q.ended_at)>Date.parse(runtime.boot.farm.ended_at)))return null;
    return n;
  }
  function farmError(){
    const d=refView.draft,s=mainStages().find(r=>r.mid===d?.mid);
    if(!s)return '请先选择地图与关卡';
    const fc=d.first_clear===true;
    if(!Number.isInteger(d.times)||d.times<(fc?0:1)||d.times>2147483647)return fc?'请输入有效的首通后重复次数（0 表示只首通）':'请输入有效的正整数次数';
    for(const [key,label] of FARM_WAITS){
      if(typeof d[key]!=='number'||!Number.isFinite(d[key])||d[key]<0||d[key]>300)return label+'须为 0–300 秒';
    }
    if(d.pickup&&!d.pickup.base&&!['boss','hidden'].includes(d.loot))return '请选择小怪关或 Boss 关';
    if(!lootAllowed(s,d.loot))return '该关卡不支持所选拾取范围';
    const n=passNumber(s.mid);
    if(fc){
      const block=firstClearBlock(s);
      if(block)return block;
      if(d.progress!=='increase')return '首次挑战使用通关结算，请重新勾选「首次挑战（首通）」';
      return '';
    }
    if(s.first_clear_blocked&&d.progress==='increase')return '本关开启首通保护';
    if(d.progress==='increase'&&n===0)return '本关尚无通关记录：请勾选「首次挑战（首通）」由工作台发起首次挑战';
    if(d.progress==='increase'&&n===null)return '尚未读取本关通关记录：开始前会核对，无记录时不会提交通关结算';
    if(s.mid>1&&passNumber(s.mid-1)===0)return '上一关尚未通关，请先核对进度';
    return '';
  }
  function farmReceipt(){
    const f=runtime.boot?.farm;
    if(!f?.id)return '';
    const active=f.status==='running',note=f.status==='done'?'已结束':f.status==='failed'?'失败':f.status==='stopped'?'已停止':'执行中';
    const fc=f.first_clear,fcOn=!!fc?.enabled;
    const plan=f.plan?.text?`<span class="ly-fc-plan">计划：${esc(f.plan.text)}</span>`:'';
    const fcNote=fcOn&&fc.state&&fc.state!=='not_applicable'?`<span class="ly-fc ly-fc-${esc(fc.state)}">首通 · ${esc(fc.label||FIRST_CLEAR_STATES[fc.state]||'待开始')}${fc.detail?' · '+esc(fc.detail):''}</span>`:'';
    const isDungeon=!!f.dungeon;
    const head=`${esc(f.stage?.name||(isDungeon?'副本刷图':'刷图'))} · ${note}　${f.completed} / ${f.total}${isDungeon?' 次':''}`;
    return `<div class="v-receipt ${f.partial?'v-partial':''}" role="status"><strong>${active?'':'上次 · '}${head}</strong>
      ${plan}${fcNote}<span>${esc(f.summary||f.error||'')}</span>${f.error&&f.summary?`<span class="ly-fc-error">原因：${esc(f.error)}</span>`:''}${active&&f.total>0?`<progress value="${f.completed}" max="${f.total}"></progress>`:''}</div>`;
  }
  function farmWaitSettings(d,off){
    const current=FARM_WAITS.map(([key,label])=>`<span>${label} <b data-wait-show="${key}">${waitNumber(d[key])}</b> 秒</span>`).join('<i>·</i>');
    const fields=FARM_WAITS.map(([key,label])=>`<label class="v-wait-field"><span>${label}</span><span class="v-wait-control"><input type="number" inputmode="decimal" min="0" max="300" step="any" value="${esc(d[key])}" data-vwait="${key}" ${disabled(off)}><i>秒</i></span></label>`).join('');
    return `<details class="v-wait-settings" data-wait-panel${refView.waitOpen?' open':''}><summary data-wait-toggle><span class="v-wait-title">等待间隔</span><span class="v-wait-current">${current}</span><span class="v-wait-edit">调整</span></summary><div class="v-wait-fields">${fields}<p class="v-wait-note">沿用原版默认：主图 40 秒、Boss 房 10 秒、每回合之间 5 秒。可设 0–300 秒（含小数），只调整操作节奏，不改变次数、掉落或结算方式。</p></div></details>`;
  }
  function mainPage(){
    const b=runtime.boot,c=b?.farm_catalog,d=refView.draft,stages=mainStages(),s=stages.find(r=>r.mid===d?.mid);
    if(!s||!c.available)return card('map','主线刷图',softEmpty('map',isConnected()?'暂无主线关卡数据':'正在加载关卡…',esc(runtime.error||'')),syncBtn());
    const off=!!(desk.busy||farmRunning()||b.active_run||queryBusy()||auth.busy||auth.pending);
    const n=passNumber(s.mid), q=scopedQuery('main_stage_status');
    const p=d.pickup, boss=['boss','hidden'].includes(d.loot);
    const fc=d.first_clear===true, fcBlock=firstClearBlock(s), fcCan=firstClearEligible(s), plan=firstClearPlan(d);
    const check=(id,name,on,lock=false)=>`<label class="v-check"><input type="checkbox" data-pick-flag="${id}" ${checked(on)} ${disabled(off||lock)}>${name}</label>`;
    const loots=[['boss','普通 Boss',!s.normal_boss],['hidden','隐藏 Boss',!s.hidden_boss]];
    const change=!b.farm_preference||Object.keys(d).some(k=>JSON.stringify(d[k])!==JSON.stringify(b.farm_preference[k]));
    const note=desk.warning||workIssue()||farmError()||(q?.status==='failed'?q.message||q.summary:'')||
      (n===null?'开始前将核对存档与前置关卡；未读取到通关记录时不会自动首通':n===0?(fc?`${plan} · 首通获胜并回读确认通关记录后，才会继续重复挑战`:(fcBlock||'勾选「首次挑战（首通）」可由工作台发起首次挑战')):`当前关卡累计通关 ${n} 次（重复挑战沿用通关结算）`);
    const firstNote=n===0
      ?(fc?`<p class="ly-first-note ly-first-ok" role="note"><b>首次挑战已启用。</b>工作台将真实创建副本、等待挑战时长、提交胜利结算，并回读同一账号同一存档的通关记录；只有回读确认通关记录增加后才继续重复挑战。首通单独计 1 场，不计入重复次数；失败、记录未同步或点击停止都不会继续刷。${s.mid===64?`<br><b>风险提示：</b>${esc(FIRST_CLEAR_64_WARNING)}`:''}</p>`
        :`<p class="ly-first-note" role="note">本关尚无通关记录，尚不能直接重复刷图。${fcBlock?`当前不可首通：${esc(fcBlock)}。`:'勾选「首次挑战（首通）」后，由工作台发起首次挑战并回读确认通关记录。'}</p>`)
      :'';
    const safeOff=!canEdit()||!b.engine.ready||!!farmError();
    const timesLabel=fc?'首通后重复次数':'执行次数', timesMin=fc?0:1;
    const firstCheck=n===0&&!s.first_clear_blocked?check('first_clear','首次挑战（首通）',fc,!fcCan):'';
    const body=`<div class="v-grid">
      ${selectField('map','地图',c.maps.map(m=>[m.id,m.label]),s.map_id,off)}
      ${selectField('mid','关卡',stages.filter(r=>r.map_id===s.map_id).map(r=>[r.mid,stageTitle(r)]),s.mid,off)}
      <label class="v-field"><span>${timesLabel}</span><div class="v-step"><button type="button" data-step="-1" aria-label="减少一次" ${disabled(off||d.times<=timesMin)}>−</button><input data-vtimes class="lx-input" type="number" required min="${timesMin}" step="1" value="${esc(d.times)}" aria-label="${timesLabel}" ${disabled(off)}><button type="button" data-step="1" aria-label="增加一次" ${disabled(off||d.times>=2147483647)}>＋</button></div></label>
      ${boss?selectField('loot','首领房间',loots,d.loot,off):'<div></div>'}
      <div class="farm-pick-grid" role="group" aria-label="刷图与拾取">
      ${firstCheck}
      ${check('clear','是否通关',fc||d.progress==='increase',fc)}
      ${check('base','刷小怪关',p.base)}
      ${check('boss','刷 BOSS 关',boss,!s.normal_boss&&!s.hidden_boss)}
      ${check('hero','人物经验',p.hero)}
      ${check('pet','宠物经验',p.pet)}
      ${check('drops','拾取掉落',p.drops)}
      ${check('spirit','拾取灵魂',p.spirit)}
      ${check('event','只捡强化石和活动道具',p.mode==='event',!p.drops)}
      </div></div>${firstNote}${farmWaitSettings(d,off)}${farmReceipt()}`;
    const foot=msg(note,desk.warning||farmError()?'dy-error':'')+`<div class="v-actions">${fallbackButtons()||(
      btn('data-farm-save',change?'记住刷图设置':'已保存','', 'outline',!change||!canEdit()||!!farmError())+
      btn('data-farm-go',fc?'首次挑战':'开始刷图','play','primary',safeOff))}</div>`;
    const bar=queryBar('main_stage_status',{title:'主线刷图',idle:'读取当前存档后可核对当前关卡的累计通关次数。'});
    return card('map','主线刷图',body,readBtn('main_stage_status')+btn('data-brush-help','说明','info','quiet sm'),foot,bar);
  }
  function routePage(){
    const rows=mainStages(),v=refView,q=scopedQuery('main_stage_status');
    if(!rows.length)return card('map','通关路线',softEmpty('map','关卡目录未就绪',''),syncBtn());
    const from=rows.find(r=>r.mid===v.start)||rows[0];
    const end=rows.find(r=>r.mid===v.end&&r.mid>=from.mid)||rows.at(-1);
    const inRange=rows.filter(r=>r.mid>=from.mid&&r.mid<=end.mid);
    const all=inRange.map(r=>[r,passNumber(r.mid)]),done=all.filter(([,n])=>n>0).length,unknown=all.filter(([,n])=>n===null).length;
    const toShow=all.filter(([,n])=>!v.missing||n===0);
    const next=all.find(([r,n])=>n===0&&!r.first_clear_blocked&&(r.mid===1||passNumber(r.mid-1)>0))?.[0];
    const groups=q?.status==='done'?q.first_groups||[]:[];
    const states=q?.status==='done'?q.record_states||{}:{};
    const groupStates=q?.status==='done'?q.first_states||{}:{};
    const prevBlocked=r=>r.mid>1&&passNumber(r.mid-1)===0;
    const canFirstClear=(r,n)=>n===0&&!r.first_clear_blocked&&(r.mid===1||(passNumber(r.mid-1)||0)>0)&&['missing','zero'].includes(states[r.mid]);
    const routeState=(r,n)=>{
      if(n===null)return states[r.mid]==='invalid'?'记录异常 · 待核对':'未读取';
      if(n>0)return `通关 ${n} 次`;
      if(states[r.mid]==='invalid')return '记录异常 · 待核对';
      const base=states[r.mid]==='zero'?'0 次':'无记录';
      if(prevBlocked(r))return base+' · 前置未通关';
      if(r.first_clear_blocked)return base+' · 首通保护';
      return base+' · 已解锁（可首次挑战）';
    };
    const groupState=(label,i,n)=>{
      const st=(groupStates[label]||[])[i];
      if(n>0)return n+' 次';
      if(st==='missing')return '无记录';
      if(st==='zero')return '0 次';
      if(st==='invalid')return '记录异常';
      return n===0?'0 次':'无记录';
    };
    const first=groups.length?`<section class="ly-first"><strong>副本首通记录</strong><span>仅显示本次读取的存档；无记录不等于已解锁，记录异常时需重新读取。</span>
       ${groups.map(([label,list])=>`<details><summary>${esc(label)} · 已通关 ${list.filter(([,n])=>n>0).length} / ${list.length}</summary>
       <div>${list.map(([name,n],i)=>`<span>${esc(name)} · ${groupState(label,i,n)}</span>`).join('')}</div></details>`).join('')}</section>`
      :`<section class="ly-first"><strong>副本首通记录</strong><span>本次读取未包含副本分组；无法据此判断是否已首通。</span></section>`;

    const opts=list=>list.map(s=>[s.mid,stageTitle(s)]);
    const body=`<div class="v-grid">${selectField('start','起始关卡',opts(rows),from.mid)}${selectField('end','目标关卡',opts(rows.filter(r=>r.mid>=from.mid)),end.mid)}</div>
      <div class="v-sub">${inRange.length} 关 · 已通关 ${done} · 未通关 ${all.length-done-unknown}${unknown?' · 待核对 '+unknown:''}
      <label><input type="checkbox" data-missing ${checked(v.missing)}> 只看未通关</label></div>
      <p class="ly-first-note ly-first-ok" role="note">无记录且已解锁的主线关卡可直接点「首次挑战」：工作台真实创建副本、等待挑战时长、提交胜利结算，并回读同一账号同一存档的通关记录，回读确认通关次数增加后才算首通。首通单独计 1 场，不计入重复次数；已有通关记录的关卡会跳过首通，沿用原重复挑战。穹顶宫（第 64 关）同样开放首次挑战，界面与确认框会显示封禁风险提示，请自行确认后执行。</p>
      ${next?`<div class="v-sub">下一关 · ${esc(stageTitle(next))} ${canFirstClear(next,passNumber(next.mid))?btn(`data-first-stage="${next.mid}"`,'首次挑战','play','quiet sm',farmRunning()||desk.busy):''}${btn(`data-to-main="${next.mid}"`,'查看关卡','arrowRight','quiet sm',farmRunning()||desk.busy)}</div>`:''}
      ${first}
      <div class="v-route">${toShow.map(([r,n])=>`<div class="v-track"><strong>${esc(stageTitle(r))}</strong><span>${esc(r.map_name)}</span>
        <span class="${n>0?'v-pass':''}">${esc(routeState(r,n))}</span>
        ${r.first_clear_blocked&&n===0?'<span>首通保护</span>':canFirstClear(r,n)?btn(`data-first-stage="${r.mid}"`,'首次挑战','play','quiet sm',farmRunning()||desk.busy):btn(`data-to-main="${r.mid}"`,'选此关','arrowRight','quiet sm',farmRunning()||desk.busy)}</div>`).join('')||softEmpty('map',unknown?'请先读取进度':'范围内没有未通关的关卡','')}</div>`;
    const bar=queryBar('main_stage_status',{title:'通关路线',idle:'读取当前存档后可查看路线内各关卡的累计通关次数。'});
    return card('list','通关路线',body,readBtn('main_stage_status'),msg(workIssue()||(q?.status==='failed'?q.message||q.summary:'')||'读取进度后可核对记录；可首通的关卡会显示「首次挑战」，首通确认后才继续重复挑战。')+fallbackButtons(),bar);
  }
  const commonList=()=>desk.tasks.filter(t=>(t.group_id==='daily-dungeons'||t.group_id==='weekly'||t.key==='RUN_FREE_MAZE')&&
    !['RUN_ELITE_FREE','RUN_ADVANCED_ELITE','RUN_TIME_ENERGY','RUN_FAIRY_FEED','RUN_PET_COLLECT'].includes(t.key)&& !/ARENA/.test(t.key));
  // 清单只负责编辑既有精英策略；保存仍由同一后端按实际关卡目录校验。
  function eliteChoices(t){
    return t.options.find(o=>o.key==='stage').choices.filter(x=>x.value!=='auto');
  }
  function sweepRows(t,v){
    const choices=eliteChoices(t);
    return String(v.sweep_list||'').trim().split(/[,，;；\r\n]+/).filter(Boolean).map(pair=>{
      const [id,n]=pair.trim().split(/\s*[:：]\s*/);
      const choice=choices.find(c=>String(c.value)===id);
      return {id,name:choice?.label?.replace(/^\d+\s*/,'')||id,n:Number(n)};
    });
  }
  const sweepTotal=rows=>rows.reduce((sum,r)=>sum+r.n*10,0);
  function sweepDialog(m){
    const rows=m.rows, total=sweepTotal(rows);
    const free=eliteChoices(m.taskInfo).filter(c=>!rows.some(r=>r.id===String(c.value)));
    const body=`<div class="v-add-row">
        <select data-add-id class="lx-select" aria-label="待添加关卡">${options(free.map(c=>[c.value,c.label]),'')}</select>
        ${btn('data-add-row','添加','plus','outline',!free.length)}
      </div>
      <section class="v-sweep-rows">${rows.map((r,i)=>`<div class="v-sweep-row">
        <span>${i+1}. ${esc(r.name)}</span>
        <input type="number" class="lx-input" min="0" max="2" step="1" required aria-label="${esc(r.name)}次数" title="每关 0 至 2 次，0 为跳过" data-row-count="${i}" value="${r.n}">
        ${btn(`data-up-row="${i}" aria-label="上移${esc(r.name)}"`,'↑','','quiet sm',i===0)}
        ${btn(`data-remove-row="${i}" aria-label="移除${esc(r.name)}"`,'移除','','quiet sm')}
      </div>`).join('')||'<p>未指定清单时，按起止关卡执行。</p>'}</section>
      <p class="v-sweep-amount">${rows.length} 关 · 预算 ${total} 点速通能量</p>
      <p>每关 0 至 2 次，0 为跳过。每次 10 点，只扫荡已通关关卡，不翻牌。应用后自动保存。</p>`;
    confirmDialog('逐关扫荡清单',body,rows.length?'应用清单':'使用范围选关');
    $('[data-vaccept]').disabled=total>1000||(rows.length>0&&total===0);
    if(total>1000)$('.v-sweep-amount').textContent+=' · 超过 1,000 点上限';
  }
  function sweepClick(el){
    const hit=el.closest('[data-sweep-edit],[data-add-row],[data-up-row],[data-remove-row],[data-vaccept]');
    if(!hit||hit.disabled||!canEdit())return false;
    if(hit.hasAttribute('data-sweep-edit')){
      const t=findTask('RUN_ELITE_FREE'),v=values(t);
      if(v.mode==='sweep'){
        state.modal={kind:'sweep',taskInfo:t,rows:sweepRows(t,v)};
        renderModal();
      }
      return true;
    }
    const m=state.modal;
    if(m?.kind!=='sweep')return false;
    const rows=m.rows,scroll=$('.lx-modal-body')?.scrollTop||0;
    if(hit.hasAttribute('data-vaccept')){
      const v=values(m.taskInfo);
      v.sweep_list=rows.map(r=>r.id+':'+r.n).join(',');
      v.sweep_budget=sweepTotal(rows);
      putEdit(m.taskInfo,v);state.modal=null;renderApp();return true;
    }
    if(hit.hasAttribute('data-add-row')){
      const id=$('[data-add-id]').value;
      const c=eliteChoices(m.taskInfo).find(x=>String(x.value)===id);
      if(c&&!rows.some(r=>r.id===id))rows.push({id,n:1,name:c.label.replace(/^\d+\s*/,'')});
    }else if(hit.hasAttribute('data-remove-row'))rows.splice(Number(hit.dataset.removeRow),1);
    else if(hit.hasAttribute('data-up-row')){
      const i=Number(hit.dataset.upRow);
      if(i>0&&i<rows.length)[rows[i],rows[i-1]]=[rows[i-1],rows[i]];
    }
    renderModal();
    const body=$('.lx-modal-body');body.scrollTop=hit.hasAttribute('data-add-row')?body.scrollHeight:scroll;
    if(hit.hasAttribute('data-add-row'))$('[data-add-id]').focus({preventScroll:true});
    return true;
  }
  const eliteLabel={stage:'起始关卡',end:'目标关卡',times:'每关次数',mode:'执行方式',pickup_seconds:'拾取前等待（秒）',round_ms:'两轮间隔（毫秒）',settle_extra_seconds:'结算前额外等待（秒）'};
  function eliteChoicesForField(o,v){
    if(o.key!=='end')return o.choices;
    return o.choices.filter(c=>c.value==='same'||(v.stage!=='auto'&&Number(c.value)>=Number(v.stage)));
  }
  function eliteFields(t,v){
    const sweep=t.key==='RUN_ELITE_FREE'&&v.mode==='sweep',list=sweep?sweepRows(t,v):[],custom=list.length>0;
    const visible=fields(t,v).filter(o=>custom?['mode','round_ms'].includes(o.key):o.key in eliteLabel);
    const items=visible.map(o=>{
      const choices=eliteChoicesForField(o,v);
      return `<label class="v-field"><span>${eliteLabel[o.key]}</span>${picker(t,{...o,choices},v[o.key],true)}</label>`;
    }).join('');
    return items+(sweep?`<div class="v-field ${custom?'':'v-wide'}"><span>逐关扫荡</span>
      ${btn('data-sweep-edit',custom?`${list.length} 关 · 预算 ${v.sweep_budget} 点 · 编辑清单`:'自选关卡与次数','list','soft',!canEdit())}</div>`:'')+
      (custom?`<div class="v-wide v-chips">${list.map(r=>`<span>${esc(r.name)} × ${r.n}</span>`).join('')}</div>`:'');
  }
  function eliteSummary(t,d){
    const custom=d.mode==='sweep'&&String(d.sweep_list||'').trim();
    if(custom)return [['执行方式','逐关扫荡'],['清单',sweepRows(t,d).map(r=>r.name+' × '+r.n).join('、')],['速通能量预算',d.sweep_budget+' 点'],['两轮间隔',d.round_ms+' 毫秒']];
    return fields(t,d).filter(o=>o.key in eliteLabel&&!(d.stage==='auto'&&o.key==='end')).map(o=>[eliteLabel[o.key],describe(o,d[o.key])]);
  }


  function taskFields(t,v){
    return fields(t,v).filter(o=>!fixed(t,o)).map(o=>`<label class="v-field ${o.type==='text'?'v-wide':''}"><span>${esc(o.label)}</span>${picker(t,o,v[o.key],true)}</label>`).join('');
  }
  function eliteIssue(v){
    if(v.stage==='auto'&&v.end!=='same')return '自动选关时，目标须设为同起始关';
    if(v.end!=='same'&&Number(v.end)<Number(v.stage))return '目标关卡不能早于起始关卡';
    return '';
  }
  function dungeonPage(elite=false,advanced=false){
    const b=runtime.boot,list=commonList(),t=elite?findTask('RUN_ELITE_FREE'):advanced?findTask('RUN_ADVANCED_ELITE'):list.find(x=>x.key===refView.common)||list[0];
    const title=elite?'一键精英':advanced?'一键绝煞':'常用副本';
    if(!t)return card('layers',title,softEmpty('layers','当前没有可用的副本',''),syncBtn());
    const v=values(t),on=desk.plan.has(t.key),p=b.clear_execution;
    const issue=elite?eliteIssue(v):blocked(t.key);
    const running=b.active_run,rec=receipt(b),row=rec?.tasks?.find(r=>r.key===t.key);
    const advancedFirst=advanced&&b.farm_catalog?.dungeon_kinds?.find(k=>k.key==='advanced')?.stages?.find(s=>Number(s.mid)===Number(v.stage));
    const modeHint=(elite||advanced)?(v.mode==='sweep'?'每次消耗 10 点速通能量，不翻牌':v.mode==='stone'?'场景只捡强化石，跳过其他掉落；结算后免费首翻，翻牌奖励全留':v.mode==='card'?'结算后只翻首张免费牌，不续翻':'只通关，不翻牌'):'';
    const problem=workIssue()||issue||(elite?(!p?.available?p?.reason||'精英策略未就绪':''):!on&&t.paid?'涉及点券，请先勾选':'');
    const info=issue||desk.warning||(running?`执行进度 ${running.completed} / ${running.total}`:problem||((elite||advanced)?'单独执行，不更改日常勾选':'只执行当前副本，不连带其他任务'));
    const opt=elite||advanced?'':selectField('common','副本',list.map(x=>[x.key,shortTaskName(x)]),t.key);
    const body=`<div class="v-grid ${elite||advanced?'v-elite-layout':''}">${opt}${elite||advanced?eliteFields(t,v):taskFields(t,v)}</div>
      ${elite?`<div class="v-sub">${v.mode==='sweep'&&String(v.sweep_list||'').trim()?'以逐关清单和预算为准':v.stage==='auto'?'自动只打最高可挑战的一关':v.end==='same'?'只打所选关卡':'按起止关顺序挑战，跳过未通关或次数已用完的关'} · ${modeHint}</div>`:
       advanced?`<div class="v-sub">只打所选关卡 · 每日共享免费宝箱 6 次 · ${modeHint} · 未首通时先核对首通记录</div>`:''}
      ${joinDaily(t)}
      ${row?`<div class="v-receipt"><strong>${running?'':'上次 · '}${esc(progress[row.status]||'待核对')}</strong><span>${esc(row.message||row.summary||'')}</span></div>`:''}`;
    const run=elite?btn('data-elite-go','执行精英','play','primary',!!problem||!canEdit()||p?.scope!==scopeId(b)):
      btn(`data-one="${esc(t.key)}"`,advanced?'执行绝煞':'单独执行','play','primary',!!problem||!canRun());
    return card(elite||advanced?'shield':'layers',title,body,(elite?btn('data-ref-tab="stones"','万能强化石','arrowRight','outline sm'):advancedFirst?btn(`data-ref-tab="dungeon" data-first-kind="advanced" data-first-mid="${esc(advancedFirst.mid)}"`,'首通设置','arrowRight','outline sm'):'')+btn(`data-options="${t.key}"`,'说明与设置','info','quiet sm'),
      msg(info,desk.warning||issue?'dy-error':'')+`<div class="v-actions">${(!activeProfile()||running||farmRunning()||desk.uncertain)?fallbackButtons():run}</div>`);
  }
  let rebirthVoteDraft={request:'',selection:[]};
  function rebirthNeedTarget(key){const t=findTask(key);if(key!=='RUN_REBIRTH_TRIAL'||!t)return false;const v=values(t);return v.mode!=='claim_only'&&!v.target_layer;}
  function rebirthVoteView(){
    const t=findTask('RUN_REBIRTH_TRIAL'),q=scopedQuery('rebirth_trial'),w=eventWindow('RUN_REBIRTH_TRIAL')||{};
    const limits=t?.rebirth_limits||{},vote=q?.rebirth?.vote;
    const names=limits.vote_names||[],max=Number(limits.vote_max)||0;
    const matching=q?.status==='done'&&vote?.period&&String(vote.period)===String(w.id)&&
      String(q.rebirth.period)===String(w.id)&&JSON.stringify(vote.names)===JSON.stringify(names)&&vote.max===max;
    const prior=(runtime.boot?.actions||[]).find(a=>a.action_id==='rebirth_vote'&&a.scope===scopeId(runtime.boot)&&String(a.period)===String(w.id)&&['done','unknown'].includes(a.status));
    const current=runtime.boot?.action?.action_id==='rebirth_vote'&&String(runtime.boot.action.period)===String(w.id)?runtime.boot.action:null;
    if(rebirthVoteDraft.request!==q?.request_id){rebirthVoteDraft={request:q?.request_id||'',selection:[]};}
    const allowed=!!(canEdit()&&!dirty()&&!auto.promise&&matching&&vote.status==='ready'&&w.challenge_state==='open'&&!prior&&max>0);
    return {q,w,names,max,vote,matching,prior,current,allowed};
  }
  function rebirthVotes(){
    const x=rebirthVoteView();
    if(!x.names.length)return '';
    const picked=rebirthVoteDraft.selection;
    const diagnostic=({server_refused:'服务器拒绝读取投票',marker_missing:'回包缺少投票标记 voteNum',marker_invalid:'投票标记 voteNum 格式异常',vote_shape:'投票票数 vote 未返回对象或数组',index_invalid:'候选编号或数量异常',count_invalid:'票数字段格式异常',consume_invalid:'读取回包消耗字段异常',read_failed:'投票读取请求失败'})[x.vote?.issue]||'';
    const status=x.current&&rebirthVoteRunning()?x.current.summary:x.prior?.status==='unknown'?'本期投票结果待核对，请在游戏内核对，不会重发。':
      x.prior?.status==='done'||(x.matching&&x.vote.status==='voted')?'本期已投票。':x.current?.status==='failed'?(x.current.message||'未提交，请重新读取资格。'):x.w.challenge_state!=='open'?'投票窗口未开放。':
      x.matching&&x.vote.status==='locked'?'通关第 '+x.vote.floor+' 层后可投票。':['failed','error'].includes(x.q?.status)?'投票读取失败，请重新读取。':x.q?.status==='done'&&(!x.matching||x.vote.status==='unknown')?(diagnostic||'投票期次或候选配置与当前官方活动不一致')+'，请重新读取；仍失败请在游戏内核对。':x.allowed?'请选择 1–'+x.max+' 项妖王，再确认投票。':'请先读取进度，核对当前投票状态。';
    return `<div class="rt-sub">下期妖王投票 <small>最多 ${x.max} 项 · 已选 ${picked.length}</small></div>
      <div class="v-sub">${esc(status)}</div><div class="v-actions">${readBtn('rebirth_trial','读取投票')}</div><div class="rebirth-rows">${x.names.map((name,i)=>{
        const on=picked.includes(i),n=x.matching&&x.vote.counts?.length===x.names.length?x.vote.counts[i]:null;
        const total=x.matching&&x.vote.counts?.length===x.names.length?x.vote.counts.reduce((a,b)=>a+b,0):0;
        const label=n===null?'待读取':n.toLocaleString()+' 票'+(total?' · '+(100*n/total).toFixed(1)+'%':'');
        const op=x.allowed?btn(`data-rebirth-vote-pick="${i}" aria-pressed="${on}"`,on?'已选':'选择',on?'check':'plus',on?'primary sm':'outline sm',!on&&picked.length>=x.max):'';
        return infoRow(name,label,op);
      }).join('')}</div><div class="v-actions">${x.allowed?btn('data-rebirth-vote-open','确认投票','check','primary sm',!picked.length):''}</div>`;
  }
  function rebirthVoteClick(target){
    const hit=target.closest('[data-rebirth-vote-pick],[data-rebirth-vote-open],[data-rebirth-vote-confirm]');
    if(!hit)return false;
    const x=rebirthVoteView();
    if(!x.allowed||hit.disabled)return true;
    if(hit.dataset.rebirthVotePick!==undefined){
      const i=Number(hit.dataset.rebirthVotePick),set=new Set(rebirthVoteDraft.selection);
      if(set.has(i))set.delete(i);else if(set.size<x.max&&Number.isInteger(i)&&i>=0&&i<x.names.length)set.add(i);
      rebirthVoteDraft.selection=[...set];renderApp(false);return true;
    }
    if(hit.hasAttribute('data-rebirth-vote-open')){
      const selection=[...rebirthVoteDraft.selection];
      if(!selection.length||selection.length>x.max)return true;
      state.modal={kind:'rebirthVote',request_id:x.q.request_id,period:x.vote.period,
        fingerprint:x.vote.fingerprint,selection,names:selection.map(i=>x.names[i])};
      renderModal();return true;
    }
    const m=state.modal;
    if(m?.kind!=='rebirthVote'||m.request_id!==x.q.request_id||m.period!==x.vote.period||m.fingerprint!==x.vote.fingerprint)return true;
    state.modal=null;rebirthVoteDraft={request:'',selection:[]};
    void syncDaily('/api/actions','POST',{id:'rebirth_vote',vote:{confirmed:true,request_id:m.request_id,
      period:m.period,fingerprint:m.fingerprint,selection:m.selection}});
    return true;
  }
  function rebirthVoteDialog(m,host){
    host.innerHTML=`<dialog class="lx-modal dy-dialog" aria-label="确认投票"><div class="lx-modal-head"><h2>确认投票</h2>
      <button class="lx-icon-btn" data-modal-close aria-label="关闭">×</button></div><div class="lx-modal-body">
      <p>将为下期轮回试炼选择以下妖王。提交后不可更改，本次仅提交一次。</p>
      <div class="dy-confirm"><strong>${esc(m.names.join('、'))}</strong></div></div>
      <div class="lx-modal-foot"><button class="lx-btn outline sm" data-modal-close>取消</button>
      <button class="lx-btn primary sm" data-rebirth-vote-confirm>确认投票</button></div></dialog>`;
    host.querySelector('dialog').showModal();
  }
  function renderRebirthTrial(){
    const t=findTask('RUN_REBIRTH_TRIAL'),w=eventWindow('RUN_REBIRTH_TRIAL')||{};
    if(!t)return card('shield','轮回试炼',softEmpty('shield','当前环境未提供轮回试炼','请检查游戏与配置。'));
    const v=values(t),limits=t.rebirth_limits||{},q=scopedQuery('rebirth_trial');
    const valid=!!(q?.status==='done'&&q.rebirth?.period&&String(q.rebirth.period)===String(w.id)&&String(limits.activity_id)===String(w.id));
    const windowText=kind=>{
      const label={open:'开放中',expired:'已结束',future:'尚未开放',weekday_closed:'今日未开放',unknown:'待核对'}[w[kind+'_state']]||'待核对';
      const start=w[kind+'_start'],end=w[kind+'_end'];
      return label+(start&&end?' · '+stamp(start)+' — '+stamp(end):'');
    };
    const levels=limits.reward_layers||[];
    const rewards=levels.map(layer=>{
      const name='第 '+layer+' 层奖励';
      const status=valid?q.rows?.find(r=>r.title===name)?.detail||'待核对':'待读取';
      return infoRow(name,status);
    }).join('');
    const issue=blocked(t.key)||(rebirthNeedTarget(t.key)?'请选择目标层数':'')||(!limits.configured?'轮回官方配置待同步':'')||(w.reward_only&&v.mode==='run_only'?'挑战期已结束，请改为领奖模式。':'');
    const facts=[['当前已通关',valid?q.rebirth.current+' 层':'待读取'],['本轮总分',valid?q.rebirth.total_score:'待读取'],
      ['官方最大层数',limits.configured?limits.official_max+' 层':'待同步'],['安全自动挑战上限',limits.configured?limits.challenge_max+' 层':'待同步']];
    const body=`<div class="rebirth-detail"><div class="rt-facts">${facts.map(([label,value])=>`<span>${esc(label)} <b>${esc(value)}</b></span>`).join('')}</div>
      <div class="rebirth-rows">${infoRow('挑战时间',windowText('challenge'))}${infoRow('领奖时间',windowText('reward'))}</div>
      <div class="rt-sub">执行设置</div><div class="v-grid">${taskFields(t,v)}</div>
      <div class="v-sub">${esc(limits.configured?'自动挑战最多第 '+limits.challenge_max+' 层，需战报或联机立即停止。'+(limits.vote_floor?' 通关第 '+limits.vote_floor+' 层可投票选择下期妖王，不影响本期挑战。':''):'官方配置未核实，不会执行。')}</div>
      ${joinDaily(t)}
      <div class="rt-sub">阶段奖励 · ${levels.length?levels.length+' 档':'待同步'}${valid?` <small>${stamp(q.ended_at)} 读取</small>`:''}</div>
      <div class="rebirth-rows">${rewards||softEmpty('gift','尚未同步阶段奖励','请先同步游戏配置。')}</div>${rebirthVotes()}</div>`;
    return card('shield','轮回试炼',body,readBtn('rebirth_trial','读取进度')+btn('data-options="RUN_REBIRTH_TRIAL"','说明与设置','info','quiet sm'),
      msg(issue||'与一键日常共用设置；单独执行不会连带其他任务。',issue?'dy-error':'')+
      `<div class="v-actions">${(!activeProfile()||desk.uncertain||farmRunning())?fallbackButtons():btn('data-one="RUN_REBIRTH_TRIAL"','单独执行','play','primary',!!issue||!canRun())}</div>`,
      queryBar('rebirth_trial',{title:'轮回试炼',valid:q?.status==='done'?valid:undefined,invalid:'读取结果与当前官方活动期次不一致，请同步配置并重新读取。'}));
  }
  // 仅在当前快照里选次数；确认前不落盘。
  let boatDraft=null;
  function currentBoat(){
    const q=scopedQuery('time_energy_exchange');
    return q?.status==='done'&&q.boat?.scope===q.scope&&q.boat.snapshot&&!q.boat.stale?q.boat:null;
  }
  function boatChoice(b){
    return {id:b.snapshot,scope:b.scope,counts:b.items.map(()=>0),filter:'all'};
  }
  function boatTotals(b,d){
    const spent=b.items.reduce((s,x,i)=>s+x.cost*d.counts[i],0);
    return {spent,issue:spent>b.energy?'时光能量还差 '+(spent-b.energy)+' 点，请减少次数或使用水晶。':''};
  }
  function rowRoom(b,d,i,spent){
    const r=b.items[i];
    if(!r.cap||r.cost<=0)return 0;
    return Math.max(0,Math.min(r.cap,Math.floor((b.energy-spent)/r.cost)+d.counts[i]));
  }
  function draftActions(b,d,t){
    return boatExecTrigger(b,boatExecSelection(b),t.issue||(!canEdit()?'当前操作未结束':''));
  }
  function fillEnergy(b,lock){
    const v=validTool('crystal'),busy=native.pending||v?.busy;
    if(busy)return msg(v?.message||'正在补充能量…')+btn('data-native-stop','停止','stop','outline sm',!v?.busy);
    if(b.crystals==null)return msg('暂未读到水晶数量');
    return `<span class="boat-refill">时光水晶 <b>${b.crystals}</b>
      <input class="lx-input" data-nnum="count" type="number" aria-label="使用水晶数量" min="1" step="1" value="1" max="${b.crystals}" ${disabled(lock||!b.crystals)}>
      ${btn('data-native-do="use"','补充能量','zap','outline sm',lock||!b.crystals)}</span>`;
  }
  function boatHint(d){
    const n=d.counts.filter(Boolean).length,total=d.counts.reduce((a,b)=>a+b,0);
    return n?`已选 ${n} 项 · 共 ${total} 次${n>1?' · 多项只能兑换次数':total>15?' · 连打最多 15 轮':' · 可在确认前核对明细'}`:
      '仅兑换可多选；兑换并执行每次限一项，逐轮核对。';
  }
  function boatInfo(b,d,t){
    if(t.issue)return t.issue;
    const unknown=b.items.filter(x=>x.cap==null).length;
    return unknown?unknown+' 项今日次数待核对，暂不可选。':'每枚时光水晶可补充 1 点时光能量。';
  }
  function boatBill(b,d,t){
    return `<div class="pg-track"><i style="width:${b.energy?Math.min(100,t.spent*100/b.energy):0}%"></i></div><div class="pg-bill">${b.items.map((r,i)=>d.counts[i]?`<span>${esc(r.name)} ×${d.counts[i]} · ${d.counts[i]*r.cost} 点</span>`:'').join('')||'输入兑换次数或点击「填满」，这里会显示明细。'}</div>`;
  }
  function boatPage(){
    const id='time_energy_exchange',q=scopedQuery(id),b=currentBoat();
    const tail=readBtn(id,b?'刷新':'读取存档');
    const bar=queryBar(id,{title:'时光之舟',idle:'读取当前存档后，可查看时光能量、水晶及各副本可补次数。',running:'正在处理当前存档。',
      done:()=>{const boat=currentBoat();return boat?`已读取当前存档：时光能量 ${Number.isFinite(boat.energy)?boat.energy:'—'} 点，${boat.items.filter(x=>x.cap>0).length} 个副本可补次数。`:'已读取当前存档并整理最新进度。';},
      valid:q?.status==='done'?!!b:undefined,invalid:'本次返回的时光之舟快照已失效，没有可提交的兑换额度；请重新读取当前存档。'});
    if(!b){
      const reading=q?.status==='running';
      const title=reading?'读取中':q?'尚未取得有效数据':'尚未读取';
      const note='读取当前存档后显示时光能量、水晶与各副本可补次数。';
      const empty=`<div class="dgr-empty boat-empty" role="status"><div class="dgr-empty-mark">${icon('moon',18)}</div>
        <strong>${title}</strong><p>${esc(note)}</p></div>`;
      return card('layers','时光之舟',boatExecNotice()+empty,'',fallbackButtons()+tail,bar);
    }
    if(boatDraft?.id!==b.snapshot||boatDraft.scope!==b.scope)boatDraft=boatChoice(b);
    const d=boatDraft,t=boatTotals(b,d),lock=!canEdit()||native.pending;
    const rows=b.items.map((r,i)=>{
      const n=d.counts[i],max=r.cap??0;
      const label=r.cap==null?'待核对':r.cap===0?r.reason:'可补 '+r.cap+' 次';
      const room=rowRoom(b,d,i,t.spent);
      const limit=!max?label:room<max?'受其余项目已选次数和剩余能量限制':r.today===max?'已达今日已用次数':r.week_max-r.week_used===max?'已达本周剩余额度':'受可用能量限制';
      return `<tr data-boat-row="${i}" ${d.filter==='ready'&&!max?'hidden':''} class="${n?'chosen':''}"><th scope="row">${esc(r.name)}</th><td>${r.cost}</td>
        <td>${r.week_max-r.week_used} / ${r.week_max}</td><td>${r.today??'—'}</td>
        <td class="${max?'ok':r.cap==null?'pending':''}">${esc(label)}</td>
        <td class="boat-qty"><input type="number" class="lx-input" min="0" max="${max}" step="1" required value="${n}" aria-label="${esc(r.name)}兑换次数" data-boat-count="${i}" ${disabled(lock||!max)}>
        <button type="button" data-boat-max="${i}" aria-label="${esc(r.name)}按能量填满" title="${esc(limit)}" ${disabled(lock||!room||room===n)}>${room?'填满 '+room:'—'}</button></td><td data-subtotal>${n*r.cost}</td></tr>`;
    }).join('');
    const body=`${boatExecNotice()}<div class="boat-head pg-energy"><span>时光能量 <b data-energy>${b.energy}</b></span>
      <span>消耗 <b data-spent>${t.spent}</b></span>
      <span>兑换后 <b data-left>${b.energy-t.spent}</b></span>
      ${fillEnergy(b,lock)}</div>
      <div data-pg-bill>${boatBill(b,d,t)}</div><div class="boat-picks"><span data-boat-hint>${boatHint(d)}</span>
      <label class="v-check"><input type="checkbox" data-boat-ready ${checked(d.filter==='ready')}>只看可补（${b.items.filter(x=>x.cap>0).length}）</label></div>
      <div class="pg-scroll"><table class="boat-table"><thead><tr><th>副本</th><th>单次能量</th><th>本周剩余</th><th>今日已用</th><th>可补次数</th><th>兑换次数</th><th>消耗</th></tr></thead>
      <tbody>${rows}</tbody></table></div>${d.filter==='ready'&&!b.items.some(x=>x.cap>0)?'<p class="rt-empty">暂无可补次数，取消筛选可查看各项原因。</p>':''}`;
    const foot=`<span class="v-msg ${t.issue?'dy-error':''}" role="status" data-boat-msg>${esc(workIssue()||boatInfo(b,d,t))}</span>
      <div class="v-actions">${fallbackButtons()}${btn('data-boat-clear','重置','','outline sm',lock)}
      <div data-boat-actions>${draftActions(b,d,t)}</div></div>`;
    return card('layers','时光之舟',body,msg(stamp(q.ended_at)+' 更新')+tail,foot,bar);
  }
  function editBoat(el){
    const b=currentBoat(),d=boatDraft;
    if(!b||!canEdit()||d?.id!==b.snapshot||d.scope!==b.scope)return;
    {
      const i=Number(el.dataset.boatCount),r=b.items[i],n=Number(el.value);
      if(!r?.cap||!el.validity.valid||!Number.isInteger(n)||n<0||n>r.cap){
        el.value=String(d.counts[i]||0);showToast('超出当前可补额度，已恢复原值');return;
      }
      d.counts[i]=n;
      const row=el.closest('tr');
      row.classList.toggle('chosen',n>0);
      row.querySelector('[data-subtotal]').textContent=n*r.cost;
    }
    const t=boatTotals(b,d),note=$('[data-boat-msg]');
    $('[data-spent]').textContent=t.spent;
    $('[data-left]').textContent=b.energy-t.spent;
    $('[data-pg-bill]').innerHTML=boatBill(b,d,t);
    note.textContent=boatInfo(b,d,t);
    note.classList.toggle('dy-error',!!t.issue);
    $('[data-boat-actions]').innerHTML=draftActions(b,d,t);
    $('[data-boat-hint]').textContent=boatHint(d);
    b.items.forEach((x,i)=>{
      const max=$('[data-boat-max="'+i+'"]'),room=rowRoom(b,d,i,t.spent);
      max.disabled=!room||room===d.counts[i];
      max.textContent=room?'填满 '+room:'—';
      max.title=room?'按剩余能量最多填 '+room+' 次':x.cap?'剩余能量不足':x.reason;
    });
  }
  const boatExecUi={busy:false,feedback:''};
  const BOAT_EXEC_RUNNING=new Set(['checking','submitting','verifying']);
  const BOAT_EXEC_STATUS={
    checking:{label:'准备中',tone:'running'},
    submitting:{label:'逐笔提交中',tone:'running'},
    verifying:{label:'回读核对中',tone:'running'},
    done:{label:'已核对完成',tone:'done'},
    unknown:{label:'结果未知 · 先核对',tone:'unknown'},
    failed:{label:'未提交',tone:'failed'},
    stopped:{label:'已停止',tone:'stopped'}
  };
  const boatExecData=(boot=runtime.boot)=>boot?.boat_execution||{};
  const boatExecRecord=(boot=runtime.boot)=>boatExecData(boot).record||null;
  const boatExecRunning=(boot=runtime.boot)=>BOAT_EXEC_RUNNING.has(boatExecRecord(boot)?.status);
  const boatExecMeta=r=>{
    const meta=BOAT_EXEC_STATUS[r?.status]||{label:'状态待核对',tone:'failed'};
    if(r?.mode!=='exchange_run')return meta;
    return ({checking:{...meta,label:'准备兑换并执行'},submitting:{...meta,label:'兑换与执行中'},verifying:{...meta,label:'执行与回读中'}})[r.status]||meta;
  };
  function boatExecSelection(b=currentBoat()){
    const d=boatDraft;
    if(!b||d?.id!==b.snapshot||d.scope!==b.scope)return null;
    const {spent,issue}=boatTotals(b,d);
    if(!spent||issue)return null;
    const counts=Object.fromEntries(b.items.map((r,i)=>[r.name,d.counts[i]]));
    const entries=b.items.map((item,i)=>({item,n:d.counts[i]})).filter(row=>row.n);
    return {entries,counts,steps:entries.reduce((sum,row)=>sum+row.n,0),spent,remaining:b.energy-spent,
      balance:b.energy,scope:b.scope,snapshot:b.snapshot};
  }
  function boatExecBlockReason(b=currentBoat(),sel=boatExecSelection(b),ex=boatExecData()){
    const boot=runtime.boot;
    if(!boot?.real_only)return '逐项兑换仅在真实模式可用；本次没有提交。';
    if(!ex.enabled)return '真实逐项兑换写入通道未启用；不会兑换。';
    if(!boot.engine?.ready)return '本机引擎尚未就绪；本次没有提交兑换。';
    if(boatExecRunning())return '本批兑换正在处理中，请先等待或停止并核对结果。';
    if(boatExecUi.busy)return '上一项兑换操作仍在处理中，请勿重复提交。';
    if(boot.active_run||farmRunning())return '有任务正在运行，请先停止并核对后再提交兑换。';
    if(queryBusy())return '正在读取存档，请等待读取结束后再提交兑换。';
    if(desk.busy||desk.uncertain||auth.busy||auth.pending)return workIssue()||'当前状态尚未核对，请先刷新。';
    if(!b||b.stale)return '请先刷新时光之舟。';
    if(!sel)return '请选择兑换次数。';
    return '';
  }
  function boatPlayIssue(sel){
    if(!sel)return '请选择副本和次数。';
    if(sel.entries.length!==1)return '兑换并执行每次只处理一个项目；请只保留一个项目的正次数，其余设为 0。';
    const n=sel.entries[0].n;
    if(!Number.isSafeInteger(n)||n<1||n>15)return '兑换并执行每次支持 1～15 轮，请调整这一个项目的次数。';
    return '';
  }
  function boatModeIssue(mode,b=currentBoat(),sel=boatExecSelection(b),ex=boatExecData()){
    if(mode==='exchange_run'){
      if(!ex.runner_available_run)return ex.issue_run||'兑换并执行执行器不可用；本次未提交。';
      return boatPlayIssue(sel);
    }
    if(!ex.runner_available)return ex.issue||'真实兑换执行器不可用；本次未提交。';
    return '';
  }
  const boatExecReady=(b=currentBoat(),sel=boatExecSelection(b),mode='exchange')=>!boatExecBlockReason(b,sel)&&!boatModeIssue(mode,b,sel);
  function boatExecNotice(){
    const ex=boatExecData(),r=ex.record,feedback=boatExecUi.feedback;
    if(!r&&!feedback&&!(ex.enabled&&!ex.runner_available))return '';
    let html='';
    if(r){
      const meta=boatExecMeta(r);
      const facts=(Array.isArray(r.facts)?r.facts:[]).filter(f=>f?.label!=='预算上限').map(f=>{
        if(f&&typeof f==='object')return `<span><small>${esc(f.label??'')}</small><b>${esc(f.value??'')}</b></span>`;
        return `<span>${esc(f)}</span>`;
      }).join('');
      html+=`<div class="boat-exec-notice is-${meta.tone}" role="status" data-boat-exec-notice data-boat-record-status="${esc(r.status||'unknown')}">
        <div class="boat-exec-notice-head"><span class="boat-exec-status"><i></i>${esc(meta.label)}</span><strong>${esc(r.summary||'')}</strong>${BOAT_EXEC_RUNNING.has(r.status)?btn('data-boat-stop','停止本批','stop','outline sm',boatExecUi.busy):''}</div>
        ${r.message?`<p class="boat-exec-detail">${esc(r.message)}</p>`:''}
        ${facts?`<div class="boat-exec-facts">${facts}</div>`:''}
      </div>`;
    }
    if(feedback)html+=`<div class="boat-exec-notice is-failed boat-exec-feedback" role="alert"><div class="boat-exec-notice-head"><span class="boat-exec-status"><i></i>需重新核对</span><strong>${esc(feedback)}</strong></div></div>`;
    else if(!r&&ex.enabled&&!ex.runner_available&&!ex.runner_available_run)html+=`<div class="boat-exec-notice is-failed" role="status" data-boat-exec-notice data-boat-record-status="unavailable"><div class="boat-exec-notice-head"><span class="boat-exec-status"><i></i>真实兑换暂不可用</span><strong>${esc(ex.issue||'当前未接入真实兑换执行器；本次未提交。')}</strong></div></div>`;
    return html;
  }
  function boatExecTrigger(b,sel,issue=''){
    const ex=boatExecData();
    if(!ex.enabled)return '';
    const base=issue||(!sel?'请先选择要兑换的次数':boatExecBlockReason(b,sel)),running=boatExecRunning(),retry=ex.record?.status==='unknown';
    const reason=base||boatModeIssue('exchange',b,sel,ex),playReason=base||boatModeIssue('exchange_run',b,sel,ex);
    const playLabel=running?'兑换并执行中…':retry?'核对后再执行':'兑换并执行';
    const exchangeLabel=running?'兑换处理中…':retry?'核对后再尝试':'仅兑换次数';
    return `<div class="boat-exec-actions">${btn(`data-boat-play-open ${playReason?`title="${esc(playReason)}"`:''}`,playLabel,'play','primary sm boat-exec-play',running||!!playReason)}${btn(`data-boat-exec-open ${reason?`title="${esc(reason)}"`:''}`,exchangeLabel,'shield','outline sm boat-exec-trigger',running||!!reason)}</div>`;
  }
  async function openBoatConfirm(mode='exchange'){
    const initial=currentBoat(),draft=boatDraft;
    if(!canEdit()||state.modal||!initial||draft?.id!==initial.snapshot||draft.scope!==initial.scope)return;
    const totals=boatTotals(initial,draft);
    if(totals.issue||!totals.spent)return;
    if(state.route!=='tools'||gameSub.tools!=='boat')return;
    if(boatExecUi.busy||state.modal)return;
    const play=mode==='exchange_run',b=currentBoat(),sel=boatExecSelection(b),ex=boatExecData();
    const reason=boatExecBlockReason(b,sel,ex)||boatModeIssue(play?'exchange_run':'exchange',b,sel,ex);
    if(reason){showToast(reason);return;}
    boatExecUi.feedback='';
    state.modal={kind:'boatConfirm',mode:play?'exchange_run':'exchange',ack:ex.record?.status==='unknown'};
    renderModal();
  }
  function boatConfirmDialog(m){
    const host=$('#lxOverlay'),b=currentBoat(),sel=boatExecSelection(b),ex=boatExecData();
    const play=m.mode==='exchange_run',mode=play?'exchange_run':'exchange';
    if(!b||!sel||!ex.enabled||!boatExecReady(b,sel,mode)){state.modal=null;host.replaceChildren();return;}
    const retry=m.ack===true&&ex.record?.status==='unknown',ready=boatExecReady(b,sel,mode)&&!boatExecUi.busy;
    const rows=sel.entries.map(({item,n})=>`<li><span class="boat-exec-item">${esc(item.name)}<em>× ${n} 次</em></span><span class="boat-exec-cost">${item.cost} × ${n} = <b>${item.cost*n}</b> 点</span></li>`).join('');
    const retryBlock=retry?`<div class="boat-exec-retry" role="alert">${icon('shield',16)}<div><strong>上一次结果未知，可能已有部分${play?'兑换或副本执行':''}成功。</strong><p>请先到游戏核对能量余额、${play?'项目周次数、今日次数与副本奖励':'各项目周次数与今日次数'}。只有您再次确认才会尝试提交，工作台不会自动重发。</p></div></div>`:'';
    const modeNote=play?`<div class="boat-exec-flow"><strong>这一次会实际进游戏打本</strong><p>共 ${sel.steps} 轮：每轮先兑换所选项目 1 次，再按当前账号已有配置执行 1 次，结束后回读次数与能量。不是只把次数买到账。</p></div>`:'';
    const warning=play?`<strong>这会真实扣除时光能量、增加兑换次数并立即执行副本。</strong><p>每轮兑换与执行都可能改变本周 / 今日次数、背包与奖励记录。中途异常可能已有部分兑换、执行或奖励领取成功；工作台只报告已核对结果，不会自动撤销或重发，实际余额与奖励以游戏内为准。</p>`:`<strong>这会真实扣除时光能量，并改变项目的本周 / 今日可兑次数。</strong><p>提交后不能由工作台自动撤销；中途失败也可能已有部分项目成功。实际余额与奖励以游戏内为准。</p>`;
    const ackText=play?`我已核对当前账号、存档、关卡配置与 ${sel.steps} 轮兑换执行明细，确认真实提交`:`我已核对当前账号、存档、兑换明细与次数，确认真实提交本批兑换`;
    host.innerHTML=`<dialog class="lx-modal dy-dialog boat-exec-dialog${play?' is-play':''}" aria-labelledby="boatExecTitle">
      <div class="lx-modal-head"><div><span class="boat-exec-eyebrow">${icon('shield',14)} ${play?'真实兑换并执行':'真实逐项兑换'}</span><h2 id="boatExecTitle">${retry?(play?'核对后再尝试兑换并执行':'核对后再尝试提交'):(play?'确认兑换并执行？':'确认兑换副本次数？')}</h2></div><button type="button" class="lx-icon-btn" data-modal-close aria-label="关闭">×</button></div>
      <div class="lx-modal-body">
        <div class="boat-exec-account"><span>${icon('user',15)} ${esc(activeProfile()?.label||'当前本机账号')}</span><small>仅向当前存档提交 · 快速变化时后端会拒绝整批</small></div>
        ${retryBlock}
        ${modeNote}
        <div class="boat-exec-section-title">${play?'本次执行明细':'本次兑换明细'} <span>${sel.steps} 次</span></div>
        <ul class="boat-exec-list">${rows}</ul>
        <div class="boat-exec-totals">
          <div><small>时光能量</small><b>${sel.balance} 点</b></div>
          <div><small>本批预计消耗</small><b>${sel.spent} 点</b></div>
          <div><small>提交成功后预计剩余</small><b>${sel.remaining} 点</b></div>
        </div>
        <div class="boat-exec-warning">${warning}</div>
        <label class="boat-exec-ack"><input type="checkbox" data-boat-ack ${checked(retry)}><span>${retry?'我已在游戏内核对上次结果，理解再次提交可能继续消耗或执行，确认按本次新明细尝试':ackText}</span></label>
      </div>
      <div class="lx-modal-foot"><button type="button" class="lx-btn outline sm" data-modal-close>取消，不提交</button><button type="button" class="lx-btn boat-exec-confirm" data-boat-accept ${disabled(!ready||!retry&&!m.ack)}>${icon(play?'play':'shield',15)}${retry?'已核对，再次尝试':(play?'确认兑换并执行 · '+sel.steps+' 轮':'确认真实提交 · '+sel.steps+' 笔')}</button></div>
    </dialog>`;
    const dialog=$('dialog',host);
    dialog.addEventListener('cancel',()=>{state.modal=null;});
    dialog.showModal();
  }
  async function startBoatExecution(){
    if(boatExecUi.busy||state.modal?.kind!=='boatConfirm')return;
    const m=state.modal,b=currentBoat(),sel=boatExecSelection(b),ex=boatExecData();
    const mode=m.mode==='exchange_run'?'exchange_run':'exchange';
    if(!m.ack||!boatExecReady(b,sel,mode))return;
    const ack=m.ack===true&&ex.record?.status==='unknown';
    const body={scope:sel.scope,snapshot:sel.snapshot,steps:sel.steps,spent:sel.spent,counts:sel.counts,remaining:sel.remaining,acknowledge_unknown:ack,mode};
    const beforeId=ex.record?.id||null;
    boatExecUi.busy=true;boatExecUi.feedback='';
    const trigger=$('[data-boat-accept]');if(trigger){trigger.disabled=true;trigger.textContent='正在确认…';}
    try{
      const data=await apiJson('/api/boat-execution/start',{method:'POST',body});
      if(!data.accounts||!data.boat_execution?.record)throw new Error('本机服务没有返回兑换核对记录，请刷新核对，不要立即重复提交。');
      boatDraft=null;state.modal=null;adoptBootstrap(data);
      showToast(mode==='exchange_run'?'已确认兑换并执行请求；请等待逐轮回读，结果未知时不要重试。':'已确认并提交启动请求；请等待逐笔核对，结果未知时不要重试。');
    }catch(e){
      let fresh=null;try{fresh=await apiJson('/api/bootstrap');}catch(_){fresh=null;}
      if(fresh?.accounts){boatDraft=null;adoptBootstrap(fresh);}
      else{desk.uncertain=true;desk.warning='无法确认兑换请求是否已启动；请恢复连接后刷新核对，不要重复提交。';}
      state.modal=null;
      const recordChanged=!!fresh?.boat_execution?.record&&fresh.boat_execution.record.id!==beforeId;
      boatExecUi.feedback=(recordChanged||(!fresh&&desk.uncertain))?'无法确认本次请求的结果：可能已启动或已提交。请恢复连接后刷新核对，不要重复提交。':shortError(e);
      showToast(boatExecUi.feedback);
    }finally{boatExecUi.busy=false;renderApp();}
  }
  async function stopBoatExecution(){
    if(boatExecUi.busy||!boatExecRunning())return;
    boatExecUi.busy=true;boatExecUi.feedback='';
    const stop=$('[data-boat-stop]');if(stop){stop.disabled=true;stop.textContent='正在停止…';}
    let message='';
    try{
      const data=await apiJson('/api/boat-execution/stop',{method:'POST',body:{}});
      if(!data.accounts||!data.boat_execution?.record)throw new Error('本机服务没有返回本批兑换的核对状态。');
      adoptBootstrap(data);
      const status=data.boat_execution.record.status;
      message=status==='unknown'?'已请求停止，但已到达提交边界；结果未知，请先到游戏核对，不要立即重试。':status==='stopped'?'已停止，本批没有提交真实兑换。':status==='done'?'本批已先完成，回读核对一致。':'已请求停止，仍在等待本批核对结束；请勿重复提交。';
    }catch(e){
      message=shortError(e);let fresh=null;try{fresh=await apiJson('/api/bootstrap');}catch(_){fresh=null;}
      if(fresh?.accounts){adoptBootstrap(fresh);if(boatExecRunning(fresh))message+=' 当前仍显示处理中，请稍后再停止。';}
      else{desk.uncertain=true;desk.warning='无法确认本批兑换是否仍在进行；请恢复连接后刷新核对，不要重复提交。';message+=' 无法确认本批是否仍在运行，请恢复连接后刷新核对。';}
    }finally{boatExecUi.busy=false;renderApp();if(message)showToast(message);}
  }

  function stonePage(){
    const b=runtime.boot,p=b?.clear_execution,id='elite_stone_status',q=scopedQuery(id);
    const ready=q?.status==='done',off=!!workIssue()||!canEdit()||!p?.available||p.scope!==scopeId(b);
    const facts=ready?q.facts:[],full=facts.some(f=>f.label==='距每日上限差额'&&f.value==='0 次');
    const remaining=Number.parseInt(facts.find(f=>f.label==='距每日上限差额')?.value,10);
    const cap=Number.isInteger(remaining)&&remaining>=0&&remaining<=4?remaining:4;
    const recent=receipt(b)?.tasks?.find(t=>t.key==='RUN_ELITE_FREE'&&t.options?.mode==='universal');
    const display=facts.length?facts.map(f=>[f.label,f.value]):[['今日已获取','待读取'],['万能强化石库存','待读取'],['距每日上限差额','待读取']];
    const body=`<div class="pg-port"><div class="pg-section"><h3>免费首翻 <small>${esc(ready?stamp(q.ended_at)+' · 查询快照':'读取进度不消耗挑战次数')}</small>${readBtn(id,ready?'刷新进度':'读取进度')}</h3>
      ${pgCards(display)}${q&&!ready?`<p>${esc(q.message||q.summary||'读取中…')}</p>`:''}</div>
      <div class="pg-section"><h3>本次获取</h3><label class="v-field"><span>最多尝试</span>
      <select class="lx-select" data-stone-limit ${disabled(off||full)}>${full?'<option>今日额度已用完</option>':[4,3,2,1].filter(n=>n<=cap).map(n=>`<option value="${n}">${n} 次</option>`).join('')}</select></label>
      ${recent?`<p>最近一轮 · ${esc(progress[recent.status]||'待核对')} · ${esc(recent.message||recent.summary||'请查看日志')}。请刷新进度核对最新库存。</p>`:''}
      <p>自动选已通关且有挑战次数的精英关。每天最多 4 次免费首翻，已有进度会扣除，实际获得数量以入包为准。</p>
      <p>不拾取场景掉落。保留全部翻牌奖励，不出售、不购买、不续翻。</p>
      ${btn('data-ref-tab="elite"','只捡场景强化石？前往一键精英','arrowRight','outline sm')}</div></div>`;
    const bar=queryBar(id,{title:'万能强化石',idle:'读取当前存档后可查看今日已获取、库存与距上限差额。',done:'已读取当前存档并更新今日免费首翻进度。'});
    return card('shield','万能强化石',body,'',msg(workIssue()||p?.reason||(full?'查询时已达上限，跨日后请刷新。':'独立执行，不更改日常任务或精英选关。'))+
      btn('data-stone-go','获取万能强化石','play','primary',off||full),bar);
  }
  const dungeonKinds=()=>runtime.boot?.farm_catalog?.dungeon_kinds||[];
  function dungeonKind(key){const list=dungeonKinds();return list.find(k=>k.key===key)||list[0];}
  function dungeonStage(kind,mid){const st=kind?.stages||[];return st.find(s=>s.mid===mid)||st[0];}
  function dungeonGroupPass(kind,mid){
    const q=scopedQuery('main_stage_status');
    if(q?.status!=='done'||!kind?.group_label)return null;
    const group=(q.first_groups||[]).find(([label])=>label===kind.group_label);
    const flags=q.first_states?.[kind.group_label];
    if(!group||!Array.isArray(flags)||group[1].length!==kind.stages.length||flags.length!==group[1].length)return null;
    const idx=kind.stages.findIndex(s=>s.mid===mid);
    if(idx<0)return null;
    return {state:flags[idx],count:group[1][idx][1]};
  }
  function dungeonRecord(kind,mid){
    if(!kind||kind.key==='pet_pve')return null;
    return dungeonGroupPass(kind,mid);
  }
  function recordForMid(mid){
    if(mid<=81)return {known:true,count:passNumber(mid)};
    for(const k of dungeonKinds()){
      if(k.key==='pet_pve')continue;
      if((k.stages||[]).some(s=>s.mid===mid)){const r=dungeonGroupPass(k,mid);return r?{known:true,count:r.count}:{known:false,count:null};}
    }
    return {known:false,count:null};
  }
  function dungeonPrevInfo(kind,stage){
    const prev=stage?.prev||[];
    const text=prev.length?prev.map(([pm,pn])=>`${pn}（${pm}）`).join('、'):'无';
    if(kind?.key==='pet_pve')return {missing:[],unknown:[],text};
    const missing=[],unknown=[];
    for(const [pm,pn] of prev){
      const r=recordForMid(pm);
      if(!r.known||r.count===null)unknown.push({mid:pm,name:pn});
      else if(r.count<=0)missing.push({mid:pm,name:pn});
    }
    return {missing,unknown,text};
  }
  function dungeonPlan(first,times){
    if(!Number.isInteger(times)||times<0||times>9999)return '重复次数须为 0–9999 的整数';
    if(first)return times>0?`先核对首通（无记录才挑战 1 场） + 重复 ${times} 场`:'仅首通（无记录才挑战 1 场，不追加重复）';
    if(times<1)return '不执行首通时，重复次数至少为 1';
    return `仅重复 ${times} 场（须已有通关记录）`;
  }
  function dungeonFirstPage(){
    const b=runtime.boot,c=b?.farm_catalog,kinds=dungeonKinds().filter(k=>Array.isArray(k.stages)&&k.stages.length);
    if(!c?.available||!kinds.length)return card('layers','副本首通',softEmpty('layers','副本首通目录未就绪',''),syncBtn());
    const kind=kinds.find(k=>k.key===refView.dungeonKind)||kinds[0],stage=dungeonStage(kind,refView.dungeonMid);
    const off=!!(desk.busy||farmRunning()||b.active_run||queryBusy()||auth.busy||auth.pending);
    const rec=dungeonRecord(kind,stage.mid);
    const prevInfo=dungeonPrevInfo(kind,stage);
    const fc=refView.dungeonFirstClear===true,times=refView.dungeonTimes;
    const timesOk=Number.isInteger(times)&&times>=0&&times<=9999;
    const plan=dungeonPlan(fc,times);
    let statusText,err='';
    if(rec){
      if(rec.count>0)statusText=`已有通关记录（${rec.count} 次）`;
      else if(rec.state==='invalid')statusText='记录异常';
      else statusText=rec.state==='zero'?'0 次（可首次挑战）':'无记录（可首次挑战）';
    }else statusText=fc?'将在开始时只读核对（已有记录跳过首通，无记录才首通）':'将在开始时只读核对已有通关记录';
    if(rec&&rec.state==='invalid')err='本关通关记录格式异常，暂不可执行刷图';
    else if(!timesOk||(!fc&&times<1))err=plan;
    else if(!fc&&rec&&rec.count===0)err='本关尚无通关记录；请先勾选首次挑战，首通确认后再重复';
    else if(prevInfo.missing.length)err=`前置未通关：${prevInfo.missing.map(x=>x.name+'（'+x.mid+'）').join('、')}；请先完成前置`;
    else if(prevInfo.unknown.length)err='尚未读取到前置关卡记录，请先点「读取进度」';
    const meta=[`前置关卡：${prevInfo.text}`,stage.need_level>1?`等级要求：角色等级 ≥ ${stage.need_level}`:''].filter(Boolean).join(' · ');
    const skippedHint=fc&&rec&&rec.count>0?'；已有通关记录时自动跳过首通，再执行重复次数':'';
    const note=desk.warning||workIssue()||err||`计划：${plan}${skippedHint}（每场核对次数与免费额度；不领取掉落/宝箱、不翻牌、不购买次数）`;
    const safeOff=!canEdit()||!b.engine.ready||!!err;
    const min=fc?0:1;
    const stepDown=off||!Number.isInteger(times)||times<=min,stepUp=off||!Number.isInteger(times)||times>=9999;
    const actionLabel=fc?(times>0?'首通并刷图':'开始首通'):'开始刷图';
    const body=`<div class="v-grid">
      ${selectField('dkind','副本类型',kinds.map(k=>[k.key,k.label]),kind.key,off)}
      ${selectField('dmid','关卡',kind.stages.map(s=>[s.mid,s.name+'（'+s.mid+'）']),stage.mid,off)}
      <div class="v-field"><span>重复次数${fc?'（首通确认后）':''}</span><div class="v-step"><button type="button" data-dungeon-step="-1" aria-label="减少一次" ${disabled(stepDown)}>−</button><input data-dungeon-times class="lx-input" type="number" min="${min}" max="9999" step="1" value="${esc(times)}" aria-label="副本重复次数" ${disabled(off)}><button type="button" data-dungeon-step="1" aria-label="增加一次" ${disabled(stepUp)}>＋</button></div></div>
      <div class="v-wide"><label class="v-check"><input type="checkbox" data-dungeon-first ${checked(fc)} ${disabled(off)}>先执行首次挑战（已有通关记录时自动跳过）</label></div>
      <div class="v-wide v-sub">记录状态：<b>${esc(statusText)}</b>${meta?' · '+esc(meta):''}</div>
      <p class="v-wide ly-first-note" role="note">${esc(kind.note)}</p>
      </div>${farmReceipt()}`;
    const foot=msg(note,desk.warning||err?'dy-error':'')+`<div class="v-actions">${fallbackButtons()||btn('data-dungeon-go',actionLabel,'play','primary',safeOff)}</div>`;
    const bar=queryBar('main_stage_status',{title:'副本首通与刷图',idle:'用于核对副本记录和前置；开始前引擎仍会只读核对，未取得实际通关确认不会追加重复。'});
    return card('layers','副本首通与刷图',body,readBtn('main_stage_status'),foot,bar);
  }
  function renderBrush(){
    const tab=refView.brushTab;
    const body=tab==='stones'?stonePage():tab==='common'?dungeonPage():tab==='elite'?dungeonPage(true):tab==='advanced'?dungeonPage(false,true):tab==='clear'?routePage():tab==='dungeon'?dungeonFirstPage():mainPage();
    const nav=`<nav class="ot-tabs" style="padding:0 18px;margin-top:6px" aria-label="一键刷图">${REF_BRUSH_TABS.map(([id,label])=>`<button type="button" data-ref-tab="${id}" aria-pressed="${id===tab}">${esc(label)}</button>`).join('')}</nav>`;
    // The card owns the common workspace; the selected tab names its specific operation.
    const workspace=body.replace(/(<h1[^>]*>)[\s\S]*?(<\/h1>)/,'$1一键刷图$2');
    return workspace.includes('</header>')?workspace.replace('</header>','</header>'+nav):nav+workspace;
  }
  function brushChange(e){
    const t=e.target,k=t.dataset.vpick,value=t.value,d=refView.draft;
    if(t.matches('[data-dungeon-first]')){
      refView.dungeonFirstClear=t.checked;
      if(!refView.dungeonFirstClear&&!(Number.isInteger(refView.dungeonTimes)&&refView.dungeonTimes>=1))refView.dungeonTimes=1;
      renderApp();return true;
    }
    if(t.matches('[data-pick-flag]')&&d){
      const id=t.dataset.pickFlag,on=t.checked,p=d.pickup;
      if(id==='clear'){
        const stage=mainStages().find(r=>r.mid===d.mid);
        if(!on){d.progress='keep';d.first_clear=false;}
        else if(stage?.first_clear_blocked){d.progress='keep';d.first_clear=false;showToast('该关受首通保护，不能选择增加进度');}
        else if(passNumber(d.mid)===null){d.progress='keep';showToast('尚未读取本关通关记录，请先读取进度');}
        else if(passNumber(d.mid)===0){
          const block=firstClearBlock(stage);
          if(block){d.progress='keep';d.first_clear=false;showToast(block);}
          else{d.first_clear=true;d.progress='increase';if(!(Number.isInteger(d.times)&&d.times>=0))d.times=0;showToast('本关尚无通关记录，将先执行首次挑战');}
        }else d.progress='increase';
      }
      else if(id==='first_clear'){
        const stage=mainStages().find(r=>r.mid===d.mid);
        if(!on){d.first_clear=false;d.progress='keep';}
        else{
          const block=firstClearBlock(stage);
          if(block){d.first_clear=false;d.progress='keep';showToast(block);}
          else{d.first_clear=true;d.progress='increase';if(!(Number.isInteger(d.times)&&d.times>=0))d.times=0;}
        }
      }
      else if(id==='boss')d.loot=on?(mainStages().find(r=>r.mid===d.mid)?.normal_boss?'boss':'hidden'):'small';
      else if(id==='event')p.mode=on?'event':'all';
      else p[id]=on;
      if(['currency','spiritPet'].includes(d.loot))d.loot='small';
    }
    else if(t.matches('[data-missing]'))refView.missing=t.checked;
    else if(k==='dkind'){refView.dungeonKind=value;const dk=dungeonKind(value);if(dk?.stages?.length)refView.dungeonMid=dk.stages[0].mid;}
    else if(k==='dmid')refView.dungeonMid=Number(value);
    else if(k==='common')refView.common=value;
    else if(k==='start'){refView.start=Number(value);if(refView.end&&refView.end<refView.start)refView.end=refView.start;}
    else if(k==='end')refView.end=Number(value);
    else if(k==='map')setStage(mainStages().find(r=>r.map_id===value)?.mid);
    else if(k==='mid')setStage(Number(value));
    else if(d&&['loot','progress'].includes(k))d[k]=value;
    else return false;
    renderApp();return true;
  }
  function syncFarmWait(t){
    const d=refView.draft;
    if(!d||!FARM_WAITS.some(([key])=>key===t.dataset.vwait))return;
    const value=t.value===''?'':t.valueAsNumber;
    if(Object.is(d[t.dataset.vwait],value))return;
    d[t.dataset.vwait]=value;
    for(const node of $$('[data-wait-show]'))node.textContent=waitNumber(d[node.dataset.waitShow]);
    const view=document.createRange().createContextualFragment(mainPage());
    const footer=view.querySelector('.v-foot');
    if(footer&&$('.v-foot'))$('.v-foot').replaceWith(footer);
  }
  function confirmDialog(title,body,accept=''){
    const host=$('#lxOverlay');
    host.innerHTML=`<dialog class="lx-modal dy-dialog dy-task-dialog" aria-label="${esc(title)}">
      <div class="lx-modal-head"><h2>${esc(title)}</h2><button class="lx-icon-btn" data-modal-close aria-label="关闭">×</button></div>
      <div class="lx-modal-body v-confirm">${body}</div>
      <div class="lx-modal-foot">${accept?btn('data-modal-close','取消','','outline sm')+btn('data-vaccept',accept,'','primary sm'):btn('data-modal-close','知道了','','primary sm')}</div></dialog>`;
    const dialog=$('dialog',host);
    dialog.addEventListener('cancel',()=>{state.modal=null;});
    dialog.showModal();
  }
  function previewStageLink(el){
    const {linkStage:kind,mid,loot,linkScope:scope}=el.dataset;
    const b=runtime.boot;
    if(!scope||scope!==scopeId(b)||!canEdit()||dirty()||auto.promise)return showToast('请先等待保存完成，或重新读取当前存档');
    const draft={kind:'stageLink',scope,revision:b.daily_revision,target:kind,mid};
    if(kind==='main'){
      const stage=mainStages().find(x=>String(x.mid)===mid);
      if(!stage||!refView.draft||!['small','boss'].includes(loot)||!lootAllowed(stage,loot))return showToast('关卡或拾取方式不可用，请核对主线配置');
      draft.loot=loot;
      draft.title=stageTitle(stage);
      draft.note='仅修改主线刷图草稿，预填 1 次，'+(loot==='boss'?'拾取首领与小材料':'仅拾取小材料')+'。不保存、不开始刷图。';
    }else{
      const key={forest:'RUN_FOREST',ten:'RUN_TEN'}[kind];
      const task=commonList().find(t=>t.key===key);
      const option=task?.options.find(o=>o.key==='stage')?.choices?.find(c=>c.value===mid);
      if(!option||mid==='auto')return showToast('当前版本没有对应副本，未修改方案');
      const v=values(task);
      draft.key=key;
      draft.title=shortTaskName(task)+' · '+option.label;
      draft.note='将当前方案改为指定关卡、非扫荡、最多 1 次。'+(desk.plan.has(key)?'此任务已勾选，下次执行方案时生效。':'保留未勾选状态。')+'只保存设置，不进入副本。';
      draft.previous=fields(task,v).filter(o=>!fixed(task,o)).map(o=>describe(o,v[o.key])).join(' · ');
    }
    state.modal=draft;renderModal();
  }
  function applyStageLink(m){
    state.modal=null;renderModal();
    if(m.scope!==scopeId(runtime.boot)||m.revision!==runtime.boot.daily_revision||dirty()||!canEdit())return showToast('存档或方案已变化，请重新套用');
    if(m.target==='main'){
      const stage=mainStages().find(x=>String(x.mid)===m.mid);
      if(!stage||!refView.draft||!lootAllowed(stage,m.loot))return showToast('关卡配置有变，请重新读取');
      setStage(stage.mid);refView.draft.loot=m.loot;refView.draft.times=1;refView.brushTab='main';
    }else{
      const task=commonList().find(t=>t.key===m.key);
      if(!task)return showToast('当前副本不可用');
      const v={...values(task),mode:'manual',stage:m.mid};
      if(m.target==='forest')v.manual_limit=1;else v.times='1';
      putEdit(task,v);refView.common=task.key;refView.brushTab='common';
    }
    goNavLeaf('brush');
  }
  function brushDialog(m){
    if(m.kind==='dungeonFirst'){
      const k=dungeonKind(m.kindKey),st=dungeonStage(k,m.mid),pv=dungeonPrevInfo(k,st);
      const plan=dungeonPlan(m.firstClear,m.times);
      const rows=[['副本',k.label],['关卡',`${st.name}（${st.mid}）`],['执行计划',plan],['已有记录时','先只读核对；已有通关记录则跳过首通，再按重复次数执行'],['前置关卡',pv.text],...(st.need_level>1?[['等级要求','角色等级 ≥ '+st.need_level]]:[]),['是否领取掉落','否（本入口不领场景掉落、宝箱奖励，不翻牌）']];
      return confirmDialog(m.firstClear?'确认副本首通与刷图':'确认副本重复刷图',`<p>${esc(activeProfile()?.label||'')}</p>
        ${rows.map(([name,value])=>`<div><span>${esc(name)}</span><strong>${esc(value)}</strong></div>`).join('')}
        <p>${esc(k.note)}</p>
        <p class="dy-error">${m.firstClear?'需要首通时会真实创建副本、等待挑战时长并提交胜利结算；只有回读同一存档确认通关记录增加，才会继续重复。':''}每场重复都逐次核对免费额度和通关记录，回读确认增加才计为完成；不购买次数/能量/道具，不领取场景掉落或宝箱、不翻牌。拒绝、失败、记录未同步或停止都不会自动重试；停止不会撤销已执行的操作。</p>`,'确认执行');
    }
    if(m.kind==='stageLink')return confirmDialog('核对推荐关卡',`<p>${esc(activeProfile()?.label||'')}</p>${m.previous?`<p>原设置：${esc(m.previous)}</p>`:''}<p><strong>${esc(m.title)}</strong></p><p>${esc(m.note)}</p>`,m.target==='main'?'带入草稿':'保存并查看');
    const b=runtime.boot;
    if(m.kind==='stones')return confirmDialog('确认获取万能强化石',`<p>${esc(activeProfile()?.label||'')}</p>
      <div><span>免费首翻</span><strong>最多 ${m.rounds} 次</strong></div>
      <p>将消耗真实精英挑战次数，实际数量按当前存档剩余额度计算。不拾取场景物品，不自动出售奖励，不保证每轮掉落强化石。</p>`,'确认获取');
    if(m.kind==='help')return confirmDialog('主线刷图说明',`<p>按计划次数重复执行当前关卡，不是耗能扫荡，不会进入精英副本。</p>
      <p>无通关记录且已解锁的关卡：勾选「首次挑战（首通）」后，工作台真实创建副本、等待挑战时长、提交胜利结算，并回读同一账号同一存档的 <b>passNum</b>；回读确认后才继续重复挑战。首通单独计 1 场，不计入重复次数。首通失败、记录未同步或点击停止都不会继续刷。</p>
      <p>失败结算不增加进度，仍可能改变背包；通关结算是否计入进度，以游戏内回读为准。</p>
      <p>普通和隐藏首领只在对应关卡可选。穹顶宫不自动首通也不自动提交通关。停止不会撤销已经完成的操作。</p>`);
    const farm=m.kind==='farm', d=m.settings, c=b.farm_catalog, fc=farm&&d.first_clear===true;
    const items=farm?[
      ['关卡',stageTitle(c.stages.find(x=>x.mid===d.mid))],
      ...(fc?[['执行计划',firstClearPlan(d)],['首通次数','1 场（单独计数，不计入重复次数）'],['首通后重复挑战',d.times+' 次'+(d.times===0?'（仅首通，不额外重复）':'')],['首通流程','真实创建副本 → 等待挑战时长 → 提交胜利结算 → 回读同一存档确认']]:[['执行次数',d.times+' 次']]),
      ['拾取范围',[d.pickup.base&&'小怪',d.loot==='boss'&&'普通 Boss',d.loot==='hidden'&&'隐藏 Boss',d.pickup.hero&&'人物经验',d.pickup.pet&&'宠物经验',d.pickup.spirit&&'灵魂',d.pickup.drops&&(d.pickup.mode==='event'?'强化石和活动道具':'全部掉落')].filter(Boolean).join(' · ')],
      ['结算方式',fc?'通关结算（首通回读确认后才重复）':progressText(d.progress)],
      ['执行等待',waitSummary(d)]
    ]:eliteSummary(m.taskInfo,d);
    return confirmDialog(farm?(fc?'确认首次挑战':'确认主线刷图'):'确认精英副本',`<p>${esc(activeProfile()?.label||'')}</p>
      ${items.map(([name,value])=>`<div><span>${esc(name)}</span><strong>${esc(value)}</strong></div>`).join('')}
      <p class="dy-error">${farm?(fc?'将真实创建副本、等待挑战时长并提交胜利结算；首通获胜且回读确认通关记录增加后，才会继续重复挑战。':'将进入真实副本，可能消耗体力、改变进度与背包。'):d.mode==='sweep'?'速通扫荡将消耗能量，不翻牌，不购买次数。':'将消耗真实挑战次数，按所选方式结算，不购买次数。'}停止不会撤销已执行的操作。</p>`,fc?'确认首次挑战':'确认执行');
  }
  function brushClick(el){
    const hit=el.closest('[data-step],[data-dungeon-step],[data-to-main],[data-first-stage],[data-dungeon-go],[data-farm-go],[data-farm-stop],[data-farm-save],[data-brush-help],[data-elite-go],[data-stone-go],[data-vaccept]');
    if(!hit)return false;
    const b=runtime.boot, d=refView.draft, scope=scopeId(b), m=state.modal;
    if(hit.disabled)return true;
    if(hit.hasAttribute('data-farm-stop')&&farmRunning()){void stopFarmRun();return true;}
    if(desk.busy)return true;
    if(m?.kind==='stageLink'&&hit.hasAttribute('data-vaccept')){applyStageLink(m);return true;}
    if(hit.dataset.firstStage&&!farmRunning()){
      const mid=Number(hit.dataset.firstStage),stage=mainStages().find(r=>r.mid===mid),n=passNumber(mid);
      if(!stage)return showToast('关卡配置有变，请重新读取'),true;
      if(n===null)showToast('请先读取当前存档的通关记录');
      else if(n>0)showToast('本关已有通关记录，将跳过首通，沿用重复挑战');
      else{
        const block=firstClearBlock(stage);
        if(block)showToast(block);
        else{setStage(mid);if(d?.mid===mid){d.first_clear=true;d.progress='increase';d.times=0;}showToast('已选择首次挑战：'+stage.name+'（首通 1 场，可在主线刷图页追加重复次数）');refView.brushTab='main';}
      }
      renderApp(false);
    }else if(hit.dataset.step){
      d.times=Math.min(2147483647,Math.max(d.first_clear===true?0:1,Math.trunc(Number(d.times)||0)+Number(hit.dataset.step)));renderApp();
    }else if(hit.dataset.dungeonStep){
      const fc=refView.dungeonFirstClear===true,min=fc?0:1,current=Number.isInteger(refView.dungeonTimes)?refView.dungeonTimes:1;
      refView.dungeonTimes=Math.min(9999,Math.max(min,current+Number(hit.dataset.dungeonStep)));renderApp();
    }else if(hit.dataset.toMain&&!farmRunning()){
      setStage(Number(hit.dataset.toMain));refView.brushTab='main';renderApp(false);
    }else if(hit.hasAttribute('data-brush-help')){
      state.modal={kind:'help'};renderModal();
    }else if(!canEdit()||dirty())return true;
    else if(hit.hasAttribute('data-farm-save')&&!farmError()){
      void syncDaily('/api/farm/preference','PUT',{scope,settings:{...d,first_clear:d.first_clear===true}});
    }else if(hit.hasAttribute('data-farm-go')&&!farmError()&&b.engine.ready){
      state.modal={kind:'farm',scope,settings:{...d,first_clear:d.first_clear===true}};renderModal();
    }else if(hit.hasAttribute('data-dungeon-go')&&b.engine.ready){
      const kk=dungeonKind(refView.dungeonKind),st=dungeonStage(kk,refView.dungeonMid);
      const fc=refView.dungeonFirstClear===true,times=refView.dungeonTimes;
      if(!kk||!st||!Number.isInteger(times)||times<0||times>9999||(!fc&&times<1))return true;
      state.modal={kind:'dungeonFirst',scope,kindKey:kk.key,mid:st.mid,firstClear:fc,times};renderModal();
    }else if(hit.hasAttribute('data-stone-go')&&b.clear_execution?.available){
      const rounds=Number($('[data-stone-limit]')?.value);
      if(Number.isInteger(rounds)&&rounds>=1&&rounds<=4){
        state.modal={kind:'stones',scope,fingerprint:b.clear_execution.fingerprint,rounds};renderModal();
      }
    }else if(hit.hasAttribute('data-elite-go')&&b.clear_execution?.available){
      const t=findTask('RUN_ELITE_FREE');
      state.modal={kind:'elite',scope,fingerprint:b.clear_execution.fingerprint,taskInfo:t,settings:values(t)};renderModal();
    }else if(hit.hasAttribute('data-vaccept')&&m&&m.scope===scope&&b.engine.ready){
      state.modal=null;
      if(m.kind==='farm'&&!farmError())void syncDaily('/api/farm/start','POST',{scope,...m.settings,confirm:true});
      if(m.kind==='dungeonFirst'&&Number.isInteger(m.times)&&m.times>=0&&m.times<=9999&&(m.firstClear===true||m.times>=1))void syncDaily('/api/farm/start','POST',{scope,dungeon_kind:m.kindKey,mid:m.mid,first_clear:m.firstClear===true,times:m.times,confirm:true});
      if(m.kind==='stones'&&m.fingerprint===b.clear_execution?.fingerprint)void syncDaily('/api/clear/elite/start','POST',{scope,fingerprint:m.fingerprint,confirm:true,stone_rounds:m.rounds});
      if(m.kind==='elite'&&m.fingerprint===b.clear_execution?.fingerprint)void syncDaily('/api/clear/elite/start','POST',{scope,fingerprint:m.fingerprint,confirm:true});
    }
    return true;
  }


  // 只展示当前存档的归一化库存；筛选、切库和翻页始终留在本机。
  function bagRows(q){
    const rows=q?.inventory_sale?.rows;
    return Array.isArray(rows)?rows.filter(x=>['bag','warehouse','super'].includes(x.location)&&Number.isSafeInteger(x.count)&&x.count>0):null;
  }
  function stockActions(x,q){
    if(x.location!=='bag')return '';
    if(x.locked===true)return '';
    if(x.locked!==false)return '<small>锁定未知</small>';
    if(x.extracted||x.bound)return '<small>已绑定或提炼</small>';
    const use=x.kind==='消耗品'?(quoteBtn('use_potion','使用',String(x.id))||quoteBtn('use_pack','使用',String(x.id))):'';
    const sell=quoteBtn('sell_material','出售',String(x.id));
    if(use||sell)return use+sell;
    const row=q.inventory_sale.candidates?.find(y=>y.id===x.id);
    return '<small title="'+esc(row?.reason||'没有已核对的操作')+'">不可操作</small>';
  }
  function stockColumns(q){
    const raw=bagRows(q),v=refView,word=v.bagFind.trim().toLowerCase();
    const fact=label=>q?.facts?.find(x=>x.label===label)?.value;
    if(v.bagKind==='装备'){
      const all=q?.inventory_sale?.equipment,max=q?.inventory_sale?.equip_max;
      const rows=(all||[]).filter(x=>(!v.bagLock||x.locked===true)&&(!word||x.name.toLowerCase().includes(word)||String(x.kind||'装备').includes(word)));
      const pages=Math.max(1,Math.ceil(rows.length/12)),page=Math.min(pages-1,Math.max(0,v.page[0]));
      const empty=all?'没有匹配的装备':'尚未读到装备栏';
      return `<section style="grid-column:1/-1"><div class="v-stock-top"><b>背包装备</b><small>占格 ${all?.length??'—'} / ${max??'—'} · 不含穿戴中装备</small></div>
        <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,320px),1fr))">${rows.slice(page*12,page*12+12).map(x=>`<div class="v-stock-row"><span class="v-kind">${esc(x.kind||'装备')}</span><span class="v-item">${esc(x.name)}</span><small>${x.locked===true?'已锁定':x.locked===false?'未锁定':'锁定未知'}</small></div>`).join('')||esc(empty)}</div>
        <div class="v-pager">${btn('data-bag-page="0:'+(page-1)+'"','‹','','quiet sm',page===0)}${page+1} / ${pages}${btn('data-bag-page="0:'+(page+1)+'"','›','','quiet sm',page===pages-1)}</div></section>`;
    }
    const column=(code,i)=>{
      const name={bag:'背包',warehouse:'个人仓库',super:'超级仓库'}[code];
      const rows=(raw||[]).filter(x=>x.location===code&&(!word||String(x.name).toLowerCase().includes(word))&&
        (v.bagKind==='全部'||v.bagKind===x.kind)&&(!v.bagLock||x.locked===true));
      const size=7,pages=Math.max(1,Math.ceil(rows.length/size)),page=Math.max(0,Math.min(pages-1,v.page[i]));
      const tip=q?.status==='running'?'读取中…':q?.status==='failed'?'读取失败':!raw?'尚未读取':word||v.bagLock||v.bagKind!=='全部'?'无匹配物品':'未返回有效明细';
      return `<section class="v-stock" aria-label="${name}"><div class="v-stock-top">
        ${i?`<select data-store aria-label="仓库类型" class="lx-select">${options([['warehouse','个人仓库'],['super','超级仓库']],code)}</select>`:'<strong>背包</strong>'}
        <small>${esc(fact(name)||'占格待核对')}</small></div>
        <div class="v-stock-list">${rows.slice(page*size,(page+1)*size).map(x=>`<div class="v-stock-row">
          <span class="v-kind ${x.kind==='消耗品'?'v-used':''}">${esc(x.kind)}</span>
          <span class="v-item" title="${esc(x.name)}">${esc(x.name||'未命名道具')}</span>
          ${x.locked===true?'<span aria-label="已锁定" title="已锁定">'+icon('lock',13)+'</span>':x.locked!==false?'<small title="锁定状态未知">?</small>':''}
          <b>× ${x.count.toLocaleString('zh-CN')}</b>${stockActions(x,q)}</div>`).join('')||`<div class="v-blank">${icon(i?'layers':'box',32)}${tip}</div>`}</div>
        <div class="v-pager"><span>${raw?rows.length+' 组 · '+rows.reduce((s,x)=>s+x.count,0).toLocaleString('zh-CN')+' 件':'—'}</span>
        ${btn(`data-bag-page="${i}:${page-1}" aria-label="${name}上一页"`,'‹','','quiet sm',page===0)}${page+1} / ${pages}${btn(`data-bag-page="${i}:${page+1}" aria-label="${name}下一页"`,'›','','quiet sm',page===pages-1)}
        ${v.store==='warehouse'?btn('data-pack="'+(i?'toBag':'toStore')+'"',i?'同物归囊':'同物归库','','outline sm',!canEdit()||v.bagLock||v.bagKind==='其他'):''}</div></section>`;
    };
    return column('bag',0)+column(v.store,1);
  }
  let packing='',packKind='全部';
  function matchesBoth(d,cmd){
    const src=cmd==='toStore'?'bag':'warehouse',dst=src==='bag'?'warehouse':'bag';
    const rows=d?.rows||[],result=[];
    const by=(loc,id)=>rows.filter(x=>x.location===loc&&x.id===id);
    for(const r of rows){
      if(r.location!==src||!/^[1-9]\d*$/.test(r.id)||by(src,r.id).length!==1)continue;
      const arr=by(dst,r.id),b=arr[0];
      if(arr.length!==1||!['材料','消耗品'].includes(r.kind)||r.kind!==b.kind||packKind!=='全部'&&r.kind!==packKind)continue;
      if([r,b].some(x=>x.locked!==false||x.bound||x.extracted||!Number.isSafeInteger(x.count)||x.count<=0||x.count>2147483647))continue;
      result.push([String(r.id),r.count,b.count,r.name]);
    }
    return result.sort((a,b)=>a[0]<b[0]?-1:1);
  }
  const packName=cmd=>cmd==='toStore'?'同物归库':'同物归囊';
  function renderPacking(){
    const v=validTool('bag'),busy=native.pending||v?.busy,d=v?.ready?v.data:null;
    const list=matchesBoth(d,packing);
    const title=packName(packing),direction=packing==='toStore'?'背包 → 个人仓库':'个人仓库 → 背包';
    return card('layers',title,`<div class="pack-list"><strong>${direction} · ${packKind}</strong>
      <p>仅整理两边同种、未锁定且未绑定或提炼的道具，按所选分类匹配，不受搜索和分页影响。超级仓库不参与。</p>
      ${list.map(([id,n,m,name])=>`<div><span>${esc(name)}</span><b>× ${n}</b><span>${m} → ${m+n}</span></div>`).join('')||(d?'没有可合并的同种物品':busy?'正在读取…':esc(v?.message||'请读取库存'))}</div>`,
      btn('data-pack-back','返回','arrowLeft','outline sm',busy)+btn('data-native-do="read"','刷新','refresh','outline sm',busy),
      msg(v?.message||(busy?'读取中…':'读取当前存档后可核对同物清单。'))+(v?.busy?'':btn('data-native-do="'+packing+'"',title+' · '+list.length+' 组','layers','primary',!canEdit()||!list.length||busy)),
      nativeBar('bag',{title,idle:'读取当前存档后，可按物品对照同物归库或同物归囊。'}));
  }
  function renderBag(){
    if(native.quick==='bag')return toolBody('bag');
    if(packing)return renderPacking();
    const q=scopedQuery('bag_warehouse'),v=refView;
    const body=`<div class="v-tools"><div class="lx-search-wrap">${icon('search',15)}<input class="lx-input" type="search" data-stock-search value="${esc(v.bagFind)}" placeholder="搜索两边的物品" aria-label="搜索物品"></div>
      ${['全部','装备','材料','消耗品','其他'].map(k=>`<button type="button" data-bag-kind="${k}" class="lx-filter-chip ${k===v.bagKind?'is-active':''}">${k}</button>`).join('')}
      <label class="v-check"><input type="checkbox" data-locked ${checked(v.bagLock)}>仅已锁定</label></div>
      ${quoteReceipt("inventory","sell_material")+quoteReceipt("inventory","use_potion")+quoteReceipt("inventory","use_pack")}<div data-columns class="v-columns">${stockColumns(q)}</div>`;
    const note=workIssue()||(!hasTool('bag_warehouse')?'背包查询未就绪':q?.status==='done'?'库存 · '+stamp(q.ended_at)+' 更新'+(q.facts?.some(f=>f.label==='未列入明细')?' · 部分记录不完整':''):q?.message||q?.summary||'读取不改变库存 · 出售需要单独确认');
    const bar=queryBar('bag_warehouse',{title:'背包与仓库',idle:'读取当前存档后，可对照背包、个人仓库与超级仓库的物品。',done:q=>q.status==='done'?'已读取当前存档，可对照背包与仓库库存。':''});
    return card('layers','背包与仓库',body,readBtn('bag_warehouse',q?.status==='done'?'重新读取':'读取背包'),msg(note)+`<div class="v-actions">${fallbackButtons()||quickTools(['bag_warehouse','union_warehouse'])}</div>`,bar);
  }
  function updateColumns(){
    const wrap=$('[data-columns]');
    if(wrap)wrap.innerHTML=stockColumns(scopedQuery('bag_warehouse'));
  }
  function bagClick(el){
    const btn=el.closest('[data-bag-kind],[data-bag-page]');
    if(!btn)return false;
    if(btn.dataset.bagKind){refView.bagKind=btn.dataset.bagKind;refView.page=[0,0];renderApp();}
    else{const [i,j]=btn.dataset.bagPage.split(':').map(Number);refView.page[i]=j;updateColumns();}
    return true;
  }
  function pgBrief(id){
    const tool=runtime.boot?.engine?.read_only_tools?.find(t=>t.id===id);
    const sets={
      mail_list:[['收件箱','按标题、发件人或附件筛选邮件。'],['附件明细','查看物品和到期时间，读取不会领取。'],['领取与删除','领取附件会同时删除这封邮件。']],
      material_exchange:[['选择原料','从背包持有的材料中挑选高阶原料。'],['同组高换低','仅列出能置换的同组低阶目标，比例 1 : 1。'],['核对数量','核对换出与换入清单。装备洗练不会自动置换。']],
      wash_free:[['查看额度','分别查看各类目标的免费次数。'],['筛选对象','按名称、位置或属性筛选。'],['核对词条','可锁定范围以对应系统为准，不自动购买。']],
      stove_recipes:[['当前炉境','按已开放炉境查看丹方。'],['通关条件','查看配方对应的关卡要求。'],['材料核对','按背包库存筛选可炼配方。']],
      cup_status:[['选择赛区','从 16 个分擂台或总擂台中选择。'],['对阵名单','读取公开阵容与本轮记录。'],['竞猜场次','只有当前可选场次才能提交，切区后重新读取。']],
      river_status:[['船档与护送','查看船档、护送记录与剩余次数。'],['等级要求','报名雇佣需角色达到 40 级。'],['报名时段','周末 12:00–15:00，已报名不可重复提交。']],
      boss_status:[['角色战力','查看角色战力与可选档位。'],['联盟首领','查看本地联盟 BOSS 阶数与最大生命。'],['查询范围','仅查资料，不进入挑战房间。']],
      pvp_status:[['今日次数','查看共享次数与当前玩法进度。'],['对战记录','读取存档中已返回的战况。'],['只读查询','查询不会发起对战。']]
    };
    return `<div class="pg-port"><div class="pg-harbor"><div>${icon('search',20)}<strong>${esc(tool?.label||'存档查询')}</strong></div><p>${esc(tool?.description||'请先读取当前存档。')}</p></div>${pgCards(sets[id]||[[tool?.local_only?'本地配置':'当前存档',tool?.local_only?'只读取本地配表。':'仅查询当前选择的存档，不执行任务。']])}</div>`;
  }
  function pgCards(pairs){
    return `<div class="pg-cards">${pairs.map(([a,b])=>`<article><strong>${esc(a)}</strong><p>${esc(b)}</p></article>`).join('')}</div>`;
  }
  function pgGuide(q){
    const tasks=tb.guide?.tasks||[];
    if(!tasks.length)return `<p>${esc(tb.error||'正在读取本地派遣条件…')}</p>`;
    const rows=q?.status==='done'?q.rows:[];
    const example=tasks.slice().sort((a,b)=>'CBAS'.indexOf(a.grade)-'CBAS'.indexOf(b.grade));
    const match=rows.map(r=>tasks.find(t=>r.detail.startsWith('任务：['+t.grade+'] '+t.name+' ·')));
    const show=rows.length?match:example.slice(0,3);
    if(!show.length)return '';
    return `<div class="pg-section"><h3>${rows.length?'对应试炼条件':'试炼图鉴 · 配表示例'}<small>${tb.guide.stale?'配置待同步':rows.length?'奖励池不代表实际到账':'非当前档位 · 全部 '+tasks.length+' 项见派遣表'}</small></h3>
      <div class="pg-cards">${show.map((t,i)=>!t?`<article><strong>${esc(rows[i].title)}</strong><p>未匹配到当前试炼的本地条件。</p></article>`:`<article><header><b>${esc(t.grade)}</b><strong>${esc(t.name)}</strong><small>${esc(t.cdText)}</small></header>
      <p>${esc(t.describe.split(String.fromCharCode(10)).join(' ＋ '))}</p>
      <div class="pg-reward">奖励池 · ${esc(t.rewards.map(g=>g.map(x=>x.name+' ×'+x.count).join('、')).join(' / ')||'待核对')}</div></article>`).join('')}</div></div>`;
  }
  function pgStatus(id,title){
    if(!id)return '';
    const q=scopedQuery(id),ok=q?.status==='done';
    const rows=ok?q.rows||[]:[];
    const facts=ok?(q.facts||[]).map(f=>`<span>${esc(f.label)} <strong>${esc(f.value)}</strong></span>`).join(''):'';
    return `<div class="pg-section"><h3>${esc(title)}<small>${ok?esc(stamp(q.ended_at))+' · 查询快照':'只读，不执行任务'}</small>${readBtn(id,ok?'重新读取':'读取当前存档')}</h3>
      ${ok?`<div class="pg-facts">${facts||esc(q.summary)}</div>
      <div class="pg-cards pg-live">${rows.map(r=>`<article><strong>${esc(r.title)}</strong>${String(r.detail).split('；').map(t=>`<p>${esc(t)}</p>`).join('')}</article>`).join('')}</div>
      ${q.truncated?'<p>仅显示查询返回的部分结果。</p>':''}`:
      `<p>${esc(!hasTool(id)?'查询未就绪，请检查内置引擎。':q?.message||q?.summary||'尚未读取本存档。读取后在此显示实际状态。')}</p>`}</div>`;
  }
  function slotPanel(k){
    const fairy=k==='dispatch',v=validTool(k),d=v?.ready?v.data:null;
    const busy=native.pending||native.view?.busy||!canEdit();
    const action=(cmd,label,pos,off=false)=>btn(`data-native-do="${cmd}" data-station-pos="${pos}"`,label,'','outline sm',busy||off);
    const title=fairy?'三档派遣与今日额度':'三个采集工位';
    const read=btn('data-native-do="read"',d?'重新读取':'读取当前存档','refresh','outline sm',busy);
    if(!d)return `<div class="pg-section"><h3>${title}${read}</h3><p>${busy?'请等待当前操作完成。':fairy?'读取后可按档领取、派遣或免费刷新。':'读取后可在各工位派遣、领取或续派。'}</p></div>`;
    const summary=fairy?`可派遣 ${d.sends} 次 · 免费刷新 ${d.refresh} 次`:d.facts;
    const free=fairy?action('freeRefresh','免费刷新',-1,!d.refresh||!d.rows.some(r=>r.state==='idle')):'';
    const when=n=>n?new Date(n).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'}):'';
    const cards=d.rows.map(r=>{
      const pos=r.id,no=pos+1;
      let status,text,op='',extra='';
      if(fairy){
        status={idle:'空闲',running:'派遣中',claimable:'可领取'}[r.state];
        text=r.name;
        extra=`<p>${r.team.length?esc(r.team.join(' ＋ ')):'没有符合条件的空闲幻兽'}</p><p>${esc(r.reward)}</p>`;
        if(r.state==='idle')op=action('send',d.sends?'派遣幻兽':'次数不足',pos,!r.team.length||!d.sends);
        else if(r.state==='claimable')op=action('claim','领取奖励',pos);
        else op=esc(when(r.until))+' 到期';
      }else{
        status=r.due?'可领取':r.free?(r.reward?'已领取':'空闲'):'采集中';
        text=r.material?r.name+' · '+[3,6,12][r.gear]+' 小时':'可安排采集';
        if(r.free){
          const select=(name,label,list)=>`<label>${label}<select class="lx-select" data-slot-field="${name}" ${disabled(busy)}>${options(list,list[0]?.[0])}</select></label>`;
          const pets=d.pets.filter(a=>!a.busy).map(a=>[a.id,a.name+' · Lv.'+(a.level??'—')]);
          extra=select('pet','宠物',[['',pets.length?'请选择':'无空闲宠物'],...pets])+select('item','材料',[['','请选择'],...d.materials.map(m=>[m.id,m.kind+' · '+m.name])])+select('hours','时长',d.hours.map((h,i)=>[i,h+' 小时']));
          op=action('start','开始采集',pos,!pets.length||!d.hours.length);
          if(r.reward)op+=action('repeat','再采一次',pos,!pets.some(a=>a[0]===r.entity)||!d.hours[r.gear]||!d.materials.some(m=>m.id===r.material));
        }else{
          extra=`<p>${esc(r.pet)} · ${esc(r.name)} × ${esc(r.output)}</p>`;
          op=r.due?action('reward','领取',pos)+action('renew','领取并续派',pos):esc(when(r.finish))+' 到期';
        }
      }
      return `<article><header><b>${no}</b><strong>${esc(text)}</strong><small>${status}</small></header>${extra}<footer>${op}</footer></article>`;
    }).join('');
    return `<div class="pg-section"><h3>${title}${read}</h3><div class="slot-facts">${esc(summary)}${free}</div><div class="pg-cards slot-live">${cards}</div></div>`;
  }
  async function slotAction(button){
    const k=currentTool(),v=validTool(k),cmd=button.dataset.nativeDo,pos=Number(button.dataset.stationPos),d=v?.data;
    if(!v?.ready||!d||button.disabled)return;
    const row=d.rows[pos],p={pos},card=button.closest('article');
    let line;
    if(cmd==='freeRefresh')line='使用 1 次免费刷新，更新所有空闲派遣档位';
    else if(!row)return;
    else if(cmd==='repeat'){
      if(!row.reward)return;
      Object.assign(p,{entity:row.entity,material:row.material,gear:row.gear});
      line='工位 '+(pos+1)+' · 沿用上次的 '+row.pet+' 采集 '+row.name+' · '+d.hours[row.gear]+' 小时';
    }else if(cmd==='start'){
      const value=name=>card.querySelector('[data-slot-field="'+name+'"]').value;
      if(!value('pet')||!value('item'))return showToast('请先选择宠物和材料');
      Object.assign(p,{entity:value('pet'),material:Number(value('item')),gear:Number(value('hours'))});
      line='工位 '+(pos+1)+' · '+Array.from(card.querySelectorAll('select'),s=>s.selectedOptions[0].textContent).join(' · ');
    }else{
      line='第 '+(pos+1)+' 档 · '+row.name+' · '+button.textContent.trim();
      if(cmd==='send')line+=' · '+row.team.join(' ＋ ');
      if(cmd==='renew')line+=' · 仅按本工位原宠物、材料和时长续派';
    }
    if(await window.lyAsk(line+'。不花点券，确认操作？'))void nativeStart(cmd==='repeat'?'start':cmd,null,p);
  }
  function pgDetails(rows,tools){
    if(!rows.length||rows.length>2)return '';
    const t=rows[0],v=values(t),key=t.key;
    const id=tools[0];
    const opts=rows.length===1?fields(t,v).filter(o=>o.type==='toggle'&&!fixed(t,o)):[];
    let result=`<div class="pg-section"><h3>执行内容<small>${rows.filter(t=>desk.plan.has(t.key)).length} / ${rows.length} 已加入方案</small></h3>
      ${rows.map(task=>`<p><strong>${esc(shortTaskName(task))}</strong>　${esc(task.key==='RUN_FAIRY_REWARD'&&!v.claim_first?'跳过领奖，只使用已有幻兽和免费次数派遣。':task.note||task.short_summary||task.label)}</p>`).join('')}
      ${opts.map(o=>`<label class="v-check">${picker(t,o,v[o.key])}${esc(o.label)}</label>`).join('')}</div>`;
    if(key==='RUN_FAIRY_REWARD')result+=slotPanel('dispatch');
    else if(key==='RUN_PET_COLLECT')result+=slotPanel('collect');
    else if(key==='RUN_GROWTH_BUFF')result+=pgCards(['掉宝','灵魂','经验'].map(x=>[x+' +100%','每日祝福 · 2 小时']))+'<p>建议在刷图前领取。以上为祝福效果，不代表当前已生效。</p>';
    else if(key==='RUN_NOVICE_GIFT')result+=pgCards([['第 1 至 6 天','按当前存档的活动进度领取。'],['任务奖励','仅领取已完成的任务奖励。'],['当天礼包','当天任务全部完成后才可领取。']]);
    else if(id)result+=pgStatus(id,({fairy_feed:'持有幻兽与角色额度',fashion_online:'在线进度',wish_pool:'当前奖池'})[id]||'存档状态');
    return `<div class="pg-detail">${result}</div>`;
  }
  function renderCollection(mark,title,tasks,tools,more='',barId=''){
    const b=runtime.boot, rows=tasks.filter(Boolean);
    const detail=pgDetails(rows,tools);
    // 详情内嵌 pgStatus 时本页才算“存档读取”页；纯任务列表（无内嵌状态）不强加状态栏。
    const inline=barId||(rows.length&&rows.length<=2&&tools[0]&&!['RUN_GROWTH_BUFF','RUN_NOVICE_GIFT'].includes(rows[0].key)?tools[0]:'');
    const slotTool={fairy_dispatch:'dispatch',pet_collect_status:'collect'}[inline];
    const bar=slotTool?nativeBar(slotTool,{title,idle:'读取当前存档后，选择要操作的档位。'}):inline?queryBar(inline,{title,idle:'读取当前存档后可核对本页展示的实际状态。'}):'';
    const body=`<div class="v-tools">${quickTools(detail&&['fairy_dispatch','pet_collect_status','fairy_feed','fashion_online','wish_pool'].includes(tools[0])?tools.slice(1):tools)}${more}</div>
      ${rows.length?`<div class="v-list lx-daily-body"><div class="plan-list-note">勾选左侧即可加入日常方案</div><div class="lx-daily-head"><span title="加入日常方案"></span><span>任务名称</span><span>玩法选项</span><span>执行次数</span><span>最近一轮</span><span>操作</span></div>${rows.map(dailyRow).join('')}</div>`:softEmpty(mark,'暂无可用任务','')}${rows.length===1?joinDaily(rows[0]):''}${detail}`;
    const note=workIssue()||'勾选状态与一键日常同步，单项执行只运行所选任务';
    return card(mark,title,body,syncBtn(),msg(note)+`<div class="v-actions">${fallbackButtons()||btn('data-route="legacy"','全部任务','list','outline sm')}</div>`,bar);
  }
  function renderPetCapture(){
    return renderCollection('paw','灵宠与幻兽',['RUN_PET_COLLECT','RUN_PET_TOWER','RUN_FAIRY_REWARD','RUN_FAIRY_FEED','RUN_PET_PVE_DAILY'].map(findTask),
      ['pet_roster_status','pet_collect_status','fairy_dispatch','fairy_feed'],btn('data-route="fairy"','派遣表','book','outline sm'));
  }
  function renderCraft(){
    return renderCollection('hammer','炼丹与养成',['RUN_GROWTH_DAN','RUN_GROWTH_BUFF','RUN_GROWTH_POINT','RUN_PERMANENT_FASHION','RUN_FASHION_ONLINE'].map(findTask),
      ['wash_free','stove_recipes','fashion_online']);
  }
  function renderTaskCenter(){
    const list=desk.tasks.filter(t=>t.key==='RUN_ACCEPT_DAILY_TASKS'||t.key==='RUN_XIANJING_CLAIM'||t.key==='RUN_LIVENESS'||growthTask(t));
    return renderCollection('checkCircle','任务管理',list,['role_records','liveness_status','activity_calendar'],btn('data-route="logs"','运行记录','history','outline sm'));
  }
  let seenQuota='';
  function showQuota(){
    const b=runtime.boot,n=b?.quota_note;
    if(!n||seenQuota===n.id||n.scope!==scopeId(b)||b.active_run||state.modal||document.querySelector('dialog[open]'))return;
    seenQuota=n.id;
    const names={RUN_NIGHTMARE_FREE:'噩梦副本',RUN_MANHUANG:'上古蛮荒',RUN_ARENA:'竞技场',RUN_PET_ARENA:'斗宠大会',RUN_DEMON_TOWER2:'镇妖塔',RUN_WANXIANG:'万象古树',RUN_FOREST:'神兽森林',RUN_HALO_SOLO:'十绝阵奖励',RUN_NIGHTMARE_SKY:'噩梦天树王',RUN_FAIRY_REWARD:'幻兽派遣'};
    for(const x of n.items){
      const t=findTask(x.key);
      if(!names[x.key])names[x.key]=esc(t?shortTaskName(t):'活动任务');
    }
    const stopped=n.items.map(x=>names[x.key]).join('、')+'：次数不足，已停止';
    if(!b.ticket_prompt||n.revision!==b.daily_revision)return showToast(stopped);
    const dialog=document.createElement('dialog');
    dialog.className='lx-modal dy-dialog dy-task-dialog';
    dialog.setAttribute('aria-label','次数不足');
    const rows=n.items.map(x=>{
      const title=`<b>${names[x.key]} · 还差 ${x.missing} 次</b>`;
      if(!['RUN_NIGHTMARE_FREE','RUN_MANHUANG','RUN_DEMON_TOWER2','RUN_WANXIANG','RUN_FOREST','RUN_HALO_SOLO','RUN_NIGHTMARE_SKY','RUN_FAIRY_REWARD'].includes(x.key)||!x.actor||!x.stamp||!Number.isSafeInteger(x.balance)||!(x.price>0))
        return `<section class="ly-quota-row">${title}<p>${['RUN_ARENA','RUN_PET_ARENA'].includes(x.key)?'今日免费次数已用完。付费对战与历史找回不是购买本日次数，已停止。':findTask(x.key)?.boss_limit?esc(bossNote(findTask(x.key),values(findTask(x.key))))+'。购买方式未核实，未扣券。':'暂无法核对购买条件，已停止。'}</p></section>`;
      return `<section class="ly-quota-row" data-offer="${x.key}">${title}
        <p>单价 ${x.price} 点券　·　可用 ${x.balance} 点券</p>
        <label>购买次数　<input class="lx-input" style="width:86px" aria-label="${names[x.key]}购买次数" type="number" min="1" max="${x.missing}" step="1" value="${x.missing}"></label>
        <p aria-live="polite"></p><button type="button" disabled class="lx-btn primary sm" data-resume-quota="${x.key}">确认购买</button></section>`;
    }).join('');
    const hasOffer=rows.includes(' data-offer=');
    dialog.innerHTML=`<div class="lx-modal-head"><h2>${hasOffer?'次数不足 · 是否使用点券补次？':'今日次数不足'}</h2></div>
      <div class="lx-modal-body v-confirm">${rows}${hasOffer?'<p>只购买并继续所选任务，按购买数量执行。确认后会实际扣除点券，停止任务不会撤销已提交的购买。</p>':''}</div>
      <div class="lx-modal-foot"><button type="button" autofocus class="lx-btn outline sm" data-stop-quota>${hasOffer?'不购买':'知道了'}</button></div>`;
    function update(row){
      const x=n.items.find(v=>v.key===row.dataset.offer), qty=row.querySelector('input').valueAsNumber;
      const total=qty*x.price, button=row.querySelector('button'), note=row.querySelector('[aria-live]');
      const invalid=!Number.isInteger(qty)||qty<1||qty>x.missing;
      button.disabled=invalid||total>x.balance;
      note.className=button.disabled?'dy-error':'';
      note.textContent=invalid?'请选择 1 至 '+x.missing+' 次':total>x.balance?
        '点券不足，还差 '+(total-x.balance)+' 点券。':'购买后剩余 '+(x.balance-total)+' 点券';
      button.textContent=invalid?'确认购买':'确认消耗 '+total+' 点券，购买并继续 '+qty+' 次';
      return {qty,total,confirmed:true};
    }
    dialog.querySelectorAll('[data-offer]').forEach(update);
    dialog.oninput=e=>update(e.target.closest('[data-offer]'));
    dialog.onclose=()=>dialog.remove();
    dialog.onclick=e=>{
      if(e.target.closest('[data-stop-quota]'))return dialog.close();
      const button=e.target.closest('[data-resume-quota]');
      if(!button||button.disabled||!dialog.open)return;
      const key=button.dataset.resumeQuota,purchase=update(button.closest('[data-offer]'));
      if(button.disabled)return;
      button.disabled=true;
      dialog.close();
      if(!canEdit()||dirty()||!runtime.boot.ticket_prompt||n.scope!==scopeId(runtime.boot)||n.revision!==runtime.boot.daily_revision)return showToast('状态有变化，请重新核对任务');
      void syncDaily('/api/runs','POST',{revision:n.revision,confirmed:[key],task_keys:[key],standalone:true,include_events:true,resume_quota:n.id,purchase,windows:b.game_release?.windows||{}});
    };
    document.body.append(dialog);dialog.showModal();
  }
  function secondaryPanel(){
    const p=runtime.boot?.secondary||{},scope=scopeId(runtime.boot),off=!canEdit();
    const status=!scope?'请先选择账号':p.error?'本机记录异常，请重新保存':p.enabled?'已启用':p.saved?'已保存 · 已停用':'未设置';
    return `<section class="ly-pin" data-pin-scope="${esc(scope)}">
      <div class="ly-pin-head"><label><input type="checkbox" role="switch" data-pin-toggle ${checked(p.enabled)} ${disabled(off)}>二级密码</label><span data-pin-status>${status}</span>
      <label class="ly-tickets"><input type="checkbox" role="switch" data-ticket-toggle ${checked(runtime.boot?.ticket_prompt)} ${disabled(off)}>使用点券</label><span>次数不足时提示，逐笔确认后才扣费</span></div>
      <div class="ly-pin-line"><input type="password" aria-label="当前账号的游戏二级密码" class="lx-input" autocomplete="new-password" spellcheck="false" maxlength="128" data-pin-value placeholder="${p.saved?'已加密保存，输入新密码可替换':'请输入当前账号的游戏二级密码'}" ${disabled(off)}>
      <button class="lx-btn primary" data-pin-save disabled>保存</button>
      ${p.saved||p.error?`<button class="lx-btn outline" data-pin-clear ${disabled(off)}>清除</button>`:''}</div>
      <p>仅保存在本机，当前账号的存档共用。启用后，仅在确认洗练、仓库存取、出售、联盟仓库交易或使用时光水晶、乱斗商店购买时按需提交。不会修改游戏密码。</p>
    </section>`;
  }
  async function updatePin(op){
    const box=$('[data-pin-scope]'),scope=box?.dataset.pinScope;
    if(!box||!canEdit()||!scope||scope!==scopeId(runtime.boot))return;
    const body={op,scope};
    if(op!=='clear')body.enabled=$('[data-pin-toggle]',box).checked;
    if(op==='save'){
      const field=$('[data-pin-value]',box);
      if(!field.value.trim())return;
      body.password=field.value;
      field.value='';
    }
    if(op==='clear'&&!await window.lyAsk('清除本机保存的二级密码并停用？不会改动游戏账号。'))return;
    void syncDaily('/api/secondary','PUT',body);
  }
  let softwareUpdate={busy:false,info:null};
  async function checkUpdateQuietly(){
    if(softwareUpdate.busy||!isConnected())return;
    try{softwareUpdate.info=await apiJson('/api/software-update/check',{method:'POST',body:{}});}
    catch(_){return;}
    document.querySelectorAll('[data-new-version]').forEach(el=>{el.hidden=!softwareUpdate.info?.available;});
  }
  setInterval(()=>{if(!document.hidden)void checkUpdateQuietly();},600000);
  async function softwareUpdateClick(install){
    if(softwareUpdate.busy)return;
    if(desk.busy||runtime.boot?.active_run||farmRunning()||queryBusy()||auth.busy||auth.pending)return showToast('请等待当前任务完成再更新。');
    if(dirty()||auto.promise){if(!await flushPlan())return;}
    softwareUpdate.error='';softwareUpdate.busy=true;
    renderApp(false);
    try{
      if(!install){softwareUpdate.info=await apiJson('/api/software-update/check',{method:'POST',body:{}});}
      else{
        const i=softwareUpdate.info;
        if(!i?.available)return;
        if(!await window.lyAsk(i.latest+'  ·  '+(i.size/1048576).toFixed(1)+' MB\n下载后会核验安装包，保留本机账号、存档和日常方案。'+(window.LanyueUpdate?'\n请在系统安装界面完成确认。':''),'更新懒月工作台','下载并安装'))return;
        softwareUpdate.step='正在下载安装包…';renderApp(false);
        if(!window.chrome?.webview&&!window.LanyueUpdate)throw new Error('请在独立客户端内更新。');
        await apiJson('/api/software-update/download',{method:'POST',body:{target:i.target}});
        await apiJson('/api/software-update/ready',{method:'POST',body:{}});
        if(window.chrome?.webview)window.chrome.webview.postMessage('lanyue-apply-update');
        else {
          if(window.LanyueUpdate.needsPermission?.()){
            if(await window.lyAsk('安装包已核验。请在系统设置中允许懒月安装应用，返回后继续安装。','允许安装更新','前往设置')) window.LanyueUpdate.requestPermission();
            return;
          }
          window.LanyueUpdate.install();
        }
        showToast('更新包已核验，正在打开安装程序。');
      }
    }catch(e){softwareUpdate.step=shortError(e);showToast(softwareUpdate.step);softwareUpdate.error=softwareUpdate.step;}
    finally{softwareUpdate.step='';softwareUpdate.busy=false;renderApp(false);}
  }
  function softwareUpdateRow(){
    const u=softwareUpdate.info, disabledAttr=softwareUpdate.busy?'disabled':'';
    const text=softwareUpdate.busy?(softwareUpdate.step||'正在检查版本…'):u?.available?'新版本 '+u.latest+' · '+(u.size/1048576).toFixed(1)+' MB':u?.message||'当前软件 v1.0 · 11072';
    const action='<button type="button" class="lx-btn outline sm" data-software-update="check" '+disabledAttr+'>检查更新</button>'+
      (u?.available?'<button type="button" class="lx-btn primary sm" data-software-update="install" '+disabledAttr+'>立即更新</button>':'');
    return infoRow('软件更新',text,action)+(softwareUpdate.error?'<p role="status" style="color:var(--muted);font-size:13px;line-height:1.6">'+esc(softwareUpdate.error)+'</p>':'')+(u?.available&&u.notes?'<details><summary>更新内容</summary><p style="white-space:pre-wrap;overflow-wrap:anywhere">'+esc(u.notes)+'</p></details>':'');
  }

  function renderSettings(){
    const b=runtime.boot,g=b?.game_release||{},m=g.monitor||{},local=g.local_config||{};
    const lines=softwareUpdateRow()+infoRow('账号与存档',activeProfile()?.label||'未登录',btn('data-route="account"','账号管理','user','outline sm'))+
      infoRow('游戏版本',m.current?.release?.release_version||m.current?.release_version||'尚未检测',btn('data-route="release"','版本与活动','refresh','outline sm'))+
      infoRow('本地配置',local.version?local.version+' · '+local.tables+' 张表':'尚未安装',btn('data-route="stages"','关卡图鉴','map','outline sm'))+
      infoRow('存档核对','按需读取，不会自动结算',btn('data-inspect="main_stage_status"','数据核对','book','outline sm'));
    return card('settings','游戏与配置',`<div class="v-settings">${lines}</div>${secondaryPanel()}`,msg(isConnected()?'v'+b.version:''));
  }
  function toolsHome(){
    const tiles=[
      ['box','背包与仓库','两边物品对照','data-game-tab="bag"'],
      ['moon','时光之舟','补充能量与兑换次数','data-game-tab="boat"'],
      ['note','邮件','收件箱与附件','data-inspect="mail_list"']
    ];
    return card('box','游戏工具',`<section class="tool-hub"><div>${tiles.map(([symbol,name,desc,attr])=>`<button type="button" ${attr}>
        <i>${icon(symbol,18)}</i><span><strong>${name}</strong><small>${desc}</small></span>${icon('chevronRight',15)}</button>`).join('')}</div></section>`);
  }
  // 上游 TASK_PAGES 的本机可用子集，别名和独立面板任务一并放回原分组。
  const gameKeys={
  "first": [
    "RUN_FLUSHOU",
    "RUN_WEEKEND_BUFF",
    "RUN_WEEKEND_ONLINE",
    "RUN_DEVOTE",
    "RUN_SHANFA_LIKE",
    "RUN_ARENA",
    "RUN_PET_ARENA",
    "RUN_STOVE",
    "RUN_FREE_MAZE",
    "RUN_APPRENTICE_LEARN",
    "RUN_APPRENTICE_TEACH"
  ],
  "second": [
    "RUN_VIP_GIFT",
    "RUN_MONTHCARD_REWARD",
    "RUN_FAIRY_REWARD",
    "RUN_LIVENESS"
  ],
  "newbie": [
    "RUN_PERMANENT_FASHION",
    "RUN_GROWTH_BUFF",
    "RUN_NOVICE_GIFT",
    "RUN_GROWTH_ACCEPTALL",
    "RUN_GROWTH_DUNGEON",
    "RUN_GROWTH_MANHUANG",
    "RUN_GROWTH_HALO",
    "RUN_GROWTH_DAN",
    "RUN_GROWTH_POINT",
    "RUN_FASHION_ONLINE"
  ],
  "dungeons": [
    "RUN_FOREST",
    "RUN_NINE_TOWER",
    "RUN_TEN",
    "RUN_ACCEPT_DAILY_TASKS",
    "RUN_ELITE_FREE",
    "RUN_ADVANCED_ELITE",
    "RUN_NIGHTMARE_FREE",
    "RUN_SKY",
    "RUN_WANXIANG",
    "RUN_PET_TOWER",
    "RUN_PET_PVE_FIRST",
    "RUN_PET_PVE_DAILY"
  ],
  "weekly": [
    "RUN_ARENA_SIGNUP",
    "RUN_PET_ARENA_SIGNUP",
    "RUN_ARENA_REWARD",
    "RUN_PET_ARENA_REWARD",
    "RUN_MANHUANG",
    "RUN_HALO_SOLO",
    "RUN_DEMON_TOWER2",
    "RUN_STAR_MAZE",
    "RUN_NIGHTMARE_SKY"
  ]
};
  function renderLimited(){
    const g=runtime.boot?.game_release||{},radar=g.radar||{};
    const catalog=desk.tasks.filter(timedTask);
    const ready=catalog.filter(liveEvent);
    const ids=new Set(ready.map(t=>String(eventWindow(t.key).id)));
    const openRows=(radar.activities||[]).filter(a=>a.status==='open'&&!ids.has(String(a.id)));
    const linkedExtra=openRows.filter(a=>releaseTaskKeys(a).length);
    const other=openRows.filter(a=>!releaseTaskKeys(a).length);
    const unknown=catalog.filter(t=>!eventWindow(t.key)||eventWindow(t.key).state==='unknown');
    const more=btn('data-route="release"','版本与活动','clock','outline sm');
    const tools=['activity_calendar'];
    if(ready.some(t=>t.key==='RUN_RELIC_TREASURE'))tools.push('relic_explore');
    if(eventWindow('RUN_REBIRTH_TRIAL')?.state==='open')tools.push('rebirth_trial');
    const issue=unknown.length?'有 '+unknown.length+' 项排期待核对，请在「版本与活动」同步配置。':'';
    const heading=`<div class="v-tools">${quickTools(tools)}${more}</div>`;
    const rows=ready.map(dailyRow).join('');
    const linkedDetails=linkedExtra.length?`<details class="event-extra"><summary>同一活动的关联子日程 · 可由已接入任务执行（${linkedExtra.length}）</summary>
      <p>这些阶段/子日程与上方开放任务属于同一官方活动，点击下方按钮可按对应任务执行。</p>
      ${linkedExtra.map(a=>infoRow(a.name,releaseRowSummary(a),releaseCapAction(a))).join('')}</details>`:'';
    const otherDetails=other.length?`<details class="event-extra"><summary>其他开放日程 ${other.length} 条（礼包/充值、活动总览或未接入自动执行）</summary>
      <p>礼包、签到、充值与总览类日程不属于工作台自动执行玩法；未接入项目仅展示官方窗口，不会自动领取或付费。</p>
      ${other.map(a=>infoRow(a.name,'截至 '+stamp(a.end),releaseCapAction(a))).join('')}</details>`:'';
    const details=linkedDetails+otherDetails;
    const body=heading+`<div class="v-list lx-daily-body">
      ${rows?`<div class="plan-list-note">勾选左侧即可加入日常方案</div><div class="lx-daily-head"><span title="加入日常方案"></span><span>当前开放 · ${ready.length} 项</span><span>玩法选项</span><span>执行次数</span><span>最近一轮</span><span>操作</span></div>${rows}`:
        softEmpty('clock',issue?'排期尚未核实':'当前没有可执行的限时活动',issue||'可以查看活动排期。')}
      ${details}</div>`;
    return card('clock','活动副本',body,syncBtn(),msg(workIssue()||issue||'按北京时间显示开放活动，剩余次数以存档为准。')+
      `<div class="v-actions">${fallbackButtons()||btn('data-route="legacy"','全部任务','list','outline sm')}</div>`);
  }
  function gameList(route,tools=[],more=''){
    const {icon:mark,label}=REFERENCE_NAV.find(x=>x.id===route);
    return renderCollection(mark,label,gameKeys[route].map(findTask),tools,more);
  }
  const gameSub={tools:'home',fun:'collect',backup:'market',newbie:'buff'};
  const noviceTab=(id,label,keys,tools=[])=>[id,label,()=>renderCollection('book',label,keys.map(findTask),tools)];
  const childPages={
    tools:[
      ['home','工具总览',toolsHome],
      ['bag','背包/仓库',renderBag],
      ['boat','时光之舟',boatPage]
    ],
    fun:[
      ['quick','快捷抓宠',()=>'<div id="petQuickSlot" class="dpet-slot"></div>'],
      ['caveShop','藏宝仙魄商店',()=>toolBody('caveShop')],
      ['collect','灵宠采集',()=>renderCollection('paw','灵宠采集',[findTask('RUN_PET_COLLECT')],['pet_collect_status','pet_roster_status'],btn('data-native-quick','采集与派遣','paw','outline sm'))],
      ['dispatch','幻兽派遣',()=>renderCollection('paw','幻兽派遣',[findTask('RUN_FAIRY_REWARD')],['fairy_dispatch'],btn('data-route="fairy"','派遣表','book','outline sm'))],
      ['feed','幻兽喂养',()=>renderCollection('paw','幻兽喂养',[findTask('RUN_FAIRY_FEED')],['fairy_feed'])]
    ],
    backup:[
      ['market','黑市',()=>gameReport('black_market_status')],
      ['wish','许愿池',()=>renderCollection('gift','许愿池',[findTask('RUN_WISH_POOL_REWARD')],['wish_pool'],btn('data-route="wish"','许愿池奖励表','gift','outline sm'))],
      ['union','联盟仓库',()=>gameReport('union_warehouse')],
      ['stove','炼丹炉',()=>gameReport('stove_recipes')]
    ],
    newbie:[
      noviceTab('buff','成长双倍buff',['RUN_GROWTH_BUFF']),
      ['fashion','永久时装',()=>renderCollection('book','永久时装',['RUN_PERMANENT_FASHION','RUN_FASHION_ONLINE'].map(findTask),['fashion_online'],btn('data-native-quick','玉珠商店','box','outline sm'))]
    ]
  };
  function pageChildren(id){return id==='brush'?REF_BRUSH_TABS:id==='pvp'?REF_PVP_TABS:childPages[id]||[];}
  // All handlers here operate on one recent read for the current account and slot.
  const toolPages={
    fashion:['玉珠商店','box',{jade:'选购商品'},'返回永久时装'],
    collect:['采集与派遣','paw',{start:'派遣宠物',reward:'普通领取',cycle:'领取并续派',album:'采集相册'},'返回采集日常'],
    caveShop:['藏宝仙魄商店','box',{scrolls:'选购卷轴'},''],
    market:['黑市','coins',{single:'灵魂单买',refresh:'免费刷新',soul:'灵魂自动购买',ticket:'点券单买',auto:'点券自动购买'},'行情明细'],
    bag:['背包与仓库','box',{move:'存入 / 取出',sell:'出售物品',runes:'批量出售灵符'},'库存对照'],
    crystal:['时光之舟','moon',{use:'使用水晶'},''],
    brawl:['灵宠乱斗','paw',{shop1:'乱斗商店',shop2:'符箓商店',shop3:'天赋商店'},'乱斗战绩'],
    union:['联盟仓库','layers',{buy:'购买材料',donate:'捐献材料',fund:'自动筹资购买'},'库存明细'],
    feed:['幻兽喂养','paw',{spirit:'灵魂喂养',both:'主副角色同喂',item:'妖元喂养'},'日常方案'],
    wish:['许愿池','gift',{wish:'单格许愿',manual:'手动计划',ranked:'排序许愿',random:'随机许愿',claim:'领取上期奖励'},'奖励表与日常']
  };
  const native={view:null,quick:'',cmd:'',pick:-1,source:'bag',pending:false,pendingPage:'',pendingCmd:'read'};
  const currentTool=()=>['bag','boss','brawl'].includes(state.route)?state.route:
    state.route==='tools'&&gameSub.tools==='boat'?'crystal':
    ['tools','fun','backup','newbie'].includes(state.route)?gameSub[state.route]:'';
  const validTool=k=>native.view?.scope===scopeId(runtime.boot)&&native.view.page===k?native.view:null;
  const unionNumber=v=>v!=null&&v!==''&&Number.isFinite(Number(v))?Number(v):null;
  const unionCurrency=r=>Number(r?.currency)===101026007?'魂石':Number(r?.currency)===101026013?'魂玉':'材料';
  function unionTerms(d,r,cmd,count,pay='material',donors=[]) {
    if(!r)return {error:'请选择'+(cmd==='donate'?'背包材料':'仓库材料')};
    if(!Number.isSafeInteger(count)||count<1||count>2147483647)return {error:'请输入正整数数量'};
    const available=unionNumber(cmd==='donate'?r.count:r.stock);
    const used=unionNumber(cmd==='donate'?d.sellUsed:pay==='contribution'?d.contributionUsed:d.used);
    const limit=unionNumber(cmd==='donate'?r.sellMax:pay==='contribution'?r.contributionBuyMax:r.buyMax);
    const remaining=used!=null&&limit!=null?Math.max(0,limit-used):null;
    if(cmd!=='donate'&&pay==='material'&&Object.hasOwn(d,'materialBuyMax')&&d.materialBuyMax==null)return {error:'未能读取当前联盟职务的材料购买额度，请重新读取'};
    if(available!=null&&count>available)return {error:cmd==='donate'?'超过背包持有数量':'超过仓库库存'};
    if(remaining!=null&&count>remaining)return {error:'超过今日剩余可'+(cmd==='donate'?'捐献':'购买')+'数量（'+remaining+'）'};
    const currency=unionCurrency(r),wallet=d.wallet||{};
    if(cmd==='donate'){
      const reward=unionNumber(r.sellCount);
      return {text:'捐献 '+count+' 件'+(reward!=null?' · 预计返还 '+reward*count+' '+currency:'')};
    }
    if(cmd==='fund'&&!donors.length)return {error:'请指定筹资材料'};
    let cost;
    if(pay==='contribution')cost=unionNumber(r.unionMoney)==null?null:Number(r.unionMoney)*count;
    else {
      const [limit,factor]=String(r.discount??'').split(';').map(Number);
      if(Number.isFinite(limit)&&Number.isFinite(factor)&&unionNumber(r.buyCount)!=null&&unionNumber(d.used)!=null){
        const discounted=Math.min(count,Math.max(0,limit-Number(d.used)));
        cost=Number(r.buyCount)*(count-discounted+discounted*factor);
      }
    }
    if(cost==null||!Number.isFinite(cost)||cost<0)return {error:'未取得有效价格，请重新读取'};
    const label=pay==='contribution'?'联盟贡献':currency;
    const balance=unionNumber(pay==='contribution'?wallet.contribution:currency==='魂石'?wallet.stone:currency==='魂玉'?wallet.jade:null);
    if(cmd!=='fund'&&balance!=null&&cost>balance)return {error:label+'不足：需要 '+cost+'，当前 '+balance};
    return {text:'购买 '+count+' 件 · 预计消耗 '+cost+' '+label+(cmd==='fund'?'（必要时按所选材料筹资）':balance!=null?' · 预计剩余 '+(balance-cost):'')};
  }
  function unionDraft(d,cmd){
    const row=d?.rows[Number($('[data-native-row]:checked:not(:disabled)')?.dataset.nativeRow)];
    const count=Number($('[data-nnum=count]')?.value);
    const pay=$('[data-nsel=pay]')?.value||'material';
    const donors=$$('[data-ncheck^="donor:"]:checked:not(:disabled)').map(c=>d?.rows[Number(c.dataset.ncheck.split(':')[1])]).filter(Boolean);
    return {row,count,pay,donors,...unionTerms(d||{},row,cmd,count,pay,donors)};
  }
  function refreshUnionDraft(){
    const k=currentTool(),d=validTool(k)?.data;
    if(k!=='union'||!d)return;
    const cmd=native.cmd in toolPages.union[2]?native.cmd:'buy';
    const draft=unionDraft(d,cmd),label=$('[data-union-preview]'),go=$('.v-foot [data-native-do]');
    if(label){label.textContent=draft.error||draft.text;label.classList.toggle('is-error',!!draft.error);}
    if(go)go.disabled=!!draft.error||native.pending||!!native.view?.busy||!canEdit();
  }
  function toolList(k,cmd,d){
    if(!d)return '';
    const labels={bag:'背包',warehouse:'普通仓库',super:'超级仓库',rune:'未镶嵌灵符'};
    const loc=k==='bag'?(cmd==='move'?native.source:cmd==='sell'?'bag':'rune'):k==='union'?(cmd==='donate'?'bag':'stock'):'';
    let body='';
    d.rows.forEach((r,i)=>{
      if(loc&&r.location!==loc)return;
      if(k==='brawl'&&cmd!=='shop'+r.tab)return;
      let title=r.name,line='',amount='',locked=false,selectable=true;
      if(k==='caveShop'||k==='fashion'){
        const off=disabled(native.pending||native.view?.busy||!r.left||d.balance<r.price);
        body+=`<div class="ot-row"><input type="checkbox" data-scroll-pick="${i}" id="scroll-${i}" ${off}>
          <label for="scroll-${i}"><b>${esc(r.name)}</b><small>${r.price} ${d.currency||'仙魄'} / 份 · 每份 ${r.units} 件 · ${k==='fashion'?(r.limit===-1?'不限购 · 单次最多 999 份':'限购 '+r.limit+'，剩 '+r.left):'本'+r.period+'已购 '+r.used+'，剩 '+r.left}</small></label>
          <input class="lx-input" style="width:74px" type="number" data-scroll-count="${i}" min="1" max="${r.left}" value="1" aria-label="${esc(r.name)} 数量" ${off}></div>`;
        return;
      }
      if(k==='collect'){
        title=(r.id+1)+' 号 · '+r.name;
        line=r.material?r.pet+' · '+[3,6,12][r.gear]+' 小时 · '+r.output+' 件':'可派遣空闲宠物';
        amount=r.free?(r.material?'已领 · 可派遣':'空闲'):r.due?'可领取':new Date(r.finish).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'})+' 完成';
        selectable=cmd!=='cycle';
        locked=cmd==='start'?!r.free:!r.due;
      }else if(k==='brawl'){
        line=r.limit;
        amount=r.price+' '+r.currency;
        locked=!r.price||r.left===0||d.wallet[r.key]<r.price;
      }else if(k==='market'){
        line=r.count+' 件'+(r.discount?' · '+r.discount+' 折':'');
        amount=r.bought?'已购买':r.price+' '+r.currency;
        selectable=cmd==='single'?r.can_buy:cmd==='ticket'&&r.currency==='点券'&&!r.bought;
      }else if(k==='bag'){
        locked=r.locked===true||(cmd==='sell'&&!r.sellable);
        line=cmd==='runes'?r.detail||'未镶嵌':r.kind+(r.sellable?' · 单价 '+(r.price??'—'):' · 不可出售');
        if(cmd==='runes')title='灵符 '+(i-d.rows.findIndex(x=>x.location==='rune')+1)+' · '+title;
        amount=locked?(r.locked?'锁定':'不可售'):'× '+r.count;
      }else if(k==='union'){
        line=cmd==='donate'?'每件返还 '+r.sellCount+' '+unionCurrency(r):'现价 '+r.currentCost+' '+unionCurrency(r)+' · 贡献价 '+r.unionMoney+' · 材料日限 '+r.buyMax;
        amount=(cmd==='donate'?'持有 ':'库存 ')+(r.stock??r.count);
      }else if(k==='feed'){
        line=(r.role?'副角色':'主角色')+' · Lv.'+r.level+' → '+r.to;
        line+=(r.step!=null?' · '+r.step+' 阶':'')+(r.left!=null?' · 今日余 '+r.left+' 次':'');
        amount=cmd==='item'?'妖元喂养 1 次':'喂满估算 '+r.feeds+' 次 · '+r.cost+' 灵魂';
        selectable=cmd!=='both';
      }else if(k==='wish'){
        title=r.pos+' 号 · '+title;
        line='中奖 '+r.reward+' · 保底 '+r.base;
        amount='参与 '+r.joined+' · 余 '+(r.left??'—')+' 次';
        selectable=cmd==='wish'&&r.left!==0;
      }
      if(k==='wish'&&cmd==='manual'){
        body+=`<label class="ot-row"><i></i><span><b>${esc(title)}</b><small>${esc(line)} · 各次灵魂 ${esc(r.costs.join('/'))}</small></span><select class="lx-select" data-goal="${i}"><option value="">跳过</option><option value="1">目标 1 次</option><option value="10">目标 10 次</option></select></label>`;
        return;
      }
      const multi=cmd==='runes';
      body+=`<label class="ot-row ${locked?'ot-off':''}">
        ${selectable?`<input type="${multi?'checkbox':'radio'}" name="toolrow" data-native-row="${i}" ${checked(i===native.pick)} ${disabled(locked)}>`:'<i></i>'}
        <span><b>${esc(title)}</b><small>${esc(line)}</small>${k==='feed'&&Number.isFinite(r.exp)&&r.expNeed>0?`<small>经验 ${esc(r.exp)} / ${esc(r.expNeed)}</small><progress max="${esc(r.expNeed)}" value="${esc(r.exp)}"></progress>`:''}</span><strong>${esc(amount)}${k==='collect'&&!r.free&&!r.due&&Number.isFinite(r.finish)?`<small data-pg-finish="${r.finish}"></small>`:''}</strong></label>`;
    });
    return `<div class="ot-list ${k==='collect'?'pg-sites':k==='feed'?'pg-feeds':''}">${body?body+'<p hidden data-pg-zero>没有匹配项，请更换搜索词或清空搜索。</p>':'<p>当前没有符合条件的物品或目标。</p>'}</div>`;
  }
  function photoList(d){
    const material=Number($('[data-photo-material]')?.value),filter=$('[data-photo-state]')?.value;
    const ids=d.materials.find(m=>m.id===material)?.photos;
    const photos=d.photos.filter(p=>(!ids||ids.includes(p.id))&&(!filter||p.owned===(filter==='owned')));
    const rows=photos.map(p=>{
      const when=p.time?new Date(Number(p.time)).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'}):'';
      const detail=[p.group,p.pet,p.level?'Lv.'+p.level:'',when].filter(Boolean).join(' · ');
      return `<div class="ot-row"><i></i><span><b>${esc(p.name)}</b><small>${esc(detail)}</small></span><strong>${p.owned?'已收集':'未收集'}</strong></div>`;
    });
    return '<div class="ot-summary">当前列表 '+rows.length+' 张</div><div class="ot-list">'+(rows.join('')||'<p>没有符合条件的照片。</p>')+'</div>';
  }
  let siteTimer;
  function tickSites(){
    clearTimeout(siteTimer);
    let active=false;
    for(const el of document.querySelectorAll('[data-pg-finish]')){
      const n=Math.max(0,Math.ceil((Number(el.dataset.pgFinish)-Date.now())/1000));
      if(!n){el.textContent='请刷新核对是否到期';continue;}
      active=true;
      el.textContent='预计剩余 '+[Math.floor(n/3600),Math.floor(n/60)%60,n%60].map(v=>String(v).padStart(2,'0')).join(':');
    }
    if(active)siteTimer=setTimeout(tickSites,1000);
  }
  function pgWelcome(k,actions,cmd,mark,run,title){
    const guides={
      feed:['选定角色与幻兽，查看等级、经验和今日余量。','主副角色分别计算，按各自额度停止。','使用妖元喂养所选幻兽一次。'],
      collect:['选择空闲工位和宠物，安排 3、6 或 12 小时采集。','只领取一个到期工位，不续派。','按原配置领取并续派所有到期工位。','按材料查看已收集与缺少的照片。'],
      union:['查看今日购买量、材料与分段价格。','从背包选择可捐献材料，确认数量。','先核对魂石、魂玉和贡献，再决定是否筹资。'],
      wish:['查看单格消耗与保底奖励。','按已许次数补到目标。','按优先级选池，消耗灵魂。','随机选择奖池，消耗灵魂。','仅检查并领取上期奖励。'],
      bag:['查看背包、普通仓库和超级仓库的可转移数量。','出售后不可撤销，请核对物品数量。','只选择未锁定灵符，逐件核对。'],
      market:['按库存和背包容量核对。','只使用剩余 VIP 免费刷新。','购买未购灵魂商品，不花点券。','只购买选中的一份四折商品。','按预算购买勾选商品，需点券权限。'],
      brawl:['查看乱斗商店价格与限购。','查看符箓库存与兑换条件。','查看天赋商品与兑换条件。'],
      caveShop:['读取仙魄余额、卷轴单价与今日可购数量。'],
      fashion:['读取玉珠余额、商品价格及本期剩余限购。']
    };
    return `<div class="pg-welcome"><h3>${icon(mark,18)} ${esc(run?'正在处理…':title+' · 操作说明')}</h3>
      ${Object.entries(actions).map(([id,name],i)=>`<p class="${cmd===id?'active':''}"><b>${esc(name)}</b>${esc(guides[k]?.[i]||'读取存档查看可用目标。')}</p>`).join('')}
      ${run?'':btn('data-native-do="read"','读取当前存档','refresh','outline sm',!canEdit())}</div>`;
  }
  function toolBody(k){
    const [title,mark,actions,quick]=toolPages[k],v=validTool(k),cmd=native.cmd in actions?native.cmd:Object.keys(actions)[0];
    const run=native.pending||native.view?.busy,d=v?.ready&&!(run&&['collect','fashion'].includes(k))?v.data:null;
    const bar=nativeBar(k,{idle:`读取当前存档后，可查看${title}的可用目标与额度。`});
    const pick=d?.rows[native.pick];
    const source=native.source;
    const chips=Object.entries(actions).map(([id,label])=>`<button data-native-mode="${id}" aria-pressed="${cmd===id}" ${disabled(run)}>${esc(label)}</button>`).join('');
    const check=(name,label,off=false)=>`<label class="v-check"><input type="checkbox" data-ncheck="${name}" ${disabled(off)}>${esc(label)}</label>`;
    const number=(name,label,value=1)=>`<label class="ot-num">${label}<input class="lx-input" type="number" min="1" step="1" value="${value}" data-nnum="${name}"></label>`;
    const choose=(name,label,opts,value)=>`<label class="ot-num">${label}<select class="lx-select" data-nsel="${name}">${options(opts,value)}</select></label>`;
    const storage=[['bag','背包'],['warehouse','普通仓库'],['super','超级仓库']];
    let fields='',note='',pre='',button=actions[cmd];
    if(k==='market'){
      if(cmd==='single')note='选择一份未购买的灵魂商品。按上游价格和对应背包容量核对。';
      else if(cmd==='refresh')note='使用 1 次 VIP 免费刷新。免费额度用完即停，不消耗点券刷新。';
      else if(cmd==='soul')note='购买当前未购的灵魂商品，用完 VIP 剩余免费刷新后停止。不花点券。';
      else{
        note=cmd==='ticket'?'只买选中的一份四折商品。':'只购勾选的四折商品，按本次预算和余额执行。仅使用免费刷新。';
        fields=`<b>商店点券权限 · 组合 001</b><div class="ot-checks">${[1,2,3].map(i=>check('bit'+i,'确认 '+i)).join('')}</div>${number('budget','本次点券预算',0)}`;
        if(cmd==='auto')fields+=check('allow','允许花点券')+check('auto','自动购买选中商品')+`<div class="ot-goods">${Object.entries(d?.goods||{}).map(([name,cost])=>check('good:'+name,name+' '+cost,true)).join('')}</div>`;
      }
    }else if(k==='bag'){
      if(cmd==='move'){
        pre=choose('source','位置',storage,source);
        fields=choose('target','转移至',source==='bag'?storage.slice(1):storage.slice(0,1),source==='bag'?'warehouse':'bag');
        note='普通仓库和超级仓库分别与背包互通。按当前配置核对物品、数量与余额。';
      }else note=cmd==='sell'?'按所选数量出售，不可撤销。':'可多选未锁定的背包灵符，逐件出售。失败即停。';
      if(cmd!=='runes')fields+=number('count','数量');
      const cap=d?.capacity?.[cmd==='move'?source:cmd==='runes'?'rune':'bag'];
      if(cap)pre+=`<small>${esc(Object.entries(cap).map(([name,r])=>name+' '+r.used+'/'+(r.max??'—')).join(' · '))}</small>`;
    }else if(k==='union'){
      if(cmd==='buy')fields+=choose('pay','支付方式',[['material','材料'],['contribution','联盟贡献']],'material');
      fields+=number('count','数量');
      if(cmd==='fund')fields+=`<b>可捐献的材料</b>${(d?.rows||[]).map((r,i)=>r.location==='bag'?check('donor:'+i,r.name+' × '+r.count):'').join('')}`;
      fields+=`<div class="union-preview" data-union-preview aria-live="polite">${esc(d?unionTerms(d,pick,cmd,1).error||unionTerms(d,pick,cmd,1).text:'读取状态后可核对费用')}</div>`;
      note=cmd==='fund'?'仅在材料不足时按勾选顺序捐献补足，再购买目标。':cmd==='buy'?'按今日已购数量计算分段优惠，提交前核对。':'捐献不可撤销，请核对返还材料和数量。';
    }else if(k==='feed'){
      fields=cmd==='item'?'':number('count','每只喂养次数')+check('all','喂到可用上限');
      note=cmd==='both'?'分别喂养主、副角色身上的幻兽，各自计算额度。':cmd==='item'?'消耗妖元喂养一次。':'使用灵魂，按角色等级、余额和实际额度停止。';
    }else if(k==='brawl'){
      fields=number('count','购买数量')+'<div data-brawl-total>选中商品后显示总价</div>';
      note='按当前赛季的在售清单、限购和余额购买。';
      button='购买商品';
    }else if(k==='wish'){
      note=cmd==='claim'?(d?.claim?'有上期奖励可领。':'暂未发现可领取奖励。'):'选择一格许愿一次，按本期和单池次数核对。';
      if(cmd==='manual')note='给需要的格子选目标次数，已许次数计入目标。按等级与本期限制补齐。';
      if(cmd==='ranked')note='按推荐道具优先级自动选池，按等级补到目标次数，消耗灵魂。';
      if(cmd==='random')note='按随机选池策略，自动补到目标次数，消耗灵魂。';
      if(cmd==='wish')fields='<div data-wcost>选中格子后显示灵魂消耗表</div>';
    }
    if(k==='caveShop'||k==='fashion'){
      note=k==='fashion'?'只花玉珠，需启用二级密码。请核对限购和数量，搜索会保留已选商品。':'按最新日限或周限选购。仅花仙魄，勾选后可逐项修改数量。搜索不会取消已勾选商品。';
      fields='<strong data-cave-total>尚未选择'+(k==='fashion'?'商品':'卷轴')+'</strong>';button='核对并购买';
    }
    if(k==='collect'){
      note=cmd==='cycle'?'依次普通领取全部到期位置，按原宠物、材料和时长续派。异常即停。':cmd==='reward'?'只领选中的到期位置，不翻倍、不强制出片。':'选择空闲位置和宠物。材料解锁以游戏内关卡进度为准。';
      if(d&&cmd==='start'){
        const pets=d.pets.filter(p=>!p.busy).map(p=>[p.id,p.name+' · Lv.'+(p.level??'—')]);
        fields=choose('animal','宠物',[[ '',pets.length?'请选择':'无空闲宠物'],...pets],'')+
          choose('material','材料',[['','请选择'],...d.materials.map(r=>[r.id,r.kind+' · '+r.name])],'')+
          choose('gear','时长',d.hours.map((h,i)=>[i,h+' 小时']),0)+'<small data-photo></small>';
      }
      if(d&&cmd==='cycle')fields='<b>到期 '+d.rows.filter(r=>r.due).length+' 处</b>';
    }
    if(['bag','brawl','union','caveShop','fashion'].includes(k))fields+=`<small>二级密码：${runtime.boot?.secondary?.enabled?'已启用':'未启用'} · <button type="button" data-section="settings" class="ot-link">游戏与配置</button></small>`;
    const can=(k!=='feed'||cmd==='both'||!!pick)&&!['caveShop','fashion'].includes(k)&&!!d&&(k!=='collect'||(cmd==='cycle'&&d.rows.some(r=>r.due)))&&!run&&canEdit()&&(k!=='brawl'||!!pick)&&(k!=='union'||!!pick&&!unionTerms(d,pick,cmd,1).error)&&(cmd!=='claim'||d.claim)&&(cmd!=='refresh'||d.free>0);
    const linked={market:['RUN_FUN_BLACK_MARKET','黑市灵魂购买及免费刷新（消耗灵魂，不买点券商品）'],wish:['RUN_WISH_POOL_REWARD','上期领奖；按选项决定是否使用已有灵魂许愿']}[k];
    const addPlan=linked&&findTask(linked[0])?`<label class="run-summary"><input type="checkbox" data-task-toggle="${linked[0]}" ${checked(desk.plan.has(linked[0]))} ${disabled(selectionLocked()||!canEdit()||run)} title="${selectionLocked()?'勾选已锁定，请在一键日常解锁':''}">加入一键日常 · ${linked[1]}</label>`:'';
    if(k==='collect'&&cmd==='album'&&d){
      const filters=d.album?`<div class="ot-top">
        <select class="lx-select" aria-label="照片范围" data-photo-material>${options([['','全部材料'],...d.materials.map(m=>[m.id,m.kind+' · '+m.name])],'')}</select>
        <select class="lx-select" aria-label="收集状态" data-photo-state>${options([['','全部状态'],['owned','已收集'],['missing','未收集']],'')}</select></div>
        <div data-photo-list>${photoList(d)}</div>`:'<p>本次没有读取到相册，无法判断缺图情况。</p>';
      return card(mark,title,'<div class="ot-tabs">'+chips+'</div><div class="ot-summary">'+esc(d.facts)+'</div>'+filters,
        btn('data-native-quick',quick,'','outline sm',run)+btn('data-native-do="read"','刷新状态','refresh','outline sm',!canEdit()||run),
        msg(v.message||'相册只读，不消耗资源。'),bar);
    }
    if(k==='collect'&&cmd==='album')note='读取存档后可按材料和收集状态查看照片。';
    let body=`${addPlan}${k==='caveShop'||k==='fashion'?'':'<div class="ot-tabs">'+chips+'</div>'}
      <div class="ot-summary">${esc(d?.facts||v?.message||'读取当前角色后，显示可用目标与额度。')}</div>
      <div class="ot-grid pg-native"><div>
        <div class="ot-top">${pre}${d&&k!=='collect'?'<input class="lx-input" type="search" data-nsearch placeholder="搜索名称">':''}</div>
        ${d?toolList(k,cmd,d):pgWelcome(k,actions,cmd,mark,run,title)}
      </div><aside><h3>${esc(actions[cmd])}</h3><p>${esc(note)}</p>${fields}
      </aside></div>`;
    const manual=k==='brawl'?btn('data-native-do="match"','手动乱斗','play','primary sm',!!run||!canEdit()):'';
    return card(mark,title,body,manual+(quick?btn('data-native-quick',quick,'','outline sm',run):'')+btn('data-native-do="read"',d?'刷新状态':'读取状态','refresh','outline sm',!!run||!canEdit()),
      msg(v?.message||workIssue()||'选择目标后执行，操作完成后自动回读。')+(cmd==='album'&&!run?'':v?.busy?'':btn('data-native-do="'+cmd+'"',button,'play','primary',!can||run)),bar);
  }
  function shopOrder(d){
    const items=[],lines=[];
    let cost=0;
    for(const el of $$('[data-scroll-pick]:checked')){
      const i=el.dataset.scrollPick,r=d.rows[i],count=Number($('[data-scroll-count="'+i+'"]').value);
      if(!Number.isSafeInteger(count)||count<1||count>r.left)throw Error('请检查数量和剩余限购');
      items.push({id:r.id,count});
      lines.push(r.name+' × '+count*r.units+' 件 · '+count*r.price+' '+(d.currency||'仙魄'));
      cost+=r.price*count;
    }
    if(!items.length)throw Error(d.currency?'尚未选择商品':'尚未选择卷轴');
    if(!Number.isSafeInteger(cost)||cost>d.balance)throw Error((d.currency||'仙魄')+'不足，合计 '+cost);
    return {items,cost,lines};
  }
  function nativeInput(t){
    if(t.matches('[data-scroll-pick],[data-scroll-count]')){
      if(t.hasAttribute('data-scroll-count')){
        const pick=$('[data-scroll-pick="'+t.dataset.scrollCount+'"]');
        if(pick&&!pick.disabled)pick.checked=true;
      }
      const buy=$('[data-native-do=scrolls],[data-native-do=jade]'),label=$('[data-cave-total]');
      if(!buy||!label)return true;
      buy.disabled=true;
      try{
        const d=validTool(currentTool()).data,o=shopOrder(d);
        label.textContent=o.items.length+' 种 · 消耗 '+o.cost+' '+(d.currency||'仙魄')+' · 余 '+(d.balance-o.cost);
        buy.disabled=native.pending||native.view.busy||!canEdit()||(currentTool()==='fashion'&&!runtime.boot?.secondary?.enabled);
      }catch(e){label.textContent=e.message;}
      return true;
    }
    const k=currentTool(),d=validTool(k)?.data;
    if(k==='collect'&&d&&t.matches('[data-photo-material],[data-photo-state]')){
      $('[data-photo-list]').innerHTML=photoList(d);
      return true;
    }
    if(k==='collect'&&d&&t.matches('[data-nsel],[data-native-row]')){
      const mat=d.materials.find(m=>m.id===Number($('[data-nsel=material]')?.value));
      const photo=$('[data-photo]');
      if(photo)photo.textContent=!mat?'':!d.album?'未读取到相册':mat.missing.length?'缺图：'+mat.missing.join('、'):'本材料无缺图';
      const go=$('[data-native-do=start],[data-native-do=reward]');
      if(go)go.disabled=!canEdit()||native.pending||native.view.busy||!$('[data-native-row]:checked:not(:disabled)')||
        (go.dataset.nativeDo==='start'&&(!mat||!$('[data-nsel=animal]')?.value||!$('[data-nsel=gear]')?.value));
      return true;
    }
    if(k==='union'&&t.matches('[data-native-row],[data-nnum=count],[data-nsel=pay],[data-ncheck^="donor:"]')){
      if(t.matches('[data-native-row]'))native.pick=Number(t.dataset.nativeRow);
      refreshUnionDraft();
      return true;
    }
    if(k==='brawl'&&t.matches('[data-native-row],[data-nnum=count]')){
      const r=d?.rows[Number($('[data-native-row]:checked')?.dataset.nativeRow)];
      const n=Number($('[data-nnum=count]')?.value);
      const buy=$('[data-native-do^="shop"]');
      if(buy)buy.disabled=!r||!canEdit()||!Number.isSafeInteger(n)||n<1||(r.left!=null&&n>r.left)||r.price*n>d.wallet[r.key];
      if(r&&$('[data-brawl-total]'))$('[data-brawl-total]').textContent=Number.isSafeInteger(n)&&n>0?'合计 '+n*r.price+' '+r.currency:'请输入正整数';
    }
    if(t.matches('[data-nsearch]')){
      const list=t.closest('.ot-grid')?.querySelector('.ot-list');if(!list)return true;
      const rows=[...list.querySelectorAll('.ot-row')];
      for(const row of rows)row.hidden=!row.textContent.toLowerCase().includes(t.value.trim().toLowerCase());
      const empty=list.querySelector('[data-pg-zero]');
      if(empty)empty.hidden=rows.some(r=>!r.hidden);
      if(list.classList.contains('pg-feeds')&&list.querySelector('[hidden] input:checked')){
        list.querySelector('[hidden] input:checked').checked=false;native.pick=-1;
        const go=$('.v-foot [data-native-do]');if(go)go.disabled=true;
      }
      return true;
    }
    if(t.matches('[data-nsel=source]')){native.source=t.value;native.pick=-1;renderApp();return true;}
    if(t.matches('[data-native-row]')){
      native.pick=Number(t.dataset.nativeRow);
      if(k==='feed'){
        const go=$('.v-foot [data-native-do]');
        if(go)go.disabled=!canEdit()||native.pending||!!native.view?.busy;
      }
      const cost=$('[data-wcost]');
      if(cost)cost.textContent='各次灵魂消耗：'+d.rows[native.pick].costs.join(' / ');
      return true;
    }
    if(!t.matches('[data-ncheck]'))return false;
    if(k==='market'&&$('.ot-goods')){
      const on=$('[data-ncheck=allow]').checked&&$('[data-ncheck=auto]').checked;
      for(const c of document.querySelectorAll('.ot-goods input')){c.disabled=!on;if(!on)c.checked=false;}
    }
    if(t.dataset.ncheck==='all')$('[data-nnum=count]').disabled=t.checked;
    return true;
  }
  async function toolParams(k,cmd){
    if(k==='brawl'&&cmd==='match')return await window.lyAsk('打开当前存档的原版手动乱斗窗口？点击窗口内的「开始匹配」才会参战。')?{}:null;
    const d=validTool(k)?.data;
    if(k==='caveShop'||k==='fashion'){
      const {items,cost,lines}=shopOrder(d);
      return await window.lyAsk([activeProfile().label+(k==='fashion'?' · 玉珠商店':' · 购买卷轴'),...lines,'消耗 '+cost+' '+(d.currency||'仙魄')+'，剩余 '+(d.balance-cost)+'。','逐件提交，失败即停，已购买部分不可撤销。确认购买？'].join('\n'))?{items,cost}:null;
    }
    if(k==='collect'){
      const row=d.rows[Number($('[data-native-row]:checked:not(:disabled)')?.dataset.nativeRow)];
      const label=activeProfile().label+' · '+toolPages.collect[2][cmd];
      const items=cmd==='cycle'?d.rows.filter(r=>r.due):row?[row]:[];
      if(!items.length)throw Error('请选择可操作的位置');
      let params={},lines=[];
      if(cmd==='start'){
        const entity=$('[data-nsel=animal]').value,gear=Number($('[data-nsel=gear]').value);
        const pet=d.pets.find(p=>p.id===entity&&!p.busy),mat=d.materials.find(m=>m.id===Number($('[data-nsel=material]').value));
        if(!row.free||!pet||!mat||!d.hours[gear])throw Error('请检查位置、宠物、材料和时长');
        params={pos:row.id,entity,material:mat.id,gear};
        lines.push((row.id+1)+' 号 · '+pet.name+' · '+mat.name+' · '+d.hours[gear]+' 小时');
      }else{
        if(cmd==='reward')params.pos=row.id;
        for(const r of items)lines.push((r.id+1)+' 号 · '+r.name+' × '+r.output+(cmd==='cycle'?' · 续派 '+r.pet+' '+[3,6,12][r.gear]+' 小时':''));
      }
      return await window.lyAsk([label,...lines,'不使用点券，异常即停。确认执行？'].join('\n'))?params:null;
    }
    if(k==='bag'&&['toStore','toBag'].includes(cmd)){
      const items=matchesBoth(d,cmd).map(r=>r.slice(0,3));
      if(!items.length||cmd!==packing)return null;
      return await window.lyAsk(`${activeProfile().label} · ${packName(cmd)} · ${packKind}\n转移清单中的 ${items.length} 组，共 ${items.reduce((a,r)=>a+r[1],0)} 件？逐组核对，失败即停，已完成部分不会回滚。`)?{items,kind:packKind}:null;
    }
    const take=n=>$('[data-nsel="'+n+'"]')?.value;
    const yes=n=>$('[data-ncheck="'+n+'"]')?.checked===true;
    const many=sel=>Array.from(document.querySelectorAll(sel+':checked'));
    const count=yes('all')?1:Number($('[data-nnum=count]')?.value??1);
    if(!Number.isSafeInteger(count)||count<1||count>2147483647)throw Error('请填写正整数数量');
    const chosen=many('[data-native-row]').map(c=>d.rows[Number(c.dataset.nativeRow)]);
    const row=chosen[0],p={count,all:yes('all')};
    let review=toolPages[k][2][cmd]+' · '+activeProfile().label+'\n';
    if(!['auto','soul','refresh','claim','use','both','manual','random','ranked'].includes(cmd)){
      if(!row)throw Error('请先选择操作目标');
      p.id=row.id;p.role=row.role;
      review+=chosen.map(r=>(cmd==='runes'?'灵符 '+(d.rows.indexOf(r)-d.rows.findIndex(x=>x.location==='rune')+1)+' · ':'')+r.name+(r.pos?' · '+r.pos+' 号':'')+(r.role!=null?(r.role?' · 副角色':' · 主角色'):'')).join('、')+'\n';
    }
    if(['bag','union','crystal','feed'].includes(k)&&cmd!=='runes')review+=p.all?'使用全部可用次数\n':'数量 / 次数：'+count+'\n';
    if(k==='brawl'){
      if(row.left!=null&&row.left<count)throw Error('超过剩余限购数量');
      p.cost=row.price*count;
      if(!Number.isSafeInteger(p.cost)||p.cost>d.wallet[row.key])throw Error('可用余额不足');
      review+='购买 '+count+' 件，消耗 '+p.cost+' '+row.currency+'。';
    }
    if(k==='crystal'){
      const b=currentBoat();
      if(!b?.crystals||count>b.crystals)throw Error('水晶不足，请检查数量');
      review+='消耗 '+count+' 枚时光水晶，时光能量 '+b.energy+' → '+(b.energy+count)+'。不兑换副本次数。';
    }
    if(k==='market'){
      if(cmd==='single'){p.price=row.price;review+=row.count+' 件 · 消耗 '+row.price+' 灵魂';}
      else if(cmd==='refresh')review+='使用一次免费刷新，将替换当前商品。';
      else if(cmd==='soul')review+='购买灵魂商品并使用剩余免费刷新，可能耗尽灵魂。';
      else{
        p.bits=[1,2,3].map(i=>yes('bit'+i)?1:0).join('');p.budget=Number($('[data-nnum=budget]').value);
        if(p.bits!=='001'||!Number.isSafeInteger(p.budget)||p.budget<1)throw Error('请设置商店权限 001，并填写点券预算');
        if(cmd==='ticket'){
          p.price=row.price;if(p.budget<row.price)throw Error('预算不足');
          review+=row.count+' 件 · 消耗 '+row.price+' 点券';
        }else{
          p.allow=yes('allow');p.auto=yes('auto');p.goods=many('.ot-goods input').map(c=>c.dataset.ncheck.slice(5));
          if(!p.allow||!p.auto||!p.goods.length)throw Error('请打开两层自动购买开关并勾选商品');
          review+='购买 '+p.goods.join('、')+'，只用免费刷新。';
        }
        review+='\n本次最多支出 '+p.budget+' 点券';
      }
    }
    if(k==='bag'){
      p.source=take('source')||'bag';p.target=take('target');
      if(cmd==='move')review+=$('[data-nsel=source]').selectedOptions[0].text+' → '+$('[data-nsel=target]').selectedOptions[0].text;
      if(cmd==='runes'){p.runes=chosen.map(r=>r.id);review+='共 '+chosen.length+' 件灵符。';}
      if(cmd==='sell'&&row.price!=null)review+='配置售价合计 '+(Number(row.price)*count)+' 点券，以服务器回读为准。';
      if(cmd!=='move')review+='出售不可撤销。';
    }
    if(k==='union'){
      const draft=unionDraft(d,cmd);
      if(draft.error)throw Error(draft.error);
      p.pay=draft.pay;
      if(cmd==='fund'){
        p.donors=draft.donors.map(r=>r.id);review+='允许捐献：'+draft.donors.map(r=>r.name).join('、')+'\n';
      }
      review+=draft.text+'。'+(cmd==='donate'?'捐献不可撤销。':'价格及余额以服务器核对为准。');
    }
    if(cmd==='manual'){
      p.cells=Array.from(document.querySelectorAll('[data-goal]')).filter(c=>c.value).map(c=>{
        const row=d.rows[Number(c.dataset.goal)];
        return {pos:row.pos,wishId:row.id,target:Number(c.value)};
      });
      if(!p.cells.length)throw Error('请选择格子和目标次数');
      review+=p.cells.map(c=>c.pos+' 号目标 '+c.target+' 次').join('、')+'\n';
    }
    if(['manual','ranked','random'].includes(cmd))review+='按目标补许，可能用完可用灵魂。';
    if(cmd==='wish')review+='各档灵魂消耗：'+row.costs.join(' / ');
    if(cmd==='item')review+='消耗妖元。';
    if(cmd==='both'||cmd==='spirit')review+='消耗灵魂，按当前额度停止。';
    return await window.lyAsk(review+'\n确认提交？')?p:null;
  }
  async function nativeStart(cmd,resume=null,direct=null){
    if(native.pending||native.view?.busy||!canEdit())return;
    const page=resume?.page||currentTool(),scope=scopeId(runtime.boot),last=validTool(page);
    let params;
    try{if(cmd!=='read'&&!(params=direct??await toolParams(page,cmd)))return;}catch(e){showToast(e.message);return;}
    if(scope!==scopeId(runtime.boot)||native.pending||native.view?.busy||!canEdit())return;
    if(page==='boss')params={stage:Number($('[data-boss-stage]')?.value||0)};
    native.pending=true;native.pendingPage=page;native.pendingCmd=cmd;native.pick=-1;renderApp();
    const cmdTag=resume?'':cmd;
    try{
      const body={page,scope,cmd,params,id:last?.id,confirm:cmd!=='read'};
      if(page==='crystal'&&cmd==='use')body.boat=currentBoat()?.snapshot;
      let v={...(resume||await apiJson('/api/original',{method:'POST',body})),cmd:cmdTag};
      native.view=v;
      renderApp();
      while(v.busy){
        await new Promise(resolve=>setTimeout(resolve,650));
        v={...(await apiJson('/api/original',{method:'POST',body:{page,scope,cmd:'poll',id:v.id}})),cmd:cmdTag};
        if(native.view?.message!==v.message&&currentTool()===page){native.view=v;renderApp();}
        native.view=v;
      }
      showToast(v.message);
      if(scopeId(runtime.boot)===scope&&!dirty()&&!desk.busy){
        if(page==='crystal'&&v.ready&&gameSub.tools==='boat'&&state.route==='tools'){
          await syncDaily('/api/queries','POST',{id:'time_energy_exchange',scope});
        }else await syncDaily();
      }
    }catch(e){
      native.view={page,scope,message:shortError(e),cmd:cmdTag};showToast(shortError(e));
    }finally{native.pending=false;native.pendingPage='';native.pendingCmd='read';renderApp();}
  }
  async function nativeClick(target){
    const b=target.closest('[data-native-quick],[data-native-mode],[data-native-do],[data-native-stop]');
    if(!b)return false;
    if(b.hasAttribute('data-native-stop')){
      const v=native.view;
      if(v?.busy&&await window.lyAsk('停止后已提交的操作不会撤销。确定停止？'))
        apiJson('/api/original',{method:'POST',body:{cmd:'stop',page:v.page,scope:v.scope,id:v.id}}).catch(e=>showToast(shortError(e)));
    }else if(b.hasAttribute('data-native-quick')){
      native.quick=native.quick===currentTool()?'':currentTool();renderApp();
    }else if(b.dataset.nativeMode){
      native.cmd=b.dataset.nativeMode;native.pick=-1;renderApp();
    }else if(b.hasAttribute('data-station-pos'))slotAction(b);
    else void nativeStart(b.dataset.nativeDo);
    return true;
  }

  function childPage(){
    const links=pageChildren(state.route);
    const k=gameSub[state.route],original=links.find(([key])=>key===k)||links[0];
    if(k==='fashion'||k==='collect')return native.quick===k?toolBody(k):original[2]();
    if(Object.hasOwn(toolPages,k)){
      if(native.quick!==k)return toolBody(k);
      return '<div class="ot-back">'+btn('data-native-quick','返回'+toolPages[k][0]+'操作','arrowRight','outline sm')+'</div>'+original[2]();
    }
    return original[2]();
  }
  function gameReport(id){
    if(!hasTool(id))return softEmpty('book','查询不可用',workIssue()||'请检查游戏与配置。');
    return renderInspect(id);
  }
  const panelView={area:1,boss:'世界',pick:''};
  function panelQuery(key){
    const q=scopedQuery(key);
    return key==='cup_status'&&q?.area!==panelView.area?null:q;
  }
  function renderGamePanel(key){
    const cup=key==='cup_status',boss=key==='boss_status';
    const b=runtime.boot,q=panelQuery(key),done=q?.status==='done';
    const lock=!canEdit()||!b?.engine?.ready;
    if(boss)panelView.boss=state.route==='leagueBoss'?'联盟':'世界';
    const title=boss?panelView.boss+'BOSS':cup?'擂台竞猜':'通天河';
    const hint=boss?'读取角色战力及本地首领资料；不会进入挑战房间。':
      cup?'先选择赛区，再读取本轮阵容与记录。只有当前可选场次才能确认一次竞猜。':
      '读取存档后可选择报名、免费刷新、发船、双账号护航或领奖。';
    const regions=[...Array.from({length:16},(_,i)=>[i+1,'分擂台 · '+(i+1)+' 区']),[0,'总擂台']];
    const area=cup?`<select class="lx-select" style="height:30px" aria-label="擂台分区" data-cup-area ${disabled(queryBusy()||desk.busy)}>${options(regions,panelView.area)}</select>`:'';
    const ownRun=q?.status==='running';
    const button=ownRun?'':btn(`data-panel-read="${key}"`,queryBusy()?'读取中…':done?'重新读取':cup?'读取名单':'读取状态','refresh','primary sm',lock||!hasTool(key)||queryBusy());
    const head=cup?`<header class="ref-card-head rt-bar"><span class="ref-card-icon">${icon('coins',16)}</span><h1>${title}</h1></header>`:
      `<header class="ref-card-head rt-bar"><span class="ref-card-icon">${icon("moon",16)}</span><h1>${title}</h1>${area}${button}</header>`;
    const cupControls=cup?`<div class="pvp-cup-controls"><strong>查询赛区</strong>${area}${button}</div>`:'';
    const bar=queryBar(key,{title,area:cup?panelView.area:undefined,idle:cup?'读取当前分区的公开阵容与本轮记录。':hint,done:cup?'已读取当前存档的擂台公开阵容与本轮记录。':''});
    let content='';
    if(!done){
      content=q?reportRows(q):(key==='river_status'||cup)?'':pgBrief(key);
      if(cup)content+=`<div class="pvp-cup-note"><strong>竞猜须知</strong>${esc(workIssue()||(!hasTool(key)?'请重启工作台加载查询功能':'读取只查看阵容及竞猜记录；同账号每轮仅一次竞猜机会，切区后需重新读取。'))}${fallbackButtons()}</div>`;
      else if(key!=='river_status'||workIssue()||!hasTool(key)||fallbackButtons())content+=`<div class="rt-sub">${esc(workIssue()||(!hasTool(key)?'请重启工作台加载查询功能':hint))}${fallbackButtons()}</div>`;
    }else{
      const choice=q.choices||[];
      if(boss){
        content=`<div class="rt-tabs">${['世界','联盟'].map(label=>`<button class="lx-filter-chip ${panelView.boss===label?'is-active':''}" data-boss-type="${label}">${label} BOSS</button>`).join('')}<small>仅查档位，不提交战斗</small></div>`;
      }
      if(key==='river_status'&&!choice.length)content+='<div class="rt-sub">暂无可提交操作。请核对开放时间、等级、护送状态和可用次数。</div>';
      if(q.choice_result)content+=`<p class="game-receipt" role="status">${esc(q.choice_result)} 以下为操作前记录。</p>`;
      if(choice.length){
        const picked=panelView.pick!==''&&choice[Number(panelView.pick)];
        content+=`<div class="rt-bar${cup?' pvp-cup-choice':''}">${`<select class="lx-select" data-game-pick aria-label="${cup?'竞猜对象':'护送操作'}" ${disabled(lock)}>${options([['',cup?'请选择场次和主客场':'请选择护送操作'],...choice.map((label,i)=>[i,label])],panelView.pick)}</select>`}
          ${btn(`data-choice-open="${key}"`,cup?'确认竞猜…':'确认操作…','check','outline sm',lock||!picked)}</div>`;
      }
      content+=reportRows(boss?{...q,
        summary:panelView.boss==='联盟'?'联盟首领 · 本地档位资料':q.summary,
        facts:(q.facts||[]).filter(f=>f.label==='角色战力'||panelView.boss==='世界'&&['剩余挑战','世界 BOSS 计数'].includes(f.label)),
        rows:q.rows.filter(r=>r.title.startsWith(panelView.boss+' ·')),
        note:panelView.boss==='联盟'?'联盟数据来自本地档位表，不表示已开启挑战或当前血量。实际进房后才显示实时战况。':'档位推荐仅供参考。查询不会进入挑战房间；实际进房后才显示实时战况。'}:q);
    }
    if(key==='river_status'){
      const rob=findTask('RUN_RIVER_ROB');
      content=`<div class="river-intro"><b>周末 12:00–15:00 · 40 级起</b><span>发船 3 次　免费刷新 5 次　抢船 4 次</span></div>
        <section class="river-zone"><h3>发船与护航</h3><p>策略发船仅用免费刷新，每次发一船。双账号护航由战力较高的一方发船。</p>${content}</section>
        ${rob?`<section class="river-zone"><h3>抢船</h3><p>与一键日常共用设置。可选船档、货物、奖励范围和搜索时间。勾选左侧加入日常方案。</p><div class="v-list">${dailyRow(rob)}</div>${joinDaily(rob)}</section>`:''}`;
    }
    return `<section class="lx-board rt game-panel${cup?' pvp-cup-panel':''}">${head}${cupControls}${bar}${content}</section>`;
  }
  function choiceDialog(m){
    const host=$('#lxOverlay');
    const cup=m.key==='cup_status';
    const risk=cup?'消耗本账号本阶段本轮唯一一次竞猜机会，换存档不能重选。不会提交战斗，奖励以游戏实际结算为准。':
      m.label.includes('双账号')?'使用当前存档和所选账号保存的存档。低战力方可能先报名，高战力方发船；如需贡献则停止，报名不会撤销。':
      m.label.includes('报名')?'占用本日报名机会，不发船。':m.label.includes('领取')?'领取到达奖励至当前存档。':
      m.label.includes('直接')?'使用当前船档，消耗一次发船机会。':'按所选操作使用免费刷新次数，策略发船将消耗一次发船机会。不购买次数。';
    host.innerHTML=`<dialog class="lx-modal dy-dialog" aria-label="确认单次操作"><div class="lx-modal-head"><h2>${cup?'确认竞猜':'确认通天河操作'}</h2><button data-modal-close class="lx-icon-btn">×</button></div>
      <div class="lx-modal-body"><p>${esc(activeProfile()?.label)}</p><div class="dy-confirm"><strong>${esc(m.label)}</strong><p>${esc(risk)}</p></div>
      ${m.unknown?'<p class="dy-error">上次结果未知，必须先在游戏内核对。未核对请取消。</p>':''}
      <label class="v-check"><input type="checkbox" data-game-ack>${m.unknown?'已在游戏内核对上次未成功，并确认本次操作':'已核对存档和选择，确认提交一次'}</label></div>
      <div class="lx-modal-foot">${btn('data-modal-close','取消')}${btn('data-game-submit','提交一次','check','primary',true)}</div></dialog>`;
    const dlg=host.querySelector('dialog');
    dlg.addEventListener('cancel',()=>{state.modal=null;});dlg.showModal();
  }
  function gamePanelClick(el){
    const hit=el.closest('[data-panel-read],[data-boss-type],[data-choice-open],[data-game-submit]');
    if(!hit)return false;
    const d=hit.dataset;
    if(d.bossType){$('.lx-nav [data-section='+(d.bossType==='联盟'?'leagueBoss':'boss')+']')?.click();return true;}
    if(!canEdit()||dirty())return true;
    if(d.panelRead){
      panelView.pick='';extra.filter='';
      void syncDaily('/api/queries','POST',{id:d.panelRead,scope:scopeId(runtime.boot),...(d.panelRead==='cup_status'?{area:panelView.area}:{})});
    }else if(d.choiceOpen){
      const key=d.choiceOpen,q=panelQuery(key);
      if(panelView.pick==='')return true;
      const index=Number(panelView.pick);
      if(!q?.choices?.[index]||q.choice_used)return true;
      state.modal={kind:'game-choice',key,index,label:q.choices[index],request_id:q.request_id,scope:q.scope,unknown:q.previous_unknown};
      renderModal();
    }else{
      const m=state.modal;
      if(m?.kind!=='game-choice'||!$('[data-game-ack]')?.checked)return true;
      const q=panelQuery(m.key);
      state.modal=null;panelView.pick='';
      if(!q||q.request_id!==m.request_id||q.scope!==m.scope||q.choices?.[m.index]!==m.label){renderApp();return true;}
      q.choices=[];q.choice_used=true;q.choice_result='正在核对，请勿重复操作。';
      void syncDaily('/api/game-choice','POST',{scope:m.scope,request_id:m.request_id,index:m.index,confirmed:true,ack:!!m.unknown});
    }
    return true;
  }


  function worldRooms(){
    if(native.quick==='boss')return '<div class="ot-back">'+btn('data-native-quick','返回房间列表','arrowRight','outline sm')+'</div>'+renderGamePanel('boss_status');
    const v=validTool('boss'),busy=native.pending||v?.busy,d=v?.data;
    const lock=busy||!canEdit();
    const head=btn('data-native-quick','档位资料','book','outline sm',busy)+btn('data-native-do="read"',d?'刷新房间':'查询房间','refresh','primary sm',lock);
    const intro='可自动推荐或手动选择 BOSS 档位。查询只读取房间列表，不进房、不扣挑战次数。';
    const bar=nativeBar('boss',{title:'世界BOSS',idle:'读取当前存档后可查看角色战力、剩余挑战和存活房间。'});
    if(!d)return card('zap','世界BOSS',`<div class="boat-intro"><strong>${esc(v?.message||'查询当前可用房间')}</strong><p>${intro}</p></div><div class="pg-detail">${pgCards([['选择档位','自动推荐或手动选择档位。'],['房间状态','查看首领剩余生命和当前人数。'],['可用位置','每间 10 人，满员时请换房或刷新。']])}</div>`,head,msg(workIssue()||'只读取当前存档'),bar);
    const fmt=n=>n==null?'—':Number(n).toLocaleString('zh-CN');
    const find=id=>d.choices.find(r=>r.id===id)?.name;
    const opts=[[0,'自动选档'],...d.choices.map(r=>[r.id,r.name+' · '+fmt(r.power)])];
    const stats=[['角色战力',d.stats.power],['剩余挑战',d.stats.count]];
    const rooms=d.rows.map(r=>`<tr><th>${esc(r.name)}</th><td>${fmt(r.hp)}${r.hp_max!=null?' / '+fmt(r.hp_max):''}</td><td>${r.size} / 10</td><td class="${r.size<10?'ok':''}">${r.size<10?'空余 '+(10-r.size)+' 位':'已满'}</td></tr>`).join('');
    const note=d.failed?'未取得房间列表，请核对开放时间。':d.stage?'当前没有存活的房间。':'未取得推荐档位，请手动选择。';
    const body=`<div class="boat-head pvp-boss-stats" data-boss-remaining="${Number.isInteger(d.stats.count)&&d.stats.count>=0?d.stats.count:''}">${stats.map(([label,n])=>`<span>${label} <b>${fmt(n)}</b></span>`).join('')}</div>
      <div class="boat-picks"><select class="lx-select" data-boss-stage aria-label="世界BOSS档位" ${disabled(lock)}>${options(opts,d.requested)}</select>
      <span>${esc(find(d.stage)||'未选档')} · ${d.rows.length} 个存活房间${d.snapshot_at?' · 查询于 '+esc(stamp(d.snapshot_at)):''}</span></div>
      <table class="boat-table"><thead><tr><th>房间</th><th>剩余生命</th><th>人数</th><th>位置</th></tr></thead><tbody>${rooms}</tbody></table>
      ${rooms?'':`<div class="ot-empty">${note}</div>`}`;
    return card('zap','世界BOSS',body,head,msg(busy?v.message:intro),bar);
  }
  function brawlPage(){
    if(native.quick==='brawl')return '<div class="ot-back">'+btn('data-native-quick','返回灵宠乱斗','arrowRight','outline sm')+'</div>'+gameReport('pvp_status');
    return toolBody('brawl');
  }
  const growthSlot=()=>'<div id="growthSlot" class="dgr-slot dgr-board"></div>';
  const gameViews={
    boss:worldRooms,leagueBoss:()=>renderGamePanel('boss_status'),river:()=>renderGamePanel('river_status'),cup:()=>renderGamePanel('cup_status'),
    first:()=>gameList('first'),
    second:()=>gameList('second',['liveness_status','fairy_dispatch']),
    dungeons:()=>gameList('dungeons',['pet_roster_status'],btn('data-section="stages"','关卡设置','sliders','outline sm')+btn('data-game-brush="elite"','一键精英','map','outline sm')),
    tools:childPage,
    limited:renderLimited,
    weekly:()=>gameList('weekly',['main_stage_status']),
    battle:()=>gameReport('pvp_status'),brawl:brawlPage,fun:childPage,backup:childPage,newbie:childPage,
    wash:()=>gameReport('wash_free'),mail:()=>gameReport('mail_list')
  };

  const RENDERERS = {...gameViews,rebirthTrial:renderRebirthTrial,petOverview:growthSlot,gearAdvance:growthSlot,heartOverview:growthSlot,magicWeapon:growthSlot,stove:growthSlot,monthlyCard:growthSlot,featherBag:growthSlot,runeBag:growthSlot,stages:renderStages,wish:renderGuide,fairy:renderGuide,inspect:renderInspect,release:renderRelease,account:renderAccount,today:renderToday,daily:renderToday,logs:renderLogs,legacy:renderToday,brush:renderBrush,paw:renderPetCapture,tasks:renderTaskCenter,craft:renderCraft,bag:renderBag,settings:renderSettings,schedule:renderLogs};


  const featureMarks={rebirthTrial:'shield',petOverview:'paw',gearAdvance:'shield',heartOverview:'sparkles',magicWeapon:'zap',stove:'box',monthlyCard:'calendar',featherBag:'feather',runeBag:'note'};
  window.lanyueMark=id=>icon(featureMarks[id]||'layers',19);

  function overviewPage(group){
    const section=n=>{
      if(n.children)return `<h3 class="home-sub">${esc(n.label)}</h3>${n.children.map(section).join('')}`;
      const tasks=n.id==='limited'?desk.tasks.filter(liveEvent):(n.id==='growth'?gameKeys.newbie.filter(k=>k.startsWith('RUN_GROWTH_')&&k!=='RUN_GROWTH_BUFF'):gameKeys[n.id]||[]).map(findTask).filter(Boolean);
      const caption=tasks.length?'已选 '+tasks.filter(t=>desk.plan.has(t.key)).length+' / '+tasks.length:n.id==='limited'?'暂无开放活动':'';
      const mark=featureMarks[n.id]||toolPages[n.id]?.[1]||REFERENCE_NAV.find(x=>x.id===n.route)?.icon||group.icon||'layers';
      return `<section class="home-feature"><button class="home-link" data-overview="${n.id}">
        <span class="ref-card-icon">${icon(mark,18)}</span><strong>${esc(n.label)}</strong><small>${caption}</small>${icon('chevronRight',16)}</button>
        </section>`;
    };
    return `<section class="lx-board home-group"><header class="ref-card-head"><span class="ref-card-icon">${icon(group.icon||'layers',19)}</span><h1>${esc(group.label)}</h1></header>${group.children.map((n,i)=>((i&&group.children[i-1].children&&!n.children)?'<h3 class="home-sub">角色与装备</h3>':'')+section(n)).join('')}</section>`;
  }
  for(const [id,n] of branches)RENDERERS[id]=()=>overviewPage(n);

  // 日常页独立浮窗。窗口偏好独立于账号和启动端口。
  const dailyView=()=>state.route==='daily'||state.route==='today';
  const logFloat={open:false,box:null,drag:null,...JSON.parse(document.documentElement.dataset.logLayout||'{}')};
  let pendingLayout=null,writingLayout=false;
  async function rememberLog(){
    const box=logFloat.box;
    pendingLayout={open:logFloat.open,orb:orbPoint,box:box&&Object.fromEntries(Object.entries(box).map(([k,v])=>[k,Math.round(v)]))};
    if(writingLayout)return;
    writingLayout=true;
    try{
      while(pendingLayout){
        const body=pendingLayout;
        pendingLayout=null;
        try{
          const r=await apiJson('/api/local/log-window',{method:'PUT',body,keepalive:true});
          if(!r.saved)throw Error();
        }catch{showToast('日志窗口位置未保存，请检查本机服务');}
      }
    }finally{writingLayout=false;}
  }
  function logTrigger(){
    return `<button type="button" class="lx-top-tool ly-log-trigger" data-float-toggle aria-controls="dailyLog" aria-expanded="${logFloat.open}" title="打开或收起运行日志">${icon('terminal',16)}日志${logBusy()?'<i></i>':''}</button>`;
  }
  const logKinds=[['all','全部'],['failed','失败'],['skipped','跳过'],['pending','未执行']];
  // Match task-result records, not ordinary worker text mentioning a failed attempt,
  // a skipped sub-step, or a batch summary. Historical runner summary lines are retained.
  function logTaskKind(l){
    if(l.task_kind&&['other','failed','skipped','pending'].includes(l.task_kind))return l.task_kind;
    const msg=String(l.text||'');
    if(/^\[真实\]\s*-\s+.*[（(]未执行[）)]\s*[：:]/.test(msg)||/^\[真实\]\s*未执行[：:]/.test(msg))return 'pending';
    if(/^\[真实\]\s*(?:失败|已中止)[：:]/.test(msg)||/^\[真实\]\s*-\s+.*[（(](?:失败|中止)[）)]\s*[：:]/.test(msg))return 'failed';
    if(/^\[真实\]\s*已跳过[：:]/.test(msg)||/^\[真实\]\s*-\s+.*[（(]跳过[）)]\s*[：:]/.test(msg))return 'skipped';
    // Existing controlled-operation records predate explicit outcome tags.
    if(/^\[(?:受控|时光之舟|逐项兑换|库存材料|蛮荒组队|受控黑市)\]\s*(?:结果未知|结果未确认|结果未完全确认|操作被拒绝|未提交)[：:]/.test(msg))return 'failed';
    if(/^\[受控\]\s*本次无需领取[：:]/.test(msg))return 'skipped';
    if(/^\[(?:受控|时光之舟|逐项兑换|库存材料|蛮荒组队|受控黑市)\]\s*已取消[，,].*未(?:提交|到提交边界)/.test(msg))return 'pending';
    return 'other';
  }
  function logBusy(){
    if(runtime.logStatus?.scope===scopeId(runtime.boot))return !!(runtime.logStatus.busy||native.pending||boatExecUi.busy);
    return !!(runtime.boot?.active_run||farmRunning()||queryBusy()||stationBusy()||boatExecRunning()||activeQuote()||native.pending||native.view?.busy||rebirthVoteRunning()||boatExecUi.busy);
  }
  function logClearLocked(){
    return !scopeId(runtime.boot)||!!(desk.busy||auth.busy||auth.pending||logBusy());
  }
  async function clearCurrentLog(){
    const scope=scopeId(runtime.boot);
    if(logClearLocked())return;
    if(!await window.lyAsk('清空当前存档的全部运行日志？其他存档、执行记录和日常方案将保留。','清空运行日志','清空日志'))return;
    if(scope!==scopeId(runtime.boot)||logClearLocked())return showToast('当前状态已变化，请稍后再清空日志。');
    desk.busy=true;renderApp();
    try{
      const b=await apiJson('/api/logs/clear',{method:'POST',body:{scope}});
      if(scopeId(b)!==scope)throw Error('当前存档已变化，请刷新核对。');
      adoptBootstrap(b);
      desk.logQuery='';desk.logKind='all';logFloat.search=false;
      showToast('当前存档运行日志已清空');
    }catch(e){showToast(shortError(e));}
    finally{desk.busy=false;renderApp();}
  }
  function logRowsHTML(logs){
    return logs.map(l=>`<div data-log-kind="${logTaskKind(l)}"><time>${esc(l.time)}</time><span class="${l.level==='error'?'dy-error':''}">${esc(l.text)}</span></div>`).join('');
  }
  function floatingLog(logs,alerts){
    const body=logRowsHTML(logs);
    return `${alerts?`<div class="ly-run-alerts">${alerts}</div>`:''}
      <button type="button" data-log-orb aria-label="展开运行日志" title="运行日志 · 拖动可移动" aria-controls="dailyLog" ${logFloat.open?'hidden':''}>${icon('terminal',20)}</button>
      <aside id="dailyLog" aria-label="运行日志" ${logFloat.open?'':'hidden'}>
        <header data-log-grip title="拖动标题栏移动，双击恢复默认位置">
          <i class="log-dot ${logBusy()?'live':''}"></i><strong>运行日志</strong><small>${stoppingDaily()||stoppingFarm()?'正在停止':logBusy()?'执行中':'等待执行'}</small>
          <button type="button" data-search-log aria-label="搜索日志" title="搜索日志">${icon('search',15)}</button>
          <button type="button" data-log-clear aria-label="清空当前存档日志" title="清空当前存档日志" ${disabled(logClearLocked()||!logs.length)}>${icon('trash',15)}</button>
          <button type="button" data-log-home title="恢复默认位置" aria-label="恢复默认位置"><svg width="16" height="16" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6"><rect x="2" y="3" width="16" height="14" rx="2"/><path d="M8 3v14"/></svg></button>
          <button type="button" data-float-toggle aria-label="收起运行日志" title="收起 (Esc)"><svg width="16" height="16" viewBox="0 0 20 20" stroke="currentColor" stroke-width="1.8"><path d="M3 10h14"/></svg></button>
        </header>
        <div class="ly-log-filters" role="group" aria-label="任务日志筛选">${logKinds.map(([key,label])=>`<button type="button" data-log-kind-filter="${key}" aria-pressed="${desk.logKind===key}">${label}</button>`).join('')}</div>
        <div class="lx-search-wrap" ${logFloat.search||desk.logQuery?"":"hidden"}>${icon('search',15)}<input data-log-find class="lx-input" type="search" aria-label="搜索本存档日志" placeholder="搜索本存档日志" value="${esc(desk.logQuery)}"></div>
        <div class="lx-log-lines">${body}<p hidden>没有匹配的日志</p></div>
        <span data-log-size title="拖动调整大小"></span>
      </aside>`;
  }
  function filterLog(){
    const lines=$('#dailyLog .lx-log-lines');
    if(!lines)return;
    let any=false;
    for(const line of $$('div',lines)){
      line.hidden=!(desk.logKind==='all'||line.dataset.logKind===desk.logKind)||!line.textContent.includes(desk.logQuery);
      if(!line.hidden)any=true;
    }
    $('p',lines).hidden=any;$('p',lines).textContent=desk.logQuery?'没有匹配的日志':desk.logKind==='all'?'暂无日志':`暂无${logKinds.find(([key])=>key===desk.logKind)?.[1]||''}任务日志`;
    for(const button of $$('[data-log-kind-filter]'))button.setAttribute('aria-pressed',String(button.dataset.logKindFilter===desk.logKind));
  }
  let orbPoint=logFloat.orb||null,orbDrag=null;
  function placeOrb(){
    const orb=$('[data-log-orb]');
    if(!orb)return;
    const x=Number.isFinite(orbPoint?.x)?orbPoint.x:innerWidth-54;
    const y=Number.isFinite(orbPoint?.y)?orbPoint.y:innerHeight-146;
    orb.style.left=Math.max(8,Math.min(innerWidth-54,x))+'px';
    orb.style.top=Math.max(8,Math.min(innerHeight-54,y))+'px';
  }
  document.addEventListener('pointerdown',e=>{
    const orb=e.target.closest('[data-log-orb]');
    if(!orb||e.button!==0||!e.isPrimary)return;
    const r=orb.getBoundingClientRect();
    orbDrag={id:e.pointerId,x:e.clientX,y:e.clientY,left:r.left,top:r.top,moved:false};
    document.documentElement.setPointerCapture(e.pointerId);
  });
  document.addEventListener('pointermove',e=>{
    const d=orbDrag;
    if(!d||e.pointerId!==d.id)return;
    const dx=e.clientX-d.x,dy=e.clientY-d.y;
    if(!d.moved&&Math.hypot(dx,dy)<5)return;
    d.moved=true;
    orbPoint={x:d.left+dx,y:d.top+dy};placeOrb();
  });
  for(const ev of ['pointerup','pointercancel','lostpointercapture'])document.addEventListener(ev,e=>{
    if(!orbDrag||orbDrag.id!==e.pointerId)return;
    const d=orbDrag;orbDrag=null;
    if(d.moved){const orb=$('[data-log-orb]');if(!orb)return;orbPoint={x:Math.round(parseFloat(orb.style.left)),y:Math.round(parseFloat(orb.style.top))};void rememberLog();}
    else if(ev==='pointerup')toggleFloatingLog();
  });
  function placeLog(){
    placeOrb();
    const panel=$('#dailyLog:not([hidden])');
    if(!panel)return;
    const home={x:innerWidth-436,y:innerHeight-358,w:408,h:266};
    const b=logFloat.box||home;
    const w=Math.min(innerWidth-16,Math.max(200,b.w)),h=Math.min(innerHeight-16,Math.max(168,b.h));
    const x=Math.max(8,Math.min(innerWidth-w-8,b.x)),y=Math.max(8,Math.min(innerHeight-h-8,b.y));
    Object.assign(panel.style,{left:x+'px',top:y+'px',width:w+'px',height:h+'px'});
    panel.classList.toggle('is-home',!logFloat.box);
  }
  function toggleFloatingLog(){
    const panel=$('#dailyLog'),btn=$('.ly-log-trigger');
    if(!panel||!btn)return;
    logFloat.open=!logFloat.open;void rememberLog();
    panel.hidden=!logFloat.open;
    if($('[data-log-orb]'))$('[data-log-orb]').hidden=logFloat.open;
    btn.setAttribute('aria-expanded',String(logFloat.open));
    if(logFloat.open){
      placeLog();filterLog();
      const lines=$('#dailyLog .lx-log-lines');
      lines.scrollTop=lines.scrollHeight;
      void pullCurrentLogs();
    }
    else {placeOrb();$('[data-log-orb]')?.focus({preventScroll:true});}
  }
  function homeLog(){logFloat.box=null;placeLog();void rememberLog();}
  window.addEventListener('resize',placeLog);
  document.addEventListener('dblclick',e=>{
    if(e.target.closest('[data-log-grip]')&&!e.target.closest('button'))homeLog();
  });
  document.addEventListener('pointerdown',e=>{
    const handle=e.target.closest('[data-log-grip],[data-log-size]');
    if(!handle||e.target.closest('button')||e.button!==0||!e.isPrimary)return;
    const panel=$('#dailyLog');
    e.preventDefault();
    document.documentElement.setPointerCapture(e.pointerId);
    logFloat.drag={id:e.pointerId,x:e.clientX,y:e.clientY,rect:panel.getBoundingClientRect(),size:handle.hasAttribute('data-log-size')};
  });
  document.addEventListener('pointermove',e=>{
    const d=logFloat.drag;
    if(!d||d.id!==e.pointerId||!$('#dailyLog:not([hidden])'))return;
    const dx=e.clientX-d.x,dy=e.clientY-d.y,{left:x,top:y,width:w,height:h}=d.rect;
    logFloat.box=d.size?{x,y,w:Math.min(w+dx,innerWidth-x-8),h:Math.min(h+dy,innerHeight-y-8)}
      :{x:Math.max(8,Math.min(x+dx,innerWidth-w-8)),y:Math.max(8,Math.min(y+dy,innerHeight-h-8)),w,h};
    placeLog();
  });
  for(const ev of ['pointerup','pointercancel','lostpointercapture'])document.addEventListener(ev,e=>{
    if(logFloat.drag?.id===e.pointerId){logFloat.drag=null;void rememberLog();}
  });




  function currentLogRows() {
    const b=runtime.boot,scope=scopeId(b);
    const owners=new Set([b?.active_run,...(b?.runs||[]),...(b?.actions||[]),
      ...(b?.boat_execution?.history||[]),...(b?.inventory_execution?.history||[]),
      ...(b?.market_execution?.history||[]),...(b?.manhuang_team?.history||[])]
      .filter(r=>scope&&(r?.routine_scope||r?.scope)===scope).map(r=>r.id));
    // Explicit save ownership survives history eviction. Unbound old rows are
    // displayed only if their receipt identifies this precise save.
    const source=runtime.logStatus?.scope===scope?runtime.logStatus.logs:b?.logs||[];
    const logs=source.filter(l=>scope&&(l.scope===scope||(!l.scope&&owners.has(l.run_id))))
      .map(l=>({text:l.message,time:new Date(l.ts).toLocaleTimeString(),level:l.level,task_kind:l.task_kind}));
    const f=runtime.logStatus?.scope===scope?runtime.logStatus.farm:b?.farm;
    if(f?.id&&f.scope===scope&&!f.logs_cleared&&!f.logs_persisted){
      const rows=[...(f.lines||[]),f.summary];
      if(f.error)rows.push(f.error);
      const last=Date.parse(b.runs?.[0]?.ended_at||b.active_run?.started_at||'');
      const recent=f.status==='running'||(!b.active_run&&(!Number.isFinite(last)||Date.parse(f.ended_at)>=last));
      const chunk=rows.filter(Boolean).map(text=>({text,level:f.status==='failed'?'error':'info',time:'主线',
        task_kind:text===f.summary&&f.status==='failed'?'failed':null}));
      if(recent)logs.push(...chunk);else logs.unshift(...chunk);
    }
    if(!logs.length&&!scope) logs.push(...state.logs);
    return logs;
  }
  // Standalone growth/arena/pet pages poll their own endpoint, so bootstrap
  // can be stale indefinitely. Poll the local log service independently,
  // without rendering the page, touching drafts or issuing a game request.
  let logPolling=false;
  async function pullCurrentLogs(){
    const scope=scopeId(runtime.boot),epoch=runtime.logEpoch;
    if(!logFloat.open||document.hidden||!scope||logPolling)return;
    logPolling=true;
    try{
      const reply=await apiJson('/api/logs/current');
      if(!logFloat.open||scope!==scopeId(runtime.boot)||epoch!==runtime.logEpoch||reply.scope!==scope||!Array.isArray(reply.logs))return;
      const old=runtime.logStatus;
      runtime.logStatus=reply;
      if(old&&JSON.stringify(old)===JSON.stringify(reply))return;
      const panel=$('#dailyLog:not([hidden])'),lines=panel?.querySelector('.lx-log-lines');
      if(!lines)return;
      const atBottom=lines.scrollHeight-lines.scrollTop-lines.clientHeight<12,top=lines.scrollTop;
      const logs=currentLogRows();
      lines.innerHTML=logRowsHTML(logs)+'<p hidden>没有匹配的日志</p>';
      filterLog();lines.scrollTop=atBottom?lines.scrollHeight:top;
      const header=panel.querySelector('header');
      if(header){
        header.querySelector('.log-dot')?.classList.toggle('live',logBusy());
        const label=header.querySelector('small');if(label)label.textContent=stoppingDaily()||stoppingFarm()?'正在停止':logBusy()?'执行中':'等待执行';
        const clear=header.querySelector('[data-log-clear]');if(clear)clear.disabled=logClearLocked()||!logs.length;
      }
      const trigger=$('.ly-log-trigger');
      if(trigger){let dot=trigger.querySelector('i');if(logBusy()&&!dot)trigger.append(document.createElement('i'));else if(!logBusy()&&dot)dot.remove();}
    }catch(_){/* Read-only display refresh; existing log rows remain usable. */}
    finally{logPolling=false;}
  }
  function renderLogDock() {
    const b=runtime.boot;
    const logs=currentLogRows();
    const alerts=quoteDock()+stationDock()+
      (farmRunning()&&!(state.route==='brush'&&(refView.brushTab==='main'||refView.brushTab==='dungeon'))?`<div class="v-running">${esc(b.farm.stage.name)} · ${b.farm.dungeon?`已确认 ${b.farm.completed} / ${b.farm.total} 次重复${b.farm.first_clear?.enabled?'（首通另行核对）':''}`:b.farm.completed+' / '+b.farm.total} ${stopFarm()}</div>`:'');
    return floatingLog(logs,alerts);
  }
  function renderModal() {
    const m=state.modal, host=$('#lxOverlay');
    host.replaceChildren();
    if(!m) return;
    if(m.kind==="scheme")return schemeDialog(m,host);
    if(m.kind==="rebirthVote")return rebirthVoteDialog(m,host);
    if(m.kind==='station'||m.kind==='quote')return stationDialog(m);
    if(m.kind==='game-choice')return choiceDialog(m);
    if(m.kind==='sweep')return sweepDialog(m);
    if(m.kind==='boatConfirm')return boatConfirmDialog(m);
    if(m.kind)return brushDialog(m);
    const t=m.task;
    let title,body,ok,canApply=false;
    if(t){
      const settings=canEdit()?fields(t,m.v).filter(o=>!fixed(t,o) && (t.key!=='RUN_ACCEPT_DAILY_TASKS'||o.key==='tasks')):[];
      if(t.key==='RUN_ELITE_FREE'){
        const i=settings.findIndex(o=>o.key==='end');
        if(i>=0)settings[i]={...settings[i],choices:eliteChoicesForField(settings[i],m.v)};
      }
      const note=t.key==='RUN_STAR_MAZE' && m.v.mode==='explore'?'仅领免费灵玉宝箱。换层按游戏计时，超过等待上限时保留进度并停止。':taskBrief[t.key]||t.note||t.short_summary||'';
      title=shortTaskName(t);
      body=(note?`<p class="dy-task-note">${esc(note)}</p>`:'')+settings.map(o=>`<div class="dy-field">${o.type==='multi'?'':`<strong>${esc(o.label)}</strong>`}${picker(t,o,m.v[o.key])}</div>`).join('');
      ok='应用';canApply=settings.length>0;
    }else{
      title=(m.mine?'仅执行本页收藏 ':'确认执行 ')+m.keys.length+' 项';
      const book=runtime.boot.plan_tabs;
      const name=book?.items.find(x=>x.id===book.active)?.name||'默认方案';
      body=`<p>${esc(activeProfile().label)} · ${esc(name)}${m.single&&!desk.plan.has(m.single)?' · 仅执行本次，不加入方案':''}</p>`+m.keys.map(key=>{
        const item=findTask(key),v=m.options?.[key]||values(item);
        const opts=fields(item,v).map(o=>o.label+'：'+describe(o,v[o.key])).join('；');
        return `<div class="dy-confirm"><strong>${esc(shortTaskName(item))} ${item.paid?' · 涉及点券':''}</strong><div>${esc(opts)}</div>${esc(bossNote(item,v)||taskBrief[item.key]||item.note)}</div>`;
      }).join('')+'<p class="dy-error">将操作真实存档，可能消耗次数、能量或材料。停止不会撤销已执行的操作。</p>';
      ok='确认执行';
    }
    host.innerHTML=`<dialog class="lx-modal dy-dialog ${t?'dy-task-dialog':''}" aria-label="${esc(title)}"><div class="lx-modal-head"><h2>${esc(title)}</h2><button class="lx-icon-btn" data-modal-close aria-label="关闭">×</button></div><div class="lx-modal-body">${body}</div><div class="lx-modal-foot">${!t||canApply?'<button class="lx-btn outline sm" data-modal-close>取消</button>':''}${t&&!canApply?'<button class="lx-btn primary sm" data-modal-close>知道了</button>':`<button class="lx-btn primary sm" data-apply>${ok}</button>`}</div></dialog>`;
    const dialog=$('dialog',host);
    dialog.addEventListener('cancel',()=>{state.modal=null;});
    dialog.showModal();
  }
  async function syncDaily(path='/api/bootstrap',method='GET',body) {
    if(desk.busy||auth.busy||auth.pending) return;
    const stopEpoch=desk.stopEpoch;
    desk.busy=true;
    if(method!=='GET' || !(runtime.boot?.active_run||queryBusy()||farmRunning()))renderApp();
    try{
      const b=await apiJson(path,{method,body});
      if(method==='GET'&&(stopEpoch!==desk.stopEpoch||desk.stopPending))return; // A stale poll may not undo a stop response.
      if(!b.daily_revision || !Array.isArray(b.catalog?.tasks)) throw Error('服务版本不匹配，请重启工作台');
      adoptBootstrap(b);
      if(path==='/api/secondary')showToast(body.op==='clear'?'已清除本机二级密码':b.secondary?.enabled?'二级密码已启用':'已保存，未启用');
      if(path==='/api/farm/preference') showToast('刷图设置已保存');
    }catch(e){
      if(method==='GET'&&(stopEpoch!==desk.stopEpoch||desk.stopPending))return;
      if(!e.status || e.status===409 || e.status>=500 || method==='GET') desk.uncertain=true;
      desk.warning=(!e.status && method!=='GET'?'结果不明，请刷新核对。':'')+shortError(e);
      if(e.status===409 || method==='GET') desk.warning+=' 请刷新。';
    }finally{
      if(desk.warning&&state.route!=='daily'&&state.route!=='today'&&state.route!=='legacy')showToast(desk.warning);
      desk.busy=false;extra.action='';
      const focus=document.activeElement?.matches('[data-search]')?'[data-search]':document.activeElement?.matches('[data-log-find]')?'[data-log-find]':null;
      const cursor=focus?document.activeElement.selectionStart:0;
      renderApp();
      if(focus && $(focus)){ $(focus).focus(); $(focus).setSelectionRange(cursor,cursor); }
    }
  }
  // Detect version/hotfix/calendar changes during idle time, without resetting an
  // edited plan, open dialog, manual tool draft or a running task.
  function versionKey(b){
    const g=b?.game_release||{},l=g.local_config||{};
    return JSON.stringify([l.version,l.official?.sha256,l.stale,g.windows,g.adaptation,
      (g.radar?.activities||[]).map(a=>[a.id,a.status,a.name,a.start,a.end,a.capability?.state])]);
  }
  function versionIdle(){
    return ['daily','today','legacy','release','rebirthTrial'].includes(state.route)&&isConnected()&&!desk.busy&&
      !desk.uncertain&&!auth.busy&&!auth.pending&&!state.modal&&!dirty()&&!auto.promise&&
      !runtime.boot?.active_run&&!farmRunning()&&!queryBusy()&&!stationBusy()&&!boatExecRunning()&&!activeQuote()&&
      !document.activeElement?.matches('input,select,textarea,[contenteditable=true]');
  }
  async function pollVersion(){
    const before=runtime.boot,route=state.route;
    try{
      if(!versionIdle())return;
      const b=await apiJson('/api/bootstrap',{method:'GET'});
      if(runtime.boot!==before||state.route!==route||!versionIdle()||scopeId(b)!==scopeId(before)||!b.daily_revision)return;
      if(versionKey(b)!==versionKey(before)){
        adoptBootstrap(b);renderApp(false);
      }
    }catch(_error){
      // Background refresh does not invalidate a user's current usable page.
      // A manual refresh continues to display ordinary connection errors.
    }finally{
      if(runtime.boot===before)desk.timer=setTimeout(pollVersion,60000);
    }
  }
  async function pollRun() {
    if(desk.stopPending||auth.busy || auth.pending || (state.route==='account'&&!farmRunning()&&!stationBusy()&&!activeQuote()) || desk.busy || state.modal){
      desk.timer=setTimeout(pollRun,1800); return;
    }
    await syncDaily();
  }
  const stopDailyRun=()=>stopActiveExecution(false);
  const stopFarmRun=()=>stopActiveExecution(true);
  async function stopActiveExecution(farm){
    const id=farm?runtime.boot?.farm?.id:runtime.boot?.active_run?.id;
    if(!id||(farm?stoppingFarm():stoppingDaily()))return;
    desk.stopPending=id;desk.stopEpoch++;clearTimeout(desk.timer);
    renderApp();
    try{
      // Stop has a dedicated path: a slow GET refresh must never swallow
      // a manual cancellation, and the exact batch ID prevents stale clicks.
      const b=await apiJson(farm?'/api/farm/stop':'/api/runs/stop',{method:'POST',body:farm?{id}:{run_id:id}});
      if(!b.daily_revision || !Array.isArray(b.catalog?.tasks))throw Error('服务版本不匹配，请重启工作台');
      if(farm?runtime.boot?.farm?.id===id||!farmRunning():runtime.boot?.active_run?.id===id||!runtime.boot?.active_run)adoptBootstrap(b);
      showToast((farm?b.farm?.id===id&&b.farm.status==='running':b.active_run?.id===id)?'已请求停止，等待执行进程结束。':'已停止本轮任务。');
    }catch(e){
      showToast('停止请求未确认：'+shortError(e)+' 请稍后核对。');
      desk.timer=setTimeout(pollRun,500);
    }finally{
      desk.stopPending='';renderApp();
    }
  }
  async function dailyClick(el) {
    if(el.closest('[data-plan-lock]')){void togglePlanSelectionLock();return true;}
    if(favoriteClick(el))return true;
    if(el.closest('[data-category]') || el.closest('[data-route="today"]')){
      if(desk.busy||auth.busy||auth.pending)return true;
      desk.group=el.closest('[data-category]')?.dataset.category||'';
      desk.query='';state.taskFilter='all';state.route='today';
      history.replaceState(null,'','#/today');renderApp(false);
    }else if(el.closest('[data-sync]')){
      if(!dirty()||await window.lyAsk('放弃未保存的更改并刷新？')) void syncDaily();
    }else if(el.closest('[data-stop]') && runtime.boot?.active_run){
      void stopDailyRun();
    }else if(el.closest('[data-options]')){
      const task=findTask(el.closest('[data-options]').dataset.options);
      state.modal={task,v:values(task)}; renderModal();
    }else if(el.closest('[data-one],[data-batch]') && canRun()){
      const single=el.closest('[data-one]')?.dataset.one;
      if(single&&!findTask(single))return true;
      const keys=single?[single]:activePlanKeys();
      const mine=!single&&myWindow()?{tab:dailyTab(),favorites:[...marks()]}:null;
      if(mine&&!runtime.boot.favorite_pinned)return true;
      if(!keys.length||keys.some(blocked))return true;
      if(keys.some(rebirthNeedTarget)){showToast('轮回试炼：请先选择目标层数，或选择仅领取已达标奖励。');return true;}
      const options=Object.fromEntries(keys.map(key=>{
        const t=findTask(key), v=values(t);
        return [key,Object.fromEntries(fields(t,v).map(o=>[o.key,v[o.key]]))];
      }));
      state.modal={single,keys,revision:runtime.boot.daily_revision,options:JSON.parse(JSON.stringify(options))};
      if(mine)state.modal.mine=mine;
      renderModal();
    }else if(el.closest('[data-apply]') && state.modal){
      const m=state.modal;
      if(m.task && canEdit()){
        for(const input of $$('dialog input')) if(!input.reportValidity())return true;
        if(m.v.task==='custom'&&!m.v.tasks.length){$('[data-picked]').textContent='请至少选 1 项';return true;}
        if(m.saving)return true;
        m.saving=true;
        putEdit(m.task,m.v);
        const dialog=el.closest('dialog');
        dialog?.querySelectorAll('button,input,select,textarea').forEach(x=>x.disabled=true);
        void flushPlan().then(ok=>{
          m.saving=false;
          if(state.modal!==m)return;
          if(!ok){renderModal();showToast(auto.error||'设置未保存，请重试');return;}
          state.modal=null;renderApp();
        });
      }else if(canRun() && m.revision===runtime.boot.daily_revision && Array.isArray(m.keys)){
        state.modal=null;
        if(m.mine){
          void syncDaily('/api/runs/favorites','POST',{...m.mine,revision:m.revision,confirmed:m.keys,task_options:m.options,windows:runtime.boot.game_release?.windows||{}});
          return true;
        }
        void syncDaily('/api/runs','POST',{revision:m.revision,confirmed:m.keys,task_options:m.options,include_events:true,windows:runtime.boot.game_release?.windows||{},...(m.single?{standalone:!desk.plan.has(m.single)}:{}),...(m.single?{task_keys:m.keys}:isLegacyDesk()?{}:{routine_only:true})});
      }
    }else return false;
    return true;
  }
  document.addEventListener('input',e=>{
    const t=e.target;
    if(t.matches('[data-st-count],[data-st-find]')&&stationField(t))return;
    if(t.matches('[data-nsearch],[data-nnum=count],[data-scroll-count],[data-scroll-pick]')){nativeInput(t);return;}
    if(t.matches('[data-pin-value]')){
      $('[data-pin-save]').disabled=!canEdit()||!t.value.trim();
      return;
    }
    if(t.matches('[data-stock-search]')){refView.bagFind=t.value;refView.page=[0,0];updateColumns();return;}
    if(t.matches('[data-vtimes]')&&refView.draft){
      refView.draft.times=t.value===''?'':t.valueAsNumber;
      const view=document.createRange().createContextualFragment(mainPage());
      const footer=view.querySelector('.v-foot');
      if(footer&&$('.v-foot'))$('.v-foot').replaceWith(footer);
      for(const step of $$('[data-step]'))step.disabled=view.querySelector(`[data-step="${step.dataset.step}"]`)?.disabled;
      return;
    }
    if(t.matches('[data-dungeon-times]')){
      refView.dungeonTimes=t.value===''?'':t.valueAsNumber;
      return;
    }
    if(t.matches('[data-vwait]')){syncFarmWait(t);return;}
    if(t.matches('[data-find-result]')){extra.filter=t.value;filterReport();}
    if(t.matches('[data-guide-find]')){
      for(const r of $$('.tb-entry'))r.hidden=!r.textContent.includes(t.value.trim());
      $('[data-guide-zero]').hidden=!!$('.tb-entry:not([hidden])');
    }
    if(t.matches('[data-find-elite]')){
      for(const line of $$('.dy-multi label'))line.hidden=!line.textContent.includes(t.value.trim());
    }
    if(t.matches('[data-search]')){
      desk.query=t.value;
      const body=$('.lx-daily-body');
      const next=document.createRange().createContextualFragment(renderToday());
      body.replaceWith(next.querySelector('.lx-daily-body'));
      $('.lx-daily-foot').replaceWith(next.querySelector('.lx-daily-foot'));
    }
    if(t.matches('[data-log-find]')){
      desk.logQuery=t.value;
      filterLog();
    }
  });
  document.addEventListener('change',e=>{
    const input=e.target, d=input.dataset;
    if(input.matches('[data-catalog-group]')){
      state.catalogGroup=input.value;desk.query='';desk.group='';state.taskFilter='all';renderApp(false);return;
    }
    if(input.matches('[data-vwait]')){syncFarmWait(input);return;}
    if(input.matches('[data-dungeon-times]')){refView.dungeonTimes=input.value===''?'':input.valueAsNumber;renderApp();return;}
    if(input.matches('[data-ticket-toggle]')){
      const scope=input.closest('[data-pin-scope]').dataset.pinScope;
      if(!scope||scope!==scopeId(runtime.boot)||!canEdit()||$('[data-pin-value]')?.value){
        input.checked=!!runtime.boot?.ticket_prompt;
        showToast('请先保存二级密码或等待当前操作完成');return;
      }
      void syncDaily('/api/local/tickets','PUT',{scope,enabled:input.checked});return;
    }
    if(input.matches('[data-pin-toggle]')){
      if(runtime.boot?.secondary?.saved&&!$('[data-pin-value]').value)updatePin('toggle');
      else $('[data-pin-status]').textContent=input.checked?'保存后启用':'保存后停用';
      return;
    }
    if(nativeInput(input)||stationField(input))return;
    if(input.matches('[data-boss-stage]')){void nativeStart('read');return;}
    if(input.matches('[data-cup-area]')){panelView.area=Number(input.value);panelView.pick='';extra.filter='';renderApp(false);return;}
    if(input.matches('[data-game-pick]')){panelView.pick=input.value;renderApp();return;}
    if(input.matches('[data-game-ack]')){const ok=$('[data-game-submit]');if(ok)ok.disabled=!input.checked;return;}
    if(input.matches('[data-boat-ack]')&&state.modal?.kind==='boatConfirm'){
      state.modal.ack=input.checked;
      const accept=$('[data-boat-accept]');
      if(accept)accept.disabled=!input.checked||!boatExecReady(currentBoat(),boatExecSelection(currentBoat()),state.modal.mode==='exchange_run'?'exchange_run':'exchange')||boatExecUi.busy;
      return;
    }
    if(input.matches('[data-boat-count]')){editBoat(input);return;}
    if(input.matches('[data-row-count]')&&state.modal?.kind==='sweep'){
      const row=state.modal.rows[Number(input.dataset.rowCount)];
      if(!input.validity.valid){input.value=String(row.n);showToast('每关可填 0 至 2，0 为跳过');return;}
      row.n=input.valueAsNumber;
      const scroll=$('.lx-modal-body').scrollTop;
      renderModal();$('.lx-modal-body').scrollTop=scroll;return;
    }
    if(brushChange(e))return;
    if(input.matches('[data-store]')){refView.store=input.value;refView.page[1]=0;updateColumns();return;}
    if(input.matches('[data-locked]')){refView.bagLock=input.checked;refView.page=[0,0];updateColumns();return;}
    if(bridgeChange(input))return;
    if(input.matches('[data-tool]')){extra.tool=input.value;extra.filter='';renderApp(false);return;}
    if(!canEdit()) return;
    if(!desk.uncertain)desk.warning='';
    if(input.matches('[data-all],[data-task-toggle]')){
      if(selectionLocked()){renderApp(true);showToast('日常勾选已锁定，请先解锁');return;}
      auto.error="";
      const items=d.taskToggle?[findTask(d.taskToggle)]:visibleTasks();
      const pairs=exclusivePairs();
      items.forEach(t=>{
        if(!input.checked){desk.plan.delete(t.key);return;}
        if(blocked(t.key))return;
        const pair=pairs.find(p=>p.includes(t.key));
        if(pair){
          if(!d.taskToggle&&pair[1]===t.key&&items.some(x=>x.key===pair[0]&&!blocked(x.key)))return;
          desk.plan.delete(pair.find(k=>k!==t.key));
        }
        desk.plan.add(t.key);
      });
      renderApp();
    }else if(d.field){
      const t=findTask(d.owner),o=t.options.find(x=>x.key===d.field),m=state.modal;
      const v=m?m.v:values(t);
      if(o.manual_count||(dailyCountContext()&&choiceCount(o))){
        const text=input.value.trim(),all=o.choices?.some(c=>c.value==='all');
        const num=Number(text);
        if((!text&&all&&input.dataset.resetAll)||(input.hasAttribute('data-quota-mode')&&text==='all'))v[o.key]='all';
        else if(/^[0-9]+$/.test(text)&&num>=1&&num<=2147483647&&(!o.boss_count||num<=o.max)&&(o.manual_count||o.choices.some(c=>c.value===String(num))))v[o.key]=o.type==='number'?num:String(num);
        else showToast('请输入正整数，已恢复原值');
        input.value=input.hasAttribute('data-quota-mode')?v[o.key]:v[o.key]==='all'?(dailyCountContext()&&o.daily_numeric_default?String(o.daily_numeric_default):''):v[o.key];
        $('small',input.closest('.ly-number')).textContent=countNote(o,v[o.key]);
        if(!m){putEdit(t,v);showSave();scheduleSave();}
        return;
      }
      const value=o.type==='multi'?(input.checked?[...v[o.key],input.value]:v[o.key].filter(x=>x!==input.value)):
        o.type==='toggle'?input.checked:o.type==='number'?input.valueAsNumber:
        o.choices?o.choices.find(c=>String(c.value)===input.value).value:input.value.trim();
      if(t.key==='RUN_REBIRTH_TRIAL'&&o.key==='wait'&&(!Number.isInteger(value)||value<o.min||value>o.max)){
        input.value=v[o.key];showToast(`请输入 ${o.min}–${o.max} 秒的整数，已恢复原值`);return;
      }
      v[o.key]=value;
      if(t.key==='RUN_ELITE_FREE'&&o.key==='stage'&&(value==='auto'||(v.end!=='same'&&Number(v.end)<Number(value))))v.end='same';
      if(m){
        if(o.type==="multi") $("[data-picked]").textContent="已选 "+value.length+" 项";
        if((t.key==='RUN_ELITE_FREE'&&o.key==='stage')||t.options.some(a=>a.visible_if?.some(c=>c.key===o.key)))renderModal();
      }else if(o.key==='task'&&value==='custom'){
        state.modal={task:t,v};renderModal();
      }else{putEdit(t,v);renderApp();}
    }
  });


  function renderApp(keepScroll = true) {
    if(state.route==='inspect' && isConnected() && !reportGroups.some(x=>availableTools(x).includes(extra.tool))){
      extra.tool=reportGroups.flatMap(availableTools)[0]||'';
      if(!extra.tool)state.route='today';
    }
    if(state.route!=='bag'){packing='';if(native.quick==='bag')native.quick='';}
    if(state.route!=='wash')growthWashGroup='';
    const job=runtime.boot?.original_job;
    if(job?.busy&&!native.pending&&native.view?.id!==job.id&&canEdit()&&job.scope===scopeId(runtime.boot)){
      const group=['bag','boss','brawl'].includes(job.page)?job.page:job.page==='crystal'?'tools':Object.keys(childPages).find(k=>childPages[k].some(r=>r[0]===job.page));
      if(group){
        if(Object.hasOwn(gameSub,group))gameSub[group]=job.page==='crystal'?'boat':job.page;
        state.route=group;native.quick='';
        queueMicrotask(()=>void nativeStart('read',job));
      }
    }
    if(!myWindow())foldKeys.clear();
    if(boatDraft&&boatDraft.id!==currentBoat()?.snapshot)boatDraft=null;
    if($('.st-list')&&stationView.id===runtime.boot?.query?.request_id)stationView.scroll=$('.st-list').scrollTop;
    const oldLog=$('#dailyLog .lx-log-lines');
    const logScroll=oldLog?.scrollTop||0;
    const followLog=!oldLog || !oldLog.clientHeight || oldLog.scrollHeight-logScroll-oldLog.clientHeight<12;
    const stripLeft=$('.plan-list')?.scrollLeft||0;
    const navScroll=$('.lx-nav')?.scrollTop||0;
    const listScroll=$('.v-list')?.scrollTop||0;
    const vScroll=$('.v-body')?.scrollTop||0;
    loadGuide();
    const root = $('#lxApp');
    const prevMain = $('.lx-main', root);
    const reportScroll = keepScroll ? $('.rt',root)?.scrollTop || 0 : 0;
    const prevDaily = $('.lx-daily-body', root);
    const mainScroll = keepScroll && prevMain ? prevMain.scrollTop : 0;
    const dailyScroll = keepScroll && prevDaily ? prevDaily.scrollTop : 0;
    root.innerHTML = `<div class="lx-app">${renderSidebar()}<div class="${dailyView()?'lx-workspace ly-daily':'lx-workspace ly-daily ly-compact'}">${renderTopbar()}<main class="lx-main" tabindex="-1"><div class="lx-main-inner">${RENDERERS[state.route]()}</div></main>${renderLogDock()}</div></div>`;
    applyNavGroup();
    tickSites();
    if(!dailyView()){
      const tools=$('.lx-main-inner>.v11>.v-body>.lx-status:first-child+.v-tools,.lx-main-inner>.v11>.v-body>.v-tools:first-child');
      const tail=$('.lx-main-inner>.v11>.ref-card-head>.v-tail');
      if(tools&&tail&&tools.nextElementSibling?.matches('.v-list')&&!tools.querySelector('input,select'))tail.prepend(tools);
    }
    placeOrb();
    if(logFloat.open){
      placeLog();filterLog();
      const lines=$('#dailyLog .lx-log-lines');
      lines.scrollTop=followLog ? lines.scrollHeight : logScroll;
    }
    const nav=$('.lx-nav',root);
    nav.scrollTop=navScroll;
    if(!keepScroll){
      revealMenu();
    }
    if (keepScroll) {
      const main = $('.lx-main', root);
      if (main) main.scrollTop = mainScroll;
      const list=$('.v-list',root);if(list)list.scrollTop=listScroll;
      const vBody=$('.v-body',root);if(vBody)vBody.scrollTop=vScroll;
      const report = $('.rt',root); if(report) report.scrollTop=reportScroll;
      const daily = $('.lx-daily-body', root);
      if (daily) daily.scrollTop = dailyScroll;
    }
    renderModal();
    if($('[data-results]'))filterReport();
    const strip=$('.plan-list');
    if(strip){
      strip.scrollLeft=stripLeft;
      const active=$('.current',strip);
      if(active&&(active.offsetLeft<strip.scrollLeft||active.offsetLeft+active.offsetWidth>strip.scrollLeft+strip.clientWidth))
        strip.scrollLeft=active.offsetLeft;
    }
    stationAfter();
    scheduleSave();
    if(qp.kind)showPick();
  }

  function showToast(text) {
    const node = $('#lxToast');
    node.textContent = text;
    node.classList.add('is-visible');
    node.setAttribute('aria-hidden', 'false');
    clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(() => {
      node.classList.remove('is-visible');
      node.setAttribute('aria-hidden', 'true');
    }, 3000);
  }


  function recordAccountLog(text) {
    state.logs.push({ time: nowTime(), level: 'INFO', text });
    if (state.logs.length > 30) state.logs.shift();
  }

  function validSavesSnapshot(data) {
    if (!data || typeof data !== 'object' || Array.isArray(data)) return false;
    if (!Number.isInteger(data.active_slot) || data.active_slot < 0 || data.active_slot > 7) return false;
    if (!Array.isArray(data.slots) || data.slots.length < 1 || data.slots.length > 8) return false;
    const seen = new Set();
    return data.slots.every(row => {
      if (!row || typeof row !== 'object' || Array.isArray(row) || !Number.isInteger(row.index) || row.index < 0 || row.index > 7 || seen.has(row.index)) return false;
      seen.add(row.index);
      return row.status === null || Number.isInteger(row.status);
    });
  }

  function acceptLoginResult(result) {
    if (result && result.ok === false && result.status === 'captcha_required') {
      if (typeof result.challenge !== 'string' || !result.challenge) throw new Error('验证码会话无效，请重新开始账密登录。');
      auth.captchaRevision += 1;
      auth.pending = { challenge: result.challenge, message: typeof result.message === 'string' ? result.message : '' };
      setNotice('info', auth.pending.message || '4399 要求图片验证码，请完成验证；验证通过前不会保存新账号。');
      recordAccountLog('账号页：4399 要求图片验证码，正在等待用户输入；尚未保存新账号。');
      return false;
    }
    if (result && result.login && result.login.ok === true && result.workbench) {
      adoptBootstrap(result.workbench);
      auth.pending = null;
      auth.saves = null;
      auth.savesError = '';
      const profile = activeProfile();
      const message = typeof result.login.message === 'string' && result.login.message.trim()
        ? result.login.message.trim().slice(0, 180) : '登录成功，已保存并设为当前账号。';
      setNotice('success', `${message}${profile ? ` 当前账号 ${profile.label}。` : ''}存档摘要尚未读取，任务未开始。`);
      auth.adding=false;
      recordAccountLog(`账号页：${message}${profile ? ` 当前账号 ${profile.label}。` : ''} 未执行游戏任务。`);
      return true;
    }
    const failure = result && typeof result.message === 'string' ? result.message.trim() : '';
    throw new Error(failure || '登录未完成，未保存任何会话；请核对服务器提示后重试。');
  }

  async function refreshAccountLibrary() {
    if (auth.busy || auth.pending) return;
    auth.busy = true;
    setNotice(null, '');
    renderApp();
    try {
      const boot = await apiJson('/api/bootstrap');
      adoptBootstrap(boot);
      auth.saves = null;
      auth.savesError = '';
      setNotice('success', '已重新读取本机账号库；没有重新登录，也没有发送游戏任务请求。');
      recordAccountLog('账号页：已刷新本机账号库。');
    } catch (error) {
      setNotice('error', shortError(error));
    } finally {
      auth.busy = false;
      renderApp();
    }
  }

  async function submitPassword(form) {
    if (auth.busy || !(form instanceof HTMLFormElement)) return;
    if (!isConnected() || runtime.boot.real_only !== true) {
      setNotice('error', '当前没有连接真实工作台服务，账密登录未发送。');
      renderApp();
      return;
    }
    if (auth.pending) {
      const answerInput = $('#lxCaptcha', form);
      const answer = answerInput && typeof answerInput.value === 'string' ? answerInput.value.trim() : '';
      if (!answer) {
        setNotice('error', '请输入图片中的验证码字符。');
        renderApp();
        return;
      }
      if (answer.length > 32 || Array.from(answer).some(ch => ch.codePointAt(0) < 33 || ch.codePointAt(0) === 127)) {
        setNotice('error', '验证码字符格式不正确，请重新输入图片中的字符。');
        renderApp();
        return;
      }
      const challenge = auth.pending.challenge;
      auth.busy = true;
      setNotice(null, '');
      renderApp();
      try {
        const result = await apiJson('/api/accounts/password/captcha', { method: 'POST', body: { challenge, captcha: answer } });
        auth.pending = null;
        acceptLoginResult(result);
      } catch (error) {
        if (error && typeof error.status === 'number') auth.pending = null;
        setNotice('error', shortError(error));
        recordAccountLog('账号页：图片验证码登录未完成，没有报告成功。');
      } finally {
        auth.busy = false;
        renderApp();
      }
      return;
    }
    const usernameInput = $('#lxLoginUser', form);
    const passwordInput = $('#lxLoginPassword', form);
    const slotInput = $('#lxLoginSlot', form);
    const username = usernameInput && typeof usernameInput.value === 'string' ? usernameInput.value.trim() : '';
    const password = passwordInput && typeof passwordInput.value === 'string' ? passwordInput.value : '';
    const slot = slotInput ? Number(slotInput.value) : NaN;
    if (passwordInput) passwordInput.value = '';
    if (!username) { setNotice('error', '请输入 4399 账号或用户名。'); renderApp(); return; }
    if (!password) { setNotice('error', '请输入密码后再登录。'); renderApp(); return; }
    if (!Number.isInteger(slot) || slot < 0 || slot > 7) { setNotice('error', '请选择有效的本机存档位。'); renderApp(); return; }
    auth.busy = true;
    setNotice(null, '');
    renderApp();
    try {
      const result = await apiJson('/api/accounts/password/start', { method: 'POST', body: { username, password, slot } });
      auth.pending = null;
      acceptLoginResult(result);
    } catch (error) {
      setNotice('error', shortError(error));
      recordAccountLog('账号页：账密登录未完成，没有报告成功。');
    } finally {
      auth.busy = false;
      renderApp();
    }
  }

  async function submitCookie(form) {
    if (auth.busy || !(form instanceof HTMLFormElement)) return;
    if (!isConnected() || runtime.boot.real_only !== true) {
      setNotice('error', '当前没有连接真实工作台服务，Cookie 登录未发送。');
      renderApp();
      return;
    }
    if (auth.pending) {
      setNotice('error', '已有账密登录等待验证码，请先完成或取消，再验证 Cookie 会话。');
      renderApp();
      return;
    }
    const cookieInput = $('#lxCookieInput', form);
    const slotInput = $('#lxCookieSlot', form);
    const raw = cookieInput && typeof cookieInput.value === 'string' ? cookieInput.value : '';
    const slot = slotInput ? Number(slotInput.value) : NaN;
    if (cookieInput) cookieInput.value = '';
    if (!raw.trim()) { setNotice('error', '请粘贴已登录会话的完整 Cookie 串。'); renderApp(); return; }
    if (raw.length > 16384) { setNotice('error', 'Cookie 串过长，请确认粘贴的是完整且有效的会话内容。'); renderApp(); return; }
    if (!Number.isInteger(slot) || slot < 0 || slot > 7) { setNotice('error', '请选择有效的本机存档位。'); renderApp(); return; }
    auth.busy = true;
    setNotice(null, '');
    renderApp();
    try {
      const result = await apiJson('/api/accounts/cookie', { method: 'POST', body: { cookie: raw, slot } });
      acceptLoginResult(result);
    } catch (error) {
      setNotice('error', shortError(error));
      recordAccountLog('账号页：Cookie 会话验证未完成，没有报告成功。');
    } finally {
      auth.busy = false;
      renderApp();
    }
  }

  async function cancelPendingLogin() {
    if (auth.busy) return;
    if (!auth.pending) { setNotice('info', '当前没有等待验证码的登录。'); renderApp(); return; }
    const challenge = auth.pending.challenge;
    auth.busy = true;
    setNotice(null, '');
    renderApp();
    try {
      const result = await apiJson('/api/accounts/password/cancel', { method: 'POST', body: { challenge } });
      auth.pending = null;
      setNotice('success', result.cancelled === true ? '已取消本次验证码登录；未保存新账号，也没有执行任务。' : '该验证码会话已失效，已退出等待；未保存新账号。');
      recordAccountLog('账号页：已退出验证码登录等待，未保存新账号。');
    } catch (error) {
      setNotice('error', shortError(error));
    } finally {
      auth.busy = false;
      renderApp();
    }
  }

  async function loadSavedSession(){
    if(auth.busy||auth.pending||!isConnected()||!activeProfile()||playReady())return;
    const scope=scopeId(runtime.boot);
    if(!await window.lyAsk('载入后会连接游戏读取当前存档，可能使其他客户端退出。空闲时不保持游戏连接，也不自动重新登录。', '载入游戏账号','确认载入'))return;
    if(scope!==scopeId(runtime.boot)||pickLocked())return showToast('当前账号或状态已变化，请重新载入');
    auth.busy=true;setNotice(null,'');renderApp();
    try{
      const data=await apiJson('/api/accounts/session/load',{method:'POST',body:{scope}});
      if(!data.workbench||!validSavesSnapshot(data.saves)||!playReady(data.workbench))throw Error('载入结果未确认');
      adoptBootstrap(data.workbench);auth.saves=data.saves;auth.savesError='';
      setNotice('success','已载入当前存档；空闲时不常驻游戏连接。');
      showToast('已载入当前账号');
    }catch(e){
      setNotice('error',shortError(e));showToast(shortError(e));
      try{adoptBootstrap(await apiJson('/api/bootstrap'));}catch(_){}
    }finally{auth.busy=false;renderApp();}
  }
  async function pollPlaySession(){
    const b=runtime.boot;
    if(!b?.play_session?.enabled||!playReady(b)||auth.busy||document.hidden)return;
    try{
      const status=await apiJson('/api/accounts/session');
      if(b!==runtime.boot||auth.busy||!status.enabled||status.state===playSession(b).state)return;
      runtime.boot.play_session=status;
      if(status.ready===false){auth.saves=null;auth.savesError='';showToast(status.message||'游戏会话已失效，请重新载入账号');}
      renderApp();
    }catch(_){}
  }
  async function switchSavedAccount(id) {
    if (auth.busy || auth.pending || !isConnected() || runtime.boot.real_only !== true || typeof id !== 'string' || !id) return;
    if(activeProfile()?.id===id&&!playReady())return loadSavedSession();
    auth.busy = true;
    setNotice(null, '');
    renderApp();
    try {
      const boot = await apiJson('/api/accounts/switch', { method: 'POST', body: { id } });
      adoptBootstrap(boot);
      auth.saves = null;
      auth.savesError = '';
      const profile = activeProfile();
      auth.adding=false;
      const message = `已切换到本机账号${profile ? ` ${profile.label}` : ''}；没有重新登录或执行任务。`;
      setNotice('success', message);
      recordAccountLog(`账号页：${message}`);
    } catch (error) {
      setNotice('error', shortError(error));
    } finally {
      auth.busy = false;
      renderApp();
    }
  }

  async function readCurrentRoleSaves() {
    if (auth.busy || auth.pending || !isConnected() || runtime.boot.real_only !== true || !activeProfile()) return;
    auth.busy = true;
    auth.savesBusy = true;
    auth.saves = null;
    auth.savesError = '';
    setNotice(null, '');
    renderApp();
    try {
      const data = await apiJson('/api/accounts/saves');
      if (!validSavesSnapshot(data)) throw new Error('本机服务返回的存档摘要格式不完整，未显示或切换槽位。');
      auth.saves = data;
      const occupied = data.slots.filter(row => row.status === 1).length;
      const message = `已读取服务器存档摘要：已有角色 ${occupied} 个槽位，当前${slotName(data.active_slot)}。只读查看，没有进入游戏。`;
      setNotice('success', message);
      recordAccountLog(`账号页：${message}`);
    } catch (error) {
      auth.savesError = shortError(error);
      setNotice('error', auth.savesError);
    } finally {
      auth.busy = false;
      auth.savesBusy = false;
      renderApp();
    }
  }

  async function chooseRoleSave(slot) {
    if (auth.busy || auth.pending || !isConnected() || runtime.boot.real_only !== true || !activeProfile()) return;
    if (!Number.isInteger(slot) || slot < 0 || slot > 7) return;
    auth.busy = true;
    setNotice(null, '');
    renderApp();
    try {
      const result = await apiJson('/api/accounts/saves/switch', { method: 'POST', body: { slot } });
      if (!result.workbench || !validSavesSnapshot(result.saves)) throw new Error('本机服务返回的存档切换结果不完整，未报告切换成功。');
      adoptBootstrap(result.workbench);
      auth.saves = result.saves;
      auth.savesError = '';
      const message = result.already_selected === true
        ? `${slotName(slot)} 已经是当前存档，无需更改；没有发送游戏写入。`
        : `已把本机默认存档设为${slotName(slot)}；只更新本机选择，没有进入存档或发送游戏写入。`;
      setNotice('success', message);
      recordAccountLog(`账号页：${message}`);
    } catch (error) {
      setNotice('error', shortError(error));
    } finally {
      auth.busy = false;
      renderApp();
    }
  }

  function toggleSecretVisibility(button) {
    const field = button && typeof button.dataset.authEye === 'string' ? document.getElementById(button.dataset.authEye) : null;
    if (!(field instanceof HTMLInputElement)) return;
    const reveal = button.getAttribute('aria-pressed') !== 'true';
    field.type = reveal ? 'text' : 'password';
    button.setAttribute('aria-pressed', String(reveal));
    button.setAttribute('aria-label', reveal ? '隐藏输入内容' : '显示输入内容');
    button.innerHTML = icon(reveal ? 'eyeOff' : 'eye', 17);
  }

  function routeFromHash() {
    const raw=location.hash.replace(/^#\/?/,'');
    if(!raw){history.replaceState(null,'','#/daily');return 'daily';}
    const [base,query='']=raw.split('?'),params=new URLSearchParams(query);
    const id=base==='today'?'daily':base;
    const branch=branches.get(id);
    if(branch){
      const leaf=branch.children[0];
      if(leaf.sub!==undefined&&Object.hasOwn(gameSub,leaf.route))gameSub[leaf.route]=leaf.sub;
      navOpen[id]=true;history.replaceState(null,'',navHash(leaf,id));return leaf.route;
    }
    const leaf=NAV_LEAVES.get(params.get('leaf'));
    if(leaf?.route===id&&leaf.sub!==undefined&&Object.hasOwn(gameSub,id))gameSub[id]=leaf.sub;
    const group=branches.get(params.get('group'));
    if(group?.children.some(n=>n.route===id&&(n.sub===undefined||gameSub[id]===n.sub)))navOpen[group.id]=true;
    return roots.has(id)?id:'account';
  }

  document.addEventListener('click', async event => {
    const target = event.target;
    if (!(target instanceof Element)) return;
    if(target.closest('[data-theme-toggle]')){
      void chooseTheme(appearance()==='dark'?'light':'dark');return;
    }
    const themeMenu=target.closest('[data-theme-menu]');
    if(themeMenu){
      const menu=$('#lyThemes');
      menu.hidden=!menu.hidden;
      themeMenu.setAttribute('aria-expanded',String(!menu.hidden));
      if(!menu.hidden)$('[aria-pressed=true]',menu)?.focus({preventScroll:true});
      return;
    }
    const choice=target.closest('[data-theme-choice]');
    if(choice){void chooseTheme(choice.dataset.themeChoice);return;}
    closeThemeMenu();
    if(target.closest('[data-add-pick],[data-remove-pick]')){
      const p=refView.draft.pickup,remove=target.closest('[data-remove-pick]')?.dataset.removePick;
      if(remove)p.ids=p.ids.filter(id=>id!==remove);
      else{
        const value=$('[data-item-name]').value.trim(),items=runtime.boot.farm_catalog.pickup_items||{};
        const ids=Object.keys(items).filter(k=>k===value||items[k]===value);
        if(ids.length!==1)return showToast('请从列表选择唯一的物品编号');
        if(!p.ids.includes(ids[0])&&p.ids.length<80)p.ids.push(ids[0]);
      }
      renderApp();return;
    }
    if(target.closest('[data-log-orb]')){if(event.detail===0)toggleFloatingLog();return;}
    const logKindButton=target.closest('[data-log-kind-filter]');
    if(logKindButton){
      desk.logKind=logKindButton.dataset.logKindFilter;filterLog();
      const lines=$('#dailyLog .lx-log-lines');lines.scrollTop=lines.scrollHeight;
      return;
    }
    if(target.closest('[data-search-log]')){
      const field=$('[data-log-find]'),wrap=field.parentElement;
      logFloat.search=wrap.hidden;wrap.hidden=!logFloat.search;
      if(logFloat.search)field.focus();else{desk.logQuery=field.value='';filterLog();}
      return;
    }
    if(target.closest('[data-float-toggle]')){toggleFloatingLog();return;}
    if(target.closest('[data-log-clear]')){void clearCurrentLog();return;}
    if(target.closest('[data-log-home]')){homeLog();return;}
    const waitToggle=target.closest('[data-wait-toggle]');
    if(waitToggle){
      const panel=waitToggle.closest('[data-wait-panel]');
      if(panel)refView.waitOpen=!panel.open;
      return;
    }
    const stageLink=target.closest('#growthSlot [data-link-stage]');
    if(stageLink){previewStageLink(stageLink);return;}
    const growthTool=target.closest('#growthSlot [data-growth-tool]');
    if(growthTool){
      if(desk.busy||auth.busy||auth.pending||stationBusy())return;
      const dest=growthTool.dataset.growthTool;
      if(dest==='runes'){
        packing='';native.quick='bag';native.cmd='runes';native.pick=-1;goNavLeaf('bag');
      }else if(dest==='runeWash'||dest==='featherWash'){
        growthWashGroup=dest==='runeWash'?'灵符':'羽毛';goNavLeaf('wash');
      }
      return;
    }
    const groupTab=target.closest('[data-nav-group-leaf]');
    if(groupTab){const view=navGroupView();if(view)goNavLeaf(groupTab.dataset.navGroupLeaf,view.group.id);return;}
    const navGroup=target.closest('[data-nav-group]');
    if(navGroup){
      const id=navGroup.dataset.navGroup,group=branches.get(id);
      // An open group can be collapsed from anywhere on its row, without
      // navigating away from the currently displayed child. A closed group
      // label still opens its first child; the caret can expand just the list.
      if(!navOpen[id]&&!target.closest('.nav-caret')&&group?.children.length){goNavLeaf(group.children[0].id,id);return;}
      navOpen[id]=!navOpen[id];renderApp(true);
      const opened=$('.lx-nav [data-nav-group="'+id+'"]');
      if(opened){const parent=opened.parentElement,nav=opened.closest('.lx-nav');
        (navOpen[id]&&parent.offsetHeight<=nav.clientHeight-16?parent:opened).scrollIntoView({block:'nearest'});
        opened.focus({preventScroll:true});}
      return;
    }
    const overview=target.closest('[data-overview]');
    if(overview){
      if(native.pending||native.view?.busy||auto.waiting||desk.busy||auth.busy||auth.pending)return;
      const from=state.route,scroll=$('.lx-main').scrollTop;
      if(overview.dataset.overview==='brush')refView.brushTab='main';
      if(overview.dataset.overview==='daily'){state.dailyTab='all';desk.query='';desk.group='';state.taskFilter='all';}
      goNavLeaf(overview.dataset.overview);
      if(branches.has(from)&&state.route!==from){
        trail.push({route:from,label:branches.get(from).label,group:desk.group,query:desk.query,filter:state.taskFilter,tab:state.dailyTab,tool:extra.tool,search:extra.filter,sub:{...gameSub},brush:refView.brushTab,scroll:[0,scroll],left:0});
        renderApp(false);
      }
      return;
    }
    const wash=target.closest('[data-wash-group]');
    if(wash){
      stationView.group=wash.dataset.washGroup;stationView.row=-1;
      for(const el of $$('[data-wash-group]'))el.setAttribute('aria-pressed',String(el===wash));
      stationRefresh();return;
    }
    const navLeaf=target.closest('[data-nav-leaf]');
    if(navLeaf){goNavLeaf(navLeaf.dataset.navLeaf);return;}
    if(auto.waiting)return;
    const suBtn=target.closest("[data-software-update]");if(suBtn){void softwareUpdateClick(suBtn.dataset.softwareUpdate==="install");return;}
    if((native.pending||native.view?.busy)&&!target.closest('[data-native-stop],[data-log-toggle]')){
      showToast('请等待当前操作返回，或先停止本次操作');return;
    }
    if(target.closest('[data-save-retry]')){
      if(desk.uncertain){
        if(!dirty()||await window.lyAsk('刷新核对会以本机已保存的内容为准，放弃未保存的更改。是否继续？'))void syncDaily();
      }else void flushPlan();
      return;
    }
    const op=target.closest('[data-plan-op]'),sw=target.closest('[data-plan-switch]');
    if(sw){
      if(sw.dataset.planSwitch!==runtime.boot.plan_tabs.active)void editPlan('switch',sw.dataset.planSwitch);
      return;
    }
    if(op&&canEdit()){
      const item=runtime.boot.plan_tabs.items.find(x=>x.id===op.dataset.id);
      if(item){state.modal={kind:'scheme',op:op.dataset.planOp,...item};renderModal();}
      return;
    }
    if((dirty()||auto.promise)&&target.closest('[data-run-all],[data-open-queue],[data-native-do],[data-one],[data-batch],[data-elite-go],[data-stone-go],[data-farm-go],[data-farm-save],[data-mark],[data-query],[data-update],[data-check],[data-panel-read],[data-choice-open],[data-st-open],[data-q-open],[data-boat-clear],[data-boat-play-open],[data-boat-exec-open],[data-route],[data-section],[data-game-tab],[data-ref-tab],[data-game-brush],[data-open-boat],[data-inspect],[data-go-back],[data-sync]')&&!(desk.uncertain&&target.closest('[data-sync]'))){
      auto.waiting=true;
      const app=$('.lx-app');app.inert=true;
      try{if(!await flushPlan())return;}
      finally{app.inert=false;auto.waiting=false;}
    }
    const launch=target.closest('[data-run-all]')||(target.closest('[data-batch]')&&!myWindow());
    if(launch||target.closest('[data-open-queue]')){
      if(desk.busy||auth.busy||auth.pending)return;
      const b=runtime.boot,keys=queueKeys();
      if(launch&&(!canRun()||!keys.length||dirty()||keys.some(k=>findTask(k).paid)))return showToast('请先核对方案和当前状态');
      state.route='daily';state.dailyTab='queue';desk.query='';desk.group='';state.taskFilter='all';trail.length=0;
      history.replaceState(null,'','#/daily');renderApp(false);
      if(launch)void syncDaily('/api/runs','POST',{revision:b.daily_revision,confirmed:keys,include_events:true,whole_plan:true,windows:b.game_release?.windows||{}});
      return;
    }
    if(state.route==='legacy'&&trail.length&&target.closest('.lx-top-tool[data-route="daily"]'))trail.length=0;
    if(target.closest('[data-go-back]')){backPage();return;}
    if(target.closest('.lx-nav [data-section]'))trail.length=0;
    else if(!(state.route==='legacy'&&target.closest('.lx-top-tool[data-route=daily]'))&&!desk.busy&&!auth.busy&&!auth.pending&&target.closest('[data-section],[data-route],[data-game-brush],[data-open-boat],[data-inspect],[data-preview],[data-locate],[data-open-task],[data-category]'))rememberPage();
    if(target.closest('[data-pin-save]')){updatePin('save');return;}
    if(target.closest('[data-pin-clear]')){updatePin('clear');return;}
    const stepper=target.closest('[data-count-step]');
    if(stepper){
      stepCount(stepper.closest('.ly-step-field').querySelector('input'),Number(stepper.dataset.countStep));
      return;
    }
    if(target.closest('[data-count-all]')){
      const box=target.closest('.ly-number'),input=$('[data-manual]',box);
      input.value='';
      input.dataset.resetAll='1';
      input.dispatchEvent(new Event('change',{bubbles:true}));
      delete input.dataset.resetAll;
      return;
    }
    if(target.closest('[data-pack-back]')){
      packing='';renderApp();
      if(canEdit()&&hasTool('bag_warehouse')&&!queryBusy()&&!dirty()&&!auto.promise)void syncDaily('/api/queries','POST',{id:'bag_warehouse',scope:scopeId(runtime.boot)});
      return;
    }
    const pack=target.closest('[data-pack]');
    if(pack&&state.route==='bag'){
      if(!canEdit()||dirty()||auto.promise){showToast('请等待方案保存完成');return;}
      packing=pack.dataset.pack;packKind=refView.bagKind;native.view=null;void nativeStart('read');return;
    }
    if(await nativeClick(target))return;
    if(quoteClick(target)||stationClick(target)||gamePanelClick(target))return;
    const tab=target.closest('[data-game-tab]');
    if(tab&&Object.hasOwn(gameSub,state.route)&&!desk.busy&&!auth.busy&&!auth.pending&&pageChildren(state.route).some(([id])=>id===tab.dataset.gameTab)){
      foldNav=false;trail.length=0;
      gameSub[state.route]=tab.dataset.gameTab;extra.filter='';renderApp(false);return;
    }
    const pvpNav=target.closest('[data-pvp-nav]');
    if(pvpNav&&pvpNavRoutes.has(pvpNav.dataset.pvpNav)&&!desk.busy&&!auth.busy&&!auth.pending){
      const next=pvpNav.dataset.pvpNav;
      if(state.route===next){renderApp(false);return;}
      state.route=next;history.replaceState(null,'','#/'+next);renderApp(false);
      const main=$('.lx-main');if(main)main.scrollTop=0;
      return;
    }
    const jump=target.closest('[data-game-brush]');
    if(jump&&!desk.busy&&!auth.busy&&!auth.pending){
      refView.brushTab=jump.dataset.gameBrush;goSection('brush');return;
    }
    const sectionBtn=target.closest('[data-section]');
    if(sectionBtn){goSection(sectionBtn.dataset.section);return;}
    if(target.matches('[data-boat-ready]')&&boatDraft){
      boatDraft.filter=target.checked?'ready':'all';renderApp();return;
    }
    const fill=target.closest('[data-boat-max]');
    if(fill&&canEdit()&&currentBoat()&&boatDraft){
      const b=currentBoat(),i=Number(fill.dataset.boatMax),d=boatDraft;
      if(d.id!==b.snapshot||d.scope!==b.scope||!b.items[i])return;
      const room=rowRoom(b,d,i,boatTotals(b,d).spent);
      if(room){const select=fill.closest('td').querySelector('[data-boat-count]');select.value=String(room);editBoat(select);}
      return;
    }
    if(target.closest('[data-boat-play-open]')){openBoatConfirm('exchange_run');return;}
    if(target.closest('[data-boat-exec-open]')){openBoatConfirm('exchange');return;}
    if(target.closest('[data-boat-accept]')){void startBoatExecution();return;}
    if(target.closest('[data-boat-stop]')){void stopBoatExecution();return;}
    if(target.closest('[data-boat-clear]')&&canEdit()){boatDraft=null;renderApp();return;}
    if(target.closest('[data-open-boat]')&&!desk.busy&&!auth.busy&&!auth.pending){
      goSection('tools');gameSub.tools='boat';foldNav=false;renderApp(false);return;
    }
    const refTab=target.closest('[data-ref-tab]');
    if(refTab&&!desk.busy&&!auth.pending&&!auth.busy){
      const kind=runtime.boot?.farm_catalog?.dungeon_kinds?.find(k=>k.key===refTab.dataset.firstKind);
      const stage=kind?.stages?.find(s=>Number(s.mid)===Number(refTab.dataset.firstMid));
      if(refTab.dataset.refTab==='dungeon'&&kind&&stage){refView.dungeonKind=kind.key;refView.dungeonMid=stage.mid;}
      trail.length=0;refView.brushTab=refTab.dataset.refTab;renderApp(false);return;
    }
    if(target.closest('[data-route],[data-inspect],[data-category],[data-preview],[data-locate],[data-open-task]'))collapsed=false;
    if (target.matches('[data-modal-scrim]')) { state.modal = null; renderModal(); return; }
    const modalClose = target.closest('[data-modal-close]');
    if (modalClose) { state.modal = null; renderModal(); return; }
    if(rebirthVoteClick(target)||sweepClick(target)||brushClick(target)||bagClick(target)||bridgeClick(target)||toolsClick(target)||await dailyClick(target))return;
    const routeBtn = target.closest('[data-route]');
    if (routeBtn) {
      const id = routeBtn.dataset.route;
      if (roots.has(id) && (state.route !== id || navGroupView())) {
        if(desk.busy || auth.busy)return;
        if(id==='legacy')state.catalogGroup='';
        if(id==='daily'||id==='legacy'||id==='today'){desk.query='';desk.group='';state.taskFilter='all';}
        state.route = id;
        history.replaceState(null, '', `#/${id}`);
        renderApp(false);
        const main = $('.lx-main'); if (main) main.scrollTop = 0;
      }
      return;
    }
    const noteEdit=target.closest('[data-note-edit]');
    if(noteEdit){editAccountNote(noteEdit.dataset.noteEdit);return;}
    if(target.closest('[data-home-toggle]')){auth.adding=!auth.adding;renderApp();return;}
    const authTab = target.closest('[data-auth-tab]');
    if (authTab) {
      const tab = authTab.dataset.authTab;
      if ((tab === 'password' || tab === 'cookie') && !auth.busy && !auth.pending && auth.tab !== tab) {
        auth.tab = tab;
        setNotice(null, '');
        renderApp();
      }
      return;
    }
    const authEye = target.closest('[data-auth-eye]');
    if (authEye) { toggleSecretVisibility(authEye); return; }
    if (target.closest('[data-auth-cancel]')) { void cancelPendingLogin(); return; }
    if (target.closest('[data-auth-refresh]')) { void refreshAccountLibrary(); return; }
    if (target.closest('[data-auth-load]')) { void loadSavedSession(); return; }
    const authProfile = target.closest('[data-auth-profile]');
    if (authProfile) { void switchSavedAccount(authProfile.dataset.authProfile || ''); return; }
    if (target.closest('[data-auth-read-saves]')) { void readCurrentRoleSaves(); return; }
    const authPickSave = target.closest('[data-auth-pick-save]');
    if (authPickSave) { void chooseRoleSave(Number(authPickSave.dataset.authPickSave)); return; }
    if(target.closest('[data-fold-live]')){
      state.foldLive=!state.foldLive;renderApp();return;
    }
    const dailyTabBtn = target.closest('[data-daily-tab]');
    if (dailyTabBtn) {
      const next = dailyTabBtn.dataset.dailyTab;
      if (DAILY_TABS.some(item => item.id === next) && next !== dailyTab() && !desk.busy) {
        state.dailyTab = next;
        desk.query = ''; desk.group = ''; state.taskFilter = 'all';
        renderApp(false);
      }
      return;
    }
    const filterBtn = target.closest('[data-task-filter]');
    if (filterBtn) { state.taskFilter = filterBtn.dataset.taskFilter; renderApp(false); return; }


  });

  document.addEventListener('submit', event => {
    const form = event.target;
    if (!(form instanceof HTMLFormElement) || !form.dataset.authForm) return;
    event.preventDefault();
    if (form.dataset.authForm === 'password') void submitPassword(form);
    else if (form.dataset.authForm === 'cookie') void submitCookie(form);
  });



  document.addEventListener('keydown', event => {
    if (event.key === 'Escape') {
      if($('#lyThemes:not([hidden])')){closeThemeMenu(true);return;}
      if (state.modal) { state.modal = null; renderModal(); }
      else if (logFloat.open)toggleFloatingLog();
    }
  });
  window.addEventListener('hashchange', () => { state.route=routeFromHash();renderApp(false); });

  window.addEventListener('beforeunload',e=>{if(dirty()||auto.promise||auto.waiting||stationBusy()||native.pending||native.view?.busy){e.preventDefault();e.returnValue='';}});
  state.route = routeFromHash();
  // 一键日常作为启动首页时，保留所有一级菜单的收起状态。
  if (state.route === 'daily'&&!navGroupView()) navRoute = state.route;
  let groupRenderPending=false;
  new MutationObserver(()=>{if(!navGroupView()||groupRenderPending)return;groupRenderPending=true;requestAnimationFrame(()=>{groupRenderPending=false;applyNavGroup();});}).observe($('#lxApp'),{childList:true,subtree:true});
  renderApp(false);
  void refreshBootstrap(true).then(()=>checkUpdateQuietly());
  setInterval(()=>void pollPlaySession(),1800);
  setInterval(()=>void pullCurrentLogs(),1000);
})();
