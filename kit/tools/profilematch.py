"""tools/profilematch.py - the head's side profile brought onto the art's own outline (L1460), as a modelling step.

    python3 tools/profilematch.py <blend> <side.png> <side_marks.json> <fit.json> <best.json> <work>
        <out_dir> --facing left|right --python <blender> [--hair side_hair.png] [--pose pose.json] [--laid laid.json]

The tune chooses among MakeHuman's dials, and no mix of them draws every profile: tuned heads kept a forehead
sloping back from a jutting brow and a dent under the lip three times too deep (a pointed chin) while the side
parts, mean gaps, scored about .85 and hid the swing. This step sculpts the profile itself, with the art's outline as
the base: the head is rendered from the side at the tune's best dials (rig/tunerender.py) and laid on the art by the
tune's own fit (tools/facetune.py lay, kept in work/laid.json so every pass lays it the same way). Every edge point
of the head's profile, from FOREHEAD_TOP above the eye corner to THROAT below the chin's foot and within REACH of the
art's front edge, is moved to the art's nearest edge point; where that edge is hair the nearest seen move carries on,
eased off over CARRY; the moves are smoothed over SMOOTH, held within MOST, and rig/profilewarp.py moves the face.
PASSES rounds, then a last measure: out_dir/profilematch.json holds each pass's mean gap and its brow line and chin
line scores (LINES: the LINE_SHARE percentile gap of each stretch, so a swing out and back fails) and each
stretch's bend beside the art's ("bends"), the last as "scores". Every pass runs, and the one with the best line
scores is kept (L1478) unless it bends a stretch past BEND_MOST times the art's own bend and BEND_GROW past its bend at
the start (L1461): an outline score cannot see a kink. The sculpted head is out_dir/painted.blend ("kept" its pass).

Flow: render the side, lay it on the art, move each profile edge point onto the art's, warp; again; score the lines.
Works with: tools/facetune.py (lay, the tune's render and fit), rig/tunerender.py (the render), rig/profilewarp.py
(the warp), tools/facemake.py (step_match runs this after the tune).
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import types

import numpy as np
from PIL import Image
from scipy.spatial import cKDTree

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from facetune import FOREHEAD_TOP, THROAT, TUNERENDER, lay

WARP = os.path.join(HERE, '..', 'rig', 'profilewarp.py')
SMOOTH = 0.03
CARRY = 0.7
REACH = 0.45
MOST = 0.08
SIZE = 768
KEPT = '.kept'
GAPS_FILE = 'profile-gaps.json'
LINES = {'brow line': (-0.45, 0.0), 'chin line': (0.7, 1.0)}
LINE_SHARE = (
    90
)
LINE_COST = 5.0
BEND_SMOOTH = 0.02
BEND_SHARE = 95
BEND_MOST = 1.3
BEND_GROW = 0.10
CLASH_PARTS = {
    'forehead': (-0.7, -0.1),
    'throat': (1.0, 1.35),
}
CLASH = 0.015
CLASH_EASE = 0.1
NEAR_POINT = 0.05
PASSES = 5


def args():
    """Reads the command line: the files, the facing and the Blender to use."""
    p = argparse.ArgumentParser()
    for k in ('blend', 'art', 'marks', 'fit', 'best', 'work', 'out'):
        p.add_argument(k)
    p.add_argument('--facing', default='left')
    p.add_argument('--python', required=True)
    p.add_argument('--hair')
    p.add_argument('--pose')
    p.add_argument('--laid')
    p.add_argument(
        '--other', action='append', default=[]
    )
    return p.parse_args()


def other_art(spec, facing):
    """Another profile's picture, points and hair, turned to face as the side does (an even head's two profiles
    are mirror images): (art, pts, hair mask)."""
    pic, marks, hair, its = spec.split(',')
    art = Image.open(pic).convert('RGBA')
    pts = json.load(open(marks))['pts']
    mask = np.asarray(Image.open(hair).convert('L')) > 127
    if its != facing:
        W = art.size[0]
        art, mask = art.transpose(Image.FLIP_LEFT_RIGHT), mask[:, ::-1]
        pts = {k: [W - 1 - v[0], v[1]] for k, v in pts.items()}
    return art, pts, mask


def side_render(a):
    """The head rendered from the side at the tune's best dials; the render's folder."""
    os.makedirs(a.work, exist_ok=True)
    sets = os.path.join(a.work, 'sets.json')
    json.dump([json.load(open(a.best))], open(sets, 'w'))
    env = dict(os.environ, **({'POSE': a.pose} if a.pose else {}))
    cmd = [a.python, TUNERENDER, '--', a.blend, a.work, str(SIZE), a.tag, str(a.yaw), sets]
    subprocess.run(cmd, env=env, capture_output=True, check=False)
    return os.path.join(a.work, '0')


def to_world(a, rdir):
    """A function taking an art pixel to (along the view's axis from the world's origin, height) in metres, by the
    lay's inverse."""
    cam = json.load(open(os.path.join(rdir, 'cam.json')))
    px, res, cz = cam['res'] / cam['ortho'], cam['res'], cam['centre'][2]
    s, t, mc, ac = a.laid
    rot = np.array([[np.cos(t), -np.sin(t)], [np.sin(t), np.cos(t)]])

    def world(q):
        """Art pixel q in metres: along the render's axis from its centre, and up."""
        p = rot.T @ ((np.asarray(q, float) - ac) / s) + mc
        return (p[0] - res / 2) / px + base, cz - (p[1] - res / 2) / px

    r = np.radians(cam['views'][a.tag]['yaw'])
    base = cam['centre'][0] * np.cos(r) + cam['centre'][1] * np.sin(r)
    return world


