(() => {
 const e=(tag,text,cls)=>{const n=document.createElement(tag);if(text)n.textContent=text;if(cls)n.className=cls;return n};
 const format=value=>{const seconds=Math.max(0,Math.floor(value));return Math.floor(seconds/60)+':'+String(seconds%60).padStart(2,'0')};
 const offset=duration=>-(performance.now()%duration)+'ms';
 window.studioLoadingText=(node,active)=>{
  if(active&&!node.classList.contains('chat-waiting-text'))node.style.setProperty('--studio-text-offset',offset(1650));
  node.classList.toggle('chat-waiting-text',!!active);
 };
 const syncTrack=(track,progress)=>{
  track.toggleAttribute('data-determinate',progress.hasAttribute('value'));
  track.toggleAttribute('data-paused',progress.hasAttribute('data-paused'));
  track.style.setProperty('--studio-progress-fill',Math.max(0,progress.position*100)+'%');
 };
 window.studioProgressPercent=value=>Number.isFinite(value)&&value>0?Math.min(100,value):null;
 window.studioSetProgress=(progress,value,paused=false)=>{
  if(Number.isFinite(value))progress.value=value;
  else progress.removeAttribute('value');
  progress.toggleAttribute('data-paused',paused);
  if(progress.parentElement?.classList.contains('studio-progress-track')){
   syncTrack(progress.parentElement,progress);
  }
 };
 window.studioProgressTrack=function(progress,height=8){
  const track=e('div',null,'studio-progress-track');
  track.style.setProperty('--studio-progress-height',height+'px');
  // Task rows are refreshed in place. Keep new tracks on the same sweep cycle.
  track.style.setProperty('--studio-sweep-offset',offset(1800));
  syncTrack(track,progress);
  const fill=e('div',null,'studio-progress-fill');
  const sweep=e('div',null,'studio-progress-sweep');sweep.setAttribute('aria-hidden','true');
  const glare=e('div',null,'studio-progress-glare');glare.setAttribute('aria-hidden','true');fill.append(glare);
  fill.setAttribute('aria-hidden','true');
  track.append(progress,fill,sweep);
  return track;
 };
 const meter=label=>{
  const progress=e('progress');progress.max=100;progress.setAttribute('aria-label',label);return progress;
 };
 window.studioInlineProgress=(status,label)=>{
  const progress=meter(label);
  progress.hidden=true;
  const track=studioProgressTrack(progress,6);
  status.after(track);
  return (running,percent=null,paused=false)=>{
   progress.hidden=!running;
   studioSetProgress(progress,percent,!!paused);
   studioLoadingText(status,running&&!paused&&percent==null);
  };
 };
 window.studioModelLoading=function(raw,stage){
  const label=String(stage||raw.generation_stage||raw.stage||raw.message||'');
  if(!/^(?:loading (?:local )?model|reading (?:model|weights)|model loading)\b/i.test(label))return null;
  const total=raw.model_load_total_bytes,bytes=raw.model_load_bytes,phase=raw.model_load_phase;
  const gb=n=>{const v=n/1e9;return (v>0&&v<.1?v.toFixed(2):v.toFixed(1))+' GB'};
  const known=Number.isFinite(total)&&total>0;
  const note=known?gb(total)+' on disk':'This backend does not report model size.';
  if(known&&Number.isFinite(bytes)&&bytes>=0&&bytes<=total&&phase==='reading')
   return {percent:100*bytes/total,detail:'Reading weights · '+gb(bytes)+' / '+gb(total)};
  if(known&&Number.isFinite(bytes)&&bytes===total)
   return {percent:null,detail:'Read '+gb(total)+' · Preparing model'};
  return {percent:null,detail:'Loading model · '+note};
 };
 window.studioGenerationState=function(raw,now=Date.now()/1000){
  const running=!!raw.running, message=String(raw.message||''), terminal=!!raw.finished_at;
  const canceled=terminal&&/cancel|interrupted|response stopped/i.test(message), failed=terminal&&/fail|error|could not/i.test(message);
  const done=terminal&&!running&&!canceled&&!failed&&!!raw.result;
  const stage=running?(raw.queued?'Queued':raw.paused?'Paused':raw.engine_waiting?'Waiting for local engine':raw.progress_connection||raw.generation_stage||message||'Preparing generation'):done?'Done':canceled?'Canceled':failed?'Failed':'Ready';
  const measurement=studioProgressPercent(raw.overall_percent)??studioProgressPercent(raw.stage_percent);
  const load=running&&!raw.queued&&!raw.paused&&!raw.engine_waiting?studioModelLoading(raw,stage):null;
  const percent=done?100:load?load.percent:running&&!raw.queued&&!raw.engine_waiting&&!raw.progress_connection&&measurement!=null?Math.min(99,measurement):null;
  const elapsed=raw.started_at?format((running?now:raw.finished_at||now)-raw.started_at):null;
  const seconds=raw.eta||raw.total_eta||raw.stage_eta;
  const eta=running&&!raw.paused&&!raw.queued&&Number(seconds)>0?format(Math.ceil(seconds)):null;
  const scope=raw.eta_scope||(raw.stage_eta&&!raw.total_eta&&!raw.eta?'current stage':'');
  const remaining=!running?'':raw.paused?'Countdown paused':raw.queued?'Waiting to start':
   raw.engine_waiting?'':eta?'About '+eta+' remaining'+(scope?' · '+scope:''):raw.eta_overdue?'Re-estimating time remaining':'Estimating time remaining';
  return {running,stage,percent,elapsed,eta,remaining,canceled,failed,done,modelLoading:load,detail:running?(load?.detail||raw.generation_detail||message):canceled?'Generation canceled.':failed?message:done?message:'' ,message};
 };
 window.studioProgressPreview=function(status,...legacy){
  const card=e('section',null,'generation-status shared-preview'),heading=e('strong','Ready'),percent=e('strong','—','generation-percent'),header=e('div',null,'generation-preview-header');
  const progress=meter('Generation progress'),track=studioProgressTrack(progress,8),detail=e('p','','note'),timing=e('p','','note');
  header.append(heading,percent);
  const copy=e('button','Copy error');copy.hidden=true;let errorText='';
  copy.onclick=()=>window.copyStudioError(errorText,copy);
  card.append(header,track,detail,timing,copy);status.before(card);status.classList.add('generation-feedback');
  const cancel=legacy.find(node=>node?.matches('button'));
  studioBindProgressCancel(card,cancel);
  legacy.forEach(node=>{if(node!==cancel)node?.classList.add('generation-legacy')});
  status.updateGeneration=raw=>{
   const state=studioGenerationState(raw);
   if(cancel)cancel.dataset.generationStatus=state.running?state.stage:'';
   const nextError=state.failed?[state.message,raw.error_details].filter(Boolean).join('\n\n'):'';
   if(nextError!==errorText)copy.textContent='Copy error';
   errorText=nextError;copy.hidden=!errorText;
   const value=state.done?100:state.percent;
   heading.textContent=state.stage;
   percent.textContent=value==null?'':Math.min(state.running?99:100,Math.round(value))+'%';
   card.classList.toggle('complete',state.done);
   card.classList.toggle('studio-progress-idle',!state.running&&!state.done&&!state.failed&&!state.canceled);
   studioLoadingText(heading,state.running&&!raw.paused&&value==null);
   studioLoadingText(detail,state.running&&!raw.paused&&value==null);
   progress.hidden=!state.running&&!state.done;
   studioSetProgress(progress,value,!state.running||!!raw.paused);
   detail.textContent=state.running?state.detail:'';
   timing.textContent=[state.elapsed?'Elapsed '+state.elapsed:'',state.remaining].filter(Boolean).join(' · ');
   status.classList.toggle('duplicated-progress',state.running);if(!state.running&&status.textContent.trim()==='Ready')status.textContent='';
  };
  status.updateGeneration({});
  return card;
 };
 window.studioGeneration=function({kind,form,preview,run,cancel,normalLabel,valid,getJob,submit,log,feedback}){
  studioActionBar(run.parentElement,run,cancel,'Add the required inputs to continue.');
  const status=e('section',null,'generation-status shared-preview'),heading=e('strong','Ready'),detail=e('p','','note');
  const progress=meter('Generation progress'),line=studioProgressTrack(progress,8);
  const percentLabel=e('strong','—','generation-percent'),statusHeader=e('div',null,'generation-preview-header');statusHeader.append(heading,percentLabel);
  const clock=e('p','','note');
  const controls=e('div',null,'actions'),retry=e('button','Retry'),viewLog=e('button','View log'),next=e('button','Queue next'),pendingLabel=e('span','','note');
  controls.append(next,retry,viewLog,pendingLabel);status.append(statusHeader,line,detail,clock,controls);
  studioBindProgressCancel(status,cancel);
  const empty=preview.firstElementChild;
  const working=e('div',null,'generation-working '+kind),shape=e('div',null,'generation-shape'),caption=e('p','','note'),live=e('img');
  live.alt='Progressive generation preview';live.hidden=true;shape.append(live);working.append(shape,caption);working.hidden=true;preview.append(working);
  let last,queued,starting=false,current={running:false,stage:'Ready'},terminal=0,lastLive='',audio;
  function enable(){
   run.disabled=starting||current.running||!valid();
   run.classList.toggle('generating',current.running||starting);
   const label=current.running||starting?'Generating…':normalLabel();
   if(run.textContent!==label)run.textContent=label;
   cancel.disabled=!current.running;
   cancel.dataset.generationStatus=current.running?current.stage:'';
   cancel.classList.toggle('primary',current.running);
  }
  function setLocked(value){
   for(const input of (form.closest('.studio-input-shell')||form).querySelectorAll('input,textarea,select')){
    if(value&&!input.disabled){input.dataset.generationLock='true';input.disabled=true}
    if(!value&&input.dataset.generationLock){input.disabled=false;delete input.dataset.generationLock}
   }
  }
  function ensureWorking(){
   if(!working.isConnected)preview.append(working);
   if(empty&&!empty.isConnected)preview.prepend(empty);
  }
  async function start(job){
   if(starting||current.running||!job?.prompt?.trim())return;
   if(localStorage.studioCompletionChime==='true')try{audio??=new AudioContext();await audio.resume()}catch{}
   last=job;starting=true;enable();
   try{const message=await submit(job);feedback.textContent=message;if(message==='Added to Tasks.'){update({running:true,queued:true,request:job.prompt});retry.hidden=viewLog.hidden=true}}
   catch(error){feedback.textContent=String(error)}
   finally{starting=false;enable()}
  }
  function notify(){
   if(audio&&localStorage.studioCompletionChime==='true'){
    const oscillator=audio.createOscillator(),gain=audio.createGain(),now=audio.currentTime;
    oscillator.frequency.value=523.25;gain.gain.setValueAtTime(.045,now);gain.gain.exponentialRampToValueAtTime(.001,now+.22);oscillator.connect(gain);gain.connect(audio.destination);oscillator.start(now);oscillator.stop(now+.23);
   }
   if((document.hidden||!document.hasFocus())&&localStorage.studioCompletionNotification==='true'&&globalThis.Notification?.permission==='granted'){
    try{new Notification('CreativeStudio',{body:'Your image is ready.'})}catch{}
   }
  }
  next.onclick=()=>{
   if(queued)return;
   const dialog=e('dialog',null,'studio-dialog'),input=e('textarea'),add=e('button','Queue image','primary'),close=e('button','Cancel');
   input.rows=4;input.placeholder='Prompt for the next image';input.setAttribute('aria-label','Next image prompt');add.disabled=true;input.oninput=()=>add.disabled=!input.value.trim();
   close.onclick=()=>dialog.close();add.onclick=()=>{queued={...getJob(),prompt:input.value.trim()};pendingLabel.textContent='One image waiting';next.disabled=true;dialog.close()};
   dialog.append(e('h2','Queue the next image'),e('p','Uses the current model and settings.'),input,add,close);document.body.append(dialog);dialog.onclose=()=>dialog.remove();dialog.showModal();
  };
  retry.onclick=()=>{if(last)start(last)};
  viewLog.onclick=async()=>{
   const dialog=e('dialog',null,'studio-dialog'),close=e('button','Close');close.onclick=()=>dialog.close();dialog.onclose=()=>dialog.remove();
   dialog.append(e('h2','Generation log'),e('pre',await log(),'chat-code'),close);document.body.append(dialog);dialog.showModal();
  };
  run.onclick=()=>start(getJob());
  form.onkeydown=event=>{if(event.ctrlKey&&event.key==='Enter'){event.preventDefault();if(!run.disabled)run.click()}};
  function update(raw){
   if(starting&&!raw.running)return;
   const state=studioGenerationState(raw);
   current=state;setLocked(state.running);enable();
   percentLabel.textContent=state.percent==null?(raw.engine_waiting?'Waiting…':state.running?'':'—'):Math.min(state.running?99:100,Math.round(state.percent))+'%';
   heading.textContent=state.stage;detail.textContent=state.detail===state.stage?'':state.detail;
   studioLoadingText(heading,state.running&&!raw.paused&&state.percent==null);
   studioLoadingText(detail,state.running&&!raw.paused&&state.percent==null);
   status.classList.toggle('complete',state.done);
   progress.hidden=!state.running&&!state.done;
   studioSetProgress(progress,state.percent,!state.running||!!raw.paused);
   clock.textContent=[state.elapsed?'Elapsed '+state.elapsed:'',state.remaining].filter(Boolean).join(' · ');
   next.hidden=!state.running;next.disabled=!!queued;
   retry.hidden=!(state.failed||state.canceled)||!last;viewLog.hidden=!(state.failed||state.canceled);
   if(state.running){
    ensureWorking();working.hidden=false;if(empty)empty.hidden=true;
    caption.textContent=raw.generation_meta?.prompt||raw.request||last?.prompt||'';
    if(raw.live_preview&&raw.live_preview!==lastLive){lastLive=raw.live_preview;live.src=raw.live_preview}
    live.hidden=!raw.live_preview;
    shape.classList.toggle('has-live-preview',!!raw.live_preview);
   }else{
    working.hidden=true;live.removeAttribute('src');lastLive='';
    if(empty)empty.hidden=state.done;
   }
   if(!state.running&&raw.finished_at&&raw.finished_at!==terminal){
    terminal=raw.finished_at;
    if(state.done){status.classList.remove('flash');requestAnimationFrame(()=>status.classList.add('flash'));if(last)notify()}
    if(queued){const job=queued;queued=null;pendingLabel.textContent='';void start(job)}
   }
  }
  update({});
  function reportConnectionIssue(){
   if(!current.running)return;
   heading.textContent='Reconnecting to Creative Studio';
   percentLabel.textContent='';
   studioSetProgress(progress,null);
   detail.textContent='Waiting for an update from the app';
   cancel.dataset.generationStatus=heading.textContent;
  }
  return {element:status,update,enable,start,reportConnectionIssue,keepAlive:()=>form.isConnected||starting||current.running||!!queued};
 };
})();
