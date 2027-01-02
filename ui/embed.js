// Native MCP App. Renewal runs through the owning host, never through a chat.
'use strict';
window.dualEmbed=(()=>{
  let index=0,viewKey='',hostOrigin='*',closed=false,starting,renewing,retryAt=0;
  const pending=new Map();
  let ready;
  const keyReady=new Promise(resolve=>ready=resolve);
  const send=payload=>window.parent.postMessage({jsonrpc:'2.0',...payload},hostOrigin);
  const failed=message=>Object.assign(new Error(message),{connection:true});
  function rpc(method,params){
    if(closed)return Promise.reject(failed('面板已关闭，请从侧栏重新打开。'));
    const id=++index;
    return new Promise((resolve,reject)=>{
      const timer=setTimeout(()=>{pending.delete(id);reject(failed('宿主响应超时。'))},
        ['storageAnalyze','storageClean','storageApply','backupClean','backupConfigure'].includes(params?.arguments?.action)?1800000:
        ['pairRepair','pairCheck','pairDeliver'].includes(params?.arguments?.action)?90000:
        method==='ui/initialize'||params?.name==='room_center'?12000:45000);
      pending.set(id,{resolve,reject,timer});
      send({id,method,params});
    });
  }
  const acceptKey=key=>{
    if(!closed&&typeof key==='string'&&key){viewKey=key;retryAt=0;ready(true)}
  };
  window.addEventListener('message',event=>{
    if(closed||event.source!==window.parent||!event.data||event.data.jsonrpc!=='2.0')return;
    const d=event.data;
    if(hostOrigin!=='*'&&event.origin!==hostOrigin)return;
    if(d.method==='ui/notifications/tool-result'){
      acceptKey(d.params?._meta?.viewKey);
    }else if(d.method==='ui/resource-teardown'){
      if(d.id!=null)send({id:d.id,result:{}});
      closed=true;viewKey='';
      for(const job of pending.values()){clearTimeout(job.timer);job.reject(failed('宿主已关闭面板。'))}
      pending.clear();
    }else if(d.method==='ui/notifications/host-context-changed'){
      document.documentElement.dataset.theme=d.params?.theme||'';
    }else if(pending.has(d.id)){
      const job=pending.get(d.id);pending.delete(d.id);clearTimeout(job.timer);
      if(event.origin&&/^https?:\/\//.test(event.origin))hostOrigin=event.origin;
      if(d.error)job.reject(failed('宿主连接已中断。'));else job.resolve(d.result);
    }
  });
  async function connect(){
    if(!starting)starting=rpc('ui/initialize',{protocolVersion:'2026-01-26',appInfo:{name:'Dual Agent',version:'4.4.2'},appCapabilities:{}})
      .then(async info=>{
        document.documentElement.dataset.theme=info.hostContext?.theme||'';
        send({method:'ui/notifications/initialized',params:{}});
        await Promise.race([keyReady,new Promise(resolve=>setTimeout(resolve,6500))]);
      }).catch(err=>{starting=null;throw err});
    return starting;
  }
  const expired=()=>Object.assign(failed('面板授权已过期，请重新连接。'),{expired:true});
  function renew(old,manual=false){
    if(closed||document.hidden)return Promise.reject(expired());
    if(viewKey&&old!==viewKey)return Promise.resolve();
    if(renewing)return renewing;
    if(!manual&&Date.now()<retryAt)return Promise.reject(expired());
    retryAt=Date.now()+30000;
    // room_center supplies a new UI-only key via _meta. It never opens a model turn.
    renewing=rpc('tools/call',{name:'room_center',arguments:{}}).then(reply=>{
      if(!reply?.isError&&viewKey===old)acceptKey(reply?._meta?.viewKey);
      if(!viewKey||viewKey===old)throw expired();
    }).finally(()=>{renewing=null});
    return renewing;
  }
  async function invoke(action,args,manual=false){
    await connect();
    if(action==='watch'){
      await new Promise(r=>setTimeout(r,document.hidden?12000:2400));
      if(document.hidden)return {changed:false};
    }
    if(!viewKey)await renew('',manual);
    const call=key=>rpc('tools/call',{name:'room_ui',arguments:{key,action,args,visible:!document.hidden}});
    const key=viewKey;
    let reply=await call(key);
    const rejected=r=>r?._meta?.panelError==='expired'||(r?.isError&&/^视图已过期/.test(r.content?.[0]?.text||''));
    if(rejected(reply)){
      await renew(key,manual);
      if(!['list','snapshot','watch','pairLink','room_search','pairCheck','storage','updates','updateStatus','editGet',
           'roomView','roomRoute','workbench','notificationHistory','notificationOpen','libraryPage'].includes(action)){
        throw new Error('已恢复面板连接。刚才的操作没有执行，请核对后再提交。');
      }
      reply=await call(viewKey);
      if(rejected(reply))throw expired();
    }
    if(reply?.isError||!reply?._meta?.panel)throw new Error(reply?.content?.[0]?.text||'无法获取面板数据');
    return reply._meta.panel;
  }
  return invoke;
})();
