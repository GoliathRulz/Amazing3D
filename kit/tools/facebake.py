"""tools/facebake.py - paints a fitted human's face from its art onto the body's UV map, with no hair on the skin
(L1310). The front picture paints what faces the camera, the profile (both cheeks, the far one its mirror) paints the
sides of the head, never the nose or the eye sockets; hair, background and the picture's own light stay off.

    python3 tools/facebake.py <spec.json> <fit.json> <art.png> <art_marks.json> <out.png>
        [--size 4096] [--hairseg seg.npz] [--hairmesh] [--side-weight 1] [--side-x 0.3] [--tone 0.4] [--data dir]

fit.json is tools/facefit.py's answer (its face points tie the body to the art; with a profile, its "side", "s1",
"side_ty" and "side_off" place the profile); art_marks.json is tools/mpmarks.py's 478 points on the art's front face;
--hairseg is tools/hairseg.py's masks of the same picture (hair, face skin): every strand over the skin is left out, and only the
art's face skin, kept back from the hairline, is painted from. --hairmesh says the build has hair of its own, so the
art's forehead above the brows is not painted (a hair cap would be). --tone draws the face's broad tone that far to
the base skin.
Flow: the fitted body is laid on the art by a similarity of its face points; a depth buffer keeps only what each view
sees; the picture's light is evened (skin over its own wide blur) and green spill taken out, the cheeks lifted to
ALBEDO but never by more than ALBEDO_GAIN (a dark skin keeps its depth), and a skin the fixed colour rule misses is
found by the cheek's own colour (SKIN_FOUND); the better lit half of the face is mirrored over the other; each UV
triangle takes the front picture (weighted by how much it faces the camera) and the profile (by how much it faces
sideways, only past --side-x eye widths from the middle, a profile pixel under SIDE_DARK of the skin round it takes
the colour of the skin round it: a brow seen side on ran down the temple, and so does one a little redder than the skin
round it in the brow band, as a light red brow is barely darker); holes take the colour round them; the soft edge carries the
nearest painted colour (no black texels under part alpha); the scalp takes the hair's root colour (only without
--hairmesh).
Writes out.png (RGBA, the face paint; clear where the base skin shows) and out.png.json ({"skin": [r, g, b]}, the
base skin colour the paint eases to). Exit 1 when a file is missing.

Works with: tools/facefit.py (the fit), tools/mpmarks.py (the art's points), tools/hairseg.py (the hair mask),
tools/hairspot.py (checks the result for stray hair), rig/mhbody.py (the body and its UV map).
"""

import argparse
import json
import os
import sys
from types import SimpleNamespace

import numpy as np
from PIL import Image, ImageDraw
from scipy.interpolate import RBFInterpolator
from scipy.ndimage import (
    binary_closing,
    binary_dilation,
    binary_fill_holes,
    binary_opening,
    distance_transform_edt,
    gaussian_filter,
)

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'rig'))
import mhbody

OVAL = [10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378, 400, 377, 152, 148, 176, 149]
OVAL += [150, 136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109]
KEEP_RINGS = (
    [70, 63, 105, 66, 107, 55, 65, 52, 53, 46],
    [300, 293, 334, 296, 336, 285, 295, 282, 283, 276],
    [33, 160, 158, 133, 153, 144, 163, 7],
    [263, 387, 385, 362, 380, 373, 390, 249],
    [61, 40, 37, 0, 267, 270, 291, 321, 314, 17, 84, 91],
)
ALBEDO = 165.0
ALBEDO_GAIN = 1.22
SHINE_FROM, SHINE_SPAN, SHINE_ROUND, SHINE_FILL, SHINE_PAD = 0.06, 0.12, 0.35, 0.05, 0.08
SHINE_KEEP = ((33, 133, 159, 145), (362, 263, 386, 374), (61, 291, 0, 17))
SHINE_GRAIN = (0.85, 1.15)
SKIN_FOUND = 0.3
SEAM_BAND = 1 / 128.0
UNDER = 0.3
MOUTH_KEEP = (0.15, 0.25)
SIDE_DARK = 0.8
SIDE_GROW = 0.15
SIDE_BROW_RED = 0.04
BROW = [70, 63, 105, 66, 107, 300, 293, 334, 296, 336]
FEATURE_SOFT = (
    0.25
)
EYE_RIMS = (
    [33, 7, 163, 144, 145, 153, 154, 155, 133, 173, 157, 158, 159, 160, 161, 246],
    [263, 249, 390, 373, 374, 380, 381, 382, 362, 398, 384, 385, 386, 387, 388, 466],
)
LASH_BAND, LASH_STRAND = 0.45, 8.0
LASH_THICK = 2
LINER_BAND = (
    0.15
)
EYE_GUARD = 0.45
FAINT_WEIGHT = 0.01
SOCKET_SEED = (0.129, 0.590)
SOCKET = np.array([205, 196, 190.0])
NEAR_HAIR, HAIR_DARK = 0.08, 0.7
MOUTH_REACH = 0.25
ART_CORNER = (0.05, 0.03, 0.6)
MOUTH_SHIFT_MAX = 0.15
MIRROR_DETAIL = 0.012
NOSE_WING = ([48, 64, 98, 278, 294, 327], 0.07)
EYE_MATCH = (33, 263, 133, 362)
EYE_HELD = (1, 4, 98, 327, 61, 291, 152, 168, 234, 454, 10)
EDGE_BAND, EDGE_FLOOR, EDGE_DROP = (0.03, 0.08), 0.03, 0.2
BROW_PAD = 0.05
BROW_REACH = (0.04, 0.09)
HAIR_DEFAULT = np.array([90, 60, 40.0])


def parse(argv):
    """Reads the command line into its named options."""
    p = argparse.ArgumentParser(description='Paints a fitted face from its art onto the UV map.')
    for n in ('spec', 'fit', 'art', 'marks', 'out'):
        p.add_argument(n)
    p.add_argument('--size', type=int, default=4096)
    p.add_argument('--hairseg')
    p.add_argument('--hairmesh', action='store_true')
    p.add_argument('--side-weight', type=float, default=1.0)
    p.add_argument('--side-x', type=float, default=0.3)
    p.add_argument('--tone', type=float, default=0.4)
    p.add_argument('--data')
    p.add_argument('--brow-shift')
    return p.parse_args(argv)


