(() => {
 const node=(tag,text)=>{const item=document.createElement(tag);if(text)item.textContent=text;return item};
 window.openWorkflowEditor=async initial=>{
  page.dataset.kind='workflow';page.hidden=false;frame.hidden=true;page.replaceChildren();page.scrollTop=0;
  document.querySelector('#title').textContent='Workflow Editor';
  document.querySelector('#subtitle').textContent='Edit and run local ComfyUI node graphs';
  const toolbar=node('div'),picker=node('select'),open=node('button','Opening workflow...'),save=node('button','Save for Creative Studio'),hint=node('p','Loading workflows…'),canvas=node('iframe'),opening=node('progress');opening.setAttribute('aria-label','Opening workflow');
  const shell=node('section'),engine=node('span','Choose a workspace'),external=node('button','Open in browser'),ownership=node('p','The node canvas uses its own ComfyUI theme and settings.');
  shell.className='card studio-workflow-connector';engine.className='studio-workflow-engine';ownership.className='note';external.type='button';external.hidden=true;
  toolbar.className='actions workflow-toolbar';hint.className='note studio-workflow-status';hint.setAttribute('role','status');
  const engineName=origin=>origin==='http://127.0.0.1:8190'?'PixelArtistry workspace':'Local ComfyUI workspace';
  picker.setAttribute('aria-label','Workflow');open.className='primary';open.disabled=true;
  canvas.className='workflow-canvas studio-comfy-editor';canvas.title='Local ComfyUI workflow editor';canvas.hidden=true;
  canvas.allow='clipboard-read; clipboard-write; fullscreen';
  save.disabled=true;
  const dependencies=node('button','Check dependencies');dependencies.hidden=true;
  const installDeps=node('button','Download missing models in CreativeStudio');installDeps.hidden=true;
  dependencies.onclick=()=>{
   if(!loaded?.id?.startsWith('import:'))return;
   window.studioReviewWorkflowFile=loaded.id.slice(7);
   window.studioNavigate?.('custom-workflows');
  };
  installDeps.onclick=async()=>{
   if(!loaded?.graph)return;
   installDeps.disabled=true;hint.textContent='Opening the in-app missing-dependency review...';
   try{
    if(loaded.id?.startsWith('import:')){window.studioReviewWorkflowFile=loaded.id.slice(7);window.studioInstallWorkflowFile=loaded.id.slice(7);window.studioNavigate?.('custom-workflows')}
    else await window.studioReviewEditorGraph(loaded);
   }catch(error){hint.textContent=String(error)}finally{if(installDeps.isConnected)installDeps.disabled=false}
  };
  toolbar.append(picker,open,save,dependencies,installDeps,external);shell.append(engine,toolbar,hint,opening,ownership);page.append(shell,canvas);
  external.onclick=async()=>{
   const origin=loaded?.origin;
   if(!/^http:\/\/127\.0\.0\.1:(8188|8190)$/.test(origin||''))return;
   try{await pywebview.api.chat_open_web_url(origin+'/')}
   catch(error){if(canvas.isConnected)hint.textContent=String(error)}
  };
  let loaded,sequence=0,connectedOrigin='',bridge=false,loading=true,timeout;
  function setOpening(value){loading=value;open.disabled=value;picker.disabled=value;opening.hidden=!value;open.textContent=value?'Opening workflow...':'Open in editor';open.setAttribute('aria-busy',String(value));if(!value)clearTimeout(timeout);}
  setOpening(true);
  function sendGraph(){
   if(!bridge||!loaded?.graph)return;
   canvas.contentWindow.postMessage({type:'creative-studio-workflow',request:sequence,graph:loaded.graph,path:loaded.path},loaded.origin);
  }
  const onMessage=async event=>{
   if(!canvas.isConnected){window.removeEventListener('message',onMessage);return}
   if(event.source!==canvas.contentWindow||event.origin!==connectedOrigin)return;
   if(event.data?.type==='creative-studio-workflow-ready'){bridge=true;sendGraph()}
   if(event.data?.request!==sequence)return;
   if(event.data.type==='creative-studio-workflow-loaded'){
    hint.textContent=loaded.editable?'Opened '+loaded.filename+'. Save for Creative Studio to use this graph in the app.':'Opened '+loaded.filename+'. Use the ComfyUI canvas menu to save edits.';
    save.disabled=!loaded.editable;setOpening(false);
   }
   if(event.data.type==='creative-studio-workflow-save-result'){
    try{hint.textContent=await pywebview.api.workflow_save(loaded.id,event.data.visual,event.data.prompt)}
    catch(error){hint.textContent=String(error)}
    finally{save.disabled=false}
   }
   if(event.data.type==='creative-studio-workflow-error'){
    hint.textContent='Could not open workflow: '+String(event.data.error);save.disabled=true;setOpening(false);
   }
  };
  window.addEventListener('message',onMessage);
  canvas.addEventListener('load',()=>{
   if(canvas.isConnected&&loaded&&!loaded.graph){hint.textContent='Canvas loaded. Open a saved graph from its sidebar or build a new one.';setOpening(false);}
  });
  async function load(){
   if(loading&&sequence>0)return;const request=++sequence;setOpening(true);save.disabled=true;dependencies.hidden=true;installDeps.hidden=true;external.hidden=true;
   hint.textContent='Connecting to the local workflow engine.';engine.textContent='Connecting…';canvas.hidden=true;
   try{
    const id=picker.value;
    const data=id.startsWith('import:')?await window.studioLoadImportedWorkflow(id.slice(7)):await pywebview.api.workflow_open(id||null);
    if(!canvas.isConnected||request!==sequence)return;
    if(!/^http:\/\/127\.0\.0\.1:(8188|8190)$/.test(data.origin))throw new Error('Invalid local editor address.');
    loaded={...data,id,filename:id.startsWith('import:')?picker.selectedOptions[0].textContent:data.filename};
    dependencies.hidden=!id.startsWith('import:');installDeps.hidden=!(data.graph&&data.origin==='http://127.0.0.1:8188');engine.textContent=engineName(data.origin);
    canvas.title=engine.textContent+' node canvas';external.hidden=false;
    if(connectedOrigin!==data.origin||!bridge){bridge=false;connectedOrigin=data.origin;canvas.src=data.origin+'/'}
    canvas.hidden=false;
    hint.textContent=data.graph?'Opening '+loaded.filename+'…':'Loading the ComfyUI canvas…';
    sendGraph();
    if(!data.graph&&bridge){hint.textContent='Canvas ready.';setOpening(false);return;}
    timeout=setTimeout(()=>{
     if(canvas.isConnected&&request===sequence&&loading){hint.textContent=data.graph?'The editor did not confirm opening '+loaded.filename+'. Retry or open the graph manually from the local ComfyUI workspace.':'The ComfyUI canvas did not finish loading. Retry or open it in your browser.';setOpening(false);}
    },15000);
   }catch(error){if(canvas.isConnected&&request===sequence){engine.textContent='Workspace unavailable';hint.textContent=String(error);setOpening(false)}}
  }
  open.onclick=load;
  save.onclick=()=>{
   save.disabled=true;
   canvas.contentWindow.postMessage({type:'creative-studio-workflow-save',request:sequence},loaded.origin);
  };
  try{
   const choices=await pywebview.api.workflow_choices();
   if(!canvas.isConnected)return;
   picker.add(new Option('Local ComfyUI workspace',''));
   picker.add(new Option('PixelArtistry workspace','workspace-pixel'));
   const groups=new Map();
   for(const row of choices){
    if(!groups.has(row.category)){const group=node('optgroup');group.label=row.category;groups.set(row.category,group);picker.append(group)}
    groups.get(row.category).append(new Option(row.name,row.id));
   }
   const imports=window.studioImportedWorkflows?.()||[];
   if(imports.length){
    const group=node('optgroup');group.label='Imported workflows';
    for(const row of imports)group.append(new Option(row.label,'import:'+row.file));
    picker.append(group);
   }
   const found=initial==='workspace-pixel'||choices.some(row=>row.id===initial)||imports.some(row=>'import:'+row.file===initial);
   picker.value=found?initial:'';
   if(initial&&!found){
    hint.textContent='This model has no built-in ComfyUI graph. Choose a compatible graph or open the workspace to import your own.';
    setOpening(false);return;
   }
   await load();
  }catch(error){if(canvas.isConnected){hint.textContent=String(error);setOpening(false)}}
 };
})();
