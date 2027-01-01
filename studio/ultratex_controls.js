window.chooseUltraTexInstall = (current, onSelect, report) => {
 const origin=document.activeElement;
 const modal=document.createElement('dialog');
 modal.className='studio-dialog';
 const title=document.createElement('h2');title.textContent='Choose an UltraTex version';
 const label=document.createElement('label');label.textContent='Model download';
 const select=document.createElement('select');
 select.append(new Option('UltraTex Normal FP8 — 20.1 GB · Hugging Face access required','standard'),new Option('UltraTex Low VRAM GGUF — 12.5 GB','gguf'));
 select.value='gguf';
 label.append(select);
 const next=document.createElement('button'),cancel=document.createElement('button');
 next.className='primary';next.textContent='Review installation';cancel.textContent='Cancel';
 cancel.onclick=()=>modal.close();
 next.onclick=async()=>{
  const id=select.value;modal.close();
  onSelect(id);
  try{await reviewCatalogInstall({id:'pixel-ultratex-'+id,onVariantSelected:onSelect,name:id==='standard'?'UltraTex Normal FP8':'UltraTex Low VRAM GGUF'},report,origin)}
  catch(error){report(String(error))}
 };
 modal.append(title,label,next,cancel);
 modal.onclose=()=>modal.remove();
 document.body.append(modal);modal.showModal();
};
/* Simple switch in Image to 3D, with optional controls in Settings. */
window.ultratexResolutionOptions=[[512,'512 · standard'],[768,'768'],[1024,'1024'],[1536,'1536 · high detail'],[2048,'2048 · 2K output (1024 sampling)']];
window.rememberUltraTexSetting=function(control,key,fallback){
 const stored=localStorage[key];
 if(stored!=null){
  const original=control.value;
  control.value=stored;
  if(!control.value||!control.checkValidity())control.value=original||fallback;
 }
 control.addEventListener('change',()=>{if(control.value&&control.checkValidity())localStorage[key]=control.value});
};

window.reviewHi3dInstall=function(onStarted, focusReturn, highResolution=false){
 const origin=focusReturn?.isConnected?focusReturn:document.activeElement;
 const dialog=document.createElement('dialog');
 dialog.className='studio-dialog';
 const heading=document.createElement('h2');
 heading.textContent=highResolution?'Install Hi3D high-resolution weights':'Set up Hi3D 1.0';
 dialog.setAttribute('aria-label',heading.textContent);
 const note=document.createElement('p');
 note.textContent=highResolution?'Downloads about 3.68 GB. The same weights enable both the 1024 second pass and the 1536 third pass.':
  'Downloads up to about 7 GB of Hi3D and image encoder weights and installs the community ComfyUI port. Setup reuses verified files and can resume a partial download.';
 const terms=document.createElement('a');
 terms.href='https://github.com/hi3d-official/Hi3Dv1.0/blob/v1.0/LICENSE';
 terms.target='_blank';
 terms.rel='noopener noreferrer';
 terms.textContent='Hi3D Open License';
 const status=document.createElement('p');
 status.className='note';
 status.setAttribute('role','status');
 status.hidden=true;
 const controls=document.createElement('div');
 controls.className='actions';
 const cancel=document.createElement('button');
 cancel.textContent='Cancel';
 cancel.onclick=()=>dialog.close();
 const approve=document.createElement('button');
 approve.className='primary';
 approve.textContent='Download and install';
 approve.onclick=async()=>{
  approve.disabled=true;
  try{
   const message=await pywebview.api.hi3d_install(true,highResolution);
   if(/started|added to tasks/i.test(message))window.studioTrackInlineInstall?.('hi3d-install',heading.textContent,origin,'hi3d','hi3d-install');
   dialog.close();
   await onStarted?.(message);
  }catch(error){
   status.hidden=false;
   status.textContent=String(error);
   approve.disabled=false;
  }
 };
 controls.append(approve,cancel);
 dialog.append(heading,note,terms,status,controls);
 dialog.onclose=()=>{dialog.remove();focusReturn?.focus()};
 document.body.append(dialog);
 dialog.showModal();
};

window.studioHi3dEnabled=function(scope){
 return (localStorage.getItem('studio-use-hi3d-'+scope)??localStorage.getItem('studio-hi3d-default'))==='true';
};

