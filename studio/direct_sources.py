"""Single-image producers that can feed the Direct3D file refinement node."""
from template_graph import SPLAT_WORKFLOWS

def choices(native,installed,catalog,engines,shapes):
    from adapters import adapter_for
    result={}
    def add(key,name,action='',download=''):
        result[key]=dict(key=key,name=name,action=action,download=download)
    for key,name in [('trellis','TRELLIS.2'),('pixal','Pixal3D'),('vecshape','VecShape'),
                     ('trellis-gguf','TRELLIS.2 GGUF'),('pixal-gguf','Pixal3D GGUF')]:
        if key in native:add(key,name)
    if 'vecshape' not in result:add('vecshape','VecShape','direct')
    for row in installed:
        key=row['id']
        if key in (*SPLAT_WORKFLOWS,'hy3d20','hy3d21') or key.startswith('catalog:'):
            add('studio/'+key,row['name'])
    for row in catalog:
        if row['category']!='3D' or row.get('blackwell_only'):continue
        key=row.get('pixel_id') or row.get('legacy_id')
        if key in ('trellis','pixal','trellis-gguf','pixal-gguf'):pass
        elif key in (*SPLAT_WORKFLOWS,'hy3d20','hy3d21'):key='studio/'+key
        elif adapter_for(row).id=='triposr':key='studio/catalog:'+row['id']
        else:continue
        if key in result:continue
        if row.get('hardware_blocked') or row.get('hardware_ineligible') or not row.get('install_enabled'):
            add(key,row['name'],'unavailable')
            result[key]['reason']=row.get('hardware_reason') or row.get('status') or 'Setup required'
        else:add(key,row['name'],'install',row['id'])
    for key,name in [('trellis-v1','TRELLIS v1'),('step1x-3d','Step1X-3D')]:
        add('studio/'+key,name,'' if engines(key) else key)
    for key,entry in shapes.items():
        if entry.get('hardware_ready') is False:
            add('studio/'+key,entry['name'],'unavailable')
            result['studio/'+key]['reason']=entry.get('hardware_message') or 'Unsupported hardware'
        else:
            installed=entry['weights'] and entry.get('mesh_verified') and entry.get('runtime_ready',True) and entry.get('sandbox_ready',True)
            add('studio/'+key,entry['name'],'' if installed else 'shape')
    return sorted(result.values(),key=lambda row:(bool(row['action']),row['name'].casefold()))
