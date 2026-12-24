"""An automatically refreshed, non-destructive File Explorer index."""
from pathlib import Path
import json
import os
import re
import subprocess

from model_storage import FOLDERS, managed_folder, state, is_link

OWNER='Creative Studio automatic file index'
POWERSHELL=r"""
[Console]::InputEncoding = [System.Text.UTF8Encoding]::new($false)
$items=ConvertFrom-Json ([Console]::In.ReadToEnd())
$ws=New-Object -ComObject WScript.Shell
$count=0
foreach($item in $items){
 $existing=Get-Item -LiteralPath $item.link -ErrorAction SilentlyContinue
 if($existing -and ($existing.PSIsContainer -or ($existing.Attributes -band [IO.FileAttributes]::ReparsePoint))){continue}
 $link=$ws.CreateShortcut($item.link)
 if($existing -and $link.Description -ne 'Creative Studio automatic file index'){continue}
 if($existing -and $link.TargetPath -eq $item.target -and $link.WorkingDirectory -eq $item.target){$count++;continue}
 $link.TargetPath=$item.target
 $link.WorkingDirectory=$item.target
 $link.Description='Creative Studio automatic file index'
 $link.Save()
 $count++
}
[Console]::WriteLine($count)
"""


def organize(app):
    app=Path(app).resolve()
    root=app.parent
    index=app/'Organized Files'
    if is_link(index):
        raise ValueError('The Organized Files folder is redirected. It was left untouched.')
    index.mkdir(exist_ok=True)
    links=[]
    def add(group,label,location):
        location=Path(location)
        if not location.is_dir():return
        parent=index/group
        if is_link(parent):
            return
        parent.mkdir(exist_ok=True)
        safe=re.sub(r'[<>:"/\\|?*\x00-\x1f]', ' - ', label).strip().rstrip('.')[:105]
        if not safe:return
        link=parent/(safe+'.lnk')
        links.append(dict(link=str(link),target=str(location.resolve())))
    def children(group,root,exclude=()):
        if not root.is_dir():return
        for child in sorted(root.iterdir(),key=lambda folder:folder.name.casefold()):
            if not child.name.startswith('.') and child.name not in exclude:
                add(group,child.name,child)

    values=state(app)
    library=Path(values.get('active') or root/'Models')
    add('01 Models','All model storage',library)
    candidates={str(library.resolve())}
    for folder,label in FOLDERS.items():
        target=managed_folder(app,folder)
        physical=str(target.resolve())
        if physical not in candidates and target.is_dir():
            add('01 Models',label,target);candidates.add(physical)
    if library.is_dir():
        for path in sorted(library.iterdir(),key=lambda p:p.name.casefold()):
            if path.is_dir() and str(path.resolve()) not in candidates and not path.name.startswith('.'):
                add('01 Models',path.name,path);candidates.add(str(path.resolve()))
    comfy=managed_folder(app,'ComfyUI_windows_portable/ComfyUI/models')
    children('02 ComfyUI Model Types',comfy)
    generated=app/'generated'
    add('03 Outputs','All generated files',generated)
    children('03 Outputs',generated,{'cache','temp','inputs','references'})
    add('04 Workflows','Imported workflows',root/'ComfyUI_windows_portable/ComfyUI/user/default/workflows/CreativeStudio/Imports')
    add('04 Workflows','ComfyUI user workflows',root/'ComfyUI_windows_portable/ComfyUI/user/default/workflows')
    add('04 Workflows','Creative Studio workflow overrides',app/'workflow-overrides')
    add('04 Workflows','Built-in workflow templates',app/'assets/workflows')
    add('04 Workflows','PixelArtistry workflow templates',app/'assets/pixel-workflows')
    add('05 Backends and Downloads','ComfyUI engine',root/'ComfyUI_windows_portable/ComfyUI')
    add('05 Backends and Downloads','Ollama engine',root/'Ollama')
    add('05 Backends and Downloads','Managed runtimes',root/'Runtimes')
    add('05 Backends and Downloads','Download and installer cache',root/'installer-cache')
    add('05 Backends and Downloads','Native model backends',root/'ModelBackends')
    add('06 Diagnostics and Work Files','App and backend logs',app/'logs')
    add('06 Diagnostics and Work Files','Working inputs',generated/'inputs')
    add('06 Diagnostics and Work Files','Reference files',generated/'references')
    add('06 Diagnostics and Work Files','Output cache',generated/'cache')
    add('06 Diagnostics and Work Files','Approved install records',app/'approved-installs')

    guide=index/'About these folders.txt'
    if not guide.exists():
        try:
            with guide.open('x',encoding='utf-8') as file:
                file.write('These Windows shortcuts are refreshed when Creative Studio starts or runs an app health check.\n'
                           'Model files, workflows, installations, and output folders stay in their original locations.\n'
                           'Opening a shortcut opens its real folder. Nothing is moved, copied, or deleted by this index.\n')
        except FileExistsError:
            pass
    if not links:return 0
    if os.name != 'nt':return 0
    out=subprocess.run(['powershell.exe','-NoLogo','-NoProfile','-NonInteractive','-Command',POWERSHELL],
                        input=json.dumps(links,ensure_ascii=True).encode('utf-8'),capture_output=True,
                        creationflags=subprocess.CREATE_NO_WINDOW,timeout=30,check=True)
    return int(out.stdout.decode().strip().splitlines()[-1])
