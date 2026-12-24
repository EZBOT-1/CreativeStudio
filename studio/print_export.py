"""Export selected print assets without rerunning the generation workflow."""
import json,shutil,zipfile
from pathlib import Path
from print_parts import read_3mf_parts,stl_bytes,write_3mf
from job_control import Cancelled

CHOICES={'3mf','stl','glb','artwork','palette','settings','plan','parts'}


def collect(app,source,event):
    source=Path(source);folder=source.parent
    if (folder/'cutout.json').is_file():
        from flat_print import export
        output=export(app,source,{},event);exports=Path(output['path']).parent
        config=json.loads((folder/'cutout.json').read_text(encoding='utf-8'))
        result={'3mf':Path(output['path']),'stl':exports/'Geometry.stl','glb':exports/'Print-preview.glb',
                'palette':exports/'Print-colors.png','parts':exports/'Separate-color-parts.zip','plan':exports/'Filament-plan.txt'}
        image=config['image'];settings=config['settings']
    elif (folder/'layered-print.3mf').is_file():
        exports=folder/'print-export';exports.mkdir(exist_ok=True)
        config=json.loads((folder/'layered-print.json').read_text(encoding='utf-8'))
        original=folder/'layered-print.3mf';parts,palette=read_3mf_parts(original)
        mf=exports/'Layered-print.3mf'
        if not mf.is_file():write_3mf(mf,parts,palette,'Layered color print')
        stl=exports/'Geometry.stl'
        if not stl.is_file():stl.write_bytes(stl_bytes(parts))
        separate=exports/'Separate-color-parts.zip'
        if not separate.is_file():
            with zipfile.ZipFile(separate,'w',zipfile.ZIP_DEFLATED) as archive:
                for i,part in enumerate(parts):
                    if event.is_set():raise Cancelled()
                    archive.writestr(f'{i+1:02d}-{part["color"][1:]}.stl',stl_bytes([part]))
        result={'3mf':mf,'stl':stl,'glb':source,'palette':folder/'Print-colors.png','plan':folder/'Color-change-plan.txt','parts':separate}
        image=config.get('source_image');settings=config.get('settings',{key:config[key] for key in ('width_mm','base_mm','layer_mm')})
        if not image:
            from mesh_output import saved_reference
            image=saved_reference(app,source)
    else:raise ValueError('Create a flat cutout or layered color print first.')
    settings_path=exports/'Print-settings.json';settings_path.write_text(json.dumps(settings,indent=2),encoding='utf-8');result['settings']=settings_path
    if image and Path(image).is_file():result['artwork']=Path(image)
    return {key:path for key,path in result.items() if path.is_file()}


def save(app,source,selected,destination,event):
    if not isinstance(selected,list) or not selected or len(selected)>len(CHOICES) or any(key not in CHOICES for key in selected):
        raise ValueError('Select at least one export item.')
    assets=collect(app,source,event);missing=[key for key in selected if key not in assets]
    if missing:raise ValueError('These items are not available for this older output: '+', '.join(missing)+'. Create a new version to include them.')
    if event.is_set():raise Cancelled()
    destination=Path(destination);temporary=destination.with_name(destination.name+'.partial')
    try:
        if len(selected)==1:shutil.copyfile(assets[selected[0]],temporary)
        else:
            names={'3mf':'Colored-print.3mf','stl':'Geometry-no-colors.stl','glb':'Print-preview.glb','palette':'Print-colors.png','plan':'Filament-plan.txt','settings':'Print-settings.json','parts':'Separate-color-parts.zip'}
            with zipfile.ZipFile(temporary,'w',zipfile.ZIP_DEFLATED) as archive:
                for key in selected:
                    if event.is_set():raise Cancelled()
                    archive.write(assets[key],names.get(key,'Source-artwork'+assets[key].suffix))
                archive.writestr('Read-me.txt','Open Colored-print.3mf as a multipart model in Bambu Studio and match the filament numbers to your loaded materials. Keep all color parts at their original positions. STL cannot store colors. GLB is for viewing. Check bed size and slice preview before printing. No printer G-code or personal settings are included.\n')
        if event.is_set():raise Cancelled()
        temporary.replace(destination)
    finally:
        if temporary.is_file():temporary.unlink()
    return str(destination)
