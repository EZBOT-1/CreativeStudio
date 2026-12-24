(() => {
 const e=(tag,text,cls)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n};
 window.studioProjectAssetsCard=()=>{
  const api=pywebview.api,root=e('details',null,'card home-card'),body=e('div'),status=e('p','','note');
  root.append(e('summary','Project assets'),body);
  status.setAttribute('role','status');
  let rows=[],state=null,busy=false,serial=0;
  const project=e('select'),revision=e('select'),recent=e('select'),items=e('div'),link=e('button','Link selected output'),save=e('button','Export metadata JSON');
  for(const [node,label] of [[project,'Named project'],[revision,'Asset revision'],[recent,'Recent generated output']])node.setAttribute('aria-label',label);
  for(const node of [link,save])node.type='button';
  const actions=e('div',null,'actions');actions.append(project,revision,recent,link,save);
  body.append(e('p','Link existing outputs to a named Chat project. Files stay where they are. Export includes anonymous reference metadata only, not the media, filenames, or paths.','note'),actions,status,items);
  function controls(){
   const current=state&&state.revision===state.current_revision;
   link.disabled=busy||!project.value||!recent.value||!current;
   save.disabled=busy||!project.value||!state?.revision;
   for(const button of items.querySelectorAll('button'))button.disabled=busy||!current;
  }
  function setOutputs(outputs){
   const previous=recent.value;
   rows=(Array.isArray(outputs)?outputs:[]).flatMap(row=>[row,...(row.mesh_variants||[])]).slice(0,90);
   recent.replaceChildren(new Option('Choose a recent output',''));
   for(const row of rows)recent.append(new Option(row.name+' · '+row.kind,row.url));
   if(rows.some(row=>row.url===previous))recent.value=previous;
   controls();
  }
  function render(data){
   state=data;
   revision.replaceChildren();
   if(!state?.history.length)revision.append(new Option('No saved revision',''));
   else for(const record of state.history)revision.append(new Option('Revision '+record.revision+(record.revision===state.current_revision?' (current)':''),record.revision));
   revision.value=state?.revision||'';
   items.replaceChildren();
   if(state&&!state.assets.length)items.append(e('p','No assets linked in this revision.','note'));
   if(!state){controls();return}
   for(const asset of state.assets){
    const row=e('div',null,'actions');row.append(e('span',asset.name+' · '+asset.kind+' · '+asset.status));
    if(asset.status==='changed'){
     const accept=e('button','Accept updated file');accept.type='button';accept.onclick=()=>change('refresh',asset.id);row.append(accept);
    }
    const remove=e('button','Unlink');remove.type='button';remove.title='Remove this reference, not the file';remove.onclick=()=>change('unlink',asset.id);
    row.append(remove);items.append(row);
   }
   controls();
  }
  async function read(selected=null){
   const id=project.value,request=++serial;
   if(!id){render(null);return}
   state=null;controls();
   try{
    const data=await api.project_assets_read(id,selected);
    if(request===serial&&root.isConnected){status.textContent='';render(data)}
   }catch(error){if(request===serial)status.textContent=String(error)}
  }
  async function change(action,asset){
   if(busy||!state||!asset)return;
   const projectId=project.value;busy=true;controls();
   try{
    const data=await api.project_assets_change(projectId,state.revision,action,asset);
    if(project.value===projectId){status.textContent='Saved asset revision '+data.revision+'.';render(data)}
   }catch(error){status.textContent=String(error)}finally{busy=false;controls()}
  }
  recent.onchange=controls;project.onchange=()=>{state=null;controls();void read()};revision.onchange=()=>void read(revision.value?Number(revision.value):null);
  link.onclick=()=>change('link',recent.value);
  save.onclick=async()=>{if(busy||!state)return;busy=true;controls();try{
   if(await api.project_assets_export(project.value,state.revision))status.textContent='Metadata exported without file paths or names.';
  }catch(error){status.textContent=String(error)}finally{busy=false;controls()}};
  root.ontoggle=async()=>{
   if(!root.open)return;
   const old=project.value;
   try{
    const projects=await api.project_asset_projects();
    project.replaceChildren(new Option(projects.length?'Choose a named project':'Create a named project in Chat',''));
    for(const row of projects)project.append(new Option(row.name,row.id));
    if(projects.some(row=>row.id===old))project.value=old;
    await read();
   }catch(error){status.textContent=String(error)}
  };
  controls();
  return {root,setOutputs};
 };
})();

