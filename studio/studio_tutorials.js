/* Desktop tours are opt-in. Tours only navigate reviewed studio views, never execute a task. */
(() => {
 const guides=window.studioTourGuide;
 if(!guides)return;
 const own=(x,k)=>Object.hasOwn(x,k), q=(s,n=document)=>n.querySelector(s);
 const make=(tag,text,cls)=>{const n=document.createElement(tag);if(text)n.textContent=text;if(cls)n.className=cls;return n};
 const tabs=(label)=>[...document.querySelectorAll('#page [aria-label="'+label+'"] button')];
 const ids=(label)=>tabs(label).find(n=>n.getAttribute('aria-pressed')==='true')?.textContent.trim();
 const modeGroups=[
  ['image','Image Studio modes',{'Generate':'image','Image Editing':'image-edit'}],
  ['three','3D Studio modes',{'Image to 3D':'three','Multiview':'multiview','Creative Assistant':'assistant','Flat 3D Cutout':'flat-cutout','Layered Color Print':'layered-relief','World Studio':'world'}],
  ['templates','Video Studio modes',{'Generate':'templates','Director Studio':'video-director','Timeline Editor':'video-timeline'}],
  ['voice','Audio Studio modes',{'Voice':'voice','Music':'music','Sound Effects':'audio-sound-effects','Transcription':'audio-transcription','Restoration':'audio-restoration','Audio Editing':'audio-edit'}],
  ['workflows','Workflow Studio modes',{'Local Canvas':'workflow-canvas','Templates & Runs':'workflow-templates'}]
 ];
 const training={datasets:'training',trainable:'training-models',plan:'training-plan',runner:'training-run',language:'training-language',media:'training-media',export:'training-export'};
 function route(){
  const active=q('aside [data-page][aria-current=page]')?.dataset.page;
  const page=q('#page');
  if(page&&!page.hidden){
   for(const [,label,map] of modeGroups){const name=ids(label);if(name&&own(map,name))return map[name]}
   const id=q('.training-tabs [aria-selected=true]',page)?.id;
   if(id?.startsWith('training-studio-tab-'))return training[id.slice(20)]||'training';
   if(page.dataset.kind==='workflows')return 'workflow-canvas';
  }
  return active&&own(guides,active)?active:null;
 }
 function navigate(key){
  if(key.startsWith('training-')||key==='training'){
   window.studioNavigate('training');
   const tab=Object.keys(training).find(k=>training[k]===key);
   if(tab)q('#training-studio-tab-'+tab)?.click();
   return;
  }
  const mode=modeGroups.find(([parent,,map])=>Object.values(map).includes(key)&&key!=='assistant');
  if(mode){
   const [parent,label,map]=mode;
   if(parent==='workflows'){
    if(key==='workflow-canvas')window.studioOpenLocalWorkflowCanvas?.();
    else window.studioOpenWorkflowTemplates?.();
   }else{
    window.studioNavigate(key==='music'?'music':parent);
    tabs(label).find(n=>map[n.textContent.trim()]===key)?.click();
   }
   return;
  }
  window.studioNavigate(key);
 }
 let data=null,tour=null,spot=null,start=null,notice=null,timer=0,pending=false,list=null,live=null,closeFocus=null;
 const visit=new Set();
 let autoBadge=null;
 const settings=()=>q('#studio-settings-panel-general');
 const textStatus=value=>{if(live?.isConnected)live.textContent=value};
 async function request(action,key=null,approved=false){
  const api=window.pywebview?.api;
  if(typeof api?.tutorial_preferences!=='function')return null;
  const result=await api.tutorial_preferences(action,key,approved);
  if(!result||!['pending','accepted','dismissed'].includes(result.home)||typeof result.disabled!=='boolean'||!result.routes)return null;
  data=result;
  return result;
 }
 const button=(label,action,cls)=>{const el=make('button',label,cls);el.type='button';el.onclick=action;return el};
 function updateList(){
  if(!list?.isConnected||!data)return;
  for(const row of list.querySelectorAll('li[data-guide]')){
   const status=data.routes[row.dataset.guide];
   q('small',row).textContent=status==='completed'?'Completed':status==='dismissed'?'Skipped':'';
  }
  const state=q('[data-guide-state]',settings());if(state)state.textContent=data.disabled?'Automatic guides are off.':data.home==='accepted'?'Automatic guides are on.':'Automatic guides haven’t been started.';
 }
 function mount(){
  const host=settings();if(!host||q('.studio-tutorial-settings',host))return;
  const card=make('section',null,'studio-tutorial-settings studio-settings-group');
  const title=make('h3','Workspace tutorials'),state=make('p',null,'note');state.dataset.guideState='';
  const desc=make('p','Replay a guide for any workspace. Replays never turn automatic guides back on or start a job.','note');
  const box=make('details'),summary=make('summary','Browse all '+Object.keys(guides).length+' guides');
  list=make('ul',null,'studio-tutorial-list');const filter=make('input');filter.type='search';filter.placeholder='Find a guide';filter.setAttribute('aria-label','Find a guide');
  for(const [key,[label]] of Object.entries(guides)){
   const row=make('li'),item=make('span',label),status=make('small',null,'note'),go=button('Replay',()=>replay(key,go));
   row.dataset.guide=key;go.setAttribute('aria-label','Replay '+label);row.append(item,status,go);list.append(row);
  }
  filter.oninput=()=>{const s=filter.value.trim().toLowerCase();for(const li of list.children)li.hidden=!li.firstChild.textContent.toLowerCase().includes(s)};
  box.append(summary,filter,list);
  const restart=button('Reset tutorial choices',async()=>{
   if(pending||!window.confirm('Clear your tutorial choices? On Home you can opt into automatic guides again.'))return;
   pending=true;
   try{
    if(!await request('reset',null,true))throw Error('Could not reset guides.');
    visit.clear();updateList();textStatus('Tutorial choices reset. Open Home to decide whether to turn guides on.');
   }catch{textStatus('Could not reset tutorial choices.')}finally{pending=false;schedule()}
  });
  const disable=button('Turn off automatic guides',async()=>{
   if(pending)return;pending=true;
   try{
    if(!await request('dismiss_all'))throw Error('Could not save guide settings.');
    closeTour(false);removeWelcome();updateList();textStatus('Automatic guides are off. You can still replay any guide.');
   }catch{textStatus('Could not save your guide settings.')}finally{pending=false;schedule()}
  });
  live=make('p',null,'note');live.setAttribute('role','status');
  const actions=make('div',null,'studio-tutorial-actions');actions.append(disable,restart);
  card.append(title,desc,state,box,actions,live);host.append(card);updateList();
 }
 function removeWelcome(){notice?.remove();notice=null}
 function openWelcome(){
  if(notice||q('.studio-dialog[open],dialog[open]'))return;
  const home=q('#page');if(!home||home.hidden)return;
  const card=make('section',null,'studio-tutorial-welcome card'),title=make('h2','Would you like a quick tour?');
  title.id='studio-tutorial-welcome-title';card.setAttribute('aria-labelledby',title.id);
  const body=make('p','Start with Home and get a short guide the first time you open each workspace. You can skip any guide or replay it later in Settings.','note');
  const message=make('p',null,'note');message.setAttribute('role','status');
  const actions=make('div',null,'studio-tutorial-actions');
  async function submit(action){
   if(pending)return;pending=true;for(const b of actions.children)b.disabled=true;
   try{
    if(!await request(action))throw Error('Could not save.');
    removeWelcome();updateList();
   }catch{message.textContent='Your choice could not be saved. Try again.'}finally{pending=false;for(const b of actions.children)b.disabled=false;schedule()}
  }
  actions.append(button('Start guided tours',()=>submit('accept_home'),'primary'),button('No thanks',()=>submit('dismiss_home')));
  card.append(title,body,actions,message);
  (q('.home-grid',home)||home.firstElementChild)?.before(card);if(!card.isConnected)home.prepend(card);
  notice=card;
 }
 const focusSafe=n=>{if(n?.isConnected&&n.getClientRects().length)n.focus({preventScroll:true})};
 function clearSpot(){if(spot?.isConnected)spot.removeAttribute('data-studio-tour-focus');spot=null}
 function closeTour(restore=true){
  if(!tour)return;
  clearSpot();tour.box.remove();tour=null;
  if(restore)focusSafe(closeFocus);
  closeFocus=null;
 }
 function elementFor(spec){
  if(!spec)return null;
  let candidates=[];
  if(spec.startsWith('?')){
   const name=spec.slice(1).toLowerCase();candidates=[...document.querySelectorAll('#page button,#page summary,#page a,aside button')].filter(n=>(n.getAttribute('aria-label')||n.textContent).trim().toLowerCase()===name);
  }else{
   candidates=[...document.querySelectorAll(spec)].filter(n=>n.closest('#page,main,aside'));
  }
  return candidates.find(n=>!n.closest('[hidden],.studio-tutorial-tour')&&n.getClientRects().length&&getComputedStyle(n).visibility!=='hidden')||null;
 }
 function render(first=false){
  if(!tour)return;
  clearSpot();
  const {key,index,box}=tour,[title,...steps]=guides[key],[label,selector,body]=steps[index];
  const old=document.activeElement?.dataset.tutorialAction;
  const heading=make('h2',title);heading.id='studio-tutorial-title';
  const counter=make('p','Step '+(index+1)+' of '+steps.length,'studio-tutorial-counter');
  const step=make('h3',label);const desc=make('p',body,'note');step.id='studio-tutorial-step';desc.id='studio-tutorial-description';
  spot=elementFor(selector);
  if(spot){
   spot.setAttribute('data-studio-tour-focus','');
   const rect=spot.getBoundingClientRect();
   if(rect.top<0||rect.bottom>window.innerHeight)spot.scrollIntoView({block:'nearest',inline:'nearest',behavior:'instant'});
  }
  const foot=make('div',null,'studio-tutorial-actions'),other=make('div',null,'studio-tutorial-actions'),message=make('p',null,'note');
  message.setAttribute('role','status');
  const tag=(name,action,cls)=>{const b=button(name,action,cls);b.dataset.tutorialAction=name;return b};
  const back=tag('Back',()=>{tour.index--;render()});back.disabled=index===0;
  const forward=index===steps.length-1?tag('Done',()=>finish('complete_route',message),'primary'):tag('Next',()=>{tour.index++;render()},'primary');
  const point=tag('Show me',()=>{const target=elementFor(selector);if(target)target.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'})});
  point.hidden=!spot;
  foot.append(back,forward,point);
  other.append(tag(tour.manual?'Close replay':'Skip this guide',()=>tour.manual?closeTour():finish('dismiss_route',message)),tag('Turn off all guides',()=>finish('dismiss_all',message)));
  box.replaceChildren(counter,heading,step,desc,foot,other,message);
  if(first)focusSafe(forward);
  else if(old==='Next'||old==='Back')focusSafe(old==='Back'&&!back.disabled?back:forward);
 }
 async function finish(action,message){
  if(!tour||pending)return;
  const current=tour;pending=true;
  try{
   if((!current.manual||action==='dismiss_all')&&!await request(action,action==='dismiss_all'?null:current.key))throw Error('Could not save.');
   visit.add(current.key);if(tour===current)closeTour();updateList();
  }catch{message.textContent='Your choice could not be saved. Try again.'}
  finally{pending=false;schedule()}
 }
 function open(key,manual=false,opener=null){
  if(tour||!own(guides,key)||q('dialog[open]'))return false;
  const box=make('section',null,'studio-tutorial-tour');
  box.setAttribute('role','region');box.setAttribute('aria-labelledby','studio-tutorial-title');box.setAttribute('aria-describedby','studio-tutorial-description');
  box.setAttribute('aria-live','polite');box.dataset.guide=key;
  closeFocus=opener||document.activeElement;
  tour={key,index:0,manual,box};document.body.append(box);render(true);return true;
 }
 function replay(key,opener){
  if(tour)closeTour(false);
  if(route()!==key)navigate(key);
  start={key,opener,deadline:Date.now()+1600};schedule();
 }
 function scan(){
  timer=0;mount();if(!data)return;
  const key=route();
  if(tour&&key&&key!==tour.key)closeTour(false);
  if(key!=='home')removeWelcome();
  if(start){
   if(Date.now()>start.deadline){start=null;textStatus('Could not open that guide right now.');return}
   if(key===start.key&&open(key,true,start.opener)){start=null;return}
   schedule();return;
  }
  if(pending||tour||!key||data.disabled)return;
  if(data.home==='pending'&&key==='home'){
   openWelcome();return;
  }
  if(data.home==='accepted'&&!visit.has(key)&&!own(data.routes,key))open(key);
 }
 function schedule(){if(!timer)timer=window.setTimeout(scan,75)}
 document.addEventListener('keydown',event=>{
  if(event.defaultPrevented||event.key!=='Escape'||!tour||q('dialog[open]'))return;
  if(!tour.box.contains(document.activeElement))return;
  event.preventDefault();visit.add(tour.key);closeTour(); // Escape closes for this session; Skip is the permanent choice.
 });
 async function init(){
  const page=q('#page'),sidebar=q('aside');if(!page||!sidebar)return;
  const obs=new MutationObserver(schedule);
  obs.observe(page,{childList:true,subtree:true,attributes:true,attributeFilter:['aria-pressed','aria-selected','data-kind','hidden']});
  obs.observe(sidebar,{subtree:true,attributes:true,attributeFilter:['aria-current']});
  document.body.addEventListener('close',schedule,true); // a native dialog may have temporarily deferred the guide.
  try{await request('status');schedule()}catch{}
 }
 if(window.pywebview)void init();else window.addEventListener('pywebviewready',()=>void init(),{once:true});
})();
