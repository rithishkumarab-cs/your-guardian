"""Causal multi-object association and image-plane trajectory conflict estimation.
No source-specific coordinates, event labels, or future frames are used.
"""
from dataclasses import dataclass, field
from itertools import combinations
from collections import deque
import math
import numpy as np
from scipy.optimize import linear_sum_assignment

VEHICLES = {"bicycle", "motorbike", "car", "bus", "truck"}
@dataclass
class Detection:
    label: str
    confidence: float
    box: np.ndarray  # xyxy in original video coordinates
    @property
    def anchor(self):
        x1,y1,x2,y2=self.box
        return np.array([(x1+x2)/2, y2], dtype=float)

def iou(a,b):
    lt=np.maximum(a[:2],b[:2]); rb=np.minimum(a[2:],b[2:])
    inter=float(np.prod(np.maximum(rb-lt,0)))
    return inter / max(1.,np.prod(a[2:]-a[:2])+np.prod(b[2:]-b[:2])-inter)

@dataclass
class Track:
    id: int
    label: str
    box: np.ndarray
    confidence: float
    seen: float
    history: deque=field(default_factory=lambda: deque(maxlen=18))
    hits: int=1
    visible: bool=True
    _motion_cache: object=field(default=None,init=False,repr=False)
    @property
    def pos(self): return self.history[-1][1]
    @property
    def size(self): return np.maximum(self.box[2:]-self.box[:2], 2)
    @property
    def span(self): return self.history[-1][0]-self.history[0][0]
    def motion(self):
        if self._motion_cache is None: self._motion_cache=self._fit_motion()
        return self._motion_cache
    def _fit_motion(self):
        # Weighted least squares on recent observations, with a robust residual
        # rejection pass. Positions are ground-contact approximations, not GPS.
        points=[(t,p) for t,p in self.history if self.seen-t <= .85]
        if len(points)<3 or points[-1][0]-points[0][0]<.13:
            return np.zeros(2),False,0.
        ts=np.array([t-self.seen for t,p in points]); xy=np.array([p for t,p in points])
        w=np.exp(ts/0.6)
        design=np.column_stack([np.ones(len(ts)),ts])
        beta=np.linalg.lstsq(design*w[:,None]**.5,xy*w[:,None]**.5,rcond=None)[0]
        err=np.linalg.norm(xy-design@beta,axis=1)
        good=err <= max(3.,float(np.median(err))*2.7)
        if np.sum(good)>=3 and np.ptp(ts[good])>=.16:
            beta=np.linalg.lstsq(design[good]*w[good,None]**.5,xy[good]*w[good,None]**.5,rcond=None)[0]
        residual=float(np.median(np.linalg.norm(xy-design@beta,axis=1)))
        return beta[1],True,residual
    def estimate(self,t):
        velocity,ready,_=self.motion()
        return self.pos+velocity*max(0,t-self.seen)
    def update(self,d,t):
        self.box=d.box.copy(); self.seen=t; self.confidence=d.confidence
        self.history.append((t,d.anchor)); self.hits+=1; self.visible=True; self._motion_cache=None
    def snapshot(self,t):
        shift=self.estimate(t)-self.pos
        box=self.box+np.tile(shift,2)
        return {"id":self.id,"label":self.label,"confidence":round(self.confidence,3),
                "box":box.round(1).tolist(),"anchor":self.estimate(t).round(1).tolist(),
                "trail":[p.round(1).tolist() for _,p in self.history],
                "visible":self.visible,"age":round(t-self.seen,3),"hits":self.hits}

class Tracker:
    """Hungarian assignment using predicted position, overlap, and object class."""
    def __init__(self,max_missing=.65):
        self.tracks={}; self.next_id=1; self.max_missing=max_missing
    def update(self,detections,t):
        for k in list(self.tracks):
            if t-self.tracks[k].seen>self.max_missing: del self.tracks[k]
        tracks=list(self.tracks.values())
        for tr in tracks: tr.visible=False
        costs=np.full((len(tracks),len(detections)),1e5)
        for i,tr in enumerate(tracks):
            pred=tr.estimate(t); shift=pred-tr.pos
            pred_box=tr.box+np.tile(shift,2)
            for j,d in enumerate(detections):
                if tr.label!=d.label and not ({tr.label,d.label} <= {"bicycle","motorbike"}): continue
                size=np.maximum(d.box[2:]-d.box[:2],2)
                gate=max(10.,float(np.linalg.norm(tr.size))*.7+float(np.linalg.norm(shift))*.5)
                dist=float(np.linalg.norm(d.anchor-pred))
                ratio=float(np.max(np.maximum(size/tr.size,tr.size/size)))
                if dist>gate or ratio>2.8: continue
                costs[i,j]=.62*dist/gate+.28*(1-iou(pred_box,d.box))+.10*min(1.,math.log(ratio))
        matched=set()
        if costs.size:
            rows,cols=linear_sum_assignment(costs)
            for i,j in zip(rows,cols):
                if costs[i,j]>.96: continue
                tracks[i].update(detections[j],t); matched.add(j)
        for j,d in enumerate(detections):
            if j in matched: continue
            tr=Track(self.next_id,d.label,d.box.copy(),d.confidence,t)
            tr.history.append((t,d.anchor)); self.tracks[tr.id]=tr; self.next_id+=1
        return list(self.tracks.values())

