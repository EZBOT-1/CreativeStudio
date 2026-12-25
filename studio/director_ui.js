/* Local storyboard, script and shot editor. Assembly always uses attached media. */
(() => {
 const e=(tag,text,cls)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n};
 const clone=data=>JSON.parse(JSON.stringify(data));
 const fileUrl=segments=>segments.split('/').map(encodeURIComponent).join('/');
 window.mountDirectorStudio=async(host)=>{
  const root=e('section',null,'studio-director'),top=e('section',null,'card'),body=e('section',null,'card');
  const projects=e('select'),open=e('button','Open project'),create=e('button','New film','primary');
  const save=e('button','Save project'),discard=e('button','Discard unsaved changes'),importMedia=e('button','Import media');
  const assemble=e('button','Create editable timeline','primary'),gaps=e('input');
  const status=e('p','Opening Director Studio.','status'),editor=e('div'),shots=e('div');
  const info=e('p','Write a script, plan each shot, and attach the media you want to use. Creating a timeline assembles the attached assets; it does not generate missing shots.','note');
  let project=null,model=null,saved=null,dirty=false,busy=false;
  function group(...children){const node=e('div',null,'actions');node.append(...children);return node}
  function label(name,control){const field=e('label',name);field.append(control);return field}
  function control(button,fn){button.type='button';button.onclick=run(fn)}
  function run(fn){return async()=>{
   if(busy)return;busy=true;sync();
   try{await fn()}catch(error){status.textContent=String(error)}
   finally{busy=false;sync()}
  }}
  function sync(){
   root.dataset.unsaved=String(dirty);
   open.disabled=busy||dirty||!projects.value;
   create.disabled=busy||dirty;
   save.disabled=discard.disabled=busy||!project||!dirty;
   importMedia.disabled=busy||!project;
   assemble.disabled=busy||!project||!model?.scenes?.some(shot=>shot.visual);
   gaps.disabled=busy||!project;
   body.inert=busy||!project;
  }
  function changed(){dirty=true;status.textContent='Unsaved changes.';sync()}
  function setProject(row){project=row;model=clone(row.document);saved=clone(model);dirty=false;draw();sync()}
  async function list(){
   const all=await pywebview.api.director_projects();
   if(!root.isConnected)return;
   projects.replaceChildren(new Option('Choose a film',''));
   for(const row of all)projects.add(new Option(row.title+' · '+new Date(row.updated*1000).toLocaleString(),row.id));
   if(project)projects.value=project.id;
   sync();
  }
  projects.setAttribute('aria-label','Saved films');projects.onchange=sync;
  gaps.type='checkbox';gaps.setAttribute('role','switch');status.setAttribute('role','status');
  top.append(group(projects,open,create),group(importMedia,save,discard),group(assemble,label('Allow black gaps for shots without a picture',gaps)));
  body.append(editor,shots);
  root.append(e('h1','Director Studio'),info,top,body,status);
  host.append(root);sync();
  control(create,async()=>{setProject(await pywebview.api.director_create());await list();status.textContent='New film saved. Add a shot to get started.'});
  control(open,async()=>{setProject(await pywebview.api.director_open(projects.value));status.textContent='Film reopened.'});
  async function saveNow(){model=clone(await pywebview.api.director_save(project.id,model));saved=clone(model);dirty=false;draw();await list()}
  control(save,async()=>{await saveNow();status.textContent='Director project saved.'});
  control(discard,async()=>{model=clone(saved);dirty=false;draw();status.textContent='Unsaved changes discarded.'});
  control(importMedia,async()=>{
   const result=await pywebview.api.director_pick_media(project.id);
   if(result){project.media=result;draw();status.textContent='Media imported. Choose it in your shot.'}
  });
  control(assemble,async()=>{
   if(dirty)await saveNow();
   const result=await pywebview.api.director_assemble(project.id,gaps.checked);
   status.textContent='Created editable timeline.';
   window.studioOpenTimelineProject(result.id)
  });
  function textInput(value,max,onchange,rows){
   const input=e(rows?'textarea':'input');if(rows)input.rows=rows;
   input.value=value;input.maxLength=max;
   input.oninput=()=>{onchange(input.value);changed()};
   return input;
  }
  function number(value,min,max,step,onchange){
   const input=e('input');input.type='number';
   input.value=value;input.min=min;input.max=max;input.step=step;input.style.width='7rem';
   input.onchange=()=>{if(input.checkValidity()&&input.value!==''){onchange(Number(input.value));changed()}else input.value=value};
   return input;
  }
  function assetMenu(kind,current,choose){
   const select=e('select');select.add(new Option('None',''));
   for(const row of project.media){
    if(!row.kinds.some(k=>kind==='audio'?k==='audio':k==='video'||k==='image'))continue;
    select.add(new Option(row.filename.replace(/^[a-f0-9]+-/,''),row.media));
   }
   select.value=current?.media||'';
   select.onchange=()=>choose(project.media.find(row=>row.media===select.value));
   return select;
  }
  async function openGenerator(scene){
   if(dirty)await saveNow();
   const film=project.id,shot=scene.id;
   const previous=await pywebview.api.director_shot_status(film,shot);
   const choices=await pywebview.api.director_shot_models();
   const dialog=e('dialog',null,'studio-dialog'),mode=e('select'),seed=e('input');
   const review=e('button','Review shot generation'),start=e('button','Generate reviewed shot','primary');
   const cancel=e('button','Cancel generation'),attach=e('button','Attach this output'),close=e('button','Close');
   const request=e('p',null,'note'),state=e('p',null,'status'),preview=e('div');
   const controls=group(review,start,cancel,attach,close);
   for(const node of controls.children)node.type='button';
   const available=new Map(choices.map(model=>[model.id,model]));
   mode.add(new Option('Choose an installed local model',''));
   for(const model of choices)mode.add(new Option(model.name+' ('+model.kind+')',model.id));
   mode.value=available.has(previous?.model)?previous.model:'';
   seed.type='number';seed.min=0;seed.max=4294967295;seed.step=1;seed.required=true;seed.value=previous?.seed??0;
   state.setAttribute('role','status');
   let plan=null,current=previous,acting=false,refreshing=false,previewUrl=null;
   dialog.append(e('h2','Generate '+scene.name),e('p','This sends one saved visual prompt to a supported built-in local workflow. The result won’t replace the shot until you attach it. Clip length and output size follow the model defaults.','note'),
       group(label('Local model',mode),label('Generation seed',seed)),request,state,preview,controls);
   function update(){
    const working=['Starting','Queued','Running'].includes(current?.status);
    review.disabled=acting||working||!available.has(mode.value)||!seed.checkValidity();
    start.disabled=acting||working||!plan;
    cancel.hidden=!working;cancel.disabled=acting;
    attach.hidden=current?.status!=='Ready';attach.disabled=acting;
    mode.disabled=seed.disabled=working||acting;
    if(!choices.length)request.textContent='No supported prompt-only models are installed. Manage Models to install one.';
    if(current){
      state.textContent=current.status+' · '+current.message;
      const rel=current?.status==='Ready'?current.asset?.path:null;
      if(rel!==previewUrl){
       preview.replaceChildren();previewUrl=rel;
       if(typeof rel==='string'&&rel.startsWith('generated/')&&!rel.split('/').includes('..')){
        const media=e(current.kind==='image'?'img':'video');
        media.style.cssText='max-width:100%;max-height:15rem';
        if(current.kind==='image')media.alt='Generated shot preview';
        else {media.controls=true;media.preload='metadata'}
        media.src=fileUrl(rel);preview.append(media);
       }
      }
    }
   }
   function invalidate(){plan=null;request.textContent='';update()}
   mode.onchange=seed.oninput=invalidate;
   async function action(fn){
    if(acting||!dialog.open)return;
    acting=true;update();
    let error=null;
    try{await fn()}catch(failure){error=failure}
    finally{acting=false;update();if(error)state.textContent=String(error)}
   }
   review.onclick=()=>action(async()=>{
    plan=await pywebview.api.director_shot_review(film,shot,mode.value,Number(seed.value));
    request.textContent=plan.name+' · seed '+plan.seed+' · '+plan.prompt;
   });
   start.onclick=()=>action(async()=>{
    if(!plan)return;
    current=await pywebview.api.director_shot_start(film,shot,plan.model,plan.seed,plan.review,true);
    plan=null;request.textContent='';
   });
   cancel.onclick=()=>action(async()=>{await pywebview.api.director_shot_cancel(film,shot,current.task_id)});
   attach.onclick=()=>action(async()=>{
    const updated=await pywebview.api.director_shot_attach(film,shot,current.task_id,true);
    if(root.isConnected&&project?.id===film)setProject(updated);
    dialog.close();status.textContent='Generated media attached to the saved shot.';
   });
   close.onclick=()=>dialog.close();
   document.body.append(dialog);dialog.showModal();update();
   const watch=setInterval(async()=>{
    if(acting||refreshing||!['Queued','Running','Starting'].includes(current?.status))return;
    refreshing=true;
    try{current=await pywebview.api.director_shot_status(film,shot);update()}
    catch(error){state.textContent=String(error)}
    finally{refreshing=false}
   },650);
   dialog.addEventListener('close',()=>{clearInterval(watch);dialog.remove()},{once:true});
  }
  function draw(){
   editor.replaceChildren();shots.replaceChildren();if(!model)return;
   const title=textInput(model.title,120,value=>model.title=value);
   const story=textInput(model.script,24000,value=>model.script=value,5);
   const fps=e('select');for(const value of [24,25,30,50,60])fps.add(new Option(String(value),String(value)));
   fps.value=model.fps;fps.onchange=()=>{model.fps=Number(fps.value);changed();draw()};
   editor.append(e('h2','Script'),label('Film title',title),label('Story and narration',story),
      group(label('Width',number(model.width,64,3840,2,v=>model.width=v)),
      label('Height',number(model.height,64,3840,2,v=>model.height=v)),label('Frame rate',fps)));
   const add=e('button','Add shot');add.type='button';add.disabled=model.scenes.length>=32;
   add.onclick=()=>{
    if(model.scenes.length>=32)return;
    const id=Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,'0')).join('');
    model.scenes.push({id,name:'Shot '+(model.scenes.length+1),script:'',prompt:'',camera:'',
                       length:model.fps*3,visual:null,audio:null});changed();draw()
   };
   shots.append(e('h2','Storyboard and shot list'),add);
   let start=0;
   for(const [at,scene] of model.scenes.entries()){
    const tile=e('section',null,'card'),position=e('p','Starts at frame '+start,'note');
    const heading=e('h3',(at+1)+'. '+scene.name);start+=scene.length;
    const up=e('button','Move earlier'),down=e('button','Move later'),remove=e('button','Delete shot');
    const meta=e('div',null,'native-settings');
    up.type=down.type=remove.type='button';up.disabled=at===0;down.disabled=at===model.scenes.length-1;
    const move=delta=>{const to=at+delta;[model.scenes[at],model.scenes[to]]=[model.scenes[to],model.scenes[at]];changed();draw()};
    up.onclick=()=>move(-1);down.onclick=()=>move(1);remove.onclick=()=>{model.scenes.splice(at,1);changed();draw()};
    const name=textInput(scene.name,100,v=>{scene.name=v;heading.textContent=(at+1)+'. '+v});
    const script=textInput(scene.script,3000,v=>scene.script=v,2);
    const prompt=textInput(scene.prompt,3000,v=>scene.prompt=v,3);
    const camera=textInput(scene.camera,2000,v=>scene.camera=v,2);
    const draft=e('button','Draft prompt from this shot');
    draft.type='button';draft.onclick=()=>{
     scene.prompt=[scene.name,scene.script,scene.camera&&'Camera: '+scene.camera].filter(Boolean).join('. ').slice(0,3000);
     prompt.value=scene.prompt;changed()
    };
    const toGenerate=e('button','Use prompt in Video Generate');
    toGenerate.type='button';toGenerate.onclick=run(async()=>{
     if(!scene.prompt.trim())throw Error('Write a visual prompt for this shot first.');
     const value=scene.prompt;if(dirty)await saveNow();window.studioOpenDirectorPrompt(value)
    });
    const shotGenerate=e('button','Generate this shot');
    shotGenerate.type='button';shotGenerate.onclick=run(()=>openGenerator(scene));
    tile.append(group(heading,up,down,remove),position,meta);
    meta.append(label('Shot name',name),label('Shot narration / action',script),label('Visual prompt',prompt),
       label('Camera notes',camera),group(draft,toGenerate,shotGenerate),
       label('Length (frames)',number(scene.length,1,108000,1,v=>{scene.length=v;queueMicrotask(draw)})));
    const visual=assetMenu('picture',scene.visual,row=>{
     scene.visual=row?{kind:row.kinds.find(k=>k==='image'||k==='video'),media:row.media,trim:0}:null;changed();draw()
    });
    const audio=assetMenu('audio',scene.audio,row=>{scene.audio=row?{media:row.media,trim:0,volume:1}:null;changed();draw()});
    meta.append(label('Picture for shot',visual),label('Audio for shot',audio));
    if(scene.visual?.kind==='video')meta.append(label('Video trim (frames)',number(scene.visual.trim,0,108000,1,v=>scene.visual.trim=v)));
    if(scene.audio)meta.append(label('Audio trim (frames)',number(scene.audio.trim,0,108000,1,v=>scene.audio.trim=v)),
      label('Audio volume',number(scene.audio.volume,0,4,.01,v=>scene.audio.volume=v)));
    if(scene.visual){
     const media=e(scene.visual.kind==='image'?'img':'video');
     media.style.cssText='max-width:100%;max-height:14rem;border-radius:calc(.5rem * var(--studio-round-scale,1))';
     media.src=fileUrl('director-projects/'+project.id+'/'+scene.visual.media);
     if(scene.visual.kind==='image'){media.alt=scene.name;media.loading='lazy'}
     else {media.controls=true;media.preload='metadata'}
     tile.append(media);
    }
    shots.append(tile)
   }
   sync()
  }
  try{await list();status.textContent='Create or reopen a film project.'}
  catch(error){status.textContent=String(error)}
 };
})();
