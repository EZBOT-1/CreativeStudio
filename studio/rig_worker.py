"""Run UniRig's four stages and validate the exported skinned GLB."""
import sys,subprocess,shutil,json,struct,uuid,os,math
from pathlib import Path

def validate_glb(path):
    return inspect_glb(path)['joints']

def inspect_glb(path):
    with Path(path).open('rb') as f:
        magic,version,total=struct.unpack('<4sII',f.read(12));length,kind=struct.unpack('<II',f.read(8));data=json.loads(f.read(length));binary=b''
        while f.tell()<total:
            header=f.read(8)
            if len(header)!=8:break
            size,chunk=struct.unpack('<II',header);payload=f.read(size)
            if chunk==0x004e4942:binary=payload
    if magic!=b'glTF' or version!=2 or not data.get('skins'):raise RuntimeError('Rig export contains no skeleton')
    node_count=len(data.get('nodes',[]))
    for skin in data['skins']:
        if not skin.get('joints') or len(set(skin['joints']))!=len(skin['joints']) or any(not isinstance(j,int) or not 0<=j<node_count for j in skin['joints']):raise RuntimeError('Invalid skeleton joint references')
    def accessor(index):
        a=data['accessors'][index];view=data['bufferViews'][a['bufferView']]
        if view.get('buffer',0)!=0 or a.get('sparse'):raise RuntimeError('Unsupported sparse/external skin accessor')
        fmt,size={5121:('B',1),5123:('H',2),5126:('f',4)}[a['componentType']];count={'VEC4':4}[a['type']];stride=view.get('byteStride',count*size);offset=view.get('byteOffset',0)+a.get('byteOffset',0)
        maximum={5121:255,5123:65535}.get(a['componentType'])
        for i in range(a['count']):
            values=struct.unpack_from('<'+fmt*count,binary,offset+i*stride)
            yield tuple(v/maximum for v in values) if a.get('normalized') and maximum else values
    checked=0;primitives=0
    for node in data.get('nodes',[]):
        if 'skin' not in node or 'mesh' not in node:continue
        skin=data['skins'][node['skin']];limit=len(skin['joints'])
        for primitive in data['meshes'][node['mesh']]['primitives']:
            attributes=primitive.get('attributes',{})
            if 'JOINTS_0' not in attributes or 'WEIGHTS_0' not in attributes:raise RuntimeError('Skinned primitive has no weights')
            indices=data['accessors'][attributes['JOINTS_0']];weights=data['accessors'][attributes['WEIGHTS_0']]
            if indices['count']!=weights['count']:raise RuntimeError('Skin accessor counts do not match')
            for joints,values in zip(accessor(attributes['JOINTS_0']),accessor(attributes['WEIGHTS_0'])):
                if any(not math.isfinite(w) or w<0 or w>1.001 for w in values) or abs(sum(values)-1)>.025 or any(j>=limit or j<0 for j in joints):raise RuntimeError('Invalid or unnormalized vertex skin weights')
                checked+=1
            primitives+=1
    if not checked:raise RuntimeError('Rig export contains no validated weighted vertices')
    return {'joints':sum(len(s['joints']) for s in data['skins']),'weighted_vertices':checked,'skinned_primitives':primitives,'skeleton_validation':'valid joint references','skin_weight_validation':'all exported vertices have finite normalized weights and valid joint indices'}

def run(base,source,output):
    base=Path(base).resolve();source=Path(source).resolve();output=Path(output).resolve();py=base/'.venv/Scripts/python.exe'
    job=base/'jobs'/uuid.uuid4().hex;job.mkdir(parents=True)
    copied=job/'model.glb';shutil.copy2(source,copied);relative=copied.relative_to(base).as_posix();npz=(job/'npz').relative_to(base).as_posix()
    skeleton=job/'skeleton.fbx';skin=job/'skin.fbx';bootstrap=Path(__file__).parent/'rig_bootstrap.py'
    env=os.environ.copy();env.update(ATTN_IMPLEMENTATION='eager',WANDB_MODE='disabled',HF_HOME=str(base/'cache'),PYTHONIOENCODING='utf-8')
    def stage(name,operation,args,expected):
        print(name,flush=True)
        result=subprocess.run([str(py),str(bootstrap),str(base),operation]+args,cwd=base,env=env,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=1200,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        log=job/(name.split()[0]+'.log');log.write_text(result.stdout+'\n'+result.stderr,encoding='utf-8')
        # bpy can crash on interpreter shutdown after a valid export. Require a
        # fresh stage artifact, never the process exit status alone.
        candidates=list((job/'npz').rglob(expected)) if '*' in expected else [Path(expected)]
        if not any(p.is_file() and p.stat().st_size>32 for p in candidates):raise RuntimeError(name+' failed: '+(result.stderr+'\n'+result.stdout)[-2500:])
    stage('1 Extracting mesh','extract',['--config=configs/data/quick_inference.yaml','--require_suffix=glb','--faces_target_count=30000','--num_runs=1','--force_override=true','--id=0','--time=studio','--input='+relative,'--output_dir='+npz],'*raw_data.npz')
    common=['--input='+relative,'--npz_dir='+npz,'--seed=12345']
    stage('2 Predicting skeleton','infer',['--task=configs/task/quick_inference_skeleton_articulationxl_ar_256.yaml','--output='+str(skeleton)]+common,str(skeleton))
    stage('3 Predicting skin weights','infer',['--task=configs/task/quick_inference_unirig_skin.yaml','--output='+str(skin)]+common,str(skin))
    output.parent.mkdir(parents=True,exist_ok=True)
    stage('4 Exporting rigged model','merge',['--require_suffix=glb','--num_runs=1','--id=0','--source='+str(skin),'--target='+str(copied),'--output='+str(output)],str(output))
    bones=validate_glb(output);print(json.dumps({'output':str(output),'bones':bones,'logs':str(job)}),flush=True)

if __name__=='__main__':run(*sys.argv[1:])
