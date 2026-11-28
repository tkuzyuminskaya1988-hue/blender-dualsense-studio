"""Loopback-only review server. Run with python3 server.py."""
import argparse
import hashlib
import json
import mimetypes
import os
import re
import tempfile
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from blender_mcp import client, frame_count, source_frame, FPS
import shutil
import subprocess
from urllib.parse import unquote, urlsplit
from uuid import UUID

ROOT=Path(__file__).resolve().parent
PROJECT_INSTANCE=hashlib.sha256(os.fsencode(ROOT)).hexdigest()
RENDERS=ROOT/'renders'
NOTES=ROOT/'notes.json'
LOCK=threading.Lock()
CATEGORIES=['Камера','Движение','Монтаж','Другое']

def revisions():
    return sorted([d.name for d in RENDERS.iterdir() if re.fullmatch(r'v\d+',d.name) and (d/'preview.mp4').is_file()],key=lambda v:int(v[1:]))
def load_notes():
    return json.loads(NOTES.read_text()) if NOTES.exists() else []
def save_batch(data):
    version=data['version']
    if version not in revisions(): raise ValueError('Версия рендера недоступна')
    batch=data['notes']
    if not isinstance(batch,list) or not 1<=len(batch)<=500:raise ValueError('Можно сохранить от 1 до 500 правок')
    shots=json.loads((RENDERS/version/'shots.json').read_text())
    with LOCK:
        notes=load_notes()
        by_id={n['id']:n for n in notes}
        for draft in batch:
            uid=str(UUID(draft['id']))
            f=draft['frame']
            comment=draft['text'].strip()
            category=draft['category']
            if type(f)!=int or not 0<=f<=shots[-1]['end'] or not 1<=len(comment)<=2000 or category not in CATEGORIES:raise ValueError('Проверьте кадр, тип и текст правки')
            shot=next(s for s in shots if s['start']<=f<=s['end'])
            note=dict(id=uid,version=version,frame=f,blenderFrame=source_frame(shot,f),fps=FPS,timecode=f'{f//1440:02}:{f//24%60:02}:{f%24:02}',shotId=shot['id'],shotTitle=shot['title'],camera=shot['camera'],category=category,text=comment)
            if uid in by_id and by_id[uid]!=note:raise ValueError('Эта правка уже сохранена с другим текстом')
            by_id[uid]=note
        with tempfile.NamedTemporaryFile('w',dir=ROOT,delete=False,encoding='utf8') as file:
            json.dump(list(by_id.values()),file,indent=2,ensure_ascii=False)
            file.flush()
            os.fsync(file.fileno())
        os.replace(file.name,NOTES)
        return list(by_id.values())
def export_clip(data):
    version=data['version']
    first,last=data['first'],data['last']
    if type(first)!=int or type(last)!=int or not 0<=first<=last<frame_count(version):
        raise ValueError('Проверьте начало и конец фрагмента')
    folder=ROOT/'clips'
    folder.mkdir(exist_ok=True)
    name=f'{version}-{first+1:04d}-{last+1:04d}.mp4'
    dest=folder/name
    if not dest.is_file():
        ffmpeg=shutil.which('ffmpeg') or str(Path.home()/'.local/bin/ffmpeg')
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            out=Path(tmp)/name
            # Accurate input seeking decodes from the preceding H.264 keyframe.
            subprocess.run([ffmpeg,'-nostdin','-loglevel','error','-ss',f'{first/FPS:.9f}',
                            '-i',str(RENDERS/version/'preview.mp4'),'-frames:v',str(last-first+1),
                            '-an','-c:v','libx264','-crf','17','-pix_fmt','yuv420p',
                            '-movflags','+faststart',str(out)],check=True)
            os.replace(out,dest)
    return {'url':'/clips/'+name,'name':name}

class Handler(BaseHTTPRequestHandler):
    def json_reply(self,value,status=200):
        raw=json.dumps(value,ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type','application/json; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Length',str(len(raw)))
        self.end_headers()
        if self.command!='HEAD':self.wfile.write(raw)
    def do_POST(self):
        if self.path not in ['/api/notes','/api/camera','/api/clip']:return self.send_error(404)
        origin=self.headers.get('Origin')
        if self.headers.get('Host') not in {f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}'} or (origin and urlsplit(origin).netloc!=self.headers['Host']):return self.send_error(403)
        if self.headers.get_content_type()!='application/json':return self.send_error(415)
        try:
            length=int(self.headers.get('Content-Length',0))
            if not 0<length<=5_000_000:return self.send_error(413)
            body=json.loads(self.rfile.read(length))
            if self.path=='/api/camera': value=client('open_camera',body)
            elif self.path=='/api/clip': value=export_clip(body)
            else: value=save_batch(body)
            self.json_reply(value)
        except (ValueError,KeyError,TypeError,AttributeError,RuntimeError,OSError,subprocess.SubprocessError) as exc:self.json_reply({'error':str(exc)},400)
    def do_HEAD(self):self.do_GET()
    def do_GET(self):
        path=unquote(urlsplit(self.path).path)
        if path=='/api/project':
            available=revisions()
            return self.json_reply({'versions':available,'fps':FPS,'frames':frame_count(available[-1]) if available else 0,'project':'forest-flight','instance':PROJECT_INSTANCE})
        if path=='/api/notes':return self.json_reply(load_notes())
        if re.fullmatch(r'/renders/v\d+/(preview\.mp4|compare\.mp4|shots\.json|scene\.blend|thumbs/\d{2,}\.jpg)',path):f=ROOT/path[1:]
        elif re.fullmatch(r'/clips/v\d+-\d+-\d+\.mp4',path):f=ROOT/path[1:]
        elif path in ['/','/index.html','/app.js','/style.css','/favicon.svg']:f=ROOT/'web'/('index.html' if path=='/' else path[1:])
        else:return self.send_error(404)
        if not f.is_file():return self.send_error(404)
        size=f.stat().st_size
        head=self.headers.get('Range')
        start,end=0,size-1
        status=200
        if head:
            match=re.fullmatch(r'bytes=(\d*)-(\d*)',head)
            if match and any(match.groups()):
                a,b=match.groups()
                start=int(a) if a else max(0,size-int(b))
                end=min(end,int(b)) if a and b else end
            else:start=size
            if start>end:
                self.send_response(416)
                self.send_header('Content-Range',f'bytes */{size}')
                self.end_headers()
                return
            status=206
        self.send_response(status)
        self.send_header('Accept-Ranges','bytes')
        self.send_header('Content-Type',mimetypes.guess_type(f)[0] or 'application/octet-stream')
        self.send_header('Content-Length',str(end-start+1))
        if status==206:self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
        self.end_headers()
        if self.command=='HEAD':return
        try:
            with f.open('rb') as data:
                data.seek(start)
                left=end-start+1
                while left>0:
                    chunk=data.read(min(left,256*1024))
                    if not chunk:break
                    self.wfile.write(chunk)
                    left-=len(chunk)
        except (BrokenPipeError,ConnectionResetError):pass
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--port',type=int,default=8774)
    args=p.parse_args()
    httpd=ThreadingHTTPServer(('127.0.0.1',args.port),Handler)
    print(f'http://127.0.0.1:{args.port}',flush=True)
    httpd.serve_forever()
