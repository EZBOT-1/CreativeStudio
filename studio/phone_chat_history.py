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
        return [{'id':i,'title':t,'pinned':False,'project_id':None,'source':k} for i,t,k in db.execute(
            "SELECT id,title,kind FROM conversations AS c WHERE "+("kind IN ('phone','chat')" if include_desktop else "kind='phone'")+" AND EXISTS "
            "(SELECT 1 FROM messages AS m WHERE m.conversation=c.id) ORDER BY updated DESC,rowid DESC")]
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
