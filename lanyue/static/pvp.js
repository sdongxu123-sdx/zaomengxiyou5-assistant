/* DSH 独立竞技模块。挂在现有蓝白外壳内，不修改 studio.js 的状态或事件。 */
(function () {
  'use strict';

  const ICONS = {
    world: '<path d="M13 2 4.7 13h6.1l-1 9L19 10h-6z"/>',
    union: '<path d="M3 8.5 7 5l5 3.2L17 5l4 3.5-1.6 9.8H4.6zM7 20h10v1.6H7z"/>',
    duel: '<path d="M12 2.5 20 6v5.4c0 4.5-3 7.8-8 10-5-2.2-8-5.5-8-10V6zm0 4.7a3.1 3.1 0 1 0 0 6.2 3.1 3.1 0 0 0 0-6.2zm-4.9 9.7c.8 1.2 2.4 2 4.9 2s4.1-.8 4.9-2c-.6-1.5-2.5-2.4-4.9-2.4s-4.3.9-4.9 2.4z"/>',
    brawl: '<circle cx="7" cy="8" r="2"/><circle cx="12" cy="5.5" r="2"/><circle cx="17" cy="8" r="2"/><path d="M5 14.5c0-2.7 3.1-4 7-4s7 1.3 7 4c0 2.8-2 4.7-4.5 4.7-1.1 0-1.8-.6-2.5-.6s-1.4.6-2.5.6C7 19.2 5 17.3 5 14.5z"/>',
  };
  const MODES = {
    world: { label: '世界BOSS', icon: 'world', sub: '进房、自动选档与模型输出' },
    union: { label: '联盟BOSS', icon: 'union', sub: '自动识别联盟阶数与输出' },
    duel: { label: '斗神大会', icon: 'duel', sub: '真实匹配与对战策略' },
    brawl: { label: '灵宠乱斗', icon: 'brawl', sub: '匹配、重连与机器人策略' },
  };
  // 左侧「挂机对战」负责切换玩法；这里只为四个真实战斗页挂载对应表单。
  // #/cup 继续使用工作台已有的擂台竞猜页与受控提交，不重复渲染。
  const ROUTES = { boss: 'world', leagueBoss: 'union', battle: 'duel', brawl: 'brawl' };
  const HUMAN_DUEL = {
    surrender: '加载后投降（3–6 秒）',
    wait: '等待对手退出',
    instant: '开局判负（测试策略）',
    hybrid: '等待退出与帧血量',
  };
  const HUMAN_BRAWL = {
    escape_load: '进房加载后逃跑',
    escape_match: '匹配阶段逃跑',
    robot_only: '遇到真人立即退出并停止',
    normal: '正常挂机 · 不主动逃跑',
  };

  const pvp = {
    active: '', lastRoute: '', meta: null, record: null, configs: {}, loading: true, error: '',
    timer: null, polling: false, submitting: false, stopping: false, ack: false, modalOpen: false,
    scope:'', saved:{}, persisted:{}, saveBusy:false, saveMessage:'', stateSeq:0, adjustBusy:false,adjustSeq:0,liveDraft:null,adjustError:'',page:'battle',layoutDirty:true,
  };
  let board = null;
  let modal = null;
  let scheduled = false;

  const $ = (selector, root = document) => root.querySelector(selector);
  const esc = value => String(value == null ? '' : value).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const svg = (name, size = 18) => `<svg class="pvp-svg" width="${size}" height="${size}" viewBox="0 0 24 24" aria-hidden="true">${ICONS[name] || ''}</svg>`;
  const play = '<svg width="13" height="13" viewBox="0 0 24 24" aria-hidden="true"><path d="M7 4.5v15l12-7.5z" fill="currentColor"/></svg>';
  const stop = '<svg width="12" height="12" viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="5" width="14" height="14" rx="2" fill="currentColor"/></svg>';

  async function api(body) {
    let response;
    try {
      response = await fetch('/api/pvp', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    } catch (_) {
      throw new Error('无法连接本机服务，请确认工作台仍在运行。');
    }
    let data = null;
    try { data = await response.json(); } catch (_) { /* handled below */ }
    if (!response.ok) {
      const detail = data && data.error && data.error.message;
      throw new Error(detail || data && data.message || '本机服务未能完成请求。');
    }
    if (!data || typeof data !== 'object') throw new Error('本机服务返回了无法识别的结果。');
    return data;
  }

  function routeKind() {
    const route = String(location.hash || '').replace(/^#\/?/, '').split(/[?/]/)[0];
    return ROUTES[route] || '';
  }

  function bossChoices() { return (pvp.meta && Array.isArray(pvp.meta.world)) ? pvp.meta.world : []; }

  function defaults(kind) {
    if (kind === 'world') {
      const list = bossChoices();
      const choice = list.length >= 2 ? list[list.length - 2] : list[0];
      return { boss_id: String(choice ? choice.id : '960101'), damage_mode: 'model', expected_dps: '300000', fixed_damage: '100000', target_percent: '5.05', auto_boss: true, attack_target: true, idle_mode: false, max_seconds:'0' };
    }
    if (kind === 'union') return { damage_mode: 'model', expected_dps: '', fixed_damage: '100000', target_percent: '0.2', attack_target: true, idle_mode: false, max_seconds:'0' };
    if (kind === 'duel') return { matches: '7', human: 'surrender', robot: 'lose', robot_streak:'7' };
    return { matches: '4', human: 'escape_load', robot: 'lose', escape_limit:'3', robot_fail_streak:'4' };
  }

  function config(kind) {
    if (!pvp.configs[kind]) pvp.configs[kind] = defaults(kind);
    return pvp.configs[kind];
  }

  function busy() { return !!(pvp.record && pvp.record.busy); }
  function stopping() { return pvp.stopping||!!(busy()&&pvp.record.stop_requested); }
  function formConfig(kind,values){
    const out=defaults(kind);
    for(const key of Object.keys(out))if(values&&Object.hasOwn(values,key)){
      out[key]=typeof out[key]==='boolean'?values[key]===true:(values[key]===null?'':String(values[key]));
    }
    return out;
  }
  function dirtyConfig(kind){return JSON.stringify(config(kind))!==JSON.stringify(pvp.saved[kind]||defaults(kind));}
  function canSave(kind){return dirtyConfig(kind)||!pvp.persisted[kind];}
  function saveLabel(){return pvp.saveBusy?'正在保存…':pvp.saveMessage||(!pvp.scope?'选择账号与存档后可保存':dirtyConfig(pvp.active)?'设置尚未保存':pvp.persisted[pvp.active]?'设置已保存到当前存档':'使用原默认设置 · 可保存到当前存档');}
  function renderSaveStatus(){
    if(!board?.isConnected)return;
    const el=$('[data-pvp-save-status]',board),btn=$('[data-pvp-save]',board);
    if(el)el.textContent=saveLabel();
    if(btn)btn.disabled=busy()||pvp.loading||pvp.saveBusy||!pvp.scope||!canSave(pvp.active);
    for(const control of board.querySelectorAll('[data-pvp-reset],[data-pvp-start]'))control.disabled=busy()||pvp.loading||pvp.saveBusy;
  }
  async function saveConfig(){
    if(!pvp.scope||busy()||pvp.loading||pvp.saveBusy||!canSave(pvp.active))return;
    const issue=validateConfig();if(issue){pvp.saveMessage=issue;renderSaveStatus();return;}
    const seq=pvp.stateSeq,scope=pvp.scope,kind=pvp.active,params={...config(kind)};
    pvp.saveBusy=true;pvp.saveMessage='';renderSaveStatus();
    try{
      const response=await fetch('/api/bootstrap',{cache:'no-store'}),boot=await response.json();
      if(seq!==pvp.stateSeq)return;
      const current=boot?.routine_scope,actual=current?.active?current.profile_id+':'+current.slot:'';
      if(!response.ok||actual!==scope){await loadState();pvp.saveMessage='当前存档已变化，请重新确认设置。';renderSaveStatus();return;}
      const data=await api({cmd:'save',scope,kind,params});
      if(seq!==pvp.stateSeq||scope!==pvp.scope)return;
      if(data.scope!==scope)throw Error('当前存档已变化，请重新读取设置');
      const saved=formConfig(kind,data.configs?.[kind]||params);
      pvp.saved[kind]=saved;pvp.persisted[kind]=true;
      if(JSON.stringify(config(kind))===JSON.stringify(params))pvp.configs[kind]={...saved};
      if(kind===pvp.active)pvp.saveMessage=dirtyConfig(kind)?'已保存上一次编辑，当前还有未保存的改动':'设置已保存到当前存档';
    }catch(error){if(seq===pvp.stateSeq&&kind===pvp.active)pvp.saveMessage='保存失败：'+error.message;}
    finally{if(seq===pvp.stateSeq){pvp.saveBusy=false;renderBoard();}}
  }

  function adopt(data) {
    if (data && data.meta && data.meta.world && data.meta.union) pvp.meta = data.meta;
    pvp.record = data && data.record ? data.record : null;
    pvp.loading = false;
  }

  function schedulePoll() {
    if (pvp.timer || !busy()) return;
    pvp.timer = setTimeout(async () => {
      pvp.timer = null;const seq=pvp.stateSeq,scope=pvp.scope,wasBusy=busy(),adjustSeq=pvp.adjustSeq;
      if(pvp.adjustBusy){schedulePoll();return;}
      try {
        const result=await api({cmd:'poll',id:pvp.record&&pvp.record.id});
        if(seq!==pvp.stateSeq||scope!==pvp.scope||result.scope!==scope)return;if(adjustSeq!==pvp.adjustSeq){schedulePoll();return;}adopt(result);
        pvp.error = '';
      } catch (error) {
        if(seq!==pvp.stateSeq)return;
        pvp.error = '刷新战斗进度失败：' + error.message;
      }
      if(wasBusy&&busy()&&board?.isConnected&&$('.pvp-form',board)?.disabled&&!pvp.loading)renderLiveBoard();else renderBoard();
      if (busy()) schedulePoll();
    }, 1000);
  }

  async function loadState() {
    const seq=++pvp.stateSeq;pvp.loading=true;pvp.saveMessage='';pvp.saveBusy=false;pvp.adjustBusy=false;pvp.liveDraft=null;pvp.adjustError='';
    clearTimeout(pvp.timer);pvp.timer=null;renderBoard();
    try {
      const data = await api({ cmd: 'state' });
      if(seq!==pvp.stateSeq)return;
      adopt(data);pvp.scope=data.scope||'';
      pvp.saved={};pvp.configs={};pvp.persisted={};
      Object.keys(MODES).forEach(kind=>{
        const saved=formConfig(kind,data.configs?.[kind]);pvp.saved[kind]={...saved};pvp.configs[kind]={...saved};pvp.persisted[kind]=!!data.configs?.[kind];
      });
      pvp.error = '';
    } catch (error) {
      if(seq!==pvp.stateSeq)return;
      pvp.loading = false;pvp.scope='';
      pvp.error = '读取战斗模块状态失败：' + error.message;
    }
    renderBoard();
    if (busy()) schedulePoll();
  }

  function options(list, value) {
    return list.map(([key, label]) => `<option value="${esc(key)}" ${String(key) === String(value) ? 'selected' : ''}>${esc(label)}</option>`).join('');
  }

  function field(label, control, hint = '', wide = false) {
    return `<label class="pvp-field${wide ? ' is-wide' : ''}"><span class="pvp-field-label">${esc(label)}</span>${control}${hint ? `<small>${esc(hint)}</small>` : ''}</label>`;
  }

  function check(key, title, hint, checked) {
    return `<label class="pvp-check"><input type="checkbox" data-pvp-field="${key}" ${checked ? 'checked' : ''}><span><strong>${esc(title)}</strong><small>${esc(hint)}</small></span></label>`;
  }

  function section(title,body,hint=''){
    return `<section class="pvp-section"><div class="pvp-section-title"><h3>${esc(title)}</h3>${hint?`<small>${esc(hint)}</small>`:''}</div>${body}</section>`;
  }
  const grid=fields=>`<div class="pvp-form-grid">${fields.join('')}</div>`;
  const note=(title,text)=>`<div class="pvp-note"><strong>${esc(title)}</strong><span>${esc(text)}</span></div>`;
  function number(key,value,min,max,placeholder=''){
    return `<input class="pvp-input" type="number" inputmode="numeric" step="1" min="${min}" max="${max}" data-pvp-field="${key}" value="${esc(value)}" ${placeholder?'placeholder="'+esc(placeholder)+'"':''}>`;
  }
  function waitField(c){return field('最长等待（秒）',number('max_seconds',c.max_seconds,0,1800),'0＝按原机制自动结束；可设 60–1800 秒，仅提前停止。');}
  function bossSettings(kind,c,head){
    const world=kind==='world';
    return `<section class="pvp-section pvp-boss-config pvp-boss-config-${kind}"><div class="pvp-section-title"><h3>挑战设置与执行方式</h3><small>${world?'实际档位、伤害及奖励以游戏服务器记录为准；可提前停止。':'进房后识别联盟阶数；可提前停止，不会延长官方等待。'}</small></div>${grid([head,waitField(c)])}<div class="pvp-switches pvp-boss-switches">${world?check('auto_boss','自动选档','按当前存档信息自动推荐档位。',c.auto_boss):''}${check('attack_target','按目标占比切换','关闭后不以目标伤害为切换点。',c.attack_target)}${check('idle_mode','挂机模式',c.damage_mode==='fixed'?'固定伤害模式会持续逐包提交所选值，不切换到挂机。':'开启时挂机与主动攻击互斥；未设目标则直接挂机。',c.idle_mode)}</div></section>`;
  }
  function worldForm(c) {
    const list=bossChoices();
    const boss=list.length?`<select class="pvp-input" data-pvp-field="boss_id">${options(list.map(x=>[x.id,x.name]),c.boss_id)}</select>`:`<input class="pvp-input" type="number" min="1" step="1" data-pvp-field="boss_id" value="${esc(c.boss_id)}">`;
    return bossSettings('world',c,field('目标首领',boss,'自动选档开启时为备选档位。'));
  }
  function unionForm(c) {
    return bossSettings('union',c,`<div class="pvp-field pvp-boss-current"><span class="pvp-field-label">当前首领</span><div class="pvp-boss-current-name">九灵元圣</div><small>进房后自动识别当前阶数，无需手填。</small></div>`);
  }
  function outputFields(kind,c){
    const union=kind==='union';
    const fixed=c.damage_mode==='fixed';
    const amount=fixed
      ? field('每包固定伤害（整数）',`<input class="pvp-input" type="number" inputmode="numeric" min="1" max="2147483647" step="1" required data-pvp-field="fixed_damage" value="${esc(c.fixed_damage)}">`,'每个伤害数据包提交同一整数值，不受随机倍率影响。')
      : field(c.damage_mode==='custom'?'每秒期望伤害（随机均值）':'随机兜底期望（仅缺少必要模型数据时使用）',`<input class="pvp-input" type="number" inputmode="decimal" min="0.000001" max="1000000000000000" step="any" data-pvp-field="expected_dps" value="${esc(c.expected_dps)}" ${union?'placeholder="按当前阶数自动计算"':'required'}>`,c.damage_mode==='custom'?(union?'留空则按当前阶数血量自动计算均值；实际每包在均值的 25%–175% 间随机。':'仅决定随机区间：实际每包在均值的 25%–175% 间随机，不是每包固定值。'):'仅当缺少客户端模型配置或角色面板 atk 时随机兜底；其他模型异常会停止上报并显示原因。');
    return [
      field('伤害策略',`<select class="pvp-input" data-pvp-field="damage_mode">${options([['model','面板估算模型'],['custom','自定义期望（随机区间）'],['fixed','固定伤害（每包同值）']],c.damage_mode)}</select>`,fixed?'固定模式优先于模型与随机期望。':c.damage_mode==='model'?'正常按面板估算；仅缺配置或 atk 时随机兜底，其他异常停止上报。':''),
      amount,
      field('目标伤害占比（%）',`<input class="pvp-input" type="number" inputmode="decimal" min="0.000001" max="100" step="any" required data-pvp-field="target_percent" value="${esc(c.target_percent)}">`,union?'原默认 0.2%，并非 20%。':'大于 0，不超过 100。')
    ];
  }
  const LIVE_FIELDS={expected_dps:'每秒期望伤害',target_percent:'目标伤害占比（%）'};
  function liveAvailability(kind){
    const r=pvp.record,l=r?.kind===kind&&r.busy?r.live_control:null;
    if(!l||!['number','string'].includes(typeof l.revision))return {r,l:null,fields:{}};
    const fields={};
    for(const key of Object.keys(LIVE_FIELDS)){
      const a=l.available?.[key];
      if(a&&[a.min,a.max,a.value].every(v=>typeof v==='number'&&Number.isFinite(v))&&a.min>0&&a.max>=a.min&&a.value>=a.min&&a.value<=a.max)fields[key]=a;
    }
    return {r,l,fields};
  }
  function liveDraft(kind){
    const {r,l,fields}=liveAvailability(kind);
    if(!l){pvp.liveDraft=null;return {r,l,fields,values:{}};}
    const stamp=String(r.id)+':'+String(l.revision);
    if(!pvp.liveDraft||pvp.liveDraft.stamp!==stamp){
      pvp.liveDraft={stamp,values:{}};pvp.adjustError='';
    }
    for(const key of Object.keys(LIVE_FIELDS)){
      if(!fields[key])delete pvp.liveDraft.values[key];
      else if(!Object.hasOwn(pvp.liveDraft.values,key))pvp.liveDraft.values[key]=String(fields[key].value);
    }
    return {r,l,fields,values:pvp.liveDraft.values};
  }
  function liveChanges(d){
    const changes={};
    for(const [key,a] of Object.entries(d.fields)){
      const raw=d.values[key],value=Number(raw);
      if(raw===''||!Number.isFinite(value)||value<a.min||value>a.max)return {changes:{},error:LIVE_FIELDS[key]+'超出本次可调范围。'};
      if(value!==a.value)changes[key]=value;
    }
    return {changes,error:''};
  }
  function renderOutputControls(kind){
    if(!['world','union'].includes(kind))return '';
    const running=busy(),same=running&&pvp.record?.kind===kind;
    if(!same){
      return `<section class="pvp-output-control pvp-section"><div class="pvp-section-title"><h3>输出调节</h3><small>${running?'其他任务执行中，结束后可编辑。':'与本页执行设置一同保存，确认开始挑战后生效。'}</small></div><fieldset class="pvp-output-form" ${running||pvp.loading?'disabled':''}><legend class="pvp-sr">输出调节参数</legend>${grid(outputFields(kind,config(kind)))}</fieldset></section>`;
    }
    const original=formConfig(kind,pvp.record?.options||config(kind)),draft=liveDraft(kind),{l,fields,values}=draft;
    const disabled=pvp.adjustBusy||!!l?.pending||stopping()||pvp.loading;
    const MODE_LABELS={model:'面板估算模型',custom:'自定义期望（随机区间）',fixed:'固定伤害（每包同值）'};
    const items=[field('伤害策略',`<input class="pvp-input" disabled value="${esc(MODE_LABELS[original.damage_mode]||MODE_LABELS.model)}">`,original.damage_mode==='fixed'?'每包固定提交所选整数，不支持本次随机改值。':'本次模式已固定。')];
    if(original.damage_mode==='fixed')items.push(field('每包固定伤害',`<input class="pvp-input" type="number" disabled value="${esc(original.fixed_damage)}">`,'本次固定值已确认，不能在线更改。'));
    for(const [key,label] of Object.entries(LIVE_FIELDS)){
      if(key==='expected_dps'&&original.damage_mode==='fixed')continue;
      const a=fields[key],inactive=l?.mode==='idle'||l?.status==='closed',v=a?values[key]:inactive?'':(l?.current?.[key]??original[key]);
      items.push(field(label,`<input class="pvp-input" type="number" inputmode="decimal" step="any" ${a?`data-pvp-live-field="${key}" min="${esc(a.min)}" max="${esc(a.max)}" required`:''} value="${esc(v)}" ${!a||disabled?'disabled':''}>`,a?'当前 '+formatNumber(a.value)+' · 可调上限 '+formatNumber(a.max):inactive?'已转挂机，不再主动攻击。':'配置参考 · 本次未开放即时调整。'));
    }
    const changes=liveChanges(draft),has=Object.keys(fields).length>0;
    const status=pvp.adjustError||changes.error||l?.message||(has?'仅在本次已确认范围内调整，不开启新挑战。':'等待已进房且可调整的执行状态；暂无可即时调整参数。');
    return `<section class="pvp-output-control pvp-section"><div class="pvp-section-title"><h3>输出调节</h3><small>本次挑战 · 仅已确认可调参数可生效，伤害模式下次调整。</small></div><fieldset class="pvp-output-form"><legend class="pvp-sr">本次输出调节</legend>${grid(items)}</fieldset><div class="pvp-adjust-actions"><small data-pvp-adjust-status role="status">${esc(status)}</small>${has?`<button type="button" class="lx-btn primary sm" data-pvp-adjust ${disabled||changes.error||!Object.keys(changes.changes).length?'disabled':''}>${l?.pending||pvp.adjustBusy?'等待应用…':'调整本次输出'}</button>`:''}</div></section>`;
  }
  function refreshAdjustStatus(){
    if(!board?.isConnected)return;
    const d=liveDraft(pvp.active),result=liveChanges(d);
    const btn=$('[data-pvp-adjust]',board),text=$('[data-pvp-adjust-status]',board);
    if(btn)btn.disabled=pvp.adjustBusy||!!d.l?.pending||stopping()||!d.l||!!result.error||!Object.keys(result.changes).length;
    if(text)text.textContent=pvp.adjustError||result.error||d.l?.message||'仅在本次已确认范围内调整，不开启新挑战。';
  }
  async function adjustLive(){
    const d=liveDraft(pvp.active),result=liveChanges(d);
    if(!d.l||pvp.adjustBusy||d.l.pending||stopping()||result.error||!Object.keys(result.changes).length)return;
    const lines=Object.entries(result.changes).map(([key,v])=>LIVE_FIELDS[key]+'：'+formatNumber(d.fields[key].value)+' → '+formatNumber(v));
    if(!await window.lyAsk('调整当前挑战输出？\n'+lines.join('\n')+'\n仅本次挑战生效，不修改已保存设置；不会开启新挑战。'))return;
    if(pvp.record?.id!==d.r.id||pvp.record?.live_control?.revision!==d.l.revision||!busy())return;
    const seq=pvp.stateSeq,scope=pvp.scope,id=d.r.id;
    pvp.adjustBusy=true;const adjustSeq=++pvp.adjustSeq;pvp.adjustError='';renderLiveBoard();
    try{
      const value=await api({cmd:'adjust',scope,id,confirm:true,revision:d.l.revision,params:result.changes});
      if(seq!==pvp.stateSeq||adjustSeq!==pvp.adjustSeq||scope!==pvp.scope||value.scope!==scope||pvp.record?.id!==id)return;
      adopt(value);
    }catch(error){if(seq===pvp.stateSeq)pvp.adjustError='未能确认调整：'+error.message;}
    finally{if(seq===pvp.stateSeq){pvp.adjustBusy=false;if(busy())renderLiveBoard();else renderBoard();schedulePoll();}}
  }
  function duelForm(c){
    return section('对战策略',grid([
      field('目标真人局数',number('matches',c.matches,1,200),'机器人局不计入真人局数。'),
      field('真人局策略',`<select class="pvp-input" data-pvp-field="human">${options(Object.entries(HUMAN_DUEL),c.human)}</select>`),
      field('机器人局策略',`<select class="pvp-input" data-pvp-field="robot">${options([['lose','判负'],['win','判胜（以服务器结算为准）']],c.robot)}</select>`)
    ]),'通常 12:00–14:00、19:00–21:00 开放；以游戏内为准。')+
    section('结束条件',(c.robot==='lose'?grid([field('机器人连续判负上限',number('robot_streak',c.robot_streak,1,7),'1–7 场，可提前停止，不得超过原保护上限。')]):'')+note('自动结束','完成指定真人局数、今日斗宠币额度已满，或达到所选连续判负上限时结束。'));
  }
  function brawlForm(c){
    const limits=[];
    if(['escape_load','escape_match'].includes(c.human))limits.push(field('连续逃跑上限',number('escape_limit',c.escape_limit,1,3),'1–3 次，不能提高原上限。逃跑可能被服务器判罚。'));
    if(c.robot==='lose')limits.push(field('机器人连续判负上限',number('robot_fail_streak',c.robot_fail_streak,1,4),'1–4 场，可提前停止，不得超过原保护上限。'));
    return section('对战策略',grid([
      field('目标匹配场数',number('matches',c.matches,1,200),'逃跑不计入已打场数。'),
      field('真人局策略',`<select class="pvp-input" data-pvp-field="human">${options(Object.entries(HUMAN_BRAWL),c.human)}</select>`,c.human==='normal'?'正常挂机需要游戏内已有宠物与符箓配置。':''),
      field('机器人局策略',`<select class="pvp-input" data-pvp-field="robot">${options([['lose','三小局判负'],['win','三小局判胜']],c.robot)}</select>`)
    ]),'通常 12:00–14:00、20:00–22:00 开放；以游戏内为准。')+
    section('结束条件',(limits.length?grid(limits):'')+note('自动结束','完成目标场数、乱斗币额度已满，或达到所选逃跑与连败上限时结束。'));
  }

  function renderForm(kind) {
    const c = config(kind);
    if (kind === 'world') return worldForm(c, busy());
    if (kind === 'union') return unionForm(c, busy());
    if (kind === 'duel') return duelForm(c);
    return brawlForm(c);
  }

  function renderRecord() {
    const r = pvp.record;
    if (!r) return '';
    const status = r.status || '';
    const tone = busy() ? 'is-running' : status === 'done' ? 'is-done' : status === 'stopped' ? 'is-stopped' : 'is-warn';
    const title = busy() ? `${r.label} · 执行中` : status === 'done' ? (['world', 'union'].includes(r.kind) ? `${r.label} · 本次执行已结束` : `${r.label} · 已结束`) : status === 'stopped' ? `${r.label} · 已请求停止` : `${r.label} · 未确认完成，需要核对`;
    return `<div class="pvp-record ${tone}" data-pvp-record data-pvp-status="${esc(status)}" role="status">
      <div class="pvp-record-mark"><i></i></div>
      <div class="pvp-record-copy"><strong>${esc(title)}</strong><p>${esc(r.message || '')}</p>${busy() && r.progress && r.progress !== r.message ? `<small>${esc(r.progress)}</small>` : ''}${status === 'done' ? '<small>这只是执行进程与回包记录，奖励与结算以游戏内记录为准。</small>' : ''}</div>
      ${busy()&&(!['world','union'].includes(r.kind)||r.kind!==pvp.active) ? `<button type="button" class="lx-btn outline sm pvp-stop" data-pvp-stop ${stopping() ? 'disabled' : ''}>${stop}${stopping() ? '正在停止…' : '停止本次'}</button>` : ''}
    </div>`;
  }

  const validNumber=v=>typeof v==='number'&&Number.isFinite(v)&&v>=0;
  const formatNumber=v=>validNumber(v)?v.toLocaleString('zh-CN',{maximumFractionDigits:2}):'—';
  function dataTime(value,active){
    if(!value)return '尚未收到数据';
    const stamp=Date.parse(value);if(!Number.isFinite(stamp))return '更新时间未知';
    const age=Math.max(0,Math.floor((Date.now()-stamp)/1000));
    const clock=new Date(stamp).toLocaleTimeString('zh-CN',{hour12:false});
    if(!active)return clock+' · 最后记录';
    return `${clock} · ${age>10?'数据可能陈旧（'+age+'秒前）':age+'秒前'}`;
  }
  function telemetryRankRows(rows,group){
    const selected=rows.filter(row=>row&&row.group===group);
    return `<div class="pvp-ranking-group">${group?`<strong class="pvp-ranking-heading">${group==='high'?'高战':'普通'}排行</strong>`:''}<div class="pvp-rank-scroll" data-pvp-rank-scroll="${group||'union'}">${selected.length?`<table class="pvp-rank-table"><thead><tr><th scope="col">名次</th><th scope="col">名字</th><th scope="col">伤害占比</th></tr></thead><tbody>${selected.map(row=>`<tr class="${row.is_self===true?'pvp-rank-self':''}"><td>${validNumber(row.rank)?formatNumber(row.rank):'—'}</td><td>${esc(row.name||'未返回名称')}${row.is_self===true?'<span class="pvp-self-chip">当前角色</span>':''}</td><td>${validNumber(row.percent)&&row.percent<=100?row.percent.toLocaleString('zh-CN',{maximumFractionDigits:6})+'%':'—'}</td></tr>`).join('')}</tbody></table>`:'<div class="pvp-rank-empty">暂无服务器排行数据</div>'}</div></div>`;
  }
  function renderTelemetry(kind){
    if(!['world','union'].includes(kind))return '';
    const r=pvp.record?.kind===kind?pvp.record:null,t=r?.telemetry,active=!!r?.busy;
    const hp=t?.hp,maximum=t?.hp_max,known=validNumber(hp)&&validNumber(maximum)&&maximum>0&&hp<=maximum;
    const rows=Array.isArray(t?.rankings)?t.rankings:[];
    const seen=validNumber(hp)||validNumber(maximum)||validNumber(t?.self_hit)||validNumber(t?.self_percent)||Number.isSafeInteger(t?.player_count)||rows.length>0;
    const selfRows=rows.filter(row=>row?.is_self===true);
    const selfKnown=selfRows.length>0;
    const percents=selfRows.map(row=>row.percent).filter(n=>validNumber(n)&&n<=100);
    const selfPercent=validNumber(t?.self_percent)&&t.self_percent<=100?t.self_percent:percents.length&&percents.every(n=>n===percents[0])?percents[0]:null;
    const percentText=validNumber(selfPercent)?selfPercent.toLocaleString('zh-CN',{maximumFractionDigits:6})+'%':'—';
    const count=Number.isSafeInteger(t?.player_count)&&t.player_count>=0?t.player_count:null;
    const groups=kind==='world'?['high','low'].map(group=>telemetryRankRows(rows,group)).join(''):telemetryRankRows(rows,null);
    const remaining=kind==='world'?document.querySelector('[data-boss-remaining]')?.dataset.bossRemaining:null;
    const idleHint=remaining==='0'?'剩余挑战为 0，无法进入挑战房间；刷新列表不会获得房间实时排行。':'尚未进入挑战房间；仅刷新列表或读取档位不会获得实时排行，开始挑战并实际进房后更新。';
    const heading=active?(seen?'接收房间实时战况':'正在执行 · 等待实际进房及服务器数据'):(seen?'上次房间记录 · 已停止更新':idleHint);
    const stopAction=active?`<button type="button" class="lx-btn outline sm pvp-stop" data-pvp-stop ${stopping()?'disabled':''}>${stop}${stopping()?'正在停止…':'停止本次'}</button>`:'';
    return `<section class="pvp-telemetry" aria-label="BOSS房间实时状态"><header class="pvp-telemetry-title"><div><h3 id="pvpTelemetryHeading">房间实时战况 / 输出排行 <span class="pvp-player-count" title="${esc(t?.count_at?dataTime(t.count_at,active):'尚未收到参战人数')}">${count==null?'参战人数 —':'当前 '+count+' 人参战'}</span></h3><small class="${active?'pvp-live-tag':''}">${esc(heading)}</small></div>${stopAction}</header>
      <div class="pvp-telemetry-metrics"><div class="pvp-health"><span>BOSS 血量</span><strong>${formatNumber(hp)} / ${formatNumber(maximum)}</strong>${known?`<progress max="${maximum}" value="${hp}" aria-label="当前BOSS血量"></progress>`:'<div class="pvp-health-empty" aria-hidden="true"></div>'}<small>${esc(t?.health_at?dataTime(t.health_at,active):'尚未收到血量数据')}</small></div>
      <div class="pvp-own-hit"><span>本人伤害占比</span><strong>${percentText}</strong><span class="pvp-self-output" title="${esc(t?.self_at?dataTime(t.self_at,active):'尚未收到本人输出')}">累计输出 ${formatNumber(t?.self_hit)}</span><small>${esc(t?.self_percent_at?dataTime(t.self_percent_at,active):selfKnown&&t?.rankings_at?dataTime(t.rankings_at,active):'尚未收到本人占比')}</small></div></div>
      <div class="pvp-rank-title"><strong>服务器返回排行</strong><small>${esc(t?.rankings_at?dataTime(t.rankings_at,active):'尚未收到排行')}</small></div>
      <p class="pvp-rank-note">仅显示服务器实际返回的伤害占比，非完整房员名单；未返回每人的绝对输出。${rows.length&&!selfKnown?' 本人名次尚未核实。':''}</p>
      <div class="pvp-rank-groups ${kind==='world'?'pvp-rank-groups-world':''}">${groups}</div>
    </section>`;
  }

  // Preserve scrollable nodes and focus while server timestamps and values change.
  // Replacing the entire board on every poll caused stale compositor layers during scroll.
  function syncLiveNode(old,next){
    if(!old||!next||old.nodeType!==next.nodeType||old.nodeName!==next.nodeName){if(old&&next)old.replaceWith(next.cloneNode(true));return;}
    if(old.nodeType===Node.TEXT_NODE){if(old.data!==next.data)old.data=next.data;return;}
    if(old.nodeType!==Node.ELEMENT_NODE)return;
    for(const attr of [...old.attributes])if(!next.hasAttribute(attr.name))old.removeAttribute(attr.name);
    for(const attr of [...next.attributes])if(old.getAttribute(attr.name)!==attr.value)old.setAttribute(attr.name,attr.value);
    const newer=[...next.childNodes],older=[...old.childNodes];
    for(let i=0;i<newer.length;i++){
      if(i<older.length)syncLiveNode(older[i],newer[i]);
      else old.append(newer[i].cloneNode(true));
    }
    for(let i=newer.length;i<older.length;i++)older[i].remove();
    if(old.matches('[data-pvp-live-field]')&&old.value!==next.value)old.value=next.value;
  }
  function renderLiveBoard(){
    if(!board?.isConnected)return;
    const body=$('.pvp-body',board),form=$('.pvp-form',board);
    if(!body||!form){renderBoard();return;}
    function update(selector,html,place){
      const old=$(selector,body);
      const template=document.createElement('template');template.innerHTML=html.trim();
      const next=template.content.firstElementChild;
      if(old&&next)syncLiveNode(old,next);
      else if(old)old.remove();
      else if(next)place(next);
    }
    update('.pvp-error',pvp.error?`<div class="pvp-error" role="alert">${esc(pvp.error)}</div>`:'',next=>body.prepend(next));
    update('.pvp-record',renderRecord(),next=>form.before(next));
    update('.pvp-telemetry',renderTelemetry(pvp.active),next=>form.after(next));
    update('.pvp-output-control',renderOutputControls(pvp.active),next=>body.append(next));
  }
  function renderBoard() {
    if (!board || !board.isConnected) return;
    const kind = pvp.active;
    if (!MODES[kind]) return;
    const lock = busy(),activeElement=document.activeElement,rankScroll=Object.fromEntries([...board.querySelectorAll('[data-pvp-rank-scroll]')].map(el=>[el.dataset.pvpRankScroll,el.scrollTop]));
    const main=board.closest('.lx-main'),mainScroll=main?.scrollTop||0;
    const focused=board.contains(activeElement)?(activeElement.dataset.pvpField?`[data-pvp-field="${activeElement.dataset.pvpField}"]`:['pvpStop','pvpSave','pvpReset','pvpStart'].find(k=>Object.hasOwn(activeElement.dataset,k))):null;
    board.innerHTML = `
      <header class="ref-card-head">
        <span class="ref-card-icon">${svg(MODES[kind].icon,16)}</span>
        <h1>${esc(MODES[kind].label)}</h1>${['world','union'].includes(kind)?'<button type="button" class="lx-btn outline sm pvp-telemetry-jump" data-pvp-jump>查看输出排行 ↓</button>':''}
      </header>
      <div class="pvp-body">
        ${pvp.error ? `<div class="pvp-error" role="alert">${esc(pvp.error)}</div>` : ''}
        ${pvp.loading ? '<div class="pvp-loading"><i></i>正在读取战斗配置…</div>' : ''}
        ${renderRecord()}
        <fieldset class="pvp-form" ${lock || pvp.loading ? 'disabled' : ''}>
          <legend class="pvp-sr">${esc(MODES[kind].label)}参数</legend>
          ${renderForm(kind)}
        </fieldset>
        ${renderTelemetry(kind)}
        ${renderOutputControls(kind)}
      </div>
      <footer class="pvp-foot">
        <div class="pvp-foot-copy"><strong data-pvp-save-status role="status">${esc(saveLabel())}</strong><span>${lock?'执行期间不能修改设置或启动另一项。':'保存只记录设置，不发送战斗请求；执行前仍需核对确认。'}</span></div>
        <div class="pvp-actions">
          <button type="button" class="lx-btn outline sm" data-pvp-reset ${lock || pvp.loading || pvp.saveBusy ? 'disabled' : ''}>恢复默认</button>
          <button type="button" class="lx-btn outline sm" data-pvp-save ${lock||pvp.loading||pvp.saveBusy||!pvp.scope||!canSave(kind)?'disabled':''}>保存设置</button>
          <button type="button" class="lx-btn primary sm pvp-go" data-pvp-start ${lock || pvp.loading || pvp.saveBusy ? 'disabled' : ''}>${play}核对并执行</button>
        </div>
      </footer>`;
    for(const list of board.querySelectorAll('[data-pvp-rank-scroll]'))list.scrollTop=rankScroll[list.dataset.pvpRankScroll]||0;if(main)main.scrollTop=mainScroll;
    if(focused){const sel=focused.startsWith('[')?focused:'[data-'+focused.replace(/[A-Z]/g,m=>'-'+m.toLowerCase())+']';const target=$(sel,board);if(target&&!target.disabled)target.focus({preventScroll:true});}
    pvp.layoutDirty=true;scheduleAnimation();
  }

  function describe(kind, c) {
    if (kind === 'world') {
      const list = bossChoices();
      const selected = list.find(x => String(x.id) === String(c.boss_id));
      const rows = [
        ['目标 Boss', c.auto_boss ? '自动推荐档位（备选：' + (selected ? selected.name : c.boss_id) + '）' : (selected ? selected.name + '（' + c.boss_id + '）' : '编号 ' + c.boss_id)],
        ['伤害策略', c.damage_mode === 'fixed' ? '固定伤害（每包同值）' : c.damage_mode === 'custom' ? '自定义期望（每包随机）' : '面板估算模型（仅缺少必要数据时随机兜底）'],
        ...(c.damage_mode === 'fixed' ? [['每包固定伤害', String(c.fixed_damage)]] : [['每秒期望伤害' + (c.damage_mode === 'custom' ? '（随机均值）' : '（仅缺少必要数据时使用的随机兜底值）'), c.expected_dps]]),
        ['目标占最大血量', c.target_percent + ' %'],
        ['目标切换点', c.damage_mode === 'fixed' ? '固定模式不按目标切换，持续提交固定值' : c.attack_target ? '以目标占比为切换点' : '不按目标切换'],
        ['挂机模式', c.damage_mode === 'fixed' ? '不适用（固定模式持续提交）' : c.idle_mode ? '开启' : '关闭'],
        ['最长等待', Number(c.max_seconds)===0?'自动按原机制结束':c.max_seconds+' 秒'],
      ];
      return rows;
    }
    if (kind === 'union') return [
      ['联盟阶数', '进入时自动识别'],
      ['伤害策略', c.damage_mode === 'fixed' ? '固定伤害（每包同值）' : c.damage_mode === 'custom' ? '自定义期望（每包随机）' : '面板估算模型（仅缺少必要数据时随机兜底）'],
      ...(c.damage_mode === 'fixed' ? [['每包固定伤害', String(c.fixed_damage)]] : [['每秒期望伤害' + (c.damage_mode === 'custom' ? '（随机均值）' : '（仅缺少必要数据时使用的随机兜底值）'), c.expected_dps === '' ? '留空，按当前阶数自动计算' : c.expected_dps]]),
      ['目标占最大血量', c.target_percent + ' %'],
      ['目标切换点', c.damage_mode === 'fixed' ? '固定模式不按目标切换，持续提交固定值' : c.attack_target ? '以目标伤害为切换点' : '不设切换点'],
      ['挂机模式', c.damage_mode === 'fixed' ? '不适用（固定模式持续提交）' : c.idle_mode ? '开启' : '关闭'],
      ['最长等待', Number(c.max_seconds)===0?'自动按原机制结束':c.max_seconds+' 秒'],
    ];
    if (kind === 'duel') return [
      ['目标真人局数', c.matches + ' 场（机器人局不计入）'], ['真人局策略', HUMAN_DUEL[c.human]], ['机器人局策略', c.robot === 'win' ? '判胜（由服务器判定）' : '判负'],...(c.robot==='lose'?[['机器人连续判负上限',c.robot_streak+' 场']]:[]),
    ];
    return [
      ['目标场数', c.matches + ' 场'], ['遇到真人', HUMAN_BRAWL[c.human]], ['机器人局策略', c.robot === 'win' ? '三小局直接判胜' : '三小局判负'],...(['escape_load','escape_match'].includes(c.human)?[['连续逃跑上限',c.escape_limit+' 次']]:[]),...(c.robot==='lose'?[['机器人连续判负上限',c.robot_fail_streak+' 场']]:[]),
    ];
  }

  function warning(kind) {
    if (kind === 'world') return '将进入真实世界 BOSS 房间并实际消耗挑战次数、上报伤害。即使脚本报告结算成功，奖励仍以游戏内记录为准；中途断开、超时或停止时可能已经产生伤害或占用次数。';
    if (kind === 'union') return '将进入当前联盟的真实联盟 BOSS 副本并按策略攻击。攻击会影响实际游戏记录；中途断开、未收到结算推送或停止时，已上报的伤害可能仍然生效，不能视为没有发生。';
    if (kind === 'duel') return '将真实参与斗神大会匹配并按所选策略投降、判负或等待。可能改变实际胜负、连败、段位或每日额度；判胜等策略只是本地预设，服务器可以作出不同判定。';
    return '将真实参与灵宠乱斗匹配。加载后逃跑、匹配逃跑、判负都可能被服务器记录或处罚，并影响真实角色记录；正常退出也不代表奖励已经到账。';
  }

  function renderConfirm() {
    if (!modal) return;
    const kind = pvp.active;
    const r = pvp.record;
    if (!pvp.modalOpen || !MODES[kind]) { modal.hidden = true; modal.innerHTML = ''; return; }
    const rows = describe(kind, config(kind));
    const retry = !!(r && r.status === 'incomplete');
    modal.hidden = false;
    modal.innerHTML = `<div class="pvp-confirm-card" role="dialog" aria-modal="true" aria-labelledby="pvpConfirmTitle">
      <div class="pvp-confirm-top"><span>${svg(MODES[kind].icon, 18)}真实游戏请求 · ${esc(MODES[kind].label)}</span><button type="button" class="pvp-x" data-pvp-cancel aria-label="关闭确认框">×</button></div>
      <div class="pvp-confirm-scroll">
        <h2 id="pvpConfirmTitle">${retry ? '核对上次结果后，再次真实执行？' : '确认开始真实执行？'}</h2>
        <p class="pvp-confirm-sub">仅使用工作台当前账号与存档；这是对游戏服务器的真实操作，不会在本地模拟结果。</p>
        ${retry ? `<div class="pvp-retry"><strong>上次执行未确认完成</strong><span>可能已有部分场次、伤害或奖励生效。请先到游戏内核对；只有再次提交才会发送新的真实请求，本模块不会自动重发。</span></div>` : ''}
        <dl class="pvp-review">${rows.map(([label, value]) => `<div><dt>${esc(label)}</dt><dd>${esc(value)}</dd></div>`).join('')}</dl>
        <div class="pvp-risk"><strong>执行前请确认</strong><p>${esc(warning(kind))}</p></div>
        <label class="pvp-ack"><input type="checkbox" data-pvp-ack ${pvp.ack ? 'checked' : ''}><span>${retry ? '我已先在游戏内核对了上次结果，理解本次会发送新的真实请求，仍确认提交本次设置。' : '我已核对当前账号、存档与以上全部选项，确认向游戏提交本次真实战斗。'}</span></label>
        <div class="pvp-confirm-error" role="alert"></div>
      </div>
      <div class="pvp-confirm-foot"><button type="button" class="lx-btn outline sm" data-pvp-cancel ${pvp.submitting ? 'disabled' : ''}>取消，不提交</button><button type="button" class="lx-btn primary sm pvp-confirm-go" data-pvp-confirm ${pvp.ack && !pvp.submitting ? '' : 'disabled'}>${pvp.submitting ? '正在提交…' : (retry ? '已核对，仍确认执行' : '确认并执行')}</button></div>
    </div>`;
  }

  function validateConfig(){
    const c=config(pvp.active);
    if(c.max_seconds!==undefined&&(!Number.isInteger(Number(c.max_seconds))||c.max_seconds===''||Number(c.max_seconds)<0||(Number(c.max_seconds)>0&&Number(c.max_seconds)<60)||Number(c.max_seconds)>1800))return '最长等待须填 0 或 60–1800 秒。';
    const invalid=[...board.querySelectorAll('.pvp-form input,.pvp-form select,.pvp-output-form input,.pvp-output-form select')].find(e=>!e.disabled&&!e.checkValidity());
    if(invalid){invalid.reportValidity();return '请检查输入范围。';}
    return '';
  }
  function openConfirm() {
    if (busy() || pvp.loading || pvp.saveBusy || !MODES[pvp.active]) return;
    const issue=validateConfig();if(issue){pvp.saveMessage=issue;renderSaveStatus();return;}
    pvp.ack = false;
    pvp.submitting = false;
    pvp.modalOpen = true;
    renderConfirm();
    const ack = $('[data-pvp-ack]', modal);
    if (ack) ack.focus();
  }

  function closeConfirm() {
    if (pvp.submitting) return;
    pvp.modalOpen = false;
    renderConfirm();
  }

  async function start() {
    if (pvp.submitting || pvp.ack !== true) return;
    pvp.submitting = true;const seq=pvp.stateSeq;
    renderConfirm();
    try {
      const response = await fetch('/api/bootstrap');
      const boot = await response.json();
      if (!response.ok) throw new Error('读取当前账号失败，请先在工作台完成登录与存档选择。');
      const s = boot && boot.routine_scope;
      const scope = s && s.active ? s.profile_id + ':' + s.slot : '';
      if (!scope) throw new Error('当前没有选中的真实账号存档，请先完成登录与存档选择。');
      if(seq!==pvp.stateSeq)return;
      if(pvp.scope!==scope){pvp.submitting=false;pvp.modalOpen=false;renderConfirm();await loadState();pvp.error='当前存档已变化，已重新读取设置，请再次核对。';renderBoard();return;}
      const result = await api({ cmd: 'start', scope, kind: pvp.active, params: config(pvp.active), confirm: true, acknowledge_unknown: !!(pvp.record && pvp.record.status === 'incomplete') });
      if(seq!==pvp.stateSeq)return;
      if(result.scope!==scope){pvp.submitting=false;pvp.modalOpen=false;renderConfirm();await loadState();return;}
      adopt(result);
      if(result.configs?.[pvp.active]){pvp.saved[pvp.active]=formConfig(pvp.active,result.configs[pvp.active]);pvp.persisted[pvp.active]=true;pvp.saveMessage='';}
      pvp.modalOpen = false;
      pvp.submitting = false;
      pvp.stopping = false;
      pvp.error = '';
      renderConfirm();
      renderBoard();
      if (busy()) schedulePoll();
    } catch (error) {
      if(seq!==pvp.stateSeq)return;
      pvp.submitting = false;
      const box = modal && $('.pvp-confirm-error', modal);
      if (box) box.textContent = error.message;
      renderConfirm();
      if (box) $('.pvp-confirm-error', modal).textContent = error.message;
      try { const data=await api({cmd:'state'});if(seq===pvp.stateSeq&&data.scope===pvp.scope){adopt(data);renderBoard();if(busy())schedulePoll();} } catch (_) { /* original message wins */ }
    }
  }

  async function stopJob() {
    const r = pvp.record;
    if (!r || !r.busy || stopping()) return;
    pvp.stopping = true;pvp.adjustSeq++;const seq=pvp.stateSeq,scope=pvp.scope;
    renderBoard();
    try {
      const result=await api({cmd:'stop',id:r.id});if(seq!==pvp.stateSeq||result.scope!==scope)return;adopt(result);
      pvp.error = '';
    } catch (error) {
      if(seq!==pvp.stateSeq)return;
      pvp.error = '停止请求失败：' + error.message;
    }
    pvp.stopping = false;
    renderBoard();
    if (busy()) schedulePoll();
  }

  function onBoardInput(event) {
    const live=event.target.closest('[data-pvp-live-field]');
    if(live&&board?.contains(live)){
      const d=liveDraft(pvp.active),key=live.dataset.pvpLiveField;
      if(d.fields[key]&&!pvp.adjustBusy&&!d.l?.pending&&!stopping()){d.values[key]=live.value;pvp.adjustError='';refreshAdjustStatus();}
      return;
    }
    const el = event.target.closest('[data-pvp-field]');
    if (!el || !board || !board.contains(el)) return;
    const c = config(pvp.active);
    const key = el.dataset.pvpField;
    c[key] = el.type === 'checkbox' ? el.checked : el.value;
    pvp.saveMessage='';
    if(event.type==='change'&&['human','robot','damage_mode'].includes(key)){renderBoard();return;}
    renderSaveStatus();
  }

  function onBoardClick(event) {
    const target = event.target.closest('button');
    if (!target || !board || !board.contains(target) || target.disabled) return;
    if (target.dataset.pvpAdjust !== undefined) { void adjustLive();return; }
    if (target.dataset.pvpJump !== undefined) { const main=board.closest('.lx-main'),room=$('.pvp-telemetry',board),nav=$('.pvp-page-switch',board.parentElement);if(main&&room)main.scrollTop+=room.getBoundingClientRect().top-main.getBoundingClientRect().top-(nav&&!nav.hidden?nav.offsetHeight+8:0)-12;return; }
    if (target.dataset.pvpReset !== undefined) {
      if (busy()||pvp.saveBusy) return;
      pvp.configs[pvp.active] = defaults(pvp.active);
      pvp.saveMessage='已恢复原默认值，保存后生效于下次打开';
      renderBoard();
      return;
    }
    if(target.dataset.pvpSave!==undefined){void saveConfig();return;}
    if (target.dataset.pvpStart !== undefined) { openConfirm(); return; }
    if (target.dataset.pvpStop !== undefined) { void stopJob(); }
  }

  function bindBoard() {
    board.addEventListener('input', onBoardInput);
    board.addEventListener('change', onBoardInput);
    board.addEventListener('click', onBoardClick);
  }

  const supportTitles={world:'房间与档位查询',union:'联盟首领资料',duel:'对战记录',brawl:'乱斗商店与记录'};
  function layoutPvpPages(){
    if(!board?.isConnected)return;
    const inner=board.parentElement,main=board.closest('.lx-main');
    if(!inner||!main)return;
    let nav=$('.pvp-page-switch',inner);
    if(!nav){
      nav=document.createElement('nav');nav.className='pvp-page-switch';nav.setAttribute('aria-label','挂机对战页面切换');nav.hidden=true;
      nav.addEventListener('click',event=>{
        const target=event.target.closest('button');
        if(!target||target.disabled)return;
        if(target.dataset.pvpPageStop!==undefined){void stopJob();return;}
        if(!['battle','support'].includes(target.dataset.pvpPage))return;
        pvp.page=target.dataset.pvpPage;main.scrollTop=0;layoutPvpPages();
      });
      inner.prepend(nav);
    }
    const support=[...inner.children].filter(el=>el!==board&&el!==nav);
    for(const child of support)if(child.matches('.lx-board'))child.classList.add('pvp-support-board');
    // Measure the natural height in a single layout pass before choosing paging.
    // These attribute changes are synchronous, never paint an intermediate hidden state.
    const oldScroll=main.scrollTop,sizeKey=main.clientWidth+':'+main.clientHeight;
    if(pvp.layoutDirty||nav.dataset.size!==sizeKey||!Object.hasOwn(nav.dataset,'split')){
      for(const el of [board,...support])el.classList.remove('pvp-page-hidden');
      nav.hidden=true;
      const height=[board,...support].reduce((sum,el)=>{
        const box=el.getBoundingClientRect(),css=getComputedStyle(el);
        return sum+box.height+(parseFloat(css.marginTop)||0)+(parseFloat(css.marginBottom)||0);
      },0);
      const padding=getComputedStyle(main),available=main.clientHeight-(parseFloat(padding.paddingTop)||0)-(parseFloat(padding.paddingBottom)||0);
      nav.dataset.split=String(support.length>0&&available>0&&height>available+12);
      nav.dataset.size=sizeKey;pvp.layoutDirty=false;
    }
    const split=nav.dataset.split==='true';
    inner.classList.toggle('pvp-paged',split);
    if(!split){nav.hidden=true;for(const el of [board,...support])el.classList.remove('pvp-page-hidden');return;}
    nav.hidden=false;
    board.classList.toggle('pvp-page-hidden',pvp.page==='support');
    for(const el of support)el.classList.toggle('pvp-page-hidden',pvp.page!=='support');
    const running=busy(),toolbarStop=running&&pvp.page==='support';
    const key=JSON.stringify([pvp.active,pvp.page,toolbarStop,stopping()]);
    if(nav.dataset.key!==key){
      nav.dataset.key=key;
      nav.innerHTML=`<div class="pvp-page-tabs" role="group" aria-label="页面"><button type="button" data-pvp-page="battle" aria-pressed="${pvp.page==='battle'}">‹ ${['world','union'].includes(pvp.active)?'战况与设置':'对战设置'}</button><button type="button" data-pvp-page="support" aria-pressed="${pvp.page==='support'}">${esc(supportTitles[pvp.active])} ›</button></div>${toolbarStop?`<button type="button" class="lx-btn outline sm pvp-stop" data-pvp-page-stop ${stopping()?'disabled':''}>${stop}${stopping()?'正在停止…':'停止本次'}</button>`:''}`;
    }
    if(main.scrollTop!==oldScroll)main.scrollTop=oldScroll;
  }
  function ensureMounted() {
    const route = routeKind();
    const kind = route;
    const inner = $('#lxApp .lx-main-inner');
    const existing = document.getElementById('pvpSuite');
    if (!kind || !inner) {
      if (existing) existing.remove();
      inner?.querySelector('.pvp-page-switch')?.remove();
      inner?.classList.remove('pvp-paged');
      for(const el of inner?.querySelectorAll('.pvp-page-hidden')||[])el.classList.remove('pvp-page-hidden');
      if (pvp.modalOpen && !busy()) closeConfirm();
      pvp.lastRoute = route;
      return;
    }
    if (existing && existing.isConnected) {layoutPvpPages();return;}
    if (pvp.lastRoute !== route) {
      pvp.active = kind;pvp.saveMessage='';pvp.page='battle';
      pvp.lastRoute = route;
    }
    if (!MODES[pvp.active]) pvp.active = kind;
    if (!pvp.configs[pvp.active]) {
      // Initially meta may still be loading; defaults are re-read once it arrives.
      pvp.configs[pvp.active] = defaults(pvp.active);
    }
    board = document.createElement('section');
    board.id = 'pvpSuite';
    board.className = 'lx-board pvp-board';
    board.setAttribute('aria-label', MODES[kind].label + '设置');
    inner.prepend(board);
    for(const host of [...inner.children].filter(e=>e!==board&&e.matches('.lx-board'))){
      host.classList.add('pvp-support-board');const head=host.querySelector('.ref-card-head');
      if(head){head.classList.remove('group-card-head');const h=head.querySelector('h1');if(h)h.textContent=supportTitles[kind];}
    }
    bindBoard();
    renderBoard();
    layoutPvpPages();
    scheduleAnimation();
  }

  function scheduleAnimation() {
    if (scheduled) return;
    scheduled = true;
    requestAnimationFrame(() => { scheduled = false; ensureMounted(); });
  }

  function init() {
    modal = document.createElement('div');
    modal.id = 'pvpConfirm';
    modal.className = 'pvp-confirm-layer';
    modal.hidden = true;
    modal.addEventListener('click', event => {
      const target = event.target;
      if (target === modal) { closeConfirm(); return; }
      if (target.closest('[data-pvp-cancel]')) { closeConfirm(); return; }
      if (target.closest('[data-pvp-confirm]')) { void start(); }
    });
    modal.addEventListener('change', event => {
      const ack = event.target.closest('[data-pvp-ack]');
      if (!ack) return;
      pvp.ack = ack.checked;
      const button = $('[data-pvp-confirm]', modal);
      if (button) button.disabled = !pvp.ack || pvp.submitting;
    });
    modal.addEventListener('keydown', event => { if (event.key === 'Escape') closeConfirm(); });
    document.body.appendChild(modal);
    const app = document.getElementById('lxApp');
    if (app) new MutationObserver(scheduleAnimation).observe(app, { childList: true, subtree: true });
    window.addEventListener('resize',scheduleAnimation);
    window.addEventListener('hashchange', ensureMounted);
    window.addEventListener('popstate', ensureMounted);
    window.addEventListener('ly-scope-reset',()=>{pvp.scope='';pvp.configs={};pvp.saved={};pvp.persisted={};pvp.record=null;pvp.stopping=false;pvp.submitting=false;pvp.modalOpen=false;renderConfirm();void loadState();});
    ensureMounted();
    void loadState();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
