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
  reassign:'分工变更',sync:'同步',withdraw:'撤回',claimed:'编辑中',released:'已释放',committed:'已提交'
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
  $('dialogtitle').textContent=title;
  $('dialogbody').innerHTML=html;
  $('dialogerror').textContent='';
  $('ok').textContent=ok;
  $('dialogactions').hidden=!ok;
  modalAction=action;
  if(!$('dialog').open)$('dialog').showModal();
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
  lib=await api('list');$('version').textContent=lib.version;$('data').textContent='私有归档 · '+lib.rooms.length+' 个空间';
  if(use===undefined) use=rid||lib.rooms.find(r=>r.active)?.id||lib.rooms[0]?.id||'';
  await choose(use);
}
async function choose(id){
  if($('dialog').open)$('dialog').close();
  if(rid)drafts.set(rid,$('text').value);
  waiting++;rid=id;tab='overview';room=null;historyIndex=0;historyRows=[];
  $('rail').classList.remove('open');
  $('text').value=drafts.get(rid)||'';
  $('rooms').innerHTML=lib.rooms.map(r=>btn('choose',(r.active?'◫　':'○　')+r.name,r.id,r.id===id?'selected':'')).join('')||empty('暂无配对');
  $('welcome').hidden=!!id;$('workspace').hidden=!id;$('tools').hidden=!id;
  $('tabs').hidden=!id;
  document.querySelector('.top').hidden=false;
  if(!id)return;
  await refresh(true);
  watch(waiting);
}
async function refresh(bottom=false){
  const id=rid;
  if(!id)return;
  const snap=await api('snapshot');
  if(rid!==id)return;
  room=snap;
  if(tab==='settings')return;
  $('title').textContent=snap.name;
  $('subtitle').textContent=({active:'已配对',paused:'已暂停',unbound:'历史归档'})[room.state]+' · '+room.peers.reduce((n,p)=>n+p.synced,0)+' 条原生记录';
  $('mode').value=room.mode;$('mode').disabled=room.state!=='active';
  $('quickTask').hidden=room.state!=='active';
  $('pause').hidden=room.state==='unbound';
  $('pause').textContent=room.state==='paused'?'恢复':'暂停';
  const warnings=[];
  if(room.state==='paused')warnings.push('已暂停新的协作与写入，已发出的宿主操作可能仍在运行。');
  if(room.state==='unbound')warnings.push('已解绑。仅显示本地归档。');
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
      if(res.changed)await refresh();
    }catch(e){
      if(waiting!==n)return;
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
  const chart=[['已归档对话',count,'history',room.peers.map(p=>names[p.side]+' '+p.synced).join('　')],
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
      '<div class="minor">已归档 '+p.synced+' 条 · 已取至 #'+p.read_seq+'</div></div><small class="state"><span class="dot '+(ready?'':'alert')+'"></span>'+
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
  $('rail').classList.remove('open');
  $('workspace').hidden=false;$('tabs').hidden=false;$('welcome').hidden=true;
  $('workspace').dataset.tab=tab;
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
    setting('从 v3 导入','仅读取旧绑定的聊天编号和目录。选择并确认后才会启用。',btn('oldPairs','选择旧配对'))+
    (rid&&room.state==='active'?setting('项目工作目录','留空时只共享会话。变更后重新签发文件授权。',btn('roots','调整目录')):'')+
    (rid?setting('当前空间',room.name,btn('syncInfo','同步详情')+(room.state!=='unbound'?btn('unbind','解除配对','','danger'):'')):'')+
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
async function action(op,key){
  if(op==='oldPairs'){
    const info=await api('legacyPairs');
    if(!info.pairs.length)return inform('没有找到可导入的旧配对。');
    dialog('选择旧配对',select('Antigravity 与 Codex 编号','item',Object.fromEntries(info.pairs.map((p,i)=>
      [i,p.agy.slice(0,8)+' ↔ '+p.codex.slice(0,8)+(p.bound?' · 已配对':'')]))),'核对详情',async a=>{
        const selected=info.pairs[Number(a.item)];
        if(selected.bound){await choose(selected.bound);await action('roots',selected);return}
        pair(selected);
      });
    return;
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
  if(op==='rooms'){$('rail').classList.toggle('open');return}
  if(op==='close'){$('dialog').close();return}
  if(op==='choose')return list(key);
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
    (room.state!=='unbound'?btn('unbind','解除配对','','danger'):''));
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
  if(op==='unbind')return dialog('解除配对','<p>立即停止同步并撤销未完成的通知。保留共享历史，原聊天不受影响。</p>',
    '解除配对',async()=>{await mutate('room_control',{action:'unbind'});await list(rid)});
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
