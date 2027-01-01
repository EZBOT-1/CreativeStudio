/* Loaded by the existing settings workspace. No background startup scan. */
window.mountCreativeEngine = function (parent) {
  if (parent.querySelector('#creative-engine-v1')) return;
  function make(tag, label, cls) {
    const el=document.createElement(tag);
    if(label) el.textContent=label;
    if(cls) el.className=cls;
    return el;
  }
  const card=make('section',null,'card');
  card.id='creative-engine-v1';
  card.style.cssText='display:grid;gap:12px;min-width:0;overflow-wrap:anywhere';
  const select=make('select'), label=make('label','Backend for engine jobs');
  select.id='creative-engine-route';
  label.htmlFor=select.id;
  for (const key of ['automatic','native','external']) select.add(new Option(key[0].toUpperCase()+key.slice(1),key));
  const desc=make('p',null,'note'),hint=make('p',null,'note');
  const warmLabel=make('label'),warm=make('input');warm.type='checkbox';warm.setAttribute('aria-label','Keep native TRELLIS geometry warm');warmLabel.append(warm,document.createTextNode(' Keep native TRELLIS 512 geometry warm (experimental; may retain about 4.6 GB RAM for up to 45 seconds, off by default)'));warmLabel.hidden=true;
  const details=make('details'), model=make('select'), modelLabel=make('label','Model');
  model.id='creative-engine-model';modelLabel.htmlFor=model.id;
  const row=make('div'),actions=make('div'),status=make('p',null,'note'),info=make('p',null,'note');
  const refresh=make('button','Refresh models'),verify=make('button','Verify files'),stop=make('button','Cancel');
  const prompt=make('textarea'),run=make('button','Run model','primary'),result=make('div');
  const scope=make('p','Applies to routed studio jobs and diagnostics. Automatic supports mixed workflows. A fixed backend stops incompatible jobs before inference. Named built-in Engine jobs use the original workflow; saved custom workflows remain available in their Studio. Explicit UltraTex jobs do not switch models or lower the selected profile.','note');
  let active=null, timer=null, models=[],saved='automatic',busy=false,refreshingVerification=false,loaded=false,trackSupported=false,pollEpoch=0;
  const tracking=make('div'), resume=make('select'), reconnect=make('button','Reconnect to job'), trackedModels=new Map();
  resume.setAttribute('aria-label','Track an existing session job');tracking.style.cssText='display:flex;gap:8px;flex-wrap:wrap';resume.style.cssText='min-width:0;max-width:100%';
  reconnect.type='button';tracking.hidden=true;reconnect.hidden=true;tracking.append(resume,reconnect);
  const call=async(op,p={})=>{
    const response=await pywebview.api.engine_v1(op,p);
    if(!response.ok)throw new Error(response.error);
    return response.data;
  };
  const explain=()=>{
    desc.textContent=({automatic:'Use the selected model’s compatible runtime. The model stays the same.',native:'Use local workers. Qwen3 4B basic Chat, Bark and BiRefNet can stay loaded for 45 seconds. Choose Automatic for project tools or vision.',external:'Use Ollama, connected servers, ComfyUI or PixelArtistry with their compatible models.'})[select.value]||'Choose a backend to repair the saved preference.';
  };
  const current=()=>models.find(x=>x.id===model.value);
  const task=make('select'), inputs=make('div'), direction=make('input');
  task.setAttribute('aria-label','Operation');
  direction.placeholder='Describe the voice';
  direction.setAttribute('aria-label','Voice direction');
  inputs.style.cssText='display:grid;gap:8px;min-width:0';
  const names={image_to_shape:'Image to 3D',text_to_shape:'Text to 3D',geofunc:'Image to GeoFunc source',prompt:'Generate',music:'Create music',image:'Create image',workflow:'Run bundled workflow',mesh:'Reconstruct mesh',texture:'Process mesh with reference',
    tts:'Generate speech',clone:'Use authorized voice',design:'Design voice',edit:'Edit image',media:'Process media',rig:'Rig mesh'};
  const formats={image:['png','jpeg','webp','jpg'],video:['mp4','webm'],model:['glb'],audio:['wav'],recording:['wav','mp4','webm']};
  const artifacts=new Map();
  let refreshMeshMethods=()=>{};
  // Existing texture routes only. Catalog UltraTex rows must advertise the operation.
  function meshMethods(mode, rows){
    const compatible=route=>mode==='automatic'||mode===route;
    const choices=[['studio:hi3d',mode==='native'?'Hi3D Native 512':'Hi3D',mode==='native'?'native':'external'],['studio:supratex','SUPRA-Tex','external'],['studio:paint','Hunyuan3D Paint 2.1 (WanGP)','native'],['studio:gameasset-tex','GameAsset-Tex','external'],['studio:direct3d11',mode==='native'?'Direct3D 1.1 Native 512 INT8 (refine)':'Direct3D 1.1 512 INT8 (refine)',mode==='native'?'native':'external']].filter(m=>compatible(m[2]));
    for(const [id,label] of [['pixel-ultratex-gguf','UltraTex GGUF'],['pixel-ultratex-standard','UltraTex Standard']]){
      const row=rows.find(r=>r.id===id);
      if(row?.state==='installed'&&!['changed','unverified'].includes(row.integrity)&&Array.isArray(row.actions?.texture)&&compatible(row.route))choices.push([id,label,row.route]);
    }
    return choices;
  }

  const textNeeded=()=>['text_to_shape','prompt','music','image','workflow','edit','tts','design','clone'].includes(task.value);
  const fit=el=>{el.style.width='100%';el.style.minWidth='0';el.style.boxSizing='border-box';};
  fit(task);fit(direction);
  const presets=make('div'),quality=make('select'),caption=make('small',null,'note');
  quality.setAttribute('aria-label','Quality preset');fit(quality);
  const qualityLabel=make('label','Quality preset');
  qualityLabel.append(quality);presets.append(qualityLabel,caption);caption.style.display='block';
  const choices=()=>current()?.presets?.[task.value]||{};
  const sessionPresets=new Map();
  const preference=()=> 'engine295-quality:'+current()?.id+':'+task.value;
  function showQuality(){
    caption.textContent=choices()[quality.value]||'Use the model’s usual settings.';
  }
  function setQuality(){
    quality.replaceChildren(new Option('Model default',''));
    const opts=choices();
    for(const name of Object.keys(opts))quality.add(new Option(name==='Fast'?'Speed':name,name));
    presets.hidden=!Object.keys(opts).length;
    const key=preference();
    let value=sessionPresets.get(key);
    if(value===undefined){try{value=localStorage.getItem(key);}catch{}}
    if(Object.hasOwn(opts,value))quality.value=value;
    showQuality();
  }
  quality.onchange=()=>{sessionPresets.set(preference(),quality.value);try{localStorage.setItem(preference(),quality.value);}catch{} showQuality();};
  function bindInputs(){
    inputs.replaceChildren();
    const m=current(), a=task.value;
    const keys=a==='workflow'?['image']:m?.actions?.[a]||[];
    for(const kind of keys){
      const box=make('select'), optional=a==='workflow';
      const title=m?.id?.startsWith('controlnet-')?'Prepared grayscale control map':'Session '+kind;
      box.setAttribute('aria-label',title);
      box.dataset.field=kind+'_job';box.required=!optional;
      box.add(new Option(optional?'No reference':title+' required',''));
      for(const [id,out] of artifacts){
        if(formats[kind].includes(out.file.split('.').pop().toLowerCase()))
          box.add(new Option(out.file.split('/').pop()+' · '+id.slice(0,6),id));
      }
      if(box.options.length===2&&!optional&&a!=='clone')box.selectedIndex=1;
      box.onchange=controls;fit(box);inputs.append(box);
      if(!optional&&box.options.length===1)inputs.append(make('small','Run a model that produces '+kind+' in this session first.','note'));
    }
    if(!m?.fixed_geometry&&(a==='text_to_shape'||a==='image_to_shape')){
      const output=make('select');output.setAttribute('aria-label','BLIP output');
      output.add(new Option('Textured GLB','pbr'));output.add(new Option('Geometry only','geometry'));
      output.dataset.field='output';fit(output);inputs.append(output);
    }
    inputs.hidden=!keys.length&&!inputs.children.length;
    const transcript=a==='clone'&&['voice_breeze','qwen3-tts-1-7b','qwen3-tts-0-6b','voxcpm2','f5-tts','e2-tts','voxcpm'].includes(m?.id);
    direction.hidden=a!=='design'&&!transcript;direction.value='';
    direction.placeholder=transcript?'Reference transcript'+(['voice_breeze','f5-tts','e2-tts','voxcpm'].includes(m.id)?' (required)':' (optional)'):'Describe the voice';
    direction.setAttribute('aria-label',direction.placeholder);
    setQuality();prompt.hidden=!textNeeded();
    controls();
  }
  function bindTasks(){
    const m=current();
    const options=Object.keys(m?.actions||{});
    if(m?.can_submit&&!options.includes('prompt'))options.unshift('prompt');
    task.replaceChildren(...options.map(k=>new Option(names[k]||k,k)));
    task.hidden=options.length<2;
    bindInputs();
  }
  const controls=()=>{
    const m=current(), locked=busy||refreshingVerification||!!active;
    const canRun=!!task.value && (m?.explicit_native?saved==='native':(saved==='automatic'||saved===m?.route));
    const missing=[...inputs.querySelectorAll('select')].some(el=>el.required&&!el.value);
    quality.disabled=locked||!canRun;
    select.disabled=refresh.disabled=model.disabled=task.disabled=warm.disabled=locked;
    inputs.querySelectorAll('select').forEach(el=>el.disabled=locked);
    verify.disabled=locked||!m||m.adapter==='ollama'||!m.can_verify;
    run.disabled=locked||!canRun||missing||(textNeeded()&&!prompt.value.trim())||((task.value==='design'||(task.value==='clone'&&['voice_breeze','f5-tts','e2-tts','voxcpm'].includes(m?.id)))&&!direction.value.trim());
    prompt.disabled=direction.disabled=locked||!canRun;stop.hidden=!active;resume.disabled=busy||refreshingVerification;reconnect.disabled=busy||refreshingVerification;
    info.textContent=m?[m.route,m.runtime,names[task.value]||m.task,m.state,m.tested?'Prior validation recorded':'',
      canRun?'':task.value?'Choose a compatible backend.':m.limitations||'Open the matching studio to use this model.'].filter(Boolean).join(' · '):'No installed model found. Open Manage Models to install one.';
  };
  async function guard(fn) {
    if(busy||refreshingVerification)return;
    busy=true;controls();
    try {await fn();}
    catch(err){status.textContent=err.message;select.value=saved;explain();}
    finally{busy=false;controls();}
  }
  async function sessionJobs(){
    if(!trackSupported)return [];
    const jobs=await call('session_jobs');
    if(!card.isConnected)return [];
    const keep=active;trackedModels.clear();for(const j of jobs)trackedModels.set(j.id,j.model);
    resume.replaceChildren(new Option('Track an existing session job',''),...jobs.map(j=>new Option(j.model+' | '+j.status+' | '+j.id.slice(0,8),j.id)));
    if(jobs.some(j=>j.id===keep))resume.value=keep;
    tracking.hidden=!jobs.length&&!keep;
    return jobs;
  }
  function trackExisting(id){
    if(!id||!card.isConnected||refreshingVerification)return;
    clearTimeout(timer);pollEpoch++;active=id;resume.value=id;reconnect.hidden=true;result.replaceChildren();
    const tracked=trackedModels.get(id);if(models.some(m=>m.id===tracked)&&model.value!==tracked){model.value=tracked;bindTasks();}
    controls();poll();
  }
  async function list(){
    status.textContent='Reading the local catalog…';
    const prev=model.value;
    const supported=(await call('info')).operations||[];
    // Preserve the previous safe catalog/artifact state until the entire refresh succeeds.
    const nextArtifacts=supported.includes('session_results')?await call('session_results'):null;
    const nextModels=(await call('models')).filter(x=>['installed','corrupt','incomplete','unreadable'].includes(x.state));
    if(supported.includes('shape_models')){
      const shapes=await call('shape_models');
      for(const item of shapes){
        const source=item.output==='source';
        nextModels.push({...item,state:item.state||'installed',runtime:item.runtime||(source?'Source only':'Non-commercial'),tested:!!item.mesh_verified,
          limitations:item.hardware_message||'',actions:item.fixed_geometry?(item.ready?{image_to_shape:['image']}:{}):item.hardware_ready===false?{}:source?{geofunc:['image']}:{image_to_shape:['image'],text_to_shape:[]}});
      }
    }
    if(!card.isConnected)return;
    models=nextModels;
    if(nextArtifacts){artifacts.clear();for(const item of nextArtifacts)artifacts.set(item.id,item);}
    models.sort((a,b)=>Number(b.can_submit)-Number(a.can_submit)||a.name.localeCompare(b.name));
    model.replaceChildren(...models.map(x=>new Option(x.name+' · '+x.runtime,x.id)));
    if(models.some(x=>x.id===prev))model.value=prev;
    bindTasks();refreshMeshMethods();status.textContent='';loaded=true;
  }
  function applyIntegrity(m,job){
    if(!m||!job.integrity||job.model!==m.id)return;
    m.integrity=job.integrity;
    if(['changed','unverified','corrupt','incomplete','unreadable'].includes(job.integrity)){
      if(['corrupt','incomplete','unreadable'].includes(job.integrity))m.state=job.integrity;
      m.can_submit=false;m.actions={};m.limitations='Model file integrity is '+job.integrity+'. Verify again or repair the installation before running.';
    }
  }
  async function poll(){
    if(!active||!card.isConnected)return;
    const id=active,epoch=++pollEpoch;
    try {
      const job=await call('job',{id});
      if(!card.isConnected||active!==id||epoch!==pollEpoch)return;
      reconnect.hidden=true;
      const m=job.metrics||{};
      const summary=[job.status,job.route,job.stage,job.integrity,job.stage_percent!=null?Math.round(job.stage_percent)+'%':'',
        job.elapsed_seconds!=null?job.elapsed_seconds.toFixed(1)+'s elapsed':'',
        m.verification_seconds?'File checks '+m.verification_seconds.toFixed(2)+'s':'',
        m.model_load_seconds!=null?'Load '+m.model_load_seconds.toFixed(2)+'s':'',m.cache_hit?'Warm cache':'',m.device,m.dtype,
        m.worker_seconds!=null?'Worker '+m.worker_seconds.toFixed(2)+'s':'',
        m.peak_allocated_vram_gb!=null?m.peak_allocated_vram_gb.toFixed(2)+' GiB allocated':'',
        m.peak_reserved_vram_gb!=null?m.peak_reserved_vram_gb.toFixed(2)+' GiB reserved':'',
        job.sampled_system_peaks?.system_ram_peak_gib!=null?job.sampled_system_peaks.system_ram_peak_gib.toFixed(1)+' GiB system RAM peak':'',
        m.triangles?m.triangles.toLocaleString()+' triangles':'',
        m.export_seconds!=null?'Export '+m.export_seconds.toFixed(2)+'s':'',
        ...(job.warnings||[]),
        m.steps?m.steps+' steps':'',m.inference_steps?m.inference_steps+' sampling steps':'',
        Array.isArray(m.resolution)?m.resolution.join(' × '):m.resolution?'Mesh grid '+m.resolution:'',
        m.tokens_per_second!=null?m.tokens_per_second.toFixed(1)+' tokens/s':'',
        m.real_time_factor!=null?m.real_time_factor.toFixed(2)+'× real-time factor':'',job.error];
      status.textContent=summary.filter(Boolean).join(' · ');
      if(job.text)result.textContent=job.text;
      if(['completed','failed','canceled'].includes(job.status)){
        const checkedModel=models.find(item=>item.id===job.model);
        applyIntegrity(checkedModel,job);
        if(job.route==='verify'&&job.status!=='canceled'){
          // Completion is final even if the follow-up catalog refresh fails.
          // Keep the last known bad integrity blocked, and treat a successful
          // verification's old action list as stale until the catalog is read.
          if(checkedModel){
            checkedModel.can_submit=false;checkedModel.actions={};
            if(job.integrity==='verified')checkedModel.limitations='Refresh models to confirm available operations after verification.';
          }
          const completion=summary.filter(Boolean).join(' | ');
          refreshingVerification=true;active=null;controls();
          try{
            await list();
            if(card.isConnected&&epoch===pollEpoch)status.textContent=completion;
          }catch(error){
            if(card.isConnected&&epoch===pollEpoch){
              bindTasks();refreshMeshMethods();
              status.textContent=completion+' | Catalog refresh failed: '+error.message+' | Refresh models to retry.';
            }
          }finally{
            refreshingVerification=false;
            if(card.isConnected&&epoch===pollEpoch){controls();sessionJobs().catch(()=>{});}
          }
          return;
        }

        if(job.status==='completed' && job.file){
          artifacts.set(job.id,job);
          if(artifacts.size>100)artifacts.delete(artifacts.keys().next().value);
        }
        if(current()&&['corrupt','incomplete','unreadable'].includes(current().state))current().actions={};
        active=null;bindTasks();sessionJobs().catch(()=>{});
        if(job.file)result.append(make('p','Saved in generated/'+job.file,'note'));
        if(job.file && /\.(png|jpe?g|webp)$/i.test(job.file)){
          const chain=make('div');
          chain.style.cssText='display:flex;align-items:center;gap:8px;flex-wrap:wrap';
          const bg=make('button','Remove background'), shape=make('button','Create mesh'), resolution=make('select');
          resolution.setAttribute('aria-label','BLIP resolution');
          for(const res of ['512','1024'])resolution.add(new Option('BLIP-3D '+res,'blip'+res));
          for(const b of [shape,bg])b.type='button';
          const next=(op,extra)=>guard(async()=>{
            if(active)return;
            active=(await call(op,{id:job.id,approved:true,...extra})).job_id;
            result.replaceChildren();sessionJobs().catch(()=>{});poll();
          });
          bg.onclick=()=>next('remove_background',{});
          shape.onclick=()=>{
            if(confirm('BLIP-3D weights are for non-commercial use. Confirm non-commercial use and start generation?'))
              next('image_to_shape',{model:resolution.value,noncommercial_confirmed:true,views:views.map(v=>v.value).filter(Boolean)});
          };
          const source=make('button','Create GeoFunc source');
          source.type='button';
          source.title='Code Any Shape 4B · Generates editable text only';
          source.onclick=()=>{if(confirm('Generate editable GeoFunc source with Code Any Shape 4B? The program will not run.'))next('image_to_shape',{model:'cas4'});};
          const extra=make('div');
          const refs=[...artifacts].filter(([k,f])=>k!==job.id && /\.(png|jpe?g|webp)$/i.test(f.file));
          const views=[];
          if(refs.length){
            for(let i=0;i<Math.min(refs.length,3);i++){
              const view=make('select');
              view.setAttribute('aria-label','BLIP additional view '+(i+1));fit(view);
              view.add(new Option('Optional BLIP view '+(i+2),''));
              for(const [k,f] of refs)view.add(new Option(f.file,k));
              views.push(view);extra.append(view);
            }
          }
          chain.append(bg,resolution,extra,shape,source);
          result.append(chain);
        }
        if(job.file?.toLowerCase().endsWith('.glb')){
          const available=[...artifacts].filter(([_,out])=>/\.(png|jpg|jpeg|webp)$/i.test(out.file));
          if(available.length){
            const panel=make('div'),reference=make('select'),method=make('select'),apply=make('button','Process mesh');
            panel.style.cssText='display:grid;gap:8px;min-width:0';
            fit(reference);fit(method);apply.type='button';
            method.setAttribute('aria-label','Mesh processor');
            reference.setAttribute('aria-label','Color reference');
            reference.add(new Option('Select a color reference',''));
            for(const [id,out] of available)reference.add(new Option(out.file.split('/').pop()+' · '+id.slice(0,6),id));
            const license=make('a','Review Hunyuan3D Paint 2.1 model license');
            license.href='https://huggingface.co/tencent/Hunyuan3D-2.1/blob/0b94677654c57bb9a6b6845cd7b704ccf551d327/LICENSE';
            license.target='_blank';license.rel='noreferrer';license.hidden=true;
            const alignNote=make('small','Direct3D 1.1 refines existing geometry: select a matching aligned front-view PNG, not a texture photo. Source GLB is preserved.','note');
            const update=()=>{
              const direct=method.value==='studio:direct3d11';
              for(const option of reference.options)option.disabled=direct&&!!option.value&&!available.some(([id,out])=>id===option.value&&/\.png$/i.test(out.file));
              if(reference.selectedOptions[0]?.disabled)reference.value='';
              apply.disabled=!reference.value||!method.value;license.hidden=method.value!=='studio:paint';alignNote.hidden=!direct;
            };
            function rebuildMethods(){
              const previous=method.value;
              method.replaceChildren(...meshMethods(saved,models).map(([key,label])=>new Option(label,key)));
              if([...method.options].some(o=>o.value===previous))method.value=previous;
              update();
            }
            rebuildMethods();refreshMeshMethods=()=>{if(method.isConnected)rebuildMethods();};
            reference.onchange=method.onchange=update;
            apply.onclick=()=>guard(async()=>{
              if(active||!reference.value||!method.value)return;
              const direct=method.value==='studio:direct3d11';
              const body={id:method.value,action:direct?'refine':'texture',approved:true,model_job:job.id,image_job:reference.value};
              if(direct){
                if(!available.some(([id,out])=>id===reference.value&&/\.png$/i.test(out.file)))return;
                if(!window.confirm('Confirm the selected coarse GLB and matching aligned front-view PNG. Direct3D 1.1 refines geometry; the original GLB remains unchanged.'))return;
                body.aligned=true;
              }
              if(method.value==='studio:paint'){
                if(!window.confirm('Do you accept the Tencent Hunyuan3D 2.1 Community License for this use? It excludes the EU, United Kingdom and South Korea, including generated outputs, and has use and redistribution restrictions. Review the model license link first. Paint 2.1 uses a local WanGP runtime.'))return;
                body.paint_terms=true;
              }
              active=(await call('run_model',body)).job_id;
              result.replaceChildren();sessionJobs().catch(()=>{});poll();
            });
            panel.append(make('small','Requires the selected engine and its local weights. Setup is checked before processing.','note'),method,reference,license,alignNote,apply);
            result.append(panel);
          }
        }
        if(job.file?.endsWith('.wav')){
          const speech=make('button','Transcribe with Whisper Tiny English');
          speech.type='button';
          speech.onclick=()=>guard(async()=>{
            active=(await call('transcribe',{id:job.id,approved:true})).job_id;
            result.replaceChildren();sessionJobs().catch(()=>{});poll();
          });
          result.append(speech);
        }
      }else timer=setTimeout(poll,500);
    }catch(e){
      if(!card.isConnected||active!==id||epoch!==pollEpoch)return;
      // A temporary bridge failure does not mean the actual job stopped.
      if(['Unknown session job.','Job history was cleared.'].includes(e.message)){active=null;sessionJobs().catch(()=>{});}
      else{tracking.hidden=false;reconnect.hidden=false;}
      status.textContent=e.message;controls();
    }
  }
  const start=kind=>{
    if(active||refreshingVerification||(kind==='submit'?run.disabled:verify.disabled))return;
    return guard(async()=>{
    const m=current();if(!m)return;
    const body={id:m.id};
    if(kind==='submit'){
      body.approved=true;
      if(!presets.hidden&&quality.value)body.preset=quality.value;
      if(textNeeded())body.prompt=prompt.value;
      if(['geofunc','image_to_shape','text_to_shape'].includes(task.value)){
        const source=task.value==='geofunc';
        if(!confirm(m.fixed_geometry?'Generate with the selected fixed Native geometry model?':source?'Generate editable GeoFunc text only? No program will run.':'Confirm non-commercial BLIP-3D use for this job?'))return;
        kind=source?'image_to_shape':task.value;
        delete body.id;body.model=m.id;
        if(!source&&!m.fixed_geometry){
          body.noncommercial_confirmed=true;
          body.geometry_only=inputs.querySelector('[data-field=output]').value==='geometry';
        }
        if(kind==='image_to_shape')body.id=inputs.querySelector('[data-field=image_job]').value;
      }else if(task.value!=='prompt'){
        kind='run_model';body.action=task.value;
        for(const el of inputs.querySelectorAll('select'))if(el.value)body[el.dataset.field]=el.value;
        if(task.value==='design')body.direction=direction.value;
        if(task.value==='clone'){
          if(!confirm('Do you have permission to clone this voice and use the selected recording?'))return;
          body.authorized=true;
          if(!direction.hidden&&direction.value.trim())body.transcript=direction.value.trim();
        }
      }
    }
    result.replaceChildren();
    active=(await call(kind,body)).job_id;
    clearTimeout(timer);sessionJobs().catch(()=>{});poll();
    });
  };
  prompt.rows=3;prompt.maxLength=20000;prompt.placeholder='Enter a prompt or script';prompt.setAttribute('aria-label','Prompt or script');
  result.style.cssText='max-height:180px;overflow:auto;white-space:pre-wrap;user-select:text';
  status.setAttribute('role','status');hint.setAttribute('role','status');
  for(const item of [select,model,prompt])item.style.cssText='width:100%;min-width:0;box-sizing:border-box';
  for(const item of [refresh,verify,stop,run])item.type='button';
  row.style.cssText='display:grid;gap:8px;min-width:0;padding-block:12px';
  actions.style.cssText='display:flex;gap:8px;flex-wrap:wrap';
  actions.append(run,verify,refresh,stop);
  row.append(tracking,modelLabel,model,info,task,presets,inputs,direction,prompt,actions,status,result);
  details.append(make('summary','Local diagnostics and test run'),row);
  card.append(make('h3','CreativeStudio Engine'),label,select,desc,warmLabel,scope,hint,details);
  parent.append(card);
  task.onchange=bindInputs;direction.oninput=controls;direction.hidden=task.hidden=true;
  model.onchange=()=>{bindTasks();status.textContent='';result.replaceChildren();};
  select.onchange=()=>guard(async()=>{
    saved=(await call('configure',{mode:select.value})).mode;
    hint.textContent='Backend saved.';explain();refreshMeshMethods();
  });
  warm.onchange=()=>guard(async()=>{const old=!warm.checked;try{warm.checked=(await call('trellis_persistence',{enabled:warm.checked})).enabled===true;hint.textContent=warm.checked?'Persistent native TRELLIS enabled. Automatic and External unchanged.':'Persistent native TRELLIS disabled.';}catch(e){warm.checked=old;throw e;}});
  refresh.onclick=()=>guard(async()=>{await list();await sessionJobs();});
  resume.onchange=()=>{if(!busy&&!refreshingVerification&&resume.value)trackExisting(resume.value);};
  reconnect.onclick=()=>{if(!busy&&!refreshingVerification&&active)trackExisting(active);};
  prompt.oninput=controls;
  details.ontoggle=()=>{if(details.open&&!loaded)guard(async()=>{await list();await sessionJobs();});};
  verify.onclick=()=>start('verify');run.onclick=()=>start('submit');
  stop.onclick=async()=>{try{if(active)await call('cancel',{id:active});}catch(e){status.textContent=e.message;}};
  guard(async()=>{
    const settings=await call('info');saved=settings.mode;select.value=saved;explain();warmLabel.hidden=!(settings.operations||[]).includes('trellis_persistence');warm.checked=settings.trellis_persistence===true;
    trackSupported=(settings.operations||[]).includes('session_jobs');
    const jobs=await sessionJobs();
    const ongoing=jobs.find(j=>['queued','running','loading','canceling'].includes(j.status));
    if(ongoing){details.open=true;active=ongoing.id;resume.value=active;controls();}
    try{if(details.open)await list();}
    finally{if(ongoing&&active===ongoing.id&&card.isConnected)trackExisting(ongoing.id);}
  });
};




