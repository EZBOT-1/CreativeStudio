"""Dependency-aware local mesh processing. Every selected operation is recorded."""
import bpy,bmesh,sys,json,time,math,subprocess,traceback,hashlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from mathutils import Vector,Matrix
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree
import numpy as np
from blender_landmark_rig import load
from blender_mesh_tools import inspect,welded,export_3mf

class Pipeline:
    def __init__(self,request):
        self.request=request;self.folder=Path(request['folder']);self.o=request['options'];self.selected=set(self.o['operations']);self.meshes=[];self.records={};self.warnings=[];self.started=time.monotonic();self.stages=['Import and inspect','Geometry repair','Surface cleanup','Printer preparation','Validation','Export and report'];self.completed=0;self.kernel_process=None
        self.stage_times={};self.stage_index=None;self.stage_started=time.monotonic()
        self.report={'schema_version':1,'status':'running','original':request['source'],'original_sha256':hashlib.sha256(Path(request['source']).read_bytes()).hexdigest(),'printer':self.o['printer'],'settings':self.o,'operations':self.records,'warnings':self.warnings,'tools':{'Blender':bpy.app.version_string},'exports':[],'stage_seconds':self.stage_times}
        for operation,reason in self.o.get('skipped_operations',{}).items():
            self.record(operation,reason,'skipped');self.warnings.append(reason)
    def progress(self,index,message):
        now=time.monotonic()
        if self.stage_index is not None:self.stage_times[str(self.stage_index)]=round(now-self.stage_started,3)
        self.stage_index=index;self.stage_started=now;calibrated=self.request.get('stage_estimates',{})
        eta=sum(calibrated[str(i)] for i in range(index,len(self.stages))) if all(str(i) in calibrated for i in range(index,len(self.stages))) else None
        p=self.folder/'progress.json';tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps({'message':message,'percent':round(index/len(self.stages)*100),'stages':self.stages,'eta':eta}),encoding='utf-8');tmp.replace(p)
    def record(self,key,detail,status='completed'):
        self.records[key]={'status':status,'detail':detail}
    def kernel(self,obj,operation,**settings):
        identifier=str(obj.as_pointer())+'-'+operation;path=self.folder/(identifier+'.npz');output=self.folder/(identifier+'-out.npz');metadata=self.folder/(identifier+'.json')
        obj.data.calc_loop_triangles();vertices=np.asarray([v.co[:] for v in obj.data.vertices],dtype=np.float64);faces=np.asarray([t.vertices[:] for t in obj.data.loop_triangles],dtype=np.int32)
        np.savez(path,vertices=vertices,faces=faces);request={'input':str(path),'output':str(output),'metadata':str(metadata),'operation':operation,**settings};config=self.folder/(identifier+'-request.json');config.write_text(json.dumps(request),encoding='utf-8')
        if self.kernel_process is None:
            self.kernel_log=(self.folder/'kernel.log').open('a',encoding='utf-8')
            self.kernel_process=subprocess.Popen([self.request['kernel_python'],str(Path(self.request['app'])/'mesh_kernel.py'),'--server'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=self.kernel_log,text=True,encoding='utf-8',bufsize=1,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        self.kernel_process.stdin.write(json.dumps(request)+'\n');self.kernel_process.stdin.flush()
        while True:
            line=self.kernel_process.stdout.readline()
            if not line:raise RuntimeError('Mesh kernel exited unexpectedly; see kernel.log')
            if line.startswith('RESULT:'):
                result=json.loads(line[7:])
                if not result['ok']:raise RuntimeError(operation+': '+result['error'])
                break
        data=np.load(output,allow_pickle=False);return data['vertices'],data['faces'],json.loads(metadata.read_text())
    def replace_mesh(self,obj,vertices,faces):
        original=obj.data;materials=list(original.materials);oldvertices=[v.co.copy() for v in original.vertices];original.calc_loop_triangles();triangles=list(original.loop_triangles)
        old_uv=original.uv_layers.active
        tree=BVHTree.FromPolygons(oldvertices,[tuple(t.vertices) for t in triangles],all_triangles=True) if old_uv else None
        new=bpy.data.meshes.new(obj.name+' processed');new.from_pydata(vertices.tolist(),[],faces.tolist());new.update();obj.data=new
        for material in materials:new.materials.append(material)
        if old_uv and tree:
            from mathutils.geometry import barycentric_transform
            uv=new.uv_layers.new(name=old_uv.name)
            for polygon in new.polygons:
                for loop_index in polygon.loop_indices:
                    point=new.vertices[new.loops[loop_index].vertex_index].co;nearest=tree.find_nearest(point)
                    if nearest[0] is None:continue
                    tri=triangles[nearest[2]];a,b,c=[oldvertices[i] for i in tri.vertices];values=[old_uv.data[i].uv for i in tri.loops]
                    try:mapped=barycentric_transform(nearest[0],a,b,c,*[Vector((v.x,v.y,0)) for v in values]);uv.data[loop_index].uv=mapped.xy
                    except ValueError:pass
        if obj.vertex_groups:
            oldweights=[[(g.group,g.weight) for g in v.groups] for v in original.vertices];kd=KDTree(len(oldvertices))
            for i,v in enumerate(oldvertices):kd.insert(v,i)
            kd.balance()
            for vertex in new.vertices:
                _,index,_=kd.find(vertex.co)
                for group,weight in oldweights[index]:obj.vertex_groups[group].add([vertex.index],weight,'REPLACE')
            self.warnings.append('Skin weights were transferred by nearest vertex after topology repair; review animation deformation.')
    def topology(self,obj,fill=False):
        bm=welded(obj);bmesh.ops.dissolve_degenerate(bm,dist=max(max(obj.dimensions)*1e-9,1e-10),edges=list(bm.edges))
        if fill:
            edges=[e for e in bm.edges if e.is_boundary]
            if edges:bmesh.ops.holes_fill(bm,edges=edges,sides=0)
        if 'normals' in self.selected:
            bmesh.ops.recalc_face_normals(bm,faces=list(bm.faces))
            try:
                if bm.calc_volume(signed=True)<0:bmesh.ops.reverse_faces(bm,faces=list(bm.faces))
            except ValueError:pass
        bmesh.ops.triangulate(bm,faces=list(bm.faces));bm.to_mesh(obj.data);bm.free();obj.data.update()
    def geometry(self):
        keys=self.selected&{'fill_holes','nonmanifold','floating','internal','watertight','normals','intersections'}
        before=inspect(self.meshes);intersections=0;removed={'floating':0,'internal':0};used=False
        for obj in self.meshes:
            if keys:self.topology(obj,'fill_holes' in keys or 'watertight' in keys)
            for key,op in [('floating','components'),('internal','internal')]:
                if key not in keys:continue
                _,_,meta=self.kernel(obj,op,fraction=self.o['floating_fraction']);remove=meta['remove_faces'];removed[key]+=len(remove)
                if remove:
                    bm=bmesh.new();bm.from_mesh(obj.data);bm.faces.ensure_lookup_table();bmesh.ops.delete(bm,geom=[bm.faces[i] for i in remove],context='FACES');loose=[v for v in bm.verts if not v.link_faces]
                    if loose:bmesh.ops.delete(bm,geom=loose,context='VERTS')
                    bm.to_mesh(obj.data);bm.free()
            n=0
            if 'intersections' in keys:_,_,meta=self.kernel(obj,'intersections');n=meta['intersecting_faces'];intersections+=n
            check=inspect([obj]);broken=('nonmanifold' in keys and check['nonmanifold_edges']>0) or ('watertight' in keys and check['boundary_edges']>0)
            if n or broken:
                vertices,faces,meta=self.kernel(obj,'repair',fill=bool(keys&{'fill_holes','watertight'}),intensity=self.o['repair_intensity']);self.replace_mesh(obj,vertices,faces);used=True
        after=inspect(self.meshes)
        for key in keys:
            if key in removed:detail=f'Removed {removed[key]} triangles from qualifying disconnected components.'
            elif key=='intersections':detail=f'PyMeshLab detected {intersections} intersecting faces. '+('MeshFix repair executed.' if intersections else 'No self-intersections detected in this pass.')
            elif key=='watertight':detail='Watertight topology after repair: '+str(after['watertight_topology'])
            else:detail=f'Blender topology pass completed; boundaries {before["boundary_edges"]} → {after["boundary_edges"]}, non-manifold edges {before["nonmanifold_edges"]} → {after["nonmanifold_edges"]}.'+(' MeshFix was used once per defective mesh.' if used else '')
            self.record(key,detail,'warning' if key=='watertight' and not after['watertight_topology'] else 'completed')
        if not after['watertight_topology'] and keys&{'nonmanifold','watertight'}:self.warnings.append('Repair did not produce fully watertight topology. Review unresolved edges.')
    def smooth(self,obj,strength,passes):
        bm=bmesh.new();bm.from_mesh(obj.data);bm.verts.ensure_lookup_table();preserve='detail' in self.selected
        weights={v:1-min(1,max((e.calc_face_angle(0) for e in v.link_edges),default=0)/math.radians(65))*self.o['detail_strength'] if preserve else 1 for v in bm.verts}
        for _ in range(passes):
            for factor in [strength,-strength*1.02]:
                updates={v:v.co+factor*weights[v]*(sum((e.other_vert(v).co for e in v.link_edges),Vector())/len(v.link_edges)-v.co) for v in bm.verts if v.link_edges and not v.is_boundary}
                for v,p in updates.items():v.co=p
        bm.to_mesh(obj.data);bm.free()
    def surfaces(self):
        keys=self.selected&{'smooth','detail','remesh','decimate','retopo','denoise','consistent'}
        if 'detail' in keys:self.record('detail','Curvature protection is active during smoothing; MeshFix repairs reproject UVs. Voxel remesh/retopology may still lose texture details.')
        for obj in self.meshes:
            bpy.context.view_layer.objects.active=obj;obj.select_set(True)
            if 'remesh' in keys:
                modifier=obj.modifiers.new('Post Processing voxel remesh','REMESH');modifier.mode='VOXEL';modifier.voxel_size=max(obj.dimensions)/int(self.o['remesh_resolution']);modifier.use_smooth_shade=True
                bpy.ops.object.modifier_apply(modifier=modifier.name)
                self.warnings.append('Voxel remeshing replaces topology and may merge nearby surfaces or lose UV details.')
            if 'retopo' in keys:
                bpy.ops.object.select_all(action='DESELECT');obj.select_set(True);bpy.context.view_layer.objects.active=obj
                current=sum(max(0,len(p.vertices)-2) for p in obj.data.polygons)
                bpy.ops.object.quadriflow_remesh(target_faces=max(4,min(current//2,int(self.o['triangles'])//max(1,len(self.meshes))//2)),use_mesh_symmetry=False,use_preserve_sharp='detail' in keys,use_preserve_boundary=True)
                if not obj.data.polygons:raise RuntimeError('QuadriFlow produced no faces')
                self.warnings.append('QuadriFlow changes topology. Review texture mapping and deformation.')
            if keys&{'smooth','denoise','consistent'}:self.smooth(obj,self.o['smoothing']*.4,3 if 'denoise' in keys else 2)
        if 'decimate' in keys:
            total=sum(max(0,len(p.vertices)-2) for obj in self.meshes for p in obj.data.polygons)
            ratio=min(1,int(self.o['triangles'])/max(total,1))
            if ratio<1:
                for obj in self.meshes:
                    bpy.context.view_layer.objects.active=obj
                    obj.select_set(True)
                    modifier=obj.modifiers.new('Post Processing decimation','DECIMATE')
                    modifier.ratio=ratio
                    modifier.use_collapse_triangulate=True
                    bpy.ops.object.modifier_apply(modifier=modifier.name)
        for key in keys-{'detail'}:self.record(key,('Blender QuadriFlow' if key=='retopo' else 'Blender voxel remesh' if key=='remesh' else 'Blender decimation' if key=='decimate' else 'Detail-aware surface smoothing')+' executed. Actual result has '+str(inspect(self.meshes)['triangles'])+' triangles.')
    def points(self):return [obj.matrix_world@v.co for obj in self.meshes for v in obj.data.vertices]
    def bounds(self):
        points=self.points()
        if not points:raise RuntimeError('Processing left an empty model')
        return Vector([min(p[i] for p in points) for i in range(3)]),Vector([max(p[i] for p in points) for i in range(3)])
    def transform(self,matrix):
        for obj in self.meshes:obj.matrix_world=matrix@obj.matrix_world
        bpy.context.view_layer.update()
    def scale(self):
        low,high=self.bounds();factor=self.o['scale_percent']/100
        if self.o['target_height_mm']>0:factor=self.o['target_height_mm']/1000/max((high-low).z,1e-12)
        if abs(factor-1)>1e-8:self.transform(Matrix.Scale(factor,4));self.report['applied_scale']=factor
    def orient(self):
        points=self.points();sample=points[::max(1,len(points)//2000)];best=None
        build=Vector(self.o['build_volume_mm'])/1000 if self.o['build_volume_mm'] else None
        for axis in ['X','Y','Z']:
            for angle in [0,math.pi/2,math.pi,3*math.pi/2]:
                rotation=Matrix.Rotation(angle,4,axis)
                if self.o['technology'] not in {None,'FDM'}:rotation=Matrix.Rotation(math.pi/4,4,'X')@rotation
                rotated=[rotation@p for p in sample];low=Vector([min(p[i] for p in rotated) for i in range(3)]);high=Vector([max(p[i] for p in rotated) for i in range(3)]);size=high-low
                fit=max(size[i]/build[i] for i in range(3)) if build is not None else 0
                footprint=max(size.x*size.y,1e-12);score=max(0,fit-1)*1000+size.z/math.sqrt(footprint)
                if best is None or score<best[0]:best=(score,rotation)
        self.transform(best[1]);low,high=self.bounds();self.transform(Matrix.Translation(Vector((-(low.x+high.x)/2,-(low.y+high.y)/2,-low.z))))
        self.record('orient','Compared 12 rotations for low height and broad footprint'+(' within the build volume.' if build is not None else '.'))
    def thickness(self,repair=False):
        wall=self.o['effective_wall_mm']/1000;feature=self.o['effective_feature_mm']/1000;values=[];thin=0;fragile=0;moved=0
        budget=max(100,int(self.o['analysis_samples'])//max(1,len(self.meshes)))
        for obj in self.meshes:
            vertices=[obj.matrix_world@v.co for v in obj.data.vertices];faces=[p.vertices[:] for p in obj.data.polygons];tree=BVHTree.FromPolygons(vertices,faces,all_triangles=False);changes={};normal_matrix=obj.matrix_world.to_3x3().inverted().transposed();epsilon=max(max(obj.dimensions)*1e-7,1e-8)
            step=max(1,len(obj.data.polygons)//budget)
            for face in list(obj.data.polygons)[::step]:
                center=obj.matrix_world@face.center;normal=(normal_matrix@face.normal).normalized();hit=tree.ray_cast(center-normal*epsilon,-normal,max(wall,feature)*20)
                if hit[0] is None:continue
                distance=(hit[0]-center).length
                if distance<=epsilon*3:continue
                values.append(distance*1000)
                if distance<feature:fragile+=1
                if distance<wall:
                    thin+=1
                    if repair:
                        delta=normal*min((wall-distance)*.55,wall*.4)
                        for vertex in face.vertices:changes[vertex]=changes.get(vertex,Vector())+delta
            if repair:
                inverse=obj.matrix_world.to_3x3().inverted()
                for index,delta in changes.items():
                    if delta.length>wall*.4:delta=delta.normalized()*wall*.4
                    obj.data.vertices[index].co+=inverse@delta;moved+=1
                obj.data.update()
        return {'sampled_rays_with_opposite_surface':len(values),'thin_samples':thin,'fragile_samples':fragile,'minimum_sampled_mm':min(values) if values else None,'moved_vertices':moved,'method':'Sampled inward face-normal rays. Surface sampling cannot prove a global minimum thickness.'}
    def overhangs(self):
        low,high=self.bounds();angle=math.radians(self.o['overhang_degrees']);threshold=-math.cos(angle);area=0;faces=0
        for obj in self.meshes:
            matrix=obj.matrix_world.to_3x3().inverted().transposed()
            for face in obj.data.polygons:
                center=obj.matrix_world@face.center;normal=(matrix@face.normal).normalized()
                if normal.z<threshold and center.z>low.z+max(.001,self.o['layer_mm']*.002):faces+=1;area+=face.area*obj.matrix_world.to_scale().length_squared/3*1e6
        return {'potential_support_faces':faces,'estimated_surface_mm2':area,'method':'Downward surface-normal threshold, excluding the base. Bridges, layer islands and actual support contacts require slicer review.'}
    def boolean(self,obj,cutter,operation):
        bpy.context.view_layer.objects.active=obj;modifier=obj.modifiers.new('Post Processing '+operation,'BOOLEAN');modifier.operation=operation;modifier.solver='EXACT';modifier.object=cutter;bpy.ops.object.modifier_apply(modifier=modifier.name);bpy.data.objects.remove(cutter,do_unlink=True)
    def bottom(self):
        low,high=self.bounds();height=(high-low).z;cut=self.o['bottom_cut_mm']/1000
        if cut>height*.1:raise ValueError('Bottom cut exceeds 10% of model height; reduce the cut depth.')
        for obj in self.meshes:
            inverse=obj.matrix_world.inverted();point=inverse@Vector((0,0,low.z+cut));normal=obj.matrix_world.to_3x3().transposed()@Vector((0,0,1));bm=bmesh.new();bm.from_mesh(obj.data)
            result=bmesh.ops.bisect_plane(bm,geom=list(bm.verts)+list(bm.edges)+list(bm.faces),plane_co=point,plane_no=normal,clear_inner=True,clear_outer=False,dist=1e-8)
            boundary=[e for e in bm.edges if e.is_boundary]
            if boundary:bmesh.ops.holes_fill(bm,edges=boundary,sides=0)
            bm.to_mesh(obj.data);bm.free()
        low,_=self.bounds();self.transform(Matrix.Translation((0,0,-low.z)));self.record('flat_bottom','Bottom cut and capped by '+str(self.o['bottom_cut_mm'])+' mm.')
    def hollow(self):
        for obj in self.meshes:
            bpy.context.view_layer.objects.active=obj;modifier=obj.modifiers.new('Post Processing shell','SOLIDIFY');modifier.thickness=self.o['hollow_mm']/1000;modifier.offset=-1;modifier.use_even_offset=True;bpy.ops.object.modifier_apply(modifier=modifier.name)
        self.record('hollow','Created an inward shell with '+str(self.o['hollow_mm'])+' mm configured thickness. Validate thickness and cavity drainage in the slicer.')
        if self.o['drain_holes']:
            low,high=self.bounds();radius=self.o['drain_diameter_mm']/2000
            for obj in self.meshes:
                for sign in [-1,1]:
                    point=((low.x+high.x)/2+sign*(high.x-low.x)*.18,(low.y+high.y)/2,low.z)
                    bpy.ops.mesh.primitive_cylinder_add(vertices=24,radius=radius,depth=self.o['hollow_mm']/1000*5,location=point);self.boolean(obj,bpy.context.object,'DIFFERENCE')
            self.warnings.append('Two bottom drain-hole cuts were attempted per shell. Inspect that they intersect the intended cavity; drainage is not guaranteed.')
    def supports(self):
        low,high=self.bounds();spacing=self.o['support_spacing_mm']/1000;radius=self.o['support_radius_mm']/1000;gap=self.o['support_gap_mm']/1000;placed=set();supports=[]
        for obj in list(self.meshes):
            matrix=obj.matrix_world.to_3x3().inverted().transposed()
            for face in obj.data.polygons:
                normal=(matrix@face.normal).normalized();p=obj.matrix_world@face.center
                if normal.z>-.6 or p.z<=low.z+.002:continue
                key=(round(p.x/spacing),round(p.y/spacing))
                if key in placed:continue
                placed.add(key);height=p.z-low.z-gap
                if height<=0:continue
                bpy.ops.mesh.primitive_cone_add(vertices=16,radius1=radius,radius2=radius*.35 if self.o['technology'] not in {None,'FDM'} else radius,depth=height,location=(p.x,p.y,low.z+height/2));support=bpy.context.object;support.name='Generated support';supports.append(support)
                if len(supports)>=200:break
            if len(supports)>=200:break
        self.meshes+=supports;self.record('supports',f'Generated {len(supports)} simple vertical support parts. These are geometry previews, not optimized slicer supports.');self.warnings.append('Review support placement, contacts, removability and bridges in a slicer. Generated columns may intersect the model.')
    def split(self):
        low,high=self.bounds();build=(Vector(self.o['build_volume_mm'])-Vector((self.o['build_margin_mm']*2,)*3))/1000;size=high-low;counts=[max(1,math.ceil(size[i]/build[i])) for i in range(3)]
        total=math.prod(counts)
        if total>int(self.o['max_parts']):raise ValueError(f'Splitting needs {total} cells, above the configured part limit. Scale the model first.')
        if total==1:self.record('split','The model fits the configured build envelope; no split was needed.');return
        originals=list(self.meshes);parts=[]
        for x in range(counts[0]):
            for y in range(counts[1]):
                for z in range(counts[2]):
                    corner=low+Vector((x*build.x,y*build.y,z*build.z));end=Vector([min(high[i]+1e-7,corner[i]+build[i]) for i in range(3)])
                    for original in originals:
                        copy=original.copy();copy.data=original.data.copy();bpy.context.collection.objects.link(copy)
                        bpy.ops.mesh.primitive_cube_add(size=1,location=(corner+end)/2);cutter=bpy.context.object;cutter.dimensions=end-corner;bpy.context.view_layer.objects.active=cutter;bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
                        self.boolean(copy,cutter,'INTERSECT')
                        if copy.data.polygons:copy.name='Print part '+str(len(parts)+1);parts.append(copy)
                        else:bpy.data.objects.remove(copy,do_unlink=True)
        for original in originals:bpy.data.objects.remove(original,do_unlink=True)
        self.meshes=parts;self.report['split_parts']=len(parts);self.record('split',f'Created {len(parts)} build-volume pieces. Per-part exports are included. Arrange them separately in the slicer.')
        if 'pins' in self.selected:self.pins()
    def pins(self):
        # Choose pairs of genuinely coincident planar cut faces; do not place
        # arbitrary pins inside the bounding box where the model may be empty.
        made=0;radius=self.o['pin_diameter_mm']/2000;length=self.o['pin_length_mm']/1000;clearance=self.o['pin_clearance_mm']/1000
        for i,a in enumerate(self.meshes):
            for b in self.meshes[i+1:]:
                candidate=None
                for face in a.data.polygons:
                    if face.area<math.pi*radius*radius*4:continue
                    p=a.matrix_world@face.center;n=(a.matrix_world.to_3x3().inverted().transposed()@face.normal).normalized()
                    hit=b.closest_point_on_mesh(b.matrix_world.inverted()@(p+n*1e-7))
                    if hit[0] and (b.matrix_world@hit[1]-p).length<1e-5:candidate=(p,n);break
                if not candidate:continue
                p,n=candidate;rotation=n.to_track_quat('Z','Y').to_euler()
                bpy.ops.mesh.primitive_cylinder_add(vertices=24,radius=radius,depth=length,location=p,rotation=rotation);self.boolean(a,bpy.context.object,'UNION')
                bpy.ops.mesh.primitive_cylinder_add(vertices=24,radius=radius+clearance,depth=length+clearance*2,location=p,rotation=rotation);self.boolean(b,bpy.context.object,'DIFFERENCE');made+=1
                if made>=32:break
        self.record('pins',f'Created {made} mating pin/socket pairs on verified shared cut surfaces.');
        if not made:self.warnings.append('No suitable planar split interface was large enough for the configured connectors. No pins were created.');self.records['pins']['status']='warning'
    def printing(self):
        self.scale()
        if 'orient' in self.selected:self.orient()
        if 'fit' in self.selected:
            low,high=self.bounds();available=Vector(self.o['build_volume_mm'])-Vector((self.o['build_margin_mm']*2,)*3);factor=min(1,min(available[i]/max((high-low)[i]*1000,1e-8) for i in range(3)));self.transform(Matrix.Scale(factor,4));self.record('fit','Applied uniform scale factor '+str(round(factor,5)))
        if 'flat_bottom' in self.selected:self.bottom()
        if 'thin_walls' in self.selected:
            initial=self.thickness(True);after=self.thickness(False);self.report['thin_walls']={'before':initial,'after':after};self.record('thin_walls',f'Expanded {initial["moved_vertices"]} vertices near sampled thin areas; {after["thin_samples"]} sampled thin areas remain.','warning' if after['thin_samples'] else 'completed')
            if after['thin_samples']:self.warnings.append('Thin-wall repair left sampled areas below the configured threshold.')
        if 'hollow' in self.selected:self.hollow()
        if 'split' in self.selected:self.split()
        if 'pins' in self.selected and 'pins' not in self.records:self.record('pins','No split was required, so there are no split interfaces for connectors.','warning');self.warnings.append('Connectors were requested but the model did not need splitting.')
        if 'supports' in self.selected:self.supports()
    def validate(self):
        topology=inspect(self.meshes);low,high=self.bounds();dimensions=[round(x*1000,3) for x in high-low];self.report.update(after=topology,dimensions_mm=dimensions)
        for key in self.selected&{'integrity','printability','compatibility','report'}:self.record(key,'Validation/report completed; review individual checks and warnings.')
        if not topology['watertight_topology']:self.warnings.append('The processed mesh is not fully watertight.')
        if 'intersections' in self.selected:
            remaining=sum(self.kernel(obj,'intersections')[2]['intersecting_faces'] for obj in self.meshes);self.report['remaining_intersecting_faces']=remaining
            if remaining:self.warnings.append(f'{remaining} faces still intersect after processing.');self.records['intersections']['status']='warning'
        if self.selected&{'fragile','printability'} and (self.o['effective_wall_mm'] or self.o['effective_feature_mm']):
            result=self.thickness();self.report['feature_analysis']=result
            if 'fragile' in self.selected:self.record('fragile',f'{result["fragile_samples"]} sampled potential fragile features found.','warning' if result['fragile_samples'] else 'completed')
            if result['fragile_samples']:self.warnings.append('Potentially fragile features were found by sampled thickness rays.')
        if self.selected&{'overhangs','printability'}:
            result=self.overhangs();self.report['overhang_analysis']=result
            if 'overhangs' in self.selected:self.record('overhangs',str(result['potential_support_faces'])+' potentially unsupported downward faces identified.','warning' if result['potential_support_faces'] else 'completed')
            if result['potential_support_faces']:self.warnings.append('Potential overhangs require support/bridge review in the slicer.')
        build=self.o['build_volume_mm']
        fit=all(dimensions[i]<=build[i]-2*self.o['build_margin_mm']+.05 for i in range(3)) if build else None
        self.report['fits_build_envelope']=fit
        if 'printability' in self.selected and self.o['technology'] in (None,'FDM'):
            from fdm_orientation import compare,text_summary
            orientation=compare(self.meshes,build_mm=build,margin_mm=self.o['build_margin_mm'],
                angle_degrees=self.o['overhang_degrees'],layer_mm=self.o['layer_mm'],
                topology_ok=bool(topology['watertight_topology'] and not topology['degenerate_faces']))
            orientation['summary']=text_summary(orientation)
            self.report['fdm_orientation']=orientation
        if fit is False and 'split' not in self.selected:self.warnings.append('The model exceeds the configured build volume or safety margin.')
        printer=self.o['printer'] or {}
        if printer.get('bed_polygon_mm') or any(x!='0x0' for x in printer.get('bed_exclusions',[])):
            self.warnings.append('Compatibility uses the rectangular build envelope. Review non-rectangular bed boundaries and excluded zones in the selected slicer.')
        self.report['printability']='Review required' if self.warnings else 'Geometry checks passed; slicer and process review still required'
        self.warnings.append('Printability is not guaranteed by mesh validation. Check slicing, exposure/extrusion, material, supports and final dimensions.')
    def export(self):
        preview=self.folder/(Path(self.request['source']).stem.replace('-original','')+'-processed.glb');bpy.ops.export_scene.gltf(filepath=str(preview),export_format='GLB',export_skins=True);self.report['preview']=str(preview)
        if 'export' not in self.selected:return
        fmt=self.o['format'];destination=preview.with_name(preview.stem+'-no rig.glb') if fmt=='glb_static' else preview.with_suffix('.'+fmt)
        def save(path,only=None):
            bpy.ops.object.select_all(action='DESELECT')
            for obj in only or self.meshes:obj.select_set(True)
            if fmt=='3mf':self.report.setdefault('print_exports',[]).append(export_3mf(only or self.meshes,str(path)))
            elif fmt=='stl':
                from blender_mesh_tools import print_scale
                scale=print_scale(only or self.meshes);bpy.ops.wm.stl_export(filepath=str(path),export_selected_objects=True,global_scale=1000*scale);self.report.setdefault('print_exports',[]).append({'max_dimension_mm':200,'scale_applied':scale})
            elif fmt=='obj':bpy.ops.wm.obj_export(filepath=str(path),export_selected_objects=True,export_materials=False)
            elif fmt=='ply':bpy.ops.wm.ply_export(filepath=str(path),export_selected_objects=True)
            elif fmt=='fbx':bpy.ops.export_scene.fbx(filepath=str(path),use_selection=True,add_leaf_bones=False,path_mode='COPY',embed_textures=True)
            elif fmt=='blend':bpy.ops.wm.save_as_mainfile(filepath=str(path))
            elif fmt in {'glb','glb_static'}:
                if fmt=='glb_static':
                    from blender_mesh_tools import strip_rig
                    strip_rig(only or self.meshes)
                bpy.ops.export_scene.gltf(filepath=str(path),export_format='GLB',use_selection=bool(only),export_skins=fmt!='glb_static',export_animations=fmt!='glb_static')
        if destination!=preview:save(destination)
        self.report['exports'].append(str(destination))
        if self.report.get('split_parts'):
            for i,obj in enumerate(self.meshes):
                path=self.folder/(f'part-{i+1:03d}.'+('glb' if fmt=='glb_static' else fmt));save(path,[obj]);self.report['exports'].append(str(path))
        self.record('export','Exported actual '+fmt.upper()+' geometry files; printer-ready G-code/resin jobs must be made in a compatible slicer.')
    def run(self):
        try:
            self.progress(0,self.stages[0]);self.meshes=load(self.request['source']);self.report['before']=inspect(self.meshes)
            self.progress(1,self.stages[1]);self.geometry()
            self.progress(2,self.stages[2]);self.surfaces()
            self.progress(3,self.stages[3]);self.printing()
            self.progress(4,self.stages[4]);self.validate()
            self.progress(5,self.stages[5]);self.export()
            missing=self.selected-self.records.keys()
            if missing:raise RuntimeError('Selected operations were not executed: '+', '.join(sorted(missing)))
            self.report.update(status='completed_with_warnings' if self.warnings else 'completed',elapsed_seconds=time.monotonic()-self.started)
            self.progress(6,'Processed copy ready.')
        except Exception as error:
            self.report.update(status='failed',error=str(error),traceback=traceback.format_exc());raise
        finally:
            if self.kernel_process is not None:
                self.kernel_process.stdin.close()
                try:self.kernel_process.wait(timeout=3)
                except subprocess.TimeoutExpired:self.kernel_process.terminate();self.kernel_process.wait(timeout=3)
                self.kernel_log.close()
            (self.folder/'report.json').write_text(json.dumps(self.report,indent=2),encoding='utf-8')
            if 'report' in self.selected:
                lines=['Post Processing report',self.report.get('status',''),'',*self.warnings,'','Operations:']+[f'{k}: {v["status"]} — {v["detail"]}' for k,v in self.records.items()]
                if orientation:=self.report.get('fdm_orientation'):
                    lines.extend(['','FDM orientation comparison (no rotation applied):',*orientation['summary']])
                (self.folder/'printability-report.txt').write_text('\n'.join(lines),encoding='utf-8')
            if self.o['cleanup']:
                for file in self.folder.iterdir():
                    if file.name[0].isdigit() and file.suffix in {'.npz','.json'} and file.is_file():file.unlink()
if __name__=='__main__':Pipeline(json.loads(Path(sys.argv[sys.argv.index('--')+1]).read_text(encoding='utf-8'))).run()
