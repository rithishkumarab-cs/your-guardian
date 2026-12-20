import sys
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from gpu_adapter import choose_device
from vision import Detector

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

if __name__=="__main__":unittest.main()
