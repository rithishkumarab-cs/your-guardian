# Your Guardian
**See the danger before it happens.**

IIT Madras Road Safety Hackathon · Theme 2: Two-Wheelers and Pedestrians

A pedestrian steps past an obstruction. An approaching rider cannot see them.
A roadside camera may see one or both road users; another camera can provide
the missing perspective. Guardian aims to connect these observations, predict
a possible conflict and warn the affected approaches before contact.



## Locked solution

**Camera observations → local Guardian intelligence → approach-facing roadside warnings.**

There is no required phone, mobile app, Bluetooth pairing, driver identity or
vehicle connectivity. A single suitable camera can be sufficient; multiple
calibrated cameras can cover divided views. The intended physical pilot uses
a local processor and compact controller-driven roadside warning displays
at selected high-risk locations. The outward-facing message must be relevant
to the approach (for example, slow down for the rider or wait for the
pedestrian). Real placement, visibility, message design and fail-safe
behaviour require road-authority approval and controlled validation.

| Implemented for Round 1 | Planned for the finals / controlled pilot |
|---|---|
| Recorded video, genuine pretrained YOLOX-S detections and causal tracking | Synchronized independent camera feeds, common ground-plane calibration |
| Two disjoint masked inputs from one source; separate and fused prediction | Cross-camera association and measured trajectory/conflict timing |
| Two configurable **virtual** roadside outputs, expiry and unavailable states | Physical direction-facing devices and local controller communication |
| Local voice cues, exact warning-frame review and evidence export | Measured warning receipt, latency, visibility, false alarms and usable reaction margin |

This is **not** an independent multi-camera deployment, physical roadside
warning system, or validated crash-prevention system. A person unseen by
every sensor cannot be reliably detected. Camera-free sites are out of
scope unless suitable sensing is installed.

## Run it in VS Code (Windows)

If you already have the working `.venv`, models and clips, **skip setup**.

```powershell
python -B -m unittest discover -s tests -v
python app.py --backend directml --gpu-device auto
```

For a CPU-only laptop:

```powershell
python app.py --backend cpu
```

Open http://127.0.0.1:8765 if the browser does not launch. Stop with Ctrl+C.
Ctrl+F5 refreshes updated browser files. The default optimized pipeline
preserves detector inputs, confidence/NMS and sampling. Use
`--pipeline legacy` if the optimized version is slower or produces different
results on your machine.

### Fresh teammate setup

Use Python 3.12 (64-bit) and Git; accept the repository invitation first
if private. Clone the team's repository and open the folder containing
`app.py`:

```powershell
git clone https://github.com/rithishkumarab-cs/your-guardian.git
cd your-guardian
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe verify_project.py
.\.venv\Scripts\python.exe setup_assets.py --samples
.\.venv\Scripts\python.exe verify_project.py --require-samples
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe app.py --backend cpu
```

Use the clone URL shown on GitHub if it differs. The full team baseline
contains the model files and verifier; `setup_assets.py --model` restores
missing official weights. Do not re-download valid weights. The sample
files are optional and may be replaced by authorized fixed-camera footage.
Internet is required for initial dependency/asset installation, not replay.

DirectML is optional on Windows. In the existing environment check
`python -c "import onnxruntime as ort; print(ort.get_available_providers())"`.
Install a compatible `onnxruntime-directml` only if necessary; do not install
overlapping ONNX Runtime packages. `--gpu-device auto` prefers NVIDIA;
the adapter ID and performance vary by machine. CPU-only operation is
supported. For detailed controls see `--help`. Full detail adds CNN passes;
no real-time performance is promised. On Linux use the equivalent
`.venv/bin/python` and CPU backend. macOS has not been tested.

## Judge walkthrough

