"""Live camera controls inside Blender. Loaded only for the chosen working take."""
import bpy
import ctypes
import json
import math
import re
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4
from mathutils import Vector

ROOT = Path(__file__).resolve().parent
AIRCRAFT = 'Истребитель · движение'
INTERVAL = 1 / 60
TRANSLATION_PEAK_GAIN = 3.0
SAVED_FRAME = re.compile(rb"\| Saved: .*?/frames/frame-(\d+)\.png")

class Pad(ctypes.Structure):
    _fields_ = [(n, ctypes.c_float) for n in ('x','y','rx','ry','down','up')] + [
        (n, ctypes.c_int) for n in ('slow','key','record','active','restart')]

def curve(x, y, deadzone, power, peak_gain=1.0):
    radius = math.hypot(x, y)
    if radius <= deadzone: return 0., 0.
    travel = min(radius, 1.)
    gain = ((travel - deadzone) / (1. - deadzone)) ** power / radius
    if peak_gain != 1.0:
        # Keep the first half of physical travel available for fine positioning.
        upper_half = max(0., 2. * travel - 1.)
        gain *= 1. + (peak_gain - 1.) * upper_half ** 2
    return x * gain, y * gain

def fly(camera, pad, seconds, settings):
    x, y = curve(pad.x, pad.y, settings.flight_deadzone, settings.flight_curve, TRANSLATION_PEAK_GAIN)
    pan, tilt = curve(pad.rx, pad.ry, settings.flight_deadzone, settings.flight_curve)
    lift, _ = curve(pad.up-pad.down, 0, .035, settings.flight_curve, TRANSLATION_PEAK_GAIN)
    if not any((x,y,pan,tilt,lift)): return
    dt = seconds * (.22 if pad.slow else 1.)
    # Blender cameras face local -Z with +Y up. Use horizontal forward to keep altitude.
    direction = camera.rotation_euler.to_quaternion() @ Vector((0,0,-1))
    yaw = math.atan2(direction.x, direction.y) + pan*dt*settings.flight_turn
    pitch = math.asin(max(-1.,min(1.,direction.z))) + tilt*dt*settings.flight_turn
    if pan or tilt:
        pitch=max(math.radians(-85),min(math.radians(85),pitch))
        look=Vector((math.sin(yaw)*math.cos(pitch), math.cos(yaw)*math.cos(pitch),math.sin(pitch)))
        camera.rotation_euler=look.to_track_quat('-Z','Y').to_euler('XYZ',camera.rotation_euler)
    forward=Vector((math.sin(yaw),math.cos(yaw),0))
    right=Vector((math.cos(yaw),-math.sin(yaw),0))
    camera.location += (right*x + forward*y + Vector((0,0,lift))) * (dt*settings.flight_speed)

def key_pose(scene):
    for prop in ('location','rotation_euler'):
        scene.camera.keyframe_insert(data_path=prop,frame=scene.frame_current,group='Камера')

def pose(camera):
    return (*camera.location, *camera.rotation_euler)

def commit_samples(scene, first, samples):
    # Isolate a punch-in from both neighbouring frames, including sparse base animation.
    last=first+len(samples)-1
    anim=scene.camera.animation_data
    bag=anim.action.layers[0].strips[0].channelbag(anim.action_slot)
    for curve in bag.fcurves:
        if curve.data_path not in ('location','rotation_euler'): continue
        column=curve.array_index + (3 if curve.data_path=='rotation_euler' else 0)
        points=curve.keyframe_points
        guards=[(f,curve.evaluate(f)) for f in (first-1,last+1) if scene.frame_start<=f<=scene.frame_end]
        for i in range(len(points)-1,-1,-1):
            if first<=points[i].co.x<=last: points.remove(points[i],fast=True)
        for frame,value in guards:
            points.insert(frame,value,options={'FAST'})
        for offset,sample in enumerate(samples):
            point=points.insert(first+offset,sample[column],options={'FAST'})
            point.interpolation='LINEAR'
        curve.update()