window.studioHi3dSettingsButton=function(){
 const button=document.createElement('button');
 button.type='button';button.textContent='Hi3D settings';
 button.setAttribute('aria-haspopup','dialog');
 button.onclick=()=>{
  const e=(tag,text)=>{const element=document.createElement(tag);if(text)element.textContent=text;return element};
  const dialog=e('dialog'),heading=e('h2','Hi3D 1.0 settings'),form=e('form'),grid=e('div'),actions=e('div');
  dialog.className='studio-dialog';dialog.setAttribute('aria-label',heading.textContent);
  grid.className='post-settings-grid';actions.className='actions';
  const status=e('p','Loading Hi3D settings…');status.className='note';status.setAttribute('role','status');
  const save=e('button','Save settings'),reset=e('button','Reset to defaults'),close=e('button','Cancel');
  save.className='primary';save.disabled=reset.disabled=true;reset.type=close.type='button';
  close.onclick=()=>dialog.close();
  const add=(label,input)=>{const row=e('label',label);row.append(input);grid.append(row);return input};
  function number(label,min,max,step){
   const field=e('input');field.type='number';field.min=min;field.max=max;field.step=step;field.required=true;
   return add(label,field);
  }
  const resolution=add('Refinement passes',e('select'));
  for(const [value,label] of [[512,'First pass only · 512'],[1024,'First and second passes · 1024'],[1536,'All three passes · 1536']]){
   resolution.add(new Option(label,String(value)));
  }
  const steps=number('Sampling steps',1,200,1);
  const seed=number('Seed',0,Number.MAX_SAFE_INTEGER,1);
  const cleanup=number('Small piece cleanup (%)',0,100,'any');
  const sampler=add('Sampler',e('select'));
  sampler.append(new Option('Heun','heun'),new Option('Euler','euler'));
  const fill=values=>{
   resolution.value=String(values.resolution??512);
   steps.value=values.steps;seed.value=values.seed;sampler.value=values.scheduler;
   cleanup.value=Number((values.remove_debris*100).toFixed(4));
  };
  const install=e('button','Install high-resolution weights · 3.68 GB');
  install.type='button';install.hidden=true;
  actions.append(save,reset,close);
  form.append(grid,e('p','Additional passes can bring out finer geometry and use more time and GPU memory. Small piece cleanup removes disconnected pieces below the selected percentage.'),status,install,actions);
  dialog.append(heading,form);document.body.append(dialog);
  dialog.onclose=()=>{clearTimeout(timer);dialog.remove();if(button.isConnected)button.focus({preventScroll:true})};
  dialog.showModal();
  let defaults,info,timer,saving=false;
  const api=window.pywebview.api;
  function update(){
   if(!defaults)return;
   const high=Number(resolution.value)>512;
   const missing=high&&!info.high_resolution_installed;
   install.hidden=!missing||!info.installed||!info.can_install;
   install.disabled=!!info.setup?.running;
   save.disabled=saving||missing;reset.disabled=saving;
   if(!missing)status.textContent='Changes apply to your next Hi3D run.';
   else if(info.setup?.running||info.setup?.high_resolution&&info.setup?.message)status.textContent=info.setup.message;
   else if(!info.installed)status.textContent='Set up Hi3D 1.0 from Manage Models first.';
   else status.textContent=info.can_install?'Install the additional weights to use this option.':info.message;
  }
  async function checkSetup(){
   clearTimeout(timer);
   try{
    const state=await api.hi3d_status();
    if(!dialog.open)return;
    info=state;update();
    if(info.setup?.running||info.message==='Waiting for the hardware scan.')timer=setTimeout(checkSetup,1200);
   }catch(error){status.textContent=String(error)}
  }
  install.onclick=()=>reviewHi3dInstall(checkSetup,install,true);
  resolution.onchange=update;
  reset.onclick=()=>{fill(defaults);update()};
  Promise.all([api.hi3d_settings(),api.hi3d_status()]).then(([data,state])=>{
   defaults=data.defaults;info=state;fill(data.values);update();
   if(info.setup?.running||info.message==='Waiting for the hardware scan.')timer=setTimeout(checkSetup,1200);
  }).catch(error=>{status.textContent=String(error)});
  form.onsubmit=async event=>{
   event.preventDefault();
   if(save.disabled)return;
   saving=true;update();
   try{
    await api.hi3d_settings({resolution:Number(resolution.value),steps:steps.valueAsNumber,seed:seed.valueAsNumber,
      scheduler:sampler.value,remove_debris:cleanup.valueAsNumber/100});
    dialog.close();
   }catch(error){saving=false;update();status.textContent=String(error)}
  };
 };
 return button;
};

