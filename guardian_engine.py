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
    source: str = ""  # latest actual observation; not inferred from position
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
    source: str=""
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
        self.box=d.box.copy(); self.seen=t; self.confidence=d.confidence; self.source=d.source
        self.history.append((t,d.anchor)); self.hits+=1; self.visible=True; self._motion_cache=None
    def snapshot(self,t):
        shift=self.estimate(t)-self.pos
        box=self.box+np.tile(shift,2)
        return {"id":self.id,"label":self.label,"confidence":round(self.confidence,3),
                "box":box.round(1).tolist(),"anchor":self.estimate(t).round(1).tolist(),
                "trail":[p.round(1).tolist() for _,p in self.history],
                "visible":self.visible,"age":round(t-self.seen,3),"hits":self.hits,"source":self.source}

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
            tr=Track(self.next_id,d.label,d.box.copy(),d.confidence,t,source=d.source)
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


class EnhancedConflictEngine(ConflictEngine):
    """Causal, multi-window image-plane forecasting with conservative extension.

    The original 4 s engine remains the imminent-conflict fallback. Additional
    forecasts (at most 6 s) require observed, stable motion in two time windows
    and agreement across all combinations of those velocities. This is a
    heuristic sensitivity range, not a calibrated confidence interval.
    """
    def __init__(self):
        super().__init__()
        self.extended_horizon=6.
        self.profiles={}

    def step(self,tracks,t,frame_size,frame_no):
        self.profiles={}
        return super().step(tracks,t,frame_size,frame_no)

    def profile(self,tr):
        if tr.id in self.profiles: return self.profiles[tr.id]
        v,ready,res=tr.motion()
        points=[(t,p) for t,p in tr.history if tr.seen-t<=.85]
        recent=[(t,p) for t,p in points if tr.seen-t<=.40]
        out=None
        if ready and tr.visible and len(points)>=5 and len(recent)>=3 and points[-1][0]-points[0][0]>=.35 and recent[-1][0]-recent[0][0]>=.15:
            ts=np.array([t-tr.seen for t,_ in recent])
            xy=np.array([p for _,p in recent])
            design=np.column_stack([np.ones(len(ts)),ts])
            beta=np.linalg.lstsq(design,xy,rcond=None)[0]
            short=beta[1]; short_res=float(np.median(np.linalg.norm(xy-design@beta,axis=1)))
            speed=float(np.linalg.norm(v)); short_speed=float(np.linalg.norm(short))
            residual=max(res,short_res)
            # Check for acceleration, braking or turning rather than blindly
            # extrapolating the old velocity. Both fits must agree sufficiently.
            if residual<=max(2.,.075*tr.size[1]) and np.linalg.norm(short-v)<=max(3.,.22*max(speed,short_speed)):
                moving=min(speed,short_speed)>max(4.,4*residual)
                if moving: out=(v,short,residual,True)
                elif tr.label=="person" and max(speed,short_speed)<=max(4.,4*residual):
                    out=(np.zeros(2),np.zeros(2),residual,False)
        self.profiles[tr.id]=out
        return out

    @staticmethod
    def overlap(pa,pb,va,vb,scale,horizon):
        """First/last overlapping time of pair footprints (same time, not
        merely intersecting geometric lines)."""
        r=(pa-pb)/scale; v=(va-vb)/scale
        c=float(r@r)-1.; av=float(v@v); bv=2.*float(r@v)
        disc=bv*bv-4.*av*c
        if c<=.08 or av<.04 or bv>=0 or disc<0:return None
        entry=(-bv-math.sqrt(disc))/(2.*av)
        exit=(-bv+math.sqrt(disc))/(2.*av)
        closest=min(horizon,-bv/(2.*av))
        dmin=float(np.linalg.norm(r+v*closest))
        if not .08<=entry<=horizon:return None
        return entry,exit,dmin,closest

    @staticmethod
    def arrival(pos,vel,point,scale,horizon):
        """Approximate interval within a common conflict region."""
        r=(pos-point)/scale; v=vel/scale
        av=float(v@v); bv=2.*float(r@v); c=float(r@r)-1.
        if av<1e-9:return (0.,horizon) if c<=0 else None
        disc=bv*bv-4.*av*c
        if disc<0:return None
        a=max(0.,(-bv-math.sqrt(disc))/(2.*av))
        b=min(horizon,(-bv+math.sqrt(disc))/(2.*av))
        return (a,b) if a<=b else None

    def pair(self,a,b,t,frame_size):
        base=super().pair(a,b,t,frame_size)
        if base is not None:
            base["forecast_model"]="original motion fallback"
            base["forecast_window_s"]=None
        if (a.label not in VEHICLES and b.label not in VEHICLES) or not(a.visible and b.visible) or coupled_rider(a,b,t):
            return base
        if min(a.confidence,b.confidence)<.55:return base
        ap=self.profile(a); bp=self.profile(b)
        if ap is None or bp is None:return base
        va,sa,ea,ma=ap; vb,sb,eb,mb=bp
        if not(ma or mb):return base
        if ma and mb and float(va@vb)/max(1e-9,float(np.linalg.norm(va)*np.linalg.norm(vb)))>.90:return base
        pa,pb=a.pos,b.pos
        scale=np.array([max(5.,.22*(a.size[0]+b.size[0])),max(4.,.115*(a.size[1]+b.size[1]))])
        # Four combinations of recent and longer-window velocity estimates.
        # No extra prediction is accepted purely from an inflated footprint.
        hypotheses=[]
        for av in (va,sa):
            for bv in (vb,sb):
                ov=self.overlap(pa,pb,av,bv,scale,self.extended_horizon)
                if ov is None or ov[2]>.60:return base
                hypotheses.append((ov,av,bv))
        nominal=hypotheses[0][0]
        entry,exit,dmin,closest=nominal
        starts=[h[0][0] for h in hypotheses]
        exits=[h[0][1] for h in hypotheses]
        # Account for observed positional fit residual as an additional
        # sensitivity term in seconds, not a statistical confidence claim.
        closing=float(np.linalg.norm(va-vb))
        jitter=min(.40,(ea+eb)/max(4.,closing))
        lo=max(0.,min(starts)-jitter); hi=max(starts)+jitter
        # Too much forecast drift means it is not a supported early advisory.
        if hi-lo>max(.35,min(.90,.18*entry)) or max(starts)>min(exits):return base
        point=(pa+va*closest+pb+vb*closest)/2
        width,height=frame_size
        if not(0<=point[0]<width and 0<=point[1]<height):return base
        # All fitted paths must reach the nominal conflict region during
        # overlapping arrival windows. Return the envelope for inspection.
        intervals=[]
        for ov,av,bv in hypotheses:
            aa=self.arrival(pa,av,point,scale,self.extended_horizon)
            bb=self.arrival(pb,bv,point,scale,self.extended_horizon)
            if aa is None or bb is None or max(aa[0],bb[0])>min(aa[1],bb[1]):return base
            intervals.append((aa,bb))
        # Preserve the original candidate exactly for the baseline-supported
        # region. Supplement it with the measured sensitivity information.
        # If the original declined the pair, accept only a corroborated,
        # *future* encounter (not a relaxation for near-contact frames).
        if base is None:
            if entry<=2.5 or min(a.span,b.span)<.45:return None
            base={"key":f"{min(a.id,b.id)}-{max(a.id,b.id)}","ids":[a.id,b.id],
                  "labels":[a.label,b.label],"ttc":round(entry,3),
                  "closest_normalized":round(dmin,3),"confidence":round(min(a.confidence,b.confidence),3),
                  "point":((pa+va*entry+pb+vb*entry)/2).round(1).tolist(),"radius":scale.round(1).tolist(),
                  "paths":[[pa.round(1).tolist(),(pa+va*entry).round(1).tolist()],
                           [pb.round(1).tolist(),(pb+vb*entry).round(1).tolist()]],
                  "memory":False,"history_span":round(min(a.span,b.span),3),
                  "fit_residual":round(max(ea/max(4.,a.size[1]),eb/max(4.,b.size[1])),3),
                  "observed_peers":2,"predicted_conflict_time":round(t+entry,3),
                  "reason":"Two observed motion windows agree on a future same-time footprint overlap."}
        base.update({"forecast_model":"multi-window agreement",
                     "forecast_window_s":[round(lo,3),round(hi,3)],
                     "arrival_windows_s":[[round(min(x[i][0] for x in intervals),3),
                                           round(max(x[i][1] for x in intervals),3)] for i in (0,1)],
                     "forecast_hypotheses":len(hypotheses)})
        return base


