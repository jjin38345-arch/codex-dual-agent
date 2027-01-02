'use strict';
let projectState={},drawing=0,homeScroll=0,navRun=0;
const savedViews=new Map();
const viewKey=(id,epoch,t)=>id+'/'+epoch+'/'+t;
const sleepUI=ms=>new Promise(done=>setTimeout(done,ms));
function keepView(){
  if(tab==='home')homeScroll=$('view').scrollTop;
  if(!room||room.id!==rid)return;
  storeDraft();
  const scroll=projectState.search?projectState.stream:$('view').scrollTop;
  savedViews.set(viewKey(rid,room.epoch,tab),{...projectState,search:false,scroll});
}
function beginNavigation(id,next,options={}){
  keepView();
  const oldWatch=watchController;
  watchController=null;
  oldWatch?.abort();
  closeSpaceMenu();hideDrawer();
  if($('dialog').open)$('dialog').close();
  clearTimeout(toastTimer);$('toast').hidden=true;
  pairRun++;waiting++;historyRun++;historyRows=[];composing=false;
  rid=id;room=null;tab=next;
  const selected=space(id);
  const old=savedViews.get(viewKey(rid,selected?.epoch,tab));
  projectState={section:'files',offset:0,query:'',task:'',step:'',...old,...options};
  if(options.section||options.task){projectState.scroll=0;projectState.offset=0;projectState.query=''}
  if(options.section){projectState.task=options.task||'';projectState.pendingOnly=!!options.pendingOnly}
  if(options.task)projectState.step=options.task;
  if(id)archived=selected?.state==='archived';
  restoreDraft();
  $('send').disabled=!!unsure.get(id)?.pending;
  $('tools').hidden=true;$('tabs').hidden=!id;$('compose').hidden=true;
  $('boardFilter').hidden=tab!=='home';
  $('subtitle').hidden=true;
  $('workspace').dataset.tab=tab;
  $('app').dataset.page=tab;
  $('right').hidden=true;$('filters').hidden=true;
  $('right').replaceChildren();invalidateView($('right'));
  attention('');
  $('pageTitle').textContent=selected?.name||(next==='settings'?'设置':'工作台');
  $('pageTitle').title=$('pageTitle').textContent;
  $('crumb').hidden=next==='home';
  $('quickTask').hidden=true;
  document.querySelectorAll('[data-tab]').forEach(b=>{
    if(b.tagName!=='BUTTON')return;
    const current=b.dataset.tab===tab;
    b.classList.toggle('selected',current);
    if(current)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current');
  });
  document.title=$('pageTitle').textContent+' · Dual Agent';
  drawSpaces();
  if(next!=='settings')loading();
  if(document.activeElement===document.body)$('pageTitle').focus({preventScroll:true});
}
async function home(reason=''){
  const gen=++navRun;
  chooser=reason;
  beginNavigation('','home');
  if(lib)renderHome(true);
  await loadSpaces();
  if(gen!==navRun||tab!=='home')return;
  renderHome();
  $('view').scrollTop=homeScroll;
}
async function list(use){
  if(!use)return home();
  const gen=++navRun;
  await loadSpaces();
  if(gen!==navRun)return;
  if(!available(use))return home();
  return choose(use);
}
async function choose(id,next='tasks',options={}){
  if(!id)return home();
  const item=space(id);
  if(!item||!available(id))return inform('该项目暂时不可用，请刷新。');
  if(options.expect&&options.expect.epoch!==item.epoch)return inform('原配对已更新，请查看当前进度。');
  const gen=++navRun;
  beginNavigation(id,next,options);
  try{
    if(!await refresh(next==='chat'&&projectState.scroll==null,true))return;
    if(gen!==navRun||rid!==id||!room)return;
    const selected=options.expect&&taskById(options.expect.task);
    if(options.expect&&(!selected||selected.rev!==options.expect.rev||room.epoch!==options.expect.epoch)){
      await home();return inform('原提醒已更新，未执行任何操作。');
    }
    if(options.task){
      $('task-'+options.task)?.scrollIntoView({block:'nearest'});
    }else if(projectState.scroll!=null)$('view').scrollTop=projectState.scroll;
    watch(waiting);
  }catch(error){
    if(gen!==navRun||error.stale)return;
    if(!error.connection){
      paint($('view'),empty(error.message)+btn('refresh','刷新'),{reset:true});
    }
    throw error;
  }
}
async function viewTab(next,params={}){
  if(next==='settings')return settingsPage();
  if(!rid)return home();
  return choose(rid,next,params);
}
function drawConnection(){
  const c=room.connection;
  const attention=!c.bound||Object.values(c.channels).some(x=>x.uncertain||x.hold||x.needsIdle||x.probe==='mismatch'||x.activity==='user');
  $('pairStatus').classList.toggle('attn',room.state==='active'&&attention);
  $('pairStatus').title=attention?'有待核对事项，打开配对与权限':'配对与权限';
}
function header(){
  $('tools').hidden=false;
  $('pageTitle').textContent=room.name;
  $('pageTitle').title=room.name;
  const live=room.state==='active',paused=room.state==='paused';
  $('pause').hidden=!(live||paused);
  const caption=paused&&room.tasks?.some(t=>t.repair)?'恢复会话':paused?'恢复':'暂停';
  $('pause').setAttribute('aria-label',caption);$('pause').title=caption;
  $('pause').classList.toggle('resume',paused);
  paint($('pause'),glyph(paused?'play':'pause')+'<span>'+caption+'</span>');
  $('unarchive').hidden=room.state!=='archived';
  $('quickTask').hidden=!live||!room.connection.bound||!!room.editPending;
  drawConnection();
  const warnings=[];
  if(room.editPending)warnings.push('编辑待应用。请在配对与权限中查看或撤回草稿。');
  if(paused)warnings.push('协作已暂停，原聊天中已启动的操作可能仍在运行。');
  if(room.state==='unbound')warnings.push('已取消配对，原聊天与共享历史保留。');
  if(room.state==='archived')warnings.push('此会话已归档，已停止同步和派单。');
  if(live&&!room.connection.bound)warnings.push('配对记录不一致，请先检测配对。');
  if(live&&!room.relay?.agentapi)warnings.push('Antigravity 消息通道待连接，待办将保留。');
  if(live&&room.issues)warnings.push(...Object.values(room.issues));
  attention(warnings.join(' '));
}
async function refresh(bottom=false,reset=false){
  if(!rid)return tab==='settings'?reloadSetting(settingsGroup):home();
  const draw=++drawing;
  const current=space(rid);
  if(!current)return home();
  const epoch=room?.epoch??current.epoch;
  const {task,offset,section,withdrawn,query,pendingOnly}=projectState;
  const args={epoch,view:tab,task,offset,section,withdrawn,query,pendingOnly};
  let snap;
  try{snap=await api('roomView',args)}
  catch(e){
    if(e.stale||e.connection)throw e;
    await loadSpaces();
    if(draw!==drawing||tab==='home')return;
    if(!available(rid))return home();
    if(epoch!==space(rid)?.epoch){
      const id=rid;
      await choose(id,tab);return inform('配对或权限已更新，已切换至新版本。');
    }
    throw e;
  }
  if(draw!==drawing||snap.id!==rid||snap.epoch!==epoch)return;
  const previous=room;
  room=snap;
  if(tab==='tasks'&&room.current)projectState.task=room.current;
  header();
  if(tab==='chat'){
    if(!projectState.search||reset)renderChat(reset,bottom);
  }else if(tab==='tasks')renderTasks(reset);
  else if(tab==='library')renderLibrary(reset);
  if(!reset&&canMove()&&previous&&previous.id===room.id){
    const changed=room.tasks?.some(task=>previous.tasks?.some(old=>old.id===task.id&&old.stage!==task.stage));
    if(changed){
      const card=$('view').querySelector('.task-intro');
      card?.animate([{opacity:.7,transform:'translateY(3px)'},{opacity:1,transform:'none'}],
        {duration:160,easing:'ease-out'});
    }
  }
  return true;
}
async function watch(n){
  while(waiting===n&&room){
    if(document.hidden||offline||busy||$('dialog').open||composing){
      await sleepUI(1100);continue;
    }
    try{
      const res=await api('watch',{signature:room.signature});
      if(waiting!==n)return;
      if(res.removed){drafts.delete(rid);return home()}
      if(res.changed&&!document.hidden){
        if($('dialog').open||composing||busy){await sleepUI(700);continue}
        await refresh();
        if(waiting===n&&!menuTarget)await loadSpaces();
      }
    }catch(error){
      if(waiting!==n||error.stale)return;
      if(error.connection)showOffline(error);
      else await loadSpaces().catch(()=>{});
      await sleepUI(3500);
      if(waiting===n&&!document.hidden)try{await refresh()}catch{}
    }
  }
}
async function mutate(name,params){
  const id=rid,gen=waiting;
  const result=await api(name,{...params,requestId:params.requestId||requestId()});
  if(gen!==waiting||id!==rid)return result;
  try{
    await loadSpaces();
    if(gen!==waiting||id!==rid)return result;
    if(!available(id))await home();
    else if(room.epoch!==space(id).epoch)await choose(id,tab);
    else await refresh();
  }catch(err){
    if(!err.stale)inform('已提交，刷新暂时中断。请勿重复提交。');
  }
  return result;
}
function permissions(){
  const live=['active','paused'].includes(room.state);
  const label={active:room.connection.bound?'已配对':'待核对',paused:'协作已暂停',unbound:'已取消配对',archived:'已归档'};
  const lines=room.peers.map(p=>'<section class="grant"><div class="row"><div class="who">'+avatar(p.side)+'<b>'+names[p.side]+
    '</b></div>'+tag(grants[room.access[p.side]])+'</div><p class="preserve">'+esc(folderText(p.root)||'仅聊天')+'</p>'+
    '<small>会话　'+esc(p.session.slice(0,8))+'</small></section>').join('');
  dialog('配对与权限','<div class="row"><strong>'+esc(room.name)+'</strong>'+tag(label[room.state])+'</div><div class="grants">'+lines+'</div>'+
    taskInfo('默认牵头',names[room.lead])+taskInfo('协商方式',collaborationModes[room.mode])+taskInfo('文件交接',policies[room.handoff])+
    taskInfo('只读区域',room.readonly?.map(fileText).join('、'))+taskInfo('交接清单',room.deliverables?.map(fileText).join('、'))+
    '<p class="hint">权限只约束插件协作，原生客户端的授权保持不变。</p><div class="actions action-footer">'+
    (live?btn('pairCheck','检测配对',rid,'primary')+btn('editRoom','编辑共享会话',rid):'')+
    btn('syncInfo','同步详情')+btn('doctor','连接诊断')+'</div>');
}

