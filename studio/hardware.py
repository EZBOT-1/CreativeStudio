"""Read-only hardware discovery; startup never loads model weights."""
import os,platform,shutil,subprocess,threading,json,ctypes,time
from pathlib import Path
from uuid import UUID

CUDA_CLOCK_RATE = 13
CUDA_MULTIPROCESSOR_COUNT = 16

def ram_usage():
    try:
        import psutil
        memory=psutil.virtual_memory()
        return {'used_gb':round((memory.total-memory.available)/1024**3,2),
                'total_gb':round(memory.total/1024**3,2),'percent':memory.percent}
    except (ImportError,OSError):
        return None

def cuda_probe():
    """Driver API discovery needs neither an installed Python nor torch package."""
    if os.name!='nt':return {}
    try:
        dll=ctypes.WinDLL('nvcuda.dll');version=ctypes.c_int();count=ctypes.c_int()
        if dll.cuInit(0)!=0:return {}
        dll.cuDriverGetVersion(ctypes.byref(version));dll.cuDeviceGetCount(ctypes.byref(count));devices=[]
        device_uuid=getattr(dll,'cuDeviceGetUuid_v2',None) or getattr(dll,'cuDeviceGetUuid',None)
        for index in range(count.value):
            device=ctypes.c_int();major=ctypes.c_int();minor=ctypes.c_int();name=ctypes.create_string_buffer(256)
            if dll.cuDeviceGet(ctypes.byref(device),index)!=0:continue
            dll.cuDeviceComputeCapability(ctypes.byref(major),ctypes.byref(minor),device);dll.cuDeviceGetName(name,256,device)
            memory=ctypes.c_size_t();dll.cuDeviceTotalMem_v2(ctypes.byref(memory),device)
            clock=ctypes.c_int();processors=ctypes.c_int()
            dll.cuDeviceGetAttribute(ctypes.byref(clock),CUDA_CLOCK_RATE,device)
            dll.cuDeviceGetAttribute(ctypes.byref(processors),CUDA_MULTIPROCESSOR_COUNT,device)
            raw_uuid=(ctypes.c_ubyte*16)()
            identifier='GPU-'+str(UUID(bytes=bytes(raw_uuid))) if device_uuid and device_uuid(ctypes.byref(raw_uuid),device)==0 and any(raw_uuid) else None
            devices.append({'index':index,'uuid':identifier,'name':name.value.decode(errors='replace'),'compute_capability':major.value+minor.value/10,
                            'vram_gb':round(memory.value/1024**3,2) if memory.value else None,
                            'clock_khz':clock.value,'multiprocessors':processors.value})
        return {'version':version.value,'devices':devices}
    except (OSError,AttributeError):return {}

