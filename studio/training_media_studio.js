/* Native local speech-data preparation and optional managed video metadata review. */
(() => {
  const e=(tag,text,cls)=>{const node=document.createElement(tag);if(text!=null)node.textContent=text;if(cls)node.className=cls;return node;};
  window.mountTrainingMedia=panel=>{
    const body=e('div',null,'training-body'),status=e('output','','note');
    status.setAttribute('aria-live','polite');
    panel.replaceChildren(e('h2','Media dataset preparation'),
      e('p','Prepare consented local recordings. This workspace does not train or clone voices and does not train video models.','note'),status,body);
    let capabilities=null,catalog=[],batch=null,focused=null,videoRows=[],busy=false;
    const api=(name,...args)=>{
      const fn=window.pywebview?.api?.[name];
      if(!fn)throw Error('Open Creative Studio desktop for native local file selection.');
      return fn(...args);
    };
    function label(parent,title,input) {
      const wrap=e('label',null,'training-label');wrap.append(e('span',title),input);parent.append(wrap);return input;
    }
    async function load() {
      const [info,rows]=await Promise.all([api('training_media_status'),api('training_media_voice_list')]);
      if(!info||typeof info!=='object'||!Array.isArray(rows))throw Error('Could not load local training media information. Try reopening this tab.');capabilities=info;catalog=rows;
    }
    async function act(work) {
      if(busy)return;
      busy=true;
      [...body.querySelectorAll('button,input,select')].forEach(x=>x.disabled=true);
      try{await work();}catch(err){status.textContent=err?.message||String(err);}
      finally{busy=false;if(body.isConnected)draw();}
    }
    function draw() {
      body.replaceChildren();
      if(!capabilities){body.append(e('p','Checking local media capabilities…','note'));return;}
      body.append(e('h3','Voice recordings'),e('p',capabilities.voice_note,'note'));
      const choose=e('button','Choose local PCM WAV files');choose.type='button';
      choose.onclick=()=>act(async()=>{
        batch=await api('training_media_choose_voice');
        status.textContent=batch?'Declare your rights for each file you want to include.':'Selection canceled.';
      });
      body.append(choose);
      if(batch){
        const form=e('form',null,'training-body');
        const name=label(form,'Private voice dataset name',e('input'));name.required=true;name.maxLength=80;
        const consentFields=new Map();
        form.append(e('p','Leave a file blank to leave it out. Declarations are supplied by you, not independently verified.','note'));
        for(const file of batch.files){
          const pick=e('select');pick.append(new Option('Do not include this recording',''));
          for(const [key,title] of Object.entries(capabilities.declarations))pick.append(new Option(title,key));
          consentFields.set(file.id,label(form,file.name,pick));
        }
        const approve=label(form,'I approve storing private managed copies of only the declared recordings.',e('input'));approve.type='checkbox';
        const save=e('button','Prepare declared WAV files');save.type='submit';save.disabled=true;
        approve.onchange=()=>save.disabled=!approve.checked;
        form.append(save);
        form.onsubmit=event=>{
          event.preventDefault();
          const declarations=Object.fromEntries([...consentFields.entries()].filter(([,f])=>f.value).map(([id,f])=>[id,f.value]));
          const args=[batch.token,name.value,declarations,approve.checked];
          act(async()=>{
            focused=await api('training_media_import_voice',...args);batch=null;await load();
            status.textContent=focused.count+' prepared audio clips; '+focused.skipped.length+' duplicate or invalid files skipped.';
          });
        };
        body.append(form);
      }
      const saved=e('select');saved.append(new Option('Choose prepared voice dataset',''));
      for(const item of catalog)saved.append(new Option(item.name+' · '+item.count+' clips',item.id));
      saved.value=focused?.id||'';
      label(body,'Saved voice datasets',saved);
      saved.onchange=()=>{const id=saved.value;act(async()=>{focused=id?await api('training_media_voice_open',id):null;});};
      if(focused){
        const list=e('ul',null,'training-list');
        for(const row of focused.rows){
          list.append(e('li',row.source_label+' · '+row.duration_seconds+' s · '+row.sample_rate_hz+' Hz · '+row.channels+' channel(s) · '+row.sample_width_bits+'-bit · '+capabilities.declarations[row.consent_basis]));
        }
        const exportButton=e('button','Export prepared WAV dataset');exportButton.type='button';
        exportButton.onclick=()=>act(async()=>{const result=await api('training_media_voice_export',focused.id);
          status.textContent=result?'Exported '+result.count+' normalized WAVs with a consent manifest to '+result.path:'Export canceled.';
        });
        body.append(list,exportButton);
      }
      body.append(e('h3','Video metadata'),e('p',capabilities.video_note,'note'));
      if(capabilities.video_prepare){
        const review=e('button','Choose clips to inspect locally');review.type='button';
        review.onclick=()=>act(async()=>{
          videoRows=await api('training_media_video_review',true);
          status.textContent=videoRows.length?'Local metadata reviewed. No clip was copied or edited.':'Selection canceled.';
        });
        body.append(review);
      }
      if(videoRows.length){
        const list=e('ul',null,'training-list');
        for(const row of videoRows)list.append(e('li',row.file+' · '+(row.issue||row.width+'×'+row.height+' · '+row.duration_seconds+' s · '+(row.avg_fps??'unknown')+' FPS · '+row.codec)));
        body.append(list);
      }
    }
    act(load);
  };
})();

