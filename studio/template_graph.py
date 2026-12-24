"""Compile official workflow JSON, including subgraphs, into local API nodes."""
import copy
class Literal:
    def __init__(self,value):self.value=value
class Compiler:
    def __init__(self,workflow,schema):
        self.workflow=workflow;self.schema=schema;self.definitions={g['id']:g for g in workflow.get('definitions',{}).get('subgraphs',[])};self.graph={};self.contexts={};self.visiting=set()
    def context(self,data,prefix='',parent=None,instance=None):
        nodes={str(n['id']):n for n in data.get('nodes',[])};links={}
        for item in data.get('links',[]):
            if isinstance(item,list):key,source,output,target,slot,*_=item
            else:key,source,output,target,slot=[item[k] for k in ['id','origin_id','origin_slot','target_id','target_slot']]
            links[key]=(str(source),output,str(target),slot)
        inputs={};values=list((instance or {}).get('widgets_values',[]));cursor=0
        if instance:
            outer_ports={p['name']:p for p in instance.get('inputs',[])}
            for index,definition in enumerate(data.get('inputs',[])):
                port=outer_ports.get(definition['name'],{});port_type=definition.get('type','')
                value=None
                if port.get('widget') or port_type in {'STRING','INT','FLOAT','BOOLEAN','COMBO'}:
                    if cursor<len(values):value=Literal(values[cursor]);cursor+=1
                    if cursor<len(values) and values[cursor] in ['fixed','randomize','increment','decrement'] and definition['name'] in ['seed','noise_seed']:cursor+=1
                if definition['name'] in instance.get('studio_widget_overrides',{}):value=Literal(instance['studio_widget_overrides'][definition['name']])
                if port.get('link') is not None:value=self.link(parent,port['link'])
                if value is not None:inputs[index]=value
        return {'data':data,'nodes':nodes,'links':links,'prefix':prefix,'inputs':inputs,'parent':parent}
    def link(self,ctx,ident):
        source,slot,_,_=ctx['links'][ident]
        if source=='-10':
            return ctx['inputs'].get(slot,Literal(None))
        return self.output(ctx,source,slot)
    def output(self,ctx,ident,slot):
        node=ctx['nodes'][str(ident)];kind=node['type'];key=ctx['prefix']+str(ident)
        if kind in self.definitions:
            if key not in self.contexts:self.contexts[key]=self.context(self.definitions[kind],key+'-',ctx,node)
            sub=self.contexts[key]
            edge=next((edge for edge,v in sub['links'].items() if v[2]=='-20' and v[3]==slot),None)
            if edge is None:
                output=sub['data'].get('outputs',[])[slot];edge=next(iter(output.get('linkIds',[])),None)
            if edge not in sub['links']:
                expected=sub['data'].get('outputs',[])[slot].get('type');candidates=[(n['id'],i) for n in sub['nodes'].values() for i,p in enumerate(n.get('outputs',[])) if p.get('type')==expected and n.get('mode',0)==0]
                if len(candidates)==1:return self.output(sub,*candidates[0])
                raise ValueError('Official workflow has an unresolved output link; open another template variant.')
            return self.link(sub,edge)
        if kind=='Reroute' or node.get('mode')==4:
            edge=next((p['link'] for p in node.get('inputs',[]) if p.get('link') is not None),None)
            if edge is None:return Literal(None)
            return self.link(ctx,edge)
        self.node(ctx,node);return [key,slot]
    def node(self,ctx,node):
        kind=node['type'];key=ctx['prefix']+str(node['id'])
        if key in self.graph:return
        if key in self.visiting:raise ValueError('Workflow contains a cycle')
        if kind not in self.schema:raise ValueError('Missing local ComfyUI node: '+kind)
        spec=self.schema[kind]
        if spec.get('api_node'):raise ValueError('Paid/cloud API nodes are excluded')
        self.visiting.add(key);required=spec['input'].get('required',{});optional=spec['input'].get('optional',{});fields={**required,**optional};inputs={}
        ports={p['name']:p for p in node.get('inputs',[])};named=node.get('widgets_values_named');values=list(node.get('widgets_values',[]));cursor=0
        if named is not None:inputs={k:v for k,v in named.items() if k in fields or '.' in k and k.split('.')[0] in fields}
        else:
            def read_widget(name,definition):
                nonlocal cursor
                if cursor>=len(values):return
                value=values[cursor];cursor+=1;inputs[name]=value
                if name.split('.')[-1] in {'seed','noise_seed'} and cursor<len(values) and values[cursor] in ['fixed','randomize','increment','decrement']:cursor+=1
                if definition[0]=='COMFY_DYNAMICCOMBO_V3':
                    selected=next((o for o in definition[1].get('options',[]) if o['key']==value),None)
                    if selected:
                        children={**selected['inputs'].get('required',{}),**selected['inputs'].get('optional',{})}
                        for child,specification in children.items():read_widget(name+'.'+child,specification)
            for name,definition in fields.items():
                port=ports.get(name,{});widget=isinstance(definition[0],list) or definition[0] in {'STRING','INT','FLOAT','BOOLEAN','COMBO','COMFY_DYNAMICCOMBO_V3','LOAD_3D'}
                if len(definition)>1 and definition[1].get('hidden'):continue
                if not widget or len(definition)>1 and definition[1].get('forceInput') and not port.get('widget'):continue
                if port.get('link') is not None and not port.get('widget'):continue
                read_widget(name,definition)
        for name,port in ports.items():
            if port.get('link') is not None and name.split('.')[0] in fields:
                value=self.link(ctx,port['link'])
                if isinstance(value,Literal) and value.value is None:
                    if name not in inputs:continue
                else:inputs[name]=value.value if isinstance(value,Literal) else value
        missing={name for name in required if name not in inputs and not any(k.startswith(name+'.') for k in inputs)}
        for name in list(missing):
            definition=fields[name];options=definition[1] if len(definition)>1 else {}
            if definition[0]=='COMFY_AUTOGROW_V3' and options.get('template',{}).get('min')==0:inputs[name]={};missing.remove(name);continue
            if 'default' in options:inputs[name]=options['default'];missing.remove(name)
        if missing:raise ValueError(kind+' missing inputs: '+', '.join(sorted(missing)))
        self.graph[key]={'class_type':kind,'inputs':inputs,'_meta':{'title':node.get('title',kind)}};self.visiting.remove(key)
    def compile(self):
        ctx=self.context(self.workflow)
        sinks=[n for n in self.workflow['nodes'] if self.schema.get(n['type'],{}).get('output_node') and n['type'] not in {'PreviewImage','Preview3D','Preview3DAdvanced'} and n.get('mode',0)==0]
        if not sinks:raise ValueError('Workflow has no supported save output')
        for node in sinks:self.node(ctx,node)
        return copy.deepcopy(self.graph)
