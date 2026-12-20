"""Reproduce measured inference and warning metrics without the portal."""
import argparse,json,time
from pathlib import Path
import cv2
from app import AnalysisSession,ROOT

def main():
    p=argparse.ArgumentParser()
    p.add_argument("video",type=Path)
    p.add_argument("--model",type=Path,default=ROOT/"models"/"yolox_s.onnx")
    p.add_argument("--analysis-fps",type=float,default=12.)
    p.add_argument("--backend",choices=["auto","cpu","directml"],default="auto")
    p.add_argument("--detail",choices=["auto","off","rotating","sweep","full"],default="auto")
    p.add_argument("--gpu-device",default="auto")
    p.add_argument("--output",type=Path,default=ROOT/"results"/"validation.json")
    p.add_argument("--max-source-seconds",type=float,help="Optional evaluation cutoff, not used for prediction")
    args=p.parse_args()
    if not 2<=args.analysis_fps<=30:p.error("analysis-fps must be 2–30")
    cv2.setNumThreads(4);s=AnalysisSession(args.video,args.video.name,args.model,args.analysis_fps,backend=args.backend,detail=args.detail,gpu_device=args.gpu_device)
    events=[];detections=0;extra=0;start=time.perf_counter();last=None
    try:
        while True:
            d=s.next()
            if d["done"]: break
            last=d;detections+=d["detections"];events.extend(d["events"]);extra+=d["inference_detail"]["detail_only_detections"]
            if args.max_source_seconds is not None and d["time"]>=args.max_source_seconds:break
        report={"source":args.video.name,"model":s.model,"source_fps":s.fps,"sample_fps":s.fps/s.stride,
                "backend":s.detector.backend,"detail":s.detector.detail,"detail_extra_detections_total":extra,
                "processed_frames":s.processed,"detections_total":detections,"alerts_total":len(events),
                "wall_seconds":round(time.perf_counter()-start,3),
                "processing_fps":last["processing_fps"] if last else None,
                "last_source_time":last["time"] if last else None,"alerts":events,
                "limitations":"Image-plane cross-path predictions; not physical TTC or proven crash prevention."}
        args.output.parent.mkdir(exist_ok=True,parents=True)
        args.output.write_text(json.dumps(report,indent=2),encoding="utf-8")
        print(json.dumps(report,indent=2))
    finally:s.close()
if __name__=="__main__":main()
