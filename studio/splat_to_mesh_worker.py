"""Convert an existing Gaussian splat using ComfyUI's native mesh extractor."""
import argparse
import json
from pathlib import Path
import sys

parser=argparse.ArgumentParser()
parser.add_argument('source')
parser.add_argument('output')
parser.add_argument('resolution',type=int,choices=(128,256,384))
args=parser.parse_args()
sys.path.insert(0,str(Path.cwd()))
sys.argv=[sys.argv[0]]
from comfy_api.latest import Types
from comfy_extras.nodes_gaussian_splat import File3DToSplat, SplatToMesh
from comfy_extras.nodes_save_3d import mesh_item_to_glb_bytes

cloud=File3DToSplat.execute(Types.File3D(args.source)).args[0]
geometry=SplatToMesh.execute(cloud,args.resolution,5,0,.6,500,.02,2).args[0]
payload=mesh_item_to_glb_bytes(geometry,0)
if not payload:
    raise RuntimeError('No triangle surface was extracted. Try a higher mesh resolution.')
output=Path(args.output)
output.write_bytes(payload)
extent=(geometry.vertices[0].amax(0)-geometry.vertices[0].amin(0)).tolist()
output.with_name('dimensions.json').write_text(json.dumps({
    'dimensions_mm':[round(extent[i]*1000,3) for i in (0,2,1)]
}),encoding='utf-8')
