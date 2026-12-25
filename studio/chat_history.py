"""Local conversations and user-editable memory shared by chat sessions."""
import json
import re
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path
from uuid import uuid4

COMMON_WORDS = set("""
    about after also another been before could does from have into just like make more
    most much need only other over please same some than that them then there these they
    thing this those through using very want were what when where which while will with
    would your know remember tell answer explain show help
""".split())

PREVIOUS_CHAT = re.compile(
    r'\b(?:last|previous|prior|earlier|other)\s+(?:chat|conversation|session)\b'
    r'|\b(?:last|previous|prior)\s+(?:question|prompt|request|message)\b'
    r'|\b(?:chat|conversation)\s+before\s+this\b',
    re.IGNORECASE,
)
MEMORY_REQUEST = re.compile(r'^\s*(?:please\s+)?remember\s+(?:that\s+)?(.+?)\s*$', re.IGNORECASE)
PROFILE_FACT = re.compile(r"^\s*(?:my name is|you can call me|i prefer|i work with|i use)\s+\S[^?\n]*$", re.IGNORECASE)
RESUME_CONTEXT = re.compile(r'\b(?:where we left off|(?:continue|resume|pick up)\s+(?:from|where|our|the last)|'
                            r'(?:our|my|the)\s+(?:last|previous|earlier)\s+(?:project|work|topic|chat))',re.I)
LAST_PROJECT = re.compile(r'\b(?:last|previous|earlier|most recent)\s+(?:game\s+)?project\b',re.I)


def asks_for_previous_message(text):
    return bool(PREVIOUS_CHAT.search(text) and re.search(
        r"\b(?:ask|asked|asking|say|said|tell|told|question|prompt|request|message|remember|recall|discuss)\b",
        text, re.IGNORECASE,
    ))

def keywords(text):
    return set(re.findall(r'[^\W\d_]{4,}', text.casefold())) - COMMON_WORDS


