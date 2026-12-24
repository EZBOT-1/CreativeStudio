window.modelFormatSelect=function(originalLabel,compact=false){
 const select=document.createElement('select');select.setAttribute('aria-label','Save model format');select.className='save-model-format';
 const formats={glb:'GLB · colors & rig',glb_static:'GLB · colors, no rig',obj:'OBJ · geometry only',stl:'STL · geometry, max 200 mm','3mf':'3MF · face colors, max 200 mm',fbx:'FBX · materials & rig',ply:'PLY · geometry',blend:'Blender · full scene'};
 if(originalLabel){const option=document.createElement('option');option.value='original';option.textContent=originalLabel;select.append(option)}
 const compactLabels={glb:'GLB',glb_static:'GLB (no rig)',obj:'OBJ',stl:'STL','3mf':'3MF',fbx:'FBX',ply:'PLY',blend:'Blender'};
 for(const [value,label] of Object.entries(formats)){
  const option=document.createElement('option');option.value=value;option.textContent=compact?compactLabels[value]:label;option.title=label;select.append(option);
 }
 return select;
};
window.viewerControls=function(view){
 const e=(tag,text)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;return n},bar=e('div'),camera=e('select'),clips=e('select'),play=e('button','Play animation'),pause=e('button','Pause'),time=e('input'),note=e('p');bar.className='viewer-controls';camera.setAttribute('aria-label','Camera view');clips.setAttribute('aria-label','Animation clip');time.type='range';time.min=0;time.max=1;time.step=.001;time.value=0;time.setAttribute('aria-label','Animation position');
 for(const [value,label] of [['0deg 75deg 105%','Perspective'],['0deg 90deg 105%','Front'],['180deg 90deg 105%','Back'],['90deg 90deg 105%','Left'],['270deg 90deg 105%','Right'],['0deg 0deg 105%','Top']]){const o=e('option',label);o.value=value;camera.append(o)}camera.onchange=()=>{view.cameraOrbit=camera.value;view.cameraTarget='auto auto auto';view.jumpCameraToGoal?.()};play.onclick=()=>view.play();pause.onclick=()=>view.pause();time.oninput=()=>{view.pause();view.currentTime=Number(time.value)*(view.duration||0)};note.className='note';bar.append(camera,clips,play,pause,time,note);
 function load(){clips.replaceChildren();for(const name of view.availableAnimations||[]){const option=e('option',name);clips.append(option)}const has=!!clips.options.length;clips.disabled=play.disabled=pause.disabled=time.disabled=!has;note.textContent=has?'Select a clip, play it, or scrub to inspect the pose.':'This model contains no animation clips. Rigging creates bones and weights; it does not add motion.';if(has)view.animationName=clips.value}clips.onchange=()=>{view.pause();view.animationName=clips.value;view.currentTime=0};view.addEventListener('load',load);if(view.loaded)load();const timer=setInterval(()=>{if(!view.isConnected){clearInterval(timer);return}if(view.duration&&!view.paused)time.value=view.currentTime/view.duration},200);return bar;
};
