"""Reproduce measured inference and warning metrics without the portal."""
import argparse,json,time,hashlib,statistics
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
    p.add_argument("--stdout-only",action="store_true",help="Print the report without creating a file")
    p.add_argument("--mode",choices=["single","cooperative"],default="single")
    p.add_argument("--axis",choices=["vertical","horizontal"],default="vertical")
    p.add_argument("--split",type=float,default=.5)
    p.add_argument("--route-axis",choices=["vertical","horizontal"],default="vertical")
    p.add_argument("--route-split",type=float,default=.5)
    p.add_argument("--heading-a",choices=["any","right","left","up","down"],default="any")
    p.add_argument("--heading-b",choices=["any","right","left","up","down"],default="any")
    p.add_argument("--audience-a",choices=["any","pedestrian","vehicle"],default="any")
    p.add_argument("--audience-b",choices=["any","pedestrian","vehicle"],default="any")
    p.add_argument("--disable-a",action="store_true")
    p.add_argument("--disable-b",action="store_true")
    p.add_argument("--max-source-seconds",type=float,help="Optional evaluation cutoff, not used for prediction")
    p.add_argument("--pipeline",choices=["legacy","optimized"],default="optimized")
    p.add_argument("--audit",action="store_true",help="Record exact raw detection and causal-output digests for a single run")
    p.add_argument("--compare-pipelines",action="store_true",help="Run both pipelines on identical source settings and check exact detections and causal outputs")
    args=p.parse_args()
    if not 2<=args.analysis_fps<=30:p.error("analysis-fps must be 2–30")
    cv2.setNumThreads(4)
    if args.compare_pipelines:
        legacy=run(args,"legacy")
        optimized=run(args,"optimized")
        audit_keys=("input_detection_digest","causal_output_digest","processed_frames","last_source_time","completed","inference_calls","detections_total","detail_extra_detections_total")
        checks={k:legacy[k]==optimized[k] for k in audit_keys}
        report={"source":args.video.name,"comparison":"Same model, backend, sampling, detail and view/route configuration",
                "exact_equivalence":all(checks.values()) and legacy["backend"]==optimized["backend"] and legacy["processed_frames"]>0,
                "checks":checks,"same_backend":legacy["backend"]==optimized["backend"],
                "legacy":legacy,"optimized":optimized,
                "throughput_gain_pct":round((optimized["measured_fps"]/legacy["measured_fps"]-1)*100,2) if legacy["measured_fps"] else None,
                "scope":"Sequential runs; no hardware alert delivery. Timings vary by machine, thermal state and load. No accuracy-ground-truth claim."}
    else:report=run(args,args.pipeline)
    if not args.stdout_only:
        args.output.parent.mkdir(exist_ok=True,parents=True)
        args.output.write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report,indent=2))
    if args.compare_pipelines and not report["exact_equivalence"]:raise SystemExit(2)

