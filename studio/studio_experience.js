// Consistent light dismissal for every present and future native modal.
// Wait for a complete primary-pointer gesture on the backdrop, then use
// cancel semantics (not an affirmative return value). Never click through
// to the newly uncovered UI, or ignore a dialog's guarded cancel handler.
(()=>{
 let gesture=null,released=null;
 const reset=()=>{gesture=null;released=null};
 function backdrop(event){
  const dialog=event.target;
  if(!(dialog instanceof HTMLDialogElement)||!dialog.open||!dialog.matches(':modal'))return null;
  const r=dialog.getBoundingClientRect();
  return event.clientX<r.left||event.clientX>=r.right||event.clientY<r.top||event.clientY>=r.bottom?dialog:null;
 }
 document.addEventListener('pointerdown',event=>{
  reset();const target=backdrop(event);
  if(target&&event.isPrimary!==false&&event.button===0)gesture={target,id:event.pointerId};
 },true);
 document.addEventListener('pointerup',event=>{
  const target=backdrop(event);
  released=gesture&&target===gesture.target&&gesture.id===event.pointerId?target:null;gesture=null;
 },true);
 document.addEventListener('pointercancel',reset,true);
 window.addEventListener('blur',reset);
 document.addEventListener('close',event=>{if(gesture?.target===event.target||released===event.target)reset()},true);
 document.addEventListener('click',event=>{
  const target=backdrop(event),dismiss=target&&released===target&&event.button===0;
  reset();if(!target)return;
  event.preventDefault();event.stopImmediatePropagation();
  if(!dismiss)return;
  // The cancel event allows active setup/transfer dialogs to remain open.
  if(typeof target.requestClose==='function')target.requestClose('');
  else if(target.dispatchEvent(new Event('cancel',{cancelable:true})))target.close('');
 },true);
})();
(()=>{'use strict';
 let mode='advanced',initialized=false,pending=false,dialog=null,saveBusy=false;
 const root=document.documentElement,make=(tag,text,cls)=>{const n=document.createElement(tag);if(text)n.textContent=text;if(cls)n.className=cls;return n};
 const page=()=>document.querySelector('#page');
 window.studioExperienceMode=()=>mode;
 window.studioSimpleActive=()=>mode==='simple'&&page()?.dataset.studioDetail!=='open';
 window.studioMarkAdvanced=node=>{if(node)node.dataset.studioAdvanced='';return node};
 function reconcile(){
  const p=page();if(!p)return;
  let toggle=p.querySelector(':scope > .studio-simple-toggle');
  if(!toggle)delete p.dataset.studioDetail;
  if(mode!=='simple'||!p.querySelector('[data-studio-advanced]')){
   toggle?.remove();return;
  }
  if(!toggle){
   toggle=make('button','Advanced settings','studio-simple-toggle');toggle.type='button';
   toggle.onclick=()=>{p.dataset.studioDetail=p.dataset.studioDetail==='open'?'closed':'open';reconcile();document.dispatchEvent(new CustomEvent('studioexperiencechange'))};
   p.prepend(toggle);
  }
  const expanded=p.dataset.studioDetail==='open',text=expanded?'Hide advanced settings':'Advanced settings';
  if(toggle.textContent!==text)toggle.textContent=text;
  if(toggle.getAttribute('aria-expanded')!==String(expanded))toggle.setAttribute('aria-expanded',String(expanded));
 }
 function apply(value){mode=value==='simple'?'simple':'advanced';root.dataset.studioExperience=mode;if(page())delete page().dataset.studioDetail;reconcile();document.dispatchEvent(new CustomEvent('studioexperiencechange'))}
 async function save(value){
  if(saveBusy)return false;saveBusy=true;
  try{const saved=await pywebview.api.save_app_settings({workspace_experience:value});if(saved?.workspace_experience!==value)throw Error('The PC did not confirm this preference.');pending=false;apply(value);return true}
  finally{saveBusy=false}
 }
 function startupChoice(){
  if(!pending||dialog?.isConnected||!document.body)return;
  dialog=make('dialog',null,'studio-dialog studio-experience-choice');dialog.setAttribute('aria-labelledby','studio-experience-title');
  const title=make('h2','Make CreativeStudio yours');title.id='studio-experience-title';title.tabIndex=-1;
  const note=make('p','Choose the workspace that feels right for you.','studio-experience-intro');
  const feedback=make('p','','studio-experience-feedback');feedback.setAttribute('role','status');
  const choices=make('div',null,'studio-experience-options');
  const icon=kind=>{
   const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('width','24');svg.setAttribute('height','24');svg.setAttribute('aria-hidden','true');
   const path=document.createElementNS(ns,'path');path.setAttribute('fill','none');path.setAttribute('stroke','currentColor');path.setAttribute('stroke-width','1.7');path.setAttribute('stroke-linecap','round');path.setAttribute('stroke-linejoin','round');
   path.setAttribute('d',kind==='simple'?'M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8L12 3z M19 15v4 M17 17h4 M5 15v2 M4 16h2':'M4 6h16 M4 12h16 M4 18h16 M8 4v4 M16 10v4 M11 16v4');svg.append(path);
   const shell=make('span',null,'studio-experience-icon');shell.append(svg);return shell;
  };
  const choice=(kind,name,description,label)=>{
   const b=make('button',null,'studio-experience-option'+(kind==='simple'?' is-recommended':''));
   b.type='button';b.setAttribute('aria-label',label);
   const top=make('span',null,'studio-experience-option-top');top.append(icon(kind));if(kind==='simple')top.append(make('span','Recommended','studio-experience-badge'));
   const heading=make('span',name,'studio-experience-option-name');
   const copy=make('span',description,'studio-experience-option-copy');
   const action=make('span','Choose '+name,'studio-experience-option-action');action.append(make('span',' ›','studio-experience-arrow'));
   b.append(top,heading,copy,action);return b;
  };
  const simple=choice('simple','Simple','Essential tools and smart defaults.','Simple \u2014 recommended for beginners');
  const advanced=choice('advanced','Advanced','Full control over every available setting.','Advanced \u2014 all controls');
  const decide=async value=>{simple.disabled=advanced.disabled=true;const selected=value==='simple'?simple:advanced;selected.classList.add('is-saving');feedback.textContent='Saving your preference…';try{if(await save(value)){dialog.close();dialog.remove();dialog=null}}catch(error){feedback.textContent=String(error);selected.classList.remove('is-saving')}finally{simple.disabled=advanced.disabled=false}};
  simple.onclick=()=>void decide('simple');advanced.onclick=()=>void decide('advanced');
  dialog.oncancel=event=>{event.preventDefault();void decide('advanced')};
  choices.append(simple,advanced);
  const foot=make('p','You can switch modes anytime in Settings.','studio-experience-footer');
  dialog.append(title,note,choices,foot,feedback);document.body.append(dialog);dialog.showModal();title.focus();
 }
 window.mountStudioExperienceSettings=(host,values={})=>{
  const card=make('section',null,'card'),label=make('label','Workspace experience'),select=make('select');select.setAttribute('aria-label','Workspace experience');
  select.add(new Option('Simple — essential tools','simple'));select.add(new Option('Advanced — all controls','advanced'));
  select.value=values.workspace_experience==='simple'?'simple':'advanced';
  const note=make('p','Simple hides optional technical controls while preserving your saved settings. Use Advanced settings within an eligible workspace to show them for that session.','note'),status=make('p','','note');status.setAttribute('role','status');label.append(select);
  select.onchange=async()=>{const before=mode,next=select.value;select.disabled=true;try{if(await save(next))status.textContent='Saved.';else select.value=before}catch(error){select.value=before;status.textContent=String(error)}finally{select.disabled=false}};
  card.append(make('h3','Simple or Advanced mode'),label,note,status);const updates=host.querySelector(':scope > #studio-general-app-updates');if(updates)updates.after(card);else host.prepend(card);
 };
 async function init(){
  if(initialized||!window.pywebview?.api?.app_settings)return;initialized=true;
  try{const data=await pywebview.api.app_settings();const value=data?.values?.workspace_experience;pending=value==='unconfigured';apply(value);startupChoice()}catch(error){console.warn('Workspace preference unavailable; retaining Advanced mode.',error)}
 }
 function ready(){if(page())new MutationObserver(reconcile).observe(page(),{childList:true,subtree:true});void init();startupChoice()}
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',ready,{once:true});else ready();
 window.addEventListener('pywebviewready',()=>void init(),{once:true});
})();

