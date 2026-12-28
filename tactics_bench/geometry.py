"""Pure-Python 2D geometry for oriented bounding boxes and polyline corridors."""
import math


def wrap_angle(a):
    return math.atan2(math.sin(a), math.cos(a))


def polyline_metrics(points):
    """Return cumulative arc lengths and total length for a polyline."""
    s = [0.0]
    for a, b in zip(points, points[1:]):
        s.append(s[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
    return s, s[-1]


def project_polyline(px, py, points, s_list=None):
    """Closest projection of point onto polyline: (arc_length_s, euclidean_distance)."""
    if s_list is None:
        s_list, _ = polyline_metrics(points)
    best_d2 = float("inf")
    best_s = 0.0
    for i in range(len(points) - 1):
        ax, ay = points[i]
        bx, by = points[i + 1]
        vx, vy = bx - ax, by - ay
        vv = vx * vx + vy * vy
        if vv <= 1e-18:
            t = 0.0
        else:
            t = ((px - ax) * vx + (py - ay) * vy) / vv
            t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
        qx, qy = ax + t * vx, ay + t * vy
        d2 = (px - qx) ** 2 + (py - qy) ** 2
        if d2 < best_d2:
            best_d2 = d2
            best_s = s_list[i] + math.sqrt(vv) * t
    return best_s, math.sqrt(best_d2)


def interpolate_polyline(points, s, s_list=None):
    """Point and unit tangent on polyline at arc length s (clamped to endpoints)."""
    if s_list is None:
        s_list, _ = polyline_metrics(points)
    if s <= 0.0:
        s = 0.0
    elif s >= s_list[-1]:
        s = s_list[-1]
    for i in range(len(points) - 1):
        if s <= s_list[i + 1] + 1e-12 or i == len(points) - 2:
            ax, ay = points[i]
            bx, by = points[i + 1]
            seg = math.hypot(bx - ax, by - ay)
            t = 0.0 if seg <= 1e-12 else max(0.0, min(1.0, (s - s_list[i]) / seg))
            if seg <= 1e-12:
                for j in range(len(points) - 1):
                    dx, dy = points[j + 1][0] - points[j][0], points[j + 1][1] - points[j][1]
                    d = math.hypot(dx, dy)
                    if d > 1e-12:
                        return (ax, ay), (dx / d, dy / d)
            return (ax + t * (bx - ax), ay + t * (by - ay)), ((bx - ax) / max(seg, 1e-12), (by - ay) / max(seg, 1e-12))
    return tuple(points[-1]), (1.0, 0.0)


def obb_corners(x, y, heading, length, width):
    c, s = math.cos(heading), math.sin(heading)
    fx, fy = c * (0.5 * length), s * (0.5 * length)
    nx, ny = -s * (0.5 * width), c * (0.5 * width)
    # CCW order
    return [
        (x + fx + nx, y + fy + ny),
        (x - fx + nx, y - fy + ny),
        (x - fx - nx, y - fy - ny),
        (x + fx - nx, y + fy - ny),
    ]


def _dot(ax, ay, bx, by):
    return ax * bx + ay * by


def obb_overlap(c1, c2, tol=1e-9):
    """Separating-axis test for two convex quadrilaterals (touching counts as contact)."""
    for poly in (c1, c2):
        for i in range(4):
            ax, ay = poly[i]
            bx, by = poly[(i + 1) % 4]
            nx, ny = -(by - ay), bx - ax
            n = math.hypot(nx, ny)
            if n < 1e-15:
                continue
            nx, ny = nx / n, ny / n
            p1 = [p[0] * nx + p[1] * ny for p in c1]
            p2 = [p[0] * nx + p[1] * ny for p in c2]
            if min(p1) > max(p2) + tol or min(p2) > max(p1) + tol:
                return False
    return True


def point_segment_distance(px, py, ax, ay, bx, by):
    vx, vy = bx - ax, by - ay
    vv = vx * vx + vy * vy
    if vv <= 1e-18:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * vx + (py - ay) * vy) / vv))
    return math.hypot(px - (ax + t * vx), py - (ay + t * vy))


def _point_in_poly(px, py, poly):
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if point_segment_distance(px, py, x1, y1, x2, y2) < 1e-9:
            return True
        if (y1 > py) != (y2 > py):
            xin = (x2 - x1) * (py - y1) / (y2 - y1) + x1
            if px < xin:
                inside = not inside
    return inside


