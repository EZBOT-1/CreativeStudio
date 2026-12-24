/* Shared presentation for tool controls. Existing inputs keep their handlers and values. */
(() => {
 const node=(tag,text,cls)=>{const el=document.createElement(tag);if(text)el.textContent=text;if(cls)el.className=cls;return el};
 window.studioOptionRow=(label,settings=null,caption=null)=>{
  label.classList.add('studio-option-row');
  if(!settings&&!caption)return label;
  const row=node('div',null,'studio-option-with-settings');
  if(label.parentNode)label.before(row);
  row.append(label);
  if(settings){settings.classList.add('studio-option-settings');row.append(settings)}
  if(caption){caption.classList.add('studio-option-caption');caption.classList.remove('note');label.append(caption)}
  return row;
 };
 window.studioSectionCard=(details,heading=null,expanded=false)=>{
  details.classList.add('studio-section-card');
  if(heading){details.prepend(node('summary',heading));details.open=expanded}
  return details;
 };
 window.studioActionBar=(row,primary,cancel=null,reason=null)=>{
  if(!row||!primary||row.classList.contains('studio-action-bar'))return;
  row.classList.add('studio-action-bar');
  primary.classList.add('studio-main-action');
  if(cancel)cancel.classList.add('studio-cancel-action');
  const inputs=row.parentElement;
  if(inputs?.matches('.studio-generation > .card:first-child,.print-workspace > .card:first-child')){
   const shell=node('div',null,'studio-input-shell');
   inputs.before(shell);
   inputs.classList.add('studio-input-scroll');
   shell.append(inputs,row);
   const prompt=inputs.querySelector(':scope > .template-prompt,:scope > textarea#simple-prompt:not([hidden]),:scope > textarea:not([hidden]):first-of-type');
   if(prompt){
    prompt.classList.add('studio-fixed-prompt');
    row.prepend(prompt);
   }
   const page=shell.closest('#page');
   const size=()=>{
    if(!shell.isConnected){resize.disconnect();return}
    const offset=Math.max(0,shell.getBoundingClientRect().top+(page?.scrollTop||0));
    shell.style.setProperty('--studio-input-top',Math.round(offset)+'px');
   };
   const resize=new ResizeObserver(size);
   if(page)resize.observe(page);
   requestAnimationFrame(size);
  }
  if(!reason)return;
  const hint=node('small',null,'studio-action-hint');
  hint.id='studio-action-hint-'+(++nextHint);
  primary.setAttribute('aria-describedby',hint.id);
  row.append(hint);
  const refresh=()=>{
   const why=primary.disabled?(cancel&&!cancel.disabled&&!cancel.hidden?(cancel.dataset.generationStatus||'Starting…'):typeof reason==='function'?reason():reason):'';
   if(hint.textContent!==why)hint.textContent=why;
   hint.hidden=!why;
  };
  const observer=new MutationObserver(refresh);
  observer.observe(primary,{attributes:true,attributeFilter:['disabled']});
  if(cancel)observer.observe(cancel,{attributes:true,attributeFilter:['disabled','hidden','data-generation-status']});
  refresh();
 };
 window.studioBindProgressCancel=(card,cancel)=>{
  if(!cancel)return;
  const action=node('button','Cancel','studio-progress-cancel');
  action.type='button';action.onclick=()=>cancel.click();
  const refresh=()=>{action.hidden=cancel.disabled||cancel.hidden};
  new MutationObserver(refresh).observe(cancel,{attributes:true,attributeFilter:['disabled','hidden']});
  refresh();card.querySelector('.generation-preview-header').append(action);
 };
 let nextHint=0;
 const excluded='.chat-messages,.chat-composer,.studio-output-card,.catalog-card,.model-card,.studio-recent-output';
 function migrate(root){
  if(!(root instanceof Element)||root.closest(excluded))return;
  const selector='input[type=checkbox],details';
  const controls=root.matches(selector)?[root,...root.querySelectorAll(selector)]:root.querySelectorAll(selector);
  for(const item of controls){
   if(item.closest(excluded))continue;
   if(item.matches('details')){
    if(item.firstElementChild?.matches('summary')&&!item.matches('.tasks-menu,.recent-action-menu'))studioSectionCard(item);
   }else{
    const label=[...item.labels||[]].find(el=>el.contains(item));
    if(label&&!label.classList.contains('studio-option-row'))studioOptionRow(label);
   }
  }
 }
 const page=document.querySelector('#page');
 if(page){
  migrate(page);
  new MutationObserver(records=>{
   for(const record of records)for(const added of record.addedNodes)migrate(added);
  }).observe(page,{childList:true,subtree:true});
 }
 new MutationObserver(records=>{
  for(const record of records)for(const added of record.addedNodes){
   if(added instanceof Element&&(added.matches('dialog')||added.closest('dialog')))migrate(added);
  }
 }).observe(document.body,{childList:true,subtree:true});
})();