def edge(mask):
    """A mask's edge pixels, as (x, y) rows."""
    inner = mask.copy()
    inner[1:-1, 1:-1] = mask[1:-1, 1:-1] & mask[:-2, 1:-1] & mask[2:, 1:-1] & mask[1:-1, :-2] & mask[1:-1, 2:]
    y, x = np.nonzero(mask & ~inner)
    return np.stack([x, y], 1)


def face_side(P, A, pts, facing, h):
    """The edge pixels on the face's side of the profile: rows from FOREHEAD_TOP above the eye corner to THROAT below
    the chin's foot, and within REACH of the art's front edge on that row."""
    y0, y1 = pts['33'][1] - FOREHEAD_TOP * h, pts['152'][1] + THROAT * h
    keep = (P[:, 1] >= y0) & (P[:, 1] <= y1)
    fronts = {}
    for y in range(max(0, int(y0)), min(A.shape[0], int(y1) + 1)):
        x = np.nonzero(A[y])[0]
        if len(x):
            fronts[y] = x.min() if facing == 'left' else x.max()
    near = np.array([y in fronts and abs(x - fronts[y]) <= REACH * h for x, y in P])
    return P[keep & near]


def moves(a, art, mod, pts, world):
    """Each head edge point (metres: along the view's axis, up) and its move to the nearest art edge point, with the
    points whose nearest art edge is hair left out."""
    A, M = np.asarray(art)[..., 3] > 128, np.asarray(mod)[..., 3] > 128
    hair = a.hair_mask if a.hair_mask is not None else np.zeros_like(A)
    h = max(1.0, pts['152'][1] - pts['33'][1])
    EA, EM = face_side(edge(A), A, pts, a.facing, h), face_side(edge(M), A, pts, a.facing, h)
    if not len(EA) or not len(EM):
        return [], [], h
    _, near = cKDTree(EA).query(EM)
    src, mv = [], []
    for p, q in zip(EM, EA[near]):
        covered = hair[max(0, q[1] - 2) : q[1] + 3, max(0, q[0] - 2) : q[0] + 3].any()
        src.append(world(p))
        mv.append(np.full(2, np.nan) if covered else np.subtract(world(q), world(p)))
    return np.array(src), np.array(mv), h


def carry(src, mv, world_h):
    """The moves where the art's edge is hair: the nearest measured move, eased to nothing over CARRY away from it
    (left out, the skin under the hair stayed and the forehead stood out in a ledge where the hair began)."""
    ok = ~np.isnan(mv[:, 0])
    if not ok.any():
        return np.zeros_like(mv)
    tree = cKDTree(src[ok])
    out = mv.copy()
    for i in np.nonzero(~ok)[0]:
        d, j = tree.query(src[i])
        t = float(np.clip(1 - d / (CARRY * world_h), 0, 1))
        out[i] = mv[ok][j] * t * t * (3 - 2 * t)
    return out


def smooth(src, mv, world_h):
    """Each point's move averaged over its neighbours within SMOOTH and held within MOST."""
    tree = cKDTree(src)
    out = np.array([mv[tree.query_ball_point(p, SMOOTH * world_h)].mean(0) for p in src])
    size = np.linalg.norm(out, axis=1)[:, None]
    return out * np.minimum(1, MOST * world_h / np.maximum(size, 1e-9))


