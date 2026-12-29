'use strict';
const taskInfo=(label,text)=>text?'<div class="datum"><span>'+esc(label)+'</span><div class="preserve">'+esc(text)+'</div></div>':'';
const rootTask=()=>room?.tasks?.find(t=>!t.parent);
const taskById=id=>room?.tasks?.find(t=>t.id===id);
const parked=t=>room?.pausedTasks?.includes(t.parent||t.id);
const followUp=t=>t.direction?.actors?.filter(x=>x!=='panel')||[];
const activityName=t=>t.stage==='review'&&!taskSpec(t).auto?'待验收':stageText[t.stage]||phase(t.stage);
const workState=t=>!taskSpec(t).auto&&t.stage==='review'?'<span class="state purple">'+glyph('review')+'待验收</span>':stateTag(t.stage);
function recoveryCard(t){
  const p=t.repair;
  if(!p||!room.connection.bound||room.editPending||parked(t))return '';
  const root=room.peers.find(x=>x.side===p.owner)?.root;
  const ready=p.canExecute;
  const heading=ready?(p.checked?'分工已核实，等待你执行':'按原方案继续'):'核对执行条件';
  const action=p.paused?'恢复并执行':'一键执行';
  const summary=ready?(p.paused?'只恢复当前主任务，其他任务保持暂停。':'仅继续当前主任务，保留原进度。')+
    '范围、权限或预算变化时再确认。':p.problem;
  const scope=p.basis?.replace(/owner\s*=\s*(codex|agy|antigravity)/ig,(_,side)=>names[side.toLowerCase()]||'Antigravity')
    .replace(/\bagy\b/ig,'Antigravity');
  const key=t.id+'/'+p.stamp;
  return '<section class="execution" aria-label="执行与修复"><div class="row"><strong>'+heading+
    '</strong>'+(p.approved?'<small>已批准 · 第 '+p.approved+' 版</small>':'')+'</div>'+
    '<div class="execution-route"><span>'+avatar(p.owner)+names[p.owner]+' 执行</span>'+glyph('next')+
    '<span>'+avatar(p.reviewer)+names[p.reviewer]+' 复核</span></div>'+
    (root?'<div class="execution-path">'+glyph('folder')+'<span>'+esc(folderText(root))+'</span></div>':'')+
    (scope?'<p class="execution-basis">方案分工 · '+esc(scope)+'</p>':'')+
    '<p class="execution-note" role="status">'+esc(summary)+'</p>'+
    '<div class="actions">'+(ready?btn('taskExecute',action,key,'primary'):'')+
    btn('taskRepair','一键修复',key,ready?'quiet':'primary')+
    (!ready?btn('permissions','配对与权限','','link'):'')+'</div></section>';
}
async function recoverTask(op,key){
  const [id,stamp]=key.split('/'),t=taskById(id);
  if(!t||stamp!==t.repair?.stamp||!t.repair||busy)return inform('分工已变化，请先查看最新进度。');
  const p=t.repair;
  const execute=op==='taskExecute';
  if(execute&&!p.canExecute)return;
  busy=true;
  const controls=Array.from(document.querySelectorAll('.execution button'));
  controls.forEach(b=>{b.disabled=true});
  try{
    const result=await mutate(op,{task:id,rev:t.rev,rootRev:p.rootRev,owner:p.owner,stamp,confirm:execute});
    if($('dialog').open)$('dialog').close();
    inform(result.detail);
  }catch(e){
    if(!e.connection&&!e.stale){if($('dialog').open)$('dialog').close();await refresh()}
    throw e;
  }finally{busy=false;controls.forEach(b=>{b.disabled=false})}
}
function taskControls(t,compact=false){
  const auto=taskSpec(t).auto,ops=[],main=!t.parent;
  const active=room.state==='active'&&!room.editPending&&room.connection.bound&&activeTask(t);
  if(parked(t))return active&&main?btn('taskReturn','恢复此任务',t.id,'primary'):'';
  if(!active||(!main&&auto&&rootTask().stage!=='running'))return '';
  if(t.stage==='approval')ops.push(btn('approve','批准方案',t.id,'primary'));
  if(!auto&&t.stage==='review')ops.push(btn('accept','验收通过',t.id,'primary'),btn('rework','要求修改',t.id));
  if(['blocked','decision','manual'].includes(t.stage)&&!t.repair?.canExecute&&(!t.repair||!t.repair.reason))
    ops.push(btn('retry',t.stage==='manual'?'交回任务':'恢复执行',t.id,'primary'));
  if(!compact){
    if(main&&['assigned','running','blocked'].includes(t.stage)&&!taskSpec(t).integrating)
      ops.push(btn('transfer','转交牵头',t.id));
    if((!auto||!main)&&['assigned','running','blocked','checking','waiting'].includes(t.stage)&&!taskSpec(t).handoffHold)
      ops.push(btn('assign','更换执行人',t.id));
    if(auto&&['assigned','running','checking','blocked','review','compare'].includes(t.stage))
      ops.push(btn('takeover','人工接管',t.id));
    if(main||!auto)ops.push(btn('replan','调整范围',t.id),btn('cancel','取消任务',t.id,'danger'));
  }
  return ops.join('');
}
function stepHint(t){
  const s=taskSpec(t),actors=actorNames(t.direction.actors);
  const name=names[t.owner];
  if(t.stage==='accepted')return name+' 已交付，核对通过';
  if(t.stage==='cancelled')return '已停止处理';
  if(parked(t))return '此任务单独暂停，进度和审批已保留';
  if(t.repair?.canExecute)return t.repair.reason||'执行条件已核实，可以继续原任务';
  if(t.repair?.reason)return t.repair.reason;
  if(room.state==='paused')return name+' 负责，恢复后继续';
  if(t.parent&&rootTask().stage==='manual')return '主任务已由你接管';
  if(t.stage==='waiting'){
    const deps=(s.dependencies||[]).map(taskById).filter(x=>x&&x.stage!=='accepted');
    return name+' 负责，'+(deps.length?'等待 '+deps.map(stepLabel).join('、')+' 通过验收':'等待主任务批准');
  }
  if(t.stage==='review'||t.stage==='compare'){
    const received=t.lastDelivery?.state;
    if(received==='uncertain')return name+' 已提交，'+actors+' 尚未确认收件';
    if(t.stage==='compare')return actors+' 已提交独立判断，等待核对结论。';
    return name+' 已提交，'+actors+(received==='fetched'?' 已取件':' 待接手')+'。';
  }
  if(t.stage==='decision'||t.stage==='blocked')return s.reason||'需要你核对后再继续';
  if(t.stage==='manual')return '你已接管，自动执行已停止';
  if(t.stage==='approval')return '双方已提交方案。请核对分工、范围和验收条件。';
  if(t.stage==='checking')return s.reason||'等待 '+name+' 确认能力';
  if(t.stage==='assigned')return name+' 负责，等待开始';
  if(t.stage==='compose')return actors+' 汇总双方的意见';
  if(t.stage==='consult')return '等待 '+actors+' 提交独立意见';
  return actors?actors+' 正在执行':'由 '+names[t.lead]+' 牵头';
}
function taskProgress(steps){
  if(!steps.length)return '';
  const done=steps.filter(t=>t.stage==='accepted').length;
  return '<span class="progress" aria-label="已验收 '+done+' 步，共 '+steps.length+' 步"><meter min="0" max="'+
    steps.length+'" value="'+done+'"></meter>'+done+' / '+steps.length+'</span>';
}
function taskLine(t,i){
  const current=room.state==='active'&&activeTask(t)&&!['waiting','manual'].includes(t.stage);
  const state=t.stage==='accepted'?'finished':current&&!parked(t)?'live':'';
  const expand=projectState.step===t.id;
  const handoff=t.handoff;
  return '<article class="step '+state+(expand?' expanded':'')+'" data-anchor id="task-'+esc(t.id)+'">'+
    '<button class="step-head" type="button" aria-expanded="'+expand+'" data-do="step" data-key="'+esc(t.id)+'">'+
    '<span class="number">'+(state==='finished'?glyph('tick'):i+1)+'</span><span class="step-copy"><b>'+esc(excerpt(t.text,54))+'</b><small>'+
    esc(excerpt(stepHint(t),72))+'</small></span>'+(parked(t)?stateTag('paused'):workState(t))+glyph('down')+'</button>'+
    (expand?'<div class="step-body" data-stable="expanded-'+esc(t.id)+'">'+
      (handoff?'<div class="hand-off"><strong>'+esc(names[handoff.source]||handoff.source)+' · '+esc(phase(handoff.kind))+
      '</strong><p>'+esc(excerpt(handoff.text,180))+'</p>'+btn('read','查看交接原话',handoff.seq,'link')+'</div>':'')+
      '<div class="actions">'+btn('taskDetail','步骤详情',t.id,'quiet')+taskControls(t,true)+
      btn('related','相关记录',t.id,'link')+'</div></div>':'')+'</article>';
}
function teamSummary(t,steps){
  const side=(id,role)=>'<div class="agent">'+avatar(id)+'<div><b>'+names[id]+'</b><small>'+esc(role)+'</small></div></div>';
  const activity=[t,...steps].filter(x=>activeTask(x)&&x.stage!=='waiting');
  const role=id=>{
    if(parked(t))return '已暂停';
    const fix=steps.find(x=>x.repair?.canExecute);
    if(fix)return id===fix.repair.owner?'待确认执行':'待独立复核';
    const acts=new Set(activity.filter(x=>followUp(x).includes(id)).map(x=>({
      assess:'独立复核','accept/rework':'核对验收',start:'执行',submit:'执行',opinion:'独立调查',propose:'汇总方案',profile:'核实能力'
    })[x.direction.action]).filter(Boolean));
    if(id===t.lead)acts.add('牵头');
    if(!acts.size&&steps.some(x=>x.owner===id&&activeTask(x)))acts.add('待接手');
    return Array.from(acts).join(' · ')||(t.stage==='accepted'?'已完成':'协作');
  };
  return '<section class="card side-card"><div class="row"><h3>本轮分工</h3><small>'+(taskSpec(t).auto?'自主分工':'指定分工')+'</small></div>'+
    side(t.lead,role(t.lead))+side(t.lead==='agy'?'codex':'agy',role(t.lead==='agy'?'codex':'agy'))+'</section>';
}
function relevant(){
  const decision=room.decisions[0];
  const files=room.artifacts;
  return (decision?'<section class="card side-card"><h3>现行决策</h3><p>'+esc(decision.text.slice(0,150))+(decision.text.length>150?'…':'')+
    '</p>'+btn('decisions','查看依据','','link')+'</section>':'')+
    (files?.length?'<section class="card side-card"><div class="row"><h3>交付文件</h3>'+btn('taskFiles','查看全部',room.current,'link')+'</div>'+
      files.map(f=>'<button class="file-link" data-do="versions" data-key="'+esc(f.path)+'">'+glyph('paper')+
      '<span title="'+esc(fileText(f.path))+'">'+esc(fileText(f.path).split('\\').pop())+'</span><small>#'+esc(f.version)+'</small>'+glyph('arrow')+'</button>').join('')+
      '</section>':'');
}
function taskPicker(){
  const count=room.total;
  const label=projectState.query?'搜索结果':'主任务';
  if(count<2&&!projectState.query)return '';
  return '<div class="picker"><button class="quiet" data-do="pickTask">'+glyph('layers')+label+' '+count+glyph('down')+'</button>'+
    '<small>点击切换任务</small></div>';
}
function renderTasks(reset=false){
  const t=rootTask();
  if(!t){
    paint($('view'),taskPicker()+'<section class="blank">'+paperArt(false)+'<h2>'+(projectState.query?'没有匹配的任务':'还没有协作任务')+
     '</h2><p>'+(projectState.query?'试试更短的标题或编号。':'在已配对的聊天中发出协作指令，进度和验收记录会在这里显示。')+'</p>'+
     (projectState.query?btn('resetTasks','返回所有任务'):btn('chat','打开共同会话'))+'</section>',{reset});return;
  }
  const steps=room.tasks.filter(x=>x.parent);
  const current=steps.filter(activeTask).sort((a,b)=>(focusOrder[a.stage]??5)-(focusOrder[b.stage]??5))[0];
  const head=t.stage==='running'&&current&&!parked(t)?current:t;
  const approval=t.stage==='approval';
  const summary=head.stage==='review'&&head!==t?names[head.direction.reviewer]+' 核对后，由 '+names[t.lead]+' 汇总交付。':stepHint(head);
  const state=parked(t)?stateTag('paused'):room.state==='active'?workState(head):stateTag(room.state);
  const section='<header class="task-intro"><div class="row">'+state+taskProgress(steps)+'</div>'+
    '<h2>'+esc(excerpt(t.text.split('\n变更请求 ').at(-1),60))+'</h2><p>'+esc(room.state==='active'||head.repair?excerpt(summary,110):'当前进度已保留。')+'</p>'+
    recoveryCard(head)+
    (approval&&t.proposal?'<div class="proposal preserve">'+esc(t.proposal.length>300||t.proposal.split('\n').length>7?excerpt(t.proposal,185):t.proposal)+'</div>':'')+
    (t.stage==='accepted'?'<div class="proposal preserve"><b>'+glyph('check')+' 最终交付</b><p>'+
      esc(excerpt(t.result||t.accepted,260))+'</p></div>':'')+
    '<div class="actions">'+taskControls(head,true)+
    (room.pendingFiles?btn('pendingFiles',room.pendingFiles.toLocaleString()+' 个文件待交接',room.current,'link'):'')+
    (head!==t&&head.handoff&&projectState.step!==head.id?btn('read','查看交接原话',head.handoff.seq,'link'):'')+
    btn('taskDetail',t.text.length>60||t.proposal.length>300||t.result.length>260?'查看全文与管理':'任务详情与管理',t.id,'link')+'</div></header>';
  const markup=taskPicker()+'<div class="task-layout"><div><section class="card sequence" data-stable="main-'+esc(t.id)+'">'+section+
    '<div class="steps">'+steps.map(taskLine).join('')+'</div></section>'+
    (!steps.length?'<section class="card manual-task">'+taskInfo('验收条件',excerpt(taskSpec(t).verification,180))+
      (t.stage!=='accepted'?taskInfo('执行结果',excerpt(t.result,260)):'')+taskInfo('验收记录',excerpt(t.accepted,180))+btn('related','查看相关记录',t.id,'link')+'</section>':'')+
    '</div><aside>'+teamSummary(t,steps)+relevant()+'</aside></div>';
  paint($('view'),markup,{reset});
}
function taskDetail(key){
  const t=taskById(key);if(!t)return inform('任务已更新，请重新查看');
  const s=taskSpec(t),text=taskInfo;
  const deps=(s.dependencies||[]).map(taskById).filter(Boolean);
  dialog(t.parent?'步骤详情':'任务详情','<div class="row">'+workState(t)+'<small>'+esc(t.id)+' · v'+t.rev+' · 已返工 '+t.round+' 次</small></div>'+
    recoveryCard(t)+'<h3 class="preserve">'+esc(t.text)+'</h3><p>'+esc(stepHint(t))+'</p>'+
    (!t.parent&&s.auto&&!s.integrating?text('牵头',names[t.lead]):
      text('执行',names[t.owner]+(s.fixed?' · 已指定':''))+text('复核',names[t.direction.reviewer]))+
    (t.lastDelivery?text('最近投递',names[t.lastDelivery.target]+' · '+deliveryLabel(t.lastDelivery)+' · '+dt(t.lastDelivery.updated)):'')+
    (deps.length?'<div class="actions">依赖 '+deps.map(x=>btn('taskDetail',stepLabel(x),x.id,'link')).join('')+'</div>':'')+
    text('协商',s.mode?collaborationModes[s.mode]+(s.override?'（仅本次）':''):'')+
    text('输入',s.input)+text('交付物',s.output)+text('验收',s.verification)+text('约束',s.constraints)+text('成本',s.cost)+
    text('匹配依据',s.match?.fit?.join(' · '))+text('证据',s.evidence)+
    room.opinions.filter(o=>o.task===key).map(o=>text(names[o.side]+' 调查',o.text)).join('')+
    text('统一方案',t.proposal)+text('执行结果',t.result)+text('独立判断',s.assessment?.text)+text('复核依据',s.assessment?.verification)+text('验收记录',t.accepted)+
    (s.reviews||[]).map(r=>text(names[r.side]+' 复核',r.assessment.text+'\n'+r.issues+' · '+r.verification)).join('')+
    (s.transfers||[]).map(x=>text(x.automatic?'自动接管':'交接记录',names[x.from]+' → '+names[x.to]+' · '+x.reason+
      (x.files.length?'\n'+x.files.map(f=>fileText(f.path)+' #'+f.version).join('、'):''))).join('')+
    '<div class="actions">'+btn('related','相关历史',key,'link')+btn('taskFiles','文件版本',key,'link')+
    (t.handoff?btn('read','交接原话',t.handoff.seq,'link'):'')+'</div>'+
    '<div class="action-footer actions">'+taskControls(t)+'</div>');
}
async function taskList(offset=0,query=''){
  const data=await api('roomView',{view:'tasks',offset,query});
  dialog('选择主任务','<div class="row"><input id="taskFilter" type="search" placeholder="任务标题或编号" value="'+esc(query)+'">'+
    btn('taskFilter','搜索')+'</div>'+data.roots.map(t=>'<button class="action-card" data-do="selectTask" data-key="'+esc(t.id)+'">'+
    '<span><b>'+esc(t.text)+'</b><small>'+esc(t.id)+' · '+dt(t.updated)+'</small></span>'+(parked(t)?stateTag('paused'):workState(t))+'</button>').join('')+
    (!data.total?empty('未找到匹配任务'):'')+pageControls(data.offset,data.total,data.pageSize,'taskList'));
  $('taskFilter').focus();
  $('taskFilter').onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing){e.preventDefault();taskList(0,e.target.value).catch(report)}};
}
function newTask(){
  const id=requestId(),draft=tab==='chat'?$('text').value:'';
  dialog('新建任务',area('共同目标与交付物','text',draft)+select('分工方式','kind',{auto:'自主分工与独立复核',manual:'指定执行方'})+
    '<div class="create-grid">'+select('牵头方','lead',sides)+'<div id="assignOwner" hidden>'+select('执行方','owner',sides)+'</div></div>'+
    field('验收条件','verification','可选',false)+field('范围与预算','constraints','可选',false)+
    check('先提交方案，等我确认后执行','plan')+'<p class="hint">仅本次生效，已有授权范围不变。</p>',
    '创建任务',async a=>{
      const data={text:a.text,lead:a.lead,verification:a.verification,constraints:a.constraints,
        action:a.kind==='manual'?'create':'collaborate',requestId:id,scopeChange:!!a.plan};
      if(a.kind==='manual')data.owner=a.owner;
      const t=await api('room_task',data);
      if(draft&&$('text').value===draft){$('text').value='';drafts.delete(rid)}
      await viewTab('tasks',{task:t.id});return true;
    });
  const f=$('dialogform').elements;
  f.lead.value=room.lead;f.owner.value=room.lead==='codex'?'agy':'codex';
  f.kind.onchange=()=>{$('assignOwner').hidden=f.kind.value!=='manual'};
}