class ComparisonEngine:
    """Paired shadow evaluation: same detections, same track IDs, same time.

    Only enhanced events are delivered to the application. The original
    engine retains independent persistence/episode state, and records first
    warnings by pair (first-ever warning for those IDs, not separate episodes).
    """
    def __init__(self):
        self.original=ConflictEngine()
        self.enhanced=EnhancedConflictEngine()
        self.first={"original":{},"enhanced":{}}
        self.totals={"original":0,"enhanced":0}
        self.episodes={"original":set(),"enhanced":set()}
        self.comparison={}

    def step(self,tracks,t,frame_size,frame_no):
        _,_,old=self.original.step(tracks,t,frame_size,frame_no)
        candidates,alerts,new=self.enhanced.step(tracks,t,frame_size,frame_no)
        for mode,events in (("original",old),("enhanced",new)):
            self.totals[mode]+=len(events)
            for e in events:
                self.episodes[mode].add(e["episode_id"])
                self.first[mode].setdefault(e["key"],{"time":e["time"],"ttc":e["ttc"],"ids":e["ids"],"labels":e["labels"],
                    "forecast_model":e.get("forecast_model","original"),"forecast_window_s":e.get("forecast_window_s")})
        pairs={}
        counts={"earlier":0,"same":0,"later":0,"enhanced_only":0,"original_only":0}
        for key in sorted(self.first["original"].keys()|self.first["enhanced"].keys()):
            before=self.first["original"].get(key); after=self.first["enhanced"].get(key)
            gain=round(before["time"]-after["time"],4) if before and after else None
            status=("earlier" if gain>0 else "later" if gain<0 else "same") if gain is not None else ("enhanced_only" if after else "original_only")
            counts[status]+=1
            pairs[key]={"original":before,"enhanced":after,"source_time_gain_s":gain,"status":status}
        self.comparison={"warning_events":dict(self.totals),
                         "warning_episodes":{k:len(v) for k,v in self.episodes.items()},
                         "pair_counts":counts,"pairs":pairs}
        return candidates,alerts,new

