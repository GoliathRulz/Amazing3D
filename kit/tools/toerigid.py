import bpy
import sys
import json

a = sys.argv[sys.argv.index('--') + 1 :]
blend, jf, pre, bone = a[0], a[1], a[2], a[3]
bpy.ops.wm.open_mainfile(filepath=blend)
gone = set()
for o in [o for o in bpy.data.objects if o.type == 'MESH' and o.name.startswith('limb_' + pre)]:
    sd = o.name.rsplit('.', 1)[-1]
    gone |= {g.name for g in o.vertex_groups}
    o.vertex_groups.clear()
    g = o.vertex_groups.new(name='%s.%s' % (bone, sd))
    g.add(list(range(len(o.data.vertices))), 1.0, 'REPLACE')
J = json.load(open(jf))
gone = {n for n in gone if n.startswith(pre)}
for n in gone:
    J.pop(n, None)
    J.get('parent', {}).pop(n, None)
json.dump(J, open(jf, 'w'))
bpy.ops.wm.save_mainfile(filepath=blend)
print('toerigid: %d bones gone, toes ride %s' % (len(gone), bone))