def bend(mask, pts, h, facing, span):
    """How sharply the front line of a profile mask bends over span (eye corner 0, chin's foot 1): the BEND_SHARE
    percentile of its smoothed line's second difference, in eye corner to chin heights."""
    y0 = pts['33'][1]
    rows = np.arange(int(y0 + span[0] * h), int(y0 + span[1] * h) + 1)
    rows = rows[(rows >= 0) & (rows < mask.shape[0])]
    xs = [np.nonzero(mask[y])[0] for y in rows]
    line = np.array([(x.min() if facing == 'left' else x.max()) if len(x) else np.nan for x in xs], float)
    if len(line) < 5 or np.isnan(line).any():
        return 0.0
    k = max(1, int(BEND_SMOOTH * h))
    line = np.convolve(np.pad(line, k, mode='edge'), np.ones(2 * k + 1) / (2 * k + 1), 'valid')
    if len(line) <= 2 * k:
        return 0.0
    d2 = line[2 * k :] - 2 * line[k:-k] + line[: -2 * k]
    return float(np.percentile(np.abs(d2), BEND_SHARE) * h / k**2)


def kinks(art, mod, pts, facing):
    """Each LINES stretch's bend: [the laid model's, the art's]."""
    A, M = np.asarray(art)[..., 3] > 128, np.asarray(mod)[..., 3] > 128
    h = max(1.0, pts['152'][1] - pts['33'][1])
    return {
        n: [round(bend(M, pts, h, facing, sp), 4), round(bend(A, pts, h, facing, sp), 4)] for n, sp in LINES.items()
    }


def kinked(start, after):
    """Whether the passes so far bent any stretch past BEND_MOST times the art's own bend and past BEND_GROW more than
    it was at the start (L1478: a pass that grew a bend 3% was undone and the passes stopped, the side never sculpted)."""
    return any(
        mb > BEND_MOST * ab and mb > (1 + BEND_GROW) * start['bends'][n][0] for n, (mb, ab) in after['bends'].items()
    )


def merit(score):
    """A pass's worth: its lines' mean score (a line with no rows left out), else its mean gap's opposite."""
    lines = [score[n] for n in LINES if score.get(n) is not None]
    return float(np.mean(lines)) if lines else -score['mean gap']


def other_moves(a, o, idx, rdir, src):
    """Another profile's moves for the side's edge points src: the render laid on that picture by its own held fit,
    each point taking the move of the nearest of that picture's edge points (nan where it is hair or none is near)."""
    art, pts, mask = o['art'], o['pts'], o['hair']
    ns = types.SimpleNamespace(tag=a.tag, laid=o.get('laid'))
    laid = lay(ns, rdir, idx, art, pts)
    if laid is None:
        return np.full_like(src, np.nan)
    o['laid'] = ns.laid
    view = types.SimpleNamespace(**{**vars(a), 'laid': ns.laid, 'hair_mask': mask})
    osrc, omv, _ = moves(view, art, laid[0], pts, to_world(view, rdir))
    if not len(osrc):
        return np.full_like(src, np.nan)
    d, j = cKDTree(osrc).query(src)
    out = omv[j].copy()
    out[d > NEAR_POINT * abs(osrc[:, 1].max() - osrc[:, 1].min())] = np.nan
    return out


def halfway(a, idx, rdir, src, mv, world_h, v_of):
    """Where the other profiles clash with the side by more than CLASH over a CLASH_PARTS stretch (L1467), every
    point there takes the mean of the profiles' moves: the halfway line the owner chose. Returns the moves and
    {part: {"clash", "halfway"}} for each stretch that clashed."""
    if not a.others:
        return mv, {}
    alls = [mv] + [other_moves(a, o, idx, rdir, src) for o in a.others]
    stack = np.stack(alls)
    seen = ~np.isnan(stack[..., :1])
    mean = np.where(seen, stack, 0).sum(0) / np.maximum(seen.sum(0), 1)
    mean[~seen.any(0)[:, 0]] = np.nan
    v = v_of(src)
    out, found = mv.copy(), {}
    for part, (lo, hi) in CLASH_PARTS.items():
        on = (v >= lo) & (v <= hi)
        ease = np.clip(1 - np.maximum(lo - v, v - hi) / CLASH_EASE, 0, 1)
        both = on & ~np.isnan(alls[0][:, 0]) & np.all([~np.isnan(m[:, 0]) for m in alls[1:]], 0)
        if not both.any():
            continue
        clash = float(np.mean([np.linalg.norm(m[both] - alls[0][both], axis=1).mean() for m in alls[1:]]) / world_h)
        a.clashed.setdefault(part, clash > CLASH)
        if not a.clashed[part]:
            continue
        near = (ease > 0) & ~np.isnan(mean[:, 0]) & ~np.isnan(mv[:, 0])
        out[near] = mv[near] + ease[near, None] * (mean[near] - mv[near])
        out[on & np.isnan(mv[:, 0])] = mean[on & np.isnan(mv[:, 0])]
        gap = np.linalg.norm(mean[both], axis=1) / world_h
        found[part] = {
            'clash': round(clash, 4),
            'halfway': round(max(0.0, 1 - LINE_COST * float(np.percentile(gap, LINE_SHARE))), 4),
        }
    return out, found


