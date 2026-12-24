(() => {
 const e=(tag,text,cls)=>{const node=document.createElement(tag);if(text)node.textContent=text;if(cls)node.className=cls;return node};
 const cache=new Map();
 const pending=[];
 let working=0;
 const url=path=>path.split('/').map(encodeURIComponent).join('/');
 window.studioSplatPreview=address=>{
  const wrapper=e('div',null,'studio-splat-preview');
  const viewer=e('studio-splat-viewer',null,'studio-splat-viewer');
  const status=e('p','Loading Gaussian splat…','note');status.setAttribute('role','status');
  viewer.dataset.src=url(address);
  const tools=e('div',null,'actions splat-view-tools');
  const reset=e('button','Reset view'),flip=e('button','Flip upright');
  reset.type=flip.type='button';
  reset.onclick=()=>viewer.resetView?.();
  flip.onclick=()=>viewer.flipUpright?.();
  tools.append(reset,flip);
  tools.hidden=true;
  wrapper.append(viewer,status,tools);
  viewer.addEventListener('load',()=>{status.hidden=true;tools.hidden=false;wrapper.dispatchEvent(new Event('load'))},{once:true});
  const failed=error=>{tools.hidden=true;console.warn('Gaussian splat preview:',error?.detail||error);status.textContent='Could not display this splat. You can still save the original file.';wrapper.dispatchEvent(new Event('error'))};
  viewer.addEventListener('error',failed,{once:true});
  import('./splat_viewer.js').catch(failed);
  return wrapper;
 };
 function previewTrigger(item,thumbnail,details){
  const button=e('button',null,'studio-output-preview-trigger');button.type='button';
  button.title=item.kind==='3D model'?(item.reference_url?'Open source and 3D model':'Open interactive 3D preview'):'Enlarge '+item.kind.toLowerCase();
  button.setAttribute('aria-label',button.title+' · '+item.name);
  button.setAttribute('aria-haspopup','dialog');
  button.append(thumbnail,details);
  button.onclick=()=>openPreview(item,button);
  return button;
 }
 async function openPreview(item,button){
  const modal=e('dialog',null,'studio-dialog studio-output-preview'),head=e('div',null,'studio-output-preview-header');
  const title=e('h2',item.name),close=e('button','Close'),content=e('div',null,'studio-output-preview-content');
  title.title=title.textContent;close.type='button';close.onclick=()=>modal.close();head.append(title,close);modal.append(head,content);
  modal.setAttribute('aria-label',item.kind+' preview');
  if(item.kind==='Image'){
   const save=e('button','Save image');save.type='button';save.onclick=()=>studioImageExportDialog(item.url,save);
   head.insertBefore(save,close);
  }
  
  modal.onclose=()=>{modal.remove();if(button.isConnected)button.focus({preventScroll:true})};
  document.body.append(modal);modal.showModal();
  const loading=e('p','Loading preview…','note');
  loading.setAttribute('role','status');
  content.append(loading);
  const progress=studioInlineProgress(loading,item.kind+' preview loading');
  progress(true);
  const done=()=>{progress(false);loading.hidden=true};
  try{
   if(item.kind==='Image'){
    const image=e('img');image.alt=item.name;
    image.onerror=()=>content.replaceChildren(e('p','This image could not be opened.','note'));
    image.addEventListener('load',done,{once:true});
    image.src=url(item.url);content.append(image);
   }else if(item.kind==='Gaussian splat'){
    const splat=studioSplatPreview(item.url);
    for(const event of ['load','error'])splat.addEventListener(event,done,{once:true});
    const actions=e('div',null,'actions'),report=e('p',null,'note');
    actions.append(studioSaveButton(url(item.url),item.name,error=>{report.textContent=error}));
    if(item.reference_url)modal.classList.add('studio-output-comparison-preview');
    content.append(item.reference_url?studioModelComparison(item.reference_url,splat,'Gaussian splat'):splat,
      e('p','Drag to rotate freely · Scroll to zoom · Right-drag to pan','note'),actions,report);
   }else if(item.kind==='3D model'){
    let address=url(item.url);
    if(!/\.(glb|gltf)$/i.test(item.name)){
     loading.textContent='Preparing the 3D preview…';
     const result=await pywebview.api.dashboard_open_rig(item.url);
     if(!modal.open)return;
     address=url(result.url);
    }
    let preview;
    if(item.reference_url){
     modal.classList.add('studio-output-comparison-preview');
     preview=studioModelComparison(item.reference_url,address);
    }else{
     preview=studioViewer(address);
     modelPreviewError(preview);
    }
    const model=item.reference_url?preview.querySelector('model-viewer'):preview;
    for(const event of ['load','error'])model.addEventListener(event,done,{once:true});
    content.append(preview,e('p','Drag to rotate · Scroll to zoom · Shift-drag to pan','note'));
    if(/\.glb$/i.test(item.name)){
     const controls=e('div',null,'actions'),readout=e('p',null,'note');
     const colors=e('button','View base color'),inspect=e('button','Inspect textures');
     let temporary;
     const release=()=>{if(temporary){pywebview.api.release_texture_preview(temporary).catch(()=>{});temporary=null}};
     modal.addEventListener('close',release,{once:true});
     colors.onclick=async()=>{
      colors.disabled=true;
      try{
       if(temporary){model.src=address;colors.textContent='View base color';release()}
       else{
        const response=await pywebview.api.model_texture_inspect(item.url,true);
        temporary=response.url;
        if(!modal.open){release();return}
        model.src=url(temporary);colors.textContent='View shaded model';
       }
      }catch(error){readout.textContent=String(error)}finally{colors.disabled=false}
     };
     inspect.onclick=async()=>{
      inspect.disabled=true;
      try{
       const report=await pywebview.api.model_texture_inspect(item.url);
       const sizes=report.base_color_images.map(row=>row.width+' × '+row.height);
       readout.textContent=[...sizes,...report.errors,...report.warnings].join(' · ')||'No embedded color map found.';
      }catch(error){readout.textContent=String(error)}finally{inspect.disabled=false}
     };
     const repair=e('details'),summary=e('summary','Repair textures'),choices=e('div',null,'actions');
     for(const [engine,name] of [['ultratex','Re-texture with UltraTex'],['supratex','Re-texture with SUPRA-Tex']]){
      const run=e('button',name);
      run.onclick=async()=>{run.disabled=true;try{
       readout.textContent=await pywebview.api.repair_model_textures(item.url,engine,{
        ...window.studioSupraTexSettings?.(),texture_front:Number(localStorage.studioTextureFront||0)});
      }catch(error){readout.textContent=String(error)}finally{run.disabled=false}};
      choices.append(run);
     }
     repair.append(summary,choices);controls.append(colors,inspect,repair);
     content.append(controls,readout);
    }
   }else{
    const player=e(item.kind==='Video'?'video':'audio');player.controls=true;player.preload='metadata';
    player.addEventListener('loadedmetadata',done,{once:true});
    player.src=url(item.url);
    player.onerror=()=>content.replaceChildren(e('p','This file could not be played in the preview.','note'));
    content.append(player);
   }
   if(item.mesh_variants?.length)content.append(studioMeshVariants(item.mesh_variants));
  }catch(error){if(modal.open)content.replaceChildren(e('p',String(error),'note'))}
 }
 function modelPreviewError(view){
  view.addEventListener('error',()=>view.replaceWith(e('p','This model could not be displayed. Try opening it in 3D Viewer & Repair.','model-comparison-error note')),{once:true});
 }
 window.studioModelComparison=(referenceUrl,modelUrl,modelLabel='3D model')=>{
  const layout=e('section',null,'model-comparison');layout.setAttribute('aria-label','Source image and 3D model comparison');
  const image=e('img');image.alt='Source image used to generate this model';
  image.onerror=()=>image.replaceWith(e('p','The saved source image could not be opened.','model-comparison-error note'));
  image.src=referenceUrl;
  const view=typeof modelUrl==='string'?studioViewer(modelUrl):modelUrl;
  if(typeof modelUrl==='string')modelPreviewError(view);
  for(const [label,content] of [['Source image',image],[modelLabel,view]]){
   const panel=e('figure');panel.append(e('figcaption',label),content);layout.append(panel);
  }
  return layout;
 };
 window.studioRecentComparison=()=>{
  const panel=e('section',null,'recent-comparison'),header=e('div',null,'recent-comparison-header');
  const title=e('h3','Compare with source'),close=e('button','Close comparison'),content=e('div');
  panel.hidden=true;panel.setAttribute('aria-label','Compare saved 3D output');
  close.type='button';header.append(title,close);panel.append(header,content);
  let trigger=null,activeUrl=null;
  function clear(){
   panel.hidden=true;content.replaceChildren();
   if(trigger?.isConnected){trigger.setAttribute('aria-expanded','false');trigger.focus({preventScroll:true})}
   trigger=null;activeUrl=null;
  }
  close.onclick=clear;
  panel.addEventListener('keydown',event=>{if(event.key==='Escape'){event.stopPropagation();clear()}});
  return {panel,clear,isOpen:item=>activeUrl===item.url,open(item,button){
   if(activeUrl===item.url){trigger=button;clear();return}
   trigger?.setAttribute('aria-expanded','false');trigger=button;activeUrl=item.url;button.setAttribute('aria-expanded','true');
   title.textContent=item.name;title.title=item.name;
   content.replaceChildren(studioModelComparison(item.reference_url,url(item.url)));panel.hidden=false;
   panel.scrollIntoView({block:'nearest'});close.focus({preventScroll:true});
  }};
 };
 window.studioOutputCard=(item,comparison,showSend=true)=>{
  const card=e('article',null,'studio-output-card'),actions=e('div',null,'studio-output-actions');
  const title=e('strong',item.name,'studio-output-name'),note=e('small',null,'note');title.title=item.name;note.hidden=true;
  const facts=[item.kind,item.generator_model?'Generated by '+item.generator_model:'',Number.isInteger(item.triangles)?item.triangles.toLocaleString()+' triangles':'',item.updated?new Date(item.updated*1000).toLocaleDateString():''].filter(Boolean);
  const details=e('div',null,'studio-output-details');details.append(title,e('small',facts.join(' · '),'note'));
  const thumb=studioThumbnail(item),hasSource=['3D model','Gaussian splat'].includes(item.kind)&&!!item.reference_url;
  let preview=thumb;
  if(hasSource){
   const pair=e('span',null,'studio-output-pair'),source=e('span',null,'asset-thumb'),image=e('img');
   image.src=item.reference_url;image.alt='Source image';image.loading='lazy';source.append(image);
   for(const [name,thumbnail] of [['Source',source],[item.kind,thumb]]){
    const part=e('span',null,'studio-output-pair-item');part.append(thumbnail,e('span',name,'studio-output-pair-caption'));pair.append(part);
   }
   preview=pair;
  }
  card.append(previewTrigger(item,preview,details));
  const format=item.kind==='3D model'?modelFormatSelect(null,true):item.kind==='Image'?studioImageFormatSelect():null;
  const save=studioSaveButton(url(item.url),item.name,error=>{note.hidden=false;note.textContent=error},null,format);
  if(format){
   const group=e('div',null,'studio-output-save');
   group.append(save,format);actions.append(group);
  }else actions.append(save);
  if(hasSource&&/\.glb$/i.test(item.name)&&comparison){
   const compare=e('button','Compare with source','studio-output-compare');compare.type='button';compare.setAttribute('aria-expanded',String(comparison.isOpen(item)));
   compare.onclick=()=>comparison.open(item,compare);actions.append(compare);
  }
  if(item.kind==='3D model'&&/\.glb$/i.test(item.name)){
   actions.append(studioModelEditButton(null,item.url));
   if(!['Flat 3D Cutout','Layered Color Print'].includes(item.generator_model)){const matte=e('button','Save matte color copy');matte.onclick=async()=>{matte.disabled=true;note.hidden=false;try{note.textContent='Saved '+await pywebview.api.model_matte_copy(item.url)}catch(error){note.textContent=String(error)}finally{matte.disabled=false}};actions.append(matte)}
   if(['Flat 3D Cutout','Layered Color Print'].includes(item.generator_model)){const exportPrint=e('button','Export print…');exportPrint.onclick=async()=>{try{const mode=await pywebview.api.print_select_output(item.url);localStorage.studio3DMode=mode;window.studioNavigate('three')}catch(error){note.hidden=false;note.textContent=String(error)}};actions.append(exportPrint)}
   // Refinement actions are consolidated in the 3D editing tab.
  }
  if(showSend)actions.append(studioSendActions(item));
  card.append(actions,note);
  if(item.mesh_variants?.length)card.append(studioMeshVariants(item.mesh_variants,note));
  return {card,actions};
 };
 window.studioMeshVariants=(items,report=e('p',null,'note'))=>{
  const variants=e('details',null,'studio-mesh-variants');
  const title=items.some(row=>row.kind==='Gaussian splat')?'Other outputs':'Other meshes';
  const list=e('div',null,'studio-mesh-variant-list');
  variants.append(e('summary',title+' ('+items.length+')'),list);
  let loaded=false;
  variants.addEventListener('toggle',()=>{
   if(!variants.open||loaded)return;
   loaded=true;
   for(const item of items){
    const tile=e('div',null,'studio-mesh-variant-tile');
    const view=e('button',null,'studio-mesh-variant-preview');
    view.type='button';view.title=item.name;
    view.setAttribute('aria-label','Open '+item.kind.toLowerCase()+' preview · '+item.name);
    view.setAttribute('aria-haspopup','dialog');
    view.append(studioThumbnail(item),e('span',item.download_name||item.name));
    view.onclick=()=>openPreview(item,view);
    const save=studioSaveButton(url(item.url),item.name,error=>{report.hidden=false;report.textContent=error});
    tile.append(view,save,studioSendActions(item));list.append(tile);
   }
  });
  if(!report.isConnected)variants.append(report);
  return variants;
 };
 window.studioShowRelatedMeshes=async (host,address)=>{
  if(!address||!host.isConnected)return;
  try{
   const key=decodeURIComponent(address);
   const outputs=await pywebview.api.dashboard_outputs('3D model');
   if(!host.isConnected||host.dataset.relatedMesh!==address)return;
   const group=outputs.find(row=>row.url===key||row.mesh_variants?.some(item=>item.url===key));
   if(!group?.mesh_variants?.length)return;
   const other=[group,...group.mesh_variants].filter(row=>row.url!==key);
   host.append(studioMeshVariants(other));
  }catch(error){console.warn('Could not load related 3D outputs',error)}
 };
 window.studioImageFormatSelect=()=>{
  const format=e('select');format.dataset.imageFormat='true';format.setAttribute('aria-label','Image export format');
  for(const [value,label] of [['png','PNG'],['jpg','JPEG'],['webp','WebP']]){
   const option=e('option',label);option.value=value;format.append(option);
  }
  format.value='png';format.title='PNG and WebP preserve transparency. JPEG uses a white background.';
  return format;
 };
 window.studioImageExportDialog=(address,trigger)=>{
  const dialog=e('dialog',null,'studio-dialog studio-image-export-dialog'),heading=e('h2','Save image as');
  const format=studioImageFormatSelect(),note=e('p','PNG preserves image quality and transparency.','note');
  const actions=e('div',null,'actions'),cancel=e('button','Cancel'),save=e('button','Save image','primary'),report=e('p',null,'note');
  dialog.setAttribute('aria-label','Choose image format');report.setAttribute('role','status');
  for(const button of [save,cancel])button.type='button';
  format.onchange=()=>{note.textContent=format.value==='jpg'?'JPEG is compressed. Transparent areas become white.':format.value==='webp'?'Lossless WebP preserves transparency.':'PNG preserves image quality and transparency.'};
  cancel.onclick=()=>dialog.close();
  save.onclick=async()=>{
   save.disabled=cancel.disabled=format.disabled=true;
   report.textContent='Choosing a destination...';
   try{
    const path=await pywebview.api.save_generated_image(url(address),format.value);
    if(!path){report.textContent='Save canceled.';return}
    dialog.close();
   }catch(error){report.textContent=String(error)}
   finally{save.disabled=cancel.disabled=format.disabled=false}
  };
  dialog.addEventListener('cancel',event=>{if(save.disabled)event.preventDefault()});
  dialog.addEventListener('click',event=>{if(event.target===dialog&&!save.disabled){const r=dialog.getBoundingClientRect();if(event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom)dialog.close()}});
  dialog.onclose=()=>{dialog.remove();if(trigger?.isConnected)trigger.focus({preventScroll:true})};
  actions.append(cancel,save);dialog.append(heading,format,note,actions,report);document.body.append(dialog);dialog.showModal();format.focus();
  };
 window.studioSaveButton=(address,name,report,icon=null,format=null)=>{
  const button=e('button',icon?null:'Save','studio-save-asset');
  button.type='button';button.title='Save '+name;button.setAttribute('aria-label',button.title);
  if(icon)button.append(icon);
  button.onclick=async()=>{
   button.disabled=true;
   if(format)format.disabled=true;
   try{
    const path=format?(format.dataset.imageFormat?await pywebview.api.save_generated_image(address,format.value):await pywebview.api.save_generated_model(address,format.value)):
     await pywebview.api.save_generated_asset(address);
    if(!path)return;
    button.title='Saved to '+path;
    if(!icon){button.textContent='Saved';setTimeout(()=>{button.textContent='Save'},1400)}
   }catch(error){report(String(error))}
   finally{
    button.disabled=false;
    if(format)format.disabled=false;
   }
  };
  return button;
 };
 const sendLabels={
  'use-front-reference':'3D Studio',
  'open-editable-model':'3D Editing & Post-processing',
  'prepare-geometry':'Rigging & Animation',
  'prepare-viewer':'3D Viewer / Export',
  'open-single-clip':'AI Video Editor'
 };
 window.studioSendActions=(item,inline=false)=>{
  const host=e(inline?'div':'details',null,'studio-send-menu');
  const bar=e('div',null,'actions studio-send'),status=e('span',null,'note');
  if(!inline)host.append(e('summary','Send to Studio'));
  else bar.append(e('span','Send to Studio','note'));
  status.setAttribute('role','status');host.append(bar,status);host.hidden=true;
  if(!['Image','3D model','Video'].includes(item.kind)||!window.pywebview?.api?.asset_handoff_describe)return host;
  Promise.resolve().then(()=>pywebview.api.asset_handoff_describe(item.url)).then(ref=>{
   const entries=Array.isArray(ref?.targets)?ref.targets.filter(row=>Object.hasOwn(sendLabels,row.action)):[];
   if(!entries.length)return;
   for(const entry of entries){
    const button=e('button',sendLabels[entry.action]);button.type='button';button.dataset.studioHandoff='true';
    bar.append(button);
    button.onclick=async()=>{
     for(const option of bar.querySelectorAll('button'))option.disabled=true;
     status.textContent='Opening in '+sendLabels[entry.action]+'.';
     try{
      const result=await pywebview.api.asset_handoff_send(ref,entry.workspace,entry.action);
      if(result.workspace==='three'){window.studioSetMeshReference(result.state);localStorage.studio3DMode='three'}
      window.studioNavigate(result.workspace);
      if(!inline)host.open=false;
      status.textContent='';
     }catch(error){status.textContent=String(error)}
     finally{for(const option of bar.querySelectorAll('button'))option.disabled=false}
    };
   }
   host.hidden=false;
  }).catch(()=>{}); // Not a generated output, or it was removed: do not offer unusable actions.
  return host;
 };
 function canvas(){const result=e('canvas');result.width=320;result.height=180;return result}
 function mediaEvent(node,event,ms=6500){
  return new Promise((resolve,reject)=>{
   const finish=(error)=>{clearTimeout(timer);node.removeEventListener(event,ready);node.removeEventListener('error',failed);error?reject(error):resolve()};
   const ready=()=>finish();const failed=()=>finish(Error('Preview unavailable'));
   const timer=setTimeout(failed,ms);node.addEventListener(event,ready,{once:true});node.addEventListener('error',failed,{once:true});
  });
 }
 async function thumbnail(item,host){
  const source=url(item.url),surface=canvas(),ctx=surface.getContext('2d');
  ctx.fillStyle='#18202b';ctx.fillRect(0,0,320,180);
  if(item.kind==='Video'){
   const video=e('video');video.muted=true;video.preload='auto';
   try{const ready=mediaEvent(video,'loadeddata');video.src=source;await ready;const factor=Math.min(320/video.videoWidth,180/video.videoHeight),w=video.videoWidth*factor,h=video.videoHeight*factor;ctx.drawImage(video,(320-w)/2,(180-h)/2,w,h)}
   finally{video.removeAttribute('src');video.load()}
  }else if(item.kind==='Audio'){
   if(item.size>30_000_000)throw Error('Audio too large for an inline waveform');
   const audio=new AudioContext();
   try{
    const response=await fetch(source,{signal:AbortSignal.timeout(6500)});if(!response.ok)throw Error('Audio unavailable');
    const decoded=await audio.decodeAudioData(await response.arrayBuffer()),values=decoded.getChannelData(0),chunk=Math.max(1,Math.floor(values.length/320));
    ctx.strokeStyle='#a891ff';ctx.beginPath();
    for(let x=0;x<320;x++){let peak=0;for(let i=x*chunk;i<Math.min(values.length,(x+1)*chunk);i+=Math.max(1,Math.floor(chunk/120)))peak=Math.max(peak,Math.abs(values[i]));ctx.moveTo(x,90-peak*75);ctx.lineTo(x,90+peak*75)}ctx.stroke();
   }finally{await audio.close()}
  }else if(item.kind==='Gaussian splat'&&item.size<12_000_000){
   await import('./splat_viewer.js');
   const splat=e('studio-splat-viewer',null,'studio-splat-thumbnail');
   splat.dataset.src=source;
   const ready=mediaEvent(splat,'load',15000);host.append(splat);
   try{await ready;await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));return splat.capturePreview()}
   finally{splat.remove()}
  }else if(item.kind==='3D model'&&/\.glb$/i.test(item.name)&&item.size<60_000_000){
   const model=studioViewer(source,false);model.className='thumbnail-model';model.loading='eager';model.setAttribute('camera-orbit','35deg 72deg 115%');model.setAttribute('field-of-view','auto');
   const ready=mediaEvent(model,'load',10000);host.append(model);
   try{await ready;await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));return model.toDataURL('image/png')}
   finally{model.remove()}
  }else throw Error('Preview unavailable');
  return surface.toDataURL('image/png');
 }
 function drain(){
  if(working>=2||!pending.length)return;
  const {item,host}=pending.shift();if(!host.isConnected){drain();return}
  working++;
  (async()=>{
   try{
    const key=item.url+'@'+item.updated;let data=cache.get(key);
    if(!data){data=await thumbnail(item,host);if(cache.size>=28)cache.delete(cache.keys().next().value);cache.set(key,data)}
    if(host.isConnected){const image=e('img');image.src=data;image.alt='';host.replaceChildren(image)}
   }catch{}finally{working--;drain()}
  })();
 }
 const visible=new IntersectionObserver(entries=>{
  for(const entry of entries)if(entry.isIntersecting){visible.unobserve(entry.target);pending.push({item:entry.target.studioAsset,host:entry.target});drain()}
 },{rootMargin:'100px'});
 window.studioThumbnail=item=>{
  const host=e('div',null,'asset-thumb');host.studioAsset=item;
  if(item.kind==='Image'){const image=e('img');image.src=url(item.url);image.alt='';image.loading='lazy';host.append(image)}
  else{host.append(e('span',item.kind,'note'));visible.observe(host)}
  return host;
 };
})();

