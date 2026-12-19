"""Read-only review of the published Rivet 7.6d tables and optional downloads."""
import argparse
import csv
import json
import math
from pathlib import Path

# Resolve download paths before importing offline, which changes the working directory.
START = Path.cwd()
from offline import aperture, load, optical, safe, sha


def verify(files):
    manifest = {}
    for line in Path('SHA256SUMS.txt').read_text(encoding='utf-8').splitlines():
        digest, name = line.split('  ', 1)
        if name in manifest or Path(name).name != name or len(bytes.fromhex(digest)) != 32:
            raise ValueError('Malformed release manifest')
        manifest[name] = digest
    verified = []
    for arg in files:
        p = START / arg
        if p.name not in manifest or sha(p) != manifest[p.name]:
            raise ValueError('Unknown or mismatched download: ' + p.name)
        verified.append(p.name)

    _, coverage, _, _ = aperture()
    _, optics = optical()
    card = load('evidence/window26.json')
    if (sha('evidence/window26.jpg') != card['jpg'] or
            sha('evidence/coverage.json') != card['coverage'] or
            manifest['Rivet7-rain76.mp4'] != card['film']):
        raise ValueError('The window card and film are from different versions')

    solid = load('evidence/solid_precision.json')
    report = safe('evidence/solid_precision.csv')
    if (sha(report) != solid['measurements_sha'] or
            any(sha(safe(k)) != v for k, v in solid['sources'].items())):
        raise ValueError('Different solid measurements or sources')
    with report.open(newline='', encoding='utf-8') as stream:
        rows = list(csv.DictReader(stream))
    if [int(r['frame']) for r in rows] != list(range(90, 330)):
        raise ValueError('Incomplete volume timeline')
    errors = [abs(float(r['total_m3']) - solid['reference_m3']) for r in rows]
    if not all(map(math.isfinite, errors)) or not math.isclose(
            max(errors), solid['peak_abs_delta_m3'], abs_tol=1e-12):
        raise ValueError('Volume error summary does not match the data')
    frame = next(r for r in coverage if r['frame'] == '140')
    return dict(frames=len(rows), optics_triplets=len(optics),
                peak_volume_error_ml=round(max(errors) * 1e6, 4),
                pane26_f140_litres=[round(float(frame[k]), 2) for k in ('prior_l', 'packed_l')],
                verified_downloads=verified)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('files', nargs='*', type=Path, help='Optional unrenamed GitHub release files')
    print(json.dumps(verify(parser.parse_args().files)))
