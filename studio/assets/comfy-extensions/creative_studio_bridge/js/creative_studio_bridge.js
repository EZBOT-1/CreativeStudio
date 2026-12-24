import { app } from '../../scripts/app.js';

const studioOrigins = ['http://127.0.0.1:17862','http://127.0.0.1:17863'];
app.registerExtension({
 name: 'CreativeStudio.WorkflowEditor',
 setup(){
  if(window.parent===window)return;
  window.addEventListener('message',async event=>{
   if(!studioOrigins.includes(event.origin)||event.source!==window.parent)return;
   if(event.data?.type==='creative-studio-workflow-save'){
    const {request}=event.data;
    try{
     const graph=await app.graphToPrompt();
     window.parent.postMessage({type:'creative-studio-workflow-save-result',request,visual:graph.workflow,prompt:graph.output},event.origin);
    }catch(error){window.parent.postMessage({type:'creative-studio-workflow-error',request,error:String(error)},event.origin)}
    return;
   }
   if(event.data?.type!=='creative-studio-workflow')return;
   const {graph,path,request}=event.data;
   if(!graph||typeof path!=='string'||!path.startsWith('CreativeStudio/'))return;
   try{
    const apiGraph=app.isApiJson(graph)?graph:app.isApiJson(graph.prompt)?graph.prompt:null;
    if(apiGraph){
     const original=JSON.stringify(graph);
     // Older importers expect numeric root IDs. Keep every input link mapped.
     const keys=Object.keys(apiGraph);
     let next=Math.max(0,...keys.filter(id=>/^\d+$/.test(id)).map(Number));
     const ids=new Map(keys.map(id=>[id,/^\d+$/.test(id)?id:String(++next)]));
     const prompt=Object.fromEntries(Object.entries(apiGraph).map(([id,node])=>[
      ids.get(id),{...node,inputs:Object.fromEntries(Object.entries(node.inputs).map(([key,value])=>[
       key,Array.isArray(value)&&value.length===2&&ids.has(String(value[0]))&&Number.isInteger(value[1])
        ?[ids.get(String(value[0])),value[1]]:value
      ]))}
     ]));
     await app.loadApiJson(prompt,path);
     const visual=app.rootGraph.serialize();
     if(!Array.isArray(visual.nodes)||!visual.nodes.length)throw new Error('The API graph did not create editable nodes.');
     const url='/api/userdata/'+encodeURIComponent('workflows/'+path);
     const existing=await fetch(url);
     const missing=existing.status===404;
     // Convert old API-only drafts in place. Preserve any edits saved as a canvas.
     if(missing||(existing.ok&&JSON.stringify(await existing.json())===original)){
      const saved=await fetch(url+'?overwrite='+String(!missing),{
       method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(visual)
      });
      if(!saved.ok&&saved.status!==409)throw new Error('Could not save the editable workflow.');
     }
    }else{
     if(!Array.isArray(graph.nodes))throw new Error('This file has no editable workflow nodes.');
     const canvas=structuredClone(graph);
     if(canvas.links==null)canvas.links=[];
     else if(!Array.isArray(canvas.links)){
      const links=Object.values(canvas.links);
      canvas.links=Number(canvas.version)>=1?links:links.map(link=>Array.isArray(link)?link:[
       link.id,link.origin_id,link.origin_slot,link.target_id,link.target_slot,link.type
      ]);
     }
     const opened=await app.loadGraphData(canvas,true,true,path);
     if(opened===false)throw new Error('ComfyUI rejected the workflow data.');
    }
    window.parent.postMessage({type:'creative-studio-workflow-loaded',request},event.origin);
   }catch(error){
    window.parent.postMessage({type:'creative-studio-workflow-error',request,error:String(error)},event.origin);
   }
  });
  for(const origin of studioOrigins)window.parent.postMessage({type:'creative-studio-workflow-ready'},origin);
 }
});
