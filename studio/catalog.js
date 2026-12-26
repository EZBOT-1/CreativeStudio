/* Native, theme-aware catalog. Source verification never implies inference support. */



(() => {



 const e=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined&&text!==null)n.textContent=text;if(cls)n.className=cls;return n};



 const date=value=>value?new Date(value).toLocaleDateString(undefined,{year:'numeric',month:'short',day:'numeric'}):'Not supplied';



 const gb=n=>n==null?'Unknown':(n/1e9).toFixed(2)+' GB';



 const stars=n=>'★'.repeat(n)+'☆'.repeat(5-n);



 function dialog(title){const modal=e('dialog',null,'studio-dialog'),heading=e('h2',title),body=e('div'),actions=e('div',null,'actions'),close=e('button','Close');close.onclick=()=>modal.close();actions.append(close);modal.append(heading,body,actions);document.body.append(modal);modal.addEventListener('close',()=>modal.remove());modal.showModal();return {modal,body,actions}}



 const approval=(body,text)=>{const label=e('label',null,'approval'),box=e('input');box.type='checkbox';label.append(box,e('span',text));body.append(label);return box};



 window.studioDirect3D11Setup=async()=>{

   const d=dialog('Set up Direct3D-V3 1.1 native');

   const state=e('p','Checking setup.','note'),launch=e('button','Prepare or repair','primary'),cancel=e('button','Cancel setup');

   state.setAttribute('role','status');cancel.hidden=true;launch.disabled=true;

   d.body.append(state);

   let plan;try{plan=await pywebview.api.direct3d11_setup_plan()}catch(error){state.textContent=String(error);return}

   state.textContent=plan.message;

   const link=e('a','Read the DINOv3 license');link.href=plan.encoder_license_url;link.target='_blank';link.rel='noopener noreferrer';

   d.body.append(e('p',plan.setup_note,'note'),e('p','Fresh setup downloads up to '+gb(plan.download_bytes)+'. The original model and legacy backend stay unchanged.','note'),link);

   const approved=approval(d.body,'Prepare verified local runtime and model files.');

   const license=approval(d.body,'I reviewed the separate DINOv3 license and agree to its terms for this use.');

   const open=e('button','Open native mesh workflow');open.onclick=()=>{d.modal.close();window.openDirect3DMeshEditor('native11')};

   d.actions.prepend(open,launch,cancel);

   let busy=false;const update=()=>{launch.disabled=busy||!approved.checked||!license.checked;cancel.hidden=!busy};

   approved.onchange=license.onchange=update;

   cancel.onclick=()=>void pywebview.api.direct3d11_setup_cancel();

   async function poll(){

     if(!d.modal.open)return;

     try{

      const result=await pywebview.api.direct3d11_setup_status();busy=!!result.setup?.running;

      state.textContent=result.setup?.message||result.message;

     }catch(error){busy=false;state.textContent=String(error)}

     update();if(busy)setTimeout(poll,700);

   }

   launch.onclick=async()=>{busy=true;update();try{await pywebview.api.direct3d11_setup(approved.checked,license.checked);void poll()}

     catch(error){busy=false;state.textContent=String(error);update()}};

 };




 let checking=false, modelUpdates=null;
 let lastModelScan=0, openUpdateReview=null, unresolvedSources=0;
 let appReport=null,appCheckInFlight=null;
 let appSettingsView=null;
 let appInstallState=null,appInstallPoll=null,installStarting=false;
 const appInstalling=()=>installStarting||['downloading','verifying','launching'].includes(appInstallState?.status);
 function installLabel(){return appInstallState?.status==='ready'?'Install now':appInstalling()?'Installing…':'Install Update'}
 async function updateInstallPoll(){
   appInstallPoll=null;
   try{appInstallState=await pywebview.api.app_release_install_status();syncUpdateViews();if(appInstalling())appInstallPoll=setTimeout(updateInstallPoll,750)}catch{}
 }
 async function installAppRelease(row){
   if(appInstalling()||!row?.sha256)return;
   installStarting=true;syncUpdateViews();
   try{appInstallState=await pywebview.api.app_release_install(row.revision,true)}catch(error){appInstallState={status:'failed',message:String(error)}}
   finally{installStarting=false;syncUpdateViews();if(appInstalling()&&!appInstallPoll)appInstallPoll=setTimeout(updateInstallPoll,750)}
 }
 function installStatusText(){const state=appInstallState;if(!state||state.status==='idle')return '';return state.message+(state.status==='downloading'&&Number.isFinite(state.percent)?' '+state.percent+'%':'')}
 function appInstallButton(row){const b=e('button',installLabel(),'primary');b.disabled=appInstalling()||!row.sha256;b.onclick=()=>installAppRelease(row);return b;}

 const visibleUpdates=()=>[...(appReport?.release?[appReport.release]:[]),...(modelUpdates||[])];
 function refreshAppRelease(force=false){
   if(appCheckInFlight)return appCheckInFlight;
   appCheckInFlight=Promise.resolve().then(()=>pywebview.api.app_release_update(force)).then(report=>{
     if(!['available','current','no_release','offline','unknown_version'].includes(report?.status))throw new Error('Invalid app release status.');
     appReport=report;syncUpdateViews();
   }).catch(()=>{appReport={status:'offline',current:appReport?.current,release:appReport?.release};syncUpdateViews()}).finally(()=>{appCheckInFlight=null});
   return appCheckInFlight;
 }
 window.studioMountAppReleaseSettings=()=>{
   const card=e('section',null,'card'),heading=e('h3','Application updates'),actions=e('div',null,'actions');
   card.id='studio-general-app-updates';
   const check=e('button','Check for Updates','primary'),install=e('button','Install Update','primary'),open=e('button','Open GitHub release'),state=e('p','Check GitHub for the latest CreativeStudio version.','note'),cancel=e('button','Cancel download');
   check.type=install.type=open.type=cancel.type='button';open.hidden=install.hidden=cancel.hidden=true;state.setAttribute('role','status');state.setAttribute('aria-live','polite');
   let busy=false,opening=false;
   function paint(){
     if(!card.isConnected)return;
     const r=appReport,release=r?.release;
     open.hidden=!release;open.disabled=busy||opening;
     install.hidden=!release||!release.sha256;install.disabled=busy||appInstalling();install.textContent=installLabel();
     cancel.hidden=!['verifying','downloading','ready'].includes(appInstallState?.status);
     check.disabled=busy;check.textContent=busy?'Checking for updates...':'Check for Updates';
     if(busy){state.textContent='Checking the official GitHub releases...';return}
     if(installStatusText()){state.textContent=installStatusText();return}
     if(!r)state.textContent='Check GitHub for the latest CreativeStudio version.';
     else if(r.status==='available')state.textContent='CreativeStudio '+r.release.version+(r.release.prerelease?' (beta)':'')+' is available. Installed: '+r.current+'.';
     else if(r.status==='current')state.textContent='CreativeStudio '+r.current+' is up to date.';
     else if(r.status==='offline')state.textContent='Could not reach GitHub.'+(release?' Last known update: '+release.version+'.':' Try again later.');
     else if(r.status==='unknown_version')state.textContent='Installed app version could not be read.';
     else state.textContent='No compatible Windows installer is available on GitHub.';
   }
   check.onclick=async()=>{if(busy)return;busy=true;paint();try{await refreshAppRelease(true)}finally{busy=false;paint()}};
   open.onclick=async()=>{const tag=appReport?.release?.revision;if(!tag||opening)return;opening=true;open.disabled=true;try{state.textContent=await pywebview.api.app_release_open(tag)}catch(error){state.textContent=String(error)}finally{opening=false;open.disabled=busy}};
   install.onclick=()=>installAppRelease(appReport?.release);cancel.onclick=async()=>{appInstallState=await pywebview.api.app_release_install_cancel();syncUpdateViews()};
   actions.append(check,install,open,cancel);card.append(heading,actions,state);card.append(e('p','Install Update verifies the installer and starts the Windows update helper before closing CreativeStudio. Windows may ask for approval. If setup cannot start, the app stays open so you can retry.','note'));appSettingsView={card,paint};queueMicrotask(paint);if(!appInstallState&&!appInstallPoll)void updateInstallPoll();return card;
 };
 function syncUpdateViews(){
   if(appSettingsView?.card.isConnected)appSettingsView.paint();else appSettingsView=null;
   showUpdateCount();
   if(openUpdateReview?.modal.open)openUpdateReview.paint(visibleUpdates());
   const toast=document.getElementById('studio-update-notice');
   if(toast&&toast.dataset.revisions!==JSON.stringify(popupUpdates().map(revisionKey)))toast.remove();
 }




 const muteKey='studio-muted-model-update-revisions-v1';



 const revisionKey=row=>JSON.stringify([row.tag||row.key,row.revision||row.release_url||'unversioned']);



 const sessionHidden=new Set();



 let muted=new Set();



 try{



   const saved=JSON.parse(localStorage.getItem(muteKey)||'[]');



   if(Array.isArray(saved))muted=new Set(saved.filter(value=>typeof value==='string'));



 }catch{}



 const newUpdates=()=>visibleUpdates().filter(row=>!muted.has(revisionKey(row)));



 const popupUpdates=()=>newUpdates().filter(row=>!sessionHidden.has(revisionKey(row)));



 function muteUpdates(rows){



   for(const row of rows)muted.add(revisionKey(row));



   try{localStorage.setItem(muteKey,JSON.stringify([...muted]))}catch{}



   showUpdateCount();



 }



 function popupPosition(){



   const panel=document.getElementById('studio-update-notice');



   if(!panel)return;



   const header=document.querySelector('main > header');



   const top=header?.getBoundingClientRect();



   const chat=document.querySelector('main .page:not([hidden]) .chat-thread-header');



   const bottom=top?.height>0?top.bottom:chat?.getBoundingClientRect().bottom||0;



   panel.style.top=Math.max(12,Math.ceil(bottom+9))+'px';



 }



 window.addEventListener('resize',popupPosition);



 const headerBox=document.querySelector('main > header');



 if(headerBox)new ResizeObserver(popupPosition).observe(headerBox);



 const alerts=e('button',null,'studio-model-alerts');



 alerts.type='button';alerts.title='App and model update notifications';



 const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');



 svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');



 const path=document.createElementNS(svg.namespaceURI,'path');



 path.setAttribute('d','M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4');



 svg.append(path);



 const badge=e('span',null,'studio-task-count');badge.hidden=true;



 alerts.append(svg,badge);



 const headerTools=document.querySelector('.studio-header-tools');



 headerTools.prepend(alerts);



 function showUpdateCount(){



   const count=newUpdates().length;



   alerts.setAttribute('aria-label','App and model update notifications'+(count?' ('+count+' available)':''));



   badge.textContent=count?' '+count:'';



   badge.hidden=!count;



 }



 showUpdateCount();



 alerts.onclick=()=>{



   document.getElementById('studio-update-notice')?.remove();







   return review(visibleUpdates());



 };



 let catalogScan=null;



 async function scanCatalog(onProgress){



  if(catalogScan)return catalogScan;



  catalogScan=(async()=>{



   const api=pywebview.api;



   const [models,local]=await Promise.allSettled([api.catalog_models(true),api.ollama_catalog_installed()]);



   if(models.status==='rejected')throw models.reason;



   const rows=models.value||[];



   const repos=[...new Set(rows.map(row=>row.repo).filter(repo=>typeof repo==='string'&&/^[\w.-]+\/[\w.-]+$/.test(repo)))];



   const results=new Map();let next=0,done=0;



   async function worker(){



    while(next<repos.length){



     const repo=repos[next++],url='https://huggingface.co/api/models/'+repo.split('/').map(encodeURIComponent).join('/')+'?expand%5B%5D=lastModified&expand%5B%5D=sha';



     try{



      const controller=new AbortController(), timeout=setTimeout(()=>controller.abort(),7000);



      try {



       const response=await fetch(url,{credentials:'omit',signal:controller.signal});



       if(!response.ok)throw new Error('HTTP '+response.status);



       const meta=await response.json(),at=Date.parse(meta.lastModified||'');



       if(!Number.isFinite(at))throw new Error('No publication date');



       results.set(repo,{date:new Date(at).toISOString()});



      }finally{clearTimeout(timeout)}



     }catch{results.set(repo,null)}



     onProgress(++done,repos.length);



    }



   }



   await Promise.all(Array.from({length:Math.min(6,repos.length)},worker));



   const latest=Object.fromEntries([...results].filter(([,meta])=>meta));



   try{localStorage.setItem('studioCatalogPublisherDates',JSON.stringify(latest))}catch{}



   return {rows,local,results,latest};



  })().finally(()=>{catalogScan=null});



  return catalogScan;



 }



 function publisherDates(){



  try{return JSON.parse(localStorage.getItem('studioCatalogPublisherDates')||'{}')||{}}



  catch{return {}}



 }



 function catalogScanDialog(){



  const d=dialog('Scan model catalog'),summary=e('p','Reading installed models and catalog listings…','note');



  d.body.append(summary);



  void scanCatalog((done,total)=>{summary.textContent='Checking publisher listings: '+done+' of '+total+'…'}).then(({rows,local,results,latest})=>{



   if(!d.modal.open)return;



   const installed=rows.filter(row=>row.installed),available=rows.filter(row=>!row.installed),verified=Object.keys(latest).length;



   summary.textContent=installed.length+' installed catalog entries · '+available.length+' not installed · '+verified+' of '+results.size+' publisher listings refreshed. No model files were downloaded.';



   function section(title,entries){



    const details=e('details',null,'studio-section-card');



    details.append(e('summary',title+' ('+entries.length+')'));



    for(const row of entries){



     const meta=latest[row.repo];



     details.append(e('p',row.name+' · '+(meta?'Publisher updated '+date(meta.date):row.repo?'Publisher date unavailable':'No tracked publisher listing')));



    }



    d.body.append(details);



   }



   section('Installed catalog entries',installed);section('Not installed',available);



   const ollama=e('details',null,'studio-section-card');ollama.append(e('summary','Installed Ollama tags'));



   if(local.status==='rejected')ollama.append(e('p','Ollama was unavailable.'));



   else for(const row of Array.isArray(local.value)?local.value:[]){const name=typeof row==='string'?row:row.tag||row.name;if(name)ollama.append(e('p',name))}



   d.body.append(ollama);



  }).catch(error=>{summary.textContent='Catalog scan failed: '+String(error)});



 }



 function review(items){
    const d=dialog('CreativeStudio updates');
    d.modal.addEventListener('close',()=>{if(openUpdateReview?.modal===d.modal)openUpdateReview=null});



    const status=e('p',modelUpdates===null?'Checking for updates…':'','note model-update-status'), list=e('div',null,'model-update-list');



    const refresh=e('button','Check again'),scan=e('button','Scan full catalog');scan.onclick=()=>{d.modal.close();catalogScanDialog()};d.actions.prepend(refresh,scan);d.body.append(status,list);



    function paint(rows){



     list.replaceChildren();

     if(unresolvedSources)list.append(e('p','Some publishers or local revisions could not be verified. Last known unresolved alerts remain until their exact installed revision can be checked.','note'));
     const appStatus=e('p',!appReport?'Checking GitHub for app updates…':appReport.status==='offline'?'Could not reach GitHub. Last known release information is shown if available.':appReport.status==='unknown_version'?'Installed app version could not be read.':appReport.status==='no_release'?'No compatible Windows installer could be found on GitHub.':appReport.status==='current'?'CreativeStudio '+appReport.current+' is up to date.':'CreativeStudio '+appReport.current+' → '+appReport.release.version+' available on GitHub.','note');
     list.append(e('h3','Application'),appStatus);
     const available=rows.filter(row=>!row.release_url);



     const modelHeading=e('h3','Models');list.append(modelHeading,e('p',available.length?available.length+' detected model update'+(available.length===1?'':'s')+'.':'No updates reported for models Creative Studio can check.','note'));



     for(const row of rows){



      const line=e('div',null,'actions'),go=e('button','Update','primary'),feedback=e('span',null,'note');



      if(row.kind==='app'){
       const details=e('div');details.append(e('b','CreativeStudio '+row.version+(row.prerelease?' (beta)':'')),e('p',row.asset_name+' • '+gb(row.bytes)+(row.sha256?' • GitHub SHA-256 available':''),'note'));
       go.textContent='Open GitHub release';go.onclick=async()=>{go.disabled=true;try{feedback.textContent=await pywebview.api.app_release_open(row.revision)}catch(error){feedback.textContent=String(error)}finally{go.disabled=false}};
       line.append(details,appInstallButton(row),go,feedback);list.insertBefore(line,modelHeading);list.insertBefore(e('p',installStatusText()||'Install Update downloads and verifies the installer and launches Windows setup only after you press it.','note'),modelHeading);continue;
      }
      if(row.release_url){



       const link=e('a','View update instructions');



       link.href=row.release_url;link.target='_blank';link.rel='noopener noreferrer';

       const setup=e('button','Set up 1.1 native','primary');

       setup.onclick=()=>{d.modal.close();void window.studioDirect3D11Setup()};

       line.append(setup);



       line.append(e('span',row.key+(muted.has(revisionKey(row))?' · Popup muted':'')+' · separate workflow release'),link);list.append(line);continue;



      }



      line.append(e('span',row.key+(muted.has(revisionKey(row))?' · Popup muted':'')+(row.review_only?' · newer publisher revision':' · up to '+gb(row.bytes))),go,feedback);list.append(line);



      if(row.review_only){



       go.textContent='Review update';



       go.onclick=()=>{d.modal.close();window.studioNavigate?.('models')};continue;



      }



      const key=row.key+'@'+row.revision;



      function showState(){go.disabled=updateQueue.has(key);go.textContent=go.disabled?'Queued':'Update'}



      showState();



      go.onclick=async()=>{



       if(updateQueue.has(key))return;



       updateQueue.add(key);go.disabled=true;go.textContent='Queuing…';feedback.textContent='';



       try{



        const message=await window.studioStartOllamaDownload(row,()=>pywebview.api.model_update_start(row.key,row.revision,true));



        showState();feedback.textContent=message+' Follow progress in Tasks.';



       }catch(error){updateQueue.delete(key);showState();feedback.textContent=String(error)}



      };



     }



    }



    async function refreshList(){



     refresh.disabled=true;status.textContent='Checking for model updates…';



     try{await Promise.all([scanModelUpdates(),refreshAppRelease(true)]); if(!d.modal.open)return;paint(visibleUpdates());status.textContent='Checked just now. Pinned or untracked workflows may require manual updates.'}



     catch(error){status.textContent='Could not refresh updates. Showing last known results. '+String(error)}



     finally{refresh.disabled=false}



    }



    openUpdateReview={modal:d.modal,paint};
    paint(items);refresh.onclick=refreshList;
    
    void refreshAppRelease();
    if(modelUpdates===null||Date.now()-lastModelScan>30000)void refreshList();



 }



 const updateQueue=new Set();



 let scanInFlight=null;



 function scanModelUpdates(){
   
   if(scanInFlight)return scanInFlight;
   scanInFlight=Promise.resolve().then(()=>pywebview.api.model_updates(true)).then(report=>{
    const identity=row=>JSON.stringify([row.key,row.tag]);
    let items;
    if(Array.isArray(report)){items=report;unresolvedSources=0} // Older local bridge compatibility.
    else{
      if(!Array.isArray(report?.updates)||!Array.isArray(report?.unknown)||!Array.isArray(report?.local))throw new Error('Invalid model update response.');
      const fresh=new Map(report.updates.map(row=>[identity(row),row]));
      const local=new Map(report.local.map(row=>[identity(row),row]));
      const unknown=new Set(report.unknown.map(identity));unresolvedSources=unknown.size;
      for(const prior of modelUpdates||[]){
        const id=identity(prior),evidence=local.get(id);
        if(unknown.has(id)&&!fresh.has(id)&&evidence?.installed!==false&&evidence?.revision!==prior.revision)fresh.set(id,prior);
      }
      items=[...fresh.values()];
    }
    modelUpdates=items;lastModelScan=Date.now();
    const present=new Set(items.map(row=>row.key+'@'+row.revision));
    for(const key of updateQueue)if(!present.has(key))updateQueue.delete(key);
    syncUpdateViews();return items;
   }).finally(()=>{scanInFlight=null});
   return scanInFlight;
 }
 // Task snapshots are already polled by Tasks. Do not poll registry independently on each heartbeat.
 // Only verified local state removes an update; a task's success never becomes a permanent mute.
 const updateTaskBoot=Date.now()/1000, observedActive=new Set(), observedTerminal=new Set();
 let updateRefreshTimer=null;
 function refreshAfterModelChange(){
   if(updateRefreshTimer!==null)return;
   updateRefreshTimer=setTimeout(async()=>{
     updateRefreshTimer=null;
     // If a pre-install scan was in flight, let it finish and perform one fresh check.
     if(scanInFlight)try{await scanInFlight}catch{}
     try{await scanModelUpdates()}catch{}
   },300);
 }
 function observeUpdateTask(row){
   if(!row||typeof row.id!=='string')return;
   const direct=row.id==='direct3d11-setup';
   const ollama=row.section==='ollama-catalog'&&row.model_download===true;
   const modelInstall=row.id.startsWith('catalog:')&&row.section==='models';
   const setup=['required-components','pixel-install','download'].includes(row.id)&&['models','downloads','setup','components','required-components'].includes(row.section);
   if(!(direct||ollama||modelInstall||setup))return;
   const run=row.id+'@'+(row.started_at||'');
   if(['running','queued'].includes(row.status)){observedActive.add(run);return}
   if(!['finished','failed','canceled'].includes(row.status))return;
   const key=run+'@'+(row.finished_at||'')+'@'+row.status;
   if(observedTerminal.has(key))return;
   observedTerminal.add(key);
   if(observedTerminal.size>500)observedTerminal.delete(observedTerminal.values().next().value);
   const relevant=observedActive.delete(run)||Number(row.started_at||row.finished_at)>updateTaskBoot-2;
   if(!relevant)return;
   if(ollama){
     for(const item of modelUpdates||[]){
       if(item.tag===row.title||item.tag===row.tag)updateQueue.delete(item.key+'@'+item.revision);
     }
     syncUpdateViews();
   }
   if(direct)return
   if(row.status==='finished')refreshAfterModelChange();
 }
 document.addEventListener('studiotasksnapshot',event=>{
   if(Array.isArray(event.detail))event.detail.forEach(observeUpdateTask);
 });
 document.addEventListener('taskfinished',event=>{
   const row=event.detail;
   if(row?.linked===true&&row.section==='models')refreshAfterModelChange();
   else observeUpdateTask(row);
 });



 async function checkUpdates(manual,button){



  if(checking)return;



  checking=true;



  if(button){button.disabled=true;if(button!==alerts)button.textContent='Checking…'}



  try{



   await Promise.allSettled([scanModelUpdates(),refreshAppRelease(manual===true)]);
   const items=popupUpdates();showUpdateCount();



   document.getElementById('studio-update-notice')?.remove();



   if(manual)return review(visibleUpdates());



   if(!items.length)return;



   const notice=e('div',null,'card studio-update-toast');notice.id='studio-update-notice';notice.dataset.revisions=JSON.stringify(items.map(revisionKey));



   notice.setAttribute('aria-label','Update available');



   const copy=e('p',items.some(row=>row.kind==='app')?'A new CreativeStudio version is available on GitHub.':items.length===1?'A model update is ready.':items.length+' model updates are ready.','note');



   copy.setAttribute('role','status');



   const buttons=e('div',null,'actions'),view=e('button','View updates','primary'),



         dismiss=e('button','Dismiss'),forever=e('button','Dismiss forever');



   dismiss.title='Hide these pop-ups until Creative Studio closes.';



   forever.title='Hide these exact update revisions permanently. New updates still appear.';



   const dismissSession=()=>{for(const row of items)sessionHidden.add(revisionKey(row));notice.remove()};



   view.onclick=()=>{dismissSession();review(visibleUpdates())};



   dismiss.onclick=dismissSession;



   forever.onclick=()=>{muteUpdates(items);notice.remove()};



   buttons.append(view,dismiss,forever);notice.append(copy,buttons);document.body.append(notice);popupPosition();



  }catch(error){if(manual)dialog('Check model updates').body.append(e('p',String(error)))}



  finally{checking=false;if(button){button.disabled=false;if(button!==alerts)button.textContent='Check model updates'}}



 }



 function startModelUpdateNotices(){
  
  setTimeout(()=>checkUpdates(false),15000);



  setInterval(()=>checkUpdates(false),4*60*60*1000);



 }



 if(window.pywebview?.api)startModelUpdateNotices();else window.addEventListener('pywebviewready',startModelUpdateNotices,{once:true});



 function useModelDropdown(disclosure){



  const summary=disclosure.querySelector('summary');



  const trigger=e('button','Model details ▾','model-details-trigger');



  const panel=e('div',null,'model-details-menu');



  panel.popover='auto';



  panel.addEventListener('click',event=>event.stopPropagation());



  trigger.setAttribute('aria-expanded','false');



  trigger.setAttribute('aria-label','Model details');



  trigger.onclick=()=>{



   if(panel.matches(':popover-open')){panel.hidePopover();return}



   const bounds=trigger.getBoundingClientRect();



   panel.showPopover();



   panel.style.left=Math.max(8,Math.min(bounds.left,innerWidth-panel.offsetWidth-8))+'px';



   panel.style.top=Math.max(8,Math.min(bounds.bottom+5,innerHeight-panel.offsetHeight-8))+'px';



  };



  panel.addEventListener('toggle',event=>trigger.setAttribute('aria-expanded',String(event.newState==='open')));



  for(const node of [...disclosure.childNodes])if(node!==summary)panel.append(node);



  disclosure.replaceWith(trigger,panel);



 }



 function modelCard(name,status,installed,summary,specs,rating){



  const card=e('article',null,'universal-card');



  const state=e('span',status,'model-state'+(installed?' is-installed':''));



  const caption=e('p',summary,'model-card-summary');



  const capacity=e('div',null,'model-capacity');



  for(const label of specs.filter(Boolean))capacity.append(e('span',label,'model-spec'));



  card.append(e('h3',name),state);



  if(summary)card.append(caption);



  if(capacity.childElementCount)card.append(capacity);



  if(rating)card.append(rating);



  return card;



 }



 function publisherBenchmark(label){



  const coder=label.match(/^qwen2[.]5[- ]coder[: ](7|14|32)b(?:-instruct)?$/i);



  if(coder){



   const scores={7:'88.4%',14:'89.6%',32:'92.7%'};



   return {quality:'HumanEval '+scores[coder[1]]+' · upstream Instruct checkpoint',url:'https://arxiv.org/html/2409.12186v3#S4.T16'};



  }



  if(/^trellis[.]2(?:-4b)?$/i.test(label)){



   return {speed:'About 17 s at 1024³ · NVIDIA H100',url:'https://github.com/microsoft/TRELLIS.2#1-high-quality-resolution--efficiency'};



  }



  return null;



 }



 function addPublisherBenchmark(container,label){



  const benchmark=publisherBenchmark(label);



  if(!benchmark)return;



  const section=e('section',null,'model-publisher-benchmark');



  section.append(e('h3','Published benchmark'));



  if(benchmark.speed)section.append(e('p','Speed · '+benchmark.speed));



  if(benchmark.quality)section.append(e('p','Quality · '+benchmark.quality));



  const source=e('a','Read benchmark source');



  source.href=benchmark.url;source.target='_blank';source.rel='noreferrer';



  section.append(source);container.append(section);



 }



 function ollamaCatalog(inline=null,filter=null,modelGrid=null,onCount=null,sortMode=null){



  const d=inline?{modal:inline,body:e('div'),actions:e('div',null,'actions')}:dialog('Ollama language and coding models');



  if(inline)inline.append(d.body,d.actions);



  const search=e('input'),category=e('select'),rowsNode=e('div'),status=e('p','Checking registry tags…','note');



  search.type='search';search.placeholder='Search model or size';search.setAttribute('aria-label','Search Ollama models');



  for(const label of ['All','Coding','Chat','Reasoning','Vision'])category.add(new Option(label,label.toLowerCase()));



  const batch=e('button','Test verified catalog'),cancel=e('button','Cancel model task'),refresh=e('button','Refresh registry');



  cancel.hidden=true;batch.disabled=true;



  if(!inline)d.body.append(search,category);



  d.body.append(status);if(!modelGrid)d.body.append(rowsNode);d.actions.prepend(batch,cancel,refresh);



  rowsNode.classList.add('registry-models');



  let rows=[],job={},results={},installed=new Set();



  const selectedQuantizations=new Map();



  function render(){



   const terms=search.value.trim().toLowerCase();



   const grid=modelGrid?modelGrid():rowsNode;







   const knownTags=new Set(rows.map(row=>row.tag));



   const familyFeatures=new Map();



   for(const row of rows){



    const family=row.tag.split(':')[0];



    familyFeatures.set(family,[...new Set([...(familyFeatures.get(family)||[]),...row.features])]);



   }



   const local=[...installed].filter(tag=>!knownTags.has(tag)).map(tag=>{



    const family=tag.split(':')[0];



    const features=familyFeatures.get(family)||(/coder|codestral|devstral|starcoder|codegemma|codellama|stable-code/i.test(tag)?['coding']:[]);



    return {key:tag,tag,state:'Installed',features:[...new Set(['chat',...features])]};



   });



   const available=[...rows,...local].filter(row=>installed.has(row.tag)||row.state==='Verified');



   const matching=available.filter(row=>filter?filter(row,installed.has(row.tag)):



     [row.key,row.tag,row.parameters,row.quantization,...row.features].filter(Boolean).join(' ').toLowerCase().includes(terms)&&



     (category.value==='all'||row.features.includes(category.value)));



   const all=available;



   onCount?.(all.length,grid?matching.length:0,{



    LLMs:all.length,Coding:all.filter(row=>row.features.includes('coding')).length,



    Vision:all.filter(row=>row.features.includes('vision')).length



   });



   const estimate=row=>{



    const weight=row.bytes/1e9;



    const size=String(row.parameters||row.tag.split(':').at(-1)).match(/^(\d+(?:[.,]\d+)?)\s*([bm])(?:\b|[-_])/i);



    const count=size?Number(size[1].replace(',','.'))/(size[2].toLowerCase()==='m'?1000:1):NaN;



    const modelSize=Number.isFinite(count)?count:Math.max(1,weight*1.5)||1;



    return {speed:weight>0?(weight<2?5:weight<5?4:weight<12?3:weight<25?2:1):3,



            quality:modelSize<2?2:modelSize<5?3:modelSize<20?4:5};



   };



   if(sortMode){



    const score=row=>sortMode()==='speed'?estimate(row).speed:sortMode()==='quality'?estimate(row).quality:



     sortMode()==='size'?-(row.bytes??Infinity):sortMode()==='installed'?Number(installed.has(row.tag)):0;



    matching.sort((a,b)=>(score(b)-score(a))||a.key.localeCompare(b.key));



   }



   if(!grid)return;



   if(modelGrid)grid.querySelectorAll('.ollama-model-card').forEach(card=>card.remove());



   else grid.replaceChildren();



   const groups=new Map();



   for(const candidate of matching){



    if(!candidate.quantization_group)continue;



    const group=candidate.quantization_group;



    if(!groups.has(group))groups.set(group,[]);



    groups.get(group).push(candidate);



   }



   const renderedGroups=new Set();



   for(const candidate of matching){



    const group=candidate.quantization_group;



    if(group&&renderedGroups.has(group))continue;



    if(group)renderedGroups.add(group);



    const choices=[...(groups.get(group)||[])].sort((a,b)=>Number(installed.has(b.tag))-Number(installed.has(a.tag)));



    const row=choices.find(model=>model.tag===selectedQuantizations.get(group))



      ||choices.find(model=>model.quantization==='Q4_K_M'&&installed.has(model.tag))



      ||choices.find(model=>installed.has(model.tag))



      ||choices.find(model=>model.quantization==='IQ2_M')



      ||candidate;



    const isInstalled=installed.has(row.tag),test=results['ollama:'+row.tag];



    const description=e('details',null,modelGrid?'model-card-description':'');



    let item=description;



    const modelState=isInstalled?'Installed':row.compatible?'Available to download':row.fit||row.state;



    description.append(e('summary',modelGrid?'Model details':row.key+' · '+modelState));



    const actions=e('div',null,'model-card-actions');



    const actionStatus=e('p','','note');



    actionStatus.setAttribute('role','status');



    actionStatus.hidden=true;



    const showError=error=>{actionStatus.textContent=String(error);actionStatus.hidden=false};



    if(modelGrid){



     const rating=e('div',null,'model-card-ratings');



     const speed=test?.tokens_per_second,estimated=estimate(row);



     rating.title='Estimated stars use model size as a rough proxy. Quality estimates are most useful within the same family.';



     rating.append(e('span','Speed · '+stars(estimated.speed)+' estimated'+(Number.isFinite(speed)?' · '+speed.toFixed(1)+' tokens/s measured':'')),



                   e('span','Quality · '+(publisherBenchmark(row.tag)?.quality||stars(estimated.quality)+' estimated')));



     const summary=row.features.map(feature=>feature[0]?.toUpperCase()+feature.slice(1)).join(' · ');



     item=modelCard(group||row.key,modelState,isInstalled,summary,[row.bytes?gb(row.bytes)+' model files':null,row.fit],rating);



     item.classList.add('ollama-model-card');



    }



    const facts=e('dl',null,'catalog-facts');



    for(const [label,value] of [



     ['Model tag',row.tag],['Status',installed.has(row.tag)?'Installed':row.state],



     ['Capabilities',row.features.join(', ')],['Publisher and revision',row.revision],



     ['Parameters',row.parameters],['Quantization',row.quantization],



     ['Download',row.bytes?gb(row.bytes):null],['Hardware fit',row.fit],



     ['Backend','Ollama']



    ])facts.append(e('dt',label),e('dd',value||'Unavailable'));



    description.append(facts);



    addPublisherBenchmark(description,row.tag);



    if(row.url){const link=e('a','Open registry entry');link.href=row.url;link.target='_blank';link.rel='noreferrer';description.append(link)}



    if(test){



     const findings=[test.stage&&'Stage: '+test.stage,test.inference_status&&'Inference: '+test.inference_status,



       test.capability&&'Check: '+test.capability,test.detail].filter(Boolean);



     if(findings.length)description.append(e('p',findings.join(' · '),'note'));



     description.append(e('pre',JSON.stringify({status:test.status,answer:test.answer,expected:test.expected,seconds:test.seconds,



      load_seconds:test.load_seconds,tokens_per_second:test.tokens_per_second,details:test.details,



      temporary_store_removed:test.temporary_store_removed},null,2),'metrics'));



    }



    if(group){



     const picker=e('select');



     picker.setAttribute('aria-label','Muse quantization');



     for(const model of choices){



      picker.add(new Option(model.quantization+' | '+model.quantization_tier+



        ' | '+gb(model.bytes)+(installed.has(model.tag)?' | Installed':' | Not installed'),model.tag));



     }



     picker.value=row.tag;



     picker.onchange=()=>{



      selectedQuantizations.set(group,picker.value);render();



      const active=[...grid.querySelectorAll('select[aria-label="Muse quantization"]')].find(el=>el.value===row.tag||el.value===selectedQuantizations.get(group));



      if(active){if(active.closest('details'))active.closest('details').open=true;active.focus();}



     };



     const label=e('label','Quantization ');



     label.append(picker);



     const notes=e('p','Package size includes the vision component. GPU memory also depends on context and other apps. Ultra-low prioritizes memory over answer quality and is not tested on your PC.','note');



     if(modelGrid)item.append(label,notes);else description.append(label,notes);



    }



    if(isInstalled){



     const open=e('button','Open file location');



     open.onclick=async()=>{try{await pywebview.api.catalog_open_location(row.tag,true)}catch(error){showError(error)}};



     actions.append(open);



    }else if(row.state==='Verified'&&row.compatible){



     const button=e('button','Install','primary');



     button.disabled=!!job.running;



     actions.append(button);



     button.onclick=async()=>{



      try{



       const confirm=dialog('Install '+row.key);



       confirm.body.append(e('p','Checking download size…','note'));



       try{



        const plan=await pywebview.api.ollama_catalog_plan(row.key);



        confirm.body.replaceChildren(e('p',gb(plan.bytes)+' estimated download. Keeps the model in Creative Studio’s Ollama store.'));



        if(plan.runtime_update)confirm.body.append(e('p','Also installs Ollama '+plan.runtime_update.version+' ('+gb(plan.runtime_update.bytes)+').','note'));



        const ok=approval(confirm.body,'Approve this model download.'),go=e('button','Install','primary');



        go.disabled=true;ok.onchange=()=>go.disabled=!ok.checked;



        go.onclick=async()=>{try{status.textContent=await window.studioStartOllamaDownload(plan,()=>pywebview.api.ollama_catalog_start(row.key,'install',ok.checked));confirm.modal.close();await poll()}catch(error){confirm.body.append(e('p',String(error)))}};



        confirm.actions.prepend(go);



       }catch(error){confirm.body.replaceChildren(e('p',String(error)))}



      }catch(error){showError(error)}



     };



    }



    if(modelGrid){actions.append(description);item.append(actions);useModelDropdown(description)}



    else item.append(actions);



    item.append(actionStatus);



    grid.append(item);



   }



   if(!modelGrid&&!grid.childElementCount)grid.append(e('p','No matching tags.','note'));



  }



  batch.onclick=async()=>{



   try{



    const plan=await pywebview.api.ollama_catalog_batch_plan(),confirm=dialog('Temporary catalog tests');



    confirm.body.append(e('p',plan.count+' tags · Up to '+gb(plan.bytes)+' total transfer · Largest single model '+gb(plan.largest)+'. Each model is removed before the next test.'));



    const agree=approval(confirm.body,'Approve this download estimate. The suite may take hours.'),go=e('button','Start tests','primary');



    go.disabled=true;agree.onchange=()=>go.disabled=!agree.checked;



    go.onclick=async()=>{try{status.textContent=await pywebview.api.ollama_catalog_batch_start(plan.token,agree.checked);confirm.modal.close();await poll()}catch(error){confirm.body.append(e('p',String(error)))}};



    confirm.actions.prepend(go);



   }catch(error){status.textContent=String(error)}



  };



  cancel.onclick=async()=>{if(job.model_download)window.studioForgetOllamaDownload();status.textContent=await pywebview.api.ollama_catalog_cancel()};



  search.oninput=category.onchange=render;



  let last='';



  async function poll(){







   try{



    job=await pywebview.api.ollama_catalog_status();



    results=(await pywebview.api.model_diagnostics_status()).results;



    cancel.hidden=!job.running;batch.disabled=!rows.length||job.running;



    if(job.started_at||job.running)status.textContent=[job.message,job.total>1?job.completed+'/'+job.total:'',job.recovered_bytes?gb(job.recovered_bytes)+' removed':''].filter(Boolean).join(' · ');



    const tags=await pywebview.api.ollama_catalog_installed();



    const key=JSON.stringify([job.running,results,tags]);



    if(last!==key){last=key;installed=new Set(tags);render()}



   }catch(error){status.textContent=String(error)}



  }



  async function load(refreshRegistry){



   if(refresh.disabled)return;



   refresh.disabled=true;



   try{



    const found=await pywebview.api.ollama_catalog_verify(refreshRegistry);



    if(!d.modal.isConnected)return;



    rows=found;status.textContent=rows.length+' candidates · '+rows.filter(row=>row.state==='Verified').length+' verified · '+rows.filter(row=>row.compatible).length+' estimated to fit';render();void poll();



   }catch(error){status.textContent=String(error)}



   finally{refresh.disabled=false}



  }



  refresh.onclick=()=>load(true);



  void load(false);



  const timer=setInterval(()=>{if(!d.modal.isConnected)clearInterval(timer);else void poll()},1800);



  return {render,load};



 }



 function diagnostics(models, selected=null){



  const d=dialog(selected?'Test '+selected.name:'Model diagnostics');



  const summary=e('p','','note'),backends=e('p','Checking backend connections…','note');



  const results=e('div'),progress=e('progress'),status=e('p','Ready','note');



  progress.max=100;



  d.body.append(summary,backends,status,studioProgressTrack(progress),results);



  const agree=approval(d.body,'Run the installed model code locally. Tests may take time and use the GPU.');



  const run=e('button',selected?'Test model':'Test all installed models','primary');



  const failed=e('button','Retest failed models'),cancel=e('button','Cancel tests');



  const jsonExport=e('button','Export JSON'),csvExport=e('button','Export CSV');



  if(!selected)d.actions.prepend(failed);



  d.actions.prepend(run,cancel,jsonExport,csvExport);



  let latest={},running=false,signature='';



  const installed=models.filter(model=>model.installed);



  const visible=selected?[selected]:installed;



  function toggle(){run.disabled=failed.disabled=running||!agree.checked;cancel.disabled=!running}



  agree.onchange=toggle;toggle();



  async function start(mode){



   try{const message=await pywebview.api.model_diagnostics_start(mode,selected?.id||'',agree.checked);status.textContent=message;await poll()}



   catch(error){status.textContent=String(error)}



  }



  run.onclick=()=>start(selected?'one':'all');



  failed.onclick=()=>start('failed');



  cancel.onclick=async()=>status.textContent=await pywebview.api.model_diagnostics_cancel();



  const exportReport=(name,data,type)=>{



   const url=URL.createObjectURL(new Blob([data],{type})),a=e('a');



   a.href=url;a.download=name;d.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),2500);



  };



  jsonExport.onclick=()=>exportReport('creative-studio-model-tests.json',JSON.stringify(latest,null,2),'application/json');



  csvExport.onclick=()=>{



   const cell=value=>{let content=String(value??'');if(/^[=+@\-\t\r]/.test(content))content="'"+content;return '"'+content.replaceAll('"','""')+'"'};



   const rows=[['Name','Category','Status','Date','Seconds','Detail'],...visible.map(model=>{



    const test=latest.results?.[model.id];return [model.name,model.category,test?.status||'Not tested',test?.tested_at?new Date(test.tested_at*1000).toISOString():'',test?.wall_seconds,test?.detail];



   })];



   exportReport('creative-studio-model-tests.csv',rows.map(row=>row.map(cell).join(',')).join('\r\n'),'text/csv;charset=utf-8');



  };



  pywebview.api.model_diagnostics_backends().then(rows=>{



   backends.textContent=rows.map(row=>row.name+' '+row.status.toLowerCase()+(row.version?' ('+row.version+')':'')).join(' · ');



  }).catch(error=>backends.textContent=String(error));



  async function poll(){



   try{



    latest=await pywebview.api.model_diagnostics_status();running=latest.running;toggle();



    const measured=studioProgressPercent(latest.overall_percent);



    status.textContent=[latest.message,measured!=null?Math.round(measured)+'%':''].filter(Boolean).join(' · ');progress.hidden=!running;



    studioSetProgress(progress,measured,!!latest.paused);



    studioLoadingText(status,running&&!latest.paused&&measured==null);



    const tests=visible.map(model=>[model,latest.results[model.id]]);



    const counts={};



    for(const [,result] of tests){const key=result?.status||'Not tested';counts[key]=(counts[key]||0)+1}



    summary.textContent=[installed.length+' installed',...Object.entries(counts).map(([kind,count])=>count+' '+kind.toLowerCase()),latest.hardware.os,latest.hardware.ram_gb?Math.ceil(latest.hardware.ram_gb)+' GB RAM':''].filter(Boolean).join(' · ');



    const next=JSON.stringify([latest.current,tests.map(([,test])=>test)]);



    if(next===signature)return;signature=next;



    results.replaceChildren(...tests.map(([model,test])=>{



     const item=e('details');item.append(e('summary',model.name+' · '+(latest.current===model.id?'Testing':test?.status||'Not tested')));



     item.append(e('p',test?.detail||'No inference result recorded.','note'));



     if(test?.tested_at)item.append(e('p',new Date(test.tested_at*1000).toLocaleString()+' · '+test.wall_seconds+' s','note'));



     if(test?.metrics)item.append(e('pre',JSON.stringify(test.metrics,null,2),'metrics'));



     return item;



    }));



   }catch(error){status.textContent=String(error)}



  }



  const timer=setInterval(poll,1000);d.modal.addEventListener('close',()=>clearInterval(timer),{once:true});void poll();



 }



 function details(body,row){



  if(row.reference_only&&row.reference_kind==='standalone-mesh-paint'){



   body.append(e('p',row.description),e('p',row.status,'note'),e('p',row.compatibility,'note'),



     e('h3','Use a mesh you already have'),e('p',row.paint_input),



     e('h3','Publisher output'),e('p',row.paint_output),



     e('p',row.limitations,'note'),e('p',row.verification_note,'note'),e('p',row.commercial,'note'));



   const links=e('div',null,'actions');



   for(const [text,url] of [['Official setup guide',row.workflow_repository],['Pinned model files',row.source_url],['Read Tencent license',row.license_url]]){



    const link=e('a',text);link.href=url;link.target='_blank';link.rel='noopener noreferrer';links.append(link);



   }



   const current=e('button','Open Mesh Workflows (other available texture engines)');



   current.type='button';current.onclick=()=>window.studioNavigate?.('model-edit');links.append(current);body.append(links);



   const pins=e('details');pins.append(e('summary','Publisher checkpoint checksums (not installed)'));



   for(const weight of row.reference_weights||[]){



    pins.append(e('p',weight.name+' · '+gb(weight.bytes)),e('code',weight.sha256));



   }



   body.append(pins);



   return;



  }



  if(row.krea_reference_only){
   body.append(e('p',row.description),e('p',row.status,'note'),e('p',row.limitations),e('p',row.verification_note,'note'),e('p',row.commercial,'note'));
   for(const weight of row.files||[]){
    const item=e('details');item.append(e('summary',weight.name+' - '+gb(weight.size)),e('p',weight.publisher_vram,'note'),e('p','SHA-256: '+weight.sha256,'note'));
    body.append(item);
   }
   for(const [label,url] of [['Official Krea model card',row.publisher_url],['Read Krea 2 Community License',row.license_url],['Pinned Comfy-Org model files and checksums',row.source_url],['Official Turbo workflow (review only)',row.workflow_repository]]){
    if(url){const link=e('a',label);link.href=url;link.target='_blank';link.rel='noopener noreferrer';body.append(link,e('br'));}
   }
   return;
  }

  if(row.reference_only){



   body.append(e('p',row.description),e('p',row.status,'note'),e('p',row.limitations),e('p',row.verification_note,'note'),e('p',row.commercial,'note'));



   for(const weight of row.files||[]){



    const item=e('details');item.append(e('summary',weight.name.split('/').pop()+' · '+gb(weight.size)),e('p','Publisher VRAM: '+weight.publisher_vram,'note'),e('p','SHA-256: '+weight.sha256,'note'));



    body.append(item);



   }



   const source=e('a','Publisher model card and weights');source.href=row.source_url;source.target='_blank';source.rel='noopener noreferrer';



   const checks=e('a','Pinned publisher checksums');checks.href=row.checksum_url;checks.target='_blank';checks.rel='noopener noreferrer';



   const workflow=e('a','Publisher workflow repository');workflow.href=row.workflow_repository;workflow.target='_blank';workflow.rel='noopener noreferrer';



   const review=e('button','Open Custom Workflows import');review.type='button';review.onclick=()=>window.studioOpenChatWorkspace?.('imports');



   body.append(source,e('br'),checks,e('br'),workflow,e('br'),review);if(row.native_direct3d11_graph){



     const license=e('a','Read the separate DINOv3 license');license.href='https://ai.meta.com/resources/models-and-libraries/dinov3-license/';license.target='_blank';license.rel='noopener noreferrer';



     const save=e('button','Save tested 512 INT8 workflow JSON');save.type='button';



     const message=e('p','Input names are editable in ComfyUI API JSON.','note');message.setAttribute('role','status');



     save.onclick=async()=>{save.disabled=true;try{const saved=await pywebview.api.export_direct3d11_workflow();if(saved)message.textContent='Saved API-format JSON. Use an external compatible ComfyUI or review it in Custom Workflows.'}catch(err){message.textContent=String(err)}finally{save.disabled=false}};



     body.append(e('br'),license,e('br'),save,message);



    }return;



  }



  if(row.refinement){



   body.append(e('p',row.description),e('p','In 3D Studio or Chat, enable Hi3D to refine geometry and select UltraTex if you also want textures. For a saved model, choose Hi3D in Recent outputs.'));



   const facts=e('dl',null,'catalog-facts');



   for(const [label,value] of [



    ['Use',row.best_for],['Requirements',row.limitations],['Hardware',row.vram_requirement.label],



    ['Model files','About '+gb(row.download_bytes)],['Backend',row.backend],['License',row.license]



   ])facts.append(e('dt',label),e('dd',value));



   body.append(facts);



   for(const [label,url] of [['Powered by Hi3D 1.0',row.source_url],['Read the license',row.license_url]]){



    const link=e('a',label);link.href=url;link.target='_blank';link.rel='noopener noreferrer';body.append(link,e('br'));



   }



   return;



  }



  if(row.description)body.append(e('p',row.description));



  if(row.best_for)body.append(e('p','Best for: '+row.best_for));



  const facts=e('dl',null,'catalog-facts');for(const [label,value] of [['Advantages',row.advantages],['Limitations',row.limitations],['Status',row.status],['Backend',row.backend],['GPU',row.compatibility],['VRAM requirement',row.vram_requirement?.label||'Not published'],['Memory assumptions',row.vram_requirement?.note],['Publisher updated',date(row.last_updated)],['Catalog metadata checked',row.verified_at||'Not recorded'],['Weight storage lower bound',row.weight_memory_lower_bound_gb?row.weight_memory_lower_bound_gb+' GB. '+row.memory_note:'Unknown'],['System RAM',row.ram_requirement],['Download',gb(row.download_bytes)+' · exact selected files appear in the plan'],['License',row.license||'Unverified'],['Commercial use',row.commercial||'Unknown'],['Revision',row.revision||'Unverified']]){facts.append(e('dt',label),e('dd',value||'Unknown'))}body.append(facts);



  if(row.vram_requirement?.source){const source=e('a','Publisher VRAM reference');source.href=row.vram_requirement.source;source.target='_blank';body.append(source)}if(row.source_url){const link=e('a','Publisher checkpoint metadata');link.href=row.source_url;link.target='_blank';link.rel='noreferrer';body.append(link)}if(row.license_url){const link=e('a','Read license/model card');link.href=row.license_url;link.target='_blank';link.rel='noreferrer';link.style.marginLeft='20px';body.append(link)}



  if(row.recommendation_reason)body.append(e('p',row.recommendation_reason,'note'));if(row.estimated_rating_notes){body.append(e('p',row.estimated_rating_notes,'note'));const source=e('a','Rating research source');source.href=row.rating_source;source.target='_blank';source.rel='noreferrer';body.append(source);for(const url of (row.rating_sources||[]).slice(1)){const link=e('a',' · Publisher model card');link.href=url;link.target='_blank';link.rel='noreferrer';body.append(link)}}



  body.append(e('p',row.verification_note||'Source has not been verified.','note'));



  if(row.benchmark){body.append(e('h3','Actual benchmark'));const pre=e('pre',JSON.stringify(row.benchmark,null,2),'metrics');body.append(pre)}



  body.append(e('p','Measured speed stars use these category-specific thresholds. Research estimates are approximate comparisons, not conversions from measured timings. TTS RTF ≤0.1/0.25/0.5/1; images ≤5/15/30/60 s; music RTF ≤0.25/0.5/1/2; LLMs ≥80/40/20/10 tokens/s; 3D ≤15/45/120/300 s; rigging ≤10/30/60/180 s give 5/4/3/2 stars, otherwise 1. Only compare the recorded configuration. Speed does not measure quality.','note'));



 }



 let offerStarterModels=false;



 document.addEventListener('taskfinished',async event=>{



  if(!offerStarterModels||event.detail?.id!=='required-components')return;



  offerStarterModels=false;



  try{



   const sections=await pywebview.api.recommended_models();



   if(sections.some(section=>section.choices.length&&!section.choices.some(model=>model.installed)))



    void window.openRecommendedModels();



  }catch(error){console.warn('Could not check starter models',error)}



 });



 // Desktop-only local diagnostics. No filesystem paths supplied by the renderer.
 window.studioBackendDiagnostics=async function(ident){
  const d=dialog(ident?'Backend health & logs':'Backend logs');
  const health=e('div',null,'card'),sources=e('select'),refresh=e('button','Refresh log'),status=e('p','Reading local logs.','note'),log=e('pre',null,'metrics');
  sources.setAttribute('aria-label','Diagnostic log');status.setAttribute('role','status');
  log.style.whiteSpace='pre-wrap';log.style.overflowWrap='anywhere';log.style.maxHeight='min(40vh,360px)';log.style.overflow='auto';log.tabIndex=0;
  log.setAttribute('aria-label','Redacted diagnostic log');
  const toolbar=e('div',null,'actions');toolbar.append(sources,refresh);
  if(ident)health.append(e('p','Checking backend environment.','note'));
  d.body.append(health,e('p','Local diagnostic tails only. Common credentials and absolute paths are hidden. Logs may still contain other private text; review before sharing.','note'),toolbar,status,log);
  if(!ident)health.hidden=true;
  let stamp=0;
  async function loadLog(){
   const version=++stamp;
   refresh.disabled=true;status.textContent='Reading local log.';
   try{
    const data=await pywebview.api.backend_diagnostic_log(sources.value);
    if(!d.modal.open||version!==stamp)return;
    status.textContent=data.name+(data.truncated?' · Latest complete lines only':'')+(data.available?'':' · Unavailable');
    log.textContent=data.text;
   }catch{if(d.modal.open&&version===stamp){status.textContent='Could not read the selected log.';log.textContent=''}}
   finally{if(version===stamp)refresh.disabled=false}
  }
  refresh.onclick=loadLog;sources.onchange=loadLog;
  try{
   let entries,preferred='setup';
   if(ident){
    const state=await pywebview.api.models_backend_health(ident);
    if(!d.modal.open)return;
    health.replaceChildren(e('strong',state.name),e('p',state.health),e('p',state.environment,'note'),e('p',state.next_step,'note'));
    entries=state.logs;preferred=state.preferred_log;
   }else entries=await pywebview.api.backend_diagnostic_sources();
   if(!d.modal.open)return;
   if(!Array.isArray(entries)||!entries.length)throw new Error('No diagnostic logs listed.');
   for(const entry of entries){const option=e('option',entry.name+(entry.available?'':' (not recorded)'));option.value=entry.id;sources.append(option)}
   if(entries.some(entry=>entry.id===preferred))sources.value=preferred;
   await loadLog();
  }catch{
   if(d.modal.open){health.replaceChildren(e('p','Backend details could not be loaded. Retry after refreshing the backend list.','note'));status.textContent='Diagnostic logs unavailable.';refresh.disabled=true}
  }
 };

  window.studioReviewImportedBackend=async function(ident,feedback,load=async()=>{}){



   const d=dialog('Backend for imported model'),body=e('div'),status=e('p',feedback||'Inspecting model files.','note');



   status.setAttribute('aria-live','polite');d.body.append(body,status);



   async function draw(preferred){



    try{



     const data=await pywebview.api.custom_backend_import_options(ident),hint=data.suggestion;



     if(!d.modal.isConnected)return;



     body.replaceChildren(e('h3',data.entry.name),e('p',hint.format+(hint.model_type?' | '+hint.model_type:'')),e('p',hint.notes,'note'));



     if(hint.header)body.append(e('p',describeImport(hint),'note'));



     const labels={chat:'Chat',coding:'Coding', 'workflow-chat':'Chat workflow step','vision-chat':'Vision chat',



       'text-to-image':'Text to image','image-edit':'Image editing','image-to-3d':'Image to 3D',



       'text-to-audio':'Text to audio','text-to-speech':'Text to speech','audio-to-text':'Transcription',



       'text-to-video':'Text to video','image-to-video':'Image to video'};



     if(hint.uses?.length)body.append(e('p','Declared uses: '+hint.uses.map(k=>labels[k]||k).join(', '),'note'));



     if(hint.workflow_slot){



      const workflows=e('button','Find saved workflows using this file');



      workflows.onclick=()=>{window.studioPendingModelWorkflowSlot=hint.workflow_slot;d.modal.close();window.studioNavigate?.('custom-workflows')};



      body.append(workflows);



     }



     if(data.binding)body.append(e('p','Current: '+data.binding.phase+(data.binding.tag?' '+data.binding.tag:''),'note'));



     if(!hint.kind)return;



     const register=hint.action==='register-gguf';



     const options=data.backends.filter(b=>b.available!==false&&b.kind===hint.kind&&(!register||b.mode!=='connect')).sort((a,b)=>(a.mode==='builtin'?-1:b.mode==='builtin'?1:Number(!!b.check?.ok)-Number(!!a.check?.ok)));



     const select=e('select');select.setAttribute('aria-label','Local backend');



     if(data.auto_backend?.available){



      select.add(new Option('Automatic (reuse compatible Ollama first)','auto'));



      if(!data.binding)select.add(new Option('Automatic (separate local model store)','auto-isolated'));



     }



     for(const b of options)select.add(new Option(b.name+' | '+b.url,b.id));



     if(preferred&&options.some(b=>b.id===preferred))select.value=preferred;



     else if(data.binding&&options.some(b=>b.id===data.binding.backend))select.value=data.binding.backend;



     const row=e('div',null,'actions'),create=e('button','Create suggested backend');



     create.onclick=async()=>{const b=await window.studioCreateLocalBackend(hint.kind,data.entry.name+' backend');if(b)await draw(b.id)};



     if(!options.length&&!data.auto_backend?.available){if(data.auto_backend){const setup=e('button','Install / repair local Ollama');setup.onclick=()=>{d.modal.close();return window.reviewEngine('llm')};row.append(setup)}else row.append(create);body.append(row);status.textContent=data.auto_backend?.reason||'No matching backend profile exists. Review the suggested setup to continue.';return}



     if(data.auto_backend?.available)body.append(e('p','Automatic checks the existing local Ollama first and can start a separate app-owned backend if it is unavailable. A separate store uses the same runtime version, not a different inference engine. No download starts here.','note'));



     body.append(select,row);



     if(!register){



      const link=e('button','Link backend only');row.append(link);



      link.onclick=async()=>{link.disabled=true;try{



       const record=await pywebview.api.custom_backend_import_link(ident,select.value,true);status.textContent=record.phase;await draw(select.value);



      }catch(error){status.textContent=String(error)}finally{link.disabled=false}};



      return;



     }



     const check=e('button','Start / check backend'),go=e('button','Register with Ollama','primary'),cancel=e('button','Cancel import'),bar=e('progress');



     row.append(check,go);cancel.hidden=true;bar.hidden=true;bar.max=100;



     const isAuto=()=>['auto','auto-isolated'].includes(select.value);



     const refreshAuto=()=>{check.hidden=isAuto();go.textContent=isAuto()?'Set up and register':'Register with Ollama';};



     select.addEventListener('change',refreshAuto);refreshAuto();



     const agree=approval(body,'Approve starting the selected local Ollama and registering this model. Automatic may create a separate app-owned backend. Existing identical weights are reused where available. The original stays on disk.');



     body.append(e('p','About '+gb(hint.bytes)+' of local weights. Inference is not tested by registering a model.','note'),bar,cancel);



     go.disabled=true;agree.onchange=()=>{go.disabled=!agree.checked};



     check.onclick=async()=>{check.disabled=true;try{status.textContent=(await pywebview.api.custom_backend_start(select.value,true)).message}catch(error){status.textContent=String(error)}finally{check.disabled=false}};



     go.onclick=async()=>{



      const lock=value=>{go.disabled=check.disabled=select.disabled=agree.disabled=value;};



      lock(true);



      try{



       const token=await pywebview.api.custom_backend_import_register(ident,select.value,agree.checked);



       cancel.hidden=false;bar.hidden=false;



       cancel.onclick=()=>{cancel.disabled=true;void pywebview.api.custom_backend_import_cancel(token)};



       const pollImport=async()=>{



        try{



         const state=await pywebview.api.custom_backend_import_poll(token);



         if(!d.modal.isConnected)return;



         status.textContent=state.message;bar.value=state.progress||0;



         if(state.running){setTimeout(pollImport,450);return}



         cancel.hidden=true;cancel.disabled=false;



         if(state.ok){



          const b=options.find(item=>item.id===state.result.backend);



          status.textContent=state.message+' '+(b?.mode==='builtin'?'Refresh the Chat picker to select '+state.result.tag+'.':'Registered as '+state.result.tag+(b?' on '+b.url:' in the isolated backend')+'. Isolated imports are separate from the main Chat picker.');



          await load();



         }else{lock(false);if(!row.contains(create))row.append(create)}



        }catch(error){status.textContent=String(error);lock(false)}



       };void pollImport();



      }catch(error){status.textContent=String(error);lock(false);if(!row.contains(create))row.append(create)}



     };



    }catch(error){status.textContent=String(error)}



   }



   await draw();



  };



  function describeImport(hint){



   const header=hint.header||{};



   return [hint.format,hint.model_type,header.version!=null?'header v'+header.version:null,



    header.tensor_count!=null?header.tensor_count+' declared tensors':null,



    header.file_type!=null?'GGUF file type '+header.file_type:null].filter(Boolean).join(' · ');



  }



  window.studioImportLocalModel=(load=async()=>{})=>{



   const d=dialog('Import a local model'),select=e('select'),feedback=e('p','','note');



   select.setAttribute('aria-label','Model category');feedback.setAttribute('aria-live','polite');



   for(const c of ['Auto','LLMs','Images','3D','TTS','Music','Video','Transcription','Rigging'])select.add(new Option(c==='Auto'?'Detect from file metadata':c,c));



   d.body.append(e('p','Inspect existing files, suggest a backend, and review any setup before it runs.'),select,feedback);



   const consent=approval(d.body,'Add recognized model files to Models without moving, downloading or running them.');



   const folder=e('button','Choose folder','primary'),file=e('button','Choose model file');



   const choose=async single=>{folder.disabled=file.disabled=true;try{



    const result=await pywebview.api.catalog_import(select.value,single,consent.checked);



    if(!result.entry){const found=result.suggestion;feedback.textContent=(found?describeImport(found)+'. ':'')+result.message;return}



    d.modal.close();await load();await window.studioReviewImportedBackend(result.entry.id,result.message,load);



   }catch(error){feedback.textContent=String(error)}finally{folder.disabled=file.disabled=false}};



   folder.disabled=file.disabled=true;consent.onchange=()=>{folder.disabled=file.disabled=!consent.checked};



   folder.onclick=()=>choose(false);file.onclick=()=>choose(true);d.actions.prepend(folder,file);



  };



 window.studioConnectBackendFolder=async function(onConnected=async()=>{}){
   const info=await pywebview.api.models_backend_folder();if(!info)return;
   const box=dialog('Connect '+info.name),port=e('input');
   port.type='number';port.min='1024';port.max='65535';port.value=info.kind==='comfyui'?8189:info.port;port.setAttribute('aria-label','Local server port');
   const feedback=e('p','Start the existing backend yourself, and enter its actual loopback server port. The folder will not be executed or modified. Use a separate port for another ComfyUI instance.','note');
   const connect=e('button','Connect & verify','primary');box.body.append(e('p',info.path,'note'),e('label','Local server port'),port,feedback);box.actions.prepend(connect);
   connect.onclick=async()=>{connect.disabled=true;try{const reply=await pywebview.api.models_backend_connect(info.path,Number(port.value),true);feedback.textContent=reply.message;await onConnected()}catch(err){feedback.textContent=String(err)}finally{connect.disabled=false}};
 };

  async function openBackendManager(){
   const d=dialog('Backends'),list=e('div',null,'compact-backend-list'),status=e('p','Loading local backends…','note'),toolbar=e('div',null,'actions');
   d.modal.classList.add('compact-backend-dialog');list.setAttribute('aria-busy','true');toolbar.classList.add('compact-backend-toolbar');status.setAttribute('role','status');
   const custom=e('button','Custom','primary'),refresh=e('button','Refresh'),filter=e('input');
   filter.type='search';filter.placeholder='Search backends or models';filter.setAttribute('aria-label','Search backends or models');
   toolbar.append(filter,custom,refresh);
   if(window.shapeManagerButton)toolbar.append(window.shapeManagerButton());
   d.body.append(e('p','Manage local engines separately from model weights. Expand a backend to see the models that use it.','note'),toolbar,status,list);
   const expanded=new Set(),messages=new Map();let busy=false, activeActions=0,timer;
   function applyFilter(){const query=filter.value.trim().toLowerCase();for(const card of list.children)card.hidden=!!query&&!card.textContent.toLowerCase().includes(query)}
   filter.oninput=applyFilter;
   d.modal.addEventListener('close',()=>clearTimeout(timer));
   async function load(rescan=false){
    if(busy||!d.modal.open)return;if(!rescan&&(activeActions||document.querySelectorAll('dialog[open]').length>1)){timer=setTimeout(()=>load(false),2200);return}busy=true;refresh.disabled=true;list.setAttribute('aria-busy','true');status.textContent='Loading local backends.';
    try{
     const data=await pywebview.api.models_backend_rows(rescan);
     if(!d.modal.open)return;
     list.replaceChildren();
     for(const row of data.rows){
      const card=e('section',null,'compact-backend-row'),head=e('div',null,'compact-backend-head'),meta=e('div'),actions=e('div',null,'actions'),details=e('details'),message=e('p',messages.get(row.id)||'','note');
      meta.append(e('strong',row.name),e('span',row.action==='custom'?(row.installed?'Connected':'Saved · not verified'):(row.installed?'Detected':'Not installed'),'note'));
      const action=(label,fn)=>{const b=e('button',label);b.onclick=async()=>{b.disabled=true;activeActions++;message.textContent='Checking…';try{await fn()}catch(error){message.textContent=String(error)}finally{messages.set(row.id,message.textContent);activeActions--;b.disabled=false}};actions.append(b);return b};
      if(row.action==='engine'){
       const kind=row.id.slice(7);
       if(kind==='hi3d'){action(row.installed?'Repair':'Install',async()=>{d.modal.close();await window.reviewHi3dInstall(()=>{},document.createElement('button'))})}
       else if(kind==='transcription'){action(row.installed?'Setup options':'Install',async()=>{const p=await pywebview.api.engine_plan('all');p.components=p.components.filter(c=>c.kind===kind);d.modal.close();await window.reviewEngine('all',p)})}
       else action(row.installed?'Reinstall / repair':'Install',async()=>{d.modal.close();await window.reviewEngine(kind)});
      }
      if(row.action==='direct3d11')action(row.installed?'Setup / repair':'Install',async()=>{d.modal.close();await window.studioDirect3D11Setup()});
      if(row.action==='paint')action('Connect model folder',async()=>{const result=await pywebview.api.paint_connect();message.textContent=result.ready?'Paint model files detected.':'Paint checkpoint folder is incomplete.'});
      if(row.action==='native'||row.action==='upstream'){
       const install=action(row.installed?'Reinstall / repair':'Install',async()=>{
        const plan=await pywebview.api.models_backend_plan(row.id);
        const review=dialog('Review '+row.name+' setup');
        review.body.append(e('p','This prepares the backend without downloading its model weights. Existing user files are preserved.'),e('pre',JSON.stringify(plan,null,2),'metrics'));
        const approve=e('button','Approve setup','primary');review.actions.prepend(approve);
        approve.onclick=async()=>{approve.disabled=true;try{message.textContent=await pywebview.api.models_backend_install(row.id,true);messages.set(row.id,message.textContent);review.modal.close()}catch(err){review.body.append(e('p',String(err),'note'));approve.disabled=false}};
       });if(row.block){install.disabled=true;install.title=row.block}
      }
      action('Verify',async()=>{const v=await pywebview.api.models_backend_verify(row.id);message.textContent=v.message});
      action('Health & logs',async()=>window.studioBackendDiagnostics(row.id));
      const title=e('summary',row.models.length+' model'+(row.models.length===1?'':'s'));details.append(title);
      const modelList=e('ul',null,'compact-backend-models');for(const m of row.models){
       const li=e('li');li.append(e('span',m.name),e('span',m.installed?'Installed':(m.status||'Not installed'),'note'));modelList.append(li)
      }
      details.append(row.models.length?modelList:e('p','No registered model dependencies. This engine may support a separate studio or tool.','note'));
      if(row.detail)details.append(e('p',row.detail,'note'));if(row.path)details.append(e('p',row.path,'note'));for(const path of row.locations||[])details.append(e('p',path,'note'));
      details.open=expanded.has(row.id);details.ontoggle=()=>{if(details.open)expanded.add(row.id);else expanded.delete(row.id)};
      head.append(meta,actions);card.append(head,details,message);list.append(card);
     }
     applyFilter();status.textContent=data.scanning?'Scanning additional installed backend folders…':data.rows.length+' backends';
     if(data.scanning&&d.modal.open)timer=setTimeout(()=>load(false),2200);
    }catch(error){status.textContent=String(error)}finally{busy=false;refresh.disabled=false;list.setAttribute('aria-busy','false')}
   }
   refresh.onclick=()=>{clearTimeout(timer);load(true)};
   custom.onclick=async()=>{custom.disabled=true;try{await window.studioConnectBackendFolder(()=>load(false))}catch(err){status.textContent=String(err)}finally{custom.disabled=false}};
   await load();
  }
 window.reviewEngine=async (kind,preparedPlan)=>{



  const bundle=kind==='all',d=dialog(bundle?'Install required components':'Review engine setup');



  if(bundle){



   d.actions.lastChild.textContent='Set up later';



   d.modal.setAttribute('aria-label','Install required components');



   d.modal.classList.add('component-setup-dialog');



  }



  const status=e('p','Checking this computer…','note');status.setAttribute('role','status');d.body.append(status);



  const setupProgress=studioInlineProgress(status,'Engine setup check');



  setupProgress(true);



  try{



   const plan=preparedPlan||await pywebview.api.engine_plan(kind);



   setupProgress(false);



   status.textContent='';



   d.body.prepend(e('p',plan.notice),e('p','Install location · '+plan.destination,'note'));



   const details=e('pre',JSON.stringify(plan,null,2),'metrics');



   if(plan.block_reason){



    status.textContent=plan.block_reason;



    return;



   }



   const choices=[];



   if(bundle){



    const list=e('fieldset',null,'component-checklist');



    list.append(e('legend','Choose what to install'));



    const selection=e('div',null,'actions');



    const selectAll=e('button','Select all'),deselectAll=e('button','Deselect all');



    selection.append(selectAll,deselectAll);list.append(selection);



    for(const part of plan.components){



     const item=e('div',null,'component-choice'),label=e('label'),box=e('input'),summary=e('span');



     box.type='checkbox';box.value=part.kind;box.disabled=!!(part.installed||part.skip_reason);



     box.checked=!box.disabled&&!part.optional;



     summary.append(e('strong',part.name),e('small',part.installed?'Installed':part.skip_reason|| (part.optional?'Optional':'Recommended'),'note'));



     label.append(box,summary);item.append(label,e('p',part.contents,'note'));list.append(item);



     if(!box.disabled)choices.push(box);



    }



    const sources=e('details');sources.append(e('summary','Download sources and setup details'),details);



    d.body.insertBefore(list,status);d.body.insertBefore(sources,status);



    const video=e('div',null,'actions');



    const repairVideo=e('button','Install / repair video engine');



    const videoModels=e('button','Choose video models');



    repairVideo.onclick=()=>{d.modal.close();return window.reviewEngine('comfy')};



    videoModels.onclick=()=>{d.modal.close();return window.openRecommendedModels(['video'])};



    video.append(repairVideo,videoModels);d.body.insertBefore(video,status);



    if(!plan.missing_count){



     selection.hidden=true;



     d.actions.lastChild.textContent='Close';



     status.textContent='All supported components are already installed.';



     return;



    }



   }else d.body.insertBefore(details,status);



   const yes=bundle?null:approval(d.body,'I approve the third-party runtime installation and validation code listed above.');



   const run=e('button',bundle?'Install selected':'Install / repair','primary');



   const sync=()=>{run.disabled=bundle?!choices.some(box=>box.checked):!yes.checked};



   if(yes)yes.onchange=sync;



   const selectDependencies=(box)=>{



    for(const requirement of plan.components.find(part=>part.kind===box.value)?.requires||[]){



     const dependency=choices.find(choice=>choice.value===requirement);



     if(dependency)dependency.checked=true;



    }



   };



   for(const box of choices)box.onchange=()=>{



    if(box.checked)selectDependencies(box);



    else for(const choice of choices){



     if(plan.components.find(part=>part.kind===choice.value)?.requires?.includes(box.value))choice.checked=false;



    }



    sync();



   };



   if(bundle){



    const [selectAll,deselectAll]=d.body.querySelector('fieldset .actions').querySelectorAll('button');



    selectAll.onclick=()=>{for(const box of choices)box.checked=true;sync()};



    deselectAll.onclick=()=>{for(const box of choices)box.checked=false;sync()};



   }



   sync();



   run.onclick=async()=>{



    run.disabled=true;



    status.textContent='Starting setup…';setupProgress(true);



    try{



     const selected=bundle?choices.filter(box=>box.checked).map(box=>box.value):null;



     status.textContent=await pywebview.api.install_runtime(kind,bundle||yes.checked,selected);



     if(((bundle||kind==='wangp')&&status.textContent.startsWith('Setup started.'))||(kind==='trellis-v1'&&status.textContent.startsWith('Engine setup started.'))){



      if(bundle)offerStarterModels=true;



      d.modal.close();window.studioNavigate?.('tasks');return;



     }



    }catch(err){status.textContent=String(err)}finally{setupProgress(false)}



    sync();



   };



   d.actions.prepend(run);



  }catch(err){status.textContent=String(err)}finally{setupProgress(false)}



 };



 window.approveModelRun=row=>new Promise(resolve=>{const d=dialog('Run local model code');d.body.append(e('p','Run '+row.name+' using '+row.backend+' locally. This executes installed third-party model/runtime code; it does not download weights.'));const yes=approval(d.body,'I approve this local model-code run.'),run=e('button','Run locally','primary');run.disabled=true;yes.onchange=()=>run.disabled=!yes.checked;run.onclick=()=>{resolve(true);d.modal.close()};d.modal.addEventListener('close',()=>resolve(false));d.actions.prepend(run)});



 window.requestHuggingFaceAccess=(plan)=>new Promise(resolve=>{



  const saved=plan.needs_token===false;



  const d=dialog(saved?'Model access needed':plan.expired?'Replace expired or invalid token':'Enter a Hugging Face token');



  const terms=e('a','Open model terms on Hugging Face');



  terms.href=plan.model_url;terms.target='_blank';terms.rel='noopener noreferrer';



  const label=e('label','Hugging Face read token'),token=e('input');



  token.type='password';token.autocomplete='off';token.spellcheck=false;



  token.setAttribute('aria-label','Hugging Face read token');label.append(token);



  const status=e('p',null,'note');status.setAttribute('role','status');



  const save=e('button','Save token and retry','primary'),retry=e('button','Retry with saved token');



  save.disabled=true;retry.hidden=!!plan.needs_token;



  token.addEventListener('input',()=>{save.disabled=!token.value.trim()});



  label.addEventListener('keydown',event=>{if(event.key==='Enter'&&!save.disabled){event.preventDefault();save.click()}});



  d.body.append(e('p',(plan.model_name||'This model')+' requires publisher access. Accept its terms with the same account that issued your read token. Creative Studio saves the token encrypted for future installs.'),terms,label,status);



  const finish=value=>{token.value='';resolve(value);d.modal.close()};



  retry.onclick=()=>finish(true);



  save.onclick=async()=>{



   save.disabled=retry.disabled=true;



   try{await pywebview.api.account_login(token.value.trim());finish(true)}



   catch(error){status.textContent=String(error);save.disabled=!token.value.trim();retry.disabled=false}



  };



  d.modal.addEventListener('close',()=>{token.value='';resolve(false)},{once:true});



  d.actions.prepend(save,retry);



  if(saved){



   const info=e('p','Hugging Face accepted your token. Your account still needs access to '+plan.model_url.split('huggingface.co/').pop()+'. Accept the publisher’s terms or request access, and check that your token allows gated downloads. Retry after approval.');



   const change=e('button','Use another token');



   label.style.display=save.style.display='none';



   change.onclick=()=>{label.style.display=save.style.display='';change.remove();token.focus()};



   d.body.replaceChildren(info,terms,label,status);



   d.actions.prepend(change);



   retry.textContent='Check access again';retry.focus();



  }else token.focus();



 });



 // Inline installation status uses the same authoritative task snapshot as Tasks.
 const inlineInstallRows=new Map();let inlineInstallCounter=0;
 const inlineInstallNumber=v=>typeof v==='number'&&Number.isFinite(v)?v:null;
 const exactInstallId=value=>String(value||'').replace(/^catalog:/,'').replace(/^template-/,'');
 function modelInstallAnchor(origin,modelId){
  const page=document.querySelector('#page');if(!page||!origin||!page.contains(origin))return null;
  const voice=origin.closest('.voice-model-row');if(voice)return voice.querySelector('.voice-model-actions')||voice;
  const scope=origin.closest('.studio-input-shell,.voice-inputs,.universal-card,.catalog-card,.card')||page;
  const selects=[...scope.querySelectorAll('select')].filter(n=>!n.closest('[hidden]')&&n.getClientRects().length);
  const match=selects.find(n=>exactInstallId(n.value)===exactInstallId(modelId));
  const picker=match||selects.find(n=>n.closest('[data-model-picker],.model-chooser')||/model/i.test(n.getAttribute('aria-label')||''));
  if(picker){const field=picker.closest('label,[data-model-picker]')||picker;return field.closest('.model-chooser')||field}
  const action=origin.closest('.actions,.model-actions,.catalog-card,.voice-actions');return action&&page.contains(action)?action:origin.matches('button')?origin:null;
 }
 function inlineInstallView(task){
  const stage=String(task.stage||'');const active=['running','queued','paused'].includes(task.status);
  const bytes=inlineInstallNumber(task.downloaded_bytes),total=inlineInstallNumber(task.total_download_bytes);
  const transfer=active&&task.status==='running'&&(!stage||/^(Download|Downloading|Runtime download)$/i.test(stage))&&bytes!==null&&total!==null&&total>0;
  const pct=transfer?100*bytes/total:active&&task.status!=='queued'?(inlineInstallNumber(task.stage_percent)??inlineInstallNumber(task.percent)):null;
  return {active,pct:pct===null?null:Math.min(100,Math.max(0,pct)),transfer,stage,
   status:task.status==='queued'?'Queued':task.status==='paused'?'Paused':task.status==='finished'?'Installation finished':task.status==='failed'?'Installation failed':task.status==='canceled'?'Installation canceled':stage||'Installing'};
 }
 function renderInlineInstall(row,task){
  if(!row.panel.isConnected)return;
  const v=inlineInstallView(task);row.panel.hidden=false;
  row.title.textContent=row.name+' · '+v.status+(v.pct===null?'':' · '+Math.floor(v.pct)+'%');
  if(v.pct===null){row.bar.removeAttribute('value')}else row.bar.value=v.pct;
  row.bar.hidden=!v.active;row.detail.textContent=[v.transfer?(Math.max(0,task.downloaded_bytes)/1e9).toFixed(2)+' / '+(task.total_download_bytes/1e9).toFixed(2)+' GB':'',String(task.message||'')].filter(Boolean).join(' · ');
  if(!v.active)row.terminal=true;
 }
 function trackInlineInstall(taskId,name,origin,modelId=taskId,section=null,startTime=Date.now()/1000){
  const anchor=modelInstallAnchor(origin,modelId);if(!anchor||!anchor.parentElement)return null;
  const key=taskId+'@'+startTime+'-'+(++inlineInstallCounter);const old=[...inlineInstallRows.values()].find(r=>r.anchor===anchor&&r.taskId===taskId&&!r.terminal);
  if(old)return old;
  for(const [k,r] of inlineInstallRows)if(r.anchor===anchor&&r.taskId===taskId){r.panel.remove();inlineInstallRows.delete(k)}
  const panel=e('div',null,'studio-inline-model-progress'),title=e('strong',name+' · Starting installation…'),bar=e('progress'),detail=e('p','','note');
  panel.setAttribute('role','status');panel.setAttribute('aria-live','polite');bar.max=100;bar.setAttribute('aria-label',name+' installation progress');
  panel.append(title,bar,detail);anchor.after(panel);
  const rec={key,anchor,panel,title,bar,detail,taskId,section,startTime,name,terminal:false};inlineInstallRows.set(key,rec);
  updateInlineInstalls(window.studioCurrentTasks?.()||[],false);return rec;
 }
 function updateInlineInstalls(tasks,discover=true){
  if(!Array.isArray(tasks))return;
  for(const [key,r] of inlineInstallRows){
   if(!r.panel.isConnected){inlineInstallRows.delete(key);continue}
   if(r.terminal)continue;
   const candidates=tasks.filter(t=>(t.id===r.taskId||(r.section&&t.section===r.section))&&(!t.started_at||t.started_at>=r.startTime-3));
   const chosen=candidates.sort((a,b)=>(b.started_at||0)-(a.started_at||0))[0];if(chosen)renderInlineInstall(r,chosen);
  }
  if(!discover)return;
  // Returning to a studio reconnects a matching selected catalog model to its live job.
  const page=document.querySelector('#page');if(!page||page.hidden)return;
  for(const select of page.querySelectorAll('select')){
   if(select.closest('[hidden]')||!select.getClientRects().length)continue;
   const task=tasks.find(t=>String(t.id||'').startsWith('catalog:')&&t.section==='models'&&['running','queued','paused'].includes(t.status)&&exactInstallId(t.id)===exactInstallId(select.value));
   if(!task)continue;
   const anchor=modelInstallAnchor(select,select.value);
   if(!anchor||[...inlineInstallRows.values()].some(r=>r.anchor===anchor&&r.taskId===task.id&&!r.terminal))continue;
   const row=trackInlineInstall(task.id,task.title?.replace(/ installation$/i,'')||select.selectedOptions[0]?.textContent||'Model',select,select.value,null,task.started_at||0);
   if(row)renderInlineInstall(row,task);
  }
 }
 document.addEventListener('studiotasksnapshot',ev=>updateInlineInstalls(ev.detail));
 window.studioTrackInlineInstall=trackInlineInstall;
 window.reviewCatalogInstall=async(model,onStarted,origin=document.activeElement)=>{



  const d=dialog('Install '+model.name);



  const checking=e('p','Checking required files and disk space…','note');



  d.body.append(checking);



  const progress=studioInlineProgress(checking,'Model installation check');



  progress(true);



  try{



   const plan=await pywebview.api.catalog_plan(model.id);



   progress(false);



   if(plan.access_required){



    d.body.replaceChildren(e('p','Hugging Face access is required for this download.'));



    if(model.id==='pixel-ultratex-standard'){



     const alternate=e('button','Install Low VRAM GGUF');



     alternate.onclick=()=>{model.onVariantSelected?.('gguf');d.modal.close();return reviewCatalogInstall({id:'pixel-ultratex-gguf',name:'UltraTex Low VRAM GGUF'},onStarted,origin)};



     d.actions.prepend(alternate);



    }



    const authorize=e('button',plan.needs_token?'Enter Hugging Face token':'Check publisher access','primary');



    authorize.onclick=async()=>{



     if(await requestHuggingFaceAccess(plan)&&d.modal.open){d.modal.close();await reviewCatalogInstall(model,onStarted,origin)}



    };



    d.actions.prepend(authorize);



    await authorize.onclick();



    return;



   }



   const details=e('details');



   details.append(e('summary','Download and setup details'),e('p',plan.notice),e('pre',JSON.stringify(plan.runtime,null,2),'metrics'));



   for(const file of plan.files){



    details.append(e('p',(file.repo||file.url||'Publisher')+' / '+file.name+' · '+gb(file.size)+'\n'+file.destination,'note'));



   }



   d.body.replaceChildren(e('p','Download '+gb(plan.download_bytes)+' · '+gb(plan.disk_free_bytes)+' free'),e('p','License: '+plan.license),details);



   const approved=approval(d.body,'I accept the listed license and approve installing the required software and model files.');



   const start=e('button','Install','primary');start.disabled=true;



   approved.onchange=()=>{start.disabled=!approved.checked};



   start.onclick=async()=>{



    start.disabled=true;



    try{const message=await pywebview.api.catalog_install(plan.id,approved.checked);if(message==='Verified installation started.')trackInlineInstall('catalog:'+model.id,model.name,origin,model.id);onStarted?.(message);d.modal.close()}



    catch(error){d.body.append(e('p',String(error)));start.disabled=!approved.checked}



   };



   d.actions.prepend(start);



  }catch(error){d.body.replaceChildren(e('p',String(error)))}



 };



 window.reviewDirect3DInstall=async (progress=()=>{},origin=document.activeElement)=>{



  const d=dialog('Install Direct3D V3');



  d.body.append(e('p','This runs PixelArtistry’s Windows installer in the shared ComfyUI folder. It installs Direct3D, VecShape, UltraTex and their model files. Allow at least 51 GB of free space while installing. DINOv3 requires Hugging Face access.'));



  const clayLabel=e('label'),clay=e('input');clay.type='checkbox';clay.setAttribute('role','switch');clay.checked=true;



  clayLabel.append(clay,document.createTextNode(' Install the Qwen-Image clay model too (up to 17.3 GB)'));



  d.body.append(clayLabel);



  const approved=approval(d.body,'I approve the publisher installer and the selected model downloads.');



  const status=e('p',null,'note'),install=e('button','Install Direct3D V3','primary');



  d.body.append(status);d.actions.prepend(install);



  install.disabled=true;approved.onchange=()=>install.disabled=!approved.checked;



  install.onclick=async()=>{



   install.disabled=true;



   try{



    let plan=await pywebview.api.direct3d_install_plan();



    if(plan.access_required){



     if(!await requestHuggingFaceAccess(plan)||!d.modal.open)return;



     plan=await pywebview.api.direct3d_install_plan();



    }



    if(plan.access_required){status.textContent='Accept the DINOv3 terms with your Hugging Face account, then try again.';return}



    const message=await pywebview.api.direct3d_install(approved.checked,clay.checked);if(/started|added to tasks/i.test(message))trackInlineInstall('direct3d-install','Direct3D V3',origin,'direct3d-v3','direct3d-install');



    progress(message);d.modal.close();



   }catch(error){status.textContent=String(error)}



   finally{install.disabled=!approved.checked}



  };



 };



 window.reviewMeshInstall=async (models,addons,onProgress,origin=document.activeElement)=>{



  const d=dialog('Install selected 3D models and add-ons');



  d.body.append(e('p','Checking the selected downloads…','note'));



  try{



   const plan=await pywebview.api.mesh_install_plan(models,addons);



   if(!d.modal.open)return;



   if(plan.access_required){



    d.modal.close();



    if(await requestHuggingFaceAccess(plan))await reviewMeshInstall(models,addons,onProgress,origin);



    return;



   }



   d.body.replaceChildren(e('p','Model downloads · '+gb(plan.download_bytes)+'. Shared runtime tools may add to this total.'));



   for(const model of plan.models)d.body.append(e('p',model.name+' · '+gb(model.bytes)+' · '+model.license),e('p',model.notice,'note'));



   for(const component of plan.components)d.body.append(e('p',component.name),e('p',component.contents,'note'));



   const yes=approval(d.body,'I approve these downloads, their listed licenses, and local setup code.');



   const install=e('button','Install selected','primary');install.disabled=true;



   yes.onchange=()=>{install.disabled=!yes.checked};



   install.onclick=async()=>{



    install.disabled=true;



    try{



     const result=await pywebview.api.recommended_start(plan.token,yes.checked);if(/started|added to tasks/i.test(result))trackInlineInstall('recommended-models','Selected 3D model setup',origin,models[0]||'','recommended-models');



     onProgress(result);d.modal.close();



    }catch(error){d.body.append(e('p',String(error),'note'));install.disabled=!yes.checked}



   };



   d.actions.prepend(install);



  }catch(error){d.body.replaceChildren(e('p',String(error),'note'))}



 };



 window.installAndRun=async (model,onProgress,onReady)=>{



  await reviewCatalogInstall(model,message=>{



   onProgress(message);



   if(message!=='Verified installation started.')return;



   let active=false;



   const timer=setInterval(async()=>{



    if(active)return;



    active=true;



    try{



     const state=await pywebview.api.catalog_job(model.id);



     if(!state||!state.finished_at)return;



     clearInterval(timer);



     onProgress(state.message);



     const installed=(await pywebview.api.catalog_models()).find(row=>row.id===model.id)?.installed;



     if(installed&&!/failed|cancel/i.test(state.message))await onReady();



    }catch(error){clearInterval(timer);onProgress(String(error))}



    finally{active=false}



   },1500);



  });



 };



 showModels=async(initialCategory='All Models')=>{



  page.dataset.kind='models';



  frame.hidden=true;



  page.hidden=false;



  const library=e('div',null,'model-library');



  page.replaceChildren(library);



  page.scrollTop=0;







  const heading=e('div',null,'model-library-heading'),intro=e('div');



  intro.append(e('h1','Manage Models'),e('p','Browse by task, then install or open a model from its card.'));



  const starter=e('button','Recommended models','primary');



  starter.onclick=()=>window.openRecommendedModels();starter.dataset.recommendedEntry='true';



  const headerActions=e('div',null,'model-library-header-actions');
  const backends=e('button','3D engines & backends');backends.onclick=()=>openBackendManager();
  headerActions.append(starter,backends);heading.append(intro,headerActions);








  const toolbar=e('div',null,'model-library-toolbar'),search=e('input'),sort=e('select'),availability=e('select');



  search.type='search';



  search.placeholder='Search models';



  search.setAttribute('aria-label','Search models');



  sort.setAttribute('aria-label','Sort models');



  availability.setAttribute('aria-label','Installation status');



  for(const [value,label] of [



   ['name','Name'],['installed','Installed first'],['speed','Fastest'],['quality','Highest quality'],



   ['size','Smallest download'],['vram','Lowest VRAM'],['gpu','Best fit for my GPU']



  ])sort.add(new Option(label,value));



  for(const [value,label] of [['all','Any status'],['installed','Installed'],['download','Available to download']])



   availability.add(new Option(label,value));



  sort.value='installed';toolbar.append(search,availability,sort);







  const categories=[



   ['All Models','All'],['World Models','World Models'],['Training Models','Training Models'],['3D','3D'],['Images','Images'],['Video','Video'],['TTS','Voice'],



   ['Music','Music'],['LLMs','Language'],['Coding','Coding'],['Vision','Vision'],



   ['Transcription','Transcription'],['Rigging','Rigging'],['PixelArtistry','PixelArtistry']



  ];



  const groupName={TTS:'Voice models',Images:'Image models',Music:'Music models',Video:'Video models',



   Transcription:'Transcription',LLMs:'Language models','3D':'3D models',Rigging:'Rigging models'};



  const tabs=e('nav',null,'library-tabs');



  tabs.setAttribute('aria-label','Model categories');



  const tabButtons=new Map();



  let category=categories.some(([id])=>id===initialCategory)?initialCategory:'All Models';



  for(const [id,label] of categories){



   const button=e('button',label);



   button.onclick=()=>{category=id;render();if(id==='Training Models'&&trainingLoaded)void loadTrainingModels(true)};



   tabButtons.set(id,button);



   tabs.append(button);



  }







  const extraFilters=e('details',null,'model-library-options'),filterPanel=e('div',null,'model-filter-controls');



  extraFilters.append(e('summary','More filters'),filterPanel);



  const feature=e('select');



  feature.setAttribute('aria-label','Filter capabilities');



  for(const [value,label] of [



   ['','All capabilities'],['voice-cloning','Voice cloning'],['emotional','Emotional speech'],



   ['multilingual','Multilingual'],['image-editing','Image editing'],['fast','Fast image generation'],



   ['vocals','Music with vocals'],['coding','Coding'],['reasoning','Reasoning'],



   ['image-to-3d','Image to 3D'],['automatic-rigging','Automatic rigging'],['commercial','Commercial eligibility']



  ])feature.add(new Option(label,value));



  const checkbox=(label,initial=false)=>{



   const wrap=e('label',null,'model-filter-check'),input=e('input');



   input.type='checkbox';input.setAttribute('role','switch');input.checked=initial;



   wrap.append(input,e('span',label));filterPanel.append(wrap);



   return input;



  };



  filterPanel.append(feature);



  const recommended=checkbox('Recommended for my GPU');



  const offload=checkbox('Show models that need CPU offloading',true);



  const unsupported=checkbox('Show models that can’t run on this PC');



  const enableOffload=checkbox('Allow CPU offloading in supported workflows',localStorage.allowCpuOffload==='true');



  enableOffload.onchange=()=>{localStorage.allowCpuOffload=String(enableOffload.checked)};







  const tools=e('details',null,'model-library-options'),toolButtons=e('div',null,'model-library-tools');



  tools.append(e('summary','Library tools'),toolButtons);



  const refresh=e('button','Refresh models'),importButton=e('button','Add local folder'),



   discover=e('button','Discover repositories'),testModels=e('button','Test installed models');



  const updates=e('button','Check model updates');



  updates.onclick=()=>checkUpdates(true,updates);



  toolButtons.append(refresh,updates,importButton,discover,testModels);



  const registry=e('div',null,'registry-tools');



  registry.hidden=true;



  tools.append(registry);



  const options=e('div',null,'model-library-option-row');



  options.append(extraFilters,tools);







  const activity=e('div',null,'model-library-activity'),activityText=e('span'),progress=e('progress');



  const viewTasks=e('button','Downloads & Tasks');



  viewTasks.onclick=()=>window.studioNavigate?.('tasks');



  progress.max=100;



  progress.setAttribute('aria-label','Model download progress');



  activity.hidden=true;



  activity.append(activityText,viewTasks,studioProgressTrack(progress,6));



  const status=e('p','','note model-library-status');



  status.setAttribute('role','status');



  status.hidden=true;



  function report(message){



   status.textContent=message||'';



   status.hidden=!message;



  }



  const info=e('p','Loading models…','note model-library-count');



  const list=e('div',null,'catalog-sections');



  const imported=e('details',null,'card studio-workflow-catalog compact-workflow-dependencies');



  const review=e('button','Import or check workflows');



  review.onclick=()=>window.studioNavigate?.('custom-workflows');



  imported.append(e('summary','Workflow dependencies'),review);



  const workflowFiles=e('details',null,'card studio-workflow-catalog compact-workflow-dependencies');
  workflowFiles.open=false;
  function refreshWorkflowFiles(){
   const rows=window.studioWorkflowModelEntries?.(models)||[];
   workflowFiles.hidden=!rows.length;
   const installedCount=rows.filter(row=>row.status==='Installed').length;
   workflowFiles.replaceChildren(e('summary','Workflow model files ('+installedCount+' detected / '+rows.length+')'),
    e('p','Model files referenced by imported workflows. Installation is the last shared ComfyUI scan, not proof of runnable model compatibility.','note'));
   for(const row of rows){
    const card=e('div',null,'workflow-model-inventory-row'),meta=e('div'),actions=e('div',null,'actions');
    const path=row.folder?'ComfyUI/models/'+row.folder+'/'+row.name:'Folder not verified: '+row.name;
    meta.append(e('strong',row.name),e('p',row.status+' | '+path,'note'),e('p',row.catalogLabel?'Catalog model: '+row.catalogLabel:'Imported workflow file (no independent generation recipe)','note'));
    for(const item of row.workflows){const button=e('button','Check '+item.label);button.onclick=()=>{window.studioReviewWorkflowFile=item.file;window.studioNavigate?.('custom-workflows')};actions.append(button)}
    if(row.source&&row.status!=='Installed'){const link=e('a','Publisher file');link.href=row.source;link.target='_blank';link.rel='noopener noreferrer';actions.append(link)}
    card.append(meta,actions);workflowFiles.append(card);
   }
  }
  document.addEventListener('studioworkflowmodelschanged',function refresh(){if(!library.isConnected){document.removeEventListener('studioworkflowmodelschanged',refresh);return}refreshWorkflowFiles()});
  const importedRows=window.studioImportedWorkflows?.()||[];



  for(const row of importedRows){



   const missing=(row.refs||[]).filter(ref=>row.statuses?.[ref.folder+'|'+ref.name]==='Missing');



   const line=e('div',null,'actions'),check=e('button','Review '+row.label);



   check.onclick=()=>{window.studioReviewWorkflowFile=row.file;window.studioNavigate?.('custom-workflows')};



   const note=!row.statuses?'Not checked':missing.length?missing.length+' missing: '+missing.map(ref=>ref.name).join(', '):'No missing files at last scan';



   line.append(check,e('p',note,'note'));imported.append(line);



  }



  const nativeGameAsset=e('button','GameAsset-Tex 4B setup');nativeGameAsset.onclick=()=>window.reviewGameAssetTexSetup?.();toolButtons.append(nativeGameAsset);
  const gameassetCard=e('section',null,'card studio-workflow-catalog compact-workflow-dependencies gameasset-library-card'),gameassetStatus=e('p','Checking GameAsset-Tex files…','note'),gameassetReview=e('button','Review setup'),gameassetMeta=e('div',null,'gameasset-library-meta');
  gameassetReview.setAttribute('aria-label','Review GameAsset-Tex setup');
  let gameassetInfo=null,gameassetAvailable=Boolean(pywebview.api.gameasset_tex_status);
  function showGameasset(){const relevant=['All Models','3D','PixelArtistry'].includes(category),query=search.value.toLowerCase().trim(),matches=!query||'gameasset-tex 4b 3d texture model texturing'.includes(query),status=availability.value;gameassetCard.hidden=!gameassetAvailable||!relevant||!matches||(status==='installed'&&!gameassetInfo?.installed)||(status==='download'&&gameassetInfo?.installed===true);}
  gameassetCard.hidden=true;gameassetReview.onclick=()=>window.reviewGameAssetTexSetup?.(()=>checkGameasset());
  gameassetMeta.append(e('h3','GameAsset-Tex 4B · 3D texture model'),gameassetStatus);gameassetCard.append(gameassetMeta,gameassetReview);
  async function checkGameasset(){if(!gameassetAvailable)return;showGameasset();try{const info=await pywebview.api.gameasset_tex_status();if(!gameassetCard.isConnected)return;gameassetInfo=info&&typeof info==='object'?info:null;const label=gameassetInfo?.ready?'Runtime available':gameassetInfo?.installed?'Files verified; runtime not ready':'Setup required';gameassetStatus.textContent=label+(typeof gameassetInfo?.message==='string'&&gameassetInfo.message?' · '+gameassetInfo.message:'');showGameasset();}catch(error){gameassetStatus.textContent='Setup status unavailable. Review setup to retry.';showGameasset()}}
  document.addEventListener('taskfinished',function latestGameasset(event){if(!gameassetCard.isConnected){document.removeEventListener('taskfinished',latestGameasset);return}if(event.detail?.section==='gameasset-tex-install')checkGameasset()});
  const nativeDirect3D=e('button','Direct3D 1.1 setup');nativeDirect3D.onclick=()=>window.studioDirect3D11Setup();toolButtons.append(nativeDirect3D);

  options.append(imported);library.append(heading,toolbar,tabs,options,workflowFiles,gameassetCard,activity,status,info,list);void checkGameasset();window.studioRefreshRecommendationEntry?.(starter);



  const modelProgress=studioInlineProgress(info,'Model inventory');







  let models=[],registryView,registryCounts={},modelCount=0,visibleNative=0,visibleRegistry=0;
  refreshWorkflowFiles();



  let loading=false,loaded=false,polling=false,completionSignature=null,empty;



  const isPixel=m=>Boolean(m.pixel_id||m.pixel_runtime||m.tags?.includes('pixelartistry'));



  const matchesCategory=(m,c)=>c==='All Models'||



   (c==='PixelArtistry'?isPixel(m):c==='Coding'?m.tags?.includes('coding'):



    c==='Vision'?m.category==='LLMs'&&m.tags?.includes('vision'):m.category===c);



  function matchesAvailability(installed,downloadable){



   return availability.value==='all'||(availability.value==='installed'?installed:!installed&&downloadable);



  }



  function showForHardware(needsOffload,blocked){



   return blocked?unsupported.checked:needsOffload?offload.checked:true;



  }



  function matchesFeature(model,tag){



   if(!tag)return true;



   if(tag==='commercial')return String(model.commercial).startsWith('eligible');



   const partial={emotional:'emotion',fast:'fast',vocals:'vocal','automatic-rigging':'rigging'};



   return (model.tags||[]).some(value=>value===tag||partial[tag]&&value.includes(partial[tag]));



  }



  const isDownloadable=model=>model.install_enabled&&!model.hardware_ineligible&&!model.hardware_blocked;



  let worldRows=[],worldLoaded=false,worldPending=false;



  async function loadWorldModels(){



   if(worldPending||worldLoaded||!window.pywebview?.api?.world_studio_models)return;



   worldPending=true;



   try {



    const incoming=await window.pywebview.api.world_studio_models();



    if(Array.isArray(incoming)) worldRows=incoming;



    worldLoaded=true;



    if(library.isConnected)render();



   }catch(err){worldLoaded=true;if(library.isConnected)render()}



   finally{worldPending=false}



  }



  function appendWorldModels(parent,query){



   const rows=worldRows.filter(row=>!query||[row.name,row.category,row.description].filter(Boolean).join(' ').toLowerCase().includes(query));



   const section=e('section',null,'catalog-group'),grid=e('div',null,'universal-catalog');



   section.append(e('h2','World Models'),e('p','Local generators, prepared backends and reference projects for complete 3D scenes. A runtime check is not proof that model weights or GPU generation work.','note'),grid);



   for(const row of rows){



    const card=e('article',null,'card');



    const status=row.local_preflight?'Experimental native adapter; setup and inference verification required':



     row.connector?(row.preflight_passed?'Runtime check passed; weights unverified':'Local connector available; setup needed'):'Reference only; no runner bundled';



    card.append(e('h3',row.name),e('p',status,'note'));



    if(Array.isArray(row.outputs))card.append(e('p','Output: '+row.outputs.join(', ')));



    if(typeof row.license==='string')card.append(e('p','License: '+row.license));



    if(row.connector){



     const setup=e('button','Open World Studio setup');



     setup.onclick=()=>window.studioOpenWorldModel(row.connector);



     card.append(setup);



    }else if(row.local_preflight&&row.id==='vggt'){



     const check=e('button','Open VGGT file check');



     check.onclick=()=>window.studioOpenVGGTSetup();



     card.append(check);



    }



    try{



     const url=new URL(row.repository);



     if(url.protocol==='https:'){



      const link=e('a','Official project');link.href=url.href;link.target='_blank';link.rel='noopener noreferrer';card.append(link);



     }



    }catch{}



    grid.append(card);



   }



   if(!rows.length)section.append(e('p',worldLoaded?'No matching world models.':'Loading world model registry...','note'));



   parent.append(section);



   return rows.length;



  }



  function updateCount(){



   const shown=visibleNative+visibleRegistry;



   const total=models.length+modelCount+worldRows.length;



   info.textContent=shown+' '+(shown===1?'model':'models')+(shown!==total?' shown':'');



   if(empty)empty.hidden=!loaded||shown>0;



   for(const [id,label] of categories){



    const count=id==='World Models'?worldRows.length:models.filter(model=>matchesCategory(model,id)).length+(id==='All Models'?modelCount+worldRows.length:registryCounts[id]||0);



    const button=tabButtons.get(id);



    button.textContent=label+' · '+count;



    button.classList.toggle('selected',category===id);



    button.setAttribute('aria-pressed',String(category===id));



   }



  }







  let savedReferences=[];



  async function load(){



   if(loading||!library.isConnected)return;



   loading=true;



   modelProgress(true);



   try{



    if(pywebview.api.chat_model_references)savedReferences=await pywebview.api.chat_model_references();



    const publisher=publisherDates();const rows=(await pywebview.api.catalog_models(true)).map(row=>publisher[row.repo]?.date?{...row,last_updated:publisher[row.repo].date}:row);



    if(!library.isConnected)return;



    models=rows.filter(model=>model.comfy_workflow_pack||model.refinement||model.reference_only||model.installed||model.install_enabled||model.hardware_blocked||model.hardware_ineligible);



    loaded=true;
    refreshWorkflowFiles();



    render();



   }catch(error){report(String(error))}



   finally{loading=false;modelProgress(false)}



  }







  refresh.onclick=()=>{report('');void load()};



  testModels.onclick=()=>diagnostics(models.filter(model=>!model.refinement));



  importButton.textContent='Import local model';
  importButton.onclick=()=>window.studioImportLocalModel(load);

  discover.onclick=()=>{page.dataset.kind='discovery';openDiscovery()};



  function installModel(model,button){



   if(model.refinement){



    return window.reviewHi3dInstall(async message=>{report(message);await load();void poll()},button);



   }



   return reviewCatalogInstall(model,message=>{report(message);void poll()});



  }







  function nativeCard(model){



   const rating=e('div',null,'model-card-ratings');



   if(model.speed){



    const measured=typeof model.speed.value==='number';



    const speed=measured?model.speed.value.toFixed(2)+' '+String(model.speed.metric||'').replaceAll('_',' ')+' measured':'estimated';



    rating.append(e('span','Speed '+stars(model.speed.stars)+' · '+speed));



   }



   if(model.user_review||model.quality){



    rating.append(e('span','Quality '+stars((model.user_review||model.quality).stars)+(model.user_review?' · your review':' · estimated')));



   }



   const storage=model.krea_reference_only?gb(model.publisher_download_bytes)+' (listed bundle; no weights bundled)':model.reference_only?'Weights not bundled':model.download_bytes==null?null:(model.refinement?'About ':'')+gb(model.download_bytes)+' model files';



   const memory=model.krea_reference_only?'VRAM unmeasured':model.reference_only?'Publisher VRAM in details':model.vram_requirement?.gb==null?model.vram_requirement?.label:



    (model.refinement?'':'About ')+model.vram_requirement.gb+' GB VRAM';



   const shortStatus=model.installed&&!model.refinement?'Installed':model.status;



   const card=modelCard(model.name,shortStatus,model.installed,model.description,[storage,memory],rating.childElementCount?rating:null);



   card.dataset.modelId=model.id;



   if(!isDownloadable(model)&&(model.hardware_reason||model.hardware_ineligible)){



    card.append(e('p',model.hardware_reason||model.fit_note,'note model-availability-note'));



   }



   const description=e('details',null,'model-card-description');



   description.append(e('summary','Model details'));



   const actions=e('div',null,'model-card-actions'),more=e('div',null,'actions');



   const button=(label,run,{primary=false,disabled=false}={})=>{



    const control=e('button',label,primary?'primary':'');



    control.type='button';control.disabled=disabled;control.onclick=()=>run(control);



    return control;



   };



   const openLocation=()=>button('Open file location',async()=>{



    try{await pywebview.api.catalog_open_location(model.id)}catch(error){report(String(error))}



   });



   const canUse=!model.hardware_ineligible&&!model.hardware_blocked;



   let open;



   if(model.refinement){



    if(model.installed&&!model.hardware_reason){



     open=button('Open 3D Studio',()=>{



      localStorage.studio3DMode='three';



      window.studioNavigate?.('three');



     },{primary:true});



    }



   }else if(model.id==='nemotron-labs-image-30b-a3b'){



    if(model.installed)open=button('Open Image Studio',()=>{



     localStorage['model-image-image']=model.legacy_id;



     window.studioNavigate?.('image');



    },{primary:true,disabled:!canUse});



   }else if(model.pixel_id||model.template){



    open=button('Open workflow',()=>model.pixel_id?openPixelStudio(model.pixel_id):openTemplateStudio(model.id),{primary:true,disabled:!canUse});



   }else if(['faster-whisper-turbo','rife-422','bs-roformer-dereverb'].includes(model.id)){



    open=button('Open Media Tools',()=>window.studioNavigate?.('media'),{primary:true});



   }else if(model.generate_enabled){



    open=button('Generate',()=>generateModel(model),{primary:true,disabled:!canUse});



   }







   if(model.comfy_workflow_pack){



    if(!model.installed)actions.append(button('Install Direct3D V3',()=>reviewDirect3DInstall(report),{primary:true}));



    actions.append(button('Workflow',()=>openWorkflowEditor('direct3d:PixelArtistry_Direct3D_01_Default')));



   }else if(model.installed){



    const location=openLocation();



    actions.append(open||location);



    if(open)more.append(location);



    if(model.local_path){



     actions.append(button('Review backend',()=>window.studioReviewImportedBackend(model.id,undefined,load)));



    }else if(!model.refinement){



     if(isDownloadable(model))more.append(button('Review / repair',control=>installModel(model,control)));



     more.append(button('Test model',()=>diagnostics(models,model)));



     if(model.pixel_id!=='watertight'){const remove=button('Uninstall',()=>uninstallModel(model));remove.classList.add('studio-danger');more.append(remove)}



    }



   }else if(model.installing){



    actions.append(button('Installing…',()=>{},{disabled:true}));



   }else if(isDownloadable(model)){



    actions.append(button(model.resume?'Resume download':'Install',control=>installModel(model,control),{primary:true}));



    if(open)more.append(open);



   }else if(model.setup_needed){



    actions.append(button('Set up image engine',()=>window.reviewEngine('comfy'),{primary:true}));



   }else if(open){



    actions.append(open);



   }



   if(!model.refinement&&!model.comfy_workflow_pack){



    if(model.benchmark_enabled)more.append(button('Benchmark',()=>benchmarkModel(model)));



    more.append(button('Rate quality',()=>reviewModel(model)));



   }



   if(more.childElementCount)description.append(more);



   details(description,model);



   addPublisherBenchmark(description,model.name);



   if(model.hardware_reason)description.append(e('p',model.hardware_reason,'note'));



   const example=/pixal3d/i.test(model.name)?['TencentARC/Pixal3D','master']:



    /trellis/i.test(model.name)&&!/trellis[. ]*2/i.test(model.name)?['microsoft/TRELLIS','main']:null;



   if(example){



    const gallery=e('details',null,'model-card-example');



    gallery.append(e('summary','Publisher example'));



    gallery.ontoggle=()=>{



     if(!gallery.open||gallery.querySelector('img'))return;



     const image=e('img'),source=e('a','View publisher examples');



     source.href='https://github.com/'+example[0];source.target='_blank';source.rel='noreferrer';



     image.alt='Example outputs from '+example[0];image.referrerPolicy='no-referrer';



     image.src='https://raw.githubusercontent.com/'+example.join('/')+'/assets/teaser.png';



     image.onerror=()=>image.remove();



     gallery.append(image,source);



    };



    description.append(gallery);



   }



   actions.append(description);



   card.append(actions);



   useModelDropdown(description);



   return card;



  }







  let trainingRows=[],trainingLoaded=false,trainingPending=false,trainingMessage='';



  async function loadTrainingModels(force=false){



   if(trainingPending||trainingLoaded&&!force)return;



   trainingPending=true;



   try{



    const loaded=await window.pywebview.api.training_model_list();
    if(!Array.isArray(loaded))throw new Error('Training model list unavailable.');trainingRows=loaded;



    trainingLoaded=true;trainingMessage='';



   }catch(err){trainingLoaded=true;trainingMessage='Training model records could not be loaded.';}



   finally{trainingPending=false;if(library.isConnected)render()}



  }







  function render(){



   const query=search.value.toLowerCase().trim();
   showGameasset();



   const trainingOnly=category==='Training Models';



   if((trainingOnly||category==='All Models')&&!trainingLoaded&&!trainingPending)void loadTrainingModels();



   if(trainingOnly){



    sort.disabled=availability.disabled=true;extraFilters.hidden=true;registry.hidden=true;



    list.replaceChildren();empty=null;



    visibleNative=window.studioTrainingCatalog?.(list,trainingRows,query,{showEmpty:true,message:trainingPending?'Loading training artifacts…':trainingMessage})||0;



    visibleRegistry=0;updateCount();return;



   }



   if(!worldLoaded&&!worldPending)void loadWorldModels();



   const worldOnly=category==='World Models';



   sort.disabled=availability.disabled=worldOnly;



   extraFilters.hidden=worldOnly;



   if(worldOnly){



    registry.hidden=true; list.replaceChildren();



    visibleNative=appendWorldModels(list,query);visibleRegistry=0;empty=null;



    updateCount();return;



   }



   const rows=models.filter(model=>



    (model.installed||model.refinement||model.reference_kind==='standalone-mesh-paint'||showForHardware(model.cpu_offload_eligible,model.hardware_ineligible||model.hardware_blocked))&&



    matchesCategory(model,category)&&matchesAvailability(model.installed,isDownloadable(model))&&



    (!recommended.checked||model.recommended)&&matchesFeature(model,feature.value)&&



    [model.name,model.description,model.best_for,...(model.tags||[])].join(' ').toLowerCase().includes(query));



   const value=(model,key)=>{



    if(key==='speed')return -(model.speed?.stars??-1);



    if(key==='quality')return -(model.user_review?.stars??model.quality?.stars??-1);



    if(key==='vram')return model.vram_requirement?.gb??Infinity;



    if(key==='size')return model.download_bytes??Infinity;



    if(key==='gpu')return -Number(!!model.recommended);



    if(key==='installed')return -Number(!!model.installed);



    return 0;



   };



   rows.sort((a,b)=>value(a,sort.value)-value(b,sort.value)||a.name.localeCompare(b.name));



   const groups=category==='All Models'?['3D','Images','Video','TTS','Music','LLMs','Transcription','Rigging']:



    category==='PixelArtistry'?[...new Set(rows.map(row=>row.category))]:



    ['Coding','Vision'].includes(category)?['LLMs']:[category];



   registry.hidden=!['All Models','LLMs','Coding','Vision'].includes(category);



   const sections=document.createDocumentFragment();



   for(const group of groups){



    const matching=rows.filter(model=>model.category===group);



    if(!matching.length&&(group!=='LLMs'||registry.hidden))continue;



    const section=e('section',null,'catalog-group'),grid=e('div',null,'universal-catalog');



    if(group==='LLMs')grid.dataset.languageGrid='';



    const title=category==='Coding'?'Coding models':category==='Vision'?'Vision models':groupName[group]||group;



    section.append(e('h2',title),grid);



    for(const model of matching)grid.append(nativeCard(model));



    sections.append(section);



   }



   empty=e('div',null,'model-library-empty');



   empty.hidden=true;



   const reset=e('button','Clear search and filters');



   reset.onclick=()=>{



    search.value='';feature.value='';availability.value='all';



    recommended.checked=offload.checked=unsupported.checked=false;



    category='All Models';render();search.focus();



   };



   empty.append(e('p','No matching models.'),reset);



   const references=savedReferences.filter(row=>(category==='All Models'||category===row.category)&&availability.value==='all'&&



    !feature.value&&!recommended.checked&&row.name.toLowerCase().includes(query));



   if(references.length){



    const section=e('section',null,'catalog-group'),grid=e('div',null,'universal-catalog');



    section.append(e('h2','Saved model references'),e('p','Publisher links saved for review. These are not installed weights.','note'),grid);



    for(const row of references){



     const card=e('article',null,'card'),source=e('button','Open verified source');



     source.onclick=()=>void pywebview.api.chat_open_web_url(row.url);



     card.append(e('h3',row.name),e('p','License: '+(row.license||'not listed'),'note'),source);grid.append(card);



    }



    sections.prepend(section);



   }



   const worldCount=category==='All Models'&&availability.value==='all'&&!feature.value&&!recommended.checked?appendWorldModels(sections,query):0;



   const trainingCount=category==='All Models'&&availability.value!=='download'&&!feature.value&&!recommended.checked?



    window.studioTrainingCatalog?.(sections,trainingRows,query)||0:0;



   sections.append(empty);



   list.replaceChildren(sections);



   visibleNative=rows.length+worldCount+trainingCount+references.length;visibleRegistry=0;



   if(!registry.hidden){



    registryView??=ollamaCatalog(registry,(row,installed)=>{



     const terms=search.value.trim().toLowerCase();



     return (installed||showForHardware(row.fit?.startsWith('Works with CPU offloading'),row.state==='Verified'&&!row.compatible&&row.fit!=='Waiting for the hardware scan'))&&



      matchesAvailability(installed,row.state==='Verified'&&row.compatible)&&



      (!recommended.checked||installed||row.fit==='GPU likely')&&(!feature.value||row.features.includes(feature.value))&&



      (!['Coding','Vision'].includes(category)||row.features.includes(category.toLowerCase()))&&



      [row.key,row.tag,row.parameters,row.quantization,...row.features].filter(Boolean).join(' ').toLowerCase().includes(terms);



    },()=>list.querySelector('[data-language-grid]'),(total,visible,counts)=>{



     const grid=list.querySelector('[data-language-grid]');



     const hasNative=!!grid?.querySelector('.universal-card:not(.ollama-model-card)');



     if(grid)grid.parentElement.hidden=!hasNative&&!visible;



     modelCount=total;visibleRegistry=visible;registryCounts=counts;updateCount();



    },()=>sort.value);



    registryView.render();



   }



   updateCount();



  }



  function onHardware(){



   if(!library.isConnected)return;



   void load();



   registryView?.load(false);



  }



  document.addEventListener('studiohardware',onHardware,{once:true});



  let searchTimer;



  search.oninput=()=>{clearTimeout(searchTimer);searchTimer=setTimeout(()=>{if(library.isConnected)render()},100)};



  for(const control of [sort,availability,feature,recommended,offload,unsupported])control.onchange=render;







  function modelTask(task){



   return ['models','downloads','hi3d-install','recommended-models','ollama-catalog','pixel-install'].includes(task.section)||



    ['pixel-install','required-components'].includes(task.id)||



    /installation|model download/i.test(task.title||'');



  }



  async function poll(){



   if(polling||!library.isConnected)return;



   polling=true;



   try{



    const tasks=(await pywebview.api.tasks()).filter(modelTask);



    if(!library.isConnected)return;



    const running=tasks.filter(task=>['running','queued'].includes(task.status));



    const active=running.find(task=>task.section==='hi3d-install')||running[0];



    activity.hidden=!active;



    if(active){



     const transfer=Number(active.total_download_bytes)>0&&Number.isFinite(active.downloaded_bytes);



     const percent=studioProgressPercent(transfer?100*active.downloaded_bytes/active.total_download_bytes:



      active.stage_percent??active.percent);



     activityText.textContent=[active.title,active.message,percent==null?'':Math.round(percent)+'%',



      running.length>1?'+'+(running.length-1)+' more':''].filter(Boolean).join(' · ');



     progress.hidden=false;studioSetProgress(progress,percent,!!active.paused);



     studioLoadingText(activityText,!active.paused&&percent==null);



    }



    const signature=JSON.stringify(tasks.map(task=>[task.id,task.status,task.finished_at]));



    if(completionSignature!==null&&signature!==completionSignature){



     const latest=tasks.filter(task=>['finished','failed','canceled'].includes(task.status))



      .sort((a,b)=>(b.finished_at||0)-(a.finished_at||0))[0];



     if(!active&&latest)report(latest.message);



     await load();



    }



    completionSignature=signature;



   }catch(error){if(!loaded)report(String(error))}



   finally{polling=false}



  }







  async function uninstallModel(m){const d=dialog('Uninstall '+m.name);d.body.append(e('p','Checking shared dependencies…'));try{const p=await pywebview.api.catalog_uninstall_plan(m.id);d.body.replaceChildren(e('p',p.notice),e('p',gb(p.bytes)+' in selected model files'));const details=e('details');details.append(e('summary','Files to remove: '+p.files.length));for(const file of p.files)details.append(e('p',file,'note'));d.body.append(details);if(p.kept.length)d.body.append(e('p',p.kept.length+' shared or user-owned files will be kept.','note'));const yes=approval(d.body,'Delete the listed model files and keep shared data and saved outputs.'),remove=e('button','Uninstall this model','studio-danger studio-danger-confirm');remove.disabled=true;yes.onchange=()=>remove.disabled=!yes.checked;remove.onclick=async()=>{try{status.textContent=await pywebview.api.catalog_uninstall(p.id,yes.checked);d.modal.close();await load()}catch(err){d.body.append(e('p',String(err)))}};d.actions.prepend(remove)}catch(err){d.body.replaceChildren(e('p',String(err)))}}



  function benchmarkModel(m){const d=dialog('Benchmark '+m.name),preset=e('select');for(const p of ['Fast','Balanced','Quality'])preset.append(e('option',p));preset.value='Balanced';d.body.append(e('p','Runs a standardized local generation. Results retain the actual configuration and hardware; quality is rated separately.'),preset);if(m.category==='TTS'){const ref=e('button','Choose benchmark reference voice');ref.onclick=async()=>d.body.append(e('p',await pywebview.api.choose_reference()));d.body.append(ref)}const yes=approval(d.body,'I approve execution of this installed third-party model and runtime code.'),start=e('button','Benchmark locally','primary');start.disabled=true;yes.onchange=()=>start.disabled=!yes.checked;start.onclick=async()=>{try{status.textContent=await pywebview.api.catalog_benchmark(m.id,preset.value,yes.checked);d.modal.close()}catch(err){d.body.append(e('p',String(err)))}};d.actions.prepend(start)}



  function reviewModel(m){const d=dialog('Your quality review'),rating=e('select'),notes=e('textarea');for(let n=5;n>0;n--){const o=e('option',stars(n));o.value=n;rating.append(o)}notes.placeholder='What worked well? What needs improvement?';notes.rows=3;d.body.append(e('p','Your subjective review stays separate from measured speed.'),rating,notes);const save=e('button','Save review','primary');save.onclick=async()=>{try{status.textContent=await pywebview.api.catalog_review(m.id,Number(rating.value),notes.value);d.modal.close();await load()}catch(err){d.body.append(e('p',String(err)))}};d.actions.prepend(save)}



  function generateModel(m){if(m.category==='3D'){localStorage['model-three-mesh']='catalog:'+m.id;localStorage.studio3DMode='three';document.querySelector('[data-page=three]').click();return}const d=dialog('Generate with '+m.name),prompt=e('textarea'),preset=e('select'),offload=e('input'),offloadLabel=e('label',null,'actions'),result=e('div');prompt.placeholder=m.category==='LLMs'?'Ask the local model anything':'Describe what to create';prompt.rows=4;for(const p of ['Fast','Balanced','Quality'])preset.append(e('option',p));preset.value='Balanced';offload.type='checkbox';offload.setAttribute('role','switch');offloadLabel.append(offload,e('span','Use CPU offloading (where supported)'));d.body.append(prompt,preset,offloadLabel);if(m.category==='TTS'){const ref=e('button','Choose reference voice');ref.onclick=async()=>result.textContent=await pywebview.api.choose_reference();d.body.append(ref)}const yes=approval(d.body,'I approve running this installed third-party model/runtime locally.'),run=e('button','Generate','primary');run.disabled=true;yes.onchange=()=>run.disabled=!yes.checked;run.onclick=async()=>{try{result.textContent=await pywebview.api.catalog_generate(m.id,prompt.value,preset.value,yes.checked,offload.checked)}catch(err){result.textContent=String(err)}};d.actions.prepend(run);d.body.append(result);let last=null;const timer=setInterval(async()=>{if(!d.modal.isConnected){clearInterval(timer);return}const s=await pywebview.api.catalog_job(m.id);if(s.running){result.textContent=s.message;return}if(s.result&&s.result!==last){last=s.result;result.replaceChildren(e('p',s.message));if(s.url){if(m.category==='Images'){const img=e('img');img.src=s.url;img.style.width='100%';result.append(img)}else if(['TTS','Music'].includes(m.category)){const audio=e('audio');audio.controls=true;audio.src=s.url;result.append(audio)}else{const response=await fetch(s.url);result.append(e('pre',await response.text(),'metrics'))}const link=e('a','Save result');link.href=s.url;link.download=s.result.split(/[\\/]/).pop();result.append(link)}}else if(s.message.includes('failed'))result.textContent=s.message},1000)}



  await load();



  void poll();



  const timer=setInterval(()=>{



   if(!library.isConnected){clearInterval(timer);document.removeEventListener('studiohardware',onHardware);return}



   void poll();



  },1500);



 };



 const badges=e('div',null,'hardware-badge-list');badges.setAttribute('aria-label','Hardware');document.querySelector('header').insertBefore(badges,document.querySelector('.studio-header-tools'));



 function hardwareDetails(){window.studioHardwareGuide.open()}



 let wasScanning=true,lastHardwareLabel='';



 function showHardwareBadges(rows,ram){



  const label=JSON.stringify([rows,ram]);if(label===lastHardwareLabel)return;lastHardwareLabel=label;



  badges.replaceChildren(...rows.slice(0,1).map(()=>{



   const badge=e('button','Hardware details','hardware-badge');badge.type='button';



   badge.onclick=hardwareDetails;return badge;



  }));



 }



 showHardwareBadges([{name:'Scanning hardware…'}]);



 function paintHardware(h){



  const gpus=h.gpus||[];



  showHardwareBadges(h.scanning?[{name:'Scanning hardware.'}]:gpus.length?gpus:[{name:h.ram_gb?'CPU · '+Math.ceil(h.ram_gb)+' GB RAM':'CPU'}],h.ram_gb);



  if(wasScanning&&!h.scanning)document.dispatchEvent(new Event('studiohardware'));



  wasScanning=!!h.scanning;



 }



 let sharedAt=0,hardwareBusy=false;



 document.addEventListener('studioresourcesnapshot',event=>{



  if(!event.detail?.hardware)return;



  sharedAt=Date.now();paintHardware(event.detail.hardware);



 });



 async function hardwareFallback(){



  if(!window.pywebview||document.hidden||hardwareBusy||Date.now()-sharedAt<9000)return;



  hardwareBusy=true;



  try{const h=await pywebview.api.hardware_state();if(Date.now()-sharedAt>=9000)paintHardware(h)}



  catch(error){if(Date.now()-sharedAt>=9000)showHardwareBadges([{name:'Hardware scan unavailable'}])}



  finally{hardwareBusy=false}



 }



 // The header already samples hardware. Retain a fallback if that stream is unavailable.



 setInterval(hardwareFallback,3000);



})();





