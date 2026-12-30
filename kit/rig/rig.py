import bpy
import bmesh
import math
import sys
import os
import json
import struct
import shutil
from mathutils import Vector, Matrix

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rigfit
from rigfit import (
    add_cards,
    add_folds,
    fit_bands,
    fit_outline,
    glove_face,
    glove_hems,
    pin_cloth,
    read_band_mask,
    read_fit_mask,
    scale_piece,
    tilt_piece,
)
from rigmaterials import RELIEF_FILE, TEXDIR, detail_of, material
from rigparts import add_parts, make_part


ARGS = sys.argv[sys.argv.index('--') + 1 :] if '--' in sys.argv else []


def flag(name, default=None):
    if name in ARGS:
        i = ARGS.index(name)
        return ARGS[i + 1] if i + 1 < len(ARGS) and not ARGS[i + 1].startswith('--') else True
    return default




class Rig:
    def __init__(self, spec):
        self.spec = spec
        self.sc = bpy.context.scene
        self.mats = {}
        for k, d in spec.get('materials', {}).items():
            self.mats[k] = material(k, d)
        self.profile = None
        self.fused = []
        self.paths = {}

    def mat(self, name):
        if name not in self.mats:
            self.mats[name] = material(name, {'color': (0.6, 0.6, 0.6)})
        return self.mats[name]

    def _obj(self, name, me, mat):
        o = bpy.data.objects.new(name, me)
        self.sc.collection.objects.link(o)
        if mat:
            o.data.materials.append(self.mat(mat))
        for p in getattr(me, 'polygons', []):
            p.use_smooth = True
        return o

    def _mod(self, o, kind, **kw):
        m = o.modifiers.new(kind.lower(), kind)
        for k, v in kw.items():
            setattr(m, k, v)
        return m

    def loft(self, name, rings, mat, n=32, sub=2, caps=(True, True), level=False):
        """rings: [(centre, rx, ry)] along a path; each ring lies across the path (rx across, ry front to back)."""
        bm = bmesh.new()
        R = []
        pts = [Vector(r[0]) for r in rings]
        for i, r in enumerate(rings):
            c, rx, ry = Vector(r[0]), r[1], r[2]
            t = pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]
            t = t.normalized() if t.length > 1e-9 else Vector((0, 0, 1))
            ref = Vector((0, -1, 0)) if abs(t.y) < 0.9 else Vector((0, 0, 1))
            u = ref.cross(t).normalized()
            v = t.cross(u).normalized()
            if level:
                u, v = (
                    Vector((1, 0, 0)),
                    Vector((0, -1, 0)),
                )
            R.append(
                [
                    bm.verts.new(
                        c + u * (rx * math.cos(2 * math.pi * k / n)) + v * (ry * math.sin(2 * math.pi * k / n))
                    )
                    for k in range(n)
                ]
            )
        for i in range(len(R) - 1):
            for k in range(n):
                bm.faces.new((R[i][k], R[i][(k + 1) % n], R[i + 1][(k + 1) % n], R[i + 1][k]))
        if caps[0]:
            bm.faces.new(R[0][::-1])
        if caps[1]:
            bm.faces.new(R[-1])
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        me = bpy.data.meshes.new(name)
        bm.to_mesh(me)
        bm.free()
        o = self._obj(name, me, mat)
        if sub:
            self._mod(o, 'SUBSURF', levels=sub, render_levels=sub)
        return o

    def ball(self, name, r, at, mat, scale=(1, 1, 1), rot=(0, 0, 0), seg=32, cut_below=None):
        bpy.ops.mesh.primitive_uv_sphere_add(radius=r, location=at, segments=seg, ring_count=seg // 2, rotation=rot)
        o = bpy.context.object
        o.name = name
        o.scale = scale
        bpy.ops.object.shade_smooth()
        if cut_below is not None:
            bm = bmesh.new()
            bm.from_mesh(o.data)
            bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.z < cut_below], context='VERTS')
            bm.to_mesh(o.data)
            bm.free()
        o.data.materials.append(self.mat(mat))
        return o

    def tube(self, name, pts, r, mat, res=12):
        cu = bpy.data.curves.new(name, 'CURVE')
        cu.dimensions = '3D'
        cu.bevel_depth = r
        cu.bevel_resolution = 4
        cu.resolution_u = res
        cu.use_fill_caps = True
        sp = cu.splines.new('BEZIER')
        sp.bezier_points.add(len(pts) - 1)
        for bp, p in zip(sp.bezier_points, pts):
            bp.co = p
            bp.handle_left_type = bp.handle_right_type = 'AUTO'
        o = bpy.data.objects.new(name, cu)
        self.sc.collection.objects.link(o)
        o.data.materials.append(self.mat(mat))
        return o

    def torus(self, name, R, r, at, mat, rot=(0, 0, 0), scale=(1, 1, 1)):
        bpy.ops.mesh.primitive_torus_add(
            major_radius=R, minor_radius=r, location=at, rotation=rot, major_segments=48, minor_segments=12
        )
        o = bpy.context.object
        o.name = name
        o.scale = scale
        o.data.materials.append(self.mat(mat))
        bpy.ops.object.shade_smooth()
        return o

    def cylinder(self, name, r, h, at, mat, rot=(0, 0, 0), r2=None):
        bpy.ops.mesh.primitive_cone_add(
            radius1=r, radius2=r if r2 is None else r2, depth=h, location=at, rotation=rot, vertices=20
        )
        o = bpy.context.object
        o.name = name
        o.data.materials.append(self.mat(mat))
        bpy.ops.object.shade_smooth()
        return o

    def box(self, name, size, at, mat, rot=(0, 0, 0), bevel=0.003):
        bpy.ops.mesh.primitive_cube_add(size=1, location=at, rotation=rot)
        o = bpy.context.object
        o.name = name
        o.scale = size
        o.data.materials.append(self.mat(mat))
        if bevel:
            self._mod(o, 'BEVEL', width=bevel, segments=2)
        return o

    def body(self, d):
        self.profile = [tuple(p) for p in d['profile']]
        o = self.loft(
            d.get('name', 'body'),
            [((0, cy, z), rx, ry) for z, cy, rx, ry in self.profile],
            d['mat'],
            n=d.get('n', 40),
            level=d.get('level', False),
        )
        if d.get('sculpt'):
            bpy.context.view_layer.objects.active = o
            for m in list(o.modifiers):
                bpy.ops.object.modifier_apply(modifier=m.name)
            me = o.data
            me.update()
            ks = []
            for k in d['sculpt']:
                ks.append((Vector(k['at']), k['r'], k['amount'], Vector(k.get('scale', (1, 1, 1)))))
                if k.get('sym'):
                    ks.append(
                        (
                            Vector((-k['at'][0], k['at'][1], k['at'][2])),
                            k['r'],
                            k['amount'],
                            Vector(k.get('scale', (1, 1, 1))),
                        )
                    )
            moves = []
            for v in me.vertices:
                dv = 0.0
                for c, r, a, sc in ks:
                    q = v.co - c
                    q = Vector((q.x / sc.x, q.y / sc.y, q.z / sc.z))
                    dv += a * math.exp(-((q.length / r) ** 2))
                moves.append(v.normal * dv)
            for v, mv in zip(me.vertices, moves):
                v.co += mv
            self._mod(o, 'SUBSURF', levels=1, render_levels=1)
        return o

    def at_z(self, z):
        P = self.profile
        if z <= P[0][0]:
            return P[0][1:]
        for (z0, *a), (z1, *b) in zip(P, P[1:]):
            if z0 <= z <= z1:
                t = (z - z0) / (z1 - z0)
                return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))
        return P[-1][1:]

    def front(self, x, z):
        cy, rx, ry = self.at_z(z)
        q = min(abs(x) / rx, 0.985) if rx > 0 else 0
        return cy - ry * math.sqrt(1 - q * q) * 0.97

    def part(self, d, s=1):
        k = d['kind']
        X = lambda p: (p[0] * s, p[1], p[2])
        nm = d.get('name', k)
        if k == 'loft':
            return self.loft(
                nm,
                [(X(r[0]), r[1], r[2]) for r in d['rings']],
                d['mat'],
                n=d.get('n', 24),
                sub=d.get('sub', 2),
                caps=tuple(d.get('caps', (True, True))),
            )
        if k == 'ball':
            rot = d.get('rot', (0, 0, 0))
            rot = (rot[0], rot[1] * s, rot[2] * s)
            return self.ball(
                nm,
                d['r'],
                X(d['at']),
                d['mat'],
                tuple(d.get('scale', (1, 1, 1))),
                rot,
                d.get('seg', 32),
                d.get('cut_below'),
            )
        if k == 'tube':
            return self.tube(nm, [X(p) for p in d['pts']], d['r'], d['mat'])
        if k == 'torus':
            rot = d.get('rot', (0, 0, 0))
            return self.torus(
                nm,
                d['R'],
                d['r'],
                X(d['at']),
                d['mat'],
                (rot[0], rot[1] * s, rot[2] * s),
                tuple(d.get('scale', (1, 1, 1))),
            )
        if k == 'cylinder':
            rot = d.get('rot', (0, 0, 0))
            return self.cylinder(
                nm, d['r'], d['h'], X(d['at']), d['mat'], (rot[0], rot[1] * s, rot[2] * s), d.get('r2')
            )
        if k == 'box':
            rot = d.get('rot', (0, 0, 0))
            return self.box(
                nm, d['size'], X(d['at']), d['mat'], (rot[0], rot[1] * s, rot[2] * s), d.get('bevel', 0.003)
            )
        return make_part(X, d, k, nm, s, self)

    def build(self):
        S = self.spec
        if 'body' in S:
            self.body(S['body'])
        add_parts(S, self)
        if self.fused:
            self.fuse()
        self.rest()
        if S.get('pose'):
            self.pose(S['pose'])
        if S.get('proportion'):
            self.proportion(S['proportion'])
        if S.get('bands') and not flag('--nofit'):
            self.bands(S['bands'])
        if S.get('fit') and not flag('--nofit'):
            self.fit(S['fit'])
        if S.get('real') and not flag('--toy'):
            self.real(S['real'])

    def fit(self, F):
        """HOLD IT TO THE PAINTING: the character seen from the painting's angle, its outline laid on the painting's own
        outline (the painting's clear background), and every point on the outline pushed along its normal to the painted
        edge, the push spread softly to the surface round it; `iters` passes, each measured (`fit.log` in the output).
        `src` the painting (a path from the spec's folder or the working folder), `turn` the painting's angle in degrees,
        `reach` how far in pixels an edge is looked for, `radius` metres the push spreads, `strength` 0 to 1."""
        import numpy as np
        from PIL import Image
        from mathutils.kdtree import KDTree
        from bpy_extras.object_utils import world_to_camera_view

        views = F.get('views') or [{'src': F['src'], 'turn': F.get('turn', 0)}]
        for vw in views:
            read_fit_mask(Image, np, vw)
        sc = self.sc
        res = 800
        cam = bpy.data.objects.get('fitcam') or bpy.data.objects.new('fitcam', bpy.data.cameras.new('fitcam'))
        if cam.name not in sc.collection.objects:
            sc.collection.objects.link(cam)
        old = (
            sc.camera,
            sc.render.engine,
            sc.render.resolution_x,
            sc.render.resolution_y,
            sc.render.film_transparent,
            sc.render.filepath,
        )
        old += (sc.cycles.samples, sc.cycles.use_denoising)
        sc.camera = cam
        sc.render.engine = 'CYCLES'
        sc.cycles.samples = 1
        sc.cycles.use_denoising = False
        sc.render.resolution_x = sc.render.resolution_y = res
        sc.render.film_transparent = True
        tmp = os.path.join(OUT_DIR, '_fit.png')
        logs = []
        fit_outline(F, Image, KDTree, cam, logs, np, res, sc, tmp, views, world_to_camera_view)
        (
            sc.camera,
            sc.render.engine,
            sc.render.resolution_x,
            sc.render.resolution_y,
            sc.render.film_transparent,
            sc.render.filepath,
            sc.cycles.samples,
            sc.cycles.use_denoising,
        ) = old
        bpy.data.objects.remove(cam)
        if os.path.exists(tmp):
            os.remove(tmp)
        open(os.path.join(OUT_DIR, 'fit.log'), 'a').write('\n'.join(logs) + '\n')
        print('\n'.join(logs))

    def bands(self, F):
        """HOLD IT TO THE VIEWS, SMOOTHLY: the character rendered from each painted view's angle, and in every height band
        (`band` metres) the body's painted width (front and back views) and depth and forward lean (side view) read
        against the render's, on the run of the outline through the body's middle so an arm held out or a tail beside
        the legs never counts. The ratios are smoothed over height (`smooth` metres), held to `clamp`, and the whole
        character is reshaped by them: a lattice-like change that cannot crease a face (the vertex `push` fit can).
        Small parts (eyes, lenses, buttons) ride it whole. `iters` rounds, each measured in `fit.log`. Above `below` (metres, per view or for all) the shape is kept as built."""
        import numpy as np
        from PIL import Image

        views = F.get('views') or [{'src': F['src'], 'turn': F.get('turn', 0)}]
        for vw in views:
            read_band_mask(Image, np, vw)
        sc = self.sc
        res = 600
        logs = []
        cam = bpy.data.objects.get('fitcam') or bpy.data.objects.new('fitcam', bpy.data.cameras.new('fitcam'))
        if cam.name not in sc.collection.objects:
            sc.collection.objects.link(cam)
        old = (
            sc.camera,
            sc.render.engine,
            sc.render.resolution_x,
            sc.render.resolution_y,
            sc.render.film_transparent,
            sc.render.filepath,
            sc.cycles.samples,
            sc.cycles.use_denoising,
        )
        sc.camera = cam
        sc.render.engine = 'CYCLES'
        sc.cycles.samples = 1
        sc.cycles.use_denoising = False
        sc.render.resolution_x = sc.render.resolution_y = res
        sc.render.film_transparent = True
        tmp = os.path.join(OUT_DIR, '_fit.png')
        fit_bands(F, Image, cam, logs, np, res, sc, self, tmp, views)
        (
            sc.camera,
            sc.render.engine,
            sc.render.resolution_x,
            sc.render.resolution_y,
            sc.render.film_transparent,
            sc.render.filepath,
            sc.cycles.samples,
            sc.cycles.use_denoising,
        ) = old
        bpy.data.objects.remove(cam)
        if os.path.exists(tmp):
            os.remove(tmp)
        open(os.path.join(OUT_DIR, 'fit.log'), 'a').write('\n'.join(logs) + '\n')
        print('\n'.join(logs))

    def rest(self):
        """each surface remembers where it was built (`rest`), so markings painted by position (material `zones`) stay
        where they belong after the head is turned or the proportions are changed"""
        bpy.context.view_layer.update()
        for o in self.sc.objects:
            if o.type != 'MESH' or 'rest' in o.data.attributes:
                continue
            mw = o.matrix_world
            at = o.data.attributes.new('rest', 'FLOAT_VECTOR', 'POINT')
            for i, v in enumerate(o.data.vertices):
                at.data[i].vector = mw @ v.co

    def proportion(self, P):
        """the painting's proportions laid over a believable build: everything below the `neck` height is squashed in
        height by `body` (a shorter, stockier figure), everything above it scaled by `head` about the neck and set on the
        lowered neck (a storybook head), blended over `blend` metres so the throat never tears. Taken off the overlay
        of the render on its painting (tools: match render, overlay)."""
        z0, fb, fh, bl = P['neck'], P.get('body', 1.0), P.get('head', 1.0), P.get('blend', 0.04)
        base = Vector((0, P.get('y', 0.0), z0))
        top = Vector((0, P.get('y', 0.0), z0 * fb))

        def m(v):
            a = Vector((v.x, v.y, v.z * fb))
            b = top + (v - base) * fh
            t = max(0.0, min(1.0, (v.z - (z0 - bl)) / (2 * bl)))
            t = t * t * (3 - 2 * t)
            return a.lerp(b, t)

        bpy.context.view_layer.update()
        for o in list(self.sc.objects):
            scale_piece(base, bl, fb, fh, m, o, self, top, z0)
        self.spec['height_m'] = self.spec.get('height_m', 1.8)

    def fuse(self):
        """the arms grown into the body: every `arm` joined to the body and the whole remade as one surface (a voxel remesh,
        `body.voxel` metres, then smoothed), so a shoulder is a shoulder, never a seam; each glove keeps its own material"""
        B = self.spec['body']
        body = self.sc.objects[B.get('name', 'body')]
        bpy.ops.object.select_all(action='DESELECT')
        for o in [body] + [f[0] for f in self.fused]:
            bpy.context.view_layer.objects.active = o
            o.select_set(True)
            for m in list(o.modifiers):
                bpy.ops.object.modifier_apply(modifier=m.name)
        self.keep = [(P, R) for o, P, R, g in self.fused if P and o.get('with') == 'body']
        bpy.context.view_layer.objects.active = body
        bpy.ops.object.join()
        rm = body.modifiers.new('fuse', 'REMESH')
        rm.mode = 'VOXEL'
        rm.voxel_size = B.get('voxel', 0.004)
        rm.adaptivity = 0.0
        bpy.ops.object.modifier_apply(modifier=rm.name)
        sm = body.modifiers.new('soft', 'SMOOTH')
        sm.factor = 0.5
        sm.iterations = B.get('soften', 4)
        bpy.ops.object.modifier_apply(modifier=sm.name)
        me = body.data
        while len(me.materials) > 1:
            me.materials.pop()
        slots = {}
        for _o, _P, _R, g in self.fused:
            if g and g['mat'] not in slots:
                me.materials.append(self.mat(g['mat']))
                slots[g['mat']] = len(me.materials) - 1
        for pl in me.polygons:
            glove_face(pl, self, slots)
        glove_hems(self)
        self.fused = []

    def held(self, w):
        """a point of the body that belongs to an arm held with the body (see `fuse`)"""
        for P, R in getattr(self, 'keep', []):
            for i in range(len(P) - 1):
                a, b = P[i], P[i + 1]
                ab = b - a
                f = max(0.0, min(1.0, (w - a).dot(ab) / ab.length_squared))
                if (w - a.lerp(b, f)).length < (R[i] + (R[i + 1] - R[i]) * f) * 1.9:
                    return True
        return False

    def drape(self, D):
        """REAL CLOTH: the named clothing is let fall onto the body under gravity with Blender's cloth simulation, held
        where it is worn (`pin`: the band below its top edge, metres) and hugging by `shrink`, for `frames`; the folds
        form where cloth really folds (gathered at a neckline, pulled across a bust, hanging from the hips), then the
        result is kept as the garment's shape and given its thickness back. `soft` is its bending stiffness (a light fabric 0.05,
        satin 0.5, denim 5), `weight` its mass in kg per vertex"""
        src = [o for o in self.sc.objects if o.type == 'MESH' and o.name.startswith(D['part'])]
        body = self.sc.objects[self.spec['body'].get('name', 'body')]
        proxy = body.copy()
        proxy.data = body.data.copy()
        self.sc.collection.objects.link(proxy)
        proxy.hide_render = True
        bpy.context.view_layer.objects.active = proxy
        for m in list(proxy.modifiers):
            bpy.ops.object.modifier_apply(modifier=m.name)
        dm = proxy.modifiers.new('lite', 'DECIMATE')
        dm.ratio = min(1.0, 30000 / max(1, len(proxy.data.polygons)))
        bpy.ops.object.modifier_apply(modifier=dm.name)
        proxy.modifiers.new('col', 'COLLISION')
        proxy.collision.thickness_outer = D.get('gap', 0.003)
        proxy.collision.cloth_friction = 5
        sc = self.sc
        for o in src:
            bpy.context.view_layer.objects.active = o
            for m in [m for m in o.modifiers if m.type in ('SOLIDIFY',)]:
                o.modifiers.remove(m)
            pin_cloth(D, o)
            cl = o.modifiers.new('Cloth', 'CLOTH')
            st = cl.settings
            st.quality = D.get('quality', 6)
            st.mass = D.get('weight', 0.3)
            st.air_damping = 1.0
            st.tension_stiffness = st.compression_stiffness = D.get('stiff', 15)
            st.bending_stiffness = D.get('soft', 0.5)
            st.shrink_min = D.get('shrink', 0.0)
            st.vertex_group_mass = 'pin'
            st.pin_stiffness = 1.0
            cl.collision_settings.distance_min = D.get('gap', 0.003)
            cl.collision_settings.use_self_collision = D.get('self', False)
            cl.point_cache.frame_start = 1
            cl.point_cache.frame_end = D.get('frames', 40)
        sc.frame_start = 1
        sc.frame_end = D.get('frames', 40)
        for f in range(1, D.get('frames', 40) + 1):
            sc.frame_set(f)
        for o in src:
            bpy.context.view_layer.objects.active = o
            bpy.ops.object.modifier_apply(modifier='Cloth')
            o.vertex_groups.clear()
            self._mod(o, 'SOLIDIFY', thickness=D.get('thick', 0.006))
            self._mod(o, 'SUBSURF', levels=1, render_levels=1)
            for pl in o.data.polygons:
                pl.use_smooth = True
        bpy.data.objects.remove(proxy, do_unlink=True)
        sc.frame_set(1)

    def real(self, R):
        """MAKE IT REAL (every character passes this stage: believable, never a toy):
        cloth gets folds (`folds`), feathered or furred skin gets layers of real feathers or tufts (`cards`)."""
        import random

        for D in R.get('drape', []):
            self.drape(D)
        for f in R.get('folds', []):
            add_folds(f, self)
        add_cards(R, random, self)

    def pose(self, p):
        """the head turned whole (tilt round x, turn round z, about `pivot`); the body bends into it from `from_z`."""
        piv = Vector(p['pivot'])
        HM = (
            Matrix.Translation(piv)
            @ Matrix.Rotation(p.get('turn', 0), 4, 'Z')
            @ Matrix.Rotation(p.get('tilt', 0), 4, 'X')
            @ Matrix.Translation(-piv)
        )
        bpy.context.view_layer.update()
        z0, band, above = p['from_z'], p.get('band', 0.16), p['head_above']
        for o in list(self.sc.objects):
            tilt_piece(HM, above, band, o, self, z0)


