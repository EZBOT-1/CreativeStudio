"""Local printer profiles. Imported configuration is data, never Python/G-code."""
from pathlib import Path
import json,math,uuid
class Printers:
    def __init__(self,app):
        self.app=Path(app);self.path=self.app/'custom-printers.json'
        self.builtins=json.loads((self.app/'assets/printers.json').read_text(encoding='utf-8'))['profiles']
        try:self.custom=json.loads(self.path.read_text(encoding='utf-8'))
        except (OSError,ValueError):self.custom=[]
    def list(self):return self.builtins+self.custom
    def get(self,ident):
        if not ident:return None
        row=next((p for p in self.list() if p['id']==ident),None)
        if not row:raise ValueError('Choose a printer profile')
        return dict(row)
    def put(self,p):
        if not isinstance(p,dict):raise ValueError('Invalid printer definition')
        for name in ['manufacturer','model']:
            if not isinstance(p.get(name),str) or not 1<=len(p[name].strip())<=160:raise ValueError('Enter a printer '+name)
        if p.get('technology') not in {'FDM','MSLA','SLA','Resin'}:raise ValueError('Choose FDM or resin technology')
        volume=p.get('build_volume_mm')
        if not isinstance(volume,list) or len(volume)!=3 or any(not isinstance(x,(int,float)) or not math.isfinite(x) or not 10<=x<=10000 for x in volume):raise ValueError('Build volume must contain three finite dimensions, 10–10000 mm')
        allowed={'id','manufacturer','model','technology','build_volume_mm','nozzle_diameters_mm','filament_diameter_mm','layer_height_mm','material','minimum_wall_mm','minimum_feature_mm','xy_pixel_mm','supported_slicers','custom_settings','source'}
        result={k:v for k,v in p.items() if k in allowed};result.update(custom=True,source_kind='User configuration; verify against your printer documentation')
        nozzles=result.get('nozzle_diameters_mm',[])
        if not isinstance(nozzles,list) or any(not isinstance(n,(int,float)) or not math.isfinite(n) or not .05<=n<=3 for n in nozzles):raise ValueError('Nozzle diameters must be 0.05–3 mm')
        if p['technology']=='FDM' and not nozzles:raise ValueError('Add at least one nozzle diameter for FDM')
        for key in ['filament_diameter_mm','layer_height_mm','minimum_wall_mm','minimum_feature_mm']:
            value=result.get(key)
            if value is not None and (not isinstance(value,(int,float)) or not math.isfinite(value) or not .001<=value<=100):raise ValueError('Invalid '+key)
        if not str(result.get('id','')).startswith('custom-'):result['id']='custom-'+uuid.uuid4().hex[:16]
        self.custom=[row for row in self.custom if row['id']!=result['id']]+[result]
        self.path.write_text(json.dumps(self.custom,indent=2),encoding='utf-8');return result
    def import_file(self,path):
        path=Path(path)
        if path.stat().st_size>2_000_000:raise ValueError('Printer JSON must be smaller than 2 MB')
        data=json.loads(path.read_text(encoding='utf-8'));rows=data.get('profiles',[data]) if isinstance(data,dict) else data
        if not isinstance(rows,list) or len(rows)>200:raise ValueError('Import up to 200 printer definitions')
        return [self.put(row) for row in rows]
