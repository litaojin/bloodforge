"""Shared indoor camera arc for the Autumn render-mode comparison."""
import numpy as np

from stage.scene import local_matrix, look_at

POSITIONS = np.asarray([[-2.65, -2.25, 1.57], [-1.65, -3.30, 1.56], [.12, -3.55, 1.52],
                        [2.10, -2.96, 1.50], [3.50, -1.65, 1.50], [3.74, -.30, 1.53]])
TARGETS = np.asarray([[.90, 2.27, 1.43], [.82, 2.15, 1.40], [.93, 2.22, 1.43],
                      [1.0, 2.12, 1.41], [.96, 2.0, 1.35], [.72, 1.70, 1.29]])


def evaluate(points, t):
    f = t * (len(points) - 1)
    i = min(int(f), len(points) - 2)
    a, b, c, d = [points[k] for k in (max(i - 1, 0), i, i + 1, min(len(points) - 1, i + 2))]
    u = f - i
    return .5 * ((2*b) + (-a+c)*u + (2*a-5*b+4*c-d)*u*u + (-a+3*b-3*c+d)*u*u*u)


def camera_pose(t):
    t = .75*t + .25*t*t*(3-2*t)
    pos, target = evaluate(POSITIONS, t), evaluate(TARGETS, t)
    return np.asarray(local_matrix(pos, look_at(pos, target), [1, 1, 1]))
