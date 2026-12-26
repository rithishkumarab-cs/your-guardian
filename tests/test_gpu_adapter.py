import sys
import unittest
from pathlib import Path
from unittest.mock import patch,Mock
import tempfile, threading
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from gpu_adapter import choose_device
from vision import Detector, ROAD_CLASSES

class GPUModeTests(unittest.TestCase):
    def test_auto_prefers_nvidia_dxgi_index(self):
        adapters=[{"id":0,"name":"AMD Radeon","vendor":0x1002,"vram_mb":512,"software":False},
                  {"id":1,"name":"NVIDIA GeForce RTX 3050","vendor":0x10de,"vram_mb":6144,"software":False}]
        with patch("gpu_adapter.list_adapters",return_value=adapters):
            self.assertEqual(choose_device("auto"),(1,"NVIDIA GeForce RTX 3050"))
            self.assertEqual(choose_device("0"),(0,"AMD Radeon"))
    def test_enumeration_fallback(self):
        with patch("gpu_adapter.list_adapters",side_effect=OSError):
            self.assertEqual(choose_device("auto")[0],0)
            self.assertEqual(choose_device(1)[0],1)
    def test_sweep_visits_six_tiles_in_three_frames(self):
        d=Detector.__new__(Detector)
        d.side=640;d.detail="sweep";d.score=.28;d.scan_index=0
        d.backend="mock";d.backend_note="";d.gpu_device_id=None;d.gpu_name=None
        d._detect_image=lambda im,score:[]
        f=np.zeros((2160,3840,3),np.uint8)
        for index in (2,4,0):
            d.detect(f)
            self.assertEqual(d.last_stats["tiles_processed"],2)
            self.assertEqual(d.last_stats["tiles_total"],6)
            self.assertEqual(d.scan_index,index)
        d.detail="full";d.detect(f)
        self.assertEqual(d.last_stats["tiles_processed"],6)

