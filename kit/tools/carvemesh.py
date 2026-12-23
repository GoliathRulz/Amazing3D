"""tools/carvemesh.py (L1075) - a carve folder whose carve.obj is another mesh (a shape model fitted to the art), so the
carve's own tools (tools/outlinefit.py, rig/paint.py) run on it with the carve's pictures and projection.

    python3 tools/carvemesh.py <carve_dir> <mesh.obj> <out_dir>

Copies every file of carve_dir except carve.obj into out_dir and writes mesh.obj there as carve.obj, unchanged (it must
already be in the carve's frame: tools/bodyalign.py writes it so). Exit 2 on a missing carve or mesh.
"""

import os
import sys
import shutil

if len(sys.argv) != 4:
    print(__doc__)
    sys.exit(2)
cd, mesh, out = sys.argv[1:4]
if not os.path.isfile(os.path.join(cd, 'proj.json')) or not os.path.isfile(mesh):
    print('carvemesh: need a carve folder with proj.json and a mesh', file=sys.stderr)
    sys.exit(2)
os.makedirs(out, exist_ok=True)
n = 0
for f in os.listdir(cd):
    if f != 'carve.obj' and os.path.isfile(os.path.join(cd, f)):
        shutil.copy2(os.path.join(cd, f), os.path.join(out, f))
        n += 1
shutil.copy2(mesh, os.path.join(out, 'carve.obj'))
print('carvemesh: %d carve files + %s as carve.obj in %s' % (n, mesh, out))
