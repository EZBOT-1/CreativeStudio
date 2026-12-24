from pathlib import Path
import os

def downloads():
    # Respect a Downloads folder redirected to another drive by Windows.
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders') as key:
            folder=Path(os.path.expandvars(winreg.QueryValueEx(key,'{374DE290-123F-4565-9164-39C4925E467B}')[0]))
            if folder.is_dir():return folder
    except (OSError,ImportError):pass
    return Path.home()/'Downloads'
