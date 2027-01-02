'use strict';
const resources={files:'文件',decisions:'决策',evidence:'证据'};
const resourceAction=(id)=>'<button data-do="libraryTab" aria-pressed="'+(projectState.section===id)+'" data-key="'+id+'">'+resources[id]+'</button>';
function assetRow(f){
  return '<button data-do="versions" class="asset" data-anchor data-stable="file-'+esc(f.path)+'" data-key="'+esc(f.path)+'">'+
    '<span class="project-badge blue">'+glyph('paper')+'</span><span><strong>'+esc(fileText(f.path))+'</strong><small>'+
    esc(names[f.owner]||'')+' · '+dt(f.updated)+(f.task?' · '+esc(f.task):'')+'</small></span>'+
    tag(f.state==='claimed'&&f.expires<Date.now()/1000?'租约到期':f.state)+glyph('chevron')+'</button>';
}
function decisionRow(d){
  return '<article data-anchor class="decision-row" data-stable="decision-'+d.id+'"><header>'+tag(d.valid?'现行':'已撤回')+
    '<small>'+esc(names[d.author])+' · '+dt(d.at)+'</small>'+(d.task?btn('selectTask',d.task,d.task,'link'):'')+'</header>'+
    '<p class="preserve">'+esc(d.text)+'</p><div class="actions">'+
    (d.valid&&room.state==='active'?btn('invalidate','撤回决策',d.id,'link danger'):'')+'</div></article>';
}
function evidenceRow(item){
  return '<div data-anchor class="asset"><span class="project-badge purple">'+glyph('shield')+'</span><span><b>'+
    esc(item.id)+'</b><small>'+esc(names[item.source]||item.source)+' · '+esc(item.origin)+' · '+bytes(item.size)+'</small></span>'+
    btn('verify','核验原件',item.id,'quiet')+'</div>';
}
function renderLibrary(reset=false){
  const p=room.library,s=projectState;
  const content=p.items.map(({files:assetRow,decisions:decisionRow,evidence:evidenceRow})[p.section]).join('');
  const nav='<div class="section-head library-head"><div class="sectiontabs">'+Object.keys(resources).map(resourceAction).join('')+'</div>'+
    (p.section==='decisions'&&room.state==='active'?lineButton('decide','','记录决策','plus'):'')+'</div>';
  const toolbar='<form id="libraryForm"><input type="search" placeholder="搜索'+resources[p.section]+'" aria-label="搜索资料" id="libraryQuery" value="'+esc(s.query)+'">'+
    (p.section==='files'?'<label><input id="pendingOnly" type="checkbox" '+(s.pendingOnly?'checked':'')+'>仅待交接</label>':'')+
    (p.section==='decisions'?'<label><input id="withdrawn" type="checkbox" '+(s.withdrawn?'checked':'')+'>含已撤回</label>':'')+
    btn('libraryQuery','搜索')+'</form>';
  const info='<div class="record-count"><small>共 '+p.total+' 项</small>'+
    (s.task?btn('clearFilter','任务 '+s.task+' ×','','link'):'')+'</div>';
  const blank=p.section==='evidence'?'暂无原件索引':p.section==='files'?(s.pendingOnly?'没有待交接文件':'暂无登记文件'):'暂无项目决策';
  paint($('view'),'<div class="materials">'+nav+'<section class="card">'+toolbar+info+(content||empty(s.query||s.task?'没有符合条件的记录':blank))+
    pageControls(p.offset,p.total,p.pageSize,'libraryOffset')+'</section></div>',{reset});
  $('libraryForm').onsubmit=e=>{e.preventDefault();searchAssets().catch(report)};
  if($('withdrawn'))$('withdrawn').onchange=()=>searchAssets().catch(report);
  if($('pendingOnly'))$('pendingOnly').onchange=()=>searchAssets().catch(report);
}
async function searchAssets(){
  projectState.query=$('libraryQuery').value.trim();
  projectState.withdrawn=!!$('withdrawn')?.checked;
  projectState.pendingOnly=!!$('pendingOnly')?.checked;
  projectState.offset=0;
  return refresh(false,true);
}
let versionPath='';
async function versionList(path,offset=0){
  const data=await api('libraryPage',{section:'versions',path,offset});
  versionPath=path;
  dialog('文件版本','<p class="preserve">'+esc(fileText(path))+'</p>'+
    (data.items.map(v=>'<article class="record"><div class="row"><strong>版本记录 #'+v.id+'</strong><small>'+dt(v.at)+'</small></div>'+
      '<p>'+esc(names[v.owner])+' · '+esc(fileNote(v.note||''))+'</p>'+
      (v.storage?'<p class="hint">'+esc(({full:'有本地副本',project:'仅保留项目索引，原件需重新核对',removed:'已永久清理，仅保留记录',missing:'未找到副本',unknown:'副本待核实'})[v.storage])+
        (v.bytes!=null?' · '+bytes(v.bytes):'')+'</p>':'')+
      '<code class="hash">SHA-256　'+esc(v.hash)+'</code>'+(v.task?btn('related','查看相关记录',v.task,'link'):'')+'</article>').join('')||empty('尚无版本记录'))+
    pageControls(data.offset,data.total,data.pageSize,'versionPage'));
}
