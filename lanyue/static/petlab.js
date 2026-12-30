(function () {
  'use strict';
  const ROUTE = 'quick';
  const RANGES = [
    ['hp', '生命资质', 400, 560, 0, 100000], ['atk', '攻击资质', 400, 470, 0, 100000],
    ['def', '防御资质', 400, 490, 0, 100000], ['rehp', '回血资质', 400, 540, 0, 100000],
    ['phy', '体质', 2, 4, 0, 100], ['bone', '根骨', 2, 4, 0, 100], ['cap', '潜力', 2, 4, 0, 100],
    ['star', '星级', 1, 6, 1, 6], ['sex', '性别 1公／2母', 1, 2, 1, 2],
  ];
  const STAGES = [[10001, '御马监 · 天马'], [10002, '御花园 · 灵花'], [10003, '阆风幽境 · 白虎'], [10004, '翠竹径 · 熊猫']];
  const GOURDS = [[101017001, '木灵葫芦'], [101017002, '火灵葫芦'], [101017003, '紫金葫芦'], [101017004, '灵金葫芦'], [101017005, '青篁葫芦']];
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  function defaults() {
    const ranges = {};
    for (const [key, , lo, hi] of RANGES) ranges[key] = [String(lo), String(hi)];
    return { stage: '10001', gourd: '101017001', total: '20', per_stage: '20', keep_total: '', max_attempts: '', ranges };
  }
  const S = {
    config: defaults(), record: null, loading: true, busy: false, submitting: false, ack: false, modalOpen: false,
    error: '', timer: null, seq: 0,
  };
  const $ = (q, root = document) => root.querySelector(q);
  const opts = (rows, value) => rows.map(([v, label]) => `<option value="${esc(v)}"${String(v) === String(value) ? ' selected' : ''}>${esc(label)}</option>`).join('');
  function api(path, body) {
    return fetch(path, body === undefined ? { cache: 'no-store' } : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
      .then(async r => { const d = await r.json(); if (!r.ok || d.error) throw new Error(d.error?.message || '请求未完成。'); return d; });
  }
  function route() {
    const top = location.hash.replace(/^#\/?/, '').split('/')[0].split('?')[0];
    // 游戏页的子页签是前端状态，不改 hash；以工作台自己的当前页标记为准。
    return top === 'fun' && document.querySelector('#lxApp [data-game-tab="quick"][aria-current="page"], #lxApp [data-nav-leaf="quick"][aria-current="page"]') ? 'quick' : '';
  }
  function adopt(d, fromPoll = false) {
    if (!fromPoll) {
      // 新的 state/start/stop 回包比在途的旧轮询更新；作废旧回包并取消悬挂定时器。
      S.seq += 1;
      clearTimeout(S.timer);
      S.timer = null;
    }
    S.record = d.record || null;
    S.loading = false;
    S.busy = !!(S.record && S.record.busy);
    S.error = '';
    draw();
    if (S.busy) schedule();
  }
  function load() {
    api('/api/petlab', { cmd: 'state' }).then(adopt).catch(e => { S.loading = false; S.error = e.message; draw(); });
  }
  function schedule() {
    if (!S.busy || S.timer) return;
    const seq = S.seq;
    S.timer = setTimeout(async () => {
      S.timer = null;
      if (seq !== S.seq || !S.busy || !S.record) return;
      try {
        const d = await api('/api/petlab', { cmd: 'poll', id: S.record.id });
        if (seq !== S.seq || !S.busy) return;
        S.error = '';
        adopt(d, true);
      } catch (e) {
        if (seq !== S.seq || !S.busy) return;
        S.error = e.message;
        draw();
        schedule();
      }
    }, 850);
  }
  function statusMeta(r) {
    if (r.status === 'done') return ['done', '已结束 · 请以游戏内结果为准'];
    if (r.status === 'stopped') return ['stopped', '已请求停止 · 可能已有生效'];
    if (r.status === 'incomplete') return ['warn', '未确认完成 · 先核对游戏'];
    if (r.status === 'starting') return ['running', '准备中'];
    return ['running', '正在捕捉'];
  }
  function recordBanner() {
    const r = S.record;
    if (!r) return '';
    const [tone, tag] = statusMeta(r);
    const stop = r.busy ? '<button type="button" class="lx-btn outline sm" data-dpet-stop>停止本次</button>' : '';
    return `<div class="dpet-record dpet-${tone}" role="status" data-dpet-record data-dpet-status="${esc(r.status)}"><div><b>${esc(r.label)} · ${esc(tag)}</b><p>${esc(r.message)}</p>${r.busy && r.progress && r.progress !== r.message ? `<p class="dpet-progress">${esc(r.progress)}</p>` : ''}</div>${stop}</div>`;
  }
  function captureForm(c, lock) {
    const fields = RANGES.map(([key, label, , , lo, hi]) => `<label class="dpet-range"><span>${esc(label)}</span><span class="dpet-pair"><input type="number" inputmode="numeric" min="${lo}" max="${hi}" value="${esc(c.ranges[key][0])}" data-dpet-range="${key}" data-bound="0" aria-label="${esc(label)}下限"><i>—</i><input type="number" inputmode="numeric" min="${lo}" max="${hi}" value="${esc(c.ranges[key][1])}" data-dpet-range="${key}" data-bound="1" aria-label="${esc(label)}上限"></span></label>`).join('');
    return `<fieldset class="dpet-form" ${lock ? 'disabled' : ''}>
      <div class="dpet-section-label">捕捉目标 <span>核对后向游戏服务器提交真实捕捉</span></div>
      <div class="dpet-grid">
        <label class="dpet-field"><span>目标副本</span><select data-dpet-field="stage">${opts(STAGES, c.stage)}</select><small>每关进入后捕捉该地图的宠物，再结算单次副本。</small></label>
        <label class="dpet-field"><span>捕捉葫芦</span><select data-dpet-field="gourd">${opts(GOURDS, c.gourd)}</select><small>每次捕捉消耗 1 个所选葫芦，耗尽后停止，不自动购买。</small></label>
        <label class="dpet-field"><span>共抓数量</span><input type="number" inputmode="numeric" min="1" max="500" value="${esc(c.total)}" data-dpet-field="total"><small>本次总共尝试抓到多少只（成功入包计数）。</small></label>
        <label class="dpet-field"><span>每关最多抓</span><input type="number" inputmode="numeric" min="1" max="500" value="${esc(c.per_stage)}" data-dpet-field="per_stage"><small>不能大于共抓数量；抓满共抓数量即停止。</small></label>
        <label class="dpet-field"><span>目标保留数 <em>可选</em></span><input type="number" inputmode="numeric" min="1" max="999" placeholder="不设，抓满为止" value="${esc(c.keep_total)}" data-dpet-field="keep_total"><small>达到符合筛选的保留数量后提前停止。</small></label>
        <label class="dpet-field"><span>最大尝试次数 <em>可选</em></span><input type="number" inputmode="numeric" min="1" max="9999" placeholder="不设" value="${esc(c.max_attempts)}" data-dpet-field="max_attempts"><small>抓取尝试达到该次数后停止，单关仍有次数保护。</small></label>
      </div>
      <div class="dpet-section-label dpet-ranges-title">保留区间 <span>全部条件都在区间内才保留；仅放生本次新捕的不合格宠物</span></div>
      <div class="dpet-ranges">${fields}</div>
      <p class="dpet-note">默认按 1–6 星、不限性别和资质区间捕捉；逐个提交真实请求，已有宠物不处理，不放生仓内旧宠。</p>
    </fieldset>`;
  }
  function draw() {
    const board = $('#petLab');
    if (!board) return;
    const c = S.config, lock = S.busy || S.submitting || S.loading;
    board.innerHTML = `<header class="ref-card-head"><span class="ref-card-icon">${window.lanyueMark('petOverview')}</span><h1>宠物捕捉</h1></header>
      <div class="dpet-body">${S.error ? `<div class="dpet-error" role="alert">${esc(S.error)}</div>` : ''}${S.loading ? '<div class="dpet-loading">正在读取当前存档与捕捉配置…</div>' : recordBanner()}${captureForm(c, lock)}
      <footer class="dpet-footer"><span>确认后会连接游戏服务器；捕捉、背包、奖励与消耗以游戏内记录为准。</span><span class="dpet-actions"><button type="button" class="lx-btn outline sm" data-dpet-reset${lock ? ' disabled' : ''}>恢复本项默认</button><button type="button" class="lx-btn primary sm" data-dpet-start${lock ? ' disabled' : ''}>${S.busy ? '正在捕捉…' : S.record?.status === 'incomplete' ? '核对后再执行' : '核对并开始'}</button></span></footer></div>`;
  }
  function review() {
    const c = S.config;
    const ranges = RANGES.map(([k, label]) => `${label} ${c.ranges[k][0]}–${c.ranges[k][1]}`).join('；');
    return [['执行方式', '快捷抓宠（真实捕捉）'], ['目标副本', STAGES.find(x => String(x[0]) === String(c.stage))[1]], ['捕捉葫芦', GOURDS.find(x => String(x[0]) === String(c.gourd))[1]], ['共抓／每关', `${c.total} 只 / 每关最多 ${c.per_stage} 只`], ['提前停止', `保留目标 ${c.keep_total || '不设'}；最大尝试 ${c.max_attempts || '不设'}`], ['保留区间', ranges], ['不合格新宠', '立即放生；已有宠物不处理']];
  }
  function drawConfirm() {
    const layer = $('#petLabConfirm');
    if (!layer) return;
    const retry = S.record && S.record.status === 'incomplete';
    layer.hidden = !S.modalOpen;
    if (!S.modalOpen) return;
    layer.innerHTML = `<div class="dpet-card" role="dialog" aria-modal="true" aria-label="确认快捷抓宠"><button type="button" class="dpet-x" data-dpet-cancel aria-label="关闭">×</button><small class="dpet-kicker">真实游戏请求 · 快捷抓宠</small><h3>${retry ? '核对上次结果后，再次真实执行？' : '确认开始真实抓宠？'}</h3><p class="dpet-sub">只使用工作台当前账号与存档；这是对游戏服务器的真实操作，不会在本地模拟结果。</p>
      ${retry ? '<div class="dpet-retry"><b>上次执行未确认完成</b><p>可能已有捕捉、放生或资源消耗生效。请先到游戏内核对；只有再次提交才会发送新的真实请求，本模块不会自动重发。</p></div>' : ''}
      <dl class="dpet-review">${review().map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join('')}</dl>
      <div class="dpet-risk"><b>执行前请确认</b><p>将真实进入所选副本、发送捕捉并消耗所选葫芦；新捕宠物不符区间会立即放生。中途停止或异常可能已有捕捉、放生或消耗生效，结果以游戏内记录为准。</p></div>
      <label class="dpet-ack"><input type="checkbox" data-dpet-ack${S.ack ? ' checked' : ''}><span>${retry ? '我已在游戏内核对上次结果，理解本次会发送新的真实请求，并确认按以上选项再次执行。' : '我已核对副本、葫芦和保留区间，确认真实捕捉，并同意放生本批不合格的新捕宠物。'}</span></label>
      <div class="dpet-error" data-dpet-confirm-error role="alert" hidden></div>
      <footer><button type="button" class="lx-btn outline sm" data-dpet-cancel>取消，不提交</button><button type="button" class="lx-btn primary sm" data-dpet-confirm${S.ack && !S.submitting ? '' : ' disabled'}>${S.submitting ? '正在提交…' : retry ? '已核对，再次执行' : '确认抓宠 · 真实执行'}</button></footer>`;
  }
  function openConfirm() {
    if (S.busy || S.submitting || S.loading) return;
    S.error = '';
    S.ack = false;
    S.modalOpen = true;
    drawConfirm();
  }
  function closeConfirm() { if (S.submitting) return; S.modalOpen = false; drawConfirm(); }
  async function submit() {
    if (S.submitting || !S.ack || S.busy) return;
    S.submitting = true;
    drawConfirm();
    const c = S.config;
    try {
      const boot = await api('/api/bootstrap');
      const s = boot && boot.routine_scope;
      const scope = s && s.active ? s.profile_id + ':' + s.slot : '';
      if (!scope) throw new Error('尚未读取当前账号存档，请稍候再试。');
      const params = { stage: c.stage, gourd: c.gourd, total: c.total, per_stage: c.per_stage, keep_total: c.keep_total, max_attempts: c.max_attempts, ranges: c.ranges };
      const body = { cmd: 'start', scope, kind: 'capture', params, confirm: true };
      if (S.record?.status === 'incomplete') body.acknowledge_unknown = true;
      const d = await api('/api/petlab', body);
      S.submitting = false;
      S.modalOpen = false;
      drawConfirm();
      adopt(d);
    } catch (e) {
      S.submitting = false;
      drawConfirm();
      const box = $('[data-dpet-confirm-error]');
      if (box) { box.hidden = false; box.textContent = e.message; }
      try { adopt(await api('/api/petlab', { cmd: 'state' })); } catch (_) {}
    }
  }
  async function stop() {
    if (!S.busy || !S.record) return;
    try { adopt(await api('/api/petlab', { cmd: 'stop', id: S.record.id })); } catch (e) { S.error = e.message; draw(); }
  }
  function bind(board) {
    board.addEventListener('click', e => {
      const t = e.target.closest('button');
      if (!t) return;
      if (t.hasAttribute('data-dpet-reset')) { S.config = defaults(); draw(); }
      else if (t.hasAttribute('data-dpet-start')) openConfirm();
      else if (t.hasAttribute('data-dpet-stop')) stop();
    });
    const edit = e => {
      const t = e.target, c = S.config;
      if (t.dataset.dpetRange) { c.ranges[t.dataset.dpetRange][Number(t.dataset.bound)] = t.value; return; }
      const key = t.dataset.dpetField;
      if (key) c[key] = t.value;
    };
    board.addEventListener('input', edit);
    board.addEventListener('change', edit);
  }
  function init() {
    const layer = document.createElement('div');
    layer.id = 'petLabConfirm'; layer.className = 'dpet-layer'; layer.hidden = true;
    layer.addEventListener('click', e => {
      if (e.target === layer || e.target.closest('[data-dpet-cancel]')) closeConfirm();
      else if (e.target.closest('[data-dpet-confirm]') && S.ack && !S.submitting) submit();
    });
    layer.addEventListener('change', e => {
      if (!e.target.matches('[data-dpet-ack]')) return;
      S.ack = e.target.checked;
      const btn = $('[data-dpet-confirm]', layer);
      if (btn) btn.disabled = !S.ack || S.submitting;
    });
    document.body.appendChild(layer);
    document.addEventListener('keydown', e => { if (e.key === 'Escape' && S.modalOpen) closeConfirm(); });
    window.addEventListener('hashchange', ensure);
    window.addEventListener('popstate', ensure);
    let queued = false;
    new MutationObserver(() => { if (!queued) { queued = true; requestAnimationFrame(() => { queued = false; ensure(); }); } }).observe($('#lxApp'), { childList: true, subtree: true });
    ensure();
    load();
  }
  function ensure() {
    const slot = $('#petQuickSlot'), on = route() === ROUTE && !!slot;
    if (!on) {
      $('#petLab')?.remove();
      if (S.modalOpen && !S.submitting) closeConfirm();
      return;
    }
    if ($('#petLab')) return;
    const board = document.createElement('section');
    board.id = 'petLab'; board.className = 'lx-board dpet-board'; board.setAttribute('aria-label', '快捷抓宠');
    bind(board); slot.replaceChildren(board); draw();
  }
  init();
})();
