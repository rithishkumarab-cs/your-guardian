"""Your Guardian: local-only, causal video analysis web application."""
import argparse, base64, json, math, mimetypes, os, re, shutil, tempfile, threading, time, uuid, webbrowser
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse,unquote,parse_qs
import cv2
from vision import Detector
from guardian_engine import Tracker,ComparisonEngine,response_window,CooperativeReplay,WarningRouter

ROOT=Path(__file__).resolve().parent
STATIC=ROOT/"static"
SAMPLES={"pedestrian":("Pedestrian crossing (staged)",ROOT/"samples"/"pedestrian.mp4"),
         "normal":("Normal traffic",ROOT/"samples"/"normal.mp4"),
         "conflict":("Road conflict",ROOT/"samples"/"conflict.mp4")}
MAX_BYTES=500*1024*1024
VIDEO_SUFFIXES={".mp4",".mov",".avi",".mkv",".webm",".m4v"}
def make_jpeg(frame,max_width=1280,max_height=900):
    h,w=frame.shape[:2]
    r=min(1.,max_width/w,max_height/h)
    if r<1: frame=cv2.resize(frame,(round(w*r),round(h*r)),interpolation=cv2.INTER_AREA)
    ok,jpg=cv2.imencode(".jpg",frame,[cv2.IMWRITE_JPEG_QUALITY,85])
    if not ok: raise RuntimeError("Could not encode a video frame.")
    return base64.b64encode(jpg).decode("ascii")

class RunEvidence:
    """Small per-run accumulator: only observed analysis, never a crash label."""
    def __init__(self):
        self.frames=0;self.detections=0;self.elapsed=0.;self.first=None
        self.episodes=set();self.cross_episodes=set();self.warnings=0;self.cross_warnings=0
        self.advisory=0;self.critical=0;self.calls=0;self.unrouted_entries=0
        self.last_frame=None;self.last_time=None
        self.stage_totals={k:0. for k in ("decode_ms","detector_ms","encode_ms","other_analysis_ms")}
    def record(self,frame,t,detection_count,events,side,elapsed,stages,calls):
        self.frames+=1;self.detections+=detection_count;self.elapsed+=elapsed
        self.last_frame=frame;self.last_time=round(t,4);self.calls+=calls
        self.unrouted_entries+=len(side["unrouted"])
        for k,v in stages.items():self.stage_totals[k]+=v
        for e in events:
            self.warnings+=1;self.episodes.add(e["episode_id"])
            self.advisory+=int(e["level"]=="advisory");self.critical+=int(e["level"]=="critical")
            if e.get("cross_view"):
                self.cross_warnings+=1;self.cross_episodes.add(e["episode_id"])
            if self.first is None or e["time"]<self.first["time"]:
                self.first={k:e.get(k) for k in ("episode_id","frame","time","level","ttc","predicted_conflict_time","ids","labels","cross_view","sources","point","timing_budget")}
    def summary(self,side,mode,status="in_progress"):
        stats=side["stats"]
        active=[k for k,v in stats.items() if v["activations"]>0]
        return {"status":status,"mode":mode,"frames_analyzed":self.frames,
                "detections_total":self.detections,"inference_calls":self.calls,
                "warning_events":self.warnings,"conflict_episodes":len(self.episodes),
                "advisory_events":self.advisory,"critical_events":self.critical,
                "cross_view_events":self.cross_warnings if mode=="cooperative" else None,
                "cross_view_episodes":len(self.cross_episodes) if mode=="cooperative" else None,
                "first_warning":self.first,"displays_activated":active,
                "roadside_activation_counts":{k:v["activations"] for k,v in stats.items()},
                "unrouted_entries":self.unrouted_entries,"last_sampled_frame":self.last_frame,"last_source_time":self.last_time,
                "performance":{"compute_seconds":round(self.elapsed,6),
                    "processing_fps":round(self.frames/max(self.elapsed,.000001),3) if self.frames else None,
                    "mean_frame_latency_ms":round(self.elapsed/self.frames*1000,3) if self.frames else None,
                    "mean_stage_ms":{k:round(v/self.frames,3) for k,v in self.stage_totals.items()} if self.frames else None},
                "limitations":{"image_plane_only":True,"physical_warning_delivered":False,
                    "crash_prevention_established":False,"virtual_views_from_one_recording":mode=="cooperative"}}

