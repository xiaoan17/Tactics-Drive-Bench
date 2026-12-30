"""Carry observed longitudinal acceleration forward and open gaps from rear traffic."""
import math
import numpy as np
from policies import v0, v1, v2, v3

DEPENDENCIES = (v0,v1,v2,v3)


def cruise(obs,v,k):
    ego=obs['ego']
    prior=(v-math.hypot(*ego['history_velocity'][-6]))*2
    prior=min(2.,max(-2.6,prior))
    # Yield at a standstill. Remain on the brakes when entering a slow stop.
    if v<.10 and prior<.10:
        return 0.
    target=.15+1.05*max(0.,1.-v/16.)
    lat=abs(k)*v*v
    if lat>2.4:
        target=min(target, .3-.65*(lat-2.4))
    if prior < -1. and v < 6.:
        target=min(target,.72*prior)
    follow=v0.following(obs,v)
    if follow<0.:
        target=min(target,follow)
    # Do not brake hard for parallel vehicles moving away to the side.
    if follow<-.5 and not any(0<n['x']<3*v+6 and abs(n['y'])<.4*(ego['width']+n['width'])
                              and n['vx']<v+1 for n in obs['neighbors']):
        target=max(target,-.35)
    return .55*prior+.45*target


def select(obs,v,a,make):
    ego=obs['ego']
    path=make(a)
    if not obs['neighbors'] or v<.10:
        return path
    gap=v2.gaps(obs,path[None])[0]
    if gap.min()<.30:
        prior=(v-math.hypot(*ego['history_velocity'][-4]))/.3
        prior=max(-3.,min(2.,prior))
        urgent=gap[:7].min()<-.05
        up,down=(1.8,2.7) if urgent else (1.05,1.3)
        actions=np.array([a,min(a,max(-1.4,prior-down)),min(a,max(-3.,prior-down)),
                          max(a,min(2.,prior+up))])
        paths=np.stack([path]+[make(u) for u in actions[1:]])
        gap=v2.gaps(obs,paths).min(axis=2)
        loss=np.maximum(0.,.40-gap)**2
        cost=(loss/(1.+v0.TIME[1::2]**2)).sum(1)
        cost+=.9*(gap.min(1)<=0.)+.05*(actions-prior)**2+.065*(actions-a)**2
        path=paths[np.argmin(cost)]
    if ego['width']>2.4 and v>10.:
        return v3.lateral_options(obs,v,path)
    return path


def policy(obs,step):
    v=math.hypot(*obs['ego']['velocity'])
    k=v1.curvature(obs,v)
    weight=max(0.,min(1.,(9.-v)/3.))*.75
    if abs(obs['reference'][0][1])>2.7:
        weight=1.
    def make(a):
        s=v0.distances(v,a)
        xy=v2.guide(obs,v,k,s)
        return xy*(1.-weight)+v1.arc(s,k)*weight if weight else xy
    return select(obs,v,cruise(obs,v,k),make)
