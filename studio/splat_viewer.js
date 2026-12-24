import * as THREE from 'three';
import {OrbitControls} from 'three/addons/controls/OrbitControls.js';
import {SparkRenderer,SplatMesh} from './assets/spark/spark.module.min.js';

class StudioSplatViewer extends HTMLElement {
 async connectedCallback(){
  if(this.cleanup)return;
  let disposed=false,renderer,orbit,spark,splat,resize;
  this.resetView=null;
  this.flipUpright=null;
  this.cleanup=()=>{
   disposed=true;
   resize?.disconnect();
   renderer?.setAnimationLoop(null);
   orbit?.dispose();
   splat?.dispose();
   spark?.dispose?.();
   renderer?.dispose();
   renderer?.forceContextLoss();
   this.replaceChildren();
   this.resetView=this.flipUpright=this.capturePreview=null;
   this.cleanup=null;
  };
  try{
   renderer=new THREE.WebGLRenderer({antialias:false});
   renderer.setClearColor(0x151d28);
   renderer.setPixelRatio(Math.min(devicePixelRatio,1.5));
   const scene=new THREE.Scene();
   const camera=new THREE.PerspectiveCamera(48,1,.01,1000);
   spark=new SparkRenderer({renderer});
   scene.add(spark);
   this.append(renderer.domElement);
   orbit=new OrbitControls(camera,renderer.domElement);
   splat=new SplatMesh({url:this.dataset.src,raycastable:false});
   const pivot=new THREE.Group();
   pivot.add(splat);
   scene.add(pivot);
   await splat.initialized;
   if(disposed){splat.dispose();return}
   const bounds=splat.getBoundingBox();
   const center=bounds.getCenter(new THREE.Vector3());
   const radius=bounds.getSize(new THREE.Vector3()).length()/2;
   if(!Number.isFinite(radius)||radius<=0)throw new Error('This splat contains no visible points.');
   // ComfyUI Gaussian reconstruction uses camera coordinates (+Y down, +Z forward).
   // Rotate about the asset center to match the GLB preview's Y-up frame.
   const upright=new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(1,0,0),Math.PI);
   pivot.position.copy(center);
   splat.position.copy(center).negate();
   pivot.quaternion.copy(upright);
   camera.position.copy(center).addScaledVector(new THREE.Vector3(.2,.1,1).normalize(),radius*2.8);
   camera.near=Math.max(.0001,radius/1000);
   camera.far=radius*100;
   orbit.target.copy(center);
   orbit.minDistance=radius*.025;
   orbit.maxDistance=radius*12;
   orbit.enableRotate=false;
   orbit.update();
   orbit.saveState();
   this.resetView=()=>{pivot.quaternion.copy(upright);orbit.reset()};
   this.flipUpright=()=>{upright.multiply(new THREE.Quaternion(1,0,0,0));this.resetView()};

   // Use view-relative quaternions for the turntable so both poles can be crossed.
   // OrbitControls continues to handle panning, mouse-wheel and pinch zoom.
   const canvas=renderer.domElement;
   const right=new THREE.Vector3(),up=new THREE.Vector3(),axis=new THREE.Vector3();
   const turn=new THREE.Quaternion();
   const touches=new Set();
   let drag=null;
   canvas.addEventListener('pointerdown',event=>{
    if(event.pointerType==='touch')touches.add(event.pointerId);
    if(touches.size>1){drag=null;return}
    if(event.button!==0||event.shiftKey||event.ctrlKey||event.metaKey)return;
    drag={id:event.pointerId,x:event.clientX,y:event.clientY};
    canvas.setPointerCapture(event.pointerId);
   });
   canvas.addEventListener('pointermove',event=>{
    if(drag?.id!==event.pointerId)return;
    const dx=event.clientX-drag.x,dy=event.clientY-drag.y;
    drag.x=event.clientX;drag.y=event.clientY;
    const distance=Math.hypot(dx,dy);
    if(!distance)return;
    right.set(1,0,0).applyQuaternion(camera.quaternion);
    up.set(0,1,0).applyQuaternion(camera.quaternion);
    axis.copy(up).multiplyScalar(dx).addScaledVector(right,dy).normalize();
    turn.setFromAxisAngle(axis,distance*Math.PI/Math.max(1,Math.min(canvas.clientWidth,canvas.clientHeight)));
    pivot.quaternion.premultiply(turn).normalize();
   });
   for(const name of ['pointerup','pointercancel','lostpointercapture'])canvas.addEventListener(name,event=>{
    touches.delete(event.pointerId);
    if(drag?.id===event.pointerId)drag=null;
   });
   resize=new ResizeObserver(()=>{
    const width=this.clientWidth,height=this.clientHeight;
    if(!width||!height)return;
    camera.aspect=width/height;
    camera.updateProjectionMatrix();
    renderer.setSize(width,height,false);
   });
   resize.observe(this);
   this.capturePreview=()=>{
    const width=this.clientWidth,height=this.clientHeight;
    renderer.setSize(width,height,false);
    camera.aspect=width/height;camera.updateProjectionMatrix();
    renderer.render(scene,camera);
    return renderer.domElement.toDataURL('image/png');
   };
   renderer.setAnimationLoop(()=>renderer.render(scene,camera));
   this.dispatchEvent(new Event('load'));
  }catch(error){
   if(!disposed){this.cleanup();this.dispatchEvent(new CustomEvent('error',{detail:error}))}
  }
 }
 disconnectedCallback(){this.cleanup?.()}
}
customElements.define('studio-splat-viewer',StudioSplatViewer);