def measure(a, art, pts, idx, rdir):
    """One pass's moves: the side render laid on the art (by the held fit, or a new one kept in work/laid.json), its
    profile edge, each edge point's move, carried under the hair and smoothed; with the mean measured gap."""
    ns = types.SimpleNamespace(tag=a.tag, laid=a.laid)
    laid = lay(ns, rdir, idx, art, pts)
    if laid is None:
        sys.exit('profilematch: the side render is missing')
    a.laid = ns.laid
    s_, t_, mc, ac = a.laid
    fit = {'scale': s_, 'turn': t_, 'model': [float(v) for v in mc], 'art': [float(v) for v in ac]}
    json.dump(fit, open(os.path.join(a.work, 'laid.json'), 'w'), indent=1)
    world = to_world(a, rdir)
    src, mv, _ = moves(a, art, laid[0], pts, world)
    if not len(src):
        sys.exit('profilematch: no profile edge to match')
    world_h = abs(world(pts['33'])[1] - world(pts['152'])[1])
    eye_z = world(pts['33'])[1]
    score = {}
    mv, score['clash'] = halfway(a, idx, rdir, src, mv, world_h, lambda P: (eye_z - P[:, 1]) / world_h)
    ok = ~np.isnan(mv[:, 0])
    seen = np.linalg.norm(mv[ok], axis=1) / world_h
    v = (eye_z - src[ok, 1]) / world_h
    score['mean gap'] = float(seen.mean()) if len(seen) else 0.0
    for name, (lo, hi) in LINES.items():
        on = seen[(v >= lo) & (v <= hi)]
        score[name] = round(max(0.0, 1 - LINE_COST * float(np.percentile(on, LINE_SHARE))), 4) if len(on) else None
    score['bends'] = kinks(art, laid[0], pts, a.facing)
    mv = smooth(src, carry(src, mv, world_h), world_h)
    turned = json.load(open(os.path.join(rdir, 'cam.json')))['views'][a.tag]['yaw']
    gaps = {'h': world_h, 'axis_yaw': turned, 'points': src.tolist(), 'moves': mv.tolist()}
    return gaps, score


def warp_pass(a, gaps, out):
    """One warp of the current head (a.blend) by gaps into out."""
    json.dump(gaps, open(os.path.join(a.work, GAPS_FILE), 'w'))
    cmd = [a.python, WARP, '--', a.blend, out, os.path.join(a.work, GAPS_FILE)]
    done = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if done.returncode:
        sys.exit('profilematch: the warp failed: ' + done.stderr.strip()[-400:])
    a.blend = out


def start(a):
    """Reads the held lay and readies the out folder with the files the renders read beside the blend."""
    a.tag, a.yaw = ('side', 90) if a.facing == 'left' else ('left', 270)
    held = json.load(open(a.laid)) if a.laid else None
    a.laid = (held['scale'], held['turn'], np.array(held['model']), np.array(held['art'])) if held else None
    a.hair_mask = np.asarray(Image.open(a.hair).convert('L')) > 127 if a.hair else None
    a.clashed = {}
    a.others = [dict(zip(('art', 'pts', 'hair'), other_art(o, a.facing))) for o in a.other]
    shutil.rmtree(a.out, ignore_errors=True)
    os.makedirs(a.out)
    for f in os.listdir(os.path.dirname(a.blend)):
        if f.endswith('.json'):
            shutil.copy(os.path.join(os.path.dirname(a.blend), f), a.out)


def main():
    """Measures the profile's gaps and warps the blend to close them, PASSES times, keeping the best pass that does not
    kink a line."""
    a = args()
    start(a)
    art = Image.open(a.art).convert('RGBA')
    pts = json.load(open(a.marks))['pts']
    idx = json.load(open(a.fit))['idx']
    out, log, best = os.path.join(a.out, 'painted.blend'), [], None
    for n in range(PASSES + 1):
        gaps, score = measure(a, art, pts, idx, side_render(a))
        print('profilematch: pass %d, %s' % (n, json.dumps(score)), flush=True)
        log.append(score)
        if not kinked(log[0], score) and (best is None or merit(score) > merit(log[best])):
            best = n
            shutil.copy(a.blend, out + KEPT)
        if n == PASSES:
            break
        warp_pass(a, gaps, out)
    shutil.copy(out + KEPT, out)
    print('profilematch: kept pass %d of %d' % (best, PASSES), flush=True)
    for left in (out + KEPT, out + '1'):
        if os.path.exists(left):
            os.remove(left)
    rep = {'passes': log, 'kept': best, 'scores': log[best]}
    json.dump(rep, open(os.path.join(a.out, 'profilematch.json'), 'w'), indent=1)


if __name__ == '__main__':
    main()
