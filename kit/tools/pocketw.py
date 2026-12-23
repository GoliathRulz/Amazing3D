import bpy
import sys

a = sys.argv[sys.argv.index('--') + 1 :]
src, out = a[0], a[1]


def opt(k, d):
    return a[a.index(k) + 1] if k in a else d


bn = opt('--bone', 'pelvis')
x0, x1, z0, z1 = [float(v) for v in opt('--box', '-0.18,0.18,0.31,0.62').split(',')]
fd = float(opt('--fade', '0.04'))
ym = float(opt('--ymax', '-0.06'))
bpy.ops.wm.open_mainfile(filepath=src)
body = bpy.data.objects['body']
gp = body.vertex_groups.get(bn) or body.vertex_groups.new(name=bn)


def s(t):
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


n_ = 0
for v in body.data.vertices:
    p = body.matrix_world @ v.co
    if p.y > ym:
        continue
    f = (
        s((p.x - x0 + fd) / fd)
        * s((x1 + fd - p.x) / fd)
        * s((p.z - z0 + fd) / fd)
        * s((z1 + fd - p.z) / fd)
        * s((ym - p.y) / 0.03)
    )
    if f <= 1e-3:
        continue
    ws = {g.group: g.weight for g in v.groups}
    tot = sum(ws.values()) or 1.0
    for k, w in ws.items():
        body.vertex_groups[k].add([v.index], (1 - f) * w / tot, 'REPLACE')
    gp.add([v.index], (1 - f) * ws.get(gp.index, 0.0) / tot + f, 'REPLACE')
    n_ += 1
print('pocketw: %d apron points round the pocket ride %s' % (n_, bn))
bpy.ops.wm.save_as_mainfile(filepath=out)