window.studioHi3dControl=function(scope,onChange,allowSetup=false) {
 const key='studio-use-hi3d-'+scope;
 const element=document.createElement('div');
 const label=document.createElement('label');
 label.className='three-texture-label';
 label.title='Refines the generated geometry before any selected texture pass.';
 const toggle=document.createElement('input');
 toggle.type='checkbox';toggle.setAttribute('role','switch');
 toggle.disabled=true;
 const title=document.createElement('strong');
 title.textContent='Use Hi3D 1.0';
 label.append(toggle,title);
 const status=document.createElement('p');
 status.className='note';
 status.setAttribute('role','status');
 const install=document.createElement('button');
 install.type='button';
 install.textContent='Set up Hi3D 1.0';
 install.hidden=true;
 const credit=document.createElement('a');
 credit.href='https://www.hi3d.ai/hi3d-1-0-open-source';
 credit.target='_blank';
 credit.rel='noopener noreferrer';
 credit.textContent='Powered by Hi3D 1.0';
 credit.className='note';
 const actions=document.createElement('div');actions.className='actions';
 credit.textContent='Hi3D project';
 actions.append(studioOptionRow(label,studioHi3dSettingsButton(),credit));
 element.append(actions,status,install);
 toggle.checked=studioHi3dEnabled(scope);
 toggle.onchange=()=>{localStorage.setItem(key,String(toggle.checked));onChange?.()};

 let timer, installing=false, pending=false;
 const refresh=async()=>{
  clearTimeout(timer);
  try{
   const info=await pywebview.api.hi3d_status();
   if(!element.isConnected)return;
   const job=info.setup||{};
   installing=!!job.running&&!job.high_resolution;
   toggle.checked=studioHi3dEnabled(scope);
   const installed=info.installed||info.native_ready===true;
   const compatible=info.can_install||info.native_ready===true;
   pending=!installed&&(compatible||info.setup_needed);
   const nativeUnavailable=info.native_ready===false;
   toggle.disabled=!toggle.checked&&(nativeUnavailable||(!installed||!compatible||installing)&&!(allowSetup&&pending&&!installing));
   install.hidden=installed||!compatible;
   install.disabled=installing;
   status.textContent=installing||(!installed&&job.message)?job.message:typeof info.native_ready==='boolean'?info.native_message:info.message;
   status.hidden=!status.textContent;
   onChange?.();
   if(installing||info.message==='Waiting for the hardware scan.'||info.native_message==='Waiting for the hardware scan.')timer=setTimeout(refresh,1200);
  }catch(error){
   status.hidden=false;
   status.textContent=String(error);
  }
 };
 install.onclick=()=>window.reviewHi3dInstall(refresh,install);
 if(window.pywebview?.api?.hi3d_status)refresh();
 else window.addEventListener('pywebviewready',refresh,{once:true});
 document.addEventListener('taskfinished',function finished(event){
  if(!element.isConnected){document.removeEventListener('taskfinished',finished);return}
  if(['models','hi3d-install','downloads','recommended-models'].includes(event.detail.section))refresh();
 });
 return {element,read:()=>studioHi3dEnabled(scope),needsInstall:()=>pending&&toggle.checked};
};

window.studioSupraTexSettings=function(){
 const saved=localStorage;
 return {supratex_size:Number(saved.studioSupraSize||2048),supratex_max_faces:Number(saved.studioSupraFaces||250000),
  supratex_seed:Number(saved.studioSupraSeed||42),supratex_finish:saved.studioSupraFinish==='pbr'?'pbr':'matte',
   supratex_orientation:saved.studioSupraOrientation==='preserve'?'preserve':'auto'};
};
function openSupraTexSettings(){
 const make=(tag,text)=>{const node=document.createElement(tag);if(text)node.textContent=text;return node};
 const values=studioSupraTexSettings(),dialog=make('dialog'),form=make('form'),grid=make('div');
 dialog.className='studio-dialog';grid.className='post-settings-grid';dialog.setAttribute('aria-label','SUPRA-Tex settings');
 function field(name,input,value){
  const label=make('label',name);input.value=value;label.append(input);grid.append(label);return input;
 }
 function select(name,choices,value){
  const select=make('select');for(const [id,label] of choices)select.add(new Option(label,id));return field(name,select,value);
 }
 function number(name,min,max,value){
  const input=make('input');input.type='number';input.min=min;input.max=max;input.step=1;input.required=true;return field(name,input,value);
 }
 const resolution=select('Texture resolution',[[1024,'1024 · fast'],[2048,'2048 · balanced'],[4096,'4096 · high detail']],values.supratex_size);
 const faces=number('Maximum triangles',0,4000000,values.supratex_max_faces);
 const seed=number('Seed',0,4294967295,values.supratex_seed);
 const orientation=select('Mesh orientation',[['auto','Auto: match the reference photo'],['preserve','Keep original orientation']],values.supratex_orientation);
 orientation.title='Auto fits the photo angle on a temporary copy. Choose Keep original and set the reference side manually if the photo is ambiguous. The original GLB is not changed.';
 const finish=select('Surface finish',[['matte','Matte colors'],['pbr','Original PBR materials']],values.supratex_finish);
 const update=()=>faces.setCustomValidity(+faces.value!==0&&+faces.value<50000?'Enter 0 or at least 50,000 triangles.':'');
 faces.oninput=update;update();
 const hint=make('p','250,000 triangles is a good starting point for clean colors. Set 0 to keep the full mesh. Re-texture existing models to apply changes.');
 hint.className='note';
 const actions=make('div');actions.className='actions';
 const close=make('button','Cancel');close.type='button';close.onclick=()=>dialog.close();
 const save=make('button','Save settings');save.className='primary';actions.append(save,close);
 form.append(make('h2','SUPRA-Tex settings'),grid,hint,actions);
 form.onsubmit=event=>{event.preventDefault();localStorage.studioSupraSize=resolution.value;localStorage.studioSupraFaces=faces.value;
  localStorage.studioSupraSeed=seed.value;localStorage.studioSupraFinish=finish.value;localStorage.studioSupraOrientation=orientation.value;dialog.close()};
 dialog.append(form);dialog.onclose=()=>dialog.remove();document.body.append(dialog);dialog.showModal();
}

