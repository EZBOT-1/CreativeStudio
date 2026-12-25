import * as THREE from 'three';
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js';
import {GLTFExporter} from 'three/addons/exporters/GLTFExporter.js';
import {OrbitControls} from 'three/addons/controls/OrbitControls.js';
import {TransformControls} from 'three/addons/controls/TransformControls.js';
const {roles,mapBones,library,compatible,makeClip,retargetRotations}=await import('./rig_motion.js?v='+window.STUDIO_ASSET_VERSION);

const e=(tag,text,cls)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n};
window.rigStudioViewer=function(url){
 const host=e('div',null,'rig-scene');host.isThreeRig=true;host.mode='markers';host.tabIndex=0;
 const toolbar=e('div',null,'rig-scene-toolbar'),stage=e('div',null,'rig-scene-stage'),panel=e('div',null,'rig-pose-panel'),info=e('p','Loading 3D scene…','note');host.append(toolbar,stage,panel,info);
 const renderer=new THREE.WebGLRenderer({antialias:true,alpha:true});renderer.setPixelRatio(Math.min(devicePixelRatio,2));renderer.outputColorSpace=THREE.SRGBColorSpace;stage.append(renderer.domElement);
 const scene=new THREE.Scene(),camera=new THREE.PerspectiveCamera(40,1,.001,10000),orbit=new OrbitControls(camera,renderer.domElement),gizmo=new TransformControls(camera,renderer.domElement);scene.add(gizmo.getHelper());gizmo.setSpace('local');
 scene.add(new THREE.HemisphereLight(0xc9e2ff,0x555062,3));const light=new THREE.DirectionalLight(0xffffff,3);light.position.set(4,8,6);scene.add(light);const fill=new THREE.DirectionalLight(0xc0d0ff,1.5);fill.position.set(-4,3,-5);scene.add(fill);
 let root=null,box=new THREE.Box3(),size=1,center=new THREE.Vector3(),bones=[],boneHandles=[],skeleton=null,selected=null,rest=[],history=[],future=[],mixer=null,action=null,playing=false,clips=[],keys=[],duration=2,clock=new THREE.Clock(),lastTime=0,frameId=null,disposed=false,markers=new Map(),dragging=false,suppressPick=0;
 const markerGroup=new THREE.Group();scene.add(markerGroup);const ray=new THREE.Raycaster(),pointer=new THREE.Vector2();
 const mode=e('select');mode.setAttribute('aria-label','Rig editor mode');for(const [v,t]of [['markers','Place / adjust joints'],['pose','Pose skeleton'],['animate','Animate']]){const o=e('option',t);o.value=v;mode.append(o)}toolbar.append(mode);
 const cameraView=e('select');cameraView.setAttribute('aria-label','Camera view');for(const t of ['Perspective','Front','Back','Left','Right','Top'])cameraView.append(e('option',t));toolbar.append(cameraView);
 const fit=e('button','Frame model'),undo=e('button','Undo pose'),redo=e('button','Redo pose'),reset=e('button','Rest pose');toolbar.append(fit,undo,redo,reset);
 const bone=e('select');bone.setAttribute('aria-label','Bone to pose');const tool=e('select');tool.setAttribute('aria-label','Bone transform tool');for(const t of ['rotate','translate'])tool.append(e('option',t));const space=e('select');space.setAttribute('aria-label','Transform coordinates');for(const t of ['local','world'])space.append(e('option',t));panel.append(e('label','Bone'),bone,e('label','Transform'),tool,space);
 const rotations=e('div',null,'rig-rotation-inputs'),axes={};for(const axis of ['x','y','z']){const label=e('label',axis.toUpperCase()+' °'),input=e('input');input.type='number';input.step=1;input.value=0;axes[axis]=input;label.append(input);rotations.append(label);input.onchange=()=>{if(!selected||!Number.isFinite(Number(input.value)))return;remember();selected.rotation[axis]=THREE.MathUtils.degToRad(Number(input.value));refreshPose()}}panel.append(rotations);
 const clip=e('select');clip.setAttribute('aria-label','Animation clip');const play=e('button','Play'),time=e('input'),seconds=e('span','0.00 s','note');time.type='range';time.setAttribute('aria-label','Animation time');time.min=0;time.max=2;time.step=.01;time.value=0;const len=e('input');len.type='number';len.min=.1;len.max=300;len.step=.1;len.value=2;len.setAttribute('aria-label','Animation duration in seconds');const key=e('button','Add pose keyframe'),deleteKey=e('button','Delete keyframe here'),keyInfo=e('p','0 keyframes','note'),save=e('button','Apply rig / animation edits','primary');panel.append(e('label','Animation'),clip,play,time,seconds,e('label','Custom clip duration (seconds)'),len,key,deleteKey,keyInfo,save);
 const overlays=e('label',null,'actions'),showBones=e('input');showBones.type='checkbox';showBones.setAttribute('role','switch');showBones.checked=true;overlays.append(showBones,e('span','Show skeleton through mesh'));toolbar.append(overlays);
 const stop=e('button','Stop'),replay=e('button','Replay'),speed=e('select'),loop=e('input'),gridToggle=e('input'),lighting=e('select');
 speed.setAttribute('aria-label','Playback speed');for(const x of [.25,.5,.75,1,1.25,1.5,2])speed.add(new Option(x+'×',x));speed.value=1;
 loop.type='checkbox';loop.setAttribute('role','switch');loop.checked=true;gridToggle.type='checkbox';gridToggle.setAttribute('role','switch');gridToggle.checked=true;
 const toggle=(text,control)=>{const label=e('label',null,'inline-toggle');label.append(control,e('span',text));return label};
 lighting.setAttribute('aria-label','Lighting');for(const [x,label] of [[.6,'Soft light'],[1,'Studio light'],[1.5,'Bright light']])lighting.add(new Option(label,x));lighting.value=1;lighting.onchange=()=>{light.intensity=3*Number(lighting.value);fill.intensity=1.5*Number(lighting.value);dirty=true};
 toolbar.append(toggle('Grid',gridToggle),lighting);
 const floor=new THREE.GridHelper(1,20,0x52718c,0x344352);scene.add(floor);gridToggle.onchange=()=>{floor.visible=gridToggle.checked;dirty=true};
 const player=e('div',null,'rig-player actions');player.append(clip,play,stop,replay,speed,toggle('Loop',loop),time,seconds);panel.prepend(player);
 const motions=e('section',null,'rig-motion-library'),builtins=e('select'),applyClip=e('button','Add animation','primary'),importMotion=e('button','Retarget GLB motion');
 builtins.setAttribute('aria-label','Built-in animation');
 const options=e('details'),mappingBox=e('details');options.append(e('summary','Trim and motion options'));mappingBox.append(e('summary','Bone mapping'));
 const trimStart=e('input'),trimEnd=e('input'),ground=e('input');
 for(const [input,label,value] of [[trimStart,'Trim start (%)',0],[trimEnd,'Trim end (%)',100]]){input.type='number';input.min=0;input.max=100;input.value=value;const wrap=e('label',label);wrap.append(input);options.append(wrap)}
 ground.type='checkbox';ground.setAttribute('role','switch');options.append(toggle('Forward root motion for gait clips',ground),e('p','Playback speed is baked into newly added clips. Loop is a preview setting. Game engines set looping separately.','note'));
 const tools=e('div',null,'actions');tools.append(builtins,applyClip,importMotion);motions.append(e('h3','Built-in animations'),tools,options,mappingBox);
 panel.prepend(motions);
 let mapping={},dirty=true,previewStarted=false;
 orbit.addEventListener('change',()=>{dirty=true});gizmo.addEventListener('change',()=>{dirty=true});
 function refreshMotions(){
  const previous=builtins.value;builtins.replaceChildren();
  for(const [name,definition] of Object.entries(library)){const option=new Option(name,name);option.disabled=!compatible(mapping,definition[1]);if(option.disabled)option.textContent+=' · map bones';builtins.append(option)}
  builtins.value=[...builtins.options].find(o=>o.value===previous&&!o.disabled)?.value||[...builtins.options].find(o=>!o.disabled)?.value||'';
  applyClip.disabled=!builtins.value;importMotion.disabled=!bones.length;
 }
 function makeMapping(){
  mapping=mapBones(bones);const fields=e('div',null,'motion-mapping');
  mappingBox.append(e('p','For upright humanoids. Match the upper and lower segments on each side. Preview the result before export.','note'),fields);
  for(const role of roles){const label=e('label',role.replaceAll('_',' ')),picker=e('select');picker.add(new Option('Unmapped',''));for(const [i,b] of bones.entries())picker.add(new Option(b.name||'Bone '+(i+1),i));picker.value=mapping[role]?bones.indexOf(mapping[role]):'';picker.onchange=()=>{if(picker.value==='')delete mapping[role];else mapping[role]=bones[Number(picker.value)];refreshMotions()};label.append(picker);fields.append(label)}
  refreshMotions();
 }
 function addClip(value){
  const base=value.name;let n=2;while(clips.some(c=>c.name===value.name))value.name=base+' '+n++;
  clip.add(new Option(value.name,clips.length));clips.push(value);clip.value=clips.length-1;clip.onchange();
  info.textContent=value.name+' added. Preview it, then apply rig / animation edits and save as GLB or FBX.';
 }
 applyClip.onclick=()=>{try{endPreview();restore(rest);addClip(makeClip(builtins.value,mapping,{speed:Number(speed.value),start:Number(trimStart.value)/100,end:Number(trimEnd.value)/100,height:box.getSize(new THREE.Vector3()).y,groundMotion:ground.checked}));speed.value=1}catch(err){info.textContent=String(err)}};
 importMotion.onclick=()=>{
  const input=e('input');input.type='file';input.accept='.glb,model/gltf-binary';
  input.onchange=async()=>{try{
   const file=input.files[0];if(!file)return;if(file.size>100e6)throw new Error('Choose a self-contained GLB under 100 MB.');
   const data=await file.arrayBuffer(),view=new DataView(data);
   if(data.byteLength<20||view.getUint32(0,true)!==0x46546c67||view.getUint32(16,true)!==0x4e4f534a||20+view.getUint32(12,true)>data.byteLength)throw new Error('Choose a valid GLB motion source.');
   const metadata=JSON.parse(new TextDecoder().decode(new Uint8Array(data,20,view.getUint32(12,true))));
   if([...(metadata.buffers||[]),...(metadata.images||[])].some(item=>item.uri&&!item.uri.startsWith('data:')))throw new Error('Motion sources must have embedded data.');
   const source=await new GLTFLoader().parseAsync(data,'');const sourceBones=[];source.scene.traverse(n=>{if(n.isBone)sourceBones.push(n)});
   if(!source.animations.length)throw new Error('The source GLB has no animation clips.');
   endPreview();restore(rest);const from=mapBones(sourceBones);const motions=source.animations.map(c=>retargetRotations(source.scene,c,from,mapping));
   for(const motion of motions)addClip(motion);disposeTree(source.scene);
  }catch(err){info.textContent=String(err)}};
  input.click();
 };
 const advanced=e('details',null,'rig-advanced');advanced.append(e('summary','Pose and custom keyframes'));
 for(const node of [...panel.children]){if(node!==motions&&node!==player&&node!==save)advanced.append(node)}
 panel.insertBefore(advanced,save);host.insertBefore(motions,stage);host.insertBefore(player,stage);
 motions.hidden=player.hidden=true;
 const depth=e('select');depth.setAttribute('aria-label','Joint placement depth');for(const t of ['Center through mesh','Surface'])depth.append(e('option',t));toolbar.append(depth);
 const state=()=>bones.map(b=>({p:b.position.toArray(),q:b.quaternion.toArray(),s:b.scale.toArray()}));
 function restore(s){if(!s)return;bones.forEach((b,i)=>{if(s[i]){b.position.fromArray(s[i].p);b.quaternion.fromArray(s[i].q);b.scale.fromArray(s[i].s)}});refreshPose()}
 function remember(){history.push(state());if(history.length>60)history.shift();future=[];refreshButtons()}
 function refreshButtons(){undo.disabled=!history.length;redo.disabled=!future.length;dirty=true;panel.hidden=host.mode==='markers';motions.hidden=player.hidden=host.mode!=='animate';if(host.mode==='pose')advanced.open=true;markerGroup.visible=host.mode==='markers';if(skeleton)skeleton.visible=showBones.checked;boneHandles.forEach(b=>b.visible=showBones.checked&&host.mode!=='markers')}
 function refreshPose(){root?.updateMatrixWorld(true);if(selected){for(const a of ['x','y','z'])axes[a].value=THREE.MathUtils.radToDeg(selected.rotation[a]).toFixed(1)}refreshButtons()}
 function chooseBone(index){selected=bones[index]||null;gizmo.detach();if(selected&&host.mode!=='markers'){gizmo.setMode(tool.value);gizmo.attach(selected)}bone.value=String(index);refreshPose();info.textContent=selected?'Editing '+(selected.name||'Bone '+index)+'. Rotate the gizmo or type angles.':'No skeleton in this mesh. Place joints, then build a rig.'}
 bone.onchange=()=>chooseBone(Number(bone.value));tool.onchange=()=>gizmo.setMode(tool.value);space.onchange=()=>gizmo.setSpace(space.value);
 mode.onchange=()=>{host.mode=mode.value;host.dispatchEvent(new CustomEvent('rig-mode',{detail:host.mode}));gizmo.detach();if(host.mode==='pose')chooseBone(Number(bone.value));refreshButtons()};showBones.onchange=refreshButtons;
 undo.onclick=()=>{if(history.length){future.push(state());restore(history.pop())}};redo.onclick=()=>{if(future.length){history.push(state());restore(future.pop())}};reset.onclick=()=>{endPreview();remember();restore(rest)};
 gizmo.addEventListener('dragging-changed',event=>{dragging=event.value;orbit.enabled=!event.value;if(!event.value)suppressPick=performance.now()+120});
 gizmo.addEventListener('mouseDown',()=>{if(host.mode==='markers')host.onMarkerEdit?.('begin');else remember()});
 gizmo.addEventListener('objectChange',()=>{if(host.mode==='markers'&&gizmo.object?.userData?.joint){const name=gizmo.object.userData.joint;host.onMarkerEdit?.('move',name,gizmo.object.position.toArray())}else refreshPose()});
 function frame(view=cameraView.value){if(!root)return;const distance=size*1.9,dir={Front:[0,0,1],Back:[0,0,-1],Left:[-1,0,0],Right:[1,0,0],Top:[0,1,.001],Perspective:[1,.6,1]}[view]||[1,.6,1];orbit.target.copy(center);camera.position.copy(center).add(new THREE.Vector3(...dir).normalize().multiplyScalar(distance));camera.near=Math.max(size/10000,.00001);camera.far=size*100;camera.updateProjectionMatrix();orbit.update()}
 cameraView.onchange=()=>frame();fit.onclick=()=>frame();host.getBoundingBoxCenter=()=>({x:center.x,y:center.y,z:center.z});
 function cast(x,y,objects){const r=renderer.domElement.getBoundingClientRect();pointer.set((x-r.left)/r.width*2-1,-(y-r.top)/r.height*2+1);ray.setFromCamera(pointer,camera);return ray.intersectObjects(objects,true)}
 host.positionAndNormalFromPoint=(x,y)=>{if(!root||host.mode!=='markers'||dragging||performance.now()<suppressPick)return null;const materials=[];root.traverse(n=>{if(n.isMesh)for(const m of(Array.isArray(n.material)?n.material:[n.material])){materials.push([m,m.side]);m.side=THREE.DoubleSide}});const hits=cast(x,y,[root]);for(const [m,side]of materials)m.side=side;if(!hits.length)return null;const point=hits[0].point.clone();if(depth.value==='Center through mesh'&&hits.length>1){const last=hits.findLast(h=>h.object===hits[0].object);if(last)point.lerp(last.point,.5)}return {position:{x:point.x,y:point.y,z:point.z}}};
 renderer.domElement.addEventListener('pointerdown',event=>{if(dragging||performance.now()<suppressPick)return;if(host.mode==='markers'){const hit=cast(event.clientX,event.clientY,[markerGroup])[0];if(hit){event.stopPropagation();const m=hit.object;host.onSelectJoint?.(m.userData.joint);gizmo.setMode('translate');gizmo.attach(m);suppressPick=performance.now()+200}}else{const hit=cast(event.clientX,event.clientY,boneHandles)[0];if(hit){event.stopPropagation();chooseBone(hit.object.userData.index)}}});
 host.setMarkers=(points,active)=>{for(const [name,item]of markers){if(!points[name]){if(gizmo.object===item)gizmo.detach();markerGroup.remove(item);item.geometry.dispose();item.material.dispose();markers.delete(name)}}for(const [name,p]of Object.entries(points)){let item=markers.get(name);if(!item){item=new THREE.Mesh(new THREE.SphereGeometry(Math.max(size*.008,.0001),12,8),new THREE.MeshBasicMaterial({color:0x9b87ff,depthTest:false}));item.renderOrder=100;item.userData.joint=name;markerGroup.add(item);markers.set(name,item)}item.position.fromArray(p);item.material.color.set(name===active?0xffdc65:0x9b87ff)}refreshButtons()};
 function rebuildClip(){if(!bones.length)return null;const sorted=[...keys].sort((a,b)=>a.t-b.t),tracks=[];if(!sorted.length)return null;for(let index=0;index<bones.length;index++){const b=bones[index],times=sorted.map(k=>k.t);for(const [suffix,field,Track]of [['.position','p',THREE.VectorKeyframeTrack],['.quaternion','q',THREE.QuaternionKeyframeTrack],['.scale','s',THREE.VectorKeyframeTrack]])tracks.push(new Track(b.uuid+suffix,times,sorted.flatMap(k=>k.pose[index][field])))}return new THREE.AnimationClip('Custom pose animation',duration,tracks)}
 function showKeys(){keyInfo.textContent=keys.length+' keyframes · '+keys.map(k=>k.t.toFixed(2)+'s').join(', ')}
 key.onclick=()=>{if(!bones.length)return;const t=Number(time.value);keys=keys.filter(k=>Math.abs(k.t-t)>.02);keys.push({t,pose:state()});showKeys();info.textContent='Pose keyframe saved at '+t.toFixed(2)+' s. Add another pose at a different time.'};deleteKey.onclick=()=>{keys=keys.filter(k=>Math.abs(k.t-Number(time.value))>.05);showKeys()};len.onchange=()=>{duration=Math.min(300,Math.max(.1,Number(len.value)||2));time.max=duration};
 function selectedClip(){return clip.value==='custom'?rebuildClip():clips[Number(clip.value)]}
 function endPreview(){
  playing=false;previewStarted=false;action?.stop();play.textContent='Play';dirty=true;
 }
 function seek(value){
  const c=selectedClip();if(!c||!mixer)return false;
  mixer.stopAllAction();action=mixer.clipAction(c);action.reset().setLoop(THREE.LoopOnce,1);
  action.clampWhenFinished=true;action.play();action.time=Math.min(value,c.duration);mixer.update(0);
  previewStarted=true;dirty=true;seconds.textContent=Number(value).toFixed(2)+' s';return true;
 }
 clip.onchange=()=>{endPreview();const c=selectedClip();time.max=c?.duration||duration;time.value=0;seconds.textContent='0.00 s'};
 play.onclick=()=>{if(playing){playing=false;play.textContent='Play';return}const t=Number(time.value)>=Number(time.max)-.01?0:Number(time.value);if(!seek(t)){info.textContent='Choose a built-in animation, import motion, or add pose keyframes.';return}playing=true;play.textContent='Pause'};
 stop.onclick=()=>{endPreview();restore(rest);time.value=0;seconds.textContent='0.00 s'};
 replay.onclick=()=>{stop.click();play.click()};
 time.oninput=()=>{playing=false;play.textContent='Play';seek(Number(time.value))};
 save.onclick=async()=>{if(!root)return;save.disabled=true;gizmo.detach();try{const animations=[...clips],custom=rebuildClip();if(custom)animations.push(custom);if(previewStarted){endPreview();restore(rest)}const data=await new GLTFExporter().parseAsync(root,{binary:true,animations,onlyVisible:false});const blob=new Blob([data],{type:'model/gltf-binary'}),reader=new FileReader();reader.onload=async()=>{try{info.textContent=await pywebview.api.rig_save_scene(reader.result)}catch(err){info.textContent=String(err)}finally{save.disabled=false}};reader.onerror=()=>{info.textContent='Could not read the generated GLB.';save.disabled=false};reader.readAsDataURL(blob)}catch(err){info.textContent='Export failed: '+err;save.disabled=false}};
 const resize=new ResizeObserver(()=>{const w=stage.clientWidth,h=stage.clientHeight;if(w&&h){renderer.setSize(w,h,false);camera.aspect=w/h;camera.updateProjectionMatrix();dirty=true}});resize.observe(stage);
 new GLTFLoader().load(url,gltf=>{if(disposed){disposeTree(gltf.scene);return}root=gltf.scene;scene.add(root);root.updateMatrixWorld(true);box.setFromObject(root);box.getCenter(center);size=Math.max(...box.getSize(new THREE.Vector3()).toArray(),.01);root.traverse(n=>{if(n.isBone)bones.push(n)});rest=state();floor.scale.setScalar(size*2);floor.position.set(center.x,box.min.y-size*.005,center.z);makeMapping();bones.forEach((b,index)=>{const o=e('option',b.name||'Bone '+index);o.value=index;bone.append(o);const h=new THREE.Mesh(new THREE.SphereGeometry(size*.006,8,6),new THREE.MeshBasicMaterial({color:0xffc86b,depthTest:false}));h.userData.index=index;h.renderOrder=99;scene.add(h);boneHandles.push(h)});skeleton=new THREE.SkeletonHelper(root);skeleton.material.depthTest=false;skeleton.renderOrder=98;scene.add(skeleton);clips=gltf.animations||[];mixer=new THREE.AnimationMixer(root);const custom=e('option','Custom pose animation');custom.value='custom';clip.append(custom);clips.forEach((c,index)=>{const o=e('option',c.name||'Clip '+index);o.value=index;clip.append(o)});clip.value=clips.length?'0':'custom';time.max=clips[0]?.duration||duration;frame();if(bones.length){mode.value='animate';mode.onchange()}refreshButtons();info.textContent=bones.length?bones.length+' bones. Choose Pose skeleton to edit, or Animate to make keyframes.':'Place the body joints, then build the rig. Select a placed marker to drag it with the gizmo.';host.dispatchEvent(new Event('load'))},undefined,error=>{info.textContent='3D scene could not open: '+error;host.dispatchEvent(new Event('error'))});
 function tick(){
  if(disposed)return;
  if(!host.isConnected){dispose();return}
  const dt=Math.min(clock.getDelta(),.1);
  if(playing&&mixer&&action){
   const next=action.time+dt*Number(speed.value),max=Math.max(.001,Number(time.max));
   if(next>=max){if(loop.checked)seek(next%max);else{seek(max);playing=false;play.textContent='Play'}}else{action.time=next;mixer.update(0)}
   time.value=action.time;seconds.textContent=action.time.toFixed(2)+' s';dirty=true;
  }
  if(dirty){root?.updateMatrixWorld(true);boneHandles.forEach((h,i)=>bones[i].getWorldPosition(h.position));orbit.update();renderer.render(scene,camera);dirty=false}
  frameId=requestAnimationFrame(tick);
 }
 function disposeTree(tree){tree.traverse(n=>{n.geometry?.dispose();if(n.material)for(const m of(Array.isArray(n.material)?n.material:[n.material])){for(const value of Object.values(m))if(value?.isTexture)value.dispose();m.dispose()}})}
 function dispose(){if(disposed)return;disposed=true;cancelAnimationFrame(frameId);resize.disconnect();gizmo.dispose();orbit.dispose();mixer?.stopAllAction();disposeTree(scene);renderer.dispose()}
 host.dispose=dispose;frameId=requestAnimationFrame(tick);return host;
};