1. Open the product directly to the workspace. The static mountain-bend visual is an illustration, not a model result. There is no introductory animation or skip button.
2. Choose **Road conflict**, **Pedestrian crossing** (staged recorded footage), or **Normal traffic**, or upload a clip.
3. The portal defaults to **Cooperative replay · two virtual views**. Adjust the left/right or top/bottom split to separate approaches. **Single camera · baseline** remains available. The split is not a second physical camera.
4. Click **Start analysis**. Tracking boxes, movement paths and local voice warning playback are always enabled across all scenarios (audio depends on browser/device availability). The detector produces persistent IDs, projected paths and the conflict marker. Amber watch means evidence is still being gathered; advisory and critical are emitted warning stages.
5. Watch **Roadside warnings**: active virtual commands are selected by approach and audience, not merely by camera provenance. Missing evidence, expiry, pause and end do not authorize crossing.
6. Read **Analysis results** when decoding ends. Counts are computed from this run: sampled frames, unique warning episodes, warning events and activated display slots. The first warning time is source time; the displayed time to conflict is a projected video-based estimate, not actual collision lead. Partial footage is labeled as such. Detailed replay timing, including exhausted or negative response budgets, remains in the downloaded JSON.
7. Select **Review first warning** or a timeline event. The exact recorded frame, historical display messages and forecast are shown. Manual contact/outcome annotations are no longer collected by the dashboard. Return to **Results** and open **View findings**. The white report presents measured run totals, first-warning timing, cooperative comparison, actual recorded event frames, virtual display commands and processing results. Open during a run to pause and inspect a fixed snapshot. **Download JSON** in the report retains the machine-readable evidence and model/backend metadata.
8. Run the normal clip as a control. Zero warnings on one clip is not a safety or general accuracy claim.

## Current pipeline

```mermaid
flowchart LR
 A["Recorded road footage"] --> B["Two restricted inputs or one baseline"]
 B --> C["YOLOX detection + track history"]
 C --> D["Causal conflict forecast"]
 D --> E["Approach-based virtual warnings"]
 D --> F["Warning timeline + results"]
 E --> F
```

- **Detection:** official pretrained YOLOX COCO ONNX (no new trained detector).
- **Tracking:** custom Hungarian assignment, approximate ground-contact anchors, motion history and short memory using NumPy/SciPy.
- **Forecast:** original geometric prediction plus multi-window motion agreement, with the original engine in shadow. This is image-plane prediction, not calibrated physical TTC or a collision classifier.
- **Routing:** latest observed location, converging heading and configured audience; no personal identity. Independent approach mapping can be changed in Advanced settings.
- **Performance:** FP32 model and thresholds unchanged, reusable buffers and early rejection of low-score candidates, same sample and tile schedule, one loaded model session reused where valid. Preview paint can trail analysis; no inference frames or warning records are skipped.
- **Evidence:** run summary from backend counts, measured compute stages and source timestamps; browser exports JSON with event tracks, predicted point, commands, routing transitions, limitations, calculated timing budgets, and explicit complete/partial status. Legacy manual-outcome fields remain null/empty for schema compatibility.

### Latest verified Round 1 results

Checksum-verified reference clips and YOLOX-S, **OpenCV CPU**, cooperative
left/right 50%, detail off (equivalent to auto for these resolutions).
Each available sampled frame was reprocessed in Improvement 05.

| Clip | Sampled frames | Conflict episodes | Warnings / cross-view | Virtual displays activated | First warning (source) | First projected margin |
|---|---:|---:|---:|---:|---:|---:|
| Junction conflict | 75 | 1 | 2 / 2 | 2 | 0.160 s | 0.663 s |
| Staged pedestrian | 31 | 1 | 1 / 1 | 2 | 1.600 s | 0.634 s |
| Normal traffic | 269 | 0 | 0 / 0 | 0 | — | — |

The junction also escalated to critical at 0.480 s. Both junction and
pedestrian forecasts were **under one second at first warning**; adequate
reaction/braking time and observed crash lead are not established. The
pedestrian decoder ended before the reported frame count: all 31 available
sampled frames were processed, but the run is explicitly partial. The
normal clip is one negative control, not a measured false-positive rate.

49 automated tests passed. Exact unrounded detection and causal-output
digests for all 375 sampled frames match Improvement 04. The final separate
CPU run measured 2.674, 2.655 and 2.413 processed FPS (junction,
pedestrian, normal), below sampled source rates. Actual GPU throughput
remains to be tested on the RTX laptop. Prior legacy/optimized benchmarking
found 52–57% lower CPU preparation + post-processing time with mixed
overall CPU throughput, not a uniform or measured GPU speedup.

### Reproduce the evidence

```powershell
python -B -m unittest discover -s tests -v
python validate_video.py samples/conflict.mp4 --backend cpu --detail off --mode cooperative --audit --stdout-only
python validate_video.py samples/pedestrian.mp4 --backend cpu --detail off --mode cooperative --audit --stdout-only
python validate_video.py samples/normal.mp4 --backend cpu --detail off --mode cooperative --audit --stdout-only
```

