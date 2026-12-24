"""Physical colored solids and print-oriented 3MF/GLB/STL writers.

Color is represented by separate closed volumes, not by a sampled texture.
No printer profile, connection information or machine G-code is emitted.
"""
import json, math, struct, zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from job_control import Cancelled

NS='http://schemas.microsoft.com/3dmanufacturing/core/2015/02'


def slab(mask,width,height,dx,dy,lower,upper,event):
    """Extrude grid regions; split vertices at diagonal-only contacts."""
    vertices=[];faces=[];lookup={}
    def has(x,y):return 0<=x<width and 0<=y<height and mask[y*width+x]
    def vertex(x,y,top,cx,cy):
        around=[has(x-1,y-1),has(x,y-1),has(x,y),has(x-1,y)]
        split=around in ([True,False,True,False],[False,True,False,True])
        key=(x,y,top,(cx,cy) if split else None)
        if key not in lookup:
            lookup[key]=len(vertices)
            z=(upper if top else lower)(x,y)
            vertices.append((x*dx-width*dx/2,height*dy/2-y*dy,z))
        return lookup[key]
    for y in range(height):
        if event.is_set():raise Cancelled()
        for x in range(width):
            if not has(x,y):continue
            corners=[(x,y),(x+1,y),(x+1,y+1),(x,y+1)]
            low=[vertex(a,b,False,x,y) for a,b in corners]
            high=[vertex(a,b,True,x,y) for a,b in corners]
            a,b,c,d=high;faces.extend(((a,c,b),(a,d,c)))
            a,b,c,d=low;faces.extend(((a,b,c),(a,c,d)))
            exposed=[not has(x,y-1),not has(x+1,y),not has(x,y+1),not has(x-1,y)]
            for side,visible in enumerate(exposed):
                if visible:
                    j=(side+1)%4
                    faces.extend(((low[side],high[side],high[j]),(low[side],high[j],low[j])))
    return vertices,faces


def write_3mf(target,parts,palette,name='Colored print'):
    ET.register_namespace('',NS)
    root=ET.Element('{'+NS+'}model',unit='millimeter')
    ET.SubElement(root,'{'+NS+'}metadata',name='Application').text='Creative Studio'
    resources=ET.SubElement(root,'{'+NS+'}resources')
    materials=ET.SubElement(resources,'{'+NS+'}basematerials',id='1')
    for color in palette:ET.SubElement(materials,'{'+NS+'}base',name='Filament '+color,displaycolor=color+'FF')
    config=ET.Element('config');assembly_id=len(parts)+2
    config_object=ET.SubElement(config,'object',id=str(assembly_id))
    ET.SubElement(config_object,'metadata',key='name',value=name)
    ET.SubElement(config_object,'metadata',key='extruder',value='1')
    for index,part in enumerate(parts,2):
        color=part['color'];color_index=palette.index(color)
        obj=ET.SubElement(resources,'{'+NS+'}object',id=str(index),type='model',name=part['name'],pid='1',pindex=str(color_index))
        mesh=ET.SubElement(obj,'{'+NS+'}mesh');verts=ET.SubElement(mesh,'{'+NS+'}vertices');triangles=ET.SubElement(mesh,'{'+NS+'}triangles')
        for x,y,z in part['vertices']:ET.SubElement(verts,'{'+NS+'}vertex',x=f'{x:.7f}',y=f'{y:.7f}',z=f'{z:.7f}')
        for a,b,c in part['faces']:ET.SubElement(triangles,'{'+NS+'}triangle',v1=str(a),v2=str(b),v3=str(c),pid='1',p1=str(color_index),p2=str(color_index),p3=str(color_index))
        item=ET.SubElement(config_object,'part',id=str(index),subtype='normal_part')
        ET.SubElement(item,'metadata',key='name',value=part['name'])
        ET.SubElement(item,'metadata',key='extruder',value=str(color_index+1))
    assembly=ET.SubElement(resources,'{'+NS+'}object',id=str(assembly_id),type='model',name=name)
    components=ET.SubElement(assembly,'{'+NS+'}components')
    for index in range(2,assembly_id):ET.SubElement(components,'{'+NS+'}component',objectid=str(index))
    build=ET.SubElement(root,'{'+NS+'}build');ET.SubElement(build,'{'+NS+'}item',objectid=str(assembly_id))
    payload={
        '3D/3dmodel.model':ET.tostring(root,encoding='utf-8',xml_declaration=True),
        'Metadata/model_settings.config':ET.tostring(config,encoding='utf-8',xml_declaration=True),
        'Metadata/project_settings.config':json.dumps({'filament_colour':palette}),
        '[Content_Types].xml':'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/><Default Extension="config" ContentType="application/xml"/><Override PartName="/Metadata/project_settings.config" ContentType="application/json"/></Types>',
        '_rels/.rels':'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>',
    }
    target=Path(target);temporary=target.with_suffix('.tmp')
    with zipfile.ZipFile(temporary,'w',zipfile.ZIP_DEFLATED) as archive:
        for key,value in payload.items():archive.writestr(key,value)
    temporary.replace(target)


