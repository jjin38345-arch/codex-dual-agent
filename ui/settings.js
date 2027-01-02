'use strict';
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
  if(!b||b.error)return setting('升级备份',b?.error||'请重新加载新版服务。',btn('reloadSetting','刷新','storage'));
  const recent=b.latest?' · 最近备份 '+dt(b.latest):' · 下次升级时创建';
  return setting('共享库快照',b.count+' 份 · 占用 '+bytes(b.bytes)+' · 去重节省 '+bytes(b.saved)+recent,tag('保留 '+b.keep+' 份'))+
    setting('备份位置',folderText(b.path),btn('backupSettings','备份设置'))+
    setting('过期快照','可清理 '+b.remove+' 份 · 预计释放 '+bytes(b.reclaim)+'。始终保留当前回滚所需的快照。安装成功后自动清理。',
      b.remove||b.reclaim?btn('backupClean','立即清理'):tag('无需清理'));
}
function storageMarkup(s){
  return storageRows(s)+
    setting('本地存储位置',folderText(s.data),btn('location','更改位置'))+
    setting('迁移保护',s.busy?'正在使用文件或执行任务，请在空闲时迁移。':'复制校验后再切换目录。旧目录会保留，私有历史不会上传。',tag('已开启'))+
    backupRows(s.backup)+
    (s.previous?setting('上次存储位置',folderText(s.previous)):'');
}
function updatesMarkup(u){
  const c=u.candidate;
  return setting('Dual Agent　v'+u.version,'GitHub · '+u.repo,btn('checkUpdate','↻ 检查更新','','quiet'))+
    setting('更新渠道','稳定版只接收正式版本。测试版包含预发布版本，切换渠道不会降级。',
      '<select id="channel" aria-label="更新渠道">'+options({stable:'稳定版 (Stable)',beta:'测试版 (Beta)'})+'</select>')+
    setting('启动时自动检查更新','启用后每 12 小时最多检查一次公开版本。不会自动安装或发送聊天内容。',
      '<label class="toggle"><input id="autoCheck" type="checkbox" aria-label="自动检查更新" '+(u.autoCheck?'checked':'')+'><span></span></label>')+
    setting('本地发布目录',folderText(u.localDir)||'未指定。可选择包含 ZIP 和同名 .sha256 的可信文件夹。',btn('localDir','设置目录'))+
    setting('最近检查',u.checked?dt(u.checked)+'　'+u.message:'尚未检查。请点击上方检查更新。')+
    (c?setting('可用版本 v'+c.version,(c.source==='local'?'本地包':'GitHub Releases')+' · '+bytes(c.size)+'\n'+c.notes,
      btn('applyUpdate','一键更新到 '+c.version,'','primary')):'')+
    (u.job?.detail?setting('更新状态',u.job.detail,btn('reloadSetting','刷新','updates')):'');
}
function noticeMarkup(alerts){
  return setting('系统提醒','仅在需要你决定、出现无法自动恢复的问题或主任务首次验收通过时提醒。不会给聊天发指令。',
      '<label class="toggle"><input id="userAlerts" aria-label="系统提醒" type="checkbox" '+(alerts.enabled?'checked':'')+'><span></span></label>')+
    setting('隐私','系统横幅不显示项目名称、对话内容和路径。点击提醒只打开当前记录。')+
    setting('工作台记录','系统不支持通知、开启勿扰或后台已退出时，请回到工作台查看最新进度。旧提醒不会集中补发。',
      btn('notifications','提醒记录'));
}
const settingGroups={storage:'本地存储',updates:'版本与更新',alerts:'智能提醒'};
const settingCalls={storage:'storage',updates:'updates',alerts:'notificationPrefs'};
const settingQuery=()=>$('filterSettings').value.trim().toLowerCase();
function selectSettings(group){
  settingsGroup=group;
  $('filterSettings').value='';
  for(const button of $('view').querySelectorAll('[data-do="group"]')){
    const current=button.dataset.key===group;
    button.classList.toggle('selected',current);
    button.setAttribute('aria-pressed',String(current));
  }
  filterSettings();
  $('view').scrollTop=0;
}
function filterSettings(){
  const text=settingQuery();
  let matches=0;
  for(const section of $('view').querySelectorAll('.settingslist')){
    const group=section.dataset.group;
    if(!text&&group!==settingsGroup){section.hidden=true;continue}
    // Search covers all three sections. Opening one section on its own
    // never waits for, or starts, a scan of an unrelated section.
    if(!section.dataset.state)reloadSetting(group);
    let n=0;
    for(const row of section.querySelectorAll('.setting')){
      row.hidden=!!text&&['ready','saving'].includes(section.dataset.state)&&!row.textContent.toLowerCase().includes(text);
      if(!row.hidden)n++;
    }
    section.hidden=!!text&&!n;
    matches+=n;
  }
  $('noSettings').hidden=!text||matches>0;
}
function settingsPage(group=settingsGroup){
  if(tab==='settings'&&$('filterSettings')){
    if($('dialog').open)$('dialog').close();
    hideDrawer();
    selectSettings(group);
    return;
  }
  navRun++;
  beginNavigation('','settings');
  const nav='<div class="settingsbar"><div class="sectiontabs">'+Object.entries(settingGroups).map(([id,title])=>
    btn('group',title,id,'')).join('')+'</div><input id="filterSettings" type="search" aria-label="搜索设置" placeholder="搜索设置…"></div>';
  const sections=Object.keys(settingGroups).map(id=>'<section class="settingslist" id="settings-'+id+
    '" data-group="'+id+'" hidden></section>').join('');
  paint($('view'),'<div class="settingspage">'+nav+sections+
    '<p id="noSettings" class="empty" role="status" hidden>没有匹配的设置</p></div>',{reset:true});
  $('filterSettings').oninput=filterSettings;
  selectSettings(group);
}
function refreshSettings(){
  if(!$('filterSettings'))return settingsPage();
  for(const section of $('view').querySelectorAll('.settingslist')){
    if(section.dataset.state==='saving')continue;
    if(section.hidden&&!settingQuery()){
      settingsRuns.delete(section);
      delete section.dataset.state;
    }
    else reloadSetting(section.dataset.group);
  }
}
function showSetting(group,result){
  const section=$('settings-'+group);
  if(group==='storage'){
    sysInfo=result;
    section.innerHTML=storageMarkup(result);
    bindStorage();
  }else if(group==='alerts'){
    section.innerHTML=noticeMarkup(result);
    bindAlerts();
  }else{
    updateInfo=result;
    section.innerHTML=updatesMarkup(result);
    bindUpdates(result);
  }
  section.dataset.state='ready';
}
const settingsRuns=new WeakMap();
async function reloadSetting(group){
  const section=$('settings-'+group);
  if(!section||tab!=='settings'||section.dataset.state==='saving')return;
  const run={};
  settingsRuns.set(section,run);
  const valid=()=>tab==='settings'&&section.isConnected&&settingsRuns.get(section)===run;
  section.dataset.state='loading';
  section.innerHTML='<div class="setting" role="status"><p>正在读取'+settingGroups[group]+'…</p></div>';
  try{
    const result=await api(settingCalls[group]);
    if(!valid())return;
    showSetting(group,result);
  }catch(error){
    if(!valid()||error.stale)return;
    section.dataset.state='error';
    section.innerHTML=setting('暂时无法读取'+settingGroups[group],error.message,btn('reloadSetting','重试',group));
  }
  filterSettings();
}
async function saveSetting(group,action,values){
  const section=$('settings-'+group);
  if(section.dataset.state!=='ready')throw new Error('请等当前设置保存完成。');
  section.dataset.state='saving';
  const controls=section.querySelectorAll('input,select,button');
  for(const control of controls)control.disabled=true;
  try{
    const result=await api(action,values);
    if(section.isConnected){
      showSetting(group,group==='storage'?{...sysInfo,...result}:result);
      filterSettings();
    }
    return result;
  }finally{
    section.dataset.state='ready';
    for(const control of controls)control.disabled=false;
  }
}
function bindStorage(){
  $('smartStorage').onchange=async e=>{
    const target=e.target,enabled=target.checked;
    try{
      await saveSetting('storage','storagePolicy',{policy:enabled?'smart':'manual'});
      inform(enabled?'空闲时自动精简':'仅在你确认后精简');
    }catch(error){target.checked=!enabled;report(error)}
  };
}
function bindAlerts(){
  $('userAlerts').onchange=async e=>{
    const target=e.target,enabled=target.checked;
    try{
      await saveSetting('alerts','notificationPrefs',{enabled});
      inform(enabled?'已开启系统提醒':'仅保留工作台记录');
    }catch(error){target.checked=!enabled;report(error)}
  };
}
function bindUpdates(u){
  $('channel').value=u.channel;
  $('channel').onchange=e=>setPrefs({channel:e.target.value}).catch(error=>{e.target.value=u.channel;report(error)});
  $('autoCheck').onchange=e=>setPrefs({autoCheck:e.target.checked}).catch(error=>{e.target.checked=u.autoCheck;report(error)});
}
function setPrefs(values){
  return saveSetting('updates','updatePrefs',values);
}

