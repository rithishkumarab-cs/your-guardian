# Your Guardian
**See the danger before it happens.**

A road-conflict intelligence prototype for the IIT Madras Road Safety Hackathon (Theme 2 — Protecting Two-Wheeler Riders and Pedestrians). At bus stops and visually obstructed crossings, pedestrians and two-wheeler riders may be hidden from one another by buses, parked vehicles or roadside structures. Your Guardian aims to combine complementary camera observations and warn at-risk road users before a potential collision. The current Round 1 release analyzes recorded single-camera footage locally; it is a research prototype, not a deployed safety system.

![Your Guardian's cinematic Tamil Nadu road artwork](static/guardian-journey.webp)

## What works in this version (Round 1)

- Real YOLOX-based detection of people, cars, motorcycles, bicycles, buses and trucks.
- Persistent object tracking, short-term object memory and image-plane trajectory forecasting.
- Early advisory and critical warning stages with the involved tracks, predicted conflict point, source timestamp and measured processing delay.
- Offline voice warnings, recorded warning review, manual contact-time marking and evidence JSON export.
- Higher-resolution tiled detection; optional Windows DirectML GPU inference, with NVIDIA adapter selection.
- Cinematic driver-eye opening, simulated braking and brand reveal; moving scenic background, pause/replay, video upload and sample selection.

The animated opening is an illustrative sequence made with generated still artwork, not actual footage of a prevented crash. The actual detection pipeline processes the selected source footage independently.

## Locked final solution — planned for the finals

**Existing camera A + camera B → local Guardian intelligence → ESP32-C3 BLE broadcast → context-aware Android voice alerts.**

- **Observe and combine:** Reuse suitable roadside camera feeds, synchronize their timestamps and calibrate each view to a common road coordinate system. Fuse pedestrian and vehicle tracks to predict overlapping arrival windows at a potential conflict point, even when neither camera sees both road users.
- **Transmit:** The local AI processor sends the hazard location, affected road approach and expiry time to an ESP32-C3 (USB serial for the demo, or a local link at a pilot site). The transmitter broadcasts compact danger information using Bluetooth Low Energy (BLE), without manual Wi-Fi connection or internet access.
- **Warn:** Participating Android phones automatically scan for Guardian broadcasts. Each app compares its own GPS position, movement direction and speed with the risk zone and plays an offline voice warning only when the danger is relevant. If location uncertainty makes multiple users plausible candidates, warn those users rather than claim exact personal identification.
- **Validate:** In a controlled, low-speed two-camera demo, measure audible-warning lead time, conflict detection and false warnings, Bluetooth range, missed/late messages and end-to-end latency. Compare with single-camera prediction; do not stage an actual collision.

**Planned, not implemented in this release:** live multi-camera fusion and road calibration, ESP32-C3 transmission, and the Android receiver. The dashboard's existing voice warnings are local to the computer. Smartphone users need the app, enabled Bluetooth and appropriate permissions; unconnected users cannot receive these mobile alerts. Real-world warning coverage, adequate reaction distance and deployment approvals must be validated before use on public roads.

## Quick start — Windows (VS Code)

### Requirements

- Git and **Python 3.12 (64-bit)** recommended.
- Chrome or Edge.
- Approximately 55 MiB of bundled model files, plus a local Python environment and optional sample footage.
- CPU-only operation is supported. An NVIDIA GPU is **not required**.
- Internet is needed to clone/install dependencies/download optional clips. Analysis itself runs offline.

### 1. Clone

Accept the GitHub collaborator invitation first if the repository is private. Open PowerShell in the folder where you want the project, then run:

```powershell
git clone https://github.com/rithishkumarab-cs/your-guardian.git
cd your-guardian
```

If the repository owner chose another name, use the clone URL shown on GitHub. Open this folder in VS Code (the one containing `app.py`).

### 2. Set up the environment

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe verify_project.py
```

The official YOLOX-S and Tiny ONNX files, model license, images, voice assets and code are committed to the repository. The verifier checks the required files and both model hashes. Do not download new weights unless a missing/corrupt model is reported:

```powershell
.\.venv\Scripts\python.exe setup_assets.py --model
```

### 3. Obtain the reference clips (optional)

```powershell
.\.venv\Scripts\python.exe setup_assets.py --samples
.\.venv\Scripts\python.exe verify_project.py --require-samples
```

The samples go directly into `samples/`. You can also upload your own authorized MP4 instead. If a sample download fails, open the exact link in [samples/README.md](samples/README.md) and save it under the listed filename. The manifest documents the specific files used during development and their checksums; an upstream replacement may give different results.

These are third-party videos, and redistribution rights have not been confirmed. For that reason the repository includes the download script, source links, file manifest and test evidence rather than copying raw public-source footage into Git history. Do not commit surveillance footage, recordings, or datasets without appropriate permission.

### 4. Launch (works on ordinary CPU laptops)

```powershell
.\.venv\Scripts\python.exe app.py --backend cpu
```

Open **http://127.0.0.1:8765** if the browser does not open automatically. To stop, press Ctrl+C in the terminal. To reload updated UI files, press Ctrl+F5.

You can also double-click `start.bat` after cloning; it creates the environment and installs the CPU prerequisites if necessary. Obtain the optional sample clips separately.

### Optional: NVIDIA / compatible DirectX 12 GPU on Windows

In the **same project environment**, check whether DirectML is available:

```powershell
.\.venv\Scripts\python.exe -c "import onnxruntime as ort; print(ort.get_available_providers())"
```

If the module or `DmlExecutionProvider` is missing, install a compatible DirectML runtime in that environment. Avoid installing overlapping ONNX Runtime distributions together.

```powershell
.\.venv\Scripts\python.exe -m pip install onnxruntime-directml
.\.venv\Scripts\python.exe gpu_check.py
.\.venv\Scripts\python.exe app.py --backend directml --gpu-device auto --detail full
```

`gpu_check.py` uses `samples/normal.mp4` by default; if absent, pass `--video "path-to-video.mp4" --frame 0`. Verify the chosen device in the terminal and Processing card. If GPU initialization fails, run the CPU command above. DirectML adapter IDs can differ on each laptop. See [CINEMATIC_UPDATE.md](CINEMATIC_UPDATE.md) for mode tests and troubleshooting.

| Detail mode | Behaviour |
|---|---|
| `auto` (default) | Full frame and rotating detail scan on high-resolution inputs. |
| `off` | Full-frame inference only; fastest CPU mode. |
| `sweep` | Two overlapping tiles per sampled frame, rotated over time. |
| `full` | Full frame plus all overlapping tiles per sampled frame; highest detail, slower. |

Full detail does multiple CNN passes. GPU acceleration does not guarantee source-rate playback. Processing FPS and actual latency are shown in the dashboard. Click **Scenery** to pause decorative animation.

### Linux/macOS alternative (CPU)

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python verify_project.py
.venv/bin/python setup_assets.py --samples
.venv/bin/python app.py --backend cpu
```

The Linux CPU environment was tested; macOS compatibility depends on available Python packages and has not been tested.

## Demo — what to show the judges

1. Let the short opening play, or skip directly to the workspace.
2. Select **Road conflict** (car-to-car example), **Pedestrian crossing** (real recorded but staged footage) or upload authorized fixed-camera footage.
3. Preview, then select **Start AI analysis**. Watch the actual detection boxes, persistent IDs, paths and predicted conflict marker.
4. Amber watch is an uncertain candidate. Amber **early advisory** is a recorded warning; red **critical** is repeated forecast confirmation. Voice playback accompanies newly issued warnings.
5. Select a warning in the timeline to inspect its stored frame. After analysis, optionally mark observed contact using the original footage; the annotation is independent of the predictor. Export the evidence.
6. Run **Normal traffic** as a control. No warning on a particular clip does not mean the road is safe.

## How it works

```mermaid
flowchart LR
    A["Observed video frames"] --> B["YOLOX ONNX detection"]
    B --> C["Track identity and movement history"]
    C --> D["Causal trajectory and footprint prediction"]
    D --> E["Early advisory / critical warning"]
    E --> F["Local visual + spoken alert"]
    E --> G["Evidence timeline and review"]
```

- YOLOX uses pretrained COCO weights. No new detector was trained for this prototype.
- The custom tracker uses Hungarian assignment, observed movement and short-term memory. The conflict engine uses geometric forecasting, not a trained collision classifier.
- The engine uses available observations only, not future frames, memorized accident timestamps, or hardcoded scene IDs.

## Repository layout

```text
your-guardian/
├── app.py                 # Local server, video analysis, API, evidence
├── vision.py              # YOLOX inference, tiling and filtering
├── guardian_engine.py     # Tracking and causal conflict prediction
├── gpu_adapter.py         # Windows GPU selection
├── gpu_check.py           # Real detector benchmark
├── validate_video.py      # Command-line real-video validation
├── setup_assets.py        # Downloads and model checksum validation
├── verify_project.py      # Completeness check and safe staging
├── requirements.txt
├── start.bat
├── static/
│   ├── index.html         # Workspace, intro, analysis dashboard
│   ├── style.css          # Original layout, logo, icons
│   ├── cinematic.css      # Scenic motion and braking sequence
│   ├── app.js             # Analysis, playback, alerts, evidence
│   ├── guardian-drive.webp
│   ├── guardian-journey.webp
│   └── voice-*.wav        # Four offline spoken prompts
├── models/                # Two ONNX weights and upstream license
├── samples/               # Source links + checksum manifest; clips downloaded here
├── tests/                 # Automated tracking and GPU-selection tests
├── results/               # Selected historical validation evidence
├── CHANGELOG.md           # Prototype development milestones
├── CONTRIBUTING.md        # Team workflow
└── THIRD_PARTY.md         # Models, sources and rights
```

## Test and reproduce results

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe validate_video.py samples/conflict.mp4 --backend cpu --output results/local_conflict.json
```

A local clean Git clone of the 37-file team baseline passed all 13 unit tests and reproduced the 0.160 s advisory and 0.480 s critical warning on the reference conflict clip after copying the verified local sample into the clone. This validates the repository contents and code path, not fresh internet downloads or a teammate's device. 13 unit tests were passed for the accepted cinematic + RTX release. These are development measurements recorded on selected clips using CPU inference, not a validated independent road-safety benchmark:

| Example | First early warning (source time) | Critical warning (source time) |
|---|---:|---:|
| Car-to-car junction | 0.160 s | 0.480 s |
| Staged pedestrian crossing | 1.600 s | 1.733 s |
| Normal motorway | None observed | None observed |

See [TEST_REPORT.md](results/TEST_REPORT.md), [historical results](results/upgrade_validation.json), [example evidence export](results/upgrade_conflict_evidence.json) and the [cinematic/GPU checks](CINEMATIC_UPDATE.md). The sample clips are not a holdout evaluation dataset. Processing speed and alert timing can differ with model, hardware, sampling and video decoding.

## Current limitations / Round 2

- Estimated time to conflict is an image-plane prediction, not calibrated physical TTC or an exact stopping distance.
- A never-observed, fully occluded person cannot be located by this single-camera prototype. Multi-sensor / multi-camera fusion and direct road-user alerts are planned, not implemented in the accepted Round 1 release.
- Same-direction rear-end prediction, moving cameras, unstable tracks, crowded scenes and slight timing margins are limited.
- Alerts are local dashboard voice cues, not SMS, vehicle actuation, or a safety-critical service. Warning lead can be insufficient for braking, and no lives-saved or prevention guarantee has been validated.
- Uploaded videos stay local: the server binds to `127.0.0.1` and does not send them to external services. Only asset installation requires internet.

## Working with the team

Read [CONTRIBUTING.md](CONTRIBUTING.md) before editing. Keep the working Round 1 baseline stable; work in feature branches and open pull requests rather than modifying main directly.

See [CHANGELOG.md](CHANGELOG.md) for development milestones and [THIRD_PARTY.md](THIRD_PARTY.md) for model and video attribution. This is a hackathon team project. No blanket open-source license for original project code has been assigned yet; decide that together before publishing publicly.
