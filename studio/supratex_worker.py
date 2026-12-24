"""Run WanGP's documented mesh postprocessor in its own Python environment."""
import json
import math
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory


def observe_completion(completion, report):
    """Forward WanGP's real sampler callback unchanged while reporting completed iterations."""
    sample=completion.sample
    def tracked(model, noise, shape, prepared, steps=25, rescale_t=3.0, callback=None):
        def step(index, latents, force):
            if index>=0:
                report(f'Completing Texture · step {index+1} of {steps}')
            if callback is not None:
                return callback(index,latents,force)
        return sample(model,noise,shape,prepared,steps=steps,rescale_t=rescale_t,callback=step)
    completion.sample=tracked


def _edge_masks(photo, alpha, device, align):
    """Internal photo gradients and a conservative subject interior, both at native fit resolution."""
    import numpy as np
    import torch
    import torch.nn.functional as F
    size=align.SIZE
    photo=torch.tensor(np.array(photo.convert('RGB').resize((size,size)),copy=True),device=device,dtype=torch.float32)/255
    photo=F.avg_pool2d(photo.permute(2,0,1)[None],3,stride=1,padding=1)[0]
    mask=F.interpolate((alpha.float()/255)[None,None],size=(size,size),mode='area')[0,0]>.5
    interior=F.avg_pool2d(mask.float()[None,None],9,stride=1,padding=4)[0,0]>.999
    strength=torch.zeros_like(mask,dtype=torch.float32)
    strength[:,1:]=torch.maximum(strength[:,1:],(photo[:,:,1:]-photo[:,:,:-1]).abs().amax(0))
    strength[1:,:]=torch.maximum(strength[1:,:],(photo[:,1:,:]-photo[:,:-1,:]).abs().amax(0))
    if interior.sum().item()<180: return None
    limit=max(.045,float(torch.quantile(strength[interior],.88)))
    edges=(strength>=limit)&interior
    if edges.sum().item()<35:return None
    return mask,interior,edges


def _feature_score(geometry_edges, photo_edges, interior):
    """Symmetric internal-edge agreement, tolerant to small raster/sample offsets."""
    import torch.nn.functional as F
    g=geometry_edges&interior;p=photo_edges&interior
    gc=g.sum().item();pc=p.sum().item()
    if min(gc,pc)<35:return None
    near=lambda x:F.max_pool2d(x.float()[None,None],5,stride=1,padding=2)[0,0]>.5
    precision=(g&near(p)).sum().item()/gc
    recall=(p&near(g)).sum().item()/pc
    return 2*precision*recall/max(precision+recall,1e-9)


