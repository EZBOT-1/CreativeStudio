(() => {
 const make=(tag,label,cls)=>{const node=document.createElement(tag);if(label)node.textContent=label;if(cls)node.className=cls;return node};
 const colors={
  dark:['Studio Dark','#0e1116','#9b87ff'],midnight:['Midnight','#0a1526','#89aaff'],
  light:['Studio Light','#f1f3fa','#6244c5'],oled:['OLED Black','#000000','#9b87ff'],
  lagoon:['Lagoon','#091b20','#68e3ce'],ember:['Ember','#201418','#ffb284'],
  system:['Follow Windows','#66728a','#9b87ff'],custom:['Custom','#141a29','#9b87ff'],
 };
 const styles={glass:'Glass',solid:'Solid',classic:'Classic'};
 const colorFields={bg:'Background',panel:'Panels',raised:'Controls',text:'Text',muted:'Secondary text',line:'Borders'};
 const advancedColorKeys=['background','panel','card','input','button','buttonHover','buttonText','text','muted','border','divider','highlight'];
 const advancedTokens={background:'--bg',panel:'--panel',text:'--text',muted:'--muted',border:'--line'};
 const colorDefaults=['#10121c','#1b1f30','#252b40','#f0f3ff','#b0b9cf','#39435b'];
 const ranges={uiScale:[.85,1.35,.05,1],uiRadius:[0,24,1,14],opacity:[62,100,1,82]};
 const defaults={theme:'dark',style:'glass',density:'comfortable',accent:'#9b87ff',uiScale:1,uiRadius:14,opacity:82,gradient:true,motion:false,icon_style:'original',icon_color:'#9b87ff'};
 const names={uiScale:'Text size',uiRadius:'Corner rounding',opacity:'Panel opacity',gradient:'Gradient lighting',motion:'Reduce motion'};
 const system=matchMedia('(prefers-color-scheme: dark)');
 const validHex=value=>typeof value==='string'&&/^#[0-9a-f]{6}$/i.test(value);
 const skinKeys=Object.keys(colorFields).map(key=>'custom--'+key);
 const read=(key,fallback)=>{try{return JSON.parse(localStorage.getItem(key))??fallback}catch{return fallback}};
 function validated(values){
  const target={...defaults};
  if(!values||typeof values!=='object')return target;
  for(const [key,options] of Object.entries({theme:colors,style:styles,density:{compact:1,comfortable:1},icon_style:{original:1,simple:1,solid:1}}))
   if(Object.hasOwn(options,values[key]))target[key]=values[key];
  for(const key of ['accent','icon_color',...skinKeys,...advancedColorKeys.map(name=>'advanced--'+name)])if(validHex(values[key]))target[key]=values[key];
  for(const [key,[min,max]] of Object.entries(ranges))
   if(typeof values[key]==='number'&&values[key]>=min&&values[key]<=max)target[key]=values[key];
  for(const key of ['gradient','motion'])if(typeof values[key]==='boolean')target[key]=values[key];
  return target;
 }
 function profile(value){
  if(typeof value?.name!=='string'||!value.name.trim()||value.name.length>60||!value.preferences||typeof value.preferences!=='object'||Array.isArray(value.preferences))return null;
  return {name:value.name.trim(),preferences:validated(value.preferences)};
 }
 const local={theme:localStorage.theme,accent:localStorage.accent,...read('studio-appearance',{})};
 for(const key of skinKeys)if(localStorage[key])local[key]=localStorage[key];
 for(const key of ['uiScale','uiRadius','gradient','motion'])local[key]??=read('studio-ui-'+key,undefined);
 let prefs=validated(local);
 let profiles=read('studio-appearance-profiles',[]);
 profiles=Array.isArray(profiles)?profiles.map(profile).filter(Boolean).slice(0,24):[];
 let queued,refresh=()=>{},refreshProfiles=()=>{},nativeRevision=0;
 const pendingKey='studio-appearance-save-pending', syncedKey='studio-appearance-native-synced';
 let nativeWrite=Promise.resolve();
 function saveSnapshot(rev,style){
  const snapshot={...prefs,profiles};
  localStorage.setItem(pendingKey,'1');
  const work=nativeWrite.then(async()=>{
   // A newer change replaces an unsent snapshot; never apply writes out of order.
   if(rev!==nativeRevision)return;
   const result=await pywebview.api.appearance_preferences(snapshot);
   if(rev===nativeRevision){
    localStorage.removeItem(pendingKey);localStorage.setItem(syncedKey,'1');showNative(result,style);
   }
   return result;
  });
  nativeWrite=work.catch(()=>{});
  return work;
 }

 function showNativeGlass(result,style){if(style===prefs.style)document.body.dataset.nativeGlass=String(style==='glass'&&result?.native_glass===true)}
 function showBrand(result){
  const src=result?.icon_src;
  if(typeof src!=='string'||!(src==='assets/app-icon.png'||/^data:image\/png;base64,[A-Za-z0-9+/=]+$/.test(src))||src.length>800000)return false;
  document.documentElement.style.setProperty('--studio-brand-image','url("'+src+'")');
  document.querySelectorAll('.logo img,.home-studio-art img').forEach(img=>{img.src=src});
  document.querySelectorAll('link[rel=icon]').forEach(link=>{link.href=src==='assets/app-icon.png'?'assets/app-icon.ico':src});
  return true;
 }
 function showNative(result,style){showNativeGlass(result,style);return showBrand(result)}
 window.studioIconPreferences=()=>({icon_style:prefs.icon_style,icon_color:prefs.icon_color,accent:prefs.accent});
 window.studioApplyIcon=async(style,color)=>{
  if(!['original','simple','solid'].includes(style)||!validHex(color))throw new Error('Choose a valid icon style and color.');
  if(!window.pywebview?.api?.appearance_preferences)throw new Error('Open Creative Studio to update the desktop icon.');
  const previous={...prefs};
  prefs=validated({...prefs,icon_style:style,icon_color:color});apply();persist(false);
  const rev=++nativeRevision;
  try{
   const result=await saveSnapshot(rev,prefs.style);
   if(rev!==nativeRevision)return {...result,in_app_icon:false};
   const visible=showNative(result,prefs.style);
   return {...result,in_app_icon:visible};
  }catch(error){if(rev===nativeRevision){prefs=validated(previous);apply();persist(false);localStorage.removeItem(pendingKey);}throw error}
 };
 function apply(){
  const body=document.body;
  for(const key of Object.keys(colors))body.classList.remove(key);
  body.classList.add(prefs.theme==='system'?(system.matches?'dark':'light'):prefs.theme);
  body.dataset.studioStyle=prefs.style;
  if(prefs.style!=='glass'||prefs.opacity>=100)body.dataset.nativeGlass='false';
  body.dataset.studioDensity=prefs.density;
  body.classList.toggle('gradient-accent',prefs.gradient);
  body.classList.toggle('reduce-motion',prefs.motion);
  document.documentElement.style.setProperty('--accent',prefs.accent);
  body.style.setProperty('--ui-scale',prefs.uiScale);
  body.style.setProperty('--studio-radius',prefs.uiRadius+'px');
  body.style.setProperty('--studio-round-scale',String(prefs.uiRadius/14));
  body.style.setProperty('--studio-surface-opacity',prefs.opacity+'%');
  Object.keys(colorFields).forEach((key,index)=>{
   if(prefs.theme==='custom')body.style.setProperty('--'+key,prefs['custom--'+key]||colorDefaults[index]);
   else body.style.removeProperty('--'+key);
  });
  const advanced=[];
  for(const key of advancedColorKeys){
   const value=prefs['advanced--'+key],surface=advancedTokens[key];
   if(value){body.style.setProperty('--cs-advanced-'+key,value);if(surface)body.style.setProperty(surface,value);advanced.push(key);}
   else body.style.removeProperty('--cs-advanced-'+key);
  }
  body.dataset.studioAdvanced=advanced.join(' ');
  const [r,g,b]=prefs.accent.slice(1).match(/../g).map(value=>{const c=parseInt(value,16)/255;return c<=.04045?c/12.92:((c+.055)/1.055)**2.4});
  body.style.setProperty('--accent-ink',.2126*r+.7152*g+.0722*b>.179?'#101020':'#fff');
  refresh();
  document.dispatchEvent(new Event('studio-appearance-updated'));
 }
 function persist(native=true,immediate=false){
  localStorage.setItem('studio-appearance',JSON.stringify(prefs));
  localStorage.setItem('studio-appearance-profiles',JSON.stringify(profiles));
  localStorage.theme=prefs.theme;localStorage.accent=prefs.accent;
  for(const key of skinKeys){if(prefs[key])localStorage[key]=prefs[key];else localStorage.removeItem(key)}
  for(const key of ['uiScale','uiRadius','gradient','motion'])localStorage['studio-ui-'+key]=prefs[key];
  clearTimeout(queued);
  const rev=++nativeRevision,style=prefs.style;
  if(native){
   // The browser cache is written synchronously; restart can finish an interrupted save.
   localStorage.setItem(pendingKey,'1');
   if(window.pywebview?.api?.appearance_preferences){
    const save=()=>saveSnapshot(rev,style).catch(error=>console.error(error));
    if(immediate)void save();else queued=setTimeout(save,120);
   }
  }
 }
 function change(values,immediate=false){prefs=validated({...prefs,...values});apply();persist(true,immediate)}
 function useLook(values){prefs=validated(values);apply();persist();}
 window.studioAdvancedAppearancePrefs=()=>Object.fromEntries(advancedColorKeys.filter(key=>prefs['advanced--'+key]).map(key=>[key,prefs['advanced--'+key]]));
 window.studioApplyAdvancedAppearance=(key,value)=>{
   if(!advancedColorKeys.includes(key)||value!==null&&!validHex(value))return false;
   const next={...prefs}; if(value===null)delete next['advanced--'+key];else next['advanced--'+key]=value.toLowerCase();
   useLook(next);return true;
 };
 window.studioFlushAppearanceSaves=async()=>{clearTimeout(queued);if(localStorage.getItem(pendingKey)==='1'&&window.pywebview?.api?.appearance_preferences)await saveSnapshot(nativeRevision,prefs.style);await nativeWrite;};
 window.studioResetAppearanceDefaults=async(saved)=>{
  localStorage.removeItem(pendingKey);localStorage.setItem(syncedKey,'1');
  prefs=validated(saved||{});apply();persist(false);
  if(window.pywebview?.api?.appearance_preferences){
   const rev=nativeRevision,style=prefs.style;
   try{const result=await pywebview.api.appearance_preferences();if(rev===nativeRevision)showNative(result,style)}
   catch(error){console.warn(error)}
  }
 };
 let restoring=false;
 async function restore(){
  if(restoring||!window.pywebview?.api?.appearance_preferences)return;
  restoring=true;const previousRevision=nativeRevision;
  try{
   const saved=await pywebview.api.appearance_preferences();
   // A slow native read must not overwrite a control the user changed meanwhile.
   if(previousRevision!==nativeRevision)return;
   const pending=localStorage.getItem(pendingKey)==='1';
   const legacy=localStorage.getItem(syncedKey)!=='1';
   const disk=validated(saved);
   const diskProfiles=Array.isArray(saved?.profiles)?saved.profiles.map(profile).filter(Boolean).slice(0,24):[];
   let migrate=pending;
   if(!pending){
    const combined={...disk};
    if(legacy){
     // A previous build may have written defaults at launch before loading its cached look.
     // Import only the validated, non-default pieces that native storage did not retain.
     for(const [key,value] of Object.entries(prefs)){
      if(value!==defaults[key]&&disk[key]===defaults[key]){combined[key]=value;migrate=true}
     }
     const additions=profiles.filter(item=>!diskProfiles.some(row=>row.name===item.name));
     if(additions.length&&diskProfiles.length<24){diskProfiles.push(...additions.slice(0,24-diskProfiles.length));migrate=true}
    }
    prefs=validated(combined);
    profiles=diskProfiles;refreshProfiles();
   }
   apply();showNative(saved,prefs.style);
   // A normal launch hydrates memory/cache only. Never rewrite the user's profile with defaults.
   persist(migrate,true);
   if(!migrate&&Object.keys(saved||{}).some(k=>Object.hasOwn(defaults,k)))localStorage.setItem(syncedKey,'1');
  }catch(error){console.warn(error)}finally{restoring=false;}
 }
 system.addEventListener('change',apply);
 apply();
 if(window.pywebview?.api?.appearance_preferences)restore();
 else window.addEventListener('pywebviewready',restore,{once:true});

 window.mountStudioAppearance=(root,background)=>{
  root.replaceChildren(make('h2','Appearance'));
  const preview=make('div',null,'appearance-preview');
  preview.append(make('span','Creative Studio','appearance-preview-nav'));
  const sample=make('div',null,'appearance-preview-content');
  sample.append(make('strong','Live preview'),make('span','Create','appearance-preview-button'));preview.append(sample);
  root.append(preview);
  const fieldset=(title,cls)=>{
   const group=make('fieldset',null,cls);group.append(make('legend',title));root.append(group);return group;
  };
  const styleGroup=fieldset('Window style','appearance-choices');
  const glassNote=make('p','Glass uses translucent panels without fading text. Windows Acrylic is used when available; otherwise the glass effect remains inside the app.','note');root.append(glassNote);
  const styleButtons=Object.entries(styles).map(([id,label])=>{
   const button=make('button',label,'appearance-choice');button.dataset.style=id;button.onclick=()=>change({style:id});styleGroup.append(button);return button;
  });
  const palette=fieldset('Color theme','appearance-choices appearance-palettes');
  const paletteButtons=Object.entries(colors).map(([id,[label,bg,accent]])=>{
   const button=make('button',null,'appearance-palette');button.dataset.theme=id;
   const swatch=make('span',null,'appearance-swatch');swatch.style.setProperty('--swatch-bg',bg);swatch.style.setProperty('--swatch-ink',accent);
   button.append(swatch,make('span',label));
   button.onclick=()=>change(id==='custom'?{theme:id}:{theme:id,accent});
   palette.append(button);return button;
  });
  const controls=make('div',null,'appearance-controls');root.append(controls);
  const basicResets=new Map();
  function field(target,label,input,key){
   input.setAttribute('aria-label',label);
   if(!key){
    const row=make('label',null,'appearance-field');
    row.append(make('span',label),input);target.append(row);return input;
   }
   const row=make('div',null,'appearance-field appearance-field-resettable'),caption=make('label',label);
   input.id='studio-appearance-basic-'+key;caption.htmlFor=input.id;
   const reset=make('button',null,'appearance-field-reset');
   reset.type='button';reset.dataset.preference=key;
   reset.setAttribute('aria-label','Reset '+label+' to default');
   reset.title='Reset '+label+' to default';
   const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
   svg.setAttribute('viewBox','0 0 20 20');svg.setAttribute('aria-hidden','true');
   const path=document.createElementNS('http://www.w3.org/2000/svg','path');
   path.setAttribute('d','M5.5 6.5a6 6 0 1 1-1.3 6.1M5.5 3.5v3H2.5');
   svg.append(path);reset.append(svg);
   reset.onclick=()=>{if(!reset.disabled){change({[key]:defaults[key]},true);if(!input.disabled)input.focus();else styleButtons.find(item=>item.dataset.style===prefs.style)?.focus();}};
   basicResets.set(key,reset);
   row.append(caption,input,reset);target.append(row);return input;
  }
  const accent=field(controls,'Accent color',make('input'),'accent');accent.type='color';accent.oninput=()=>change({accent:accent.value});accent.onchange=()=>change({accent:accent.value},true);
  const density=field(controls,'Navigation spacing',make('select'),'density');
  density.add(new Option('Comfortable','comfortable'));density.add(new Option('Compact','compact'));density.onchange=()=>change({density:density.value});
  const sliders={};
  for(const [key,[min,max,step]] of Object.entries(ranges)){
   const input=field(controls,names[key],make('input'),key);input.type='range';input.min=min;input.max=max;input.step=step;input.oninput=()=>change({[key]:Number(input.value)});sliders[key]=input;
  }
  const switches={};
  for(const key of ['gradient','motion']){
   const input=field(controls,names[key],make('input'),key);input.type='checkbox';input.setAttribute('role','switch');input.oninput=()=>change({[key]:input.checked});switches[key]=input;
  }
  const custom=fieldset('Custom theme colors','appearance-controls appearance-custom');
  const colorInputs=Object.entries(colorFields).map(([key,label])=>{
   const input=field(custom,label,make('input'));input.type='color';input.oninput=()=>change({['custom--'+key]:input.value});return input;
  });
  root.append(background);
  const saved=fieldset('Saved looks','appearance-saved');
  const selector=field(saved,'Saved look',make('select'));
  const buttons=make('div',null,'actions');saved.append(buttons);
  const status=make('p',null,'note');status.setAttribute('role','status');saved.append(status);
  const action=(label,run)=>{const button=make('button',label);button.onclick=run;buttons.append(button);return button};
  const selected=()=>profiles[Number(selector.value)] || null;
  const use=action('Apply',()=>{if(selected())useLook(selected().preferences)});
  action('Save current look…',()=>{
   const dialog=make('dialog',null,'studio-dialog'),form=make('form'),name=make('input');
   name.required=true;name.maxLength=60;name.autofocus=true;dialog.append(form);
   form.append(make('h2','Save current look'));field(form,'Name',name);
   const save=make('button','Save','primary'),cancel=make('button','Cancel');
   cancel.type='button';cancel.onclick=()=>dialog.close();
   form.append(save,cancel);form.onsubmit=event=>{
    event.preventDefault();const item=profile({name:name.value,preferences:prefs});
    if(!item)return;
    if(profiles.length>=24){status.textContent='Remove a saved look before adding another.';dialog.close();return}
    profiles.push(item);persist();listProfiles(profiles.length-1);status.textContent='Look saved.';dialog.close();
   };
   dialog.onclose=()=>dialog.remove();document.body.append(dialog);dialog.showModal();
  });
  const file=make('input');file.type='file';file.accept='.json,application/json';file.hidden=true;saved.append(file);
  action('Import…',()=>file.click());
  file.onchange=async()=>{
   try{
    const source=file.files[0];if(!source)return;
    if(source.size>16000)throw Error('Choose a Creative Studio look smaller than 16 KB.');
    if(profiles.length>=24)throw Error('Remove a saved look before adding another.');
    const contents=JSON.parse(await source.text());
    const item=contents.format==='creative-studio-look'&&contents.version===1&&profile(contents);
    if(!item)throw Error('Choose a Creative Studio look file.');
    profiles.push(item);persist();listProfiles(profiles.length-1);useLook(item.preferences);status.textContent='Look imported and applied.';
   }catch(error){status.textContent=error.message}finally{file.value=''}
  };
  action('Export…',async()=>{
   const item=selected()||{name:'Creative Studio',preferences:prefs};
   const data={format:'creative-studio-look',version:1,...item};
   try{
    if(window.pywebview?.api?.export_appearance_look)status.textContent=await pywebview.api.export_appearance_look(data);
    else{
     const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));
     const link=make('a');link.href=url;link.download='Creative Studio Look.json';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
    }
   }catch(error){status.textContent=String(error)}
  });
  const remove=action('Remove saved look',()=>{
   if(!selected())return;
   profiles.splice(Number(selector.value),1);persist();listProfiles();status.textContent='Saved look removed.';
  });
  function listProfiles(index){
   selector.replaceChildren(new Option('Choose a saved look','none'),...profiles.map((item,i)=>new Option(item.name,i)));
   selector.value=index===undefined?'none':String(index);selector.onchange();
  }
  selector.onchange=()=>use.disabled=remove.disabled=!selected();
  listProfiles();
  refreshProfiles=listProfiles;
  refresh=()=>{
   styleButtons.forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.style===prefs.style)));
   paletteButtons.forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.theme===prefs.theme)));
   accent.value=prefs.accent;density.value=prefs.density;
   for(const [key,reset] of basicResets){
    const value=prefs[key],base=defaults[key];
    const modified=key==='accent'?value.toLowerCase()!==base.toLowerCase():value!==base;
    reset.disabled=!modified;
   }
   for(const [key,input] of Object.entries(sliders)){input.value=prefs[key];input.disabled=key==='opacity'&&prefs.style!=='glass';input.title=key==='uiRadius'?prefs[key]+' px':Math.round(prefs[key]*(key==='uiScale'?100:1))+'%'}
   for(const [key,input] of Object.entries(switches))input.checked=prefs[key];
   custom.hidden=prefs.theme!=='custom';
   colorInputs.forEach((input,i)=>input.value=prefs[skinKeys[i]]||colorDefaults[i]);
  };
  refresh();
 };
})();
