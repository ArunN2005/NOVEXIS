"""
liner/suture.py -- bone-suture ("jigsaw") interlocking seams, seal strips and panel outlines in the
(s, y) parameter space of the main patch.

Pure numpy (no bpy / scipy / shapely). All lengths mm, angles rad unless *_deg.

BIOLOGY / ENGINEERING
  Cranial sutures: interlocking bone teeth joined by a thin compliant collagen layer. Here the teeth are
  jigsaw tabs cut in the UHMWPE (+ AR carrier) panels and the compliant layer is the SEAM_GAP PU-sealant
  gap (which also absorbs UHMWPE thermal growth). Geometry after Malik, Mirkhalaf & Barthelat,
  JMPS 102 (2017) 224-238: tabs built only from circular arcs and straight lines, all G1, every corner
  rounded (Li, Ortiz & Boyce: smooth, homogeneous-stress geometries outperform sharp ones).

CENTRELINE of one transverse seam (nominal y = y_s), traversed in +s:
  straight on y = y_s -> for every tab k (centre c_k = SUT_OFFSET + SUT_PITCH*k, |c_k| <= S_MAX -
  SUT_EDGE_MARGIN; head toward +y if k even, -y if k odd), local coords u = s - c_k, v = +-(y - y_s):
     1 root fillet  r = SUT_FILLET_R, centre (-(n+rb), rb), left turn by 90 deg + beta
                    (passes the THROAT u = -n = -SUT_NECK_HALF, the narrowest point of the neck)
     2 neck flank   straight, leaning outward by beta from the pull-out axis (beta = 0: parallel neck)
     3 neck blend   r = rn >= SUT_FILLET_R, left turn from beta to theta0 (absent when beta = theta0)
     4 head         r = SUT_HEAD_R, centre (0, SUT_AMPLITUDE), right turn by pi + 2*theta0
     5..7           mirror images of 3, 2, 1
  -> straight again. The straight seam ends at |u| = n + rb; envelope incl. offsets |u| <= max(n+rb, Rh+g/2).

INTERLOCKING ANGLE theta0 (Malik et al. 2017): the angle by which the circular head arc extends below its
  equator (line through the head centre normal to the pull-out direction y) on each side, i.e. the head
  arc sweeps pi + 2*theta0 = the inclination of the contact flank w.r.t. the pull-out axis where the head
  meets the neck. theta0 = 0 -> no interlock; ~15-30 deg useful; higher -> the neck fractures instead of
  the tab sliding. theta0 is offset-invariant (same for the male and female edges).
  Neck style is chosen automatically to get as close as possible to _THETA0_TARGET_DEG:
     "straight": parallel neck (beta=0) + blend rn in [rb, rn_max]   if the target is reachable that way
     "flared"  : flank leaning by beta, blend rn = rb, beta bisected   if the target lies in between
     "dovetail": flank leaning by theta0 tangent to the head (no blend) -> the smallest theta0 possible
                 for the given head radius/position, throat width and root fillet.

OFFSET EDGES are analytic: lines shifted by +-g/2 along the left normal of the +s traversal; arcs keep
  centre and angles, radius r -/+ g/2. "down" = +g/2 (downstream, +y panel on straight parts),
  "up" = -g/2. Centreline and both offsets are sampled at the SAME curve parameters (segments <= RES_EDGE
  and arc steps <= _dth_max()), so the polyline gap is >= g - _GAP_TOL.

PUBLIC API (see INTERFACES.md)
  seam_centerline(y_s, s_min, s_max) -> (N,2)
  seam_edge(y_s, s_min, s_max, side) -> (N,2)          side "up" | "down"
  panel_outline_main(left, right, front, rear) -> (N,2) closed CCW, no repeated end point
  rect_outline(u0, u1, v0, v1, step) -> (N,2)          CCW
  interlock_metrics() -> dict
  seal_outline(y_s, s_left, s_right) -> (N,2)          CCW gap region between "up" and "down" edges
  seal_outline_longitudinal(s_c, front, rear) -> (N,2) CCW straight gap strip |s - s_c| <= g/2
 extras:
  tab_geometry(), tab_centres(), seam_primitives(...) (exact lines/arcs for CAD/drawings),
  outline_contains(points, outline), outline_distance(points, outline, max_dist),
  polygon_signed_area(P), polygon_is_simple(P), polyline_min_distance(P, Q)
"""
from __future__ import annotations

import math

import numpy as np

try:
    from . import spec
except ImportError:  # executed as a plain script
    import os as _os
    import sys as _sys
    _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
    import liner.spec as spec  # type: ignore

_THETA0_TARGET_DEG = 25.0   # design target for the interlocking angle (mid of the 15-30 deg range)
_GAP_TOL = 0.005            # max polyline gap shortfall (mm) caused by chord sampling of arcs
_TWO_PI = 2.0 * math.pi
_HP = 0.5 * math.pi


