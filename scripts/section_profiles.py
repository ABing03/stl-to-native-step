"""Extract scan section contours and fit smooth closed profiles with measured support."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import splev, splprep

from scan_io import load_members


def section_contours(mesh, level, axis=2):
    """Return (closed, points) pairs in the two in-plane coordinates."""
    normal = np.eye(3)[axis]
    section = mesh.section(normal, normal * level)
    if section is None:
        return []
    in_plane = [i for i in range(3) if i != axis]
    return [(bool(entity.closed), section.vertices[entity.points][:, in_plane])
            for entity in section.entities]


def fit_closed_profile(points, tolerance, samples=151, anchor=None):
    """Fit a periodic 2D curve to an observed closed contour.

    An anchor gives adjacent loft stations a shared seam and winding.
    The returned spline uses normalized arc length across the input curve.
    """
    points = np.asarray(points, dtype=float)
    if (points.ndim != 2 or points.shape[1] != 2 or len(points) < 5
            or not np.isfinite(points).all() or np.linalg.norm(points[0] - points[-1]) > 1e-8):
        raise ValueError("A finite, closed 2D contour with four or more segments is required.")
    if tolerance <= 0 or not np.isfinite(tolerance) or samples < 5:
        raise ValueError("Fit tolerance and sample count must be positive; use at least five samples.")
    if anchor is not None:
        anchor = np.asarray(anchor, dtype=float)
        if anchor.shape != (2,) or not np.isfinite(anchor).all():
            raise ValueError("The profile anchor must be a finite 2D point.")
        start = np.argmin(np.linalg.norm(points[:-1] - anchor, axis=1))
        points = np.roll(points[:-1], -start, axis=0)
        signed = np.sum(points[:, 0] * np.roll(points[:, 1], -1)
                        - np.roll(points[:, 0], -1) * points[:, 1])
        if signed < 0:
            points = np.r_[points[:1], points[:0:-1]]
        points = np.r_[points, points[:1]]
    arc = np.r_[0., np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]
    if arc[-1] <= 1e-10:
        raise ValueError("Contour length is zero.")
    u = np.linspace(0., 1., samples)
    xy = np.column_stack([np.interp(u, arc / arc[-1], points[:, j]) for j in range(2)])
    (knots, poles, degree), _ = splprep(xy.T, u=u, s=len(u) * tolerance**2, per=True)
    fitted = np.column_stack(splev(u, (knots, poles, degree)))
    error = np.linalg.norm(fitted - xy, axis=1)
    return dict(knots=knots.tolist(), poles=np.array(poles).T.tolist(), degree=degree,
                length=float(arc[-1]), fit_rms=float(np.sqrt(np.mean(error**2))),
                fit_p95=float(np.quantile(error, .95)), station_center=xy[:-1].mean(axis=0).tolist())


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("source", type=Path)
    ap.add_argument("--member")
    ap.add_argument("--zip-encoding")
    ap.add_argument("--axis", choices="xyz", default="z")
    ap.add_argument("--level", type=float, action="append", required=True)
    ap.add_argument("--fit-tolerance", type=float, help="Optional closed profile fit in source length units.")
    ap.add_argument("--anchor", type=float, nargs=2, help="Shared in-plane seam for fitted loops.")
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()
    if not all(np.isfinite(args.level)):
        ap.error("--level must be finite.")
    if args.fit_tolerance is not None and (args.fit_tolerance <= 0 or not np.isfinite(args.fit_tolerance)):
        ap.error("--fit-tolerance must be finite and positive.")
    if args.anchor and not all(np.isfinite(args.anchor)):
        ap.error("--anchor must be finite.")
    axis = "xyz".index(args.axis)
    output = []
    for name, mesh in load_members(args.source, args.member, args.zip_encoding):
        sections = []
        for level in args.level:
            contours = []
            for closed, points in section_contours(mesh, level, axis):
                record = dict(closed=closed, points=points.tolist())
                if closed and args.fit_tolerance is not None and len(points) >= 5:
                    record["fit"] = fit_closed_profile(points, args.fit_tolerance, anchor=args.anchor)
                contours.append(record)
            sections.append(dict(level=level, contours=contours))
        output.append(dict(name=name, sections=sections))
    if not output:
        ap.error("No matching STL was found.")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    data = dict(axis=args.axis, in_plane_axes=[n for n in "xyz" if n != args.axis],
                coordinates="source coordinates", parts=output)
    args.output.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
