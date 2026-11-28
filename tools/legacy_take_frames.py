"""Read the old panel's start-to-stop camera bake without modifying the scene."""
import json
import sys
from pathlib import Path

import bpy


def transform_key_times(obj):
    if not obj or not obj.animation_data: return None
    anim=obj.animation_data
    if not anim.action or not anim.action_slot: return None
    bag=anim.action.layers[0].strips[0].channelbag(anim.action_slot)
    curves=[c for c in bag.fcurves if c.data_path in ('location','rotation_euler')]
    grids=[{p.co.x for p in c.keyframe_points} for c in curves]
    if len(grids)==6 and all(g==grids[0] for g in grids):
        return grids[0]
    return None


def prefix_frames(scene):
    first,last=scene.frame_start,scene.frame_current
    if not first<last<=scene.frame_end: return []
    base=transform_key_times(scene.objects.get('Истребитель · движение'))
    camera=transform_key_times(scene.camera)
    if not base or not camera: return []
    # These legacy base scenes have camera and aircraft keys every eight frames.
    expected=set(range(first,scene.frame_end,8)) | {scene.frame_end}
    if base!=expected: return []
    recorded=range(first,last+1)
    guard={last+1} if last<scene.frame_end else set()
    if camera!=base.union(recorded,guard): return []
    # Require evidence of a bake beyond the sparse base and a single inserted key.
    if len(camera-base-guard)<2: return []
    return list(recorded)


Path(sys.argv[-1]).write_text(json.dumps(prefix_frames(bpy.context.scene)))