TRIPOSPLAT_FIELDS = {
    'auto_remove_background': ('Remove background automatically', True),
    'num_gaussians': ('Number of Gaussians', 262144, 32768, 1048576, 32),
    'seed': ('Seed', 46, 0, 4294967295, 1),
    'unet_name': ('Diffusion checkpoint', 'triposplat_fp16.safetensors'),
    'clip_name': ('Image encoder', 'dino_v3_vit_h.safetensors'),
    'splat_vae': ('Splat VAE', 'triposplat_vae_decoder_fp16.safetensors'),
    'flux2_vae': ('FLUX.2 VAE', 'flux2-vae.safetensors'),
    'bg_removal_model': ('Background removal model', 'birefnet.safetensors'),
    'enable_preview': ('Enable sampling preview', True),
    'extract_mesh': ('Extract mesh (GLB, beta)', True),
    'resolution': ('Mesh resolution', 384, 64, 768, 16),
    'kernel': ('Kernel', 5, 1, 8, 1),
    'smooth': ('Smoothing iterations', 0, 0, 60, 1),
    'level': ('Surface level', .60, 0, 2, .01),
    'min_component': ('Minimum component size', 500, 0, 100000, 50),
    'min_opacity': ('Minimum opacity', .02, 0, 1, .01),
    'color_sharpen': ('Color sharpening', 2.0, 1, 8, .5),
}


SPLAT_WORKFLOWS = ('template-3d-triposplat-image-to-gaussian-splat','template-3d-idol-image-to-gaussian-splat')


def splat_fields(workflow_id):
    fields = TRIPOSPLAT_FIELDS.copy()
    if workflow_id == SPLAT_WORKFLOWS[1]:
        fields.update(unet_name=('Diffusion checkpoint','idol_fp16.safetensors'),
                      clip_name=('Image encoder','dino_v3_vit_h_bf16.safetensors'),
                      splat_vae=('Splat VAE','idol_decoder_fp16.safetensors'),
                      flux2_vae=('FLUX.2 VAE','idol-flux2-vae.safetensors'),
                      extract_mesh=('Extract mesh (GLB, beta)',True))
    return fields


