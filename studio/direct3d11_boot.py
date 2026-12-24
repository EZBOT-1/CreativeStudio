"""Fixed bundled launcher for the reviewed staged ComfyUI 0.49 source overlay."""
import os,runpy,sys
from pathlib import Path
core,overlay=map(Path,sys.argv[1:3])
old=os.path.normcase(str(Path(sys.executable).resolve().parent.parent/'ComfyUI'))
sys.argv=[str(core/'main.py'),*sys.argv[3:]]
sys.path=[str(core),str(overlay)]+[p for p in sys.path if os.path.normcase(p)!=old]
os.chdir(core)
runpy.run_path(sys.argv[0],run_name='__main__')
