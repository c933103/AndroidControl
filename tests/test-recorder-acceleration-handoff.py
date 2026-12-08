#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 AndroidControl contributors
# SPDX-License-Identifier: Apache-2.0
import contextlib
from pathlib import Path
import importlib.util, io, itertools, json, os, sys, tempfile
from unittest.mock import patch
root=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('accel',root/'tests/check-recorder-acceleration.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
gate=(root/'tests/run-recorder-media-checks.sh').read_text().split("<<'ACCEL'\n",1)[1].split('\nACCEL',1)[0]
def prober(args,host,hypervisor,rc):
    result=type('Result',(),dict(returncode=rc,stdout=f'accel:\n0\n{hypervisor} usable\naccel'.encode()))()
    with patch.object(m.platform,'system',return_value=host),patch.object(m.platform,'machine',return_value='x86_64'),patch.dict(os.environ,{'ANDROID_HOME':'/test/SDK'}),patch.object(m.subprocess,'run',return_value=result),patch.object(sys,'argv',['probe',*args]),contextlib.redirect_stdout(io.StringIO()):
        return m.main()
def accept(args):
    with patch.object(sys,'argv',['gate',*args]):
        try: exec(gate,{})
        except (AssertionError,ValueError,FileNotFoundError): return False
        return True
with tempfile.TemporaryDirectory() as temp:
    os.chdir(temp)
    total=0
    for args,host,probe,rc in itertools.product([('33',),('35',),('35','kvm'),('33','kvm'),('36',),()],['Darwin','Linux'],['HVF','KVM'],[0,1]):
        exp=rc==0 and ((args in [('33',),('35',)] and (host,probe)==('Darwin','HVF')) or (args==('35','kvm') and (host,probe)==('Linux','KVM')))
        assert (prober(args,host,probe,rc)==0)==exp,(args,host,probe,rc)
        total+=1
    for sdk,mode,cpus in itertools.product(['33','35'],['integration','decoder-only'],['1','2']):
        kvm=(sdk,mode,cpus)==('35','decoder-only','2')
        for api,host,hyp,usable,required,m in itertools.product(['33','35',None],['Darwin','Linux'],['hvf','kvm'],[False,True],[False,True],['auto','on']):
            Path('recorder-media-results/acceleration.json').write_text(json.dumps(dict(requestedApi=api,hostSystem=host,hypervisor=hyp,hostArch='x86_64',usable=usable,required=required,requestedMode=m)))
            exp=(cpus=='1' or kvm) and api==sdk and ((host,hyp)==(('Linux','kvm') if kvm else ('Darwin','hvf'))) and usable and required and m=='on'
            assert accept([sdk,mode,cpus])==exp,(sdk,mode,cpus,api,host,hyp,usable,required,m)
            total+=1
print(f'{total} independent preflight / receipt combinations passed')
