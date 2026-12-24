"""Install a verified Qwen4-capable Ollama next to the previous runtime."""
from pathlib import Path
import os
import shutil
import socket
from tempfile import TemporaryDirectory

VERSION='0.40.25'
ARCHIVE_BYTES=1808745969
ARCHIVE_SHA256='200af8fb0c11526e1f35fff6302edd18908e571da77d30a228eeed49a73b0ec1'


def location(root):
    return Path(root)/'Runtimes'/('ollama-'+VERSION)


def executable(root):
    updated=location(root)
    if (updated/'creative-studio-ready').is_file() and (updated/'ollama.exe').is_file():
        return updated/'ollama.exe'
    previous=Path(root)/'Runtimes'/'ollama-0.40.21'
    if (previous/'creative-studio-ready').is_file() and (previous/'ollama.exe').is_file():
        return previous/'ollama.exe'
    return Path(root)/'Ollama/ollama.exe'


def install(setup):
    from job_control import managed_process
    from ollama_library import runtime_version

    if not setup.approved:
        raise PermissionError('Review the Ollama update before installing.')
    destination=location(setup.root)
    if executable(setup.root)==destination/'ollama.exe':
        return
    if destination.exists():
        raise RuntimeError('The Ollama update folder already exists without a valid setup record.')
    if shutil.disk_usage(setup.root).free<ARCHIVE_BYTES+4_000_000_000:
        raise RuntimeError('Free space on the Creative Studio drive before installing the Ollama update.')
    name='ollama-windows-amd64.zip'
    url=f'https://github.com/ollama/ollama/releases/download/v{VERSION}/{name}'
    archive=setup.download(url,'ollama-'+VERSION+'-windows-amd64.zip',ARCHIVE_SHA256)
    destination.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(prefix='ollama-update-',dir=destination.parent) as temporary:
        staging=Path(temporary)/'runtime'
        setup.unzip(archive,staging)
        test_home=Path(temporary)/'model-probe'
        test_home.mkdir()
        with socket.socket() as probe:
            probe.bind(('127.0.0.1',0))
            port=probe.getsockname()[1]
        env={**os.environ,'OLLAMA_MODELS':str(test_home),'OLLAMA_HOST':f'127.0.0.1:{port}','OLLAMA_NOPRUNE':'true'}
        with (Path(temporary)/'probe.log').open('wb') as log, managed_process(
                [staging/'ollama.exe','serve'],setup.event,cwd=staging,env=env,stdout=log) as process:
            for _ in range(40):
                setup.check()
                if runtime_version(f'http://127.0.0.1:{port}/api/')==VERSION:
                    break
                if process.poll() is not None:
                    raise RuntimeError('The Ollama update exited before its startup check.')
                setup.event.wait(.5)
            else:
                raise RuntimeError('The Ollama update did not pass its startup check.')
        (staging/'creative-studio-ready').write_text(VERSION,encoding='utf-8')
        staging.rename(destination)
