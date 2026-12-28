"""Pure-Python port of C2KinematicSmoothTracker (v0.2.1 C2 closed-loop executor)."""
import math


def _solve_linear(a, b):
    n = len(b)
    m = [list(a[i]) + [b[i]] for i in range(n)]
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(m[r][i]))
        m[i], m[p] = m[p], m[i]
        piv = m[i][i]
        if abs(piv) < 1e-18:
            piv = 1e-18
        for j in range(i, n + 1):
            m[i][j] /= piv
        for r in range(n):
            if r == i:
                continue
            f = m[r][i]
            for j in range(i, n + 1):
                m[r][j] -= f * m[i][j]
    return [m[i][n] for i in range(n)]


def _least_squares_3(basis, target):
    # basis: N x 3
    btb = [[0.0] * 3 for _ in range(3)]
    btr = [0.0] * 3
    for row, t in zip(basis, target):
        for i in range(3):
            btr[i] += row[i] * t
            for j in range(3):
                btb[i][j] += row[i] * row[j]
    return _solve_linear(btb, btr)


class C2KinematicSmoothTracker:
    """Anchored C2 quintic path smoothing with curvature/lateral/longitudinal bounds."""

    def __init__(self, dt=0.1, curvature_max=0.23, longitudinal_max=3.0, lateral_max=4.5, total_max=6.0, jerk_max=None):
        self.dt = dt
        self.curvature_max = curvature_max
        self.longitudinal_max = longitudinal_max
        self.lateral_max = lateral_max
        self.total_max = total_max
        self.jerk_max = jerk_max

    def reset(self, trajectory, velocity, prev_accel=0.0, prev_yaw_rate=0.0):
        if len(trajectory) < 30:
            raise ValueError("Expected 30 path points")
        xy = [(float(p[0]), float(p[1])) for p in trajectory[:30]]
        if not all(math.isfinite(v) for p in xy for v in p) or not all(math.isfinite(v) for v in velocity):
            raise ValueError("Non-finite tracker input")
        if not (math.isfinite(prev_accel) and math.isfinite(prev_yaw_rate)):
            prev_accel, prev_yaw_rate = 0.0, 0.0
        a0_lon = max(-self.longitudinal_max, min(self.longitudinal_max, float(prev_accel)))
        speed0 = math.hypot(float(velocity[0]), float(velocity[1]))
        a0_lat = max(-self.lateral_max, min(self.lateral_max, speed0 * float(prev_yaw_rate)))

        self.duration = len(trajectory[:30]) * self.dt
        t = self.duration
        c1 = (float(velocity[0]) * t, float(velocity[1]) * t)
        c2 = (0.5 * t * t * a0_lon, 0.5 * t * t * a0_lat)
        basis = []
        rx, ry = [], []
        for i, (px, py) in enumerate(xy, start=1):
            u = i / len(xy)
            u2, u3, u4, u5 = u * u, u ** 3, u ** 4, u ** 5
            basis.append((u3, u4, u5))
            rx.append(px - u * c1[0] - u2 * c2[0])
            ry.append(py - u * c1[1] - u2 * c2[1])
        hx = _least_squares_3(basis, rx)
        hy = _least_squares_3(basis, ry)
        self.coeff = [(0.0, 0.0), c1, c2] + list(zip(hx, hy))
        self.position = (0.0, 0.0)
        self.speed = speed0
        self.heading = 0.0
        self.prev_accel = a0_lon
        self.prev_yaw_rate = float(prev_yaw_rate)
        self.index = 0
        return self

    def step(self):
        self.index += 1
        u = min(1.0, self.index * self.dt / self.duration)
        powers = [u ** k for k in range(6)]
        target = [sum(powers[k] * self.coeff[k][d] for k in range(6)) for d in range(2)]
        tp = [0.0] + [k * (u ** (k - 1)) for k in range(1, 6)]
        tangent = [sum(tp[k] * self.coeff[k][d] for k in range(6)) / self.duration for d in range(2)]
        dx = target[0] - self.position[0] + 0.35 * tangent[0]
        dy = target[1] - self.position[1] + 0.35 * tangent[1]
        desired_heading = math.atan2(dy, dx) if math.hypot(dx, dy) > 1e-6 else self.heading
        error = math.atan2(math.sin(desired_heading - self.heading), math.cos(desired_heading - self.heading))
        raw_accel = (math.hypot(*tangent) - self.speed) / self.dt
        if self.jerk_max is not None:
            max_da = self.jerk_max * self.dt
            raw_accel = max(self.prev_accel - max_da, min(self.prev_accel + max_da, raw_accel))
        accel = max(-self.longitudinal_max, min(self.longitudinal_max, raw_accel))
        speed = max(0.0, self.speed + accel * self.dt)
        realized_accel = (speed - self.speed) / self.dt
        vbound = max(self.speed, speed, 1.0)
        lat_budget = min(self.lateral_max, math.sqrt(max(0.0, self.total_max ** 2 - realized_accel ** 2)))
        yaw_bound = min(self.curvature_max * min(self.speed, speed), lat_budget / vbound)
        yaw_rate = max(-yaw_bound, min(yaw_bound, error / self.dt))
        dpsi = yaw_rate * self.dt
        mid = self.heading + 0.5 * dpsi
        nx = self.position[0] + 0.5 * (self.speed + speed) * self.dt * math.cos(mid)
        ny = self.position[1] + 0.5 * (self.speed + speed) * self.dt * math.sin(mid)
        self.position = (nx, ny)
        self.heading = math.atan2(math.sin(self.heading + dpsi), math.cos(self.heading + dpsi))
        self.speed = speed
        self.prev_accel = realized_accel
        self.prev_yaw_rate = yaw_rate
        return [nx, ny, self.heading, speed, realized_accel, yaw_rate]