For the actual GPU performance comparison, close the portal first so it
does not hold another model session, then:

```powershell
python validate_video.py samples/conflict.mp4 --backend directml --gpu-device auto --mode cooperative --compare-pipelines --stdout-only
```

The exact-output audit compares unrounded detector labels/scores/boxes and
causal outputs, excluding wall-clock timing and the additive run summary.
It is **not** a ground-truth precision/recall evaluation. The report includes
the run summary and checks its counts against the recorded event stream.
`--stdout-only` avoids creating a report file; omit it and pass `--output`
if you want a JSON report. A source cutoff is explicitly partial.

## Limitations and next steps

- No physical collision prevention, injury/death reduction, delivery range,
  calibrated braking distance or ground-truth detection accuracy is established.
- Same-perspective masking tests the combination of divided observations.
  Separate cameras require spatial calibration, synchronization, field-of-view
  planning and identity association. Mask edges can hide or cut an object.
- First-warning time is source-video time, never a verified crash timestamp.
  Response estimate subtracts frame computation/replay backlog and assumed
  150 ms delivery; the 2.5 s reaction assumption is not a validated stopping rule.
- Current reference results do not establish night, rain, glare, dense traffic,
  rural unknown layouts, moving-camera or fully occluded user performance.
- A pilot needs camera coverage, local power and data transport, verified
  physical warning latency and readability, fail-safe hardware/watchdog and
  maintenance by an authorized road/CCTV operator. Validate at controlled
  low speeds without staging a collision.
- No unconnected road user receives a physical warning in this Round 1 build.
  The virtual outputs and local dashboard voice are demonstrations.

## Repository and team workflow

| Existing path | Purpose |
|---|---|
| `app.py` | Local HTTP API, frame pipeline, run evidence |
| `vision.py`, `gpu_adapter.py` | Detector, detail passes, DirectML adapter |
| `guardian_engine.py` | Tracking, prediction, cooperative replay, routing |
| `static/` | Light dashboard, illustrated bend sequence, offline speech |
| `validate_video.py`, `tests/` | Real-video evidence and automated regression |
| `models/`, `samples/` | Official weights and reference footage manifest |

Use feature branches and review changes before merging. The local server
binds to 127.0.0.1. Uploaded footage is processed locally, not sent to
third-party APIs. See [CONTRIBUTING.md](CONTRIBUTING.md),
[CHANGELOG.md](CHANGELOG.md), [THIRD_PARTY.md](THIRD_PARTY.md) and
[samples/README.md](samples/README.md) in the full team repository.

**Credits:** Megvii YOLOX official pretrained weights; OpenCV, NumPy, SciPy,
ONNX Runtime DirectML (optional). Reference videos: ACCIDENT benchmark
(two-car junction), Woven Traffic Safety/WTS (staged pedestrian), and Roboflow
Supervision (normal traffic), documented with source URLs and hashes in
`samples/manifest.json`. Third-party redistribution permissions have not
been confirmed; use authorized footage/downloads and credit sources.
The AI-generated mountain-bend illustration and voice prompts are illustrative assets, not
real crash-prevention evidence.

## Improvement 05 — submission readiness

The existing visual design is preserved. Removed the uncalibrated manual
speed/distance calculator; moved diagnostic comparison and processing
details into expandable sections. Results use the same cards and typography.
The summary is computed at runtime from observed results, not fixed demo
numbers. Evidence export schema v2 includes backend run summary and separate
manual review annotations; paused, error and incomplete runs cannot be
reported as complete. Recorded warnings never re-activate simulated
roadside devices outside historical review.

Real local HTTP checks verified live summary updates, advisory/critical
warning outputs and fresh-session reset. The actual JavaScript was tested
in a mocked DOM with real HTTP frames and complete reference reports:
completion, paused export, zero-warning run, incomplete/empty source,
historical review, contact controls, return to results, and evidence export.
The local Chromium executable was missing, so actual browser layout and
Windows RTX performance still require laptop confirmation.

<details>
<summary>Historical engineering verification (Improvements 01–04)</summary>

### Engineering improvement 1 — cooperative split-view replay

From the Workspace, open a sample or upload your video. In the Analysis page,
select **Cooperative replay · two virtual views**, choose Left/right or Top/bottom and
set the boundary (15–85%) before starting. The preview shows where the split
will occur. The **Single camera · baseline** mode remains available.
For a first trial, use the supplied Road conflict video with Left/right, 50%.

