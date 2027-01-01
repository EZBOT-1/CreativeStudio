'use strict';

const by = id => document.getElementById(id);
const element = (tag, content, css) => {
    const node = document.createElement(tag);
    if (content != null) node.textContent = content;
    if (css) node.className = css;
    return node;
};

// Browser-only, non-sensitive appearance preferences; never shared with the PC.
(() => {
    const preference='creative-studio-phone-theme-v1', appearanceKey='creative-studio-phone-appearance-v1';
    const allowed=new Set(['system','dark','light','midnight','oled','lagoon','ember']);
    const scheme=window.matchMedia('(prefers-color-scheme: light)');
    const control=by('phone-theme-select'),reset=by('phone-theme-reset'),root=document.documentElement;
    const fields={accent:by('phone-accent-color'),text:by('phone-text-size'),round:by('phone-corner-radius')};
    const defaults={accent:null,text:16,round:100};
    const validColor=v=>typeof v==='string'&&/^#[0-9a-f]{6}$/i.test(v);
    const bounded=(v,lo,hi,d)=>Number.isInteger(v)&&v>=lo&&v<=hi?v:d;
    const safe=v=>({accent:validColor(v?.accent)?v.accent.toLowerCase():null,text:bounded(v?.text,14,20,16),round:bounded(v?.round,50,150,100)});
    function readTheme(){try{const v=localStorage.getItem(preference);return allowed.has(v)?v:'dark';}catch{return 'dark';}}
    function readAppearance(){try{return safe(JSON.parse(localStorage.getItem(appearanceKey)));}catch{return {...defaults};}}
    let current=readTheme(), custom=readAppearance();
    const rgb=h=>{h=h.slice(1);if(h.length===3)h=h.replace(/./g,c=>c+c);return [0,2,4].map(i=>parseInt(h.slice(i,i+2),16));};
    const luminance=a=>a.map(c=>c/255).map(c=>c<=.04045?c/12.92:((c+.055)/1.055)**2.4).reduce((s,c,i)=>s+c*[.2126,.7152,.0722][i],0);
    const contrast=(a,b)=>{const x=luminance(a),y=luminance(b);return (Math.max(x,y)+.05)/(Math.min(x,y)+.05);};
    const asHex=a=>'#'+a.map(c=>Math.round(c).toString(16).padStart(2,'0')).join('');
    function saveAppearance(){try{localStorage.setItem(appearanceKey,JSON.stringify(custom));}catch{}}
    function apply(){
        const actual=current==='system'?(scheme.matches?'light':'dark'):current;
        root.dataset.phoneTheme=actual;
        ['--accent','--phone-on-accent','--phone-radius-scale','--phone-font-size'].forEach(key=>root.style.removeProperty(key));
        const styles=getComputedStyle(root), baseAccent=styles.getPropertyValue('--accent').trim();
        const surfaces=['--phone-bg','--surface','--phone-control','--phone-selected'].map(k=>rgb(styles.getPropertyValue(k).trim()));
        document.querySelector('meta[name="theme-color"]').content=styles.getPropertyValue('--phone-bg').trim();
        let effective=custom.accent;
        if(custom.accent){
            const chosen=rgb(custom.accent), black=[0,0,0],white=[255,255,255];
            const target=[black,white].sort((a,b)=>Math.min(...surfaces.map(s=>contrast(b,s)))-Math.min(...surfaces.map(s=>contrast(a,s))))[0];
            let mixed=chosen;
            for(let i=0;i<=100;i++){mixed=chosen.map((c,j)=>Math.round(c+(target[j]-c)*i/100));if(surfaces.every(s=>contrast(mixed,s)>=4.5))break;}
            effective=asHex(mixed);
            root.style.setProperty('--accent',effective);
            root.style.setProperty('--phone-on-accent',contrast(mixed,black)>=contrast(mixed,white)?'#000000':'#ffffff');
        }
        root.style.setProperty('--phone-font-size',custom.text+'px');
        root.style.setProperty('--phone-radius-scale',String(custom.round/100));
        control.value=current;reset.disabled=current==='dark';
        fields.accent.value=custom.accent||asHex(rgb(baseAccent));
        fields.text.value=custom.text; fields.round.value=custom.round;
        by('phone-text-output').textContent=custom.text+' px';by('phone-round-output').textContent=custom.round+'%';
        by('phone-accent-preview').style.backgroundColor=effective||baseAccent;
        by('phone-accent-note').textContent=custom.accent&&effective!==custom.accent?'Accent adjusted slightly for readable contrast.':'Uses the selected theme accent unless customized.';
        for(const key of Object.keys(defaults))by('phone-'+key+'-reset').disabled=custom[key]===defaults[key];
        by('phone-appearance-reset').disabled=current==='dark'&&Object.keys(defaults).every(k=>custom[k]===defaults[k]);
    }
    control.onchange=()=>{if(!allowed.has(control.value))return;current=control.value;try{localStorage.setItem(preference,current);}catch{}apply();};
    reset.onclick=()=>{current='dark';try{localStorage.removeItem(preference);}catch{}apply();};
    for(const [key,field] of Object.entries(fields)){
        field.oninput=()=>{custom=safe({...custom,[key]:key==='accent'?field.value:Number(field.value)});saveAppearance();apply();};
        by('phone-'+key+'-reset').onclick=()=>{custom={...custom,[key]:defaults[key]};saveAppearance();apply();};
    }
    by('phone-appearance-reset').onclick=()=>{custom={...defaults};current='dark';try{localStorage.removeItem(preference);localStorage.removeItem(appearanceKey);}catch{}apply();};
    const updateSystem=()=>{if(current==='system')apply();};
    if(scheme.addEventListener)scheme.addEventListener('change',updateSystem);else scheme.addListener?.(updateSystem);
    apply();
})();

let connected = false;
let awaiting = false;
// The authenticated paired browser owns its in-memory message queue. No
// attachment payloads or pairing credentials are persisted in localStorage.
const phoneMessageQueue=window.studioMessageQueue?.create({limit:20,charLimit:200_000,byteLimit:96_000_000});
let phoneQueueScope='new-unsaved',phoneQueueTransfer=false,phoneQueuePumpScheduled=false,phoneQueueReview=false;
let phoneQueueOptimisticBusy=false,phoneQueueSendVersion=0;
const phoneQueueHolder=element('section',null,'message-queue');
phoneQueueHolder.hidden=true;phoneQueueHolder.setAttribute('aria-label','Queued phone chat messages');
by('compose').prepend(phoneQueueHolder);
window.addEventListener('beforeunload',event=>{if(phoneMessageQueue?.count()){event.preventDefault();event.returnValue='';}});
let refreshing = false,phoneConnectionFailures=0;
let phoneChatNavigationEpoch=0,phoneChatNavigationBusy=false,phoneActiveChat=null;
const phoneUnsavedDrafts=new Map();
let previousMessages = '';
let previousWorkflow = '';
let optionsRequest = 0;
let voiceTicket = '',voiceReferenceEpoch=0;
let referenceReady = false;
let nextModelCheck = 0;
let tasksLoading = false;
let previousTasks = null;
let taskReturnRoute='chat';
let activeView='chat',shownDownloads='',sessionEpoch=0,viewerModule;
let resumeFlight=null,rememberAvailable=false,remembered=false,forgetting=false;
let phonePoll=0,phoneForegroundWork=false,phoneTaskWork=false,phoneWarmUntil=0;
let phoneCaps=null,selectedStudio='generic',visibleRoute='chat',galleryKind='all',latestPhoneState=null,outputMarks={};
const phoneModelPrefKey='studio-phone-model-prefs-v2';
const phonePrefScope=/^[A-Za-z0-9_-]{43}$/;
let boundPhonePrefs='';
const phoneModelSlots={chat:['model'],image:['image'],'image-edit':['image'],'text-to-3d':['image','mesh'],'image-to-3d':['mesh'],video:['media'],voice:['media'],'voice-design':['media'],music:['media'],vision:['model']};
function safePhoneModelPrefs(data){const out={};for(const [action,slots] of Object.entries(phoneModelSlots)){for(const slot of slots){const value=data?.[action]?.[slot];if(typeof value==='string'&&value.length>0&&value.length<=160&&!/[\x00-\x1f]/.test(value))(out[action]??={})[slot]=value;}}return out;}
let phoneModelPreferences={};
function bindPhonePrefs(scope){
    if(typeof scope!=='string'||!phonePrefScope.test(scope))return;
    if(boundPhonePrefs===scope)return;
    boundPhonePrefs=scope;phoneModelPreferences={};
    try{const saved=JSON.parse(localStorage.getItem(phoneModelPrefKey));if(saved?.scope===scope)phoneModelPreferences=safePhoneModelPrefs(saved.models);else localStorage.removeItem(phoneModelPrefKey);}catch{}
}
function forgetPhonePrefs(){
    phoneModelPreferences={};boundPhonePrefs='';
    try{localStorage.removeItem(phoneModelPrefKey);sessionStorage.removeItem('studio-phone-model');sessionStorage.removeItem('studio-phone-chat-image-model');}catch{}
}
function storePhoneModelPref(action,slot,id){
    if(!phoneModelSlots[action]?.includes(slot))return;
    const row=phoneModelPreferences[action]??={};
    if(id)row[slot]=id;else delete row[slot];
    if(!Object.keys(row).length)delete phoneModelPreferences[action];
    if(boundPhonePrefs)try{localStorage.setItem(phoneModelPrefKey,JSON.stringify({scope:boundPhonePrefs,models:safePhoneModelPrefs(phoneModelPreferences)}));}catch{}
}
function preferredPhoneModel(action,slot,choices){
    const value=phoneModelPreferences[action]?.[slot];if(!value)return '';
    return choices?.some(item=>item.id===value)?value:null;
}
function applyPhoneModelPreference(input,action,slot,choices){
    const preferred=preferredPhoneModel(action,slot,choices);
    if(preferred)input.value=preferred;
    else if(preferred===null){
        const unavailable=new Option('Saved model no longer available. Choose another.','',true,true);
        unavailable.disabled=true;input.prepend(unavailable);input.value='';
    }
    return preferred;
}
const drawerRoutes=[
 ['Workspace',[['home','Home'],['chat','Chat'],['assistant','Creative Assistant']]],
 ['Create',[['studio-image','Image Studio','image'],['image-edit','Image Editing'],['audio-edit','Audio Editing'],['studio-voice','Voice Studio','voice'],
  ['studio-music','Music Studio','music'],['studio-video','Video Studio','video'],['studio-3d','3D Studio'],['studio-workflows','Installed Workflows','workflow']]],
 ['Browse',[['media','Media & downloads'],['view3d','3D Viewer'],['tasks','Downloads & Tasks'],['models','Manage Models'],['session','Phone settings']]]
];
const studioModes={
 'studio-image':['Image Studio','Generate an image on your paired PC.',['image']],
 'studio-voice':['Voice Studio','Create speech from text or a script, use an authorized voice reference, or transcribe a recording on your PC.',['voice','voice-design','transcription','voice-library']],
 'studio-music':['Music Studio','Generate music using an installed model on your PC.',['music']],
 'studio-video':['Video Studio','Generate video using an installed model on your PC.',['video']],
 'studio-3d':['3D Studio','Generate an object from text or an image, or view your current session’s 3D files.',['text-to-3d','image-to-3d']],
 'studio-workflows':['Installed Workflows','Run an installed reviewed built-in workflow on the paired PC. Editing and importing custom workflows remain on the PC.',['workflow']]
};

const relayBrowser=/(?:^|\.)(?:ngrok-free\.app|ngrok\.app|ngrok\.dev|ngrok-free\.dev)$/.test(location.hostname);
function planPhonePoll(delay){
    clearTimeout(phonePoll);phonePoll=0;
    if(!connected||document.hidden)return;
    const active=phoneForegroundWork||((activeView==='tasks'||taskFlyoutOpen())&&phoneTaskWork)||Date.now()<phoneWarmUntil;
    phonePoll=setTimeout(async()=>{
        phonePoll=0;
        await refresh();if(activeView==='tasks'||taskFlyoutOpen())await refreshTasks();
        if(!phonePoll)planPhonePoll();
    },delay??(active?(relayBrowser?3000:1600):(relayBrowser?45000:12000)));
}
function notePhoneWork(){phoneWarmUntil=Date.now()+20000;planPhonePoll(800);}


function sameOriginRequest(route,data){
    // A stalled status request must not permanently prevent new polls. Never
    // time out and retry a state-changing POST: its result could be ambiguous.
    if(data!==undefined)return fetch(route,{credentials:'same-origin',cache:'no-store',method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
    const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),relayBrowser?25000:15000);
    return fetch(route,{credentials:'same-origin',cache:'no-store',signal:controller.signal}).finally(()=>clearTimeout(timer));
}
function setPhoneConnection(ok){
    const badge=by('connection-label');phoneConnectionFailures=ok?0:phoneConnectionFailures+1;
    badge.dataset.connection=ok?'paired':'reconnecting';badge.textContent=ok?'Paired with PC':'Reconnecting…';
    badge.title=ok?'Connected to your paired PC':'Connection interrupted. Retrying without losing this pairing.';
    badge.setAttribute('aria-label',badge.title);
    if(!ok)planPhonePoll(Math.min(relayBrowser?30000:16000,(relayBrowser?5000:2000)*2**Math.min(phoneConnectionFailures-1,3)));
}
function showDeviceStatus(){
    by('device-status').textContent=remembered?'This trusted browser is remembered by your PC.':
        'Connected to your PC. Remembering a browser requires trusted HTTPS.';
}
let deviceApprovalAvailable=false;
async function pairingOptions(){
    try{
        const response=await sameOriginRequest('/api/pairing');
        const data=response.ok?await response.json():{};
        rememberAvailable=location.protocol==='https:'&&data.remember_available===true;
        deviceApprovalAvailable=window.isSecureContext&&location.protocol==='https:'&&data.device_approval_available===true;
    }catch{rememberAvailable=false;deviceApprovalAvailable=false;}
    by('remember-option').hidden=!rememberAvailable;
    by('phone-device-approval').hidden=!deviceApprovalAvailable;
    if(!rememberAvailable)by('remember-phone').checked=false;
    by('remember-hint').textContent=rememberAvailable?
        'Only remember a phone and browser you control. You can revoke it from the PC.':
        'Pairing is session-only on this connection. Remembering this browser requires trusted HTTPS.';
}
function resumeDevice(){
    if(location.protocol!=='https:'||forgetting)return Promise.resolve(false);
    if(!resumeFlight){
        resumeFlight=(async()=>{
            try{
                const response=await sameOriginRequest('/api/resume',{});
                if(!response.ok)return false;
                const state=await response.json();
                if(state.paired!==true)return false;
                remembered=true;showDeviceStatus();return true;
            }catch{return false;}
        })().finally(()=>{resumeFlight=null;});
    }
    return resumeFlight;
}
async function request(route, data) {
    let response=await sameOriginRequest(route,data);
    // A 401 from the server occurs before commands dispatch. Single-flight
    // renewal retries once, using only HttpOnly cookies managed by the browser.
    if(response.status===401&&!['/api/pair','/api/forget'].includes(route)&&await resumeDevice())
        response=await sameOriginRequest(route,data);
    const result=await response.json().catch(()=>({error:'The PC did not return a valid response.'}));
    if(response.status===401){
        const wasConnected=connected;
        showLogin();
        if(wasConnected)notice('login-error',result.error);
    }
    if(!response.ok)throw Error(result.error||'Could not connect to your PC.');
    return result;
}

function showLogin() {
    if(by('phone-catalog-review').open)by('phone-catalog-review').close();phoneCatalogRows=[];phoneCatalogFlight=null;phoneCatalogTicket='';phoneCatalogVersion++;by('phone-catalog-items').replaceChildren();by('phone-full-catalog').hidden=true;
    document.querySelector('dialog.phone-generated-images[open]')?.close();
    document.querySelector('dialog.phone-output-preview[open]')?.close();
    phoneHistoryRows=[];phoneHistoryActive=null;by('phone-history-search').value='';by('phone-history-clear').hidden=true;by('phone-drawer-history-list').replaceChildren();
    closePhoneReplyPopup();
    phoneChatNavigationEpoch++;phoneChatNavigationBusy=false;phoneActiveChat=null;phoneUnsavedDrafts.clear();
    // A different/expired pairing cannot inherit the old user's queue.
    phoneMessageQueue?.reset();phoneQueueScope='new-unsaved';phoneQueueTransfer=false;phoneQueueReview=false;phoneQueueOptimisticBusy=false;++phoneQueueSendVersion;by('message').readOnly=false;
    if(typeof stopDeviceRequest==='function')stopDeviceRequest();
    if(taskFlyoutOpen())closeTaskFlyout();
    if(by('phone-all-models-sheet').open)by('phone-all-models-sheet').close();
    if(typeof clearPhoneDraftAttachments==='function'&&document.getElementById('phone-chat-attachment-chips'))clearPhoneDraftAttachments();
    if(by('phone-direct-dialog').open)by('phone-direct-dialog').close();
    if(by('phone-model-sheet').open)by('phone-model-sheet').close();
    if(by('phone-studio-model-sheet').open)by('phone-studio-model-sheet').close();
    if(by('phone-chat-create-sheet').open)by('phone-chat-create-sheet').close();
    resetPhoneChatCreation();phoneModelPreferences={};boundPhonePrefs='';
    phoneConversationChoice=null;phoneModelSavePending=false;++phoneModelSaveVersion;phoneInventory=null;phoneInventoryAt=0;inventoryFlight=null;phoneChatRows=[];phonePickerRows=[];phoneQuantRows=[];phoneQuantAt=0;phoneQuantFocus=false;phoneQuantPreview='';
    by('phone-model-inventory-items').replaceChildren();by('phone-studio-model-items').replaceChildren();
    by('chat-model').replaceChildren(new Option('Auto','llm'));syncPhoneModelSheet();
    phoneCaps=null;connected = false;remembered=false;showDeviceStatus();planPhonePoll();
    phoneForegroundWork=false;phoneTaskWork=false;phoneWarmUntil=0;
    by('connect').hidden = false;
    by('workspace').hidden = true;
    by('connection-label').hidden = true;by('open-phone-drawer').hidden=true;by('open-phone-tasks').hidden=true;
    updateTaskCount(null);taskReturnRoute='chat';
    if(by('phone-drawer').open)by('phone-drawer').close();
    latestPhoneState=null;outputMarks={};
    sessionEpoch++;releasePhoneExport();
    previousMessages='';previousWorkflow='';previousTasks=null;shownDownloads='';
    for(const id of ['messages','tasks-list','downloads-list','models-list','workflow-result','tool-options','gallery-outputs','phone-world-outputs','phone-image-edit-output'])by(id).replaceChildren();
    by('phone-transcript-text').value='';by('phone-transcript-result').hidden=true;
    phoneStudioPrompts.clear();phoneStudioPromptAction=null;clearPhoneVoiceLibrary();
    for(const id of ['message','prompt'])by(id).value='';by('message').dispatchEvent(new Event('input',{bubbles:true}));
    voiceTicket='';referenceReady=false;optionsRequest++;
    activeView='chat';by('phone-image-edit-form').reset();by('phone-audio-edit-form').reset();by('phone-audio-edit-result').replaceChildren();by('phone-audio-edit-status').hidden=true;by('phone-audio-edit-submit').disabled=false;resetPhoneMask();phoneMaskedRun=null;
    void pairingOptions();
}

function notice(id, text, thinking=false) {
    const node = by(id);
    // Only the real active Thinking state can start this glimmer.
    // Repeated polls leave the same span in place to avoid restarting it.
    const glimmer=id==='chat-status'&&thinking===true&&typeof text==='string'&&/^Thinking[.\u2026]*$/i.test(text.trim());
    if(glimmer){
        if(!node.firstElementChild?.classList.contains('phone-thinking-glimmer'))
            node.replaceChildren(element('span',text,'phone-thinking-glimmer'));
        else if(node.firstElementChild.textContent!==text)node.firstElementChild.textContent=text;
    }else if(node.firstElementChild||node.textContent!==(text||''))node.textContent=text||'';
    node.hidden = !text;
}

let phoneHardwareLast=0,phoneHardwareBusy=false;
async function refreshPhoneHardware(force=false){
    if(!connected||activeView!=='home'||document.hidden||phoneHardwareBusy||!force&&Date.now()-phoneHardwareLast<5000)return;
    const epoch=sessionEpoch;phoneHardwareBusy=true;phoneHardwareLast=Date.now();
    const status=by('phone-hardware-status'),list=by('phone-hardware-readings');
    const val=(n,suffix)=>Number.isFinite(n)?n+suffix:'Not available';
    const row=(name,value)=>{const el=element('div',null,'phone-hardware-row');el.append(element('span',name),element('b',value));return el;};
    try{
        const data=await request('/api/hardware-summary');
        if(!connected||epoch!==sessionEpoch||activeView!=='home')return;
        const rows=[];
        for(const gpu of Array.isArray(data.gpus)?data.gpus:[]){
            const section=element('section',null,'phone-hardware-gpu');section.append(element('h3',gpu.name),row('GPU utilization',val(gpu.utilization,'%')),row('VRAM',Number.isFinite(gpu.used_gib)&&Number.isFinite(gpu.total_gib)?gpu.used_gib+' / '+gpu.total_gib+' GiB':'Not available'),row('GPU temperature',val(gpu.temperature_c,' °C')));rows.push(section);
        }
        rows.push(row('CPU utilization',val(data.cpu_percent,'%')),row('CPU temperature',val(data.cpu_temperature_c,' °C')),row('RAM',Number.isFinite(data.ram_used_gib)&&Number.isFinite(data.ram_total_gib)?data.ram_used_gib+' / '+data.ram_total_gib+' GiB':'Not available'),row('Application drive free',val(data.storage_free_gib,' GiB')));
        list.replaceChildren(...rows);status.textContent=data.available?'Read-only PC readings.':'PC readings are currently unavailable.';
    }catch{
        if(connected&&epoch===sessionEpoch&&activeView==='home'){list.replaceChildren();status.textContent='PC readings are currently unavailable.';}
    }finally{phoneHardwareBusy=false;}
}
function showView(view,route=view) {
    if (!connected) return;
    if(view!==activeView||route!==visibleRoute)closePhoneReplyPopup();
    if(view!=='create'||route!=='studio-voice')clearPhoneVoiceLibrary();
    activeView=view;visibleRoute=route;
    by('open-phone-tasks').setAttribute('aria-pressed',String(view==='tasks'));
    const views={chat:'chat-view',create:'tools',tasks:'job-monitor',models:'models-panel',home:'phone-home',gallery:'phone-gallery',session:'phone-session-panel','image-edit':'phone-image-edit','audio-edit':'phone-audio-edit'};
    for(const [key,panel] of Object.entries(views))by(panel).hidden=key!==view;
    for(const item of by('phone-drawer-links').querySelectorAll('[data-phone-route]')){
        if(item.dataset.phoneRoute===route)item.setAttribute('aria-current','page');else item.removeAttribute('aria-current');
    }
    window.scrollTo(0,0);
    if(view==='create'&&!by('job').hidden&&!by('tool-options').childElementCount)void loadOptions();
    if(view==='tasks'){void refreshTasks();void refresh();}
    if(view==='models')void openPhoneModels();
    if(view==='session')showDirectStatus();
    if(view==='gallery'){delete outputMarks['gallery-outputs'];if(latestPhoneState)paintResponsiveOutputs(latestPhoneState);void refresh();}
    if(view==='image-edit')void imageEditOptions();
    if(view==='home')void refreshPhoneHardware(true);
    planPhonePoll(1000);
}
function toggleTools(open){
    if(open)openStudio('generic');
    else showView('chat');
}
function toggleTasks(open){showView(open?'tasks':'chat');}
function optionAllowed(value){
    if(value==='transcription')return phoneCaps?.file_transcription===true;
    if(value==='voice-library')return phoneCaps?.voice_library===true;
    if(value==='voice-design')return phoneCaps?.voice_design===true;
    if(value==='workflow')return phoneCaps?.installed_workflows===true;
    return !phoneCaps||!Array.isArray(phoneCaps.generation)||phoneCaps.generation.includes(value);
}
// Keep drafts per creative action: a voice script must not become a 3D prompt.
const phoneStudioPrompts=new Map();
let phoneStudioPromptAction=null;
function bindPhoneStudioPrompt(action){
    if(!action||action==='world'||action==='voice-library'||phoneStudioPromptAction===action)return;
    if(phoneStudioPromptAction!==null)phoneStudioPrompts.set(phoneStudioPromptAction,by('prompt').value);
    phoneStudioPromptAction=action;
    by('prompt').value=phoneStudioPrompts.get(action)||'';
}
let phoneVoiceLibraryEpoch=0,voiceLibraryTarget='',voiceLibraryOpen=false;
function clearPhoneVoiceLibrary(){
    phoneVoiceLibraryEpoch++;voiceLibraryOpen=false;voiceLibraryTarget='';
    by('phone-voice-library').hidden=true;by('phone-voice-library-active').replaceChildren();by('phone-voice-library-archived').replaceChildren();
    by('phone-voice-library-archive').open=false;notice('phone-voice-library-status','');
}
function phoneVoiceLibraryButton(label,callback){
    const btn=element('button',label);btn.type='button';btn.onclick=callback;return btn;
}
async function loadPhoneVoiceLibrary(){
    const version=++phoneVoiceLibraryEpoch,session=sessionEpoch;
    const valid=()=>connected&&voiceLibraryOpen&&version===phoneVoiceLibraryEpoch&&session===sessionEpoch&&selectedStudio==='studio-voice';
    const panel=by('phone-voice-library'),refresh=by('phone-voice-library-refresh');
    refresh.disabled=true;notice('phone-voice-library-status','Loading saved voices.');
    try{
        const rows=await request('/api/voice-library');
        if(!valid())return;
        const active=by('phone-voice-library-active'),archived=by('phone-voice-library-archived');
        active.replaceChildren();archived.replaceChildren();
        for(const row of Array.isArray(rows)?rows:[]){
            if(!/^[a-f0-9]{32}$/.test(row.id)||typeof row.name!=='string')continue;
            const card=element('article',null,'phone-voice-library-row'),name=element('strong',row.name);
            card.append(name,element('p',row.has_transcript?'Reference transcript saved on PC.':'No transcript saved; the selected model may require local transcription.','note'));
            const actions=element('div',null,'actions'),editor=element('div');editor.hidden=true;
            const edit=element('input');edit.type='text';edit.maxLength=80;edit.value=row.name;
            const field=element('label','New voice name');field.append(edit);
            const submit=phoneVoiceLibraryButton('Save name',()=>modify('rename',edit.value.trim()));
            editor.append(field,submit,phoneVoiceLibraryButton('Cancel rename',()=>{editor.hidden=true;edit.value=row.name;name.focus()}));
            async function modify(action,newName){
                if(!valid()||refresh.disabled||awaiting)return;
                if(action==='rename'&&!newName){notice('phone-voice-library-status','Enter a new name.');return;}
                const question=action==='archive'?'Archive "'+row.name+'"? The recording stays on your PC.':action==='restore'?'Restore "'+row.name+'"? It will become available for voice cloning again.':'Rename "'+row.name+'" to "'+newName+'"? This changes only its label.';
                if(!confirm(question))return;
                refresh.disabled=true;for(const button of panel.querySelectorAll('button'))button.disabled=true;
                try{
                    await request('/api/voice-library',{action,id:row.id,approved:true,...(action==='rename'?{name:newName}:{})});
                    if(valid())await loadPhoneVoiceLibrary();
                }catch(error){if(valid()){notice('phone-voice-library-status',error.message);for(const button of panel.querySelectorAll('button'))button.disabled=false;}}
            }
            if(!row.archived)actions.append(phoneVoiceLibraryButton('Use in TTS',()=>{
                if(!valid())return;
                voiceLibraryTarget=row.id;by('tool-options').replaceChildren();setStudioAction('voice');
            }));
            actions.append(phoneVoiceLibraryButton('Rename',()=>{editor.hidden=false;edit.focus()}),
                row.archived?phoneVoiceLibraryButton('Restore',()=>modify('restore')):phoneVoiceLibraryButton('Archive',()=>modify('archive')));
            card.append(actions,editor);(row.archived?archived:active).append(card);
        }
        if(!active.childElementCount)active.append(element('p','No saved voices yet. Save an authorized recording from Generate speech.','note'));
        if(!archived.childElementCount)archived.append(element('p','No archived voices.','note'));
        notice('phone-voice-library-status','');
    }catch(error){if(valid()){notice('phone-voice-library-status',error.message);for(const button of panel.querySelectorAll('button'))button.disabled=false;}}
    finally{if(valid())refresh.disabled=false;}
}
by('phone-voice-library-refresh').onclick=()=>void loadPhoneVoiceLibrary();
function setStudioAction(action){
    const world=action==='world',library=action==='voice-library',select=by('action');
    // Invalidate async library data when leaving; carry only an explicit
    // "Use in TTS" selection into the new voice form, not its consent.
    const target=action==='voice'?voiceLibraryTarget:'';
    clearPhoneVoiceLibrary();voiceLibraryTarget=target;
    by('job').hidden=world||library;by('phone-world-panel').hidden=!world;by('phone-voice-library').hidden=!library;
    by('phone-studio-prompt-field').hidden=action==='transcription';
    by('phone-transcript-result').hidden=action!=='transcription'||!by('phone-transcript-text').value;
    by('run').textContent=action==='transcription'?'Transcribe recording':action==='voice-design'?'Design voice':'Create';
    by('phone-studio-prompt-field').firstChild.nodeValue=['voice','voice-design'].includes(action)?'Speech text':'Prompt';
    for(const tab of by('phone-studio-tabs').querySelectorAll('button')){
        if(tab.dataset.mode===action)tab.setAttribute('aria-current','page');else tab.removeAttribute('aria-current');
    }
    if(library){voiceLibraryOpen=true;optionsRequest++;voiceReferenceEpoch++;voiceTicket='';referenceReady=false;by('tool-options').replaceChildren();notice('tool-status','');void loadPhoneVoiceLibrary();return;}
    if(world){
        if(latestPhoneState)paintResponsiveOutputs(latestPhoneState);
        return;
    }
    bindPhoneStudioPrompt(action);
    const changed=action&&select.value!==action;
    if(changed)select.value=action;
    if(changed||!by('tool-options').childElementCount)void loadOptions();
}
function openStudio(route){
    const mode=studioModes[route];
    selectedStudio=route;
    by('phone-studio-title').textContent=mode?.[0]||'Creative tools';
    by('phone-studio-description').textContent=mode?.[1]||'Choose a supported task to run on your PC.';
    const select=by('action'),tabs=by('phone-studio-tabs');
    const available=(mode?.[2]||[]).filter(optionAllowed);
    by('phone-action-field').hidden=!!mode;
    tabs.hidden=!['studio-3d','studio-voice'].includes(route);
    const buttons=(route==='studio-3d'?[...available,'world']:route==='studio-voice'?available:[]).map(value=>{
        const btn=element('button',{'text-to-3d':'Text to 3D','image-to-3d':'Image to 3D','world':'World Studio','voice':'Generate speech','transcription':'Transcription','voice-library':'Voice Library','voice-design':'Voice Design'}[value]);
        btn.type='button';btn.dataset.mode=value;btn.onclick=()=>setStudioAction(value);return btn;
    });
    tabs.replaceChildren(...buttons);
    const first=mode?(available[0]||(route==='studio-3d'?'world':null)):select.value;
    if(mode&&!first){clearPhoneVoiceLibrary();by('job').hidden=true;by('phone-world-panel').hidden=true;notice('tool-status','This studio is not enabled on your paired PC.');}
    else setStudioAction(first);
    showView('create',route==='generic'?'create':route);
}
function phoneRoute(route){
    if(taskFlyoutOpen())closeTaskFlyout();
    if(by('phone-drawer').open)by('phone-drawer').close();
    if(studioModes[route]){openStudio(route);return;}
    if(route==='assistant'){showView('chat',route);return;}
    if(['media','view3d'].includes(route)){
        galleryKind=route==='view3d'?'3D model':'media';
        by('gallery-title').textContent=route==='view3d'?'3D Viewer':'Media & downloads';
        by('gallery-description').textContent=route==='view3d'?'Preview or download approved 3D files from this phone session.':'Preview and download approved images, audio, and videos from this phone session.';
        showView('gallery',route);return;
    }
    showView(route);
}
function drawerIcon(id){
    const shapes={
        home:'M3 11 12 3l9 8v9H5v-9m4 9v-6h6v6',chat:'M4 5h16v11H9l-5 4Z',assistant:'M12 3l2.7 6.3L21 12l-6.3 2.7L12 21l-2.7-6.3L3 12l6.3-2.7Z',
        'studio-image':'M4 5h16v14H4zM4 16l5-5 4 4 2-2 5 4m-5-8h.1','image-edit':'M4 16v4h4l11-11-4-4Zm9-9 4 4',
        'audio-edit':'M3 12h3l2-6 4 12 4-12 2 6h3',
        'studio-voice':'M9 4h6v10H9zM6 10a6 6 0 0 0 12 0m-6 6v5m-3 0h6','studio-music':'M9 18V6l10-2v12m-10 2a2 2 0 1 1-2-2c1.1 0 2 .8 2 2Zm10-2a2 2 0 1 1-2-2c1.1 0 2 .8 2 2Z',
        'studio-video':'M4 6h11v12H4zM15 10l5-3v10l-5-3','studio-3d':'m12 3 8 4.5v9L12 21l-8-4.5v-9zm0 9v9m-8-13.5 8 4.5 8-4.5',
        media:'M4 4h12l4 4v12H4zm8 4v7m-3-3 3 3 3-3m-6 5h6',view3d:'M2 12s3.7-6 10-6 10 6 10 6-3.7 6-10 6-10-6-10-6Zm10-2a2 2 0 1 0 0 4 2 2 0 1 0 0-4Z',
        tasks:'M5 5h14v14H5zm3 4h8m-8 3h8m-8 3h5',models:'m12 4 9 5-9 5-9-5Zm-9 9 9 5 9-5m-18 4 9 5 9-5',
        session:'M8 3h8a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Zm3 15h2'
    };
    const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg'),path=document.createElementNS(ns,'path');
    svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');svg.setAttribute('focusable','false');
    path.setAttribute('d',shapes[id]||shapes.home);svg.append(path);return svg;
}
function populateDrawer(){
    const nav=by('phone-drawer-links');nav.replaceChildren();
    for(const [label,routes] of drawerRoutes){
        const group=element('div',null,'phone-drawer-group');group.append(element('h2',label));
        for(const [id,title,action] of routes){
            if(id==='session'||action&&!optionAllowed(action)||id==='image-edit'&&!phoneCaps?.image_edit?.includes('resize'))continue;
            const button=element('button');button.append(drawerIcon(id),element('span',title));button.type='button';button.dataset.phoneRoute=id;
            if(id===visibleRoute)button.setAttribute('aria-current','page');
            button.onclick=()=>phoneRoute(id);group.append(button);
        }
        if(group.childElementCount>1)nav.append(group);
    }
    const details=element('details',null,'phone-drawer-pc');
    details.append(element('summary','Available on the PC'),element('p','These workspaces need desktop controls and are not exposed on your phone.'));
    const groups=[
      ['Image',['AI background removal','Upscaling','Brush and layers']],
      ['Voice & audio',['Voice design, changer, dialogue, audiobook and dubbing','Sound effects, audio restoration and timeline editing']],
      ['Video',['AI Video Editor','Director Studio and timeline']],
      ['3D & worlds',['Multiview, flat cutout and layered relief','World generation and editing','3D Editing & Post-processing','Rigging & Animation','3D Printing']],
      ['Projects & AI tools',['Game Creation Studio','Character Studio','Coding','Workflow Editor and Custom Workflows','Training Studio']],
      ['Manage',['Marketplace','Model installation and updates','Backends & Repositories','MCP management','System Settings','Desktop output library']]
    ];
    for(const [heading,names] of groups){
        const group=element('section',null,'phone-pc-feature-group');
        group.append(element('h3',heading));const list=element('ul');
        for(const text of names){const row=element('li');row.append(element('span',text),element('small','Desktop required','phone-pc-required'));list.append(row);}
        group.append(list);details.append(group);
    }
    nav.append(details);
    const actions=by('phone-home-actions');
    actions.replaceChildren(...[['chat','Open Chat'],['tasks','Check Tasks'],['media','Session downloads'],['session','Phone settings']].map(([id,text])=>{
        const button=element('button',text);button.type='button';button.onclick=()=>phoneRoute(id);return button;
    }));
}
function approvedArtifacts(state){
    const artifacts=[...(state.messages||[]).map(m=>m.artifact),state.workflows?.artifact].filter(row=>row?.url);
    return [...new Map(artifacts.map(row=>[row.url,row])).values()].reverse().slice(0,20);
}
function paintResponsiveOutputs(state){
    const entries=approvedArtifacts(state);
    const views=[];
    if(activeView==='gallery')views.push(['gallery-outputs',entries.filter(row=>galleryKind==='media'?['Image','Audio','Video'].includes(row.kind):row.kind===galleryKind)]);
    if(activeView==='create'&&!by('phone-world-panel').hidden)views.push(['phone-world-outputs',entries.filter(row=>row.kind==='3D model')]);
    if(activeView==='image-edit')views.push(['phone-image-edit-output',entries.filter(row=>row.kind==='Image').slice(0,1)]);
    for(const [id,items] of views){
        const key=JSON.stringify(items);
        if(outputMarks[id]===key)continue;
        outputMarks[id]=key;
        by(id).replaceChildren(...(items.length?items.map(preview):[element('p','No matching files in this phone session yet.')]));
    }
}

