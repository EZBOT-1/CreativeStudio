/* Existing-model tools live under Image to 3D settings. */
(() => {
 let savedReference;
 const nav=document.querySelector('[data-page=three]');
 function create(tag,text,style){
  const element=document.createElement(tag);
  if(text)element.textContent=text;
  if(style)element.className=style;
  return element;
 }
 window.openPixelStudio=async function(selected,mount=null,initialMeshName=null){
  const page=mount||document.querySelector('#page');
  if(!selected||['pixal-gguf','trellis-gguf'].includes(selected)){
   if(selected)localStorage['model-three-mesh']=selected;
   nav.click();return;
  }
  const printing=selected==='printing';
  const section=printing?'printing':'pixel';
  const repair=selected==='watertight';
  const mode=repair?'repair':'texture';
  const title=printing?'3D Printing':repair?'Repair an existing model':'Texture an existing model';
  if(!mount){for(const button of document.querySelectorAll('.nav'))button.classList.toggle('active',button===nav);
  document.querySelector('#title').textContent=printing?'3D Printing':'Image to 3D';
  document.querySelector('#subtitle').textContent=title;}
  frame.hidden=true;page.hidden=false;page.dataset.kind=section;
  const back=create('button','Back to Image to 3D');back.onclick=()=>nav.click();
  const instructions=repair?'Choose a model to close holes in its surface.':'Use a reference image to refine the shape, apply texture, or do both.';
  const card=create('div',null,repair?'card':'card pixel-texture-panel');
  page.replaceChildren(back,create('h1',title),create('p',instructions),card);page.scrollTop=0;
  back.hidden=printing||!!mount;
  if(printing){
   const processing=studioModelEditButton('printing');
   processing.textContent='Edit model / check printability';
   processing.title='Open Post-processing for topology, printer fit, and FDM orientation suggestions.';
   page.append(processing);
   card.prepend(create('h2','Paint from a reference image'));
   card.append(create('p','Export 3MF for supported color slicers. STL keeps geometry only. Review the color assignments and dimensions in your slicer.','note'));
  };
  const status=create('p','Ready','status');status.setAttribute('role','status');
  const mesh=create('button','Choose 3D model'),latest=create('button','Use latest model');
  const meshName=create('span',initialMeshName||'No model selected','note');
  const meshRow=create('div',null,repair?'actions':'actions pixel-texture-source');
  if(repair)meshRow.append(mesh,latest,meshName);
  else{
   const identity=create('div',null,'pixel-texture-model-name');
   identity.append(create('strong','Source model'),meshName);
   meshRow.append(identity,mesh,latest);
  }
  meshName.title=meshName.textContent;
  card.append(meshRow);
  const meshSetup=create('button','Install mesh format support');meshSetup.hidden=true;
  let meshEngine='manual';
  meshSetup.onclick=async()=>{try{await reviewEngine(meshEngine)}catch(error){status.textContent=String(error)}};
  card.append(meshSetup);
  async function chooseMesh(useLatest){
   status.textContent='Opening mesh…';mesh.disabled=latest.disabled=true;
   try{const name=await pywebview.api.pixel_mesh(useLatest,printing);if(name){meshName.textContent=meshName.title=name;meshSelected=true;meshSetup.hidden=true;update()}status.textContent=name?'Mesh ready.':'File selection closed.'}
   catch(error){status.textContent=String(error);meshEngine=String(error).includes('Install 3MF import support')?'postprocessing':'manual';meshSetup.hidden=meshEngine==='manual'&&!String(error).includes('Install mesh format support')}
   finally{mesh.disabled=latest.disabled=false}
  }
  mesh.onclick=()=>chooseMesh(false);latest.onclick=()=>chooseMesh(true);

  const reference=create('button','Choose reference image','view-drop');
  const clearReference=create('button','\u00d7');
  clearReference.hidden=true;clearReference.setAttribute('aria-label','Remove reference image');
  function showReference(image){
   if(!image)return;
   savedReference=image;clearReference.hidden=false;
   const preview=create('img');preview.src=image.url;preview.alt='Reference image';
   reference.replaceChildren(preview,create('span','Click to replace image'));referenceSelected=true;update();
  }
  if(!repair){
   const referenceField=create('div',null,'pixel-texture-reference');
   referenceField.append(reference,clearReference);
   meshRow.after(referenceField);
   clearReference.onclick=async()=>{
    try{await pywebview.api.pixel_clear_reference();savedReference=null;referenceSelected=false;clearReference.hidden=true;reference.textContent='Choose reference image';update()}
    catch(error){status.textContent=String(error)}
   };
   reference.dataset.imageLibrary='true';reference.onclick=async()=>{
    try{showReference(await pywebview.api.pixel_upload('front','single'))}
    catch(error){status.textContent=String(error)}
   };
   reference.studioGeneratedSelect=async(row,active)=>{const result=await pywebview.api.pixel_generated_image('front',row.url,'single');if(active())showReference(result)};
   reference.ondragover=event=>event.preventDefault();
   reference.ondrop=event=>{
    event.preventDefault();
    const file=event.dataTransfer.files[0];if(!file)return;
    if(file.size>100e6){status.textContent='Choose an image under 100 MB.';return}
    const reader=new FileReader();
    reader.onload=async()=>{
     try{showReference(await pywebview.api.pixel_drop('front',file.name,reader.result,'single'))}
     catch(error){status.textContent=String(error)}
    };
    reader.onerror=()=>{status.textContent='Could not read this image.'};
    reader.readAsDataURL(file);
   };
  }
  const run=create('button',repair?'Repair model':'Apply texture','primary');
  const cancel=create('button','Cancel');cancel.disabled=true;
  const install=create('button',repair?'Install repair tools':'Install UltraTex');install.hidden=true;
  const actions=create('div',null,'actions');actions.append(run,cancel,install);card.append(actions);
  const scope=printing?'printing':'pixel-texture';
  const hi3d=repair?null:studioHi3dControl(scope,update);
  const paint=create('input');paint.type='checkbox';paint.setAttribute('role','switch');paint.checked=localStorage.getItem('studio-use-ultratex-'+scope)!=='false';
  const paintLabel=create('label',null,'three-texture-label');paintLabel.append(paint,create('strong','Use UltraTex'));
  const supra=hi3d?studioSupraTexControl(scope,checked=>{if(checked){paint.checked=false;localStorage['studio-use-ultratex-'+scope]='false'}update()}):null;
  if(hi3d){
   const texturing=studioSectionCard(create('details'),'Texturing',true);
   texturing.append(hi3d.element,studioOptionRow(paintLabel),supra);
   actions.before(texturing);
  }
  paint.onchange=()=>{if(paint.checked)supra?.set(false);localStorage.setItem('studio-use-ultratex-'+scope,String(paint.checked));update()};
  const settings=create('details'),grid=create('div',null,'post-settings-grid');
  const appearance=studioTextureAppearance();
  settings.append(create('summary','Advanced'),grid);
  if(repair)card.append(settings);
  else{grid.append(appearance);actions.before(settings);actions.classList.add('pixel-texture-footer')}
  function field(label,values){
   const wrapper=create('label',label),select=create('select');
   for(const [value,name] of values){const option=create('option',name);option.value=value;select.append(option)}
   wrapper.append(select);grid.append(wrapper);return select;
  }
  const backend=field('Texture model',[['gguf','UltraTex Low VRAM · GGUF'],['standard','UltraTex Normal · FP8']]);
  backend.value=selected==='ultratex-standard'?'standard':'gguf';
  rememberUltraTexSetting(backend,'studioUltraTexBackend',backend.value);
  if(['ultratex-standard','ultratex-gguf'].includes(selected))backend.value=selected.slice(9);
  const views=field('Texture views',[[6,'6 views · faster'],[10,'10 views · more coverage']]);
  views.value=localStorage.ultratexViews==='10'?'10':'6';views.onchange=()=>localStorage.ultratexViews=views.value;
  const resolution=field('Texture resolution',ultratexResolutionOptions);
  const steps=create('input');steps.type='number';steps.min=1;steps.max=50;steps.value=25;
  resolution.value='1024';rememberUltraTexSetting(resolution,'studioUltraTexResolution','1024');
  rememberUltraTexSetting(steps,'studioUltraTexSteps','25');
  const stepsLabel=create('label','Sampling steps');stepsLabel.append(steps);grid.append(stepsLabel);
  grid.hidden=repair;
  const name=create('input');name.placeholder='Optional name';name.setAttribute('aria-label','Output name');settings.append(name);
  const modelId=()=>repair?'watertight':'ultratex-'+backend.value;
  let models=[];
  let running=false,installing=false,meshSelected=!!initialMeshName,referenceSelected=false;
  const actionLabel=()=>repair?'Repair model':hi3d.read()?(paint.checked||supra.read()?'Refine and texture':'Refine model'):'Apply texture';
  function update(){
   if(supra?.read())paint.checked=false;
   const model=models.find(row=>row.id===modelId());
   const needsRuntime=repair||paint.checked,ready=model?.installed&&model.runtime_ready;
   run.disabled=running||installing||(needsRuntime&&!ready)||!meshSelected||(!repair&&(!referenceSelected||!paint.checked&&!hi3d.read()&&!supra?.read()));
   if(!running)run.textContent=actionLabel();
   grid.hidden=repair||!paint.checked;paint.disabled=running;
   mesh.disabled=latest.disabled=reference.disabled=clearReference.disabled=running;
   install.hidden=!needsRuntime||!model||!!ready||installing;
  }
  run.disabled=true;
  async function refreshModels(){models=await pywebview.api.pixel_models();update()}
  backend.onchange=update;
  install.onclick=()=>{
   const report=message=>{status.textContent=message};
   if(repair)return reviewCatalogInstall({id:'pixel-watertight',name:'Watertight repair tools'},report);
   chooseUltraTexInstall(backend.value,value=>{backend.value=value;localStorage.studioUltraTexBackend=value;update()},report);
  };
  run.onclick=async()=>{
   try{
    if(!repair&&paint.checked&&!steps.checkValidity())throw new Error('Choose 1 to 50 texture sampling steps.');
    run.disabled=true;
    const result=await pywebview.api.pixel_start({mode,printing,texture:!repair&&paint.checked&&!supra?.read(),use_supratex:!!supra?.read(),...studioSupraTexSettings(),...appearance.read(),use_hi3d:hi3d?.read()||false,texture_backend:backend.value,
       views:Number(views.value),resolution:Number(resolution.value),steps:Number(steps.value),name:name.value});
    status.textContent=result;
    if(result==='Added to Tasks.'){
     running=true;
    }
   }catch(error){status.textContent=String(error)}
   finally{update()}
  };
  cancel.onclick=async()=>{try{status.textContent=await pywebview.api.pixel_cancel()}catch(error){status.textContent=String(error)}};
  const progress=create('progress');progress.max=100;progress.hidden=true;
  const timing=create('p',null,'note'),preview=create('div');preview.append(studioEmptyState(printing?'printing':'view'));
  const save=create('button','Save model'),format=modelFormatSelect();
  if(printing)format.value='3mf';
  const openRig=create('button','Open in rigging');
  const outputs=create('div',null,'actions studio-result-toolbar');outputs.hidden=true;outputs.append(save,format);if(!printing)outputs.append(openRig);
  const layout=create('div',null,'studio-generation');
  const resultCard=create('section',null,'card');
  resultCard.append(create('h2','Preview','stage-title'),status,progress,timing,preview,outputs);
  card.before(layout);layout.append(card,resultCard);
  studioActionBar(actions,run,cancel,()=>!meshSelected?'Choose a source model to continue.':!repair&&!referenceSelected?'Add a reference image to continue.':'Check the selected options and model availability.');
  studioProgressPreview(status,progress,timing,cancel);
  studioMountRecentOutputs(page,'3D model');
  save.onclick=async()=>{try{status.textContent=await pywebview.api.mesh_operation(section,'export',format.value)}catch(error){status.textContent=String(error)}};
  openRig.onclick=async()=>{
   try{await pywebview.api.pixel_open_rig();document.querySelector('[data-page=rigging]').click()}
   catch(error){status.textContent=String(error)}
  };
  let last='';
  let taskSignature='';
  const timer=setInterval(async()=>{
   if(!card.isConnected){clearInterval(timer);return}
   try{
    const {task,install}=await pywebview.api.pixel_status();
    const thisTool=task.tool_mode===mode&&!!task.printing===printing;
    running=!!task.running;installing=!!install.running;update();
    cancel.disabled=!running||!thisTool;
    progress.hidden=!running||!thisTool;
    if(thisTool&&(task.started_at||task.running)){
     const signature=[task.started_at,task.message,task.finished_at].join('|');
     if(signature!==taskSignature){status.textContent=task.message;taskSignature=signature}
     status.updateGeneration(task);
     run.textContent=!task.running&&/failed|cancel/i.test(task.message)?'Retry · '+actionLabel():actionLabel();
     progress.value=task.overall_percent||0;
     timing.textContent=Math.round(progress.value)+'% · Elapsed '+Math.max(0,Math.floor((running?Date.now()/1000:task.finished_at)-task.started_at))+' s';
    }
    outputs.hidden=!thisTool||!task.result||running;
    if(thisTool&&task.url&&task.url!==last){last=task.url;preview.replaceChildren(studioViewer(task.url));if(!mount)preview.append(studioModelEditButton(section));if(Number.isInteger(task.triangles))preview.prepend(create('p',task.triangles.toLocaleString()+' triangles','note'));if(task.generator_model)preview.prepend(create('p','Generated by '+task.generator_model,'note'))}
   }catch(error){status.textContent=String(error)}
  },1000);
  document.addEventListener('taskfinished',function installed(event){
   if(!card.isConnected){document.removeEventListener('taskfinished',installed);return}
   if(['models','recommended-models'].includes(event.detail.section))refreshModels().catch(error=>{status.textContent=String(error)});
  });
  if(!repair&&savedReference)showReference(savedReference);
  try{await refreshModels()}catch(error){status.textContent=String(error)}
 };
})();