async function action(op,key){
  if(op==='home')return home();
  if(op==='recoverDraft')return recoverDraft();
  if(op==='latest'){
    $('dialog').close();
    if(!rid)return home();
    await loadSpaces();
    return available(rid)?choose(rid,'tasks'):home();
  }
  if(op==='project'){
    const selected=space(key);
    const task=selected?.issues?.[0]?.task||selected?.focus?.root;
    if(selected?.unread)await changeSpace(selected,'unread',{value:false});
    return choose(key,'tasks',{task:task||''});
  }
  if(op==='gotoChat')return choose(key,'chat');
  if(op==='issueGroup'||op==='issueList')return issueGroup(key,op==='issueList');
  if(op==='openIssue')return openIssue(key);
  if(op==='expandProject')return expandProject(key);
  if(op==='permissions')return permissions();
  if(op==='notifications')return notifications();
  if(op==='noticeEntry')return noticeEntry(key);
  if(op==='alertSettings')return settingsPage('alerts');
  if(op==='selectTask')return viewTab('tasks',{task:key});
  if(op==='step'){
    projectState.step=projectState.step===key?'':key;
    return renderTasks();
  }
  if(op==='taskDetail')return taskDetail(key);
  if(op==='newTask')return newTask();
  if(op==='pickTask')return taskList(room.offset||0);
  if(op==='taskFilter')return taskList(0,$('taskFilter').value.trim());
  if(op==='taskList')return taskList(Number(key),$('taskFilter').value.trim());
  if(op==='history'||op==='related')return beginSearch(key||'');
  if(op==='endSearch')return endSearch();
  if(op==='chat'||op==='tasks')return viewTab(op);
  if(op==='pendingFiles')return viewTab('library',{section:'files',task:key,pendingOnly:true});
  if(op==='libraryTab'||op==='taskFiles'||op==='decisions'){
    return viewTab('library',{section:op==='decisions'?'decisions':op==='taskFiles'?'files':key,task:op==='taskFiles'?key:''});
  }
  if(op==='openDeliveries')return deliveries(Number(key)||0);
  if(op==='libraryQuery')return searchAssets();
  if(op==='clearFilter'){projectState.task='';return searchAssets()}
  if(op==='libraryOffset'){projectState.offset=Number(key);return refresh(false,true)}
  if(op==='versions')return versionList(key);
  if(op==='versionPage')return versionList(versionPath,Number(key));
  if(op==='refresh'){
    $('refresh').classList.add('turn');
    try{
      if(tab==='settings')return refreshSettings();
      await loadSpaces();
      if(rid&&room)await refresh();else if(rid)await choose(rid,tab);else renderHome();
    }finally{setTimeout(()=>$('refresh').classList.remove('turn'),300)}
    return;
  }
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
  if(op==='group')return settingsPage(key);
  if(op==='reloadSetting')return reloadSetting(key);
  if(op==='analyzeStorage')return analyzeStorage();
  if(op==='backupSettings'){
    const b=sysInfo.backup;
    dialog('备份设置',folderBox('备份位置','target','选择独立的本地文件夹',true)+
      '<label>保留快照数（1–30）<input type="number" required min="1" max="30" step="1" name="keep" value="'+b.keep+'"></label>'+
      '<p class="hint">更改位置会迁移现有快照并校验，成功后移除旧位置的插件备份。共享会话目录保持不变。减少份数后可手动清理，或等下一次升级成功。</p>',
      '保存设置',async a=>{
        $('ok').textContent='正在校验…';
        const result=await api('backupConfigure',{target:a.target.trim(),keep:Number(a.keep),confirm:true,proof:b.proof});
        await reloadSetting('storage');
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
      await reloadSetting('storage');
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
          lib.data=result.data;await reloadSetting('storage');
          dialog('迁移完成','<p>已切换到 '+esc(folderText(result.data))+'</p><p class="hint">已校验 '+result.files+' 个文件，原目录保留。</p>');
        });
      });
    if(!store)$('dialogform').elements.target.value=folderText(updateInfo.localDir);
    syncPathControls();
    return;
  }
  if(op==='checkUpdate'){
    inform('正在核对 GitHub 发布与本地安装包…');
    const result=await saveSetting('updates','updateCheck',{});
    return inform(result.message);
  }
  if(op==='applyUpdate'){
    const c=updateInfo.candidate;
    return dialog('更新到 '+c.version,'<p>来源　'+esc(c.source==='local'?folderText(updateInfo.localDir):updateInfo.repo)+'</p><p class="minor">SHA-256　'+esc(c.sha)+'</p><p>将备份并更新两个插件。完成后请重新加载插件，并按宿主提示核对钩子变更。</p>','安装更新',async()=>{
      await saveSetting('updates','updateApply',{confirm:true,sha:c.sha});
      dialog('已启动更新','<p>更新进程将在本机校验安装包并备份。请稍后重新打开设置查看结果。</p>');
    });
  }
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
    return choose(key);
  }
  if(op==='pair'){hideDrawer();return createDialog()}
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
  if(op==='pause'){
    if($('pause').disabled||!room)return;
    if(room.state==='paused'&&room.tasks?.some(t=>t.repair?.canExecute)){
      return dialog('恢复整个会话','<p>此操作会恢复会话中原有的任务。只继续当前主任务，请返回任务卡点击「恢复并执行」。</p>',
        '恢复整个会话',()=>mutate('room_control',{action:'resume'}));
    }
    $('pause').disabled=true;
    try{await mutate('room_control',{action:room.state==='paused'?'resume':'pause'})}
    finally{$('pause').disabled=false}
    return;
  }
  if(op==='decide')return dialog('新增项目决策',area('记录双方需要遵循的选择与限制','text'),'保存',a=>mutate('room_control',{action:'decision',...a}));
  if(op==='invalidate')return dialog('撤回项目决策','<p>保留记录，恢复上下文时不再引用该决策。</p>','撤回',()=>mutate('room_control',{action:'invalidate',decision:Number(key)}));
  if(op==='showFileHistory'){$('fileHistory').checked=true;return historyPage()}
  if(op==='more'||op==='back')return historyPage(Math.max(0,historyIndex+(op==='more'?1:-1)));
  if(op==='read')return showText(key);
  if(op==='part'){const [seq,off]=key.split(':');return showText(seq,Number(off))}
  if(op==='verify'){
    const d=await api('room_search',{evidence:key});
    return dialog(d.verified?'原件校验通过':'原件不可用或已变更','<p>'+esc(key)+'</p><p class="minor">SHA-256　'+esc(d.hash)+'</p>');
  }
  if(op==='taskExecute'||op==='taskRepair')return recoverTask(op,key);
  const t=taskById(key);if(!t)return;
  if(op==='taskReturn')return dialog('恢复此任务','<p>保留当前分工和进度。请先核对上次的外部操作，避免重复运行。</p>',
    '恢复此任务',()=>mutate('taskReturn',{task:t.id,rev:t.rev,confirm:true}));
  const run=a=>mutate('room_task',{task:t.id,rev:t.rev,action:op,...a});
  if(op==='takeover')return dialog('人工接管','<p>暂停该任务和相关步骤，撤销原写入资格。随时可以交回。</p>','接管任务',run);
  if(op==='retry')return dialog('恢复执行','<p>请核实阻塞已解决或已决定继续返工。</p>','恢复任务',run);
  if(op==='approve'){
    const assigned=room.tasks.filter(s=>s.parent===t.id&&s.stage==='waiting');
    return dialog('批准方案 v'+t.rev,'<p class="preserve">'+esc(t.proposal)+'</p>'+
      (assigned.length?'<h3>本版执行人</h3>'+assigned.map(s=>taskInfo(names[s.owner],s.text)+
        (s.limits?.[s.owner]?'<p class="limit-note">'+esc(s.limits[s.owner])+'</p>':'')).join('')+
      '<p class="hint">指定分工保持不变。自主分配的步骤在开工前确认能力不足时，可在原范围内转交另一端一次。范围或预算变化需重新批准。</p>':''),
      '批准这一版',()=>run({adaptive:true}));
  }
  if(op==='cancel')return dialog('取消任务','<p>'+esc(t.text)+'</p>','取消任务',run);
  if(op==='assign'){
    const other=t.owner==='codex'?'agy':'codex';
    const reason=(t.repair?.options||t.limits)?.[other];
    if(reason)return dialog('暂时无法交接',taskInfo('当前执行人',names[t.owner])+
      '<p class="limit-note">'+esc(reason)+'</p><p class="hint">未改变分工。请核对这一步的授权和原聊天环境。</p>'+
      '<div class="actions">'+(t.repair?btn('taskRepair','一键修复',t.id+'/'+t.repair.stamp,'primary'):'')+
      btn('permissions','配对与权限')+btn('close','关闭')+'</div>');
    return dialog('更换执行人',taskInfo('执行人',names[t.owner]+' → '+names[other])+
      '<p class="hint">仅转交当前步骤。原执行人的写入资格立即失效，牵头方不变。</p>',
      '交给 '+names[other],()=>run({owner:other}));
  }
  if(op==='transfer'){
    const other=t.lead==='codex'?'agy':'codex';
    return dialog('转交牵头',taskInfo('牵头方',names[t.lead]+' → '+names[other])+
      '<p class="hint">只变更协调和汇总结果的人。各步骤的执行人保持不变。</p>',
      '转交牵头',()=>run({lead:other}));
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
  }catch(err){report(err)}
});

