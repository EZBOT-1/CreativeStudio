/* Simple creation surfaces. Advanced backend controls load only when opened. */
(() => {
 const surfaces={
  voice:{title:'What should the voice say?',hint:'Type the words you want spoken.',example:'Welcome. Let’s make something wonderful.',button:'Generate speech',advanced:'http://127.0.0.1:7864'},
  music:{title:'Describe your music',hint:'Tell us the mood, style, and instruments. Start with one sentence.',example:'Warm acoustic guitar with soft piano, calm and hopeful, instrumental.',button:'Create music',advanced:'http://127.0.0.1:7865'},
  image:{title:'Describe your image',hint:'Tell us what you want to see.',example:'A small orange cat sitting on a sunny windowsill.',button:'Create image',advanced:'http://127.0.0.1:8188'},
  three:{title:'Turn an image into 3D',hint:'Choose a single photo of the object you want to model.',button:'Generate model',advanced:'http://127.0.0.1:8188'},
  assistant:{title:'What would you like to make?',hint:'Describe an object. Choose a prompt writer, image model and 3D model.',example:'Make a playful cat figurine.',button:'Create image → 3D',advanced:'http://127.0.0.1:8188'}
 };
 let imageReference=null;
 const imageSessions=new Set();let pollingImages=false;
 let imageController=null,imageActions=null,rendered=null,currentKind='voice',surfaceOpenedAt=0;
 const el=(tag,text,cls)=>{const e=document.createElement(tag);if(text)e.textContent=text;if(cls)e.className=cls;return e};
 function surface(kind,multiview=false){
  const s=multiview?{...surfaces.three,title:'Create 3D from multiple angles',hint:'Add a view sheet or separate photos of the same object.'}:surfaces[kind];imageController=null;imageActions=null;currentKind=kind;page.dataset.kind=kind;frame.hidden=true;page.hidden=false;page.replaceChildren();page.scrollTop=0;rendered=null;surfaceOpenedAt=Date.now()/1000;
  if(kind!=='three')page.append(el('div','CREATE · '+kind.toUpperCase(),'eyebrow'));
  page.append(el('h1',s.title),el('p',s.hint));
  const card=el('div',null,'card'),input=el('textarea');input.rows=4;input.placeholder=s.example;input.id='simple-prompt';input.value='';localStorage.removeItem('prompt-'+kind);const draftScope='workspace:'+kind+(multiview?':multiview':'');const remember=(key,control)=>window.studioDraft.bind(draftScope,key,control);if(kind!=='three')remember('prompt',input);let lastRequest='';
  const modelRow=el('div',null,'model-chooser');card.append(modelRow,input);const selectedModels={};
  const modelEntries={};
  const fixedGeometry=()=>['trellis-native-512','vecshape-native','pixal-wangp-1536'].includes(selectedModels.mesh);
  let meshWorkflow;
  const adapter=role=>modelEntries[selectedModels[role]]?.adapter;
  const aceControls=()=>!['transformers-music','diffusers-audio'].includes(adapter('music'));
  const voiceReference=()=>adapter('voice')!=='transformers-tts';
  const breezeControls=()=>selectedModels.voice==='voice_breeze'||(!selectedModels.voice||!['voice_qwen','voice_breeze'].includes(selectedModels.voice)&&!['transformers-tts','qwen-tts'].includes(adapter('voice')));
  const displayControl=(row,on)=>{row.hidden=!on;row.style.display=on?'':'none';for(const node of row.querySelectorAll('input,select,textarea,button'))node.disabled=!on};
  const adaptiveIds=new Set(['trellis-gguf','pixal-gguf','trellis','pixal','hy3d20','hy3d21','direct3d-v3']);
  let recipeCard,adaptive,profile,recipeDisplay,recipeExport,recipeTicket=0;
  function syncRecipe(){
   if(!recipeCard)return;
   const id=selectedModels.mesh,auto=id==='auto';
   recipeCard.hidden=!auto&&(!adaptiveIds.has(id)||nativeSetups.has(id)||missingModels.has(id));
   adaptive.disabled=auto;
   adaptive.checked=auto||localStorage.studioAdaptive3d==='true';
   profile.disabled=!adaptive.checked;
   recipeDisplay.replaceChildren();
   recipeExport.hidden=true;
   recipeTicket++;
  }
  const qwenImageId='template-pixel-image-qwen21',nemotronId='template-nemotron-labs-image-30b-a3b';
  const missingModels=new Map();
  const nativeSetups=new Map();
  const installedPickers=new Set();
  let missingSections=[];
  const installInfo=el('p',null,'note');installInfo.hidden=true;card.append(installInfo);
  let catalogRequest;let imagePicker,editReference;
  const nativeSizes={image:1024,dream8:512,dreamxl:1024,sdxlturbo:512,sdturbo:512,'template-pixel-image-qwen21':1024};
  const sizeWarning=el('p',null,'note');sizeWarning.hidden=true;
  function sizeHint(){const native=nativeSizes[selectedModels.image];sizeWarning.hidden=!native||Number(resolution.value)>=native*.7;if(!sizeWarning.hidden)sizeWarning.textContent='Below this model’s usual '+native+' × '+native+' size. Detail may be reduced.';}
  function missingSelection(){return Object.values(selectedModels).map(id=>missingModels.get(id)).find(Boolean)}
  function directSelection(){
   return selectedModels.mesh==='direct3d-v3'?directCoarse?.selectedOptions[0]:null;
  }
  function meshInstallChoices(){
   const mesh=missingModels.get(selectedModels.mesh);
   const {texture,addons}=selectedModels.mesh==='direct3d-v3'?{addons:[]}:ultra?.installChoices()||{addons:[]};
   return {models:[mesh?.id,texture,directSelection()?.dataset.download].filter(Boolean),addons};
  }
  function updateImageAction(){
   const model=missingSelection();
   if(kind==='three')shapePanel?.selectModel(selectedModels.mesh);
   if(directSettings)directSettings.hidden=selectedModels.mesh!=='direct3d-v3';
   if(directFinish)directFinish.disabled=!!ultra?.paintSelected?.();
   if(kind==='three'&&!nativeSetups.has(selectedModels.mesh)){
    const {models,addons}=meshInstallChoices();
    const picked=directSelection(),action=picked?.dataset.action;
    const installing=!!(models.length||addons.length||action);
    if(meshExportRow)meshExportRow.hidden=!selectedModels.mesh?.includes('image-to-gaussian-splat');
    if(prepareReference)prepareReference.row.hidden=fixedGeometry();
    if(meshWorkflow)meshWorkflow.disabled=fixedGeometry();
    const editor=!fixedGeometry()&&prepareReference?.toggle.checked&&prepareReference.models.find(model=>model.id===prepareReference.select.value);
    run.textContent=installing?'Install':editor&&!editor.installed?'Install image editor':s.button;
    installInfo.hidden=!installing;
    if(installing)installInfo.textContent='Installs the selected model and checked add-ons together.';
    if(action){
     run.textContent=action==='install'?'Install model':action==='shape'?'Open 3D engines':'Set up model';
     installInfo.textContent=action==='shape'?'Generate a mesh with this engine once to verify its runtime before refinement.':
       action==='install'?'Install '+picked.textContent+' to use it with Direct3D.':'Set up '+picked.textContent+' before refinement.';
    }
    syncMeshAction();
    return;
   }
   if(nativeSetups.has(selectedModels.mesh)){
    const trellis=selectedModels.mesh==='trellis-v1';
    if(shapePanel?.engines[selectedModels.mesh]){run.textContent='Set up '+nativeSetups.get(selectedModels.mesh);installInfo.hidden=false;installInfo.textContent='Install or verify the model files using 3D engines.';syncMeshAction();return;}
    run.textContent=(trellis?'Install ':'Set up ')+nativeSetups.get(selectedModels.mesh);
    installInfo.hidden=false;
    installInfo.textContent=trellis?'Creative Studio installs the Windows CUDA runtime for you. The first generation downloads model weights.':
     'Select a trusted local source folder with its configured Windows CUDA environment. The first generation can download model files.';
    syncMeshAction();return;
   }
   if(kind==='assistant'&&model){
    run.textContent='Install selected model';
    installInfo.hidden=false;installInfo.textContent=model.name+' needs installation.';
    return;
   }
   if(kind==='assistant'&&!model){
    installInfo.hidden=true;
    run.textContent=Number(variantCount?.value)===1?'Create image and 3D model':'Create image options';
    return;
   }
   run.textContent=model?(kind==='three'?'Install':'Install and run'):s.button;
   installInfo.hidden=!model;
   if(model)installInfo.textContent=(model.download_bytes/1e9).toFixed(2)+' GB download · '+(model.vram_requirement?.label||'VRAM estimate unavailable');
  }
  async function chooser(label,ids,key,defaultId){
   const wrap=el('label'),select=el('select');
   wrap.append(el('span',label),select);wrap.dataset.modelPicker='true';
   modelRow.insertBefore(wrap,modelRow.querySelector('.three-texture'));
   select.setAttribute('aria-label',label);if(kind==='image')imagePicker=select;
   try{
    const category={voice:'TTS',music:'Music',image:'Images',mesh:'3D',assistant:'LLMs'}[key];
    const rows=key==='assistant'?await pywebview.api.creative_languages():await pywebview.api.installed_models(category,multiview,key==='mesh'&&!multiview);
    if(kind==='assistant'&&key==='mesh'){
     // These fixed geometry-only adapters belong to the dedicated 3D reference workspace.
     for(let i=rows.length-1;i>=0;i--)if(['trellis-native-512','vecshape-native','pixal-wangp-1536'].includes(rows[i].id))rows.splice(i,1);
     const shapes=await pywebview.api.shape_info().catch(()=>({}));
     for(const [id,m] of Object.entries(shapes)){
      const admission=window.shapeModelAdmission(m);rows.push({id,name:m.name,shapeSetup:admission.setup,shapeBlocked:admission.blocked,shapeReason:admission.reason});
     }
    }if(!card.isConnected)return;
    if(kind==='three'&&key==='mesh'&&!multiview&&pywebview.api.native_3d_profiles){
     try{const admission=await pywebview.api.native_3d_profiles();if(!card.isConnected)return;
      const unavailable=(admission.models||[]).filter(row=>!row.ready);
      if(admission.mode==='native'&&unavailable.length){const note=el('p',unavailable.map(row=>row.name+': '+row.message).join(' '));note.className='note';wrap.append(note)}
     }catch(error){console.warn('Could not check Native 3D profiles',error)}
    }
    if(rows.some(row=>!row.setup_required&&!row.shapeSetup&&!row.shapeBlocked))installedPickers.add(key);
    if(key!=='assistant'){
     const catalog=await (catalogRequest??=pywebview.api.catalog_models().catch(error=>{
      console.warn('Could not load installable models',error);return [];
     }));if(!card.isConnected)return;
     const imageChoices=[nemotronId,'template-pixel-image-klein-gguf','template-pixel-image-klein-fp8',qwenImageId,'image','sdxlturbo','dreamxl','dream8','sdturbo'];
     const supported=catalog.filter(model=>model.category===category&&!model.blackwell_only&&!model.installed&&model.install_enabled&&!model.hardware_blocked&&
      (key==='mesh'?(multiview?model.id==='template-3d-pixal3d-multi-views'||model.pixel_id==='trellis-gguf'||['hy3dmv','hy3dmvturbo'].includes(model.legacy_id):
       model.id==='triposr'||['pixal','trellis','hy3d20','hy3d21','template-3d-idol-image-to-gaussian-splat','template-3d-triposplat-image-to-gaussian-splat'].includes(model.legacy_id)||['pixal-gguf','trellis-gguf'].includes(model.pixel_id)):
       key==='image'?(imageChoices.includes(model.legacy_id)||model.legacy_id?.startsWith('template-')||(!model.legacy_id&&model.can_run_in_app)):
       ids.includes(model.legacy_id)||(!model.legacy_id&&model.can_run_in_app)));
     const options=kind==='image'?supported.sort((a,b)=>imageChoices.indexOf(a.legacy_id)-imageChoices.indexOf(b.legacy_id)):
      supported;
     for(const model of options){
      const id=multiview&&model.id==='template-3d-pixal3d-multi-views'?'pixal':model.pixel_id||model.legacy_id||'catalog:'+model.id;
      if(rows.some(row=>row.id===id))continue;
      missingModels.set(id,model);
      rows.push({id,name:model.name+' · install required',entry:model});
     }
    }
    if(kind==='three'&&shapePanel){
     const shapes=await pywebview.api.shape_info().catch(()=>({}));
     if(!card.isConnected)return;
     for(const [id,name] of Object.entries(shapePanel.engines)){
      if(rows.some(row=>row.id===id))continue;
      const admission=window.shapeModelAdmission(shapes[id]);
      rows.push({id,name,shapeSetup:admission.setup,shapeBlocked:admission.blocked,shapeReason:admission.reason});
      if(admission.ready)installedPickers.add(key);
     }
    }
    for(const model of rows){
     if(model.setup_required)nativeSetups.set(model.id,model.name);
     if(model.shapeSetup)nativeSetups.set(model.id,model.name);
     if(key!=='assistant'&&!ids.includes(model.id)&&key!=='mesh'&&!(key==='image'&&model.id.startsWith('template-'))&&!((key==='image'||['voice','music'].includes(kind))&&model.id.startsWith('catalog:')))continue;
     const name=model.id===qwenImageId&&!missingModels.has(model.id)?'Qwen-Image 2.1':model.name;
     if([...select.options].some(option=>option.value===model.id))continue;
     const option=el('option',model.shapeBlocked?name+' - unsupported GPU':nativeSetups.has(model.id)&&(kind==='three'||kind==='assistant')?name+' - setup required':name);option.value=model.id;if(model.shapeBlocked){option.disabled=true;option.title=model.shapeReason;}select.append(option);
     if(model.entry)modelEntries[model.id]=model.entry;
     if(model.direct3d_options&&directSettings){
      const choices=model.direct3d_options;
      let sources;
      try{sources=await pywebview.api.direct_sources()}
      catch(error){console.warn(error);sources=choices.coarse.map(key=>({name:key,key,action:'',download:''}))}
      directCoarse.replaceChildren();
      const available=el('optgroup'),install=el('optgroup'),setup=el('optgroup');
      available.label='Installed';install.label='Available to install';setup.label='Setup or verification needed';
      for(const row of sources){
       const option=new Option(row.name,row.key);
       option.dataset.action=row.action;option.dataset.download=row.download;
       option.disabled=row.action==='unavailable';
       if(option.disabled){option.title=row.reason||'Setup required';option.textContent+=' · '+option.title}
       (row.action==='install'?install:row.action?setup:available).append(option);
      }
      for(const group of [available,install,setup])if(group.children.length)directCoarse.append(group);
      const preferred=localStorage.studioDirect3DCoarse||choices.coarse[0];
      const options=[...directCoarse.options].filter(option=>!option.disabled);
      const chosen=options.find(option=>option.value===preferred)||
       options.find(option=>!option.dataset.action&&option.value.split('-')[0]===preferred?.split('-')[0])||options[0];
      if(chosen)directCoarse.value=chosen.value;
      choices.coarse=sources.filter(row=>!row.action).map(row=>row.key);
      directClay.checked=choices.clay&&localStorage.studioDirect3DClay!=='false';
      clayInstall.hidden=choices.clay;
     }
    }
    let installSelected;
    if(kind==='image'||kind==='assistant'||(kind==='three'&&!multiview)){
     for(const [label,isDownload] of [['Installed',false],['Available to install',true]]){
      const group=el('optgroup');group.label=label;
      for(const option of [...select.children]){
       if(option.tagName==='OPTION'&&(missingModels.has(option.value)||nativeSetups.has(option.value))===isDownload)group.append(option);
      }
      if(group.children.length)select.append(group);
     }
    }
    if(kind==='image'||kind==='assistant'){
     installSelected=el('button','Install selected '+label.toLowerCase());
     installSelected.type='button';installSelected.hidden=true;
     installSelected.onclick=async()=>{
      const model=missingModels.get(select.value);
      if(nativeSetups.has(select.value)){
       if(select.value==='direct3d-v3')return window.reviewDirect3DInstall(message=>feedback.textContent=message);
       if(select.value==='step1x-3d')return run.click();
       return window.shapeManagerButton().click();
      }
      if(!model)return;
      installSelected.disabled=true;
      try{await installAndRun(model,message=>{feedback.textContent=message},()=>{refreshInstalled({detail:{section:'models'}})})}
      catch(error){feedback.textContent=String(error)}
      finally{installSelected.disabled=false}
     };
     wrap.after(installSelected);
     installSelected.dataset.modelPicker='true';
    }
    const storageKey='model-'+(multiview?'multiview':kind)+'-'+key;
    const preferred=defaultId;
    const ready=[...select.options].filter(o=>!o.disabled&&!missingModels.has(o.value)&&!nativeSetups.has(o.value));
    const prior=localStorage[storageKey];
    const saved=(prior&&prior!=='auto'&&[...select.options].some(o=>!o.disabled&&o.value===prior)&&(!window.studioSimpleActive?.()||ready.some(o=>o.value===prior))?prior:null)||(ready.some(o=>o.value===preferred)?preferred:ready[0]?.value||preferred);
    select.value=[...select.options].some(option=>!option.disabled&&option.value===saved)?saved:([...select.options].find(option=>!option.disabled)?.value||'');
    if(kind==='three'&&!multiview&&prior==='auto')localStorage[storageKey]=select.value;
    if(!select.options.length){
     const option=el('option','No compatible model installed');option.value='';select.append(option);select.disabled=true;
    }
    function choose(){
     selectedModels[key]=select.value;
     if(key==='mesh'){ultra?.setMeshModel(select.value);syncRecipe()}
     if(installSelected)installSelected.hidden=!missingModels.has(select.value)&&!nativeSetups.has(select.value);
     if(kind==='image'&&resolution){const desired=localStorage['image-size-'+select.value]||nativeSizes[select.value]||1024;resolution.value=String(desired);sizeHint();}
     if(key==='mesh'&&kind==='three')imageInput.setModel(select.value);
     advanced.dispatchEvent(new Event('modelchange'));
     updateImageAction();if(kind==='image')imageController?.enable();
    }
    select.onchange=()=>{localStorage[storageKey]=select.value;choose()};
    choose();
   }catch(error){
    console.error('Could not load '+label,error);
    select.replaceChildren(el('option','Could not load models'));select.disabled=true;
    const retry=el('button','Retry loading models');retry.type='button';
    retry.onclick=()=>{catalogRequest=null;wrap.remove();chooser(label,ids,key,defaultId).then(()=>{
     syncModelActions();
    })};
    wrap.append(retry);
   }
  }
  const ready=async()=>{const pending=[];if(kind==='voice')pending.push(chooser('Model',['voice_qwen','voice_breeze'],'voice','voice_qwen'));else if(kind==='music')pending.push(chooser('Model',['music'],'music','music'));else{if(kind==='assistant')pending.push(chooser('Assistant model',['llm'],'assistant','llm'));if(kind!=='three')pending.push(chooser('Image model',['image','dream8','dreamxl','sdxlturbo','sdturbo'],'image','image'));if(kind==='three'||kind==='assistant')pending.push(chooser('3D model',['pixal','trellis'],'mesh','pixal'))}await Promise.all(pending);syncModelActions();try{const refs=await pywebview.api.selected_references();for(const key of ['voice','music']){const label=document.querySelector('#'+key+'-reference-name');if(label&&refs[key])label.textContent=refs[key]}}catch(err){}};if(window.pywebview)ready();else window.addEventListener('pywebviewready',ready,{once:true});
  function syncModelActions(){const needed=kind==='assistant'?['assistant','image','mesh']:kind==='three'?['mesh']:kind==='image'?['image']:[kind];missingSections=needed.filter(key=>!installedPickers.has(key)).map(key=>({mesh:multiview?'multiview':'three',assistant:'chat'}[key]||key));run.disabled=!missingSections.length&&!needed.every(key=>selectedModels[key]);if(kind==='three'){run.dataset.modelReady=String(!run.disabled);syncMeshAction()}if(kind==='image')imageController?.enable();modelRow.querySelector('[data-model-help]')?.remove();if(!needed.every(key=>selectedModels[key])){const get=el('button','Get models for this section','primary');get.onclick=()=>window.openRecommendedModels(missingSections);get.dataset.modelPicker='true';get.dataset.modelHelp='true';modelRow.append(get)}}
  const refreshInstalled=event=>{if(!card.isConnected){document.removeEventListener('taskfinished',refreshInstalled);return}if(['models','recommended-models','direct3d-install','trellis-v1'].includes(event.detail.section)||(event.detail.section==='three'&&/ (?:install|sandbox)$/.test(event.detail.title||''))){catalogRequest=null;missingModels.clear();nativeSetups.clear();installedPickers.clear();modelRow.querySelectorAll('[data-model-picker]').forEach(node=>node.remove());for(const key of Object.keys(selectedModels))delete selectedModels[key];ready()}};document.addEventListener('taskfinished',refreshInstalled);
  let duration,lyrics,printToggle,simplifyToggle,transcript,instruction,resolution,seed,variantCount,referenceStrength,uploaded=false;
  let songReferenceRow,songLengthHint,lyricsRow,referenceInfluenceRow,voiceReferenceRow,voiceDetailRow,songSeedRow;
  if(kind==='assistant'){const row=el('label',null,'variant-count');variantCount=el('select');variantCount.setAttribute('aria-label','Number of image options');for(let n=1;n<=8;n++){const o=el('option',n+' image'+(n===1?'':'s'));o.value=n;variantCount.append(o)}variantCount.value=localStorage.assistantVariants||'3';variantCount.onchange=()=>localStorage.assistantVariants=variantCount.value;row.append(el('span','Image options to choose from'),variantCount);card.insertBefore(row,input)}
  if(kind==='music'){const row=el('div',null,'actions');row.append(el('label','Song length (seconds)'));duration=el('input');duration.type='number';duration.min=10;duration.max=180;duration.value=localStorage.songLength||30;duration.setAttribute('aria-label','Song length in seconds');duration.onchange=()=>localStorage.songLength=duration.value;songLengthHint=el('span','10-180 seconds','note');row.append(duration,songLengthHint);card.insertBefore(row,input)}
  if(kind==='music'){const row=el('div',null,'actions'),choose=el('button','Choose reference song'),clear=el('button','×'),name=el('span','No reference song selected','note');name.id='music-reference-name';choose.onclick=async()=>name.textContent=await pywebview.api.choose_music_reference();clear.onclick=async()=>name.textContent=await pywebview.api.clear_music_reference();row.append(choose,clear,name);songReferenceRow=row;card.append(row)}
  let transcriptionModel;
  if(kind==='voice'){const row=el('div',null,'actions'),pick=el('button','Choose reference voice','primary'),name=el('span','No reference selected','note');name.id='voice-reference-name';pick.onclick=async()=>name.textContent=await pywebview.api.choose_reference(transcriptionModel.value);row.append(pick,name);voiceReferenceRow=row;card.append(row)}
  if(kind==='assistant'){const label=el('div',null,'actions');printToggle=el('input');printToggle.type='checkbox';printToggle.setAttribute('role','switch');printToggle.checked=localStorage.printFriendly==='true';printToggle.onchange=()=>localStorage.printFriendly=String(printToggle.checked);simplifyToggle=el('input');simplifyToggle.type='checkbox';simplifyToggle.setAttribute('role','switch');simplifyToggle.checked=localStorage.simplifyPrint==='true';const simplifyLabel=el('label',null,'actions');simplifyLabel.style.margin='0 0 0 20px';simplifyLabel.append(simplifyToggle,el('span','Simplify 3D mesh to 200k triangles'));simplifyLabel.hidden=!printToggle.checked;const previous=printToggle.onchange;printToggle.onchange=()=>{previous();simplifyLabel.hidden=!printToggle.checked};simplifyToggle.onchange=()=>localStorage.simplifyPrint=String(simplifyToggle.checked);const printLabel=el('label',null,'actions');printLabel.style.margin='0';printLabel.append(printToggle,el('span','Prepare for 3D printing'));label.append(printLabel,simplifyLabel);card.append(label,el('p','Image prompt only: favor thick connected parts, simple shapes, a stable base, and fewer tiny details or floating pieces. This does not repair the mesh or guarantee printability.','note'))}
  let imageInput;
  if(kind==='three'){input.hidden=true;imageInput=imageViews(multiview,!multiview);card.insertBefore(imageInput,modelRow);modelRow.classList.add('three-model-row')}
  let musicSeed;if(kind==='music'){musicSeed=el('input');musicSeed.type='number';musicSeed.min=0;musicSeed.max=4294967295;musicSeed.placeholder='Random';const label=el('label','Seed');label.append(musicSeed);songSeedRow=label;remember('seed',musicSeed);window.studioMarkAdvanced?.(label);card.insertBefore(label,input)}
  const advanced=el('details');advanced.style.marginTop='20px';if(kind==='three')advanced.className='three-settings';advanced.append(el('summary','Advanced'));
  if(kind==='music'){lyrics=el('textarea');lyrics.rows=3;lyrics.placeholder='Optional lyrics — leave empty for instrumental';referenceStrength=el('input');referenceStrength.type='range';referenceStrength.min=0;referenceStrength.max=1;referenceStrength.step=.05;referenceStrength.value=.2;remember('lyrics',lyrics);remember('reference-influence',referenceStrength);lyricsRow=el('label','Lyrics');lyricsRow.append(lyrics);referenceInfluenceRow=el('label','Reference influence - low to high');referenceInfluenceRow.append(referenceStrength);advanced.append(lyricsRow,referenceInfluenceRow)}
  if(kind==='voice'){
   transcript=el('textarea');transcript.rows=2;transcript.placeholder='Reference transcript — filled automatically; review for accuracy';transcript.id='reference-transcript';
   instruction=el('input');instruction.placeholder='Optional Breeze direction, e.g. warm and excited';remember('voice-direction',instruction);
   transcriptionModel=el('select');
   transcriptionModel.append(new Option('Whisper Tiny English','whisper-tiny-en'),new Option('Faster-Whisper Large-v3 Turbo','faster-whisper-turbo'));
   transcriptionModel.value=localStorage.voiceTranscriptionModel==='faster-whisper-turbo'?'faster-whisper-turbo':'whisper-tiny-en';
   const picker=el('label','Transcription model');picker.append(transcriptionModel);
   const transcribe=el('button','Transcribe reference again'),install=el('button','Install Faster-Whisper'),asrStatus=el('p','','note');
   const controls=el('div',null,'actions');controls.append(transcribe,install);
   const transcriptionProgress=el('progress',null,'reference-transcription-progress');
   transcriptionProgress.hidden=true;
   transcriptionProgress.setAttribute('aria-label','Reference transcription in progress');
   asrStatus.setAttribute('role','status');
   const api=()=>pywebview.api;
   let lastTranscript='',turbo=null;
   const refreshInstall=()=>{install.hidden=transcriptionModel.value!=='faster-whisper-turbo'||!!turbo?.installed;install.disabled=!turbo?.install_enabled};
   const checkInstall=async()=>{refreshInstall();if(transcriptionModel.value==='faster-whisper-turbo'){turbo=(await api().catalog_models()).find(row=>row.id==='faster-whisper-turbo');refreshInstall()}};
   const report=async task=>{try{await task()}catch(error){asrStatus.textContent=String(error)}};
   transcriptionModel.onchange=()=>{localStorage.voiceTranscriptionModel=transcriptionModel.value;report(checkInstall)};
   if(window.pywebview)report(checkInstall);else window.addEventListener('pywebviewready',()=>report(checkInstall),{once:true});
   const retry=async()=>{asrStatus.textContent=await api().transcribe_reference(transcriptionModel.value)};
   transcribe.onclick=()=>report(retry);
   install.onclick=()=>report(()=>installAndRun(turbo,message=>asrStatus.textContent=message,async()=>{
    turbo.installed=true;refreshInstall();
    if(card.isConnected&&transcriptionModel.value==='faster-whisper-turbo')await retry();
   }));
   const transcriptLabel=el('label','Reference transcript');transcriptLabel.htmlFor=transcript.id;
   voiceDetailRow=el('div');voiceDetailRow.append(picker,transcriptLabel,transcript,controls,studioProgressTrack(transcriptionProgress,6),asrStatus,el('label','Voice direction'),instruction);advanced.append(voiceDetailRow);
   const asrTimer=setInterval(async()=>{
    if(!card.isConnected){clearInterval(asrTimer);return}
    if(!window.pywebview)return;
    await report(async()=>{
     const a=await api().reference_transcription_status();
     transcriptionProgress.hidden=!a.running;
     const percent=studioProgressPercent(a.overall_percent)??studioProgressPercent(a.stage_percent);
     studioSetProgress(transcriptionProgress,percent,!!a.paused);
     studioLoadingText(asrStatus,a.running&&!a.paused&&percent==null);
     if(a.message&&(a.running||a.model===transcriptionModel.value))asrStatus.textContent=[a.message,a.running&&percent!=null?Math.round(percent)+'%':''].filter(Boolean).join(' · ');
     transcribe.disabled=voiceDetailRow.hidden||!!a.running;
     if(a.text&&a.model===transcriptionModel.value&&a.id!==lastTranscript){transcript.value=a.text;lastTranscript=a.id}
    });
   },800);
  }
  function syncMediaControls(){
   if(kind==='music'){
    const supported=aceControls();
    for(const row of [songReferenceRow,lyricsRow,referenceInfluenceRow,songSeedRow])displayControl(row,supported);
    const max=adapter('music')==='transformers-music'?30:180;
    duration.max=max;songLengthHint.textContent='10-'+max+' seconds';
    duration.value=String(Math.min(max,Math.max(10,Number(localStorage.songLength)||30)));
   }
   if(kind==='voice'){displayControl(voiceReferenceRow,voiceReference());displayControl(voiceDetailRow,breezeControls())}
  }
  advanced.addEventListener('modelchange',syncMediaControls);syncMediaControls();
  if(['image','assistant'].includes(kind)){resolution=el('select');for(const n of [512,768,1024]){const o=el('option',n+' × '+n);o.value=n;resolution.append(o)}seed=el('input');seed.type='number';seed.min=0;seed.placeholder='Random';remember('seed',seed);if(kind==='assistant')remember('image-size',resolution);const grid=el('div',null,'model-chooser');for(const [label,control] of [['Image size',resolution],['Seed',seed]]){const row=el('label');row.append(el('span',label),control);if(control===seed)window.studioMarkAdvanced?.(row);grid.append(row)}(kind==='image'?card.insertBefore(grid,input):advanced.append(grid));if(kind==='image'){card.insertBefore(sizeWarning,input);resolution.onchange=()=>{localStorage['image-size-'+selectedModels.image]=resolution.value;sizeHint()}}}
  let prepareReference=null;
  let shapePanel,meshExportRow,extractMesh,directSettings,directCoarse,directFinish,directClay,clayInstall;

  const simpleTexture=kind==='three'||kind==='assistant';
  const ultra=simpleTexture?ultratexControls({simple:true,scope:multiview?'multiview':kind,allowSetup:kind==='three',onChange:()=>{if(kind==='three')updateImageAction()}}):null;
  if(ultra){modelRow.append(ultra.element);advanced.append(ultra.advanced)}
  if(kind==='three'&&window.shapeControls){
   shapePanel=window.shapeControls(syncMeshAction,multiview);
   modelRow.append(shapePanel);
  }
  if(kind==='three'&&!multiview&&ultra){
   const label=el('label',null,'three-texture-label');
   extractMesh=el('input');extractMesh.type='checkbox';extractMesh.setAttribute('role','switch');extractMesh.checked=localStorage.studioSplatMeshExport!=='false';
   extractMesh.onchange=()=>localStorage.studioSplatMeshExport=String(extractMesh.checked);
   label.append(extractMesh,el('strong','Extract mesh (GLB, beta)'));
   meshExportRow=studioOptionRow(label);meshExportRow.classList.add('studio-splat-export');meshExportRow.hidden=true;
   ultra.output.append(meshExportRow);
  }
  if(simpleTexture&&!multiview&&ultra){
   directSettings=studioSectionCard(el('details'),'Direct3D V3 settings',true);
   directSettings.hidden=true;
   function picker(label,options,storageKey){
    const row=el('label',label),control=el('select');
    for(const [id,name] of options)control.add(new Option(name,id));
    if(options.some(([key])=>key===localStorage[storageKey]))control.value=localStorage[storageKey];
    control.onchange=()=>localStorage[storageKey]=control.value;
    row.append(control);directSettings.append(row);return control;
   }
   directCoarse=picker('Image to 3D model',[],'studioDirect3DCoarse');
   directCoarse.setAttribute('aria-label','Direct3D image to 3D model');
   directCoarse.addEventListener('change',()=>{syncRecipe();updateImageAction()});
   directFinish=picker('Texture engine',[['ultratex','UltraTex'],['supratex','SUPRA-Tex'],['none','Geometry only']],'studioDirect3DFinish');
   const clayLabel=el('label',null,'three-texture-label');directClay=el('input');directClay.type='checkbox';directClay.setAttribute('role','switch');
   directClay.checked=localStorage.studioDirect3DClay!=='false';
   directClay.onchange=()=>localStorage.studioDirect3DClay=String(directClay.checked);
   clayLabel.append(directClay,el('strong','Make a gray clay reference'));
   const clayWorkflow=el('button','Clay workflow');
   clayWorkflow.onclick=()=>window.openWorkflowEditor('direct3d:PixelArtistry_Direct3D_07_Clay_Image');
   clayInstall=el('button','Install clay image model');
   clayInstall.onclick=()=>window.reviewCatalogInstall({id:'pixel-image-qwen21',name:'Qwen-Image 2.1 for clay references'},message=>{feedback.textContent=message});
   const existingMesh=el('button','Refine an existing mesh');
   existingMesh.type='button';
   existingMesh.onclick=()=>window.openDirect3DMeshEditor(directFinish.value);
   const clayTools=el('div',null,'actions');clayTools.append(clayWorkflow,clayInstall,existingMesh);
   directSettings.append(studioOptionRow(clayLabel),el('p','Clay guides shape. UltraTex and SUPRA-Tex use your original color image.','note'),clayTools);
   ultra.output.after(directSettings);
  }
  if(['three','image'].includes(kind)){
   const workflow=el('button','Workflow');if(kind==='three')meshWorkflow=workflow;
   workflow.type='button';
   workflow.onclick=async()=>{
    let id=selectedModels[kind==='three'?'mesh':'image'];
    if(id==='auto'){
     try{id=(await pywebview.api.production_recipe('auto',getSettings())).model}
     catch(error){feedback.textContent=String(error);return}
    }
    const choice=id==='direct3d-v3'?'direct3d:PixelArtistry_Direct3D_01_Default':id==='image'?'sdxl':
     id?.startsWith('template-3d-')?id:id?.replace(/^template-/,'');
    void window.openWorkflowEditor(choice);
   };
   modelRow.before(workflow);
  }
  const presets=el('div',null,'generation-preset-row');card.insertBefore(presets,input);window.studioMarkAdvanced?.(presets);const readSettings=nativeSettings(kind,advanced,presets,selectedModels,modelEntries);
  if(kind==='voice'){
   const updateVoiceAdvanced=()=>{
    const extra=!!voiceDetailRow&&!voiceDetailRow.hidden;
    const native=!window.studioSimpleActive?.()&&[...advanced.querySelectorAll('.native-settings label')].some(row=>!row.hidden&&row.style.display!=='none');
    advanced.hidden=!(extra||native);advanced.style.display=advanced.hidden?'none':'';if(advanced.hidden)advanced.open=false;
   };
   advanced.addEventListener('modelchange',updateVoiceAdvanced);
   document.addEventListener('studioexperiencechange',function voiceAdvancedExperience(){if(!card.isConnected){document.removeEventListener('studioexperiencechange',voiceAdvancedExperience);return}updateVoiceAdvanced()});
   updateVoiceAdvanced();
  }

  let confirmedSource='';
  const getSettings=()=>selectedModels.mesh==='pixal-wangp-1536'?{single_view:true,multiview:false,mesh_resolution:1536,mesh_sampling_steps:12}:({...readSettings(),
   ...(recipeCard&&!recipeCard.hidden&&adaptive.checked&&!ultra?.paintSelected?.()?{adaptive_workflow:true,production_profile:profile.value}:{}),...(kind==='music'&&aceControls()&&!window.studioSimpleActive?.()&&musicSeed.value!==''?{seed:Number(musicSeed.value)}:{}),...ultra?.read(),...(kind==='three'?{multiview,single_view:!multiview}:{}),...(meshExportRow&&!meshExportRow.hidden?{triposplat:{extract_mesh:extractMesh.checked}}:{}),...(selectedModels.mesh==='direct3d-v3'&&directSettings?{direct3d_coarse:directCoarse.value,noncommercial_confirmed:confirmedSource===directCoarse.value&&!!confirmedSource,direct3d_texture:directFinish.value,direct3d_clay:directClay.checked}:{}),print_mode:!!printToggle?.checked,simplify_print_mesh:!!printToggle?.checked&&!!simplifyToggle?.checked});
  if(kind==='three'){
   const tools=el('div',null,'actions');
   if(!multiview){
    recipeCard=studioSectionCard(el('details'),'Adaptive workflow',false);
    recipeCard.classList.add('production-controls');
    const row=el('label',null,'three-texture-label');
    adaptive=el('input');adaptive.type='checkbox';adaptive.setAttribute('role','switch');
    row.append(adaptive,el('span','Adapt to my hardware'));
    adaptive.onchange=()=>{localStorage.studioAdaptive3d=String(adaptive.checked);syncRecipe()};
    const field=el('label','Output profile');
    profile=el('select');
    for(const [id,title] of [['general','General asset'],['detail','High detail'],['printing','3D printing']])profile.add(new Option(title,id));
    if(['general','detail','printing'].includes(localStorage.studio3dProfile))profile.value=localStorage.studio3dProfile;
    profile.onchange=()=>localStorage.studio3dProfile=profile.value;
    field.append(profile);
    const actions=el('div',null,'actions'),review=el('button','Preview workflow');
    recipeExport=el('button','Export recipe');recipeExport.hidden=true;
    review.type=recipeExport.type='button';
    recipeDisplay=el('div',null,'production-preview');recipeDisplay.setAttribute('aria-live','polite');
    let recipe;
    card.addEventListener('change',()=>{recipeTicket++;recipeDisplay.replaceChildren();recipeExport.hidden=true});
    review.onclick=async()=>{
     if(!adaptive.checked){recipeDisplay.textContent='Enable hardware adaptation to preview the selected model.';return}
     const ticket=++recipeTicket;
     recipeDisplay.textContent='Checking installed models…';recipeExport.hidden=true;
     try{
      const plan=await pywebview.api.production_recipe(selectedModels.mesh,getSettings());
      if(ticket!==recipeTicket)return;
      recipe=plan;
      const list=el('ol');
      for(const stage of plan.stages)list.append(el('li',stage));
      recipeDisplay.replaceChildren(el('strong',plan.model+' · '+plan.mode),el('small',plan.hardware.gpu),list);
      if(plan.geometry_resolution)recipeDisplay.append(el('small','Geometry · '+plan.geometry_resolution.replace('_',' ')));
      if(plan.parameters?.native_texture_steps)recipeDisplay.append(el('small','Native texture · '+plan.parameters.native_texture_steps+' steps'));
      if(plan.estimate)recipeDisplay.append(el('small','Estimated '+plan.estimate.seconds+' s from '+plan.estimate.samples+' local runs'));
      for(const note of plan.notes)recipeDisplay.append(el('small',note));
      recipeExport.hidden=false;
     }catch(error){if(ticket===recipeTicket)recipeDisplay.textContent=String(error).replace(/^ValueError: /,'')}
    };
    recipeExport.onclick=async()=>{
     try{await pywebview.api.export_production_recipe(recipe)}
     catch(error){feedback.textContent=String(error)}
    };
    actions.append(review,recipeExport);
    recipeCard.append(studioOptionRow(row),field,actions,recipeDisplay);
    presets.after(recipeCard);syncRecipe();
   }
   const editing=el('button','Open 3D Editing & Post-processing');editing.type='button';editing.onclick=()=>window.studioNavigate('model-edit');
   const workflows=el('details'),list=el('div',null,'actions');workflows.append(el('summary','Other image workflows'),list);
   for(const [id,label] of [['pixel-image-qwen21','Qwen-Image 2.1'],['pixel-image-klein-fp8','FLUX.2 Klein 9B FP8'],['pixel-image-klein-gguf','FLUX.2 Klein 9B GGUF']]){const button=el('button',label);button.type='button';button.onclick=()=>openTemplateStudio(id);list.append(button)}
   tools.append(editing,workflows);advanced.append(tools);
  }
  if(kind==='image')window.studioMarkAdvanced?.(advanced);card.append(advanced);
  const run=el('button',s.button,'primary'),cancel=el('button','Cancel'),actions=el('div',null,'actions');if(kind==='three'||kind==='image')run.disabled=true;cancel.id='cancel-generation';cancel.disabled=true;cancel.onclick=async()=>{feedback.textContent=await pywebview.api.cancel_generation(kind)};actions.append(run,cancel);
  card.append(actions);
  function syncMeshAction(){
   if(kind==='three'){
    const {models,addons}=meshInstallChoices();
    const installing=models.length||addons.length||directSelection()?.dataset.action||nativeSetups.has(selectedModels.mesh);
    run.disabled=run.dataset.working==='true'||!!prepareReference?.starting||(!installing&&(run.dataset.modelReady!=='true'||(!imageInput.hasReference()&&!shapePanel?.hasText())));
    if(prepareReference)prepareReference.select.disabled=!prepareReference.models.length||run.dataset.working==='true';
   }
  }
  if(kind==='three'){
   run.id='studio-mesh-generate';
   imageInput.addEventListener('studio-reference-change',syncMeshAction);
   run.addEventListener('studio-mesh-progress',()=>{if(run.dataset.working==='true')syncMeshAction();else updateImageAction()});
  }
  const status=el('div','Ready','status');status.id='simple-status';status.style.marginTop='20px';const elapsed=el('p','','note');elapsed.id='simple-elapsed';const progress=el('progress'),progressText=el('p','','note');progress.id='simple-progress';progress.max=100;progress.value=0;if(kind==='three')progress.hidden=true;progressText.id='simple-progress-text';card.append(status,progress,progressText,elapsed);
  async function assistantImages(request,settings){
   const writer=selectedModels.assistant;
   if(writer?.startsWith('catalog:')&&!await approveModelRun(modelEntries[writer]))return 'Assistant canceled.';
   if(selectedModels.mesh?.startsWith('blip')&&Number(variantCount.value)===1){
    if(!confirm('BLIP-3D is licensed for non-commercial use only. Continue?'))return 'Canceled.';
    settings.noncommercial_confirmed=true;
   }
   const model=selectedModels.image||'image';
   const adapter=model.startsWith('catalog:');
   if(adapter&&!await approveModelRun(modelEntries[model]))return 'Image generation canceled.';
   return pywebview.api.assistant_images(request,Number(variantCount.value),!!printToggle.checked,model,
    {...settings,assistant_model:writer,approve_writer:writer?.startsWith('catalog:')||false,resolution:Number(resolution.value),seed:window.studioSimpleActive?.()?'':seed.value},selectedModels.mesh||'pixal',adapter);
  }
  if(kind==='assistant'){const gallery=el('div',null,'choice-gallery');gallery.id='assistant-gallery';
   gallery.sendChoice=async index=>{
    const id=selectedModels.mesh,settings=getSettings();
    if(missingModels.has(id)||nativeSetups.has(id))return 'Install the selected 3D model first.';
    if(id?.startsWith('blip')||settings.direct3d_coarse?.startsWith('studio/blip')){
     if(!confirm('Confirm non-commercial use of BLIP-3D?'))return 'Canceled.';
     settings.noncommercial_confirmed=true;
    }
    return pywebview.api.select_assistant_image(index,id,settings);
   };card.append(gallery);const changes=el('textarea');changes.rows=2;changes.id='assistant-changes';changes.placeholder='Describe changes, e.g. make the ears larger and use blue instead';remember('revisions',changes);const revise=el('button','Generate new options with these changes');revise.onclick=async()=>{const request=(input.value||lastRequest)+(changes.value.trim()?'\nRequested changes: '+changes.value:'');feedback.textContent=await assistantImages(request,getSettings())};const revision=el('div');revision.id='assistant-revision';revision.hidden=true;revision.append(changes,revise);card.append(revision)}
  const preview=el('div',null,'stage-preview');preview.id='simple-preview';preview.append(previewInterface()?studioEmptyState(kind,input):el('p','Your result will appear here.','stage-empty'));card.append(preview);const save=el('button','Save result','primary');save.id='simple-save';save.hidden=true;const exportFormat=['three','assistant'].includes(kind)?el('select'):kind==='image'?el('select'):null;if(exportFormat&&kind==='image'){const options=studioImageFormatSelect();exportFormat.replaceChildren(...options.children);exportFormat.dataset.imageFormat='true';exportFormat.title=options.title;exportFormat.setAttribute('aria-label','Image export format');exportFormat.id='simple-export-format';exportFormat.hidden=true;}else if(exportFormat){exportFormat.id='simple-export-format';exportFormat.hidden=true;exportFormat.setAttribute('aria-label','Save 3D format');for(const [value,label] of Object.entries({glb:'GLB · color & rig',glb_static:'GLB · color, no rig',obj:'OBJ · geometry only',stl:'STL · geometry · max 200 mm','3mf':'3MF · colors · max 200 mm',fbx:'FBX · color & rig',ply:'PLY · geometry',blend:'Blender · full scene'})){const option=el('option',label);option.value=value;exportFormat.append(option)}}save.onclick=async()=>{save.disabled=true;if(exportFormat)exportFormat.disabled=true;try{if(kind==='image'){const path=await pywebview.api.save_result_image(kind,exportFormat.value);feedback.textContent=path?'Saved to '+path:'Save canceled.'}else status.textContent=(!exportFormat||exportFormat.hidden)?await pywebview.api.save_result(kind):await pywebview.api.mesh_operation(kind,'export',exportFormat.value)}catch(err){(kind==='image'?feedback:status).textContent=String(err)}finally{save.disabled=false;if(exportFormat)exportFormat.disabled=false}};const saveGroup=el('div',null,'save-model-group');saveGroup.append(save);if(exportFormat)saveGroup.append(exportFormat);if(exportFormat)remember('export-format',exportFormat);card.append(saveGroup);
  if(kind==='three'||kind==='assistant'){const rig=el('button','Open rigging');rig.disabled=true;rig.dataset.resultAction='';rig.onclick=()=>document.querySelector('[data-page=rigging]').click();const view=el('button','Open 3D viewer');view.disabled=true;view.dataset.resultAction='';view.onclick=()=>document.querySelector('[data-page=view]').click();card.append(rig,view)}
  const feedback=el('p','','note');card.append(feedback);
  if(kind==='three'&&!multiview&&ultra){
   const label=el('label',null,'three-texture-label'),toggle=el('input'),select=el('select');
   toggle.type='checkbox';toggle.setAttribute('role','switch');
   label.append(toggle,el('strong','Edit image for best models'));
   select.setAttribute('aria-label','Image editing model');
   select.add(new Option('Loading image editors…',''));select.disabled=true;
   const row=studioOptionRow(label,select);
   row.classList.add('studio-reference-prep');
   ultra.output.children[1].after(row);
   prepareReference={toggle,select,row,models:[]};row.hidden=fixedGeometry();
   remember('prepare-reference',toggle);select.hidden=!toggle.checked;
   toggle.onchange=()=>{select.hidden=!toggle.checked;updateImageAction()};
   select.onchange=()=>{localStorage.studio3dReferenceEditor=select.value;updateImageAction()};
   const refresh=async()=>{
    try{
     const editors=await pywebview.api.reconstruction_image_models();
     if(!row.isConnected)return;
     prepareReference.models=editors;
     const selected=select.value||localStorage.studio3dReferenceEditor;
     select.replaceChildren(...(editors.length?editors.map(model=>
      new Option(model.name+(model.installed?'':' · install required'),model.id)):[new Option('No compatible image editors','')]));
     const textOnly=new Option('Nemotron Labs Image 30B-A3B · Text prompts only','nemotron-unavailable');
     textOnly.disabled=true;
     select.add(textOnly);
     if(editors.some(model=>model.id===selected))select.value=selected;
    }catch(error){
     prepareReference.models=[];
     select.replaceChildren(new Option('Could not load image editors',''));
     console.warn('Could not load reference image editors',error);
    }
    updateImageAction();
   };
   prepareReference.refresh=refresh;
   document.addEventListener('taskfinished',function reload(event){
    if(!row.isConnected){document.removeEventListener('taskfinished',reload);return}
    if(['models','recommended-models','direct3d-install'].includes(event.detail.section))void refresh();
   });
   void refresh();
  }
  run.onclick=async()=>{
   confirmedSource='';
   const sourceChoice=directSelection();
   if(sourceChoice&&!nativeSetups.has(selectedModels.mesh)){
    const action=sourceChoice.dataset.action;
    if(kind==='assistant'&&action==='install')return window.reviewMeshInstall([sourceChoice.dataset.download],[],message=>feedback.textContent=message);
    if(action==='direct')return window.reviewDirect3DInstall(message=>{feedback.textContent=message});
    if(action==='shape')return window.shapeManagerButton().click();
    if(action==='trellis-v1')return window.reviewEngine('trellis-v1');
    if(action==='step1x-3d'){
     try{feedback.textContent=await pywebview.api.configure_native_mesh(action);
      if(feedback.textContent)refreshInstalled({detail:{section:'models'}})}
     catch(error){feedback.textContent=String(error)}
     return;
    }
    if(!action&&sourceChoice.value.startsWith('studio/blip')){
     if(!confirm('BLIP-3D is licensed for non-commercial use only. Confirm non-commercial use?'))return;
     confirmedSource=sourceChoice.value;
    }
   }
   if(kind==='three'&&shapePanel?.engines[selectedModels.mesh]&&!nativeSetups.has(selectedModels.mesh)){
    try{feedback.textContent=await shapePanel.start(selectedModels.mesh,getSettings())}
    catch(e){feedback.textContent=String(e)}
    return;
   }
   if(kind==='three'&&!nativeSetups.has(selectedModels.mesh)){
    const {models,addons}=meshInstallChoices();
    if(models.length||addons.length){
     await window.reviewMeshInstall(models,addons,message=>{feedback.textContent=message});
     return;
    }
   }
   if(nativeSetups.has(selectedModels.mesh)){
    const model=selectedModels.mesh;
    if(['blip512','blip1024','cas4'].includes(model))return window.shapeManagerButton().click();
    if(model==='trellis-v1'){await window.reviewEngine(model);return}
    if(model==='direct3d-v3'){await window.reviewDirect3DInstall(message=>{feedback.textContent=message});return}
    run.disabled=true;
    try{
     const message=await pywebview.api.configure_native_mesh(model);
     if(message){nativeSetups.delete(model);feedback.textContent=message;updateImageAction()}
    }catch(error){feedback.textContent=String(error)}
    finally{run.disabled=false}
    return;
   }
   if(missingSections.length&&!(kind==='assistant'&&missingSelection())&&window.openRecommendedModels){await window.openRecommendedModels(missingSections);return}
   const needsInstall=missingSelection();
   if(needsInstall){
    if(!['three','assistant'].includes(kind)&&!input.value.trim()){feedback.textContent='Enter a prompt before installing and running.';input.focus();return}
    if(kind==='assistant'){
     await installAndRun(needsInstall,message=>feedback.textContent=message,()=>refreshInstalled({detail:{section:'models'}}));
     return;
    }
    const originalPrompt=input.value,selected={...selectedModels};
    await installAndRun(needsInstall,message=>{feedback.textContent=message},async()=>{
     Object.assign(selectedModels,selected);input.value=originalPrompt;
     const id=needsInstall.pixel_id||needsInstall.legacy_id||'catalog:'+needsInstall.id;
     missingModels.delete(id);
     if(id.startsWith('catalog:'))modelEntries[id]=needsInstall;
     await run.onclick();
    });
    return;
   }
   if(!fixedGeometry()&&prepareReference?.toggle.checked){
    const editor=prepareReference.models.find(model=>model.id===prepareReference.select.value);
    if(!editor){feedback.textContent='Choose a compatible image editor, or uncheck Edit image for best models.';return}
    if(!editor.installed){
     await installAndRun({id:editor.catalog_id,name:editor.name},message=>{feedback.textContent=message},prepareReference.refresh);
     return;
    }
    prepareReference.starting=true;syncMeshAction();
    try{feedback.textContent=await pywebview.api.prepare_image_to_3d(selectedModels.mesh||'pixal',editor.id,getSettings())}
    catch(error){feedback.textContent=String(error).replace(/^ValueError:\s*/,'')}
    finally{prepareReference.starting=false;syncMeshAction()}
    return;
   }
   if(kind==='three'&&selectedModels.mesh?.startsWith('template-')&&!['template-3d-idol-image-to-gaussian-splat','template-3d-triposplat-image-to-gaussian-splat'].includes(selectedModels.mesh)){openTemplateStudio(selectedModels.mesh);return}rendered=null;save.hidden=true;for(const button of saveGroup.querySelectorAll('[data-result-action]'))button.disabled=true;preview.replaceChildren();try{lastRequest=input.value;const settings=getSettings(),chosen=selectedModels[kind==='voice'?'voice':kind==='music'?'music':'image'];if(kind==='image'&&chosen?.startsWith('template-')){feedback.textContent=await pywebview.api.template_image(chosen.slice(9),input.value,{...settings,resolution:Number(resolution.value),seed:window.studioSimpleActive?.()?'':seed.value});return}if(['voice','image','music'].includes(kind)&&chosen?.startsWith('catalog:')){if(await approveModelRun(modelEntries[chosen]))feedback.textContent=await pywebview.api.generate_section_model(chosen.slice(8),input.value,kind,{...settings,...(kind==='music'?{duration:Number(duration.value),...(aceControls()?{lyrics:lyrics.value}:{})}:{}),...(kind==='image'?{width:Number(resolution.value),height:Number(resolution.value),...(seed.value!==''?{seed:Number(seed.value)}:{})}:{})},true);return}feedback.textContent=kind==='music'?await pywebview.api.create_music(input.value,Number(duration.value),lyrics.value,Number(referenceStrength.value),settings):kind==='voice'?await pywebview.api.create_voice(input.value,selectedModels.voice||'voice_qwen',breezeControls()?transcript.value:'',breezeControls()?instruction.value:'',settings):kind==='three'?await pywebview.api.image_to_3d(selectedModels.mesh||'pixal',true,'image',null,settings):kind==='assistant'?await assistantImages(input.value,settings):await pywebview.api.create_3d(input.value,!!printToggle?.checked,true,selectedModels.image||'image','pixal','image',{...settings,resolution:Number(resolution.value),seed:window.studioSimpleActive?.()?'':seed.value});}catch(e){feedback.textContent=String(e)}};
  if(kind==='assistant'){const update=()=>{localStorage.assistantVariants=variantCount.value;if(missingSelection())return;run.textContent=Number(variantCount.value)===1?'Create image and 3D model':'Create image options'};variantCount.onchange=update;update()}
  if(kind==='assistant'||kind==='three'){
   const bundle=el('details',null,'three-model-controls');bundle.open=true;bundle.append(el('summary',kind==='three'?'Your model':'3D model'));if(kind==='three'){bundle.hidden=true;bundle.id='three-result'}
   if(variantCount)bundle.append(variantCount.closest('label'));
   if(printToggle)bundle.append(printToggle.closest('div.actions'));
   if(kind!=='image'){const gallery=card.querySelector('#assistant-gallery'),revision=card.querySelector('#assistant-revision');if(gallery)bundle.append(gallery);if(revision)bundle.append(revision);bundle.append(preview,saveGroup);for(const button of [...card.children].filter(n=>n.tagName==='BUTTON'&&['Open rigging','Open 3D viewer'].includes(n.textContent)))bundle.append(button)}
   card.append(bundle)
  }
  const workspace=el('div',null,'studio-generation');
  if(kind==='three'||kind==='assistant')workspace.classList.add('model-comparison-workspace');
  const result=el('section',null,'card'),historyPane=el('details',null,'card output-history recent-output-panel'),historyList=el('div',null,'recent-output-grid');
  const historyComparison=studioRecentComparison();
  card.prepend(el('h2','Inputs','stage-title'));
  result.append(el('h2','Preview','stage-title'),status,progress,progressText,elapsed);
  if(kind==='three'||kind==='assistant'){
   const group=card.querySelector('.three-model-controls');
   if(kind==='assistant'){
    if(variantCount)card.insertBefore(variantCount.closest('label'),input);
    if(printToggle)card.insertBefore(printToggle.closest('div.actions'),advanced);
    for(const id of ['assistant-gallery','assistant-revision']){const node=group.querySelector('#'+id);if(node)result.append(node)}
   }
   saveGroup.classList.add('studio-result-toolbar');
   for(const button of [...group.querySelectorAll('[data-result-action]')])saveGroup.append(button);
   result.append(preview,saveGroup);group.remove()
  }
  else result.append(preview,saveGroup);
  const meshHistory=kind==='three'||kind==='assistant',historyTools=el('div',null,'actions recent-history-controls');
  const selectedOutputs=new Set();
  let visibleMeshOutputs=[];
  function hideOutputs(urls,all=false){
   historyComparison.clear();studioHideRecentMeshes(urls,all);selectedOutputs.clear();document.dispatchEvent(new Event('studiorecentchanged'));
  }
  if(meshHistory){
   const clear=el('button','Clear selected'),all=el('button','Clear all 3D history');clear.disabled=all.disabled=true;
   clear.onclick=()=>hideOutputs([...selectedOutputs]);all.onclick=()=>hideOutputs([],true);
   const openFolder=el('button','Open folder');
   openFolder.onclick=async()=>{
    try{await pywebview.api.open_generated_models_folder()}
    catch(error){status.textContent=error.message||'Could not open the output folder.'}
   };
   historyTools.append(clear,all,openFolder);
   historyTools.update=()=>{clear.disabled=!selectedOutputs.size;all.disabled=!visibleMeshOutputs.length};
  }
  historyPane.append(el('summary','Recent outputs'));if(meshHistory)historyPane.append(historyTools);historyPane.append(historyComparison.panel,historyList);historyPane.open=true;
  workspace.append(card,result,historyPane);page.append(workspace);
  if(kind!=='image'){
   studioActionBar(run.parentElement,run,cancel,kind==='three'?()=>!imageInput.hasReference()?'Add a source image to continue.':'Select an available model.':'Complete the inputs and check model availability.');
   studioProgressPreview(status,progress,progressText,elapsed,cancel);
  }
  if(kind==='image'){
   workspace.classList.add('image-workspace');input.classList.add('image-prompt');advanced.classList.add('image-advanced');
   const editor=el('details',null,'reference-image-editor'),drop=el('button','Choose or drop a reference image','view-drop'),remove=el('button','×'),image=el('img'),choices=el('div',null,'actions');
   editor.append(el('summary','Edit an image or generate another view'),drop,choices,remove);
   modelRow.before(editor);choices.hidden=remove.hidden=image.hidden=true;image.alt='Image editing reference';
   function showReference(file,chooseCompatible=true){
    if(!file)return;
    editReference=imageReference=file;image.src=file.url;image.hidden=false;
    drop.replaceChildren(image,el('span',file.name+' · Click to replace'));
    choices.hidden=remove.hidden=false;editor.open=true;
    const current=selectedModels.image;
    if(chooseCompatible&&!supportsEdit(current)&&imagePicker){
     const compatible=[...imagePicker.options].find(option=>option.value==='template-pixel-image-klein-fp8')||[...imagePicker.options].find(option=>supportsEdit(option.value));
     if(compatible){imagePicker.value=compatible.value;imagePicker.onchange()}
    }
   }
   function supportsEdit(model){return ['image','dreamxl','dream8','sdxlturbo','sdturbo','template-pixel-image-klein-fp8','template-pixel-image-klein-gguf'].includes(model)}
   drop.dataset.imageLibrary='true';drop.onclick=async()=>{try{showReference(await pywebview.api.image_edit_reference())}catch(error){feedback.textContent=String(error)}};
   drop.ondragover=event=>event.preventDefault();
   drop.ondrop=async event=>{
    event.preventDefault();
    if(drop.disabled)return;
    const file=event.dataTransfer.files[0];if(!file)return;
    if(file.size>100e6){feedback.textContent='Choose an image smaller than 100 MB.';return}
    const reader=new FileReader();reader.onload=async()=>{try{showReference(await pywebview.api.image_edit_reference(file.name,reader.result))}catch(error){feedback.textContent=String(error)}};
    reader.onerror=()=>feedback.textContent='Could not read this image.';reader.readAsDataURL(file);
   };
   remove.setAttribute('aria-label','Remove reference image');
   remove.onclick=()=>{editReference=imageReference=null;image.hidden=true;image.removeAttribute('src');drop.textContent='Choose or drop a reference image';choices.hidden=remove.hidden=true};
   for(const [label,angle] of [['Back view','directly behind'],['Left side','the left side'],['Right side','the right side']]){
    const button=el('button',label);
    button.onclick=()=>{input.value='Show the same subject from '+angle+'. Preserve the design, proportions, colors, and materials. Show the entire subject on a plain background.';input.dispatchEvent(new Event('input'));input.focus()};
    choices.append(button);
   }
   function syncReferenceEditor(){const supported=!selectedModels.image||supportsEdit(selectedModels.image);editor.hidden=!supported;editor.style.display=supported?'':'none'}
   advanced.addEventListener('modelchange',syncReferenceEditor);syncReferenceEditor();
   if(imageReference)showReference(imageReference,false);
   const getJob=()=>({prompt:input.value.trim(),model:selectedModels.image,reference:supportsEdit(selectedModels.image)?editReference:null,settings:{...getSettings(),resolution:Number(resolution.value),seed:window.studioSimpleActive?.()?'':seed.value}});
   async function submit(job){
    const install=missingModels.get(job.model);
    if(install){
     await installAndRun(install,message=>feedback.textContent=message,async()=>{missingModels.delete(job.model);controller.start(job)});
     return 'Review the model installation to continue.';
    }
    let message;
    if(job.reference){
     if(!supportsEdit(job.model))return 'Choose FLUX.2 Klein or a Stable Diffusion model for reference-image editing.';
     message=await pywebview.api.image_edit(job.model,job.prompt,job.settings);
    }
    else if(job.model.startsWith('template-'))message=await pywebview.api.template_image(job.model.slice(9),job.prompt,job.settings);
    else if(job.model.startsWith('catalog:')){
     if(!await approveModelRun(modelEntries[job.model]))return 'Generation canceled.';
     const {resolution,seed,...settings}=job.settings;message=await pywebview.api.generate_section_model(job.model.slice(8),job.prompt,'image',{...settings,width:resolution,height:resolution,...(seed!==''?{seed:Number(seed)}:{})},true);
    }else message=await pywebview.api.create_3d(job.prompt,false,true,job.model,'pixal','image',job.settings);
    if(message==='Added to Tasks.'){
     lastRequest=job.prompt;rendered=null;save.hidden=true;preview.replaceChildren();
    }
    return message;
   }
   const controller=studioGeneration({kind:'image',form:card,preview,run,cancel,normalLabel:()=>missingSections.length?s.button:missingSelection()?'Install and run':s.button,
    valid:()=>!!missingSections.length||!!selectedModels.image&&!!input.value.trim(),getJob,submit,log:()=>pywebview.api.image_generation_log(),feedback});
   const generateImage=run.onclick;
   run.onclick=()=>missingSections.length&&window.openRecommendedModels?window.openRecommendedModels(missingSections):generateImage();
   const update=controller.update;controller.update=state=>{drop.disabled=remove.disabled=!!state.running;for(const button of choices.children)button.disabled=!!state.running;update(state)};
   imageController=controller;imageSessions.add(controller);
   status.replaceWith(controller.element);progress.remove();progressText.remove();elapsed.remove();
   input.addEventListener('input',()=>imageController?.enable());
   imageActions=(asset,recipe=null)=>{
    const bar=el('div',null,'actions image-output-actions');
    const button=(label,action)=>{const b=el('button',label);b.type='button';b.onclick=async()=>{try{await action()}catch(error){feedback.textContent=String(error)}};bar.append(b)};
    const source=async()=>recipe||await pywebview.api.image_output_recipe(asset);
    button('Open folder',()=>pywebview.api.image_open_folder(asset));
    button('Use prompt',async()=>{if(input.disabled)throw Error('Wait for the current image to finish.');const r=await source();if(!r)throw Error('This older image has no saved prompt.');input.value=r.prompt;input.dispatchEvent(new Event('input'));input.focus()});
    button('Copy seed',async()=>{const r=await source();if(r?.settings?.seed==null)throw Error('No seed was saved for this image.');await navigator.clipboard.writeText(String(r.settings.seed));feedback.textContent='Seed copied.'});
    const reuse=async variation=>{
     if(input.disabled)throw Error('Wait for the current image to finish.');
     const r=await source();if(!r)throw Error('This older image has no saved settings.');
     if(r.model&&!Array.from(imagePicker?.options||[]).some(option=>option.value===r.model))throw Error('The saved model is unavailable.');
     if(r.model&&imagePicker&&[...imagePicker.options].some(option=>option.value===r.model)){imagePicker.value=r.model;imagePicker.onchange()}
     for(const control of card.querySelectorAll('[data-setting]')){const value=r.settings[control.dataset.setting];if(value!=null){control.value=value;control.onchange?.()}}
     if(r.settings.resolution)resolution.value=r.settings.resolution;
     seed.value=variation?'':r.settings.seed??'';sizeHint();input.value=r.prompt;input.dispatchEvent(new Event('input'));input.focus();
     if(variation){const controller=imageController;await controller?.start(getJob())}
    };
    button('Reuse settings',()=>reuse(false));button('Variations',()=>reuse(true));
    return bar;
   };
  }
  const outputKind={image:'Image',voice:'Audio',music:'Audio',three:'3D model',assistant:'3D model'}[kind];
  const fillRecent=studioRecentScroller(historyList,item=>{
   const {card:row,actions:controls}=studioOutputCard(item,historyComparison,false);
      if(['Image','3D model'].includes(item.kind)){
       const trigger=el('button','Actions','recent-action-trigger'),actions=el('div',null,'recent-action-menu');
       trigger.type='button';
       actions.popover='auto';
       actions.id='recent-actions-'+crypto.randomUUID();
       trigger.setAttribute('popovertarget',actions.id);
       actions.addEventListener('toggle',event=>{
        if(event.newState!=='open')return;
        const anchor=trigger.getBoundingClientRect(),size=actions.getBoundingClientRect();
        actions.style.left=Math.max(8,Math.min(anchor.right-size.width,innerWidth-size.width-8))+'px';
        actions.style.top=Math.max(8,anchor.bottom+6+size.height<=innerHeight?anchor.bottom+6:anchor.top-size.height-6)+'px';
       });
       actions.addEventListener('click',event=>{if(event.target.closest('button:not([data-studio-handoff])')&&actions.matches(':popover-open'))actions.hidePopover()});
       actions.append(studioSendActions(item,true));
       if(meshHistory){
        const label=el('label',null,'recent-output-select'),check=el('input');check.type='checkbox';check.checked=selectedOutputs.has(item.url);check.setAttribute('aria-label','Select '+item.name);
        check.onchange=()=>{if(check.checked)selectedOutputs.add(item.url);else selectedOutputs.delete(item.url);historyTools.update()};
        label.append(check,el('span','Select'));row.prepend(label);
        const hide=el('button','Clear from history');hide.onclick=()=>hideOutputs([item.url]);actions.append(hide);
       }
       if(kind==='image'&&imageActions)actions.append(imageActions(item.url));
       controls.append(trigger,actions)
      }
   return row;
  },'No recent files.');
  async function recent(){
   try{
    const rows=studioFilterRecent(await pywebview.api.dashboard_outputs(outputKind));
    if(!workspace.isConnected)return;
    if(meshHistory){visibleMeshOutputs=rows.map(row=>row.url);historyTools.update()}
    fillRecent(rows);
   }catch(err){if(workspace.isConnected)historyList.textContent='Recent outputs are unavailable.'}
  }
  recent();
  document.addEventListener('studiorecentchanged',function refresh(){if(!workspace.isConnected)document.removeEventListener('studiorecentchanged',refresh);else recent()});
  const afterTask=event=>{if(!workspace.isConnected){document.removeEventListener('taskfinished',afterTask);return}if(event.detail.section===kind){recent();setTimeout(recent,12500)}};
  document.addEventListener('taskfinished',afterTask);
 }
 async function renderPreview(finishedAt,recipe=null){
  const kind=currentKind,data=await pywebview.api.preview_info(kind);if(kind!==currentKind||!data||(kind==='image'&&data.kind!=='image')||rendered===data.name)return;rendered=data.name;const p=document.querySelector('#simple-preview');if(!p)return;p.replaceChildren();
  if(data.kind==='image'&&data.url){const img=el('img');img.src=data.url;img.className='image-result-preview';p.append(img)}
  else if(data.kind==='audio'&&data.url){const audio=el('audio');audio.controls=true;audio.src=data.url;audio.style.cssText='width:100%;margin:16px 0';p.append(audio)}
  else if(data.kind==='splat'&&data.url){
   const splat=studioSplatPreview(decodeURIComponent(data.url));
   p.append(data.reference_url?studioModelComparison(data.reference_url,splat,'Gaussian splat'):splat);
  }
  else if(data.kind==='model'&&data.url&&data.viewer_installed){p.append(data.reference_url?studioModelComparison(data.reference_url,data.url):studioViewer(data.url),el('p','Drag to rotate · Wheel to zoom · Shift-drag or right-drag to pan','note'),meshTools(kind));p.closest('.card').dispatchEvent(new Event('modelready'))}
  else p.append(el('p',data.kind==='model'?'Model ready. The in-app 3D renderer still needs installation.':data.name,'note'));
  if(['model','splat'].includes(data.kind)&&data.url&&!/^https?:/.test(data.url)){
   p.dataset.relatedMesh=data.url;
   void studioShowRelatedMeshes(p,data.url);
  }else delete p.dataset.relatedMesh;
  if(Number.isInteger(data.triangles))p.prepend(el('p',data.triangles.toLocaleString()+' polygons (triangles)','note'));
  if(data.generator_model)p.prepend(el('p',data.name+' · Generated by '+data.generator_model,'note'));
  if(data.url&&(data.kind==='image'||data.kind==='model')&&!/^https?:/.test(data.url))p.append(studioSendActions({kind:data.kind==='image'?'Image':'3D model',url:decodeURIComponent(data.url)}));
  if(kind==='image'&&data.url&&!/^https?:/.test(data.url)&&imageActions)p.append(imageActions(decodeURIComponent(data.url),recipe));
  document.querySelector('#simple-save').hidden=false;const format=document.querySelector('#simple-export-format');if(format)format.hidden=format.dataset.imageFormat?data.kind!=='image':data.kind!=='model';
  for(const button of document.querySelectorAll('#page [data-result-action]'))button.disabled=data.kind!=='model';
  if(data.kind==='model'){const result=document.querySelector('#three-result');if(result)result.hidden=false;if(finishedAt>=surfaceOpenedAt)p.scrollIntoView({behavior:'smooth',block:'center'})}
 }
 showModels=async()=>{
  page.dataset.kind='models';
  frame.hidden=true;page.hidden=false;page.replaceChildren(el('div','YOUR LOCAL TOOLKIT','eyebrow'),el('h1','Find your next model'),el('p','Browse by what you want to create. Download only what you need.'));
  const discover=el('button','Discover more models — Images, 3D, Voice, Music & LLMs','primary');discover.onclick=()=>{page.dataset.kind='discovery';openDiscovery()};page.append(discover);const loading=el('p','Loading model library…');page.append(loading);
  try{
   const models=await pywebview.api.models();loading.remove();
   const categories=['All models','Images','3D models','Voice','Music','Assistant','Rigging'],selected=new Set();let category=categories[0];
   const toolbar=el('div',null,'library-toolbar'),search=el('input'),installed=el('label',null,'library-installed'),installedBox=el('input');
   search.type='search';search.placeholder='Search models or capabilities';search.setAttribute('aria-label','Search model library');installedBox.type='checkbox';installedBox.setAttribute('role','switch');installed.append(installedBox,el('span','Installed only'));toolbar.append(search,installed);page.append(toolbar);
   const tabs=el('div',null,'library-tabs');tabs.setAttribute('aria-label','Model categories');page.append(tabs);
   const guide=el('p','Fast → Balanced → Quality-focused: intended use, not a measured speed or quality ranking. Performance depends on your hardware and workflow.','note');page.append(guide);
   const list=el('div'),footer=el('div',null,'library-footer'),selection=el('span','No models selected','note'),download=el('button','Download selected','primary'),stopDownload=el('button','Cancel download'),status=el('div','Ready','note'),progress=el('progress'),elapsed=el('span','','note');status.id='download-status';progress.id='download-progress';progress.max=100;progress.hidden=true;elapsed.id='download-elapsed';stopDownload.onclick=async()=>status.textContent=await pywebview.api.cancel_download();download.disabled=true;footer.append(selection,download,stopDownload,status,studioProgressTrack(progress),elapsed);page.append(list,footer);
   function updateSelection(){const picked=models.filter(m=>selected.has(m.id));selection.textContent=picked.length?picked.length+' selected · up to '+(picked.reduce((s,m)=>s+m.bytes,0)/1e9).toFixed(1)+' GB to download':'No models selected';download.disabled=!picked.length}
   function render(){
    tabs.replaceChildren();for(const name of categories){const count=models.filter(m=>name==='All models'||m.category===name).length,b=el('button',name+' ('+count+')',name===category?'selected':'');b.setAttribute('aria-pressed',String(name===category));b.onclick=()=>{category=name;render()};tabs.append(b)}
    const query=search.value.toLowerCase().trim(),filtered=models.filter(m=>(category==='All models'||m.category===category)&&(!installedBox.checked||m.installed)&&[m.name,m.purpose,m.description,m.tier].join(' ').toLowerCase().includes(query));list.replaceChildren();
    for(const group of categories.slice(1)){
     const rows=filtered.filter(m=>m.category===group).sort((a,b)=>a.tier_order-b.tier_order||a.name.localeCompare(b.name));if(!rows.length)continue;
     const section=el('section',null,'library-section');section.append(el('h2',group));const grid=el('div',null,'model-grid');
     for(const m of rows){const card=el('label',null,'model-card catalog-card'),box=el('input'),body=el('div',null,'model-body'),badges=el('div',null,'model-badges');box.type='checkbox';box.value=m.id;box.checked=selected.has(m.id);box.disabled=m.installed;box.setAttribute('aria-label','Download '+m.name);box.onchange=()=>{box.checked?selected.add(m.id):selected.delete(m.id);updateSelection()};
      badges.append(el('span',m.tier,'tier tier-'+m.tier_order),el('span',m.installed?'Installed':'Available',m.installed?'installed-badge':'note'));body.append(badges,el('b',m.name),el('div',m.purpose,'model-purpose'),el('p',m.description,'note'),el('div',(m.total_bytes/1e9).toFixed(2)+' GB total'+(m.installed?'':' · '+(m.bytes/1e9).toFixed(2)+' GB remaining'),'model-size'),el('small',m.verification,'verification'));card.append(box,body);grid.append(card)}
     section.append(grid);list.append(section)
    }
    if(!filtered.length)list.append(el('p','No matching models. Try another category or search.'));updateSelection()
   }
   search.oninput=installedBox.onchange=render;download.onclick=async()=>{status.textContent=await pywebview.api.download([...selected])};render();
   page.append(el('p','Compatible installed models appear in each page\'s Model picker. Other downloads may need a workflow adapter before they can generate in this app. Shared 3D files are stored once, so combined downloads can be smaller. Sizes exclude engine software. Review each model\'s license before use.','note'));
  }catch(e){loading.textContent='Could not load the model library: '+e}
 };
 document.querySelectorAll('.nav').forEach(b=>{b.onclick=options=>{document.querySelectorAll('.nav').forEach(n=>n.classList.toggle('active',n===b));const entry=pages[b.dataset.page],multiview=b.dataset.page==='three'&&options?.multiview===true;document.querySelector('#title').textContent=multiview?'Multiview':entry[0];document.querySelector('#subtitle').textContent=multiview?'Create 3D from multiple images':entry[1];if(surfaces[b.dataset.page])surface(b.dataset.page,multiview);else showModels()}});
 let imagePreviewVersion=null,imagePreview=null;
 setInterval(async()=>{
  if(!window.pywebview||pollingImages||!imageSessions.size)return;
  pollingImages=true;
  try{
   const state=await pywebview.api.assistant_status('image',imagePreviewVersion);
   if(!state.running||!state.live_preview_version){imagePreviewVersion=null;imagePreview=state.live_preview||null}
   else if(state.live_preview){imagePreviewVersion=state.live_preview_version;imagePreview=state.live_preview}
   state.live_preview=imagePreview;
   for(const controller of imageSessions){
    if(!controller.keepAlive()){imageSessions.delete(controller);continue}
    controller.update(state);
   }
   if(page.dataset.kind==='image'&&imageController&&!state.running&&state.result)await renderPreview(state.finished_at,state.generation_meta);
  }catch(error){
   for(const controller of imageSessions)controller.reportConnectionIssue();
   console.warn('Image generation status unavailable',error);
  }
  finally{pollingImages=false}
 },750);
 setInterval(async()=>{if(currentKind==='image'||(!imageController&&!document.querySelector('#simple-status'))||!window.pywebview)return;const kind=currentKind;try{const s=await pywebview.api.assistant_status(kind);if(kind!==currentKind||page.dataset.kind!==kind)return;if(!document.querySelector('#simple-status'))return;const status=document.querySelector('#simple-status');status.textContent=s.message;status.updateGeneration?.(s);document.querySelector('#cancel-generation').disabled=!s.running;const meshAction=document.querySelector('#studio-mesh-generate');if(meshAction&&meshAction.dataset.working!==String(!!s.running)){meshAction.dataset.working=String(!!s.running);meshAction.textContent=s.running?'Generating…':'Generate model';meshAction.dispatchEvent(new Event('studio-mesh-progress'))}if(s.started_at){const t=Math.max(0,Math.floor((s.running?Date.now()/1000:s.finished_at)-s.started_at));document.querySelector('#simple-elapsed').textContent='Elapsed '+Math.floor(t/60)+':'+String(t%60).padStart(2,'0')+(s.total_eta!=null?' · Estimated remaining '+Math.floor(s.total_eta/60)+':'+String(Math.round(s.total_eta)%60).padStart(2,'0'):' · Remaining time: estimating')}const progress=document.querySelector('#simple-progress'),percent=s.overall_percent??s.stage_percent??0;if(progress){progress.value=percent;if(kind==='three')progress.hidden=!s.running;document.querySelector('#simple-progress-text').textContent=(s.running||s.finished_at?Math.round(percent)+'%':'')};if(kind==='assistant'){renderChoices(s);assistantLivePreview(s)};if(!s.running&&s.result)await renderPreview(s.finished_at)}catch(e){const status=document.querySelector('#simple-status');if(status)status.textContent='The local service is unavailable: '+e}},1000);
 function assistantLivePreview(state){
  const output=document.querySelector('#simple-preview');
  if(!output)return;
  let live=output.querySelector('.assistant-live-image');
  if(!state.running||!state.live_preview){live?.remove();return}
  if(!live){
   live=el('img',null,'assistant-live-image');
   live.alt='Live image generation preview';
   live.style.cssText='width:100%;max-height:520px;object-fit:contain';
   output.append(live);
  }
  if(live.src!==state.live_preview)live.src=state.live_preview;
 }
 function renderChoices(s){const gallery=document.querySelector('#assistant-gallery');if(!gallery)return;const choices=s.choices||[];document.querySelector('#assistant-revision').hidden=!choices.length;const signature=choices.map(c=>c.url).join('|');if(gallery.dataset.signature!==signature){gallery.dataset.signature=signature;gallery.replaceChildren();choices.forEach((choice,index)=>{const b=el('button',null,'image-choice'),img=el('img'),check=el('span','✓','choice-check');img.src=choice.url;img.alt='Image option '+(index+1);b.append(img,check,el('span','Option '+(index+1)));b.onclick=async()=>{if(b.disabled)return;b.classList.add('selected');document.querySelector('#simple-status').textContent=await gallery.sendChoice(index).catch(error=>String(error))};gallery.append(b)})}gallery.querySelectorAll('button').forEach((b,index)=>{b.disabled=s.running;b.classList.toggle('selected',s.chosen_index===index)})}
 const readable=el('link');readable.rel='stylesheet';readable.href='readable.css?v='+window.STUDIO_ASSET_VERSION;document.head.append(readable);
 const logo=document.querySelector('.logo');logo.replaceChildren();const icon=el('img');icon.src='assets/app-icon.png';icon.alt='Creative Studio';logo.append(icon);const favicon=el('link');favicon.rel='icon';favicon.href='assets/app-icon.ico';document.head.append(favicon);
 const libraryNav=document.querySelector('[data-page=models]');for(const [kind,label] of [['view','View 3D Model'],['rigging','Rigging & Animation']]){const b=el('button',null,'nav');b.append(el('span',kind==='view'?'⬢':'♧','icon'),el('span',label));b.dataset.page=kind;b.onclick=()=>{document.querySelectorAll('.nav').forEach(n=>n.classList.toggle('active',n===b));document.querySelector('#title').textContent=label;document.querySelector('#subtitle').textContent='Inspect and prepare your 3D assets';showModelWorkspace(kind)};libraryNav.before(b)}
 const check=el('button','Check setup');check.onclick=async()=>{const rows=await pywebview.api.check_sections();rows.push({section:"Video",engine:"comfy",message:"Install or repair the shared video engine, then choose a video generation model.",video:true});page.dataset.kind='setup';page.hidden=false;frame.hidden=true;page.replaceChildren(el('h1','Setup checks'),el('p','Engines and models are separate downloads. Install only what you need.'));for(const row of rows){const card=el('div',null,'card');card.append(el('h2',row.section),el('p',row.message));if(row.engine){const install=el('button','Install / repair engine');install.onclick=async()=>{try{await reviewEngine(row.engine)}catch(err){card.append(el('p',String(err)))}};card.append(install)}if(row.video){const models=el("button","Choose video models");models.onclick=()=>window.openRecommendedModels(["video"]);card.append(models)}page.append(card)}};check.dataset.setupCheck='true';check.hidden=true;document.querySelector('header').append(check);
 surface('voice');
})();
