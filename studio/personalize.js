/* Application preferences stay in the themed workspace. */

(() => {

 const e=(tag,text,cls)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n};

 const aside=document.querySelector('aside'),appearance=document.querySelector('.settings');

 appearance.classList.add('appearance-settings');appearance.remove();

 const backdrop=e('div',null,'studio-backdrop');backdrop.setAttribute('aria-hidden','true');document.body.prepend(backdrop);

 const backgroundRow=e('label',null,'settings-row'),backgroundSelect=e('select'),backgroundFile=e('button','Choose picture or video'),backgroundStatus=e('p','','note');

 backgroundStatus.setAttribute('role','status');

 for(const [value,label] of [['default','Theme background'],['black-hole','Black Hole'],['black-hole-closeup','Black Hole Close-up'],['snowfall','Falling Snow'],['blue-current','Blue Current'],['custom','Custom picture or video']]){

  const option=e('option',label);option.value=value;backgroundSelect.append(option);

 }

 backgroundRow.append(e('span','Workspace background'),backgroundSelect);

 const backgroundSettings=e('fieldset',null,'appearance-background');

 backgroundSettings.append(e('legend','Wallpaper'),backgroundRow,backgroundFile,backgroundStatus);

 window.mountStudioAppearance(appearance,backgroundSettings);
 function mountDesktopIconSettings(){
  const group=e('fieldset',null,'appearance-icon-settings');
  const heading=e('legend','App icon'),tip=e('p','Preview the Creative Studio icon at common Windows sizes before applying it.','note');
  const choices=e('div',null,'appearance-icon-choices');choices.setAttribute('role','group');choices.setAttribute('aria-label','App icon style');
  const captions={
   original:['Original','Full-color cube and sparkle.'],
   simple:['Simplified','A cleaner cube and sparkle using your current accent.'],
   solid:['Solid color','The original shape in one chosen color.'],
  };
  const controls=new Map(),colorLabel=e('label','Solid icon color','settings-row appearance-icon-color'),color=e('input');
  color.type='color';color.setAttribute('aria-label','Solid icon color');colorLabel.append(color);
  const preview=e('div',null,'appearance-icon-previews'),actions=e('div',null,'actions');
  const apply=e('button','Apply icon','primary'),discard=e('button','Discard preview'),status=e('p','','note');
  apply.type=discard.type='button';status.setAttribute('role','status');
  const sizes=[16,24,32];
  for(const size of sizes){
   const label=e('div',null,'appearance-icon-preview-sample'),image=e('img'),caption=e('span',size+' px');
   image.width=image.height=size;image.alt='';label.append(image,caption);preview.append(label);
  }
  group.append(heading,tip,choices,colorLabel,preview,actions,status);actions.append(apply,discard);
  let committed=null,draft=null,revision=0,busy=false,previewGood=false,timer=0;
  const hex=value=>typeof value==='string'&&/^#[0-9a-f]{6}$/i.test(value);
  const normalize=raw=>{
   return {style:Object.hasOwn(captions,raw?.icon_style)?raw.icon_style:'original',color:hex(raw?.icon_color)?raw.icon_color.toLowerCase():'#9b87ff',
           accent:hex(raw?.accent)?raw.accent.toLowerCase():'#9b87ff'};
  };
  const changed=()=>!!(draft&&committed&&(draft.style!==committed.style||(draft.style==='solid'&&draft.color!==committed.color)));
  function refresh(){
   for(const [id,button] of controls){button.setAttribute('aria-pressed',String(draft?.style===id));button.disabled=busy||!draft;}
   colorLabel.hidden=draft?.style!=='solid';
   if(draft&&color.value!==draft.color)color.value=draft.color;
   color.disabled=busy||!draft;apply.disabled=busy||!changed()||!previewGood;discard.disabled=busy||!changed();
  }
  function setSource(src){for(const icon of preview.querySelectorAll('img'))icon.src=src;}
  const allowedSource=src=>src==='assets/app-icon.png'||typeof src==='string'&&src.length<=100000&&/^data:image\/png;base64,[A-Za-z0-9+/]+={0,2}$/.test(src);
  function previewDraft(){
   if(!draft)return;
   const id=++revision,selection={...draft};previewGood=false;refresh();
   clearTimeout(timer);
   if(selection.style==='original'){setSource('assets/app-icon.png');previewGood=true;refresh();return;}
   timer=setTimeout(async()=>{
    try{
     const choice=selection.style==='simple'?selection.accent:selection.color;
     const result=await pywebview.api.appearance_icon_preview(selection.style,choice);
     if(id!==revision)return;
     if(!allowedSource(result?.src))throw Error('This icon preview is unavailable.');
     setSource(result.src);previewGood=true;refresh();
    }catch(err){if(id===revision){status.textContent=err.message||'Could not load this icon preview.';refresh();}}
   },90);
  }
  for(const [id,[title,detail]] of Object.entries(captions)){
   const button=e('button',null,'appearance-icon-choice'),info=e('small',detail);button.type='button';
   info.id='studio-icon-choice-detail-'+id;button.setAttribute('aria-label',title);button.setAttribute('aria-describedby',info.id);
   button.append(e('strong',title),info);
   controls.set(id,button);choices.append(button);button.onclick=()=>{if(!draft)return;draft.style=id;status.textContent='';previewDraft();};
  }
  color.oninput=()=>{if(draft&&hex(color.value)){draft.color=color.value;status.textContent='';previewDraft();}};
  function hydrate(force=false){
   if(typeof window.studioIconPreferences!=='function'||typeof window.studioApplyIcon!=='function'){
    if(!draft){setSource('assets/app-icon.png');status.textContent='Icon customization is unavailable in this build.';}refresh();return;
   }
   const actual=normalize(window.studioIconPreferences()),hadChanges=changed();
   const needsPreview=force||!draft||(!hadChanges&&(actual.style!==draft.style||actual.color!==draft.color))||
                    (draft?.style==='simple'&&actual.accent!==draft.accent);
   committed=actual;
   if(force||!draft||!hadChanges)draft={...actual};else draft.accent=actual.accent;
   if(needsPreview)previewDraft();else refresh();
  }
  discard.onclick=()=>{status.textContent='Preview discarded.';hydrate(true);};
  apply.onclick=async()=>{
   if(!changed()||!previewGood||busy)return;
   busy=true;refresh();
   try{
    const result=await window.studioApplyIcon(draft.style,draft.color);
    if(result?.error)throw Error(result.error);
    hydrate(true);
    const surfaces=[['in_app_icon','app logo'],['window_icon','window icon'],['notification_icon','notification-area icon']]
       .filter(([key])=>result?.[key]===true).map(([,label])=>label);
    status.textContent=(surfaces.length?'Updated: '+surfaces.join(', ')+'.':'Icon preference saved. A native icon may update next launch.')+
        ' Windows may cache pinned shortcut icons.';
   }catch(err){status.textContent=err.message||'Could not apply this icon.';}
   finally{busy=false;refresh();}
  };
  const followAccent=new MutationObserver(()=>{if(group.isConnected)hydrate();});
  followAccent.observe(document.documentElement,{attributes:true,attributeFilter:['style']});
  window.addEventListener('pywebviewready',()=>hydrate(),{once:true});
  refresh();setSource('assets/app-icon.png');
  return {group,hydrate};
 }
 const desktopIcon=mountDesktopIconSettings();
 appearance.append(desktopIcon.group);
 function mountAdvancedDesktopAppearance(){
  const panel=e('details',null,'appearance-advanced');panel.append(e('summary','Advanced appearance'));
  panel.append(e('p','Override individual colors in the current look. Use the layout controls above for text size, spacing, rounding and opacity. Reset a color to follow your theme.','note'));
  const groups=[
   ['Surfaces',[['background','Workspace background','--bg'],['panel','Sidebars & dialogs','--panel'],['card','Cards','--panel'],['input','Form fields','--raised']]],
   ['Controls',[['button','Button fill','--raised'],['buttonHover','Button hover','--panel'],['buttonText','Button text','--text'],['highlight','Selected item fill','--raised']]],
   ['Text & lines',[['text','Main text','--text'],['muted','Secondary text','--muted'],['border','Borders','--line'],['divider','Dividers','--line']]],
  ];
  const sample=e('div',null,'advanced-appearance-sample card'),copy=e('div');
  copy.append(e('strong','Live contrast preview'),e('p','Secondary text on a card.','note'));
  const demo=e('span','Sample action','advanced-appearance-sample-button');
  sample.append(copy,demo);panel.append(sample);
  const contrast=e('p','','note advanced-appearance-contrast');contrast.setAttribute('aria-live','polite');panel.append(contrast);
  const controls=[];
  function paletteHex(name){
   const raw=getComputedStyle(document.body).getPropertyValue(name).trim();
   if(/^#[0-9a-f]{6}$/i.test(raw))return raw.toLowerCase();
   if(/^#[0-9a-f]{3}$/i.test(raw))return '#'+[...raw.slice(1)].map(c=>c+c).join('');
   const rgb=raw.match(/^rgba?\((\d+)[, ]+(\d+)[, ]+(\d+)/i);
   return rgb?'#'+rgb.slice(1,4).map(x=>Math.max(0,Math.min(255,Number(x))).toString(16).padStart(2,'0')).join(''):'#808080';
  }
  const valueOf=(prefs,key,name)=>prefs[key]||paletteHex(name);
  function sync(){
   const prefs=window.studioAdvancedAppearancePrefs?.()||{};
   for(const [key,name,input,reset] of controls){
    input.value=valueOf(prefs,key,name);reset.disabled=!prefs[key];input.title=input.value;
   }
   if(!panel.open)return;
   const lum=hex=>[1,3,5].map(i=>parseInt(hex.slice(i,i+2),16)/255)
    .map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4).reduce((sum,v,i)=>sum+v*[.2126,.7152,.0722][i],0);
   const ratio=(fg,bg)=>{const a=lum(fg),b=lum(bg);return (Math.max(a,b)+.05)/(Math.min(a,b)+.05);};
   const surfaces=[['background','--bg'],['panel','--panel'],['card','--panel'],['input','--raised']].map(([key,token])=>valueOf(prefs,key,token));
   const bodyRatio=Math.min(...surfaces.map(bg=>ratio(valueOf(prefs,'text','--text'),bg)));
   const noteRatio=Math.min(...surfaces.map(bg=>ratio(valueOf(prefs,'muted','--muted'),bg)));
   const buttonRatio=Math.min(...[['button','--raised'],['buttonHover','--panel']].map(([key,token])=>ratio(valueOf(prefs,'buttonText','--text'),valueOf(prefs,key,token))));
   contrast.textContent='Lowest contrast: text '+bodyRatio.toFixed(1)+' : 1 · secondary '+noteRatio.toFixed(1)+' : 1 · buttons '+buttonRatio.toFixed(1)+' : 1'+
      (Math.min(bodyRatio,noteRatio,buttonRatio)<4.5?' · Low contrast. Try at least 4.5 : 1 for normal text.':'');
   contrast.classList.toggle('advanced-appearance-warning',Math.min(bodyRatio,noteRatio,buttonRatio)<4.5);
  }
  for(const [title,settings] of groups){
   const group=e('fieldset',null,'appearance-advanced-group');group.append(e('legend',title));
   for(const [key,label,name] of settings){
    const row=e('div',null,'appearance-advanced-row'),text=e('label',label),input=e('input'),reset=e('button','↺');
    input.type='color';input.id='studio-advanced-color-'+key;text.htmlFor=input.id;
    reset.type='button';reset.setAttribute('aria-label','Reset '+label.toLowerCase()+' color');
    input.oninput=()=>{window.studioApplyAdvancedAppearance?.(key,input.value);sync();};
    reset.onclick=()=>{window.studioApplyAdvancedAppearance?.(key,null);sync();};
    row.append(text,input,reset);group.append(row);controls.push([key,name,input,reset]);
   }
   panel.append(group);
  }
  panel.addEventListener('toggle',()=>{if(panel.open)sync();});
  document.addEventListener('studio-appearance-updated',()=>{if(panel.isConnected&&panel.open)sync();});
  return panel;
 }
 appearance.append(mountAdvancedDesktopAppearance());



 const wallpaperSample=appearance.querySelector('.appearance-preview');

 const systemMotion=matchMedia('(prefers-reduced-motion: reduce)');



 const animatedWallpapers=new Set(['black-hole','black-hole-closeup','snowfall','blue-current']);

 let wallpaper=null;

 function paintWallpaper(canvas,mode,sample){

  const ctx=canvas.getContext('2d',{alpha:false});

  if(!ctx)return null;

  let timer=0,last=0,w=0,h=0,dead=false,t=0,field,observer,pixelScale=1;

  const points=Array.from({length:160},(_,i)=>{

   const r=k=>{const p=Math.sin((i+1)*12.9898+k*78.233)*43758.5453;return p-Math.floor(p)};

   return [r(1),r(2),r(3),r(4)];

  });

  const closeup=mode==='black-hole-closeup';
  const isHole=closeup||mode==='black-hole';
  const zoom=closeup?2.45:1;
  const stars=isHole?Array.from({length:560},(_,i)=>{

   const value=k=>{const x=Math.sin((i+11)*41.938+k*71.317)*21475.125;return x-Math.floor(x)};

   const star=Array.from({length:7},(_,k)=>value(k+1));
   // Interleave a denser upper and lower sky with the full-height base field.
   if(i%5===1||i%5===2)star[1]*=.31;
   if(i%5===3||i%5===4)star[1]=.69+star[1]*.31;
   return star;

  }):[];

  const tau=Math.PI*2;
  // A sixteen-second orbit cycle: every animation frequency is an integer
  // harmonic, so the phases and their derivatives agree at the loop seam.
  const holePeriod=16;
  const holePhase=s=>((Math.round(s*1e9)% (holePeriod*1e9))/(holePeriod*1e9))*tau;
  const harmonic=rate=>Math.max(1,Math.round(rate*holePeriod/tau));

  function soft(g,x,y,r,stops){

   const f=g.createRadialGradient(x,y,0,x,y,r);

   for(const [p,c] of stops)f.addColorStop(p,c);

   return f;

  }

  function size(){

   const rw=canvas.clientWidth||innerWidth,rh=canvas.clientHeight||innerHeight;

   const s=Math.min(1,1200/rw,760/rh);

   // Preserve the original logical scene (including apparent star size and
   // route-specific anchor) while rasterizing both black-hole variants at
   // display density. Limit the backing store to a 2560x1600 budget.
   // Other wallpapers retain their existing rasterization and resource use.
   const sw=Math.max(1,Math.round(rw*s)),sh=Math.max(1,Math.round(rh*s));
   const density=isHole?Math.min(Math.max(1,window.devicePixelRatio||1),2,2560/rw,1600/rh):s;
   const bw=Math.max(1,Math.round(rw*density)),bh=Math.max(1,Math.round(rh*density));

   if(w===sw&&h===sh&&canvas.width===bw&&canvas.height===bh)return;

   w=sw;h=sh;canvas.width=bw;canvas.height=bh;
   pixelScale=Math.max(bw/w,bh/h);
   ctx.setTransform(bw/w,0,0,bh/h,0,0);

   field=document.createElement('canvas');field.width=bw;field.height=bh;

   const g=field.getContext('2d');
   g.setTransform(bw/w,0,0,bh/h,0,0);

   g.fillStyle=mode==='snowfall'?'#070e18':mode==='blue-current'?'#030713':'#020309';g.fillRect(0,0,w,h);

   if(mode!=='blue-current'){

    g.fillStyle=soft(g,w*.68,h*.50,Math.max(w,h)*.57,[[0,mode==='snowfall'?'#243b52':'#161e36'],[1,'transparent']]);

    g.fillRect(0,0,w,h);

   }

   if(isHole){

    for(const [x,y,z,b] of stars){

     g.fillStyle='rgba(211,221,255,'+(.13+b*.38)+')';g.beginPath();g.arc(x*w,y*h,.37+z*.63,0,tau);g.fill();

    }

   }

  }

  function glimmer(s){

   ctx.save();

   for(let i=0;i<124;i++){

    const [x,y,z,b,phase,speed,warm]=stars[i],pulse=.5+.5*Math.sin(s*harmonic(.32+speed*.94)+phase*tau);

    const tint=warm>.79?'#ffdbbd':warm<.36?'#accfff':'#dfeafc';

    const xx=w*x,yy=h*y,core=.47+z*z*1.11;

    ctx.fillStyle=tint;

    ctx.globalAlpha=.07+(.27+b*.41)*pulse;

    ctx.beginPath();ctx.arc(xx,yy,core,0,tau);ctx.fill();

    if(i<11&&z>.35){

     ctx.globalAlpha=.06+pulse*pulse*.22;ctx.strokeStyle=tint;ctx.lineWidth=.65;

     const flare=core*(1.55+pulse*1.55);

     ctx.beginPath();ctx.moveTo(xx-flare,yy);ctx.lineTo(xx+flare,yy);

     ctx.moveTo(xx,yy-flare*.75);ctx.lineTo(xx,yy+flare*.75);ctx.stroke();

    }

   }

   ctx.restore();

  }

  // All projected ring layers share one continuous closed orbit. The far half
  // rises over the horizon at the middle, then settles into the side disk.
  // Sine and cosine return exactly to their seam endpoints; no detached arcs.
  let holeGeometry=null;
  // Keep the standard scene on all other pages, but center it inside the
  // actually visible Local Canvas. Layout is sampled only on coalesced route,
  // resize and scroll events, not on wallpaper animation frames.
  const defaultHoleAnchor={x:closeup?.62:.69,y:.55,scale:1};
  let holeTarget=defaultHoleAnchor,holeCurrent=null,anchorFrame=0,anchorResize=null,anchorMutations=null,anchorView=null;
  function sampleHoleAnchor(){
   anchorFrame=0;if(dead||!isHole)return;
   const page=document.getElementById('page');
   const viewport=page?.matches('[data-kind=workflows]:not([hidden])')?page.querySelector('.workflow-viewport'):null;
   const graph=viewport?.querySelector('.workflow-canvas:not(.studio-comfy-editor)');
   if(anchorView!==viewport){if(anchorView)anchorResize?.unobserve(anchorView);anchorView=viewport;if(anchorView)anchorResize?.observe(anchorView)}
   holeTarget=defaultHoleAnchor;
   if(graph&&viewport){
    const bounds=canvas.getBoundingClientRect(),v=viewport.getBoundingClientRect(),g=graph.getBoundingClientRect(),p=page.getBoundingClientRect();
    const left=Math.max(bounds.left,v.left,g.left,p.left),right=Math.min(bounds.right,v.right,g.right,p.right);
    const top=Math.max(bounds.top,v.top,g.top,p.top);let bottom=Math.min(bounds.bottom,v.bottom,g.bottom,p.bottom);
    // The sticky workflow run bar can cover the bottom of the scrollable graph.
    // Center in the unobscured drawing area rather than behind this toolbar.
    const bar=page.querySelector('.workflow-editor>.studio-action-bar')?.getBoundingClientRect();
    if(bar&&bar.right>left&&bar.left<right&&bar.top>top&&bar.top<bottom)bottom=bar.top;
    if(right>left&&bottom>top&&bounds.width>0&&bounds.height>0){
     const base=Math.min(bounds.width,bounds.height)*.115;
     // Fit the continuous disk and outer lens arcs inside the visible graph.
     // This only reduces its size on very narrow or vertically clipped views.
     // The close-up may crop the outer wings, but keep the horizon and upper arc in view.
     const scale=Math.min(1,(right-left)/(base*zoom*(closeup?2.7:5.55)),(bottom-top)/(base*zoom*3.25));
     holeTarget={x:((left+right)/2-bounds.left)/bounds.width,y:((top+bottom)/2-bounds.top)/bounds.height,scale:Math.max(.001,scale)};
    }
   }
   if(!holeCurrent||systemMotion.matches||document.body.classList.contains('reduce-motion'))holeCurrent={...holeTarget};
   if(!document.hidden&&(systemMotion.matches||document.body.classList.contains('reduce-motion')))draw();
  }
  function queueHoleAnchor(){if(!dead&&isHole&&!anchorFrame)anchorFrame=requestAnimationFrame(sampleHoleAnchor)}
  function hole(s){
   if(!holeCurrent)holeCurrent={...holeTarget};
   for(const key of ['x','y','scale']){const d=holeTarget[key]-holeCurrent[key];holeCurrent[key]=Math.abs(d)<.00025?holeTarget[key]:holeCurrent[key]+d*.28}
   const x=w*holeCurrent.x,y=h*holeCurrent.y,r=Math.min(w,h)*.115*zoom*holeCurrent.scale;
   ctx.save();ctx.translate(x,y);
   ctx.fillStyle=soft(ctx,0,0,r*3.6,[[0,'rgba(255,136,64,.19)'],[.34,'rgba(160,79,77,.11)'],[1,'transparent']]);
   ctx.fillRect(-r*3.6,-r*3.6,r*7.2,r*7.2);
   const inclination=-.105;
   function project(rad,angle){
    const sin=Math.sin(angle),xx=rad*Math.cos(angle);
    let yy=rad*.226*sin;
    if(sin<0){
     // Exponential falloff gently flattens the projected lens toward the wings.
     // The sine factor is zero at each wing and preserves matching tangent
     // direction with the near disk. Everything moves on the same projection.
     const farLift=r*(.96+.055*(rad/r-1.1))*Math.exp(-Math.pow(xx/(r*1.31),4));
     yy+=sin*farLift;
    }
    return [xx,yy];
   }
   function trace(target,rad,start,end){
    const segments=Math.max(3,Math.ceil((end-start)*24*Math.sqrt(Math.max(1,pixelScale))));
    for(let k=0;k<=segments;k++){
     const [px,py]=project(rad,start+(end-start)*k/segments);
     if(k===0)target.moveTo(px,py);else target.lineTo(px,py);
    }
   }
   if(!holeGeometry||holeGeometry.r!==r||holeGeometry.pixelScale!==pixelScale){
    const rings=Array.from({length:12},(_,i)=>{
     const rad=r*(1.12+i*.12),rear=new Path2D(),near=new Path2D();
     trace(rear,rad,Math.PI,tau);trace(near,rad,0,Math.PI);
     return {rad,rear,near};
    });
    holeGeometry={r,rings,pixelScale};
   }
   const disk=(front)=>{
    ctx.save();ctx.rotate(inclination);ctx.lineJoin='round';ctx.lineCap='round';
    for(let i=0;i<holeGeometry.rings.length;i++){
     const {rad,rear,near}=holeGeometry.rings[i];
     const opacity=(1-i/16)*(.53+.055*Math.cos(s*harmonic(1.2)+i*.7));
     const warmth=ctx.createLinearGradient(-rad,-r*.15,rad,r*.12);
     warmth.addColorStop(0,'rgba(255,213,155,'+opacity*.93+')');
     warmth.addColorStop(.31,'rgba(255,168,96,'+opacity+')');
     warmth.addColorStop(.60,'rgba(239,122,71,'+opacity*.83+')');
     warmth.addColorStop(1,'rgba(255,168,100,'+opacity*.62+')');
     const orbit=front?near:rear;
     // Restrained diffusion + a fine incandescent core. The same stroke and
     // gradient on both halves join the far arc to both sides of the disk.
     ctx.globalAlpha=.19;ctx.lineWidth=r*(.049+i*.0012);ctx.strokeStyle=warmth;ctx.stroke(orbit);
     ctx.globalAlpha=1;ctx.lineWidth=r*(.018+(i%3)*.005);ctx.stroke(orbit);
    }
    const a0=front?0:Math.PI,a1=front?Math.PI:tau;
    for(let j=0;j<22;j++){
     const [a,b,c,d]=points[j+27],rad=r*(1.17+b*1.31);
     const speed=harmonic(.27+(1-b)*.83);
     const phase=(a*tau+s*speed+.12*(Math.sin(s+b*tau)-Math.sin(b*tau))+tau)%tau,trail=.10+c*.54;
     const brightness=(.29+d*.48)*(.75+.25*Math.sin(s*harmonic(.73)+a*tau));
     for(let tail=0;tail<4;tail++){
      const end=phase-trail*tail*.24,start=end-trail*.27;
      for(const wrap of [0,tau]){
       const startArc=Math.max(a0,start+wrap),endArc=Math.min(a1,end+wrap);
       if(endArc<=startArc)continue;
       // Fade continuously through the side seams; the front/rear draw
       // ordering handles occlusion, not an unrelated orbit or phase.
       const mid=(startArc+endArc)/2;
       const lensShade=1-.17*Math.max(0,-Math.sin(mid));
       ctx.globalAlpha=brightness*(1-tail*.22)*lensShade;
       ctx.strokeStyle=j%3?'#ffc185':'#ffe4ad';ctx.lineWidth=r*(.014+d*.020);
       ctx.beginPath();trace(ctx,rad,startArc,endArc);ctx.stroke();
      }
     }
    }
    ctx.globalAlpha=1;
    for(let i=0;i<32;i++){
     const [a,b,c,d]=points[i],phase=(a*tau+s*harmonic(.31+c*.44)+.09*(Math.sin(s+b*tau)-Math.sin(b*tau))+tau)%tau;
     if((phase<Math.PI)!==front)continue;
     const rad=r*(1.25+b*1.42),[px,py]=project(rad,phase);
     const shade=1-.18*Math.max(0,-Math.sin(phase));
     ctx.fillStyle='rgba(255,199,131,'+((.19+d*.51)*shade)+')';ctx.beginPath();
     ctx.ellipse(px,py,.45+d*1.2,.40+d*.63,-.08,0,tau);ctx.fill();
    }
    ctx.restore();
   };
   disk(false);
   ctx.beginPath();ctx.arc(0,0,r*1.026,0,tau);ctx.fillStyle='#020205';ctx.fill();
   const rim=ctx.createLinearGradient(-r,-r,r,r);
   rim.addColorStop(0,'#ffe3af');rim.addColorStop(.43,'#ffad67');rim.addColorStop(.76,'#933d30');rim.addColorStop(1,'#4f2531');
   ctx.strokeStyle=rim;ctx.lineWidth=r*.036;ctx.shadowColor='#ff994f';ctx.shadowBlur=r*.095*pixelScale;ctx.stroke();ctx.shadowBlur=0;
   disk(true);
   ctx.restore();
  }

  function snow(s){

   for(const [x,y,z,b] of points){

    const near=z*z*z,yy=((y*h+s*(20+79*near))%(h+24))-10;

    const drift=Math.sin(s*(.45+b*.60)+y*18)*(5+19*z)+s*7*near;

    const xx=((x*w+drift+w)%(w+20))-10;

    const radius=.55+near*3.8;

    if(z>.69){

     ctx.strokeStyle='rgba(177,207,239,'+(.12+near*.24)+')';ctx.lineWidth=radius*1.1;

     ctx.lineCap='round';ctx.beginPath();ctx.moveTo(xx-1,yy-radius*2.2);ctx.lineTo(xx,yy);ctx.stroke();

    }

    ctx.fillStyle='rgba(231,246,255,'+(.22+z*.53)+')';ctx.beginPath();

    ctx.arc(xx,yy,radius,0,7);ctx.fill();

   }

  }

  function blue(s){

   const lx=w*.69+Math.cos(s*.24)*w*.064,ly=h*.47+Math.sin(s*.29)*h*.08;

   ctx.fillStyle=soft(ctx,lx,ly,Math.max(w,h)*.52,[[0,'rgba(18,79,165,.62)'],[.54,'rgba(5,26,76,.42)'],[1,'transparent']]);

   ctx.fillRect(0,0,w,h);

   for(let i=0;i<26;i++){

    const lift=(i-12)*h*.008+(i%6)*h*.003,drift=Math.sin(s*.35+i*.11)*h*.046;

    const g=ctx.createLinearGradient(w*.13,0,w,0);

    g.addColorStop(0,'transparent');g.addColorStop(.43,'rgba(10,93,199,.24)');

    g.addColorStop(.76,'rgba(89,191,255,'+(.19+((i*7)%9)*.021)+')');g.addColorStop(1,'transparent');

    ctx.strokeStyle=g;ctx.lineWidth=.65+(i%5)*.28;

    ctx.beginPath();ctx.moveTo(w*.13,h*.76+lift);

    ctx.bezierCurveTo(w*.50,h*(.92-(i%6)*.012)+drift+lift,w*.65,h*(.15+(i%8)*.015)+drift+lift,w*1.02,h*.32+lift);ctx.stroke();

   }

  }

  function draw(){

   size();ctx.drawImage(field,0,0,w,h);

   if(isHole){const phase=holePhase(t);glimmer(phase);hole(phase);}else if(mode==='snowfall')snow(t);else blue(t);

   if(sample?.offsetWidth){const g=sample.getContext('2d');if(g){

    const width=canvas.width,height=Math.min(canvas.height,width*sample.height/sample.width);

    g.drawImage(canvas,0,(canvas.height-height)/2,width,height,0,0,sample.width,sample.height);

   }}

  }

  function schedule(){

   if(dead||timer||document.hidden||systemMotion.matches||document.body.classList.contains('reduce-motion'))return;

   // Higher-density buffers take longer to draw. Keep the intended ~16 Hz
   // cadence rather than adding that rendering cost to every timer interval.
   // Allow breathing room on slow devices instead of a zero-delay busy loop.
   const delay=isHole?Math.max(8,63-(performance.now()-last)):63;
   timer=setTimeout(()=>{timer=0;if(dead||document.hidden)return;const now=performance.now();t+=Math.min(80,now-last)/1000;last=now;draw();schedule()},delay);

  }

  function sync(){

   clearTimeout(timer);timer=0;

   if(dead||document.hidden)return;

   last=performance.now();if(isHole&&(systemMotion.matches||document.body.classList.contains('reduce-motion')))holeCurrent={...holeTarget};draw();schedule();

  }

  observer=new ResizeObserver(()=>{if(!document.hidden)draw();queueHoleAnchor()});observer.observe(canvas);
  if(isHole){
   const page=document.getElementById('page');
   anchorResize=new ResizeObserver(queueHoleAnchor);if(page)anchorResize.observe(page);
   anchorMutations=new MutationObserver(queueHoleAnchor);if(page)anchorMutations.observe(page,{childList:true,subtree:true,attributes:true,attributeFilter:['data-kind','hidden']});
   document.addEventListener('scroll',queueHoleAnchor,true);window.addEventListener('resize',queueHoleAnchor);
   sampleHoleAnchor();
  }

  sync();

  return {sync,dispose(){dead=true;clearTimeout(timer);observer.disconnect();cancelAnimationFrame(anchorFrame);anchorResize?.disconnect();anchorMutations?.disconnect();document.removeEventListener('scroll',queueHoleAnchor,true);window.removeEventListener('resize',queueHoleAnchor)}};

 }

 function syncBackgroundMotion(){

  wallpaper?.sync();

  const video=backdrop.querySelector('video');

  if(!video)return;

  if(systemMotion.matches||document.body.classList.contains('reduce-motion')||document.hidden){video.pause();return}

  video.play().catch(()=>{});

 }

 systemMotion.addEventListener('change',syncBackgroundMotion);

 document.addEventListener('visibilitychange',syncBackgroundMotion);

 appearance.addEventListener('input',syncBackgroundMotion);

 new MutationObserver(syncBackgroundMotion).observe(document.body,{attributes:true,attributeFilter:['class']});

 function showBackground(state){

  const {mode:requested,url,video}=state||{};

  const mode=(['default','custom'].includes(requested)||animatedWallpapers.has(requested))&&(requested!=='custom'||url)?requested:'default';

  backgroundSelect.value=mode;

  backgroundSelect.querySelector('[value=custom]').disabled=!url;

  backdrop.dataset.mode=mode;

  wallpaper?.dispose();wallpaper=null;

  backdrop.replaceChildren();wallpaperSample?.querySelector('canvas')?.remove();

  document.body.classList.toggle('studio-has-backdrop',mode!=='default');

  if(mode==='custom'){

   const media=e(video?'video':'img');

   if(video){media.muted=true;media.loop=true;media.playsInline=true;media.preload='metadata'}

   else media.alt='';

   media.onerror=()=>{backgroundStatus.textContent='This background file could not be displayed. Choose another picture or video.'};

   media.src=url;backdrop.append(media);syncBackgroundMotion();

  }else if(animatedWallpapers.has(mode)){

   const canvas=e('canvas',null,'studio-wallpaper-canvas');backdrop.append(canvas);

   const sample=e('canvas',null,'studio-wallpaper-sample');sample.width=760;sample.height=132;sample.setAttribute('aria-hidden','true');

   wallpaperSample?.prepend(sample);wallpaper=paintWallpaper(canvas,mode,sample);

  }

 }

 function initBackground(){

  let current;

  async function update(request){

   backgroundSelect.disabled=backgroundFile.disabled=true;

   backgroundStatus.textContent='';

   try{

    const result=await request();

    if(result){showBackground(result);current={...result,mode:backgroundSelect.value};if(typeof result.native_glass==='boolean')document.body.dataset.nativeGlass=String(document.body.dataset.studioStyle==='glass'&&result.native_glass===true)}

   }catch(error){

    if(current)backgroundSelect.value=current.mode;

    backgroundStatus.textContent=String(error);

   }finally{backgroundSelect.disabled=backgroundFile.disabled=false}

  }

  backgroundSelect.onchange=()=>update(()=>pywebview.api.appearance_background(backgroundSelect.value));

  backgroundFile.onclick=()=>update(()=>pywebview.api.choose_appearance_background());

  update(()=>pywebview.api.appearance_background());

 }

 if(window.pywebview?.api)initBackground();else window.addEventListener('pywebviewready',initBackground,{once:true});

 const completion=e('div',null,'settings-row studio-notification-preferences');completion.append(e('strong','Generation completion'));

 for(const [key,label] of [['studioCompletionChime','Play a soft chime'],['studioCompletionNotification','Notify when the app is in the background']]){

  const wrap=e('label',null,'actions'),box=e('input');box.type='checkbox';box.setAttribute('role','switch');box.checked=localStorage[key]==='true';

  box.onchange=async()=>{if(key==='studioCompletionNotification'&&box.checked){try{if(!globalThis.Notification||await Notification.requestPermission()!=='granted')box.checked=false}catch{box.checked=false}}localStorage[key]=String(box.checked)};

  box.dataset.settingKey=key;wrap.append(box,e('span',label));completion.append(wrap)

 }

 appearance.append(completion);

 const settings=e('button',null,'nav app-settings-nav'),circle=e('span','⚙','settings-circle');settings.dataset.page='settings';settings.append(circle,e('span','Settings'));aside.append(settings);

 async function openInstalledModels(){

  const dialog=e('dialog',null,'studio-installed-models');

  const title=e('h2','Installed models and backends');

  const summary=e('p','','note');

  summary.setAttribute('role','status');

  const list=e('div',null,'studio-installed-list');

  list.setAttribute('aria-label','Installed models and backends');

  const actions=e('div',null,'actions');

  const all=e('button','Select all'),none=e('button','Deselect all');

  const repair=e('button','Fix selected'),remove=e('button','Uninstall selected');

  const close=e('button','Close');

  let selected=new Set(),rows=[],busy=false,loaded=false;

  const expanded=new Set();

  const key=row=>JSON.stringify([row.kind,row.id]);

  const chosen=()=>rows.filter(row=>selected.has(key(row)));

  function sync(){

   const picked=chosen();

   for(const button of list.querySelectorAll('button'))button.setAttribute('aria-pressed',String(selected.has(button.dataset.key)));

   all.disabled=busy||!loaded||selected.size===rows.length;

   none.disabled=busy||!selected.size;

   remove.disabled=busy||!picked.some(row=>row.removable);

   repair.disabled=busy||!picked.some(row=>row.repair);

   close.disabled=busy;

  }

  function render(){

   list.replaceChildren();

   for(const row of rows){

    const button=e('button',null,'studio-installed-row');

    button.dataset.key=key(row);

    button.title=row.kind==='backend'?row.id:row.name;

    button.append(e('strong',row.name),e('small',(row.kind==='backend'?'Backend':'Model')+' · '+row.detail,'note'));

    if(row.block_reason)button.append(e('small',row.block_reason,'note'));

    button.onclick=()=>{

     if(busy)return;

     const id=key(row);

     if(selected.has(id))selected.delete(id);else selected.add(id);

     summary.textContent=selected.size+' selected';

     sync();

    };

    if(row.kind!=='backend'){list.append(button);continue}

    const item=e('div',null,'studio-installed-backend');

    const details=e('details'),names=row.dependencies||[];

    const nameList=e('ul');

    for(const name of names)nameList.append(e('li',name));

    details.open=expanded.has(key(row));

    details.ontoggle=()=>{if(details.open)expanded.add(key(row));else expanded.delete(key(row))};

    details.append(e('summary',names.length+' installed '+(names.length===1?'model requires':'models require')+' this backend'),

     names.length?nameList:e('p','No model in the installed library is linked to this backend.','note'));

    item.append(button,details);list.append(item);

   }

   sync();

  }

  async function refresh(){

   const inventory=await pywebview.api.settings_model_inventory();

   if(!dialog.open)return;

   const keys=inventory.rows.map(key);

   const changed=JSON.stringify(inventory.rows)!==JSON.stringify(rows);

   rows=inventory.rows;loaded=true;

   if(changed||!list.childElementCount){

    const valid=new Set(keys);

    selected=new Set([...selected].filter(id=>valid.has(id)));

    render();

   }

  }

  all.onclick=()=>{selected=new Set(rows.map(key));summary.textContent=selected.size+' selected';sync()};

  none.onclick=()=>{selected.clear();summary.textContent='Selection cleared';sync()};

  close.onclick=()=>dialog.close();

  dialog.addEventListener('cancel',event=>{if(busy)event.preventDefault()});

  remove.onclick=async()=>{

   busy=true;sync();

   try{

    const plan=await pywebview.api.settings_uninstall_plan(chosen().map(({id,kind})=>({id,kind})));

    if(!plan.names.length){summary.textContent='The selected items can’t be removed here.';return}

    const confirmation=e('dialog',null,'studio-installed-confirmation');

    const heading=e('h2',plan.all?'Are you sure you want to uninstall all?':'Uninstall the selected items?');

    const items=e('ul');

    for(const name of plan.names)items.append(e('li',name));

    const controls=e('div',null,'actions'),accept=e('button','Uninstall','primary'),cancel=e('button','Cancel');

    controls.append(cancel,accept);

    confirmation.append(heading);

    if(plan.backends?.length){

     confirmation.append(e('p','Removing these backends also deletes the listed installed models that require them. Shared backends may affect other apps.'));

     for(const backend of plan.backends){

      const details=e('details'),models=e('ul');

      details.append(e('summary',backend.name+' · '+backend.models.length+' dependent '+(backend.models.length===1?'model':'models')),e('p',backend.path,'note'));

      for(const name of backend.models)models.append(e('li',name));

      if(models.childElementCount)details.append(models);

      confirmation.append(details);

     }

    }

    if(plan.kept?.length)confirmation.append(e('p','Kept: '+plan.kept.join(', '),'note'));

    confirmation.append(e('p','Items to remove'),items,controls);

    document.body.append(confirmation);

    const ok=await new Promise(resolve=>{

     accept.onclick=()=>confirmation.close('confirm');cancel.onclick=()=>confirmation.close();

     confirmation.addEventListener('close',()=>{resolve(confirmation.returnValue==='confirm');confirmation.remove()},{once:true});

     confirmation.showModal();

    });

    if(ok){

     const result=await pywebview.api.settings_uninstall(plan.token,true);

     selected.clear();

     summary.textContent=result.removed.length+' uninstalled.'+(result.errors.length?' '+result.errors.join(' · '):'');

     await refresh();

    }

   }catch(error){summary.textContent=String(error)}finally{busy=false;sync()}

  };

  repair.onclick=async()=>{

   busy=true;sync();

   const unique=new Set(),skipped=[];

   try{

    for(const row of chosen()){

     if(!row.repair){skipped.push(row.name);continue}

     if(!dialog.open)break;

     if(row.kind==='ollama'){

      if(window.confirm('Check and re-download any missing files for '+row.name+'?'))

       summary.textContent=await pywebview.api.settings_repair_ollama(row.id,true);

      continue;

     }

     if(row.kind==='backend'&&unique.has(row.repair))continue;

     const existing=new Set(document.querySelectorAll('dialog[open]'));

     if(row.kind==='backend'){

      unique.add(row.repair);

      await window.reviewEngine(row.repair);

     }else await window.reviewCatalogInstall(row,message=>{summary.textContent=message});

     const review=[...document.querySelectorAll('dialog[open]')].find(item=>!existing.has(item));

     if(review)await new Promise(resolve=>review.addEventListener('close',resolve,{once:true}));

    }

    if(skipped.length)summary.textContent+=' No repair is available for '+skipped.join(', ')+'.';

   }catch(error){summary.textContent=String(error)}finally{busy=false;sync()}

  };

  const footer=e('footer',null,'studio-installed-footer');

  const protection=e('p','Removing a backend also removes the listed models that require it. Expand a backend to review those models.','note');

  actions.append(all,none,repair,close);

  footer.append(protection,remove);

  dialog.append(title,actions,list,summary,footer);

  document.body.append(dialog);

  dialog.showModal();sync();

  const update=()=>refresh().catch(error=>{summary.textContent=String(error)});

  const timer=setInterval(()=>{if(!busy)update()},2500);

  dialog.addEventListener('close',()=>{clearInterval(timer);dialog.remove()},{once:true});

  summary.textContent='Select one or more entries to uninstall or repair.';

  await update();

 }

 const resetSettingsDescriptions={
  general:'Resets close behavior, tray and elevation preferences, the live task panel, and generation notifications. It does not change Windows notification permissions.',
  appearance:'Resets the active look, wallpaper choice and app icon. Saved looks and wallpaper files stay on your PC.',
  performance:'Resets GPU routing, RAM and VRAM limits, and fan preferences. Running jobs and engines are not restarted.',
  models:'Resets simultaneous downloads and the default Hi3D choice. Models, paths, queued downloads, and per-workflow choices stay unchanged.',
  chat:'Resets the chat memory budget. Chats, attachments, and projects are kept.',
  connections:'Clears the default SearXNG server. Your accounts, keys, phone pairing, and active connections stay unchanged.',
  troubleshooting:'Closes the diagnostic panels in this view. Nothing is repaired, removed, or restarted.'
 };

 function mountResetSettings(panel,id,label){
  const action=e('button',id==='troubleshooting'?'Reset view':'Reset to defaults','studio-settings-reset-action');
  action.type='button';action.setAttribute('aria-label','Reset '+label+' '+(id==='troubleshooting'?'view':'to defaults'));
  const feedback=e('p','','note studio-settings-reset-feedback');feedback.setAttribute('role','status');feedback.hidden=true;
  let busy=false;
  const status=message=>{feedback.textContent=message;feedback.hidden=!message;};
  async function run(approved){if(approved===true&&id==='appearance')await window.studioFlushAppearanceSaves?.();return pywebview.api.reset_settings_section(id,approved);}
  action.onclick=async()=>{
   if(busy)return;
   busy=true;action.disabled=true;status('');
   try{
    if(typeof pywebview.api.reset_settings_section!=='function')throw Error('Reset is not available in this build.');
    const preview=await run(false);
    if(!preview||preview.section!==id||preview.applied===true)throw Error('Could not review this reset.');
    const dialog=e('dialog',null,'studio-dialog studio-settings-reset-dialog');
    const title=e('h2','Reset '+label+'?'),description=e('p',resetSettingsDescriptions[id],'note');
    title.id='studio-settings-reset-title-'+id;dialog.setAttribute('aria-labelledby',title.id);
    const facts=e('p',typeof preview.notice==='string'?preview.notice:'','note');
    const row=e('div',null,'actions'),cancel=e('button','Cancel'),confirm=e('button',id==='troubleshooting'?'Reset view':'Reset to defaults','primary');
    cancel.type=confirm.type='button';cancel.onclick=()=>dialog.close();
    dialog.append(title,description,facts,row);row.append(cancel,confirm);
    dialog.addEventListener('close',()=>{dialog.remove();busy=false;action.disabled=false;if(action.isConnected)action.focus();},{once:true});
    confirm.onclick=async()=>{
     confirm.disabled=cancel.disabled=true;
     dialog.oncancel=event=>event.preventDefault();
     try{
      const result=await run(true);
      if(!result||result.section!==id||result.applied!==true)throw Error(result?.notice||'This section was not reset.');
      panel.dispatchEvent(new CustomEvent('studio-settings-section-reset',{detail:result}));
      if(id==='troubleshooting')for(const item of panel.querySelectorAll('details[open]'))item.open=false;
      status(result.notice||'Defaults restored.');dialog.close();
     }catch(error){
      facts.textContent=error.message||'Could not reset this section.';
      confirm.disabled=cancel.disabled=false;dialog.oncancel=null;
     }
    };
    document.body.append(dialog);dialog.showModal();cancel.focus();
   }catch(error){status(error.message||'Could not review this reset.');busy=false;action.disabled=false;}
  };
  return {action,feedback};
 }

 function settingsNavigation(){

  const shell=e('div',null,'studio-settings-layout'),menu=e('nav',null,'studio-settings-menu'),body=e('div',null,'studio-settings-body');

  menu.setAttribute('aria-label','Settings sections');menu.setAttribute('role','tablist');

  const syncDirection=()=>menu.setAttribute('aria-orientation',getComputedStyle(menu).display==='flex'?'horizontal':'vertical');

  const directionWatch=new ResizeObserver(()=>{if(!menu.isConnected){directionWatch.disconnect();return}syncDirection()});

  requestAnimationFrame(()=>{if(menu.isConnected){syncDirection();directionWatch.observe(menu)}});

  const groups={},buttons={};

  const sections=[

   ['general','General','Window behavior, notifications, and desktop preferences.'],

   ['appearance','Appearance','Themes, layout, and wallpaper.'],

   ['performance','Performance','GPU routing, memory, and fan controls.'],

   ['models','Models & storage','Download settings and where your model files live.'],
   ['model-connections','Model Connections','Find existing models and connect local AI backends.'],

   ['chat','Chat & memory','Choose how much Creative Studio remembers.'],

   ['connections','Connections','Connect to Phone, web search, and connected accounts.'],

   ['troubleshooting','Troubleshooting','Check app health, repair dependencies, and inspect backends.']

  ];

  function choose(id,focus=false){

   if(!Object.hasOwn(groups,id))id='general';

   for(const [name,panel] of Object.entries(groups)){

    panel.hidden=id!==name;buttons[name].tabIndex=id===name?0:-1;

    buttons[name].setAttribute('aria-selected',String(id===name));

   }

   try{localStorage.setItem('studio-settings-section',id)}catch{}

   page.scrollTop=0;

   if(id==='appearance')desktopIcon.hydrate();
   if(id==='model-connections')groups[id].dispatchEvent(new Event('studio-model-connections-open'));
   if(focus)buttons[id].focus();

  }

  for(const [i,[id,label,intro]] of sections.entries()){

   const button=e('button',label,'studio-settings-tab'),panel=e('section',null,'studio-settings-section');

   button.type='button';button.id='studio-settings-tab-'+id;panel.id='studio-settings-panel-'+id;

   button.setAttribute('role','tab');button.setAttribute('aria-controls',panel.id);

   panel.setAttribute('role','tabpanel');panel.setAttribute('aria-labelledby',button.id);

   const header=e('header',null,'studio-settings-section-head'),title=e('div',null,'studio-settings-section-heading');
   const reset=id==='model-connections'?null:mountResetSettings(panel,id,label);
   title.append(e('h2',label,'studio-settings-section-title'),e('p',intro,'note'));
   header.append(title);if(reset){header.append(reset.action);panel.append(header,reset.feedback)}else panel.append(header);

   groups[id]=panel;buttons[id]=button;

   button.onclick=()=>choose(id);

   button.onkeydown=event=>{

    const previous=(i+sections.length-1)%sections.length,next=(i+1)%sections.length;

    const horizontal=getComputedStyle(menu).display==='flex';

    const keys=horizontal?{ArrowLeft:previous,ArrowRight:next}:{ArrowUp:previous,ArrowDown:next};

    keys.Home=0;keys.End=sections.length-1;

    if(!Object.hasOwn(keys,event.key))return;

    event.preventDefault();choose(sections[keys[event.key]][0],true);

   };

   menu.append(button);body.append(panel);

  }

  shell.append(menu,body);page.append(shell);

  window.studioChooseSettingsSection=choose;

  choose(localStorage.getItem('studio-settings-section')||'general');

  return groups;

 }

 settings.onclick=async()=>{

  document.querySelectorAll('.nav').forEach(n=>n.classList.toggle('active',n===settings));page.dataset.kind='settings';page.replaceChildren();page.hidden=false;frame.hidden=true;document.querySelector('#title').textContent='Settings';document.querySelector('#subtitle').textContent='Manage Creative Studio';

  const groups=settingsNavigation(),resetControls=new Map();
  const registerReset=(key,callback)=>resetControls.set(key,callback);
  for(const [section,panel] of Object.entries(groups)){
   panel.addEventListener('studio-settings-section-reset',event=>{
    const state=event.detail||{};
    for(const [key,value] of Object.entries(state.values||{}))resetControls.get(key)?.(value);
    if(section==='general'){
     for(const box of completion.querySelectorAll('input[data-setting-key]')){
      if(state.client_defaults?.[box.dataset.settingKey]!==false)continue;
      box.checked=false;
      try{localStorage.removeItem(box.dataset.settingKey);}catch{}
     }
    }
    if(section==='models'&&state.client_defaults?.['studio-hi3d-default']===false){
     resetControls.get('studio-hi3d-default')?.(false);
     try{localStorage.removeItem('studio-hi3d-default');}catch{}
    }
    if(section==='appearance'){
     if(state.appearance)Promise.resolve(window.studioResetAppearanceDefaults?.(state.appearance)).then(()=>desktopIcon.hydrate(true)).catch(()=>{});
     if(state.background?.mode==='default')initBackground();
    }
   });
  }

  const card=e('div',null,'card'),status=e('p','','note');groups.appearance.append(appearance);groups.performance.append(card);

  if(typeof window.studioMountAppReleaseSettings==='function')groups.general.append(window.studioMountAppReleaseSettings());
  const notifications=e('section',null,'card');notifications.append(e('h3','Notifications'),completion);groups.general.append(notifications);

  const generalStatus=e('p','','note'),modelStatus=e('p','','note');

  generalStatus.setAttribute('role','status');modelStatus.setAttribute('role','status');

  card.append(e('h3','Memory & GPU'),e('p','System RAM can help supported models fit when GPU memory is limited. It may slow generation.','note'));

  try{

   const repair=e('section',null,'card');

   const check=e('button','Check and repair dependencies');

   check.onclick=()=>window.reviewEngine('all');

   repair.append(e('h2','Installation and repair'),e('p','Check shared tools and install missing components. Choose optional models in Manage Models.','note'),check);

   groups.troubleshooting.append(repair);

   const manage=e('button','Delete or repair models');

   manage.onclick=()=>openInstalledModels();

   repair.append(manage);

   const phone=e('section',null,'card connection-path-card'),localBadge=e('span','Off','connection-path-badge');
   const pair=e('button','Start secure Wi-Fi');
   const plainWifi=e('button','Start unencrypted Wi-Fi (session only)');
   const securePair=e('button','Use my own trusted certificate');
   const generateLan=e('button','Create secure Wi-Fi setup','primary'),exportLan=e('button','Export public certificate');exportLan.hidden=true;
   const generatedLanGuide=e('div',null,'connection-options');generatedLanGuide.hidden=true;
   const lanFingerprint=e('code');lanFingerprint.style.overflowWrap='anywhere';
   const secureSteps=e('div',null,'connection-options');
   secureSteps.append(e('h3','Set up trusted HTTPS on this Wi-Fi'),e('p','1. Create a secure setup. This prepares the PC without starting a connection or installing any trust.','note'));
   const lanStep=e('p','','note');lanStep.setAttribute('role','status');secureSteps.append(lanStep);
   const appleTrust=e('a','Apple’s certificate trust instructions');appleTrust.href='https://support.apple.com/en-us/102390';appleTrust.target='_blank';appleTrust.rel='noopener noreferrer';
   generatedLanGuide.append(e('h3','2. Trust this PC on your iPhone'),e('p','Export the public .cer file and transfer only that file to your own iPhone. Install the matching certificate profile in Settings. Verify its fingerprint before enabling full trust in Settings › General › About › Certificate Trust Settings. Never approve a certificate someone else sent you or bypass a browser warning.','note'),e('p','Certificate fingerprint (SHA-256):','note'),lanFingerprint,exportLan,appleTrust);
   const accessGuide=e('p','3. Start secure Wi-Fi and open the exact HTTPS address shown here. 4. On your phone choose Request access, match the phrase and approve it below. You can still use a pairing code instead. Enable Remember this phone to keep the approval for up to 30 days. Keep this PC address stable; replace an expired certificate and remove its old iPhone trust.','note');
   const approvalBox=e('div',null,'connection-options');approvalBox.hidden=true;
   const approvalStatus=e('p','','note'),approvalRows=e('div');approvalStatus.setAttribute('role','status');
   approvalBox.append(e('h3','Approve your phone'),e('p','Only approve a request when the same phrase is visible on your own phone. An approval is for this request only.','note'),approvalRows,approvalStatus);
   let lanGenerated=false;
   const savedLanRemove=e('button','Remove secure Wi-Fi setup');savedLanRemove.hidden=true;
   const savedLanInfo=e('p','','note');savedLanInfo.setAttribute('role','status');let lanSaved=false;
   const forgetPhone=e('button','Forget paired phone');forgetPhone.hidden=true;
   const rememberedStatus=e('p','','note');rememberedStatus.setAttribute('role','status');
   const vpnPair=e('button','Start private VPN HTTPS');vpnPair.disabled=true;
   const phoneHelp=e('p','Use this when your phone and PC are on the same Wi-Fi. Keep Creative Studio open on the PC.','note');
   const lanHelp=e('p','Local HTTP is unencrypted and cannot safely remember a phone. To pair once for up to 30 days, set up HTTPS with a PEM certificate for this PC’s private IP, issued by a CA trusted by Windows and your iPhone, and its matching private key. Keep the same PC and phone Wi-Fi IPs. No certificates are installed for you.','note');
   const vpnHelp=e('p','Away from home: both devices must already be signed in to the same private Tailscale network. A trusted HTTPS certificate for this PC’s Tailscale hostname is required. No public address is exposed.','note');
   const vpnStatus=e('p','Checking private VPN readiness…','note');vpnStatus.setAttribute('role','status');
   const phoneStatus=e('p','','note');phoneStatus.setAttribute('role','status');
   const phoneLinks=e('div');
   const fallbackCode=e('details',null,'connection-options'),fallbackCodeText=e('p','','note');fallbackCode.hidden=true;
   fallbackCode.append(e('summary','Use a pairing code instead'),fallbackCodeText);
   const phoneCodeRow=e('div',null,'actions');
   function mountPairingCopy(row,query,display){
    const copy=e('button','Copy pairing code'),fallback=e('input');
    copy.type='button';fallback.type='text';fallback.readOnly=true;fallback.inputMode='none';
    fallback.setAttribute('aria-label','Selected pairing code');fallback.hidden=true;row.hidden=true;
    copy.onclick=async()=>{
     copy.disabled=true;
     try{
      const state=await query();
      const current=display(state);
      if(!current){fallback.hidden=true;fallback.value='';return;}
      try{await navigator.clipboard.writeText(current);copy.textContent='Copied';}
      catch{fallback.hidden=false;fallback.value=current;fallback.focus();fallback.select();copy.textContent='Code selected';}
     }catch{copy.textContent='Code unavailable';}
     finally{copy.disabled=false;}
    };
    row.append(copy,fallback);
    return code=>{
     row.hidden=!code;
     if(!code||fallback.value!==code){fallback.hidden=true;fallback.value='';copy.textContent='Copy pairing code';}
     return code;
    };
   }
   const updateLocalCopy=mountPairingCopy(phoneCodeRow,()=>pywebview.api.phone_access('status'),
    state=>{showPhone(state);return localPairCode(state);});
   const safePairCode=code=>typeof code==='string'&&/^[0-9]{8}$/.test(code)?code:'';
   const localPairCode=state=>state?.running&&state?.mode!=='relay-https'&&!state?.paired?safePairCode(state.code):'';
   const phoneButtons=e('div',null,'actions connection-primary-actions');phoneButtons.append(pair,generateLan,forgetPhone);
   const secureOptions=e('details',null,'connection-options');
   const secureActions=e('div',null,'actions');secureActions.append(securePair,vpnPair,plainWifi);
   secureOptions.append(e('summary','Advanced: trusted HTTPS or private VPN'),lanHelp,vpnHelp,secureActions,vpnStatus);
   const localHead=e('div',null,'connection-path-heading');localHead.append(e('h2','Connect to Phone'),localBadge);
   phone.append(e('span','Local Wi-Fi','connection-path-kicker'),localHead,phoneHelp,secureSteps,generatedLanGuide,phoneButtons,accessGuide,phoneStatus,
    phoneLinks,approvalBox,fallbackCode,phoneCodeRow,rememberedStatus,savedLanInfo,savedLanRemove,secureOptions);
   groups.connections.append(phone);
   let phoneRunning=false,vpnAvailable=false,phoneBusy=false,relayBlocksLocal=false,approvalBusy=false,approvalWanted=false,approvalKey='',approvalTimer=0,approvalFlight=false;
   function syncPhoneButtons(){
    pair.hidden=!phoneRunning&&!lanSaved;
    pair.disabled=phoneBusy||relayBlocksLocal;
    plainWifi.hidden=phoneRunning||lanSaved;plainWifi.disabled=phoneBusy||relayBlocksLocal;
    accessGuide.hidden=!lanSaved;
    lanStep.textContent=lanSaved?'Secure setup saved. Complete iPhone trust before opening the HTTPS link.':'No secure Wi-Fi setup has been saved yet.';
    securePair.disabled=phoneBusy||relayBlocksLocal;securePair.hidden=phoneRunning||lanSaved;generateLan.hidden=phoneRunning||lanSaved;generateLan.disabled=phoneBusy||relayBlocksLocal;exportLan.hidden=!lanGenerated;exportLan.disabled=phoneBusy;generatedLanGuide.hidden=!lanGenerated;savedLanRemove.hidden=!lanSaved||phoneRunning;savedLanRemove.disabled=phoneBusy||relayBlocksLocal;
    vpnPair.disabled=phoneBusy||relayBlocksLocal||!vpnAvailable;vpnPair.hidden=phoneRunning;
    forgetPhone.disabled=phoneBusy||relayBlocksLocal;
   }
   const showPhone=state=>{
    const relayOwnsPhone=(state.mode==='relay-https'&&(state.running===true||state.status==='preparing'));
    relayBlocksLocal=relayOwnsPhone;
    phoneRunning=state.running===true&&state.mode!=='relay-https';
    localBadge.textContent=relayOwnsPhone?'Internet in use':phoneRunning?(state.paired?'Paired':'Running'):'Off';
    localBadge.dataset.enabled=String(phoneRunning);
    pair.textContent=phoneRunning?'Stop phone connection':'Start saved secure Wi-Fi';
    approvalWanted=phoneRunning&&state.mode==='lan-https'&&state.remember_available===true&&!state.paired;
    approvalBox.hidden=!approvalWanted;
    if(approvalWanted)queueApproval(0);else {clearTimeout(approvalTimer);approvalTimer=0;approvalKey='';approvalRows.replaceChildren();approvalStatus.textContent='';}
    const code=localPairCode(state);
    const text=state.paired?'A phone is paired.':approvalWanted?'Request access from your phone and match the phrase below.':code?'Pairing code: '+code+' · Expires after 10 minutes':'Start a new pairing session on this PC.';
    if(approvalWanted){fallbackCode.hidden=!code;fallbackCodeText.textContent=code?'Pairing code: '+code+' · Expires after 10 minutes':'';fallbackCode.append(phoneCodeRow);}else{fallbackCode.hidden=true;fallbackCode.open=false;fallbackCodeText.textContent='';fallbackCode.after(phoneCodeRow);}
    updateLocalCopy(code);
    forgetPhone.hidden=state.mode==='relay-https'||(!state.remembered&&!state.paired);
    const expiration=Number(state.remember_until);
    rememberedStatus.textContent=state.mode==='relay-https'?'':state.remembered?
     'This trusted browser is remembered'+(expiration>0?' until '+new Date(expiration*1000).toLocaleDateString():'')+'. Forget it to block automatic reconnection.':
     state.remember_available?'Trusted HTTPS can remember this browser for up to 30 days.':
     phoneRunning?'This connection pairs for the current session only.':'';
    const names={'vpn-https':'Private VPN HTTPS','lan-https':'LAN HTTPS','lan-http':'LAN HTTP (unencrypted)'};
    phoneStatus.textContent=phoneRunning?(names[state.mode]||(state.encrypted?'HTTPS':'LAN HTTP (unencrypted)'))+' · '+text:
      relayOwnsPhone?'Stop the internet link before starting a separate Wi-Fi session.':
      'Create or start secure Wi-Fi above. Unencrypted Wi-Fi is available under Advanced as a session-only fallback.';
    phoneLinks.replaceChildren(...(phoneRunning?state.urls||[]:[]).map(url=>{
     const group=e('div',null,'actions'),address=e('input'),copy=e('button','Copy address');
     address.type='text';address.value=url;address.readOnly=true;
     address.setAttribute('aria-label','Phone address');address.onclick=()=>address.select();
     copy.type='button';copy.onclick=async()=>{
      try{await navigator.clipboard.writeText(url);copy.textContent='Copied';}
      catch{address.focus();address.select();copy.textContent='Address selected';}
     };
     group.append(address,copy);return group;
    }));
    syncPhoneButtons();syncRelay();
   };
   async function refreshLanSaved(){
    try{const result=await pywebview.api.phone_access('lan-remember-status');lanSaved=result.saved===true;lanGenerated=result.generated===true;lanFingerprint.textContent=typeof result.fingerprint==='string'?result.fingerprint.toUpperCase().match(/.{1,4}/g)?.join(' ' )||'':'';savedLanInfo.textContent=result.message||(lanSaved?'Secure Wi-Fi setup saved. Use the same HTTPS address after reopening, with Remember this phone enabled on first pairing.':'Pair once requires trusted HTTPS. Choose Create secure Wi-Fi setup, then trust its public certificate on your phone once. Regular Wi-Fi HTTP uses a new session code.');}
    catch{savedLanInfo.textContent='Saved secure Wi-Fi setup unavailable.';}
    syncPhoneButtons();if(!phoneRunning)pair.textContent='Start saved secure Wi-Fi';
   }
   const refreshPhone=async(action='status')=>{
    try{showPhone(await pywebview.api.phone_access(action));}
    catch(error){phoneStatus.textContent=String(error);}
   };
   const refreshVpn=async()=>{
    try{
     const status=await pywebview.api.phone_access('vpn-status');
     vpnAvailable=status.available===true;
     vpnStatus.textContent=status.message||'Private VPN status unavailable.';
    }catch{vpnStatus.textContent='Private VPN setup is unavailable in this build.';}
    syncPhoneButtons();
   };
   const runPhone=async (action,cert)=>{
    if(phoneBusy)return;
    phoneBusy=true;syncPhoneButtons();
    if(cert)phoneStatus.textContent='Select the trusted certificate chain first, then its private key.';
    try{await refreshPhone(action);}
    finally{phoneBusy=false;syncPhoneButtons();}
   };
   function queueApproval(delay=1500){
    if(!approvalWanted||approvalTimer||approvalFlight)return;
    approvalTimer=setTimeout(()=>{approvalTimer=0;void refreshApproval();},delay);
   }
   async function refreshApproval(){
    if(!approvalWanted||approvalFlight)return;
    if(!phone.isConnected){approvalWanted=false;return;}
    if(phone.getClientRects().length===0||document.hidden){queueApproval(2500);return;}
    approvalFlight=true;
    try{
     const reply=await pywebview.api.phone_access('device-requests');
     if(!approvalWanted||!phone.isConnected)return;
     if(reply?.paired===true){await refreshPhone();return;}
     const item=Array.isArray(reply?.requests)?reply.requests[0]:null;
     const key=typeof item?.id==='string'&&typeof item?.phrase==='string'?item.id:'';
     if(key!==approvalKey||!approvalRows.childElementCount){
      approvalKey=key;
      if(!key){approvalRows.replaceChildren(e('p',approvalStatus.textContent.startsWith('Approved.')?'Waiting for your approved phone to finish.':'Waiting for a request from your phone.','note'));return;}
      const card=e('div',null,'actions'),phrase=e('strong',item.phrase);
      const yes=e('button','Approve matching phone','primary'),no=e('button','Deny request');
      yes.type=no.type='button';
      const decide=async allow=>{
       if(approvalBusy||key!==approvalKey||!approvalWanted)return;
       approvalBusy=true;yes.disabled=no.disabled=true;
       try{await pywebview.api.phone_access(allow?'approve-device':'deny-device',key);approvalStatus.textContent=allow?'Approved. Return to the same phone browser to finish pairing.':'Phone request denied.';approvalKey='';approvalRows.replaceChildren();}
       catch{approvalStatus.textContent='That request expired or was already handled. Ask your phone to request access again.';approvalKey='';approvalRows.replaceChildren();}
       finally{approvalBusy=false;void refreshApproval();}
      };
      yes.onclick=()=>void decide(true);no.onclick=()=>void decide(false);
      card.append(phrase,yes,no);approvalRows.replaceChildren(card);
     }
    }catch{if(approvalWanted)approvalStatus.textContent='Could not check phone requests. You can still use the pairing code.';}
    finally{approvalFlight=false;if(approvalWanted)queueApproval();}
   }
   pair.onclick=()=>runPhone(phoneRunning?'stop':'start',false);
   plainWifi.onclick=()=>{if(!lanSaved&&!phoneRunning)void runPhone('start',false);};
   generateLan.onclick=async()=>{if(phoneBusy||phoneRunning||lanSaved)return;phoneBusy=true;syncPhoneButtons();savedLanInfo.textContent='Creating a local HTTPS identity. No certificates will be trusted or installed automatically.';try{await pywebview.api.phone_access('create-lan-identity');await refreshLanSaved();}catch(error){savedLanInfo.textContent=String(error);}finally{phoneBusy=false;syncPhoneButtons();}};
   exportLan.onclick=async()=>{if(phoneBusy||!lanGenerated)return;phoneBusy=true;syncPhoneButtons();try{const result=await pywebview.api.phone_access('export-lan-certificate');if(result.exported)savedLanInfo.textContent='Public certificate saved. Transfer only the .cer file to your phone and follow the trust instructions below.';}catch(error){savedLanInfo.textContent=String(error);}finally{phoneBusy=false;syncPhoneButtons();}};
   securePair.onclick=async()=>{await runPhone('start-https-remember',true);await refreshLanSaved();};
   savedLanRemove.onclick=async()=>{if(phoneRunning||phoneBusy)return;phoneBusy=true;syncPhoneButtons();try{await pywebview.api.phone_access('forget-lan-https');await refreshLanSaved();}catch(error){savedLanInfo.textContent=String(error);}finally{phoneBusy=false;syncPhoneButtons();}};
   vpnPair.onclick=()=>runPhone('start-vpn-https',true);
   forgetPhone.onclick=()=>runPhone('forget-device',false);
   phone.addEventListener('focusin',()=>{if(!phoneRunning&&!vpnAvailable)void refreshVpn();},{once:true});
   void refreshPhone();void refreshVpn();void refreshLanSaved();

   const relay=e('section',null,'card connection-path-card'),relayForm=e('form'),relayActions=e('div',null,'actions'),relayStatus=e('p','','note');
   const relayLinks=e('div',null,'actions'),relayOutput=e('div'),relayPair=e('p','','note'),relayCodeRow=e('div',null,'actions');
   relayStatus.setAttribute('role','status');relayPair.setAttribute('role','status');
   function officialRelayLink(label,url){
    const link=e('a',label);link.href=url;link.target='_blank';link.rel='noopener noreferrer';return link;
   }
   relayLinks.append(officialRelayLink('Open ngrok dashboard','https://dashboard.ngrok.com/'),
    officialRelayLink('Find your authtoken','https://dashboard.ngrok.com/get-started/your-authtoken'),
    officialRelayLink('View free-plan limits','https://ngrok.com/docs/pricing-limits/free-plan-limits'));
   function relayField(label,type,placeholder){
    const wrap=e('label',null,'settings-row'),input=e('input');
    input.type=type;input.placeholder=placeholder;input.required=true;
    wrap.append(e('span',label),input);relayForm.append(wrap);return input;
   }
   const relayHost=relayField('Assigned ngrok hostname','text','your-name.ngrok-free.app');
   const relayEmail=relayField('Allowed Google account email','email','you@example.com');
   const relayToken=relayField('ngrok agent authtoken','password','Paste the token on this PC');
   relayToken.autocomplete='new-password';relayHost.autocomplete='off';relayEmail.autocomplete='off';
   for(const field of [relayHost,relayEmail,relayToken]){field.spellcheck=false;field.maxLength=254;}
   const relayConsent=e('label',null,'settings-row'),relayAccept=e('input');relayAccept.type='checkbox';
   relayConsent.append(relayAccept,e('span','I approve storing the ngrok token on this PC and using ngrok and Google sign-in when I start the link.'));
   const relaySave=e('button','Save setup');relaySave.type='submit';
   relayForm.append(relayConsent,relaySave);
   const relayStart=e('button','Start internet link'),relayStop=e('button','Stop internet link'),
    relayForget=e('button','Forget internet-paired phone'),relayRemove=e('button','Remove internet setup');
   for(const control of [relayStart,relayStop,relayForget,relayRemove])control.type='button';
   const relayDirectLabel=e('label',null,'settings-row'),relayDirect=e('input'),relayDirectStatus=e('p','','note');
   relayDirect.type='checkbox';
   relayDirectLabel.append(relayDirect,e('span','Allow direct phone downloads (optional). WebRTC setup may download verified components. Phone users choose address discovery and approve each transfer.'));
   relayActions.classList.add('connection-primary-actions');relayActions.append(relayStart,relayStop,relayForget);
   const relayBadge=e('span','Not set up','connection-path-badge'),relayHead=e('div',null,'connection-path-heading');
   relayHead.append(e('h2','Permanent internet link'),relayBadge);
   const relaySetup=e('details',null,'connection-options connection-relay-setup'),relaySetupSummary=e('summary','Set up internet access');
   const relayGuide=e('ol',null,'connection-setup-steps');
   for(const tip of ['Create or sign in to your ngrok account.','Copy the assigned hostname and authtoken from ngrok.','Enter your Google email, save setup, then start the link.'])relayGuide.append(e('li',tip));
   relaySetup.append(relaySetupSummary,relayGuide,relayLinks,relayForm,
    e('p','ngrok carries this connection and ends its HTTPS encryption. Your allowed Google account must sign in before pairing. Keep the token on this PC.','note'),
    e('p','Free tier: 1 GB outbound and 20,000 requests per month, up to 3 traffic identities per month. Large downloads use your allowance.','note'),relayRemove);
   const directOptions=e('details',null,'connection-options connection-direct-options');
   directOptions.append(e('summary','Optional: send files directly'),relayDirectLabel,
    e('p','Direct file downloads do not send the file through ngrok. The limit is 32 MiB on iPhone/iPad or 64 MiB on other supported browsers. Some cellular networks block direct transfers. No metered fallback starts automatically.','note'));
   relay.append(e('span','Away from home','connection-path-kicker'),relayHead,
    e('p','Open a secure browser link from another Wi-Fi network or cellular, without a phone VPN app. The PC and Creative Studio must stay on.','note'),
    relayActions,relayStatus,relayOutput,relayPair,relayCodeRow,relayDirectStatus,relaySetup,directOptions);
   groups.connections.append(relay);
   let relayBusy=false,relayState=null,relayTimer=0,renderedRelayAddress='',autoRelayToggle=null;
   function syncRelay(){
    const state=relayState||{},running=state.running===true&&state.status==='running',preparing=state.status==='preparing';
    relaySave.disabled=relayBusy||running||preparing||!relayAccept.checked;
    relayStart.hidden=running||preparing;
    relayStart.disabled=relayBusy||running||preparing||phoneRunning||!state.configured;
    relayStart.title=phoneRunning?'Stop the Wi-Fi connection before starting the internet link.':'';
    relaySetupSummary.textContent=state.configured?'Edit or remove setup':'Set up internet access';
    relayBadge.textContent=running?'Online':preparing?'Checking sign-in':state.status==='failed'?'Needs attention':state.configured?'Ready to start':'Not set up';
    relayBadge.dataset.enabled=String(running);
    if(relayState?.status&&relayBlocksLocal!==(running||preparing)){
     relayBlocksLocal=running||preparing;syncPhoneButtons();
     if(!phoneRunning){
      localBadge.textContent=relayBlocksLocal?'Internet in use':'Off';
      phoneStatus.textContent=relayBlocksLocal?'Stop the internet link before starting a separate Wi-Fi session.':
       'Start the Wi-Fi connection, then open its address and enter the pairing code on your phone.';
     }
    }
    directOptions.hidden=!state.configured||running||preparing;
    relayDirect.disabled=relayBusy||running||preparing;
    relayDirectStatus.textContent=running&&state.direct_download===true?'Direct downloads are available on paired phones.':running&&relayDirect.checked?'Direct downloads are not available on this PC. The normal internet link is still running.':'';
    relayStop.hidden=!running&&!preparing;relayStop.disabled=relayBusy;
    relayForget.hidden=!state.remembered&&!state.paired;relayForget.disabled=relayBusy;
    relayRemove.hidden=!state.configured;relayRemove.disabled=relayBusy||running||preparing;
    for(const input of [relayHost,relayEmail,relayToken,relayAccept])input.disabled=relayBusy||running||preparing;
   }
   function verifiedRelayAddress(raw,expected){
    try{
     const url=new URL(raw);
     if(url.protocol==='https:'&&!url.username&&!url.password&&!url.port&&!url.search&&!url.hash&&
        url.pathname==='/'&&url.hostname===String(expected||'').toLowerCase())return url.origin+'/';
    }catch{}
    return '';
   }
   function relayPairCode(state){
    const ready=state?.running===true&&state?.status==='running'&&(state.urls||[]).some(raw=>verifiedRelayAddress(raw,state.hostname));
    return ready&&!state.paired?safePairCode(state.code):'';
   }
   const updateRelayCopy=mountPairingCopy(relayCodeRow,()=>pywebview.api.phone_relay('status'),
    state=>{renderRelay(state);return relayPairCode(state);});
   function renderRelay(state,keepStatus=false){
    relayState=state||{};updateRelayCopy(relayPairCode(state));
    const visible=state?.running===true&&state?.status==='running';
    const address=visible?(state.urls||[]).map(raw=>verifiedRelayAddress(raw,state.hostname)).find(Boolean):'';
    if(!keepStatus)relayStatus.textContent=state?.message||(state?.configured?'Setup saved on this PC. Start the link when you need it.':'Not configured. No internet link is running.');
    relayPair.textContent=address?(state?.paired?'One phone is paired.':state?.code?'Pairing code: '+state.code+' · Expires after 10 minutes.':'No pairing code available.'):'';
    if(address!==renderedRelayAddress){
     renderedRelayAddress=address;relayOutput.replaceChildren();
     if(address){
     const row=e('div',null,'actions'),field=e('input'),copy=e('button','Copy internet link');
     field.type='text';field.readOnly=true;field.value=address;field.setAttribute('aria-label','Verified internet link');
     field.onclick=()=>field.select();
     copy.type='button';copy.onclick=async()=>{
      try{
       const fresh=await pywebview.api.phone_relay('status');
       const freshAddress=fresh?.running===true&&fresh?.status==='running'&&(fresh.urls||[]).map(raw=>verifiedRelayAddress(raw,fresh.hostname)).find(Boolean);
       renderRelay(fresh);
       if(!freshAddress||freshAddress!==address||!field.isConnected)return;
       try{await navigator.clipboard.writeText(freshAddress);copy.textContent='Copied';}
       catch{field.focus();field.select();copy.textContent='Link selected';}
      }catch{renderRelay({status:'failed',configured:relayState?.configured,message:'The verified link could not be checked. Start or refresh it again.'});}
     };
      row.append(field,copy);relayOutput.append(row);
     }
    }
    if(state?.hostname&&!relayHost.value)relayHost.value=state.hostname;
    syncRelay();
   }
   function pollRelay(){
    clearTimeout(relayTimer);relayTimer=0;
    if(document.hidden||!relay.getClientRects().length||!['preparing','running'].includes(relayState?.status))return;
    relayTimer=setTimeout(()=>void useRelay('status'),relayState.status==='preparing'?1500:5000);
   }
   async function useRelay(action,fields){
    if(relayBusy)return;
    clearTimeout(relayTimer);relayTimer=0;relayBusy=true;syncRelay();
    if(action==='start'){
     renderedRelayAddress='';relayOutput.replaceChildren();relayPair.textContent='';updateRelayCopy('');
     relayStatus.textContent='Starting the private relay and checking that sign-in is required. No link is shown until verification passes.';
    }
    try{
     const result=await pywebview.api.phone_relay(action,fields);
     if(action==='start'&&result?.error_code){
      relayStatus.textContent=result.message||'The private link did not pass its setup checks.';
      renderedRelayAddress='';relayOutput.replaceChildren();relayPair.textContent='';updateRelayCopy('');
     }else{
      renderRelay(result);
      if(action==='configure'&&result?.configured)relaySetup.open=false;
      if(action==='remove-config'&&!result?.configured)relaySetup.open=false;
     }
    }
    catch{
     if(action==='status')relayStatus.textContent='Permanent internet link is unavailable in this build.';
     else relayStatus.textContent='The internet link action could not finish. Check the setup and try again.';
     renderedRelayAddress='';relayOutput.replaceChildren();relayPair.textContent='';updateRelayCopy('');
    }finally{
     if(autoRelayToggle&&(action==='configure'||action==='remove-config')){
      try{autoRelayToggle.sync((await pywebview.api.app_settings()).values.auto_start_internet_phone);}catch{}
     }
     relayBusy=false;syncRelay();pollRelay();
    }
   }
   relayAccept.onchange=syncRelay;
   relayForm.onsubmit=async event=>{
    event.preventDefault();if(!relayAccept.checked||relayBusy)return;
    const fields={hostname:relayHost.value.trim(),owner_email:relayEmail.value.trim(),authtoken:relayToken.value.trim(),approved:true};
    relayToken.value='';relayAccept.checked=false;syncRelay();
    try{await useRelay('configure',fields);}finally{fields.authtoken='';}
   };
   relayStart.onclick=()=>useRelay('start',{approved:true,...(relayDirect.checked?{direct_download:true}:{})});
   relayStop.onclick=()=>useRelay('stop');
   relayForget.onclick=()=>useRelay('forget-device');
   relayRemove.onclick=()=>useRelay('remove-config');
   relay.addEventListener('focusin',()=>{if(!relayState?.running)void useRelay('status');},{once:true});
   const relayVisibility=new IntersectionObserver(rows=>{if(rows.some(row=>row.isIntersecting))void useRelay('status');});
   relayVisibility.observe(relay);
   document.addEventListener('visibilitychange',()=>{if(document.hidden){clearTimeout(relayTimer);relayTimer=0;}else if(relay.getClientRects().length)void useRelay('status');});
   syncRelay();void useRelay('status');

   const {values,defaults,fan_status,administrator,phone_startup_status}=await pywebview.api.app_settings();
   window.mountStudioExperienceSettings?.(groups.general,values);
   window.mountCreativeEngine?.(groups.general);
   const liveTaskCard=e('div',null,'card'),liveTaskRow=e('label',null,'preference-row'),liveTaskBox=e('input'),liveTaskStatus=e('p','','note');
   liveTaskCard.id='studio-general-live-task-panel';
   liveTaskBox.type='checkbox';liveTaskBox.setAttribute('role','switch');liveTaskBox.setAttribute('aria-label','Show live task progress panel');
   liveTaskStatus.setAttribute('role','status');
   let liveTaskSaved=values.show_live_task_panel===true;
   liveTaskBox.checked=liveTaskSaved;
   liveTaskRow.append(e('span','Show live task progress panel'),liveTaskBox);
   liveTaskCard.append(e('h3','Live task progress'),liveTaskRow,e('p','Show progress and download stats above the workspace. Hiding or collapsing this panel does not stop tasks. Tasks always remain available in the top-right Tasks menu.','note'),liveTaskStatus);
   groups.general.insertBefore(liveTaskCard,notifications);
   window.studioSetLiveTaskPanel?.(liveTaskSaved);
   liveTaskBox.onchange=async()=>{
    liveTaskBox.disabled=true;
    try{const saved=await pywebview.api.save_app_settings({show_live_task_panel:liveTaskBox.checked});liveTaskSaved=saved?.show_live_task_panel===true;liveTaskBox.checked=liveTaskSaved;window.studioSetLiveTaskPanel?.(liveTaskSaved);liveTaskStatus.textContent='Saved.'}
    catch(error){liveTaskBox.checked=liveTaskSaved;liveTaskStatus.textContent=String(error)}
    finally{liveTaskBox.disabled=false}
   };
   registerReset('show_live_task_panel',value=>{liveTaskSaved=value===true;liveTaskBox.checked=liveTaskSaved;window.studioSetLiveTaskPanel?.(liveTaskSaved);liveTaskStatus.textContent=''});

   // Native settings (not browser-local) persist through installer updates.
   function startupToggle(key,label,details,host){
    const row=e('label',null,'preference-row'),box=e('input'),note=e('p',details,'note'),result=e('p','','note');
    box.type='checkbox';box.setAttribute('role','switch');box.checked=values[key]===true;box.setAttribute('aria-label',label);result.setAttribute('role','status');
    row.append(e('span',label),box);host.append(row,note,result);
    let saved=box.checked;
    box.onchange=async()=>{box.disabled=true;try{
     const state=await pywebview.api.save_app_settings({[key]:box.checked});
     saved=state?.[key]===true;box.checked=saved;result.textContent='Saved. Applies the next time Creative Studio opens.';
    }catch(error){box.checked=saved;result.textContent=String(error);}finally{box.disabled=false;}};
    registerReset(key,value=>{saved=value===true;box.checked=saved;result.textContent='';});
    return {box,result,sync:value=>{saved=value===true;box.checked=saved;}};
   }
   const autoLocal=startupToggle('auto_start_local_phone','Automatically start local Wi-Fi connection',
     'Starts the existing LAN HTTP pairing session when the PC opens Creative Studio. Use only on a trusted private network; LAN HTTP is unencrypted.',phone);
   autoRelayToggle=startupToggle('auto_start_internet_phone','Automatically start the secure internet link',
     'Uses your saved, approved ngrok and Google account setup, including its verification and usage limits. If both options are selected, internet has priority and Wi-Fi is tried only if the internet link cannot begin. Only one phone connection can run at a time.',relay);
   if(phone_startup_status){const report=e('p',phone_startup_status,'note');report.setAttribute('role','status');groups.connections.append(report);}


   const tray=e('label',null,'preference-row'),trayBox=e('input'),trayStatus=e('p','','note');

   trayBox.type='checkbox';trayBox.setAttribute('role','switch');trayBox.checked=!!values.minimize_to_tray;

   tray.append(e('span','Hide in the notification area when using the title-bar Minimize button'),trayBox);trayStatus.setAttribute('role','status');

   trayBox.onchange=async()=>{

    trayBox.disabled=true;

    try{await pywebview.api.save_app_settings({minimize_to_tray:trayBox.checked});trayStatus.textContent='Saved.'}

    catch(error){trayBox.checked=!trayBox.checked;trayStatus.textContent=String(error)}finally{trayBox.disabled=false}

   };

   const closeRow=e('label',null,'preference-row'),closeSelect=e('select'),closeStatus=e('p','','note');

   closeSelect.setAttribute('aria-label','When I close Creative Studio');

   for(const [value,label] of [['ask','Ask me'],['tray','Minimize to notification area'],['minimize','Minimize to taskbar'],['quit','Quit']])closeSelect.add(new Option(label,value));

   let closeChoice=values.close_behavior??'ask';closeSelect.value=closeChoice;

   closeStatus.setAttribute('role','status');closeRow.append(e('span','When I close Creative Studio'),closeSelect);

   closeSelect.onchange=async()=>{

    closeSelect.disabled=true;

    try{const next=closeSelect.value;await pywebview.api.save_app_settings({close_behavior:next});closeChoice=next;closeStatus.textContent='Saved.'}

    catch(error){closeSelect.value=closeChoice;closeStatus.textContent=String(error)}

    finally{closeSelect.disabled=false}

   };

   const windowCard=e('div',null,'card');

   groups.general.addEventListener('studio-settings-section-reset',event=>{const values=event.detail?.values||{};if(Object.hasOwn(values,'close_behavior')){closeChoice=values.close_behavior;closeSelect.value=closeChoice;}if(Object.hasOwn(values,'minimize_to_tray'))trayBox.checked=!!values.minimize_to_tray;});
   windowCard.append(e('h3','Window behavior'),closeRow,e('p','The X button and Alt+F4 use this choice. Notification-area minimize keeps jobs and phone access running with no window on the taskbar. Open the arrow beside the Windows clock if the icon is hidden. Use the icon’s Open or Quit menu. Windows controls which icons appear inside its overflow.','note'),closeStatus,tray,trayStatus);

   startupToggle('startup_to_tray','Start hidden in the notification area',
      'Starts Creative Studio with a real notification icon instead of a taskbar window. Applies to manual launches and Windows sign-in; setup still opens visibly.',windowCard);
   const loginRow=e('label',null,'preference-row'),loginBox=e('input'),loginStatus=e('p','','note');
   loginBox.type='checkbox';loginBox.setAttribute('role','switch');loginBox.setAttribute('aria-label','Launch Creative Studio when I sign in to Windows');loginBox.disabled=true;
   loginRow.append(e('span','Launch Creative Studio when I sign in to Windows'),loginBox);loginStatus.setAttribute('role','status');windowCard.append(loginRow,
     e('p','Optional for this Windows account. Windows Startup Apps can still disable it. This launches normally without an administrator prompt; use the separate start-hidden setting for the tray.','note'),loginStatus);
   let loginSaved=false;
   function showLogin(state){loginSaved=state?.enabled===true;loginBox.checked=loginSaved;loginBox.disabled=state?.available!==true;loginStatus.textContent=state?.message||'Windows sign-in launch is unavailable.';}
   try{showLogin(await pywebview.api.login_startup('status'));}catch{showLogin(null);}
   loginBox.onchange=async()=>{loginBox.disabled=true;try{showLogin(await pywebview.api.login_startup('set',loginBox.checked));}
    catch(error){loginBox.checked=loginSaved;loginBox.disabled=false;loginStatus.textContent=String(error);}};
   groups.general.insertBefore(windowCard,notifications);

   const memorySetting=e('label',null,'preference-row'),memoryInput=e('input'),memoryStatus=e('p','','note');

   memoryInput.type='number';memoryInput.min='0';memoryInput.max='20';memoryInput.step='any';memoryInput.required=true;

   memoryInput.value=values.chat_memory_gb??defaults.chat_memory_gb??1;memoryStatus.setAttribute('role','status');
   registerReset('chat_memory_gb',value=>{memoryInput.value=value;memoryStatus.textContent='';});

   memoryInput.onchange=async()=>{

    if(!memoryInput.reportValidity())return;

    try{await pywebview.api.save_app_settings({chat_memory_gb:Number(memoryInput.value)});memoryStatus.textContent='Memory limit saved.'}

    catch(error){memoryStatus.textContent=String(error)}

   };

   memorySetting.append(e('span','Chat memory limit (GB)'),memoryInput);

   const memoryCard=e('div',null,'card');memoryCard.append(e('h2','Chat memory'),memorySetting,

     e('p','Set 0 to turn off memory across chats and projects. Saved transcripts, attachments, and project files are stored separately from this limit.','note'),memoryStatus);

   groups.chat.append(memoryCard);

   const hi3dRow=e('label',null,'preference-row'),hi3dDefault=e('input');

   hi3dDefault.type='checkbox';hi3dDefault.setAttribute('role','switch');hi3dDefault.checked=localStorage.getItem('studio-hi3d-default')==='true';
   registerReset('studio-hi3d-default',value=>{hi3dDefault.checked=value;});

   hi3dDefault.onchange=()=>{

    for(const key of Object.keys(localStorage).filter(key=>key.startsWith('studio-use-hi3d-')))localStorage.removeItem(key);

    localStorage.setItem('studio-hi3d-default',String(hi3dDefault.checked));status.textContent='Hi3D default saved.';

   };

   hi3dRow.append(e('span','Use Hi3D 1.0 by default for 3D workflows'),hi3dDefault);

   card.append(hi3dRow,e('p','Changing this resets the Hi3D choice in studio panels. Each saved workflow step can override the default.','note'),studioHi3dSettingsButton());

   if(values.gpu_fan_boost&&fan_status)status.textContent=fan_status;

   const filesCard=e('section',null,'card'),advanced=e('section',null,'card');

   filesCard.append(e('h3','Downloads & maintenance'));groups.models.append(filesCard);

   advanced.append(e('h3','Windows permissions'));groups.general.append(advanced);

   for(const [key,label,type,min,max,step] of [['gpu_fan_boost','Boost NVIDIA fans based on GPU temperature','checkbox'],['run_as_administrator','Run Creative Studio as administrator','checkbox'],['ram_offload','Use system RAM for larger models','checkbox'],['use_multiple_gpus','Use two NVIDIA GPUs when supported','checkbox'],['automatic_repairs','Automatically repair previously approved installs','checkbox'],['cleanup_backends','Clean up unused managed backends when uninstalling','checkbox'],['ram_percent','Maximum system RAM budget for catalog language models (%)','number',25,80,1],['gpu_reserve_gb','GPU memory reserved for the desktop (GB)','number',.5,8,.5],['download_workers','Simultaneous file downloads','number',1,8,1]]){

    const group=key==='run_as_administrator'?advanced:['automatic_repairs','cleanup_backends','download_workers'].includes(key)?filesCard:card;

    const result=group===advanced?generalStatus:group===filesCard?modelStatus:status;

    const row=e('label',null,'preference-row'),input=e('input'),reset=e('button','↺');input.type=type;input.setAttribute('aria-label',label);reset.type='button';reset.title='Reset '+label+' to default';if(type==='checkbox'){input.setAttribute('role','switch');input.checked=values[key];}else{input.value=values[key];input.min=min;input.max=max;input.step=step}const save=async()=>{if(!input.checkValidity()){input.reportValidity();return}try{const next=type==='checkbox'?input.checked:Number(input.value);await pywebview.api.save_app_settings({[key]:next});reset.disabled=next===defaults[key];result.textContent=key==='run_as_administrator'?'Saved. Close and reopen Creative Studio to apply.':key==='use_multiple_gpus'?'Saved. Restart the image engine below to apply to image and video workflows.':'Saved automatically.'}catch(err){result.textContent=String(err)}};reset.disabled=values[key]===defaults[key];reset.onclick=event=>{event.preventDefault();if(type==='checkbox')input.checked=defaults[key];else input.value=defaults[key];save()};input.onchange=save;
    registerReset(key,value=>{if(type==='checkbox')input.checked=value;else input.value=value;reset.disabled=value===defaults[key];result.textContent='';});
    reset.textContent='↺';reset.setAttribute('aria-label','Reset '+label+' to default');
    row.append(e('span',label),input,reset);group.append(row)

   }

   advanced.append(generalStatus,e('p',administrator?'Currently running as administrator.':'Currently running with standard permissions.','note'));

   filesCard.append(modelStatus);

   const fanCurve=e('details'),curveStatus=e('p','','note'),curveFields=new Map();

   fanCurve.append(e('summary','GPU fan curve'));

   for(const [key,label,min,max] of [['fan_hotspot_start','Start ramping at hotspot temperature (°C)',45,94],['fan_hotspot_end','Reach maximum at hotspot temperature (°C)',46,95],['fan_base_percent','Starting fan speed (%)',30,100],['fan_max_percent','Maximum fan boost (%)',30,100]]){

    const row=e('label',null,'preference-row'),input=e('input');

    input.type='number';input.required=true;input.min=min;input.max=max;input.value=values[key]??defaults[key]??'';

    curveFields.set(key,input);registerReset(key,value=>{input.value=value;curveStatus.textContent='';});row.append(e('span',label),input);fanCurve.append(row);

   }

   const saveCurve=e('button','Save fan curve'),resetCurve=e('button','Restore defaults');

   saveCurve.onclick=async()=>{

    for(const input of curveFields.values())if(!input.reportValidity())return;

    saveCurve.disabled=true;

    try{await pywebview.api.save_app_settings(Object.fromEntries([...curveFields].map(([key,input])=>[key,Number(input.value)])));curveStatus.textContent='Saved. The next GPU job uses this curve.'}

    catch(err){curveStatus.textContent=String(err)}finally{saveCurve.disabled=false}

   };

   resetCurve.onclick=()=>{for(const [key,input] of curveFields)input.value=defaults[key];saveCurve.click()};

   curveStatus.setAttribute('role','status');fanCurve.append(saveCurve,resetCurve,curveStatus);card.append(fanCurve);

   const routing=e('details',null,'card');

   routing.append(e('summary','GPU routing by tab'));

   const routingNote=e('p','Name your cards GPU 1 and GPU 2, then choose a GPU for each tab. Both works with supported Ollama chat and ComfyUI sampling. Single-GPU engines use GPU 1 when Both is selected.','note');

   routing.append(routingNote);

   groups.performance.append(routing);

   void (async()=>{

    try{

     const {cards,tabs}=await pywebview.api.gpu_settings_options();

     if(!cards.length){routing.append(e('p','No compatible NVIDIA GPUs were detected.','note'));return}

     const order=cards.slice(0,2).map(gpu=>gpu.id),routes={...values.gpu_tab_routes};

     const feedback=e('p','','note');feedback.setAttribute('role','status');

     const group=e('div');

     let saving=Promise.resolve();

     const save=(key,value)=>{

      const patch={[key]:value};

      saving=saving.catch(()=>{}).then(async()=>{

       try{await pywebview.api.save_app_settings(patch);feedback.textContent='Saved for the next job.'}

       catch(error){feedback.textContent=String(error)}

      });

     };

     const cardRows=[],tabRows=[];

     const field=(name,input)=>{

      const row=e('label',null,'preference-row');

      input.setAttribute('aria-label',name);

      row.append(e('span',name),input);

      group.append(row);

     };

     const sync=()=>{

      cardRows.forEach((input,index)=>{input.value=order[index]});

      const names=order.map(id=>cards.find(card=>card.id===id)?.name);

      for(const [tab,input] of tabRows){

       input.replaceChildren(new Option('Auto','auto'),new Option(names[0]===names[1]?names[0]+' #1':names[0],'gpu1'));

       if(names[1])input.append(new Option(names[0]===names[1]?names[1]+' #2':names[1],'gpu2'),new Option('Both GPUs','both'));

       input.value=[...input.options].some(option=>option.value===routes[tab])?routes[tab]:'auto';

      }

     };

     order.forEach((_,index)=>{

      const input=e('select');

      input.append(...cards.map(gpu=>new Option(gpu.name+(gpu.vram?' · '+Math.ceil(gpu.vram)+' GB':''),gpu.id)));

      input.onchange=()=>{

       const prior=order[index],other=order.indexOf(input.value);

       if(other>=0)order[other]=prior;

       order[index]=input.value;

       sync();save('gpu_device_order',[...order]);

      };

      cardRows.push(input);

      field(index===0?'Primary GPU':index===1?'Secondary GPU':'Additional GPU '+(index+1),input);

     });

     for(const [tab,label] of Object.entries(tabs)){

      const input=e('select');

      input.onchange=()=>{routes[tab]=input.value;save('gpu_tab_routes',{...routes})};

      tabRows.push([tab,input]);

      field(label,input);

     }

     sync();
     registerReset('gpu_device_order',value=>{
      const defaults=Array.isArray(value)?value.filter(id=>cards.some(gpu=>gpu.id===id)):[];
      order.splice(0,order.length,...(defaults.length===cardRows.length?defaults:cards.slice(0,cardRows.length).map(gpu=>gpu.id)));
      sync();feedback.textContent='';
     });
     registerReset('gpu_tab_routes',value=>{
      for(const key of Object.keys(routes))delete routes[key];
      if(value&&typeof value==='object')Object.assign(routes,value);
      sync();feedback.textContent='';
     });

     routing.append(group,feedback);

    }catch(error){routing.append(e('p',String(error),'note'))}

   })();

   card.append(e('p','Creative Studio uses the primary GPU for Hi3D and other demanding single-GPU engines. Lighter supported jobs can use the second GPU when it has room. Compatible ComfyUI workflows can divide sampling across both cards when they are available.','note'));

   const apply=e('button','Restart image engine to apply GPU settings');apply.onclick=async()=>{apply.disabled=true;try{status.textContent=await pywebview.api.apply_memory_settings()}catch(err){status.textContent=String(err)}finally{apply.disabled=false}};

   card.append(e('p','Supported now: catalog Diffusers pipelines and Transformers language models; ComfyUI low-VRAM mode applies at its next engine start. Voice, music, and third-party 3D nodes may still have fixed GPU requirements. RAM and VRAM estimates are guidance, not a guarantee.','note'),apply,status);

  }catch(err){status.textContent=String(err);card.append(status)}

  card.append(e('p','GPU Fan Boost uses the hotspot curve during generation. If the sensor is unavailable, it ramps between 65 and 75 °C GPU core temperature. At 80 °C core in fallback mode, 100 °C hotspot, or when the job ends, the NVIDIA driver takes over. If your driver requires administrator access, enable the switch above and reopen Creative Studio.','note'));

  const check=e('button','Check setup');check.onclick=()=>document.querySelector('[data-setup-check]')?.click();repairSetup(groups.troubleshooting,check);renderConnections(groups.connections,groups.chat,registerReset);

  const storage=e('div',null,'card'),location=e('p','','note'),storageStatus=e('p','','note');

  const choose=e('button','Choose Models folder','primary'),defaultFolder=e('button','Use default Models folder');

  async function showStorage(){

   const data=await pywebview.api.model_storage_location();

   location.textContent=data.active?'Current folder · '+data.active:'Current folders · backend defaults';

   storageStatus.textContent=data.error|| (data.pending?'Pending restart · '+data.pending:'');

  }

  async function changeFolder(useDefault){

   if(!window.confirm('Move managed model storage when Creative Studio restarts? Models are copied when crossing drives, and the originals are kept as backups.'))return;

   try{const message=await pywebview.api.choose_model_storage(useDefault);await showStorage();if(message)storageStatus.textContent=message}

   catch(error){storageStatus.textContent=String(error)}

  }

  choose.onclick=()=>changeFolder(false);defaultFolder.onclick=()=>changeFolder(true);

  storage.append(e('h2','Model storage'),location,choose,defaultFolder,storageStatus);groups.models.append(storage);

  showStorage().catch(error=>storageStatus.textContent=String(error));

  const detection=groups['model-connections'],intro=e('div',null,'card'),importModel=e('button','Import local model file or folder','primary'),installedModels=e('button','View installed models'),actions=e('div',null,'actions'),backendHost=e('div');
  importModel.onclick=()=>window.studioImportLocalModel?.();
  installedModels.onclick=()=>openInstalledModels();
  actions.append(importModel,installedModels);
  intro.append(e('h2','Detect and import local models'),e('p','Choose a model file or folder to inspect its metadata. Imports only register detected files until you separately approve any compatible backend setup. No broad disk search, unknown script execution, or automatic download.','note'),actions);
  detection.append(intro);

  // Read-only existing model libraries. No scans of other folders or installs on selection.
  if(typeof pywebview.api.external_model_sources==='function'){
   const existing=e('div',null,'card'),sourceType=e('select'),addSource=e('button','Choose existing folder','primary'),scan=e('button','Check for exact matching catalog weights'),sourceList=e('div'),externalStatus=e('p','','note'),matches=e('div');
   for(const [id,label] of [['comfyui','ComfyUI'],['forge','Forge / Stable Diffusion'],['ollama','Ollama']])sourceType.add(new Option(label,id));
   sourceType.setAttribute('aria-label','Existing model library type');externalStatus.setAttribute('role','status');
   async function refreshSources(){
    const rows=await pywebview.api.external_model_sources();sourceList.replaceChildren();
    if(!rows.length)sourceList.append(e('p','No external model folders connected.','note'));
    for(const row of rows){
     const item=e('div'),disconnect=e('button','Disconnect');item.style.overflowWrap='anywhere';
     item.append(e('strong',sourceType.querySelector('option[value="'+row.kind+'"]').textContent),e('p',row.path,'note'),e('p',row.available?'Available · '+row.categories.join(', '):'Unavailable; source skipped.','note'),disconnect);
     disconnect.onclick=async()=>{if(!window.confirm('Disconnect this source? All original files and existing Creative Studio copies are kept.'))return;disconnect.disabled=true;try{await pywebview.api.external_model_source_remove(row.id,true);matches.replaceChildren();await refreshSources();externalStatus.textContent='Source disconnected. No files were removed.'}catch(err){externalStatus.textContent=String(err)}finally{disconnect.disabled=false}};
     sourceList.append(item);
    }
    scan.disabled=!rows.some(row=>row.available&&row.kind!=='ollama');
   }
   const sourceActions=e('div',null,'actions');sourceActions.append(sourceType,addSource);
   addSource.onclick=async()=>{addSource.disabled=true;try{const row=await pywebview.api.external_model_source_add(sourceType.value);await refreshSources();if(row){matches.replaceChildren();externalStatus.textContent='Source connected. No downloads or file changes.'}}catch(err){externalStatus.textContent=String(err)}finally{addSource.disabled=false}};
   scan.onclick=async()=>{scan.disabled=true;externalStatus.textContent='Checking exact file sizes and SHA-256 checksums. Large weights may take a while.';matches.replaceChildren();try{const result=await pywebview.api.external_model_source_scan();externalStatus.textContent=result.exact_files+' unique matching files. This is not a runtime or model inference test.';for(const m of result.matches){matches.append(e('p',m.name+' — '+m.matching+'/'+m.reviewed+' reviewed weight files ('+(m.bytes/1e9).toFixed(2)+' GB)','note'))}}catch(err){externalStatus.textContent=String(err)}finally{scan.disabled=false}};
   if(typeof pywebview.api.connected_model_inventory_status==='function'){
    const inventory=e('div',null,'card'),summary=e('p','Checking connected model libraries…','note'),details=e('details'),list=e('div'),refresh=e('button','Refresh model inventory'),verify=e('button','Verify matching files'),cancel=e('button','Cancel verification');
    cancel.hidden=true;
    const labels={'installed-verified':'Verified managed files','reusable-verified':'Verified reusable files','candidate':'Compatibility candidates (unverified)','incompatible':'Nonmatching catalog candidates','reference-only':'Reference only'};
    details.append(e('summary','Detected files and connections'),list);
    const updateInventory=async()=>{
     if(!inventory.isConnected)return;
     try{
      const result=await pywebview.api.connected_model_inventory_status();
      if(!inventory.isConnected)return;
      refresh.disabled=verify.disabled=!!result.scanning;cancel.hidden=!result.scanning||typeof pywebview.api.connected_model_inventory_cancel!=='function';
      summary.textContent=result.scanning?(result.progress?.phase==='hashing'&&result.progress.file_bytes>0?'Verifying '+result.progress.file+' · '+Math.min(100,Math.floor(100*result.progress.file_bytes_checked/result.progress.file_bytes))+'% of this file ('+(result.progress.file_bytes_checked/1073741824).toFixed(2)+' / '+(result.progress.file_bytes/1073741824).toFixed(2)+' GiB)':'Scanning configured libraries and connections.'):Object.entries(result.totals||{}).map(([key,count])=>(labels[key]||key)+': '+count).join(' · ')+(result.limited?' · Scan limit reached':'')+(result.large_deferred?' · '+result.large_deferred+' large '+(result.large_deferred===1?'file':'files')+' awaiting manual verification':'')+(result.large_unavailable?' · '+result.large_unavailable+' '+(result.large_unavailable===1?'file exceeds':'files exceed')+' the scan verification limit':'')+(result.message?' · '+result.message:'');
      list.replaceChildren();
      for(const item of (result.remote||[])){list.append(e('p',item.name+' · '+item.endpoint+' · '+(item.status==='advertised'?item.files.length+' advertised files (reference only)':'Not reachable'),'note'))}
      for(const item of (result.files||[]).filter(item=>item.status!=='reference-only').slice(0,30)){const row=e('div');row.style.overflowWrap='anywhere';row.append(e('p',(labels[item.status]||item.status)+' · '+item.path,'note'));list.append(row)}
     }catch(err){summary.textContent=String(err);refresh.disabled=verify.disabled=false}
     if(inventory.isConnected)setTimeout(updateInventory,2000);
    };
    const requestInventory=async(manual)=>{
      if(refresh.disabled||verify.disabled)return;
      refresh.disabled=verify.disabled=true;
      try{await pywebview.api.connected_model_inventory_refresh(manual);}
      catch(err){summary.textContent=String(err);refresh.disabled=verify.disabled=false;}
    };
    refresh.onclick=()=>requestInventory(false);
    verify.onclick=()=>requestInventory(true);
    cancel.onclick=async()=>{if(typeof pywebview.api.connected_model_inventory_cancel==='function')await pywebview.api.connected_model_inventory_cancel()};
    inventory.append(e('h2','Automatic model inventory'),e('p','Scans only managed model folders and connections you have saved. Cached file identity is checked before reuse; unknown or advertised files are not marked ready. Verification does not copy, install or download anything. Automatic scans read at most 128 MiB of uncached weights. Explicit Verify reads up to 12 GiB plus one exact-name and size reviewed checkpoint up to 48 GiB; repeat to verify additional large files.','note'),refresh,verify,cancel,summary,details);
    detection.append(inventory);setTimeout(updateInventory,0);
   }
   existing.append(e('h2','Existing model libraries'),e('p','Choose a ComfyUI, Forge, or Ollama models folder already on your PC. CreativeStudio checks approved folders for exact weights during installations instead of downloading the same bytes. Verified matches are copied into managed storage to keep other apps safe; sufficient extra disk space is required. Original folders are never modified.'),sourceActions,sourceList,scan,externalStatus,matches,e('p','ComfyUI and Forge: only exact reviewed catalog weights are reused; unknown files are not installed or run. Ollama: exact verified local blobs are reused during a normal catalog installation and the official model tag is still checked. To use a live Ollama model store without a disk copy, connect the running local server as an OpenAI-compatible API below in Local backend builder.','note'));
   detection.append(existing);refreshSources().catch(err=>externalStatus.textContent=String(err));
  }

  if(typeof pywebview.api.pixal_wangp_status==='function'){
   const standalone=e('div',null,'card'),note=e('p','','note'),files=e('div'),choose=e('button','Locate WanGP Pixal3D checkpoints'),forget=e('button','Forget folder'),refresh=e('button','Refresh'),validate=e('button','Verify exact files'),cancel=e('button','Cancel verification');
   const supportsAsync=['pixal_wangp_verify_start','pixal_wangp_verify_status','pixal_wangp_verify_cancel'].every(key=>typeof pywebview.api[key]==='function');
   let hasFolder=false,active=null,timer=null,epoch=0;
   cancel.hidden=true;
   const reasons={'not-found':'Not found','size-mismatch':'Wrong file size','checksum-or-format-mismatch':'Checksum or compatible decoder format did not match','unreadable':'Cannot read file','redirected-or-invalid':'Redirected or invalid file'};
   function requirements(items){
    files.replaceChildren();
    for(const f of items||[]){
     const size=f.bytes>=1e9?(f.bytes/1e9).toFixed(3)+' GB':f.bytes.toLocaleString()+' bytes';
     const actual=f.observed_bytes?.length?' (found '+f.observed_bytes.map(v=>v.toLocaleString()).join(', ')+' bytes)':'';
     files.append(e('p',f.name+' · '+size+' · '+(reasons[f.reason]||'Not verified')+actual,'note'));
    }
   }
   function lock(activeState){
    choose.disabled=refresh.disabled=validate.disabled=activeState;forget.disabled=activeState||!hasFolder;cancel.hidden=!activeState||!supportsAsync;
   }
   async function showPixal(){
    const token=++epoch;const result=await pywebview.api.pixal_wangp_status();if(!standalone.isConnected||active||token!==epoch)return;
    note.textContent=result.message+(result.folder?' · '+result.folder:'');hasFolder=!!result.folder;requirements(result.missing);lock(false);
   }
   function verified(r){
    note.textContent=r.message+' '+r.verified+' verified file(s). Unmet '+r.missing.length+' requirement(s).';requirements(r.missing);
   }
   function renderJob(job){
    if(!standalone.isConnected)return;
    clearTimeout(timer);
    if(['running','canceling'].includes(job.status)){
     active=job.job_id;lock(true);cancel.disabled=job.status==='canceling';
     const p=job.progress;
     note.textContent=job.status==='canceling'?'Canceling exact file verification…':p?.phase==='assets'&&p.file?'Checking checkpoint '+(p.completed+1)+' of '+p.total+': '+p.file:'Checking reviewed WanGP runtime and exact files…';
     timer=setTimeout(()=>pollJob(active),500);
    }else{
     active=null;lock(false);cancel.disabled=false;
     if(job.status==='completed')verified(job.result);
     else if(job.status!=='idle')note.textContent=job.message||'Unable to finish verification.';
    }
   }
   async function pollJob(expected){
    if(!standalone.isConnected)return;const token=epoch;
    try{const job=await pywebview.api.pixal_wangp_verify_status();if(!standalone.isConnected||token!==epoch||(expected&&active!==expected))return;renderJob(job);}
    catch(err){if(standalone.isConnected&&token===epoch&&(!expected||active===expected)){note.textContent=String(err);if(active)timer=setTimeout(()=>pollJob(active),1000);else lock(false);}}
   }
   choose.onclick=async()=>{if(active)return;try{await pywebview.api.pixal_wangp_choose_folder();await showPixal()}catch(err){note.textContent=String(err)}};
   forget.onclick=async()=>{if(!active&&window.confirm('Forget this folder? All original model files remain.')){await pywebview.api.pixal_wangp_disconnect(true);await showPixal()}};
   refresh.onclick=()=>showPixal().catch(err=>note.textContent=String(err));
   cancel.onclick=async()=>{if(active&&supportsAsync){const token=++epoch,id=active;clearTimeout(timer);try{const job=await pywebview.api.pixal_wangp_verify_cancel(id);if(token===epoch)renderJob(job)}catch(err){if(token===epoch){note.textContent=String(err);timer=setTimeout(()=>pollJob(id),1000)}}}};
   validate.onclick=async()=>{
    if(active||validate.disabled)return;const token=++epoch;clearTimeout(timer);lock(true);note.textContent='Verifying exact existing assets (no downloads).';
    try{
     if(supportsAsync){const job=await pywebview.api.pixal_wangp_verify_start();if(token===epoch)renderJob(job);}
     else{verified(await pywebview.api.pixal_wangp_verify());lock(false);}
    }catch(err){note.textContent=String(err);lock(false);}
   };
   standalone.append(e('h2','Pixal3D via WanGP (standalone provider)'),e('p','WanGP by DeepBeepMeep. Fixed single-reference 1536 geometry, 12 steps, seed 42. Choose Native explicitly; does not use ComfyUI. Existing compatible weights are read in place after exact verification. No automatic downloads. Retain WanGP and component licenses.','note'),choose,forget,refresh,validate,cancel,note,files);
   detection.append(standalone);showPixal().catch(err=>note.textContent=String(err)).finally(()=>{if(supportsAsync&&!active&&!validate.disabled)pollJob(null)});
  }
 
  detection.append(backendHost);
  let backendMounted=false;
  function mountConnections(){
   if(backendMounted||!detection.isConnected||typeof window.studioLocalBackendPanel!=='function')return;
   backendMounted=true;
   window.studioLocalBackendPanel(backendHost);
   if(typeof window.studioSwarmInspector==='function')backendHost.append(window.studioSwarmInspector());
   if(typeof window.studioInvokeInspector==='function')backendHost.append(window.studioInvokeInspector());
  }
  detection.addEventListener('studio-model-connections-open',mountConnections);if(!detection.hidden)mountConnections();

  const sensors=e('div',null,'card'),sensorValues=e('p','Reading sensors…','note'),sensorHelp=e('a','Get LibreHardwareMonitor');

  sensorHelp.href='https://github.com/LibreHardwareMonitor/LibreHardwareMonitor/releases';sensorHelp.target='_blank';sensorHelp.rel='noreferrer';

  sensors.append(e('h2','Temperature sensors'),sensorValues,

    e('p','The local reader supports compatible Windows sensors. You can also use a running LibreHardwareMonitor instance.','note'),sensorHelp);

  groups.performance.append(sensors);

  const refreshSensors=async()=>{

   if(!sensors.isConnected)return;

   try{

    const hardware=await pywebview.api.hardware_state();

    const values=Date.now()/1000-(hardware.temperature_sample_at||0)<25?hardware.temperatures:{};

    const gpus=studioGpuReadings(hardware);

    const readings=gpus.flatMap((gpu,index)=>Number.isFinite(gpu.temperature)?

     [gpu.name+' '+gpu.temperature+' °C']:[]);

    if(Number.isFinite(values?.cpu))readings.push('CPU '+values.cpu+' °C');

    else if(values?.cpu_status==='needs_permission')readings.push('For CPU temperature, enable Run Creative Studio as administrator above and restart.');

    else if(values?.cpu_status==='no_sensor')readings.push('Windows is reporting no CPU temperature sensor.');

    sensorValues.textContent=readings.join(' · ')||'Waiting for temperature readings.';

   }catch{sensorValues.textContent='Waiting for temperature readings.'}

   if(sensors.isConnected)setTimeout(refreshSensors,3000);

  };

  refreshSensors();

  renderBackendManagement(detection,groups.troubleshooting);

 };

 function repairSetup(host,button){

  host.querySelector('.card')?.append(button);

 }

 function renderConnections(host,chatHost,registerReset){

  const accounts=e('section',null,'connection-advanced-section'),heading=e('h2','Connected accounts');

  accounts.id='connected-accounts';

  accounts.append(heading);

  const options=e('details',null,'card connection-other-options');
  options.append(e('summary','Other connections'),e('p','Optional web search and account settings.','note'),accounts);
  host.append(options);

  const search=e('section',null,'connection-advanced-section'),searchHeading=e('h2','Web search'),serverLabel=e('label','SearXNG server'),

    server=e('input'),connect=e('button','Test and use SearXNG','primary'),clear=e('button','Clear SearXNG default'),

    searchStatus=e('p','','note'),searchActions=e('div',null,'actions');

  registerReset('searxng_server',value=>{server.value=value||'';searchStatus.textContent='';});
  search.id='web-search-settings';server.type='url';server.placeholder='http://127.0.0.1:8888';server.maxLength=500;

  serverLabel.append(server);searchStatus.setAttribute('role','status');

  searchActions.append(connect,clear);search.append(searchHeading,serverLabel,searchActions,searchStatus);accounts.before(search);

  pywebview.api.app_settings().then(({values})=>{server.value=values.searxng_server||''}).catch(()=>{});

  connect.onclick=async()=>{

   if(!server.reportValidity())return;

   connect.disabled=clear.disabled=true;searchStatus.textContent='Testing SearXNG…';

   try{searchStatus.textContent=await pywebview.api.searxng_connect(server.value);server.value||=server.placeholder}

   catch(error){searchStatus.textContent=error.message||String(error)}finally{connect.disabled=clear.disabled=false}

  };

  clear.onclick=async()=>{

   try{await pywebview.api.save_app_settings({searxng_server:''});server.value='';searchStatus.textContent='SearXNG default cleared.'}

   catch(error){searchStatus.textContent=error.message||String(error)}

  };

  for(const provider of [

   {name:'Hugging Face',status:'huggingface',placeholder:'Hugging Face read token (hf_…)',url:'https://huggingface.co/settings/tokens',link:'Get a Hugging Face token',save:'account_login',remove:'account_logout',hint:'Save a read token to download models after accepting their terms on Hugging Face.'},

   {name:'Serper',status:'serper',placeholder:'Serper API key',url:'https://serper.dev/',link:'Get a Serper key',save:'serper_save',remove:'serper_remove',hint:'Enables Google Search in Chat. Your Windows account protects both saved credentials.'}

  ]){

   const label=e('label',provider.placeholder),input=e('input'),save=e('button',provider.status==='serper'?'Verify and save':'Save','primary'),remove=e('button','Remove'),result=e('p','Checking…','note'),row=e('div',null,'actions'),link=e('a',provider.link);

   input.type='password';input.autocomplete='off';input.placeholder=provider.placeholder;label.append(input);

   link.href=provider.url;link.target='_blank';link.rel='noreferrer';

   result.setAttribute('role','status');

   row.append(save,remove,link);

   accounts.append(e('h3',provider.name),e('p',provider.hint),label,row,result);

   const run=async(action,withValue)=>{

    save.disabled=remove.disabled=true;

    if(provider.status==='serper'&&withValue)result.textContent='Verifying Google Search…';

    try{result.textContent=await pywebview.api[action](...(withValue?[input.value.trim()]:[]));input.value=''}

    catch(error){result.textContent=String(error)}

    finally{save.disabled=remove.disabled=false}

   };

   save.onclick=()=>run(provider.save,true);

   remove.onclick=()=>run(provider.remove,false);

   pywebview.api.account_status().then(values=>{result.textContent=values[provider.status]?'Credential available.':'No credential saved.'}).catch(error=>{result.textContent=String(error)});

  }

  const card=e('div',null,'card'),label=e('label','What should Chat remember?'),notes=e('textarea'),save=e('button','Save memory','primary'),status=e('p','','note');

  notes.rows=4;notes.maxLength=2000;notes.placeholder='For example, I prefer short answers and I use Blender.';

  label.append(notes);card.append(e('h2','Chat memory'),e('p','Chat can recall relevant messages from saved conversations. Deleting a chat removes it from recall. These shared notes can be edited or cleared separately.'),label,save,status);

  chatHost.append(card);

  notes.disabled=save.disabled=true;

  pywebview.api.chat_memory().then(value=>{notes.value=value;notes.disabled=save.disabled=false}).catch(error=>{status.textContent=String(error)});

  save.onclick=async()=>{try{status.textContent=await pywebview.api.chat_save_memory(notes.value)}catch(error){status.textContent=String(error)}};

  const memories=e('div',null,'saved-memories');

  card.append(e('h3','Saved memories'),e('p','Tell Chat “Remember that…” to save a fact or preference. You can forget individual memories below.','note'),memories);

  async function showMemories(){

   const rows=await pywebview.api.chat_saved_memories();

   memories.replaceChildren();

   if(!rows.length)memories.append(e('p','No saved memories yet.','note'));

   for(const item of rows){

    const row=e('div',null,'actions'),forget=e('button','Forget');

    row.append(e('span',item.fact),forget);

    forget.setAttribute('aria-label','Forget '+item.fact);

    forget.onclick=async()=>{try{status.textContent=await pywebview.api.chat_forget(item.id);await showMemories()}catch(error){status.textContent=String(error)}};

    memories.append(row);

   }

  }

  showMemories().catch(error=>{status.textContent=String(error)});

 }

 function renderBackendManagement(host,healthHost=host){

  const card=e('div',null,'card'),toolbar=e('div',null,'actions'),refresh=e('button','Refresh'),scan=e('p','Scanning installed backends…','note');

  const table=e('table'),head=e('thead'),body=e('tbody'),header=e('tr'),scroll=e('div');

  scroll.style.overflowX='auto';

  for(const label of ['Name','Type','Location','Size','Ownership / connected apps'])header.append(e('th',label));

  head.append(header);table.append(head,body);table.className='backend-table';scroll.append(table);

  toolbar.append(e('h2','Backends & adapters'),refresh);

  card.append(toolbar,e('p','Cleanup tracks app-created backends and connected Creative Studio installations. Sizes cover backend software. Built-in adapters share the same app code.','note'),scan,scroll);

  const health=e('div',null,'card'),check=e('button','Check and repair'),healthStatus=e('p','Checking app health…','note'),issues=e('div');

  health.append(e('h2','App health'),check,healthStatus,issues);host.append(card);healthHost.append(health);

  let signature='',healthSignature='';

  async function update(){

   try{

    const inventory=await pywebview.api.backend_inventory();

    scan.textContent=inventory.error?'Backend scan incomplete: '+inventory.error:inventory.rows.length+' backends and adapters'+(inventory.scanning?' · calculating sizes…':'');

    const next=JSON.stringify(inventory.rows);

    if(signature!==next){

     signature=next;body.replaceChildren();

     for(const backend of inventory.rows){

      const row=e('tr'),path=e('td',backend.path),name=e('td'),details=e('button',backend.name);name.append(details);details.onclick=async()=>{const panel=e('dialog',null,'studio-dialog'),content=e('div','Loading component details…'),close=e('button','Close');close.onclick=()=>panel.close();panel.onclose=()=>panel.remove();panel.append(e('h2',backend.name),content,close);document.body.append(panel);panel.showModal();try{const info=await pywebview.api.backend_details(backend.name,backend.path);content.replaceChildren(e('p',info.purpose),e('p',info.path,'note'),e('h3','Linked models in this app'),e('p',info.models.join(', ')||'No linked models reported.'))}catch(error){content.textContent=String(error)}};path.className='backend-location';

      row.append(name,e('td',backend.kind),path,e('td',backend.bytes==null?'Calculating…':backend.bytes>=1e9?(backend.bytes/1e9).toFixed(2)+' GB':(backend.bytes/1e6).toFixed(2)+' MB'),e('td',backend.ownership+(backend.connected_apps?.length?' · '+backend.connected_apps.join(', '):'')));

      body.append(row);

     }

    }

    const state=await pywebview.api.health_status();check.disabled=state.running;healthStatus.textContent=state.message;

    const healthNext=JSON.stringify([state.issues,state.repairs]);

    if(healthNext!==healthSignature){

     healthSignature=healthNext;issues.replaceChildren();

     for(const message of state.repairs||[])issues.append(e('p',message));

     for(const issue of state.issues||[]){

      const row=e('div',null,'post-subsection');row.append(e('strong',issue.name),e('p',issue.message));

      const repair=e('button','Review repair');

      repair.onclick=()=>reviewCatalogInstall({id:issue.model_id,name:issue.name},message=>{healthStatus.textContent=message});

      row.append(repair);issues.append(row);

     }

    }

   }catch(error){scan.textContent='Could not refresh backend details: '+String(error)}

  }

  refresh.onclick=async()=>{await pywebview.api.backend_inventory(true);update()};

  check.onclick=async()=>{await pywebview.api.health_check();update()};

  const poll=setInterval(()=>{if(!card.isConnected){clearInterval(poll);return}update()},2000);

  update();

 }

 window.studioOpenModelConnectionsSettings=()=>{try{localStorage.setItem('studio-settings-section','model-connections')}catch{};return settings.onclick()};

 const observer=new MutationObserver(()=>{

  document.querySelectorAll('textarea,input[type=text],input:not([type])').forEach(n=>{n.spellcheck=true;n.lang='en'});

  if(page.dataset.kind==='assistant'&&!page.querySelector('.assistant-modes')){const modes=e('div',null,'actions assistant-modes'),chat=e('button','Chat');chat.onclick=()=>window.openChat();modes.append(chat);page.prepend(modes)}

 });observer.observe(page,{childList:true,subtree:true});

})();


