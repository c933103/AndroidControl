import http.server, threading, sys, tempfile, subprocess, pathlib, json
root=pathlib.Path(__file__).parent
seen=[]
class Server(http.server.SimpleHTTPRequestHandler):
    def __init__(self,*a,**k): super().__init__(*a,directory=sys.argv[1],**k)
    def log_request(self,code='-',size='-'): seen.append((self.command,self.path,int(code)))
    def send_head(self):
        if 'maven-metadata.xml' in self.path:
            self.send_error(429,'metadata listing blocked')
            return None
        return super().send_head()
with http.server.ThreadingHTTPServer(('127.0.0.1',0),Server) as h, tempfile.TemporaryDirectory() as cache, tempfile.TemporaryDirectory() as cache2:
    t=threading.Thread(target=h.serve_forever,daemon=True); t.start()
    common=[sys.argv[2],'-p',str(root),'--no-daemon','--console=plain',f'-Pmirror=http://127.0.0.1:{h.server_port}','-I',str(root/'init.gradle')]
    a=subprocess.run(common+['-g',cache,':manager:verifyUpgradeBaselineBouncyCastle'],capture_output=True,text=True,timeout=60)
    print(a.stdout,a.stderr)
    assert a.returncode==0 and a.stdout.count('Bouncy Castle selection')==2
    assert not any('maven-metadata.xml' in p for _,p,_ in seen),seen
    b=subprocess.run(common+['-g',cache2,':other:tasks','--all'],capture_output=True,text=True,timeout=60)
    assert b.returncode==0 and 'verifyUpgradeBaselineBouncyCastle' not in b.stdout
    print(json.dumps(seen))
    h.shutdown(); t.join()
