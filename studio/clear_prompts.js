/* Clear temporary prompts only. Explicitly opted-in studio drafts remain local. */
(()=>{
 const selector='#simple-prompt,#assistant-changes,.chat-card textarea,#page[data-kind="templates"] textarea,.studio-dialog textarea';
 function clearDraftStorage(){for(const key of Object.keys(localStorage))if(/^(prompt-|draft-)/.test(key))localStorage.removeItem(key)}
 clearDraftStorage();
 window.addEventListener('beforeunload',()=>{document.querySelectorAll(selector).forEach(input=>{if(!window.studioDraft?.has(input))input.value=''});clearDraftStorage()});
 function wire(){for(const name of ['image_to_3d','create_3d','assistant_images','create_voice','create_music','generate_section_model','catalog_generate','template_start','chat_send']){
  const original=pywebview.api[name];if(!original||original.promptClearing)continue;
  const wrapped=async(...args)=>{const fields=[...document.querySelectorAll(selector)].map(input=>[input,input.value]);const result=await original(...args);if(typeof result==='string'&&/^(Added to Tasks\.|Generating|Generation queued)/i.test(result)){for(const [input,value] of fields)if(input.isConnected&&input.value===value&&!window.studioDraft?.has(input))input.value='';if(name==='image_to_3d'||name==='template_start')document.dispatchEvent(new CustomEvent('generationaccepted',{detail:{method:name,uploaded:name==='image_to_3d'&&!!args[1]}}));clearDraftStorage()}return result};wrapped.promptClearing=true;pywebview.api[name]=wrapped;
 }}
 if(window.pywebview)wire();else window.addEventListener('pywebviewready',wire,{once:true});
})();
