(() => {
 const e=(tag,text,cls)=>{const node=document.createElement(tag);if(text!=null)node.textContent=text;if(cls)node.className=cls;return node};
 const active=row=>row.status==='queued'||row.status==='running';
 const labels={queued:'Queued',running:'Running',finished:'Completed',failed:'Failed',canceled:'Canceled'};
 const time=seconds=>new Date(seconds*1000).toLocaleString([], {month:'short',day:'numeric',hour:'numeric',minute:'2-digit'});
 let root=null,list=null,summary=null,clear=null,notice=null,filter='All',busy=false,clearing=false,rows=[],signature=null;
 function render(){
  if(!root?.isConnected)return;
  const running=rows.filter(active).length;
  summary.textContent=running?running+' active or queued':'No active jobs';
  clear.disabled=clearing||!rows.some(row=>!active(row));
  const visible=rows.filter(row=>filter==='All'||filter==='Active'&&active(row)||filter==='History'&&!active(row));
  const cards=visible.map(row=>{
   const card=e('article',null,'task-row'),heading=e('div',null,'task-heading');
   heading.append(e('strong',row.title),e('span',labels[row.status]||row.status,'task-tag '+row.status));
   const meta=[row.client||'MCP client',row.started_at?time(row.started_at):''].filter(Boolean);
   card.append(heading,e('div',meta.join(' · '),'task-facts'));
   if(row.message)card.append(e('p',row.message));
   if(active(row)){
    const pct=studioProgressPercent(row.percent);
    const bar=e('progress');bar.max=100;bar.setAttribute('aria-label',row.title+' progress');
    studioSetProgress(bar,pct);card.append(studioProgressTrack(bar));
    const facts=[row.stage,pct==null?null:Math.round(pct)+'%',Number.isFinite(row.eta)&&row.eta>0?'About '+Math.max(1,Math.ceil(row.eta))+' s remaining':null].filter(Boolean);
    if(facts.length)card.append(e('div',facts.join(' · '),'task-facts'));
   }else if(row.output)card.append(e('div','Output: '+row.output,'task-facts'));
   if(row.status==='failed'&&row.message){
    const copy=e('button','Copy error');
    copy.onclick=()=>window.copyStudioError(row.message,copy);card.append(copy);
   }
   return card;
  });
  list.replaceChildren(...(cards.length?cards:[e('p',filter==='All'?'No MCP jobs yet. Jobs appear here when a connected assistant starts a Creative Studio workflow.':'No '+(filter==='Active'?'active':'past')+' MCP jobs.','note')]));
 }
 async function refresh(){
  if(!root?.isConnected||busy||clearing||!window.pywebview?.api)return;
  const current=root;
  busy=true;
  try{
   const next=await window.pywebview.api.mcp_tasks();
   if(root!==current||!current.isConnected||clearing)return;
   const state=JSON.stringify(next);
   if(state!==signature){rows=next;signature=state;render()}
  }catch{
   if(current===root&&root.isConnected){
    signature=null;summary.textContent='Could not load MCP activity. Retrying…';
   }
  }finally{busy=false}
 }
 async function connectMcp(rootNode,section){
  const note=e('p','Looking for the local MCP server...','note');note.setAttribute('role','status');
  section.append(e('summary','Connect MCP'),note);
  let found;
  try{found=await window.pywebview?.api?.mcp_connect_info()}catch{}
  if(!rootNode.isConnected)return;
  const path=found?.executable;
  if(!found?.available||typeof path!=='string'||!path){
   note.textContent='MCP server not found beside this copy of Creative Studio. Open the full installed or portable app.';
   return;
  }
  const argument='"'+path.replace(/[\x60$"\u201c\u201d]/g,c=>String.fromCharCode(96)+c)+'"';
  note.textContent='Paste one command into PowerShell on this Windows PC with the matching CLI installed. Nothing is registered until you run it.';
  for(const [name,add,listCommand] of [
   ['Codex CLI','codex mcp add creative-studio -- ','codex mcp list'],
   ['Claude Code','claude mcp add --transport stdio --scope user creative-studio -- ','claude mcp list']
  ]){
   const item=e('div',null,'mcp-connect-client'),command=e('code',add+argument);
   Object.assign(command.style,{whiteSpace:'pre-wrap',overflowWrap:'anywhere',userSelect:'text'});
   const pre=e('pre');Object.assign(pre.style,{whiteSpace:'pre-wrap',overflowWrap:'anywhere'});pre.append(command);
   const copy=e('button','Copy '+name+' command');copy.type='button';
   const result=e('p','','note');result.setAttribute('role','status');
   copy.onclick=async()=>{
    try{await navigator.clipboard.writeText(command.textContent);result.textContent='Command copied.'}
    catch{
     const selection=window.getSelection(),range=document.createRange();range.selectNodeContents(command);
     selection.removeAllRanges();selection.addRange(range);
     result.textContent='Command selected. Press Ctrl+C to copy it.';
    }
   };
   item.append(e('h3',name),pre,copy,e('p','To verify: '+listCommand,'note'),result);
   section.append(item);
  }
  section.append(e('p','Open a new assistant session after adding the server. No token is needed for this local stdio connection.','note'));
 }
 window.mountStudioMcp=rootNode=>{
  root=rootNode;rows=[];signature=null;filter='All';
  const filters=e('div',null,'actions task-filters mcp-job-controls');
  Object.assign(filters.style,{display:'flex',flexWrap:'wrap',justifyContent:'flex-start',alignItems:'center'});
  clear=e('button','Clear MCP history');clear.type='button';clear.disabled=true;
  notice=e('p','','note');notice.setAttribute('role','status');
  clear.onclick=async()=>{
   if(clearing)return;
   const current=root;
   clearing=true;clear.disabled=true;
   try{
    const count=await window.pywebview.api.mcp_clear_finished();
    if(root!==current||!current.isConnected)return;
    rows=rows.filter(active);signature=null;
    notice.textContent=count?'Cleared '+count+' finished MCP job'+(count===1?'':'s')+' from this view.':'No finished MCP jobs to clear.';
   }catch{
    if(root===current&&current.isConnected)notice.textContent='Could not clear MCP history.';
   }finally{
    clearing=false;
    if(root===current&&current.isConnected){render();void refresh()}
   }
  };
  summary=e('p','Loading MCP jobs…','note');summary.setAttribute('role','status');
  list=e('div',null,'mcp-job-list');
  for(const name of ['All','Active','History']){
   const button=e('button',name);
   button.setAttribute('aria-pressed',String(name===filter));
   button.onclick=()=>{filter=name;for(const item of filters.querySelectorAll('[aria-pressed]'))item.setAttribute('aria-pressed',String(item===button));render()};
   filters.append(button);
  }
  filters.append(clear);
  root.append(e('h2','MCP jobs'),e('p','See work submitted by other assistants through Creative Studio’s MCP connection. Cancel a job from the assistant that started it.','note'),summary,filters,e('p','Clearing only hides finished MCP entries here. Active jobs and saved files stay.','note'),notice,list);
  const connection=e('details',null,'mcp-connect');
  root.append(connection);void connectMcp(root,connection);
  void refresh();
 };
 setInterval(refresh,1000);
})();
