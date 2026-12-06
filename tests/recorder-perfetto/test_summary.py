# SPDX-FileCopyrightText: 2026 AndroidControl contributors
# SPDX-License-Identifier: Apache-2.0
import sqlite3
import unittest
from pathlib import Path

QUERY = Path(__file__).with_name("summary.sql").read_text()

class Summary(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.executescript("""
          CREATE TABLE slice(id,ts,dur,name,track_id);
          CREATE TABLE thread_track(id,utid);
          CREATE TABLE thread(utid,upid);
          CREATE TABLE process(upid,name);
          CREATE TABLE thread_state(utid,ts,dur,state);
          CREATE TABLE android_binder_txns(binder_txn_id,client_upid,client_utid,client_ts,client_dur);
          INSERT INTO process VALUES(1,'org.androidcontrol.app'),(2,'other');
          INSERT INTO thread VALUES(2,1),(3,1),(4,2);
          INSERT INTO thread_track VALUES(5,2),(6,4);
        """)
    def run_query(self):
        return list(self.db.execute(QUERY))
    def test_clip_states_and_distinguish_binder_origin(self):
        self.db.executescript("""
          INSERT INTO slice VALUES (1,100,100,'RecorderFixture.AacQueueInput',5);
          INSERT INTO thread_state VALUES
           (2,90,30,'Running'),(2,120,10,'R+'),(2,130,16,'R'),
           (2,146,16,'S'),(2,162,10,'DK'),(2,172,7,'T'),(2,190,20,'Running'),
           (4,100,100,'S');
          INSERT INTO android_binder_txns VALUES
           (100,1,2,90,11),(100,1,2,95,20),(101,1,3,199,2),(102,2,4,100,90),
           (103,1,3,200,1),(104,1,2,99,1),(105,1,2,150,-1);
        """)
        self.assertEqual(self.run_query(), [(100,30,26,26,7,11,0,1,1)])
    def test_ignores_unfinished_marker_and_wrong_process(self):
        self.db.executescript("""
          INSERT INTO slice VALUES
           (1,100,-1,'RecorderFixture.AacQueueInput',5),
           (2,100,20,'RecorderFixture.AacQueueInput',6),
           (3,100,20,'OtherSection',5);
        """)
        self.assertEqual(self.run_query(), [])
    def test_missing_and_overlapping_states_never_look_clean(self):
        self.db.executescript("""
          INSERT INTO slice VALUES (1,100,16,'RecorderFixture.AacQueueInput',5),
                   (2,120,10,'RecorderFixture.AacQueueInput',5);
          INSERT INTO thread_state VALUES (2,120,10,'Running'),(2,120,10,'S');
        """)
        self.assertEqual(self.run_query(), [(16,0,0,0,0,16,0,0,0),(10,10,0,10,0,0,1,0,0)])

if __name__ == "__main__":
    unittest.main()
