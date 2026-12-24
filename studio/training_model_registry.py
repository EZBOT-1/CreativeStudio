"""Training Models catalog records, scoped to completed managed LoRA artifacts."""
from hashlib import sha256
from pathlib import Path
from tempfile import mkstemp
from datetime import datetime, timezone
import hmac
import os
import re

from training_datasets import _directory, _entry, _json_write
from training_diffusers_lora import _valid_safetensors, _hash_file, _json, _ID, _OUTPUT

_HASH = re.compile(r'[0-9a-f]{64}\Z')
_MAX_ARTIFACT = 512 * 1024**2
_FAMILY = 'Stable Diffusion 1.x'
_FORMAT = 'Diffusers UNet LoRA (safetensors)'
_STATUS = 'Trained artifact / inference compatibility unverified'


class TrainingRegistry:
    def __init__(self, home):
        self.home = _directory(home)

    def _folder(self, create=False):
        root = self.home/'models'
        if create:
            root.mkdir(exist_ok=True)
        return _directory(root)

    def _artifact(self, run_id):
        if not isinstance(run_id,str) or not _ID.fullmatch(run_id):
            raise ValueError('Invalid managed Training Model ID.')
        project = _directory(self.home/'runs'/run_id)
        return _directory(project/'output')/_OUTPUT

    def register(self, result):
        if not isinstance(result,dict) or result.get('status')!='finished':
            raise ValueError('Only successfully completed training runs can be registered.')
        ident=result.get('id')
        expected=self._artifact(ident)
        recorded=result.get('result')
        if not isinstance(recorded,str) or Path(recorded)!=expected:
            raise ValueError('Run result does not point to its managed LoRA artifact.')
        base_sha=result.get('base_sha256')
        if not isinstance(base_sha,str) or not _HASH.fullmatch(base_sha):
            raise ValueError('A valid base-model content fingerprint is required.')
        _valid_safetensors(expected)
        artifact_hash=_hash_file(expected,_MAX_ARTIFACT)
        s=_entry(expected)
        settings=result.get('settings',{})
        if not isinstance(settings,dict):
            raise ValueError('Training settings provenance is missing.')
        provenance={k:settings[k] for k in ('steps','resolution','lora_rank','seed','device','precision') if k in settings}
        trained=result.get('trained_files',{})
        package_info=result.get('packages',{})
        packages=package_info if isinstance(package_info,dict) else {}
        diffusers=packages.get('diffusers',[])
        if not isinstance(trained,dict) or not isinstance(diffusers,list) or diffusers != ['0.43.0']:
            raise ValueError('Training run provenance did not identify pinned Diffusers 0.43.0.')
        record={
            'schema':1, 'id':ident, 'name':'Stable Diffusion LoRA '+ident[:8], 'category':'Training Models',
            'family':_FAMILY, 'base_sha256':base_sha,'format':_FORMAT,'status':_STATUS,
            'sha256':artifact_hash,'bytes':s.st_size,'artifact_mtime_ns':s.st_mtime_ns,
            'registered_at':datetime.now(timezone.utc).isoformat(timespec='seconds'),
            'inference_ready':False,'provenance':{'runtime':'Diffusers 0.43.0',
                'training_image_count':sum(name.endswith('.png') for name in trained),**provenance},
        }
        _json_write(self._folder(create=True)/(ident+'.json'),record)
        return self.get(ident)

    def get(self, ident, recheck_hash=False):
        path=self._artifact(ident)
        metadata=_json(self._folder()/(ident+'.json'))
        if (metadata.get('id')!=ident or metadata.get('schema')!=1 or metadata.get('status')!=_STATUS
                or metadata.get('inference_ready') is not False):
            raise ValueError('Invalid managed training registry record.')
        # Whitelist returned keys. No captions, dataset IDs, user-supplied paths or prompts.
        row={key:metadata[key] for key in ('id','name','category','family','base_sha256','format','status',
                                         'sha256','bytes','registered_at','inference_ready','provenance')}
        if not isinstance(row['sha256'],str) or not _HASH.fullmatch(row['sha256']):
            raise ValueError('Invalid artifact checksum.')
        state=_entry(path)
        if state.st_size!=row['bytes'] or state.st_mtime_ns!=metadata.get('artifact_mtime_ns'):
            raise ValueError('This model artifact changed after registration.')
        if recheck_hash and not hmac.compare_digest(_hash_file(path,_MAX_ARTIFACT),row['sha256']):
            raise ValueError('This model artifact no longer matches its verified checksum.')
        offered=row.get('provenance',{})
        row['provenance']={key:value for key,value in offered.items()
                           if key in {'runtime','training_image_count','steps','resolution','lora_rank','seed','device','precision'}
                           and type(value) in (str,int,float,bool)} if isinstance(offered,dict) else {}
        row['path']=str(path)
        return row

    def list(self):
        if not (self.home/'models').exists():
            return []
        records=[]
        for path in self._folder().glob('*.json'):
            try:
                records.append(self.get(path.stem))
            except (KeyError,OSError,ValueError):
                continue
        return sorted(records,key=lambda row:row['registered_at'],reverse=True)

    def export(self, ident, chosen):
        row=self.get(ident)
        source=Path(row['path'])
        parent=_directory(chosen)
        if parent==self.home or parent.is_relative_to(self.home):
            raise ValueError('Pick an export folder outside the private model registry.')
        name='CreativeStudio-SD1-LoRA-'+ident[:12]+'.safetensors'
        target=parent/name
        fd,temp_path=mkstemp(prefix='.training-export-',dir=parent)
        temp=Path(temp_path)
        digest=sha256()
        try:
            with os.fdopen(fd,'wb') as out:
                before=_entry(source)
                with source.open('rb') as stream:
                    if not os.path.samestat(before,os.fstat(stream.fileno())):
                        raise ValueError('The model artifact changed while exporting.')
                    total=0
                    for chunk in iter(lambda:stream.read(1024*1024),b''):
                        total+=len(chunk)
                        if total>_MAX_ARTIFACT:
                            raise ValueError('Model artifact exceeds the supported size limit.')
                        digest.update(chunk)
                        out.write(chunk)
                out.flush()
                os.fsync(out.fileno())
            if total!=row['bytes'] or not hmac.compare_digest(digest.hexdigest(),row['sha256']):
                raise ValueError('Export refused: saved model checksum does not match.')
            # Hardlink creation is atomic and refuses replacement. Link is then
            # removed from the temp filename; export receives an independent copy.
            if os.name=='nt':
                os.rename(temp,target)  # Windows rename refuses an existing target.
            else:
                os.link(temp,target)
            return {'path':str(target),'bytes':row['bytes'],'sha256':row['sha256']}
        finally:
            temp.unlink(missing_ok=True)


class TrainingModelsApi:
    """Read-only inventory + explicitly selected native locate/export."""

    def training_model_list(self):
        return TrainingRegistry(self._training_run_home()).list()

    def training_model_locate(self, run_id):
        row=TrainingRegistry(self._training_run_home()).get(run_id,recheck_hash=True)
        if os.name!='nt':
            raise ValueError('Open the displayed local project folder manually.')
        os.startfile(str(Path(row['path']).parent))
        return 'Opened the folder containing the verified LoRA artifact.'

    def training_model_export(self, run_id):
        reg=TrainingRegistry(self._training_run_home())
        reg.get(run_id)
        from training_studio_api import _choose_folder
        chosen=_choose_folder()
        return reg.export(run_id,chosen) if chosen is not None else None

