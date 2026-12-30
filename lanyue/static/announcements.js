(()=>{
"use strict";
const platform=document.querySelector('script[src="/mobile.js"]')?'android':'windows';let data=[],current='',dialog=null,token=0;
const e=(tag,cls,text)=>{const x=document.createElement(tag);if(cls)x.className=cls;if(text!=null)x.textContent=text;return x;};
const entries=()=>{
 const versions=new Map();
 for(const x of data.filter(x=>x.platform===platform).sort((a,b)=>b.build-a.build)){
  if(!versions.has(x.version))versions.set(x.version,{...x,items:[...x.items]});
  else {const prior=versions.get(x.version);for(const line of x.items)if(!prior.items.includes(line)&&prior.items.length<30)prior.items.push(line);}
 }
 return [...versions.values()];
};
function render(){
 if(!dialog?.open)return;const list=entries(),item=list.find(x=>x.version===current)||list[0];current=item?.version||'';
 const versions=dialog.querySelector('.ly-announcement-versions');versions.replaceChildren();
 list.forEach(x=>{const b=e('button','','v'+x.version);b.type='button';b.setAttribute('aria-pressed',String(x.version===current));b.onclick=()=>{current=x.version;render()};versions.append(b)});
 const body=dialog.querySelector('.ly-announcement-body');body.replaceChildren();if(!item){body.append(e('p','','暂无公告，请稍后重试。'));return;}
 const meta=e('div','ly-announcement-meta');meta.append(e('span','ly-announcement-badge','v'+item.version),e('time','',item.date));body.append(meta,e('h3','',item.title));const ul=e('ul');item.items.forEach(x=>ul.append(e('li','',x)));body.append(ul);body.scrollTop=0;
}
async function open(){
 if(dialog?.open)return;const trigger=document.activeElement;dialog=e('dialog','ly-announcement-dialog');dialog.setAttribute('aria-labelledby','lyAnnouncementHeading');
 dialog.innerHTML='<div class="ly-announcement-head"><div><h2 id="lyAnnouncementHeading">更新公告</h2><p>懒月工作台 · '+(platform==='android'?'Android':'Windows')+' 版本记录</p></div><button type="button" class="ly-announcement-close" aria-label="关闭公告"><svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2"><path d="m6 6 12 12M18 6 6 18"/></svg></button></div><div class="ly-announcement-versions" role="group" aria-label="历史版本"></div><section class="ly-announcement-body" aria-live="polite"></section><footer><span class="ly-announcement-status" role="status">正在加载公告…</span><button type="button" class="lx-btn primary">我知道了</button></footer>';
 document.body.append(dialog);const el=dialog;el.querySelector('.ly-announcement-close').onclick=()=>el.close();el.querySelector('footer button').onclick=()=>el.close();el.addEventListener('click',ev=>{if(ev.target===el)el.close()});el.addEventListener('close',()=>{el.remove();if(dialog===el)dialog=null;if(trigger?.isConnected)trigger.focus({preventScroll:true})});
 el.showModal();el.querySelector('.ly-announcement-close').focus();const id=++token;current='';
 try{const x=await fetch('/release-announcements.json').then(r=>{if(!r.ok)throw Error();return r.json()});if(id!==token||!el.open)return;data=x.items||[];}catch(_){}
 render();if(!el.open)return;el.querySelector('.ly-announcement-status').textContent='正在同步最新公告…';
 try{const x=await fetch('/api/software-announcements').then(r=>{if(!r.ok)throw Error();return r.json()});if(id!==token||!el.open)return;const follow=entries()[0]?.version===current;data=x.items||data;if(follow)current='';render();el.querySelector('.ly-announcement-status').textContent=x.source==='online'?'公告已同步':'离线显示内置公告';}catch(_){if(el.open)el.querySelector('.ly-announcement-status').textContent='离线显示内置公告'}
}
document.addEventListener('click',ev=>{if(ev.target.closest('[data-announcements]')){ev.preventDefault();void open()}});
})();
