"""A fixed landscape with camera-dependent tree detail for the forest animatic."""
import math
import random

import bpy
from mathutils import Matrix

TILE = 256
FLIGHT_METRES_PER_SECOND = 150.0
ROUTE_LENGTH = 60 * FLIGHT_METRES_PER_SECOND
X_TILES, Y_TILES = 128, 160


def elevation(x, y):
    # Low rolling ground along the shot. Fixed ridges surround the entire route.
    distance = math.hypot(x, max(0, -y, y - ROUTE_LENGTH))
    rise = min(1., max(0., (distance-1150)/4200))
    hills = (360 + 180*math.sin(x*.0014 + y*.00077)
            + 105*math.cos(y*.0031 - x*.0009) + 55*math.sin(x*.0049 + y*.0033))
    return (11*math.sin(y*.0025+x*.0013) + 6*math.cos(x*.0029-y*.0015)
            + rise*rise*(3-2*rise)*hills)


def ground_z(x, y):
    """Height on the same planar triangle supporting the ground and tree roots."""
    left, bottom = math.floor(x/TILE)*TILE, math.floor(y/TILE)*TILE
    u, v = (x-left)/TILE, (y-bottom)/TILE
    direction = 1
    if u+v>1:
        left += TILE
        bottom += TILE
        u,v,direction = 1-u,1-v,-1
    z = elevation(left,bottom)
    return z + u*(elevation(left+direction*TILE,bottom)-z) + v*(elevation(left,bottom+direction*TILE)-z)


def template(collection, name, trees, mats, tiers, sides):
    verts, faces, colours = [], [], []
    for x,y,h,w,angle,colour in trees:
        for lower,width,top in tiers:
            base=len(verts)
            for j in range(sides):
                a=angle + math.tau*j/sides
                radius=w*width*(.82 if sides>=8 and j%2 else 1)
                verts.append((x+radius*math.cos(a),y+radius*math.sin(a),h*lower))
            verts.append((x+.12,y,h*top))
            faces.extend((base+j,base+(j+1)%sides,base+sides) for j in range(sides))
            colours.extend([colour]*sides)
    data=bpy.data.meshes.new(name)
    data.from_pydata(verts,[],faces)
    for mat in mats: data.materials.append(mat)
    data.polygons.foreach_set('material_index',colours)
    collection.objects.link(bpy.data.objects.new(name,data))


def tree_library(material):
    palettes = [material(f'Хвоя {i+1}',(v*.82,v*1.1,v*1.02)) for i,v in enumerate((.062,.092,.124,.155))]
    collections = [bpy.data.collections.new(label) for label in
                   ('Ближние кроны','Силуэты для съёмки','Дальний лес')]
    for seed in range(5):
        rng=random.Random(401+seed)
        trees=[]
        cells=44
        for row in range(cells):
            for col in range(cells-row):
                x=(col+rng.random())/cells
                y=(row+rng.random())/cells
                if x+y>1: x,y=1-y,1-x
                size = 1+.12*math.sin(x*13+seed)*math.cos(y*8)
                trees.append((x*TILE,y*TILE,rng.uniform(5.3,11.5)*size,
                              rng.uniform(2.25,3.9)*size,rng.uniform(0,math.tau),rng.randrange(4)))
        for collection,tiers,sides in zip(collections,
                (((.02,1,.69),(.28,.76,.88),(.56,.48,1)),((.02,1,1),),((.02,1,1),)),(8,5,3)):
            template(collection,f'{collection.name} {seed}',trees,palettes,tiers,sides)
    return collections


def forest_nodes(obj, camera, collections):
    group=bpy.data.node_groups.new('Лес вокруг съёмочной камеры','GeometryNodeTree')
    for io in ('INPUT','OUTPUT'):
        group.interface.new_socket(name='Geometry',in_out=io,socket_type='NodeSocketGeometry')
    node=group.nodes.new
    link=group.links.new
    points=node('NodeGroupInput').outputs['Geometry']
    position=node('GeometryNodeInputPosition').outputs['Position']
    camera_info=node('GeometryNodeObjectInfo')
    camera_info.inputs['Object'].default_value=camera
    d=node('ShaderNodeVectorMath')
    d.operation='DISTANCE'
    for i,location in enumerate((position,camera_info.outputs['Location'])):
        flat=node('ShaderNodeVectorMath')
        flat.operation='MULTIPLY'
        flat.inputs[1].default_value=(1,1,0)
        link(location,flat.inputs[0])
        link(flat.outputs[0],d.inputs[i])
    def attribute(kind,name):
        attr=node('GeometryNodeInputNamedAttribute')
        attr.data_type=kind
        attr.inputs['Name'].default_value=name
        return attr.outputs['Attribute']
    def nearer(radius):
        cmp=node('ShaderNodeMath')
        cmp.operation='LESS_THAN'
        link(d.outputs['Value'],cmp.inputs[0])
        cmp.inputs[1].default_value=radius
        return cmp.outputs[0]
    # Partition before instancing, sharing the exact same tree layout across levels.
    remaining=points
    join=node('GeometryNodeJoinGeometry')
    style=attribute('INT','stand')
    basis=attribute('FLOAT4X4','slope_basis')
    for idx,radius in enumerate((340,800,2150)):
        split=node('GeometryNodeSeparateGeometry')
        split.domain='POINT'
        link(remaining,split.inputs['Geometry'])
        link(nearer(radius),split.inputs['Selection'])
        remaining=split.outputs['Inverted']
        def sources(coll):
            info=node('GeometryNodeCollectionInfo')
            info.inputs['Collection'].default_value=coll
            info.inputs['Separate Children'].default_value=True
            return info.outputs['Instances']
        source=sources(collections[idx])
        if idx==0:
            switch=node('GeometryNodeSwitch')
            switch.input_type='GEOMETRY'
            link(node('GeometryNodeIsViewport').outputs[0],switch.inputs['Switch'])
            link(source,switch.inputs['False'])
            link(sources(collections[1]),switch.inputs['True'])
            source=switch.outputs[0]
        scatter=node('GeometryNodeInstanceOnPoints')
        link(split.outputs['Selection'],scatter.inputs['Points'])
        link(source,scatter.inputs['Instance'])
        scatter.inputs['Pick Instance'].default_value=True
        link(style,scatter.inputs['Instance Index'])
        align=node('GeometryNodeSetInstanceTransform')
        link(scatter.outputs['Instances'],align.inputs['Instances'])
        transform=basis
        if idx==2:
            # Distant silhouettes disappear into the continuous canopy over a kilometre.
            fade=node('ShaderNodeMapRange')
            fade.interpolation_type='SMOOTHERSTEP'
            link(d.outputs['Value'],fade.inputs['Value'])
            for name,value in [('From Min',950),('From Max',2090),('To Min',1),('To Max',.08)]:
                fade.inputs[name].default_value=value
            scale=node('ShaderNodeCombineXYZ')
            scale.inputs['X'].default_value=scale.inputs['Y'].default_value=1
            link(fade.outputs[0],scale.inputs['Z'])
            local=node('FunctionNodeCombineTransform')
            link(scale.outputs[0],local.inputs['Scale'])
            product=node('FunctionNodeMatrixMultiply')
            link(basis,product.inputs[0])
            link(local.outputs[0],product.inputs[1])
            transform=product.outputs[0]
        link(transform,align.inputs['Transform'])
        link(align.outputs['Instances'],join.inputs['Geometry'])
    link(join.outputs['Geometry'],node('NodeGroupOutput').inputs['Geometry'])
    obj.modifiers.new('Детальность по расстоянию','NODES').node_group=group


