from mathutils.bvhtree import BVHTree
from mathutils import Vector
import bmesh
import bpy
import math
import numpy as np
import os
from barebody import BASE_COLOUR, FOREARM, GLOW_COLOUR, SHADER, cr_, cy, hd, me, nV, out, paws_, spec, spread, undress
from bareface import JS_, P, cov, det, ears, fur, inner, limb_slices, lin, lr_, m
from bareclothes import bvh



cy_face = cy if hd else 0.0


def inpoly(poly, X):
    poly = np.asarray(poly, float)
    res = np.zeros(len(X), bool)
    xs, ys = X[:, 0], X[:, 1]
    for (x1, y1), (x2, y2) in zip(poly, np.roll(poly, -1, 0)):
        c_ = ((y1 > ys) != (y2 > ys)) & (xs < (x2 - x1) * (ys - y1) / ((y2 - y1) or 1e-12) + x1)
        res ^= c_
    return res


for pc in spec.get('pieces', []):
    ins = inpoly(pc['outline'], P[:, [0, 2]]) & (P[:, 1] < cy_face)
    for hx, hz, rx_, rz_ in pc.get('holes', []):
        ins &= ((P[:, 0] - hx) / rx_) ** 2 + ((P[:, 2] - hz) / rz_) ** 2 > 1
    if 'strap' in pc:
        zf, zb, hw = pc['strap']
        zl_ = zf + (zb - zf) * np.clip((P[:, 1] - cy_face) / 0.15, 0, 1)
        ins |= (np.abs(P[:, 2] - zl_) < hw) & (P[:, 1] >= cy_face - 0.03) & (np.abs(P[:, 0]) < 0.25)
    eg_ = float(pc.get('ear_gap', -1))
    for ee_ in ears if eg_ >= 0 else []:
        e0_ = ee_[0] if isinstance(ee_, tuple) else ee_
        ins &= (
            np.linalg.norm(P - np.array(e0_['base']), axis=1)
            > 0.5 * max(float(e0_.get('w', 0.06)), float(e0_.get('d', 0.05))) + eg_
        )
    k_op = int(pc.get('open_rings', 2))
    er_ = ins.copy()
    for _ in range(k_op):
        er_ = er_ & (spread((~er_).astype(float), 1) < 1e-3)
    for _ in range(k_op):
        er_ = (spread(er_.astype(float), 1) > 1e-3) & ins
    ins = er_
    keep = [f for f in me.polygons if all(ins[v] for v in f.vertices)]
    used = sorted({v for f in keep for v in f.vertices})
    ix = {v: i for i, v in enumerate(used)}
    Nb = np.zeros(nV * 3)
    me.vertex_normals.foreach_get('vector', Nb)
    Nb = Nb.reshape(-1, 3)
    pmesh = bpy.data.meshes.new(pc['name'])
    lift = float(pc.get('lift', 0.004))
    V_ = np.array([P[v] + Nb[v] * lift for v in used])
    F_ = [[ix[v] for v in f.vertices] for f in keep]
    ec = {}
    for f in F_:
        for a_, b_ in zip(f, f[1:] + f[:1]):
            k_ = (min(a_, b_), max(a_, b_))
            ec[k_] = ec.get(k_, 0) + 1
    be = np.array([k_ for k_, c_ in ec.items() if c_ == 1])
    if len(be):
        for _ in range(int(pc.get('edge_smooth', 25))):
            acc = np.zeros_like(V_)
            cnt = np.zeros(len(V_))
            np.add.at(acc, be[:, 0], V_[be[:, 1]])
            np.add.at(acc, be[:, 1], V_[be[:, 0]])
            np.add.at(cnt, be[:, 0], 1)
            np.add.at(cnt, be[:, 1], 1)
            m_ = cnt > 0
            V_[m_] = 0.5 * V_[m_] + 0.5 * acc[m_] / cnt[m_, None]
        ae_ = np.array([k_ for k_ in ec])
        near_ = np.zeros(len(V_), bool)
        near_[np.unique(be.ravel())] = True
        for _ in range(int(pc.get('edge_rings', 4))):
            nx_ = near_.copy()
            nx_[ae_[near_[ae_[:, 0]], 1]] = True
            nx_[ae_[near_[ae_[:, 1]], 0]] = True
            near_ = nx_
        onb_ = np.zeros(len(V_), bool)
        onb_[np.unique(be.ravel())] = True
        rel_ = near_ & ~onb_
        for _ in range(int(pc.get('edge_relax', 20))):
            acc = np.zeros_like(V_)
            cnt = np.zeros(len(V_))
            np.add.at(acc, ae_[:, 0], V_[ae_[:, 1]])
            np.add.at(acc, ae_[:, 1], V_[ae_[:, 0]])
            np.add.at(cnt, ae_[:, 0], 1)
            np.add.at(cnt, ae_[:, 1], 1)
            m_ = rel_ & (cnt > 0)
            V_[m_] = 0.5 * V_[m_] + 0.5 * acc[m_] / cnt[m_, None]
        for i_ in np.nonzero(near_)[0]:
            loc, nrm, _, _ = bvh.find_nearest(Vector(V_[i_]))
            if loc is not None:
                V_[i_] = np.array(loc) + np.array(nrm) * lift
    pmesh.from_pydata([tuple(v) for v in V_], [], F_)
    pmesh.update()
    po = bpy.data.objects.new('part_' + pc['name'], pmesh)
    bpy.context.scene.collection.objects.link(po)
    sd_ = po.modifiers.new('thick', 'SOLIDIFY')
    sd_.thickness = float(pc.get('thick', 0.003))
    sd_.offset = 1.0
    bpy.ops.object.select_all(action='DESELECT')
    po.select_set(True)
    bpy.context.view_layer.objects.active = po
    bpy.ops.object.modifier_apply(modifier='thick')
    bpy.ops.object.shade_smooth()
    mt = bpy.data.materials.new(pc['name'])
    pb_ = mt.node_tree.nodes[SHADER]
    pb_.inputs[BASE_COLOUR].default_value = lin(pc.get('color', [60, 56, 66]))
    pb_.inputs['Roughness'].default_value = float(pc.get('rough', 0.45))
    pmesh.materials.append(mt)
    po['attach'] = 'on'
    if undress:
        po.hide_render = True
        po.hide_set(True)
        po['undressed'] = True
    print(
        'piece %s: %d faces on the head%s' % (pc['name'], len(keep), ', strap round the back' if 'strap' in pc else '')
    )


