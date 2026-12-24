"""Shared, validated operations and processing settings; no inference imports."""
import math,os
OPS=[
 ('fill_holes','Mesh Repair','Automatically fill holes',True,'Fill open boundary loops. Intentional openings can be closed.'),
 ('nonmanifold','Mesh Repair','Fix non-manifold geometry',True,'Repair invalid connectivity using Blender and MeshFix when required.'),
 ('floating','Mesh Repair','Remove floating geometry',True,'Remove components smaller than the configured fraction of the largest component; may remove intentional small parts.'),
 ('internal','Mesh Repair','Remove unwanted internal geometry',True,'Detect and remove enclosed disconnected shells. Intentional cavities should be reviewed.'),
 ('watertight','Mesh Repair','Make mesh watertight',True,'Repair open surfaces and recheck closure. A closed mesh is not a printing guarantee.'),
 ('normals','Mesh Repair','Fix inverted normals',True,'Recalculate surface orientation and correct inverted closed shells.'),
 ('intersections','Mesh Repair','Detect and repair self-intersections',True,'Test triangle intersections with PyMeshLab and repair detected defects with MeshFix.'),
 ('smooth','Quality & Detail','Smooth rough AI-generated surfaces',True,'Apply restrained Taubin smoothing to reduce roughness.'),
 ('detail','Quality & Detail','Preserve fine details',True,'Protect high-curvature vertices during smoothing and reproject UVs after topology changes when possible.'),
 ('remesh','Quality & Detail','Automatic remeshing',False,'Voxel-remesh geometry. This changes topology and can merge nearby parts.'),
 ('decimate','Quality & Detail','Optimize polygon count',False,'Reduce a copy toward the chosen triangle target.'),
 ('retopo','Quality & Detail','Automatic retopology',False,'Use Blender QuadriFlow for quad-oriented topology; exact counts are approximate.'),
 ('denoise','Quality & Detail','Remove surface noise',False,'Use additional gentle surface filtering while respecting the detail mask.'),
 ('consistent','Quality & Detail','Improve surface consistency',False,'Clean degeneracies and even surface roughness without another redundant remesh.'),
 ('thin_walls','Printing Preparation','Detect and repair thin walls',True,'Sample inward thickness rays and locally expand thin regions; residual thin areas are reported.'),
 ('flat_bottom','Printing Preparation','Flatten model bottom',False,'Cut a small configurable amount from the bottom and cap the cut.'),
 ('orient','Printing Preparation','Optimize printing orientation',True,'Compare candidate rotations for build fit, support burden and footprint.'),
 ('supports','Printing Preparation','Generate supports',False,'Generate simple local vertical support geometry. Review in a slicer before printing.'),
 ('split','Printing Preparation','Split oversized models',False,'Clip oversized meshes into build-volume cells and export parts separately.'),
 ('pins','Printing Preparation','Generate alignment pins and connectors',False,'Add mating pins/sockets at suitable planar split interfaces; requires Split oversized models.'),
 ('hollow','Printing Preparation','Hollow model',False,'Create an inward shell with the chosen wall thickness; optional drain holes need checking.'),
 ('overhangs','Printing Preparation','Detect unsupported overhangs',True,'Flag downward-facing surfaces requiring support review; resin island analysis still needs slicing.'),
 ('fragile','Printing Preparation','Detect fragile features',True,'Flag sampled thickness below the configured material-dependent feature threshold.'),
 ('fit','Printing Preparation','Automatically scale to fit build volume',False,'Uniformly scale down to the selected build volume with a safety margin.'),
 ('integrity','Validation & Export','Check mesh integrity',True,'Check boundary edges, non-manifold edges, degenerate faces and finite geometry.'),
 ('printability','Validation & Export','Validate printability',True,'Combine geometry, wall/feature, overhang and size warnings. This cannot guarantee a successful print.'),
 ('compatibility','Validation & Export','Check printer compatibility',True,'Check the selected build envelope, bed shape and configured process limits.'),
 ('export','Validation & Export','Export STL / 3MF',True,'Export actual mesh files in the chosen format. Slicing and printer-specific job encoding remain separate.'),
 ('report','Validation & Export','Generate printability report',True,'Save per-operation results, actual dimensions, tool versions and unresolved warnings.'),
]
OPERATIONS={key:{'id':key,'category':category,'label':label,'default':default,'tooltip':tip} for key,category,label,default,tip in OPS}
DEFAULT_OPS=[key for key,_,_,default,_ in OPS if default]
PRESETS={'Fast':['fill_holes','normals','integrity','export','report'],
 'Balanced':['fill_holes','nonmanifold','floating','normals','smooth','detail','integrity','printability','compatibility','export','report'],
 'Maximum Quality':DEFAULT_OPS+['remesh'],'Custom':DEFAULT_OPS}
DEFAULTS={'preset':'Custom','operations':DEFAULT_OPS,'printer_id':'','nozzle_mm':.4,'custom_nozzle':False,'layer_mm':.2,'material':'PLA','extrusion_width_mm':.45,'wall_lines':2,
 'xy_pixel_mm':.05,'min_wall_mm':0,'min_feature_mm':0,'repair_intensity':.5,'smoothing':.25,'remesh_resolution':128,'triangles':200000,'detail_strength':.8,
 'hollow_mm':2,'drain_holes':False,'drain_diameter_mm':3,'scale_percent':100,'target_height_mm':0,'support_radius_mm':.8,'support_spacing_mm':8,'support_gap_mm':.2,
 'overhang_degrees':45,'bottom_cut_mm':.5,'floating_fraction':.005,'build_margin_mm':3,'pin_diameter_mm':5,'pin_length_mm':6,'pin_clearance_mm':.2,
 'threads':min(os.cpu_count() or 4,8),'cleanup':True,'format':'3mf','input':'original','custom_build_mm':None,'analysis_samples':6000,'max_parts':32}