def _dth_max():
    """Max arc angle per polyline segment so that the sampled gap is >= SEAM_GAP - _GAP_TOL."""
    g = float(spec.SEAM_GAP)
    return min(0.15, 2.0 * math.acos(max(1.0 - _GAP_TOL / g, 0.0)))


# ============================================================================ tab geometry
def _flank_solve(n, rb, Rh, A, beta, rn):
    """theta0 and flank length for root fillet rb, flank lean beta, blend radius rn. None if no tangent."""
    dx, dy = n + rb, A - rb                     # head centre - root fillet centre
    c = (dx * math.cos(beta) + dy * math.sin(beta) - rb + rn) / (Rh + rn)
    if c > 1.0 + 1e-12:
        return None
    th = beta + math.acos(min(c, 1.0))
    Lf = -dx * math.sin(beta) + dy * math.cos(beta) - (Rh + rn) * math.sin(th - beta)
    return th, Lf


def tab_geometry():
    """Derived tab dimensions (local frame, head toward +v). Raises ValueError if infeasible."""
    n = float(spec.SUT_NECK_HALF)
    rb = float(spec.SUT_FILLET_R)
    Rh = float(spec.SUT_HEAD_R)
    A = float(spec.SUT_AMPLITUDE)
    g = float(spec.SEAM_GAP)
    h = 0.5 * g
    pitch = float(spec.SUT_PITCH)
    tt = math.radians(_THETA0_TARGET_DEG)
    if not Rh > n:
        raise ValueError("SUT_HEAD_R must exceed SUT_NECK_HALF (no undercut -> no interlock)")
    if not rb - h > 0:
        raise ValueError("SUT_FILLET_R must exceed SEAM_GAP/2 (offset radius would vanish)")
    if not Rh - h > 0:
        raise ValueError("SUT_HEAD_R must exceed SEAM_GAP/2")

    # (a) parallel neck: largest blend that fits: (Rh+r)^2 - (n+r)^2 = (A-rb)^2
    rn_max = ((A - rb) ** 2 - Rh ** 2 + n ** 2) / (2.0 * (Rh - n))
    th_straight = math.acos((n + rn_max) / (Rh + rn_max)) if rn_max >= rb else None
    # (b) dovetail: (n+rb) cos t + (A-rb) sin t = rb + Rh, smaller root
    R0 = math.hypot(n + rb, A - rb)
    th_dove = None
    if R0 >= rb + Rh:
        th_dove = math.atan2(A - rb, n + rb) - math.acos((rb + Rh) / R0)
        if -(n + rb) * math.sin(th_dove) + (A - rb) * math.cos(th_dove) < -1e-9 or th_dove <= 0:
            th_dove = None
    if th_straight is None and th_dove is None:
        raise ValueError("suture: no G1 line/arc tab fits SUT_AMPLITUDE=%g, SUT_HEAD_R=%g, SUT_NECK_HALF=%g, "
                         "SUT_FILLET_R=%g (increase the amplitude)" % (A, Rh, n, rb))

    if th_straight is not None and th_straight <= tt:
        style, beta = "straight", 0.0
        ct = math.cos(tt)
        rn = min(max((Rh * ct - n) / (1.0 - ct), rb), rn_max)
    elif th_dove is not None and (th_dove >= tt or th_straight is None):
        style, beta, rn = "dovetail", th_dove, rb
    else:  # target between dovetail and straight-neck limits: bisect the flank lean with rn = rb
        style, rn = "flared", rb
        lo, hi = 0.0, th_dove
        for _ in range(80):
            mid = 0.5 * (lo + hi)
            r = _flank_solve(n, rb, Rh, A, mid, rn)
            if r is None or r[0] < tt:
                hi = mid
            else:
                lo = mid
        beta = lo
        r = _flank_solve(n, rb, Rh, A, beta, rn)
        if r is None or r[1] < -1e-9:
            style, beta, rn = "dovetail", th_dove, rb
    sol = _flank_solve(n, rb, Rh, A, beta, rn)
    if style == "dovetail" or sol is None:
        theta0, Lf = th_dove, -(n + rb) * math.sin(th_dove) + (A - rb) * math.cos(th_dove)
        beta = theta0
    else:
        theta0, Lf = sol
    Lf = max(Lf, 0.0)

    half_foot = n + rb                       # where the straight seam line stops
    envelope = max(half_foot, Rh + h)        # |u| extent incl. offsets
    if envelope > 49.0 + 1e-9:
        raise ValueError("suture tab envelope +-%.2f exceeds +-49 mm" % envelope)
    if pitch / 2 - envelope < 10.0:
        raise ValueError("suture: less than 10 mm straight seam on each side of the clip lines")
    return {
        "style": style, "neck_half": n, "base_fillet_r": rb, "head_r": Rh, "amplitude": A, "gap": g,
        "neck_blend_r": rn, "neck_blend_r_max": rn_max, "flank_lean": beta,
        "flank_lean_deg": math.degrees(beta), "flank_len": Lf,
        "theta0": theta0, "theta0_deg": math.degrees(theta0),
        "theta0_straight_neck_deg": None if th_straight is None else math.degrees(th_straight),
        "theta0_dovetail_deg": None if th_dove is None else math.degrees(th_dove),
        "half_footprint": half_foot, "envelope_half": envelope,
        "tab_height": A + Rh, "tab_reach_with_gap": A + Rh + h,
        "undercut_per_side": Rh - n, "engagement_per_side": (Rh - h) - (n + h),
        "male_head_width": 2 * (Rh - h), "female_throat_width": 2 * (n + h), "male_throat_width": 2 * (n - h),
        "head_sweep_deg": 180.0 + 2.0 * math.degrees(theta0),
    }


