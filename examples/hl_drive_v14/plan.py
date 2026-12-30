"""Causal adapter for the frozen HL-Drive v14 policy on Hurong-30."""
import math
from pathlib import Path
import sys

import numpy as np

# Keep the archived modules byte-identical, including their absolute imports.
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
try:
    from policies import v14
finally:
    sys.path.pop(0)
if Path(v14.__file__).resolve().parents[1] != HERE:
    raise ImportError("Conflicting policies package. Run this plug-in in a fresh process.")

ACTION_CODES = {"Straight Ahead": 0, "Left Turn": 1, "Right Turn": 2, "FOLLOW_EXIT_ROAD": 0}
KNOTS = np.array([0., 3., 6., 9., 12., 16., 20., 25., 30., 36., 42., 50.])


def guide(xy, origin, c, s, half_width):
    """Match the Chapter 6 reference knots and the Bench single guide lane."""
    arc = np.r_[0., np.cumsum(np.linalg.norm(np.diff(xy, axis=0), axis=1))]
    rel = xy - origin
    x, y = rel.T
    local = np.column_stack((c*x+s*y, c*y-s*x))
    delta = np.diff(local, axis=0)
    length2 = np.einsum('ij,ij->i', delta, delta)
    u = np.einsum('ij,ij->i', -local[:-1], delta) / np.maximum(length2, 1e-24)
    u = np.clip(u, 0., 1.)
    dist = local[:-1] + u[:, None]*delta
    i = np.argmin(np.einsum('ij,ij->i', dist, dist))
    start = arc[i] + u[i]*(arc[i+1]-arc[i])
    remaining = arc[-1] - start
    if remaining < 5.:
        query = np.linspace(max(0., start-2.), arc[-1], 6)
    else:
        knots = KNOTS[KNOTS <= remaining]
        if remaining < 50. and (len(knots) < 4 or remaining-knots[-1] > 2.5):
            knots = np.r_[knots, remaining]
        query = start + knots
    ref = np.column_stack([np.interp(query, arc, col) for col in local.T])
    reference = [[float(x), float(y), half_width, half_width] for x,y in ref]
    near = local[np.linalg.norm(rel, axis=1) <= 50.]
    lanes = []
    if len(near) > 1 and np.hypot(*near.T).min() <= 45.:
        idx = np.linspace(0, len(near)-1, 8).round().astype(int)
        lanes.append(dict(role='route', width=round(2*half_width, 2), points=near[idx].tolist()))
    return reference, lanes


def encode(o):
    """Convert the ten causal states, assigned guide and measured neighbors."""
    hist = np.asarray(o['ego'], dtype=float)
    if hist.shape != (10, 7) or not np.isfinite(hist).all():
        raise ValueError('Expected ten finite [x,y,yaw,vx,vy,length,width] observations')
    x0, y0, h0, _, _, length, width = hist[-1]
    c, s = math.cos(h0), math.sin(h0)
    rotation = np.array([[c, -s], [s, c]])

    def rotate(x, y):
        return x*c+y*s, y*c-x*s

    def yaw(h):
        return (h-h0+math.pi) % (2*math.pi) - math.pi

    xy = rotate(hist[:, 0]-x0, hist[:, 1]-y0)
    past = np.column_stack((*xy, yaw(hist[:, 2]))).astype(np.float32)
    vel = np.column_stack(rotate(hist[:, 3], hist[:, 4])).astype(np.float32)
    acc = np.gradient(vel, axis=0)*10.
    ego = dict(history=past.tolist(), history_velocity=vel.tolist(),
               history_acceleration=acc.tolist(), velocity=vel[-1].tolist(),
               acceleration=acc[-1].tolist(), length=length, width=width, hist_dt=.1)
    cars = []
    for states in o['neighbors'].values():
        if len(states) != 10:
            raise ValueError('Expected ten neighbor slots, using None for missing states')
        if states[-1] is None:
            continue
        x, y, h, vx, vy, length, width = states[-1]
        x, y = rotate(x-x0, y-y0)
        d = math.hypot(x, y)
        if d > 50.:
            continue
        vx, vy = rotate(vx, vy)
        j = next(i for i, z in enumerate(states) if z is not None)
        first = rotate(states[j][0]-x0, states[j][1]-y0)
        car = dict(type='veh', x=x, y=y, heading=yaw(h), speed=math.hypot(vx, vy),
                   vx=vx, vy=vy, length=length, width=width, dist=d,
                   disp_start=list(first), disp_end=[x,y], disp_window_s=max(.1, (9-j)*.1))
        cars.append((d, j, car))
    cars.sort(key=lambda item: item[:2])
    ref, lanes = guide(np.asarray(o['guide'], float), hist[-1,:2], c, s, o['corridor_half_width_m'])
    obs = dict(ego=ego, navigation=ACTION_CODES[o['nav']['action']], reference=ref,
               neighbors=[car for _, _, car in cars[:16]], lanes=lanes)
    return obs, hist[-1,:2], rotation


def plan(observation):
    obs, origin, rotation = encode(observation)
    local = v14.policy(obs, observation['step'])
    return local @ rotation.T + origin
