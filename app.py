"""Your Guardian: local-only, causal video analysis web application."""
import argparse, base64, json, math, mimetypes, os, re, shutil, tempfile, threading, time, uuid, webbrowser
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse,unquote
import cv2
from vision import Detector
from guardian_engine import Tracker,ConflictEngine,response_window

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

class AnalysisSession:
    def __init__(self,path,name,model,target_fps=12,owned=False,backend="auto",detail="auto",gpu_device="auto"):
        self.id=uuid.uuid4().hex; self.path=Path(path); self.name=name; self.owned=owned
        self.cap=cv2.VideoCapture(str(path))
        try:
            if not self.cap.isOpened(): raise ValueError("Cannot decode this video. Try an MP4 (H.264) file.")
            self.fps=float(self.cap.get(cv2.CAP_PROP_FPS))
            if not math.isfinite(self.fps) or self.fps<=0: raise ValueError("Source FPS unavailable. Convert to a constant-frame-rate MP4.")
            self.total=int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            self.stride=max(1,round(self.fps/target_fps))
            self.detector=Detector(model,backend=backend,detail=detail,gpu_device=gpu_device); self.tracker=Tracker(); self.risk=ConflictEngine()
        except Exception:
            self.cap.release(); raise
        self.model=Path(model).name; self.index=-1; self.processed=0; self.event_count=0
        self.work_seconds=0.; self.finished=False; self.lock=threading.Lock()
        self.prev_time=None; self.first_time=None; self.timestamp_method="Frame index / source FPS"
    def meta(self):
        return {"session":self.id,"name":self.name,"source_fps":round(self.fps,3),
                "analysis_fps":round(self.fps/self.stride,3),"total_frames":self.total,
                "duration":round(self.total/self.fps,3) if self.total>0 else None,"model":self.model,"backend":self.detector.backend,"detail":self.detector.detail,"gpu_device":self.detector.gpu_device_id}
    def done_payload(self):
        early=bool(self.total>0 and self.index+self.stride<self.total-1)
        return {"done":True,"processed":self.processed,"events_total":self.event_count,"source_ended_early":early,"last_frame":self.index,"reported_total_frames":self.total}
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
            h,w=frame.shape[:2]; dstart=time.perf_counter(); detections=self.detector.detect(frame)
            infer=time.perf_counter()-dstart
            tracks=self.tracker.update(detections,t)
            candidates,alerts,events=self.risk.step(tracks,t,(w,h),self.index)
            snapshot=make_jpeg(frame)
            self.processed+=1; self.event_count+=len(events); elapsed=time.perf_counter()-start
            self.work_seconds+=elapsed
            for e in events:
                e["latency_ms"]=round(elapsed*1000,1)
                e["timing_budget"]=response_window(e["ttc"],e["latency_ms"])
            rates=round(self.processed/max(self.work_seconds,.001),2)
            for c in candidates: c["timing_budget"]=response_window(c["ttc"],elapsed*1000)
            risk_tracks={i for c in alerts for i in c["ids"]}
            known_people={tr.id for tr in tracks if tr.id in risk_tracks and tr.label=="person"}
            known_vehicles={tr.id for tr in tracks if tr.id in risk_tracks and tr.label!="person"}
            source_elapsed=max(0.,t-self.first_time)
            compute_backlog=max(0.,self.work_seconds-source_elapsed)
            return {"done":False,"frame":self.index,"time":round(t,4),"width":w,"height":h,
                    "image":snapshot,"detections":len(detections),
                    "tracks":[tr.snapshot(t) for tr in tracks if tr.visible or t-tr.seen<=.36],
                    "candidates":candidates,"alerts":alerts,"events":events,"events_total":self.event_count,
                    "processed":self.processed,"latency_ms":round(elapsed*1000,1),
                    "infer_ms":round(infer*1000,1),"processing_fps":round(self.processed/max(self.work_seconds,.001),2),
                    "timestamp_method":self.timestamp_method,"inference_detail":self.detector.last_stats,
                    "at_risk_people":len(known_people),"at_risk_vehicles":len(known_vehicles),
                    "compute_backlog_s":round(compute_backlog,3),"source_elapsed_s":round(source_elapsed,3),
                    "realtime_capacity":rates>=self.fps/self.stride}
    def close(self):
        with self.lock:
            self.finished=True; self.cap.release()
            if self.owned:
                try: self.path.unlink(missing_ok=True)
                except OSError: pass

class LocalServer(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,addr,model,target_fps,backend="auto",detail="auto",gpu_device="auto"):
        super().__init__(addr,Handler); self.model=Path(model); self.target_fps=target_fps; self.backend=backend; self.detail=detail; self.gpu_device=gpu_device
        self.sessions={}; self.sessions_lock=threading.Lock(); self.temp=tempfile.TemporaryDirectory(prefix="guardian_")
    def cleanup(self):
        for session in list(self.sessions.values()): session.close()
        self.temp.cleanup()
    def start_session(self,path,name,owned=False):
        with self.sessions_lock:
            # A local single-operator product; close prior sessions, releasing temp data.
            for session in list(self.sessions.values()): session.close()
            self.sessions.clear()
            s=AnalysisSession(path,name,self.model,self.target_fps,owned,self.backend,self.detail,self.gpu_device)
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
                s=self.server.start_session(owned_path,name,True); owned_path=None
                return self.json(s.meta())
            if path.startswith("/api/sample/"):
                key=path.split("/")[-1]
                if key not in SAMPLES or not SAMPLES[key][1].is_file():
                    return self.json({"error":"Sample not installed. Run python setup_assets.py --samples, or upload your own clip."},404)
                name,p=SAMPLES[key]; s=self.server.start_session(p,name)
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
        with self.server.sessions_lock: s=self.server.sessions.pop(match[1],None)
        if s: s.close()
        self.json({"closed":bool(s)})

def main():
    p=argparse.ArgumentParser(description="Your Guardian local video intelligence")
    p.add_argument("--port",type=int,default=8765)
    p.add_argument("--model",default=str(ROOT/"models"/"yolox_s.onnx"))
    p.add_argument("--analysis-fps",type=float,default=12.)
    p.add_argument("--backend",choices=["auto","cpu","directml"],default="auto")
    p.add_argument("--detail",choices=["auto","off","rotating","sweep","full"],default="auto",help="Full: every tile; sweep: two rotating tiles per frame.")
    p.add_argument("--gpu-device",default="auto",help="DXGI GPU index or auto (prefer NVIDIA)")
    p.add_argument("--no-browser",action="store_true")
    args=p.parse_args()
    if not 2<=args.analysis_fps<=30: p.error("analysis-fps must be between 2 and 30")
    if args.gpu_device!="auto" and (not args.gpu_device.isdecimal()): p.error("gpu-device must be auto or a non-negative adapter index")
    cv2.setNumThreads(min(4,os.cpu_count() or 1))
    server=LocalServer(("127.0.0.1",args.port),args.model,args.analysis_fps,args.backend,args.detail,args.gpu_device)
    url=f"http://127.0.0.1:{server.server_port}"
    print(f"Your Guardian | {url}\nLocal processing only. Press Ctrl+C to exit.",flush=True)
    if not args.no_browser: threading.Timer(.8,lambda:webbrowser.open(url)).start()
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close(); server.cleanup()
if __name__=="__main__": main()
