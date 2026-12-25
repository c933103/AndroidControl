import json,pathlib,hashlib
from watchdog_classify import classify
p=pathlib.Path(__file__).resolve().parent
ids=json.loads((p/'capture-identities.json').read_text())
rows=[]
for name,meta in ids.items():
 a=p/'captures'/name
 for file,sha in meta['members_sha256'].items():
  assert hashlib.sha256((a/file).read_bytes()).hexdigest()==sha
 log=a/'app-codec.txt';report=a/'report.json'
 x=classify(log.read_text() if log.exists() else None,json.loads(report.read_text()) if report.exists() else None)
 rows.append({'capture':name,'artifact_id':meta['artifact_id'],**x})
print(json.dumps(rows,indent=2))