def digest_add(digest,value):
    digest.update(json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8"))
    digest.update(b"\n")

def causal_fields(d):
    # Ignore wall-clock performance and JPEG payloads, not the prediction,
    # tracking or routing decisions. Decoder/source timestamps remain.
    if isinstance(d,dict):
        ignored={"image","timing_budget","latency_ms","infer_ms","processing_fps","stage_ms","compute_backlog_s","realtime_capacity","inference_detail","run_summary"}
        return {k:causal_fields(v) for k,v in d.items() if k not in ignored}
    if isinstance(d,list):return [causal_fields(v) for v in d]
    return d

def stats(values):
    if not values:return None
    ordered=sorted(values)
    return {"mean_ms":round(statistics.mean(ordered),3),"median_ms":round(statistics.median(ordered),3),
            "p95_ms":round(ordered[max(0,int(len(ordered)*.95+.999999)-1)],3)}

def run(args,pipeline):
    s=AnalysisSession(args.video,args.video.name,args.model,args.analysis_fps,backend=args.backend,
        detail=args.detail,gpu_device=args.gpu_device,mode=args.mode,axis=args.axis,split=args.split,
        route_options={"axis":args.route_axis,"split":args.route_split,"heading_a":args.heading_a,
                       "heading_b":args.heading_b,"audience_a":args.audience_a,"audience_b":args.audience_b,
                       "enabled_a":not args.disable_a,"enabled_b":not args.disable_b},pipeline=pipeline)
    audit=args.compare_pipelines or args.audit
    raw_audit=hashlib.sha256();causal_audit=hashlib.sha256()
    # Capture unrounded detections BEFORE tracking, including every masked
    # detector pass. Hash incrementally: no frame buffering or report images.
    original_detect=s.detector.detect
    def observed_detect(image):
        ds=original_detect(image)
        digest_add(raw_audit,[(d.label,d.confidence,d.box.tolist(),d.source) for d in ds])
        return ds
    if audit:s.detector.detect=observed_detect
    events=[];routing=[];unrouted=[];detections=0;extra=0;start=time.perf_counter();last=None
    samples={}; calls=0
    try:
        while True:
            d=s.next()
            if audit:digest_add(causal_audit,causal_fields(d))
            side=d["roadside"];routing.extend(side["changes"])
            if side["unrouted"]:unrouted.append({"source_time":d.get("time"),"entries":side["unrouted"]})
            if d["done"]: break
            last=d;detections+=d["detections"];events.extend(d["events"])
            detail=d["inference_detail"]; views=list(detail["virtual_views"].values()) if d["cooperative"] else [detail]
            extra+=sum(v.get("detail_only_detections",0) for v in views)
            stage=dict(d["stage_ms"]);stage["total_ms"]=d["latency_ms"]
            for k in ("prepare_ms","forward_ms","postprocess_ms"):
                stage[k]=sum(v["stage_ms"][k] for v in views)
            calls+=sum(v["stage_ms"]["inference_calls"] for v in views)
            for k,v in stage.items():samples.setdefault(k,[]).append(v)
            if args.max_source_seconds is not None and d["time"]>=args.max_source_seconds:break
        report={"source":args.video.name,"model":s.model,"source_fps":s.fps,"sample_fps":s.fps/s.stride,
                "pipeline":pipeline,"backend":s.detector.backend,"detail":s.detector.detail,"detail_extra_detections_total":extra,
                "processed_frames":s.processed,"detections_total":detections,"alerts_total":len(events),
                "detector_initialization_ms":round(s.detector_init_ms,3),"inference_calls":calls,
                "wall_seconds":round(time.perf_counter()-start,3),
                "compute_seconds":round(s.work_seconds,6),"measured_fps":round(s.processed/max(s.work_seconds,.000001),5),
                "processing_fps":last["processing_fps"] if last else None,
                "stage_timings":{k:stats(v) for k,v in samples.items()},
                "steady_stage_timings_excluding_first_frame":{k:stats(v[1:]) for k,v in samples.items()},
                "input_detection_digest":raw_audit.hexdigest() if audit else None,
                "causal_output_digest":causal_audit.hexdigest() if audit else None,
                "last_source_time":last["time"] if last else None,"alerts":events,
                "mode":args.mode,"axis":args.axis if args.mode=="cooperative" else None,
                "split":args.split if args.mode=="cooperative" else None,
                "completed":bool(d["done"] and d["run_summary"]["status"]=="completed"),
                "prediction_comparison":last["prediction_comparison"] if last else None,
                "run_summary":d["run_summary"] if d["done"] else {**d["run_summary"],"status":"evaluation_cutoff"},
                "roadside_configuration":side["configuration"],"roadside_stats":side["stats"],"roadside_transitions":routing,"roadside_unrouted":unrouted,"roadside_terminal":side["terminal"],
                "limitations":"Image-plane cross-path predictions; not physical TTC or proven crash prevention."}
        summary=report["run_summary"]
        assert summary["frames_analyzed"]==report["processed_frames"]
        assert summary["warning_events"]==len(events)
        assert summary["conflict_episodes"]==len({e["episode_id"] for e in events})
        assert summary["advisory_events"]==sum(e["level"]=="advisory" for e in events)
        assert summary["critical_events"]==sum(e["level"]=="critical" for e in events)
        assert summary["cross_view_events"]==(sum(bool(e.get("cross_view")) for e in events) if args.mode=="cooperative" else None)
        assert summary["detections_total"]==detections and summary["inference_calls"]==calls
        assert summary["displays_activated"]==[k for k,v in side["stats"].items() if v["activations"]>0]
        assert (summary["first_warning"]["time"] if summary["first_warning"] else None)==(min(e["time"] for e in events) if events else None)
        return report
    finally:
        if audit:del s.detector.detect
        s.close()
if __name__=="__main__":main()
