"""Windows shell identity shared by the app and its Start menu shortcut."""
import ctypes
import uuid

APP_ID = 'CreativeStudio.Desktop'
_instance_handle=None
_tray_instances={}


def is_administrator():
    import os
    return os.name=='nt' and bool(ctypes.windll.shell32.IsUserAnAdmin())


def enable_edit_menu(core):
    """Apply WebView2's editing menu on the next document navigation."""
    if core is not None and not core.Settings.AreDefaultContextMenusEnabled:
        core.Settings.AreDefaultContextMenusEnabled = True
        core.Reload()



_material_defaults={}


def _windows_transparency_allowed():
    """Read Windows accessibility/transparency preferences; never change them."""
    import sys
    try:
        from System.Windows.Forms import SystemInformation
        if sys.getwindowsversion().build<22621 or SystemInformation.HighContrast:return False
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                           r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize') as key:
            return bool(winreg.QueryValueEx(key,'EnableTransparency')[0])
    except (OSError,AttributeError,ImportError):
        return False


def apply_opaque_caption(form, preferences):
    """Set native Windows caption colors only; leave the client backdrop intact."""
    try:
        from System.Windows.Forms import SystemInformation
        if form is None or form.IsDisposed:
            return False
        theme=preferences.get('theme','dark')
        light=theme=='light'
        if theme=='system':
            try:
                import winreg
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                   r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize') as key:
                    light=bool(winreg.QueryValueEx(key,'AppsUseLightTheme')[0])
            except OSError:
                pass
        high_contrast=SystemInformation.HighContrast
        # COLORREF is BGR; opaque caption is separate from Glass inside the app.
        palette=(0xFAF6F4,0x35261C) if light else (0x231A15,0xFAF2ED)
        if high_contrast:palette=(0xFFFFFFFF,0xFFFFFFFF)
        hwnd=ctypes.c_void_p(form.Handle.ToInt64())
        dwm=ctypes.windll.dwmapi
        dark=ctypes.c_int(int(not light and not high_contrast))
        dwm.DwmSetWindowAttribute(hwnd,20,ctypes.byref(dark),ctypes.sizeof(dark))
        ok=True
        for attribute,color in zip((35,36),palette): # DWMWA_CAPTION_COLOR / DWMWA_TEXT_COLOR
            value=ctypes.c_uint(color)
            ok=dwm.DwmSetWindowAttribute(hwnd,attribute,ctypes.byref(value),ctypes.sizeof(value))==0 and ok
        return ok
    except (OSError,AttributeError,TypeError,ImportError):
        return False


def apply_window_material(form,preferences,background_mode="default"):
    """Acrylic backdrop with transparent WebView paint; never fade the text/window."""
    from System.Drawing import Color
    if form is None or form.IsDisposed:return False
    apply_opaque_caption(form,preferences)
    webview=getattr(form,'webview',None)
    if webview is None or not hasattr(webview,'DefaultBackgroundColor'):return False
    if form not in _material_defaults:
        _material_defaults[form]=(form.BackColor,webview.DefaultBackgroundColor)
        form.FormClosed+=lambda *_:_material_defaults.pop(form,None)
    original_form,original_webview=_material_defaults[form]
    hwnd=ctypes.c_void_p(form.Handle.ToInt64())
    class Margins(ctypes.Structure):
        _fields_=[('left',ctypes.c_int),('right',ctypes.c_int),('top',ctypes.c_int),('bottom',ctypes.c_int)]
    def attr(kind):
        value=ctypes.c_int(kind)
        return ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd,38,ctypes.byref(value),ctypes.sizeof(value))==0
    def frame(inset):
        margins=Margins(inset,inset,inset,inset)
        return ctypes.windll.dwmapi.DwmExtendFrameIntoClientArea(hwnd,ctypes.byref(margins))==0
    def restore():
        try:attr(1);frame(1) # retain pywebview's existing one-pixel shadow margins
        except (OSError,AttributeError):pass
        try:
            form.BackColor=original_form
            webview.DefaultBackgroundColor=original_webview
        except Exception:pass
    if background_mode=='default' or preferences.get('style','glass')!='glass' or preferences.get('opacity',82)>=100 or not _windows_transparency_allowed():
        restore();return False
    try:
        composition=ctypes.c_int()
        if ctypes.windll.dwmapi.DwmIsCompositionEnabled(ctypes.byref(composition))!=0 or not composition.value:
            restore();return False
        if not attr(3) or not frame(-1): # DWMSBT_TRANSIENTWINDOW = Desktop Acrylic
            restore();return False
        actual=ctypes.c_int()
        if ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd,38,ctypes.byref(actual),ctypes.sizeof(actual))!=0 or actual.value!=3:
            restore();return False
        # DWM renders the full-client material; the black backing brush preserves
        # the extended frame and WebView2's transparent background reveals it.
        form.BackColor=Color.Black
        webview.DefaultBackgroundColor=Color.Transparent
        if int(webview.DefaultBackgroundColor.A)!=0:
            restore();return False
        return True
    except Exception:
        restore();return False


