"""Keep near-stop progress when free, preserve high-speed alignment and soften wide-lane recentering."""
import math
import numpy as np
from policies import v0, v1, v2, v3, v5, v6

DEPENDENCIES=(v0,v1,v2,v3,v5,v6)


def throttle(obs,v,k):
    e=obs['ego']
    follow=v0.following(obs,v)
    prior=(v-math.hypot(*e['history_velocity'][-6]))*2.
    if v<.12:
        ref=obs['reference']
        if (ref[-1][0]<3. and math.hypot(*ref[-1][:2])<4.) or prior<-.2 or follow<0:
            return 0.
        # Low-speed creep only in a clear forward corridor.
        for n in obs['neighbors']:
            if n['x']>-.5*e['length'] and n['x']<.5*(e['length']+n['length'])+5.:
                if abs(n['y'])<.5*(e['width']+n['width'])+1. or abs(n['y']+n['vy']*2.)<3.:
                    return 0.
        return .46
    a=v5.cruise(obs,v,k)
    if follow<0. or prior<-.85 or abs(k)*v*v>2.65:
        return a
    # Reach cruising speed gently instead of decaying acceleration to zero.
    target=min(1.38,max(.22,1.52-.075*v))
    if v<2. and prior<0.:
        target*=.5
    return .65*min(1.75,prior)+.35*target


def plan(obs,v,k,a,select):
    e=obs['ego']
    p=obs['reference']
    y0=p[0][1]
    if v>15. and e['length']>10.:
        k=v6.steer(obs,v)
        return select(obs,v,a,lambda u: v1.arc(v0.distances(v,u),k))
    weight=max(0.,min(1.,(9.-v)/3.))*.75
    if abs(y0)>2.7:
        weight=1.
    # For curved roads, temper the early approach to the lane midpoint.
    room=min(p[0][2:])-.5*e['width']
    trim=min(.58,max(0.,(room-1.1)*.37))
    if trim and abs(y0)>.3 and abs(y0)<2.7 and v<12.:
        steer=v6.steer(obs,v)
        k+=trim*(steer-k)
    def make(u):
        s=v0.distances(v,u)
        xy=v2.guide(obs,v,k,s)
        if weight:
            xy=xy*(1.-weight)+v1.arc(s,k)*weight
        return xy
    return select(obs,v,a,make)


def policy(obs,step):
    v=math.hypot(*obs['ego']['velocity'])
    k=v1.curvature(obs,v)
    return plan(obs,v,k,throttle(obs,v,k),v5.select)
