#!/usr/bin/env python3
import sys, pathlib, subprocess, tempfile, threading, json, shutil, hashlib, os
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
fixture=pathlib.Path(sys.argv[1]).resolve()
gradle=pathlib.Path(sys.argv[2]).resolve()
root=pathlib.Path(__file__).resolve().parent
suite=[]
def pathhash(p): return hashlib.sha256(p.read_bytes()).hexdigest()

for candidate,fail in [('baseline',False),('baseline',True),('strict',True),('metadata',True),('patch',True)]:
    calls=[]
    class Mirror(SimpleHTTPRequestHandler):
        def __init__(self,*a,**k): super().__init__(*a,directory=str(fixture),**k)
        def log_request(self, code='-', size='-'): calls.append([self.command,self.path,int(code)])
        def send_head(self):
            if fail and self.path=='/org/bouncycastle/bcutil-jdk18on/maven-metadata.xml':
                self.send_error(429,'Fixture: version listing unavailable')
                return None
            return super().send_head()
    with ThreadingHTTPServer(('127.0.0.1',0),Mirror) as host, tempfile.TemporaryDirectory() as temp:
        worker=threading.Thread(target=host.serve_forever,daemon=True); worker.start()
        td=pathlib.Path(temp)
        for f in ('settings.gradle','build.gradle'): shutil.copy(root/f,td/f)
        result=subprocess.run([str(gradle),'--no-daemon','--console=plain','-q','-p',str(td),'-g',str(td/'user-home'),f'-Pcandidate={candidate}',f'-Pmirror=http://127.0.0.1:{host.server_port}','resolve'],text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=100)
        host.shutdown(); worker.join()
        scrubbed=result.stdout.replace(str(td),'<fresh-root>').replace(f'127.0.0.1:{host.server_port}','127.0.0.1:<port>')
        record={'candidate':candidate,'listing_429':fail,'exit':result.returncode,'log':scrubbed,'http':calls}
        suite.append(record); print(candidate,fail,record['exit'],scrubbed[:1200],flush=True)
json.dump({'inputs':{str(p.relative_to(fixture)):pathhash(p) for p in sorted(fixture.rglob('*')) if p.is_file()},'results':suite},sys.stdout,indent=2)
