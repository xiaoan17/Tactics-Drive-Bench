"""Intervene on top of stable tracking only for an actual motion conflict or a long vehicle."""
import math
from policies import v0, v1, v2, v4, v7, v10, v11, v13

DEPENDENCIES = (*v13.DEPENDENCIES, v13)


def policy(obs, step):
    e = obs['ego']
    v = math.hypot(*e['velocity'])
    if e['length'] > 8. and v > 12.:
        return v13.policy(obs, step)
    base = v4.policy(obs, step)
    if v < .15:
        return base
    traffic = obs['neighbors']
    rear = v10.rear_pressure(obs, v)
    cross = False
    if traffic:
        gap = v2.gaps(obs, base[None])[0]
        cross = any(n['x'] > .5*e['length'] and abs(n['heading']) > .65 and
                    gap[:12, i].min() < .48 for i,n in enumerate(traffic))
    if rear or cross:
        return v11.policy(obs, step)
    if v < 3. and v0.following(obs, v) >= 0. and (not traffic or gap.min() > 1.):
        k = v1.curvature(obs, v)
        a = min(1.5, v1.cruise(obs, v, k) + .22)
        return v7.plan(obs, v, k, a, v10.select)
    if 3. < v < 9. and e['length'] > 6.:
        return v11.check(obs,v,base)
    return base
