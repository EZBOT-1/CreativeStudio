(() => {
 const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n};
 window.openGameCreationStudio=host=>{
  const api=pywebview.api,card=el('section',null,'card studio-game-starter'),form=el('form');
  card.append(el('h1','Game Creation Studio'),el('p','Build an editable local Godot 4 exploration starter. Collect three beacons and walk to the exit. This does not export a game or add console/VR support.','note'));
  const label=el('label',null,'world-entry-field studio-game-name'),name=el('input');name.required=true;name.maxLength=64;name.value='Signal Garden';window.studioDraft.bind('game-starter','project-name',name);label.append(el('span','Project name'),name);form.append(label);
  const status=el('p','','note'),result=el('div');
  status.setAttribute('role','status');
  let busy=false;
  const selections={};
  function field(id,title,description,optional=false){
   const block=el('section'),heading=el('h3',title),value=el('p',description,'note'),browse=el('button','Browse');
   function set(choice){selections[id]=choice?.token||null;value.textContent=choice?.label||description;if(optional)clear.disabled=!choice;}
   browse.type='button';
   browse.onclick=async()=>{if(busy)return;try{const choice=await api.game_starter_pick(id);if(choice)set(choice)}catch(err){status.textContent=String(err)}};
   const clear=el('button','Clear');clear.type='button';clear.disabled=true;clear.onclick=()=>{if(!busy)set(null)};
   const actions=el('div',null,'actions');actions.append(browse);block.append(heading,value,actions);
   if(id==='godot'){
    const find=el('button','Find installed Godot');find.type='button';
    find.onclick=async()=>{
     if(busy)return;
     try{
      const option=await api.game_starter_detect();
      if(option){set(option);status.textContent='Godot candidate selected. It will be checked and run when you create the project.';}
      else status.textContent='No Godot executable found in PATH or known Godot folders. Use Browse.';
     }catch(err){status.textContent=String(err)}
    };
    actions.append(find);
   }
   if(optional)actions.append(clear);form.append(block);
  }
  field('folder','Save under','Choose an existing parent folder. The starter gets its own new folder.');
  field('godot','Godot 4 executable (optional)','Choose your installed Godot to run a headless import and playability check. Without it, the project is saved but not verified.',true);
  field('glb','Decorative GLB (optional)','Only self-contained GLB up to 64 MiB. Decoration has no collision or navmesh.',true);
  const build=el('button','Create Godot project','primary');build.type='submit';
  form.append(build,status,result);card.append(form);host.append(card);
  form.onsubmit=async event=>{
   event.preventDefault();if(busy)return;
   if(!selections.folder){status.textContent='Choose a project parent folder first.';return}
   busy=true;build.disabled=true;result.replaceChildren();
   status.textContent=selections.godot?'Creating project and running Godot checks…':'Creating project…';
   try{
    const out=await api.game_starter_build(name.value,selections.folder,selections.godot,selections.glb);
    const verification=out.verification;
    status.textContent=verification?.verified?'Saved and verified in Godot '+verification.version+'.':
       (verification?'Saved, but Godot verification did not pass.':'Saved. Godot verification was not requested.');
    const open=el('button','Open project folder');open.type='button';
    open.onclick=async()=>{try{await api.game_starter_open_folder(out.project.token)}catch(err){status.textContent=String(err)}};
    result.append(el('p',out.project.label),open);
    if(verification?.detail){
     const details=el('details');details.append(el('summary','Godot check output'),el('pre',verification.detail));result.append(details);
    }
   }catch(err){status.textContent=String(err)}finally{busy=false;build.disabled=false}
  };
 };
})();