class AnalysisSession:
    def __init__(self,path,name,model,target_fps=12,owned=False,backend="auto",detail="auto",gpu_device="auto",mode="single",axis="vertical",split=.5,route_options=None,pipeline="optimized",detector=None):
        self.router=WarningRouter(**(route_options or {}))
        self.mode=mode; self.cooperative=CooperativeReplay(axis,split,engine_factory=ComparisonEngine,router=self.router) if mode=="cooperative" else None
        self.id=uuid.uuid4().hex; self.path=Path(path); self.name=name; self.owned=owned
        self.cap=cv2.VideoCapture(str(path))
        try:
            if not self.cap.isOpened(): raise ValueError("Cannot decode this video. Try an MP4 (H.264) file.")
            self.fps=float(self.cap.get(cv2.CAP_PROP_FPS))
            if not math.isfinite(self.fps) or self.fps<=0: raise ValueError("Source FPS unavailable. Convert to a constant-frame-rate MP4.")
            self.total=int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            self.stride=max(1,round(self.fps/target_fps))
            initialized=time.perf_counter()
            self.detector=detector if detector is not None else Detector(model,backend=backend,detail=detail,gpu_device=gpu_device,pipeline=pipeline)
            self.detector.reset_stream()
            self.detector_init_ms=(time.perf_counter()-initialized)*1000
            self.detector_reused=detector is not None
            self.tracker=Tracker(); self.risk=ComparisonEngine()
        except Exception:
            self.cap.release(); raise
        self.model=Path(model).name; self.index=-1; self.processed=0; self.event_count=0
        self.work_seconds=0.; self.finished=False; self.lock=threading.Lock()
        self.evidence=RunEvidence()
        self.prev_time=None; self.first_time=None; self.timestamp_method="Frame index / source FPS"
    def meta(self):
        return {"session":self.id,"name":self.name,"source_fps":round(self.fps,3),
                "analysis_fps":round(self.fps/self.stride,3),"total_frames":self.total,
                "duration":round(self.total/self.fps,3) if self.total>0 else None,"model":self.model,"backend":self.detector.backend,"detail":self.detector.detail,"gpu_device":self.detector.gpu_device_id,"mode":self.mode,
                "pipeline":self.detector.pipeline,"detector_reused":self.detector_reused,"detector_init_ms":round(self.detector_init_ms,1),
                "prediction_engine":"multi-window + original shadow","roadside_configuration":self.router.config(), "axis":self.cooperative.axis if self.cooperative else None,"split":self.cooperative.split if self.cooperative else None}
    def done_payload(self):
        early=bool(self.total>0 and self.index+self.stride<self.total-1)
        side=self.router.finish("source_ended_early" if early else "replay_ended")
        status="no_frames" if not self.processed else "source_ended_early" if early else "completed"
        return {"done":True,"processed":self.processed,"events_total":self.event_count,
                "source_ended_early":early,"last_frame":self.index,"reported_total_frames":self.total,
                "roadside":side,"run_summary":self.evidence.summary(side,self.mode,status)}
    def next(self):
        with self.lock:
            if self.finished: return self.done_payload()
            start=time.perf_counter()
            for _ in range(self.stride-1 if self.index>=0 else 0):
                if not self.cap.grab():
                    self.finished=True; self.cap.release()
                    return self.done_payload()
                self.index+=1
            ok,frame=self.cap.read()
            if not ok:
                self.finished=True; self.cap.release()
                return self.done_payload()
            self.index+=1
            timestamp=float(self.cap.get(cv2.CAP_PROP_POS_MSEC))/1000.
            if math.isfinite(timestamp) and timestamp>=0 and (self.prev_time is None or timestamp>self.prev_time):
                t=timestamp; self.timestamp_method="Decoder presentation timestamp"
            else:
                t=self.index/self.fps; self.timestamp_method="Frame index / source FPS"
                if self.prev_time is not None: t=max(t,self.prev_time+self.stride/self.fps)
            self.prev_time=t
            if self.first_time is None:self.first_time=t
            decoded=time.perf_counter()
            h,w=frame.shape[:2]; cooperation=None
            encode_seconds=0.
            if self.cooperative:
                infer=0.; stats={}; scan_positions={"A":getattr(self,"_scan_a",0),"B":getattr(self,"_scan_b",0)}
                def detect_view(image,source):
                    nonlocal infer
                    # Independent tiling schedules, one shared model in GPU memory.
                    self.detector.scan_index=scan_positions[source]
                    started=time.perf_counter(); found=self.detector.detect(image)
                    infer+=time.perf_counter()-started
                    scan_positions[source]=self.detector.scan_index
                    stats[source]=dict(self.detector.last_stats)
                    return found
                results,cooperation,views=self.cooperative.step(frame,t,self.index,detect_view)
                self._scan_a,self._scan_b=scan_positions["A"],scan_positions["B"]
                roadside=cooperation.pop("roadside"); fused=results["fused"]; tracks=fused["tracks"]
                candidates,alerts,events=fused["candidates"],fused["alerts"],fused["events"]
                detection_count=fused["detections"]
                for key in ("A","B"):
                    v=cooperation["views"][key]
                    encoding=time.perf_counter()
                    v["image"]=make_jpeg(views[key],480,320)
                    encode_seconds+=time.perf_counter()-encoding
                    v["tracks"]=[tr.snapshot(t) for tr in results[key]["tracks"] if tr.visible]
                inference_detail={"backend":self.detector.backend,"backend_note":self.detector.backend_note,
                                  "detail_mode":self.detector.detail,"virtual_views":stats}
            else:
                dstart=time.perf_counter(); detections=self.detector.detect(frame)
                infer=time.perf_counter()-dstart
                tracks=self.tracker.update(detections,t)
                candidates,alerts,events=self.risk.step(tracks,t,(w,h),self.index)
                detection_count=len(detections); inference_detail=self.detector.last_stats
                roadside=self.router.step(tracks,alerts,t,(w,h))
            encoding=time.perf_counter();snapshot=make_jpeg(frame)
            encode_seconds+=time.perf_counter()-encoding
            self.processed+=1; self.event_count+=len(events); elapsed=time.perf_counter()-start
            self.work_seconds+=elapsed
            source_elapsed=max(0.,t-self.first_time)
            compute_backlog=max(0.,self.work_seconds-source_elapsed)
            # The backlog includes this frame's computation. Physical delivery
            # is not measured; the default 150 ms is a disclosed what-if.
            def budget(c):
                window=c.get("forecast_window_s")
                return response_window(c["ttc"],elapsed*1000,delivery_ms=150,
                                       backlog_ms=compute_backlog*1000,earliest_s=window[0] if window else None)
            comparator=self.cooperative.engines["fused"] if self.cooperative else self.risk
            comparison=comparator.comparison
            for pair in comparison["pairs"].values():
                for key in ("original","enhanced"):
                    item=pair[key]
                    if item is not None and "timing_budget" not in item:
                        item["timing_budget"]=budget(item)
            for e in events:
                e["latency_ms"]=round(elapsed*1000,1)
                e["timing_budget"]=budget(e)
            rates=round(self.processed/max(self.work_seconds,.001),2)
            for c in candidates: c["timing_budget"]=budget(c)
            stages={"decode_ms":(decoded-start)*1000,"detector_ms":infer*1000,
                    "encode_ms":encode_seconds*1000,
                    "other_analysis_ms":max(0.,elapsed-(decoded-start)-infer-encode_seconds)*1000}
            views=list(inference_detail["virtual_views"].values()) if self.cooperative else [inference_detail]
            calls=sum(v["stage_ms"]["inference_calls"] for v in views)
            self.evidence.record(self.index,t,detection_count,events,roadside,elapsed,stages,calls)
            risk_tracks={i for c in alerts for i in c["ids"]}
            known_people={tr.id for tr in tracks if tr.id in risk_tracks and tr.label=="person"}
            known_vehicles={tr.id for tr in tracks if tr.id in risk_tracks and tr.label!="person"}
            return {"done":False,"frame":self.index,"time":round(t,4),"width":w,"height":h,
                    "image":snapshot,"detections":detection_count,"cooperative":cooperation,"prediction_comparison":comparison,"roadside":roadside,
                    "run_summary":self.evidence.summary(roadside,self.mode),
                    "tracks":[tr.snapshot(t) for tr in tracks if tr.visible or t-tr.seen<=.36],
                    "candidates":candidates,"alerts":alerts,"events":events,"events_total":self.event_count,
                    "processed":self.processed,"latency_ms":round(elapsed*1000,1),
                    "stage_ms":stages,
                    "infer_ms":round(infer*1000,1),"processing_fps":round(self.processed/max(self.work_seconds,.001),2),
                    "timestamp_method":self.timestamp_method,"inference_detail":inference_detail,
                    "at_risk_people":len(known_people),"at_risk_vehicles":len(known_vehicles),
                    "compute_backlog_s":round(compute_backlog,3),"source_elapsed_s":round(source_elapsed,3),
                    "realtime_capacity":rates>=self.fps/self.stride}
    def close(self):
        with self.lock:
            self.finished=True; self.cap.release(); self.router.finish("session_closed")
            if self.owned:
                try: self.path.unlink(missing_ok=True)
                except OSError: pass

