"""Treat a poorly separated crossing differently from a close following vehicle."""
import math
import numpy as np
from policies import v0, v1, v2, v3, v5, v6, v7, road

DEPENDENCIES=(v0,v1,v2,v3,v5,v6,v7,road)


def rear_pressure(obs,v):
    e=obs['ego']
    for n in obs['neighbors']:
        if n['x']>=0 or abs(n['y'])>.47*(e['width']+n['width']) or n['vx']<v-.4:
            continue
        space=-n['x']-.5*(e['length']+n['length'])
        if -.3<space<1.35+max(0.,(n['vx']-v)*1.2):
            return True
    return False


def select(obs,v,a,make):
    e=obs['ego']
    neighbors=obs['neighbors']
    if not neighbors:
        return make(a)
    prior=max(-3.,min(2.,(v-math.hypot(*e['history_velocity'][-4]))/.3))
    if rear_pressure(obs,v) and a>-.8 and v0.following(obs,v)>=0.:
        a=max(a,min(1.25,prior+.65))
    path=make(a)
    if v<.12:
        return path
    initial=v2.gaps(obs,path[None])[0]
    danger=initial.min()
    # A crossing ahead should not be resolved by maximizing impact speed.
    crossing=[i for i,n in enumerate(neighbors) if n['x']>.5*e['length']
              and (abs(n['heading'])>.65 or n['speed']<.5) and abs(n['y'])<25.
              and initial[:12,i].min()<.88]
    if crossing or danger<.3:
        urgent=initial[:7].min()<-.05
        down=2.7 if urgent else 1.3
        up=1.8 if urgent else 1.05
        if crossing:
            down=max(down,2.)
            up=.35
        actions=[a,min(a,max(-1.4,prior-down)),min(a,max(-3.,prior-down)),max(a,min(2.,prior+up))]
        if crossing:
            actions.extend([min(a,-2.85),min(a,-.65)])
        paths=np.stack([path]+[make(u) for u in actions[1:]])
        gaps=v2.gaps(obs,paths)
        margin=gaps.min(2)
        loss=np.maximum(0.,.40-margin)**2
        cost=(loss/(1.+v0.TIME[1::2]**2)).sum(1)
        actions=np.asarray(actions)
        cost+=.9*(margin.min(1)<=0.)+.05*(actions-prior)**2+.065*(actions-a)**2
        if crossing:
            prox=gaps[:,:12,crossing].min(axis=(1,2))
            cost+=.7*np.maximum(0.,.85-prox)**2+.24*np.maximum(actions,0.)**2
            cost+=.19*np.maximum(0.,actions+1.)*(prox<.15)
        path=paths[np.argmin(cost)]
    if e['width']>2.4 and v>10.:
        return v3.lateral_options(obs,v,path)
    return path


def policy(obs,step):
    v=math.hypot(*obs['ego']['velocity'])
    k=v1.curvature(obs,v)
    path=v7.plan(obs,v,k,v7.throttle(obs,v,k),select)
    return road.shield(obs,path)
