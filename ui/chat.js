'use strict';
// Archive text is data. No raw HTML, scripts, image loads or links into a native client.
let historyRun=0,foldedFiles=0,historyMore=false;
const previousDrafts=new Map();
const chatIdentity=()=>room.peers.map(p=>p.side+'/'+p.session).sort().join('|');
function retireDraft(key){
  const draft=drafts.get(key);
  if(draft?.text.trim()&&space(key)?.active)previousDrafts.set(key,draft);
  drafts.delete(key);unsure.delete(key);
}
function draftNotice(){
  const previous=previousDrafts.get(rid);
  if(previous&&previous.chat!==chatIdentity())previousDrafts.delete(rid);
  $('previousDraft').hidden=!previousDrafts.has(rid);
}
function recoverDraft(){
  const previous=previousDrafts.get(rid);
  if(!previous||previous.chat!==chatIdentity()||room.state!=='active')return;
  const writing=$('text').value.trim();
  dialog('核对旧草稿','<p>原收件人　'+esc(names[previous.recipient])+'</p><p class="preserve">'+esc(previous.text)+
    '</p><p class="hint">只放回输入框。请核对当前权限和收件人后再发送。</p>',
    writing?'追加到输入框':'放回输入框',async()=>{
      await api('roomView',{view:'chat'});
      if(chatIdentity()!==previous.chat||previousDrafts.get(rid)!==previous)throw stale();
      $('text').value=writing?$('text').value+'\n'+previous.text:previous.text;
      if(!writing)$('target').value=previous.recipient;
      previousDrafts.delete(rid);storeDraft();draftNotice();
      requestAnimationFrame(()=>$('text').focus());
    });
}
function messageBody(m){
  const text=messageText(m);
  const preview=text.length>600||text.split('\n').length>16?excerpt(text,400):text;
  if(m.kind==='user'&&preview.startsWith('问答记录（仅供参考）\n'))
    return '<div class="answer">'+esc(preview.split('\n').slice(1).join('\n')).replace(/^问 · (.*)$/gm,'<small>$1</small>').replace(/^答 · /gm,'')+'</div>';
  return esc(preview).replace(/\*\*([^*\n]+)\*\*/g,'<strong>$1</strong>')
    .replace(/\x60([^\x60\n]+)\x60/g,'<code>$1</code>');
}
function eventCard(m){
  const source=m.kind==='user'?'panel':m.source;
  const name=m.kind==='user'?'我 · '+(names[m.source]||m.source):(names[m.source]||m.source);
  const label=m.kind==='request'&&m.detail.target?' → '+names[m.detail.target]:
    m.kind==='decision'?' · '+(m.decisionValid?'现行决策':'已撤回决策'):['assistant','user'].includes(m.kind)?'':' · '+phase(m.kind);
  const related=m.task?toolButton('selectTask',m.task,'打开关联任务 '+m.task,'task','linked-task'):'';
  const detail='<button class="source-id" data-do="read" data-key="'+m.seq+'" title="查看原文">#'+m.seq+(m.revision>1?' v'+m.revision:'')+'</button>';
  return '<article class="event '+(m.current?'':'old')+'" data-anchor data-stable="event-'+m.seq+'">'+avatar(source)+
    '<div><header><strong>'+esc(name)+'</strong>'+esc(label)+'<time>'+dt(m.at)+'</time>'+detail+
    (!m.current?tag('旧版本'):'')+(m.detail.partial?tag('原记录截断'):'')+related+'</header>'+
    '<div class="message">'+messageBody(m)+'</div>'+
    (m.next||m.text.length>600||m.text.split('\n').length>16?btn('read','展开原文',m.seq,'link'):'')+'</div></article>';
}
function deliveryLabel(n){
  const states={waiting:'已登记',sending:'请求投递',queued:'已排队',received:'原聊天已收到',fetched:'模型已取件',
    expired:'已失效',uncertain:'回执待核对'};
  return n.state==='waiting'&&n.detail.includes('合并')?'已合并':states[n.state]||phase(n.state);
}
function contextAside(){
  const f=room.focus;
  const notes=(room.outbox||[]).filter(x=>x.state!=='expired').slice(0,3);
  return (f?'<section class="card side-card">'+stateTag(room.state==='active'?f.stage:room.state)+'<h3>'+esc(excerpt(f.text,55))+'</h3>'+
    '<p>'+esc(room.state==='active'?describeFocus(f):'进度已保留')+(f.count?' · 已验收 '+f.done+' / '+f.count+' 步':'')+'</p>'+
    lineButton('selectTask',f.task,'查看分工','next','quiet full')+'</section>':'')+
    '<section class="card side-card"><div class="row"><h3>两端同步</h3>'+btn('syncInfo','详情','','link')+'</div>'+room.peers.map(peerBrief).join('')+'</section>'+
    (notes.length?'<section class="card side-card"><div class="row"><h3>最近投递</h3>'+btn('openDeliveries','全部','','link')+'</div>'+
      notes.map(x=>'<div class="receipt"><span>'+names[x.target]+'</span>'+tag(deliveryLabel(x))+'</div>').join('')+'</section>':'');
}
function renderChat(reset=false,bottom=false){
  const searching=projectState.search;
  const node=$('view');
  const nearEnd=node.scrollHeight-node.scrollTop-node.clientHeight<65;
  const events=searching?historyRows:room.events;
  const head=searching?'<div class="section-head"><h3>搜索结果</h3><small>第 '+(historyIndex+1)+' 页</small></div>'+
    (foldedFiles?btn('showFileHistory','已折叠 '+foldedFiles.toLocaleString()+' 条文件操作 · 展开','','link'):''):
    '<div class="chat-tools"><h3>会话记录</h3><div class="actions">'+lineButton('history','','搜索历史','search','link')+
    lineButton('openDeliveries','','投递记录','send','link')+'</div></div>';
  const pagination=searching?'<div class="pager">'+(historyIndex>0?btn('back','上一页'):'')+
    (historyMore?btn('more','下一页'):'')+'</div>':'';
  const body=events.length?events.map(eventCard).join(''):foldedFiles&&searching?'':empty(searching?'没有符合条件的记录':'这里会显示两端共享的可见消息。');
  $('filters').hidden=!searching;
  $('compose').hidden=searching||room.state!=='active'||!room.connection.bound;
  draftNotice();
  $('right').hidden=searching;
  if(!searching)paint($('right'),contextAside(),{reset});
  paint(node,head+'<div class="stream">'+body+pagination+'</div>',{reset,bottom:!searching&&(bottom||(!reset&&nearEnd))});
}
async function historyPage(index=0){
  const n=++historyRun;
  const start=$('from').value,end=$('to').value;
  const args={limit:41,pageOffset:index*40,versions:$('revisions').checked,source:$('source').value,timeline:true,collapseFiles:!$('fileHistory').checked,
              query:$('query').value.trim(), task:$('filterTask').value.trim()};
  if(start)args.from=new Date(start+'T00:00:00').getTime()/1000;
  if(end)args.to=new Date(end+'T23:59:59').getTime()/1000+.999;
  if(args.to<args.from)return inform('结束日期不能早于开始日期。');
  const result=await api('room_search',args);
  if(n!==historyRun||tab!=='chat'||!projectState.search)return;
  historyIndex=index;historyMore=result.events.length>40;foldedFiles=result.folded||0;
  historyRows=result.events.slice(0,40);renderChat(true);
}
async function beginSearch(task=''){
  if(tab!=='chat')await viewTab('chat');
  if(!projectState.search)projectState.stream=$('view').scrollTop;
  projectState.search=true;
  $('filterTask').value=task;
  $('query').value='';$('source').value='';$('to').value='';$('from').value='';$('revisions').checked=false;
  $('fileHistory').checked=false;
  $('fileHistory').onchange=()=>historyPage().catch(report);
  $('filters').hidden=false;
  $('query').focus();
  return historyPage();
}
function endSearch(){
  historyRun++;
  projectState.search=false;historyRows=[];
  renderChat(true);
  $('view').scrollTop=projectState.stream||0;
  $('view').querySelector('[data-do="history"]')?.focus({preventScroll:true});
}
async function showText(seq,offset=0){
  const data=await api('room_search',{seq:Number(seq),versions:true,length:12000,offset});
  const m=data.events[0];if(!m)throw new Error('记录暂时不可用');
  dialog('原文 #'+seq+' · '+(names[m.source]||m.source),'<div class="row"><small>'+dt(m.at)+' · 第 '+m.revision+' 版</small>'+
    '<small>'+(offset+1)+' / '+m.size+'</small></div><p class="preserve raw">'+esc(m.text)+'</p><div class="actions">'+
    (offset?btn('part','上一段',seq+':'+Math.max(0,offset-12000)):'')+
    (m.next?btn('part','下一段',seq+':'+m.next):'')+'</div>');
}
async function deliveries(offset=0){
  const page=await api('libraryPage',{section:'outbox',offset});
  dialog('投递记录',page.items.map(n=>{
    const current=room.state==='active'&&room.epoch===n.epoch;
    const retry=current&&n.reason!=='smoke'&&(['uncertain','queued'].includes(n.state)||
        n.state==='waiting'&&room.connection.channels[n.target]?.pendingNotice===n.id);
    return '<section class="record"><div class="row"><b>'+names[n.target]+' · '+esc(phase(n.reason))+'</b>'+tag(deliveryLabel(n))+'</div>'+
      '<p>'+esc(n.detail)+'</p><div class="actions"><small>'+dt(n.updated)+'</small>'+btn('read','原文 #'+n.seq,n.seq,'link')+
      (retry?btn('redeliver','核对后重新投递',n.id):'')+'</div></section>';
  }).join('')+pageControls(page.offset,page.total,page.pageSize,'openDeliveries')||empty('没有投递记录'));
}
function storeDraft(){
  if(!rid||!room||room.id!==rid||!space(rid)?.active)return;
  if(room.epoch!==space(rid).epoch){retireDraft(rid);return}
  drafts.set(rid,{epoch:room.epoch,chat:chatIdentity(),text:$('text').value,recipient:$('target').value,
    start:$('text').selectionStart,end:$('text').selectionEnd});
}
function restoreDraft(){
  const saved=drafts.get(rid);
  const current=saved?.epoch===space(rid)?.epoch?saved:null;
  $('text').value=current?.text||'';
  $('target').value=current?.recipient||'both';
  if(current)$('text').setSelectionRange(current.start,current.end);
}
let composing=false;
$('text').addEventListener('compositionstart',()=>{composing=true});
$('text').addEventListener('compositionend',()=>{composing=false;storeDraft()});
$('text').addEventListener('input',storeDraft);
$('target').addEventListener('change',storeDraft);
$('searchform').onsubmit=e=>{e.preventDefault();historyPage().catch(report)};
$('text').onkeydown=e=>{
  if(e.key==='Enter'&&(e.ctrlKey||e.metaKey)&&!e.isComposing&&!composing&&e.keyCode!==229){
    e.preventDefault();$('message').requestSubmit();
  }
};
$('message').onsubmit=async e=>{
  e.preventDefault();
  if(!room||tab!=='chat'||projectState.search||room.state!=='active'||composing||!$('text').value.trim())return;
  const target=rid,epoch=room.epoch,text=$('text').value,to=$('target').value;
  const prior=unsure.get(target);
  if(prior?.pending&&prior.epoch===epoch)return;
  const id=prior&&prior.epoch===epoch&&prior.to===to&&prior.text===text?prior.id:requestId();
  const job={id,epoch,to,text,pending:true,chat:chatIdentity()};
  unsure.set(target,job);
  $('send').disabled=true;
  try{
    const result=await endpoint('/api/room_send',{room:target,epoch,text,to,requestId:id});
    if(unsure.get(target)!==job){
      const retired=previousDrafts.get(target);
      if(retired?.epoch===epoch&&retired.chat===job.chat&&retired.text===text&&retired.recipient===to){
        previousDrafts.delete(target);
        if(target===rid&&room)draftNotice();
      }
      return;
    }
    unsure.delete(target);
    const draft=drafts.get(target);
    if(draft?.epoch===epoch&&draft.text===text&&draft.recipient===to)draft.text='';
    if(rid!==target||room?.epoch!==epoch)return;
    if($('text').value===text&&$('target').value===to)$('text').value='';
    if(result.pairReport){pairRun++;showPairReport(result.pairReport);return}
    if(result.stage&&tab==='chat')await viewTab('tasks',{task:result.id});
    else await refresh(tab==='chat');
  }catch(err){
    if(target===rid&&room?.epoch===epoch)report(err);
  }finally{
    job.pending=false;
    if(target===rid&&room?.epoch===epoch)$('send').disabled=false;
  }
};