class LocalServer(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,addr,model,target_fps,backend="auto",detail="auto",gpu_device="auto",pipeline="optimized"):
        super().__init__(addr,Handler); self.model=Path(model); self.target_fps=target_fps; self.backend=backend; self.detail=detail; self.gpu_device=gpu_device
        self.pipeline=pipeline;self._detector_cache=None;self._model_stamp=None
        self.sessions={}; self.sessions_lock=threading.Lock(); self.temp=tempfile.TemporaryDirectory(prefix="guardian_")
    def cleanup(self):
        for session in list(self.sessions.values()): session.close()
        self.sessions.clear();self._detector_cache=None
        self.temp.cleanup()
    def start_session(self,path,name,owned=False,**options):
        with self.sessions_lock:
            # A local single-operator product; close prior sessions, releasing temp data.
            for session in list(self.sessions.values()): session.close()
            self.sessions.clear()
            # Only one active stream. Closing its predecessor under the server
            # lock is the barrier before reusing the synchronous model session.
            if not self.model.is_file():raise FileNotFoundError("Model missing. Run python setup_assets.py --model.")
            st=self.model.stat();stamp=(self.model.resolve(),st.st_size,st.st_mtime_ns)
            cached=self._detector_cache
            reusable=(self.pipeline=="optimized" and stamp==self._model_stamp and cached is not None
                      and not cached._inference_failed and (cached.ort is not None or (self.backend=="cpu" and cached.net is not None)))
            if not reusable:
                cached=None;self._detector_cache=None
            s=AnalysisSession(path,name,self.model,self.target_fps,owned,self.backend,self.detail,self.gpu_device,
                              pipeline=self.pipeline,detector=cached,**options)
            if self.pipeline=="optimized":
                self._detector_cache=s.detector;self._model_stamp=stamp
            self.sessions[s.id]=s; return s