class PerformancePipelineTests(unittest.TestCase):
    @staticmethod
    def detector(pipeline,side=640):
        d=Detector.__new__(Detector)
        d.side=side;d.pipeline=pipeline;d.score=.28;d.detail="off";d.scan_index=0
        d.backend="mock";d.backend_note="";d.gpu_device_id=None;d.gpu_name=None
        d._padded=np.empty((side,side,3),np.uint8);d._blob=np.empty((1,3,side,side),np.float32)
        grids=[];strides=[]
        for stride in (8,16,32):
            y,x=np.meshgrid(np.arange(side//stride),np.arange(side//stride),indexing="ij")
            grids.append(np.stack([x,y],axis=-1).reshape(-1,2))
            strides.append(np.full((len(grids[-1]),1),stride))
        d.grid=np.concatenate(grids).astype(np.float32);d.strides=np.concatenate(strides).astype(np.float32)
        d._road_ids=np.array(tuple(ROAD_CLASSES));d._tile_cache=None;d._timings={}
        return d
    @staticmethod
    def signature(detections):
        return [(d.label,d.confidence,d.box.tolist()) for d in detections]
    def test_exact_fp32_input_even_odd_resizing_and_buffer_reuse(self):
        rng=np.random.default_rng(410)
        for side in (416,640):
            legacy=self.detector("legacy",side);new=self.detector("optimized",side)
            buffer_id=id(new._blob)
            for h,w in [(720,1280),(897,401),(31,57),(640,640),(641,642),(91,33)]:
                image=rng.integers(0,256,(h,w,3),dtype=np.uint8)
                image=image[:,::2] if w==57 else image
                a,ar=legacy._prepare(image);b,br=new._prepare(image)
                self.assertEqual(ar,br);self.assertEqual(id(b),buffer_id)
                self.assertEqual(b.dtype,np.float32);self.assertTrue(b.flags.c_contiguous)
                np.testing.assert_array_equal(a,b)
    def test_exact_decode_including_thresholds_and_nms(self):
        legacy=self.detector("legacy");new=self.detector("optimized")
        rng=np.random.default_rng(11)
        pred=rng.uniform(0,.02,(len(legacy.grid),85)).astype(np.float32)
        pred[:,:4]=rng.normal(0,1,(len(pred),4)).astype(np.float32)
        for i in rng.choice(len(pred),100,replace=False):
            c=int(rng.choice([*ROAD_CLASSES,4,9,79]))
            pred[i,4]=rng.choice([.28,.32,.5,1.])
            pred[i,5+c]=rng.choice([.28,.5,.9,1.])
        original=pred.copy()
        for score in (.20,.24,.28):
            a=legacy._decode(pred,score,479,861,640/861)
            b=new._decode(pred,score,479,861,640/861)
            self.assertTrue(a)
            self.assertEqual(self.signature(a),self.signature(b))
        np.testing.assert_array_equal(pred,original)
    def test_empty_output_equivalence(self):
        legacy=self.detector("legacy");new=self.detector("optimized")
        pred=np.zeros((len(legacy.grid),85),np.float32)
        self.assertEqual(legacy._decode(pred,.28,640,640,1.),new._decode(pred,.28,640,640,1.))
    def test_full_rotating_and_sweep_schedule_equivalence(self):
        for mode in ("full","rotating","sweep","auto","off"):
            a=self.detector("legacy");b=self.detector("optimized")
            a.detail=b.detail=mode
            for d in (a,b):
                d.visits=[]
                def infer(image,score,det=d):
                    det.visits.append((image.shape, image[0,0].tolist(),score));return []
                d._detect_image=infer
            # Encode row/column origin so exact crop order is observable.
            f=np.zeros((2160,3840,3),np.uint8)
            f[:,:,0]=np.arange(3840,dtype=np.uint16)//32
            f[:,:,1]=(np.arange(2160,dtype=np.uint16)//16)[:,None]
            for _ in range(3):
                a.detect(f);b.detect(f)
                self.assertEqual(a.visits,b.visits)
                self.assertEqual(a.scan_index,b.scan_index)
                self.assertEqual(a.last_stats["tiles_processed"],b.last_stats["tiles_processed"])
            self.assertEqual(a._tile_layout(1000,700),b._tile_layout(1000,700))
            b.reset_stream();self.assertEqual(b.scan_index,0);self.assertIsNone(b._tile_cache)
    def test_optimized_forward_uses_same_input_and_one_call_per_pass(self):
        a=self.detector("legacy");b=self.detector("optimized")
        raw=np.zeros((len(a.grid),85),np.float32)
        seen=[]
        for d in (a,b):
            def forward(blob):
                seen.append(blob.copy());return raw
            d._forward=forward
            self.assertEqual(d.detect(np.full((63,157,3),201,np.uint8)),[])
            self.assertEqual(d.last_stats["stage_ms"]["inference_calls"],1)
        np.testing.assert_array_equal(seen[0],seen[1])

    def test_server_reuses_only_valid_single_detector(self):
        from app import LocalServer
        with tempfile.TemporaryDirectory() as tmp:
            model=Path(tmp)/"test.onnx";model.write_bytes(b"mock")
            server=LocalServer.__new__(LocalServer)
            server.sessions={};server.sessions_lock=threading.Lock()
            server.model=model;server.target_fps=12.;server.backend="directml";server.detail="auto"
            server.gpu_device="auto";server.pipeline="optimized"
            server._detector_cache=None;server._model_stamp=None
            made=[]
            class Session:
                def __init__(self,*args,detector=None,**kwargs):
                    self.id=str(len(made));self.closed=False
                    self.detector=detector if detector is not None else Mock(ort=object(),net=None,_inference_failed=False)
                    made.append(self)
                def close(self):self.closed=True
            with patch("app.AnalysisSession",Session):
                first=server.start_session("a","A");second=server.start_session("b","B")
                self.assertTrue(first.closed);self.assertIs(first.detector,second.detector)
                self.assertEqual(len(server.sessions),1)
                second.detector._inference_failed=True
                third=server.start_session("c","C")
                self.assertIsNot(third.detector,second.detector)
                model.write_bytes(b"new mock bytes")
                fourth=server.start_session("d","D")
                self.assertIsNot(fourth.detector,third.detector)
                server.pipeline="legacy"
                fifth=server.start_session("e","E")
                self.assertIsNot(fifth.detector,fourth.detector)

    def test_directml_session_configuration_and_sequential_fp32_inputs(self):
        from types import SimpleNamespace
        raw=np.zeros((8400,85),np.float32)
        seen=[]
        provider=Mock()
        provider.get_providers.return_value=["DmlExecutionProvider","CPUExecutionProvider"]
        provider.get_inputs.return_value=[SimpleNamespace(name="input")]
        def run(_,feeds):
            blob=feeds["input"]
            self.assertEqual(blob.shape,(1,3,640,640))
            self.assertEqual(blob.dtype,np.float32);self.assertTrue(blob.flags.c_contiguous)
            seen.append(blob.copy())
            return [raw]
        provider.run.side_effect=run
        opts=SimpleNamespace()
        runtime=SimpleNamespace(SessionOptions=lambda:opts,
            ExecutionMode=SimpleNamespace(ORT_SEQUENTIAL="sequential"),
            GraphOptimizationLevel=SimpleNamespace(ORT_ENABLE_ALL="all"),
            get_available_providers=lambda:["DmlExecutionProvider","CPUExecutionProvider"],
            InferenceSession=Mock(return_value=provider))
        with tempfile.TemporaryDirectory() as tmp:
            model=Path(tmp)/"yolox_s.onnx";model.write_bytes(b"mock")
            with patch.dict(sys.modules,{"onnxruntime":runtime}),patch("vision.choose_device",return_value=(1,"NVIDIA GeForce RTX 3050")):
                d=Detector(model,backend="directml",detail="off",pipeline="optimized")
                d.detect(np.full((63,157,3),42,np.uint8))
                d.detect(np.full((63,157,3),43,np.uint8))
                self.assertEqual(runtime.InferenceSession.call_count,1)
                self.assertFalse(opts.enable_mem_pattern)
                self.assertEqual(opts.execution_mode,"sequential")
                self.assertEqual(opts.graph_optimization_level,"all")
                self.assertEqual(provider.run.call_count,2)
                self.assertIn(("DmlExecutionProvider",{"device_id":"1"}),runtime.InferenceSession.call_args.kwargs["providers"])
                self.assertEqual(float(seen[0][0,0,0,0]),42.)
                self.assertEqual(float(seen[1][0,0,0,0]),43.)

if __name__=="__main__":unittest.main()