def response_window(ttc,processing_ms,delivery_ms=0,reaction_s=2.5,backlog_ms=0,earliest_s=None):
    """Illustrative replay timing, not measured physical delivery or stopping.

    Replay backlog includes current processing, so use max, not a sum.
    Browser, camera and real roadside-device delays are not measured.
    """
    nominal=float(ttc)
    earliest=nominal if earliest_s is None else min(nominal,float(earliest_s))
    compute=max(float(processing_ms),float(backlog_ms))
    remain=earliest-(compute+float(delivery_ms))/1000.
    return {"estimated_after_processing_s":round(nominal-float(processing_ms)/1000.,3),
            "estimated_available_s":round(remain,3),"earliest_forecast_s":round(earliest,3),
            "compute_delay_s":round(compute/1000.,3),"assumed_delivery_ms":float(delivery_ms),
            "assumed_reaction_s":float(reaction_s),"after_reaction_s":round(remain-reaction_s,3),
            "timing_status":"insufficient_reaction_window" if remain<reaction_s else "time_for_reaction_only",
            "metric_stopping_feasibility":"unknown_without_calibration"}


def restricted_views(frame, axis="vertical", split=.5):
    """Disjoint masks of one frame. Neither view receives the opposite pixels."""
    if axis not in ("vertical", "horizontal") or not .15 <= split <= .85:
        raise ValueError("Choose a vertical/horizontal split between 15% and 85%.")
    h,w=frame.shape[:2]
    dim=w if axis=="vertical" else h
    if dim<2: raise ValueError("Frame too small to split.")
    cut=max(1,min(dim-1,round(dim*split)))
    a=np.full_like(frame,114); b=np.full_like(frame,114)
    if axis=="vertical":
        a[:,:cut]=frame[:,:cut]; b[:,cut:]=frame[:,cut:]
    else:
        a[:cut]=frame[:cut]; b[cut:]=frame[cut:]
    return a,b,cut


