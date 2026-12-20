# Team contribution guide

This repository contains the accepted Round 1 cinematic + GPU prototype.
Do not replace it with earlier ZIPs or the experimental phone receiver.
Before editing, complete the CPU quick start and verify the current baseline.

## 1. Start from an up-to-date main

```powershell
git switch main
git pull --ff-only origin main
git switch -c feature/your-task
```

Use a short descriptive branch name (e.g. `feature/improve-small-object-recall`).

## 2. Know which files to edit

| Task | Entry point |
|---|---|
| Visual design, opening, buttons | `static/index.html`, `static/style.css`, `static/cinematic.css` |
| UI behaviour, video and voice | `static/app.js` |
| Object detection / tiled inference | `vision.py` |
| Tracking, conflict logic / memory | `guardian_engine.py` |
| Local app / APIs / frame loop | `app.py` |
| Windows GPU / performance | `gpu_adapter.py`, `gpu_check.py` |
| Validation / reproducibility | `tests/`, `validate_video.py`, `verify_project.py` |

Agree on any cross-component interface changes first. Add tests whenever
prediction behaviour changes. Do not tune to memorized accident times.

## 3. Test locally before committing

```powershell
.\.venv\Scripts\python.exe verify_project.py
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe app.py --backend cpu
```

Check sample selection, video upload, timeline review, alerts, and evidence
export. For UI adjustments verify the cinematic opener, Scenery toggle, and
responsive layout. GPU changes should be tested on a supported Windows
laptop and report the actual device and timing rather than inferred speed.

## 4. Commit only relevant files

```powershell
git status --short
git diff
git add path/to/your/changed-file
git commit -m "Describe your improvement"
git push -u origin HEAD
```

Open GitHub, choose Compare & pull request, base **main**. Write:
- What changed and why?
- What tests were run? Include actual observations, not claimed safety impact.
- What remains untested?

Ask a teammate to review before merging. Use pull requests even though this
private personal repository may not enforce branch protection.

## Privacy and ownership

- Do not commit `.venv`, credentials, raw CCTV footage, personal data, massive
  outputs, test recordings or downloaded archives.
- Public source clips remain local; use the included sample manifest and
  downloader. Confirm rights before distributing or presenting any clip.
- Official ONNX weights and their upstream license are deliberately included.
  Discuss licensing before making this original team code public.
- New capabilities such as phone/V2X delivery and multi-camera fusion should
  remain separate branches until tested. Mark synthetic or illustrative
  demonstrations, manual annotations, and incomplete systems honestly.

After a pull request is merged, switch back to main and pull the changes.
