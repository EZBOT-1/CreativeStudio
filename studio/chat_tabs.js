(() => {
  'use strict';
  window.mountChatTabs = ({ layout, toolbar, make, projectAction, fileActions, askWeb, artifactAction }) => {
    const panel=make('section',null,'chat-side-tabs'), bar=make('div',null,'chat-tab-bar'),
      content=make('div',null,'chat-tab-content'), toggle=make('button',null,'chat-icon-button chat-pane-toggle'),
      head=make('div',null,'chat-tab-head'),openArtifactLocation=make('button','Open'),collapse=make('button','‹');
    toggle.setAttribute('aria-label','Show tabs');toggle.title='Show tabs (Ctrl+Shift+B)';
    panel.hidden=true;panel.setAttribute('aria-label','Chat tabs');bar.setAttribute('role','tablist');
    content.setAttribute('role','tabpanel');content.setAttribute('aria-label','Active tab contents');
    openArtifactLocation.type=collapse.type='button';
    openArtifactLocation.title='Open or reveal the selected approved file';
    collapse.setAttribute('aria-label','Collapse right panel');collapse.title='Collapse right panel';
    collapse.onclick=()=>{show(false);toggle.focus()};
    const svg=document.createElementNS('http://www.w3.org/2000/svg','svg'),outline=document.createElementNS(svg.namespaceURI,'path');
    svg.setAttribute('width','17');svg.setAttribute('height','17');svg.setAttribute('viewBox','0 0 20 20');svg.setAttribute('aria-hidden','true');
    outline.setAttribute('d','M3.3 4.5h13.4a1.6 1.6 0 0 1 1.6 1.6v7.8a1.6 1.6 0 0 1-1.6 1.6H3.3a1.6 1.6 0 0 1-1.6-1.6V6.1a1.6 1.6 0 0 1 1.6-1.6Z M12.8 4.5v11');
    outline.setAttribute('fill','none');outline.setAttribute('stroke','currentColor');outline.setAttribute('stroke-width','1.4');
    svg.append(outline);toggle.append(svg);toggle.setAttribute('aria-expanded','false');head.append(bar,openArtifactLocation,collapse);
    panel.append(head,content);layout.append(panel);toolbar.append(toggle);
    const tabs=new Map();
    let active, files=[], commands=[], artifacts=[], filter='', newFilter='', thread, project, sequence=0;
    const keyFor=file=>'receipt:'+file.index+':'+file.path;
    const artifact=(file)=>artifacts.find(row=>row.conversation===file.conversation&&keyFor(row)===keyFor(file));
    const openArtifact=file=>{const current=artifact(file);if(current)open(keyFor(current),current.path.split('/').at(-1),current)};
    const launch=async(file,mode)=>{
      if(!artifact(file))throw Error('This file is no longer part of an active approved receipt.');
      if(mode==='browser'){
        if(!window.confirm('Open this reviewed local HTML in your browser? Unlike the preview, the browser can run the page’s code. Only continue if you trust the files.'))return '';
        return artifactAction({...file,open_local_html:true},'open');
      }
      return artifactAction(file,mode==='text'?'open':'reveal');
    };

    function show(visible){
      panel.hidden=!visible;layout.classList.toggle('chat-tabs-open',visible);
      toggle.setAttribute('aria-expanded',String(visible));
      toggle.setAttribute('aria-label',visible?'Hide tabs':'Show tabs');
    }

    function open(key,label,file){
      if(!tabs.has(key))tabs.set(key,{label,file});
      active=key;show(true);render();
    }

    const openChanges=()=>open('changes','Changes');
    const openWeb=()=>open('web','Web search');
    const newTab=()=>open('new-'+(++sequence),'New tab');
    function toggleTabs(){
      if(!panel.hidden){show(false);return;}
      if(active){show(true);render()}else newTab();
    }
    toggle.onclick=toggleTabs;
    layout.addEventListener('keydown',event=>{
      if(event.ctrlKey&&event.shiftKey&&event.code==='KeyB'){event.preventDefault();toggleTabs();}
    });

    function renderDiff(file){
      const code=make('pre',null,'chat-tab-diff');
      for(const line of file.diff.split('\n')){
        const type=line.startsWith('+++')||line.startsWith('---')||line.startsWith('@@')?'header':line.startsWith('+')?'add':line.startsWith('-')?'remove':'context';
        code.append(make('span',line||' ','diff-'+type));
      }
      return code;
    }

    function renderChanges(){
      const page=make('div',null,'chat-changes-tab'),main=make('div',null,'chat-changes-diffs'),
        side=make('div',null,'chat-changes-files'),search=make('input'),list=make('div');
      const created=files.filter(file=>file.created).length;
      main.append(make('h3',`${files.length} ${files.length===1?'file':'files'} · ${created} created · ${files.length-created} edited`));
      search.type='search';search.placeholder='Filter files…';search.setAttribute('aria-label','Filter files');search.value=filter;
      const renderFiles=()=>{
        list.replaceChildren();while(main.children.length>1)main.lastChild.remove();
        for(const file of files.filter(row=>row.path.toLowerCase().includes(filter.toLowerCase()))){
          const section=make('section',null,'chat-changes-file'),heading=make('h4',file.path), entry=make('button',file.path);
          heading.append(make('span',' +'+file.added,'chat-diff-added'),make('span',' −'+file.removed,'chat-diff-removed'));
          section.append(heading,renderDiff(file));if(file.saved)section.append(fileActions(file.path));main.append(section);
          entry.title=file.path;entry.onclick=()=>open('file:'+file.path,file.path,file);list.append(entry);
        }
        if(!list.children.length)main.append(make('p',files.length?'No matching files.':'File changes will appear here.','note'));
      };
      search.oninput=()=>{filter=search.value;renderFiles()};renderFiles();
      side.append(search,make('strong','Changed files'),list);page.append(main,side);content.append(page);
    }

    function renderTerminal(){
      if(!commands.length)content.append(make('p','Output from approved project commands will appear here.','note'));
      for(const event of commands){
        const row=make('details'),summary=make('summary',event.command.join(' ')),output=make('pre',event.output||event.observed||event.message);
        if(Number.isInteger(event.exit_code))output.append('\nExit code '+event.exit_code);
        row.append(summary,output);content.append(row);
      }
    }

    function renderNew(){
      const start=make('section',null,'chat-tab-start'),search=make('input'),matches=make('div',null,'chat-artifact-results');
      search.type='search';search.placeholder='Find approved project files';search.setAttribute('aria-label',search.placeholder);search.value=newFilter;
      const list=()=>{
        matches.replaceChildren();
        const found=artifacts.filter(row=>row.path.toLowerCase().includes(search.value.trim().toLowerCase())).slice(0,30);
        if(!found.length){matches.append(make('p',artifacts.length?'No approved files match the search.':'Apply a reviewed file proposal to see its files here.','note'));return}
        for(const row of found){const button=make('button',row.path);button.type='button';button.title=row.path;button.onclick=()=>openArtifact(row);matches.append(button)}
      };
      search.oninput=()=>{newFilter=search.value;list()};
      start.append(make('h3','Open an approved file'),search,matches);
      content.append(start);list();
    }

    function renderArtifact(file){
      const current=artifact(file),heading=make('h3',file.path),status=make('p','Checking approved file.','note');
      status.setAttribute('role','status');
      content.append(heading,status);
      if(!current){status.textContent='This file is no longer available from the approved receipt.';return}
      const entry=make('pre',null,'chat-artifact-preview'),save=make('button','Save copy'),folder=make('button','Open project folder'),actions=make('div',null,'actions');
      entry.hidden=true;
      const run=async action=>{try{const result=await artifactAction(current,action);if(result)status.textContent=result}
       catch(error){status.textContent=String(error)}};
      save.type=folder.type='button';save.onclick=()=>void run('save');folder.onclick=()=>void run('folder');
      actions.append(save,folder);content.append(actions,entry);
      artifactAction(current,'preview').then(data=>{
        if(!status.isConnected||active!==keyFor(current)||!artifact(current))return;
        status.textContent=data.bytes+' bytes'+(data.truncated?' · Preview truncated':'')+(data.kind==='text'?' · Read-only preview':' · Preview unavailable');
        if(data.kind==='text'){entry.textContent=data.text;entry.hidden=false}
        const mode=data.open_mode;
        openArtifactLocation.textContent=mode==='browser'?'Open in browser':mode==='text'?'Open in Notepad':'Show in folder';
        openArtifactLocation.title=mode==='browser'?'Open the reviewed local page in your browser':mode==='text'?'Open this approved text file in Notepad':'Reveal this file in Explorer without running it';
        openArtifactLocation.onclick=async()=>{try{const result=await launch(current,mode);if(result)status.textContent=result}catch(error){status.textContent=String(error)}};
        openArtifactLocation.disabled=false;
      }).catch(error=>{if(status.isConnected)status.textContent=String(error)});
    }

    function webSearch(){
      const view=make('section',null,'chat-web-search'),form=make('form'),query=make('input'),provider=make('select'),
        submit=make('button','Search'),ask=make('button','Ask AI to research'),browser=make('button','Google in browser'),setup=make('button','Google Search settings'),
        status=make('p','','note'),results=make('div');
      query.type='search';query.required=true;query.maxLength=500;query.placeholder='Search the web or enter a URL';
      query.setAttribute('aria-label','Search the web or enter a URL');provider.setAttribute('aria-label','Search provider');
      provider.add(new Option('Wikipedia','wikipedia'));provider.add(new Option('Google Search','google'));
      provider.add(new Option('SearXNG','searxng'));
      ask.type=browser.type=setup.type='button';status.setAttribute('role','status');setup.hidden=true;
      setup.onclick=async()=>{await document.querySelector('[data-page=settings]')?.onclick();window.studioChooseSettingsSection?.('connections');const connection=document.querySelector(provider.value==='searxng'?'#web-search-settings':'#connected-accounts');const disclosure=connection?.closest('details');if(disclosure)disclosure.open=true;connection?.scrollIntoView({block:'start'});};
      let googleConfigured=false;
      const available=pywebview.api.chat_web_providers().then(data=>{
        googleConfigured=!!data.google;
        if(!googleConfigured)provider.options[1].text='Google Search · Browser without a key';
        provider.value=data.searxng?'searxng':googleConfigured?'google':'wikipedia';
      }).catch(()=>{});
      const open=async address=>{try{await pywebview.api.chat_open_web_url(address)}catch(error){status.textContent=error.message||String(error)}};
      const isAddress=value=>/^https?:\/\//i.test(value);
      browser.onclick=()=>{const value=query.value.trim();if(value)void open(isAddress(value)?value:'https://www.google.com/search?q='+encodeURIComponent(value))};
      ask.onclick=async()=>{
        const value=query.value.trim();if(!value)return;
        await available;
        if(provider.value==='google'&&!googleConfigured){status.textContent='Add a Serper key to let Chat read Google results.';setup.textContent='Google Search settings';setup.hidden=false;return;}
        askWeb(value,provider.value);
      };
      form.onsubmit=async event=>{
        event.preventDefault();const value=query.value.trim();if(!value)return;
        if(isAddress(value)){await open(value);return;}
        await available;
        setup.hidden=true;
        if(provider.value==='google'&&!googleConfigured){await open('https://www.google.com/search?q='+encodeURIComponent(value));return;}
        submit.disabled=true;results.replaceChildren();status.textContent='Searching…';
        try{
          const matches=await pywebview.api.chat_web_search(value,provider.value);
          status.textContent=matches.length?`${matches.length} results`:'No matching results.';
          for(const result of matches){
            const row=make('article'),title=make('button',result.title);title.type='button';title.onclick=()=>open(result.url);
            row.append(title,make('p',result.excerpt));results.append(row);
          }
        }catch(error){
          status.textContent=error.message||String(error);setup.textContent=provider.value==='searxng'?'Search settings':'Google Search settings';
          setup.hidden=provider.value==='wikipedia';
        }finally{submit.disabled=false}
      };
      form.append(query,provider,submit,ask,browser,setup);view.append(form,status,results);
      view.searchFor=async value=>{query.value=value;await available;if(view.isConnected)form.requestSubmit();};
      return view;
    }

    function render(){
      bar.replaceChildren();content.replaceChildren();
      openArtifactLocation.hidden=!active?.startsWith('receipt:');
      openArtifactLocation.disabled=true;openArtifactLocation.onclick=null;openArtifactLocation.textContent='Open';
      for(const [key,tab] of tabs){
        const wrap=make('div',null,'chat-tab'),button=make('button',tab.label),close=make('button','×');
        button.setAttribute('role','tab');button.setAttribute('aria-selected',String(key===active));button.title=tab.label;
        button.type=close.type='button';button.tabIndex=key===active?0:-1;
        button.onclick=()=>{active=key;render();bar.querySelector('[aria-selected=true]')?.focus()};
        button.onkeydown=event=>{
          const keys=[...tabs.keys()],i=keys.indexOf(key);
          const next=event.key==='ArrowRight'?keys[(i+1)%keys.length]:event.key==='ArrowLeft'?keys[(i+keys.length-1)%keys.length]:event.key==='Home'?keys[0]:event.key==='End'?keys.at(-1):null;
          if(next){event.preventDefault();active=next;render();bar.querySelector('[aria-selected=true]')?.focus()}
          if(event.key==='Delete'){event.preventDefault();close.onclick();(bar.querySelector('[aria-selected=true]')||toggle).focus()}
        };
        close.setAttribute('aria-label','Close '+tab.label+' tab');
        close.onclick=()=>{
          tabs.delete(key);if(active===key)active=[...tabs.keys()].at(-1);
          if(active)render();else show(false);
        };
        wrap.append(button,close);bar.append(wrap);
      }
      const add=make('button','+');add.setAttribute('aria-label','New tab');add.onclick=newTab;bar.append(add);
      if(active==='changes'){renderChanges();return;}
      if(active==='terminal'){renderTerminal();return;}
      if(active==='web'){
        const tab=tabs.get(active);tab.view??=webSearch();content.append(tab.view);return;
      }
      if(active?.startsWith('image:')){
        content.append(tabs.get(active).file);
        return;
      }
      const file=tabs.get(active)?.file;
      if(file&&active?.startsWith('receipt:')){renderArtifact(file);return}
      if(!file){renderNew();return;}
      const current=files.find(row=>row.path===file.path)||file;
      content.append(make('h3',current.path));
      if(current.diff)content.append(renderDiff(current));
      else{
        const source=make('pre','Loading…');content.append(source);
        projectAction('read',current.path).then(text=>{if(source.isConnected)source.textContent=text||'This file is unavailable.'});
      }
      if(current.saved)content.append(fileActions(current.path));
    }

    return {openChanges,openWeb,openArtifact,openFile:file=>open('file:'+file.path,file.path,file),
      openImage:(id,name,editor)=>open('image:'+id,name,editor),update(nextThread,nextFiles,events,nextArtifacts=[],nextProject=null){
      if(thread!==nextThread||project!==nextProject){
        thread=nextThread;project=nextProject;newFilter='';
        tabs.clear();active=undefined;show(false);
      }
      const currentCommands=events.filter(event=>Array.isArray(event.command));
      if(JSON.stringify([files,commands,artifacts])===JSON.stringify([nextFiles,currentCommands,nextArtifacts]))return;
      files=nextFiles;commands=currentCommands;artifacts=nextArtifacts;
      if(!panel.hidden&&active&&active!=='web')render();
    }};
  };
})();
