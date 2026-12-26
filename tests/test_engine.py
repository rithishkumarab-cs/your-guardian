import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import numpy as np
from guardian_engine import Detection,Tracker,ConflictEngine,response_window,CooperativeReplay,restricted_views,ComparisonEngine,EnhancedConflictEngine,WarningRouter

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
class CooperativeTests(unittest.TestCase):
    def test_masks_are_disjoint(self):
        frame=np.arange(100*200*3,dtype=np.int32).reshape(100,200,3)
        a,b,cut=restricted_views(frame,"vertical",.4)
        self.assertEqual(cut,80)
        np.testing.assert_array_equal(a[:,:cut],frame[:,:cut])
        np.testing.assert_array_equal(b[:,cut:],frame[:,cut:])
        self.assertTrue(np.all(a[:,cut:]==114))
        self.assertTrue(np.all(b[:,:cut]==114))
        a,b,cut=restricted_views(frame,"horizontal",.6)
        self.assertEqual(cut,60)
        np.testing.assert_array_equal(a[:cut],frame[:cut])
        np.testing.assert_array_equal(b[cut:],frame[cut:])
        self.assertTrue(np.all(a[cut:]==114))
        self.assertTrue(np.all(b[:cut]==114))

    def replay(self, opposite=True, missing=False):
        # Synthetic positions validate the fusion logic, not real CNN accuracy.
        # Distinct colored pixels stand in for observed objects; the mock
        # detector can infer their presence ONLY from its restricted image.
        engine=CooperativeReplay("vertical",.5)
        log=[]
        for i in range(9):
            t=i*.1
            frame=np.zeros((300,400,3),np.uint8)
            x1,y1=round(110+40*t),160
            x2,y2=round(290-40*t),160 if opposite else 220
            frame[y1-30:y1,x1-10:x1+10,0]=200
            if not missing: frame[y2-30:y2,x2-10:x2+10,1]=250
            calls=[]
            def fake(image,source):
                calls.append(source)
                found=[]
                for channel,value,label in [(0,200,"person"),(1,250,"motorbike")]:
                    yy,xx=np.where(image[:,:,channel]==value)
                    if len(xx):found.append(Detection(label,.95,np.array([xx.min(),yy.min(),xx.max()+1,yy.max()+1],dtype=float)))
                return found
            results,summary,_=engine.step(frame,t,i,fake)
            self.assertEqual(calls,["A","B"])
            log.append((results,summary))
        return log
    def test_cross_view_only_warning(self):
        log=self.replay()
        results,s=log[-1]
        self.assertEqual(s["views"]["A"]["events_total"],0)
        self.assertEqual(s["views"]["B"]["events_total"],0)
        self.assertGreater(s["cross_view_events"],0)
        self.assertEqual(s["cross_view_episodes"],1)
        self.assertGreater(s["views"]["fused"]["events_total"],0)
        self.assertIsNotNone(s["first_cross_view_warning"])
        self.assertEqual(set(results["fused"]["alerts"][0]["sources"]),{"A","B"})
        self.assertIn("WAIT",s["outputs"]["A"]["message"])
        self.assertIn("SLOW DOWN",s["outputs"]["B"]["message"])
    def test_cross_view_nonconflict(self):
        _,s=self.replay(opposite=False)[-1]
        self.assertEqual(s["views"]["fused"]["events_total"],0)
        self.assertEqual(s["outputs"],{"A":None,"B":None})
    def test_missing_view_does_not_invent_peer(self):
        _,s=self.replay(missing=True)[-1]
        self.assertEqual(s["views"]["B"]["detections"],0)
        self.assertEqual(s["cross_view_events"],0)
        self.assertEqual(s["outputs"],{"A":None,"B":None})
    def test_mask_boundary_fragment_rejected(self):
        engine=CooperativeReplay("vertical",.5)
        frame=np.zeros((300,400,3),np.uint8)
        results,_,_=engine.step(frame,0,0,lambda im,key:[det("car",200,120)])
        self.assertEqual(results["fused"]["detections"],0)
