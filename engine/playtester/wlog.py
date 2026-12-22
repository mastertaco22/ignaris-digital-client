"""Start-up steps of the card-test worker processes, to tell where they stop when they do not answer.
Each worker keeps its furthest step in its own small file (workers/<pid>.txt in the data folder): one shared file
loses lines on Windows when several workers write at once. No heavy imports here: this runs first in a worker."""
import os

STEPS = ['started', 'loaded the card engine', 'ready']


def folder():
    d = os.environ.get('IGNARIS_DATA'); return os.path.join(d, 'workers') if d else None


def mark(step):
    f = folder()
    if not f: return
    try:
        os.makedirs(f, exist_ok=True)
        with open(os.path.join(f, f'{os.getpid()}.txt'), 'w', encoding='utf-8') as h: h.write(step)
    except Exception: pass


def reset():
    f = folder()
    if not f or not os.path.isdir(f): return
    for n in os.listdir(f):
        try: os.remove(os.path.join(f, n))
        except Exception: pass


def furthest():
    """pid -> the furthest step it reached."""
    out = {}; f = folder()
    try:
        for n in os.listdir(f):
            if n.endswith('.txt'):
                s = open(os.path.join(f, n), encoding='utf-8').read().strip()
                if s in STEPS: out[int(n[:-4])] = s
    except Exception: pass
    return out