One recording supplies two synchronized, disjoint masked image inputs. The
YOLOX detector runs independently on each input; it never receives the
unrestricted frame in this mode. The two local trackers/risk engines and
the fused tracker/risk engine use only those detection results. Split-edge
fragments are rejected rather than treating a single cut object as two
road users. The full image is displayed only as the fused visualization.
Camera A/B labels identify the latest actual observation, and cross-view
alerts require two currently observed tracks from different inputs.

The evidence panel compares first warning timestamps and counts for A only,
B only, and the combined engine. These are first warnings of any pair within
each mode, not necessarily the same pair. The separately counted cross-view
events identify when both views contributed to a fused alert. Simulated
region outputs advise caution; they are not actual roadside devices.
The exported JSON includes the split configuration and comparison summary,
with per-event source provenance. Absence of a warning never means safe.

This is a software-only, same-perspective proof of coordination, not a
validated independent-camera deployment. Separate camera calibration, clock
synchronization, field-of-view overlap, transport delay and hardware delivery
remain future work. Processing both inputs costs additional inference time;
use the existing DirectML command, and judge the measured FPS/latency honestly.
No physical speed, stopping distance or crash reduction is established.

Run the existing test command:
```powershell
python -B -m unittest discover -s tests -v
```

Development check for this update (official YOLOX-S ONNX SHA-256 verified,
OpenCV CPU, detail off, left/right 50%, default sampled frame rate):

| Reference clip | Scope | A only | B only | Fused events | First cross-view warning |
|---|---|---:|---:|---:|---:|
| Road conflict | Full clip, 75 sampled frames | 0 | 0 | 2 (1 episode) | 0.160 s source time |
| Staged pedestrian | First 25 sampled frames, through 1.600 s | 0 | 0 | 1 | 1.600 s source time |
| Normal traffic | First 20 sampled frames, through 1.520 s | 0 | 0 | 0 | None |

At the junction's first warning, the projected time to conflict was 0.663 s;
the critical warning occurred at 0.480 s source time with a 0.279 s forecast.
The full junction replay averaged 2.78 processed FPS on the test CPU
(12.5 sampled FPS required), so this is not real-time delivery evidence.
The staged pedestrian and motorway results are partial-clip checks, not
accuracy or false-positive-rate measurements. No actual crash timing or
prevented injuries were established. The five new deterministic fusion tests
and the 13 original tests passed (18 total).

### Engineering improvement 2 — actionable early prediction

The original `ConflictEngine` is retained as an independent shadow engine.
The active `EnhancedConflictEngine` receives exactly the same tracks, source
timestamps and frame sizes as the original. In cooperative mode, this is true
for each local view and the fused scene; no unrestricted detector is added.
The original 4-second imminent-prediction behavior remains a fallback.

The extended forecast uses the existing robust weighted motion fit on up to
0.85 seconds of observations plus a separate recent 0.40-second fit. At least
five observations, sufficient time span, stable direction/speed and low fit
residual are required. The four combinations of these two fits for the two
road users must agree on same-time approximate footprint overlap, arrival
at a common conflict region, and a bounded spread of entry times. Only then
can an earlier advisory use a forecast horizon of up to 6 seconds. The
existing causal persistence and episode logic still requires repeated
consistent forecasts. There is no source filename, crash timestamp, future
frame or hardcoded conflict location in any prediction. These thresholds are
general heuristic engineering choices, not a trained trajectory model or a
statistically calibrated probability. Longer extrapolations can be wrong;
the system updates continuously and withdraws a warning when risk clears.

The forecast entry window is a sensitivity envelope across the four motion
hypotheses with residual allowance, not an empirical confidence interval.
When unsupported the interface says "Not corroborated" and uses the
original-motion fallback. Same-place paths with different arrival times do
not alone establish a conflict. The existing exclusion of same-direction
following, uncertain identities and missing peers limits coverage.

For each actual warning, Guardian estimates a conservative timing budget:

```
available = earliest supported forecast - max(frame compute delay, replay compute backlog)
            - assumed warning delivery delay
```