def _structural_pose(photo, vertices, faces, alpha, baseline, align, report):
    """Re-rank plausible full-camera fits using internal depth/normal contours."""
    import torch
    required=('SIZE','CUBE_HALF','_rotation','_fit','_search','_iou','rasterize','Placement','check_abort')
    if not all(hasattr(align,name) for name in required) or not 0<float(baseline.camera_angle_x)<math.pi:
        report('This WanGP build cannot verify internal contours; angle estimated from silhouette only')
        return baseline
    evidence=_edge_masks(photo,alpha,vertices.device,align)
    if evidence is None:
        report('Photo has limited internal detail; angle estimated from silhouette only')
        return baseline
    target,interior,reference=evidence
    if len(faces)>8000:
        from shared.mesh3d import Mesh
        from shared.mesh3d.cleanup import decimate
        mesh=decimate(Mesh(vertices.cpu(),faces.cpu()),8000)
        vertices,faces=mesh.vertices.to(vertices.device),mesh.faces.to(vertices.device)
    centered=vertices.float()-baseline.center
    raw_normals=torch.linalg.cross(centered[faces[:,1]]-centered[faces[:,0]],centered[faces[:,2]]-centered[faces[:,0]],dim=1)
    normals=torch.nn.functional.normalize(raw_normals,dim=1)
    size=align.SIZE
    camera=float(baseline.camera_angle_x)
    nominal=.5/math.tan(camera/2)
    def evaluate(rotation,points,distance):
        depth=distance-points[:,2]
        extent=points[:,2].abs().amax().clamp_min(1e-6)
        clip=torch.stack((2*distance*points[:,0],-2*distance*points[:,1],-.95*points[:,2]/extent*depth,depth),1)
        ids,weight,_depth=align.rasterize(clip,faces,size)
        ids=ids[0].long(); hit=ids>=0; safe=ids.clamp_min(0)
        z=(points[faces[safe],2]*weight[0]).sum(-1)
        normal=(normals@rotation.T)[safe]
        edge=torch.zeros_like(hit)
        real_extent=(points.amax(0)-points.amin(0)).amax().clamp_min(1e-5)
        for a,b in ((slice(1,None),slice(None,-1)),):
            ok=hit[:,a]&hit[:,b]
            edge[:,a] |= ok & (((z[:,a]-z[:,b]).abs()>.025*real_extent)|((normal[:,a]*normal[:,b]).sum(-1)<.82))
            ok=hit[a,:]&hit[b,:]
            edge[a,:] |= ok & (((z[a,:]-z[b,:]).abs()>.025*real_extent)|((normal[a,:]*normal[b,:]).sum(-1)<.82))
        return align._iou(hit,target),_feature_score(edge,reference,interior)
    original_sil,original_feature=evaluate(baseline.rotation,baseline.apply(vertices),baseline.distance)
    tested=[(original_sil,original_feature,baseline,0.)]
    yaw,pitch=float(baseline.yaw),float(baseline.pitch)
    for a,b,roll in [(yaw-12,pitch,0),(yaw+12,pitch,0),(yaw,pitch-9,0),(yaw,pitch+9,0),
                      (yaw,pitch,-8),(yaw,pitch,8),(yaw+90,pitch,0),(yaw-90,pitch,0),(yaw+180,pitch,0)]:
        align.check_abort()
        b=max(-30.,min(80.,b));r=align._rotation(a,b,vertices.device)
        if roll:
            angle=math.radians(roll)
            z=r.new_tensor([[math.cos(angle),-math.sin(angle),0],[math.sin(angle),math.cos(angle),0],[0,0,1]])
            r=z@r
        points=centered@r.T
        sil,scale,offset=align._fit(points,faces,target,nominal,nominal,steps=())
        if sil<max(.60,original_sil-.10):continue
        sil,scale,offset=align._search(points,faces,target,nominal,nominal,scale,offset,((.015,1),(.008,.5)))
        placed=points*scale+offset
        sil,feat=evaluate(r,placed,nominal)
        if sil<max(.60,original_sil-.055):continue
        shrink=min(1.,align.CUBE_HALF/max(placed.abs().amax().item(),1e-7))
        candidate=align.Placement(r,baseline.center,scale*shrink,offset*shrink,camera,nominal*shrink,sil,(a+180)%360-180,b)
        tested.append((sil,feat,candidate,roll))
    valid=[item for item in tested if item[1] is not None]
    if not valid:
        report('No reliable internal geometry landmarks; angle estimated from silhouette only')
        return baseline
    rated=sorted(valid,key=lambda item:item[1]+.35*item[0],reverse=True)
    sil,feat,choice,roll=rated[0]
    separate=[entry for entry in rated[1:] if abs((choice.yaw-entry[2].yaw+180)%360-180)>=55]
    if separate and feat>=.40 and abs(feat-separate[0][1])<.045 and abs(sil-separate[0][0])<.045:
        raise RuntimeError('Two different sides fit the photo. Choose Keep original orientation and set the side shown in the photo.')
    if choice is not baseline and feat>=.48 and feat-(original_feature or 0)>=.095:
        report(f'Photo contours improved the fit: yaw {choice.yaw:.1f} degrees, elevation {choice.pitch:.1f} degrees, roll {roll:.1f} degrees')
        return choice
    if original_feature is not None and original_feature<.15 and feat<.24:
        raise RuntimeError('The outline matches, but the photo details do not line up with this mesh. Choose the reference side manually or use a closer matching photo.')
    if original_feature is None or original_feature<.25:
        report('Silhouette matches but internal details could not be verified; review the result against the photo')
    else:
        report('Checked internal contours as well as the silhouette; retaining the best-supported angle')
    return baseline



def configure_photo_fit(supratex, settings, report, alignment=None):
    if not settings.get('auto_photo_fit'):
        return
    place=supratex.place_mesh
    captured=[None]
    for name in ('object_square','object_views'):
        original=getattr(supratex,name,None)
        if callable(original):
            def wrap(*args,_original=original,**kwargs):
                value=_original(*args,**kwargs)
                captured[0]=value[0] if isinstance(value,(list,tuple)) and value else value
                return value
            setattr(supratex,name,wrap)
    def match(vertices,faces,alpha):
        report('Matching photo angle (yaw and elevation)')
        result=place(vertices,faces,alpha)
        score=float(result.iou)
        if not math.isfinite(score) or score<0.60:
            raise RuntimeError('Could not confidently match this photo to the mesh. Check the subject mask or choose the reference side manually in Advanced texture settings.')
        if alignment is not None and captured[0] is not None:
            report('Comparing photo and mesh contours')
            result=_structural_pose(captured[0],vertices,faces,alpha,result,alignment,report)
        report(f'Photo angle: yaw {result.yaw:.1f}°, elevation {result.pitch:.1f}° (silhouette overlap {result.iou:.0%})')
        return result
    supratex.place_mesh=match


