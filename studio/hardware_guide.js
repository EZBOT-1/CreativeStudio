(() => {
 "use strict";
 const guide={"intro":"Creative Studio is a free Windows x64 creative workspace. Large AI model weights and optional runtimes are separate downloads. Use this guide to choose a recipe, not as a guarantee that every listed model runs on your computer.","backend":[["NVIDIA CUDA","The primary accelerated path in the managed Windows backends. A compatible installed NVIDIA driver is required; particular compiled kernels require newer architectures/drivers. Detection is not proof of successful inference."],["AMD / Intel graphics","Graphics adapters may be detected for display, but this Windows build does not ship or validate a managed ROCm, DirectML or Vulkan GPU inference route. Do not assume AMD/Intel GPU acceleration. Use CPU-capable recipes, or a separately configured compatible local server only where its integration is supported."],["CPU and RAM offload","CPU-capable models can work without dedicated VRAM; they still need enough RAM and may be much slower. Offloading applies only where the selected runtime/model supports it. Keep extra RAM available for Windows, model loading and context."],["Storage and estimates","All figures in this guide are selected-recipe estimates or explicitly labeled publisher references, not universal minimums or benchmarks. Model weights, runtime packages, cache, resolution, quantization and batch size affect requirements. Download GB is disk storage, not VRAM. Model Library shows individual available estimates and setup/validation status."]],"rows":[["Chat & coding","0 GB VRAM with CPU Qwen3 4B; model-specific for GPU chat.","Start with the built-in 4B assistant recipe (about 8 GB system RAM estimated). Bigger quantized Ollama or llama.cpp models can need much more RAM and/or VRAM; context length and GPU offload change the cost. The model weights are a separate download."],["Image generation & editing","About 6–8 GB VRAM for selected smaller image recipes; not a minimum.","Existing SD Turbo/SDXL recipes have 6–8 GB working-budget estimates. Larger FLUX, Qwen and custom workflows vary. Some ComfyUI/Diffusers recipes support CPU or RAM offload, often much slower; GPU-specific nodes may not."],["3D & texturing","6 GB VRAM publisher reference for TripoSR; Hunyuan3D 2.0 shape 6 GB, shape + texture 16 GB publisher reference.","Typical app Hunyuan/geometry estimates are 8–12 GB VRAM with 16–48 GB RAM, depending on recipe. Most integrated 3D/texturing/AI rigging routes require CUDA; TripoSR has a CPU-capable adapter. PixelArtistry compiled GPU runtime requires NVIDIA Ampere or later and a CUDA 12.8-capable driver. The Blackwell-only TRELLIS recipe enforces sm_120 and 16 GB VRAM; this does not apply to every TRELLIS variant."],["Video generation","About 10–12 GB VRAM for selected smaller templates, depending on model.","Examples in the catalog use estimated budgets of 10 GB for selected LTXV/1.3B and 12 GB for selected 5B templates. Resolution and frame count greatly change memory. Some models may require substantially more or GPU-only kernels. RIFE frame interpolation (not text-to-video) has a CPU-capable adapter."],["Voice & transcription","0 GB VRAM for supported CPU models; about 1–7 GB VRAM for selected smaller GPU speech recipes.","MOSS-TTS Nano ONNX, ZONOS3 Mini and Faster-Whisper have CPU adapters. Other supported speech adapters can use CUDA or CPU where explicitly supported. Qwen speech recipe is estimated at 7 GB VRAM; Breeze is CUDA-only and estimated at 11 GB."],["Music & audio","About 4–8 GB VRAM for selected small/medium music recipes.","MusicGen Small/Medium have 4/8 GB estimated GPU budgets. Some MusicGen, AudioLDM and audio postprocessing adapters support CPU. Large or specialized generation recipes are model-dependent and may require CUDA."],["AI rigging, World & training","No single minimum; AI rigging estimate about 12 GB VRAM, 32 GB RAM.","Manual mesh editing and printing tools are distinct from AI inference. AI world generation and media training depend on their model and runtime; some are reference-only or require additional setup. The local language training worker has a CPU route."]],"source":[["Free app and reviewable source","Creative Studio is distributed as a free beta Windows app. GitHub publishes release-specific source-review snapshots for inspection alongside available release assets. A snapshot may omit compiled components, weights, separately distributed dependencies or assets; it does not by itself establish a fully open-source license or reproducible build. Check release version, terms and third-party model licenses."],["Installer provenance","Current beta installers are not publisher-signed. Windows may identify an unknown publisher. Keep security checks enabled; review the official release, exact installer version, published checksum and source snapshot before running. A matching checksum establishes identity, not proof of safety."],["Optional models and services","The app does not bundle large AI weights. Some models require publisher access or specific licenses; optional connected services may have separate terms or charges. A catalog entry is not proof that a model is installed or locally inference-tested."]]};
 const e=(tag,text,cls)=>{const node=document.createElement(tag);if(text!=null)node.textContent=text;if(cls)node.className=cls;return node};
 const add=(parent,title,body)=>{const section=e('section',null,'card');section.style.minWidth='0';section.append(e('h3',title),e('p',body));parent.append(section)};
 function hardwareSummary(h){
   const node=e('section',null,'card');
   node.dataset.hardwareSummary='true';
   node.append(e('h3','This computer'));
   if(!h||typeof h!=='object'||h.scanning){node.append(e('p',h?.scanning?'Hardware scan in progress. The guide is still available.':'Hardware scan unavailable. The guide is still available.','note'));return node}
   const cards=Array.isArray(h.gpus)?h.gpus:[];
   const list=e('ul');
   for(const gpu of cards){
     const vram=typeof gpu.vram_gb==='number'&&Number.isFinite(gpu.vram_gb)&&gpu.vram_gb>0?gpu.vram_gb.toFixed(1)+' GiB VRAM':'VRAM not reported';
     list.append(e('li',String(gpu.name||'Graphics adapter')+' · '+vram));
   }
   if(cards.length)node.append(list);
   else node.append(e('p','No graphics adapter reported by this scan.'));
   const ram=typeof h.ram_gb==='number'&&Number.isFinite(h.ram_gb)&&h.ram_gb>0?h.ram_gb.toFixed(1)+' GiB system RAM':'System RAM not reported';
   node.append(e('p',ram));
   if(h.cuda_driver_detected===true)node.append(e('p','NVIDIA CUDA driver detected. Model/runtime compatibility still needs validation.','note'));
   else if(h.cuda_driver_detected===false)node.append(e('p','No compatible NVIDIA CUDA driver reported. Look for an explicitly CPU-capable recipe.','note'));
   else node.append(e('p','CUDA driver detection unavailable. Review the selected runtime before downloading.','note'));
   return node;
 }
 function open(){
   const current=document.querySelector('dialog[data-hardware-guide][open]');if(current){current.focus();return}
   const modal=e('dialog',null,'studio-dialog');modal.dataset.hardwareGuide='true';modal.setAttribute('aria-label','Hardware and compatibility');modal.style.overflowWrap='anywhere';
   const title=e('h2','Hardware & compatibility'),intro=e('p',guide.intro),summary=hardwareSummary(null),body=e('div');
   modal.append(title,intro,summary,body);
   body.append(e('h2','Memory guide by studio'),e('p','Selected-recipe estimates and publisher references, not universal minimums. Check Model Library for the exact model and variant.','note'));
   const memoryGrid=e('div');memoryGrid.style.display='grid';memoryGrid.style.gridTemplateColumns='repeat(auto-fit,minmax(min(100%,300px),1fr))';memoryGrid.style.gap='10px';
   for(const [title,budget,detail] of guide.rows){
      const row=e('section',null,'card');row.style.minWidth='0';row.style.margin='0';row.append(e('h3',title),e('strong',budget),e('p',detail));memoryGrid.append(row);
   }
   body.append(memoryGrid,e('h2','GPU backends & planning'));
   for(const [title,description] of guide.backend)add(body,title,description);
   body.append(e('h2','Source, license & downloads'));
   for(const [title,desc] of guide.source)add(body,title,desc);
   const technical=e('details'),technicalHeading=e('summary','Technical hardware details'),technicalData=e('pre','Hardware scan unavailable.','metrics');
   technicalData.style.whiteSpace='pre-wrap';technicalData.style.overflowWrap='anywhere';technical.append(technicalHeading,technicalData);body.append(technical);
   const actions=e('div',null,'actions'),scan=e('button','Scan again'),close=e('button','Close'),scanNote=e('p',null,'note');scanNote.setAttribute('role','status');actions.append(scan,close);modal.append(scanNote,actions);
   close.type=scan.type='button';close.onclick=()=>modal.close();modal.addEventListener('close',()=>modal.remove(),{once:true});
   document.body.append(modal);modal.showModal();
   let timer=null,generation=0;
   function renderHardware(h){const old=modal.querySelector('[data-hardware-summary]');if(old)old.replaceWith(hardwareSummary(h));technicalData.textContent=h?JSON.stringify(h,null,2):'Hardware scan unavailable.'}
   async function fetchHardware(){
      const version=++generation;clearTimeout(timer);
      try{const h=await window.pywebview.api.hardware_state();if(!modal.isConnected||version!==generation)return;renderHardware(h);if(h?.scanning===true)timer=setTimeout(fetchHardware,1500)}
      catch(_){if(modal.isConnected&&version===generation)renderHardware(null)}
   }
   scan.onclick=async()=>{scan.disabled=true;try{await window.pywebview.api.rescan_hardware();if(modal.isConnected){scanNote.textContent='Hardware rescan requested.';await fetchHardware()}}catch(_){if(modal.isConnected)scanNote.textContent='Hardware rescan unavailable.'}finally{scan.disabled=false}};
   modal.addEventListener('close',()=>{++generation;clearTimeout(timer)},{once:true});
   void fetchHardware();
 }
 function button(){const b=e('button','Hardware & compatibility','home-shortcut');b.type='button';b.title='Check memory budgets, supported hardware and release information';b.onclick=open;return b}
 window.studioHardwareGuide={open,button};
})();
