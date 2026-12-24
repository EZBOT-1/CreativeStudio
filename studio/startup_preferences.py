"""Opt-in startup integration, using the same secured phone entry points as manual start."""
from pathlib import Path
import os
import subprocess
import sys

RUN_PATH=r'Software\Microsoft\Windows\CurrentVersion\Run'
RUN_NAME='CreativeStudio.Desktop'


def should_start_hidden(values,argv,platform):
    return platform=='nt' and values.get('startup_to_tray') is True and '--setup-required-components' not in argv


def auto_start_connections(api,app,shutdown):
    """Try each approved mode at most once. The existing phone server is exclusive.

    Internet takes priority. A local fallback is allowed only if no relay worker
    was started (e.g. missing setup) and the distinct LAN opt-in is enabled.
    Async authentication failure/stop never triggers an unattended fallback.
    """
    from app_settings import load
    # The same lock serializes manual actions, saved preferences and shutdown.
    with api.phone_access_lock:
        if shutdown.is_set():return ''
        settings=load(app)
        local=settings.get('auto_start_local_phone') is True
        internet=settings.get('auto_start_internet_phone') is True
        if not local and not internet:return ''
        prefix=''
        if internet:
            try:
                current=api.phone_relay('status')
                if current.get('running') or current.get('status')=='preparing':
                    return 'Internet auto-start: link already started; Wi-Fi is not started separately.'
                if current.get('configured'):
                    result=api.phone_relay('start',{'approved':True})
                    if result.get('running') or result.get('status')=='preparing':
                        return 'Internet auto-start: verification requested; check the internet link status.'
                    prefix='Internet auto-start could not begin. '
                else:
                    prefix='Internet auto-start requires saved private link setup. '
            except Exception:
                # Never expose passwords, private paths, URLs or underlying errors in startup reports.
                prefix='Internet auto-start could not begin. '
        if local and not shutdown.is_set():
            try:
                current=api.phone_access('status')
                if current.get('mode')=='relay-https' and (current.get('running') or current.get('status')=='preparing'):
                    return 'The internet link is active; a separate Wi-Fi session will not start.'
                if current.get('running'):
                    return prefix+'Wi-Fi connection already running.'
                result=api.phone_access('start')
                if result.get('running'):
                    return prefix+'Wi-Fi auto-start: pairing session started.'
            except Exception:
                pass
            return prefix+'Wi-Fi auto-start could not begin. Check the private network and start manually.'
        return prefix.strip()


def _command(executable):
    return subprocess.list2cmdline([str(Path(executable).resolve()),'--windows-startup'])


def login_startup(action='status',enabled=None,*,registry=None,executable=None):
    """Manage only this account's single dedicated Run value, never other apps.

    No startup write occurs on launch or status reads. Production supports the
    packaged executable only. The injected arguments are internal test seams.
    """
    if action not in ('status','set') or (action=='set' and type(enabled) is not bool):
        raise ValueError('Choose whether to launch Creative Studio on Windows sign-in.')
    if registry is None:
        if os.name!='nt' or not getattr(sys,'frozen',False):
            return {'available':False,'enabled':False,'message':'Windows sign-in launch is available in the installed desktop app.'}
        import winreg as registry
    target=Path(executable or sys.executable).resolve()
    if target.name.casefold()!='creativestudio.exe' or not target.is_file():
        return {'available':False,'enabled':False,'message':'The installed Creative Studio executable is unavailable.'}
    command=_command(target)
    def read():
        try:
            with registry.OpenKey(registry.HKEY_CURRENT_USER,RUN_PATH,0,registry.KEY_QUERY_VALUE) as key:
                value,kind=registry.QueryValueEx(key,RUN_NAME)
                return value,kind
        except FileNotFoundError:return None,None
    try:
        value,kind=read()
        owned=value==command and kind==registry.REG_SZ
        if value is not None and not owned:
            return {'available':False,'enabled':False,'message':'A different startup entry already exists. Review it in Windows Startup Apps before changing this option.'}
        if action=='set' and enabled!=owned:
            if enabled:
                with registry.CreateKeyEx(registry.HKEY_CURRENT_USER,RUN_PATH,0,registry.KEY_SET_VALUE) as key:
                    registry.SetValueEx(key,RUN_NAME,0,registry.REG_SZ,command)
            else:
                with registry.OpenKey(registry.HKEY_CURRENT_USER,RUN_PATH,0,registry.KEY_SET_VALUE) as key:
                    registry.DeleteValue(key,RUN_NAME)
            value,kind=read()
            owned=value==command and kind==registry.REG_SZ
            if owned!=enabled:
                return {'available':False,'enabled':owned,'message':'Windows did not verify the requested startup change.'}
        return {'available':True,'enabled':owned,'message':'Windows sign-in launch is registered.' if owned else 'Windows sign-in launch is off.'}
    except OSError:
        return {'available':False,'enabled':False,'message':'Windows startup registration could not be accessed for this account.'}

