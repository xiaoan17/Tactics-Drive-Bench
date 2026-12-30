"""Reference following with a curvature guard and short-horizon conflict checks."""
import math
import numpy as np
from policies import v0, v1

DEPENDENCIES = (v0, v1)


def guide(obs, v, k, s):
    ref = obs['reference']
    target = v0.center(ref,s)
    h = np.diff(target,axis=0)
    offset = math.hypot(*ref[0][:2])
    # At a fork a nearest map successor can demand an infeasible turn.
    # Use the local tangent if the remote branch would dominate the C2 fit.
    bend = np.abs(h[:,1]) > .85*np.linalg.norm(h,axis=1)
    if v > 8.5 and (np.any(bend) or target[-1,0] < .65*s[-1]):
        recent = -obs['ego']['history'][-5][2]
        k_hist = math.sin(recent)/(.4*v)
        return v1.arc(s, min(3./v**2,max(-3./v**2,k_hist)))
    if offset>2.7 or target[-1,0]<0.:
        return v1.arc(s,k)
    w = np.minimum(1.,s/max(4.,v*1.2))
    base = np.column_stack([s,np.zeros_like(s)])
    return base+(target-base)*(w*w*(3.-2.*w))[:,None]


def gaps(obs, paths):
    """Separating axis margins for every candidate, time and visible neighbor."""
    n = obs['neighbors']
    x,y,yaw,vx,vy,L,W = np.array([[b[kk] for kk in
        ('x','y','heading','vx','vy','length','width')] for b in n]).T
    # All velocity extrapolation here is arithmetic in the current ego frame.
    t = v0.TIME[1::2,None]
    p = paths[:,1::2]
    dx = (x+t*vx)-p[:,:,0,None]
    dy = (y+t*vy)-p[:,:,1,None]
    diff = np.diff(paths,axis=1)[:,::2]
    head = np.arctan2(diff[:,:,1],diff[:,:,0])[:,:,None]
    c,s = np.cos(head),np.sin(head)
    a,b = np.cos(yaw),np.sin(yaw)
    cc,ss = abs(c*a+s*b),abs(s*a-c*b)
    l,w = obs['ego']['length'],obs['ego']['width']
    return np.maximum.reduce([
        abs(dx*c+dy*s)-.5*(l+L*cc+W*ss),
        abs(dy*c-dx*s)-.5*(w+L*ss+W*cc),
        abs(dx*a+dy*b)-.5*(L+l*cc+w*ss),
        abs(dy*a-dx*b)-.5*(W+l*ss+w*cc)])


def choose(obs, v, k, a, make_path):
    base = make_path(a)
    if not obs['neighbors'] or v < .15:
        return base
    # Only expand the search near a nominal footprint conflict.
    if gaps(obs,base[None]).min() > .30:
        return base
    opts = np.array([a, min(a,-1.2), -2.8, min(1.6,a+1.15)])
    paths = np.stack([base]+[make_path(x) for x in opts[1:]])
    clearance = gaps(obs,paths).min(axis=2)
    risk = np.maximum(0.,.40-clearance)
    cost = (risk**2/(1.+v0.TIME[1::2])).sum(axis=1) + .07*(opts-a)**2
    cost += .65*(clearance.min(axis=1)<=0.)
    return paths[np.argmin(cost)]


def policy(obs, step):
    v = math.hypot(*obs['ego']['velocity'])
    k = v1.curvature(obs,v)
    a = v1.cruise(obs,v,k)
    return choose(obs,v,k,a,lambda u: guide(obs,v,k,v0.distances(v,u)))
