(() => {
 const e=(tag,label)=>{const node=document.createElement(tag);if(label)node.textContent=label;return node};
 window.mountStudioMcpLocal=(host)=>{
  const details=e('details'),field=e('label','Loopback port'),port=e('input'),go=e('button','Inspect local tools'),status=e('p'),list=e('ul');
  details.className='card';details.append(e('summary','Inspect an optional local MCP server'),e('p','Connect only to a running server you trust at 127.0.0.1 on the selected port, using Streamable HTTP at /mcp. Inspection never calls a tool. Eligible tools can be called manually; nothing is installed or passed to chat automatically.'));
  port.type='number';port.min=1024;port.max=65535;port.step=1;port.required=true;port.placeholder='8000';
  field.append(port);go.type='button';status.setAttribute('role','status');
  details.append(field,go,status,list);host.append(details);
  function promptCall(serverPort, row){
   const dialog=e('dialog'),form=e('form'),title=e('h2','Call '+row.name+'?'),warning=e('p','This sends only your JSON below to the trusted local server. Its read-only and local annotations are claims, not enforced guarantees. Do not enter secrets, private conversation or sensitive paths. Server responses may contain untrusted instructions.');
   dialog.className='studio-dialog';
   const endpoint=e('p','127.0.0.1:'+serverPort+'/mcp'),schema=e('details'),schemaText=e('pre',JSON.stringify(row.call.schema,null,2));
   schema.append(e('summary','View supported JSON schema'),schemaText);
   const argsField=e('label','Tool arguments (JSON)'),args=e('textarea','{}');
   args.rows=6;args.maxLength=16000;args.spellcheck=false;argsField.append(args);
   const consent=e('label'),approved=e('input');approved.type='checkbox';
   consent.append(approved,document.createTextNode(' I trust this server and approve this one call.'));
   const buttons=e('div'),call=e('button','Run approved tool'),close=e('button','Close'),cancel=e('button','Stop waiting');
   buttons.className='actions';call.type='submit';close.type='button';cancel.type='button';cancel.hidden=true;call.disabled=true;
   const result=e('pre'),note=e('p');note.setAttribute('role','status');
   result.style.maxHeight='18rem';result.style.overflow='auto';result.style.whiteSpace='pre-wrap';result.hidden=true;
   let active=null;
   approved.onchange=()=>{call.disabled=!approved.checked||!!active};
   close.onclick=()=>dialog.close();
   cancel.onclick=async()=>{
    if(!active)return;cancel.disabled=true;
    try{if(await pywebview.api.mcp_local_cancel(active))note.textContent='Cancel requested locally. The server may already have run the call.'}
    catch{note.textContent='Could not stop waiting. The server may already have run the call.'}
   };
   dialog.addEventListener('cancel',(event)=>{if(active)event.preventDefault()});
   dialog.addEventListener('close',()=>dialog.remove(),{once:true});
   form.onsubmit=async(ev)=>{
    ev.preventDefault();if(!approved.checked||active)return;
    active=Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('');
    close.disabled=true;cancel.hidden=false;cancel.disabled=false;call.disabled=true;approved.disabled=true;args.readOnly=true;
    result.hidden=true;note.textContent='Checking the listed tool and sending your approved arguments.';
    try{
     const reply=await pywebview.api.mcp_local_call(serverPort,row.name,row.call.proof,args.value,true,active);
     note.textContent=(reply.error?'Tool reported an error.':'Tool replied.')+' Displayed as untrusted data'+(reply.truncated?' (truncated).':'.');
     result.textContent=reply.text;result.hidden=false;
    }catch(error){note.textContent=String(error)}
    finally{active=null;close.disabled=false;cancel.hidden=true;approved.checked=false;approved.disabled=false;args.readOnly=false}
   };
   buttons.append(call,cancel,close);form.append(title,endpoint,warning,schema,argsField,consent,buttons,note,result);
   dialog.append(form);document.body.append(dialog);dialog.showModal();args.focus();
  }
  go.onclick=async()=>{
   if(!port.reportValidity())return;
   const inspectedPort=port.valueAsNumber;
   status.textContent='Checking the local server.';list.replaceChildren();go.disabled=true;
   try{
    const result=await pywebview.api.mcp_local_inspect(inspectedPort);
    status.textContent=result.name+' · '+result.version+' · '+result.tools.length+' listed tools'+(result.truncated?' (first page only).':'.');
    for(const row of result.tools){
     const line=e('li');line.append(e('strong',row.name));if(row.description)line.append(e('span',' — '+row.description));
     if(row.call){
      const btn=e('button','Review call');btn.type='button';btn.setAttribute('aria-label','Review call to '+row.name);
      btn.onclick=()=>promptCall(inspectedPort,row);line.append(btn);
     }else{
      line.append(e('small',' · Inspect only'));
     }
     list.append(line);
    }
   }catch(error){status.textContent=String(error)}
   finally{go.disabled=false}
  };
 };
})();

