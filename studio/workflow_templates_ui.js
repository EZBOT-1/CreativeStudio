/* Reuse snapshots of the local canvas. Imported ComfyUI graphs keep their existing editor. */
(() => {
 const e=(tag,text,cls)=>{const node=document.createElement(tag);if(text!=null)node.textContent=text;if(cls)node.className=cls;return node};
 const token=/\{\{([A-Za-z][A-Za-z0-9_]{0,31})\}\}/g;
 function planDetails(steps,open=false){
   const detail=e('details'),list=e('ol'),indexes=new Map(steps.map((row,index)=>[row.id,index+1]));
   detail.open=open;detail.append(e('summary','Review ordered plan'),list);
   for(const step of steps){
     const item=e('li',step.label+' → '+step.output_type);
     if(step.input_from) item.append(e('span',' (uses step '+indexes.get(step.input_from)+')'));
     if(step.prompt) item.append(e('p',step.prompt,'note'));
     const models=Object.values(step.models||{}).filter(value=>typeof value==='string');
     if(models.length)item.append(e('p',models.join(' · '),'note'));
     list.append(item);
   }
   return detail;
 }
 const validAsset=value=>typeof value==='string'&&/^generated\//.test(value)&&!value.split('/').includes('..');
 function label(name,control){const out=e('label',name);out.append(control);return out}
 function button(name,click){const out=e('button',name);out.type='button';out.onclick=click;return out}
 window.studioSaveWorkflowTemplate=(workflow)=>{
   const dialog=e('dialog',null,'studio-dialog'),form=e('form'),name=e('input'),notice=e('p',null,'status');
   notice.setAttribute('role','status');
   name.value=workflow.name;name.required=true;name.maxLength=100;
   const variableNames=[...new Set(workflow.nodes.filter(n=>n.kind==='prompt')
       .flatMap(n=>[...(n.text||'').matchAll(token)].map(match=>match[1])))];
   const fields=[];
   form.append(e('h2','Save reusable template'),e('p','Write {{variable}} in a Prompt step to supply different values each run. Use explicit installed models in the AI steps.','note'),label('Template name',name));
   for(const key of variableNames){
     const kind=e('select'),alias=e('input');alias.value=key;alias.required=true;alias.maxLength=64;
     for(const [v,text] of [['text','Text'],['integer','Integer'],['boolean','True / false']])kind.add(new Option(text,v));
     fields.push({key,kind,alias});
     const row=e('div',null,'actions');row.append(label(key+' type',kind),label(key+' label',alias));form.append(row);
   }
   const save=e('button','Save template','primary'),close=button('Cancel',()=>dialog.close());
   const actions=e('div',null,'actions');actions.append(save,close);form.append(actions,notice);
   form.onsubmit=async event=>{
     event.preventDefault();save.disabled=true;
     try{
       const result=await pywebview.api.workflow_template_save(window.studioWorkflowName(name.value,100),workflow.nodes,workflow.edges,
                                                          fields.map(({key,kind,alias})=>({name:key,type:kind.value,label:alias.value})));
       dialog.close();window.studioOpenWorkflowTemplates(result.id);
     }catch(error){notice.textContent=String(error)}
     finally{save.disabled=false}
   };
   dialog.append(form);document.body.append(dialog);
   dialog.addEventListener('close',()=>dialog.remove(),{once:true});dialog.showModal();name.focus();
 };
 window.mountWorkflowTemplates=async(host,initial)=>{
   const view=e('section',null,'workflow-template-studio'),header=e('div',null,'actions');
   const nav=e('nav',null,'library-tabs studio-horizontal-tabs'),body=e('section',null,'card'),runs=e('section',null,'card'),live=e('p',null,'status');
   const select=e('select'),fields=e('div'),dependencies=e('div'),start=button('Run template',run);
   const inspect=button('Check dependencies',check),controls=e('div',null,'actions');
   const templateLabel=e('strong'),rename=button('Rename template',renameTemplate);
   const selectedTemplate=e('div',null,'actions');selectedTemplate.append(templateLabel,rename);selectedTemplate.hidden=true;
   let current=null,inputs=[],last=null,running=false,syncing=false,focusedRun=null;
   const alive=()=>view.isConnected;
   live.setAttribute('role','status');
   select.setAttribute('aria-label','Saved workflow templates');
   inspect.disabled=start.disabled=true;
   const templates=button('Templates',()=>show('templates')),history=button('Run history',()=>show('history'));
   nav.setAttribute('aria-label','Workflow template modes');nav.append(templates,history);
   header.append(select,button('Back to canvas',()=>window.studioOpenLocalWorkflowCanvas()));
   controls.append(inspect,start);
   body.append(e('h2','Reusable workflow templates'),e('p','Open a local canvas workflow and use Save as template. Template variables change Prompt text. Reviewed prompts and checkpoint outputs are saved locally so an interrupted run can be resumed.','note'),header,selectedTemplate,fields,controls,dependencies);
   view.append(e('h1','Workflow Studio'),nav,body,runs,live);host.append(view);
   function show(mode){
     body.hidden=mode!=='templates';runs.hidden=mode!=='history';
     templates.classList.toggle('active',!body.hidden);history.classList.toggle('active',!runs.hidden);
     templates.setAttribute('aria-pressed',String(!body.hidden));history.setAttribute('aria-pressed',String(!runs.hidden));
     if(!runs.hidden)void refresh();
   }
   show('templates');
   function stale(){last=null;dependencies.replaceChildren();start.disabled=true}
   function collect(){
     return Object.fromEntries(inputs.map(({schema,input})=>{
       if(!input.checkValidity()||(schema.type==='text'&&!input.value.trim()))throw Error('Fill in '+schema.label+'.');
       return [schema.name,schema.type==='boolean'?input.checked:schema.type==='integer'?Number(input.value):input.value]
     }))
   }
   async function load(id){
     current=null;selectedTemplate.hidden=true;inputs=[];fields.replaceChildren();stale();inspect.disabled=true;
     if(!id)return;
     try{
       const row=await pywebview.api.workflow_template_view(id);if(!alive()||select.value!==id)return;
       current=row.id;templateLabel.textContent=row.name;selectedTemplate.hidden=false;
       for(const schema of row.variables){
         const input=e('input');
         if(schema.type==='boolean')input.type='checkbox';
         else if(schema.type==='integer'){input.type='number';input.min=-2147483648;input.max=2147483647;input.step=1;input.required=true}
         else {input.type='text';input.maxLength=800;input.required=true}
         input.oninput=stale;inputs.push({schema,input});fields.append(label(schema.label,input));
       }
       if(!inputs.length)fields.append(e('p','This template has no variables.','note'));
       inspect.disabled=false;live.textContent='Check the local model dependencies before running.';
     }catch(error){live.textContent=String(error)}
   }
   function renameTemplate(){
     if(!current||!templateLabel.isConnected)return;
     const id=current;select.disabled=true;rename.disabled=true;
     window.studioInlineWorkflowRename({display:templateLabel,value:templateLabel.textContent,limit:100,
       label:'Template name',commit:async name=>{
         const row=await pywebview.api.workflow_template_rename(id,name);
         const option=Array.from(select.options).find(option=>option.value===id);
         if(option)option.textContent=row.name;
         if(id===current)templateLabel.textContent=row.name;
       },focus:rename,done:()=>{select.disabled=false;rename.disabled=false;rename.focus()}});
   }
   select.onkeydown=event=>{if(event.key==='F2'&&current){event.preventDefault();renameTemplate()}};
   select.onchange=()=>load(select.value);
   async function check(){
     if(!current||syncing)return;
     syncing=true;inspect.disabled=true;start.disabled=true;
     try{
       stale();const id=current,values=collect();
       const result=await pywebview.api.workflow_template_validate(id,values);
       if(id!==current||JSON.stringify(collect())!==JSON.stringify(values))return;
       const list=e('ul');for(const row of result.dependencies)list.append(e('li',row.label+' · '+(row.model||'No model')+' · '+row.state));
       dependencies.append(planDetails(result.steps,true),list);last=result.ready?{id,values,review:result.review}:null;
       live.textContent=result.ready?'Ready for an explicit local run.':'Resolve the listed dependencies in the original canvas and save a new template.';
     }catch(error){live.textContent=String(error)}
     finally{syncing=false;inspect.disabled=!current;start.disabled=!last||running}
   }
   async function run(){
     if(!last||running)return;
     const {id,values,review}=last;start.disabled=true;
     try{
       const reply=await pywebview.api.workflow_template_start(id,values,true,review);
       live.textContent='Workflow submitted to the existing local runner.';
       focusedRun=reply.id;running=true;show('history');await refresh();
     }catch(error){live.textContent=String(error);start.disabled=!last}
   }
   function renderHistory(data){
     runs.replaceChildren(e('h2','Workflow run history'));
     if(!data.length){runs.append(e('p','Runs from reusable templates appear here after you explicitly start one.','note'));return}
     for(const row of data){
       const card=e('article',null,'card'),heading=e('strong',row.name),line=e('p',row.status+' · '+new Date(row.created_at*1000).toLocaleString(),'note');
       card.append(heading,line);
       if(row.review_steps)card.append(planDetails(row.review_steps));
       if(row.resume_available){
         card.append(button('Resume remaining steps',async event=>{
           if(running)return;
           const control=event.currentTarget;control.disabled=true;
           try{
             const reply=await pywebview.api.workflow_template_resume(row.id,row.attempt,true);
             focusedRun=reply.id;running=true;await refresh();
           }catch(error){live.textContent=String(error);control.disabled=false}
         }));
       }
       if(row.status==='Running')card.append(button('Cancel workflow',async()=>{try{await pywebview.api.workflow_template_cancel(row.id);await refresh()}catch(error){live.textContent=String(error)}}));
       for(const step of row.steps||[]){
         const label=e('div',step.kind+' · '+step.status);
         if(validAsset(step.asset)){
           label.append(' ',button('Open saved output',async()=>{try{await pywebview.api.chat_open_generated(step.asset)}catch(error){live.textContent=String(error)}}));
           label.append(' ',studioSaveButton(step.asset,step.asset.split('/').at(-1),message=>live.textContent=message));
         }
         card.append(label);
       }
       runs.append(card);
     }
   }
   let signature='';
   async function refresh(){
     if(!alive())return;
     try{
       const data=await pywebview.api.workflow_template_runs();
       if(!alive())return;
       const active=data.find(row=>row.id===focusedRun);
       running=data.some(row=>['Running','Recording result'].includes(row.status));
       if(active&&!running){live.textContent='Workflow '+active.status.toLowerCase()+'.';focusedRun=null}
       start.disabled=!last||running;
       const next=JSON.stringify(data);if(next!==signature){signature=next;renderHistory(data)}
     }catch(error){live.textContent=String(error)}
   }
   try{
     const existing=await pywebview.api.workflow_template_list();
     select.replaceChildren(new Option('Choose a saved template',''));
     for(const row of existing)select.add(new Option(row.name,row.id));
     if(initial&&existing.some(x=>x.id===initial)){select.value=initial;await load(initial)}
     await refresh();
   }catch(error){live.textContent=String(error)}
   const watch=setInterval(()=>{if(alive())void refresh();else clearInterval(watch)},1000);
 };
})();
