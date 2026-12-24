(() => {
 const make=(tag,text,cls)=>{const n=document.createElement(tag);if(text)n.textContent=text;if(cls)n.className=cls;return n};
 const button=(text,action)=>{const n=make('button',text);n.type='button';n.onclick=action;return n};
 const limit=6, angles={front:'Front',side:'Side',left:'Left',back:'Back',right:'Right',expression:'Expression',detail:'Detail'};
 const meshAngles=new Set(['front','left','back','right']);
 const backgrounds={transparent:null,light:'#eeedf0',dark:'#232938'};
 window.mountCharacterReferenceSheet=(draft,canLeave)=>{
  const container=make('details',null,'character-reference-sheet');
  container.append(make('summary','Reference sheet'),make('p','Assemble your saved appearance images. Angle labels are yours; the app does not generate or verify missing views. Original files and profile revisions stay unchanged.','note'));
  const note=make('p','','note');note.setAttribute('role','status');
  const selection=make('div',null,'character-reference-picks'),workspace=make('div',null,'actions'),
        exportActions=make('div',null,'actions'),canvas=make('canvas');
  canvas.hidden=true;canvas.setAttribute('role','img');canvas.setAttribute('aria-label','Character reference sheet preview');
  const background=make('select');background.setAttribute('aria-label','Sheet background');
  for(const [id,label] of [['transparent','Transparent'],['light','Light'],['dark','Dark']])background.add(new Option(label,id));
  const target=make('select');target.setAttribute('aria-label','Selected appearance reference to send');
  const readyRefs=draft.id?draft.assets.filter(a=>a.role==='reference'&&a.status==='available'&&!a.draftOnly):[];
  const choices=new Map();
  let busy=false,ready=false;
  const build=button('Build reference sheet',buildSheet),save=button('Export sheet PNG',exportSheet),
    sendEdit=button('Send reference to Image Editing',toImage),sendMesh=button('Send angle to Multiview',toMesh);
  target.add(new Option('Choose a checked reference',''));
  for(const ref of readyRefs){
   const row=make('div',null,'character-reference-pick');
   const pick=make('input');pick.type='checkbox';const caption=make('label',ref.name);caption.prepend(pick);
   const angle=make('select');angle.setAttribute('aria-label','Label for '+ref.name);
   for(const [id,title] of Object.entries(angles))angle.add(new Option(title,id));
   angle.value='detail';angle.disabled=true;
   row.append(caption,angle);selection.append(row);
   choices.set(ref.id,{ref,pick,angle});
   pick.onchange=()=>{
    if(chosen().length>limit){pick.checked=false;say('Choose up to six references per sheet.')}
    else say('');
    angle.disabled=!pick.checked;updateTarget();invalidate();
   };
   angle.onchange=invalidate;
  }
  workspace.append(background,build,save);
  exportActions.append(target,sendEdit,sendMesh);
  if(!draft.id)say('Save the profile before assembling its views.');
  else if(!readyRefs.length)say('Choose and save valid appearance files before assembling a sheet.');
  container.append(selection,workspace,exportActions,note,canvas);
  function say(text){note.textContent=text}
  function chosen(){return [...choices.values()].filter(c=>c.pick.checked)}
  function updateTarget(){
   const before=target.value,refs=chosen();
   target.replaceChildren(new Option('Choose a checked reference',''));
   for(const c of refs)target.add(new Option(c.ref.name,c.ref.id));
   if(refs.some(c=>c.ref.id===before))target.value=before;else if(refs.length===1)target.value=refs[0].ref.id;
  }
  function sync(){
   const item=choices.get(target.value);
   build.disabled=busy||!chosen().length;save.disabled=busy||!ready;
   sendEdit.disabled=busy||!item||typeof window.studioOpenImageEditingReference!=='function';
   sendMesh.disabled=busy||!item||!meshAngles.has(item.angle.value)||
       typeof window.studioSetMeshReferenceSlot!=='function'||typeof window.studioNavigate!=='function';
   target.disabled=background.disabled=busy;
   for(const item of choices.values()){item.pick.disabled=busy;item.angle.disabled=busy||!item.pick.checked}
  }
  function invalidate(){ready=false;canvas.hidden=true;sync()}
  target.onchange=sync;background.onchange=invalidate;
  async function work(fn){if(busy)return;busy=true;sync();try{await fn()}catch(err){say(err.message||String(err))}finally{busy=false;sync()}}
  function source(ref,preview){return pywebview.api.character_reference_image(draft.id,draft.version,ref.id,preview)}
  function buildSheet(){void work(async()=>{
   const rows=chosen().map(c=>({ref:c.ref,label:angles[c.angle.value]})), bg=backgrounds[background.value];
   if(!rows.length||rows.length>limit)return;
   ready=false;canvas.hidden=true;say('Building the sheet locally…');
   const width=440,height=410,gap=20,pad=20,cols=rows.length>2?3:rows.length;
   canvas.width=cols*width+(cols-1)*gap+pad*2;
   canvas.height=Math.ceil(rows.length/cols)*height+(Math.ceil(rows.length/cols)-1)*gap+pad*2;
   const ctx=canvas.getContext('2d');
   if(bg){ctx.fillStyle=bg;ctx.fillRect(0,0,canvas.width,canvas.height)}
   for(const [i,row] of rows.entries()){
    const img=new Image(),sourceResult=await source(row.ref,true);
    if(!container.isConnected)return;
    if(!sourceResult?.url?.startsWith('data:image/png;base64,'))throw Error('The reference could not be read.');
    img.src=sourceResult.url;await img.decode();
    const x=pad+(i%cols)*(width+gap),y=pad+Math.floor(i/cols)*(height+gap);
    const scale=Math.min((width-20)/img.width,(height-60)/img.height);
    const drawW=Math.round(img.width*scale),drawH=Math.round(img.height*scale);
    ctx.drawImage(img,x+Math.round((width-drawW)/2),y+Math.round((height-42-drawH)/2),drawW,drawH);
    ctx.font='600 23px "Segoe UI", sans-serif';ctx.textAlign='center';ctx.textBaseline='alphabetic';
    const title=row.label,cx=x+width/2,ty=y+height-9;
    ctx.fillStyle=background.value==='light'?'#162130':'#f5f7fc';
    if(!bg){ctx.fillStyle='#252b38';ctx.fillRect(cx-ctx.measureText(title).width/2-10,ty-24,ctx.measureText(title).width+20,32);ctx.fillStyle='#fff'}
    ctx.fillText(title,cx,ty);
   }
   ready=true;canvas.hidden=false;say('Sheet ready: '+rows.map(row=>row.label).join(', ')+'.');
  })}
  function exportSheet(){void work(async()=>{
   if(!ready)return;
   const png=await new Promise(resolve=>canvas.toBlob(resolve,'image/png'));
   if(!png)throw Error('Could not encode the reference sheet.');
   const url=URL.createObjectURL(png), a=make('a');a.href=url;a.download='Character Reference Sheet.png';
   container.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
   say('Reference sheet exported as PNG.');
  })}
  function toImage(){const item=choices.get(target.value);if(!item||!canLeave())return;void work(async()=>{
   const image=await source(item.ref,false);if(!container.isConnected)return;
   if(!image?.url?.startsWith('data:image/png;base64,'))throw Error('The reference could not be opened for editing.');
   window.studioOpenImageEditingReference(image);
  })}
  function toMesh(){const item=choices.get(target.value),view=item?.angle.value;if(!item||!meshAngles.has(view)||!canLeave())return;
   if(!window.confirm('Replace the '+angles[view]+' reference slot in 3D Studio with this image? Other angle slots stay unchanged.'))return;
   void work(async()=>{
    const result=await pywebview.api.character_reference_to_mesh(draft.id,draft.version,item.ref.id,view);
    if(!container.isConnected)return;
    if(!result?.url)throw Error('The selected reference could not be added.');
    window.studioSetMeshReferenceSlot(view,result);
    window.studioNavigate('multiview');
   })
  }
  updateTarget();sync();return container;
 };
})();

