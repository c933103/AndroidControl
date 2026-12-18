import importlib.util, subprocess, sys, os, pathlib, json
from types import SimpleNamespace
spec=importlib.util.spec_from_file_location("p",sys.argv[1])
p=importlib.util.module_from_spec(spec); spec.loader.exec_module(p)
A=b"aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa\n"; B=b"bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb\n"
nonce="a"*32
good=f"clock-pair-v1 {nonce} 100 101 102\n".encode()
def trial(resp=good,dt=50_000_000,ids=(A,A),error=None):
    ids=iter(ids); ticks=iter([1,1+dt])
    def fake(*args): return next(ids) if args[1]=="cat" else resp
    try: ans=p.sample("synthetic",fake,lambda:next(ticks),lambda _:nonce)
    except Exception as e:
        assert error and p.rejection(e)==error,(error,p.rejection(e)); return
    assert not error and ans[1]["boottime_minus_monotonic_ns"]==[-1,1]
trial()
trial(dt=50_000_001,error={"reason":"capture-bounds","host_width_ns":50_000_001,"guest_width_ns":2,"host_bound_pass":False,"guest_bound_pass":True})
trial(resp=good.replace(b"102",b"1000101"),error={"reason":"capture-bounds","host_width_ns":50_000_000,"guest_width_ns":1000001,"host_bound_pass":True,"guest_bound_pass":False})
trial(resp=good.replace(b"102",b"99"),error={"reason":"invalid-guest-clock-order"})
trial(resp=good.replace(b"a"*32,b"c"*32),error={"reason":"invalid-response-format"})
trial(resp=b"\xff",error={"reason":"invalid-encoding"})
trial(ids=(b"invalid", A),error={"reason":"boot-identity-unavailable"})
trial(ids=(A,B),error={"reason":"guest-boot-changed"})
assert p.rejection(subprocess.TimeoutExpired("redacted",8))=={"reason":"adb-timeout"}
assert p.rejection(subprocess.CalledProcessError(1,"redacted"))=={"reason":"adb-exit","returncode":1}
pathlib.Path("recorder-media-results").mkdir(exist_ok=True)
calls=iter([(A,{"sample":1}),p.SampleRejected("invalid-response-format")])
def spy(*args):
  x=next(calls)
  if isinstance(x, Exception): raise x
  return x
p.sample=spy
cmds=[]
assert p.main("synthetic",["fake"],lambda *args:cmds.append(args),lambda *a,**k:SimpleNamespace(returncode=42))==42
d=json.loads(pathlib.Path("recorder-media-results/paired-guest-clocks.json").read_text())
assert d=={"source_clock_verified":False,"causal_attribution_allowed":False,"after_error":"SampleRejected","after_rejection":{"reason":"invalid-response-format"},"before":{"sample":1},"after":None,"same_guest_boot":None}
assert [x[:2] for x in cmds]==[("push","synthetic"),("shell","chmod"),("shell","rm")]
print("11 controls passed")