def skin_tris(data):
    """The skin's triangles as (vertex numbers, UV numbers) and the UV points, read from the base mesh."""
    T, tris, g = [], [], None
    with open(os.path.join(data, '3dobjs', 'base.obj'), encoding='utf-8') as f:
        for ln in f:
            if ln.startswith('vt '):
                T.append([float(x) for x in ln.split()[1:3]])
            elif ln.startswith('g '):
                g = ln.split()[1]
            elif ln.startswith('f ') and g == 'body':
                it = [w.split('/') for w in ln.split()[1:]]
                v, t = [int(q[0]) - 1 for q in it], [int(q[1]) - 1 for q in it]
                for a, b, c in ((0, 1, 2), (0, 2, 3)) if len(v) == 4 else ((0, 1, 2),):
                    tris.append(([v[a], v[b], v[c]], [t[a], t[b], t[c]]))
    return tris, np.array(T)


def raster(P2, f):
    """Calls f(x, y, barycentric) for every pixel centre inside the triangle P2 (three 2D points)."""
    x0, y0 = np.floor(P2.min(0)).astype(int)
    x1, y1 = np.ceil(P2.max(0)).astype(int)
    xs, ys = np.meshgrid(np.arange(x0, x1 + 1), np.arange(y0, y1 + 1))
    q = np.c_[xs.ravel(), ys.ravel()] + 0.5
    m = np.array([[P2[1, 0] - P2[0, 0], P2[2, 0] - P2[0, 0]], [P2[1, 1] - P2[0, 1], P2[2, 1] - P2[0, 1]]])
    if abs(np.linalg.det(m)) < 1e-9:
        return
    lam = np.linalg.solve(m, (q - P2[0]).T).T
    b = np.c_[1 - lam.sum(1), lam]
    ok = (b >= -1e-4).all(1)
    f(xs.ravel()[ok], ys.ravel()[ok], b[ok])


def depth(tris, V, proj, dist, W, H):
    """The nearest surface at each art pixel through the view `proj`, nearness measured by `dist` (largest wins)."""
    zb = np.full((H, W), -1e9, np.float32)
    for v, _ in tris:
        P, z = proj(V[v]), dist(V[v])

        def put(x, y, b, z=z):
            """Keeps the nearest depth at each pixel."""
            k = (x >= 0) & (x < W) & (y >= 0) & (y < H)
            np.maximum.at(zb, (y[k], x[k]), b[k] @ z)

        raster(P, put)
    return zb


def even_light(art, A, r):
    """The art with its painted light evened, green spill out and the cheeks at ALBEDO; the skin mask; the face's
    skin pixels before any of that."""
    L = art.mean(2)
    sk = (art[..., 0] > art[..., 1] + 10) & (art[..., 1] > 0.66 * art[..., 0])
    sk &= (art[..., 2] > 0.5 * art[..., 0]) & (art[..., 1] > 60)
    box = np.zeros_like(sk)
    box[int(A[1, 1] - 1.2 * r) : int(A[13, 1]), int(A[234, 0]) : int(A[454, 0])] = True
    if sk[box].mean() < SKIN_FOUND:
        m = np.median(art[box & (art[..., 0] > art[..., 1])], 0) + 1
        sk = (np.abs(art[..., 0] / (art[..., 1] + 1) - m[0] / m[1]) < 0.25 * m[0] / m[1]) & (art[..., 0] > art[..., 1])
        sk &= np.abs(art[..., 1] / (art[..., 2] + 1) - m[1] / m[2]) < 0.35 * m[1] / m[2]
        sk &= (L > 0.35 * m.mean()) & (L < 1.8 * m.mean())
    low = gaussian_filter(L * sk, r / 2) / (gaussian_filter(sk.astype(np.float32), r / 2) + 1e-3)
    gain = np.clip((np.median(L[sk]) / np.maximum(low, 1)) ** 0.8, 0.6, 1.8)
    flat = art * gain[..., None]
    R_, G_, B_ = flat[..., 0], flat[..., 1], flat[..., 2]
    flat[..., 1] = np.minimum(G_, B_ + 0.45 * np.maximum(R_ - B_, 0) + 6)
    flat[..., 1] = np.minimum(flat[..., 1], 0.84 * R_ + 4)
    cheek = sk.copy()
    cheek[: int(A[1, 1] - 0.3 * r * 4)] = False
    cheek[int(A[13, 1]) :] = False
    own = np.median(flat[cheek].mean(1))
    flat = unshine(flat, sk, A, r)
    return np.clip(flat * (min(ALBEDO, ALBEDO_GAIN * own) / own), 0, 255), sk, L


def unshine(flat, sk, A, r):
    """The art's painted shine taken out of the skin (L1479): a spot both lighter and less coloured than the skin
    round it (SHINE_FROM brighter, its saturation lower) goes back to that skin's brightness, by how far it is past
    each over SHINE_SPAN. The eyes and lips keep theirs. Painted as colour, a nose tip's shine rendered as a pale grey
    spot once the render's own light lay over it."""
    Lf = flat.mean(2)
    sat = (flat.max(2) - flat.min(2)) / np.maximum(flat.max(2), 1)
    near = gaussian_filter(sk.astype(np.float32), SHINE_FILL * r) > 0.3
    for ids in SHINE_KEEP:
        lo, hi = A[list(ids)].min(0) - SHINE_PAD * r, A[list(ids)].max(0) + SHINE_PAD * r
        near[int(lo[1]) : int(hi[1]), int(lo[0]) : int(hi[0])] = False
    wt = gaussian_filter(near.astype(np.float32), SHINE_ROUND * r) + 1e-3
    round_L = gaussian_filter(Lf * near, SHINE_ROUND * r) / wt
    round_sat = gaussian_filter(sat * near, SHINE_ROUND * r) / wt
    w = np.clip((Lf / np.maximum(round_L, 1) - 1 - SHINE_FROM) / SHINE_SPAN, 0, 1)
    w *= np.clip((round_sat - sat) / (SHINE_SPAN * np.maximum(round_sat, 1e-3)), 0, 1) * near
    w = gaussian_filter(w, SHINE_FILL * r)[..., None]
    skin = np.stack([gaussian_filter(flat[..., c] * near, SHINE_ROUND * r) / wt for c in range(3)], -1)
    grain = np.clip(Lf / np.maximum(gaussian_filter(Lf, SHINE_FILL * r), 1), *SHINE_GRAIN)[..., None]
    return flat * (1 - w) + skin * grain * w