def canopy_surface(material,mesh):
    # One watertight surface covers the map, including the gaps between distant crowns.
    def axis(start,stop,near_low,near_high):
        return [*range(start,near_low,128),*range(near_low,near_high,32),*range(near_high,stop+1,128)]
    xs=axis(-X_TILES*TILE//2,X_TILES*TILE//2,-3584,3584)
    origin=(round(ROUTE_LENGTH/(2*TILE))-Y_TILES//2)*TILE
    ys=axis(origin,origin+Y_TILES*TILE,-3072,12288)
    vertices,faces,tones=[],[],[]
    for j,y in enumerate(ys):
        for i,x in enumerate(xs):
            variation=(.5*math.sin(x*.017+y*.011)+.28*math.cos(x*.049-y*.024)+.22*math.sin(x*.003-y*.008))
            z=ground_z(x,y)+1.7+.65*variation
            vertices.append((x,y,z))
            if i and j:
                k=len(vertices)-1
                w=len(xs)
                faces.append((k-w-1,k-w,k,k-1))
                distance=math.hypot(x,max(0.,-y,y-ROUTE_LENGTH))
                haze=max(0.,min(1.,(distance-1000)/6200))
                tone=max(0.,min(1.,.095+.065*variation+.83*haze))
                tones.append(round(tone*63))
    palette=[]
    for i in range(64):
        t=i/63
        colour=(.073+.43*t,.104+.45*t,.10+.47*t)
        palette.append(material(f'Лес в дымке {i+1}',colour))
    obj=mesh('Сплошной лесной покров и горы',vertices,faces,palette[0])
    for mat in palette[1:]: obj.data.materials.append(mat)
    obj.data.polygons.foreach_set('material_index',tones)
    obj.data.polygons.foreach_set('use_smooth',[True]*len(faces))


def build_world(scene, camera, material, mesh):
    from array import array
    # Tile rows are anchored in world space. Moving a camera changes detail only.
    floor_verts = []
    positions, styles, bases = [], [], array('f')
    rng=random.Random(27)
    start_y=round(ROUTE_LENGTH/(2*TILE))-Y_TILES//2
    for j in range(Y_TILES+1):
        for i in range(X_TILES+1):
            x=(i-X_TILES//2)*TILE
            y=(j+start_y)*TILE
            floor_verts.append((x,y,elevation(x,y)))
    stride=X_TILES+1
    for j in range(Y_TILES):
        for i in range(X_TILES):
            k=j*stride+i
            for indices,sign in [((k,k+1,k+stride),1),((k+stride+1,k+stride,k+1),-1)]:
                (x,y,z),east,north=[floor_verts[t] for t in indices]
                dx,d_y=(east[2]-z)/TILE,(north[2]-z)/TILE
                centre=(x+sign*TILE/3,y+sign*TILE/3,z+(dx+d_y)*TILE/3)
                positions.append(centre)
                styles.append(rng.randrange(5))
                # Local XY follows the triangle, while trees stay vertical on slopes.
                matrix=Matrix(((sign,0,0,x),(0,sign,0,y),(dx,d_y,1,z),(0,0,0,1)))
                bases.extend(n for column in matrix.col for n in column)
    canopy_surface(material,mesh)
    data=bpy.data.meshes.new('Треугольные участки леса')
    data.from_pydata(positions,[],[])
    data.attributes.new('stand','INT','POINT').data.foreach_set('value',styles)
    data.attributes.new('slope_basis','FLOAT4X4','POINT').data.foreach_set('value',bases)
    forest=bpy.data.objects.new('Лес · ближний и дальний планы',data)
    scene.collection.objects.link(forest)
    forest_nodes(forest,camera,tree_library(material))
