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
  const tasks=button('View Tasks',()=>window.studioNavigate('tasks'));
  const choose=button('',()=>load());
  choose.className='image-edit-dropzone';
  choose.setAttribute('aria-label','Choose image');
  const icon=make('span','⇧','image-edit-drop-icon'),dropTitle=make('strong'),dropHint=make('span',null,'image-edit-drop-hint');
  icon.setAttribute('aria-hidden','true');
  choose.append(icon,dropTitle,dropHint);
  const clear=button('Clear image',()=>{selected=null;remember(null);render()});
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
  page.append(panel);
  function syncControls(){
   clear.disabled=!selected||loading;upscale.disabled=background.disabled=backgroundCPU.disabled=!selected||loading;choose.disabled=loading;
   choose.classList.toggle('has-image',!!selected);
   choose.setAttribute('aria-busy',String(loading));
   choose.setAttribute('aria-label',selected?'Replace image':'Choose image');
   dropTitle.textContent=loading?'Loading…':selected?'Drop a new image to replace':'Drag and drop an image here';
   dropHint.textContent=loading?'Please wait': 'or click to browse · Up to 30 MB';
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
   }else{const img=make('img');img.src=selected.url;img.alt=selected.name;img.style.maxWidth='100%';img.style.maxHeight='65vh';img.style.objectFit='contain';workspace.append(img);}
  }
  async function load(file){
   if(loading)return;
   loading=true;dragState(false);syncControls();
   if(file)note.textContent='Loading '+file.name+'…';
   try{
    if(file?.size>30e6)throw new Error('Choose an image smaller than 30 MB.');
    const args=file?[file.name,await new Promise((resolve,reject)=>{
     const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=reader.onabort=()=>reject(new Error('Could not read this image.'));reader.readAsDataURL(file)
    })]:[];
    const next=await pywebview.api.image_edit_reference(...args);
    if(next&&panel.isConnected){selected=next;remember(next);loading=false;render()}
   }catch(error){note.textContent=error.message||String(error)}
   finally{loading=false;syncControls()}
  }
  async function runBackground(action){
   if(!selected||loading)return;
   loading=true;syncControls();
   try{note.textContent=await pywebview.api.chat_image_action({data:selected.url},action,{},'image-studio',null);}
   catch(error){note.textContent=error.message||String(error)}
   finally{loading=false;syncControls()}
  }
  async function runUpscale(){
   if(!selected||loading)return;
   const model='media-real-esrgan';
   loading=true;syncControls();
   try{
    const [fields,models]=await Promise.all([pywebview.api.template_fields(model),pywebview.api.template_models()]);
    if(!models.some(item=>(item.id===model||item.legacy_id===model)&&item.installed))
     throw new Error('Install Real-ESRGAN x4 in Manage Models, then try again.');
    const field=fields.find(x=>x.kind==='image');
    if(!field)throw new Error('The Real-ESRGAN workflow could not load its image input.');
    await pywebview.api.template_drop(model,field.id,selected.name,selected.url);
    note.textContent=await pywebview.api.template_start(model,'',{});
   }catch(error){note.textContent=error.message||String(error)}
   finally{loading=false;syncControls()}
  }
  render();
 };
})();