class Flight:
    def __init__(self):
        self.reader=ctypes.CDLL(str(ROOT/'native/controller.dylib')).flight_read_v2
        self.reader.argtypes=[ctypes.POINTER(Pad)]
        self.reader.restype=ctypes.c_int
        self.connected=False
        self.buttons=None
        self.recording=False
        self.recorded_frames=set()
        self.last=time.monotonic()
        self.frame=None
        self.notice=''
        self.job=None
        self.frames_done=0
        self.encoding=False
        self.render_result=''
        self.takefile=Path(bpy.data.filepath)
        anim=bpy.context.scene.camera.animation_data
        self.start_action=anim.action.copy()
        self.start_action.use_fake_user=False
        self.start_slot=anim.action_slot.identifier

    def restart(self,scene):
        if bpy.context.screen and bpy.context.screen.is_animation_playing:
            bpy.ops.screen.animation_cancel(restore_frame=False)
        # Drop pending samples as well as keys committed by earlier attempts.
        self.recording=False
        self.samples=[]
        self.recorded_frames.clear()
        self.frame=None
        anim=scene.camera.animation_data
        previous=anim.action
        anim.action=self.start_action.copy()
        anim.action_slot=anim.action.slots[self.start_slot]
        if previous and previous.users==0:
            bpy.data.actions.remove(previous)
        scene.frame_set(scene.frame_start)
        if scene.flight_end<=scene.frame_start:
            scene.flight_end=scene.frame_end
        self.notice='Кадр 1 · нажмите □ для записи'

    def toggle(self,scene):
        if self.recording:
            self.recording=False
            frame=scene.frame_current
            commit_samples(scene,self.first,self.samples)
            self.recorded_frames.update(range(self.first,self.first+len(self.samples)))
            scene.frame_set(frame)
            self.notice=f'Дубль записан по кадр {self.first+len(self.samples)-1}'
            return
        self.end=min(scene.frame_end,scene.flight_end)
        if scene.frame_current >= self.end:
            self.notice='Для записи выберите кадр раньше конца участка'
            return
        self.first=self.frame=scene.frame_current
        self.position=float(self.first)
        self.samples=[pose(scene.camera)]
        self.last=time.monotonic()
        self.recording=True
        self.notice=''

    def record_step(self,scene,pad,seconds):
        cam=scene.camera
        old=pose(cam)
        pos,rot=cam.location.copy(),cam.rotation_euler.copy()
        aircraft=scene.objects.get(AIRCRAFT)
        follow=scene.flight_follow and aircraft is not None
        if follow: previous=aircraft.matrix_world.translation.copy()
        fps=scene.render.fps/scene.render.fps_base
        target=min(float(self.end),self.position+seconds*fps)
        if target<=self.position: return
        self.frame=int(target)
        scene.frame_set(self.frame,subframe=target-self.frame)
        if follow: pos+=aircraft.matrix_world.translation-previous
        cam.location,cam.rotation_euler=pos,rot
        fly(cam,pad,(target-self.position)/fps,scene)
        new=pose(cam)
        # Interpolate any output frames crossed between two live input samples.
        for frame in range(self.first+len(self.samples),self.frame+1):
            mix=(frame-self.position)/(target-self.position)
            self.samples.append(tuple(a+(b-a)*mix for a,b in zip(old,new)))
        self.position=target
        if self.frame>=self.end: self.toggle(scene)

    def poll(self):
        scene=bpy.context.scene
        now=time.monotonic()
        elapsed=now-self.last
        self.last=now
        pad=Pad()
        connected=bool(self.reader(ctypes.byref(pad)))
        screen=bpy.context.screen
        prev=self.buttons
        focused=connected and pad.active and screen
        self.buttons=(pad.key,pad.record,pad.restart) if focused else None
        restarted=focused and prev and pad.restart and not prev[2]
        if restarted:
            self.restart(scene)
        live=focused and not screen.is_animation_playing
        if not live:
            if self.recording: self.toggle(scene)
        elif not restarted:
            if prev and pad.record and not prev[1]:
                self.toggle(scene)
                elapsed=0.
            if self.recording:
                if scene.frame_current != self.frame:
                    self.toggle(scene)
                else:
                    self.record_step(scene,pad,elapsed)
            else:
                fly(scene.camera,pad,min(elapsed,.07),scene)
                if prev and pad.key and not prev[0]:
                    key_pose(scene)
                    self.notice=f'Ключ сохранён · кадр {scene.frame_current}'
        if self.job and now>=self.next_progress_check:
            self.update_render_progress()
            self.next_progress_check=now+.25
        self.connected=connected
        # Status labels must also update when the pad connects without moving the camera.
        status=(connected,self.recording,self.notice,bool(self.job),self.frames_done,self.encoding,self.render_result)
        if status!=getattr(self,'status',None):
            self.status=status
            if screen:
                for area in screen.areas:
                    if area.type=='VIEW_3D': area.tag_redraw()
        return INTERVAL

    def update_render_progress(self):
        if self.job.poll() is not None:
            stdout,_=self.job.communicate()
            if self.job.returncode:
                self.render_result='Ошибка рендера · см. render.log'
            else:
                self.render_result='Готово · версия '+json.loads(stdout)['version'].removeprefix('v')
            self.job=None
            return
        # Consume only complete, newly written lines from this snapshot's own log.
        with self.log_path.open('rb') as log:
            log.seek(self.log_offset)
            for line in log:
                if not line.endswith(b'\n'):
                    break
                self.log_offset+=len(line)
                if line.rstrip()==b'FLIGHT_ENCODING_MP4':
                    self.encoding=True
                else:
                    match=SAVED_FRAME.search(line)
                    if match:
                        self.frames_done=self.output_positions.get(int(match[1]),self.frames_done)

    def publish(self):
        if self.job: return
        if self.recording: self.toggle(bpy.context.scene)
        selected=sorted(self.recorded_frames)
        if not selected:
            raise ValueError('Сначала запишите участок кнопкой □')
        # Save the live working copy and render a separate immutable snapshot.
        bpy_result=bpy.ops.wm.save_as_mainfile(filepath=str(self.takefile))
        if 'FINISHED' not in bpy_result: raise RuntimeError('Не удалось сохранить сцену')
        snapshot=uuid4().hex
        dest=ROOT/'takes'/snapshot
        dest.mkdir(parents=True)
        import shutil
        shutil.copy2(self.takefile,dest/'snapshot.blend')
        (dest/'frames.json').write_text(json.dumps(selected))
        self.log_path=dest/'render.log'
        with self.log_path.open('w') as log:
            self.job=subprocess.Popen(['/usr/bin/python3','-B',str(ROOT/'blender_mcp.py'),'publish_take',
                                   json.dumps({'snapshot':snapshot})],stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE,stderr=log,text=True,start_new_session=True)
        self.frames_total=len(selected)
        self.output_positions={source:i for i,source in enumerate(selected,1)}
        self.frames_done=0
        self.encoding=False
        self.log_offset=0
        self.next_progress_check=0.
        self.render_result=''
        self.notice=''

