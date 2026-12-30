"""Use lane-ribbon corrections only where the visible branch fits the speed and heading."""
import math
from policies import v0,v1,v2,v3,v5,v6,v7,v10,road

DEPENDENCIES=(*v10.DEPENDENCIES,v10)


def check(obs,v,path):
    p=obs['reference']
    e=obs['ego']
    # Short lane polylines near a fork can omit the straight-through continuation.
    # Don't steer hard onto a mapped exit that would exceed the lateral limit.
    if 8.5<v<15.5 and e['length']<8.:
        return path
    if v<2.2 or (v<4. and e['length']>10.):
        return path
    if abs(e['history'][-6][2])>.12 and p[min(3,len(p)-1)][1]*e['history'][-6][2]>0:
        return path
    return road.shield(obs,path)


def policy(obs,step):
    v=math.hypot(*obs['ego']['velocity'])
    k=v1.curvature(obs,v)
    path=v7.plan(obs,v,k,v7.throttle(obs,v,k),v10.select)
    return check(obs,v,path)
