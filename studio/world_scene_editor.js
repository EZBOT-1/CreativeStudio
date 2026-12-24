import * as T from 'three';
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js';
import {GLTFExporter} from 'three/addons/exporters/GLTFExporter.js';
import {OrbitControls} from 'three/addons/controls/OrbitControls.js';

export function meshPLY(buf){
 const bytes=new Uint8Array(buf), s=new TextDecoder().decode(bytes.subarray(0,65536));
 const mark=/\r?\nend_header\r?\n/.exec(s);
 if(!s.startsWith('ply')||!mark) throw Error('Invalid PLY header');
 const end=mark.index+mark[0].length, lines=s.slice(0,end).trim().split(/\r?\n/);
 const format=lines.find(x=>x.startsWith('format '))?.split(/\s+/)[1];
 if(!['ascii','binary_little_endian'].includes(format)) throw Error('Only ASCII / little-endian mesh PLY supported');
 let groups=[], g;
 for(const l of lines){const [k,a,b,c,d]=l.trim().split(/\s+/);
 if(k==='element'){g={name:a,n:Number(b),fields:[]};groups.push(g);}
 if(k==='property')g?.fields.push(a==='list'?[d,b,c]:[b,a]);}
 const dv=new DataView(buf), types={char:[1,'getInt8'],int8:[1,'getInt8'],uchar:[1,'getUint8'],uint8:[1,'getUint8'],short:[2,'getInt16'],ushort:[2,'getUint16'],int:[4,'getInt32'],uint:[4,'getUint32'],int32:[4,'getInt32'],uint32:[4,'getUint32'],float:[4,'getFloat32'],float32:[4,'getFloat32'],double:[8,'getFloat64'],float64:[8,'getFloat64']};
 let i=end, ti=0, tok=format==='ascii'?new TextDecoder().decode(bytes.subarray(end)).trim().split(/\s+/):null;
 const read=t=>{let v;if(tok)v=Number(tok[ti++]);else{const type=types[t];if(!type)throw Error('Unsupported PLY property');v=dv[type[1]](i,true);i+=type[0];}if(!Number.isFinite(v))throw Error('Invalid PLY data');return v;};
 const pos=[],rgb=[],idx=[];
 for(const {name,n,fields} of groups){if(!Number.isInteger(n)||n<0||n>3000000)throw Error('PLY element count outside editor limits');
 for(let j=0;j<n;j++){const r={};for(const [f,t,u] of fields){if(u){const c=read(t);if(!Number.isInteger(c)||c<0||c>1024)throw Error('Invalid polygon size');r[f]=Array.from({length:c},()=>read(u));}else r[f]=read(t);}
 if(name==='vertex'){if(![r.x,r.y,r.z].every(Number.isFinite))throw Error('Missing PLY coordinates');pos.push(r.x,r.y,r.z);if([r.red,r.green,r.blue].every(Number.isFinite)){const c=new T.Color().setRGB(r.red/255,r.green/255,r.blue/255,T.SRGBColorSpace);rgb.push(c.r,c.g,c.b);}}
 if(name==='face'){const a=r.vertex_indices||r.vertex_index;if(!Array.isArray(a))throw Error('Missing polygon indices');for(let k=1;k+1<a.length;k++)idx.push(a[0],a[k],a[k+1]);if(idx.length>18000000)throw Error('Mesh exceeds editor limit');}}}
 if(!idx.length||idx.some(k=>!Number.isInteger(k)||k<0||k>=pos.length/3))throw Error('No usable mesh faces. Point clouds and splats are not mesh worlds.');
 const geo=new T.BufferGeometry();geo.setAttribute('position',new T.Float32BufferAttribute(pos,3));if(rgb.length===pos.length)geo.setAttribute('color',new T.Float32BufferAttribute(rgb,3));geo.setIndex(idx);geo.computeVertexNormals();
 const mesh=new T.Mesh(geo,new T.MeshStandardMaterial({vertexColors:rgb.length===pos.length,side:T.DoubleSide}));mesh.name='Imported world mesh';return mesh;
}
export function mountStudioWorldEditor(slot, {url}={}){
 slot.replaceChildren();slot.classList.add('world-editor');
 const make=(tag,p,txt)=>{const e=document.createElement(tag);if(txt)e.textContent=txt;p.append(e);return e;};
 const bar=make('div',slot), status=make('output',slot,'Open a GLB, standalone glTF or mesh PLY to edit.'), layout=make('div',slot), viewport=make('div',layout), side=make('aside',layout);
 layout.className='world-editor-body';viewport.className='world-editor-view';bar.className='world-editor-toolbar';
 status.setAttribute('role','status');
 let renderer;
 try{renderer=new T.WebGLRenderer({antialias:true});}catch{status.textContent='WebGL is unavailable on this computer.';return ()=>{};}
 renderer.setPixelRatio(Math.min(devicePixelRatio,2));viewport.append(renderer.domElement);renderer.domElement.tabIndex=0;renderer.domElement.setAttribute('aria-label','Interactive world viewport');
 const scene=new T.Scene(), world=new T.Group(), camera=new T.PerspectiveCamera(52,1,.01,20000);
 scene.background=new T.Color(0x1b2332);scene.add(world,new T.HemisphereLight(0xc8deff,0x746354,2.5));const sun=new T.DirectionalLight(0xffeecc,2);sun.position.set(4,12,5);scene.add(sun);
 const orbit=new OrbitControls(camera,renderer.domElement);camera.position.set(4,4,6);orbit.update();
 const button=(label,fn,p=bar)=>{const b=make('button',p,label);b.type='button';b.onclick=()=>{Promise.resolve().then(fn).catch(e=>status.textContent=e.message);};return b;};
 const file=make('input',bar);file.type='file';file.accept='.glb,.gltf,.ply';file.hidden=true;
 button('Open world',()=>file.click());let selected, dead=false, epoch=0,raf=0,inView=true,fly=false, keys=new Set(), history=[], redo=[], dirty=false;
 const list=make('div',side), fields=make('div',side), expanded=new Map();
 const release=obj=>{const seen=new Set();obj.traverse(o=>{for(const r of [o.geometry,...(Array.isArray(o.material)?o.material:[o.material])])if(r&&!seen.has(r)){seen.add(r);for(const v of Object.values(r))if(v?.isTexture&&!seen.has(v)){seen.add(v);v.dispose();}r.dispose();}});};
 const renderUI=()=>{schedule();list.replaceChildren();fields.replaceChildren();
 const draw=(o,depth,parent)=>{if(!(o.isMesh||o.isGroup||o.children.length))return;
 const branch=make('div',parent),line=make('div',branch);line.className='world-tree-line';line.style.paddingLeft=Math.min(depth,8)*9+'px';
 if(o.children.length){const isOpen=expanded.has(o.uuid)?expanded.get(o.uuid):(depth<2||o.children.length<=3);
 const toggle=button(isOpen?'−':'+',()=>{expanded.set(o.uuid,!isOpen);renderUI();},line);toggle.className='world-tree-toggle';toggle.setAttribute('aria-label',(isOpen?'Collapse ':'Expand ')+(o.name||o.type));}
 const b=button(o.name||o.type,()=>{selected=o;renderUI();},line);b.className='world-tree-node';b.setAttribute('aria-pressed',String(o===selected));
 if(o.children.length&&(expanded.has(o.uuid)?expanded.get(o.uuid):(depth<2||o.children.length<=3)))o.children.forEach(c=>draw(c,depth+1,branch));};
 world.children.forEach(o=>draw(o,0,list));if(!selected)return;
 const obj=selected;
 for(const axis of ['x','y','z']){const l=make('label',fields,axis.toUpperCase()+' position');const n=make('input',l);n.type='number';n.step='.1';n.value=obj.position[axis];n.onchange=()=>{const a=obj.position[axis],b=Number(n.value);if(n.value===''||!Number.isFinite(b))return renderUI();edit(()=>obj.position[axis]=b,()=>obj.position[axis]=a);};}
 const mats=Array.isArray(obj.material)?obj.material:[obj.material];
 mats.forEach((m,i)=>{if(!m?.color)return;const l=make('label',fields,'Material '+(i+1));const c=make('input',l);c.type='color';c.value='#'+m.color.getHexString();c.onchange=()=>{const v=c.value,old=obj.material, next=m.clone();next.color.set(v);edit(()=>obj.material=Array.isArray(old)?old.map((x,k)=>i===k?next:x):next,()=>obj.material=old);};});
 button('Remove from scene',()=>{const parent=obj.parent;if(parent)edit(()=>{parent.remove(obj);selected=null;},()=>{parent.add(obj);selected=obj;});},fields);
 };
 function edit(apply,revert){apply();history.push({apply,revert});redo=[];dirty=true;renderUI();}
 button('Undo',()=>{const a=history.pop();if(a){a.revert();redo.push(a);dirty=true;renderUI();}});
 button('Redo',()=>{const a=redo.pop();if(a){a.apply();history.push(a);dirty=true;renderUI();}});
 const focus=()=>{const box=new T.Box3().setFromObject(world), p=box.getCenter(new T.Vector3()), size=box.getSize(new T.Vector3()).length()||4;orbit.target.copy(p);return {p,size};};
 const cameras=make('div',bar), guidance=make('p',slot), options=new Map();
 cameras.className='world-camera-controls';cameras.setAttribute('role','group');cameras.setAttribute('aria-label','World camera');
 guidance.className='world-camera-help';slot.insertBefore(guidance,layout);
 let mode='orbit', speed=4, cinematic=null;
 const commands=new Set(['KeyW','KeyA','KeyS','KeyD','KeyQ','KeyE','ArrowUp','ArrowDown','ArrowLeft','ArrowRight']);
 const move=new T.Vector3(),right=new T.Vector3(),at=new T.Vector3();
 const speedLabel=make('label',cameras,'Fly speed');
 const speedField=make('input',speedLabel);speedField.type='range';speedField.min='1';speedField.max='32';speedField.step='1';speedField.value='4';
 speedField.setAttribute('aria-label','Fly speed');
 const speedText=make('output',speedLabel,'4 units/s');
 speedField.oninput=()=>{speed=Number(speedField.value);speedText.textContent=speed+' units/s'};
 for(const [id,label] of [['orbit','Orbit'],['top','Top view'],['fly','First-person fly'],['cinematic','Cinematic orbit']]){
  const b=button(label,()=>setMode(id),cameras);options.set(id,b);
 }
 cameras.append(speedLabel);
 function setMode(next,{reframe=true,grab=true}={}){
  mode=next;fly=next==='fly';orbit.enabled=next==='orbit'||next==='top';keys.clear();pointer=null;
  for(const [id,b] of options)b.setAttribute('aria-pressed',String(next===id));
  speedLabel.hidden=!fly;
  const messages={
   orbit:'Drag to orbit, scroll to zoom, or click an object to select it.',
   top:'Top-down overview. Drag or scroll to adjust the view.',
   fly:'WASD to fly, Q/E down/up, arrows or drag to look, Shift for a burst, Esc to return to Orbit. Fly only: no collision or gravity.',
   cinematic:'Slow automatic orbit around the scene. Switch modes to stop it.'
  };guidance.textContent=messages[next];
  if(next==='top'&&reframe){const {p,size}=focus();camera.position.copy(p).add(new T.Vector3(0,size*.95,.001));orbit.update()}
  if(next==='orbit'&&reframe){const {p,size}=focus();camera.position.copy(p).addScaledVector(new T.Vector3(1,.65,1).normalize(),size*.95);orbit.update()}
  if(next==='cinematic'){
   const {p,size}=focus();cinematic={target:p,radius:Math.max(size*.94,1),rise:Math.max(size*.34,.5),phase:Math.atan2(camera.position.z-p.z,camera.position.x-p.x)};
  }
  renderer.domElement.dataset.cameraMode=next;schedule();
  if(fly&&grab)renderer.domElement.focus();
 }
 button('Fullscreen',()=>document.fullscreenElement?document.exitFullscreen():viewport.requestFullscreen());
 button('Capture PNG',async()=>{
  if(!world.children.length)throw Error('Open a world before taking a screenshot.');
  renderer.render(scene,camera);
  const image=await new Promise(resolve=>renderer.domElement.toBlob(resolve,'image/png'));
  if(!image)throw Error('Could not capture the viewport.');
  const u=URL.createObjectURL(image),a=make('a',slot);a.href=u;a.download='world-view.png';a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(u),1000);
  status.textContent='Viewport screenshot saved.';
 });
 button('Export edited GLB',async()=>{if(!world.children.length)throw Error('Open a world before exporting.');const b=await new GLTFExporter().parseAsync(world,{binary:true});const u=URL.createObjectURL(new Blob([b],{type:'model/gltf-binary'}));const a=document.createElement('a');a.href=u;a.download='edited-world.glb';a.click();setTimeout(()=>URL.revokeObjectURL(u),30000);status.textContent='Edited GLB exported. Original source unchanged.';dirty=false;});
 async function load(buf,name){const tick=++epoch;if(buf.byteLength>256*1024*1024)throw Error('Interactive editor limit: 256 MiB.');
 let o;if(/\.ply(?:[?#]|$)/i.test(name))o=meshPLY(buf);else{const mgr=new T.LoadingManager();mgr.setURLModifier(u=>{if(!/^(blob:|data:)/i.test(u))throw Error('Only embedded assets supported. Import a self-contained GLB or glTF.');return u;});o=(await new GLTFLoader(mgr).parseAsync(buf,'')).scene;}
 if(dead||tick!==epoch){release(o);return;}release(world);world.clear();world.add(o);selected=null;history=[];redo=[];dirty=false;expanded.clear();const {p,size}=focus();camera.position.copy(p).addScaledVector(new T.Vector3(1,.6,1).normalize(),size*.95);camera.far=Math.max(20000,size*20);camera.updateProjectionMatrix();setMode('orbit',{grab:false});renderUI();status.textContent='World opened. Edit a node in the hierarchy, then export a new GLB.';}
 file.onchange=async()=>{const f=file.files[0];file.value='';if(!f||(dirty&&!confirm('Discard unsaved scene edits?')))return;try{if(f.size>256*1024*1024)throw Error('Interactive editor limit: 256 MiB.');await load(await f.arrayBuffer(),f.name);}catch(e){status.textContent=e.message;}};
 let pointer=null;
 const canvas=renderer.domElement;
 canvas.onpointerdown=e=>{canvas.focus();pointer=[e.clientX,e.clientY];if(fly)canvas.setPointerCapture(e.pointerId);};
 canvas.onpointermove=e=>{if(!fly||!pointer||!e.buttons)return;const rot=new T.Euler().setFromQuaternion(camera.quaternion,'YXZ');rot.y-=(e.clientX-pointer[0])*.003;rot.x=T.MathUtils.clamp(rot.x-(e.clientY-pointer[1])*.003,-1.55,1.55);camera.quaternion.setFromEuler(rot);pointer=[e.clientX,e.clientY];schedule();};
 canvas.onpointerup=e=>{if(!fly&&pointer&&Math.hypot(e.clientX-pointer[0],e.clientY-pointer[1])<4){const b=canvas.getBoundingClientRect(),ray=new T.Raycaster();ray.setFromCamera(new T.Vector2((e.clientX-b.left)/b.width*2-1,1-(e.clientY-b.top)/b.height*2),camera);selected=ray.intersectObject(world,true)[0]?.object;for(let n=selected?.parent;n&&n!==world;n=n.parent)expanded.set(n.uuid,true);renderUI();}pointer=null;};
 canvas.onpointercancel=canvas.onlostpointercapture=()=>{pointer=null};
 canvas.onkeydown=e=>{
  if(!fly)return;
  if(e.code==='Escape'){e.preventDefault();setMode('orbit');options.get('orbit')?.focus();return}
  if(commands.has(e.code)||e.code==='ShiftLeft'||e.code==='ShiftRight'){e.preventDefault();keys.add(e.code);schedule()}
 };
 canvas.onkeyup=e=>keys.delete(e.code);canvas.onblur=()=>{keys.clear();pointer=null};
 const resize=new ResizeObserver(()=>{const {width,height}=viewport.getBoundingClientRect();if(width&&height){camera.aspect=width/height;camera.updateProjectionMatrix();renderer.setSize(width,height,false);schedule()}});resize.observe(viewport);
 const visible=new IntersectionObserver(entries=>{inView=entries[0]?.isIntersecting===true;if(inView)schedule();else stop()});
 visible.observe(viewport);
 const mounted=new MutationObserver(()=>{if(!slot.isConnected)dispose()});
 mounted.observe(slot.closest('#page')||slot.parentNode,{childList:true});
 const visibility=()=>{if(document.hidden)stop();else schedule()};
 document.addEventListener('visibilitychange',visibility);
 orbit.addEventListener('change',schedule);
 canvas.addEventListener('webglcontextrestored',schedule);
 function stop(){if(raf)cancelAnimationFrame(raf);raf=0;keys.clear()}
 const dispose=()=>{if(dead)return;dead=true;stop();resize.disconnect();visible.disconnect();mounted.disconnect();
  document.removeEventListener('visibilitychange',visibility);canvas.removeEventListener('webglcontextrestored',schedule);
  orbit.removeEventListener('change',schedule);orbit.dispose();release(world);renderer.dispose();};
 function schedule(){if(!raf&&!dead&&inView&&!document.hidden)raf=requestAnimationFrame(frame)}
 let prev=performance.now();
 function frame(t){
  raf=0;
  if(!slot.isConnected)return dispose();
  if(!inView||document.hidden)return;
  const dt=Math.max(0,Math.min(.05,(t-prev)/1000));prev=t;
  if(fly){
   if([...keys].some(k=>k.startsWith('Arrow'))){
    const rot=new T.Euler().setFromQuaternion(camera.quaternion,'YXZ');
    rot.y+=dt*1.2*(Number(keys.has('ArrowLeft'))-Number(keys.has('ArrowRight')));
    rot.x=T.MathUtils.clamp(rot.x+dt*1.2*(Number(keys.has('ArrowUp'))-Number(keys.has('ArrowDown'))),-1.55,1.55);
    camera.quaternion.setFromEuler(rot);
   }
   camera.getWorldDirection(at);
   right.crossVectors(at,camera.up).normalize();
   const forward=Number(keys.has('KeyW'))-Number(keys.has('KeyS')),
     strafe=Number(keys.has('KeyD'))-Number(keys.has('KeyA')),
     vertical=Number(keys.has('KeyE'))-Number(keys.has('KeyQ'));
   move.copy(at).multiplyScalar(forward).addScaledVector(right,strafe);move.y+=vertical;
   if(move.lengthSq()>0)camera.position.addScaledVector(move.normalize(),dt*speed*(keys.has('ShiftLeft')||keys.has('ShiftRight')?2:1));
  }else if(mode==='cinematic'&&cinematic){
   cinematic.phase+=dt*.24;
   camera.position.copy(cinematic.target).add(at.set(Math.cos(cinematic.phase)*cinematic.radius,cinematic.rise,Math.sin(cinematic.phase)*cinematic.radius));
   camera.lookAt(cinematic.target);
  }else orbit.update();
  renderer.render(scene,camera);
  if(mode==='cinematic'||fly&&keys.size)schedule();
 }
 setMode('orbit',{reframe:false,grab:false});
 schedule();
 if(url)Promise.resolve().then(async()=>{const u=new URL(url,location.href);if(u.origin!==location.origin||!/^https?:$/.test(u.protocol))throw Error('Only local Studio result URLs are accepted.');const r=await fetch(u,{mode:'same-origin',redirect:'error'});if(!r.ok)throw Error('World file unavailable');await load(await r.arrayBuffer(),u.pathname);}).catch(e=>status.textContent=e.message);
 return dispose;
}
window.mountStudioWorldEditor=mountStudioWorldEditor;


