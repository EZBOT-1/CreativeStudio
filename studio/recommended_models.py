"""Select compatible starter models and install the approved catalog plans in order."""
import threading
import time
from pathlib import Path

from job_control import Cancelled


# Curated starter positions, based on published model design, scale and intended
# workload (not fabricated benchmark rankings). A model is selected only when
# the actual catalog says its in-app route is usable and hardware-compatible.
# Keep a stable tier when installed instead of moving another download into it.
SECTIONS = {
    'image': ('Images', (
        ('Fast', ('sdxl-turbo', 'z-image-turbo', 'flux-1-schnell', 'hidream-i1-fast', 'stable-diffusion-1-5')),
        ('Balanced', ('stable-diffusion-xl', 'stable-diffusion-3-5-medium', 'pixel-image-klein-gguf')),
        ('High Quality', ('pixel-image-klein-fp8', 'pixel-image-qwen21', 'flux-1-dev', 'qwen-image', 'hidream-i1-dev', 'stable-diffusion-3-5-large')),
    )),
    'three': ('Image to 3D', (
        ('Fast', ('triposr', 'stable-fast-3d', 'hunyuan3d-2-0')),
        ('Balanced', ('hunyuan3d-2-0', 'hunyuan3d-2-1', 'pixel-pixal-gguf')),
        ('High Quality', ('pixel-trellis-blackwell', 'pixel-trellis-gguf', 'trellis-2', 'pixal')),
    )),
    'multiview': ('Multiview to 3D', (
        ('Fast', ('hunyuan3d-multiview-turbo',)),
        ('Balanced', ('hunyuan3d-multiview',)),
        ('High Quality', ('template-3d-pixal3d-multi-views',)),
    )),
    'voice': ('Voice', (
        ('Fast', ('kokoro-82m', 'zonos3-mini', 'moss-tts-nano', 'mms-tts', 'vits')),
        ('Balanced', ('moss-tts-nano', 'zonos3-mini', 'qwen3-tts-0-6b')),
        ('High Quality', ('qwen3-tts-1-7b', 'voxcpm2', 'qwen3-tts-voice-design', 'voice_breeze')),
    )),
    'music': ('Music', (
        ('Fast', ('musicgen-small',)),
        ('Balanced', ('ace-step-1-5', 'musicgen-medium')),
        ('High Quality', ('musicgen-large', 'ace-step-1-5')),
    )),
    'chat': ('Chat', (
        ('Fast', ('qwen3-4b', 'ollama:qwen3:1.7b', 'ollama:qwen3.5:2b', 'ollama:qwen3:0.6b', 'qwen3-0-6b')),
        ('Balanced', ('ollama:qwen3.5:4b', 'ollama:qwen3:8b', 'qwen3-8b', 'ollama:qwen2.5-coder:7b')),
        ('High Quality', ('ollama:qwen3.5:9b', 'ollama:qwen3:14b', 'ollama:qwen3:8b', 'qwen3-14b')),
    )),
    'video': ('Video', (
        ('Fast', ('template-text-to-video-wan', 'template-video-kandinsky5-t2v', 'template-ltxv-text-to-video')),
        ('Balanced', ('template-video-wan2-2-5B-ti2v', 'template-video-hunyuan-video-1-5-480p-t2v-cfg-fp8', 'template-video-kandinsky5-t2v')),
        ('High Quality', ('template-video-wan2-2-14B-t2v', 'template-video-hunyuan-video-1-5-720p-t2v', 'template-video-ltx2-3-t2v', 'template-hunyuan-video-text-to-video')),
    )),
    # Only one reviewed automated install route exists for these tasks today.
    'rigging': ('Rigging', (('Balanced', ('unirig',)),)),
    'transcription': ('Transcription', (('Balanced', ('faster-whisper-turbo',)),)),
}

TIER_NOTES = {
    'Fast': 'Speed-oriented or lighter model design.',
    'Balanced': 'General-purpose model with a practical resource tradeoff.',
    'High Quality': 'Quality-oriented or larger model design; may need more resources.',
}

INSTALL_PROGRESS_FIELDS = (
    'downloaded_bytes','total_download_bytes','transfer_bytes_per_second',
    'files_completed','files_total','runtime_steps_completed','runtime_steps_total',
    'eta','eta_updated_at',
)


