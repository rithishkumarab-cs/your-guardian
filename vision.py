"""YOLOX COCO inference through OpenCV DNN; no training or network at runtime."""
import os, math, time, sys
from pathlib import Path
import cv2
import numpy as np
from guardian_engine import Detection, iou, VEHICLES
from gpu_adapter import choose_device

ROAD_CLASSES={0:"person",1:"bicycle",2:"car",3:"motorbike",5:"bus",7:"truck"}

class Detector:
    def __init__(self,model,score=.28,backend="auto",detail="auto",gpu_device="auto",pipeline="optimized"):
        if pipeline not in ("legacy","optimized"):raise ValueError("Unknown performance pipeline.")
        self.pipeline=pipeline
        self.model=Path(model)
        if not self.model.is_file():
            raise FileNotFoundError("Model missing. Run python setup_assets.py --model.")
        self.side=416 if "tiny" in self.model.name.lower() or "nano" in self.model.name.lower() else 640
        self.score=score; self.net=None; self.ort=None; self.backend="OpenCV CPU"
        self.backend_note=""; self._inference_failed=False; self.detail=detail; self.scan_index=0; self.last_stats={}
        self.requested_backend=backend; self.gpu_device_id=None; self.gpu_name=None
        if backend in ("auto","directml"):
            try:
                import onnxruntime as ort
                if "DmlExecutionProvider" not in ort.get_available_providers():
                    raise RuntimeError("DmlExecutionProvider not available. Install onnxruntime-directml in this virtual environment.")
                device_id,device_name=choose_device(gpu_device)
                options=ort.SessionOptions()
                options.enable_mem_pattern=False
                options.execution_mode=ort.ExecutionMode.ORT_SEQUENTIAL
                options.graph_optimization_level=ort.GraphOptimizationLevel.ORT_ENABLE_ALL
                self.ort=ort.InferenceSession(str(self.model),sess_options=options,
                    providers=[("DmlExecutionProvider",{"device_id":str(device_id)}),"CPUExecutionProvider"])
                if self.ort.get_providers()[0]!="DmlExecutionProvider": raise RuntimeError("DirectML not active")
                self.ort.disable_fallback()
                self.input_name=self.ort.get_inputs()[0].name
                self.gpu_device_id=device_id; self.gpu_name=device_name
                self.backend=f"DirectML · {device_name}"
                print(f"[Guardian] DirectML selected: {device_name} (DXGI {device_id})",file=sys.stderr,flush=True)
            except Exception as exc:
                self.ort=None
                if backend=="directml":
                    raise RuntimeError(f"DirectML unavailable: {exc}. Run python gpu_check.py or use --backend cpu.") from exc
                self.backend_note=f"DirectML unavailable; CPU fallback: {exc}"
        if self.ort is None:self._load_cpu()
        grids=[]; strides=[]
        for s in (8,16,32):
            yy,xx=np.meshgrid(np.arange(self.side//s),np.arange(self.side//s),indexing="ij")
            grids.append(np.stack([xx,yy],axis=-1).reshape(-1,2))
            strides.append(np.full((len(grids[-1]),1),s))
        self.grid=np.concatenate(grids).astype(np.float32)
        self.strides=np.concatenate(strides).astype(np.float32)
        self._road_ids=np.array(tuple(ROAD_CLASSES))
        # Bounded, single-session scratch buffers. Inference stays synchronous:
        # never submit concurrent Run calls to the same DirectML session.
        self._padded=np.empty((self.side,self.side,3),dtype=np.uint8) if pipeline=="optimized" else None
        self._blob=np.empty((1,3,self.side,self.side),dtype=np.float32) if pipeline=="optimized" else None
        self._tile_cache=None
        self._timings={}
    def reset_stream(self):
        self.scan_index=0; self.last_stats={}; self._timings={}; self._tile_cache=None
    def _tile_layout(self,w,h):
        key=(w,h,self.side)
        if getattr(self,"pipeline","legacy")=="optimized" and self._tile_cache is not None and self._tile_cache[0]==key:
            return self._tile_cache[1]
        cols=max(2,math.ceil(w/(self.side*2.4))); rows=max(2,math.ceil(h/(self.side*2.4)))
        tw=min(w,math.ceil(w/cols*1.22)); th=min(h,math.ceil(h/rows*1.22))
        xs=np.linspace(0,w-tw,cols).round().astype(int); ys=np.linspace(0,h-th,rows).round().astype(int)
        layout=(tw,th,[(int(x),int(y),int(x)+tw,int(y)+th) for y in ys for x in xs])
        if getattr(self,"pipeline","legacy")=="optimized":self._tile_cache=(key,layout)
        return layout
    def _load_cpu(self):
        self.net=cv2.dnn.readNetFromONNX(str(self.model))
        self.net.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
        self.net.setPreferableTarget(cv2.dnn.DNN_TARGET_CPU)
        self.backend="OpenCV CPU"
    def _forward(self,blob):
        if self.ort is not None:
            try: return self.ort.run(None,{self.input_name:np.ascontiguousarray(blob,dtype=np.float32)})[0]
            except Exception as exc:
                self.ort=None
                if self.requested_backend=="directml":
                    self._inference_failed=True
                    raise RuntimeError(f"DirectML inference failed: {exc}. Run python gpu_check.py or use --backend cpu.") from exc
                self.gpu_device_id=None; self.gpu_name=None
                self.backend_note="DirectML inference failed; CPU fallback."; self._load_cpu()
        try:
            self.net.setInput(blob)
            return self.net.forward()
        except Exception:
            self._inference_failed=True
            raise
    def detect(self,image):
        h,w=image.shape[:2]
        started=time.perf_counter()
        self._timings={"prepare_ms":0.,"forward_ms":0.,"postprocess_ms":0.,"inference_calls":0}
        full=self._detect_image(image,self.score)
        enhanced=self.detail in ("full","rotating","sweep") or (self.detail=="auto" and max(w,h)>=2560)
        extra=[]; scans=0; tile_count=0
        if enhanced:
            # Uniform overlapping tiles cover the entire image, not a manually
            # selected horizon. Rotate one tile per frame to bound inference cost.
            tw,th,tiles=self._tile_layout(w,h)
            tile_count=len(tiles)
            # Sweep covers all tiles across multiple sampled frames. It
            # does not pretend the skipped tiles were inferred at this time.
            per_frame=tile_count if self.detail=="full" else min(2,tile_count) if self.detail=="sweep" else 1
            chosen=[tiles[(self.scan_index+i)%tile_count] for i in range(per_frame)]
            self.scan_index=(self.scan_index+per_frame)%tile_count
            for x,y,x2,y2 in chosen:
                scans+=1
                for d in self._detect_image(image[y:y2,x:x2],max(.20,self.score-.04)):
                    # Reject crop-edge fragments where a complete box is not known.
                    b=d.box
                    if (x>0 and b[0]<=2) or (y>0 and b[1]<=2) or (x2<w and b[2]>=tw-3) or (y2<h and b[3]>=th-3): continue
                    d.box=d.box+np.array([x,y,x,y],dtype=float)
                    extra.append(d)
        selected=[]
        for d in sorted(full+extra,key=lambda d:d.confidence,reverse=True):
            if any((d.label==q.label and iou(d.box,q.box)>.45) or
                   (d.label in VEHICLES and q.label in VEHICLES and iou(d.box,q.box)>.62) for q in selected):continue
            selected.append(d)
        self.last_stats={"full_frame_detections":len(full),"detail_only_detections":sum(1 for d in selected if all(iou(d.box,q.box)<.35 for q in full)),
                         "tiles_processed":scans,"tiles_total":tile_count,"detail_mode":self.detail,"backend":self.backend,"backend_note":self.backend_note,"gpu_device":self.gpu_device_id,"gpu_name":self.gpu_name}
        self.last_stats["pipeline"]=getattr(self,"pipeline","legacy")
        self.last_stats["stage_ms"]={**self._timings,
            "detector_total_ms":(time.perf_counter()-started)*1000}
        return selected
    def _prepare(self,image):
        h,w=image.shape[:2]; r=min(self.side/h,self.side/w)
        resized=cv2.resize(image,(max(1,int(w*r)),max(1,int(h*r))),interpolation=cv2.INTER_LINEAR)
        rh,rw=resized.shape[:2]
        if self.pipeline=="legacy":
            padded=np.full((self.side,self.side,3),114,dtype=np.uint8)
            padded[:rh,:rw]=resized
            blob=cv2.dnn.blobFromImage(padded,1.,(self.side,self.side),swapRB=False,crop=False)
        else:
            self._padded.fill(114); self._padded[:rh,:rw]=resized
            # Same uint8 BGR -> contiguous float32 NCHW conversion, scale 1.
            np.copyto(self._blob[0],self._padded.transpose(2,0,1),casting="unsafe")
            blob=self._blob
        return blob,r
    def _detect_image(self,image,score):
        h,w=image.shape[:2]; started=time.perf_counter()
        blob,r=self._prepare(image)
        prepared=time.perf_counter()
        pred=np.asarray(self._forward(blob)).reshape(-1,85)
        forwarded=time.perf_counter()
        out=self._decode(pred,score,h,w,r)
        self._timings["prepare_ms"]+=(prepared-started)*1000
        self._timings["forward_ms"]+=(forwarded-prepared)*1000
        self._timings["postprocess_ms"]+=(time.perf_counter()-forwarded)*1000
        self._timings["inference_calls"]+=1
        return out
    def _decode(self,pred,score,h,w,r):
        if len(pred)!=len(self.grid): raise RuntimeError("Unexpected YOLOX model output. Use the supplied official YOLOX ONNX.")
        # Official release exports raw center/grid offsets and log sizes.
        if self.pipeline=="legacy":
            pred=pred.copy()
            pred[:,:2]=(pred[:,:2]+self.grid)*self.strides
            pred[:,2:4]=np.exp(np.clip(pred[:,2:4],-10,10))*self.strides
        classes=np.argmax(pred[:,5:],axis=1)
        scores=pred[:,4]*pred[np.arange(len(pred)),5+classes]
        keep=np.isin(classes,self._road_ids) & (scores>=score)
        pred=pred[keep]; classes=classes[keep]; scores=scores[keep]
        if self.pipeline=="optimized" and len(pred):
            # Filtering uses ONLY columns 4 onward; coordinates cannot influence
            # this mask. Preserve candidate order, float32 math and NMS inputs.
            grid=self.grid[keep]; strides=self.strides[keep]
            pred[:,:2]=(pred[:,:2]+grid)*strides
            pred[:,2:4]=np.exp(np.clip(pred[:,2:4],-10,10))*strides
        if not len(pred): return []
        xyxy=np.column_stack([pred[:,:2]-pred[:,2:4]/2,pred[:,:2]+pred[:,2:4]/2])/r
        xyxy[:,[0,2]]=np.clip(xyxy[:,[0,2]],0,w-1)
        xyxy[:,[1,3]]=np.clip(xyxy[:,[1,3]],0,h-1)
        out=[]
        for c in ROAD_CLASSES:
            idx=np.where(classes==c)[0]
            if not len(idx): continue
            rects=np.column_stack([xyxy[idx,:2],xyxy[idx,2:]-xyxy[idx,:2]])
            nms=cv2.dnn.NMSBoxes(rects.tolist(),scores[idx].tolist(),score,.45)
            for k in np.asarray(nms,dtype=int).reshape(-1):
                j=idx[k]; b=xyxy[j]
                if b[2]-b[0]<4 or b[3]-b[1]<6: continue
                out.append(Detection(ROAD_CLASSES[c],float(scores[j]),b.astype(float)))
        # Suppress overlapping competing vehicle labels from the same physical
        # object (e.g. bicycle vs motorbike). Preserve distinct person boxes.
        selected=[]
        for d in sorted(out,key=lambda d:d.confidence,reverse=True):
            if d.label in VEHICLES and any(q.label in VEHICLES and iou(d.box,q.box)>.62 for q in selected):
                continue
            selected.append(d)
        return selected

