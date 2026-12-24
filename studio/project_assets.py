"""Private, metadata-only asset links for existing CreativeStudio projects."""
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
from time import time
from uuid import uuid4

from asset_handoff import describe


_ID = re.compile(r'[0-9a-f]{32}\Z')
MAX_ASSETS = 150
MAX_REVISIONS = 40


def _asset_record(app,address,ident):
    ref=describe(app,address,provenance=False)
    return {'id':ident,'asset':ref.asset,'name':ref.name,'kind':ref.kind,'format':ref.format,
            'size_bytes':ref.size_bytes,'modified_ns':str(ref.modified_ns)}


class ProjectAssets:
    def __init__(self,app,private):
        self.app=Path(app)
        self.db=Path(private)/'project-assets.sqlite3'

    def _open(self):
        db=sqlite3.connect(self.db,timeout=8)
        try:
            db.execute('CREATE TABLE IF NOT EXISTS versions (project TEXT NOT NULL,revision INTEGER NOT NULL,updated INTEGER NOT NULL,assets TEXT NOT NULL,PRIMARY KEY(project,revision))')
            db.commit()
        except Exception:
            db.close()
            raise
        return db

    def _project(self,project,known_ids):
        if not isinstance(project,str) or not _ID.fullmatch(project) or project not in known_ids:
            raise ValueError('Choose an existing CreativeStudio project.')
        return project

    def _status(self,link):
        try:
            current=_asset_record(self.app,link['asset'],link['id'])
        except (OSError,ValueError,KeyError):
            return 'missing'
        return 'available' if current==link else 'changed'

    def read(self,project,known_ids,revision=None):
        project=self._project(project,known_ids)
        if revision is not None and (type(revision) is not int or revision<1):
            raise ValueError('Choose a saved project asset revision.')
        with closing(self._open()) as db:
            history=[{'revision':v,'updated_at':t} for v,t in db.execute(
                'SELECT revision,updated FROM versions WHERE project=? ORDER BY revision DESC',(project,))]
            row=db.execute('SELECT revision,assets FROM versions WHERE project=? AND revision=COALESCE(?,(SELECT MAX(revision) FROM versions WHERE project=?))',(project,revision,project)).fetchone()
        if revision is not None and row is None:
            raise ValueError('That project asset revision is unavailable.')
        version,raw=row or (0,'[]')
        items=[{**item,'status':self._status(item)} for item in json.loads(raw)]
        return {'schema':1,'project_id':project,'revision':version,
                'current_revision':history[0]['revision'] if history else 0,'history':history,'assets':items}

    def change(self,project,known_ids,revision,action,value):
        project=self._project(project,known_ids)
        if type(revision) is not int or revision<0 or action not in ('link','unlink','refresh'):
            raise ValueError('Invalid project asset edit.')
        if not isinstance(value,str) or not value or len(value)>1024:
            raise ValueError('Choose a generated output or reference.')
        with closing(self._open()) as db:
            with db:
                db.execute('BEGIN IMMEDIATE')
                row=db.execute('SELECT revision,assets FROM versions WHERE project=? ORDER BY revision DESC LIMIT 1',(project,)).fetchone()
                current,raw=row or (0,'[]')
                if current!=revision:
                    raise ValueError('This project changed. Reopen the current asset revision.')
                items=json.loads(raw)
                if action=='link':
                    new=_asset_record(self.app,value,uuid4().hex)
                    if any(link['asset'].casefold()==new['asset'].casefold() for link in items):
                        raise ValueError('That output is already linked to this project.')
                    if len(items)>=MAX_ASSETS:
                        raise ValueError('This project has reached its 150-asset link limit.')
                    items.append(new)
                else:
                    index=next((i for i,link in enumerate(items) if link['id']==value),None)
                    if index is None:
                        raise ValueError('That project reference does not exist.')
                    if action=='unlink':
                        del items[index]
                    else:
                        old=items[index]
                        new=_asset_record(self.app,old['asset'],old['id'])
                        if old==new:
                            raise ValueError('This output has not changed.')
                        items[index]=new
                current+=1
                db.execute('INSERT INTO versions VALUES(?,?,?,?)',(project,current,int(time()),json.dumps(items,ensure_ascii=False)))
                db.execute('DELETE FROM versions WHERE project=? AND revision<=?',(project,current-MAX_REVISIONS))
        return self.read(project,known_ids,current)

    def metadata(self,project,known_ids,revision=None):
        """Allowlist-only export; no asset name, path, prompt, sidecar, or project title."""
        state=self.read(project,known_ids,revision)
        return {'schema':1,'kind':'CreativeStudio project asset references',
                'revision':state['revision'],
                'assets':[{field:item[field] for field in ('id','kind','format','size_bytes','status')} for item in state['assets']],
                'note':'Metadata only; media files and locator paths are not included. Relink media manually on another computer.'}

