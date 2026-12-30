import bpy
import sys
from mathutils import Vector

a = sys.argv[sys.argv.index('--') + 1 :]
blend = a[0]
pts = [a[i + 1] for i, v in enumerate(a) if v == '--point']
bpy.ops.wm.open_mainfile(filepath=blend)
arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
mw = arm.matrix_world.inverted()
bpy.context.view_layer.objects.active = arm
bpy.ops.object.mode_set(mode='EDIT')
eb = arm.data.edit_bones
for p in pts:
    q = p.split(',')
    nm, par = q[0], q[1]
    at = Vector([float(v) for v in q[2:5]])
    u = Vector([float(v) for v in q[5:8]]).normalized() if len(q) >= 8 else Vector((0, 0, 1))
    if nm in eb:
        eb.remove(eb[nm])
    if par != '-' and par not in eb:
        raise SystemExit('points: no bone %s for %s' % (par, nm))
    b = eb.new(nm)
    b.head = mw @ at
    b.tail = mw @ (at + u * 0.05)
    b.use_deform = False
    b.parent = None if par == '-' else eb[par]
    print('points: %s on %s at (%.3f, %.3f, %.3f)' % (nm, par, *at))
bpy.ops.object.mode_set(mode='OBJECT')
bpy.ops.wm.save_mainfile(filepath=blend)
