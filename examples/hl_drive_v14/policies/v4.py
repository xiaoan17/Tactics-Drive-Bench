"""Blend two steering geometries, damp acceleration switches and gate passing offsets."""
import math
import numpy as np
from policies import v0, v1, v2, v3

DEPENDENCIES = (v0, v1, v2, v3)


def policy(obs, step):
    ego = obs['ego']
    v = math.hypot(*ego['velocity'])
    k = v1.curvature(obs,v)
    a = v1.cruise(obs,v,k)
    # Smooth motion through a wide, tight bend with a locally feasible arc.
    # Keep the full centerline at speed to avoid extrapolating yaw along a straight.
    arc_weight = max(0.,min(1.,(9.-v)/3.))*.75
    if abs(obs['reference'][0][1]) > 2.7:
        arc_weight = 1.

    def path(accel):
        s = v0.distances(v,accel)
        xy = v2.guide(obs,v,k,s)
        if arc_weight:
            xy = xy*(1.-arc_weight)+v1.arc(s,k)*arc_weight
        return xy

    selected = path(a)
    if not obs['neighbors'] or v < .15:
        return selected
    nominal = v2.gaps(obs,selected[None])[0]
    if nominal.min() < .18:
        prior = (v-math.hypot(*ego['history_velocity'][-4]))/.3
        prior = max(-3.,min(2.,prior))
        # Allow rapid emergency braking only for imminent geometric overlap.
        urgent = nominal[:7].min() < -.1
        delta = 2.6 if urgent else .95
        braking = max(-3.,prior-delta)
        actions = np.array([a,min(a,max(-1.35,braking)),min(a,braking),
                            max(a,min(1.45,prior+.85))])
        paths = np.stack([selected]+[path(u) for u in actions[1:]])
        gap = v2.gaps(obs,paths).min(axis=2)
        loss = np.maximum(0.,.32-gap)**2
        cost = (loss/(1.+v0.TIME[1::2]**2)).sum(1)
        cost += .45*(gap.min(1)<=0.) + .085*(actions-prior)**2 + .04*(actions-a)**2
        selected = paths[np.argmin(cost)]
    if ego['width']>2.4 and v>10.:
        return v3.lateral_options(obs,v,selected)
    return selected
