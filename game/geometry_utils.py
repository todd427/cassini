"""Deterministic organic road-curve interpolation for synthetic tactical corridors."""

from __future__ import annotations

import hashlib
import math


def smooth_road_line(
    coords: list[list[float]],
    curve_seed: str = "",
    subdivisions: int = 4,
    wiggle: float = 0.0007,
) -> dict:
    """Return a smooth multi-vertex GeoJSON LineString preserving exact start/end points.

    For 2-point segments, introduces a gentle deterministic S/arc bend (<= wiggle degrees)
    so corridors read like real rural roads without altering polygon intersection semantics.
    For 3+ waypoints, applies Catmull-Rom spline subdivision through all waypoints.
    """
    if len(coords) < 2:
        return {"type": "LineString", "coordinates": coords}

    pts = [list(p) for p in coords]
    if len(pts) == 2:
        x0, y0 = pts[0]
        x1, y1 = pts[1]
        dx, dy = x1 - x0, y1 - y0
        length = math.hypot(dx, dy)
        if length > 1e-6:
            # Deterministic perpendicular offset direction from seed
            h = int(hashlib.sha256(curve_seed.encode("utf-8")).hexdigest()[:8], 16)
            sign = 1.0 if (h % 2 == 0) else -1.0
            nx, ny = -dy / length, dx / length
            amp = min(wiggle, length * 0.08) * sign
            mid1 = [
                round(x0 + dx * 0.33 + nx * amp, 5),
                round(y0 + dy * 0.33 + ny * amp, 5),
            ]
            mid2 = [
                round(x0 + dx * 0.67 - nx * amp * 0.55, 5),
                round(y0 + dy * 0.67 - ny * amp * 0.55, 5),
            ]
            pts = [pts[0], mid1, mid2, pts[1]]

    # Catmull-Rom interpolation through control points
    out: list[list[float]] = []
    n = len(pts)
    for i in range(n - 1):
        p0 = pts[max(0, i - 1)]
        p1 = pts[i]
        p2 = pts[i + 1]
        p3 = pts[min(n - 1, i + 2)]
        steps = subdivisions
        for s in range(steps):
            t = s / steps
            t2 = t * t
            t3 = t2 * t
            lon = 0.5 * (
                (2.0 * p1[0])
                + (-p0[0] + p2[0]) * t
                + (2.0 * p0[0] - 5.0 * p1[0] + 4.0 * p2[0] - p3[0]) * t2
                + (-p0[0] + 3.0 * p1[0] - 3.0 * p2[0] + p3[0]) * t3
            )
            lat = 0.5 * (
                (2.0 * p1[1])
                + (-p0[1] + p2[1]) * t
                + (2.0 * p0[1] - 5.0 * p1[1] + 4.0 * p2[1] - p3[1]) * t2
                + (-p0[1] + 3.0 * p1[1] - 3.0 * p2[1] + p3[1]) * t3
            )
            out.append([round(lon, 5), round(lat, 5)])
    out.append([round(pts[-1][0], 5), round(pts[-1][1], 5)])
    return {"type": "LineString", "coordinates": out}
