"""Native picker bridge for the local Training Studio and its persisted datasets."""
from hashlib import sha256
from pathlib import Path
import os
import threading

from training_datasets import TrainingDatasets
from training_launch import TrainingLaunchApi
from training_caption import TrainingCaptionApi
from training_model_registry import TrainingModelsApi
from training_sample import TrainingSampleApi
from training_quality import TrainingQualityApi
from language_training import LanguageTrainingApi
from training_media_datasets import MediaTrainingApi

_SESSION_LOCK = threading.Lock()


def _choose_folder():
    import webview
    if not webview.windows:
        raise ValueError('Open Creative Studio desktop to choose a folder.')
    paths = webview.windows[0].create_file_dialog(webview.FileDialog.FOLDER, allow_multiple=False)
    return Path(paths[0]) if paths else None


class TrainingStudioApi(TrainingLaunchApi, TrainingCaptionApi, TrainingModelsApi, TrainingSampleApi, TrainingQualityApi, LanguageTrainingApi, MediaTrainingApi):
    """Add this mixin to the localhost desktop Api; never expose it to LAN routes."""

    def _training_store(self):
        app = Path(self._training_app_directory).resolve()
        scope = sha256(str(app).casefold().encode('utf-8')).hexdigest()[:20]
        private = Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local')
        private = private / 'CreativeStudio' / 'TrainingDatasets'
        private.mkdir(parents=True, exist_ok=True)
        return TrainingDatasets(private / scope)

    def training_dataset_list(self):
        return self._training_store().list()

    def training_dataset_open(self, dataset_id):
        return self._training_store().load(dataset_id)

    def training_dataset_import(self, name, validation_percent, seed, import_captions):
        if not _SESSION_LOCK.acquire(blocking=False):
            raise ValueError('Wait for the current Training Studio file operation to finish.')
        try:
            chosen = _choose_folder()
            if chosen is None:
                return None
            return self._training_store().create(name, chosen, validation_percent, seed, import_captions)
        finally:
            _SESSION_LOCK.release()

    def training_local_plan(self, dataset_id, task, mode, assisted='balanced', expert=None):
        from training_planner import make_plan
        home, config = self._training_config()
        return make_plan(Path(self._training_app_directory), dataset_id, task, mode, assisted, expert,
                         store=self._training_store(), setup=self.training_setup_status(), timing_home=home, timing_config=config)

    def training_dataset_caption(self, dataset_id, image_id, caption):
        if not _SESSION_LOCK.acquire(blocking=False):
            raise ValueError('Wait for the current Training Studio file operation to finish.')
        try:
            return self._training_store().set_caption(dataset_id, image_id, caption)
        finally:
            _SESSION_LOCK.release()


    def training_dataset_split(self, dataset_id, validation_percent, seed):
        if not _SESSION_LOCK.acquire(blocking=False):
            raise ValueError('Wait for the current Training Studio file operation to finish.')
        try:
            return self._training_store().configure(dataset_id, validation_percent, seed)
        finally:
            _SESSION_LOCK.release()

    def training_dataset_export(self, dataset_id):
        if not _SESSION_LOCK.acquire(blocking=False):
            raise ValueError('Wait for the current Training Studio file operation to finish.')
        try:
            chosen = _choose_folder()
            if chosen is None:
                return None
            return self._training_store().export(dataset_id, chosen)
        finally:
            _SESSION_LOCK.release()











