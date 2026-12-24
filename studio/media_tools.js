/* Local workflows for processing media already on disk. */
(() => {
 const element = (tag, text, cls) => {
  const el = document.createElement(tag);
  if (text) el.textContent = text;
  if (cls) el.className = cls;
  return el;
 };
 const tools = [
  ['media-sam31', 'SAM 3.1', 'Segment objects by name and save a mask.'],
  ['media-depth-anything-3', 'Depth Anything 3', 'Create a grayscale depth map from an image.'],
  ['media-real-esrgan', 'Real-ESRGAN ×4', 'Enlarge an image while reconstructing detail.'],
  ['template-video-wan-vace-13b', 'Wan VACE 1.3B', 'Restyle a guide clip using a prompt and a reference image.'],
 ];
 const local = [
   ['faster-whisper-turbo','Faster-Whisper Large-v3 Turbo','Transcribe an audio or video file locally and save the words as text.','Transcribe'],
   ['rife-422','RIFE 4.22','Double a video’s frame rate with interpolated frames.','Interpolate video'],
   ['bs-roformer-dereverb','BS-RoFormer · Dereverb','Separate dry audio and reverberation into individual WAV files.','Separate audio'],
  ];
 window.mountStudioAudioMedia = async (root,id) => {
  const config=local.find(row=>row[0]===id);
  if(!config)return;
  const slot=element('section','','universal-catalog');
  root.append(slot);
  try{
   const models=await pywebview.api.catalog_models();
   if(slot.isConnected)addLocalTool(slot, models.find(row=>row.id===id),config);
  }catch(error){if(slot.isConnected)slot.append(element('p',String(error),'status'))}
 };
 window.openMediaTools = async root => {
  const nav=element('nav','','library-tabs studio-horizontal-tabs media-tool-tabs');
  nav.setAttribute('aria-label','Media Tools modes');
  // A mouse wheel can move an overflowing tab strip, without capturing page scrolling
  // at either end or replacing native touchpad horizontal gestures / pinch zoom.
  nav.addEventListener('wheel',event=>{
   if(event.defaultPrevented||event.ctrlKey||event.metaKey||event.shiftKey||!event.deltaY||event.deltaX)return;
   const max=nav.scrollWidth-nav.clientWidth;
   if(max<1)return;
   const before=nav.scrollLeft;
   const unit=event.deltaMode===1?16:event.deltaMode===2?nav.clientWidth:1;
   const after=Math.max(0,Math.min(max,before+event.deltaY*unit));
   if(Math.abs(after-before)<.5)return;
   nav.scrollLeft=after;
   if(nav.scrollLeft!==before)event.preventDefault();
  },{passive:false});
  const host=element('div','','media-tool-panels');
  const labels={
   'media-sam31':['Object Segmentation','crop'],
   'media-depth-anything-3':['Depth Maps','layers'],
   'media-real-esrgan':['Image Upscaling','image'],
   'template-video-wan-vace-13b':['Video Restyling','video'],
   'faster-whisper-turbo':['Transcription','transcript'],
   'rife-422':['Frame Interpolation','clapper'],
   'bs-roformer-dereverb':['Audio Restoration','waveform'],
   'subtitles':['Subtitles & Dubbing','transcript']
  };
  const panels=new Map(),buttons=new Map();let selected='';
  const heading=element('h1'),description=element('p');
  const purposes={
   'media-sam31':'Separate objects from an image and create a mask.',
   'media-depth-anything-3':'Estimate depth from a single image.',
   'media-real-esrgan':'Enlarge images and restore fine detail.',
   'template-video-wan-vace-13b':'Restyle existing video with an image and prompt.',
   'faster-whisper-turbo':'Convert audio or video speech into text.',
   'rife-422':'Increase video frame rate using frame interpolation.',
   'bs-roformer-dereverb':'Separate clean audio from reverberation.',
   'subtitles':'Create, edit, export and dub subtitles.'
  };
  root.append(nav,heading,description,host);
  async function activate(id){
   if(!labels[id]||!root.isConnected)return;
   selected=id;try{localStorage.studioMediaMode=id}catch{}
   heading.textContent=labels[id][0];description.textContent=purposes[id];
   const title=document.querySelector('#title'),subtitle=document.querySelector('#subtitle');
   if(title)title.textContent=labels[id][0];if(subtitle)subtitle.textContent=purposes[id];
   for(const [key,button] of buttons){const active=key===id;button.classList.toggle('active',active);button.setAttribute('aria-pressed',String(active));}
   for(const [key,panel] of panels){panel.hidden=key!==id;panel.style.display=panel.hidden?'none':'';}
   if(panels.has(id))return;
   const panel=element('section','','media-tool-panel');panel.dataset.mediaTool=id;panel.setAttribute('aria-label',labels[id][0]);panels.set(id,panel);host.append(panel);
   try{
    const workflow=tools.find(row=>row[0]===id),config=local.find(row=>row[0]===id);
    if(workflow){
     panel.append(element('h2',labels[id][0]),element('p',workflow[1]+' · '+workflow[2],'note'));
     await window.openTemplateStudio(id,'media',undefined,panel);
    }else if(config){
     const slot=element('section','','universal-catalog media-tool-single');panel.append(slot);
     const models=await pywebview.api.catalog_models();
     if(slot.isConnected)addLocalTool(slot,models.find(row=>row.id===id),config);
    }else{
     panel.append(element('h2',labels[id][0]));window.mountSubtitleDubbing(panel);
     const detail=panel.querySelector('details');if(detail)detail.open=true;
    }
   }catch(error){if(panel.isConnected){panel.append(element('p',String(error),'status'));const retry=element('button','Try again');retry.onclick=()=>{panels.delete(id);panel.remove();void activate(id)};panel.append(retry)}}
  }
  for(const [id,[name,glyph]] of Object.entries(labels)){
   const button=element('button',name);button.type='button';window.studioDecorateModeTab?.(button,glyph);buttons.set(id,button);
   button.onclick=()=>{if(selected!==id)void activate(id)};nav.append(button);
  }
  let saved='';try{saved=localStorage.studioMediaMode||''}catch{}
  await activate(Object.hasOwn(labels,saved)?saved:'media-sam31');
 };

 function addLocalTool(grid, model, [id, name, description, action]) {
  const card = element('article', '', 'universal-card');
  const install = element('button', id === 'rife-422' ? 'Install runtime' : 'Install model');
  const choose = element('button', 'Choose file');
  const start = element('button', action, 'primary');
  const cancel = element('button', 'Cancel');
  const save = element('button', 'Save transcript');
  save.hidden = id !== 'faster-whisper-turbo';
  const recording = element('p', 'No file selected', 'note');
  const status = element('div', model?.installed ? 'Ready' : 'Install the local runtime first.', 'status');
  const result = element('textarea');
  result.readOnly = true;
  result.rows = 6;
  result.hidden = true;
  result.setAttribute('aria-label', 'Transcript');
  const outputs = element('div');
  const actions = element('div', '', 'actions');
  const sources=element('div', '', 'actions');
  sources.append(install,choose);actions.append(start,cancel);
  studioActionBar(actions,start,cancel,()=>!model?.installed?'Install the runtime to continue.':'Choose a file to continue.');
  card.append(element('h2', name), element('p', description), sources, recording, actions, status, result, save, outputs);
  studioProgressPreview(status,cancel);
  const progress=(running,percent,paused)=>status.updateGeneration({running,overall_percent:percent,paused,message:status.textContent});
  grid.append(card);
  const api = pywebview.api;
  let selected = false, busy = false, otherBusy=false, hasResult = false;
  const refresh = () => {
   install.hidden = !!model?.installed;
   install.disabled = !model?.install_enabled || busy;
   choose.disabled = busy;
   start.disabled = !model?.installed || !selected || busy || otherBusy;
   cancel.disabled = !busy;
   save.disabled = !hasResult || busy;
  };
  const report = async action => {
   try { await action(); } catch (error) { status.textContent = String(error); }
   refresh();
  };
  refresh();
  install.onclick = () => report(() => installAndRun(model, message => status.textContent = message, () => {
   model.installed = true;
   status.textContent = 'Installed. Choose a file to process.';
   refresh();
  }));
  choose.onclick = () => report(async () => {
   const name = await api.media_choose_recording(id);
   if (name) {
    selected = true;
    recording.textContent = name;
   }
  });
  start.onclick = () => report(async () => {
   status.textContent = await api.media_transcribe(id);
   busy = true;
   progress(true);
   hasResult = false;
   result.hidden = true;
   outputs.replaceChildren();
  });
  cancel.onclick = () => report(async () => {const state=await api.media_transcription_status();if(state.model_id===id&&state.running)status.textContent=await api.media_cancel()});
  save.onclick = () => report(async () => {const state=await api.media_transcription_status();if(state.model_id===id&&state.result)status.textContent=await api.media_save_transcript()});
  const tick = async () => {
   if (!card.isConnected) return;
   if(card.closest('.media-tool-panel')?.hidden){setTimeout(tick,800);return}
   try {
    const state = await api.media_transcription_status();
    otherBusy=state.model_id!==id&&!!state.running;
    if(otherBusy){status.textContent='Another media job is running. Follow its progress in Tasks.';refresh();}
    else if(state.model_id!==id){if(busy)busy=false;hasResult=false;if(status.textContent==='Another media job is running. Follow its progress in Tasks.')status.textContent='Ready';refresh();}
    if (state.model_id === id && (state.running || busy || state.result && !hasResult)) {
     busy = !!state.running;
     hasResult = !!state.result;
     const percent=studioProgressPercent(state.overall_percent)??studioProgressPercent(state.stage_percent);
     status.textContent = [state.message,busy&&percent!=null?Math.round(percent)+'%':''].filter(Boolean).join(' · ');
     progress(busy,percent,state.paused);
     result.hidden = !hasResult || !state.text;
     if (state.text) result.value = state.text;
     if (hasResult && !outputs.childElementCount) {
      for (const item of state.outputs || []) {
       const player = element(id === 'rife-422' ? 'video' : 'audio');
       player.controls = true;
       player.src = item.url;
       player.style.maxWidth = '100%';
       const download = element('a', 'Save ' + item.name);
       download.href = item.url;
       download.download = item.name;
       outputs.append(player, download);
      }
     }
     refresh();
    }
   } catch (error) { status.textContent = String(error); }
   if (card.isConnected) setTimeout(tick, 800);
  };
  tick();
 }
})();
