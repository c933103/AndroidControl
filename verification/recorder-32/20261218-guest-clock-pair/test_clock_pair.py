import subprocess
import unittest
from clock_pair import decode, bound_interval, monotonic_window

N = '0123456789abcdef' * 2

def row(lo, bt, hi, nonce=N):
    return f'clock-pair-v1 {nonce} {lo} {bt} {hi}\n'.encode()

class Tests(unittest.TestCase):
    def test_real_binary(self):
        for _ in range(16):
            self.assertIsNotNone(decode(subprocess.check_output(['./guest-clock-pair',N]), N))
    def test_bracket(self):
        self.assertEqual(decode(row(800,900,820),N),(80,100))
    def test_zero(self):
        self.assertEqual(decode(row(800,801,820),N),(0,1))
    def test_nonce(self):
        self.assertIsNone(decode(row(800,900,820), '0'*32))
    def test_order(self):
        self.assertIsNone(decode(row(820,900,800),N))
    def test_wide(self):
        self.assertIsNone(decode(row(800,900,820),N,5))
    def test_overflow(self):
        self.assertIsNone(decode(row(2**63,2**63,2**63),N))
    def test_malformed(self):
        self.assertIsNone(decode(b'hello',N))
    def test_no_epoch_without_evidence(self):
        self.assertIsNone(bound_interval((20,30),(25,40)))
    def test_suspend_or_jump(self):
        self.assertIsNone(bound_interval((20,30),(35,40),continuous_epoch=True))
    def test_conservative_conversion(self):
        offsets=bound_interval((20,30),(25,40),continuous_epoch=True)
        self.assertEqual(monotonic_window(500, offsets), (470,475))

if __name__ == '__main__':
    unittest.main(verbosity=2)