def tab_centres():
    """(centres (K,), directions (K,) +1 head toward +y / -1 toward -y) for a full transverse seam."""
    smax = float(spec.S_MAX) - float(spec.SUT_EDGE_MARGIN)
    p, o = float(spec.SUT_PITCH), float(spec.SUT_OFFSET)
    k = np.arange(math.floor((-smax - o) / p) - 1, math.ceil((smax - o) / p) + 2)
    c = o + p * k
    keep = np.abs(c) <= smax + 1e-9
    k, c = k[keep], c[keep]
    d = np.where(k % 2 == 0, 1.0, -1.0)
    return c.astype(float), d


# ============================================================================ primitives
# line: ("L", x0, y0, x1, y1)
# arc : ("A", cx, cy, r, a0, sweep, r_centreline)   sweep > 0 = CCW (left turn)

def _tab_local(tg):
    """Primitives of one tab, local frame (u, v), head toward +v, traversed in +u."""
    n, rb, rn, Rh, A = tg["neck_half"], tg["base_fillet_r"], tg["neck_blend_r"], tg["head_r"], tg["amplitude"]
    th, beta, Lf = tg["theta0"], tg["flank_lean"], tg["flank_len"]
    cb, sb = math.cos(beta), math.sin(beta)
    Fx, Fy = -(n + rb), rb
    left = [("A", Fx, Fy, rb, -_HP, _HP + beta)]
    q0 = (Fx + rb * cb, Fy + rb * sb)
    q1 = (q0[0] - Lf * sb, q0[1] + Lf * cb)
    if Lf > 1e-9:
        left.append(("L", q0[0], q0[1], q1[0], q1[1]))
    if th - beta > 1e-12:
        Bx, By = -(Rh + rn) * math.cos(th), A - (Rh + rn) * math.sin(th)
        left.append(("A", Bx, By, rn, beta, th - beta))
    head = ("A", 0.0, A, Rh, math.pi + th, -(math.pi + 2.0 * th))
    right = []
    for p in reversed(left):  # mirror u -> -u and reverse traversal
        if p[0] == "L":
            right.append(("L", -p[3], p[4], -p[1], p[2]))
        else:
            _, cx, cy, r, a0, sw = p
            right.append(("A", -cx, cy, r, math.pi - (a0 + sw), sw))
    return left + [head] + right


def _tab_prims(c, y_s, sgn, loc):
    out = []
    for p in loc:
        if p[0] == "L":
            out.append(("L", c + p[1], y_s + sgn * p[2], c + p[3], y_s + sgn * p[4]))
        else:
            _, cx, cy, r, a0, sw = p
            if sgn > 0:
                out.append(("A", c + cx, y_s + cy, r, a0, sw, r))
            else:  # mirror v -> -v: angles and sweeps negate
                out.append(("A", c + cx, y_s - cy, r, -a0, -sw, r))
    return out


def _centre_prims(y_s, s_lo, s_hi):
    tg = tab_geometry()
    loc = _tab_local(tg)
    cs, ds = tab_centres()
    hf = tg["half_footprint"]
    prims = []
    s_cur = s_lo
    for c, d in zip(cs, ds):
        a = c - hf
        if a > s_cur + 1e-9:
            prims.append(("L", s_cur, y_s, a, y_s))
        prims.extend(_tab_prims(c, y_s, d, loc))
        s_cur = c + hf
    if s_hi > s_cur + 1e-9:
        prims.append(("L", s_cur, y_s, s_hi, y_s))
    return prims


def _offset(p, d):
    """Offset a primitive by d along the LEFT normal of its traversal direction."""
    if p[0] == "L":
        _, x0, y0, x1, y1 = p
        L = math.hypot(x1 - x0, y1 - y0)
        nx, ny = -(y1 - y0) / L, (x1 - x0) / L
        return ("L", x0 + d * nx, y0 + d * ny, x1 + d * nx, y1 + d * ny)
    _, cx, cy, r, a0, sw, rc = p
    return ("A", cx, cy, r - d * math.copysign(1.0, sw), a0, sw, rc)