const directLabel='creative-studio-file-v1', directStun='stun:stun.cloudflare.com:3478';
const directUi={serial:0,url:'',peer:null,transfer:'',timer:0,artifact:null,pending:false};
function directLimit(){
    return /iPhone|iPad|iPod/.test(navigator.userAgent)||navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1
        ?32*1024*1024:64*1024*1024;
}
function directSupported(){
    return phoneCaps?.direct_download===true && window.isSecureContext && typeof window.RTCPeerConnection==='function' && !!window.crypto?.subtle;
}
function downloadBytes(size){return new Intl.NumberFormat().format(size)+' bytes';}
function artifactTicket(row){
    const path=/^\/file\/([A-Za-z0-9_-]{27})$/.exec(row?.url||'');
    return path?.[1]||'';
}
function directSize(row){return row?.direct_download_size;}
function currentDirectLimit(){
    const pcLimit=phoneCaps?.direct_download_max_bytes;
    return Number.isSafeInteger(pcLimit)&&pcLimit>0?Math.min(directLimit(),pcLimit):0;
}
function showDirectStatus(){
    const status=by('phone-direct-device-status');
    status.hidden=phoneCaps?.direct_download!==true;
    status.textContent=directSupported()&&currentDirectLimit()>0
        ?'Direct downloads are available for eligible files up to '+downloadBytes(currentDirectLimit())+'. Look under each file’s download options.'
        :'Direct downloads are not supported by this browser.';
}
function attemptDirect(row){
    const size=directSize(row);
    return directSupported() && !!artifactTicket(row) && Number.isSafeInteger(size) && size>0 && size<=currentDirectLimit();
}
let phoneExportUrl='',phoneExportLink=null;
function releasePhoneExport(){
    if(phoneExportUrl){URL.revokeObjectURL(phoneExportUrl);phoneExportUrl='';}
    if(phoneExportLink){phoneExportLink.hidden=true;phoneExportLink.removeAttribute('href');phoneExportLink=null;}
}
function phoneImageDownload(row,label='Download'){
    const original=element('a',label,'file-link');
    original.href=row.url+'?download=1';original.download=row.name;useDownload(original,row);
    if(attemptDirect(row))original.textContent='Download options';
    const formats=phoneCaps?.image_export_formats;
    if(row.kind!=='Image'||!artifactTicket(row)||!Array.isArray(formats)||!formats.includes('png')||!/[.](png|jpe?g|webp)$/i.test(row.name))return original;
    const box=element('div',null,'phone-image-download'),controls=element('div',null,'phone-image-download-controls');
    const selector=element('select');selector.setAttribute('aria-label','Image export format');
    for(const [value,text] of [['png','PNG'],['jpg','JPEG'],['webp','WebP'],['original','Original']]){
        if(value==='original'||formats.includes(value)){const option=element('option',text);option.value=value;selector.append(option);}
    }
    const convert=element('button',null);convert.type='button';
    const save=element('a','Save converted image','file-link');save.hidden=true;
    const status=element('small',null,'phone-image-export-note');status.setAttribute('role','status');
    const source=/[.](png|jpe?g|webp)$/i.exec(row.name)[1].toLowerCase().replace('jpeg','jpg');
    function sync(){
        const fmt=selector.value,same=fmt==='original'||fmt===source;
        original.hidden=!same;convert.hidden=same;
        convert.textContent=relayBrowser?'Convert & download via ngrok':'Convert image';
        status.textContent=same?'':(fmt==='jpg'?'JPEG uses a white background. ':'')+(relayBrowser?'Converted files use your ngrok allowance. Select Original for direct transfer options.':'Save a converted copy; your original is unchanged.');
        if(phoneExportLink===save)releasePhoneExport();save.hidden=true;
    }
    selector.onchange=sync;
    convert.onclick=async()=>{
        const epoch=sessionEpoch,fmt=selector.value,nav=phoneChatNavigationEpoch;
        convert.disabled=true;selector.disabled=true;releasePhoneExport();status.textContent='Converting image on your PC…';
        try{
            const response=await sameOriginRequest('/api/image-export',{ticket:artifactTicket(row),format:fmt});
            if(!response.ok){const result=await response.json().catch(()=>({}));throw Error(result.error||'Could not convert the image.');}
            const mime={png:'image/png',jpg:'image/jpeg',webp:'image/webp'}[fmt];
            if(response.headers.get('Content-Type')!==mime)throw Error('The PC returned an unexpected image format.');
            const file=await response.blob();
            if(epoch!==sessionEpoch||nav!==phoneChatNavigationEpoch||!connected||!box.isConnected)return;
            if(!file.size||file.size>80*1024*1024)throw Error('Converted image is too large.');
            releasePhoneExport();phoneExportUrl=URL.createObjectURL(file);phoneExportLink=save;
            save.href=phoneExportUrl;save.download=row.name.replace(/[.][^.]+$/,'')+'.'+fmt;save.hidden=false;
            status.textContent='Ready to save '+fmt.toUpperCase()+'.';
        }catch(error){if(epoch===sessionEpoch&&box.isConnected)status.textContent=error.message||'Could not convert the image.';}
        finally{convert.disabled=false;selector.disabled=false;}
    };
    controls.append(selector,original,convert);box.append(controls,status,save);sync();return box;
}
function useDownload(node,row){
    if(phoneCaps?.direct_download!==true&&!relayBrowser)return;
    node.addEventListener('click',event=>{
        if(!artifactTicket(row))return;
        event.preventDefault();openDownloadDialog(row);
    });
}
function releaseDirect(cancel=true){
    directUi.serial++;
    clearTimeout(directUi.timer);directUi.timer=0;
    if(directUi.peer){directUi.peer.close();directUi.peer=null;}
    if(cancel&&directUi.transfer)void sameOriginRequest('/api/direct/cancel',{transfer:directUi.transfer}).catch(()=>{});
    directUi.transfer='';directUi.pending=false;
    if(directUi.url){URL.revokeObjectURL(directUi.url);directUi.url='';}
    by('phone-direct-save').removeAttribute('href');
    by('phone-direct-save').hidden=true;
}
function openDownloadDialog(row){
    releaseDirect();directUi.artifact=row;
    const available=attemptDirect(row);
    by('phone-direct-status').textContent=available?'Direct sends the file from your PC to this browser without sending the file through the internet link. Try address discovery on cellular; some networks still block direct connections.':
      phoneCaps?.direct_download===true&&currentDirectLimit()>0&&Number.isSafeInteger(row.size)&&row.size>currentDirectLimit()?'Direct downloads on this connection are limited to '+downloadBytes(currentDirectLimit())+'.':'A direct connection is not available for this file or browser.';
    by('phone-direct-close').textContent='Cancel';
    const exactSize=row.size??directSize(row);
    by('phone-direct-file').textContent=row.name+(Number.isSafeInteger(exactSize)?' · '+downloadBytes(exactSize):' · size unavailable');
    by('phone-direct-progress').hidden=true;
    by('phone-direct-discovery').hidden=!available;
    by('phone-direct-stun').checked=false;by('phone-direct-stun').disabled=false;
    by('phone-direct-start').hidden=!available;by('phone-direct-start').disabled=false;
    const relay=by('phone-direct-metered');relay.href=row.url+'?download=1';relay.download=row.name;relay.hidden=false;
    relay.textContent=relayBrowser?'Download through ngrok':'Download through PC link';
    by('phone-direct-relay-hint').textContent=relayBrowser?'The ngrok download uses your relay allowance. Nothing is sent through ngrok unless you choose it.':
        'Downloading through the PC link is separate from Direct.';
    const dialog=by('phone-direct-dialog');if(!dialog.open)dialog.showModal();
}
function waitForIce(peer){
    if(peer.iceGatheringState==='complete')return Promise.resolve();
    return new Promise((resolve,reject)=>{
        const timer=setTimeout(()=>done(Error('Direct address discovery did not finish.')),8500);
        function change(){if(peer.iceGatheringState==='complete')done();}
        function done(error){
            clearTimeout(timer);peer.removeEventListener('icegatheringstatechange',change);
            if(error)reject(error);else resolve();
        }
        peer.addEventListener('icegatheringstatechange',change);change();
    });
}
by('phone-direct-dialog').addEventListener('close',()=>{
    releaseDirect();directUi.artifact=null;by('phone-direct-metered').removeAttribute('href');
});
by('phone-direct-close').onclick=()=>by('phone-direct-dialog').close();
by('phone-direct-start').onclick=async()=>{
    const row=directUi.artifact;
    if(!attemptDirect(row)||directUi.pending)return;
    releaseDirect();
    const size=directSize(row);
    const serial=directUi.serial, current=()=>directUi.serial===serial;
    const stun=by('phone-direct-stun').checked;
    const start=by('phone-direct-start'),status=by('phone-direct-status'), progress=by('phone-direct-progress');
    directUi.pending=true;start.disabled=true;by('phone-direct-stun').disabled=true;by('phone-direct-metered').hidden=true;
    status.textContent='Connecting directly to your PC…';progress.hidden=false;progress.max=size;progress.removeAttribute('value');
    function failed(note='Direct connection unavailable. The file was not downloaded through the PC link.'){
        if(!current())return;
        releaseDirect();status.textContent=note;progress.hidden=true;start.disabled=false;
        by('phone-direct-stun').disabled=false;by('phone-direct-metered').hidden=false;
    }
    function deadline(ms){clearTimeout(directUi.timer);directUi.timer=setTimeout(()=>failed(),ms);}
    deadline(39000);
    let data, received=0, acknowledged=0, finished=false, proof='';
    try{
        const peer=new RTCPeerConnection({iceServers:stun?[{urls:directStun}]:[]});directUi.peer=peer;
        const channel=peer.createDataChannel(directLabel,{ordered:true});channel.binaryType='arraybuffer';
        channel.onopen=()=>{
            if(!current()||!proof)return;
            channel.send(JSON.stringify({op:'hello',proof}));proof='';deadline(18000);
        };
        channel.onerror=()=>{if(!finished)failed();};
        channel.onclose=()=>{if(!finished)failed();};
        channel.onmessage=async event=>{
            if(!current()||finished)return;
            try{
                if(typeof event.data!=='string'){
                    if(!data||!(event.data instanceof ArrayBuffer)||event.data.byteLength<1||event.data.byteLength>16384||received+event.data.byteLength>size)throw Error();
                    data.set(new Uint8Array(event.data),received);received+=event.data.byteLength;
                    if(received-acknowledged>=131072||received===size){
                        channel.send(JSON.stringify({op:'ack',bytes:received}));acknowledged=received;
                        progress.value=received;status.textContent=downloadBytes(received)+' of '+downloadBytes(size);
                        deadline(18000);
                    }
                    return;
                }
                if(event.data.length>2048)throw Error();
                const msg=JSON.parse(event.data);
                if(msg.op==='metadata'&&!data&&msg.name===row.name&&msg.size===size){
                    data=new Uint8Array(size);progress.value=0;status.textContent='Receiving directly from your PC…';deadline(18000);return;
                }
                if(msg.op!=='complete'||!data||received!==size||msg.bytes!==size||!/^[a-f0-9]{64}$/.test(msg.sha256))throw Error();
                finished=true;status.textContent='Checking the file checksum…';deadline(18000);
                const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',data)),b=>b.toString(16).padStart(2,'0')).join('');
                if(!current())return;
                if(hash!==msg.sha256){failed('The checksum did not match. This file was discarded.');return;}
                directUi.url=URL.createObjectURL(new Blob([data],{type:'application/octet-stream'}));data=null;
                const save=by('phone-direct-save');save.href=directUi.url;save.download=row.name;save.hidden=false;
                status.textContent='Checksum verified. Tap Save file to keep it on this device.';
                clearTimeout(directUi.timer);directUi.timer=0;directUi.pending=false;start.hidden=true;
                by('phone-direct-discovery').hidden=true;by('phone-direct-close').textContent='Close';
                channel.send(JSON.stringify({op:'verified',sha256:hash}));
            }catch{data=null;failed('The direct file could not be verified. Nothing was downloaded through the PC link.');}
        };
        await peer.setLocalDescription(await peer.createOffer());await waitForIce(peer);
        if(!current())return;
        const result=await request('/api/direct/start',{artifact:artifactTicket(row),sdp:peer.localDescription.sdp,stun});
        if(!current()){
            if(result.transfer)void sameOriginRequest('/api/direct/cancel',{transfer:result.transfer}).catch(()=>{});
            return;
        }
        if(!/^[A-Za-z0-9_-]{24}$/.test(result.transfer)||!/^[0-9a-f]{48}$/.test(result.proof)||typeof result.sdp!=='string'||result.sdp.length>24000)throw Error();
        directUi.transfer=result.transfer;proof=result.proof;
        await peer.setRemoteDescription({type:'answer',sdp:result.sdp});
    }catch{failed();}
};

function paintDownloads(state){
    if(phoneExportLink&&!phoneExportLink.isConnected)releasePhoneExport();
    latestPhoneState=state;const shared=state.desktop_origin===true;by('phone-chat-create-trigger').hidden=shared;const plusControl=by('phone-chat-attachment-plus');if(plusControl)plusControl.hidden=shared;by('phone-shared-chat-note').hidden=!shared;paintResponsiveOutputs(state);
    const list=approvedArtifacts(state);
    const signature=JSON.stringify(list);
    if(signature===shownDownloads)return;
    shownDownloads=signature;
    by('downloads-list').replaceChildren(...(list.length?list.map(row=>{
        const item=element('div',null,'phone-download');
        item.append(element('span',row.name));
        item.append(phoneImageDownload(row));return item;
    }):[element('p','Files from this phone session will appear here.')]));
}

function updateTaskCount(count){
    const value=Number.isSafeInteger(count)&&count>=0?String(count):'–';
    const badge=by('phone-active-task-count'),button=by('open-phone-tasks');
    if(badge.textContent!==value)badge.textContent=value;
    const label=value==='–'?'Tasks, active count unavailable':'Tasks, '+value+' active or queued';
    if(button.getAttribute('aria-label')!==label)button.setAttribute('aria-label',label);
    button.title=label;
}
const taskLabels={queued:'Queued',running:'Running',finished:'Completed',failed:'Failed',canceled:'Canceled'};
function phoneTokenText(usage){if(!usage||typeof usage!=='object')return '';const count=k=>Number.isSafeInteger(usage[k])&&usage[k]>=0;const parts=[];if(count('total_tokens'))parts.push(usage.total_tokens.toLocaleString()+' tokens total');if(count('prompt_tokens'))parts.push(usage.prompt_tokens.toLocaleString()+' prompt');if(count('generated_tokens'))parts.push(usage.generated_tokens.toLocaleString()+' generated');if(Number.isFinite(usage.tokens_per_second)&&usage.tokens_per_second>=0)parts.push(usage.tokens_per_second.toFixed(1)+' tokens/s');return parts.join(' · ');}
function phoneTransferSize(value){return value>=1e9?(value/1e9).toFixed(2)+' GB':(value/1e6).toFixed(1)+' MB';}
function phoneDuration(seconds){
    if(!Number.isFinite(seconds)||seconds<0)return '';
    if(seconds<60)return Math.round(seconds)+'s';
    if(seconds<3600)return Math.floor(seconds/60)+'m '+Math.round(seconds%60)+'s';
    return Math.floor(seconds/3600)+'h '+Math.floor((seconds%3600)/60)+'m';
}
function phoneEtaText(row){
    if(row.status==='queued')return 'Waiting to start';
    const remaining=phoneDuration(row.remaining_seconds),elapsed=phoneDuration(row.elapsed_seconds);
    const suffix=row.eta_scope==='stage'?' for this stage':row.eta_scope==='transfer'?' for this transfer':'';
    const timing=remaining?'About '+remaining+' left'+suffix:row.eta_state==='stalled'?'Waiting for new progress':row.eta_state==='calculating'?'Calculating time…':'Not enough progress for an estimate';
    return timing+(elapsed?' · '+elapsed+' elapsed':'');
}
async function refreshTasks() {
    if (!connected || by('job-monitor').hidden || tasksLoading || document.hidden) return;
    tasksLoading = true;
    try {
        const rows = await request('/api/tasks');
        if (!connected || by('job-monitor').hidden) return;
        syncTaskFlyoutControls();
        phoneTaskWork=rows.some(row=>['running','queued'].includes(row.status));by('phone-task-clear-finished').disabled=!rows.some(row=>row.phone_clearable===true);
        const currentUsage=phoneTokenText(latestPhoneState?.usage),signature=JSON.stringify([rows,currentUsage,latestPhoneState?.running]);
        if (signature!==previousTasks) {
            previousTasks=signature;
            const cards=rows.map(row=>{
                const card=element('li',null,'phone-task'),heading=element('div',null,'section-head');
                heading.append(element('strong',row.category),element('span',taskLabels[row.status]||'Unknown','phone-task-state'));
                card.append(heading);
                if (['running','queued'].includes(row.status)) {
                    const bar=element('progress');bar.max=100;
                    const measurable=Number.isFinite(row.stage_percent)?row.stage_percent:row.status==='running'&&Number.isFinite(row.percent)?row.percent:null;
                    if(measurable!==null)bar.value=measurable;
                    bar.setAttribute('aria-label',row.category+' progress');
                    const line=element('div',null,'phone-task-progress-label');
                    line.append(element('span',row.stage|| (row.status==='queued'?'Queued':'Working')),element('span',measurable===null?'Working':Math.round(measurable)+'%'+(row.progress_scope==='stage'?' · stage':row.progress_scope==='transfer'?' · transfer':'')));
                    card.append(line,bar,element('p',phoneEtaText(row),'phone-task-eta'));
                    if(row.progress_scope==='transfer'&&Number.isFinite(row.downloaded_bytes)&&Number.isFinite(row.total_download_bytes)){const done=row.downloaded_bytes,total=row.total_download_bytes,speed=row.transfer_bytes_per_second;card.append(element('p',phoneTransferSize(done)+' / '+phoneTransferSize(total)+' · '+phoneTransferSize(Math.max(0,total-done))+' remaining'+(Number.isFinite(speed)?' · '+(speed/1e6).toFixed(1)+' MB/s':''),'phone-transfer-detail'));}
                }
                const tokens=phoneTokenText(row.usage);if(tokens)card.append(element('p',tokens,'phone-token-usage'));
                if (row.started_at) {
                    const when=new Date(row.started_at*1000).toLocaleString([], {month:'short',day:'numeric',hour:'numeric',minute:'2-digit'});
                    card.append(element('span',when,'phone-task-date'));
                }
                return card;
            });
            if(currentUsage){const usage=element('li',null,'phone-task');usage.append(element('strong','Current conversation'),element('p',currentUsage,'phone-token-usage'));cards.unshift(usage);}
            by('tasks-list').replaceChildren(...cards);
        }
        notice('tasks-status',rows.length?'':'No tasks reported yet.');
    } catch {
        if (connected) notice('tasks-status','Could not load tasks. Retrying.');
    } finally { tasksLoading=false; }
}

