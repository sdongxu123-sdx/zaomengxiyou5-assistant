/* 懒月工作台：角色养成蓝白工作区。读取当前存档；法宝与炼丹动作显式确认。 */
(() => {
  'use strict';
  const FEATURES = {petOverview:'宠物一览',gearAdvance:'一键打造',heartOverview:'心法',magicWeapon:'法宝',stove:'炼丹炉',monthlyCard:'月卡 / 善法堂',featherBag:'羽毛背包',runeBag:'灵符背包'};
  const TABS = [['magicWeapon','法宝','宝'],['heartOverview','心法','心'],['stove','炼丹炉','炉'],['gearAdvance','一键打造','装']];
  const STATUS = {starting:'准备中',running:'读取中',done:'已完成',failed:'未完成',incomplete:'未确认·先核对',stopped:'已停止'};
  const $ = (s, root=document)=>root.querySelector(s);
  const esc = v => String(v ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const val = (v, fallback='—') => v===null||v===undefined||v==='' ? fallback : esc(v);
  const arr = v => Array.isArray(v)?v:[];
  const num = v => typeof v==='number'&&Number.isFinite(v);
  const S = {active:'', cache:{}, record:null, loading:false, reading:false, readingGen:-1, requeue:false, generation:0, loadToken:0, polling:false, submitting:false, error:'', timer:null, confirm:null, mounted:null, scope:null};
  const fromHash = () => { const id=location.hash.replace(/^#\/?/,'').split(/[/?]/)[0]; return FEATURES[id]?id:''; };

  async function api(body){
    const res=await fetch('/api/growth',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    let data=null; try{data=await res.json();}catch(_){}
    if(!res.ok)throw new Error(data?.error?.message||`请求未完成（${res.status}）`);
    return data;
  }
  async function scope(gen=S.generation){
    // 每次都问当前作用域；账号或存档切换后不能沿用上一个存档的标识。
    const res=await fetch('/api/bootstrap',{cache:'no-store'}); const boot=await res.json();
    if(!res.ok)throw new Error('本机服务未就绪，请先确认账号连接。');
    const current=boot?.routine_scope;
    if(!current?.active||!current.profile_id)throw new Error('没有已连接的游戏账号或存档。');
    const value=current.profile_id+':'+current.slot;
    if(gen===S.generation)S.scope=value;
    return value;
  }
  function adopt(data,gen=S.generation){
    if(gen===S.generation&&data&&typeof data==='object'){
      if(data.cache&&typeof data.cache==='object')S.cache=data.cache;
      S.record=data.record||null;
    }
  }
  function activeCache(){const c=S.cache[S.active];return c&&c.state?c.state:null;}
  function busyRecord(){return !!(S.record&&S.record.busy);}
  function schedule(gen=S.generation){
    if(S.timer)return;
    if(!busyRecord())return;
    S.timer=setTimeout(async()=>{
      S.timer=null;
      if(gen!==S.generation||!busyRecord())return;
      try{
        const reply=await api({cmd:'poll'});
        if(gen!==S.generation)return;
        adopt(reply,gen);S.error='';
      }catch(e){if(gen!==S.generation)return;S.error=e.message;}
      render();
      if(busyRecord())schedule(gen);
      else if(S.requeue&&gen===S.generation){S.requeue=false;S.loading=true;render();void load(true);}
    },650);
  }
  function clearTimer(){if(S.timer){clearTimeout(S.timer);S.timer=null;}}

  async function load(force=false){
    const id=fromHash(); if(!id)return;
    S.active=id;
    if(S.reading&&S.readingGen===S.generation){if(force)S.requeue=true;render();return;}
    const token=++S.loadToken,gen=S.generation;
    S.reading=true;S.readingGen=gen;S.requeue=false;S.loading=force||!activeCache();render();
    clearTimer(); S.error=''; S.confirm=null; renderConfirm();
    const alive=()=>token===S.loadToken&&gen===S.generation;
    try{
      const first=await api({cmd:'state'});
      if(!alive())return;
      adopt(first,gen);
      if(busyRecord()){S.loading=false;render();schedule(gen);return;}
      // A page mount may show cached data, but should not claim the game slot.
      // Only an explicit read button (or its queued read) starts a connection.
      if(force||S.requeue){
        S.requeue=false;
        S.loading=true;render();
        try{
          const sc=await scope(gen);
          if(!alive())return;
          let reply;
          for(let attempt=0;attempt<6;attempt++){
            try{reply=await api({cmd:'read',scope:sc,feature:id});break;}
            catch(e){
              if(!alive())return;
              if(!/正在取消|请等待完成|仍在读取/.test(e.message)||attempt===5)throw e;
              // 只读切换/刷新撞到上一笔读取正在收尾时，不把上一存档的
              // 忙碌或错误显示给当前账号；短暂等待后仍只读取当前存档。
              S.error='';render();
              await new Promise(resolve=>setTimeout(resolve,400));
              if(!alive())return;
            }
          }
          if(!alive())return;
          adopt(reply,gen);
          S.error='';render();schedule(gen);
        }catch(e){if(!alive())return;S.error=e.message;render();}
      }
      S.loading=false;render();
    }catch(e){if(!alive())return;S.error=e.message;S.loading=false;render();}
    finally{
      if(token===S.loadToken){
        S.reading=false;
        const current=fromHash();
        if(current&&current!==id)void load();
        else if(S.requeue&&!busyRecord()){S.requeue=false;void load(true);}
      }
    }
  }

  const metric=(label,value,sub='')=>`<div class="dgr-metric"><span>${esc(label)}</span><strong>${esc(value)}</strong>${sub?`<small>${esc(sub)}</small>`:''}</div>`;
  const empty=(title,note)=>`<div class="dgr-empty"><div class="dgr-empty-mark">${window.lanyueMark(S.active)}</div><strong>${esc(title)}</strong><p>${esc(note)}</p></div>`;
  const warnList = w => arr(w).filter(Boolean).map(x=>`<p class="dgr-warnline">${esc(typeof x==='string'?x:JSON.stringify(x))}</p>`).join('');

  function filterPets(panel){
    const term=$('[data-pet-search]',panel).value.trim().toLowerCase();
    const mode=$('[data-pet-filter]',panel).value, sort=$('[data-pet-sort]',panel).value;
    const list=$('[data-pet-list]',panel), rows=[...list.children];
    let shown=0;
    rows.sort((a,b)=>Number(b.dataset[sort])-Number(a.dataset[sort])||a.dataset.idx-b.dataset.idx);
    for(const row of rows){
      const matches=row.querySelector('summary').textContent.toLowerCase().includes(term);
      row.hidden=!matches||(mode!=='all'&&row.dataset[mode]!=='1');
      if(!row.hidden)shown++;
      list.append(row);
    }
    $('[data-pet-total]',panel).textContent=shown+' / '+rows.length+' 只';
    $('[data-pet-empty]',panel).hidden=shown!==0;
  }
  function recommendButton(kind,x){
    const mid=Number(kind==='main'?x.mid:x.stageId);
    if(!Number.isSafeInteger(mid)||mid<=0||!S.scope)return '';
    if(x.levelOk===false)return `<small>需要角色 Lv.${val(x.needLevel)}，等级未达标</small>`;
    if(kind==='main'&&(!x.cleared||!arr(x.materials).length))return '';
    const label={main:'带入主线刷图',ten:'套用到十殿阎罗',forest:'套用到神兽森林'}[kind];
    return `<button type="button" class="lx-btn sm" data-link-stage="${kind}" data-mid="${mid}" data-loot="${esc(x.loot||'')}" data-link-scope="${esc(S.scope)}">${label}</button>`;
  }
  function gearNeeds(s){
    // 多个角色共用同一个已合并的任务表，不重复计算库存。
    const rows=arr(s.roles?.[0]?.tasks);
    if(!rows.length)return '';
    const summary=items=>arr(items).map(m=>`${val(m.name)} ×${val(m.short)}`).join('、');
    return `<section class="dgr-section"><h3>下一阶刷料清单 <small>合并所有角色的需求，同一份背包库存只扣一次 · 不计高换低</small></h3>
      <div class="dgr-recs">${rows.map(x=>`<div><strong>${val(x.name)}</strong>
        <span>${x.cleared?'已通关':'尚未通关'} · ${x.loot==='boss'?'首领与小材料':'小材料'}${num(x.runs)?' · 预计 '+val(x.runs)+' 轮':''}</span>
        ${arr(x.materials).length?`<small>还缺：${summary(x.materials)}</small>`:''}
        ${arr(x.manual).length?`<small>另行获取：${summary(x.manual)}</small>`:''}
        ${recommendButton('main',x)}</div>`).join('')}</div></section>`;
  }
  function petPanel(s){
    const p=s.plan||{}, pets=arr(p.pets), mats=arr(p.materials), targets=arr(p.advanceTargets), rec=arr(p.recommend);
    const head=metric('灵宠总数',pets.length,p.topCount?`重点看前 ${p.topCount} 只`:`出战 ${pets.filter(x=>x.carried).length} 只`)+metric('可进阶',p.readyCount??'—','最低阶下一件材料已备齐')+metric('今日森林剩余',`${p.todayLeft??'—'} / ${p.dailyMax??'—'}`,'只读展示，不在此提交刷图')+metric('角色等级',p.playerLevel??'—','来自当前存档');
    const petsHtml=pets.length?`<div data-pet-panel>
      <div class="fg-tools">
        <input type="search" data-pet-search placeholder="搜索宠物名、性格或角色" aria-label="搜索宠物">
        <select data-pet-filter aria-label="宠物状态"><option value="all">全部宠物</option><option value="out">出战中</option><option value="idle">未出战</option><option value="team">斗宠阵容</option></select>
        <select data-pet-sort aria-label="宠物排序"><option value="power">战力优先</option><option value="level">等级优先</option></select>
        <small data-pet-total aria-live="polite">${pets.length} / ${pets.length} 只</small>
        <button type="button" class="lx-btn sm" data-pet-reset>重置</button>
      </div>
      <p data-pet-empty hidden class="dgr-muted">没有符合条件的灵宠，试试重置筛选。</p>
      <div class="dgr-list" data-pet-list>${pets.map((x,i)=>{
      const tal=arr(x.talent).map(t=>`${t.label||t.name||''} ${t.value??''}${t.foster?'·可培养':''}`).join('；');
      const quals=arr(x.quals).map(q=>`${q.label||q.name||''} ${q.value??''}${num(q.max)?'/'+q.max:''}`).join(' · ');
      const eq=arr(x.equipments).map(e=>`<span class="dgr-chip">${esc(e.slotLabel||e.slot||'装备')} · ${esc(e.empty?'空':(e.name||'已装备'))}</span>`).join('');
      return `<details class="dgr-row" data-idx="${i}" data-out="${x.carried?1:0}" data-idle="${x.carried?0:1}" data-team="${x.team?1:0}" data-level="${Number(x.level)||0}" data-power="${Number(x.fightPower)||0}"><summary><div><strong>${val(x.name,'未命名灵宠')}</strong><small>Lv.${val(x.level,'—')} · 战力 ${val(x.fightPower,'—')}${x.character?.name?' · '+esc(x.character.name):''}</small></div>${x.carried?'<span class="dgr-badge green">出战 · '+esc(arr(s.roles).find(r=>r.pet===x.entityId)?.name||'角色')+'</span>':''}${x.team?'<span class="dgr-badge blue">斗宠阵容</span>':''}</summary><div class="dgr-detail">${petButtons(s,x)}<div class="dgr-chips">${eq||'<span class="dgr-muted">没有读到宠物装备</span>'}</div>${tal?`<p><b>天赋</b> ${esc(tal)}</p>`:''}${quals?`<p><b>资质</b> ${esc(quals)}</p>`:''}</div></details>`;
    }).join('')}</div></div>`:empty('当前存档没有读到灵宠','只读取当前账号与存档，不借用其他存档，也不虚构灵宠。');
    const gearRows=pets.map((pet,index)=>{
      const rows=['护盔','护甲','爪套','战靴'].map((label,i)=>{
        const slot=['armet','armour','glove','caliga'][i];
        const item=arr(pet.equipments).find(e=>e.slot===slot||e.slotLabel===label);
        const target=targets.find(t=>pet.entityId&&t.petEntityId===pet.entityId&&t.slot===slot);
        const status=!item?'未读取':item.empty?'未装备':target?(target.ready?'推荐 · 材料已齐':'推荐 · 缺材料'):item.targetName?'可查看下一阶':'无下一阶';
        return `<tr><td>${label}</td><td>${item&&!item.empty?val(item.name):'—'}</td><td>${val(item?.targetName||'—')}</td><td><span class="dgr-badge ${target?.ready?'green':''}">${status}</span></td></tr>`;
      }).join('');
      return `<details class="dgr-fold" ${index<3?'open':''}><summary>${val(pet.name)} · Lv.${val(pet.level)}<small>已装备 ${arr(pet.equipments).filter(e=>!e.empty).length} / 4</small></summary><div class="dgr-table-wrap"><table class="dgr-table"><thead><tr><th>部位</th><th>当前装备</th><th>下一阶</th><th>状态</th></tr></thead><tbody>${rows}</tbody></table></div></details>`;
    }).join('');
    const targetHtml=gearRows||empty('暂无装备信息','请读取灵宠。');
    const matHtml=mats.length?`<div class="dgr-table-wrap"><table class="dgr-table"><thead><tr><th>材料</th><th>需要</th><th>拥有</th><th>还差</th><th>来源</th></tr></thead><tbody>${mats.map(x=>`<tr><td>${val(x.materialName)}</td><td>${val(x.need)}</td><td>${val(x.own)}</td><td>${x.short>0?'<b class="warm">'+val(x.short)+'</b>':'<b class="ok">0</b>'}</td><td>${val(x.stageName,'未定位')}${num(x.runs)?` · 预计 ${esc(x.runs)} 轮`:''}</td></tr>`).join('')}</tbody></table></div>`:empty('没有材料缺口','已读取到的目标装备都不缺下一阶材料。');
    const recHtml=rec.length?`<div class="dgr-recs">${rec.map(x=>`<div><strong>${val(x.stageName,'推荐关卡')}</strong><span>${esc(x.reason||x.reasonText||x.materials?.join?.('、')||'暂无额外说明')}</span>${num(x.runs)?`<small>估算 ${esc(x.runs)} 轮${num(x.days)?' · 约 '+esc(x.days)+' 天':''}</small>`:''}${x.conditional?'<small>先在游戏内核对今日选中部位</small>':''}${recommendButton('forest',x)}</div>`).join('')}</div>`:'<p class="dgr-muted">当前没有可计算的进阶刷取推荐。</p>';
    return `<div class="dgr-metrics">${head}</div>${lineup(s,pets)}<div class="dgr-section"><h3>我的灵宠 <small>展开可安排出战，休息在上方出战栏 · 斗宠阵容独立</small></h3>${petsHtml}</div>
      <div class="dgr-stack"><div class="dgr-section"><h3>灵宠装备 · ${pets.length} 只 <small>每只四个部位，材料缺口仅统计推荐目标</small></h3>${targetHtml}</div><div class="dgr-section"><h3>材料缺口</h3>${matHtml}</div></div>
      <div class="dgr-section"><h3>神兽森林刷取参考 <small>只算材料缺口，不会提交战斗</small></h3>${recHtml}</div>${warnList(s.warn)}`;
  }

  function lineup(s,pets){
    if(!arr(s.roles).length)return '';
    return `<div class="fg-lineup">${s.roles.map(r=>{
      const x=pets.find(t=>String(t.entityId)===String(r.pet));
      return `<div><span><small>${esc(r.name)} · 出战宠物</small><strong>${x?esc(x.name)+' · Lv.'+val(x.level):r.pet?'未读到宠物详情':'暂无出战宠物'}</strong></span>
      ${x&&x.stamp&&!x.busy?`<button type="button" class="lx-btn sm" data-pet-do="rest" data-id="${esc(x.entityId)}" data-role="${r.index}">休息</button>`:`<small>${x?.busy?'采集中':r.pet?'请重新读取':'在下方选宠出战'}</small>`}</div>`;
    }).join('')}</div>`;
  }
  function petButtons(s,x){
    if(!x.stamp)return '';
    if(x.busy)return '<p>采集中，结束后再安排出战。</p>';
    if(x.carried)return '<p class="dgr-source">已出战，可在上方出战栏选择休息。</p>';
    const choices=arr(s.roles).filter(r=>!r.pet);
    return choices.length?'<div class="fg-buttons">'+choices.map(r=>`<button type="button" class="lx-btn sm" data-pet-do="fight" data-role="${r.index}" data-id="${esc(x.entityId)}">${esc(r.name)} · 出战</button>`).join('')+'</div>':'<p class="dgr-source">先让当前出战的宠物休息，再安排新宠物。</p>';
  }
  const materialText=(mats,n=1)=>arr(mats).map(m=>`${m.name} ×${m.need*n}（有 ${m.own}）`).join('、');
  // Per-equipment UI drafts survive readbacks/renders without carrying values across account/slot changes.
  const forgeDrafts=new Map();
  let forgePick=null;
  const forgeDraftKey=(r,x)=>JSON.stringify([S.generation,r.index,x.part,String(x.entityId??'')]);
  function forgeDraft(r,x){
    const key=forgeDraftKey(r,x);
    if(!forgeDrafts.has(key))forgeDrafts.set(key,{goals:{},power:true});
    return forgeDrafts.get(key);
  }
  function forgeBox(s,role,part){
    if(role===undefined&&part===undefined&&forgePick){role=forgePick.role;part=forgePick.part;}
    const rs=arr(s.roles), r=rs.find(t=>t.index===role)||rs.find(t=>arr(t.parts).some(x=>x.forge?.stamp))||rs[0];
    if(!r)return '';
    const list=arr(r.parts).filter(x=>!x.empty), immortal=arr(r.immortalParts), all=list.concat(immortal), x=all.find(t=>t.part===part)||all.find(t=>t.forge?.stamp)||all[0];
    forgePick={role:r.index,part:x?.part};
    const opts=(rows,key,chosen)=>rows.map(t=>`<option value="${esc(t[key])}" ${t===chosen?'selected':''}>${esc(t.label?t.label+' · ':'')}${val(t.name)}</option>`).join('');
    const top=`<div class="fg-pick"><label>存档角色<select data-fg-role>${opts(rs,'index',r)}</select></label><label>身上装备<select data-fg-part><optgroup label="普通装备">${opts(list,'part',x)||'<option disabled>未装备</option>'}</optgroup><optgroup label="仙装">${opts(immortal,'part',x)||'<option disabled>未读取</option>'}</optgroup></select></label></div>`;
    if(!x?.forge?.stamp)return top+`<p class="dgr-source">${x?.empty?'该部位未装备。':'未取得可打造的装备或配表，请核对该角色身上的装备。'}</p>${warnList(x?.warn)}<button class="lx-btn sm primary" data-forge="wash" disabled>开始洗练</button>`;
    const {fields,wash,steps}=x.forge, draft=forgeDraft(r,x);
    const known=fields.length&&fields.every(t=>num(t.value)&&t.value>=t.low&&t.value<=t.high&&num(t.weight)&&t.weight>0);
    const limit=x.forge.washLimit || 0;

    const score=known?fields.reduce((a,t)=>a+t.value*t.weight,0):null;
    return top+`<div class="fg-columns">
      <section><h3>装备洗练 <small>${known?'基础战力估算 '+val(score):'属性待核对'}</small></h3>
      ${known?`<div class="fg-attrs"><div><span>目标锁定</span><span>当前</span><span>范围</span><span>目标 ≥</span></div>${fields.map(t=>{
        const saved=draft.goals[t.key], value=saved?.value??'0', selected=saved?.selected??Number(value)>0;
        return `<div class="fg-attr-row" data-fg-selected="${selected?'1':'0'}"><label class="fg-target-lock" title="仅将此属性纳入洗练目标"><input type="checkbox" data-fg-lock="${esc(t.key)}" aria-label="锁定${esc(t.name)}目标" ${selected?'checked':''}><b>${esc(t.name)}</b></label><span>${t.value}</span><span>${t.low}–${t.high}</span><input data-fg-goal="${esc(t.key)}" aria-label="${esc(t.name)}目标" type="number" min="0" max="${t.high}" value="${esc(value)}"></div>`;
      }).join('')}</div>
      <div class="fg-goals"><span>填入目标</span><button type="button" class="lx-btn sm" data-fg-fill="value">当前值</button><button type="button" class="lx-btn sm" data-fg-fill="high">属性上限</button><button type="button" class="lx-btn sm" data-fg-fill="clear">清空</button></div>
      <label class="fg-toggle"><input type="checkbox" data-fg-power ${draft.power?'checked':''}>未设置目标时按估算战力提升保留</label>
      <p>勾选仅锁定目标，不会锁住游戏词条。未勾选或填 0 不限。目标优先：保留已达标项且推进目标时可以替换；若丢失已达标项，仅估算总战力提高才替换。全部选中目标达标即停。批量填入优先选中项，未选时填全部。</p>`:''}
      <p>${wash.length?'每次：'+esc(materialText(wash)):'没有可用的普通材料洗练配方。'}</p>
      <div class="fg-buttons"><label>最多 <input data-fg-count type="number" min="1" max="${Math.max(1,limit)}" value="1" ${!limit||!known?'disabled':''}> 次</label>
      ${known&&limit?'<button type="button" class="lx-btn sm" data-fg-max>填入上限</button>':''}
      <button type="button" class="lx-btn sm primary" data-forge="wash" disabled>开始洗练</button></div>
      <div data-wash-plan>${washPlan(x.forge,1)}</div></section>
      ${x.series==='immortal'?`<section><h3>仙装培养 <small>${val(x.label)} · 部位强化 ${val(x.level,'未读取')}</small></h3><p>${num(x.exp)?'当前强化经验 '+val(x.exp)+'。':''}该系列暂无已开放普通进阶配方；这里只执行已核实的材料洗练。</p>${warnList(x.warn)}</section>`:`<section><h3>装备进阶 <small>${val(x.label)} · 强化 ${val(x.level)}</small></h3>
      ${steps.length?`<label>最终产物<select data-fg-end>${steps.map((t,i)=>`<option value="${i+1}">${val(t.name)} · 进阶 ${i+1} 次</option>`).join('')}</select></label>
      <div data-fg-plan>${stepPlan(steps,1)}</div>`:'<p>已达当前最高阶，或未找到普通材料配方。</p>'}
      ${x.stage?`<p>下一阶材料关 · ${val(x.stage.name)} · ${x.stage.cleared?'已通关':'尚未通关'}${x.runs?' · 估算 '+val(x.runs)+' 轮':''}</p>`:''}
      ${warnList(x.warn)}</section>`}</div><p class="dgr-source" data-fg-error role="alert"></p>`;
  }
  function exchangeText(rows){
    const totals=new Map();
    for(const c of rows){
      const k=c.sourceName+' → '+c.targetName;
      totals.set(k,(totals.get(k)||0)+c.count);
    }
    return [...totals].map(([k,n])=>k+' ×'+n).join('、');
  }
  function exchangeOption(rows){
    return rows.length?`<label class="fg-swap"><input type="checkbox" data-fg-swap><span><b>允许高换低 · 1:1</b>${esc(exchangeText(rows))}</span></label>`:'';
  }
  function washPlan(f,n,box){
    const bad=f.fields.filter(t=>!num(t.value)||t.value<t.low||t.value>t.high||!num(t.weight)||t.weight<=0).map(t=>t.name);
    if(!f.wash.length)return '<p data-blocked>当前装备不支持普通材料洗练。</p>';
    if(!f.fields.length||bad.length)return `<p data-blocked>请重新读取基础属性：${esc(bad.join('、')||'没有可核对的词条')}。</p>`;
    if(f.fields.every(t=>t.value===t.high))return '<p data-blocked>所有属性已达上限。</p>';
    if(!f.washLimit)return `<p data-blocked>洗练只能使用指定材料，还缺：${esc(f.wash.filter(m=>m.need>m.own).map(m=>m.name+' ×'+(m.need-m.own)).join('、'))}</p>`;
    if(!Number.isInteger(n)||n<1||n>f.washLimit)return `<p data-blocked>请输入 1 至 ${f.washLimit} 的整数。</p>`;
    if(box){
      const result=selectedGoals(f.fields,box);
      if(result.bad)return `<p data-blocked>${esc(result.bad.name)}目标须为 0 至 ${result.bad.high} 的整数。</p>`;
      const hasGoal=result.names.length>0;
      if(!hasGoal&&!$('[data-fg-power]',box).checked)return '<p data-blocked>请设置目标或勾选按战力保留。</p>';
      if(hasGoal&&f.fields.every(t=>t.value>=(result.goals[t.key]||0)))return '<p data-blocked>当前已达标，无需洗练。</p>';
    }
    return `<p class="fg-budget">本次最多消耗 ${esc(f.wash.map(m=>m.name+' ×'+m.need*n+'（剩 '+(m.own-m.need*n)+'）').join('、'))} · 上限 ${f.washLimit} 次</p>`;
  }
  function goalRows(box){
    return [...box.querySelectorAll('.fg-attr-row')].map(row=>({row,input:$('[data-fg-goal]',row),lock:$('[data-fg-lock]',row)}));
  }
  function selectedGoals(fields,box){
    const goals={},names=[];
    const rows=new Map(goalRows(box).map(x=>[x.input.dataset.fgGoal,x]));
    for(const t of fields){
      const row=rows.get(t.key);
      if(!row?.lock.checked)continue;
      const raw=row.input.value,value=Number(raw);
      if(raw===''||!row.input.checkValidity()||!Number.isInteger(value)||value<0||value>t.high)return {bad:t,goals,names};
      if(value>0){goals[t.key]=value;names.push(t.name+' ≥ '+value);}
    }
    return {bad:null,goals,names};
  }
  function rememberGoals(box,r,x){
    if(!r||!x?.forge)return;
    const draft=forgeDraft(r,x);
    for(const {row,input,lock} of goalRows(box)){
      row.dataset.fgSelected=lock.checked?'1':'0';
      draft.goals[input.dataset.fgGoal]={value:input.value,selected:lock.checked};
    }
    const power=$('[data-fg-power]',box);
    if(power)draft.power=power.checked;
  }
  function syncForge(box){
    if(!box)return;
    const plan=$('[data-wash-plan]',box),count=$('[data-fg-count]',box);
    if(plan&&count){
      const [,x]=selection(box);
      if(x?.forge){
        const power=$('[data-fg-power]',box);
        if(power){
          const result=selectedGoals(x.forge.fields,box);
          const hasGoals=result.names.length>0;
          power.disabled=hasGoals;
          power.title=hasGoals?'已设置属性目标，自动采用目标优先、战力兜底策略。':'不设目标时，仅保留估算战力提升的结果。';
        }
        plan.innerHTML=washPlan(x.forge,Number(count.value),power?box:undefined);
      }
    }
    for(const section of box.querySelectorAll('.fg-columns section')){
      const btn=$('[data-forge]',section),swap=$('[data-fg-swap]',section);
      if(btn)btn.disabled=!!$('[data-blocked]',section)||!!(swap&&!swap.checked);
    }
  }
  function stepPlan(steps,n){
    const step=steps[n-1],chosen=steps.slice(0,n);
    const ready=chosen.every(t=>Array.isArray(t.changes));
    return `<ul class="dgr-mats">${step.total.map(m=>`<li><span>${esc(m.name)}</span><span>${m.own} / ${m.need} ${m.own<m.need?`<em>差 ${m.need-m.own}</em>`:' · 已齐'}</span></li>`).join('')}</ul>
    <p>显示拥有 / 全程需要。逐阶核对，不购买材料。</p>
    ${ready?exchangeOption(chosen.flatMap(t=>t.changes)):'<p data-blocked>现货与可兑换的同类高阶材料不足。</p>'}
    <button type="button" class="lx-btn sm primary" data-forge="advance" disabled>一键进阶</button>`;
  }
  function selection(box){
    const r=activeCache().roles.find(t=>t.index===Number($('[data-fg-role]',box).value));
    return [r,arr(r.parts).concat(arr(r.immortalParts)).find(t=>t.part===$('[data-fg-part]',box).value)];
  }
  document.addEventListener('input',e=>{
    const panel=e.target.closest('#growthSlot [data-pet-panel]');
    if(panel){filterPets(panel);return;}
    if(!e.target.closest('#growthSlot .fg-box')||!e.target.matches('[data-fg-count],[data-fg-goal],[data-fg-power]'))return;
    const box=e.target.closest('.fg-box'),[r,x]=selection(box);
    if(e.target.matches('[data-fg-goal]')){
      const lock=$('[data-fg-lock]',e.target.closest('.fg-attr-row'));
      if(e.target.value!=='')lock.checked=Number(e.target.value)!==0;
    }
    rememberGoals(box,r,x);syncForge(box);
  });
  document.addEventListener('change',e=>{
    const box=e.target.closest('#growthSlot .fg-box');if(!box)return;
    const [r,x]=selection(box);
    if(e.target.matches('[data-fg-lock]')){
      const input=$('[data-fg-goal]',e.target.closest('.fg-attr-row'));
      const field=x?.forge?.fields.find(t=>t.key===input.dataset.fgGoal);
      if(e.target.checked&&field&&(!input.value||Number(input.value)===0))input.value=field.value;
      rememberGoals(box,r,x);
    }
    if(e.target.matches('[data-fg-end]'))$('[data-fg-plan]',box).innerHTML=stepPlan(x.forge.steps,Number(e.target.value));
    if(e.target.matches('[data-fg-role],[data-fg-part]'))box.innerHTML=forgeBox(activeCache(),r.index,x?.part);
    syncForge(box);
  });
  function prepareOperation(btn){
    if(busyRecord()||S.submitting||S.loading)return;
    const s=activeCache();if(!s)return;
    const action=btn.dataset.petDo||btn.dataset.forge||'discard', box=btn.closest('.fg-box');
    let title,detail,params;
    if(btn.hasAttribute('data-gr-feather')){
      const x=s.rows.find(t=>t.entityId===btn.dataset.grFeather);
      if(!x?.stamp)return;
      title='分解羽毛';
      detail=`仅分解背包内的 ${x.name}（${x.quality_name}，编号末六位 ${x.entityId.slice(-6)}），预计获得羽枝 ×${x.resolve_num}。词条：${arr(x.attrs).map(a=>a.label+' '+(a.text??a.value)).join('、')||'无记录'}。分解不可撤销，不出售其他物品。`;
      params={action,entityId:x.entityId,stamp:x.stamp};
    }else if(btn.dataset.petDo){
      const x=s.plan.pets.find(t=>t.entityId===btn.dataset.id),r=s.roles.find(t=>t.index===Number(btn.dataset.role));
      title=action==='fight'?'灵宠出战':'灵宠休息';
      detail=`${r.name} · ${x.name} Lv.${x.level}。${action==='fight'?'从背包安排至空的宠物位':'卸下当前宠物并放回背包'}，不改变斗宠阵容，不放生。`;
      params={action,role:r.index,entityId:x.entityId,stamp:x.stamp};
    }else{
      const [r,x]=selection(box), f=x.forge, err=$('[data-fg-error]',box);
      err.textContent='';
      detail=`${r.name} · ${x.label} · ${x.name}。`;
      params={action,role:r.index,part:x.part,entityId:x.entityId,stamp:f.stamp};
      if(action==='wash'){
        title='装备洗练';const count=$('[data-fg-count]',box);
        if(!count.value||!count.checkValidity()){err.textContent='尝试次数须为 1 至 '+count.max+' 的整数。';return;}
        params.count=Number(count.value);params.power=$('[data-fg-power]',box).checked;
        const result=selectedGoals(f.fields,box),{names}=result;
        if(result.bad){err.textContent=result.bad.name+'目标须为 0 至 '+result.bad.high+' 的整数。';return;}
        params.goals=result.goals;
        if(f.fields.every(t=>t.value===t.high)){err.textContent='属性已全部达到上限。';return;}
        if(!names.length&&!params.power){err.textContent='请设置属性目标或勾选按战力保留。';return;}
        if(names.length&&f.fields.every(t=>t.value>=(params.goals[t.key]||0))){err.textContent='当前属性已达标，无需洗练。';return;}
        detail+=`最多 ${params.count} 次，最多消耗 ${materialText(f.wash,params.count)}。${names.length?'目标优先：不丢失已达标项且推进目标时可替换；若丢失已达标项或目标没有推进，则仅在估算总战力提升时替换。全部选中目标达成即停。停止目标：'+names.join('、')+'。个别属性或总战力仍可能降低。':'不设属性目标，仅替换基础战力估算更高的结果，个别属性可能降低。'}`;
      }else{
        title='装备进阶';params.count=Number($('[data-fg-end]',box).value);
        const step=f.steps[params.count-1];
        detail+=`进阶 ${params.count} 次 → ${step.name}。共消耗 ${materialText(step.total)}。将改变当前装备，已完成的步骤不能撤回。`;
      }
    }
    if(box && action==='advance'){
      const [,x]=selection(box);
      const rows=x.forge.steps.slice(0,params.count).flatMap(t=>t.changes);
      if(rows.length){
        if(!$('[data-fg-swap]',btn.closest('section'))?.checked)return;
        params.exchange=true;
        detail+=' 高换低（最多）：'+exchangeText(rows)+'。按需逐次兑换，已兑换材料不可撤回。';
      }
    }
    S.confirm={action,feature:S.active,params,title,detail,scope:S.scope,ack:false,error:''};renderConfirm();
  }

  function gearPanel(s){
    const roles=arr(s.roles);
    if(!roles.length)return empty('没有读到角色装备','当前存档未返回可识别的角色装备。'+ (arr(s.warn).join('；')));
    const labels={ready:'材料已齐',farm:'可刷取',locked:'关卡未通',manual:'需手动材料',maxed:'已满阶',empty:'未装备',unresolved:'来源待确认'};
    return `<div class="fg-box">${forgeBox(s)}</div>`+gearNeeds(s)+roles.map(r=>`<details class="dgr-section dgr-fold"><summary>${val(r.name,'角色')} · 各部位材料 <small>Lv.${val(r.level)} · 材料已齐 ${arr(r.parts).filter(x=>x.status==='ready').length} 件 · 可刷取 ${arr(r.parts).filter(x=>x.status==='farm').length} 件</small></summary>
      <div class="dgr-list">${arr(r.parts).map(x=>{
        const mats=arr(x.materials);
        const lines=mats.map(m=>`<li><span>${val(m.name)}</span><span><b class="${m.short>0?'warm':'ok'}">${val(m.own)}</b> / ${val(m.need)}${m.short>0?` <em>差 ${val(m.short)}</em>`:''}</span></li>`).join('');
        return `<details class="dgr-row"><summary><div><small>${val(x.label||x.part)}</small><strong>${val(x.name,'未装备')}</strong></div><span class="dgr-hint">${x.targetName?'下一阶 '+esc(x.targetName):''}${mats.some(m=>m.short>0)?' · 缺 '+mats.filter(m=>m.short>0).length+' 种材料':''}</span>${x.empty?'<span>空位</span>':`<span class="dgr-badge ${x.status==='ready'?'green':x.maxed?'blue':''}">${esc(labels[x.status]||'—')}</span>`}</summary><div class="dgr-detail">
          ${x.empty?'<p class="dgr-muted">该部位没有装备。</p>':`<p class="dgr-cardline">${num(x.level)?`当前等级 ${val(x.level)} · `:''}${x.targetName?'下一阶：'+esc(x.targetName):x.maxed?'已到当前配表最高阶':'没有下一阶目标'}</p>${mats.length?`<ul class="dgr-mats">${lines}</ul>`:''}${x.stage?`<p class="dgr-source">材料关：${val(x.stage.name)}${x.stage.cleared?' · 已通关':' · 尚未通关'}${num(x.runs)?` · 约 ${esc(x.runs)} 轮`:''}</p>`:''}${warnList(x.warn)}${x.forge?.stamp?`<button type="button" class="lx-btn sm" data-fg-jump="${esc(x.part)}" data-role="${esc(r.index)}">定位到打造面板</button>`:''}`}
        </div></details>`;}).join('')}</div></details>`).join('')+`<p class="dgr-foot">只使用普通材料，不自动购买或使用点券。洗练、进阶分别确认。</p>`;
  }

  function heartPanel(s){
    const roles=arr(s.roles), spirit=s.wallet?.spirit;
    if(!roles.length)return empty('没有读到角色心法','当前存档未返回可识别的角色。')+`<div class="dgr-section"><h3>六系心法 · 本地配表</h3><div class="dgr-chips">${arr(s.schools).map(x=>`<span class="dgr-chip">${val(x.name)} · ${val(x.attrLabel)}</span>`).join('')}</div></div>`;
    return `<div class="dgr-metrics">${metric('灵魂',spirit??'未读取','当前存档 · 升级消耗')}${roles.map(r=>metric(r.name+' · 满级心法', (r.summary?.heartMaxed??'—')+' / '+(r.summary?.schoolCount??'—'), '已服丹药 '+(r.summary?.pillsUsed??'—')+' / '+(r.summary?.pillsMax??'—'))).join('')}</div>
      ${roles.map((r,i)=>`<details class="dgr-section dgr-fold" ${i===0?'open':''}><summary>${val(r.name)} · Lv.${val(r.level)} <small>加成合计（估算） ${val(r.summary?.total)} · 基础 ${val(r.summary?.low)} + 丹药 ${val(r.summary?.high)}</small></summary>
        <div class="dgr-list">${arr(r.schools).map(x=>{
          const full=x.level>=x.maxLevel;
          const gap=num(spirit)&&num(x.nextCost)?x.nextCost-spirit:null;
          return `<details class="dgr-row dgr-school"><summary>
            <div><strong>${val(x.name)}</strong><small>${val(x.attrLabel)} +${val(x.total)}（估算）</small></div>
            <span>Lv.${val(x.level)} / ${val(x.maxLevel)}</span>
            <span class="dgr-hint">${full?'已满级':num(x.nextCost)?'下一级 '+val(x.nextCost)+' 灵魂':'消耗未知'}</span>
            ${!full&&gap!==null?`<span class="dgr-badge ${gap>0?'':'green'}">${gap>0?'差 '+gap:'余额足够'}</span>`:'<span></span>'}
          </summary><div class="dgr-detail">
          <div class="dgr-bar"><i style="width:${Math.max(0,Math.min(100,Number(x.level)/Math.max(1,Number(x.maxLevel))*100))}%"></i></div>
          <p class="dgr-cardline">心法加成 <b>${val(x.low)}</b> + 丹药加成 <b>${val(x.high)}</b> = <b>${val(x.total)}</b></p>
          ${!full&&num(x.nextCost)?`<p class="dgr-source">下一级心法：消耗 ${val(x.nextCost)} 灵魂 → 预计加成 +${val(x.nextBonus)}</p>`:''}
          <p class="dgr-source">丹药 · 已服 + 背包 / 上限</p><div class="dgr-pills">${arr(x.grades).map(g=>`<span title="身上 / 背包 / 上限" class="${g.locked?'locked':''}">${val(g.label||g.name)} <b>${val(g.own)}</b><i>+${val(g.bag)}</i><em>/${val(g.numMax)}</em></span>`).join('')}</div>
        </div></details>`;}).join('')}</div>
        ${r.recommendTen?.reason?`<div class="dgr-reason"><strong>十殿阎罗 · 刷取参考</strong><p>${esc(r.recommendTen.reason)}</p>${r.recommendTen.stageName?`<small>推荐关卡：${esc(r.recommendTen.stageName)}${num(r.recommendTen.needLevel)?' · 需要角色 Lv.'+esc(r.recommendTen.needLevel):''}${num(r.recommendTen.spiritPerRun)?' · 每轮灵魂 '+esc(r.recommendTen.spiritPerRun):''}</small>`:''}${recommendButton('ten',r.recommendTen)}</div>`:''}
      </details>`).join('')}<p class="dgr-foot">各系单独比较余额，不代表能同时升级。基础加成按各级配表累加估算，以游戏面板为准。这里只查看，不扣灵魂。</p>`;
  }

  function magicPanel(s){
    const rows=arr(s.amulets), roles=arr(s.roles), sum=s.summary||{};
    const head=metric('法宝总数',sum.total??rows.length,'已装备 '+arr(sum.equipped).length+' 件')+metric('可普通升级',arr(sum.upgradable).length,'材料与灵魂足够')+metric('灵魂',val(s.wallet?.spirit,'—'),'仅展示，不在此兑换')+metric('法宝点券',val(s.wallet?.ticket,'—'),'付费档不会混入普通升级');
    const cards=rows.length?rows.map(r=>{
      const u=r.upgrade||{}, costs=arr(u.costs), q=r.quality||{};
      const equipped=r.equipped!==null&&r.equipped!==undefined;
      const color=/^#[0-9a-fA-F]{6}$/.test(q.color||'')?q.color:'#56769a';
      const attrs=arr(r.attrs).map(a=>`<span><small>${esc(a.label)}</small><b>${esc(a.text)}</b></span>`).join('');
      const els=arr(r.elements).map(e=>`<span class="dgr-element">${esc(e.name)}</span>`).join('');
      const equipButtons=!equipped&&r.canEquip!==false?roles.slice(0,2).map(role=>`<button type="button" class="lx-btn sm" data-gr-action="equip" data-gr-id="${esc(r.entityId)}" data-gr-role="${esc(role.index)}">装备到 ${esc(role.name)}</button>`).join(''):'';
      return `<article class="dgr-amulet"><header><div><div class="dgr-titleline"><strong>${val(r.name,'法宝')}</strong><span class="dgr-quality" style="color:${color};border-color:${color}33;background:${color}0d">${val(q.name,'未知品质')}</span>${equipped?'<span class="dgr-badge green">'+val(r.equippedText,'已装备')+'</span>':'<span class="dgr-badge">在背包中</span>'}</div><small>Lv.${val(r.level,'—')}${r.combat?` · 战力 ${val(r.combat)}`:''}${r.cd>0?` · 冷却 ${val(r.cd)}`:''}</small></div><div class="dgr-actions">${equipButtons}${equipped?`<button type="button" class="lx-btn sm" data-gr-action="unequip" data-gr-id="${esc(r.entityId)}">卸下</button>`:''}${!u.maxed&&u.enough&&!u.paid?`<button type="button" class="lx-btn sm primary" data-gr-action="upgrade" data-gr-id="${esc(r.entityId)}">普通材料升级</button>`:''}</div></header>
        ${attrs?`<div class="dgr-attrs">${attrs}</div>`:''}
        <div class="dgr-chips">${els}${r.growth&&r.growth.value!==null?`<span class="dgr-chip">成长 ${esc(r.growth.value)}${num(r.growth.min)&&num(r.growth.max)?` · 区间 ${esc(r.growth.min)}–${esc(r.growth.max)}`:''}</span>`:''}${arr(r.runes).map(x=>`<span class="dgr-chip">${esc(x.name||x.label||'符文')}${x.text?' '+esc(x.text):''}</span>`).join('')}</div>
        <div class="dgr-upgrade"><b>${u.maxed?'培养进度':'下一级消耗'}</b>${u.maxed?`<span class="dgr-muted">${val(u.reason,'已满级，暂无下一阶消耗。')}</span>`:costs.length?costs.map(c=>`<span class="${c.enough?'':'lack'}">${val(c.name)} ${val(c.have,'未知')} / ${val(c.need)}</span>`).join(''):'<span class="dgr-muted">暂未返回消耗明细。</span>'}${u.paid?'<em>含点券消耗，只能到游戏内法宝入口操作。</em>':!u.maxed&&!u.enough&&u.reason?'<em>'+esc(u.reason)+'</em>':''}</div>
      </article>`;
    }).join(''):empty('当前存档没有读到法宝','从当前存档的背包和两个角色的已装备栏读取；不借用其他存档。');
    return `<div class="dgr-metrics">${head}</div><div class="dgr-section"><h3>法宝背包与穿戴 <small>每次只操作一件；升级核验材料后提交一次，不自动连续点</small></h3>${roles.length?`<div class="dgr-roleline">当前角色：${roles.map(x=>esc(x.name)).join(' · ')}</div>`:''}<div class="dgr-amulets">${cards}</div></div><p class="dgr-foot">装备、卸下和普通材料升级会向游戏服务器提交真实请求。冷却、点券档、材料不足会拒绝；二级密码只随本次请求发送，不保存、不回显、不写日志。</p>`;
  }

  function stovePanel(s){
    const f=s.furnace||{}, tabs=arr(s.tabs), rec=s.recommend||{}, rr=arr(rec.rows);
    const head=metric('炼丹炉境界',val(f.levelName??f.level,'—'),f.desc?.split('\n').at(-1)||(f.nextName?'下一境界：'+f.nextName:'当前境界'))+
      metric('炉熟练度',val(f.exp,'—')+' / '+val(f.expNext,'—'),'经验进度')+
      metric('灵魂',s.wallet?.spirit??'未读取','只展示，不在此兑换')+
      metric('角色数',arr(s.roles).length,s.hasRoles?'来自当前存档':'当前存档没有读到角色');
    const rate=v=>Number.isFinite(Number(v))?Number((Number(v)*100).toFixed(2))+'%':/^[0-9.]+%$/.test(v)?v:'—';
    const available=tabs.flatMap(t=>arr(t.groups).flatMap(g=>arr(g.recipes))).filter(r=>!r.locked&&r.single?.count>0);
    const train=available.filter(r=>r.exp>0&&Number(r.succRate)>0&&!arr(r.single.exchanges).length)
      .sort((a,b)=>b.exp*Math.min(1,b.succRate||0)-a.exp*Math.min(1,a.succRate||0))[0];
    const recHtml=rr.length?`<div class="dgr-recs">${rr.map(x=>{
      const item=available.find(t=>String(t.id)===String(x.composeId));
      const costs=arr(x.exchanges);
      return `<div><strong>${val(x.pillName||x.name,'丹药')}</strong>
        <span>${x.schoolName?esc(x.schoolName)+' · ':''}背包 ${val(x.bag,'—')} 颗 · 还缺 ${val(x.need,'—')} 颗</span>
        <b>建议炼制 ${val(x.count,'—')} 次</b>
        ${costs.length?'<small>需先置换：'+costs.map(e=>esc(e.sName||e.sId)+' × '+esc(e.num)+' → '+esc(e.tName||e.tId)).join('、')+'</small>':''}
        ${item&&item.exp>0?'<small>成功一次熟练度 +'+esc(item.exp)+'</small>':''}</div>`;
    }).join('')}</div>`:`<p class="dgr-muted">${val(rec.reason,'暂无可补的心法丹药。')}</p>`;
    const trainHint=train&&f.nextName?`<p class="dgr-source">提升熟练度：${val(train.name)} · 成功一次 +${val(train.exp)} · 现有材料可炼 ${val(train.maxCount||1)} 次。与补丹建议共用材料。</p>`:'';
    const nav=tabs.map((tab,i)=>`<button type="button" class="${i?'':'is-active'}" aria-pressed="${!i}" data-stove-tab="${i}">${val(tab.tab===5?'魂魄':tab.name)}</button>`).join('');
    const groups=tabs.map((tab,i)=>{
      return `<section data-stove-pane="${i}" ${i?'hidden':''}>${arr(tab.groups).map((group,idx)=>{
        const recipes=arr(group.recipes).filter(r=>!f.level||!r.composeLevel||r.composeLevel<=f.level),g=group.name;
        if(!recipes.length)return '';
        return `<details name="stove-${i}" class="dgr-fold dgr-stove-group" ><summary>${val(g,'其他')}<small>${recipes.length} 种 · 可炼制 ${recipes.filter(r=>!r.locked&&r.single?.count>=1).length} 种</small></summary><div class="dgr-list">${recipes.map(r=>{
        const mats=arr(r.mats).map(m=>`<span data-mat-name="${esc(m.name)}" data-need="${Number(m.need)}" data-own="${Number(m.own)}" class="dgr-chip ${m.short>0?'lack':''}">${val(m.name,'材料')} ${val(m.own,'—')} / ${val(m.need,'—')}${m.short>0?' · 差 '+esc(m.short):''}</span>`).join('');
        const single=r.single||{}, ex=arr(single.exchanges), canCraft=!r.locked&&single.count>=1;
        const exHtml=ex.length?'<p class="dgr-source">单次参考：用小材料同部位 1:1 等价替换：'+ex.map(e=>esc(val(e.sName,e.sId))+' ×'+esc(val(e.num,0))+' → '+esc(val(e.tName,e.tId))).join('；')+'</p>':'';
        return `<details class="dgr-row dgr-recipe"><summary><div><small>${esc(g||'炼制物品')}</small><strong>${val(r.name,'炼制物品')}</strong></div>${r.locked?'<span class="dgr-badge">未解锁</span>':canCraft?'<span class="dgr-badge green">可炼制</span>':'<span class="dgr-badge">材料不足</span>'}</summary><div class="dgr-detail">
          <div class="dgr-chips">${mats||'<span class="dgr-muted">暂未返回材料明细</span>'}</div>
          <p class="dgr-cardline">主要产物：${val(r.targetName,'—')}${r.composeLevel?' · 所需境界：'+esc(r.composeLevel)+' 重':''} · 成功后熟练度 +${val(r.exp,'—')}${r.succRate?' · 基础成功率 '+rate(r.succRate):''}${r.specialRate>0?' · 基础特殊率 '+rate(r.specialRate):''}</p>
          ${r.locked?`<p class="dgr-source">${val(r.lockText,'当前境界或前置关卡未满足。')}</p>`:exHtml}
          ${!r.locked?`<div class="dgr-actions" data-craft-box data-cap="${Number(r.maxCount??single.count)||0}">
            <label>炼制次数 <input type="number" style="width:76px;padding:7px;border:1px solid #91aacf;border-radius:8px;background:transparent;color:inherit" min="1" max="99" step="1" value="1" data-craft-count></label>
            <button type="button" class="lx-btn sm" data-craft-max ${canCraft?'':'disabled'}>最大 · ${Number(r.maxCount??single.count)||0}</button>
            <button type="button" class="lx-btn sm primary" data-gr-craft="${esc(r.id)}" ${canCraft?'':'disabled'}>炼制</button>
            <span role="status" class="warm" data-craft-note>${canCraft?'':'材料不足，无法炼制'}</span></div>`:''}
        </div></details>`;
      }).join('')}</div></details>`;
      }).join('')||'<p class="dgr-muted">当前境界尚未解锁本类物品。</p>'}</section>`;
    }).join('');
    return `<div class="dgr-metrics">${head}</div>
      <div class="dgr-section"><h3>炼丹推荐 <small>按已解锁心法和服丹顺序，扣除背包已有丹药</small></h3>${recHtml}${trainHint}</div>
      <div class="dgr-section"><h3>炼制物品 <small>仅显示当前境界可见物品 · 每批 1–99 次</small></h3><div class="dgr-tabs stove-tabs" aria-label="炼制分类">${nav}</div>${groups||empty('未读取到炼制物品','请重新读取当前存档。')}</div>
      <p class="dgr-foot">炼制可能先按材料需求把同部位小材料 1:1 等价替换，再按次数逐次炼制。回包未确认时请重新读取，不要直接重发。</p>`;
  }

  function shortcuts(feature){
    const tasks={
      monthlyCard:[['RUN_MONTHCARD_REWARD','月卡领奖'],['RUN_SHANFA_LIKE','善法堂免费点赞']],
      activityWelfare:[['RUN_GROWTH_CLAIM_ONLY','成长挑战领奖'],['RUN_NOVICE_GIFT','新手有礼'],['RUN_PERMANENT_FASHION','永久时装']]
    };
    const ops={
      runeBag:[['runes','批量出售灵符'],['runeWash','灵符免费洗练']],
      featherBag:[['featherWash','羽毛免费洗练']]
    };
    const links=tasks[feature]||ops[feature];
    if(!links)return '';
    return `<div class="fg-links">${links.map(([key,name])=>`<button type="button" class="lx-btn sm" ${tasks[feature]?'data-open-task':'data-growth-tool'}="${key}">${name} →</button>`).join('')}<small>只打开对应入口，不自动执行</small></div>`;
  }

  function monthlyPanel(s){
    const c=s.claim||{}, cards=Object.values(c.cards||{}), b=s.sweepBuff||{};
    const active=arr(c.activeCards).length;
    const buffDesc=String(b.describe||'').replace(/<br\s*\/?>/gi,'；').replace(/<[^>]*>/g,'');
    const rows=cards.length?cards.map(x=>`<article class="dgr-card"><header><div><small>月卡权益</small><strong>${val(x.name,'月卡')}</strong></div><span class="dgr-badge ${x.active?'green':''}">${x.active?'生效中':'已过期 / 未生效'}</span></header><p class="dgr-cardline">每日元宝：<b>${val(x.dailyYuanbao,'—')}</b> · 剩余/累计天数：${val(x.days,'—')}</p><p class="dgr-source">${x.claimedToday?'今日奖励已领取':'今日奖励尚未领取'}${x.isSweepCard?' · 速通月卡':''}</p></article>`).join(''):empty('当前存档没有读到已拥有的月卡','只显示当前存档实际持有的记录，不借用其他账号或存档。');
    return `<div class="dgr-metrics">${metric('服务器日期',val(c.todayKey),'按当前存档时间计算')}${metric('生效月卡',active,'只读核对，不在此领取')}${metric('今日可领取',c.canClaim?'有':'无 / 已领取','以游戏实际状态为准')}</div>
      <div class="dgr-section"><h3>月卡持有与领取状态 <small>领奖和点赞分别进入上方任务</small></h3><div class="dgr-pet-grid">${rows}</div>${b.name?`<div class="dgr-reason"><strong>${esc(b.name)}</strong><p>${esc(buffDesc||'暂无说明')}</p>${b.continueTime?`<small>持续时间：${esc(b.continueTime)}</small>`:''}</div>`:''}</div><p class="dgr-foot">本页仅展示当前账号的月卡与速通权益记录，不购买月卡、不领取奖励。领奖请使用现有日常任务或游戏内入口。</p>`;
  }

  function welfarePanel(s){
    const rows=arr(s.weekly), login=arr(s.loginRewards);
    const products=rows.length?`<div class="dgr-pet-grid">${rows.map(x=>`<article class="dgr-card"><header><div><small>${esc(x.source==='FestivalFree'?'免费礼包':'灵魂商品')}</small><strong>${val(x.name,'活动商品')}</strong></div><span class="dgr-badge blue">${val(x.badge,x.free?'免费':'活动')}</span></header><p class="dgr-cardline">${arr(x.items).map(i=>esc(i.name)+'×'+esc(i.count)).join(' · ')||'暂未返回奖励明细'}</p><p class="dgr-source">${arr(x.costs).length?'消耗：'+arr(x.costs).map(i=>esc(i.name)+'×'+esc(i.count)).join(' + '):'免费领取'}${x.limit!==undefined&&x.limit!==null?' · 限购/限领 '+esc(x.limit):''}</p></article>`).join('')}</div>`:empty('当前没有生效的节气免费礼包或灵魂商品','按当前活动与日期筛选；不在活动期时不展示旧活动，以免误导。');
    return `<div class="dgr-metrics">${metric('当前生效活动商品',rows.length,'来自当前活动与商城配置')}${metric('配置版本',val(s.version,'—'),'当前随应用提供的配表')}${metric('累计登录奖励',num(s.loginTotal)?s.loginTotal:'—','累计登录奖励档位总数')}</div>
      <div class="dgr-section"><h3>活动福利参考 <small>配表与日期筛选，不代表当前账号可领取数量或已领取状态</small></h3>${products}</div>
      <div class="dgr-section"><h3>累计登录 · 奖励档位</h3>${login.length?`<div class="dgr-table-wrap"><table class="dgr-table"><thead><tr><th>阶段</th><th>奖励内容</th><th>数量</th></tr></thead><tbody>${login.map(x=>`<tr><td>${val(x.day)}</td><td>${val(x.name)}</td><td>${val(x.count)}</td></tr>`).join('')}</tbody></table></div>`:empty('没有读到登录奖励配表','当前未返回奖励档位。')}</div>
      <p class="dgr-foot">只读参考，不提交领取或购买。实际可领项目、次数与奖励以当前账号游戏内记录为准；领取可转到现有福利任务页。</p>`;
  }

  function itemBagPanel(s,kind){
    const rows=arr(s.rows), feather=kind==='featherBag';
    const cards=rows.length?rows.map(x=>{
      const attrs=arr(x.attrs).map(a=>`<span><small>${val(a.label||a.name,'属性')}</small><b>${esc(a.text??a.value??'—')}</b></span>`).join('');
      return `<article class="dgr-amulet"><header><div><div class="dgr-titleline"><strong>${val(x.name,feather?'羽毛':'灵符')}</strong><span class="dgr-badge blue">${val(x.quality_name,'未知品质')}</span>${x.locked?'<span class="dgr-badge">已锁定</span>':''}</div><small>${feather?'羽毛背包':(x.part_text?'灵符 · '+esc(x.part_text):'灵符背包')}${x.entityId?' · '+esc(String(x.entityId).slice(0,20)):''}</small></div>${num(x.power)?'<span class="dgr-badge green">战力 '+esc(x.power)+'</span>':''}</header>${attrs?`<div class="dgr-attrs">${attrs}</div>`:'<p class="dgr-muted">暂未返回这件物品的属性词条。</p>'}<div class="dgr-upgrade"><b>${feather?'分解可得':'出售参考'}</b>${feather?`<span>羽枝 × ${val(x.resolve_num,'—')}</span>`:`<span>单价 ${val(x.price,'—')}${x.sellable===false?' · 不可出售':''}</span>`}</div>${feather&&x.stamp?`<button class="lx-btn sm" data-gr-feather="${esc(x.entityId)}">分解这一根</button>`:''}</article>`;
    }).join(''):empty(feather?'当前背包没有读到羽毛':'当前背包没有读到灵符','只读取当前账号、当前存档的背包明细；已穿戴和背包内物品分开列出。');
    return `<div class="dgr-metrics">${metric(feather?'羽毛件数':'灵符件数',rows.length,'当前背包实际读取')}${metric('已锁定',rows.filter(x=>x.locked).length,'只读标识')}${metric('最高品质',rows.length?val(rows[0].quality_name):'—','品质排序')}</div>
      <div class="dgr-section"><h3>${feather?'羽毛背包':'灵符背包'}明细 <small>${feather?'仅允许逐根分解未锁定的 1、2 品质羽毛，其余受保护':'出售请使用上方入口'}</small></h3><div class="dgr-amulets">${cards}</div></div><p class="dgr-foot">物品、词条、锁定状态与估值以游戏内记录为准。出售、分解及批量整理请使用原有的背包与仓库入口。</p>`;
  }

  const BAR_TONE={done:'good',failed:'warn',incomplete:'warn',stopped:'muted',stale:'muted',blocked:'muted'};
  const clockAt=at=>{ if(!at)return ''; const d=new Date(at); return Number.isNaN(d.getTime())?'':String(d.getHours()).padStart(2,'0')+':'+String(d.getMinutes()).padStart(2,'0'); };
  function growthBar(o){
    return `<div class="dgr-record lx-status ${BAR_TONE[o.state]||''}" data-gr-status="${esc(o.state)}" data-lx-status="${esc(o.state)}" role="status"><div><strong>${esc(o.title)} · ${esc(o.label)}${o.kind?` · ${esc(o.kind)}`:''}</strong><p>${esc(o.text||'')}</p>${o.note?`<small>${esc(o.note)}</small>`:''}</div>${o.stop||''}</div>`;
  }
  function renderRecord(){
    const id=S.active, title=FEATURES[id]||'养成助手', r=S.record, cache=S.cache[id], at=clockAt(cache&&cache.at);
    const own=r&&r.feature===id?r:null, other=r&&r.feature!==id?r:null;
    const otherLabel=other?`另一项养成任务「${FEATURES[other.feature]||other.feature}」正在处理；结束后可读取本页。`:'';
    if(own&&own.busy){
      const st=own.status||'starting', action=own.kind==='action';
      const label=action?(st==='running'?'操作中':STATUS[st]||st):(STATUS[st]||st);
      return growthBar({state:st,title,label,kind:action?'真实游戏操作':'真实存档查询',text:own.message||(action?'正在提交本次操作。':'正在处理当前存档。'),
        note:own.progress&&own.progress!==own.message?own.progress:'',stop:'<button type="button" class="lx-btn sm" data-gr-stop>停止本次</button>'});
    }
    if(S.loading)return growthBar({state:'running',title,label:'读取中',kind:'真实存档查询',text:'正在处理当前存档。',note:'正在连接当前账号与存档，读取游戏当前资料…'});
    if(other&&other.busy){
      if(cache)return growthBar({state:'stale',title,label:'上次读取',kind:'真实存档查询',text:`${otherLabel}${at?`下方为上次读取（${at}）的资料。`:'下方仍为上次读取的资料。'}`});
      return growthBar({state:'idle',title,label:STATUS.idle||'待读取',kind:'真实存档查询',text:otherLabel});
    }
    if(own){
      const st=own.status||'starting', action=own.kind==='action';
      const label=action?(st==='running'?'操作中':STATUS[st]||st):(STATUS[st]||st);
      if(st==='done'&&!action&&!cache)
        return growthBar({state:'failed',title,label:'未完成',kind:'真实存档查询',text:'本次读取没有返回可显示的当前存档资料，请重新读取。'});
      let note='';
      if(!action&&st==='done'&&at)note=`上次读取 ${at}`;
      else if(!action&&st!=='done'&&at)note=`下方仍为上次读取（${at}）的资料，本次未更新。`;
      return growthBar({state:st,title,label,kind:action?'真实游戏操作':'真实存档查询',text:own.message||(action?'操作结果已返回。':st==='done'?'已读取当前存档并整理最新进度。':''),note});
    }
    if(cache)return growthBar({state:'done',title,label:'已完成',kind:'真实存档查询',text:'已读取当前存档并整理最新进度。',note:at?`上次读取 ${at}`:''});
    if(S.error){
      const noAccount=/没有已连接的游戏账号|尚未连接|账号或存档|请先选择账号/.test(S.error);
      return growthBar({state:noAccount?'blocked':'failed',title,label:noAccount?'未连接账号':'未完成',kind:'真实存档查询',
        text:noAccount?'请先在「账号与登录」连接当前账号与存档，再读取本页。':'本次读取未完成，请检查服务连接后重试。'});
    }
    return growthBar({state:'idle',title,label:'待读取',kind:'真实存档查询',text:'读取当前存档后查看本页最新进度。'});
  }

  window.growthPreview=(id,scope)=>{
    const data=scope&&S.scope===scope?S.cache[id]?.state:null;
    if(!data)return '<p class="preview-note">'+({petOverview:'灵宠资质 · 装备进阶',gearAdvance:'装备洗练 · 连续进阶',heartOverview:'六系心法 · 服丹进度',magicWeapon:'法宝属性 · 穿戴 · 升级',stove:'炉境界 · 配方 · 材料缺口',monthlyCard:'月卡权益 · 今日领取 · 速通特权',activityWelfare:'活动日期 · 福利清单',featherBag:'品质 · 属性词条 · 分解数量',runeBag:'部位 · 词条 · 战力 · 出售参考'}[id])+'　·　点击读取</p>';
    const panel={petOverview:petPanel,gearAdvance:gearPanel,heartOverview:heartPanel,magicWeapon:magicPanel,stove:stovePanel,monthlyCard:monthlyPanel,activityWelfare:welfarePanel}[id];
    return panel?panel(data):itemBagPanel(data,id);
  };
  function render(){
    const root=S.mounted; if(!root||!root.isConnected||!S.active)return;
    const s=activeCache(), r=S.record;
    const rBusy=!!(r&&r.busy);
    const otherNote=rBusy&&r.feature!==S.active&&!s?`另一项养成任务「${FEATURES[r.feature]||r.feature}」正在处理，完成后可读取本页。`:'';
    let body='';
    if(S.loading&&!s){body=empty('正在读取当前存档','只读取当前账号的存档，请稍候。');}
    else if(!s){body=rBusy?'':empty('尚未取得这项数据','点击右上角重新读取。'+(otherNote||''));}
    else if(S.active==='petOverview')body=petPanel(s);
    else if(S.active==='gearAdvance')body=gearPanel(s);
    else if(S.active==='heartOverview')body=heartPanel(s);
    else if(S.active==='magicWeapon')body=magicPanel(s);
    else if(S.active==='stove')body=stovePanel(s);
    else if(S.active==='monthlyCard')body=monthlyPanel(s);
    else if(S.active==='activityWelfare')body=welfarePanel(s);
    else if(S.active==='featherBag')body=itemBagPanel(s,'featherBag');
    else if(S.active==='runeBag')body=itemBagPanel(s,'runeBag');
    const sub={petOverview:'查看灵宠、资质与下一阶材料缺口；读取当前存档。',gearAdvance:'按角色与身上装备选择普通材料洗练或进阶。',heartOverview:'六系心法等级、已服丹药与十殿阎罗参考。',magicWeapon:'查看法宝属性、角色穿戴、普通升级预检与单次操作。',stove:'查看炉境界、炼制物品和材料缺口；可选择次数并核对材料。',monthlyCard:'查看当前账号持有的月卡、今日领取状态与速通特权。',activityWelfare:'按当前活动和日期查看活动福利参考。',featherBag:'逐件查看背包羽毛的品质、属性词条与分解数量。',runeBag:'逐件查看背包灵符的部位、词条、战力与出售参考。'}[S.active];
    const isGrowth=!!TABS.find(x=>x[0]===S.active);
    const extraMeta={monthlyCard:['月','每日必做'],activityWelfare:['福','每日必做'],featherBag:['羽','背包整理'],runeBag:['符','背包整理']}[S.active];
    const note=S.requeue?'已记下刷新，当前读取结束后会重新读取最新存档。':rBusy?`${r.label||'养成助手'}正在处理，结束后会显示核对结果。`:'只作用于当前已登录账号与存档；数值与奖励以游戏内为准。';
    const accountIssue=!s&&S.error&&/没有已连接的游戏账号|尚未连接|账号或存档|请先选择账号/.test(S.error);
    root.innerHTML=`<header class="ref-card-head"><span class="ref-card-icon">${window.lanyueMark(S.active)}</span><h1>${FEATURES[S.active]||'角色养成'}</h1><button type="button" class="lx-btn outline sm lx-right" data-gr-refresh ${rBusy&&r.kind!=='read'?'disabled':''}>${rBusy&&r.kind==='read'?'读取中…':'重新读取当前存档'}</button></header>
      <div class="dgr-body">${renderRecord()}${S.error&&!accountIssue?`<div class="dgr-error">${esc(S.error)}</div>`:''}${!rBusy?shortcuts(S.active):''}${body}
        ${rBusy&&!S.requeue?'':`<div class="dgr-toolbar"><span>${esc(note)}</span></div>`}
      </div>`;
    syncForge($('.fg-box',root));
  }

  function renderConfirm(){
    let layer=$('#growthConfirm');
    if(!layer){layer=document.createElement('div');layer.id='growthConfirm';layer.className='dgr-modal-layer';document.body.appendChild(layer);}
    const c=S.confirm; if(!c){layer.hidden=true;layer.innerHTML='';return;}
    if(c.params){
      layer.hidden=false;
      layer.innerHTML=`<div class="dgr-modal-card" role="dialog" aria-modal="true" aria-label="确认${esc(c.title)}"><span class="dgr-eyebrow">当前账号与存档 · 真实操作</span><h2>确认${esc(c.title)}？</h2><p>${esc(c.detail)}</p>
        ${['advance','wash','discard'].includes(c.action)?'<label class="dgr-password">二级密码（如需要）<span>留空使用「游戏与配置」已启用的密码；临时填写可覆盖本次，不保存。</span><input type="password" autocomplete="off" data-fg-pin maxlength="128" placeholder="留空使用已启用密码"></label>':''}
        <p class="dgr-modal-sub">${c.feature==='gearAdvance'?'普通材料模式，不购买、不使用点券。':''}结果不明即停，不自动重试。</p>
        ${S.record?.status==='incomplete'?'<p>上次操作未确认，请先核对游戏内结果。</p>':''}
        ${c.error?'<p role="alert">'+esc(c.error)+'</p>':''}
        <label class="dgr-ack"><input type="checkbox" data-gr-ack ${c.ack?'checked':''} ${S.submitting?'disabled':''}>我已核对目标、消耗和上次操作结果，确认本次提交。</label>
        <footer><button class="lx-btn" data-gr-cancel ${S.submitting?'disabled':''}>取消</button><button class="lx-btn primary" data-gr-submit ${S.submitting||!c.ack?'disabled':''}>${S.submitting?'提交中…':'确认'+esc(c.title)}</button></footer></div>`;
      return;
    }
    if(c.action==='craft'){
      const r=c.recipe||{}, single=c.plan, ex=arr(single.exchanges), mats=arr(single.mats);
      const prevUnc=S.record&&S.record.status==='incomplete'&&S.record.kind==='action';
      layer.hidden=false;
      layer.innerHTML=`<div class="dgr-modal-card" role="dialog" aria-modal="true" aria-label="确认炼制 ${c.count} 次？"><button type="button" class="dgr-x" data-gr-cancel aria-label="取消">×</button><span class="dgr-eyebrow">真实游戏操作 · 炼丹炉</span><h2>确认炼制 ${c.count} 次？</h2><p class="dgr-modal-sub">只使用当前已登录账号与存档；整批预检后逐次提交，次数不等于成品数量。</p>
        ${prevUnc?'<div class="dgr-modal-warn"><b>上次真实操作未确认</b><p>可能已经发生材料替换、消耗或炼制。请先重新读取或到游戏核对；本次勾选代表你确认继续新的真实提交，系统不会自动重发上次操作。</p></div>':''}
        <dl class="dgr-review"><dt>物品</dt><dd>${val(r.name,'炼制物品')} · 炼制 ${c.count} 次</dd><dt>主要产物</dt><dd>${val(r.targetName,'—')}</dd><dt>预检材料</dt><dd>${mats.length?mats.map(m=>esc(val(m.name,'材料'))+' ×'+esc(val(m.total,m.need,'—'))).join('，'):'以最新配方为准'}</dd>${ex.length?`<dt>先做等价替换</dt><dd>${ex.map(e=>esc(val(e.sName,e.sId))+' ×'+esc(val(e.num,'—'))+' → '+esc(val(e.tName,e.tId))+' ×'+esc(val(e.num,'—'))).join('；')}</dd>`:''}</dl>
        <div class="dgr-modal-warn"><b>会消耗真实材料</b><p>${ex.length?'本次会先按需发送小材料同部位 1:1 替换，再逐次炼制。':'本次将按预检用量逐次炼制。'}是否成功、是否触发熟练度变化与最终到账以游戏回包和最新存档为准。回包未确认时不会自动重试，请重新读取核对。</p></div>
        ${c.error?`<div class="dgr-error">${esc(c.error)}</div>`:''}
        <label class="dgr-ack"><input type="checkbox" data-gr-ack ${c.ack?'checked':''} ${S.submitting?'disabled':''}><span>我已核对当前账号、存档、物品与材料影响，确认向游戏提交这批炼制请求。</span></label>
        <footer><button type="button" class="lx-btn" data-gr-cancel ${S.submitting?'disabled':''}>取消，不提交</button><button type="button" class="lx-btn primary" data-gr-submit ${S.submitting||!c.ack?'disabled':''}>${S.submitting?'正在提交…':`确认炼制 · ${c.count} 次`}</button></footer></div>`;
      return;
    }
    const r=c.row||{}, role=c.roleObj||{};
    const action=c.action==='equip'?'装备到'+esc(role.name||'角色'):c.action==='unequip'?'从当前角色卸下':'普通材料升级';
    const title=c.action==='equip'?'确认装备这件法宝？':c.action==='unequip'?'确认卸下这件法宝？':'确认升级这件法宝？';
    const risk=c.action==='equip'?'会替换该角色当前法宝；若原法宝在冷却中，提交前核对会拒绝，不会强行替换。':c.action==='unequip'?'卸下后该法宝回到背包，对应属性与战力可能立即变化；冷却中不会提交。':'会消耗核对列出的材料与灵魂；只提交一次，不自动连点，不购买点券材料或点券升级档。';
    const prevUnc=S.record&&S.record.status==='incomplete'&&S.record.kind==='action';
    const costs=arr(r.upgrade?.costs).map(x=>`${esc(x.name)} ${esc(x.have??'未知')} / ${esc(x.need)}`).join('，');
    layer.hidden=false;
    layer.innerHTML=`<div class="dgr-modal-card" role="dialog" aria-modal="true" aria-label="${title}"><button type="button" class="dgr-x" data-gr-cancel aria-label="取消">×</button><span class="dgr-eyebrow">真实游戏操作 · 法宝</span><h2>${title}</h2><p class="dgr-modal-sub">只使用当前已登录账号与存档，不模拟结果，不改写其他账号数据。</p>
      ${prevUnc?'<div class="dgr-modal-warn"><b>上次法宝操作未确认</b><p>可能已经有穿戴或升级生效。请先到游戏或重新读取核对；本次勾选代表你确认继续新的真实提交，系统不会自动重发上次操作。</p></div>':''}
      <dl class="dgr-review"><dt>操作</dt><dd>${action}</dd><dt>法宝</dt><dd>${val(r.name,'法宝')}${num(r.level)?' · Lv.'+esc(r.level):''}${r.equippedText?' · '+esc(r.equippedText):''}</dd>${c.action==='upgrade'&&costs?`<dt>预检消耗</dt><dd>${costs}</dd>`:''}</dl>
      ${c.action==='upgrade'?`<label class="dgr-password">二级密码<span>留空使用「游戏与配置」已启用的密码；临时填写可覆盖本次，不保存、不写日志。</span><input type="password" autocomplete="off" maxlength="128" data-gr-password placeholder="留空使用已启用密码"></label>`:''}
      <div class="dgr-modal-risk"><b>执行前请确认</b><p>${risk}${prevUnc?' 本次为核对后的新提交。':''}</p></div>
      ${c.error?`<div class="dgr-error">${esc(c.error)}</div>`:''}
      <label class="dgr-ack"><input type="checkbox" data-gr-ack ${c.ack?'checked':''} ${S.submitting?'disabled':''}><span>我已核对当前账号、存档、所选法宝与上述影响，确认向游戏提交这一次请求。</span></label>
      <footer><button type="button" class="lx-btn" data-gr-cancel ${S.submitting?'disabled':''}>取消，不提交</button><button type="button" class="lx-btn primary" data-gr-submit ${S.submitting||!c.ack?'disabled':''}>${S.submitting?'正在提交…':'确认提交 · 仅一次'}</button></footer></div>`;
  }

  function openConfirm(action,id,roleIndex,count=1){
    if(busyRecord()||S.submitting)return;
    const s=activeCache(); if(!s)return;
    if(action==='craft'){
      if(S.active!=='stove')return;
      const recipe=arr(s.tabs).flatMap(t=>arr(t.groups)).flatMap(g=>arr(g.recipes)).find(x=>String(x.id)===String(id));
      if(!recipe||recipe.locked||!(recipe.single&&recipe.single.count>=1))return;
      if(!Number.isInteger(count)||count<1||count>99||count>Number(recipe.maxCount??recipe.single.count))return;
      const mats=arr(recipe.batchMats).length?recipe.batchMats.map(m=>{
        const total=m.need*count;
        let left=Math.max(0,total-m.fromBag);
        const subs=arr(m.subs).map(e=>{const num=Math.min(left,e.num);left-=num;return {...e,num};}).filter(e=>e.num);
        return {...m,total,subs};
      }):arr(recipe.single.mats);
      const exchanges=arr(recipe.batchMats).length?mats.flatMap(m=>m.subs):arr(recipe.single.exchanges);
      S.confirm={action:'craft',recipe,count,plan:{mats,exchanges},scope:S.scope,ack:false,error:''};renderConfirm();return;
    }
    if(S.active!=='magicWeapon')return;
    const row=arr(s.amulets).find(x=>String(x.entityId)===String(id)); if(!row)return;
    const roleObj=arr(s.roles).find(x=>x.index===Number(roleIndex));
    if(action==='equip'&&(!roleObj||!row.canEquip))return;
    if(action==='unequip'&&(row.equipped===null||row.equipped===undefined))return;
    if(action==='upgrade'&&(row.upgrade?.maxed||row.upgrade?.paid||!row.upgrade?.enough))return;
    S.confirm={action,row,roleObj,scope:S.scope,ack:false,error:''}; renderConfirm();
  }
  function closeConfirm(){S.confirm=null;renderConfirm();}

  async function submitConfirm(){
    const c=S.confirm;if(!c||S.submitting||!c.ack||busyRecord())return;
    const gen=S.generation;
    // Both password fields must be captured before rerender destroys the modal.
    const pin=$('#growthConfirm [data-fg-pin]')?.value||'';
    const magicPin=$('#growthConfirm [data-gr-password]')?.value||'';
    S.submitting=true;c.error='';renderConfirm();
    try{
      const sc=await scope(gen);
      if(S.confirm!==c||gen!==S.generation)return;
      if(!c.scope||c.scope!==sc)throw new Error('账号或存档已变化，本次未提交；请先重新读取并核对当前存档。');
      if(c.params){
        if(S.active!==c.feature)throw new Error('页面已切换，取消并重新选择。');
        const params={...c.params};if(['advance','wash','discard'].includes(c.action))params.password=pin;
        const reply=await api({cmd:'start',scope:sc,feature:c.feature,params,confirm:true,acknowledge_unknown:S.record?.status==='incomplete'});
        if(gen!==S.generation)return;
        adopt(reply,gen);S.submitting=false;S.confirm=null;S.error='';renderConfirm();render();schedule();return;
      }
      if(c.action==='craft'){
        const old=S.record;
        const reply=await api({cmd:'start',scope:sc,feature:'stove',params:{action:'craft',composeId:c.recipe.id,count:c.count},confirm:true,acknowledge_unknown:!!(old?.kind==='action'&&old.status==='incomplete')});
        if(S.confirm!==c||gen!==S.generation)return;
        adopt(reply,gen);
        S.submitting=false;S.confirm=null;S.error='';renderConfirm();render();schedule();return;
      }
      const params={action:c.action,entityId:String(c.row.entityId)};
      if(c.action==='equip')params.role=c.roleObj.index;
      if(c.action==='upgrade')params.password=magicPin;
      const old=S.record;
      const reply=await api({cmd:'start',scope:sc,feature:'magicWeapon',params,confirm:true,acknowledge_unknown:!!(old?.kind==='action'&&old.status==='incomplete')});
      if(S.confirm!==c||gen!==S.generation)return;
      adopt(reply,gen);
      S.submitting=false;S.confirm=null;S.error='';renderConfirm();render();schedule();
    }catch(e){if(S.confirm===c&&gen===S.generation){S.submitting=false;S.confirm.error=e.message;S.confirm.ack=false;}renderConfirm();}
  }

  async function stop(){
    const r=S.record;if(!r||!r.busy)return;
    const gen=S.generation;
    try{const reply=await api({cmd:'stop',id:r.id});if(gen===S.generation)adopt(reply,gen);}catch(e){if(gen===S.generation)S.error=e.message;}render();schedule(gen);
  }

  function bind(){
    const layer=$('#growthConfirm');
    if(layer&&!layer.dataset.grBound){
      layer.dataset.grBound='1';
      layer.addEventListener('click',e=>{
        if(e.target===layer||e.target.closest('[data-gr-cancel]')){if(!S.submitting)closeConfirm();}
        else if(e.target.closest('[data-gr-submit]'))submitConfirm();
      });
      layer.addEventListener('change',e=>{
        if(e.target.matches('[data-gr-ack]')&&S.confirm){S.confirm.ack=e.target.checked;const b=$('[data-gr-submit]',layer);if(b)b.disabled=S.submitting||!S.confirm.ack;}
      });
      layer.addEventListener('keydown',e=>{if(e.key==='Escape'&&!S.submitting)closeConfirm();});
    }
    document.addEventListener('keydown',e=>{if(e.key==='Escape'&&S.confirm&&!S.submitting)closeConfirm();});
  }
  function craftInput(box){
    const n=Number(box.querySelector('[data-craft-count]').value),cap=Number(box.dataset.cap);
    const msg=!Number.isInteger(n)||n<1||n>99?'请输入 1–99 的整数':n>cap?`材料不足，最多可炼 ${cap} 次`:'';
    const recipe=box.closest('.dgr-recipe');
    const valid=Number.isInteger(n)&&n>=1&&n<=99;
    recipe.querySelectorAll('[data-mat-name]').forEach(chip=>{
      const own=Number(chip.dataset.own),need=Number(chip.dataset.need)*(valid?n:1);
      chip.textContent=chip.dataset.matName+' '+own+' / '+need+(own<need?' · 差 '+(need-own):'');
      chip.classList.toggle('lack',own<need);
    });
    const badge=recipe.querySelector('summary .dgr-badge');
    badge.textContent=!valid?'次数无效':msg?'材料不足':'可炼制';
    badge.classList.toggle('green',!msg);
    box.querySelector('[data-craft-note]').textContent=msg;
    box.querySelector('[data-gr-craft]').disabled=!!msg;
    return msg?0:n;
  }
  document.addEventListener('input',e=>{if(e.target.matches('[data-craft-count]'))craftInput(e.target.closest('[data-craft-box]'));});
  document.addEventListener('click',e=>{
    const root=S.mounted;if(!root||!root.isConnected)return;
    if(root.contains(e.target)){
      const reset=e.target.closest('[data-pet-reset]');
      if(reset){
        const panel=reset.closest('[data-pet-panel]');
        $('[data-pet-search]',panel).value='';
        for(const el of panel.querySelectorAll('select'))el.selectedIndex=0;
        filterPets(panel);return;
      }
      const fill=e.target.closest('[data-fg-fill]');
      if(fill){
        const box=fill.closest('.fg-box'),[role,item]=selection(box),kind=fill.dataset.fgFill;
        const rows=goalRows(box),anySelected=rows.some(x=>x.lock.checked);
        for(const {input,lock} of rows){
          if(kind==='clear'){input.value='0';lock.checked=false;continue;}
          if(anySelected&&!lock.checked)continue;
          const field=item.forge.fields.find(t=>t.key===input.dataset.fgGoal);
          if(field){input.value=field[kind]??0;lock.checked=Number(input.value)>0;}
        }
        rememberGoals(box,role,item);syncForge(box);return;
      }
      const max=e.target.closest('[data-fg-max]');
      if(max){
        const el=$('[data-fg-count]',max.closest('.fg-box'));
        el.value=el.max;el.dispatchEvent(new Event('input',{bubbles:true}));return;
      }
      const jump=e.target.closest('[data-fg-jump]');
      if(jump){
        const box=$('.fg-box',root);
        if(!box)return;
        const [r,x]=selection(box);
        if(r.index!==Number(jump.dataset.role)||x?.part!==jump.dataset.fgJump){
          box.innerHTML=forgeBox(activeCache(),Number(jump.dataset.role),jump.dataset.fgJump);
          syncForge(box);
        }
        box.scrollIntoView({block:'center'});$('[data-fg-part]',box).focus({preventScroll:true});return;
      }
      const op=e.target.closest('[data-forge],[data-pet-do],[data-gr-feather]');if(op){prepareOperation(op);return;}
      const stoveTab=e.target.closest('[data-stove-tab]');
      if(stoveTab){
        root.querySelectorAll('[data-stove-tab]').forEach(b=>{b.classList.toggle('is-active',b===stoveTab);b.setAttribute('aria-pressed',String(b===stoveTab));});
        root.querySelectorAll('[data-stove-pane]').forEach(p=>p.hidden=p.dataset.stovePane!==stoveTab.dataset.stoveTab);
        return;
      }
      const craftBox=e.target.closest('[data-craft-box]');
      if(craftBox&&e.target.closest('[data-craft-max]')){craftBox.querySelector('input').value=craftBox.dataset.cap;craftInput(craftBox);return;}
      const craft=e.target.closest('[data-gr-craft]');
      if(craftBox&&craft){const n=craftInput(craftBox);if(n)openConfirm('craft',craft.dataset.grCraft,null,n);return;}
      const act=e.target.closest('[data-gr-action]');if(act){openConfirm(act.dataset.grAction,act.dataset.grId,act.dataset.grRole);return;}
      if(e.target.closest('[data-gr-stop]')){stop();return;}
      if(e.target.closest('[data-gr-refresh]')){
        const r=S.record;
        if(r&&r.busy&&r.kind!=='read')return;
        S.active=fromHash();
        if(S.reading||S.loading||(r&&r.busy)){S.requeue=true;render();return;}
        S.loading=true;render();void load(true);return;
      }
    }
  });

  window.addEventListener('ly-scope-reset',()=>{
    clearTimer();
    S.generation++;S.loadToken++;S.reading=false;S.readingGen=-1;S.requeue=false;S.loading=false;S.submitting=false;S.polling=false;
    S.scope=null;S.cache={};S.record=null;S.confirm=null;S.mounted=null;S.error='';S.active=fromHash();
    forgeDrafts.clear();forgePick=null;
    renderConfirm();
  });
  function ensure(){
    const id=fromHash();
    if(S.confirm?.params&&S.confirm.feature!==id&&!S.submitting)closeConfirm();
    if(!id){S.mounted=null;S.active='';clearTimer();return;}
    const root=$('#growthSlot');
    if(!root||!root.isConnected)return;
    if(S.mounted===root&&root.dataset.grFeature===id&&S.active===id)return;
    S.mounted=root;root.dataset.grFeature=id;bind();load();
  }
  let pending=false;
  const kick=()=>{if(pending)return;pending=true;requestAnimationFrame(()=>{pending=false;try{ensure();}catch(e){S.error=e.message;}});};
  const startObserve=()=>{const app=$('#lxApp');if(app)new MutationObserver(kick).observe(app,{childList:true,subtree:true});kick();};
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',startObserve);else startObserve();
  window.addEventListener('hashchange',kick);
})();

