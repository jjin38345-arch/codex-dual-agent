'use strict';
const $ = id => document.getElementById(id);
const esc = value => String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const names = {panel:'我',codex:'Codex',agy:'Antigravity',bridge:'协作服务',both:'双方'};
const labels = {
  consult:'独立调查',compose:'汇总方案',approval:'待你批准',assigned:'已分配',running:'执行中',review:'待复核',
  blocked:'受阻',decision:'待你决定',accepted:'已验收',cancelled:'已取消',waiting:'待投递',sending:'发送中',queued:'已排队',
  uncertain:'待核对',received:'已接收',fetched:'已取上下文',expired:'已失效',verified:'验证通过',format_error:'回执不完整',test:'连接验证',user:'用户原文',assistant:'助手',
  legacy:'旧版委派',assignment:'分工',file:'文件版本',decision_needed:'等待决定',proposal:'方案',opinion:'独立意见',
  pair:'配对',delivery:'投递',receipt:'回执',question:'提问',reply:'回复',request:'消息',update:'同步',
  progress:'进展',claim:'编辑登记',control:'会话',result:'交付',rework:'返工',approved:'已批准',analysis_summary:'调查结论',
  registered:'已登记',merged:'已合并',notified:'已通知 · 待回执',moved:'已移走',missing:'已核对缺失',reused:'复用验收',reconciled:'已核对',reassign:'分工变更',sync:'同步',withdraw:'撤回',claimed:'编辑中',released:'已释放',committed:'已提交',
  archive:'归档',restore:'移出归档',checking:'待核实能力',manual:'人工接管',compare:'核对结论',assess:'独立复核',
  autonomy:'自主分工',check:'待核实',evidence:'复核依据',final:'最终交付',handover:'任务接管',support:'支援请求',integrate:'整合',transfer:'转交牵头',plan:'步骤调整'
};
const phase = key => labels[key]||key;
const dt = ts => ts? new Date(ts*1000).toLocaleString('zh-CN',{hour12:false,month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'}):'尚无';
const activeTask = t=>!['accepted','cancelled'].includes(t.stage);
const tag = key => '<span class="tag '+(['approval','uncertain','blocked','decision','waiting'].includes(key)?'wait':['cancelled','expired','released'].includes(key)?'dim':'')+'">'+esc(phase(key))+'</span>';
const btn = (op,text,id='',cl='quiet')=>'<button type="button" class="'+cl+'" data-do="'+op+'" data-key="'+esc(id)+'">'+esc(text)+'</button>';
const avatar = side => '<div class="avatar '+esc(side)+'">'+({panel:'我',codex:'C',agy:'A',bridge:'⇄'}[side]||'·')+'</div>';
const options = v=>Object.entries(v).map(([k,s])=>'<option value="'+esc(k)+'">'+esc(s)+'</option>').join('');
const sides={codex:'Codex',agy:'Antigravity'};
const field=(label,key,placeholder='',required=true)=>'<label>'+esc(label)+'<input name="'+key+'" autocomplete="off" placeholder="'+esc(placeholder)+'" '+(required?'required':'')+'></label>';
const area=(label,key,value='',required=true)=>'<label>'+esc(label)+'<textarea name="'+key+'" '+(fileFields.has(key)?'spellcheck="false" autocapitalize="off" autocorrect="off" dir="ltr" ':'')+(required?'required':'')+'>'+esc(value)+'</textarea></label>';
const select=(label,key,o)=>'<label>'+esc(label)+'<select name="'+key+'">'+options(o)+'</select></label>';
const check=(label,key,required=false)=>'<label><input type="checkbox" name="'+key+'" '+(required?'required':'')+'>'+esc(label)+'</label>';
const empty = s=>'<div class="empty">'+esc(s)+'</div>';
let lib,room,rid='',tab='chat',token='',waiting=0,modalAction,toastTimer,busy=false,historyRows=[],historyIndex=0;
const drafts=new Map(),unsure=new Map();
const loc=new URL(location.href);
const sidecarToken=loc.searchParams.get('token');
let reconnecting=null,retryTimer,retryCount=0,offline=false,expiredPanel=false,sessionGeneration=0;
const readonlyCalls=new Set(['list','watch','snapshot','pairLink','pairCheck','room_search','storage','updates','updateStatus','editGet','doctor']);
function recoveryMessage(){
  if(!expiredPanel)return '面板连接中断，正在重连。未发送的草稿保留在当前窗口。';
  if(window.dualEmbed)return '面板授权已过期，正在向宿主重新申请。无需解绑。';
  if(window.sidecar||sidecarToken)return '侧栏连接已过期。请点「重新连接」向宿主刷新授权，或重新打开协作中心。';
  return '本机面板授权已过期，请从插件或启动器重新打开。原配对不受影响。';
}
function showOffline(err){
  if(!err?.connection)return;
  offline=true;
  expiredPanel=expiredPanel||!!err.expired;
  const banner=$('panelRecovery');
  if($('dialog').open)$('dialog').appendChild(banner);
  else if(banner.parentElement!==document.body)document.body.appendChild(banner);
  $('recoveryText').textContent=recoveryMessage();banner.hidden=false;
  if(!document.hidden&&!retryTimer&&!reconnecting&&retryCount<6){
    retryTimer=setTimeout(()=>{retryTimer=null;reconnect(false)},Math.min(30000,1500*2**retryCount++));
  }
}
function recovered(){
  if(!offline)return;
  offline=false;expiredPanel=false;retryCount=0;sessionGeneration++;
  clearTimeout(retryTimer);retryTimer=null;
  $('panelRecovery').hidden=true;
}
function failedRequest(expired=false){
  return Object.assign(new Error(expired?'面板授权已过期。':'连接中断，请核对操作结果。'),{connection:true,expired});
}
async function transport(path,params,manual){
  const action=path.slice(5);
  if(window.dualEmbed)return window.dualEmbed(action,params,manual);
  const headers={'Content-Type':'application/json','X-Panel-Visible':document.hidden?'0':'1'};
  if(token)headers.Authorization='Bearer '+token;
  if(sidecarToken&&!window.sidecar?.fetch)headers['X-Sidecar-Token']=sidecarToken;
  const call=window.sidecar?.fetch?.bind(window.sidecar)||window.fetch.bind(window);
  const controller=new AbortController();
  const ms=['storageApply','backupConfigure','backupClean'].includes(action)?1800000:
      ['watch','list','pairLink','snapshot'].includes(action)?30000:120000;
  const timer=setTimeout(()=>controller.abort(),ms);
  try{
    let result;
    try{result=await call(path,{method:'POST',headers,body:JSON.stringify(params),signal:controller.signal})}
    catch{throw failedRequest()}
    if(result.status===401||result.status===403||result.status===410)throw failedRequest(true);
    if([502,503,504].includes(result.status))throw failedRequest();
    let data;
    try{data=await result.json()}catch{throw failedRequest()}
    if(!result.ok){
      if(data.code==='panel_expired'||path==='/exchange')throw failedRequest(true);
      throw new Error(data.error||'无法获取面板数据');
    }
    return data;
  }finally{clearTimeout(timer)}
}
const endpoint=async(path,params={},manual=false)=>{
  const start=sessionGeneration;
  try{
    const data=await transport(path,params,manual);
    if(offline&&start===sessionGeneration&&path==='/api/list')recovered();
    return data;
  }catch(err){
    if(start===sessionGeneration)showOffline(err);
    if(err.connection&&!readonlyCalls.has(path.slice(5))&&path!=='/exchange')
      throw new Error('响应中断，未自动重试。请先核对结果，再决定是否提交。');
    throw err;
  }
};
async function reconnect(manual){
  if(reconnecting||document.hidden)return;
  if(manual){clearTimeout(retryTimer);retryTimer=null;retryCount=0}
  const reauth=expiredPanel&&manual;
  const attempt=async()=>{
    if(reauth&&window.sidecar?.auth?.requestCredentialRefresh)
      window.sidecar.auth.requestCredentialRefresh();
    await endpoint('/api/list',{},manual);
    if(!lib||!room)return list();
    const id=rid;
    await loadSpaces();
    if(id!==rid)return;
    if(!available(id))return choose(defaultRoom());
    await refresh(false);
    if($('dialog').open&&$('dialog').classList.contains('connection-check'))refreshLink();
    if(manual)inform('已重新连接，未自动重新提交操作。');
  };
  reconnecting=attempt();
  try{await reconnecting}
  catch(err){if(manual&&!err.connection)inform(err.message)}
  finally{
    reconnecting=null;
    if(offline)showOffline(failedRequest(expiredPanel));
  }
}
function resumePanel(){
  if(document.hidden||busy)return;
  if(offline||!lib){retryCount=0;reconnect(false)}
  else refreshLink();
}
window.addEventListener('online',resumePanel);
window.addEventListener('pageshow',event=>{if(event.persisted)resumePanel()});
document.addEventListener('visibilitychange',resumePanel);
$('reconnectPanel').onclick=()=>reconnect(true);
$('dialog').addEventListener('close',()=>{
  if(!$('dialog').open&&$('panelRecovery').parentElement!==document.body)document.body.appendChild($('panelRecovery'));
});
const api=(action,params={})=>endpoint('/api/'+action,{room:rid,epoch:room?.epoch,...params});
const requestId=()=>crypto.randomUUID?crypto.randomUUID():Array.from(crypto.getRandomValues(new Uint32Array(4))).join('-');
const inform=message=>{
  clearTimeout(toastTimer);
  if($('dialog').open){$('dialogerror').textContent=message;return;}
  $('toast').textContent=message;$('toast').hidden=false;toastTimer=setTimeout(()=>$('toast').hidden=true,4500);
};
// Only format plugin-owned file fields. Native chat links, URLs, IDs and
// the casing of individual folder names are deliberately left untouched.
function folderText(value){
  if(typeof value!=='string')return value??'';
  if(!/^[a-z]:[\\/]/i.test(value))return value;
  return value[0].toUpperCase()+value.slice(1).replace(/\//g,'\\');
}
const fileText=value=>typeof value==='string'&&!/^[a-z][\w+.-]*:\/\//i.test(value)?folderText(value).replace(/\//g,'\\'):value;
function fileNote(text){
  const prefix='已核对移走位置 ';
  return text.startsWith(prefix)?prefix+fileText(text.slice(prefix.length)):text;
}
function messageText(m){
  if(m.kind==='claim'&&m.text.startsWith('已领取文件 '))return fileText(m.text);
  if(m.kind==='file'){
    const split=m.text.indexOf(' · ');
    if(split>0)return fileText(m.text.slice(0,split))+' · '+fileNote(m.text.slice(split+3));
  }
  return m.text;
}
const folderKey=value=>folderText(String(value||'').trim()).replace(/\\/g,'/').replace(/\/+$/,'').toLowerCase();
const sameFolder=(a,b)=>!!folderKey(a)&&folderKey(a)===folderKey(b);
const savedFolder=(path,prior)=>sameFolder(path,prior)?prior:path;
const folderFields=new Set(['common','codexRoot','agyRoot','root','target']);
const fileFields=new Set(['zones','deliverables']);
function formatFolderField(e){
  const input=e.target;
  if(e.isComposing||!input.name)return;
  let value;
  if(input instanceof HTMLInputElement&&folderFields.has(input.name)){
    value=folderText(input.value);
    input.title=value;
  }else if(input instanceof HTMLTextAreaElement&&fileFields.has(input.name)){
    value=input.value.split('\n').map(fileText).join('\n');
  }else return;
  if(value===input.value)return;
  const {selectionStart:start,selectionEnd:end,selectionDirection:direction}=input;
  input.value=value;
  if(start!==null)input.setSelectionRange(start,end,direction);
}
for(const event of ['input','change','compositionend'])$('dialogform').addEventListener(event,formatFolderField,true);
let releaseProjectListeners=()=>{};
$('dialog').addEventListener('close',()=>{if(!$('dialog').open)releaseProjectListeners()});
function dialog(title,html,ok='',action=null){
  closeFolders();
  releaseProjectListeners();
  $('ok').classList.remove('destructive');
  $('dialog').classList.remove('pair-manager','creating','edit-view','connection-check');
  $('dialogactions').querySelector('#regenerateRoom')?.remove();
  $('dialogbody').oninput=null;
  $('dialogactions').querySelector('[data-do="close"]').textContent='取消';
  $('dialogtitle').textContent=title;
  $('dialogbody').innerHTML=html;
  syncPathControls();
  $('dialogerror').textContent='';
  $('ok').textContent=ok;
  $('dialogactions').hidden=!ok;
  modalAction=action;
  if(!$('dialog').open)$('dialog').showModal();
  $('dialog').scrollTop=0;
}
$('dialogform').onsubmit=async e=>{
  e.preventDefault();if(!modalAction||busy)return;
  busy=true;$('ok').disabled=true;
  const action=modalAction;
  try{
    const close=await action(Object.fromEntries(new FormData(e.target)));
    if(close!==false&&action===modalAction)$('dialog').close();
  }catch(err){inform(err.message)}
  finally{busy=false;$('ok').disabled=false}
};
async function mutate(name,params){
  const target=rid;
  const data=await api(name,{...params,requestId:params.requestId||requestId()});
  if(rid===target)await refresh().catch(()=>inform('已提交，刷新暂时中断。请勿重复提交。'));
  return data;
}
async function list(use){
  await loadSpaces();
  if(use===undefined || (use&&!available(use)))use=available(rid)?rid:defaultRoom();
  await choose(use);
}
async function choose(id){
  closeSpaceMenu();
  if($('dialog').open)$('dialog').close();
  if(rid&&available(rid))drafts.set(rid,$('text').value);
  waiting++;rid=id;tab='overview';room=null;historyIndex=0;historyRows=[];
  hideDrawer();
  $('query').value='';historyTask='';$('from').value='';$('to').value='';$('source').value='';$('revisions').checked=false;
  $('text').value=drafts.get(rid)||'';
  if(rid)archived=space(rid)?.state==='archived';
  drawSpaces();
  $('welcome').hidden=!!id;$('workspace').hidden=!id;$('tools').hidden=!id;
  $('topMenu').hidden=!id;
  $('tabs').hidden=!id;
  document.querySelector('.top').hidden=false;
  $('view').replaceChildren();$('right').replaceChildren();$('notice').hidden=true;$('compose').hidden=true;
  if(!id){$('pageTitle').textContent='开始协作';$('title').textContent='共享会话';$('subtitle').textContent='新建配对或连接已有聊天';return}
  await refresh(true);
  watch(waiting);
}
const peerNames=['codex','agy'];
function signalPills(link,relay,full=false){
  return peerNames.map(s=>{
    const online=!!link?.[s]&&(s==='codex'||!!relay?.ready);
    const note=online?'在线':'待连接';
    return '<span class="signal-pill '+(online?'on':'')+'" title="'+names[s]+' 插件'+note+'">'+
      '<i aria-hidden="true"></i>'+names[s]+(full?' '+note:'')+'</span>';
  }).join('');
}
function drawConnection(){
  const c=room.connection,active=room.state==='active',b=c?.bound;
  const channels=Object.values(c?.channels||{});
  const alert=!b||channels.some(v=>v.hold||v.uncertain||v.needsIdle||v.refreshNeeded||v.probe==='mismatch'||(v.route?.status&&v.route.status!=='verified'))||!room.relay?.agentapi;
  $('pairStatus').hidden=!['active','paused'].includes(room.state);
  $('pairStatus').classList.toggle('attn',active&&alert);
  const other={paused:'配对已暂停',unbound:'已取消配对',archived:'已归档'};
  const caption=!active?other[room.state]:!b?'绑定待核对':'已配对';
  $('subtitle').innerHTML=active&&b?'<span class="pair-ready">'+glyph('tick')+caption+'</span>'+
    '<span class="signal-list">'+signalPills(c.link,{ready:room.relay?.agentapi})+'</span>':esc(caption||'待核对');
  $('subtitle').title=room.peers.reduce((n,p)=>n+p.synced,0)+' 条原生记录'+
    (active&&c?.link?.confirmedAt?' · 上次双端插件确认 '+dt(c.link.confirmedAt):'');
  const stalled=peerNames.filter(s=>c?.channels?.[s]?.needsIdle);
  $('pairStatus').querySelector('span').textContent=active&&stalled.length?'核对待办':'检测配对';
  $('pairStatus').setAttribute('aria-label',active&&stalled.length?'核对待办并检测配对':'检测配对');
}
async function refresh(bottom=false){
  const id=rid;
  if(!id)return;
  const snap=await api('snapshot');
  if(rid!==id)return;
  room=snap;
  const local=space(id);
  if(local && (local.name!==snap.name||local.state!==snap.state||local.epoch!==snap.epoch)){
    await loadSpaces();
    if(id!==rid)return;
    if(!available(id))return choose(defaultRoom());
    archived=snap.state==='archived';drawSpaces();
  }
  if(tab==='settings')return;
  $('title').textContent=snap.name;
  drawConnection();
  $('mode').value=room.mode;$('mode').disabled=room.state!=='active';
  $('modeBox').hidden=['archived','unbound'].includes(room.state);
  $('unarchive').hidden=room.state!=='archived';
  $('quickTask').hidden=room.state!=='active';
  $('pause').hidden=['unbound','archived'].includes(room.state);
  $('unlink').hidden=!['active','paused'].includes(room.state);
  $('pause').textContent=room.state==='paused'?'恢复':'暂停';
  const warnings=[];
  if(room.editPending)warnings.push('编辑待应用 · '+room.editPending.detail+' · 从编辑共享会话可查看或撤回');
  if(room.state==='paused')warnings.push('已暂停新的协作与写入，已发出的宿主操作可能仍在运行。');
  if(room.state==='unbound')warnings.push('已取消配对。此处保留共享历史，两端已停止同步。');
  if(room.state==='archived')warnings.push('此共享会话已归档。历史可查，两端同步和任务通知已停止。');
  if(room.state==='active'&&!room.relay.agentapi)warnings.push('Antigravity 通知待连接 · 发往该端的消息将保留在队列');
  if(room.state==='active'&&room.issues)warnings.push(...Object.values(room.issues));
  $('notice').hidden=!warnings.length;$('notice').textContent=warnings.join('　');
  $('notice').dataset.relayOnly=String(warnings.length===1&&room.state==='active'&&!room.relay.agentapi);
  $('right').innerHTML=summary();
  render(bottom);
}
async function watch(n){
  while(waiting===n&&room){
    try{
      const res=await api('watch',{signature:room.signature});
      if(waiting!==n)return;
      if(res.removed){drafts.delete(rid);return list()}
      if(res.changed){await refresh();if(waiting===n&&!menuTarget)await loadSpaces()}
    }catch(e){
      if(waiting!==n)return;
      try{await loadSpaces();if(waiting===n&&!available(rid))return choose(defaultRoom())}catch{}
      if(e.connection)showOffline(e);
      await new Promise(done=>setTimeout(done,4000));
      if(waiting===n)try{await refresh()}catch{}
    }
  }
}
function peerView(p){
  const recent=Date.now()/1000-p.hook_seen<180;
  const gaps=p.gaps.map(g=>Array.isArray(g)?g.join('–'):g).join('、');
  return '<div class="peer">'+avatar(p.side)+'<div><strong>'+names[p.side]+'</strong><span class="dot '+(recent?'':'idle')+'"></span><small>'+
    esc(p.model||'等待模型上报')+'</small><small>'+p.synced+' 条 · 已取至 #'+p.read_seq+'</small>'+
    '<small>最近原文　'+dt(p.lastVisible)+'</small><small>已核对 '+(p.volumes?.verified||0)+' / '+(p.volumes?.found||0)+' 份日志 · 待续读 '+(p.pendingContext||0)+'</small>'+
    '<small>最近钩子　'+dt(p.hook_seen)+'</small></div></div>'+
    (gaps?'<details class="log-gaps"><summary>日志提示 · '+p.gaps.length+' 项</summary><p>步骤编号不连续或内容截断，不能据此判断配对失败。</p>'+esc(gaps)+'</details>':'');
}
function peerBrief(p){
  return '<div class="peer">'+avatar(p.side)+'<div><strong>'+names[p.side]+'</strong>'+
    '<small data-endpoint="'+p.side+'">'+endpointBadge(p.side)+'</small></div></div>';
}
function summary(){
  const todo=room.tasks.filter(activeTask);
  const events=room.outbox.filter(m=>m.state!=='expired').slice(0,4);
  const expired=room.outbox.filter(m=>m.state==='expired').length;
  return '<section class="sect"><div class="row"><h3>两端同步</h3>'+btn('syncInfo','详情','','link')+'</div>'+room.peers.map(peerBrief).join('')+'</section>'+
    '<section class="sect"><div class="row"><h3>当前分工 · '+todo.length+'</h3>'+btn('tasks','查看全部','','link')+'</div>'+
    (todo.slice(0,4).map(t=>'<button class="taskmini" data-do="focus" data-key="'+esc(t.id)+'">'+tag(t.stage==='waiting'?'待前置':t.stage)+'　'+names[t.owner]+'<span>'+esc(t.text)+'</span></button>').join('')||'<p class="minor">没有未完成的分工</p>')+'</section>'+
    '<section class="sect"><h3>投递记录</h3>'+(events.map(m=>'<div class="row minor">'+names[m.target]+' '+tag(m.displayState||m.state)+(m.taskState?' '+tag(m.taskState):'')+'</div><div class="minor">'+esc(m.detail)+'</div>').join('<br>')||'<p class="minor">暂无通知</p>')+(expired?btn('syncInfo','查看已失效的 '+expired+' 条记录','','link'):'')+'</section>';
}
function message(m){
  const source=m.kind==='user'?'panel':m.source;
  const name=m.kind==='user'?'我 · '+names[m.source]:(names[m.source]||m.source);
  const label=m.kind==='request'?' → '+names[m.detail.target]:['assistant','user'].includes(m.kind)?'':' · '+phase(m.kind);
  return '<article class="event '+(['assignment','result','proposal','approved','decision','accepted','rework'].includes(m.kind)?'action':'')+'">'+avatar(source)+'<div><div class="meta"><strong>'+esc(name)+'</strong>'+esc(label)+
    ' <span>'+dt(m.at)+'</span> <span>#'+m.seq+(m.revision>1?' v'+m.revision:'')+'</span>'+(m.task?'<span>'+esc(m.task)+'</span>':'')+
    (m.detail.partial?tag('原记录截断'):'')+'</div><div class="message">'+esc(messageText(m))+'</div>'+
    (m.next?btn('read','展开原文',m.seq,'link'):'')+'</div></article>';
}
function taskView(t){
  if(taskSpec(t).auto)return autoCard(t);
  const id=esc(t.id), can=room.state==='active'&&activeTask(t);
  let ops='';
  if(can){
    if(t.stage==='approval')ops+=btn('approve','批准方案',id,'primary');
    if(t.stage==='review')ops+=btn('accept','验收通过',id,'primary')+btn('rework','要求修改',id);
    if(['assigned','running','review','blocked','decision'].includes(t.stage))
      ops+=btn('assign','重新分工',id)+btn('transfer','转交牵头',id);
    ops+=btn('replan','调整范围',id)+btn('cancel','取消任务',id,'danger');
  }
  const opinions=room.opinions.filter(o=>o.task===t.id).map(o=>'<p class="minor">'+names[o.side]+' · '+esc(o.text)+'</p>').join('');
  const specification=Object.entries(JSON.parse(t.spec||'{}')).map(([k,v])=>'<p class="minor">'+esc(({verification:'验收',cost:'成本',constraints:'约束',goal:'目标'})[k])+'　'+esc(v)+'</p>').join('');
  return '<article class="card" id="task-'+id+'"><div class="row">'+tag(t.stage==='waiting'?'待前置':t.stage)+'<small>'+id+' · v'+t.rev+'</small></div><p>'+esc(t.text)+'</p>'+
    '<div class="minor">牵头 '+names[t.lead]+'　执行 '+names[t.owner]+'　返工 '+t.round+'/2</div>'+specification+opinions+
    (t.proposal?'<p class="preserve">'+esc(t.proposal)+'</p>':'')+(t.result?'<p>交付　'+esc(t.result)+'</p>':'')+
    (t.accepted?'<p class="minor">验收　'+esc(t.accepted)+'</p>':'')+'<div class="actions">'+ops+btn('related','相关历史',id,'link')+'</div></article>';
}
function overview(){
  const stats=Object.fromEntries(room.stats.map(x=>[x.stage,x.n]));
  const sum=keys=>keys.reduce((total,key)=>total+(stats[key]||0),0);
  const complete=sum(['accepted']), running=sum(['running','assigned','consult','compose']), reviews=sum(['approval','review','compare','blocked','decision','checking','manual']);
  const total=running+reviews+complete;
  const pending=room.tasks.filter(activeTask).sort((a,b)=>Number(['approval','decision','blocked','review','compare','manual','checking'].includes(b.stage))-Number(['approval','decision','blocked','review','compare','manual','checking'].includes(a.stage)));
  const count=room.peers.reduce((v,p)=>v+p.synced,0);
  const icons=[
    '<path d="M4 5h16v12H9l-5 3zM8 9h8M8 13h5"/>',
    '<path d="M3 6h18M3 12h14M3 18h9M18 15l3 3-3 3"/>',
    '<path d="M8 4H5v17h14V4h-3M9 3h6v4H9zM8 13l3 3 5-5"/>'
  ];
  const icon=i=>'<span class="glyph"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linejoin="round" stroke-linecap="round" stroke-width="1.7">'+icons[i]+'</svg></span>';
  const chart=[['已同步消息',count,'history',room.peers.map(p=>names[p.side]+' '+p.synced).join('　')],
               ['进行中',running,'tasks','已验收 '+complete+'　待处理 '+reviews],
               ['待处理',reviews,'tasks','待我审批 '+sum(['approval','decision'])+'　待复核 '+sum(['review','compare'])+'　待处理 '+sum(['blocked','checking','manual'])]];
  const metrics=chart.map(([label,n,action,sub],i)=>'<button class="metric" data-do="'+action+'"><div class="row">'+
    '<span>'+label+'</span>'+icon(i)+'</div><b>'+n.toLocaleString()+'</b><div class="minor">'+esc(sub)+'</div></button>').join('');
  const dated=Array.from({length:14},(_,i)=>{const d=new Date();d.setDate(d.getDate()+i-13);return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0')});
  const blocks=dated.flatMap(day=>Array.from({length:6},(_,j)=>{
    const n=room.activity.filter(r=>r.day===day&&Math.floor(r.hour/4)===j).reduce((m,r)=>m+r.n,0);
    return '<i class="l'+(n?Math.min(4,Math.ceil(Math.log2(n+1))):0)+'" title="'+day+' '+j*4+'–'+(j+1)*4+' 时 · '+n+' 条"></i>';
  }));
  const bars=Array.from({length:6},(_,j)=>blocks.filter((_,i)=>i%6===j).join('')).join('');
  const delays=room.outbox.filter(o=>['waiting','uncertain','queued'].includes(o.state));
  const alerts=room.peers.some(p=>p.gaps.length);
  const cluster=room.peers.slice().reverse().map(p=>{
    return '<button class="endpoint" data-do="pairCheck">'+avatar(p.side)+'<div><strong>'+names[p.side]+'</strong> <small>'+esc(p.model||'等待模型上报')+'</small>'+
      '<div class="minor">已同步 '+p.synced+' 条 · 已取至 #'+p.read_seq+'</div></div><small class="state" data-endpoint="'+p.side+'">'+
      endpointBadge(p.side)+'</small></button>';
  }).join('');
  const tasks=pending.slice(0,4).map(t=>'<button class="todo" data-do="focus" data-key="'+esc(t.id)+'">'+tag(t.stage==='waiting'?'待前置':t.stage)+
    '<span>'+esc(t.text)+'</span><small>'+names[t.owner]+'</small><b>›</b></button>').join('');
  const latest=room.latest.map(m=>'<button class="logline" data-do="read" data-key="'+m.seq+'"><small>'+dt(m.at)+'</small><strong>'+
    esc(m.kind==='user'?'我':names[m.source]||m.source)+'</strong><span>'+esc(messageText(m))+'</span></button>').join('');
  return '<div class="dashboard"><div class="metrics">'+metrics+'</div>'+
    '<section class="box syncbox"><div class="row"><h3>两端同步</h3><div>'+(room.state==='active'?btn('openChat','打开 Codex 聊天','','link'):'')+btn('syncInfo','查看详情 ›','','link')+'</div></div><div class="endpoints">'+cluster+'</div>'+
    (room.state==='active'&&room.native?.codex?.new&&!room.native.codex.desktopConfirmed?
      '<div class="desktop-fix"><span>'+(room.native.codex.project?'Codex 项目已匹配，侧栏归属待核对':'此聊天还没有关联 Codex 项目')+'</span>'+btn('desktopPanel','检查侧栏关联','','link')+'</div>':'')+
    (alerts||delays.length?'<div class="minor flag">'+(alerts?'历史存在待核对记录　':'')+(delays.length?delays.length+' 条通知待确认':'')+'</div>':'')+'</section>'+
    '<div class="pairgrid"><section class="box"><div class="row"><h3>当前分工 <small>'+pending.length+'</small></h3>'+btn('tasks','全部任务 ›','','link')+'</div>'+
    (tasks||empty('暂无待办，可直接创建任务。'))+'</section><section class="box"><div class="row"><h3>协作活动</h3><small>近 14 天 · 每格 4 小时</small></div>'+
    '<div class="heat" aria-label="近 14 天消息活动">'+bars+'</div><div class="row minor"><span>'+dated[0].slice(5)+'</span><span>今天</span></div></section></div>'+
    '<section class="box"><div class="row"><h3>最近动态</h3>'+btn('chat','进入共同会话 →','','primary mini')+'</div>'+ (latest||empty('暂无动态'))+'</section></div>';
}
function render(bottom=false){
  const view=$('view'), atEnd=view.scrollHeight-view.scrollTop-view.clientHeight<75, top=view.scrollTop;
  document.querySelectorAll('[data-tab]').forEach(b=>b.classList.toggle('selected',b.dataset.tab===tab));
  $('filters').hidden=tab!=='history';$('compose').hidden=tab!=='chat'||room.state!=='active';
  let html='';
  $('workspace').dataset.tab=tab;
  $('pageTitle').textContent=({overview:'协作概览',chat:'共同会话',auto:'自主协作',tasks:'任务看板',history:'历史记录',files:'文件与版本',decisions:'项目决策',settings:'设置'})[tab]||'协作中心';
  if(tab==='overview'){
    html=overview();
  }else if(tab==='chat'){
    let prev='';
    html=btn('history','查看完整历史','','link');
    for(const e of room.events){
      const day=new Date(e.at*1000).toLocaleDateString('zh-CN');
      if(day!==prev)html+='<div class="sep">'+day+'</div>';
      html+=message(e);prev=day;
    }
  }else if(tab==='auto'){
    html=autoView();
  }else if(tab==='tasks'){
    html='<div class="row"><h3>任务分工</h3>'+(room.state==='active'?btn('newTask','＋ 创建任务','','primary'):'')+'</div>'+
      (room.tasks.map(taskView).join('')||empty('从一项具体的分工开始。'));
  }else if(tab==='files'){
    html='<h3>文件与版本</h3>'+(room.files.map(f=>'<article class="card"><div class="row"><strong>'+esc(fileText(f.path))+'</strong>'+tag(f.state)+'</div><div class="minor">'+names[f.owner]+' · '+esc(f.task)+' · '+dt(f.updated)+'</div>'+
      room.versions.filter(v=>v.path===f.path).map(v=>'<div class="minor">v'+v.id+'　'+esc(fileNote(v.note))+' · '+esc(v.hash.slice(0,15))+'</div>').join('')+'</article>').join('')||empty('领取或提交文件后会在这里显示。'))+
      '<h3>长输出证据</h3>'+room.evidence.map(e=>'<div class="card">'+esc(e.id)+' · '+Math.ceil(e.size/1024)+' KB '+btn('verify','核对原件',e.id)+'</div>').join('');
  }else if(tab==='decisions'){
    html='<div class="row"><h3>项目决策</h3>'+(room.state==='active'?btn('decide','＋ 新增决策','','primary'):'')+'</div>'+
      (room.decisions.map(d=>'<div class="card"><div class="row">'+tag(d.valid?'现行':'已撤回')+'<small>D'+d.id+' · '+names[d.author]+' · '+dt(d.at)+'</small></div><p>'+esc(d.text)+'</p>'+
      (d.valid&&room.state==='active'?btn('invalidate','撤回',d.id,'link'):'')+'</div>').join('')||empty('将需要双方记住的项目约定写在这里。'));
  }else{
    html=historyRows.map(message).join('')||empty('没有匹配记录。');
    if(historyIndex>0)html+=btn('back','上一页');
    if(historyRows.length===40)html+=btn('more','下一页');
  }
  const expanded=new Set([...view.querySelectorAll('details[open][data-expanded]')].map(el=>el.dataset.expanded));
  view.innerHTML=html;
  for(const el of view.querySelectorAll('details[data-expanded]'))el.open=expanded.has(el.dataset.expanded);
  view.scrollTop=tab==='chat'&&(bottom||atEnd)?view.scrollHeight:bottom?0:top;
}

let historyTask='';
async function historyPage(index=0){
  const f=$('from').valueAsNumber, t=$('to').valueAsNumber;
  const query=$('query').value.trim();
  const args={limit:40,pageOffset:index*40,versions:$('revisions').checked,source:$('source').value,timeline:true};
  if(historyTask&&historyTask===query||room.tasks.some(t=>t.id===query))args.task=query;else args.query=query;
  if(Number.isFinite(f))args.from=new Date($('from').value+'T00:00:00').getTime()/1000;
  if(Number.isFinite(t))args.to=new Date($('to').value+'T23:59:59').getTime()/1000+.999;
  const current=rid;
  const result=await api('room_search',args);
  if(rid!==current)return;
  historyIndex=index;historyRows=result.events;tab='history';render(true);
}
let sysInfo={},updateInfo={},settingsGroup='storage';
function setting(title,description,controls=''){
  return '<div class="setting"><div><strong>'+esc(title)+'</strong><p>'+esc(description)+'</p></div><div class="actions">'+controls+'</div></div>';
}
function bytes(value){
  const units=['B','KiB','MiB','GiB','TiB'];
  let i=0;
  while(value>=1024&&i<units.length-1){value/=1024;i++}
  return value.toFixed(i===0?0:i<3?1:2)+' '+units[i];
}
function backupRows(b){
  if(!b||b.error)return setting('升级备份',b?.error||'请重新加载新版服务。',btn('refresh','刷新'));
  const recent=b.latest?' · 最近备份 '+dt(b.latest):' · 下次升级时创建';
  return setting('共享库快照',b.count+' 份 · 占用 '+bytes(b.bytes)+' · 去重节省 '+bytes(b.saved)+recent,tag('保留 '+b.keep+' 份'))+
    setting('备份位置',folderText(b.path),btn('backupSettings','备份设置'))+
    setting('过期快照','可清理 '+b.remove+' 份 · 预计释放 '+bytes(b.reclaim)+'。始终保留当前回滚所需的快照。安装成功后自动清理。',
      b.remove||b.reclaim?btn('backupClean','立即清理'):tag('无需清理'));
}
async function settingsPage(group=settingsGroup){
  settingsGroup=group;
  tab='settings';
  hideDrawer();
  $('workspace').hidden=false;$('tabs').hidden=false;$('welcome').hidden=true;
  $('workspace').dataset.tab=tab;
  $('pageTitle').textContent=({overview:'协作概览',chat:'共同会话',auto:'自主协作',tasks:'任务看板',history:'历史记录',files:'文件与版本',decisions:'项目决策',settings:'设置'})[tab]||'协作中心';
  document.querySelector('.top').hidden=true;
  $('compose').hidden=true;$('notice').hidden=true;$('filters').hidden=true;
  document.querySelectorAll('[data-tab]').forEach(b=>b.classList.toggle('selected',b.dataset.tab===tab));
  [sysInfo,updateInfo]=await Promise.all([api('storage'),api('updates')]);
  if(tab!=='settings')return;
  const s=sysInfo,u=updateInfo,c=u.candidate;
  const groups={storage:'本地存储',updates:'版本与更新',manage:'协作与诊断'};
  const nav='<div class="settingsbar"><div class="sectiontabs">'+Object.entries(groups).map(([id,title])=>
    btn('group',title,id,id===group?'selected':'')).join('')+'</div><input id="filterSettings" type="search" aria-label="搜索设置" placeholder="搜索设置…"></div>';
  const storage='<section class="settingslist" data-group="storage">'+
    setting('本地存储位置',folderText(s.data),btn('location','更改位置'))+
    setting('共享归档',s.rooms+' 个空间 · 数据与附件约 '+bytes(s.bytes),rid?btn('export','导出当前会话'):'')+
    setting('迁移保护',s.busy?'正在使用文件或执行任务，请在空闲时迁移。':'复制校验后再切换目录。旧目录会保留，私有历史不会上传。',tag('已开启'))+
    backupRows(s.backup)+
    (s.previous?setting('上次存储位置',folderText(s.previous)):'')+'</section>';
  const updates='<section class="settingslist" data-group="updates">'+
    setting('Dual Agent　v'+u.version,'GitHub · '+u.repo,btn('checkUpdate','↻ 检查更新','','quiet'))+
    setting('更新渠道','稳定版只接收正式版本。测试版包含预发布版本，切换渠道不会降级。',
      '<select id="channel" aria-label="更新渠道">'+options({stable:'稳定版 (Stable)',beta:'测试版 (Beta)'})+'</select>')+
    setting('启动时自动检查更新','启用后每 12 小时最多检查一次公开版本。不会自动安装或发送聊天内容。',
      '<label class="toggle"><input id="autoCheck" type="checkbox" aria-label="自动检查更新" '+(u.autoCheck?'checked':'')+'><span></span></label>')+
    setting('本地发布目录',folderText(u.localDir)||'未指定。可选择包含 ZIP 和同名 .sha256 的可信文件夹。',btn('localDir','设置目录'))+
    setting('最近检查',u.checked?dt(u.checked)+'　'+u.message:'尚未检查。请点击上方检查更新。')+
    (c?setting('可用版本 v'+c.version,(c.source==='local'?'本地包':'GitHub Releases')+' · '+bytes(c.size)+'\n'+c.notes,
      btn('applyUpdate','一键更新到 '+c.version,'','primary')):'')+
    (u.job?.detail?setting('更新状态',u.job.detail,btn('group','刷新','updates')):'')+'</section>';
  const manage='<section class="settingslist" data-group="manage">'+
    setting('连接状态','核对客户端版本、消息通道及插件启用情况。',btn('doctor','连接诊断'))+
    setting('配对已有聊天','选择两个聊天，或在两侧分别生成一次性配对码。',btn('pair','新建配对')+btn('code','生成配对码'))+
    setting('管理配对','查看和取消当前配对，或从 v3 导入旧记录。',btn('oldPairs','管理配对'))+
    (rid&&room.state==='active'?setting('共享会话设置','调整配对、两端工作目录和协作权限。',btn('editRoom','编辑共享会话',rid)):'')+
    (rid?setting('当前空间',room.name,btn('syncInfo','同步详情')+(['active','paused'].includes(room.state)?btn('unbind','取消配对','','quiet unlink'):'')):'')+
    setting('共享会话','仅管理插件中的配对、名称和本地共享记录。',btn('rooms','会话列表')+btn('showArchived','已归档'))+
    '</section>';
  $('view').innerHTML='<div class="settingspage">'+nav+storage+updates+manage+'</div>';
  function filter(text){
    for(const section of $('view').querySelectorAll('.settingslist')){
      let n=0;
      for(const row of section.querySelectorAll('.setting')){
        row.hidden=!!text&&!row.textContent.toLowerCase().includes(text.toLowerCase());if(!row.hidden)n++;
      }
      section.hidden=text?!n:section.dataset.group!==group;
    }
  }
  filter('');
  $('filterSettings').oninput=e=>filter(e.target.value.trim());
  $('channel').value=u.channel;
  $('channel').onchange=e=>setPrefs({channel:e.target.value}).catch(error=>inform(error.message));
  $('autoCheck').onchange=e=>setPrefs({autoCheck:e.target.checked}).catch(error=>inform(error.message));
}
async function setPrefs(values){
  await api('updatePrefs',values);
  await settingsPage('updates');
}
async function viewTab(next){
  if(next==='settings')return settingsPage();
  if(!rid)return list('');
  if(tab==='settings'){
    document.querySelector('.top').hidden=false;
    tab=next;await refresh(true);
  }
  if(next==='history')return historyPage();
  tab=next;render(true);
}
let pairRun=0,pairReport=null;
const connectionLabel={idle:'空闲',busy:'工作中',unknown:'忙闲未知'};
function endpointBadge(side){
  const c=room.connection?.channels?.[side],active=room.state==='active';
  const online=room.connection?.link?.[side]&&(side==='codex'||room.relay?.agentapi);
  const state=!active?(room.state==='paused'?'已暂停':'未启用'):
    c?.hold?'尚未发送':c?.uncertain?'投递待核实':c?.receipts?'已送达，待获取':c?.inFlight||c?.outstanding?'等待回执':c?.needsIdle?'核对待办':
    c?.waiting&&c?.activity==='busy'?'本轮合并':c?.waiting?'待投递':online?'插件在线':'待连接';
  return '<span class="dot '+(!active?'idle':online&&!c?.hold&&!c?.uncertain&&!c?.needsIdle?'':'alert')+'"></span>'+state;
}
function updateEndpointBadges(){
  if(!room)return;
  document.querySelectorAll('[data-endpoint]').forEach(e=>e.innerHTML=endpointBadge(e.dataset.endpoint));
}
function pairingHeadline(d){
  if(d.state==='archived'||d.state==='unbound')return ['muted','当前未启用配对','原记录保留。如需重新绑定，请从管理配对进入。'];
  if(!d.bound||d.conflict)return ['warn','配对记录不一致','请在编辑共享会话中核对原生聊天编号。已停止自动修复。'];
  if(d.state==='paused')return ['muted','配对保留 · 已暂停','暂停期间没有发送提醒。恢复后插件自动核对连接。'];
  if(d.edit)return ['warn','已配对 · 编辑待生效','请先完成当前步骤或撤回编辑，再修复连接。'];
  const channels=Object.values(d.channels);
  if(['disabled','review','missing','partial'].includes(d.codex.hooks.state))
    return ['warn','已配对 · 请核对钩子','请在 Codex 的「设置 → 钩子 → 双向协作」核对当前版本。'];
  if(channels.some(c=>c.uncertain))return ['warn','已配对 · 未确认送达','请先查看目标聊天。原聊天可直接读取待办，无需暂停或重新配对。'];
  if(channels.some(c=>c.hold))return ['warn','已配对 · 提醒尚未发送','待办已保留。请核对下面的原因，处理后再投递。'];
  if(channels.some(c=>c.route?.status&&c.route.status!=='verified'))return ['warn','已配对 · 需检查消息接口','当前连接无法核实目标聊天，请查看投递详情。'];
  if(channels.some(c=>c.refreshNeeded))return ['muted','已配对 · 等待读取新版本','原聊天下次使用协作工具时会提示刷新，无需重复暂停。'];
  if(channels.some(c=>c.needsIdle))return ['warn','已配对 · 待确认空闲','宿主未返回忙闲状态。确认原聊天空闲后，可投递已有待办一次。'];
  if(!d.relay.ready||!d.link?.both)
    return ['muted','已配对','正在等待插件通道确认，无需发送测试消息。'];
  if(channels.some(c=>c.inFlight||c.waiting||c.outstanding))
    return ['ok','已配对','插件通道正常。待办的接收情况见下方投递详情。'];
  return ['ok','已配对',''];
}
function pairSide(d,side){
  const c=d.channels[side],log=c.logs,hook=d.codex.hooks,notes=[];
  const line=(title,value,bad=false)=>'<div class="check-line"><span>'+esc(title)+'</span><b'+(bad?' class="check-attn"':'')+'>'+esc(value)+'</b></div>';
  const hooks={trusted:'已信任',disabled:'有开关关闭',review:'待审阅',partial:'未全部加载',missing:'未加载',unknown:'未能读取'};
  const active=d.state==='active';
  const label=c.refreshNeeded?'等待刷新':c.contextCurrent?(c.inFlight||c.waiting?'仍有新待办':'当前版本已获取'):c.waiting||c.inFlight?'尚未获取':'按需获取';
  const delayed=c.hold?'尚未发送':c.uncertain?'投递结果待核实':c.receipts?'已送达，待模型获取':c.inFlight||c.outstanding?'等待原生回执':c.waiting?
     (c.activity==='busy'?'本轮静默合并':c.activity==='unknown'?'未发送，待核实':'等待合并投递'):'无待办';
  if(side==='codex'){
    if(hook.state==='review'||hook.state==='disabled')notes.push('在 Codex 桌面端「设置 → 钩子 → 双向协作」审阅或启用。仅终端版使用 /hooks。');
    if(['missing','partial','unknown'].includes(hook.state))notes.push('请打开原项目，检查 Codex 中的插件与钩子是否已加载。');
    if(d.codex.differentRoot)notes.push('聊天目录与协作目录不同。请核对范围，插件不会修改项目。');
    if(d.codex.thread==='unknown')notes.push('原生线程接口未确认，日志仅作同步依据。');
  }else{
    if(!d.relay.ready)notes.push((d.relay.version?'当前通道 v'+d.relay.version+'。':'')+'请在 Antigravity 重新加载本插件，检查协作中心能否打开。');
    if(c.probe==='mismatch')notes.push('宿主返回了其他聊天，请核对原生编号。');
  }
  if(!log.verified||log.verified<log.found||c.syncWarning)notes.push('部分记录暂不可读，请在原客户端打开这个聊天后重新检测。');
  if(c.prior)notes.push('曾提交的旧提醒已失效。若原生队列仍显示，可忽略。');
  if(active&&(c.uncertain||c.hold)&&c.issue)notes.push(c.issue);
  if(active&&c.uncertain)notes.push('若原聊天已处理，请勿重投。也可在原聊天直接要求读取当前共享待办。');
  if(active&&c.refreshNeeded)notes.push('长回合还在使用旧版上下文。请在原聊天读取当前待办和检查点，旧授权不能写入。');
  if(active&&c.route?.status&&c.route.status!=='verified'&&!c.hold)notes.push(c.route.detail);
  if(active&&c.waiting&&c.activity==='unknown')notes.push(c.needsIdle?
    '已静默查询 3 次。确认空闲后可投递一次，无需向聊天发送问候。':'正在静默核对忙闲状态。');
  if(active&&!d.link?.[side])notes.push('尚未收到该端插件的心跳。请确认客户端已加载新版插件。');
  return '<section class="check-side"><header>'+avatar(side)+'<div><strong>'+names[side]+'</strong><small>'+esc(c.short)+'</small></div><span class="check-activity">'+
    (active?connectionLabel[c.activity]:'已暂停')+'</span></header>'+
    (side==='codex'?line('钩子',hooks[hook.state]+(hook.count?' · '+hook.enabled+'/'+hook.count:''),hook.state!=='trusted'):
    line('消息通道',d.relay.ready?'已连接':d.relay.online?'待就绪':'未连接',!d.relay.ready))+
    (active&&side==='agy'&&c.route?.status?line('目标聊天',c.route.status==='verified'?'已核对 · '+dt(c.route.at):'未核实',c.route.status!=='verified'):'')+
    line('日志核验',(log.verified||0)+' / '+(log.found||0)+' 份',!log.verified||log.verified<log.found)+
    line('最近钩子',dt(c.hook))+
    line('模型上下文',active?label:'暂停获取',active&&!c.contextCurrent&&!!(c.waiting||c.inFlight))+
    (c.contextAt&&c.contextCurrent?line('最近获取',dt(c.contextAt)):'')+
    line('投递',delayed+(c.waiting?' · '+c.waiting+' 条待发':''),!!c.uncertain||!!c.waiting&&c.activity==='unknown')+
    notes.map(x=>'<p class="check-note">'+esc(x)+'</p>').join('')+
    (c.manual?btn('confirmOnce','核对待办 #'+c.manual.seq,side,'link'):'')+
    (d.canRepair&&d.room===rid&&c.pendingNotice&&c.activity==='idle'&&(!c.route?.status||c.route.status==='verified')?
      btn('redeliver',c.hold?'核对并投递':'核对后重新投递',c.pendingNotice,'quiet'):'')+'</section>';
}
function pairReportBody(d,expanded){
  const [tone,title,why]=pairingHeadline(d);
  const added=Object.values(d.repairResult||{}).reduce((n,r)=>n+r.added,0);
  const pending=Object.values(d.repairResult||{}).some(r=>r.pending);
  const result=d.repairResult?'<p class="check-result" role="status">'+(pending?'部分日志仍待核对。':'已重新核对本地同步。')+
    (added?'补入 '+added+' 条可见记录。':'')+'没有发送测试消息。</p>':
    d.allowed?'<p class="check-result" role="status">已允许 '+names[d.allowed]+' 在 30 秒内尝试投递一次。实际状态以回执为准。</p>':'';
  const active=d.state==='active'&&d.bound&&!d.conflict;
  const peers=Object.values(d.channels);
  const recent=d.link?.confirmedAt;
  const detailOpen=expanded??(tone==='warn'||peers.some(c=>c.uncertain||c.needsIdle));
  const headline='<div class="check-name">'+esc(d.name)+' · '+dt(d.at)+'</div>'+
    '<section class="check-banner '+tone+'"><div class="link-row"><strong>'+(d.bound&&!d.conflict&&active?glyph('tick'):'')+esc(title)+'</strong>'+
    (active?'<div class="signal-list">'+signalPills(d.link,d.relay,true)+'</div>':'')+'</div>'+
    (why?'<p>'+esc(why)+'</p>':'')+
    (active?'<div class="last-link">'+(recent?'上次双端插件确认　'+dt(recent):'静默检测 · 不调用模型')+'</div>':'')+'</section>';
  const details=d.bound?'<details class="pair-details" '+(detailOpen?'open':'')+'><summary>连接与投递详情</summary>'+
    '<div class="check-grid">'+pairSide(d,'codex')+pairSide(d,'agy')+'</div>'+
    '<p class="hint">插件在线表示两端核对了同一配对。模型获取上下文后，才会更新获取时间。</p></details>':'';
  return headline+result+details+
    (d.canRepair?'<p class="hint check-footnote">修复会核对目标聊天、连接和本地同步。不会重发消息或改变已读位置。</p>':'')+
    '<div class="check-actions">'+btn('pairCheck','重新检测',d.room)+(d.canRepair?btn('pairRepair','一键修复',d.room,'primary'):'')+btn('close','关闭')+'</div>';
}
function showPairReport(d){
  pairReport=d;
  dialog('检测配对',pairReportBody(d));
  $('dialog').classList.add('connection-check');
}
let linkQuery=false;
async function refreshLink(){
  if(linkQuery||document.hidden||busy)return;
  const modal=$('dialog').open;
  const activeReport=modal&&$('dialog').classList.contains('connection-check')&&pairReport?.state==='active';
  if(!activeReport&&(modal||!room||room.state!=='active'||tab==='settings'))return;
  const target=activeReport?pairReport.room:rid,stamp=pairRun;
  if(!target)return;
  linkQuery=true;
  try{
    const data=await api('pairLink',{room:target});
    if(data.room!==target||stamp!==pairRun)return;
    if(target===rid&&room&&room.epoch===data.epoch&&room.state===data.state){
      room.connection=data;
      room.relay={...room.relay,agentapi:data.relay.ready};
      drawConnection();
      if(tab==='overview'||tab==='chat')updateEndpointBadges();
    }
    if(!activeReport||!$('dialog').open||!$('dialog').classList.contains('connection-check')||pairReport?.room!==target)return;
    if(pairReport.epoch!==data.epoch||data.state!==pairReport.state||data.bound!==pairReport.bound||pairReport.edit!==data.edit){
      pairReport=null;
      dialog('检测配对','<p>当前配对已变化，请重新检测。</p><div class="check-actions">'+btn('pairCheck','重新检测',target)+btn('close','关闭')+'</div>');
      return;
    }
    $('dialogerror').textContent='';
    const before=JSON.stringify([pairReport.channels,pairReport.link,pairReport.relay]);
    for(const s of peerNames){
      const prior=pairReport.channels[s];
      if(!prior)continue;
      const c=data.channels[s];
      if(!prior.logs.verified||!pairReport.canRepair)c.manual=null;
      Object.assign(prior,c);
    }
    Object.assign(pairReport,{link:data.link,relay:data.relay});
    if(Object.values(data.channels).some(c=>c.probe==='mismatch')){
      pairReport.conflict=true;pairReport.canRepair=false;
    }
    if(before===JSON.stringify([pairReport.channels,pairReport.link,pairReport.relay]))return;
    const open=$('dialogbody').querySelector('details')?.open||Object.values(data.channels).some(c=>c.needsIdle);
    const top=$('dialog').scrollTop;
    const focus=document.activeElement?.dataset.do;
    $('dialogbody').innerHTML=pairReportBody(pairReport,open);
    if(focus)$('dialogbody').querySelector('[data-do="'+CSS.escape(focus)+'"]')?.focus({preventScroll:true});
    $('dialog').scrollTop=top;
  }catch{
    // Never report an interrupted observation as a successful one.
    if(stamp===pairRun&&target===rid&&room?.connection?.link){
      room.connection.link={};drawConnection();updateEndpointBadges();
    }
    if(activeReport&&stamp===pairRun&&$('dialog').open&&$('dialog').classList.contains('connection-check')){
      if(pairReport?.room===target){
        pairReport.link={};pairReport.relay={ready:false,online:false};
        $('dialogbody').innerHTML=pairReportBody(pairReport,false);
      }
      $('dialogerror').textContent='连接状态暂不可用，请重新检测。';
    }
  }finally{linkQuery=false}
}
setInterval(refreshLink,6000);

async function checkPair(id,op='pairCheck',extra={}){
  if(!id)return;
  const n=++pairRun,d=pairReport;
  const read=op==='pairCheck';
  if(!read&&(!d||d.room!==id||!d.canRepair))throw new Error('请重新检测当前配对。');
  const a=read?{room:id}:{room:id,epoch:d.epoch,confirm:true,proof:d.proof,...extra};
  pairReport=null;
  dialog('检测配对','<p class="check-loading" role="status">'+(read?'正在核对原生聊天、钩子和投递记录…':op==='pairRepair'?'正在核对历史和连接提示…':'正在核实待办…')+'</p>');
  $('dialog').classList.add('connection-check');
  try{
    const result=await api(op,a);
    if(n!==pairRun||!$('dialog').open||!$('dialog').classList.contains('connection-check'))return;
    showPairReport(result);
    if(rid===id&&!read)await refresh().catch(()=>inform('操作已记录，请刷新面板查看最新状态。'));
  }catch(err){
    if(n!==pairRun||!$('dialog').open||!$('dialog').classList.contains('connection-check'))return;
    dialog('检测配对','<p>'+esc(err.message)+'</p><div class="check-actions">'+btn('pairCheck','重新检测',id)+btn('close','关闭')+'</div>');
  }
}
function confirmOnce(side){
  const d=pairReport,c=d?.channels[side]?.manual;
  if(!c)throw new Error('请重新检测配对。');
  dialog('确认原聊天空闲','<p>仅在你已核实 '+names[side]+' 原聊天空闲时继续。将允许投递已有待办 #'+c.seq+'，其余待办合并获取。这可能启动一个模型回合。</p>'+
    '<p class="hint">仅本次有效，30 秒后过期。若状态变化或已有回执，插件会停止这次尝试。</p>',
    '已确认空闲，投递一次',()=>checkPair(d.room,'pairDeliver',{side,idleConfirmed:true,stamp:c.stamp}));
}

function syncInfo(){
  dialog('同步与投递',room.peers.map(p=>'<section class="sect">'+peerView(p)+
    '<p class="minor">'+esc(p.adapter||'等待读取')+' · '+dt(p.last_sync)+'</p><p class="minor">'+esc(p.problem)+'</p>'+
    (room.native?.[p.side]?.new?'<p class="minor">名称　'+esc(room.native[p.side].requestedTitle)+' · '+
       (room.native[p.side].titleVerified?'已读回核对':room.native[p.side].confirmedByUser?'用户已核对':
          '已请求，宿主未返回标题'+(p.side==='agy'&&room.state==='active'?btn('verifyTitle','我已核对标题','','link'):''))+'</p>':'')+
    (p.side==='codex'&&room.state==='active'?'<div class="minor">'+
      (room.native?.codex?.desktopConfirmed?'已核对桌面项目与聊天归属。':
      (room.native?.codex?.project?'项目目录已核对。':'')+
      (p.root?'若桌面侧栏未显示，按 Ctrl+O 选择此目录，再在聊天菜单中移至该项目。':'')) +
      '<div class="actions">'+btn('openChat','打开 Codex 聊天')+(p.root?btn('copyRoot','复制目录',p.root):'')+(p.root&&room.native?.codex?.new?btn('desktopPanel','检查侧栏关联'):'')+
      (room.native?.codex?.new&&!room.native.codex.desktopConfirmed?btn('confirmDesktop','已在侧栏看到','','link'):'')+'</div></div>':'')+
    '<p class="minor">会话　'+esc(p.session)+'</p><p class="minor">目录　'+esc(folderText(p.root)||'仅会话')+'</p>'+
    '<p class="minor">上下文　'+esc(p.profile.window||'待确认')+' · 推理　'+esc(p.profile.effort||'待确认')+'</p>'+
    '<p class="minor">写入　'+esc(p.profile.write||'待确认')+' · 视觉　'+esc(p.profile.vision??'待确认')+' · 联网　'+esc(p.profile.network??'待确认')+'</p></section>').join('')+
    '<p class="minor">“已取至”表示上下文提取时的同步位置，长历史可在历史页检索。绿色圆点表示近三分钟内收到钩子。</p>'+
    (room.state==='active'?btn('resync','重新核对历史'):'')+
    '<h3>最近投递</h3>'+room.outbox.map(r=>'<div class="card">'+tag(r.displayState||r.state)+(r.taskState?' '+tag(r.taskState):'')+' '+names[r.target]+' · #'+r.seq+'<p>'+esc(r.detail)+'</p><p class="minor">'+dt(r.updated)+'</p>'+
      (room.state==='active'&&r.reason!=='smoke'&&(['uncertain','queued'].includes(r.state)||(r.state==='waiting'&&(r.detail?.includes('等待前一条原生提醒回执')||room.connection?.channels?.[r.target]?.pendingNotice===r.id)))?btn('redeliver','核对后重新投递',r.id):'')+'</div>').join(''));
}
async function showText(seq,offset=0){
  const data=await api('room_search',{seq:Number(seq),versions:true,length:12000,offset});
  const m=data.events[0];if(!m)throw new Error('记录暂时不可用');
  dialog('原文 #'+seq+' · '+(offset+1)+' / '+m.size,'<p class="preserve">'+esc(m.text)+'</p>'+
    (offset?btn('part','上一段',seq+':'+Math.max(0,offset-12000)):'')+
    (m.next?btn('part','下一段',seq+':'+m.next):''));
  $('dialog').scrollTop=0;
}
let oldEntries=[];
function pairNames(p,full=false){
  return '<div class="pair-ids'+(full?' complete':'')+'">'+['agy','codex'].map(side=>
    '<span title="'+esc(p[side])+'">'+names[side]+' <code>'+esc(full?p[side]:p[side].slice(0,8))+'</code></span>').join('<i aria-hidden="true">↔</i>')+'</div>';
}
async function pairInfo(){
  const info=await api('legacyPairs');
  if(!Array.isArray(info.current))throw new Error('请重新加载协作插件后管理配对。');
  return info;
}
async function managePairs(notice=''){
  hideDrawer();
  const info=await pairInfo();
  const active=info.current.slice().sort((a,b)=>Number(b.id===rid)-Number(a.id===rid));
  oldEntries=[...info.pairs.filter(p=>!p.bound),...info.pairs.filter(p=>p.bound)];
  const pane=(name,count)=>'<h3 class="pair-title">'+name+' <span>'+count+'</span></h3>';
  const live=active.map(p=>'<section class="pair-row active-pair"><div class="pair-leading"><div class="pair-titleline"><strong>'+
      esc(p.name)+'</strong><span class="pair-state '+(p.state==='active'?'paired':'idle')+'">'+
      (p.state==='active'?'已配对':'已暂停')+'</span></div>'+pairNames(p)+'</div><div class="actions">'+
      (p.id===rid?'':btn('openPaired','打开',p.id,'link'))+btn('pairCheck','检测配对',p.id,'link')+btn('editRoom','编辑',p.id,'link')+btn('unbind','取消配对',p.id,'quiet unlink')+'</div></section>').join('');
  const legacyRow=(p,i)=>{
    const state=p.bound?'新版已配对':({occupied:'聊天已在其他配对中',legacy:'未导入',unbound:'已取消配对',archived:'已归档'})[p.state]||'未导入';
    const name=active.find(row=>row.id===p.bound)?.name||p.name||'旧版记录 '+(i+1);
    const controls=(p.state==='archived'?btn('openPaired','查看归档',p.prior):
      p.state==='occupied'||p.bound?'':btn('importPair',p.state==='unbound'?'重新配对':'导入',i,'quiet'))+
      btn('deleteOldPair','删除旧记录',i,'remove-legacy');
    return '<section class="pair-row"><div class="pair-leading"><div class="pair-titleline"><strong>'+esc(name)+
      '</strong><span class="pair-state">'+state+'</span></div>'+pairNames(p)+'</div><div class="actions">'+controls+'</div></section>';
  };
  const availableOld=oldEntries.map((p,i)=>p.bound?'':legacyRow(p,i)).join('');
  const imported=oldEntries.map((p,i)=>p.bound?legacyRow(p,i):'').join('');
  const previous=availableOld+(imported?'<details class="paired-records"><summary>已在新版配对的旧记录（'+oldEntries.filter(p=>p.bound).length+'）</summary>'+imported+'</details>':'');
  dialog('管理配对',(notice?'<p class="pair-success" role="status">'+esc(notice)+'</p>':'')+
    pane('当前配对',active.length)+(live||'<p class="pairs-empty">还没有已配对的会话。可新建配对或导入旧记录。</p>')+
    (previous?pane('旧版记录',oldEntries.length)+'<p class="hint">来自 v3。删除旧记录不会取消新版配对，也不会删除原生聊天。</p>'+previous:'')+
    (info.warning?'<p class="warning">'+esc(info.warning)+'</p>':'')+
    '<div class="pair-footer">'+btn('pair','＋ 新建配对','','primary')+btn('close','关闭列表')+'</div>');
  $('dialog').classList.add('pair-manager');
}
function removeOldPair(index){
  const entry=oldEntries[Number(index)];
  if(!entry?.stamp)throw new Error('请重新打开管理配对，核对最新记录。');
  const selected={agy:entry.agy,codex:entry.codex,stamp:entry.stamp};
  dialog('删除这条旧版记录？','<div class="unpair-target"><strong>v3 配对记录</strong>'+pairNames(entry,true)+'</div>'+
    '<p>只从 v3 配对列表移除这一条。'+(entry.bound?'当前新版配对继续生效。':'')+'</p>'+
    '<p>共享历史、任务回执、两端原生聊天和项目文件都会保留。</p>'+
    '<p class="hint">删除后不能从列表还原，仍可使用聊天链接重新配对。</p>',
    '确认删除旧记录',async()=>{
      await api('removeLegacyPair',{...selected,confirm:true});
      await managePairs('已删除所选的 v3 配对记录。');
    });
  $('ok').classList.add('destructive');
  const stay=$('dialogactions').querySelector('[data-do="close"]');
  stay.textContent='保留记录';stay.focus();
}
async function confirmUnpair(id,fromManager=false){
  const selected=(await pairInfo()).current.find(p=>p.id===id);
  if(!selected){
    await loadSpaces();
    if(fromManager)return managePairs('该配对已变更。请查看最新状态。');
    if(id===rid)await reloadSpacesAfter(id);
    return inform('该会话已不在当前配对中。');
  }
  const frozen={...address(selected),codex:selected.codex,agy:selected.agy};
  dialog('取消这组配对？','<div class="unpair-target"><strong>'+esc(selected.name)+'</strong>'+pairNames(selected,true)+'</div>'+
    '<p>停止两端同步和后续派单，撤销待处理通知与协作写入权限。</p>'+
    '<p>保留共享历史、任务、文件版本和两端原生聊天。需要暂时停止时可用「暂停」。</p>'+
    '<p class="hint">已在客户端启动的操作可能仍在进行。</p>',
    '确认取消配对',async()=>{
      await api('spaceChange',{...frozen,action:'unbind',confirm:true});
      await reloadSpacesAfter(id);
      if(fromManager)await managePairs('已取消配对，共享历史已保留。');
      else{$('dialog').close();inform('已取消配对，共享历史已保留。')}
    });
  const stay=$('dialogactions').querySelector('[data-do="close"]');
  stay.textContent='保留配对';
  stay.focus();
}

async function action(op,key){
  if(op==='pairCheck'||op==='pairRepair')return checkPair(key||rid,op);
  if(op==='confirmOnce')return confirmOnce(key);
  if(op==='editRoom')return editRoom(key||rid);
  if(op==='oldPairs')return managePairs();
  if(op==='deleteOldPair')return removeOldPair(key);
  if(op==='openPaired')return list(key);
  if(op==='importPair'){
    const selected=oldEntries[Number(key)];
    if(!selected||!['legacy','unbound'].includes(selected.state))throw new Error('请刷新配对列表。');
    return createDialog(selected.state==='unbound'?{agy:selected.agy,codex:selected.codex}:selected);
  }
  if(op==='roots')return editRoom(rid);
  if(op==='refresh'&&tab==='settings')return settingsPage();
  if(op==='group')return settingsPage(key);
  if(op==='backupSettings'){
    const b=sysInfo.backup;
    dialog('备份设置',folderBox('备份位置','target','选择独立的本地文件夹',true)+
      '<label>保留快照数（1–30）<input type="number" required min="1" max="30" step="1" name="keep" value="'+b.keep+'"></label>'+
      '<p class="hint">更改位置会迁移现有快照并校验，成功后移除旧位置的插件备份。共享会话目录保持不变。减少份数后可手动清理，或等下一次升级成功。</p>',
      '保存设置',async a=>{
        $('ok').textContent='正在校验…';
        const result=await api('backupConfigure',{target:a.target.trim(),keep:Number(a.keep),confirm:true,proof:b.proof});
        await settingsPage('storage');
        if(result.warning)dialog('备份位置已更改','<p>'+esc(result.warning)+'</p>');
      });
    $('dialogform').elements.target.value=folderText(b.path);
    syncPathControls();
    return;
  }
  if(op==='backupClean'){
    const b=sysInfo.backup;
    dialog('清理过期快照','<p>将清理 '+b.remove+' 份过期快照，预计释放 '+bytes(b.reclaim)+'。</p><p class="hint">仅移除不再使用的备份数据。保留当前回滚快照、原生聊天、项目文件及共享会话。</p>','确认清理',async()=>{
      $('ok').textContent='正在校验…';
      const result=await api('backupClean',{confirm:true,proof:b.proof});
      await settingsPage('storage');
      dialog('清理完成','<p>已清理 '+result.removed+' 份快照，释放 '+bytes(result.freed)+'。</p>');
    });
    return;
  }
  if(op==='location'||op==='localDir'){
    const store=op==='location';
    dialog(store?'迁移共享会话':'本地发布目录',folderBox(store?'新文件夹':'可信发布目录','target',store?'选择新建或空文件夹':'清空可关闭本地更新',store)+'<p class="hint">'+(store?'服务将暂时停止写入。复制并验证后切换，原目录完整保留。':'只从你信任的来源安装更新。校验文件可检查完整性，不能证明作者身份。')+'</p>',
      store?'核对迁移':'保存',async a=>{
        if(!store){await setPrefs({localDir:a.target.trim()});return}
        const preview=await api('storagePreview',a);
        dialog('确认迁移','<p>当前　'+esc(folderText(preview.data))+'</p><p>迁移至　'+esc(folderText(preview.target))+'</p><p class="hint">'+preview.rooms+' 个空间，约 '+bytes(preview.bytes)+'。完成前请勿退出。</p>','迁移并校验',async()=>{
          $('ok').textContent='迁移中…';
          const result=await api('storageApply',{source:preview.data,target:preview.target,confirm:true});
          lib.data=result.data;await settingsPage('storage');
          dialog('迁移完成','<p>已切换到 '+esc(folderText(result.data))+'</p><p class="hint">已校验 '+result.files+' 个文件，原目录保留。</p>');
        });
      });
    if(!store)$('dialogform').elements.target.value=folderText(updateInfo.localDir);
    syncPathControls();
    return;
  }
  if(op==='checkUpdate'){
    inform('正在核对 GitHub 发布与本地安装包…');
    const result=await api('updateCheck');
    if(tab==='settings')await settingsPage('updates');
    return inform(result.message);
  }
  if(op==='applyUpdate'){
    const c=updateInfo.candidate;
    return dialog('更新到 '+c.version,'<p>来源　'+esc(c.source==='local'?folderText(updateInfo.localDir):updateInfo.repo)+'</p><p class="minor">SHA-256　'+esc(c.sha)+'</p><p>将备份并更新两个插件。完成后请重新加载插件，并按宿主提示核对钩子变更。</p>','安装更新',async()=>{
      await api('updateApply',{confirm:true,sha:c.sha});
      dialog('已启动更新','<p>更新进程将在本机校验安装包并备份。请稍后重新打开设置查看结果。</p>');
    });
  }
  if(op==='refresh')return rid?refresh():list();
  if(op==='rooms'){await openRail();return}
  if(op==='closeRail'){collapseRail();return}
  if(op==='showArchived'||op==='showLive'){
    archived=op==='showArchived';$('spaceQuery').value='';await openRail();return;
  }
  if(op==='restoreCurrent')return spaceAction('restore',space(rid));
  if(op==='close'){$('dialog').close();return}
  if(op==='choose'){
    const row=space(key);
    if(row?.unread)await changeSpace(row,'unread',{value:false});
    return list(key);
  }
  if(op==='pair')return createDialog();
  if(op==='verifyTitle'){
    const title=room.native?.agy?.requestedTitle;
    return dialog('确认 Antigravity 标题','<p>请在原生聊天列表核对标题和项目。</p><p>'+esc(title)+'</p>',
      '标题和项目都正确',async()=>{await api('confirmTitle',{title,confirm:true});await refresh()});
  }
  if(op==='copyRoot'){
    const directory=folderText(key);
    try{await navigator.clipboard.writeText(directory);$('dialogerror').textContent='目录已复制。'}
    catch{inform('请选中并复制该目录 '+directory)}
    return;
  }
  if(op==='desktopPanel')return desktopPanel();
  if(op==='confirmDesktop'){
    const p=room.peers.find(x=>x.side==='codex');
    return dialog('核对桌面项目','<p>'+esc(folderText(p.root))+'</p><p>'+esc(room.native.codex.requestedTitle)+'</p>',
      '项目内已有此聊天',async()=>{await api('desktopConfirmed',{session:p.session,root:p.root,confirm:true});await refresh()});
  }
  if(op==='openChat'){
    await api('openCodexChat');return;
  }
  if(op==='projectChoice'){
    const [job,placement]=key.split(':');
    return showCreation(job,await api('creationContinue',{key:job,side:'codex',placement,confirm:true}));
  }
  if(op==='openCwd'){
    const result=await api('openCodexWorkspace');
    return inform(result.opened?'已请求打开工作目录，请核对原生项目列表。':'请在 Codex 中添加此工作目录 '+folderText(result.root));
  }
  if(op==='resumeJob')return showCreation(key);
  if(op==='pickRoot'){
    const dest=$('dialogform').elements.namedItem(key);
    const picked=await api('pickFolder');
    if(dest?.isConnected&&picked.path){dest.value=folderText(picked.path);dest.dispatchEvent(new Event('input',{bubbles:true}));}
    return;
  }
  if(op==='dismissJob'){
    return dialog('停止创建','<p>这会清除未完成的配对请求。已建的原生聊天和文件夹会保留。</p>','停止创建',
      async()=>{await api('creationDismiss',{key,confirm:true});await createDialog()});
  }
  if(op==='editJob')return editCreation(key);
  if(op==='auto')return viewTab('auto');
  if(op==='beginAuto'){
    const id=requestId();
    dialog('发起自主协作',area('共同目标','text',$('text').value)+select('本次牵头方','lead',sides)+
      field('验收条件','verification','可选',false)+field('约束与预算','constraints','可选',false)+
      '<p class="hint">输入“先给我方案”或“直接执行”只改变这一次的协商方式。</p>','开始协作',async a=>{
        await api('room_task',{...a,action:'collaborate',requestId:id});$('text').value='';await refresh();await viewTab('auto');
      });
    $('dialogform').elements.namedItem('lead').value=room.lead;return;
  }
  if(op==='code')return dialog('生成一次性配对码',select('聊天来源','side',sides)+field('已有聊天','session','链接或 UUID'),'生成',async a=>{
    const result=await api('offer',a);
    dialog('配对码','<h2>'+esc(result.code)+'</h2><p>十分钟内有效，仅可使用一次。请在配对表单中填入对应来源栏。</p>');
  });
  if(op==='doctor'){
    const d=await api('doctor');
    const status=v=>v?'已就绪':'待连接';
    return dialog('本机诊断',(rid&&['active','paused'].includes(room?.state)?btn('pairCheck','检测当前配对',rid):'')+'<p>Dual Agent　'+esc(d.version)+'</p><p>Python　'+esc(d.python)+'　SQLite　'+esc(d.sqlite)+'</p>'+
      '<div class="card">Codex 插件　'+status(d.codexInstalled)+'<br>Codex 接口　'+status(d.codexCli)+
      '<br>Antigravity 插件　'+esc(d.agyVersion||'未找到')+'<br>Sidecar　'+status(d.sidecarOnline)+
      '<br>消息通道　'+status(d.agentapi)+'</div><p class="minor">'+esc(d.hint)+'</p>');
  }
  if(op==='settings')return dialog('管理共同会话','<h3>'+esc(room.name)+'</h3><p class="minor">本地存储　'+esc(folderText(lib.data))+'</p>'+
    '<div class="card actions">'+btn('syncInfo','同步详情')+btn('export','导出私有归档')+btn('doctor','连接诊断')+'</div>'+
    (['active','paused'].includes(room.state)?btn('unbind','取消配对','','quiet unlink'):''));
  if(op==='export'){
    const ret=await api('export');
    return dialog('已导出 '+ret.count+' 条记录','<p class="preserve">'+esc(folderText(ret.path))+'</p><p class="hint">包含项目私有资料，请勿提交到公开仓库。</p>');
  }
  if(op==='syncInfo')return syncInfo();
  if(op==='resync'){
    $('dialog').close();inform('正在核对两个原生聊天…');await api('sync');await refresh();return syncInfo();
  }
  if(op==='redeliver')return dialog('重新投递','<p>请确认目标聊天已空闲，且原生队列里没有仍待处理的协作提醒。核对后只投递一次。</p>',
    '已核对，重新投递',()=>mutate('redeliver',{notice:key,confirm:true}));
  if(op==='unbind')return confirmUnpair(key||rid,!!key);
  if(op==='pause')return mutate('room_control',{action:room.state==='paused'?'resume':'pause'});
  if(op==='decide')return dialog('新增项目决策',area('记录双方需要遵循的选择与限制','text'),'保存',a=>mutate('room_control',{action:'decision',...a}));
  if(op==='invalidate')return dialog('撤回项目决策','<p>保留记录，恢复上下文时不再引用该决策。</p>','撤回',()=>mutate('room_control',{action:'invalidate',decision:Number(key)}));
  if(op==='newTask'){
    dialog('新建任务',area('目标与交付物','text',$('text').value)+select('牵头方','lead',sides)+select('执行方','owner',sides)+
      field('验收条件','verification','可选，如数据与原表一致',false)+
      field('约束与预算','constraints','可选',false)+check('涉及新开发、方法变化或较高成本','complex'),
      '创建任务',async a=>{
        await mutate('room_task',{...a,complex:!!a.complex,action:'create'});$('text').value='';await viewTab('tasks');
      });
    const f=$('dialogform').elements;f.lead.value=room.lead;f.owner.value=room.lead==='codex'?'agy':'codex';return;
  }
  if(op==='jumpStep'){$('task-'+key)?.scrollIntoView({block:'nearest',behavior:'smooth'});return}
  if(op==='history'||op==='tasks'||op==='chat')return viewTab(op);
  if(op==='related'){$('query').value=historyTask=key;$('source').value='';$('to').value='';$('from').value='';return historyPage()}
  if(op==='focus'){const selected=room.tasks.find(x=>x.id===key);await viewTab(selected&&taskSpec(selected).auto?'auto':'tasks');$('task-'+key)?.scrollIntoView({block:'nearest'});return;}
  if(op==='more'||op==='back')return historyPage(Math.max(0,historyIndex+(op==='more'?1:-1)));
  if(op==='read')return showText(key);
  if(op==='part'){const [seq,off]=key.split(':');return showText(seq,Number(off))}
  if(op==='verify'){
    const d=await api('room_search',{evidence:key});
    return dialog(d.verified?'原件校验通过':'原件不可用或已变更','<p>'+esc(key)+'</p><p class="minor">SHA-256　'+esc(d.hash)+'</p>');
  }
  const t=room.tasks.find(t=>t.id===key);if(!t)return;
  const run=a=>mutate('room_task',{task:t.id,rev:t.rev,action:op,...a});
  if(op==='takeover')return dialog('人工接管','<p>暂停该任务和相关步骤，撤销原写入资格。随时可以交回。</p>','接管任务',run);
  if(op==='retry')return dialog('恢复执行','<p>请核实阻塞已解决或已决定继续返工。</p>','恢复任务',run);
  if(op==='approve')return dialog('批准方案 v'+t.rev,'<p class="preserve">'+esc(t.proposal)+'</p>','批准这一版',run);
  if(op==='cancel')return dialog('取消任务','<p>'+esc(t.text)+'</p>','取消任务',run);
  if(op==='assign'){
    dialog('重新分工',select('新的执行方','owner',sides)+'<p class="hint">旧版本及其写入资格立即失效。</p>','分配',run);
    $('dialogform').elements.namedItem('owner').value=t.owner==='codex'?'agy':'codex';return;
  }
  if(op==='transfer'){
    dialog('转交牵头',select('新的牵头方','lead',sides),'转交',run);
    $('dialogform').elements.namedItem('lead').value=t.lead==='codex'?'agy':'codex';return;
  }
  if(['accept','rework','replan'].includes(op))return dialog(({accept:'验收通过',rework:'要求修改',replan:'重新协商'})[op],
    area('意见或变更说明','text',op==='accept'?'验收通过':''),'确认',run);
}
document.addEventListener('click',async e=>{
  const b=e.target.closest('button');if(!b||busy)return;
  try{
    if(b.dataset.do==='currentMenu'||b.dataset.do==='spaceMenu'){
      openSpaceMenu(b.dataset.key||rid,b);return;
    }
    if(b.dataset.spaceAction){const chosen=menuTarget;closeSpaceMenu();await spaceAction(b.dataset.spaceAction,chosen);return}
    closeSpaceMenu();
    if(b.dataset.tab)await viewTab(b.dataset.tab);
    if(b.dataset.do)await action(b.dataset.do,b.dataset.key);
  }catch(err){inform(err.message)}
});
$('mode').onchange=async e=>{
  try{await mutate('room_control',{action:'mode',mode:e.target.value})}catch(err){inform(err.message);$('mode').value=room.mode}
};
$('searchform').onsubmit=e=>{e.preventDefault();historyPage().catch(e=>inform(e.message))};
$('text').onkeydown=e=>{if(e.key==='Enter'&&(e.ctrlKey||e.metaKey)&&!e.isComposing){e.preventDefault();$('message').requestSubmit()}};
$('message').onsubmit=async e=>{
  e.preventDefault();if(busy||!$('text').value.trim())return;
  busy=true;$('send').disabled=true;
  try{
    const target=rid;
    const text=$('text').value,to=$('target').value;
    const prior=unsure.get(target);
    const same=prior&&prior.epoch===room.epoch&&prior.to===to&&prior.text===text;
    const id=same?prior.id:requestId();
    unsure.set(target,{id,epoch:room.epoch,to,text});
    const result=await mutate('room_send',{text,to,requestId:id});
    unsure.delete(target);
    if(rid!==target)return;
    if($('text').value===text){$('text').value='';drafts.delete(target)}
    if(result.pairReport){
      pairRun++;
      showPairReport(result.pairReport);
      return;
    }
    render(true);
    if(result.spec&&taskSpec(result).auto)await viewTab('auto');
    else if(result.stage==='consult')await viewTab('tasks');
  }catch(err){inform(err.message)}finally{busy=false;$('send').disabled=false}
};
// Local shared-space sidebar. No DOM access outside this plugin's own frame.
let archived=false,menuTarget=null,menuOpener=null,fetchCount=0;
const narrow=window.matchMedia('(max-width: 1020px)');
const paths={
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
const defaultRoom=()=>lib.rooms.find(r=>r.active)?.id||lib.rooms.find(r=>r.state==='unbound')?.id||'';
const address=r=>({room:r.id,epoch:r.epoch,revision:r.revision});
const changeSpace=(r,action,data={})=>api('spaceChange',{...address(r),action,...data});
async function loadSpaces(){
  const seq=++fetchCount;
  const data=await api('list');
  if(seq!==fetchCount)return;
  lib=data;
  if(!lib.spaceMenu){
    $('subtitle').textContent='请在插件管理器中重新加载 Dual Agent';
    throw new Error('界面已更新，服务仍在运行旧版。请重新加载协作插件。');
  }
  $('version').textContent='v'+lib.version;
  $('data').textContent='仅保存在本机';
  drawSpaces();
}
function when(at){
  const d=new Date(at*1000), today=new Date();today.setHours(0,0,0,0);
  if(+d>=+today)return d.toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit',hour12:false});
  if(+d>=+today-86400000)return '昨天';
  return (d.getFullYear()!==today.getFullYear()?d.getFullYear()+'/':'')+(d.getMonth()+1)+'/'+d.getDate();
}
function drawSpaces(){
  if(!lib||menuTarget)return;
  const text=$('spaceQuery').value.trim().toLocaleLowerCase();
  const total=lib.rooms.filter(r=>r.state==='archived').length;
  $('seeArchived').hidden=!total;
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
    const mark=r.unread?'<i class="unread-dot" title="未读"></i>':glyph(r.pinned?'pin':({paused:'pause',unbound:'broken',archived:'archive',deleting:'delete'}[r.state]||'chat'));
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
  await loadSpaces();
  if(!narrow.matches)$('spaceQuery').focus();
}
function hideDrawer(){
  $('rail').classList.remove('open');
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
  if(!available(rid))return choose(defaultRoom());
  if(rid===id){await refresh();if(tab==='settings')await settingsPage()}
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
      if(rid===r.id){await choose(defaultRoom())}else drawSpaces();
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
          if(rid===r.id||!available(rid))await choose(defaultRoom());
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
window.addEventListener('focus',()=>{if(lib&&!menuTarget&&!$('dialog').open)loadSpaces().catch(()=>{})});
setInterval(()=>{if(lib&&!document.hidden&&!menuTarget&&!$('dialog').open)loadSpaces().then(()=>{
  if(rid&&!available(rid))return choose(defaultRoom());
}).catch(()=>{})},15000);

async function boot(){
  if(window.dualEmbed)return list();
  const ticket=new URLSearchParams(location.hash.slice(1)).get('ticket');
  if(ticket){
    history.replaceState(null,'',location.pathname);
    token=(await endpoint('/exchange',{ticket})).session;
    sessionStorage.setItem('dual-panel',token);
  }else if(!window.sidecar&&!sidecarToken)token=sessionStorage.getItem('dual-panel')||'';
  await list();
}



// Pairing uses authenticated panel APIs only. Data paths and native project roots are distinct.
const policies={selected:'按清单交接',local:'各自本地编辑',draft:'仅用修订副本'};
const lines=value=>String(value||'').split(/\r?\n/).map(v=>v.trim()).filter(Boolean);
const taskSpec=t=>JSON.parse(t.spec||'{}');
const stepLabel=t=>({method:'方法与协议',env:'项目环境',run:'运行实验',audit:'核查结果',evidence:'核实证据',methods:'方法与结果',discussion:'引言和讨论',first:'独立调查一',second:'独立调查二',spec:'修改边界',tests:'验收设计',implement:'实施',validate:'验证'})[taskSpec(t).key]||t.text.slice(0,18);
const collaborationModes={auto:'自动判断',always:'始终协商',off:'直接执行'};
// A common chooser keeps project IDs separate from display paths. Selects
// retain native option values for form submission; no OS datalist is shown.
const pathAttrs='spellcheck="false" autocorrect="off" autocapitalize="off" autocomplete="off" dir="ltr"';
const comboAttrs='role="combobox" aria-haspopup="listbox" aria-controls="folderChoices" aria-expanded="false"';
function folderBox(label,key,placeholder='输入或选择项目目录',required=false){
  const choices=key==='agyRoot'?'agyPaths':key==='codexRoot'?'codexPaths':key==='target'?'':'projectPaths';
  return '<div class="rootbox"><div class="path-heading"><label for="folder-'+key+'">'+esc(label)+'</label>'+
    btn('pickRoot','浏览文件夹',key,'link path-browse')+'</div><div class="pathinput">'+
    '<div class="path-control">'+glyph('folder')+'<input class="path-value" id="folder-'+key+'" name="'+key+'" '+pathAttrs+
    (choices?' '+comboAttrs+' aria-autocomplete="list" data-path-list="'+choices+'"':'')+(required?' required':'')+
    ' placeholder="'+esc(placeholder)+'">'+(choices?'<button type="button" class="path-arrow" tabindex="-1" aria-label="展开'+esc(label)+'">'+glyph('down')+'</button>':'')+
    '</div></div></div>';
}
function projectOptions(items,id='projectPaths'){
  const seen=new Set();
  let html='';
  for(const item of items){
    const path=folderText(item.path),unique=folderKey(path);
    if(!unique||seen.has(unique))continue;
    seen.add(unique);
    html+='<option value="'+esc(path)+'" data-path="'+esc(path)+'">'+esc(item.name||path.split('\\').pop())+'</option>';
  }
  return '<select hidden aria-hidden="true" tabindex="-1" id="'+id+'">'+html+'</select>';
}
function projectList(items,side){
  const key=side+'Project',label=names[side]+' 已有项目';
  const counts=new Map();
  for(const p of items)counts.set(folderKey(p.path),1+(counts.get(folderKey(p.path))||0));
  const options=items.map((p,i)=>{
    const path=folderText(p.path),multi=p.folders>1,conflict=counts.get(folderKey(path))>1;
    const info=[multi?'多目录':'',conflict&&p.hasChats?'有聊天':'',conflict?String(p.id).slice(-6):''].filter(Boolean).join(' · ');
    return '<option value="'+i+'" data-path="'+esc(path)+'" data-info="'+esc(info)+'" '+(side==='agy'&&multi?'disabled':'')+'>'+esc(p.name)+'</option>';
  });
  return '<div class="project-picker"><label id="'+key+'Label" for="'+key+'Button">'+label+'</label>'+
    '<select hidden aria-hidden="true" tabindex="-1" name="'+key+'" id="'+key+'Options"><option value="">按目录自动匹配</option>'+options.join('')+'</select>'+
    '<button type="button" class="path-control path-project" id="'+key+'Button" '+comboAttrs+
    ' aria-labelledby="'+key+'Label '+key+'Value" data-path-list="'+key+'Options">'+glyph('folder')+
    '<span class="path-value" id="'+key+'Value"></span><span class="path-detail" hidden></span>'+glyph('down')+'</button></div>';
}
function syncPathControls(){
  for(const field of $('dialogbody').querySelectorAll('input.path-value')){
    field.title=field.value;
    const more=field.nextElementSibling;
    if(more)more.hidden=!$(field.dataset.pathList)?.options.length;
  }
  for(const trigger of $('dialogbody').querySelectorAll('.path-project')){
    const item=$(trigger.dataset.pathList)?.selectedOptions[0];
    if(!item)continue;
    const path=item.dataset.path;
    const value=trigger.querySelector('.path-value'),detail=trigger.querySelector('.path-detail');
    value.textContent=path||item.textContent;
    const alias=path&&item.textContent!==path.split('\\').pop()?item.textContent:'';
    detail.textContent=[alias,item.dataset.info].filter(Boolean).join(' · ');
    detail.hidden=!detail.textContent;
    trigger.title=[item.textContent,path,item.dataset.info].filter(Boolean).join('\n');
  }
}
const folderMenu=document.createElement('div');
folderMenu.id='folderChoices';
folderMenu.setAttribute('role','listbox');
folderMenu.setAttribute('aria-label','可选项目目录');
folderMenu.hidden=true;
$('dialog').append(folderMenu);
let pathOwner=null,activePath=-1;
function closeFolders(){
  if(pathOwner){
    pathOwner.setAttribute('aria-expanded','false');
    pathOwner.removeAttribute('aria-activedescendant');
  }
  folderMenu.hidden=true;
  folderMenu.replaceChildren();
  pathOwner=null;activePath=-1;
}
function markFolder(index){
  if(!pathOwner)return;
  folderMenu.querySelector('.cursor')?.classList.remove('cursor');
  activePath=index;
  const item=folderMenu.children[index];
  if(!item){pathOwner.removeAttribute('aria-activedescendant');return}
  item.classList.add('cursor');
  pathOwner.setAttribute('aria-activedescendant',item.id);
  const y=item.offsetTop, bottom=y+item.offsetHeight;
  if(y<folderMenu.scrollTop)folderMenu.scrollTop=y;
  else if(bottom>folderMenu.scrollTop+folderMenu.clientHeight)folderMenu.scrollTop=bottom-folderMenu.clientHeight;
}
function positionFolders(){
  if(!pathOwner)return;
  if(!pathOwner.isConnected||!pathOwner.getClientRects().length)return closeFolders();
  const anchor=pathOwner.closest('.path-control').getBoundingClientRect(),bounds=$('dialog').getBoundingClientRect();
  if(anchor.bottom<bounds.top||anchor.top>bounds.bottom)return closeFolders();
  const footer=$('dialogactions').getBoundingClientRect();
  const bottomEdge=footer.top>anchor.bottom+135?footer.top:innerHeight;
  const spaceBelow=bottomEdge-anchor.bottom-14,spaceAbove=anchor.top-14;
  const up=spaceBelow<Math.min(folderMenu.scrollHeight+2,294)&&spaceAbove>spaceBelow;
  const width=Math.min(innerWidth-20,Math.max(anchor.width,310));
  const left=Math.max(10,Math.min(anchor.left,innerWidth-10-width));
  Object.assign(folderMenu.style,{width:width+'px',left:left+'px',
    maxHeight:Math.max(76,Math.min(294,up?spaceAbove:spaceBelow))+'px',
    top:up?'auto':(anchor.bottom+5)+'px',bottom:up?(innerHeight-anchor.top+5)+'px':'auto'});
}
function openFolders(owner,filter=false){
  closeFolders();
  const list=$(owner.dataset.pathList);
  if(!list)return;
  const project=owner.matches('button'),query=filter?folderKey(owner.value):'';
  let selected=-1;
  const rows=[];
  for(const option of list.options){
    const path=option.dataset.path,subtitle=option.dataset.info||'',label=option.textContent;
    if(query&&!(folderKey(path).includes(query)||label.toLowerCase().includes(query)))continue;
    const chosen=project?option.selected:sameFolder(path,owner.value);
    if(chosen)selected=rows.length;
    const info=option.disabled?'请单独选择目录':subtitle;
    rows.push('<div role="option" id="folder-option-'+rows.length+'" aria-selected="'+chosen+'" aria-disabled="'+option.disabled+
      '" data-index="'+option.index+'">'+glyph(path?'folder':'match')+'<div><div class="folder-name">'+esc(label)+
      (info?'<small>'+esc(info)+'</small>':'')+'</div>'+(path?'<div class="folder-path" dir="ltr">'+esc(path)+'</div>':'')+
      '</div>'+(chosen?glyph('tick'):'')+'</div>');
  }
  if(!rows.length)return;
  pathOwner=owner;
  folderMenu.innerHTML=rows.join('');
  folderMenu.hidden=false;
  folderMenu.scrollTop=0;
  owner.setAttribute('aria-expanded','true');
  positionFolders();markFolder(filter?-1:selected);
}
function chooseFolder(index){
  const owner=pathOwner,item=folderMenu.children[index];
  if(!owner||!item||item.getAttribute('aria-disabled')==='true')return;
  const list=$(owner.dataset.pathList),opt=list?.options[item.dataset.index];
  if(!opt||opt.disabled)return closeFolders();
  closeFolders();
  owner.focus({preventScroll:true});
  if(owner.matches('button')){
    list.value=opt.value;
    list.dispatchEvent(new Event('change',{bubbles:true}));
  }else{
    owner.value=opt.value;
    owner.dispatchEvent(new Event('input',{bubbles:true}));
    owner.dispatchEvent(new Event('change',{bubbles:true}));
    owner.setSelectionRange(owner.value.length,owner.value.length);
  }
  syncPathControls();
}
folderMenu.addEventListener('mousedown',e=>e.preventDefault());
folderMenu.addEventListener('click',e=>{
  const row=e.target.closest('[role="option"]');
  if(row)chooseFolder(Array.from(folderMenu.children).indexOf(row));
});
$('dialogbody').addEventListener('click',e=>{
  const control=e.target.closest('.path-control');
  const field=control?.matches('[data-path-list]')?control:control?.querySelector('[data-path-list]');
  if(!field)return;
  field.focus({preventScroll:true});
  if(pathOwner===field)closeFolders();
  else openFolders(field);
});
$('dialogbody').addEventListener('input',e=>{
  if(e.target.matches('input[data-path-list]')&&!e.isComposing&&e.isTrusted)openFolders(e.target,true);
});
$('dialog').addEventListener('keydown',e=>{
  if(e.isComposing)return;
  if(pathOwner&&e.key==='Escape'){e.preventDefault();e.stopPropagation();closeFolders();return}
  if(e.key==='Tab'){closeFolders();return}
  const owner=e.target.closest('[data-path-list]');
  if(!owner)return;
  if(e.key==='Enter'&&pathOwner===owner){
    e.preventDefault();
    if(activePath>=0)chooseFolder(activePath);
    else closeFolders();
    return;
  }
  if(!['ArrowUp','ArrowDown'].includes(e.key))return;
  e.preventDefault();
  if(pathOwner!==owner)openFolders(owner);
  const n=folderMenu.children.length;
  const step=e.key==='ArrowDown'?1:-1;
  let i=activePath<0&&step<0?n:activePath;
  for(let a=0;a<n;a++){
    i=(i+step+n)%n;
    if(folderMenu.children[i].getAttribute('aria-disabled')!=='true'){markFolder(i);return}
  }
});
document.addEventListener('pointerdown',e=>{
  if(pathOwner&&!folderMenu.contains(e.target)&&!pathOwner.closest('.path-control')?.contains(e.target))closeFolders();
},true);
$('dialog').addEventListener('focusin',e=>{
  if(pathOwner&&!pathOwner.closest('.path-control')?.contains(e.target)&&!folderMenu.contains(e.target))closeFolders();
});
$('dialog').addEventListener('close',closeFolders);
$('dialog').addEventListener('scroll',positionFolders,{passive:true});
window.addEventListener('resize',positionFolders);
const modelInput=(key,items)=>'<label>'+names[key]+' 模型<input name="'+key+'Model" list="'+key+'Models" placeholder="沿用客户端设置" autocomplete="off"></label>'+
  '<datalist id="'+key+'Models">'+items.map(value=>'<option value="'+esc(value)+'"></option>').join('')+'</datalist>';
const pill=(label,ready)=>'<span class="hoststat '+(ready?'':'pending')+'"><i></i>'+esc(label)+(ready?'':' 待连接')+'</span>';
const grants={chat:'仅聊天',read:'只读',edit:'可编辑'};
const changeChat={keep:'保留当前聊天',existing:'更换为已有聊天',new:'创建新聊天'};
async function editRoom(id){
  hideDrawer();
  const edit=await api('editGet',{room:id});
  return createDialog(null,edit);
}
async function submitEdit(edit,config,key,regenerate){
  const params={room:edit.room,epoch:edit.epoch,stamp:edit.stamp,config,regenerate,requestId:key,confirm:true};
  const view=await api('editPreview',params);
  const save=async values=>{
    const result=await api('editSave',{...params,plan:view.plan,...values});
    if(result.state==='draft'||result.state==='saved'){
      $('dialog').close();
      await reloadSpacesAfter(edit.room);
      inform(result.state==='draft'?'编辑已暂存。'+result.detail+'。':result.detail);
    }else{
      await showCreation(result.key,result);
    }
  };
  if(!view.replace){await save({});return false}
  const line=side=>{
    const v=view.config[side];
    return '<div class="edit-dest">'+avatar(side)+'<div><strong>'+names[side]+' · '+grants[view.config.access[side]]+
      '</strong><small>'+esc(v.new?'新建 '+v.title:v.id)+'</small><small>'+esc(folderText(v.root)||'无文件目录')+'</small></div></div>';
  };
  dialog('如何处理原共享会话？',
    '<p class="hint">新会话只从以下两个原生聊天重新导入可见历史。原共享任务、审批和写入权限不会继承。</p>'+
    '<div class="edit-destinations">'+Object.keys(sides).map(line).join('')+'</div>'+
    '<p class="minor">原共享会话　'+esc(view.old.name)+' · '+view.old.messages+' 条记录 · '+view.old.tasks+' 项任务</p>'+
    '<div class="edit-choice"><label><input type="radio" name="disposition" value="archive" checked><span>归档旧共享会话<small>保留共享历史、任务、决策和文件版本，随时可查。</small></span></label>'+
    '<label><input type="radio" name="disposition" value="delete"><span>永久删除旧共享会话<small>删除旧共享记录及内部版本副本，无法撤销。</small></span></label></div>'+
    '<p class="hint">新配对成功后再处理原记录。两端原生聊天、项目文件和独立备份都会保留。</p>'+
    (view.blocked?'<p class="warning">'+esc(view.blocked)+'。配置将等待生效，原记录数量可能随当前任务更新。</p>':''),
    '确认并重新生成',async a=>{
      await save({disposition:a.disposition,deleteConfirmed:a.disposition==='delete'});
      return false;
    });
  $('dialog').classList.add('creating');
  $('dialogbody').oninput=e=>{
    const del=e.target.value==='delete';
    $('ok').classList.toggle('destructive',del);
    $('ok').textContent=del?'重新生成并永久删除旧记录':'确认并重新生成';
  };
  return false;
}
async function createDialog(seed=null,edit=null){
  const original=edit?.config;
  const prefill=edit?.pending?.config||original;
  let regenerate=false;
  const info=await api('creationOptions');
  const catalog={codex:info.codexProjects||[],agy:info.projects};
  let key=requestId(),lastSubmission='',method=seed?'existing':'new',preview=null;
  const pathLists=()=>projectOptions(catalog.codex,'codexPaths')+projectOptions(catalog.agy,'agyPaths')+
    projectOptions([...catalog.codex,...catalog.agy]);
  const pending=edit?(edit.pending?
    '<div class="unfinished"><span><strong>待应用的编辑</strong><small>'+esc(edit.pending.detail)+'</small></span>'+
    (edit.pending.state==='creating'?btn('resumeJob','查看进度',edit.pending.key):'')+
    '<button type="button" id="cancelEdit" class="link">撤回编辑</button></div>':(edit.blocked?'<p class="hint">'+esc(edit.blocked)+'。涉及权限、目录和配对的改动将先保存为草稿。</p>':'')):
    info.pending.map(job=>'<div class="unfinished"><span><strong>'+esc(job.name)+'</strong><small>'+esc(job.detail)+'</small></span>'+
    btn('resumeJob','查看进度',job.key)+'</div>').join('');
  const sideForm=side=>'<div class="per-side" id="side-'+side+'"><div class="side-name">'+avatar(side)+'<strong>'+names[side]+'</strong></div>'+
      (edit?select('会话选择',side+'Source',changeChat)+'<small id="'+side+'Keep" class="paired-id" title="'+esc(original[side].id)+'">'+esc(edit.titles?.[side]?edit.titles[side]+' · '+original[side].id.slice(0,8):original[side].id)+'</small>':'')+
      '<div id="'+side+'Existing">'+field('已有聊天',side+'Id','原生链接、编号或配对码',false)+'</div>'+
      '<div id="'+side+'Title">'+field('会话名称',side+'Name','新聊天名称',false)+'</div>'+
      '<div id="'+side+'Folder">'+folderBox('项目目录',side+'Root')+'</div>'+
      '<small class="matched-id" id="'+side+'Resolved"></small></div>';
  const tabButton=(key,label)=>'<button type="button" data-method="'+key+'" aria-pressed="false">'+label+'</button>';
  dialog(edit?'编辑共享会话':'新建共享会话',pending+
    '<div class="create-options" '+(edit?'hidden ':'')+'role="group" aria-label="创建方式">'+tabButton('new','创建两个新会话')+tabButton('mixed','一新一已有')+
    tabButton('existing','配对两个已有会话')+'</div>'+
    '<div class="create-health">'+pill('Codex',info.hosts.codex)+pill('Antigravity',info.hosts.agy)+'</div>'+
    '<div class="desk-guide" id="desktopGuide"><div class="guide-copy"><strong>第一步 · 选择 Codex 桌面项目</strong>'+
    '<p class="minor">新项目先在 Codex 按 <kbd>Ctrl</kbd> + <kbd>O</kbd> 添加文件夹，再回来选择。已有项目可直接使用。</p></div>'+
    '<div id="codexPick">'+projectList(catalog.codex,"codex")+'</div>'+
    '<div class="guide-status"><span id="desktopNote" role="status">正在读取项目…</span>'+
    '<button type="button" class="link" id="reloadProjects">刷新项目</button></div></div>'+
    field('共享会话名称','name','例如　论文复现与实验分析')+
    '<div id="mixedOption" hidden>'+select('保留哪端的已有聊天','keep',sides)+'</div>'+
    '<div class="toggles"><label id="sameNameLabel"><input type="checkbox" name="sameName" checked>两端同名</label>'+
    '<label><input name="sameRoot" type="checkbox" checked>共用项目目录</label>'+
    '<label id="chatOnlyLabel" hidden><input name="chatOnly" type="checkbox" checked>只共享聊天，不授权项目文件</label></div>'+
    '<div class="create-grid" id="individual">'+Object.keys(sides).map(sideForm).join('')+'</div>'+
    '<div id="bothFolder">'+folderBox('项目目录','common')+'</div><div id="projectData" hidden>'+pathLists()+'</div>'+
    '<div id="projects"><button type="button" class="link" id="reloadAgy" hidden>刷新项目</button>'+
    '<div id="agyPick">'+projectList(catalog.agy,'agy')+'</div></div>'+
    '<div class="toggles" id="folderPrefs"><label><input name="mkdir" type="checkbox" checked>缺少时创建目录</label>'+
    '<label id="autoRegister"><input name="register" type="checkbox" checked>自动登记 Antigravity 项目</label></div>'+
    '<div class="create-grid" id="accessRow">'+Object.keys(sides).map(s=>select(names[s]+' 协作权限',s+'Access',grants)).join('')+'</div>'+
    '<p class="minor" id="accessHint">仅限制插件协作。原生客户端权限保持不变，外部命令可能不受插件控制。</p>'+
    '<div class="create-grid">'+select('默认牵头方','lead',sides)+select('协商方式','mode',collaborationModes)+'</div>'+
    '<details class="advanced"><summary>高级设置</summary><div id="fileOptions">'+
    select('文件交接策略','handoff',policies)+area('允许跨目录交接的文件 · 每行一个相对路径','deliverables','',false)+
    area('只读区域 · 每行一个相对路径','zones','',false)+
    '<p class="hint">跨目录仅交接清单内的文件。Office 文档使用修订副本。</p></div>'+
    '<div class="create-grid">'+Object.keys(sides).map(s=>'<div id="'+s+'ModelBox">'+modelInput(s,info.models[s])+'</div>').join('')+'</div>'+
    '<div id="openCwdLabel"><label><input type="checkbox" name="openChat" checked>打开新建的 Codex 聊天，首次协作时核对同目录桌面项目</label></div></details>'+
    area('首个任务（可选）','first','',false)+
    '<div class="consent-note" id="creationHint"></div>'+
    '<div id="existingReview" hidden></div>'+
    (edit?'<button type="button" class="link regenerate-room" id="regenerateRoom">重新生成共享会话</button>':'')+
    check('同意在本机归档这两个聊天的可见历史并开启双向协作。','confirm',true),
    '创建并自动配对',async a=>{
      const both=method==='existing',only=!edit&&both&&a.chatOnly;
      const force=regenerate;regenerate=false;
      const config={confirm:!!a.confirm,name:a.name.trim(),mode:a.mode,lead:a.lead,
        first:a.first.trim(),mkdir:!both&&!!a.mkdir,register:!both&&!!a.register,
        handoff:only?'local':a.handoff,deliverables:only?[]:lines(a.deliverables),readonly:only?[]:lines(a.zones)};
      for(const side of Object.keys(sides)){
        const create=edit?a[side+'Source']==='new':method==='new'||(method==='mixed'&&a.keep!==side);
        const path=only?'':folderText((a.sameRoot?a.common:a[side+'Root']||'').trim());
        // A display-only change must not revoke the original grant.
        const root=edit&&!create?savedFolder(path,original[side].root):path;
        const chosen=catalog[side][a[side+'Project']];
        config[side]={new:create,root,title:create?(a.sameName?a.name:a[side+'Name']).trim():'',
          model:create?a[side+'Model'].trim():'',id:create?'':edit&&a[side+'Source']==='keep'?original[side].id:a[side+'Id'].trim(),
          suggested:!!root&&Object.keys(sides).some(s=>catalog[s].some(p=>sameFolder(p.path,root))),
          register:side==='codex'&&create,placement:'desktop',
          openChat:side==='codex'&&create&&!!a.openChat,
          project:(side==='agy'||create)&&chosen&&sameFolder(chosen.path,root)?chosen.id:''};
        if(side==='codex'&&create&&!config[side].project&&catalog.codex.filter(p=>sameFolder(p.path,root)).length>1)
          throw new Error('这个文件夹对应多个项目，请选择一个 Codex 项目。');
      }
      config.access=Object.fromEntries(Object.keys(sides).map(s=>[s,only?'chat':a[s+'Access']]));
      for(const s of Object.keys(sides)){
        if(config.access[s]!=='chat'&&!config[s].root)throw new Error(names[s]+' 需要项目目录，或将权限改为仅聊天。');
      }
      const signature=JSON.stringify([config,force]);
      if(lastSubmission&&signature!==lastSubmission)key=requestId();
      lastSubmission=signature;
      if(edit)return submitEdit(edit,config,key,force);
      if(both){
        const raw=Object.fromEntries(Object.keys(sides).map(s=>[s,config[s].id]));
        const ids=await api('preview',raw);
        if(!preview||preview.signature!==signature||Object.keys(ids).some(s=>preview.ids[s]!==ids[s])){
          preview={signature,ids};
          for(const s of Object.keys(sides))$(s+'Resolved').textContent=ids[s];
          $('existingReview').hidden=false;
          $('existingReview').innerHTML='<strong>核对配对范围</strong>'+Object.keys(sides).map(s=>
            '<div>'+names[s]+' · '+esc(ids[s])+'<br>'+esc(folderText(config[s].root)||'只共享聊天')+'</div>').join('')+
            '<div>只读区域 · '+esc(config.readonly.map(fileText).join('、')||'未另设')+'</div>';
          $('ok').textContent='确认并配对';$('existingReview').scrollIntoView({block:'nearest'});
          return false;
        }
        const paired=await api('pair',{...raw,confirm:true,name:config.name,mode:config.mode,lead:config.lead,
          codexRoot:config.codex.root,agyRoot:config.agy.root,readonly:config.readonly,
          handoff:config.handoff,deliverables:config.deliverables,access:config.access,strictFiles:true});
        await list(paired.id);
        if(config.first){
          try{
            await api('firstTask',{room:paired.id,epoch:paired.epoch,text:config.first,lead:config.lead,requestId:key});
            await refresh();await viewTab('auto');
          }catch{inform('已配对，未确认首个任务是否启动。请在自主协作中核对。')}
        }
        return;
      }
      const result=await api('creationStart',{...config,requestId:key});
      await showCreation(result.key,result);
    });
  $('dialog').classList.add('creating');
  const form=$('dialogform'), f=k=>form.elements.namedItem(k);
  f('common').value=folderText(info.recent.codex);
  for(const side of Object.keys(sides))f(side+'Root').value=folderText(info.recent[side]);
  f('name').maxLength=64;f('first').maxLength=20000;
  f('first').placeholder='留空后两端待命。也可以直接写下共同目标和验收要求。';
  if(seed){
    f('name').value=seed.name||'';f('sameRoot').checked=false;
    f('chatOnly').checked=!(seed.agyRoot||seed.codexRoot);
    for(const side of Object.keys(sides)){
      f(side+'Id').value=seed[side]||'';f(side+'Root').value=folderText(seed[side+'Root']);
    }
    f('zones').value=(seed.readonly||[]).map(fileText).join('\n');
  }
  if(edit){
    const pending=edit.pending;
    $('dialog').classList.add('edit-view');
    $('dialogactions').prepend($('regenerateRoom'));
    for(const s of Object.keys(sides))$('side-'+s).append(f(s+'Access').parentElement);
    f('name').value=prefill.name; f('lead').value=prefill.lead; f('mode').value=prefill.mode;
    f('sameRoot').checked=sameFolder(prefill.codex.root,prefill.agy.root);
    f('common').value=folderText(prefill.codex.root||prefill.agy.root);
    f('chatOnly').checked=false; f('sameName').checked=true;
    f('handoff').value=prefill.handoff;f('zones').value=prefill.readonly.map(fileText).join('\n');
    f('deliverables').value=prefill.deliverables.map(fileText).join('\n');
    f('first').parentElement.hidden=true; f('confirm').required=false;f('confirm').parentElement.hidden=true;
    f('openChat').checked=false;
    if(pending){
      f('mkdir').checked=!!prefill.mkdir;f('register').checked=!!prefill.register;
    }
    for(const s of Object.keys(sides)){
      const v=prefill[s];
      f(s+'Id').value=v.id||''; f(s+'Root').value=folderText(v.root);
      f(s+'Name').value=v.title||'';f(s+'Model').value=v.model||'';
      if(v.title&&v.title!==prefill.name)f('sameName').checked=false;
      f(s+'Access').value=prefill.access[s];
      f(s+'Source').value=v.new?'new':v.id===original[s].id?'keep':'existing';
      f(s+'Source').onchange=()=>{
        if(f(s+'Source').value==='existing'&&f(s+'Id').value===original[s].id)f(s+'Id').value='';
        if(f(s+'Source').value==='new'&&!f(s+'Root').value)f(s+'Root').value=f('common').value;
        invalidate();renderForm();
      };
    }
    $('regenerateRoom').onclick=()=>{
      if(busy)return;
      regenerate=true;
      if(!form.reportValidity()){regenerate=false;return}
      form.requestSubmit();
    };
    if(pending){
      $('cancelEdit').onclick=async()=>{
        if(busy)return;
        busy=true;
        try{
          await api('editCancel',{room:edit.room,epoch:edit.epoch,stamp:edit.stamp,confirm:true});
          $('dialog').close();await reloadSpacesAfter(edit.room); inform('编辑草稿已撤回，原配对保留。');
        }catch(err){inform(err.message)}finally{busy=false}
      };
    }
  }else{
    for(const s of Object.keys(sides))f(s+'Access').value='edit';
  }
  function setSubmitLabel(){
    if(edit){
      const replace=Object.keys(sides).some(s=>f(s+'Source').value!=='keep');
      $('ok').textContent=replace?'核对新配对':edit.blocked?'保存修改或草稿':'保存修改';
      return;
    }
    const wantsCodex=method==='new'||(method==='mixed'&&f('keep').value!=='codex');
    const missing=wantsCodex&&!catalog.codex[f('codexProject').value];
    $('ok').textContent=method==='existing'?'核对配对':missing?'继续核对项目':'创建并自动配对';
    f('confirm').parentElement.lastChild.textContent=missing?'同意登记完成后自动创建并配对，在本机归档可见历史。':'同意在本机归档这两个聊天的可见历史并开启双向协作。';
  }
  const invalidate=()=>{
    if(preview){
      preview=null;
      $('existingReview').hidden=true;
      for(const s of Object.keys(sides))$(s+'Resolved').textContent='';
    }
    setSubmitLabel();
    $('dialogerror').textContent='';
  };
  const renderForm=()=>{
    if(edit){
      const creates=Object.keys(sides).filter(s=>f(s+'Source').value==='new');
      method=['existing','mixed','new'][creates.length];
      if(creates.length===1)f('keep').value=creates[0]==='agy'?'codex':'agy';
    }
    const mixed=method==='mixed', both=method==='existing',only=!edit&&both&&f('chatOnly').checked;
    $('accessRow').hidden=only||!!edit;$('accessHint').hidden=only;
    const shared=f('sameRoot').checked,same=f('sameName').checked;
    const wantsCodex=!both&&(!mixed||f('keep').value!=='codex');
    const codexHost=wantsCodex?$('desktopGuide'):$('projects');
    if($('codexPick').parentElement!==codexHost){
      closeFolders();
      codexHost.insertBefore($('codexPick'),wantsCodex?$('desktopNote').parentElement:$('agyPick'));
    }
    $('desktopGuide').hidden=!wantsCodex;$('openCwdLabel').hidden=!!edit||!wantsCodex;
    $('reloadAgy').hidden=wantsCodex||only;
    $('autoRegister').hidden=mixed&&f('keep').value==='agy';
    $('folderPrefs').hidden=both;
    $('mixedOption').hidden=!!edit||!mixed;$('sameNameLabel').hidden=both;
    $('chatOnlyLabel').hidden=!!edit||!both;f('sameRoot').parentElement.hidden=only;
    f('sameName').parentElement.lastChild.textContent=mixed?'新聊天沿用共享名称':'两端同名';
    $('individual').hidden=!edit&&shared&&same&&method==='new';
    $('bothFolder').hidden=!shared||only;f('common').required=shared&&!only;
    $('projects').hidden=only;$('fileOptions').hidden=only;
    $('fileOptions').closest('details').hidden=only;
    $('creationHint').textContent=edit?'选择项目只会回填工作目录。更换聊天或重新生成时，可选择归档或删除旧共享记录。':(both?'已有聊天保留原名。核对编号后再配对。':
      '每个新聊天会收到一条待命消息，验证配对后再启动任务。')+'共享历史保存在 '+folderText(lib.data)+'。';
    for(const side of Object.keys(sides)){
      const existing=both||(mixed&&f('keep').value===side), showTitle=!existing&&!same;
      $('side-'+side).hidden=!edit&&!existing&&!showTitle&&shared;
      const keep=!!edit&&f(side+'Source').value==='keep';
      if(edit)$(side+'Keep').hidden=!keep;
      $(side+'Title').hidden=!showTitle;f(side+'Name').required=showTitle;
      $(side+'Existing').hidden=!existing||keep;f(side+'Id').required=existing&&!keep;
      $(side+'Folder').hidden=shared||only;f(side+'Root').required=!shared&&!existing&&!only;
      $(side+'ModelBox').hidden=existing;
      if(!shared&&!only&&!f(side+'Root').value&&!seed&&!edit)f(side+'Root').value=f('common').value;
      if(showTitle&&!f(side+'Name').value)f(side+'Name').value=f('name').value;
      const path=shared?f('common').value:f(side+'Root').value;
      const selector=f(side+'Project');
      if(!sameFolder(catalog[side][selector.value]?.path,path)){
        const matching=catalog[side].filter(p=>sameFolder(p.path,path)&&(side==='codex'||p.folders===1));
        const index=matching.length===1?catalog[side].indexOf(matching[0]):-1;
        selector.value=index===-1?'':String(index);
      }
    }
    if(wantsCodex){
      const path=f(shared?'common':'codexRoot').value.trim();
      const active=catalog.codex[f('codexProject').value];
      const count=catalog.codex.filter(p=>sameFolder(p.path,path)).length;
      $('desktopNote').textContent=active?'已匹配 · '+folderText(active.path):info.supportsProjects===false?'列表暂不可用，提交后仍会核对，不会跳过。':
        !path?'请选择项目，或在下方输入新目录。':count>1?'同目录存在多个项目，请在上方选择。':
        '目录待登记。继续后先核对项目，两端聊天暂不创建。';
      $('desktopGuide').classList.toggle('matched',!!active);
    }
    syncPathControls();setSubmitLabel();
    $('dialogbody').querySelectorAll('[data-method]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.method===method)));
  };
  for(const b of $('dialogbody').querySelectorAll('[data-method]'))b.onclick=()=>{
    if(method===b.dataset.method||busy)return;
    closeFolders();method=b.dataset.method;$('projectData').innerHTML=pathLists();f('confirm').checked=false;invalidate();renderForm();
  };
  const body=$('dialogbody');
  body.oninput=()=>{if(!busy)invalidate()};
  for(const k of ['keep','sameRoot','sameName','chatOnly'])f(k).onchange=renderForm;
  f('sameRoot').onchange=()=>{
    if(f('sameRoot').checked)f('common').value=f('codexRoot').value||f('agyRoot').value||f('common').value;
    else for(const s of Object.keys(sides))if(!f(s+'Root').value)f(s+'Root').value=f('common').value;
    renderForm();
  };
  for(const k of ['common','agyRoot','codexRoot'])f(k).oninput=renderForm;
  function wire(side){
    f(side+'Project').onchange=()=>{
      const project=catalog[side][f(side+'Project').value];
      if(project)f(f('sameRoot').checked?'common':side+'Root').value=folderText(project.path);
      invalidate();renderForm();
    };
  }
  wire('agy');wire('codex');renderForm();
  f('name').focus();
  const anchor=$('codexPick'),refresh=$('reloadProjects'),refreshAgy=$('reloadAgy');
  let checkedAt=Date.now();
  const current=()=>anchor.isConnected&&$('dialog').open;
  async function reload(){
    if(!current()||busy||refresh.disabled)return;
    refresh.disabled=refreshAgy.disabled=true;
    $('desktopNote').textContent='正在核对目录…';
    try{
      const data=await api('creationOptions');
      if(!current()||busy)return;
      const next={codex:data.codexProjects||[],agy:data.projects||[]};
      const selected={};
      for(const side of Object.keys(sides)){
        selected[side]=catalog[side][f(side+'Project').value];
      }
      const removed=[];
      for(const [key,side] of [['common','codex'],['codexRoot','codex'],['agyRoot','agy']]){
        const input=f(key),value=input.value.trim();
        if(!value)continue;
        const sources=key==='common'&&method==='existing'?Object.keys(sides):[side];
        const offered=items=>sources.some(s=>items[s].some(p=>sameFolder(p.path,value)));
        if(offered(catalog)&&!offered(next)){
          input.value='';
          if(key==='common'||!f('sameRoot').checked)removed.push(key);
        }
      }
      closeFolders();Object.assign(info,data);
      for(const side of Object.keys(sides)){
        catalog[side]=next[side];
        const old=selected[side];
        $(side+'Pick').innerHTML=projectList(catalog[side],side);
        const chosen=old?catalog[side].findIndex(p=>p.id===old.id&&sameFolder(p.path,old.path)):-1;
        if(old&&chosen<0&&!removed.length)removed.push(side);
        f(side+'Project').value=chosen<0?'':String(chosen);
        wire(side);
      }
      $('projectData').innerHTML=pathLists();
      if(removed.length){
        f('confirm').checked=false;invalidate();
        inform('此前选择的项目已移除或暂时不可用，请重新选择。');
      }
      renderForm();
    }catch{
      if(!current())return;
      closeFolders();
      for(const side of Object.keys(sides)){
        catalog[side]=[];$(side+'Pick').innerHTML=projectList([],side);wire(side);
      }
      $('projectData').innerHTML=pathLists();
      info.supportsProjects=false;f('confirm').checked=false;invalidate();renderForm();
      inform('暂时无法核对目录，请刷新项目。');
    }finally{
      checkedAt=Date.now();
      refresh.disabled=refreshAgy.disabled=false;
    }
  }
  const onReturn=()=>{if(!document.hidden&&Date.now()-checkedAt>1200)reload()};
  refresh.onclick=refreshAgy.onclick=reload;
  window.addEventListener('focus',onReturn);
  document.addEventListener('visibilitychange',onReturn);
  releaseProjectListeners=()=>{
    window.removeEventListener('focus',onReturn);
    document.removeEventListener('visibilitychange',onReturn);
    releaseProjectListeners=()=>{};
  };
}
async function desktopPanel(){
  const frozen={room:rid,epoch:room.epoch};
  const status=await api('desktopStatus',frozen);
  if(rid!==frozen.room||room.epoch!==frozen.epoch)return;
  const project=status.matches[0];
  const state=status.state;
  const copy={
    missing:'先在 Codex 按 Ctrl+O 添加下方目录，再点“重新检查”。保留已有聊天，不需要新建。',
    ambiguous:'有多个同目录的项目。请在 Codex 原生聊天菜单中选择“移至项目”，再核对侧栏。插件不会自动选择。',
    other:'原聊天已有其他项目归属。请在 Codex 中确认，原分组不会自动更改。',
    linked:status.confirmed?'已核对项目和桌面侧栏归属。':'项目目录与聊天已匹配。若仍在“最近”，打开原聊天，选择“移至项目”并核对侧栏。',
    available:'已找到唯一匹配的项目。确认后会把原聊天关联到该项目，再打开原聊天供你核对。'
  };
  const target='<div class="desk-guide"><strong>'+esc(status.title)+'</strong><p class="project-path">'+esc(folderText(status.root))+'</p>'+
    '<p class="minor">'+esc(copy[state])+'</p></div>';
  const buttons='<div class="actions">'+btn('copyRoot','复制目录',status.root)+btn('openChat','打开原聊天')+
    btn('desktopPanel','重新检查')+(state==='linked'&&!status.confirmed?btn('confirmDesktop','已在侧栏看到','','link'):'')+'</div>';
  const ready=state==='available';
  dialog('Codex 侧栏关联',target+buttons,ready?'关联已有聊天':'',ready?async()=>{
    await api('desktopLink',{...frozen,root:status.root,session:status.id,project:project.id,confirm:true});
    await refresh();
    try{await api('openCodexChat',frozen)}catch{inform('已关联项目，请在 Codex 打开原聊天核对。')}
    await desktopPanel();
  }:null);
}
async function showCreation(key,cached){
  const job=cached||await api('creationStatus',{key});
  if(job.state==='complete'){
    if($('dialog').open)$('dialog').close();
    await list(job.room);inform(job.detail);
    if(room?.tasks.some(t=>taskSpec(t).auto))await viewTab('auto');
    return;
  }
  if(job.state==='dismissed')return createDialog();
  const statuses={desktopProject:'等待桌面项目',codexProject:'核对 Codex 项目',register:'登记项目',waiting:'正在核对',project:'需要登记项目',offline:'等待客户端',working:'正在创建',ready:'正在验证',failed:'需要核对'};
  const line=side=>{
    const e=job[side];
    return '<div class="native-step">'+avatar(side)+'<div><strong>'+names[side]+' · '+esc(e.title||e.evidence?.title||'已有聊天')+'</strong>'+
      '<small>'+esc(folderText(e.root)||'仅共享会话')+'</small><small>'+esc(e.id||'')+'</small></div>'+
      '<span class="tag '+(e.verified?'':'wait')+'">'+(e.verified?'已验证':e.id?'待验证':job.side===side&&job.state==='working'?'创建中':'待创建')+'</span></div>';
  };
  const failed=job.state==='failed', waiting=job.state==='project'||job.state==='offline';
  const controls=job.replace&&job.state!=='working'?'<div class="actions">'+btn('editRoom','修改或撤回编辑',job.replace.source,'link')+(job.uncertain?btn('editJob','核对已创建聊天',key):'')+'</div>':job.state==='desktopProject'?'<div class="actions">'+
    btn('projectChoice','已添加，立即核对',key+':desktop','primary')+btn('editJob','重新选择项目',key)+
    btn('dismissJob','停止创建',key,'link')+'</div>':failed||waiting?'<div class="actions">'+btn('editJob',job.uncertain?'改用已有聊天':'重新选择项目或改用已有聊天',key)+
    btn('dismissJob','停止创建',key,'link')+'</div>':'';
  const notice='<div class="pairing-progress"><div class="row"><strong>'+esc(job.name)+'</strong>'+tag(statuses[job.state]||'核对中')+'</div>'+
    Object.keys(sides).map(line).join('')+'<p class="hint" role="status">'+esc(job.detail)+'</p>'+
    (job.state==='desktopProject'?'<div class="desk-guide"><strong>在 Codex 桌面端添加项目</strong>'+
      '<p class="project-path">'+esc(folderText(job.codex.root))+'</p>'+btn('copyRoot','复制目录',job.codex.root,'link')+
      '<p class="minor">项目就绪后将自动继续，不要手动新建聊天。</p></div>':'')+
    (job.state==='project'?'<p class="project-path">'+esc(folderText(job.agy.root))+'</p>':'')+
    '<p class="minor">关闭窗口后，创建进度仍会保留。可从“新建共享会话”返回查看。</p></div>';
  dialog('配对进度',notice+controls,failed&&!job.uncertain?'继续创建':'',failed&&!job.uncertain?
    async()=>showCreation(key,await api('creationContinue',{key,confirm:true})):null);
  const target=$('dialogbody').firstElementChild;
  let last=JSON.stringify(job);
  const poll=async()=>{
    if(!target.isConnected||!$('dialog').open)return;
    try{
      const data=await api('creationStatus',{key});
      if(!target.isConnected||!$('dialog').open)return;
      if(last!==JSON.stringify(data))return await showCreation(key,data);
      setTimeout(poll,1800);
    }catch(err){if(target.isConnected)inform(err.message)}
  };
  if(!failed)setTimeout(poll,1200);
}
async function editCreation(key){
  const job=await api('creationStatus',{key}), info=await api('creationOptions');
  const side=job.uncertain||(job.side==='codexProject'?'codex':['codex','agy'].includes(job.side)&&job.state!=='project'?job.side:'agy');
  const projects={projects:side==='codex'?info.codexProjects||[]:info.projects};
  const entry=job[side],locked=entry.new&&entry.id;
  dialog('继续创建 · '+names[side],'<p class="hint">'+esc(job.detail)+'</p>'+
    (locked?'<p>已创建的原生聊天会保留在原项目中。</p>':folderBox('项目目录','root')+
      projectOptions(projects.projects)+check('需要时创建文件夹','mkdir'))+
    (job.side==='codexProject'?projectList(projects.projects,'codex')+'<p class="hint">请使用 Codex 桌面端已经添加的目录。若有多个同名项目，按目录及编号选择。</p>':'')+
    field('改用已有聊天','existing','原生链接、聊天编号或配对码',!!job.uncertain||!!locked)+
    '<p class="hint">另一端已经创建的聊天将保留。插件不会删除或覆盖原生记录。</p>'+
    check('已核对本次选择，允许本机归档并配对。','confirm',true),'继续创建',async a=>{
      const picked=projects.projects[a.codexProject];
      const result=await api('creationContinue',{key,side,...a,suggested:projects.projects.some(p=>sameFolder(p.path,a.root)),project:picked&&sameFolder(picked.path,a.root)?picked.id:'',confirm:true,mkdir:!!a.mkdir});
      await showCreation(key,result);
    });
  if(!locked)$('dialogform').elements.namedItem('root').value=folderText(entry.root);
  syncPathControls();
  const selectProject=$('dialogform').elements.namedItem('codexProject');
  if(selectProject)selectProject.onchange=()=>{
    const chosen=projects.projects[selectProject.value];
    if(chosen&&$('dialogform').elements.namedItem('root'))$('dialogform').elements.namedItem('root').value=folderText(chosen.path);
    syncPathControls();
  };
}

function autoCard(t){
  const s=taskSpec(t), live=room.state==='active'&&activeTask(t);
  const root=room.tasks.find(x=>x.id===t.parent);
  const human=live&&(!root||root.stage==='running');
  const text=(k,v)=>v?'<div class="step-line"><span>'+esc(k)+'</span><div>'+esc(v)+'</div></div>':'';
  const isMain=!t.parent, ops=[];
  if(human){
    if(t.stage==='approval')ops.push(btn('approve','批准方案',t.id,'primary'));
    if(isMain&&['assigned','running','blocked'].includes(t.stage))ops.push(btn('transfer','转交牵头',t.id));
    if(!isMain&&['assigned','running','blocked','checking','waiting'].includes(t.stage))
      ops.push(btn('assign','重新分工',t.id));
    if(['blocked','decision','manual'].includes(t.stage))ops.push(btn('retry',t.stage==='manual'?'交回任务':'恢复执行',t.id,'primary'));
    if(['assigned','running','checking','blocked','review','compare'].includes(t.stage))
      ops.push(btn('takeover','人工接管',t.id));
    if(isMain)ops.push(btn('replan','调整范围',t.id),btn('cancel','取消任务',t.id,'danger'));
  }
  const deps=(s.dependencies||[]).map(id=>room.tasks.find(x=>x.id===id));
  const waitReason=t.stage==='waiting'?(root?.stage!=='running'?'等待主任务批准':
    '等待验收 · '+deps.filter(d=>d?.stage!=='accepted').map(d=>d?stepLabel(d):'待核对').join('、')):
    t.stage==='approval'?'请核对双方意见和统一方案。':t.stage==='review'?'等待另一端先提交独立判断。':
    t.stage==='compare'?'等待复核方比对执行结论。':t.stage==='accepted'?'':s.reason;
  const who=isMain?'牵头 '+names[t.lead]+' · '+collaborationModes[s.mode]+(s.override?'（仅本次）':''):
    names[t.owner]+' 负责 · '+names[t.owner==='codex'?'agy':'codex']+' 复核';
  const stage=t.stage==='waiting'?'待前置':isMain&&t.stage==='running'&&!s.integrating?'分工执行':t.stage;
  const info= text('输入',s.input)+text('交付物',s.output)+text('验收',s.verification)+text('约束',s.constraints)+
    text('匹配依据',s.match?.fit?.join(' · '))+text('证据',s.evidence)+
    (s.reviews||[]).map(r=>text(names[r.side]+' 复核',r.assessment.text+'\n'+r.issues+' · '+r.verification)).join('')+
    (s.transfers||[]).map(x=>text(x.automatic?'自动接管':'转交记录',names[x.from]+' → '+names[x.to]+' · '+x.reason+
      (x.files.length?'\n'+x.files.map(f=>fileText(f.path)+' v'+f.version).join('、'):''))).join('');
  return '<article id="task-'+esc(t.id)+'" class="auto-step '+(isMain?'main-step':'')+'">'+
    '<div class="row"><span class="who">'+avatar(isMain?t.lead:t.owner)+esc(who)+'</span>'+tag(stage)+'</div>'+
    '<p class="step-title">'+esc(t.text)+'</p>'+
    (deps.length?'<div class="dependencies">前置 '+deps.map(d=>d?btn('jumpStep',stepLabel(d)+(d.stage==='accepted'?' ✓':''),d.id,'link'):'已归档').join('')+'</div>':'')+
    (waitReason?'<p class="step-reason">'+esc(waitReason)+'</p>':'')+
    room.opinions.filter(o=>o.task===t.id).map(o=>text(names[o.side]+' 调查',o.text)).join('')+
    text('统一方案',t.proposal)+text(isMain&&t.stage==='accepted'?'最终交付':'执行结果',t.result)+
    text('复核意见',s.assessment?.text)+text('验收记录',t.accepted)+
    '<details data-expanded="'+esc(t.id)+'"><summary>步骤详情 · '+esc(t.id)+' · v'+t.rev+' · 返工 '+t.round+'/2</summary>'+info+'</details>'+
    '<div class="actions">'+ops.join('')+btn('related','相关历史',t.id,'link')+'</div></article>';
}
function autoView(){
  const groups=room.tasks.filter(t=>!t.parent&&taskSpec(t).auto);
  const content=groups.map(t=>{
    const items=room.tasks.filter(x=>x.parent===t.id&&x.stage!=='cancelled').sort((a,b)=>a.created-b.created);
    const done=items.filter(x=>x.stage==='accepted').length;
    return '<section class="workgroup">'+autoCard(t)+'<div class="row process"><strong>任务步骤</strong><span>'+
      done+' / '+items.length+' 已验收</span></div><progress value="'+done+'" max="'+Math.max(1,items.length)+'"></progress>'+
      '<div class="step-list">'+items.map(autoCard).join('')+'</div></section>';
  }).join('');
  return '<div class="row auto-top"><h3>自主协作</h3>'+(room.state==='active'?btn('beginAuto','＋ 发起协作','','primary'):'')+'</div>'+
    (content||'<section class="auto-empty"><div class="duo">'+avatar('codex')+avatar('agy')+'</div><h3>说出目标，双方自主分工</h3>'+
      '<p>在配对的聊天中说“你们一起完成，自主分工”，或在这里发起协作。</p><p>步骤、依赖和复核结果会出现在这里。</p></section>');
}

boot().catch(err=>{if(err.connection)showOffline(err);else inform(err.message);$('subtitle').textContent='连接未就绪 · 请重新连接协作中心'});