// Reuse the same generated-image picker for every explicitly image-only input.
function studioImageDeadline(promise,ms=30000){
 let timeout;
 return Promise.race([promise,new Promise((_,reject)=>{timeout=setTimeout(()=>reject(Error('This image is taking too long. Close this window, then try again or browse for a file.')),ms)})]).finally(()=>clearTimeout(timeout));
}
document.addEventListener('click',async event=>{
 const trigger=event.target.closest('[data-image-library="true"]');
 if(!trigger||trigger.disabled||(!trigger.ondrop&&!trigger.studioGeneratedSelect))return;
 event.preventDefault();event.stopImmediatePropagation();
 const dialog=document.createElement('dialog');
 dialog.className='studio-dialog image-source-dialog';
 dialog.innerHTML='<div class="image-source-head"><h2>Choose an image</h2><button type="button" aria-label="Close">x</button></div><button type="button" class="primary">Browse files.</button><h3>Generated images</h3><input type="search" aria-label="Filter generated images" placeholder="Search by file name"><p role="status" class="note">Loading images.</p><div class="image-source-grid"></div>';
 const [close,browse]=dialog.querySelectorAll('button');
 const grid=dialog.querySelector('.image-source-grid'),status=dialog.querySelector('p'),search=dialog.querySelector('input');
 const active=()=>dialog.open&&trigger.isConnected&&!trigger.disabled;
 let pending=false,controller,thumbObserver,revision=0;
 const thumbQueue=[],thumbCache=new Map();let thumbRunning=0;
 const thumbPump=()=>{
  while(dialog.open&&thumbRunning<3&&thumbQueue.length){
   const {image,row}=thumbQueue.shift();if(!image.isConnected)continue;
   if(thumbCache.has(row.url)){image.src=thumbCache.get(row.url);continue;}
   thumbRunning++;
   studioImageDeadline(pywebview.api.generated_image_thumbnail(row.url),10000)
    .then(url=>{if(dialog.open&&typeof url==='string'&&url.startsWith('data:image/png;base64,')){thumbCache.set(row.url,url);if(image.isConnected)image.src=url}})
    .catch(()=>{if(image.isConnected)image.alt='Preview unavailable'})
    .finally(()=>{thumbRunning--;thumbPump()});
  }
 };
 if(typeof pywebview.api.generated_image_thumbnail==='function'&&typeof IntersectionObserver==='function'){
  thumbObserver=new IntersectionObserver(entries=>{for(const entry of entries)if(entry.isIntersecting){thumbObserver.unobserve(entry.target);const row=entry.target.imageSourceRow;thumbQueue.push({image:entry.target,row})}thumbPump()},{root:grid,rootMargin:'160px'});
 }
 const selected=new Map(),multiple=trigger.dataset.imageLibraryMultiple==='true';
 const footer=document.createElement('button');footer.type='button';footer.className='primary';footer.textContent='Use selected images';footer.hidden=!multiple;footer.disabled=true;dialog.append(footer);
 close.onclick=()=>dialog.close();
 browse.onclick=()=>{dialog.close();trigger.onclick?.()};
 dialog.onclose=()=>{revision++;controller?.abort();thumbObserver?.disconnect();thumbQueue.splice(0);dialog.remove()};
 document.body.append(dialog);dialog.showModal();
 async function choose(rows){
  if(pending)return;
  pending=browse.disabled=footer.disabled=true;status.textContent='Preparing image'+(rows.length>1?'s':'')+'.';
  controller=new AbortController();const ticket=++revision;const stillActive=()=>active()&&ticket===revision;
  try{
   if(trigger.studioGeneratedSelect){
    await studioImageDeadline(Promise.resolve(trigger.studioGeneratedSelect(multiple?rows:rows[0],stillActive)));
   }else{
    const dt=new DataTransfer();
    for(const row of rows){
     // The desktop already serves these local generated output URLs to the thumbnails.
     // Fetch a File directly, skipping the large base64 round-trip through pywebview.
     if(row.size>100_000_000)throw Error('Choose an image smaller than 100 MB.');
     const response=await studioImageDeadline(fetch(row.url.split('/').map(encodeURIComponent).join('/'),{signal:controller.signal}));
     if(!response.ok)throw Error('The generated image is no longer available.');
     const blob=await studioImageDeadline(response.blob());
     if(blob.size>100_000_000)throw Error('Choose an image smaller than 100 MB.');
     const ext=row.name.split('.').pop().toLowerCase();
     dt.items.add(new File([blob],row.name,{type:'image/'+(ext==='jpg'?'jpeg':ext)}));
    }
    if(stillActive())trigger.dispatchEvent(new DragEvent('drop',{dataTransfer:dt,cancelable:true}));
   }
   if(dialog.open)dialog.close();
  }catch(error){revision++;if(dialog.open)status.textContent=String(error);controller.abort()}
  finally{pending=browse.disabled=false;footer.disabled=!selected.size}
 }
 try{
  const rows=await studioImageDeadline(pywebview.api.dashboard_outputs('Image'),15000);
  if(!dialog.open)return;
  function show(){
   thumbObserver?.disconnect();thumbQueue.splice(0);grid.replaceChildren();
   const query=search.value.toLowerCase().trim();
   const matches=rows.filter(row=>row.name.toLowerCase().includes(query));
   status.textContent=matches.length?'':rows.length?'No matching images.':'Images you create in Creative Studio will appear here.';
   for(const row of matches){
    const tile=document.createElement('button'),image=document.createElement('img'),name=document.createElement('span');
    tile.type='button';tile.title=name.textContent=row.name;image.alt='';image.loading='lazy';image.decoding='async';
    if(!thumbObserver)image.src=row.url.split('/').map(encodeURIComponent).join('/');
    if(thumbCache.has(row.url))image.src=thumbCache.get(row.url);
    tile.append(image,name);grid.append(tile);
    if(thumbObserver&&!thumbCache.has(row.url)){image.imageSourceRow=row;thumbObserver.observe(image)}
    if(multiple)tile.setAttribute('aria-pressed',String(selected.has(row.url)));
    tile.onclick=()=>{
     if(pending)return;
     if(!multiple){void choose([row]);return}
     if(selected.has(row.url))selected.delete(row.url);else if(selected.size<4)selected.set(row.url,row);else{status.textContent='Choose up to four images.';return}
     tile.setAttribute('aria-pressed',String(selected.has(row.url)));footer.disabled=!selected.size;
     status.textContent=selected.size?selected.size+' selected.':'';
    };
   }
  }
  footer.onclick=()=>void choose([...selected.values()]);
  search.oninput=show;show();
 }catch(error){if(dialog.open)status.textContent='Could not load generated images. '+String(error)}
},true);