class ChatHistory:
    def __init__(self, app):
        self.path = Path(app) / 'chat-history.sqlite3'
        with self.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY, title TEXT NOT NULL, updated REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY,
                    conversation TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                    payload TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS by_conversation ON messages(conversation, id);
                CREATE TABLE IF NOT EXISTS preferences (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS saved_memories (
                    id INTEGER PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
                    fact TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS projects (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, folder TEXT,
                    pinned INTEGER NOT NULL DEFAULT 0, updated REAL NOT NULL
                );
            """)
            db.execute('BEGIN IMMEDIATE')
            if 'kind' not in {row[1] for row in db.execute('PRAGMA table_info(conversations)')}:
                db.execute("ALTER TABLE conversations ADD COLUMN kind TEXT NOT NULL DEFAULT 'chat'")

            if 'pinned' not in {row[1] for row in db.execute('PRAGMA table_info(conversations)')}:
                db.execute('ALTER TABLE conversations ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0')
            if 'workspace' not in {row[1] for row in db.execute('PRAGMA table_info(conversations)')}:
                db.execute('ALTER TABLE conversations ADD COLUMN workspace TEXT')
            if 'project_id' not in {row[1] for row in db.execute('PRAGMA table_info(conversations)')}:
                db.execute('ALTER TABLE conversations ADD COLUMN project_id TEXT REFERENCES projects(id) ON DELETE SET NULL')
            if 'memory_excluded' not in {row[1] for row in db.execute('PRAGMA table_info(conversations)')}:
                db.execute('ALTER TABLE conversations ADD COLUMN memory_excluded INTEGER NOT NULL DEFAULT 0')

    def projects(self):
        with self.connection() as db:
            return [{'id': ident,'name': name,'folder': folder,'pinned': bool(pinned)}
                    for ident,name,folder,pinned in db.execute(
                        'SELECT id,name,folder,pinned FROM projects ORDER BY pinned DESC,updated DESC')]

    def save_project(self,name,folder,ident=None):
        with self.connection() as db:
            if ident:
                if not db.execute('UPDATE projects SET name=?,folder=? WHERE id=?',(name,folder,ident)).rowcount:
                    raise ValueError('This project no longer exists.')
                db.execute('UPDATE conversations SET workspace=? WHERE project_id=?',(folder,ident))
            else:
                ident=uuid4().hex
                db.execute('INSERT INTO projects(id,name,folder,updated) VALUES (?,?,?,?)',(ident,name,folder,time.time()))
        return ident

    def manage_project(self,ident,action):
        with self.connection() as db:
            if action=='pin':result=db.execute('UPDATE projects SET pinned=NOT pinned WHERE id=?',(ident,))
            elif action=='remove':
                db.execute('DELETE FROM saved_memories WHERE id IN (SELECT messages.id FROM messages JOIN conversations ON conversation=conversations.id WHERE project_id=?)',(ident,))
                db.execute('UPDATE conversations SET memory_excluded=1,workspace=NULL WHERE project_id=?',(ident,))
                result=db.execute('DELETE FROM projects WHERE id=?',(ident,))
            else:raise ValueError('Unknown project action.')
            if not result.rowcount:raise ValueError('This project no longer exists.')

    def workspace(self,ident):
        with self.connection() as db:
            row=db.execute('SELECT workspace FROM conversations WHERE id=?',(ident,)).fetchone()
            return row[0] if row else None

    def set_workspace(self,ident,folder):
        with self.connection() as db:
            db.execute('UPDATE conversations SET workspace=? WHERE id=?',(folder,ident))

    def organize(self, ident, title=None, pinned=None):
        with self.connection() as db:
            db.execute('UPDATE conversations SET title=COALESCE(?,title), pinned=COALESCE(?,pinned) WHERE id=?',
                       (title, pinned, ident))

    def change_message(self, ident, index, content=None, remember=False):
        with self.connection() as db:
            row = db.execute('SELECT id,payload FROM messages WHERE conversation=? ORDER BY id LIMIT 1 OFFSET ?',
                             (ident, index)).fetchone()
            if row is None:
                raise ValueError('Message unavailable.')
            message_id, payload = row
            if content is None:
                db.execute('DELETE FROM messages WHERE id=?', (message_id,))
                return
            message = json.loads(payload)
            if message.get('role')!='user':raise PermissionError('Only your own messages can be edited.')
            if message.get('content') != content:
                message.pop('usage',None)
            message['content'] = content
            db.execute('UPDATE messages SET payload=? WHERE id=?', (json.dumps(message),message_id))
            db.execute('DELETE FROM saved_memories WHERE id=?', (message_id,))
            fact = memory_fact(content) if remember and message['role']=='user' else None
            if fact:
                db.execute('INSERT INTO saved_memories VALUES (?,?)', (message_id,fact))

    @contextmanager
    def connection(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.execute('PRAGMA foreign_keys = ON')
            db.execute('PRAGMA secure_delete = ON')
            yield db

    def list(self, kind='chat'):
        with self.connection() as db:
            return [{'id': ident, 'title': title, 'pinned': bool(pinned),'project_id':project_id}
                    for ident,title,pinned,project_id in db.execute(
                'SELECT id, title, pinned, project_id FROM conversations WHERE kind = ? ORDER BY pinned DESC, updated DESC, rowid DESC', (kind,))]

    def conversation_kind(self,ident):
        with self.connection() as db:
            row=db.execute('SELECT kind FROM conversations WHERE id=?',(ident,)).fetchone()
        return row[0] if row else None

    def conversation_model(self,ident):
        with self.connection() as db:
            row=db.execute('SELECT value FROM preferences WHERE key=?',('chat_model:'+ident,)).fetchone()
        return row[0] if row else 'llm'

    def set_conversation_model(self,ident,model):
        with self.connection() as db:
            if not db.execute("SELECT 1 FROM conversations WHERE id=? AND kind IN ('chat','phone')",(ident,)).fetchone():raise ValueError('Choose an existing Chat conversation.')
            db.execute('INSERT OR REPLACE INTO preferences(key,value) VALUES (?,?)',('chat_model:'+ident,model))

    def create(self, kind='chat', project_id=None, workspace=None):
        ident = uuid4().hex
        with self.connection() as db:
            db.execute('INSERT INTO conversations(id,title,updated,kind,project_id,workspace) VALUES (?, ?, ?, ?, ?, ?)',
                       (ident,'New chat',time.time(),kind,project_id,workspace))
        return ident

    def load(self, ident):
        with self.connection() as db:
            if db.execute('SELECT 1 FROM conversations WHERE id = ?', (ident,)).fetchone() is None:
                raise ValueError('This conversation no longer exists.')
            return [json.loads(row[0]) for row in db.execute(
                'SELECT payload FROM messages WHERE conversation = ? ORDER BY id', (ident,))]

    def append(self, ident, message, title=None, fact=None, replace_answer=False):
        message.setdefault('created_at', time.time())
        with self.connection() as db:
            if replace_answer:
                row=db.execute('SELECT id,payload FROM messages WHERE conversation=? ORDER BY id DESC LIMIT 1',(ident,)).fetchone()
                if row and json.loads(row[1]).get('role')=='assistant':
                    db.execute('DELETE FROM messages WHERE id=?',(row[0],))
            result = db.execute('INSERT INTO messages(conversation,payload) VALUES (?,?)', (ident, json.dumps(message)))
            if fact:
                db.execute('INSERT INTO saved_memories VALUES (?, ?)', (result.lastrowid, fact))
            db.execute('UPDATE conversations SET updated = ?, title = COALESCE(?, title) WHERE id = ?',
                       (time.time(), title, ident))

    def delete(self, ident):
        with self.connection() as db:
            db.execute('DELETE FROM conversations WHERE id = ?', (ident,))

    def save_changes(self,ident,index,details):
        with self.connection() as db:
            row=db.execute('SELECT id,payload FROM messages WHERE conversation=? ORDER BY id LIMIT 1 OFFSET ?',
                           (ident,index)).fetchone()
            if row is None:return
            message=json.loads(row[1]);message['project_changes']=details
            db.execute('UPDATE messages SET payload=? WHERE id=?',(json.dumps(message),row[0]))

    def recall(self, current, question, project_id=None, max_bytes=None):
        explicit = asks_for_previous_message(question)
        resume = bool(RESUME_CONTEXT.search(question))
        terms = keywords(question)
        if max_bytes==0 or not terms and not explicit and not resume and not project_id:
            return []
        with self.connection() as db:
            rows = db.execute(
                "SELECT conversation, conversations.title, projects.name, conversations.project_id, "
                "json_extract(payload, '$.role'), substr(json_extract(payload, '$.content'),1,1200), "
                "json_extract(payload, '$.recall_used') "
                "FROM messages JOIN conversations ON conversation=conversations.id "
                "LEFT JOIN projects ON conversations.project_id=projects.id "
                "WHERE kind='chat' AND memory_excluded=0 AND conversation != ? "
                "ORDER BY (conversations.project_id IS ?) DESC, messages.id DESC LIMIT 400",
                (current,project_id or '')).fetchall()
        relevant, replies, seen = [], {}, set()
        for conversation, title, project, owner, role, content, recalled in rows:
            if recalled and role=='assistant':continue
            content = ' '.join((content or '').split())
            topic=project or title
            if max_bytes is not None:
                max_bytes-=len(content.encode('utf-8'))+len(topic.encode('utf-8'))
                if max_bytes<0:break
            if role=='assistant':
                replies[conversation]=content
                continue
            if role!='user':continue
            reply=replies.pop(conversation,'')
            if not content or len(content)<12 or asks_for_previous_message(content) or RESUME_CONTEXT.search(content):continue
            if explicit:return [content]
            key=content.casefold()
            if key in seen or key==question.strip().casefold() or memory_fact(content):continue
            score=2*len(terms & keywords(content)) + len(terms & keywords(reply)) + 2*len(terms & keywords(topic))
            if project_id and owner==project_id:score+=2
            if score or resume:
                seen.add(key)
                relevant.append((score,{'topic':topic,'user':content[:600],'assistant':reply[:800]}))
        if not resume:relevant.sort(key=lambda item:item[0],reverse=True)
        return [item for _,item in relevant[:3]]

    def last_project(self):
        with self.connection() as db:
            return db.execute(
                "SELECT COALESCE(projects.name, conversations.title), "
                "(SELECT substr(json_extract(payload,'$.content'),1,500) FROM messages "
                " WHERE conversation=conversations.id AND json_extract(payload,'$.role')='user' "
                " ORDER BY messages.id LIMIT 1) "
                "FROM conversations LEFT JOIN projects ON projects.id=conversations.project_id "
                "WHERE conversations.kind='chat' AND memory_excluded=0 "
                "AND (conversations.workspace IS NOT NULL OR projects.id IS NOT NULL) "
                "AND EXISTS (SELECT 1 FROM messages WHERE conversation=conversations.id) "
                "ORDER BY conversations.updated DESC LIMIT 1").fetchone()

    def saved_memories(self):
        with self.connection() as db:
            return [{'id': ident, 'fact': fact} for ident, fact in db.execute(
                'SELECT id, fact FROM saved_memories ORDER BY id DESC')]

    def forget(self, ident):
        with self.connection() as db:
            db.execute('DELETE FROM saved_memories WHERE id = ?', (ident,))

    def memory(self):
        with self.connection() as db:
            row = db.execute("SELECT value FROM preferences WHERE key = 'memory'").fetchone()
            return row[0] if row else ''

    def save_memory(self, value):
        if not isinstance(value, str) or len(value) > 2000:
            raise ValueError('Use at most 2,000 characters for shared memory.')
        with self.connection() as db:
            db.execute("INSERT OR REPLACE INTO preferences VALUES ('memory', ?)", (value.strip(),))


def memory_fact(text):
    if asks_for_previous_message(text):
        return None
    request = MEMORY_REQUEST.fullmatch(text)
    if request and '?' not in request[1]:
        return request[1][:400]
    if len(text) <= 250 and PROFILE_FACT.fullmatch(text):
        return text.strip()
    return None
