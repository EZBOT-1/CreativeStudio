"""Private JSONL prompt/completion or chat datasets for a bounded local CausalLM trainer."""
from hashlib import sha256
from pathlib import Path
import itertools
import json
import os
import re
import shutil
import tempfile
import unicodedata
import uuid

from training_datasets import _directory,_entry,_read,_json_write

_ID=re.compile(r'[0-9a-f]{32}\Z')
_DATA_LIMIT=12*1024**2
_LINE_LIMIT=24*1024
_MAX_LINES=5000
_MARKS=('<|im_start|>','<|im_end|>','<|endoftext|>')


def text(value):
    if not isinstance(value,str):
        raise ValueError('Expected a text string.')
    value=value.replace('\r\n','\n').strip()
    if not value or len(value)>8192 or any(unicodedata.category(c) in ('Cc','Cs') and c not in '\n\t' for c in value):
        raise ValueError('Empty, invalid or oversized text.')
    if any(mark in value for mark in _MARKS):
        raise ValueError('Exclude reserved chat-template markers from dataset text.')
    return value


def _canonical(value):
    if not isinstance(value,dict):
        raise ValueError('Require JSON objects.')
    if set(value)=={'prompt','completion'}:
        return {'messages':[{'role':'user','content':text(value['prompt'])},
                            {'role':'assistant','content':text(value['completion'])}]}
    if set(value)!={'messages'}:
        raise ValueError('Expected prompt/completion or a messages array.')
    source=value['messages']
    if not isinstance(source,list) or not 2<=len(source)<=17:
        raise ValueError('Require 2–17 messages.')
    cleaned=[]
    turn='user'
    for index,row in enumerate(source):
        if not isinstance(row,dict) or set(row)!={'role','content'}:
            raise ValueError('Require plain role and content.')
        role=row['role']
        if index==0 and role=='system':
            pass
        elif role==turn:
            turn='assistant' if role=='user' else 'user'
        else:
            raise ValueError('Only one optional system turn then paired user/assistant turns.')
        cleaned.append({'role':role,'content':text(row['content'])})
    if cleaned[-1]['role']!='assistant':
        raise ValueError('Chats must end with an assistant reply.')
    result={'messages':cleaned}
    if len(_encoded(result))>_LINE_LIMIT:
        raise ValueError('Record exceeds text byte budget.')
    return result


def _encoded(obj):
    return json.dumps(obj,ensure_ascii=True,separators=(',',':')).encode('ascii')


