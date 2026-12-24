class PrepareTrellisView:
    @classmethod
    def INPUT_TYPES(cls):
        return {'required': {'image': ('IMAGE',), 'transparency': ('MASK',),
                             'background_model': ('BACKGROUND_REMOVAL',), 'view': ('STRING',)}}

    RETURN_TYPES = ('IMAGE',)
    FUNCTION = 'prepare'
    CATEGORY = 'Creative Studio/3D'

    def prepare(self, image, transparency, background_model, view):
        import torch
        import torch.nn.functional as functional

        height, width = image.shape[1:3]
        # LoadImage returns an inverted alpha mask, or a zero mask for RGB.
        alpha = 1 - transparency if tuple(transparency.shape[-2:]) == (height, width) and bool(transparency.any()) else background_model.encode_image(image)
        alpha = alpha.to(device=image.device, dtype=image.dtype)
        if tuple(alpha.shape[-2:]) != (height, width):
            alpha = functional.interpolate(alpha[:, None], size=(height, width), mode='bilinear', align_corners=False)[:, 0]
        output = []
        for pixels, mask in zip(image, alpha.clamp(0, 1)):
            coordinates = torch.nonzero(mask >= .5)
            if len(coordinates) < 16:
                raise ValueError(f'No clear foreground in the {view} photo. Use a clearer photo or a PNG with the background removed.')
            top, left = coordinates.amin(dim=0).tolist()
            bottom, right = (coordinates.amax(dim=0) + 1).tolist()
            crop = (pixels[top:bottom, left:right, :3] * mask[top:bottom, left:right, None]).movedim(-1, 0)
            h, w = crop.shape[-2:]
            scale = 460 / max(h, w)
            h, w = max(1, round(h * scale)), max(1, round(w * scale))
            resized = functional.interpolate(crop[None], size=(h, w), mode='bilinear', align_corners=False, antialias=True)[0]
            y, x = (512 - h) // 2, (512 - w) // 2
            output.append(functional.pad(resized, (x, 512 - w - x, y, 512 - h - y)).movedim(0, -1))
        return (torch.stack(output),)


class TrellisReferenceAlpha:
    @classmethod
    def INPUT_TYPES(cls):
        return PrepareTrellisView.INPUT_TYPES()

    RETURN_TYPES = ('IMAGE',)
    FUNCTION = 'prepare'
    CATEGORY = 'Creative Studio/3D'

    def prepare(self, image, transparency, background_model, view):
        import torch
        import torch.nn.functional as functional

        height, width = image.shape[1:3]
        has_alpha = tuple(transparency.shape[-2:]) == (height, width) and bool(transparency.any())
        alpha = 1 - transparency if has_alpha else background_model.encode_image(image)
        alpha = alpha.to(device=image.device, dtype=image.dtype)
        if tuple(alpha.shape[-2:]) != (height, width):
            alpha = functional.interpolate(alpha[:, None], size=(height, width), mode='bilinear', align_corners=False)[:, 0]
        if not bool((alpha > .8).any()):
            raise ValueError(f'No clear subject in the {view} photo. Use a transparent PNG or remove the background first.')
        return (torch.cat((image[..., :3], alpha.clamp(0, 1)[..., None]), dim=-1),)


class UltraTexPreviewUV:
    @classmethod
    def INPUT_TYPES(cls):
        return {'required': {'prep': ('ULTRATEX_PREP',)}}

    RETURN_TYPES = ('MESH',)
    FUNCTION = 'mesh'
    CATEGORY = 'Creative Studio/3D'

    def mesh(self, prep):
        from comfy_api.latest import Types
        import torch

        return (Types.MESH(
            vertices=torch.from_numpy(prep.vertices).unsqueeze(0),
            faces=torch.from_numpy(prep.faces).long().unsqueeze(0),
            uvs=torch.from_numpy(prep.uvs).unsqueeze(0),
            normals=torch.from_numpy(prep.normals).unsqueeze(0),
        ),)


class UltraTexGeometryInput:
    @classmethod
    def INPUT_TYPES(cls):
        return {'required': {'mesh': ('MESH',)}}

    RETURN_TYPES = ('MESH',)
    FUNCTION = 'geometry'
    CATEGORY = 'Creative Studio/3D'

    def geometry(self, mesh):
        from comfy_api.latest import Types

        # UV splitting changes the vertex count. Old tangents, colors and maps
        # belong to the source atlas and cannot be carried onto the new UVs.
        return (Types.MESH(vertices=mesh.vertices, faces=mesh.faces, uvs=mesh.uvs,
                           normals=mesh.normals, vertex_counts=mesh.vertex_counts,
                           face_counts=mesh.face_counts),)


class ReleaseMeshMemory:
    @classmethod
    def INPUT_TYPES(cls):
        return {'required': {'any_input': ('MESH',), 'empty_cache': ('BOOLEAN', {'default': True}),
                             'gc_collect': ('BOOLEAN', {'default': True}),
                             'unload_all_models': ('BOOLEAN', {'default': True})}}

    RETURN_TYPES = ('MESH',)
    FUNCTION = 'release'
    CATEGORY = 'Creative Studio/3D'

    def release(self, any_input, empty_cache, gc_collect, unload_all_models):
        import gc
        from comfy import model_management

        if unload_all_models:
            model_management.unload_all_models()
        if gc_collect:
            gc.collect()
        if empty_cache:
            model_management.soft_empty_cache()
        return (any_input,)


class _SecondVecShape:
    """Keep the publisher's implementation and scope device selection to one call."""
    FUNCTION = 'execute'
    CATEGORY = 'Creative Studio/3D'

    @classmethod
    def INPUT_TYPES(cls):
        import nodes
        native = nodes.NODE_CLASS_MAPPINGS.get(cls.native_name)
        return native.INPUT_TYPES() if native else {'required': {}}

    def execute(self, **inputs):
        import nodes
        import torch
        native = nodes.NODE_CLASS_MAPPINGS.get(self.native_name)
        if not native or torch.cuda.device_count() < 2 or torch.cuda.get_device_capability(1) < (8, 0):
            raise RuntimeError('Secondary GPU unavailable for VecShape')
        with torch.cuda.device(1):
            print(f'[Creative Studio] {self.native_name} on {torch.cuda.get_device_name(1)}')
            return getattr(native(), native.FUNCTION)(**inputs)


class SecondSampler(_SecondVecShape):
    native_name = 'VecShapeSampler'
    RETURN_TYPES = ('VECSHAPE_LATENTS', 'IMAGE')
    RETURN_NAMES = ('latents', 'condition_image')


class SecondDecode(_SecondVecShape):
    native_name = 'VecShapeDecode'
    RETURN_TYPES = ('MESH',)
    RETURN_NAMES = ('mesh',)


NODE_CLASS_MAPPINGS = {
    'CreativeStudioSecondVecShapeSampler': SecondSampler,
    'CreativeStudioSecondVecShapeDecode': SecondDecode,
    'CreativeStudioReleaseMeshMemory': ReleaseMeshMemory,
    'CreativeStudioPrepareTrellisView': PrepareTrellisView,
    'CreativeStudioTrellisReferenceAlpha': TrellisReferenceAlpha,
    'CreativeStudioUltraTexPreviewUV': UltraTexPreviewUV,
    'CreativeStudioUltraTexGeometryInput': UltraTexGeometryInput,
}
WEB_DIRECTORY = "./js"

from .workflow_model_import import install_routes
install_routes()
