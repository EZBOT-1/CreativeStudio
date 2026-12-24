window.openFlatCutout=async function(mode='cutout'){
 const relief=mode==='relief',kind=relief?'layered-relief':'flat-cutout';
 const e=(tag,text,cls)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n};
 const host=document.querySelector('#page');host.dataset.kind=kind;host.replaceChildren();
 document.querySelector('#title').textContent=relief?'Layered Color Print':'Flat 3D Cutout';document.querySelector('#subtitle').textContent='Design in millimeters · Export solid printable color parts';
 const workspace=e('div',null,'studio-generation print-workspace'),form=e('section',null,'card'),preview=e('section',null,'card'),controls=e('div',null,'post-settings-grid'),status=e('p','Choose an image to begin.');
 status.setAttribute('role','status');let source=false,busy=false,exporting=false,loading=false,lastResult='',resultSource='',processedUrl='',seenBackground='',sourceName='',seenExport='',ratio=1,lastInfo=null,localMessage='';
 const choose=e('button',null,'view-drop flat-cutout-source'),image=e('img'),file=e('input'),chooseLabel=e('span','Choose or drop an image');
 file.type='file';file.accept='image/*';file.hidden=true;choose.type='button';image.hidden=true;image.alt='Source artwork';choose.append(chooseLabel,image);choose.dataset.imageLibrary='true';choose.onclick=()=>file.click();
 const storageKey='print-settings:'+kind;let saved={};try{saved=JSON.parse(localStorage[storageKey]||'{}')}catch{}
 const fields={};
 function number(key,label,value,min,max,step=.1,parent=controls){
  const row=e('label'),input=e('input');row.append(e('span',label),input);input.type='number';input.min=min;input.max=max;input.step=step;input.value=saved[key]??value;input.required=true;input.setAttribute('aria-label',label);fields[key]=input;parent.append(row);return input;
 }
 function select(key,label,choices,parent=controls){const row=e('label'),input=e('select');row.append(e('span',label),input);for(const [value,name] of choices)input.add(new Option(name,value));input.value=saved[key]??choices[0][0];input.setAttribute('aria-label',label);fields[key]=input;parent.append(row);return input}
 function check(label,value,parent){const row=e('label',null,'print-check'),input=e('input');input.type='checkbox';input.checked=value;row.append(input,e('span',label));parent.append(row);return input}
 const width=number('width_mm','Width (mm)',150,relief?10:1,1000,.01),height=number('height_mm','Height (mm)',50,1,1000,.01);
 const lock=check('Keep image proportions',saved.lock_ratio!==false,controls);lock.onchange=()=>{if(lock.checked)height.value=(Number(width.value)/ratio).toFixed(2);persist()};
 width.addEventListener('input',()=>{if(lock.checked)height.value=(Number(width.value)/ratio).toFixed(2)});height.addEventListener('input',()=>{if(lock.checked)width.value=(Number(height.value)*ratio).toFixed(2)});
 if(relief){number('base_mm','Base thickness (mm)',1,.4,10);number('layer_mm','Printer layer height (mm)',.2,.08,.4,.01);number('layers_per_color','Layers per color',1,1,10,1);number('border_mm','Border width (mm)',1,0,20);}
 else{number('thickness_mm','Base thickness (mm)',3,.2,100);number('artwork_raise_mm','Artwork height above base (mm)',.4,0,5);select('attachment','Top attachment',[['none','No attachment'],['keychain','Keychain · ring hole'],['bookmark','Bookmark · ribbon slot']]); select('edge_style','Front edge',[['round','Rounded'],['chamfer','Chamfer'],['square','Square']]);number('rounding_mm','Edge radius / chamfer (mm)',.4,0,20);}
 const corners=select('corner_style','Outline corners',[['original','Follow image / square plate'],['round','Rounded corners'],['chamfer','Chamfered corners']]);number('corner_mm','Corner radius / chamfer (mm)',2,0,100);
 select('background','Outline',[['auto','Detect image outline'],['alpha','Follow transparency'],['rectangle','Full rectangular plate']]);if(!relief){const row=e('label'),color=e('input');row.append(e('span','Sides and back color'),color);color.type='color';color.value=saved.edge_color||'#000000';fields.edge_color=color;controls.append(row);}
 const advanced=e('details',null,'post-subsection'),advancedBody=e('div',null,'post-settings-grid');advanced.append(e('summary','Image and print detail'),advancedBody);
 number('brightness','Brightness',1,.25,2,.05,advancedBody);number('contrast','Contrast',1,.25,3,.05,advancedBody);number('tolerance','Background sensitivity',20,0,100,1,advancedBody);
 if(!relief){number('detail_mm','Smallest color detail (mm)',.3,.1,1,.05,advancedBody);number('color_depth_mm','Colored face depth (mm)',.6,.1,10,.1,advancedBody);}
 const invert=relief?check('Reverse color height order',!!saved.invert,advancedBody):null;
 const colors=select('color_count','Filament colors',[[2,'2 colors'],[4,'4 colors'],[8,'8 colors'],[16,'16 colors']]);
 const paletteRow=e('label'),palette=e('textarea');paletteRow.append(e('span','Your filament colors (optional)'),palette);palette.placeholder='#000000, #555555, #AAAAAA, #FFFFFF';palette.rows=2;palette.value=(saved.palette||[]).join(', ');palette.setAttribute('aria-label','Custom filament colors');
 const paletteNote=e('p',relief?'Leave blank for automatic colors. For your own palette, list colors in the order you want to print.':'Leave blank for automatic colors, or enter your filament colors as hex codes.','note');
 const removal=e('div',null,'actions'),method=e('select'),remove=e('button','Remove background'),restore=e('button','Restore original'),savePNG=e('button','Save transparent PNG');
 method.add(new Option('Plain background · logos','plain'));method.add(new Option('AI subject · photos','ai'));method.setAttribute('aria-label','Background removal method');restore.hidden=savePNG.hidden=true;removal.append(method,remove,restore,savePNG);
 const actions=e('div',null,'actions'),run=e('button',relief?'Create layered print':'Create printable cutout','primary'),cancel=e('button','Cancel'),reset=e('button','Reset settings');actions.append(run,cancel,reset);
 const result=e('div',null,'print-result'),summary=e('p',null,'note'),plan=e('pre',null,'print-plan'),palettePreview=e('img'),viewModes=e('div',null,'actions'),artView=e('button','Artwork preview'),printView=e('button','Print colors'),edit=e('button','Edit model'),exportButton=e('button','Export…','primary');
 palettePreview.alt='Printable palette preview';palettePreview.hidden=true;plan.hidden=true;viewModes.hidden=true;viewModes.append(printView,artView,edit,exportButton);
 result.append(studioEmptyState('printing'));
 preview.append(e('h2','Preview'),status,summary,result,palettePreview,viewModes,plan);form.append(e('h2','Image and dimensions'),choose,file,removal,controls,paletteRow,paletteNote,advanced,actions,e('p','3MF keeps the solid color parts. STL has no colors. Check the bed size and match filament colors in your slicer.','note'));
 if(relief)form.append(e('p','This creates opaque colored layers. Real filament transparency is not simulated. Manual color changes are listed by height and layer.','note'));
 workspace.append(form,preview);host.append(workspace);studioActionBar(actions,run,cancel,'Add a source image to continue.');studioProgressPreview(status,cancel);
 function read(){const values={};for(const [key,input] of Object.entries(fields)){if(!input.checkValidity())throw Error('Check '+input.getAttribute('aria-label')+'.');values[key]=input.type==='number'?input.valueAsNumber:input.value}
  values.color_count=Number(colors.value);values.colors=values.color_count;values.palette=palette.value.split(/[\s,;]+/).map(x=>x.trim()).filter(Boolean);if(values.palette.some(x=>!/^#[0-9a-f]{6}$/i.test(x)))throw Error('Use filament colors such as #000000.');values.invert=!!invert?.checked;values.lock_ratio=lock.checked;return values;
 }
 function persist(){try{localStorage[storageKey]=JSON.stringify(read())}catch{}}
 form.addEventListener('change',persist);
 function update(){run.disabled=!source||busy||exporting;choose.disabled=remove.disabled=busy||exporting;remove.disabled||=!source;cancel.disabled=!busy&&!exporting;reset.disabled=busy||exporting;edit.disabled=exportButton.disabled=busy||exporting;for(const input of form.querySelectorAll('input,select,textarea'))input.disabled=busy||exporting;}
 async function refreshImage(){const info=await pywebview.api.flat_cutout_info();if(!form.isConnected)return;lastInfo=info;
  if(info.restore_settings){for(const [key,value] of Object.entries(info.restore_settings)){if(fields[key])fields[key].value=value}if(info.restore_settings.palette)palette.value=info.restore_settings.palette.join(', ');}
  if(info.image){image.src=info.image.url;image.hidden=false;chooseLabel.hidden=true;source=true;sourceName=info.source_id||'';restore.hidden=!info.has_original;image.onload=()=>{ratio=info.aspect_ratio||image.naturalWidth/image.naturalHeight;if(lock.checked)height.value=(Number(width.value)/ratio).toFixed(2)};}
  if(info.transparent){processedUrl=info.image?.url||'';savePNG.hidden=!processedUrl;}update();
 }
 function clearResult(){lastResult='';resultSource='';result.replaceChildren(studioEmptyState('printing'));summary.textContent='';palettePreview.hidden=plan.hidden=viewModes.hidden=true;}
 async function upload(selected){if(!selected||busy||exporting)return;loading=true;try{const data=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=reject;reader.readAsDataURL(selected)});await pywebview.api.flat_cutout_upload(selected.name,data);clearResult();await refreshImage();localMessage='Image ready. Choose your dimensions and create the print.';status.textContent=localMessage;}catch(error){status.textContent=String(error)}finally{loading=false;update()}}
 file.onchange=()=>upload(file.files[0]);choose.ondragover=event=>event.preventDefault();choose.ondrop=event=>{event.preventDefault();upload(event.dataTransfer.files[0])};
 remove.onclick=async()=>{try{const message=await pywebview.api.flat_cutout_remove_background(method.value,{tolerance:Number(fields.tolerance.value)});status.textContent=message;if(message==='Added to Tasks.'){busy=true;clearResult();update()}}catch(error){status.textContent=String(error)}};
 restore.onclick=async()=>{try{await pywebview.api.flat_cutout_restore_image();savePNG.hidden=true;await refreshImage();clearResult();status.textContent='Original image restored.'}catch(error){status.textContent=String(error)}};
 savePNG.onclick=async()=>{try{await pywebview.api.save_generated_asset(processedUrl)}catch(error){status.textContent=String(error)}};
 run.onclick=async()=>{try{const settings=read();persist();clearResult();const message=await (relief?pywebview.api.layered_relief_start(settings):pywebview.api.flat_cutout_start(settings));status.textContent=message;if(message==='Added to Tasks.'){busy=true;update()}}catch(error){status.textContent=String(error)}};
 cancel.onclick=async()=>{try{status.textContent=await (exporting?pywebview.api.print_export_cancel():pywebview.api.flat_cutout_cancel())}catch(error){status.textContent=String(error)}};
 reset.onclick=()=>{localStorage.removeItem(storageKey);localStorage.studio3DMode=kind;window.studioNavigate('three')};
 function showModel(url){const view=studioViewer(url);view.dataset.noEditShortcut='true';view.setAttribute('camera-orbit','0deg 25deg 110%');result.replaceChildren(view);palettePreview.hidden=true;}
 artView.onclick=()=>{if(lastInfo?.artwork_model_url)showModel(lastInfo.artwork_model_url)};
 printView.onclick=()=>{if(lastInfo?.print_preview_url)showModel(lastInfo.print_preview_url)};
 edit.onclick=()=>window.openModelEditorFor('three');
 exportButton.onclick=()=>{
  const dialog=e('dialog',null,'studio-dialog print-export-dialog'),list=e('div',null,'print-export-options'),selected={},message=e('p',null,'note');
  dialog.append(e('h2','Export your print'),e('p','Choose one item, or select several to save a ZIP containing them.'));
  const choices=[['3mf','3MF · solid colors and filament parts'],['stl','STL · geometry without colors'],['glb','GLB · colored 3D preview'],['parts','Separate STL files for each color'],['palette','Printable colors image'],['artwork','Source artwork'],['settings','Editable print settings'],['plan','Filament and color-change plan']];
  for(const [key,label] of choices)selected[key]=check(label,key==='3mf',list);
  const buttons=e('div',null,'actions'),all=e('button','Select everything'),save=e('button','Export selected','primary'),close=e('button','Cancel');all.onclick=()=>{for(const input of Object.values(selected))input.checked=true};close.onclick=()=>dialog.close();
  save.onclick=async()=>{try{const keys=Object.entries(selected).filter(([,input])=>input.checked).map(([key])=>key);if(!keys.length)throw Error('Choose at least one item.');save.disabled=true;const response=await pywebview.api.print_export_start(keys);status.textContent=response;dialog.close();}catch(error){message.textContent=String(error)}finally{save.disabled=false}};
  buttons.append(all,save,close);dialog.append(list,message,buttons);dialog.onclose=()=>dialog.remove();dialog.addEventListener('click',event=>{if(event.target===dialog)dialog.close()});document.body.append(dialog);dialog.showModal();
 };
 await refreshImage();if(!lastInfo?.runtime_ready){const setup=e('button','Install mesh tools');setup.onclick=()=>reviewEngine('manual');form.append(setup);status.textContent='Install the shared Blender mesh runtime to create cutouts.'}
 let polling=false;
 const timer=setInterval(async()=>{
  if(!form.isConnected||host.dataset.kind!==kind){clearInterval(timer);return}if(polling||loading)return;polling=true;
  try{
   const [state,exportState]=await Promise.all([pywebview.api.flat_cutout_status(),pywebview.api.print_export_status()]);if(!form.isConnected)return;
   exporting=!!exportState.running;busy=!!state.running;update();
   const matches=state.source_id===sourceName||!sourceName;
   if(exporting){status.textContent=exportState.message;status.updateGeneration(exportState)}
   else if(matches&&(state.tool===kind||state.tool==='flat-background')){status.textContent=state.message;status.updateGeneration(state)}
   if(!busy&&matches&&state.tool==='flat-background'&&state.result&&state.result!==seenBackground){seenBackground=state.result;await refreshImage();}
   if(!busy&&matches&&state.tool===kind&&state.result&&state.result!==lastResult){
    lastResult=state.result;resultSource=state.result;lastInfo=await pywebview.api.flat_cutout_info();const info=await pywebview.api.preview_info('three');if(info?.url)showModel(info.url);viewModes.hidden=false;artView.hidden=!lastInfo.artwork_model_url;printView.hidden=!lastInfo.print_preview_url;
    if(state.print_report){const r=state.print_report;summary.textContent=r.dimensions_mm.map(n=>Number(n).toFixed(2)).join(' × ')+' mm · '+r.colors.length+' colors · '+r.parts+' solid parts · '+r.triangles.toLocaleString()+' triangles · '+r.resolution_mm+' mm detail';}
    if(!state.print_report&&Number.isInteger(info?.triangles))summary.textContent=info.triangles.toLocaleString()+' polygons (triangles)';
    if(state.filament_plan){plan.textContent=state.filament_plan;plan.hidden=false;}
   }
   if(!exporting&&!busy&&exportState.finished_at&&String(exportState.finished_at)!==seenExport){seenExport=String(exportState.finished_at);status.textContent=exportState.message;}
  }catch(error){status.textContent=String(error)}finally{polling=false}
 },800);update();
};
