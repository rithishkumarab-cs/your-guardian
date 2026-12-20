# Your Guardian — incremental upgrade validation

20 December 2026. Existing YOLOX-S weights reused without modification.
Development test environment: Linux, Python 3.12, OpenCV 5.1.0, 4 CPU
threads, default auto detail mode. The target Windows laptop and DirectML
GPU backend have not been benchmarked. These are selected development clips
also used in the previous version, not an independent benchmark.

## Real video tests (final code)

| Source | Sampled frames | First advisory source time | Critical source time | CPU processing FPS |
|---|---:|---:|---:|---:|
| ACCIDENT real-world car-to-car junction | 75 | 0.160 s (F4) | 0.480 s (F12) | 10.33 |
| Woven Traffic Safety staged pedestrian crossing | 31 | 1.600 s (F48) | 1.733 s (F52) | 8.98 |
| Roboflow Supervision normal 4K motorway | 269 | No warning | No warning | 5.35 |

- Junction: the earlier version first reported 0.480 s. The updated
  engine issues an advisory 0.320 s earlier. On the first advisory it
  estimates 0.661 s to image-plane conflict, forecasting source t=0.821 s.
  A separate raw-frame visual review puts apparent first contact around
  0.64–0.68 s; the review demonstration selected F17 (0.680 s). Source
  warning lead is approximately 0.48–0.52 s. This is **too short to
  demonstrate an actionable stopping opportunity**.
- Pedestrian: first advisory at the previously orange-only F48, forecast
  TTC 0.636 s and predicted source t=2.236 s. The previous version first
  confirmed at 1.733 s. Staged scenario, not a verified pedestrian crash.
  Only 31 sampled frames were returned before the decoder ended early,
  while metadata reports 118 source frames. No actual contact marked.
- Control: zero warnings on this one selected 269-sampled-frame clip.
  Auto detail adds 111 additional detection observations across 69 frames;
  not 111 unique vehicles. No general false-alarm-rate claim.
- No source-specific coordinates, IDs, event timestamps or future
  observations enter detection or prediction.

## Small-object check on exact highway F18 (0.720 s, 3840 × 2160)

| Mode | Actual detections | Extra detections | Measured single-frame inference wall time |
|---|---:|---:|---:|
| Full frame only (`--detail off`) | 4 | 0 | 143 ms |
| Auto (one rotating tile, first scan) | 4 | 0 | 260 ms |
| All overlapping tiles (`--detail full`) | 8 | 4 | 915 ms |

The four additional boxes are far-away vehicles. All-tile scanning
improves recall on this frame but is significantly slower on CPU.
Auto mode rotates coverage over successive sampled frames, so distant
objects can be intermittent. Full-detail mode has been checked on this
frame, not benchmarked on every clip. No claim of perfect recall.
The measured timing is from this environment and not guaranteed on the
user's laptop; benchmark with the actual device.

## Unit tests (10 PASS)

Crossing, separated parallel movement, different arrival times, stationary
objects, short object memory, separate identities, no forecasts on first
observation, no first warning from memory, separate advisory/critical
stages in one episode, and negative reaction/compute budget.

`python -m unittest discover -s tests -v`

## Browser integration (PASS)

Local Chromium, real local HTTP server, actual car-to-car footage:
- Initial portal and sample selection, sequential real CNN inference.
- Both stages generated, timeline review selected exact F4 warning.
- Voice asset decode and local WebAudio start confirmed, later critical
  visual escalation recorded without overlapping speech.
- After analysis, original video was seekable. Marked F17 at 0.680 s;
  the UI calculated 0.520 s source lead and 0.386 s after the measured
  first-frame compute latency of 134 ms during this browser run.
- Exported evidence JSON matches and records local-audio status.
- No JavaScript page errors. Inspected the existing analysis layout
  at 1440px width; no overlap. New information sits in original panels.

## Known limitations

This is not live road deployment. Source-time warnings do not establish
actual message arrival. The per-frame adjusted lead excludes queued
processing, network delivery, human response and braking. The portal
reports accumulated compute lag when slower than source. In this CPU
test all three replay rates were below their source sampling rates.

Stopping-distance sandbox uses user inputs and assumptions, not measured
metric speeds/distances or calibrated road geometry. Counts refer to
observed people and vehicles, not vehicle occupants or lives saved.
No crash prevention is established. A completely unobserved road user
cannot be identified. Moving cameras, occlusion, inaccurate depth,
abrupt turns, small-object noise and missed tracks can cause errors.
Cross-path/opposing paths only; rear-end following remains unsupported.
Multi-camera synchronization, coordinate calibration, road-user/device
association and real phone/vehicle delivery are future engineering tasks.
The previous edited Kannur cyclist clip did not yield advance warning;
do not present it as solved.

Sources and rights: see samples/README.md and THIRD_PARTY.md. The patch
does not redistribute third-party video/model files. Test summaries are
derived outputs only.
