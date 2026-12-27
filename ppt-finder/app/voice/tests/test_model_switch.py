"""Exercise the voice HTTP and microphone protocols without a GPU or Hub access."""

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import tempfile
from threading import Event
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import numpy as np
from starlette.datastructures import State

from app.voice import web_server as voice


DEFAULT = voice.MODEL_ID
WHISPER = "openai/whisper-small"


class ModelSwitchTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(voice.app, "state", State()))
        self.enterContext(patch.object(voice, "MODEL_CONFIG_PATH", root / "models.json"))
        self.enterContext(patch.object(voice, "VOICE_SETTINGS_PATH", root / "settings.json"))
        self.enterContext(patch.object(voice, "MODEL_NAME", DEFAULT))
        self.enterContext(patch.dict(os.environ, ROMANIAN_ASR_MODEL=DEFAULT))
        self.enterContext(patch.object(voice, "logger"))
        cuda = self.enterContext(patch.object(voice, "torch")).cuda
        cuda.is_available.return_value = True
        cuda.memory_allocated.return_value = 0
        self.resolve = self.enterContext(patch.object(
            voice, "resolve_model", side_effect=lambda model: str(root / model)
        ))
        self.load = self.enterContext(patch.object(
            voice, "load_transcriber", side_effect=self.fake_load
        ))

    @staticmethod
    def fake_load(path):
        def transcribe(audio):
            return voice.Transcript(Path(path).name, 0.01, len(audio) / voice.MODEL_SAMPLE_RATE)

        return SimpleNamespace(transcribe=transcribe), SimpleNamespace(inference_seconds=0.01), "test GPU"

    def start(self, expected="ready"):
        self.client = self.enterContext(TestClient(voice.app, raise_server_exceptions=False))
        deadline = time.monotonic() + 5
        while (status := self.status())["state"] == "loading" and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual(status["state"], expected, status)

    def status(self):
        return self.client.get("/api/status").json()

    def select(self, model):
        return self.client.post("/api/models/select", json={"model": model})

    def check_recording(self, model):
        status = self.status()
        self.assertTrue(status["ready"], status)
        self.assertFalse(status["busy"])
        self.assertEqual(status["model"], model)
        # Send calibration silence and one short utterance, then flush via Stop.
        with self.client.websocket_connect("/ws/transcribe") as socket:
            socket.send_json({"type": "start", "sample_rate": 16000})
            self.assertEqual(socket.receive_json()["type"], "calibrating")
            socket.send_bytes(np.zeros(19200, dtype="<f4").tobytes())
            self.assertEqual(socket.receive_json()["type"], "ready")
            socket.send_bytes(np.full(8000, 0.1, dtype="<f4").tobytes())
            self.assertEqual(socket.receive_json()["type"], "speech_start")
            socket.send_json({"type": "stop"})
            result = socket.receive_json()
            self.assertEqual(result["type"], "final")
            self.assertEqual(result["text"], Path(model).name)
            self.assertEqual(socket.receive_json()["type"], "stopped")

    def test_record_after_repeated_live_switches(self):
        self.start()
        self.check_recording(DEFAULT)
        for model in (WHISPER, WHISPER, DEFAULT):
            self.assertEqual(self.select(model).status_code, 200)
            self.assertEqual(voice.read_model_config()["selected"], model)
            self.check_recording(model)
        self.assertEqual(self.load.call_count, 3)

    def test_install_hub_link_then_select_and_record(self):
        self.start()
        model = "openai/whisper-tiny"
        response = self.client.post("/api/models/install", json={
            "model": f"https://huggingface.co/{model}/tree/main",
        })
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["model"], model)
        self.resolve.assert_called_with(model)
        config = self.client.get("/api/models").json()
        self.assertEqual(config["active"], DEFAULT)
        self.assertEqual(config["selected"], DEFAULT)
        installed = [m["id"] for m in config["models"] if m["installed"]]
        self.assertIn(model, installed)
        self.assertEqual(self.select(model).status_code, 200)
        self.check_recording(model)

    def test_invalid_download_keeps_config_and_recording(self):
        self.start()
        self.assertEqual(self.select(WHISPER).status_code, 200)
        before = voice.MODEL_CONFIG_PATH.read_bytes()
        self.resolve.side_effect = ValueError("incomplete checkpoint")
        response = self.client.post("/api/models/install", json={"model": "example/incomplete"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("incomplete checkpoint", response.json()["detail"])
        self.assertEqual(voice.MODEL_CONFIG_PATH.read_bytes(), before)
        self.check_recording(WHISPER)

    def test_overlapping_switch_is_rejected(self):
        self.start()
        loading, resume = Event(), Event()

        def wait_for_second_request(path):
            loading.set()
            if not resume.wait(5):
                raise TimeoutError("Second request did not complete during the model load")
            return self.fake_load(path)

        self.load.side_effect = wait_for_second_request
        with ThreadPoolExecutor(max_workers=1) as pool:
            first = pool.submit(self.select, WHISPER)
            try:
                self.assertTrue(loading.wait(5))
                self.assertEqual(self.status()["state"], "loading")
                self.assertEqual(self.select(DEFAULT).status_code, 409)
            finally:
                resume.set()
            self.assertEqual(first.result(timeout=5).status_code, 200)
        self.check_recording(WHISPER)

    def test_switch_blocked_only_during_recording(self):
        self.start()
        with self.client.websocket_connect("/ws/transcribe") as socket:
            socket.send_json({"type": "start", "sample_rate": 16000})
            self.assertEqual(socket.receive_json()["type"], "calibrating")
            self.assertEqual(self.select(WHISPER).status_code, 409)
            socket.send_json({"type": "stop"})
            self.assertEqual(socket.receive_json()["type"], "stopped")
        self.assertEqual(self.select(WHISPER).status_code, 200)
        self.check_recording(WHISPER)

    def test_unavailable_download_preserves_loaded_model(self):
        self.start()
        original = voice.app.state.transcriber
        self.resolve.side_effect = OSError("offline")
        self.assertGreaterEqual(self.select(WHISPER).status_code, 400)
        self.assertIs(voice.app.state.transcriber, original)
        self.check_recording(DEFAULT)

    def test_failed_gpu_load_restores_previous_model(self):
        self.start()

        def fail_whisper(path):
            if Path(path).name == Path(WHISPER).name:
                raise RuntimeError("out of memory")
            return self.fake_load(path)

        self.load.side_effect = fail_whisper
        self.assertGreaterEqual(self.select(WHISPER).status_code, 400)
        self.assertEqual(self.load.call_count, 3)
        self.assertEqual(self.load.call_args_list[0], self.load.call_args_list[-1])
        self.assertEqual(voice.read_model_config()["selected"], DEFAULT)
        self.check_recording(DEFAULT)

    def test_recover_from_failed_startup(self):
        self.load.side_effect = RuntimeError("model unavailable")
        self.start(expected="error")
        self.load.side_effect = self.fake_load
        self.assertEqual(self.select(WHISPER).status_code, 200)
        self.check_recording(WHISPER)

    def test_no_automatic_download_without_cuda(self):
        voice.torch.cuda.is_available.return_value = False
        self.start(expected="error")
        self.resolve.assert_not_called()
        self.load.assert_not_called()
        response = self.client.post("/api/models/install", json={"model": WHISPER})
        self.assertEqual(response.status_code, 200)
        self.resolve.assert_called_once_with(WHISPER)

    def test_settings_write_failure_does_not_block_recording(self):
        self.start()
        with patch.object(voice, "write_model_config", side_effect=OSError("disk full")):
            self.assertGreaterEqual(self.select(WHISPER).status_code, 400)
        self.check_recording(WHISPER)
        self.assertEqual(self.select(WHISPER).status_code, 200)
        self.assertEqual(voice.read_model_config()["selected"], WHISPER)
        self.check_recording(WHISPER)
