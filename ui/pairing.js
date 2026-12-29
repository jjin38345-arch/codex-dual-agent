'use strict';
// Pairing, verification, directory pickers and resumable creation.
let pairRun=0,pairReport=null;
const connectionLabel={user:'等待你确认',idle:'空闲',busy:'工作中',unknown:'忙闲未知'};
function endpointBadge(side){
  const c=room.connection?.channels?.[side],active=room.state==='active';
  const online=room.connection?.link?.[side]&&(side==='codex'||room.relay?.agentapi);
  const state=!active?(room.state==='paused'?'已暂停':'未启用'):
    c?.activity==='user'?'等待你确认':c?.hold?'尚未发送':c?.uncertain?'投递待核实':c?.receipts?'已送达，待获取':c?.inFlight||c?.outstanding?'等待回执':c?.needsIdle?'核对待办':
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
      if(tab==='chat')updateEndpointBadges();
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

async function syncInfo(){
  const delivery=await api('libraryPage',{section:'outbox'});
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
    '<p class="minor">上下文　'+esc(p.profile?.window||'待确认')+' · 推理　'+esc(p.profile?.effort||'待确认')+'</p>'+
    '<p class="minor">写入　'+esc(p.profile?.write||'待确认')+' · 视觉　'+esc(p.profile?.vision??'待确认')+' · 联网　'+esc(p.profile?.network??'待确认')+'</p></section>').join('')+
    '<p class="minor">“已取至”表示上下文提取时的同步位置，可在共同会话搜索早期记录。绿色圆点表示近三分钟内收到钩子。</p>'+
    (room.state==='active'?btn('resync','重新核对历史'):'')+
    '<div class="row"><h3>最近投递</h3>'+btn('openDeliveries','全部 '+delivery.total+' 条','','link')+'</div>'+delivery.items.slice(0,8).map(r=>'<div class="card">'+tag(r.displayState||r.state)+(r.taskState?' '+tag(r.taskState):'')+' '+names[r.target]+' · #'+r.seq+'<p>'+esc(r.detail)+'</p><p class="minor">'+dt(r.updated)+'</p>'+
      (room.state==='active'&&r.reason!=='smoke'&&(['uncertain','queued'].includes(r.state)||(r.state==='waiting'&&(r.detail?.includes('等待前一条原生提醒回执')||room.connection?.channels?.[r.target]?.pendingNotice===r.id)))?btn('redeliver','核对后重新投递',r.id):'')+'</div>').join(''));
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
    '<div class="pair-footer">'+btn('code','配对码')+btn('doctor','连接诊断')+btn('pair','新建配对','','primary')+'</div>');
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

