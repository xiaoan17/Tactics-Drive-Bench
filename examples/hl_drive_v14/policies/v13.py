"""Separate slow rolling traffic from crossing decisions and high-speed lane keeping."""
import math
from policies import v0, v1, v4, v5, v7, v10, v11

DEPENDENCIES = (*v11.DEPENDENCIES, v4, v11)


def policy(obs, step):
    e = obs['ego']
    v = math.hypot(*e['velocity'])
    k = v1.curvature(obs, v)
    if v >= 13. and e['length'] < 7.:
        return v4.policy(obs, step)
    a = v7.throttle(obs, v, k)
    choose = v10.select
    if .12 <= v < 3.:
        # Preserve a rolling gap while the driver finishes a deceleration.
        # Only encourage progress if there is no leader restricting it.
        prior = 2.*(v-math.hypot(*e['history_velocity'][-6]))
        if v0.following(obs, v) >= 0.:
            a = max(a, .42 + .54*min(1.8, max(-1.5, prior)))
        choose = v5.select
    if v > 15. and e['length'] > 10. and v10.rear_pressure(obs,v):
        choose = v5.select
    path = v7.plan(obs, v, k, a, choose)
    return v11.check(obs, v, path)
