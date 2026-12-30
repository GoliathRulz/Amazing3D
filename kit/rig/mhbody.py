"""rig/mhbody.py - the kit's MakeHuman base body as numpy points, outside Blender, for the face tools (L1288): the base
mesh, any target, and a spec's body with the same sums as rig/human.py's body_at, so a tool can fit and measure a face
without building it.

Flow: Body(data) reads 3dobjs/base.obj from the CC0 data folder once; body.at(spec) adds the macro targets (gender,
age, muscle, weight, height, proportions, race, bust) and the spec's "detail" targets to the base; body.dense(rel) is
one target as a full offset array; body.group(name) lists one object group's vertices (helper-l-eye, body).
Only MakeHuman's CC0 data is read; none of its code (AGPL) is used.

Works with: rig/human.py (builds the same body in Blender; tools/facefit.py checks the two agree), tools/facefit.py,
tools/facetune.py.
"""

import json
import os
import zipfile

import numpy as np

MACRO_DEFAULTS = [
    ('gender', 1.0),
    ('age', 25),
    ('muscle', 0.5),
    ('weight', 0.5),
    ('height', 0.5),
    ('proportions', 0.5),
    ('race', {'caucasian': 1.0}),
    ('detail', {}),
    ('breast_size', 0.5),
    ('breast_firmness', 0.5),
]
AGES = [(1, 'baby'), (11, 'child'), (25, 'young'), (90, 'old')]


def ends(v):
    """A 0..1 slider's weights on its min, average and max targets."""
    return {'min': max(0.0, 1 - 2 * v), 'average': 1 - abs(2 * v - 1), 'max': max(0.0, 2 * v - 1)}


def ages(y):
    """An age in years as weights on the two age targets either side of it."""
    y = min(max(y, 1), 90)
    for (a, na), (b, nb) in zip(AGES, AGES[1:]):
        if a <= y <= b:
            t = (y - a) / (b - a)
            return {k: v for k, v in {na: 1 - t, nb: t}.items() if v > 1e-6}
    return {}


def both_sides(rel):
    """A target name with `{s}` as its left and right targets, else the name alone."""
    return [rel.replace('{s}', 'l'), rel.replace('{s}', 'r')] if '{s}' in rel else [rel]


def add_build(add, base, g, heights, k, p, props):
    for e, we in heights.items():
        add('macrodetails/height/%s-%sheight' % (base, e), k * we)
    for e, we in props.items():
        add('macrodetails/proportions/%s-%sproportions' % (base, e), k * we)
    if g == 'female':
        for c_, wc in ends(p['breast_size']).items():
            for f_, wf in ends(p['breast_firmness']).items():
                add('breast/%s-%scup-%sfirmness' % (base, c_, f_), k * wc * wf)


def add_mix(add, g, heights, muscle, p, props, weight, wg):
    for a, wa in ages(p['age']).items():
        for race, wr in p['race'].items():
            add('macrodetails/%s-%s-%s' % (race, g, a), wr * wg * wa)
        for m, wm in muscle.items():
            for w_, ww in weight.items():
                base = '%s-%s-%smuscle-%sweight' % (g, a, m, w_)
                k = wg * wa * wm * ww
                add('macrodetails/universal-' + base, k)
                add_build(add, base, g, heights, k, p, props)


class Body:
    """The base mesh and its targets, read from one CC0 data folder."""

    def __init__(self, data):
        """Reads the base mesh's points, faces and groups."""
        self.data = data
        verts, faces, group = [], [], None
        with open(os.path.join(data, '3dobjs', 'base.obj'), encoding='utf-8') as f:
            for ln in f:
                if ln.startswith('v '):
                    verts.append([float(x) for x in ln.split()[1:4]])
                elif ln.startswith('g '):
                    group = ln.split()[1]
                elif ln.startswith('f '):
                    faces.append(([int(w.split('/')[0]) - 1 for w in ln.split()[1:]], group))
        self.base = np.array(verts)
        self.faces = faces
        self._targets = {}

    def target(self, rel):
        """One target as (vertex numbers, offsets), or None when the data folder has no such target."""
        if rel not in self._targets:
            p = os.path.join(self.data, 'targets', rel + '.target')
            t = None
            if os.path.exists(p):
                with open(p, encoding='utf-8') as f:
                    rows = [ln.split() for ln in f if ln.strip() and not ln.startswith('#')]
                if rows:
                    a = np.array(rows, dtype=float)
                    t = (a[:, 0].astype(int), a[:, 1:4])
            self._targets[rel] = t
        return self._targets[rel]

    def dense(self, rel):
        """One target (both sides for a `{s}` name) as an offset for every base point."""
        out = np.zeros_like(self.base)
        for r in both_sides(rel):
            t = self.target(r)
            if t is not None:
                out[t[0]] += t[1]
        return out

    def group(self, name):
        """The vertex numbers of one object group of the base mesh."""
        return np.array(sorted({i for f, g in self.faces if g == name for i in f}))

    def face_packs(self, folder):
        """The talking-face packs' shapes (faceunits01, visemes02 zips in folder) as full offsets, by shape name."""
        out = {}
        for zn, sub in (('faceunits01.zip', 'targets/faceunits/'), ('visemes02.zip', 'targets/visemes/')):
            with zipfile.ZipFile(os.path.join(folder, zn)) as z:
                for n in z.namelist():
                    if n.startswith(sub) and n.endswith('.target'):
                        rows = [
                            ln.split()
                            for ln in z.read(n).decode().splitlines()
                            if ln.strip() and not ln.startswith('#')
                        ]
                        X = np.zeros_like(self.base)
                        if rows:
                            a = np.array(rows, dtype=float)
                            X[a[:, 0].astype(int)] = a[:, 1:4]
                        out[n[len(sub) : -7]] = X
        return out

    def at(self, spec):
        """The body a spec describes: the base with its macro and detail targets added (rig/human.py's sums)."""
        p = {k: spec.get(k, d) for k, d in MACRO_DEFAULTS}
        V = self.base.copy()

        def add(rel, w):
            """Adds one target at a weight."""
            t = self.target(rel)
            if t is not None and w > 1e-6:
                V[t[0]] += w * t[1]

        genders = {k: v for k, v in {'female': 1 - p['gender'], 'male': p['gender']}.items() if v > 1e-6}
        muscle = {k: v for k, v in ends(p['muscle']).items() if v > 1e-6}
        weight = {k: v for k, v in ends(p['weight']).items() if v > 1e-6}
        h, q = p['height'], p['proportions']
        heights = {'min': max(0.0, 1 - 2 * h), 'max': max(0.0, 2 * h - 1)}
        props = {'ideal': max(0.0, 2 * q - 1), 'uncommon': max(0.0, 1 - 2 * q)}
        for g, wg in genders.items():
            add_mix(add, g, heights, muscle, p, props, weight, wg)
        for rel, w in p['detail'].items():
            for r in both_sides(rel):
                add(r, w)
        return V


def load_spec(path, data=None):
    """A spec file and its body, from `data` when given, else the data folder the spec names (from the working
    folder, as rig/human.py reads it)."""
    with open(path, encoding='utf-8') as f:
        spec = json.load(f)
    spec['data'] = os.path.abspath(data or spec['data'])
    body = Body(spec['data'])
    return spec, body, body.at(spec)
