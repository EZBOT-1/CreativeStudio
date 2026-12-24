"""Temporarily boost one NVIDIA GPU while a generation job holds the pipe."""
import ctypes as c
from pathlib import Path
import os
import sys
import threading
from app_settings import DEFAULTS, load


class Temperature(c.Structure):
    _fields_ = [('version', c.c_uint), ('sensor_type', c.c_int), ('temperature', c.c_int)]


def read_hotspot(nvml, device):
    query = getattr(nvml, 'nvmlDeviceGetTemperatureV', None)
    if query is None:
        return None
    reading = Temperature(c.sizeof(Temperature) | (1 << 24), 1, 0)
    if query(device, c.byref(reading)) == 0 and 0 < reading.temperature <= 150:
        return reading.temperature
    return None


def fan_target(temperature, start, end, base, maximum):
    fraction = min(1, max(0, (temperature - start) / (end - start)))
    return round(base + fraction * (maximum - base))


def boost(nvml, stop, settings=DEFAULTS):
    def check(code):
        if code == 4:
            raise RuntimeError('NVIDIA denied fan control. Try running Creative Studio as administrator if your GPU supports manual fan control.')
        if code:
            raise RuntimeError(f'NVIDIA fan control unavailable (NVML status {code}).')

    check(nvml.nvmlInit_v2())
    changed = {}
    device = c.c_void_p()
    try:
        count = c.c_uint()
        check(nvml.nvmlDeviceGetCount_v2(c.byref(count)))
        if count.value != 1:
            raise RuntimeError('Fan boost requires exactly one visible NVIDIA GPU.')
        check(nvml.nvmlDeviceGetHandleByIndex_v2(0, c.byref(device)))
        reset = nvml.nvmlDeviceSetDefaultFanSpeed_v2
        check(nvml.nvmlDeviceGetNumFans(device, c.byref(count)))
        temperature = c.c_uint()
        hotspot = read_hotspot(nvml, device)
        use_hotspot = hotspot is not None
        start = settings['fan_hotspot_start'] if use_hotspot else 65
        end = settings['fan_hotspot_end'] if use_hotspot else 75
        base, maximum = settings['fan_base_percent'], settings['fan_max_percent']
        print('Fan boost sensor: ' + ('GPU hotspot' if use_hotspot else 'GPU core fallback'), flush=True)
        while not stop.is_set():
            if use_hotspot:
                if hotspot is None or hotspot >= 100:
                    break
                target = fan_target(hotspot, start, end, base, maximum)
            else:
                check(nvml.nvmlDeviceGetTemperature(device, 0, c.byref(temperature)))
                if temperature.value >= 80:
                    break
                target = fan_target(temperature.value, start, end, base, maximum)
            for fan in range(count.value):
                if fan in changed and target < changed[fan]:
                    check(reset(device, fan))
                    changed.pop(fan)
                speed = c.c_uint()
                check(nvml.nvmlDeviceGetTargetFanSpeed(device, fan, c.byref(speed)))
                if speed.value < target:
                    check(nvml.nvmlDeviceSetFanSpeed_v2(device, fan, target))
                    changed[fan] = target
            if stop.wait(1):
                break
            if use_hotspot:
                hotspot = read_hotspot(nvml, device)
    finally:
        try:
            for fan in changed:
                code = reset(device, fan)
                if code:
                    print(f'Could not restore automatic fan {fan} (NVML status {code}).', file=sys.stderr)
        finally:
            nvml.nvmlShutdown()


def main():
    stop = threading.Event()
    threading.Thread(target=lambda: (os.read(sys.stdin.fileno(), 1), stop.set()), daemon=True).start()
    root = Path(os.environ.get('SystemRoot', r'C:\Windows'))
    candidates = (root / 'System32/nvml.dll',
                  Path(os.environ.get('ProgramFiles', r'C:\Program Files')) / 'NVIDIA Corporation/NVSMI/nvml.dll')
    try:
        library = next(path for path in candidates if path.is_file())
        boost(c.CDLL(str(library)), stop, load(Path(sys.executable).resolve().parent))
    except (StopIteration, OSError, AttributeError, RuntimeError) as error:
        print(f'GPU fan boost unavailable: {error or "NVML missing"}', file=sys.stderr)
