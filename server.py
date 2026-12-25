import json, re, subprocess, threading, time, os
from urllib.parse import urlsplit
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
ADB=os.environ.get('ADB',os.path.expanduser('~/bin/adb-modern'))
lock=threading.Lock()
cache=Path(__file__).resolve().parent/'.last-video.json'
try: saved=json.loads(cache.read_text())
except (OSError,ValueError): saved={}
latest={}
def listen():
    while True:
        proc=None
        try:
            proc=subprocess.Popen([ADB,'logcat','-s','SabrStream:D'],stdout=subprocess.PIPE,text=True,errors='replace')
            for line in proc.stdout:
                m=re.search(r'\s(\d+)\s+\d+\s+D\s+SabrStream:\s*video_id:\s*"?([A-Za-z0-9_-]{11})"?(?![A-Za-z0-9_-])',line)
                if m:
                    with lock: latest.update(pid=m[1],video_id=m[2])
        except Exception as e: print('listener:',e,flush=True)
        finally:
            if proc:
                proc.kill()
                proc.wait()
        time.sleep(3)
def reconnect():
    # Only connect to the configured Chromecast, never pair automatically.
    host=os.environ.get('CHROMECAST_HOST','192.168.1.18')
    try:
        services=adb('mdns','services')
        for line in services.splitlines():
            if '_adb-tls-connect._tcp' in line:
                address=line.split()[-1]
                if address.startswith(host+':'):
                    adb('connect',address)
                    return
    except Exception: pass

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
            # Bootstrap or recover on title changes; steady state uses listener.
            with lock: candidate=dict(latest); previous=dict(state)
            changed=previous.get('title')!=title or previous.get('pid')!=pid
            logs=adb('logcat','--pid='+pid,'-d') if changed or not previous.get('video_id') else ''
            ids=re.findall(r'video_id:\s*"?([A-Za-z0-9_-]{11})"?(?![A-Za-z0-9_-])',logs)
            with lock:
                old=state.get('video_id')
                video=ids[-1] if ids else (candidate.get('video_id') if candidate.get('pid')==pid and (not changed or candidate.get('video_id')!=old) else None)
                if not video and not changed: video=old
                if not video and saved.get('title')==title and saved.get('pid')==pid: video=saved.get('video_id')
                if video and (saved.get('video_id')!=video or saved.get('title')!=title or saved.get('pid')!=pid):
                    saved.update(video_id=video,title=title,pid=pid)
                    try:
                        tmp=cache.with_suffix('.tmp')
                        tmp.write_text(json.dumps(saved))
                        tmp.replace(cache)
                    except OSError as e: print('cache:',e,flush=True)
                state.update(video_id=video,available='active=true' in block and status in ('PLAYING','PAUSED','BUFFERING'),position=position,speed=speed,status=status,title=title,pid=pid,sample=time.monotonic(),log_matches=len(ids),log_lines=len(logs.splitlines()),sabr_lines=sum('SabrStream' in line for line in logs.splitlines()))
            if video!=old: print('Video ID:',video,flush=True)
        except Exception as e:
            with lock: state['available']=False
            print('poll:',e,flush=True)
            if 'device' in str(e).lower() or isinstance(e,subprocess.CalledProcessError): reconnect()
        time.sleep(1.5)
class Handler(SimpleHTTPRequestHandler):
    def do_GET(self):
        path=urlsplit(self.path).path
        if path=='/state':
            with lock: data=dict(state)
            # Optional owner-authorized, seekable media URLs, keyed by YouTube ID.
            try:
                sources=json.loads(Path(os.environ.get('SMARTTUBE_SOURCES','sources.json')).read_text())
                source=sources.get(data.get('video_id'))
                if isinstance(source,str) and urlsplit(source).scheme in ('http','https'):
                    data['media_url']=source
            except (OSError,ValueError,AttributeError):
                pass
            sample=data.pop('sample',None)
            if sample and data.get('status')=='PLAYING': data['position']+=(time.monotonic()-sample)*data['speed']
            body=json.dumps(data).encode(); self.send_response(200); self.send_header('Content-Type','application/json'); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(body))); self.end_headers(); self.wfile.write(body)
        elif path in ('/','/index.html'): super().do_GET()
        else: self.send_error(404)
    def log_message(self,*args): pass
if __name__=='__main__':
    os.chdir(Path(__file__).resolve().parent)
    threading.Thread(target=listen,daemon=True).start()
    threading.Thread(target=poll,daemon=True).start()
    print('SmartTube Sync on port 8095',flush=True)
    ThreadingHTTPServer(('0.0.0.0',8095),Handler).serve_forever()
