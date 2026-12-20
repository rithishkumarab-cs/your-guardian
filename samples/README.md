# Reference input videos

These exact filenames are used by the three Sample footage buttons.

| File | Source | Scenario |
|---|---|---|
| [pedestrian.mp4](https://woven-visionai.github.io/wts-dataset-homepage/video/low/gal_3.mp4) | Woven Traffic Safety | Staged fixed-camera pedestrian scenario |
| [normal.mp4](https://media.roboflow.com/supervision/video-examples/vehicles.mp4) | Roboflow Supervision | Normal divided motorway traffic |
| [conflict.mp4](https://accidentbench.github.io/assets/videos/real-world/tbone%20(3).mp4) | ACCIDENT | Real two-car junction conflict |

From the project root, with the environment activated:

```powershell
python setup_assets.py --samples
python verify_project.py --require-samples
```

Alternatively, save each linked file directly into this folder, with the
matching filename. The [manifest](manifest.json) records sizes and SHA-256
checksums of the locally tested copies. If a source changes, a mismatch
is reported; review the file instead of assuming identical results.

Samples are downloaded separately, and raw third-party footage is not
redistributed through Git. Obtain appropriate permission before public
display or redistribution. You may also use your own authorized footage.
