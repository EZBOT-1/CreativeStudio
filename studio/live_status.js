(() => {
 const e=(tag,text,cls)=>{
  const element=document.createElement(tag);
  if(text!=null)element.textContent=text;
  if(cls)element.className=cls;
  return element;
 };
 window.studioGpuReadings=function(hardware,now=Date.now()/1000){
  const live=now-(hardware.vram_sample_at||0)<12?hardware.live_vram||[]:[];
  const thermal=now-(hardware.temperature_sample_at||0)<25?hardware.temperatures||{}:{};
  // Keep the readings and physical adapter name from the same driver sample.
  // CUDA, Task Manager and NVIDIA's monitor can assign different ordinals.
  const id=g=>String(g.uuid||'').toLowerCase();
  const inventory=hardware.gpus?.length?hardware.gpus:live;
  const byId=new Map(live.filter(id).map(g=>[id(g),g]));
  const fresh=live.length>0&&live.every(id)&&byId.size===live.length;
  const cards=fresh?[
   ...inventory.filter(g=>byId.has(id(g))).map(g=>byId.get(id(g))),
   ...live.filter(g=>!inventory.some(old=>id(old)===id(g))),
   ...inventory.filter(g=>!id(g)&&g.vendor&&g.vendor!=='NVIDIA'&&!live.some(row=>row.name===g.name))
  ]:inventory;
  return cards.map(gpu=>{
   const names=live.filter(row=>row.name===gpu.name);
   const sample=id(gpu)?byId.get(id(gpu)):
    names.length===1&&cards.filter(g=>g.name===gpu.name).length===1?names[0]:
    live.length===1&&cards.length===1&&!live[0].name?live[0]:null;
   return {
    name:sample?.name||gpu.name||'Graphics adapter',
    adapter:id(sample||gpu).slice(-8),
    utilization:sample?.utilization,
    used:sample?.used_gb,
    total:sample?.total_gb??gpu.vram_gb,
    temperature:sample?.temperature_c??(cards.length===1?thermal.gpu:null)
   };
  });
 };

 const header=document.querySelector('header'),status=e('div',null,'studio-live');
 status.setAttribute('aria-label','Local backend and hardware status');
 const engine=e('span'),model=e('span'),cpu=e('span'),ram=e('span'),cpuTemp=e('span');
 const cpuRow=e('div',null,'studio-cpu-readings');
 cpuRow.setAttribute('role','group');
 cpuRow.setAttribute('aria-label','Processor readings');
 cpuRow.append(cpu,cpuTemp);
 const gpuList=e('div',null,'studio-gpu-list');
 const gpuRows=[];
 cpu.textContent='CPU —';
 cpuTemp.textContent='CPU temp —';
 status.append(engine,model,ram,cpuRow,gpuList);
 const disclosure=e('details',null,'studio-system-disclosure');
 const summary=e('summary',null,'studio-system-strip');
 const title=e('span','System status','studio-sr-only'),overview=e('span',null,'studio-system-chips');
 const chips={};
 const gpuOverview=e('span',null,'studio-gpu-overview');
 overview.append(gpuOverview);
 function group(parent,kind,labels){
  const row=e('span',null,'studio-stat-group');
  row.dataset.hardware=kind;
  for(const [key,label] of labels){
   const chip=e('span',null,'studio-stat-chip'),value=e('strong','—');
   chip.append(e('small',label),value);row.append(chip);
   chips[key]={chip,value};
  }
  parent.append(row);
  return row;
 }
 group(overview,'cpu',[['cpu','CPU'],['cpuTemp','CPU temp']]);
 group(overview,'ram',[['ram','RAM']]);

 const text=(node,value)=>{if(node.textContent!==value)node.textContent=value};
 const attr=(node,key,value)=>{if(node.getAttribute(key)!==value)node.setAttribute(key,value)};
 const hint=(node,value)=>attr(node,'title',value);
 const adapterLabel=name=>{
  const clean=(name||'GPU').replace(/^(NVIDIA GeForce |NVIDIA |AMD Radeon |Intel\(R\) )/i,'');
  const short=clean.match(/^(?:RTX|GTX|RX)\s*(\d{3,5}(?:\s*(?:Ti|XT|XTX|Super))*)/i);
  return short?short[1].replace(/\s+/g,''):clean;
 };
 let gpuKey=null;
 function renderGpuOverview(records){
  const count=records.length,multiple=count>1;
  const labels=records.map(gpu=>adapterLabel(gpu.name));
  const key=JSON.stringify(labels);
  if(key!==gpuKey){
   gpuKey=key;
   gpuOverview.replaceChildren();
   for(let index=0;index<Math.max(1,count);index++){
    const short=labels[index]||'GPU';
    const label=labels.filter(item=>item===short).length>1?short+' #'+(index+1):short;
    group(gpuOverview,'gpu',[
     ['gpu'+index,label],
     ...(!multiple?[['vram','VRAM']]:[]),
     ['gpuTemp'+index,multiple?'Temp':'GPU temp'],
    ]);
   }
   if(multiple)group(gpuOverview,'vram',[['vram','VRAM total']]);
  }
  (count?records:[{}]).forEach((gpu,index)=>{
   const usage=Number.isFinite(gpu.utilization)?Math.round(gpu.utilization)+'%':'—';
   const temp=Number.isFinite(gpu.temperature)?Math.round(gpu.temperature)+' °C':'—';
   stat('gpu'+index,usage);
   stat('gpuTemp'+index,temp,temperatureLevel(gpu.temperature));
   if(gpu.name){
    const label=gpu.name+(gpu.adapter?' · ID …'+gpu.adapter:'')+
     (Number.isFinite(gpu.total)?' · '+Math.ceil(gpu.total)+' GB':'');
    const usageChip=chips['gpu'+index].chip,tempChip=chips['gpuTemp'+index].chip;
    hint(usageChip,label+' · GPU usage');
    hint(tempChip,label+' · Temperature');
    attr(usageChip,'aria-label',usageChip.title+' '+usage);
    attr(tempChip,'aria-label',tempChip.title+' '+temp);
   }
  });
  const total=count&&records.every(gpu=>Number.isFinite(gpu.total))?records.reduce((sum,gpu)=>sum+gpu.total,0):null;
  const used=count&&records.every(gpu=>Number.isFinite(gpu.used))?records.reduce((sum,gpu)=>sum+gpu.used,0):null;
  const memoryText=Number.isFinite(total)&&total>0?(Number.isFinite(used)?used.toFixed(1):'—')+' / '+Math.ceil(total)+' GB':'—';
  stat('vram',memoryText,memoryLevel(100*used/total));
  hint(chips.vram.chip,multiple?'VRAM across all detected GPUs. Each card has its own memory limit.':'Graphics memory used / total');
 }
 function stat(key,value,level){
  const part=chips[key];
  if(part.value.textContent!==value)part.value.textContent=value;
  if(part.chip.dataset.level!==(level||''))part.chip.dataset.level=level||'';
 }
 const temperatureLevel=value=>value>=85?'critical':value>=75?'warning':'';
 const memoryLevel=value=>value>=90?'critical':value>=80?'warning':'';
 summary.append(title,overview);disclosure.append(summary,status);
 header.insertBefore(disclosure,header.querySelector('.studio-header-tools'));
 // Compact, accessible action in the header. Keep the result in the
 // hardware disclosure, not an obstructing toast or invented GB count.
 const release=e('button',null,'studio-model-alerts studio-free-vram');
 release.type='button';release.title='Free VRAM (idle Creative Studio engines)';
 release.setAttribute('aria-label','Free VRAM');
 release.style.flex='none';release.style.padding='6px 10px';
 const glyph=document.createElementNS('http://www.w3.org/2000/svg','svg');
 glyph.setAttribute('viewBox','0 0 24 24');glyph.setAttribute('aria-hidden','true');
 const path=document.createElementNS('http://www.w3.org/2000/svg','path');
 path.setAttribute('d','M5 7h14v10H5z M9 4v3 M15 4v3 M9 17v3 M15 17v3 M8 12h3m2 0h3');
 glyph.append(path);release.append(glyph);
 const releaseLabel=e('span','Free VRAM');
 release.append(releaseLabel);
 const updateReleaseLabel=()=>{releaseLabel.hidden=innerWidth<1100||document.querySelector('main').clientWidth<780};
 new ResizeObserver(updateReleaseLabel).observe(document.querySelector('main'));updateReleaseLabel();
 header.querySelector('.studio-header-tools').prepend(release);
 const releaseStatus=e('p','Release cached models after tasks finish.','studio-vram-release-status');
 releaseStatus.setAttribute('role','status');releaseStatus.style.cssText='margin:4px 0 0;font-size:12px;line-height:1.4;overflow-wrap:anywhere';
 status.append(releaseStatus);
 release.onclick=async()=>{
  if(release.disabled)return;
  release.disabled=true;disclosure.open=true;releaseStatus.textContent='Checking idle local engines...';
  try{const result=await pywebview.api.free_vram();releaseStatus.textContent=result?.message||'Could not verify memory release.'}
  catch{releaseStatus.textContent='Could not check idle engines. Try again after tasks finish.'}
  finally{release.disabled=false}
 };
 document.addEventListener('pointerdown',event=>{
  if(disclosure.open&&!event.composedPath().includes(disclosure))disclosure.open=false;
 },true);
 document.addEventListener('keydown',event=>{
  if(event.key==='Escape'&&disclosure.open){disclosure.open=false;summary.focus()}
 });
 const hardwareAccess=header.querySelector('.hardware-badge-list');
 if(hardwareAccess)status.append(hardwareAccess);
 for(const badge of header.querySelectorAll('.local'))badge.hidden=true;

 function renderGpus(records){
  while(gpuRows.length>records.length)gpuRows.pop().row.remove();
  records.forEach((gpu,index)=>{
   let parts=gpuRows[index];
   if(!parts){
    const row=e('div',null,'studio-gpu-row');
    parts={row,name:e('strong',null,'studio-gpu-name'),usage:e('span'),memory:e('span'),temp:e('span')};
    row.append(parts.name,parts.usage,parts.memory,parts.temp);
    row.setAttribute('role','group');
    gpuRows.push(parts);gpuList.append(row);
   }
   const title=gpu.name;
   attr(parts.row,'aria-label',title);
   text(parts.name,title);
   hint(parts.name,title+(gpu.adapter?' · ID …'+gpu.adapter:''));
   text(parts.usage,Number.isFinite(gpu.utilization)?'GPU '+Math.round(gpu.utilization)+'%':'GPU -');
   text(parts.memory,Number.isFinite(gpu.used)&&Number.isFinite(gpu.total)?
    'VRAM '+gpu.used.toFixed(2)+' / '+Math.ceil(gpu.total)+' GB':Number.isFinite(gpu.total)?'VRAM '+Math.ceil(gpu.total)+' GB':'VRAM -');
   text(parts.temp,Number.isFinite(gpu.temperature)?'GPU temp '+Math.round(gpu.temperature)+' °C':'GPU temp -');
   hint(parts.usage,parts.usage.textContent);
   hint(parts.memory,parts.memory.textContent);
   hint(parts.temp,parts.temp.textContent);
  });
 }

 let busy=false,lastLinkRevision=0,resourceSnapshot=null,lastBackendCheck=-Infinity;
 window.studioCurrentResources=()=>resourceSnapshot;
 async function refresh(){
  if(!window.pywebview||busy||document.hidden)return;
  busy=true;
  try{
   const now=Date.now(),shouldCheck=disclosure.open||now-lastBackendCheck>=10_000;
   if(shouldCheck)lastBackendCheck=now;
   const [services,system]=await Promise.allSettled([
    shouldCheck?Promise.resolve().then(()=>pywebview.api.live_backends()):null,
    Promise.resolve().then(()=>pywebview.api.dashboard_resources())
   ]);
   if(shouldCheck){
    if(services.status==='fulfilled'){
     const backends=services.value||{},names=Object.keys(backends),loaded=backends.Ollama||[];
     text(engine,names.length?names.join(' · '):'Backends idle');
     text(model,loaded.length?'Loaded: '+loaded.join(', '):names.some(name=>name!=='Ollama')?
      'Creative engine ready':'No chat model loaded');
    }else text(engine,'Backend status unavailable');
    hint(engine,engine.textContent);hint(model,model.textContent);
   }
   if(system.status==='fulfilled'&&system.value?.hardware){
    const resources=system.value,hardware=resources.hardware;
    resourceSnapshot=resources;
    document.dispatchEvent(new CustomEvent('studioresourcesnapshot',{detail:resources}));
    if(resources.model_link_revision>lastLinkRevision){
     lastLinkRevision=resources.model_link_revision;
     document.dispatchEvent(new CustomEvent('taskfinished',{detail:{section:'models',linked:true}}));
    }
    const recent=Date.now()/1000-(hardware.temperature_sample_at||0)<25;
    const temperature=recent?hardware.temperatures?.cpu:null;
    text(cpuTemp,Number.isFinite(temperature)?'CPU temp '+temperature+' °C':'CPU temp unavailable');
    hint(cpuTemp,Number.isFinite(temperature)?'CPU temperature from '+(hardware.temperatures.cpu_source||'the hardware monitor'):
     recent&&hardware.temperatures?.cpu_status==='needs_permission'?
      'For the local sensor, enable Run Creative Studio as administrator in Settings and restart.':
      'Windows has not reported a processor temperature. See Temperature sensors in Settings.');
    text(cpu,Number.isFinite(resources.cpu_percent)?'CPU '+Math.round(resources.cpu_percent)+'%':'CPU -');
    hint(cpu,'Total processor usage across Windows and all apps.');
    const hasRam=Number.isFinite(resources.ram?.used_gb)&&Number.isFinite(resources.ram?.total_gb);
    text(ram,hasRam?'RAM '+resources.ram.used_gb.toFixed(2)+' / '+Math.ceil(resources.ram.total_gb)+' GB':'RAM unavailable');
    hint(ram,'System RAM in use across Windows and all apps.');
    const gpus=studioGpuReadings(hardware);
    renderGpus(gpus);
    renderGpuOverview(gpus);
    stat('cpu',Number.isFinite(resources.cpu_percent)?Math.round(resources.cpu_percent)+'%':'—');
    stat('cpuTemp',Number.isFinite(temperature)?Math.round(temperature)+' °C':'—',temperatureLevel(temperature));
    stat('ram',hasRam?Math.round(resources.ram.used_gb)+' / '+Math.ceil(resources.ram.total_gb)+' GB':'—',
      memoryLevel(100*resources.ram?.used_gb/resources.ram?.total_gb));
    hint(summary,'Expand system status · '+model.textContent);
   }
  }finally{busy=false}
 }
 disclosure.addEventListener('toggle',()=>{if(disclosure.open)void refresh()});
 document.addEventListener('visibilitychange',()=>{if(!document.hidden)void refresh()});
 renderGpuOverview([]);
 if(window.pywebview)refresh();else window.addEventListener('pywebviewready',refresh,{once:true});
 setInterval(refresh,2500);
})();
