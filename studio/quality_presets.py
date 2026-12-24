"""Inference settings for the app's Fast, Balanced, and Quality presets."""

LEVELS = ('Fast', 'Balanced', 'Quality')
QWEN21_IMAGE_STEPS = {'Fast': 24, 'Balanced': 36, 'Quality': 50, 'Maximum Quality': 64}


def image_preset_steps(model, preset, steps=None):
    """An explicit maximum budget only for the tested graph controls, not a quality promise."""
    preset = 'Fast' if preset == 'Speed' else preset or 'Balanced'
    if preset == 'Maximum Quality' and model != 'pixel-image-qwen21':
        raise ValueError('Maximum Quality is available only with Qwen-Image 2.1 in Image Studio.')
    if model != 'pixel-image-qwen21':
        return preset, steps
    if steps in ('', None):
        return preset, QWEN21_IMAGE_STEPS.get(preset, 36)
    if isinstance(steps, str) and steps.isascii() and steps.isdigit() and len(steps) <= 2:
        steps = int(steps)
    if type(steps) is not int or not 1 <= steps <= 80:
        raise ValueError('Choose 1-80 sampling steps for Qwen-Image 2.1.')
    return preset, steps


def pick(preset, fast, balanced, quality):
    return {'Fast': fast, 'Balanced': balanced, 'Quality': quality}.get(preset, balanced)


def scale_sampler(kind, inputs, schema, preset):
    if preset not in {'Fast','Quality'}:
        return
    if kind in {'KSampler','KSamplerAdvanced','BasicScheduler','Trellis2SparseStructureStage',
                'Trellis2ShapeStage','Trellis2TextureStage','Trellis2UpsampleStage'}:
        defaults=schema[kind].get('input',{})
        for key in ('steps','sampling_steps'):
            steps=inputs.get(key)
            # Preserve the trained schedule of few-step distilled models.
            if type(steps) is not int or steps<=8:
                continue
            definition=defaults.get('required',{}).get(key) or defaults.get('optional',{}).get(key) or []
            limits=definition[1] if len(definition)>1 and isinstance(definition[1],dict) else {}
            desired=round(steps*pick(preset,.65,1,1.5))
            inputs[key]=min(limits.get('max',100),max(limits.get('min',4),desired))
