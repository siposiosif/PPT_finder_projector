# Romanian speech recognition

Select **Voice** in PPT Finder or start the application with `--voice` to prepare speech recognition before a service. The window opens when the local voice server is listening. Wait for the model status to show it is ready before recording. Voice uses the selected application language, GPU model configuration and local model cache. It forwards detected Bible references to the operator for review.

The default model is [NVIDIA Parakeet TDT 0.6B v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3). It runs on CUDA in FP16. Use the model settings for Whisper, other compatible models or a local model directory. Download the model ahead of an offline service and allow several GB for model files.

Stop the microphone or pause playback before changing models. Select a preset and press **Use model**, or paste a Hugging Face model ID such as `openai/whisper-tiny`, its model page link, or a local Transformers folder and press **Install / add**. That adds the model to the list and selects it. Press **Use model** to activate it and wait for **GPU ready** before starting the microphone again. No restart is required.

The app reuses complete cached models offline. If a switch fails, check the active model name in the footer. The app keeps the previous model available or reloads it if GPU initialization failed. A model must include compatible Transformers weights, audio processor and tokenizer files. GGUF or NeMo files alone cannot be used.

## Recording and playback

Press **Pornește microfonul**, grant microphone access and remain quiet for calibration. Audio is resampled to 16 kHz. Only one recording, playback or file transcription can run at a time. Opening Voice does not activate the microphone.

To compare playback with the transcript, select an audio or video file up to 250 MB and two hours, or provide a YouTube URL. The playback settings control silence detection and maximum segment length. Speech is transcribed locally. Bible lookup can send transcript fragments to Resurse Creștine. YouTube playback and online Bible lookup require a connection.

To preload a trusted sample, set `$env:ROMANIAN_ASR_SAMPLE` to its absolute path before launching PPT Finder. The operator's Voice button follows the configured port automatically.

## Diagnostics

For console diagnostics, use PowerShell in the `ppt-finder` directory with the environment from [the build instructions](../../../README.md) activated.

```powershell
python ppt_finder.py --voice-cli --smoke-test
python ppt_finder.py --voice-cli --list-devices
python ppt_finder.py --voice-cli --device 3
```

The default input is marked with `*`. Press Ctrl+C to stop recording. Use `--update-seconds 0.5` for more frequent partial results, `--threshold 0.02` for a noisy room, or `--fp32` when testing FP16 compatibility. The real-time factor is inference time divided by audio duration.

The default voice status endpoint is `http://127.0.0.1:8765/api/status`. Check the `ready`, `state`, `error` and `busy` fields. The service returns HTTP 503 while the model is unavailable and HTTP 409 when another session is active. The WebSocket test in `tests/websocket_smoke.py` sends generated audio to a ready server on the default port.

Run the model and interface regression tests from `ppt-finder` with the voice dependencies installed. These tests use temporary settings and simulated downloads, GPU inference and microphone access.

```powershell
python -m unittest discover -s app/voice/tests -v
node --test tests/voice_ui.test.cjs
```
