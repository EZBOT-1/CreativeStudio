"""Conservative suitability estimates; a benchmark is not a prerequisite."""
# Working-set estimates for the app's existing recipes, not publisher minima.
PROFILES={
 'voice_qwen':(7,16),'voice_breeze':(11,32),'image':(8,16),'music':(8,24),
 'pixal':(12,48),'trellis':(12,48),'rig_ai':(12,32),'llm':(0,8),
 'hy3d20':(8,16),'hy3dmv':(8,16),'hy3dmvturbo':(8,16),'hy3d21':(10,24),
 'sdxlturbo':(8,16),'sdturbo':(6,12),'dream8':(6,12),'dreamxl':(8,16),
}
SMALL={'TripoSR':(6,12),'VITS':(1,4),'MMS-TTS':(1,4),'Kokoro 82M':(2,4),
 'Piper TTS':(0,2),'Chatterbox Original':(6,12),'Chatterbox Multilingual':(8,16),'Chatterbox Turbo':(6,12),
 'F5-TTS':(6,12),'E2-TTS':(6,12),'MusicGen Small':(4,8),'MusicGen Medium':(8,16),'AudioLDM 2':(6,12)}
def recommend(entry,hardware,validated=False):
    if not hardware.get('cuda_driver_detected'):return False,'No compatible NVIDIA GPU detected; CPU-capable options remain available in All Models.'
    gpu=max((g.get('vram_gb') or 0 for g in hardware.get('gpus',[])),default=0);ram=hardware.get('ram_gb') or 0
    if entry.get('hardware_blocked') or not (entry.get('generate_enabled') or entry.get('install_enabled')):return False,'Setup or hardware requirements are unresolved.'
    if validated:return True,'Inference previously passed on this hardware.'
    profile=PROFILES.get(entry.get('legacy_id')) or SMALL.get(entry['name'])
    if entry.get('pixel_working_vram'):profile=(entry['pixel_working_vram'],entry.get('ram_gb',32))
    if entry.get('template'):
        name=entry['name'].lower()
        if '1.3b' in name:profile=(10,24)
        elif 'ltxv' in name:profile=(10,24)
        elif 'pixal3d' in name:profile=(12,48)
        elif 'triposplat' in name or entry['id'].startswith('template-3d-idol-'):profile=(12,32)
        elif '5b' in name:profile=(12,32)
    if not profile and entry.get('parameters'):
        weight=entry['parameters']*2/1e9;profile=(round(weight*1.3+2,1),max(8,round(weight*1.5+4,1)))
    if not profile:return False,'No defensible working-memory estimate yet.'
    vram,system=profile
    if gpu+.1>=vram and ram>=system:return True,f'Estimated fit: about {vram:g} GB VRAM and {system:g} GB RAM for this recipe. Not a benchmark or guarantee.'
    return False,f'Estimated working memory: about {vram:g} GB VRAM and {system:g} GB RAM; offloading or a smaller variant may be needed.'