function openPhoneImagePreview(artifact,img,button){
    if(!connected||!artifactTicket(artifact)||!img.isConnected||document.querySelector('.phone-output-preview[open]'))return;
    const dialog=element('dialog',null,'phone-output-preview'),head=element('div',null,'phone-model-sheet-heading'),title=element('h2',artifact.name),close=element('button','Close');
    dialog.setAttribute('aria-label','Image preview');close.type='button';head.append(title,close);
    const download=phoneImageDownload(artifact,'Download image');
    dialog.append(head,img,download);document.body.append(dialog);
    close.onclick=()=>dialog.close();dialog.addEventListener('close',()=>{if(phoneExportLink&&dialog.contains(phoneExportLink))releasePhoneExport();if(button.isConnected&&connected)button.append(img);dialog.remove();},{once:true});
    bindPhoneBackdropDismiss(dialog);dialog.showModal();close.focus();
}
function phoneMeshProperties(artifact){
    const detail=element('details',null,'phone-mesh-properties'),summary=element('summary','Properties'),body=element('div');
    const status=element('p','Open to read model properties.','note');status.setAttribute('role','status');
    detail.append(summary,body);body.append(status);
    let pending=false,loaded=false;
    detail.addEventListener('toggle',async()=>{
        if(!detail.open||pending||loaded||!detail.isConnected||!connected)return;
        pending=true;status.textContent='Reading model properties…';
        const scope=phoneActiveChat;
        try{
            const props=await request('/api/mesh-properties',{ticket:artifactTicket(artifact)});
            if(!detail.isConnected||!connected||scope!==phoneActiveChat)return;
            const data=element('dl');const number=value=>Number.isSafeInteger(value)&&value>=0?value.toLocaleString():'Unavailable';
            const pairs=[['Format',props.format==='GLB 2.0'?props.format:'Unavailable'],['File size',Number.isSafeInteger(props.size_bytes)?(props.size_bytes/1048576).toFixed(2)+' MiB':'Unavailable'],['Meshes',number(props.mesh_count)],['Primitives',number(props.primitive_count)],['Vertex entries',number(props.vertex_entries)],['Triangle count',number(props.triangle_count)],['Materials',number(props.material_count)],['Textures',number(props.texture_count)]];
            const bounds=props.bounds;
            const vector=v=>Array.isArray(v)&&v.length===3&&v.every(x=>typeof x==='number'&&Number.isFinite(x));
            if(bounds&&vector(bounds.min)&&vector(bounds.max)){
                const display=v=>v.map(x=>Number(x.toPrecision(5)).toLocaleString(undefined,{maximumSignificantDigits:5})).join(' × ');
                pairs.push(['Local bounds min',display(bounds.min)],['Local bounds max',display(bounds.max)]);
            }else pairs.push(['Local bounds','Unavailable']);
            for(const [label,value] of pairs)data.append(element('dt',label),element('dd',value));
            body.replaceChildren(data,element('p','Declared mesh data. Vertex entries may repeat across primitives; bounds exclude scene transforms. STL / OBJ conversion remains available on the PC.','note'));loaded=true;
        }catch(error){
            if(detail.isConnected&&connected)status.textContent=String(error.message||'Properties unavailable. Download the original or inspect it on the PC.');
        }finally{pending=false;}
    });
    return detail;
}
function preview(artifact) {
    const figure = element('figure');
    figure.append(element('figcaption', artifact.name));
    let media;
    const modelPreview=artifact.kind==='3D model'&&artifact.name.toLowerCase().endsWith('.glb')&&!!artifactTicket(artifact);
    const previewUrl=modelPreview?artifact.url+'?preview=1':artifact.url;
    if (modelPreview) {
        media = element('model-viewer');
        media.setAttribute('alt', artifact.name);
        media.setAttribute('camera-controls', '');
        media.setAttribute('shadow-intensity', '0.8');
        const fallback=()=>media.replaceWith(element('p','Preview unavailable. You can still download the model.'));
        media.addEventListener('error',fallback,{once:true});
        media.addEventListener('load',()=>{media.dataset.previewReady='true';},{once:true});
        (viewerModule??=import('/viewer.js')).catch(fallback);
    } else {
        const tag = {Image:'img', Audio:'audio', Video:'video'}[artifact.kind];
        if (tag) {
            media = element(tag);
            if (tag === 'img') { media.alt = artifact.name; media.loading = 'lazy'; }
            else { media.controls = true; media.preload = 'metadata'; media.playsInline = true; }
        }
    }
    if (media) {
        let display=media;
        if(artifact.kind==='Image'&&artifactTicket(artifact)){
            const enlarge=element('button',null,'phone-image-enlarge');enlarge.type='button';enlarge.setAttribute('aria-label','Enlarge image '+artifact.name);enlarge.append(media);enlarge.onclick=()=>openPhoneImagePreview(artifact,media,enlarge);display=enlarge;
        }
        if(phoneCaps?.direct_download===true&&artifactTicket(artifact)){
            const loadPreview=element('button',relayBrowser?'Load preview through ngrok':'Load preview');
            loadPreview.type='button';loadPreview.onclick=()=>{media.setAttribute('src',previewUrl);loadPreview.replaceWith(display);};
            figure.append(loadPreview);
        }else{media.setAttribute('src',previewUrl);figure.append(display);}
    }
    if(modelPreview&&phoneCaps?.mesh_properties===true)figure.append(phoneMeshProperties(artifact));
    figure.append(phoneImageDownload(artifact));
    return figure;
}