// Pairing uses authenticated panel APIs only. Data paths and native project roots are distinct.
const policies={selected:'按清单交接',local:'各自本地编辑',draft:'仅用修订副本'};
const lines=value=>String(value||'').split(/\r?\n/).map(v=>v.trim()).filter(Boolean);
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
      (edit?select('会话选择',side+'Source',changeChat)+'<small id="'+side+'Keep" class="paired-id" title="'+esc(original[side].id)+'">'+esc((edit.titles?.[side]||'当前聊天')+' · '+original[side].id.slice(0,8))+'</small>':'')+
      '<div id="'+side+'Existing">'+field('已有聊天',side+'Id','原生链接、编号或配对码',false)+'</div>'+
      '<div id="'+side+'Title">'+field('会话名称',side+'Name','新聊天名称',false)+'</div>'+
      '<div id="'+side+'Folder">'+folderBox('项目目录',side+'Root')+'</div>'+
      '<small class="matched-id" id="'+side+'Resolved"></small></div>';
  const tabButton=(key,label)=>'<button type="button" data-method="'+key+'" aria-pressed="false">'+label+'</button>';
  dialog(edit?'编辑共享会话':'新建共享会话',pending+
    '<div class="create-options" '+(edit?'hidden ':'')+'role="group" aria-label="创建方式">'+tabButton('new','创建两个新会话')+tabButton('mixed','一新一已有')+
    tabButton('existing','配对两个已有会话')+'</div>'+
    '<div class="create-health">'+pill('Codex',info.hosts.codex)+pill('Antigravity',info.hosts.agy)+'</div>'+
    field('共享会话名称','name','输入名称')+
    '<div id="mixedOption" hidden>'+select('保留哪端的已有聊天','keep',sides)+'</div>'+
    '<div class="toggles"><label id="sameNameLabel"><input type="checkbox" name="sameName" checked>两端同名</label>'+
    '<label><input name="sameRoot" type="checkbox" checked>共用项目目录</label>'+
    '<label id="chatOnlyLabel" hidden><input name="chatOnly" type="checkbox" checked>只共享聊天，不授权项目文件</label></div>'+
    '<div class="create-grid" id="individual">'+Object.keys(sides).map(sideForm).join('')+'</div>'+
    '<div id="bothFolder">'+folderBox('项目目录','common')+'</div><div id="projectData" hidden>'+pathLists()+'</div>'+
    '<div id="desktopGuide"><div class="guide-status"><span id="desktopNote" role="status">正在读取项目…</span>'+
    '<button type="button" class="link" id="reloadProjects">刷新项目</button></div></div>'+
    '<details id="projects"><summary>选择已有项目</summary><div class="create-grid">'+
    '<div id="codexPick">'+projectList(catalog.codex,"codex")+'</div>'+
    '<div id="agyPick">'+projectList(catalog.agy,"agy")+'</div></div>'+
    '<button type="button" class="link" id="reloadAgy" hidden>刷新项目</button></details>'+
    '<div class="toggles" id="folderPrefs"><label><input name="mkdir" type="checkbox" checked>缺少时创建目录</label>'+
    '<label id="autoRegister"><input name="register" type="checkbox" checked>自动登记 Antigravity 项目</label></div>'+
    '<div class="create-grid" id="accessRow">'+Object.keys(sides).map(s=>select(names[s]+' 协作权限',s+'Access',grants)).join('')+'</div>'+
    '<p class="minor" id="accessHint">仅约束插件协作。外部命令仍受原生客户端权限管理。</p>'+
    '<div class="create-grid">'+select('默认牵头方','lead',sides)+select('协商方式','mode',collaborationModes)+'</div>'+
    '<details class="advanced"><summary>高级设置</summary><div id="fileOptions">'+
    select('文件交接策略','handoff',policies)+area('允许跨目录交接的文件 · 每行一个相对路径','deliverables','',false)+
    area('只读区域 · 每行一个相对路径','zones','',false)+
    '<p class="hint">跨目录仅交接清单内的文件。Office 文档使用修订副本。</p></div>'+
    '<div class="create-grid">'+Object.keys(sides).map(s=>'<div id="'+s+'ModelBox">'+modelInput(s,info.models[s])+'</div>').join('')+'</div>'+
    '<div id="openCwdLabel"><label><input type="checkbox" name="openChat" checked>打开新建的 Codex 聊天，首次协作时核对同目录桌面项目</label></div></details>'+
    '<details id="firstSection"><summary>首个任务（可选）</summary>'+area('共同目标和验收条件','first','',false)+'</details>'+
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
            await refresh();await viewTab('tasks');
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
    $('firstSection').hidden=true; f('confirm').required=false;f('confirm').parentElement.hidden=true;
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
    $('creationHint').textContent=edit?'更换聊天或重新生成时，可选择归档或删除旧共享记录。':(both?'已有聊天保留原名，确认编号后再配对。':
      '新聊天会收到一条待命消息。配对通过后才启动首个任务。');
    $('creationHint').title='本机共享历史 · '+folderText(lib.data);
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
      $('desktopNote').textContent=active?'已匹配 Codex 项目 · '+active.name:info.supportsProjects===false?'项目列表暂不可用，提交时将再次核对。':
        count>1?'同目录存在多个项目，请指定 Codex 项目。':
        '新项目先在 Codex 按 Ctrl + O 添加文件夹，再刷新项目。';
      $('desktopGuide').classList.toggle('matched',!!active);
    }
    if(!only){
      const conflict=Object.keys(sides).some(side=>!f(side+'Project').value&&catalog[side].filter(
        p=>sameFolder(p.path,f(shared?'common':side+'Root').value)).length>1);
      if(conflict)$('projects').open=true;
      $('projects').querySelector('summary').textContent=conflict?'请核对同目录项目':'选择已有项目';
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
    if(room?.tasks?.some(t=>taskSpec(t).auto))await viewTab('tasks');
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
