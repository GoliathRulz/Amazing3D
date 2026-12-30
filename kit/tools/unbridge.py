import bpy
import sys
import re

A = sys.argv[sys.argv.index('--') + 1 :]
SOLE = float(A[A.index('--sole') + 1]) if '--sole' in A else None
a = [x for i, x in enumerate(A) if not x.startswith('--') and not (i and A[i - 1] == '--sole')]
src, out = a[0], a[1]
lo = float(a[2]) if len(a) > 2 else 0.2
bpy.ops.wm.open_mainfile(filepath=src)
ARM = re.compile(r'^(forearm|hand|palm|finger|thumb)')
BODY = re.compile(r'^(hip|thigh|pelvis|spine)')
n = 0
for ob in bpy.data.objects:
    if ob.type != 'MESH' or not ob.vertex_groups or ob.name.startswith('chand'):
        continue
    G = {g.index: g.name for g in ob.vertex_groups}
    for v in ob.data.vertices:
        ws = [(G[e.group], e.weight) for e in v.groups if e.group in G]
        wa = sum(w for g, w in ws if ARM.match(g))
        wb = sum(w for g, w in ws if BODY.match(g))
        if wa < lo or wb < lo:
            continue
        keep = ARM if wa >= wb else BODY
        for g, _w in ws:
            if (ARM.match(g) or BODY.match(g)) and not keep.match(g):
                ob.vertex_groups[g].remove([v.index])
        n += 1
side = float(a[3]) if len(a) > 3 else 9
zmin = float(a[4]) if len(a) > 4 else 9
m = 0
for ob in bpy.data.objects:
    if ob.type != 'MESH' or not ob.vertex_groups or ob.name.startswith('chand') or 'pelvis' not in ob.vertex_groups:
        continue
    pg = ob.vertex_groups['pelvis']
    G = {g.index: g.name for g in ob.vertex_groups}
    Mw = ob.matrix_world
    for v in ob.data.vertices:
        co = Mw @ v.co
        if abs(co.x) < side or co.z < zmin:
            continue
        t = [(G[e.group], e.weight) for e in v.groups if e.group in G and re.match(r'^thigh', G[e.group])]
        if not t:
            continue
        for g, w in t:
            ob.vertex_groups[g].remove([v.index])
            pg.add([v.index], w, 'ADD')
        m += 1
mid = float(a[5]) if len(a) > 5 else 0
c = 0
for ob in bpy.data.objects:
    if not mid or ob.type != 'MESH' or not ob.vertex_groups or 'pelvis' not in ob.vertex_groups:
        continue
    pg = ob.vertex_groups['pelvis']
    G = {g.index: g.name for g in ob.vertex_groups}
    Mw = ob.matrix_world
    for v in ob.data.vertices:
        if abs((Mw @ v.co).x) > mid:
            continue
        t = [(G[e.group], e.weight) for e in v.groups if e.group in G and re.match(r'^thigh', G[e.group])]
        if len(t) < 2 or min(w for g, w in t) < 0.15:
            continue
        for g, w in t:
            ob.vertex_groups[g].remove([v.index])
            pg.add([v.index], w, 'ADD')
        c += 1
sole = 0
for ob in bpy.data.objects:
    if SOLE is None or ob.type != 'MESH' or not ob.vertex_groups:
        continue
    G = {g.index: g.name for g in ob.vertex_groups}
    Mw = ob.matrix_world
    for v in ob.data.vertices:
        z = (Mw @ v.co).z
        if z > SOLE + 0.03:
            continue
        f = 1.0 if z <= SOLE else (SOLE + 0.03 - z) / 0.03
        for e in list(v.groups):
            g = G.get(e.group, '')
            if not g.startswith('shin'):
                continue
            fg = 'foot' + g[4:]
            if fg not in ob.vertex_groups:
                continue
            w = e.weight * f
            ob.vertex_groups[fg].add([v.index], w, 'ADD')
            if e.weight - w > 1e-4:
                ob.vertex_groups[g].add([v.index], e.weight - w, 'REPLACE')
            else:
                ob.vertex_groups[g].remove([v.index])
            sole += 1
print('unbridge: soles to foot', sole)
print('unbridge: hardened', n, 'vertices; hip gear off the thighs', m, '; crotch cloth to pelvis', c)
import bmesh

cut = 0
if '--cut' in A:
    for ob in bpy.data.objects:
        if ob.type != 'MESH' or not ob.vertex_groups or ob.name.startswith('chand'):
            continue
        G = {g.index: g.name for g in ob.vertex_groups}
        Mw = ob.matrix_world
        lab = []
        for v in ob.data.vertices:
            ws = [(G[e.group], e.weight) for e in v.groups if e.group in G]
            wa = sum(w for g, w in ws if ARM.match(g))
            co = Mw @ v.co
            lab.append(1 if wa > 0.5 else 0 if abs(co.x) > 0.2 and co.z < 1.0 else -1)
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        bm.verts.ensure_lookup_table()
        kill = [
            f
            for f in bm.faces
            if len({lab[v.index] for v in f.verts} - {-1}) == 2 and all(lab[v.index] >= 0 for v in f.verts)
        ]
        cut += len(kill)
        bmesh.ops.delete(bm, geom=kill, context='FACES_ONLY')
        bmesh.ops.holes_fill(bm, edges=[e for e in bm.edges if e.is_boundary], sides=0)
        bm.to_mesh(ob.data)
        bm.free()
        ob.data.update()
    print('unbridge: cut', cut, 'joining faces')
bpy.ops.wm.save_as_mainfile(filepath=out)