class Handler(BaseHTTPRequestHandler):
    protocol_version="HTTP/1.0"
    def log_message(self,fmt,*args):
        if not self.path.endswith("/frame"): super().log_message(fmt,*args)
    def _headers(self,status,ctype,length):
        self.send_response(status); self.send_header("Content-Type",ctype)
        self.send_header("Content-Length",str(length)); self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Cross-Origin-Resource-Policy","same-origin")
        self.end_headers()
    def json(self,obj,status=200):
        data=json.dumps(obj,allow_nan=False,separators=(",",":")).encode()
        self._headers(status,"application/json; charset=utf-8",len(data)); self.wfile.write(data)
    def file(self,p):
        if not p.is_file(): return self.json({"error":"Not found"},404)
        n=p.stat().st_size; c=mimetypes.guess_type(str(p))[0] or "application/octet-stream"
        # Chrome's video preview may request byte ranges.
        match=re.fullmatch(r"bytes=(\d+)-(\d*)",self.headers.get("Range",""))
        if match:
            start=int(match[1]); end=min(n-1,int(match[2]) if match[2] else n-1)
            if start>end:
                self.send_response(416); self.send_header("Content-Range",f"bytes */{n}"); self.end_headers(); return
            self.send_response(206); self.send_header("Content-Type",c); self.send_header("Accept-Ranges","bytes")
            self.send_header("Content-Range",f"bytes {start}-{end}/{n}"); self.send_header("Content-Length",str(end-start+1))
            self.send_header("Cache-Control","no-store"); self.end_headers()
            with p.open("rb") as f:
                f.seek(start); remain=end-start+1
                while remain:
                    d=f.read(min(remain,256*1024))
                    if not d: break
                    self.wfile.write(d); remain-=len(d)
        else:
            self._headers(200,c,n)
            with p.open("rb") as f: shutil.copyfileobj(f,self.wfile)
    def session(self,sid):
        with self.server.sessions_lock: return self.server.sessions.get(sid)
    def do_GET(self):
        path=urlparse(self.path).path
        try:
            if path=="/api/info":
                return self.json({"model":self.server.model.name,"ready":self.server.model.is_file(),
                                  "samples":[{"id":k,"name":v[0],"available":v[1].is_file()} for k,v in SAMPLES.items()]})
            if path.startswith("/samples/"):
                key=path.split("/")[-1]
                if key in SAMPLES: return self.file(SAMPLES[key][1])
            if path=="/": return self.file(STATIC/"index.html")
            if path.startswith("/static/"):
                p=(STATIC/unquote(path[len("/static/"):])).resolve()
                if p.parent==STATIC.resolve(): return self.file(p)
            return self.json({"error":"Not found"},404)
        except (BrokenPipeError,ConnectionResetError): pass
    def checked_origin(self):
        origin=self.headers.get("Origin")
        allowed={None,f"http://127.0.0.1:{self.server.server_port}",f"http://localhost:{self.server.server_port}"}
        if origin not in allowed: self.json({"error":"Local same-origin requests only."},403); return False
        return True
    def analysis_options(self):
        q=parse_qs(urlparse(self.path).query)
        mode=q.get("mode",["single"])[0]
        axis=q.get("axis",["vertical"])[0]
        split=float(q.get("split",["0.5"])[0])
        if mode not in ("single","cooperative") or axis not in ("vertical","horizontal") or not .15<=split<=.85:
            raise ValueError("Invalid analysis mode or split.")
        def one(name,default):return q.get(name,[default])[0]
        def enabled(name):
            value=one(name,"true")
            if value not in ("true","false"):raise ValueError("Invalid device enabled state.")
            return value=="true"
        route={"axis":one("route_axis","vertical"),"split":float(one("route_split","0.5")),
               "heading_a":one("heading_a","any"),"heading_b":one("heading_b","any"),
               "audience_a":one("audience_a","any"),"audience_b":one("audience_b","any"),
               "enabled_a":enabled("enabled_a"),"enabled_b":enabled("enabled_b")}
        return {"mode":mode,"axis":axis,"split":split,"route_options":route}
    def do_POST(self):
        if not self.checked_origin(): return
        path=urlparse(self.path).path; owned_path=None
        try:
            if path=="/api/upload":
                length=int(self.headers.get("Content-Length","0"))
                if not 0<length<=MAX_BYTES: return self.json({"error":"Choose a video under 500 MB."},400)
                name=Path(unquote(self.headers.get("X-Video-Name","video.mp4"))).name
                suffix=Path(name).suffix.lower()
                if suffix not in VIDEO_SUFFIXES: return self.json({"error":"Unsupported video extension."},400)
                owned_path=Path(self.server.temp.name)/(uuid.uuid4().hex+suffix)
                with owned_path.open("wb") as f:
                    remain=length
                    while remain:
                        data=self.rfile.read(min(remain,1024*1024))
                        if not data: raise ValueError("Upload interrupted.")
                        f.write(data); remain-=len(data)
                s=self.server.start_session(owned_path,name,True,**self.analysis_options()); owned_path=None
                return self.json(s.meta())
            if path.startswith("/api/sample/"):
                key=path.split("/")[-1]
                if key not in SAMPLES or not SAMPLES[key][1].is_file():
                    return self.json({"error":"Sample not installed. Run python setup_assets.py --samples, or upload your own clip."},404)
                name,p=SAMPLES[key]; s=self.server.start_session(p,name,**self.analysis_options())
                return self.json(s.meta())
            match=re.fullmatch(r"/api/session/([a-f0-9]{32})/frame",path)
            if match:
                s=self.session(match[1])
                if not s: return self.json({"error":"Analysis session ended. Start again."},404)
                return self.json(s.next())
            return self.json({"error":"Not found"},404)
        except (BrokenPipeError,ConnectionResetError): pass
        except Exception as e:
            print(f"Analysis error: {type(e).__name__}: {e}",flush=True)
            try: self.json({"error":str(e)},400)
            except (BrokenPipeError,ConnectionResetError): pass
        finally:
            if owned_path: owned_path.unlink(missing_ok=True)
    def do_DELETE(self):
        if not self.checked_origin(): return
        match=re.fullmatch(r"/api/session/([a-f0-9]{32})",urlparse(self.path).path)
        if not match: return self.json({"error":"Not found"},404)
        with self.server.sessions_lock:
            s=self.server.sessions.pop(match[1],None)
            if s:s.close()
        self.json({"closed":bool(s)})