def native_window_material(form,preferences,background_mode="default"):
    """Marshal calls from the bridge to the native WinForms UI thread."""
    if form is None:return False
    try:
        from System import Action
        value=[False]
        def apply():value[0]=apply_window_material(form,preferences,background_mode)
        if form.InvokeRequired:form.Invoke(Action(apply))
        else:apply()
        return value[0]
    except Exception:return False


_brand_current={}


def apply_window_brand(form,app,preferences):
    """Update the actual window and notification icon; own generated ICO handles."""
    from brand_icons import selected,ico_bytes
    from System import Array,Byte
    from System.Drawing import Icon
    from System.IO import MemoryStream
    if form is None or form.IsDisposed:return {'window_icon':False,'notification_icon':False}
    key=selected(preferences)
    tray=_tray_instances.get(form)
    previous=_brand_current.get(form)
    if previous is not None and previous[0]==key and previous[2] is tray:
        return {'window_icon':True,'notification_icon':tray is not None}
    data=ico_bytes(app,preferences)
    old_window=form.Icon
    old_tray=tray.Icon if tray is not None else None
    stream=MemoryStream(Array[Byte](data))
    fresh=None
    try:
        source=Icon(stream)
        try:fresh=source.Clone()
        finally:source.Dispose()
        form.Icon=fresh
        if tray is not None:
            tray.Icon=fresh
            if tray.Visible and not _native_tray_registered(tray):
                raise RuntimeError('Windows did not update its registered notification icon.')
        if previous is None:
            def release(*_):
                row=_brand_current.pop(form,None)
                if row is not None:row[1].Dispose()
            form.FormClosed+=release
        _brand_current[form]=(key,fresh,tray)
        if previous is not None:previous[1].Dispose()
        return {'window_icon':True,'notification_icon':tray is not None}
    except Exception:
        try:
            form.Icon=old_window
            if tray is not None:tray.Icon=old_tray
        except Exception:pass
        if fresh is not None:fresh.Dispose()
        return {'window_icon':False,'notification_icon':False}
    finally:stream.Dispose()


def native_window_brand(form,app,preferences):
    if form is None:return {'window_icon':False,'notification_icon':False}
    try:
        from System import Action
        result={}
        def apply():result.update(apply_window_brand(form,app,preferences))
        if form.InvokeRequired:form.Invoke(Action(apply))
        else:apply()
        return result
    except Exception:return {'window_icon':False,'notification_icon':False}


def _close_palette(app):
    from app_settings import appearance
    value=appearance(app)
    theme=value.get('theme','dark')
    light=theme=='light'
    if theme=='system':
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                               r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize') as key:
                light=bool(winreg.QueryValueEx(key,'AppsUseLightTheme')[0])
        except OSError:pass
    base=({'background':'#F4F6FA','text':'#1C2635','muted':'#536174','line':'#CAD2DF','button':'#FFFFFF',
           'hover':'#E9EDF6','accent':'#6653CC','primary_text':'#FFFFFF'} if light else
          {'background':'#151A23','text':'#EDF2FA','muted':'#AFBCD0','line':'#344053','button':'#202938',
           'hover':'#29354A','accent':'#A393FC','primary_text':'#182033'})
    if theme=='custom':
        for label,key in [('background','custom--panel'),('text','custom--text'),('muted','custom--muted'),
                          ('line','custom--line'),('button','custom--raised')]:
            base[label]=value.get(key,base[label])
    return base,light