class EnhancedTests(unittest.TestCase):
    def run_paths(self,a,b,steps=55,confidence=.95,drop=None):
        tracker=Tracker(); engine=ComparisonEngine(); log=[]; events=[]
        for i in range(steps):
            t=i*.1
            da,db=det("person",*a(t)),det("motorbike",*b(t))
            da.confidence=db.confidence=confidence
            observations=[da,db] if drop is None or not drop(i) else [da]
            tracks=tracker.update(observations,t)
            c,w,e=engine.step(tracks,t,(400,300),i)
            log.append((c,w)); events.extend(e)
        return engine,log,events

    def test_long_conflict_earlier_same_pair(self):
        engine,_,events=self.run_paths(lambda t:(200,50+20*t),lambda t:(60+20*t,190))
        pair=engine.comparison["pairs"]["1-2"]
        self.assertEqual(pair["status"],"earlier")
        self.assertGreater(pair["source_time_gain_s"],1.)
        self.assertGreater(pair["enhanced"]["ttc"],4.)
        self.assertEqual(events[0]["forecast_model"],"multi-window agreement")
        self.assertEqual(events[0]["forecast_hypotheses"],4)
        self.assertIsNotNone(events[0]["arrival_windows_s"])
        self.assertEqual(events[0]["episode_id"],events[-1]["episode_id"])

    def test_different_arrival_time_no_warning(self):
        engine,_,events=self.run_paths(lambda t:(200,130+20*t),lambda t:(60+20*t,190),65)
        self.assertEqual(events,[])
        self.assertEqual(engine.comparison["warning_events"]["original"],0)

    def test_parallel_and_stationary_no_extended_warning(self):
        for a,b in ((lambda t:(40+20*t,110),lambda t:(40+20*t,160)),
                    (lambda t:(120,120),lambda t:(160,160))):
            _,_,events=self.run_paths(a,b)
            self.assertEqual(events,[])

    def test_uncertain_motion_does_not_start_long_warning(self):
        # Low confidence may still qualify for a baseline short advisory,
        # but not the extended forecast. Stop well before its original horizon.
        engine,_,events=self.run_paths(lambda t:(200,50+20*t),lambda t:(60+20*t,190),steps=20,confidence=.50)
        self.assertEqual(events,[])
        self.assertEqual(engine.comparison["pairs"],{})

    def test_turn_withdraws_extended_warning(self):
        engine,log,events=self.run_paths(lambda t:(200,50+20*t),
            lambda t:(60+20*t,190) if t<1.6 else (92,190+40*(t-1.6)),steps=35)
        self.assertTrue(events)
        self.assertGreater(events[0]["ttc"],4.)
        self.assertEqual(log[-1][1],[])

    def test_no_future_and_missing_peer(self):
        engine,_,events=self.run_paths(lambda t:(200,50+20*t),lambda t:(60+20*t,190),steps=2)
        self.assertEqual(events,[])
        engine,_,events=self.run_paths(lambda t:(200,50+20*t),lambda t:(60+20*t,190),steps=35,drop=lambda i:i>=7)
        self.assertEqual(events,[])

    def test_original_imminent_warning_preserved(self):
        engine,_,events=self.run_paths(lambda t:(150,80+40*t),lambda t:(60+45*t,160),steps=21)
        pair=engine.comparison["pairs"]["1-2"]
        self.assertEqual(pair["status"],"same")
        self.assertTrue(events)
        self.assertEqual(events[0]["time"],pair["original"]["time"])

    def test_cooperative_earlier_advisory(self):
        # Controlled masked-input fixture, not real camera accuracy.
        engine=CooperativeReplay("vertical",.5,engine_factory=ComparisonEngine)
        for i in range(46):
            t=i*.1; frame=np.zeros((300,400,3),np.uint8)
            x1,x2=round(60+20*t),round(340-20*t)
            frame[130:160,x1-10:x1+10,0]=200
            frame[130:160,x2-10:x2+10,1]=250
            def fake(image,source):
                found=[]
                for ch,value,label in [(0,200,"person"),(1,250,"motorbike")]:
                    yy,xx=np.where(image[:,:,ch]==value)
                    if len(xx):
                        found.append(Detection(label,.95,np.array([xx.min(),yy.min(),xx.max()+1,yy.max()+1],dtype=float)))
                return found
            _,summary,_=engine.step(frame,t,i,fake)
        self.assertEqual(summary["views"]["A"]["events_total"],0)
        self.assertEqual(summary["views"]["B"]["events_total"],0)
        self.assertEqual(summary["cross_view_events"],1)
        pair=engine.engines["fused"].comparison["pairs"]["1-2"]
        self.assertGreater(pair["source_time_gain_s"],1.)

    def test_delay_and_uncertainty_budget(self):
        b=response_window(4.2,200,delivery_ms=150,backlog_ms=600,earliest_s=3.8)
        self.assertAlmostEqual(b["estimated_after_processing_s"],4.0)
        self.assertAlmostEqual(b["estimated_available_s"],3.05)
        self.assertAlmostEqual(b["compute_delay_s"],.6)
        self.assertEqual(b["timing_status"],"time_for_reaction_only")
        late=response_window(.2,300,delivery_ms=150,backlog_ms=500)
        self.assertLess(late["estimated_available_s"],0.)
        self.assertEqual(late["timing_status"],"insufficient_reaction_window")

