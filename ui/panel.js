'use strict';
// A theme supplied by the host wins. Otherwise follow system changes without a reload.
const preferredDark=matchMedia('(prefers-color-scheme: dark)');
function applyScheme(){
  const el=document.documentElement, explicit=el.dataset.theme;
  let scheme=preferredDark.matches?'dark':'light';
  if(window.sidecar&&el.style.getPropertyValue('--background')){
    // Preload pushes host CSS colors (not a theme name) into the Sidecar document.
    const probe=document.createElement('span');
    probe.hidden=true;probe.style.color='var(--background)';
    document.body.append(probe);
    const rgb=getComputedStyle(probe).color.match(/^rgba?\((\d+),\s*(\d+),\s*(\d+)/);
    probe.remove();
    if(rgb)scheme=(.2126*rgb[1]+.7152*rgb[2]+.0722*rgb[3])<138?'dark':'light';
  }
  el.dataset.scheme=['light','dark'].includes(explicit)?explicit:scheme;
}
new MutationObserver(applyScheme).observe(document.documentElement,{attributes:true,attributeFilter:['data-theme','style']});
preferredDark.addEventListener('change',applyScheme);
applyScheme();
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
function excerpt(value,limit=72){
  const text=String(value||'').replace(/\s+/g,' ').trim();
  if(text.length<=limit)return text;
  return Array.from(text).slice(0,limit).join('').trimEnd()+'…';
}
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
let lib,room,rid='',tab='home',token='',waiting=0,modalAction,toastTimer,busy=false,historyRows=[],historyIndex=0;
const drafts=new Map(),unsure=new Map();
const loc=new URL(location.href);
const sidecarToken=loc.searchParams.get('token');
let reconnecting=null,retryTimer,retryCount=0,offline=false,expiredPanel=false,sessionGeneration=0;
const readonlyCalls=new Set(['list','watch','snapshot','pairLink','pairCheck','room_search','storage','updates','updateStatus','editGet','doctor','workbench','roomRoute','roomView','notificationOpen','notificationHistory','libraryPage']);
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
let watchController;
async function transport(path,params,manual){
  const action=path.slice(5);
  if(window.dualEmbed)return window.dualEmbed(action,params,manual);
  const headers={'Content-Type':'application/json','X-Panel-Visible':document.hidden?'0':'1'};
  if(token)headers.Authorization='Bearer '+token;
  if(sidecarToken&&!window.sidecar?.fetch)headers['X-Sidecar-Token']=sidecarToken;
  const call=window.sidecar?.fetch?.bind(window.sidecar)||window.fetch.bind(window);
  const controller=new AbortController();
  if(action==='watch')watchController=controller;
  let cancelled=false;
  if(action==='watch')controller.signal.addEventListener('abort',()=>{cancelled=watchController!==controller},{once:true});
  const ms=['storageAnalyze','storageClean','storageApply','backupConfigure','backupClean'].includes(action)?1800000:
      ['watch','list','pairLink','snapshot'].includes(action)?30000:120000;
  const timer=setTimeout(()=>controller.abort(),ms);
  try{
    let result;
    try{result=await call(path,{method:'POST',headers,body:JSON.stringify(params),signal:controller.signal})}
    catch{if(cancelled)throw stale();throw failedRequest()}
    if(result.status===401||result.status===403||result.status===410)throw failedRequest(true);
    if([502,503,504].includes(result.status))throw failedRequest();
    let data;
    try{data=await result.json()}catch{if(cancelled)throw stale();throw failedRequest()}
    if(!result.ok){
      if(data.code==='panel_expired'||path==='/exchange')throw failedRequest(true);
      throw new Error(data.error||'无法获取面板数据');
    }
    return data;
  }finally{if(watchController===controller)watchController=null;clearTimeout(timer)}
}
const endpoint=async(path,params={},manual=false)=>{
  const start=sessionGeneration;
  try{
    const data=await transport(path,params,manual);
    if(offline&&start===sessionGeneration&&path==='/api/list')recovered();
    return data;
  }catch(err){
    if(!err.stale&&start===sessionGeneration)showOffline(err);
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
    if(!lib)return home();
    if(!room)return tab==='settings'?refreshSettings():home();
    const id=rid;
    await loadSpaces();
    if(id!==rid)return;
    if(!available(id))return home();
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

const stale=()=>Object.assign(new Error('视图已变化，请核对最新状态。'),{stale:true});
async function api(action,params={}){
  const generation=waiting;
  const args={room:rid,epoch:room?.epoch,...params};
  try{
    const data=await endpoint('/api/'+action,args);
    if(generation!==waiting)throw stale();
    return data;
  }catch(error){
    if(generation!==waiting)throw stale();
    throw error;
  }
}
function report(error){if(!error.stale&&!error.connection)inform(error.message)}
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
  $('dialog').className='';
  $('dialogactions').querySelector('#regenerateRoom')?.remove();
  $('dialogbody').oninput=null;
  $('dialogactions').querySelector('[data-do="close"]').textContent='取消';
  $('dialogtitle').textContent=title;
  $('dialogbody').innerHTML=html;
  syncPathControls();
  $('dialogerror').textContent='';
  $('ok').textContent=ok;
  $('dialogactions').hidden=!ok;
  const generation=waiting,binding=room?.epoch;
  modalAction=action?values=>{
    if(generation!==waiting||room?.epoch!==binding)throw new Error('配对或页面已更新，请重新核对。');
    return action(values);
  }:null;
  if(!$('dialog').open)$('dialog').showModal();
  else $('dialogtitle').focus({preventScroll:true});
  $('dialog').scrollTop=0;
}
$('dialogform').onsubmit=async e=>{
  e.preventDefault();if(!modalAction||busy)return;
  busy=true;$('ok').disabled=true;
  const action=modalAction;
  try{
    const close=await action(Object.fromEntries(new FormData(e.target)));
    if(close!==false&&action===modalAction)$('dialog').close();
  }catch(err){
    if(!err.stale&&action===modalAction&&/任务版本已变化|配对版本已变化|配对或页面已更新/.test(err.message)){
      dialog('版本已变化','<p>其他窗口已更新这项工作。刚才的操作没有执行。</p>'+
        '<div class="actions">'+btn('latest','查看最新任务','','primary')+'</div>');
    }else report(err);
  }
  finally{busy=false;$('ok').disabled=false}
};
const peerNames=['codex','agy'];
function signalPills(link,relay,full=false){
  return peerNames.map(s=>{
    const online=!!link?.[s]&&(s==='codex'||!!relay?.ready);
    const note=online?'在线':'待连接';
    return '<span class="signal-pill '+(online?'on':'')+'" title="'+names[s]+' 插件'+note+'">'+
      '<i aria-hidden="true"></i>'+names[s]+(full?' '+note:'')+'</span>';
  }).join('');
}
function peerView(p){
  const recent=Date.now()/1000-p.hook_seen<180;
  const gaps=p.gaps.map(g=>Array.isArray(g)?g.join('–'):g).join('、');
  return '<div class="peer">'+avatar(p.side)+'<div><strong>'+names[p.side]+'</strong><span class="dot '+(recent?'':'idle')+'"></span><small>'+
    esc(p.model||'等待模型上报')+'</small><small>'+p.synced+' 条 · 已取至 #'+p.read_seq+'</small>'+
    '<small>最近原文　'+dt(p.lastVisible)+'</small><small>已核对 '+(p.volumes?.verified||0)+' / '+(p.volumes?.found||0)+' 份日志'+(p.volumes?.compressed?'（含 '+p.volumes.compressed+' 份压缩卷）':'')+' · 待续读 '+(p.pendingContext||0)+'</small>'+
    '<small>最近钩子　'+dt(p.hook_seen)+'</small></div></div>'+
    (gaps?'<details class="log-gaps"><summary>日志提示 · '+p.gaps.length+' 项</summary><p>步骤编号不连续或内容截断，不能据此判断配对失败。</p>'+esc(gaps)+'</details>':'');
}
function peerBrief(p){
  return '<div class="peer">'+avatar(p.side)+'<div><strong>'+names[p.side]+'</strong>'+
    '<small data-endpoint="'+p.side+'">'+endpointBadge(p.side)+'</small></div></div>';
}
const taskSpec=t=>JSON.parse(t.spec||'{}');
const stepLabel=t=>({method:'方法与协议',env:'项目环境',run:'运行实验',audit:'核查结果',evidence:'核实证据',methods:'方法与结果',discussion:'引言和讨论',first:'独立调查一',second:'独立调查二',spec:'修改边界',tests:'验收设计',implement:'实施',validate:'验证'})[taskSpec(t).key]||t.text.slice(0,18);
const collaborationModes={auto:'自动判断',always:'始终协商',off:'直接执行'};

// Reconcile keyed rows locally. Real input nodes and open details survive background refreshes.
const canMove=()=>!matchMedia('(prefers-reduced-motion: reduce)').matches;
function identityOf(node){
  if(node.nodeType!==1)return '';
  return node.id||node.dataset.stable||(node.dataset.do?node.dataset.do+'|'+(node.dataset.key||''):'');
}
function reconcile(parent,fresh){
  const keyed=new Map();
  for(const child of parent.children){
    const key=identityOf(child);
    if(key)keyed.set(key,child);
  }
  let cursor=parent.firstChild;
  for(const target of [...fresh.childNodes]){
    const key=identityOf(target);
    const existing=key?keyed.get(key):cursor;
    if(!existing||existing.nodeName!==target.nodeName||identityOf(existing)!==key){
      parent.insertBefore(target,cursor);
      continue;
    }
    if(cursor!==existing)parent.insertBefore(existing,cursor);
    cursor=existing.nextSibling;
    if(existing.nodeType!==1){
      if(existing.nodeValue!==target.nodeValue)existing.nodeValue=target.nodeValue;
      continue;
    }
    const skip=name=>name==='open'&&existing.tagName==='DETAILS'||name==='value'&&document.activeElement===existing;
    for(const a of [...existing.attributes]){
      if(!skip(a.name)&&!target.hasAttribute(a.name))existing.removeAttribute(a.name);
    }
    for(const a of target.attributes){
      if(!skip(a.name)&&existing.getAttribute(a.name)!==a.value)existing.setAttribute(a.name,a.value);
    }
    if(!existing.matches('textarea, input')&&!existing.isEqualNode(target))reconcile(existing,target);
  }
  while(cursor){const next=cursor.nextSibling;cursor.remove();cursor=next}
}
const markupCache=new WeakMap();
function invalidateView(node=$('view')){markupCache.delete(node)}
function paint(node,markup,{reset=false,bottom=false}={}){
  if(!reset&&markupCache.get(node)===markup){
    if(bottom)node.scrollTop=node.scrollHeight;
    return;
  }
  const prev=node.scrollTop;
  const containerTop=node.getBoundingClientRect().top;
  const anchor=!reset&&!bottom&&prev>0?[...node.querySelectorAll('[data-anchor]')].find(el=>el.getBoundingClientRect().bottom>containerTop+8):null;
  const before=anchor?.getBoundingClientRect().top;
  const focused=document.activeElement;
  const fragment=document.createElement('template');
  fragment.innerHTML=markup;
  if(reset)node.replaceChildren(fragment.content);
  else reconcile(node,fragment.content);
  markupCache.set(node,markup);
  if(!reset&&focused?.isConnected&&focused!==document.body&&document.activeElement!==focused){
    focused.focus({preventScroll:true});
  }
  if(bottom)node.scrollTop=node.scrollHeight;
  else if(reset)node.scrollTop=0;
  else if(anchor?.isConnected)node.scrollTop+=anchor.getBoundingClientRect().top-before;
  else node.scrollTop=prev;
}
function loading(node=$('view')){
  invalidateView(node);
  node.innerHTML='<div class="skeleton" role="status" aria-label="正在读取"><i></i><i></i><i></i></div>';
}
const toolButton=(op,key,label,icon,style='icon')=>'<button type="button" class="'+style+'" data-do="'+op+
  '" data-key="'+esc(key)+'" aria-label="'+esc(label)+'" title="'+esc(label)+'">'+glyph(icon)+'</button>';
const lineButton=(op,key,text,icon,style='quiet')=>'<button type="button" class="'+style+'" data-do="'+op+
  '" data-key="'+esc(key)+'">'+glyph(icon)+'<span>'+esc(text)+'</span></button>';
function pageControls(pos,total,count,op){
  if(total<=count)return '';
  return '<div class="pager">'+(pos?btn(op,'上一页',Math.max(0,pos-count)):'')+
    '<span>'+String(pos+1)+'–'+Math.min(total,pos+count)+' / '+total+'</span>'+
    (pos+count<total?btn(op,'下一页',pos+count):'')+'</div>';
}
function attention(message){
  $('notice').hidden=!message;
  if($('notice').textContent!==(message||''))$('notice').textContent=message||'';
}
