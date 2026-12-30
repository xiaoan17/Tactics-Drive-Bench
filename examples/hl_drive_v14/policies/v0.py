"""Straight-ahead following gap and smooth convergence to the map reference."""
import math
import numpy as np

TIME = np.arange(1,31)*.1


def following(obs, v):
    a = 0.
    ego = obs['ego']
    for car in obs['neighbors']:
        if (car['x'] <= 0 or abs(car['heading']) > .45
                or abs(car['y']) > .5*(ego['width']+car['width'])):
            continue
        gap = car['x'] - .5*(ego['length']+car['length'])
        desired = 1.5 + max(0., .85*v + v*(v-car['vx'])/4.)
        a = min(a, 1.5*(1.-(desired/max(gap,.5))**2))
    return max(-3.,a)


def distances(v, a):
    t = np.minimum(TIME, v/max(-a,1e-6)) if a<0 else TIME
    return (v+.5*a*t)*t


def center(points, s):
    p = np.asarray(points)[:,:2]
    p = p[np.r_[True, np.linalg.norm(np.diff(p,axis=0),axis=1)>.001]]
    if len(p)<2:
        return np.column_stack([s, np.zeros_like(s)])
    d = np.diff(p,axis=0)
    arc = np.r_[0.,np.cumsum(np.linalg.norm(d,axis=1))]
    end = d[-1]/(arc[-1]-arc[-2])
    xy = np.column_stack([np.interp(s,arc,col) for col in p.T])
    return xy+np.maximum(0.,s-arc[-1])[:,None]*end


def policy(obs, step):
    v = math.hypot(*obs['ego']['velocity'])
    s = distances(v, following(obs,v))
    target = center(obs['reference'],s)
    free = np.column_stack([s,np.zeros_like(s)])
    blend = np.minimum(1.,s/max(4.,v*1.2))
    return free+(target-free)*(blend*blend*(3.-2.*blend))[:,None]
