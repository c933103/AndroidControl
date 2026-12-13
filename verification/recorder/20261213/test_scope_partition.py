import unittest
from scope_partition import split
class ScopeTests(unittest.TestCase):
    def test_partition(self):
        tids=[0,1,11,12,2,21,99,101]
        switches=[(i*10,0,tid,0) for i,tid in enumerate(tids)]
        got=split(switches,[(5,64,2,11)],{11:{1},12:{1},21:{2},99:{1,2}},1,2)
        self.assertEqual(got,{"idle":5,"other_app_thread":20,"sending_thread":10,"receiver":10,"other_swcodec_thread":10,"outside_or_unattributed":4})
    def test_multi_cpu_rejected(self):
        with self.assertRaisesRegex(ValueError,"single-core"):
            split([(0,1,4,0),(100,0,5,0)],[(0,20,4,5)],{},5,4)
    def test_overlap_rejected(self):
        with self.assertRaisesRegex(ValueError,"overlap"):
            split([(0,0,4,0),(100,0,5,0)],[(0,20,4,5),(15,30,4,5)],{},5,4)
    def test_coverage_rejected(self):
        with self.assertRaisesRegex(ValueError,"uncovered"):
            split([(0,0,4,0),(100,0,5,0)],[(0,101,4,5)],{},5,4)