def stage(height):
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'
    sc.cycles.samples = int(flag('--samples', 48))
    sc.cycles.use_denoising = True
    sc.render.resolution_x, sc.render.resolution_y = 540, 900
    sc.view_settings.view_transform = 'Standard'
    sc.view_settings.look = 'Medium High Contrast'
    sc.view_settings.exposure = -0.2
    w = bpy.data.worlds.new('w')
    sc.world = w
    w.use_nodes = True
    w.node_tree.nodes['Background'].inputs['Color'].default_value = (0.2, 0.2, 0.22, 1)
    w.node_tree.nodes['Background'].inputs['Strength'].default_value = 0.35
    k = height / 1.8
    aim = Vector((0, 0, 0.9 * k))
    for nm, loc, en, sz in [
        ('key', (-1.8, -2.6, 2.6), 190, 1.6),
        ('fill', (2.4, -2.2, 1.4), 60, 2.5),
        ('rim', (1.2, 2.4, 2.4), 200, 1.2),
    ]:
        L = bpy.data.lights.new(nm, 'AREA')
        L.energy = en * k * k
        L.size = sz * k
        o = bpy.data.objects.new(nm, L)
        o.location = Vector(loc) * k
        sc.collection.objects.link(o)
        o.rotation_euler = (aim - o.location).to_track_quat('-Z', 'Y').to_euler()
    cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.lens = 55
    return cam