def configure_triposplat(workflow, settings, workflow_id=SPLAT_WORKFLOWS[0]):
    settings = settings.get('triposplat')
    settings = settings or {}
    fields = splat_fields(workflow_id)
    values = {}
    for key, (_, default, *limits) in fields.items():
        value = settings.get(key, default)
        if limits:
            low, high, _ = limits
            if type(value) not in (int, float) or not low <= value <= high or type(default) is int and int(value) != value:
                raise ValueError(f'Invalid TripoSplat setting: {key}')
        elif type(value) is not type(default) or isinstance(value, str) and not value.strip():
            raise ValueError(f'Invalid TripoSplat setting: {key}')
        values[key] = value
    nodes = {node['id']:node for node in workflow['nodes']}
    names = {'switch':'auto_remove_background','num_gaussians_1':'num_gaussians',
             'seed':'seed','unet_name':'unet_name','clip_name':'clip_name','vae_name':'splat_vae',
             'vae_name_1':'flux2_vae','bg_removal_name':'bg_removal_model','switch_1':'enable_preview'}
    nodes[88]['studio_widget_overrides'] = {port:values[key] for port,key in names.items()}
    if workflow_id == SPLAT_WORKFLOWS[1]:
        group = next(g for g in workflow['definitions']['subgraphs'] if g['id']==nodes[88]['type'])
        for node in group['nodes']:
            if node['type']=='UNETLoader':node['widgets_values'][0]=values['unet_name']
            if node['type']=='CLIPVisionLoader':node['widgets_values'][0]=values['clip_name']
            if node['type']=='KSampler':node['widgets_values'][0]=values['seed']
        nodes[76]['mode'] = nodes[67]['mode'] = 4
        nodes[51]['mode'] = 4 if values['extract_mesh'] else 0
    # TripoSplat preserves its original splat alongside the optional triangle mesh.
    nodes[76]['mode'] = nodes[67]['mode'] = 4
    if values['extract_mesh']:
        nodes[76]['mode'] = nodes[67]['mode'] = 0
        mesh_values = {key:values[key] for key in list(fields)[10:]}
        nodes[76]['widgets_values'] = list(mesh_values.values())
        nodes[76]['widgets_values_named'] = mesh_values


def compile_workflow(workflow,schema,prompt=None,uploads=None,settings=None):
    from quality_presets import scale_sampler
    graph=Compiler(workflow,schema).compile() if 'nodes' in workflow else copy.deepcopy(workflow);uploads=uploads or {};settings=settings or {}
    for node in graph.values():
        if node.get('class_type') not in schema or schema[node['class_type']].get('api_node'):raise ValueError('Workflow needs an available local node: '+str(node.get('class_type')))
    for ident,node in graph.items():
        kind=node['class_type'];inputs=node['inputs'];title=node.get('_meta',{}).get('title','').lower()
        scale_sampler(kind,inputs,schema,settings.get('preset'))
        if prompt is not None and (kind=='CLIPTextEncode' and 'negative' not in title or kind in {'PrimitiveString','PrimitiveStringMultiline'} and 'prompt' in title):
            field='text' if 'text' in inputs else 'value'
            if not any(term in str(inputs.get(field,'')).lower() for term in ['worst quality','bad quality','low quality,']):inputs[field]=prompt
        if prompt is not None and kind=='NemotronImageGenerate':
            inputs['prompt']=prompt
        if prompt is not None and kind=='TextEncodeQwenImage21':
            inputs['prompt']=prompt
            if 'width' in settings:inputs['resolution']=settings['width']
            if settings.get('negative'):inputs['negative_prompt']=settings['negative']
        if kind=='PrimitiveInt' and title in {'width','height'} and title in settings:inputs['value']=settings[title]
        if ident in uploads:
            field=next((k for k in ['image','video','audio','file'] if k in inputs),None)
            if field:inputs[field]=uploads[ident]
        for field in ['width','height','length','fps','frame_rate','steps','seed','noise_seed']:
            if field in inputs and not isinstance(inputs[field],list) and field in settings:inputs[field]=settings[field]
        if kind=='KSampler':
            for option,field in [('cfg','cfg'),('sampler','sampler_name'),('scheduler','scheduler')]:
                if settings.get(option) not in (None,'') and field in inputs:inputs[field]=settings[option]
    if any(node['class_type']=='TextEncodeQwenImage21' for node in graph.values()):
        for node in graph.values():
            if node['class_type']=='EmptyLatentImage':
                for field in ('width','height'):
                    if field in settings:node['inputs'][field]=settings[field]
    for node in graph.values():
        kind=node['class_type'];inputs=node['inputs']
        if kind.startswith('Save') and 'filename_prefix' in inputs:inputs['filename_prefix']='creative-studio/template'
    return graph


def model_settings(graph, category):
    fields = {
        'width': ('Width', 64, 4096, 8), 'height': ('Height', 64, 4096, 8),
        'length': ('Frames', 1, 2049, 1), 'fps': ('Frames per second', 1, 120, 1),
        'frame_rate': ('Output frame rate', 1, 120, .01),
        'steps': ('Sampling steps', 1, 100, 1), 'seed': ('Seed', 0, 4294967295, 1),
        'noise_seed': ('Noise seed', 0, 4294967295, 1),
        'cfg': ('Prompt guidance', 0, 30, .1),
    }
    if category != 'Video':
        for key in ('length', 'fps', 'frame_rate'):
            fields.pop(key)
    result = {}
    for node in graph.values():
        inputs = node['inputs']
        title = node.get('_meta', {}).get('title', '').lower()
        if node['class_type'] == 'PrimitiveInt' and title in {'width','height'}:
            inputs = {title: inputs.get('value')}
        for key, (label, minimum, maximum, step) in fields.items():
            value = inputs.get(key)
            if type(value) in (int, float) and (key != 'cfg' or node['class_type'] == 'KSampler'):
                result.setdefault(key, dict(label=label, min=minimum, max=maximum, step=step, default=value))
    return result
