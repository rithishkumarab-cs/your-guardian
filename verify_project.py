"""Verify the accepted team project and optionally stage exactly its files.

No network, no commit, no push, no deletion. Raw videos remain outside Git.
Run from the repository root or by absolute path.
"""
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parent
FILES=(
    ".gitignore","README.md","CONTRIBUTING.md","CHANGELOG.md","GITHUB_SETUP.md",
    "THIRD_PARTY.md","CINEMATIC_UPDATE.md","requirements.txt","start.bat",
    "app.py","guardian_engine.py","vision.py","gpu_adapter.py","gpu_check.py",
    "setup_assets.py","validate_video.py","verify_project.py",
    "models/LICENSE-YOLOX.txt","models/yolox_s.onnx","models/yolox_tiny.onnx",
    "static/index.html","static/style.css","static/cinematic.css","static/app.js",
    "static/guardian-drive.webp","static/guardian-journey.webp",
    "static/voice-advisory-pedestrian.wav","static/voice-advisory-vehicle.wav",
    "static/voice-critical-pedestrian.wav","static/voice-critical-vehicle.wav",
    "samples/README.md","samples/manifest.json","tests/test_engine.py","tests/test_gpu_adapter.py",
    "results/TEST_REPORT.md","results/upgrade_validation.json","results/upgrade_conflict_evidence.json",
)
MODEL_HASHES={
    "models/yolox_s.onnx":"c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063",
    "models/yolox_tiny.onnx":"427cc366d34e27ff7a03e2899b5e3671425c262ea2291f88bb942bc1cc70b0f7",
}

def sha(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""):h.update(block)
    return h.hexdigest()

def git(*args):
    return subprocess.run(["git",*args],cwd=ROOT,check=True,capture_output=True,text=True,encoding="utf-8")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--require-samples",action="store_true",help="Require all three original sample files to match their manifest")
    p.add_argument("--stage",action="store_true",help="Stage only the accepted files; must be run for an initialized, clean team repository")
    args=p.parse_args()
    errors=[]
    for name in FILES:
        f=ROOT/name
        if not f.is_file() or f.stat().st_size==0:errors.append("Missing or empty: "+name)
        elif f.is_symlink():errors.append("Unexpected symlink: "+name)
        elif f.stat().st_size>100*1024*1024:errors.append("Over normal GitHub file limit: "+name)
    for name,expected in MODEL_HASHES.items():
        f=ROOT/name
        if f.is_file() and not f.is_symlink() and sha(f)!=expected:errors.append("Model checksum mismatch: "+name)
    if args.require_samples or (ROOT/"samples/manifest.json").is_file():
        manifest=ROOT/"samples/manifest.json"
        if manifest.is_file():
            for e in json.loads(manifest.read_text(encoding="utf-8"))["files"]:
                f=ROOT/"samples"/e["filename"]
                problem=None
                if not f.is_file():problem="Optional sample missing: "+e["filename"]
                elif f.stat().st_size!=e["size_bytes"] or sha(f)!=e["sha256"]:problem="Sample differs from development reference: "+e["filename"]
                if problem:
                    print(("ERROR" if args.require_samples else "NOTE")+" | "+problem)
                    if args.require_samples:errors.append(problem)
                else:print("PASS | Sample verified:",e["filename"])
    for error in errors:print("ERROR |",error)
    if errors:
        print("Project check FAILED. Restore the missing/corrupt files before sharing.");return 1
    print(f"PASS | {len(FILES)} required files present; official model SHA-256 verified.")
    print(f"Shareable baseline size: {sum((ROOT/n).stat().st_size for n in FILES)/1024/1024:.2f} MiB")
    if args.stage:
        try:
            root=Path(git("rev-parse","--show-toplevel").stdout.strip()).resolve()
            if root!=ROOT:raise RuntimeError("This folder is not the root of a Git repository.")
            tracked=set(git("ls-files","-z").stdout.split("\0"))-{""}
            unexpected=tracked-set(FILES)
            if unexpected:
                raise RuntimeError("Unexpected previously tracked/staged files. Review before pushing:\n  "+"\n  ".join(sorted(unexpected)))
            git("add","--",*FILES)
            tracked=set(git("ls-files","-z").stdout.split("\0"))-{""}
            if tracked!=set(FILES):raise RuntimeError("Staged file list does not match the accepted baseline.")
            print("PASS | Only the accepted baseline is tracked/staged. No raw clips, environment, cache or experimental phone files.")
            print("Review: git status --short; git diff --cached --stat")
        except (OSError,subprocess.CalledProcessError,RuntimeError) as exc:
            print("ERROR | "+str(exc))
            if isinstance(exc,subprocess.CalledProcessError):print(exc.stderr)
            return 1
    return 0

if __name__=="__main__":sys.exit(main())
