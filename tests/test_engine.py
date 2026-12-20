import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import numpy as np
from guardian_engine import Detection,Tracker,ConflictEngine,response_window

def det(label,x,y,w=20,h=30):
    return Detection(label,.95,np.array([x-w/2,y-h,x+w/2,y],dtype=float))
def simulate(a,b,steps=9):
    tracker=Tracker(); engine=ConflictEngine(); events=[]; all_candidates=[]
    for i in range(steps):
        t=i*.1
        d=[det("person",*a(t)),det("motorbike",*b(t))]
        tr=tracker.update(d,t); candidates,alerts,new=engine.step(tr,t,(400,300),i)
        events.extend(new); all_candidates.extend(candidates)
    return events,all_candidates,tracker

class Tests(unittest.TestCase):
    def test_crossing(self):
        events,_,tr=simulate(lambda t:(150,80+40*t),lambda t:(60+45*t,160))
        self.assertGreaterEqual(len(events),1); self.assertLess(events[0]["time"],2.0)
        self.assertEqual(set(events[0]["labels"]),{"person","motorbike"})
    def test_two_stage_episode(self):
        events,_,_=simulate(lambda t:(150,80+40*t),lambda t:(60+45*t,160),21)
        stages=[e["level"] for e in events]
        self.assertEqual(stages,["advisory","critical"])
        self.assertEqual(events[0]["episode_id"],events[1]["episode_id"])
        self.assertLess(events[0]["time"],events[1]["time"])
        self.assertEqual(events[1]["first_warning_time"],events[0]["time"])
    def test_latency_budget(self):
        b=response_window(.21,304)
        self.assertAlmostEqual(b["estimated_after_processing_s"],-.094)
        self.assertEqual(b["timing_status"],"insufficient_reaction_window")
        self.assertEqual(b["metric_stopping_feasibility"],"unknown_without_calibration")
    def test_memory_cannot_start_warning(self):
        tracker=Tracker(); engine=ConflictEngine()
        for t in (0,.1,.2):
            tr=tracker.update([det("person",150,80+40*t),det("motorbike",60+45*t,160)],t)
        tr=tracker.update([det("person",150,92)],.3)
        _,_,events=engine.step(tr,.3,(400,300),3)
        self.assertEqual(events,[])
    def test_parallel_no_conflict(self):
        events,_,_=simulate(lambda t:(50+25*t,100),lambda t:(50+25*t,160))
        self.assertEqual(events,[])
    def test_same_point_different_time(self):
        events,_,_=simulate(lambda t:(150,130+30*t),lambda t:(60+30*t,160))
        self.assertEqual(events,[])
    def test_stationary(self):
        events,_,_=simulate(lambda t:(65,70),lambda t:(110,70))
        self.assertEqual(events,[])
    def test_memory_and_expiry(self):
        tracker=Tracker()
        self.assertEqual(tracker.update([det("person",50,80)],0)[0].id,1)
        tracker.update([det("person",52,80)],.1)
        track=tracker.update([],.2)[0];self.assertFalse(track.visible)
        self.assertEqual(tracker.update([det("person",55,80)],.3)[0].id,1)
        self.assertEqual(tracker.update([],.99),[])
    def test_no_future_frames(self):
        # At one observation there can be no forecast.
        tracker=Tracker();engine=ConflictEngine()
        tracks=tracker.update([det("person",50,50),det("motorbike",60,70)],0)
        self.assertEqual(engine.step(tracks,0,(200,200),0),([],[],[]))
    def test_separate_identity(self):
        tracker=Tracker();t0=tracker.update([det("car",50,100),det("car",200,100)],0)
        self.assertEqual(len({t.id for t in t0}),2)
        t1=tracker.update([det("car",202,100),det("car",52,100)],.1)
        self.assertEqual(t1[0].id,t0[0].id);self.assertLess(t1[0].pos[0],100)
if __name__=="__main__":unittest.main(verbosity=2)