def turntable(out, height, views, head_z=None):
    sc = bpy.context.scene
    cam = stage(height)
    k = height / 1.8
    for a in views:
        t = math.radians(float(a))
        d = (1.0 if head_z else 4.0) * k
        cz = head_z + 0.04 if head_z else 1.0 * k
        az = head_z if head_z else 0.92 * k
        cam.location = (math.sin(t) * d, -math.cos(t) * d, cz)
        cam.rotation_euler = (Vector((0, 0, az)) - cam.location).to_track_quat('-Z', 'Y').to_euler()
        sc.render.filepath = os.path.join(out, f'{"head" if head_z else "view"}-{int(float(a)):03d}.png')
        bpy.ops.render.render(write_still=True)


def corner_values(ax, dd, poly, v):
    nrm = poly.normal if not poly.use_smooth else v.normal
    c = v.co
    u1 = ((c.y, c.z) if ax == 0 else (c.x, c.z) if ax == 1 else (c.x, c.y)) if dd else (0.0, 0.0)
    return c, nrm, u1


def bake_target(ob):
    def target(im):
        for m in ob.data.materials:
            nt = m.node_tree
            n = nt.nodes.get('bake') or nt.nodes.new('ShaderNodeTexImage')
            n.name = 'bake'
            n.image = im
            for x in nt.nodes:
                x.select = False
            n.select = True
            nt.nodes.active = n

    return target


