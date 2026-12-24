(() => {
 const e=(tag,text,cls)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n};
 window.studioSwarmInspector=()=>{
  const card=e('details',null,'card'),actions=e('div',null,'actions'),label=e('label','Loopback port '),port=e('input'),status=e('p','','note'),rows=e('div');
  const probe=e('button','Check SwarmUI connection'),defaults=e('button','Check default port (7801)'),docs=e('button','Open publisher API documentation');
  port.type='number';port.step='1';port.min='1024';port.max='65535';port.value='7801';
  try{port.value=localStorage.getItem('studio-swarm-inspection-port')||'7801'}catch{}
  status.setAttribute('role','status');label.append(port);
  for(const b of [probe,defaults,docs])b.type='button';
  actions.append(label,probe,defaults,docs);
  card.append(e('summary','SwarmUI local inspector'),e('p',
   'Check an already-running SwarmUI on this PC. This read-only connection does not install models, generate images, interrupt jobs, or access cloud or LAN services.','note'),actions,status,rows);
  async function check(value){
   if(probe.disabled)return;
   if(!Number.isInteger(value)||value<1024||value>65535){status.textContent='Enter a local port from 1024 to 65535.';return}
   probe.disabled=defaults.disabled=true;rows.replaceChildren();status.textContent='Checking SwarmUI on loopback…';
   try{
    const data=await pywebview.api.swarmui_probe(value);
    try{localStorage.setItem('studio-swarm-inspection-port',String(value))}catch{}
    port.value=String(value);
    status.textContent='SwarmUI '+data.version+' replied at '+data.address+'. Health and inventory only, not an inference test.';
    rows.append(e('p','Reported backend: '+data.backend_status+' · '+data.counts.live_gens+' active · '+data.counts.waiting_gens+' waiting.','note'));
    const list=e('ul');
    for(const model of data.models)list.append(e('li',model.name+' · '+(model.loaded?'Loaded':'Listed on disk')+
      (model.architecture?' · '+model.architecture:'')+' · '+(model.license||'License not reported')));
    rows.append(e('h3','Server-reported local checkpoints'),data.models.length?list:e('p','No local checkpoints were reported within four folders.','note'));
    if(data.truncated)rows.append(e('p','Showing the first 150 supported local entries.','note'));
   }catch(error){status.textContent=String(error)}finally{probe.disabled=defaults.disabled=false}
  }
  probe.onclick=()=>check(port.valueAsNumber);defaults.onclick=()=>check(7801);
  docs.onclick=async()=>{try{await pywebview.api.chat_open_web_url('https://github.com/mcmonkeyprojects/SwarmUI/blob/master/docs/API.md')}catch(error){status.textContent=String(error)}};
  return card;
 };
})();