def masks(a, art, A, W, H, r):
    """Where the front picture may paint: the face oval (soft), the forehead band, strands, the kept features, the
    face skin the hair segmenter allows, and the segmenter's own hair."""
    top_, fh = A[10], np.linalg.norm(A[152] - A[10])
    hw = 0.5 * abs(A[454, 0] - A[234, 0])
    oc = A[OVAL].mean(0)
    mk = Image.new('L', (W, H), 0)
    d = ImageDraw.Draw(mk)
    d.polygon([tuple(oc + (A[i] - oc) * [0.88, 0.95]) for i in OVAL], fill=255)
    if not a.hairmesh:
        d.polygon(
            [
                (top_[0] - 0.62 * hw, A[105, 1]),
                (top_[0] - 0.55 * hw, top_[1] - 0.35 * fh),
                (top_[0] + 0.55 * hw, top_[1] - 0.35 * fh),
                (top_[0] + 0.62 * hw, A[334, 1]),
            ],
            fill=255,
        )
    fore = np.zeros((H, W), bool)
    if not a.hairmesh:
        fore[: int(min(A[105, 1], A[334, 1])) + 1] = True
    mk = gaussian_filter(np.asarray(mk).astype(np.float32), r)
    red = (art[..., 0] - art[..., 1]) / np.maximum(art[..., 0], 1)
    strand = gaussian_filter(((red - gaussian_filter(red, 6)) > 0.05).astype(np.float32), 1.5) > 0.2
    prot = Image.new('L', (W, H), 0)
    dp = ImageDraw.Draw(prot)
    for grp in KEEP_RINGS:
        c_ = A[grp].mean(0)
        dp.polygon([tuple(c_ + (p_ - c_) * 1.6) for p_ in A[grp]], fill=255)
    for rim in EYE_RIMS:
        P = A[rim]
        c_, wide = P.mean(0), np.linalg.norm(P[0] - P[8])
        dp.polygon(
            [tuple(c_ + (p_ - c_) * (1 + EYE_GUARD * wide / max(np.linalg.norm(p_ - c_), 1e-3))) for p_ in P], fill=255
        )
    prot = (np.asarray(prot) > 0) | brow_guard(A, W, H)
    if a.hairseg:
        z = np.load(a.hairseg)
        gw = max(2.0, 0.012 * fh)
        hseg = gaussian_filter((np.squeeze(z['hair']).astype(np.float32) > 0.25).astype(np.float32), gw) > 0.08
        print('facebake: %d art pixels of hair kept off the skin (grown %.1f px)' % (int(hseg.sum()), gw))
        strand &= gaussian_filter(hseg.astype(np.float32), NEAR_HAIR * fh) > 0.02
        strand |= hseg
        faceok = (np.squeeze(z['face']).astype(np.float32) > 0.5) & ~hseg
        faceok = gaussian_filter(faceok.astype(np.float32), max(2.0, 0.03 * fh)) > 0.9
        Lm, fo = art.mean(-1), faceok.astype(np.float32)
        loc = gaussian_filter(Lm * fo, 0.05 * fh) / (gaussian_filter(fo, 0.05 * fh) + 1e-3)
        near = gaussian_filter(hseg.astype(np.float32), NEAR_HAIR * fh) > 0.02
        strand |= near & (Lm < HAIR_DARK * loc)
    else:
        faceok, hseg = np.ones((H, W), bool), np.zeros((H, W), bool)
    strand &= ~(prot & ~hseg)
    return mk, fore, strand, faceok, prot & ~hseg


def brow_guard(A, W, H):
    """The brows themselves, kept from the strand rule (L1502): each brow ring drawn as it is and grown BROW_PAD eye
    corner spans. The ring scaled from its middle missed an arched brow's underside halfway out and its tail, and the
    dark brow there, by the hair, was taken for strands: a step under the brow and a clipped tail."""
    browed = Image.new('L', (W, H), 0)
    for grp in KEEP_RINGS[:2]:
        ImageDraw.Draw(browed).polygon([tuple(A[i, :2]) for i in grp], fill=255)
    return distance_transform_edt(np.asarray(browed) == 0) <= BROW_PAD * np.linalg.norm(A[33, :2] - A[263, :2])


def lash_strands(flat, A):
    """The art with its lash strands round each eye's opening taken out (the skin round them put in): the build has
    lashes of its own, and painted ones on the lids doubled them into a dark ring (L1348). A solid eyeliner is kept:
    only thin strands, much darker than their close surround, are lashes. Returns the art and how many pixels."""
    H, W = flat.shape[:2]
    L = flat.mean(-1)
    band = Image.new('L', (W, H), 0)
    hole = Image.new('L', (W, H), 0)
    liner = Image.new('L', (W, H), 0)
    for rim in EYE_RIMS:
        P = A[rim]
        c, wide = P.mean(0), np.linalg.norm(P[0] - P[8])
        out = [tuple(c + (p - c) * (1 + LASH_BAND * wide / max(np.linalg.norm(p - c), 1e-3))) for p in P]
        ImageDraw.Draw(band).polygon(out, fill=255)
        near_ = [tuple(c + (p - c) * (1 + LINER_BAND * wide / max(np.linalg.norm(p - c), 1e-3))) for p in P]
        ImageDraw.Draw(liner).polygon(near_, fill=255)
        ImageDraw.Draw(hole).polygon([tuple(p) for p in P], fill=255)
    zone = (np.asarray(band) > 0) & (np.asarray(hole) == 0)
    dark = zone & (L - gaussian_filter(L, 6) < -LASH_STRAND)
    solid = binary_dilation(binary_opening(dark, iterations=LASH_THICK), iterations=LASH_THICK + 1)
    solid &= np.asarray(liner) > 0
    strand = zone & (gaussian_filter((dark & ~solid).astype(np.float32), 0.7) > 0.15) & ~solid
    keep = (~(dark | strand)).astype(np.float32)
    wk = gaussian_filter(keep, 3) + 1e-3
    fill = np.stack([gaussian_filter(flat[..., c] * keep, 3) for c in range(3)], -1) / wk[..., None]
    out = flat.copy()
    out[strand] = fill[strand]
    return out, int(strand.sum())