window.studioFilterRecent=rows=>{
 let hidden=[];
 try{hidden=JSON.parse(localStorage.studioHiddenMeshes||'[]')}catch{}
 const ids=new Set(Array.isArray(hidden)?hidden:[]),before=Number(localStorage.studioMeshHistoryBefore||0);
 return rows.filter(row=>row.kind!=='3D model'||!ids.has(row.url)&&row.updated>before);
};
window.studioHideRecentMeshes=(urls,all=false)=>{
 if(all){localStorage.studioMeshHistoryBefore=String(Date.now()/1000);delete localStorage.studioHiddenMeshes;return}
 let hidden=[];
 try{hidden=JSON.parse(localStorage.studioHiddenMeshes||'[]')}catch{}
 localStorage.studioHiddenMeshes=JSON.stringify([...new Set([...(Array.isArray(hidden)?hidden:[]),...urls])]);
};

window.studioRecentScroller=(grid,render,emptyMessage)=>{
 grid.classList.add('recent-output-scroll');
 grid.tabIndex=0;grid.setAttribute('aria-label','Recent outputs');
 let rows=[],shown=0;
 function more(){
  const end=Math.min(shown+9,rows.length),batch=document.createDocumentFragment();
  while(shown<end)batch.append(render(rows[shown++]));
  grid.append(batch);
 }
 function fill(){
  if(grid.clientHeight&&grid.scrollHeight-grid.scrollTop-grid.clientHeight<100&&shown<rows.length){
   more();if(grid.scrollHeight<=grid.clientHeight)requestAnimationFrame(fill);
  }
 }
 grid.addEventListener('scroll',fill,{passive:true});
 new ResizeObserver(()=>requestAnimationFrame(fill)).observe(grid);
 return next=>{
  const top=grid.scrollTop,previous=shown;
  rows=next;shown=0;grid.replaceChildren();more();
  while(shown<Math.min(previous,rows.length))more();
  grid.scrollTop=top;
  if(!rows.length){const note=document.createElement('p');note.className='note';note.textContent=emptyMessage;grid.append(note)}
  requestAnimationFrame(fill);
 };
};

