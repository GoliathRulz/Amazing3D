"""A copy of a model with its worn pieces taken off, so a check of the skin reads the skin and not a strap over it.

A bridle or a hat brim beside an eye is brown or gold next to a white coat. A check that compares the paint round an eye
with the skin further out then reads the coat as leftover eye white. The skin is judged on this copy instead.

Usage: python3 tools/wornoff.py model.glb out.glb MESH[,MESH]

What is in it:
  take_off(path, out, worn)   write the copy; ValueError when a name is wrong, is an eye, or is the body itself
Flow: read the .glb, check each name, drop those nodes' meshes from the scene, write the file with its data untouched.
Works with: tools/eyegate.py (--worn), tools/flatcheck.py (--worn). The model itself is never changed.
"""

import json
import re
import struct
import sys

JSON_MARK = 0x4E4F534A


def take_off(path, out, worn):
    """Write a copy of a model without the worn meshes, by node name, and refuse a name that must stay on."""
    b = open(path, 'rb').read()
    size = int.from_bytes(b[12:16], 'little')
    j = json.loads(b[20 : 20 + size])
    here = {n['name']: n for n in j.get('nodes', []) if 'mesh' in n and n.get('name')}
    lost = [w for w in worn if w not in here]
    if lost or not worn:
        raise ValueError('no mesh named ' + (', '.join(lost) or '(none given)'))
    if [w for w in worn if re.search('eye|pupil|iris|lid|rim', w, re.I)]:
        raise ValueError('a part of an eye is never worn')

    def points(n):
        """Return how many points a node's mesh has."""
        return sum(j['accessors'][p['attributes']['POSITION']]['count'] for p in j['meshes'][n['mesh']]['primitives'])

    if max(here, key=lambda k: points(here[k])) in worn:
        raise ValueError('the largest mesh is the body, and the body is never worn')
    for w in worn:
        for k in ('mesh', 'skin'):
            here[w].pop(k, None)
    text = json.dumps(j).encode()
    text += b' ' * (-len(text) % 4)
    data = b[20 + size :]
    head = struct.pack('<4sII', b'glTF', 2, 20 + len(text) + len(data)) + struct.pack('<II', len(text), JSON_MARK)
    with open(out, 'wb') as f:
        f.write(head + text + data)


if __name__ == '__main__':
    try:
        take_off(sys.argv[1], sys.argv[2], sys.argv[3].split(','))
    except (IndexError, ValueError) as e:
        sys.exit(
            'wornoff: ' + (str(e) if isinstance(e, ValueError) else 'usage: wornoff.py model.glb out.glb MESH[,MESH]')
        )
