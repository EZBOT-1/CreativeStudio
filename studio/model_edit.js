window.openModelEditorFor=async function(section=null,address=null){
 try{if(section||address)await pywebview.api.model_edit_open(section,address,false);window.studioNavigate('model-edit')}
 catch(error){window.alert(String(error))}
};
window.studioModelEditButton=function(section,address=null){
 const button=document.createElement('button');button.type='button';button.textContent='Edit model';button.title='Open size, Boolean, text and post-processing tools';
 button.onclick=event=>{event.stopPropagation();window.openModelEditorFor(section,address)};return button;
};
window.openDirect3DMeshEditor=function(finish){
 window.studioDirect3DMeshFinish=finish;
 window.studioNavigate('model-edit');
};
window.openModelEditor=async function(){
 const e=(tag,text,cls)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n};
 const host=document.querySelector('#page');host.dataset.kind='model-edit';host.replaceChildren();host.hidden=false;document.querySelector('#frame').hidden=true;
 document.querySelector('#title').textContent='3D Editing & Post-processing';document.querySelector('#subtitle').textContent='Resize · Boolean tools · Lettering · Repair · Refinement';
 const layout=e('div',null,'studio-generation model-edit-layout'),tools=e('section',null,'card'),preview=e('section',null,'card'),viewer=e('div'),status=e('p','Open a model to begin.'),measure=e('p',null,'note');
 status.setAttribute('role','status');viewer.append(studioEmptyState('view'));
 const top=e('div',null,'actions'),choose=e('button','Browse model'),recent=e('button','Choose from Recent outputs'),undo=e('button','Undo'),redo=e('button','Redo'),cancel=e('button','Cancel edit'),save=e('button','Save GLB');
 top.append(recent,save,undo,redo,cancel);
 const inputs=[],actions=[];let current=null,last='',lastReference='',processing=false,loadingInputs=false,lastMessageKey='',pickTarget=null,modelView=null;
 const report=error=>{status.textContent=String(error).replace(/^(ValueError|RuntimeError):\s*/,'')};
 function section(title,description){const root=e('details',null,'post-subsection'),body=e('div',null,'post-settings-grid');root.append(e('summary',title),e('p',description,'note'),body);tools.append(root);return body}
 function number(parent,key,label,value,min=-10000,max=10000,step=.1){const row=e('label'),input=e('input');input.type='number';input.value=value;input.min=min;input.max=max;input.step=step;input.required=true;input.dataset.key=key;input.setAttribute('aria-label',label);row.append(e('span',label),input);parent.append(row);inputs.push(input);return input}
 function select(parent,key,label,options){const row=e('label'),input=e('select');input.dataset.key=key;input.setAttribute('aria-label',label);for(const [value,name] of options)input.add(new Option(name,value));row.append(e('span',label),input);parent.append(row);inputs.push(input);return input}
 function checkbox(parent,key,label,checked){const row=e('label',null,'print-check'),input=e('input');input.type='checkbox';if(key!=='native_aligned')input.setAttribute('role','switch');input.checked=checked;input.dataset.key=key;row.append(input,e('span',label));parent.append(row);inputs.push(input);return input}
 function collect(parent){const value={};for(const input of parent.querySelectorAll('[data-key]')){if(!input.checkValidity())throw Error('Check '+input.getAttribute('aria-label')+'.');value[input.dataset.key]=input.type==='number'?input.valueAsNumber:input.type==='checkbox'?input.checked:input.value}return value}
 function apply(parent,label,operation,extra={}){const button=e('button',label);button.type='button';button.onclick=async()=>{try{status.textContent=await pywebview.api.model_edit_apply(operation,{...collect(parent),...extra});processing=true;update()}catch(error){report(error)}};parent.append(button);actions.push(button);return button}
 tools.append(e('h2','Editing tools'));
 const splatPanel=section('Convert Gaussian splat to GLB','Open a saved splat file or choose one from Recent outputs.');
 splatPanel.closest('details').open=true;
 const splatResolution=select(splatPanel,'splat_resolution','Mesh detail',[['128','Fast'],['256','Balanced'],['384','High detail']]);
 splatResolution.value='256';
 const splatHistory=select(splatPanel,'splat_source','Gaussian splat',[['','Browse files…']]);
 const splatConvert=e('button','Convert to GLB','primary');splatConvert.type='button';
 splatConvert.onclick=async()=>{
  splatConvert.disabled=true;
  try{status.textContent=await pywebview.api.model_edit_splat(Number(splatResolution.value),splatHistory.value||null);await poll()}
  catch(error){report(error)}
  finally{update()}
 };
 splatPanel.append(splatConvert);
 pywebview.api.dashboard_outputs('Gaussian splat').then(rows=>{
  if(!splatHistory.isConnected)return;
  for(const row of rows)splatHistory.add(new Option(row.name,row.url));
 }).catch(()=>{});
 tools.append(e('p','Edits create a static copy. Positions use millimeters from the model’s center.','note'));
 const sizing=section('Size & orientation','Set exact physical dimensions or place the model flat on the bed.'),sizes=['X · width','Y · depth','Z · height'].map((label,i)=>number(sizing,['size_x','size_y','size_z'][i],label,10,.1,10000));
 const linked=checkbox(sizing,'linked','Keep proportions',true);
 for(let i=0;i<3;i++)sizes[i].oninput=()=>{if(linked.checked&&current?.dimensions_mm){const ratio=Number(sizes[i].value)/current.dimensions_mm[i];for(let j=0;j<3;j++)if(i!==j)sizes[j].value=(current.dimensions_mm[j]*ratio).toFixed(3)}};
 apply(sizing,'Apply size','resize');apply(sizing,'Center and place on bed','place');
 const rotateRow=e('div',null,'actions');for(const [key,label] of [['rx','Rotate X 90°'],['ry','Rotate Y 90°'],['rz','Rotate Z 90°']]){const button=e('button',label);button.onclick=async()=>{try{status.textContent=await pywebview.api.model_edit_apply('rotate',{[key]:90})}catch(error){report(error)}};actions.push(button);rotateRow.append(button)}sizing.append(rotateRow);
 const edge=section('Rounded & chamfered edges','Treat sharp edges. Small features may limit the usable radius.' );select(edge,'style','Edge style',[['round','Rounded'],['chamfer','Chamfer']]);number(edge,'amount','Radius / chamfer (mm)',.5,.01,100,.05);apply(edge,'Apply edge treatment','bevel');
 const booleans=section('Boolean shapes & holes','Combine adds a shape, Cut subtracts it, and Intersect keeps the overlapping area. For a centered through-hole, start with Cylinder and Cut.');
 select(booleans,'action','Operation',[['DIFFERENCE','Cut / make a hole'],['UNION','Combine / add'],['INTERSECT','Keep intersection']]);select(booleans,'shape','Tool shape',[['cylinder','Cylinder'],['box','Box'],['sphere','Sphere']]);select(booleans,'axis','Direction',[['Z','Z · vertical'],['X','X · across'],['Y','Y · front to back']]);
 number(booleans,'size_mm','Diameter / width (mm)',5,.1,1000);number(booleans,'depth_mm','Length / depth (mm)',10,.1,10000);checkbox(booleans,'through','Cut all the way through',true);
 for(const axis of ['x','y','z'])number(booleans,axis,axis.toUpperCase()+' position (mm)',0);
 const pickHole=e('button','Pick location on model');pickHole.onclick=()=>{modelView?.removeAttribute('auto-rotate');pickTarget=booleans;status.textContent='Click the model to position the Boolean tool.'};booleans.append(pickHole);actions.push(pickHole);
 apply(booleans,'Apply Boolean','boolean');
 const text=section('Raised & engraved text','Places lettering on the top surface in the XY plane. Adjust X/Y to position it; Z shifts it up or down.'),row=e('label'),words=e('input');words.type='text';words.maxLength=200;words.dataset.key='text';words.placeholder='Your text';row.append(e('span','Text'),words);text.append(row);inputs.push(words);
 select(text,'action','Text style',[['UNION','Raised / embossed'],['DIFFERENCE','Engraved']]);number(text,'font_mm','Letter size (mm)',8,1,500);number(text,'depth_mm','Raise / engrave depth (mm)',.6,.1,100);
 for(const axis of ['x','y','z'])number(text,axis,axis.toUpperCase()+' offset (mm)',0);apply(text,'Apply lettering','text');
 const pickText=e('button','Pick text position on model');pickText.onclick=()=>{modelView?.removeAttribute('auto-rotate');pickTarget=text;status.textContent='Click the model to set the text’s X/Y position.'};text.append(pickText);actions.push(pickText);
 const refine=section('Refine & texture','Choose a workflow and use a reference image to guide the result.');
 refine.className='model-refine';
 const fields=e('div',null,'model-refine-fields'),footer=e('div',null,'actions');
 const pipeline=select(fields,'pipeline','Workflow',[['direct11','Direct3D-V3 1.1 native geometry (512 INT8)'],['hi','Hi3D only'],['ultra','UltraTex only'],['hi-ultra','Hi3D then UltraTex'],['supra','SUPRA-Tex only'],['gameasset','GameAsset-Tex 4B only'],['hi-gameasset','Hi3D then GameAsset-Tex 4B'],['paint','Hunyuan3D Paint 2.1 only'],['hi-supra','Hi3D then SUPRA-Tex'],['direct','Direct3D V3 only'],['direct-ultra','Direct3D V3 then UltraTex'],['direct-supra','Direct3D V3 then SUPRA-Tex']]);
 const profile=select(fields,'profile','Quality profile',[['detail','Recommended detail'],['maximum','Maximum detail'],['saved','Use saved settings']]);
 const appearance=studioTextureAppearance();
 const paint=studioPaintControl(()=>update());
 paint.compatible(false);
 const more=e('details',null,'model-refine-options');
 const reuse=checkbox(more,'reuse_completed','Reuse an identical completed result',true);
 more.prepend(e('summary','Advanced texture settings'));
 more.append(appearance,e('p','Maximum detail takes longer and may require additional Hi3D weights.','note'));
 const applyRefinement=e('button','Run workflow','primary'),requirements=e('p',null,'note');
 const nativeControls=e('div'),nativeStatus=e('p','Checking isolated Direct3D 1.1 setup.','note');
 const nativeAligned=checkbox(nativeControls,'native_aligned','I confirm the PNG is aligned to the front of this coarse GLB',false);
 const nativeSetup=e('button','Set up or repair Direct3D 1.1'),nativeCancel=e('button','Cancel setup');
 nativeStatus.setAttribute('role','status');nativeControls.append(nativeStatus,nativeSetup,nativeCancel,e('p','To color the refined result, run SUPRA-Tex only next. Auto orientation matches the reference angle before painting.','note'));
 let nativeReady=false,nativeSetupRunning=false,nativeCheck=false;
 async function refreshNative(){
  if(nativeCheck||!nativeControls.isConnected||pipeline.value!=='direct11')return;
  nativeCheck=true;
  try{
   const data=await pywebview.api.direct3d11_setup_status();
   nativeReady=data.ready===true;nativeSetupRunning=!!data.setup?.running;
   nativeStatus.textContent=data.setup?.message||data.message;
   nativeSetup.disabled=nativeSetupRunning||processing;
   nativeCancel.hidden=!nativeSetupRunning;
  }catch(error){nativeReady=false;nativeStatus.textContent=String(error)}
  finally{nativeCheck=false;update()}
 }
 nativeSetup.onclick=()=>window.studioDirect3D11Setup();
 nativeCancel.onclick=async()=>{await pywebview.api.direct3d11_setup_cancel();void refreshNative()};
 nativeAligned.onchange=()=>update();

 applyRefinement.onclick=async()=>{
  applyRefinement.disabled=true;
  try{
   const name=pipeline.value;
   if(name==='direct11'){
    if(!nativeAligned.checked||!nativeReady)throw Error('Confirm aligned inputs and finish Direct3D 1.1 setup first.');
    status.textContent=await pywebview.api.model_edit_direct3d11(true,nativeAligned.checked);
    await poll();return;
   }
   if(name==='paint'&&!paint.read())throw Error('Enable Paint 2.1 and accept its model license.');
   status.textContent=await pywebview.api.model_edit_refine(name.includes('ultra'),name.startsWith('hi'),{
    profile:profile.value,use_direct3d:name.startsWith('direct'),reuse_completed:reuse.checked,...appearance.read(),...studioSupraTexSettings(),use_supratex:name.includes('supra'),use_gameasset_tex:name.includes('gameasset'),use_paint:name==='paint'&&paint.read(),paint_terms:name==='paint'&&paint.read()});
   await poll();
  }catch(error){report(error)}finally{update()}
 };
 const editWorkflow=e('button','Workflow');
 editWorkflow.onclick=()=>window.openWorkflowEditor('direct3d:PixelArtistry_Direct3D_06_Your_Mesh');
 editWorkflow.hidden=true;
 pipeline.onchange=()=>{const native=pipeline.value==='direct11';editWorkflow.hidden=native||!pipeline.value.startsWith('direct');nativeControls.hidden=!native;more.hidden=native;paint.compatible(pipeline.value==='paint');nativeAligned.checked=false;void refreshNative();update()};
 const directFinish=window.studioDirect3DMeshFinish;
 delete window.studioDirect3DMeshFinish;
 if(directFinish){
  pipeline.value=directFinish==='native11'?'direct11':directFinish==='ultratex'?'direct-ultra':directFinish==='supratex'?'direct-supra':'direct';
  refine.closest('details').open=true;
 }
 footer.append(applyRefinement,editWorkflow);
 if(window.studioHi3dSettingsButton)footer.append(studioHi3dSettingsButton());
 const supraSettings=e('button','SUPRA-Tex settings');
 supraSettings.onclick=()=>window.openStudioSupraTexSettings?.();
 if(window.openStudioSupraTexSettings)footer.append(supraSettings);
 pipeline.value=directFinish?pipeline.value:'hi';nativeControls.hidden=pipeline.value!=='direct11';
 editWorkflow.hidden=pipeline.value==='direct11'||!pipeline.value.startsWith('direct');
 more.hidden=pipeline.value==='direct11';
 refine.append(fields,more,paint,nativeControls,footer,requirements);actions.push(applyRefinement);
 const referenceImage=e('img');referenceImage.alt='Texture reference';
 const browseImage=e('button','Browse image');
 const clearModel=e('button','×'),clearImage=e('button','×');
 clearModel.setAttribute('aria-label','Remove model');
 clearImage.setAttribute('aria-label','Remove reference image');
 const modelName=e('span',null,'note'),imageName=e('span',null,'note');
 const pairs=e('div',null,'texture-pair');
 const modelSlot=e('section',null,'texture-slot'),imageSlot=e('section',null,'texture-slot');
 const assets=[{box:modelSlot,title:'3D model',browse:choose,clear:clearModel,body:viewer,name:modelName},
               {box:imageSlot,title:'Reference image',browse:browseImage,clear:clearImage,body:referenceImage,name:imageName}];
 for(const slot of assets){
  const header=e('div',null,'texture-slot-heading');header.append(e('h3',slot.title),slot.clear);
  slot.box.append(header,slot.body,slot.name,slot.browse);
  pairs.append(slot.box);
 }
 const layoutTools=meshTools('model-edit');tools.append(layoutTools);
 function sourceAction(task){
  return async()=>{
   if(processing||loadingInputs)return;
   loadingInputs=true;update();
   try{await task();await poll()}
   catch(error){report(error)}
   finally{loadingInputs=false;update()}
  };
 }
 choose.onclick=sourceAction(()=>pywebview.api.model_edit_open(null,null,true));
 browseImage.dataset.imageLibrary='true';browseImage.ondrop=event=>imageSlot.ondrop(event);
 browseImage.onclick=sourceAction(()=>pywebview.api.model_edit_reference('choose'));browseImage.studioGeneratedSelect=async(row)=>{await pywebview.api.model_edit_reference('recent',row.url);await poll()};
 clearModel.onclick=sourceAction(()=>pywebview.api.model_edit_clear());
 clearImage.onclick=sourceAction(()=>pywebview.api.model_edit_reference('clear'));
 function readFile(file,limit){
  if(file.size>limit)throw Error('This file is too large to drop. Use Browse to open it.');
  return new Promise((resolve,reject)=>{
   const reader=new FileReader();
   reader.onload=()=>resolve(reader.result);
   reader.onerror=()=>reject(Error('Could not read '+file.name));
   reader.readAsDataURL(file);
  });
 }
 // Either drop zone accepts a model and an image together.
 for(const {box} of assets){
  box.ondragover=event=>{event.preventDefault();if(!processing&&!loadingInputs)box.classList.add('dragging')};
  box.ondragleave=event=>{if(!box.contains(event.relatedTarget))box.classList.remove('dragging')};
  box.ondrop=event=>{
   event.preventDefault();box.classList.remove('dragging');
   const files=[...event.dataTransfer.files];
   void sourceAction(async()=>{
    const meshes=files.filter(file=>/\.(glb|obj|stl|ply|fbx|3mf)$/i.test(file.name));
    const images=files.filter(file=>!meshes.includes(file));
    if(meshes.length>1||images.length>1||!files.length)throw Error('Drop one model, one image, or one of each.');
    if(images.length)await pywebview.api.model_edit_reference('drop',images[0].name,await readFile(images[0],100e6));
    if(meshes.length)await pywebview.api.model_edit_drop(meshes[0].name,await readFile(meshes[0],100e6));
   })();
  };
 }
 recent.onclick=async()=>{
  const dialog=e('dialog',null,'texture-recent-dialog');
  const close=e('button','Cancel'),use=e('button','Use selected','primary'),message=e('p','Loading Recent outputs…','note');
  const mesh=e('select'),image=e('select');
  mesh.setAttribute('aria-label','Recent 3D model');image.setAttribute('aria-label','Recent reference image');
  mesh.add(new Option('Keep current model',''));image.add(new Option('Keep current image',''));
  const meshLabel=e('label','3D model'),imageLabel=e('label','Reference image'),choices=e('div',null,'texture-pair');
  meshLabel.append(mesh);imageLabel.append(image);choices.append(meshLabel,imageLabel);
  const sample=e('img');sample.alt='Selected reference image';sample.hidden=true;
  const buttons=e('div',null,'actions');buttons.append(close,use);
  dialog.append(e('h2','Choose from Recent outputs'),message,choices,sample,buttons);
  host.append(dialog);dialog.addEventListener('close',()=>dialog.remove(),{once:true});
  close.onclick=()=>dialog.close();
  use.disabled=true;
  let models=[],images=[];
  const refresh=()=>{
   const selected=mesh.value?models.find(row=>row.url===mesh.value):null;
   const previous=image.value;
   const options=new Map(images.map(row=>[row.url,row.name]));
   if(selected?.reference_url){
    options.delete(selected.reference_url);
    image.replaceChildren(new Option('Keep current image',''),new Option('Source image for '+selected.name,selected.reference_url));
   }else image.replaceChildren(new Option('Keep current image',''));
   for(const [url,name] of options)image.add(new Option(name,url));
   if([...image.options].some(row=>row.value===previous))image.value=previous;
   sample.hidden=!image.value;
   if(image.value)sample.src=image.value;else sample.removeAttribute('src');
   use.disabled=!mesh.value&&!image.value;
  };
  mesh.onchange=refresh;
  image.onchange=()=>{sample.hidden=!image.value;if(image.value)sample.src=image.value;else sample.removeAttribute('src');use.disabled=!mesh.value&&!image.value};
  use.onclick=()=>{
   const modelUrl=mesh.value,imageUrl=image.value;dialog.close();
   void sourceAction(async()=>{
    if(imageUrl)await pywebview.api.model_edit_reference('recent',imageUrl);
    if(modelUrl)await pywebview.api.model_edit_open(null,modelUrl,false);
   })();
  };
  dialog.showModal();
  try{
   const [meshRows,imageRows]=await Promise.all([pywebview.api.dashboard_outputs('3D model'),pywebview.api.dashboard_outputs('Image')]);
   const visible=window.studioFilterRecent||((rows)=>rows);
   models=visible(meshRows).flatMap(row=>[row,...(row.mesh_variants||[])]).filter(row=>row.kind==='3D model'&&/\.(glb|obj|stl|ply|fbx|3mf)$/i.test(row.url));
   const byUrl=new Map();
   for(const row of visible(imageRows))byUrl.set(row.url,row);
   for(const row of models)if(row.reference_url&&!byUrl.has(row.reference_url))
    byUrl.set(row.reference_url,{url:row.reference_url,name:'Source image for '+row.name});
   images=[...byUrl.values()];
   if(!dialog.open)return;
   for(const row of models)mesh.add(new Option(row.download_name||row.name,row.url));
   message.textContent=models.length||images.length?'Select a model, an image, or both.':'There are no saved models or images yet.';
   refresh();
  }catch(error){message.textContent=String(error)}
 };
 const cameras=e('div',null,'actions');for(const [label,orbit] of [['Top','0deg 5deg auto'],['Front','0deg 90deg auto'],['Right','90deg 90deg auto'],['Back','180deg 90deg auto'],['Left','-90deg 90deg auto']]){const button=e('button',label);button.onclick=()=>{modelView?.removeAttribute('auto-rotate');modelView?.setAttribute('camera-orbit',orbit)};cameras.append(button)}
 preview.append(e('h2','Model & reference'),measure,status,pairs,cameras,e('p','Drag to rotate · Scroll to zoom. Edits can be undone until you open another model.','note'));const shell=e('div',null,'model-edit-shell');layout.append(tools,preview);shell.append(top,layout);host.append(shell);cancel.disabled=true;studioProgressPreview(status,cancel);
 let down=null;viewer.addEventListener('pointerdown',event=>{down=[event.clientX,event.clientY]});viewer.addEventListener('pointerup',event=>{
  if(!pickTarget||!down||processing)return;const moved=Math.hypot(event.clientX-down[0],event.clientY-down[1]);down=null;if(moved>5)return;
  const hit=modelView?.positionAndNormalFromPoint?.(event.clientX,event.clientY);if(!hit){status.textContent='Click a visible surface of the model.';return}
  const set=(key,value)=>{pickTarget.querySelector('[data-key="'+key+'"]').value=value.toFixed(2)};
  set('x',hit.position.x*1000);set('y',-hit.position.z*1000);
  if(pickTarget===booleans&&!booleans.querySelector('[data-key=through]').checked)set('z',hit.position.y*1000-(current.dimensions_mm?.[2]||0)/2);
  pickTarget=null;status.textContent='Position set. Apply the edit to make a new copy.';
 });
 function update(){
  for(const button of actions)button.disabled=processing||loadingInputs||!current?.url;
  for(const input of inputs)input.disabled=processing;
  applyRefinement.disabled=processing||loadingInputs||!current?.url||!current?.reference||(pipeline.value==='paint'&&!paint.read())||(pipeline.value==='direct11'&&(!nativeReady||!nativeAligned.checked||nativeSetupRunning));
  requirements.textContent=!current?.url?'Load a 3D model to continue.':!current?.reference?'Add a reference image to run this workflow.':pipeline.value.includes('gameasset')?'GameAsset-Tex uses the fixed 2K external workflow. Choose a transparent reference PNG. Set up GameAsset-Tex and start the verified idle image engine in Manage Models.':'';
  requirements.hidden=!requirements.textContent;
  splatConvert.disabled=processing;
  cameras.hidden=!current?.url;
  save.disabled=processing||!current?.url;
  choose.disabled=browseImage.disabled=recent.disabled=loadingInputs||processing;
  clearImage.hidden=!current?.reference;clearModel.hidden=!current?.result;
  clearModel.disabled=clearImage.disabled=processing||loadingInputs;
  if(layoutTools.quickTools)layoutTools.quickTools.inert=processing||!current?.url;
  layoutTools.workspaceReady=!!current?.url&&!processing&&!loadingInputs;
  undo.disabled=processing||!current?.can_undo;redo.disabled=processing||!current?.can_redo;cancel.disabled=!processing;
 }
 save.onclick=async()=>{try{const path=await pywebview.api.save_generated_model(current.url,'glb');if(path)status.textContent='Saved '+path}catch(error){report(error)}};
 undo.onclick=async()=>{try{await pywebview.api.model_edit_undo(false)}catch(error){report(error)}};redo.onclick=async()=>{try{await pywebview.api.model_edit_undo(true)}catch(error){report(error)}};cancel.onclick=async()=>status.textContent=await pywebview.api.model_edit_cancel();
 let polling=false;async function poll(){
  if(!tools.isConnected||polling)return;
  polling=true;
  try{
   current=await pywebview.api.model_edit_status();
   if(!tools.isConnected)return;
   processing=!!current.running;
   void refreshNative();
   const key=[current.message,current.started_at,current.finished_at,current.running].join('|');
   if(!pickTarget&&key!==lastMessageKey){lastMessageKey=key;status.textContent=current.message}
   status.updateGeneration(current);update();
   const url=current.url||'';
   if(url!==last){
    last=url;pickTarget=null;modelView=url?studioViewer(url):null;
    if(modelView){modelView.dataset.noEditShortcut='true';viewer.replaceChildren(modelView)}
    else viewer.replaceChildren(studioEmptyState('view'));
   }
   const reference=current.reference?.url||'';
   if(reference!==lastReference){
    lastReference=reference;
    if(reference)referenceImage.src=reference;else referenceImage.removeAttribute('src');
   }
   referenceImage.hidden=!reference;
   modelName.textContent=url?'Model ready':processing?'Preparing model…':'Drop a model here';
   imageName.textContent=current.reference?.name||'Drop a reference image here';
   if(current.dimensions_mm){
    const dimensions=current.dimensions_mm.join(' × ');
    const summary=dimensions+' mm'+(Number.isInteger(current.triangles)?' · '+current.triangles.toLocaleString()+' triangles':'')+' · '+current.edits+' edits';
    if(measure.textContent!==summary){
     measure.textContent=summary;
     for(let i=0;i<3;i++)sizes[i].value=current.dimensions_mm[i];
    }
   }else measure.textContent=Number.isInteger(current.triangles)?current.triangles.toLocaleString()+' triangles':'';
  }catch(error){report(error)}finally{polling=false}
 }
 await poll();const timer=setInterval(()=>{if(!tools.isConnected){clearInterval(timer);return}poll()},800);
};
