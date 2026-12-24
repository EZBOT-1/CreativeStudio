"""Reviewable, isolated upstream-backend setup; never implies inference passed."""
from pathlib import Path
import json,shutil

def recipes(app):
    try:return json.loads((Path(app)/'assets/backend-recipes.json').read_text(encoding='utf-8'))
    except (OSError,ValueError):return {}

def recipe(app,entry):return recipes(app).get(entry['name'])

def plan(app,root,entry,device):
    r=recipe(app,entry)
    if not r:raise ValueError('No verified upstream backend setup recipe is available for this entry.')
    if r.get('compatibility_error'):raise ValueError(r['compatibility_error'])
    directory=Path(root)/'ModelBackends'/entry['id'];python=directory/'.venv/Scripts/python.exe'
    from auto_device import select
    version=next((v.split('==')[1] for v in r.get('torch_packages',[]) if v.startswith('torch==')),'2.11.0')
    choice=select(version=version,device=device)
    if not choice['compatible']:raise ValueError(choice['reason'])
    return {**r,'adapter':'upstream','device':choice['device'],'python':str(python),'isolated_environment':str(python.parent.parent),'source_directory':str(directory/'source'),
        'torch_packages':choice['packages'] if r.get('needs_torch') else [],'torch_index':choice['index'],'device_selection':choice,'requires_code_approval':True,
        'approval_note':'Installs the listed upstream backend and its dependencies in an isolated environment. Native backend preparation is separate from an in-app inference adapter. No other model is installed.'}

def install(setup,entry,p):
    if p.get('compatibility_error'):raise ValueError(p['compatibility_error'])
    from backend_registry import connect
    backend=Path(p['isolated_environment']).parent;created=not backend.exists()
    connect(setup.app,backend,created=created)
    device=p['device'];modules=p.get('imports',[])
    total=2+len(p.get('requirements',[]))+bool(p.get('repository'))+bool(p.get('install_project'))+bool(p.get('packages'))
    total+=2*bool(p.get('torch_packages'))+bool(modules)+bool(device=='cuda' and p.get('needs_torch'))
    setup.plan_steps(total);setup.step('Preparing isolated Python…')
    py=setup.python(Path(p['isolated_environment']));directory=Path(p['source_directory']);setup.complete_step()
    marker=Path(p['isolated_environment']).parent/'backend-ready.json'
    if marker.is_file():marker.unlink()
    if p.get('torch_packages'):setup.torch(py,selection=p['device_selection'])
    if p.get('repository'):
        setup.step('Preparing the pinned backend source…')
        git=shutil.which('git')
        if not git:
            archive=setup.release_asset('git-for-windows/git',lambda n:n.startswith('MinGit-') and n.endswith('-64-bit.zip') and 'busybox' not in n)
            destination=setup.root/'Runtimes/git';setup.unzip(archive,destination);git=str(destination/'cmd/git.exe')
        setup.env['GIT_TERMINAL_PROMPT']='0';directory.mkdir(parents=True,exist_ok=True)
        if not (directory/'.git').is_dir():
            setup.command([git,'init',directory]);setup.command([git,'-C',directory,'remote','add','origin','https://github.com/'+p['repository']+'.git'])
        setup.message('Preparing pinned native backend source…');setup.command([git,'-C',directory,'fetch','--depth','1','origin',p['revision']]);setup.command([git,'-C',directory,'checkout','--detach',p['revision']])
        if p.get('submodules_required'):setup.command([git,'-C',directory,'submodule','update','--init','--recursive','--depth','1'])
        setup.complete_step()
        install_command=[setup.uv(),'pip','install','--python',py];constraints=py.parent.parent/'torch-constraints.txt'
        if constraints.is_file():install_command+=['--constraint',constraints]
        for requirements in p.get('requirements',[]):
            path=(directory/requirements).resolve()
            if not path.is_relative_to(directory.resolve()) or not path.is_file():raise RuntimeError('Missing reviewed backend requirements: '+requirements)
            setup.step('Installing '+requirements+' dependencies…');setup.command([*install_command,'-r',path],cwd=directory);setup.complete_step()
        if p.get('install_project'):
            setup.step('Installing the backend package…');setup.command([*install_command,str(directory)],cwd=directory);setup.complete_step()
        if not p.get('requirements') and not p.get('install_project') and not p.get('packages'):raise RuntimeError('Upstream publishes no automatic package recipe. Source is prepared; dependency setup needs integration and was not marked complete.')
    if p.get('packages'):
        setup.step('Installing backend packages…');setup.pip(py,*p['packages']);setup.complete_step()
    setup.step('Checking installed backend dependencies…');setup.command([setup.uv(),'pip','check','--python',py]);setup.complete_step()
    if modules:
        setup.step('Checking backend imports…');setup.command([py,'-c','import importlib; [importlib.import_module(m) for m in '+repr(modules)+']']);setup.complete_step()
    if device=='cuda' and p.get('needs_torch'):
        setup.step('Validating CUDA…');setup.command([py,'-c','import torch; assert torch.cuda.is_available(), "Backend dependencies selected a CPU-only or incompatible Torch build. CUDA validation failed."; print(torch.cuda.get_device_name(0))']);setup.complete_step()
    record={'backend':p,'dependency_check':'passed','module_imports':modules,'inference_test':'not run','in_app_inference':'requires task adapter'}
    marker=Path(p['isolated_environment']).parent/'backend-ready.json';marker.write_text(json.dumps(record,indent=2),encoding='utf-8')
    return record
