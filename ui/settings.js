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
  if(!b||b.error)return setting('升级备份',b?.error||'请重新加载新版服务。',btn('refresh','刷新'));
  const recent=b.latest?' · 最近备份 '+dt(b.latest):' · 下次升级时创建';
  return setting('共享库快照',b.count+' 份 · 占用 '+bytes(b.bytes)+' · 去重节省 '+bytes(b.saved)+recent,tag('保留 '+b.keep+' 份'))+
    setting('备份位置',folderText(b.path),btn('backupSettings','备份设置'))+
    setting('过期快照','可清理 '+b.remove+' 份 · 预计释放 '+bytes(b.reclaim)+'。始终保留当前回滚所需的快照。安装成功后自动清理。',
      b.remove||b.reclaim?btn('backupClean','立即清理'):tag('无需清理'));
}
async function settingsPage(group=settingsGroup){
  settingsGroup=group;
  beginNavigation('','settings');
  const [storageInfo,releaseInfo,alerts]=await Promise.all([api('storage'),api('updates'),api('notificationPrefs')]);
  if(tab!=='settings')return;
  sysInfo=storageInfo;updateInfo=releaseInfo;
  const s=sysInfo,u=updateInfo,c=u.candidate;
  const groups={storage:'本地存储',updates:'版本与更新',alerts:'智能提醒'};
  const nav='<div class="settingsbar"><div class="sectiontabs">'+Object.entries(groups).map(([id,title])=>
    btn('group',title,id,id===group?'selected':'')).join('')+'</div><input id="filterSettings" type="search" aria-label="搜索设置" placeholder="搜索设置…"></div>';
  const storage='<section class="settingslist" data-group="storage">'+
    setting('本地存储位置',folderText(s.data),btn('location','更改位置'))+
    setting('共享归档',s.rooms+' 个空间 · 数据与附件约 '+bytes(s.bytes))+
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
  const notice='<section class="settingslist" data-group="alerts">'+
    setting('系统提醒','仅在需要你决定、出现无法自动恢复的问题或主任务首次验收通过时提醒。不会给聊天发指令。',
      '<label class="toggle"><input id="userAlerts" aria-label="系统提醒" type="checkbox" '+(alerts.enabled?'checked':'')+'><span></span></label>')+
    setting('隐私','系统横幅不显示项目名称、对话内容和路径。点击提醒只打开当前记录。')+
    setting('工作台记录','系统不支持通知、开启勿扰或后台已退出时，请回到工作台查看最新进度。旧提醒不会集中补发。',
      btn('notifications','提醒记录'))+'</section>';
  paint($('view'),'<div class="settingspage">'+nav+storage+updates+notice+'</div>',{reset:true});
  $('userAlerts').onchange=async e=>{
    const enabled=e.target.checked;
    try{await api('notificationPrefs',{enabled});inform(enabled?'已开启系统提醒':'仅保留工作台记录')}
    catch(error){e.target.checked=!enabled;report(error)}
  };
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