def write_glb(target,parts):
    """GLB uses meters and the same solids/palette as the print file."""
    binary=bytearray();views=[];accessors=[];meshes=[];nodes=[];materials=[]
    def buffer(data):
        while len(binary)%4:binary.append(0)
        start=len(binary);binary.extend(data);views.append({'buffer':0,'byteOffset':start,'byteLength':len(data)})
        return len(views)-1
    for index,part in enumerate(parts):
        positions=[(x/1000,z/1000,-y/1000) for x,y,z in part['vertices']]
        view=buffer(b''.join(struct.pack('<3f',*p) for p in positions))
        position=len(accessors);accessors.append({'bufferView':view,'componentType':5126,'count':len(positions),'type':'VEC3','min':[min(p[c] for p in positions) for c in range(3)],'max':[max(p[c] for p in positions) for c in range(3)]})
        view=buffer(b''.join(struct.pack('<3I',*face) for face in part['faces']))
        indices=len(accessors);accessors.append({'bufferView':view,'componentType':5125,'count':len(part['faces'])*3,'type':'SCALAR'})
        rgb=[int(part['color'][i:i+2],16)/255 for i in (1,3,5)]
        linear=[c/12.92 if c<=.04045 else ((c+.055)/1.055)**2.4 for c in rgb]
        materials.append({'name':part['color'],'pbrMetallicRoughness':{'baseColorFactor':linear+[1],'metallicFactor':0,'roughnessFactor':.65},'doubleSided':False})
        meshes.append({'name':part['name'],'primitives':[{'attributes':{'POSITION':position},'indices':indices,'material':index}]})
        nodes.append({'mesh':index,'name':part['name']})
    doc={'asset':{'version':'2.0','generator':'Creative Studio print solids'},'scene':0,'scenes':[{'nodes':list(range(len(nodes)))}],'nodes':nodes,'meshes':meshes,'materials':materials,'accessors':accessors,'bufferViews':views,'buffers':[{'byteLength':len(binary)}]}
    encoded=json.dumps(doc,separators=(',',':')).encode('utf-8')
    encoded+=b' '*((-len(encoded))%4);binary+=b'\0'*((-len(binary))%4)
    Path(target).write_bytes(struct.pack('<III',0x46546C67,2,12+8+len(encoded)+8+len(binary))+struct.pack('<II',len(encoded),0x4E4F534A)+encoded+struct.pack('<II',len(binary),0x004E4942)+binary)


def stl_bytes(parts):
    total=sum(len(p['faces']) for p in parts);output=bytearray(b'Creative Studio - millimeters'.ljust(80,b'\0')+struct.pack('<I',total))
    for part in parts:
        for face in part['faces']:
            a,b,c=[part['vertices'][i] for i in face]
            u=[b[i]-a[i] for i in range(3)];v=[c[i]-a[i] for i in range(3)]
            normal=[u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]]
            length=math.sqrt(sum(x*x for x in normal)) or 1
            output.extend(struct.pack('<12fH',*[x/length for x in normal],*a,*b,*c,0))
    return bytes(output)


def read_3mf_parts(path, *, studio_only=False):
    with zipfile.ZipFile(path) as archive:
        entry=archive.getinfo('3D/3dmodel.model')
        if studio_only and entry.file_size>128*1024*1024:
            return None
        root=ET.fromstring(archive.read(entry))
    if studio_only:
        tag=lambda name:'{'+NS+'}'+name
        application=root.find(f"{tag('metadata')}[@name='Application']")
        if application is None or application.text!='Creative Studio' or root.get('unit')!='millimeter':
            return None
        if any('transform' in element.attrib for element in root.iter()):
            return None
        objects={obj.get('id'):obj for obj in root.findall(f"{tag('resources')}/{tag('object')}")}
        items=root.findall(f"{tag('build')}/{tag('item')}")
        if len(items)!=1 or items[0].get('objectid') not in objects:
            return None
        assembly=objects[items[0].get('objectid')]
        references=[part.get('objectid') for part in assembly.findall(f"{tag('components')}/{tag('component')}")]
        meshes={ident for ident,obj in objects.items() if obj.find(tag('mesh')) is not None}
        if not meshes or len(references)!=len(meshes) or set(references)!=meshes:
            return None
    palette=[b.attrib['displaycolor'][:7] for b in root.iter('{'+NS+'}base')]
    result=[]
    for obj in root.iter('{'+NS+'}object'):
        mesh=obj.find('{'+NS+'}mesh')
        if mesh is None:continue
        triangles=list(mesh.iter('{'+NS+'}triangle'));index=int(obj.get('pindex',triangles[0].get('p1','0')))
        result.append({'name':obj.get('name','Part'),'color':palette[index],
                       'vertices':[tuple(float(v.get(c)) for c in ('x','y','z')) for v in mesh.iter('{'+NS+'}vertex')],
                       'faces':[tuple(int(t.get(c)) for c in ('v1','v2','v3')) for t in triangles]})
    return result,palette


def add_slicer_mapping(path):
    parts,palette=read_3mf_parts(path)
    write_3mf(path,parts,palette,'Layered color print')
