(() => {
 const e=(tag,text,cls)=>{const node=document.createElement(tag);if(text!=null)node.textContent=text;if(cls)node.className=cls;return node};
 const details=e('details',null,'tasks-menu'),summary=e('summary','Tasks'),panel=e('div',null,'tasks-panel');
 const header=document.querySelector('header');
 const tools=e('div',null,'studio-header-tools');details.append(summary,panel);tools.append(details);header.append(tools);
 function positionPanel(){
  const top=Math.ceil(header.getBoundingClientRect().bottom+8);
  panel.style.top=top+'px';
  panel.style.maxHeight=Math.max(0,innerHeight-top-12)+'px';
 }
 window.addEventListener('resize',()=>{if(details.open)positionPanel()});
 details.addEventListener('toggle',()=>{if(details.open)positionPanel()});
 new ResizeObserver(()=>{if(details.open)positionPanel()}).observe(header);
 document.addEventListener('pointerdown',event=>{if(details.open&&!event.composedPath().includes(details))details.open=false},true);
 // A small live monitor stays in the workspace, even when the Tasks drawer is closed.
 const monitor=e('section',null,'studio-live-jobs');
 monitor.hidden=true;monitor.setAttribute('aria-label','Live tool progress');
 const monitorTitle=e('div',null,'studio-live-jobs-title'),monitorLabel=e('strong','Running tasks'),monitorList=e('div',null,'studio-live-jobs-list');
 const toggleMonitor=e('button',null,'studio-live-jobs-toggle');toggleMonitor.type='button';
 monitorList.id='studio-live-task-details';toggleMonitor.setAttribute('aria-controls',monitorList.id);
 let monitorEnabled=false,monitorCollapsed=false,monitorPreferenceStamp=0;
 try{monitorCollapsed=localStorage.getItem('studio-live-jobs-collapsed')==='true'}catch{}
 function syncMonitor(){
  monitorList.hidden=monitorCollapsed;
  toggleMonitor.replaceChildren(document.createTextNode(monitorCollapsed?'\u25BE':'\u25B4'));
  toggleMonitor.setAttribute('aria-label',monitorCollapsed?'Expand live task progress':'Collapse live task progress');
  toggleMonitor.setAttribute('aria-expanded',String(!monitorCollapsed));
  toggleMonitor.title=monitorCollapsed?'Expand progress':'Collapse progress';
 }
 toggleMonitor.onclick=()=>{
  monitorCollapsed=!monitorCollapsed;
  try{localStorage.setItem('studio-live-jobs-collapsed',String(monitorCollapsed))}catch{}
  syncMonitor();
 };
 monitorTitle.append(monitorLabel,toggleMonitor);monitor.append(monitorTitle,monitorList);header.after(monitor);syncMonitor();
 window.studioSetLiveTaskPanel=enabled=>{monitorPreferenceStamp++;monitorEnabled=enabled===true;renderMonitor(snapshot)};
 async function loadLiveTaskPanel(){
  const stamp=monitorPreferenceStamp;
  try{
   const settings=await pywebview.api.app_settings();
   if(stamp===monitorPreferenceStamp)window.studioSetLiveTaskPanel(settings?.values?.show_live_task_panel===true);
  }catch{}
 }
 const monitorRows=new Map(),recentTerminal=new Map(),observedActive=new Set();
 function renderMonitor(live){
  const now=Date.now()/1000;
  const pending=live.filter(active);
  for(const row of pending){const id=runKey(row);observedActive.add(id);recentTerminal.delete(id)}
  for(const row of live){
   const id=runKey(row);
   if(!active(row)&&observedActive.has(id)){observedActive.delete(id);recentTerminal.set(id,{row,until:now+10})}
  }
  for(const [id,value] of recentTerminal)if(now>value.until)recentTerminal.delete(id);
  const visible=[...pending,...[...recentTerminal.values()].map(item=>item.row)];
  monitor.hidden=!monitorEnabled||!visible.length||page.dataset.kind==='tasks';
  monitorLabel.textContent=pending.length?'Live tool progress ('+pending.length+')':'Recent task result';
  for(const [id,node] of monitorRows)if(!visible.some(row=>runKey(row)===id)){node.root.remove();monitorRows.delete(id)}
  if(monitor.hidden)return;
  for(const row of visible){
   const id=runKey(row);let view=monitorRows.get(id);
   if(!view){
    const root=e('article',null,'studio-live-job'),head=e('div',null,'studio-live-job-head'),name=e('strong'),badge=e('span'),stage=e('div',null,'studio-live-job-stage'),facts=e('small'),bar=e('progress');
    bar.max=100;bar.setAttribute('aria-label','Task progress');const track=studioProgressTrack(bar,5);
    head.append(name,badge);root.append(head,stage,track,facts);monitorList.append(root);
    view={root,name,badge,stage,facts,bar};monitorRows.set(id,view);
   }
   const isActive=active(row),loading=isActive?window.studioModelLoading?.(row,row.stage):null;
   const amount=loading?loading.percent:studioProgressPercent(row.percent)??studioProgressPercent(row.stage_percent);
   const phase=row.stage||row.generation_stage||'';
   const message=loading?.detail||row.message||phase||'Waiting for the backend';
   const status=row.paused&&isActive?'Paused':row.status==='running'?'Running':row.status==='queued'?'Queued':row.status==='finished'?'Finished':row.status==='failed'?'Failed':row.status==='canceled'?'Canceled':row.status;
   const update=(el,value)=>{if(el.textContent!==value)el.textContent=value};
   update(view.name,row.title||'Local task');
   update(view.badge,status+(isActive&&amount!=null?' · '+Math.round(amount)+'%'+(!loading&&studioProgressPercent(row.percent)==null?' of stage':''):''));
   update(view.stage,phase&&phase!==message?phase+' · '+message:message);
   const time=studioGenerationState({...row,running:row.status==='running',queued:row.status==='queued'});
   const transfer=downloadFacts(row,isActive,phase);
   update(view.facts,[...transfer,...tokenFacts(row),time.elapsed?'Elapsed '+time.elapsed:'',isActive?time.remaining:''].filter(Boolean).join(' · '));
   view.bar.hidden=!isActive;studioSetProgress(view.bar,isActive?amount:null,!!row.paused||!isActive);
   studioLoadingText(view.stage,isActive&&amount==null&&!row.paused);
   view.root.dataset.status=row.status;
  }
 }
 new MutationObserver(()=>renderMonitor(snapshot)).observe(page,{attributes:true,attributeFilter:['data-kind']});
 const previous=new Map();
 const resumeKey='studio-active-ollama-download-v1';
 let resuming=false,resumeProblem='';
 function savedDownload(){
  try{
   const job=JSON.parse(localStorage.getItem(resumeKey)||'null');
   return job&&typeof job.key==='string'&&job.key.length<180&&typeof job.tag==='string'&&job.tag.length<180&&/^sha256:[a-f0-9]{64}$/.test(job.revision)&&Number.isFinite(job.started)?job:null;
  }catch{return null}
 }
 function saveDownload(job){
  try{if(job)localStorage.setItem(resumeKey,JSON.stringify(job));else localStorage.removeItem(resumeKey)}catch{}
 }
 window.studioForgetOllamaDownload=()=>{saveDownload(null);resumeProblem=''};
 window.studioStartOllamaDownload=async(plan,start)=>{
  if(resuming)throw new Error('Wait for the pending download to finish being checked.');
  resuming=true;
  const previous=savedDownload();
  try{
   const current=await pywebview.api.ollama_catalog_status();
   if(current.running)throw new Error('An Ollama download or test is already running.');
   resumeProblem='';
   saveDownload({key:plan.key,tag:plan.tag||plan.key,revision:plan.revision,started:Date.now()/1000-1});
   try{
    const result=await start();
    if(result!=='Added to Tasks.')saveDownload(previous);
    return result;
   }catch(error){saveDownload(previous);throw error}
  }finally{resuming=false}
 };
 async function restoreOllama(){
  const job=savedDownload();
  if(!job||resuming)return;
  resuming=true;
  try{
   for(let wait=0;wait<30;wait++){
    const scan=await pywebview.api.hardware_state();
    if(!scan.scanning)break;
    await new Promise(resolve=>setTimeout(resolve,500));
   }
   if(savedDownload()?.revision!==job.revision||savedDownload()?.key!==job.key)return;
   if((await pywebview.api.ollama_catalog_status()).running)return;
   saveDownload({...job,started:Date.now()/1000-1});
   // Backend re-verifies the model against the same approved registry digest.
   const result=await pywebview.api.model_update_start(job.key,job.revision,true);
   if(result!=='Added to Tasks.')throw new Error(result);
   resumeProblem='';
  }catch(error){resumeProblem=String(error);if(details.open)repaint(panel);if(slot?.isConnected)repaint(slot)}
  finally{resuming=false}
 }
 function watchResumedDownload(live){
  const job=savedDownload();
  if(!job||resuming)return;
  const row=live.find(row=>row.section==='ollama-catalog'&&row.model_download&&row.title===job.tag&&Number(row.started_at)>=job.started);
  if(row?.status==='finished'){saveDownload(null);resumeProblem=''}
  else if(row?.status==='failed'){
   const message=row.message||'Ollama could not finish the pending download.';
   if(message!==resumeProblem){resumeProblem=message;if(details.open)repaint(panel);if(slot?.isConnected)repaint(slot)}
  }
 }
 function resumeNotice(root){
  const job=savedDownload();
  if(!job||!resumeProblem)return;
  const notice=e('div',null,'card');
  notice.append(e('strong','Could not resume '+job.tag),e('p',resumeProblem,'note'));
  const retry=e('button','Retry pending download'),discard=e('button','Forget pending download');
  retry.onclick=()=>{resumeProblem='';repaint(root);void restoreOllama()};
  discard.onclick=()=>{window.studioForgetOllamaDownload();repaint(root)};
  notice.append(retry,discard);root.append(notice);
 }

 const duration=seconds=>Math.floor(seconds/60)+':'+String(seconds%60).padStart(2,'0');
 const size=bytes=>(bytes>=1e9?(bytes/1e9).toFixed(2)+' GB':(bytes/1e6).toFixed(1)+' MB');
 function downloadFacts(row,isActive,phase){
  const done=row.downloaded_bytes,total=row.total_download_bytes,rate=row.transfer_bytes_per_second;
  const valid=n=>typeof n==='number'&&Number.isFinite(n)&&n>=0;
  if(!valid(done)&&!valid(total))return [];
  const facts=[];
  if(valid(done))facts.push(size(done)+' downloaded');
  if(valid(total)&&total>0){
   facts.push(size(total)+' total');
   if(valid(done))facts.push(size(Math.max(0,total-done))+' remaining');
  }
  const transferring=isActive&&!row.paused&&!/finishing|verifying|writing|validating|complete/i.test((phase||'')+' '+(row.message||''));
  if(transferring&&valid(rate)&&rate>0&&(!valid(total)||!valid(done)||done<total))facts.push((rate/1e6).toFixed(1)+' MB/s');
  return facts;
 }
 function tokenFacts(row){
  const usage=row.usage;if(!usage||typeof usage!=='object')return [];
  const count=v=>Number.isSafeInteger(v)&&v>=0;
  const rate=v=>Number.isFinite(v)&&v>=0&&v<=1000000;
  const format=v=>v.toLocaleString(undefined,{maximumFractionDigits:2});
  const result=[];
  if(count(usage.total_tokens))result.push(format(usage.total_tokens)+' tokens total');
  if(count(usage.prompt_tokens))result.push(format(usage.prompt_tokens)+' prompt tokens');
  if(count(usage.generated_tokens))result.push(format(usage.generated_tokens)+' generated tokens');
  if(rate(usage.tokens_per_second))result.push(format(usage.tokens_per_second)+' tokens/s');
  return result;
 }
 const active=row=>['running','queued'].includes(row.status);
 function progressTrack(label,percent,paused=false){
  const bar=e('progress');bar.max=100;bar.setAttribute('aria-label',label);
  studioSetProgress(bar,percent,paused);
  return studioProgressTrack(bar);
 }
 const key=row=>row.id+'@'+row.finished_at;
 window.copyStudioError=async (message,button)=>{
  try{
   await navigator.clipboard.writeText(message);
   button.textContent='Copied';
  }catch{
   const dialog=e('dialog',null,'studio-dialog'),text=e('textarea'),close=e('button','Close');
   text.readOnly=true;text.value=message;text.rows=12;text.setAttribute('aria-label','Error text');
   close.onclick=()=>dialog.close();dialog.addEventListener('close',()=>dialog.remove());
   dialog.append(e('h2','Copy error'),e('p','Press Ctrl+C to copy the selected error text.'),text,close);
   document.body.append(dialog);dialog.showModal();text.select();
  }
 };
 let history=[],rows=[],rowsByRun=new Map(),snapshot=[],slot=null,busy=false,signature='',tab='All';
 window.studioCurrentTasks=()=>snapshot;
 const runKey=row=>row.id+'@'+(row.started_at||row.finished_at||'');
 // Presentation uses these fields; backend heartbeats, previews and diagnostic state do not invalidate task cards.
 const viewFields=['id','status','started_at','finished_at','title','section','message','percent','stage_percent','stage','generation_stage',
  'model_download','paused','model_load_total_bytes','model_load_bytes','model_load_phase','production','measurements','components_total',
  'components_completed','runtime_steps_total','runtime_steps_completed','downloaded_bytes','total_download_bytes','transfer_bytes_per_second',
  'files_total','files_completed','cancelable','error_details','client','tool','backend','recipe','usage'];
 let clearedBefore=0;
 const afterClear=row=>Number(row.finished_at||row.started_at||0)>clearedBefore||!clearedBefore;
 try{
  clearedBefore=Number(localStorage.studioTasksClearedBefore)||0;
  const saved=JSON.parse(localStorage.studioTaskHistory||'[]');
  if(Array.isArray(saved)){
   history=saved.filter(row=>afterClear(row)&&row.section!=='mcp'&&!(row.section==='external'&&row.title?.startsWith('MCP — '))&&!['Local LLM chat','Local coding chat'].includes(row.title));
   if(history.length!==saved.length)store();
  }
 }catch{}
 function store(){try{localStorage.studioTaskHistory=JSON.stringify(history)}catch{}}
 function paint(root){
  const title=e('h2',root===panel?'Tasks':'Task queue'),toolbar=e('div',null,'actions');
  const open=e('button','Open task manager');
  open.onclick=()=>{details.open=false;window.studioNavigate?.('tasks')};
  const clear=e('button','Clear finished');
  clear.disabled=!rows.some(row=>!active(row));
  clear.onclick=async()=>{try{const cutoff=Date.now()/1000;await pywebview.api.clear_tasks();clearedBefore=cutoff;localStorage.studioTasksClearedBefore=String(cutoff);history=[];store();rows=rows.filter(active);rowsByRun=new Map(rows.map(row=>[runKey(row),row]));update()}catch(error){root.append(e('p',String(error),'note'))}};
  const diagnostics=e('button','Export diagnostics');
  diagnostics.onclick=async()=>{
   if(!window.confirm('Save a text report with hardware details, recent failures, and technical logs? Review the saved file before sharing it.'))return;
   try{
    const message=await pywebview.api.export_diagnostics(rows.filter(row=>row.status==='failed').slice(0,40).map(({status,title,message,error_details})=>({status,title,message,error_details})));
    if(message)window.alert(message);
   }catch(error){window.alert('Could not export diagnostics. '+error)}
  };
  const logs=e('button','Backend logs');logs.onclick=()=>{details.open=false;window.studioBackendDiagnostics?.()};
  toolbar.append(clear);if(root===panel)toolbar.append(open);toolbar.append(logs,diagnostics);
  const running=rows.filter(active);
  root.replaceChildren(title,toolbar);resumeNotice(root);
  if(running.length){
   const total=running.every(row=>studioProgressPercent(row.percent)!=null)?running.reduce((sum,row)=>sum+row.percent,0)/running.length:null;
   const overall=e('div',null,'task-overall');overall.append(e('b',running.length+' active or queued'+(total==null?'':' · '+Math.round(total)+'% average')));
   overall.append(progressTrack('Overall task progress',total,running.every(row=>row.paused)));
   root.append(overall);
  }
  if(root!==panel){
   const filter=e('div',null,'actions task-filters');
   for(const state of ['All','Active','Completed','Failed']){const button=e('button',state);button.setAttribute('aria-pressed',String(tab===state));button.onclick=()=>{tab=state;paint(root)};filter.append(button)}
   root.append(filter);
  }
  const list=root===panel?rows.slice(0,8):rows.filter(row=>tab==='All'||tab==='Active'&&active(row)||tab==='Completed'&&row.status==='finished'||tab==='Failed'&&['failed','canceled'].includes(row.status));
  if(!list.length)root.append(e('p','No tasks to show.','note'));
  for(const row of list){
   const card=e('article',null,'task-row'),heading=e('div',null,'task-heading');
   const label=row.model_download?({running:'Downloading',finished:'Downloaded'}[row.status]||row.status):row.status;
   const tag=e('span',label,'task-tag '+row.status);
   const mcp=row.section==='mcp';
   if(mcp&&active(row)&&!row.paused){
    const dot=e('span',null,'mcp-task-dot');dot.setAttribute('aria-hidden','true');tag.prepend(dot);
   }
   heading.append(e('b',row.title),tag);
   const loading=active(row)?window.studioModelLoading?.(row,row.stage):null;
   const percent=loading?loading.percent:(studioProgressPercent(row.percent)??studioProgressPercent(row.stage_percent));
   const message=e('p',loading?.detail||row.message);
   studioLoadingText(message,active(row)&&!row.paused&&percent==null);
   card.append(heading);
   if(mcp){
    const meta=e('div',null,'mcp-task-meta');
    meta.append(e('span','MCP','mcp-task-badge'),e('span','Assistant: '+(row.client||'MCP client')));
    if(row.tool)meta.append(e('span','Tool: '+row.tool,'mcp-task-tool'));
    if(row.backend)meta.append(e('span','Backend: '+row.backend));
    if(row.recipe)meta.append(e('span','Workflow: '+row.recipe));
    card.append(meta);
   }
   card.append(message);
   if(row.production){
    const info=e('details'),plan=row.production,metrics=row.measurements;
    info.append(e('summary',plan.model+' · '+plan.mode),e('p',plan.stages.join(' → ')));
    if(metrics){
     info.append(e('small','Measured processing time · '+metrics.seconds+' s'));
     for(const gpu of Object.values(metrics.sampled_system_usage.devices||{}))
      info.append(e('small',gpu.name+' · '+gpu.vram_used_gb+' GB peak sampled usage across apps'));
    }
    card.append(info);
   }
   const facts=e('div',null,'task-facts');
   if(row.stage==='Runtime download'&&row.stage_percent!=null)facts.append(e('span',Math.round(row.stage_percent)+'% of runtime file'));
   if(active(row)){
    card.append(progressTrack(row.title+' progress',percent,!!row.paused));
    if(percent!=null)facts.append(e('span',Math.round(percent)+'%'));
    if(row.id==='required-components'&&row.components_total)
     facts.append(e('span',row.components_completed+'/'+row.components_total+' components checked'));
    if(row.stage)facts.append(e('span',row.stage));
    if(row.runtime_steps_total)facts.append(e('span','Setup '+row.runtime_steps_completed+'/'+row.runtime_steps_total));
    if((!row.stage||['Download','Runtime download'].includes(row.stage))&&row.downloaded_bytes!=null)facts.append(e('span',size(row.downloaded_bytes)+' downloaded'));
    if((!row.stage||['Download','Runtime download'].includes(row.stage))&&row.total_download_bytes!=null&&row.downloaded_bytes!=null)facts.append(e('span',size(Math.max(0,row.total_download_bytes-row.downloaded_bytes))+' remaining'));
    if(['Download','Runtime download'].includes(row.stage)&&row.transfer_bytes_per_second>0)facts.append(e('span',(row.transfer_bytes_per_second/1e6).toFixed(1)+' MB/s'));
    if(row.stage==='Download'&&row.files_total!=null)facts.append(e('span',row.files_completed+'/'+row.files_total+' files'));
    const eta=e('span',null,'task-countdown');
    facts.append(eta);
   }
   for(const fact of tokenFacts(row))facts.append(e('span',fact,'task-token-fact'));
   if(row.started_at)facts.append(e('span',null,'task-elapsed'));
   card.dataset.taskId=row.id;card.dataset.run=runKey(row);
   if(facts.children.length)card.append(facts);
   if(active(row)&&row.cancelable!==false){
    const cancel=e('button','Cancel');
    cancel.onclick=async()=>{try{cancel.disabled=true;if(row.section==='ollama-catalog'&&row.model_download)window.studioForgetOllamaDownload();if(row.section==='workflow-download')await window.studioCancelWorkflowDownload(row.id);else await pywebview.api.cancel_task(row.id);await update()}catch(error){card.append(e('p',String(error),'note'));cancel.disabled=false}};
    card.append(cancel);
   }
   if(row.status==='failed'&&row.section==='workflow-download'){
   const retry=e('button','Resume workflow download'),forget=e('button','Forget pending download');retry.onclick=()=>window.studioRetryWorkflowDownload();forget.onclick=async()=>{await window.studioCancelWorkflowDownload(row.id);await update()};card.append(retry,forget);
  }
  if(['failed','canceled'].includes(row.status)&&row.id==='required-components'){
    const retry=e('button','Retry setup');retry.onclick=()=>window.reviewEngine('all');card.append(retry);
   }
   if(row.status==='failed'&&row.section!=='downloads'&&/ComfyUI is missing or incomplete|local engine (on port 8188|exited during startup.*engine-8188)/i.test(row.message)){
    const repair=e('button','Install / repair ComfyUI');repair.onclick=()=>window.reviewEngine('comfy');card.append(repair);
   }
   if(['failed','canceled'].includes(row.status)&&row.id.startsWith('catalog:')){
    const retry=e('button','Review and retry');
    retry.onclick=async()=>{try{const model=(await pywebview.api.catalog_models()).find(m=>m.id===row.id.slice(8));if(model?.install_enabled)await reviewCatalogInstall(model,message=>card.append(e('p',message,'note')));else card.append(e('p',model?.status||'Installation is unavailable.','note'))}catch(error){card.append(e('p',String(error),'note'))}};
    card.append(retry);
   }
   if(row.status==='failed'||row.error_details){
    const copy=e('button','Copy error');
    copy.onclick=()=>window.copyStudioError([row.title,row.message,row.error_details].filter(Boolean).join('\n\n'),copy);
    card.append(copy);
   }
   if(row.error_details){const technical=e('details');technical.append(e('summary','Technical details'),e('pre',row.error_details));card.append(technical)}
   root.append(card);
  }
  updateClocks(root);
 }
 function repaint(root){
  const top=root.scrollTop,edge=root.getBoundingClientRect().top;
  const visible=[...root.querySelectorAll('.task-row')];
  const first=visible.find(card=>card.getBoundingClientRect().bottom>edge);
  const offset=first?.getBoundingClientRect().top;
  const states=new Map(visible.map(card=>[card.dataset.run,[...card.querySelectorAll('details')].map(node=>node.open)]));
  const focus=document.activeElement;
  const focused=focus?.closest('.task-row')?.dataset.run;
  paint(root);
  let anchor;
  for(const card of root.querySelectorAll('.task-row')){
   const id=card.dataset.run;
   card.querySelectorAll('details').forEach((node,i)=>node.open=!!states.get(id)?.[i]);
   if(id===first?.dataset.run)anchor=card;
   if(focused===id)[...card.querySelectorAll('button,summary')].find(node=>node.textContent===focus.textContent)?.focus({preventScroll:true});
  }
  root.scrollTop=top>0&&anchor?root.scrollTop+anchor.getBoundingClientRect().top-offset:top;
 }
 function updateClocks(root){
  for(const card of root.querySelectorAll('[data-task-id]')){
   const row=rowsByRun.get(card.dataset.run);
   if(!row)continue;
   const running=row.status==='running',eta=card.querySelector('.task-countdown');
   if(eta){const next=studioGenerationState({...row,running}).remaining;if(eta.textContent!==next)eta.textContent=next}
   const elapsed=card.querySelector('.task-elapsed');
   if(elapsed){
    const next='Elapsed '+duration(Math.max(0,Math.floor(((running?Date.now()/1000:row.finished_at)||row.started_at)-row.started_at)));
    if(elapsed.textContent!==next)elapsed.textContent=next;
   }
  }
 }
 async function update(){
  if(!window.pywebview||busy)return;
  busy=true;
  try{
   const live=await pywebview.api.tasks();watchResumedDownload(live);
   const workflow=window.studioWorkflowDownloadTask?.();if(workflow)live.push(workflow);
   for(const row of live){
    if(row.section?.startsWith('refine-output:')&&['running','queued'].includes(previous.get(row.id))&&!active(row)){
     document.dispatchEvent(new Event('studiorecentchanged'));
    }
    if(['running','queued'].includes(previous.get(row.id))&&row.status==='finished'){
     document.dispatchEvent(new CustomEvent('taskfinished',{detail:row}));
     if(row.result_kind==='model'&&row.section!==page.dataset.kind&&['three','assistant','rigging'].includes(row.section))window.studioNavigate?.(row.section);
    }
    previous.set(row.id,row.status);
   }
   const terminal=live.filter(row=>!active(row)&&afterClear(row));
   const next=[...new Map([...history,...terminal].map(row=>[key(row),row])).values()].sort((a,b)=>(b.finished_at||0)-(a.finished_at||0)).slice(0,40);
   if(JSON.stringify(next)!==JSON.stringify(history)){history=next;store()}
   const running=live.filter(active).sort((a,b)=>Number(b.status==='running')-Number(a.status==='running'));
   rows=[...running,...history];
   rowsByRun=new Map(rows.map(row=>[runKey(row),row]));snapshot=live;
   document.dispatchEvent(new CustomEvent('studiotasksnapshot',{detail:snapshot}));
   monitor.removeAttribute('data-stale');renderMonitor(snapshot);
   const job=running.find(row=>row.status==='running')||running[0];
   if(summary.dataset.count!==String(running.length)){
    summary.dataset.count=String(running.length);
    summary.replaceChildren(document.createTextNode('Tasks'),e('span',String(running.length),'studio-task-count'));
    summary.setAttribute('aria-label','Tasks, '+running.length+' active or queued');
   }
   summary.title=job?job.title+' · '+job.message:'Open task progress';
   const current=JSON.stringify(rows.map(row=>viewFields.map(field=>row[field])));
   if(current!==signature){
    signature=current;
    if(details.open)repaint(panel);
    if(slot?.isConnected)repaint(slot);
   }
   if(details.open)updateClocks(panel);
   if(slot?.isConnected)updateClocks(slot);
  }catch(error){if(details.open)panel.textContent='Task list unavailable. '+error;if(!monitor.hidden){monitor.dataset.stale='true';monitorLabel.textContent='Live status unavailable — last reported progress'}}
  finally{busy=false}
 }
 const syncMcpMotion=()=>document.documentElement.classList.toggle('mcp-motion-paused',document.hidden);
 document.addEventListener('visibilitychange',syncMcpMotion);syncMcpMotion();
 details.ontoggle=()=>{if(details.open){repaint(panel);update()}};
 window.mountStudioTasks=root=>{slot=root;repaint(root);update()};
 const resumeOnReady=()=>{void loadLiveTaskPanel();setTimeout(restoreOllama,1200)};
 if(window.pywebview?.api)resumeOnReady();else window.addEventListener('pywebviewready',resumeOnReady,{once:true});
 setInterval(update,1000);
})();
