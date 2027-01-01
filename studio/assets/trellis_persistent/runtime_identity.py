"""Exact private runtime and configuration pin checks, no GPU imports."""
from pathlib import Path
from protocol import safe,sha,read_json
PATHS={
 'runtime-marker':'PixelBackends/runtime-ready.json',
 'torch-selection':'Runtimes/pixel-comfy/torch-selection.json',
 'python-exe':'Runtimes/pixel-comfy/Scripts/python.exe',
 'pyvenv':'Runtimes/pixel-comfy/pyvenv.cfg',
 'base-python':'Runtimes/python/cpython-3.12.16-windows-x86_64-none/python.exe',
 'base-dll':'Runtimes/python/cpython-3.12.16-windows-x86_64-none/python312.dll',
}
def runtime_pins(home):
 home=safe(Path(home),folder=True)
 return {name:sha(safe(home/rel,home)) for name,rel in PATHS.items()}
def validate_identity(root,i):
 if sha(safe(root/'manifest.json',root))!=i['manifest_sha256']:
  raise ValueError('Staged research manifest differs')
 m=read_json(root/'manifest.json')
 expected={'protocol.py','retention.py','runtime_identity.py','persistent_worker.py','trellis_fixed_worker.py','core-pins.json','rng_state.py'}
 if set(m['files'])!=expected:raise ValueError('Exact staged research source set differs')
 for f,h in m['files'].items():
  if sha(safe(root/f,root))!=h:
   raise ValueError('Exact staged research code differs')
 if runtime_pins(i['home'])!=i['runtime_pins']:raise ValueError('Native runtime identity differs')
