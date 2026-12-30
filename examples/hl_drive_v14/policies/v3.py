"""Account for body overhang and preserve lateral room beside passing vehicles."""
import math
import numpy as np
from policies import v0, v1, v2

DEPENDENCIES = (v0, v1, v2)


def lateral_options(obs, v, path):
    e = obs['ego']
    if v < 1. or not obs['neighbors']:
        return path
    # Only consider a lateral shift for parallel traffic beside us.
    neighbors = [n for n in obs['neighbors']
                 if abs(n['heading']) < .35 and 1.2 < abs(n['y']) < 6.5
                 and abs(n['x']) < .5*(e['length']+n['length']) + 1.5*abs(n['vx']-v)+1.]
    if not neighbors:
        return path
    side = dict(obs,neighbors=neighbors)
    if v2.gaps(side,path[None]).min() > .28:
        return path
    # Smooth offset in the path normal. Cost all surrounding vehicles together.
    tangent = np.diff(path,axis=0,prepend=[[0.,0.]])
    normal = tangent[:,::-1]*[-1.,1.]
    normal /= np.maximum(.01,np.linalg.norm(tangent,axis=1))[:,None]
    w = np.minimum(1.,v0.TIME/max(1.2,3./v))
    shift = np.array([0., .38, -.38, .76, -.76])
    paths = path + shift[:,None,None]*(w*w*(3.-2.*w))[:,None]*normal
    margin = v2.gaps(obs,paths).min(axis=2)
    # Preserve existing lateral alignment if lateral adjustment does not help.
    hazard = np.maximum(0.,.32-margin)
    cost = (hazard**2/(1.+v0.TIME[1::2])).sum(axis=1)+.45*shift**2
    cost += .75*(margin.min(axis=1)<=0.)
    return paths[np.argmin(cost)]


def policy(obs, step):
    v = math.hypot(*obs['ego']['velocity'])
    k = v1.curvature(obs,v)
    a = v1.cruise(obs,v,k)
    length = obs['ego']['length']
    ref = obs['reference']
    # An entire wide multilane turn may be represented by one centerline.
    # Decay toward its center slowly when the logged offset already fits.
    room = max(0.,min(ref[0][2:])-.5*obs['ego']['width'])
    trim = np.clip(ref[0][1],-.65*room,.65*room) if room>1.8 else 0.

    def make(u):
        s = v0.distances(v,u)
        xy = v2.guide(obs,v,k,s)
        if length>7. and v>8.:
            w = np.minimum(1.,s/max(1.9*v,2.5*length))
            xy[:,1] *= .25+.75*w*w*(3.-2.*w)
        if trim and abs(ref[0][1])<2.7:
            xy[:,1] -= trim*(1.-np.exp(-v0.TIME**2))
        return xy

    path = v2.choose(obs,v,k,a,make)
    return lateral_options(obs,v,path)