def _split(data,percent,seed):
    if (type(percent) is not int or not 0<=percent<=50 or type(seed) is not int
            or not 0<=seed<2**31):
        raise ValueError('Validation must be 0–50%; use a nonnegative 32-bit seed.')
    keys=set()
    for row in data:
        # Group the latest user prompt so alternate completions and conversations
        # cannot appear in both training and holdout.
        keys.add(sha256(row['messages'][-2]['content'].encode('utf-8')).hexdigest())
    ordered=sorted(keys,key=lambda key:sha256(f'{seed}:{key}'.encode()).digest())
    n=min(len(keys)-1,max(1,(len(keys)*percent+50)//100)) if percent and len(keys)>1 else 0
    validation=set(ordered[:n])
    train,holdout=[],[]
    for row in data:
        key=sha256(row['messages'][-2]['content'].encode('utf-8')).hexdigest()
        (holdout if key in validation else train).append(row)
    return train,holdout


def _write_rows(path,rows):
    with path.open('xb') as out:
        for row in rows:
            out.write(_encoded(row)+b'\n')


def _load_rows(path):
    lines=_read(path,_DATA_LIMIT*2).splitlines()
    if len(lines)>_MAX_LINES:
        raise ValueError('Managed split exceeds dataset row limit.')
    return [_canonical(json.loads(line)) for line in lines]


class LanguageDatasets:
    """Data stays in private managed JSONL; lists return counts and never examples."""

    def __init__(self,root):
        parent=_directory(Path(root).parent)
        self.root=parent/Path(root).name
        self.root.mkdir(exist_ok=True)
        self.root=_directory(self.root)

    def _project(self,ident):
        if not isinstance(ident,str) or not _ID.fullmatch(ident):
            raise ValueError('Invalid private language dataset ID.')
        return _directory(self.root/ident)

    def create(self,name,source,validation_percent=20,seed=42):
        if not isinstance(name,str) or not name.strip() or len(name.strip())>80 or any(ord(c)<32 for c in name):
            raise ValueError('Choose a private dataset label of 1–80 characters.')
        path=Path(source)
        folder=_directory(path.parent)
        if path.suffix.lower()!='.jsonl' or folder.is_relative_to(self.root):
            raise ValueError('Choose a local JSONL file outside the managed dataset store.')
        data=_read(folder/path.name,_DATA_LIMIT)
        rows=[]
        malformed=duplicate=0
        ids=set()
        lines=data.split(b'\n')
        if len(lines)>_MAX_LINES+1:
            raise ValueError('Use a JSONL file with at most 5,000 lines.')
        for record in lines:
            if not record.strip():
                continue
            try:
                if len(record)>_LINE_LIMIT:
                    raise ValueError('Row is too large.')
                row=_canonical(json.loads(record.decode('utf-8-sig')))
                identity=sha256(_encoded(row)).hexdigest()
            except (ValueError,TypeError,RecursionError):
                malformed+=1
                continue
            if identity in ids:
                duplicate+=1
                continue
            ids.add(identity)
            rows.append(row)
        if not rows:
            raise ValueError('No valid caption-free prompt/completion or paired chat rows were found.')
        train,holdout=_split(rows,validation_percent,seed)
        ident=uuid.uuid4().hex
        staged=Path(tempfile.mkdtemp(prefix='.dataset-',dir=self.root))
        try:
            _write_rows(staged/'train.jsonl',train)
            if holdout:
                _write_rows(staged/'validation.jsonl',holdout)
            sizes={p.name:p.stat().st_size for p in staged.iterdir()}
            result={'schema':1,'id':ident,'name':name.strip(),'kind':'private-language-jsonl',
                    'training_rows':len(train),'validation_rows':len(holdout),'invalid_rows':malformed,
                    'duplicate_rows':duplicate,'seed':seed,'validation_percent':validation_percent,
                    'bytes':sum(sizes.values()),
                    'hashes':{p.name:sha256(p.read_bytes()).hexdigest() for p in staged.iterdir()}}
            _json_write(staged/'manifest.json',result)
            staged.rename(self.root/ident)
            return self.get(ident)
        finally:
            if staged.exists():
                shutil.rmtree(staged)

    def get(self,ident):
        folder=self._project(ident)
        saved=json.loads(_read(folder/'manifest.json',64*1024))
        if (not isinstance(saved,dict) or saved.get('id')!=ident or saved.get('schema')!=1
                or saved.get('kind')!='private-language-jsonl'):
            raise ValueError('Invalid managed language dataset.')
        keys=('id','name','kind','training_rows','validation_rows','invalid_rows','duplicate_rows',
              'seed','validation_percent','bytes')
        return {key:saved[key] for key in keys}

    def list(self):
        rows=[]
        for sub in self.root.iterdir():
            if _ID.fullmatch(sub.name):
                try:
                    rows.append(self.get(sub.name))
                except (OSError,ValueError,KeyError):
                    continue
        return sorted(rows,key=lambda x:x['name'].casefold())

    def snapshot(self,ident,target):
        folder=self._project(ident)
        summary=self.get(ident)
        hashes=json.loads(_read(folder/'manifest.json',64*1024))['hashes']
        dest=_directory(target)
        project={}
        for kind in ('train','validation'):
            if kind=='validation' and not summary['validation_rows']:
                continue
            file=kind+'.jsonl'
            source=folder/file
            data=_read(source,_DATA_LIMIT*2)
            digest=sha256(data).hexdigest()
            if digest!=hashes[file]:
                raise ValueError('A managed JSONL split changed. Reimport it to continue.')
            with (dest/file).open('xb') as out:
                out.write(data)
            project[file]=digest
        return project

    def export(self,ident,parent):
        self.get(ident)
        folder=_directory(parent)
        if folder.is_relative_to(self.root):
            raise ValueError('Choose an export outside the private language dataset store.')
        tmp=Path(tempfile.mkdtemp(prefix='.llm-export-',dir=folder))
        try:
            files=self.snapshot(ident,tmp)
            final=folder/('language-training-'+ident[:10]+'-'+uuid.uuid4().hex[:8])
            tmp.rename(final)
            return {'path':str(final),'format':'messages-jsonl','files':sorted(files)}
        finally:
            if tmp.exists():
                shutil.rmtree(tmp)

