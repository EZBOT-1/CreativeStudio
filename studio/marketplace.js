(() => {
 const e=(tag,text,cls)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n};
 const data=[
  ['ComfyUI','Workflow engine','Connected local path','The installed shared ComfyUI bridge can inspect imports and review missing models. Custom nodes require separate setup.','GPL-3.0 repo; models and nodes have separate terms','https://github.com/Comfy-Org/ComfyUI'],
  ['Blender','3D editor','Local runtime / files','World Studio can create editable Blender projects through a supported Blender runtime. Use Blender to edit the full scene.','GPL code; assets and add-ons may have separate terms','https://www.blender.org/about/license/'],
  ['Mix Studio','Creative front end','Import-only','Inspect compatible ComfyUI workflow JSON and common media files; Mix Studio projects and private settings are not imported.','GPL-3.0 project; review workflow and model terms separately','https://github.com/BlackMixture/Mix-Studio'],
  ['Open Creative Studio','ComfyUI workflow pack','Import-only','Compatible workflow JSON can be inspected. Node, weight, licensing, and local runtime support depend on the selected graph.','Consult workflow publisher terms before redistribution','https://oc.studio/about/'],
  ['TRELLIS Studio','3D front end','Asset interchange','Use compatible GLB assets. Studio projects, presets and external API support are not implied.','Consult the repository and each weight publisher','https://github.com/yoslo59/TRELLIS-Studio'],
  ['LM Studio','Local chat runtime','Local text endpoint','Creative Studio can connect to an already running loopback OpenAI-compatible endpoint in Backends & Repositories. This page does not install or configure LM Studio.','Consult LM Studio terms and model licenses','https://lmstudio.ai/docs/developer/openai-compat'],
  ['Jan','Local chat runtime','Reference only','This page does not install, configure, or test a Jan endpoint.','Consult the repository and each model license','https://github.com/janhq/jan'],
  ['WanGP','Local media runtime','Reference only','Marketplace does not install or validate its packages, workflows, or particular GPU profiles.','Consult repository and model license terms','https://github.com/deepbeepmeep/WanGP'],
 ];
 function button(label,fn){const b=e('button',label);b.type='button';b.onclick=fn;return b}
 function links(label,url,feedback){
  return button(label,async()=>{try{await pywebview.api.chat_open_web_url(url)}catch(error){feedback.textContent=String(error);}});
 }
 window.openStudioMarketplace=(host,navigate)=>{
  const root=e('section',null,'model-library'),tabs=e('nav',null,'library-tabs studio-horizontal-tabs'),panel=e('section'),intro=e('p','Browse public model metadata, inspect workflow dependencies, and see what other apps can exchange with Creative Studio. Nothing is installed or run just by opening this tab.','note');
  tabs.setAttribute('aria-label','Marketplace views');
  const names=['Models','Workflows','Applications'],controls=names.map(name=>button(name,()=>show(name)));
  controls.forEach((button,index)=>window.studioDecorateModeTab?.(button,['models','workflow','backend'][index]));
  tabs.append(...controls);root.append(e('h1','Marketplace'),intro,tabs,panel);host.append(root);
  function show(name){
   controls.forEach((tab,i)=>{tab.classList.toggle('active',names[i]===name);tab.setAttribute('aria-pressed',String(names[i]===name))});
   panel.replaceChildren();
   if(name==='Models'){
    panel.append(button('Manage installed models',()=>navigate('models')));
    const mount=e('div');panel.append(mount);
    return window.openDiscovery({container:mount,autoSearch:false});
   }
   if(name==='Workflows'){
    panel.append(button('Open standalone Custom Workflows',()=>navigate('custom-workflows')));
    const finder=e('section',null,'card'),query=e('input'),results=e('div');query.type='search';query.placeholder='publisher/model';query.setAttribute('aria-label','Model repository for workflow search');
    const search=button('Find compatible workflows',async()=>{search.disabled=true;try{await window.reviewMarketplaceWorkflowDiscovery(results,query.value.trim())}finally{search.disabled=false}});
    query.onkeydown=event=>{if(event.key==='Enter')search.click()};
    finder.append(e('h2','Find a workflow for a model'),e('p','Search the selected model publisher for workflows. If no graph exists, a compatible local copy is offered only when its architecture and weight layout can be verified.','note'),query,search,results);panel.append(finder);
    const mount=e('div');panel.append(mount);
    return window.openCustomWorkflowImports({container:mount,explicitImport:true});
   }
   const status=e('p','','note'),filter=e('input'),select=e('select'),grid=e('div',null,'model-grid');
   status.setAttribute('role','status');
   filter.type='search';filter.placeholder='Find an application or file type';filter.setAttribute('aria-label','Filter compatibility');
   select.setAttribute('aria-label','Compatibility category');
   for(const choice of ['All compatibility',...new Set(data.map(row=>row[2]))])select.append(e('option',choice));
   function render(){
    grid.replaceChildren();
    const query=filter.value.trim().toLowerCase();
    const matches=data.filter(row=>row.join(' ').toLowerCase().includes(query)&&(select.value==='All compatibility'||row[2]===select.value));
    for(const [app,type,tag,note,license,url] of matches){
     const card=e('article',null,'card');
     card.append(e('h2',app),e('p',type+' • '+tag,'model-purpose'),e('p',note),e('p',license,'note'),links('Open publisher documentation',url,status));
     grid.append(card);
    }
    if(!matches.length)grid.append(e('p','No applications match that filter.','note'));
   }
   filter.oninput=select.onchange=render;
   panel.append(e('h2','Application compatibility'),e('p','These badges describe available integration or interchange paths, not installed status, live benchmarks, or permission to redistribute.','note'),filter,select,status,grid);render();
  }
  show('Models');
 };
})();

