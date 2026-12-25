"""Owner-local view of persisted phone chats. No phone HTTP endpoints."""
import json,re,time
from uuid import uuid4
_ID=re.compile(r'[0-9a-f]{32}')
_KINDS={'Image','Audio','Video','3D model'}
_PAGE=80
def _ident(ident):
    if not isinstance(ident,str) or not _ID.fullmatch(ident):
        raise ValueError('Choose a saved phone chat.')
    return ident
def rows(history,include_desktop=False):
    with history.connection() as db:
        return [{'id':i,'title':t,'pinned':bool(pin),'project_id':None,'source':k} for i,t,k,pin in db.execute(
            "SELECT id,title,kind,pinned FROM conversations AS c WHERE "+("kind IN ('phone','chat')" if include_desktop else "kind='phone'")+" AND EXISTS "
            "(SELECT 1 FROM messages AS m WHERE m.conversation=c.id) ORDER BY pinned DESC,updated DESC,rowid DESC")]
def _message(value,local_asset):
    row=json.loads(value)
    if not isinstance(row,dict) or row.get('role') not in ('user','assistant'):return None
    text=row.get('content')
    out={'role':row['role'],'content':text if isinstance(text,str) else ''}
    asset=row.get('artifact')
    if row['role']=='assistant' and isinstance(asset,dict) and asset.get('kind') in _KINDS:
        url=asset.get('url')
        if isinstance(url,str) and url.startswith('generated/'):
            try:path=local_asset(url)
            except (ValueError,OSError,TypeError):pass
            else:out['artifact']={'url':url,'kind':asset['kind'],'name':path.name,'model':str(asset.get('model') or 'Local model')[:160]}
    return out
def transcript(history,ident,before,local_asset):
    if before is not None and (type(before) is not int or not 0<before<2**63):
        raise ValueError('Choose a valid page of messages.')
    with history.connection() as db:
        db.execute('BEGIN')
        hit=db.execute("SELECT title FROM conversations WHERE id=? AND kind='phone'",(_ident(ident),)).fetchone()
        if not hit:raise ValueError('This saved phone chat no longer exists.')
        args=(ident,before,_PAGE+1) if before else (ident,_PAGE+1)
        clause=' AND id<?' if before else ''
        batch=db.execute('SELECT id,payload FROM messages WHERE conversation=?'+clause+' ORDER BY id DESC LIMIT ?',args).fetchall()
    return {'id':ident,'title':hit[0],'messages':[m for _,v in reversed(batch[:_PAGE]) if (m:=_message(v,local_asset)) is not None],
            'before':batch[_PAGE-1][0] if len(batch)>_PAGE else None}
def continue_on_pc(history,ident,local_asset):
    """One explicit fork per source. Never overwrite edits to a PC continuation."""
    ident=_ident(ident);key='phone_continuation_'+ident
    with history.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        hit=db.execute("SELECT title FROM conversations WHERE id=? AND kind='phone'",(ident,)).fetchone()
        if not hit:raise ValueError('This saved phone chat no longer exists.')
        previous=db.execute('SELECT value FROM preferences WHERE key=?',(key,)).fetchone()
        if previous and db.execute("SELECT 1 FROM conversations WHERE id=? AND kind='chat'",previous).fetchone():
            return previous[0]
        source=db.execute('SELECT payload FROM messages WHERE conversation=? ORDER BY id',(ident,))
        target=uuid4().hex
        db.execute("INSERT INTO conversations(id,title,updated,kind,memory_excluded) VALUES (?,?,?,'chat',1)",(target,('From phone: '+hit[0])[:80],time.time()))
        copied=0
        for value, in source:
            message=_message(value,local_asset)
            if message is not None:
                db.execute('INSERT INTO messages(conversation,payload) VALUES (?,?)',(target,json.dumps(message)))
                copied+=1
        if not copied:raise ValueError('Send a message on the phone first.')
        db.execute('INSERT OR REPLACE INTO preferences(key,value) VALUES (?,?)',(key,target))
        return target

def saved_selection(history):
    # An explicit blank (new chat) differs from a missing setting.
    with history.connection() as db:
        picked=db.execute("SELECT value FROM preferences WHERE key='phone_active_conversation'").fetchone()
        if not picked:return False,None
        ident=picked[0]
        if not ident:return True,None
        valid=isinstance(ident,str) and _ID.fullmatch(ident) and db.execute("SELECT 1 FROM conversations WHERE id=? AND kind IN ('phone','chat')",(ident,)).fetchone()
        return (True,ident) if valid else (False,None)

def remember_selection(history,ident):
    if ident is not None:_ident(ident)
    with history.connection() as db:
        if ident is not None and not db.execute("SELECT 1 FROM conversations WHERE id=? AND kind IN ('phone','chat')",(ident,)).fetchone():
            raise ValueError('Choose an existing saved phone chat.')
        db.execute("INSERT OR REPLACE INTO preferences(key,value) VALUES ('phone_active_conversation',?)",(ident or '',))

