'use strict';
(() => {
    const field=document.getElementById('message'), composer=document.getElementById('compose');
    if(!field||!composer)return;
    const row=document.createElement('div');row.className='phone-dictation-row';
    const mic=document.createElement('button');mic.type='button';mic.id='phone-dictate';mic.className='phone-dictate';
    mic.setAttribute('aria-label','Start microphone dictation');mic.title='Dictate to your PC';
    mic.innerHTML='<svg aria-hidden="true" viewBox="0 0 24 24"><rect x="9" y="3" width="6" height="12" rx="3"/><path d="M5 11v1a7 7 0 0 0 14 0v-1M12 19v3m-3 0h6"/></svg><span>Dictate</span>';
    const label=mic.querySelector('span'),status=document.createElement('span');
    status.className='phone-dictate-status';status.id='phone-dictate-status';status.setAttribute('role','status');status.setAttribute('aria-live','polite');
    const cancel=document.createElement('button');cancel.id='phone-dictate-cancel';cancel.type='button';cancel.textContent='Cancel';cancel.hidden=true;
    row.append(status,cancel);field.insertAdjacentElement('afterend',row);
    const send=composer.querySelector('#send'),create=composer.querySelector('#phone-chat-create-trigger');
    const rail=document.createElement('span');rail.className='phone-compose-submit-rail';
    send.before(rail);if(create)rail.append(create);rail.append(mic,send);
    label.classList.add('sr-only');
    function syncPhoneDraft(){
        const textReady=Boolean(field.value.trim());
        const hasAttachments=typeof phoneDraftFiles!=='undefined'&&phoneDraftFiles.length>0;
        const ready=textReady||hasAttachments;
        rail.classList.toggle('has-text',ready);
        send.setAttribute('aria-hidden',String(!ready));
        send.tabIndex=ready?0:-1;send.inert=!ready;
        send.title=!textReady&&hasAttachments?'Add a message to send your attachments':'Send message';
    }
    field.addEventListener('input',syncPhoneDraft);
    field.addEventListener('change',syncPhoneDraft);
    window.addEventListener('pageshow',syncPhoneDraft);
    syncPhoneDraft();
    mic.setAttribute('aria-describedby','phone-dictate-status');
    mic.setAttribute('aria-pressed','false');
    const secure=()=>window.isSecureContext&&typeof navigator.mediaDevices?.getUserMedia==='function'&&typeof MediaRecorder!=='undefined';
    let active=null;
    const LIMIT=2200000,SECONDS=30;
    function ui(phase,text=''){
        label.textContent=phase==='recording'?'Stop':'Dictate';
        mic.setAttribute('aria-label',phase==='recording'?'Stop recording and transcribe':'Start microphone dictation');
        mic.classList.toggle('recording',phase==='recording');
        mic.setAttribute('aria-pressed',String(phase==='recording'));
        mic.disabled=phase==='opening'||phase==='transcribing';
        cancel.hidden=!['opening','recording','transcribing'].includes(phase);
        status.textContent=text;
    }
    function valid(turn){return active===turn&&connected&&sessionEpoch===turn.epoch&&activeView==='chat'&&!document.hidden;}
    function release(turn){
        clearTimeout(turn.timer);
        turn.stream?.getTracks().forEach(track=>track.stop());
        turn.stream=null;
    }
    function discard(text='Dictation canceled.'){
        const turn=active;
        active=null;
        if(turn){
            if(turn.recorder?.state==='recording')try{turn.recorder.stop();}catch{}
            release(turn);turn.abort?.abort();
            turn.chunks=[];
        }
        ui('idle',text);
    }
    function fail(turn,error){
        if(active!==turn)return;
        const message=error?.name==='NotAllowedError'?'Microphone access was denied. Check browser permissions.':error?.message||'Could not use the microphone.';
        discard(message);
    }
    function base64(blob){
        return new Promise((resolve,reject)=>{
            const reader=new FileReader();
            reader.onload=()=>resolve(String(reader.result).split(',',2)[1]);
            reader.onerror=()=>reject(new Error('Could not read the recording.'));
            reader.readAsDataURL(blob);
        });
    }
    function formats(){
        return ['audio/webm;codecs=opus','audio/mp4','audio/webm'].find(type=>typeof MediaRecorder.isTypeSupported==='function'&&MediaRecorder.isTypeSupported(type));
    }
    async function transcribe(turn){
        release(turn);
        if(!valid(turn)){if(active===turn)discard();return;}
        try{
            const mime=(turn.recorder.mimeType||turn.chunks[0]?.type||'').split(';')[0].toLowerCase();
            if(!['audio/webm','audio/mp4'].includes(mime))throw new Error('This browser’s microphone audio format is not supported.');
            if(!turn.size)throw new Error('Nothing was recorded. Try again.');
            const audio=new Blob(turn.chunks,{type:mime});turn.chunks=[];
            if(audio.size>LIMIT)throw new Error('Recording too large. Try a shorter message.');
            ui('transcribing','Transcribing on your paired PC…');
            const data=await base64(audio);
            if(!valid(turn))return;
            turn.abort=new AbortController();
            const response=await fetch('/api/dictate',{method:'POST',credentials:'same-origin',cache:'no-store',headers:{'Content-Type':'application/json'},
                body:JSON.stringify({mime,audio:data}),signal:turn.abort.signal});
            if(!valid(turn))return;
            let result;
            try{result=await response.json();}catch{throw new Error('The paired PC did not return a transcript. Try again.');}
            if(!response.ok)throw new Error(response.status===401?'Pair again before dictating.':result.error||'Local transcription failed.');
            if(typeof result.result!=='string'||!result.result.trim())throw new Error('No speech was recognized.');
            const words=result.result.trim();
            const current=field.value;
            const combined=current+((current&&!/\s$/.test(current))?' ':'')+words;
            if(combined.length>Number(field.maxLength||20000))throw new Error('Your draft is too long. Shorten the draft and try again.');
            field.value=combined;field.dispatchEvent(new Event('input',{bubbles:true}));
            active=null;ui('idle','Added to your draft. Review and send when ready.');
        }catch(error){fail(turn,error);}
    }
    async function start(){
        if(!secure()){
            ui('idle','Microphone dictation needs a trusted HTTPS connection and a supported browser. You can also use your phone keyboard’s dictation.');
            return;
        }
        if(!connected||activeView!=='chat')return;
        const turn={epoch:sessionEpoch,stream:null,recorder:null,chunks:[],size:0,abort:null};active=turn;
        ui('opening','Allow microphone access to record. Audio goes to your paired PC.');
        try{
            const stream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true},video:false});
            if(!valid(turn)){stream.getTracks().forEach(track=>track.stop());if(active===turn)discard();return;}
            turn.stream=stream;
            const mimeType=formats();
            const options={audioBitsPerSecond:32000,...(mimeType?{mimeType}:{})};
            try{turn.recorder=new MediaRecorder(stream,options);}
            catch{turn.recorder=new MediaRecorder(stream,mimeType?{mimeType}:undefined);}
            const recorder=turn.recorder;
            recorder.ondataavailable=event=>{
                if(!valid(turn)||!event.data.size)return;
                turn.size+=event.data.size;
                if(turn.size>LIMIT){discard('Recording too large. Try a shorter message.');return;}
                turn.chunks.push(event.data);
            };
            recorder.onstop=()=>{if(active===turn)void transcribe(turn);};
            recorder.onerror=()=>fail(turn,new Error('The microphone could not record.'));
            stream.getAudioTracks().forEach(track=>track.addEventListener('ended',()=>{
                if(active===turn&&turn.stream===stream&&recorder.state==='recording')discard('The microphone disconnected.');
            },{once:true}));
            recorder.start(250);
            ui('recording','Recording… tap Stop to transcribe (30 seconds max).');
            turn.timer=setTimeout(()=>{if(valid(turn)&&recorder.state==='recording')recorder.stop();},SECONDS*1000);
        }catch(error){fail(turn,error);}
    }
    mic.onclick=()=>{
        if(active?.recorder?.state==='recording'){
            active.recorder.stop();
            ui('transcribing','Finishing microphone recording…');
            return;
        }
        if(!active)void start();
    };
    cancel.onclick=()=>discard(active?.abort?'Dictation discarded. The PC may finish local processing.':'Dictation canceled.');
    const invalidate=()=>{if(active&&!valid(active))discard('Dictation canceled when you left Chat.');};
    document.addEventListener('visibilitychange',invalidate);
    window.addEventListener('pagehide',()=>{if(active)discard();});
    const observer=new MutationObserver(invalidate);
    for(const id of ['chat-view','workspace']){const node=document.getElementById(id);if(node)observer.observe(node,{attributes:true,attributeFilter:['hidden']});}
    ui('idle');
})();

