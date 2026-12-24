/* World Studio setup guidance: diagnostics and local file verification only. */
(() => {
 const e=(tag,text,cls)=>{const node=document.createElement(tag);if(text!=null)node.textContent=text;if(cls)node.className=cls;return node};
 function control(text,fn){const node=e('button',text);node.type='button';node.onclick=fn;return node}
 function href(text,url){const link=e('a',text);link.href=url;link.target='_blank';link.rel='noopener noreferrer';return link}
 function label(text,input){const node=e('label',text,'world-entry-field');node.append(input);return node}
 window.mountVGGTSetup=panel=>{
  const info=e('p','Check the documented environment location or inspect an alternate folder without registering it.','note');
  const status=e('p','No setup check run.','status'),progress=e('progress'),license=e('input'),actions=e('div',null,'actions');
  let observed=null,working=false,verification=false;
  progress.max=100;progress.hidden=true;progress.setAttribute('aria-label','VGGT checksum progress');
  status.setAttribute('role','status');license.type='checkbox';
  const choose=control('Choose existing setup folder',async()=>guard(async()=>{
   const selected=await pywebview.api.world_vggt_pick_setup();
   if(selected)show(selected);else {working=false;buttons()}
  }));
  const files=control('Check local files',()=>guard(async()=>show(await pywebview.api.world_vggt_setup_files())));
  const verify=control('Verify official checkpoint',()=>guard(async()=>{
   const state=await pywebview.api.world_vggt_verify_setup(true,license.checked);
   showJob(state);
  }));
  const stop=control('Cancel verification',()=>guard(async()=>showJob(await pywebview.api.world_vggt_setup_cancel())));
  function buttons(){
   files.disabled=choose.disabled=working;
   verify.disabled=working||!license.checked||!observed?.weight_size_matches;
   stop.hidden=!working;
  }
  license.onchange=buttons;
  async function guard(fn){
   working=true;buttons();
   try{await fn()}
   catch(error){status.textContent=String(error);working=false;buttons()}
  }
  function show(row){
   observed=row;working=false;progress.hidden=true;
   const check=row.runtime_present?'Dedicated Python file present':'Missing venv/Scripts/python.exe';
   const weights=row.weight_size_matches?'Official-size safetensors present':'Missing or wrong-size weights/model.safetensors';
   const mode=row.default_location?'Default setup folder':'Alternate folder inspected only; no registration';
   status.textContent=mode+' · '+row.folder+'. '+check+'. '+weights+
    '. Expected default: '+row.expected_folder+'. File presence does not verify inference.';
   buttons();
  }
  function showJob(row){
   if(!row.message){working=false;buttons();return}
   verification=working=!!row.running;progress.hidden=!working;
   if(working&&Number.isFinite(row.overall_percent))progress.value=row.overall_percent;
   else progress.removeAttribute('value');
   status.textContent=row.message;
   buttons();
  }
  async function refresh(){
   if(!panel.isConnected){clearInterval(timer);return}
   try{
    const row=await pywebview.api.world_vggt_setup_status();
    if(row?.task_id&&verification)showJob(row);
   }catch(error){status.textContent=String(error);working=false;buttons()}
  }
  actions.append(files,choose,verify,stop);
  panel.append(info,label('I am checking the public checkpoint for noncommercial use',license),actions,status,progress);
  buttons();
  const timer=setInterval(()=>{if(!panel.isConnected)clearInterval(timer);else if(working)void refresh()},800);
 };
 window.mountWorldWSLSetup=(card,{model,fields,check,start,message,requirements,link,withinDetails=false,primary})=>{
  const panel=card,source=e('p','','note'),status=e('p','Checking this PC...','status'),progress=e('progress');
  const distroList=e('select'),license=e('input'),found=e('select');
  const automatic=e('div',null,'actions'),manual=e('div',null,'actions');
  let validated=null,discovered=false,blocked=false,epoch=0,busy=false,choices=[],cacheHints=[];
  const auto=control('Find existing setup',async()=>{
   if(busy||blocked)return;
   const id=model.value,run=++epoch;
   busy=true;invalidate();status.textContent='Finding installed WSL 2 environments and checking model files...';
   progress.hidden=false;buttons();
   try{
    const row=await pywebview.api.world_wsl_discover(id,true);
    if(run!==epoch||model.value!==id)return;
    blocked=!!row.hardware_blocked;
    status.textContent=row.message;
    choices=row.candidates||[];cacheHints=row.cache_hints||[];
    found.replaceChildren(...choices.map((r,i)=>new Option(r.distro+' / '+r.repo.split('/').pop()+(r.runtime_files_found?'':' (Python missing)'),String(i))));
    found.hidden=choices.length<2;
    if(choices.length){applyCandidate(choices[0]);found.value='0';}
    else{discovered=false;licenseRow.hidden=true;}
   }catch(error){if(run===epoch)status.textContent=String(error)}
   finally{if(run===epoch){busy=false;progress.hidden=true;buttons()}}
  });
  const alternative=control('Try WorldGen instead',()=>{model.value='worldgen';model.dispatchEvent(new Event('change'))});
  const list=control('Check installed WSL distributions',async()=>{
   invalidate();list.disabled=true;
   try{
    const row=await pywebview.api.world_wsl_host();
    distroList.replaceChildren(new Option('Choose installed WSL 2 distribution',''));
    for(const r of row.distros.filter(r=>r.version===2))distroList.add(new Option(r.name,r.name));
    distroList.value=fields[0].value;status.textContent=row.state+'. '+row.action;
   }catch(error){status.textContent=String(error)}finally{list.disabled=false}
  });
  const paths=control('Check these manual paths',async()=>{
   if(blocked||busy)return;
   const run=++epoch,keyBefore=rawKey();busy=true;invalidate();buttons();
   progress.hidden=false;status.textContent='Checking the selected Linux paths...';
   try{
    const result=await pywebview.api.world_wsl_paths(model.value,...fields.map(f=>f.value.trim()),true);
    if(run!==epoch||keyBefore!==rawKey())return;
    status.textContent=result.checks.map(row=>row.label+': '+(row.ready?'found':'not found')).join(' · ')+'. '+result.note;
    discovered=!!result.ready;licenseRow.hidden=!discovered;license.checked=false;
   }catch(error){if(run===epoch)status.textContent=String(error)}
   finally{if(run===epoch){busy=false;progress.hidden=true;buttons()}}
  });
  function rawKey(){return JSON.stringify([model.value,...fields.map(f=>f.value.trim())])}
  function key(){return JSON.stringify([rawKey(),license.checked])}
  function invalidate(){validated=null;discovered=false;license.checked=false;licenseRow.hidden=true;check.hidden=true;check.disabled=true;start.disabled=true;}
  function canCheck(){return !blocked&&discovered&&license.checked&&validated===key()}
  function buttons(){auto.disabled=busy||blocked;paths.disabled=busy||blocked;check.hidden=!discovered;check.disabled=busy||!canCheck();alternative.hidden=!blocked||model.value==='worldgen'}
  function applyCandidate(r){
   fields[0].value=r.distro;fields[1].value=r.repo;fields[2].value=r.python;
   invalidate();discovered=!!r.runtime_files_found;licenseRow.hidden=!discovered;
   if(!discovered)status.textContent='Checkout found; isolated Python environment is missing. Use the official setup instructions.';
   else {const hints=cacheHints.find(x=>x.distro===r.distro);status.textContent='Existing setup found. '+(hints?.flux_cache_found?'FLUX cache folder detected; its files are not verified. ':'Model weights still need verification or an approved download. ')+'Review the license and verify the local runtime.';}
  }
  async function describe(){
   const id=model.value,run=++epoch;
   busy=false;blocked=false;choices=[];found.hidden=true;progress.hidden=true;invalidate();status.textContent='Checking this PC...';buttons();
   try{
    const data=await pywebview.api.world_wsl_readiness(id);
    if(run!==epoch||model.value!==id)return;
    blocked=!!data.hardware_blocked;
    link.href=data.docs;source.replaceChildren(href('Official model setup',data.docs),' · ',href('Publisher license',data.license),' · ',href('FLUX.1-dev access and license','https://huggingface.co/black-forest-labs/FLUX.1-dev'));
    requirements.textContent=data.dependencies+' '+data.baseline;
    status.textContent=data.message;
    if(blocked)message.textContent='This connector cannot generate on the reported hardware. No model download or WSL setup was started.';
    else message.textContent='Find installed setup automatically. No files or Windows settings will change.';
    buttons();
   }catch(error){if(run===epoch)status.textContent=String(error)}
  }
  license.type='checkbox';
  license.onchange=()=>{validated=license.checked&&discovered?key():null;start.disabled=true;buttons()};
  const licenseRow=label('I reviewed the publisher model and dependency terms',license);licenseRow.hidden=true;
  found.setAttribute('aria-label','Detected local installations');found.hidden=true;
  found.onchange=()=>{const r=choices[Number(found.value)];if(r)applyCandidate(r);buttons()};
  distroList.setAttribute('aria-label','Confirmed WSL 2 distribution');
  distroList.add(new Option('Check installed distributions first',''));
  distroList.onchange=()=>{if(distroList.value){fields[0].value=distroList.value;invalidate();buttons()}};
  status.setAttribute('role','status');progress.hidden=true;progress.setAttribute('aria-label','Checking local setup');
  automatic.append(auto,alternative,check);manual.append(list,distroList,paths);
  primary.append(source,status,progress,automatic,found,licenseRow);panel.append(manual);
  check.textContent='Verify setup and GPU';alternative.hidden=true;buttons();
  return {key,invalidate:()=>{++epoch;busy=false;progress.hidden=true;invalidate();buttons()},describe,canCheck};
 };

})();
