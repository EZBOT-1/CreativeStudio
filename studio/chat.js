(() => {
  document.addEventListener('pointerdown',event=>{
    for(const menu of document.querySelectorAll('[data-dismiss-menu][open]'))
      if(!menu.contains(event.target))menu.open=false;
  });
  document.addEventListener('keydown',event=>{
    if(event.key==='Escape')for(const menu of document.querySelectorAll('[data-dismiss-menu][open]'))menu.open=false;
  });
  const make = (tag, label, className) => {
    const node = document.createElement(tag);
    if (label != null) node.textContent = label;
    if (className) node.className = className;
    return node;
  };
  window.studioChatToolActions=(control,{active,canRun,onResult,onError})=>{
    if(!control?.workspace)return null;
    const row=make('div',null,'actions chat-studio-actions');
    const open=make('button','Open '+control.workspace.label);open.type='button';
    open.onclick=()=>window.studioOpenChatWorkspace?.(control.workspace.key);row.append(open);
    if(canRun&&control.action==='studio-job'){
      const run=make('button','Run reviewed action','primary');run.type='button';
      run.onclick=async()=>{
        if(run.disabled)return;
        run.disabled=true;
        try{await onResult(await pywebview.api.chat_studio_confirm(control.ticket,active,true))}
        catch(error){onError(error)}
        finally{run.disabled=false}
      };
      row.append(run);
    }
    return row;
  };
  const usageCount=new Intl.NumberFormat(undefined,{maximumFractionDigits:0});
  const usageRate=new Intl.NumberFormat(undefined,{maximumFractionDigits:2});
  function responseUsage(usage){
    if(!usage||typeof usage!=='object')return null;
    const count=value=>Number.isSafeInteger(value)&&value>=0;
    const rate=value=>typeof value==='number'&&Number.isFinite(value)&&value>=0;
    const shown=[];
    if(count(usage.total_tokens))shown.push(usageCount.format(usage.total_tokens)+' tokens total');
    else if(count(usage.generated_tokens))shown.push(usageCount.format(usage.generated_tokens)+' generated tokens');
    else if(count(usage.prompt_tokens))shown.push(usageCount.format(usage.prompt_tokens)+' prompt tokens');
    if(rate(usage.tokens_per_second))shown.push(usageRate.format(usage.tokens_per_second)+' tokens/s');
    if(!shown.length)return null;
    const parts=[];
    if(count(usage.prompt_tokens))parts.push(usageCount.format(usage.prompt_tokens)+' prompt tokens');
    if(count(usage.generated_tokens))parts.push(usageCount.format(usage.generated_tokens)+' generated tokens');
    if(usage.passes>1)parts.push(usage.passes+' Ollama passes');
    if(rate(usage.tokens_per_second))parts.push('Speed uses reported generation time, excluding model load and prompt processing');
    return {text:shown.join(' | '),detail:parts.join(' | ')};
  }
  function composerIcon(shape,size=16){
    const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg'),path=document.createElementNS(ns,'path');
    for(const [key,value] of Object.entries({viewBox:'0 0 24 24',width:size,height:size,fill:'none',stroke:'currentColor','stroke-width':'1.7','stroke-linecap':'round','stroke-linejoin':'round','aria-hidden':'true'}))svg.setAttribute(key,value);
    path.setAttribute('d',shape);svg.append(path);return svg;
  }
  function squareIcon(){
    const graphic=composerIcon('M4 4h16v16H4z',16);
    graphic.setAttribute('fill','currentColor');
    graphic.setAttribute('stroke','none');
    return graphic;
  }
  const icons={chevron:'m6 9 6 6 6-6',right:'m9 6 6 6-6 6',up:'M12 19V5m-6 6 6-6 6 6',
    shield:'M12 22s7-3 7-9V6l-7-3-7 3v7c0 6 7 9 7 9Zm-3-10 2 2 4-4',
    hand:'M6 12V8a1.5 1.5 0 0 1 3 0v3-6a1.5 1.5 0 0 1 3 0v6-7a1.5 1.5 0 0 1 3 0v7-5a1.5 1.5 0 0 1 3 0v9a6 6 0 0 1-6 6h-1a5 5 0 0 1-4-2l-3-5a1.6 1.6 0 0 1 2-2l2 2',
    bolt:'m13 2-9 12h7l-1 8 10-12h-7l1-8Z',reset:'M4 11a8 8 0 1 1 2 7M4 5v6h6',
    check:'m5 12 4 4L19 6',folder:'M3 19V6a1 1 0 0 1 1-1h5l2 2h9a1 1 0 0 1 1 1v11ZM3 10h18',
    computer:'M5 17V6h14v11M3 17h18v2H3Z',plus:'M12 5v14M5 12h14'};

  function chatModelNotices(storage,kind){
    const key='studio-chat-model-notices:v1:'+kind;
    let saved=[],scope=null,draft=[],anchor=0;
    try{
      const parsed=JSON.parse(storage.getItem(key)||'[]');
      if(Array.isArray(parsed))saved=parsed.filter(x=>x&&typeof x.id==='string'&&Array.isArray(x.rows)).slice(0,100);
    }catch{}
    const current=()=>scope==null?[]:scope===''?draft:saved.find(x=>x.id===scope)?.rows||[];
    function store(rows){
      if(scope==null)return;
      if(scope===''){draft=rows;return}
      saved=[{id:scope,rows},...saved.filter(x=>x.id!==scope)].slice(0,100);
      try{storage.setItem(key,JSON.stringify(saved))}catch{}
    }
    return {
      sync(state,promote=false){
        const next=String(state.active||'');
        if(next!==scope){
          const carry=promote&&scope===''&&next?[...draft]:[];
          scope=next;draft=[];
          if(carry.length)store([...current(),...carry].slice(-60));
        }
        const count=state.messages.length;
        anchor=count+Number(!!state.running&&state.messages.at(-1)?.role==='user');
        return current().filter(row=>row&&Number.isInteger(row.after)&&row.after>=0&&typeof row.label==='string');
      },
      record(label,after=anchor){
        if(scope===null||!label||!Number.isInteger(after)||after<0)return false;
        store([...current(),{label:String(label).trim().slice(0,180),after}].slice(-60));
        return true;
      },
      clearDraft(){draft=[]}
    };
  }

  function manualIdeaPrompt(text,groups,action){
    if(!['image','text-to-3d','image-to-3d'].includes(action))return {prompt:text};
    const requested=action!=='image'&&/\bstep\s*(?:1\s*x\s*)?[- ]*3\s*d\b|\bstep\s*1\s*x\b/i.test(text)?'Step1X-3D':null;
    if(/\b(?:literal|typography|digit|numeral|new design|from scratch)\b/i.test(text))return {prompt:text,requested};
    const cleaned=text.trim().replace(/\bstep\s*(?:1\s*x\s*)?[- ]*3\s*d\b|\bstep\s*1\s*x\b/gi,'')
     .replace(/\b(?:with|using)\s*(?=of\b|from\b|$)/gi,'')
     .replace(/^(?:(?:can|could|would) you\s+|please\s+)*(?:make|create|generate|render|build|draw|design)\s+(?:me\s+)?/i,'')
     .replace(/^(?:an?\s+)?(?:image|picture|photo|3[ -]?d model|3[ -]?d|mesh)\b\s*(?:of\s+|from\s+)?/i,'')
     .trim().replace(/[.!?]+$/,'');
    const [raw,changed]=cleaned.split(/\s*,?\s+but\s+|,\s+(?=make|change|keep|add|remove)/i,2);
    const number=raw.match(/^(?:the\s+)?(?:#\s*|number\s+|option\s+|idea\s+|item\s+)?(\d{1,2})(?:st|nd|rd|th)?(?:\s+(?:one|idea|option|from the list))?$/i);
    const ord=raw.toLowerCase().match(/^(?:the\s+)?(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth)(?:\s+(?:one|idea|option))?$/);
    const words=raw.toLowerCase().match(/^(?:the\s+)?(?:number|option|idea|item)\s+(one|two|three|four|five|six|seven|eight|nine|ten)(?:\s+(?:one|idea|option))?$/);
    const n=number?Number(number[1]):ord?'first second third fourth fifth sixth seventh eighth ninth tenth'.split(' ').indexOf(ord[1])+1:words?'one two three four five six seven eight nine ten'.split(' ').indexOf(words[1])+1:null;
    let hit=null,group=null;
    if(n!==null){
      group=groups.find(item=>item.items?.length);
      hit=group?.items.find(item=>item.n===n);
      if(group&&!hit)return {question:'I don’t see idea '+n+' in the latest list. Pick a different number.'};
    }else{
      const stop=new Set('a an the of one that this idea option concept model design this from list'.split(' '));
      const tokens=s=>(s.toLowerCase().match(/[a-z]+/g)||[]).filter(x=>x.length>2&&!stop.has(x));
      const distance=(a,b)=>{let r=[...Array(b.length+1).keys()];for(let i=0;i<a.length;i++){const next=[i+1];for(let j=0;j<b.length;j++)next.push(Math.min(next[j]+1,r[j+1]+1,r[j]+(a[i]===b[j]?0:1)));r=next}return r[b.length]};
      const needle=tokens(raw);
      if(needle.length&&needle.length<=5&&!/^(?:a|an)\s/i.test(raw)){
        for(const candidate of groups){
          const found=[...(candidate.items||[]),candidate.single].filter(Boolean).map(idea=>{
            const terms=tokens(idea.title);const equal=needle.every(x=>terms.some(y=>x===y||x.length>=5&&y.length>=5&&(distance(x,y)<=1||x.length>=6&&x.length===y.length&&x[0]===y[0]&&[...x].filter((c,i)=>c!==y[i]).length===2&&[...x].sort().join('')===[...y].sort().join(''))));
            return {idea,score:equal?needle.length/(terms.length||1)+(needle.join(' ')===terms.join(' ')?2:0):0};
          }).filter(x=>x.score>0).sort((a,b)=>b.score-a.score);
          if(!found.length)continue;
          if(found[1]?.score===found[0].score)return {question:'Which one: '+found.filter(x=>x.score===found[0].score).map(x=>x.idea.title).join(', ')+'?'};
          hit=found[0].idea;group=candidate;break;
        }
      }
    }
    if(!hit)return {prompt:text,requested};
    const latest=changed?' Latest changes take priority: '+changed.slice(0,245)+'.':'';
    const stored=(action==='image'?'Image of ':'3D model of ')+hit.title+'. Selected design: '+hit.description.slice(0,1350)+'.'+(group?.request?' Original design requirements: '+group.request.slice(0,290)+'.':'');
    return {prompt:stored.slice(0,1980-latest.length)+latest,requested,title:hit.title};
  }

  const codeNav = make('button', null, 'nav');
  codeNav.dataset.page = 'code';
  codeNav.append(make('span', '⌘', 'icon'), make('span', 'Coding'));
  document.querySelector('[data-page=assistant]').after(codeNav);
  codeNav.onclick = () => window.openChat('code');

  // Keep pending messages scoped to their chat while switching workspaces in this app session.
  const desktopMessageQueues=new Map();
  window.addEventListener('beforeunload',event=>{
    if([...desktopMessageQueues.values()].some(queue=>queue.count())){event.preventDefault();event.returnValue='';}
  });
  window.openChat = async (kind = 'chat') => {
    const coding = kind === 'code';
    const nav = document.querySelector(coding ? '[data-page=code]' : '[data-page=chat]') || document.querySelector('[data-page=assistant]');
    document.querySelectorAll('.nav').forEach(node => node.classList.toggle('active', node === nav));
    page.dataset.kind = kind;
    frame.hidden = true;
    page.hidden = false;
    page.replaceChildren();
    page.scrollTop = 0;
    document.querySelector('#title').textContent = coding ? 'Coding' : 'Chat';
    document.querySelector('#subtitle').textContent = 'Local conversations and project tasks';

    const card = make('div', null, 'card chat-card');
    const messageQueue=desktopMessageQueues.get(kind)||window.studioMessageQueue?.create();
    if(messageQueue)desktopMessageQueues.set(kind,messageQueue);
    let queueScope=null,queueState=null,queuePumpScheduled=false,queueReviewOverride=null,queueNarrating=false;
    const queueHolder=make('section',null,'message-queue');
    queueHolder.hidden=true;queueHolder.setAttribute('aria-label','Queued chat messages');
    const models = make('select');
    models.setAttribute('aria-label', 'Chat model');
    const toolbar = make('div', null, 'chat-thread-header');
    const threadTitle=make('strong','New chat'),sidebarToggle=make('button',null,'chat-icon-button chat-show-sidebar');
    sidebarToggle.append(composerIcon('M3 5h18v14H3zM9 5v14',17));
    sidebarToggle.title='Show conversations';sidebarToggle.hidden=true;
    sidebarToggle.setAttribute('aria-label',sidebarToggle.title);
    const systemStatus=make('button',null,'chat-icon-button chat-system-status');
    systemStatus.append(composerIcon('M3 12h4l3-7 4 14 3-7h4',16));
    systemStatus.title='System status';systemStatus.setAttribute('aria-label',systemStatus.title);
    const systemStatusKey='studioChatSystemStatusOpen';
    systemStatus.setAttribute('aria-expanded',String(localStorage.getItem(systemStatusKey)==='true'));
    systemStatus.onclick=()=>{
      const expanded=String(systemStatus.getAttribute('aria-expanded')!=='true');
      systemStatus.setAttribute('aria-expanded',expanded);
      localStorage.setItem(systemStatusKey,expanded);
    };
    const defaultsMenu=make('details',null,'chat-default-models');
    const defaultsPanel=make('div',null,'chat-default-models-panel');
    defaultsMenu.append(make('summary','Models'),defaultsPanel);
    defaultsMenu.addEventListener('toggle',()=>{if(defaultsMenu.open)void loadModelDefaults()});
    if(!coding)toolbar.append(sidebarToggle);
    toolbar.append(threadTitle,defaultsMenu);
    toolbar.addEventListener('focusout',event=>{if(!defaultsMenu.contains(event.relatedTarget))defaultsMenu.open=false});

    card.append(toolbar);
    const layout = make('div', null, 'chat-layout');
    const sidebar = make('section', null, 'chat-sidebar card');
    sidebar.setAttribute('aria-label', 'Saved chats');
    const newChat = make('button', 'New chat','chat-new');
    newChat.prepend(composerIcon('M11 4H4v16h16v-7M14 5l5 5M9 15l2-5 7-7 3 3-7 7Z',15));
    const newTask = make('button', 'New task');
    const chatList = make('div', null, 'chat-history');
    const historySearch=make('input',null,'tool-search');historySearch.type='search';
    historySearch.placeholder='Search chats';historySearch.setAttribute('aria-label','Search chat titles');
    const sidebarActions=make('div',null,'chat-sidebar-actions'),sidebarHead=make('div',null,'chat-sidebar-heading'),findChat=make('button',null,'chat-icon-button');
    findChat.append(composerIcon('M17 17l4 4M19 11a8 8 0 1 1-16 0 8 8 0 0 1 16 0Z',15));
    findChat.setAttribute('aria-label','Search conversations');historySearch.hidden=true;
    findChat.onclick=()=>{historySearch.hidden=!historySearch.hidden;if(!historySearch.hidden)historySearch.focus()};
    const hideSidebar=make('button',null,'chat-icon-button chat-hide-sidebar'),sidebarTools=make('div',null,'chat-sidebar-tools');
    hideSidebar.append(composerIcon('M3 5h18v14H3zM9 5v14m7-10-3 3 3 3',17));
    hideSidebar.title='Hide conversations';hideSidebar.setAttribute('aria-label',hideSidebar.title);
    const split=make('div',null,'chat-sidebar-resizer');sidebar.id='creative-studio-conversations';
    for(const button of [sidebarToggle,hideSidebar]){button.type='button';button.setAttribute('aria-controls',sidebar.id)}
    split.setAttribute('role','separator');split.setAttribute('aria-label','Resize conversation sidebar');split.setAttribute('aria-controls',sidebar.id);
    split.setAttribute('aria-orientation','vertical');split.tabIndex=0;
    split.title='Drag to resize conversations. Double-click to reset.';
    sidebarTools.append(findChat,hideSidebar);
    sidebarHead.append(make('strong','Creative Studio','chat-brand'),sidebarTools);
    sidebarActions.append(newChat,newTask);sidebar.append(sidebarHead,sidebarActions,historySearch,chatList,split);
    const widthKey='studio-conversations-width:'+kind,foldKey='studio-conversations-collapsed:'+kind;
    const maxWidth=()=>Math.max(140,Math.min(420,(layout.clientWidth||window.innerWidth)-365));
    const clamp=value=>Math.round(Math.min(maxWidth(),Math.max(140,value)));
    let savedWidth=Number(localStorage.getItem(widthKey))||0,drag=null;
    function sizeSidebar(width=savedWidth){
      layout.style.setProperty('--chat-user-max',maxWidth()+'px');
      if(width>0)layout.style.setProperty('--chat-user-width',clamp(width)+'px');
      else layout.style.removeProperty('--chat-user-width');
      split.setAttribute('aria-valuemin','140');split.setAttribute('aria-valuemax',String(maxWidth()));
      split.setAttribute('aria-valuenow',String(clamp(width||sidebar.getBoundingClientRect().width||248)));
    }
    function rememberWidth(width){
      savedWidth=width>0?clamp(width):0;
      if(savedWidth)localStorage.setItem(widthKey,String(savedWidth));else localStorage.removeItem(widthKey);
      sizeSidebar();
    }
    function finishSizing(save){
      if(!drag)return;
      const val=drag;drag=null;layout.classList.remove('chat-sidebar-resizing');
      if(split.hasPointerCapture(val.id))split.releasePointerCapture(val.id);
      if(save&&val.moved)rememberWidth(val.width);else sizeSidebar();
    }
    function fold(hidden,focus=false){
      finishSizing(false);
      layout.classList.toggle('chat-sidebar-collapsed',hidden);sidebarToggle.hidden=!hidden;
      sidebarToggle.setAttribute('aria-expanded',String(!hidden));hideSidebar.setAttribute('aria-expanded',String(!hidden));
      localStorage.setItem(foldKey,String(hidden));if(focus)(hidden?sidebarToggle:hideSidebar).focus();
    }
    hideSidebar.onclick=()=>fold(true,true);sidebarToggle.onclick=()=>fold(false,true);
    split.onpointerdown=event=>{
      if(event.button!==0||drag)return;
      event.preventDefault();const width=sidebar.getBoundingClientRect().width;
      drag={id:event.pointerId,x:event.clientX,initial:width,width,moved:false};
      split.setPointerCapture(event.pointerId);layout.classList.add('chat-sidebar-resizing');
    };
    split.onpointermove=event=>{
      if(drag?.id!==event.pointerId)return;
      const d=event.clientX-drag.x;drag.moved ||=Math.abs(d)>1;drag.width=clamp(drag.initial+d);sizeSidebar(drag.width);
    };
    split.onpointerup=event=>{if(drag?.id===event.pointerId)finishSizing(true)};
    split.onpointercancel=split.onlostpointercapture=()=>finishSizing(false);
    split.ondblclick=()=>rememberWidth(0);
    split.onkeydown=event=>{
      if(event.key==='Escape'){finishSizing(false);return}
      const width=sidebar.getBoundingClientRect().width,step=event.shiftKey?6:24;
      const keys={ArrowLeft:width-step,ArrowRight:width+step,Home:140,End:maxWidth(),Enter:0};
      if(!Object.hasOwn(keys,event.key))return;event.preventDefault();rememberWidth(keys[event.key]);
    };
    const sizing=new ResizeObserver(()=>{if(!drag&&layout.isConnected)sizeSidebar()});sizing.observe(layout);
    sizeSidebar();fold(localStorage.getItem(foldKey)==='true');
    historySearch.oninput=()=>{const query=historySearch.value.toLowerCase().trim();for(const row of chatList.querySelectorAll('[data-chat-title]'))row.hidden=!row.dataset.chatTitle.includes(query)};
    layout.append(sidebar, card);
    page.append(layout);

    const entries = await pywebview.api.installed_models('LLMs');
    const hasModelCatalog = typeof pywebview.api.chat_model_options === 'function';
    let connectedRows=[];
    const modelPreferenceKey='studioSelectedModel:'+kind;
    let preferredModel=localStorage.getItem(modelPreferenceKey);
    const notices=chatModelNotices(localStorage,kind);
    let priorModel='',changingConversation=false,pendingModelSwitch=null,sentModelSwitch=null,conversationModelSave=0,conversationModelPending=false,conversationModelReady=false;
    const restoreModel=()=>{
      if(!preferredModel)return;
      if(!Array.from(models.options).some(option=>option.value===preferredModel)) {
        const option=new Option('Checking selected model…',preferredModel);option.dataset.pendingModel='true';models.add(option);
      }
      models.value=preferredModel;
    };
    function selectChatModel(id,announce=false,previous=models.value){
      if(announce&&conversationModelPending){showError('Wait for the current model selection.');return;}
      if(!Array.from(models.options).some(option=>option.value===id))return;
      preferredModel=id;
      models.value=id;
      if(typeof museId==='function'&&!museId(id)){previewMuse=false;quantPreview='';}
      localStorage.setItem(modelPreferenceKey,id);
      if(announce&&kind==='chat'&&conversationModelReady&&typeof pywebview.api.chat_model_preference==='function'){const scope=active,version=++conversationModelSave;conversationModelPending=true;void pywebview.api.chat_model_preference(scope,id,kind).catch(error=>{if(version===conversationModelSave)showError(String(error));}).finally(()=>{if(version===conversationModelSave){conversationModelPending=false;void pollChat();}});}
      syncModel();
      if(announce&&previous!==id&&!changingConversation){
        const original=pendingModelSwitch?.from||previous;
        const label=modelName.textContent.trim();
        pendingModelSwitch=original===id?null:{from:original,id,label};
      }
    }
    try{if(!hasModelCatalog){
      for(const name of await pywebview.api.chat_ollama_models())entries.push({name,id:'ollama:'+name,native:true});
    }}catch{}
    for (const row of entries) models.add(new Option(row.name, row.id));
    if(!Array.from(models.options).some(option=>option.value==='llm'))models.add(new Option('Auto','llm'));
    else models.querySelector('option[value="llm"]').textContent='Auto';
    models.value='llm';
    restoreModel();
    const messages = make('div', null, 'chat-messages');
    const modelSwitchLive=make('div',null,'chat-model-switch-live');
    modelSwitchLive.setAttribute('role','status');modelSwitchLive.setAttribute('aria-atomic','true');
    card.append(modelSwitchLive);
    function modelSwitchRow(label){
      const line=make('p',null,'chat-model-switch-notice'),copy=make('span','Switched to ');
      copy.append(make('strong',label));line.append(copy);return line;
    }
    const jump=make('button',null,'chat-icon-button chat-jump');
    const jumpWave=make('span',null,'chat-jump-wave');jumpWave.setAttribute('aria-hidden','true');
    for(let index=0;index<3;index++)jumpWave.append(make('i'));
    jump.append(composerIcon('M12 5v14m-6-6 6 6 6-6',16));jump.setAttribute('aria-label','Jump to latest message');
    jump.hidden=true;
    const atLatest=()=>messages.scrollHeight-messages.scrollTop-messages.clientHeight<80;
    jump.onclick=()=>messages.scrollTo({top:messages.scrollHeight,behavior:matchMedia('(prefers-reduced-motion: reduce)').matches||document.body.classList.contains('reduce-motion')?'auto':'smooth'});
    jump.append(jumpWave);
    messages.addEventListener('scroll',()=>{jump.hidden=atLatest()},{passive:true});
    const input = make('textarea');
    input.placeholder = coding ? 'Describe a change or paste the error you’re seeing' : 'Work with Creative Studio';
    input.rows = 1;
    input.spellcheck = true;
    input.lang = 'en';
    input.setAttribute('aria-label', 'Chat message');
    const draftPrefix='studio-chat-draft:'+kind+':';
    let draftKey=null, draftForNewChat=false, transferDraft=false;
    let pastedText=[];
    function saveDraft(){
      if(!draftKey)return;
      try{
        if(input.value)localStorage.setItem(draftKey,input.value);
        else localStorage.removeItem(draftKey);
        if(pastedText.length)localStorage.setItem(draftKey+':pastes',JSON.stringify(pastedText));
        else localStorage.removeItem(draftKey+':pastes');
      }catch{}
    }
    function restoreDraft(state){
      const isNew=!state.active;
      const key=draftPrefix+(isNew?'new:'+(state.project_id||'general'):'chat:'+state.active);
      if(key===draftKey||submitting)return;
      let draft='',pastes=[];
      try{
        draft=localStorage.getItem(key)||'';
        pastes=JSON.parse(localStorage.getItem(key+':pastes')||'[]');
        if(transferDraft&&draftForNewChat&&!isNew){
          draft=input.value||draft;
          if(pastedText.length)pastes=pastedText;
          localStorage.removeItem(draftKey);
          localStorage.removeItem(draftKey+':pastes');
        }
      }catch{}
      transferDraft=false;draftKey=key;draftForNewChat=isNew;
      input.value=draft;pastedText=Array.isArray(pastes)?pastes.filter(value=>typeof value==='string'):[];renderPastes();resizeInput();
    }

    const search = make('select');
    search.setAttribute('aria-label', 'Online search');
    search.add(new Option('Off', 'off'));
    search.add(new Option('Google Search', 'google'));
    search.add(new Option('Wikipedia', 'wikipedia'));
    search.add(new Option('SearXNG', 'searxng'));
    const googleSettings = make('div', null, 'actions');
    googleSettings.hidden = true;
    const settings = make('button', 'Open Settings');
    settings.onclick = () => document.querySelector('[data-page=settings]').click();
    googleSettings.append(make('p', 'The current question goes to Serper for Google Search. The answer is generated locally.', 'note'), settings);
    const searchNote = make('p', 'Search sends the current question to Wikipedia.', 'note');
    searchNote.hidden = true;
    const error = make('p', null, 'note');
    error.hidden = true;
    function showError(message) {
      error.textContent = message;
      error.hidden = !message;
    }
    const mode = make('select');
    mode.setAttribute('aria-label','Agent permissions');
    mode.add(new Option('Ask for approval','review'));
    mode.add(new Option('Approve for me','auto'));
    mode.add(new Option('Read-only project','read'));
    mode.add(new Option('Chat only','chat'));
    mode.value='auto';
    let selectedProject=null;
    const effectiveMode=()=>['auto','review'].includes(mode.value)?(selectedProject?'review':'chat'):mode.value;
    const projectControls = make('div',null,'actions');
    const chooseProject = make('button','Choose folder');
    const clearProject = make('button','Disconnect');
    const projectFiles = make('button','Files');
    const gitStatus = make('button','Git status');
    const gitDiff = make('button','Unstaged diff');
    const gitStaged = make('button','Staged diff');
    const undo = make('button','Undo last edit');
    const browser = make('div',null,'chat-project-browser');
    projectControls.append(chooseProject,clearProject,projectFiles,gitStatus,gitDiff,gitStaged,undo);
    let projectSignature='';
    async function projectAction(action, argument='') {
      try {showError('');return await pywebview.api.chat_project_view(action,argument,kind)}
      catch(err){showError(String(err));return null}
    }
    chooseProject.onclick=async()=>{
      try{
        if(await pywebview.api.chat_choose_project(kind)){
          browser.replaceChildren();await pollChat();
          return true;
        }
      }catch(err){showError(String(err))}
    };
    clearProject.onclick=async()=>{
      try{
        await pywebview.api.chat_choose_project(kind,true);
        browser.replaceChildren();mode.value='auto';await pollChat();
      }catch(err){showError(String(err))}
    };
    projectFiles.onclick=async()=>{
      const files=await projectAction('list');
      if(!files)return;
      browser.replaceChildren();
      for(const file of files){
        const button=make('button',file);
        button.onclick=async()=>{
          const content=await projectAction('read',file);
          if(content==null)return;
          const dialog=modal(file),close=make('button','Close');
          close.onclick=()=>dialog.close();
          dialog.append(make('pre',content,'chat-code'),close);
          dialog.showModal();
        };
        browser.append(button);
      }
      if(!files.length)browser.append(make('p','No supported source files.','note'));
    };
    for(const [button,action] of [[gitStatus,'status'],[gitDiff,'diff'],[gitStaged,'staged']]){
      button.onclick=async()=>{
        const content=await projectAction(action);
        if(content==null)return;
        const dialog=modal(button.textContent),close=make('button','Close');
        close.onclick=()=>dialog.close();
        dialog.append(make('pre',content||'No changes to show.','chat-code'),close);
        dialog.showModal();
      };
    }
    undo.onclick=async()=>{if(await projectAction('undo'))await pollChat()};
    search.onchange = () => {
      googleSettings.hidden = search.value !== 'google';
      searchNote.hidden = !['wikipedia','searxng'].includes(search.value);
      searchNote.textContent=search.value==='searxng'?'Search sends the current question to your SearXNG server.':'Search sends the current question to Wikipedia.';
      showError('');
    };

    const actions = make('div', null, 'actions');
    const send = make('button', null, 'chat-send');
    send.append(composerIcon(icons.up,16));
    send.setAttribute('aria-label','Send');
    const stop = make('button', 'Cancel response');
    stop.setAttribute('aria-label','Stop response');
    const retry = make('button','Regenerate');
    const status = make('div', '', 'chat-status-chip');
    const options=make('div',null,'chat-search-group');
    const composer=make('div',null,'chat-composer');
    const pasteTray=make('div',null,'chat-paste-tray');
    pasteTray.hidden=true;
    function renderPastes(){
      pasteTray.hidden=!pastedText.length;
      pasteTray.replaceChildren(...pastedText.map((text,index)=>{
        const card=make('div',null,'chat-paste-card'),title=make('strong',text.trim().split(/\r?\n/,1)[0].slice(0,90)||'Pasted text');
        const icon=make('span',null,'chat-paste-icon');
        icon.append(composerIcon('M8 4H5v3m11-3h3v3M5 17v3h3m11-3v3h-3M9 9h6m-6 4h6',17));
        const open=make('button','Show in text field ›','chat-paste-expand'),remove=make('button','×','chat-paste-remove');
        title.title=title.textContent;
        remove.setAttribute('aria-label','Remove pasted text');
        const discard=()=>{pastedText.splice(index,1);renderPastes();resizeInput()};
        remove.onclick=()=>{discard();input.focus()};
        open.onclick=()=>{input.setRangeText(text,input.selectionStart,input.selectionEnd,'end');discard();input.focus()};
        card.append(icon,title,open,remove);
        return card;
      }));
    }

    const resizeInput=()=>{input.style.height='auto';input.style.height=Math.min(160,input.scrollHeight)+'px';saveDraft();syncSend()};
    input.addEventListener('input',resizeInput);
    actions.classList.add('chat-controls');
    const primary=make('div',null,'chat-primary-group');
    stop.hidden=retry.hidden=true;
    const attachments = new Map();
    let advancedAttach;
    const attached = make('div', null, 'actions code-attachments');
    const mediaFiles=new Map(),mediaTray=make('div',null,'chat-file-tray');
    const creative=make('select'),creativeStatus=make('p','','note'),createStop=make('button','Stop generation');
    const creativeProgress=make('progress',null,'chat-creative-progress');
    creativeProgress.max=100;creativeProgress.hidden=true;
    const creativeImage=make('img');
    creativeImage.alt='Live image generation preview';
    creativeImage.hidden=true;
    creativeImage.style.cssText='max-width:100%;max-height:160px;object-fit:contain';
    creativeProgress.setAttribute('aria-label','Generation progress');
    creative.setAttribute('aria-label','Creative action');
    for(const [label,value] of [['Automatic','auto'],['Reply only','reply'],['Generate image','image'],['Text to 3D','text-to-3d'],['Image to 3D','image-to-3d'],['Generate video','video'],['Generate music','music'],['Generate speech','voice']])creative.add(new Option(label,value));
    if(coding)creative.value='reply';
    createStop.hidden=true;creativeStatus.hidden=true;
    createStop.replaceChildren(squareIcon());createStop.className='chat-send';createStop.setAttribute('aria-label','Stop generation');
    createStop.onclick=async()=>{createStop.disabled=true;creativeStatus.textContent=await pywebview.api.chat_creative_cancel(kind)};
    creative.onchange=()=>{showError('');resizeInput()};
    const addMenu=make('details',null,'chat-add-menu'),addSummary=make('summary',null,'chat-icon-button');
    addMenu.dataset.dismissMenu='';
    addSummary.append(composerIcon(icons.plus,17));
    addSummary.title='Add';addSummary.setAttribute('aria-label','Add to chat');
    const addPanel=make('div',null,'chat-model-options chat-add-panel');
    const attachMedia=make('button','Files','chat-menu-row'),addFolder=make('button','Choose project folder','chat-menu-row');
    const addProjectTools=make('button','Project tools','chat-menu-row');addProjectTools.hidden=true;
    const addCreative=make('button','Create image → 3D','chat-menu-row');
    attachMedia.prepend(composerIcon('M9 15l6-6a2 2 0 0 1 3 3l-8 8a4 4 0 0 1-6-6l9-9',15));
    addFolder.prepend(composerIcon(icons.folder,15));addCreative.prepend(composerIcon(icons.bolt,15));
    addFolder.onclick=()=>{addMenu.open=false;chooseProject.click()};
    addProjectTools.onclick=()=>{
      addMenu.open=false;
      const dialog=modal('Project tools'),close=make('button','Close');
      close.onclick=()=>dialog.close();
      dialog.append(make('p',selectedProject,'note'),projectControls,browser,close);
      dialog.showModal();
    };
    addCreative.onclick=()=>{addMenu.open=false;document.querySelector('[data-page=assistant]').click()};
    addPanel.append(make('p','Add','chat-menu-label'),attachMedia,addFolder,addProjectTools);
    if(!coding)addPanel.append(addCreative);
    addMenu.append(addSummary,addPanel);
    const reuse=make('input'),reuseLabel=make('label','Use previous attachments');
    reuse.type='checkbox';reuse.setAttribute('role','switch');reuseLabel.prepend(reuse);reuseLabel.hidden=true;
    reuseLabel.className='chat-reuse-attachments';addPanel.append(reuseLabel);
    const attachmentPreviews=new Map();
    function attachmentPreview(row){
      if(row.preview)return Promise.resolve(row.preview);
      if(!attachmentPreviews.has(row.id)&&typeof pywebview.api.chat_attachment_preview==='function'){
        if(attachmentPreviews.size>=40)attachmentPreviews.delete(attachmentPreviews.keys().next().value);
        attachmentPreviews.set(row.id,Promise.resolve(pywebview.api.chat_attachment_preview(row.id,kind))
          .then(result=>result?.preview).catch(()=>null));
      }
      return attachmentPreviews.get(row.id)||Promise.resolve(null);
    }
    function attachmentTile(row,draft=false){
      const tile=make('div',null,'chat-file');
      const clickable=!draft&&row.kind==='image';
      const face=make(clickable?'button':'div',null,'chat-file-face');
      const format=row.name.split('.').length>1?row.name.split('.').at(-1).toUpperCase().slice(0,6):'FILE';
      const type=make('span',format,'chat-file-format'),name=make('span',row.name,'chat-file-name');
      tile.title=row.name;face.append(type,name);tile.append(face);
      const showPreview=preview=>{
        if(!preview)return;
        const img=make('img');img.src=preview;img.alt='';
        face.prepend(img);face.classList.add('has-preview');
        if(row.kind==='image')face.classList.add('chat-photo-face');
      };
      if(row.preview)showPreview(row.preview);
      else if(row.kind==='video'||row.kind==='image')void attachmentPreview(row).then(showPreview);
      if(clickable){
        face.setAttribute('aria-label','Open '+row.name);
        face.onclick=async()=>{const preview=await attachmentPreview(row);if(preview)openImagePreview(preview,row.name,{attachment:row.id})};
      }
      if(draft){
        tile.dataset.fileId=row.id;
        const remove=make('button',null,'chat-file-remove');
        remove.append(composerIcon('M6 6l12 12M18 6L6 18',14));
        remove.setAttribute('aria-label','Remove '+row.name);
        remove.onclick=()=>{mediaFiles.delete(row.id);tile.remove();void pywebview.api.chat_remove_attachment(row.id,kind);syncSend()};
        tile.append(remove);
      }
      return tile;
    }
    function displayAttachment(row){
      if(mediaFiles.size>=6){void pywebview.api.chat_remove_attachment(row.id,kind);showError('Attach up to six files.');return}
      mediaTray.append(attachmentTile(row,true));mediaFiles.set(row.id,row);
      syncSend();
    }
    function receiveAttachments(result){
      for(const row of result.files||[])displayAttachment(row);
      if(result.project){mode.value='read';browser.replaceChildren()}
      if(result.errors?.length)showError(result.errors.join('\n'));
    }
    async function importFiles(list){
      for(const file of [...list].slice(0,6)){
        if(mediaFiles.size>=6){showError('Attach up to six files.');break}
        try{
          if(!file.size)throw Error('Choose a nonempty file.');
          if(file.size>12e6)throw Error('Use Add → Files for attachments over 12 MB.');
          const reader=new FileReader();
          const data=await new Promise((resolve,reject)=>{
            reader.onload=()=>resolve(reader.result.split(',',2)[1]);reader.onerror=reject;reader.readAsDataURL(file);
          });
          displayAttachment(await pywebview.api.chat_add_attachment(file.name,data,kind));
        }catch(err){showError(file.name+': '+String(err))}
      }
    }
    attachMedia.onclick=async()=>{
      addMenu.open=false;
      try{receiveAttachments(await pywebview.api.chat_pick_attachments(kind));await pollChat()}
      catch(err){showError(String(err))}
    };
    card.ondragover=event=>{if(event.dataTransfer.types.includes('Files')){event.preventDefault();card.classList.add('chat-dropping')}};
    card.ondragleave=event=>{if(!card.contains(event.relatedTarget))card.classList.remove('chat-dropping')};
    card.ondrop=event=>{
      event.preventDefault();card.classList.remove('chat-dropping');
      if(!window.studioNativeChatDrop)void importFiles(event.dataTransfer.files);
    };
    input.onpaste=event=>{
      const clip=event.clipboardData;
      if(clip?.files.length){event.preventDefault();void importFiles(clip.files);return}
      const text=clip?.getData('text/plain');
      if(!text?.trim())return;
      event.preventDefault();
      pastedText.push(text);
      renderPastes();resizeInput();
    };
    if (coding) {
      const attach = make('button', 'Attach source file');
      attach.onclick = async () => {
        try {
          showError('');
          if (attachments.size >= 4) throw new Error('Attach at most four source files.');
          const file = await pywebview.api.code_attach();
          if (!file) return;
          if ([...attachments.values()].some(existing => existing.path === file.path)) return;
          attachments.set(file.id, file);
          const remove = make('button', file.name + ' ×');
          remove.title = 'Remove ' + file.path;
          remove.onclick = () => { attachments.delete(file.id); remove.remove(); };
          attached.append(remove);
        } catch (err) { showError(String(err)); }
      };
      advancedAttach=attach;
    } else {
      const toggle=make('input');toggle.type='checkbox';toggle.setAttribute('role','switch');
      const label=make('label','Online search');label.prepend(toggle);
      toggle.onchange=()=>{search.hidden=!toggle.checked;search.value=toggle.checked?(localStorage.studioSearchProvider||'wikipedia'):'off';search.onchange()};
      search.remove(0);search.hidden=true;
      const updateSearch=search.onchange;search.onchange=()=>{if(toggle.checked)localStorage.studioSearchProvider=search.value;updateSearch()};
      options.append(label,search);
    }
    const advanced=make('details'),temperature=make('input'),sampling=make('label','Response creativity');
    temperature.type='number';temperature.min='0';temperature.max='1.5';temperature.step='.05';temperature.value=localStorage.studioChatTemperature||'.65';sampling.append(temperature);
    temperature.onchange=()=>{if(temperature.checkValidity())localStorage.studioChatTemperature=temperature.value};
    const presets=make('select'),presetLabel=make('label','Response preset'),systemPrompt=make('textarea'),systemLabel=make('label','System prompt');
    for(const name of ['Creative','Balanced','Precise','Custom'])presets.add(new Option(name,name));
    presets.value=localStorage.studioChatPreset||'Balanced';
    presets.onchange=()=>{localStorage.studioChatPreset=presets.value;const value={Creative:1,Balanced:.65,Precise:.2}[presets.value];if(value!=null){temperature.value=value;localStorage.studioChatTemperature=value}};
    temperature.onchange=()=>{if(temperature.checkValidity()){localStorage.studioChatTemperature=temperature.value;presets.value='Custom';localStorage.studioChatPreset='Custom'}};
    systemPrompt.rows=2;systemPrompt.maxLength=2000;systemPrompt.value=localStorage['studioSystemPrompt-'+kind]||'';
    systemPrompt.oninput=()=>localStorage['studioSystemPrompt-'+kind]=systemPrompt.value;
    presetLabel.append(presets);systemLabel.append(systemPrompt);for(const control of [presetLabel,sampling,systemLabel])window.studioMarkAdvanced?.(control);
    const chatSimple=()=>window.studioSimpleActive?.()===true,chatTemperature=()=>chatSimple()?0.65:Number(temperature.value),chatSystemPrompt=()=>chatSimple()?'':systemPrompt.value;
    const advancedSummary=make('summary');
    advancedSummary.append(composerIcon('M10 7h10M10 12h10M10 17h10M4 7h2M4 12h2M4 17h2',16));
    advancedSummary.title='Chat settings';advancedSummary.setAttribute('aria-label',advancedSummary.title);
    advanced.append(advancedSummary,presetLabel,sampling,systemLabel,options);
    if(!coding)advanced.append(retry);
    if(advancedAttach)advanced.append(advancedAttach);
    if(!coding)advanced.append(make('label','Creative action'),creative);
    advanced.classList.add('chat-advanced');
    advanced.dataset.dismissMenu='';
    const statusText=make('span'),rate=make('span');status.append(statusText,rate);status.setAttribute('role','status');
    const modelMenu=make('details',null,'chat-model-menu chat-inline-model-effort'),modelSummary=make('summary');
    modelMenu.dataset.dismissMenu='';
    const modelOptions=make('div',null,'chat-model-options'),reasoningPanel=make('div',null,'chat-reasoning-panel');
    const effortReadout=make('output'),effort=make('input'),effortHeader=make('div',null,'chat-reasoning-heading');
    const resetEffort=make('button',null,'chat-effort-reset'),switchModel=make('button',null,'chat-change-model'),effortTrack=make('div',null,'chat-effort-track');
    const modelName=make('span',null,'chat-current-model'),effortName=make('span',null,'chat-current-effort'),switchName=make('span');
    effort.type='range';effort.min=1;effort.max=5;effort.step=1;
    effort.value=String(Math.max(1,Number(localStorage.studioReasoningEffort)||1));
    const effortNames=['Low','Medium','High','Extra high','Ultra'],budgetNames=['Short','Standard','Detailed','Extended','Maximum'];
    const budgetLimits=[1536,3072,6144,8192,10240];
    let effortPreference=Math.min(5,Math.max(1,Number(localStorage.studioReasoningEffort)||1));
    let effortLevels=effortNames.map((label,i)=>({value:i+1,label}));
    effort.setAttribute('aria-label','Reasoning effort');
    effort.title='Uses the selected model’s reasoning settings when available.';
    resetEffort.append(composerIcon(icons.reset,14));resetEffort.setAttribute('aria-label','Reset reasoning effort');
    resetEffort.onclick=()=>{effort.value='1';effort.oninput();effort.focus()};
    effortHeader.append(effortReadout,resetEffort);
    switchModel.append(switchName,composerIcon(icons.right,11));
    switchModel.setAttribute('aria-label','Choose chat model');
    const ticks=make('div',null,'chat-effort-ticks');ticks.setAttribute('aria-hidden','true');
    const thumb=make('span',null,'chat-effort-thumb');thumb.setAttribute('aria-hidden','true');
    for(const _ of effortNames)ticks.append(make('i'));
    effort.onpointermove=event=>{
      const box=ticks.getBoundingClientRect();
      for(const [index,tick] of [...ticks.children].entries()){
        const x=box.left+(box.width-4)*index/Math.max(1,ticks.children.length-1)+2;
        tick.classList.toggle('chat-effort-tick-hover',Math.abs(event.clientX-x)<9);
      }
      const thumbBox=thumb.getBoundingClientRect();
      const center=thumbBox.left+thumbBox.width/2;
      effortTrack.classList.toggle('chat-effort-thumb-hover',Math.abs(event.clientX-center)<=thumbBox.width/2);
    };
    effort.onpointerleave=()=>{
      for(const tick of ticks.children)tick.classList.remove('chat-effort-tick-hover');
      effortTrack.classList.remove('chat-effort-thumb-hover');
    };
    const effortHelp=make('small',null,'chat-effort-help');effortHelp.hidden=true;
    effortTrack.append(ticks,effort,thumb);reasoningPanel.append(effortHeader,switchModel,effortTrack,effortHelp);
    models.hidden=true;
    const modelPanel=make('div',null,'chat-model-panel'),modelList=make('div',null,'chat-menu-rows');
    for(const option of models.options){
      const pick=make('button',null,'chat-menu-row');
      const label=make('span',option.value==='llm'?'Default':option.textContent);
      if(option.value==='llm')label.append(make('small','Built-in Qwen and local vision routing'));
      const check=composerIcon(icons.check,14);check.classList.add('chat-menu-check');
      pick.append(label,check);
      pick.dataset.model=option.value;
      pick.onclick=()=>{selectChatModel(option.value,true);modelMenu.open=false};
      modelList.append(pick);
    }
    if(!modelList.children.length)modelList.append(make('p','Install a language model in Manage Models.','note'));
    const pickerEffort=make('button',null,'chat-model-back');pickerEffort.type='button';pickerEffort.title='Back to reasoning settings';pickerEffort.setAttribute('aria-label','Reasoning settings');pickerEffort.append(composerIcon('m15 6-6 6 6 6',16));pickerEffort.onclick=()=>{showModelPanel(false);syncModel()};
    const pickerHeader=make('div',null,'chat-model-picker-header');pickerHeader.append(pickerEffort,make('p','Select model','chat-menu-label'));
    modelPanel.append(pickerHeader,models,modelList);
    modelOptions.append(reasoningPanel,modelPanel);modelMenu.append(modelSummary,modelOptions);
    const quantName=make('span',null,'chat-current-quant');quantName.hidden=true;
    modelSummary.append(modelName,quantName,effortName,composerIcon(icons.chevron,12));
    function modelEffortControl(){
      if(coding||!models.value)return {kind:'none',levels:[]};
      if(models.value==='llm')return {kind:'auto',levels:effortNames.map((label,i)=>({value:i+1,label}))};
      const info=catalogRows.find(row=>row.id===models.value);
      const native=info?.reasoning_supported===true&&Array.isArray(info.thinking_levels)
        ? info.thinking_levels.filter(row=>Number.isInteger(row?.value)&&row.value>=1&&row.value<=5&&typeof row.label==='string'&&(!museId(models.value)||row.value<=4)).sort((a,b)=>a.value-b.value):[];
      const unique=[...new Map(native.map(row=>[row.value,row])).values()];
      if(unique.length>=2)return {kind:'native',levels:unique};
      if(info?.response_effort_supported===true||info?.response_effort_supported!==false&&(['studio:assistant'].includes(models.value)||models.value.startsWith('ollama:')))
        return {kind:'budget',levels:budgetNames.map((label,i)=>({value:i+1,label,limit:Number.isInteger(info?.response_budgets?.[i])&&info.response_budgets[i]>0?info.response_budgets[i]:budgetLimits[i]}))};
      return {kind:'none',levels:[]};
    }
    const supportsReasoning=()=>modelEffortControl().levels.length>0;
    const effortRequest=()=>modelEffortControl().levels[Number(effort.value)-1]?.value||0;
    let catalogRows = [], selectedInstall = null, modelRefresh = false, installPlanning = false;
    const installStatus = make('p','','note');
    const museFamily='muse-glimmer-1.5',museLabel='Muse Glimmer 1.5';
    const museId=id=>typeof id==='string'&&id.toLowerCase().startsWith('ollama:hf.co/atomicchat/muse-glimmer-1.5-30b-uncensored-gguf:');
    const museRow=row=>row?.family===museFamily||museId(row?.id);
    const quantRows=()=>catalogRows.filter(row=>row?.family===museFamily&&typeof row.quantization==='string'&&row.quantization).sort((a,b)=>Number(Boolean(b.id))-Number(Boolean(a.id)));
    const quantId=row=>row.key||row.id||row.quantization;
    const quantReady=row=>Boolean(row?.id&&!/failed|blocked|unavailable/i.test(row.status||''));
    const quantBudget=row=>Number.isFinite(row?.vram_estimate_bytes)&&row.vram_estimate_bytes>0?'~'+(row.vram_estimate_bytes/1073741824).toFixed(1)+' GiB VRAM':'VRAM unmeasured';
    const quantBadge=row=>Number.isFinite(row?.vram_estimate_bytes)&&row.vram_estimate_bytes>0?'~'+(row.vram_estimate_bytes/1073741824).toFixed(1)+' GiB':'Unmeasured';
    const quantStatus=row=>quantReady(row)?'Installed':row.installable?'Not installed':row.status||'Unavailable';
    const activeQuant=()=>quantRows().find(row=>row.id&&row.id===models.value);
    const quantPanel=make('section',null,'chat-quant-panel'),quantLabel=make('div',null,'chat-quant-field'),quantSelect=make('select'),quantDetail=make('p',null,'chat-quant-detail'),quantFit=make('p',null,'chat-quant-detail'),quantAction=make('button',null,'chat-quant-action');
    const quantPicker=make('details',null,'chat-quant-picker'),quantSummary=make('summary',null,'chat-quant-summary'),quantSummaryName=make('span',null,'chat-quant-summary-name'),quantSummaryBudget=make('span',null,'chat-quant-vram'),quantList=make('div',null,'chat-quant-list'),quantHeader=make('div',null,'chat-quant-list-head');
    quantSummary.setAttribute('aria-label','Choose quantization');quantSummary.append(quantSummaryName,quantSummaryBudget,composerIcon(icons.chevron,12));
    quantHeader.append(make('span','Quantization'),make('span','Est. VRAM'));quantList.setAttribute('role','listbox');quantList.setAttribute('aria-label','Muse Glimmer quantizations');
    quantPicker.append(quantSummary,quantHeader,quantList);quantSelect.hidden=true;quantSelect.setAttribute('aria-hidden','true');quantSelect.tabIndex=-1;
    quantLabel.append(make('span','Quantization','chat-quant-field-label'),quantPicker,quantSelect);
    const quantRowsInMenu=()=>[...quantList.querySelectorAll('button[data-quant]')];
    quantSummary.onkeydown=event=>{if(event.key==='ArrowDown'||event.key==='ArrowUp'){event.preventDefault();quantPicker.open=true;(quantRowsInMenu().find(b=>b.getAttribute('aria-selected')==='true')||quantRowsInMenu()[0])?.focus()}else if(event.key==='Escape'&&quantPicker.open){event.preventDefault();event.stopPropagation();quantPicker.open=false;}};
    quantList.onkeydown=event=>{const items=quantRowsInMenu(),i=items.indexOf(document.activeElement);let next;if(event.key==='ArrowDown')next=Math.min(items.length-1,i+1);else if(event.key==='ArrowUp')next=Math.max(0,i-1);else if(event.key==='Home')next=0;else if(event.key==='End')next=items.length-1;else if(event.key==='Escape'){event.preventDefault();event.stopPropagation();quantPicker.open=false;quantSummary.focus();return}else return;event.preventDefault();items[next]?.focus()};
    quantPicker.addEventListener('toggle',()=>{if(quantPicker.open)quantRowsInMenu().find(b=>b.getAttribute('aria-selected')==='true')?.scrollIntoView({block:'nearest'})});
    modelMenu.addEventListener('toggle',()=>{if(!modelMenu.open)quantPicker.open=false});
    const quantDetails=make('details',null,'chat-quant-info');quantDetails.append(make('summary','Model details'),quantDetail,quantFit);
    quantAction.type='button';quantPanel.append(quantLabel,quantAction,quantDetails);quantPanel.hidden=true;
    reasoningPanel.insertBefore(quantPanel,effortTrack);
    let previewMuse=false,quantPreview='',quantSignature='';
    const gib=value=>Number.isFinite(value)&&value>0?(value/1073741824).toFixed(1)+' GiB':'';
    function syncQuantization(){
      const active=activeQuant(),familyActive=Boolean(active||museId(models.value)),rows=quantRows();
      const show=(familyActive||previewMuse)&&rows.length>0;
      quantPanel.hidden=!show;
      if(!show)return;
      const signature=JSON.stringify(rows.map(row=>[quantId(row),row.quantization,row.id,row.status]));
      if(signature!==quantSignature){
        quantSignature=signature;quantSelect.replaceChildren(...rows.map(row=>new Option(row.quantization+' · '+quantBudget(row)+' · '+quantStatus(row),quantId(row))));
        quantList.replaceChildren(...rows.map(row=>{const pick=make('button',null,'chat-quant-row'),name=make('span',null,'chat-quant-row-name');pick.type='button';pick.dataset.quant=quantId(row);pick.setAttribute('role','option');
          name.append(make('strong',row.quantization),make('small',quantStatus(row)));const badge=make('span',quantBadge(row),'chat-quant-vram');badge.title=quantBudget(row);pick.append(name,badge);
          pick.setAttribute('aria-label',row.quantization+' '+quantStatus(row)+', '+quantBudget(row));pick.onclick=()=>{quantSelect.value=quantId(row);quantSelect.dispatchEvent(new Event('change'));quantPicker.open=false;quantSummary.focus()};return pick;}));
      }
      if(!rows.some(row=>quantId(row)===quantPreview))quantPreview=active?quantId(active):quantId(rows.find(row=>quantReady(row)&&row.quantization==='Q4_K_M')||rows.find(quantReady)||rows[0]);
      quantSelect.value=quantPreview;const row=rows.find(item=>quantId(item)===quantPreview);
      if(!row)return;quantSummaryName.replaceChildren(make('strong',row.quantization),make('small',quantStatus(row)));quantSummaryBudget.textContent=quantBadge(row);quantSummaryBudget.title=quantBudget(row);for(const pick of quantRowsInMenu())pick.setAttribute('aria-selected',String(pick.dataset.quant===quantPreview));
      const weights=gib(row.weight_bytes),projector=gib(row.projector_bytes),total=gib(row.bytes),estimate=gib(row.vram_estimate_bytes);
      quantDetail.textContent=[weights?'Model weights '+weights:'',projector?'Vision projector '+projector:'',total?'Package '+total:'',estimate?'Estimated full-GPU memory '+estimate:''].filter(Boolean).join(' · ')||'Verified memory estimate unavailable.';
      quantFit.textContent=[row.fit,estimate?'Estimate includes context/projector/runtime overhead; CPU offload may use RAM and be slower.':'',row.id?'':row.status||'Not installed'].filter(Boolean).join(' ');
      quantAction.hidden=false;quantAction.disabled=false;
      if(quantReady(row)){
        quantAction.hidden=true;quantAction.onclick=null;
      }else if(row.installable){
        quantAction.textContent='Install '+row.quantization;quantAction.disabled=!!selectedInstall;
        quantAction.onclick=()=>installModel(row,quantAction);
      }else{
        quantAction.textContent=row.backend_checking||/checking/i.test(row.status||'')?'Checking Ollama…':'Unavailable';quantAction.disabled=true;quantAction.onclick=null;
      }
    }
    quantSelect.onchange=()=>{quantPreview=quantSelect.value;const row=quantRows().find(item=>quantId(item)===quantPreview);if(quantReady(row)){previewMuse=false;selectChatModel(row.id,true)}else syncQuantization();};
    const filterBar=make('div',null,'chat-model-filter'),allSearch=make('input',null,'chat-model-search'),sortModels=make('select'),filterNote=make('p',null,'chat-model-filter-note');
    allSearch.type='search';allSearch.placeholder='Search all models';allSearch.setAttribute('aria-label','Search all chat models');
    sortModels.setAttribute('aria-label','Sort chat models');
    for(const [key,label] of [['default','Sort: Default'],['size-desc','Size: Largest first'],['size-asc','Size: Smallest first'],['best','Best first (recommendations)'],['vram-desc','VRAM: Highest first'],['vram-asc','VRAM: Lowest first']])sortModels.add(new Option(label,key));
    filterNote.hidden=true;filterBar.append(allSearch,sortModels,filterNote);
    const positive=value=>Number.isFinite(value)&&value>0?value:null;
    const sizeOf=row=>positive(row?.bytes);
    const vramOf=row=>positive(row?.vram_estimate_bytes)||(sizeOf(row)?sizeOf(row)*1.2+1.5*1073741824:null);
    const sortByModel=(rows,mode)=>[...rows].sort((a,b)=>{
      if(mode==='best')return Number(!!b.featured)-Number(!!a.featured);
      const metric=mode.startsWith('vram')?vramOf:sizeOf,x=metric(a),y=metric(b);
      if(x===null||y===null)return x===y?0:x===null?1:-1;
      return mode.endsWith('desc')?y-x:x-y;
    });
    allSearch.oninput=sortModels.onchange=()=>renderModelCatalog();
    const moreModels=make('details',null,'chat-more-models');
    const moreList=make('div',null,'chat-menu-rows');
    const modelSearch=make('input',null,'chat-model-search');
    modelSearch.type='search';modelSearch.placeholder='Search downloads';
    modelSearch.setAttribute('aria-label','Search downloadable models');
    moreModels.append(make('summary','More models'),modelSearch,moreList);
    let moreLimit=8;
    const modelTip=make('div',null,'chat-model-tooltip');
    modelTip.hidden=true;modelTip.setAttribute('role','tooltip');
    modelTip.id=kind+'-model-tooltip';card.append(modelTip);
    let modelTipTimer, describedModel;
    function hideModelTip(){
      clearTimeout(modelTipTimer);modelTip.hidden=true;
      describedModel?.removeAttribute('aria-describedby');describedModel=null;
    }
    modelMenu.addEventListener('toggle',hideModelTip);
    let composerClampFrame=0;
    function clampPopup(popup){
      if(!popup.isConnected)return;
      popup.style.translate='none';
      const rect=popup.getBoundingClientRect(),margin=8;
      const x=Math.max(margin,Math.min(rect.left,innerWidth-margin-rect.width))-rect.left;
      const y=Math.max(margin,Math.min(rect.top,innerHeight-margin-rect.height))-rect.top;
      popup.style.translate=x||y?`${x}px ${y}px`:'none';
    }
    function clampModelMenu(){
      if(modelMenu.open)clampPopup(modelOptions);
      if(addMenu.open)clampPopup(addPanel);
      for(const popup of card.querySelectorAll('.chat-composer .chat-permissions-menu[open]>.chat-model-options'))clampPopup(popup);
    }
    function scheduleComposerClamp(){
      if(!card.isConnected){composerMenuObserver.disconnect();window.removeEventListener('resize',scheduleComposerClamp);return;}
      if(composerClampFrame)return;
      composerClampFrame=requestAnimationFrame(()=>{composerClampFrame=0;clampModelMenu()});
    }
    const composerMenuObserver=new ResizeObserver(scheduleComposerClamp);
    composerMenuObserver.observe(layout);composerMenuObserver.observe(modelOptions);composerMenuObserver.observe(addPanel);
    window.addEventListener('resize',scheduleComposerClamp);
    modelMenu.addEventListener('toggle',()=>{if(modelMenu.open){scheduleComposerClamp();setTimeout(scheduleComposerClamp,180)}});
    addMenu.addEventListener('toggle',()=>{if(addMenu.open){scheduleComposerClamp();setTimeout(scheduleComposerClamp,180)}});
    modelOptions.addEventListener('scroll',hideModelTip,true);
    function scheduleModelTip(item,row,target){
      hideModelTip();
      modelTipTimer=setTimeout(()=>{
        if(!item.isConnected||!modelMenu.open)return;
        const names={coding:'Coding',reasoning:'Reasoning',vision:'Image understanding',chat:'Chat',tools:'Tool use'};
        const capabilities=row.features?.map(value=>names[value]||value).join(', ');
        const weight=row.bytes/1024**3;
        const requirements=Number.isFinite(weight)&&weight>0?`${weight.toFixed(1)} GiB on disk · About ${(weight*1.2+1.5).toFixed(1)} GiB working memory`:'';
        modelTip.replaceChildren(make('strong',row.name));
        const speed=row.tokens_per_second>0?`${row.tokens_per_second} tokens/s in your last matching test`:'';
        for(const detail of [row.description||capabilities,requirements,speed,[row.status,row.fit].filter(Boolean).join(' · ')].filter(Boolean)){
          modelTip.append(make('span',detail));
        }
        modelTip.hidden=false;
        const rect=item.getBoundingClientRect(),size=modelTip.getBoundingClientRect();
        const left=rect.left-size.width-8>=8?rect.left-size.width-8:Math.min(rect.left,innerWidth-size.width-8);
        modelTip.style.left=Math.max(8,left)+'px';
        modelTip.style.top=Math.max(8,Math.min(rect.top,innerHeight-size.height-8))+'px';
        describedModel=target;target.setAttribute('aria-describedby',modelTip.id);
      },1000);
    }
    function renderModelCatalog() {
      hideModelTip();
      modelList.replaceChildren();moreList.replaceChildren();
      const available = new Set();
      const familyVariants=quantRows();
      const readyVariants=familyVariants.filter(quantReady);
      const familySortRow=()=>activeQuant()||readyVariants.find(row=>row.quantization==='Q4_K_M')||readyVariants[0]||familyVariants.find(row=>row.quantization==='Q4_K_M')||familyVariants[0];
      for(const row of readyVariants){
        const existing=Array.from(models.options).find(option=>option.value===row.id);
        if(existing)existing.textContent=museLabel+' ('+row.quantization+')';
        else models.add(new Option(museLabel+' ('+row.quantization+')',row.id));
        if(!entries.some(entry=>entry.id===row.id))entries.push({name:museLabel+' ('+row.quantization+')',id:row.id,native:true});
      }
      let familyInserted=false;
      function makeFamily(target){
        if(familyInserted||!familyVariants.length)return;familyInserted=true;
        const item=make('div',null,'chat-catalog-option');
        const button=make('button',null,'chat-menu-row');button.type='button';button.dataset.modelFamily=museFamily;
        const title=make('span',museLabel),check=composerIcon(icons.check,14);check.classList.add('chat-menu-check');
        const chosen=activeQuant();
        if(sortModels.value.startsWith('vram')||sortModels.value.startsWith('size')){
          const representative=familySortRow(),metric=sortModels.value.startsWith('vram')?vramOf(representative):sizeOf(representative);
          title.append(make('small',metric?(sortModels.value.startsWith('vram')?'~'+gib(metric)+' VRAM':gib(metric))+' · '+representative.quantization:'Size unknown','chat-model-metric'));
        }
        title.append(make('small',chosen?chosen.quantization+' selected':readyVariants.length?readyVariants.length+' installed variant'+(readyVariants.length===1?'':'s'):'Choose a quantization to install'));
        button.append(title,check);button.setAttribute('aria-pressed',String(Boolean(chosen)));
        button.onclick=()=>{
          const ready=activeQuant()||readyVariants.find(row=>row.quantization==='Q4_K_M')||readyVariants[0];
          previewMuse=!ready;quantPreview=ready?quantId(ready):'';
          if(ready)selectChatModel(ready.id,true);
          reasoningPanel.hidden=false;modelPanel.hidden=true;modelOptions.classList.add('chat-effort-menu');syncModel();quantSummary.focus();
        };
        item.append(button);target.append(item);
      }
      const makeChoice = (row, target) => {
        const item=make('div',null,'chat-catalog-option');
        const select=make('button',null,'chat-menu-row');
        const label=make('span',row.name),check=composerIcon(icons.check,14);
        check.classList.add('chat-menu-check');select.append(label,check);
        select.type='button';select.disabled=!row.id&&!row.installable||(!row.id&&(!!selectedInstall||installPlanning));
        if(row.installable&&!row.id){item.classList.add('chat-catalog-downloadable');select.onclick=()=>installModel(row,select);select.setAttribute('aria-label','Review installation for '+row.name);const detail=gib(row.bytes);if(detail)label.append(make('small',detail+' · Not installed'));}
        if(row.id){
          available.add(row.id);select.dataset.model=row.id;
          const existing=Array.from(models.options).find(option=>option.value===row.id);
          if(existing)existing.textContent=row.name;
          else models.add(new Option(row.name,row.id));
          if(!entries.some(entry=>entry.id===row.id))entries.push({name:row.name,id:row.id,native:true});
          select.onclick=()=>{selectChatModel(row.id,true);modelMenu.open=false};
        }
        if(sortModels.value.startsWith('vram')||sortModels.value.startsWith('size')){
          const vram=sortModels.value.startsWith('vram'),metric=vram?vramOf(row):sizeOf(row);
          if(row.id!=='llm')label.append(make('small',metric?(vram?'~'+gib(metric)+' VRAM':gib(metric)+' on disk'):(vram?'VRAM unknown':'Size unknown'),'chat-model-metric'));
        }else if(allSearch.value.trim()&&!row.id&&row.installable===false)label.append(make('small',row.status||'Unavailable'));
        item.append(select);
        if(row.installable){
          const install=make('button','Install','chat-model-install');
          install.setAttribute('aria-label','Install '+row.name);
          install.type='button';install.disabled=!!selectedInstall||installPlanning;
          install.onclick=()=>installModel(row,install);
          item.append(install);
        }
        item.addEventListener('pointerenter',()=>scheduleModelTip(item,row,item.querySelector(':enabled')||select));
        item.addEventListener('pointerleave',hideModelTip);
        item.addEventListener('focusin',event=>scheduleModelTip(item,row,event.target));
        item.addEventListener('focusout',hideModelTip);
        target.append(item);
      };
      const profiles=catalogRows.filter(row=>row.profile);
      for(const row of profiles)makeChoice(row,modelList);
      makeChoice({name:'Auto',id:'llm',description:'Intelligent model selection'},modelList);
      if(kind==='chat'&&!preferredModel&&profiles.some(row=>row.id==='studio:assistant'))selectChatModel('studio:assistant');
      const installed=catalogRows.filter(row=>row.id&&!row.profile&&!museRow(row));
      const otherInstalled=entries.filter(entry=>!entry.native&&entry.id!=='llm'&&!museId(entry.id)&&!installed.some(row=>row.id===entry.id));
      const query=allSearch.value.trim().toLowerCase(),sort=sortModels.value;
      filterNote.hidden=!(sort==='best'||sort.startsWith('vram'));
      filterNote.textContent=sort==='best'?'Recommended models first; other models are unranked.':'Estimated full-GPU memory, not measured VRAM.';
      if(query||sort!=='default'){
        const matches=row=>[row.name,row.key,row.id,...(row.features||[])].some(value=>typeof value==='string'&&value.toLowerCase().includes(query));
        const family=familySortRow();
        const candidates=[...installed,...otherInstalled,...connectedRows,...catalogRows.filter(row=>!row.id&&!row.profile&&!museRow(row))].filter(matches);
        if(family&&(!query||museLabel.toLowerCase().includes(query)||familyVariants.some(matches)))candidates.push({...family,name:museLabel,modelGroup:true});
        const ordered=sort==='default'?candidates:sortByModel(candidates,sort);
        modelList.append(make('p',query?'Search results':'Sorted models','chat-picker-heading'));
        for(const row of ordered)row.modelGroup?makeFamily(modelList):makeChoice(row,modelList);
        if(!ordered.length)modelList.append(make('p','No matching models','note'));
        moreModels.hidden=true;restoreModel();syncModel();return;
      }
      if(installed.length||otherInstalled.length||readyVariants.length)modelList.append(make('p','Installed','chat-picker-heading'));
      if(readyVariants.length)makeFamily(modelList);
      for(const row of [...installed,...otherInstalled])makeChoice(row,modelList);
      if(connectedRows.length)modelList.append(make('p','Connected local servers','chat-picker-heading'));
      for(const row of connectedRows)makeChoice({...row, description:'Text Chat only. Runs on a local server you connected in Backends & Repositories.'},modelList);
      const suggestions=catalogRows.filter(row=>!row.id&&!row.profile&&row.featured&&!museRow(row));
      if(suggestions.length||familyVariants.length&&!familyInserted)modelList.append(make('p','Available models','chat-picker-heading'));
      if(!familyInserted)makeFamily(modelList);
      for(const row of suggestions)makeChoice(row,modelList);

      const downloadable=catalogRows.filter(row=>!row.id&&!row.profile&&!row.featured&&!museRow(row));
      function renderDownloads(){
        moreList.replaceChildren();
        const query=modelSearch.value.trim().toLowerCase();
        const matches=downloadable.filter(row=>[row.name,row.key].some(value=>value?.toLowerCase().includes(query)));
        for(const row of matches.slice(0,moreLimit))makeChoice(row,moreList);
        if(!matches.length)moreList.append(make('p','No matching models','note'));
        if(matches.length>moreLimit){
          const show=make('button','Show more','chat-model-show-more');show.type='button';
          show.onclick=()=>{moreLimit+=8;renderDownloads()};
          moreList.append(show);
        }
      }
      moreModels.hidden=!downloadable.length;
      modelSearch.oninput=()=>{moreLimit=8;renderDownloads()};
      renderDownloads();
      restoreModel();
      syncModel();
    }
    async function readModelCatalog() {
      if(!hasModelCatalog || modelRefresh) return;
      modelRefresh=true;
      try{
        const rows=await pywebview.api.chat_model_options();
        const local=kind==='chat'&&typeof pywebview.api.chat_connected_models==='function'
          ? await pywebview.api.chat_connected_models() : [];
        if(JSON.stringify(rows)!==JSON.stringify(catalogRows)||JSON.stringify(local)!==JSON.stringify(connectedRows)){
          const active=models.value;
          const valid=new Set(local.map(row=>row.id));
          for(const option of [...models.options])if(option.value.startsWith('openai-local:')&&!valid.has(option.value))option.remove();
          if(active.startsWith('openai-local:')&&!valid.has(active)){
            showError('The connected chat model is unavailable. Choose another model or Auto before sending.');
          }
          catalogRows=rows;connectedRows=local;
          for(const option of [...models.options])if(option.dataset.pendingModel==='true'){
            const present=rows.find(row=>row.id===option.value);
            if(present){option.textContent=present.name;delete option.dataset.pendingModel;}
            else{const checking=rows.some(row=>row.backend_checking);option.textContent=checking?'Checking selected model…':'Unavailable selected model';}
          }
          renderModelCatalog();
        }
      }catch(error){installStatus.textContent=String(error)}
      finally{modelRefresh=false}
    }
    async function installModel(row, button) {
      if(selectedInstall||installPlanning)return;installPlanning=true;button.disabled=true;
      try{
        if(row.profile&&row.catalog_id==='qwen3-4b'){
          if(typeof window.reviewCatalogInstall!=='function')throw new Error('The model installation dialog is unavailable. Open Manage Models to continue.');
          const previousChoice=preferredModel;
          await window.reviewCatalogInstall({id:row.catalog_id,name:row.name},result=>{
            installStatus.textContent=String(result||'');
            if(result==='Verified installation started.'){
              selectedInstall={catalog:row.catalog_id,previousChoice};renderModelCatalog();void trackInstall();
            }
          });
          return;
        }
        const plan=await pywebview.api.chat_model_install_plan(row.key);
        const setup=plan.backend_setup?' This also installs the official Ollama '+plan.backend_setup.version+' runtime ('+(plan.backend_setup.bytes/1e9).toFixed(2)+' GB).':'';
        const update=plan.runtime_update?' This also installs Ollama '+plan.runtime_update.version+
          ' ('+(plan.runtime_update.bytes/1e9).toFixed(2)+' GB) for Creative Studio.':'';
        if((!plan.already_downloaded||update||setup)&&!await askPermission(
          'Install '+row.name+(plan.already_downloaded?'':' ('+(plan.bytes/1e9).toFixed(2)+' GB)')+'?'+setup+update))return;
        const result=await window.studioStartOllamaDownload(plan,()=>pywebview.api.chat_model_install(row.key,plan.revision,true,!!plan.backend_setup));
        installStatus.textContent=result;
        if(result==='Added to Tasks.') {
          selectedInstall={tag:plan.tag,previousChoice:preferredModel};renderModelCatalog();
          void trackInstall();
        }
      }catch(error){installStatus.textContent=String(error);showError(String(error))}
      finally{installPlanning=false;if(button.isConnected)button.disabled=!!selectedInstall}
    }
    async function trackInstall() {
      if(!selectedInstall||!card.isConnected)return;
      try {
        const task=selectedInstall.catalog?await pywebview.api.catalog_job(selectedInstall.catalog):await pywebview.api.ollama_catalog_status();
        installStatus.textContent=task.message;
        if(task.running){setTimeout(trackInstall,800);return}
        const requested=selectedInstall;
        selectedInstall=null;
        await readModelCatalog();
        if(requested.catalog?task.overall_percent===100:task.selected_tag===requested.tag){
          const id=requested.catalog?'studio:assistant':'ollama:'+requested.tag;
          if((preferredModel===requested.previousChoice||requested.catalog&&!preferredModel)&&Array.from(models.options).some(option=>option.value===id))selectChatModel(id);
        }else{showError(task.message)}
        renderModelCatalog();
      }catch(error){selectedInstall=null;installStatus.textContent=String(error);renderModelCatalog()}
    }
    if(hasModelCatalog){
      modelPanel.insertBefore(filterBar,modelList);modelPanel.append(installStatus,moreModels);
      const modelTimer=setInterval(()=>card.isConnected?void readModelCatalog():clearInterval(modelTimer),11000);
    }
    function showModelPanel(showModels){
      previewMuse=false;quantPreview=activeQuant()?quantId(activeQuant()):'';
      reasoningPanel.hidden=showModels;modelPanel.hidden=!showModels;
      modelOptions.classList.toggle('chat-effort-menu',!showModels);
    }
    modelSummary.onclick=()=>{if(!modelMenu.open){showModelPanel(chatSimple()||!supportsReasoning()&&!museId(models.value));syncModel();void readModelCatalog()}};
    switchModel.onclick=()=>{showModelPanel(true);syncModel();modelList.querySelector('[aria-pressed=true]')?.focus()};
    function syncModel(){
      const control=modelEffortControl(),reasoningSupported=control.levels.length>0;pickerEffort.hidden=!reasoningSupported&&!museId(models.value);
      const muse=museId(models.value),variant=activeQuant(),inspecting=previewMuse&&!muse;
      effortHeader.hidden=effortTrack.hidden=inspecting||!reasoningSupported;
      effortLevels=control.levels;
      const position=effortLevels.findIndex(row=>row.value===effortPreference);
      const fallback=effortLevels.findLastIndex(row=>row.value<=effortPreference);
      effortTrack.dataset.levelCount=String(effortLevels.length);effort.max=String(Math.max(1,effortLevels.length));effort.value=String(Math.max(0,position>=0?position:fallback)+1);
      if(ticks.children.length!==effortLevels.length)ticks.replaceChildren(...effortLevels.map(()=>make('i')));
      const level=effortLevels[Number(effort.value)-1],levelLabel=level?.label||'';
      const effortLabel=control.kind==='native'?'Thinking depth':control.kind==='budget'?'Response budget':'General effort';
      quantName.hidden=!muse;
      quantName.textContent=muse?(variant?.quantization||models.value.split(':').at(-1)):'';
      if(muse&&variant&&!previewMuse&&(!quantPreview||!quantRows().some(row=>quantId(row)===quantPreview)))quantPreview=quantId(variant);
      for(const pick of modelPanel.querySelectorAll('button[data-model-family]'))pick.setAttribute('aria-pressed',String(muse));
      syncQuantization();
      effortHelp.hidden=inspecting||!reasoningSupported;
      effortHelp.textContent=control.kind==='budget'
        ? 'Up to '+(level?.limit||budgetLimits[0]).toLocaleString()+' output tokens (not a promised length). Native thinking-strength control is unverified.'
        : control.kind==='native'?'These are the local engine’s verified thinking levels. Quantization is independent.'
        : 'Auto effort guides model routing and response budget when available.';
      effortHelp.title=effortHelp.textContent;
      effort.setAttribute('aria-label',effortLabel);resetEffort.setAttribute('aria-label','Reset '+effortLabel.toLowerCase());
      effortReadout.textContent=effortLabel+' · '+levelLabel;
      effortReadout.title=control.kind==='budget'?'Output budget, not native thinking depth.':'';
      effort.setAttribute('aria-valuetext',levelLabel);
      const ratio=(Number(effort.value)-Number(effort.min))/Math.max(1,Number(effort.max)-Number(effort.min));
      effortTrack.style.setProperty('--filled',ratio*100+'%');
      effortTrack.style.setProperty('--thumb-offset',(0.5-ratio)*28+'px');
      effortTrack.classList.toggle('chat-effort-minimum',effort.value===effort.min);
      for(const pick of modelPanel.querySelectorAll('button[data-model]'))pick.setAttribute('aria-pressed',String(pick.dataset.model===models.value));
      permissionName.textContent=mode.selectedOptions[0].textContent;
      permissionsSummary.dataset.mode=mode.value;
      for(const pick of permissionRows.querySelectorAll('button'))pick.setAttribute('aria-pressed',String(pick.dataset.mode===mode.value));
      const fullModelName=models.value==='llm'?(hasModelCatalog?'Auto':'Default'):models.selectedOptions[0]?.textContent||'Choose model';
      modelName.textContent=muse?'Muse Glimmer 1.5':fullModelName;
      switchName.textContent=inspecting?museLabel:muse&&models.selectedOptions[0]?.dataset.pendingModel==='true'?museLabel+' · '+(catalogRows.some(row=>row.backend_checking)?'Checking Ollama':'Choose quantization'):fullModelName;
      modelSummary.title=reasoningSupported?fullModelName+" ("+effortReadout.textContent+")":fullModelName;
      effortName.hidden=!reasoningSupported;
      effortName.textContent=levelLabel;
      modelMenu.classList.toggle('chat-ultra-effort',control.kind==='auto'&&level?.value===5||control.kind==='native'&&level?.value===5);
      modelSummary.setAttribute('aria-label',reasoningSupported?fullModelName+' · '+effortReadout.textContent:fullModelName);
      priorModel=models.value;
      if(modelMenu.open)requestAnimationFrame(clampModelMenu);
    }
    models.onchange=()=>selectChatModel(models.value,true,priorModel);
    mode.onchange=()=>{syncModel();syncSend()};
    effort.oninput=()=>{const value=effortLevels[Number(effort.value)-1]?.value;if(!value)return;effortPreference=value;localStorage.studioReasoningEffort=String(value);syncModel()};
    const permissionsMenu=make('details',null,'chat-model-menu chat-permissions-menu'),permissionsSummary=make('summary'),permissionName=make('span');
    permissionsMenu.dataset.dismissMenu='';
    permissionsSummary.append(composerIcon(icons.shield,14),permissionName,composerIcon(icons.chevron,11));
    const permissionOptions=make('div',null,'chat-model-options'),permissionRows=make('div',null,'chat-menu-rows');
    const permissionsCopy={auto:'Create new game files in Chat automatically. Review changes to existing files.',
      review:'Ask before using a project or online search.',read:'Inspect project files without proposing edits.',chat:'Use Chat and creative tools without a project.'};
    mode.hidden=true;
    for(const option of mode.options){
      const pick=make('button',null,'chat-menu-row');
      const description=make('span',option.textContent),check=composerIcon(icons.check,14);
      check.classList.add('chat-menu-check');description.append(make('small',permissionsCopy[option.value]));
      pick.append(composerIcon(option.value==='review'?icons.hand:icons.shield,15),description,check);
      pick.dataset.mode=option.value;
      pick.onclick=()=>{mode.value=option.value;mode.onchange();permissionsMenu.open=false};
      permissionRows.append(pick);
    }
    permissionOptions.append(make('p','How should project actions be approved?','chat-menu-label'),mode,permissionRows);
    permissionsMenu.append(permissionsSummary,permissionOptions);
    composerMenuObserver.observe(permissionOptions);permissionsMenu.addEventListener('toggle',()=>{if(permissionsMenu.open){scheduleComposerClamp();setTimeout(scheduleComposerClamp,180)}});
    syncModel();
    if(hasModelCatalog){renderModelCatalog();void readModelCatalog()}
    const mic=make('button','', 'chat-icon-button');
    mic.innerHTML='<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><rect x="9" y="3" width="6" height="12" rx="3"/><path d="M5 10v2a7 7 0 0 0 14 0v-2M12 19v3m-3 0h6"/></svg>';
    mic.title='Dictate a message';
    mic.setAttribute('aria-label',mic.title);
    let recorder,recordingTimer,dictating=false;
    mic.onclick=async()=>{
      if(recorder?.state==='recording'){recorder.stop();return}
      if(dictating||voice?.active)return;
      dictating=true;syncSend();
      let stream;
      try{
        if(!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder?.isTypeSupported('audio/webm;codecs=opus'))
          throw Error('Microphone recording is unavailable in this browser.');
        stream=await navigator.mediaDevices.getUserMedia({audio:true});
        if(!card.isConnected){stream.getTracks().forEach(track=>track.stop());return}
        recorder=new MediaRecorder(stream,{mimeType:'audio/webm;codecs=opus'});
        const chunks=[];
        recorder.ondataavailable=event=>{if(event.data.size)chunks.push(event.data)};
        recorder.onstop=async()=>{
          clearTimeout(recordingTimer);
          stream.getTracks().forEach(track=>track.stop());
          mic.classList.remove('recording');mic.disabled=true;
          mic.setAttribute('aria-label',mic.title);
          try{
            if(!card.isConnected)return;
            showError('Transcribing locally…');
            const reader=new FileReader();
            const data=await new Promise((resolve,reject)=>{
              reader.onload=()=>resolve(reader.result.split(',',2)[1]);reader.onerror=reject;
              reader.readAsDataURL(new Blob(chunks,{type:'audio/webm'}));
            });
            const words=await pywebview.api.chat_dictate(data);
            if(card.isConnected){input.value=[input.value.trimEnd(),words].filter(Boolean).join(' ');resizeInput();input.focus();showError('')}
          }catch(err){showError(String(err))}
          finally{dictating=false;mic.disabled=false;syncSend()}
        };
        recorder.start();
        mic.classList.add('recording');
        mic.setAttribute('aria-label','Stop recording');
        recordingTimer=setTimeout(()=>{if(recorder.state==='recording')recorder.stop()},55000);
      }catch(err){stream?.getTracks().forEach(track=>track.stop());dictating=false;syncSend();showError(String(err))}
    };
    const voiceButton=make('button',null,'chat-send chat-voice-button');
    voiceButton.hidden=true;
    const voicePanel=make('div',null,'chat-voice-panel'),voiceStatus=make('strong'),voiceText=make('p'),
      voiceHint=make('p','Speech is processed locally.','note'),voiceClose=make('button','Close'),
      voiceInterrupt=make('button','Interrupt and speak'),voiceControls=make('div',null,'chat-voice-controls');
    voicePanel.hidden=true;voicePanel.setAttribute('aria-label','Voice conversation');
    voiceInterrupt.hidden=true;voiceControls.append(voiceInterrupt,voiceClose);
    voiceStatus.setAttribute('role','status');voicePanel.append(voiceStatus,voiceControls,voiceText,voiceHint);
    const composerLeft=make('div',null,'chat-composer-left');
    composerLeft.append(addMenu,permissionsMenu);
    mode.setAttribute('title','Agent permissions');
    primary.append(modelMenu,mic,voiceButton,send,createStop);
    actions.prepend(composerLeft);actions.append(primary);
    toolbar.append(advanced);
    if(coding)toolbar.append(sidebarToggle);

    const chatTabs=window.mountChatTabs?.({layout,toolbar,make,projectAction,fileActions:projectFileActions,
      artifactAction:(request,action)=>pywebview.api.chat_export_project_artifact(request,action,kind),
      projectKind:()=>selectedProject?kind:null,askWeb:(question,provider)=>{
        if(busy||submitting){showError('Wait for the current task to finish before asking Chat to search.');return}
        voice?.end();void submit(false,question,provider);
      }});
    toolbar.append(systemStatus);

    const timeline=make('nav',null,'chat-timeline');timeline.setAttribute('aria-label','Conversation timeline');
    const rail=make('div',null,'chat-timeline-rail'),timelinePreview=make('div',null,'chat-timeline-preview'),
      timelineTitle=make('strong'),timelineReply=make('span');
    timelinePreview.hidden=true;timelinePreview.setAttribute('aria-hidden','true');
    timelinePreview.append(timelineTitle,timelineReply);timeline.append(rail,timelinePreview);
    timeline.hidden=true;card.append(timeline);
    let timelineSignature='',timelineTurns=[],timelineTicks=[],currentTick=-1,hoverTick=-1,timelineFrame=0;

    function showTimelinePreview(index){
      if(index===hoverTick)return;
      const nearby=center=>center<0?[]:Array.from({length:7},(_,offset)=>center+offset-3);
      for(const position of new Set([...nearby(hoverTick),...nearby(index)])){
        const tick=timelineTicks[position];if(!tick)continue;
        const distance=index<0?Infinity:Math.abs(index-position);
        if(distance<=3)tick.dataset.distance=distance;else delete tick.dataset.distance;
      }
      hoverTick=index;
      timelinePreview.hidden=index<0;
      if(index<0)return;
      const {message,answer}=timelineTurns[index],anchor=timelineTicks[index].getBoundingClientRect();
      const track=timeline.getBoundingClientRect(),bounds=messages.getBoundingClientRect();
      timelineTitle.textContent=message.content||'Attachment';
      timelineReply.textContent=answer?.content?.slice(0,240)||'';
      timelinePreview.style.maxWidth=Math.max(100,bounds.right-track.left-40)+'px';
      const height=timelinePreview.offsetHeight,center=anchor.top+anchor.height/2;
      timelinePreview.style.top=Math.max(bounds.top+4-track.top,Math.min(center-height/2,bounds.bottom-height-4)-track.top)+'px';
    }
    rail.onpointerover=event=>{
      const tick=event.target.closest('.chat-timeline-tick');
      if(tick)showTimelinePreview(Number(tick.dataset.position));
    };
    rail.onpointerleave=()=>showTimelinePreview(-1);
    rail.onfocusin=event=>{
      if(event.target.matches('.chat-timeline-tick:focus-visible'))showTimelinePreview(Number(event.target.dataset.position));
    };
    rail.onfocusout=event=>{if(!rail.contains(event.relatedTarget))showTimelinePreview(-1)};

    function syncTimelineScroll(){
      if(timelineFrame)return;
      timelineFrame=requestAnimationFrame(()=>{
        timelineFrame=0;if(timeline.hidden||!timelineTicks.length)return;
        const viewport=messages.getBoundingClientRect();
        let lo=0,hi=timelineTurns.length-1;
        if(atLatest())lo=hi;
        else while(lo<hi){
          const middle=Math.ceil((lo+hi)/2);
          const turn=messages.querySelector(`[data-turn-index="${timelineTurns[middle].index}"]`);
          if(turn&&turn.getBoundingClientRect().top<=viewport.top+viewport.height*.25)lo=middle;
          else hi=middle-1;
        }
        if(currentTick===lo)return;
        timelineTicks[currentTick]?.removeAttribute('aria-current');
        currentTick=lo;timelineTicks[lo].setAttribute('aria-current','location');
      });
    }
    messages.addEventListener('scroll',syncTimelineScroll,{passive:true});
    function updateTimeline(state){
      const turns=state.messages.map((message,index)=>({message,index})).filter(row=>row.message.role==='user');
      const signature=JSON.stringify([state.active,turns.map(row=>row.message.content),state.messages.at(-1)?.content]);
      if(timelineSignature===signature)return;
      timelineSignature=signature;timeline.hidden=turns.length<2;
      showTimelinePreview(-1);currentTick=-1;
      timelineTurns=turns.map((row,position)=>({...row,answer:state.messages.slice(row.index+1,turns[position+1]?.index)
        .find(message=>message.role==='assistant')})).slice(-35);
      timelineTicks=timelineTurns.map(({message,index},position)=>{
        const tick=make('button',null,'chat-timeline-tick');
        tick.dataset.position=position;tick.setAttribute('aria-label','Jump to '+(message.content||'attachment').slice(0,70));
        tick.onclick=()=>{
          const turn=messages.querySelector(`[data-turn-index="${index}"]`);
          if(turn)messages.scrollTo({top:messages.scrollTop+turn.getBoundingClientRect().top-messages.getBoundingClientRect().top,
            behavior:matchMedia('(prefers-reduced-motion: reduce)').matches||document.body.classList.contains('reduce-motion')?'auto':'smooth'});
        };
        return tick;
      });
      rail.replaceChildren(...timelineTicks);
    }
    const workspaceBar=make('div',null,'chat-workspace-bar'),workspacePick=make('button','Choose project');
    const workspaceName=make('span','Choose project'),computer=make('span');
    workspaceBar.hidden=true;
    workspacePick.replaceChildren(composerIcon(icons.folder,15),workspaceName);
    computer.append(composerIcon(icons.computer,16),'This computer');
    workspacePick.onclick=()=>chooseProject.click();
    workspaceBar.append(computer,workspacePick);
    const loadMeter=make('progress',null,'chat-loading-meter'),loadCopy=make('button','Copy error');
    loadMeter.max=100;loadMeter.setAttribute('aria-label','Model progress');loadMeter.hidden=loadCopy.hidden=true;
    status.classList.add('chat-loading-footer');status.append(stop,studioProgressTrack(loadMeter,4),loadCopy);status.hidden=true;
    composer.append(jump,queueHolder,mediaTray,pasteTray,input,actions,voicePanel,creativeImage,creativeStatus,studioProgressTrack(creativeProgress,6),attached,googleSettings,searchNote,error);
    card.append(messages,workspaceBar,composer,status);
    let designJob=null;
    window.mountDesignLoop?.({kind,card,menu:addPanel,input,modal,chooseProject,model:()=>models.value,
      project:()=>selectedProject,attachments:()=>[...mediaFiles.keys()],effort:()=>effortRequest(),
      onState:state=>{designJob=state;void pollChat()}});
    send.disabled=true;

    function modal(title) {
      const dialog = make('dialog', null, 'studio-dialog chat-dialog');
      const heading = make('h2', title);
      heading.id = 'chat-dialog-title';
      dialog.setAttribute('aria-labelledby', heading.id);
      dialog.append(heading);
      layout.append(dialog);
      dialog.addEventListener('close', () => dialog.remove(), { once: true });
      return dialog;
    }

    function askPermission(description){
      return new Promise(resolve=>{
        const dialog=modal('Approve this action?'),controls=make('div',null,'actions');
        const cancel=make('button','Cancel'),allow=make('button','Allow once','primary');
        cancel.autofocus=true;
        cancel.onclick=()=>dialog.close();allow.onclick=()=>dialog.close('allow');
        controls.append(cancel,allow);dialog.append(make('p',description),controls);
        dialog.addEventListener('close',()=>resolve(dialog.returnValue==='allow'),{once:true});
        dialog.showModal();
      });
    }

    const generationActions=['image','text-to-3d','image-to-3d','video','music','voice'];
    const defaultFields=[
      ['image','Image','image'],['image-to-3d','Image to 3D','mesh'],['text-to-3d','Text to 3D','mesh'],
      ['video','Video','media'],['voice','Voice','media'],['music','Music','media'],['vision','Vision','media'],['transcription','Transcription','media'],
    ];
    const defaultModel=(action,key)=>localStorage.getItem('chatModelDefault:'+action+':'+key)||'';
    const chatTextureOptions=action=>({
      use_hi3d:studioHi3dEnabled('chat-'+action),
      use_ultratex:localStorage.getItem('studio-use-ultratex-chat-'+action)==='true',
      ...studioSupraTexSettings(),
      use_supratex:localStorage.getItem('studio-use-supratex-chat-'+action)==='true',
      texture_front:Number(localStorage.studioTextureFront||0),texture_matte:localStorage.studioTextureMatte!=='false',
      ultratex_backend:localStorage.getItem('studioUltraTexBackend')==='standard'?'standard':'gguf'
    });
    const modelSettingKey=(action,model)=>'chat-model-settings:'+action+':'+(model||'auto');
    function savedModelSettings(action,model){
      try{return JSON.parse(localStorage.getItem(modelSettingKey(action,model))||'{}')||{}}
      catch{return {}}
    }
    function modelGenerationOptions(action,model){
      return {...savedModelSettings(action,''),...savedModelSettings(action,model),...(['image-to-3d','text-to-3d'].includes(action)?chatTextureOptions(action):{})};
    }
    function openModelSettings(action,title,model,modelName){
      const settings=modal(title+' model settings');
      settings.append(make('p',modelName,'note'));
      const previous=savedModelSettings(action,model),fields={};
      const field=(name,caption,control)=>{
        const label=make('label',caption);
        control.setAttribute('aria-label',caption);label.append(control);settings.append(label);
        fields[name]=control;
      };
      if(['image','image-to-3d','text-to-3d','video','music'].includes(action)){
        const preset=make('select');
        for(const value of ['Fast','Balanced','Quality'])preset.add(new Option(value,value));
        preset.value=previous.preset||'Balanced';
        field('preset','Quality preset',preset);
      }
      if(action==='music'&&(!model||model==='music')){
        const duration=make('input');duration.type='number';duration.min=10;duration.max=180;
        duration.value=previous.music_duration||10;
        field('music_duration','Duration in seconds',duration);
      }
      if(action==='voice'&&(!model||model==='voice_breeze')){
        const strength=make('input');strength.type='number';strength.min=.1;strength.max=10;strength.step=.1;
        strength.value=previous.breeze_cfg||1;
        field('breeze_cfg','Breeze guidance strength',strength);
      }
      if(action==='vision'){
        const focus=make('input');focus.maxLength=400;focus.value=previous.focus||'';
        field('focus','What to look for in attachments',focus);
      }
      if(!Object.keys(fields).length)settings.append(make('p','This model has no additional settings in Chat.','note'));
      const actions=make('div',null,'actions'),close=make('button','Close');
      close.onclick=()=>settings.close();actions.append(close);
      if(Object.keys(fields).length){
        const save=make('button','Save settings','primary');
        save.onclick=()=>{
          if(!Object.values(fields).every(control=>control.reportValidity()))return;
          const values=Object.fromEntries(Object.entries(fields).map(([key,control])=>[key,control.type==='number'?Number(control.value):control.value]));
          localStorage.setItem(modelSettingKey(action,model),JSON.stringify(values));settings.close();
        };
        actions.append(save);
      }
      settings.append(actions);settings.showModal();
    }
    async function loadModelDefaults(){
      defaultsPanel.replaceChildren(make('p','Loading installed models…','note'));
      const rows=await Promise.allSettled(defaultFields.map(([action])=>pywebview.api.chat_generation_choices(action)));
      defaultsPanel.replaceChildren();
      defaultFields.forEach(([action,title,key],index)=>{
        const label=make('label',title),select=make('select');
        const result=rows[index],choices=result.status==='fulfilled'?result.value[key]||[]:[];
        select.setAttribute('aria-label',title+' default model');
        select.add(new Option(choices.length?'Auto':'No installed models',''));
        for(const row of choices)select.add(new Option(row.name,row.id));
        select.value=choices.some(row=>row.id===defaultModel(action,key))?defaultModel(action,key):'';
        select.disabled=!choices.length;
        select.onchange=()=>localStorage.setItem('chatModelDefault:'+action+':'+key,select.value);
        label.append(select);
        const edit=make('button','Settings','chat-default-model-settings');
        edit.setAttribute('aria-label',title+' model settings');
        edit.onclick=()=>openModelSettings(action,title,select.value,select.selectedOptions[0]?.text||'Auto');
        defaultsPanel.append(label,edit);
        if(['image-to-3d','text-to-3d'].includes(action)&&window.ultratexControls)
          defaultsPanel.append(window.ultratexControls({simple:true,compact:true,scope:'chat-'+action}).element);
      });
    }
    let pendingNarration=null;
    const elapsedLabel=seconds=>{
      const whole=Math.max(0,Math.floor(seconds));
      return 'Elapsed '+Math.floor(whole/60)+':'+String(whole%60).padStart(2,'0');
    };
    let creativeStarted=0,creativeFinished=0,creativeConversation=null;
    function spokenScript(reply){
      const marked=reply.match(/<script>([\s\S]*?)<\/script>/i);
      const body=marked?marked[1]:reply;
      return body.split(/\r?\n/).filter(line=>{
        const text=line.trim().replace(/^[#*\[ ]+|[\]* ]+$/g,'');
        return !/^(?:[-_*]{3,}|```.*|(?:video|youtube) script\b.*|script(?:\s*[:–-].*)?|(?:would you like|do you want|let me know|also,? here is the voice)\b.*)$/i.test(text);
      }).join('\n').trim();
    }
    async function narrateScript(request,state,reply){
      try{
        const script=spokenScript(reply);
        if(!script)throw Error('Chat did not return a script to narrate.');
        const choices=(await pywebview.api.chat_generation_choices('voice')).media||[];
        const model=choices.find(row=>row.id===defaultModel('voice','media'))||choices[0];
        if(!model)throw Error('Install a compatible voice model in Manage Models to narrate the script.');
        let ticket=null;
        if(model.reference_required){
          const started=performance.now();
          showGenerationMessage('Preparing the attached voice reference… · '+elapsedLabel(0));
          const preferred=defaultModel('transcription','media');
          let reference=await pywebview.api.chat_use_voice_attachment(request.id,kind,preferred,state.active);
          while(reference?.running&&card.isConnected){
            showGenerationMessage('Transcribing attached reference… · '+elapsedLabel((performance.now()-started)/1000));
            await new Promise(resolve=>setTimeout(resolve,700));
            reference=await pywebview.api.chat_voice_reference_status(reference.ticket,kind);
          }
          if(!reference?.ready)throw Error(reference?.message||'The attached voice reference could not be transcribed.');
          ticket=reference.ticket;
        }
        if(!card.isConnected)return;
        const current=await pywebview.api.chat_status(kind);
        if(current.active!==state.active||current.running||current.messages.at(-1)?.content!==reply)return;
        const result=await pywebview.api.chat_creative_start('voice',script,null,kind,null,null,null,model.id,ticket,'',modelGenerationOptions('voice',model.id));
        if(result==='Added to Tasks.')void pollChat();else showGenerationMessage(result);
      }catch(error){showError(String(error))}
    }
    let autoCreationPending=false,autoCreationTurn='',renderedIdeas=[];
    async function populateGenerationPicker(picker,action,requested,onGenerate,initialSpeech='',automatic=false){
      const choices=await pywebview.api.chat_generation_choices(action,requested||null);
      if(!picker.isConnected)return;
        const start=make('button','Generate','primary');
        picker.classList.add('chat-generation-picker');
        const fields={};
        let voiceConfig=null;
        const named=String(requested||'').trim();
        const namedMatches=choices.requested_matches||{};
        if(named&&!Object.values(namedMatches).some(rows=>rows.length)){
          picker.append(make('p',named+' is not installed or compatible with this action. Check Manage Models or ask for another model.','note'));return;
        }
        if(named)automatic=false;
        const syncStart=()=>{start.disabled=Object.values(fields).some(field=>!field.value)||!!voiceConfig&&!voiceConfig.ready()};
        for(const key of action==='text-to-3d'?['image','mesh']:action==='image'?['image']:action==='image-to-3d'?['mesh']:['media']){
          const title=key==='image'?'Image model':key==='mesh'?'3D model':({video:'Video model',music:'Music model',voice:'Voice model'})[action];
          const label=make('label',title),select=make('select');
          select.setAttribute('aria-label',title);
          const matching=Array.isArray(namedMatches[key])?namedMatches[key]:[];
          const rows=(choices[key]||[]).filter(row=>!matching.length||matching.includes(row.id));
          select.add(new Option(rows.length?'Select a model':'No installed models',''));
          for(const row of rows)select.add(new Option(row.name+(row.group?' · '+row.group:''),row.id));
          if(matching.length===1)select.value=matching[0];
          if(matching.length>1)select.options[0].text='Choose a '+named+' variant';
          if(automatic&&!select.value){
            const fallback=defaultModel(key==='image'?'image':action,key);
            select.value=rows.find(row=>row.id===fallback)?.id||rows[0]?.id||'';
          }
          select.disabled=!rows.length;select.onchange=syncStart;
          fields[key]=select;label.append(select);if(!automatic||!select.value)picker.append(label);
          if(!rows.length)picker.append(make('p','Install a compatible '+title.toLowerCase()+' in Manage Models.','note'));
        }
        if(action==='voice')voiceConfig=mountVoiceConfiguration(picker,fields.media,choices.media||[],initialSpeech,syncStart);
        syncStart();
        start.onclick=async()=>{
          start.disabled=true;
          try{await onGenerate({...Object.fromEntries(Object.entries(fields).map(([key,field])=>[key,field.value])),...voiceConfig?.selection()})}
          catch(error){showError(String(error))}finally{syncStart()}
        };
        picker.append(start);
        if(automatic&&action!=='voice'&&!start.disabled){
          picker.textContent='Starting generation…';
          await start.onclick();
        }
    }
    function mountVoiceConfiguration(picker,select,rows,initialSpeech,syncStart){
      const group=make('div',null,'chat-voice-generation'),reference=make('div'),label=make('label','What do you want the voice to say?'),
        words=make('textarea'),choose=make('button','Choose reference voice'),status=make('p','','note'),
        progress=make('progress',null,'chat-voice-transcription-progress'),delivery=make('div'),
        transcriptionLabel=make('label','Transcription model'),transcription=make('select'),
        emotionLabel=make('label','Emotion'),emotion=make('select'),notesLabel=make('label','Delivery notes'),notes=make('textarea'),
        limitation=make('p','Emotion and delivery notes are only available with models that support voice directions.','note');
      status.setAttribute('role','status');words.rows=3;words.maxLength=2000;words.value=initialSpeech;
      words.setAttribute('aria-label','Words to speak');words.oninput=syncStart;
      progress.hidden=true;progress.setAttribute('aria-label','Reference transcription progress');
      for(const value of ['Default','Happy','Excited','Calm','Warm','Sad','Angry','Serious'])
        emotion.add(new Option(value,value==='Default'?'':value));
      notes.rows=2;notes.maxLength=800;notes.placeholder='Excited at the beginning, happy at the end';
      emotionLabel.append(emotion);notesLabel.append(notes);delivery.append(emotionLabel,notesLabel,limitation);
      transcription.setAttribute('aria-label','Transcription model');
      transcription.add(new Option('Auto',''));
      transcriptionLabel.append(transcription);
      label.append(words);reference.append(transcriptionLabel,make('p','Choose a reference voice recording.'),choose,status,studioProgressTrack(progress,6));
      group.append(reference,label,delivery);picker.append(group);
      let clip=null,working=false;
      const needsReference=()=>rows.some(row=>row.id===select.value&&row.reference_required);
      const supportsDelivery=()=>rows.some(row=>row.id===select.value&&row.supports_delivery);
      function updateDelivery(){
        delivery.hidden=label.hidden;limitation.hidden=supportsDelivery();
        emotion.disabled=notes.disabled=!supportsDelivery();
      }
      function update(){
        reference.hidden=!needsReference();
        label.hidden=!select.value||(needsReference()&&!clip?.ready);
        progress.hidden=!clip?.running;
        studioLoadingText(status,clip?.running);
        updateDelivery();
        choose.disabled=transcription.disabled=working;select.disabled=working||!rows.length;
        syncStart();
      }
      select.onchange=()=>{clip=null;status.textContent='';update();if(!label.hidden)words.focus()};
      transcription.onchange=()=>{
        if(clip){clip=null;status.textContent='Choose the reference recording again to use this transcription model.';}
        update();
      };
      void Promise.resolve().then(()=>pywebview.api.chat_generation_choices('transcription')).then(choices=>{
        if(!picker.isConnected)return;
        const models=(choices.media||[]).filter(row=>['whisper-tiny-en','faster-whisper-turbo'].includes(row.id));
        for(const model of models)transcription.add(new Option(model.name,model.id));
        const preferred=defaultModel('transcription','media');
        if(!working&&models.some(row=>row.id===preferred))transcription.value=preferred;
      }).catch(()=>{});
      choose.onclick=async()=>{
        let started=0;
        working=true;clip=null;status.textContent='';update();
        try{
          clip=await pywebview.api.chat_pick_voice_reference(kind,transcription.value);
          started=performance.now();
          while(picker.isConnected&&clip?.running){
            status.textContent='Transcribing… '+clip.name+' · '+elapsedLabel((performance.now()-started)/1000);
            update();
            await new Promise(resolve=>setTimeout(resolve,500));
            if(!picker.isConnected)return;
            clip=await pywebview.api.chat_voice_reference_status(clip.ticket,kind);
          }
          if(clip)status.textContent=(clip.ready?'Reference transcribed · '+clip.name:clip.message)+' · '+elapsedLabel((performance.now()-started)/1000);
        }catch(error){clip=null;status.textContent=String(error)}
        finally{working=false;update();if(picker.isConnected&&!label.hidden)words.focus()}
      };
      reference.hidden=!needsReference();label.hidden=!select.value||needsReference();
      updateDelivery();
      return {ready:()=>!working&&!!words.value.trim()&&(!needsReference()||!!clip?.ready),
              selection:()=>({text:words.value.trim(),voiceReference:needsReference()?clip?.ticket:null,
                voiceInstruction:supportsDelivery()?[emotion.value?'Overall emotion: '+emotion.value+'.':'',notes.value.trim()].filter(Boolean).join(' '):''})};
    }
    async function chooseGenerationModels(action,requested=null,initialSpeech=''){
      if(!generationActions.includes(action))return {};
      return new Promise((resolve,reject)=>{
        const picker=modal('Choose generation models'),cancel=make('button','Cancel');let selection=null;
        cancel.onclick=()=>picker.close();picker.append(cancel);
        picker.addEventListener('close',()=>resolve(selection),{once:true});picker.showModal();
        populateGenerationPicker(picker,action,requested,value=>{selection=value;picker.close()},initialSpeech,true).catch(error=>{reject(error);picker.close()});
      });
    }

    function openImagePreview(url,name,source){
      const viewer=modal(name),stage=make('div',null,'chat-image-stage'),image=make('img'),controls=make('div',null,'chat-image-zoom');
      viewer.classList.add('chat-lightbox','chat-image-lightbox');
      image.src=url;image.alt=name;
      const close=make('button','×','chat-lightbox-close');
      close.setAttribute('aria-label','Close preview');close.onclick=()=>viewer.close();
      const icon=composerIcon('M12 3v12m-4-4 4 4 4-4M4 17v4h16v-4',16);
      const save=url.startsWith('generated/')?studioSaveButton(url,name,showError,icon):make('a');
      save.classList.add('chat-image-download');
      if(save.tagName==='A'){save.setAttribute('aria-label','Download image');save.href=url;save.download=name;save.append(icon)}
      const minus=make('button','−'),plus=make('button','+'),reset=make('button','100%');
      minus.setAttribute('aria-label','Zoom out');plus.setAttribute('aria-label','Zoom in');reset.setAttribute('aria-label','Reset image zoom');
      let zoom=100,offsetX=0,offsetY=0,drag=null;
      const update=()=>{
        image.style.transform=`translate(${offsetX}px,${offsetY}px) scale(${zoom/100})`;
        image.classList.toggle('zoomed',zoom>100);reset.textContent=zoom+'%';
        minus.disabled=zoom<=25;plus.disabled=zoom>=300;
      };
      function changeZoom(value){zoom=Math.max(25,Math.min(300,value));if(zoom<=100){offsetX=0;offsetY=0}update()}
      minus.onclick=()=>changeZoom(zoom-25);plus.onclick=()=>changeZoom(zoom+25);reset.onclick=()=>changeZoom(100);
      image.ondragstart=event=>event.preventDefault();
      image.onpointerdown=event=>{
        if(zoom<=100||event.button!==0)return;
        image.setPointerCapture(event.pointerId);drag={x:event.clientX-offsetX,y:event.clientY-offsetY};
      };
      image.onpointermove=event=>{
        if(!drag)return;
        const maxX=image.clientWidth*(zoom/100-1)/2,maxY=image.clientHeight*(zoom/100-1)/2;
        offsetX=Math.max(-maxX,Math.min(maxX,event.clientX-drag.x));
        offsetY=Math.max(-maxY,Math.min(maxY,event.clientY-drag.y));update();
      };
      image.onlostpointercapture=()=>{drag=null};
      stage.onclick=event=>{if(event.target===stage)viewer.close()};
      controls.append(minus,reset,plus);
      if(source&&typeof pywebview.api.chat_image_action==='function'){
        const conversation=renderedThread;
        const editor=queued=>studioChatImageEditor({url,name,source,kind,conversation,
          preferred:defaultModel('image','image'),queued});
        const edit=make('button','Edit image');
        edit.onclick=()=>{
          viewer.close();
          const dialog=modal('Edit '+name),done=make('button','Close editor');
          dialog.classList.add('chat-image-editor-dialog');done.onclick=()=>dialog.close();
          dialog.append(editor(()=>{dialog.close();void pollChat()}),done);
          dialog.showModal();
        };
        controls.append(edit);
        if(source.url){
          const open=make('button','Open file');
          open.onclick=()=>pywebview.api.chat_open_generated(source.url).catch(error=>{open.title=String(error);open.textContent='Could not open file'});
          controls.append(open);
        }
        if(chatTabs){
          const side=make('button','Open in side panel');
          side.onclick=()=>{viewer.close();chatTabs.openImage(source.attachment||source.url,name,editor(()=>void pollChat()))};
          controls.append(side);
        }
      }
      stage.append(image);viewer.append(stage,controls,save,close);viewer.showModal();update();
    }

    function artifactPreview(asset){
      const image=asset.kind==='Image';
      const open=make('button',null,'chat-artifact-preview');
      open.setAttribute('aria-label',(image?'Enlarge image ':'Open interactive 3D model ')+asset.name);
      if(image){
        const thumbnail=make('img',null,'chat-image-preview');
        thumbnail.src=asset.url;thumbnail.alt=asset.name;thumbnail.loading='lazy';open.append(thumbnail);
      }else{
        const preview=studioViewer(asset.url);
        preview.removeAttribute('camera-controls');
        if(localStorage['studio-ui-motion']!=='true'&&!matchMedia('(prefers-reduced-motion: reduce)').matches){
          preview.setAttribute('auto-rotate','');preview.setAttribute('auto-rotate-delay','0');
          preview.setAttribute('rotation-per-second','22deg');
        }
        preview.tabIndex=-1;preview.alt=asset.name;open.append(preview);
      }
      open.onclick=()=>{
        if(image){openImagePreview(asset.url,asset.name,{url:asset.url});return}
        const lightbox=modal(asset.name),close=make('button','×','chat-lightbox-close');
        close.setAttribute('aria-label','Close preview');close.onclick=()=>lightbox.close();
        lightbox.classList.add('chat-lightbox');
        const editModel=studioModelEditButton(null,asset.url);editModel.onclick=()=>{lightbox.close();window.openModelEditorFor(null,asset.url)};
        lightbox.append(studioViewer(asset.url),editModel,close);
        
        lightbox.showModal();
      };
      return open;
    }

    function changedFiles(change,proposal=null,receipt=null){
      const card=make('details',null,'chat-changed-files');
      const count=change.files.length, created=change.files.filter(file=>file.created||file.diff?.startsWith('--- /dev/null')).length;
      const undone=change.undone||change.status==='undone',applied=change.status==='applied'&&!undone;
      const stage=undone?'restored':applied?'changed':proposal?'proposed':change.status==='proposed'?'proposed (not applied)':'recorded';
      const title=`${count} ${count===1?'file':'files'} ${stage}`+(created?` · ${created} new`:'');
      card.append(make('summary',title));
      const listed=change.files.map(file=>file.path).filter(Boolean);
      card.append(make('p',listed.slice(0,3).join(', ')+(listed.length>3?` +${listed.length-3} more`:''),'note'));
      if(proposal){
        card.open=true;
        const review=make('button','Review proposed files');
        review.type='button';
        review.onclick=event=>{event.preventDefault();card.open=true;card.querySelector('details summary')?.focus()};
        card.querySelector('summary').append(review);
      }
      const verified=applied&&receipt&&change.files.some(file=>file.artifact_verified);
      const actions=make('div',null,'actions'),feedback=make('p',null,'note');
      feedback.setAttribute('role','status');
      const exportButton=(label,action,filePath=null)=>{
        const button=make('button',label);
        button.type='button';
        button.onclick=async()=>{
          button.disabled=true;
          try{const result=await pywebview.api.chat_export_project_artifact({...receipt,path:filePath},action,kind);if(result)feedback.textContent=result}
          catch(error){feedback.textContent=String(error)}
          finally{button.disabled=false}
        };
        return button;
      };
      if(verified){
        card.open=false;
        if(change.files.every(file=>file.artifact_verified))actions.append(exportButton('Save files as ZIP','zip'));
        card.append(actions);
      }
      for(const file of change.files){
        const row=make('details'),summary=make('summary'),name=make('span',file.path,'chat-changed-path');
        name.title=file.path;
        summary.append(composerIcon('M6 3h8l4 4v14H6ZM14 3v5h4',16),name);
        if(file.created)summary.append(make('span','New','chat-changed-new'));
        if(file.added)summary.append(make('span','+'+file.added,'chat-diff-added'));
        if(file.removed)summary.append(make('span','−'+file.removed,'chat-diff-removed'));
        summary.append(composerIcon(icons.chevron,12));
        row.append(summary,make('pre',file.diff,'chat-code'));
        if(verified&&file.artifact_verified){
          const artifact=make('div',null,'actions');
          const size=file.bytes>=1024?(file.bytes/1024).toFixed(1)+' KB':file.bytes+' B';
          const label=make(chatTabs?'button':'span',file.path,'chat-artifact-open');
          if(chatTabs){
            label.type='button';label.title='Preview '+file.path;
            label.onclick=()=>chatTabs.openArtifact({...receipt,path:file.path,bytes:file.bytes});
          }
          artifact.append(label,make('span',size,'note'),exportButton('Save '+file.path.split('/').at(-1),'save',file.path));
          card.append(artifact);
        }

        card.append(row);
      }
      if(proposal){
        card.append(make('p','These files are proposals. Nothing has been applied.','note'));
        const apply=make('button','Apply reviewed files','primary');
        apply.type='button';
        apply.onclick=async()=>{
          apply.disabled=true;
          try{if(await projectAction('apply',proposal.ticket))await pollChat()}
          finally{apply.disabled=false}
        };
        card.append(apply);
      }
      if(verified){
        const wrap=make('div',null,'chat-project-attachment');
        const folder=exportButton('Open project folder','folder',change.files.every(file=>file.artifact_verified)?null:change.files.find(file=>file.artifact_verified).path);
        folder.className='chat-project-folder-card';
        folder.setAttribute('aria-label','Open project folder in File Explorer');
        folder.title=selectedProject||'Open project folder';
        const description=make('span',null,'chat-project-folder-text');
        description.append(make('strong',selectedProject?.split(/[\\/]/).pop()||'Project folder'),make('small',count+' saved '+(count===1?'file':'files')+' · Open in File Explorer'));
        folder.replaceChildren(composerIcon('M3 5h7l2 3h9v11H3Z',24),description,composerIcon(icons.chevron,16));
        wrap.append(folder,feedback,card);
        return wrap;
      }
      return card;
    }

    function projectFileActions(path){
      const buttons=make('div',null,'actions');
      const add=(label,action)=>{
        const button=make('button',label);button.onclick=()=>projectAction(action,path);buttons.append(button);
      };
      if(/\.html?$/i.test(path))add('Open in browser','open_game');
      else add('Open file','open_file');
      add('Open containing folder','open_folder');
      return buttons;
    }


    function deleteChat(chat) {
      if(messageQueue?.list('chat:'+chat.id).length){showError('Open this chat and remove its queued messages before deleting the conversation.');return;}
      return changeChat(async()=>{
        const result=await pywebview.api.chat_delete(chat.id,kind);
        if(!result.startsWith('Stop')){
          if(draftKey===draftPrefix+'chat:'+chat.id)draftKey=null;
          try{localStorage.removeItem(draftPrefix+'chat:'+chat.id);localStorage.removeItem(draftPrefix+'chat:'+chat.id+':pastes')}catch{}
        }
        return result;
      });
    }

    function reviewCode(replacement) {
      if (!attachments.size) { showError('Attach the target source file before reviewing a replacement.'); return; }
      const dialog = modal('Review file changes');
      const target = make('select');
      target.setAttribute('aria-label', 'File to update');
      target.add(new Option('Choose a file', ''));
      for (const file of attachments.values()) target.add(new Option(file.path, file.id));
      const diff = make('pre', null, 'chat-code');
      const note = make('p', null, 'note');
      const apply = make('button', 'Apply changes', 'primary');
      const cancel = make('button', 'Cancel');
      const controls = make('div', null, 'actions');
      let ticket;
      let revision = 0;
      apply.disabled = true;
      cancel.onclick = () => dialog.close();
      target.onchange = async () => {
        const pending = ++revision;
        ticket = null;
        apply.disabled = true;
        diff.textContent = '';
        note.textContent = '';
        if (!target.value) return;
        try {
          const review = await pywebview.api.code_review(target.value, replacement);
          if (pending !== revision) return;
          diff.textContent = review.diff;
          ticket = review.ticket;
          apply.disabled = false;
        } catch (err) { if (pending === revision) note.textContent = String(err); }
      };
      apply.onclick = async () => {
        apply.disabled = target.disabled = true;
        try {
          showError(await pywebview.api.code_apply(ticket));
          dialog.close();
        } catch (err) {
          note.textContent = String(err);
          target.disabled = false;
          ticket = null;
        }
      };
      controls.append(cancel, apply);
      dialog.append(make('p', 'Review the diff before replacing the selected file.'), target, diff, note, controls);
      dialog.showModal();
      if (attachments.size === 1) {
        target.value = attachments.keys().next().value;
        target.onchange();
      }
    }

    function webLink(text,url){
      const anchor=make('a',text);
      anchor.href=url;anchor.target='_blank';anchor.rel='noopener noreferrer';
      anchor.onclick=async event=>{
        if(typeof pywebview.api.chat_open_web_url!=='function')return;
        event.preventDefault();
        try{await pywebview.api.chat_open_web_url(url)}catch(error){showError(String(error))}
      };
      return anchor;
    }

    function renderAnswer(bubble, message) {
      if (message.role !== 'assistant') {
        if (message.attachments?.length) bubble.append(make('p', message.attachments.join(' · '), 'note'));
        if(message.media?.length){
          const files=make('div',null,'chat-file-tray');
          for(const row of message.media)files.append(attachmentTile(row));
          bubble.append(files);
        }
        if(message.content)bubble.append(make('div',message.content,'chat-user-text'));
        return;
      }
      if(message.artifact?.url?.startsWith('generated/')){
        const asset=message.artifact;
        if(asset.kind==='Image'||asset.kind==='3D model')bubble.append(artifactPreview(asset));
        if(asset.kind==='Audio'){const audio=make('audio');audio.controls=true;audio.src=asset.url;bubble.append(audio)}
        if(asset.kind==='Video'){const video=make('video');video.controls=true;video.preload='metadata';video.src=asset.url;video.style.maxWidth='100%';bubble.append(video)}
        const open=make('a','Open '+asset.name);open.href=asset.url;
        open.onclick=async event=>{
          if(typeof pywebview.api.chat_open_generated!=='function')return;
          event.preventDefault();
          try{await pywebview.api.chat_open_generated(asset.url)}catch(error){showError(String(error))}
        };
        const save=studioSaveButton(asset.url,asset.name,showError);
        const assetActions=make('div',null,'actions');
        assetActions.append(open,save);
        bubble.append(make('p','Model: '+asset.model,'note'),assetActions);
      }
      const parts = message.content.split(/^```[^\n]*\n([\s\S]*?)^```[ \t]*$/gm);
      for (let index = 0; index < parts.length; index++) {
        if (index % 2) {
          const block = make('pre', null, 'chat-code');
          const code=make('code');
          const tokens=parts[index].split(/(\b(?:def|class|return|import|from|for|if|else|while|function|const|let|export|await|async|true|false|null|None)\b)/g);
          tokens.forEach((token,i)=>code.append(i%2?make('span',token,'syntax-keyword'):document.createTextNode(token)));
          block.append(code);
          const copy=make('button','Copy code');copy.onclick=()=>navigator.clipboard.writeText(parts[index]).then(()=>copy.textContent='Copied').catch(err=>showError(String(err)));
          bubble.append(copy,block);
          if (coding && !message.partial) {
            const review = make('button', 'Review as file replacement');
            review.onclick = () => reviewCode(parts[index]);
            bubble.append(review);
          }
          continue;
        }
        for(const line of parts[index].split('\n')){
          const heading=line.match(/^(#{1,4}) +(.+)$/),bullet=line.match(/^([-*]|[0-9]+\.) +(.+)$/);
          const section=make(heading?'h'+Math.min(6,heading[1].length+2):'div',null,bullet?'chat-md-item':null);
          if(bullet)section.append(document.createTextNode((bullet[1].endsWith('.')?bullet[1]:'•')+' '));
          for(const token of (heading?.[2]||bullet?.[2]||line).split(/(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\(https?:[^ )]+\)|https?:\/\/[^\s<>()]+)/gi)){
            const link=token.match(/^\[([^\]]+)\]\((https?:[^ )]+)\)$/i);
            if(link)section.append(webLink(link[1],link[2]));
            else if(/^https?:\/\//i.test(token)){
              const url=token.replace(/[.,!?;:]+$/,'');
              section.append(webLink(url,url),document.createTextNode(token.slice(url.length)));
            }
            else if(token.startsWith('**')&&token.endsWith('**')&&token.length>4)section.append(make('strong',token.slice(2,-2)));
            else if(token.startsWith('`')&&token.endsWith('`')&&token.length>2)section.append(make('code',token.slice(1,-1)));
            else section.append(document.createTextNode(token));
          }
          bubble.append(section);
        }
      }
    }
    let active = null;
    let busy = false;
    let submitting = false;
    let responseRunning = false;
    let responsePaused = false, interruptingToSend = false;
    const designPauseAvailable=()=>['Running','Pausing','Paused'].includes(designJob?.status);
    const voice=!coding&&typeof pywebview.api.chat_speak_reply==='function'&&typeof pywebview.api.chat_dictate==='function'?
      window.createVoiceConversation?.({api:pywebview.api,kind,panel:voicePanel,status:voiceStatus,
        transcript:voiceText,subtitle:voiceHint,interruptButton:voiceInterrupt,busy:()=>busy||dictating,submit:words=>submit(false,words),
        refresh:syncSend,sync:()=>pollChat()}):null;
    voiceButton.onclick=()=>voice?.toggle();
    voiceClose.onclick=()=>voice?.end();
    voiceInterrupt.onclick=()=>voice?.interrupt();
    const sendingOverVoice=()=>responseRunning&&voice?.speaking&&!!(input.value.trim()||pastedText.length);
    const hasQueueDraft=()=>!!input.value.trim()||!!pastedText.length;
    const queueActive=()=>messageQueue&&queueScope&&messageQueue.list(queueScope).length>0;
    const queueShouldCapture=()=>messageQueue&&queueScope&&(busy||queueActive());
    function queueScopeFor(state){return state.active?'chat:'+state.active:'new:'+(state.project_id||'general');}
    function queueReviewPending(){
      const last=queueState?.messages?.at(-1);
      return !!(queueState?.proposal||last?.role==='assistant'&&(last.creation&&last.creation.action!=='await-description'||last.studio_control?.action==='studio-job'));
    }
    function discardQueuedMedia(row){
      for(const item of row?.mediaRows||[])void Promise.resolve(pywebview.api.chat_remove_attachment(item.id,kind)).catch(()=>{});
    }
    function renderQueue(){
      if(!messageQueue||!queueScope)return;
      window.studioMessageQueue.render(queueHolder,messageQueue,queueScope,{blocked:!busy&&queueReviewPending(),
        remove:row=>{discardQueuedMedia(messageQueue.remove(queueScope,row.id));},
        steer:async row=>{
          const scope=queueScope;
          if(!busy&&queueReviewPending()){
            if(!await askPermission('The previous result still needs review. Send this queued instruction next without applying any unapproved changes?'))return;
            if(queueScope!==scope)return;
            queueReviewOverride=row.id;
          }
          if(messageQueue.steer(scope,row.id))scheduleQueuePump();
        }});
    }
    function captureQueuedDraft(){
      if(!queueScope||!messageQueue)return;
      const text=[input.value,...pastedText].filter(Boolean).join('\n\n');
      if(!text.trim()){showError('Enter the text for your queued message.');return;}
      if(text.length>200000&&Array.from(text).length>200000){showError('Chat supports up to 200,000 characters per message. Split the text into separate messages.');return;}
      if(!chatSimple()&&!temperature.reportValidity())return;
      const model=models.value,visionModel=defaultModel('vision','media'),mediaRows=[...mediaFiles.values()];
      try{
        messageQueue.enqueue(queueScope,{text,model,modelLabel:models.selectedOptions[0]?.textContent||model,
          effort:supportsReasoning()?effortRequest():0,mode:mode.value,creativeMode:creative.value,
          provider:search.hidden?'off':search.value,temperature:chatTemperature(),systemPrompt:chatSystemPrompt(),
          selectedProject,visionModel,visionFocus:savedModelSettings('vision',visionModel).focus||'',
          reuse:reuse.checked,sourceIds:[...attachments.keys()],mediaRows,attachmentCount:attachments.size+mediaRows.length,
          bytes:mediaRows.reduce((sum,row)=>sum+(Number(row.size??row.bytes)||0),0),
          modelSwitch:pendingModelSwitch?.id===model?pendingModelSwitch:null});
      }catch(error){showError(String(error));return;}
      // Move draft references into the queued snapshot, not the discard API.
      // The next draft may attach its own files without resending these.
      input.value='';pastedText=[];renderPastes();mediaFiles.clear();mediaTray.replaceChildren();
      attachments.clear();attached.replaceChildren();reuse.checked=false;resizeInput();showError('');
      scheduleQueuePump();
    }
    function scheduleQueuePump(){
      if(queuePumpScheduled||!messageQueue||!queueScope)return;
      queuePumpScheduled=true;
      setTimeout(async()=>{
        queuePumpScheduled=false;
        if(!card.isConnected||polling||busy||submitting||changingConversation||queueNarrating||pendingNarration?.armed||voice?.active||!queueState||!messageQueue.canDispatch(queueScope))return;
        const scope=queueScope,row=messageQueue.head(scope);
        if(queueReviewPending()&&queueReviewOverride!==row.id){renderQueue();return;}
        if(queueScopeFor(queueState)!==scope)return;
        if(row.selectedProject!==selectedProject){messageQueue.hold(scope,'The project changed. Select the original project before retrying this message.');return;}
        queueReviewOverride=null;
        await messageQueue.dispatch(scope,async current=>{
          const fresh=await pywebview.api.chat_status(kind);
          if(!card.isConnected||queueScope!==scope||queueScopeFor(fresh)!==scope||fresh.project!==current.selectedProject)
            return {note:'The chat or project changed. Open the intended chat and retry.'};
          if(fresh.running||fresh.creative?.running||designPauseAvailable()||['Queued','Stopping'].includes(designJob?.status))
            return {defer:true};
          // submit executes the original model/attachment permissions and picker flow.
          const result=await submit(false,null,null,false,current);
          if(['Added to Tasks.','Chat replied.','Choose generation models.'].includes(result)){
            discardQueuedMedia(current);return true;
          }
          return {note:typeof result==='string'?result:'Send not confirmed. Check the conversation before retrying.'};
        });
        void pollChat();
      },0);
    }
    if(messageQueue)messageQueue.changed=()=>{if(card.isConnected){renderQueue();syncSend();}};

    function syncSend(){
      const hasDraft=!!input.value.trim()||!!pastedText.length||creative.value==='voice'||(creative.value==='image-to-3d'&&[...mediaFiles.values()].some(row=>row.kind==='image'));
      voiceButton.hidden=!voice||busy||hasDraft||submitting||dictating;
      const voiceMode=voice?.active?'End voice conversation':'Start voice conversation';
      if(voiceButton.getAttribute('aria-label')!==voiceMode){
        voiceButton.setAttribute('aria-label',voiceMode);voiceButton.title=voiceMode;
        voiceButton.replaceChildren(voice?.active?squareIcon():composerIcon('M4 10v4m4-7v10m4-14v18m4-14v10m4-7v4',18));
      }
      const queueDraft=!!queueShouldCapture()&&hasQueueDraft();
      send.hidden=!queueDraft&&!(responseRunning||designPauseAvailable())&&(busy||(!hasDraft&&!voiceButton.hidden));
      const sendMode=queueDraft?'Queue message':responseRunning&&!sendingOverVoice()?(responsePaused?'Resume response':'Pause response'):
        designPauseAvailable()?(designJob.status==='Running'?'Pause design loop':'Resume design loop'):'Send';
      if(send.getAttribute('aria-label')!==sendMode){
        send.setAttribute('aria-label',sendMode);send.title=sendMode;
        const pausing=sendMode.startsWith('Pause');
        const graphic=pausing?squareIcon():composerIcon(sendMode.startsWith('Resume')?'M8 5l12 7-12 7z':icons.up,16);
        if(sendMode.startsWith('Resume'))graphic.setAttribute('fill','currentColor');
        send.replaceChildren(graphic);
      }
      if(interruptingToSend||submitting||changingConversation){send.disabled=true;return;}
      if(queueDraft){send.disabled=false;return;}
      if(responseRunning||designPauseAvailable()){send.disabled=false;return}
      send.disabled=busy||submitting||!hasDraft;
    }
    let historySignature = null;
    function projectEditor(existing=null){
      const dialog=modal(existing?'Project settings':'Create project');
      dialog.classList.add('chat-project-dialog');
      const close=make('button','×','chat-icon-button chat-project-close');close.setAttribute('aria-label','Close project settings');
      const name=make('input');name.value=existing?.name||'';name.placeholder='Project name';name.maxLength=80;
      const label=make('label','Project name');label.append(name);
      let folder=existing?.folder||null;
      const area=make('div',null,'chat-project-folder'),location=make('p',folder||'Add a folder on this computer');
      const pick=make('button',folder?'Change folder':'Add'),remove=make('button','Remove folder');
      pick.prepend(composerIcon(icons.folder,15));remove.hidden=!folder;
      const updateFolder=()=>{location.textContent=folder||'Add a folder on this computer';remove.hidden=!folder};
      const notice=make('p','','note');
      pick.onclick=async()=>{
        try{const selected=await pywebview.api.chat_pick_project_folder();if(selected){folder=selected;updateFolder()}}
        catch(err){notice.textContent=String(err)}
      };
      remove.onclick=()=>{folder=null;updateFolder()};
      area.append(location,pick,remove);
      const controls=make('div',null,'actions'),cancel=make('button','Cancel'),save=make('button',existing?'Save changes':'Create project','primary');
      save.disabled=!name.value.trim();name.oninput=()=>{save.disabled=!name.value.trim()};
      close.onclick=cancel.onclick=()=>dialog.close();
      save.onclick=async()=>{
        save.disabled=true;
        try{
          const result=await pywebview.api.chat_named_project('save',existing?.id||null,name.value.trim(),folder,kind);
          if(result!=='Ready'){notice.textContent=result;return}
          dialog.close();mode.value='auto';await changeChat(async()=>result);
        }catch(err){notice.textContent=String(err)}
        finally{save.disabled=!name.value.trim()}
      };
      name.onkeydown=event=>{if(event.key==='Enter'&&!save.disabled)save.click()};
      controls.append(cancel,save);
      dialog.append(close,label,make('h3','Source folder'),area,notice,controls);dialog.showModal();name.focus();
    }

    function renderProjects(projects,state,chatRows){
      const section=make('section',null,'chat-project-list'),heading=make('div',null,'chat-project-list-heading');
      const add=make('button',null,'chat-icon-button');add.append(composerIcon(icons.plus,15));
      add.title='New project';add.setAttribute('aria-label',add.title);add.disabled=busy;add.onclick=()=>projectEditor();
      heading.append(make('h3','Projects','chat-list-label'),add);section.append(heading);
      const openProject=item=>{mode.value='auto';return changeChat(()=>pywebview.api.chat_named_project('open',item.id,null,null,kind))};
      for(const item of projects){
        const selected=item.id===state.project_id,row=make('div',null,'chat-history-row');
        const open=make('button',null,'chat-history-title');open.append(composerIcon(icons.folder,15),make('span',item.name));
        open.setAttribute('aria-current',String(selected));open.title=item.name;open.onclick=()=>openProject(item);open.disabled=busy;
        const menu=make('details',null,'chat-project-menu'),summary=make('summary','⋯','chat-icon-button'),panel=make('div',null,'chat-model-options');
        menu.dataset.dismissMenu='';summary.setAttribute('aria-label','Project options for '+item.name);
        const options=[
          [item.pinned?'Unpin project':'Pin project',()=>changeChat(()=>pywebview.api.chat_named_project('pin',item.id,null,null,kind),false)],
          ['Project settings',()=>projectEditor(item)],['New local chat',()=>openProject(item)],
          ['Remove project',()=>{
            const dialog=modal('Remove '+item.name+'?'),cancel=make('button','Cancel'),remove=make('button','Remove project','chat-danger');
            cancel.onclick=()=>dialog.close();remove.onclick=()=>{dialog.close();changeChat(()=>pywebview.api.chat_named_project('remove',item.id,null,null,kind),false)};
            dialog.append(make('p','Chat will forget this project. Its transcripts and source files stay on this PC.'),cancel,remove);dialog.showModal();
          }]
        ];
        for(const [text,run] of options){
          const button=make('button',text,'chat-menu-row');button.disabled=busy;button.onclick=()=>{menu.open=false;run()};panel.append(button);
        }
        menu.append(summary,panel);row.append(open,menu);section.append(row);
        if(selected){
          const nested=make('div',null,'chat-project-chats');
          for(const chat of chatRows.filter(chat=>chat.project_id===item.id))nested.append(renderHistoryRow(chat));
          section.append(nested);
        }
      }
      return section;
    }

    async function refreshHistory(state) {
      active = state.active;
      busy = state.running;
      newChat.disabled = busy;
      const chats = await pywebview.api.chat_list(kind);
      const projects=typeof pywebview.api.chat_projects==='function'?await pywebview.api.chat_projects(kind):[];
      if (!card.isConnected) return;
      const signature = JSON.stringify([chats,projects,state.project_id,active,busy,recentSort]);
      if (signature === historySignature) return;
      historySignature = signature;
      chatList.replaceChildren();
      threadTitle.textContent=(chats.find(chat=>chat.id===active)?.title||projects.find(project=>project.id===state.project_id)?.name||(coding?'New coding chat':'New chat'))+(state.shared_phone?' · Shared with phone (local text)':'');
      if (!chats.length) chatList.append(make('strong','No saved chats yet'),make('p','Send a message to start your first conversation.','note'));
      const loose=chats.filter(chat=>!chat.project_id),pinned=loose.filter(chat=>chat.pinned),recent=loose.filter(chat=>!chat.pinned);
      if(recentSort==='oldest')recent.reverse();
      if(recentSort==='title')recent.sort((left,right)=>left.title.localeCompare(right.title));
      const group=(label,rows)=>{
        const section=make('details',null,'chat-history-group');
        section.open=!closedHistoryGroups.has(label);
        section.addEventListener('toggle',()=>{if(section.open)closedHistoryGroups.delete(label);else closedHistoryGroups.add(label)});
        section.append(make('summary',label,'chat-list-label'),...rows.map(renderHistoryRow));return section;
      };
      if(pinned.length)chatList.append(group('Pinned',pinned));
      chatList.append(renderProjects(projects,state,chats));
      const recents=make('section',null,'chat-recents'),controls=make('div',null,'chat-recents-controls');
      const filters=make('details',null,'chat-recents-filter'),filterButton=make('summary',null,'chat-icon-button'),
        sortOptions=make('div',null,'chat-model-options'),compose=make('button',null,'chat-icon-button');
      filters.dataset.dismissMenu='';
      filterButton.append(composerIcon('M4 7h8m4 0h4M4 17h4m4 0h8M14 5v4m-4 6v4',15));
      filterButton.setAttribute('aria-label','Sort recent chats');filterButton.title='Sort recent chats';
      for(const [value,label] of [['recent','Most recent'],['oldest','Oldest first'],['title','By title']]){
        const choice=make('button',label,'chat-menu-row');choice.setAttribute('aria-pressed',String(recentSort===value));
        choice.onclick=()=>{recentSort=value;void refreshHistory(state)};sortOptions.append(choice);
      }
      filters.append(filterButton,sortOptions);
      compose.append(composerIcon('M11 4H4v16h16v-7M14 5l5 5M9 15l2-5 7-7 3 3-7 7Z',14));
      compose.setAttribute('aria-label','Start a new chat');compose.title='New chat';compose.disabled=busy;compose.onclick=()=>newChat.click();
      controls.append(filters,compose);recents.append(group('Recents',recent),controls);chatList.append(recents);
      historySearch.oninput();
    }
    const closedHistoryGroups=new Set();let recentSort='recent',nextPhoneHistoryCheck=0;
    function renderHistoryRow(chat){
        const row = make('div', null, 'chat-history-row');
        row.dataset.chatTitle=chat.title.toLowerCase();
        const open = make('button',chat.title,'chat-history-title');
        open.title = chat.title;
        open.setAttribute('aria-current', chat.id === active ? 'true' : 'false');
        open.disabled = busy;
        if(chat.source==='phone'){open.title=chat.title+' · Shared with phone';open.onclick=()=>changeChat(()=>pywebview.api.chat_select(chat.id,kind));row.append(open);return row;}
        open.onclick = () => changeChat(() => pywebview.api.chat_select(chat.id, kind));
        const more = make('button', '⋯', 'chat-history-more');
        more.title = 'Chat options';
        more.setAttribute('aria-label', 'Options for ' + chat.title);
        more.disabled = busy;
        const menu = make('div', null, 'chat-history-menu');
        menu.id = 'chat-menu-' + chat.id;
        menu.setAttribute('popover', 'auto');
        more.setAttribute('popovertarget', menu.id);
        const remove = make('button', 'Delete', 'chat-danger');
        remove.onclick = () => { menu.hidePopover(); void deleteChat(chat); };
        menu.addEventListener('beforetoggle', event => {
          if (event.newState !== 'open') return;
          const rect = more.getBoundingClientRect();
          const width=Math.min(156,window.innerWidth-16),height=108;
          menu.style.left=Math.max(8,Math.min(rect.right-width,window.innerWidth-width-8))+'px';
          menu.style.top=Math.max(8,rect.bottom+height+12>window.innerHeight?rect.top-height-6:rect.bottom+6)+'px';
        });
        const rename=make('button','Rename'),pin=make('button',chat.pinned?'Unpin':'Pin');
        rename.onclick=()=>{
          menu.hidePopover();
          const dialog=modal('Rename chat'),field=make('input'),save=make('button','Save','primary'),cancel=make('button','Cancel');
          field.value=chat.title;field.maxLength=80;field.setAttribute('aria-label','Chat title');
          cancel.onclick=()=>dialog.close();
          save.onclick=()=>{if(!field.value.trim())return;dialog.close();historySignature=null;changeChat(()=>pywebview.api.chat_organize(chat.id,field.value,null,kind),false)};
          dialog.append(field,cancel,save);dialog.showModal();field.select();
        };
        const togglePin=()=>{historySignature=null;changeChat(()=>pywebview.api.chat_organize(chat.id,null,!chat.pinned,kind),false)};
        pin.onclick=()=>{menu.hidePopover();togglePin()};
        const quickPin=make('button',null,'chat-history-pin');quickPin.disabled=busy;
        quickPin.append(composerIcon('M15.5 3.5 20.5 8.5 17.5 9.5 15 12v4l-3 1-5-5 1-3h4l2.5-2.5 1-3ZM10 15l-6 6',14));
        quickPin.title=(chat.pinned?'Unpin ':'Pin ')+chat.title;quickPin.setAttribute('aria-label',quickPin.title);quickPin.onclick=togglePin;
        for(const [button,path] of [[rename,'M12 20h8M4 15l10-10 4 4L8 19H4v-4Z'],[pin,'M15.5 3.5l5 5-3 1L15 12v4l-3 1-5-5 1-3h4l2.5-2.5 1-3ZM10 15l-6 6'],[remove,'M4 7h16M9 7V4h6v3m3 0-1 13H7L6 7m4 4v5m4-5v5']]){
          button.prepend(composerIcon(path,14));
        }
        menu.append(rename,pin,remove);
        if(busy&&chat.id===active){
          const spinner=make('span',null,'chat-recents-spinner');spinner.setAttribute('role','status');spinner.setAttribute('aria-label','Chat working');row.append(spinner);
        }
        row.append(open, quickPin, more, menu);
        return row;
    }
    async function changeChat(action, clearDraft = true) {
      if(submitting||messageQueue?.inFlight||conversationModelPending){showError('Wait for the current message or model selection to finish.');return;}
      changingConversation=true;
      syncSend();
      voice?.end();
      showError('');
      try {
        const result = await action();
        if (result.startsWith('Stop')) { showError(result); return; }
        if (clearDraft) {
          attachments.clear();
          attached.replaceChildren();
          for(const id of mediaFiles.keys())void pywebview.api.chat_remove_attachment(id,kind);
          mediaFiles.clear();mediaTray.replaceChildren();reuse.checked=false;
        }
        sidebarState = '';
        await pollChat();
        input.focus();
        return true;
      } catch (err) {
        showError(String(err));
      } finally {changingConversation=false;syncSend();scheduleQueuePump()}
    }
    newChat.onclick = () => {
      if(queueScope?.startsWith('new:')&&messageQueue?.list(queueScope).length){showError('Send or delete queued messages in this unsaved chat before creating another.');return;}
      mode.value='auto';syncModel();
      changeChat(async()=>{const result=await pywebview.api.chat_clear(kind);if(result==='Ready'){notices.clearDraft();if(selectedProject)await pywebview.api.chat_choose_project(kind,true)}return result});
    };
    newTask.onclick=()=>{
      if(queueScope?.startsWith('new:')&&messageQueue?.list(queueScope).length){showError('Send or delete queued messages in this unsaved chat before creating another.');return;}
      mode.value='read';
      syncModel();
      changeChat(async()=>{const result=await pywebview.api.chat_clear(kind);if(result==='Ready')notices.clearDraft();return result});
    };
    stop.onclick = async () => {stop.disabled=true;statusText.textContent=await pywebview.api.chat_cancel(kind)};
    function showGenerationMessage(message) {
      const section = [
        [/^Install an Image Studio model/, 'image'],
        [/^Install (Pixal3D|a single-view Image to 3D)/, 'three'],
        [/^Install ACE-Step/, 'music'],
        [/^Install Qwen voice/, 'voice'],
        [/^Install a local language model/, 'chat'],
      ].find(([pattern]) => pattern.test(message));
      if(section && window.openRecommendedModels) void window.openRecommendedModels([section[1]],{only:section[1]==='chat'});
      else showError(message);
    }

    async function submit(regenerate=false, spoken=null, requestedProvider=null, edited=false, queued=null) {
      if(submitting)return;
      showError('');
      try {
        if(busy||(!queued&&!chatSimple()&&!temperature.reportValidity()))return;
        submitting=true;
        if(conversationModelPending||!queued&&models.selectedOptions[0]?.dataset.pendingModel==='true'){submitting=false;showError('Choose an installed model or Auto before sending.');syncSend();return;}
        const submittedModel=queued?.model??models.value,submittedEffort=queued?.effort??(supportsReasoning()?effortRequest():0);
        const submittedMode=queued?.mode??mode.value,submittedCreative=queued?.creativeMode??creative.value;
        const submittedSourceIds=queued?.sourceIds??[...attachments.keys()],submittedMediaRows=queued?.mediaRows??[...mediaFiles.values()];
        const submittedTemperature=queued?.temperature??chatTemperature(),submittedSystemPrompt=queued?.systemPrompt??chatSystemPrompt();
        const submittedReuse=queued?.reuse??reuse.checked,submittedVision=queued?.visionModel??defaultModel('vision','media');
        const submittedFocus=queued?.visionFocus??(savedModelSettings('vision',submittedVision).focus||'');
        const switchForTurn=queued?queued.modelSwitch:(!regenerate&&!edited&&pendingModelSwitch?.id===submittedModel?pendingModelSwitch:null);
        if(spoken===null&&!queued)voice?.end();
        syncSend();
        const typed=input.value, sentPastes=spoken===null&&!regenerate?[...pastedText]:[];
        const draftAtSend=queued?.text??spoken??[typed,...sentPastes].filter(Boolean).join('\n\n');
        const clearSentDraft=()=>{
          if(queued||spoken!==null||regenerate)return;
          if(input.value===typed)input.value='';
          if(sentPastes.every((text,index)=>pastedText[index]===text))pastedText.splice(0,sentPastes.length);
          renderPastes();
        };
        if(!regenerate&&draftAtSend.length>200000&&Array.from(draftAtSend).length>200000){showError('Chat supports up to 200,000 characters per message. Split the text into separate messages.');return}

        if(!regenerate&&selectedProject&&/\b(?:move|relocate)\b.{0,65}\b(?:it|game|project|folder)\b.{0,65}\b(?:drive|disk|folder|location|[a-z]:[\\/])/i.test(draftAtSend)){
          const moved=await pywebview.api.chat_move_game_project(kind);
          if(moved){
            clearSentDraft();
            resizeInput();await pollChat();showError('Project moved to '+moved.project);return 'Chat replied.';
          }
          return;
        }
        const makeGame=!regenerate&&/^\s*(?:(?:can|could|would|will) you\s+)?(?:please\s+)?(?:make|build|create|develop|code|write|generate|implement)\s+(?:(?:me|for me|a|an|the|my|our|new|small|simple|basic|roblox|godot|unity|3d|2d|video)\s+)*game\b/i.test(draftAtSend)
          && !/\b(?:how (?:do|can|would) (?:i|you)|teach me|explain how)\b/i.test(draftAtSend);
        if(makeGame&&submittedCreative==='auto'&&['auto','review'].includes(submittedMode)&&!selectedProject&&!submittedModel.startsWith('openai-local:')){
          const created=await pywebview.api.chat_create_game_project(kind);
          selectedProject=created.project;
        }
        if(!regenerate&&!['reply','auto'].includes(submittedCreative)){
          const action=submittedCreative,referencePrompt=manualIdeaPrompt(draftAtSend,renderedIdeas,action);
          if(referencePrompt.question){showError(referencePrompt.question);return}
          const selection=await chooseGenerationModels(action,referencePrompt.requested||null,action==='voice'?draftAtSend:'');
          if(!selection)return;
          const image=submittedMediaRows.find(row=>row.kind==='image');
          const args=[action,selection.text??referencePrompt.prompt,image?.id||null,kind,selection.mesh||null,null,selection.image||null,selection.media||null];
          if(action==='voice')args.push(selection.voiceReference,selection.voiceInstruction);
          const generationOptions=modelGenerationOptions(action,selection.mesh||selection.image||selection.media);
          if(action==='image-to-3d'&&['blip512','blip1024'].includes(selection.mesh)){
            if(!confirm('BLIP-3D is restricted to non-commercial use. Confirm non-commercial use for this generation?'))return;
            generationOptions.noncommercial_confirmed=true;
          }
          if(Object.keys(generationOptions).length){while(args.length<10)args.push(null);args[9]??='';args.push(generationOptions)}
          const message=await pywebview.api.chat_creative_start(...args);
          if(message!=='Added to Tasks.'){showGenerationMessage(message);return message}
          workspaceBar.hidden=true;clearSentDraft();transferDraft=draftForNewChat;busy=true;send.disabled=true;resizeInput();void pollChat();return message;
        }
        const model = entries.find(entry => entry.id === submittedModel);
        if (model && !model.native && !await approveModelRun(model.entry)) return;
        const askedForSearch=!regenerate&&/^(?:please\s+|(?:can|could|would) you\s+)?(?:search (?:the (?:web|internet)|online)(?: for)?|look up|research)\b/i.test(draftAtSend.trim());
        let provider=requestedProvider||(queued?.provider??(search.hidden?'off':search.value)),projectMode=submittedMode==='auto'?(selectedProject?'auto':'chat'):submittedMode==='review'?(selectedProject?'review':'chat'):submittedMode;
        if(askedForSearch&&provider==='off'){
          const available=await pywebview.api.chat_web_providers();provider=available.searxng?'searxng':available.google?'google':'wikipedia';
        }
        if(provider!=='off'&&(requestedProvider||askedForSearch||selectedProject&&projectMode!=='chat'||submittedMode==='review')){
          if(!await askPermission('Send the text of this question to '+({google:'Google Search via Serper',searxng:'your SearXNG server',wikipedia:'Wikipedia'}[provider])+'?'))return;
        }
        if(submittedMode==='review'&&selectedProject&&!await askPermission('Let Chat inspect files in the selected project for this turn?'))return;
        const submittedText=draftAtSend,submittedMedia=regenerate?[]:submittedMediaRows.map(row=>row.id);
        const reference=submittedMediaRows.find(row=>['audio','video'].includes(row.kind)||/\.(mp3|wav|flac|m4a|mp4|mov|webm|mkv)$/i.test(row.name));
        const scriptWithVoice=!regenerate&&kind==='chat'&&submittedCreative==='auto'&&reference&&
          /\b(?:script|narration)\b/i.test(submittedText)&&/\b(?:voice|voiceover|sound like|text.to.speech|narrate)\b/i.test(submittedText);
        const scriptInstruction='Return the finished narration between <script> and </script>. Write only the words to speak inside those tags, with no title, headings, production notes, model questions, or offers. Creative Studio will narrate it using the attached reference.';
        if(scriptWithVoice)pendingNarration={id:reference.id,text:submittedText,armed:false};
        autoCreationPending=!regenerate&&kind==='chat'&&submittedCreative==='auto'&&provider==='off';
        autoCreationTurn=autoCreationPending?globalThis.crypto?.randomUUID?.()||'':'';
        const reply = await pywebview.api.chat_send(submittedText, submittedModel, true, provider, kind, submittedSourceIds,{temperature:submittedTemperature,system_prompt:scriptWithVoice?[submittedSystemPrompt,scriptInstruction].filter(Boolean).join('\n'):submittedSystemPrompt,voice_reference_only:!!scriptWithVoice,project_mode:projectMode,creative_turn:autoCreationTurn,creative_mode:submittedCreative,reasoning_effort:submittedEffort,vision_model:submittedVision,vision_focus:submittedFocus,media_ids:submittedMedia,use_previous_attachments:submittedReuse,create_game_files:makeGame&&submittedMode==='auto',voice_turn:spoken!==null&&!requestedProvider&&!edited},regenerate);
        const message=reply==='Creative plan added to Tasks.'?'Added to Tasks.':reply;
        if(scriptWithVoice){if(['Added to Tasks.','Chat replied.'].includes(message))pendingNarration.armed=true;else pendingNarration=null}
        if(reply!=='Creative plan added to Tasks.'&&!['Choose generation models.','Chat replied.'].includes(message)){autoCreationPending=false;autoCreationTurn=''}
        if(message==='Choose generation models.'){
          void pollChat();
          messages.querySelector('.chat-bubble:last-child .chat-generation-picker select')?.focus();
          clearSentDraft();resizeInput()
          return message;
        }
        if (['Added to Tasks.','Chat replied.'].includes(message)) {
          if(message==='Added to Tasks.'&&switchForTurn&&submittedText.trim()){
            if(submittedModel!=='llm')
              sentModelSwitch={...switchForTurn,text:submittedText.trim(),conversation:active||''};
            if(pendingModelSwitch===switchForTurn)pendingModelSwitch=null;
          }
          transferDraft=draftForNewChat;
          workspaceBar.hidden=true;
          if(!regenerate&&!queued){
            clearSentDraft();
            for(const id of submittedMedia)mediaFiles.delete(id);
            const sent=new Set(submittedMedia);
            for(const chip of Array.from(mediaTray.children))if(sent.has(chip.dataset.fileId))chip.remove();
            reuse.checked=false;
          }
          resizeInput();
          busy=message==='Added to Tasks.';statusText.textContent=busy?'Waiting for a reply…':'';
          void pollChat();
        } else {
          showGenerationMessage(message);
        }
        return message;
      } catch (err) {
        showError(String(err));
      } finally {
        submitting=false;syncSend();
      }
    }
    send.onclick=async()=>{
      if(queueShouldCapture()&&hasQueueDraft()){captureQueuedDraft();return;}
      if(sendingOverVoice()){
        interruptingToSend=true;voice.end();syncSend();
        try{
          await pywebview.api.chat_cancel(kind);
          const deadline=Date.now()+6000;
          while(Date.now()<deadline){
            await pollChat();
            if(!busy)return await submit();
            await new Promise(resolve=>setTimeout(resolve,100));
          }
          showError('Chat is still stopping the previous reply. Your message is ready to send.');
        }catch(error){showError(String(error))}finally{interruptingToSend=false;syncSend();}
        return;
      }
      if(!responseRunning&&!designPauseAvailable())return submit();
      try{
        if(responseRunning)await pywebview.api.chat_toggle_pause(kind);
        else designJob=await pywebview.api.design_loop_control(designJob.status==='Running'?'pause':'resume',kind);
        await pollChat();
      }
      catch(error){showError(String(error))}
    };
    retry.onclick=()=>submit(true);retry.disabled=true;
    input.onkeydown = event => {
      if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
        event.preventDefault();
        if (!send.disabled&&(queueShouldCapture()&&hasQueueDraft()||sendingOverVoice()||!responseRunning&&!designPauseAvailable())) send.click();
      }
    };

    let signature = '';
    let sidebarState = '';
    let renderedThread=null;
    let renderedMessageCount=0;
    let polling = false,lastDrop=0;
    function welcome(){
      const empty=make('section',null,'chat-welcome');
      empty.append(make('span','›_', 'chat-welcome-mark'),make('h2',coding?'What are you working on?':'What should we build?'));
      return empty;
    }
    function messageActions(message,index,state){
      const group=make('div',null,'chat-message-actions');
      if(Number.isFinite(message.created_at)){
        const date=new Date(message.created_at*1000),display=new Intl.DateTimeFormat(undefined,{hour:'numeric',minute:'2-digit'}).format(date);
        const stamp=make('time',display,'chat-message-time');stamp.dateTime=date.toISOString();group.append(stamp);
      }
      const copy=make('button',null,'chat-icon-button');
      const copyPath='M9 9h11v11H9ZM15 9V4H4v11h5';
      copy.append(composerIcon(copyPath,15));copy.title='Copy message';copy.setAttribute('aria-label',copy.title);
      copy.onclick=async()=>{
        try{
          await navigator.clipboard.writeText(message.content);copy.replaceChildren(composerIcon(icons.check,15));
          copy.title='Copied';copy.setAttribute('aria-label',copy.title);
          setTimeout(()=>{copy.replaceChildren(composerIcon(copyPath,15));copy.title='Copy message';copy.setAttribute('aria-label',copy.title)},1300);
        }catch(err){showError(String(err))}
      };
      group.append(copy);
      const overflow=make('details',null,'chat-message-menu'),more=make('summary','⋯','chat-icon-button'),panel=make('div',null,'chat-model-options');
      overflow.dataset.dismissMenu='';more.title='Message actions';more.setAttribute('aria-label',more.title);
      overflow.ontoggle=()=>{
        if(!overflow.open)return;
        const viewport=messages.getBoundingClientRect(),trigger=more.getBoundingClientRect();
        const above=trigger.top-viewport.top,below=viewport.bottom-trigger.bottom;
        overflow.classList.toggle('opens-down',below>=panel.scrollHeight+8||below>=above);
        const room=overflow.classList.contains('opens-down')?below:above;
        panel.style.maxHeight=Math.max(42,room-8)+'px';
      };
      const action=(label,fn)=>{const button=make('button',label,'chat-menu-row');button.onclick=async()=>{overflow.open=false;try{await fn()}catch(err){showError(String(err))}};panel.append(button)};
      if(!state.running){
        if(message.role==='assistant'&&index===state.messages.length-1&&!coding)action('Regenerate',()=>submit(true));
        if(message.role==='user')action('Edit',()=>{
          const dialog=modal('Edit message'),field=make('textarea'),save=make('button','Save & send','primary'),cancel=make('button','Cancel');
          field.rows=6;field.value=message.content;field.setAttribute('aria-label','Message text');
          cancel.onclick=()=>dialog.close();
          save.onclick=async()=>{
            const text=field.value.trim();
            if(!text)return;
            dialog.close();
            const latestUser=!state.messages.slice(index+1).some(row=>row.role==='user');
            const saved=await changeChat(()=>pywebview.api.chat_change_message(state.active,index,text,kind),false);
            if(saved)await submit(latestUser,text,null,true);
          };
          dialog.append(field,cancel,save);dialog.showModal();
        });
        action('Delete',()=>{
          const dialog=modal('Delete message?'),yes=make('button','Delete','chat-danger'),no=make('button','Cancel');
          yes.onclick=()=>{dialog.close();changeChat(()=>pywebview.api.chat_change_message(state.active,index,null,kind),false)};
          no.onclick=()=>dialog.close();dialog.append(yes,no);dialog.showModal();
        });
      }
      if(!coding&&message.content?.trim()){
        for(const [target,menuLabel,modelLabel] of [
          ['image','Use as image prompt','image'],['video','Use as video prompt','video'],
          ['voice','Use as text to speech','voice']
        ]){
          action(menuLabel,async()=>{
            if(busy){showError('Wait for the current chat task to finish.');return}
            messages.querySelector('.chat-message-generation-picker')?.remove();
            const picker=make('div',null,'chat-generation-picker chat-message-generation-picker chat-message-'+target+'-picker');
            const cancel=make('button','Cancel');
            cancel.onclick=()=>{picker.remove();more.focus()};
            picker.append(make('strong','Which '+modelLabel+' model do you want to use?'),cancel);
            group.before(picker);
            try{
              await populateGenerationPicker(picker,target,null,async selection=>{
                const reference=target==='video'?[...mediaFiles.values()].find(row=>row.kind==='image'):null;
                const args=[target,selection.text??message.content,reference?.id||null,kind,null,null,selection.image||null];
                if(target!=='image')args.push(selection.media);
                if(target==='voice')args.push(selection.voiceReference,selection.voiceInstruction);
                const result=await pywebview.api.chat_creative_start(...args);
                if(result==='Added to Tasks.'){picker.remove();await pollChat()}
                else showGenerationMessage(result);
              },target==='voice'?message.content:'');
              (picker.querySelector('select:enabled')||cancel).focus();
            }catch(error){
              picker.remove();
              throw error;
            }
          });
        }
      }
      if(panel.childElementCount){overflow.append(more,panel);group.append(overflow)}
      return group;
    }
    function workActivity(message){
      const seconds=message.work_seconds||0,details=make('details',null,'chat-work-report');
      const duration=seconds>=60?Math.floor(seconds/60)+'m '+seconds%60+'s':seconds+'s';
      const title=seconds?'Worked for '+duration:'Task activity';
      if(!message.activity?.length)return make('p',title,'chat-work-time');
      const list=make('ul',null,'chat-work-steps');
      list.append(...message.activity.map(item=>make('li',item)));
      details.append(make('summary',title),list);return details;
    }
    async function pollChat() {
      if (!card.isConnected || polling) return;
      polling = true;
      try {
        if(window.studioNativeChatDrop&&Date.now()-lastDrop>700){
          lastDrop=Date.now();
          for(const item of await pywebview.api.chat_drop_updates(kind))receiveAttachments(item);
        }
        const state = await pywebview.api.chat_status(kind);
        if(kind==='chat'&&Object.hasOwn(state,'chat_model')){conversationModelReady=true;if(!conversationModelPending){const requested=state.chat_model||(state.active?'llm':localStorage.getItem(modelPreferenceKey)||'llm');if(requested!==models.value){preferredModel=requested;restoreModel();if(models.selectedOptions[0]?.dataset.pendingModel==='true')models.selectedOptions[0].textContent='Saved model unavailable';syncModel();}}}
        const nextQueueScope=queueScopeFor(state);
        if(messageQueue&&queueScope?.startsWith('new:')&&nextQueueScope.startsWith('chat:')&&transferDraft&&!changingConversation)
          messageQueue.migrate(queueScope,nextQueueScope);
        queueScope=nextQueueScope;queueState=state;
        renderedIdeas=Array.isArray(state.creative_ideas)?state.creative_ideas:[];
        let modelSwitches=notices.sync(state,!changingConversation&&(transferDraft||submitting));
        if(sentModelSwitch&&!changingConversation&&(!sentModelSwitch.conversation||String(state.active||'')===sentModelSwitch.conversation)){
          const latestUser=state.messages.findLastIndex(message=>message.role==='user');
          if(latestUser>=0&&state.messages[latestUser]?.content?.trim()===sentModelSwitch.text
            &&notices.record(sentModelSwitch.label,latestUser+1)){
            modelSwitchLive.textContent='Switched to '+sentModelSwitch.label;
            sentModelSwitch=null;
            modelSwitches=notices.sync(state,false);
          }
        }
        restoreDraft(state);
        if(pendingNarration?.armed&&!state.running&&!state.creative?.running){
          const [request,reply]=state.messages.slice(-2);
          if(request?.content?.trim()===pendingNarration.text.trim()&&reply?.role==='assistant'&&reply.content&&!reply.artifact&&!reply.creation){
            const narration=pendingNarration;
            pendingNarration=null;
            queueNarrating=true;
            void narrateScript(narration,state,reply.content).finally(()=>{queueNarrating=false;void pollChat();});
          }else if(state.finished_at&&request?.content?.trim()!==pendingNarration.text.trim()){
            pendingNarration=null;
          }
        }
        const projectChanged=selectedProject!==state.project;
        selectedProject=state.project;
        workspaceBar.hidden=!!state.active||state.messages.length>0||!!state.running||!!state.creative?.running;
        const side = JSON.stringify([state.active,state.project_id,state.running,state.messages.length]);
        const phoneHistoryDue=kind==='chat'&&!document.hidden&&performance.now()>=nextPhoneHistoryCheck;
        if (side !== sidebarState || historySignature===null || phoneHistoryDue) {
          if(kind==='chat')nextPhoneHistoryCheck=performance.now()+7000;
          await refreshHistory(state);
          sidebarState = side;
        }
        const generation=studioGenerationState({...state,overall_percent:state.overall_percent||state.stage_percent});
        const creativeRunning=!!state.creative?.running;
        busy=generation.running||creativeRunning||designPauseAvailable()||['Queued','Stopping'].includes(designJob?.status);
        jump.classList.toggle('chat-jump-working',busy);
        mic.disabled=!!voice?.active||(busy||dictating)&&recorder?.state!=='recording';
        creative.disabled=busy;createStop.hidden=!creativeRunning;createStop.disabled=!creativeRunning;
        creativeStatus.hidden=!state.creative?.message;
        const creativeTiming=state.creative?studioGenerationState(state.creative):null;
        creativeProgress.hidden=!creativeRunning;
        const creativeJob=state.creative;
        const progress=creativeTiming?.percent;
        const percentLabel=progress==null?'':Math.round(progress)+'%';
        studioLoadingText(creativeStatus,creativeRunning&&!creativeJob.paused&&progress==null);
        if(creativeConversation!==state.active){
          creativeConversation=state.active;creativeStarted=creativeFinished=0;
        }
        const now=Date.now()/1000;
        if(creativeRunning){
          if(creativeFinished)creativeStarted=0;
          creativeStarted=creativeJob.started_at||creativeStarted;
          creativeFinished=0;
        }else if(creativeStarted&&!creativeFinished){
          creativeFinished=now;
        }
        const creativeElapsed=creativeStarted?elapsedLabel((creativeFinished||now)-creativeStarted):'';
        const image=creativeRunning?creativeJob.live_preview:null;
        creativeImage.hidden=!image;
        if(image&&image!==creativeImage.src)creativeImage.src=image;
        if(!image)creativeImage.removeAttribute('src');
        creativeStatus.textContent=[creativeTiming?.running?creativeTiming.stage:creativeJob?.message,creativeTiming?.running&&creativeTiming.detail!==creativeTiming.stage?creativeTiming.detail:'',percentLabel,creativeElapsed,creativeTiming?.remaining].filter(Boolean).join(' · ');
        studioSetProgress(creativeProgress,progress,!!creativeJob?.paused);
        reuseLabel.hidden=!state.messages.some(message=>message.media?.length);
        addFolder.disabled=busy;addCreative.disabled=busy;
        newTask.disabled=chooseProject.disabled=mode.disabled=busy;
        if(projectChanged||permissionsSummary.dataset.mode!==mode.value)syncModel();
        for(const control of [clearProject,projectFiles,gitStatus,gitDiff,gitStaged])control.disabled=busy||!state.project;
        undo.disabled=busy||!state.undo;
        addProjectTools.hidden=!state.project;addFolder.hidden=state.shared_phone===true;attachMedia.hidden=state.shared_phone===true;workspacePick.disabled=state.shared_phone===true;chooseProject.disabled=busy||state.shared_phone===true;
        workspaceName.textContent=state.project?state.project.split(/[\\/]/).pop():'Choose project';
        workspacePick.disabled=busy;permissionsMenu.classList.toggle('chat-menu-disabled',busy);
        const designInProject=designJob?.project&&designJob.project===state.project;
        const changes=state.messages.at(-1)?.project_changes||
          (designInProject&&designJob.status!=='Restored'&&designJob.changes?.length?{files:designJob.changes}:null);
        const tabFiles=(state.proposal?.files||(!changes?.undone&&changes?.files)||[]).map(file=>{
          const lines=file.diff.split('\n').slice(2);
          return {...file,created:file.created??file.diff.startsWith('--- /dev/null'),saved:!state.proposal,
                  added:file.added??lines.filter(line=>line.startsWith('+')).length,removed:file.removed??lines.filter(line=>line.startsWith('-')).length};
        });
        const availableArtifacts=state.messages.flatMap((m,index)=>{
          const receipt=m.project_changes;
          return receipt?.status==='applied'&&!receipt.undone&&receipt.project_ref===state.project_artifact_ref
            ?receipt.files.filter(file=>file.artifact_verified).map(file=>({conversation:state.active,index,path:file.path,bytes:file.bytes})):[];
        }).reverse().slice(0,100);
        chatTabs?.update(state.active,tabFiles,designInProject?designJob.events||[]:[],availableArtifacts,state.project_artifact_ref);
        responseRunning=generation.running&&typeof pywebview.api.chat_toggle_pause==='function';
        responsePaused=!!state.paused;
        stop.hidden=!generation.running;stop.disabled=!generation.running;
        syncSend();renderQueue();scheduleQueuePump();
        retry.hidden=busy||state.messages.at(-1)?.role!=='assistant';retry.disabled=retry.hidden;
        const replyElapsed=generation.elapsed?'Elapsed '+generation.elapsed:'';
        const loadingText=generation.running?[generation.modelLoading?.detail||generation.stage,generation.percent!=null?Math.round(generation.percent)+'%':'',replyElapsed,state.paused?'You can add to your next message.':generation.remaining].filter(Boolean).join(' · '):
          generation.failed||generation.canceled?[generation.message,replyElapsed].filter(Boolean).join(' · '):'';
        if(statusText.textContent!==loadingText)statusText.textContent=loadingText;
        statusText.title=generation.detail;
        studioLoadingText(statusText,generation.running&&!state.paused&&generation.percent==null);
        const liveUsage=generation.running?responseUsage(state.usage):null;
        rate.textContent=liveUsage?.text||'';
        rate.title=liveUsage?liveUsage.detail+' | Reported so far':'';
        status.hidden=!generation.running&&!generation.failed&&!generation.canceled;
        loadMeter.hidden=!generation.running;
        studioSetProgress(loadMeter,generation.percent,!!state.paused);
        loadCopy.hidden=!generation.failed;
        if(generation.failed)loadCopy.onclick=()=>window.copyStudioError([generation.message,state.error_details].filter(Boolean).join('\n\n'),loadCopy);
        const designActive=['Queued','Running','Pausing','Paused','Stopping'].includes(designJob?.status);
        const designEvents=(designJob?.events||[]).slice(-60);
        const next = JSON.stringify([state.active,state.messages,modelSwitches,busy,!!state.partial,state.proposal,
          designJob?[designJob.id,designJob.stage,designJob.status,designEvents]:null,
          generation.running?[generation.stage,state.activity,state.work_intro]:null]);
        if(next===signature){
          const streaming=messages.querySelector('.chat-stream-text');
          if(streaming&&streaming.textContent!==state.partial){
            const follow=messages.scrollHeight-messages.scrollTop-messages.clientHeight<80;
            streaming.textContent=state.partial;if(follow)messages.scrollTop=messages.scrollHeight;
          }
          return;
        }
        signature = next;
        const previousLog=messages.querySelector('.chat-execution-log');
        const expandedLog=previousLog?.dataset.job===designJob?.id?previousLog:null;
        const sameThread=renderedThread===state.active;
        const scrollTop=messages.scrollTop, nearBottom=atLatest()||!sameThread;
        const newTurn=sameThread&&state.messages.length>renderedMessageCount;
        renderedThread=state.active;
        renderedMessageCount=state.messages.length;
        messages.replaceChildren();
        updateTimeline(state);
        if(!state.messages.length&&!busy)messages.append(welcome());
        const switchPositions=new Map();
        for(const event of modelSwitches){
          const at=state.running?event.after:Math.min(event.after,state.messages.length);
          if(!switchPositions.has(at))switchPositions.set(at,[]);
          switchPositions.get(at).push(event.label);
        }
        const showSwitches=index=>{for(const label of switchPositions.get(index)||[])messages.append(modelSwitchRow(label))};
        for (const [index,message] of state.messages.entries()) {
          showSwitches(index);
          const bubble = make('div', null, 'chat-bubble ' + message.role);
          bubble.dataset.turnIndex=index;
          if(newTurn&&index===state.messages.length-1)bubble.classList.add('chat-turn-enter');
          bubble.tabIndex=0;
          bubble.append(make('b', message.role === 'user' ? 'You' : 'Assistant'));
          if(message.role==='assistant'&&message.work_intro)bubble.append(make('p',message.work_intro,'chat-work-intro'));
          if(message.role==='assistant'&&(message.activity?.length||message.work_seconds>=3))bubble.append(workActivity(message));
          renderAnswer(bubble, message);
          if(message.role==='assistant'){
            const ownsProposal=!busy&&state.proposal&&(state.proposal.message_index??state.messages.findLastIndex(row=>row.role==='assistant'))===index;
            if(message.project_changes?.files?.length)bubble.append(changedFiles(message.project_changes,null,message.project_changes.project_ref===state.project_artifact_ref?{conversation:state.active,index}:null));
            else if(ownsProposal)bubble.append(changedFiles({files:state.proposal.files,status:'proposed'},state.proposal));
            else if(message.project_proposal?.files?.length)bubble.append(changedFiles(message.project_proposal));
          }
          const modelImport=message.creation?.action==='model-import'?message.creation.offer:null;
          if(modelImport){
            const pane=make('div',null,'chat-generation-picker'),feedback=make('p','','note');
            feedback.setAttribute('role','status');
            const action=(label,fn)=>{const button=make('button',label);button.type='button';button.onclick=async()=>{try{await fn(button)}catch(error){feedback.textContent=String(error)}};return button};
            const workflow=url=>{window.studioPendingWorkflowSource=url;window.studioNavigate?.('custom-workflows')};
            const discover=(query,repo)=>{window.studioPendingModelSearch={query,repo};window.studioNavigate?.('marketplace')};
            if(modelImport.kind==='workflow')pane.append(action('Review in Custom Workflows',()=>workflow(modelImport.url)));
            if(modelImport.kind==='model')pane.append(action('Find in Marketplace',()=>discover(modelImport.repo,modelImport.url?modelImport.repo:'')));
            if(modelImport.kind==='matches'){
              for(const row of modelImport.rows){
                const card=make('div',null,'card'),actions=make('div',null,'actions');
                card.append(make('strong',row.name),make('p',(row.license?'License: '+row.license+' | ':'License not listed | ')+row.status,'note'),make('p',row.source,'note'));
                actions.append(action('Open verified source',()=>pywebview.api.chat_open_web_url(row.source)));
                actions.append(action('Save reference to Models',async button=>{
                  feedback.textContent=await pywebview.api.chat_model_reference_save(row.id,true);button.disabled=true;
                }));
                if(row.install)actions.append(action('Review installation',()=>window.reviewCatalogInstall(row,text=>{feedback.textContent=text})));
                if(row.workflow)actions.append(action('Review publisher workflow',()=>workflow(row.workflow)));
                card.append(actions);pane.append(card);
              }
              if(modelImport.missing?.length)pane.append(action('Search unmatched variants',()=>discover(modelImport.query,'')));
              if(modelImport.rows.length>1)pane.append(action('Save all verified references to Models',async button=>{
                feedback.textContent=await pywebview.api.chat_model_reference_save(modelImport.rows.map(row=>row.id),true);button.disabled=true;
              }));
              pane.append(action('Open Models',()=>window.studioNavigate?.('models')));
            }
            pane.append(feedback);bubble.append(pane);
          }
          const studioControl=['studio-guide','studio-job'].includes(message.creation?.action)?message.creation:null;
          const toolRow=window.studioChatToolActions(studioControl,{active:state.active,
            canRun:!busy&&index===state.messages.length-1,onResult:async reply=>{
              if(['Added to Tasks.','Chat replied.'].includes(reply))await pollChat();
              else showGenerationMessage(reply);
            },onError:error=>showError(String(error))});
          if(toolRow)bubble.append(toolRow);
          if(!modelImport&&!studioControl&&!busy&&index===state.messages.length-1&&message.creation&&message.creation.action!=='await-description'){
            const action=message.creation.action;
            if(generationActions.includes(action)){
              const seenTurn=message.creation.creative_turn;
              const automatic=autoCreationPending&&message.creation.run_automatically===true&&
                (!['image','text-to-3d','image-to-3d'].includes(action)||(!!seenTurn&&seenTurn===autoCreationTurn));
              autoCreationPending=false;autoCreationTurn='';
              const picker=make('div',null,'chat-generation-picker');bubble.append(picker);
              if(['image','text-to-3d','image-to-3d'].includes(action)&&message.creation.prompt&&!automatic){
                const brief=make('details',null,'chat-generation-brief');
                brief.append(make('summary','Exact generation prompt'),make('p',message.creation.prompt));
                bubble.append(brief);
              }
              queueMicrotask(()=>void populateGenerationPicker(picker,action,message.creation.requested_model,async selection=>{
                const args=['Generate with the selected model.',selection.mesh||null,selection.image||null,selection.media||null];
                if(action==='voice')args.push(selection.text,selection.voiceReference,selection.voiceInstruction);
                const generationOptions=modelGenerationOptions(action,selection.mesh||selection.image||selection.media);
                if(action==='image-to-3d'&&['blip512','blip1024'].includes(selection.mesh)){
                  if(!confirm('Confirm non-commercial BLIP-3D use for this generation?'))return;
                  generationOptions.noncommercial_confirmed=true;
                }
                if(Object.keys(generationOptions).length){while(args.length<7)args.push(null);args[6]??='';args.push(generationOptions)}
                const result=await pywebview.api.chat_confirm_creation(...args);
                if(result==='Chat replied.'||result==='Added to Tasks.')await pollChat();else showGenerationMessage(result);
              },action==='voice'?message.creation.prompt:'',automatic).catch(error=>{picker.textContent=String(error)}));
            }else{
            const confirm=make('button',action==='describe'?'Yes, make a 3D model':'Yes, start generation','chat-generation-confirm');
            confirm.onclick=async()=>{
              confirm.disabled=true;
              try{
                const result=await pywebview.api.chat_confirm_creation();
                if(result==='Chat replied.'||result==='Added to Tasks.')await pollChat();else showGenerationMessage(result);
              }catch(err){showError(String(err))}
              finally{confirm.disabled=false}
            };
            bubble.append(confirm);
            }
          }
          if(message.role==='assistant'&&message.response_model&&message.model_attribution){
            const use={chat:'General chat',coding:'Coding',game:'Game planning',vision:'Vision',reasoning:'Reasoning'}[message.auto_route];
            const receipt=make('small',(use?'Auto picked ':'Model: ')+message.model_attribution+(use?' · '+use:''),'chat-reply-usage');
            receipt.title='Backend tag: '+message.response_model;
            bubble.append(receipt);
          }
          const usage=message.role==='assistant'?responseUsage(message.usage):null;
          if(usage){
            const metrics=make('small',usage.text,'chat-reply-usage');
            metrics.title=usage.detail;
            bubble.append(metrics);
          }
          bubble.append(messageActions(message,index,state));
          if (message.sources?.length) {
            const sources = make('div', null, 'chat-sources');
            for (const source of message.sources) {
              if (!/^https?:\/\//i.test(source.url)) continue;
              sources.append(webLink(source.title,source.url));
            }
            bubble.append(sources);
          }
          messages.append(bubble);
        }
        showSwitches(state.messages.length);
        if(designJob&&designEvents.length){
          const work=make('div',null,'chat-bubble assistant chat-live-turn');
          const log=make('details',null,'chat-execution-log'),rows=make('ol',null,'chat-work-steps');
          log.dataset.job=designJob.id;log.open=expandedLog?.open??designActive;
          const hasEdits=designEvents.some(event=>event.files?.length);
          const hasCommands=designEvents.some(event=>event.command);
          const heading=designActive&&designJob.stage==='Build'?'Editing files':hasEdits?(hasCommands?'Edited files, ran commands':'Edited files'):hasCommands?(designActive?'Running commands':'Ran commands'):'Task activity';
          log.append(make('summary',heading),rows);
          const expanded=new Set(Array.from(expandedLog?.querySelectorAll('details[open][data-entry]')||[],row=>row.dataset.entry));
          for(const [index,event] of designEvents.entries()){
            const item=make('li',event.message);
            if(event.files?.length){
              const files=changedFiles({files:event.files.map(file=>{
                const lines=file.diff.split('\n').slice(2);
                return {...file,added:lines.filter(line=>line.startsWith('+')).length,removed:lines.filter(line=>line.startsWith('-')).length};
              })});
              files.dataset.entry=`files-${event.at??index}`;files.open=expanded.has(files.dataset.entry);
              [...files.querySelectorAll('details')].forEach((row,fileIndex)=>{
                row.dataset.entry=`${files.dataset.entry}-${fileIndex}`;row.open=expanded.has(row.dataset.entry);
              });
              item.append(files);
            }
            if(event.command){
              const command=make('details'), title=make('summary','Command'), output=make('pre');
              command.dataset.entry=`command-${event.at??index}`;command.open=expanded.has(command.dataset.entry);
              output.textContent=[JSON.stringify(event.command),event.output||event.observed].filter(Boolean).join('\n');
              title.append(make('span',Array.isArray(event.command)?event.command.join(' '):String(event.command),'chat-execution-command'));
              if(Number.isInteger(event.exit_code))output.textContent+='\nExit code '+event.exit_code;
              command.append(title,output);item.append(command);
            }
            rows.append(item);
          }
          work.append(log);
          if(designActive){
            const stage=make('p',designJob.status==='Running'?(designJob.stage||'Preparing the task'):designJob.status,'chat-typing');
            studioLoadingText(stage,designJob.status==='Running'||designJob.status==='Queued');
            stage.setAttribute('role','status');work.append(stage);
          }
          messages.append(work);
        }
        if(generation.running&&(state.work_intro||state.activity?.length||state.partial||generation.stage==='Thinking')){
          const streaming=make('div',null,'chat-bubble assistant chat-live-turn');streaming.append(make('b','Assistant'));
          if(state.work_intro)streaming.append(make('p',state.work_intro,'chat-work-intro'));
          if(state.activity?.length){
            const list=make('ul',null,'chat-work-steps');
            list.append(...state.activity.map(item=>make('li',item)));streaming.append(list);
          }
          const stage=make('span',(generation.stage==='Polishing'?'Finishing':generation.stage||'Preparing response').replace(/…$/,'')+'…','chat-typing');
          studioLoadingText(stage,!state.paused&&generation.percent==null);
          stage.setAttribute('role','status');
          if(state.partial)streaming.append(make('div',state.partial,'chat-stream-text'));
          else if(generation.stage!=='Loading model')streaming.append(stage);
          messages.append(streaming);
        }
        for(const at of switchPositions.keys())if(at>state.messages.length)showSwitches(at);
        if (nearBottom) messages.scrollTop = messages.scrollHeight;
        else messages.scrollTop=scrollTop;
        syncTimelineScroll();
        jump.hidden=atLatest();
      } catch (err) {
        statusText.textContent = String(err);
      } finally {
        polling = false;
      }
    }
    const poll = setInterval(() => {
      if (card.isConnected) pollChat();
      else {
        if(recorder?.state==='recording')recorder.stop();
        if(voice?.active)voice.end();
        clearInterval(poll);
      }
    }, 200);
    await pollChat();
  };
})();
