(() => {
 const e=(tag,text,cls)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n};
 window.mountSoundEffects=async host=>{
  const api=pywebview.api,card=e('section',null,'card'),form=e('form'),status=e('p','Checking local model availability.','note');
  const preview=e('div'),choices=e('div',null,'template-input-choices'),notes=e('p','','note'),terms=e('p','','note');
  const label=(name,input,parent=form)=>{const row=e('label',name,'world-entry-field');row.append(input);parent.append(row);return input};
  const model=label('Local sound-effects model (required)',e('select'),choices),duration=label('Duration (seconds)',e('input'),choices);
  const steps=label('Inference steps',e('input'),choices),seed=label('Seed (optional)',e('input'),choices);
  const prompt=label('Sound description (required)',e('textarea')),negative=label('Sounds to avoid (optional)',e('input'));
  for(const [input,min,max,value,increment] of [[duration,1,20,4,.1],[steps,10,100,30,1],[seed,0,4294967295,'',1]]){
   input.type='number';input.min=min;input.max=max;input.value=value;input.step=increment;
  }
  duration.required=steps.required=prompt.required=true;prompt.maxLength=1000;prompt.rows=3;
  prompt.placeholder='Example: one heavy old wooden door creak, then a quiet latch click';
  negative.maxLength=500;for(const [key,control] of Object.entries({duration,steps,seed,prompt,negative}))window.studioDraft.bind('sound-effects',key,control);window.studioDraft.bind('sound-effects','model',model,{restoreNow:false});
  const actions=e('div',null,'actions'),go=e('button','Generate sound effect','primary'),cancel=e('button','Cancel sound-effect task'),install=e('button','Review local setup'),license=e('button','Open publisher and license');
  go.type='submit';cancel.type=install.type=license.type='button';go.disabled=true;cancel.disabled=true;
  actions.append(go,cancel,install,license);choices.before(notes,terms);form.prepend(choices,notes,terms);form.append(actions);
  status.setAttribute('role','status');
  card.append(e('h1','Sound Effects'),e('p','Generate a short audio clip from a prompt using your local model. No voice cloning or cloud generation.','note'),form,status,preview);host.append(card);
  let rows=[],running=false,submitting=false,active=null,last=null;
  const selected=()=>rows.find(row=>row.id===model.value);
  function readiness(){
   const row=selected();
   if(!row)return 'No supported local sound-effects recipe is available.';
   if(row.ready)return 'Ready. Describe a sound effect and choose Generate.';
   if(row.installed)return row.catalog_status||'Model files found. Local runtime setup or compatibility check needed.';
   return row.install_enabled?'Setup needed. Choose Review local setup.':row.catalog_status||'Publisher access or compatible setup needed.';
  }
  function show(){
   const row=selected();go.disabled=running||!row?.ready;cancel.disabled=!running||!active;
   install.hidden=!!row?.installed||!row?.install_enabled;
   install.disabled=running;model.disabled=running;
   if(!row)return;
   duration.min=row.min_seconds;duration.max=row.max_seconds;
   if(Number(duration.value)>row.max_seconds)duration.value=row.max_seconds;
   terms.textContent=row.terms;
   notes.textContent=[row.catalog_status,row.memory_label,row.hardware_note].filter(Boolean).join(' · ');
  }
  async function load(){
   const old=model.value;
   rows=await api.sound_fx_models();if(!card.isConnected)return;
   model.replaceChildren(...rows.map(row=>new Option(row.name+(row.installed?'':' (setup required)'),row.id)));
   if(!window.studioDraft.restore('sound-effects','model',model)&&rows.some(row=>row.id===old))model.value=old;
   if(!running&&!submitting)status.textContent=readiness();
   show();
  }
  model.onchange=()=>{last=null;preview.replaceChildren();status.textContent=readiness();show()};
  install.onclick=()=>{const row=selected();if(row)reviewCatalogInstall(row,()=>load().catch(error=>status.textContent=String(error)))};
  license.onclick=async()=>{try{if(selected())await api.chat_open_web_url(selected().publisher)}catch(error){status.textContent=String(error)}};
  form.onsubmit=async event=>{
   event.preventDefault();if(running||!selected()?.ready)return;
   const id=model.value;active=id;running=true;submitting=true;last=null;preview.replaceChildren();show();
   try{
    const reply=await api.sound_fx_start(id,prompt.value,{duration:duration.valueAsNumber,steps:steps.valueAsNumber,
      seed:seed.value===''?null:seed.valueAsNumber,negative_prompt:negative.value},true);
    status.textContent=reply;
    if(reply!=='Added to Tasks.'){running=false;active=null;show()}
   }catch(error){running=false;active=null;status.textContent=String(error);show()}finally{submitting=false}
  };
  cancel.onclick=async()=>{if(active)try{status.textContent=await api.sound_fx_cancel(active)}catch(error){status.textContent=String(error)}};
  const timer=setInterval(async()=>{
   if(!card.isConnected){clearInterval(timer);return}
   const id=active||model.value;
   if(!id||submitting)return;
   try{
    const result=await api.sound_fx_status(id);
    if(!card.isConnected||id!==(active||model.value))return;
    if(result.running)active=id;
    if(active||result.url)status.textContent=result.message||'Ready';
    running=!!result.running;
    if(!running)active=null;
    if(result.url&&result.url!==last){
     last=result.url;
     const audio=e('audio');audio.controls=true;audio.src=result.url;audio.preload='metadata';
     const save=e('button','Save WAV');save.type='button';
     save.onclick=async()=>{try{const file=await api.save_generated_asset(result.url);if(file)status.textContent='Saved WAV.'}catch(error){status.textContent=String(error)}};
     const seconds=result.metrics?.audio_duration_s;
     preview.replaceChildren(audio,e('p',Number.isFinite(seconds)?seconds.toFixed(2)+' seconds of generated audio.':'Generated WAV.','note'),save);
    }
    show();
   }catch(error){if(running)status.textContent='Could not read this task. See Downloads & Tasks.'}
  },1000);
  document.addEventListener('taskfinished',function done(event){
   if(!card.isConnected){document.removeEventListener('taskfinished',done);return}
   if(event.detail?.section==='models')load().catch(error=>status.textContent=String(error));
  });
  try{await load()}catch(error){status.textContent=String(error)}
 };
})();

