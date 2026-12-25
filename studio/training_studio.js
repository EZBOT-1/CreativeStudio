/* Training Studio prepares datasets locally. The desktop owns all file pickers. */
(() => {
  const element = (tag, text, className) => {
    const node = document.createElement(tag);
    if (text != null) node.textContent = text;
    if (className) node.className = className;
    return node;
  };
  function mount(page) {
    const intro = element('section', null, 'card training-body');
    const tabs = element('div', null, 'training-tabs');
    const panel = element('section', null, 'card training-body');
    const status = element('output', '', 'note training-status');
    const dataTab = element('button', 'Datasets');
    const exportTab = element('button', 'Export');
    const trainableTab = element('button','Trainable Models');
    const planningTab = element('button', 'Local plan');
    const runnerTab = element('button', 'Setup & Run');
    const languageTab = element('button','Language LoRA');
    const mediaTab = element('button','Media prep');
    const allTabs = [dataTab, trainableTab, planningTab, runnerTab, languageTab, mediaTab, exportTab];
    const tabModes = ['datasets', 'trainable', 'plan', 'runner', 'language', 'media', 'export'];
    let current = 'datasets', active = null, projects = [], locked = false;
    let planMode = 'automatic', planTask = 'image', profile = 'balanced', activePlan = null;
    let expertSettings = null;
    let runnerSetup = null, runHistory = [], refreshTimer = null;
    let captionSetup = null, captionTimer = null, qualitySetup = null, qualityTimer = null;
    function setStatus(text) { status.textContent = text; }
    tabs.setAttribute('role', 'tablist');
    tabs.setAttribute('aria-label', 'Training Studio');
    panel.setAttribute('role', 'tabpanel');
    panel.id = 'training-studio-panel';
    status.setAttribute('aria-live', 'polite');
    const headline = element('h1', 'Training Studio');
    intro.append(headline, element('p', 'Prepare private image datasets and opt in to locally configured CPU LoRA training. Nothing is downloaded automatically.', 'note'), tabs);
    allTabs.forEach((tab, i) => {
      window.studioDecorateModeTab?.(tab,['models','models','transcript','training','chat','media','download'][i]);
      tab.id = 'training-studio-tab-' + tabModes[i];
      tab.type = 'button';
      tab.setAttribute('role', 'tab');
      tab.setAttribute('aria-controls', panel.id);
      tab.addEventListener('click', () => { current = tabModes[i]; draw(); if (current === 'runner') refreshRunner(); if (current === 'datasets' && active) { refreshCaptions(); refreshQuality(); } });
      tab.addEventListener('keydown', e => {
        if (!['ArrowLeft','ArrowRight','Home','End'].includes(e.key)) return;
        e.preventDefault();
        const next = e.key === 'Home' ? 0 : e.key === 'End' ? allTabs.length-1 :
          (i + (e.key === 'ArrowRight' ? 1 : -1) + allTabs.length) % allTabs.length;
        current = tabModes[next]; draw(); allTabs[next].focus(); if (current === 'runner') refreshRunner(); if (current === 'datasets' && active) { refreshCaptions(); refreshQuality(); }
      });
      tabs.append(tab);
    });
    page.replaceChildren(intro, panel, status);
    async function bridge(method, ...args) {
      const impl = window.pywebview?.api?.[method];
      if (!impl) throw Error('Open the Windows desktop app to manage local datasets.');
      return impl(...args);
    }
    async function task(pending, fn) {
      if (locked) return;
      locked = true; setStatus(pending);
      panel.setAttribute('aria-busy', 'true');
      const controls = [...panel.querySelectorAll('button,select,input,textarea')].filter(control => !control.disabled);
      controls.forEach(control => control.disabled = true);
      try { await fn(); }
      catch (error) { setStatus(error?.message || String(error)); }
      finally {
        locked = false;
        panel.removeAttribute('aria-busy');
        controls.forEach(control => control.disabled = false);
        if (page.contains(panel)) draw();
      }
    }
    function label(parent, name, input) {
      const wrap = element('label', null, 'training-label');
      wrap.append(element('span', name), input); parent.append(wrap); return input;
    }
    function numeric(parent, title, value, min, max) {
      const input = element('input'); input.type = 'number';
      input.min = min; input.max = max; input.step = 1;
      input.value = value; input.required = true;
      return label(parent, title, input);
    }
    const counts = p => p.images.reduce((sum, row) => { sum[row.split]++; return sum; }, {train:0, validation:0, excluded:0});
    function drawSelection() {
      const selector = element('select');
      selector.append(new Option('Choose a saved dataset', ''));
      for (const p of projects) selector.append(new Option(p.name + ' · ' + p.count + ' images', p.id));
      selector.value = active?.id || '';
      selector.disabled = locked;
      label(panel, 'Saved dataset', selector);
      selector.onchange = () => {
        const id = selector.value;
        activePlan = null;
        if (!id) { active = null; draw(); return; }
        task('Opening dataset…', async () => {
          active = await bridge('training_dataset_open', id); await refreshCaptions(false); await refreshQuality(false); setStatus('Dataset opened.');
        });
      };
    }
    function selection(parent, title, values, value, onChange) {
      const input = element('select');
      for (const [key, text] of values) input.append(new Option(text, key));
      input.value = value;
      if (onChange) input.onchange = () => onChange(input.value);
      return label(parent, title, input);
    }
    async function refreshRunner(update=true) {
      try {
        [runnerSetup,runHistory,captionSetup] = await Promise.all([bridge('training_setup_status'),bridge('training_run_list'),bridge('training_caption_status')]);
        if (update && !locked && current === 'runner' && page.contains(panel)) draw();
      } catch (error) {
        if (current === 'runner') setStatus(error?.message || String(error));
      }
      if (refreshTimer) { clearTimeout(refreshTimer); refreshTimer=null; }
      if (runnerSetup?.busy && current==='runner' && page.contains(panel))
        refreshTimer=setTimeout(()=>refreshRunner(),2000);
    }
    async function refreshCaptions(update=true) {
      try {
        const wasBusy=captionSetup?.busy;
        captionSetup=await bridge('training_caption_status');
        if (wasBusy && !captionSetup.busy && active) active=await bridge('training_dataset_open',active.id);
        if (update && !locked && current==='datasets' && page.contains(panel)) draw();
      } catch(error) {
        if (current==='datasets') setStatus(error?.message||String(error));
      }
      if (captionTimer) { clearTimeout(captionTimer); captionTimer=null; }
      if (captionSetup?.busy && current==='datasets' && page.contains(panel))
        captionTimer=setTimeout(()=>refreshCaptions(),2000);
    }
    async function refreshQuality(update=true) {
      if(!active){qualitySetup=null;return;}
      const id=active.id;
      try{
        const data=await bridge('training_dataset_quality_status',id);
        if(active?.id!==id)return;
        qualitySetup={...data,id};
        if(update&&!locked&&current==='datasets'&&page.contains(panel))draw();
      }catch(error){
        if(current==='datasets')setStatus(error?.message||String(error));
      }
      if(qualityTimer){clearTimeout(qualityTimer);qualityTimer=null;}
      if(qualitySetup?.busy&&current==='datasets'&&page.contains(panel))
        qualityTimer=setTimeout(()=>refreshQuality(),1500);
    }
    function addQualityReview() {
      const box=element('section',null,'training-body');
      box.append(element('h3','Review image quality and duplicates'));
      box.append(element('p','Looks at image dimensions, brightness, contrast, thumbnail edges and similar image candidates. No suggestions are excluded automatically. Original files never change.','note'));
      const currentQuality=qualitySetup?.id===active.id?qualitySetup:null;
      const start=element('button',currentQuality?.busy?'Cancel dataset review':'Scan managed images'); start.type='button';
      start.onclick=()=>task(currentQuality?.busy?'Canceling the review…':'Scanning your local dataset…',async()=>{
        if(currentQuality?.busy) setStatus(await bridge('training_dataset_quality_cancel',active.id));
        else {await bridge('training_dataset_quality_scan',active.id,true);setStatus('Local dataset review queued in Tasks.');}
        await refreshQuality(false);
      });
      box.append(start);
      const choices=element('div',null,'training-options');
      const selector=selection(choices,'Image to include or exclude',active.images.map(i=>[i.id,i.source_name+(i.excluded?' · excluded':'')]),
                               active.images[0].id);
      const toggle=element('button','');toggle.type='button';
      function selected(){return active.images.find(item=>item.id===selector.value);}
      function updateToggle(){toggle.textContent=selected()?.excluded?'Include in dataset':'Exclude from dataset';}
      selector.onchange=updateToggle;updateToggle();
      function doToggle(row){
        const desired=!row.excluded;
        task('Saving dataset selection…',async()=>{
          active=await bridge('training_dataset_exclude',active.id,row.id,desired);activePlan=null;
          setStatus(desired?'Excluded from training and export. Original remains.':'Image included again.');
        });
      }
      toggle.onclick=()=>{const row=selected();if(row)doToggle(row);};
      choices.append(toggle);box.append(choices);
      const report=currentQuality?.report;
      if(report){
        const byId=new Map(active.images.map(item=>[item.id,item]));
        const detail=element('details');detail.append(element('summary','Review measurements for '+report.rows.length+' images'));
        const flags=report.rows.filter(row=>row.error||row.heuristic_flags?.length);
        const explanation=element('ul',null,'training-list');
        Object.entries(report.method||{}).forEach(([key,note])=>explanation.append(element('li',key+': '+note)));
        detail.append(element('p',flags.length+' images flagged. Simplified or dark art may be intentional. Review candidates yourself.','note'),explanation);
        const list=element('ul',null,'training-list');
        for(const metric of (flags.length?flags:report.rows).slice(0,120)){
          const row=byId.get(metric.id);
          if(!row)continue;
          const li=element('li',row.source_name+' · '+(metric.error||
            metric.width+'×'+metric.height+', mean brightness '+metric.brightness_0_255+', contrast '+metric.contrast_stddev+', edge detail '+metric.edge_detail_0_1020+
            (metric.heuristic_flags.length?' · '+metric.heuristic_flags.join(', '):'')));
          const action=element('button',row.excluded?'Include':'Exclude');action.type='button';action.onclick=()=>doToggle(row);
          li.append(' ',action);list.append(li);
        }
        detail.append(list);box.append(detail);
        const pairs=element('details');pairs.append(element('summary',report.near_duplicate_candidates.length+' possible near-duplicate pairs'));
        const pairList=element('ul',null,'training-list');
        for(const pair of report.near_duplicate_candidates){
          const left=byId.get(pair.left),right=byId.get(pair.right);
          if(!left||!right)continue;
          const item=element('li',left.source_name+' ↔ '+right.source_name+' · thumbnail hash distance '+pair.dhash_hamming_0_64+'/64');
          const compare=element('button','Show comparison');compare.type='button';
          compare.onclick=async()=>{
            compare.disabled=true;
            const display=element('div',null,'training-options');
            item.append(display);
            const datasetId=active.id;
            for(const row of [left,right]){
              const figure=element('figure'),image=element('img');
              image.alt=row.source_name;image.width=160;
              figure.append(image,element('figcaption',row.source_name));
              const choose=element('button',row.excluded?'Include':'Exclude');
              choose.type='button';choose.onclick=()=>doToggle(row);figure.append(choose);
              display.append(figure);
              try{image.src=await bridge('training_dataset_quality_thumbnail',datasetId,row.id);}
              catch(error){image.remove();figure.append(element('p',error?.message||String(error),'note'));}
            }
          };
          item.append(' ',compare);pairList.append(item);
        }
        pairs.append(pairList);box.append(pairs);
      }
      panel.append(box);
    }
    function addCaptionDrafts() {
      panel.append(element('h3','Local caption drafts'));
      panel.append(element('p', captionSetup?.message || 'See Setup & Run to verify the pinned local caption model.', 'note'));
      if (captionSetup?.busy) {
        const stop=element('button','Cancel caption drafting'); stop.type='button';
        stop.onclick=()=>task('Stopping caption drafting…',async()=>{
          setStatus(await bridge('training_caption_cancel')); await refreshCaptions(false);
        });
        panel.append(stop);
        return;
      }
      if (!captionSetup?.ready) return;
      const controls=element('div',null,'training-options');
      const permission=element('input'); permission.type='checkbox';
      const include=element('input'); include.type='checkbox';include.setAttribute('role','switch');
      label(controls,'I approve offline caption drafting for this dataset',permission);
      label(controls,'Also draft alternatives for my existing captions',include);
      const button=element('button','Draft next batch'); button.type='button'; button.disabled=true;
      permission.onchange=()=>button.disabled=!permission.checked;
      button.onclick=()=>{
        const requested=[active.id,permission.checked,include.checked];
        task('Queueing local caption drafting…',async()=>{
          const job=await bridge('training_caption_queue',...requested);
          setStatus(job.queued_images+' images queued for local CPU drafts. '+job.left_for_later+' left for later batches.');
          await refreshCaptions(false);
        });
      };
      controls.append(button); panel.append(controls);
    }
    function drawRunner() {
      panel.append(element('h2','Local trainer setup'),
        element('p','Connect a trusted, already installed Diffusers 0.43.0 training environment and a local SD 1.x Diffusers-format safetensors model. CPU only. No runtime, weights or data will be downloaded or uploaded.', 'note'));
      if (!runnerSetup) { panel.append(element('p','Checking setup…','note')); return; }
      panel.append(element('p',runnerSetup.message,'note'));
      const setup = element('div',null,'training-options');
      const trusted = element('input'); trusted.type='checkbox';
      label(setup,'I trust this locally installed runtime',trusted);
      const runtime = element('button','Verify runtime folder'); runtime.type = 'button';
      runtime.disabled = true;
      trusted.onchange=()=>runtime.disabled=!trusted.checked||runnerSetup.busy;
      runtime.onclick = () => task('Choose the local training-runtime folder…', async () => {
        const checked = await bridge('training_setup_choose_runtime',true);
        if (checked) { runnerSetup=checked; activePlan=null; setStatus('Runtime verified. Recheck your plan.'); }
        else setStatus('Runtime selection canceled.');
      });
      setup.append(runtime);
      const reviewed = element('input'); reviewed.type='checkbox';
      label(setup,'I reviewed the base model license',reviewed);
      const base = element('button','Verify base model folder'); base.type = 'button'; base.disabled=true;
      reviewed.onchange=()=>base.disabled=!reviewed.checked||runnerSetup.busy;
      base.onclick = () => task('Choose the local SD 1.x model folder…', async () => {
        const checked = await bridge('training_setup_choose_base',true);
        if (checked) { runnerSetup=checked; activePlan=null; setStatus('Base files verified. Recheck your plan.'); }
        else setStatus('Model selection canceled.');
      });
      setup.append(base);
      panel.append(setup);
      panel.append(element('h3','Offline caption model'));
      panel.append(element('p',captionSetup?.message || 'Verify local Florence data to enable draft captions.', 'note'));
      if (captionSetup?.source) {
        const official=element('p', 'Pinned model reference: '+captionSetup.source, 'note');
        panel.append(official);
      }
      const captionReview=element('input'); captionReview.type='checkbox';
      label(panel,'I reviewed the Florence model license',captionReview);
      const verifyCaption=element('button','Verify local caption model folder');
      verifyCaption.type='button'; verifyCaption.disabled=true;
      captionReview.onchange=()=>verifyCaption.disabled=!captionReview.checked||!runnerSetup.runtime||captionSetup?.busy;
      verifyCaption.onclick=()=>task('Verifying pinned Florence files…',async()=>{
        const result=await bridge('training_caption_choose',true);
        if (result) { captionSetup=result; setStatus('Local caption model verified.'); }
        else setStatus('Caption model selection canceled.');
      });
      panel.append(verifyCaption);
      if (runnerSetup.runtime) panel.append(element('p','Runtime: '+runnerSetup.runtime,'note'));
      if (runnerSetup.base_model) panel.append(element('p','Base model: '+runnerSetup.base_model,'note'));
      panel.append(element('h2','Run and checkpoints'));
      if (runnerSetup.busy) {
        const cancel = element('button','Cancel training'); cancel.type = 'button';
        cancel.onclick = () => task('Stopping the active worker…',async () => {
          setStatus(await bridge('training_run_cancel')); await refreshRunner(false);
        });
        panel.append(element('p','Training is active. See Tasks for current step progress.','note'),cancel);
      }
      if (!runnerSetup.busy && runnerSetup.ready) {
        const controls=element('div',null,'training-options');
        const consent=element('input'); consent.type='checkbox';
        label(controls,'I approve this local CPU run and have rights to use the dataset and base model.',consent);
        const go=element('button','Queue CPU training'); go.type='button'; go.disabled=true;
        const resume=element('button','Resume checkpoint'); resume.type='button'; resume.disabled=true;
        const restartable = runHistory.filter(item => item.status!=='finished' && item.checkpoints.some(key=>Number(key.split('-')[1])<item.steps));
        const resumeJob=selection(controls,'Saved checkpoints',[['','Choose a run'],...restartable.map(x=>[x.id,x.id.slice(0,8)+' · '+x.checkpoints[0]])],'');
        const enable = () => {
          go.disabled=!(consent.checked && active?.id && activePlan?.runnable && !runnerSetup.busy);
          resume.disabled=!(consent.checked && resumeJob.value && !runnerSetup.busy);
        };
        consent.onchange=enable; resumeJob.onchange=enable;
        go.onclick = () => task('Queueing approved local training…',async () => {
          await bridge('training_run_start',active.id,activePlan.settings,true,true);
          setStatus('CPU training queued. Check Tasks for progress.'); await refreshRunner(false);
        });
        resume.onclick = () => {
          const job=restartable.find(row=>row.id===resumeJob.value);
          if (!job) return;
          task('Queueing checkpoint resume…',async()=>{
            await bridge('training_run_resume',job.id,job.checkpoints[0],true,true);
            setStatus('Checkpoint resume queued. Check Tasks for progress.'); await refreshRunner(false);
          });
        };
        controls.append(go,resume); panel.append(controls);
        if (!activePlan?.runnable) panel.append(element('p','Check a local plan with a captioned dataset before starting a new run. Only full-precision CPU, batch 1 and up to 512 px are enabled.','note'));
      }
      if (runHistory.length) {
        const list=element('ul',null,'training-list');
        for(const row of runHistory) {
          const summary=row.id.slice(0,8)+' · '+row.status+' · '+row.step+'/'+row.steps;
          list.append(element('li',summary+(row.artifact?' · Verified LoRA: '+row.artifact:row.error?' · '+row.error:'')));
        }
        panel.append(list);
      }
    }
    function drawPlan() {
      panel.append(element('h2', 'Plan a local training job'),
        element('p', 'Create a recommendation without starting training or downloading anything.', 'note'));
      drawSelection();
      const form = element('form', null, 'training-options');
      selection(form, 'Planning mode', [
        ['automatic','Automatic'], ['assisted','Assisted'], ['expert','Expert']
      ], planMode, value => { planMode = value; activePlan = null; draw(); });
      selection(form, 'Training goal', [
        ['image','Image concept'], ['character','Character appearance'], ['style','Visual style'],
        ['object','Object appearance'], ['video','Video or motion'], ['voice','Voice or audio'], ['llm','Language model']
      ], planTask, value => { planTask = value; activePlan = null; draw(); });
      if (planMode === 'assisted')
        selection(form, 'Profile', [['balanced','Balanced'],['small','Lower memory']], profile, value => { profile = value; activePlan = null; });
      const explain = {
        automatic: 'Suggest starting values from your selected dataset and the last local hardware scan.',
        assisted: 'Choose a goal and a conservative profile. You can still review every suggested setting.',
        expert: 'Check the defaults first, then edit validated values for the local Diffusers adapter.'
      };
      panel.append(element('p', explain[planMode], 'note'));
      let collect = () => null;
      if (planMode === 'expert' && (expertSettings || activePlan?.settings)) {
        const s = expertSettings || activePlan.settings;
        const steps = numeric(form,'Steps',s.steps,1,20000);
        const resolution = numeric(form,'Resolution',s.resolution,64,768); resolution.step = 64;
        const rank = numeric(form,'LoRA rank',s.lora_rank,2,64);
        const batch = numeric(form,'Batch',s.batch_size,1,4);
        const accumulation = numeric(form,'Accumulation',s.accumulation_steps,1,32);
        const seed = numeric(form,'Seed',s.seed,0,2147483647);
        const interval = numeric(form,'Checkpoint every',s.checkpoint_every,1,20000);
        const rate = numeric(form,'Learning rate',s.learning_rate,.0000001,.01); rate.step='any';
        const device = selection(form,'Device',[['cpu','CPU'],...Array.from({length:8},(_,i)=>['cuda:'+i,'CUDA '+i])],s.device);
        const precision = selection(form,'Precision',[['no','Full'],['fp16','FP16'],['bf16','BF16']],s.precision);
        collect = () => ({
          steps:Number(steps.value), resolution:Number(resolution.value), lora_rank:Number(rank.value),
          batch_size:Number(batch.value), accumulation_steps:Number(accumulation.value), seed:Number(seed.value),
          checkpoint_every:Number(interval.value), learning_rate:Number(rate.value), device:device.value, precision:precision.value
        });
      }
      const button = element('button','Check local plan'); button.type = 'submit'; form.append(button);
      form.onsubmit = event => {
        event.preventDefault();
        expertSettings = planMode === 'expert' ? collect() : null;
        task('Checking local setup…', async () => {
          activePlan = await bridge('training_local_plan',active?.id || null,planTask,planMode,profile,expertSettings);
          if (planMode === 'expert') expertSettings = activePlan.settings || null;
          setStatus(activePlan.available ? 'Plan ready. Nothing was started.' : activePlan.message);
        });
      };
      panel.append(form);
      if (!activePlan) return;
      if (!activePlan.available) {
        panel.append(element('p', activePlan.message));
        if(planTask==='voice'||planTask==='video'){
          const media=element('button','Open Media prep');media.type='button';media.onclick=()=>{current='media';draw();};panel.append(media);
        }
        if(planTask==='llm'){
          const open=element('button','Open Language LoRA');open.type='button';open.onclick=()=>{current='language';draw();};panel.append(open);
        }
        return;
      }
      const p = activePlan, d = p.dataset, h = p.hardware, s = p.settings;
      panel.append(element('h3',p.method),
        element('p', p.status, 'note'),
        element('p', 'Base model: '+p.base_model),
        element('p', h.gpu ? h.gpu + ' · ' + h.vram_gb + ' GB VRAM ('+h.source+')' : 'No verified CUDA candidate in the cached hardware scan.', 'note'),
        element('p', d.train+' train · '+d.validation+' validation · '+(d.excluded||0)+' excluded · '+d.missing_captions+' training images need captions.'),
        element('p', p.caption_hint, 'note'),
        element('p', (d.image_bytes/2**20).toFixed(2)+' MiB managed PNGs; '+((d.export_bytes??d.image_bytes)/2**20).toFixed(2)+' MiB included export'+
          (p.base_bytes!=null?'; '+(p.base_bytes/2**30).toFixed(2)+' GiB verified base components':'')+'. '+p.storage_note, 'note'),
        element('p', s.resolution+' px · rank '+s.lora_rank+' · '+s.steps+' steps · '+s.device+' · checkpoint every '+s.checkpoint_every+' steps.'),
        element('p', p.settings_note+' '+p.time_note, 'note'),
        element('p', p.evaluation, 'note'));
      if (p.runnable) {
        const next = element('button','Review run approval'); next.type = 'button';
        next.onclick = () => { current = 'runner'; draw(); refreshRunner(); };
        panel.append(next);
      }
    }
    function addCaptionEditor(parent) {
      const edit = element('details');
      edit.append(element('summary','Edit a caption'));
      const form = element('form', null, 'training-options');
      const choice = selection(form, 'Image', active.images.map(row => [row.id,row.source_name]), active.images[0].id);
      const field = label(form,'Caption',element('textarea')); field.rows = 3; field.maxLength = 8192;
      const draft=element('p','', 'note');
      const adopt=element('button','Copy draft into caption for review'); adopt.type='button';
      const set = () => {
        const row=active.images.find(row=>row.id===choice.value);
        field.value=row?.caption || '';
        draft.textContent=row?.caption_draft ? 'Unreviewed suggestion: '+row.caption_draft.text : 'No draft for this image.';
        adopt.disabled=!row?.caption_draft;
        adopt.onclick=()=>{ if(row?.caption_draft) field.value=row.caption_draft.text; };
      };
      choice.onchange = set; set();
      const button = element('button','Save caption'); button.type = 'submit'; form.append(draft,adopt,button);
      form.onsubmit = e => {
        e.preventDefault();
        const args = [active.id,choice.value,field.value];
        task('Saving local caption…', async () => {
          active = await bridge('training_dataset_caption',...args); activePlan = null; setStatus('Caption saved.');
        });
      };
      edit.append(form); parent.append(edit);
    }

    const timingInputs = Object.create(null);
    function drawTrainableModels() {
      panel.append(element('h2', 'Trainable Models'),
        element('p','Only bases with a local training route are listed. Setup verifies weights separately from the inference Models library. No training starts from this page.','note'));
      const specs=[
        {key:'image',model:'Stable Diffusion 1.x',method:'Diffusers UNet LoRA · image, character, style or object appearance',
         hardware:'CPU only · local SD 1.x Diffusers safetensors and Diffusers 0.43.0 · batch 1 and up to 512 px for actual runs',
         steps:300,max:20000,endpoint:'training_setup_status',target:'runner',button:'Open image setup'},
        {key:'language',model:'Qwen2.5-0.5B-Instruct',method:'PEFT CausalLM LoRA · paired chat or prompt/completion',
         hardware:'CPU FP32, two threads · at least 8 GB RAM when detected · exact pinned publisher safetensors',
         steps:20,max:300,endpoint:'training_language_status',target:'language',button:'Open Language LoRA'}
      ];
      const grid=element('div',null,'training-model-grid');panel.append(grid);
      for(const spec of specs){
        const card=element('article',null,'training-model-card');
        const health=element('p','Checking local setup…','note');
        const fields=element('div',null,'training-options');
        const stored=timingInputs[spec.key]??={steps:spec.steps,count:'',elapsed:''};
        const steps=numeric(fields,'Planned steps',stored.steps,1,spec.max);
        const count=numeric(fields,'Observed steps',stored.count,3,spec.max);
        const elapsed=numeric(fields,'Observed seconds',stored.elapsed,0.1,86400);elapsed.step='any';
        const estimate=element('p',null,'note');
        estimate.setAttribute('aria-live','polite');
        const setup=element('button',spec.button);setup.type='button';
        setup.onclick=()=>{current=spec.target;draw();if(current==='runner')refreshRunner();allTabs[tabModes.indexOf(current)].focus();};
        const disclosure=element('details');disclosure.append(element('summary','Estimate from your measured pace'),fields,
          element('p','Measure at least 3 steady steps on the same PC, base and settings. Dataset, resolution or token lengths, batch, checkpointing and other apps affect timing.','note'));
        function updateEstimate(){
          Object.assign(stored,{steps:steps.value,count:count.value,elapsed:elapsed.value});
          const planned=Number(steps.value), observed=Number(count.value), seconds=Number(elapsed.value);
          if(!Number.isInteger(planned)||planned<1||planned>spec.max){
            estimate.textContent='Enter between 1 and '+spec.max.toLocaleString()+' planned steps.';return;
          }
          if(!count.value&&!elapsed.value){
            estimate.textContent='Not benchmarked for these settings. Enter your observed pace to estimate.';
            if(spec.key==='image')estimate.textContent+=' Local plan can also show an exact-match prior measurement.';
            return;
          }
          if(!Number.isInteger(observed)||observed<3||observed>spec.max||!Number.isFinite(seconds)||seconds<0.1||seconds>86400){
            estimate.textContent='Enter at least 3 measured steps and their elapsed seconds.';return;
          }
          const total=Math.ceil(planned*seconds/observed);
          const time=total<60?total+' s':total<3600?Math.ceil(total/60)+' min':(total/3600).toFixed(1)+' h';
          estimate.textContent='About '+time+' of training steps at your observed pace. Excludes setup, model loading, checkpoints and final export.';
        }
        for(const input of [steps,count,elapsed])input.addEventListener('input',updateEstimate);
        card.append(element('h3',spec.model),element('p',spec.method),element('p',spec.hardware,'note'),health,estimate,disclosure,setup);
        grid.append(card);updateEstimate();
        bridge(spec.endpoint).then(setup=>{
          if(!card.isConnected)return;
          const local=spec.key==='image'?setup.base_model:setup.selected_base;
          const name=typeof local==='string'?local.split(/[\\/]/).filter(Boolean).at(-1):'';
          health.textContent=setup.ready?'Local base and runtime verified'+(name?' · '+name:'')+(setup.busy?' · training active':''):
            'Setup needed'+(name?' · base selected: '+name:'');
        }).catch(()=>{if(card.isConnected)health.textContent='Local setup status unavailable.';});
      }
      panel.append(element('p','Video and voice currently support dataset preparation only. SDXL, FLUX, other language bases and GPU/QLoRA are not native training options here.','note'));
    }

    function draw() {
      const i = tabModes.indexOf(current);
      allTabs.forEach((tab, n) => { tab.setAttribute('aria-selected', i === n); tab.tabIndex = i === n ? 0 : -1; });
      panel.setAttribute('aria-labelledby', allTabs[i].id);
      panel.replaceChildren();
      if (locked) { panel.append(element('p', 'Working on your dataset…', 'note')); return; }
      if (current === 'trainable') { drawTrainableModels(); return; }
      if (current === 'plan') { drawPlan(); return; }
      if (current === 'runner') { drawRunner(); return; }
      if (current === 'media') {
        if(window.mountTrainingMedia)window.mountTrainingMedia(panel);
        else panel.append(element('p','Media dataset prep assets are missing.','note'));
        return;
      }
      if (current === 'language') {
        if(window.mountTrainingLanguage)window.mountTrainingLanguage(panel);
        else panel.append(element('p','Language Training Studio assets are missing.','note'));
        return;
      }
      if (current === 'export') {
        panel.append(element('h2', 'Export an ImageFolder dataset'));
        panel.append(element('p', 'Exports RGB PNGs and their caption metadata into train and validation folders. No existing files are replaced.', 'note'));
        drawSelection();
        const button = element('button', 'Choose export folder'); button.type = 'button'; button.disabled = !active;
        button.onclick = () => task('Choose a folder to export to…', async () => {
          const result = await bridge('training_dataset_export', active.id);
          if (!result) { setStatus('Export canceled.'); return; }
          setStatus('Exported ' + result.counts.train + ' training and ' + (result.counts.validation || 0) + ' validation images to ' + result.path);
        });
        panel.append(button);
        return;
      }
      panel.append(element('h2', 'Import a folder of images'));
      panel.append(element('p', 'Supported: JPG, PNG, WebP and BMP. Only this folder is scanned. Matching .txt captions are optional. Original files remain unchanged.', 'note'));
      const form = element('form', null, 'training-options');
      const name = label(form, 'New dataset name', element('input'));
      name.required = true; name.maxLength = 100;
      const pct = numeric(form, 'Validation %', 20, 0, 50);
      const seed = numeric(form, 'Seed', 42, -2147483648, 2147483647);
      const captions = element('input'); captions.type = 'checkbox';captions.setAttribute('role','switch'); label(form, 'Read matching .txt captions', captions);
      const button = element('button', 'Choose image folder'); button.type = 'submit'; form.append(button);
      form.onsubmit = event => {
        event.preventDefault();
        const settings = [name.value, Number(pct.value), Number(seed.value), captions.checked];
        task('Choose a folder, then wait while images are checked…', async () => {
          const result = await bridge('training_dataset_import', ...settings);
          if (!result) { setStatus('Import canceled.'); return; }
          active = result; activePlan = null; projects = await bridge('training_dataset_list'); await refreshCaptions(false); await refreshQuality(false);
          setStatus('Saved ' + result.images.length + ' unique images. ' + result.import_warnings.length + ' import notices.');
        });
      };
      panel.append(form, element('h2', 'Review a saved dataset'));
      drawSelection();
      if (!active) return;
      const count = counts(active);
      panel.append(element('p', count.train + ' train · ' + count.validation + ' validation · ' + count.excluded + ' excluded', 'note'));
      const edit = element('form', null, 'training-options');
      const newPct = numeric(edit, 'Validation %', active.validation_percent, 0, 50);
      const newSeed = numeric(edit, 'Seed', active.seed, -2147483648, 2147483647);
      const save = element('button', 'Save split'); save.type = 'submit'; edit.append(save);
      edit.onsubmit = event => {
        event.preventDefault();
        const values = [active.id, Number(newPct.value), Number(newSeed.value)];
        task('Saving split…', async () => { active = await bridge('training_dataset_split', ...values); activePlan = null; setStatus('Split saved.'); });
      };
      panel.append(edit);
      addQualityReview(); addCaptionDrafts(); addCaptionEditor(panel);
      function disclosure(title, lines) {
        const detail = element('details'); detail.append(element('summary', title));
        const list = element('ul', null, 'training-list');
        for (const line of lines) list.append(element('li', line));
        detail.append(list); panel.append(detail);
      }
      disclosure('Review images and captions', active.images.map(row => row.source_name + ' · ' + row.width + '×' + row.height + ' · ' + row.split + (row.caption ? ' · ' + row.caption : '')));
      if (active.import_warnings.length) disclosure('Import notices', active.import_warnings.map(row => row.file + ': ' + row.reason));
    }
    task('Loading saved datasets…', async () => { projects = await bridge('training_dataset_list'); setStatus(''); });
    draw();
  }
  window.openTrainingStudio = mount;
})();