def _eval(p, t):
    t = np.asarray(t, float)
    if p[0] == "L":
        _, x0, y0, x1, y1 = p
        return np.stack([x0 + t * (x1 - x0), y0 + t * (y1 - y0)], -1)
    _, cx, cy, r, a0, sw, _rc = p
    a = a0 + t * sw
    return np.stack([cx + r * np.cos(a), cy + r * np.sin(a)], -1)


def _length(p, t0=0.0, t1=1.0):
    if p[0] == "L":
        return math.hypot(p[3] - p[1], p[4] - p[2]) * abs(t1 - t0)
    return abs(p[5]) * p[3] * abs(t1 - t0)


def _nseg(p, t0, t1):
    """Segment count shared by the centreline and both offsets of the same primitive."""
    res = float(spec.RES_EDGE)
    if p[0] == "L":
        return max(1, math.ceil(_length(p, t0, t1) / res + 1e-7))
    span = abs(p[5]) * abs(t1 - t0)
    rmax = p[6] + 0.5 * float(spec.SEAM_GAP)
    return max(1, math.ceil(span * rmax / res + 1e-7), math.ceil(span / _dth_max() - 1e-9))


def _roots(p, s):
    """Sorted t in [0,1] with x(t) = s."""
    if p[0] == "L":
        _, x0, _y0, x1, _y1 = p
        dx = x1 - x0
        if abs(dx) < 1e-12:
            return [0.0] if abs(x0 - s) < 1e-9 else []
        t = (s - x0) / dx
        return [min(max(t, 0.0), 1.0)] if -1e-12 <= t <= 1 + 1e-12 else []
    _, cx, _cy, r, a0, sw, _rc = p
    q = (s - cx) / r
    if abs(q) > 1 + 1e-12:
        return []
    b = math.acos(min(max(q, -1.0), 1.0))
    lo, hi = min(a0, a0 + sw), max(a0, a0 + sw)
    out = []
    for phi0 in (b, -b):
        for m in range(math.floor((lo - phi0) / _TWO_PI) - 1, math.ceil((hi - phi0) / _TWO_PI) + 2):
            t = (phi0 + _TWO_PI * m - a0) / sw
            if -1e-12 <= t <= 1 + 1e-12:
                out.append(min(max(t, 0.0), 1.0))
    return sorted(set(out))


def _clip(prims, s_min, s_max):
    """Pieces (prim, t0, t1) from the FIRST crossing of s=s_min to the LAST crossing of s=s_max."""
    i0 = t0 = None
    for i, p in enumerate(prims):
        r = _roots(p, s_min)
        if r:
            i0, t0 = i, r[0]
            break
    i1 = t1 = None
    for i in range(len(prims) - 1, -1, -1):
        r = _roots(prims[i], s_max)
        if r:
            i1, t1 = i, r[-1]
            break
    if i0 is None or i1 is None or (i1, t1) <= (i0, t0):
        raise ValueError("suture: empty clip range s in [%g, %g]" % (s_min, s_max))
    pieces = []
    for i in range(i0, i1 + 1):
        a = t0 if i == i0 else 0.0
        b = t1 if i == i1 else 1.0
        if _length(prims[i], a, b) > 1e-9:
            pieces.append((prims[i], a, b))
    return pieces


def _sample(pieces):
    out = []
    for k, (p, a, b) in enumerate(pieces):
        q = _eval(p, np.linspace(a, b, _nseg(p, a, b) + 1))
        out.append(q if k == 0 else q[1:])
    P = np.concatenate(out, 0)
    keep = np.ones(len(P), bool)
    keep[1:] = np.hypot(*(P[1:] - P[:-1]).T) > 1e-9
    return P[keep]


def _side_offset(side):
    sd = str(side).lower()
    if sd in ("down", "downstream", "d", "+"):
        return 0.5 * float(spec.SEAM_GAP)
    if sd in ("up", "upstream", "u", "-"):
        return -0.5 * float(spec.SEAM_GAP)
    if sd in ("centre", "center", "c", "0"):
        return 0.0
    raise ValueError("side must be 'up' or 'down', got %r" % (side,))


def _edge_pieces(y_s, s_min, s_max, d):
    s_min, s_max = float(s_min), float(s_max)
    if not s_max > s_min:
        raise ValueError("suture: need s_max > s_min")
    lo = min(s_min, -float(spec.S_MAX)) - 10.0
    hi = max(s_max, float(spec.S_MAX)) + 10.0
    prims = _centre_prims(float(y_s), lo, hi)
    if d != 0.0:
        prims = [_offset(p, d) for p in prims]
    return _clip(prims, s_min, s_max)


# ============================================================================ public curves
def seam_centerline(y_s, s_min, s_max):
    """Suture centreline (N,2) of (s, y), traversed in +s (s decreases locally under the head undercut)."""
    return _sample(_edge_pieces(y_s, s_min, s_max, 0.0))


