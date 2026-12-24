"""No-cost local use, not a claim of unrestricted commercial licensing."""
FREE_LICENSES={'mit','apache-2.0','bsd-2-clause','bsd-3-clause','isc','cc0-1.0','cc-by-4.0','cc-by-sa-4.0','cc-by-nc-4.0','cc-by-nc-sa-4.0','agpl-3.0','gpl-3.0','gpl-3.0-or-later','lgpl-3.0','mpl-2.0','openrail','openrail++','creativeml-openrail-m','sai-nc-community','gemma','llama3.1','llama3.2','llama3','bigscience-openrail-m','breezeblue-research-and-non-commercial-license','fish-audio-research-license'}
CUSTOM_FREE={'FLUX.1 Dev','FLUX.1 Kontext Dev','SDXL Turbo','Stable Diffusion 3.5 Medium','Stable Diffusion 3.5 Large','Stable Audio Open','Hunyuan3D-Paint 2.1','XTTS v2','Hunyuan3D 2.0','Hunyuan3D 2.1','Hunyuan3D Multi-view','Hunyuan3D Multi-view Turbo','Stable Fast 3D','Fish Speech S2 Pro','Breeze TTS 2'}
def eligible(entry):
    if entry.get('krea_reference_only'):
        return bool(entry.get('source_verified') and entry.get('reference_only') and entry.get('id') in {'krea-2-raw','krea-2-turbo'} and entry.get('repo')=='Comfy-Org/Krea-2' and entry.get('license_name')=='krea-2-community-license')
    if entry.get('pixel_id'):return bool(entry.get('source_verified') and entry.get('license') in {'mit','gpl-3.0-or-later','flux-non-commercial-license'})
    if entry.get('template'):
        community={'tencent-hunyuan-community','ltx-2-community-license','ltx-2-community-license-agreement','ltx-2.x-community-license-agreement','qwen-research','flux-non-commercial-license','sam-license','nvidia-research'}
        return bool(entry.get('source_verified') and all(f.get('license') in FREE_LICENSES or f.get('license')=='other' and f.get('license_name') in community for f in entry.get('template_files',[])))
    return bool(entry.get('source_verified') and (entry.get('license') in FREE_LICENSES or entry['name'] in CUSTOM_FREE))