def _choose_close_behavior(owner):
    """Present the compact, theme-aware Windows close prompt on the UI thread."""
    from pathlib import Path
    import sys
    from System.Drawing import Point, Size, ColorTranslator, Font, FontStyle
    from System.Windows.Forms import (AutoScaleMode, Button, DialogResult, FlatStyle, Form,
                                      FormBorderStyle, FormStartPosition, Label, Panel)
    app=(Path(sys.executable).resolve().parent if getattr(sys,'frozen',False)
         else Path(__file__).resolve().parent)
    palette,light=_close_palette(app)
    def col(name):return ColorTranslator.FromHtml(palette[name])
    dialog=Form()
    dialog.Text='Close Creative Studio'
    dialog.AutoScaleMode=AutoScaleMode.Font
    dialog.Font=Font('Segoe UI',9.5)
    dialog.ClientSize=Size(586,195)
    dialog.FormBorderStyle=FormBorderStyle.FixedDialog
    dialog.StartPosition=FormStartPosition.CenterParent
    dialog.MinimizeBox=False
    dialog.MaximizeBox=False
    dialog.ShowInTaskbar=False
    dialog.BackColor=col('background')
    dialog.ForeColor=col('text')

    def label(copy,x,y,w,h,style,ink):
        text=Label()
        text.Text=copy;text.Font=style;text.ForeColor=col(ink)
        text.Location=Point(x,y);text.Size=Size(w,h)
        dialog.Controls.Add(text)
    label('Keep Creative Studio running?',20,15,545,34,Font('Segoe UI',15,FontStyle.Bold),'text')
    label('Hide in the Windows notification area to keep jobs and phone access running. Open the arrow near the clock if the icon is hidden.',
          21,56,545,43,dialog.Font,'muted')
    label('Change this anytime in Settings → General.',21,103,455,23,dialog.Font,'muted')

    divider=Panel()
    divider.Location=Point(0,133);divider.Size=Size(586,1);divider.BackColor=col('line')
    dialog.Controls.Add(divider)
    for title,result,x,width,primary in (
        ('Cancel',DialogResult.Cancel,16,75,False),
        ('Quit',DialogResult.No,98,64,False),
        ('Minimize to taskbar',DialogResult.Yes,169,166,False),
        ('Minimize to notification area',DialogResult.Retry,342,226,True),
    ):
        button=Button()
        button.Text=title
        button.DialogResult=result
        button.FlatStyle=FlatStyle.Flat
        button.UseVisualStyleBackColor=False
        button.BackColor=col('accent' if primary else 'button')
        button.ForeColor=col('primary_text' if primary else 'text')
        button.FlatAppearance.BorderColor=col('accent' if primary else 'line')
        button.FlatAppearance.MouseOverBackColor=col('accent' if primary else 'hover')
        button.Location=Point(x,144);button.Size=Size(width,32)
        dialog.Controls.Add(button)
        if result==DialogResult.Cancel:
            dialog.CancelButton=button
            dialog.ActiveControl=button
    try:
        try:
            dark=ctypes.c_int(0 if light else 1)
            hwnd=ctypes.c_void_p(dialog.Handle.ToInt64())
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd,20,ctypes.byref(dark),ctypes.sizeof(dark))
        except (OSError,AttributeError,TypeError):
            pass
        selection=dialog.ShowDialog(owner)
        return 'tray' if selection==DialogResult.Retry else 'minimize' if selection==DialogResult.Yes else 'quit' if selection==DialogResult.No else None
    finally:
        dialog.Dispose()