The backlog already includes frame compute; do not add it twice. When no
corroborated range exists, the original nominal forecast is used. Delivery
delay is a disclosed 150 ms what-if assumption, not measured roadside
delivery; the reaction benchmark is the existing 2.5 s assumption. Browser,
network, real camera age and physical hardware delays remain unmeasured.
A negative estimate does not prove that a collision has occurred. Even if
the budget is inadequate, a credible alert is still emitted. A reaction
budget is never proof of braking or prevention; metric stopping feasibility
requires calibrated distances, vehicle speed, road conditions, and verified
warning receipt. The earlier optional assumption-only speed/distance calculator was removed
in Improvement 05 because this prototype is not metrically calibrated.

The existing Conflict intelligence and Processing panels show the range,
remaining response budget and same-track first warning comparison. Original
and enhanced warning generators run concurrently on the same observed track
IDs, each with its own persistence and episode state. The first warning time
for each pair is compared once; positive source-time gain means the enhanced
engine warned earlier. Unmatched pairs are reported separately, not counted
as gains or false alarms. The findings report's JSON includes both engines' first-pair
records and timing budgets. This is not an accuracy assessment; no labels
or actual contact time are inferred from the comparison. On review after
completion, the pair comparison uses the completed replay, while the
recorded forecast is unchanged.

Reproduce both algorithms on the same clip in one run (no report file needed):

```powershell
python validate_video.py samples/conflict.mp4 --backend directml --gpu-device auto --detail off --mode cooperative --axis vertical --split 0.5 --stdout-only
python -B -m unittest discover -s tests -v
```

Use `--backend cpu` for the configuration used in the development replay.
Use `--mode single` to compare on unrestricted single-camera detections.
`--stdout-only` avoids creating an output file. By default the dashboard
compares both engines automatically. Replaying slowly is not real-time
warning delivery. No new model, package, or sample video is required.

Development evidence: 27 automated tests passed (18 existing, 9 new),
including a deterministic long crossing trajectory in which the original
first warning was at 3.000 s and enhanced at 1.000 s (2.000 s source-time
gain). The synthetic masked-view fixture yielded the same gain, with zero
local-only warnings. These fixtures validate causal algorithm behavior,
not real-video accuracy or collision prevention. Tests also cover different
arrival times, parallel/stationary motion, uncertain detections, turning,
missing peers, original imminent-warning behavior, and delay accounting.
Both single and cooperative HTTP paths and the comparison validation
command passed on actual YOLOX detections.

Real-video paired development replay: official YOLOX-S and the three
reference files verified against their recorded SHA-256 checksums.
OpenCV CPU, detail off, left/right 50% cooperative inputs, same sampled
observations and shared tracker for original and enhanced prediction.

| Clip | Sampled frames | Original events | Enhanced events | First warning (original / enhanced source time) | First enhanced projected TTC | Processed FPS |
|---|---:|---:|---:|---|---:|---:|
| Road conflict (full) | 75 | 2 | 2 | 0.160 / 0.160 s | 0.663 s | 2.60 |
| Staged pedestrian (available decoded frames) | 31 | 1 | 1 | 1.600 / 1.600 s | 0.634 s | 2.75 |
| Normal traffic (full) | 269 | 0 | 0 | None / None | — | 2.39 |

In the two warning clips, each engine recorded one episode per clip, with
the same first warning for the same track pair. The enhanced events were
original-motion fallbacks, not extended forecasts. There was **no measured
real-video lead-time gain** on these clips. The junction case was already
warned at the earliest usable three-observation timestamp. The pedestrian
file has inconsistent metadata (118 reported frames; ffprobe independently
read 61 frames in a 2.024 s video stream); the decoder supplied 31 sampled
frames, through source time 2.000 s. No unseen footage was fabricated.
The normal clip was decoded completely and generated no warnings; this
single control is not a validated false-positive-rate evaluation.

The compute-only backlog in this CPU replay exceeded the available
forecast time for both first alerts; neither warning demonstrated an
actionable reaction window. The tests were development checks, not a
representative independent safety benchmark. DirectML throughput and real
roadside delivery have not been validated in this environment. The
implementation requires longer lead-in footage and good camera coverage
to establish whether extended forecasts improve real-road notice time.

### Engineering improvement 3 — intelligent virtual roadside warnings

The new `WarningRouter` receives only the **active** advisory/critical
conflict predictions, along with the two currently visible tracked road
users. It is used in both single-camera and cooperative replay. It does not
change the detection model, the tracking algorithm, the two comparison
engines, or their warning timestamps.