window.openStudioSupraTexSettings=openSupraTexSettings;

window.studioSupraTexControl=function(scope,onChange=()=>{},allowSetup=false){
 const root=document.createElement('div'),label=document.createElement('label'),toggle=document.createElement('input'),name=document.createElement('span'),setup=document.createElement('button'),status=document.createElement('small');
 const key='studio-use-supratex-'+scope;
 label.className='three-texture-label';toggle.type='checkbox';toggle.setAttribute('role','switch');toggle.disabled=true;
 name.textContent='Use SUPRA-Tex via WanGP';label.append(toggle,name);setup.type='button';setup.textContent='Install WanGP for SUPRA-Tex';status.setAttribute('role','status');
 const options=document.createElement('details'),details=document.createElement('summary'),connect=document.createElement('button');
 details.textContent='Already have WanGP?';connect.textContent='Connect an existing installation';connect.type='button';
 options.append(details,connect);
 const preferences=document.createElement('button');preferences.type='button';preferences.textContent='SUPRA-Tex settings';preferences.onclick=openSupraTexSettings;
 name.textContent='Use SUPRA-Tex';label.title='Uses the WanGP runtime';
 root.append(studioOptionRow(label,preferences),setup,options,status);root.read=()=>toggle.checked&&!toggle.disabled;
 root.set=value=>{toggle.checked=value&&!toggle.disabled;localStorage[key]=String(toggle.checked)};
 let needsRuntime=false;
 root.needsInstall=()=>needsRuntime&&toggle.checked;
 const update=result=>{
  needsRuntime=!result.connected;
  toggle.disabled=result.hardware_ready===false||needsRuntime&&!(allowSetup&&result.can_install);
  toggle.checked=!toggle.disabled&&localStorage[key]==='true';
  setup.hidden=options.hidden=result.connected;
  status.textContent=result.message||(result.connected?'':'WanGP enables SUPRA-Tex on Windows.');
  onChange(toggle.checked);
 };
 toggle.onchange=()=>{localStorage[key]=String(toggle.checked);onChange(toggle.checked)};
 setup.onclick=()=>window.reviewEngine('wangp');
 connect.onclick=()=>{
  const dialog=document.createElement('dialog'),title=document.createElement('h2'),description=document.createElement('p'),link=document.createElement('a'),choose=document.createElement('button'),close=document.createElement('button');
  dialog.className='studio-dialog';title.textContent='Connect a Windows SUPRA-Tex runtime';description.textContent='Choose your WanGP folder, then its Python executable. WanGP may download SUPRA-Tex models the first time you texture a mesh. The material model is for non-commercial use.';
  link.href='https://github.com/deepbeepmeep/WanGP#-quick-start';link.target='_blank';link.rel='noreferrer';link.textContent='WanGP Windows setup';choose.textContent='Choose WanGP installation…';close.textContent='Cancel';
  choose.onclick=async()=>{dialog.close();setup.disabled=true;status.textContent='Checking WanGP and NVIDIA CUDA…';try{update(await pywebview.api.supratex_connect())}catch(error){status.textContent=String(error)}finally{setup.disabled=false}};
  close.onclick=()=>dialog.close();dialog.onclose=()=>dialog.remove();dialog.append(title,description,link,choose,close);document.body.append(dialog);dialog.showModal();
 };
 const readStatus=()=>pywebview.api.supratex_status(allowSetup).then(update).catch(error=>{status.textContent=String(error)});
 if(window.pywebview?.api?.supratex_status)readStatus();else window.addEventListener('pywebviewready',readStatus,{once:true});
 document.addEventListener('taskfinished',function finished(event){
  if(!root.isConnected){document.removeEventListener('taskfinished',finished);return}
  if(['downloads','recommended-models'].includes(event.detail.section))readStatus();
 });
 return root;
};
window.studioTextureAppearance=function(){
 const root=document.createElement('div'),frontLabel=document.createElement('label'),front=document.createElement('select'),matteLabel=document.createElement('label'),matte=document.createElement('input');
 root.className='post-settings-grid';frontLabel.textContent='Side shown in the reference photo';
 for(const [value,label] of [[0,'Front (+Z)'],[-90,'Right (+X)'],[180,'Back (−Z)'],[90,'Left (−X)']])front.add(new Option(label,value));
 front.value=localStorage.studioTextureFront||'0';front.onchange=()=>{localStorage.studioTextureFront=front.value};
 matte.type='checkbox';matte.setAttribute('role','switch');matte.checked=localStorage.studioTextureMatte!=='false';matte.onchange=()=>{localStorage.studioTextureMatte=String(matte.checked)};
 matteLabel.className='three-texture-label';matteLabel.append(matte,document.createTextNode('Matte colors · reduce dark shading'));frontLabel.append(front);root.append(frontLabel,matteLabel);
 const sampleLabel=document.createElement('label'),sample=document.createElement('select');
 sampleLabel.textContent='UltraTex view resolution';
 sampleLabel.title='Controls the camera views separately from the final texture size.';
 for(const [value,name] of [['','Auto'],['384','384 px · Preview'],['512','512 px · Fast'],['768','768 px'],['1024','1024 px · Detail']]){
  sample.append(new Option(name,value));
 }
 sample.value=localStorage.studioUltraTexViewResolution||'';
 sample.onchange=()=>{localStorage.studioUltraTexViewResolution=sample.value};
 sampleLabel.append(sample);root.append(sampleLabel);
 root.read=()=>({texture_front:Number(front.value),texture_matte:matte.checked,
  ultratex_view_resolution:Number(sample.value)||null});return root;
};
window.studioPaintControl=function(onChange=()=>{}){
 const root=document.createElement('div'),label=document.createElement('label'),toggle=document.createElement('input'),title=document.createElement('strong'),note=document.createElement('small'),link=document.createElement('a'),connect=document.createElement('button'),weights=document.createElement('a');
 root.hidden=true;label.className='three-texture-label';toggle.type='checkbox';toggle.setAttribute('role','switch');toggle.disabled=true;
 title.textContent='Use Hunyuan3D Paint 2.1';label.append(toggle,title);root.append(studioOptionRow(label),note,connect,link,weights);
 note.setAttribute('role','status');connect.type='button';connect.textContent='Connect Paint 2.1 weights';
 link.textContent='Model license';link.href='https://huggingface.co/tencent/Hunyuan3D-2.1/blob/0b94677654c57bb9a6b6845cd7b704ccf551d327/LICENSE';link.target='_blank';link.rel='noreferrer';
 weights.textContent=' | Checkpoints';weights.href='https://huggingface.co/DeepBeepMeep/3D/tree/a5bb484b6ea432cdc30d1e0f74d9a2b4c4548ac9';weights.target='_blank';weights.rel='noreferrer';
 let accepted=false;
 const status=info=>{
  toggle.disabled=!info.ready;
  if(!info.ready){toggle.checked=false;accepted=false}
  connect.hidden=!!info.ready||!info.connected;
  note.textContent=info.ready?'Paints your mesh from the reference photo. PBR, 2048 px.':info.connected?'Connect the 5.6 GB Paint 2.1 INT8 weights folder.':'Set up or connect WanGP using the SUPRA-Tex controls first.';
  onChange(toggle.checked);
 };
 toggle.onchange=()=>{
  if(toggle.checked&&!accepted){
   accepted=window.confirm('Do you accept the Tencent Hunyuan3D 2.1 Community License for this use? It excludes the EU, United Kingdom and South Korea, including generated outputs, and has use and redistribution restrictions. Review the Model license link first. Paint 2.1 uses a local WanGP runtime.');
   if(!accepted)toggle.checked=false;
  }
  onChange(toggle.checked);
 };
 root.read=()=>!root.hidden&&toggle.checked&&accepted&&!toggle.disabled;
 root.choose=()=>{if(root.hidden||toggle.disabled)return false;toggle.checked=true;toggle.onchange();return root.read()};
 root.set=value=>{if(!value){toggle.checked=false;accepted=false}};
 root.compatible=value=>{root.hidden=!value;if(!value)root.set(false)};
 const refresh=()=>pywebview.api.paint_status().then(status).catch(error=>{note.textContent=String(error)});
 connect.onclick=async()=>{try{status(await pywebview.api.paint_connect())}catch(error){note.textContent=String(error)}};
 if(window.pywebview?.api?.paint_status)refresh();else window.addEventListener('pywebviewready',refresh,{once:true});
 document.addEventListener('taskfinished',function installed(event){if(!root.isConnected){document.removeEventListener('taskfinished',installed);return}if(['downloads','recommended-models'].includes(event.detail.section))refresh()});
 return root;
};
window.reviewGameAssetTexSetup=async function(report=()=>{}){
 const origin=document.activeElement;
 const e=(t,x)=>{const n=document.createElement(t);if(x!=null)n.textContent=x;return n};
 const modal=e('dialog');modal.className='studio-dialog';const status=e('p','Checking GameAsset requirements...');status.setAttribute('role','status');
 const close=e('button','Close');close.onclick=()=>modal.close();close.type='button';
 modal.append(e('h2','Review GameAsset-Tex 4B setup'),status,close);document.body.append(modal);modal.onclose=()=>modal.remove();modal.showModal();
 try{
  const p=await pywebview.api.gameasset_tex_plan();if(!modal.open)return;
  const info=e('div'),source=e('a','Publisher node pack (MIT)'),weights=e('a','Publisher model weights (Apache-2.0)');
  source.href=p.node_repo;weights.href=p.publisher;for(const a of [source,weights]){a.target='_blank';a.rel='noopener noreferrer';}
  info.append(e('h3','Safety and storage preflight'),e('p',p.notice),e('p','Missing file download estimate: '+(p.download_bytes/1e9).toFixed(2)+' GB | Free storage: '+(Number(p.storage_free_bytes||0)/1e9).toFixed(2)+' GB'));for(const reason of p.safety||[])info.append(e('p',reason));info.append(source,e('p','Pinned node revision: '+p.node_revision),weights);
  if(p.runtime){info.append(e('h3','Isolated Triton runtime'),e('p',p.runtime.message),e('p',p.runtime.notice),e('p','Runtime package download: '+(Number(p.runtime.download_bytes||0)/1e6).toFixed(1)+' MB (included in total above).'));for(const pkg of p.runtime.packages||[]){const a=e('a',pkg.name);a.href=pkg.publisher;a.target='_blank';a.rel='noopener noreferrer';info.append(a,e('p',(pkg.size/1e6).toFixed(1)+' MB | '+pkg.license+' | SHA-256 '+pkg.sha256));}}
  for(const f of p.files)info.append(e('p',f.filename+' | '+f.folder+'/'+(f.slot||f.filename)+(f.original_conflict?' (original conflicting file preserved)':'')+' | '+(f.size/1e9).toFixed(2)+' GB | '+(f.present?'File detected; verify checksum':'Missing')+' | '+f.license),e('small',f.repo+' @ '+f.revision+' | SHA-256 '+f.sha256));
  const review=e('details');review.append(e('summary','Pinned executable node files and checksums'));for(const file of p.node_files)review.append(e('p',file.name+' | '+file.sha256));info.append(review);
  const label=e('label'),approve=e('input');approve.type='checkbox';label.append(approve,' I accept the listed licenses and approve these exact weights, executable node files, and listed isolated runtime packages.');
  const run=e('button',p.runtime?.repair?'Repair verified GameAsset runtime':'Install verified GameAsset files and requirements');run.className='primary';run.type='button';run.disabled=true;approve.onchange=()=>run.disabled=!approve.checked||p.approvable===false;
  run.onclick=async()=>{run.disabled=true;try{status.textContent=await pywebview.api.gameasset_tex_install(approve.checked,approve.checked&&!!p.runtime?.requires_install);if(/started|added to tasks/i.test(status.textContent))window.studioTrackInlineInstall?.('gameasset-tex-install','GameAsset-Tex 4B',origin,'gameasset','gameasset-tex-install');report(status.textContent);approve.disabled=true;}catch(error){status.textContent=String(error);run.disabled=!approve.checked}};
  modal.insertBefore(info,status);modal.insertBefore(label,status);modal.insertBefore(run,close);status.textContent=p.message+(p.approvable===false?' Setup blocked until storage, existing pack, backend and runtime compatibility checks pass.':'');
 }catch(error){status.textContent=String(error)}
};
window.ultratexControls=function({simple=false,scope='mesh',compact=false,hi3dEnabled=simple,allowSetup=false,onChange=()=>{}}={}){
 const create=(tag,text)=>{const node=document.createElement(tag);if(text)node.textContent=text;return node};
 const element=create('div'),advanced=create('div'),row=create('div');
 element.className=simple?'three-texture':'post-subsection';row.className='post-settings-grid';advanced.append(row);
 function field(label,options,parent=row){const wrapper=create('label',label),select=create('select');for(const [value,title] of options)select.add(new Option(title,value));wrapper.append(select);parent.append(wrapper);return select}
 const printToggle=create('input');printToggle.type='checkbox';printToggle.setAttribute('role','switch');
 const printLabel=create('label');printLabel.className='three-texture-label';printLabel.append(printToggle,create('strong','Optimize for 3-D printing'));
 const targetLabel=create('label','Print triangle target'),target=create('input'),targetValue=create('output');target.type='range';target.min=10000;target.max=2000000;target.step=10000;target.value=localStorage['studio-print-target-'+scope]||200000;
 const printUpdate=()=>{targetLabel.hidden=!printToggle.checked;targetValue.textContent=Number(target.value).toLocaleString()+' triangles';target.setAttribute('aria-valuetext',targetValue.textContent)};
 target.oninput=()=>{localStorage['studio-print-target-'+scope]=target.value;printUpdate()};printToggle.onchange=printUpdate;targetLabel.className='post-settings-grid';targetLabel.append(target,targetValue);
 const output=studioSectionCard(create('details'),'Output',true);output.append(studioOptionRow(printLabel),targetLabel);
 const texturing=studioSectionCard(create('details'),'Texturing',true);element.append(output,texturing);printUpdate();
 const hi3d=hi3dEnabled?studioHi3dControl(scope,onChange,allowSetup):null;if(hi3d)texturing.append(hi3d.element);
 const picker=create('div');picker.className='post-settings-grid';
 const choices=[['none','None'],['gguf','UltraTex Low VRAM (GGUF)'],['standard','UltraTex Normal (FP8)'],['supra','SUPRA-Tex']];
 if(simple)choices.push(['paint','Hunyuan3D Paint 2.1']);
 const supportsGameasset=simple&&!scope.startsWith('chat-')&&!!window.pywebview?.api?.gameasset_tex_status;
 if(supportsGameasset)choices.push(['gameasset','GameAsset-Tex 4B']);
 const model=field('Texture model',choices,picker);model.setAttribute('aria-label','Texture model');
 texturing.append(picker);
 const selectionKey='studio-texture-choice-'+scope,useKey='studio-use-ultratex-'+scope,supraKey='studio-use-supratex-'+scope;
 let selected=localStorage[selectionKey]|| (localStorage[supraKey]==='true'?'supra':localStorage[useKey]==='true'?(localStorage.studioUltraTexBackend==='standard'?'standard':'gguf'):'none');
 if(!choices.some(([id])=>id===selected))selected='none';
 let models=[],meshModel='',gameasset=null,paintCompatible=false,changing=false;
 const fixedGeometry=()=>['trellis-native-512','vecshape-native','pixal-wangp-1536'].includes(meshModel);
 const fixedNote=create('p','Fixed Native geometry only. Texture, Hi3D and print preparation can be run separately on the resulting mesh.');fixedNote.className='note';fixedNote.hidden=true;output.append(fixedNote);
 const supra=studioSupraTexControl(scope,()=>{if(!changing){update();onChange()}},allowSetup);
 const supraPanel=create('div');supraPanel.append(supra);texturing.append(supraPanel);supra.querySelector('label')?.setAttribute('hidden','');
 const paint=simple?studioPaintControl(()=>{if(!changing){update();onChange()}}):null,paintPanel=create('div');
 if(paint){paint.querySelector('label')?.setAttribute('hidden','');const approvePaint=create('button','Approve Paint license and enable');approvePaint.type='button';approvePaint.onclick=()=>{paint.choose();update();onChange()};paintPanel.append(paint,approvePaint);texturing.append(paintPanel)}
 const appearance=studioTextureAppearance();advanced.append(appearance);
 const views=field('Texture views',[[6,'6 views (faster)'],[10,'10 views (more coverage)']]);if(simple&&localStorage.ultratexViews==='10')views.value='10';if(simple)views.onchange=()=>{localStorage.ultratexViews=views.value};
 const res=field('Texture resolution',ultratexResolutionOptions),steps=create('input');steps.type='number';steps.min=1;steps.max=50;steps.value=25;
 res.value='1024';rememberUltraTexSetting(res,'studioUltraTexResolution','1024');rememberUltraTexSetting(steps,'studioUltraTexSteps','25');const stepLabel=create('label','Sampling steps');stepLabel.append(steps);row.append(stepLabel);
 if(!simple||compact)texturing.append(advanced);
 const status=create('p');status.className='note';status.setAttribute('role','status');texturing.append(status);
 const install=create('button','Review texture setup');install.type='button';install.hidden=true;texturing.append(install);
 const gameassetPlan=create('button','Review GameAsset-Tex setup');gameassetPlan.type='button';gameassetPlan.hidden=true;texturing.append(gameassetPlan);
 const gameassetRestart=create('button','Start / restart idle image engine');gameassetRestart.type='button';gameassetRestart.hidden=true;texturing.append(gameassetRestart);
 const gameassetCompatible=()=>['pixal','pixal-gguf','trellis','trellis-gguf','trellis-v1','step1x-3d','hy3d20','hy3d21','hy3dmv','hy3dmvturbo'].includes(meshModel);
 const use=()=>['gguf','standard'].includes(selected);
 function update(){
  const fixed=fixedGeometry();texturing.hidden=fixed;printLabel.parentElement.hidden=fixed;targetLabel.hidden=fixed||!printToggle.checked;fixedNote.hidden=!fixed;
  model.value=selected;advanced.hidden=fixed||!use();supraPanel.hidden=selected!=='supra';paintPanel.hidden=selected!=='paint';
  install.hidden=true;gameassetPlan.hidden=selected!=='gameasset'||!!gameasset?.ready;
  gameassetRestart.hidden=selected!=='gameasset'||!!gameasset?.ready||!!gameasset?.runtime_active||!gameasset?.installed||!gameasset?.runtime?.installed;
  if(!gameassetRestart.hidden)gameassetPlan.hidden=true;
  const engine=models.find(row=>row.id==='ultratex-'+selected),available=!!(engine?.installed&&engine.runtime_ready);
  const nativeNote=meshModel==='trellis-gguf'?'Using native TRELLIS.2 materials.':'No additional texture model selected.';
  status.textContent=selected==='none'?nativeNote:use()?(available?'':engine?'Install this UltraTex variant first.':'Checking UltraTex availability...'):selected==='gameasset'?(gameassetCompatible()?(gameasset?.message||'Checking GameAsset-Tex requirements...'):'Choose an explicit compatible mesh model. GameAsset-Tex requires a transparent reference PNG.'):selected==='paint'&&!paintCompatible?'Choose a mesh model compatible with Paint 2.1.':'';
  if(use()&&!available)install.hidden=false;
  if(selected==='gameasset'&&gameasset?.ready)status.textContent=gameasset.message;
  status.hidden=!status.textContent;
 }
 function setChoice(value){
  changing=true;
  try{
   selected=value;supra.set(value==='supra');paint?.set(false);
   if(value==='paint'&&paintCompatible)paint?.choose?.();
   if(value==='paint'&&!paintCompatible)selected='none';
   localStorage[selectionKey]=selected;localStorage[useKey]=String(use());localStorage[supraKey]=String(selected==='supra');
   if(use())localStorage.studioUltraTexBackend=selected;
  }finally{changing=false}
  update();onChange();
 }
 model.onchange=()=>setChoice(model.value);
 install.onclick=()=>chooseUltraTexInstall(selected,value=>setChoice(value),message=>{status.hidden=false;status.textContent=message});
 gameassetPlan.onclick=()=>window.reviewGameAssetTexSetup(message=>{status.hidden=false;status.textContent=message;void refresh()});
 gameassetRestart.onclick=async()=>{gameassetRestart.disabled=true;try{status.hidden=false;const result=await pywebview.api.apply_memory_settings();status.textContent=result;
 if(String(result).includes('restarting'))for(let i=0;i<15&&element.isConnected;i++){await new Promise(resolve=>setTimeout(resolve,3000));await refresh();if(gameasset?.ready||gameasset?.runtime_active)break;}
 }catch(error){status.hidden=false;status.textContent=String(error)}finally{gameassetRestart.disabled=false}};
 async function refresh(){
  try{models=await pywebview.api.pixel_models()}catch(error){status.hidden=false;status.textContent='Could not check UltraTex setup. '+String(error)}
  if(supportsGameasset)try{gameasset=await pywebview.api.gameasset_tex_status()}catch(error){gameasset={ready:false,message:String(error)}}
  if(selected==='supra')supra.set(true);
  update();onChange();
 }
 document.addEventListener('taskfinished',function installed(event){if(!element.isConnected){document.removeEventListener('taskfinished',installed);return}if(['models','recommended-models','downloads','gameasset-tex-install'].includes(event.detail.section))void refresh()});
 if(window.pywebview?.api?.pixel_models)void refresh();else window.addEventListener('pywebviewready',refresh,{once:true});
 // Never restore a previous license acceptance across a new session.
 if(selected==='paint')selected='none';update();
 return {element,advanced,output,
  setMeshModel:value=>{meshModel=value;if(fixedGeometry()){update();return}paintCompatible=['pixal','pixal-gguf','trellis','trellis-gguf','trellis-v1','step1x-3d','hy3d20','hy3d21','hy3dmv','hy3dmvturbo','direct3d-v3'].includes(value);paint?.compatible(paintCompatible);if(selected==='paint'&&!paintCompatible)setChoice('none');else update()},
  paintSelected:()=>!fixedGeometry()&&selected==='paint'&&!!paint?.read(),
  installChoices:()=>fixedGeometry()?{texture:null,addons:[]}:({texture:use()&&models.some(model=>model.id==='ultratex-'+selected&&!(model.installed&&model.runtime_ready))?'pixel-ultratex-'+selected:null,addons:[...(hi3d?.needsInstall()?['hi3d']:[]),...(supra.needsInstall()?['wangp']:[])]}),
  read:()=>{
   if(fixedGeometry())return {};
   if(use()&&!steps.checkValidity())throw Error('Choose 1 to 50 texture sampling steps.');
   if(selected==='supra'&&!supra.read())throw Error('Review and connect SUPRA-Tex first.');
   if(selected==='paint'&&!paint?.read())throw Error('Connect and approve Paint 2.1 first.');
   if(selected==='gameasset'&&(!gameasset?.ready||!gameassetCompatible()))throw Error('Set up GameAsset-Tex, start the shared ComfyUI backend, and select a compatible mesh model.');
   return {optimize_for_3d_printing:printToggle.checked,...(printToggle.checked?{print_target_triangles:Number(target.value)}:{}),...studioSupraTexSettings(),use_hi3d:hi3d?.read()||false,use_ultratex:use(),use_supratex:selected==='supra'&&supra.read(),use_paint:selected==='paint'&&!!paint?.read(),paint_terms:selected==='paint'&&!!paint?.read(),use_gameasset_tex:selected==='gameasset',...appearance.read(),ultratex_backend:use()?selected:(localStorage.studioUltraTexBackend||'gguf'),ultratex_views:Number(views.value),ultratex_resolution:Number(res.value),ultratex_steps:Number(steps.value)};
  }
 };
};


