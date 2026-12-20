"""SQLite fixture for query logic only; does not emulate Trace Processor import."""
from pathlib import Path
import sqlite3
import unittest

QUERY = Path(__file__).with_name('binder-candidates.sql').read_text()
class CandidateTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.db.executescript("""
        CREATE TABLE slice(id,track_id,ts,dur);
        CREATE TABLE thread_track(id,utid);
        CREATE TABLE thread(utid,upid);
        INSERT INTO thread VALUES(12,2),(19,2),(29,3);
        CREATE TABLE android_binder_txns(binder_txn_id,binder_reply_id,
            client_process,server_process,client_utid,server_utid,is_sync,
            aidl_name,client_ts,client_dur,server_ts,server_dur);
        INSERT INTO thread_track VALUES(1,12),(2,19);
        INSERT INTO slice VALUES(20,1,100,200),(21,2,100,200),(22,1,100,-1);
        """)
    def push(self,id=1,reply=81,srv=24,client=12,sync=1,cs=120,cd=100,ss=130,sd=55):
        self.db.execute("INSERT INTO android_binder_txns VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                        (id, reply, 'app', 'codec', client, srv, sync, None, cs, cd, ss, sd))
    def select(self, marker=20, worker=None):
        q = QUERY.replace('VALUES (NULL, NULL)', 'VALUES (?, ?)')
        return [(r[3],r[-1]) for r in self.db.execute(q,(marker,worker))]
    def test_complete_flow(self):
        self.push()
        self.assertEqual(self.select(),[(1,'check-exact-endpoint')])
    def test_similar_siblings_are_not_silently_deduplicated(self):
        self.push()
        self.push(id=2,cs=240,ss=250,sd=8,cd=40)
        self.assertEqual(self.select(),[(1,'check-exact-endpoint'),(2,'check-exact-endpoint')])
    def test_unrelated_thread_not_selected(self):
        self.push(client=19)
        self.assertEqual(self.select(),[])
    def test_explicit_same_process_worker_and_no_automatic_fallback(self):
        self.push()
        self.push(id=2,client=19)
        self.push(id=3,client=29)
        self.assertEqual(self.select(worker=19),[(2,'check-exact-endpoint')])
        self.assertEqual(self.select(worker=29),[])
        self.assertEqual(self.select(worker=999),[])
    def test_incomplete_marker(self):
        self.push()
        self.assertEqual(self.select(22),[])
    def test_boundary_crossings_retained(self):
        self.push(cs=90,cd=70)
        self.push(id=2,cs=280,cd=30,ss=285,sd=5)
        self.assertEqual(self.select(),[(1,'crosses-or-incomplete'),(2,'crosses-or-incomplete')])
    def test_unknown_nonpositive_and_oneway(self):
        self.push(cd=-1)
        self.push(id=2,cd=0)
        self.push(id=3,sync=0)
        self.push(id=4,cd=None)
        self.assertEqual(self.select(),[(1,'crosses-or-incomplete'),(2,'crosses-or-incomplete'),(3,'not-synchronous'),(4,'crosses-or-incomplete')])
    def test_bad_service_slices(self):
        self.push(reply=None)
        self.push(id=2,srv=12)
        self.push(id=3,ss=None)
        self.push(id=4,sd=0)
        self.push(id=5,ss=119)
        self.push(id=6,sd=91)
        self.assertEqual(self.select(),[(i,'missing-reply' if i<5 else 'not-nested') for i in range(1,7)])
    def test_same_boundary_ends_are_valid_and_outside_dropped(self):
        self.push(cs=100,cd=200,ss=100,sd=200)
        self.push(id=2,cs=300,cd=20)
        self.push(id=3,cs=25,cd=75)
        self.assertEqual(self.select(),[(1,'check-exact-endpoint')])
if __name__ == '__main__':
    unittest.main()
