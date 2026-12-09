import copy, os, re, json, pathlib, subprocess, tempfile, sys
src=pathlib.Path(__file__).with_name('run-recorder-media-checks.sh').read_text()
accel=src.split("<<'ACCEL'\n",1)[1].split('\nACCEL',1)[0]
ident=src.split("<<'MAC_IDENTITY'\n",1)[1].split('\nMAC_IDENTITY',1)[0]
with tempfile.TemporaryDirectory() as d:
 p=pathlib.Path(d)/'recorder-media-results';p.mkdir()
 def case(label,host,hypervisor,count,want,mode='integration',sdk='35',linux=None,mac=None,image='9',finger='google/sdk_gphone64_x86_64/emu64xa:15/AE3A.240806.043/12960925:userdebug/dev-keys'):
  cap=dict(usable=True,required=True,requestedMode='on',requestedApi=sdk,hostSystem=host,hostArch='x86_64',hypervisor=hypervisor)
  (p/'acceleration.json').write_text(json.dumps(cap))
  (p/'runtime-identity.json').write_text(json.dumps(dict(guestOnlineCpus=count,packages=dict(emulator=dict(revision='37.3.10'),systemImage=dict(revision=image)),guest={'ro.build.fingerprint':finger})))
  env={k:v for k,v in os.environ.items() if k not in ('RECORDER_LINUX_AAC_CPU_COMPARISON','RECORDER_MAC_AAC_CPU_COMPARISON')}
  if linux is not None:env['RECORDER_LINUX_AAC_CPU_COMPARISON']=linux
  if mac is not None:env['RECORDER_MAC_AAC_CPU_COMPARISON']=mac
  def go(code,*args):return subprocess.run([sys.executable,'-c',code,*args],env=env,cwd=d,capture_output=True).returncode==0
  result=go(accel,sdk,mode,str(count))
  if result and (linux or mac):result=go(ident,str(count),linux or mac)
  assert result==want,label
  print('PASS',label)
 case('Linux KVM verified one online','Linux','kvm',1,True,linux='1')
 case('Linux KVM verified two online','Linux','kvm',2,True,linux='2')
 case('Reject Linux profile on Mac','Darwin','hvf',2,False,linux='2')
 case('Reject unaccelerated Linux','Linux','none',2,False,linux='2')
 case('Reject unconfirmed Linux configuration','Linux','kvm',2,False)
 case('Reject mismatched online preference','Linux','kvm',1,False,linux='2')
 case('Reject contradictory experiment profiles','Linux','kvm',2,False,linux='2',mac='2')
 case('Reject unsupported API','Linux','kvm',2,False,linux='2',sdk='33')
 case('Reject image revision drift','Linux','kvm',1,False,linux='1',image='10')
 case('Reject fingerprint drift','Linux','kvm',1,False,linux='1',finger='different')
 case('Preserve Mac single baseline','Darwin','hvf',1,True)
 case('Preserve Mac experiment strict matching','Darwin','hvf',2,True,mac='2')
 case('Preserve Linux decoder lane','Linux','kvm',2,True,mode='decoder-only')
