import importlib.util, json, pathlib, unittest, copy
P=pathlib.Path(__file__).resolve()
spec=importlib.util.spec_from_file_location('phase',P.parents[3]/'tests/recorder-allocation-phases.py')
phase=importlib.util.module_from_spec(spec);spec.loader.exec_module(phase)
def base():
    obs={"queuedInputs":0,"initializationCalls":[
        {"name":"create","startElapsedNs":1000000000,"endElapsedNs":9000000000,"returned":True},
        {"name":"configure","returned":False},{"name":"start","returned":False}],
        "initializationScheduler":{"status":"observed"},"codec":"c2.android.aac.decoder/1 decoder"}
    return {"pid":11,"runNonce":"abc","sdk":35,"mode":"integration","cases":[],"decoderFailure":obs}, {"pid":11,"nonce":"abc","cleanup":"stopped-and-absent"}
LOG="""1.001 11 21 D CCodec : allocate(c2.android.aac.decoder)
1.501 11 21 I CCodec : Created component [c2.android.aac.decoder]
2.001 11 21 D CCodecConfig: read media type: audio/mp4a-latm
4.301 11 83 W CCodec : [c2.android.aac.decoder] previous call to allocate exceeded timeout
8.002 11 21 I CCodecConfig: query failed after returning 21 values (BAD_INDEX)
8.501 11 21 E MediaCodec: configure() is valid only at Initialized state; currently at Released state"""
class Test(unittest.TestCase):
    def analyze(self,log=LOG):
        a,b=base();return phase.make_report(a,b,log,{"status":"default"})["windows"][0]
    def test_observed(self):
        r=self.analyze();self.assertEqual(r["status"],"observed"); self.assertEqual(r["allocateToCreatedMs"],500);self.assertEqual(r["mediaTypeToFirstQueryMs"],6001);self.assertEqual(r["watchdog"],4301)
    def test_wrong_pid(self):
        self.assertEqual(self.analyze(LOG.replace(" 11 "," 12 "))["status"],"allocation-marker-missing-or-ambiguous")
    def test_wrong_worker_query(self):
        self.assertEqual(self.analyze(LOG.replace("8.002 11 21","8.002 11 22"))["status"],"incomplete-stage-markers")
    def test_missing(self):
        self.assertEqual(self.analyze("")["status"],"allocation-marker-missing-or-ambiguous")
    def test_ambiguous(self):
        self.assertEqual(self.analyze(LOG+"\n1.003 11 22 D CCodec : allocate(c2.android.aac.decoder)")["status"],"allocation-marker-missing-or-ambiguous")
    def test_stale_nonce(self):
        a,b=base();b["nonce"]="other"
        with self.assertRaises(ValueError):phase.make_report(a,b,LOG,{})
    def test_wrong_sdk(self):
        a,b=base();a["sdk"]=33
        with self.assertRaises(ValueError):phase.make_report(a,b,LOG,{})
    def test_oversize(self):
        with self.assertRaises(ValueError):self.analyze("a"*(phase.MAX_LOG_BYTES+1))
    def test_wrong_codec_watchdog(self):
        r=self.analyze(LOG.replace("[c2.android.aac.decoder]","[c2.android.opus.decoder]"))
        self.assertNotIn("watchdog",r)
    def test_outside_create(self):
        self.assertEqual(self.analyze(LOG.replace("1.001","0.500"))["status"],"allocation-marker-missing-or-ambiguous")
    def test_no_raw_data(self):
        a,b=base();r=phase.make_report(a,b,LOG+"\n9.000 11 21 D CCodec : SECRET_STRING",{})
        self.assertNotIn("SECRET_STRING",json.dumps(r))
    def test_released_already_not_named_watchdog(self):
        self.assertNotIn("watchdog",self.analyze(LOG.replace("[c2.android.aac.decoder] previous call to allocate exceeded timeout","previous call to allocate exceeded timeout and the component is already released")))
if __name__=="__main__": unittest.main()