def validate_settings(settings,printer):
    if not isinstance(settings,dict):raise ValueError('Invalid processing settings')
    result={**DEFAULTS,**settings};selected=result['operations']
    if not isinstance(selected,list) or any(k not in OPERATIONS for k in selected):raise ValueError('Unknown post-processing operation')
    result['operations']=list(dict.fromkeys(selected))
    if not selected:raise ValueError('Choose at least one operation')
    if 'pins' in selected and 'split' not in selected:raise ValueError('Alignment pins require Split oversized models.')
    limits={'nozzle_mm':(.05,3),'layer_mm':(.005,2),'extrusion_width_mm':(.05,5),'wall_lines':(1,20),'xy_pixel_mm':(.001,1),'min_wall_mm':(0,30),'min_feature_mm':(0,30),
      'repair_intensity':(0,1),'smoothing':(0,1),'remesh_resolution':(32,512),'triangles':(4,100_000_000),'detail_strength':(0,1),'hollow_mm':(.2,30),'drain_diameter_mm':(.5,30),
      'scale_percent':(.01,10000),'target_height_mm':(0,5000),'support_radius_mm':(.1,10),'support_spacing_mm':(1,50),'support_gap_mm':(0,2),'overhang_degrees':(5,85),
      'bottom_cut_mm':(.01,30),'floating_fraction':(0,.2),'build_margin_mm':(0,50),'pin_diameter_mm':(1,30),'pin_length_mm':(1,50),'pin_clearance_mm':(.02,2),'threads':(1,os.cpu_count() or 1),'analysis_samples':(100,50000),'max_parts':(1,64)}
    for name,(low,high) in limits.items():
        value=result[name]
        if not isinstance(value,(int,float)) or isinstance(value,bool) or not math.isfinite(value) or not low<=value<=high:raise ValueError(f'{name.replace("_"," ")} must be between {low} and {high}')
    if result['format'] not in {'glb','glb_static','stl','3mf','obj','fbx','ply','blend'}:raise ValueError('Unsupported export format')
    if result['input'] not in {'original','current'}:raise ValueError('Unknown input choice')
    for flag in ['custom_nozzle','drain_holes','cleanup']:
        if not isinstance(result[flag],bool):raise ValueError('Invalid '+flag)
    if printer is not None and not isinstance(printer,dict):raise ValueError('Invalid printer profile')
    build=result.get('custom_build_mm') or (printer or {}).get('build_volume_mm')
    if printer is not None and build is None:raise ValueError('The printer profile is missing its build volume.')
    if build is not None:
        if not isinstance(build,list) or len(build)!=3 or any(not isinstance(x,(int,float)) or isinstance(x,bool) or not math.isfinite(x) or not 10<=x<=10000 for x in build):raise ValueError('Build volume needs three dimensions in millimeters')
        if result['build_margin_mm']*2>=min(build):raise ValueError('The build margin leaves no printable space')
    result['build_volume_mm']=list(build) if build is not None else None
    if printer is None:
        result.update(printer=None,printer_id='',technology=None,effective_wall_mm=result['min_wall_mm'],
                      effective_feature_mm=result['min_feature_mm'],threshold_basis='User-specified thresholds without a printer profile.')
        unavailable={'compatibility':'Choose a printer profile to check compatibility.'}
        if build is None:
            unavailable.update({key:'Set a custom build volume or choose a printer profile.' for key in ('fit','split','pins')})
        if not result['min_wall_mm']:unavailable['thin_walls']='Set a minimum wall thickness in Advanced Settings.'
        if not result['min_feature_mm']:unavailable['fragile']='Set a minimum feature thickness in Advanced Settings.'
        result['skipped_operations']={key:reason for key,reason in unavailable.items() if key in result['operations']}
        result['operations']=[key for key in result['operations'] if key not in unavailable]
        if not result['operations']:raise ValueError('Choose a mesh operation, set the missing thresholds or select a printer profile.')
        return result
    result['skipped_operations']={}
    if printer['technology']=='FDM' and not result['custom_nozzle'] and result['nozzle_mm'] not in printer.get('nozzle_diameters_mm',[]):raise ValueError('This nozzle is not in the profile. Enable a custom nozzle configuration to use modified hardware.')
    result['technology']=printer['technology'];result['printer']=printer
    material_factor={'PLA':1,'PETG':1.1,'ABS':1.2,'ASA':1.2,'TPU':1.4,'Resin':1,'Tough resin':1.1,'Custom':1}.get(result['material'],1)
    if printer['technology']=='FDM':
        width=max(result['nozzle_mm']*.9,result['extrusion_width_mm']);wall=width*result['wall_lines'];feature=max(width,result['layer_mm']*2)*material_factor
    else:wall=max(.6,result['xy_pixel_mm']*6);feature=max(result['xy_pixel_mm']*3,result['layer_mm']*2)*material_factor
    result['effective_wall_mm']=result['min_wall_mm'] or printer.get('minimum_wall_mm') or wall
    result['effective_feature_mm']=result['min_feature_mm'] or printer.get('minimum_feature_mm') or feature
    result['threshold_basis']='User-overridable analysis heuristics using configured process/material. Not manufacturer-certified minimums.'
    return result
