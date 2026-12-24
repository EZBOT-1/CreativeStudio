/* Image Studio uses the same validated edit actions and ComfyUI workflows as Chat and Media Tools. */
(() => {
 const make=(tag,label,cls)=>{const el=document.createElement(tag);if(label)el.textContent=label;if(cls)el.className=cls;return el};
 const button=(label,action)=>{const el=make('button',label);el.type='button';el.onclick=action;return el};
 const hasFiles=transfer=>!!transfer&&(Array.from(transfer.types||[]).includes('Files')||transfer.files?.length>0);
 let selectedReference=null;const editorByMode=new Map();
 const remember=next=>{if(selectedReference!==next){selectedReference=next;editorByMode.clear()}};
 window.mountStudioImageEditing=(page,reference=null,mode='editing')=>{
  const panel=make('section',null,'card image-studio-editing');
  const tools=make('div',null,'actions'),workspace=make('div'),note=make('p','','note');
  note.setAttribute('role','status');
  if(reference?.url?.startsWith('data:image/png;base64,'))remember(reference);
  let selected=selectedReference,loading=false;
  let backgroundResult=null,backgroundJob=null;
  const tasks=button('View Tasks',()=>window.studioNavigate('tasks'));
  const choose=button('',()=>load());
  choose.className='image-edit-dropzone';choose.dataset.imageLibrary='true';
  choose.setAttribute('aria-label','Choose image');
  const icon=make('span','⇧','image-edit-drop-icon'),dropTitle=make('strong'),dropHint=make('span',null,'image-edit-drop-hint');
  icon.setAttribute('aria-hidden','true');
  choose.append(icon,dropTitle,dropHint);
  const clear=button('Clear image',()=>{selected=null;backgroundResult=null;backgroundJob=null;remember(null);render()});
  const upscale=button('Upscale 4x',runUpscale);
  const manage=button('Manage image models',()=>window.studioNavigate('models'));
  const background=button('Remove background (AI)',()=>runBackground('background')),backgroundCPU=button('Remove background (CPU)',()=>runBackground('background-cpu'));
  tools.append(clear);if(mode==='upscale')tools.append(upscale);if(mode==='background')tools.append(background,backgroundCPU);tools.append(tasks,manage);
  const info={editing:['Image Editing','Describe edits, select an area, resize or work with image layers.'],upscale:['Image Upscaling','Use the Real-ESRGAN x4 workflow to reconstruct detail.'],background:['Background Remover','Use the existing local AI remover, or CPU flat-background cutout for simple backgrounds.'],brush:['Brush','Paint a mask, edit or remove the selected area, or save markup.']};
  panel.append(make('h2',info[mode][0]),make('p',info[mode][1]+' The original file stays unchanged.'),choose,tools,note,workspace);
  if(mode==='editing')panel.append(window.mountStudioImageLayers({selectedBase:()=>selected}));
  function dragState(active){
   panel.classList.toggle('image-edit-dropping',active);
   choose.classList.toggle('dragging',active);
  }
  panel.ondragenter=panel.ondragover=event=>{
   if(!hasFiles(event.dataTransfer))return;
   event.preventDefault();event.stopPropagation();
   event.dataTransfer.dropEffect=loading?'none':'copy';
   dragState(!loading);
  };
  panel.ondragleave=event=>{
   if(!event.relatedTarget||!panel.contains(event.relatedTarget))dragState(false);
  };
  panel.ondrop=event=>{
   if(!hasFiles(event.dataTransfer))return;
   event.preventDefault();event.stopPropagation();dragState(false);
   if(loading){note.textContent='Please wait for the current operation to finish.';return}
   const files=Array.from(event.dataTransfer.files||[]);
   if(files.length!==1){note.textContent='Drop one image at a time.';return}
   void load(files[0]);
  };
  choose.ondrop=panel.ondrop;
  page.append(panel);
  function syncControls(){
   clear.disabled=!selected||loading;upscale.disabled=background.disabled=backgroundCPU.disabled=!selected||loading;choose.disabled=loading;
   choose.classList.toggle('has-image',!!selected);
   choose.setAttribute('aria-busy',String(loading));
   choose.setAttribute('aria-label',selected?'Replace image':'Choose image');
   dropTitle.textContent=loading?'Loading…':selected?'Drop a new image to replace':'Drag and drop an image here';
   dropHint.textContent=loading?'Please wait': 'or click to browse · Up to 100 MB';
  }
  function render(){
   syncControls();
   workspace.replaceChildren();
   if(!selected){note.textContent='Your image stays on this computer.';return}
   note.textContent=selected.name;
   if(mode==='editing'||mode==='brush'){
    if(!editorByMode.has(mode))editorByMode.set(mode,window.studioChatImageEditor({
      url:selected.url,name:selected.name,source:{data:selected.url},kind:'image-studio',conversation:null,workspaceMode:mode
    }));
    workspace.append(editorByMode.get(mode));
   }else if(['background','upscale'].includes(mode)){
    const pair=make('div',null,'studio-background-comparison');
    const original=make('section',null,'studio-background-pane'),result=make('section',null,'studio-background-pane');
    const img=make('img');img.src=selected.url;img.alt='Original image';
    original.append(make('h3','Original'),img);result.append(make('h3',mode==='background'?'Background removed':'Upscaled image'));
    if(backgroundResult){
     const output=make('img');output.src=backgroundResult.url.split('/').map(encodeURIComponent).join('/');output.alt=mode==='background'?'Image with background removed':'Upscaled image';
     output.className='studio-background-transparent';result.append(output);
     const controls=make('div',null,'studio-output-save'),format=studioImageFormatSelect(),report=make('span',null,'note');
     report.setAttribute('role','status');
     controls.append(studioSaveButton(output.getAttribute('src'),backgroundResult.name,error=>{report.textContent=error},null,format),format);
     result.append(controls,report);
    }else if(backgroundJob){
     const label=make('p',backgroundJob.message||'Removing background...','note');label.setAttribute('role','status');
     if(['queued','running','starting'].includes(backgroundJob.status)){
      const progress=make('progress');progress.max=100;progress.setAttribute('aria-label','Image processing progress');
      if(typeof backgroundJob.percent==='number')progress.value=Math.max(0,Math.min(100,backgroundJob.percent));
      result.append(progress);
     }
     result.append(label);
    }else result.append(make('p',mode==='background'?'Your background-free image will appear here.':'Your upscaled image will appear here.','note'));
    pair.append(original,result);workspace.append(pair);
   }else{const img=make('img');img.src=selected.url;img.alt=selected.name;img.style.maxWidth='100%';img.style.maxHeight='65vh';img.style.objectFit='contain';workspace.append(img);}
  }
  async function load(file){
   if(loading)return;
   loading=true;dragState(false);syncControls();
   if(file)note.textContent='Loading '+file.name+'…';
   try{
    if(file?.size>100e6)throw new Error('Choose an image smaller than 100 MB.');
    const args=file?[file.name,await new Promise((resolve,reject)=>{
     const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=reader.onabort=()=>reject(new Error('Could not read this image.'));reader.readAsDataURL(file)
    })]:[];
    const next=await pywebview.api.image_edit_reference(...args);
    if(next&&panel.isConnected){selected=next;backgroundResult=null;backgroundJob=null;remember(next);loading=false;render()}
   }catch(error){note.textContent=error.message||String(error)}
   finally{loading=false;syncControls()}
  }
  async function runBackground(action){
   if(!selected||loading)return;
   loading=true;backgroundResult=null;backgroundJob={status:'starting',message:'Preparing background removal...'};render();
   try{
    const response=await pywebview.api.chat_image_action({data:selected.url},action,{return_background_job:true},'image-studio',null);
    await watchResult(response);
   }catch(error){backgroundJob={status:'failed',message:error.message||String(error)}}
   finally{loading=false;if(panel.isConnected){render();if(backgroundResult){note.textContent='Background removed. Your original image is unchanged.';document.dispatchEvent(new Event('studiorecentchanged'))}}}
  }
  async function watchResult(response){
   if(!response?.job_id)throw new Error(typeof response==='string'?response:'Image processing did not start.');
   for(;;){
    if(!panel.isConnected)return;
    const state=await pywebview.api.background_removal_job(response.job_id);
    if(!panel.isConnected)return;
    const changed=JSON.stringify(state)!==JSON.stringify(backgroundJob);
    backgroundJob=state;
    if(state.status==='finished'&&state.result){backgroundResult=state.result;return}
    if(!['queued','running'].includes(state.status)){if(state.status==='finished')throw new Error('Processing finished without a saved image.');return}
    if(changed)render();
    await new Promise(resolve=>setTimeout(resolve,850));
   }
  }
  async function runUpscale(){
   if(!selected||loading)return;
   const model='media-real-esrgan';
   loading=true;backgroundResult=null;backgroundJob={status:'starting',message:'Preparing upscaler...'};render();
   try{
    const [fields,models]=await Promise.all([pywebview.api.template_fields(model),pywebview.api.template_models()]);
    if(!models.some(item=>(item.id===model||item.legacy_id===model)&&item.installed))
     throw new Error('Install Real-ESRGAN x4 in Manage Models, then try again.');
    const field=fields.find(x=>x.kind==='image');
    if(!field)throw new Error('The Real-ESRGAN workflow could not load its image input.');
    await pywebview.api.template_drop(model,field.id,selected.name,selected.url);
    await watchResult(await pywebview.api.image_upscale_start());
   }catch(error){backgroundJob={status:'failed',message:error.message||String(error)}}
   finally{loading=false;if(panel.isConnected){render();if(backgroundResult){note.textContent='Upscaling finished. Your original image is unchanged.';document.dispatchEvent(new Event('studiorecentchanged'))}}}
  }
  render();
 };
})();
