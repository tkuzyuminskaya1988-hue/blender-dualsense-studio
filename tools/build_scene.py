"""Build the self-contained grey flying-camera animatic, in metres."""
import bpy
import math
import sys
from pathlib import Path
from mathutils import Vector

out = Path(sys.argv[-1])
sys.path.insert(0,str(Path(__file__).resolve().parent))
from forest_world import build_world, ground_z, FLIGHT_METRES_PER_SECOND
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.name = 'Над кронами'
scene.frame_end = 24 * 60
scene.sync_mode = 'FRAME_DROP'
scene.display.viewport_aa = 'OFF'
scene.render.fps = 24
scene.render.resolution_x = 960
scene.render.resolution_y = 540
scene.render.resolution_percentage = 100
scene.render.engine = 'BLENDER_WORKBENCH'
scene.display.render_aa = 'FXAA'
scene.view_settings.view_transform = 'Standard'

def material(name, rgb):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*rgb, 1)
    return mat

def mesh(name, verts, faces, mat, parent=None):
    data = bpy.data.meshes.new(name)
    data.from_pydata(verts, [], faces)
    data.materials.append(mat)
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    obj.parent = parent
    return obj

sky = (.70, .77, .82)
scene.world = bpy.data.worlds.new('Серебристая дымка')
scene.world.color = sky
def shade(sh):
    sh.light = 'STUDIO'
    sh.studio_light = 'paint.sl'
    sh.color_type = 'MATERIAL'
    sh.background_type = 'WORLD'
    sh.show_shadows = True
    sh.show_cavity = False
    sh.cavity_type = 'WORLD'
    sh.cavity_ridge_factor = .65
    sh.cavity_valley_factor = .8
    sh.show_specular_highlight = True
shade(scene.display.shading)

air = bpy.data.objects.new('Истребитель · движение',None)
scene.collection.objects.link(air)
alloy=material('Сатинированный сплав',(.57,.62,.65))
edge=material('Кромки крыла',(.28,.32,.34))
dark=material('Графит',(.063,.082,.095))
glass=material('Фонарь кабины',(.085,.16,.19))
def loft(name, sections, mat, x=0, smooth=True):
    v,f=[],[]
    count=16
    for j,(y,w,h,z) in enumerate(sections):
        for i in range(count):
            a=math.tau*i/count
            v.append((x+w*math.cos(a),y,z+h*math.sin(a)))
            if j:
                k=(j-1)*count+i
                nxt=(j-1)*count+(i+1)%count
                f.append((k,k+count,nxt+count,nxt))
    f += [tuple(range(count)),tuple(range(len(v)-1,len(v)-count-1,-1))]
    obj=mesh(name,v,f,mat,air)
    for p in obj.data.polygons: p.use_smooth=smooth and len(p.vertices)==4
    return obj

loft('Фюзеляж',[(-5.5,.82,.43,.05),(-3.8,1.12,.76,.06),(-1,1.22,.8,.03),(1.65,.94,.72,.04),(3.55,.61,.54,.02),(5,.32,.31,-.04),(6.6,.025,.035,-.14)],alloy)
loft('Остекление',[(-.55,.08,.13,.71),(.37,.58,.55,.7),(1.7,.63,.64,.68),(2.65,.46,.4,.63),(3.6,.045,.06,.53)],glass)
loft('Переплёт фонаря',[(1.54,.641,.645,.68),(1.64,.642,.65,.68)],edge)
def foil(name, points, thickness, mat):
    v=[(x,y,z+dz) for dz in [-thickness/2,thickness/2] for x,y,z in points]
    n=len(points)
    f=[tuple(reversed(range(n))),tuple(range(n,n*2))]
    f += [(j,(j+1)%n,(j+1)%n+n,j+n) for j in range(n)]
    mesh(name,v,f,mat,air)

