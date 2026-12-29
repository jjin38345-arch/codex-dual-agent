'use strict';
// Local shared-space sidebar. No DOM access outside this plugin's own frame.
let archived=false,menuTarget=null,menuOpener=null,fetchCount=0;
const narrow=window.matchMedia('(max-width: 940px)');
const paths={
 grid:'<rect x="3.5" y="3.5" width="7" height="7" rx="1.8"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.8"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.8"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.8"/>',
 task:'<path d="M20.5 12v5.5a3 3 0 0 1-3 3h-11a3 3 0 0 1-3-3v-11a3 3 0 0 1 3-3H16"/><path d="m8 11 4 4 9-10"/>',
 drive:'<rect x="3" y="5" width="18" height="12" rx="2"/><path d="M9 20h6m-3-3v3M6 14h1"/>',
 bell:'<path d="M5.5 10a6.5 6.5 0 0 1 13 0c0 3.5 1.4 4.8 2 6.2.3.7-.3 1.3-1 1.3h-15c-.7 0-1.3-.6-1-1.3.6-1.4 2-2.7 2-6.2M10 20a2.3 2.3 0 0 0 4 0M12 3V2"/>',
 refresh:'<path d="M20.5 10a8.5 8.5 0 1 0-1.6 7m1.6-12.5V10H15"/>',
 next:'<path d="M5 12h14m-6-6 6 6-6 6"/>',
 arrow:'<path d="M6 18 18 6M7 6h11v11"/>',
 back:'<path d="M20 12H4m7-7-7 7 7 7"/>',
 chevron:'<path d="m10 6 6 6-6 6"/>',
 plus:'<path d="M12 5v14M5 12h14"/>',
 close:'<path d="M6 6l12 12M18 6 6 18"/>',
 clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2.2"/>',
 play:'<circle cx="12" cy="12" r="9"/><path d="M10 8.5v7l5.5-3.5z"/>',
 shield:'<path d="M4 5.5 12 2l8 3.5v6.3c0 4-3.8 8-8 10.2-4.2-2.2-8-6.2-8-10.2Z"/><path d="m8.5 11.5 2.3 2.4 4.8-4.7"/>',
 check:'<circle cx="12" cy="12" r="9"/><path d="m8 12 2.7 2.7 5.5-5.5"/>',
 wait:'<circle cx="12" cy="12" r="9"/><path d="M12 7v6m0 3.5v.1"/>',
 send:'<path d="M12 20V4m-7 7 7-7 7 7"/>',
 paper:'<path d="M5 5a2 2 0 0 1 2-2h7l5 5v11a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2Z"/><path d="M14 3v5h5M8.5 12h7m-7 4h5"/>',
 experiment:'<path d="M9 3h6m-5 0v6L4.5 18A2 2 0 0 0 6 21h12a2 2 0 0 0 1.5-3L14 9V3M8 13c3-1.5 5 2 8 0"/>',
 photo:'<rect x="3" y="4" width="18" height="16" rx="3"/><path d="m3 16 5-5 6 6m-2-2 3-3 6 6"/><circle cx="14.5" cy="8.8" r="1.4"/>',
 book:'<path d="M12 6C8 3 5 4 3 4.5v14C6 18 9 17 12 20c3-3 6-2 9-1.5v-14C18 4 16 3 12 6v14"/>',
 code:'<path d="m7 7-5 5 5 5m10-10 5 5-5 5M14 4l-4 16"/>',
 layers:'<path d="m12 3 10 5-10 5L2 8zM2 12l10 5 10-5M2 16l10 5 10-5"/>',
 flag:'<path d="M5 21V4c5-3 9 3 15 0v10c-6 3-10-3-15 0"/>',
 filter:'<path d="M3 5h18M6 12h12M9 19h6"/>',
 review:'<path d="m16 16 5 5"/><circle cx="10.5" cy="10.5" r="7.5"/><path d="m7.5 10.5 2 2 4-4"/>',

 folder:'<path d="M3 6a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><path d="M3 10h18"/>',
 down:'<path d="m6 9 6 6 6-6"/>',
 tick:'<path d="m5 12 4 4 10-10"/>',
 match:'<path d="M4 7h13l-3-3m3 3-3 3m6 7H7l3-3m-3 3 3 3"/>',
 rail:'<rect x="3" y="4" width="18" height="16" rx="3"/><path d="M9 4v16"/>',
 new:'<path d="M13 4H6a3 3 0 0 0-3 3v11a3 3 0 0 0 3 3h11a3 3 0 0 0 3-3v-6M10 14l1-4 8-8 3 3-8 8z"/>',
 search:'<circle cx="10.5" cy="10.5" r="6.9"/><path d="m16 16 5 5"/>',
 link:'<path d="m9 15 6-6m-2-3 2-2a4.4 4.4 0 0 1 6 6l-4 4a4.4 4.4 0 0 1-6 .2m2 4-2 2a4.4 4.4 0 0 1-6-6l4-4a4.4 4.4 0 0 1 6-.2"/>',
 pulse:'<path d="M2 12h5l3-8 4 16 3-8h5"/>',
 settings:'<path d="M3 7h5m4 0h9M3 17h9m4 0h5"/><circle cx="10" cy="7" r="2.5"/><circle cx="14" cy="17" r="2.5"/>',
 more:'<g fill="currentColor" stroke="none"><circle cx="5" cy="12" r="1.65"/><circle cx="12" cy="12" r="1.65"/><circle cx="19" cy="12" r="1.65"/></g>',
 chat:'<path d="M5.5 4.5h13a2.5 2.5 0 0 1 2.5 2.5v8a2.5 2.5 0 0 1-2.5 2.5H10l-5.5 3v-3A2.5 2.5 0 0 1 3 15V7a2.5 2.5 0 0 1 2.5-2.5Z"/>',
 pause:'<circle cx="12" cy="12" r="9"/><path d="M9 9v6m6-6v6"/>',
 pin:'<path d="m15 3 6 6-3 1-5 5v4l-8-8h4l5-5zM9 15l-6 6"/>',
 unpin:'<path d="m14 5 1-2 6 6-3 1-2 2m-3 3v4l-8-8h4M9 15l-6 6M3 3l18 18"/>',
 rename:'<path d="m15.5 5.5 3 3M4 20l4.5-1L20 7.5a2.5 2.5 0 0 0-3.5-3.5L5 15.5z"/>',
 unread:'<path d="M2 12S6 5 12 5s10 7 10 7-4 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/>',
 read:'<path d="m4 12 5 5L20 6"/>',
 archive:'<rect x="3" y="4" width="18" height="4" rx="1"/><path d="M5 8v10a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8M10 12h4"/>',
 restore:'<path d="M3 5v6h6M4 10a8 8 0 1 1 1 7"/>',
 copy:'<rect x="8" y="8" width="12" height="13" rx="2"/><path d="M5 16a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2"/>',
 export:'<path d="M12 3v12m-5-5 5 5 5-5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4"/>',
 delete:'<path d="M3 6h18m-15 0 1 13a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-13M9 6V3h6v3m-5 4v7m4-7v7"/>',
 broken:'<path d="m9 15-3 3m9-9 3-3M3 3l18 18M4 12a5 5 0 0 0 8 8m0-16a5 5 0 0 1 8 8"/>'
};
const glyph=key=>'<svg class="stroke" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+paths[key]+'</svg>';
document.querySelectorAll('[data-icon]').forEach(el=>el.insertAdjacentHTML('afterbegin',glyph(el.dataset.icon)));
const space=id=>lib?.rooms.find(r=>r.id===id);
const available=id=>!!space(id)&&!['offline','deleting'].includes(space(id).state);
const address=r=>({room:r.id,epoch:r.epoch,revision:r.revision});
const changeSpace=(r,action,data={})=>api('spaceChange',{...address(r),action,...data});
async function loadSpaces(){
  const seq=++fetchCount;
  const data=await endpoint('/api/workbench',lib?.signature?{ifMatch:lib.signature}:{});
  if(seq!==fetchCount||data.unchanged)return;
  lib=data;
  if(!lib.spaceMenu)throw new Error('请重新加载新版 Dual Agent。');
  $('version').textContent='v'+lib.version;
  for(const key of new Set([...drafts.keys(),...previousDrafts.keys()])){
    const live=space(key);
    if(!live||['deleting','archived','unbound'].includes(live.state)){
      drafts.delete(key);previousDrafts.delete(key);unsure.delete(key);
    }else if(live.active&&drafts.has(key)&&drafts.get(key).epoch!==live.epoch){
      retireDraft(key);
    }
  }
  drawSpaces();
  if(tab==='home'&&!menuTarget&&!$('dialog').open)renderHome();
}
function when(at){
  const d=new Date(at*1000), today=new Date();today.setHours(0,0,0,0);
  if(+d>=+today)return d.toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit',hour12:false});
  if(+d>=+today-86400000)return '昨天';
  return (d.getFullYear()!==today.getFullYear()?d.getFullYear()+'/':'')+(d.getMonth()+1)+'/'+d.getDate();
}
function drawSpaces(){
  if(!lib||menuTarget)return;
  const count=lib.rooms.reduce((sum,r)=>sum+(r.issues?.length||0),0);
  $('totalIssues').textContent=count||'';
  $('homeNav').classList.toggle('selected',tab==='home');
  $('bell').classList.toggle('has-items',!!count);
  $('bell').title=count?count+' 项待处理':'提醒记录';
  const text=$('spaceQuery').value.trim().toLocaleLowerCase();
  const total=lib.rooms.filter(r=>r.state==='archived').length;

  $('liveCount').textContent=lib.rooms.length-total;
  $('archivedCount').textContent=total;
  for(const b of document.querySelectorAll('.spacefilters button'))b.setAttribute('aria-pressed',String(archived===(b.dataset.do==='showArchived')));
  const groups=archived?['已归档']:['置顶','今天','昨天','过去 7 天','更早','待处理'];
  const buckets=Object.fromEntries(groups.map(g=>[g,[]]));
  const today=new Date();today.setHours(0,0,0,0);
  for(const r of lib.rooms){
    if(!r.name.toLocaleLowerCase().includes(text)||archived!==(r.state==='archived'))continue;
    const days=Math.ceil((+today-r.updated*1000)/86400000);
    const group=archived?'已归档':!available(r.id)?'待处理':r.pinned?'置顶':days<=0?'今天':days===1?'昨天':days<=6?'过去 7 天':'更早';
    buckets[group].push(r);
  }
  if(archived)buckets['已归档'].sort((a,b)=>(b.archivedAt||0)-(a.archivedAt||0));
  const states={paused:'已暂停',unbound:'已取消配对',deleting:'待清理',offline:'不可用'};
  function line(r){
    const state=states[r.state]||'';
    const selected=r.id===rid;
    const alt=state||when(r.archivedAt||r.updated);
    const mark=r.unread?'<i class="unread-dot" title="未读"></i>':glyph(r.pinned?'pin':({paused:'pause',unbound:'broken',archived:'archive',deleting:'delete'}[r.state]||'folder'));
    return '<div class="space-row '+(selected?'on ':'')+(r.unread?'unread':'')+'" data-id="'+esc(r.id)+'">'+
      '<button class="room-name" data-do="choose" data-key="'+esc(r.id)+'" title="'+esc(r.name)+'" '+(selected?'aria-current="page" ':'')+
      (!available(r.id)?'disabled ':'')+'aria-label="'+esc(r.name)+(r.unread?'，未读':'')+'"><span class="roommark">'+mark+
      '</span><span class="roomlabel">'+esc(r.name)+'</span><time>'+esc(alt)+'</time></button>'+
      (r.state==='offline'?'':'<button type="button" aria-haspopup="menu" aria-label="'+esc(r.name)+' 的操作" class="room-more" data-do="spaceMenu" data-key="'+esc(r.id)+'" title="更多操作">'+glyph('more')+'</button>')+'</div>';
  }
  const html=groups.filter(k=>buckets[k].length).map(k=>'<section class="roomgroup"><h3>'+k+'</h3>'+buckets[k].map(line).join('')+'</section>').join('');
  const fallback=empty(text?'没有匹配的共享会话':archived?'暂无已归档会话':'暂无共享会话');
  const focus=document.activeElement?.closest('.space-row')?.dataset.id, more=document.activeElement?.classList.contains('room-more');
  if($('rooms').dataset.draw!==JSON.stringify([archived,text,rid,lib.rooms.map(r=>[r.name,r.state,r.id,r.revision,r.updated])])){
    $('rooms').dataset.draw=JSON.stringify([archived,text,rid,lib.rooms.map(r=>[r.name,r.state,r.id,r.revision,r.updated])]);
    $('rooms').innerHTML=html||fallback;
    if(focus)$('rooms').querySelector('[data-id="'+CSS.escape(focus)+'"] '+(more?'.room-more':'.room-name'))?.focus({preventScroll:true});
  }
}
async function openRail(){
  $('app').classList.remove('collapsed');
  $('rail').classList.add('open');
  $('shade').hidden=!narrow.matches;
  drawSpaces();
  $('spaceQuery').focus();
  if(narrow.matches)document.querySelector('main').inert=true;
}
function hideDrawer(){
  $('rail').classList.remove('open');
  document.querySelector('main').inert=false;
  $('shade').hidden=true;
  closeSpaceMenu();
}
function collapseRail(){
  hideDrawer();
  if(!narrow.matches)$('app').classList.add('collapsed');
  $('openRail').focus();
}
narrow.addEventListener('change',()=>hideDrawer());
$('spaceQuery').oninput=()=>{closeSpaceMenu();drawSpaces()};
$('spaceQuery').onkeydown=e=>{
  if(e.key==='Enter'){$('rooms').querySelector('.room-name:not(:disabled)')?.click()}
  if(e.key==='Escape'&&e.target.value){e.stopPropagation();e.target.value='';drawSpaces()}
};
function closeSpaceMenu(focus=false){
  $('spaceMenu').hidden=true;
  if(menuOpener){
    menuOpener.setAttribute('aria-expanded','false');
    menuOpener.closest('.space-row')?.classList.remove('opened');
    if(focus&&menuOpener.isConnected)menuOpener.focus({preventScroll:true});
  }
  menuOpener=null;menuTarget=null;
}
function openSpaceMenu(id,opener,point){
  if(menuTarget?.id===id&&!point){closeSpaceMenu(true);return}
  closeSpaceMenu();
  const r=space(id);
  if(!r||r.state==='offline')return;
  menuTarget={...r};menuOpener=opener;
  opener.setAttribute('aria-expanded','true');opener.closest('.space-row')?.classList.add('opened');
  const menu=$('spaceMenu');
  const item=(op,name,key,icon=op)=>'<button type="button" role="menuitem" aria-label="'+esc(name)+'" data-space-action="'+op+'" class="'+(op==='delete'?'danger':'')+'">'+glyph(icon)+'<span>'+name+'</span>'+(key?'<kbd>'+key+'</kbd>':'')+'</button>';
  const inArchive=r.state==='archived';
  menu.innerHTML=(r.state==='deleting'?item('delete','重试永久删除',''):(r.active?item('pairCheck','检测配对','','pulse')+item('editRoom','编辑共享会话','','rename'):'')+item('rename','重命名','R')+
    (inArchive?'':item('pin',r.pinned?'取消置顶':'置顶','P',r.pinned?'unpin':'pin'))+
    item('unread',r.unread?'标记为已读':'标记为未读','U',r.unread?'read':'unread')+
    '<hr>'+item('copy','复制会话名','')+item('export','导出共享记录','')+'<hr>'+
    (r.active?item('unbind','取消配对','','broken'):'')+
    (inArchive?item('restore','移出归档','A'):item('archive','归档','A'))+item('delete','永久删除',''));
  menu.hidden=false;
  const rect=opener.getBoundingClientRect();
  const x=point?.x??rect.right+5,y=point?.y??rect.top-5;
  menu.style.left=Math.max(8,Math.min(x,innerWidth-menu.offsetWidth-9))+'px';
  menu.style.top=Math.max(8,Math.min(y,innerHeight-menu.offsetHeight-9))+'px';
  menu.querySelector('button')?.focus({preventScroll:true});
}
async function reloadSpacesAfter(id){
  await loadSpaces();
  if(!rid)return;
  if(!available(rid))return home();
  if(rid===id){if(space(id).epoch!==room?.epoch)return choose(id);await refresh()}
  drawSpaces();
}
async function spaceAction(op,r){
  if(!r)throw new Error('请刷新列表后重试。');
  if(op==='pairCheck')return checkPair(r.id);
  if(op==='editRoom')return editRoom(r.id);
  if(op==='unbind')return confirmUnpair(r.id);
  const label='<strong class="target-name">'+esc(r.name)+'</strong>';
  const update=async (act,data)=>{await changeSpace(r,act,data);await reloadSpacesAfter(r.id)};
  if(op==='rename'){
    dialog('重命名共享会话',field('会话名称','name','最多 64 个字符')+'<p class="hint">只修改协作中心里的名称。两端原生聊天标题保持不变。</p>','保存',async a=>{
      await update('rename',{name:a.name});$('spaceQuery').value='';drawSpaces();
    });
    const input=$('dialogform').elements.namedItem('name');input.value=r.name;input.maxLength=64;input.focus();input.select();
  }else if(op==='pin'||op==='unread'){
    await update(op,{value:!(op==='pin'?r.pinned:r.unread)});
  }else if(op==='copy'){
    try{await navigator.clipboard.writeText(r.name);inform('已复制会话名')}
    catch{dialog('复制会话名',field('可选中文本后复制','name','',false));const i=$('dialogform').elements.namedItem('name');i.value=r.name;i.readOnly=true;i.select()}
  }else if(op==='export'){
    const result=await api('export',address(r));
    dialog('已导出 '+result.count+' 条记录','<p class="preserve">'+esc(folderText(result.path))+'</p><p class="hint">包含可见历史，请妥善保管。</p>');
  }else if(op==='archive'){
    dialog('归档共享会话',label+'<p>停止同步，解除配对并撤销旧通知。历史和文件版本仍可在「已归档」查看。</p>','归档',async()=>{
      await changeSpace(r,'archive');await loadSpaces();
      if(rid===r.id){await home()}else drawSpaces();
      $('dialog').close();inform('已归档，可从「已归档」恢复');
    });
  }else if(op==='restore'){
    dialog('移出归档',label+'<p>恢复原配对后先保持暂停。原本已解绑的会话只恢复历史，已失效的通知不会重发。</p>'+
      check('仅恢复历史，不重新绑定两端聊天','historyOnly'),'移出归档',async a=>{
        await changeSpace(r,'restore',{historyOnly:!!a.historyOnly});archived=false;$('spaceQuery').value='';await list(r.id);
      });
  }else if(op==='delete'){
    const proof=await api('deletePreview',address(r));
    dialog('永久删除共享会话？',label+'<p class="danger-note">此操作无法撤销。将删除本机共享记录（含 '+Number(proof.messages)+' 条消息）、'+Number(proof.tasks)+' 项任务、检查点和插件保存的文件版本。</p>'+
      '<p>Codex 和 Antigravity 各自的聊天、项目文件、已导出的副本均保留。</p>'+
      '<p class="hint">如需保留记录，请取消后选择「归档」。</p>','永久删除',async()=>{
        try{
          const result=await api('deleteSpace',{...address(r),stamp:proof.stamp,confirm:true});
          drafts.delete(r.id);await loadSpaces();
          if(rid===r.id||!available(rid))await home();
          $('dialog').close();
          if(result.exports)dialog('共享会话已删除','<p>保留的导出副本位于</p><p class="preserve">'+esc(result.exports)+'</p>');
          else inform('已删除共享会话，原生聊天保留');
        }catch(e){await loadSpaces();throw e}
      });
    $('ok').classList.add('destructive');
    $('dialogactions').querySelector('[data-do="close"]').focus();
  }
}
$('rooms').addEventListener('contextmenu',e=>{
  const line=e.target.closest('.space-row');
  if(!line||!line.querySelector('.room-more'))return;
  e.preventDefault();openSpaceMenu(line.dataset.id,line.querySelector('.room-more'),{x:e.clientX,y:e.clientY});
});
document.addEventListener('pointerdown',e=>{
  if(!e.target.closest('#spaceMenu,[data-do="spaceMenu"],[data-do="currentMenu"]'))closeSpaceMenu();
});
document.addEventListener('keydown',e=>{
  if($('dialog').open)return;
  if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){
    e.preventDefault();openRail().catch(report);return;
  }
  if(menuTarget){
    const all=[...$('spaceMenu').querySelectorAll('button')],index=all.indexOf(document.activeElement);
    const key=e.key.toLowerCase();
    const entry=all.find(b=>b.querySelector('kbd')?.textContent.toLowerCase()===key);
    if(key==='escape'||key==='tab'){closeSpaceMenu(true);if(key==='escape')e.preventDefault();return}
    if(e.metaKey||e.ctrlKey||e.altKey)return;
    if(entry){e.preventDefault();entry.click();return}
    if(key==='arrowdown'||key==='arrowup'){e.preventDefault();all[(index+(key==='arrowdown'?1:-1)+all.length)%all.length].focus()}
  }else if(e.key==='Escape'&&narrow.matches&&$('rail').classList.contains('open'))collapseRail();
});
$('rooms').addEventListener('scroll',()=>closeSpaceMenu());
window.addEventListener('resize',()=>closeSpaceMenu());