def report_install_progress(state, job, name, index, total):
    percent = job.get('overall_percent')
    state.update({key: job.get(key) for key in INSTALL_PROGRESS_FIELDS})
    state.update(
        message=f'{index+1}/{total} · {name} · {job["message"]}',
        overall_percent=(index+percent/100)*100/total if percent is not None else None,
        stage_percent=job.get('percent'),
        stage=job.get('stage') or ('Download' if job.get('model_download') else None),
    )


class Recommendations:
    def __init__(self, catalog, queue, ollama=None):
        self.catalog = catalog
        self.ollama = ollama
        self.queue = queue
        self.lock = threading.Lock()
        self.review = None
        self.event = None
        self.state = {}

    def choices(self):
        models = self.catalog.list()
        categories = {'image':'Images', 'three':'3D', 'multiview':'3D', 'voice':'TTS',
                      'music':'Music', 'chat':'LLMs', 'video':'Video', 'rigging':'Rigging',
                      'transcription':'Transcription'}
        for section, (label, tiers) in SECTIONS.items():
            pool = {}
            for entry in models:
                if entry['category'] != categories[section]:
                    continue
                if entry.get('gated'):
                    reason = 'Publisher access required in Manage Models'
                elif entry.get('hardware_blocked') or not (entry.get('gpu_fit') or entry.get('cpu_offload_eligible')):
                    reason = entry.get('hardware_reason') or 'Does not fit the detected hardware'
                elif not entry.get('install_enabled') or not entry.get('can_run_in_app'):
                    reason = 'Unavailable in this installer'
                else:
                    reason = ''
                pool[entry['id']] = {'id': entry['id'], 'name': entry['name'], 'installed': bool(entry['installed']),
                                     'bytes': entry.get('download_bytes') or 0, 'installable': not reason,
                                     'fit': reason or ('Estimated hardware fit' if entry.get('gpu_fit') else 'Estimated CPU offload')}
            if section == 'chat':
                if self.ollama is not None:
                    pool.update((row['id'], dict(row)) for row in self.ollama._recommended_ollama_choices())
                if 'qwen3-4b' in pool:
                    from chat_model_registry import ASSISTANT_NAME, ASSISTANT_BYTES
                    pool['qwen3-4b'].update(name=ASSISTANT_NAME+' (Qwen3 4B)',bytes=ASSISTANT_BYTES)
            chosen = []
            used = set()
            for tier, candidates in tiers:
                # Prefer a compatible curated model, including ones already installed.
                model = next((pool[ident] for ident in candidates if ident in pool and ident not in used
                              and (pool[ident]['installed'] or pool[ident]['installable'])), None)
                if model is not None:
                    model=dict(model)
                    if not model['installed'] and model['installable'] and not model['id'].startswith('ollama:'):
                        try:
                            model['download_estimate']=self.catalog.recommendation_download(model['id'])
                        except (AttributeError, OSError, ValueError, KeyError, TypeError):
                            pass  # Fall back to the publisher's model-size estimate.
                    chosen.append({**model, 'tier': tier, 'tier_note': TIER_NOTES[tier]})
                    used.add(model['id'])
            yield {'section': section, 'label': label, 'choices': chosen,
                   'missing_tiers': [tier for tier in TIER_NOTES if all(m['tier'] != tier for m in chosen)]}

    def plan(self, selection):
        if not isinstance(selection, dict) or not selection or len(selection) > len(SECTIONS):
            raise ValueError('Select at least one section and model.')
        current = {row['section']: row for row in self.choices()}
        chosen = {}
        for section, id_or_ids in selection.items():
            ids = [id_or_ids] if isinstance(id_or_ids, str) else id_or_ids
            if not isinstance(ids, list) or not 1 <= len(ids) <= 3 or any(not isinstance(ident, str) for ident in ids):
                raise ValueError('Select up to three recommended models per section.')
            if len(set(ids)) != len(ids):
                raise ValueError('Choose each model only once.')
            choices = current.get(section, {}).get('choices', [])
            for ident in ids:
                match = next((row for row in choices if row['id'] == ident and row['installable']
                              and not row['installed']), None)
                if not match:
                    raise ValueError('A selected model is already installed, no longer recommended, or no longer fits this hardware.')
                chosen[ident] = match
        return self.plan_items(chosen)

    def plan_items(self, ids, components=()):
        import shutil
        import uuid

        with self.lock:
            if self.state.get('running'):
                raise ValueError('A recommended model installation is already running.')
            plans = []
            try:
                for ident in dict.fromkeys(ids):
                    if ident.startswith('ollama:') and self.ollama is not None:
                        plan=self.ollama._recommended_ollama_plan(ident[7:])
                    else:
                        plan=self.catalog.plan(ident)
                    if plan.get('access_required'):
                        for prepared in plans:
                            self.catalog.plans.pop(prepared.get('id'), None)
                        return plan
                    plans.append(plan)
            except Exception:
                for plan in plans:
                    self.catalog.plans.pop(plan.get('id'), None)
                raise
            if self.review:
                for previous in self.review[1]:
                    self.catalog.plans.pop(previous['id'], None)
            token = uuid.uuid4().hex
            self.review = (token, plans, components)
            missing = {}
            for plan in plans:
                for file in plan['files']:
                    path = Path(file['destination'])
                    if not path.is_file() or path.stat().st_size!=file['size']:
                        missing[path] = file['size']
            extra=sum(part.get('download_bytes',0) for part in components)
            extra+=sum(plan['download_bytes'] for plan in plans if plan.get('ollama'))
            if (sum(missing.values())+extra)*1.1+2_000_000_000 > min(
                    (plan['disk_free_bytes'] for plan in plans),default=shutil.disk_usage(self.catalog.root).free if components else float('inf')):
                for plan in plans:
                    self.catalog.plans.pop(plan['id'], None)
                self.review = None
                raise ValueError('The selected models need more combined free disk space. Select fewer sections.')
            return {'token': token, 'download_bytes': sum(missing.values())+extra, 'components':list(components), 'models': [
                {'name': p['model_name'], 'bytes': p['download_bytes'], 'license': p['license'],
                 'runtime': p['runtime'], 'notice': p['notice']} for p in plans]}

    def start(self, token, approved):
        with self.lock:
            if approved is not True or not self.review or self.review[0]!=token:
                raise PermissionError('Review and approve the selected models first.')
            if self.state.get('running'):
                raise ValueError('A recommended model installation is already running.')
            _, plans, components = self.review
            self.review = None
            self.event = event = threading.Event()
            self.state = state = {'running': True, 'message': 'Preparing selected model installations.'}

            def work():
                failures = []
                try:
                    if components:
                        from runtime_setup import install_components
                        while not self.catalog.runtime_lock.acquire(timeout=.3):
                            if event.is_set():
                                raise Cancelled()
                        try:
                            errors, skipped=install_components(self.catalog.app,state,event,components)
                        finally:
                            self.catalog.runtime_lock.release()
                        failures.extend(name+' · '+error for name,error in errors)
                        failures.extend(skipped)
                    for index, plan in enumerate(plans):
                        if event.is_set():
                            raise Cancelled()
                        ident = plan['model_id']
                        name = plan['model_name']
                        try:
                            if plan.get('ollama'):
                                self.ollama._install_recommended_ollama(
                                    plan['ollama'],lambda job:report_install_progress(state,job,name,index,len(plans)),event)
                                continue
                            if self.catalog.installed(self.catalog.get(ident)):
                                continue
                            result = self.catalog.install(plan['id'], True, task_panel_visible=False)
                            if result!='Verified installation started.':
                                failures.append(name + ' · ' + result)
                                continue
                            while self.catalog.job_state(ident)['running']:
                                job = self.catalog.job_state(ident)
                                report_install_progress(state,job,name,index,len(plans))
                                if event.wait(.35):
                                    self.catalog.cancel(ident)
                                    while self.catalog.job_state(ident)['running']:
                                        time.sleep(.25)
                                    raise Cancelled()
                            if self.catalog.job_state(ident).get('overall_percent')!=100:
                                failures.append(name + ' · ' + self.catalog.job_state(ident)['message'])
                        except Cancelled:
                            raise
                        except Exception as error:
                            failures.append(name + ' · ' + str(error))
                    if failures:
                        raise RuntimeError('Some installations failed. ' + ' | '.join(failures))
                    state['message'] = 'Recommended models installed for the selected sections.'
                finally:
                    for plan in plans:
                        self.catalog.plans.pop(plan['id'], None)

            self.queue.submit('recommended-models', 'Install recommended models', work, state, event, resource='cpu')
            return 'Added to Tasks.'

    def cancel(self):
        if self.event:
            self.event.set()
        return 'Cancel requested.'