def outer_hit(org, d, objs, far=0.25):
    """the farthest surface of `objs` along d from org within far (the skin, or a top worn over it)"""
    best = None
    for b_ in objs:
        o_, k_ = Vector(org), 0
        while k_ < 6:
            loc, _, _, dd = b_.ray_cast(o_, d, far)
            if loc is None:
                break
            if best is None or (loc - Vector(org)).length > (best - Vector(org)).length:
                best = loc
            o_ = loc + d * 1e-4
            k_ += 1
    return best


tops = [bvh]
for o in bpy.data.objects:
    if o.type == 'MESH' and o.name in (
        'part_shirt',
        'part_collar',
    ):
        mw_ = o.matrix_world
        tops.append(
            BVHTree.FromPolygons(
                [tuple(mw_ @ v.co) for v in o.data.vertices], [tuple(p_.vertices) for p_ in o.data.polygons]
            )
        )
for n_, tk in enumerate(spec.get('trinkets', [])):
    kind = tk['kind']
    nm = tk.get('name', '%s%d' % (kind, n_))
    if kind == 'ring':
        r_ = float(tk.get('r', 0.014))
        axv = Vector(tk.get('axis', [0, 0.6, 0.8])).normalized()
        at = Vector(tk.get('at', (0, 0, 0)))
        if (
            'ear' in tk
        ):
            e_, eo_ = next((e, eo) for e, eo in ears if (eo.name == 'ear_' + tk['ear']))
            B_ = Vector(e_['base'])
            T_ = Vector(e_['tip'])
            ax_ = (T_ - B_).normalized()
            ex_ = ax_.cross(Vector((0, 1, 0))).normalized()
            if ex_.x * B_.x < 0:
                ex_ = -ex_
            s_ = float(tk.get('s', 0.25))
            edge = B_.lerp(T_, s_) + ex_ * (e_['w'] * (1 - s_) ** 0.75)
            u_ = (ex_ - axv * ex_.dot(axv)).normalized()
            at = edge + u_ * (r_ - float(tk.get('in', 0.003)))
            tk = dict(tk, bone='head', through=eo_.name)
        bpy.ops.mesh.primitive_torus_add(
            major_radius=r_, minor_radius=tk.get('t', 0.0025), major_segments=40, minor_segments=10, location=at
        )
        ob = bpy.context.active_object
        ob.rotation_mode = 'QUATERNION'
        ob.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(axv)
    elif kind == 'gem':
        x_, z_ = tk['at']
        sx_, sy_, sz_ = tk['size']
        hit = outer_hit((x_, 0.05, z_), Vector((0, -1, 0)), tops)
        y_ = (
            hit.y if hit else -0.1
        ) - sy_ * 2.4
        bpy.ops.mesh.primitive_cylinder_add(
            vertices=8, radius=1, depth=1, location=(x_, y_, z_)
        )
        ob = bpy.context.active_object
        ob.rotation_euler = (math.pi / 2, 0, math.pi / 8)
        ob.scale = (sx_, sz_, sy_ * 2)
        bv = ob.modifiers.new('cut', 'BEVEL')
        bv.width = min(sx_, sy_) * 0.45
        bv.segments = 1
    elif kind == 'chain':
        zf_, zb_ = tk['front'], tk['back']
        c_ = Vector(tk.get('center', [0, 0, 0]))
        pts = []
        for j in range(64):
            th = 2 * math.pi * j / 64
            d = Vector((math.sin(th), -math.cos(th), 0))
            fz = ((1 + math.cos(th)) / 2) ** float(tk.get('drop', 3))
            zz = zb_ + (zf_ - zb_) * fz
            org = (c_.x, c_.y, zz)
            hit = outer_hit(org, d, tops)
            pts.append(
                (hit + d * (tk.get('t', 0.0012) + float(tk.get('clear', 0.0015)))) if hit else Vector(org) + d * 0.06
            )
        cu = bpy.data.curves.new(nm, 'CURVE')
        cu.dimensions = '3D'
        sp = cu.splines.new('POLY')
        sp.points.add(len(pts) - 1)
        for j, q in enumerate(pts):
            sp.points[j].co = (q.x, q.y, q.z, 1)
        sp.use_cyclic_u = True
        cu.bevel_depth = float(tk.get('t', 0.0012))
        cu.bevel_resolution = 2
        ob = bpy.data.objects.new(nm, cu)
        bpy.context.scene.collection.objects.link(ob)
        bpy.ops.object.select_all(action='DESELECT')
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob
        bpy.ops.object.convert(target='MESH')
        ob = bpy.context.active_object
    else:
        print('trinket %s: unknown kind %s' % (nm, kind))
        continue
    bpy.ops.object.select_all(action='DESELECT')
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.transform_apply(
        location=True, rotation=True, scale=True
    )
    for md in list(ob.modifiers):
        bpy.ops.object.modifier_apply(modifier=md.name)
    bpy.ops.object.shade_smooth() if kind != 'gem' else None
    if kind == 'ring':
        ob.name = 'prop_' + nm
        ob['bone'] = tk.get('bone', 'head')
    else:
        ob.name = 'part_' + nm
    ob.data.name = nm
    ob['attach'] = 'through:' + tk['through'] if 'through' in tk else 'on'
    mt = bpy.data.materials.new(nm)
    pb_ = mt.node_tree.nodes[SHADER]
    pb_.inputs[BASE_COLOUR].default_value = lin(tk.get('color', [212, 165, 70]))
    pb_.inputs['Metallic'].default_value = float(tk.get('metal', 1.0))
    pb_.inputs['Roughness'].default_value = float(tk.get('rough', 0.3))
    ob.data.materials.clear()
    ob.data.materials.append(mt)
    print('trinket %s: %s on the %s, %d points' % (nm, kind, ob.get('bone', 'skin'), len(ob.data.vertices)))