def seam_edge(y_s, s_min, s_max, side):
    """Panel edge = centreline offset by SEAM_GAP/2. side "down": edge of the downstream (+y) panel
    (its FRONT edge); "up": edge of the upstream panel (its REAR edge). Clipped at s_min / s_max on the
    offset curve itself (first / last crossing). (N,2), ordered along +s."""
    return _sample(_edge_pieces(y_s, s_min, s_max, _side_offset(side)))


def seam_primitives(y_s, s_min, s_max, side=None):
    """Exact clipped geometry for drawings/CAD: list of dicts
    {"type":"line","p0":(s,y),"p1":(s,y)} | {"type":"arc","centre":(s,y),"radius":r,"a0":rad,"sweep":rad}
    (sweep > 0 = CCW). side None = centreline, else "up"/"down"."""
    d = 0.0 if side is None else _side_offset(side)
    out = []
    for p, a, b in _edge_pieces(y_s, s_min, s_max, d):
        if p[0] == "L":
            q = _eval(p, [a, b])
            out.append({"type": "line", "p0": tuple(map(float, q[0])), "p1": tuple(map(float, q[1]))})
        else:
            out.append({"type": "arc", "centre": (p[1], p[2]), "radius": p[3],
                        "a0": p[4] + a * p[5], "sweep": (b - a) * p[5]})
    return out


def _line_interior(p0, p1, step):
    """Points strictly between p0 and p1, segments <= step."""
    p0, p1 = np.asarray(p0, float), np.asarray(p1, float)
    L = float(np.hypot(*(p1 - p0)))
    n = max(1, math.ceil(L / step + 1e-7))
    t = np.arange(1, n)[:, None] / n
    return p0 + t * (p1 - p0)


def _line_full(p0, p1, step):
    p0, p1 = np.asarray(p0, float), np.asarray(p1, float)
    return np.vstack([p0[None], _line_interior(p0, p1, step), p1[None]])


def _dedupe_closed(P):
    keep = np.ones(len(P), bool)
    keep[1:] = np.hypot(*(P[1:] - P[:-1]).T) > 1e-9
    P = P[keep]
    while len(P) > 1 and np.hypot(*(P[0] - P[-1])) <= 1e-9:
        P = P[:-1]
    return P


def rect_outline(u0, u1, v0, v1, step):
    """CCW rectangle (N,2), corners included once, every segment <= step. No repeated end point."""
    u0, u1 = sorted((float(u0), float(u1)))
    v0, v1 = sorted((float(v0), float(v1)))
    step = float(step)
    if not (u1 > u0 and v1 > v0 and step > 0):
        raise ValueError("rect_outline: degenerate rectangle or step")
    c = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
    parts = []
    for i in range(4):
        parts.append(np.asarray(c[i], float)[None])
        parts.append(_line_interior(c[i], c[(i + 1) % 4], step))
    return np.vstack(parts)


def _parse_side(v):
    if np.ndim(v) == 0:
        return float(v), False
    v = tuple(v)
    return float(v[0]), (bool(v[1]) if len(v) > 1 else False)


def _parse_end(v):
    kind = str(v[0]).lower()
    if kind == "line":
        return "line", float(v[1]), (bool(v[2]) if len(v) > 2 else False)
    if kind == "suture":
        return "suture", float(v[1]), False
    raise ValueError("front/rear must be ('line', y, inset) or ('suture', y_s), got %r" % (v,))


def _is_horizontal_line(p):
    return p[0] == "L" and abs(p[2] - p[4]) < 1e-9


def _outline(sL, sR, front, rear, d_front, d_rear, label="panel"):
    """Closed CCW outline between side lines sL < sR. front/rear: ("line", y, inset) | ("suture", y_s);
    a suture end uses the seam curve offset by d_front / d_rear (left normal of the +s traversal)."""
    h = 0.5 * float(spec.SEAM_GAP)
    res = float(spec.RES_EDGE)
    if not sR > sL:
        raise ValueError("%s outline: right side must be > left side (%g, %g)" % (label, sL, sR))

    def edge(end, is_front):
        kind, val, inset = _parse_end(end)
        if kind == "line":
            y = val + ((h if is_front else -h) if inset else 0.0)
            return _line_full((sL, y), (sR, y), res)
        pieces = _edge_pieces(val, sL, sR, d_front if is_front else d_rear)
        if not (_is_horizontal_line(pieces[0][0]) and _is_horizontal_line(pieces[-1][0])):
            raise ValueError(
                "%s outline: side line s=%g or s=%g cuts a suture tab of the seam at y=%g; side lines must "
                "cross on a straight portion (e.g. multiples of SUT_PITCH +- (SUT_PITCH/2 - envelope))"
                % (label, sL, sR, val))
        P = _sample(pieces)
        P[0, 0], P[-1, 0] = sL, sR
        return P

    F = edge(front, True)      # left -> right along the small-y edge
    Rr = edge(rear, False)     # left -> right along the large-y edge
    if not (Rr[-1, 1] > F[-1, 1] + 1e-9 and Rr[0, 1] > F[0, 1] + 1e-9):
        raise ValueError("%s outline: rear edge must lie above the front edge" % label)
    P = np.vstack([F,
                   _line_interior(F[-1], Rr[-1], res),     # right side, upward
                   Rr[::-1],                               # rear edge, right -> left
                   _line_interior(Rr[0], F[0], res)])      # left side, downward
    return _dedupe_closed(P)