Before analysis, optionally expand **Advanced · roadside mapping** in the existing
video controls. The preview overlays the independent device boundary while
this section is expanded; collapse it to inspect the camera split instead.
The default is left/right at 50%, both displays available, any audience and
any converging heading. The operator can choose a different display boundary
(15–85%), top/bottom, an audience (pedestrians, vehicles or any), and an
image-plane heading (left/right/up/down or any converging). Device settings
are locked during the replay. These are illustrative rectangular approach
regions, not calibrated site-specific lanes or physically located signs.

Routing uses the latest observed ground anchor, observed motion toward the
predicted conflict region, audience and configured heading. Camera source
labels are retained only as provenance. For instance, a track from Camera B
can be served by Display A if its anchor lies in the configured A region.
A stationary pedestrian can be routed by an unrestricted heading if the
original prediction has sufficient evidence; a directional restriction
requires observed motion.

| Observed participant / counterpart | Simulated display message |
|---|---|
| Pedestrian / vehicle | WAIT — APPROACHING VEHICLE |
| Vehicle / pedestrian | SLOW DOWN — PEDESTRIAN AHEAD |
| Vehicle / vehicle | SLOW DOWN — CROSSING TRAFFIC |
| Mixed pedestrian/vehicle requests for one display | CAUTION — ROAD USER CONFLICT |

Both correctly mapped approaches are notified. Critical requests take
priority over advisory requests, then shortest predicted conflict time;
all accepted targets are preserved in evidence. Conflicting instructions
for a mixed audience are replaced with a generic caution. Unmatched or
disabled targets are explicitly recorded; they do not prevent another
eligible approach from receiving a command. No warning is inhibited just
because the response budget is short. The local dashboard voice alert
remains a separate demonstration, not actual roadside delivery.

Each simulated device command contains a device ID, sequence, state,
message, level, source issue/expiry time, and TTL. Diagnostic target
identities/labels and routing reasons are separate evidence. Only active
commands carry a message. Devices are cleared immediately when there is no
supported current warning; memory-only and watch forecasts cannot activate
them. Disabled devices, insufficient current observations, and replay
end are represented as unavailable, never as clearance to proceed.
The one-second TTL is a configurable-design assumption encoded in the
prototype, not a validated road-safety setting. Source-time validity is
refreshed only by a supported new frame. The browser also clears the
simulated cards after one second without an update, on pause, error or
end. Historical alert review is explicitly marked "Recorded" and is not
live output. A real hardware receiver will need its own independent
wall-clock watchdog, verified communications, clock handling and physical
fail-safe behavior.

The same existing two cards are now available in single-camera mode as
well as cooperative mode. The findings report's JSON includes routing configuration,
state/message/target transitions (not every identical heartbeat), unrouted
targets, first activation time/active-frame counts per device, and a routing
snapshot at each prediction event. Activations may repeat within an episode
as fresh evidence drops and returns; they are not distinct crashes or
people protected. No physical device is connected and no road-user receipt
or crash prevention has been measured.

Reproduce the default routing and verify both prediction algorithms with
the existing CLI (no report file created):

```powershell
python -B -m unittest discover -s tests -v
python validate_video.py samples/conflict.mp4 --backend cpu --detail off --mode cooperative --axis vertical --split 0.5 --stdout-only
```

For an independent mapping demonstration add `--route-split 0.85` (camera
split remains 0.5). For a simulated device outage add `--disable-a`.
Optional `--heading-a right` / `--heading-b left`,
`--audience-a pedestrian` / `--audience-b vehicle` and
`--route-axis horizontal` select the virtual approach configuration.
Use `--backend directml --gpu-device auto` for the existing Windows GPU
workflow. No additional dependencies or model files are needed.

Development evidence for this update: 36 automated tests passed (27
existing + 9 new routing tests). Additional HTTP tests on real YOLOX
detections verified single-camera routing, disabled device isolation,
an independently remapped approach, and invalid configuration rejection.
A Node mocked-DOM check exercised actual browser renderer/watchdog code
for active, expired, late, paused and historical output states. JavaScript
syntax and HTML IDs passed; visual browser layout remains for laptop
verification.

Real-video replay uses the checksum-verified existing YOLOX-S model and
reference videos, CPU, detail off, cooperative left/right 50% camera split
and the independent default 50% device split.

