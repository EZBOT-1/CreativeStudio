/* A scoped, in-session user-message FIFO. Queueing is not an engine job:
   only accepted sends leave the queue. A failed/ambiguous send is retained. */
(() => {
  class MessageQueue {
    constructor({limit=20,byteLimit=96_000_000,charLimit=800_000}={}){
      this.limit=limit;this.byteLimit=byteLimit;this.charLimit=charLimit;
      this.rows=[];this.serial=0;this.inFlight=null;this.changed=()=>{};
    }
    list(scope){return this.rows.filter(row=>row.scope===scope);}
    count(){return this.rows.length;}
    find(scope,id){return this.rows.find(row=>row.scope===scope&&row.id===id);}
    enqueue(scope,message){
      if(typeof scope!=='string'||!scope||!message||typeof message.text!=='string'||!message.text.trim())throw Error('Enter a message first.');
      const bytes=Number(message.bytes||0);
      if(!Number.isFinite(bytes)||bytes<0||this.rows.length>=this.limit||this.rows.reduce((n,row)=>n+row.bytes,bytes)>this.byteLimit||
          this.rows.reduce((n,row)=>n+row.text.length,message.text.length)>this.charLimit)
        throw Error('The message queue is full. Send or remove a queued message first.');
      const row={...message,bytes,scope,id:'queued-'+(++this.serial),state:'queued',note:''};
      this.rows.push(row);this.changed();return row;
    }
    remove(scope,id){
      const row=this.find(scope,id);if(!row||row===this.inFlight)return null;
      this.rows.splice(this.rows.indexOf(row),1);this.changed();return row;
    }
    steer(scope,id){
      const row=this.find(scope,id);if(!row||row===this.inFlight)return false;
      this.rows.splice(this.rows.indexOf(row),1);
      let index=this.rows.findIndex(other=>other.scope===scope&&other!==this.inFlight);
      if(index<0)index=this.rows.length;
      row.state='queued';row.note='';this.rows.splice(index,0,row);this.changed();return true;
    }
    migrate(from,to){
      if(!from||!to||from===to)return;
      for(const row of this.rows)if(row.scope===from)row.scope=to;
      this.changed();
    }
    reset(){this.rows=[];this.changed();}
    head(scope){return this.list(scope)[0];}
    canDispatch(scope){return !this.inFlight&&this.head(scope)?.state==='queued';}
    hold(scope,note){
      const row=this.head(scope);if(!row||row.state!=='queued')return false;
      row.state='held';row.note=String(note||'Review needed before sending.');this.changed();return true;
    }
    async dispatch(scope,send){
      if(!this.canDispatch(scope))return false;
      const row=this.head(scope);this.inFlight=row;row.state='sending';this.changed();
      try{
        const outcome=await send(row);
        if(!this.rows.includes(row))return false;
        if(outcome===true||outcome?.accepted===true){this.rows.splice(this.rows.indexOf(row),1);return true;}
        if(outcome?.defer===true){row.state='queued';row.note='';return false;}
        row.state='held';row.note=String(outcome?.note||'Not sent. Review the message, then retry.');return false;
      }catch(error){
        if(this.rows.includes(row)){row.state='held';row.note=String(error?.message||error||'Could not confirm the send.');}
        return false;
      }finally{this.inFlight=null;this.changed();}
    }
  }
  function render(holder,queue,scope,{remove,steer,blocked=false}={}){
    const rows=queue.list(scope);
    holder.hidden=!rows.length;
    // Keep open menus and focused controls intact during periodic status polls.
    const signature=JSON.stringify([scope,blocked,rows.map(row=>[row.id,row.state,row.note,row.text,row.modelLabel,row.attachmentCount])]);
    if(holder.dataset.queueSignature===signature)return;
    holder.dataset.queueSignature=signature;
    const node=(tag,txt,cls)=>{const item=document.createElement(tag);if(txt!=null)item.textContent=txt;if(cls)item.className=cls;return item;};
    const heading=node('div',null,'message-queue-heading');
    heading.append(node('strong',rows.length+' queued message'+(rows.length===1?'':'s')),node('span','Keep Chat open · sends in order','message-queue-hint'));
    const list=node('div',null,'message-queue-list');list.setAttribute('role','list');
    for(const [index,row] of rows.entries()){
      const card=node('div',null,'message-queue-entry');card.setAttribute('role','listitem');card.dataset.queueId=row.id;
      const info=node('div',null,'message-queue-info'),text=node('p',row.text,'message-queue-text');
      text.title=row.text;
      const detail=[row.state==='sending'?'Sending…':row.state==='held'?'Paused':index===0?'Next':'Queued',row.modelLabel,
        row.attachmentCount?row.attachmentCount+' attachment'+(row.attachmentCount===1?'':'s'):''].filter(Boolean).join(' · ');
      info.append(text,node('small',detail,'message-queue-meta'));
      if(row.note){const notice=node('small',row.note,'message-queue-note');notice.setAttribute('role','status');info.append(notice);}
      const options=node('details',null,'message-queue-menu');options.dataset.dismissMenu='';
      const trigger=node('summary','⋯');trigger.setAttribute('aria-label','Options for queued message '+(index+1));trigger.title='Queued message options';
      const panel=node('div',null,'message-queue-options');
      const act=(label,fn)=>{const b=node('button',label);b.type='button';b.disabled=row.state==='sending';b.onclick=()=>{options.open=false;fn?.(row);};return b;};
      const priority=act('Steer (send next)',steer);
      priority.title='Move this message to the front. It sends when the active work finishes; it does not edit the running model request.';
      panel.append(priority);
      if(row.state==='held')panel.append(act('Retry send',steer));
      panel.append(act('Delete',remove));options.append(trigger,panel);card.append(info,options);list.append(card);
    }
    holder.replaceChildren(heading,list);
    if(blocked&&rows.length)holder.append(node('p','Review the current result before automatically sending the next message.','message-queue-note'));
  }
  window.studioMessageQueue={create:options=>new MessageQueue(options),render};
})();
