/* Local video and specialist 3D workflows. All controls use the app theme. */
(()=>{
 const references=new Map();
 const e=(tag,text,cls)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n};
 const nav=e('button',null,'nav');nav.append(e('span','▷','icon'),e('span','Video studio'));nav.dataset.page='templates';document.querySelector('[data-page=three]').after(nav);
 window.openTemplateStudio=async(selected,origin,initialPrompt,embeddedHost=null)=>{
  const embed=origin==='media'&&embeddedHost instanceof HTMLElement,host=embed?embeddedHost:page;
  if(!embed){document.querySelectorAll('.nav').forEach(n=>n.classList.toggle('active',n===nav));page.dataset.kind='templates';page.hidden=false;frame.hidden=true;page.replaceChildren(e('div','LOCAL VIDEO & 3D','eyebrow'),e('h1','Video studio'),e('p','Choose a local ComfyUI workflow. Install its models from the library, then add the inputs it needs.'));page.scrollTop=0;document.querySelector('#title').textContent='Video studio';document.querySelector('#subtitle').textContent='Local generation with official ComfyUI templates';}
  const card=e('div',null,'card'),output=e('section',null,'card'),layout=e('div',null,'studio-generation'),model=e('select'),prompt=e('textarea'),uploads=e('div',null,'views-grid'),settings=e('details'),status=e('div','Ready','status'),run=e('button','Generate','primary'),cancel=e('button','Cancel'),save=e('button','Save result'),preview=e('div'),bar=e('progress'),timing=e('p','','note'),actions=e('div',null,'actions');model.setAttribute('aria-label','Workflow model');prompt.placeholder='Describe the scene, motion, or object';if(typeof initialPrompt==='string')prompt.value=initialPrompt.slice(0,3000);prompt.rows=4;uploads.style.gridTemplateColumns='repeat(auto-fit,minmax(180px,1fr))';bar.max=100;bar.value=0;actions.append(run,cancel,save);save.disabled=true;run.disabled=true;cancel.disabled=true;settings.append(e('summary','Model Settings'));const keyControls=e('div',null,'native-settings');const controls={};settings.append(keyControls);
  async function showControls(id){
   const fields=await pywebview.api.template_model_settings(id);
   if(!card.isConnected||model.value!==id)return;
   keyControls.replaceChildren();for(const key of Object.keys(controls))delete controls[key];
   for(const [key,definition] of Object.entries(fields)){
    const label=e('label',definition.label),input=e('input');input.type='number';input.step=definition.step;
    input.min=definition.min;input.max=definition.max;input.placeholder=String(definition.default);
    const storage='template-model-settings:'+id+':'+key;input.value=localStorage.getItem(storage)||'';
    input.onchange=()=>{if(input.checkValidity()){if(input.value==='')localStorage.removeItem(storage);else localStorage.setItem(storage,input.value)}};
    label.append(input);keyControls.append(label);controls[key]=input;
   }
   diagnosticFields=Object.keys(fields).join(', ');
   renderDiagnostics();
   if(!keyControls.childElementCount)keyControls.append(e('p','This workflow uses its built-in defaults.','note'));
  }
  const preset=e('select'),presetLabel=e('label','Quality preset');
  for(const option of ['Fast','Balanced','Quality'])preset.add(new Option(option,option));
  preset.value=localStorage.studioTemplatePreset||'Balanced';
  preset.onchange=()=>localStorage.studioTemplatePreset=preset.value;
  preset.title='Adjust sampling on workflows with a configurable schedule. Few-step models retain their trained settings.';
  presetLabel.append(preset);
  const modelLabel=e('label','Model / workflow'), choices=e('div',null,'template-input-choices');
 const mode=e('select'),modeLabel=e('label','Workspace mode'),modeNote=e('p','','note');
 const diagnostic=e('details'),diagnosticBody=e('dl');
 diagnostic.append(e('summary','Workflow diagnostics'),diagnosticBody);
 diagnostic.hidden=true;
 for(const value of ['Simple','Advanced','Expert'])mode.add(new Option(value,value));
 modeLabel.append(mode);modeNote.setAttribute('role','status');
 let activeMode='Advanced', modeKey='', diagnosticFields='';
 function getMode(){
  try{const prior=localStorage.getItem(modeKey);return ['Simple','Advanced','Expert'].includes(prior)?prior:'Advanced'}
  catch{return 'Advanced'}
 }
 function applyMode(value){
  activeMode=value;
  presetLabel.hidden=value==='Simple';
  // The existing stylesheet gives labels display:grid; hidden still needs an
  // explicit display override for browsers with a weak UA [hidden] rule.
  presetLabel.style.display=value==='Simple'?'none':'';
  settings.hidden=value==='Simple';
  editWorkflow.hidden=value==='Simple';
  diagnostic.hidden=value!=='Expert';
  if(diagnostic.hidden)diagnostic.open=false;
  modeNote.textContent=value==='Simple'?
   'Uses Balanced settings and ignores saved fine-tuning for this run. Required uploads and output choices stay visible.':
   value==='Expert'?'Advanced controls plus read-only workflow and model information.':
   'Fine-tune the quality and model settings this workflow supports.';
 }
  const promptLabel=e('label',null,'template-prompt');
  modelLabel.append(model);
  choices.append(modelLabel,modeLabel,presetLabel);
  promptLabel.append(e('span','Prompt'),prompt);
  card.append(e('h2','Inputs','stage-title'),uploads,choices,modeNote,settings,diagnostic,promptLabel,actions);output.append(e('h2','Preview','stage-title'),status,bar,timing,preview);layout.append(card,output);host.append(layout);studioActionBar(run.parentElement,run,cancel,'Complete the inputs and check model availability.');studioProgressPreview(status,bar,timing,cancel);
  status.updateGeneration({running:true,generation_stage:'Loading workflows',message:'Checking installed workflows…'});
  let models;
  try{models=await pywebview.api.template_models();if(!card.isConnected||(!embed&&page.dataset.kind!=='templates'))return}catch(error){status.textContent=String(error);return}finally{status.updateGeneration({})}
  const editWorkflow=e('button','Workflow');
  editWorkflow.type='button';
  editWorkflow.onclick=()=>window.openWorkflowEditor(model.value);
  actions.append(editWorkflow);
  const category=selected?models.find(m=>m.id===selected)?.category||'Video':'Video';const canUse=m=>!m.hardware_blocked&&(m.gpu_fit||m.cpu_offload_eligible||m.installed);models=models.filter(m=>m.category===category&&(canUse(m)||m.id===selected));const toolPreview={'media-sam31':'segmentation','media-depth-anything-3':'depth','media-real-esrgan':'upscale','template-video-wan-vace-13b':'restyle'}[selected]||(category==='Images'?'image':category==='3D'?'three':'video');const emptyPreview=()=>studioEmptyState(toolPreview,['depth','upscale'].includes(toolPreview)?null:prompt);if(previewInterface())preview.append(emptyPreview());const saveFormat=category==='Images'?studioImageFormatSelect():modelFormatSelect('Original workflow result');saveFormat.hidden=category!=='3D'&&category!=='Images';saveFormat.disabled=true;const ultra=category==='3D'?ultratexControls({scope:'3d-template',hi3dEnabled:true}):null;if(ultra)card.insertBefore(ultra.element,settings);const saveGroup=e('div',null,'save-model-group');saveGroup.append(save,saveFormat);actions.append(saveGroup);if(category==='Images'){prompt.placeholder='Describe your image';if(!embed){document.querySelector('#title').textContent='Image workflow';page.querySelector('h1').textContent='Image workflow studio';document.querySelectorAll('.nav').forEach(n=>n.classList.toggle('active',n.dataset.page==='image'))}}if(category==='3D'&&!embed){document.querySelector('#title').textContent='3D workflow';page.querySelector('h1').textContent='3D workflow studio';document.querySelectorAll('.nav').forEach(n=>n.classList.toggle('active',n.dataset.page==='three'))}for(const row of models){const o=e('option',row.name+(row.installed?'':' · Install first'));o.value=row.id;model.append(o)}
  studioMountRecentOutputs(layout,category==='3D'?'3D model':category==='Images'?'Image':'Video');
  const modeScope=origin==='media'||models.find(row=>row.id===selected)?.media_tool?'media':{'Images':'image','3D':'three','Video':'video'}[category]||'video';
 modeKey='studio-workspace-mode:'+modeScope+(embed?':'+selected:'');
 mode.value=window.studioExperienceMode?.()==='simple'?'Simple':getMode();applyMode(mode.value);
 mode.onchange=()=>{
  if(window.studioExperienceMode?.()!=='simple')try{localStorage.setItem(modeKey,mode.value)}catch{}
  applyMode(mode.value);
 };
 function renderDiagnostics(){
  const row=models.find(value=>value.id===model.value);
  diagnosticBody.replaceChildren();
  if(!row)return;
  const display=[
   ['Workflow identifier',row.id],
   ['Backend',row.backend||'Shared local ComfyUI'],
   ['Model files',row.installed?'Installed (presence check)':'Not installed'],
   ['Source',row.repo||'Repository not specified'],
   ['License',row.license||'Review the publisher license'],
   ['Catalog status',row.status||'No validation status recorded'],
   ['Memory',row.vram_requirement?.label||'No reliable GPU memory estimate'],
   ['Supported fine-tuning fields',diagnosticFields||'No fields declared by the current workflow settings schema']
  ];
  for(const [label,value] of display)diagnosticBody.append(e('dt',label),e('dd',value));
 }
 const modelPreferenceKey='studioTemplateModel:'+category;
  let preferred=selected||localStorage.getItem(modelPreferenceKey);
  if(!selected&&window.studioExperienceMode?.()==='simple'&&!models.some(m=>m.id===preferred&&m.installed&&!m.hardware_blocked)){preferred=models.find(m=>m.installed&&!m.hardware_blocked)?.id||preferred;}
  if(models.some(row=>row.id===preferred))model.value=preferred;
  if(origin==='media'||models.find(m=>m.id===selected)?.media_tool){
   models=models.filter(row=>row.id===selected);for(const option of [...model.options])if(option.value!==selected)option.remove();
   if(!models.length){layout.replaceChildren(e('p','This tool is not present in the local model catalog.','status'));return}
   if(embed){modelLabel.hidden=true;modelLabel.style.display='none';model.value=selected;}else{const back=e('button','Back to Media Tools');back.onclick=()=>document.querySelector('[data-page=media]').click();page.prepend(back);
   document.querySelectorAll('.nav').forEach(n=>n.classList.toggle('active',n.dataset.page==='media'));
   document.querySelector('#title').textContent=models[0].name;document.querySelector('#subtitle').textContent=models[0].description;
   page.querySelector('h1').textContent=models[0].name;page.querySelector('h1 + p').textContent=models[0].description;}
  }
  function promptMode(){const entry=models.find(row=>row.id===model.value);prompt.required=!!entry?.requires_prompt;promptLabel.firstElementChild.textContent=entry?.id==='media-sam31'?'Object to segment (required)':entry?.requires_prompt?'Prompt (required)':'Prompt';promptLabel.hidden=!!entry?.media_tool&&!entry.requires_prompt;promptLabel.style.display=promptLabel.hidden?'none':'';prompt.placeholder=entry?.id==='media-sam31'?'Object to segment, e.g. bicycle':'Describe the scene, motion, or object'}
  const draftScope='workflow:'+modeScope+(modeScope==='media'?':'+selected:'');window.studioDraft.bind(draftScope,'prompt',prompt,{restoreNow:typeof initialPrompt!=='string'});if(typeof initialPrompt==='string')window.studioDraft.write(draftScope,'prompt',prompt.value);window.studioDraft.bind(draftScope,'export-format',saveFormat);
  promptMode();
  const splatSettings=e('details'),splatFields=e('div',null,'native-settings');
  splatSettings.hidden=true;
  splatSettings.append(e('summary','TripoSplat settings'),splatFields);
  // Splat extraction affects the output type and must remain available.
  settings.after(splatSettings);
  const splatInputs={};
  const isSplat=()=>['template-3d-triposplat-image-to-gaussian-splat','template-3d-idol-image-to-gaussian-splat'].includes(model.value);
  const updateFinishing=()=>{if(ultra)ultra.element.hidden=isSplat()&&!splatInputs.extract_mesh?.checked};
  const splatStorage=()=>model.value.includes('-idol-')?'studioIdolSplat':'studioTripoSplat';
  const triposplatMeshPreference='studioTripoSplatExtractMesh';
  let renderedSplatModel;
  async function showSplatSettings(){
   splatSettings.hidden=!isSplat();
   updateFinishing();
   if(!isSplat()||renderedSplatModel===model.value&&splatFields.childElementCount)return;
   const selectedModel=model.value;
   const definitions=await pywebview.api.triposplat_settings(selectedModel);
   if(!splatSettings.isConnected||selectedModel!==model.value)return;
   renderedSplatModel=selectedModel;
   splatSettings.querySelector('summary').textContent=selectedModel.includes('-idol-')?'IDOL mesh settings':'TripoSplat settings';
   splatFields.replaceChildren();
   let saved={};try{saved=JSON.parse(localStorage.getItem(splatStorage())||'{}')}catch{}
   for(const [key,[name,value,min,max,step]] of Object.entries(definitions)){
    const label=e('label',name),input=e('input');
    input.type=typeof value==='boolean'?'checkbox':typeof value==='number'?'number':'text';
    if(input.type==='checkbox'){
     input.setAttribute('role','switch');
     // Older builds saved the default unchecked value with every TripoSplat run.
     const meshPreference=key==='extract_mesh'&&selectedModel.includes('-triposplat-');
     const preference=meshPreference?localStorage.getItem(triposplatMeshPreference):null;
     input.checked=meshPreference?(preference===null?value:preference==='true'):(saved[key]??value);
    }
    else input.value=saved[key]??value;
    if(input.type==='number'){input.min=min;input.max=max;input.step=step}
    input.required=input.type!=='checkbox';label.append(input);splatFields.append(label);splatInputs[key]=input;
    if(key==='extract_mesh')input.onchange=()=>{
     if(selectedModel.includes('-triposplat-'))localStorage.setItem(triposplatMeshPreference,String(input.checked));
     updateFinishing();
    };
   }
   const reset=e('button','Reset settings');
   reset.onclick=()=>{localStorage.removeItem(splatStorage());if(selectedModel.includes('-triposplat-'))localStorage.removeItem(triposplatMeshPreference);splatFields.replaceChildren();showSplatSettings().catch(error=>status.textContent=String(error))};
   splatFields.append(reset);
   updateFinishing();
  }
  const needsVideoSetup=()=>!embed&&category==='Video'&&!models.some(row=>row.installed&&canUse(row));
  const canSubmit=()=>models.some(row=>row.id===model.value&&canUse(row)&&(row.installed||row.install_enabled))||needsVideoSetup()&&!!window.openRecommendedModels;
  let loadRevision=0,inputsLoading=false,inputsLoaded=false,activeFields=[];
  const load=async()=>{const requestId=model.value,ticket=++loadRevision;inputsLoading=true;inputsLoaded=false;activeFields=[];run.disabled=true;status.textContent='Checking model readiness and required inputs.';uploads.replaceChildren();diagnosticFields='';renderDiagnostics();keyControls.replaceChildren();for(const key of Object.keys(controls))delete controls[key];promptMode();await showSplatSettings();if(!card.isConnected||ticket!==loadRevision||model.value!==requestId)return;const row=models.find(m=>m.id===model.value);uploads.replaceChildren();run.disabled=true;run.textContent=needsVideoSetup()?'Set up Video':'Generate';if(!row?.installed){if(!embed&&category!=='Video'){const install=e('button','Open model library','primary');install.onclick=()=>{document.querySelector('[data-page=models]').click();showModels(category)};uploads.append(install);}if(row?.install_enabled&&canUse(row)){run.disabled=false;run.textContent='Install and run';uploads.append(e('p',(row.download_bytes/1e9).toFixed(2)+' GB download · '+(row.vram_requirement?.label||'VRAM estimate unavailable'),'note'))}status.textContent='Install the selected workflow and its model files first.';inputsLoading=false;run.disabled=!canSubmit();return}status.textContent='Reading workflow inputs…';try{await showControls(model.value);const fields=await pywebview.api.template_fields(requestId);if(!card.isConnected||ticket!==loadRevision||model.value!==requestId)return;activeFields=fields;if(model.value.includes('pixal3d-multi')){const root=fields.find(f=>!f.view&&f.kind==='image');const batch=multiImageBar(async(view,name,data,layout)=>{const key=layout==='single'?fields.find(f=>f.view===view)?.id:root.id;return pywebview.api.template_drop(model.value,key,name,data)},r=>{status.textContent=r.message||'View sheet prepared. Order: front, left, back, right.'});uploads.append(batch.element);batch.element.style.gridColumn='1 / -1'}for(const field of fields){const id=model.value,key=id+':'+field.id,slot=e('div'),button=e('button','Choose '+field.label,'view-drop'),clear=e('button','×');
 slot.append(e('p',field.label+(field.required===true?' (required)':' (optional)'),'note'));button.dataset.kind=field.kind;if(field.kind==='image')button.dataset.imageLibrary='true';
 clear.setAttribute('aria-label','Remove '+field.label);clear.hidden=true;
 const display=result=>{
  button.replaceChildren(e('span',field.label+' · '+result.name));
  if(field.kind==='image'){const image=e('img');image.src=result.url;button.prepend(image)}clear.hidden=false;
 };
 if(references.has(key)){display(references.get(key));clear.hidden=false;}
 clear.onclick=async()=>{try{await pywebview.api.template_clear_reference(id,field.id);references.delete(key);field.has_upload=false;clear.hidden=true;button.textContent='Choose '+field.label}catch(error){status.textContent=String(error)}};
 slot.append(button,clear);if(model.value.includes('pixal3d-multi')&&!field.view){button.style.gridColumn='1 / -1';button.style.maxWidth='460px'}button.onclick=async()=>{try{const result=await pywebview.api.template_upload(id,field.id);if(result){references.set(key,result);display(result);if(result.message)status.textContent=result.message}}catch(err){status.textContent=String(err)}};if(field.kind==='image')button.studioGeneratedSelect=async(row,active)=>{const result=await pywebview.api.template_generated_image(id,field.id,row.url);if(active()){references.set(key,result);display(result);if(result.message)status.textContent=result.message}};button.ondragover=event=>event.preventDefault();button.ondrop=event=>{event.preventDefault();const file=event.dataTransfer.files[0];if(!file)return;if(file.size>100e6){status.textContent='Choose a file smaller than 100 MB.';return}const reader=new FileReader();reader.onload=async()=>{try{const result=await pywebview.api.template_drop(id,field.id,file.name,reader.result);references.set(key,result);display(result);if(result.message)status.textContent=result.message}catch(err){status.textContent=String(err)}};reader.readAsDataURL(file)};uploads.append(slot)}status.textContent=model.value.includes('pixal3d-multi')?'Drag an image with all angles or multiple images from each angle. Sheet order: front, left, back, right (2×2: read left to right, then top to bottom). The app crops, sizes and assembles your supplied views; it does not invent unseen sides.':'Ready';inputsLoaded=true;inputsLoading=false;run.disabled=!canSubmit()}catch(err){if(ticket===loadRevision){status.textContent=String(err);inputsLoading=false;inputsLoaded=false;run.disabled=true}}};model.onchange=()=>{localStorage.setItem(modelPreferenceKey,model.value);return load()};await load();
  run.onclick=async()=>{try{if(inputsLoading)return;if(needsVideoSetup()&&!models.some(row=>row.id===model.value&&row.install_enabled&&canUse(row))&&window.openRecommendedModels){await window.openRecommendedModels(['video']);return}const row=models.find(m=>m.id===model.value);if(!row||!canUse(row)||row.installed&&!inputsLoaded)return;if(row.installed&&!row.id.includes('pixal3d-multi')){const missing=activeFields.find(field=>field.required===true&&!field.has_upload&&!references.has(row.id+':'+field.id));if(missing){status.textContent='Add the required '+missing.label+' first.';return}}if(row.requires_prompt&&!prompt.value.trim()){status.textContent='Enter a prompt first.';return}if(!row.installed){
    const request=prompt.value;
    await installAndRun(row,message=>status.textContent=message,async()=>{row.installed=true;if(model.value!==row.id)return;await load();
      if(uploads.querySelector('.view-drop')){status.textContent='Installed. Add the required inputs, then choose Generate.';return}
      prompt.value=request;await run.onclick()});
    return;
   }const s={...(ultra&&!ultra.element.hidden?ultra.read():{}),preset:activeMode==='Simple'?'Balanced':preset.value};
   if(isSplat()){
    s.triposplat={};
    for(const [key,input] of Object.entries(splatInputs)){
     if(!input.reportValidity())return;
     s.triposplat[key]=input.type==='checkbox'?input.checked:input.type==='number'?input.valueAsNumber:input.value.trim();
    }
    localStorage.setItem(splatStorage(),JSON.stringify(s.triposplat));
   }if(activeMode!=='Simple')for(const [key,input] of Object.entries(controls)){if(input.value==='')continue;if(!input.checkValidity())throw new Error('Check '+key);s[key]=Number(input.value)}status.textContent=await pywebview.api.template_start(model.value,row.media_tool&&!row.requires_prompt?'':prompt.value,s);}catch(err){status.textContent=String(err)}};cancel.onclick=async()=>{if(embed){const state=await pywebview.api.template_status();if(state.model_id!==model.value||!state.running)return}status.textContent=await pywebview.api.template_cancel()};save.onclick=async()=>{try{const state=await pywebview.api.template_status();if(state.model_id!==model.value||!state.result||state.running)return;if(saveFormat.dataset.imageFormat&&state.kind==='image'){const target=await pywebview.api.save_generated_image(state.url.split('/').map(encodeURIComponent).join('/'),saveFormat.value);status.textContent=target?'Saved to '+target:'Save canceled.'}else status.textContent=saveFormat.hidden||saveFormat.value==='original'?await pywebview.api.template_save():await pywebview.api.mesh_operation('templates','export',saveFormat.value)}catch(err){status.textContent=String(err)}};let last='',live,polling=false;const timer=setInterval(async()=>{if(!card.isConnected){clearInterval(timer);return}if(polling||embed&&host.hidden)return;polling=true;try{const state=await pywebview.api.template_status();if(embed&&state.model_id!==model.value){cancel.disabled=true;save.disabled=true;run.disabled=!!state.running||inputsLoading||!canSubmit()||models.find(row=>row.id===model.value)?.installed&&!inputsLoaded;if(state.running){status.textContent='Another workflow is running. Follow its progress in Tasks.';status.updateGeneration({})}else if(status.textContent==='Another workflow is running. Follow its progress in Tasks.')status.textContent='Ready';return}if(!state.started_at&&!state.running)return;status.textContent=state.message;status.updateGeneration(state);
   if(state.running&&state.model_id===model.value&&state.live_preview){
    if(!live?.isConnected){
     live=e('img');live.alt=toolPreview==='segmentation'?'Live segmentation preview':toolPreview==='depth'?'Live depth map preview':category==='Images'?'Live image preview':'Live reconstruction preview';live.style.cssText='width:100%;max-height:520px;object-fit:contain';
     preview.replaceChildren(live,e('p',live.alt,'note'));
    }
    if(live.src!==state.live_preview)live.src=state.live_preview;
   }else if(live?.isConnected){preview.replaceChildren();if(!state.result&&previewInterface())preview.append(emptyPreview())}
   if(typeof state.overall_percent==='number')bar.value=state.overall_percent;else if(state.running)bar.removeAttribute('value');else bar.value=0;cancel.disabled=!state.running;run.disabled=state.running||inputsLoading||!canSubmit()||models.find(row=>row.id===model.value)?.installed&&!inputsLoaded;const elapsed=Math.max(0,Math.round((state.running?Date.now()/1000:state.finished_at)-state.started_at));timing.textContent=Math.round(bar.value)+'% · Elapsed '+elapsed+' s'+(state.total_eta!=null?' · Estimated remaining '+Math.ceil(state.total_eta)+' s':' · Estimating');save.disabled=!state.result||state.running;saveFormat.disabled=save.disabled;if(!saveFormat.dataset.imageFormat){for(const option of saveFormat.options)if(option.value!=='original')option.disabled=state.kind!=='model';if(state.kind!=='model')saveFormat.value='original';}if(state.url&&last!==state.url){last=state.url;preview.replaceChildren();if(state.generator_model&&['model','splat'].includes(state.kind))preview.append(e('p','Generated by '+state.generator_model,'note'));if(state.kind==='video'){const video=e('video');video.controls=true;video.src=state.url;video.style.cssText='width:100%;max-height:650px;margin-top:24px;border-radius:calc(12px * var(--studio-round-scale,1))';preview.append(video)}else if(state.kind==='image'){const img=e('img');img.src=state.url;img.style.cssText='width:100%;max-height:650px;object-fit:contain';preview.append(img)}else if(state.kind==='model')preview.append(state.reference_url?studioModelComparison(state.reference_url,state.url):studioViewer(state.url),e('p',Number.isInteger(state.triangles)?state.triangles.toLocaleString()+' triangles':'','note'),studioModelEditButton('templates'));else {const splat=studioSplatPreview(state.url);preview.append(state.reference_url?studioModelComparison(state.reference_url,splat,'Gaussian splat'):splat)}if(['model','splat'].includes(state.kind)){preview.dataset.relatedMesh=state.url;void studioShowRelatedMeshes(preview,state.url)}}}catch(err){status.textContent='Could not read generation status. Retrying…';status.title=String(err)}finally{polling=false}},800);
  document.addEventListener('taskfinished', async function refreshTemplateModels(event) {
   if(!card.isConnected){document.removeEventListener('taskfinished',refreshTemplateModels);return}
   if(event.detail.section!=='models')return;
   const latest=await pywebview.api.template_models().catch(()=>[]);
   if(!card.isConnected)return;
   const current=models.find(item=>item.id===model.value);
   for(const row of models){
    const refreshed=latest.find(item=>item.id===row.id);
    if(!refreshed||row.installed===refreshed.installed)continue;
    Object.assign(row,refreshed);
    const option=[...model.options].find(item=>item.value===row.id);
    if(option)option.textContent=row.name+(row.installed?'':' · Install first');
    if(current===row)await load();
   }
  });
 };
 nav.onclick=()=>openTemplateStudio();
})();