class RoutingTests(unittest.TestCase):
    def crossing(self,router=None,steps=9,labels=("person","motorbike"),reverse_sources=False):
        tracker=Tracker();engine=ComparisonEngine();router=router or WarningRouter();log=[]
        for i in range(steps):
            t=i*.1
            a,b=det(labels[0],110+40*t,160),det(labels[1],290-40*t,160)
            a.source,b.source=("B","A") if reverse_sources else ("A","B")
            tracks=tracker.update([a,b],t)
            _,alerts,_=engine.step(tracks,t,(400,300),i)
            result=router.step(tracks,alerts,t,(400,300))
            log.append((result,tracks,alerts,t))
        return router,log

    def test_role_specific_messages_and_origin_independence(self):
        _,log=self.crossing(reverse_sources=True)
        r=log[-1][0];a,b=r["outputs"]["A"],r["outputs"]["B"]
        self.assertEqual(a["command"]["message"],"WAIT — APPROACHING VEHICLE")
        self.assertEqual(b["command"]["message"],"SLOW DOWN — PEDESTRIAN AHEAD")
        self.assertEqual(a["targets"][0]["source"],"B")
        self.assertEqual(b["targets"][0]["source"],"A")
        self.assertEqual(a["targets"][0]["heading"],"right")
        self.assertEqual(b["targets"][0]["heading"],"left")

    def test_two_vehicles_warn_both_approaches(self):
        _,log=self.crossing(labels=("car","motorbike"))
        r=log[-1][0]
        self.assertTrue(all(o["command"]["message"]=="SLOW DOWN — CROSSING TRAFFIC" for o in r["outputs"].values()))

    def test_heading_and_audience_mapping(self):
        _,log=self.crossing(WarningRouter(heading_a="left",audience_b="pedestrian"))
        r=log[-1][0]
        self.assertTrue(all(o["state"]=="inactive" for o in r["outputs"].values()))
        self.assertEqual({a["reason"] for a in r["unrouted"]},{"heading_mismatch","audience_mismatch"})
        _,log=self.crossing(WarningRouter(heading_a="right",heading_b="left",audience_a="pedestrian",audience_b="vehicle"))
        self.assertTrue(all(o["state"]=="active" for o in log[-1][0]["outputs"].values()))

    def test_disabled_device_does_not_suppress_other(self):
        _,log=self.crossing(WarningRouter(enabled_a=False))
        r=log[-1][0]
        self.assertEqual(r["outputs"]["A"]["state"],"unavailable")
        self.assertEqual(r["outputs"]["A"]["command"]["message"],"")
        self.assertEqual(r["outputs"]["B"]["state"],"active")
        self.assertEqual(r["unrouted"][0]["reason"],"device_disabled")

    def test_one_region_mixed_audience_uses_generic_message(self):
        _,log=self.crossing(WarningRouter(split=.85))
        r=log[-1][0]
        self.assertEqual(r["outputs"]["A"]["command"]["message"],"CAUTION — ROAD USER CONFLICT")
        self.assertEqual(len(r["outputs"]["A"]["targets"]),2)
        self.assertEqual(r["outputs"]["B"]["state"],"inactive")

    def test_clear_when_prediction_or_observation_disappears(self):
        router,log=self.crossing()
        r,tracks,alerts,t=log[-1];self.assertTrue(alerts)
        # No new observation or alert is fabricated during a dropout.
        cur=router.step(tracks,alerts,t+.1,(400,300))
        self.assertTrue(all(o["state"]=="unavailable" for o in cur["outputs"].values()))
        self.assertTrue(all(o["command"]["message"]=="" for o in cur["outputs"].values()))
        self.assertEqual(cur["unrouted"][0]["reason"],"missing_current_peer")
        for tr in tracks:tr.seen=t+.2
        cur=router.step(tracks,[],t+.2,(400,300))
        self.assertTrue(all(o["state"]=="inactive" for o in cur["outputs"].values()))

    def test_watch_and_memory_never_activate(self):
        _,log=self.crossing()
        r,tracks,alerts,t=log[-1];self.assertTrue(alerts)
        for bad in ({**alerts[0],"level":"watch"},{**alerts[0],"memory":True}):
            result=WarningRouter().step(tracks,[bad],t,(400,300))
            self.assertTrue(all(o["state"]!="active" for o in result["outputs"].values()))

    def test_expiry_sequence_and_terminal(self):
        router,log=self.crossing()
        for r,_,_,t in log:
            for o in r["outputs"].values():
                cmd=o["command"]
                if o["state"]=="active":
                    self.assertAlmostEqual(cmd["expires_source_s"]-cmd["issued_source_s"],1.)
                    self.assertEqual(cmd["ttl_ms"],1000)
                else:self.assertEqual(cmd["ttl_ms"],0)
        a=router.finish();b=router.finish()
        self.assertTrue(a["terminal"])
        self.assertTrue(all(o["state"]=="unavailable" and o["command"]["ttl_ms"]==0 for o in a["outputs"].values()))
        self.assertEqual(b["changes"],[])
        self.assertEqual(a["transitions_total"],b["transitions_total"])
        with self.assertRaises(RuntimeError):router.step([],[],2.,(400,300))

    def test_no_alert_no_command_and_mapping_validation(self):
        r=WarningRouter().step([],[],0.,(400,300))
        self.assertFalse(r["evidence_available"])
        self.assertTrue(all(o["state"]=="unavailable" for o in r["outputs"].values()))
        for args in ({"split":.01},{"heading_a":"invalid"},{"audience_b":"invalid"}):
            with self.assertRaises(ValueError):WarningRouter(**args)