# Redact absolute desktop filesystem locations from the phone-visible text projection.
_PHONE_PATH=re.compile(r'(?i)(?<![A-Za-z0-9])(?:[a-z]:[\\/]|\\\\|file://|/(?:Users|home|mnt|tmp|var|opt|etc|private|Volumes)/)[^\s`<>"<>|]+')
def safe_phone_text(value):
    return _PHONE_PATH.sub('[desktop file path]',value) if isinstance(value,str) else ''


# Per-message phone changes are deliberately restricted to phone-origin plain-text
# histories. A complete database snapshot binds the active conversation, exact
# message order, and all following messages before a destructive edit or delete.
# Media, tool/creation receipts and desktop-origin conversations are preserved.
_MESSAGE_STAMP=re.compile(r'[0-9a-f]{64}')
_MESSAGE_FORBIDDEN=('artifact','creation','attachment_data','media','attachments','project_changes','tool_calls','tool_result','files','proposal')
def _plain_message_rows(db,ident):
    if not db.execute("SELECT 1 FROM conversations WHERE id=? AND kind='phone'",(ident,)).fetchone():return None
    batch=db.execute('SELECT id,payload FROM messages WHERE conversation=? ORDER BY id',(ident,)).fetchall()
    # Bound phone-side work and never allow edits to incomplete or oversized
    # transcripts. This is a review policy, not a storage limit.
    if not batch or len(batch)>500 or sum(len(payload) for _,payload in batch)>8_000_000:return None
    values=[]
    for message_id,payload in batch:
        row=json.loads(payload)
        if not isinstance(row,dict) or row.get('role') not in ('user','assistant') or not isinstance(row.get('content'),str) or any(row.get(key) for key in _MESSAGE_FORBIDDEN):return None
        values.append(row)
    return batch,values
def _snapshot_stamp(ident,batch):
    import hashlib
    digest=hashlib.sha256(ident.encode('ascii'))
    for message_id,payload in batch:
        digest.update(str(message_id).encode('ascii')+b'\0')
        digest.update(hashlib.sha256(payload.encode('utf8')).digest())
    return digest.hexdigest()
def phone_message_stamp(history,ident,messages):
    if not isinstance(ident,str) or not _ID.fullmatch(ident):return None
    with history.connection() as db:
        db.execute('BEGIN')
        snapshot=_plain_message_rows(db,ident)
        if snapshot is None:return None
        batch,values=snapshot
        # Chat.snapshot adds a display-only model_attribution value. It is not
        # part of the stored message or mutation stamp.
        strip=lambda row:{key:value for key,value in row.items() if key!='model_attribution'}
        if not isinstance(messages,list) or not all(isinstance(row,dict) for row in messages) or [strip(row) for row in values]!=[strip(row) for row in messages]:return None
        return _snapshot_stamp(ident,batch)
def change_phone_message(history,ident,index,stamp,action,content=None):
    ident=_ident(ident)
    if type(index) is not int or index<0 or not isinstance(stamp,str) or not _MESSAGE_STAMP.fullmatch(stamp) or action not in ('edit','delete'):
        raise ValueError('Choose a current text message.')
    if action=='edit':
        if not isinstance(content,str) or not 1<=len(content.strip())<=20_000:raise ValueError('Enter a message of 1 to 20,000 characters.')
        content=content.strip()
    elif content is not None:raise ValueError('Delete only the selected message.')
    with history.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        snapshot=_plain_message_rows(db,ident)
        if snapshot is None:raise ValueError('Only phone-origin text-only histories can be changed.')
        batch,values=snapshot
        if index>=len(batch) or _snapshot_stamp(ident,batch)!=stamp:raise ValueError('The chat changed. Open the latest messages and try again.')
        message_id,_=batch[index];row=values[index]
        if action=='delete':
            db.execute('DELETE FROM messages WHERE id=? AND conversation=?',(message_id,ident))
        else:
            if row['role']!='user':raise ValueError('Only your own messages can be edited.')
            if row['content']==content:return {'changed':False,'removed_following':0}
            row['content']=content;row.pop('usage',None)
            db.execute('UPDATE messages SET payload=? WHERE id=? AND conversation=?',(json.dumps(row),message_id,ident))
            db.execute('DELETE FROM saved_memories WHERE id=?',(message_id,))
            db.execute('DELETE FROM messages WHERE conversation=? AND id>?',(ident,message_id))
        db.execute('UPDATE conversations SET updated=? WHERE id=?',(time.time(),ident))
        return {'changed':True,'removed_following':len(batch)-index-1 if action=='edit' else 0}
