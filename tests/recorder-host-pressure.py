#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 AndroidControl contributors
# SPDX-License-Identifier: Apache-2.0
"""Diagnostic-only, bounded numeric host CPU samples during the unchanged recorder command."""
import argparse
import importlib.util
import ctypes
import json
import os
from pathlib import Path
import platform
import subprocess
import time

INTERVAL_SECONDS = 1
# 370s command ceiling, leave a small envelope. Never delay or kill the child
# because our sampling budget is exhausted.
MAX_SAMPLES = 380

def host_counter_reader():
    if platform.system() == 'Darwin':
        lib = ctypes.CDLL('/usr/lib/libSystem.B.dylib')
        lib.mach_host_self.argtypes = []
        lib.mach_host_self.restype = ctypes.c_uint32
        host = lib.mach_host_self()
        # mach/host_info.h HOST_CPU_LOAD_INFO=3, four natural_t CPU_STATE_* ticks.
        lib.host_statistics.argtypes = [ctypes.c_uint32, ctypes.c_int,
                                         ctypes.POINTER(ctypes.c_int32), ctypes.POINTER(ctypes.c_uint32)]
        lib.host_statistics.restype = ctypes.c_int
        def read():
            ticks = (ctypes.c_uint32 * 4)()
            count = ctypes.c_uint32(4)
            result = lib.host_statistics(host, 3, ctypes.cast(ticks, ctypes.POINTER(ctypes.c_int32)), ctypes.byref(count))
            if result != 0 or count.value != 4:
                raise OSError('CPU tick read failed')
            return dict(zip(('user', 'system', 'idle', 'nice'), list(ticks)))
        return read, 'mach-host-statistics-cpu-load-info'
    # Linux is a test/control transport, not evidence about a macOS runner.
    if platform.system() == 'Linux':
        def read():
            fields = Path('/proc/stat').read_text().splitlines()[0].split()
            if len(fields) < 9 or fields[0] != 'cpu':
                raise ValueError('unavailable aggregate CPU counters')
            return dict(zip(('user', 'nice', 'system', 'idle', 'iowait', 'irq', 'softirq', 'steal'), map(int, fields[1:9])))
        return read, 'proc-stat-aggregate'
    raise OSError('unsupported host counter')

def sample(reader, phase):
    start = time.monotonic_ns()
    wall = time.time_ns()
    record = {'phase': phase, 'hostMonotonicNs': start, 'hostWallNs': wall}
    try:
        record['loadAverage'] = list(os.getloadavg())
    except OSError:
        record['loadAverage'] = None
    try:
        record['cpuTicks'] = reader()
        record['cpuStatus'] = 'observed'
    except (OSError, ValueError, TypeError, IndexError):
        record['cpuTicks'] = None
        record['cpuStatus'] = 'unavailable'
    record['sampleDurationNs'] = time.monotonic_ns() - start
    return record

def run(command, output, reader_factory=host_counter_reader, interval=INTERVAL_SECONDS,
        max_samples=MAX_SAMPLES, hvf_reader=None):
    report = {'schema': 1, 'scope': 'ephemeral host aggregate CPU counters; not guest scheduling',
              'hostSystem': platform.system(), 'hostArch': platform.machine(),
              'logicalCpus': os.cpu_count(), 'samplePeriodSeconds': interval,
              'maxSamples': max_samples, 'samples': []}
    try:
        reader, report['counterSource'] = reader_factory()
    except (OSError, AttributeError):
        report['counterSource'] = 'unavailable'
        def reader():
            raise OSError('counter unavailable')
    def capture(phase):
        record = sample(reader, phase)
        if hvf_reader is not None:
            try:
                record['hvfThread'] = hvf_reader()
            except (OSError, ValueError, TypeError, IndexError):
                record['hvfThread'] = {'status':'probe-unavailable'}
        return record
    report['samples'].append(capture('before'))
    # No timing, command arguments, exit status, or acceptance changes.
    child = subprocess.Popen(command)
    try:
        while len(report['samples']) < max_samples - 1:
            try:
                child.wait(timeout=interval)
                break
            except subprocess.TimeoutExpired:
                report['samples'].append(capture('running'))
        returncode = child.wait()
    finally:
        # Record even a child failure. Never replace its code with telemetry success.
        report['samples'].append(capture('after'))
        report['commandExitCode'] = child.poll()
        try:
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(json.dumps(report, indent=2) + '\n')
        except OSError:
            # Diagnostic unavailability must not rewrite the media acceptance result.
            pass
    return returncode if returncode >= 0 else 128 - returncode

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('command', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ['--'] else args.command
    if not command:
        parser.error('command required')
    probe = os.environ.get('RECORDER_HVF_PROBE')
    hvf_reader = None
    if probe:
        spec = importlib.util.spec_from_file_location('hvfpressure', Path(__file__).with_name('recorder-hvf-pressure.py'))
        hvf = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hvf)
        read = hvf.make_reader(probe, requested=os.environ.get('ANDROID_SERIAL'))
        hvf_reader = lambda: hvf.sample(read)
    return run(command, args.out, hvf_reader=hvf_reader)

if __name__ == '__main__':
    raise SystemExit(main())