def panel_outline_main(left, right, front, rear):
    """Closed CCW outline (N,2) of a main-patch panel in (s, y); no repeated closing point.
    left/right: (s_value, inset) -- inset moves that side SEAM_GAP/2 toward the panel interior.
    front (small y) / rear (large y): ("line", y, inset) | ("suture", y_s).
    Front suture -> seam_edge(..., "down"); rear suture -> seam_edge(..., "up")."""
    h = 0.5 * float(spec.SEAM_GAP)
    sl, il = _parse_side(left)
    sr, ir = _parse_side(right)
    sL = sl + h if il else sl
    sR = sr - h if ir else sr
    return _outline(sL, sR, front, rear, +h, -h, "panel")


def seal_outline(y_s, s_left, s_right):
    """Closed CCW (s, y) polygon of the sealant gap of the transverse suture seam at y_s, i.e. the region
    between seam_edge(..., "up") (bottom) and seam_edge(..., "down") (top), clipped at the side lines
    s_left / s_right (which must cross the seam on a straight portion). Width = SEAM_GAP everywhere."""
    h = 0.5 * float(spec.SEAM_GAP)
    return _outline(float(s_left), float(s_right), ("suture", y_s), ("suture", y_s), -h, +h, "seal")


def seal_outline_longitudinal(s_c, front, rear, overlap=False):
    """Closed CCW (s, y) polygon of the straight longitudinal sealant gap |s - s_c| <= SEAM_GAP/2.
    front/rear like panel_outline_main: ("line", y, inset) | ("suture", y_s). A suture end stops exactly
    on the transverse seal strip's edge (front: "down" edge, rear: "up" edge) so the strips meet without
    overlap; overlap=True runs it to the seam centreline instead."""
    h = 0.5 * float(spec.SEAM_GAP)
    s_c = float(s_c)
    df, dr = (0.0, 0.0) if overlap else (+h, -h)
    return _outline(s_c - h, s_c + h, front, rear, df, dr, "longitudinal seal")


