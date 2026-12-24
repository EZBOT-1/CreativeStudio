(() => {
 const e=(kind,text,cls)=>{const node=document.createElement(kind);if(text!=null)node.textContent=text;if(cls)node.className=cls;return node};
 window.mountSubtitleDubbing=(host,voice=null)=>{
  const api=pywebview.api,root=e('details',null,'card'),toolbar=e('div',null,'actions'),rows=e('div'),status=e('p','','note');
  status.setAttribute('role','status');
  root.append(e('summary','Subtitles & Dub Track'),e('p',voice?'Import SRT/VTT, edit cues and generate their spoken audio with the selected local voice model, or attach your own WAV. Translation is not automatic.':'Import SRT/VTT or use a timed local Faster-Whisper result. Edit text and timings, then save subtitles or align existing WAV clips. No translation or voice cloning runs here.','note'),toolbar,status,rows);
  host.append(root);
  let records=[],busy=false,dirty=false;
  function button(text,run,target=toolbar){const node=e('button',text);node.type='button';node.onclick=run;target.append(node);return node}
  async function task(fn){
   if(busy)return;
   busy=true;root.setAttribute('aria-busy','true');
   try{await fn()}catch(error){status.textContent=String(error)}finally{busy=false;root.setAttribute('aria-busy','false')}
  }
  async function load(latest){
   if(dirty&&!window.confirm('Replace unsaved subtitle edits?'))return;
   await task(async()=>{const source=await api.dub_load_subtitles(latest);if(source){
    records=source.cues.map(cue=>({...cue,audio:null}));dirty=false;draw();
    status.textContent='Loaded '+records.length+' subtitle cues from '+source.name+'.';
   }});
  }
  button('Import SRT / VTT',()=>load(false));
  button('Use latest timed transcript',()=>load(true));
  button('Add cue',()=>{if(busy||records.length>=300)return;const start=Math.max(0,...records.map(cue=>cue.end_ms||0));records.push({start_ms:start,end_ms:start+1500,text:'',audio:null});dirty=true;draw()});
  async function synthesize(cue){if(!cue.text.trim())throw Error('Enter cue text before generating.');const generated=await voice.generate(cue.text,message=>status.textContent=message);if(!generated?.audio?.token)throw Error('Voice generation did not return a usable dubbing clip.');cue.audio=generated.audio;cue.preview=generated.clip;cue.generatedText=cue.text;dirty=true;draw();status.textContent='Cue speech ready. Review timing before exporting.';}
  if(voice){button('Generate missing cue speech',()=>task(async()=>{for(const cue of records)if(!cue.audio)await synthesize(cue)}));button('Cancel speech generation',()=>voice.cancel?.());}
  function payload(){return records.map(({start_ms,end_ms,text})=>({start_ms,end_ms,text}))}
  for(const ext of ['.srt','.vtt'])button('Save '+ext.slice(1).toUpperCase(),()=>task(async()=>{
   if(await api.dub_export_subtitles(payload(),ext)){dirty=false;status.textContent='Saved '+ext.slice(1).toUpperCase()+' subtitles.';}
  }));
  button('Export aligned WAV',()=>task(async()=>{
   status.textContent='Aligning selected WAV clips locally…';
   const result=await api.dub_export_audio(payload(),records.map(cue=>cue.audio?.token||null));
   status.textContent=result?'Saved '+(result.duration_ms/1000).toFixed(3)+' seconds of aligned 48 kHz stereo audio.':'Export canceled.';
  }));
  function draw(){
   rows.replaceChildren();
   if(!records.length){rows.append(e('p','Import subtitles or add a cue.','note'));return}
   records.forEach((cue,index)=>{
    const card=e('fieldset'),choices=e('div',null,'template-input-choices');
    card.append(e('legend','Cue '+(index+1)),choices);
    for(const [name,key,kind] of [['Start in milliseconds','start_ms','number'],['End in milliseconds','end_ms','number'],['Subtitle text','text','textarea']]){
     const label=e('label',name),input=e(kind==='textarea'?'textarea':'input');
     if(kind==='number'){input.type='number';input.min=0;input.max=7200000;input.step=1;}
     else {input.maxLength=3000;input.rows=2;}
     input.value=cue[key]??'';
     input.oninput=()=>{cue[key]=kind==='number'?(Number.isFinite(input.valueAsNumber)?input.valueAsNumber:null):input.value;dirty=true;};
     label.append(input);choices.append(label);
    }
    const links=e('div',null,'actions');card.append(links);
    const waveLabel=e('span',cue.audio?.name||'No WAV attached','note');links.append(waveLabel);
    button('Choose WAV',()=>task(async()=>{const selected=await api.dub_pick_wav();if(selected){cue.audio=selected;cue.preview=null;cue.generatedText=null;dirty=true;draw();}}),links);
    if(voice)button(cue.audio?'Regenerate cue speech':'Generate cue speech',()=>task(()=>synthesize(cue)),links);
    if(cue.preview?.url){const player=e('audio');player.controls=true;player.src=cue.preview.url;player.setAttribute('aria-label','Cue '+(index+1)+' generated audio');card.append(player,e('p','Duration: '+Number(cue.preview.duration).toFixed(2)+' seconds; cue window: '+((cue.end_ms-cue.start_ms)/1000).toFixed(2)+' seconds. Check alignment.','note'));if(cue.generatedText!==cue.text)card.append(e('p','The cue text has changed since this audio was generated. Regenerate if needed.','note'));}
    if(cue.audio)button('Remove WAV link',()=>{if(!busy){cue.audio=null;cue.preview=null;cue.generatedText=null;dirty=true;draw();}},links);
    button('Remove cue',()=>{if(!busy){records.splice(index,1);dirty=true;draw();}},links);
    rows.append(card);
   });
  }
  draw();
 };
})();

