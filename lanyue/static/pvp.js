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
    surrender: '真人 3–6 秒投降（默认）',
    wait: '备用方案 1：等对手退出',
    instant: '开局 1–3 秒报失败（测试策略）',
    hybrid: '混合：等对手退出 + 帧血量',
  };
  const HUMAN_BRAWL = {
    escape_load: '进房加载后逃跑，最多 3 次（默认）',
    escape_match: '匹配阶段直接逃跑，最多 3 次',
    robot_only: '遇到真人立即退出并停止',
    normal: '正常挂机（真人场不主动逃跑）',
  };

  const pvp = {
    active: '', lastRoute: '', meta: null, record: null, configs: {}, loading: true, error: '',
    timer: null, polling: false, submitting: false, stopping: false, ack: false, modalOpen: false,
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
      return { boss_id: String(choice ? choice.id : '960101'), damage_mode: 'model', expected_dps: '300000', target_percent: '5.05', auto_boss: true, attack_target: true, idle_mode: false };
    }
    if (kind === 'union') return { damage_mode: 'model', expected_dps: '', target_percent: '0.2', attack_target: true, idle_mode: false };
    if (kind === 'duel') return { matches: '7', human: 'surrender', robot: 'lose' };
    return { matches: '4', human: 'escape_load', robot: 'lose' };
  }

  function config(kind) {
    if (!pvp.configs[kind]) pvp.configs[kind] = defaults(kind);
    return pvp.configs[kind];
  }

  function busy() { return !!(pvp.record && pvp.record.busy); }

  function adopt(data) {
    if (data && data.meta && data.meta.world && data.meta.union) pvp.meta = data.meta;
    pvp.record = data && data.record ? data.record : null;
    pvp.loading = false;
  }

  function schedulePoll() {
    if (pvp.timer || !busy()) return;
    pvp.timer = setTimeout(async () => {
      pvp.timer = null;
      try {
        adopt(await api({ cmd: 'poll', id: pvp.record && pvp.record.id }));
        pvp.error = '';
      } catch (error) {
        pvp.error = '刷新战斗进度失败：' + error.message;
      }
      renderBoard();
      if (busy()) schedulePoll();
    }, 1000);
  }

  async function loadState() {
    try {
      const data = await api({ cmd: 'state' });
      adopt(data);
      const choices = bossChoices();
      if (choices.length >= 2 && pvp.configs.world && pvp.configs.world.boss_id === '960101') {
        pvp.configs.world.boss_id = String(choices[choices.length - 2].id);
      }
      pvp.error = '';
      Object.keys(MODES).forEach(kind => { if (!pvp.configs[kind]) pvp.configs[kind] = defaults(kind); });
    } catch (error) {
      pvp.loading = false;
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

  function worldForm(c, lock) {
    const list = bossChoices();
    let boss;
    if (list.length) {
      boss = `<select class="pvp-input" data-pvp-field="boss_id" aria-label="世界BOSS目标">${options(list.map(x => [x.id, x.name]), c.boss_id)}</select>`;
    } else {
      boss = `<input class="pvp-input" type="number" min="1" step="1" data-pvp-field="boss_id" value="${esc(c.boss_id)}" aria-label="世界BOSS目标编号">`;
    }
    return `
      <p class="pvp-lead">进入存活的房间；<strong>自动选档</strong>关闭时使用所选目标。面板策略按当前数据估算，不保证奖励或排名。</p>
      <div class="pvp-form-grid">
        ${field('目标 Boss', boss, '若开启自动选档，由面板战力决定实际目标。')}
        ${field('伤害策略', `<select class="pvp-input" data-pvp-field="damage_mode" aria-label="伤害策略">${options([['model', '面板估算模型（默认）'], ['custom', '自定义/随机期望伤害']], c.damage_mode)}</select>`, '选自定义时按随机期望伤害估算。')}
        ${field('每秒期望伤害', `<input class="pvp-input" type="number" inputmode="decimal" step="any" min="0" data-pvp-field="expected_dps" value="${esc(c.expected_dps)}" aria-label="每秒期望伤害">`, '默认 300000；模型模式也用作兜底。')}
        ${field('目标占最大血量 (%)', `<input class="pvp-input" type="number" inputmode="decimal" step="any" min="0" max="100" data-pvp-field="target_percent" value="${esc(c.target_percent)}" aria-label="目标占比">`, '须大于 0 且不超过 100。')}
      </div>
      <div class="pvp-switches">
        ${check('auto_boss', '按面板战力自动选档', '按当前角色面板战力选择档位，默认开启。', c.auto_boss)}
        ${check('attack_target', '以目标占比作为切换点', '关闭后不按目标伤害切换。', c.attack_target)}
        ${check('idle_mode', '开启挂机模式', '有目标时达标后切换；未设目标则进房直接挂机。', c.idle_mode)}
      </div>`;
  }

  function unionForm(c, lock) {
    return `
      <p class="pvp-lead">联盟 BOSS · 九灵元圣。进入时自动识别联盟当前阶数并按该阶最大血量计算，不在页面手填阶数。</p>
      <div class="pvp-form-grid">
        ${field('伤害策略', `<select class="pvp-input" data-pvp-field="damage_mode" aria-label="联盟BOSS伤害策略">${options([['model', '面板估算模型（默认）'], ['custom', '自定义/随机期望伤害']], c.damage_mode)}</select>`, '选自定义时按随机期望伤害估算。')}
        ${field('每秒期望伤害', `<input class="pvp-input" type="number" inputmode="decimal" step="any" min="0" data-pvp-field="expected_dps" value="${esc(c.expected_dps)}" placeholder="留空：按阶数自动计算" aria-label="联盟BOSS每秒期望伤害">`, '可留空；填写时须大于 0。')}
        ${field('目标占最大血量 (%)', `<input class="pvp-input" type="number" inputmode="decimal" step="any" min="0" max="100" data-pvp-field="target_percent" value="${esc(c.target_percent)}" aria-label="联盟BOSS目标占比">`, '默认 0.2%，并非 20%。')}
      </div>
      <div class="pvp-switches">
        ${check('attack_target', '使用目标伤害作为切换点', '关闭后不按目标伤害切换。', c.attack_target)}
        ${check('idle_mode', '开启挂机模式', '达到目标后按挂机模式继续；未攻击目标则直接挂机。', c.idle_mode)}
      </div>`;
  }

  function duelForm(c) {
    return `
      <p class="pvp-lead">真实参与斗神大会。真人局默认加载完成后随机 3–6 秒投降；机器人默认三小局判负。开放时段与结算由游戏服务器决定，通常为每日 12:00–14:00、19:00–21:00。</p>
      <div class="pvp-form-grid">
        ${field('目标真人局数', `<input class="pvp-input" type="number" inputmode="numeric" step="1" min="1" max="200" data-pvp-field="matches" value="${esc(c.matches)}" aria-label="斗神目标真人局数">`, '默认 7 场；机器人局不计入真人局数。')}
        ${field('真人局策略', `<select class="pvp-input" data-pvp-field="human" aria-label="真人局策略">${options(Object.entries(HUMAN_DUEL), c.human)}</select>`, '策略会产生真实的胜负/连败结算。')}
        ${field('机器人局策略', `<select class="pvp-input" data-pvp-field="robot" aria-label="机器人局策略">${options([['lose', '判负（连续失败 7 场停止，默认）'], ['win', '判胜（线上以服务器判定为准）']], c.robot)}</select>`, '机器人局采用的对战策略。')}
      </div>
      <div class="pvp-note"><strong>结束条件</strong><span>完成目标真人局数、今日斗宠币额度已满、或触发所选机器人连败停止条件时，本次执行结束并断开连接。</span></div>`;
  }

  function brawlForm(c) {
    return `
      <p class="pvp-lead">真实参与灵宠乱斗。默认在进房加载完成后断开重连来跳过真人，最多 3 次；机器人默认三小局直接判负。逃跑可能被服务器判罚，请先核对策略。开放时段通常为每日 12:00–14:00、20:00–22:00。</p>
      <div class="pvp-form-grid">
        ${field('目标匹配场数', `<input class="pvp-input" type="number" inputmode="numeric" step="1" min="1" max="200" data-pvp-field="matches" value="${esc(c.matches)}" aria-label="灵宠乱斗目标场数">`, '默认 4 场；逃跑不占已打场数。')}
        ${field('遇到真人时的策略', `<select class="pvp-input" data-pvp-field="human" aria-label="灵宠乱斗真人策略">${options(Object.entries(HUMAN_BRAWL), c.human)}</select>`, '前两项逃跑上限为 3 次；正常挂机仍需指定宠物/符箓配置。')}
        ${field('机器人局策略', `<select class="pvp-input" data-pvp-field="robot" aria-label="灵宠乱斗机器人策略">${options([['lose', '判负（连续失败 4 场停止，默认）'], ['win', '判胜（三小局直接判胜）']], c.robot)}</select>`, '判负会实际提交三小局失败；请确认符合你的目标。')}
      </div>
      <div class="pvp-note"><strong>结束条件</strong><span>完成目标场数、今日乱斗币额度已满、连续逃跑达到上限、或机器人连败达到停止条件时，本次执行结束。</span></div>`;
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
      ${busy() ? `<button type="button" class="lx-btn outline sm pvp-stop" data-pvp-stop ${pvp.stopping ? 'disabled' : ''}>${stop}${pvp.stopping ? '正在停止…' : '停止本次'}</button>` : ''}
    </div>`;
  }

  function renderBoard() {
    if (!board || !board.isConnected) return;
    const kind = pvp.active;
    if (!MODES[kind]) return;
    const lock = busy();
    board.innerHTML = `
      <header class="ref-card-head">
        <span class="ref-card-icon">${svg(MODES[kind].icon,16)}</span>
        <h1>${kind==='world'?'BOSS挑战':esc(MODES[kind].label)}</h1>
      </header>
      <div class="pvp-body">
        ${pvp.error ? `<div class="pvp-error" role="alert">${esc(pvp.error)}</div>` : ''}
        ${pvp.loading ? '<div class="pvp-loading"><i></i>正在读取战斗配置…</div>' : ''}
        ${renderRecord()}
        <fieldset class="pvp-form" ${lock || pvp.loading ? 'disabled' : ''}>
          <legend class="pvp-sr">${esc(MODES[kind].label)}参数</legend>
          ${renderForm(kind)}
        </fieldset>
      </div>
      <footer class="pvp-foot">
        <span>${lock ? '正在执行；结束或停止前不能修改选项或启动另一项。' : '确认后会真实连接游戏服务器；胜负、次数、扣罚与奖励以游戏内记录为准。'}</span>
        <div class="pvp-actions">
          <button type="button" class="lx-btn outline sm" data-pvp-reset ${lock || pvp.loading ? 'disabled' : ''}>恢复本项默认</button>
          <button type="button" class="lx-btn primary sm pvp-go" data-pvp-start ${lock || pvp.loading ? 'disabled' : ''}>${play}核对并执行</button>
        </div>
      </footer>`;
  }

  function describe(kind, c) {
    if (kind === 'world') {
      const list = bossChoices();
      const selected = list.find(x => String(x.id) === String(c.boss_id));
      const rows = [
        ['目标 Boss', c.auto_boss ? '自动按面板战力选档（备选：' + (selected ? selected.name : c.boss_id) + '）' : (selected ? selected.name + '（' + c.boss_id + '）' : '编号 ' + c.boss_id)],
        ['伤害策略', c.damage_mode === 'custom' ? '自定义/随机期望伤害（--mock-damage）' : '面板估算模型（兜底期望伤害）'],
        ['每秒期望伤害', c.expected_dps],
        ['目标占最大血量', c.target_percent + ' %'],
        ['目标切换点', c.attack_target ? '以目标占比为切换点' : '不以目标占比切换（--no-target）'],
        ['挂机模式', c.idle_mode ? '开启（--idle-mode）' : '关闭'],
      ];
      return rows;
    }
    if (kind === 'union') return [
      ['联盟阶数', '进入时自动识别'],
      ['伤害策略', c.damage_mode === 'custom' ? '自定义/随机期望伤害（--mock-damage）' : '面板估算模型'],
      ['每秒期望伤害', c.expected_dps === '' ? '留空，按当前阶数自动计算' : c.expected_dps],
      ['目标占最大血量', c.target_percent + ' %'],
      ['目标切换点', c.attack_target ? '以目标伤害为切换点' : '不设切换点（--no-target）'],
      ['挂机模式', c.idle_mode ? '开启（--idle-mode）' : '关闭'],
    ];
    if (kind === 'duel') return [
      ['目标真人局数', c.matches + ' 场（机器人局不计入）'], ['真人局策略', HUMAN_DUEL[c.human]], ['机器人局策略', c.robot === 'win' ? '判胜（线上由服务器判定）' : '判负；机器人连续失败 7 场停止'],
    ];
    return [
      ['目标场数', c.matches + ' 场'], ['遇到真人', HUMAN_BRAWL[c.human]], ['机器人局策略', c.robot === 'win' ? '三小局直接判胜' : '三小局判负；连续失败 4 场停止'],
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

  function openConfirm() {
    if (busy() || pvp.loading || !MODES[pvp.active]) return;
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
    pvp.submitting = true;
    renderConfirm();
    try {
      const response = await fetch('/api/bootstrap');
      const boot = await response.json();
      if (!response.ok) throw new Error('读取当前账号失败，请先在工作台完成登录与存档选择。');
      const s = boot && boot.routine_scope;
      const scope = s && s.active ? s.profile_id + ':' + s.slot : '';
      if (!scope) throw new Error('当前没有选中的真实账号存档，请先完成登录与存档选择。');
      const result = await api({ cmd: 'start', scope, kind: pvp.active, params: config(pvp.active), confirm: true, acknowledge_unknown: !!(pvp.record && pvp.record.status === 'incomplete') });
      adopt(result);
      pvp.modalOpen = false;
      pvp.submitting = false;
      pvp.stopping = false;
      pvp.error = '';
      renderConfirm();
      renderBoard();
      if (busy()) schedulePoll();
    } catch (error) {
      pvp.submitting = false;
      const box = modal && $('.pvp-confirm-error', modal);
      if (box) box.textContent = error.message;
      renderConfirm();
      if (box) $('.pvp-confirm-error', modal).textContent = error.message;
      try { adopt(await api({ cmd: 'state' })); renderBoard(); if (busy()) schedulePoll(); } catch (_) { /* original message wins */ }
    }
  }

  async function stopJob() {
    const r = pvp.record;
    if (!r || !r.busy || pvp.stopping) return;
    pvp.stopping = true;
    renderBoard();
    try {
      adopt(await api({ cmd: 'stop', id: r.id }));
      pvp.error = '';
    } catch (error) {
      pvp.error = '停止请求失败：' + error.message;
    }
    pvp.stopping = false;
    renderBoard();
    if (busy()) schedulePoll();
  }

  function onBoardInput(event) {
    const el = event.target.closest('[data-pvp-field]');
    if (!el || !board || !board.contains(el)) return;
    const c = config(pvp.active);
    const key = el.dataset.pvpField;
    c[key] = el.type === 'checkbox' ? el.checked : el.value;
  }

  function onBoardClick(event) {
    const target = event.target.closest('button');
    if (!target || !board || !board.contains(target) || target.disabled) return;
    if (target.dataset.pvpReset !== undefined) {
      if (busy()) return;
      pvp.configs[pvp.active] = defaults(pvp.active);
      renderBoard();
      return;
    }
    if (target.dataset.pvpStart !== undefined) { openConfirm(); return; }
    if (target.dataset.pvpStop !== undefined) { void stopJob(); }
  }

  function bindBoard() {
    board.addEventListener('input', onBoardInput);
    board.addEventListener('change', onBoardInput);
    board.addEventListener('click', onBoardClick);
  }

  function ensureMounted() {
    const route = routeKind();
    const kind = route;
    const inner = $('#lxApp .lx-main-inner');
    const existing = document.getElementById('pvpSuite');
    if (!kind || !inner) {
      if (existing) existing.remove();
      if (pvp.modalOpen && !busy()) closeConfirm();
      pvp.lastRoute = route;
      return;
    }
    if (existing && existing.isConnected) return;
    if (pvp.lastRoute !== route) {
      pvp.active = kind;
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
    bindBoard();
    renderBoard();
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
    window.addEventListener('hashchange', ensureMounted);
    window.addEventListener('popstate', ensureMounted);
    ensureMounted();
    void loadState();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