// Small, text-only Markdown subset. Never parse assistant output as HTML or load its URLs.
function phoneMarkdown(text){
    const body=element('div',null,'phone-markdown');
    const lines=String(text??'').replace(/\r\n?/g,'\n').split('\n');
    function inline(node,value,allowBold=true){
        const pattern=allowBold?/(`{1,3})([^`\n]+)\1|(\*\*|__)([^\n]+?)\3/g:/(`{1,3})([^`\n]+)\1/g;
        let start=0,match;
        while((match=pattern.exec(value))!==null){
            if(match.index>start)node.append(document.createTextNode(value.slice(start,match.index)));
            if(match[1])node.append(element('code',match[2]));
            else{const strong=element('strong');inline(strong,match[4],false);node.append(strong);}
            start=pattern.lastIndex;
        }
        if(start<value.length)node.append(document.createTextNode(value.slice(start)));
    }
    const fence=/^ {0,3}(`{3,}|~{3,})(?:[A-Za-z0-9_.+-]{1,32})?\s*$/;
    const heading=/^ {0,3}(#{1,6})\s+(.+)$/;
    const item=/^ {0,3}(?:(\d{1,6})[.)]|[-+*])\s+(.+)$/;
    const quote=/^ {0,3}>\s?(.*)$/;
    const block=line=>fence.test(line)||heading.test(line)||item.test(line)||quote.test(line);
    for(let i=0;i<lines.length;){
        const line=lines[i];
        if(!line.trim()){i++;continue;}
        const f=line.match(fence), h=line.match(heading), l=line.match(item), q=line.match(quote);
        if(f){
            const rows=[], delimiter=f[1][0], minimum=f[1].length;
            for(i++;i<lines.length;i++){
                const next=lines[i].trim();
                if(next.length>=minimum&&[...next].every(ch=>ch===delimiter)){i++;break;}
                rows.push(lines[i]);
            }
            const pre=element('pre');pre.append(element('code',rows.join('\n')));body.append(pre);
        }else if(h){
            const tag=element('h'+Math.min(5,h[1].length+1));inline(tag,h[2]);body.append(tag);i++;
        }else if(l){
            const ordered=!!l[1],list=element(ordered?'ol':'ul');
            if(ordered&&Number(l[1])!==1)list.start=Number(l[1]);
            while(i<lines.length){
                const match=lines[i].match(item);
                if(!match||!!match[1]!==ordered)break;
                const li=element('li');inline(li,match[2]);list.append(li);i++;
            }
            body.append(list);
        }else if(q){
            const rows=[];let next;
            while(i<lines.length&&(next=lines[i].match(quote))){rows.push(next[1]);i++;}
            const tag=element('blockquote');inline(tag,rows.join('\n'));body.append(tag);
        }else{
            const rows=[line];i++;
            while(i<lines.length&&lines[i].trim()&&!block(lines[i]))rows.push(lines[i++]);
            const tag=element('p');inline(tag,rows.join('\n'));body.append(tag);
        }
    }
    return body;
}


// One body-level popup keeps actions outside the chat's clipped scrolling
// surface. All coordinates are relative to the visible viewport and composer.
let phoneReplyPopup=null,phoneReplyMenuSerial=0,phoneReplyPositionFrame=0;
function closePhoneReplyPopup(restoreFocus=false){
    const opened=phoneReplyPopup;
    if(!opened)return;
    phoneReplyPopup=null;opened.trigger.setAttribute('aria-expanded','false');opened.menu.remove();
    if(restoreFocus&&opened.trigger.isConnected)opened.trigger.focus({preventScroll:true});
}
function positionPhoneReplyPopup(){
    const opened=phoneReplyPopup;
    if(!opened)return false;
    const {trigger,menu}=opened;
    if(!trigger.isConnected||!connected||activeView!=='chat'){closePhoneReplyPopup();return false;}
    const v=window.visualViewport,anchor=trigger.getBoundingClientRect(),pane=by('messages').getBoundingClientRect();
    const composer=by('compose').getBoundingClientRect(),gap=6,margin=8;
    const leftEdge=(v?.offsetLeft||0)+margin,rightEdge=(v?.offsetLeft||0)+(v?.width||window.innerWidth)-margin;
    const top=Math.max((v?.offsetTop||0)+margin,pane.top+2);
    const bottom=Math.min((v?.offsetTop||0)+(v?.height||window.innerHeight)-margin,pane.bottom-2,composer.top-3);
    if(anchor.bottom<=top||anchor.top>=bottom||rightEdge-leftEdge<70||bottom-top<44){closePhoneReplyPopup();return false;}
    const width=Math.min(206,rightEdge-leftEdge);
    menu.style.width=width+'px';menu.style.maxHeight='none';
    const natural=Math.ceil(menu.getBoundingClientRect().height);
    const above=Math.max(0,anchor.top-gap-top),below=Math.max(0,bottom-anchor.bottom-gap);
    // Prefer downward when there is room; next to the composer open upward.
    const up=below<natural&&(above>=below||above>=natural);
    const room=up?above:below;
    if(room<40){closePhoneReplyPopup();return false;}
    const height=Math.min(natural,room);
    menu.style.maxHeight=height+'px';
    const x=Math.max(leftEdge,Math.min(rightEdge-width,anchor.left));
    const y=up?Math.max(top,anchor.top-gap-height):Math.min(bottom-height,anchor.bottom+gap);
    menu.style.left=Math.round(x)+'px';menu.style.top=Math.round(y)+'px';
    menu.dataset.placement=up?'above':'below';menu.style.visibility='visible';
    return true;
}
function schedulePhoneReplyPosition(){
    if(!phoneReplyPopup||phoneReplyPositionFrame)return;
    phoneReplyPositionFrame=requestAnimationFrame(()=>{phoneReplyPositionFrame=0;positionPhoneReplyPopup()});
}
function openPhoneReplyPopup(trigger,menu,fromKeyboard=false){
    if(phoneReplyPopup?.trigger===trigger){closePhoneReplyPopup();return;}
    closePhoneReplyPopup();
    phoneReplyPopup={trigger,menu};
    trigger.setAttribute('aria-expanded','true');
    menu.style.visibility='hidden';document.body.append(menu);
    if(positionPhoneReplyPopup()&&fromKeyboard)menu.querySelector('button')?.focus({preventScroll:true});
}
document.addEventListener('pointerdown',event=>{
    const popup=phoneReplyPopup;
    if(popup&&!popup.trigger.contains(event.target)&&!popup.menu.contains(event.target))closePhoneReplyPopup();
},true);
document.addEventListener('keydown',event=>{
    if(event.key==='Escape'&&phoneReplyPopup){event.preventDefault();event.stopPropagation();closePhoneReplyPopup(true);}
},true);
window.addEventListener('resize',schedulePhoneReplyPosition,{passive:true});
window.visualViewport?.addEventListener('resize',schedulePhoneReplyPosition,{passive:true});
window.visualViewport?.addEventListener('scroll',schedulePhoneReplyPosition,{passive:true});
document.addEventListener('scroll',event=>{
    if(phoneReplyPopup?.menu.contains(event.target))return;schedulePhoneReplyPosition();
},true);
window.addEventListener('blur',()=>closePhoneReplyPopup());
document.addEventListener('visibilitychange',()=>{if(document.hidden)closePhoneReplyPopup()});

// Subtle per-response actions. Keep the original reply as plain text: copying
// it never requests a rerun or exposes any hidden model reasoning.
function phoneReplyActions(message,user=false,retryOffer=null){
    const rail=element('div',null,'phone-reply-actions');
    if(!user&&Number.isFinite(message.work_seconds)&&message.work_seconds>=0)
        rail.append(element('small','Worked for '+phoneDuration(message.work_seconds),'phone-reply-duration'));
    const value=typeof message.content==='string'?message.content:'';
    if(!value.trim())return rail;
    const trigger=element('button','\u2026','phone-reply-more-trigger');
    trigger.type='button';trigger.setAttribute('aria-label',user?'More message actions':'More response actions');trigger.setAttribute('aria-haspopup','menu');trigger.setAttribute('aria-expanded','false');
    const actions=element('div',null,'phone-reply-more-menu');
    actions.id='phone-reply-menu-'+(++phoneReplyMenuSerial);actions.setAttribute('role','menu');actions.setAttribute('aria-label',user?'Message actions':'Response actions');trigger.setAttribute('aria-controls',actions.id);
    const feedback=element('small',null,'phone-reply-feedback');feedback.setAttribute('role','status');
    const copy=element('button',user?'Copy message':'Copy response');copy.type='button';copy.setAttribute('role','menuitem');
    copy.onclick=async()=>{
        let ok=false;
        try{if(navigator.clipboard?.writeText){await navigator.clipboard.writeText(value);ok=true;}}catch{}
        if(!ok){
            const active=document.activeElement,selection=window.getSelection();
            const ranges=selection?Array.from({length:selection.rangeCount},(_,i)=>selection.getRangeAt(i).cloneRange()):[];
            const field=element('textarea');field.value=value;field.readOnly=true;
            field.className='phone-reply-copy-buffer';document.body.append(field);
            try{field.focus({preventScroll:true});field.select();ok=!!document.execCommand('copy');}
            catch{}finally{field.remove();active?.focus({preventScroll:true});if(selection){selection.removeAllRanges();for(const range of ranges)selection.addRange(range);}}
        }
        if(phoneReplyPopup?.trigger===trigger)closePhoneReplyPopup(true);
        feedback.textContent=ok?'Copied':'Copy unavailable. Select the response to copy.';
    };
    actions.append(copy);
    if(typeof navigator.share==='function'){
        const share=element('button',user?'Share message':'Share response');share.type='button';share.setAttribute('role','menuitem');
        share.onclick=async()=>{
            try{await navigator.share({text:value});if(phoneReplyPopup?.trigger===trigger)closePhoneReplyPopup(true);}
            catch(error){if(error?.name!=='AbortError')feedback.textContent='Sharing is unavailable.';}
        };
        actions.append(share);
    }
    if(!user&&retryOffer){
        const regenerate=element('button','Regenerate response');regenerate.type='button';regenerate.setAttribute('role','menuitem');
        regenerate.onclick=async()=>{
            if(phoneReplyPopup?.trigger===trigger)closePhoneReplyPopup(true);
            if(!window.confirm('Replace the last response with a new reply?'))return;
            await regeneratePhoneReply(retryOffer,feedback);
        };
        actions.append(regenerate);
    }
    if(message.management){
        const management=message.management;
        function add(label,callback){
            const button=element('button',label);button.type='button';button.setAttribute('role','menuitem');
            button.onclick=()=>{closePhoneReplyPopup();callback();};actions.append(button);
        }
        add('Use as prompt',()=>{
            const field=by('message'),existing=field.value.trim();
            if(existing&&existing!==value&&!window.confirm('Replace the unsent draft with this message?'))return;
            if(value.length>20000){notice('chat-status','This message exceeds the phone prompt limit. Copy part of it instead.');return;}
            field.value=value;field.dispatchEvent(new Event('input',{bubbles:true}));field.focus();
        });
        if(management.can_edit)add('Edit message',()=>showPhoneMessageEdit(management,value));
        add('Delete message',()=>{
            if(window.confirm('Permanently delete only this message from both devices?'))void changePhoneMessage(management,'delete');
        });
    }
    rail.append(trigger,feedback);
    trigger.onclick=event=>openPhoneReplyPopup(trigger,actions,event.detail===0);
    trigger.onkeydown=event=>{if(event.key==='ArrowDown'||event.key==='ArrowUp'){event.preventDefault();if(phoneReplyPopup?.trigger!==trigger)openPhoneReplyPopup(trigger,actions,true);else actions.querySelector('button')?.focus({preventScroll:true});}};
    actions.addEventListener('keydown',event=>{
        if(!['ArrowDown','ArrowUp','Home','End','Tab'].includes(event.key))return;
        if(event.key==='Tab'){closePhoneReplyPopup(true);return;}
        event.preventDefault();const buttons=[...actions.querySelectorAll('button')],at=buttons.indexOf(document.activeElement);
        const next=event.key==='Home'?0:event.key==='End'?buttons.length-1:event.key==='ArrowDown'?(at+1)%buttons.length:(at-1+buttons.length)%buttons.length;
        buttons[next]?.focus({preventScroll:true});
    });
    return rail;
}
function phoneMessageRow(message,node,user,retryOffer=null){
    const row=element('div',null,'phone-message-row '+(user?'phone-message-row-user':'phone-message-row-assistant'));
    const body=element('div',null,'phone-message-body');body.append(node);
    if(!message.partial)body.append(phoneReplyActions(message,user,retryOffer));
    row.append(body);
    if(Number.isFinite(message.created_at)&&message.created_at>0){
        const stamp=new Date(message.created_at*1000);
        if(Number.isFinite(stamp.getTime())){
            const time=element('time',stamp.toLocaleTimeString(undefined,{hour:'numeric',minute:'2-digit'}),'phone-message-time');
            time.dateTime=stamp.toISOString();time.setAttribute('aria-label',stamp.toLocaleString());
            row.classList.add('phone-message-row-timed');row.tabIndex=0;
            row.append(time);
        }
    }
    return row;
}
function showPhoneMessageEdit(management,value){
    const dialog=element('dialog',null,'phone-message-edit-dialog');dialog.id='phone-message-edit-dialog';dialog.setAttribute('aria-label','Edit message');
    const heading=element('h3','Edit message'),field=element('textarea');field.value=value;field.maxLength=20000;field.rows=6;field.setAttribute('aria-label','Message text');
    const warning=element('p',management.following?'Saving removes '+management.following+' later message(s) on both devices. It does not run a model automatically.':'Saving replaces this message on both devices.');
    const cancel=element('button','Cancel'),save=element('button','Save edit');cancel.type=save.type='button';
    cancel.onclick=()=>dialog.close();save.onclick=()=>{
        const content=field.value.trim();if(!content)return;
        if(content===value.trim()){dialog.close();return;}
        if(!window.confirm(management.following?'Save this edit and permanently remove the later messages?':'Save this edited message on both devices?'))return;
        dialog.close();void changePhoneMessage(management,'edit',content);
    };
    dialog.append(heading,field,warning,cancel,save);dialog.addEventListener('close',()=>dialog.remove(),{once:true});
    document.body.append(dialog);dialog.showModal();field.focus();
}
async function changePhoneMessage(management,action,content){
    if(!connected||awaiting||phoneChatNavigationBusy||phoneModelSavePending||phoneMessageQueue?.inFlight||latestPhoneState?.running||latestPhoneState?.workflows?.running){notice('chat-status','Wait for the current phone task.');return;}
    if(management?.conversation!==phoneActiveChat){notice('chat-status','The active chat changed. Open the message again.');return;}
    if(phoneMessageQueue?.list(phoneQueueScope).length){notice('chat-status','Send or remove queued messages before changing chat history.');return;}
    const epoch=sessionEpoch,nav=++phoneChatNavigationEpoch;phoneChatNavigationBusy=true;
    by('send').disabled=true;by('new-chat').disabled=true;by('message').readOnly=true;
    try{
        const data={conversation:management.conversation,index:management.index,stamp:management.stamp,action,confirmed:true};
        if(action==='edit')data.content=content;
        const result=await request('/api/phone-message-change',data);
        if(!connected||epoch!==sessionEpoch||nav!==phoneChatNavigationEpoch)return;
        if(result.conversation!==management.conversation||result.index!==management.index||result.action!==action||result.state?.active_chat!==management.conversation||!Array.isArray(result.state.messages))throw Error('The PC did not confirm the message change. Refresh and try again.');
        latestPhoneState=result.state;paintOpenedPhoneChat(result.state);
        notice('chat-status',action==='delete'?'Message deleted on both devices.':result.changed?'Message edited on both devices.':'No change.');
    }catch(error){if(epoch===sessionEpoch&&nav===phoneChatNavigationEpoch)notice('chat-status',error.message);}
    finally{
        if(epoch===sessionEpoch&&nav===phoneChatNavigationEpoch){
            phoneChatNavigationBusy=false;by('message').readOnly=false;syncPhoneQueueSend();renderPhoneMessageQueue();schedulePhoneQueuePump();
            by('new-chat').disabled=Boolean(latestPhoneState?.running||awaiting);planPhonePoll(800);
        }
    }
}
let phoneChatWork=null,phoneChatWorkTimer=0;
function phoneChatWorkTick(){
    if(!connected||!phoneChatWork){by('phone-chat-working')?.remove();clearInterval(phoneChatWorkTimer);phoneChatWorkTimer=0;return;}
    const pane=by('messages');
    let label=by('phone-chat-working');
    if(!label){
        const nearBottom=pane.scrollHeight-pane.scrollTop-pane.clientHeight<72;
        label=element('div',null,'phone-chat-working');label.id='phone-chat-working';
        const text=element('span',null,'phone-chat-working-text');
        const dots=element('span','•••','phone-chat-working-dots');dots.setAttribute('aria-hidden','true');
        label.append(text,dots);pane.append(label);if(nearBottom&&activeView==='chat')pane.scrollTop=pane.scrollHeight;
    }
    const text=label.firstElementChild;
    const seconds=phoneChatWork.elapsed===null?null:phoneChatWork.elapsed+(performance.now()-phoneChatWork.checked)/1000;
    const value=(seconds===null?'Working.':'Working for '+phoneDuration(Math.floor(seconds)))+(phoneChatWork.tokens?' · '+phoneChatWork.tokens:'');
    if(text.textContent!==value)text.textContent=value;
}
function paintChatWork(state){
    if(!state.running){phoneChatWork=null;phoneChatWorkTick();return;}
    const elapsed=Number.isFinite(state.chat_work_elapsed_seconds)&&state.chat_work_elapsed_seconds>=0?state.chat_work_elapsed_seconds:null;
    phoneChatWork={elapsed,checked:performance.now(),tokens:phoneTokenText(state.usage)};phoneChatWorkTick();
    if(!phoneChatWorkTimer)phoneChatWorkTimer=setInterval(phoneChatWorkTick,1000);
}

// Left swipe reveals times on the right, then returns to rest on release.
// Only touch/pen horizontal intent captures a pointer; vertical scrolling,
// long presses, text selection, nested media and action controls keep normal behavior.
(()=>{
    const pane=by('messages');let gesture=null;
    const noSwipe='button,a,input,select,textarea,summary,details,video,audio,model-viewer,[contenteditable]';
    const reset=()=>{const previous=gesture;gesture=null;pane.classList.remove('phone-time-scrubbing');pane.style.setProperty('--phone-time-drag','0px');pane.style.setProperty('--phone-time-reveal','0');if(previous&&pane.hasPointerCapture?.(previous.id)){try{pane.releasePointerCapture(previous.id);}catch{}}};
    pane.addEventListener('pointerdown',event=>{
        if(!event.isPrimary||!['touch','pen'].includes(event.pointerType)||event.button!==0||event.target.closest(noSwipe)||!event.target.closest('.phone-message-row')||window.getSelection()?.toString())return;
        gesture={id:event.pointerId,x:event.clientX,y:event.clientY,at:performance.now(),locked:false};
    });
    pane.addEventListener('pointermove',event=>{
        if(!gesture||gesture.id!==event.pointerId)return;
        const x=event.clientX-gesture.x,y=event.clientY-gesture.y;
        if(!gesture.locked){
            if(performance.now()-gesture.at>450||Math.abs(y)>12&&Math.abs(y)>=Math.abs(x)||x>12||window.getSelection()?.toString()){reset();return;}
            if(x>=-13||Math.abs(x)<Math.abs(y)*1.35)return;
            gesture.locked=true;pane.classList.add('phone-time-scrubbing');
            try{pane.setPointerCapture(event.pointerId);}catch{}
        }
        const drag=Math.max(0,Math.min(78,-x));
        pane.style.setProperty('--phone-time-drag',drag+'px');pane.style.setProperty('--phone-time-reveal',String(Math.min(1,drag/65)));
        if(event.cancelable)event.preventDefault();
    },{passive:false});
    for(const type of ['pointerup','pointercancel'])pane.addEventListener(type,event=>{if(gesture?.id===event.pointerId)reset();});
    // Transferring implicit touch capture from a message child to this pane emits
    // lostpointercapture on the child; it is not the end of the gesture.
    pane.addEventListener('lostpointercapture',event=>{if(event.target===pane&&gesture?.id===event.pointerId)reset();});
    window.addEventListener('blur',reset);
    document.addEventListener('visibilitychange',()=>{if(document.hidden)reset();});
})();

function paintMessages(messages) {
    const retryOffer=latestPhoneState?.retry_offer||null;
    const signature = JSON.stringify([messages,retryOffer]);
    if (signature === previousMessages) return;
    const pane=by('messages');
    const priorTop=pane.scrollTop;
    const wasAtBottom=pane.scrollHeight-priorTop-pane.clientHeight<72;
    closePhoneReplyPopup();
    previousMessages = signature;
    const result = [];
    for (const message of messages) {
        const user=message.role==='user';
        const node=element('div',null,'message '+(user?'user':'assistant'));
        if(user){
            node.textContent=message.content??'';
            if(Array.isArray(message.media)&&message.media.length){
                const attachments=element('div',null,'phone-saved-attachments');
                for(const row of message.media.slice(0,6)){if(row&&typeof row.name==='string')attachments.append(element('span',row.name.slice(0,120),'phone-saved-attachment'));}
                node.append(attachments);
            }
        }else node.append(phoneMarkdown(message.content));
        if(message.role==='assistant'&&typeof message.model_attribution==='string'&&message.model_attribution)node.append(element('small',message.model_attribution,'phone-model-attribution'));
        const tokens=phoneTokenText(message.usage);if(message.role==='assistant'&&tokens)node.append(element('small',tokens,'phone-token-usage'));
        if (message.artifact) {
            const media=preview(message.artifact);
            if(message.artifact.kind==='Image'){node.classList.add('phone-chat-image-result');media.classList.add('phone-chat-image-preview');}
            node.append(media);
        }
        if (message.creation && [...by('action').options].some(option => option.value === message.creation.action)) {
            const action = element('button','Open in Tools');
            action.type = 'button';
            action.onclick = () => {
                bindPhoneStudioPrompt(message.creation.action);
                by('action').value = message.creation.action;
                by('prompt').value = message.creation.prompt || '';
                toggleTools(true);
                void loadOptions();
            };
            node.append(element('br'),action);
        }
        result.push(phoneMessageRow(message,node,user,!user&&message===messages[messages.length-1]?retryOffer:null));
    }
    if (!result.length) result.push(element('h2','What can I help with?', 'empty phone-chat-greeting'));
    by('messages').replaceChildren(...result);
    if (activeView==='chat') pane.scrollTop=wasAtBottom?pane.scrollHeight:priorTop;
}

// The inline placeholder is not a chat message and does not create a fake artifact.
// Repaint only if needed; never restart the animation for every progress poll.
function paintImageProgress(progress){
    const pane=by('messages');let card=by('phone-chat-image-progress');
    if(!progress){card?.remove();return false;}
    const stage=String(progress.stage||'Preparing image');
    const percent=Number.isFinite(progress.percent)&&progress.percent>=0&&progress.percent<=100?Math.round(progress.percent):null;
    const nearBottom=pane.scrollHeight-pane.scrollTop-pane.clientHeight<72;
    if(!card){
        card=element('div',null,'phone-chat-image-progress');card.id='phone-chat-image-progress';
        const label=element('p',null,'phone-image-stage');label.id='phone-chat-image-stage';label.setAttribute('role','status');const eta=element('p',null,'phone-image-eta');eta.id='phone-chat-image-eta';
        const frame=element('div',null,'phone-image-placeholder');const dots=element('div',null,'phone-image-dots');dots.setAttribute('aria-hidden','true');frame.append(dots);
        const meter=element('div',null,'phone-image-meter');meter.id='phone-chat-image-meter';meter.setAttribute('role','progressbar');meter.setAttribute('aria-label','Image generation stage progress');meter.setAttribute('aria-valuemin','0');meter.setAttribute('aria-valuemax','100');frame.append(meter);const bar=element('progress',null,'phone-image-stage-bar');bar.id='phone-chat-image-stage-bar';bar.max=100;bar.setAttribute('aria-label','Current image generation stage');frame.append(bar);card.append(label,eta,frame);pane.append(card);
    }
    const label=by('phone-chat-image-stage'),meter=by('phone-chat-image-meter');
    if(label.textContent!==stage)label.textContent=stage;
    const eta=by('phone-chat-image-eta'),bar=by('phone-chat-image-stage-bar'),etaText=progress.stopping?'Stopping…':phoneEtaText(progress);if(eta.textContent!==etaText)eta.textContent=etaText;
    if(percent===null)bar.removeAttribute('value');else bar.value=percent;
    if(percent===null){meter.removeAttribute('aria-valuenow');meter.textContent='Working';}
    else{meter.setAttribute('aria-valuenow',String(percent));meter.textContent=percent+'%';}
    card.dataset.stopping=String(progress.stopping===true);
    if(activeView==='chat'&&nearBottom)pane.scrollTop=pane.scrollHeight;
    return true;
}

async function refresh() {
    if (!connected || refreshing || phoneChatNavigationBusy || document.hidden) return;
    refreshing = true;
    try {
        const epoch=sessionEpoch,nav=phoneChatNavigationEpoch,sendVersion=phoneQueueSendVersion;
        const state = await request('/api/state');
        if (!connected || epoch!==sessionEpoch || nav!==phoneChatNavigationEpoch || phoneChatNavigationBusy || sendVersion!==phoneQueueSendVersion) return;
        setPhoneConnection(true);phoneQueueOptimisticBusy=false;
        if(activeView==='home')void refreshPhoneHardware();
        bindPhoneQueueScope(state,true);
        phoneActiveChat=state.active_chat??null;applyPhoneConversationChoice(state);
        updateTaskCount(state.active_task_count);
        paintDownloads(state);
        paintMessages(state.partial ? [...state.messages,{role:'assistant',content:state.partial,partial:true}] : state.messages);
        const imageInChat=paintImageProgress(state.image_progress);
        paintChatWork(state);
        syncTaskFlyoutControls(state);
        phoneForegroundWork=state.running||state.workflows.running;
        if (Date.now() >= nextModelCheck && (nextModelCheck===0||activeView==='models')) void loadChatModels();
        syncPhoneQueueSend(state);renderPhoneMessageQueue();schedulePhoneQueuePump();
        by('new-chat').disabled = state.running || awaiting;
        by('stop').hidden = !state.running;
        // Creative Studio tasks aren't named workflows. The old Studio form
        // hid Stop for image jobs; show the appropriate owned phone control.
        const creative=state.creative_running===true;
        by('phone-image-stop').hidden=!creative;
        by('phone-creative-stop').hidden=!creative||by('action').value==='workflow';
        by('cancel-workflow').hidden = !state.workflows.running;
        for(const id of ['stop','phone-image-stop','phone-creative-stop','cancel-workflow']){
            const button=by(id),pending=id==='cancel-workflow'?false:state.cancel_pending===true;
            button.disabled=pending;button.textContent=pending?'Stopping…':({'stop':'Stop','phone-image-stop':'Stop current phone job','phone-creative-stop':'Cancel phone job','cancel-workflow':'Stop workflow'})[id];
        }
        if(activeView==='image-edit'&&state.workflows?.image_upscale){
            by('phone-image-stop').hidden=!(state.workflows.running||creative);
            if(state.workflows.running){
                by('phone-image-stop').textContent='Stop upscale';
                by('phone-image-submit').disabled=true;
            }else if(by('phone-image-edit-action').value==='upscale')by('phone-image-submit').disabled=false;
            if(state.workflows.status)notice('phone-image-edit-status',state.workflows.status);
        }
        if (activeView==='create'&&creative&&!awaiting&&state.status)notice('tool-status',state.status);
        if(phoneMaskedRun&&(phoneMaskedRun.epoch!==sessionEpoch||phoneMaskedRun.nav!==phoneChatNavigationEpoch))phoneMaskedRun=null;
        if(phoneMaskedRun&&creative){
            if(activeView==='image-edit'){
                by('phone-image-submit').disabled=true;
                notice('phone-image-edit-status',state.status||'Running selected image edit on your PC.');
            }
        }else if(phoneMaskedRun&&!state.running){
            phoneMaskedRun=null;
            if(activeView==='image-edit'){
                by('phone-image-submit').disabled=false;
                notice('phone-image-edit-status',state.status||'Selected image edit finished. See the latest session image.');
            }
        }else if(activeView==='image-edit'&&creative&&!awaiting&&state.status)notice('phone-image-edit-status',state.status);
        if (!awaiting) {
            notice('chat-status', imageInChat?'':state.running || (state.status && state.status !== 'Ready') ? state.status : '',
                state.running===true&&state.creative_running!==true&&state.cancel_pending!==true);
            if (by('action').value === 'workflow' && state.workflows.status) notice('tool-status',state.workflows.status);
        }
        const workflow = JSON.stringify(state.workflows.artifact);
        if (workflow !== previousWorkflow) {
            previousWorkflow = workflow;
            by('workflow-result').replaceChildren(...(state.workflows.artifact ? [preview(state.workflows.artifact)] : []));
        }
    } catch (error) {
        if (connected&&!phoneChatNavigationBusy){setPhoneConnection(false);notice('chat-status','Connection interrupted. Retrying automatically.');}
    } finally {
        refreshing = false;
    }
}

async function connect() {
    const nav=phoneChatNavigationEpoch;
    const state = await request('/api/state');
    connected = true;setPhoneConnection(true);
    by('connect').hidden = true;
    by('workspace').hidden = false;
    by('connection-label').hidden=false;by('open-phone-drawer').hidden=false;by('open-phone-tasks').hidden=false;updateTaskCount(state.active_task_count);populateDrawer();
    showView('chat');
    try{
        const caps=await request('/api/capabilities');
        if(!connected)return;
        phoneCaps=caps;bindPhonePrefs(caps.model_pref_scope);populateDrawer();if(activeView==='session')showDirectStatus();
        if(Array.isArray(caps.generation)){
            const allowed=new Set(caps.generation);
            if(caps.installed_workflows===true)allowed.add('workflow');
            if(caps.file_transcription===true)allowed.add('transcription');
            if(caps.voice_design===true)allowed.add('voice-design');
            for(const option of by('action').options){option.hidden=!allowed.has(option.value);option.disabled=option.hidden;}
            if(by('action').selectedOptions[0]?.disabled)
                by('action').value=[...by('action').options].find(option=>!option.disabled)?.value||'';
        }
    }catch{
        if(!connected)return;
        // Older servers rely on their own existing server-side allowlist.
    }
    if(!connected)return;
    if(nav===phoneChatNavigationEpoch&&!phoneChatNavigationBusy){bindPhoneQueueScope(state,false);phoneActiveChat=state.active_chat??null;applyPhoneConversationChoice(state);paintDownloads(state);paintMessages(state.partial?[...state.messages,{role:'assistant',content:state.partial,partial:true}]:state.messages);paintChatWork(state);}
    nextModelCheck = 0;
    void refresh();planPhonePoll();
}

let phoneConversationChoice=null,phoneModelSavePending=false,phoneModelSaveVersion=0;
let phoneChatRows=[],phonePickerRows=[],phoneQuantRows=[],phoneQuantFocus=false,phoneQuantPreview='',phoneQuantAt=0,phoneQuantFlight=null;
const phoneMuseFamily='muse-glimmer-1.5',phoneMuseName='Muse Glimmer 1.5';
const phoneMuseId=id=>typeof id==='string'&&id.toLowerCase().startsWith('ollama:hf.co/atomicchat/muse-glimmer-1.5-30b-uncensored-gguf:');
const phoneMuseRow=row=>row?.family===phoneMuseFamily||phoneMuseId(row?.id);
const phoneQuantKey=row=>row.quantization;
function safeChatQuantRows(raw){
    const valid=Array.isArray(raw)?raw.filter(row=>row?.family===phoneMuseFamily&&row.id&&row.installed!==false&&typeof row.quantization==='string'&&row.quantization.length>0&&row.quantization.length<=24):[];
    return valid.slice(0,40);
}
function phoneChatQuantVariants(){
    const rows=new Map();
    for(const row of [...safeChatQuantRows(phoneQuantRows),...safeChatQuantRows(phoneChatRows)])rows.set(phoneQuantKey(row),{...rows.get(phoneQuantKey(row)),...row});
    return [...rows.values()];
}
function receivePhoneQuantInventory(data){
    phoneQuantRows=safeChatQuantRows(data?.chat_quantizations);
    phoneQuantAt=Date.now();
}
function loadPhoneChatQuantizations(){
    if(!connected||phoneCaps?.chat_picker===true||phoneCaps?.model_inventory!==true||Date.now()-phoneQuantAt<45000)return Promise.resolve();
    if(phoneQuantFlight)return phoneQuantFlight;
    const epoch=sessionEpoch;
    phoneQuantFlight=request('/api/model-inventory').then(data=>{if(epoch===sessionEpoch){receivePhoneQuantInventory(data);syncPhoneModelSheet();}}).catch(()=>{}).finally(()=>{phoneQuantFlight=null;});
    return phoneQuantFlight;
}
function applyPhoneConversationChoice(state){
    if(!Object.hasOwn(state,'chat_model')||phoneModelSavePending)return;
    const desired=state.chat_model||(state.active_chat?'llm':phoneModelPreferences.chat?.model||'llm');
    phoneConversationChoice=desired;const picker=by('chat-model');
    if((picker.value===desired&&desired)||(!picker.value&&picker.selectedOptions[0]?.dataset.savedUnavailable===desired))return;
    for(const option of [...picker.options])if(option.dataset.savedUnavailable)option.remove();
    if([...picker.options].some(option=>option.value===desired&&!option.disabled))picker.value=desired;
    else{const unavailable=new Option(desired==='desktop-only'?'Desktop-only saved model':'Saved chat model unavailable','',true,true);unavailable.disabled=true;unavailable.dataset.savedUnavailable=desired;picker.prepend(unavailable);picker.value='';}
    syncPhoneModelSheet();
}
function phoneActiveQuant(){
    const selected=by('chat-model').value;
    return phoneChatQuantVariants().find(row=>row.id&&row.id===selected);
}
function phoneGib(value){return Number.isFinite(value)&&value>0?(value/1073741824).toFixed(1)+' GiB':'';}
function phoneInstallHelp(name){const note=by('phone-all-models-sheet').open?by('phone-all-models-status'):by('phone-chat-model-note');note.hidden=false;note.textContent='To install '+name+', open Chat > model picker on the PC, select Install, and approve the download there. Then refresh this list.';}
function phoneQuantPanel(onUpdate){
    const variants=phoneChatQuantVariants(),active=phoneActiveQuant();if(!variants.length)return null;
    const panel=element('section',null,'phone-quant-panel'),label=element('label','Variant'),select=element('select'),detail=element('p',null,'phone-quant-detail'),install=element('button','Install on PC','phone-quant-use');install.type='button';
    select.setAttribute('aria-label','Muse Glimmer 1.5 quantization');label.append(select);panel.append(label,detail,install);
    const installed=row=>Boolean(row.id&&[...by('chat-model').options].some(option=>option.value===row.id&&!option.disabled));
    select.replaceChildren(...[...variants].sort((a,b)=>Number(installed(b))-Number(installed(a))).map(row=>new Option(row.quantization+' · '+(installed(row)?'Installed':row.installable?'Not installed':'Unavailable')+(phoneGib(row.vram_estimate_bytes)?' · ~'+phoneGib(row.vram_estimate_bytes)+' VRAM':''),phoneQuantKey(row))));
    if(!variants.some(row=>phoneQuantKey(row)===phoneQuantPreview))phoneQuantPreview=phoneQuantKey(active||variants.find(row=>installed(row)&&row.quantization==='Q4_K_M')||variants.find(installed)||variants[0]);
    select.value=phoneQuantPreview;
    function paint(){const row=variants.find(item=>phoneQuantKey(item)===select.value);if(!row)return;
      detail.textContent=[phoneGib(row.bytes)?phoneGib(row.bytes)+' package':'',phoneGib(row.vram_estimate_bytes)?'~'+phoneGib(row.vram_estimate_bytes)+' VRAM estimate':'',!installed(row)&&!row.installable?row.status:''].filter(Boolean).join(' · ');
      install.hidden=installed(row)||!row.installable;install.onclick=()=>phoneInstallHelp(phoneMuseName+' '+row.quantization);
    }
    select.onchange=()=>{phoneQuantPreview=select.value;const row=variants.find(item=>phoneQuantKey(item)===select.value);if(row&&installed(row)){choosePhoneModel(row.id);onUpdate?.();}else paint();};
    paint();return panel;
}
function phoneChatFamilyRow(onclick,pressed){
    const row=element('button',null,'phone-model-sheet-row');row.type='button';row.dataset.modelFamily=phoneMuseFamily;
    row.append(element('span',phoneMuseName),element('span','\u2713','phone-model-check'));
    row.lastElementChild.setAttribute('aria-hidden','true');row.setAttribute('aria-pressed',String(pressed));
    row.onclick=onclick;return row;
}
async function loadChatModels() {
    nextModelCheck = Date.now() + 8000;
    try {
        const data=phoneCaps?.chat_picker===true?await request('/api/chat-picker'):null;
        const models=Array.isArray(data?.installed)?data.installed:await request('/api/models');
        if (!connected) return;
        phoneChatRows=models;phonePickerRows=Array.isArray(data?.choices)?data.choices:[];if(data)receivePhoneQuantInventory(data);
        const entries=models.map(model=>{
            const row=element('li',null,'phone-model');
            const label=element('div',null,'phone-model-label');label.append(element('span',model.name));
            if(typeof model.description==='string'&&model.description)label.append(element('small',model.description));
            row.append(label);
            const use=element('button','Use in Chat');use.type='button';
            use.onclick=()=>{choosePhoneModel(model.id);showView('chat');};
            row.append(use);return row;
        });
        by('models-list').replaceChildren(...entries);
        notice('models-status',models.length?'':'No chat models reported by this PC.');
        const picker = by('chat-model');
        const preferred = phoneConversationChoice || (!phoneActiveChat?phoneModelPreferences.chat?.model:null) || 'llm';
        picker.replaceChildren(new Option('Auto','llm'),...models.filter(model=>model.id!=='llm').map(model => new Option(model.name,model.id)));
        if (preferred==='llm'||models.some(model => model.id === preferred)) picker.value = preferred;
        else {
            const unavailable=new Option(preferred==='desktop-only'?'Desktop-only saved model':'Saved chat model unavailable','',true,true);
            unavailable.disabled=true;unavailable.dataset.savedUnavailable=preferred;picker.prepend(unavailable);picker.value='';
            notice('chat-status','Choose an installed Chat model or Auto. Your saved model is unavailable.');
        }
        syncPhoneModelSheet();
        nextModelCheck = Date.now() + 60000;
    } catch (error) {
        if (connected) notice(activeView==='models'?'models-status':'chat-status',error.message);
    }
}

let studioPicker=null,inventoryFlight=null,phoneInventory=null,phoneInventoryAt=0;
function tidyModelName(value){return typeof value==='string'?value.trim().slice(0,120):'';}
const inventoryStatuses={
    ready:['Ready on phone','Installed and supported for this phone action.'],
    'setup-required':['Set up on PC','Set up this model in Creative Studio on the PC.'],
    'desktop-only':['Desktop only','This model or workflow is not enabled for phone jobs.'],
    unavailable:['Unavailable','No supported phone setup is available.']
};
function safeInventory(raw){
    if(!Array.isArray(raw?.rows))return [];
    return raw.rows.slice(0,2000).filter(row=>row&&tidyModelName(row.name)&&Object.hasOwn(inventoryStatuses,row.status)).map(row=>({
        id:tidyModelName(row.id),name:tidyModelName(row.name),category:tidyModelName(row.category)||'Other',
        status:row.status,actions:Array.isArray(row.actions)?row.actions.filter(x=>typeof x==='string'):[],
        slots:Array.isArray(row.slots)?row.slots.filter(x=>x&&typeof x.action==='string'&&typeof x.key==='string'):[]
    }));
}
function loadPhoneInventory(){
    if(phoneCaps?.model_inventory!==true)return Promise.resolve([]);
    if(phoneInventory&&Date.now()-phoneInventoryAt<45000)return Promise.resolve(phoneInventory);
    if(!inventoryFlight){
        const epoch=sessionEpoch;
        inventoryFlight=request('/api/model-inventory').then(raw=>{
            if(epoch!==sessionEpoch)return [];
            phoneInventory=safeInventory(raw);phoneInventoryAt=Date.now();return phoneInventory;
        });
        const thisFlight=inventoryFlight;
        const done=()=>{if(inventoryFlight===thisFlight)inventoryFlight=null;};
        void thisFlight.then(done,done);
    }
    return inventoryFlight;
}
function modelRowsForStudio(rows,action,slot){
    return rows.filter(row=>row.slots.some(item=>item.action===action&&item.key===slot)&&row.status!=='ready');
}
function putStudioModelPicker(input,label,action,slot,choices){
    const items=Array.isArray(choices)?choices:[];
    const trigger=element('button',null,'phone-studio-model-trigger');
    trigger.type='button';trigger.setAttribute('aria-label','Choose '+label.toLowerCase());
    trigger.setAttribute('aria-haspopup','dialog');trigger.setAttribute('aria-controls','phone-studio-model-sheet');
    trigger.setAttribute('aria-expanded','false');
    const name=element('span',null,'phone-studio-model-current'),arrow=element('span','›','phone-studio-model-arrow');
    arrow.setAttribute('aria-hidden','true');trigger.append(name,arrow);
    const update=()=>{name.textContent=input.disabled?'No compatible model installed':input.selectedOptions[0]?.text||'Choose a model';};
    input.classList.add('phone-studio-native-model');
    if(input.nextElementSibling?.matches('.phone-studio-model-trigger'))input.nextElementSibling.remove();
    input.after(trigger);update();input.addEventListener('change',update,{signal:studioPickerSignal(input)});
    trigger.onclick=()=>{
        studioPicker={input,trigger,label,action,slot,items,notice:''};
        const dialog=by('phone-studio-model-sheet');by('phone-studio-model-title').textContent=label;
        by('phone-studio-model-search').value='';trigger.setAttribute('aria-expanded','true');dialog.showModal();
        paintStudioModelPicker();by('phone-studio-model-done').focus();
        const opened=studioPicker;
        if(phoneCaps?.model_inventory===true)void loadPhoneInventory().then(()=>{
            if(studioPicker===opened)paintStudioModelPicker();
        },()=>{
            if(studioPicker===opened){opened.notice='PC setup status is currently unavailable.';paintStudioModelPicker();}
        });
    };
}
const studioPickerListeners=new WeakMap();
function studioPickerSignal(input){
    studioPickerListeners.get(input)?.abort();
    const listen=new AbortController();studioPickerListeners.set(input,listen);return listen.signal;
}
function modelGroup(title,rows){
    const group=element('section',null,'phone-studio-model-group');
    group.append(element('h3',title),...rows);return group;
}
function infoModel(row){
    const item=element('div',null,'phone-studio-model-info'),text=element('div');
    text.append(element('strong',row.name),element('small',row.category));
    item.append(text,element('span',inventoryStatuses[row.status][0],'phone-model-badge'));
    return item;
}
function paintStudioModelPicker(){
    const state=studioPicker;if(!state)return;
    const list=by('phone-studio-model-items'),q=by('phone-studio-model-search').value.trim().toLowerCase();
    const matches=(...terms)=>!q||terms.some(term=>typeof term==='string'&&term.toLowerCase().includes(q));
    const current=state.input.value;
    const ready=state.items.filter(row=>matches(row.name,row.category)).map(row=>{
        const button=element('button',null,'phone-model-sheet-row');button.type='button';
        const label=element('span',row.name);
        if(row.reference_required&&state.action==='video')label.append(element('small','Reference image required','phone-model-option-hint'));
        if(row.reference_required&&state.action==='voice')label.append(element('small','Reference recording required','phone-model-option-hint'));
        button.append(label,element('span',row.id===current?'✓':'','phone-model-check'));
        button.lastChild.setAttribute('aria-hidden','true');button.setAttribute('aria-pressed',String(row.id===current));
        button.onclick=()=>{
            if(!state.input.isConnected||state.input.disabled||![...state.input.options].some(option=>option.value===row.id&&!option.disabled))return;
            state.input.value=row.id;state.input.dispatchEvent(new Event('change',{bubbles:true}));by('phone-studio-model-sheet').close();
        };
        return button;
    });
    const groups=[];if(ready.length)groups.push(modelGroup('Ready on phone',ready));
    list.replaceChildren(...(groups.length?groups:[element('p',q?'No matching models.':'No compatible model is installed. Install a model on your PC first.')]));
    by('phone-studio-model-status').textContent=state.notice||'Phone jobs can only use compatible installed models.';
}
function paintInventory(){
    const region=by('phone-model-inventory');
    if(phoneCaps?.model_inventory!==true){region.hidden=true;return;}
    region.hidden=false;
    const q=by('phone-inventory-search').value.trim().toLowerCase(),select=by('phone-inventory-filter').value;
    const rows=(phoneInventory||[]).filter(row=>row.status==='ready'&&(!select||row.status===select)&&(!q||[row.name,row.category].some(v=>v.toLowerCase().includes(q))));
    const groups=[];
    for(const status of Object.keys(inventoryStatuses)){
        const bucket=rows.filter(row=>row.status===status).map(infoModel);
        if(bucket.length)groups.push(modelGroup(inventoryStatuses[status][0],bucket));
    }
    by('phone-model-inventory-items').replaceChildren(...(groups.length?groups:[element('p','No matching models.')]));
}
// Manage Models catalog does not alter the installed-only Chat or Studio pickers.
let phoneCatalogRows=[],phoneCatalogFlight=null,phoneCatalogVersion=0,phoneCatalogTicket='',phoneCatalogInstalling=false;
function catalogBytes(n){return Number.isSafeInteger(n)&&n>=0?n>=1e9?(n/1e9).toFixed(2)+' GB':(n/1e6).toFixed(1)+' MB':'Size not reported';}
function paintPhoneCatalog(){
    const q=by('phone-catalog-search').value.trim().toLowerCase(),filter=by('phone-catalog-filter').value;
    const rows=phoneCatalogRows.filter(row=>(!q||[row.name,row.category].some(v=>v.toLowerCase().includes(q)))&&(!filter||(filter==='install'?row.install_available:row.status===filter)));
    const list=by('phone-catalog-items'),groups=[];
    for(const category of [...new Set(rows.map(row=>row.category))]){
        const cards=rows.filter(row=>row.category===category).map(row=>{
            const item=element('div',null,'phone-catalog-card');
            const top=element('div',null,'phone-studio-model-info'),title=element('div');
            title.append(element('strong',row.name),element('small',row.category));
            top.append(title,element('span',row.status==='installed'?'Installed':row.install_available?'Available':row.status==='setup-required'?'PC setup':'Unavailable','phone-model-badge'));
            const info=element('details');info.append(element('summary','Model details'),element('p',row.status_label+' · '+row.backend),element('p','License: '+row.license),element('p','Model files: '+catalogBytes(row.download_bytes)),element('p',row.compatibility),element('p',row.reason));
            item.append(top,info);
            if(row.install_available){const start=element('button','Review installation');start.type='button';start.onclick=()=>void reviewPhoneCatalogModel(row);item.append(start);}
            return item;
        });
        groups.push(modelGroup(category,cards));
    }
    list.replaceChildren(...(groups.length?groups:[element('p','No matching catalog models.')]));
}
async function loadPhoneCatalog(){
    const panel=by('phone-full-catalog');panel.hidden=phoneCaps?.manage_catalog!==true;
    if(panel.hidden)return;
    const epoch=sessionEpoch;
    if(!phoneCatalogFlight){
        const requestFlight=request('/api/phone-catalog').then(data=>{
            if(epoch!==sessionEpoch)return;
            phoneCatalogRows=Array.isArray(data?.rows)?data.rows.slice(0,2000).filter(row=>row&&typeof row.id==='string'&&typeof row.name==='string'&&typeof row.category==='string'&&['installed','setup-required','unavailable'].includes(row.status)):[];
            if(activeView==='models')paintPhoneCatalog();
            notice('phone-catalog-status','');
        }).catch(error=>{if(epoch===sessionEpoch)notice('phone-catalog-status',error.message);});
        phoneCatalogFlight=requestFlight;void requestFlight.finally(()=>{if(phoneCatalogFlight===requestFlight)phoneCatalogFlight=null;});
    }
    return phoneCatalogFlight;
}
async function reviewPhoneCatalogModel(row){
    if(!connected||phoneCatalogInstalling)return;
    const version=++phoneCatalogVersion,epoch=sessionEpoch,dialog=by('phone-catalog-review');
    phoneCatalogTicket='';by('phone-catalog-approve').checked=false;by('phone-catalog-review-consent').hidden=true;
    by('phone-catalog-install').hidden=true;by('phone-catalog-install').disabled=true;
    by('phone-catalog-review-title').textContent='Install '+row.name;
    by('phone-catalog-review-details').replaceChildren(element('p','Checking model files and disk space on your PC.'));
    notice('phone-catalog-review-status','');dialog.showModal();
    try{
        const response=await request('/api/phone-catalog-review',{id:row.id}),plan=response.result;
        if(epoch!==sessionEpoch||version!==phoneCatalogVersion||!dialog.open)return;
        if(!plan||typeof plan.ticket!=='string')throw Error('The PC did not return a verified install review.');
        phoneCatalogTicket=plan.ticket;
        const files=element('details'),deps=element('details');
        files.append(element('summary','Model files ('+plan.files.length+')'));
        for(const file of plan.files)files.append(element('p',file.repo+' / '+file.name+' · '+catalogBytes(file.bytes)));
        deps.append(element('summary','Runtime and packages'),element('p',plan.runtime+' · '+plan.device));
        for(const pkg of plan.packages)deps.append(element('p',pkg));
        by('phone-catalog-review-details').replaceChildren(element('p','Model download: '+catalogBytes(plan.download_bytes)+' · '+catalogBytes(plan.disk_free_bytes)+' free'),element('p','License: '+plan.license),element('p','Publisher: '+plan.publisher+' · '+plan.revision),element('p',plan.notice),files,deps);
        by('phone-catalog-review-consent').hidden=false;by('phone-catalog-install').hidden=false;
    }catch(error){if(epoch===sessionEpoch&&version===phoneCatalogVersion&&dialog.open)notice('phone-catalog-review-status',error.message);}
}
by('phone-catalog-search').oninput=paintPhoneCatalog;by('phone-catalog-filter').onchange=paintPhoneCatalog;
by('phone-catalog-review-close').onclick=()=>by('phone-catalog-review').close();
by('phone-catalog-review').addEventListener('close',()=>{phoneCatalogVersion++;phoneCatalogTicket='';by('phone-catalog-approve').checked=false;});
by('phone-catalog-approve').onchange=()=>by('phone-catalog-install').disabled=!by('phone-catalog-approve').checked||!phoneCatalogTicket||phoneCatalogInstalling;
by('phone-catalog-install').onclick=async()=>{
    if(!phoneCatalogTicket||by('phone-catalog-approve').checked!==true||phoneCatalogInstalling)return;
    const ticket=phoneCatalogTicket,epoch=sessionEpoch,dialog=by('phone-catalog-review');
    phoneCatalogTicket='';phoneCatalogInstalling=true;by('phone-catalog-install').disabled=true;by('phone-catalog-approve').disabled=true;notePhoneWork();
    try{const reply=await request('/api/phone-catalog-install',{ticket,approved:true});
        if(epoch===sessionEpoch){dialog.close();notice('phone-catalog-status',typeof reply.result==='string'?reply.result:'Check Downloads & Tasks on your PC.');}
    }catch(error){if(epoch===sessionEpoch&&dialog.open)notice('phone-catalog-review-status',error.message+' Review again before retrying.');}
    finally{phoneCatalogInstalling=false;by('phone-catalog-approve').disabled=false;if(epoch===sessionEpoch){void loadPhoneCatalog();void refreshTasks();}}
};
async function openPhoneModels(){
    void loadChatModels();void loadPhoneCatalog();
    if(phoneCaps?.model_inventory!==true){by('phone-model-inventory').hidden=true;return;}
    by('phone-model-inventory').hidden=false;
    by('phone-model-inventory-items').replaceChildren(element('p','Loading models on your PC.'));
    try{await loadPhoneInventory();if(activeView==='models')paintInventory();}
    catch{if(activeView==='models')by('phone-model-inventory-items').replaceChildren(element('p','Model setup status is unavailable. Installed chat models are shown above.'));}
}
by('phone-studio-model-search').oninput=paintStudioModelPicker;
by('phone-studio-model-done').onclick=()=>by('phone-studio-model-sheet').close();
by('phone-studio-model-sheet').addEventListener('close',()=>{
    studioPicker?.trigger.setAttribute('aria-expanded','false');studioPicker=null;
});

by('phone-inventory-search').oninput=paintInventory;
by('phone-inventory-filter').onchange=paintInventory;
// When the browser keyboard opens for Search, the scrollable result sheet stays in visual viewport.
(() => {
    const sheet=by('phone-studio-model-sheet'),search=by('phone-studio-model-search'),v=window.visualViewport;
    let blurTimer=0;
    const position=()=>{
        if(sheet.open&&(document.activeElement===search||blurTimer)&&window.innerWidth<=580&&v&&(!v.scale||Math.abs(v.scale-1)<.05)){
            const bottom=Math.max(0,window.innerHeight-Math.round(v.height+v.offsetTop));
            if(bottom>80){
                sheet.style.setProperty('--studio-model-keyboard-bottom',bottom+'px');
                sheet.style.setProperty('--studio-model-keyboard-height',Math.floor(v.height-10)+'px');
                return;
            }
        }
        sheet.style.removeProperty('--studio-model-keyboard-bottom');
        sheet.style.removeProperty('--studio-model-keyboard-height');
    };
    search.addEventListener('focus',()=>{clearTimeout(blurTimer);blurTimer=0;position();});
    // Tapping a model blurs Search before click. Keep the row in place for the tap.
    search.addEventListener('blur',()=>{clearTimeout(blurTimer);blurTimer=setTimeout(()=>{blurTimer=0;position();},180);});
    sheet.addEventListener('close',()=>{clearTimeout(blurTimer);blurTimer=0;position();});
    v?.addEventListener('resize',position,{passive:true});v?.addEventListener('scroll',position,{passive:true});
})();

function select(label, name, choices, action) {
    choices=Array.isArray(choices)?choices:[];
    const wrapper=element('div',null,'phone-studio-model-field'),caption=element('label',label);
    const input=element('select');input.id='phone-studio-model-'+name;caption.htmlFor=input.id;
    input.name = name;
    input.required = true;
    input.append(...choices.map(choice=>new Option(choice.name,choice.id)));
    if(action){applyPhoneModelPreference(input,action,name,choices);input.addEventListener('change',()=>storePhoneModelPref(action,name,input.value));}
    if (!choices.length) {
        input.append(new Option('No compatible model installed',''));
        input.disabled = true;
    }
    wrapper.append(caption,input);
    if(action)putStudioModelPicker(input,label,action,name,choices);
    return wrapper;
}

// Only artifacts already approved for this authenticated phone chat/session
// can appear here. Never query the desktop's filesystem or output inventory.
function bindGeneratedPhoneImages(input,limit=95_000_000){
    let allowNative=false;
    input.addEventListener('click',event=>{
        if(allowNative||!connected)return;
        event.preventDefault();
        const existing=document.querySelector('dialog.phone-generated-images[open]');
        if(existing)return;
        const dialog=element('dialog',null,'phone-generated-images');
        const header=element('div',null,'phone-generated-head');
        const close=element('button','Close'),browse=element('button','Browse files');
        close.type=browse.type='button';header.append(element('h2','Choose an image'),close);
        const search=element('input'),status=element('p',null,'note'),grid=element('div',null,'phone-generated-grid');
        search.type='search';search.placeholder='Search images';search.setAttribute('aria-label','Filter generated images');status.setAttribute('role','status');
        let controller=new AbortController(),busy=false;
        const scope=phoneActiveChat;
        const active=()=>dialog.open&&input.isConnected&&connected&&phoneActiveChat===scope;
        const rows=approvedArtifacts(latestPhoneState||{}).filter(row=>row.kind==='Image'&&typeof row.name==='string'&&/^\/file\/[a-zA-Z0-9_-]+$/.test(row.url));
        function render(){
            grid.replaceChildren();
            const query=search.value.trim().toLowerCase(),matches=rows.filter(row=>row.name.toLowerCase().includes(query));
            status.textContent=matches.length?'':rows.length?'No matching images.':'No generated images from this phone session yet.';
            for(const row of matches){
                const tile=element('button'),img=element('img'),name=element('span',row.name);
                tile.type='button';tile.title=row.name;const eligible=Number.isFinite(row.size)&&row.size>0&&row.size<=limit;tile.disabled=!eligible;if(eligible){img.src=row.url;img.alt='';img.loading='lazy';tile.append(img);}else tile.append(element('span','Over '+Math.round(limit/1e6)+' MB limit'));tile.append(name);grid.append(tile);
                tile.onclick=async()=>{
                    if(busy)return;
                    busy=browse.disabled=true;status.textContent='Opening image.';controller=new AbortController();
                    const timer=setTimeout(()=>controller.abort(),30000);
                    try{
                        if(!Number.isFinite(row.size)||row.size<=0||row.size>limit)throw Error('Choose an image within the '+Math.round(limit/1e6)+' MB limit.');
                        const response=await fetch(row.url,{credentials:'same-origin',cache:'no-store',signal:controller.signal});
                        if(!response.ok)throw Error('This generated image is no longer available.');
                        const blob=await response.blob();
                        if(!active())return;
                        if(!blob.size||blob.size>limit)throw Error('This image exceeds the upload limit.');
                        const ext=row.name.split('.').pop().toLowerCase();
                        const dt=new DataTransfer();dt.items.add(new File([blob],row.name,{type:'image/'+(ext==='jpg'?'jpeg':ext)}));input.files=dt.files;
                        input.dispatchEvent(new Event('change',{bubbles:true}));dialog.close();
                    }catch(error){if(dialog.open)status.textContent=error.name==='AbortError'?'Selection timed out. Close and try again.':error.message}
                    finally{clearTimeout(timer);busy=browse.disabled=false}
                };
            }
        }
        close.onclick=()=>dialog.close();
        browse.onclick=()=>{dialog.close();allowNative=true;try{input.click()}finally{allowNative=false}};
        dialog.addEventListener('close',()=>{controller.abort();dialog.remove()},{once:true});
        dialog.append(header,browse,element('h3','Generated images'),search,status,grid);document.body.append(dialog);
        bindPhoneBackdropDismiss(dialog);dialog.showModal();search.oninput=render;render();
    });
}
const recordingAccept='.wav,.mp3,.flac,.ogg,.m4a,.aac,.opus,.mp4,.mov,.m4v,.webm,.mkv,audio/*,video/*';
function fileField(label, name, accept, required, limit=95_000_000) {
    const row=element('div',null,'phone-upload-field'),caption=element('label',label),input=element('input');
    input.type='file';input.name=name;input.accept=accept;input.required=required;
    input.id='phone-upload-'+name.replace(/[^a-z0-9_-]/gi,'-');caption.htmlFor=input.id;
    if(accept==='image/*')bindGeneratedPhoneImages(input,limit);
    const note=element('small','Choose a supported file from your phone. Up to '+(limit<1e6?Math.round(limit/1000)+' KB':Math.round(limit/1e6)+' MB')+'.','note');
    const status=element('p',null,'note');status.setAttribute('role','status');
    const clear=element('button','Remove file');clear.type='button';clear.hidden=true;
    input.addEventListener('change',()=>{
        const file=input.files[0];clear.hidden=!file;
        input.setCustomValidity(file&&(!file.size||file.size>limit)?'Choose a nonempty file up to '+(limit<1e6?Math.round(limit/1000)+' KB':Math.round(limit/1e6)+' MB')+'.':'');
        status.textContent=file?file.name+' ('+(file.size/1e6).toFixed(2)+' MB)':'';
    });
    clear.onclick=()=>{input.value='';input.dispatchEvent(new Event('change',{bubbles:true}));};
    row.append(caption,input,note,status,clear);
    return row;
}

async function loadOptions() {
    const action = by('action').value, version = ++optionsRequest;
    const libraryTarget=action==='voice'?voiceLibraryTarget:'';voiceLibraryTarget='';
    const holder = by('tool-options');
    holder.replaceChildren();
    voiceTicket = '';
    referenceReady = false;
    by('run').disabled = true;
    notice('tool-status','Loading installed models…');
    try {
        const options = await request('/api/options?action='+encodeURIComponent(action));
        if (version !== optionsRequest) return;
        if(action==='voice'&&phoneCaps?.voice_design===true)options.media=(options.media||[]).filter(r=>!Array.isArray(r.voice_tasks)||r.voice_tasks.some(task=>task==='tts'||task==='clone'));
        if (action === 'image' || action === 'text-to-3d') holder.append(select('Image model','image',options.image,action));
        if (action === 'image-to-3d' || action === 'text-to-3d') {
            holder.append(select('3D model','mesh',options.mesh,action));
            const mesh=holder.querySelector('[name=mesh]'),panel=element('div',null,'phone-3d-controls');
            function showMeshControls(){
                panel.replaceChildren();
                if(action==='image-to-3d'&&['blip512','blip1024'].includes(mesh.value)){
                    panel.append(select('BLIP output','blip_output',[{id:'pbr',name:'Textured model'},{id:'geometry',name:'Geometry only'}]));
                    const label=element('label'),consent=element('input');
                    consent.type='checkbox';consent.name='blipConsent';
                    label.append(consent,document.createTextNode(' I confirm non-commercial use of BLIP-3D for this generation.'));
                    panel.append(label);return;
                }
                const selected=options.mesh.find(row=>row.id===mesh.value);
                if(selected?.geometry_only){
                    const hint=selected.requires_transparent_reference?'Geometry only. Choose a PNG or WebP with a removed background.':'Geometry only. This fixed native profile does not add texture or refinement.';
                    panel.append(element('p',hint,'muted'));return;
                }
                const controls=selected?.mesh_controls;
                if(!controls||!Array.isArray(controls.presets)||!controls.presets.length)return;
                panel.append(select('3D quality preset','mesh_preset',controls.presets.map(p=>({id:p,name:p}))));
                panel.querySelector('[name=mesh_preset]').value='Balanced';
                const textures=Array.isArray(controls.textures)?controls.textures:[];
                if(textures.length){
                    panel.append(select('Optional extra texturing','mesh_texture',textures));
                    panel.querySelector('[name=mesh_texture]').value='none';
                }
                panel.append(element('p',textures.length>1?'Optional UltraTex adds a separate texturing pass using an installed model. No new model is downloaded.':'No compatible UltraTex model is installed. Standard generation still uses the 3D model’s own output.','note'));
            }
            mesh.addEventListener('change',showMeshControls);
            holder.append(panel);showMeshControls();
        }
        if (['video','voice','voice-design','music','workflow','transcription'].includes(action)) holder.append(select(({voice:'Voice model','voice-design':'Voice design model',music:'Music model',video:'Video model',transcription:'Transcription model'})[action]||'Installed workflow','media',options.media,['workflow','transcription'].includes(action)?undefined:action));
        if(action==='image-to-3d')holder.append(fileField('Reference image','reference','image/*',true,12_000_000));
        if(action==='voice'||action==='voice-design'){
            const script=fileField('Import text script (optional)','script','.txt,text/plain',false,16000);
            script.querySelector('input').addEventListener('change',async event=>{
                const input=event.currentTarget,file=input.files[0],epoch=sessionEpoch,requestVersion=optionsRequest;
                if(!file||!input.checkValidity())return;
                try{
                    if(!/\.txt$/i.test(file.name))throw Error('Choose a UTF-8 .txt file.');
                    const text=new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer());
                    if(!connected||epoch!==sessionEpoch||requestVersion!==optionsRequest||!input.isConnected||input.files[0]!==file)return;
                    if(!text.trim()||text.length>2000||text.includes('\0'))throw Error('Choose a UTF-8 script of up to 2,000 characters.');
                    by('prompt').value=text;notice('tool-status','Script loaded. Edit the text before generating.');
                }catch(error){if(input.isConnected&&epoch===sessionEpoch)notice('tool-status',error.message);}
            });
            holder.append(script);
        }
        if(action==='transcription'){
            holder.append(fileField('Audio or video recording','recording',recordingAccept,true,12_000_000));
            holder.append(element('p','Transcribes the first 30 seconds using a compatible installed model. No new model is downloaded.','note'));
        }
        const dynamic = element('div');
        holder.append(dynamic);
        const media = holder.querySelector('[name=media]');
        let pendingVoiceLibraryTarget=libraryTarget,missingLibraryVoice=false;
        if(libraryTarget&&action==='voice'){
            const candidates=options.media.filter(r=>r.reference_allowed||r.reference_required);
            if(candidates.length){
                const chosen=candidates.find(r=>r.id===media.value)||candidates[0];media.value=chosen.id;
                const visible=media.parentElement.querySelector('.phone-studio-model-current');
                if(visible)visible.textContent=chosen.name;
            }else{
                by('run').disabled=true;
                holder.append(phoneVoiceLibraryButton('Use standard TTS instead',()=>void loadOptions()));
                notice('tool-status','Install a compatible voice-cloning model on the PC before reusing this saved voice.');
                return;
            }
        }
        // Keep per-model file inputs only inside the current form/session. A
        // detached input preserves its selection without including it in a run.
        const cachedFields=new Map();let detailRevision=0;
        const rememberField=(key,create)=>{if(!cachedFields.has(key))cachedFields.set(key,create());return cachedFields.get(key);};
        const rebuild = async () => {
            const chosen = media?.value, revision=++detailRevision;
            dynamic.replaceChildren();
            by('run').disabled=true;
            if (action === 'voice'||action==='voice-design') {
                voiceReferenceEpoch++;voiceTicket = '';
                referenceReady = false;
                const model = options.media.find(row=>row.id === chosen);
                const design=action==='voice-design';
                if(phoneCaps?.voice_design===true&&model){
                    const controls=element('div',null,'phone-voice-controls');
                    if(model.supports_delivery===true){
                        const label=element('label',design?'Describe the new voice':'Delivery direction (optional)'),direction=element('textarea');
                        direction.name='voice_instruction';direction.maxLength=1000;direction.rows=3;direction.required=design;
                        direction.placeholder=design?'A warm, clear narrator with a relaxed, expressive tone.':'Optional delivery notes for this model.';
                        label.append(direction);controls.append(label);
                    }
                    const spec=model.voice_speed;
                    if(!design&&model.id==='catalog:kokoro-82m'&&spec?.min===.5&&spec?.max===2&&spec?.step===.05&&spec?.default===1){
                        const label=element('label','Speaking speed'),speed=element('input');speed.type='number';speed.name='voice_speed';
                        speed.min=String(spec.min);speed.max=String(spec.max);speed.step=String(spec.step);speed.value=String(spec.default);speed.required=true;
                        label.append(speed);controls.append(label,element('p','Native Kokoro speaking speed. 1.0 is the original pace; no audio post-processing.','note'));
                    }
                    if(controls.childElementCount)dynamic.append(controls);
                }
                if (!design&&(model?.reference_required||model?.reference_allowed)) {
                    const field=rememberField('voice:'+chosen,()=>fileField(model.reference_required?'Reference recording':'Reference recording (optional)','voice',recordingAccept,model.reference_required===true,12_000_000));
                    const upload=field.querySelector('input'),consent=element('label'),checkbox=element('input');
                    checkbox.type='checkbox';checkbox.name='voicePermission';consent.append(checkbox,document.createTextNode(' I have permission to use this voice recording.'));
                    const profileLabel=element('label','Saved voice (optional)'),profile=element('select');
                    profile.name='voice_profile';profile.setAttribute('aria-label','Saved voice');profileLabel.append(profile);
                    const refreshProfiles=async selected=>{
                        const saved=await request('/api/voice-profiles').catch(()=>[]);
                        if(version!==optionsRequest||revision!==detailRevision)return;
                        profile.replaceChildren();
                        const first=element('option','Choose a new reference recording');first.value='';profile.append(first);
                        for(const p of Array.isArray(saved)?saved:[]){const opt=element('option',p.name);opt.value=p.id;profile.append(opt);}
                        if(selected&&[...profile.options].some(o=>o.value===selected))profile.value=selected;
                    };
                    const nameLabel=element('label','Save new voice as'),name=element('input');name.type='text';name.maxLength=80;name.placeholder='e.g. Narrator';nameLabel.append(name);
                    const save=element('button','Save voice to library');save.type='button';
                    const sync=()=>{
                        const saved=!!profile.value;upload.disabled=saved;field.hidden=saved;upload.required=!saved&&model.reference_required===true;
                        nameLabel.hidden=save.hidden=saved;save.disabled=saved||!upload.files[0]||!checkbox.checked;
                    };
                    profile.onchange=()=>{voiceReferenceEpoch++;voiceTicket='';referenceReady=false;checkbox.checked=false;sync()};
                    upload.onchange=()=>{voiceReferenceEpoch++;voiceTicket='';referenceReady=false;checkbox.checked=false;sync()};
                    checkbox.onchange=sync;
                    save.onclick=async()=>{
                        const file=upload.files[0],epoch=sessionEpoch,requestVersion=optionsRequest,profileRevision=detailRevision;
                        const valid=()=>connected&&epoch===sessionEpoch&&requestVersion===optionsRequest&&profileRevision===detailRevision&&upload.isConnected;
                        if(awaiting||!checkbox.checked||!file||!name.value.trim()||profile.value){notice('tool-status','Choose an authorized recording and enter a voice name.');return;}
                        if(!confirm('Save an independent copy of this recording for future voice cloning? Existing voices will not change.'))return;
                        awaiting=true;save.disabled=true;by('run').disabled=true;
                        try{
                            const ticket=await prepareVoice(file);
                            if(!valid()||!checkbox.checked||upload.files[0]!==file||profile.value)throw Error('The reference or permission changed.');
                            const reply=await request('/api/voice-profile',{ticket,name:name.value.trim(),authorized:true});
                            if(!valid())return;
                            await refreshProfiles(reply.result.id);profile.onchange();name.value='';
                            notice('tool-status','Voice saved to the PC Voice Library. Confirm permission to reuse it.');
                        }catch(error){if(valid())notice('tool-status',error.message)}
                        finally{awaiting=false;if(valid()){by('run').disabled=false;sync();}}
                    };
                    dynamic.append(profileLabel,field,consent,nameLabel,save);
                    const wanted=pendingVoiceLibraryTarget;pendingVoiceLibraryTarget='';
                    await refreshProfiles(wanted);if(version!==optionsRequest||revision!==detailRevision)return;
                    if(wanted&&profile.value!==wanted){missingLibraryVoice=true;}
                    sync();
                }
            }
            if(action==='video'&&chosen){
                const model=options.media.find(row=>row.id===chosen);
                if(model?.reference_allowed!==false)dynamic.append(rememberField('video:'+chosen,()=>fileField('Reference image','reference','image/*',model?.reference_required===true,12_000_000)));
            }
            if (action === 'workflow' && chosen) {
                const fields = await request('/api/fields?model='+encodeURIComponent(chosen));
                if (version !== optionsRequest || media.value !== chosen || revision!==detailRevision) return;
                dynamic.replaceChildren(...fields.filter(field=>!field.id.startsWith('_')).map(field=>
                    rememberField('workflow:'+chosen+':'+field.id,()=>fileField(field.label,'workflow:'+field.id,field.kind+'/*',true))));
            }
            if(version===optionsRequest&&revision===detailRevision)by('run').disabled=[...holder.querySelectorAll('select')].some(input=>input.disabled);
        };
        if (media) media.onchange = () => rebuild().catch(error=>notice('tool-status',error.message));
        await rebuild();
        if (version !== optionsRequest) return;
        const missing = [...holder.querySelectorAll('select')].some(input=>input.disabled);
        by('run').disabled = missing;
        notice('tool-status',missing?(action==='voice-design'?'No compatible Voice Design model is installed. Set up Qwen3-TTS VoiceDesign or VoxCPM2 in Creative Studio on the PC.':'Install a compatible model in Creative Studio on the PC.'):missingLibraryVoice?'That saved voice is no longer available. Choose another voice.':'');
    } catch (error) {
        if (version === optionsRequest) notice('tool-status',error.message);
    }
}

async function readFile(file) {
    if (file.size > 95_000_000) throw Error('Choose a file smaller than 95 MB.');
    const data = await new Promise((resolve,reject)=>{
        const reader = new FileReader();
        reader.onload = ()=>resolve(reader.result);
        reader.onerror = ()=>reject(Error('The selected file could not be read.'));
        reader.readAsDataURL(file);
    });
    return {name:file.name,data};
}

async function prepareVoice(file,profileId='') {
    const epoch=sessionEpoch,version=optionsRequest,referenceEpoch=voiceReferenceEpoch;
    const valid=()=>connected&&epoch===sessionEpoch&&version===optionsRequest&&referenceEpoch===voiceReferenceEpoch;
    if (!profileId&&(!file||file.size>12_000_000)) throw Error('Choose a reference under 12 MB.');
    if (!voiceTicket) {
        notice('tool-status',profileId?'Preparing saved voice on your PC.':'Uploading reference and transcribing on the PC…');
        const reply = await request('/api/voice-reference',profileId?{profile_id:profileId,authorized:true}:{file:await readFile(file),authorized:true});
        if(!valid())throw Error('The phone session or studio changed. Choose the reference again.');
        voiceTicket = reply.result.ticket;
    }
    while (!referenceReady) {
        const reference = await request('/api/voice-reference?ticket='+encodeURIComponent(voiceTicket));
        if(!valid())throw Error('The phone session or studio changed. Choose the reference again.');
        if (!reference.running && !reference.ready) {
            voiceTicket = '';
            throw Error(reference.message || 'The recording could not be transcribed.');
        }
        referenceReady = reference.ready;
        if (!referenceReady) await new Promise(resolve=>setTimeout(resolve,1250));
    }
    return voiceTicket;
}

function cleanPairingCode(value) {
    const code=String(value||'').trim().replace(/[\s\u00a0\u2007\u202f\u2010\u2011\u2012\u2013\u2014-]/g,'');
    return /^[0-9]{8}$/.test(code)?code:'';
}
function pastePairingCode(value) {
    const code=cleanPairingCode(value);
    if(!code){
        notice('paste-code-status','Paste the eight-digit pairing code shown on your PC.');
        return false;
    }
    const field=by('code');
    field.value=code;
    // Native paste already owns the textbox. Button paste should not open the
    // software keyboard (or change iOS's clipboard target) unexpectedly.
    if(document.activeElement===field){try{field.setSelectionRange(8,8);}catch{}}
    notice('paste-code-status','Code pasted. Tap Connect to continue.');
    notice('login-error','');
    return true;
}
by('code').addEventListener('paste',event=>{
    if(!event.clipboardData)return;
    event.preventDefault();
    pastePairingCode(event.clipboardData.getData('text/plain'));
});
by('code').addEventListener('input',()=>notice('paste-code-status',''));
by('paste-code').onclick=async()=>{
    const field=by('code'),button=by('paste-code');
    if(button.disabled)return;
    button.disabled=true;
    try{
        // Clipboard read must occur directly from the tap, before a focus
        // change opens the numeric keyboard or interrupts Safari's permission UI.
        if(typeof navigator.clipboard?.readText!=='function')throw Error('Clipboard read unavailable');
        pastePairingCode(await navigator.clipboard.readText());
    }catch{
        // Fall back to the same native input. Long-press to paste or type.
        try{field.focus({preventScroll:true});}catch{field.focus();}
        notice('paste-code-status','Touch and hold the code box, then choose Paste. You can also type the code.');
    }finally{button.disabled=false;}
};
let imageEditOptionsVersion=0,phoneMaskedRun=null;
let phoneMaskVersion=0,phoneMaskFile=null,phoneMaskUrl='',phoneMaskHasSelection=false,phoneMaskMode='brush',phoneMaskDrawing=null;
function resetPhoneMask(){
    phoneMaskVersion++;phoneMaskFile=null;phoneMaskHasSelection=false;phoneMaskDrawing=null;
    if(phoneMaskUrl)URL.revokeObjectURL(phoneMaskUrl);
    phoneMaskUrl='';const canvas=by('phone-mask-canvas');canvas.width=canvas.height=1;
    by('phone-mask-image').removeAttribute('src');by('phone-mask-stage').hidden=true;by('phone-mask-ghost').hidden=true;
    by('phone-mask-controls').hidden=true;by('phone-mask-status').textContent='Choose an image first.';
}
function setPhoneMaskMode(mode){
    phoneMaskMode=mode;by('phone-mask-brush').setAttribute('aria-pressed',String(mode==='brush'));
    by('phone-mask-rectangle').setAttribute('aria-pressed',String(mode==='rectangle'));
    by('phone-mask-size-label').hidden=mode!=='brush';
}
function clearPhoneMask(){
    const canvas=by('phone-mask-canvas');canvas.getContext('2d').clearRect(0,0,canvas.width,canvas.height);
    phoneMaskHasSelection=false;phoneMaskDrawing=null;by('phone-mask-ghost').hidden=true;
    by('phone-mask-status').textContent='Brush over an object or drag a rectangle.';
}
function loadPhoneMask(){
    const file=by('phone-image-file').files[0],action=by('phone-image-edit-action').value;
    if(!['edit','remove'].includes(action)||!file)return;
    if(file===phoneMaskFile)return;
    resetPhoneMask();
    if(file.size>12_000_000){by('phone-mask-status').textContent='Choose an image under 12 MB.';return;}
    phoneMaskFile=file;
    const version=phoneMaskVersion,image=by('phone-mask-image'),canvas=by('phone-mask-canvas');
    phoneMaskUrl=URL.createObjectURL(file);by('phone-mask-status').textContent='Opening preview…';
    image.onload=()=>{
        if(version!==phoneMaskVersion)return;
        const w=image.naturalWidth,h=image.naturalHeight;
        if(!w||!h||w*h>4_194_304||Math.max(w,h)>3072){
            by('phone-mask-status').textContent='Selection requires an image up to 4 megapixels and 3072 pixels per side. General AI edit is still available without a selection.';
            return;
        }
        canvas.width=w;canvas.height=h;by('phone-mask-stage').hidden=false;by('phone-mask-controls').hidden=false;
        setPhoneMaskMode('brush');clearPhoneMask();
    };
    image.onerror=()=>{if(version===phoneMaskVersion)by('phone-mask-status').textContent='Could not open the image preview.';};
    image.src=phoneMaskUrl;
}
function phoneMaskPoint(event){
    const c=by('phone-mask-canvas'),r=c.getBoundingClientRect();
    return [Math.max(0,Math.min(c.width,(event.clientX-r.left)*c.width/r.width)),Math.max(0,Math.min(c.height,(event.clientY-r.top)*c.height/r.height))];
}
function phoneMaskBrush(a,b){
    const c=by('phone-mask-canvas'),ctx=c.getContext('2d'),size=Math.max(2,Math.min(c.width,c.height)*Number(by('phone-mask-size').value)/100);
    ctx.globalAlpha=1;ctx.strokeStyle=ctx.fillStyle='#ff32e5';ctx.lineWidth=size;ctx.lineCap='round';ctx.lineJoin='round';
    ctx.beginPath();ctx.moveTo(...a);ctx.lineTo(...b);ctx.stroke();ctx.beginPath();ctx.arc(...b,size/2,0,Math.PI*2);ctx.fill();
    phoneMaskHasSelection=true;
}
function phoneMaskGhost(a,b){
    const c=by('phone-mask-canvas'),g=by('phone-mask-ghost');
    g.style.left=(Math.min(a[0],b[0])*100/c.width)+'%';g.style.top=(Math.min(a[1],b[1])*100/c.height)+'%';
    g.style.width=(Math.abs(a[0]-b[0])*100/c.width)+'%';g.style.height=(Math.abs(a[1]-b[1])*100/c.height)+'%';g.hidden=false;
}
const phoneMaskCanvas=by('phone-mask-canvas');
phoneMaskCanvas.onpointerdown=event=>{
    if(event.button!==0||phoneMaskDrawing||by('phone-mask-stage').hidden)return;
    const point=phoneMaskPoint(event);phoneMaskDrawing={pointer:event.pointerId,start:point,last:point,mode:phoneMaskMode};
    phoneMaskCanvas.setPointerCapture(event.pointerId);event.preventDefault();
    if(phoneMaskMode==='brush')phoneMaskBrush(point,point);else phoneMaskGhost(point,point);
};
phoneMaskCanvas.onpointermove=event=>{
    const draw=phoneMaskDrawing;if(!draw||draw.pointer!==event.pointerId)return;
    const point=phoneMaskPoint(event);if(draw.mode==='brush')phoneMaskBrush(draw.last,point);else phoneMaskGhost(draw.start,point);draw.last=point;
};
function finishPhoneMask(event,canceled=false){
    const draw=phoneMaskDrawing;if(!draw||draw.pointer!==event.pointerId)return;
    if(!canceled&&draw.mode==='rectangle'){
        const point=phoneMaskPoint(event),a=draw.start,w=Math.abs(a[0]-point[0]),h=Math.abs(a[1]-point[1]);
        if(w>=1&&h>=1){const ctx=phoneMaskCanvas.getContext('2d');ctx.fillStyle='#ff32e5';ctx.fillRect(Math.min(a[0],point[0]),Math.min(a[1],point[1]),w,h);phoneMaskHasSelection=true;}
    }
    phoneMaskDrawing=null;by('phone-mask-ghost').hidden=true;
    if(phoneMaskHasSelection)by('phone-mask-status').textContent='Selected region ready. Your original is preserved.';
}
phoneMaskCanvas.onpointerup=event=>finishPhoneMask(event);
phoneMaskCanvas.onpointercancel=event=>finishPhoneMask(event,true);
phoneMaskCanvas.onlostpointercapture=event=>finishPhoneMask(event,true);
by('phone-mask-brush').onclick=()=>setPhoneMaskMode('brush');
by('phone-mask-rectangle').onclick=()=>setPhoneMaskMode('rectangle');
by('phone-mask-clear').onclick=clearPhoneMask;
by('phone-image-file').addEventListener('change',()=>{resetPhoneMask();loadPhoneMask();});
async function phoneMaskData(file,action){
    if(phoneMaskDrawing)throw Error('Finish drawing the selection first.');
    if(phoneMaskFile!==file||!phoneMaskHasSelection){
        if(action==='remove')throw Error('Brush or drag a rectangle over the object first.');
        return '';
    }
    const data=phoneMaskCanvas.toDataURL('image/png');
    if(!data.startsWith('data:image/png;base64,')||data.length>2_000_022)throw Error('Selection is too large. Try a simpler selection or a smaller source image.');
    return data;
}
async function imageEditOptions(){
    const select=by('phone-image-edit-action'),canAI=phoneCaps?.image_edit?.includes('edit');
    select.querySelector('[value=edit]').disabled=!canAI;select.querySelector('[value=edit]').hidden=!canAI;
    if(!canAI&&select.value==='edit')select.value='resize';
    const canRemove=phoneCaps?.image_edit?.includes('remove')===true,removeOption=select.querySelector('[value=remove]');
    removeOption.disabled=!canRemove;removeOption.hidden=!canRemove;
    if(!canRemove&&select.value==='remove')select.value='resize';
    const canCPU=phoneCaps?.image_edit?.includes('background-cpu')===true,cpuOption=select.querySelector('[value=background-cpu]');
    cpuOption.hidden=!canCPU;cpuOption.disabled=!canCPU;
    if(!canCPU&&select.value==='background-cpu')select.value='resize';
    const canBackground=phoneCaps?.image_edit?.includes('background')===true,backgroundOption=select.querySelector('[value=background]');
    backgroundOption.disabled=!canBackground;backgroundOption.hidden=!canBackground;
    if(!canBackground&&select.value==='background')select.value='resize';
    const ai=(select.value==='edit'&&canAI)||(select.value==='remove'&&canRemove),cpu=select.value==='background-cpu'&&canCPU,background=select.value==='background'&&canBackground;
    by('phone-image-selection').hidden=!ai||!canRemove;
    by('phone-image-prompt-label').hidden=select.value==='remove';
    if(ai&&canRemove)loadPhoneMask();
    by('phone-background-note').hidden=!cpu&&!background;
    if(cpu||background)by('phone-background-note').textContent=background?'AI background removal uses the installed BiRefNet model on your PC; the original is preserved.':'CPU background removal works best on plain backgrounds. The original is preserved.';
    const editToken=++imageEditOptionsVersion,epoch=sessionEpoch;
    by('phone-image-ai').hidden=!ai;by('phone-image-dimensions').hidden=ai||cpu||background;
    by('phone-image-width').disabled=ai||cpu||background;by('phone-image-height').disabled=ai||cpu||background;
    by('phone-image-prompt').required=ai&&select.value==='edit';by('phone-image-model').required=ai;
    by('phone-image-model').disabled=!ai;
    if(ai){
        by('phone-image-submit').disabled=true;
        try{
            const options=await request('/api/options?action=image-edit');
            if(editToken!==imageEditOptionsVersion||epoch!==sessionEpoch||!['edit','remove'].includes(select.value))return;
            const picker=by('phone-image-model'),rows=Array.isArray(options.image)?options.image:[],prior=picker.value;
            picker.replaceChildren(...rows.map(row=>new Option(row.name,row.id)));
            const preferred=applyPhoneModelPreference(picker,'image-edit','image',rows);
            if(preferred===''&&rows.some(row=>row.id===prior))picker.value=prior;
            picker.disabled=!rows.length;by('phone-image-submit').disabled=!rows.length;
            putStudioModelPicker(picker,'Image editing model','image-edit','image',rows);
        }catch(error){if(editToken===imageEditOptionsVersion&&epoch===sessionEpoch)notice('phone-image-edit-status',error.message);}
    }else by('phone-image-submit').disabled=false;
    // Installed-only 4x workflow. Keep independent of the other edit actions.
    let upscaleOption=select.querySelector('[value=upscale]');
    if(!upscaleOption){upscaleOption=new Option('Upscale 4× (Real-ESRGAN)','upscale');select.append(upscaleOption);}
    const canUpscale=phoneCaps?.image_edit?.includes('upscale')===true;
    upscaleOption.disabled=!canUpscale;
    upscaleOption.textContent=canUpscale?'Upscale 4x (Real-ESRGAN)':'Upscale 4x (PC setup required)';
    // Don't hide an unavailable desktop feature: provide the next safe step without offering a broken action.
    upscaleOption.hidden=false;
    if(!canUpscale&&select.value==='upscale'){select.value='resize';return imageEditOptions();}
    let upscaleNote=by('phone-upscale-note');
    if(!upscaleNote){upscaleNote=element('p','Uses the installed Real-ESRGAN model on your PC. Four times the width and height; source up to 1 megapixel (2048 px per side), output PNG without transparency.','note');upscaleNote.id='phone-upscale-note';by('phone-image-dimensions').before(upscaleNote);}
    const upscaling=select.value==='upscale'&&canUpscale;
    upscaleNote.hidden=canUpscale&&!upscaling;
    upscaleNote.textContent=canUpscale?'Uses the installed Real-ESRGAN model on your PC. Four times the width and height; source up to 1 megapixel (2048 px per side), output PNG without transparency.':'4x upscaling requires Real-ESRGAN x4 on your PC (67.0 MB model; ComfyUI setup may also be required). Install it from PC Manage Models, then reconnect.';
    let setupLink=by('phone-upscale-setup');
    if(!setupLink){
        setupLink=element('button','View model details');setupLink.id='phone-upscale-setup';setupLink.type='button';
        setupLink.onclick=()=>{by('phone-catalog-search').value='Real-ESRGAN x4';by('phone-catalog-filter').value='';showView('models');};
        upscaleNote.after(setupLink);
    }
    setupLink.hidden=canUpscale||phoneCaps?.manage_catalog!==true;
    if(upscaling){
        by('phone-image-ai').hidden=true;by('phone-image-dimensions').hidden=true;
        by('phone-image-width').disabled=true;by('phone-image-height').disabled=true;
        by('phone-image-prompt').required=false;by('phone-image-model').required=false;by('phone-image-model').disabled=true;
        by('phone-image-submit').disabled=Boolean(latestPhoneState?.workflows?.running);
    }
    if(latestPhoneState)paintResponsiveOutputs(latestPhoneState);
}
by('phone-image-edit-action').onchange=()=>void imageEditOptions();
by('phone-image-model').addEventListener('change',()=>storePhoneModelPref('image-edit','image',by('phone-image-model').value));
bindGeneratedPhoneImages(by('phone-image-file'),12_000_000);
by('phone-image-edit-form').onsubmit=async event=>{
    event.preventDefault();
    const photo=by('phone-image-file').files[0], action=by('phone-image-edit-action').value,submit=by('phone-image-submit');
    if(!photo||submit.disabled)return;
    if(photo.size>12_000_000){notice('phone-image-edit-status','Choose an image under 12 MB.');return;}
    submit.disabled=true;notePhoneWork();notice('phone-image-edit-status','Sending the image to your PC.');
    try{
        const data={action,file:await readFile(photo)};
        if(action==='resize'){data.width=Number(by('phone-image-width').value);data.height=Number(by('phone-image-height').value);if(data.width*data.height>16_000_000)throw Error('Keep the output under 16 megapixels.');}
        else if(action==='edit'||action==='remove'){
            data.model=by('phone-image-model').value;data.prompt=action==='edit'?by('phone-image-prompt').value.trim():'';
            if(phoneCaps?.image_edit?.includes('remove')){
                const mask=await phoneMaskData(photo,action);if(mask)data.mask=mask;
            }
        }
        const epoch=sessionEpoch,nav=phoneChatNavigationEpoch;
        const reply=await request('/api/image-edit',data);
        if(epoch!==sessionEpoch||nav!==phoneChatNavigationEpoch)return;
        if(data.mask&&reply.result==='Added to Tasks.')phoneMaskedRun={epoch,nav};
        notice('phone-image-edit-status',typeof reply.result==='string'?reply.result:'Sent to your PC.');
        void refresh();planPhonePoll(600);
    }catch(error){notice('phone-image-edit-status',error.message);}
    finally{submit.disabled=Boolean(phoneMaskedRun);}
};
by('phone-audio-edit-form').onsubmit=async event=>{
    event.preventDefault();
    const file=by('phone-audio-edit-file').files[0],submit=by('phone-audio-edit-submit'),epoch=sessionEpoch;
    if(!file||submit.disabled)return;
    const start=Number(by('phone-audio-edit-start').value),end=Number(by('phone-audio-edit-end').value),format=by('phone-audio-edit-format').value;
    if(file.size>12_000_000||!file.name.toLowerCase().endsWith('.wav')){notice('phone-audio-edit-status','Choose a PCM WAV file under 12 MB.');return;}
    if(!(end>start&&start>=0&&end<=300)){notice('phone-audio-edit-status','Choose an end time after the start, up to 300 seconds.');return;}
    submit.disabled=true;by('phone-audio-edit-result').replaceChildren();notice('phone-audio-edit-status','Running: uploading and trimming audio on your PC.');
    try{
        const payload=await readFile(file);
        if(epoch!==sessionEpoch)return;
        const reply=await request('/api/phone-audio-edit',{file:payload,start,end,format});
        if(epoch!==sessionEpoch)return;
        const result=reply.result;
        if(!result?.artifact||result.artifact.kind!=='Audio')throw Error('No edited audio was returned.');
        notice('phone-audio-edit-status','Finished: '+result.duration+' seconds ('+result.format.toUpperCase()+'). Original unchanged.');
        by('phone-audio-edit-result').replaceChildren(preview(result.artifact));
    }catch(error){if(epoch===sessionEpoch)notice('phone-audio-edit-status',error.message);}
    finally{if(epoch===sessionEpoch)submit.disabled=false;}
};
function currentPhoneDraft(){return {text:by('message').value,files:[...phoneDraftFiles]};}
function phoneDraftId(id){return id||'new-unsaved';}
function canSavePhoneDraft(id,draft){
    if(!draft.text.trim()&&!draft.files.length)return true;
    const key=phoneDraftId(id);const other=[...phoneUnsavedDrafts].filter(([name])=>name!==key);
    return other.length<12&&other.reduce((sum,[,v])=>sum+v.files.reduce((n,f)=>n+f.size,0),0)+draft.files.reduce((n,f)=>n+f.size,0)<=96_000_000;
}
function savePhoneDraft(id,draft){
    const key=phoneDraftId(id);
    if(draft.text.trim()||draft.files.length)phoneUnsavedDrafts.set(key,draft);else phoneUnsavedDrafts.delete(key);
}
function restorePhoneDraft(id){
    const key=phoneDraftId(id),draft=phoneUnsavedDrafts.get(key)||{text:'',files:[]};
    phoneUnsavedDrafts.delete(key);
    by('message').value=draft.text;phoneDraftFiles=[...draft.files];draftNotice.hidden=true;
    renderPhoneDrafts();setAttachMenu(false);
}
function paintOpenedPhoneChat(state){
    previousMessages='';previousWorkflow='';bindPhoneQueueScope(state,false);phoneActiveChat=state.active_chat??null;applyPhoneConversationChoice(state);
    updateTaskCount(state.active_task_count);paintDownloads(state);
    paintMessages(state.partial?[...state.messages,{role:'assistant',content:state.partial,partial:true}]:state.messages);
    paintImageProgress(state.image_progress);paintChatWork(state);syncTaskFlyoutControls(state);
    phoneForegroundWork=Boolean(state.running||state.workflows?.running);
    by('stop').hidden=!state.running;
    notice('chat-status',state.running?state.status:'');
    const pane=by('messages');pane.scrollTop=pane.scrollHeight;
}
async function openPhoneConversation(ident,status){
    if(!connected||awaiting||phoneChatNavigationBusy||phoneModelSavePending||phoneMessageQueue?.inFlight){status.hidden=false;status.textContent='Wait for the current phone request.';return;}
    if(ident===null&&phoneActiveChat===null&&phoneMessageQueue?.list(phoneQueueScope).length){status.hidden=false;status.textContent='Send or delete queued messages in this unsaved chat before creating another.';return;}
    if(ident!==null&&ident===phoneActiveChat){phoneRoute('chat');return;}
    const previous=phoneActiveChat,draft=currentPhoneDraft();
    if(!canSavePhoneDraft(previous,draft)){status.hidden=false;status.textContent='Too many unsent drafts. Send or remove a draft before switching.';return;}
    const nav=++phoneChatNavigationEpoch,epoch=sessionEpoch;releasePhoneExport();phoneChatNavigationBusy=true;
    by('send').disabled=true;by('new-chat').disabled=true;by('message').readOnly=true;status.hidden=false;status.textContent='Opening chat…';
    try{
        const response=await request(ident===null?'/api/phone-chat-new':'/api/phone-chat-open',ident===null?{}:{id:ident});
        if(!connected||epoch!==sessionEpoch||nav!==phoneChatNavigationEpoch)return;
        if(response.opened!==ident||!response.state||response.state.active_chat!==ident||!Array.isArray(response.state.messages))throw Error('The PC did not confirm the selected chat. Try again.');
        phoneQueueOptimisticBusy=false;savePhoneDraft(previous,draft);restorePhoneDraft(ident);phoneRoute('chat');paintOpenedPhoneChat(response.state);
        status.textContent='';
    }catch(error){if(epoch===sessionEpoch&&nav===phoneChatNavigationEpoch)status.textContent=error.message;}
    finally{
        if(epoch===sessionEpoch&&nav===phoneChatNavigationEpoch){
            phoneChatNavigationBusy=false;by('message').readOnly=false;syncPhoneQueueSend();renderPhoneMessageQueue();schedulePhoneQueuePump();
            by('new-chat').disabled=Boolean(latestPhoneState?.running||awaiting);planPhonePoll(800);
        }
    }
}
let drawerHistoryVersion=0;
let drawerCollapseTimer=0;
function togglePhoneDrawerWorkspaces(open,immediate=false){
    const n=by('phone-drawer-workspaces'),button=by('phone-drawer-toggle');clearTimeout(drawerCollapseTimer);
    button.setAttribute('aria-expanded',String(open));n.inert=!open;button.querySelector('span').textContent=open?'⌃':'⌄';
    n.classList.remove('phone-workspaces-closing');
    if(open){n.hidden=false;return;}
    if(n.hidden||immediate||matchMedia('(prefers-reduced-motion: reduce)').matches){n.hidden=true;return;}
    n.classList.add('phone-workspaces-closing');drawerCollapseTimer=setTimeout(()=>{n.hidden=true;n.classList.remove('phone-workspaces-closing');},190);
}
let phoneHistoryRows=[],phoneHistoryActive=null;
function paintPhoneDrawerHistory(){
    const search=by('phone-history-search'),query=search.value.trim().toLowerCase(),status=by('phone-drawer-history-status'),list=by('phone-drawer-history-list');
    by('phone-history-clear').hidden=!search.value;
    const matches=phoneHistoryRows.filter(row=>row.title.toLowerCase().includes(query));
    status.textContent=matches.length?'':phoneHistoryRows.length?'No matching saved chats.':'No chats yet.';
    list.replaceChildren(...matches.map(row=>{
        const line=element('div',null,'phone-drawer-chat-row');
        const title=row.title.slice(0,100)||'Untitled chat';
        const button=element('button',title,'phone-drawer-chat');button.type='button';button.dataset.chatId=row.id;button.setAttribute('aria-current',row.id===phoneHistoryActive?'page':'false');button.title=row.title;button.onclick=()=>openPhoneConversation(row.id,status);
        if(row.pinned){button.classList.add('phone-history-pinned');button.setAttribute('aria-label','Pinned: '+title);}
        const options=element('button','⋯','phone-drawer-chat-options');options.type='button';options.setAttribute('aria-label','Options for '+title);options.dataset.optionsChatId=row.id;
        options.title='Rename, pin or delete';options.onclick=()=>openPhoneHistoryOptions(row,status);
        line.append(button,options);return line;
    }));
}
function openPhoneHistoryOptions(row,status){
    const title=row.title.slice(0,100)||'Untitled chat';
    const dialog=element('dialog',null,'phone-chat-history-options');dialog.id='phone-chat-history-options';dialog.setAttribute('aria-label','Chat options');
    const name=element('h3',title);dialog.append(name);
    function action(label,callback){
        const btn=element('button',label);btn.type='button';btn.onclick=()=>{dialog.close();callback();};dialog.append(btn);return btn;
    }
    action('Rename',()=>{const value=window.prompt('Rename chat',row.title);if(value===null)return;const clean=value.trim().replace(/\s+/g,' ');if(!clean||clean.length>80){status.textContent='Enter a chat title of 1 to 80 characters.';return;}void organizePhoneConversation(row,{title:clean},status);});
    action(row.pinned?'Unpin':'Pin',()=>void organizePhoneConversation(row,{pinned:!row.pinned},status));
    const remove=action('Delete',()=>void deletePhoneConversation(row,status));remove.className='phone-history-danger';remove.dataset.deleteChatId=row.id;
    remove.disabled=row.deletable===false||row.id===phoneActiveChat||row.id===phoneHistoryActive;remove.title=remove.disabled?'Switch chats on the phone and PC before deleting.':'Delete this chat from both devices';
    if(remove.disabled)dialog.append(element('small','Switch away from this chat on the phone and PC before deleting it.'));
    action('Cancel',()=>{});dialog.addEventListener('close',()=>dialog.remove(),{once:true});
    dialog.addEventListener('click',event=>{if(event.target===dialog)dialog.close();});
    document.body.append(dialog);dialog.showModal();
}
async function organizePhoneConversation(row,change,status){
    if(!connected||awaiting||phoneChatNavigationBusy||phoneModelSavePending||phoneMessageQueue?.inFlight||latestPhoneState?.running){status.textContent='Wait for the current phone request.';return;}
    const epoch=sessionEpoch,nav=++phoneChatNavigationEpoch;releasePhoneExport();drawerHistoryVersion++;phoneChatNavigationBusy=true;
    by('send').disabled=true;by('new-chat').disabled=true;by('message').readOnly=true;
    status.textContent='Updating chat.';
    try{
        const response=await request('/api/phone-chat-organize',{id:row.id,...change});
        if(!connected||epoch!==sessionEpoch||nav!==phoneChatNavigationEpoch)return;
        if(response.updated!==row.id||!Array.isArray(response.chats)||!response.chats.some(item=>item.id===row.id))throw Error('The PC did not confirm the chat change. Refresh chat history.');
        phoneHistoryRows=response.chats.filter(item=>item&&typeof item.id==='string'&&typeof item.title==='string').slice(0,250);
        phoneHistoryActive=response.active??null;paintPhoneDrawerHistory();status.textContent='Chat updated on both devices.';
    }catch(error){if(epoch===sessionEpoch&&nav===phoneChatNavigationEpoch)status.textContent=error.message;}
    finally{
        if(epoch===sessionEpoch&&nav===phoneChatNavigationEpoch){
            phoneChatNavigationBusy=false;by('message').readOnly=false;syncPhoneQueueSend();renderPhoneMessageQueue();schedulePhoneQueuePump();
            by('new-chat').disabled=Boolean(latestPhoneState?.running||awaiting);planPhonePoll(800);
        }
    }
}
async function deletePhoneConversation(row,status){
    if(!connected||awaiting||phoneChatNavigationBusy||phoneModelSavePending||phoneMessageQueue?.inFlight||latestPhoneState?.running||latestPhoneState?.workflows?.running){status.textContent='Wait for the current phone request or task.';return;}
    if(row.deletable===false||row.id===phoneActiveChat||row.id===phoneHistoryActive){status.textContent='Switch away from this chat on the phone and PC before deleting it.';return;}
    const localDraft=phoneUnsavedDrafts.has(row.id),queued=Boolean(phoneMessageQueue?.list(row.id).length);
    const warning=localDraft||queued?' Unsent drafts and queued messages for this chat will also be removed.':'';
    if(!window.confirm('Permanently delete "'+(row.title.slice(0,100)||'Untitled chat')+'"? This removes the chat from the phone and PC. Generated files are kept.'+warning))return;
    const epoch=sessionEpoch,nav=++phoneChatNavigationEpoch;releasePhoneExport();drawerHistoryVersion++;phoneChatNavigationBusy=true;
    by('send').disabled=true;by('new-chat').disabled=true;by('message').readOnly=true;
    status.textContent='Deleting chat.';
    try{
        const response=await request('/api/phone-chat-delete',{id:row.id,confirmed:true});
        if(!connected||epoch!==sessionEpoch||nav!==phoneChatNavigationEpoch)return;
        if(response.deleted!==row.id||!Array.isArray(response.chats)||response.chats.some(item=>item.id===row.id))throw Error('The PC did not confirm deletion. Refresh chat history.');
        // Remove only this confirmed conversation's local unsent work.
        phoneUnsavedDrafts.delete(row.id);
        for(const item of phoneMessageQueue?.list(row.id)||[])phoneMessageQueue.remove(row.id,item.id);
        phoneHistoryRows=response.chats.filter(item=>item&&typeof item.id==='string'&&typeof item.title==='string').slice(0,250);
        phoneHistoryActive=response.active??null;paintPhoneDrawerHistory();
        status.textContent='Chat deleted from both devices.';
    }catch(error){if(epoch===sessionEpoch&&nav===phoneChatNavigationEpoch)status.textContent=error.message;}
    finally{
        if(epoch===sessionEpoch&&nav===phoneChatNavigationEpoch){
            phoneChatNavigationBusy=false;by('message').readOnly=false;syncPhoneQueueSend();renderPhoneMessageQueue();schedulePhoneQueuePump();
            by('new-chat').disabled=Boolean(latestPhoneState?.running||awaiting);planPhonePoll(800);
        }
    }
}
async function loadPhoneDrawerHistory(){
    const version=++drawerHistoryVersion,epoch=sessionEpoch;const list=by('phone-drawer-history-list'),status=by('phone-drawer-history-status');
    phoneHistoryRows=[];phoneHistoryActive=null;list.replaceChildren();status.textContent='Loading chats.';
    try{const data=await request('/api/phone-chats');if(version!==drawerHistoryVersion||epoch!==sessionEpoch||!by('phone-drawer').open)return;
        phoneHistoryRows=Array.isArray(data?.chats)?data.chats.filter(row=>row&&typeof row.id==='string'&&typeof row.title==='string').slice(0,250):[];
        phoneHistoryActive=data.active;paintPhoneDrawerHistory();
    }catch(error){if(version===drawerHistoryVersion&&epoch===sessionEpoch)status.textContent='Chat history is unavailable. '+error.message;}
}
by('phone-history-search').oninput=paintPhoneDrawerHistory;
by('phone-history-clear').onclick=()=>{by('phone-history-search').value='';paintPhoneDrawerHistory();by('phone-history-search').focus();};
by('phone-drawer-toggle').onclick=()=>togglePhoneDrawerWorkspaces(by('phone-drawer-toggle').getAttribute('aria-expanded')!=='true');
by('phone-drawer-settings').onclick=()=>phoneRoute('session');
by('phone-drawer-new-chat').onclick=()=>void openPhoneConversation(null,by('phone-drawer-history-status'));
const drawer=by('phone-drawer'),drawerOpen=by('open-phone-drawer');
drawerOpen.onclick=()=>{if(!drawer.open){togglePhoneDrawerWorkspaces(false,true);by('phone-history-search').value='';by('phone-history-clear').hidden=true;drawer.showModal();drawerOpen.setAttribute('aria-expanded','true');void loadPhoneDrawerHistory();}};
let drawerDismissTimer=0;
function dismissPhoneDrawer(){
    if(!drawer.open||drawerDismissTimer)return;
    if(matchMedia('(prefers-reduced-motion: reduce)').matches){drawer.close();return;}
    drawer.classList.add('phone-drawer-dismissing');
    drawerDismissTimer=setTimeout(()=>{
        drawerDismissTimer=0;
        if(drawer.open)drawer.close();
    },190);
}
by('close-phone-drawer').onclick=dismissPhoneDrawer;
drawer.addEventListener('cancel',event=>{event.preventDefault();dismissPhoneDrawer();});
drawer.addEventListener('close',()=>{
    clearTimeout(drawerDismissTimer);drawerDismissTimer=0;drawer.classList.remove('phone-drawer-dismissing');
});
// The header opens the same real task monitor as a compact anchored dialog.
// The existing full task workspace stays reachable through the drawer.
const taskFlyout=element('dialog',null,'phone-tasks-flyout');taskFlyout.id='phone-tasks-flyout';taskFlyout.setAttribute('aria-label','Active and recent tasks');document.body.append(taskFlyout);
const taskPanel=by('job-monitor'),taskAnchor=document.createComment('full-task-workspace');taskPanel.before(taskAnchor);
const taskControls=element('div',null,'phone-task-flyout-controls');taskControls.id='phone-task-flyout-controls';
const taskStop=element('button','Stop current phone task');taskStop.type='button';taskStop.id='phone-task-flyout-stop';taskStop.hidden=true;
const workflowStop=element('button','Stop phone workflow');workflowStop.type='button';workflowStop.id='phone-task-flyout-workflow-stop';workflowStop.hidden=true;
const allTasks=element('button','Open full Tasks');allTasks.type='button';allTasks.id='phone-task-flyout-all';allTasks.hidden=true;
const taskClear=element('button','Clear finished phone tasks');taskClear.id='phone-task-clear-finished';taskClear.type='button';taskClear.disabled=true;
const taskStopStatus=element('p',null,'phone-task-eta');taskStopStatus.id='phone-task-flyout-status';taskStopStatus.setAttribute('role','status');taskControls.append(taskStop,workflowStop,taskClear,allTasks,taskStopStatus);taskPanel.insertBefore(taskControls,by('tasks-list'));
function taskFlyoutOpen(){return by('phone-tasks-flyout')?.open===true;}
function syncTaskFlyoutControls(state=latestPhoneState){
    const stop=by('phone-task-flyout-stop'),flow=by('phone-task-flyout-workflow-stop');if(!stop||!flow)return;
    stop.hidden=!state?.running;stop.disabled=!!state?.cancel_pending;stop.textContent=state?.cancel_pending?'Stopping…':'Stop current phone task';
    flow.hidden=!state?.workflows?.running;
}
async function stopPhoneFromTasks(target){
    const button=target==='workflow'?workflowStop:taskStop;if(button.disabled)return;
    button.disabled=true;taskStopStatus.textContent='Requesting cancellation…';
    try{const reply=await request('/api/cancel',{target});taskStopStatus.textContent=typeof reply.result==='string'?reply.result:'Cancellation requested.';}
    catch(error){taskStopStatus.textContent=error.message;button.disabled=false;}
    finally{void refresh();planPhonePoll(350);}
}
taskClear.onclick=async()=>{if(taskClear.disabled)return;taskClear.disabled=true;try{const reply=await request('/api/phone-tasks-clear',{});taskStopStatus.textContent='Cleared '+Number(reply.result||0)+' finished phone tasks from this view. Desktop tasks are unchanged.';}catch(error){taskStopStatus.textContent=error.message;}finally{void refreshTasks();planPhonePoll(800);}};
taskStop.onclick=()=>void stopPhoneFromTasks('chat');workflowStop.onclick=()=>void stopPhoneFromTasks('workflow');
function closeTaskFlyout(){
    if(taskPanel.parentNode===taskFlyout){taskAnchor.after(taskPanel);taskPanel.hidden=activeView!=='tasks';}
    if(taskFlyout.open)taskFlyout.close();allTasks.hidden=true;
    by('open-phone-tasks').setAttribute('aria-expanded','false');by('open-phone-tasks').setAttribute('aria-pressed',String(activeView==='tasks'));
}
allTasks.onclick=()=>{const route=visibleRoute||'chat';closeTaskFlyout();taskReturnRoute=route;phoneRoute('tasks');};
function placeTaskFlyout(){const b=by('open-phone-tasks').getBoundingClientRect();taskFlyout.style.setProperty('--tasks-top',Math.round(b.bottom+7)+'px');taskFlyout.style.setProperty('--tasks-right',Math.max(8,Math.round(window.innerWidth-b.right))+'px');}

taskFlyout.addEventListener('close',closeTaskFlyout);window.addEventListener('resize',()=>{if(taskFlyoutOpen())placeTaskFlyout();});
by('open-phone-tasks').setAttribute('aria-haspopup','dialog');by('open-phone-tasks').setAttribute('aria-controls','phone-tasks-flyout');by('open-phone-tasks').setAttribute('aria-expanded','false');
by('open-phone-tasks').onclick=()=>{
    if(taskFlyoutOpen()){closeTaskFlyout();return;}
    if(activeView==='tasks'){phoneRoute(taskReturnRoute);return;}
    placeTaskFlyout();taskFlyout.append(taskPanel);taskPanel.hidden=false;allTasks.hidden=false;taskStopStatus.textContent='';taskFlyout.showModal();
    by('open-phone-tasks').setAttribute('aria-expanded','true');by('open-phone-tasks').setAttribute('aria-pressed','true');
    syncTaskFlyoutControls();void refreshTasks();void refresh();planPhonePoll();
};
drawer.addEventListener('close',()=>{drawerHistoryVersion++;drawerOpen.setAttribute('aria-expanded','false');});

by('login').onsubmit = async event => {
    event.preventDefault();
    if(typeof stopDeviceRequest==='function')stopDeviceRequest();
    notice('login-error','');notice('paste-code-status','');
    const field=by('code'),code=cleanPairingCode(field.value);
    if(!code){notice('login-error','Enter the eight-digit pairing code shown on your PC.');field.focus();return;}
    field.value=code;
    const submit=event.currentTarget.querySelector('button.primary');submit.disabled=true;
    try {
        const pairing=await request('/api/pair',{code,remember:rememberAvailable&&by('remember-phone').checked});
        remembered=pairing.remembered===true;showDeviceStatus();
        by('code').value = '';
        await connect();
    } catch (error) { notice('login-error',error.message); }
    finally { submit.disabled=false; }
};
by('forget-phone').onclick=async()=>{
    if(forgetting)return;
    forgetting=true;by('forget-phone').disabled=true;
    try{
        await request('/api/forget',{});
        forgetPhonePrefs();showLogin();notice('login-error','This phone was disconnected. Pair again from your PC to reconnect.');
    }catch(error){if(connected)notice('phone-session-status',error.message);}
    finally{forgetting=false;by('forget-phone').disabled=false;}
};
by('close-tasks').onclick=()=>{if(taskFlyoutOpen()){closeTaskFlyout();by('open-phone-tasks').focus();return;}const target=taskReturnRoute;taskReturnRoute='chat';phoneRoute(target);by('open-phone-tasks').focus();};

by('close-tools').onclick = () => toggleTools(false);
by('action').onchange = () => {bindPhoneStudioPrompt(by('action').value);void loadOptions();};
let listedPhoneModels='';
const phoneEffortLabels=['Low','Medium','High','Extra high','Ultra'],phoneBudgetLabels=['Short','Standard','Detailed','Extended','Maximum'],phoneBudgetLimits=[1536,3072,6144,8192,10240];
// Desktop and phone now use the same native request values. Preserve prior 1-4 budgets;
// a legacy default of 0 becomes Low, not an invented Ultra setting.
const savedPhoneEffort=Number(sessionStorage.getItem('studio-phone-effort-v2')??sessionStorage.getItem('studio-phone-effort'));
let phoneEffort=Number.isInteger(savedPhoneEffort)&&savedPhoneEffort>=1&&savedPhoneEffort<=5?savedPhoneEffort:1;
function phoneEffortControl(id){
    if(phoneCaps?.chat_effort!==true||!id)return {kind:'none',levels:[]};
    if(id==='llm')return {kind:'auto',levels:phoneEffortLabels.map((label,i)=>({value:i+1,label}))};
    const row=phoneChatRows.find(item=>item.id===id)||phoneChatQuantVariants().find(item=>item.id===id);
    const native=row?.reasoning_supported===true&&Array.isArray(row.thinking_levels)?row.thinking_levels.filter(level=>Number.isInteger(level?.value)&&level.value>=1&&level.value<=5&&typeof level.label==='string'&&(!phoneMuseId(id)||level.value<=4)).sort((a,b)=>a.value-b.value):[];
    const unique=[...new Map(native.map(level=>[level.value,level])).values()];
    if(unique.length>=2)return {kind:'native',levels:unique};
    if(row?.response_effort_supported===true||row?.response_effort_supported!==false&&(id==='studio:assistant'||id.startsWith('ollama:')))return {kind:'budget',levels:phoneBudgetLabels.map((label,i)=>({value:i+1,label,limit:Number.isInteger(row?.response_budgets?.[i])&&row.response_budgets[i]>0?row.response_budgets[i]:phoneBudgetLimits[i]}))};
    return {kind:'none',levels:[]};
}
function phoneSupportsEffort(id){return phoneEffortControl(id).levels.length>0;}
function phoneEffortRequest(id){
    const levels=phoneEffortControl(id).levels;
    return levels.find(row=>row.value===phoneEffort)?.value||levels.findLast(row=>row.value<=phoneEffort)?.value||levels[0]?.value||0;
}
function syncPhoneEffort(selected){
    const control=phoneEffortControl(selected),capable=control.levels.length>0;
    const variant=phoneActiveQuant(),muse=phoneMuseId(selected),inspecting=phoneQuantFocus&&!muse;
    by('phone-model-effort-row').hidden=!capable||inspecting;
    const slider=by('phone-model-effort'),request=phoneEffortRequest(selected);
    const position=control.levels.findIndex(row=>row.value===request),level=control.levels[position]?.label||'';
    const track=by('phone-effort-track'),ticks=track.querySelector('.phone-effort-ticks');
    slider.max=String(Math.max(1,control.levels.length));slider.value=String(Math.max(0,position)+1);
    const label=control.kind==='native'?'Thinking depth':control.kind==='budget'?'Response budget':'General effort';
    slider.setAttribute('aria-label',label);by('phone-model-effort-row').querySelector('label>span').textContent=label;
    if(ticks.children.length!==control.levels.length)ticks.replaceChildren(...control.levels.map(()=>element('i')));
    const ratio=Math.max(0,position)/Math.max(1,control.levels.length-1);
    slider.setAttribute('aria-valuetext',level);by('phone-model-effort-value').textContent=level;
    track.style.setProperty('--filled',ratio*100+'%');
    track.style.setProperty('--thumb-offset',(0.5-ratio)*28+'px');
    track.classList.toggle('effort-minimum',position<=0);
    track.classList.toggle('effort-ultra',control.kind!=='budget'&&request===5);
    by('phone-model-effort-hint').textContent=control.kind==='budget'
        ? 'Up to '+(control.levels[position]?.limit||phoneBudgetLimits[0]).toLocaleString()+' output tokens (not a promised length). Native thinking-strength control is unverified.'
        : control.kind==='native'?'These are the local engine’s verified thinking levels. Quantization is independent.':'Auto effort guides model routing and response budget when available.';
    const modelName=muse?phoneMuseName+' '+(variant?.quantization||selected.split(':').at(-1)):by('chat-model').selectedOptions[0]?.textContent||'Auto';
    by('phone-model-trigger-label').textContent=capable?modelName+' · '+level:modelName;
    by('phone-model-trigger').title=capable?modelName+' · '+level:modelName;
    const reset=by('phone-model-reset');
    reset.textContent=capable?'Reset to defaults':'Reset to Auto';
    reset.disabled=selected==='llm'&&(!capable||phoneEffort===1);
}
by('phone-model-effort').oninput=event=>{
    if(!phoneSupportsEffort(by('chat-model').value))return;
    const value=phoneEffortControl(by('chat-model').value).levels[Number(event.target.value)-1]?.value;
    if(!Number.isInteger(value)||value<1||value>5||value===phoneEffort)return;
    phoneEffort=value;sessionStorage.setItem('studio-phone-effort-v2',String(value));
    syncPhoneEffort(by('chat-model').value);
    if(event.isTrusted&&typeof navigator.vibrate==='function'){try{navigator.vibrate(12);}catch{}}
};
function syncPhoneModelSheet(){
    const picker=by('chat-model'),dialog=by('phone-model-sheet'),list=by('phone-model-sheet-items');
    const selected=picker.value||(phoneConversationChoice?'':'llm'), name=picker.selectedOptions[0]?.textContent||'Choose model';
    by('phone-model-trigger-label').textContent=name;
    by('phone-model-trigger').title=name;
    syncPhoneEffort(selected);
    if(!dialog.open)return;
    const q=by('phone-chat-model-search').value.trim().toLowerCase(),variants=phoneChatQuantVariants();
    const options=[...picker.options].filter(item=>!item.disabled);const hasFamily=variants.length>0;
    const catalog=phonePickerRows.length?phonePickerRows.filter(row=>row.installed===true):options.filter(item=>item.value!=='llm').map(item=>({id:item.value,name:item.text,installed:true,profile:item.value==='studio:assistant'}));
    function matches(row){return !q||[row.name,row.key,row.id].some(value=>String(value||'').toLowerCase().includes(q));}
    function rowFor(item){const wrapper=element('div',null,'phone-chat-choice');const row=element('button',null,'phone-model-sheet-row');row.type='button';if(item.id)row.dataset.model=item.id;
       const label=element('span',item.name,'phone-chat-choice-name');const meta=element('small',[item.installed?'Installed':item.status||'Not installed',phoneGib(item.bytes)?phoneGib(item.bytes):''].filter(Boolean).join(' · '));if(item.id!=='llm')label.append(meta);row.append(label);
       if(phoneGib(item.vram_estimate_bytes))row.append(element('small','~'+phoneGib(item.vram_estimate_bytes),'phone-chat-vram'));
       row.append(element('span','✓','phone-model-check'));row.setAttribute('aria-pressed',String(item.id===selected));row.disabled=!item.installed;row.onclick=()=>{phoneQuantFocus=false;phoneQuantPreview='';choosePhoneModel(item.id);};wrapper.append(row);
       if(item.installable===true&&!item.installed){const help=element('button','Install on PC','phone-chat-install');help.type='button';help.onclick=()=>phoneInstallHelp(item.name);wrapper.append(help);}return wrapper;}
    const rows=[];const pinned=catalog.filter(row=>row.profile===true&&matches(row));rows.push(...pinned.map(rowFor));if(!q||'auto'.includes(q))rows.push(rowFor({id:'llm',name:'Auto',installed:true}));
    const familyMatch=hasFamily&&(!q||phoneMuseName.toLowerCase().includes(q)||variants.some(row=>row.quantization.toLowerCase().includes(q)));
    const familyInstalled=variants.some(row=>row.id&&options.some(item=>item.value===row.id));
    function family(){const row=phoneChatFamilyRow(()=>{phoneQuantFocus=!phoneQuantFocus;const current=phoneActiveQuant(),first=variants.find(item=>item.id&&options.some(option=>option.value===item.id));if(phoneQuantFocus&&first&&!current){choosePhoneModel(first.id);}phoneQuantPreview=phoneActiveQuant()?phoneQuantKey(phoneActiveQuant()):'';syncPhoneModelSheet();},phoneMuseId(selected));row.firstElementChild.append(element('small',familyInstalled?'Installed variants':'Variants available','phone-chat-family-sub'));return row;}
    for(const installed of [true,false]){const group=catalog.filter(row=>row.profile!==true&&Boolean(row.installed)===installed&&(!hasFamily||!phoneMuseRow(row))&&matches(row));if(!group.length&&!(familyMatch&&familyInstalled===installed))continue;rows.push(element('h3',installed?'Installed':'Available models','phone-chat-group'));if(familyMatch&&familyInstalled===installed)rows.push(family());rows.push(...group.map(rowFor));}
    if(!rows.length)rows.push(element('p','No matching models.'));
    const scroll=list.scrollTop;list.replaceChildren(...rows);list.scrollTop=scroll;
    let holder=by('phone-model-quant-holder');if(!holder){holder=element('div');holder.id='phone-model-quant-holder';by('phone-model-effort-row').before(holder);}
    const show=hasFamily&&(phoneMuseId(selected)||phoneQuantFocus);holder.hidden=!show;if(show){const panel=phoneQuantPanel(syncPhoneModelSheet);holder.replaceChildren(...(panel?[panel]:[]));}else holder.replaceChildren();
}
function choosePhoneModel(id){
    if(phoneModelSavePending){notice('chat-status','Wait for the current model selection.');return;}
    const picker=by('chat-model');
    if(!Array.from(picker.options).some(option=>option.value===id&&!option.disabled))return;
    picker.value=id;if(!phoneMuseId(id)){phoneQuantFocus=false;phoneQuantPreview='';}else{const row=phoneActiveQuant();if(row)phoneQuantPreview=phoneQuantKey(row);}picker.dispatchEvent(new Event('change',{bubbles:true}));
}
by('phone-model-trigger').onclick=()=>{
    if(!connected)return;
    const dialog=by('phone-model-sheet');
    if(!dialog.open){
        phoneQuantFocus=false;phoneQuantPreview=phoneActiveQuant()?phoneQuantKey(phoneActiveQuant()):'';by('phone-chat-model-search').value='';by('phone-chat-model-note').hidden=true;
        dialog.showModal();by('phone-model-trigger').setAttribute('aria-expanded','true');
        syncPhoneModelSheet();by('phone-model-done').focus();void loadPhoneChatQuantizations();
    }
    void loadChatModels();
};
by('phone-chat-model-search').oninput=syncPhoneModelSheet;
by('phone-model-done').onclick=()=>by('phone-model-sheet').close();
by('phone-model-reset').onclick=()=>{
    phoneEffort=1;sessionStorage.removeItem('studio-phone-effort');sessionStorage.setItem('studio-phone-effort-v2','1');choosePhoneModel('llm');
};
by('phone-model-sheet').addEventListener('close',()=>by('phone-model-trigger').setAttribute('aria-expanded','false'));


const phoneAllGroups=[['chat','Chat',[['chat','model','Chat model']]],['vision','Vision',[['vision','model','Vision model']]],['image','Images',[['image','image','Image generation']]],['edit','Image editing',[['image-edit','image','Image editing']]],['3d','3D',[['text-to-3d','image','Text-to-3D: image model'],['text-to-3d','mesh','Text-to-3D: mesh model'],['image-to-3d','mesh','Image-to-3D']]],['video','Video',[['video','media','Video model']]],['voice','Voice / TTS',[['voice','media','Voice model']]],['music','Music',[['music','media','Music model']]]]; 
let phoneAllCatalog=null,phoneAllInventory=[],phoneAllGroup='',allModelsVersion=0;
const allModelsSheet=by('phone-all-models-sheet'),allModelsButton=by('phone-all-models');
function safeAllModelRows(raw){return Array.isArray(raw)?raw.filter(row=>row&&typeof row.id==='string'&&row.id.length<=160&&typeof row.name==='string'&&row.name.length>0).slice(0,500):[];}
function groupModelRows(action,slot){if(action==='chat')return [{id:'llm',name:'Auto'},...safeAllModelRows(phoneAllCatalog?.chat?.model).filter(row=>row.id!=='llm')];return safeAllModelRows(phoneAllCatalog?.[action]?.[slot]);}
function phoneModelLibraryGroups(){
    const known={chat:['LLMs','Coding'],vision:['Vision'],image:['Images'],edit:['Image Editing'],
      '3d':['3D','3D Editing','3D Printing','World Models'],video:['Video','Video Editing'],
      voice:['TTS','Transcription'],music:['Music','Audio','Audio Editing','Sound Effects']};
    return known;
}
function phoneLibraryRows(key){
    const known=phoneModelLibraryGroups(),categories=known[key]||[];
    const claimed=new Set(Object.values(known).flat().concat(['Texturing']));
    return phoneAllInventory.filter(row=>row.status==='ready'&&false&&(key==='texture'?row.category==='Texturing':key==='library'?!claimed.has(row.category):categories.includes(row.category)));
}
function paintAllModels(){
    const content=by('phone-all-models-items'),search=by('phone-all-models-search'),title=by('phone-all-models-title'),status=by('phone-all-models-status');
    const groups=phoneAllGroups;const group=groups.find(row=>row[0]===phoneAllGroup);let items=[];
    by('phone-all-models-back').hidden=!group;search.hidden=!group;title.textContent=group?group[1]:'Models';
    if(!phoneAllCatalog){content.replaceChildren();status.textContent='Loading compatible models…';return;}
    status.textContent=group?'Choose a default for this phone. Only compatible installed models can be selected.':'Choose a category. These preferences do not start a job.';
    if(!group){for(const [key,label,slots] of groups){const count=new Set(slots.flatMap(([a,s])=>groupModelRows(a,s).map(row=>row.id).filter(id=>id&&id!=='llm'))).size,library=phoneLibraryRows(key).length;if(key==='vision'&&!count&&!library)continue;const button=element('button',null,'phone-all-category');button.type='button';button.append(element('span',label),element('small',count?count+' available'+(library?' · '+library+' in catalog':''):library?library+' in catalog':'No model installed'),element('span','›'));button.onclick=()=>{phoneAllGroup=key;search.value='';paintAllModels();};items.push(button);}
       const other=element('button',null,'phone-all-category');other.type='button';other.append(element('span','Manage models'),element('small','Installed inventory'),element('span','›'));other.onclick=()=>{allModelsSheet.close();phoneRoute('models');};items.push(other);
    }else{const q=search.value.trim().toLowerCase();for(const [action,slot,label] of group[2]){
       const rows=groupModelRows(action,slot),section=element('section',null,'phone-all-model-group');section.append(element('h3',label));
       if(!rows.length){section.append(element('p','No compatible model is installed.'));items.push(section);continue;}
       const active=action==='chat'?by('chat-model').value||phoneConversationChoice||'llm':phoneModelPreferences[action]?.[slot]||'';
       if(active&&!rows.some(row=>row.id===active))section.append(element('p','Saved model no longer available. Choose another model or Auto.'));
       const choices=action==='chat'?rows:[{id:'',name:'Auto (compatible default)'},...rows];
       const familyVariants=action==='chat'?phoneChatQuantVariants():[];
       const displayed=choices.filter(row=>!familyVariants.length||!phoneMuseRow(row));
       for(const row of displayed.filter(row=>!q||row.name.toLowerCase().includes(q))){const button=element('button',null,'phone-model-sheet-row');button.type='button';button.append(element('span',row.name),element('span',row.id===active?'✓':'','phone-model-check'));button.lastElementChild.setAttribute('aria-hidden','true');button.setAttribute('aria-pressed',String(row.id===active));button.onclick=()=>{
          if(action==='chat'){choosePhoneModel(row.id);}else{storePhoneModelPref(action,slot,row.id);if(action==='image'&&slot==='image'){chatImageModel=row.id;if(row.id)sessionStorage.setItem('studio-phone-chat-image-model',row.id);else sessionStorage.removeItem('studio-phone-chat-image-model');}}
          phoneQuantFocus=false;paintAllModels();
       };section.append(button);}
       if(familyVariants.length&&(!q||phoneMuseName.toLowerCase().includes(q)||familyVariants.some(row=>row.quantization.toLowerCase().includes(q)))){
          section.append(phoneChatFamilyRow(()=>{phoneQuantFocus=true;phoneQuantPreview=phoneActiveQuant()?phoneQuantKey(phoneActiveQuant()):'';paintAllModels();},phoneMuseId(active)));
          if(phoneQuantFocus||phoneMuseId(active)){const panel=phoneQuantPanel(paintAllModels);if(panel)section.append(panel);}
       }
       items.push(section);
    }
    const library=phoneLibraryRows(group[0]).filter(row=>!(group[0]==='chat'&&phoneChatQuantVariants().length&&row.name.toLowerCase().includes('muse glimmer 1.5'))).filter(row=>!q||[row.name,row.category].some(v=>v.toLowerCase().includes(q)));
    if(library.length){
       const section=element('section',null,'phone-all-model-group');section.append(element('h3','Desktop model library'));
       for(const row of library){
          const item=element('div',null,'phone-catalog-model-row');item.append(element('span',row.name),element('small',inventoryStatuses[row.status][0]));
          item.setAttribute('aria-label',row.name+' — '+inventoryStatuses[row.status][0]);section.append(item);
       }
       items.push(section);
    }else if(!group[2].length)items.push(element('p',q?'No matching catalog models.':'No models in this category.'));
    }content.replaceChildren(...items);
}
allModelsButton.onclick=async()=>{
    if(!connected||allModelsSheet.open)return;const version=++allModelsVersion,epoch=sessionEpoch;phoneAllCatalog=null;phoneAllInventory=[];phoneAllGroup='';phoneQuantFocus=false;phoneQuantPreview='';allModelsSheet.showModal();allModelsButton.setAttribute('aria-expanded','true');paintAllModels();
    try{const inventory=await request('/api/model-inventory');if(version!==allModelsVersion||epoch!==sessionEpoch||!allModelsSheet.open)return;phoneAllCatalog=inventory?.actions||{};phoneAllInventory=safeInventory(inventory);receivePhoneQuantInventory(inventory);if(!phoneAllCatalog.chat?.model){const chat=await request('/api/models');if(version!==allModelsVersion||epoch!==sessionEpoch||!allModelsSheet.open)return;phoneAllCatalog.chat={model:chat};}
       await loadChatModels();if(version===allModelsVersion&&epoch===sessionEpoch)paintAllModels();
    }catch(error){if(version===allModelsVersion&&epoch===sessionEpoch)by('phone-all-models-status').textContent='Could not load model choices. '+error.message;}
};
by('phone-all-models-done').onclick=()=>allModelsSheet.close();by('phone-all-models-back').onclick=()=>{phoneAllGroup='';paintAllModels();};by('phone-all-models-search').oninput=paintAllModels;
allModelsSheet.addEventListener('close',()=>{allModelsVersion++;allModelsButton.setAttribute('aria-expanded','false');});
by('chat-model').onchange = async event => {
    const value=event.target.value;if(!value)return;phoneConversationChoice=value;
    if(!phoneActiveChat)storePhoneModelPref('chat','model',value);syncPhoneModelSheet();
    if(phoneCaps?.conversation_models!==true)return;
    const scope=phoneActiveChat,epoch=sessionEpoch,version=++phoneModelSaveVersion;phoneModelSavePending=true;syncPhoneQueueSend();
    try{const reply=await request('/api/chat-model-preference',{conversation:scope,model:value});if(reply.result?.model!==value)throw Error('Model choice was not confirmed.');}
    catch(error){if(epoch===sessionEpoch&&version===phoneModelSaveVersion)notice('chat-status',error.message);}
    finally{if(epoch===sessionEpoch&&version===phoneModelSaveVersion){phoneModelSavePending=false;syncPhoneQueueSend();void refresh();}}
};
// Phone-local draft attachments: do not upload anything until Send is explicitly used.
let phoneDraftFiles=[];
const phoneFileImages=['png','jpg','jpeg','webp','gif','bmp','tif','tiff'];
const phoneFileVideos=['mp4','mov','m4v','webm','mkv'];
const phoneFileDocs=['py','js','jsx','ts','tsx','html','css','json','md','txt','rs','go','java','cs','cpp','c','h','hpp','gd','lua','rb','php','sql','toml','yaml','yml','csv','tsv','xml','log','godot','gdshader','ini','gltf','obj','docx','xlsx','pptx','zip','glb'];
const fileExt=f=>f.name.toLowerCase().split('.').pop();
const draftChipBox=element('div',null,'phone-attachment-chips');draftChipBox.id='phone-chat-attachment-chips';draftChipBox.hidden=true;
const draftNotice=element('p',null,'phone-attachment-notice');draftNotice.id='phone-chat-attachment-notice';draftNotice.setAttribute('role','status');draftNotice.hidden=true;
const draftHint=element('p','Add a message to send your attachments.','phone-attachment-hint');draftHint.hidden=true;
const plus=element('button','+','phone-attachment-plus');plus.id='phone-chat-attachment-plus';plus.type='button';plus.setAttribute('aria-label','Add attachment');plus.setAttribute('aria-expanded','false');plus.setAttribute('aria-controls','phone-chat-attachment-menu');
const attachMenu=element('div',null,'phone-attachment-menu');attachMenu.id='phone-chat-attachment-menu';attachMenu.hidden=true;
const composer=by('compose');composer.insertBefore(draftChipBox,by('message'));composer.insertBefore(draftNotice,by('message'));composer.insertBefore(draftHint,by('message'));composer.append(attachMenu);composer.querySelector('.actions').prepend(plus);
function setAttachMenu(open){attachMenu.hidden=!open;plus.setAttribute('aria-expanded',String(open));}
// The browser owns the device photo library. This compact sheet shows only
// photos/videos the user has explicitly picked into the current draft.
// "All Photos" invokes the native picker in its own genuine user gesture.
const phonePhotosSheet=element('dialog');phonePhotosSheet.id='phone-photos-sheet';phonePhotosSheet.setAttribute('aria-labelledby','phone-photos-title');
const photosGrip=element('div',null,'phone-photos-grip');photosGrip.setAttribute('aria-hidden','true');
const photosHeader=element('div',null,'phone-photos-heading'),photosTitle=element('h2','Photos');photosTitle.id='phone-photos-title';
const photosDone=element('button','Done');photosDone.type='button';photosDone.id='phone-photos-done';
const photosChoose=element('button','All Photos');photosChoose.type='button';photosChoose.id='phone-photos-choose';
photosChoose.setAttribute('aria-label','All Photos — open device photo picker');
photosHeader.append(photosTitle,photosDone);
const photosInfo=element('p','Only photos and videos you choose appear here.','phone-photos-info');
const photosGrid=element('div',null,'phone-photos-grid');photosGrid.id='phone-photos-grid';
const photosStatus=element('p',null,'phone-photos-status');photosStatus.id='phone-photos-status';photosStatus.setAttribute('role','status');
phonePhotosSheet.append(photosGrip,photosHeader,photosInfo,photosGrid,photosStatus,photosChoose);document.body.append(phonePhotosSheet);
let photosFilePicker=null,photoObjectURLs=[];
function releasePhonePhotoURLs(){for(const url of photoObjectURLs)URL.revokeObjectURL(url);photoObjectURLs=[];}
function renderPhonePhotos(){
    releasePhonePhotoURLs();photosGrid.replaceChildren();
    if(!phonePhotosSheet.open)return;
    const selected=phoneDraftFiles.map((file,index)=>({file,index})).filter(({file})=>phoneFileImages.includes(fileExt(file))||phoneFileVideos.includes(fileExt(file)));
    if(!selected.length){photosGrid.append(element('p','No photos selected yet. Tap All Photos to choose from your device.','phone-photos-empty'));return;}
    for(const {file,index} of selected){
        const cell=element('div',null,'phone-photos-cell');
        if(phoneFileImages.includes(fileExt(file))){
            const image=element('img');image.alt=file.name;image.loading='lazy';
            const url=URL.createObjectURL(file);photoObjectURLs.push(url);image.src=url;
            image.addEventListener('error',()=>{image.replaceWith(element('p','Preview unavailable','phone-photos-fallback'));},{once:true});
            cell.append(image);
        }else cell.append(element('p','Video','phone-photos-fallback'));
        const name=element('small',file.name,'phone-photos-filename');name.title=file.name;
        const remove=element('button','×','phone-photos-remove');remove.type='button';remove.setAttribute('aria-label','Remove '+file.name+' from draft');
        remove.onclick=()=>{if(awaiting)return;phoneDraftFiles.splice(index,1);renderPhoneDrafts();renderPhonePhotos();};
        cell.append(name,remove);photosGrid.append(cell);
    }
}
function openPhonePhotos(){
    if(!connected||awaiting||phonePhotosSheet.open)return;
    photosStatus.textContent='';phonePhotosSheet.showModal();renderPhonePhotos();
}
photosChoose.onclick=()=>{if(connected&&!awaiting&&photosFilePicker)photosFilePicker.click();};
photosDone.onclick=()=>phonePhotosSheet.close();
phonePhotosSheet.addEventListener('close',()=>{releasePhonePhotoURLs();photosGrid.replaceChildren();photosStatus.textContent='';if(connected)plus.focus();});
bindPhoneBackdropDismiss(phonePhotosSheet);

let phoneDraftImageURLs=[];
by('message').addEventListener('input',()=>{draftHint.hidden=!phoneDraftFiles.length||Boolean(by('message').value.trim());});
function releasePhoneDraftImageURLs(){for(const url of phoneDraftImageURLs)URL.revokeObjectURL(url);phoneDraftImageURLs=[];}
function renderPhoneDrafts(){
    releasePhoneDraftImageURLs();
    draftChipBox.replaceChildren(...phoneDraftFiles.map((file,index)=>{
        const isImage=phoneFileImages.includes(fileExt(file));
        const chip=element('div',null,isImage?'phone-draft-image-chip':'phone-attachment-chip');
        if(isImage){
            const image=element('img');image.alt=file.name;image.title=file.name;
            const url=URL.createObjectURL(file);phoneDraftImageURLs.push(url);image.src=url;
            image.addEventListener('error',()=>image.replaceWith(element('small',file.name,'phone-draft-image-fallback')),{once:true});
            chip.append(image);
        }else chip.append(element('span',file.name));
        const remove=element('button',null);remove.type='button';remove.setAttribute('aria-label','Remove '+file.name);
        remove.append(element('span','×'));
        remove.onclick=()=>{if(awaiting)return;phoneDraftFiles.splice(index,1);renderPhoneDrafts();if(phonePhotosSheet.open)renderPhonePhotos();};
        chip.append(remove);return chip;
    }));
    draftChipBox.hidden=!phoneDraftFiles.length;
    by('message').dispatchEvent(new Event('input',{bubbles:true}));
}
function clearPhoneDraftAttachments(){phoneDraftFiles=[];renderPhoneDrafts();setAttachMenu(false);draftNotice.hidden=true;if(phonePhotosSheet.open)phonePhotosSheet.close();else releasePhonePhotoURLs();}
function addPhoneDrafts(files,accepted){
    const next=[...phoneDraftFiles,...files],valid=f=>accepted.includes(fileExt(f))&&f.size>0&&f.size<=12000000;
    if(!files.length)return;
    if(files.some(f=>!valid(f))||next.length>6||next.reduce((sum,f)=>sum+f.size,0)>24000000||next.filter(f=>phoneFileImages.includes(fileExt(f))).length>4||next.filter(f=>phoneFileVideos.includes(fileExt(f))).length>1){notice('phone-chat-attachment-notice','Choose up to 6 supported files (12 MB each, 24 MB total; 4 images or 1 video maximum).');return;}
    phoneDraftFiles=next;renderPhoneDrafts();draftNotice.hidden=true;
}
for(const [key,title,accepted,accept,capture] of [
    ['camera','Camera',phoneFileImages,'image/*','environment'],
    ['photos','Photos',[...phoneFileImages,...phoneFileVideos],'image/*,video/*',null],
    ['files','Files',[...phoneFileImages,...phoneFileVideos,...phoneFileDocs],[...phoneFileImages,...phoneFileVideos,...phoneFileDocs].map(v=>'.'+v).join(','),null]]){
    const pick=element('input');pick.type='file';pick.id='phone-chat-pick-'+key;pick.accept=accept;pick.hidden=true;if(capture)pick.setAttribute('capture',capture);else pick.multiple=true;
    const button=element('button',title);button.type='button';
    if(key==='photos'){photosFilePicker=pick;button.setAttribute('aria-haspopup','dialog');button.setAttribute('aria-controls','phone-photos-sheet');}
    button.onclick=()=>{if(awaiting||!connected)return;setAttachMenu(false);if(key==='photos')openPhonePhotos();else pick.click();};
    pick.onchange=()=>{if(connected&&!awaiting)addPhoneDrafts(Array.from(pick.files||[]),accepted);pick.value='';if(key==='photos'&&phonePhotosSheet.open){renderPhonePhotos();photosStatus.textContent=draftNotice.hidden?'Selected for this draft. Nothing has been sent.':draftNotice.textContent;}};
    attachMenu.append(button,pick);
}
plus.onclick=()=>{if(connected&&!awaiting)setAttachMenu(attachMenu.hidden);};
// Dismiss an anchored attachment menu before the underlying target can
// act. This is a pure dismissal, not an implicit Send/route change.
function outsidePhoneAttachMenu(event){return !attachMenu.hidden&&!attachMenu.contains(event.target)&&!plus.contains(event.target);}
document.addEventListener('pointerdown',event=>{if(outsidePhoneAttachMenu(event))event.preventDefault();},true);
document.addEventListener('click',event=>{
    if(outsidePhoneAttachMenu(event)){event.preventDefault();event.stopImmediatePropagation();setAttachMenu(false);}
},true);
document.addEventListener('keydown',event=>{
    if(event.key==='Escape'&&!attachMenu.hidden){event.preventDefault();event.stopPropagation();setAttachMenu(false);plus.focus();}
},true);

async function phoneDraftPayload(){return Promise.all(phoneDraftFiles.map(readFile));}



// Chat-specific image preference; the existing native Studio form keeps the
// supported model/reference selectors for every other creative action.
let chatCreateMode=sessionStorage.getItem('studio-phone-creative-mode')==='image'?'image':'auto';
let chatImageModel=sessionStorage.getItem('studio-phone-chat-image-model')||'';
let chatCreateRequest=0;
function updatePhoneChatCreation(){
    const button=by('phone-chat-create-trigger');
    button.querySelector('span').textContent=chatCreateMode==='image'?'Image mode':'Create';
    button.classList.toggle('phone-chat-image-mode',chatCreateMode==='image');
    button.title=chatCreateMode==='image'?'Image mode active; configure creative actions':'Creative actions and model selection';
}
function resetPhoneChatCreation(){
    chatCreateRequest++;chatCreateMode='auto';chatImageModel='';
    sessionStorage.removeItem('studio-phone-creative-mode');sessionStorage.removeItem('studio-phone-chat-image-model');
    updatePhoneChatCreation();
}
function applyPhoneChatCreation(){
    chatCreateMode=by('phone-chat-create-mode').value==='image'?'image':'auto';
    chatImageModel=by('phone-chat-image-model').value;storePhoneModelPref('image','image',chatImageModel);
    sessionStorage.setItem('studio-phone-creative-mode',chatCreateMode);
    if(chatImageModel)sessionStorage.setItem('studio-phone-chat-image-model',chatImageModel);
    else sessionStorage.removeItem('studio-phone-chat-image-model');
    updatePhoneChatCreation();
}
by('phone-chat-create-trigger').onclick=async()=>{
    if(!connected||awaiting)return;
    const dialog=by('phone-chat-create-sheet'),input=by('phone-chat-image-model'),serial=++chatCreateRequest;
    by('phone-chat-create-mode').value=chatCreateMode;
    input.replaceChildren(new Option('Auto (compatible installed model)',''));input.disabled=true;
    if(chatImageModel)input.add(new Option('Previously selected model',chatImageModel));
    input.value=chatImageModel;
    notice('phone-chat-create-status','Loading compatible installed image models…');
    for(const button of dialog.querySelectorAll('[data-chat-tool]')){
        const action=button.dataset.chatTool;
        button.hidden=action==='image-edit'?!(phoneCaps?.image_edit?.length):!optionAllowed(action);
    }
    dialog.showModal();by('phone-chat-create-trigger').setAttribute('aria-expanded','true');
    try{
        const options=await request('/api/options?action=image');
        if(serial!==chatCreateRequest||!dialog.open)return;
        const rows=Array.isArray(options.image)?options.image:[];
        input.replaceChildren(new Option('Auto (compatible installed model)',''),...rows.map(row=>new Option(row.name,row.id)));
        if(chatImageModel&&!rows.some(row=>row.id===chatImageModel)){
            const unavailable=new Option('Previously selected model is unavailable',chatImageModel);unavailable.disabled=true;input.add(unavailable);
        }
        input.value=chatImageModel;input.disabled=false;
        notice('phone-chat-create-status',rows.length?'Choose an installed image model or leave Auto. Explicit image requests use Image Studio.':'No compatible image model is installed on your PC. Open Manage Models on the PC.');
    }catch(error){if(serial===chatCreateRequest&&dialog.open)notice('phone-chat-create-status',error.message);}
};
by('phone-chat-create-done').onclick=()=>{
    // Don't erase a model choice if inventory loading failed: it will still
    // be checked by the backend before any job can be queued.
    applyPhoneChatCreation();by('phone-chat-create-sheet').close();
};
by('phone-chat-create-sheet').addEventListener('close',()=>{chatCreateRequest++;by('phone-chat-create-trigger').setAttribute('aria-expanded','false');});
by('phone-chat-create-sheet').querySelectorAll('[data-chat-tool]').forEach(button=>button.onclick=()=>{
    const action=button.dataset.chatTool;
    if(action==='image-edit'&&!(phoneCaps?.image_edit?.length))return;
    if(action!=='image-edit'&&!optionAllowed(action))return;
    applyPhoneChatCreation();by('phone-chat-create-sheet').close();
    const text=by('message').value.trim();
    if(action==='image-edit'){phoneRoute('image-edit');return;}
    const route=({'image':'studio-image','text-to-3d':'studio-3d','image-to-3d':'studio-3d','video':'studio-video','voice':'studio-voice','music':'studio-music'})[action];
    if(!route)return;
    openStudio(route);setStudioAction(action);
    if(text&&text.length<=2000)by('prompt').value=text;
});
updatePhoneChatCreation();
function bindPhoneQueueScope(state,allowTransfer){
    const next=phoneDraftId(state.active_chat??null);
    if(phoneMessageQueue&&allowTransfer&&phoneQueueTransfer&&phoneQueueScope==='new-unsaved'&&next!=='new-unsaved')
        phoneMessageQueue.migrate(phoneQueueScope,next);
    if(next!==phoneQueueScope){phoneQueueScope=next;phoneQueueTransfer=false;phoneQueueReview=false;}
    if(!allowTransfer)phoneQueueTransfer=false;
    renderPhoneMessageQueue();
}
function syncPhoneQueueSend(state=latestPhoneState){
    const send=by('send'),queuing=Boolean(phoneMessageQueue&&(state?.running||phoneQueueOptimisticBusy||phoneMessageQueue.list(phoneQueueScope).length));
    const label=queuing?'Queue message':'Send message';
    send.title=label;send.setAttribute('aria-label',label);
    send.disabled=Boolean(!connected||awaiting||phoneChatNavigationBusy||phoneModelSavePending||(!phoneMessageQueue&&state?.running));
}
function renderPhoneMessageQueue(){
    if(!phoneMessageQueue)return;
    window.studioMessageQueue.render(phoneQueueHolder,phoneMessageQueue,phoneQueueScope,{
        blocked:phoneQueueReview,
        remove:row=>phoneMessageQueue.remove(phoneQueueScope,row.id),
        // This prioritizes the selected pending instruction. A streaming
        // model / local engine cannot consume a modified input mid-call.
        steer:row=>{phoneQueueReview=false;phoneMessageQueue.steer(phoneQueueScope,row.id);schedulePhoneQueuePump();}
    });
}
if(phoneMessageQueue)phoneMessageQueue.changed=()=>{renderPhoneMessageQueue();syncPhoneQueueSend();};
function capturePhoneMessage(){
    const text=by('message').value.trim(),model=by('chat-model').value;
    if(!text)throw Error('Enter a message first.');
    if(text.length>20000)throw Error('Use a message of up to 20,000 characters.');
    if(!model||phoneModelSavePending)throw Error('Choose an installed Chat model or Auto before sending.');
    if(latestPhoneState?.desktop_origin&&(phoneDraftFiles.length||chatCreateMode!=='auto'))throw Error('Desktop conversation: local text only on phone. Start a phone chat for attachments or creative tools.');
    const files=[...phoneDraftFiles];
    return {text,files,attachmentCount:files.length,bytes:files.reduce((sum,file)=>sum+file.size,0),
        modelLabel:by('chat-model').selectedOptions[0]?.textContent||model,
        data:{text,model,creative_action:chatCreateMode,image_model:chatImageModel,
            model_preferences:safePhoneModelPrefs(phoneModelPreferences),...(phoneSupportsEffort(model)?{effort:phoneEffortRequest(model)}:{})}};
}
function clearCapturedPhoneDraft(snapshot,originalText){
    if(by('message').value===originalText)by('message').value='';
    // A different file picked while sending is a new draft, not the queued one.
    phoneDraftFiles=phoneDraftFiles.filter(file=>!snapshot.files.includes(file));renderPhoneDrafts();setAttachMenu(false);
    draftNotice.hidden=true;if(phonePhotosSheet.open)phonePhotosSheet.close();else releasePhonePhotoURLs();
    by('message').dispatchEvent(new Event('input',{bubbles:true}));
}
async function regeneratePhoneReply(offer,feedback){
    const state=latestPhoneState,epoch=sessionEpoch,scope=phoneQueueScope;
    const current=()=>connected&&epoch===sessionEpoch&&scope===phoneQueueScope;
    if(!current()||!state||state.desktop_origin||state.running||state.workflows?.running||awaiting||phoneChatNavigationBusy||phoneModelSavePending||phoneQueueOptimisticBusy||phoneMessageQueue?.inFlight||phoneMessageQueue?.list(scope).length){
        feedback.textContent='Wait for the current chat or queued requests to finish.';return;
    }
    if(JSON.stringify(state.retry_offer)!==JSON.stringify(offer)){feedback.textContent='The last response changed. Choose it again.';return;}
    const model=by('chat-model').value;
    if(!model){feedback.textContent='Choose a compatible installed model or Auto.';return;}
    awaiting=true;syncPhoneQueueSend();notePhoneWork();++phoneQueueSendVersion;
    try{
        const reply=await request('/api/phone-chat-regenerate',{...offer,model,effort:phoneSupportsEffort(model)?phoneEffortRequest(model):0});
        if(!current())return;
        if(reply.result!=='Added to Tasks.')throw Error(reply.result||'Regeneration not confirmed.');
        phoneQueueOptimisticBusy=true;feedback.textContent='Regenerating response.';notice('chat-status','Regenerating response.');
    }catch(error){if(current())feedback.textContent=error.message;}
    finally{++phoneQueueSendVersion;awaiting=false;syncPhoneQueueSend();if(current()){void refresh();planPhonePoll(350);}}
}
async function sendPhoneSnapshot(snapshot){
    const epoch=sessionEpoch,scope=phoneQueueScope;
    ++phoneQueueSendVersion;
    const draft=await Promise.all(snapshot.files.map(readFile));
    if(!connected||epoch!==sessionEpoch||scope!==phoneQueueScope)throw Error('The selected phone chat changed before sending.');
    const reply=await request('/api/chat',{...snapshot.data,...(draft.length?{phone_attachments:draft}:{})});
    if(!connected||epoch!==sessionEpoch)return {accepted:false,note:'Pairing changed. The send could not be confirmed.'};
    const result=typeof reply.result==='string'?reply.result:'';
    ++phoneQueueSendVersion;
    phoneQueueOptimisticBusy=['Added to Tasks.','Creative plan added to Tasks.'].includes(result);
    if(result==='Choose generation models.')toggleTools(true);
    // A model/creative confirmation is an intentional accepted interaction,
    // but do not automatically dispatch another queued message over that
    // prompt. The person can decide which instruction to send next.
    const confirmation=/\? Reply yes to start\.|Reply yes to start|Choose generation models\./i.test(result);
    const accepted=['Added to Tasks.','Chat replied.','Creative plan added to Tasks.','Choose generation models.'].includes(result)||confirmation;
    if(confirmation){
        phoneQueueReview=true;
        // Existing backend owns the short-lived pending confirmation.
        notice('chat-status',result);renderPhoneMessageQueue();
    }
    if(accepted&&scope==='new-unsaved')phoneQueueTransfer=true;
    return {accepted,note:result||'Send not confirmed. Check the conversation before retrying.'};
}
function schedulePhoneQueuePump(){
    if(!phoneMessageQueue||phoneQueuePumpScheduled)return;
    phoneQueuePumpScheduled=true;
    setTimeout(async()=>{
        phoneQueuePumpScheduled=false;
        if(!connected||document.hidden||awaiting||refreshing||phoneChatNavigationBusy||activeView!=='chat'||latestPhoneState?.running||phoneQueueOptimisticBusy||
            !latestPhoneState||phoneQueueReview||!phoneMessageQueue.canDispatch(phoneQueueScope))return;
        const scope=phoneQueueScope,epoch=sessionEpoch;
        if(phoneDraftId(latestPhoneState.active_chat??null)!==scope)return;
        awaiting=true;syncPhoneQueueSend();notePhoneWork();
        try{
            await phoneMessageQueue.dispatch(scope,async row=>{
                const fresh=await request('/api/state');
                if(!connected||epoch!==sessionEpoch||scope!==phoneQueueScope||phoneDraftId(fresh.active_chat??null)!==scope)
                    return {note:'The selected conversation changed. Open the intended chat and retry.'};
                if(fresh.running)return {defer:true};
                return sendPhoneSnapshot(row);
            });
        }finally{awaiting=false;syncPhoneQueueSend();if(connected&&epoch===sessionEpoch){void refresh();planPhonePoll(350);}}
    },0);
}
by('compose').onsubmit = async event => {
    event.preventDefault();
    if (!by('message').value.trim() || awaiting || phoneChatNavigationBusy || !connected) return;
    const originalText=by('message').value;
    let snapshot;
    try{snapshot=capturePhoneMessage();}
    catch(error){notice('chat-status',error.message);return;}
    const queueIt=phoneMessageQueue&&(latestPhoneState?.running||phoneQueueOptimisticBusy||phoneMessageQueue.list(phoneQueueScope).length);
    if(queueIt){
        try{phoneMessageQueue.enqueue(phoneQueueScope,snapshot);}
        catch(error){notice('chat-status',error.message);return;}
        clearCapturedPhoneDraft(snapshot,originalText);renderPhoneMessageQueue();schedulePhoneQueuePump();
        return;
    }
    if(latestPhoneState?.running)return;
    const epoch=sessionEpoch;
    awaiting = true;notePhoneWork();
    const pane=by('messages');pane.scrollTop=pane.scrollHeight;
    syncPhoneQueueSend();
    try {
        // An explicit send is allowed to answer the previous confirmation.
        phoneQueueReview=false;

        const result=await sendPhoneSnapshot(snapshot);
        if(!connected||epoch!==sessionEpoch)return;
        if(result.accepted){clearCapturedPhoneDraft(snapshot,originalText);}
        else{notice('chat-status',result.note);}
    } catch (error) { if(connected&&epoch===sessionEpoch)notice('chat-status',error.message); }
    finally { awaiting = false;syncPhoneQueueSend();void refresh(); }
};
by('new-chat').onclick=()=>void openPhoneConversation(null,by('chat-status'));
by('phone-creative-stop').onclick = by('phone-image-stop').onclick = by('stop').onclick = by('cancel-workflow').onclick = async event => {
    const button=event.currentTarget,target=button.id==='cancel-workflow'||button.id==='phone-image-stop'&&latestPhoneState?.workflows?.image_upscale&&latestPhoneState.workflows.running?'workflow':'chat';
    if(button.disabled)return;
    const status=activeView==='create'?'tool-status':activeView==='image-edit'?'phone-image-edit-status':'chat-status';
    button.disabled=true;notice(status,'Requesting cancellation…');notePhoneWork();
    try {
        const reply=await request('/api/cancel',{target});
        notice(status,typeof reply.result==='string'?reply.result:'Cancellation requested. Waiting for the engine.');
    }catch(error){notice(status,error.message);button.disabled=false;}
    finally{void refresh();planPhonePoll(350);}
};
by('job').onsubmit = async event => {
    event.preventDefault();
    if (awaiting) return;
    const studioAction=by('action').value,design=studioAction==='voice-design';
    const data = {action:design?'voice':studioAction,prompt:by('prompt').value.trim(),files:{}};
    const epoch=sessionEpoch,version=optionsRequest;
    const valid=()=>connected&&epoch===sessionEpoch&&version===optionsRequest;
    awaiting = true;notePhoneWork();
    by('run').disabled = true;
    const holder = by('tool-options');
    try {
        for (const field of holder.querySelectorAll('select')) data[field.name] = field.value;
        if(data.action==='image-to-3d'&&['blip512','blip1024'].includes(data.mesh)){
            const consent=holder.querySelector('[name=blipConsent]');
            if(!consent?.checked)throw Error('Confirm non-commercial use of BLIP-3D.');
            data.blip_permission=true;consent.checked=false;
        }
        if(data.action==='voice'&&data.voice_profile){
            if(!holder.querySelector('[name=voicePermission]')?.checked)throw Error('Confirm you have permission to use this saved voice.');
            data.voice_authorized=true;data.voice_ticket=await prepareVoice(null,data.voice_profile);
            if(!holder.querySelector('[name=voicePermission]')?.checked||holder.querySelector('[name=voice_profile]')?.value!==data.voice_profile)throw Error('The selected saved voice or permission changed.');
        }
        let total = 0;
        for (const field of holder.querySelectorAll('input[type=file]')) {
            const file = field.files[0];
            if (field.disabled||field.name==='script') continue;
            if (!file) {if(field.required)throw Error('Add the required '+(field.name==='voice'?'reference recording':field.name==='reference'?'reference image':'workflow input')+' first.');continue;}
            total += file.size;
            if (total > 95_000_000) throw Error('Keep the total upload under 95 MB.');
            if (field.name === 'voice') {
                if(!holder.querySelector('[name=voicePermission]')?.checked)throw Error('Confirm you have permission to use this voice recording.');
                data.voice_authorized=true;data.voice_ticket=await prepareVoice(file);
                if(!holder.querySelector('[name=voicePermission]')?.checked||field.files[0]!==file||field.disabled)throw Error('The reference recording or permission changed.');
            }
            else if(field.name==='recording'){
                if(file.size>12_000_000)throw Error('Choose a recording under 12 MB.');
                notice('tool-status','Uploading recording to your PC.');
                const reply=await request('/api/transcription',{file:await readFile(file),model:data.media});
                const ticket=reply.result.ticket;
                for(let wait=0;wait<600&&valid();wait++){
                    const status=await request('/api/transcription?ticket='+encodeURIComponent(ticket));
                    if(!valid())return;
                    if(status.running){notice('tool-status','Transcribing recording on your PC.');await new Promise(resolve=>setTimeout(resolve,1250));continue;}
                    if(!status.ready||!status.text)throw Error(status.message||'The recording could not be transcribed.');
                    by('phone-transcript-text').value=status.text;by('phone-transcript-result').hidden=false;
                    notice('tool-status','Transcription finished. Save your transcript or copy the text.');return;
                }
                if(valid())throw Error('Transcription is taking longer than expected. Check Tasks on your PC.');
                return;
            }
            else if (field.name === 'reference') {
                if (file.size > 12_000_000) throw Error('Choose a reference under 12 MB.');
                data.reference = await readFile(file);
            }
            else data.files[field.name.slice('workflow:'.length)] = await readFile(file);
        }
        if(!valid())return;
        if(data.action==='voice'&&phoneCaps?.voice_design===true){
            data.voice_task=design?'design':data.voice_ticket?'clone':'tts';
            const instruction=holder.querySelector('[name=voice_instruction]'),speed=holder.querySelector('[name=voice_speed]');
            if(instruction){data.voice_instruction=instruction.value.trim();if(design&&!data.voice_instruction)throw Error('Describe the voice you want to design.');}
            if(speed){if(!speed.checkValidity())throw Error('Choose a valid speaking speed.');data.voice_speed=speed.valueAsNumber;}
        }
        const reply = await request('/api/generate',data);
        notice('tool-status',typeof reply.result === 'string' ? reply.result : 'Sent to your PC.');
        if (data.action !== 'workflow' && reply.result === 'Added to Tasks.') toggleTools(false);
    } catch (error) { if(valid())notice('tool-status',error.message); }
    finally {awaiting=false;if(valid())by('run').disabled=false;void refresh();}
};
by('phone-transcript-save').onclick=()=>{
    const text=by('phone-transcript-text').value;if(!text)return;
    const address=URL.createObjectURL(new Blob([text],{type:'text/plain;charset=utf-8'}));
    const link=element('a');link.href=address;link.download='transcript.txt';link.click();setTimeout(()=>URL.revokeObjectURL(address),1000);
};
void connect().catch(()=>showLogin());
void pairingOptions();
document.addEventListener('visibilitychange',()=>{if(!document.hidden){void refresh();void refreshTasks();planPhonePoll();}else planPhonePoll();});
window.addEventListener('offline',()=>{if(connected)setPhoneConnection(false);});
window.addEventListener('online',()=>{if(connected){void refresh();planPhonePoll(500);}});


// Only change the layout while a small-screen Chat keyboard is covering the page.
(() => {
    const viewport=window.visualViewport, field=by('message'), track=by('messages');
    let width=0,restingHeight=0,release=0;
    const recalc=()=>{
        const body=document.body,w=window.innerWidth, layout=window.innerHeight;
        const height=Math.round(viewport?.height||layout);
        if(w!==width){width=w;restingHeight=layout;}
        const focus=document.activeElement===field;
        if(!focus&&!release)restingHeight=Math.max(layout,height);
        const chat=connected&&activeView==='chat';
        const validScale=!viewport||Math.abs(viewport.scale-1)<.05||viewport.scale==null;
        const open=chat&&w<=580&&validScale&&(focus||release)&&Math.max(restingHeight,layout)-height>105;
        const priorTop=track.scrollTop;
        const follow=track.scrollHeight-track.clientHeight-priorTop<72;
        body.classList.toggle('phone-keyboard-open',!!open);
        if(open){
            body.style.setProperty('--phone-keyboard-height',height+'px');
            body.style.setProperty('--phone-keyboard-occluded',Math.max(0,layout-height-Math.round(viewport?.offsetTop||0))+'px');
            body.style.setProperty('--phone-keyboard-offset',Math.max(0,Math.round(viewport?.offsetTop||0))+'px');
            body.style.setProperty('--phone-header-height',Math.ceil(document.querySelector('body>header').getBoundingClientRect().height)+'px');
        }else{
            for(const key of ['--phone-keyboard-height','--phone-keyboard-offset','--phone-header-height','--phone-keyboard-occluded'])body.style.removeProperty(key);
        }
        if(chat)track.scrollTop=follow?track.scrollHeight:priorTop;
    };
    field.addEventListener('focus',()=>{clearTimeout(release);release=0;recalc();});
    // Mobile taps can blur the field before click; keep Send in place for that gesture.
    field.addEventListener('blur',()=>{clearTimeout(release);release=setTimeout(()=>{release=0;recalc();},160);});
    window.addEventListener('resize',recalc,{passive:true});
    viewport?.addEventListener('resize',recalc,{passive:true});
    viewport?.addEventListener('scroll',recalc,{passive:true});
    recalc();
})();



// Native modal backdrops target the dialog itself. Its own padding also
// targets the dialog, so require a complete primary pointer gesture outside
// the actual dialog rectangle, rather than any click on the dialog element.
// Closing on click (not pointerdown) prevents that same tap from operating
// a newly uncovered button. Escape retains native dialog focus restoration.
function bindPhoneBackdropDismiss(dialog){
    let down=null,release=false;
    function isBackdrop(event){
        if(event.target!==dialog)return false;
        const box=dialog.getBoundingClientRect();
        return event.clientX<box.left||event.clientX>=box.right||event.clientY<box.top||event.clientY>=box.bottom;
    }
    dialog.addEventListener('pointerdown',event=>{
        down=dialog.open&&event.isPrimary!==false&&event.button===0&&isBackdrop(event)?event.pointerId:null;
        release=false;
    });
    dialog.addEventListener('pointerup',event=>{
        release=down!==null&&event.pointerId===down&&isBackdrop(event);
        down=null;
    });
    dialog.addEventListener('pointercancel',()=>{down=null;release=false;});
    dialog.addEventListener('close',()=>{down=null;release=false;});
    dialog.addEventListener('click',event=>{
        const dismiss=dialog.open&&release&&isBackdrop(event);
        release=false;down=null;
        if(dismiss){event.preventDefault();event.stopPropagation();if(dialog===drawer)dismissPhoneDrawer();else if(dialog.id==='phone-direct-dialog'&&(directUi.pending||!by('phone-direct-save').hidden))return;else if(typeof dialog.requestClose==='function')dialog.requestClose('');else if(dialog.dispatchEvent(new Event('cancel',{cancelable:true})))dialog.close('');}
    });
}
// Idle transfer selection can dismiss; active or unsaved downloads require explicit Close.
for(const id of ['phone-drawer','phone-chat-create-sheet','phone-model-sheet','phone-all-models-sheet','phone-studio-model-sheet','phone-tasks-flyout','phone-direct-dialog']){
    bindPhoneBackdropDismiss(by(id));
}


// Keep interruption of a running phone Chat task reachable for text and
// creative generation, but outside the composer tool row. The same owned
// /api/cancel handler and busy-state refresh continue to control this button.
const phoneChatStatus=by('chat-status'),phoneChatStop=by('stop');
const phoneChatStatusRail=element('div',null,'phone-chat-status-rail');
phoneChatStatus.before(phoneChatStatusRail);
phoneChatStatusRail.append(phoneChatStatus,phoneChatStop);
phoneChatStop.setAttribute('aria-label','Stop current phone job');
phoneChatStop.title='Stop current phone job';


// Code-free enrollment is optional, only on trusted private LAN HTTPS.
// The browser never sees or stores the request nonce in JavaScript.
let deviceRequestEpoch=0,deviceRequestTimer=0,deviceRequestActive=false;
function stopDeviceRequest(){
    deviceRequestEpoch++;clearTimeout(deviceRequestTimer);deviceRequestTimer=0;deviceRequestActive=false;
    by('request-device').disabled=false;by('phone-device-request-result').hidden=true;
    by('phone-device-request-phrase').textContent='';by('phone-device-request-status').textContent='';
}
async function deviceCall(route,data){
    const response=await sameOriginRequest(route,data);
    const result=await response.json().catch(()=>({error:'The PC did not return a device request response.'}));
    if(!response.ok)throw Error(result.error||'The device approval is unavailable.');
    return result;
}
function paintDeviceRequest(data){
    by('phone-device-request-result').hidden=false;
    by('phone-device-request-phrase').textContent=typeof data.phrase==='string'?data.phrase:'';
    by('phone-device-request-status').textContent='Compare the phrase and approve it on your PC. '+(data.expires_seconds?data.expires_seconds+' seconds remaining.':'Waiting for approval.');
}
function planDeviceClaim(epoch){
    clearTimeout(deviceRequestTimer);
    if(epoch===deviceRequestEpoch&&deviceRequestActive)deviceRequestTimer=setTimeout(()=>void claimDeviceRequest(epoch),2200);
}
async function claimDeviceRequest(epoch){
    if(epoch!==deviceRequestEpoch||!deviceRequestActive)return;
    try{
        const result=await deviceCall('/api/claim-device',{});
        if(epoch!==deviceRequestEpoch||!deviceRequestActive)return;
        if(result.state==='pending'){paintDeviceRequest(result);planDeviceClaim(epoch);return;}
        if(result.state==='wait'){planDeviceClaim(epoch);return;}
        if(result.state==='paired'&&result.paired===true){
            stopDeviceRequest();remembered=result.remembered===true;showDeviceStatus();by('code').value='';await connect();return;
        }
        stopDeviceRequest();notice('login-error',result.state==='denied'?'The request was denied on the PC.':'The device request expired. Start a new request or use the code.');
    }catch(error){if(epoch===deviceRequestEpoch){stopDeviceRequest();notice('login-error',error.message);}}
}
by('request-device').onclick=async()=>{
    if(!deviceApprovalAvailable||deviceRequestActive)return;
    const epoch=++deviceRequestEpoch;deviceRequestActive=true;by('request-device').disabled=true;notice('login-error','');
    try{
        const result=await deviceCall('/api/request-device',{remember:rememberAvailable&&by('remember-phone').checked});
        if(epoch!==deviceRequestEpoch)return;
        if(result.state!=='pending')throw Error('The PC did not accept the device request.');
        paintDeviceRequest(result);planDeviceClaim(epoch);
    }catch(error){if(epoch===deviceRequestEpoch){stopDeviceRequest();notice('login-error',error.message);}}
};
by('cancel-device-request').onclick=()=>{
    if(!deviceRequestActive)return;
    stopDeviceRequest();void deviceCall('/api/claim-device',{cancel:true}).catch(()=>{});
};