document.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&!$('dialog').open&&tab==='chat'&&projectState.search&&!e.isComposing)endSearch();
});
$('dialog').addEventListener('close',()=>{
  if(!$('dialog').open&&tab==='home'&&lib)renderHome();
});
function updateBoard(){
  if(document.hidden||!lib||busy||offline||menuTarget||$('dialog').open||composing)return;
  if(tab==='home'&&($('view').querySelector('.quicklook')||!window.getSelection().isCollapsed))return;
  loadSpaces().then(()=>{if(rid&&!available(rid))return home()}).catch(report);
}
window.addEventListener('focus',updateBoard);
setInterval(updateBoard,15000);
async function boot(){
  const fragment=new URLSearchParams(loc.hash.slice(1));
  const ticket=fragment.get('ticket');
  let entry;
  if(!window.dualEmbed){
    if(ticket){
      history.replaceState(null,'',location.pathname+location.search);
      const grant=await endpoint('/exchange',{ticket});
      token=grant.session;
      entry=grant.entry;
      try{sessionStorage.setItem('dual-panel',token)}catch{}
    }else if(!window.sidecar&&!sidecarToken){
      try{token=sessionStorage.getItem('dual-panel')||''}catch{}
    }
  }
  loading();
  if(fragment.get('event')){
    await home();
    return noticeEntry(fragment.get('event'));
  }
  if(window.dualEmbed||window.sidecar||sidecarToken){
    entry=await api('roomRoute',{side:'agy',session:window.sidecar?.conversationId||''});
  }
  if(entry&&entry.state!=='home'){
    if(!entry.room)return home(entry.state);
    await loadSpaces();
    if(space(entry.room)?.epoch!==entry.epoch)return home('choose');
    return choose(entry.room,'chat');
  }
  return home();
}
boot().catch(err=>{
  if(err.stale)return;
  if(err.connection)showOffline(err);
  paint($('view'),empty(err.message)+btn('refresh','重试'),{reset:true});
});
