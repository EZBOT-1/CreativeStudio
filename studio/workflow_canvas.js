(() => {
  'use strict';
  const storageKey='studio-custom-workflows-v1';
  const svgNS='http://www.w3.org/2000/svg';
  window.studioWorkflowName=(value,limit)=>{
    const name=value.trim();
    if(!name||name.length>limit||/[\u0000-\u001f\u007f]/.test(name))
      throw Error('Enter a workflow name between 1 and '+limit+' characters.');
    return name;
  };
  window.studioInlineWorkflowRename=({display,value,limit,commit,done,focus=display,label='Rename workflow'})=>{
    if(!display?.isConnected)return;
    const shell=document.createElement('span'),input=document.createElement('input'),feedback=document.createElement('span');
    let pending=false;
    shell.className='workflow-inline-rename';shell.style.cssText='flex:1;min-width:0;display:flex;flex-direction:column';
    input.type='text';input.value=value;input.maxLength=limit;
    input.style.cssText='width:100%;min-width:0;box-sizing:border-box';
    input.title='Enter to save \u00b7 Escape to cancel';input.setAttribute('aria-label',label);
    feedback.setAttribute('role','status');feedback.className='note';feedback.hidden=true;
    function restore(){
      if(!shell.isConnected)return;
      shell.replaceWith(display);done?.();focus?.focus();
    }
    input.onkeydown=async event=>{
      if(event.isComposing)return;
      if(event.key!=='Enter'&&event.key!=='Escape')return;
      event.preventDefault();event.stopPropagation();
      if(pending)return;
      if(event.key==='Escape'){restore();return}
      try{
        const name=window.studioWorkflowName(input.value,limit);
        pending=true;input.readOnly=true;
        if(name!==value)await commit(name);
        restore();
      }catch(error){
        feedback.textContent=error?.message||String(error);feedback.hidden=false;
        input.focus();
      }finally{pending=false;input.readOnly=false}
    };
    shell.append(input,feedback);display.replaceWith(shell);input.focus();input.select();
  };

  // Persist only known row IDs, never route names, paths, or external drag data.
  window.studioSidebarOrder=(key,ids)=>{
    let saved=[];try{saved=JSON.parse(localStorage.getItem(key)||'[]')}catch{}
    const known=new Set(ids),ordered=[];
    if(Array.isArray(saved))for(const item of saved)if(typeof item==='string'&&known.has(item)){ordered.push(item);known.delete(item)}
    return [...ordered,...ids.filter(item=>known.has(item))];
  };
  window.studioSidebarReorder=({rows,onMove})=>{
    if(rows.length<2)return;
    let active=null,blockClickUntil=0;
    const clear=()=>{for(const {row} of rows){row.classList.remove('studio-reorder-before','studio-reorder-after','studio-reorder-dragging')}active=null};
    const orderedRows=()=>[...rows].sort((a,b)=>a.row===b.row?0:(a.row.compareDocumentPosition(b.row)&Node.DOCUMENT_POSITION_FOLLOWING?-1:1));
    const move=(from,to,after)=>{
      const order=orderedRows().map(item=>item.id);
      const old=order.indexOf(from);if(old<0||from===to||!order.includes(to))return;
      order.splice(old,1);order.splice(order.indexOf(to)+(after?1:0),0,from);
      onMove(order,from);
    };
    rows.forEach(({id,row,button})=>{
      button.draggable=true;button.setAttribute('aria-keyshortcuts','Alt+ArrowUp Alt+ArrowDown');
      button.title=(button.title||button.textContent)+' \u00b7 Drag to reorder, or Alt+Up/Down';
      button.addEventListener('click',event=>{if(Date.now()<blockClickUntil){event.preventDefault();event.stopImmediatePropagation()}},true);
      button.addEventListener('dragstart',event=>{
        if(!event.dataTransfer)return;active=id;row.classList.add('studio-reorder-dragging');
        event.dataTransfer.effectAllowed='move';event.dataTransfer.setData('text/plain',id);
      });
      button.addEventListener('dragend',()=>{if(active!==null)blockClickUntil=Date.now()+180;clear()});
      row.addEventListener('dragover',event=>{
        if(active===null||active===id)return;
        event.preventDefault();event.dataTransfer.dropEffect='move';
        const rect=row.getBoundingClientRect(),after=event.clientY>=rect.top+rect.height/2;
        row.classList.toggle('studio-reorder-before',!after);row.classList.toggle('studio-reorder-after',after);
      });
      row.addEventListener('dragleave',event=>{if(!row.contains(event.relatedTarget)){row.classList.remove('studio-reorder-before','studio-reorder-after')}});
      row.addEventListener('drop',event=>{
        if(active===null||active===id)return;
        event.preventDefault();event.stopPropagation();
        const from=active,rect=row.getBoundingClientRect(),after=event.clientY>=rect.top+rect.height/2;
        blockClickUntil=Date.now()+180;clear();move(from,id,after);
      });
      button.addEventListener('keydown',event=>{
        if(!event.altKey||!['ArrowUp','ArrowDown'].includes(event.key))return;
        event.preventDefault();event.stopPropagation();
        const down=event.key==='ArrowDown',current=orderedRows(),index=current.findIndex(item=>item.id===id),target=current[index+(down?1:-1)];
        if(target)move(id,target.id,down);
      });
    });
  };

  window.mountWorkflows = ({ make, open, close, isOpen, section, favorites, renameOpen, ensureSidebar }) => {
    let workflows=[];
    try { workflows=JSON.parse(localStorage.getItem(storageKey)||'[]'); } catch {}
    if(!Array.isArray(workflows))workflows=[];
    const save=()=>localStorage.setItem(storageKey,JSON.stringify(workflows));
    const orderKey='studio-workflow-sidebar-order';
    const uniqueName=(name,except)=>{if(workflows.some(row=>row.id!==except&&row.name.trim().normalize('NFKC').toLowerCase()===name.normalize('NFKC').toLowerCase()))throw Error('A workflow with that name already exists.');return name};
    const id=()=>crypto.randomUUID();
    const list=make('div',null,'workflow-sidebar-list');
    let activeWorkflow=null,activeLabel=null,draft=null;
    section.append(list);
    const openWorkflow=workflow=>{
      activeWorkflow=workflow.id;
      open(workflow.name,()=>editor(workflow));showSaved();
    };
    function workflowButton(workflow){
      const button=make('button',workflow.name);button.dataset.workflowId=workflow.id;
      button.title=workflow.name;button.onclick=()=>openWorkflow(workflow);
      button.onkeydown=event=>{if(event.key==='F2'){event.preventDefault();rename(workflow,button,button)}};
      if(activeWorkflow===workflow.id&&isOpen())button.setAttribute('aria-current','page');
      return button;
    }
    function rename(workflow,display,focus){
      window.studioInlineWorkflowRename({display,value:workflow.name,limit:60,focus,
        commit:name=>{
          const previous=workflow.name;workflow.name=uniqueName(name,workflow.id);
          try{save()}catch(error){workflow.name=previous;throw error}
          if(activeWorkflow===workflow.id&&activeLabel?.isConnected){
            activeLabel.textContent=name;renameOpen?.(name);
          }
          const reopen=focus?.dataset.workflowRename!==undefined?'data-workflow-rename':'data-workflow-id';
          showSaved();
          list.querySelector('['+reopen+'="'+CSS.escape(workflow.id)+'"]')?.focus();
        }});
    }
    function showSaved(){
      list.replaceChildren();
      favorites.replaceChildren(...workflows.filter(workflow=>workflow.favorite).map(workflowButton));
      const initial=[...workflows].sort((a,b)=>Number(!!b.favorite)-Number(!!a.favorite));
      const ordered=window.studioSidebarOrder(orderKey,initial.map(workflow=>workflow.id));
      const sorted=ordered.map(id=>workflows.find(workflow=>workflow.id===id)),rows=[];
      for(const workflow of sorted){
        const row=make('div',null,'workflow-sidebar-row'),button=workflowButton(workflow),
          favorite=make('button',workflow.favorite?'\u2605':'\u2606'),remove=make('button','\u00d7');
        favorite.setAttribute('aria-pressed',String(!!workflow.favorite));
        favorite.title=(workflow.favorite?'Unfavorite ':'Favorite ')+workflow.name;
        remove.title='Delete '+workflow.name;
        for(const control of [favorite,remove])control.setAttribute('aria-label',control.title);
        favorite.onclick=()=>{
          workflow.favorite=!workflow.favorite;save();showSaved();
          list.querySelector('[data-workflow-id="'+CSS.escape(workflow.id)+'"]')?.focus();
        };
        remove.onclick=()=>confirmDelete(workflow);
        const renameButton=make('button','\u270e');
        renameButton.type='button';renameButton.title='Rename '+workflow.name;
        renameButton.dataset.workflowRename=workflow.id;
        renameButton.setAttribute('aria-label',renameButton.title);
        renameButton.onclick=()=>rename(workflow,button,renameButton);
        row.append(button,favorite,renameButton,remove);list.append(row);rows.push({id:workflow.id,row,button});
      }
      window.studioSidebarReorder({rows,onMove:(order,from)=>{
        try{localStorage.setItem(orderKey,JSON.stringify(order))}catch{return}
        showSaved();list.querySelector('[data-workflow-id=+CSS.escape(from)+]')?.focus();
      }});
    }
    showSaved();
    window.studioOpenLocalWorkflowCanvas=()=>{
      const found=(draft?.id===activeWorkflow?draft:null)||workflows.find(workflow=>workflow.id===activeWorkflow)||draft||workflows[0];
      if(found)openWorkflow(found);else create();
    };
    window.studioNewLocalWorkflow=create;

    function confirmDelete(workflow){
      const dialog=make('dialog',null,'studio-dialog'),cancel=make('button','Cancel'),
        remove=make('button','Delete workflow','chat-danger'),notice=make('p','','note');
      const heading=make('h2','Delete '+workflow.name+'?');
      dialog.setAttribute('aria-label','Delete workflow');
      cancel.onclick=()=>dialog.close();cancel.autofocus=true;
      remove.onclick=async()=>{
        remove.disabled=true;
        try{
          const status=await window.pywebview?.api?.custom_workflow_status();
          if(status?.id===workflow.id&&status.status==='Running'){
            notice.textContent='Stop this workflow before deleting it.';return;
          }
          workflows=workflows.filter(row=>row!==workflow);save();
          if(activeWorkflow===workflow.id){activeWorkflow=null;if(isOpen())close()}
          showSaved();dialog.close();
        }catch(error){notice.textContent=String(error)}
        finally{remove.disabled=false}
      };
      dialog.append(heading,notice,cancel,remove);document.body.append(dialog);
      dialog.addEventListener('close',()=>dialog.remove(),{once:true});dialog.showModal();
    }

    function create(){
      ensureSidebar?.();section.open=true;
      // There is one in-session draft: reopening New resumes it rather than discarding work.
      draft??={id:id(),name:'Untitled workflow',nodes:[],edges:[]};
      openWorkflow(draft);
    }
    function beginNaming(workflow,returnFocus){
      if(workflow!==draft||activeWorkflow!==workflow.id)return;
      ensureSidebar?.();section.open=true;
      const current=list.querySelector('.workflow-inline-create input');
      if(current){current.focus();return}
      const form=make('form',null,'workflow-inline-create'),name=make('input'),
        submit=make('button','\u2713'),cancel=make('button','\u00d7'),feedback=make('span','','workflow-inline-feedback');
      form.setAttribute('aria-label','New workflow');
      name.type='text';name.maxLength=60;name.placeholder='Workflow name';
      name.setAttribute('aria-label','Workflow name');name.title='Enter to save or Escape to cancel';
      submit.type='submit';submit.title='Save workflow';submit.setAttribute('aria-label','Save workflow');
      cancel.type='button';cancel.title='Cancel';cancel.setAttribute('aria-label','Cancel new workflow');
      feedback.setAttribute('role','status');feedback.hidden=true;
      const restore=()=>{if(form.isConnected){form.remove();returnFocus?.focus()}};
      cancel.onclick=restore;
      form.onkeydown=event=>{if(event.key==='Escape'&&!event.isComposing){event.preventDefault();event.stopPropagation();restore()}};
      name.oninput=()=>{feedback.hidden=true};
      form.onsubmit=event=>{
        event.preventDefault();let title;
        try{title=uniqueName(window.studioWorkflowName(name.value,60))}
        catch(error){feedback.textContent=error.message;feedback.hidden=false;name.focus();return}
        const previous=workflow.name;workflow.name=title;workflows.push(workflow);
        try{save()}catch(error){workflows.pop();workflow.name=previous;feedback.textContent='Could not save the workflow.';feedback.hidden=false;name.focus();return}
        draft=null;openWorkflow(workflow);
        list.querySelector('[data-workflow-id="'+CSS.escape(workflow.id)+'"]')?.focus();
      };
      form.append(name,submit,cancel,feedback);list.prepend(form);name.focus();
      name.scrollIntoView({block:'nearest'});
    }

    function editor(workflow){
      const saveWorkflow=()=>{if(workflows.includes(workflow))save()};
      const api=window.pywebview?.api;
      if(typeof api?.custom_workflow_steps!=='function')
        return make('p','The local workflow engine is unavailable.','note');
      const view=make('section',null,'workflow-editor'),header=make('div',null,'workflow-toolbar'),
        palette=make('select'),add=make('button','Add step'),run=make('button','Run workflow','primary'),
        stop=make('button','Stop'),notice=make('p','','note'),viewport=make('div',null,'workflow-viewport'),
        canvas=make('div',null,'workflow-canvas'),wires=document.createElementNS(svgNS,'svg');
      let specs={}, pending=null, running=false;
      const cards=new Map();
      const modelOptions=new Map();
      const inform=text=>{notice.textContent=text;};
      palette.setAttribute('aria-label','AI step');notice.setAttribute('role','status');
      stop.hidden=true;add.disabled=run.disabled=true;
      const template=make('button','Save as template');template.type='button';
      template.onclick=()=>window.studioSaveWorkflowTemplate(workflow);
      activeLabel=make('strong',workflow.name);
      if(workflow===draft)activeLabel.title='Unsaved draft. Name and save it before the first run.';
      header.append(activeLabel,palette,add,template);
      const actions=make('div',null,'actions');
      actions.append(run,stop);view.append(header,notice,viewport,actions);
      studioActionBar(actions,run,stop,'Add a workflow step to continue.');
      const progress=studioInlineProgress(notice,'Workflow progress');
      viewport.append(canvas);canvas.append(wires);
      wires.setAttribute('aria-hidden','true');

      function draw(){
        const width=Math.max(viewport.clientWidth,...workflow.nodes.map(node=>node.x+(cards.get(node.id)?.offsetWidth||180)+40),480);
        const height=Math.max(viewport.clientHeight,...workflow.nodes.map(node=>node.y+(cards.get(node.id)?.offsetHeight||120)+40),400);
        canvas.style.width=width+'px';canvas.style.height=height+'px';wires.replaceChildren();
        for(const [source,target] of workflow.edges){
          const a=cards.get(source)?.querySelector('.workflow-output'),b=cards.get(target)?.querySelector('.workflow-input');
          if(!a||!b)continue;
          const base=canvas.getBoundingClientRect(),out=a.getBoundingClientRect(),into=b.getBoundingClientRect();
          const x1=out.right-base.left,y1=out.top+out.height/2-base.top;
          const x2=into.left-base.left,y2=into.top+into.height/2-base.top;
          const curve=Math.max(38,Math.abs(x2-x1)/2),path=document.createElementNS(svgNS,'path');
          path.setAttribute('d',`M${x1} ${y1} C${x1+curve} ${y1},${x2-curve} ${y2},${x2} ${y2}`);wires.append(path);
        }
      }

      function modelPicker(node,key,title){
        const label=make('label',title,'workflow-node-model'),select=make('select');
        select.setAttribute('aria-label',title);label.append(select);
        const selected=node.models?.[key]||'';
        select.add(new Option('Automatic',''));
        if(selected)select.add(new Option(selected,selected,true,true));
        select.onchange=()=>{
          node.models??={};
          if(select.value)node.models[key]=select.value;
          else delete node.models[key];
          saveWorkflow();
        };
        if(!modelOptions.has(node.kind)){
          modelOptions.set(node.kind,api.custom_workflow_model_choices(node.kind).catch(error=>{
            modelOptions.delete(node.kind);throw error;
          }));
        }
        void modelOptions.get(node.kind).then(choices=>{
          if(!select.isConnected)return;
          const previous=select.value,rows=choices[key]||[];
          select.replaceChildren(new Option('Automatic',''));
          for(const row of rows)select.add(new Option(row.name,row.id));
          if(previous&&!rows.some(row=>row.id===previous))select.add(new Option(previous+' \u00b7 Unavailable',previous));
          select.value=previous;
        }).catch(error=>inform(String(error)));
        select.disabled=running;
        return label;
      }

      function connect(from,to){
        if(running||from===to)return;
        const start=workflow.nodes.find(node=>node.id===from),end=workflow.nodes.find(node=>node.id===to);
        if(!start||!end||specs[start.kind].output!==specs[end.kind].input){inform('Connect matching types, such as Image to Image.');return;}
        const edges=workflow.edges.filter(([,target])=>target!==to), stack=[to], seen=new Set();
        while(stack.length){
          const current=stack.pop();if(current===from){inform('That connection would create a loop.');return;}
          if(seen.has(current))continue;seen.add(current);
          stack.push(...edges.filter(([source])=>source===current).map(([,target])=>target));
        }
        workflow.edges=[...edges,[from,to]];pending=null;saveWorkflow();render();inform('Connected.');
      }

      function render(){
        for(const card of cards.values())card.remove();cards.clear();
        for(const node of workflow.nodes){
          const spec=specs[node.kind];if(!spec)continue;
          const card=make('article',null,'workflow-node'),top=make('div',null,'workflow-node-heading'),
            handle=make('button',spec.label,'workflow-drag'),remove=make('button','\u00d7'),status=make('p','','workflow-step-status'),
            resize=make('button',null,'workflow-resize');
          remove.setAttribute('aria-label','Remove '+spec.label);top.append(handle,remove);card.append(top);
          cards.set(node.id,card);canvas.append(card);
          const position=()=>{
            card.style.left=node.x+'px';card.style.top=node.y+'px';
            if(node.width)card.style.width=node.width+'px';
            if(node.height)card.style.minHeight=node.height+'px';
          };
          position();
          handle.setAttribute('aria-label','Move '+spec.label);
          resize.setAttribute('aria-label','Resize '+spec.label);resize.title='Drag to resize';
          const adjust=(sizing,x,y,original)=>{
            if(sizing){
              node.width=Math.max(180,original.width+x);
              node.height=Math.max(100,original.height+y);
            }else{
              node.x=Math.max(0,original.x+x);
              node.y=Math.max(0,original.y+y);
            }
            position();draw();
          };
          const geometry=()=>({x:node.x,y:node.y,width:card.offsetWidth,height:card.offsetHeight});
          card.onpointerdown=event=>{
            const control=event.target.closest('button,input,select,textarea,label,a');
            if(running||event.button!==0||(control&&control!==handle&&control!==resize))return;
            const sizing=control===resize,original=geometry();
            const x=event.clientX+viewport.scrollLeft,y=event.clientY+viewport.scrollTop;
            card.setPointerCapture(event.pointerId);
            card.onpointermove=point=>adjust(sizing,point.clientX+viewport.scrollLeft-x,point.clientY+viewport.scrollTop-y,original);
            card.onlostpointercapture=()=>{card.onpointermove=null;saveWorkflow()};
          };
          for(const control of [handle,resize])control.onkeydown=event=>{
            if(running||!event.key.startsWith('Arrow'))return;
            event.preventDefault();
            adjust(control===resize,({ArrowLeft:-15,ArrowRight:15}[event.key]||0),
                   ({ArrowUp:-15,ArrowDown:15}[event.key]||0),geometry());saveWorkflow();
          };
          remove.onclick=()=>{
            if(running)return;workflow.nodes=workflow.nodes.filter(item=>item!==node);
            workflow.edges=workflow.edges.filter(edge=>!edge.includes(node.id));if(pending===node.id)pending=null;saveWorkflow();render();
          };
          if(spec.input){
            const input=make('button','In \u00b7 '+spec.input,'workflow-input');
            input.onclick=()=>{if(pending)connect(pending,node.id);else inform('Select an output first, then select this input.');};card.append(input);
            if(workflow.edges.some(([,target])=>target===node.id)){
              const disconnect=make('button','Disconnect input','workflow-disconnect');disconnect.onclick=()=>{
                if(running)return;workflow.edges=workflow.edges.filter(([,target])=>target!==node.id);saveWorkflow();render();
              };card.append(disconnect);
            }
          }
          if(node.kind==='prompt'){
            const text=make('textarea');text.placeholder='Describe what to make';text.maxLength=2000;text.rows=3;text.value=node.text;
            text.setAttribute('aria-label','Prompt text');text.oninput=()=>{node.text=text.value;saveWorkflow();};card.append(text);
          }
          for(const [key,title] of Object.entries(spec.models||{}))card.append(modelPicker(node,key,title));
          if(node.kind==='image'||(spec.output==='3D'&&['trellis-gguf','pixal-gguf','catalog:triposr'].includes(node.models?.mesh))){
            const preset=make('select');preset.setAttribute('aria-label','Workflow quality preset');
            preset.add(new Option('Model default',''));
            for(const k of ['Fast','Balanced','Quality'])preset.add(new Option(k==='Fast'?'Speed':k,k));
            preset.value=node.engine_preset||'';preset.disabled=running;
            preset.onchange=()=>{if(preset.value)node.engine_preset=preset.value;else delete node.engine_preset;saveWorkflow()};
            card.append(preset);
          }
          if(spec.output==='3D'){
            const label=make('label'),check=make('input');check.type='checkbox';check.setAttribute('role','switch');
            check.checked=node.use_hi3d??studioHi3dEnabled('workflow');check.disabled=running;
            check.onchange=()=>{node.use_hi3d=check.checked;saveWorkflow()};
            label.append(check,document.createTextNode('Use Hi3D 1.0'));card.append(label,studioHi3dSettingsButton());
            const textures=make('div',null,'studio-texture-choices'),ultra=make('label',null,'three-texture-label'),paint=make('input');
            paint.type='checkbox';paint.setAttribute('role','switch');paint.checked=node.use_ultratex===true;paint.disabled=running;
            const supraScope='workflow-'+workflow.id+'-'+node.id;
            const supra=studioSupraTexControl(supraScope,checked=>{node.use_supratex=checked;if(checked){node.use_ultratex=false;paint.checked=false}saveWorkflow()});
            paint.onchange=()=>{node.use_ultratex=paint.checked;if(paint.checked){node.use_supratex=false;supra.set(false)}saveWorkflow()};
            ultra.append(paint,document.createTextNode('Use UltraTex'));textures.append(ultra,supra);card.append(textures);
          }
          const output=make('button','Out \u00b7 '+spec.output,'workflow-output');
          output.setAttribute('aria-pressed',String(pending===node.id));output.onclick=()=>{
            if(running)return;pending=pending===node.id?null:node.id;
            for(const [cardId,item] of cards)item.querySelector('.workflow-output')?.setAttribute('aria-pressed',String(pending===cardId));
            inform(pending?'Select a matching input to connect.':'');
          };
          card.append(output,status,resize);
        }
        add.disabled=!palette.options.length||workflow.nodes.length>=20;run.disabled=running||!workflow.nodes.length;
        requestAnimationFrame(draw);
      }

      add.onclick=()=>{
        if(running||!specs[palette.value])return;
        const last=workflow.nodes.at(-1),x=last?last.x+(last.width||180)+15:22,y=last?last.y+20:24;
        workflow.nodes.push({id:id(),kind:palette.value,text:'',x,y});saveWorkflow();render();viewport.scrollLeft=Math.max(0,x-20);
      };

      function update(state){
        if(state.id!==workflow.id){running=false;stop.hidden=true;run.disabled=!workflow.nodes.length;progress(false);return;}
        running=state.status==='Running';stop.hidden=!running;run.disabled=running;add.disabled=running||workflow.nodes.length>=20;
        const timing=state.timing?studioGenerationState(state.timing):null;
        const percent=timing?.percent??null;
        inform([state.message||state.status,running&&percent!=null?Math.round(percent)+'% of current step':'',timing?.remaining].filter(Boolean).join(' \u00b7 '));
        progress(running,percent,state.timing?.paused);
        for(const [ident,card] of cards){
          const step=state.steps[ident],status=card.querySelector('.workflow-step-status');
          for(const input of card.querySelectorAll('textarea,select'))input.disabled=running;
          const signature=JSON.stringify(step??null);
          if(status.dataset.step===signature)continue;
          status.dataset.step=signature;
          studioLoadingText(status,step?.status==='Running');
          status.replaceChildren(document.createTextNode(step?.status||''));
          if(step?.result?.url&&/^generated\//.test(step.result.url)){
            const link=make('a',step.result.name);link.href=step.result.url;
            link.onclick=async event=>{
              if(typeof api.chat_open_generated!=='function')return;
              event.preventDefault();
              try{await api.chat_open_generated(step.result.url)}catch(error){inform(String(error))}
            };
            status.append(' ',link,' ',studioSaveButton(step.result.url,step.result.name,inform));
          }
          if(typeof step?.result==='string'&&workflow.nodes.find(node=>node.id===ident)?.kind==='chat'){
            status.append(' \u00b7 '+step.result.slice(0,180));
          }
        }
        draw();
      }

      run.onclick=async()=>{
        if(workflow===draft){inform('Name and save this workflow in the sidebar, then click Run again.');beginNaming(workflow,run);return}
        run.disabled=true;
        const nodes=workflow.nodes.map(node=>specs[node.kind]?.output==='3D'?
          {...node,use_hi3d:node.use_hi3d??studioHi3dEnabled('workflow'),...(node.use_supratex?studioSupraTexSettings():{})}:node);
        const restricted=nodes.some(n=>n.kind==='image-to-3d'&&['blip512','blip1024'].includes(n.models?.mesh));
        if(restricted&&!confirm('This workflow uses BLIP-3D. Confirm non-commercial use for this run?')){run.disabled=false;return;}
        try{update(await api.custom_workflow_start(workflow.id,nodes,workflow.edges,restricted));}
        catch(error){inform(error.message||String(error));run.disabled=false;}
      };
      stop.onclick=()=>api.custom_workflow_cancel().catch(error=>inform(error.message||String(error)));
      async function refresh(){
        if(!view.isConnected)return;
        try{update(await api.custom_workflow_status())}catch(error){if(view.isConnected)inform(error.message||String(error))}
        if(view.isConnected)setTimeout(refresh,800);
      }
      api.custom_workflow_steps().then(entries=>{
        specs=Object.fromEntries(entries.map(entry=>[entry.kind,entry]));
        for(const entry of entries)palette.add(new Option(entry.label,entry.kind));
        render();void refresh();
      }).catch(error=>inform(error.message||String(error)));
      return view;
    }
  };
})();
