/* Video Studio: managed local timeline projects with real preview exports. */
(() => {
 const e=(tag,text,cls)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n};
 const url=value=>value.split('/').map(encodeURIComponent).join('/');
 const clone=value=>JSON.parse(JSON.stringify(value));
 window.mountStudioTimeline=async(host,initialProject)=>{
  const root=e('section',null,'studio-timeline'),headline=e('h1','Timeline Editor');
  const setup=e('div',null,'card'),trackBox=e('div',null,'card'),previewBox=e('section',null,'card');
  const projects=e('select'),choose=e('button','Open'),create=e('button','New timeline','primary');
  const importButton=e('button','Import media'),save=e('button','Save project'),undo=e('button','Discard unsaved changes');
  const outputName=e('input'),exportButton=e('button','Render preview / export','primary'),cancel=e('button','Cancel export');
  const exportPreset=e('select'),framing=e('select'),exportFps=e('select'),canvas=e('div',null,'actions');
  const exportWidth=number(1080,64,3840,2),exportHeight=number(1920,64,3840,2),modeNote=e('p',null,'note');
  const dimensions={shorts:[1080,1920],youtube:[1920,1080],square:[1080,1080]};
  for(const [key,name] of [['project','Use project size'],['shorts','9:16 Shorts / TikTok / Reels'],
                          ['youtube','16:9 YouTube'],['square','1:1 Square'],['custom','Custom resolution']])
   exportPreset.add(new Option(name,key));
  framing.add(new Option('Fit with black bars','fit'));framing.add(new Option('Center crop (cuts edges)','crop'));
  exportFps.add(new Option('Use timeline FPS',''));
  for(const rate of [24,25,30,50,60])exportFps.add(new Option(rate+' FPS',String(rate)));
  const runtime=e('button','Install / repair editing tools'),openFolder=e('button','Open exports folder'),summary=e('span',null,'note');
  const status=e('p','Loading local projects.','status'),running=e('progress'),video=e('video');
  const previous=e('select'),recent=e('div',null,'actions'),live=e('div',null,'actions');
  let project=null,model=null,committed=null,dirty=false,busy=false,job=false,timer=0,latest=null;
  for(const control of [choose,create,importButton,save,undo,exportButton,cancel,runtime,openFolder])control.type='button';
  function label(name,control){const text=e('label',name);text.append(control);return text}
  function group(...children){const row=e('div',null,'actions');row.append(...children);return row}
  function number(value,min,max,step=1){
   const input=e('input');input.type='number';input.min=min;input.max=max;input.step=step;input.value=value;
   input.style.width='7rem';return input
  }
  function setStatus(text){status.textContent=text||'Ready.'}
  function alive(){return root.isConnected}
  function guard(fn){return async()=>{
   if(busy)return;
   busy=true;sync();
   try{await fn()}catch(error){setStatus(String(error))}
   finally{busy=false;sync()}
  }}
  function changed(){
   dirty=true;setStatus('Unsaved changes.');sync();drawMap();
  }
  function sync(){
   const enabled=!!project,locked=busy||job;
   choose.disabled=dirty||locked||!projects.value;
   create.disabled=dirty||locked;
   importButton.disabled=!enabled||locked;
   save.disabled=!enabled||locked||!dirty;
   undo.disabled=!enabled||locked||!dirty;
   exportButton.disabled=!enabled||locked||!model?.picture?.length;
   cancel.disabled=!job||busy;
   runtime.hidden=!enabled||project.ffmpeg;
   root.dataset.unsaved=String(dirty);
   summary.textContent=enabled?(dirty?'Unsaved changes':'Saved locally'):'No timeline open';
   running.hidden=!job;
   for(const control of [exportPreset,framing,exportFps,exportWidth,exportHeight])control.disabled=!enabled||locked;
   renderExportOptions();
   trackBox.inert=!enabled||locked;
  }
  outputName.value='Timeline.mp4';
  outputName.setAttribute('aria-label','MP4 filename');
  projects.setAttribute('aria-label','Saved timelines');
  previous.setAttribute('aria-label','Rendered files');
  previous.onchange=()=>showVideo(previous.value);
  status.setAttribute('role','status');
  running.setAttribute('aria-label','FFmpeg export running');
  video.controls=true;video.hidden=true;video.preload='metadata';video.style.cssText='width:100%;max-height:48vh;border-radius:calc(10px * var(--studio-round-scale,1));background:black';
  video.onerror=()=>setStatus('Preview could not be played here. The export remains in the project folder.');
  setup.append(group(projects,choose,create),group(importButton,save,undo,summary));
  const heading=e('h2','Picture and audio tracks'),description=e('p','Place clips in frames. Enable Source audio on individual videos if needed, and mix up to four separate audio tracks. Older timelines keep video clips muted until enabled. Picture clips can fade to or from black; zero frames keeps a hard cut. Drag a clip or either edge. Use arrow keys on the selected grip for one-frame steps, or Shift + arrow for ten frames.','note');
  const map=e('div',null,'timeline-visual-map'),settings=e('div',null,'actions'),lanes=e('div');
  trackBox.append(heading,description,settings,map,lanes);
  live.append(outputName,exportButton,cancel,runtime);recent.append(label('Rendered files',previous),openFolder);
  const format=group(label('Export format',exportPreset),label('Framing',framing),label('Export FPS',exportFps));
  canvas.append(label('Export width',exportWidth),label('Export height',exportHeight));
  previewBox.append(e('h2','Rendered preview'),format,canvas,modeNote,live,recent,running,video);
  function renderExportOptions(){
   canvas.hidden=exportPreset.value!=='custom';
   const [width,height]=exportPreset.value==='custom'?[exportWidth.value,exportHeight.value]:
                          dimensions[exportPreset.value]||[model?.width,model?.height];
   const fps=exportFps.value||model?.fps;
   modeNote.textContent=model?width+' × '+height+' at '+fps+' FPS. '
      +(framing.value==='crop'?'Center crop fills the frame by removing picture edges. ':'Fit preserves the whole image. ')
      +'Export settings do not change project timing.':'';
  }
  exportPreset.onchange=framing.onchange=exportFps.onchange=renderExportOptions;
  exportWidth.oninput=exportHeight.oninput=renderExportOptions;
  root.append(headline,e('p','Edit saved local clips and stills, mix separate audio, then render an MP4.','note'),setup,trackBox,previewBox,status);
  host.append(root);sync();
  function showVideo(address){
   if(!address){video.removeAttribute('src');video.hidden=true;return}
   video.src=url(address);video.hidden=false;
  }
  function updateExports(){
   previous.replaceChildren(new Option('Choose a render',''));
   for(const row of project?.exports||[])previous.add(new Option(row.name,row.url));
   const selected=project?.exports?.some(row=>row.url===latest)?latest:project?.exports?.[0]?.url||'';
   previous.value=selected;recent.hidden=!selected;showVideo(selected);
  }
  async function list(){
   const rows=await pywebview.api.timeline_projects();
   if(!alive())return;
   projects.replaceChildren(new Option('Choose a timeline',''));
   for(const row of rows)projects.add(new Option(row.id.slice(0,8)+' · '+new Date(row.updated*1000).toLocaleString(),row.id));
   if(project)projects.value=project.id;
   sync();
  }
  function setProject(row){
   project=row;model=clone(row.document);committed=clone(model);dirty=false;latest=null;
   exportPreset.value='project';framing.value='fit';exportFps.value='';
   exportWidth.value=model.width;exportHeight.value=model.height;
   draw();updateExports();sync();
  }
  projects.onchange=sync;
  choose.onclick=guard(async()=>{setProject(await pywebview.api.timeline_open(projects.value));setStatus('Opened saved timeline.');await refresh()});
  create.onclick=guard(async()=>{setProject(await pywebview.api.timeline_create());await list();setStatus('New timeline saved. Import a clip to begin.')});
  importButton.onclick=guard(async()=>{
   const media=await pywebview.api.timeline_pick_media(project.id);
   if(media){project.media=media;draw();setStatus('Media imported. Choose an asset and add it to a track.')}
  });
  async function persist(){
   model=clone(await pywebview.api.timeline_save(project.id,model));committed=clone(model);dirty=false;draw();
  }
  save.onclick=guard(async()=>{await persist();setStatus('Project saved.')});
  undo.onclick=guard(async()=>{model=clone(committed);dirty=false;draw();setStatus('Unsaved changes discarded.')});
  exportButton.onclick=guard(async()=>{
   if(dirty)await persist();
   const options={preset:exportPreset.value,framing:framing.value};
   if(exportFps.value)options.fps=Number(exportFps.value);
   if(options.preset==='custom'){
    if(!exportWidth.value||!exportHeight.value)throw Error('Enter even export width and height.');
    options.width=Number(exportWidth.value);options.height=Number(exportHeight.value);
   }
   const reply=await pywebview.api.timeline_export(project.id,outputName.value.trim(),options);job=reply.running;setStatus(reply.message);
   if(!job)await refresh();
  });
  cancel.onclick=guard(async()=>{await pywebview.api.timeline_cancel(project.id);setStatus('Canceling export.')});
  runtime.onclick=guard(async()=>reviewEngine('editor'));
  openFolder.onclick=guard(async()=>pywebview.api.timeline_open_exports(project.id));
  function dragBounds(track,clip,mode){
   const sorted=track.slice().sort((a,b)=>a.start-b.start);
   const index=sorted.indexOf(clip),previous=sorted[index-1],next=sorted[index+1];
   const min=previous?previous.start+previous.length:0;
   const projectLimit=model.fps*1800, max=Math.min(next?.start??projectLimit,projectLimit);
   const end=clip.start+clip.length;
   const shortest=Math.max(1,(clip.fade_in||0)+(clip.fade_out||0));
   if(clip.start<min||end>max||clip.length<1)return null;
   if(mode==='move')return [min-clip.start,max-end];
   if(mode==='trim-start')return [Math.max(min-clip.start,clip.kind==='image'?-Infinity:-clip.trim),clip.length-shortest];
   return [shortest-clip.length,Math.min(max-end,projectLimit-clip.trim-clip.length)];
  }
  function changes(original,mode,delta){
   if(mode==='move')return {start:original.start+delta,length:original.length,trim:original.trim};
   if(mode==='trim-start')return {start:original.start+delta,length:original.length-delta,
                                  trim:original.kind==='image'?0:original.trim+delta};
   return {start:original.start,length:original.length+delta,trim:original.trim};
  }
  function drawMap(){
   if(!model)return;
   const all=[['Picture',model.picture],...model.audio.map((t,i)=>['Audio '+(i+1),t])];
   const end=Math.max(0,...all.flatMap(([,t])=>t.map(c=>c.start+c.length)));
   const total=Math.min(model.fps*1800,Math.max(model.fps*5,end+Math.max(model.fps*2,Math.ceil(end*.12))));
   map.replaceChildren(e('p','Placed clips · '+(end/model.fps).toFixed(2)+' s · '+model.fps+' fps · ruler to '+(total/model.fps).toFixed(1)+' s','note'));
   for(const [trackIndex,[name,track]] of all.entries()){
    const row=e('div');row.style.cssText='display:grid;grid-template-columns:5rem 1fr;gap:.5rem;margin:.375rem 0';
    const bar=e('div');bar.style.cssText='position:relative;min-height:2.25rem;border-radius:calc(6px * var(--studio-round-scale,1));background:var(--raised,#26313e);overflow:hidden';
    bar.dataset.timelineFrames=String(total);
    for(const [index,clip] of track.entries()){
     const title=clip.media.split('/').at(-1).replace(/^[a-f0-9]{10}-/,'');
     const entry=e('div',null,'timeline-clip');
     entry.style.cssText='position:absolute;box-sizing:border-box;min-width:4px;white-space:nowrap;overflow:hidden;display:flex;align-items:stretch;height:2rem;top:.125rem;border:1px solid #a1afc1;border-radius:calc(5px * var(--studio-round-scale,1));color:white;background:'+(name==='Picture'?'#514a93':'#26616f')+';';
     const fit=value=>{
      entry.style.left=value.start/total*100+'%';
      entry.style.width=value.length/total*100+'%';
      entry.title=title+', frame '+value.start+' for '+value.length+' frames';
     };
     fit(clip);
     for(const [mode,label] of [['trim-start','Trim start'],['move','Move'],['trim-end','Trim end']]){
      const control=e('button',mode==='move'?title:mode==='trim-start'?'⟨':'⟩','timeline-clip-grip');
      control.type='button';
      const key=trackIndex+'-'+index+'-'+mode;
      control.dataset.clipGrip=key;
      control.setAttribute('aria-label',label+' '+title+' on '+name);
      control.title=label+' '+title+'. Arrow keys: one frame. Shift + arrow: ten frames.';
      control.style.cssText='touch-action:none;min-width:0;min-height:0;padding:0 .2rem;margin:0;border-radius:0;border:0;color:#fff;background:transparent;'+(mode==='move'?'flex:1;overflow:hidden;text-overflow:ellipsis;cursor:grab;':'flex:0 1 1.1rem;background:#0004;cursor:ew-resize;');
      control.onfocus=()=>{control.style.outline='2px solid #fff';control.style.outlineOffset='-2px'};
      control.onblur=()=>{control.style.outline='';control.style.outlineOffset=''};
      let drag=null;
      function commit(original,delta){
       if(!delta){fit(clip);return}
       Object.assign(clip,changes(original,mode,delta));changed();draw();
       map.querySelector('[data-clip-grip="'+key+'"]')?.focus({preventScroll:true});
       setStatus('Unsaved changes. '+title+' starts at frame '+clip.start+' and lasts '+clip.length+' frames.');
      }
      function limits(){
       const result=dragBounds(track,clip,mode);
       if(!result||result[0]>result[1]){
        setStatus('Fix the clip timing in the frame fields before dragging. Clips on one track cannot overlap.');
        return null;
       }
       return result;
      }
      function clamp(delta,bounds){return Math.min(bounds[1],Math.max(bounds[0],delta))}
      control.onkeydown=event=>{
       if(drag&&event.key==='Escape'){
        event.preventDefault();drag=null;fit(clip);return;
       }
       if(!['ArrowLeft','ArrowRight'].includes(event.key))return;
       event.preventDefault();
       const bounds=limits();
       if(!bounds)return;
       const delta=clamp((event.key==='ArrowRight'?1:-1)*(event.shiftKey?10:1),bounds);
       commit({...clip},delta);
      };
      control.onpointerdown=event=>{
       if(event.button!==0||!event.isPrimary)return;
       const bounds=limits(),pixels=bar.getBoundingClientRect().width;
       if(!bounds||pixels<1)return;
       event.preventDefault();
       control.focus({preventScroll:true});
       control.setPointerCapture(event.pointerId);
       drag={id:event.pointerId,x:event.clientX,pixels,bounds,original:{...clip},delta:0};
      };
      control.onpointermove=event=>{
       if(!drag||event.pointerId!==drag.id)return;
       const delta=clamp(Math.round((event.clientX-drag.x)*total/drag.pixels),drag.bounds);
       if(delta!==drag.delta){drag.delta=delta;fit(changes(drag.original,mode,delta))}
      };
      control.onpointerup=event=>{
       if(!drag||event.pointerId!==drag.id)return;
       const action=drag;drag=null;
       if(control.hasPointerCapture(event.pointerId))control.releasePointerCapture(event.pointerId);
       commit(action.original,action.delta)
      };
      control.onpointercancel=control.onlostpointercapture=()=>{if(drag){drag=null;fit(clip)}};
      entry.append(control);
     }
     bar.append(entry);
    }
    row.append(e('span',name,'note'),bar);
    map.append(row);
   }
  }
  function draw(){
   if(!model)return;
   settings.replaceChildren();lanes.replaceChildren();
   const width=number(model.width,64,3840,2),height=number(model.height,64,3840,2),fps=e('select');
   for(const x of [24,25,30,50,60])fps.add(new Option(String(x),String(x)));
   fps.value=model.fps;
   for(const [control,key] of [[width,'width'],[height,'height'],[fps,'fps']])control.onchange=()=>{
    if(control.checkValidity()&&control.value!==''){model[key]=Number(control.value);changed()}else control.value=model[key]
   };
   settings.append(label('Width',width),label('Height',height),label('Frame rate',fps));
   function lane(track,trackNumber){
    const isAudio=trackNumber>=0,nombre=isAudio?'Audio '+(trackNumber+1):'Picture';
    const block=e('section'),control=e('select'),add=e('button',isAudio?'Add audio clip':'Add picture clip');
    control.setAttribute('aria-label',nombre+' media');
    control.add(new Option('Choose imported media',''));
    const compatible=project.media.filter(r=>r.kinds.some(k=>isAudio?k==='audio':k==='image'||k==='video'));
    for(const r of compatible)control.add(new Option(r.filename.replace(/^[a-f0-9]+-/,''),r.media));
    add.type='button';add.disabled=true;
    control.onchange=()=>{add.disabled=!control.value||track.length>=32};
    add.onclick=()=>{
     const asset=compatible.find(r=>r.media===control.value);
     if(!asset)return;
     const kind=isAudio?'audio':asset.kinds.find(k=>k==='image'||k==='video');
     const clip={kind,media:asset.media,start:Math.max(0,...track.map(c=>c.start+c.length)),trim:0,length:model.fps};
     if(isAudio)clip.volume=1;
     track.push(clip);changed();draw()
    };
    block.append(e('h3',nombre),group(control,add));
    if(isAudio&&!track.length){
     const remove=e('button','Remove empty track');remove.type='button';
     remove.onclick=()=>{model.audio.splice(trackNumber,1);changed();draw()};block.append(remove)
    }
    for(const [index,clip] of track.entries()){
     const title=e('strong',clip.media.replace(/^media\/[^-]+-/,''));title.title=title.textContent;
     const fields=[];
     for(const [key,name,min,max,step] of [['start','Start frame',0,108000,1],
        ['trim','Source trim',0,108000,1],['length','Length',1,108000,1],['volume','Volume',0,4,.05]]){
      if((key==='trim'&&clip.kind==='image')||(key==='volume'&&!isAudio))continue;
      const shortest=Math.max(1,(clip.fade_in||0)+(clip.fade_out||0));
      const input=number(clip[key],key==='length'?shortest:min,max,step);
      input.onchange=()=>{
       if(input.checkValidity()&&input.value!==''){
        clip[key]=Number(input.value);changed();if(key==='length')draw()
       }else input.value=clip[key]
      };
      fields.push(label(name,input));
     }
     if(!isAudio){
      for(const [key,other,name] of [['fade_in','fade_out','Fade in from black (frames)'],
                                      ['fade_out','fade_in','Fade out to black (frames)']]){
       const fade=number(clip[key]??0,0,clip.length-(clip[other]||0),1);
       fade.onchange=()=>{
        if(!fade.checkValidity()||fade.value===''){fade.value=clip[key]??0;return}
        clip[key]=Number(fade.value);changed();draw();
       };
       fields.push(label(name,fade));
      }
     }
     if(clip.kind==='video'){
      const enabled=e('input');enabled.type='checkbox';enabled.setAttribute('role','switch');enabled.checked=clip.source_audio===true;
      const volume=number(clip.source_volume??1,0,4,.01);volume.disabled=!enabled.checked;
      enabled.onchange=()=>{clip.source_audio=enabled.checked;volume.disabled=!enabled.checked;changed()};
      volume.onchange=()=>{
       if(volume.checkValidity()&&volume.value!==''){clip.source_volume=Number(volume.value);changed()}else volume.value=clip.source_volume??1
      };
      fields.push(label('Source audio',enabled),label('Source volume',volume));
     }
     const remove=e('button','Remove clip');remove.type='button';remove.setAttribute('aria-label','Remove '+title.textContent);
     remove.onclick=()=>{track.splice(index,1);changed();draw()};
     block.append(group(title,...fields,remove));
    }
    lanes.append(block)
   }
   lane(model.picture,-1);model.audio.forEach(lane);
   const addTrack=e('button','Add audio track');addTrack.type='button';addTrack.disabled=model.audio.length>=4;
   addTrack.onclick=()=>{if(model.audio.length<4){model.audio.push([]);changed();draw()}};
   lanes.append(addTrack);
   const captionLane=e('section'),addCaption=e('button','Add caption');
   addCaption.type='button';addCaption.disabled=!model.picture.length||(model.captions||[]).length>=32;
   captionLane.append(e('h3','Captions'),e('p','Captions render at the bottom of the exported video. Uses the bundled FFmpeg subtitle renderer.','note'),addCaption);
   addCaption.onclick=()=>{
    if(!Array.isArray(model.captions))model.captions=[];
    const next=Math.max(0,...model.captions.map(c=>c.start+c.length));
    const last=Math.max(0,...model.picture.map(c=>c.start+c.length),...model.audio.flat().map(c=>c.start+c.length));
    if(next>=last){setStatus('Make room on the timeline or move a caption earlier.');return}
    model.captions.push({start:next,length:Math.min(model.fps,last-next),text:''});changed();draw()
   };
   for(const [index,caption] of (model.captions||[]).entries()){
    const text=e('textarea');text.rows=2;text.maxLength=160;text.value=caption.text;
    text.oninput=()=>{caption.text=text.value;changed()};
    const fields=[label('Caption text',text)];
    for(const [key,name,min] of [['start','Caption start frame',0],['length','Caption length',1]]){
     const input=number(caption[key],min,108000);
     input.onchange=()=>{if(input.checkValidity()&&input.value!==''){caption[key]=Number(input.value);changed()}else input.value=caption[key]};
     fields.push(label(name,input));
    }
    const remove=e('button','Remove caption');remove.type='button';
    remove.onclick=()=>{model.captions.splice(index,1);changed();draw()};
    captionLane.append(group(...fields,remove));
   }
   lanes.append(captionLane);drawMap();sync()
  }
  async function refresh(){
   if(!project||busy&&!job)return;
   const ident=project.id;
   const state=await pywebview.api.timeline_status(ident);
   if(!alive()||project.id!==ident)return;
   const before=job;job=state.running;sync();
   if(state.message&&(job||before))setStatus(state.message);
   if(!job&&state.result&&state.result!==latest){
    latest=state.result;const current=await pywebview.api.timeline_open(ident);
    if(alive()&&project.id===ident){project.exports=current.exports;updateExports()}
   }
  }
  try{
   await list();
   if(initialProject){setProject(await pywebview.api.timeline_open(initialProject));projects.value=initialProject;setStatus('Director assembly opened. Edit or export this timeline.')}
   else setStatus('Create or reopen a timeline project.')
  }
  catch(error){setStatus(String(error))}
  timer=setInterval(()=>{if(!alive()){clearInterval(timer);return}refresh().catch(error=>setStatus(String(error)))},850)
 };
})();