ROUTE_HEADINGS={"any":None,"right":(1.,0.),"left":(-1.,0.),"down":(0.,1.),"up":(0.,-1.)}
ROUTE_AUDIENCES={"any","pedestrian","vehicle"}


class WarningRouter:
    """Virtual approach-facing devices, independent of camera provenance.

    Rectangular half-frame approach regions and optional audience/heading
    constraints are operator configuration in image coordinates. No metric
    road calibration, physical routing, or exact-person delivery is implied.
    Only currently corroborated advisory/critical alerts can activate a device.
    """
    def __init__(self,axis="vertical",split=.5,heading_a="any",heading_b="any",
                 audience_a="any",audience_b="any",enabled_a=True,enabled_b=True):
        if axis not in ("vertical","horizontal") or not .15<=split<=.85:
            raise ValueError("Invalid virtual approach boundary.")
        if any(h not in ROUTE_HEADINGS for h in (heading_a,heading_b)):
            raise ValueError("Invalid virtual device heading.")
        if any(a not in ROUTE_AUDIENCES for a in (audience_a,audience_b)):
            raise ValueError("Invalid virtual device audience.")
        if not isinstance(enabled_a,bool) or not isinstance(enabled_b,bool):
            raise ValueError("Device enabled state must be boolean.")
        self.axis=axis; self.split=float(split)
        self.devices={"A":{"heading":heading_a,"audience":audience_a,"enabled":enabled_a},
                      "B":{"heading":heading_b,"audience":audience_b,"enabled":enabled_b}}
        self.ttl_ms=1000
        self.last_signature={}
        self.counts={k:{"activations":0,"active_frames":0,"first_activation":None} for k in self.devices}
        self.transition_count=0
        self.seq=0
        self.last_time=None
        self.finished=False
        self.last_result=None

    def config(self):
        return {"axis":self.axis,"split":self.split,"devices":{k:dict(v) for k,v in self.devices.items()},
                "ttl_ms":self.ttl_ms,"coordinate_space":"uncalibrated image-plane approach regions"}

    @staticmethod
    def message(label,peer):
        if label=="person":return "WAIT — APPROACHING VEHICLE"
        if peer=="person":return "SLOW DOWN — PEDESTRIAN AHEAD"
        return "SLOW DOWN — CROSSING TRAFFIC"

    def _target(self,c,i,tr,peer,w,h):
        # Route by the latest actual position, not by camera A/B provenance.
        key="A" if float(tr.pos[0 if self.axis=="vertical" else 1])/(w if self.axis=="vertical" else h)<self.split else "B"
        cfg=self.devices[key]
        v,ready,_=tr.motion()
        point=np.array(c["point"],dtype=float)
        radius=np.maximum(np.array(c["radius"],dtype=float),1.)
        near=float(np.linalg.norm((tr.pos-point)/radius))<=1.
        moving=ready and float(np.linalg.norm(v))>4.
        normalized=v/np.array([w,h],dtype=float)
        norm=float(np.linalg.norm(normalized))
        heading="stationary/uncertain"
        if moving and norm>0:
            heading=("right" if normalized[0]>0 else "left") if abs(normalized[0])>=abs(normalized[1]) else ("down" if normalized[1]>0 else "up")
        target={"track_id":tr.id,"label":tr.label,"peer_id":peer.id,"peer_label":peer.label,
                "pair":c["ids"],"pair_key":c["key"],"episode_id":c.get("episode_id"),
                "source":tr.source or "single","approach":key,"heading":heading,
                "level":c["level"],"projected_ttc_s":c["ttc"],
                "anchor_fraction":[round(float(tr.pos[0])/w,4),round(float(tr.pos[1])/h,4)],
                "requested_message":self.message(tr.label,peer.label)}
        reason=None
        if not cfg["enabled"]:reason="device_disabled"
        elif cfg["audience"]!="any" and cfg["audience"]!=("pedestrian" if tr.label=="person" else "vehicle"):
            reason="audience_mismatch"
        elif not(0<=tr.pos[0]<w and 0<=tr.pos[1]<h):reason="anchor_outside_view"
        elif not ready:reason="motion_unavailable"
        elif moving and not near and float(v@(point-tr.pos))<=0:reason="not_approaching_conflict"
        elif not moving and tr.label!="person":reason="vehicle_direction_unreliable"
        elif cfg["heading"]!="any":
            axis=np.array(ROUTE_HEADINGS[cfg["heading"]],dtype=float)
            if not moving or norm<=0 or float(normalized@axis)/norm<.5:reason="heading_mismatch"
        if reason:
            return key,{**target,"reason":reason},False
        return key,{**target,"reason":"observed anchor in configured approach; heading/audience accepted"},True

    def _result(self,t,routed,unrouted,evidence_available,terminal=None):
        self.seq+=1
        outputs={}; changes=[]
        for key,cfg in self.devices.items():
            targets=sorted(routed[key],key=lambda a:(0 if a["level"]=="critical" else 1,a["projected_ttc_s"],a["track_id"],a["peer_id"]))
            if terminal:
                state="unavailable"; reason=terminal
            elif not cfg["enabled"]:
                state="unavailable"; reason="device_disabled"
            elif targets:
                state="active"; reason="routed_conflict"
            elif not evidence_available:
                state="unavailable"; reason="insufficient_current_observations"
            else:
                state="inactive"; reason="no_routed_warning"
            message=""; level=None
            if state=="active":
                messages={a["requested_message"] for a in targets}
                roles={a["label"]=="person" for a in targets}
                if len(roles)>1:
                    message="CAUTION — ROAD USER CONFLICT"
                elif len(messages)>1:
                    message="SLOW DOWN — CROSSING TRAFFIC"
                else:message=targets[0]["requested_message"]
                level=targets[0]["level"]
            # Compact command only; diagnostic track identities remain in
            # separate evidence. Source expiry is replay time, not a wall clock.
            command={"device_id":key,"sequence":self.seq,"state":state,"message":message,
                     "level":level,"issued_source_s":round(t,4),
                     "expires_source_s":round(t+self.ttl_ms/1000.,4) if state=="active" else round(t,4),
                     "ttl_ms":self.ttl_ms if state=="active" else 0}
            outputs[key]={"state":state,"reason":reason,"command":command,"targets":targets if state=="active" else []}
            signature=(state,reason,message,level,tuple(sorted((a["track_id"],a["peer_id"],a["episode_id"] or 0) for a in targets)))
            previous=self.last_signature.get(key)
            if state=="active":
                self.counts[key]["active_frames"]+=1
                if previous is None or previous[0]!="active":
                    self.counts[key]["activations"]+=1
                    if self.counts[key]["first_activation"] is None:self.counts[key]["first_activation"]=round(t,4)
            if signature!=previous:
                self.transition_count+=1
                changes.append({"transition_id":self.transition_count,"source_time":round(t,4),
                                "device_id":key,"previous_state":previous[0] if previous else None,
                                "state":state,"reason":reason,"command":dict(command),"targets":outputs[key]["targets"]})
                self.last_signature[key]=signature
        self.last_result={"configuration":self.config(),"outputs":outputs,"unrouted":unrouted,
                          "changes":changes,"transitions_total":self.transition_count,
                          "stats":{k:dict(v) for k,v in self.counts.items()},
                          "evidence_available":bool(evidence_available),"terminal":bool(terminal)}
        return self.last_result

    def step(self,tracks,alerts,t,frame_size):
        if self.finished:raise RuntimeError("Cannot route after replay ended.")
        if self.last_time is not None and t<=self.last_time:
            raise ValueError("Warning routing requires increasing source timestamps.")
        self.last_time=t
        w,h=frame_size
        if w<=0 or h<=0:raise ValueError("Invalid routing frame size.")
        current={tr.id:tr for tr in tracks if tr.visible and tr.hits>=3 and abs(t-tr.seen)<=1e-6}
        routed={"A":[],"B":[]}; unrouted=[]
        for c in alerts:
            if c.get("level") not in ("advisory","critical") or c.get("memory"):continue
            if len(c["ids"])!=2 or any(i not in current for i in c["ids"]):
                unrouted.append({"pair":c["ids"],"reason":"missing_current_peer"});continue
            a,b=[current[i] for i in c["ids"]]
            if a.label not in VEHICLES and b.label not in VEHICLES:continue
            for i,(tr,peer) in enumerate(((a,b),(b,a))):
                key,target,accepted=self._target(c,i,tr,peer,w,h)
                if accepted:routed[key].append(target)
                else:unrouted.append(target)
        return self._result(t,routed,unrouted,len(current)>=2)

    def finish(self,reason="replay_ended"):
        # Idempotent terminal state. Commands have zero validity and no message.
        if self.finished:return {**self.last_result,"changes":[]}
        self.finished=True
        return self._result(self.last_time if self.last_time is not None else 0.,
                            {"A":[],"B":[]},[],False,terminal=reason)