def mirror_good_half(A, L, W, arrays):
    """Mirrors the better lit half of the front face over the other; returns the arrays so mirrored. The picture's
    fine detail on the mirrored side stays its own (L1403), so the good half's freckles are not copied across."""
    mx = float((A[168, 0] + A[6, 0] + A[1, 0]) / 3)

    def lit(i):
        """The brightness round face point i."""
        return np.median(L[int(A[i, 1]) - 8 : int(A[i, 1]) + 8, int(A[i, 0]) - 8 : int(A[i, 0]) + 8])

    good = 'left' if lit(50) >= lit(280) else 'right'
    xs = np.arange(W)
    src = np.clip(np.round(2 * mx - xs).astype(int), 0, W - 1)
    bw = np.clip((xs - mx) / 12.0, -1, 1) * (1 if good == 'left' else -1)
    bw[: int(A[:468, 0].min() - 40)] = 0
    bw[int(A[:468, 0].max() + 40) :] = 0
    wm = np.clip(bw, 0, 1)[None, :]
    print('facebake: mirrored the %s half of the picture over the other' % good)
    flat, sk, strand, faceok, protok = arrays
    fw = float(abs(A[454, 0] - A[234, 0]))
    own = (faceok & ~strand & ~protok).astype(np.float32)
    yy, xx = np.mgrid[: own.shape[0], : own.shape[1]]
    for i in NOSE_WING[0]:
        own[(xx - A[i, 0]) ** 2 + (yy - A[i, 1]) ** 2 < (NOSE_WING[1] * fw) ** 2] = 0
    rr = MIRROR_DETAIL * fw
    keep = np.clip(gaussian_filter(np.minimum(own, own[:, src]), rr), 0, 1)[..., None]
    detail = flat - low_pass(flat, own, rr) + low_pass(flat[:, src], own[:, src], rr)
    moved = flat[:, src] * (1 - keep) + detail * keep
    out = [flat * (1 - wm[..., None]) + np.clip(moved, 0, 255) * wm[..., None]]
    return out + [np.where(wm > 0.5, m[:, src], m) for m in arrays[1:]]


def low_pass(img, m, r):
    """The picture blurred at r over mask m only, so nothing outside the mask bleeds in."""
    w = gaussian_filter(m, r) + 1e-3
    return np.stack([gaussian_filter(img[..., c] * m, r) for c in range(img.shape[-1])], -1) / w[..., None]


def seam_tone(tex, share, N):
    """Brings the profile's paint to the front's tone where the two meet: the profile's light is its own, and a step
    in tone along the seam read as a line down the temple."""
    on = tex[..., 3] > 0
    fr, sd = on & (share < 0.2), on & (share > 0.8)
    rb = N * SEAM_BAND
    both = (gaussian_filter(fr.astype(np.float32), rb) > 0.01) & (gaussian_filter(sd.astype(np.float32), rb) > 0.01)
    if (fr & both).sum() < 200 or (sd & both).sum() < 200:
        return
    g = np.clip(np.median(tex[fr & both][:, :3], 0) / np.maximum(np.median(tex[sd & both][:, :3], 0), 1), 0.7, 1.4)
    tex[..., :3] *= 1 + share[..., None] * (g - 1)
    print("facebake: profile paint brought to the front's tone at the seam, gain", g.round(3))


def fill_and_ease(tex, N, tone):
    """Fills holes from the colour round them, eases the broad tone to the base skin, softens the edge inside the
    painted area and gives every edge texel the nearest painted colour; returns the base skin colour."""
    a0 = tex[..., 3] / 255
    full = a0 > 0.6
    fill, got = np.zeros_like(tex[..., :3]), np.zeros(a0.shape, bool)
    for rad in (4, 12, 32, 80):
        wa = gaussian_filter(full.astype(np.float32), rad)
        ca = np.stack([gaussian_filter(tex[..., c] * full, rad) for c in range(3)], -1)
        ok = (wa > 0.05) & ~got & ~full
        fill[ok] = ca[ok] / wa[ok, None]
        got |= ok
    hole = ~full & got & (gaussian_filter(full.astype(np.float32), 30) > 0.25)
    tex[hole, :3] = fill[hole]
    grown = np.maximum(a0, gaussian_filter(full.astype(np.float32), 30) * 2).clip(0, 1) * 255
    tex[..., 3] = np.where(hole, grown, tex[..., 3])
    a1 = tex[..., 3] / 255
    SKIN = np.median(tex[a1 > 0.9][:, :3], 0)
    R_ = N / 48.0
    lf = np.stack([gaussian_filter(tex[..., c] * a1, R_) for c in range(3)], -1)
    lf /= np.maximum(gaussian_filter(a1, R_), 1e-3)[..., None]
    inner = gaussian_filter((a1 > 0.6).astype(np.float32), 2 * R_)
    kk = np.maximum(1 - np.clip((inner - 0.55) / 0.35, 0, 1), tone)
    tex[..., :3] = np.clip(tex[..., :3] - (lf - SKIN) * kk[..., None] * (a1 > 0)[..., None], 0, 255)
    core = binary_fill_holes(binary_closing(a1 > 0.3, iterations=int(N / 256)))
    val = a1 > 0.3
    need = core & ~val
    for rad in (3, 8, 20, 50):
        if not need.any():
            break
        w = gaussian_filter(val.astype(np.float32), rad)
        ok = need & (w > 0.02)
        for c in range(3):
            tex[..., c][ok] = gaussian_filter(tex[..., c] * val, rad)[ok] / w[ok]
        val, need = val | ok, need & ~ok
    core &= ~need
    tex[..., 3] = 255 * np.clip(gaussian_filter(core.astype(np.float32), R_ / 2) * 2.4 - 1.25, 0, 1)
    has = val & core
    _, (iy, ix) = distance_transform_edt(~has, return_indices=True)
    edge = (tex[..., 3] > 0) & ~has
    tex[edge, :3] = tex[iy[edge], ix[edge], :3]
    print('facebake: edge tone eased to the base skin', SKIN.round())
    return SKIN