class FLIGHT_OT_input(bpy.types.Operator):
    bl_idname='flight.read_input'
    bl_label='Опрос контроллера'
    def invoke(self,ctx,event):
        self.timer=ctx.window_manager.event_timer_add(INTERVAL,window=ctx.window)
        ctx.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}
    def modal(self,ctx,event):
        if event.type=='TIMER' and time.monotonic()-flight.last>=INTERVAL*.45:
            flight.poll()
        return {'PASS_THROUGH'}
    def cancel(self,ctx):
        ctx.window_manager.event_timer_remove(self.timer)

class FLIGHT_OT_key(bpy.types.Operator):
    bl_idname='flight.key_pose'
    bl_label='Поставить ключ  ×'
    bl_options={'UNDO'}
    def execute(self,ctx):
        key_pose(ctx.scene)
        flight.notice=f'Ключ сохранён · кадр {ctx.scene.frame_current}'
        return {'FINISHED'}

class FLIGHT_OT_record(bpy.types.Operator):
    bl_idname='flight.record'
    bl_label='Записать участок'
    def execute(self,ctx):
        if flight.connected: flight.toggle(ctx.scene)
        return {'FINISHED'}

class FLIGHT_OT_publish(bpy.types.Operator):
    bl_idname='flight.publish'
    bl_label='Сохранить дубль в монтажную'
    def execute(self,ctx):
        try: flight.publish()
        except Exception as exc:
            self.report({'ERROR'},str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}

class FLIGHT_OT_restart(bpy.types.Operator):
    bl_idname='flight.restart'
    bl_label='Вернуть камеру на старт  △'
    bl_description='Сбросить текущий дубль и вернуться на первый кадр. Для записи нажмите □'
    @classmethod
    def poll(cls,ctx):
        return flight.connected
    def execute(self,ctx):
        flight.restart(ctx.scene)
        return {'FINISHED'}

