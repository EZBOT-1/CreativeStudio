(() => {
 const e=(tag,text,cls)=>{const el=document.createElement(tag);if(text!=null)el.textContent=text;if(cls)el.className=cls;return el};
 const svgPaths={
  game:'M5 9h14l2 8a2 2 0 0 1-3 2l-4-4h-4l-4 4a2 2 0 0 1-3-2z M6 12h4 M8 10v4 M16 11h.01 M18 13h.01',
  character:'M12 3a4 4 0 1 0 0 8 4 4 0 0 0 0-8z M4 21v-2a8 8 0 0 1 16 0v2z',
  training:'M3 19h18 M5 16l4-5 4 2 7-8 M16 5h4v4 M6 21v-2 M12 21v-2 M18 21v-2',
  workflow:'M3 3h6v5H3z M15 3h6v5h-6z M9 16h6v5H9z M6 8v4h12V8 M12 12v4',
  custom:'M4 3h10l4 4v14H4z M14 3v5h4 M8 13h6 M11 10v6',
  market:'M3 11h18l-2-7H5z M4 11v10h16V11 M8 21v-6h8v6 M8 4l-1 7 M16 4l1 7',
  models:'M4 5h16v4H4z M4 10h16v4H4z M4 15h16v4H4z M7 7h.01 M7 12h.01 M7 17h.01 M15 7h2 M15 12h2 M15 17h2',
  backend:'M4 4h16v7H4z M4 13h16v7H4z M7 8h.01 M7 17h.01 M11 8h6 M11 17h6',
  mcp:'M8 4v5 M16 4v5 M6 9h12v3a6 6 0 0 1-6 6v3 M10 21h4',
  media:'M4 4h16v14H4z M4 8h16 M8 4v4 M16 4v4 M10 11l5 3-5 3z',
  spark:'M12 3l2.3 6.7L21 12l-6.7 2.3L12 21l-2.3-6.7L3 12l6.7-2.3z M20 3v4 M18 5h4',
  globe:'M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20z M2 12h20 M12 2c5 5 5 15 0 20 M12 2c-5 5-5 15 0 20',
  layers:'M12 3l9 5-9 5-9-5z M3 12l9 5 9-5 M3 16l9 5 9-5',
  crop:'M6 3v15h15 M3 6h15v15',
  multiview:'M3 4h8v8H3z M13 4h8v8h-8z M3 14h8v7H3z M13 14h8v7h-8z',
  clapper:'M3 8h18v13H3z M3 8l-1-4 18-2 1 4z M7 3l2 4 M13 3l2 3 M10 12l5 3-5 3z',
  timeline:'M3 4v16 M6 6h8v4H6z M10 13h11v4H10z M6 19h15',
  waveform:'M3 12h3l2-5 3 10 3-14 3 16 2-7h2',
  transcript:'M4 5h16v14H4z M7 9h10 M7 12h8 M7 15h5',
  restore:'M5 9a8 8 0 1 1 2 9 M5 9V4 M5 9h5 M12 7v5l3 2',
  download:'M12 3v12 M7 10l5 5 5-5 M4 17v4h16v-4',
  canvas:'M4 4h16v16H4z M8 8h8v8H8z M4 4l3 3 M20 20l-3-3',
  favorite:'M12 2.8l2.8 5.7 6.3.9-4.55 4.4 1.08 6.2L12 17.1l-5.63 2.96 1.08-6.2L2.9 9.4l6.3-.9z',
  home:'M3 10l9-7 9 7v10H3z M9 20v-7h6v7',image:'M3 4h18v16H3z M4 16l5-5 4 4 3-3 5 5 M16 8h.01',
  inspect:'M2 12s4-6 10-6 10 6 10 6-4 6-10 6S2 12 2 12z M12 9a3 3 0 100 6 3 3 0 000-6',print:'M5 3h14v7H5z M5 15H3v-5h18v5h-2 M6 13h12v8H6z M9 17h6',
  cube:'M12 2l9 5v10l-9 5-9-5V7z M3 7l9 5 9-5 M12 12v10',rig:'M12 5v15 M5 9l7 2 7-2 M7 21l5-7 5 7 M12 3h.01',
  voice:'M9 5a3 3 0 016 0v7a3 3 0 01-6 0z M5 11v1a7 7 0 0014 0v-1 M12 19v3 M8 22h8',
  music:'M9 18V5l12-2v13 M9 18c0 2-5 3-5 0s5-4 5 0 M21 16c0 2-5 3-5 0s5-4 5 0',
  video:'M3 5h18v14H3z M10 9l5 3-5 3z',edit:'M4 20h4L20 8l-4-4L4 16z M13 7l4 4',chat:'M3 4h18v13H8l-5 4z M7 9h10 M7 13h7',
  code:'M8 7l-5 5 5 5 M16 7l5 5-5 5 M14 4l-4 16',stack:'M12 3l9 5-9 5-9-5z M3 12l9 5 9-5 M3 16l9 5 9-5',
  'panel-close':'M3 5h18v14H3z M9 5v14 M16 9l-3 3 3 3','panel-open':'M3 5h18v14H3z M9 5v14 M13 9l3 3-3 3',
  task:'M5 4h14v17H5z M8 9h8 M8 13h8 M8 17h4',settings:'M12 3v3m0 12v3m9-9h-3M6 12H3m15.4-6.4-2.1 2.1m-8.6 8.6-2.1 2.1m0-12.8 2.1 2.1m8.6 8.6 2.1 2.1 M12 8a4 4 0 100 8 4 4 0 000-8'
 };
 function icon(name){const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg'),path=document.createElementNS(ns,'path');svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');svg.setAttribute('class','studio-icon');path.setAttribute('d',svgPaths[name]||svgPaths.stack);svg.append(path);return svg}
 const modeGlyphs={voice:'voice',music:'music','sound-effects':'waveform',transcription:'transcript',restoration:'restore','edit-audio':'waveform',generate:'spark',director:'clapper',timeline:'timeline',editing:'edit',three:'cube',multiview:'multiview',assistant:'spark','flat-cutout':'crop','layered-relief':'layers',world:'globe',canvas:'canvas',templates:'custom',imports:'download',comfy:'workflow'};
 window.studioDecorateModeTab=(button,glyph)=>{
  if(Object.hasOwn(svgPaths,glyph)&&!button.querySelector(':scope>.studio-tab-icon')){
   const node=icon(glyph);node.classList.add('studio-tab-icon');button.prepend(node);
  }
  return button;
 };
 function modeIcon(button,id){return window.studioDecorateModeTab(button,modeGlyphs[id])}
 const sidebar=document.querySelector('aside'),brand=sidebar.querySelector('.brand'),nav=e('nav',null,'studio-navigation');
 const buttons={},groups={};
 const workflowMenu=e('details',null,'studio-workflows');
 const read=(key,fallback)=>{try{return JSON.parse(localStorage[key]||'null')??fallback}catch{return fallback}};
 let favorites=new Set(read('studio-tool-favorites',[])),recents=read('studio-recent-tools',[]),current='home';
 const sections=[
  ['Workspace',[['home','Home','home']]],
  ['Create',[['image','Image Studio','image'],['voice','Voice Studio','voice'],['music','Music Studio','music'],['templates','Video Studio','video'],['editor','AI Video Editor','edit'],['media','Media Tools','media'],['assistant','Creative Assistant','spark'],['game-creation','Game Creation Studio','game'],['character','Character Studio','character']]],
  ['3D',[['three','3D Studio','cube'],['model-edit','3D Editing & Post-processing','edit'],['rigging','Rigging & Animation','rig'],['view','3D Viewer','inspect'],['printing','3D Printing','print']]],
  ['AI Tools',[['chat','Chat','chat'],['code','Coding','code'],['workflow-editor','Workflow Editor','workflow'],['custom-workflows','Custom Workflows','custom'],['training','Training Studio','training']]],
  ['Manage',[['marketplace','Marketplace','market'],['models','Manage Models','models'],['repositories','Backends & Repositories','backend'],['tasks','Downloads & Tasks','task'],['mcp','MCP','mcp']]],
  ['Preferences',[['settings','Settings','settings']]]
 ];
 const collapse=e('button',null,'sidebar-toggle'),search=e('input',null,'tool-search');
 search.type='search';search.placeholder='Find a tool';search.setAttribute('aria-label','Search tools');
 collapse.type='button';sidebar.id=sidebar.id||'creative-studio-main-sidebar';collapse.setAttribute('aria-controls',sidebar.id);
 const split=e('div',null,'studio-sidebar-resizer');
 split.setAttribute('role','separator');split.setAttribute('aria-label','Resize main sidebar');
 split.setAttribute('aria-controls',sidebar.id);split.setAttribute('aria-orientation','vertical');
 split.tabIndex=0;split.title='Drag to resize the sidebar. Double-click to reset.';
 const sidebarStorage='studio-sidebar-width';
 const sidebarBounds=()=>[154,Math.max(154,Math.min(430,window.innerWidth-570))];
 const sidebarClamp=value=>{const [min,max]=sidebarBounds();return Math.min(max,Math.max(min,Math.round(value)))};
 let remembered=Number(localStorage.getItem(sidebarStorage))||0,drag=null;
 function refreshWidth(value=remembered){
  const [min,max]=sidebarBounds();
  document.body.style.setProperty('--studio-sidebar-limit',max+'px');
  if(value>0)document.body.style.setProperty('--studio-sidebar-user-width',sidebarClamp(value)+'px');
  else document.body.style.removeProperty('--studio-sidebar-user-width');
  const defaultWidth=window.innerWidth<=1150?205:248;
  split.setAttribute('aria-valuemin',String(min));split.setAttribute('aria-valuemax',String(max));split.setAttribute('aria-valuenow',String(sidebarClamp(value||defaultWidth)));
 }
 function rememberWidth(value){
  remembered=value>0?sidebarClamp(value):0;
  try{if(remembered)localStorage.setItem(sidebarStorage,String(remembered));else localStorage.removeItem(sidebarStorage)}catch{}
  refreshWidth();
 }
 function finishDrag(save){
  if(!drag)return;
  const prev=drag;drag=null;
  document.body.classList.remove('studio-resizing-sidebar');
  if(split.hasPointerCapture(prev.id))split.releasePointerCapture(prev.id);
  if(save&&prev.moved)rememberWidth(prev.width);
  else refreshWidth();
 }
 split.onpointerdown=event=>{
  if(event.button!==0||drag||document.body.classList.contains('sidebar-compact'))return;
  event.preventDefault();
  const width=sidebar.getBoundingClientRect().width;
  drag={id:event.pointerId,x:event.clientX,initial:width,width,moved:false};
  split.setPointerCapture(event.pointerId);
  document.body.classList.add('studio-resizing-sidebar');
 };
 split.onpointermove=event=>{
  if(drag?.id!==event.pointerId)return;
  const delta=event.clientX-drag.x;
  if(Math.abs(delta)>1)drag.moved=true;
  drag.width=sidebarClamp(drag.initial+delta);
  refreshWidth(drag.width);
 };
 split.onpointerup=event=>{if(drag?.id===event.pointerId)finishDrag(true)};
 split.onpointercancel=()=>finishDrag(false);
 split.onlostpointercapture=()=>finishDrag(false);
 split.ondblclick=()=>rememberWidth(0);
 split.onkeydown=event=>{
  const width=sidebar.getBoundingClientRect().width,[min,max]=sidebarBounds(),step=event.shiftKey?6:24;
  const values={ArrowLeft:width-step,ArrowRight:width+step,Home:min,End:max,Enter:0};
  if(event.key==='Escape'&&drag){event.preventDefault();finishDrag(false)}
  if(!Object.hasOwn(values,event.key))return;
  event.preventDefault();rememberWidth(values[event.key]);
 };
 window.addEventListener('resize',()=>{if(!drag)refreshWidth()});
 document.addEventListener('keydown',event=>{if(event.key==='Escape'&&drag)finishDrag(false)},true);
 const narrowSidebar=window.matchMedia('(max-width:600px)');
 let compactPreference=localStorage.studioCompact==='true';
 function compact(value,persist=true){
  finishDrag(false);
  for(const group of Object.values(groups)){if(group.tagName==='DETAILS')group.open=value||localStorage['studio-section-'+group.firstElementChild.textContent]!=='closed'}
  document.body.classList.toggle('sidebar-compact',value);split.hidden=value;split.tabIndex=value?-1:0;
  collapse.setAttribute('aria-expanded',String(!value));
  const label=value?'Expand sidebar':'Collapse sidebar';
  collapse.setAttribute('aria-label',label);collapse.title=label;
  collapse.replaceChildren(icon(value?'panel-open':'panel-close'));
  if(persist&&!narrowSidebar.matches){compactPreference=value;localStorage.studioCompact=value}
 }
 collapse.onclick=()=>compact(!document.body.classList.contains('sidebar-compact'));
 narrowSidebar.addEventListener('change',()=>compact(narrowSidebar.matches||compactPreference,false));
 refreshWidth();compact(narrowSidebar.matches||compactPreference,false);
 const top=e('div',null,'sidebar-top');top.append(brand,collapse);
 const launcher=e('button',null,'studio-launcher');
 launcher.append(icon('stack'),e('span','Open a tool','tool-label'),e('kbd','Ctrl K'));
 launcher.title='Open a tool (Ctrl+K)';launcher.setAttribute('aria-label','Open a tool');launcher.setAttribute('aria-haspopup','dialog');
 const old=Object.fromEntries([...sidebar.querySelectorAll('.nav')].map(node=>[node.dataset.page,node]));
 sidebar.replaceChildren(top,launcher,search,nav,split);
 function title(name,subtitle){document.querySelector('#title').textContent=name;document.querySelector('#subtitle').textContent=subtitle||''}
 let favoriteAnchor=null,fromFavorite=false;
 function selected(id){current=id;for(const [key,button] of Object.entries(buttons)){button.classList.toggle('active',key===id);if(key===id){
   button.setAttribute('aria-current','page');
   if(nav.contains(button)&&favoriteAnchor!==id)button.scrollIntoView({block:'nearest',inline:'nearest'});
  }else button.removeAttribute('aria-current')}for(const favorite of nav.querySelectorAll('[data-favorite-tool]')){const active=favorite.dataset.favoriteTool===id;favorite.classList.toggle('active',active);if(active)favorite.setAttribute('aria-current','page');else favorite.removeAttribute('aria-current')}
 if(id!=='workflows')for(const button of document.querySelectorAll('[data-workflow-id][aria-current]'))button.removeAttribute('aria-current')}
 function host(id){frame.hidden=true;page.hidden=false;page.dataset.kind=id;page.scrollTop=0;page.replaceChildren();selected(id)}
 const legacy3D={three:old.three.onclick,assistant:old.assistant.onclick}, legacyImage=old.image.onclick, legacyAudio={voice:old.voice.onclick,music:old.music.onclick};
 const routes={
  home:()=>home(),
  marketplace:()=>{host('marketplace');title('Marketplace','Models, workflows, and app compatibility');return window.openStudioMarketplace(page,activate)},
  'game-creation':()=>{host('game-creation');title('Game Creation Studio','Build an editable Godot starter');return window.openGameCreationStudio(page)},
  character:()=>{host('character');title('Character Studio','Manage reusable local character profiles');return window.openCharacterStudio(page)},
  chat:()=>window.openChat(),
  training:()=>{host('training');title('Training Studio','Prepare datasets for local training');return window.openTrainingStudio(page)},
  media:()=>{host('media');title('Media Tools','Process images, video, and recordings locally');return window.openMediaTools(page)},
  printing:()=>window.openPixelStudio('printing'),
  'model-edit':()=>{host('model-edit');return window.openModelEditor()},
  code:()=>window.openProjectFix(),
  'workflow-editor':()=>{const requested=window.studioNextImportedWorkflow;window.studioNextImportedWorkflow=null;return window.openWorkflowEditor(requested)},
  'custom-workflows':()=>window.openCustomWorkflowImports(),
  models:()=>{const category={image:'Images',three:'3D',multiview:'3D',assistant:'3D',rigging:'Rigging',voice:'TTS',music:'Music',templates:'Video',chat:'LLMs',code:'Coding'}[current];title('Manage Models','Choose and install local models');return showModels(current==='three'&&localStorage.studio3DMode==='world'?'World Models':category)},
  assistant:()=>legacy3D.assistant.call(old.assistant),
  three:()=>open3D(localStorage.studio3DMode||'three'),
  image:()=>openImageStudio(localStorage.studioImageMode||'generate'),
  templates:()=>openVideoStudio(localStorage.studioVideoMode||'generate'),
  voice:()=>openAudioStudio('voice'),
  music:()=>openAudioStudio('music'),
  repositories:()=>repositories(),
  tasks:()=>{host('tasks');title('Downloads & Tasks','Monitor local work');page.append(e('h1','Downloads & Tasks'));const slot=e('div',null,'task-page card');page.append(slot);window.mountStudioTasks?.(slot)},
  mcp:()=>{host('mcp');title('MCP','Jobs from connected AI assistants');page.append(e('h1','MCP activity'));const slot=e('section',null,'task-page card');page.append(slot);window.mountStudioMcp(slot);window.mountStudioMcpLocal?.(page)}
 };
 window.studioOpenWorldModel=id=>{window.studioRequestedWorldModel=id;localStorage.studio3DMode='world';return activate('three')};
 window.studioOpenVGGTSetup=()=>{window.studioShowVGGTSetup=true;localStorage.studio3DMode='world';return activate('three')};
 function openWorldStudio(){
  host('three'); title('World Studio','Build, generate, or explore 3D environments');
  const intro=e('section',null,'card world-entry-card world-start');
  intro.append(e('h1','World Studio'),e('p','Pick what you want to do. An editable map is the simplest place to start.','note'));
  const chooser=e('nav',null,'world-start-choices');chooser.setAttribute('aria-label','World Studio starting modes');
  const entries=[
   ['build','Build an editable map','Uses Blender, no model weights','Create a city, landscape, interior or fantasy map.'],
   ['ai','Generate with AI','Model and runtime setup needed','Choose an AI model and verify its requirements.'],
   ['explore','Explore or edit an existing world','Open the World Editor','Inspect a generated world or import a self-contained mesh.']
  ];
  const panes=Object.fromEntries(entries.map(([key])=>[key,e('section',null,'world-start-pane')]));
  const choices=new Map();
  function selectMode(key){
   for(const [name,pane] of Object.entries(panes)){
    pane.hidden=name!==key;choices.get(name).setAttribute('aria-pressed',String(name===key));
   }
  }
  for(const [key,name,tag,description] of entries){
   const button=e('button',null,'world-start-choice'),badge=e('span',tag,'world-start-badge');
   button.type='button';button.setAttribute('aria-label',name);button.append(e('strong',name),badge,e('span',description,'note'));
   panes[key].id='world-start-'+key;button.setAttribute('aria-controls',panes[key].id);
   choices.set(key,button);chooser.append(button);button.onclick=()=>selectMode(key);
  }
  const links=e('div',null,'world-start-links'),modelsButton=e('button','Browse World Models'),importer=e('button','Import a compatible workflow');
  modelsButton.type=importer.type='button';modelsButton.onclick=()=>activate('models');importer.onclick=()=>activate('custom-workflows');
  links.append(modelsButton,importer);intro.append(chooser,links);
  page.append(intro,...Object.values(panes));
  selectMode(window.studioRequestedWorldModel||window.studioShowVGGTSetup?'ai':'build');
  const flash=e('details',null,'card world-entry-card');
  flash.hidden=true;
  flash.append(e('summary','FlashWorld · low-memory research reference'));
  const research=e('details',null,'card world-entry-card');research.append(e('summary','Research models and compatibility notes'),flash);
  void (async()=>{
   try{
    const info=(await pywebview.api.world_studio_models()).find(row=>row.id==='flashworld'&&row.status==='reference'&&!row.connector);
    if(!info||!flash.isConnected)return;
    const refs=e('div',null,'actions');
    for(const [name,address] of [['Publisher benchmark','https://github.com/imlixinyang/FlashWorld#local-web-interface'],
                                  ['Official checkpoint and license','https://huggingface.co/imlixinyang/FlashWorld/tree/main']]){
     const a=e('a',name);a.href=address;a.target='_blank';a.rel='noopener noreferrer';refs.append(a);
    }
    flash.append(e('p',info.requirements,'note'),e('p',info.compatibility,'note'),
                 e('p',info.weights,'note'),e('p','Output: '+info.outputs.join('; ')+'.','note'),refs);
    flash.hidden=false;
   }catch{}
  })();
  const light=e('details',null,'card world-entry-card');
  light.append(e('summary','16 GB world model options'));
  const lowModels=e('div');
  const chooseWorldGen=e('button','Open WorldGen setup');chooseWorldGen.type='button';
  chooseWorldGen.onclick=()=>{
   if(!Array.from(model.options).some(option=>option.value==='worldgen'))return;
   model.value='worldgen';model.dispatchEvent(new Event('change'));model.focus();
  };
  const viewSplat=e('button','Open 3D Viewer for an existing splat');viewSplat.type='button';
  viewSplat.onclick=()=>activate('view');
  light.append(e('p','Try the existing guided WorldGen path for a mesh, or use Blender procedural generation if you want an editable scene without AI weights. Hardware figures below come from the publishers, not this PC.','note'),
               chooseWorldGen,lowModels,viewSplat,
               e('p','The Viewer accepts supported binary Gaussian PLY files up to 100 MB. A splat is not a game-ready mesh.','note'));
  research.append(light);
  void (async()=>{
   try{
    const rows=await pywebview.api.world_studio_models();
    if(!light.isConnected)return;
    for(const id of ['matrix-3d','luciddreamer']){
     const row=rows.find(item=>item.id===id&&item.status==='reference'&&!item.connector);
     if(!row)continue;
     const details=e('details'),source=e('a','Official setup and model details');
     source.href=id==='matrix-3d'?'https://github.com/SkyworkAI/Matrix-3D':'https://github.com/luciddreamer-cvlab/LucidDreamer';
     source.target='_blank';source.rel='noopener noreferrer';
     details.append(e('summary',row.name+' · reference only'),e('p',row.requirements,'note'),
                    e('p',row.compatibility,'note'),e('p',row.weights,'note'),source);lowModels.append(details);
    }
   }catch{}
  })();
  const vggt=e('details',null,'card world-entry-card');
  vggt.append(e('summary','VGGT-1B · Native local reconstruction (experimental)'),
    e('p','The offline adapter outputs a colored PLY point cloud, not an editable mesh. The public weights are noncommercial; the commercial checkpoint requires separate publisher access. No model is bundled or downloaded here.','note'));
  for(const [label,href] of [
   ['Official VGGT repository','https://github.com/facebookresearch/vggt'],
   ['Public noncommercial checkpoint','https://huggingface.co/facebook/VGGT-1B'],
   ['Commercial access and terms','https://huggingface.co/facebook/VGGT-1B-Commercial']
  ]){const link=e('a',label);link.href=href;link.target='_blank';link.rel='noopener noreferrer';vggt.append(link,' ')}
  window.mountVGGTSetup(vggt);
  research.append(vggt);
  if(window.studioShowVGGTSetup){
   window.studioShowVGGTSetup=false;research.open=true;vggt.open=true;queueMicrotask(()=>vggt.scrollIntoView({block:'nearest'}));
  }
  const mapCard=e('section',null,'card world-entry-card'),mapStatus=e('p','Checking local Blender availability.','note');
  mapCard.append(e('h2','Procedural map builder'),e('p','Build an editable GLB and Blender scene locally without model weights. This is procedural, not prompt-to-world AI.'),mapStatus);
  function labeled(parent,name,node){const label=e('label',name,'world-entry-field');label.append(node);parent.append(label);return node}
  const theme=labeled(mapCard,'Map theme',e('select')),quality=labeled(mapCard,'Map quality',e('select'));
  const mapOptions=e('details',null,'world-map-options');mapOptions.append(e('summary','Map size and random seed'));
  const size=labeled(mapOptions,'Map size in meters',e('input')),seed=labeled(mapOptions,'Random seed',e('input'));mapCard.append(mapOptions);
  mapStatus.setAttribute('role','status');
  size.type=seed.type='number';size.value='64';seed.value='42';size.step=seed.step='1';
  const make=e('button','Build editable map'),repair=e('button','Install / Repair Blender runtime');
  make.disabled=true;repair.hidden=true;
  repair.onclick=()=>{if(typeof window.reviewEngine==='function')window.reviewEngine('manual');else activate('models')};
  mapCard.append(make,repair);panes.build.append(mapCard);
  make.onclick=async()=>{
   make.disabled=true;
   try{
    const route=await pywebview.api.world_auto_route('procedural','editable-mesh',quality.value);
    if(route.selected?.model!=='procedural')throw Error(Object.values(route.rejected||{}).join(' ')||'No verified local workflow matches this request.');
    await pywebview.api.world_procedural_start(theme.value,Number(size.value),Number(seed.value),route.selected.profile.quality);
    queue.open=true;mapStatus.textContent='Local map build started. Watch progress under Local jobs and outputs.';await refresh();
   }catch(err){mapStatus.textContent=String(err)}finally{make.disabled=false}
  };
  async function loadMapCapabilities(){
   try{
    const cap=await pywebview.api.world_procedural_capabilities();
    for(const name of cap.themes)theme.add(new Option(name,name));
    for(const name of cap.qualities)quality.add(new Option(name,name));
    quality.value='balanced';
    [size.min,size.max]=cap.size_range;
    make.disabled=!cap.available;repair.hidden=cap.available;
    mapStatus.textContent=cap.available?'Blender runtime found. Uses no cloud or credits.':'Install Blender to build or optimize editable meshes.';
    choices.get('build').querySelector('.world-start-badge').textContent=cap.available?'Ready · no AI weights':'Blender setup needed';
   }catch(err){mapStatus.textContent='Blender check unavailable: '+String(err);repair.hidden=false}
  }
  void loadMapCapabilities();
  const card=e('section',null,'card world-entry-card world-ai-card'),message=e('p','Setup needed. A local runtime check does not install models or guarantee they fit.','note');
  message.setAttribute('role','status');
  const wsl=e('a','Install WSL (Microsoft instructions)'); wsl.href='https://learn.microsoft.com/windows/wsl/install'; wsl.target='_blank'; wsl.rel='noopener noreferrer';
  const model=e('select'),modelLabel=e('label','World model','world-entry-field'); modelLabel.append(model);
  for(const [id,name] of [['worldgen','WorldGen (low VRAM, PLY mesh)'],['hunyuan','HunyuanWorld 1.0']]){
   const option=e('option',name);option.value=id;model.append(option);
  }
  const requirements=e('p','','note');
  const link=e('a','Official model setup and requirements'); link.href='https://github.com/Tencent-Hunyuan/HunyuanWorld-1.0';link.target='_blank';link.rel='noopener noreferrer';
  const advanced=e('details',null,'world-advanced-setup');advanced.append(e('summary','Advanced setup options'));
  const fields=['WSL distribution','World model repository path','Linux environment Python path'].map((n,i)=>{
   const label=e('label',n,'world-entry-field'),field=e('input');field.placeholder=['Ubuntu','/home/me/HunyuanWorld-1.0','/home/me/env/bin/python'][i];label.append(field);advanced.append(label);return field;
  });
  const check=e('button','Check WSL runtime'),start=e('button','Generate world'),prompt=e('textarea'),jobs=e('div');
  const scene=e('section',null,'card world-entry-card'),viewSlot=e('div'),openEditor=e('button','Open world editor');
  let dispose=null,jobSignature='';
  function showEditor(url){
   if(typeof window.mountStudioWorldEditor!=='function'){message.textContent='World editor unavailable. Verify the app installation.';return;}
   if(dispose)dispose();
   viewSlot.replaceChildren();
   try{dispose=window.mountStudioWorldEditor(viewSlot,{url})}
   catch(err){viewSlot.append(e('p',String(err),'note'))}
  }
  openEditor.onclick=()=>{if(!dispose)showEditor()};
  const splat=e('button','Open 3D Viewer for a splat');splat.type='button';splat.onclick=()=>activate('view');
  scene.append(e('h2','World viewport'),e('p','Open a generated asset or import a self-contained mesh. Fly mode is for inspection, not a playable map test.','note'),openEditor,splat,viewSlot);
  prompt.placeholder='Describe an outdoor world';prompt.setAttribute('aria-label','World prompt');start.disabled=true;
  const formatNote=e('p','','note');
  const autoSetup=e('section',null,'world-auto-setup');
  card.append(e('h2','Local AI world generation'),modelLabel,formatNote,message,autoSetup,advanced);
  advanced.append(wsl,' ',link,requirements);
  const guided=window.mountWorldWSLSetup(advanced,{model,fields,check,start,message,requirements,link,withinDetails:true,primary:autoSetup});
  function describe(){
   formatNote.textContent=model.value==='worldgen'?'Output: editable PLY mesh in this connector. Publisher low-VRAM example: about 10 GB; this PC is not benchmarked.':'Output: layered scene assets. This connector requires at least 23.5 GiB of reported CUDA memory.';
   fields[1].placeholder=model.value==='worldgen'?'/home/me/WorldGen':'/home/me/HunyuanWorld-1.0';
   void guided.describe();
  }
  model.onchange=describe;

  const promptBox=e('div',null,'world-prompt-box');prompt.required=true;prompt.rows=4;labeled(promptBox,'World prompt (required)',prompt);card.append(promptBox,start);panes.ai.append(card,research);panes.explore.append(scene);
  const queue=e('details',null,'card world-entry-card world-job-panel');queue.append(e('summary','Local jobs and outputs'),jobs);page.append(queue);
  async function refresh(first=false){
   try{
    const state=await pywebview.api.world_studio_status();
    if(first){ const requested=window.studioRequestedWorldModel; window.studioRequestedWorldModel=null; model.value=requested||state.config.model||'worldgen'; if(!requested||requested===state.config.model)['distro','repo','python'].forEach((k,i)=>{fields[i].value=state.config[k]||''}); describe(); }
    const signature=JSON.stringify(state.jobs);
    if(signature!==jobSignature){
     jobSignature=signature;
     jobs.replaceChildren(...state.jobs.map(j=>{
      const row=e('section',null,'card world-entry-card');
      const folderLabel=e('p',j.folder,'note');folderLabel.style.overflowWrap='anywhere';
      row.append(e('strong',[j.model==='game-export'?'Game-engine prep':j.model,j.state].filter(Boolean).join(' | ')),folderLabel);
      if(j.error)row.append(e('p',j.error,'status'));
      if(j.model==='game-export'&&j.state==='Complete'&&j.metadata?.visual_lod&&j.metadata?.collision){
       const m=j.metadata;row.style.background='var(--panel)';
       row.append(e('h3','Game-engine export prep'),
        e('p','Visual triangles: '+m.visual_original.triangles+' â†’ '+m.visual_lod.triangles+
          ' · Collision proxies: '+m.collision.objects+' ('+m.collision.convex_hulls+' convex, '+m.collision.axis_aligned_boxes+' bounds).','note'),
        e('p','Assign the LOD and collision assets in your engine. Check pathways and doorways: these proxies can close openings.','note'));
      }
      if(j.state==='Complete'&&j.metadata?.theme==='landscape'&&
         ['procedural','landscape-expansion'].includes(j.model)&&(j.outputs||[]).includes('world.blend')){
       const count=j.metadata.regions?.length||1,controls=e('details');
       controls.append(e('summary','Expand procedural landscape ('+count+' / 8 regions)'),
        e('p','Adds adjacent terrain in a new editable project. The original stays unchanged. Does not extend roads or imported meshes.','note'));
       if(count<8){
        const direction=e('select'),add=e('button','Build adjacent region');
        direction.setAttribute('aria-label','Expansion direction');
        for(const side of ['east','west','north','south'])direction.add(new Option(side[0].toUpperCase()+side.slice(1),side));
        add.type='button';
        add.onclick=async()=>{
         add.disabled=true;
         try{await pywebview.api.world_expand_landscape(j.id,direction.value);message.textContent='Building a landscape copy.';await refresh()}
         catch(err){message.textContent=String(err)}finally{add.disabled=false}
        };
        controls.append(direction,add);
       }
       row.append(controls);
      }
      for(const path of j.outputs||[]){
       if(/\.(glb|gltf|ply)$/i.test(path)){
        const inspect=e('button','Inspect '+path);
        inspect.onclick=async()=>{try{selectMode('explore');showEditor(await pywebview.api.world_studio_output_url(j.id,path))}catch(err){message.textContent=String(err)}};
        row.append(inspect);
       }
       if(/\.(glb|gltf|ply|obj|stl|blend|spz|splat)$/i.test(path)||j.model==='game-export'&&path==='export-manifest.json'){
        const save=e('button','Save '+path);
        save.onclick=async()=>{try{
         const link=e('a');link.href=await pywebview.api.world_studio_output_url(j.id,path);
         link.download=path.split(/[\\/]/).pop();document.body.append(link);link.click();link.remove();
        }catch(err){message.textContent=String(err)}};
        row.append(save);
       }
       if(j.model!=='game-export'&&/\.(glb|gltf|ply|obj|stl)$/i.test(path)){
        const controls=e('details'),ratio=e('input'),clean=e('input'),opt=e('button','Export optimized copy');
        controls.append(e('summary','Prepare mesh: '+path));
        ratio.type='number';ratio.min='.05';ratio.max='1';ratio.step='.05';ratio.value='1';
        clean.type='checkbox';clean.setAttribute('role','switch');
        labeled(controls,'Keep triangle fraction (1 = unchanged)',ratio);labeled(controls,'Clean duplicate / degenerate geometry',clean);
        opt.onclick=async()=>{opt.disabled=true;try{await pywebview.api.world_mesh_process(j.id,path,clean.checked,Number(ratio.value));await refresh()}catch(err){message.textContent=String(err)}finally{opt.disabled=false}};
        controls.append(opt);row.append(controls);
        if(/\.glb$/i.test(path)){
         const prep=e('details'),quality=e('input'),queue=e('button','Build game-engine prep copies');
         prep.append(e('summary','Game-engine export prep'),e('p','Create an untouched visual GLB copy, a reduced visual LOD, separate convex collision proxies, and a Blender project plus manifest. These are not game-ready collision or LOD settings.', 'note'));
         quality.type='number';quality.min='.10';quality.max='.85';quality.step='.05';quality.value='.45';
         labeled(prep,'Target visual LOD fraction',quality);
         queue.onclick=async()=>{
          if(!quality.reportValidity()||!quality.value)return;
          queue.disabled=true;try{
           await pywebview.api.world_game_prep(j.id,path,Number(quality.value));
           message.textContent='Started Blender game-engine prep. No source files are changed.';
           await refresh();
          }catch(err){message.textContent=String(err)}finally{queue.disabled=false}
         };
         prep.append(queue);row.append(prep);
        }
       }
      }
      return row;
     }));
    }
   }catch(err){if(first)message.textContent=String(err)}
  }
  const timer=setInterval(()=>{if(!card.isConnected)clearInterval(timer);else void refresh()},2000);
  void refresh(true);
  fields.forEach(f=>f.oninput=()=>{guided.invalidate()});
  let runtimeTicket=null;
  check.onclick=async()=>{
   if(!guided.canCheck())return;
   if(!confirm('Run the selected installed Linux Python for the local runtime check? This executes code in the model environment.'))return;
   const ticket=guided.key();
   check.disabled=true;start.disabled=true;runtimeTicket=null;message.textContent='Checking WSL and CUDA...';
   try{
    const d=await pywebview.api.world_studio_check(...fields.map(f=>f.value.trim()),model.value,true);
    if(ticket!==guided.key()||!guided.canCheck())return;
    message.textContent=d.gpu+' ('+d.vram+' GB VRAM). '+(d.eligible?'Architecture and minimum memory checks passed. Model fit and weights are not verified.':!d.arch_supported?'The PyTorch wheel does not support this CUDA architecture.':'Below the selected minimum memory threshold; generation will not start.');
    runtimeTicket=d.eligible?ticket:null;start.disabled=!runtimeTicket;
   }catch(err){if(ticket===guided.key())message.textContent=String(err)}
   finally{check.disabled=!guided.canCheck()}
  };
  start.onclick=async()=>{if(!guided.canCheck()||runtimeTicket!==guided.key())return;if(!prompt.value.trim()){message.textContent='Enter a world prompt before generating.';prompt.focus();return}if(!confirm('Run the selected world model? Its official runtime may download large weights and use your GPU. Check its upstream license requirements first.'))return;
   start.disabled=true;
   try{await pywebview.api.world_studio_start(prompt.value,true,model.value);queue.open=true;await refresh()}catch(err){message.textContent=String(err)}
   finally{start.disabled=!guided.canCheck()||runtimeTicket!==guided.key()}
  };

 }
 const voiceModes=['tts','clone','design','changer','dialogue','audiobook','dubbing','library'];
 function mountUnifiedVoiceNav(active){
  const nav=e('nav',null,'library-tabs studio-horizontal-tabs voice-mode-tabs unified-voice-tabs');
  nav.setAttribute('aria-label','Voice Studio modes');const tabs={};
  const entries=[['legacy','Text to Speech','voice'],['clone','Voice Cloning','character'],['design','Voice Design','spark'],['changer','Voice Changer','waveform'],['dialogue','Multi-Speaker Dialogue','chat'],['audiobook','Audiobook Generator','transcript'],['dubbing','Dubbing','video'],['library','Voice Library','models'],['transcription','Transcription','transcript'],['tts','Advanced TTS','voice']];
  function selectMode(id){for(const [key,tab] of Object.entries(tabs)){tab.classList.toggle('active',key===id);tab.setAttribute('aria-pressed',String(key===id))}}
  for(const [id,label,glyph] of entries){const tab=e('button',label);tab.type='button';window.studioDecorateModeTab?.(tab,glyph);tabs[id]=tab;tab.onclick=()=>{if(tab.getAttribute('aria-pressed')==='true')return;if(id==='legacy')openAudioStudio('voice');else if(id==='transcription')openAudioStudio('transcription');else openVoiceStudio(id);};nav.append(tab)}
  selectMode(active);page.prepend(nav);return selectMode;
 }
 function openVoiceStudio(mode=null){
  host('voice');title('Voice Studio','Local speech, voice cloning and audio production');
  if(typeof window.mountStudioVoice!=='function')return openAudioStudio('voice');
  const selectMode=mountUnifiedVoiceNav(mode||'tts');
  return window.mountStudioVoice(page,{embedded:true,onModeChange:selectMode,legacy:()=>openAudioStudio('voice'),audio:mode=>openAudioStudio(mode),models:()=>activate('models')},mode||'tts');
 }
 window.studioOpenVoiceMode=openVoiceStudio;
 function openAudioStudio(mode){
  if(!['voice','music','sound-effects','transcription','restoration','edit-audio','enhancement'].includes(mode))mode='voice';
  const musicTools=['music','sound-effects','restoration','edit-audio','enhancement'],isMusic=musicTools.includes(mode);
  if(legacyAudio[mode])legacyAudio[mode].call(old[mode]);
  else {
   host(isMusic?'music':'voice');
   if(mode==='enhancement'){title('Audio Enhancement','Edit and enhance local audio');window.mountStudioAudioEnhancement(page)}
   if(mode==='sound-effects'){title('Sound Effects','Generate short audio clips with a local model');window.mountSoundEffects(page)}
   if(mode==='edit-audio'){title('Audio Editing','Trim and adjust an audio file');window.mountStudioAudioEdit(page)}
   if(mode==='transcription'){title('Audio Transcription','Transcribe audio or video locally');window.mountStudioAudioMedia(page,'faster-whisper-turbo')}
   if(mode==='restoration'){title('Audio Restoration','Separate dry audio and reverberation');window.mountStudioAudioMedia(page,'bs-roformer-dereverb')}
  }
  selected(isMusic?'music':'voice');
  if(!isMusic){if(mode==='voice')title('Voice Studio','Local speech, voice cloning and audio production');mountUnifiedVoiceNav(mode==='voice'?'legacy':mode);return}
  const nav=e('nav',null,'library-tabs studio-horizontal-tabs');
  nav.setAttribute('aria-label',isMusic?'Music Studio modes':'Audio Studio modes');
  for(const [id,name] of [['voice','Voice'],['music','Music'],['sound-effects','Sound Effects'],['transcription','Transcription'],['restoration','Restoration'],['edit-audio','Audio Editing'],['enhancement','Audio Enhancement']]){
   if(isMusic!==musicTools.includes(id))continue;
   const button=modeIcon(e('button',name,id===mode?'active':null),id);button.type='button';
   button.setAttribute('aria-pressed',String(id===mode));
   button.onclick=()=>{if(id!==mode){openAudioStudio(id);page.querySelector('[aria-label="'+(isMusic?'Music Studio modes':'Audio Studio modes')+'"] [aria-pressed=true]')?.focus()}};
   nav.append(button);
  }
  page.prepend(nav);
 }
 window.studioOpenTimelineProject=id=>openVideoStudio('timeline',id);
 window.studioOpenDirectorPrompt=prompt=>openVideoStudio('generate',prompt);
 function openVideoStudio(mode,value){
  mode=['timeline','director'].includes(mode)?mode:'generate';
  localStorage.studioVideoMode=mode;
  let work;
  if(mode==='generate')work=window.openTemplateStudio(undefined,undefined,value);
  else if(mode==='director'){
   host('templates');title('Video Studio','Develop the script, storyboard and shot list');
   work=window.mountDirectorStudio(page);
  }
  else{
   host('templates');title('Video Studio','Edit and export a local timeline');
   work=window.mountStudioTimeline(page,value);
  }
  selected('templates');
  const nav=e('nav',null,'library-tabs studio-horizontal-tabs');
  nav.setAttribute('aria-label','Video Studio modes');
  for(const [id,name] of [['generate','Generate'],['director','Director Studio'],['timeline','Timeline Editor']]){
   const button=modeIcon(e('button',name,id===mode?'active':null),id);button.type='button';
   button.setAttribute('aria-pressed',String(mode===id));
   button.onclick=()=>{if(id!==mode){
    if(page.querySelector('.studio-timeline[data-unsaved=true],.studio-director[data-unsaved=true]')
       &&!window.confirm('Leave this project without saving your changes?'))return;
    void openVideoStudio(id);page.querySelector('[aria-label="Video Studio modes"] [aria-pressed=true]')?.focus()
   }};
   nav.append(button);
  }
  const editor=modeIcon(e('button','Single-clip AI Editor'),'editing');editor.type='button';editor.onclick=()=>{
   if(page.querySelector('.studio-timeline[data-unsaved=true],.studio-director[data-unsaved=true]')
       &&!window.confirm('Leave this project without saving your changes?'))return;
   activate('editor');
  };nav.append(editor);
  page.prepend(nav);
  return work;
 }
 window.studioOpenImageEditingReference=reference=>openImageStudio('editing',reference);
 function openImageStudio(mode,reference=null){
  if(!['generate','editing','upscale','background','brush'].includes(mode))mode='generate';
  localStorage.studioImageMode=mode;
  if(mode==='generate')legacyImage.call(old.image);
  else {host('image'); const labels={editing:['Image Editing','Describe or resize an image'],upscale:['Image Upscaling','Enlarge images using local models'],background:['Background Remover','Isolate foregrounds using local tools'],brush:['Brush','Paint a selection or markup and edit the chosen area']};title(...labels[mode]);window.mountStudioImageEditing(page,reference,mode);}
  selected('image');
  const nav=e('nav',null,'library-tabs studio-horizontal-tabs');
  nav.setAttribute('aria-label','Image Studio modes');
  for(const [id,name] of [['generate','Generate'],['editing','Image Editing'],['upscale','Upscaling'],['background','Background Remover'],['brush','Brush']]){
   const button=modeIcon(e('button',name,id===mode?'active':null),id);button.type='button';
   button.setAttribute('aria-pressed',String(id===mode));
   button.onclick=()=>{if(id!==mode){openImageStudio(id);page.querySelector('[aria-label="Image Studio modes"] [aria-pressed=true]')?.focus()}};
   nav.append(button);
  }
  page.prepend(nav);
 }
 async function open3D(mode){
  if(!['three','multiview','assistant','flat-cutout','layered-relief','world'].includes(mode))mode='three';
  localStorage.studio3DMode=mode;
  if(['flat-cutout','layered-relief'].includes(mode)){frame.hidden=true;page.hidden=false}
  const result=mode==='world'?openWorldStudio():mode==='layered-relief'?window.openFlatCutout('relief'):mode==='flat-cutout'?window.openFlatCutout():mode==='multiview'?legacy3D.three.call(old.three,{multiview:true}):legacy3D[mode].call(old[mode]);
  selected('three');
  const label=e('nav',null,'library-tabs studio-horizontal-tabs');
  label.setAttribute('aria-label','3D Studio modes');
  for(const [id,name] of [['three','Image to 3D'],['multiview','Multiview'],['assistant','Creative Assistant'],['flat-cutout','Flat 3D Cutout'],['layered-relief','Layered Color Print'],['world','World Studio']]){
   const tab=modeIcon(e('button',name,id===mode?'active':null),id);tab.type='button';
   tab.setAttribute('aria-pressed',String(id===mode));tab.onclick=()=>{if(id!==mode){
    void open3D(id);
    page.querySelector('[aria-label="3D Studio modes"] [aria-pressed=true]')?.focus();
   }};
   label.append(tab);
  }
  page.prepend(label);
  await result;
  if(label.isConnected)selected('three');
 }
 function activate(id){if(id==='voice-enhancement'||id==='audio-enhancement')return openAudioStudio('enhancement');if(id==='multiview')return open3D(id);if(typeof id==='string'&&id.startsWith('voice-')&&voiceModes.includes(id.slice(6)))return openVoiceStudio(id.slice(6));return buttons[id]?.click()}
 function openLauncher(){
  if(document.querySelector('dialog[open]'))return;
  const dialog=e('dialog',null,'studio-dialog studio-launch-dialog'),heading=e('h2','Open a tool'),
        filter=e('input'),results=e('div',null,'studio-launch-results'),close=e('button','Close');
  dialog.setAttribute('aria-label','Open a tool');filter.type='search';filter.placeholder='Search all tools';filter.setAttribute('aria-label',filter.placeholder);
  close.onclick=()=>dialog.close();
  const entries=sections.flatMap(([,items])=>items);
  function render(){
   const query=filter.value.trim().toLowerCase();
   results.replaceChildren();
   for(const [id,label,glyph] of entries){
    if(!label.toLowerCase().includes(query))continue;
    const row=e('button',null,'studio-launch-result');row.append(icon(glyph),e('span',label));
    row.onclick=()=>{dialog.close();activate(id)};results.append(row);
   }
   if(!results.childElementCount)results.append(e('p','No tools match that search.'));
  }
  filter.oninput=render;
  filter.onkeydown=event=>{if(event.key==='Enter'){event.preventDefault();results.querySelector('button')?.click()}};
  dialog.onclose=()=>dialog.remove();dialog.append(heading,filter,results,close);document.body.append(dialog);render();dialog.showModal();filter.focus();
 }
 launcher.onclick=openLauncher;
 document.addEventListener('keydown',event=>{
  if(event.key==='F11'&&!event.ctrlKey&&!event.metaKey&&!event.altKey&&!event.shiftKey){
   const api=window.pywebview?.api;
   if(typeof api?.toggle_fullscreen==='function'){
    event.preventDefault();
    if(!event.repeat)void api.toggle_fullscreen();
   }
   return;
  }
  if((event.ctrlKey||event.metaKey)&&!event.altKey&&event.key.toLowerCase()==='k'){event.preventDefault();openLauncher()}
 });
 const favoriteGroup=e('details',null,'tool-group'),favoriteList=e('div'),favoriteWorkflows=e('div',null,'workflow-favorites');
 favoriteGroup.open=localStorage.studioFavoritesOpen!=='false';
 favoriteGroup.ontoggle=()=>localStorage.studioFavoritesOpen=String(favoriteGroup.open);
 favoriteGroup.append(e('summary','Favorites','section-label'),favoriteList,favoriteWorkflows);
 function renderFavorites(){
  favoriteList.replaceChildren();
  for(const id of favorites){
   const original=buttons[id];if(!original)continue;
   const button=e('button',null,'nav');
   button.append(...Array.from(original.children,child=>child.cloneNode(true)));
   button.dataset.favoriteTool=id;button.classList.toggle('active',current===id);if(current===id)button.setAttribute('aria-current','page');
   button.onclick=()=>{fromFavorite=true;try{original.click()}finally{fromFavorite=false}};favoriteList.append(button);
  }
  if(!favoriteList.children.length)favoriteList.append(e('p','Star a tool to pin it here.','note'));
 }
 for(const [group,items] of sections){
  const fixed=['Workspace','Preferences'].includes(group);
  const list=e(fixed?'div':'details',null,'tool-group'+(group==='Preferences'?' pinned-settings':''));
  const heading=e(fixed?'div':'summary',group,'section-label');
  if(!fixed){list.open=localStorage['studio-section-'+group]!=='closed';list.ontoggle=()=>{if(!search.value&&!document.body.classList.contains('sidebar-compact')) localStorage['studio-section-'+group]=list.open?'open':'closed'}}
  if(group!=='Preferences')list.append(heading);nav.append(list);if(group==='Workspace')nav.append(favoriteGroup);groups[group]=list;
  const orderKey='studio-sidebar-order-'+group;
  const ordered=window.studioSidebarOrder(orderKey,items.map(item=>item[0]));
  const rows=[];
  for(const [id,label,glyph] of ordered.map(id=>items.find(item=>item[0]===id))){
   const node=old[id]||e('button'),route=routes[id]||node.onclick;node.type='button';node.className='nav';node.dataset.page=id;node.dataset.label=label;node.title=label;node.replaceChildren(icon(glyph),e('span',label,'tool-label'));buttons[id]=node;
   node.onclick=async event=>{
    favoriteAnchor=fromFavorite?id:null;
    if(id!=='home'){recents=[id,...recents.filter(item=>item!==id)].slice(0,8);localStorage['studio-recent-tools']=JSON.stringify(recents)}
    try{const result=route?.call(node,event);selected(id);await result;if(current===id)selected(id)}
    catch(error){if(current!==id)return;page.append(e('p',String(error),'status'))}
   };
   const row=e('div',null,'tool-row'),favorite=e('button',null,'tool-favorite');
   favorite.type='button';favorite.append(icon('favorite'));favorite.title='Favorite '+label;favorite.setAttribute('aria-label',favorite.title);
   favorite.setAttribute('aria-pressed',String(favorites.has(id)));
   favorite.onclick=()=>{if(favorites.has(id))favorites.delete(id);else favorites.add(id);favorite.setAttribute('aria-pressed',String(favorites.has(id)));localStorage['studio-tool-favorites']=JSON.stringify([...favorites]);renderFavorites();if(current==='home')home()};
   row.append(node);if(id!=='home')row.append(favorite);list.append(row);rows.push({id,row,button:node});
  }
  // Reordering is local to a section; fixed Home/Settings and workflow submenu stay put.
  const attachOrder=orderedRows=>window.studioSidebarReorder({rows:orderedRows,onMove:(order,from)=>{
   try{localStorage.setItem(orderKey,JSON.stringify(order))}catch{return}
   // Move the existing rows; their handlers and active state remain intact.
   const next=order.map(id=>rows.find(item=>item.id===id));
   const anchor=list.contains(workflowMenu)?workflowMenu:null;
   for(const entry of next)list.insertBefore(entry.row,anchor);
   next.find(entry=>entry.id===from)?.button.focus();
  }});
  attachOrder(rows);
 }
 const workflowHeading=e('summary',null,'workflow-sidebar-heading');
 const workflowOpen=e('button',null,'workflow-sidebar-open');workflowOpen.type='button';workflowOpen.setAttribute('aria-label','Open Workflow Studio');workflowOpen.title='Open Workflow Studio';
 workflowOpen.onclick=event=>{event.preventDefault();event.stopPropagation();window.studioOpenLocalWorkflowCanvas?.()};
 workflowHeading.setAttribute('aria-label','Workflows');workflowHeading.title='Workflows';
 const newWorkflow=e('button','+','workflow-new-action');
 newWorkflow.type='button';newWorkflow.title='New workflow';newWorkflow.setAttribute('aria-label','New workflow');
 newWorkflow.onclick=event=>{event.preventDefault();event.stopPropagation();window.studioNewLocalWorkflow()};
 workflowOpen.append(icon('workflow'),e('span','Workflows','tool-label'));workflowHeading.append(workflowOpen,newWorkflow);
 workflowMenu.append(workflowHeading);groups['AI Tools'].append(workflowMenu);
 function openWorkflowPage(mode='canvas'){
  host('workflows');title('Workflow Studio','Local canvas, reusable templates and ComfyUI workflows');
  const nav=e('nav',null,'library-tabs studio-horizontal-tabs');
  nav.setAttribute('aria-label','Workflow Studio modes');
  for(const [id,label,action] of [
   ['canvas','Local Canvas',()=>window.studioOpenLocalWorkflowCanvas()],
   ['templates','Templates & Runs',()=>window.studioOpenWorkflowTemplates()],
   ['imports','Import ComfyUI',()=>activate('custom-workflows')],
   ['comfy','ComfyUI Editor',()=>activate('workflow-editor')]
  ]){
   const button=modeIcon(e('button',label,id===mode?'active':null),id);button.type='button';
   button.setAttribute('aria-pressed',String(id===mode));
   button.onclick=()=>{if(id!==mode){
    action();
    page.querySelector('[aria-label="Workflow Studio modes"] [aria-pressed=true]')?.focus();
   }};nav.append(button)
  }
  page.append(nav)
 }
 window.studioOpenWorkflowTemplates=ident=>{openWorkflowPage('templates');return window.mountWorkflowTemplates(page,ident)};
 window.mountWorkflows({make:e,section:workflowMenu,favorites:favoriteWorkflows,
  ensureSidebar:()=>{if(document.body.classList.contains('sidebar-compact'))compact(false);if(search.value){search.value='';search.dispatchEvent(new Event('input'))}groups['AI Tools'].open=true;workflowMenu.open=true},
  isOpen:()=>current==='workflows',
  close:()=>{openWorkflowPage();page.append(e('h1','Workflows'))},
  renameOpen:name=>{const heading=page.querySelector(':scope > h1');if(heading)heading.textContent=name},
  open:(name,build)=>{openWorkflowPage();page.append(e('h1',name),build())}
 });
 renderFavorites();
 const legacy=e('div');legacy.hidden=true;
 for(const id of ['multiview']){const link=e('button');link.dataset.page=id;link.onclick=()=>activate(id);legacy.append(link)}
 sidebar.append(legacy,groups.Preferences);if(document.body.classList.contains('sidebar-compact'))for(const group of Object.values(groups))if(group.tagName==='DETAILS')group.open=true;
 search.oninput=()=>{const query=search.value.trim().toLowerCase();workflowMenu.hidden=!'workflows'.includes(query);for(const group of Object.values(groups)){const rows=[...group.querySelectorAll('.tool-row')];for(const row of rows)row.hidden=!row.querySelector('.nav').dataset.label.toLowerCase().includes(query);group.hidden=rows.every(row=>row.hidden)&&(group!==groups['AI Tools']||workflowMenu.hidden);if(group.tagName==='DETAILS')group.open=query?true:localStorage['studio-section-'+group.firstElementChild.textContent]!=='closed'}};

 function launch(id){const label=buttons[id]?.dataset.label;if(!label)return null;const button=e('button',null,'home-shortcut');button.append(buttons[id].querySelector('svg').cloneNode(true),e('span',label));button.onclick=()=>activate(id);return button}
 function addTools(root, ids){for(const id of ids){const button=launch(id);if(button)root.append(button)}}
 const gb=(bytes)=>Number.isFinite(bytes)?(bytes/1e9).toFixed(1)+' GB':'â€”';
 const backendLabels={ollama:'Ollama',comfyui:'ComfyUI',openai:'OpenAI-compatible API'};
 window.studioCreateLocalBackend=(suggested='ollama',nameHint='')=>new Promise(resolve=>{
  const d=e('dialog',null,'studio-dialog'),name=e('input'),port=e('input'),type=e('select'),status=e('p','','note');
  const field=(label,control)=>{const wrap=e('label',null,'backend-field');wrap.append(e('span',label),control);return wrap};
  name.placeholder='e.g. Local chat';name.maxLength=64;name.value=String(nameHint).slice(0,64);
  port.type='number';port.min=1024;port.max=65535;
  for(const [key,label] of [['ollama-managed','New isolated Ollama'],['ollama-connect','Connect existing Ollama'],['comfyui-connect','Connect existing ComfyUI'],['openai-connect','Connect OpenAI-compatible server']])type.add(new Option(label,key));
  type.value=suggested==='ollama'?'ollama-managed':suggested+'-connect';
  const setType=()=>{
   port.value=type.value==='ollama-managed'?'11436':type.value==='ollama-connect'?'11434':type.value==='comfyui-connect'?'8189':'1234';
   status.textContent=type.value==='ollama-managed'?'Uses the installed Ollama executable with a separate local port and model store. Nothing starts until you click Start.':'Connects to a service already running on 127.0.0.1. No packages, scripts, or servers are started.';
  }; type.onchange=setType;setType();
  const save=e('button','Create backend','primary'),cancel=e('button','Cancel'),actions=e('div',null,'actions');
  status.setAttribute('aria-live','polite');let result=null;cancel.onclick=()=>d.close();
  save.onclick=async()=>{save.disabled=true;try{
   const [kind,mode]=type.value.split('-');result=await pywebview.api.custom_backend_create(name.value,kind,mode,Number(port.value));d.close();
  }catch(error){status.textContent=String(error);save.disabled=false}};
  d.addEventListener('close',()=>{d.remove();resolve(result)},{once:true});
  actions.append(cancel,save);d.append(e('h2','Create a local backend'),field('Backend name',name),field('Type',type),field('Loopback port',port),status,actions);
  document.body.append(d);d.showModal();name.focus();
 });
 async function listLocalBackends(target){
  if(!target.isConnected)return;
  try{const rows=await pywebview.api.custom_backend_options();if(!target.isConnected)return;target.replaceChildren();
   for(const b of rows){
    const row=e('div',null,'custom-backend-row'),meta=e('div'),controls=e('div',null,'actions'),status=e('p',b.check?.message||'Not tested','note');
    meta.append(e('strong',b.name),e('p',backendLabels[b.kind]+' | '+b.url,'note'));status.setAttribute('aria-live','polite');
    const action=(label,fn,redraw=false)=>{
     const control=e('button',label);
     control.onclick=async()=>{control.disabled=true;status.textContent='Checking local backend.';
      try{const out=await fn();status.textContent=out.message;if(redraw&&out.ok)await listLocalBackends(target)}
      catch(error){status.textContent=String(error)}
      finally{control.disabled=false}
     };controls.append(control);
    };
    action('Test connection',()=>pywebview.api.custom_backend_test(b.id),b.kind==='openai');
    if(b.kind==='comfyui'&&b.mode==='connect'&&typeof pywebview.api.custom_backend_remove_connection==='function'){
     const remove=e('button','Remove connection');
     remove.setAttribute('aria-label','Remove connection: '+b.name);
     remove.onclick=async()=>{
      const links=b.bindings?.length||0;
      if(!window.confirm('Remove this saved ComfyUI connection? '+(links?'This also removes '+links+' saved model link(s). ':'')+'The server, models, workflows and files will not be deleted or stopped.'))return;
      remove.disabled=true;
      try{const out=await pywebview.api.custom_backend_remove_connection(b.id,true);if(out.ok)await listLocalBackends(target);else status.textContent=out.message;}
      catch(error){status.textContent=String(error)}
      finally{remove.disabled=false}
     };
     controls.append(remove);
    }
    if(b.mode==='managed'){
     if(!b.running)action('Start isolated Ollama',()=>pywebview.api.custom_backend_start(b.id,true),true);
     else action('Stop isolated Ollama',()=>pywebview.api.custom_backend_stop(b.id),true);
    }
    row.append(meta,controls,status);
    if(b.kind==='openai'&&b.check?.models?.length){const items=e('ul');for(const id of b.check.models)items.append(e('li',id));row.append(items)}
    if(b.bindings?.length){const list=e('ul');for(const model of b.bindings)list.append(e('li',model.model+' | '+model.phase+(model.tag?' | '+model.tag:'')));row.append(list)}
    target.append(row);
   }
  }catch(error){target.textContent=String(error)}
 }
 window.studioLocalBackendPanel=(host)=>{
  const builder=e('section',null,'card'),localList=e('div'),create=e('button','Create backend','primary');
  create.onclick=async()=>{if(await window.studioCreateLocalBackend())await listLocalBackends(localList)};
  builder.append(e('h2','Local backend builder'),e('p','Reuse a compatible runtime, run isolated Ollama, or connect to a local server.'),create,localList);
  if(typeof pywebview.api.custom_backend_discover_openai==='function'){
   const discover=e('button','Discover local chat servers'),results=e('div');
   results.setAttribute('role','status');
   discover.onclick=async()=>{
    discover.disabled=true;results.replaceChildren(e('p','Checking loopback ports 1234 and 8080.','note'));
    try{
     const candidates=await pywebview.api.custom_backend_discover_openai();
     const profiles=await pywebview.api.custom_backend_options();
     results.replaceChildren();
     if(!candidates.length)results.append(e('p','No standard local chat server replied. Start LM Studio or llama.cpp locally, or connect your custom port.','note'));
     for(const candidate of candidates){
      const existing=profiles.find(row=>row.port===candidate.port);
      const button=e('button',existing?'Test saved port '+candidate.port:'Connect port '+candidate.port);
      if(existing&&existing.kind!=='openai')button.disabled=true;
      button.onclick=async()=>{
       button.disabled=true;
       try{
        const row=existing||await pywebview.api.custom_backend_create(candidate.name,'openai','connect',candidate.port);
        const out=await pywebview.api.custom_backend_test(row.id);
        results.replaceChildren(e('p',out.message,'note'));await listLocalBackends(localList);
       }catch(error){results.replaceChildren(e('p',String(error),'note'))}
       finally{button.disabled=false}
      };
      results.append(e('p','Standard '+candidate.name+' port '+candidate.port+' · '+candidate.models.length+' listed model(s). Server identity unverified.','note'),button);
     }
    }catch(error){results.replaceChildren(e('p',String(error),'note'))}
    finally{discover.disabled=false}
   };
   builder.insertBefore(discover,localList);builder.insertBefore(results,localList);
  }
  const connectFolder=e('button','Connect existing backend folder'),connectComfy=e('button','Connect another ComfyUI'),refreshProfiles=e('button','Refresh connections'),feedback=e('p','','note');
  feedback.setAttribute('role','status');
  connectFolder.onclick=async()=>{connectFolder.disabled=true;try{await window.studioConnectBackendFolder(()=>listLocalBackends(localList))}catch(error){feedback.textContent=String(error)}finally{connectFolder.disabled=false}};
  connectComfy.onclick=async()=>{if(await window.studioCreateLocalBackend('comfyui','External ComfyUI'))await listLocalBackends(localList)};
  refreshProfiles.onclick=()=>listLocalBackends(localList);
  const toolbar=e('div',null,'actions');toolbar.append(connectFolder,connectComfy,refreshProfiles);builder.insertBefore(toolbar,localList);builder.insertBefore(feedback,localList);
  host.append(builder);void listLocalBackends(localList);
  return builder;
 };
 async function repositories(){
  host('repositories');title('Backends & Repositories','Installed runtimes and model sources');
  const heading=e('h1','Backends & Repositories'),installed=e('section',null,'card'),list=e('div'),adapters=e('div'),adapterCard=e('section',null,'card'),actions=e('div',null,'actions'),models=e('button','Browse model sources','primary'),setup=e('button','Setup and diagnostics');
  models.onclick=()=>{activate('models')};setup.onclick=()=>[...document.querySelectorAll('header button')].find(b=>b.textContent==='Check setup')?.click();
  const refresh=e('button','Rescan installed backends');refresh.onclick=async()=>{attempts=0;await pywebview.api.backend_inventory(true);readInventory()};actions.append(models,setup,refresh);installed.append(e('h2','Installed backends'),list);adapterCard.append(e('h2','Built-in adapters'),adapters);page.append(heading,actions,installed,adapterCard);list.textContent='Scanning installed backendsâ€¦';
  const connections=e('button','Model Connections in Settings');connections.onclick=()=>window.studioOpenModelConnectionsSettings?.();actions.append(connections);
  const localHost=e('div');page.insertBefore(localHost,installed);window.studioLocalBackendPanel(localHost);page.insertBefore(window.studioSwarmInspector(),installed);
  let attempts=0;
  async function readInventory(){
   if(!list.isConnected)return;
   try{const state=await pywebview.api.backend_inventory();if(!list.isConnected)return;list.replaceChildren();adapters.replaceChildren();
    for(const row of state.rows){const item=e('div',null,'repository-row');const details=e('button',row.name);details.type='button';details.title='View backend or adapter details';details.onclick=async()=>{
     const dialog=e('dialog',null,'studio-dialog'),body=e('div','Checking model dependenciesâ€¦'),close=e('button','Close');close.onclick=()=>dialog.close();dialog.onclose=()=>dialog.remove();dialog.append(e('h2',row.name),body,close);document.body.append(dialog);dialog.showModal();
     try{const info=await pywebview.api.backend_details(row.name,row.path);body.replaceChildren(e('p',info.purpose),e('p',info.path,'note'),e('h3','Installed models linked to this component'));
      const list=e('ul');for(const name of info.models)list.append(e('li',name));body.append(info.models.length?list:e('p','No installed catalog models are linked. Other app tools may still use this component.','note'));
     }catch(error){body.textContent=String(error)}
    };item.append(details,e('span',row.kind),e('span',gb(row.bytes)),e('small',row.path,'note'));(row.kind==='App adapter'?adapters:list).append(item)}
    if(state.scanning&&attempts++<60){if(!list.children.length)list.textContent='Scanning installed backendsâ€¦';setTimeout(readInventory,750)}
    else if(!list.children.length)list.append(e('p',state.error||'No installed runtime entries found.','note'));
   }catch(error){list.textContent=String(error)}
  }
  page.append(window.studioInvokeInspector());
  await readInventory();
 }
 async function home(){
  host('home');title('Home','Local creative workspace');
  const hero=e('section',null,'home-hero'),quick=e('div',null,'home-quick'),heroCopy=e('div'),heroHeader=e('div',null,'home-hero-header');
  const starter=e('div',null,'home-model-recommendation');
  const recommended=e('button','Install recommended models','primary');recommended.onclick=()=>window.openRecommendedModels();
  const dismiss=e('button','\u00d7','recommended-dismiss');
  dismiss.type='button';
  dismiss.title='Dismiss the Home recommendation';
  dismiss.setAttribute('aria-label','Dismiss recommended models on Home');
  dismiss.onclick=()=>{localStorage.setItem('studioHomeModelRecommendationDismissed','true');starter.remove()};
  starter.dataset.recommendedEntry='true';starter.append(recommended,dismiss);
  const art=e('div',null,'home-studio-art'),badge=e('img',null,'home-studio-logo');badge.src='assets/app-icon.png';badge.alt='';
  art.setAttribute('aria-hidden','true');art.append(e('span'),e('span'));badge.setAttribute('aria-hidden','true');
  heroCopy.append(e('h1','Creative Studio'),e('p','Create images, voice, video, and 3D assets with models on your computer.'));
  heroHeader.append(heroCopy);if(localStorage.getItem('studioHomeModelRecommendationDismissed')!=='true')heroHeader.append(starter);hero.append(art,heroHeader,quick,badge);addTools(quick,['image','three','rigging','chat']);quick.append(window.studioHardwareGuide.button());page.append(hero);void window.studioRefreshRecommendationEntry?.(starter);
  const setup=e('section',null,'card home-card home-setup'),install=e('button','Install required components','primary');
  const setupMessage=e('p','Start here if this is your first time using Creative Studio on this computer. Install the shared tools in one setup, then choose the models you want.');
  setup.append(e('h2','Set up this computer'),setupMessage,install);
  install.onclick=()=>window.reviewEngine('all');
  setup.hidden=true;
  const startup=e('p','Checking hardware and installed componentsâ€¦','note');
  page.prepend(startup,setup);
  const startupProgress=studioInlineProgress(startup,'Device check');
  startupProgress(true);
  pywebview.api.engine_plan('all').then(plan=>{
   if(!startup.isConnected)return;
   const missing=plan.recommended_missing_count??plan.missing_count;
   startup.textContent=plan.missing_count?'Device check complete. Setup is available for missing components.':'Device check complete.';
   if(!setup.isConnected||!plan.missing_count)return;
   setup.hidden=false;
   if(window.studioSetupOnStartup){
    startup.textContent='Setting up required tools. Follow progress in Tasks.';
    return;
   }
   if(!missing)return;
   try{
    if(!localStorage.getItem('requiredComponentsPromptShown')){
     localStorage.setItem('requiredComponentsPromptShown','1');
     window.reviewEngine('all',plan);
    }
   }catch{}
  }).catch(()=>{if(startup.isConnected){startup.textContent='The setup check could not finish. Open setup to retry.';setup.hidden=false}}).finally(()=>startupProgress(false));
  const layout=e('div',null,'home-grid'),left=e('div'),right=e('div'),tools=e('section',null,'card home-card'),toolList=e('div',null,'home-quick');
  tools.append(e('h2',favorites.size?'Favorites & recent tools':'Recent tools'),toolList);addTools(toolList,[...new Set([...favorites,...recents])].slice(0,8));if(!toolList.children.length)toolList.append(e('p','Tools you open will appear here.','note'));
  const outputs=e('section',null,'card home-card recent-output-panel'),outputList=e('div',null,'home-outputs'),outputComparison=studioRecentComparison();outputs.append(e('h2','Recent outputs'),outputComparison.panel,outputList);outputList.append(e('p','Loading your recent filesâ€¦','note'));
  const tasks=e('section',null,'card home-card'),taskList=e('div'),openTasks=e('button','Open tasks');openTasks.onclick=()=>activate('tasks');tasks.append(e('h2','Tasks'),taskList,openTasks);
  const resources=e('section',null,'card home-card'),gpuCards=e('div',null,'home-gpu-list'),metrics=e('div',null,'home-metrics');
  resources.append(e('h2','System resources'),gpuCards,metrics);
  const models=e('section',null,'card home-card'),modelInfo=e('p','Checking installed modelsâ€¦','note'),manage=e('button','Manage models');manage.onclick=()=>activate('models');models.append(e('h2','Models'),modelInfo,manage);
  const modelProgress=studioInlineProgress(modelInfo,'Installed model check');
  modelProgress(true);
  const projectAssets=window.studioProjectAssetsCard();left.append(tools,outputs,projectAssets.root);right.append(tasks,resources,models);layout.append(left,right);page.append(layout);
  let resourcesKey='',tasksKey='',setupKey='';
  const metric=(label,value)=>{const row=e('div');row.append(e('span',label),e('b',value));return row};
  function renderHomeResources(data){
   if(!data?.hardware||!layout.isConnected)return;
   const {hardware,ram,storage}=data,gpus=studioGpuReadings(hardware);
   const gpuValues=gpus.map(gpu=>[
    gpu.name,Number.isFinite(gpu.utilization)?gpu.utilization+'%':'-',
    Number.isFinite(gpu.total)?(Number.isFinite(gpu.used)?gpu.used.toFixed(2)+' / ':'')+Math.ceil(gpu.total)+' GB':'-',
    Number.isFinite(gpu.temperature)?Math.round(gpu.temperature)+' °C':'-'
   ]);
   const systemValues=[Number.isFinite(ram?.used_gb)&&Number.isFinite(ram?.total_gb)?ram.used_gb+' / '+Math.ceil(ram.total_gb)+' GB':'-',gb(storage?.free)];
   const key=JSON.stringify([gpuValues,systemValues]);if(key===resourcesKey)return;resourcesKey=key;
   gpuCards.replaceChildren(...gpuValues.map(([title,utilization,memory,temp])=>{
    const card=e('section',null,'home-gpu-card'),readings=e('div',null,'home-metrics');
    readings.append(metric('GPU utilization',utilization),metric('VRAM',memory),metric('GPU temperature',temp));
    card.append(e('h3',title),readings);return card;
   }));
   metrics.replaceChildren(metric('System RAM',systemValues[0]),metric('Storage free',systemValues[1]));
  }
  function renderHomeTasks(data){
   if(!Array.isArray(data)||!layout.isConnected)return;
   const active=data.filter(row=>['queued','running'].includes(row.status)).slice(0,4);
   const taskValues=active.map(row=>[
    row.title,row.message,studioProgressPercent(row.percent)??studioProgressPercent(row.stage_percent),!!row.paused
   ]);
   const key=JSON.stringify(taskValues);
   if(key!==tasksKey){
    tasksKey=key;taskList.replaceChildren();
    if(!active.length)taskList.append(e('p','No active tasks.','note'));
    for(const [title,message,percent,paused] of taskValues){
     const item=e('div',null,'home-task'),note=e('small',[message,percent==null?'':Math.round(percent)+'%'].filter(Boolean).join(' · '),'note');
     studioLoadingText(note,!paused&&percent==null);
     const progress=e('progress');progress.max=100;progress.setAttribute('aria-label',title+' progress');studioSetProgress(progress,percent,paused);
     item.append(e('b',title),note,studioProgressTrack(progress));taskList.append(item);
    }
   }
   const job=data.find(row=>row.id==='required-components');
   const nextSetup=JSON.stringify([job?.status,job?.message]);if(nextSetup===setupKey)return;setupKey=nextSetup;
   install.disabled=job?.status==='running';
   if(job){
    setupMessage.textContent=job.message;if(job.status==='finished')setup.hidden=true;
    install.textContent=job.status==='running'?'Setup in progress':'Retry setup';
   }
  }
  const resourcesChanged=event=>renderHomeResources(event.detail),tasksChanged=event=>renderHomeTasks(event.detail);
  document.addEventListener('studioresourcesnapshot',resourcesChanged);document.addEventListener('studiotasksnapshot',tasksChanged);
  const cleanup=new MutationObserver(()=>{
   if(layout.isConnected)return;cleanup.disconnect();
   document.removeEventListener('studioresourcesnapshot',resourcesChanged);document.removeEventListener('studiotasksnapshot',tasksChanged);
  });cleanup.observe(page,{childList:true});
  renderHomeResources(window.studioCurrentResources?.());renderHomeTasks(window.studioCurrentTasks?.());
  pywebview.api.catalog_models().then(rows=>{if(layout.isConnected)modelInfo.textContent=rows.filter(r=>r.installed).length+' installed catalog entries'}).catch(()=>{modelInfo.textContent='Model inventory is unavailable.'}).finally(()=>modelProgress(false));
  const fillRecent=studioRecentScroller(outputList,row=>{
   const {card,actions}=studioOutputCard(row,outputComparison);
   return card;
  },'Generated files will appear here.');
  const refreshOutputs=()=>pywebview.api.dashboard_outputs().then(rows=>{if(layout.isConnected){const filtered=studioFilterRecent(rows);fillRecent(filtered);projectAssets.setOutputs(filtered)}}).catch(()=>{if(layout.isConnected)outputList.textContent='Recent files are unavailable.'});
  function onRecentChanged(){if(layout.isConnected)refreshOutputs();else document.removeEventListener('studiorecentchanged',onRecentChanged)}
  document.addEventListener('studiorecentchanged',onRecentChanged);refreshOutputs();
 }
 window.studioOpenChatWorkspace=key=>{
  if(key==='image-edit')return openImageStudio('editing');
  if(key==='world')return open3D('world');
  if(['three','multiview','flat-cutout','layered-relief'].includes(key))return open3D(key);
  if(key==='image')return openImageStudio('generate');
  if(key==='timeline'||key==='director')return openVideoStudio(key);
  if(typeof key==='string'&&key.startsWith('voice-')&&voiceModes.includes(key.slice(6)))return openVoiceStudio(key.slice(6));
  if(key==='audio-edit')return openAudioStudio('edit-audio');
  if(key==='voice-enhancement'||key==='audio-enhancement')return openAudioStudio('enhancement');
  if(['transcription','restoration','sound-effects'].includes(key))return openAudioStudio(key);
  if(key==='workflows')return window.studioOpenWorkflowTemplates();
  const routes={viewer:'view','mesh-edit':'model-edit',rigging:'rigging',printing:'printing',
    character:'character',training:'training',game:'game-creation',imports:'custom-workflows',mcp:'mcp',
    models:'models',tasks:'tasks',coding:'code',voice:'voice',music:'music',home:'home',chat:'chat',
    assistant:'assistant',media:'media',editor:'editor','workflow-editor':'workflow-editor',
    marketplace:'marketplace',repositories:'repositories',settings:'settings'};
  if(key==='video')return openVideoStudio('generate');
  if(Object.hasOwn(routes,key))return activate(routes[key]);
 };
 window.studioNavigate=activate;
 if(window.pywebview)activate('home');else window.addEventListener('pywebviewready',()=>activate('home'),{once:true});
})();



