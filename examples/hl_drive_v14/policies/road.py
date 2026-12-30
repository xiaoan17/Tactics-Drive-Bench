"""Approximate body support on visible lane ribbons, no scoring polygons."""
import math
import numpy as np
from policies import v0,v1,v2

U=v0.TIME[:,None]/3.
BASIS=np.hstack((U**3,U**4,U**5))
# Position of the C² quintic before kinematic clipping, at the near-field samples.
INDEX=np.array([3,7,11,15])
PROJ=BASIS[INDEX]@np.linalg.pinv(BASIS)
DERIV=(np.hstack((3*U**2,4*U**3,5*U**4))[INDEX]/3.)@np.linalg.pinv(BASIS)


def supports(obs):
    lanes=obs['lanes']
    r=np.asarray(obs['reference'])
    starts,ends=[r[:-1,:2]],[r[1:,:2]]
    widths=[.25*(r[:-1,2]+r[:-1,3]+r[1:,2]+r[1:,3])]
    if lanes:
        p=np.array([l['points'] for l in lanes])
        starts.append(p[:,:-1].reshape(-1,2))
        ends.append(p[:,1:].reshape(-1,2))
        widths.append(np.repeat([.5*l['width'] for l in lanes],p.shape[1]-1))
    p=np.vstack(starts)
    d=np.vstack(ends)-p
    w=np.concatenate(widths)
    d2=(d*d).sum(1)
    valid=(d2>.0025)&(w>.4)&(w<10.)
    return p[valid],d[valid],w[valid],d2[valid]


def corners(e,paths):
    v=e['velocity']
    h=e['history']
    speed=math.hypot(*v)
    acc=np.clip([(speed-math.hypot(*e['history_velocity'][-2]))*10,-10*h[-2][2]*speed],
                [-3.,-4.5],[3.,4.5])
    t=v0.TIME[:,None]
    base=t*v+.5*t*t*acc
    residual=paths-base
    pos=base[INDEX]+PROJ@residual
    tangent=v+t[INDEX]*acc+DERIV@residual
    tangent/=np.maximum(.001,np.linalg.norm(tangent,axis=2))[...,None]
    along=tangent*(.5*e['length'])
    across=tangent[:,:,::-1]*np.array([-.5,.5])*e['width']
    return pos[:,:,None,:]+np.stack([along+across, along-across,-along+across,-along-across],axis=2)


def penalty(body,segs):
    p,d,w,d2=segs
    if not len(w):
        return np.zeros(len(body))
    x=body[...,0,None]-p[:,0]
    y=body[...,1,None]-p[:,1]
    u=np.clip((x*d[:,0]+y*d[:,1])/d2,0.,1.)
    margin=np.min(np.sqrt((x-u*d[:,0])**2+(y-u*d[:,1])**2)-w,axis=-1)
    risk=np.clip(margin+.13,0.,2.)**2
    return (risk.max(2)*np.array([1.,.85,.55,.32])).sum(1)


def shield(obs,path):
    e=obs['ego']
    v=math.hypot(*e['velocity'])
    if v<1.5 or v>29. or not obs['lanes'] or (v>16. and e['length']<7.):
        return path
    segs=supports(obs)
    if penalty(corners(e,path[None]),segs)[0] < .025:
        return path
    s=np.cumsum(np.linalg.norm(np.diff(path,axis=0,prepend=[[0.,0.]]),axis=1))
    # Smooth alternative steering paths, preserving the speed profile.
    recent=-math.sin(e['history'][-6][2])*2/v
    cap=min(.18,3.8/(v*v))
    hold=max(-cap,min(cap,recent))
    target=v1.curvature(obs,v)
    candidates=[path]+[v1.arc(s,k) for k in (hold,target,.5*(hold+target),0.)]
    tangent=np.diff(path,axis=0,prepend=[[0.,0.]])
    normal=tangent[:,::-1]*np.array([-1.,1.])
    normal/=np.maximum(.01,np.linalg.norm(normal,axis=1))[:,None]
    delta=normal*np.minimum(.66,.38*v0.TIME**2)[:,None]
    paths=np.stack(candidates+[path+delta,path-delta])
    geom=penalty(corners(e,paths),segs)
    diff=paths[:,INDEX]-path[INDEX]
    dist=np.sum(diff**2,axis=2)
    cost=geom+.028*dist.mean(1)
    cost[1:]+=.021
    if obs['neighbors']:
        margin=v2.gaps(obs,paths)[:,:9].min(2)
        cost+=1.3*np.square(np.maximum(.27-margin,0.)).sum(1)+1.*(margin.min(1)<=0.)
    return paths[np.argmin(cost)]
