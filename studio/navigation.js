/* Keep scrolling at the window edge, including over unused space and previews. */
const wheelRemainder=new WeakMap();
document.addEventListener('wheel',event=>{
 if(event.defaultPrevented||event.ctrlKey||event.metaKey||!event.deltaY||Math.abs(event.deltaX)>Math.abs(event.deltaY))return;
 if(document.querySelector('dialog[open]'))return;
 const path=event.composedPath();
 const target=path.find(n=>n instanceof Element)||event.target;
 // Mouse-wheel up reveals tabs to the right; down returns left.
 const tabs=target.closest?.('.studio-horizontal-tabs');
 if(tabs&&tabs.scrollWidth>tabs.clientWidth){
  if(!event.cancelable)return;
  event.preventDefault();event.stopImmediatePropagation();
  const pixels=-event.deltaY*(event.deltaMode===1?16:event.deltaMode===2?tabs.clientWidth:1);
  const carry=wheelRemainder.get(tabs)||0;
  const value=pixels+(Math.sign(carry)===Math.sign(pixels)?carry:0);
  const dx=Math.trunc(value);
  wheelRemainder.set(tabs,value-dx);
  if(dx)tabs.scrollBy({left:dx,behavior:'instant'});
  return;
 }
 const panel=target.closest?.('.tasks-panel');
 // Leave inertia and nested details to the browser. Contain short panels too.
 if(panel){
  if(panel.scrollHeight<=panel.clientHeight)event.preventDefault();
  return;
 }
 if(target.closest?.('.recent-action-menu'))return;
 const recent=target.closest?.('.recent-output-scroll');
 if(recent){
  if(!event.cancelable)return;
  const page=recent.closest('#page');
  const end=Math.max(0,recent.scrollHeight-recent.clientHeight);
  const atEdge=event.deltaY<0?recent.scrollTop<=0.5:recent.scrollTop>=end-0.5;
  const owner=atEdge?page:recent;
  if(!owner||owner.hidden)return;
  event.preventDefault();event.stopImmediatePropagation();
  const pixels=event.deltaY*(event.deltaMode===1?16:event.deltaMode===2?owner.clientHeight:1);
  const carry=wheelRemainder.get(owner)||0;
  const value=pixels+(Math.sign(carry)===Math.sign(pixels)?carry:0);
  const dy=Math.trunc(value);
  wheelRemainder.set(owner,value-dy);
  if(dy)owner.scrollBy({top:dy,behavior:'instant'});
  return;
 }
 if(path.some(n=>n?.tagName==='MODEL-VIEWER'||n?.classList?.contains('rig-scene')||n?.classList?.contains('studio-splat-viewer')))return;
 const sidebar=target.closest?.('aside');if(sidebar){const scroll=sidebar.querySelector('.studio-navigation')||sidebar;if(scroll.scrollHeight>scroll.clientHeight){event.preventDefault();scroll.scrollBy({top:event.deltaY,behavior:'auto'})}event.stopImmediatePropagation();return}
 const inner=target.closest?.('textarea,.studio-input-scroll,.tasks-panel,.joint-list,.file-picker,.metrics,.chat-messages,.chat-history');
 if(inner&&inner.scrollHeight>inner.clientHeight+2&&((event.deltaY>0&&inner.scrollTop+inner.clientHeight<inner.scrollHeight-1)||(event.deltaY<0&&inner.scrollTop>0)))return;
 const scroll=document.querySelector('#page');if(!scroll||scroll.hidden||scroll.scrollHeight<=scroll.clientHeight)return;
 event.preventDefault();event.stopImmediatePropagation();scroll.scrollBy({top:event.deltaY,behavior:'auto'});
},{passive:false,capture:true});
