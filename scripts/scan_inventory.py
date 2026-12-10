"""Inventory STL or ZIP scans and estimate candidate planes."""
import argparse
import json
from pathlib import Path

import numpy as np
import trimesh
from scipy.ndimage import uniform_filter1d

from scan_io import load_members


def candidate_planes(mesh, bandwidth, max_directions=5):
    centers = mesh.triangles_center
    area = mesh.area_faces
    normals = mesh.face_normals
    area_sum = area.sum()
    rng = np.random.default_rng(507)
    picks = rng.choice(len(area), size=min(6500, len(area)), replace=True, p=area / area_sum)
    probe = normals[picks]
    available = np.ones(len(probe), dtype=bool)
    proposals = []
    angle = np.cos(np.radians(6))
    for _ in range(max_directions):
        indices = np.flatnonzero(available)
        if len(indices) < 12:
            break
        axes = probe[indices[np.linspace(0, len(indices) - 1, min(128, len(indices)), dtype=int)]]
        consensus = np.count_nonzero(np.abs(probe[indices] @ axes.T) > angle, axis=0)
        axis = axes[consensus.argmax()]
        if consensus.max() < max(9, 0.02 * len(probe)):
            break
        test = normals @ axis
        close = np.abs(test) > angle
        n = (normals[close] * (area[close] * np.sign(test[close]))[:, None]).sum(axis=0)
        n /= np.linalg.norm(n)
        n *= np.sign(n[np.argmax(np.abs(n))])
        available &= np.abs(probe @ n) < angle
        aligned = np.abs(normals @ n) > angle
        projection = centers[aligned] @ n
        if len(projection) == 0:
            continue
        span = np.ptp(projection)
        bin_size = max(bandwidth / 3, span / 2048)
        edges = np.linspace(projection.min() - bin_size / 2, projection.max() + bin_size / 2,
                            max(3, int(np.ceil(span / bin_size)) + 2))
        hist = np.histogram(projection, bins=edges, weights=area[aligned])[0]
        score = uniform_filter1d(hist, size=3, mode="constant")
        offsets = []
        plane_weights = area[aligned]
        for peak in np.argsort(score)[::-1]:
            guess = (edges[peak] + edges[peak + 1]) / 2
            use = np.abs(projection - guess) <= bandwidth
            weight = plane_weights[use].sum()
            if weight < 0.015 * area_sum:
                break
            offset = np.average(projection[use], weights=plane_weights[use])
            if all(abs(offset - x["offset"]) > 2 * bandwidth for x in offsets):
                offsets.append(dict(offset=float(offset), supporting_area_fraction=float(weight / area_sum)))
            if len(offsets) >= 6:
                break
        if offsets:
            proposals.append(dict(normal=n.tolist(), offsets=offsets))
    return proposals


def summarize(mesh, band):
    if not len(mesh.faces) or mesh.area <= 0:
        raise ValueError("Scan has no finite nonzero surface area.")
    incidence = np.bincount(mesh.edges_unique_inverse)
    components = trimesh.graph.connected_components(mesh.face_adjacency, nodes=np.arange(len(mesh.faces)))
    p = mesh.triangles_center
    mean = np.average(p, axis=0, weights=mesh.area_faces)
    centered = p - mean
    covariance = centered.T @ (centered * mesh.area_faces[:, None]) / mesh.area
    _, axes = np.linalg.eigh(covariance)
    frame = axes[:, ::-1].copy()
    if np.linalg.det(frame) < 0:
        frame[:, -1] *= -1
    d = np.degrees(mesh.face_adjacency_angles)
    return dict(vertices=len(mesh.vertices), triangles=len(mesh.faces), area=float(mesh.area),
                bounds=mesh.bounds.tolist(), xyz_size=np.ptp(mesh.bounds, axis=0).tolist(),
                pca_origin=mean.tolist(), pca_axes_columns=frame.tolist(),
                pca_size=np.ptp((mesh.vertices-mean) @ frame, axis=0).tolist(),
                open_edges=int((incidence == 1).sum()), nonmanifold_edges=int((incidence > 2).sum()),
                winding_consistent=bool(mesh.is_winding_consistent), mesh_is_volume=bool(mesh.is_volume),
                face_components_largest_first=sorted(map(len, components), reverse=True)[:20],
                dihedral_angle_deg_p50_p90_p95=np.quantile(d, [.5, .9, .95]).tolist() if len(d) else [],
                plane_candidates=candidate_planes(mesh, band))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("source", type=Path)
    ap.add_argument("--member", help="Exact STL member path in a ZIP.")
    ap.add_argument("--zip-encoding", help="Legacy filename encoding, for example gbk.")
    ap.add_argument("--plane-band", type=float, help="Half-width of the plane offset filter in source units.")
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()
    report = []
    for name, mesh in load_members(args.source, args.member, args.zip_encoding):
        band = args.plane_band if args.plane_band is not None else max(mesh.scale * .002, 1e-9)
        if band <= 0 or not np.isfinite(band):
            ap.error("--plane-band must be positive and finite")
        report.append(dict(name=name, plane_band_source_units=band, **summarize(mesh, band)))
    if not report:
        ap.error("No matching STL was found.")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({"coordinate_units": "source units", "parts": report},
                                      ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()

