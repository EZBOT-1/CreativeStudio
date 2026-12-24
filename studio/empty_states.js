(() => {
 const examples={
  segmentation:['bicycle','person','foreground plant'],
  image:['A tiny glass greenhouse on a mossy hillside','An editorial photo of a cobalt-blue desk lamp','A watercolor map of a seaside village'],
  voice:['Welcome to the studio. Let’s make something together.','The train leaves at seven. I’ll meet you by the clock.'],
  music:['Warm acoustic guitar and soft piano, calm and hopeful','Upbeat instrumental synth-pop with a bright bassline'],
  assistant:['Make a chunky robot figurine with rounded hands','Create a stylized mushroom house with a broad base'],
  video:['A paper boat drifting across a quiet pond','A slow camera move through a sunlit greenhouse'],
  editor:['Keep seconds 5 through 20 and mute the clip','Resize to 1280 × 720 and add a short fade out'],
 };
 const hints={
  segmentation:'Choose a source image and describe the object to isolate. The generated segmentation mask appears here.',
  depth:'Choose a source image. The estimated grayscale depth map appears here; no text prompt is required.',
  upscale:'Choose the image you want enlarged. The enhanced image appears here.',
  restyle:'Add a guide video and reference image, then describe the requested transformation.',
  image:'Describe the subject, style, and lighting, then choose Create image.',
  voice:'Enter the words you want spoken and choose a reference voice.',
  music:'Describe the instruments and mood, then choose Create music.',
  assistant:'Describe the object you want to turn into a 3D asset.',
  three:'A clear photo with a simple background works well. Add other angles if your model supports them.',
  video:'Describe the scene and motion, or add a source file when the workflow asks for one.',
  editor:'Choose a video and describe what you want to change.',
  rigging:'Open a character to create a rig or preview animations.',
  view:'Drop a supported 3D file here or browse to inspect it.',
 };
 const node=(tag,text,cls)=>{const element=document.createElement(tag);if(text)element.textContent=text;if(cls)element.className=cls;return element};
 window.previewInterface=()=>true;
 window.studioEmptyState=function(kind,input,upload,browse){
  const state=node('div',null,'studio-empty');
  const icons={image:'▧',voice:'♪',music:'♫',video:'▷',editor:'▷',three:'◇',assistant:'◇',rigging:'◇',view:'◇'};
  const icon=node('span',icons[kind]||'▧','studio-empty-icon');icon.setAttribute('aria-hidden','true');
  const label={segmentation:'Segmentation mask preview',depth:'Depth map preview',upscale:'Upscaled image preview',restyle:'Restyled video preview',image:'Image preview',voice:'Audio preview',music:'Music preview',video:'Video preview',editor:'Edited video',three:'3D preview',assistant:'3D preview',rigging:'Rig preview',view:'Model preview',printing:'Print preview'};
  state.append(icon,node('strong',label[kind]||'Result preview'),node('p',hints[kind]||'Your result will appear here when it is ready.'));
  if(input&&examples[kind]){
   const list=node('div',null,'studio-examples');
   for(const example of examples[kind]){const button=node('button',example);button.type='button';button.onclick=()=>{input.value=example;input.dispatchEvent(new Event('input',{bubbles:true}));input.focus()};list.append(button)}
   state.append(list);
  }
  if(upload){
   const drop=node('button',kind==='three'?'Drop an image or browse':kind==='view'?'Drop a 3D file or browse':'Drop a GLB or browse','studio-empty-drop');
   drop.type='button';drop.onclick=browse;drop.ondragover=event=>{event.preventDefault();drop.classList.add('dragging')};
   drop.ondragleave=()=>drop.classList.remove('dragging');
   drop.ondrop=event=>{event.preventDefault();drop.classList.remove('dragging');upload(event.dataTransfer.files)};
   state.append(drop);
  }
  return state;
 };
 document.body.classList.toggle('interface-preview',window.previewInterface());
})();
