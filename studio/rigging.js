/* One model-viewer component for previews, inspection, and landmark placement. */
window.studioViewer=function(url,spin=true){
 if(!document.querySelector('#viewer-script')){const script=document.createElement('script');script.id='viewer-script';script.type='module';script.src='assets/model-viewer.min.js';document.head.append(script)}
 const view=document.createElement('model-viewer');view.src=url;view.setAttribute('camera-controls','');if(spin&&!window.matchMedia('(prefers-reduced-motion: reduce)').matches){view.setAttribute('auto-rotate','');view.setAttribute('auto-rotate-delay','800');view.setAttribute('rotation-per-second','18deg')}view.setAttribute('touch-action','none');view.setAttribute('shadow-intensity','0.3');view.setAttribute('interaction-prompt','none');view.className='studio-model-viewer';view.alt='Interactive 3D model. Drag to rotate, wheel to zoom, Shift-drag or right-drag to pan.';return view;
};
window.showModelWorkspace=async function(mode='view'){
 frame.hidden=true;page.hidden=false;page.dataset.kind=mode;page.replaceChildren();page.scrollTop=0;
 const e=(tag,text,cls)=>{const n=document.createElement(tag);if(text)n.textContent=text;if(cls)n.className=cls;return n};
 page.append(e('div','YOUR 3D WORKSPACE','eyebrow'),e('h1',mode==='rigging'?'Rigging & Animation':'View 3D Model'),e('p',mode==='rigging'?'Open a character, create or inspect its rig, then choose an animation in the viewport.':'Open a model to inspect it. Drag to rotate, scroll to zoom, and Shift-drag or right-drag to pan.'));
 const actions=e('div',null,'actions'),choose=e('button','Open 3D model','primary'),latest=e('button','Use latest generated model'),save=e('button','Save model'),cancel=e('button','Cancel rigging');cancel.onclick=async()=>status.textContent=await pywebview.api.cancel_rig();const saveFormat=modelFormatSelect(),saveGroup=e('div',null,'save-model-group studio-result-toolbar');saveGroup.append(save,saveFormat);actions.append(choose,latest);if(mode==='rigging')actions.append(cancel);page.append(actions);
 if(mode==='view'){
  const support=e('details',null,'card'),tools=e('div',null,'actions');
  const blender=e('button','Install or repair Blender'),import3mf=e('button','Install or repair 3MF support');
  blender.onclick=()=>window.reviewEngine('manual');
  import3mf.onclick=()=>window.reviewEngine('postprocessing');
  tools.append(blender,import3mf);
  support.append(e('summary','Supported formats and import tools'),
   e('p','Drop one file up to 100 MB: GLB, embedded glTF, OBJ, STL, mesh or point-cloud PLY, binary FBX, 3MF, or a supported Gaussian PLY/SPLAT/SPZ. OBJ and FBX drops do not follow external textures. Non-GLB meshes may need Blender or 3MF import tools.','note'),
   e('p','Use Open 3D model for local sidecars, Blender, USD or Alembic. Leave linked mesh and texture files beside a trusted model.','note'),tools);
  page.append(support);
 }
 save.disabled=true;cancel.disabled=true;const status=e('div','Choose a model to begin.','status');page.append(status);const elapsed=e('p','','note');page.append(elapsed);studioActionBar(actions,choose,mode==='rigging'?cancel:null);studioProgressPreview(status,elapsed,mode==='rigging'?cancel:null);
 const nextJoint=e('div',null,'rig-next-joint');nextJoint.setAttribute('aria-live','polite');nextJoint.hidden=true;nextJoint.append(e('b','Manual rigging'),e('span','Open a model to begin.'));page.append(nextJoint);
 const layout=e('div',null,mode==='rigging'?'rigging-layout':''),viewerBox=e('div',null,'viewer-box');layout.append(viewerBox);const inspectTools=meshTools(mode);page.append(layout,saveGroup,inspectTools);saveFormat.disabled=true;let view=null,lastUrl=null,points={},active='',jointList=[],loading=false,opening=false,localStatus=null,mirror=null,mirrorCenter=null,mirrorAxis=null;
 function fail(message){localStatus=String(message);status.textContent=localStatus}
 async function load(useLatest=false){
  if(opening)return;opening=true;localStatus=null;status.textContent='Opening model.';
  try{const result=await pywebview.api.choose_rig_model(useLatest);
   if(result){history=[];points={};apply(result)}else fail('No model selected.')
  }catch(err){fail(err)}finally{opening=false}
 }
 async function drop(files){
  const file=files[0];if(!file||opening)return;
  opening=true;localStatus=null;
  try{
   const ext=file.name.toLowerCase().split('.').at(-1);
   const allowed=mode==='view'?['glb','gltf','obj','stl','ply','fbx','3mf','splat','spz']:['glb'];
   if(files.length!==1||!allowed.includes(ext)||!file.size||file.size>100e6)
    throw Error(mode==='view'?'Drop one supported 3D file under 100 MB. See Supported formats and import tools.':'Drop one self-contained GLB under 100 MB, or use Open 3D model.');
   status.textContent='Opening '+file.name+'.';
   const data=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=()=>reject(Error('Could not read this model.'));reader.readAsDataURL(file)});
   const result=await (mode==='view'?pywebview.api.drop_viewer_model(file.name,data):pywebview.api.drop_rig_glb(file.name,data));
   history=[];points={};if(viewerBox.isConnected)apply(result);
  }catch(error){fail(error)}finally{opening=false}
 }
 if(previewInterface())viewerBox.append(studioEmptyState(mode,null,drop,()=>load()));
 if(mode==='view'){
  viewerBox.addEventListener('dragover',event=>{
   if(Array.from(event.dataTransfer?.types||[]).includes('Files')){
    event.preventDefault();event.dataTransfer.dropEffect=opening?'none':'copy';viewerBox.classList.add('dragging');
   }
  });
  viewerBox.addEventListener('dragleave',event=>{if(!viewerBox.contains(event.relatedTarget))viewerBox.classList.remove('dragging')});
  viewerBox.addEventListener('drop',event=>{
   if(!event.dataTransfer?.files.length)return;
   event.preventDefault();viewerBox.classList.remove('dragging');
   if(!event.target.closest?.('.studio-empty-drop'))void drop(event.dataTransfer.files);
  });
 }
 choose.onclick=()=>load();latest.onclick=()=>load(true);save.onclick=async()=>{
  try{
   const message=await (saveFormat.hidden?pywebview.api.save_rig():pywebview.api.mesh_operation(mode,'export',saveFormat.value));
   if(message)status.textContent=message;
  }catch(err){fail(err)}
 };
 function apply(s){
  if(mode==='rigging'&&s.viewer_kind&&s.viewer_kind!=='mesh'){
   status.textContent='Open a mesh to rig. Point clouds and Gaussian splats are for the Viewer.';return;
  }
  if(!localStatus||s.running||s.url!==lastUrl&&s.url)status.textContent=s.message;
  const special=mode==='view'&&['splat','points'].includes(s.viewer_kind);
  saveFormat.hidden=inspectTools.hidden=special;
  save.textContent=special?(s.viewer_kind==='splat'?'Save original splat':'Save point-cloud GLB'):'Save model';status.updateGeneration(s);saveFormat.disabled=save.disabled=!s.result||s.running;cancel.disabled=!s.running;if(s.started_at){const seconds=Math.floor(((s.running?Date.now()/1000:s.finished_at)-s.started_at));elapsed.textContent='Elapsed '+Math.floor(seconds/60)+':'+String(seconds%60).padStart(2,'0')}if(!s.url||s.url===lastUrl)return;if(view?.isThreeRig&&s.message?.startsWith('Rig and animation edits applied')){lastUrl=s.url;return;}lastUrl=s.url;localStatus=null;viewerBox.replaceChildren();
 const splat=mode==='view'&&s.viewer_kind==='splat';
 const address=s.url.split('/').map(encodeURIComponent).join('/');
 view=splat?studioSplatPreview(s.url):mode==='rigging'&&window.rigStudioViewer?rigStudioViewer(address):studioViewer(address);
 viewerBox.append(view);
 if(!splat&&!view.isThreeRig)viewerBox.append(viewerControls(view));
 view.addEventListener('error',()=>fail('This model could not be displayed. Try a supported self-contained file.'));if(mode==='rigging')bindPicking();}
 let history=[];const remember=()=>{history.push(JSON.parse(JSON.stringify(points)));if(history.length>40)history.shift()};let rebuild=()=>{};
 function markers(){if(!view)return;if(view.isThreeRig){view.setMarkers(Object.fromEntries(Object.entries(points).filter(([name])=>jointList.includes(name))),active);return;}view.querySelectorAll('[slot^=hotspot]').forEach(n=>n.remove());for(const [name,point] of Object.entries(points)){if(!jointList.includes(name))continue;const b=e('button',name.replaceAll('_',' '),'joint-marker');b.slot='hotspot-'+name;b.dataset.position=point.join(' ')+'m';b.setAttribute('data-position',point.map(n=>n+'m').join(' '));b.onclick=event=>{event.stopPropagation();active=name;rebuild()};view.append(b)}}
 function bindPicking(){let down=null;view.addEventListener('rig-mode',event=>{const tools=layout.querySelector('.rig-tools');nextJoint.hidden=event.detail!=='markers'||!tools?.open;if(tools)tools.hidden=event.detail!=='markers';layout.style.gridTemplateColumns=event.detail==='markers'?'':'1fr'});if(view.isThreeRig){view.onSelectJoint=name=>{active=name;rebuild()};view.onMarkerEdit=(phase,name,point)=>{if(phase==='begin'){remember();return}points=RigMath.place(points,name,point,jointList,!!mirror?.checked,Number(mirrorCenter?.value||0),Number(mirrorAxis?.value||0));active=name;rebuild()}};view.addEventListener('load',()=>{const tools=layout.querySelector('.rig-tools');if(!view.isThreeRig||view.mode==='markers')nextJoint.hidden=!tools?.open;if(mirrorCenter){const center=view.getBoundingBoxCenter();mirrorCenter.value=center[['x','y','z'][Number(mirrorAxis.value)]]}});view.addEventListener('pointerdown',event=>{if(event.target.closest?.('button,input,select')||view.isThreeRig&&view.mode!=='markers')return;down=[event.clientX,event.clientY]});view.addEventListener('pointerup',event=>{if(event.target.closest?.('button,input,select')||view.isThreeRig&&view.mode!=='markers'||!active||!down||Math.hypot(event.clientX-down[0],event.clientY-down[1])>5)return;down=null;const hit=view.positionAndNormalFromPoint?.(event.clientX,event.clientY);if(!hit){status.textContent='Click on the model surface to place '+active.replaceAll('_',' ');return}remember();points=RigMath.place(points,active,[hit.position.x,hit.position.y,hit.position.z],jointList,!!mirror?.checked,Number(mirrorCenter?.value||0),Number(mirrorAxis?.value||0));active=jointList.find(j=>!points[j])||active;rebuild();markers();status.textContent='Joint placed. Continue with '+active.replaceAll('_',' ')+'.'})}
 if(mode==='rigging'){
  const tools=e('details',null,'rig-tools card');layout.append(tools);tools.append(e('summary','Manual joint placement'));tools.ontoggle=()=>{nextJoint.hidden=!tools.open||!view||(view.isThreeRig&&view.mode!=='markers')};
  const ai=e('button','Auto Rig · UniRig','primary'),install=e('button','Manage rigging models');ai.onclick=async()=>{if(window.openRecommendedModels&&!(await pywebview.api.rig_status()).ai_ready){await window.openRecommendedModels(['rigging']);return}status.textContent=await pywebview.api.rig_result()};install.onclick=()=>{window.studioNavigate?.('models');showModels('Rigging')};actions.insertBefore(ai,cancel);actions.insertBefore(install,cancel);
  const blender=e('button','Install Blender for manual rigging');blender.hidden=true;
  blender.onclick=()=>window.reviewEngine('manual');actions.insertBefore(blender,actions.contains(cancel)?cancel:null);
  const update=()=>pywebview.api.rig_status().then(state=>{if(!actions.isConnected)return;ai.disabled=!state.ai_ready||!state.url||state.running;install.hidden=state.ai_ready;blender.hidden=state.blender_ready}).catch(()=>{});
  update();const readiness=setInterval(()=>{if(!actions.isConnected)clearInterval(readiness);else update()},1500);
  tools.append(e('p','For upright characters. Select the body parts you need and mark each joint on the mesh.','note'));
  const defs={torso:['pelvis','chest','neck','head'],leftArm:['left_shoulder','left_elbow','left_wrist'],rightArm:['right_shoulder','right_elbow','right_wrist'],leftHand:['left_hand'],rightHand:['right_hand'],leftLeg:['left_hip','left_knee','left_ankle'],rightLeg:['right_hip','right_knee','right_ankle'],leftFoot:['left_toe'],rightFoot:['right_toe']},labels={torso:'Torso & head',leftArm:'Left arm',rightArm:'Right arm',leftHand:'Left hand',rightHand:'Right hand',leftLeg:'Left leg',rightLeg:'Right leg',leftFoot:'Left foot',rightFoot:'Right foot'},checks={};
  const preset=e('select');preset.setAttribute('aria-label','Body preset');for(const name of ['Full body','Upper body only','Lower body only'])preset.append(e('option',name));tools.append(preset);
  const mirrorLabel=e('label',null,'actions');mirror=e('input');mirror.type='checkbox';mirror.setAttribute('role','switch');mirror.checked=localStorage.mirrorRigging==='true';mirror.onchange=()=>localStorage.mirrorRigging=String(mirror.checked);mirrorLabel.append(mirror,e('span','Mirror rigging'));tools.append(mirrorLabel,e('p','Reflect matching joints across the model center. Turn off for asymmetric poses. Disabled body parts are not mirrored.','note'));
  mirrorAxis=e('select');mirrorAxis.setAttribute('aria-label','Mirror plane axis');for(const [value,label] of [['0','Left/right (X)'],['1','Y axis'],['2','Z axis']]){const option=e('option',label);option.value=value;mirrorAxis.append(option)}mirrorCenter=e('input');mirrorCenter.type='number';mirrorCenter.step='0.001';mirrorCenter.value=0;mirrorCenter.setAttribute('aria-label','Mirror plane center');mirrorAxis.onchange=()=>{if(view?.getBoundingBoxCenter)mirrorCenter.value=view.getBoundingBoxCenter()[['x','y','z'][Number(mirrorAxis.value)]]};tools.append(mirrorAxis,e('label','Mirror plane center'),mirrorCenter);
  const parts=e('div',null,'body-parts');for(const name of Object.keys(defs)){const label=e('label'),box=e('input');box.type='checkbox';box.checked=true;checks[name]=box;label.append(box,e('span',labels[name]));parts.append(label)}tools.append(parts);
  const joints=e('div',null,'joint-list'),count=e('p','','note'),build=e('button','Build rig from marked joints','primary'),clear=e('button','Clear joint markers');const undo=e('button','Undo last marker');tools.append(count,joints,build,undo,clear);undo.onclick=()=>{if(history.length){points=history.pop();rebuild();markers()}};clear.onclick=()=>{remember();points={};rebuild();markers()};
  rebuild=()=>{jointList=['pelvis'];for(const [part,rows] of Object.entries(defs)){if(checks[part].checked)for(const name of rows)if(!jointList.includes(name))jointList.push(name)}if(!jointList.includes(active))active=jointList.find(j=>!points[j])||jointList[0];joints.replaceChildren();for(const name of jointList){const b=e('button',(points[name]?'✓ ':'○ ')+name.replaceAll('_',' '),active===name?'selected':'');b.onclick=()=>{active=name;rebuild()};joints.append(b)}const done=jointList.filter(j=>points[j]).length;count.textContent=done+' / '+jointList.length+' joints placed · Next: '+active.replaceAll('_',' ');nextJoint.replaceChildren(e('b',done===jointList.length?'All joint markers placed':'Place next: '+active.replaceAll('_',' ')),e('span',done+' of '+jointList.length+' markers · '+(done===jointList.length?'Review the markers and build your rig.':'Click this body part on the model. Mirroring '+(mirror?.checked?'on':'off')+'.')));build.disabled=done!==jointList.length||jointList.length<4;undo.disabled=!history.length;markers()};
  function normalize(){for(const side of ['left','right']){if(!checks[side+'Arm'].checked)checks[side+'Hand'].checked=false;checks[side+'Hand'].disabled=!checks[side+'Arm'].checked;if(!checks[side+'Leg'].checked)checks[side+'Foot'].checked=false;checks[side+'Foot'].disabled=!checks[side+'Leg'].checked}rebuild()}
  for(const box of Object.values(checks))box.onchange=normalize;preset.onchange=()=>{for(const [name,box] of Object.entries(checks)){box.checked=preset.value==='Full body'||(preset.value==='Upper body only'?!/Leg|Foot/.test(name):name!=='torso'&&!/Arm|Hand/.test(name))}normalize()};
  build.onclick=async()=>{const selected=Object.fromEntries(jointList.map(j=>[j,points[j]]));status.textContent=await pywebview.api.bind_landmarks(selected)};rebuild();
 }
 try{apply(await pywebview.api.rig_status())}catch(err){status.textContent=String(err)}
 const timer=setInterval(async()=>{if(page.dataset.kind!==mode){clearInterval(timer);return}if(loading||opening)return;loading=true;try{const state=await pywebview.api.rig_status();if(!opening&&viewerBox.isConnected)apply(state)}finally{loading=false}},1000);
};