class RunEvidenceTests(unittest.TestCase):
    def setUp(self):
        from app import RunEvidence
        self.evidence=RunEvidence()
        self.stages={"decode_ms":4.,"detector_ms":80.,"encode_ms":9.,"other_analysis_ms":7.}
    def route(self,a=0,b=0,unrouted=0):
        return {"stats":{"A":{"activations":a},"B":{"activations":b}},"unrouted":[{}]*unrouted}
    def event(self,t,episode=1,level="advisory",cross=True):
        return {"episode_id":episode,"frame":int(t*10),"time":t,"level":level,"ttc":.8,
                "predicted_conflict_time":t+.8,"ids":[1,2],"labels":["person","car"],"cross_view":cross,
                "sources":["A","B"] if cross else ["A","A"],"point":[100.,200.],"timing_budget":{"estimated_available_s":.2}}
    def record(self,frame,t,events,side):
        self.evidence.record(frame,t,3,events,side,.1,self.stages,2)
    def test_zero_observations_not_complete(self):
        s=self.evidence.summary(self.route(),"cooperative","no_frames")
        self.assertEqual(s["status"],"no_frames");self.assertEqual(s["frames_analyzed"],0)
        self.assertIsNone(s["first_warning"]);self.assertIsNone(s["performance"]["processing_fps"])
        self.assertEqual(s["displays_activated"],[]);self.assertFalse(s["limitations"]["crash_prevention_established"])
    def test_escalation_is_one_episode_two_events(self):
        self.record(0,0.,[],self.route())
        self.record(2,.2,[self.event(.2)],self.route(1,1))
        self.record(4,.4,[self.event(.4,level="critical")],self.route(1,1))
        s=self.evidence.summary(self.route(1,1),"cooperative","completed")
        self.assertEqual((s["frames_analyzed"],s["warning_events"],s["conflict_episodes"]),(3,2,1))
        self.assertEqual((s["advisory_events"],s["critical_events"],s["cross_view_episodes"],s["cross_view_events"]),(1,1,1,2))
        self.assertEqual(s["first_warning"]["time"],.2);self.assertEqual(s["first_warning"]["ttc"],.8)
        self.assertEqual(s["displays_activated"],["A","B"])
        self.assertEqual(s["last_sampled_frame"],4);self.assertEqual(s["last_source_time"],.4)
        self.assertEqual(s["inference_calls"],6);self.assertEqual(s["detections_total"],9)
        self.assertAlmostEqual(s["performance"]["processing_fps"],10.)
        self.assertAlmostEqual(s["performance"]["mean_frame_latency_ms"],100.)
    def test_partial_source_and_disabled_device(self):
        self.record(2,.2,[self.event(.2)],self.route(0,1,1))
        s=self.evidence.summary(self.route(0,1),"cooperative","source_ended_early")
        self.assertEqual(s["status"],"source_ended_early")
        self.assertEqual(s["displays_activated"],["B"]);self.assertEqual(s["unrouted_entries"],1)
        self.assertFalse(s["limitations"]["physical_warning_delivered"])
    def test_no_alert_control_and_single_mode(self):
        self.record(0,0.,[],self.route())
        s=self.evidence.summary(self.route(),"single","completed")
        self.assertEqual((s["conflict_episodes"],s["warning_events"]),(0,0))
        self.assertIsNone(s["first_warning"]);self.assertIsNone(s["cross_view_events"])
        self.assertFalse(s["limitations"]["virtual_views_from_one_recording"])
    def test_multiple_episodes_and_router_reactivations(self):
        self.record(1,.1,[self.event(.1,episode=1,cross=False)],self.route(1,0))
        self.record(2,.2,[self.event(.2,episode=2,cross=True)],self.route(3,1))
        s=self.evidence.summary(self.route(3,1),"cooperative","completed")
        self.assertEqual(s["conflict_episodes"],2);self.assertEqual(s["cross_view_episodes"],1)
        self.assertEqual(s["roadside_activation_counts"],{"A":3,"B":1})
        self.assertEqual(s["displays_activated"],["A","B"])
    def test_new_run_has_no_previous_results(self):
        self.record(2,.2,[self.event(.2)],self.route(1,1))
        from app import RunEvidence
        s=RunEvidence().summary(self.route(),"cooperative")
        self.assertEqual(s["warning_events"],0);self.assertIsNone(s["first_warning"])

if __name__=="__main__":unittest.main(verbosity=2)

