"""Windows application captures and UI Automation for an owned preview process."""
from ctypes import wintypes
from pathlib import Path
import base64
import ctypes
import json
import os
import time

from design_tools import Unavailable, owned_process, read_tail
from job_control import Cancelled, run


UI_AUTOMATION = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$root = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$spec.hwnd)
if ($root.Current.ProcessId -ne $spec.pid) { throw 'The application window changed ownership.' }
if ($spec.selector.StartsWith('id:')) {
    $property = [System.Windows.Automation.AutomationElement]::AutomationIdProperty
    $label = $spec.selector.Substring(3)
} elseif ($spec.selector.StartsWith('name:')) {
    $property = [System.Windows.Automation.AutomationElement]::NameProperty
    $label = $spec.selector.Substring(5)
} else { throw 'Use an exact id: or name: selector.' }
$condition = [System.Windows.Automation.PropertyCondition]::new($property, $label)
$target = $root.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $condition)
if (!$target) { throw 'No matching control in the approved window.' }
if ($target.Current.ProcessId -ne $spec.pid) { throw 'The control belongs to a different process.' }
switch ($spec.action) {
    'click' { $target.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke(); 'Invoked' }
    'fill' { $target.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).SetValue($spec.value); 'Entered requested value' }
    'scroll' { $target.GetCurrentPattern([System.Windows.Automation.ScrollItemPattern]::Pattern).ScrollIntoView(); 'Scrolled to control' }
    'visible' { if ($target.Current.IsOffscreen) { throw 'The control is offscreen.' }; 'Visible' }
    'text' {
        $pattern = $null
        if ($target.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$pattern)) {
            $text = $pattern.Current.Value
        } elseif ($target.TryGetCurrentPattern([System.Windows.Automation.TextPattern]::Pattern, [ref]$pattern)) {
            $text = $pattern.DocumentRange.GetText(1200)
        } else { $text = $target.Current.Name }
        $text
        if (!$text -or !$text.Contains($spec.value)) { exit 1 }
    }
    default { throw 'This action is unavailable for Windows UI Automation.' }
}
"""


def owned_window(process, cancel):
    from psutil import Error, Process

    user = ctypes.WinDLL('user32', use_last_error=True)
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.IsWindowVisible.argtypes = [wintypes.HWND]
    user.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    user.GetWindow.restype = wintypes.HWND
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    deadline = time.monotonic() + 16
    while process.poll() is None and time.monotonic() < deadline:
        if cancel.wait(.2):
            raise Cancelled()
        try:
            allowed = {process.pid, *(child.pid for child in Process(process.pid).children(recursive=True))}
        except Error:
            continue
        matches = []
        @callback_type
        def visit(window, _):
            owner = wintypes.DWORD()
            user.GetWindowThreadProcessId(window, ctypes.byref(owner))
            if owner.value in allowed and user.IsWindowVisible(window) and not user.GetWindow(window, 4):
                matches.append((int(window), owner.value))
            return True
        user.EnumWindows(visit, 0)
        if matches:
            return matches[0]
    return None


def desktop_step(root, hwnd, pid, step, cancel):
    windows = Path(os.environ.get('WINDIR', 'C:/Windows'))
    powershell = windows/'System32/WindowsPowerShell/v1.0/powershell.exe'
    spec = base64.b64encode(json.dumps(dict(step, hwnd=hwnd, pid=pid)).encode()).decode('ascii')
    command = "$spec=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('" + spec + "'))|ConvertFrom-Json\n" + UI_AUTOMATION
    encoded = base64.b64encode(command.encode('utf-16le')).decode('ascii')
    result = run([powershell, '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded], cancel, cwd=root, timeout=10)
    text = (result.stdout or result.stderr).strip()[:1200]
    expected = step['action']+' on '+step['selector']
    if step['action']=='text':
        expected += ' contains '+repr(step['value'])
    return {'action':step['action'],'selector':step['selector'],'expected':expected,
            'observed':text or f'UI Automation exited with {result.returncode}', 'passed':result.returncode==0}


def desktop_preview(argv, root, artifact_dir, label, log, cancel, steps=(), publish=None):
    if os.name != 'nt':
        raise Unavailable('Native application preview requires Windows.')
    from PIL import ImageGrab

    result = {'screenshots':[], 'checks':[], 'errors':[]}
    with owned_process(argv, root, log) as process:
        window = owned_window(process, cancel)
        if not window:
            raise RuntimeError(f'No visible window appeared for the approved command (exit {process.poll()}). '+read_tail(log))
        hwnd,pid = window
        def capture(suffix):
            user = ctypes.WinDLL('user32', use_last_error=True)
            user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
            owner=wintypes.DWORD()
            user.GetWindowThreadProcessId(hwnd,ctypes.byref(owner))
            if process.poll() is not None or owner.value != pid:
                raise RuntimeError('The approved window closed before capture.')
            picture=ImageGrab.grab(window=hwnd)
            if picture.width < 32 or picture.height < 32 or all(lo==hi for lo,hi in picture.convert('RGB').getextrema()):
                raise RuntimeError('Windows returned a blank image for the approved window.')
            name=f'{label}-desktop{suffix}.png'
            picture.save(artifact_dir/name)
            shot={'file':name,'width':picture.width,'label':label+suffix,'desktop':True}
            result['screenshots'].append(shot)
            if publish:publish(shot,None)
        capture('')
        for step in steps:
            record=desktop_step(root,hwnd,pid,step,cancel)
            result['checks'].append(record)
            if publish:publish(None,record)
        if steps:
            capture('-tested')
    return result