def profile_depth(SD, V, tris, to_side, W, H):
    """How far out the face stands at each pixel of the profile picture, from both sides."""
    zs = np.full((H, W), -1e9, np.float32)
    if SD:
        for sign in (1, -1):
            near = [x for x in tris if (V[x[0], 0] * sign).mean() >= -0.05]
            zs = np.maximum(zs, depth(near, V, to_side, lambda p: np.abs(p[:, 0]), W, H))
    return zs


def profile_shade(faceok, r, sideflat, skinmask):
    """The skin's own colour round each pixel of the profile, and where the profile is redder or darker than it."""
    side_skin = np.median(sideflat[skinmask & faceok], 0)
    side_dark = np.zeros(skinmask.shape, bool)
    for _ in range(2):
        own = (skinmask & ~side_dark).astype(np.float32)
        sw_ = gaussian_filter(own, r) + 1e-3
        near = np.stack([gaussian_filter(sideflat[..., c] * own, r) for c in range(3)], -1) / sw_[..., None]
        near = np.where((sw_ > 0.05)[..., None], near, side_skin)
        side_dark = sideflat.mean(-1) < SIDE_DARK * near.mean(-1)
    redder = (
        sideflat[..., 1] / np.maximum(sideflat[..., 0], 1) < near[..., 1] / np.maximum(near[..., 0], 1) - SIDE_BROW_RED
    )
    return near, grown(redder, r), grown(side_dark, r)


def grown(mask, r):
    """A profile mark grown by SIDE_GROW of r and feathered over the same width (L1473), 0 to 1."""
    k = max(1, int(round(SIDE_GROW * r)))
    return np.clip(gaussian_filter(binary_dilation(mask, iterations=k).astype(np.float32), k / 2) * 2, 0, 1)


def view_weights(XE, a, corners, n, SD, P):
    """How much the front and the profile paint one triangle, by where it faces and lies."""
    wf = max(0.0, n[2] - 0.05) ** 2
    wsd = (max(0.0, abs(n[0]) - 0.15) ** 2) * (a.side_weight if SD else 0.0)
    wsd *= float(np.clip((np.abs(P[:, 0]).mean() - a.side_x * XE) / (0.3 * XE), 0, 1))
    far = np.linalg.norm(corners - P[:, :2].mean(0), axis=1).min()
    wsd *= float(np.clip((far - MOUTH_KEEP[0] * XE) / (MOUTH_KEEP[1] * XE), 0, 1))
    return wf, wsd


def point_normals(V, tris):
    """Each body point's own direction (L1506), so the front and the profile blend smoothly over the small faces round
    it: one weight a triangle, from its own flat face, made whole triangles jump between the two paints, a jagged
    edge where the nose meets the cheek, in front and in profile."""
    f = np.array([v for v, _ in tris])
    n = np.cross(V[f[:, 1]] - V[f[:, 0]], V[f[:, 2]] - V[f[:, 0]])
    out = np.zeros_like(V)
    for j in range(3):
        np.add.at(out, f[:, j], n)
    return out / (np.linalg.norm(out, axis=1)[:, None] + 1e-12)


def front_paint(s, tri, b):
    """The front view's colours and weights over some texels of a triangle, and which of them that view sees."""
    f = s.front
    qi = np.clip((b @ tri.P).astype(int), 0, [s.W - 1, s.H - 1])
    qy, qx = qi[:, 1], qi[:, 0]
    vis = (b @ tri.z) >= f.near[qy, qx] - 0.02
    mw = f.keep[qy, qx] / 255 * vis * (~f.strand[qy, qx] | f.fore[qy, qx]) * (s.faceok[qy, qx] | s.protok[qy, qx])
    return (mw * tri.wf)[:, None] * f.flat[qy, qx], mw * tri.wf, np.where(vis, f.left[qy, qx], 1)


def side_paint(s, tri, b):
    """The profile's colours over some texels of a triangle, and which of them it may paint."""
    p = s.side
    qi = np.clip((b @ tri.Ps).astype(int), 0, [s.W - 1, s.H - 1])
    qy, qx = qi[:, 1], qi[:, 0]
    sf_ = p.flat[qy, qx]
    vis = ((b @ tri.dx) >= p.near[qy, qx] - 0.02) & tri.okside[qy, qx] & s.faceok[qy, qx]
    vis &= (sf_[:, 1] > 0.62 * sf_[:, 0]) & (sf_[:, 0] - sf_[:, 2] < 110)
    feat = np.maximum(p.dark[qy, qx], p.redder[qy, qx] * tri.inband)[:, None]
    return feat * p.skin[qy, qx] + (1 - feat) * sf_, vis


