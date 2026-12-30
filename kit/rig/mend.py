import bmesh


def queue_open_edges(seen, st, v):
    for e2 in v.link_edges:
        if e2.is_boundary and e2.index not in seen:
            seen.add(e2.index)
            st.append(e2)


def _loops(bm):
    seen = set()
    out = []
    for e in bm.edges:
        if not e.is_boundary or e.index in seen:
            continue
        st = [e]
        cp = []
        seen.add(e.index)
        while st:
            a = st.pop()
            cp.append(a)
            for v in a.verts:
                queue_open_edges(seen, st, v)
        out.append(cp)
    return out


def mend_degenerate(bm, area=1e-9):
    """Collapse the shortest edge of every face with no area. glbcheck drops such a face, so its edges read as open:
    the slits beside all ten unicorns' cheeks were 2 mm needles the decimation left (S133). Returns how many went."""

    def _line(f):
        vs = [v.co for v in f.verts]
        n = len(vs)
        return any(((vs[(i + 1) % n] - vs[i]).cross(vs[(i + 2) % n] - vs[i])).length < 2 * area for i in range(n))

    sl = [f for f in bm.faces if len(f.verts) > 3 and _line(f)]
    if sl:
        bmesh.ops.triangulate(bm, faces=sl, quad_method='BEAUTY', ngon_method='BEAUTY')
    gone = 0
    for _ in range(10):
        z = [f for f in bm.faces if f.calc_area() < area]
        if not z:
            break
        used = set()
        pick = []
        for f in z:
            e = min(f.edges, key=lambda e: e.calc_length())
            if e.verts[0] in used or e.verts[1] in used:
                continue
            used |= set(e.verts)
            pick.append(e)
        bmesh.ops.collapse(bm, edges=pick, uvs=True)
        gone += len(z)
    return gone


def note_speck(f, seen, specks):
    if f in seen:
        return specks
    st = [f]
    cp = []
    seen.add(f)
    while st:
        a = st.pop()
        cp.append(a)
        for e in a.edges:
            for f2 in e.link_faces:
                if f2 not in seen:
                    seen.add(f2)
                    st.append(f2)
    if len(cp) <= 8:
        specks += cp
    return specks


def note_tip(tips, v):
    if len(v.link_faces) == 1 and sum(e.is_boundary for e in v.link_edges) == 2:
        opp = [e for e in v.link_faces[0].edges if v not in e.verts]
        if opp and all(len(e.link_faces) > 2 for e in opp):
            tips.append(v)


def trim_flaps(bm, gone):
    for _ in range(6):
        bm.edges.index_update()
        tips = []
        for v in bm.verts:
            note_tip(tips, v)
        tipset = set(tips)
        flat = [
            f
            for f in bm.faces
            if any(e.is_boundary for e in f.edges)
            and all(e.is_boundary or len(e.link_faces) > 2 for e in f.edges)
            and not any(v in tipset for v in f.verts)
        ]
        if not tips and not flat:
            break
        gone += len(tips) + len(flat)
        if tips:
            bmesh.ops.delete(bm, geom=tips, context='VERTS')
        if flat:
            bmesh.ops.delete(bm, geom=flat, context='FACES_ONLY')
        loose = [v for v in bm.verts if not v.link_faces]
        if loose:
            bmesh.ops.delete(bm, geom=loose, context='VERTS')
    return gone


def mend_flaps(bm):
    """Take off every face that hangs on an edge with two faces already. Returns how many faces went."""
    gone = 0
    seen = {}
    bm.verts.index_update()
    for f in bm.faces:
        seen.setdefault(frozenset(v.index for v in f.verts), []).append(f)
    twins = [f for fs in seen.values() if len(fs) > 1 for f in fs]
    if twins:
        bmesh.ops.delete(bm, geom=twins, context='FACES')
        gone += len(twins)
    gone = trim_flaps(bm, gone)
    seen = set()
    specks = []
    for f in bm.faces:
        specks = note_speck(f, seen, specks)
    if specks:
        bmesh.ops.delete(bm, geom=specks, context='FACES')
        gone += len(specks)
    return gone


def face_down(nf, uvl):
    for f in nf:
        f.normal_update()
        if f.normal.z > 0:
            f.normal_flip()
        if uvl is None:
            continue
        for l in f.loops:
            src = next((l2 for l2 in l.vert.link_loops if l2.face not in nf), None)
            if src is not None:
                l[uvl].uv = src[uvl].uv.copy()


def close_ground(bm, top=0.03):
    """Close every open loop lying wholly under `top` metres (a sole) flat. Returns how many loops were closed."""
    uvl = bm.loops.layers.uv.active
    n = 0
    for cp in _loops(bm):
        if max(v.co.z for e in cp for v in e.verts) >= top:
            continue
        nf = [
            g
            for g in bmesh.ops.triangle_fill(bm, use_beauty=True, use_dissolve=False, edges=cp)['geom']
            if isinstance(g, bmesh.types.BMFace)
        ]
        if not nf:
            continue
        n += 1
        face_down(nf, uvl)
    return n
