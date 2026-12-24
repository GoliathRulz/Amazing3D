"""The TripoSG worker: makes shapes from one cut-out picture on the local graphics card, offline, licence-clean (L1230).

It runs in TripoSG's own Python, never in Blender's. It is started by tools/makeshape.py, which has already checked the
views, the memory and the pinned weights.

Usage: python tools/triposgrun.py <job.json>
  job.json: {"code": TripoSG folder, "weights": weights folder, "image": RGBA cut-out, "out": folder, "seeds": [42, 7],
             "steps": 50, "guidance": 7.0, "faces": 60000, "crumb": 0.04}
  and, for shapes from more than one picture, "runs": [{"name": "s42", "image": file, "seed": 42}, ...] in place of
  "image" and "seeds": the name goes into the file names and the printed line (L1233)

Flow: close the door on the parts whose licences do not allow every use, load the pipeline once from the weights folder
with the network off, then for each run make the raw shape, keep it as raw-<name>.glb, drop the crumbs, thin it to the
face budget as body-<name>.glb, and print one JSON line. A run's name is s<seed> unless the job names it. Exit 0 when
every run is made.
Works with: tools/makeshape.py (starts it, reads its lines), tools/shapepick.py (scores the body files it writes).
"""

import importlib.abc
import json
import os
import sys
import time
import types

BARRED = {
    'pymeshlab': 'GPL-3.0',
    'briarmbg': 'briaai/RMBG-1.4 is non-commercial without an agreement',
}


class Door(importlib.abc.MetaPathFinder):
    """An import hook that refuses the barred parts by name."""

    def find_spec(self, name, path=None, target=None):
        """Raise for a barred part, and leave every other import alone."""
        top = name.split('.')[0]
        if top in BARRED:
            raise ImportError('makeshape never loads %s: %s' % (top, BARRED[top]))
        return None


def close_door():
    """Bar the restricted parts and stand an empty stub in for diso (CC BY-NC 4.0), which only the flash decoder needs."""
    sys.meta_path.insert(0, Door())

    class NoFlash:
        """Stands where diso's extractor would be and refuses to be made."""

        def __init__(self, *a, **k):
            """Refuse: the shapes are read out with TripoSG's own marching cubes path."""
            raise RuntimeError('diso is not used: its licence is CC BY-NC 4.0')

    stub = types.ModuleType('diso')
    stub.DiffDMC = NoFlash
    sys.modules['diso'] = stub


def no_cutting(*a, **k):
    """Stand where a background remover would be: a picture that needs one is refused, never cut here."""
    raise RuntimeError('the picture has no usable clear ground, and no background remover is ever loaded')


def without_crumbs(mesh, share):
    """Return the mesh without parts smaller than `share` of its height, the crumb count and the bigger loose parts."""
    import numpy as np
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    from scipy.spatial import cKDTree

    mesh.merge_vertices()
    V, F = np.asarray(mesh.vertices), np.asarray(mesh.faces)
    ends = np.r_[F[:, :2], F[:, 1:]]
    n = len(V)
    _, lab = connected_components(coo_matrix((np.ones(len(ends)), ends.T), shape=(n, n)), directed=False)
    of = lab[F[:, 0]]
    count = np.bincount(of)
    main = int(count.argmax())
    height = max(1e-9, float(np.ptp(V[:, 1])))
    body = cKDTree(V[lab == main])
    keep, crumbs, loose = [main], 0, []
    for i in np.flatnonzero(count):
        if i == main:
            continue
        P = V[lab == i]
        size = float(np.ptp(P, axis=0).max()) / height
        if size < share:
            crumbs += 1
            continue
        keep.append(i)
        loose.append({'size': round(size, 3), 'gap': round(float(body.query(P)[0].min()) / height, 3)})
    import trimesh

    return trimesh.Trimesh(V, F[np.isin(of, keep)], process=True), crumbs, loose


def main():
    """Read the job, load TripoSG once and make one shape for each run."""
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    job = json.load(open(sys.argv[1]))
    os.environ['HF_HUB_OFFLINE'] = os.environ['TRANSFORMERS_OFFLINE'] = '1'
    close_door()
    sys.path[:0] = [job['code'], os.path.join(job['code'], 'scripts')]
    import numpy as np
    import torch
    import trimesh
    from image_process import prepare_image
    from triposg.pipelines.pipeline_triposg import TripoSGPipeline

    t0 = time.time()
    pipe = TripoSGPipeline.from_pretrained(job['weights'], local_files_only=True).to('cuda', torch.float16)
    print(json.dumps({'loaded_s': round(time.time() - t0, 1)}), flush=True)
    runs = job.get('runs') or [{'name': 's%s' % s, 'image': job['image'], 'seed': s} for s in job['seeds']]
    for one in runs:
        seed = one['seed']
        t1 = time.time()
        with torch.no_grad():
            image = prepare_image(one['image'], bg_color=np.array([1.0, 1.0, 1.0]), rmbg_net=no_cutting)
            made = pipe(
                image=image,
                generator=torch.Generator(device='cuda').manual_seed(int(seed)),
                num_inference_steps=int(job['steps']),
                guidance_scale=float(job['guidance']),
                use_flash_decoder=False,
            ).samples[0]
        if made[0] is None or not len(made[1]):
            sys.exit('%s gave no surface' % one['name'])
        raw = trimesh.Trimesh(made[0].astype(np.float32), np.ascontiguousarray(made[1]))
        raw_path = os.path.join(job['out'], 'raw-%s.glb' % one['name'])
        raw.export(raw_path)
        body, crumbs, loose = without_crumbs(raw.copy(), float(job['crumb']))
        if len(body.faces) > job['faces']:
            body = body.simplify_quadric_decimation(face_count=int(job['faces']))
        body_path = os.path.join(job['out'], 'body-%s.glb' % one['name'])
        body.export(body_path)
        row = {
            'seed': int(seed),
            'run': one['name'],
            'raw': raw_path,
            'body': body_path,
            'raw_faces': len(raw.faces),
            'faces': len(body.faces),
            'crumbs': crumbs,
            'loose': loose,
            'seconds': round(time.time() - t1, 1),
            'gpu_peak_mb': round(torch.cuda.max_memory_allocated() / 2**20),
        }
        print(json.dumps(row), flush=True)


if __name__ == '__main__':
    main()