def main():
    p=argparse.ArgumentParser(description="Your Guardian local video intelligence")
    p.add_argument("--port",type=int,default=8765)
    p.add_argument("--model",default=str(ROOT/"models"/"yolox_s.onnx"))
    p.add_argument("--analysis-fps",type=float,default=12.)
    p.add_argument("--backend",choices=["auto","cpu","directml"],default="auto")
    p.add_argument("--detail",choices=["auto","off","rotating","sweep","full"],default="auto",help="Full: every tile; sweep: two rotating tiles per frame.")
    p.add_argument("--gpu-device",default="auto",help="DXGI GPU index or auto (prefer NVIDIA)")
    p.add_argument("--pipeline",choices=["legacy","optimized"],default="optimized",help="Optimized preserves model inputs and thresholds; legacy is the reference rollback.")
    p.add_argument("--no-browser",action="store_true")
    args=p.parse_args()
    if not 2<=args.analysis_fps<=30: p.error("analysis-fps must be between 2 and 30")
    if args.gpu_device!="auto" and (not args.gpu_device.isdecimal()): p.error("gpu-device must be auto or a non-negative adapter index")
    cv2.setNumThreads(min(4,os.cpu_count() or 1))
    server=LocalServer(("127.0.0.1",args.port),args.model,args.analysis_fps,args.backend,args.detail,args.gpu_device,args.pipeline)
    url=f"http://127.0.0.1:{server.server_port}"
    print(f"Your Guardian | {url}\nLocal processing only. Press Ctrl+C to exit.",flush=True)
    if not args.no_browser: threading.Timer(.8,lambda:webbrowser.open(url)).start()
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close(); server.cleanup()
if __name__=="__main__": main()