def coupled_rider(a,b,t):
    """Avoid treating a person riding a detected bicycle/motorbike as a conflict.
    Conservative same-motion + contact proximity check, not a rider classifier."""
    if a.label=="person" and b.label in {"bicycle","motorbike"}: p,m=a,b
    elif b.label=="person" and a.label in {"bicycle","motorbike"}: p,m=b,a
    else: return False
    vp,rp,_=p.motion(); vm,rm,_=m.motion()
    if not (rp and rm): return False
    pb,mb=p.box,m.box
    x,y=p.estimate(t)
    within=(mb[0]-.12*m.size[0]<=x<=mb[2]+.12*m.size[0] and
            mb[1]-.25*m.size[1]<=y<=mb[3]+.12*m.size[1])
    same=np.linalg.norm(vp-vm) < max(9.,.4*max(np.linalg.norm(vp),np.linalg.norm(vm)))
    return bool(within and same)

class ConflictEngine:
    """Predict first overlap of approximate ground footprints under constant velocity.
    The result is a heuristic image-plane risk, NOT calibrated physical TTC."""
    def __init__(self,horizon=4.0,confirm_frames=3):
        self.horizon=horizon; self.confirm_frames=confirm_frames
        self.persistence={}; self.serial=0; self.forecast_times={}
        self.episodes={}; self.episode_serial=0
    def pair(self,a,b,t,frame_size):
        if a.label not in VEHICLES and b.label not in VEHICLES: return None
        if min(a.hits,b.hits)<3 or min(a.span,b.span)<.13 or max(t-a.seen,t-b.seen)>.36: return None
        if not (a.visible or b.visible) or coupled_rider(a,b,t): return None
        va,ra,ea=a.motion(); vb,rb,eb=b.motion()
        if not (ra and rb): return None
        # Highly unstable anchor histories are not sufficient evidence.
        if ea>max(5.,.19*a.size[1]) or eb>max(5.,.19*b.size[1]): return None
        # Image-plane following on a perspective road can look like a crash
        # simply because lanes converge visually. This MVP confirms cross-path
        # interactions, not same-direction rear-end predictions.
        speed_a=float(np.linalg.norm(va)); speed_b=float(np.linalg.norm(vb))
        moving_a=speed_a>max(4.,ea*4); moving_b=speed_b>max(4.,eb*4)
        if moving_a and moving_b:
            alignment=float(va@vb)/(speed_a*speed_b)
            if alignment>.90: return None
        elif not(moving_a or moving_b): return None
        elif ((not moving_a and a.label!="person") or (not moving_b and b.label!="person")):
            return None
        if not moving_a: va=np.zeros(2)
        if not moving_b: vb=np.zeros(2)
        pa,pb=a.estimate(t),b.estimate(t)
        # Approximate combined image-plane footprint, tight in vertical direction
        # to avoid treating ordinary parallel lanes as overlapping.
        scale=np.array([max(5.,.22*(a.size[0]+b.size[0])),
                         max(4.,.115*(a.size[1]+b.size[1]))])
        r=(pa-pb)/scale; v=(va-vb)/scale
        c=float(r@r)-1; av=float(v@v); bv=2*float(r@v)
        if c<=.08 or av<.04 or bv>=0: return None
        closest=-bv/(2*av); disc=bv*bv-4*av*c
        if disc<0 or closest<=0: return None
        entry=(-bv-math.sqrt(disc))/(2*av)
        if not .08<=entry<=self.horizon: return None
        dmin=float(np.linalg.norm(r+v*min(closest,self.horizon)))
        if dmin>.82: return None
        # Long forecasts require substantially more observed history and
        # a tighter convergence margin; a long horizon is not a guarantee.
        span=min(a.span,b.span)
        if entry>2.5 and (span<.45 or dmin>.60 or min(a.confidence,b.confidence)<.55): return None
        # Do not project an off-screen conflict point as a visible prediction.
        p1=pa+va*entry; p2=pb+vb*entry; midpoint=(p1+p2)/2
        width,height=frame_size
        if not (0<=midpoint[0]<width and 0<=midpoint[1]<height): return None
        quality=min(a.confidence,b.confidence)
        # Evidence quality, not probability of crashing.
        return {"key":f"{min(a.id,b.id)}-{max(a.id,b.id)}","ids":[a.id,b.id],
                "labels":[a.label,b.label],"ttc":round(entry,3),
                "closest_normalized":round(dmin,3),"confidence":round(quality,3),
                "point":midpoint.round(1).tolist(),"radius":scale.round(1).tolist(),
                "paths":[[pa.round(1).tolist(),p1.round(1).tolist()],
                         [pb.round(1).tolist(),p2.round(1).tolist()]],
                "memory":not(a.visible and b.visible),
                "history_span":round(span,3),
                "fit_residual":round(max(ea/max(4.,a.size[1]),eb/max(4.,b.size[1])),3),
                "observed_peers":int(a.visible)+int(b.visible),
                "predicted_conflict_time":round(t+entry,3),
                "reason":"Projected contact footprints converge in the same time window."}
    def step(self,tracks,t,frame_size,frame_no):
        candidates=[]
        for a,b in combinations(tracks,2):
            risk=self.pair(a,b,t,frame_size)
            if risk is not None: candidates.append(risk)
        keys={c["key"] for c in candidates}
        counts={}; forecasts={}; events=[]; alerts=[]
        # Keep an episode through a brief forecast dropout; do not repeatedly
        # speak about a pair while its warning fluctuates frame to frame.
        for k in list(self.episodes):
            if t-self.episodes[k]["last"]>.75: del self.episodes[k]
        for c in sorted(candidates,key=lambda x:x["ttc"]):
            k=c["key"]; forecast=t+c["ttc"]; forecasts[k]=forecast
            credible=not c["memory"] and c["confidence"]>=.45
            consistent=k not in self.forecast_times or abs(forecast-self.forecast_times[k])<=.50
            count=(self.persistence.get(k,0)+1 if consistent else 1) if credible else 0
            counts[k]=count
            # Early advisory is a distinct recorded event. A strong imminent
            # prediction may speak after one forecast, but only after >=3
            # real observations and reliable trajectory fit; otherwise require
            # consistent independent forecasts. Never initiate from memory.
            strong=credible and c["confidence"]>=.67 and c["fit_residual"]<=.065 and c["ttc"]<=1.8 and (
                c["closest_normalized"]<=.68 or
                (c["history_span"]>=.65 and c["confidence"]>=.70 and c["fit_residual"]<=.05 and c["closest_normalized"]<=.82))
            early=credible and ((strong and c["history_span"]>=.15) or (count>=2 and c["closest_normalized"]<=.72))
            critical=credible and count>=self.confirm_frames and c["ttc"]<=1.5 and c["history_span"]>=.23
            episode=self.episodes.get(k)
            if episode: episode["last"]=t
            c["level"]="critical" if critical else "advisory" if early else "watch"
            if early or critical:
                if not episode:
                    self.episode_serial+=1
                    episode={"id":self.episode_serial,"last":t,"first":t,"stages":set()}
                    self.episodes[k]=episode
                c["episode_id"]=episode["id"]; c["first_warning_time"]=round(episode["first"],3)
                # When the first credible forecast is already critical, still
                # record exactly one event, not two fictitious earlier warnings.
                level=c["level"]
                if level not in episode["stages"] and not (level=="advisory" and "critical" in episode["stages"]):
                    self.serial+=1
                    events.append({**c,"event_id":self.serial,"time":round(t,4),"frame":int(frame_no)})
                    episode["stages"].add(level)
                alerts.append(c)
        self.persistence=counts; self.forecast_times=forecasts
        candidates.sort(key=lambda c:(0 if c["level"]=="critical" else 1 if c["level"]=="advisory" else 2,c["ttc"]))
        alerts.sort(key=lambda c:(0 if c["level"]=="critical" else 1,c["ttc"]))
        return candidates,alerts,events

def response_window(ttc,processing_ms,delivery_ms=0,reaction_s=2.5):
    """Illustrative timing budget, not a physical stopping calculation."""
    remain=float(ttc)-(float(processing_ms)+float(delivery_ms))/1000.
    return {"estimated_after_processing_s":round(remain,3),
            "assumed_reaction_s":float(reaction_s),
            "after_reaction_s":round(remain-reaction_s,3),
            "timing_status":"insufficient_reaction_window" if remain<reaction_s else "time_for_reaction_only",
            "metric_stopping_feasibility":"unknown_without_calibration"}
