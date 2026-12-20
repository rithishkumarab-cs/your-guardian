"""Fetch official model files and optional third-party evaluation videos.
No video or private data is sent anywhere. Optional videos are fetched
only when the operator explicitly requests --samples.
"""
import argparse,hashlib,os,sys,urllib.request
from pathlib import Path
ROOT=Path(__file__).resolve().parent
MODELS={
 "yolox_s.onnx":("https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_s.onnx","c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063"),
 "yolox_tiny.onnx":("https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_tiny.onnx","427cc366d34e27ff7a03e2899b5e3671425c262ea2291f88bb942bc1cc70b0f7")}
SAMPLES={
 "pedestrian.mp4":"https://woven-visionai.github.io/wts-dataset-homepage/video/low/gal_3.mp4",
 "normal.mp4":"https://media.roboflow.com/supervision/video-examples/vehicles.mp4",
 "conflict.mp4":"https://accidentbench.github.io/assets/videos/real-world/tbone%20(3).mp4"}
def sha(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        while data:=f.read(1024*1024): h.update(data)
    return h.hexdigest()
def fetch(url,path,expected=None):
    path.parent.mkdir(exist_ok=True,parents=True)
    if path.exists() and (expected is None or sha(path)==expected):
        print("Already available:",path.name); return
    part=path.with_suffix(path.suffix+".part")
    print("Downloading",path.name,"from",url,flush=True)
    try:
        request=urllib.request.Request(url,headers={"User-Agent":"YourGuardian-local-prototype/1.0"})
        with urllib.request.urlopen(request,timeout=45) as response,part.open("wb") as f:
            declared=response.headers.get("Content-Length")
            while buf:=response.read(1024*1024): f.write(buf)
        if declared and int(declared)!=part.stat().st_size: raise IOError("Incomplete download")
        if expected and sha(part)!=expected: raise IOError("Model checksum mismatch")
        if part.stat().st_size<10000: raise IOError("Unexpectedly small file")
        part.replace(path); print("Ready:",path.name,round(path.stat().st_size/1e6,2),"MB")
    except Exception:
        part.unlink(missing_ok=True); raise
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--model",action="store_true",help="Restore/check official model files")
    p.add_argument("--samples",action="store_true",help="Download third-party sample videos for private evaluation")
    a=p.parse_args()
    if not a.model and not a.samples: p.error("Choose --model and/or --samples")
    failed=False
    if a.model:
        for name,(url,expected) in MODELS.items():
            try: fetch(url,ROOT/"models"/name,expected)
            except Exception as e: print("Error:",name,e); failed=True
    if a.samples:
        print("Sample clips are third-party content. Verify permission before redistribution or public demo.")
        for name,url in SAMPLES.items():
            try: fetch(url,ROOT/"samples"/name)
            except Exception as e: print("Error:",name,e); print("Open this URL in Chrome and save as samples/"+name); failed=True
    return 1 if failed else 0
if __name__=="__main__":sys.exit(main())
