'use strict';
// Project summaries come from the same actor/step calculation as model tools.
const issueLabel={decision:'等你决定',check:'需要核对'};
let featured='',chooser='',boardRows=[],boardIssues=[],boardQuery='';
const focusOrder={approval:0,decision:0,blocked:1,checking:2,review:2,compare:2,assigned:3,running:3,accepted:7};
const stageText={consult:'双方协商',compose:'汇总方案',approval:'等你决定',decision:'等你决定',
  review:'独立复核',compare:'核对结论',checking:'核实能力',assigned:'待接手',running:'执行中',
  blocked:'遇到阻塞',manual:'你已接管',waiting:'待前置',accepted:'已完成',cancelled:'已取消',paused:'已暂停',
  unbound:'未配对',idle:'待开始',check:'需要核对',offline:'暂不可用'};
function stateTag(stage){
  const [icon,tint]=({approval:['flag','blue'],decision:['flag','blue'],running:['pulse','mint'],
    review:['review','purple'],compare:['review','purple'],accepted:['check','mint'],blocked:['wait','amber'],
    check:['wait','amber'],paused:['pause','neutral'],unbound:['broken','neutral'],manual:['flag','purple'],
    offline:['broken','amber'],consult:['chat','blue'],compose:['paper','blue']})[stage]||['clock','neutral'];
  return '<span class="state '+tint+'">'+glyph(icon)+esc(stageText[stage]||phase(stage))+'</span>';
}
const actorNames=list=>list?.map(s=>s==='panel'?'你':names[s]).join('、')||'';
function describeFocus(f){
  if(!f)return '还没有任务';
  const who=actorNames(f.actors)||names[f.owner]||'';
  const act={assess:'独立复核','accept/rework':'对照验收',profile:'核实能力',submit:'执行',opinion:'提出意见',
    propose:'汇总方案',start:'接手',approve:'确认方案',resolve:'处理分歧',return:'交回任务'}[f.action];
  return act?who+' '+act:f.stage==='accepted'?'已验收交付':names[f.lead]+' 牵头';
}
function projectBadge(name,index){
  const [icon,tone]=/图表|绘图|设计|视觉|海报/.test(name)?['photo','purple']:
    /论文|文稿|写作|修订/.test(name)?['paper','blue']:/实验|复现|测试|统计/.test(name)?['experiment','mint']:
    /文献|引用|阅读|读书/.test(name)?['book','purple']:/代码|开发|插件|agent/i.test(name)?['code','blue']:
    ['folder',['slate','mint','blue','purple'][index%4]];
  return '<span class="project-badge '+tone+'">'+glyph(icon)+'</span>';
}
function issueWords(issue){
  const peer=names[issue.side]||'对端';
  return ({
    approval:['确认本轮分工','双方已提交方案，等你确认后开始。','查看分工'],
    decision:['确认下一步','两轮修订后仍有分歧，请对照复核意见再决定。','查看分歧'],
    blocked:['步骤遇到阻塞','查看执行条件和可用的处理方式。','查看步骤'],
    uncertain:['尚未确认送达',peer+' 尚未确认收件。待办已保留，插件不会自动重发。','核对投递'],
    hold:['待办尚未发送','请核对 '+peer+' 的消息通道，原任务和进度均已保留。','查看原因'],
    identity:['聊天身份有变化','请先核对当前配对，插件已停止向不匹配的聊天投递。','检测配对'],
    binding:['配对登记需要核对','检测到聊天身份与原配对不一致，请核对后再继续。','检测配对'],
    idle:['确认原聊天是否空闲',peer+' 尚未提供忙闲状态。请先查看原聊天。','核对待办'],
    user:['原聊天在等你确认','请先处理 '+peer+' 原聊天的确认请求，当前待办已保留。','查看详情'],
    draft:['配置未能应用','请检查共享会话的编辑草稿。现有配对保持不变。','查看草稿']
  })[issue.reason]||['查看当前事项','请核对项目的当前状态。','打开项目'];
}
// Small original vector illustration. The line and stamp enter once on a change of focus.
function paperArt(check){
  const stamp=check?'<circle cx="192" cy="96" r="19"/><path d="m206 110 14 14"/>':'<path class="checkline" d="m173 103 14 14 30-34"/>';
  return '<svg class="paper-art" viewBox="0 0 322 190" aria-hidden="true"><defs>'+
    '<linearGradient id="stamp" x1="0" x2="0.8" y1="0" y2="1"><stop stop-color="var(--stamp-top)"/><stop offset="1" stop-color="var(--stamp-bottom)"/></linearGradient></defs>'+
    '<g transform="rotate(-15 160 97)" fill="none" stroke="currentColor"><ellipse cx="159" cy="99" rx="152" ry="64" opacity=".23"/>'+
    '<ellipse cx="159" cy="99" rx="128" ry="51" opacity=".33" stroke-dasharray="3 5"/><ellipse cx="159" cy="99" rx="102" ry="36" opacity=".24"/>'+
    '<g fill="currentColor" stroke="none"><circle cx="33" cy="63" r="4.5" opacity=".6"/><circle cx="263" cy="145" r="5" opacity=".54"/>'+
    '<circle cx="279" cy="81" r="2.5"/><circle cx="82" cy="134" r="2"/></g></g>'+
    '<path d="M232 14v15m-7.5-7.5h15M67 100v11m-5.5-5.5h11" stroke="currentColor" stroke-width="2" stroke-linecap="round" opacity=".62"/>'+
    '<g transform="rotate(-13 134 93)"><rect x="90" y="31" width="105" height="132" rx="17" fill="currentColor" opacity=".14"/>'+
    '<rect x="82" y="23" width="105" height="132" rx="17" fill="#fff" stroke="#dbe3f6"/>'+
    '<g fill="none" stroke-linecap="round" stroke="currentColor"><path stroke-width="6" d="M102 49h34"/>'+
    '<path stroke-width="5" opacity=".3" d="M102 71h65M102 85h54M102 99h46"/>'+
    '<path d="M101 131q19-26 13-12c-6 14 5 9 11 6 12-7 13-6 15-1" stroke-width="2.7"/></g></g>'+
    '<g class="art-badge"><g transform="rotate(10 195 101)"><rect x="154" y="65" width="87" height="87" rx="25" fill="currentColor" opacity=".18"/>'+
    '<rect x="151" y="58" width="87" height="87" rx="25" fill="url(#stamp)"/><g fill="none" stroke="white" stroke-width="6" stroke-linecap="round" stroke-linejoin="round">'+
    stamp+'</g></g></g></svg>';
}
const issueKey=i=>[i.room,i.epoch,i.task,i.kind,i.reason,i.seq||'',i.rev].join('.');
function projectLine(r,i){
  const f=r.focus,issue=r.issues?.[0];
  const stage=r.state!=='active'?r.state:issue?(issue.kind==='check'?'check':issue.reason):f?.stage||'idle';
  const text=issue?.text||f?.text||(r.state==='unbound'?'仅保留共享记录':r.state==='offline'?'请核对存储目录':'还没有任务');
  const progress=f?.count?f.done+' / '+f.count+' 步':'';
  const secondary=r.state==='paused'?'进度已保留':issue?issueWords(issue)[0]:f?describeFocus(f):'';
  const count=r.ongoing>1?' · '+r.ongoing+' 项进行中':'';
  const disabled=!available(r.id);
  return '<div class="project-row" data-anchor data-stable="project-'+esc(r.id)+'"><button class="project-main" data-do="project" data-key="'+esc(r.id)+'" '+
    (disabled?'disabled':'')+' aria-label="打开 '+esc(r.name)+' 的任务"><span class="project-name">'+projectBadge(r.name,i)+
    '<strong>'+esc(r.name)+'</strong></span><span class="brief-line"><span>'+esc(text)+'</span><small>'+esc([secondary,progress].filter(Boolean).join('  ·  ')+count)+'</small></span>'+
    stateTag(stage)+'</button>'+
    (disabled?'':toolButton('expandProject',r.id,'展开 '+r.name,'down','icon disclosure'))+'</div>';
}
function renderHome(reset=false){
  if(!lib||tab!=='home')return;
  boardRows=lib.rooms.filter(r=>!['archived','deleting'].includes(r.state));
  boardIssues=boardRows.flatMap(r=>(r.issues||[]).map(i=>({...i,room:r.id,epoch:r.epoch,name:r.name})))
    .sort((a,b)=>Number(a.kind==='check')-Number(b.kind==='check'));
  const filtered=boardRows.filter(r=>r.name.toLowerCase().includes(boardQuery.trim().toLowerCase()));
  const chosen=boardIssues.find(x=>issueKey(x)===featured)||boardIssues[0];
  featured=chosen?issueKey(chosen):'';
  const sections=['decision','check'].map(kind=>{
    const list=boardIssues.filter(i=>i.kind===kind);
    if(!list.length)return '';
    return '<button type="button" class="pill '+kind+'" data-do="issueGroup" data-key="'+kind+'" aria-pressed="'+(kind===chosen?.kind)+'">'+
      glyph(kind==='decision'?'flag':'wait')+list.length+' 项'+issueLabel[kind]+'</button>';
  }).join('');
  const title='<div class="board-filter">'+(sections||'<span class="quiet-status">'+glyph('check')+'暂无待处理事项</span>')+'</div>';
  paint($('boardFilter'),boardRows.length?title:'');
  let card='';
  if(chosen){
    const [heading,note,cta]=issueWords(chosen);
    const other=boardIssues.filter(i=>i.kind===chosen.kind);
    card='<section class="spot '+chosen.kind+'" data-anchor data-stable="spot-'+esc(featured)+'">'+
      '<div class="spot-copy"><div class="eyebrow"><span>'+issueLabel[chosen.kind]+'</span><b>'+esc(chosen.name)+'</b></div>'+
      '<h2>'+heading+'</h2><p>'+esc(chosen.text?excerpt(chosen.text,50).replace(/[。.!！]+$/,'')+'。'+note:note)+'</p>'+
      '<div class="actions"><button class="primary" data-do="openIssue" data-key="'+esc(featured)+'">'+cta+glyph('next')+'</button>'+
      (other.length>1?btn('issueList','另有 '+(other.length-1)+' 项',chosen.kind,'link'):'')+
      '</div></div>'+paperArt(chosen.kind==='check')+'</section>';
  }
  const rows=filtered.filter(r=>boardQuery||r.id!==chosen?.room);
  const picker=chooser?'<div class="chooser card"><h3>'+(chooser==='unbound'?'当前聊天尚未配对':'选择共享会话')+'</h3><p>'+
    (chooser==='unbound'?'可为当前聊天新建配对，或从下方打开已有项目。':'宿主未提供可核实的聊天身份，请从下方选择。')+
    '</p>'+btn('pair','新建共享会话','','quiet')+'</div>':'';
  const top='<div class="section-head"><h2>'+(chosen&&!boardQuery?'其他项目':'全部项目')+' <span>'+rows.length+'</span></h2>'+
    (boardRows.length>6||boardQuery?'<input id="boardSearch" type="search" placeholder="筛选项目" aria-label="筛选项目" value="'+esc(boardQuery)+'">':
     '<span class="minor">按项目查看进度</span>')+'</div>';
  const welcome='<section class="blank">'+paperArt(false)+'<h2>让两个聊天协作完成任务</h2>'+
    '<p>连接 Codex 和 Antigravity 后，在任一端发出协作指令。</p><div class="actions">'+lineButton('pair','','新建共享会话','plus','primary')+
    (lib.rooms.some(r=>r.state==='archived')?btn('showArchived','查看已归档'):'')+'</div></section>';
  const list=rows.length||boardQuery?top+'<section class="projects card">'+(rows.map(projectLine).join('')||empty('没有匹配的项目'))+'</section>':'';
  const low=lib.storageLow?'<div class="capacity-low storage-alert" role="status">'+glyph('wait')+
    '<span>共享库磁盘空间偏低，建议核对可精简的副本。</span>'+btn('group','本地存储','storage','quiet')+'</div>':'';
  paint($('view'),'<div class="board">'+low+picker+(boardRows.length?card+list:welcome)+'</div>',{reset});
  if($('boardSearch'))$('boardSearch').oninput=e=>{if(!e.isComposing){boardQuery=e.target.value;renderHome()}};
}
function issueGroup(key,all=false){
  const items=boardIssues.filter(i=>i.kind===key);
  if(!items.length)return home();
  if(!all&&items.length===1){
    featured=issueKey(items[0]);renderHome();$('view').scrollTop=0;return;
  }
  dialog(issueLabel[key],items.map(i=>'<button class="action-card" data-do="openIssue" data-key="'+esc(issueKey(i))+'">'+
    '<span><b>'+esc(i.name)+'</b><small>'+esc(i.text||issueWords(i)[0])+'</small></span>'+glyph('chevron')+'</button>').join(''));
}
async function openIssue(key){
  const item=boardIssues.find(x=>issueKey(x)===key);
  if(!item)return home();
  await loadSpaces();
  const current=space(item.room);
  if(!current||current.epoch!==item.epoch||!current.issues?.some(i=>issueKey({...i,room:current.id,epoch:current.epoch})===key)){
    $('dialog').close();renderHome();return inform('这项工作已更新，请查看最新进度。');
  }
  if(item.reason==='draft')return editRoom(item.room);
  if(item.kind==='check'&&item.reason!=='blocked')return checkPair(item.room);
  await choose(item.room,'tasks',{task:item.task,expect:item});
}
async function notifications(){
  const result=await api('notificationHistory');
  boardIssues=lib.rooms.flatMap(r=>(r.issues||[]).map(i=>({...i,room:r.id,epoch:r.epoch,name:r.name})));
  const pending=boardIssues.map(i=>'<button class="action-card" data-do="openIssue" data-key="'+esc(issueKey(i))+'">'+
    '<span><b>'+esc(i.name)+' · '+issueLabel[i.kind]+'</b><small>'+esc(i.text||issueWords(i)[0])+'</small></span>'+glyph('chevron')+'</button>');
  const recent=result.items.filter(r=>r.kind==='complete'||!r.current);
  dialog('提醒记录',(pending.join('')||empty('暂无待处理事项'))+
    (recent.length?'<h3>近期提醒</h3>'+recent.map(r=>'<button class="action-card" data-do="noticeEntry" data-key="'+esc(r.key)+'" '+(!r.current?'disabled':'')+
     '><span><b>'+esc(r.name)+' · '+(r.current?'已完成':'已处理或过期')+'</b><small>'+dt(r.at)+' '+esc(r.text)+'</small></span>'+glyph('chevron')+'</button>').join(''):'')+
    '<div class="actions">'+btn('alertSettings','提醒设置','','link')+'</div>');
}
async function noticeEntry(key){
  const event=await api('notificationOpen',{key});
  if(event.state!=='open'){await home();return inform(event.detail)}
  if(space(event.room)?.epoch!==event.epoch)return home();
  if(event.kind==='check'&&event.reason!=='blocked')return event.reason==='draft'?editRoom(event.room):checkPair(event.room);
  return choose(event.room,'tasks',{task:event.task,expect:event});
}
async function expandProject(id){
  const row=$('view').querySelector('[data-stable="project-'+CSS.escape(id)+'"]');
  if(!row)return;
  const toggle=row.querySelector('.disclosure');
  if(row.querySelector('.quicklook')){row.querySelector('.quicklook').remove();toggle.setAttribute('aria-expanded','false');return}
  const data=await api('roomView',{room:id,epoch:space(id).epoch,task:space(id).focus?.task,view:'tasks'});
  if(!row.isConnected||row.querySelector('.quicklook'))return;
  toggle.setAttribute('aria-expanded','true');
  const steps=data.tasks.filter(x=>x.parent);
  row.insertAdjacentHTML('beforeend','<div class="quicklook">'+(steps.length?steps:data.tasks).map(t=>
    '<div>'+stateTag(t.stage)+'<span>'+esc(excerpt(t.text,80))+'</span><small>'+esc(actorNames(t.direction.actors)||names[t.owner])+'</small></div>').join('')+
    '<div class="actions">'+btn('choose','打开任务',id,'link')+btn('gotoChat','共同会话',id,'link')+'</div></div>');
}
