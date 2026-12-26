(() => {
  const make=(tag,text,style)=>{
    const node=document.createElement(tag);
    if(text)node.textContent=text;
    if(style)node.className=style;
    return node;
  };

  window.studioChatImageEditor=({url,name,source,kind,conversation,preferred,queued,workspaceMode=null})=>{
    const editor=make('section',null,'chat-image-editor');
    const tools=make('div',null,'chat-image-editor-tools');
    const stage=make('div',null,'chat-image-editor-stage');
    const image=make('img'),overlay=make('canvas'),ink=make('canvas'),mask=make('canvas');
    const view=overlay.getContext('2d'),drawing=ink.getContext('2d'),selected=mask.getContext('2d');
    const note=make('p','Loading image…','note');
    note.setAttribute('role','status');
    image.alt=name;overlay.setAttribute('aria-label','Image editing surface');
    stage.append(image,overlay);

    const prompt=make('textarea');
    prompt.rows=2;prompt.placeholder='Describe what you want to change';
    prompt.setAttribute('aria-label','Describe the image edit');prompt.maxLength=1600;
    const model=make('select');
    model.setAttribute('aria-label','Image editing model');
    model.add(new Option('Auto',''));const draftScope=workspaceMode?'image-edit:'+workspaceMode:null;if(draftScope){window.studioDraft.bind(draftScope,'prompt',prompt);window.studioDraft.bind(draftScope,'model',model,{restoreNow:false});}
    const format=make('div',null,'chat-image-resize');format.hidden=true;
    const fields=['Width','Height'].map(title=>{
      const label=make('label',title),input=make('input');
      input.type='number';input.min=1;input.max=8192;input.step=1;input.required=true;
      label.append(input);format.append(label);return input;
    });
    const edit=make('button','Apply edit','primary'),remove=make('button','Remove selection'),
      background=make('button','Remove background'),mark=make('button','Save markup'),
      resize=make('button','Resize'),applySize=make('button','Apply size');
    const buttons=[edit,remove,background,mark,applySize];
    const toolbar=make('div',null,'chat-image-editor-tools');
    toolbar.append(edit,remove,background,mark,resize);
    if(workspaceMode){background.remove();if(workspaceMode==='brush'){resize.remove();format.hidden=true;}}
    format.append(applySize);
    const resultPane=workspaceMode?make('section',null,'studio-background-pane'):null;
    if(resultPane){
      resultPane.append(make('h3','Result'),make('p','Your edited image will appear here.','note'));
      const pair=make('div',null,'studio-background-comparison');
      const original=make('section',null,'studio-background-pane');
      original.append(make('h3','Original / editing surface'),stage);
      pair.append(original,resultPane);
      editor.append(tools,pair,model,prompt,toolbar,format,note);
    }else editor.append(tools,stage,model,prompt,toolbar,format,note);
    const progress=studioInlineProgress(note,'Image editor');
    progress(true);
    let tool=workspaceMode==='brush'?'brush':'select',ready=false,running=false,hasMask=false,hasInk=false,comment=null,drag=null;
    const controls=new Map();
    const setTool=mode=>{
      tool=mode;
      for(const [key,button] of controls)button.setAttribute('aria-pressed',String(key===mode));
      note.textContent={markup:'Draw on the copy. Choose Save markup to keep it.',
        select:'Drag a box around the area you want to edit.',brush:'Brush over the area you want to edit.',
        comment:'Click a location, then type an edit instruction.',erase:'Drag over the marks or selection you want to clear.'}[mode];
    };
    for(const [key,label] of [['markup','Markup'],['select','Select area'],['brush','Brush selection'],['comment','Comment'],['erase','Erase marks']]){
      if(workspaceMode==='brush'&&!['brush','markup','erase'].includes(key))continue;
      if(workspaceMode==='editing'&&key==='brush')continue;
      const button=make('button',label);controls.set(key,button);button.onclick=()=>setTool(key);tools.append(button);
    }
    const clear=make('button','Clear marks');
    clear.onclick=()=>{
      for(const context of [drawing,selected])context.clearRect(0,0,overlay.width,overlay.height);
      hasMask=hasInk=false;comment=null;render();enable();
    };
    tools.append(clear);
    function enable(){
      for(const button of buttons)button.disabled=!ready||running;
      edit.disabled||=!prompt.value.trim();
      remove.disabled||=!hasMask;
      mark.disabled||=!hasInk;
      resize.disabled=!ready||running;
    }
    prompt.oninput=enable;
    resize.onclick=()=>{format.hidden=!format.hidden;if(!format.hidden)fields[0].focus()};

    function render(){
      view.clearRect(0,0,overlay.width,overlay.height);
      view.drawImage(ink,0,0);
      view.globalAlpha=.38;view.drawImage(mask,0,0);view.globalAlpha=1;
      if(drag?.tool==='select'){
        view.strokeStyle='#fff';view.lineWidth=2;
        view.strokeRect(drag.start.x,drag.start.y,drag.end.x-drag.start.x,drag.end.y-drag.start.y);
      }
      if(comment){
        view.fillStyle='#ffdb7d';view.beginPath();view.arc(comment.x,comment.y,9,0,Math.PI*2);view.fill();
        view.strokeStyle='#161622';view.lineWidth=2;view.stroke();
      }
    }
    function position(event){
      const bounds=overlay.getBoundingClientRect();
      return {x:Math.min(overlay.width,Math.max(0,(event.clientX-bounds.left)*overlay.width/bounds.width)),
        y:Math.min(overlay.height,Math.max(0,(event.clientY-bounds.top)*overlay.height/bounds.height))};
    }
    function stroke(context,first,last,mode,width){
      context.globalCompositeOperation=mode==='erase'?'destination-out':'source-over';
      context.strokeStyle=mode==='brush'?'#b592ff':'#ffdb7d';
      context.lineWidth=width;context.lineCap='round';
      context.beginPath();context.moveTo(first.x,first.y);context.lineTo(last.x+.01,last.y);context.stroke();
      context.globalCompositeOperation='source-over';
    }
    function draw(event){
      if(!drag)return;
      const end=position(event),width=Math.max(6,overlay.width/45);
      if(drag.tool==='markup'){stroke(drawing,drag.end,end,'markup',width/3);hasInk=true}
      if(drag.tool==='brush'){stroke(selected,drag.end,end,'brush',width);hasMask=true}
      if(drag.tool==='erase')for(const context of [drawing,selected])stroke(context,drag.end,end,'erase',width*1.2);
      drag.end=end;render();
    }
    overlay.onpointerdown=event=>{
      if(!ready||running||event.button!==0)return;
      const point=position(event);
      if(tool==='comment'){comment=point;render();prompt.focus();return}
      overlay.setPointerCapture(event.pointerId);
      drag={tool,start:point,end:point};draw(event);enable();
    };
    overlay.onpointermove=draw;
    overlay.onpointerup=event=>{
      if(!drag)return;
      draw(event);
      const {start,end,tool:mode}=drag;
      if(mode==='select'&&Math.abs(end.x-start.x)>2&&Math.abs(end.y-start.y)>2){
        selected.fillStyle='#b592ff';selected.fillRect(start.x,start.y,end.x-start.x,end.y-start.y);hasMask=true;
      }
      drag=null;render();enable();
    };
    overlay.onpointercancel=()=>{drag=null;render()};

    image.onload=()=>{
      const factor=Math.min(1,1280/Math.max(image.naturalWidth,image.naturalHeight));
      for(const canvas of [overlay,ink,mask]){
        canvas.width=Math.max(1,Math.round(image.naturalWidth*factor));
        canvas.height=Math.max(1,Math.round(image.naturalHeight*factor));
      }
      fields[0].value=image.naturalWidth;fields[1].value=image.naturalHeight;
      ready=true;progress(false);setTool(tool);enable();
    };
    image.onerror=()=>{progress(false);note.textContent='This image could not be opened for editing.'};
    image.src=url;
    enable();
    pywebview.api.chat_image_edit_models().then(rows=>{
      for(const row of rows)model.add(new Option(row.name,row.id));
      if(draftScope&&window.studioDraft.restore(draftScope,'model',model))return;if(rows.some(row=>row.id===preferred))model.value=preferred;
    }).catch(()=>{});

    async function submit(action){
      if(!ready||running)return;
      running=true;enable();note.textContent='Preparing the image…';progress(true);
      try{
        const options={model:model.value,prompt:prompt.value.trim()};
        if(comment&&options.prompt)options.prompt+=' Focus near '+Math.round(100*comment.x/overlay.width)+'% from the left and '+Math.round(100*comment.y/overlay.height)+'% from the top.';
        if((action==='edit'||action==='remove')&&hasMask)options.mask=mask.toDataURL('image/png');
        if(action==='markup')options.overlay=ink.toDataURL('image/png');
        if(action==='resize'){
          if(!fields.every(field=>field.reportValidity())){note.textContent='Enter valid pixel dimensions.';return}
          [options.width,options.height]=fields.map(field=>field.valueAsNumber);
        }
        if(resultPane){
          options.return_background_job=true;
          const status=make('p','Preparing image processing...','note'),bar=make('progress');
          status.setAttribute('role','status');bar.max=100;bar.setAttribute('aria-label','Image processing progress');
          resultPane.replaceChildren(make('h3','Result'),bar,status);
          const response=await pywebview.api.chat_image_action(source,action,options,kind,conversation);
          if(!response?.job_id)throw Error(typeof response==='string'?response:'Image processing did not start.');
          while(editor.isConnected){
            const row=await pywebview.api.background_removal_job(response.job_id);
            if(!editor.isConnected)return;
            status.textContent=row.message||'Processing image...';note.textContent=status.textContent;
            if(typeof row.percent==='number')bar.value=Math.max(0,Math.min(100,row.percent));else bar.removeAttribute('value');
            if(row.status==='finished'&&row.result){
              const address=row.result.url.split('/').map(encodeURIComponent).join('/'),output=make('img');
              output.src=address;output.alt=row.result.name;output.className='studio-background-transparent';
              const controls=make('div',null,'studio-output-save'),fmt=studioImageFormatSelect(),report=make('span',null,'note');
              report.setAttribute('role','status');
              controls.append(studioSaveButton(address,row.result.name,error=>report.textContent=error,null,fmt),fmt);
              resultPane.replaceChildren(make('h3','Result'),output,controls,report);
              document.dispatchEvent(new Event('studiorecentchanged'));break;
            }
            if(!['queued','running'].includes(row.status)){bar.remove();if(row.status==='finished')throw Error('Processing finished without a saved image.');break}
            await new Promise(resolve=>setTimeout(resolve,850));
          }
        }else{
          const message=await pywebview.api.chat_image_action(source,action,options,kind,conversation);
          note.textContent=message;
          if(message==='Added to Tasks.')queued?.();
        }
      }catch(error){note.textContent=error.message||String(error);if(resultPane)resultPane.replaceChildren(make('h3','Result'),make('p',note.textContent,'note'))}
      finally{running=false;progress(false);enable()}
    }
    edit.onclick=()=>submit('edit');remove.onclick=()=>submit('remove');
    background.onclick=()=>submit('background');mark.onclick=()=>submit('markup');
    applySize.onclick=()=>submit('resize');
    return editor;
  };
})();
