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
  reassign:'分工变更',sync:'同步',withdraw:'撤回',claimed:'编辑中',released:'已释放',committed:'已提交',
  archive:'归档',restore:'移出归档'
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
const area=(label,key,value='',required=true)=>'<label>'+esc(label)+'<textarea name="'+key+'" '+(required?'required':'')+'>'+esc(value)+'</textarea></label>';
const select=(label,key,o)=>'<label>'+esc(label)+'<select name="'+key+'">'+options(o)+'</select></label>';
const check=(label,key,required=false)=>'<label><input type="checkbox" name="'+key+'" '+(required?'required':'')+'>'+esc(label)+'</label>';
const empty = s=>'<div class="empty">'+esc(s)+'</div>';
let lib,room,rid='',tab='chat',token='',waiting=0,modalAction,toastTimer,busy=false,historyRows=[],historyIndex=0;
const drafts=new Map();
const loc=new URL(location.href);
const sidecarToken=loc.searchParams.get('token');
const endpoint = async (path,params={})=>{
  if(window.dualEmbed)return window.dualEmbed(path.slice(5),params);
  const headers={'Content-Type':'application/json'};
  if(token) headers.Authorization='Bearer '+token;
  if(sidecarToken) headers['X-Sidecar-Token']=sidecarToken;
  const call=window.sidecar?.fetch?.bind(window.sidecar)||window.fetch.bind(window);
  const result=await call(path,{method:'POST',headers,body:JSON.stringify(params)});
  const data=await result.json();
  if(!result.ok) throw new Error(data.error||'无法连接本机服务');
  return data;
};
const api=(action,params={})=>endpoint('/api/'+action,{room:rid,epoch:room?.epoch,...params});
const requestId=()=>crypto.randomUUID?crypto.randomUUID():Array.from(crypto.getRandomValues(new Uint32Array(4))).join('-');
const inform=message=>{
  clearTimeout(toastTimer);
  if($('dialog').open){$('dialogerror').textContent=message;return;}
  $('toast').textContent=message;$('toast').hidden=false;toastTimer=setTimeout(()=>$('toast').hidden=true,4500);
};
function dialog(title,html,ok='',action=null){
  $('ok').classList.remove('destructive');
  $('dialog').classList.remove('pair-manager');
  $('dialogactions').querySelector('[data-do="close"]').textContent='取消';
  $('dialogtitle').textContent=title;
  $('dialogbody').innerHTML=html;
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
    await action(Object.fromEntries(new FormData(e.target)));
    if(action===modalAction)$('dialog').close();
  }catch(err){inform(err.message)}
  finally{busy=false;$('ok').disabled=false}
};
async function mutate(name,params){
  const target=rid;
  const data=await api(name,{...params,requestId:requestId()});
  if(rid===target)await refresh();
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
  if(!id){$('pageTitle').textContent='开始协作';$('title').textContent='共享会话';$('subtitle').textContent='选择两个已有聊天开始协作';return}
  await refresh(true);
  watch(waiting);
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
  $('subtitle').textContent=({active:'已配对',paused:'已暂停',unbound:'已取消配对',archived:'已归档'})[room.state]+' · '+room.peers.reduce((n,p)=>n+p.synced,0)+' 条原生记录';
  $('mode').value=room.mode;$('mode').disabled=room.state!=='active';
  $('modeBox').hidden=['archived','unbound'].includes(room.state);
  $('unarchive').hidden=room.state!=='archived';
  $('quickTask').hidden=room.state!=='active';
  $('pause').hidden=['unbound','archived'].includes(room.state);
  $('unlink').hidden=!['active','paused'].includes(room.state);
  $('pause').textContent=room.state==='paused'?'恢复':'暂停';
  const warnings=[];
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
      $('notice').textContent='正在重连本机协作服务…';$('notice').hidden=false;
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
    '<small>最近钩子　'+dt(p.hook_seen)+'</small></div></div>'+
    (gaps?'<div class="warning">日志缺口　'+esc(gaps)+'</div>':'');
}
function summary(){
  const todo=room.tasks.filter(activeTask);
  const events=room.outbox.slice(0,4);
  return '<section class="sect"><div class="row"><h3>两端同步</h3>'+btn('syncInfo','详情','','link')+'</div>'+room.peers.map(peerView).join('')+'</section>'+
    '<section class="sect"><div class="row"><h3>当前分工 · '+todo.length+'</h3>'+btn('tasks','查看全部','','link')+'</div>'+
    (todo.slice(0,4).map(t=>'<button class="taskmini" data-do="focus" data-key="'+esc(t.id)+'">'+tag(t.stage)+'　'+names[t.owner]+'<span>'+esc(t.text)+'</span></button>').join('')||'<p class="minor">没有未完成的分工</p>')+'</section>'+
    '<section class="sect"><h3>投递记录</h3>'+(events.map(m=>'<div class="row minor">'+names[m.target]+' '+tag(m.state)+'</div><div class="minor">'+esc(m.detail)+'</div>').join('<br>')||'<p class="minor">暂无通知</p>')+'</section>';
}
function message(m){
  const source=m.kind==='user'?'panel':m.source;
  const name=m.kind==='user'?'我 · '+names[m.source]:(names[m.source]||m.source);
  const label=m.kind==='request'?' → '+names[m.detail.target]:['assistant','user'].includes(m.kind)?'':' · '+phase(m.kind);
  return '<article class="event '+(['assignment','result','proposal','approved','decision','accepted','rework'].includes(m.kind)?'action':'')+'">'+avatar(source)+'<div><div class="meta"><strong>'+esc(name)+'</strong>'+esc(label)+
    ' <span>'+dt(m.at)+'</span> <span>#'+m.seq+(m.revision>1?' v'+m.revision:'')+'</span>'+(m.task?'<span>'+esc(m.task)+'</span>':'')+
    (m.detail.partial?tag('原记录截断'):'')+'</div><div class="message">'+esc(m.text)+'</div>'+
    (m.next?btn('read','展开原文',m.seq,'link'):'')+'</div></article>';
}
function taskView(t){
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
  return '<article class="card" id="task-'+id+'"><div class="row">'+tag(t.stage)+'<small>'+id+' · v'+t.rev+'</small></div><p>'+esc(t.text)+'</p>'+
    '<div class="minor">牵头 '+names[t.lead]+'　执行 '+names[t.owner]+'　返工 '+t.round+'/2</div>'+specification+opinions+
    (t.proposal?'<p class="preserve">'+esc(t.proposal)+'</p>':'')+(t.result?'<p>交付　'+esc(t.result)+'</p>':'')+
    (t.accepted?'<p class="minor">验收　'+esc(t.accepted)+'</p>':'')+'<div class="actions">'+ops+btn('related','相关历史',id,'link')+'</div></article>';
}
function overview(){
  const stats=Object.fromEntries(room.stats.map(x=>[x.stage,x.n]));
  const sum=keys=>keys.reduce((total,key)=>total+(stats[key]||0),0);
  const complete=sum(['accepted']), running=sum(['running','assigned','consult','compose']), reviews=sum(['approval','review','blocked','decision']);
  const total=running+reviews+complete;
  const pending=room.tasks.filter(activeTask).sort((a,b)=>Number(['approval','decision','blocked','review'].includes(b.stage))-Number(['approval','decision','blocked','review'].includes(a.stage)));
  const count=room.peers.reduce((v,p)=>v+p.synced,0);
  const icons=[
    '<path d="M4 5h16v12H9l-5 3zM8 9h8M8 13h5"/>',
    '<path d="M3 6h18M3 12h14M3 18h9M18 15l3 3-3 3"/>',
    '<path d="M8 4H5v17h14V4h-3M9 3h6v4H9zM8 13l3 3 5-5"/>'
  ];
  const icon=i=>'<span class="glyph"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linejoin="round" stroke-linecap="round" stroke-width="1.7">'+icons[i]+'</svg></span>';
  const chart=[['已同步消息',count,'history',room.peers.map(p=>names[p.side]+' '+p.synced).join('　')],
               ['进行中',running,'tasks','已验收 '+complete+'　待处理 '+reviews],
               ['待处理',reviews,'tasks','待我审批 '+sum(['approval','decision'])+'　待复核 '+sum(['review'])+'　受阻 '+sum(['blocked'])]];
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
    const recent=Date.now()/1000-p.hook_seen<180;
    const ready=p.side==='agy'?!!room.relay.agentapi:recent;
    return '<button class="endpoint" data-do="syncInfo">'+avatar(p.side)+'<div><strong>'+names[p.side]+'</strong> <small>'+esc(p.model||'待上报模型')+'</small>'+
      '<div class="minor">已同步 '+p.synced+' 条 · 已取至 #'+p.read_seq+'</div></div><small class="state"><span class="dot '+(ready?'':'alert')+'"></span>'+
      (ready?'已连接':p.side==='agy'?'通知待连接':'等待钩子')+'</small></button>';
  }).join('');
  const tasks=pending.slice(0,4).map(t=>'<button class="todo" data-do="focus" data-key="'+esc(t.id)+'">'+tag(t.stage)+
    '<span>'+esc(t.text)+'</span><small>'+names[t.owner]+'</small><b>›</b></button>').join('');
  const latest=room.latest.map(m=>'<button class="logline" data-do="read" data-key="'+m.seq+'"><small>'+dt(m.at)+'</small><strong>'+
    esc(m.kind==='user'?'我':names[m.source]||m.source)+'</strong><span>'+esc(m.text)+'</span></button>').join('');
  return '<div class="dashboard"><div class="metrics">'+metrics+'</div>'+
    '<section class="box syncbox"><div class="row"><h3>两端同步</h3>'+btn('syncInfo','查看详情 ›','','link')+'</div><div class="endpoints">'+cluster+'</div>'+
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
  $('pageTitle').textContent=({overview:'协作概览',chat:'共同会话',tasks:'任务看板',history:'历史记录',files:'文件与版本',decisions:'项目决策',settings:'设置'})[tab]||'协作中心';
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
  }else if(tab==='tasks'){
    html='<div class="row"><h3>任务分工</h3>'+(room.state==='active'?btn('newTask','＋ 创建任务','','primary'):'')+'</div>'+
      (room.tasks.map(taskView).join('')||empty('从一项具体的分工开始。'));
  }else if(tab==='files'){
    html='<h3>文件与版本</h3>'+(room.files.map(f=>'<article class="card"><div class="row"><strong>'+esc(f.path)+'</strong>'+tag(f.state)+'</div><div class="minor">'+names[f.owner]+' · '+esc(f.task)+' · '+dt(f.updated)+'</div>'+
      room.versions.filter(v=>v.path===f.path).map(v=>'<div class="minor">v'+v.id+'　'+esc(v.note)+' · '+esc(v.hash.slice(0,15))+'</div>').join('')+'</article>').join('')||empty('领取或提交文件后会在这里显示。'))+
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
  view.innerHTML=html;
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
  return value<1024*1024?(value/1024).toFixed(1)+' KB':(value/1024/1024).toFixed(1)+' MB';
}
async function settingsPage(group=settingsGroup){
  settingsGroup=group;
  tab='settings';
  hideDrawer();
  $('workspace').hidden=false;$('tabs').hidden=false;$('welcome').hidden=true;
  $('workspace').dataset.tab=tab;
  $('pageTitle').textContent=({overview:'协作概览',chat:'共同会话',tasks:'任务看板',history:'历史记录',files:'文件与版本',decisions:'项目决策',settings:'设置'})[tab]||'协作中心';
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
    setting('本地存储位置',s.data,btn('location','更改位置'))+
    setting('共享归档',s.rooms+' 个空间 · 数据与附件约 '+bytes(s.bytes),rid?btn('export','导出当前会话'):'')+
    setting('迁移保护',s.busy?'正在使用文件或执行任务，请在空闲时迁移。':'复制校验后再切换目录。旧目录会保留，私有历史不会上传。',tag('已开启'))+
    (s.previous?setting('上次存储位置',s.previous):'')+'</section>';
  const updates='<section class="settingslist" data-group="updates">'+
    setting('Dual Agent　v'+u.version,'GitHub · '+u.repo,btn('checkUpdate','↻ 检查更新','','quiet'))+
    setting('更新渠道','稳定版只接收正式版本。测试版包含预发布版本，切换渠道不会降级。',
      '<select id="channel" aria-label="更新渠道">'+options({stable:'稳定版 (Stable)',beta:'测试版 (Beta)'})+'</select>')+
    setting('启动时自动检查更新','启用后每 12 小时最多检查一次公开版本。不会自动安装或发送聊天内容。',
      '<label class="toggle"><input id="autoCheck" type="checkbox" aria-label="自动检查更新" '+(u.autoCheck?'checked':'')+'><span></span></label>')+
    setting('本地发布目录',u.localDir||'未指定。可选择包含 ZIP 和同名 .sha256 的可信文件夹。',btn('localDir','设置目录'))+
    setting('最近检查',u.checked?dt(u.checked)+'　'+u.message:'尚未检查。请点击上方检查更新。')+
    (c?setting('可用版本 v'+c.version,(c.source==='local'?'本地包':'GitHub Releases')+' · '+bytes(c.size)+'\n'+c.notes,
      btn('applyUpdate','一键更新到 '+c.version,'','primary')):'')+
    (u.job?.detail?setting('更新状态',u.job.detail,btn('group','刷新','updates')):'')+'</section>';
  const manage='<section class="settingslist" data-group="manage">'+
    setting('连接状态','核对客户端版本、消息通道及插件启用情况。',btn('doctor','连接诊断'))+
    setting('配对已有聊天','选择两个聊天，或在两侧分别生成一次性配对码。',btn('pair','新建配对')+btn('code','生成配对码'))+
    setting('管理配对','查看和取消当前配对，或从 v3 导入旧记录。',btn('oldPairs','管理配对'))+
    (rid&&room.state==='active'?setting('项目工作目录','留空时只共享会话。变更后重新签发文件授权。',btn('roots','调整目录')):'')+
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
function pair(seed=null){
  dialog('配对已有聊天','<p class="hint">只会读取你选中的两个聊天。先核对会话编号，再开始本机归档。</p>'+
    field('项目名称','name','例如　论文联合修订')+
    field('Codex 聊天','codex','聊天链接、UUID 或配对码')+
    field('Antigravity 聊天','agy','聊天链接、日志路径、UUID 或配对码')+
    '<details><summary>项目文件夹与只读范围（可选）</summary>'+
    field('Codex 目录','codexRoot','留空仅共享会话',false)+field('Antigravity 目录','agyRoot','可与另一端相同',false)+
    area('只读文件或目录，每行一个','zones','',false)+'</details>'+
    select('协商方式','mode',{auto:'自动判断',always:'始终协商',off:'关闭协商'}),'核对配对',async args=>{
      const ids=await api('preview',args);
      args.readonly=args.zones.split(/\r?\n/).map(s=>s.trim()).filter(Boolean);
      dialog('确认配对范围','<p>项目　'+esc(args.name)+'</p>'+
        Object.keys(ids).map(s=>'<div class="card"><strong>'+names[s]+'</strong><p>'+esc(ids[s])+'</p><p class="minor">'+esc(args[s+'Root']||'仅会话')+'</p></div>').join('')+
        '<p class="minor">只读区域　'+esc(args.readonly.join('、')||'未另设')+'</p>'+
        check('同意在本机归档这两个聊天的可见历史，并启用双向协作。','confirm',true),
        '确认并配对',async()=>{
          const result=await api('pair',{...args,confirm:true});
          await list(result.id);
        });
    });
  if(seed){
    const form=$('dialogform').elements;
    for(const key of ['codex','agy','codexRoot','agyRoot'])form.namedItem(key).value=seed[key]||'';
    form.namedItem('zones').value=(seed.readonly||[]).join('\n');
  }
}
function syncInfo(){
  dialog('同步与投递',room.peers.map(p=>'<section class="sect">'+peerView(p)+
    '<p class="minor">'+esc(p.adapter||'等待读取')+' · '+dt(p.last_sync)+'</p><p class="minor">'+esc(p.problem)+'</p>'+
    '<p class="minor">会话　'+esc(p.session)+'</p><p class="minor">目录　'+esc(p.root||'仅会话')+'</p>'+
    '<p class="minor">上下文　'+esc(p.profile.window||'待确认')+' · 推理　'+esc(p.profile.effort||'待确认')+'</p>'+
    '<p class="minor">写入　'+esc(p.profile.write||'待确认')+' · 视觉　'+esc(p.profile.vision??'待确认')+' · 联网　'+esc(p.profile.network??'待确认')+'</p></section>').join('')+
    '<p class="minor">“已取至”表示上下文提取时的同步位置，长历史可在历史页检索。绿色圆点表示近三分钟内收到钩子。</p>'+
    (room.state==='active'?btn('resync','重新核对历史'):'')+
    '<h3>最近投递</h3>'+room.outbox.map(r=>'<div class="card">'+tag(r.state)+' '+names[r.target]+' · #'+r.seq+'<p>'+esc(r.detail)+'</p><p class="minor">'+dt(r.updated)+'</p>'+
      (room.state==='active'&&r.reason!=='smoke'&&['uncertain','queued'].includes(r.state)?btn('redeliver','核对后重新投递',r.id):'')+'</div>').join(''));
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
      (p.id===rid?'':btn('openPaired','打开',p.id,'link'))+btn('unbind','取消配对',p.id,'quiet unlink')+'</div></section>').join('');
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
  if(op==='oldPairs')return managePairs();
  if(op==='deleteOldPair')return removeOldPair(key);
  if(op==='openPaired')return list(key);
  if(op==='importPair'){
    const selected=oldEntries[Number(key)];
    if(!selected||!['legacy','unbound'].includes(selected.state))throw new Error('请刷新配对列表。');
    return pair(selected.state==='unbound'?{agy:selected.agy,codex:selected.codex}:selected);
  }
  if(op==='roots'){
    const old=typeof key==='object'&&key?key:{};
    const frozen={room:rid,epoch:room.epoch};
    dialog('项目工作目录','<p>请确认两个聊天允许协作的项目范围。</p>'+room.peers.map(p=>
      field(names[p.side]+' · '+p.session,p.side+'Root','留空仅共享会话',false)).join('')+
      area('只读文件或目录，每行一个','zones',(old.readonly||room.readonly||[]).join('\n'),false)+
      check('确认目录与只读范围，并停止使用此前的文件授权。','confirm',true),'保存目录',async a=>{
        await api('configureRoots',{...frozen,...a,readonly:a.zones.split(/\r?\n/).map(x=>x.trim()).filter(Boolean),confirm:true});
        await refresh();
      });
    for(const p of room.peers)$('dialogform').elements.namedItem(p.side+'Root').value=old[p.side+'Root']||p.root;
    return;
  }
  if(op==='refresh'&&tab==='settings')return settingsPage();
  if(op==='group')return settingsPage(key);
  if(op==='location'||op==='localDir'){
    const store=op==='location';
    dialog(store?'迁移共享会话':'本地发布目录',field(store?'新文件夹':'可信发布目录','target',store?'选择新建或空文件夹':'清空可关闭本地更新',store)+
      btn('pick','选择文件夹')+'<p class="hint">'+(store?'服务将暂时停止写入。复制并验证后切换，原目录完整保留。':'只从你信任的来源安装更新。校验文件可检查完整性，不能证明作者身份。')+'</p>',
      store?'核对迁移':'保存',async a=>{
        if(!store){await setPrefs({localDir:a.target.trim()});return}
        const preview=await api('storagePreview',a);
        dialog('确认迁移','<p>当前　'+esc(preview.data)+'</p><p>迁移至　'+esc(preview.target)+'</p><p class="hint">'+preview.rooms+' 个空间，约 '+bytes(preview.bytes)+'。完成前请勿退出。</p>','迁移并校验',async()=>{
          $('ok').textContent='迁移中…';
          const result=await api('storageApply',{source:preview.data,target:preview.target,confirm:true});
          lib.data=result.data;await settingsPage('storage');
          dialog('迁移完成','<p>已切换到 '+esc(result.data)+'</p><p class="hint">已校验 '+result.files+' 个文件，原目录保留。</p>');
        });
      });
    if(!store)$('dialogform').elements.target.value=updateInfo.localDir;
    return;
  }
  if(op==='pick'){
    const chosen=await api('pickFolder');
    if(chosen.path)$('dialogform').elements.target.value=chosen.path;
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
    return dialog('更新到 '+c.version,'<p>来源　'+esc(c.source==='local'?updateInfo.localDir:updateInfo.repo)+'</p><p class="minor">SHA-256　'+esc(c.sha)+'</p><p>将备份并更新两个插件。完成后请重新加载插件，并按宿主提示核对钩子变更。</p>','安装更新',async()=>{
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
  if(op==='pair')return pair();
  if(op==='code')return dialog('生成一次性配对码',select('聊天来源','side',sides)+field('已有聊天','session','链接或 UUID'),'生成',async a=>{
    const result=await api('offer',a);
    dialog('配对码','<h2>'+esc(result.code)+'</h2><p>十分钟内有效，仅可使用一次。请在配对表单中填入对应来源栏。</p>');
  });
  if(op==='doctor'){
    const d=await api('doctor');
    const status=v=>v?'已就绪':'待连接';
    return dialog('本机诊断','<p>Dual Agent　'+esc(d.version)+'</p><p>Python　'+esc(d.python)+'　SQLite　'+esc(d.sqlite)+'</p>'+
      '<div class="card">Codex 插件　'+status(d.codexInstalled)+'<br>Codex CLI　'+status(d.codexCli)+
      '<br>Antigravity 插件　'+esc(d.agyVersion||'未找到')+'<br>Sidecar　'+status(d.sidecarOnline)+
      '<br>消息通道　'+status(d.agentapi)+'</div><p class="minor">'+esc(d.hint)+'</p>');
  }
  if(op==='settings')return dialog('管理共同会话','<h3>'+esc(room.name)+'</h3><p class="minor">本地存储　'+esc(lib.data)+'</p>'+
    '<div class="card actions">'+btn('syncInfo','同步详情')+btn('export','导出私有归档')+btn('doctor','连接诊断')+'</div>'+
    (['active','paused'].includes(room.state)?btn('unbind','取消配对','','quiet unlink'):''));
  if(op==='export'){
    const ret=await api('export');
    return dialog('已导出 '+ret.count+' 条记录','<p class="preserve">'+esc(ret.path)+'</p><p class="hint">包含项目私有资料，请勿提交到公开仓库。</p>');
  }
  if(op==='syncInfo')return syncInfo();
  if(op==='resync'){
    $('dialog').close();inform('正在核对两个原生聊天…');await api('sync');await refresh();return syncInfo();
  }
  if(op==='redeliver')return dialog('重新投递','<p>原客户端可能已在处理。请确认目标聊天没有收到这一条通知。</p>',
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
  if(op==='history'||op==='tasks'||op==='chat')return viewTab(op);
  if(op==='related'){$('query').value=historyTask=key;$('source').value='';$('to').value='';$('from').value='';return historyPage()}
  if(op==='focus'){await viewTab('tasks');$('task-'+key)?.scrollIntoView({block:'nearest'});return;}
  if(op==='more'||op==='back')return historyPage(Math.max(0,historyIndex+(op==='more'?1:-1)));
  if(op==='read')return showText(key);
  if(op==='part'){const [seq,off]=key.split(':');return showText(seq,Number(off))}
  if(op==='verify'){
    const d=await api('room_search',{evidence:key});
    return dialog(d.verified?'原件校验通过':'原件不可用或已变更','<p>'+esc(key)+'</p><p class="minor">SHA-256　'+esc(d.hash)+'</p>');
  }
  const t=room.tasks.find(t=>t.id===key);if(!t)return;
  const run=a=>mutate('room_task',{task:t.id,rev:t.rev,action:op,...a});
  if(op==='approve')return dialog('批准方案 v'+t.rev,'<p class="preserve">'+esc(t.proposal)+'</p>','批准这一版',run);
  if(op==='cancel')return dialog('取消任务','<p>'+esc(t.text)+'</p>','取消任务',run);
  if(op==='assign')return dialog('重新分工',select('新的执行方','owner',sides)+'<p class="hint">旧版本及其写入资格立即失效。</p>','分配',run);
  if(op==='transfer')return dialog('转交牵头',select('新的牵头方','lead',sides),'转交',run);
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
    const result=await mutate('room_send',{text:$('text').value,to:$('target').value});
    $('text').value='';render(true);
    if(result.stage==='consult')await viewTab('tasks');
  }catch(err){inform(err.message)}finally{busy=false;$('send').disabled=false}
};
// Local shared-space sidebar. No DOM access outside this plugin's own frame.
let archived=false,menuTarget=null,menuOpener=null,fetchCount=0;
const narrow=window.matchMedia('(max-width: 1020px)');
const paths={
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
  menu.innerHTML=(r.state==='deleting'?item('delete','重试永久删除',''):item('rename','重命名','R')+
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
    dialog('已导出 '+result.count+' 条记录','<p class="preserve">'+esc(result.path)+'</p><p class="hint">包含可见历史，请妥善保管。</p>');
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
boot().catch(err=>{inform(err.message);$('subtitle').textContent='连接未就绪 · 从插件或本机入口打开面板'});
