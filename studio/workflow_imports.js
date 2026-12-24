

/* ComfyUI import: inspect data only; model transfers require approval. */

(() => {

 const origin='http://127.0.0.1:8188', key='creative-studio-imported-workflows-v1', limit=4800000;

 const e=(tag,text,cls)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n};

 const obj=v=>v!==null&&typeof v==='object'&&!Array.isArray(v);

 const filename=s=>typeof s==='string'&&/^[^<>:"|?*\u0000-\u001f]{1,240}\.(safetensors|gguf|onnx|ckpt|pt|pth|bin|sft)$/i.test(s)&&!s.split(/[\\/]/).some(p=>!p||p==='.'||p==='..');

 const importedName=s=>typeof s==='string'&&/^[A-Za-z0-9 _.-]{1,98}-[a-f0-9]{16}\.json$/.test(s);

 const canon=s=>({unet:'diffusion_models',clip:'text_encoders'})[s]||s;

 const modelFields={ckpt_name:'checkpoints',checkpoint:'checkpoints',unet_name:'diffusion_models',diffusion_model:'diffusion_models',vae_name:'vae',lora_name:'loras',control_net_name:'controlnet',clip_name:'text_encoders',clip_name1:'text_encoders',clip_name2:'text_encoders',clip_name3:'text_encoders',clip_vision_name:'clip_vision',upscale_model:'upscale_models',style_model_name:'style_models'};

 function field(kind,name){

  if(kind==='CLIPVisionLoader'&&name==='clip_name')return 'clip_vision';

  if(kind==='UpscaleModelLoader'&&name==='model_name')return 'upscale_models';

  return Object.hasOwn(modelFields,name)?modelFields[name]:null;

 }

 function guess(kind,i){

  if(/CheckpointLoader/i.test(kind))return 'checkpoints';

  if(/LoRA.*Loader|Load.*LoRA/i.test(kind))return 'loras';

  if(/(?:UNET|DiffusionModel).*Loader/i.test(kind))return 'diffusion_models';

  if(/CLIPVision.*Loader/i.test(kind))return 'clip_vision';

  if(/CLIP.*Loader/i.test(kind))return 'text_encoders';

  if(/VAE.*Loader/i.test(kind))return 'vae';

  if(/ControlNet.*Loader/i.test(kind))return 'controlnet';

  if(/UpscaleModel.*Loader/i.test(kind))return 'upscale_models';

  return null;

 }

 function graphOf(input){

  const api=v=>obj(v)&&Object.keys(v).length>0&&Object.values(v).every(n=>obj(n)&&typeof n.class_type==='string'&&obj(n.inputs));

  for(const g of [input,input?.workflow,input?.prompt]){

   if(obj(g)&&((Array.isArray(g.nodes)&&g.nodes.length&&g.nodes.every(n=>obj(n)&&typeof n.type==='string'&&['string','number'].includes(typeof n.id)))||api(g)))return g;

  }

  throw new Error('This JSON is not a ComfyUI workflow. Use a visual workflow or API-format JSON.');

 }

 function hf(url){

  try{

   const u=new URL(url);

   if(u.origin==='https://huggingface.co'&&!u.username&&!u.password&&!u.search&&!u.hash&&/^\/[^/]+\/[^/]+\/(resolve|blob)\/[^/]+\/.+/.test(u.pathname))return u.href;

  }catch{}

  return '';

 }

 // Purpose labels are descriptive. Only the known publisher GameAsset contract
 // is registered for Studio execution; arbitrary imported graphs stay in review.
 function classifyWorkflow(graph){
  const nodes=Array.isArray(graph.nodes)?graph.nodes.map(n=>n.type):Object.values(graph).map(n=>n.class_type);
  const has=kind=>nodes.includes(kind);
  if(has('GameAssetTex4BEmptyConditioning')&&has('UTXLoadMeshV2')&&has('UTXGenerateTextureViewsV23')&&has('UTXFastSurfaceTextureBaker')&&has('SaveGLB'))return {purpose:'3D texture model',contract:'gameasset-tex-4b'};
  if(nodes.some(n=>/Texture|Bake/i.test(n||''))&&nodes.some(n=>/Mesh/i.test(n||'')))return {purpose:'3D texture workflow',contract:null};
  if(nodes.some(n=>/SaveGLB|Save3D|Mesh|TripoSplat|TRELLIS/i.test(n||'')))return {purpose:'3D model workflow',contract:null};
  if(nodes.some(n=>/SaveVideo|VideoCombine|VHS_LoadVideo/i.test(n||'')))return {purpose:'Video workflow',contract:null};
  if(nodes.some(n=>/SaveAudio|AudioSampler|TTS/i.test(n||'')))return {purpose:'Audio workflow',contract:null};
  if(has('SaveImage')||has('PreviewImage'))return {purpose:'Image workflow',contract:null};
  return {purpose:'Custom workflow',contract:null};
 }
 const verifiedSlots=[
 ['vae','trellis_2_shape_vae_bf16.safetensors','Comfy-Org/Pixal3D','18e1dedea2294d98e81a74897e6e760fb268ac07','vae/trellis_2_shape_vae_bf16.safetensors',1095844024,'de0cb4949a76c59ee5c091a995a69bcc8c51d5aeda939f0c641a50d2a72341f4','mit'],
 ['diffusion_models','pixal3d_int8_convrot.safetensors','Comfy-Org/Pixal3D','18e1dedea2294d98e81a74897e6e760fb268ac07','diffusion_models/pixal3d_int8_convrot.safetensors',5584555824,'4621eac3b715484f79303c7152af641fe0b2b14f4d0e3d394fd6922d00f955ec','mit'],
 ['clip_vision','dino_v3_l_naf_fp32.safetensors','Comfy-Org/Pixal3D','18e1dedea2294d98e81a74897e6e760fb268ac07','clip_vision/dino_v3_L_naf_fp32.safetensors',1215214176,'4ad2ec4e0879a5b5b04cd97325cc37da954a7b6edca5170b86510f17f2b2290f','mit']
 ];
 function knownSlot(ref){
  const exact=verifiedSlots.find(([folder,name])=>folder===ref.folder&&name.toLowerCase()===ref.name.toLowerCase());
  if(!exact||ref.source)return;
  const [folder,name,repo,revision,path,size,sha256,license]=exact;
  // Preserve case-sensitive publisher names and never silently substitute a differently
  // named file. The bridge checks the basename again at approval.
  if(path.split('/').at(-1).toLowerCase()!==name.toLowerCase())return;
  ref.source='https://huggingface.co/'+repo+'/resolve/'+revision+'/'+path;
  ref.model={name,license,size,sha256,revision};
 }
 function dependencyGraph(graph){

  const refs=new Map(),kinds=new Set(),internals=new Set(['Note','MarkdownNote','Reroute','PrimitiveNode']);

  const cleanName=s=>s.replace(/\\/g,'/');

  function add(name,folder,url){

   if(!filename(name))return;

   name=cleanName(name);

   folder=typeof folder==='string'&&/^[A-Za-z0-9_]{1,70}$/.test(folder)?canon(folder):'';

   const id=folder+'|'+name;

   if(!refs.has(id)||url)refs.set(id,{name,folder,source:hf(url)});

  }

  function visit(g,depth){

   if(!obj(g)||depth>12)return;

   for(const sub of Array.isArray(g.definitions?.subgraphs)?g.definitions.subgraphs:[]){if(typeof sub?.id==='string')internals.add(sub.id);visit(sub,depth+1)}

   const metadata=models=>{for(const m of Array.isArray(models)?models:[]){if(obj(m))add(m.name||m.filename,m.directory||m.folder,m.url)}};

   metadata(g.models);

   if(Array.isArray(g.nodes)){

    for(const n of g.nodes){

     if(!obj(n)||typeof n.type!=='string'||n.mode===2||n.mode===4)continue;

     kinds.add(n.type);

     metadata(n.properties?.models);metadata(n.models);
     if(n.type==='UTXGenerateTextureViewsV23'&&Array.isArray(n.widgets_values)){add(n.widgets_values[0],'loras');add(n.widgets_values[2],'ultratex')}
     if(n.type==='GameAssetTex4BEmptyConditioning'&&Array.isArray(n.widgets_values))add(n.widgets_values[0],'ultratex');

     for(const [k,v] of Object.entries(obj(n.widgets_values_named)?n.widgets_values_named:obj(n.widgets_values)?n.widgets_values:{})){

      if(field(n.type,k)||/load/i.test(n.type))add(v,field(n.type,k)||guess(n.type));

     }

     if(/load/i.test(n.type))for(const [i,v] of (Array.isArray(n.widgets_values)?n.widgets_values:[]).entries()){

      if(filename(v)&&![...refs.values()].some(r=>r.name===cleanName(v)&&(r.folder===guess(n.type,i)||r.source)))add(v,guess(n.type,i));

     }

    }

   }else if(depth===0)for(const n of Object.values(g)){

    if(typeof n?.class_type!=='string')continue;

    kinds.add(n.class_type);
    if(n.class_type==='GameAssetTex4BEmptyConditioning')add(n.inputs?.empty_pos_file,'ultratex');
    if(n.class_type==='UTXGenerateTextureViewsV23'){for(const value of Object.values(n.inputs||{})){if(typeof value==='string'&&value==='gameasset_tex_4b_lora_comfy.safetensors')add(value,'loras');if(typeof value==='string'&&value==='gameasset_tex_4b_decoder.pt')add(value,'ultratex')}}

    for(const [k,v] of Object.entries(n.inputs||{}))if(field(n.class_type,k)||/load/i.test(n.class_type))add(v,field(n.class_type,k)||guess(n.class_type));

   }

  }

  visit(graph,0);

  for(const ref of refs.values())if(!ref.source){

   const exact=[...refs.values()].filter(r=>r.source&&r.name===ref.name);

   if(!ref.folder&&exact.length===1)refs.delete('|'+ref.name);

  }

  for(const ref of refs.values())knownSlot(ref);
  return {classification:classifyWorkflow(graph),refs:[...refs.values()].slice(0,350),kinds:[...kinds].filter(k=>!internals.has(k)).slice(0,350),truncated:refs.size>350||kinds.size>350};

 }

 function statusOf(ref,folders){

  if(!folders)return 'Not checked';

  const exact=items=>items.some(s=>s.replace(/\\/g,'/')===ref.name);

  if(ref.folder&&Object.hasOwn(folders,ref.folder)&&exact(folders[ref.folder]))return 'Installed';

  if(!ref.folder&&Object.values(folders).some(exact))return 'Found; folder unverified';

  if(ref.folder&&!Object.hasOwn(folders,ref.folder))return 'Folder not verified';

  return 'Missing';

 }

 const ghPart=s=>/^[A-Za-z0-9_.-]{1,100}$/.test(s)&&s!=='.'&&s!=='..';

 function gitLink(text){

  const u=new URL(text.trim());

  if(u.protocol!=='https:'||u.username||u.password||u.port||!['github.com','raw.githubusercontent.com'].includes(u.hostname))throw new Error('Paste a public GitHub repository or a GitHub JSON file link.');

  const [owner,r,...tail]=u.pathname.split('/').filter(Boolean).map(decodeURIComponent);

  const repo=(r||'').replace(/\.git$/i,'');

  if(!ghPart(owner||'')||!ghPart(repo)||tail.length>30||tail.some(x=>!x||x==='.'||x==='..'||/[\\\u0000-\u001f]/.test(x)))throw new Error('Invalid GitHub path.');

  if(u.hostname==='raw.githubusercontent.com')return {owner,repo,mode:'blob',tail};

  if(tail.length&&!['blob','tree'].includes(tail[0]))throw new Error('Use the repository page or a workflow .json link, not the releases or issues page.');

  return {owner,repo,mode:tail[0],tail:tail.slice(1)};

 }

 async function json(url,max=limit){

  const r=await fetch(url,{credentials:'omit',redirect:'error',signal:AbortSignal.timeout(12000)});

  if(!r.ok){const error=new Error(r.status===403||r.status===429?'GitHub rate limit or access restriction. You can import the JSON file instead.':'GitHub returned HTTP '+r.status+'. Check that the repository is public.');error.status=r.status;throw error}

  if(Number(r.headers.get('content-length'))>max)throw new Error('GitHub response exceeds the import limit.');

  const reader=r.body.getReader(),decoder=new TextDecoder();let bytes=0,result='';

  try{for(;;){const {value,done}=await reader.read();if(done)break;bytes+=value.length;if(bytes>max)throw new Error('GitHub response exceeds the import limit.');result+=decoder.decode(value,{stream:true})}}

  finally{await reader.cancel().catch(()=>{})}

  return JSON.parse(result+decoder.decode());

 }

 async function fromGithub(text){

  const {owner,repo,mode,tail}=gitLink(text);

  const endpoint='https://api.github.com/repos/'+owner+'/'+repo;

  if(mode==='blob'){

   const label=tail.at(-1);

   if(tail.length<2||!/\.json$/i.test(label))throw new Error('Choose a GitHub workflow .json file.');

   // Try split positions for linked files on branches containing slashes.

   for(let i=1;i<Math.min(tail.length,8);i++){

    const path=tail.slice(i).flatMap(s=>s.split('/')).map(encodeURIComponent).join('/');

    if(tail.some(s=>s.includes('/')&&s.split('/').some(p=>!p||p==='.'||p==='..')))throw new Error('Invalid GitHub path.');

    try{

     const payload=await json(endpoint+'/contents/'+path+'?ref='+encodeURIComponent(tail.slice(0,i).join('/')),limit*2);

     if(payload.type!=='file'||payload.encoding!=='base64'||typeof payload.content!=='string'||payload.size>limit)throw new Error('This file is too large for the GitHub API. Save it and import it locally.');

     const bytes=Uint8Array.from(atob(payload.content),x=>x.charCodeAt(0));

     if(bytes.length>limit)throw new Error('Workflow is too large.');

     return {label,graph:JSON.parse(new TextDecoder().decode(bytes).replace(/^\uFEFF/,''))};

    }catch(err){if(err.status!==404||i===Math.min(tail.length,8)-1)throw err}

   }

  }

  let ref=mode==='tree'?tail[0]:(await json(endpoint,500000)).default_branch;

  if(typeof ref!=='string'||!ref||ref.length>160)throw new Error('Could not find the repository branch.');

  const tree=await json(endpoint+'/git/trees/'+encodeURIComponent(ref)+'?recursive=1',8000000);

  if(!Array.isArray(tree.tree))throw new Error('Could not read the repository files.');

  const prefix=mode==='tree'&&tail.length>1?tail.slice(1).join('/')+'/':'';

  const candidates=tree.tree.filter(x=>x.type==='blob'&&['100644','100755'].includes(x.mode)&&x.size>2&&x.size<=limit&&/\.json$/i.test(x.path)&&x.path.startsWith(prefix)&&/^[a-f0-9]{40}$/.test(x.sha));

  const priority=x=>/(^|\/)(workflows?|examples?|workflows?.*\.json)/i.test(x.path)?0:1;

  candidates.sort((a,b)=>priority(a)-priority(b)||a.path.localeCompare(b.path));

  async function pick(c){

   const payload=await json(endpoint+'/git/blobs/'+c.sha,limit*2);

   if(payload.encoding!=='base64'||typeof payload.content!=='string')throw new Error('GitHub did not return JSON data.');

   return {label:c.path.split('/').at(-1),graph:JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(payload.content),x=>x.charCodeAt(0))).replace(/^\uFEFF/,''))};

  }

  if(!candidates.length)throw new Error('No JSON files found. Paste the exact workflow file link or choose a local JSON file.');

  if(candidates.length===1)return pick(candidates[0]);

  return {candidates:candidates.slice(0,150),limited:tree.truncated||candidates.length>150,pick};

 }

 const dustVariants=[

  ['9B INT8','9b-int8','dust-research-v1-9b_int8_convrot.safetensors'],

  ['9B W4A8 GPTQ','9b-w4a8','dust-research-v1-9b_w4a8_gptq.safetensors'],

  ['4B INT8','4b-int8','dust-research-v1-4b_int8_convrot.safetensors'],

  ['2B BF16','2b-bf16','dust-research-v1-2b_bf16.safetensors']

 ];

 const dustExample='https://raw.githubusercontent.com/Sandflow-ai/comfyui-dust/main/example_workflows/api/dust_text_to_glb.json';

 function dustModelSource(value){

  try{

   const url=new URL(value);

   return url.origin==='https://huggingface.co'&&!url.username&&!url.password&&!url.search&&!url.hash&&

    /^(?:\/Sandflow\/dust-research-v1-(?:comfyui|9b|4b|2b)|\/collections\/Sandflow\/dust)\/?$/i.test(url.pathname);

  }catch{return false}

 }

 function dustSource(value){

  if(dustModelSource(value))return true;

  const link=gitLink(value);

  return (link.owner+'/'+link.repo).toLowerCase()==='sandflow-ai/comfyui-dust'&&

   (!link.mode||link.mode==='blob'&&link.tail.slice(1).join('/')==='example_workflows/api/dust_text_to_glb.json');

 }

 function checkedDustBlueprint(graph,file){

  const inspected=dependencyGraph(graph);

  if(inspected.refs.length!==1||inspected.refs[0].folder!=='text_encoders'||inspected.refs[0].name!==file||

   !inspected.kinds.includes('DustGenerateText')||inspected.kinds.some(kind=>!['CLIPLoader','DustGenerateText','PreviewAny'].includes(kind)))throw new Error('Bundled Dust program-only workflow did not pass its node/weight check.');

  return graph;

 }

 function linkCatalogDependencies(refs,entries,verified=new Map()){

  const recorded=new Map();

  for(const model of entries){

   if(!model.source_verified||model.repo!=='Sandflow/dust-research-v1-comfyui'||!(/^[a-f0-9]{40}$/.test(model.revision||'')))continue;

   for(const f of model.files||[]){

    const [folder,name,...rest]=String(f.name).split('/');

    if(rest.length||folder!=='text_encoders'||!/^dust-research-v1-[a-z0-9_-]+\.safetensors$/i.test(name||'')||!/^[a-f0-9]{64}$/i.test(f.sha256||''))continue;

    const tag=folder+'|'+name,source=hf('https://huggingface.co/'+model.repo+'/resolve/'+model.revision+'/'+folder+'/'+encodeURIComponent(name));

    if(source&&Number.isSafeInteger(f.size)&&f.size>0)recorded.set(tag,{source,id:model.id,name:model.name,license:model.license,size:f.size,sha256:f.sha256,revision:model.revision});

   }

  }

  for(const ref of refs){

   const tag=ref.folder+'|'+ref.name,record=recorded.get(tag);

   if(record){ref.source=record.source;ref.model=record}

   else if(!ref.source)ref.source=verified.get(tag)||'';

  }

 }

 function matchesWorkflowModel(row,slot){

  return Boolean(slot&&typeof slot.folder==='string'&&typeof slot.name==='string'&&Array.isArray(row.refs)&&row.refs.some(ref=>ref?.folder===slot.folder&&ref?.name===slot.name));

 }

 function saved(){

  try{return (JSON.parse(localStorage.getItem(key)||'[]')||[]).filter(r=>importedName(r?.file)&&typeof r.label==='string')}catch{return []}

 }

 function upsert(data){

  const items=saved();localStorage.setItem(key,JSON.stringify([data,...items.filter(r=>r.file!==data.file)].slice(0,60)));document.dispatchEvent(new CustomEvent('studioworkflowmodelschanged'));

 }

 let iframe,ready=null,callId=0;

 const pending=new Map();

 window.addEventListener('message',event=>{

  if(event.origin!==origin||event.source!==iframe?.contentWindow)return;

  const data=event.data||{};

  if(data.type==='studio-workflow-import-ready')pending.get(0)?.resolve();

  if(data.type==='studio-workflow-import-result')pending.get(data.id)?.[data.error?'reject':'resolve'](data.error?new Error(data.error):data.result);

 });

 function requestWait(id,timeout){

  return new Promise((resolve,reject)=>{

   const finish=(callback,answer)=>{clearTimeout(timer);pending.delete(id);callback(answer)};

   const timer=setTimeout(()=>finish(reject,new Error('Creative Studio could not connect to the ComfyUI import bridge. Restart the ComfyUI backend when it is idle and retry.')),timeout);

   pending.set(id,{resolve:x=>finish(resolve,x),reject:x=>finish(reject,x)});

  });

 }

 async function connect(){

  if(!ready)ready=(async()=>{

   const response=await pywebview.api.workflow_open('workspace-comfy');

   if(response.origin!==origin)throw new Error('This importer requires the shared local ComfyUI backend.');

   iframe?.remove();

   iframe=e('iframe');iframe.hidden=true;iframe.title='Workflow importer connection';

   const waiting=requestWait(0,10000);

   iframe.src=origin+'/extensions/creative_studio_bridge/workflow_import.html';document.body.append(iframe);

   await waiting;

  })().catch(error=>{ready=null;iframe?.remove();iframe=null;throw error});

  return ready;

 }

 async function local(command,value={}){

  await connect();

  const id=++callId,waiting=requestWait(id,command==='inventory'?70000:25000);

  iframe.contentWindow.postMessage({type:'studio-workflow-import',id,command,value},origin);

  const answer=await waiting;if(answer?.error)throw new Error(answer.error);return answer;

 }

 const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));

 let activeJob=null,downloadTask=null,batchActive=null,openingWorkflow=null;

 const pendingKey='studio-pending-workflow-weight-v1';

 function pendingWeight(){

  try{

   const job=JSON.parse(localStorage.getItem(pendingKey)||'null');

   return job&&/^[A-Za-z0-9_-]{25,64}$/.test(job.id)&&typeof job.name==='string'?job:null;

  }catch{return null}

 }

 function rememberWeight(job){try{if(job)localStorage.setItem(pendingKey,JSON.stringify(job));else localStorage.removeItem(pendingKey)}catch{}}

 function markInstalled(folder,name){
  if(!folder||!filename(name))return;
  const id=folder+'|'+name,rows=saved();let changed=false;
  for(const row of rows)if((row.refs||[]).some(ref=>ref.folder===folder&&ref.name===name)){
   row.statuses={...(row.statuses||{}),[id]:'Installed'};row.checkedAt=Date.now();changed=true;
  }
  if(changed){localStorage.setItem(key,JSON.stringify(rows));document.dispatchEvent(new CustomEvent('studioworkflowmodelschanged'))}
 }
 function weightStatus(job,record){
  if(job.state==='complete')markInstalled(record.folder,record.fileName);


  downloadTask={id:'workflow-download:'+record.id,section:'workflow-download',title:record.name,status:job.state==='running'?'running':job.state==='complete'?'finished':job.state==='cancelled'?'canceled':'failed',

   message:job.message,percent:job.size?100*job.received/job.size:null,downloaded_bytes:job.received,total_download_bytes:job.size,model_download:true,started_at:record.started,

   finished_at:job.state!=='running'?Date.now()/1000:0};

  if(['complete','cancelled','not-pending'].includes(job.state)&&pendingWeight()?.id===record.id)rememberWeight(null);

 }

 async function monitorWeight(record,onUpdate){

  while(true){

   const job=await local('status',{id:record.id});

   weightStatus(job,record);

   onUpdate?.(job);

   if(job.state!=='running')return job;

   await delay(1200);

  }

 }

 async function restoreWeight(){

  const record=pendingWeight();

  if(!record||activeJob||batchActive)return;

  activeJob=record.id;

  const attempt={...record,started:Date.now()/1000};

  try{

   const job=await local('resume',{id:record.id});

   if(job.state==='not-pending'){rememberWeight(null);return}

   weightStatus(job,attempt);

   if(job.state==='running')await monitorWeight(attempt);

  }catch(error){weightStatus({state:'failed',message:'Could not resume: '+(error.message||error)},attempt)}

  finally{if(activeJob===record.id)activeJob=null}

 }

 window.studioWorkflowDownloadTask=()=>{

  if(!downloadTask||!pendingWeight()&&downloadTask.status==='failed')return null;

  return downloadTask;

 };

 window.studioRetryWorkflowDownload=restoreWeight;

 window.studioCancelWorkflowDownload=async taskId=>{

  const record=pendingWeight();

  if(!record||taskId!=='workflow-download:'+record.id)return;

  await local('cancel',{id:record.id});

  rememberWeight(null);

 };

 const resumeWhenReady=()=>setTimeout(restoreWeight,1700);

 if(window.pywebview?.api)resumeWhenReady();else window.addEventListener('pywebviewready',resumeWhenReady,{once:true});

 function button(label,click,primary=false){const b=e('button',label,primary?'primary':null);b.type='button';b.onclick=click;return b}

 function report(node,error){node.textContent=error?.message||String(error)}

 // Marketplace uses the same trusted local bridge and tracked download as the
 // existing workflow dependency importer. The copied graph never runs itself.
 async function saveMarketplaceGraph(candidate){
  const graph=graphOf(candidate.graph),serialized=JSON.stringify(graph);
  if(dependencyGraph(graph).kinds.includes('DustSand3DExecute'))throw Error('This workflow executes generated code and cannot be imported here.');
  if(new TextEncoder().encode(serialized).length>limit)throw Error('Workflow exceeds the import limit.');
  const digest=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(serialized)))).slice(0,8).map(b=>b.toString(16).padStart(2,'0')).join('');
  const base=(candidate.repo||'Publisher workflow')+' '+candidate.name.replace(/\.json$/i,'');
  const label=base.slice(0,100),file=base.replace(/[^A-Za-z0-9 _.-]/g,'-').trim().slice(0,80)+'-'+digest+'.json';
  const refs=dependencyGraph(graph);
  if(candidate.mode==='compatible')for(const ref of refs.refs)if(ref.folder===candidate.folder&&ref.name===candidate.target)ref.source=candidate.source;
  if(candidate.mode==='review-only')for(const ref of refs.refs){const source=hf(candidate.weight_sources?.[ref.name.split('/').at(-1)]);if(source&&!ref.source&&ref.folder)ref.source=source;}
  await local('save',{filename:file,graph});const row={file,label,...refs,source:candidate.source};upsert(row);return row;
 }
 window.reviewMarketplaceWorkflowDiscovery=async function(target,repo,{filesFallback=null}={}){
  if(typeof repo!=='string'||!/^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(repo)||repo.includes('..')){target.replaceChildren(e('p','Enter the exact publisher/model repository, such as owner/model.','note'));return}
  const message=e('p','Searching the model publisher for ComfyUI workflows and checking safe compatibility.','note');message.setAttribute('role','status');target.replaceChildren(message);
  let found;
  try{found=await pywebview.api.marketplace_workflow_discover(repo)}catch(error){report(message,error);if(filesFallback)target.append(button('Review model files only',filesFallback));return}
  if(!target.isConnected)return;
  target.replaceChildren(e('h3','Workflow search results'),e('p',found.reason,'note'));
  for(const item of found.workflows||[]){
   const candidate={...item,repo},card=e('article',null,'card'),status=e('p','','note');
   const graph=graphOf(item.graph),deps=dependencyGraph(graph);
   card.append(e('strong',item.name),e('p','Publisher workflow · '+deps.kinds.length+' node types · '+deps.refs.length+' detected model files','note'),e('p',deps.kinds.join(', '),'note'));
   for(const ref of deps.refs)card.append(e('p',ref.name+(ref.folder?' · '+ref.folder:''),'note'));
   const open=button('Save for dependency review',async()=>{
    if(!confirm('Save this publisher workflow for inspection? It will not run or install any custom nodes.'))return;
    open.disabled=true;try{const row=await saveMarketplaceGraph(candidate);status.textContent='Workflow saved. Review its dependencies before running.';window.studioReviewWorkflowFile=row.file;window.studioNavigate?.('custom-workflows')}catch(error){report(status,error)}finally{open.disabled=false}
   });card.append(open,status);target.append(card);
  }
  for(const item of found.compatible||[]){
   const card=e('article',null,'card'),status=e('p','','note');status.setAttribute('role','status');
   card.append(e('strong',item.name),e('p','Compatible copy of '+item.workflow+' · '+item.tensor_count+' matching tensor declarations.','note'),e('p','Only '+item.node+' changes: '+item.old_weight+' → '+item.target,'note'),e('p','Publisher '+item.repo+' · '+(item.size/1e9).toFixed(2)+' GB · License: '+item.license,'note'),e('p','Baseline: '+item.baseline+'. Generation quality is not yet tested.','note'));
   const approval=e('label'),yes=e('input');yes.type='checkbox';approval.append(yes,document.createTextNode(' I approve this workflow copy and the exact publisher model download, and accept the publisher terms.'));
   const install=button('Install compatible workflow',async()=>{
    if(!yes.checked||install.disabled)return;
    if(activeJob||batchActive){status.textContent='Another workflow dependency installation is active.';return;}
    install.disabled=true;yes.disabled=true;let ownJob=null,completed=false;
    try{
     status.textContent='Checking the approved graph, local nodes and storage.';
     const inventory=await local('inventory');const deps=dependencyGraph(graphOf(item.graph));
     if(!Array.isArray(inventory?.nodeTypes)||deps.kinds.some(kind=>!inventory.nodeTypes.includes(kind))||!Object.hasOwn(inventory?.folders||{},item.folder))throw Error('The installed ComfyUI backend does not expose every required workflow node or checkpoint slot. Nothing downloaded.');
     const plan=await local('plan',{url:item.source,folder:item.folder,name:item.target});
     if(plan.repo!==item.repo||plan.url!==item.source||plan.size!==item.size||plan.sha256!==item.sha256||plan.revision!==item.revision||String(plan.license).toLowerCase()!==String(item.license).toLowerCase()||plan.name!==item.target||plan.folder!==item.folder)throw Error('Publisher or destination changed. Nothing downloaded. Search again.');
     const previous=pendingWeight();if(activeJob||previous)throw Error('Finish or cancel the existing workflow model download first.');
     const row=await saveMarketplaceGraph(item);
     ownJob=activeJob=plan.id;const record={id:plan.id,name:item.name,folder:plan.folder,fileName:plan.name,started:Date.now()/1000};rememberWeight(record);
     try{const job=await local('start',{id:plan.id,approved:true});weightStatus(job,record)}catch(error){rememberWeight(previous);throw error}
     progress.max=item.size;progress.hidden=false;cancel.hidden=false;
     const job=await monitorWeight(record,state=>{progress.value=state.received||0;status.textContent=state.message||state.state});
     cancel.hidden=true;
     if(job.state==='complete'){completed=true;status.textContent='Installed: exact weights verified and compatible workflow saved.';{const launch=button('Open installed workflow',()=>openImported(row,launch,status));card.append(launch)}}
     else status.textContent=job.message||'Download did not complete. The saved workflow remains pending its model.';
    }catch(error){report(status,error)}finally{if(activeJob===ownJob)activeJob=null;cancel.hidden=true;yes.disabled=completed;install.disabled=completed||!yes.checked}
   },true);
   const progress=e('progress');progress.hidden=true;const cancel=button('Cancel download',async()=>{const pending=pendingWeight();if(pending)await window.studioCancelWorkflowDownload('workflow-download:'+pending.id)});cancel.hidden=true;
   install.disabled=true;yes.onchange=()=>{install.disabled=!yes.checked};card.append(approval,install,cancel,progress,status);target.append(card);
  }
  if(filesFallback)target.append(button('Review model files only',filesFallback));
 };
 window.studioReviewEditorGraph=async function(data){
  if(data.origin!==origin||!data.graph)throw Error('Only a saved shared ComfyUI graph can be reviewed for in-app dependency downloads.');
  const graph=graphOf(data.graph);
  const row=await saveMarketplaceGraph({mode:'review-only',graph,name:data.filename||'Editor workflow',repo:'CreativeStudio editor',weight_sources:{}});
  window.studioReviewWorkflowFile=row.file;window.studioInstallWorkflowFile=row.file;window.studioNavigate?.('custom-workflows');
 };
 window.studioImportedWorkflows=saved;
 // The file inventory is separate from runnable model recipes. Deduplicate exact
 // ComfyUI destination slots, retain the newest local check and catalog match.
 window.studioWorkflowModelEntries=function(catalog=[]){
  const result=new Map(),known=new Map();
  for(const model of catalog)for(const f of model.template_files||[]){
   if(f.directory&&f.destination_name)known.set(canon(f.directory)+'|'+f.destination_name,model);
  }
  for(const row of saved())for(const ref of row.refs||[]){
   if(!ref||!filename(ref.name))continue;
   const id=(ref.folder||'')+'|'+ref.name,prior=result.get(id),checked=Number(row.checkedAt)||0,
    status=row.statuses?.[id]||'Not checked';
   const candidate=ref.model?.id?catalog.find(m=>m.id===ref.model.id):known.get(id);
   const workflows=prior?.workflows||[];workflows.push({file:row.file,label:row.label});
   if(!prior||checked>prior.checked||prior.status==='Not checked'&&status!=='Not checked'){
    result.set(id,{id,name:ref.name,folder:ref.folder||'',source:hf(ref.source),status,checked,
      catalogLabel:candidate?.name||prior?.catalogLabel||'',workflows});
   }else{if(!prior.source&&ref.source)prior.source=hf(ref.source);if(candidate)prior.catalogLabel=candidate.name;}
  }
  return [...result.values()].sort((a,b)=>a.name.localeCompare(b.name));
 };
 async function openImported(row,control,notice){
  if(openingWorkflow)return;
  openingWorkflow=row.file;const label=control.textContent;control.disabled=true;control.textContent='Opening workflow...';
  control.setAttribute('aria-busy','true');
  if(notice)notice.textContent='Opening '+row.label+' in the local workflow editor...';
  try{
   // Allow the pressed-row indicator to paint before replacing the page.
   await new Promise(resolve=>requestAnimationFrame(()=>setTimeout(resolve,0)));
   window.studioNextImportedWorkflow='import:'+row.file;
   if(typeof window.studioNavigate!=='function')throw Error('The workflow editor is unavailable.');
   await window.studioNavigate('workflow-editor');
  }catch(error){if(notice)report(notice,error);window.studioNextImportedWorkflow=null;return;}
  finally{openingWorkflow=null;if(control.isConnected){control.disabled=false;control.textContent=label;control.removeAttribute('aria-busy');}}
 }

 window.studioLoadImportedWorkflow=async file=>{
  if(!importedName(file))throw Error('Invalid workflow');
  const graph=graphOf(await local('load',{filename:file}));
  // Only use a verified GameAsset namespace mapping in an editor working copy.
  // Never change the original imported file or its workflow metadata.
  if(classifyWorkflow(graph).contract==='gameasset-tex-4b'&&pywebview.api.gameasset_tex_status){
   try{
    const info=await pywebview.api.gameasset_tex_status();
    if(info.installed){
     const slots=new Map(info.files.filter(row=>row.verified&&row.slot&&row.slot!==row.filename).map(row=>[row.filename,row.slot.replace(/\//g,'\\')]));
     const replace=value=>typeof value==='string'&&slots.has(value)?slots.get(value):value;
     if(Array.isArray(graph.nodes))for(const node of graph.nodes){
      const fields={'UNETLoader':[0],'VAELoader':[0],'GameAssetTex4BEmptyConditioning':[0],'UTXGenerateTextureViewsV23':[0,2]}[node.type]||[];
      if(Array.isArray(node.widgets_values))for(const i of fields)node.widgets_values[i]=replace(node.widgets_values[i]);
     }else for(const node of Object.values(graph)){
      const fields={'UNETLoader':['unet_name'],'VAELoader':['vae_name'],'GameAssetTex4BEmptyConditioning':['empty_pos_file'],'UTXGenerateTextureViewsV23':['lora_name','decoder_name']}[node.class_type]||[];
      for(const key of fields)node.inputs[key]=replace(node.inputs[key]);
     }
    }
   }catch{}
  }
  return {origin,graph,path:'CreativeStudio/Imports/'+file,filename:file,editable:false}
 };

 window.openCustomWorkflowImports=({container=null,explicitImport=false}={})=>{

  const target=container||page;

  if(!container){

   page.dataset.kind='custom-workflows';page.hidden=false;frame.hidden=true;page.scrollTop=0;

   document.querySelector('#title').textContent='Custom Workflows';

   document.querySelector('#subtitle').textContent='Import ComfyUI graphs and review missing models';

  }

  target.replaceChildren();

  const wrap=e('section',null,'model-library studio-workflow-imports'),tabbar=e('nav',null,'library-tabs studio-horizontal-tabs'),panel=e('section',null,'card'),details=e('section',null,'card'),library=e('section',null,'card');

  const input=e('input'),file=e('input'),feedback=e('p','','note'),drop=e('div',null,'studio-workflow-drop');

  const modelSlot=container?null:window.studioPendingModelWorkflowSlot;

  if(!container)window.studioPendingModelWorkflowSlot=null;

  const handoff=container?null:window.studioPendingWorkflowSource;

  if(!container)window.studioPendingWorkflowSource=null;

  if(handoff){try{if(!dustModelSource(handoff))gitLink(handoff);input.value=handoff}catch{}}

  input.type='url';input.placeholder='Paste a supported link';input.setAttribute('aria-label','Public GitHub workflow link or official Sandflow Dust model link');

  file.type='file';file.accept='.json,application/json';file.setAttribute('aria-label','Choose a local ComfyUI workflow JSON');feedback.setAttribute('role','status');

  const sourceRow=e('div',null,'actions');

  const enter=button('Import link',()=>guard(()=>github(input.value)),true);

  input.onkeydown=event=>{if(event.key==='Enter'){event.preventDefault();enter.click()}};

  if(!explicitImport)input.onpaste=()=>setTimeout(()=>{const value=input.value.trim();if(dustModelSource(value)||/^https:\/\/(github\.com|raw\.githubusercontent\.com)\//i.test(value))guard(()=>github(value));},0);

  sourceRow.append(input,enter);drop.append(e('p','Or choose a workflow JSON file or drop it here.','note'),file);

  const formats=e('ul',null,'workflow-import-types');

  for(const [name,detail] of [

   ['GitHub repository or JSON link','Review ComfyUI workflow JSON files from the publisher.'],

   ['Official Sandflow Dust model link','Review a program-only graph. Generated Python is not run.'],

   ['Local workflow JSON','Choose or drop an exported ComfyUI .json file.']

  ]){const item=e('li');item.append(e('strong',name),e('span',detail,'note'));formats.append(item)}

  panel.append(e('h2','Import a workflow'),e('p','Choose a supported source to review before saving.','note'),formats,sourceRow,drop,

   e('p','Saving a model reference is not installing a model. Missing weight downloads have a separate approval; custom nodes never install automatically.','note'),feedback);

  tabbar.setAttribute('aria-label','Custom workflow views');

  const dust=e('section',null,'card'),dustInput=e('input'),dustStatus=e('p','','note'),dustResult=e('div');

  dustInput.type='file';dustInput.accept='.txt,.py';

  dustInput.setAttribute('aria-label','Choose saved Dust program text');

  dustStatus.setAttribute('role','status');

  const dustReview=button('Review supported geometry',()=>reviewDust(false),true);

  const dustApprox=button('Review an approximate preview',()=>reviewDust(true));

  let dustBusy=false;

  async function reviewDust(approximate){

   if(dustBusy)return;

   dustResult.replaceChildren();dustStatus.textContent='';

   const source=dustInput.files[0];

   if(!source||!source.size||source.size>18000||!/[.](txt|py)$/i.test(source.name)){

    dustStatus.textContent='Choose a saved Dust .txt or .py program up to 18 KB.';return;

   }

   dustBusy=true;dustReview.disabled=dustApprox.disabled=dustInput.disabled=true;

   try{

    const plan=await pywebview.api.dust_mesh_preview_review(await source.text(),approximate);

    if(!dust.isConnected)return;

    dustStatus.textContent=plan.mesh_parts+' editable mesh parts, '+plan.triangles+' triangles. Nothing saved yet.';

    const notes=e('ul');

    for(const note of [...plan.approximations,...plan.omissions])notes.append(e('li',note));

    const approve=button(approximate?'Accept these limitations and save approximate GLB':'Approve and save editable GLB',async()=>{

     approve.disabled=true;

     try{

      const item=await pywebview.api.dust_mesh_preview_save(plan.token,true,approximate);

      if(!dust.isConnected)return;

      const modelBox=e('div',null,'viewer-box');

      if(typeof window.studioViewer==='function')modelBox.append(window.studioViewer(item.url,false));

      const link=e('a','Open saved GLB');link.href=item.url;link.download='Dust Preview.glb';

      dustResult.replaceChildren(notes,link,modelBox);

      dustStatus.textContent='GLB saved. Source program unchanged. Not an exact CAD export or a printability check.';

     }catch(err){report(dustStatus,err)}

    },true);

    dustResult.append(notes,approve);

   }catch(err){if(dust.isConnected)report(dustStatus,err)}

   finally{dustBusy=false;dustReview.disabled=dustApprox.disabled=dustInput.disabled=false}

  }

  dustInput.onchange=()=>{dustResult.replaceChildren();dustStatus.textContent='File selected. Choose a review mode.'};

  dust.append(e('h2','Dust Mesh Preview'),e('p','Choose your saved Sandflow Dust program. CreativeStudio reads a restricted geometry subset as text. It never runs the original code. Unsupported operations are refused except for the specific omissions you can review and approve in approximate mode.','note'),

   dustInput,dustReview,dustApprox,dustStatus,dustResult);

  const views=[['Import',panel],['Saved Workflows',library],['Dependencies',details],['Dust Mesh Preview',dust]];

  let tabs=[];

  function show(view){views.forEach(([,section],i)=>{section.hidden=section!==view;tabs[i].classList.toggle('active',section===view);tabs[i].setAttribute('aria-pressed',String(section===view))})}

  tabs=views.map(([name,section])=>button(name,()=>show(section)));

  tabbar.append(...tabs);wrap.append(tabbar,...views.map(([,view])=>view));target.append(wrap);show(panel);

  let busy=false,selection=null,inventory=null;

  function canRender(){return wrap.isConnected}

  async function guard(action){

   if(busy)return;

   busy=true;enter.disabled=true;file.disabled=true;feedback.textContent='';

   try{await action()}catch(err){if(canRender())report(feedback,err)}

   finally{busy=false;enter.disabled=false;file.disabled=false}

  }

  async function add(label,inputGraph,source=''){

   const graph=graphOf(inputGraph),str=JSON.stringify(graph);

   if(dependencyGraph(graph).kinds.includes('DustSand3DExecute'))throw new Error('This workflow includes DustSand3DExecute, which runs generated code. Use the publisher repository link to import a program-only graph instead.');

   if(new TextEncoder().encode(str).length>limit)throw new Error('The workflow exceeds the 4.8 MB import limit.');

   const base=label.replace(/\.json$/i,'').replace(/[^A-Za-z0-9 _.-]/g,'-').trim().slice(0,80)||'Workflow';

   const digest=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(str)))).slice(0,8).map(b=>b.toString(16).padStart(2,'0')).join('');

   const stored=base+'-'+digest+'.json';

   const prior=saved().find(item=>item.file===stored);

   const form=e('form'),name=e('input'),caption=e('label','Workflow name'),notice=e('p',null,'note');

   name.value=prior?.label||base;name.required=true;name.maxLength=100;caption.append(name);

   notice.setAttribute('role','status');

   const save=e('button','Save and open workflow','primary');

   save.type='submit';

   const cancel=button('Cancel',()=>show(panel));

   form.append(caption,e('p','This only saves the graph. Opening it does not run it or download dependencies.','note'),save,cancel,notice);

   details.replaceChildren(e('h2','Name imported workflow'),form);show(details);

   form.onsubmit=async event=>{

    event.preventDefault();

    if(save.disabled)return;

    save.disabled=cancel.disabled=true;save.textContent='Saving workflow...';notice.textContent='Saving the workflow before opening the local editor.';

    try{

     const nameValue=window.studioWorkflowName(name.value,100);

     const row={...prior,file:stored,label:nameValue,...dependencyGraph(graph),source:source||prior?.source||''};

     await local('save',{filename:row.file,graph});

     upsert(row);

     if(canRender()){renderLibrary();await openImported(row,save,notice)}

    }catch(error){report(notice,error);name.focus()}

    finally{save.disabled=cancel.disabled=false;save.textContent='Save and open workflow'}

   };

   name.focus();name.select();

  }

  async function check(row){

   selection=row;inventory=null;render();show(details);

   const progress=e('p','Checking shared ComfyUI…','note');progress.setAttribute('role','status');details.append(progress);

   try{inventory=await local('inventory')}catch(err){report(progress,err);throw err}
   // Reinspect older saved imports with the expanded resolver. Do not execute
   // their graph, and preserve sources already recorded by earlier checks.
   try{
    const graph=graphOf(await local('load',{filename:row.file})),scanned=dependencyGraph(graph),prior=new Map(row.refs.map(ref=>[ref.folder+'|'+ref.name,ref]));
    row.classification=scanned.classification;
    row.kinds=scanned.kinds;row.truncated=scanned.truncated;
    for(const ref of scanned.refs){const old=prior.get(ref.folder+'|'+ref.name);if(old){if(!old.source&&ref.source)old.source=ref.source;if(!old.model&&ref.model)old.model=ref.model}else{row.refs.push(ref);prior.set(ref.folder+'|'+ref.name,ref)}}
    if(row.classification.contract==='gameasset-tex-4b'&&pywebview.api.gameasset_tex_plan){
     const plan=await pywebview.api.gameasset_tex_plan();
     inventory.gameassetPlan=plan;row.refs=row.refs.filter(ref=>!ref.gameassetAlias);
     for(const f of plan.files){const slot=f.folder+'|'+f.filename;let ref=prior.get(slot);if(!ref){ref={name:f.filename,folder:f.folder};row.refs.push(ref);prior.set(slot,ref)}
      ref.source='https://huggingface.co/'+f.repo+'/resolve/'+f.revision+'/'+f.name;ref.model={name:f.filename,license:f.license,size:f.size,sha256:f.sha256,revision:f.revision};ref.gameassetConflict=!!f.original_conflict;
      if(f.slot&&f.slot!==f.filename)row.refs.push({folder:f.folder,name:f.slot,source:ref.source,model:ref.model,gameassetAlias:true});
     }
    }
   }catch{}
   row.refs=row.refs.filter(ref=>ref.folder||row.refs.filter(other=>other.name===ref.name&&other.folder).length!==1);

   try{

    const entries=await pywebview.api.catalog_models(true);

    const verified=new Map();

    for(const model of entries)if(model.source_verified){

     for(const f of model.template_files||[]){

      if(!f.repo||!f.revision||!f.name||!f.destination_name||String(f.name).split('/').at(-1)!==f.destination_name)continue;

      const source=hf('https://huggingface.co/'+f.repo+'/resolve/'+encodeURIComponent(f.revision)+'/'+f.name.split('/').map(encodeURIComponent).join('/'));

      const tag=canon(f.directory)+'|'+f.destination_name;

      if(source){if(!verified.has(tag))verified.set(tag,source);else if(verified.get(tag)!==source)verified.set(tag,null)}

     }

    }

    linkCatalogDependencies(row.refs,entries,verified);

   }catch{}

   const statuses=Object.fromEntries(row.refs.map(ref=>[ref.folder+'|'+ref.name,statusOf(ref,inventory.folders)]));
   if(inventory.gameassetPlan)for(const f of inventory.gameassetPlan.files){const original=f.folder+'|'+f.filename,actual=f.folder+'|'+(f.slot||f.filename);if(actual!==original)statuses[original]='Conflicting original preserved';statuses[actual]=f.verified?'Installed':f.present?'Detected; checksum not verified':'Missing';}

   const current=saved().find(item=>item.file===row.file);

   if(current)row.label=current.label;

   const nodeStatus=Array.isArray(inventory.nodeTypes)?row.kinds.filter(kind=>!inventory.nodeTypes.includes(kind)):null;
   upsert({...row,statuses,checkedAt:Date.now(),nodeStatus});render();

   const missing=Object.values(statuses).filter(status=>status==='Missing').length;

   details.prepend(e('p',missing?'Missing '+missing+' model file'+(missing===1?'':'s')+'. Review available downloads below.':'No missing files detected. Check any unverified entries below.','note'));

   feedback.textContent=missing?'Missing '+missing+' model file'+(missing===1?'':'s')+'. Review any available downloads below.':'No missing model files detected. Check any unverified items below.';

  }

  async function github(url){

   if(!dustModelSource(url)){try{gitLink(url)}catch{throw new Error('This link is not supported. Use a public GitHub repo or workflow JSON, an official Sandflow Dust link, or choose a local JSON file.')}}

   feedback.textContent='Checking public workflow details.';

   if(dustSource(url)){

    const supplied=dustModelSource(url)?null:gitLink(url);

    const documented=await fromGithub(supplied?.mode?url:dustExample);

    if(!canRender())return;

    const original=dependencyGraph(graphOf(documented.graph));

    if(!original.kinds.includes('DustGenerateText')||!original.refs.some(ref=>ref.folder==='text_encoders'&&dustVariants.some(([, , name])=>name===ref.name)))throw new Error('Publisher example changed or no longer specifies a recognized Dust checkpoint. Nothing imported.');

    show(details);

    const options=e('select');options.setAttribute('aria-label','Dust model variant');

    for(const [name,key,file] of dustVariants)options.add(new Option(name+' | '+file,key));

    const requirement=e('p','','note');

    const update=()=>{const selected=dustVariants.find(([,key])=>key===options.value);requirement.textContent='Dependency: text_encoders/'+selected[2]+' | CC BY-NC 4.0. Dust node pack must be set up separately.'};

    options.onchange=update;update();

    const review=button('Review program-only workflow',()=>guard(async()=>{

     const [name,key,file]=dustVariants.find(([,id])=>id===options.value);

     const graph=checkedDustBlueprint(graphOf(await json('assets/workflows/dust-'+key+'-program.json')),file);

     await add('Sandflow Dust '+name+' program only',graph,url.trim());

    }),true);

    details.replaceChildren(e('h2','Official Sandflow Dust example reviewed'),e('p','The upstream GLB example executes generated Python. This importer offers a program-only version instead. No executor, nodes, or weights are installed.','note'),options,requirement,review);

    return;

   }

   const data=await fromGithub(url);

   if(!canRender())return;

   if(data.graph)return add(data.label,data.graph,url.trim());

   show(details);

   const select=e('select');select.setAttribute('aria-label','Repository workflow file');

   data.candidates.forEach((item,i)=>select.add(new Option(item.path,String(i))));

   details.replaceChildren(e('h2','Choose a workflow file'),select,button('Import selected file',()=>guard(async()=>{const chosen=await data.pick(data.candidates[Number(select.value)]);await add(chosen.label,chosen.graph,url.trim())}),true));

   feedback.textContent=data.limited?'Showing up to 150 files. Paste an exact GitHub JSON link if yours is not shown.':'Select a workflow JSON from this repository.';

  }

  async function fileChosen(f){if(!f||!/\.json$/i.test(f.name)||f.size>limit)throw new Error('Choose a ComfyUI .json file under 4.8 MB.');await add(f.name,JSON.parse((await f.text()).replace(/^\uFEFF/,'')))}

  file.onchange=()=>{const selected=file.files[0];file.value='';if(selected)guard(()=>fileChosen(selected))};

  drop.ondragover=event=>{if(event.dataTransfer.types.includes('Files')){event.preventDefault();event.dataTransfer.dropEffect='copy'}};

  drop.ondrop=event=>{event.preventDefault();const selected=event.dataTransfer.files[0];if(selected)guard(()=>fileChosen(selected))};

  function renderLibrary(){

   const rows=modelSlot?saved().filter(row=>matchesWorkflowModel(row,modelSlot)):saved();library.replaceChildren(e('h2',modelSlot?'Workflows that reference this exact model file':'Saved workflows'));

   if(modelSlot)library.append(e('p','Matching saved graph dependency: '+modelSlot.folder+'/'+modelSlot.name+'. Check runtime requirements before running.','note'));

   if(!rows.length)library.append(e('p','No imported workflows yet.','note'));

   for(const row of rows){

    const item=e('div',null,'actions'),title=e('strong',row.label);if(row.classification)item.append(e('p',row.classification.purpose+(row.classification.contract?' | Studio setup available':' | Review required before running'),'note'));

    const rename=button('Rename',()=>window.studioInlineWorkflowRename({display:title,value:row.label,

      limit:100,focus:rename,label:'Rename imported workflow',commit:name=>{

        const previous=saved().find(value=>value.file===row.file);

        if(!previous)throw Error('This saved workflow is no longer available.');

        upsert({...previous,label:name});row.label=name;title.textContent=name;

        rename.setAttribute('aria-label','Rename '+name);

      }}));

    rename.setAttribute('aria-label','Rename '+row.label);

    const notice=e('p','','note');notice.setAttribute('role','status');
    const openButton=button('Open in editor',()=>openImported(row,openButton,notice));
    const installButton=button('Install missing dependencies',()=>guard(async()=>{await check(row);await reviewMissing(row)}),true);

    for(const node of [rename,openButton])node.onkeydown=event=>{if(event.key==='F2'){event.preventDefault();rename.click()}};

    item.append(title,button('Check dependencies',()=>guard(()=>check(row))),installButton,openButton,rename,notice);library.append(item);

   }

  }

  const downloadable=ref=>!!(ref.source&&ref.folder&&/\.(safetensors|gguf)$/i.test(ref.name));
  const exactPlan=(plan,ref)=>{
   if(!plan||plan.folder!==ref.folder||plan.name!==ref.name||!hf(plan.url)||!/^[a-f0-9]{40}$/.test(plan.revision||'')||!/^[a-f0-9]{64}$/.test(plan.sha256||'')||!Number.isSafeInteger(plan.size)||plan.size<=0||!plan.repo||!plan.license)throw Error('The publisher file or destination was not verified.');
   if(ref.model&&(plan.size!==ref.model.size||plan.sha256!==ref.model.sha256||plan.revision!==ref.model.revision||String(plan.license).toLowerCase()!==String(ref.model.license).toLowerCase()))throw Error('Publisher metadata no longer matches this pinned model and license. Nothing downloaded.');
   return plan;
  };
  const samePlan=(a,b)=>['repo','url','folder','name','size','sha256','revision','license'].every(key=>a[key]===b[key]);
  async function reviewMissing(row){
   if(!inventory||selection?.file!==row.file||!canRender())return;
   if(row.classification?.contract==='gameasset-tex-4b'&&window.reviewGameAssetTexSetup){await window.reviewGameAssetTexSetup(message=>feedback.textContent=message);return}
   if(activeJob||batchActive||pendingWeight()){details.prepend(e('p','Finish, retry or cancel the previous workflow download in Tasks first.','status'));return}
   const section=e('section',null,'card workflow-missing-review'),status=e('p','Reviewing exact missing dependencies...','note');
   status.setAttribute('role','status');
   section.append(e('h3','Install missing dependencies'),status);
   details.prepend(section);show(details);
   const missing=row.refs.filter(ref=>statusOf(ref,inventory.folders)==='Missing');
   const unique=[...new Map(missing.map(ref=>[ref.folder+'|'+ref.name,ref])).values()];
   const plans=[],unresolved=[],nodeTypes=Array.isArray(inventory.nodeTypes)?inventory.nodeTypes:null;
   const missingNodes=nodeTypes?row.kinds.filter(kind=>!nodeTypes.includes(kind)):[];
   const uncertain=row.refs.filter(ref=>!['Missing','Installed'].includes(statusOf(ref,inventory.folders)));
   const cancelReview=button('Stop dependency review',()=>{cancelReview.disabled=true;stopped=true;status.textContent='Stopping dependency review...'});
   let stopped=false;
   section.append(cancelReview);
   for(const ref of unique){
    if(stopped||!section.isConnected)return;
    if(!downloadable(ref)){unresolved.push(ref.name+' - no verified weight source');continue;}
    try{
     status.textContent='Checking '+ref.name+' ('+(plans.length+unresolved.length+1)+' of '+unique.length+')...';
     const plan=exactPlan(await local('plan',{url:ref.source,folder:ref.folder,name:ref.name}),ref);
     plans.push({ref,plan});
    }catch(error){unresolved.push(ref.name+' - '+(error.message||String(error)))}
   }
   if(stopped||!section.isConnected){if(section.isConnected)status.textContent='Review canceled. Nothing downloaded.';return}
   cancelReview.remove();
   const bytes=plans.reduce((sum,{plan})=>sum+plan.size,0);
   status.textContent=plans.length?plans.length+' exact missing file'+(plans.length===1?'':'s')+' available ('+(bytes/1e9).toFixed(2)+' GB). Review before installing.':'No automatically verified missing files are available.';
   section.append(e('p','Safety review: exact publisher file, checksum, size, license and destination are checked again at transfer. Hash integrity does not establish code safety. Unverified weights and executable nodes are not installed by this batch.','note'));
   for(const {plan} of plans){
    const card=e('div',null,'workflow-dependency-plan'),link=e('a','Publisher file');
    link.href=plan.url;link.target='_blank';link.rel='noopener noreferrer';
    card.append(e('strong',plan.name),e('p',plan.folder+' | '+(plan.size/1e9).toFixed(2)+' GB | '+plan.repo+' | License: '+plan.license,'note'),link, e('p','Revision: '+plan.revision+' | SHA-256: '+plan.sha256,'note'));section.append(card);
   }
   if(unresolved.length||uncertain.length||missingNodes.length||!nodeTypes||row.truncated){
    section.append(e('h4','Still requires review'));
    for(const reason of unresolved) section.append(e('p',reason,'note'));
    for(const ref of uncertain) section.append(e('p',ref.name+' - destination or installation unverified','note'));
    if(missingNodes.length)section.append(e('p','Missing node code: '+missingNodes.join(', ')+'. Review and install the publisher node pack separately; it is executable code.','note'));
    if(!nodeTypes)section.append(e('p','Node inventory unavailable. Readiness cannot be established.','note'));
    if(row.truncated)section.append(e('p','Some dependencies exceed the inspection limit. Review them in the editor.','note'));
   }
   if(!plans.length)return;
   const assent=e('label'),agree=e('input');agree.type='checkbox';assent.append(agree,document.createTextNode(' I accept the listed publisher licenses and approve these exact downloads.'));
   const meter=e('progress'),progress=e('p','','note'),actions=e('div',null,'actions');
   meter.hidden=true;meter.max=bytes;meter.value=0;progress.setAttribute('role','status');
   const install=button('Install approved missing files',async()=>{
    if(!agree.checked||activeJob||batchActive||pendingWeight()) {progress.textContent='Another workflow download is active or not yet resolved.';return}
    install.disabled=agree.disabled=true;cancel.hidden=false;meter.hidden=false;
    const batch={cancelled:false};batchActive=batch;let completed=0,downloaded=0,problem='',ownJob=null;
    try{
     for(const item of plans){
      if(batch.cancelled){problem='Canceled by user.';break}
      progress.textContent='Rechecking '+item.plan.name+' before download...';
      // Refresh inventory before each file and request a new exact pinned plan so
      // earlier reviews do not expire during a long batch. Never replace a file.
      const fresh=await local('inventory');
      if(statusOf(item.ref,fresh.folders)==='Installed'){completed++;downloaded+=item.plan.size;meter.value=downloaded;continue}
      if(statusOf(item.ref,fresh.folders)!=='Missing')throw Error('Destination is no longer verified for '+item.ref.name);
      const current=exactPlan(await local('plan',{url:item.plan.url,folder:item.ref.folder,name:item.ref.name}),item.ref);
      if(!samePlan(current,item.plan))throw Error('Publisher metadata changed for '+item.ref.name+'. Review the files again.');
      if(batch.cancelled){problem='Canceled by user.';break}
      ownJob=activeJob=current.id;
      const record={id:current.id,name:item.ref.name,folder:current.folder,fileName:current.name,started:Date.now()/1000};rememberWeight(record);
      try{const started=await local('start',{id:current.id,approved:true});weightStatus(started,record);if(batch.cancelled&&started.state==='running')await local('cancel',{id:current.id})}catch(error){if(!pendingWeight())rememberWeight(null);throw error}
      const job=await monitorWeight(record,value=>{
       meter.value=downloaded+Math.min(current.size,value.received||0);
       progress.textContent='File '+(completed+1)+' of '+plans.length+': '+item.ref.name+' | '+(Number(value.received||0)/1e9).toFixed(2)+' / '+(current.size/1e9).toFixed(2)+' GB | '+(value.message||value.state);
      });
      if(activeJob===ownJob)activeJob=null;ownJob=null;
      if(job.state!=='complete'){problem=job.message||'Download did not complete.';break}
      completed++;downloaded+=current.size;meter.value=downloaded;
      if(batch.cancelled){problem='Canceled by user.';break}
     }
    }catch(error){problem=error.message||String(error)}
    finally{
     if(activeJob===ownJob)activeJob=null;
     if(batchActive===batch)batchActive=null;
     cancel.hidden=true;cancel.disabled=false;
     if(canRender()&&selection?.file===row.file){
      try{await check(row)}catch(error){problem=(problem?problem+' ':'')+'Dependency refresh failed: '+(error.message||String(error))}
      const outcome=completed+' of '+plans.length+' reviewed files present. '+(problem|| (unresolved.length||uncertain.length||missingNodes.length||!nodeTypes||row.truncated?'Other dependencies still need review.':'All reviewed files installed. Generation has not been tested.'));
      if(canRender()&&selection?.file===row.file)details.prepend(e('p',outcome,'status'));
     }
    }
   },true);
   const cancel=button('Cancel remaining downloads',async()=>{if(!batchActive)return;batchActive.cancelled=true;cancel.disabled=true;progress.textContent='Stopping after the active transfer...';if(activeJob){try{await window.studioCancelWorkflowDownload('workflow-download:'+activeJob)}catch(error){report(progress,error)}}});
   cancel.hidden=true;install.disabled=true;agree.onchange=()=>install.disabled=!agree.checked;
   actions.append(install,cancel);section.append(assent,actions,meter,progress);
  }
  async function review(ref,target){

   target.replaceChildren(e('p','Verifying publisher file and checking storage…','note'));

   try{

    const plan=exactPlan(await local('plan',{url:ref.source,folder:ref.folder,name:ref.name}),ref);

    const prompt=e('p','Download '+(plan.size/1e9).toFixed(2)+' GB from '+plan.repo+' into ComfyUI → '+plan.folder+'?');

    const label=e('label'),yes=e('input');yes.type='checkbox';label.append(yes,document.createTextNode(' I accept the publisher’s terms and approve downloading this file.'));

    const link=e('a','Publisher: '+plan.license);link.href='https://huggingface.co/'+plan.repo;link.target='_blank';link.rel='noopener noreferrer';

    const status=e('p','','note'),progress=e('progress');progress.max=plan.size;progress.value=0;progress.hidden=true;

    status.setAttribute('role','status');

    const start=button('Download model',async()=>{

     start.disabled=true;

     try{

      if(activeJob||batchActive||pendingWeight())throw new Error('Finish, retry or cancel the existing workflow model download first.');

      activeJob=plan.id;

      const record={id:plan.id,name:ref.name,folder:plan.folder,fileName:plan.name,started:Date.now()/1000};

      const previous=pendingWeight();

      rememberWeight(record);

      try{const job=await local('start',{id:plan.id,approved:yes.checked});weightStatus(job,record)}

      catch(error){rememberWeight(previous);throw error}

      progress.hidden=false;cancel.hidden=false;

      const job=await monitorWeight(record,value=>{

       progress.value=value.received;

       status.textContent=value.state==='running'?'Downloading '+(value.received/1e9).toFixed(2)+' of '+(value.size/1e9).toFixed(2)+' GB…':value.message;

      });

      cancel.hidden=true;

      if(job.state==='complete'&&canRender()&&details.contains(target)&&selection)await check(selection);

     }catch(err){report(status,err);start.disabled=!yes.checked}

     finally{if(activeJob===plan.id)activeJob=null}

    },true);

    start.disabled=true;yes.onchange=()=>{start.disabled=!yes.checked||activeJob===plan.id};

    const cancel=button('Cancel download',async()=>{try{await window.studioCancelWorkflowDownload('workflow-download:'+plan.id);cancel.disabled=true;status.textContent='Cancelling…'}catch(err){report(status,err)}});cancel.hidden=true;

    target.replaceChildren(prompt,link,e('div',null,'actions'),status,progress);

    target.children[2].append(label,start,cancel);

   }catch(err){target.replaceChildren(e('p',err.message||String(err),'note'),button('Review again',()=>review(ref,target)))}

  }

  function render(){

   if(!selection||!canRender())return;

   details.replaceChildren(e('h2',selection.label),e('p','Model dependencies','eyebrow'));
   if(selection.classification){details.append(e('p',selection.classification.purpose+(selection.classification.contract?' | Dedicated Studio setup available':' | Imported graph; execution review required.'),'note'));if(selection.classification.contract==='gameasset-tex-4b'&&window.reviewGameAssetTexSetup)details.append(button('Review GameAsset-Tex setup',()=>window.reviewGameAssetTexSetup(message=>feedback.textContent=message),true));}

   if(!selection.refs.length)details.append(e('p','No model filenames were detected. Dynamic or custom loaders may still have requirements.','note'));

   for(const ref of selection.refs){

    const savedStatus=saved().find(item=>item.file===selection.file)?.statuses?.[ref.folder+'|'+ref.name];const state=inventory?.gameassetPlan?(savedStatus||statusOf(ref,inventory?.folders)):statusOf(ref,inventory?.folders),card=e('article',null,'card'),actions=e('div',null,'actions'),target=e('div');

    card.append(e('strong',ref.name),e('p',state+(ref.folder?' · '+ref.folder:''),'note'),actions,target);

    if(ref.model)card.append(e('p',ref.model.name+' | License: '+(ref.model.license||'not listed'),'note'));

    if(ref.model?.id)actions.append(button('Save model reference to Models',async()=>{try{target.textContent=await pywebview.api.chat_model_reference_save(ref.model.id,true)}catch(err){report(target,err)}}));

    if(!selection.classification?.contract&&ref.source&&ref.folder&&state==='Missing'&&/\.(safetensors|gguf)$/i.test(ref.name))actions.append(button('Review download',()=>review(ref,target)));

    if(state==='Missing'&&!ref.source)card.append(e('p','No verified publisher link in the workflow. Check the workflow’s documentation or Manage Models.','note'));

    if(ref.source&&state!=='Installed'){const link=e('a','View publisher file');link.href=ref.source;link.target='_blank';link.rel='noopener noreferrer';actions.append(link)}

    details.append(card);

   }

    if(inventory){const batch=button('Install missing dependencies',()=>guard(()=>reviewMissing(selection)),true);details.insertBefore(batch,details.children[2]||null);}

   if(inventory?.nodeTypes){

    const names=new Set(inventory.nodeTypes),missing=selection.kinds.filter(k=>!names.has(k));

    if(missing.length)details.append(e('h3','Nodes unavailable in shared ComfyUI'),e('p',missing.join(', '),'note'),e('p','Custom nodes can run code. This importer never installs them automatically.','note'));

   }else if(inventory)details.append(e('p','The runtime did not provide a custom node list.','note'));

   if(selection.truncated)details.append(e('p','This graph exceeded the dependency preview limit. Review the remaining entries in ComfyUI.','note'));

  }

  details.append(e('h2','Workflow dependencies'),e('p','Import a workflow or check a saved workflow to see its model files.','note'));

  renderLibrary();

  if(modelSlot){renderLibrary();show(library)}

  const jump=window.studioReviewWorkflowFile;window.studioReviewWorkflowFile=null;

  if(jump){const row=saved().find(item=>item.file===jump);const install=window.studioInstallWorkflowFile===jump;window.studioInstallWorkflowFile=null;if(row)guard(async()=>{await check(row);if(install)await reviewMissing(row)})}

 };

 window.studioWorkflowImports={graphOf,dependencyGraph,statusOf,gitLink,fromGithub,dustSource,checkedDustBlueprint,linkCatalogDependencies,matchesWorkflowModel};

})();

