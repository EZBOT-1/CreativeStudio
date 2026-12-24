"""Read-only, axis-aligned FDM orientation comparison on actual mesh triangles."""
import itertools
import math
import numpy as np

MAX_TRIANGLES = 1_000_000
AXES = 'XYZ'


def axis_name(axis,sign):
    return ('+' if sign>0 else '-') + AXES[axis]


def compare(meshes, *, build_mm=None, margin_mm=0, angle_degrees=45, layer_mm=.2,
            topology_ok=True):
    """Compare the current orientation and 23 exact right-handed quarter-turn alternatives.

    Triangles use original object geometry and world transforms. No geometry,
    normals, object transforms, scale, printer settings or files are changed.
    """
    meshes = list(meshes)
    for obj in meshes:
        obj.data.calc_loop_triangles()
    triangle_count = sum(len(obj.data.loop_triangles) for obj in meshes)
    checked = {'triangle_count':triangle_count,'modified_mesh':False}
    if not 0 < triangle_count <= MAX_TRIANGLES:
        return {**checked,'status':'not-analyzed','reason':'Orientation analysis requires 1 to 1,000,000 triangles.'}
    low = np.full(3,np.inf)
    high = np.full(3,-np.inf)
    cache = []
    for obj in meshes:
        transform = np.asarray([list(row) for row in obj.matrix_world],dtype=np.float64)
        determinant = np.linalg.det(transform[:3,:3])
        if not np.isfinite(transform).all() or abs(determinant)<1e-15:
            return {**checked,'status':'not-analyzed','reason':'A mesh has a non-finite or singular world transform.'}
        verts = np.empty(len(obj.data.vertices)*3,dtype=np.float32)
        obj.data.vertices.foreach_get('co',verts)
        world = verts.reshape(-1,3) @ transform[:3,:3].T + transform[:3,3]
        if not len(world):
            continue
        if not np.isfinite(world).all():
            return {**checked,'status':'not-analyzed','reason':'Model includes non-finite vertex coordinates.'}
        low = np.minimum(low,world.min(axis=0))
        high = np.maximum(high,world.max(axis=0))
        faces = np.empty(len(obj.data.loop_triangles)*3,dtype=np.int32)
        obj.data.loop_triangles.foreach_get('vertices',faces)
        cache.append((world,faces.reshape(-1,3),math.copysign(1,determinant)))
    total_area = 0.0
    measures = {(axis,sign):[0.0,0.0] for axis in range(3) for sign in (-1,1)}
    theta = math.cos(math.radians(angle_degrees))
    # A base triangle has all of its vertices within half a layer of the bed.
    tolerance = min(layer_mm * .5, .25)/1000
    for world,faces,winding in cache:
        for start in range(0,len(faces),50_000):
            xyz = world[faces[start:start+50_000]]
            cross = np.cross(xyz[:,1]-xyz[:,0],xyz[:,2]-xyz[:,0])*winding
            twice_area = np.linalg.norm(cross,axis=1)
            physical_area = twice_area*.5*1e6
            total_area += float(physical_area.sum())
            for axis in range(3):
                heights = xyz[:,:,axis]
                for sign in (-1,1):
                    gap = heights-low[axis] if sign>0 else high[axis]-heights
                    is_bed_face = gap.max(axis=1)<=tolerance
                    downward = cross[:,axis]*sign < -theta*twice_area
                    target = measures[(axis,sign)]
                    target[0] += float(physical_area[downward & ~is_bed_face].sum())
                    target[1] += float(physical_area[downward & is_bed_face].sum())
    if total_area <= 0:
        return {**checked,'status':'not-analyzed','reason':'Mesh has no nonzero triangle surface area.'}
    sizes = (high-low)*1000
    candidates = []
    for perm in itertools.permutations(range(3)):
        parity = (-1)**sum(perm[i]>perm[j] for i in range(3) for j in range(i+1,3))
        for signs in itertools.product((1,-1),repeat=3):
            if signs[0]*signs[1]*signs[2]*parity!=1:
                continue
            xyz = sizes[list(perm)]
            area,contact = measures[(perm[2],signs[2])]
            fit = bool(np.all(xyz+2*margin_mm<=np.asarray(build_mm)+1e-6)) if build_mm is not None else None
            axes = [axis_name(axis,sign) for axis,sign in zip(perm,signs)]
            current = (perm == (0,1,2) and signs == (1,1,1))
            row = {'printer_axes_from_model':axes,'current':current,'dimensions_mm':[round(float(v),3) for v in xyz],
                   'potential_overhang_mm2':round(area,2),'potential_overhang_percent':round(100*area/total_area,3),
                   'base_contact_mm2':round(contact,2),'fits_rectangular_envelope':fit}
            candidates.append((row,(area,-contact,float(xyz[2]),not current,axes)))
    current = next(row for row,_ in candidates if row['current'])
    good = [record for record in candidates if record[0]['fits_rectangular_envelope'] is not False]
    recommended = min(good,key=lambda item:item[1])[0] if good and topology_ok else None
    if not topology_ok:
        reason='No orientation recommendation: mesh topology needs review.'
    elif not good:
        reason='No tested orientation fits the selected rectangular build envelope.'
    else:
        reason=None
    return {**checked,'status':'analyzed','current':current,'suggested':recommended,'candidate_count':len(candidates),
            'reason':reason,'angle_degrees':angle_degrees,
            'method':'24 axis-aligned rotations; prioritize rectangular fit, lower downward surface area off the bed, larger bed contact, then lower height. No rotation was applied.',
            'limits':'A surface-normal estimate, not slicer supports. It does not test bridges, stability, bed exclusions, wall thickness, nozzle clearance or printing success.'}


def text_summary(report):
    if report['status']!='analyzed':
        return [report['reason']]
    lines=[report['method']]
    for name,key in [('Current','current'),('Suggested starting point','suggested')]:
        row=report[key]
        if row is None:
            continue
        fit={True:'fits rectangular envelope',False:'exceeds rectangular envelope',None:'no printer envelope selected'}[row['fits_rectangular_envelope']]
        lines.append(f"{name}: model axes {', '.join(row['printer_axes_from_model'])} become printer X, Y, Z; "
                     f"{' × '.join(str(v) for v in row['dimensions_mm'])} mm; "
                     f"{row['potential_overhang_mm2']:g} mm² estimated off-bed overhang; {fit}.")
    if report['reason']:
        lines.append(report['reason'])
    lines.append(report['limits'])
    return lines

