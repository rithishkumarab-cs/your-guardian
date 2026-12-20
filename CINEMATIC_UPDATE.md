# Your Guardian — Cinematic + RTX update (20 Dec 2026)

> Historical update notes. The shared GitHub repository already contains this update. Teammates who clone it should follow README.md, not the old ZIP extraction instructions below.

This is a patch for the previously updated YourGuardian project. Do not
recreate the project or delete its virtual environment, models or videos.
Stop the server first. Extract the ZIP directly into the existing folder
containing app.py. Replace matching files. The original motion/alert
engine, detector weights, alert voices, uploaded video tools and evidence
export are retained. The two generated photographic scenes are decorative,
not analyzed by YOLOX and not evidence of a real avoided accident.

## Windows PowerShell in the activated .venv

    Expand-Archive -LiteralPath "$HOME\Downloads\Your_Guardian_Cinematic_RTX.zip" -DestinationPath "." -Force
    python -m unittest discover -s tests -v

For GPU, check if the existing venv already has DirectML:

    python -c "import onnxruntime as ort; print(ort.get_available_providers())"

If the output includes DmlExecutionProvider, do NOT install another runtime.
Otherwise install the compatible package in the existing venv:

    python -m pip install onnxruntime-directml

If another ONNX Runtime distribution is already installed, avoid overlapping
packages in the same virtual environment. Check python -m pip show
onnxruntime onnxruntime-gpu onnxruntime-directml before making changes.
Current DirectML installation docs:
https://onnxruntime.ai/docs/install/

The DirectML GPU check enumerates DXGI adapters when available and prefers
the NVIDIA adapter with the largest dedicated memory. It uses the already
downloaded normal traffic sample and the real model. If the sample is
absent, use --video "your-video.mp4" --frame 0.

    python gpu_check.py

Full detail (all tiles per sampled frame):

    python app.py --backend directml --gpu-device auto --detail full

Higher-throughput alternative (two tiles per sample; 4K with six tiles
gets whole-image detail coverage over three sampled frames):

    python app.py --backend directml --gpu-device auto --detail sweep

The selected device name should appear in the Processing card and terminal.
If auto adapter enumeration fails, explicit --gpu-device 0 or
--gpu-device 1 can be tested with gpu_check.py. Do not assume the RTX is
GPU 0 or 1. Verify Task Manager > Performance > NVIDIA GeForce RTX 3050
and the actual backend name. Explicit --backend directml fails rather than
silently falling back if initialization/inference fails. Default --backend
auto still allows CPU fallback.

GPU speed and provider compatibility have not been verified on the target
Windows machine. CPU mode continues to work without any new package:

    python app.py --backend cpu --detail sweep

Open http://127.0.0.1:8765 and Ctrl+F5. Click Scenery in the header to
pause/resume the cinematic moving photo backgrounds. The intro is a
6.65-second illustrative sequence (driver-eye approach, warning, simulated
braking, brand reveal); skip at any time. It honors reduced motion.

## Validation in Linux development environment

13 unit tests passed including existing collision prediction, adapter-choice
mock and sweep scheduling. Browser test: warning/braking/logo sequence,
sample upload workflow, motion toggle, real car-to-car clip retained first
advisory at 0.160 s and critical at 0.480 s, local voice began, mobile
reduced-motion and no page errors. No target RTX GPU was available.

Exact highway frame F18 (3840×2160), one actual CPU pass per mode after
warming the detector, not an RTX benchmark:

| Mode | Detections | Time (detector only) |
|---|---:|---:|
| off | 4 | 98 ms |
| sweep (first two tiles) | 8 | 290 ms |
| full (six tiles) | 8 | 802 ms |

These numbers apply to this selected frame only. Sweep may miss small
objects in tiles not scanned on a given frame; it is not equivalent to
full detail. Full detail at 4K does seven CNN passes (full frame + six
tiles) per sample; real-time throughput is not guaranteed. The GPU
benchmark reports detector-only latency excluding decoding, tracking,
encoding and browser processing. The analysis panel shows actual total
frame latency and compute rate.

Official DirectML adapter/option documentation:
https://onnxruntime.ai/docs/execution-providers/DirectML-ExecutionProvider.html

A lower sample rate or small model can increase throughput at the cost of
motion fidelity and/or recall. No new training or automatic vehicle
braking has been added. The cinematic imagery is original AI-generated
still artwork animated with CSS, not real dashcam video. Actual analysis is
still on the user's video, independent of the intro.
