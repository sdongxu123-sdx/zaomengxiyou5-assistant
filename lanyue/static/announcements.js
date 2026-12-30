(()=>{
"use strict";
let data=[],platform=document.querySelector('script[src="/mobile.js"]')?'android':'windows',current=0,dialog=null,token=0;
const e=(tag,cls,text)=>{const x=document.createElement(tag);if(cls)x.className=cls;if(text!=null)x.textContent=text;return x;};
const entries=()=>data.filter(x=>x.platform===platform).sort((a,b)=>b.build-a.build);
function render(){
 if(!dialog?.open)return;const list=entries(),item=list.find(x=>x.build===current)||list[0];current=item?.build||0;
 const tabs=dialog.querySelector('.ly-announcement-platforms');tabs.replaceChildren();
 for(const [k,l] of [['windows','Windows 电脑'],['android','Android 手机']]){const b=e('button','',l);b.type='button';b.setAttribute('aria-pressed',String(k===platform));b.onclick=()=>{platform=k;current=0;render()};tabs.append(b);}
 const versions=dialog.querySelector('.ly-announcement-versions');versions.replaceChildren();
 list.forEach(x=>{const b=e('button','','v'+x.version+' · '+x.build);b.type='button';b.setAttribute('aria-pressed',String(x.build===current));b.onclick=()=>{current=x.build;render()};versions.append(b)});
 const body=dialog.querySelector('.ly-announcement-body');body.replaceChildren();if(!item){body.append(e('p','','暂无公告，请稍后重试。'));return;}
 const meta=e('div','ly-announcement-meta');meta.append(e('span','ly-announcement-badge','v'+item.version),e('time','',item.date),e('span','ly-announcement-build','构建 '+item.build));body.append(meta,e('h3','',item.title));const ul=e('ul');item.items.forEach(x=>ul.append(e('li','',x)));body.append(ul);body.scrollTop=0;
}
async function open(){
 if(dialog?.open)return;const trigger=document.activeElement;dialog=e('dialog','ly-announcement-dialog');dialog.setAttribute('aria-labelledby','lyAnnouncementHeading');
 dialog.innerHTML='<div class="ly-announcement-head"><div><h2 id="lyAnnouncementHeading">更新公告</h2><p>懒月工作台 · 版本记录</p></div><button type="button" class="ly-announcement-close" aria-label="关闭公告"><svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2"><path d="m6 6 12 12M18 6 6 18"/></svg></button></div><div class="ly-announcement-platforms" role="group" aria-label="系统平台"></div><div class="ly-announcement-versions" role="group" aria-label="历史版本"></div><section class="ly-announcement-body" aria-live="polite"></section><footer><span class="ly-announcement-status" role="status">正在加载公告…</span><button type="button" class="lx-btn primary">我知道了</button></footer>';
 document.body.append(dialog);const el=dialog;el.querySelector('.ly-announcement-close').onclick=()=>el.close();el.querySelector('footer button').onclick=()=>el.close();el.addEventListener('click',ev=>{if(ev.target===el)el.close()});el.addEventListener('close',()=>{el.remove();if(dialog===el)dialog=null;if(trigger?.isConnected)trigger.focus({preventScroll:true})});
 el.showModal();el.querySelector('.ly-announcement-close').focus();const id=++token;current=0;
 try{const x=await fetch('/release-announcements.json').then(r=>{if(!r.ok)throw Error();return r.json()});if(id!==token||!el.open)return;data=x.items||[];}catch(_){}
 render();if(!el.open)return;el.querySelector('.ly-announcement-status').textContent='正在同步最新公告…';
 try{const x=await fetch('/api/software-announcements').then(r=>{if(!r.ok)throw Error();return r.json()});if(id!==token||!el.open)return;const follow=entries()[0]?.build===current;data=x.items||data;if(follow)current=0;render();el.querySelector('.ly-announcement-status').textContent=x.source==='online'?'公告已同步':'离线显示内置公告';}catch(_){if(el.open)el.querySelector('.ly-announcement-status').textContent='离线显示内置公告'}
}
document.addEventListener('click',ev=>{if(ev.target.closest('[data-announcements]')){ev.preventDefault();void open()}});
})();