def _attach_close_behavior(form, tray, quit_item, resize_enabled, hide_to_tray, *, directory=None,
                           choose=_choose_close_behavior):
    """Handle X / Alt+F4, leaving Windows shutdown and the explicit tray Quit alone."""
    from pathlib import Path
    import sys
    from app_settings import load, save
    from System.Windows.Forms import CloseReason, FormWindowState
    directory=directory or (Path(sys.executable).resolve().parent if getattr(sys,'frozen',False)
                            else Path(__file__).resolve().parent)
    force_quit=False
    prompting=False
    taskbar_minimized=False

    def bypass_tray():
        return taskbar_minimized

    def on_close(_sender,args):
        nonlocal prompting,taskbar_minimized
        if args.Cancel or force_quit or args.CloseReason!=CloseReason.UserClosing:
            return
        if prompting:
            args.Cancel=True
            return
        behavior=load(directory).get('close_behavior','ask')
        if behavior=='ask':
            args.Cancel=True
            prompting=True
            try:
                behavior=choose(form)
                if behavior is None:return
                try:
                    save(directory,{'close_behavior':behavior})
                except OSError:
                    # Honor this click even if settings cannot be saved.
                    pass
            finally:
                prompting=False
        if behavior=='tray':
            args.Cancel=True
            taskbar_minimized=False
            if hide_to_tray():return
            # Do not make the window inaccessible if Explorer rejected its icon.
            behavior='minimize'
        if behavior=='minimize':
            args.Cancel=True
            taskbar_minimized=True
            tray.Visible=False
            form.WindowState=FormWindowState.Minimized
        elif behavior=='quit':
            args.Cancel=False

    def on_resize(*_):
        nonlocal taskbar_minimized
        if form.WindowState!=FormWindowState.Minimized:
            taskbar_minimized=False
        resize_enabled(not bypass_tray())

    def explicit_quit(*_):
        nonlocal force_quit
        force_quit=True
        try:
            form.Close()
        finally:
            force_quit=False

    form.Resize+=on_resize
    form.FormClosing+=on_close
    quit_item.Click+=explicit_quit
    return explicit_quit


def _native_tray_registered(tray):
    """WinForms records whether Shell_NotifyIcon(NIM_ADD) actually succeeded."""
    try:
        from System.Reflection import BindingFlags
        field=tray.GetType().GetField('added',BindingFlags.Instance|BindingFlags.NonPublic)
        return bool(field is not None and field.GetValue(tray) and tray.Visible and tray.Icon is not None)
    except Exception:
        # Fail closed: keep a taskbar button if the shell cannot be verified.
        return False


_update_quit_callbacks={}
def request_update_quit(form):
    from System import Action
    callback=_update_quit_callbacks.get(form)
    if not callback:raise RuntimeError('The desktop window is not ready for updating.')
    form.BeginInvoke(Action(callback))

def install_tray(form, enabled, *, directory=None, choose=_choose_close_behavior,
                 brand_icon=None, registration_check=_native_tray_registered, start_hidden=False):
    """Attach one real notification icon on the WinForms UI thread."""
    from pathlib import Path
    import sys
    from System.Drawing import Icon
    from System.Windows.Forms import ContextMenuStrip, FormWindowState, NotifyIcon, ToolStripMenuItem
    if form in _tray_instances:return _tray_instances[form]
    tray=NotifyIcon()
    tray.Text='Creative Studio'
    app=Path(sys.executable).resolve().parent if getattr(sys,'frozen',False) else Path(__file__).resolve().parent
    owned_icon=None
    try:
        path=Path(brand_icon) if brand_icon is not None else app/'assets/app-icon.ico'
        if path.is_file():
            owned_icon=Icon(str(path))
            tray.Icon=owned_icon
        else:
            tray.Icon=form.Icon
    except Exception:
        tray.Icon=form.Icon
    menu=ContextMenuStrip()
    show=ToolStripMenuItem('Open Creative Studio')
    quit_app=ToolStripMenuItem('Quit Creative Studio')
    menu.Items.Add(show)
    menu.Items.Add(quit_app)
    tray.ContextMenuStrip=menu
    restoring=False
    hidden=False
    last_state=form.WindowState if form.WindowState!=FormWindowState.Minimized else FormWindowState.Normal

    def restore(*_):
        nonlocal restoring,hidden
        if not hidden:return
        restoring=True
        try:
            # Avoid a resize event hiding the newly shown minimized window again.
            form.WindowState=last_state
            form.Show()
            hidden=False
            tray.Visible=False
            form.Activate()
        finally:restoring=False

    def hide_to_tray():
        nonlocal hidden
        if hidden:return True
        if tray.Icon is None:return False
        try:
            # Register first, hide second. Hide() removes the taskbar window
            # without recreating the WebView2 parent HWND.
            tray.Visible=True
            if not registration_check(tray):
                tray.Visible=False
                return False
            form.Hide()
            hidden=not form.Visible
            if not hidden:tray.Visible=False
            return hidden
        except Exception:
            tray.Visible=False
            if not form.Visible:form.Show()
            return False

    def minimize(allow_tray):
        nonlocal last_state,hidden
        if restoring:return
        if form.WindowState==FormWindowState.Minimized:
            if allow_tray and enabled():hide_to_tray()
        elif form.Visible:
            last_state=form.WindowState
            hidden=False
            tray.Visible=False

    def dispose(*_):
        _tray_instances.pop(form,None)
        _update_quit_callbacks.pop(form,None)
        tray.Visible=False
        tray.Dispose()
        menu.Dispose()
        if owned_icon is not None:owned_icon.Dispose()

    show.Click+=restore
    tray.DoubleClick+=restore
    _update_quit_callbacks[form]=_attach_close_behavior(form,tray,quit_app,minimize,hide_to_tray,directory=directory,choose=choose)
    form.FormClosed+=dispose
    _tray_instances[form]=tray
    if start_hidden and not hide_to_tray():
        # Never strand an initially hidden window if Explorer rejects the icon.
        if not form.Visible:form.Show()
    return tray

