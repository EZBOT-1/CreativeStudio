"""Isolate child Python interpreters from the user's ambient Python packages."""
import os
from pathlib import Path
import re

def isolated_python_environment(env=None):
    result = dict(os.environ if env is None else env)
    for key in list(result):
        upper = key.upper()
        if upper in {'PYTHONPATH','PYTHONHOME','PYTHONUSERBASE','VIRTUAL_ENV','__PYVENV_LAUNCHER__',
                     'PYTHONSTARTUP','PYTHONNOUSERSITE','PYTHONSAFEPATH'}:
            result.pop(key)
    result['PYTHONNOUSERSITE'] = '1'
    return result

def worker_environment(args, env):
    # Do not alter Blender, Git, FFmpeg, or other subprocesses that may have
    # non-Python environment requirements. App workers invoke exact Python paths.
    program = Path(str(args[0])).name.lower() if args else ''
    if re.fullmatch(r'python(?:w|\d+(?:\.\d+)?)?(?:\.exe)?', program):
        return isolated_python_environment(env)
    return env