def paint_triangle(s, v, t):
    """Paints one UV triangle's texels from the front and the profile, weighted."""
    N, P = s.N, s.V[v]
    U = s.T[t] * [N, N]
    U[:, 1] = N - U[:, 1]
    n = np.cross(P[1] - P[0], P[2] - P[0])
    n /= np.linalg.norm(n) + 1e-12
    each = np.array([view_weights(s.XE, s.a, s.corners, s.VN[i], s.SD, s.V[[i]]) for i in v])
    if each.max(0).sum() < 1e-4:
        return
    tri = SimpleNamespace(P=s.front.place(P), z=P[:, 2], dx=np.abs(P[:, 0]))
    tri.inband = s.band[0] < P[:, 1].mean() < s.band[1]
    tri.okside = s.skinmask if n[1] < -UNDER else s.sideok
    tri.Ps = s.side.place(P) if s.SD else None

    def put(x, y, b):
        """Paints a run of texels at x, y whose places in the triangle are b."""
        k = (x >= 0) & (x < N) & (y >= 0) & (y < N)
        x, y, b = x[k], y[k], b[k]
        col, wt = np.zeros((len(x), 3)), np.zeros(len(x))
        tri.wf, ws = (b @ each).T
        if each[:, 0].max() > 0:
            col, wt, left = front_paint(s, tri, b)
            ws = ws * left
        if each[:, 1].max() > 0:
            sf_, vis = side_paint(s, tri, b)
            col += (vis * ws)[:, None] * sf_
            wt += vis * ws
            s.share[y, x] = np.where(wt > 0, vis * ws / np.maximum(wt, 1e-9), 0)
        ok = wt > 0
        s.tex[y[ok], x[ok], :3] = col[ok] / wt[ok, None]
        s.tex[y[ok], x[ok], 3] = 255 * np.clip(wt[ok] / FAINT_WEIGHT, 0, 1)

    raster(U, put)


def main(argv):
    """Bakes the face paint and writes it."""
    a = parse(argv)
    for f in (a.spec, a.fit, a.art, a.marks) + ((a.hairseg,) if a.hairseg else ()):
        if not os.path.exists(f):
            print('facebake: no file %s' % f)
            return 1
    spec, body, V = mhbody.load_spec(a.spec, a.data)
    fit = json.load(open(a.fit))
    N = a.size
    tris, T = skin_tris(spec['data'])
    le = body.group('helper-l-eye')
    ey, XE = V[le, 1].mean(), abs(V[le, 0].mean())
    alltris = [x for x in tris if V[x[0], 1].mean() > ey - 2.2]
    tris = [x for x in alltris if V[x[0], 2].mean() > -0.2]
    idx = np.array(fit['idx'])
    corners = V[idx[[61, 291]]][:, :2]
    A = np.array(json.load(open(a.marks))['pts'])[:, :2]
    X = V[idx][:, :2] * [1, -1]
    mx, ma = X.mean(0), A.mean(0)
    scale = np.sum((X - mx) * (A - ma)) / np.sum((X - mx) ** 2)

    def to_art(p):
        """A body point in the art's pixels, front view."""
        return (p[..., :2] * [1, -1] - mx) * scale + ma

    print(
        'facebake: face points %.1f px rms off after alignment' % np.sqrt(np.mean(np.sum((to_art(V[idx]) - A) ** 2, 1)))
    )
    mw = float(np.linalg.norm(A[61] - A[291]))
    ends = to_art((V[idx[[61, 291]]] + V[idx[[57, 287]]]) / 2)
    art = np.asarray(Image.open(a.art).convert('RGB')).astype(np.float32)
    art_light = gaussian_filter(art.mean(-1), 0.8)
    moves = np.array([art_corner(art_light, A, i, mw) for i in (61, 291)]) - ends
    moves *= np.minimum(1, MOUTH_SHIFT_MAX * mw / np.maximum(np.linalg.norm(moves, axis=1), 1e-9))[:, None]
    print('facebake: mouth corners read %s px off the straight fit' % np.round(moves, 1).tolist())

    warp = eye_warp(to_art(V[idx[list(EYE_MATCH + EYE_HELD)]]), A)
    brow = brow_field(json.load(open(a.brow_shift)), A) if a.brow_shift else None

    def to_front(p):
        """A body point in the art's pixels, front view, with the mouth corners, the eye corners and the brows met."""
        q = to_art(p)
        q = q + corner_shift(q, ends, moves, MOUTH_REACH * mw) + warp(q.reshape(-1, 2)).reshape(q.shape)
        return q if brow is None else q + brow(q)

    H, W = art.shape[:2]
    zb = depth(tris, V, to_front, lambda p: p[:, 2], W, H)
    r = float(0.12 * abs(A[454, 0] - A[234, 0]))
    flat, sk, L = even_light(art, A, r)
    flat, nl = lash_strands(flat, A)
    if a.brow_shift:
        flat = brow_dark(flat, json.load(open(a.brow_shift)), A)
    print('facebake: %d art pixels of lash strands round the eyes taken off the lids' % nl)
    SD, off, s1 = fit.get('side'), fit.get('side_off'), fit.get('s1')

    sty = fit.get('side_ty')

    def to_side(p):
        """A body point in the art's pixels, profile view (the far cheek is the near one's mirror), at the profile's own
        scale and height when the fit found them (side_ty), else at the front's."""
        y = (sty - p[..., 1]) / s1 if sty is not None else to_art(p)[..., 1]
        return np.stack([(p[..., 2] - off) / (SD['facing'] * s1), y], -1)

    zs = profile_depth(SD, V, tris, to_side, W, H)
    mk, fore, strand, faceok, protok = masks(a, art, A, W, H, r)
    sideflat = flat.copy()
    sk = sk & ~strand
    flat, sk, strand, faceok, protok = mirror_good_half(A, L, W, [flat, sk, strand, faceok, protok])
    sideok = faceok & ~strand & ~protok
    pf = np.clip(gaussian_filter(protok.astype(np.float32), FEATURE_SOFT * r) * 2, 0, 1)
    keepf = 1 - pf
    mk = np.maximum(mk, 255 * pf)
    mk = cheek_edge(mk, A, pf, (H, W)) if SD else mk
    skinmask = gaussian_filter(sk.astype(np.float32), 2) > 0.5
    near, redder, side_dark = profile_shade(faceok, r, sideflat, skinmask)
    yb = V[idx[BROW], 1].mean()
    band = (ey, yb + 0.6 * (yb - ey))
    tex = np.zeros((N, N, 4), np.float32)
    share = np.zeros((N, N), np.float32)
    front = SimpleNamespace(place=to_front, near=zb, keep=mk, strand=strand, fore=fore, flat=flat, left=keepf)
    side = SimpleNamespace(place=to_side, near=zs, flat=sideflat, dark=side_dark, redder=redder, skin=near)
    s = SimpleNamespace(a=a, V=V, T=T, N=N, W=W, H=H, SD=SD, XE=XE, corners=corners, band=band, tex=tex, share=share)
    s.faceok, s.protok, s.skinmask, s.sideok, s.front, s.side = faceok, protok, skinmask, sideok, front, side
    s.VN = point_normals(V, tris)
    for v, t in tris:
        paint_triangle(s, v, t)
    if SD:
        seam_tone(tex, share, N)
    c = tex[..., :3]
    tex[..., 3] *= ~((c[..., 1] > c[..., 0] + 5) | (c.sum(-1) < 60))
    SKIN = fill_and_ease(tex, N, a.tone)
    if not a.hairmesh:
        scalp(tex, art, flat, sk, A, V, le, alltris, T, N)
    paint_socket(tex, skin_tris(spec['data'])[0], T, V, N)
    Image.fromarray(tex.astype(np.uint8), 'RGBA').save(a.out)
    json.dump({'skin': [round(float(x)) for x in SKIN]}, open(a.out + '.json', 'w'))
    print('facebake: wrote %s, base skin %s' % (a.out, SKIN.round()))
    return 0


