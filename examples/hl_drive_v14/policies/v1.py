"""Bound curvature using near-field pursuit and causal heading change."""
import math
import numpy as np
from policies import v0

DEPENDENCIES = (v0,)


def curvature(obs, v):
    look = min(18., max(4., 1.10*v+1.8))
    pts = obs['reference']
    x, y = v0.center(pts, np.array([look]))[0]
    offset = math.hypot(*pts[0][:2])
    h = obs['ego']['history']
    recent = -h[-5][2]
    memory = math.sin(recent)/(.4*max(2.,v))
    limit = min(.20, 4./max(1.,v*v))
    pursuit = 2*y/max(1.,x*x+y*y)
    # Reject a route that jumps to a remote lane or folds behind the vehicle.
    if x < .35*look or offset > 3.:
        pursuit = memory
    k = .82*pursuit+.18*memory
    return max(-limit,min(limit,k))


def cruise(obs, v, k):
    ego = obs['ego']
    prior = (v-math.hypot(*ego['history_velocity'][-6]))*2.
    free = .52*max(0.,1.-v/14.) + .60*max(-2.,min(1.8,prior))
    if v < .15 and prior < .1:
        free = 0.
    if abs(k)*v*v > 3.:
        free = min(free,-.5)
    follow = v0.following(obs,v)
    return min(free, follow) if follow < 0 else free


def arc(s, k):
    if abs(k)<1e-6:
        return np.column_stack([s,np.zeros_like(s)])
    return np.column_stack([np.sin(k*s),1.-np.cos(k*s)])/k


def policy(obs, step):
    v = math.hypot(*obs['ego']['velocity'])
    k = curvature(obs,v)
    return arc(v0.distances(v,cruise(obs,v,k)),k)
