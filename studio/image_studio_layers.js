(() => {
 const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text)n.textContent=text;if(cls)n.className=cls;return n};
 const button=(label,fn)=>{const n=el('button',label);n.type='button';n.onclick=fn;return n};
 const MB=1024*1024, maxSource=16*MB, maxProject=32*MB, maxLayers=8, maxPixels=16e6, maxProjectPixels=24e6, maxHistoryPixels=64e6;
 const png=/^data:image\/(png|jpeg|webp);base64,([A-Za-z0-9+/]+=*)$/;
 const keys=['x','y','scale','opacity'];
 function read(file){return new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=()=>reject(Error('Could not read this file.'));r.readAsDataURL(file)})}
 async function decode(data){
  if(typeof data!=='string'||data.length>maxSource||!png.test(data))throw Error('Choose a PNG, JPEG or WebP image under 12 MB.');
  const split=data.indexOf(','),bytes=Uint8Array.from(atob(data.slice(split+1)),l=>l.charCodeAt(0));
  const blob=new Blob([bytes],{type:data.slice(5,split-7)});
  const bitmap=await createImageBitmap(blob);
  if(!bitmap.width||!bitmap.height||bitmap.width*bitmap.height>maxPixels||bitmap.width>8192||bitmap.height>8192){
   bitmap.close();throw Error('Images must be at most 16 megapixels and 8192 pixels per side.');
  }
  return bitmap;
 }
 function download(blob,name){
  const url=URL.createObjectURL(blob),a=el('a');a.href=url;a.download=name;document.body.append(a);a.click();a.remove();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
 }
 const valid=(l,w,h)=>Number.isFinite(l.x)&&Math.abs(l.x)<=w*2&&Number.isFinite(l.y)&&Math.abs(l.y)<=h*2&&
  Number.isFinite(l.scale)&&l.scale>=.05&&l.scale<=4&&Number.isFinite(l.opacity)&&l.opacity>=0&&l.opacity<=1;
 window.mountStudioImageLayers=({selectedBase})=>{
  const group=el('details',null,'studio-layer-composer');
  group.append(el('summary','Layers & compositing'),el('p','Combine local images without changing the originals. Save an editable layer project or export a flattened PNG.','note'));
  const tools=el('div',null,'actions'),grid=el('div',null,'studio-layer-grid'),controls=el('div',null,'studio-layer-controls'),
        list=el('div',null,'studio-layer-list'),canvas=el('canvas'),note=el('p',null,'note');
  note.setAttribute('role','status');canvas.setAttribute('role','img');canvas.setAttribute('aria-label','Layer composite preview');
  const local=el('input'),project=el('input');
  local.type=project.type='file';local.accept='image/png,image/jpeg,image/webp';project.accept='.json,application/json';local.hidden=project.hidden=true;
  const add=button('Add image layer',()=>local.click()), chooseBase=button('Use selected image as base',()=>whenReady(async()=>{
   const item=selectedBase();if(!item)throw Error('Choose an image in Image Editing first.');
   if(layers.length)throw Error('Remove all layers before replacing the base, or open a different layer project.');
   await addImage(item.name,item.url);
  }));
  add.dataset.imageLibrary='true';add.ondrop=event=>{event.preventDefault();const f=event.dataTransfer.files[0];if(f)void whenReady(async()=>{if(f.size>12*MB)throw Error('Choose an image under 12 MB.');await addImage(f.name,await read(f))})};
  const open=button('Open layer project',()=>project.click());
  const save=button('Save layer project',saveProject);
  const renderOut=button('Export flattened PNG',exportPng);
  const undo=button('Undo',()=>travel(back,forward)), redo=button('Redo',()=>travel(forward,back));
  const raise=button('Move layer up',()=>move(1)), lower=button('Move layer down',()=>move(-1));
  const remove=button('Remove layer',()=>mutate(()=>{layers.splice(active,1);active=Math.min(active,layers.length-1);if(!layers.length){w=h=0;bounds=null}}));
  const visibility=el('input');visibility.type='checkbox';visibility.setAttribute('role','switch');const vr=el('label','Layer visible');vr.append(visibility);
  const fields={};
  for(const [key,label,min,max,step] of [['x','X (pixels)',-16384,16384,1],['y','Y (pixels)',-16384,16384,1],
    ['scale','Scale',.05,4,.05],['opacity','Opacity',0,1,.05]]){
   const row=el('label',label),input=el('input');input.type='number';input.min=min;input.max=max;input.step=step;row.append(input);fields[key]=input;controls.append(row);
   input.onchange=()=>{const candidate={...layers[active],[key]:input.valueAsNumber};
    if(!valid(candidate,w,h)){say('Enter a valid position, scale (0.05 to 4), or opacity (0 to 1).');show();return}
    mutate(()=>layers[active]=candidate)};
  }
  visibility.onchange=()=>mutate(()=>layers[active]={...layers[active],visible:visibility.checked});
  tools.append(chooseBase,add,open,save,renderOut,undo,redo,local,project);
  controls.append(vr,raise,lower,remove);grid.append(canvas,list);
  const expansion=el('details',null,'studio-canvas-expansion');
  expansion.append(el('summary','Expand canvas / outpaint'),el('p','Add transparent space around the current canvas without stretching the image. Enter how many pixels to add on each edge.','note'));
  const pads=el('div',null,'studio-layer-controls');
  const expandButton=button('Add transparent margins',expandCanvas);
  const ai=el('div',null,'studio-outpaint'),aiTitle=el('strong','Fill transparent margins with AI');
  const aiNote=el('p','Checking installed native-mask models.','note');aiNote.setAttribute('role','status');
  const aiPanel=el('div',null,'studio-layer-controls'),options={},sides={};
  const model=el('select'),prompt=el('textarea'),submit=button('Queue outpaint',queueOutpaint);
  model.setAttribute('aria-label','Native masked image model');prompt.rows=2;prompt.maxLength=1500;
  prompt.placeholder='Example: Extend the landscape with matching trees and sky';
  prompt.setAttribute('aria-label','Describe the expanded background');
  for(const side of ['Left','Top','Right','Bottom']){
   const label=el('label',side+' margin (px)'),field=el('input');field.type='number';field.min='0';field.max='2048';field.step='1';field.value='0';
   options[side]=field;label.append(field);pads.append(label);
   const wing=el('label','Fill '+side.toLowerCase()),check=el('input');check.type='checkbox';sides[side]=check;wing.append(check);aiPanel.append(wing);
   check.onchange=()=>updateExpansion();
  }
  prompt.oninput=model.onchange=()=>updateExpansion();
  pads.append(expandButton);
  ai.append(aiTitle,aiNote,model,prompt,aiPanel,submit);
  expansion.append(pads,ai);
  group.append(tools,note,grid,controls,expansion);
  let layers=[],active=-1,w=0,h=0,busy=false,back=[],forward=[],bounds=null,modelsLoaded=false;
  const nativeMaskIds=new Set(['image','dreamxl','dream8','sdxlturbo','sdturbo']);
  function refreshModels(){
   modelsLoaded=false;updateExpansion();
   Promise.resolve().then(()=>pywebview.api.chat_image_edit_models()).then(rows=>{
    model.replaceChildren();
    for(const row of rows)if(nativeMaskIds.has(row.id))model.add(new Option(row.name,row.id));
   }).catch(()=>model.replaceChildren()).finally(()=>{modelsLoaded=true;updateExpansion()});
  }
  expansion.ontoggle=()=>{if(expansion.open)refreshModels()};
  function updateExpansion(){
   expandButton.disabled=busy||!w;
   ai.hidden=!bounds;
   if(!bounds)return;
   const margins={Left:bounds.left,Top:bounds.top,Right:w-bounds.right,Bottom:h-bounds.bottom};
   for(const [key,field] of Object.entries(sides))field.disabled=busy||!margins[key];
   const small=Math.max(w,h)<=1024&&Math.min(w,h)>=64;
   const supported=small&&!!model.value&&modelsLoaded;
   prompt.disabled=model.disabled=busy||!supported;
   submit.disabled=busy||!supported||!prompt.value.trim()||!Object.entries(sides).some(([key,field])=>margins[key]&&field.checked);
   aiNote.textContent=!modelsLoaded?'Checking installed native-mask models.':!small?
    'Manual expansion is available at this size. AI fill needs 64–1,024 pixels per side.':!model.value?
    'Install a supported Stable Diffusion editor in Manage Models. Models without a native mask, including FLUX.2 Klein, are not offered here.':
    'Only transparent pixels on the selected edges are eligible. The original pixels remain untouched. Follow the job in Tasks.';
  }
  function expandCanvas(){
   if(!w)return;
   const [l,t,r,b]=Object.values(options).map(field=>field.valueAsNumber);
   if([l,t,r,b].some(v=>!Number.isInteger(v)||v<0||v>2048)||!(l+t+r+b)){
    say('Enter whole-pixel margins from 0 to 2048 on at least one side.');return
   }
   if((w+l+r)*(h+t+b)>maxPixels||w+l+r>8192||h+t+b>8192){
    say('Expanded canvas must be at most 16 megapixels and 8192 pixels per side.');return
   }
   mutate(()=>{
    bounds={left:l,top:t,right:l+w,bottom:t+h};
    layers=layers.map(lay=>({...lay,x:lay.x+l,y:lay.y+t}));
    w+=l+r;h+=t+b;
    ['Left','Top','Right','Bottom'].forEach((key,i)=>{sides[key].checked=!![l,t,r,b][i];options[key].value='0'});
   });
   say('Canvas expanded to '+w+' × '+h+'. Export flattened PNG to keep the transparency.');
  }
  function queueOutpaint(){void whenReady(async()=>{
   const chosen=model.value,description=prompt.value.trim();
   if(!bounds||!nativeMaskIds.has(chosen)||!description||!modelsLoaded||
      Math.max(w,h)>1024||Math.min(w,h)<64)throw Error('Choose a supported native-mask model and canvas size.');
   const output=el('canvas'),mask=el('canvas');paint(output,w,h);mask.width=w;mask.height=h;
   const context=mask.getContext('2d'), image=context.createImageData(w,h),
      alpha=output.getContext('2d').getImageData(0,0,w,h).data;
   let samples=0;
   for(let y=0;y<h;y++)for(let x=0;x<w;x++){
    const eligible=(sides.Left.checked&&x<bounds.left)||(sides.Right.checked&&x>=bounds.right)||
       (sides.Top.checked&&y<bounds.top)||(sides.Bottom.checked&&y>=bounds.bottom);
    const a=(y*w+x)*4+3;if(eligible&&alpha[a]===0){image.data[a]=255;samples++}
   }
   if(!samples)throw Error('The selected edges have no transparent pixels to fill.');
   context.putImageData(image,0,0);
   const data=output.toDataURL('image/png'), maskData=mask.toDataURL('image/png');
   const response=await pywebview.api.chat_image_action({data},'edit',{
    model:chosen,mask:maskData,prompt:'Extend the edges of the image naturally and match the existing content. '+description
   },'image-studio',null);
   say(response);
  })}
  const owned=new Set();
  const pixels=bitmap=>bitmap.width*bitmap.height;
  function prune(){
   let live;
   const collect=()=>new Set([layers,...back.map(s=>s.layers),...forward.map(s=>s.layers)].flat().map(l=>l.bitmap));
   while((live=collect())&&[...live].reduce((a,b)=>a+pixels(b),0)>maxHistoryPixels){
    if(back.length)back.shift();else if(forward.length)forward.shift();else break;
   }
   for(const bitmap of owned)if(!live.has(bitmap)){bitmap.close();owned.delete(bitmap)}
  }
  const snapshot=()=>({layers:layers.slice(),active,w,h,bounds});
  function push(stack,current){stack.push(current);if(stack.length>16)stack.shift()}
  function mutate(fn){push(back,snapshot());forward=[];fn();show()}
  function travel(from,to){if(!from.length)return;push(to,snapshot());({layers,active,w,h,bounds}=from.pop());show()}
  function move(delta){const next=active+delta;if(next<0||next>=layers.length)return;mutate(()=>{
   [layers[active],layers[next]]=[layers[next],layers[active]];active=next;
  })}
  function say(msg){note.textContent=msg}
  function paint(target,width,height){
   target.width=width;target.height=height;
   const ctx=target.getContext('2d');
   ctx.scale(width/w,height/h);
   for(const l of layers)if(l.visible){
    ctx.globalAlpha=l.opacity;ctx.drawImage(l.bitmap,l.x,l.y,l.bitmap.width*l.scale,l.bitmap.height*l.scale);
   }
   ctx.globalAlpha=1;
  }
  function show(){
   prune();
   const l=layers[active];
   canvas.hidden=!w;
   if(w){const previewScale=Math.min(1,900/w,550/h);
    paint(canvas,Math.max(1,Math.round(w*previewScale)),Math.max(1,Math.round(h*previewScale)))}
   list.replaceChildren();
   for(let i=layers.length-1;i>=0;i--){
    const current=layers[i],row=button(current.name+(!current.visible?' (hidden)':''),()=>{active=i;show();list.querySelector('[aria-pressed=true]')?.focus()});
    row.setAttribute('aria-pressed',String(i===active));list.append(row);
   }
   if(!layers.length){list.append(el('p','Add a base image to start.','note'))}
   add.disabled=busy||layers.length>=maxLayers;chooseBase.disabled=busy||layers.length>0;open.disabled=busy;
   save.disabled=renderOut.disabled=busy||!layers.length;undo.disabled=busy||!back.length;redo.disabled=busy||!forward.length;
   for(const key of keys){fields[key].disabled=busy||!l;fields[key].value=l?.[key]??''}
   visibility.disabled=remove.disabled=busy||!l;visibility.checked=!!l?.visible;
   raise.disabled=busy||active<0||active>=layers.length-1;lower.disabled=busy||active<1;updateExpansion();
  }
  async function whenReady(fn){if(busy)return;busy=true;show();try{await fn()}catch(error){say(error.message||String(error))}finally{busy=false;show()}}
  async function addImage(name,data){
   if(layers.length>=maxLayers)throw Error('This editor supports up to eight layers.');
   if(data.length+layers.reduce((sum,l)=>sum+l.data.length,0)>maxProject)throw Error('This layer project exceeds 32 MB.');
   const bitmap=await decode(data);
   if(pixels(bitmap)+layers.reduce((n,l)=>n+pixels(l.bitmap),0)>maxProjectPixels){
    bitmap.close();throw Error('Layer images together must be under 24 megapixels.');
   }
   owned.add(bitmap);
   mutate(()=>{
    if(!layers.length){w=bitmap.width;h=bitmap.height}
    const l={name:String(name).slice(0,120),data,bitmap,x:0,y:0,scale:1,opacity:1,visible:true};
    layers.push(l);active=layers.length-1;
   });say('Added '+name+'.')
  }
  local.onchange=()=>{const f=local.files[0];local.value='';if(f)void whenReady(async()=>{
   if(f.size>12*MB)throw Error('Choose an image under 12 MB.');
   await addImage(f.name,await read(f));
  })};
  function saveProject(){const props=layers.map(({bitmap,...l})=>l);
   download(new Blob([JSON.stringify({format:'creativestudio-image-layers-v1',width:w,height:h,layers:props,expanded:bounds})],{type:'application/json'}),'CreativeStudio Layers.json');
   say('Layer project saved.');
  }
  project.onchange=()=>{const f=project.files[0];project.value='';if(f)void whenReady(async()=>{
   if(f.size>maxProject+10*1024)throw Error('Choose a layer project smaller than 32 MB.');
   const spec=JSON.parse(await f.text());
   if(spec?.format!=='creativestudio-image-layers-v1'||!Number.isInteger(spec.width)||!Number.isInteger(spec.height)||
      spec.width<1||spec.height<1||spec.width>8192||spec.height>8192||spec.width*spec.height>maxPixels||
      !Array.isArray(spec.layers)||!spec.layers.length||spec.layers.length>maxLayers)throw Error('Invalid CreativeStudio layer project.');
   const b=spec.expanded;
   if(b!=null&&(!['left','top','right','bottom'].every(k=>Number.isInteger(b[k]))||
       b.left<0||b.top<0||b.right>spec.width||b.bottom>spec.height||b.right<=b.left||b.bottom<=b.top))
    throw Error('Invalid expanded canvas bounds.');
   const next=[];let addedPixels=0;
   try{
    for(const row of spec.layers){
     if(!row||typeof row.name!=='string'||typeof row.visible!=='boolean'||!valid(row,spec.width,spec.height))throw Error('Invalid layer settings.');
     const {x,y,scale,opacity,visible,data}=row;
     const bitmap=await decode(data);
     next.push({name:row.name.slice(0,120),visible,x,y,scale,opacity,data,bitmap});
     addedPixels+=pixels(bitmap);
     if(addedPixels>maxProjectPixels)throw Error('Layer images together must be under 24 megapixels.');
    }
   }catch(error){for(const l of next)l.bitmap.close();throw error}
   for(const l of next)owned.add(l.bitmap);
   mutate(()=>{layers=next;w=spec.width;h=spec.height;active=layers.length-1;
    bounds=b?{left:b.left,top:b.top,right:b.right,bottom:b.bottom}:null;
    if(bounds){sides.Left.checked=!!bounds.left;sides.Top.checked=!!bounds.top;sides.Right.checked=bounds.right<w;sides.Bottom.checked=bounds.bottom<h}});say('Layer project opened.');
  })};
  function exportPng(){void whenReady(async()=>{
   const output=el('canvas');paint(output,w,h);
   const blob=await new Promise(resolve=>output.toBlob(resolve,'image/png'));
   if(!blob)throw Error('Could not encode the composite.');
   download(blob,'CreativeStudio Composite.png');say('Flattened PNG exported.');
  })}
  show();return group;
 };
})();
