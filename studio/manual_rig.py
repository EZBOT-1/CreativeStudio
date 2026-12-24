"""Locate Blender and open a copy of an asset for manual skeletal rigging."""
import shutil, subprocess,os
from pathlib import Path

def find_blender():
    local=Path(os.environ.get('CREATIVE_STUDIO_HOME',Path(__file__).resolve().parent.parent))/'Blender'
    for exe in [local/'blender.exe',*local.glob('*/blender.exe')]:
        if exe.is_file():return exe
    found=shutil.which('blender')
    if found: return Path(found)
    for base in (Path('C:/Program Files/Blender Foundation'),Path('D:/Program Files/Blender Foundation')):
        if base.is_dir():
            for directory in sorted(base.glob('Blender *'),reverse=True):
                exe=directory/'blender.exe'
                if exe.is_file(): return exe
    return None

def open_editor(source):
    exe=find_blender()
    if exe is None: raise RuntimeError('Install Blender to use manual rigging.')
    path=Path(source).resolve()
    if not path.is_file() or path.suffix.lower() not in {'.glb','.gltf','.obj','.stl','.fbx'}:
        raise ValueError('Choose a GLB, GLTF, OBJ, STL, or FBX model.')
    script=Path(__file__).parent/'blender_manual_rig.py'
    subprocess.Popen([str(exe),'--factory-startup','--disable-autoexec','--python',str(script),'--',str(path)])
    return 'Manual rig editor opened in Blender. Position bones in Edit Mode, then bind the mesh and export a new model.'
