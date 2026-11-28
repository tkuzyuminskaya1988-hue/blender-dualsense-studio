"""Project-local stdio MCP server and client for the forest flight montage."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
RENDERS = ROOT / 'renders'
TAKES = ROOT / 'takes'
BLENDER = '/Applications/Blender.app/Contents/MacOS/Blender'
CAMERA = 'Камера сопровождения'
FPS = 24

def versions():
    return sorted((p.name for p in RENDERS.glob('v*') if re.fullmatch(r'v\d+', p.name)
                   and (p/'preview.mp4').is_file()), key=lambda v: int(v[1:]))

def frame_count(version):
    if version not in versions():
        raise ValueError('Версия рендера недоступна')
    shots=json.loads((RENDERS/version/'shots.json').read_text())
    return shots[-1]['end']+1

def source_frame(shot, review_index):
    return shot.get('sourceStart',shot['start']+1) + review_index-shot['start']

def open_camera(version, frame):
    if type(frame) != int or not 1 <= frame <= frame_count(version):
        raise ValueError('Проверьте версию и номер кадра Blender')
    shots=json.loads((RENDERS/version/'shots.json').read_text())
    shot=next(s for s in shots if s['start']<=frame-1<=s['end'])
    blender_frame=source_frame(shot,frame-1)
    take = TAKES / uuid4().hex
    take.mkdir(parents=True)
    path = take / 'flight.blend'
    shutil.copy2(RENDERS/version/'scene.blend', path)
    with (take/'blender.log').open('w') as log:
        subprocess.Popen([BLENDER, str(path), '--python-exit-code', '1', '-P',
                          str(ROOT/'flight.py'), '--', str(blender_frame)],
                         stdout=log, stderr=log, stdin=subprocess.DEVNULL, start_new_session=True)
    return {'take': take.name, 'frame': frame,'blenderFrame':blender_frame}

def encode(frames, dest, count, spans=None):
    ffmpeg = shutil.which('ffmpeg') or str(Path.home()/'.local/bin/ffmpeg')
    cmd = [ffmpeg, '-nostdin', '-hide_banner', '-loglevel', 'error', '-y']
    subprocess.run(cmd + ['-framerate',str(FPS),'-start_number','1','-i',str(frames/'frame-%04d.png'),
                           '-frames:v',str(count),'-c:v','libx264','-preset','fast','-crf','17',
                           '-pix_fmt','yuv420p','-movflags','+faststart',str(dest/'preview.mp4')],check=True)
    (dest/'thumbs').mkdir(exist_ok=True)
    shots=[]
    index=0
    for number,(first,last) in enumerate(spans or [(1,count)],1):
        end=index+last-first
        middle=1+(index+end)//2
        subprocess.run(cmd+['-i',str(frames/f'frame-{middle:04d}.png'),'-vf','scale=320:180',
                            '-frames:v','1',str(dest/f'thumbs/{number:02d}.jpg')],check=True)
        shots.append(dict(id=number,title='Над кронами',location='Лесная долина',camera=CAMERA,
                          start=index,end=end,sourceStart=first,projectTitle='Истребитель над лесом'))
        index=end+1
    (dest/'shots.json').write_text(json.dumps(shots, ensure_ascii=False, indent=2))

def recorded_frames(src):
    manifest=src.with_name('frames.json')
    if manifest.is_file():
        return json.loads(manifest.read_text())
    # Already-open Blender windows may still run the publisher from before frame manifests.
    with tempfile.TemporaryDirectory() as tmp:
        recovered=Path(tmp)/'frames.json'
        subprocess.run([BLENDER,'-b',str(src),'--python-exit-code','1','-P',
                        str(ROOT/'tools/legacy_take_frames.py'),'--',str(recovered)],
                       check=True,stdout=sys.stderr)
        selected=json.loads(recovered.read_text())
    if not selected:
        raise ValueError('Сцена сохранена. Старое окно Blender не указало границы дубля, по ключам их определить не удалось.')
    return selected

def publish_take(snapshot):
    if not re.fullmatch('[0-9a-f]{32}',snapshot):
        raise ValueError('Неизвестный дубль')
    src = TAKES/snapshot/'snapshot.blend'
    if not src.is_file():
        raise ValueError('Сначала сохраните дубль в Blender')
    selected=recorded_frames(src)
    if (not isinstance(selected,list) or not selected
            or any(type(n)!=int or n<1 for n in selected) or selected!=sorted(set(selected))):
        raise ValueError('Некорректный список отснятых кадров')
    spans=[]
    for n in selected:
        if spans and spans[-1][1]+1==n: spans[-1][1]=n
        else: spans.append([n,n])
    frame_spec=','.join(str(a) if a==b else f'{a}..{b}' for a,b in spans)
    with tempfile.TemporaryDirectory(dir=RENDERS,prefix='.render-') as tmp:
        stage=Path(tmp)/'revision'
        stage.mkdir()
        shutil.copy2(src, stage/'scene.blend')
        frames=Path(tmp)/'frames'
        frames.mkdir()
        subprocess.run([BLENDER,'-b',str(stage/'scene.blend'),'-o',str(frames/'frame-'),
                        '-F','PNG','-f',frame_spec],check=True,stdout=sys.stderr)
        sequence=Path(tmp)/'sequence'
        sequence.mkdir()
        for index,source in enumerate(selected,1):
            (frames/f'frame-{source:04d}.png').rename(sequence/f'frame-{index:04d}.png')
        print('FLIGHT_ENCODING_MP4',file=sys.stderr,flush=True)
        encode(sequence,stage,len(selected),spans)
        n=max((int(v[1:]) for v in versions()), default=0)+1
        while True:
            dest=RENDERS/f'v{n:03d}'
            if not dest.exists():
                try:
                    stage.rename(dest)
                    return {'version':dest.name}
                except OSError:
                    if not dest.exists(): raise
            n+=1

def read_notes():
    p=ROOT/'notes.json'
    return json.loads(p.read_text()) if p.is_file() else []

def spec(name,desc,props):
    return dict(name=name,description=desc,inputSchema=dict(type='object',properties=props,
                required=list(props),additionalProperties=False))

TOOLS = [
    spec('open_camera','Open a working copy in Blender at a one-based frame.',
         {'version':{'type':'string'},'frame':{'type':'integer'}}),
    spec('publish_take','Render a saved snapshot as a new review revision.',{'snapshot':{'type':'string'}}),
    spec('read_notes','Read saved frame-specific editing notes.',{}),
    spec('list_versions','List finished animatic revisions.',{})]
CALLS = dict(open_camera=open_camera,publish_take=publish_take,read_notes=read_notes,list_versions=versions)

def dispatch(req):
    method=req['method']
    if method=='initialize':
        return dict(protocolVersion='2025-06-18', capabilities={'tools':{}},
                    serverInfo={'name':'forest-flight-blender','version':'1.0'})
    if method=='tools/list': return {'tools':TOOLS}
    if method=='ping': return {}
    if method=='tools/call':
        try:
            value=CALLS[req['params']['name']](**req['params'].get('arguments',{}))
            return {'content':[{'type':'text','text':json.dumps(value,ensure_ascii=False)}]}
        except Exception as exc:
            return {'isError':True,'content':[{'type':'text','text':str(exc)}]}
    raise ValueError('Неизвестный метод MCP')

def client(name, args):
    with subprocess.Popen([sys.executable,__file__],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                          text=True) as proc:
        def send(method,params,seq=None):
            msg=dict(jsonrpc='2.0',method=method,params=params)
            if seq is not None: msg['id']=seq
            proc.stdin.write(json.dumps(msg)+'\n')
            proc.stdin.flush()
            if seq is not None: return json.loads(proc.stdout.readline())['result']
        try:
            send('initialize',dict(protocolVersion='2025-06-18',capabilities={},clientInfo=dict(name='montage',version='1')),1)
            send('notifications/initialized',{})
            reply=send('tools/call',dict(name=name,arguments=args),2)
            msg=reply['content'][0]['text']
            if reply.get('isError'): raise RuntimeError(msg)
            return json.loads(msg)
        finally:
            proc.stdin.close()

if __name__=='__main__':
    if len(sys.argv)>1:
        print(json.dumps(client(sys.argv[1],json.loads(sys.argv[2])),ensure_ascii=False))
    else:
        for line in sys.stdin:
            req={}
            try:
                req=json.loads(line)
                if 'id' not in req: continue
                reply={'result':dispatch(req)}
            except Exception as exc:
                reply={'error':{'code':-32602,'message':str(exc)}}
            print(json.dumps({'jsonrpc':'2.0','id':req.get('id'),**reply}),flush=True)
