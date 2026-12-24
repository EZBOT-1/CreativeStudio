/* Sheet uploads stay local. Explicit layouts handle ambiguous contact sheets. */
window.multiImageBar=function(upload,receive){
 const box=document.createElement('div'),note=document.createElement('p'),layout=document.createElement('select'),button=document.createElement('button'),files=document.createElement('input');box.className='post-subsection';note.textContent='Drag an image with all angles, or multiple images from each angle. Check the previews before generating. Sheet order: front, left, back, right (read across, then down).';note.className='note';layout.setAttribute('aria-label','View sheet layout');for(const [value,text]of [['auto','Detect view sheet automatically'],['row','Four columns'],['grid','2 × 2 grid'],['column','Four rows'],['single','Separate images / one view']]){const o=document.createElement('option');o.value=value;o.textContent=text;layout.append(o)}button.textContent='Choose view sheet or multiple images';files.type='file';files.accept='image/*,.heic,.heif,.avif,.tif,.tiff';files.multiple=true;files.hidden=true;button.type='button';button.dataset.imageLibrary='true';button.dataset.imageLibraryMultiple='true';button.onclick=()=>files.click();box.append(note,layout,button,files);
 const read=f=>new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=()=>reject(Error('Could not read image'));r.readAsDataURL(f)});
 const accept=async input=>{try{const batch=Array.from(input);if(batch.length>4)throw Error('Choose up to four angle images.');const used=new Set();for(let i=0;i<batch.length;i++){const f=batch[i];if(f.size>100e6)throw Error('Choose images under 100 MB each.');const match=f.name.toLowerCase().match(/(?:^|[\s_.-])(front|left|back|right)(?=[\s_.-]|$)/);const view=batch.length===1?'front':match?.[1]||['front','left','back','right'][i];if(used.has(view))throw Error('Duplicate '+view+' angle. Assign files using the labeled boxes.');used.add(view);receive(await upload(view,f.name,await read(f),batch.length===1?layout.value:'single'),view)}note.textContent='Views added. Check angle labels and replace any incorrect angle in its box.'}catch(err){note.textContent=String(err)}};files.onchange=()=>{accept(files.files);files.value=''};box.ondragover=ev=>ev.preventDefault();box.ondrop=ev=>{ev.preventDefault();ev.stopPropagation();accept(ev.dataTransfer.files)};button.ondrop=box.ondrop;return {element:box,layout:()=>layout.value,accept};
};
window.imageViews=(()=>{
 const saved=new Map();
 window.studioSetMeshReference=result=>{saved.clear();if(result)saved.set('front',result)};
 window.studioSetMeshReferenceSlot=(view,result)=>{if(['front','left','back','right'].includes(view)&&result?.url)saved.set(view,result)};
 return function(expanded=false,singleView=false){
  const create=(tag,text)=>{const element=document.createElement(tag);if(text)element.textContent=text;return element};
  const wrap=create('div'),front=create('div'),extras=create('details'),grid=create('div'),status=create('p');
  front.className='three-reference';extras.className='three-angles';grid.className='views-grid';status.className='note';status.setAttribute('role','status');
  const summary=create('summary','Add more angles'),requirements=create('p');
  requirements.className='note';
  const slots=new Map();
  let schema;
  let schemaRequest=0;
  function accept(result,view){
   if(!result)return;
   status.textContent='';
   if(result.views){
    saved.clear();
    for(const [angle,item] of Object.entries(result.views))saved.set(angle,item);
    extras.open=true;
    paint(schema);
    status.textContent='Four angles detected. Check the labels before generating.';
    return;
   }
   saved.set(view,result);
   slots.get(view)?.(result);
   if(view!=='front')extras.open=true;
   changed();
  }
  wrap.hasReference=()=>saved.has('front');
  const changed=()=>wrap.dispatchEvent(new Event('studio-reference-change'));
  const bar=multiImageBar((view,name,data,layout)=>pywebview.api.drop_mesh_image(name,data,view,layout),accept);
  extras.append(summary,requirements,bar.element,grid);
  wrap.append(front,extras,status);

  function paint(next){
   schema=next;
   changed();
   front.replaceChildren();grid.replaceChildren();slots.clear();
   extras.hidden=!schema.multiview;
   if(schema.multiview){
    requirements.textContent=schema.minimum_views===4?'This model needs front, left, back, and right images.':'This model needs a front image. In Multiview mode, add at least one other angle.';
    if(expanded||[...saved.keys()].some(view=>view!=='front'))extras.open=true;
   }
   for(const view of schema.views){
    const isFront=view.id==='front';
    const slot=create('div'),button=create('button'),image=create('img'),remove=create('button','×');
    const title=create('strong',isFront?'Choose an image':view.label);
    const hint=create('span','Browse or drop an image');
    slot.className='view-slot';button.className='view-drop';button.type='button';
    button.setAttribute('aria-label',isFront?'Choose reference image':'Choose '+view.label+' image');
    image.hidden=true;image.alt=view.label+' reference image';
    button.append(image,title,hint);
    remove.className='view-remove';remove.hidden=true;remove.setAttribute('aria-label','Remove '+view.label+' image');
    slot.append(button,remove);
    (isFront?front:grid).append(slot);
    const layout=()=>isFront&&schema.multiview?bar.layout():'single';
    const show=result=>{
     image.src=result.url;image.hidden=false;remove.hidden=false;
     title.textContent=isFront?'Reference image':view.label;
     hint.textContent='Click to replace';
    };
    slots.set(view.id,show);
    if(saved.has(view.id))show(saved.get(view.id));
    button.dataset.imageLibrary='true';button.onclick=async()=>{
     try{accept(await pywebview.api.choose_mesh_image(view.id,layout()),view.id)}
     catch(error){status.textContent=String(error)}
    };
    button.studioGeneratedSelect=async(row,active)=>{
     const prepared=await pywebview.api.prepare_generated_mesh_image(row.url,view.id,layout());
     if(!active())return;
     const result=await pywebview.api.commit_generated_mesh_image(prepared.token);
     if(active())accept(result,view.id);
    };
    button.ondragover=event=>event.preventDefault();
    const receiveFiles=files=>{
     if(files.length>1){
      if(schema.multiview){extras.open=true;bar.accept(files)}
      else status.textContent='Choose a model that supports multiple angles in Settings.';
      return;
     }
     const file=files[0];
     if(!file)return;
     if(file.size>100e6){status.textContent='Choose an image under 100 MB.';return}
     const reader=new FileReader();
     reader.onload=async()=>{
      try{accept(await pywebview.api.drop_mesh_image(file.name,reader.result,view.id,layout()),view.id)}
      catch(error){status.textContent=String(error)}
     };
     reader.onerror=()=>{status.textContent='Could not read this image.'};
     reader.readAsDataURL(file);
    };
    button.ondrop=event=>{event.preventDefault();event.stopPropagation();receiveFiles(event.dataTransfer.files)};
    if(isFront){wrap.acceptFiles=receiveFiles;wrap.browse=()=>button.click()}
    remove.onclick=async()=>{
     try{await pywebview.api.clear_mesh_view(view.id);saved.delete(view.id);paint(schema)}
     catch(error){status.textContent=String(error)}
    };
   }
  }
  wrap.setModel=async model=>{
   const request=++schemaRequest;
   try{const next=await pywebview.api.mesh_model_schema(model,singleView);if(wrap.isConnected&&request===schemaRequest)paint(next)}
   catch(error){status.textContent=String(error)}
  };
  paint({multiview:false,views:[{id:'front',label:'Reference',required:true}]});
  return wrap;
 };
})();
