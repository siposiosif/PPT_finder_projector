"""Own the optional loopback voice server for the lifetime of PPT Finder."""
import importlib
import logging
import os
from pathlib import Path
import sys
import threading

from app.core.config import APP_DIR, get_ui_language
from app.core.resources import embedded_zip

logger = logging.getLogger(__name__)


def prepare_runtime():
    os.environ.setdefault("VOICE_PORTABLE_ROOT", APP_DIR)
    os.environ.setdefault("HF_HOME", os.path.join(APP_DIR, "model-cache"))
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    os.environ.setdefault("APP_UI_LANGUAGE", get_ui_language())
    if getattr(sys, "frozen", False):
        # Use the bootloader's private, per-run temp directory. A regular
        # search session never extracts the CUDA DLLs or imports PyTorch.
        runtime = Path(sys._MEIPASS) / "voice"
        logger.info("Preparing local speech libraries")
        with embedded_zip("voice.zip") as archive:
            for entry in archive.infolist():
                if entry.filename.startswith("Lib/"):
                    # Already imported standard packages (e.g. logging) look for
                    # submodules relative to the bootloader's package directory.
                    entry.filename = entry.filename[4:]
                    archive.extract(entry, sys._MEIPASS)
                elif not entry.filename.startswith("packages/torch/include/"):
                    archive.extract(entry, runtime)
        sys.path.extend(str(runtime / name) for name in ("DLLs", "packages"))
        importlib.invalidate_caches()
        logger.info("Speech libraries extracted")
        # Windowed PyInstaller apps have no stdout/stderr. Libraries such as
        # tqdm expect file-like streams even when progress is disabled.
        if sys.stdout is None:
            sys.stdout = open(os.devnull, "w")
        if sys.stderr is None:
            sys.stderr = open(os.devnull, "w")


def voice_config():
    prepare_runtime()
    uvicorn = importlib.import_module("uvicorn")
    app = importlib.import_module("app.voice.web_server").app
    return uvicorn.Config(
        app, host="127.0.0.1", port=int(os.environ.get("PPT_VOICE_PORT", "8765")),
        ws_max_size=2_097_152, ws_max_queue=16, log_config=None, access_log=False,
    )


class VoiceService:
    def __init__(self):
        self.lock = threading.Lock()
        self.worker = self.server = None
        self.failed = False
        self.stopping = False

    def start(self):
        with self.lock:
            if self.worker is None:
                self.worker = threading.Thread(target=self._serve, name="ppt-voice", daemon=True)
                self.worker.start()

    def status(self):
        with self.lock:
            if self.failed:
                return {"state": "error"}
            if self.server and self.server.started:
                return {"state": "ready", "url": f"http://127.0.0.1:{self.server.config.port}/"}
            return {"state": "starting" if self.worker else "idle"}

    def _serve(self):
        try:
            config = voice_config()
            uvicorn = importlib.import_module("uvicorn")
            logger.info("Starting the loopback speech server")
            with self.lock:
                if self.stopping:
                    return
                self.server = uvicorn.Server(config)
            self.server.run()
        except (Exception, SystemExit):
            logger.exception("Could not start speech recognition")
        finally:
            with self.lock:
                self.failed = not self.stopping

    def stop(self):
        with self.lock:
            self.stopping = True
            if self.server:
                self.server.should_exit = True
        if self.worker:
            self.worker.join(timeout=3)


voice_service = VoiceService()
