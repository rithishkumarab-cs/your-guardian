"""Measure actual detector passes on the chosen local DirectML adapter."""
import argparse
import sys
import time
from pathlib import Path
from statistics import median
import cv2
from gpu_adapter import list_adapters, choose_device
from vision import Detector
ROOT=Path(__file__).resolve().parent

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--gpu-device",default="auto")
    p.add_argument("--video",type=Path,default=ROOT/"samples"/"normal.mp4")
    p.add_argument("--frame",type=int,default=18)
    p.add_argument("--model",type=Path,default=ROOT/"models"/"yolox_s.onnx")
    p.add_argument("--compare-cpu",action="store_true",help="Also measure CPU detector passes")
    p.add_argument("--repeats",type=int,default=3)
    args=p.parse_args()
    if args.repeats<1 or args.repeats>20:p.error("repeats must be 1–20")
    cv2.setNumThreads(4)
    try:
        adapters=list_adapters()
    except Exception:adapters=[]
    print("DXGI adapters:",flush=True)
    for a in adapters:print(f"  {a['id']}: {a['name']} ({a['vram_mb']} MB dedicated)",flush=True)
    device,name=choose_device(args.gpu_device)
    print(f"Selected adapter: {device} — {name}",flush=True)
    try:
        import onnxruntime as ort
        print(f"ONNX Runtime {ort.__version__}; providers: {ort.get_available_providers()}")
        if "DmlExecutionProvider" not in ort.get_available_providers():raise RuntimeError("DirectML provider missing")
    except Exception as exc:
        print(f"GPU not available: {exc}\nIn the activated venv, install onnxruntime-directml if absent.",file=sys.stderr)
        return 1
    cap=cv2.VideoCapture(str(args.video))
    cap.set(cv2.CAP_PROP_POS_FRAMES,args.frame)
    ok,frame=cap.read();cap.release()
    if not ok:
        print("Select an existing video: python gpu_check.py --video \"path-to-video.mp4\" --frame 0",file=sys.stderr)
        return 1
    print(f"Actual video: {args.video.name} · {frame.shape[1]}×{frame.shape[0]} · frame {args.frame}")
    try:
        for backend in ["directml"]+(["cpu"] if args.compare_cpu else []):
            d=Detector(args.model,backend=backend,detail="off",gpu_device=args.gpu_device)
            d.detect(frame)  # warmup excluded
            print(f"Backend: {d.backend}")
            for mode in ["off","sweep","full"]:
                d.detail=mode;d.scan_index=0
                measures=[];counts=[]
                for _ in range(args.repeats):
                    t=time.perf_counter();det=d.detect(frame);measures.append((time.perf_counter()-t)*1000);counts.append(len(det))
                dt=median(measures)
                print(f"  {mode:6s}  {dt:7.1f} ms detector/frame  ~{1000/max(dt,.001):5.1f} detector FPS  detections {counts}",flush=True)
    except Exception as exc:
        print(f"GPU test failed: {exc}",file=sys.stderr);return 1
    print("\nDetector timings exclude decode, tracking, display and network. They are not guaranteed replay FPS.")
    print("Launch full: python app.py --backend directml --gpu-device "+str(device)+" --detail full")
    print("Launch sweep: python app.py --backend directml --gpu-device "+str(device)+" --detail sweep")
    return 0
if __name__=="__main__":sys.exit(main())