def write_mesh(N, P, U, U1, details, mats, out, sid, tris):
    I = []
    groups = []
    for name in [''] + details:
        ix = tris.get(name, [])
        if ix:
            groups.append({'start': len(I), 'count': len(ix), 'detail': name or None})
            I += ix
    for g in groups:
        if g['detail']:
            dd = next(x for x in mats if x and x['src'] == g['detail'])
            g['bump'] = dd.get('bump', 1.0)
            shutil.copyfile(
                os.path.join(TEXDIR, g['detail'] + RELIEF_FILE), os.path.join(out, g['detail'] + RELIEF_FILE)
            )
    with open(os.path.join(out, f'{sid}.bin'), 'wb') as f:
        for p in P:
            f.write(struct.pack('<3f', *p))
        for n in N:
            f.write(struct.pack('<4b', *(max(-127, min(127, int(round(c * 127)))) for c in n), 0))
        for u in U:
            f.write(struct.pack('<2H', *(max(0, min(65535, int(round(c * 65535)))) for c in u)))
        for u in U1:
            f.write(struct.pack('<2f', *u))
        for i in I:
            f.write(struct.pack('<I', i))
    return I, groups


def gather_corners(N, P, U, U1, key, mats, me, tris, uvl):
    for tri in me.loop_triangles:
        poly = me.polygons[tri.polygon_index]
        mi = poly.material_index
        dd = mats[mi] if mi < len(mats) else None
        ax = max(range(3), key=lambda i: abs(poly.normal[i]))
        tile = dd['tile'] if dd else 1.0
        for li in tri.loops:
            l = me.loops[li]
            v = me.vertices[l.vertex_index]
            uv = uvl[li].uv
            c, nrm, u1 = corner_values(ax, dd, poly, v)
            u1 = (round(u1[0] / tile, 4), round(u1[1] / tile, 4))
            k2 = (l.vertex_index, round(uv.x, 5), round(uv.y, 5), round(nrm.x, 2), round(nrm.y, 2), round(nrm.z, 2), u1)
            if k2 not in key:
                key[k2] = len(P)
                P.append((c.x, c.z, -c.y))
                N.append((nrm.x, nrm.z, -nrm.y))
                U.append((uv.x, uv.y))
                U1.append(u1)
            tris.setdefault(dd['src'] if dd else '', []).append(key[k2])


