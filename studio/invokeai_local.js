(() => {
 const e=(tag,text,cls)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n};
 window.studioInvokeInspector=()=>{
  const card=e('details',null,'card'),form=e('form',null,'actions'),port=e('input'),label=e('label','InvokeAI loopback port '),check=e('button','Check InvokeAI'),status=e('p','','note'),list=e('div'),docs=e('button','Open publisher documentation');
  port.type='number';port.min='1024';port.max='65535';port.step='1';port.required=true;
  try{port.value=localStorage.getItem('studio-invoke-inspection-port')||'9090'}catch{port.value='9090'}
  label.append(port);check.type='submit';docs.type='button';status.setAttribute('role','status');form.append(label,check,docs);
  card.append(e('summary','InvokeAI local inspector'),e('p','Check an already-running InvokeAI install on this PC. Reports main-model records and queue totals without installing, generating, or changing jobs.','note'),form,status,list);
  form.onsubmit=async event=>{
   event.preventDefault();if(check.disabled)return;
   check.disabled=true;list.replaceChildren();status.textContent='Checking the local InvokeAI API…';
   try{
    const out=await pywebview.api.invokeai_probe(port.valueAsNumber);
    try{localStorage.setItem('studio-invoke-inspection-port',port.value)}catch{}
    status.textContent='InvokeAI '+out.version+' replied at '+out.address+'. This does not verify inference.';
    list.append(e('p',out.counts?out.counts.pending+' queued · '+out.counts.in_progress+' running · '+out.counts.completed+' completed.':'Queue status is not available on this API version.','note'));
    const ul=e('ul');
    for(const model of out.models)ul.append(e('li',[model.name,model.base,model.format,model.presence,model.license||'License not reported'].filter(Boolean).join(' · ')));
    list.append(e('h3','Server-reported local model records'),out.models.length?ul:e('p','No local main-model records were reported.','note'));
    if(out.truncated)list.append(e('p','Showing the first 150 local records.','note'));
   }catch(error){status.textContent=String(error)}finally{check.disabled=false}
  };
  docs.onclick=async()=>{try{await pywebview.api.chat_open_web_url('https://github.com/invoke-ai/InvokeAI')}catch(error){status.textContent=String(error)}};
  return card;
 };
})();

