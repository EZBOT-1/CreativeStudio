(()=>{
 const item=(tag,text)=>{const e=document.createElement(tag);if(text)e.textContent=text;return e};
 function button(label,fn){
  const b=item('button',label);b.type='button';
  b.onclick=async()=>{b.disabled=true;try{await fn()}catch(e){alert(String(e))}finally{b.disabled=false}};
  return b;
 }
 const names={cas4:'Code Any Shape 4B',blip512:'BLIP-3D 512',blip1024:'BLIP-3D 1024'};
 // The backend distinguishes core weights, complete decoder/runtime files and
 // hardware compatibility. These are readiness indications, not new GPU proofs.
 window.shapeModelAdmission=m=>{
  if(m?.hardware_ready===false)return {ready:false,setup:false,blocked:true,reason:m.hardware_message||'Unsupported GPU'};
  if(m?.source_archive_ready===false)return {ready:false,setup:false,blocked:true,reason:m.source_archive_message||'Verify the exact optional BLIP source archive.'};
  if(m?.decoder_ready===false)return {ready:false,setup:true,blocked:false,reason:'BLIP decoder files missing or incomplete. Install or verify to reuse existing local files.'};
  if(!m||m.weights!==true||m.runtime_ready!==true)return {ready:false,setup:true,blocked:false,reason:'Install or verify the model and its runtime.'};
  return {ready:true,setup:false,blocked:false,reason:''};
 };

 function field(parent,name,value){
  const l=item('label',name),input=item('input');input.type='number';input.value=value;l.style.cssText='display:grid;gap:6px;min-width:0;font-size:13px';input.style.width='100%';l.append(input);parent.append(l);return input;
 }
 function dialog(title){
  const d=item('dialog'),box=item('div'),head=item('div');
  d.style.cssText='width:min(640px,92vw);max-height:85vh;overflow:auto;background:#171d28;color:#eef3ff;border:1px solid #394459;border-radius:calc(16px * var(--studio-round-scale,1));padding:20px';
  box.style.cssText='display:grid;gap:16px;grid-template-columns:minmax(0,1fr)';
  head.style.cssText='display:flex;align-items:center;justify-content:space-between';
  head.append(item('strong',title),button('Close',()=>d.close()));box.append(head);d.append(box);
  document.body.append(d);d.onclose=()=>d.remove();d.showModal();return box;
 }
 window.shapeManagerButton=()=>button('3D engines',async()=>{
  const data=await pywebview.api.shape_info(),box=dialog('Local 3D engines');
  for(const [id,m] of Object.entries(data)){
   const row=item('div'),cas=id==='cas4';
   row.style.cssText='border:1px solid #354157;border-radius:calc(12px * var(--studio-round-scale,1));padding:16px';
   row.append(item('strong',m.name),item('p',cas?'Apache 2.0 · BF16 · Blender requires sandboxed GeoFunc in Ubuntu.':'CC BY-NC 4.0 · Non-commercial only. Experimental Windows CUDA support via the PixelArtistry runtime.'),
    item('p',(m.weights?'Core files present':'Core files incomplete')+' · '+m.size+' GB on disk · '+(m.mesh_verified?'Mesh generated':'Mesh unverified')),
    item('p',m.hardware_ready===false?(m.hardware_message||'Unsupported GPU'):m.source_archive_ready===false?(m.source_archive_message||'Optional BLIP source archive required'):m.decoder_ready===false?'Decoder files missing or incomplete: verify or reuse existing local files.':!m.runtime_ready?'Runtime setup required':cas&&!m.sandbox_ready?'Source generation only: sandbox setup required.':'Runtime files present'),
    button(cas?'Install or verify · 9.1 GB + runtime':'Install or verify BLIP for Windows',async()=>{
     if(confirm(cas?'Install the isolated CUDA runtime and verify model files?':'Verify or reuse existing local research weights, then download only missing model files and runtime dependencies? A fresh complete installation can need up to 32 GB plus the shared PixelArtistry CUDA runtime.'))alert(await pywebview.api.shape_action(id,'install'));
    }));if(m.hardware_ready===false)row.lastElementChild.disabled=true;box.append(row);
  }
  box.append(button('Install WSL 2 and Ubuntu',async()=>{if(confirm('Request Windows administrator approval to install WSL and Ubuntu 24.04? Windows may require a restart.'))alert(await pywebview.api.shape_wsl_setup())}),item('p','Blender needs WSL 2, Ubuntu 24.04, Python 3.12 with venv and a non-root account.'),
   button('Set up GeoFunc and Blender in Ubuntu',async()=>{if(confirm('Download Blender 5.0.1 and GeoFunc into your Ubuntu home folder?'))alert(await pywebview.api.shape_action('cas4','sandbox'))}));
 });
 async function edit(){
  const box=dialog('GeoFunc · editable copy'),src=item('textarea'),params=item('div'),status=item('span');
  params.style.cssText='display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:12px';
  src.style.cssText='font:14px/1.5 monospace;width:100%;min-height:300px;white-space:pre';src.spellcheck=false;
  const refresh=async()=>{
   const info=await pywebview.api.shape_code(src.value);params.replaceChildren();
   for(const [key,value] of Object.entries(info.params)){
    const i=field(params,key,value);i.step='any';
    i.onchange=()=>{
     const match=new RegExp('^('+key+'\\s*=\\s*)[\\d.eE+-]+','m').exec(src.value);
     if(i.value!==''&&match){
      src.focus();src.setSelectionRange(match.index+match[1].length,match.index+match[0].length);
      document.execCommand('insertText',false,i.value);
     }
    };
   }
   status.textContent=src.value?'Parsed successfully. Execution requires the sandbox.':'Generate a program or paste GeoFunc source.';
  };
  src.value=(await pywebview.api.shape_code()).code;
  box.append(params,src,status,button('Validate and refresh controls',refresh),button('Save source',()=>{
   const a=item('a');a.href=URL.createObjectURL(new Blob([src.value],{type:'text/plain'}));a.download='model.geofunc.txt';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000);
  }),button('Rebuild in sandbox',async()=>{await refresh();status.textContent=await pywebview.api.shape_action('cas4','rebuild',{},src.value)}));
  await refresh();
 }
 window.shapeControls=(changed,multi)=>{
  const panel=item('section'),body=item('div'),description=item('p'),text=item('textarea'),editor=button('Edit latest GeoFunc source',edit);
  panel.engines={...names};if(multi)delete panel.engines.cas4;
  body.style.cssText='padding:12px 0';body.append(description);const seed=field(body,'Seed',42),tokens=field(body,'Maximum program tokens',8192);
  text.placeholder='Optional text prompt instead of images';text.oninput=changed;
  const geometry=item('input'),row=item('label',' Geometry only');geometry.type='checkbox';geometry.setAttribute('role','switch');row.prepend(geometry);
  body.append(text,row,editor);body.hidden=true;panel.append(body,window.shapeManagerButton());
  panel.selectModel=id=>{
   body.hidden=!panel.engines[id];const cas=id==='cas4';
   text.hidden=cas||multi;tokens.parentNode.hidden=editor.hidden=!cas;row.hidden=id!=='blip1024';
   description.textContent=cas?'Image → GeoFunc source. Mesh generation needs a sandboxed Blender runtime.':'Non-commercial · Windows CUDA preview. Use a transparent image or a text prompt.';
  };
  panel.hasText=()=>!body.hidden&&!text.hidden&&!!text.value.trim();
  panel.start=async(id,options)=>{
   const status=await pywebview.api.shape_info();
   const admission=window.shapeModelAdmission(status?.[id]);
   if(!admission.ready)return admission.reason;
   if(id!=='cas4'&&!confirm('BLIP-3D weights are non-commercial only. Continue for non-commercial use?'))return 'Canceled.';
   return pywebview.api.shape_action(id,'generate',{...options,shape_text:panel.hasText()?text.value.trim():'',shape_seed:seed.value,shape_tokens:tokens.value,shape_geometry:id==='blip1024'&&geometry.checked});
  };
  return panel;
 };
})();
