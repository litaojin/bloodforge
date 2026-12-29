"""Calibrate the Autumn render look; keep the baseline and native file untouched."""
import argparse
import json
from pathlib import Path


def calibrated(doc):
    # The offline backend uses physical emitter geometry. Remove stand-ins that
    # would appear as white cards through the window or on the ceiling.
    doc['lights'] = [entry for entry in doc['lights'] if not any(s in entry['name'] for s in
                      ('overcast entering', 'Cove wash', 'Sill bounce'))]
    for entry in doc['lights']:
        if 'concealed back wall' in entry['name']:
            entry['light']['intensity'] *= 7.5
    # Added fill is behind the camera and points into the room, not at the lens.
    doc['lights'].append({'name':'Stage | Warm bounce behind camera','translation':[-0.4,-3.15,2.70],
                         'rotation': [0.7071067811865476,0,0,0.7071067811865476],
                         'light': {'type':'area','color':[1,.79,.57],'size':[2.3,.85],'intensity':1.7}})
    doc['world']['ambient'] = [.52,.68,.85]
    doc['world']['fog']['density'] = .008
    doc['materials']['Panorama | lightly reflective glazing']['ior'] = 1.21
    return doc


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    with args.source.open(encoding='utf-8') as infile:
        look = calibrated(json.load(infile))
    with args.output.open('x', encoding='utf-8') as outfile:
        json.dump(look, outfile, ensure_ascii=False, indent=2)
        outfile.write('\n')
