"""Causal traffic stream filter (identical algorithm to Tactics-Drive-Bench v0.2.1)."""
import math
from collections import deque


def clip(x, limit):
    return min(limit, max(-limit, x))


def step(z, old, points):
    x, y, h, vx, vy, L, W = z
    points.append((x, y))
    if old is None:
        return list(z)
    ox, oy, oh, ou, ov = old[:5]
    n = len(points) - 1
    ux = (x - points[0][0]) * 10 / n
    uy = (y - points[0][1]) * 10 / n
    ux += 0.4 * clip(vx - ux, 1.5)
    uy += 0.4 * clip(vy - uy, 1.5)
    speed = math.hypot(ux, uy)
    gain = min(1.0, max(0.0, (speed - 0.45) / 1.55))
    delta = math.remainder(math.atan2(uy, ux) - oh, math.tau)
    yaw = math.remainder(oh + clip(0.55 * gain * delta, 0.11), math.tau)
    alpha = 0.65 if speed > 2 else 0.36
    u = ou + alpha * clip(ux - ou, 1.6)
    v = ov + alpha * clip(uy - ov, 1.6)
    dx, dy = ox + 0.1 * ou - x, oy + 0.1 * ov - y
    w = min(0.35, 0.18 / max(1e-8, math.hypot(dx, dy)))
    return [x + w * dx, y + w * dy, yaw, u, v, L, W]


class Stream:
    def __init__(self):
        self.history = {}
        self.last = {}

    def push(self, frame):
        histories, out = {}, {}
        for i, z in frame.items():
            history = self.history.get(i)
            if history is None:
                history = deque(maxlen=5)
            out[i] = step(z, self.last.get(i), history)
            histories[i] = history
        self.history = histories
        self.last = out
        return out


class Traffic:
    """Index only at/before the observation clock. Reset on missing tracks."""

    def __init__(self):
        self.source = None
        self.values = []

    def until(self, raw, end):
        assert 0 <= end < len(raw)
        if self.source is not raw or len(self.values) > end + 1:
            self.source = raw
            self.f = Stream()
            self.values = []
        while len(self.values) <= end:
            self.values.append(self.f.push(raw[len(self.values)]))
        return self.values