if undress:
    for o in bpy.data.objects:
        if o.type == 'MESH' and (o.name.startswith('part_') or o.name.startswith('prop_')):
            o.hide_render = True
            o.hide_set(True)
            o['undressed'] = True
        if o.type == 'MESH' and o.name.startswith('hand_'):
            for mt in o.data.materials:
                b_ = (
                    next((n for n in mt.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
                    if mt and mt.node_tree
                    else None
                )
                for sock in (BASE_COLOUR, GLOW_COLOUR):
                    if b_ and sock in b_.inputs:
                        for l_ in list(b_.inputs[sock].links):
                            mt.node_tree.links.remove(l_)
                        b_.inputs[sock].default_value = lin(
                            spec.get('hand_color', fur)
                        )
                if b_:
                    b_.inputs['Roughness'].default_value = 0.75
for po_ in paws_:
    po_.data.materials.append(m)
print(
    'bare: fur %s, inner ear %s, %.1f%% under clothes, %.1f%% face detail, %d ears%s'
    % (
        [int(q) for q in fur],
        [int(q) for q in inner],
        100 * cov.mean(),
        100 * (det > 0.5).mean(),
        len(ears),
        ', undressed' if undress else '',
    )
)
if (
    cr_
):
    import bmesh as _bmc

    bmc_ = _bmc.new()
    bmc_.from_mesh(me)
    zt_ = float(cr_['z'])
    nsh_ = 0
    for e_ in bmc_.edges:
        c_ = (e_.verts[0].co + e_.verts[1].co) / 2
        if (
            len(e_.link_faces) == 2
            and abs(c_.x) < 0.12
            and zt_ - min(0.2, float(cr_.get('below', 0.2))) < c_.z < zt_ + 0.08
            and e_.calc_face_angle(0) > math.radians(35)
        ):
            nsh_ += 1
    bmc_.free()
    print('crotch: %d sharp edges round it' % nsh_)
    if nsh_ > 20:
        raise SystemExit(
            'bare: %d sharp edges round the crotch (a fold or a ledge); start seat_fair above the crotch' % nsh_
        )
    Pf_ = np.array([v.co[:] for v in me.vertices])
    wd_ = 0.0
    for zq_ in np.arange(zt_ - 0.10, zt_ - 0.005, 0.01):
        for yq_ in (-0.04, 0.0, 0.04):
            m_ = (np.abs(Pf_[:, 2] - zq_) < 0.004) & (np.abs(Pf_[:, 1] - yq_) < 0.006) & (np.abs(Pf_[:, 0]) < 0.12)
            a_ = np.abs(Pf_[m_ & (Pf_[:, 0] > -0.002), 0])
            b_ = np.abs(Pf_[m_ & (Pf_[:, 0] < 0.002), 0])
            if len(a_) and len(b_):
                wd_ = max(wd_, abs(a_.min() - b_.min()))
    print('crotch: inner thighs differ by at most %.1f mm' % (1000 * wd_))
    tol_ = float(cr_.get('tol', 0.006))
    if wd_ > tol_:
        raise SystemExit(
            'bare: the inner thighs differ by %.1f mm under the crotch (most %.0f)' % (1000 * wd_, 1000 * tol_)
        )
sf2_ = spec.get('seat_fair')
if sf2_ and sf2_.get(
    'arc'
):
    Pf_ = np.array([v.co[:] for v in me.vertices])
    za_, zb_ = sf2_['z']
    zs_ = np.arange(za_, zb_, 0.005)
    fr_ = []
    for sg_ in (1, -1):
        yb_ = [
            Pf_[(np.abs(Pf_[:, 2] - z_) < 0.003) & (Pf_[:, 0] * sg_ > 0) & (np.abs(Pf_[:, 0]) < 0.14), 1].max()
            for z_ in zs_
        ]
        fr_.append((zs_[int(np.argmax(yb_))] - za_) / (zb_ - za_))
    print('seat: fullest %.0f%% and %.0f%% of the way up' % (100 * fr_[0], 100 * fr_[1]))
    if min(fr_) < 0.35:
        raise SystemExit(
            'bare: the seat is fullest %.0f%% of the way up, a point low down (at least 35)' % (100 * min(fr_))
        )
if JS_:
    Pf_ = np.array([v.co[:] for v in me.vertices])
    fl_ = float((lr_ or {}).get('flat_limit', 0.7))
    bad_ = []
    ca_ = float((lr_ or {}).get('cap', 0.075))
    cl_ = float(((lr_ or {}).get('legs') or {}).get('cap', 0.09))
    for ch_, cp_, keep_ in (
        (['upper_arm.L', 'forearm.L'], ca_, lambda q: q['seg'] == 1 or q['g'] > 0.25),
        (['upper_arm.R', 'forearm.R'], ca_, lambda q: q['seg'] == 1 or q['g'] > 0.25),
        (['thigh.L', 'shin.L'], cl_, lambda q: 0.25 < q['g'] < 0.9),
        (['thigh.R', 'shin.R'], cl_, lambda q: 0.25 < q['g'] < 0.9),
    ):
        if not all(b in JS_ for b in ch_):
            continue
        sl_ = [q for q in limb_slices(Pf_, ch_, cp_) if keep_(q)]
        if not sl_:
            continue
        q_ = min(sl_, key=lambda q: q['D'] / q['W'])
        r_ = q_['D'] / q_['W']
        print('limb %s: at its flattest %.2f deep for its width (%.0f%% along)' % (ch_[0], r_, 100 * q_['g']))
        if r_ < fl_:
            bad_.append('%s %.2f at %.0f%%' % (ch_[0], r_, 100 * q_['g']))
        if ch_[0].startswith(
            'upper_arm'
        ):
            uw_ = [math.sqrt(q['W'] * q['D']) for q in sl_ if q['seg'] == 0 and q['g'] > 0.3]
            fw_ = [q for q in sl_ if q['seg'] == 1 and q['g'] < 0.97]
            if uw_ and fw_:
                th_ = min(math.sqrt(q['W'] * q['D']) for q in fw_) / float(np.median(uw_))
                print("limb %s: forearm at its thinnest %.2f of the upper arm's thickness" % (ch_[1], th_))
                if th_ < float((lr_ or {}).get('thin_limit', 0.4)):
                    bad_.append('%s %.2f of the upper arm thick' % (ch_[1], th_))
    if bad_:
        raise SystemExit(
            'bare: flat or thin limbs (depth under %.2f of width, forearm under thin_limit): %s'
            % (fl_, ', '.join(bad_))
        )
wsm_ = spec.get('wrist_seam')
if wsm_ and undress and JS_:
    from collections import deque
    from scipy.spatial import cKDTree as _KDw

    gw_ = float(wsm_.get('gap', 0.015))
    nc_w = int(wsm_.get('cuts', 3))
    aw_ = float(wsm_.get('arm', -0.03))
    for o in [o for o in bpy.data.objects if o.type == 'MESH' and o.name.startswith('hand_')]:
        sd_ = o.name[-1]
        jf_ = JS_.get(FOREARM + sd_)
        if not jf_:
            continue
        h_, t_ = np.array(jf_[0], float), np.array(jf_[1], float)
        ax_ = (t_ - h_) / np.linalg.norm(t_ - h_)
        Mh_ = np.array(o.matrix_world)
        Mhi_ = np.linalg.inv(Mh_)
        bmb_ = bmesh.new()
        bmb_.from_mesh(me)
        bmb_.verts.ensure_lookup_table()
        Pb_ = np.array([v.co[:] for v in bmb_.verts])
        sb_ = (Pb_ - t_) @ ax_
        rb_ = np.linalg.norm(Pb_ - t_ - np.outer(sb_, ax_), axis=1)
        past_ = sb_ > aw_
        seed_ = np.nonzero(past_ & (sb_ < aw_ + 0.01) & (rb_ < 0.05))[0]
        if not len(seed_):
            print('%s: no wrist found to join' % o.name)
            bmb_.free()
            continue
        gone_ = set(seed_.tolist())
        dq_ = deque(seed_.tolist())
        while dq_:
            v_ = bmb_.verts[dq_.popleft()]
            for e_ in v_.link_edges:
                u_ = e_.other_vert(v_).index
                if past_[u_] and u_ not in gone_:
                    gone_.add(u_)
                    dq_.append(u_)
        bmesh.ops.delete(bmb_, geom=[bmb_.verts[i_] for i_ in sorted(gone_)], context='VERTS')
        bd_ = [
            e_
            for e_ in bmb_.edges
            if e_.is_boundary
            and all(
                abs(float((np.array(w_.co) - t_) @ ax_) - aw_) < 0.03 and np.linalg.norm(np.array(w_.co) - t_) < 0.1
                for w_ in e_.verts
            )
        ]
        nb_ = {}
        for e_ in bd_:
            a_, b_ = e_.verts
            nb_.setdefault(a_, []).append(b_)
            nb_.setdefault(b_, []).append(a_)
        if not nb_ or any(len(x_) != 2 for x_ in nb_.values()):
            print("%s: the arm's cut edge is not one clean loop, left as it was" % o.name)
            bmb_.free()
            continue
        st_ = next(iter(nb_))
        loop_ = [st_]
        pv_ = None
        while True:
            nx_ = [x_ for x_ in nb_[loop_[-1]] if x_ is not pv_][0]
            if nx_ is st_:
                break
            pv_ = loop_[-1]
            loop_.append(nx_)
        if len(loop_) != len(nb_):
            print("%s: the arm's cut edge is more than one loop, left as it was" % o.name)
            bmb_.free()
            continue
        ring_ = np.array([v_.co[:] for v_ in loop_])
        bmh_ = bmesh.new()
        bmh_.from_mesh(o.data)
        bmh_.verts.ensure_lookup_table()
        Qh_ = np.array([v.co[:] for v in bmh_.verts]) @ Mh_[:3, :3].T + Mh_[:3, 3]
        sh_ = (Qh_ - t_) @ ax_
        bmesh.ops.delete(bmh_, geom=[bmh_.verts[i_] for i_ in np.nonzero(sh_ < gw_)[0]], context='VERTS')
        he_ = [e_ for e_ in bmh_.edges if e_.is_boundary]
        rl_ = (ring_ - Mh_[:3, 3]) @ Mhi_[:3, :3].T
        nv_ = [bmh_.verts.new(tuple(q_)) for q_ in rl_]
        ne_ = [bmh_.edges.new((nv_[i_], nv_[(i_ + 1) % len(nv_)])) for i_ in range(len(nv_))]
        try:
            br_ = bmesh.ops.bridge_loops(bmh_, edges=he_ + ne_)
        except Exception as ex_:
            print('%s: the hand would not bridge to the arm (%s), left as it was' % (o.name, ex_))
            bmh_.free()
            bmb_.free()
            continue
        rungs_ = [e_ for e_ in br_['edges'] if not (e_.verts[0] in nv_ and e_.verts[1] in nv_) and e_ not in he_]
        if nc_w > 0 and rungs_:
            sub_ = bmesh.ops.subdivide_edges(bmh_, edges=rungs_, cuts=nc_w, use_grid_fill=True)
            inner_ = [v_ for v_ in sub_['geom_inner'] if isinstance(v_, bmesh.types.BMVert)]
            bmesh.ops.triangulate(bmh_, faces=[f_ for f_ in bmh_.faces if len(f_.verts) > 4])
            for _ in range(6):
                bmesh.ops.smooth_vert(bmh_, verts=inner_, factor=0.5, use_axis_x=True, use_axis_y=True, use_axis_z=True)
        for f_ in bmh_.faces:
            f_.smooth = True
        bmh_.normal_update()
        bmh_.to_mesh(o.data)
        bmh_.free()
        o.data.update()
        bmb_.to_mesh(me)
        bmb_.free()
        me.update()
        Qn_ = np.array([v.co[:] for v in o.data.vertices]) @ Mh_[:3, :3].T + Mh_[:3, 3]
        dn_ = _KDw(ring_).query(Qn_)[0]
        st_a = np.clip(dn_ / (2 * (gw_ - aw_)), 0, 1)
        at_ = o.data.attributes.get('seam_t') or o.data.attributes.new('seam_t', 'FLOAT', 'POINT')
        at_.data.foreach_set('value', st_a)
        ra_ = o.data.attributes.get('rest')
        if ra_ is not None:
            ra_.data.foreach_set('vector', np.array([v.co[:] for v in o.data.vertices]).ravel())
        nH_ = len(o.data.vertices)
        Nh_ = np.zeros(nH_ * 3)
        o.data.vertex_normals.foreach_get('vector', Nh_)
        Nh_ = Nh_.reshape(-1, 3) @ Mhi_[:3, :3]
        Nb_ = np.zeros(len(me.vertices) * 3)
        me.vertex_normals.foreach_get('vector', Nb_)
        Nb_ = Nb_.reshape(-1, 3)
        Pb2_ = np.array([v.co[:] for v in me.vertices])
        db_, ib_ = _KDw(Pb2_).query(Qn_)
        fix_ = (db_ < 1e-5) | (st_a >= 1)
        Nh_[db_ < 1e-5] = Nb_[ib_[db_ < 1e-5]]
        Eh_ = np.zeros(len(o.data.edges) * 2, int)
        o.data.edges.foreach_get('vertices', Eh_)
        Eh_ = Eh_.reshape(-1, 2)
        dgh_ = np.maximum(np.bincount(Eh_.ravel(), minlength=nH_), 1)[:, None]
        for _ in range(int(wsm_.get('shade', 30))):
            acc_ = np.zeros_like(Nh_)
            np.add.at(acc_, Eh_[:, 0], Nh_[Eh_[:, 1]])
            np.add.at(acc_, Eh_[:, 1], Nh_[Eh_[:, 0]])
            Nh_ = np.where(fix_[:, None], Nh_, acc_ / dgh_)
        Nh_ = Nh_ @ Mh_[:3, :3].T
        Nh_ /= np.maximum(np.linalg.norm(Nh_, axis=1, keepdims=True), 1e-9)
        o.data.normals_split_custom_set_from_vertices([tuple(q_) for q_ in Nh_])
        print(
            '%s: joined to the forearm at one edge of %d points (%d arm points past the wrist cut away)'
            % (o.name, len(loop_), len(gone_))
        )
if any(isinstance(q_, tuple) for q_ in ears):
    from mathutils.bvhtree import BVHTree as _BVe

    Pe_ = [tuple(v.co) for v in me.vertices]
    bve_ = _BVe.FromPolygons(Pe_, [list(p_.vertices) for p_ in me.polygons], all_triangles=False)
    for q_ in ears:
        if not isinstance(q_, tuple):
            continue
        e_, eo_ = q_
        hug_ = float(e_.get('hug', 0.015))
        nh_ = 0
        if hug_ <= 0:
            continue
        for v_ in eo_.data.vertices:
            loc, nrm, _, dd = bve_.find_nearest(v_.co, hug_)
            if loc is not None and (v_.co - loc).dot(nrm) > 0.001:
                v_.co = loc + nrm * 0.0005
                nh_ += 1
        eo_.data.update()
        print('%s: %d points laid onto the skin they hung just off' % (eo_.name, nh_))
bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(out))
