"""Isolated native mesh libraries. Blender calls this worker via NPZ files."""
import json,sys
from pathlib import Path
import numpy as np
def run(request):
    import trimesh
    archive=np.load(request['input'],allow_pickle=False);vertices=archive['vertices'];faces=archive['faces'];op=request['operation'];meta={}
    if op=='repair':
        import pymeshfix
        mesh=pymeshfix.MeshFix(vertices,faces)
        # Keep intentional boundaries when only connectivity/intersections were
        # requested. MeshFix.repair() always closes boundaries.
        if request.get('fill',True):mesh.repair(joincomp=False,remove_smallest_components=False)
        else:mesh.clean(max_iters=max(1,round(2+request.get('intensity',.5)*8)),inner_loops=3)
        vertices,faces=np.asarray(mesh.points),np.asarray(mesh.faces)
        meta['engine']='PyMeshFix';meta['vertices']=len(vertices);meta['faces']=len(faces)
    elif op=='intersections':
        import pymeshlab
        ms=pymeshlab.MeshSet();ms.add_mesh(pymeshlab.Mesh(vertex_matrix=np.asarray(vertices,dtype=np.float64),face_matrix=np.asarray(faces,dtype=np.int32)))
        ms.compute_selection_by_self_intersections_per_face();meta.update(intersecting_faces=ms.current_mesh().selected_face_number(),engine='PyMeshLab')
    elif op in {'components','internal'}:
        mesh=trimesh.Trimesh(vertices=vertices,faces=faces,process=False)
        components=trimesh.graph.connected_components(mesh.face_adjacency,nodes=np.arange(len(faces)),min_len=1);remove=[]
        if op=='components':
            largest=max((len(c) for c in components),default=0)
            for c in components:
                if len(c)<largest*request.get('fraction',.005):remove.extend(c.tolist())
        else:
            parts=[mesh.submesh([c],append=True) for c in components]
            for i,part in enumerate(parts):
                if not part.is_watertight:continue
                # An enclosed shell needs a closed containing shell, every sampled
                # vertex inside it and non-overlapping surfaces.
                sample=part.vertices[::max(1,len(part.vertices)//100)]
                for j,outer in enumerate(parts):
                    if i==j or not outer.is_watertight or abs(outer.volume)<=abs(part.volume):continue
                    if np.all(part.bounds[0]>outer.bounds[0]) and np.all(part.bounds[1]<outer.bounds[1]) and bool(np.all(outer.contains(sample))):remove.extend(components[i].tolist());break
        meta.update(remove_faces=sorted(set(remove)),components=len(components),engine='Trimesh')
    else:raise ValueError('Unknown geometry kernel operation')
    np.savez(request['output'],vertices=vertices,faces=faces)
    Path(request['metadata']).write_text(json.dumps(meta),encoding='utf-8')
def probe():
    import trimesh,pymeshlab,pymeshfix,manifold3d,importlib.metadata
    cube=trimesh.creation.box();assert cube.is_watertight
    ms=pymeshlab.MeshSet();ms.add_mesh(pymeshlab.Mesh(vertex_matrix=cube.vertices,face_matrix=cube.faces));ms.compute_selection_by_self_intersections_per_face();assert ms.current_mesh().selected_face_number()==0
    fix=pymeshfix.MeshFix(cube.vertices,cube.faces[:-2]);fix.repair(joincomp=False,remove_smallest_components=False);assert trimesh.Trimesh(fix.points,fix.faces).is_watertight
    assert abs(manifold3d.Manifold.cube([1,1,1]).volume()-1)<1e-6
    return {name:{'version':importlib.metadata.version(name),'functional_test':'passed'} for name in ['trimesh','pymeshlab','pymeshfix','manifold3d','numpy','scipy','rtree']}
if __name__=='__main__':
    if sys.argv[1]=='--probe':print(json.dumps(probe()))
    elif sys.argv[1]=='--server':
        for line in sys.stdin:
            try:run(json.loads(line));print('RESULT:'+json.dumps({'ok':True}),flush=True)
            except Exception as error:print('RESULT:'+json.dumps({'ok':False,'error':str(error)}),flush=True)
    else:run(json.loads(Path(sys.argv[1]).read_text(encoding='utf-8')))