def main():
    args = sys.argv[1:]
    check = args[0] in ('--check','--check-installed')
    root = Path(args[1 if check else 0]).resolve()
    sys.path.insert(0, str(root))
    import torch
    if not torch.cuda.is_available():
        raise RuntimeError('WanGP needs a working NVIDIA CUDA runtime.')
    from shared.api import init, WanGPSession
    if not hasattr(WanGPSession, 'submit_media_postprocessing'):
        raise RuntimeError('Update WanGP to a version with mesh postprocessing.')
    if check:
        if args[0]=='--check-installed':
            from models.supratex import supratex_main
            torch.ones(1, device='cuda').add_(1).cpu()
        return
    _, mesh, reference, target, *options = args
    settings = json.loads(options[0]) if options else {}
    target = Path(target)
    progress = target.with_name('supra-progress.txt')

    def report(detail):
        try:
            with progress.open('a', encoding='utf-8') as log:
                log.write(detail + '\n')
        except OSError:
            pass  # A progress display failure must not stop the texture job.

    report('Loading SUPRA-Tex dependencies')
    # Reject non-finite voxel colors before WanGP converts them to unsigned
    # image bytes, which would otherwise make a failed computation look black.
    from models.supratex import supratex_main
    if settings.get('ignore_saved_camera'):
        # A camera calibrated for the original GLB is invalid after an input turn.
        read_extras=supratex_main.glb_read_extras
        def read_without_camera(path):
            return {key:value for key,value in read_extras(path).items() if key!=supratex_main.OBJECT_CAMERA}
        supratex_main.glb_read_extras=read_without_camera
    if settings.get('auto_photo_fit'):
        from models.supratex import alignment
        configure_photo_fit(supratex_main,settings,report,alignment)
    if settings.get('lock_front'):
        from models.supratex import alignment

        # Fit the photo within the chosen face, without registering the back of
        # a near-symmetric mesh as the front. These settings affect this job only.
        alignment.FRONT_YAWS=(-30.,-15.,0.,15.,30.)
        alignment.BACK_YAWS=(0.,)
        alignment.PITCHES=(0.,15.,30.)
        alignment.ROTATION_MARGIN=1.
        place_mesh=supratex_main.place_mesh

        def place_front(vertices, faces, alpha):
            placement=place_mesh(vertices,faces,alpha)
            if placement.iou<.85 and settings.get('retry_elevation'):
                original=alignment.PITCHES
                try:
                    # Keep the same front constraint while allowing a generated
                    # mesh to meet a lower or higher camera viewpoint.
                    alignment.PITCHES=(-45.,-30.,-15.,0.,15.,30.,45.,55.)
                    alternate=place_mesh(vertices,faces,alpha)
                finally:
                    alignment.PITCHES=original
                if alternate.iou>placement.iou+.025:
                    placement=alternate
            if abs(placement.yaw)>60 or abs(placement.pitch)>60:
                raise RuntimeError('The photo does not align with the selected model side. Choose the side shown in the photo.')
            return placement

        supratex_main.place_mesh=place_front
    completion=getattr(supratex_main,'completion',None)
    if callable(getattr(completion,'sample',None)):
        import inspect
        if {'steps','rescale_t','callback'} <= set(inspect.signature(completion.sample).parameters):
            observe_completion(completion,report)
    phase_status = supratex_main.set_phase_status

    def report_phase(detail):
        report(detail)
        return phase_status(detail)

    supratex_main.set_phase_status = report_phase
    bake = supratex_main.bake_textures
    def checked_bake(mesh, voxels, attrs, grid_size, texture_size, offset):
        if not torch.isfinite(attrs).all().item():
            raise RuntimeError('SUPRA-Tex PBR decode produced non-finite material values before baking.')
        if not torch.isfinite(mesh.uvs).all().item():
            raise RuntimeError('SUPRA-Tex UV unwrap produced non-finite coordinates.')
        return bake(mesh, voxels, attrs, grid_size, texture_size, offset)
    supratex_main.bake_textures = checked_bake
    report('Starting WanGP and preparing the texture model')
    with TemporaryDirectory(prefix='wangp-', dir=target.parent) as work:
        output = Path(work)
        session = init(root=root, output_dir=output, console_output=True, console_isatty=False)
        if settings.get('studio_weights'):
            from shared.utils import files_locator
            paths=[settings['studio_weights'],str(root/'ckpts'),str(root)]
            files_locator.set_checkpoints_paths(paths)
        report('Loading the mesh, reference image, and model weights')
        result = session.submit_media_postprocessing(
            mesh, temporal_upsampling='supratex',
            postprocessing_reference_images=[reference],
            temporal_postprocessing_parameters={
                "texture_size": settings.get("texture_size", 2048),
                "texture_max_faces": settings.get("max_faces", 250000),
            },
            seed=settings.get("seed", 42),
        ).result()
        if not result.success:
            raise RuntimeError(str(result.errors)[-1500:])
        report('Reading the textured GLB from WanGP')
        for name in result.generated_files:
            path = Path(name)
            path = path.resolve() if path.is_absolute() else (output / path).resolve()
            if path.is_relative_to(output.resolve()) and path.suffix.lower() == '.glb' and path.is_file():
                shutil.copyfile(path, target)
                return
        raise RuntimeError('WanGP returned no GLB in the requested output directory.')


if __name__ == '__main__':
    main()