def ensure_single_instance(activate=True):
    global _instance_handle
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.CreateMutexW.argtypes=[ctypes.c_void_p,ctypes.c_int,ctypes.c_wchar_p]
    kernel.CreateMutexW.restype=ctypes.c_void_p
    _instance_handle=kernel.CreateMutexW(None,False,'Local\\CreativeStudio.Desktop')
    if ctypes.get_last_error()==183:
        if not activate:return False
        ctypes.windll.user32.FindWindowW.restype=ctypes.c_void_p
        window=ctypes.windll.user32.FindWindowW(None,'Creative Studio')
        if window:
            ctypes.windll.user32.ShowWindow(ctypes.c_void_p(window),9)
            ctypes.windll.user32.SetForegroundWindow(ctypes.c_void_p(window))
        return False
    return True


def set_process_identity():
    result = ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    if result:
        raise OSError(f'Could not set app identity: {result:#x}')


def shortcut_identity(path):
    """Set and read back System.AppUserModel.ID without extra packages."""
    from ctypes import wintypes

    class GUID(ctypes.Structure):
        _fields_ = [('data', ctypes.c_ubyte * 16)]

        def __init__(self, value):
            super().__init__()
            self.data[:] = uuid.UUID(value).bytes_le

    class PROPERTYKEY(ctypes.Structure):
        _fields_ = [('fmtid', GUID), ('pid', wintypes.DWORD)]

    class VALUE(ctypes.Union):
        _fields_ = [('text', ctypes.c_wchar_p), ('storage', ctypes.c_ubyte * 16)]

    class PROPVARIANT(ctypes.Structure):
        _fields_ = [('vt', ctypes.c_ushort), ('reserved', ctypes.c_ushort * 3), ('value', VALUE)]

    ole = ctypes.OleDLL('ole32')
    shell = ctypes.OleDLL('shell32')
    ole.CoInitialize(None)
    store = ctypes.c_void_p()
    iid = GUID('886d8eeb-8cf2-4446-8d02-cdba1dbdcf99')
    key = PROPERTYKEY(GUID('9f4c2855-9f79-4b39-a8d0-e1d42de1d5f3'), 5)
    shell.SHGetPropertyStoreFromParsingName.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)]
    shell.SHGetPropertyStoreFromParsingName(str(path), None, 2, ctypes.byref(iid), ctypes.byref(store))
    table = ctypes.cast(store, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents

    def method(index, *types):
        return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *types)(table[index])

    def check(result):
        if result < 0:
            raise OSError(f'Windows property store failed: {result & 0xffffffff:#x}')

    try:
        value = PROPVARIANT()
        value.vt = 31  # VT_LPWSTR
        value.value.text = APP_ID
        check(method(6, ctypes.POINTER(PROPERTYKEY), ctypes.POINTER(PROPVARIANT))(store, ctypes.byref(key), ctypes.byref(value)))
        check(method(7)(store))
        actual = PROPVARIANT()
        check(method(5, ctypes.POINTER(PROPERTYKEY), ctypes.POINTER(PROPVARIANT))(store, ctypes.byref(key), ctypes.byref(actual)))
        try:
            if actual.value.text != APP_ID:
                raise RuntimeError('Shortcut identity verification failed')
        finally:
            ole.PropVariantClear(ctypes.byref(actual))
    finally:
        method(2)(store)
        ole.CoUninitialize()


if __name__ == '__main__':
    import sys
    shortcut_identity(sys.argv[1])
    print('Start menu app identity verified.')