def _ccw(ax, ay, bx, by, cx, cy):
    return (cx - ax) * (by - ay) - (cy - ay) * (bx - ax)


def segment_distance(a1, a2, b1, b2):
    d1 = _ccw(a1[0], a1[1], a2[0], a2[1], b1[0], b1[1])
    d2 = _ccw(a1[0], a1[1], a2[0], a2[1], b2[0], b2[1])
    d3 = _ccw(b1[0], b1[1], b2[0], b2[1], a1[0], a1[1])
    d4 = _ccw(b1[0], b1[1], b2[0], b2[1], a2[0], a2[1])
    if ((d1 > 0 and d2 < 0) or (d1 < 0 and d2 > 0)) and ((d3 > 0 and d4 < 0) or (d3 < 0 and d4 > 0)):
        return 0.0
    return min(
        point_segment_distance(a1[0], a1[1], b1[0], b1[1], b2[0], b2[1]),
        point_segment_distance(a2[0], a2[1], b1[0], b1[1], b2[0], b2[1]),
        point_segment_distance(b1[0], b1[1], a1[0], a1[1], a2[0], a2[1]),
        point_segment_distance(b2[0], b2[1], a1[0], a1[1], a2[0], a2[1]),
    )


def obb_distance(c1, c2):
    """Minimum Euclidean separation between two OBBs (0.0 on overlap/contact)."""
    if obb_overlap(c1, c2):
        return 0.0
    best = float("inf")
    for i in range(4):
        a1, a2 = c1[i], c1[(i + 1) % 4]
        for j in range(4):
            d = segment_distance(a1, a2, c2[j], c2[(j + 1) % 4])
            if d < best:
                best = d
                if best < 1e-12:
                    return 0.0
    return best


def obb_in_corridor(corners, polyline_points, half_width=3.5, s_list=None):
    """Corridor containment: every footprint corner within half_width of reference line."""
    if s_list is None:
        s_list, _ = polyline_metrics(polyline_points)
    for x, y in corners:
        if project_polyline(x, y, polyline_points, s_list)[1] > half_width + 1e-9:
            return False
    return True


def _point_in_ring(px, py, ring):
    inside = False
    n = len(ring)
    for i in range(n):
        x1, y1 = ring[i]
        x2, y2 = ring[(i + 1) % n]
        if point_segment_distance(px, py, x1, y1, x2, y2) < 1e-9:
            return True
        if (y1 > py) != (y2 > py):
            xin = (x2 - x1) * (py - y1) / (y2 - y1) + x1
            if px < xin:
                inside = not inside
    return inside


def _dist_to_ring(px, py, ring):
    best = float("inf")
    for i in range(len(ring)):
        x1, y1 = ring[i]
        x2, y2 = ring[(i + 1) % len(ring)]
        d = point_segment_distance(px, py, x1, y1, x2, y2)
        if d < best:
            best = d
    return best


def _poly_bbox(ring):
    xs = [p[0] for p in ring]
    ys = [p[1] for p in ring]
    return (min(xs), min(ys), max(xs), max(ys))


def point_in_road_union(px, py, road_union, tol=0.05):
    """Check if (px, py) lies inside (or within tol metres of) a list of {outer, holes} polygons."""
    for poly in road_union:
        bb = poly.get("_bbox")
        if bb is None:
            bb = _poly_bbox(poly["outer"])
            poly["_bbox"] = bb
        if px < bb[0] - tol or px > bb[2] + tol or py < bb[1] - tol or py > bb[3] + tol:
            continue
        if _point_in_ring(px, py, poly["outer"]):
            in_hole = False
            for h in poly.get("holes", ()):
                if _point_in_ring(px, py, h):
                    if _dist_to_ring(px, py, h) > tol + 1e-9:
                        in_hole = True
                        break
            if not in_hole:
                return True
        elif tol > 0.0 and _dist_to_ring(px, py, poly["outer"]) <= tol + 1e-9:
            return True
    return False


def poly_in_road_union(corners, road_union, tol=0.05):
    """True iff every footprint corner is inside (or within tol m of) the road union."""
    for px, py in corners:
        if not point_in_road_union(px, py, road_union, tol=tol):
            return False
    return True
