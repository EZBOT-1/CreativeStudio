window.openProjectFix = function () {
 const e=(tag,text,cls)=>{const node=document.createElement(tag);if(text!=null)node.textContent=text;if(cls)node.className=cls;return node};
 page.dataset.kind='codefix';page.hidden=false;frame.hidden=true;page.replaceChildren();page.scrollTop=0;
 document.querySelector('#title').textContent='Coding';
 document.querySelector('#subtitle').textContent='Find and fix problems in a local project';
 const layout=e('div',null,'studio-generation'),input=e('section',null,'card'),output=e('section',null,'card');
 const choose=e('button','Choose project folder','primary'),studio=e('button','Edit CreativeStudio source'),folder=e('p','No project selected.','note');
 const prompt=e('textarea');prompt.rows=6;prompt.maxLength=6000;prompt.placeholder='Example: Improve CreativeStudio’s layout on smaller screens.';
 prompt.setAttribute('aria-label','Describe the change');
 const actions=e('div',null,'actions'),fix=e('button','Prepare change review','primary'),cancel=e('button','Cancel'),undo=e('button','Undo latest checkpoint');
 const approve=e('button','Apply reviewed changes','primary'),discard=e('button','Discard proposal');
 const historyPanel=e('details'),historyList=e('div'),reviewControls=e('div',null,'actions');
 historyPanel.append(e('summary','Session change history'),historyList);
 reviewControls.append(approve,discard,undo);
 let currentReview=null,currentCheckpoint=null,checkpointFiles=[],writing=false,auditSignature='';
 const history=e('button','Open coding conversations');history.onclick=()=>window.openChat('code');
 const createNav=e('nav',null,'library-tabs studio-horizontal-tabs'),review=e('section',null,'card');
 const gitHelp=e('p','Review supported source files in the selected local Git root. Ignores sensitive or linked paths. No Git filters, commands from the project, or writes.','note');
 const gitStatus=e('p','Choose a repository folder first.','note'),gitText=e('pre',null,'chat-code');
 const gitActions=e('div',null,'actions'),openFix=e('button','Project Fix'),openGit=e('button','Git Review');
 const gitTools=[];let gitMode=false,gitRoot=null,gitBusy=false,gitRequest=0;
 createNav.setAttribute('aria-label','Coding Studio modes');gitStatus.setAttribute('role','status');
 createNav.append(openFix,openGit);
 for(const [name,mode] of [['Status','status'],['Unstaged diff','diff'],['Staged diff','staged']]){
  const button=e('button',name);button.type='button';button.disabled=true;
  button.onclick=async()=>{
   if(!gitRoot||gitBusy)return;
   const id=++gitRequest;gitBusy=true;for(const item of gitTools)item.disabled=true;
   gitText.textContent='';gitStatus.textContent='Checking selected repository.';
   try{
    const value=await pywebview.api.project_fix_git(mode);
    if(id!==gitRequest||!layout.isConnected)return;
    gitText.textContent=value;gitStatus.textContent=name+' ready.';
   }catch(error){if(id===gitRequest)gitStatus.textContent=String(error)}
   finally{if(id===gitRequest){gitBusy=false;for(const item of gitTools)item.disabled=!gitRoot}}
  };
  gitTools.push(button);gitActions.append(button)
 }
 review.hidden=true;review.append(e('h2','Read-only Git Review','stage-title'),gitHelp,gitActions,gitStatus,gitText);
 function mode(value){
  gitMode=value;prompt.hidden=actions.hidden=output.hidden=value;review.hidden=!value;
  openFix.classList.toggle('active',!value);openGit.classList.toggle('active',value);
  openFix.setAttribute('aria-pressed',String(!value));openGit.setAttribute('aria-pressed',String(value));
 }
 openFix.onclick=()=>mode(false);openGit.onclick=()=>mode(true);
 actions.append(fix,cancel);input.append(e('h2','Project','stage-title'),choose,studio,folder,prompt,actions,e('p','The local model proposes source edits. Inspect the diff and apply only the changes you approve. Project commands and tests are not run.','note'),history);
 const status=e('p','Choose a project folder.','status'),progress=e('progress'),diagnosis=e('p'),inspected=e('p','','note'),changes=e('div');
 progress.max=100;progress.hidden=true;output.append(e('h2','Change review','stage-title'),status,progress,diagnosis,inspected,changes,reviewControls,historyPanel);
 layout.append(input,output,review);page.append(createNav,e('h1','Coding'),layout);mode(false);
 studioActionBar(actions,fix,cancel,'Choose a project and describe the change.');
 studioProgressPreview(status,progress,cancel);
 let signature='',override='',busy=false;
 function apply(state){
  folder.textContent=state.root||'No project selected.';
  if(gitRoot!==state.root){
   gitRoot=state.root;gitRequest++;gitBusy=false;gitText.textContent='';
   gitStatus.textContent=gitRoot?'Choose the scoped status or a diff.':'Choose a repository folder first.';
  }
  for(const button of gitTools)button.disabled=gitBusy||!gitRoot;
  status.textContent=override||state.message;status.updateGeneration(state);
  currentReview=state.review||null;currentCheckpoint=state.checkpoint||null;checkpointFiles=state.checkpoint_files||[];
  choose.disabled=studio.disabled=state.running||writing||!!currentReview;
  fix.disabled=state.running||writing||!state.root||!!currentReview;
  cancel.disabled=!state.running;
  approve.hidden=discard.hidden=!currentReview;
  approve.disabled=discard.disabled=state.running||writing||!currentReview;
  undo.disabled=state.running||writing||!currentCheckpoint||!!currentReview;
  const audit=JSON.stringify(state.audit||[]);
  if(audit!==auditSignature){
   auditSignature=audit;historyList.replaceChildren();
   for(const item of state.audit||[]){
    const entry=e('details');entry.append(e('summary',item.action+' · '+new Date(item.at*1000).toLocaleString()));
    for(const file of item.files||[])entry.append(e('p',file.file+' | before '+file.base_sha256+' | after '+file.applied_sha256,'note'));
    historyList.append(entry);
   }
   if(!historyList.children.length)historyList.append(e('p','No changes in this project session.','note'));
  }
  progress.hidden=!state.running;
  if(state.overall_percent==null)progress.removeAttribute('value');else progress.value=state.overall_percent;
  diagnosis.textContent=state.diagnosis;inspected.textContent=state.inspected?.length?'Inspected: '+state.inspected.join(', '):'';
  const next=JSON.stringify(state.changed||[]);
  if(next===signature)return;
  signature=next;changes.replaceChildren();
  for(const row of state.changed||[]){const item=e('details');item.open=!!currentReview;
   item.append(e('summary',row.file),e('pre',row.diff,'chat-code'));changes.append(item)}
 }
 async function refresh(){
  if(busy||!layout.isConnected)return;busy=true;
  try{const state=await pywebview.api.project_fix_status();if(layout.isConnected)apply(state)}
  catch(error){status.textContent=String(error)}
  finally{busy=false}
 }
 choose.onclick=async()=>{override='';try{const state=await pywebview.api.project_fix_choose();if(state)apply(state)}catch(error){override=String(error);status.textContent=override}};
 studio.onclick=async()=>{override='';try{const state=await pywebview.api.project_fix_choose_studio();if(state){apply(state);prompt.focus()}}catch(error){override=String(error);status.textContent=override}};
 fix.onclick=async()=>{override='';try{const result=await pywebview.api.project_fix_start(prompt.value);if(result==='Added to Tasks.')prompt.value='';else override=result;refresh()}catch(error){override=String(error);status.textContent=override}};
 cancel.onclick=async()=>{override='';await pywebview.api.project_fix_cancel();refresh()};
 async function change(fn){
  if(writing)return;
  writing=true;approve.disabled=discard.disabled=undo.disabled=true;override='';
  try{const state=await fn();apply(state)}
  catch(error){override=String(error);status.textContent=override}
  finally{writing=false;void refresh()}
 }
 approve.onclick=()=>{const ticket=currentReview;if(ticket&&confirm('Apply exactly the source changes shown in this review?'))void change(()=>pywebview.api.project_fix_apply(ticket,true))};
 discard.onclick=()=>{const ticket=currentReview;if(ticket)void change(()=>pywebview.api.project_fix_discard(ticket))};
 undo.onclick=()=>{
  const ticket=currentCheckpoint;
  if(ticket&&confirm('Restore only these files if they still match the applied checkpoint?\n\n'+checkpointFiles.join('\n')))
   void change(()=>pywebview.api.project_fix_undo(ticket,true));
 };
 refresh();const timer=setInterval(()=>{if(layout.isConnected)refresh();else clearInterval(timer)},700);
};
