/* Native training records inside the central Models catalog. No generic Use action. */
(() => {
  const make=(tag,text,css)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;if(css)n.className=css;return n;};
  function openSamples(row){
    const dialog=make('dialog',null,'studio-dialog');
    const form=make('form'),saved=make('div'),status=make('output','','note'),fields=make('div',null,'training-options');
    status.setAttribute('aria-live','polite');
    const close=make('button','Close');close.type='button';close.onclick=()=>dialog.close();
    const start=make('button','Queue local CPU preview');start.type='submit';start.disabled=true;
    const cancel=make('button','Cancel preview');cancel.type='button';cancel.hidden=true;
    const refresh=make('button','Refresh saved previews');refresh.type='button';
    function field(text,control){const label=make('label',null,'training-label');label.append(make('span',text),control);fields.append(label);return control;}
    function number(text,value,min,max,step){const node=make('input');node.type='number';Object.assign(node,{value,min,max,step,required:true});return field(text,node);}
    const prompt=field('Sample prompt',make('input'));prompt.required=true;prompt.maxLength=300;
    const seed=number('Seed',42,0,2147483647,1),steps=number('Steps',6,1,25,1),resolution=number('Size in pixels',256,128,512,64);
    const alternative=field('Compare with checkpoint',make('select'));
    const consent=field('I approve this local CPU preview. Nothing is uploaded or downloaded.',make('input'));consent.type='checkbox';
    const setup=make('p','Checking local setup…','note');
    form.append(fields,start,cancel,refresh);
    dialog.append(make('h2','Preview '+row.name),make('p','Preview the final adapter only, or use the same seed and prompt to compare with a saved checkpoint. Measured time and size are not ratings.','note'),
                  setup,form,status,saved,close);
    document.body.append(dialog);dialog.showModal();
    let timer=null,options=null,loadSerial=0;
    const enable=()=>{start.disabled=!(options?.ready&&!options.busy&&consent.checked);cancel.hidden=!options?.active_here;};
    consent.onchange=enable;
    function cards(){
      saved.replaceChildren(make('h3','Saved samples'));
      if(!options.samples.length){saved.append(make('p','No validated samples yet.','note'));return;}
      for(const sample of options.samples){
        const section=make('details');let mounted=false;
        section.append(make('summary',sample.settings.resolution+' px · seed '+sample.settings.seed+' · '+sample.settings.steps+' steps'));
        section.ontoggle=()=>{
          if(!section.open||mounted)return;
          mounted=true;
          const outputs=make('div',null,'training-options');
          sample.samples.forEach((item,index)=>{
            const preview=make('figure');
            const img=make('img');img.alt=item.source+' generated comparison sample';img.width=192;img.height=192;
            const path=make('p',item.path,'note');path.style.overflowWrap='anywhere';
            preview.append(img,make('figcaption',item.source+' · '+item.seconds+' s generation · '+new Intl.NumberFormat().format(item.bytes)+' bytes'),path);
            outputs.append(preview);
            window.pywebview.api.training_sample_image(row.id,sample.id,index+1).then(uri=>{img.src=uri;},err=>{
              img.remove();preview.prepend(make('p',err?.message||String(err),'note'));
            });
          });
          section.append(outputs,make('p','Total elapsed including verification and setup: '+sample.total_seconds+' s.','note'));
        };
        saved.append(section);
      }
    }
    async function recheck(){
      const ticket=++loadSerial;
      try{
        const next=await window.pywebview.api.training_sample_options(row.id);
        if(!dialog.isConnected||ticket!==loadSerial)return;
        const before=alternative.value, previousRuns=options?.samples?.map(item=>item.id).join(',');
        options=next;setup.textContent=options.status;
        alternative.replaceChildren(new Option('Final adapter only',''));
        for(const choice of options.checkpoint_choices)alternative.add(new Option('Final vs '+choice,choice));
        if(options.checkpoint_choices.includes(before))alternative.value=before;
        if(previousRuns!==options.samples.map(item=>item.id).join(','))cards();
      }catch(err){
        setup.textContent=err?.message||String(err);options=null;
      }
      enable();
      if(timer)clearTimeout(timer);
      if(options?.busy&&dialog.isConnected)timer=setTimeout(recheck,1600);
    }
    refresh.onclick=recheck;
    form.onsubmit=async event=>{
      event.preventDefault();
      if(!options?.ready||!consent.checked)return;
      start.disabled=true;
      try{
        await window.pywebview.api.training_sample_start(row.id,{prompt:prompt.value,seed:Number(seed.value),
          steps:Number(steps.value),resolution:Number(resolution.value)},alternative.value,true);
        status.textContent='CPU preview queued. See Tasks for progress.';
      }catch(err){status.textContent=err?.message||String(err);}
      await recheck();
    };
    cancel.onclick=async()=>{status.textContent=await window.pywebview.api.training_sample_cancel(row.id);await recheck();};
    dialog.addEventListener('close',()=>{if(timer)clearTimeout(timer);dialog.remove();},{once:true});
    void recheck();
  }
  window.studioTrainingCatalog=(parent,rows,query,{showEmpty=false,message=''}={})=>{
    const filtered=rows.filter(row=>[row.name,row.family,row.format,row.status].join(' ').toLowerCase().includes(query));
    if (!filtered.length&&!showEmpty) return 0;
    const section=make('section',null,'catalog-group');
    section.append(make('h2','Training Models'));
    if (!filtered.length) {
      section.append(make('p',message||(query?'No matching training artifacts.':'Finished, validated Training Studio LoRAs appear here.'),'note'));
      parent.append(section); return 0;
    }
    const grid=make('div',null,'universal-catalog');
    for (const row of filtered) {
      const card=make('article',null,'universal-card');
      const body=make('div',null,'universal-card-info');
      body.append(make('h3',row.name),make('p',row.family+' · '+row.format,'note'),
                 make('p',row.status,'note'),make('p',new Intl.NumberFormat().format(row.bytes)+' bytes','note'));
      const more=make('details');more.append(make('summary','Artifact details'));
      const hashes=make('div');
      hashes.style.overflowWrap='anywhere';
      const p=row.provenance||{};
      const profile=[p.training_image_count!=null?p.training_image_count+' training images':null,
                     p.steps!=null?p.steps+' steps':null,p.lora_rank!=null?'rank '+p.lora_rank:null,
                     p.resolution!=null?p.resolution+' px':null,p.runtime||null].filter(Boolean).join(' · ');
      hashes.append(make('p','Base component digest: '+row.base_sha256),make('p','Artifact SHA-256: '+row.sha256),
                    make('p','Local path: '+row.path),make('p','Training: '+profile),make('p','Registered: '+row.registered_at));
      more.append(hashes);
      const actions=make('div',null,'actions');
      const locate=make('button','Locate artifact'),exportButton=make('button','Export LoRA');
      const status=make('output','','note');status.setAttribute('aria-live','polite');
      locate.onclick=async()=>{
        locate.disabled=true;
        try{status.textContent=await window.pywebview.api.training_model_locate(row.id);}
        catch(err){status.textContent=err?.message||String(err);}
        finally{locate.disabled=false;}
      };
      exportButton.onclick=async()=>{
        exportButton.disabled=true;
        try{
          const result=await window.pywebview.api.training_model_export(row.id);
          status.textContent=result?'Exported verified LoRA to '+result.path:'Export canceled.';
        }catch(err){status.textContent=err?.message||String(err);}
        finally{exportButton.disabled=false;}
      };
      const preview=make('button','Preview & compare');preview.onclick=()=>openSamples(row);
      actions.append(locate,exportButton,preview);
      body.append(more,actions,status);card.append(body);grid.append(card);
    }
    section.append(grid);parent.append(section);
    return filtered.length;
  };
})();