| Clip | Decoded sampled frames | First device activation (source time) | Messages | A/B active frames | A/B activations |
|---|---:|---|---|---|---|
| Road conflict (full) | 75 | 0.160 s | Both: SLOW DOWN — CROSSING TRAFFIC | 5 / 5 | 3 / 3 |
| Staged pedestrian (all available decoder frames) | 31 | 1.600 s | A: SLOW DOWN — PEDESTRIAN AHEAD; B: WAIT — APPROACHING VEHICLE | 2 / 2 | 1 / 1 |
| Normal traffic (full) | 269 | No activation | None | 0 / 0 | 0 / 0 |

The conflict and pedestrian clips still generate 2 and 1 prediction
events respectively; normal traffic generates zero. No unrouted targets
occurred with the default placement on these clips. Both outputs cleared
and became unavailable at replay end. For the junction, the three
activations are **within one episode**, not separate incidents. The short
dropouts at 0.240 and 0.560 s source time reflect an absent candidate and
an observation-memory-only candidate respectively, so the router cleared
rather than inventing continuing evidence. Such short, intermittent
warnings are not suitable for road deployment without improved observation
continuity and validated warning persistence. As previously noted, the
pedestrian file's reported frame count is inconsistent; all 31
available sampled frames were processed.

With the real junction camera split still at 50%, changing the device
boundary to 85% routed the two conflicting cars (from Camera A and Camera B)
to Display A; Display B remained inactive. Disabling A instead left A
unavailable and B active, with the unrouted A target explicitly reported.
Single-camera mode also activated both appropriate default displays.
These are software routing checks, not physical roadside communication
tests. No earlier real warning or crash prevention is established. CPU
processing measured 2.76, 2.95 and 2.38 FPS for conflict, pedestrian and
normal respectively; it was slower than the sampled video rates.

### Engineering improvement 4 — equivalent-output performance pipeline

The optimized pipeline is the default. It uses the **same official YOLOX-S
ONNX**, 640×640 FP32 BGR input, confidence scores/thresholds, NMS, supported
road-user classes, model execution provider and sampling/detail/tiling
schedule. It retains separate A/B inputs, all sampled inference frames,
the original-shadow and enhanced prediction algorithms, and the roadside
router. No reduced-resolution model, quantization, frame-rate reduction,
extra GPU worker, GPU clock change or new dependency is introduced.

- Reuse one letterbox buffer and one contiguous FP32 input tensor instead
  of allocating/converting a new tensor with each inference. The scratch
  buffers total approximately 5.86 MiB for the 640 model.
- Reject non-road or low-score YOLOX candidates using the unchanged class
  and objectness calculation **before** decoding the bounding-box geometry.
  All candidates passing the original threshold retain their original
  order and FP32 geometry calculation, followed by unchanged NMS.
- Cache the tile layout for the current source dimensions; preserve the
  same full/rotating/sweep/auto coverage and independent A/B scan cursors.
- Reuse a single valid model session on subsequent videos in the local
  portal, with fresh per-video tracking, prediction, routing and scanning
  state. An invalid or changed model is not reused. Keep the single
  DirectML run-at-a-time execution model. The cached GPU model can remain
  allocated while the portal server is open; exiting the server releases
  that process's resources. No driver or Windows settings are changed.
- Update warning cards, local audio and evidence as soon as a result arrives,
  without waiting for JPEG decoding in the browser. The bounded preview
  queue may coalesce intermediate visual paints only. It never skips an
  inference request, alert record or routing transition; all event snapshots
  remain available via the timeline. The image timestamp identifies the
  actual painted frame, which can trail the newest analysis status.
- Record decode, input preparation, model forward, post-processing, encoding
  and other analysis timing. These are host-side replay measurements, not
  physical alert delivery latency. The UI structure, artwork, intro,
  animations, buttons and CSS are unchanged.

**Run on an existing Windows DirectML environment:**

```powershell
python -B -m unittest discover -s tests -v
python app.py --backend directml --gpu-device auto
```

The old performance workflow is retained as a selectable reference and
immediate runtime fallback. Stop the running server first:

```powershell
python app.py --backend directml --gpu-device auto --pipeline legacy
```

**Verify performance and exact outputs on your own GPU:**

Close the portal before running this test, so it does not hold a second
model in GPU memory. The two pipelines run sequentially. The CLI reports
the exact sampled-frame counts, SHA-256 digests of unrounded detector
labels/scores/boxes and causal frame outputs (including track IDs, source
times, forecasts, alerts and routing), model-call counts, initialization
time, mean/median/p95 stage latencies and measured processing FPS.
Wall-clock-dependent response budgets are intentionally excluded from the
decision digest. Identical digests demonstrate output equivalence on
the tested clip, not ground-truth accuracy or generalization.

