import json, re, subprocess, threading, time, os
from urllib.parse import urlsplit
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
ADB=os.environ.get('ADB',os.path.expanduser('~/bin/adb-modern'))
lock=threading.Lock()
state={'video_id':None,'available':False}
def adb(*args):
    return subprocess.check_output([ADB,*args],text=True,timeout=8)
def poll():
    while True:
        try:
            raw=adb('shell','dumpsys media_session; cat /proc/uptime')
            block=raw.split('package=org.smarttube.stable',1)[1].split('queueTitle=',1)[0]
            m=re.search(r'state=PlaybackState \{state=(\w+)\(\d+\), position=(-?\d+), buffered position=-?\d+, speed=([\d.]+), updated=(\d+)',block)
            if not m: raise ValueError('No playback state')
            status,pos,speed,updated=m.groups(); speed=float(speed)
            uptime=float(raw.strip().splitlines()[-1].split()[0])*1000
            position=max(0,int(pos)/1000)
            if status=='PLAYING' and int(updated)>0: position+=max(0,uptime-int(updated))/1000*speed
            title=re.search(r'metadata:.*?description=(.*)',block)
            title=title.group(1) if title else ''
            pid=adb('shell','pidof','org.smarttube.stable').strip().split()[0]
            logs=adb('logcat','--pid='+pid,'-d')
            ids=re.findall(r'video_id:\s*"?([A-Za-z0-9_-]{11})"?(?![A-Za-z0-9_-])',logs)
            with lock:
                old=state.get('video_id')
                video=ids[-1] if ids else (old if state.get('title')==title and state.get('pid')==pid else None)
                state.update(video_id=video,available='active=true' in block and status in ('PLAYING','PAUSED','BUFFERING'),position=position,speed=speed,status=status,title=title,pid=pid,sample=time.monotonic(),log_matches=len(ids),log_lines=len(logs.splitlines()),sabr_lines=sum('SabrStream' in line for line in logs.splitlines()))
            if video!=old: print('Video ID:',video,flush=True)
        except Exception as e:
            with lock: state['available']=False
            print('poll:',e,flush=True)
        time.sleep(1.5)
class Handler(SimpleHTTPRequestHandler):
    def do_GET(self):
        path=urlsplit(self.path).path
        if path=='/state':
            with lock: data=dict(state)
            sample=data.pop('sample',None)
            if sample and data.get('status')=='PLAYING': data['position']+=(time.monotonic()-sample)*data['speed']
            body=json.dumps(data).encode(); self.send_response(200); self.send_header('Content-Type','application/json'); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(body))); self.end_headers(); self.wfile.write(body)
        elif path in ('/','/index.html'): super().do_GET()
        else: self.send_error(404)
    def log_message(self,*args): pass
if __name__=='__main__':
    os.chdir(Path(__file__).resolve().parent)
    threading.Thread(target=poll,daemon=True).start()
    print('SmartTube Sync on port 8095',flush=True)
    ThreadingHTTPServer(('0.0.0.0',8095),Handler).serve_forever()