class FLIGHT_PT_controls(bpy.types.Panel):
    bl_idname='FLIGHT_PT_controls'
    bl_label='Камера'
    bl_space_type='VIEW_3D'
    bl_region_type='UI'
    bl_category='Полёт'
    def draw(self,ctx):
        layout=self.layout
        scene=ctx.scene
        layout.label(text='DualSense подключён' if flight.connected else 'Ожидаю DualSense…',
                     icon='LINKED' if flight.connected else 'UNLINKED')
        layout.prop(scene,'flight_speed')
        layout.prop(scene,'flight_turn')
        layout.prop(scene,'flight_deadzone')
        layout.prop(scene,'flight_curve')
        layout.separator()
        layout.prop(scene,'flight_follow')
        layout.prop(scene,'flight_end')
        row=layout.row()
        row.enabled=flight.connected
        row.operator('flight.record',text='Остановить  □' if flight.recording else 'Записать участок  □',icon='REC')
        layout.operator('flight.restart',icon='REW')
        layout.operator('flight.key_pose',icon='KEY_HLT')
        row=layout.row()
        row.enabled=not flight.job and bool(flight.recording or flight.recorded_frames)
        row.operator('flight.publish',icon='RENDER_ANIMATION')
        if flight.job:
            if flight.encoding:
                layout.label(text='Собираю MP4…',icon='FILE_MOVIE')
            else:
                ratio=flight.frames_done/flight.frames_total
                layout.progress(factor=ratio,type='BAR',text=f'Рендер {100*flight.frames_done//flight.frames_total}%')
                layout.label(text=f'Готово {flight.frames_done} из {flight.frames_total} кадров')
        elif flight.render_result:
            layout.label(text=flight.render_result)
        if flight.notice: layout.label(text=flight.notice)
        layout.separator()
        layout.label(text='Левый стик · движение')
        layout.label(text='Правый стик · взгляд')
        layout.label(text='R2 / L2 · вверх / вниз')
        layout.label(text='L1 · точный ход')

def start(frame):
    global flight
    scene=bpy.context.scene
    flight=Flight()
    for cls in (FLIGHT_OT_input,FLIGHT_OT_key,FLIGHT_OT_record,FLIGHT_OT_restart,FLIGHT_OT_publish,FLIGHT_PT_controls):
        bpy.utils.register_class(cls)
    S=bpy.types.Scene
    S.flight_speed=bpy.props.FloatProperty(name='Базовая скорость, м/с',default=16,min=.1,max=150,
        description='Полный ход левого стика или курка даёт тройную базовую скорость')
    S.flight_turn=bpy.props.FloatProperty(name='Поворот в секунду',subtype='ANGLE',default=math.radians(85),min=.01,max=math.tau)
    S.flight_deadzone=bpy.props.FloatProperty(name='Мёртвая зона',default=.09,min=0,max=.4)
    S.flight_curve=bpy.props.FloatProperty(name='Кривая отклика',default=1.65,min=1,max=3)
    S.flight_end=bpy.props.IntProperty(name='Писать до кадра',default=scene.frame_end,min=1,max=scene.frame_end)
    S.flight_follow=bpy.props.BoolProperty(name='Следовать за самолётом',default=True)
    scene.frame_set(max(scene.frame_start,min(frame,scene.frame_end)))
    for area in bpy.context.screen.areas:
        if area.type=='VIEW_3D':
            area.spaces.active.show_region_ui=True
            area.spaces.active.region_3d.view_perspective='CAMERA'
    def select_tab():
        for area in bpy.context.screen.areas:
            if area.type=='VIEW_3D':
                region=next((r for r in area.regions if r.type=='UI'),None)
                if region:
                    try: region.active_panel_category='Полёт'
                    except RuntimeError: pass
        return None
    bpy.app.timers.register(select_tab,first_interval=.55)
    if not bpy.app.background:
        bpy.ops.flight.read_input('INVOKE_DEFAULT')

if __name__=='__main__':
    start(int(sys.argv[sys.argv.index('--')+1]) if '--' in sys.argv else 1)