window.studioMountRecentOutputs=(host,kind)=>{
 const e=(tag,text,cls)=>{const node=document.createElement(tag);if(text)node.textContent=text;if(cls)node.className=cls;return node};
 const panel=e('details',null,'card output-history recent-output-panel'),grid=e('div',null,'recent-output-grid');
 const comparison=studioRecentComparison();panel.open=true;panel.append(e('summary','Recent outputs'),comparison.panel,grid);host.append(panel);
 const fill=studioRecentScroller(grid,item=>studioOutputCard(item,comparison).card,'No recent files.');
 const refresh=async()=>{
  try{const rows=await pywebview.api.dashboard_outputs(kind);if(panel.isConnected)fill(studioFilterRecent(rows))}
  catch{if(panel.isConnected)grid.textContent='Recent outputs are unavailable.'}
 };
 function afterTask(){
  if(!panel.isConnected){document.removeEventListener('taskfinished',afterTask);return}
  refresh();setTimeout(()=>{if(panel.isConnected)refresh()},12500);
 }
 function onRecentChanged(){
  if(panel.isConnected)refresh();else document.removeEventListener('studiorecentchanged',onRecentChanged);
 }
 document.addEventListener('studiorecentchanged',onRecentChanged);
 document.addEventListener('taskfinished',afterTask);refresh();
};


