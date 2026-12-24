(() => {
  const el = (tag, text, cls) => {
    const item = document.createElement(tag);
    if (text) item.textContent = text;
    if (cls) item.className = cls;
    return item;
  };
  const size = bytes => Number(bytes)>0 ? (Number(bytes)/1e9).toFixed(2)+' GB' : 'Size checked at review';
  function downloadTotal(models) {
    const files=new Map(), fallback=new Map();
    let unknown=0,estimated=false;
    for(const model of new Map(models.map(m=>[m.id,m])).values()){
      const meta=model.download_estimate;
      if(meta && Array.isArray(meta.files)){
        estimated ||= !!meta.estimated;
        unknown+=meta.unknown?1:0;
        for(const f of meta.files){
          if(f.key && Number.isFinite(f.bytes) && f.bytes>0)files.set(f.key,f.bytes);
          else unknown++;
        }
      }else if(Number(model.bytes)>0){
        estimated=true;fallback.set(model.id,Number(model.bytes));
      }else unknown++;
    }
    return {bytes:[...files.values(),...fallback.values()].reduce((a,b)=>a+b,0),unknown,estimated};
  }
  const gb=bytes=>(bytes/1e9).toFixed(2)+' GB';
  function totalText(models) {
    const total=downloadTotal(models);
    if(total.unknown && !total.bytes)return 'Download size unknown until review';
    return (total.estimated?'Estimated download: ':'Total download: ')+gb(total.bytes)+
      (total.unknown?' + unknown sizes ('+total.unknown+')':'');
  }
  const available = model => model.installable && !model.installed;
  const hasDownloads = rows => rows.some(row=>row.choices.some(available));
  let openDialog;
  let availabilityCheck=0;
  window.studioRefreshRecommendationEntry = async (entry) => {
    const version=++availabilityCheck;
    try {
      const hardware=typeof pywebview.api.hardware_state==='function'?await pywebview.api.hardware_state():null;
      const rows=hardware?.scanning?null:await pywebview.api.recommended_models();
      if(version!==availabilityCheck)return;
      // Do not treat a temporary empty inventory during the startup scan as
      // completion. Re-evaluate once studiohardware reports the finished scan.
      const missing=hardware?.scanning||hasDownloads(rows||[]);
      for(const node of [...document.querySelectorAll('[data-recommended-entry]'),...(entry?[entry]:[])]) {
        if(node.isConnected)node.hidden=!missing;
      }
    } catch {}
  };
  document.addEventListener('studiohardware',()=>void window.studioRefreshRecommendationEntry());
  document.addEventListener('taskfinished',event=>{
    if(['recommended-models','models','ollama-catalog','pixel-install','downloads'].includes(event.detail?.section))
      void window.studioRefreshRecommendationEntry();
  });
  // Styles scoped to this picker; no changes to the shared model library layout.
  const style=el('style');
  style.textContent=`
    .recommended-models.recommended-tier-dialog{width:min(900px,calc(100vw - 32px));max-width:none}
    .recommended-tier-group{display:block;border:1px solid var(--line,#555);border-radius:calc(10px * var(--studio-round-scale,1));padding:12px;margin:10px 0}
    .recommended-tier-group h3{margin:0 0 10px;font-size:1rem}
    .recommended-tier-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,205px),1fr));gap:8px}
    .recommended-tier-choice{display:grid;grid-template-columns:20px minmax(0,1fr);align-items:start;gap:8px;padding:10px;border:1px solid var(--line,#555);border-radius:calc(8px * var(--studio-round-scale,1));cursor:pointer;min-width:0}
    .recommended-tier-choice:hover,.recommended-tier-choice:focus-within{background:var(--raised)}
    .recommended-tier-choice input{margin:2px 0 0;width:16px;height:16px;appearance:auto}
    .recommended-tier-info{display:grid;gap:4px;min-width:0;overflow-wrap:anywhere}
    .recommended-tier-name{font-weight:600;font-size:.82rem;color:var(--muted)}
    .recommended-tier-meta{font-size:.8rem;line-height:1.4}
    .recommended-tier-selection{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px;margin-bottom:8px}
    .recommended-download-summary{display:grid;gap:3px;min-width:0;overflow-wrap:anywhere;text-align:right}
    .recommended-download-total{font-size:1rem;color:var(--text,inherit)}
    @media(max-width:500px){.recommended-download-summary{text-align:left;width:100%}}
    .recommended-tier-dialog .recommended-sections{max-height:53vh}
    @media(max-width:500px){.recommended-tier-dialog .recommended-sections{max-height:49vh}}
  `;
  document.head.append(style);

  window.openRecommendedModels = async (wanted = [], {only=false} = {}) => {
    if (openDialog?.open) return;
    const dialog = openDialog = el('dialog', null, 'studio-dialog recommended-models recommended-tier-dialog');
    // Contextual studio shortcuts recommend only the models needed there.
    const scoped=wanted.length>0;
    const chatSetup=only&&wanted.length===1&&wanted[0]==='chat';
    const title = el('h2', chatSetup?'Install a recommended Chat model?':'Recommended models');
    const instructions=(chatSetup?'Chat needs a local language model. ':'')+
      'Choose up to three models per section. All available recommendations are selected by default. Tiers are estimates based on model design, not comparable benchmark scores.';
    title.id = 'recommended-models-title';
    dialog.setAttribute('aria-labelledby', title.id);
    const description = el('p',instructions);
    const body = el('div', null, 'recommended-sections');
    const status = el('p', 'Checking hardware and installed models.', 'note');
    status.setAttribute('role', 'status');
    const actions = el('div', null, 'actions');
    const review = el('button', 'Review installation', 'primary');
    const back = el('button', 'Back');
    const close = el('button', 'Not now');
    review.disabled = true;
    back.hidden = true;
    close.onclick = () => dialog.close();
    const header=el('div',null,'recommended-heading'),dismiss=el('button','x','recommended-dismiss');
    dismiss.type='button';
    dismiss.setAttribute('aria-label','Dismiss model recommendations');
    dismiss.onclick=()=>dialog.close();
    header.append(title,dismiss);
    dialog.append(header, description, body, status, actions);
    const progress=studioInlineProgress(status,'Recommended models setup');
    progress(true);
    actions.append(review, back, close);
    document.body.append(dialog);
    dialog.showModal();

    let selected=[],installStart=0,installTaskId=null,installing=false,handlingTerminal=false;
    let lastSelection=null, previousTaskIds=new Set(), haveBaseline=false;
    const choices=el('div',null,'recommended-choices');
    function readSelection() {
      const result={};
      for(const row of selected)if(row.box.checked)(result[row.section]??=[]).push(row.model.id);
      return result;
    }
    function updateCount(){
      const chosen=selected.filter(row=>row.box.checked);
      const count=choices.querySelector('.recommended-selection-count');
      const sizeLabel=choices.querySelector('.recommended-download-total');
      if(count)count.textContent=chosen.length+' selected';
      if(sizeLabel)sizeLabel.textContent=totalText(chosen.map(row=>row.model));
      review.disabled=!chosen.length;
    }
    function showChoices(message='') {
      progress(false);
      description.textContent = instructions;
      body.replaceChildren(choices);
      review.hidden=false;
      back.hidden = true;
      back.disabled=false;
      close.textContent='Not now';
      review.textContent = 'Review installation';
      review.onclick = reviewSelection;
      updateCount();
      status.textContent = message || (selected.length ? '' : 'No new compatible recommendations are available for this hardware right now.');
    }
    function fillChoices(rows, previous=null) {
      selected=[];
      choices.replaceChildren();
      const selectionActions=el('div',null,'recommended-tier-selection');
      const buttons=el('div',null,'actions');
      const selectAll=el('button','Select all'), deselectAll=el('button','Deselect all');
      buttons.append(selectAll,deselectAll);
      const totals=el('div',null,'recommended-download-summary');
      const total=el('strong','','recommended-download-total');
      total.setAttribute('aria-live','polite');
      totals.append(total,el('small','','note recommended-selection-count'),el('small','Model files only; runtime setup may add downloads.','note'));
      selectionActions.append(buttons,totals);
      choices.append(selectionActions);
      for(const [button,checked] of [[selectAll,true],[deselectAll,false]])button.onclick=()=>{
        for(const row of selected)row.box.checked=checked;
        updateCount();
      };
      let empty=0;
      for(const row of rows) {
        if(scoped&&!wanted.includes(row.section))continue;
        const missing=row.choices.filter(available);
        // Installed models are omitted, and fully installed sections disappear.
        if(!missing.length){if(!row.choices.length)empty++;continue}
        const group=el('section',null,'recommended-tier-group');
        const name=el('h3',row.label);
        group.append(name);
        const grid=el('div',null,'recommended-tier-grid');
        for(const model of missing){
          const label=el('label',null,'recommended-tier-choice');
          const box=el('input');box.type='checkbox';
          box.setAttribute('aria-label',row.label+' '+model.tier+' '+model.name);
          box.checked=previous===null||(previous[row.section]??[]).includes(model.id);
          box.onchange=updateCount;
          const info=el('span',null,'recommended-tier-info');
          info.append(el('span',model.tier,'recommended-tier-name'),el('strong',model.name),
            el('span',(model.download_estimate?totalText([model]):size(model.bytes))+' · '+model.fit,'recommended-tier-meta note'));
          label.title=model.tier_note||'';
          label.append(box,info);
          grid.append(label);
          selected.push({section:row.section,box,model});
        }
        group.append(grid);
        if(row.missing_tiers?.length)group.append(el('small','Only verified compatible tiers are shown. Other models are in Manage Models.','note'));
        choices.append(group);
      }
      if(!selected.length){selectionActions.hidden=true}
      if(empty)choices.append(el('p','Some sections have no verified compatible starter model. See Manage Models for other options.','note'));
    }
    async function refreshChoices(message='', previous=null, closeWhenAllInstalled=false){
      const rows=await pywebview.api.recommended_models();
      if(!dialog.open)return;
      fillChoices(rows,previous);
      if(closeWhenAllInstalled && !selected.length) {
        dialog.close();
        void window.studioRefreshRecommendationEntry();
      } else showChoices(message);
    }
    async function terminal(row) {
      if(!installing||handlingTerminal||!dialog.open)return;
      handlingTerminal=true;installing=false;
      progress(false);
      try {
        if(row.status==='finished'){
          status.textContent='Installation complete. Checking installed models…';
          await refreshChoices('Selected installation completed. Remaining models are shown below.',lastSelection,true);
        } else {
          // Keep the dialog available on failure or cancellation. Remove only
          // models whose actual installed state changed, not merely queued jobs.
          await refreshChoices(row.message||'Installation stopped. Review the remaining models to try again.',lastSelection);
        }
      } catch(e) {
        status.textContent='Could not refresh installed models: '+String(e);
        review.hidden=false;review.disabled=false;review.textContent='Refresh models';
        review.onclick=async()=>refreshChoices('',lastSelection);
      } finally {
        handlingTerminal=false;
        void window.studioRefreshRecommendationEntry();
      }
    }
    function observe(rows) {
      if(!installing||handlingTerminal||!Array.isArray(rows))return;
      let job=installTaskId?rows.find(row=>row.id===installTaskId):null;
      if(!job){
        const candidates=rows.filter(row=>row.section==='recommended-models'&&
          (haveBaseline?!previousTaskIds.has(row.id):
            ((row.started_at||row.finished_at||0)>=installStart||row.status==='queued')));
        job=candidates[candidates.length-1];
        if(job)installTaskId=job.id;
      }
      if(!job)return;
      if(['finished','failed','canceled'].includes(job.status))void terminal(job);
      else status.textContent=job.message||'Installing recommended models. Track progress in Tasks.';
    }
    const onSnapshot=event=>observe(event.detail);
    const onFinished=event=>{if(event.detail?.section==='recommended-models')observe([event.detail])};
    function onHardware(){
      if(dialog.open&&!installing&&!handlingTerminal&&body.contains(choices)&&!selected.length)
        void refreshChoices();
    }
    document.addEventListener('studiohardware',onHardware);
    document.addEventListener('studiotasksnapshot',onSnapshot);
    document.addEventListener('taskfinished',onFinished);
    dialog.addEventListener('close',()=>{
      document.removeEventListener('studiohardware',onHardware);
      document.removeEventListener('studiotasksnapshot',onSnapshot);
      document.removeEventListener('taskfinished',onFinished);
      dialog.remove();
    },{once:true});
    async function reviewSelection() {
      review.disabled = true;
      const selection=readSelection();
      status.textContent = 'Checking sources, runtime requirements, and disk space.';
      progress(true);
      try {
        const plan = await pywebview.api.recommended_plan(selection);
        if (!dialog.open) return;
        if (plan.access_required) {
          progress(false);
          if (await window.requestHuggingFaceAccess(plan) && dialog.open) return await reviewSelection();
          if (dialog.open) showChoices();
          return;
        }
        body.replaceChildren();
        description.textContent = 'Model files to download · ' + (Number(plan.download_bytes)/1e9).toFixed(2) + ' GB. Shared runtime downloads may add to this total.';
        for (const model of plan.models) {
          const details = el('details');
          details.append(el('summary', model.name + ' · ' + (Number(model.bytes)/1e9).toFixed(2) + ' GB'),
            el('p', 'License · '+model.license), el('p', model.notice),
            el('pre', JSON.stringify(model.runtime,null,2)));
          body.append(details);
        }
        status.textContent = '';
        back.hidden = false;
        back.onclick = () => showChoices();
        review.textContent = 'Install selected models';
        review.disabled = false;
        review.onclick = async () => {
          review.disabled = back.disabled = true;
          status.textContent='Starting installation.';progress(true);
          installTaskId=null;
          lastSelection=selection;
          previousTaskIds=new Set();haveBaseline=false;
          try {
            if(typeof pywebview.api.tasks==='function'){
              try{
                const before=await pywebview.api.tasks();
                if(Array.isArray(before)){previousTaskIds=new Set(before.map(row=>row.id));haveBaseline=true}
              }catch{}
            }
            installStart=Date.now()/1000;
            if(!dialog.open)return;
            const result=await pywebview.api.recommended_start(plan.token,true);
            if(!dialog.open)return;
            status.textContent=result;
            if(result==='Added to Tasks.'){
              installing=true;
              review.hidden=back.hidden=true;
              close.textContent='Close';
              description.textContent='Installation started. Track each download and setup step in Tasks.';
              // Task snapshots also cover very small jobs that finish before
              // the normal one-second active->finished notification.
              if(typeof pywebview.api.tasks==='function'){
                try{observe(await pywebview.api.tasks())}catch{}
              }
            }else{
              review.disabled=back.disabled=false;
            }
          }catch(error){
            status.textContent=String(error);
            review.disabled=back.disabled=false;
          }finally{progress(false)}
        };
      }catch(error){
        if(dialog.open){
          status.textContent=String(error);
          review.disabled=false;
        }
      }finally{progress(false)}
    }
    try{
      await refreshChoices();
    }catch(error){
      if(dialog.open)status.textContent=String(error);
    }finally{progress(false)}
  };
})();