def cheek_edge(mk, A, pf, shape):
    """The front's keep eased down toward the face's outline below the eyes (L1500), the profile painting there: the
    front picture's cheek edge holds the dark gap between cheek and ear, and its weight showed through as a dark patch
    before each ear. Nothing of the front within EDGE_BAND[0] of the outline (shares of the face's width), all of it
    from EDGE_BAND[1] in, never under EDGE_FLOOR; whole above the eye line, eased in over EDGE_DROP of the way to the
    chin; the brows, eyes and mouth (pf) kept whole."""
    im = Image.new('L', (shape[1], shape[0]), 0)
    ImageDraw.Draw(im).polygon([tuple(A[i, :2]) for i in OVAL], fill=255)
    d = distance_transform_edt(np.asarray(im) > 0) / abs(A[454, 0] - A[234, 0])
    ease = np.clip((d - EDGE_BAND[0]) / (EDGE_BAND[1] - EDGE_BAND[0]), 0, 1)
    top, low = A[[33, 263], 1].mean(), A[152, 1]
    ease = np.maximum(ease, 1 - np.clip((np.arange(shape[0])[:, None] - top) / (EDGE_DROP * (low - top)), 0, 1))
    return np.maximum(mk * np.maximum(ease, EDGE_FLOOR), 255 * pf)


def art_corner(L, A, i, mw):
    """The art's drawn mouth corner (L1402): from mark i the dark line between the lips is followed outward, row by
    row, until it fades or ART_CORNER's reach; the mark itself when nothing dark is found."""
    out = 1 if A[i, 0] > A[[61, 291], 0].mean() else -1
    h = int(0.25 * mw)
    x0, y0 = int(A[i, 0]), int(A[i, 1])
    box = L[max(y0 - h, 0) : y0 + h, max(x0 - 2 * h, 0) : x0 + 2 * h]
    skin = float(np.median(box))
    band = max(2, int(ART_CORNER[1] * mw))
    x, y, last, miss = x0, float(y0), A[i].astype(float), 0
    while abs(x - x0) < ART_CORNER[0] * mw:
        x += out
        if not (band <= int(y) < L.shape[0] - band and 0 <= x < L.shape[1]):
            break
        col = L[int(y) - band : int(y) + band + 1, x]
        j = int(np.argmin(col))
        if col[j] < ART_CORNER[2] * skin:
            y, miss = 0.7 * y + 0.3 * (int(y) - band + j), 0
            last = np.array([float(x), y])
        else:
            miss += 1
            if miss > 2:
                break
    return last


def eye_warp(at, A):
    """The smooth move (L1490) taking the straight fit's eye corners (the first of at, EYE_MATCH) onto the art's,
    the rest of at (EYE_HELD) kept still: a thin plate spline over art pixels."""
    d = np.zeros_like(at)
    n = len(EYE_MATCH)
    d[:n, 0] = A[list(EYE_MATCH), 0] - at[:n, 0]
    print('facebake: eye corners read %s px off the straight fit' % np.round(d[:n, 0], 1).tolist())
    return RBFInterpolator(at, d, kernel='thin_plate_spline')


def brow_dark(flat, sides, A):
    """The art's brows drawn darker by each side's 'dark' (facebrow's fill pass): a pixel's step down from the skin
    round the brow times dark, inside the brow's guard only."""
    H, W = flat.shape[:2]
    if all(s.get('dark', 1) == 1 for s in sides):
        return flat
    guard = brow_guard(A, W, H)
    span = float(np.linalg.norm(A[263] - A[33]))
    skin = (~guard).astype(np.float32)
    r = 0.05 * span
    near = np.stack([gaussian_filter(flat[..., k] * skin, r) for k in range(3)], -1)
    near /= np.maximum(gaussian_filter(skin, r), 1e-4)[..., None]
    ease = np.clip(gaussian_filter(guard.astype(np.float32), 0.01 * span) * 2 - 1, 0, 1)
    x = (np.arange(W)[None] - (A[33, 0] + A[263, 0]) / 2) * np.ones((H, 1))
    gain = np.where(x < 0, sides[0].get('dark', 1), sides[1].get('dark', 1))
    more = np.clip(near - flat, 0, None) * ((gain - 1) * ease)[..., None]
    return np.clip(flat - more, 0, None).astype(flat.dtype)


