(() => {
 const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n};
 const empty=()=>({name:'',appearance:'',clothing:'',personality:'',assets:[],voice_consent:'not-recorded',voice_consent_note:''});
 const roles={reference:'Appearance reference • PNG, JPEG, WebP',model:'Model reference • GLB, FBX',rig:'Rig reference • GLB skin or FBX',voice:'Voice reference • WAV, FLAC, MP3'};
 window.openCharacterStudio=host=>{
  const api=pywebview.api,root=el('section',null,'card'),tabs=el('div',null,'studio-mode-tabs');
  const status=el('p','','note'),body=el('div'),library=el('button','Library'),profile=el('button','Profile');
  status.setAttribute('role','status');
  let draft=empty(),dirty=false, busy=false,projects=[],view='library';
  function notify(error){status.textContent=String(error)}
  function guard(){return !dirty||window.confirm('Leave this unsaved character profile?')}
  function button(text,action,parent){const b=el('button',text);b.type='button';b.onclick=action;parent.append(b);return b}
  function active(){
   library.setAttribute('aria-pressed',String(view==='library'));
   profile.setAttribute('aria-pressed',String(view==='profile'));
   library.classList.toggle('active',view==='library');profile.classList.toggle('active',view==='profile');
  }
  async function list(){
   view='library';active();body.replaceChildren();
   const actions=el('div');
   button('New character',()=>{if(busy||!guard())return;draft=empty();dirty=false;status.textContent='';edit()},actions);
   body.append(actions);
   const rows=await api.character_list();
   if(view!=='library'||!root.isConnected)return;
   if(!rows.length){body.append(el('p','No characters saved yet. Create one to group its references without copying files.','note'));return}
   const ul=el('ul');body.append(ul);
   for(const row of rows){
    const li=el('li');button(row.name+' · Version '+row.version,async()=>{
     if(busy||!guard())return;
     try{busy=true;draft=await api.character_open(row.id);dirty=false;status.textContent='';edit()}catch(err){notify(err)}finally{busy=false}
    },li);ul.append(li);
   }
  }
  function edit(){
   view='profile';active();body.replaceChildren();
   const form=el('form');body.append(form);
   form.append(el('h2',draft.id?'Edit profile · Version '+draft.version:'New character'));
   function label(text,input){const node=el('label',text,'world-entry-field');node.append(input);form.append(node);return input}
   for(const [name,title,max] of [['name','Character name',100],['appearance','Appearance',4000],['clothing','Clothing and accessories',4000],['personality','Personality',4000]]){
    const input=label(title,el(name==='name'?'input':'textarea'));input.maxLength=max;input.value=draft[name];input.oninput=()=>{draft[name]=input.value;dirty=true};
    if(name==='name')input.required=true;else input.rows=3;
   }
   const project=label('CreativeStudio project (optional)',el('select'));project.append(new Option('No project',''));
   for(const p of projects)project.append(new Option(p.name,p.id));
   project.value=draft.project_id||'';
   if(draft.project_id&&!project.value){project.append(new Option('Project no longer available',draft.project_id));project.value=draft.project_id}
   project.onchange=()=>{draft.project_id=project.value;dirty=true};
   form.append(el('p','References stay in their original folders. Moving or editing them may require choosing them again. FBX is checked for format only; a GLB skin declaration does not verify animation quality.','note'));
   const refs=el('div');form.append(refs);
   for(const [role,title] of Object.entries(roles)){
    const section=el('section');section.append(el('h3',title));
    for(const asset of draft.assets.filter(a=>a.role===role)){
     const row=el('div');row.append(el('span',asset.name+' · '+asset.status+' '));
     button('Remove reference',()=>{if(busy)return;draft.assets=draft.assets.filter(a=>a.id!==asset.id);if(role==='voice')resetConsent();dirty=true;edit()},row);section.append(row);
    }
    const browse=button('Browse',async()=>{
     if(busy)return;
     try{busy=true;browse.disabled=true;const a=await api.character_pick(role);if(a){
      if(role!=='reference')draft.assets=draft.assets.filter(x=>x.role!==role);
      draft.assets.push({...a,draftOnly:true});if(role==='voice')resetConsent();dirty=true;edit();
     }}catch(err){notify(err)}finally{busy=false;browse.disabled=false}
    },section);
    browse.setAttribute('aria-label','Browse for '+role);refs.append(section);
   }
   form.append(window.mountCharacterReferenceSheet(draft,guard));
   function resetConsent(){draft.voice_consent='not-recorded';draft.voice_consent_note=''}
   const voice=label('Voice permission record',el('select'));
   for(const [name,value] of [['Not recorded','not-recorded'],['Permission declared by me','declared'],['Not permitted','not-permitted']])voice.append(new Option(name,value));
   voice.value=draft.voice_consent;voice.onchange=()=>{draft.voice_consent=voice.value;dirty=true;updateVoice()};
   const note=label('Who gave permission and what it covers',el('textarea'));note.maxLength=2000;note.value=draft.voice_consent_note;
   note.oninput=()=>{draft.voice_consent_note=note.value;dirty=true};
   function updateVoice(){note.parentElement.hidden=voice.value!=='declared';note.required=voice.value==='declared'}
   updateVoice();
   form.append(el('p','Permission is self-reported. Character Studio records metadata only and does not generate or clone voices. Saving creates a profile revision. Prior revisions retain reference metadata.','note'));
   const save=el('button','Save profile');save.type='submit';form.append(save);
   form.onsubmit=async event=>{
    event.preventDefault();if(busy)return;busy=true;save.disabled=true;
    try{
     const {assets,...fields}=draft;
     draft=await api.character_save({...fields,asset_ids:assets.map(a=>a.id),
      voice_consent_asset_id:draft.voice_consent==='declared'?assets.find(a=>a.role==='voice')?.id:null});
     dirty=false;status.textContent='Saved version '+draft.version+'.';edit();
    }catch(err){notify(err)}finally{busy=false;save.disabled=false}
   };
  }
  library.onclick=()=>{if(!busy)list().catch(notify)};
  profile.onclick=()=>{if(!busy)edit()};
  for(const tab of [library,profile])tab.type='button';
  tabs.setAttribute('role','group');tabs.setAttribute('aria-label','Character Studio views');
  window.studioDecorateModeTab?.(library,'layers');window.studioDecorateModeTab?.(profile,'character');
  tabs.append(library,profile);root.append(tabs,status,body);host.append(root);
  api.character_projects().then(rows=>{projects=rows;if(view==='profile')edit()}).catch(notify);
  list().catch(notify);
 };
})();


