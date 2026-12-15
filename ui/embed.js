// Native, self-contained MCP App. Uses only the parent host and the owning MCP server.
'use strict';
window.dualEmbed=(()=>{
  let index=0,viewKey='',hostOrigin='*';
  const pending=new Map();
  let ready;
  const keyReady=new Promise(resolve=>ready=resolve);
  const send=payload=>window.parent.postMessage({jsonrpc:'2.0',...payload},hostOrigin);
  function rpc(method,params){
    const id=++index;
    return new Promise((resolve,reject)=>{
      const timer=setTimeout(()=>{pending.delete(id);reject(new Error('宿主响应超时，请重新打开协作中心。'))},['storageApply','backupClean','backupConfigure'].includes(params?.arguments?.action)?1800000:['pairRepair','pairCheck','pairDeliver'].includes(params?.arguments?.action)?90000:45000);
      pending.set(id,{resolve,reject,timer});
      send({id,method,params});
    });
  }
  window.addEventListener('message',event=>{
    if(event.source!==window.parent||!event.data||event.data.jsonrpc!=='2.0')return;
    const d=event.data;
    if(hostOrigin!=='*'&&event.origin!==hostOrigin)return;
    if(d.method==='ui/notifications/tool-result'){
      const k=d.params?._meta?.viewKey;
      if(k){viewKey=k;ready(true)}
    }else if(d.method==='ui/resource-teardown'){
      if(d.id!=null)send({id:d.id,result:{}});
    }else if(d.method==='ui/notifications/host-context-changed'){
      document.documentElement.dataset.theme=d.params?.theme||'';
    }else if(pending.has(d.id)){
      const job=pending.get(d.id);pending.delete(d.id);clearTimeout(job.timer);
      if(event.origin&&/^https?:\/\//.test(event.origin))hostOrigin=event.origin;
      if(d.error)job.reject(new Error(d.error.message));else job.resolve(d.result);
    }
  });
  const init=rpc('ui/initialize',{protocolVersion:'2026-01-26',appInfo:{name:'Dual Agent',version:'4.3.4'},appCapabilities:{}})
    .then(async info=>{
      document.documentElement.dataset.theme=info.hostContext?.theme||'';
      send({method:'ui/notifications/initialized',params:{}});
      await Promise.race([keyReady,new Promise(resolve=>setTimeout(resolve,6500))]);
      if(!viewKey)throw new Error('未收到宿主视图凭据，请从插件菜单重新打开协作中心。');
    });
  return async (action,args)=>{
    await init;
    if(action==='watch'){
      await new Promise(r=>setTimeout(r,document.hidden?12000:2400));
      if(document.hidden)return {changed:false};
    }
    const result=await rpc('tools/call',{name:'room_ui',arguments:{key:viewKey,action,args}});
    if(result.isError||!result._meta?.panel)throw new Error(result.content?.[0]?.text||'无法获取面板数据');
    return result._meta.panel;
  };
})();