```powershell
python validate_video.py samples/conflict.mp4 --backend directml --gpu-device auto --mode cooperative --axis vertical --split 0.5 --compare-pipelines --stdout-only
```

Use the same command with `samples/pedestrian.mp4` and
`samples/normal.mp4` for the other reference clips. Add
`--max-source-seconds 2` for a quick partial evaluation only. Keep the same
detail mode and analysis FPS on both sides; `--detail sweep` or
`--detail full` requires more CNN calls and cannot be assumed to match the
speed of ordinary full-frame inference. The test returns a nonzero exit
code on an output mismatch; no validation file is created with
`--stdout-only`. The summary is printed to the terminal.

The development environment has OpenCV CPU, not the user's Windows RTX 3050
DirectML stack. Consequently GPU FPS, thermal behavior, VRAM use and
actual physical warning timing are **not** measured here. Do not describe
this as a demonstrated real-time GPU speedup without the laptop results.
If the optimized pipeline is slower on the intended machine or any
outputs differ, use the legacy option and retain the baseline.

**Measured development results (OpenCV 5.1.0 CPU, 4 OpenCV threads):**
Same checksum-verified model and clips, detail off (also the auto schedule
for these resolutions), cooperative 50% left/right split and default
roadside mapping. Each clip was run sequentially in both pipelines.
The values below include both views per sampled frame.

| Reference clip | Sampled frames per pipeline | CNN calls per pipeline | Alerts legacy / optimized | Mean prepare + postprocess ms, legacy → optimized | Server compute FPS, legacy → optimized | Exact detection + causal digest |
|---|---:|---:|---:|---:|---:|---|
| Junction conflict | 75 | 150 | 2 / 2 | 15.589 → 6.728 | 2.482 → 2.386 | Match |
| Staged pedestrian | 31 | 62 | 1 / 1 | 19.375 → 8.403 | 2.193 → 2.016 | Match |
| Normal traffic | 269 | 538 | 0 / 0 | 12.199 → 5.810 | 2.303 → 2.613 | Match |

All 375 available sampled frames per pipeline (750 CNN calls per pipeline)
matched in unrounded detector output and causal output digests. Both
junction warning source times (0.160 and 0.480 s) and the staged pedestrian
warning (1.600 s) remained unchanged. The normal clip emitted no warning.
As before, the staged clip ended before its reported frame count; all
31 available sampled frames matched. The prep + postprocess sum dropped
about 52–57%, but full CPU throughput varied (−3.85%, −8.10%, +13.45%);
there is **no uniform measured overall speedup**. The shared machine's
unchanged CNN-forward times varied between sequential runs. These
CPU numbers must not be extrapolated to DirectML or claimed as GPU FPS.

43 automated tests passed, including bit-exact FP32 inputs across varying
dimensions, unchanged candidate/NMS outputs, identical detail tile
selection, cache reuse/invalidation and a mocked DirectML provider check.
A further real-video sweep test matched three sampled junction frames
and 18 CNN calls per pipeline (partial evaluation). An actual local HTTP
test on the junction clip verified repeat-session model reuse with fresh
tracking/routing, identical first-frame outputs and cleanup of the active
session (measured CPU initialization 119.2 ms initially, rounded 0.0 ms
on reuse). A Node test of the actual preview queue checked bounded image
decoding, latest-pending-frame handling, cancellation on review, and
recovery after an image decoding error. This is not a real browser or
RTX hardware test; visual playback and GPU throughput must still be
confirmed on Windows.

</details>

### Visual refinement

The product opens directly into the light workspace without an introductory animation. The mountain-bend illustration is static and is not an inference result. Object boxes, movement trails and local voice alerts are always enabled; review is limited to actual recorded warning frames. The findings panel shows source-video warning times, forecast estimates, cooperative counts, virtual display commands and processing metrics. Manual outcome annotation controls were removed. Full response-window estimates (including negative margins), replay backlog, model metadata and limitations are preserved in the JSON report. Short/incomplete recordings remain marked as partial footage. No prediction, detector, routing or hardware behavior was changed. These interface changes do not establish actual crash prevention, measured delivery, or stopping feasibility.