for side in [-1,1]:
    def surface(name,coords,thick,mat):
        pts=[(x*side,y,z) for x,y,z in coords]
        foil(name,pts if side==1 else pts[::-1],thick,mat)
    surface('Стреловидное крыло',[(.6,-3.2,.04),(4.95,-3.5,-.10),(5.25,-2.82,-.08),(1.08,1.48,.16),(.63,2.45,.25)],.14,alloy)
    surface('Элерон',[(2.25,-3.23,.125),(4.84,-3.42,-.016),(4.92,-3.15,-.009),(2.7,-2.88,.13)],.035,edge)
    surface('Стабилизатор',[(.52,-5.13,.13),(2.8,-5.83,.00),(3.15,-5.22,.00),(.88,-3.56,.22)],.1,alloy)
    surface('Киль',[(.73,-5.16,.44),(1.4,-5.18,2.42),(1.45,-4.54,2.75),(.74,-2.55,.56)],.14,edge)
    loft('Гондола двигателя',[(-5.58,.43,.43,.0),(-4.1,.55,.53,.02),(-1.5,.61,.57,-.06),(1.2,.46,.42,-.10)],edge,x=.68*side)
    loft('Сопло',[(-5.74,.39,.37,0),(-5.51,.438,.428,0)],dark,x=.68*side)

cam_data=bpy.data.cameras.new('Объектив 38 мм')
cam=bpy.data.objects.new('Камера сопровождения',cam_data)
scene.collection.objects.link(cam)
scene.camera=cam
cam.data.lens=38
cam.data.clip_end=12000
cam.data.clip_start=.25
scene.unit_settings.system='METRIC'
build_world(scene,cam,material,mesh)
# Sample the chase motion, leaving the camera independent of the aircraft rig.
for frame in [*range(1,scene.frame_end,8), scene.frame_end]:
    t=(frame-1)/144
    seconds=(frame-1)/scene.render.fps
    y=FLIGHT_METRES_PER_SECOND*seconds
    x=23*math.sin(seconds*.21)+12*math.sin(seconds*.39)
    z=ground_z(x,y)+18+1.15*math.sin(t*math.pi*1.6)
    air.location=(x,y,z)
    air.rotation_euler=(.035*math.cos(4*t),.22*math.sin(6*t-.8),-math.atan2(4.83*math.cos(seconds*.21)+4.68*math.cos(seconds*.39),FLIGHT_METRES_PER_SECOND))
    air.keyframe_insert(data_path='location',frame=frame)
    air.keyframe_insert(data_path='rotation_euler',frame=frame)
    cam.location=(x+8.4+2.4*math.cos(t*1.3),y-17.6+1.1*math.sin(t*.7),z+3.5+math.sin(t*1.1))
    direction=Vector((x-.5,y+1.3,z+.4))-cam.location
    cam.rotation_euler=direction.to_track_quat('-Z','Y').to_euler()
    cam.keyframe_insert(data_path='location',frame=frame)
    cam.keyframe_insert(data_path='rotation_euler',frame=frame)
# Explicit interpolation also applies in background builds with factory settings.
for animated in (air,cam):
    anim=animated.animation_data
    curves=anim.action.layers[0].strips[0].channelbag(anim.action_slot).fcurves
    for curve in curves:
        for key in curve.keyframe_points:
            key.interpolation='LINEAR'
        curve.update()
scene.frame_set(1)
for screen in bpy.data.screens:
    for area in screen.areas:
        if area.type=='VIEW_3D':
            space=area.spaces.active
            space.region_3d.view_perspective='CAMERA'
            space.region_3d.view_camera_zoom=5
            space.overlay.show_overlays=False
            space.clip_end=12000
            space.clip_start=.25
            space.shading.type='SOLID'
            shade(space.shading)
            space.shading.show_shadows=False
            space.shading.show_object_outline=False
scene.render.filepath='//frames/frame-'
bpy.context.preferences.filepaths.save_version = 0
bpy.ops.wm.save_as_mainfile(filepath=str(out.resolve()),compress=True)