def scan():
    info={'os':platform.system(),'os_version':platform.version(),'architecture':platform.machine(),
          'cpu':platform.processor() or platform.machine(),'cpu_threads':os.cpu_count(),
          'ram_gb':None,'gpus':[],'cuda_driver_detected':False,'default_device':'cpu',
          'scanned_at':time.time(),'scanning':False}
    if os.name=='nt':
        class Memory(ctypes.Structure):
            _fields_=[('length',ctypes.c_ulong),('load',ctypes.c_ulong)]+[(n,ctypes.c_ulonglong) for n in ('total','available','page_total','page_available','virtual_total','virtual_available','extended')]
        memory=Memory();memory.length=ctypes.sizeof(memory)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory)):info['ram_gb']=round(memory.total/1024**3,1)
    else:
        try:info['ram_gb']=round(os.sysconf('SC_PAGE_SIZE')*os.sysconf('SC_PHYS_PAGES')/1024**3,1)
        except (ValueError,AttributeError,OSError):pass
    executable=shutil.which('nvidia-smi')
    if executable:
        try:
            result=subprocess.run([executable,'--query-gpu=index,uuid,name,memory.total,driver_version','--format=csv,noheader,nounits'],capture_output=True,text=True,timeout=8,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            for line in result.stdout.splitlines():
                index,separator,tail=line.partition(',')
                if not separator or not index.strip().isdecimal():continue
                identifier,_,tail=tail.partition(',')
                name,memory,driver=[part.strip() for part in tail.rsplit(',',2)]
                info['gpus'].append({'smi_index':int(index),'uuid':identifier.strip(),'name':name,'vram_gb':round(float(memory)/1024,2),'driver':driver,'vendor':'NVIDIA'})
            info['cuda_driver_detected']=bool(info['gpus']);info['default_device']='cuda' if info['gpus'] else 'cpu'
        except (OSError,ValueError,subprocess.TimeoutExpired):pass
    if not info['gpus'] and os.name=='nt':
        try:
            result=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command','Get-CimInstance Win32_VideoController | Select-Object Name | ConvertTo-Json -Compress'],capture_output=True,text=True,timeout=8,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            rows=json.loads(result.stdout or '[]');rows=rows if isinstance(rows,list) else [rows]
            info['gpus']=[{'name':r['Name'],'vram_gb':None,'vendor':'Other','driver':None} for r in rows]
        except (OSError,ValueError,subprocess.TimeoutExpired):pass
    info['cuda_driver_api']=cuda_probe()
    if info['cuda_driver_api'].get('devices'):
        info['cuda_driver_detected']=True;info['default_device']='cuda'
        if not any(g.get('vendor')=='NVIDIA' and g.get('vram_gb') for g in info['gpus']):
            driver_gpus=[{**d,'vendor':'NVIDIA','driver':None} for d in info['cuda_driver_api']['devices']]
            names={g['name'].casefold() for g in driver_gpus};info['gpus']=driver_gpus+[g for g in info['gpus'] if g['name'].casefold() not in names]
    info['note']='Driver detection is not a model validation. CUDA models require compatible runtime tests.'
    return info

def temperatures(nvidia,app=None):
    readings={}
    if os.name!='nt':return readings
    if nvidia:
        try:
            from fan_boost import read_hotspot
            paths=(Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32/nvml.dll',
                   Path(os.environ.get('ProgramFiles',r'C:\Program Files'))/'NVIDIA Corporation/NVSMI/nvml.dll')
            nvml=ctypes.CDLL(str(next((p for p in paths if p.is_file()),paths[0])))
            if nvml.nvmlInit_v2()==0:
                try:
                    device=ctypes.c_void_p()
                    if nvml.nvmlDeviceGetHandleByIndex_v2(0,ctypes.byref(device))==0:
                        core=ctypes.c_uint()
                        if nvml.nvmlDeviceGetTemperature(device,0,ctypes.byref(core))==0:
                            readings['gpu']=core.value
                        readings['hotspot']=read_hotspot(nvml,device)
                finally:nvml.nvmlShutdown()
        except (OSError,AttributeError):pass
    try:
        script=r"""foreach($source in 'root/LibreHardwareMonitor','root/OpenHardwareMonitor'){
  Get-CimInstance -Namespace $source -ClassName Sensor -Filter "SensorType = 'Temperature'" -ErrorAction SilentlyContinue |
    Where-Object { $_.Identifier -match '^/(intelcpu|amdcpu|nvidiagpu|amdgpu|atigpu|intelgpu)/' } |
    Select-Object Identifier, Name, Value
}"""
        script='$readings=@(& {'+script+'}); ConvertTo-Json -InputObject $readings -Compress'
        result=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',script],capture_output=True,text=True,timeout=4,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        sensors=json.loads(result.stdout or '[]')
        cpu=[]
        for sensor in sensors:
            value=sensor.get('Value')
            if not isinstance(value,(int,float)) or not 0<value<=150:continue
            identifier=str(sensor.get('Identifier') or '').casefold()
            name=str(sensor.get('Name') or '').casefold()
            if identifier.startswith(('/intelcpu/','/amdcpu/')) and name in {
                    'cpu package','core (tctl/tdie)','cpu die (average)','cpu (tctl/tdie)','cpu (tdie)','core max','cpu core'}:
                cpu.append(value)
            if identifier.startswith('/nvidiagpu/0/') or not nvidia and identifier.startswith(('/amdgpu/0/','/atigpu/0/','/intelgpu/0/')):
                if name in {'gpu hot spot','gpu hotspot','gpu junction temperature'} and readings.get('hotspot') is None:
                    readings['hotspot']=round(value)
                elif name=='gpu core' and readings.get('gpu') is None:
                    readings['gpu']=round(value)
        if cpu:
            readings.update(cpu=round(max(cpu)),cpu_source='your hardware monitor')
    except (OSError,ValueError,subprocess.TimeoutExpired):pass
    if 'cpu' not in readings and app is not None:
        from windows_integration import is_administrator
        reader=Path(app)/'assets/cpu-sensors/CpuTemperatureProbe.exe'
        administrator=is_administrator()
        if reader.is_file() and administrator:
            try:
                probe=subprocess.run([str(reader)],capture_output=True,text=True,timeout=5,
                                     creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                value=float(probe.stdout.strip()) if probe.returncode==0 else 0
                if 0<value<=150:
                    readings.update(cpu=round(value),cpu_source='the local processor sensor')
            except (OSError,ValueError,subprocess.TimeoutExpired):
                pass
        if 'cpu' not in readings:
            readings['cpu_status']='needs_permission' if reader.is_file() and not administrator else 'no_sensor'
    return readings

def live_gpu_samples(output):
    def number(text,scale=1):
        try:
            value=float(text)/scale
            return round(value,2) if 0<=value<float('inf') else None
        except ValueError:
            return None

    rows=[]
    for line in output.splitlines():
        index,separator,tail=line.partition(',')
        fields=[value.strip() for value in tail.rsplit(',',5)]
        if not separator or not index.strip().isdecimal() or len(fields)!=6:
            continue
        name,used,total,free,utilization,temperature=fields
        identifier=None
        if name.startswith('GPU-'):
            identifier,_,name=name.partition(',')
            identifier=identifier.strip()
            name=name.strip()
        rows.append({'smi_index':int(index),'uuid':identifier,'name':name,'used_gb':number(used,1024),
                     'total_gb':number(total,1024),'free_gb':number(free,1024),
                     'utilization':number(utilization),'temperature_c':number(temperature)})
    return rows

def query_live_gpus():
    result=subprocess.run(
        ['nvidia-smi','--query-gpu=index,uuid,name,memory.used,memory.total,memory.free,utilization.gpu,temperature.gpu',
         '--format=csv,noheader,nounits'],
        capture_output=True,text=True,timeout=3,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    return live_gpu_samples(result.stdout) if result.returncode==0 else None


class CpuLoad:
    def __init__(self):
        self.lock=threading.Lock()
        self.previous=None
        self.last_sample=0.0
        self.value=None

    def sample(self):
        import psutil
        with self.lock:
            now=time.monotonic()
            if now-self.last_sample<.25:
                return self.value
            times=psutil.cpu_times()._asdict()
            total=sum(value for name,value in times.items() if name not in {'guest','guest_nice'})
            idle=times['idle']+times.get('iowait',0)
            if self.previous is not None:
                total_delta=total-self.previous[0]
                idle_delta=idle-self.previous[1]
                if total_delta>0:
                    self.value=round(max(0,min(1,1-idle_delta/total_delta))*100,1)
            self.previous=(total,idle)
            self.last_sample=now
            return self.value


class HardwareMonitor:
    def __init__(self,app):
        self.app=Path(app);self.state={'scanning':True,'gpus':[],'default_device':'cpu','ram_gb':None};self.last_live=0;self.live_busy=False
        self.last_temperature=0;self.temperature_busy=False;self.cpu_load=CpuLoad()
        self.cpu_load.sample()
    def start(self):
        self.state['scanning']=True
        def task():
            try:
                self.state=scan();(self.app/'hardware.json').write_text(json.dumps(self.state,indent=2),encoding='utf-8')
            except Exception as error:self.state.update(scanning=False,error=str(error))
        threading.Thread(target=task,daemon=True).start()
    def snapshot(self):
        if time.monotonic()-self.last_temperature>8 and not self.temperature_busy:
            self.last_temperature=time.monotonic();self.temperature_busy=True
            def sample():
                try:self.state.update(temperatures=temperatures(self.state.get('cuda_driver_detected'),self.app),temperature_sample_at=time.time())
                finally:self.temperature_busy=False
            threading.Thread(target=sample,daemon=True).start()
        if self.state.get('cuda_driver_detected') and time.monotonic()-self.last_live>2 and not self.live_busy:
            self.live_busy=True;self.last_live=time.monotonic()
            def live():
                try:
                    readings=query_live_gpus()
                    if readings is not None:
                        self.state.update(live_vram=readings,vram_sample_at=time.time())
                except (OSError,ValueError,subprocess.TimeoutExpired):pass
                finally:self.live_busy=False
            threading.Thread(target=live,daemon=True).start()
        return dict(self.state)