class CooperativeReplay:
    """Controlled split-view ablation, NOT independent physical cameras.

    Keep separate local histories and a third common-coordinate history.
    No unrestricted-frame detections, future frames or scene-specific labels.
    The same detector may be reused sequentially on the two masked inputs.
    """
    def __init__(self, axis="vertical", split=.5, engine_factory=ConflictEngine, router=None):
        if axis not in ("vertical","horizontal") or not .15<=split<=.85:
            raise ValueError("Invalid split configuration.")
        self.axis=axis; self.split=split
        self.router=router if router is not None else WarningRouter()
        self.trackers={k:Tracker() for k in ("A","B","fused")}
        self.engines={k:engine_factory() for k in self.trackers}
        self.totals={k:0 for k in self.trackers}
        self.first={k:None for k in self.trackers}
        self.cross_total=0; self.cross_first=None
        self.cross_episode_ids=set()

    def _tag(self,detections,source,cut):
        lo,hi=(0,2) if self.axis=="vertical" else (1,3)
        out=[]
        for d in detections:
            # Reject cut-edge fragments and boxes extending into masked pixels.
            # This conservative rule prevents a split object becoming two peers.
            if source=="A" and d.box[hi]>=cut-2: continue
            if source=="B" and d.box[lo]<=cut+2: continue
            out.append(Detection(d.label,d.confidence,d.box.copy(),source))
        return out

    def step(self,frame,t,frame_no,detect):
        a,b,cut=restricted_views(frame,self.axis,self.split)
        da=self._tag(detect(a,"A"),"A",cut)
        db=self._tag(detect(b,"B"),"B",cut)
        h,w=frame.shape[:2]; results={}
        for key,detections in (("A",da),("B",db),("fused",da+db)):
            tracks=self.trackers[key].update(detections,t)
            candidates,alerts,events=self.engines[key].step(tracks,t,(w,h),frame_no)
            sources={tr.id:tr.source for tr in tracks}
            for c in candidates+events:
                c["sources"]=[sources.get(i,"") for i in c["ids"]]
                c["cross_view"]=key=="fused" and not c["memory"] and set(c["sources"])=={"A","B"}
            self.totals[key]+=len(events)
            if events and self.first[key] is None: self.first[key]=events[0]["time"]
            results[key]={"tracks":tracks,"candidates":candidates,"alerts":alerts,
                          "events":events,"detections":len(detections)}
        fused=results["fused"]
        for e in fused["events"]:
            if e["cross_view"]:
                self.cross_total+=1
                self.cross_episode_ids.add(e["episode_id"])
                if self.cross_first is None:self.cross_first=e["time"]
        summary={"axis":self.axis,"split":self.split,"cut_px":cut,
                 "cross_view_events":self.cross_total,"cross_view_episodes":len(self.cross_episode_ids),
                 "first_cross_view_warning":self.cross_first,
                 "views":{}}
        for key,r in results.items():
            summary["views"][key]={"detections":r["detections"],
                "visible_tracks":sum(tr.visible for tr in r["tracks"]),
                "active_alerts":len(r["alerts"]),"events_total":self.totals[key],
                "first_warning":self.first[key]}
        roadside=self.router.step(fused["tracks"],fused["alerts"],t,(w,h))
        # Compatibility for earlier unit tests/consumers. These are now
        # approach-based, not camera-source-based, and only active commands.
        summary["outputs"]={k:{"message":v["command"]["message"],"level":v["command"]["level"],"pair":v["targets"][0]["pair"]}
                            if v["state"]=="active" else None for k,v in roadside["outputs"].items()}
        summary["roadside"]=roadside
        return results,summary,{"A":a,"B":b}
