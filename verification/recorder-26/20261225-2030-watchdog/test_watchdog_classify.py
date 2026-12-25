import unittest
from watchdog_classify import classify
ALLOC='D/CCodec: allocate(c2.android.aac.encoder)'
CREATED='I/CCodec: Created component [c2.android.aac.encoder]'
MEDIA='D/CCodecConfig: read media type: audio/mp4a-latm'
LIVE='W/CCodec: [c2.android.aac.encoder] previous call to allocate exceeded timeout'
NULL='D/CCodec: previous call to allocate exceeded timeout and the component is already released'
FATAL='E/MediaCodec: Codec reported err 0x80000000/UNKNOWN_ERROR, actionCode 0, while in state 2/INITIALIZED'
RELEASE='E/MediaCodec: configure() is valid only at Initialized state; currently at Released state'
QUERY='I/CCodecConfig: query failed after returning 10 values (BAD_INDEX)'
REPORT={'passed':False,'failure':'java.lang.IllegalStateException: configure() is valid only at Initialized state; currently at Released state','encoderFailure':{'queuedInputs':0},'cases':[]}
def case(*lines,report=REPORT):
    return classify('\n'.join(lines),report)
class Tests(unittest.TestCase):
    def test_real_shape_live(self):
        r=case(ALLOC,CREATED,MEDIA,LIVE,QUERY,FATAL,RELEASE)
        self.assertEqual(r['classification'],'allocation_watchdog_fatal_before_application_configure')
        self.assertTrue(r['matches'][0]['within_configuration_initialization'])
    def test_no_component_then_created(self):
        self.assertEqual(case(ALLOC,NULL,CREATED,MEDIA,QUERY,report={'passed':False})['classification'],'allocation_watchdog_null_component_then_created')
    def test_wrong_named_component(self):
        self.assertEqual(case(ALLOC,CREATED,LIVE.replace('aac','opus'),FATAL,RELEASE)['classification'],'watchdog_unattributed_component_mismatch')
    def test_later_allocation_cannot_bind(self):
        self.assertEqual(case(ALLOC,CREATED,LIVE,ALLOC,CREATED,FATAL,RELEASE)['classification'],'watchdog_unattributed_partial_sequence')
    def test_null_with_ambiguous_prior_allocations(self):
        self.assertEqual(case(ALLOC,CREATED,ALLOC,NULL,CREATED)['classification'],'watchdog_unattributed_partial_sequence')
    def test_missing_created(self):
        self.assertEqual(case(ALLOC,LIVE,FATAL,RELEASE)['classification'],'watchdog_unattributed_partial_sequence')
    def test_missing_fatal(self):
        self.assertEqual(case(ALLOC,CREATED,LIVE,RELEASE)['classification'],'watchdog_unattributed_partial_sequence')
    def test_missing_release(self):
        self.assertEqual(case(ALLOC,CREATED,LIVE,FATAL)['classification'],'watchdog_unattributed_partial_sequence')
    def test_queued_work_not_preconfigure(self):
        self.assertEqual(case(ALLOC,CREATED,LIVE,FATAL,RELEASE,report={**REPORT,'encoderFailure':{'queuedInputs':1}})['classification'],'watchdog_unattributed_partial_sequence')
    def test_fatal_start(self):
        self.assertEqual(case(ALLOC,CREATED,LIVE.replace('allocate','start'),FATAL.replace('2/INITIALIZED','5/STARTING'),report={})['classification'],'start_watchdog_fatal')
    def test_absent_media(self):
        self.assertEqual(classify(None,None)['classification'],'media_not_observed')
    def test_no_pass_from_label(self):
        self.assertFalse(case(ALLOC,CREATED,report={'passed':True,'cases':[{}]})['media_acceptance_assessed'])
if __name__=='__main__':unittest.main()
