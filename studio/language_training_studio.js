/* Native private Language LoRA workspace. Never previews dataset content. */
(() => {
  const e=(tag,text,cls)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n;};
  window.mountTrainingLanguage=panel=>{
    let datasets=[],setup=null,jobs=[],active='',plan=null,mode='automatic',polling=null;
    const heading=e('h2','Language LoRA'), status=e('output','','note');
    status.setAttribute('aria-live','polite');
    const area=e('section',null,'training-body');
    panel.replaceChildren(heading,e('p','Private JSONL prompt/completion or paired chat. Training stays on this PC. Native pinned Qwen2.5-0.5B-Instruct + PEFT CausalLM LoRA, CPU only. CUDA/QLoRA/Unsloth have not been verified.','note'),status,area);
    const api=(name,...args)=>{
      const fn=window.pywebview?.api?.[name];
      if(!fn)throw Error('Open Creative Studio desktop to manage local language training.');
      return fn(...args);
    };
    function label(parent,title,input){
      const wrapper=e('label',null,'training-label');wrapper.append(e('span',title),input);parent.append(wrapper);return input;
    }
    function num(parent,title,value,min,max,step=1) {
      const field=e('input');field.type='number';Object.assign(field,{value,min,max,step,required:true});return label(parent,title,field);
    }
    function check(parent,title){const input=e('input');input.type='checkbox';return label(parent,title,input);}
    function picker(parent,title,items,value){
      const select=e('select');items.forEach(([key,text])=>select.append(new Option(text,key)));
      select.value=value;return label(parent,title,select);
    }
    async function refresh(report=true,rerender=true) {
      try {
        [datasets,setup,jobs]=await Promise.all([api('training_language_list'),api('training_language_status'),api('training_language_runs')]);
        if(!area.isConnected)return;
        if(rerender)draw();
        if(polling)clearTimeout(polling);
        if(setup.busy)polling=setTimeout(()=>refresh(false,true),1800);
      }catch(error){if(report)status.textContent=error?.message||String(error);}
    }
    let running=false;
    async function action(fn) {
      if(running)return;
      running=true;
      const controls=[...area.querySelectorAll('button,input,select')].filter(x=>!x.disabled);
      controls.forEach(x=>x.disabled=true);
      try{await fn();}
      catch(err){status.textContent=err?.message||String(err);}
      finally{running=false;controls.forEach(x=>x.disabled=false);if(area.isConnected)draw();}
    }
    function draw() {
      area.replaceChildren();
      const importForm=e('form',null,'training-options');
      const name=label(importForm,'Private dataset name',e('input'));name.required=true;name.maxLength=80;
      const val=num(importForm,'Validation %',20,0,50),seed=num(importForm,'Split seed',42,0,2147483647);
      const importConsent=check(importForm,'I approve a private local copy of the selected JSONL.');
      const importButton=e('button','Choose JSONL file');importButton.type='submit';importButton.disabled=true;
      importConsent.onchange=()=>importButton.disabled=!importConsent.checked;
      importForm.append(importButton);
      importForm.onsubmit=ev=>{
        ev.preventDefault();
        const args=[name.value,Number(val.value),Number(seed.value),importConsent.checked];
        action(async()=>{const loaded=await api('training_language_import',...args);
          if(loaded){active=loaded.id;plan=null;await refresh(false,false);
            status.textContent='Saved '+loaded.training_rows+' training and '+loaded.validation_rows+' validation rows; '+loaded.invalid_rows+' invalid and '+loaded.duplicate_rows+' duplicate rows skipped.';
          }else status.textContent='Import canceled.';
        });
      };
      area.append(e('h3','Private dataset'),importForm);
      const library=e('div',null,'training-options');
      const select=picker(library,'Saved language dataset',[['','Choose a dataset'],...datasets.map(d=>[d.id,d.name+' · '+d.training_rows+' train'])],active);
      select.onchange=()=>{active=select.value;plan=null;draw();};
      const exportButton=e('button','Export selected JSONL');exportButton.type='button';exportButton.disabled=!active;
      exportButton.onclick=()=>action(async()=>{
        const result=await api('training_language_export',active);
        status.textContent=result?'Exported private JSONL to '+result.path:'Export canceled.';
      });
      library.append(exportButton);area.append(library);
      if(!setup){area.append(e('p','Checking local runtime and model setup.','note'));return;}
      area.append(e('h3','Approved native model and runtime'),e('p',setup.setup,'note'),e('p','Pinned model reference: '+setup.source,'note'));
      const reviewer=e('div',null,'training-options');
      const license=check(reviewer,'I reviewed the pinned Qwen model’s Apache-2.0 terms.');
      const verify=e('button','Verify local Qwen model folder');verify.type='button';verify.disabled=true;
      license.onchange=()=>verify.disabled=!license.checked||setup.busy;
      verify.onclick=()=>action(async()=>{
        const result=await api('training_language_choose_base',true);
        if(result){setup=result;plan=null;status.textContent='Local Qwen model checked.';}
        else status.textContent='Selection canceled.';
      });
      reviewer.append(verify);area.append(reviewer);
      area.append(e('p','Use Setup & Run to verify an existing trusted native runtime folder. This tab does not install runtimes or model weights.','note'));
      const f=e('form',null,'training-options');
      const choice=picker(f,'Planning mode',[['automatic','Automatic'],['assisted','Assisted'],['expert','Expert']],mode);
      choice.onchange=()=>{mode=choice.value;plan=null;draw();};
      const defaults=plan?.settings||{steps:20,context_tokens:256,checkpoint_every:10,rank:4,learning_rate:.0002,seed:42};
      let read=()=>null;
      if(mode!=='automatic'){
        const steps=num(f,'Steps',defaults.steps,1,300),context=num(f,'Context tokens',defaults.context_tokens,64,1024,64),
              interval=num(f,'Checkpoint every',defaults.checkpoint_every,1,300);
        const fields={steps,context_tokens:context,checkpoint_every:interval};
        if(mode==='expert'){
          fields.rank=num(f,'LoRA rank',defaults.rank,2,16);
          fields.learning_rate=num(f,'Learning rate',defaults.learning_rate,.0000001,.005,'any');
          fields.seed=num(f,'Seed',defaults.seed,0,2147483647);
        }
        read=()=>Object.fromEntries(Object.entries(fields).map(([key,input])=>[key,Number(input.value)]));
      }
      const planButton=e('button','Check local language plan');planButton.type='submit';planButton.disabled=!active;
      f.append(planButton);area.append(e('h3','Train a language adapter'),f);
      f.onsubmit=ev=>{
        ev.preventDefault();const values=read();
        action(async()=>{plan=await api('training_language_plan',active,mode,values);status.textContent='Local language plan ready.';});
      };
      if(plan){
        const p=plan.settings,d=plan.dataset;
        area.append(e('p',d.training_rows+' train · '+d.validation_rows+' validation · '+new Intl.NumberFormat().format(d.bytes)+' exact JSONL bytes.','note'),
                    e('p',plan.device+' · '+p.steps+' steps · '+p.context_tokens+' tokens · rank '+p.rank+'.','note'),
                    e('p',plan.estimate,'note'));
      }
      const jobControls=e('div',null,'training-options');
      const approved=check(jobControls,'I approve this CPU job and have rights to the local dataset and base model.');
      const run=e('button','Queue CPU language training');run.type='button';run.disabled=true;
      const candidates=jobs.filter(x=>x.status!=='finished'&&x.checkpoints.some(k=>Number(k.split('-')[1])<x.steps));
      const resume=picker(jobControls,'Managed checkpoint',[['','Choose a checkpoint'],...candidates.map(job=>[job.id,job.id.slice(0,8)+' · '+job.checkpoints[0]])],'');
      const continueBtn=e('button','Resume CPU checkpoint');continueBtn.type='button';continueBtn.disabled=true;
      const enable=()=>{run.disabled=!(approved.checked&&plan?.runnable&&!setup.busy);continueBtn.disabled=!(approved.checked&&resume.value&&setup.ready&&!setup.busy);};
      approved.onchange=enable;resume.onchange=enable;
      run.onclick=()=>action(async()=>{
        await api('training_language_start',active,plan.settings,true,true);
        await refresh(false,false);status.textContent='Language training queued. See Tasks for progress.';
      });
      continueBtn.onclick=()=>{const job=candidates.find(x=>x.id===resume.value);if(!job)return;
        action(async()=>{await api('training_language_resume',job.id,job.checkpoints[0],true,true);
                           await refresh(false,false);status.textContent='Language checkpoint queued in Tasks.';});
      };
      jobControls.append(run,continueBtn);
      if(setup.busy){const cancel=e('button','Cancel language training');cancel.type='button';
        cancel.onclick=()=>action(async()=>{status.textContent=await api('training_language_cancel');await refresh(false,false);});jobControls.append(cancel);}
      area.append(jobControls);
      if(jobs.length){
        const list=e('ul',null,'training-list');
        for(const job of jobs){
          list.append(e('li',job.id.slice(0,8)+' · '+job.status+' · '+job.step+'/'+job.steps+
             (job.skipped_over_context?' · '+job.skipped_over_context+' examples over context limit skipped':'')+
             (job.artifact?' · '+job.format+' · '+job.artifact:'')));
        }
        area.append(e('h3','Local language artifacts'),list);
      }
    }
    draw();
    void refresh();
  };
})();

