# Third-party components and data

- Official YOLOX pretrained COCO models, released by Megvii: https://github.com/Megvii-BaseDetection/YOLOX
  - Release model links: https://github.com/Megvii-BaseDetection/YOLOX/tree/main/demo/ONNXRuntime
  - Upstream project license: Apache-2.0, included in models/LICENSE-YOLOX.txt.
  - Official checkpoints are unmodified; see setup_assets.py for the exact release URLs and SHA-256.
- OpenCV, NumPy and SciPy are installed separately through pip under their own licenses.
- Real traffic reference samples are optional and not redistributed in the team repository or project archive. The sources are listed in samples/README.md. The conflict video is a publicly shown example from ACCIDENT (Picek et al., https://accidentbench.github.io/; https://arxiv.org/abs/2604.09819). The normal traffic video is Roboflow's Supervision example. The pedestrian sample is staged footage from Woven Traffic Safety (Kong et al., ECCV 2024; https://woven-visionai.github.io/wts-dataset-homepage/).
- Logo, CSS motion design, web UI and conflict engine were created for this project. No third-party UI kit, stock illustration, or remotely loaded fonts.

- The cinematic road stills are generated decorative artwork animated in the UI; they are not evidence footage. The four bundled warning WAVs are offline synthesized spoken prompts, not a voice-delivery or road-user communication service.
