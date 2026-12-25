/* Offline waveform, trim, gain, preview and export. Browser decoding; no model, upload or FFmpeg process. */
(() => {
 const make=(tag,label,cls)=>{const node=document.createElement(tag);if(label)node.textContent=label;if(cls)node.className=cls;return node};
 const MAX_WAV_BYTES=64*1024**2;
 function makeWav(buffer,from,to,gain){
  const rate=buffer.sampleRate,channels=buffer.numberOfChannels;
  const first=Math.max(0,Math.min(buffer.length-1,Math.round(from*rate)));
  const count=Math.max(1,Math.min(buffer.length,Math.round(to*rate))-first);
  const size=channels*count*2;
  if(size>MAX_WAV_BYTES)throw new Error('Choose a shorter selection; maximum WAV output is 64 MB.');
  const bytes=new ArrayBuffer(44+size), view=new DataView(bytes);
  function tag(offset,t){for(let i=0;i<t.length;i++)view.setUint8(offset+i,t.charCodeAt(i))}
  tag(0,'RIFF');view.setUint32(4,36+size,true);tag(8,'WAVE');tag(12,'fmt ');
  view.setUint32(16,16,true);view.setUint16(20,1,true);view.setUint16(22,channels,true);
  view.setUint32(24,rate,true);view.setUint32(28,channels*rate*2,true);
  view.setUint16(32,channels*2,true);view.setUint16(34,16,true);tag(36,'data');view.setUint32(40,size,true);
  const planes=Array.from({length:channels},(_,i)=>buffer.getChannelData(i));
  for(let f=0,offset=44;f<count;f++)for(let c=0;c<channels;c++,offset+=2){
   const sample=Math.max(-1,Math.min(1,planes[c][first+f]*gain));
   view.setInt16(offset,Math.round(sample*(sample<0?32768:32767)),true);
  }
  return new Blob([bytes],{type:'audio/wav'});
 }
 function mountMixer(){
  const root=make('details',null,'audio-studio-mixer');
  root.append(make('summary','Multitrack mixer'),make('p','Place up to four local clips on a timeline. Trim, adjust gain, or mute each clip. Export creates a new stereo WAV.','note'));
  const file=make('input');file.type='file';file.accept='audio/*,.wav,.mp3,.flac,.ogg,.m4a';file.hidden=true;
  const tools=make('div',null,'actions'),rows=make('div',null,'audio-mix-rows'),note=make('p','Add a clip to start.','note');
  note.setAttribute('role','status');
  const player=make('audio');player.controls=true;player.hidden=true;player.setAttribute('aria-label','Mix playback preview');
  const add=make('button','Add audio track'),preview=make('button','Preview mix'),save=make('button','Download mixed WAV','primary');
  for(const button of [add,preview,save])button.type='button';
  tools.append(add,preview,save,file);root.append(tools,note,rows,player);
  const rate=48000, maxDuration=180, maxBytes=80*1024**2, tracks=[];
  let busy=false,previewUrl=null,serial=0;
  const clearPreview=()=>{player.pause();player.removeAttribute('src');player.hidden=true;if(previewUrl)URL.revokeObjectURL(previewUrl);previewUrl=null};
  const observer=new MutationObserver(()=>{if(!root.isConnected){observer.disconnect();clearPreview()}});
  queueMicrotask(()=>{if(root.isConnected)observer.observe(root.parentElement,{childList:true}),observer.observe(root.closest('#page')||root.parentElement,{childList:true})});
  function duration(track){return (track.end-track.start)/rate}
  function placement(){return Math.max(0,...tracks.map(t=>t.mute?0:t.position/rate+duration(t)))}
  function show(){
   add.disabled=busy||tracks.length===4;
   preview.disabled=save.disabled=busy||!placement();
   const end=Math.max(1,...tracks.map(t=>t.position/rate+duration(t)));
   for(const track of tracks){
    track.row.classList.toggle('audio-mix-muted',track.mute);
    track.block.style.left=(100*track.position/rate/end)+'%';
    track.block.style.width=(100*duration(track)/end)+'%';
    track.timeline.setAttribute('aria-label','Track occupies '+(track.position/rate).toFixed(2)+' to '+(track.position/rate+duration(track)).toFixed(2)+' seconds');
   }
  }
  function createTrack(audio,name){
   const id=++serial,t={audio,name,start:0,end:audio.length,position:0,gain:0,mute:false};
   const row=make('article',null,'audio-mix-track'),header=make('header'),options=make('div',null,'audio-studio-controls'),
      timeline=make('div',null,'audio-mix-timeline'),block=make('span');
   t.row=row;t.block=block;t.timeline=timeline;timeline.setAttribute('role','img');timeline.append(block);
   const remove=make('button','Remove track '+id);remove.type='button';remove.onclick=()=>{
    tracks.splice(tracks.indexOf(t),1);row.remove();clearPreview();show();add.focus();
   };
   header.append(make('strong',name),make('span',audio.duration.toFixed(3)+' s','note'),remove);
   function input(key,label,max,min,step){
    const container=make('label',label),n=make('input');
    n.type='number';n.step=step;n.min=min;n.max=max;n.setAttribute('aria-label','Track '+id+' '+label);
    function reset(){n.value=key==='gain'?t[key]:(t[key]/rate).toFixed(3)}reset();
    n.onchange=()=>{
     const v=n.valueAsNumber,x=key==='gain'?v:Math.min(key==='end'?audio.length:Infinity,Math.round(v*rate));
     const next={...t,[key]:x};
     if(!Number.isFinite(x)||v<min||v>max+.0005||next.start>=next.end||
        next.position+next.end-next.start>maxDuration*rate){
      note.textContent='Check trim bounds and keep the mix within three minutes.';reset();return;
     }
     t[key]=x;clearPreview();show();note.textContent='Mix updated. '+placement().toFixed(3)+' seconds.';reset();
    };
    container.append(n);options.append(container);
   }
   input('position','Position (seconds)',maxDuration,0,.001);
   input('start','Trim start (seconds)',audio.duration,0,.001);
   input('end','Trim end (seconds)',audio.duration,0,.001);
   input('gain','Gain (dB)',12,-48,.5);
   const mute=make('input');mute.type='checkbox';mute.setAttribute('role','switch');mute.setAttribute('aria-label','Mute track '+id);
   const label=make('label','Mute');label.append(mute);options.append(label);
   mute.onchange=()=>{t.mute=mute.checked;clearPreview();show()};
   row.append(header,timeline,options);rows.append(row);tracks.push(t);
  }
  add.onclick=()=>file.click();
  file.onchange=async()=>{
   const candidate=file.files[0];file.value='';
   if(!candidate||busy||tracks.length>=4)return;
   if(candidate.size>20*1024**2){note.textContent='Choose a clip under 20 MB.';return}
   busy=true;show();note.textContent='Decoding clip…';
   let ctx;
   try{
    ctx=new AudioContext({sampleRate:rate});
    const audio=await ctx.decodeAudioData(await candidate.arrayBuffer());
    if(!root.isConnected)return;
    if(audio.sampleRate!==rate||audio.numberOfChannels>2||audio.duration>maxDuration)
     throw Error('Choose a mono or stereo clip with a duration under three minutes.');
    const used=tracks.reduce((sum,t)=>sum+t.audio.numberOfChannels*t.audio.length*4,0);
    if(used+audio.numberOfChannels*audio.length*4>maxBytes)throw Error('Mix has reached its 80 MB decoded audio limit.');
    createTrack(audio,candidate.name);clearPreview();note.textContent='Added '+candidate.name+'.';
   }catch(error){note.textContent=error.message||String(error)}
   finally{if(ctx)void ctx.close();busy=false;show()}
  };
  function renderMix(){
   const frameCount=Math.max(0,...tracks.map(t=>t.mute?0:t.position+t.end-t.start));
   if(frameCount===0)throw Error('Add or unmute an audio track first.');
   const channels=[new Float32Array(frameCount),new Float32Array(frameCount)];let clipped=false;
   for(const t of tracks){
    if(t.mute)continue;
    const gain=10**(t.gain/20),left=t.audio.getChannelData(0),
      right=t.audio.numberOfChannels===2?t.audio.getChannelData(1):left;
    for(let i=t.start,iOut=t.position;i<t.end;i++,iOut++){channels[0][iOut]+=left[i]*gain;channels[1][iOut]+=right[i]*gain}
   }
   for(const channel of channels)if(channel.some(v=>Math.abs(v)>1)){clipped=true;break}
   const data={sampleRate:rate,numberOfChannels:2,length:frameCount,getChannelData:i=>channels[i]};
   return {blob:makeWav(data,0,frameCount/rate,1),clipped};
  }
  function finish(wantPreview){
   if(busy||!placement())return;
   try{
    const {blob,clipped}=renderMix(),url=URL.createObjectURL(blob);
    if(wantPreview){clearPreview();previewUrl=url;player.src=url;player.hidden=false;void player.play().catch(()=>{})}
    else{
     const l=make('a');l.href=url;l.download='CreativeStudio Mix.wav';root.append(l);l.click();l.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
    }
    note.textContent=(wantPreview?'Mix preview ready.':'Stereo mix downloaded.')+(clipped?' Peaks clipped. Lower track gain and try again.':'');
   }catch(error){note.textContent=error.message||String(error)}
  }
  preview.onclick=()=>finish(true);save.onclick=()=>finish(false);show();return root;
 }
 window.mountStudioAudioEdit=page=>{
  const panel=make('section',null,'card audio-studio-edit');
  const file=make('input');file.type='file';file.accept='audio/*,.wav,.mp3,.flac,.ogg,.m4a';file.setAttribute('aria-label','Choose audio file');
  const note=make('p','Choose a local audio file. The original is not changed.','note');note.setAttribute('role','status');
  const canvas=make('canvas');canvas.width=1000;canvas.height=160;canvas.role='img';canvas.setAttribute('aria-label','Audio waveform and selected interval');canvas.hidden=true;
  const controls=make('div',null,'audio-studio-controls'), actions=make('div',null,'actions'), player=make('audio');
  player.controls=true;player.hidden=true;player.setAttribute('aria-label','Trim preview');
  function number(label,min,max,step,value){const row=make('label',label),n=make('input');n.type='number';n.min=min;n.max=max;n.step=step;n.value=value;row.append(n);controls.append(row);return n}
  const start=number('Start (seconds)',0,0,.001,0),end=number('End (seconds)',0,0,.001,0),gain=number('Volume (dB)',-48,12,.5,0);
  const preview=make('button','Preview edit'),save=make('button','Download WAV','primary');
  preview.type=save.type='button';actions.append(preview,save);
  panel.append(make('h2','Waveform & trim'),make('p','Choose an audio file, set the start and end, and adjust its volume. Preview the edit before saving a new 16-bit PCM WAV.'),file,note,canvas,controls,actions,player,mountMixer(),make('p','Sound-effect generation and dubbing are not available in this local workspace.','note'));page.append(panel);
  let audio=null,name='',previewUrl=null,request=0;
  function cleanup(){player.pause();player.removeAttribute('src');player.hidden=true;if(previewUrl)URL.revokeObjectURL(previewUrl);previewUrl=null}
  const observer=new MutationObserver(()=>{if(!panel.isConnected){observer.disconnect();cleanup()}});
  observer.observe(page,{childList:true});
  function selection(){
   const a=start.valueAsNumber,b=end.valueAsNumber,db=gain.valueAsNumber;
   return audio&&Number.isFinite(a)&&Number.isFinite(b)&&gain.validity.valid&&Number.isFinite(db)&&a>=0&&b<=audio.duration+.0005&&b-a>=.001 ? [a,Math.min(b,audio.duration),10**(db/20)] : null;
  }
  function render(){
   const range=selection();preview.disabled=save.disabled=!range;
   start.disabled=end.disabled=gain.disabled=!audio;
   if(!audio){canvas.hidden=true;return}
   canvas.hidden=false;
   const ctx=canvas.getContext('2d'),w=canvas.width,h=canvas.height;
   ctx.clearRect(0,0,w,h);
   if(range){ctx.fillStyle='#8471e646';ctx.fillRect(w*range[0]/audio.duration,0,w*(range[1]-range[0])/audio.duration,h)}
   const channels=Array.from({length:audio.numberOfChannels},(_,i)=>audio.getChannelData(i));
   ctx.strokeStyle='#a89cff';ctx.lineWidth=1.4;ctx.beginPath();
   for(let x=0;x<w;x++){let low=0,high=0;const from=Math.floor(x*audio.length/w),to=Math.max(from+1,Math.floor((x+1)*audio.length/w));const stride=Math.max(1,Math.floor((to-from)/64));
    for(const samples of channels)for(let i=from;i<to;i+=stride){low=Math.min(low,samples[i]);high=Math.max(high,samples[i]);}
    ctx.moveTo(x,h*(.5-high*.45));ctx.lineTo(x,h*(.5-low*.45));
   }
   ctx.stroke();
  }
  async function load(candidate){
   if(!candidate)return;
   const id=++request;audio=null;cleanup();render();
   if(candidate.size>20*1024**2){note.textContent='Choose an audio file under 20 MB.';return}
   note.textContent='Decoding audio…';
   let context;
   try{
    const AudioDecode=window.AudioContext||window.webkitAudioContext;if(!AudioDecode)throw new Error('Audio decoding is not available in this browser.');
    context=new AudioDecode();const decoded=await context.decodeAudioData(await candidate.arrayBuffer());
    if(id!==request||!panel.isConnected)return;
    if(decoded.duration>600||decoded.numberOfChannels>2)throw new Error('Choose a mono or stereo clip no longer than 10 minutes.');
    audio=decoded;name=candidate.name;start.value=0;end.max=start.max=decoded.duration.toFixed(3);end.value=end.max;gain.value=0;
    note.textContent=name+' · '+decoded.duration.toFixed(2)+' s · '+(decoded.numberOfChannels===1?'Mono':'Stereo');
   }catch(error){if(id===request)note.textContent=error.message||'This audio format could not be decoded.'}
   finally{if(context)void context.close();if(id===request)render()}
  }
  file.onchange=()=>void load(file.files[0]);
  for(const input of [start,end,gain])input.oninput=()=>{cleanup();render()};
  preview.onclick=()=>{try{const range=selection();if(!range)return;cleanup();previewUrl=URL.createObjectURL(makeWav(audio,...range));player.src=previewUrl;player.hidden=false;void player.play().catch(()=>{});}catch(error){note.textContent=String(error)}};
  save.onclick=()=>{try{
   const range=selection();if(!range)return;
   const url=URL.createObjectURL(makeWav(audio,...range)),link=make('a');link.href=url;
   link.download=name.replace(/\.[^.]+$/,'')+' - Edited.wav';panel.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }catch(error){note.textContent=String(error)}};
  render();
 };
})();