def brow_field(sides, A):
    """The brow step's move of the art lookup (L1497): at each of the art's brow line places (tools/browreach.py
    moves(), in eye corner spans W) its move in art pixels, in full within BROW_REACH[0] W of a place and eased to
    nothing at BROW_REACH[1], the places' moves averaged where they overlap; the lids and the hairline lie past it."""
    W = float(np.linalg.norm(A[263] - A[33]))
    u = (A[263] - A[33]) / W
    v = np.array([u[1], -u[0]])
    mid = (A[33] + A[263]) / 2
    C, D = [], []
    for side, s in zip((1, -1), sides):
        o = -side * u
        for x, h, dx, dy in zip(s['x'], s['h'], s['dx'], s['dy']):
            C.append(mid + (x * o + h * v) * W)
            D.append((dx * o + dy * v) * W)
    C, D = np.array(C), np.array(D)
    print('facebake: brow paint moved up to %.1f px' % np.abs(D).max())

    def move(q):
        """The lookup's move at art points q."""
        flat = q.reshape(-1, 2)
        dist = np.linalg.norm(flat[:, None] - C[None], axis=-1) / W
        t = np.clip((BROW_REACH[1] - dist) / (BROW_REACH[1] - BROW_REACH[0]), 0, 1)
        wt = t * t * (3 - 2 * t)
        out = (wt[..., None] * D[None]).sum(1) / np.maximum(wt.sum(1), 1)[:, None]
        for side, s in zip((1, -1), sides):
            if 'thin' in s:
                rel = (flat + out - mid) / W
                x, y = rel @ (-side * u), rel @ v
                part = np.interp(x, s['x'], s['thin']) - 1
                off = part * (y - np.interp(x, s['x'], s['h'])) * wt.max(1) * (x > 0)
                out = out + (off * W)[:, None] * v
        return out.reshape(q.shape)

    return move


def corner_shift(P, anchors, moves, reach):
    """Each art point's local move (L1402): every anchor's move, eased from full at the anchor to nothing at reach."""
    out = np.zeros(P.shape[:-1] + (2,))
    for c, d in zip(anchors, moves):
        t = np.clip(1 - np.linalg.norm(P - c, axis=-1) / reach, 0, 1)
        out += (t * t * (3 - 2 * t))[..., None] * d
    return out


def flooder(by_uv, tris):
    def flood(start):
        """Every triangle reached from start through shared UV points."""
        seen, todo = set(start), list(start)
        while todo:
            for q in tris[todo.pop()][1]:
                for j in by_uv[q]:
                    if j not in seen:
                        seen.add(j)
                        todo.append(j)
        return seen

    return flood


def socket_tris(tris, T, V):
    """The triangles of both eye sockets' inside walls: the UV island holding SOCKET_SEED, flooded through shared UV
    points, and the island of the triangles made of the mirror (x to -x) of its points."""
    by_uv = {}
    for i, (_v, t) in enumerate(tris):
        for q in t:
            by_uv.setdefault(q, []).append(i)

    flood = flooder(by_uv, tris)

    p = np.array(SOCKET_SEED)
    seed = []
    for i, (_v, t) in enumerate(tris):
        a_, b_, c_ = T[t]
        m = np.array([b_ - a_, c_ - a_]).T
        if abs(np.linalg.det(m)) > 1e-15:
            u, w = np.linalg.solve(m, p - a_)
            if u >= 0 and w >= 0 and u + w <= 1:
                seed = [i]
                break
    if not seed:
        return set()
    one = flood(seed)
    pts = {x for i in one for x in tris[i][0]}
    mirror = {int(np.argmin(((V - V[x] * [-1, 1, 1]) ** 2).sum(1))) for x in pts}
    other = [i for i, (v, _t) in enumerate(tris) if i not in one and all(x in mirror for x in v)]
    return one | (flood(other[:1]) if other else set())


def paint_socket(tex, tris, T, V, N):
    """Paints both sockets' inside walls SOCKET, fully (L1400)."""
    hit = socket_tris(tris, T, V)
    for i in hit:
        U = T[tris[i][1]] * [N, N]
        U[:, 1] = N - U[:, 1]

        def put(x, y, b):
            """Sets the socket wall to SOCKET, fully opaque."""
            k = (x >= 0) & (x < N) & (y >= 0) & (y < N)
            tex[y[k], x[k], :3] = SOCKET
            tex[y[k], x[k], 3] = 255

        raster(U, put)
    print('facebake: %d socket triangles painted' % len(hit))


def scalp(tex, art, flat, sk, A, V, le, alltris, T, N):
    """Paints the scalp the hair's root colour where the face paint does not reach (a parting shows hair)."""
    top_, fh = A[10], np.linalg.norm(A[152] - A[10])
    hw = 0.5 * abs(A[454, 0] - A[234, 0])
    band = (~sk) & (art[..., 1] < art[..., 0]) & (art.sum(-1) > 60)
    band[: max(int(top_[1] - 0.3 * fh), 0)] = False
    band[int(min(A[105, 1], A[334, 1])) :] = False
    band[:, : int(top_[0] - 0.5 * hw)] = False
    band[:, int(top_[0] + 0.5 * hw) :] = False
    HAIR = np.median(flat[band], 0) if band.sum() > 50 else HAIR_DEFAULT
    ybrow, ytop, zear = V[le, 1].mean() + 0.25, V[:, 1].max(), V[le, 2].mean() - 0.9
    for v, t in alltris:
        U = T[t] * [N, N]
        U[:, 1] = N - U[:, 1]
        Pv = V[v]

        def put(x, y, b, Pv=Pv):
            """Blends the root colour in by height (front) and by height and depth (back)."""
            k = (x >= 0) & (x < N) & (y >= 0) & (y < N)
            x, y, b = x[k], y[k], b[k]
            q = b @ Pv
            front = np.clip((q[:, 1] - (ybrow + 0.45 * (ytop - ybrow))) / 0.25, 0, 1)
            back = np.clip((q[:, 1] - (ybrow - 0.6)) / 0.25, 0, 1) * np.clip((zear + 0.3 - q[:, 2]) / 0.4, 0, 1)
            h = np.maximum(front, back)
            a0 = tex[y, x, 3] / 255
            p_ = h * (1 - a0)
            tex[y, x, :3] = tex[y, x, :3] * (1 - p_[:, None]) + HAIR * p_[:, None]
            tex[y, x, 3] = 255 * np.maximum(a0, h)

        raster(U, put)
    print('facebake: hair root colour', HAIR.round())


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
