"""Near-field curvature tracking, with offset retention in wide lanes."""
import math
import numpy as np
from policies import v0,v1,v2,v3,v5

DEPENDENCIES=(v0,v1,v2,v3,v5)


def steer(obs,v):
    e=obs['ego']
    h=-e['history'][-6][2]
    memory=2*math.sin(h)/max(2.,v)
    p=obs['reference']
    x0,y0,wl,wr=p[0]
    look=max(4.2,min(19.,v*1.07+1.6))
    target=v0.center(p,np.array([look,.73*look]))
    x,y=target[0]
    wide=min(wl,wr)-.5*e['width']
    # Some centre lines describe an entire multilane bend. Don't cut across it.
    hold=max(0.,min(.88,(wide-.8)*.65))
    if e['length']>8.:
        hold=max(hold,.66)
    y-=hold*y0
    pursuit=2*y/max(1.,x*x+y*y)
    limit=min(.18,3.85/max(1.,v*v))
    if x<.5*look or math.hypot(x0,y0)>max(wl,wr)+1.:
        pursuit=memory
    # Reject a geometrically implausible exit on the opposite side of a bend.
    if abs(h)>.13 and pursuit*h<0 and abs(pursuit-memory)>.05:
        pursuit=.8*memory
    if v>9 and abs(pursuit)>1.8*limit:
        pursuit=.3*pursuit+.7*memory
    k=.86*pursuit+.14*memory
    return max(-limit,min(limit,k))


def policy(obs,step):
    v=math.hypot(*obs['ego']['velocity'])
    k=steer(obs,v)
    def make(a):
        return v1.arc(v0.distances(v,a),k)
    return v5.select(obs,v,v5.cruise(obs,v,k),make)