function storageRows(s){
  const b=s.backup,smart=s.policy==='smart',last=s.last||{};
  const available=s.disk?.free==null?'空间暂不可用':'磁盘剩余 '+bytes(s.disk.free);
  const lastCheck=last.at?'上次'+(last.manual?'精简':'检查')+' '+dt(last.at)+
    (last.freed?' · 已释放 '+bytes(last.freed):'')+(last.skipped?' · 跳过 '+last.skipped+' 份':''):'尚未检查';
  return '<div class="setting capacity"><div><small>共享库与升级备份</small><strong>'+
    bytes(s.bytes+(b?.bytes||0))+'</strong><p>'+s.rooms+' 个会话 · 共享库 '+bytes(s.bytes)+
    (b?.error?' · 备份未计入':' · 升级备份 '+bytes(b?.bytes||0))+'</p><small class="'+(s.disk?.low?'capacity-low':'')+'">'+
    (s.disk?.low?'可用空间偏低 · ':'')+available+'</small></div><div class="actions">'+
    btn('analyzeStorage','分析空间','','primary')+'</div></div>'+
    setting('智能精简',(smart?'空闲时自动核对已验收的大文件和生成物。':'仅检查，精简前由你确认。')+
      '原件一致才移除会话副本，保留版本和哈希。\n'+lastCheck,
      '<label class="toggle"><input id="smartStorage" type="checkbox" aria-label="智能精简" '+(smart?'checked':'')+'><span></span></label>')+
    (b?.omitted?setting('历史清理记录',b.omitted+' 份已确认永久移除的内容无法从快照恢复。保留版本号和校验值。'):'');
}
function storageBreakdown(title,rows,total){
  if(!rows.length)return '';
  return '<section class="capacity-list"><h3>'+title+'</h3>'+rows.map(row=>
    '<div class="capacity-line"><b>'+esc(row.name)+'</b><span>'+bytes(row.bytes)+'</span>'+
    '<meter aria-label="'+esc(row.name)+' 占用" min="0" max="'+Math.max(1,total)+'" value="'+row.bytes+'"></meter>'+
    '<small>'+(row.reclaim?'可省 '+bytes(row.reclaim):row.busy?'已保护':'保留')+'</small></div>').join('')+'</section>';
}
function storageDetails(s){
  const counts=Object.entries(s.reasons).map(([title,n])=>esc(title)+' · '+n);
  return '<div class="capacity-summary"><small>可释放空间</small><strong>'+bytes(s.reclaim)+'</strong><p>'+
    s.eligible+' / '+s.count+' 份会话副本可精简 · '+s.indexed+' 份已仅存索引</p></div>'+
    storageBreakdown('按项目',s.projects,s.bytes)+storageBreakdown('按文件类型',s.types,s.bytes)+
    '<details class="capacity-check"><summary>保留原因与核对结果</summary><p class="hint">'+counts.join('<br>')+'</p>'+
    '<p class="hint">过期暂存 '+s.cache+' 份（'+bytes(s.cacheBytes)+'），无引用对象 '+s.unreferenced+' 份（'+bytes(s.unreferencedBytes)+
    '），缺少副本 '+s.missing+' 份，无法识别 '+s.unknown+' 项。以上仅列出，不自动删除。'+
    (s.vaultError?'升级备份未能完成检查。':'')+'</p></details>'+
    '<p class="hint">仅移除与项目原件一致的会话副本。保留原件、聊天、版本信息和升级快照。原件若再变化，仅凭索引无法恢复旧内容。</p>';
}
async function analyzeStorage(){
  const marker=waiting;
  dialog('分析本地存储','<p role="status" id="capacityCheck">正在核对文件归属、验收记录与 SHA-256。大文件可能需要一些时间。</p>');
  const target=$('capacityCheck');
  try{
    const data=await api('storageAnalyze');
    if(marker!==waiting||!$('dialog').open||target!==$('capacityCheck'))return;
    dialog('空间分析',storageDetails(data),data.eligible?'精简 '+bytes(data.reclaim):'完成',async()=>{
      if(!data.eligible)return;
      $('ok').textContent='正在复核…';
      const result=await api('storageClean',{confirm:true,proof:data.proof});
      if(tab==='settings')await reloadSetting('storage');
      dialog('精简完成','<div class="capacity-summary"><small>已释放空间</small><strong>'+bytes(result.freed)+
        '</strong><p>已精简 '+result.removed+' 份副本'+(result.skipped?'，跳过 '+result.skipped+' 份。部分文件占用、引用或版本已变化，请重新分析。':'。')+'</p></div>');
    });
  }catch(error){
    if(target===$('capacityCheck'))dialog('暂时无法分析','<p>'+esc(error.message)+'</p>'+btn('analyzeStorage','重新分析','','primary'));
  }
}
