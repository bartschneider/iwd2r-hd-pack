"""Make the pack's small portraits (<ID>_S.BMP, 168x168) from its large ones.

    python -I pipeline/portrait_small.py --game-small DIR [--pack pack/portraits]

DIR holds the game's own 42x42 <ID>_S.BMP files. Each is a close-up of the
large portrait, at its own place and size: this finds that place (normalised
correlation over a range of sizes, then a fine search), cuts the same part out
of the pack's <ID>_L.BMP and gives it the game picture's mean colour and
contrast. iwd2r shows the result where the game draws the small portrait.
The manifest's S entries are updated. Needs Pillow, numpy and scipy.
"""

import argparse
import hashlib
import json
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.optimize import minimize
from scipy.signal import fftconvolve

GAME = 42
SIZE = 168
LARGE = (420, 660)


def normalised(a):
    a = a - a.mean((0, 1))
    return a / np.sqrt((a * a).sum() + 1e-9)


def part(large, x, y, w, h):
    how = Image.BOX if w > 2 * GAME else Image.BICUBIC
    return np.asarray(large.resize((GAME, GAME), how, box=(x, y, x + w, y + h))).astype(float)


def find(large, small):
    """(correlation, (x, y, width, height)) of the small picture in the large one."""
    target = normalised(np.asarray(small).astype(float))
    ones = np.ones((GAME, GAME))
    found = []
    for width in np.geomspace(90, LARGE[0], 40):
        k = GAME / width
        size = (max(GAME, round(LARGE[0] * k)), round(LARGE[1] * k))
        a = np.asarray(large.resize(size, Image.BOX)).astype(float)
        dot = sum(fftconvolve(a[..., c], target[::-1, ::-1, c], 'valid') for c in range(3))
        spread = sum(fftconvolve(a[..., c] ** 2, ones, 'valid')
                     - fftconvolve(a[..., c], ones, 'valid') ** 2 / GAME ** 2 for c in range(3))
        score = dot / np.sqrt(np.maximum(spread, 1))
        row, column = np.unravel_index(score.argmax(), score.shape)
        found.append((score[row, column], column / k, row / k, width))
    found.sort(reverse=True)

    def miss(p):
        x, y, w, h = p
        if min(x, y) < 0 or min(w, h) < 40 or x + w > LARGE[0] or y + h > LARGE[1]:
            return 1
        return -(normalised(part(large, *p)) * target).sum()

    best = min((minimize(miss, [min(max(0, x), LARGE[0] - w), min(max(0, y), LARGE[1] - w), w, w],
                         method='Nelder-Mead', options={'xatol': .05, 'fatol': 1e-6, 'maxiter': 400})
                for _, x, y, w in found[:3]), key=lambda r: r.fun)
    return -best.fun, tuple(round(float(v), 2) for v in best.x)


def make(job):
    name, large_path, small_path, out = job
    large = Image.open(large_path).convert('RGB')
    small = Image.open(small_path).convert('RGB')
    if large.size != LARGE or small.size != (GAME, GAME):
        raise SystemExit(f'{name}: sizes {large.size} and {small.size}')
    match, (x, y, w, h) = find(large, small)
    fine = np.asarray(large.resize((SIZE, SIZE), Image.LANCZOS, box=(x, y, x + w, y + h))).astype(float)
    game = np.asarray(small).astype(float)
    coarse = np.asarray(Image.fromarray(fine.astype(np.uint8)).resize((GAME, GAME), Image.BOX)).astype(float)
    gain = np.clip(game.std((0, 1)) / np.maximum(coarse.std((0, 1)), 1), .7, 1.4)
    fine = np.clip((fine - coarse.mean((0, 1))) * gain + game.mean((0, 1)), 0, 255)
    result = Image.fromarray(np.rint(fine).astype(np.uint8))
    result.save(out)
    error = np.abs(np.asarray(result.resize((GAME, GAME), Image.BOX)).astype(float) - game).mean()
    return name, round(float(match), 4), (x, y, w, h), round(float(error), 2)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--game-small', type=Path, required=True)
    parser.add_argument('--pack', type=Path, default=Path('pack/portraits'))
    parser.add_argument('--jobs', type=int, default=3)
    args = parser.parse_args()
    names = sorted(p.name[:-6] for p in args.pack.glob('*_L.BMP'))
    jobs = [(n, args.pack / f'{n}_L.BMP', args.game_small / f'{n}_S.BMP', args.pack / f'{n}_S.BMP') for n in names]
    with Pool(args.jobs) as pool:
        made = {r[0]: r for r in pool.map(make, jobs)}

    path = args.pack / 'manifest.json'
    manifest = json.loads(path.read_text(encoding='utf-8'))
    manifest['pack']['S'] = '168x168 24-bit uncompressed BMP, cut from the L picture (pipeline/portrait_small.py)'
    for entry in manifest['portraits']:
        name, match, box, error = made[entry['id']]
        data = (args.pack / f'{name}_S.BMP').read_bytes()
        entry['files']['S'] = {
            'file': f'{name}_S.BMP', 'width': SIZE, 'height': SIZE, 'bit_count': 24, 'bytes': len(data),
            'sha256': hashlib.sha256(data).hexdigest(),
            'note': 'cut from the L picture where the game\'s own 42x42 S shows it (pipeline/portrait_small.py)',
            'crop_box_px_in_L': list(box), 'correlation_with_game_S': match, 'mae_vs_game_S_1x_box': error}
    path.write_text(json.dumps(manifest, indent=1) + '\n', encoding='utf-8')
    worst = sorted(made.values(), key=lambda r: r[1])[:5]
    print(f'{len(made)} small portraits; weakest matches: ' + ', '.join(f'{r[0]} {r[1]}' for r in worst))


if __name__ == '__main__':
    main()