def clear_metal(m):
    b = m.node_tree.nodes.get('Principled BSDF')
    if b:
        for l in list(b.inputs['Metallic'].links):
            m.node_tree.links.remove(l)
        b.inputs['Metallic'].default_value = 0.0


def curve_to_mesh(o):
    if o.type == 'CURVE':
        bpy.context.view_layer.objects.active = o
        o.select_set(True)
        bpy.ops.object.convert(target='MESH')
        o.select_set(False)


def export(spec, out, size=1024, tris=30000):
    """One mesh, one texture: every part joined, modifiers applied, thinned to `tris` triangles, unwrapped, and its
    colour (with ambient occlusion) and its bumps baked into <id>.webp and <id>-n.webp. <id>.bin holds positions
    (float32 x3), normals (int8 x3 + pad), uvs (uint16 x2) and triangle indices (uint32); <id>.json says where."""
    from PIL import Image
    import numpy as np

    sc = bpy.context.scene
    sid = spec['id']
    bpy.ops.object.select_all(action='DESELECT')
    for o in list(sc.objects):
        curve_to_mesh(o)
    meshes = [o for o in sc.objects if o.type == 'MESH']
    for o in meshes:
        bpy.context.view_layer.objects.active = o
        o.select_set(True)
        for m in list(o.modifiers):
            bpy.ops.object.modifier_apply(modifier=m.name)
        o.select_set(False)
    for o in meshes:
        o.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    bpy.ops.object.parent_clear(type='CLEAR_KEEP_TRANSFORM')
    bpy.ops.object.join()
    ob = bpy.context.object
    ob.name = sid
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    n0 = sum(len(p.vertices) - 2 for p in ob.data.polygons)
    if n0 > tris:
        dm = ob.modifiers.new('dec', 'DECIMATE')
        dm.ratio = tris / n0
        bpy.ops.object.modifier_apply(modifier='dec')
    uvb = ob.data.uv_layers.new(name='bake')
    ob.data.uv_layers.active = uvb
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.003)
    bpy.ops.uv.pack_islands(margin=0.002)
    bpy.ops.object.mode_set(mode='OBJECT')
    img = {}
    for kind in ('color', 'ao', 'normal'):
        im = bpy.data.images.new(kind, size, size, float_buffer=False)
        im.colorspace_settings.name = 'sRGB' if kind == 'color' else 'Non-Color'
        img[kind] = im

    target = bake_target(ob)

    sc.render.engine = 'CYCLES'
    sc.cycles.samples = 16
    sc.render.bake.margin = 6
    for o in list(sc.objects):
        o.select_set(o == ob)
    bpy.context.view_layer.objects.active = ob
    for m in ob.data.materials:
        clear_metal(m)
    target(img['color'])
    sc.render.bake.use_pass_direct = False
    sc.render.bake.use_pass_indirect = False
    sc.render.bake.use_pass_color = True
    bpy.ops.object.bake(type='DIFFUSE')
    target(img['ao'])
    sc.cycles.samples = 32
    bpy.ops.object.bake(type='AO')
    target(img['normal'])
    bpy.ops.object.bake(type='NORMAL', normal_space='TANGENT')
    px = lambda im: np.array(im.pixels[:]).reshape(size, size, 4)[::-1, :, :3]
    col, ao, nor = px(img['color']), px(img['ao']), px(img['normal'])
    ao = 0.35 + 0.65 * ao
    Image.fromarray((np.clip(col * ao, 0, 1) * 255).astype('uint8')).save(os.path.join(out, f'{sid}.webp'), quality=88)
    Image.fromarray((np.clip(nor, 0, 1) * 255).astype('uint8')).save(os.path.join(out, f'{sid}-n.webp'), quality=90)
    mats = []
    for m in me_mats(ob):
        base = m.name.split('.')[0]
        dd = detail_of(spec.get('materials', {}).get(base, {})) if m else None
        mats.append(dd)
    details = sorted({dd['src'] for dd in mats if dd})
    me = ob.data
    me.calc_loop_triangles()
    uvl = me.uv_layers.active.data
    key = {}
    P, N, U, U1 = [], [], [], []
    tris = {}
    gather_corners(N, P, U, U1, key, mats, me, tris, uvl)
    I, groups = write_mesh(N, P, U, U1, details, mats, out, sid, tris)
    nv = len(P)
    meta = {
        'id': sid,
        'name': spec.get('name', sid),
        'height': spec.get('height_m'),
        'verts': nv,
        'tris': len(I) // 3,
        'layout': {
            'position': [0, nv * 12],
            'normal': [nv * 12, nv * 4],
            'uv': [nv * 16, nv * 4],
            'uv1': [nv * 20, nv * 8],
            'index': [nv * 28, len(I) * 4],
        },
        'map': f'{sid}.webp',
        'normalMap': f'{sid}-n.webp',
        'size': size,
        'groups': groups,
        'axes': 'y up, faces +z (three.js)',
        'rig': RIG_VERSION,
    }
    with open(os.path.join(out, f'{sid}.json'), 'w') as fo:
        json.dump(meta, fo, indent=1)
    print(f'exported {sid}: {nv} verts, {len(I) // 3} tris, {size}px, detail {", ".join(details) or "none"}')


def me_mats(ob):
    return list(ob.data.materials)


RIG_VERSION = '1.4.0'

OUT_DIR = '.'


def main():
    global OUT_DIR
    spec_path, out = ARGS[0], ARGS[1]
    rigfit.SPEC_PATH, OUT_DIR = spec_path, out
    spec = json.load(open(spec_path))
    os.makedirs(out, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    import addon_utils

    addon_utils.enable('cycles')
    Rig(spec).build()
    h = spec.get('height_m', 1.8)
    views = str(flag('--views', '330,0,90')).split(',') if flag('--views', '330,0,90') not in (True, 'none') else []
    if views:
        turntable(out, h, views)
    if flag('--head'):
        turntable(out, h, views or ['330'], head_z=spec.get('head_z', h * 0.93))
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, f'{spec["id"]}.blend'))
    if flag('--export'):
        export(spec, out, int(flag('--size', 1024)), int(flag('--tris', 30000)))
    print('done', spec['id'])


if __name__ == '__main__':
    main()
