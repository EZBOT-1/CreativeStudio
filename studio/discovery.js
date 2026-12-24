/* Browse publisher metadata; Install opens a review, never an automatic download. */
window.openDiscovery=async function({container=null,autoSearch=true}={}){
 const target=container||page;
 const handoff=window.studioPendingModelSearch;window.studioPendingModelSearch=null;
 if(!container){frame.hidden=true;page.hidden=false;}
 target.replaceChildren();
 const e=(tag,text,cls)=>{const n=document.createElement(tag);if(text)n.textContent=text;if(cls)n.className=cls;return n};
 target.append(e('div','EXPLORE OPEN MODELS','eyebrow'),e('h1','Discover more models'),e('p','Find local AI models. Install reviews verified workflows or selected public model files before downloading.'));
 const controls=e('div',null,'library-toolbar'),category=e('select'),query=e('input'),sort=e('select'),go=e('button','Search','primary');
 for(const name of ['Images','3D models','Voice','Music','LLMs']){const o=e('option',name);category.append(o)}for(const [value,label] of [['downloads','Most downloaded'],['newest','Recently updated']]){const o=e('option',label);o.value=value;sort.append(o)}sort.setAttribute('aria-label','Model sorting');query.type='search';query.placeholder='Search by name, such as Qwen or Hunyuan3D';query.setAttribute('aria-label','Search public models');controls.append(category,query,sort,go);target.append(controls);
 const suggestions=e('div',null,'library-tabs'),status=e('p','','note'),list=e('div',null,'model-grid'),more=e('button','Load more');target.append(suggestions,status,list,more);let pageNumber=0,busy=false;
 let workflows;
 function appendWorkflowActions(card,model,catalog){
  const repo=model.repo.toLowerCase();
  const details=[];
  const conversions={
   'microsoft/trellis.2-4b':['pixel-trellis-gguf','pixel-trellis-blackwell'],
   'aero-ex/trellis2-gguf':['pixel-trellis-gguf'],
   'aero-ex/pixal3d-gguf':['pixel-pixal-gguf'],
  };
  const matches=catalog.filter(item=>
   (item.repo?.toLowerCase()===repo)||conversions[repo]?.includes(item.id));
  for(const item of matches)details.push(item.name+': '+(item.installed?'Installed':item.hardware_reason||item.status||'Not installed'));
  if(repo==='microsoft/trellis-image-large'){
   const setup=e('button','Set up TRELLIS v1 Multiview','primary');
   setup.onclick=()=>{try{localStorage.setItem('model-multiview-mesh','trellis-v1')}catch{}window.studioNavigate?.('multiview')};
   card.append(setup);
  }
  if(repo==='stepfun-ai/step1x-3d'){
   const setup=e('button','Open Step1X-3D','primary');
   setup.onclick=()=>{try{localStorage.setItem('model-three-mesh','step1x-3d')}catch{}window.studioNavigate?.('three')};
   card.append(setup);
  }
  if(repo==='vast-ai/triposf'){
   const setup=e('button','Connect TripoSF runtime'),run=e('button','Reconstruct a mesh','primary'),feedback=e('p','','note');
   const hi3d=studioHi3dControl('triposf');
   setup.onclick=async()=>{
    if(!window.confirm('Connect a trusted local TripoSF folder. Creative Studio will run its CUDA dependency check.'))return;
    try{feedback.textContent=await pywebview.api.configure_native_mesh('triposf')}catch(error){feedback.textContent=String(error)}
   };
   run.onclick=async()=>{
    try{feedback.textContent=await pywebview.api.run_triposf(hi3d.read());if(feedback.textContent==='Added to Tasks.')window.studioNavigate?.('tasks')}catch(error){feedback.textContent=String(error)}
   };
   card.append(e('p','Reconstruct an existing mesh with the TripoSF VAE. Requires a configured local CUDA runtime and weights.','note'),hi3d.element,setup,run,feedback);
  }
  return {matches,details};
 }
 const validRepo=repo=>typeof repo==='string'&&/^[a-z0-9_.-]+\/[a-z0-9_.-]+$/i.test(repo)&&!repo.includes('..');
 const weightFile=name=>/\.(safetensors|gguf|onnx|npz|tflite)$/i.test(name);
 const configFile=name=>/\.(json|txt|model|tiktoken|yaml|yml)$/i.test(name);
 const readableSize=bytes=>bytes<1e6?(bytes/1e3).toFixed(1)+' KB':bytes<1e9?(bytes/1e6).toFixed(1)+' MB':(bytes/1e9).toFixed(2)+' GB';
 const canInstall=item=>item.install_enabled&&!item.hardware_blocked&&!item.hardware_ineligible&&!item.reference_only;
 const canOpen=item=>item.installed&&!item.hardware_blocked&&!item.hardware_ineligible;
 function openInstalled(item){if(item.pixel_id)openPixelStudio(item.pixel_id);else if(item.template)openTemplateStudio(item.id);else window.studioNavigate?.('models')}
 function publisherLink(repo,feedback){
  const publisher=e('button','Publisher & license','discovery-secondary');publisher.type='button';
  publisher.onclick=async()=>{try{await pywebview.api.chat_open_web_url('https://huggingface.co/'+repo)}catch(err){feedback.textContent=String(err)}};return publisher;
 }
 async function showFiles(model,card,kind){
  const repo=model.repo;if(!validRepo(repo))return;
  let panel=card.querySelector('.file-picker');if(panel){panel.hidden=!panel.hidden;return}
  panel=e('div',null,'file-picker');card.append(panel);panel.append(e('p','Checking available model files.'));
  try{
   const files=(await pywebview.api.remote_files(repo)).filter(f=>typeof f.name==='string'&&Number.isSafeInteger(f.size)&&f.size>0&&(weightFile(f.name)||configFile(f.name)));
   panel.replaceChildren(e('h3','Review model files'),e('p','License: '+(model.license||'Review publisher license'), 'note'),publisherLink(repo,status),e('p','Files only. No tested Creative Studio workflow is available for these weights. A compatible runtime and workflow are needed before generation. Repository scripts and unsupported binary formats are not installed.','note'));
   const weights=files.filter(f=>weightFile(f.name));if(!weights.length){panel.append(e('p','No supported model weights found. The repository cannot be installed through this file importer.','note'));return}
   panel.append(e('p','Choose the exact model weights or quantization, plus required configuration files. Check every shard for split weights.','note'));
   const boxes=[];for(const f of files){const label=e('label',null,'remote-file'),box=e('input');box.type='checkbox';box.value=f.name;box.dataset.bytes=f.size;box.checked=weights.length===1&&weightFile(f.name);boxes.push(box);label.append(box,e('span',f.name+' · '+readableSize(f.size)));panel.append(label)}
   const total=e('p','','note'),accept=e('input');accept.type='checkbox';accept.checked=false;
   const approval=e('label',null,'remote-file');approval.append(accept,e('span','I accept the publisher license and approve downloading the selected files.'));
   const install=e('button','Install files','primary'),cancel=e('button','Cancel');const feedback=e('p','','note');let pending=false;
   function refresh(){const selected=boxes.filter(b=>b.checked);total.textContent=selected.length?readableSize(selected.reduce((n,b)=>n+Number(b.dataset.bytes),0))+' selected':'No files selected';install.disabled=pending||!accept.checked||!selected.some(b=>weightFile(b.value));for(const box of boxes)box.disabled=pending;accept.disabled=cancel.disabled=pending;}
   for(const box of boxes)box.onchange=refresh;accept.onchange=refresh;cancel.onclick=()=>{if(!pending)panel.remove()};
   install.onclick=async()=>{if(install.disabled||pending)return;pending=true;refresh();try{
    const selected=boxes.filter(b=>b.checked),manifest=Object.fromEntries(selected.map(b=>[b.value,Number(b.dataset.bytes)]));
    const result=await pywebview.api.download_remote(repo,selected.map(b=>b.value),kind,accept.checked,manifest);feedback.textContent=result;
    if(result==='Download started.')window.studioNavigate?.('tasks');
   }catch(err){feedback.textContent=String(err)}finally{pending=false;refresh()}};
   const actions=e('div',null,'actions');actions.append(install,cancel);panel.append(total,approval,actions,feedback);refresh();
  }catch(err){panel.replaceChildren(e('p','Cannot install this repository: '+err,'note'))}
 }
 function attachInstall(card,model,kind,catalog,availability){
  if(!validRepo(model.repo)){availability.textContent='Invalid publisher repository';return;}
  const actions=e('div',null,'actions discovery-actions'),details=e('details'),summary=e('summary','Details & license');details.append(summary);
  const matches=appendWorkflowActions(details,model,catalog).matches;
  for(const item of matches)details.append(e('p',item.name+': '+(item.installed?'Installed':item.hardware_reason||item.status||'Not installed'),'note'));
  const candidates=matches.filter(item=>canInstall(item)&&!item.installed),installed=matches.filter(canOpen);
  const statusNote=e('span','','note');
  const install=e('button',candidates.length||!matches.length?'Install':installed.length?'Open':'Install unavailable','primary');
  install.type='button';actions.append(install);details.append(publisherLink(model.repo,statusNote));
  details.append(e('p','Publisher added: '+(model.created_at||'not supplied')+' · Updated: '+(model.updated_at||'not supplied'),'note'),e('p',(model.likes==null?'Community likes unavailable':model.likes+' community likes')+' · '+(model.user_review?'Your review: '+'★'.repeat(model.user_review.stars):'No personal review saved'),'note'));
  function run(item){return window.reviewCatalogInstall(item,message=>{statusNote.textContent=message;if(message==='Verified installation started.')window.studioNavigate?.('tasks')})}
  if(candidates.length){
   availability.textContent='Verified installation plan available';
   install.onclick=()=>{if(candidates.length===1)return run(candidates[0]);let picker=card.querySelector('.file-picker');if(picker){picker.hidden=!picker.hidden;return}picker=e('div',null,'file-picker');const variant=e('select');variant.setAttribute('aria-label','Model variant');for(const item of candidates){const o=e('option',item.name);o.value=item.id;variant.append(o)}const next=e('button','Review installation','primary');next.onclick=()=>{const item=candidates.find(row=>row.id===variant.value);if(item)return run(item)};picker.append(e('p','Choose the compatible variant to install.'),variant,next);card.append(picker)};
  }else if(installed.length){availability.textContent='Installed';install.onclick=()=>openInstalled(installed[0]);}
  else if(matches.length){availability.textContent=matches[0].hardware_reason||matches[0].status||'No verified installation for this hardware';install.disabled=true;}
  else{availability.textContent='Search for a publisher workflow or compatible local template';install.onclick=async()=>{
   let panel=card.querySelector('.workflow-search-picker');if(panel){panel.hidden=!panel.hidden;return;}
   panel=e('div',null,'card workflow-search-picker');card.append(panel);
   install.disabled=true;
   try{if(window.reviewMarketplaceWorkflowDiscovery)await window.reviewMarketplaceWorkflowDiscovery(panel,model.repo,{filesFallback:()=>showFiles(model,card,kind)});else await showFiles(model,card,kind)}finally{install.disabled=false}
  };}
  for(const item of installed){const open=e('button','Open '+item.name);open.onclick=()=>openInstalled(item);details.append(open);}
  card.append(actions,statusNote,details);
 }
 async function search(reset=true){
  if(busy)return;const kind=category.value;busy=true;go.disabled=true;more.disabled=true;
  if(reset){pageNumber=0;list.replaceChildren()}
  status.textContent='Searching public models…';
  try{
   workflows ||= pywebview.api.catalog_models().catch(()=>[]);
   const [data,catalog]=await Promise.all([pywebview.api.discover_models(kind,query.value,pageNumber,sort.value),workflows]);
   if(!target.isConnected)return;
   suggestions.replaceChildren();
   const terms=kind==='3D models'?[...new Set([...data.suggestions,'Step1X-3D','TripoSF'])]:data.suggestions;
   for(const term of terms){const b=e('button',term);b.onclick=()=>{query.value=term;search()};suggestions.append(b)}
   for(const m of data.models){
    const card=e('article',null,'card discovery-card'),availability=e('p','','model-purpose');
    card.append(e('b',m.repo),e('p',m.task+' · License: '+m.license,'note'),availability);
    attachInstall(card,m,kind,catalog,availability);list.append(card);
   }
   more.hidden=!data.more;
   status.textContent=data.models.length?'Public downloads; license terms and hardware requirements vary.':'No matching public models. Try a family name above.';
   pageNumber++;
  }catch(err){status.textContent='Search unavailable: '+err}
  finally{busy=false;go.disabled=false;more.disabled=false}
 }
 if(autoSearch){category.onchange=sort.onchange=()=>search();}
 go.onclick=()=>search();query.onkeydown=event=>{if(event.key==='Enter')search()};more.onclick=()=>search(false);
 if(handoff){
  query.value=handoff.query||'';
  if(/sandflow|dust|3d/i.test(query.value))category.value='3D models';
  if(handoff.repo&&/^[a-z0-9_.-]+\/[a-z0-9_.-]+$/i.test(handoff.repo)&&!handoff.repo.includes('..')){
   const direct=e('article',null,'card'),availability=e('p','','model-purpose');
   direct.append(e('b',handoff.repo),e('p','Publisher link supplied by you. Install starts a model review, not a download.','note'),availability);
   const install=e('button','Install','primary');install.onclick=async()=>{install.disabled=true;try{workflows ||= pywebview.api.catalog_models().catch(()=>[]);const catalog=await workflows;install.remove();attachInstall(direct,{repo:handoff.repo,license:'Review publisher license'},category.value,catalog,availability);const next=direct.querySelector('.discovery-actions .primary');if(next&&!next.disabled)await next.onclick()}finally{install.disabled=false}};
   direct.append(install);target.insertBefore(direct,list);
  }
 }
 if(autoSearch)await search();else{more.hidden=true;status.textContent='Press Search to look up public metadata on Hugging Face.';}
};
