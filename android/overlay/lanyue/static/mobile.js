(function(){
  "use strict";
  const small=()=>matchMedia("(max-width:1000px)").matches;
  const svg=(d)=>'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+d+'</svg>';
  const glyphs={
    daily:svg('<rect x="4" y="5" width="16" height="16" rx="3"/><path d="M8 3v4m8-4v4M4 10h16m-11 5 2 2 4-4"/>'),
    brush:svg('<path d="m4 4 7 7m9-7-7 7M3 16l5 5m8-5 5 5m-1-17-5 1 4 4zM4 4l5 1-4 4zM9 14l-4 4m10-4 4 4"/>'),
    bag:svg('<rect x="5" y="7" width="14" height="14" rx="3"/><path d="M9 7V5a3 3 0 0 1 6 0v2m-7 6h8m-4-2v4"/>'),
    more:svg('<circle cx="5" cy="12" r="1.5"/><circle cx="12" cy="12" r="1.5"/><circle cx="19" cy="12" r="1.5"/>'),
    menu:svg('<path d="M4 6h16M4 12h16M4 18h16"/>')
  };
  const close=()=>{document.body.classList.remove("ly-mobile-open");document.querySelector(".mobile-nav-toggle")?.setAttribute("aria-expanded","false");document.querySelector("[data-mobile-menu]")?.setAttribute("aria-expanded","false");};
  const toggle=()=>{const open=document.body.classList.toggle("ly-mobile-open");document.querySelector(".mobile-nav-toggle")?.setAttribute("aria-expanded",String(open));document.querySelector("[data-mobile-menu]")?.setAttribute("aria-expanded",String(open));};
  let planOpen=false,scheduled=false, searchOpen=false;
  const add=()=>{
    scheduled=false;
    const shell=document.querySelector(".lx-app"), bar=shell?.querySelector(".lx-topbar"), work=shell?.querySelector(".lx-workspace"),side=shell?.querySelector(".lx-sidebar");
    if(!bar||!work||!side||!small())return;
    if(shell.classList.contains("mobile-shell"))return;
    shell.classList.add("mobile-shell");
    // The native phone top bar has only one account icon. When logged in,
    // use it for the existing save picker; its footer still provides the
    // separate account list. No automatic account or save mutation.
    const accountButton=bar.querySelector(".lx-top-account.is-loaded");
    if(accountButton){
      accountButton.dataset.quickPick="saves";
      accountButton.setAttribute("aria-label","快捷切换存档");
      accountButton.setAttribute("title","快捷切换存档与账号");
    }
    const menu=document.createElement("button");menu.type="button";menu.className="mobile-nav-toggle";menu.setAttribute("aria-label","打开功能菜单");menu.setAttribute("aria-expanded",String(document.body.classList.contains("ly-mobile-open")));menu.innerHTML=glyphs.menu;menu.addEventListener("click",e=>{e.stopPropagation();toggle();});bar.prepend(menu);
    const title=document.createElement("div");title.className="mobile-title";const name=document.createElement("strong");name.textContent="懒月工作台";const crumb=bar.querySelector('.lx-crumb strong');const p=document.createElement("small");const account=bar.querySelector('.lx-top-account');const slot=account?.dataset.selectedSave||side.querySelector('.lx-save-copy strong')?.textContent?.match(/存档\s*\d+/)?.[0];const play=account?.dataset.playSession||'';p.textContent=crumb?.textContent||(slot?slot+' · v1.0':'v1.0 · 日常方案');title.append(name,p);menu.after(title);
    const plan=bar.querySelector(".plan-strip");if(plan)bar.after(plan);
    if(plan){
      const trigger=document.createElement("button");trigger.type="button";trigger.className="mobile-title plan-trigger";
      trigger.setAttribute("aria-label","查看或切换日常方案");trigger.append(name,p);title.replaceWith(trigger);
      name.textContent=work.querySelector(".ref-card-head h1")?.textContent||"一键日常";
      const refresh=()=>{
        const label=plan.querySelector(".plan-tab.current [data-plan-switch] span")?.textContent||"方案";
        p.textContent=(slot?slot+" · ":"")+label+(play?" · "+play:"");
        plan.classList.toggle("phone-fold",!planOpen);
        trigger.setAttribute("aria-expanded",String(planOpen));
      };
      trigger.addEventListener("click",e=>{e.stopPropagation();planOpen=!planOpen;refresh()});
      refresh();new MutationObserver(refresh).observe(plan,{childList:true,subtree:true});
    }
    else if(crumb?.textContent){name.textContent=crumb.textContent;p.textContent=[slot,play].filter(Boolean).join(' · ')||'懒月工作台'}
    bar.querySelector('.ly-log-trigger')?.setAttribute('aria-label','运行日志');
    const active=work.querySelector('.ot-tabs [data-ref-tab][aria-pressed=true],.lx-daily-tabs .is-active');
    if(active)requestAnimationFrame(()=>{const rail=active.parentElement;if(!rail)return;
      if(active.offsetLeft+active.offsetWidth>rail.clientWidth-8)rail.scrollLeft=active.offsetLeft-rail.clientWidth/2+active.offsetWidth/2;
    });

    const tray=document.createElement("section");tray.className="mobile-drawer-tools";tray.setAttribute("aria-label","常用工具");
    const all=bar.querySelector(".lx-top-tool[data-route=legacy],.lx-top-tool[data-route=daily]"),theme=bar.querySelector(".ly-theme"),run=bar.querySelector("[data-run-all]");
    if(all)tray.append(all);if(theme)tray.append(theme);
    const notice=side.querySelector(".ly-announce-tools");if(notice){notice.querySelector("[data-new-version]")?.addEventListener("click",close);tray.append(notice);}if(run)tray.append(run);
    const nav=side.querySelector(".lx-nav");nav?.before(tray);
    const bottom=document.createElement("nav");bottom.className="mobile-bottom";bottom.setAttribute("aria-label","快捷导航");
    const route=(location.hash.split('/')[1]||'daily').split('?')[0];
    const items=[['daily','日常'],['brush','刷图'],['bag','背包'],['more','更多']];
    for(const [key,label] of items){
      const b=document.createElement("button");b.type="button";b.innerHTML=glyphs[key]+'<span>'+label+'</span>';
      if(key==="more"){b.dataset.mobileMenu="1";b.setAttribute("aria-expanded",String(document.body.classList.contains("ly-mobile-open")));b.addEventListener("click",e=>{e.stopPropagation();toggle();});}
      else{b.dataset.route=key;if(key===route||(key==='daily'&&['today','legacy'].includes(route)))b.setAttribute("aria-current","page");b.addEventListener("click",close);}
      bottom.append(b);
    }
    work.append(bottom);
    const toolbar=work.querySelector(".lx-daily-toolbar"),search=toolbar?.querySelector("input[data-search]");
    if(toolbar&&search){
      searchOpen=searchOpen||!!search.value;
      const searchBtn=document.createElement("button");
      searchBtn.type="button";searchBtn.className="mobile-search-toggle";searchBtn.setAttribute("aria-label","搜索任务");searchBtn.setAttribute("aria-expanded",String(searchOpen));searchBtn.innerHTML=svg('<circle cx="11" cy="11" r="6"/><path d="m16 16 5 5"/>');
      toolbar.classList.toggle("mob-search-open",searchOpen);
      searchBtn.addEventListener("click",e=>{e.stopPropagation();searchOpen=!searchOpen;toolbar.classList.toggle("mob-search-open",searchOpen);searchBtn.setAttribute("aria-expanded",String(searchOpen));if(searchOpen)search.focus();});
      toolbar.append(searchBtn);
    }
    const runButton=work.querySelector('.lx-daily-foot [data-batch]');
    if(runButton&&runButton.lastChild?.nodeType===3)runButton.lastChild.textContent=runButton.lastChild.textContent.replace(/一键执行\s*·\s*/,"执行 ");
    const save=work.querySelector('[data-save-state]');
    if(save)save.setAttribute('title',save.textContent.trim());

    if(!document.querySelector(".mobile-nav-backdrop")){
      const el=document.createElement("button");el.type="button";el.className="mobile-nav-backdrop";el.setAttribute("aria-label","关闭菜单");el.addEventListener("click",close);document.body.append(el);
    }
    if(document.body.classList.contains("ly-mobile-open"))menu.setAttribute("aria-expanded","true");
  };
  document.addEventListener("click",e=>{
    if(!small())return;
    // Keep the drawer open for either parent-row or caret toggles; close only when a destination is selected.
    if(e.target.closest(".lx-sidebar [data-nav-leaf],.lx-sidebar [data-route],.lx-sidebar [data-run-all]"))close();
  },true);
  document.addEventListener("keydown",e=>{if(e.key==="Escape")close()});
  const queue=()=>{if(!scheduled){scheduled=true;requestAnimationFrame(add);}};
  add();new MutationObserver(queue).observe(document.getElementById("lxApp"),{childList:true,subtree:true});
  window.addEventListener("resize",queue);
})();

