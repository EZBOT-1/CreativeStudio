"""Library records for the actual bundled PixelArtistry workflow integrations."""
from pathlib import Path
import json
def entries(app):
    manifest=json.loads((Path(app)/'assets/pixel-models.json').read_text(encoding='utf-8'));rows=[]
    manifest=[*manifest,{'id':'watertight','name':'PixelArtistry · Watertight mesh workflow','purpose':'Existing mesh → local WTiVo voxel repair → GLB','source':'https://github.com/pixelartistry/PixelArtistry-Image-to-3D-Print','vram_gb':8,'files':[]}]
    for m in manifest:
        ultra=m['id'].startswith('ultratex');ident='pixel-'+m['id'];source=m['source'];rating=(2,4) if ultra else (3,4) if m['id']!='watertight' else (3,3)
        rows.append({'id':ident,'name':m['name'],'category':'3D','pixel_id':m['id'],'source_verified':True,'source_url':source,'repo':'pixelartistry/PixelArtistry-UltraTex' if ultra else 'pixelartistry/PixelArtistry-Image-to-3D-Print',
          'description':m['purpose'],'best_for':'Texture an existing mesh or a newly generated Pixal3D/TRELLIS mesh.' if ultra else m['purpose'],
          'advantages':'Local execution; uses a separate compatible runtime and existing ComfyUI files.','limitations':'Requires NVIDIA CUDA. Original and preview copies are preserved. Publisher restrictions apply.','commercial':'non-commercial base model' if ultra else 'Review original model and dependency licenses',
          'license':'flux-non-commercial-license' if ultra else 'gpl-3.0-or-later' if m['id']=='watertight' else 'mit','license_url':'https://huggingface.co/unsloth/FLUX.2-klein-base-9B-GGUF/blob/main/LICENSE.md' if ultra else 'https://github.com/Mstafa-awad/WTiVo-WatertightVoxel-ComfyuiNode/blob/main/LICENSE' if m['id']=='watertight' else source,
          'tags':['image-to-3d','texturing' if ultra else 'mesh-processing','pixelartistry'],'pixel_working_vram':m['vram_gb'],'ram_gb':32 if ultra else 48 if m['id']!='watertight' else 16,
          'pixel_files':m['files'],'pixel_rating':rating,'pixel_license_note':m.get('license','WTiVo and workflow dependencies have their own license terms.'),'gated':bool(m.get('gated_repo')),'gated_repo':m.get('gated_repo')})
    trellis=next(row for row in rows if row['pixel_id']=='trellis-gguf')
    rows.append({**trellis,'id':'pixel-trellis-blackwell','name':'TRELLIS.2 GGUF - Blackwell (same reviewed Q6 workflow)',
                 'blackwell_only':True,'pixel_working_vram':16,
                 'description':'Explicit Blackwell-only alias of the same reviewed external TRELLIS.2 Q6 GGUF model and PixelArtistry workflow. Not a separate checkpoint or native backend.',
                 'source_url':trellis.get('source_url'),
                 'limitations':'Requires Blackwell sm_120, at least 16 GB of VRAM, and a CUDA 12.8-capable driver. Uses the same reviewed Windows external workflow; no separate CUDA acceleration claim.'})
    return rows
def files(entry,root):return [{**f,'destination':str(Path(root)/'ComfyUI_windows_portable/ComfyUI/models'/f['directory']/f['destination_name'])} for f in entry['pixel_files']]


