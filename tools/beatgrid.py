"""Motion v2 beat grids for the music library (run with the tools venv: ~/rachel-tools-venv/bin/python tools/beatgrid.py [music_dir]).

Writes <track>.beats.json next to every track: {"bpm", "period", "t0", "beats": [s...], "strong": [s...], "duration"}.
The beat_track tempo scalar can be off by ~2%, so the beat sequence is least-squares fitted to an even grid t = t0 + i*T
(method from video-shotcraft references/music-beat-sync.md). "strong" = beats whose onset strength is in the top 25%.
motion_v2.beat_grid() reads these files; tracks without one fall back to a numpy energy-flux estimate.
"""
import json, os, sys

import librosa
import numpy as np


def analyse(path):
    y, sr = librosa.load(path, sr=22050, mono=True)
    dur = len(y) / sr
    y_h, y_p = librosa.effects.hpss(y)
    env = librosa.onset.onset_strength(y=y_p, sr=sr)
    tempo, frames = librosa.beat.beat_track(onset_envelope=env, sr=sr)
    times = librosa.frames_to_time(frames, sr=sr)
    if len(times) < 8:
        return None
    idx = np.arange(len(times))
    T, t0 = np.polyfit(idx, times, 1)
    grid = [float(t0 + i * T) for i in range(int((dur - t0) / T) + 1) if t0 + i * T >= 0]
    st = [float(env[min(len(env) - 1, librosa.time_to_frames(t, sr=sr))]) for t in grid]
    thr = float(np.percentile(st, 75)) if st else 0
    strong = [g for g, s in zip(grid, st) if s >= thr]
    return {'bpm': round(60.0 / T, 2), 'period': round(float(T), 4), 't0': round(float(t0), 4), 'duration': round(dur, 2),
            'beats': [round(g, 3) for g in grid], 'strong': [round(g, 3) for g in strong]}


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser('~/rachel-music')
    for d, _, files in os.walk(root):
        for f in sorted(files):
            if not f.lower().endswith(('.mp3', '.m4a', '.wav')):
                continue
            p = os.path.join(d, f)
            out = p + '.beats.json'
            if os.path.isfile(out) and '--force' not in sys.argv:
                continue
            try:
                res = analyse(p)
            except Exception as e:
                print('skip', p, type(e).__name__, e)
                continue
            if res:
                json.dump(res, open(out, 'w'))
                print('%-60s %6.1f bpm %3d beats' % (os.path.relpath(p, root), res['bpm'], len(res['beats'])))


if __name__ == '__main__':
    main()