# ============================================================================ polygon utilities
def polygon_signed_area(P):
    P = np.asarray(P, float)
    x, y = P[:, 0], P[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def _seg_arrays(P, closed):
    P = np.asarray(P, float)
    if closed:
        return P, np.roll(P, -1, 0)
    return P[:-1], P[1:]


def _orient(a, b, c):
    return (b[..., 0] - a[..., 0]) * (c[..., 1] - a[..., 1]) - (b[..., 1] - a[..., 1]) * (c[..., 0] - a[..., 0])


def _pt_seg_dist(p, a, b):
    ab = b - a
    L2 = np.maximum(np.sum(ab * ab, -1), 1e-300)
    t = np.clip(np.sum((p - a) * ab, -1) / L2, 0.0, 1.0)
    q = a + t[..., None] * ab
    return np.sqrt(np.sum((p - q) ** 2, -1))


def _candidate_pairs(A1, B1, A2, B2, pad, chunk=1024):
    lo1 = np.minimum(A1, B1) - pad
    hi1 = np.maximum(A1, B1) + pad
    lo2 = np.minimum(A2, B2)
    hi2 = np.maximum(A2, B2)
    for c0 in range(0, len(A1), chunk):
        l, h = lo1[c0:c0 + chunk], hi1[c0:c0 + chunk]
        m = ((l[:, None, 0] <= hi2[None, :, 0]) & (h[:, None, 0] >= lo2[None, :, 0]) &
             (l[:, None, 1] <= hi2[None, :, 1]) & (h[:, None, 1] >= lo2[None, :, 1]))
        i, j = np.nonzero(m)
        yield i + c0, j


def _segseg(a1, b1, a2, b2):
    """(cross: bool array, dist: float array) for segment pairs."""
    d1 = _orient(a2, b2, a1)
    d2 = _orient(a2, b2, b1)
    d3 = _orient(a1, b1, a2)
    d4 = _orient(a1, b1, b2)
    cross = (d1 * d2 < 0) & (d3 * d4 < 0)
    dist = np.minimum(np.minimum(_pt_seg_dist(a1, a2, b2), _pt_seg_dist(b1, a2, b2)),
                      np.minimum(_pt_seg_dist(a2, a1, b1), _pt_seg_dist(b2, a1, b1)))
    return cross, np.where(cross, 0.0, dist)


def polyline_min_distance(P, Q, pad=10.0, closed=False):
    """Minimum distance between two polylines (0 if they cross). Only segment pairs whose bounding boxes
    are within `pad` are examined; returns inf if none are."""
    A1, B1 = _seg_arrays(P, closed)
    A2, B2 = _seg_arrays(Q, closed)
    best = math.inf
    for i, j in _candidate_pairs(A1, B1, A2, B2, pad):
        if len(i):
            _c, d = _segseg(A1[i], B1[i], A2[j], B2[j])
            best = min(best, float(d.min()))
    return best


def polygon_is_simple(P, tol=1e-9):
    """(simple, info) for a closed polygon given without repeated end point (O(N * candidates))."""
    P = np.asarray(P, float)
    N = len(P)
    A, B = _seg_arrays(P, True)
    seglen = np.hypot(*(B - A).T)
    info = {"n_vertices": N, "min_seg": float(seglen.min()), "max_seg": float(seglen.max()),
            "n_crossings": 0, "n_touching": 0, "first_bad_pair": None}
    for i, j in _candidate_pairs(A, B, A, B, tol):
        sel = (j > i + 1) & ~((i == 0) & (j == N - 1))
        i, j = i[sel], j[sel]
        if not len(i):
            continue
        c, d = _segseg(A[i], B[i], A[j], B[j])
        bad = c | (d < tol)
        info["n_crossings"] += int(c.sum())
        info["n_touching"] += int((~c & (d < tol)).sum())
        if bad.any() and info["first_bad_pair"] is None:
            k = int(np.argmax(bad))
            info["first_bad_pair"] = (int(i[k]), int(j[k]))
    info["n_zero_segments"] = int(np.sum(seglen <= tol))
    ok = info["n_crossings"] == 0 and info["n_touching"] == 0 and info["n_zero_segments"] == 0
    return ok, info


def outline_contains(points, outline):
    """Even-odd point-in-polygon of (..., 2) points vs a closed (N,2) outline -> bool (...).
    y-sorted sweep: each edge only touches the points inside its own y-span."""
    pts = np.asarray(points, float).reshape(-1, 2)
    A, B = _seg_arrays(outline, True)
    order = np.argsort(pts[:, 1], kind="stable")
    ys = pts[order, 1]
    xs = pts[order, 0]
    inside = np.zeros(len(pts), bool)
    ylo = np.minimum(A[:, 1], B[:, 1])
    yhi = np.maximum(A[:, 1], B[:, 1])
    i0 = np.searchsorted(ys, ylo, "left")
    i1 = np.searchsorted(ys, yhi, "left")       # half-open [ylo, yhi)
    for e in np.nonzero(i1 > i0)[0]:
        a, b = i0[e], i1[e]
        (xa, ya), (xb, yb) = A[e], B[e]
        if ya == yb:
            continue
        xc = xa + (ys[a:b] - ya) * (xb - xa) / (yb - ya)
        inside[a:b] ^= xs[a:b] < xc
    out = np.empty_like(inside)
    out[order] = inside
    return out.reshape(np.shape(points)[:-1])


def outline_distance(points, outline, max_dist=10.0):
    """Unsigned distance of (..., 2) points to a closed outline; exact where < max_dist, else max_dist."""
    pts = np.asarray(points, float).reshape(-1, 2)
    A, B = _seg_arrays(outline, True)
    order = np.argsort(pts[:, 1], kind="stable")
    sp = pts[order]
    ys = sp[:, 1]
    dist = np.full(len(pts), float(max_dist))
    i0 = np.searchsorted(ys, np.minimum(A[:, 1], B[:, 1]) - max_dist, "left")
    i1 = np.searchsorted(ys, np.maximum(A[:, 1], B[:, 1]) + max_dist, "right")
    xlo = np.minimum(A[:, 0], B[:, 0]) - max_dist
    xhi = np.maximum(A[:, 0], B[:, 0]) + max_dist
    for e in np.nonzero(i1 > i0)[0]:
        a, b = i0[e], i1[e]
        q = sp[a:b, 0]
        m = (q >= xlo[e]) & (q <= xhi[e])
        if not m.any():
            continue
        idx = np.nonzero(m)[0] + a
        dist[idx] = np.minimum(dist[idx], _pt_seg_dist(sp[idx], A[e][None], B[e][None]))
    out = np.empty_like(dist)
    out[order] = dist
    return out.reshape(np.shape(points)[:-1])


# ============================================================================ metrics
def _polyline_min_radius(P):
    """Smallest circumradius of consecutive vertex triples (straight runs -> inf)."""
    a, b, c = P[:-2], P[1:-1], P[2:]
    ab = np.hypot(*(b - a).T)
    bc = np.hypot(*(c - b).T)
    ca = np.hypot(*(a - c).T)
    cr = np.abs(_orient(a, b, c))
    with np.errstate(divide="ignore", invalid="ignore"):
        R = np.where(cr > 1e-9, ab * bc * ca / (2 * cr), np.inf)
    return float(R.min())


def amplitude_for_theta0(theta0_deg, style="dovetail"):
    """SUT_AMPLITUDE needed for a given theta0 with the current head/neck/fillet numbers (advisory)."""
    n, rb, Rh = float(spec.SUT_NECK_HALF), float(spec.SUT_FILLET_R), float(spec.SUT_HEAD_R)
    t = math.radians(theta0_deg)
    if style == "dovetail":
        return rb + ((rb + Rh) - (n + rb) * math.cos(t)) / math.sin(t)
    rn = (Rh * math.cos(t) - n) / (1.0 - math.cos(t))      # straight neck, zero-length flat
    return rb + (Rh + rn) * math.sin(t)


def interlock_metrics():
    """Seam interlock figures (full transverse seam s in [-S_MAX, S_MAX])."""
    tg = tab_geometry()
    cs, _ds = tab_centres()
    g = float(spec.SEAM_GAP)
    h = 0.5 * g
    smax = float(spec.S_MAX)
    y_s = float(spec.Y_SEAMS[0])

    def prim_min_r(d):
        return float(min(p[3] for p, _a, _b in _edge_pieces(y_s, -smax, smax, d) if p[0] == "A"))

    pc = _edge_pieces(y_s, -smax, smax, 0.0)
    length_c = sum(_length(p, a, b) for p, a, b in pc)
    up = seam_edge(y_s, -smax, smax, "up")
    dn = seam_edge(y_s, -smax, smax, "down")
    cl = seam_centerline(y_s, -smax, smax)
    gap_meas = polyline_min_distance(up, dn, pad=g + 2.0)
    seg = lambda P: np.hypot(*(P[1:] - P[:-1]).T)
    return {
        "theta0_deg": tg["theta0_deg"],
        "theta0_definition": ("Malik et al. 2017: angle by which the circular head arc extends below its "
                              "equator (line through the head centre normal to the pull-out direction y) on "
                              "each side (head arc = 180 + 2*theta0 deg) = inclination of the contact flank "
                              "vs. the pull-out axis at the head/neck junction; offset-invariant."),
        "theta0_target_deg": _THETA0_TARGET_DEG,
        "neck_style": tg["style"],
        "flank_lean_deg": tg["flank_lean_deg"], "flank_len": tg["flank_len"],
        "theta0_straight_neck_deg": tg["theta0_straight_neck_deg"],
        "theta0_dovetail_deg": tg["theta0_dovetail_deg"],
        "amplitude_for_theta0_30_dovetail": amplitude_for_theta0(30.0),
        "amplitude_for_theta0_25_dovetail": amplitude_for_theta0(25.0),
        "amplitude_for_theta0_30_straight": amplitude_for_theta0(30.0, "straight"),
        "n_tabs_full_seam": int(len(cs)),
        "n_tabs_floor": int((np.abs(cs) <= float(spec.X_FLAT)).sum()),
        "n_tabs_per_side_strip": int((cs > float(spec.X_FLAT)).sum()),
        "n_tabs_per_floor_panel": int(((cs > 0) & (cs < float(spec.X_FLAT))).sum()),
        "tab_centres_range": (float(cs.min()), float(cs.max())),
        "head_r": tg["head_r"], "neck_half": tg["neck_half"], "amplitude": tg["amplitude"],
        "base_fillet_r": tg["base_fillet_r"], "neck_blend_r": tg["neck_blend_r"],
        "head_sweep_deg": tg["head_sweep_deg"], "undercut_per_side": tg["undercut_per_side"],
        "engagement_per_side": tg["engagement_per_side"], "male_head_width": tg["male_head_width"],
        "female_throat_width": tg["female_throat_width"], "male_throat_width": tg["male_throat_width"],
        "tab_height": tg["tab_height"], "tab_reach_with_gap": tg["tab_reach_with_gap"],
        "tab_envelope_half": tg["envelope_half"],
        "straight_clearance_at_clip_lines": float(spec.SUT_PITCH) / 2 - tg["envelope_half"],
        "min_radius_mm": prim_min_r(0.0),                   # centreline (spec: SUT_FILLET_R)
        "min_radius_centerline": prim_min_r(0.0),
        "min_radius_down": prim_min_r(h),
        "min_radius_up": prim_min_r(-h),
        "min_radius_polyline_centerline": _polyline_min_radius(cl),
        "min_radius_polyline_down": _polyline_min_radius(dn),
        "min_radius_polyline_up": _polyline_min_radius(up),
        "gap_nominal": g,
        "gap_analytic": g,                                  # exact offsets: constant normal distance
        "gap_measured_polyline": gap_meas,
        "centerline_length_full_seam": length_c,
        "tortuosity": length_c / (2 * smax),
        "sealant_area_per_seam_mm2": g * length_c,          # exact for analytic offsets (r > g/2)
        "sealant_volume_per_seam_l": g * length_c * float(spec.T_FACE) * 1e-6,
        "max_segment_centerline": float(seg(cl).max()),
        "max_segment_edges": float(max(seg(up).max(), seg(dn).max())),
        "n_points_edge_full_seam": int(len(dn)),
    }


if __name__ == "__main__":
    import json
    print(json.dumps(interlock_metrics(), indent=1, default=float))
