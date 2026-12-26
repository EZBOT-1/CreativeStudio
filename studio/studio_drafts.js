/* Local, opt-in workspace drafts. Never bind source files, consent, credentials or approvals. */
(()=>{'use strict';
 const prefix='studioDraft:v1:';
 const allowed=/^[a-zA-Z0-9_:/.-]{1,160}$/;
 const bindings=new WeakMap();
 const key=(scope,name)=>allowed.test(scope)&&allowed.test(name)?prefix+scope+':'+name:null;
 function read(scope,name){const k=key(scope,name);if(!k)return null;try{return JSON.parse(localStorage.getItem(k))}catch{return null}}
 function write(scope,name,value){const k=key(scope,name);if(!k)return;if(typeof value==='string'&&value.length>65536)return;if(typeof value!=='string'&&typeof value!=='boolean')return;try{localStorage.setItem(k,JSON.stringify(value))}catch{}}
 function restore(scope,name,control){const value=read(scope,name);if(value===null)return false;
  if(control.type==='checkbox'){if(typeof value!=='boolean')return false;control.checked=value;return true}
  if(typeof value!=='string')return false;
  if(control.tagName==='SELECT'&&![...control.options].some(o=>o.value===value&&!o.disabled&&!o.closest('optgroup')?.disabled))return false;
  const old=control.value;control.value=value;
  if((control.type==='number'&&value!==''&&control.value==='')||control.validity?.rangeUnderflow||control.validity?.rangeOverflow||control.validity?.stepMismatch){control.value=old;return false}
  return true;
 }
 function bind(scope,name,control,{restoreNow=true}={}){if(!control||bindings.has(control))return control;
  if(!['SELECT','TEXTAREA','INPUT'].includes(control.tagName)||control.readOnly||['file','password','hidden','radio','button','submit'].includes(control.type)||!key(scope,name))return control;
  bindings.set(control,[scope,name]);if(restoreNow)restore(scope,name,control);
  const save=()=>{if(control.disabled||control.validity?.rangeUnderflow||control.validity?.rangeOverflow||control.validity?.stepMismatch)return;write(scope,name,control.type==='checkbox'?control.checked:control.value)};
  control.addEventListener('input',save);control.addEventListener('change',save);
  return control;
 }
 window.studioDraft=Object.freeze({read,write,restore,bind,has:control=>bindings.has(control)});
})();
