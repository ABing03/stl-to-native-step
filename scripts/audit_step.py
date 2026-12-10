"""Reread exported STEP, audit B-Rep topology, and optionally compare an aligned STL."""
import argparse
from collections import Counter
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re

import cadquery as cq
import numpy as np
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepGProp import BRepGProp
from OCP.BOPAlgo import BOPAlgo_ArgumentAnalyzer
from OCP.GProp import GProp_GProps
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE
from OCP.TopExp import TopExp
from OCP.TopTools import TopTools_IndexedDataMapOfShapeListOfShape


def read_step(path):
    shapes = cq.importers.importStep(str(path)).vals()
    if not shapes:
        raise ValueError("The STEP file did not yield any shapes.")
    return shapes[0] if len(shapes) == 1 else cq.Compound.makeCompound(shapes)


def point(shape):
    return list(shape.Center().toTuple())


def inspect_solid(solid, short, small, run_si):
    faces = solid.Faces()
    edges = solid.Edges()
    mapping = TopTools_IndexedDataMapOfShapeListOfShape()
    TopExp.MapShapesAndAncestors_s(solid.wrapped, TopAbs_EDGE, TopAbs_FACE, mapping)
    incidence = Counter(mapping.FindFromIndex(i).Size() for i in range(1, mapping.Extent() + 1))
    types = Counter(face.geomType() for face in faces)
    triangles = []
    small_faces = []
    short_edges = []
    for i, f in enumerate(faces, 1):
        area = f.Area()
        if area < small:
            small_faces.append(dict(index=i, area=area, center=point(f)))
        if f.geomType() == "PLANE":
            boundary = f.Edges()
            if len(boundary) == 3 and all(e.geomType() == "LINE" for e in boundary):
                triangles.append(dict(index=i, area=area, center=point(f)))
    for i, e in enumerate(edges, 1):
        length = e.Length()
        if length < short:
            short_edges.append(dict(index=i, length=length, center=point(e)))
    failure = None
    if run_si:
        analyzer = BOPAlgo_ArgumentAnalyzer()
        analyzer.SetShape1(solid.wrapped)
        analyzer.SelfInterMode = True
        analyzer.Perform()
        failure = bool(analyzer.HasFaulty())
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(solid.wrapped, props, True)
    return dict(shells=len(solid.Shells()), faces=len(faces), edges=len(edges), vertices=len(solid.Vertices()),
                surface_types={name: types[name] for name in sorted(set(types) | {
                    "PLANE", "CYLINDER", "CONE", "SPHERE", "TORUS", "BSPLINE", "EXTRUSION", "REVOLUTION"
                })},
                volume=float(props.Mass()), valid=bool(BRepCheck_Analyzer(solid.wrapped).IsValid()),
                edge_incidence=dict(incidence), free_edges=incidence.get(1, 0),
                nonmanifold_edges=sum(n for k, n in incidence.items() if k > 2),
                triangular_planar_face_count=len(triangles),
                triangular_planar_total_area=sum(t["area"] for t in triangles),
                triangular_planar_location_examples=triangles[:32],
                small_face_count=len(small_faces), small_face_examples=small_faces[:32],
                short_edge_count=len(short_edges), short_edge_examples=short_edges[:32],
                self_interference_faults=failure)


def audit_step(step, expected, short, small, run_si):
    shape = read_step(step)
    solid_shapes = shape.Solids()
    solids = [inspect_solid(s, short, small, run_si) for s in solid_shapes]
    all_faces = shape.Faces()
    face_keys = {face for solid in solid_shapes for face in solid.Faces()}
    extra_faces = sum(face not in face_keys for face in all_faces)
    edge_keys = {edge for solid in solid_shapes for edge in solid.Edges()}
    vertex_keys = {vertex for solid in solid_shapes for vertex in solid.Vertices()}
    extra_edges = sum(edge not in edge_keys for edge in shape.Edges())
    extra_vertices = sum(vertex not in vertex_keys for vertex in shape.Vertices())
    with step.open("rb") as source:
        records = source.read()
    tokens = re.findall(rb"=\s*(FACETED_BREP|TRIANGULATED_FACE_SET|TESSELLATED_SHELL)\s*\(", records,
                        flags=re.IGNORECASE)
    entities = dict(Counter(t.decode().upper() for t in tokens))
    findings = []
    if len(solids) != expected:
        findings.append(f"Expected {expected} solid(s), found {len(solids)}.")
    if extra_faces or extra_edges or extra_vertices:
        findings.append(f"Geometry outside solids: {extra_faces} face(s), {extra_edges} edge(s), {extra_vertices} vertex/vertices.")
    if entities.get("FACETED_BREP"):
        findings.append("The STEP declares FACETED_BREP.")
    if not BRepCheck_Analyzer(shape.wrapped).IsValid():
        findings.append("The reimported shape is invalid.")
    for i, s in enumerate(solids, 1):
        if (not s["valid"] or s["free_edges"] or s["nonmanifold_edges"] or s["volume"] <= 0
                or s["self_interference_faults"]):
            findings.append(f"Solid {i} failed at least one integrity check.")
        triangles = s["triangular_planar_face_count"]
        if triangles >= 20 and triangles >= .85 * s["faces"]:
            findings.append(f"Solid {i} is dominated by {triangles} triangular planar faces; review for faceting.")
    return shape, dict(path=str(step), expected_solids=expected, solids=solids, all_faces=len(all_faces),
                       faces_outside_solids=extra_faces, edges_outside_solids=extra_edges,
                       vertices_outside_solids=extra_vertices, step_mesh_entity_counts=entities,
                       topology_screen_passed=not findings, findings=findings)


def vtk_mesh(mesh):
    import vtk
    from vtkmodules.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray
    points = vtk.vtkPoints()
    points.SetData(numpy_to_vtk(np.ascontiguousarray(mesh.vertices), deep=True))
    cells = vtk.vtkCellArray()
    cells.SetData(numpy_to_vtkIdTypeArray(np.arange(0, 3 * len(mesh.faces) + 1, 3, dtype=np.int64), deep=True),
                  numpy_to_vtkIdTypeArray(np.ascontiguousarray(mesh.faces, dtype=np.int64).ravel(), deep=True))
    poly = vtk.vtkPolyData()
    poly.SetPoints(points)
    poly.SetPolys(cells)
    return poly


def closest_locator(target):
    import vtk
    locator = vtk.vtkStaticCellLocator()
    locator.SetDataSet(target)
    locator.BuildLocator()
    return locator


def nearest_distance(points, locator):
    import vtk
    id_cell, id_sub, sqdist = vtk.reference(0), vtk.reference(0), vtk.reference(0.0)
    closest, cell = [0.0, 0.0, 0.0], vtk.vtkGenericCell()
    distances = np.empty(len(points))
    for i, p in enumerate(points):
        locator.FindClosestPoint(p, closest, cell, id_cell, id_sub, sqdist)
        distances[i] = float(sqdist)
    return np.sqrt(np.maximum(distances, 0))


def inside(points, surface):
    import vtk
    from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy
    p = vtk.vtkPoints()
    p.SetData(numpy_to_vtk(np.ascontiguousarray(points), deep=True))
    cloud = vtk.vtkPolyData()
    cloud.SetPoints(p)
    selector = vtk.vtkSelectEnclosedPoints()
    selector.SetInputData(cloud)
    selector.SetSurfaceData(surface)
    selector.SetTolerance(1e-8)
    selector.CheckSurfaceOn()
    selector.Update()
    result = selector.GetOutput().GetPointData().GetArray("SelectedPoints")
    return None if result is None else vtk_to_numpy(result).astype(bool)


def sample(mesh, n, rng):
    indices = rng.choice(len(mesh.faces), size=n, p=mesh.area_faces / mesh.area)
    uv = rng.random((n, 2))
    flip = uv.sum(axis=1) > 1
    uv[flip] = 1 - uv[flip]
    return np.einsum("ij,ijk->ik", np.c_[1 - uv.sum(axis=1), uv], mesh.triangles[indices])


def summarize_distance(distances, points, classified=None):
    i_max = int(distances.argmax())
    result = dict(mean_abs=float(distances.mean()), rms=float(np.sqrt(np.mean(distances ** 2))),
                  p95=float(np.quantile(distances, .95)), p99=float(np.quantile(distances, .99)),
                  max_abs=float(distances[i_max]), max_abs_sample_position=points[i_max].tolist())
    if classified is not None:
        signed = np.where(classified, -distances, distances)
        for name, active, select in [("max_positive", signed > 0, np.argmax),
                                     ("max_negative", signed < 0, np.argmin)]:
            idx = np.flatnonzero(active)
            k = int(idx[select(signed[idx])]) if len(idx) else None
            result[name] = float(signed[k]) if k is not None else None
            result[name + "_sample_position"] = points[k].tolist() if k is not None else None
    return result


def clip_to_box(surface, bounds):
    """Restrict sample support to the box without capping the cut surface."""
    import trimesh
    import vtk
    from vtkmodules.util.numpy_support import vtk_to_numpy
    tolerance = 1e-10 * max(1.0, max(abs(b) for b in bounds))
    for axis, normal in enumerate(np.eye(3)):
        levels = [(normal, bounds[axis] - tolerance), (-normal, bounds[axis + 3] + tolerance)]
        for direction, level in levels:
            plane = vtk.vtkPlane()
            plane.SetOrigin(*(normal * level))
            plane.SetNormal(*direction)
            clipper = vtk.vtkClipPolyData()
            clipper.SetInputData(surface)
            clipper.SetClipFunction(plane)
            clipper.Update()
            surface = clipper.GetOutput()
            if not surface.GetNumberOfPolys():
                return trimesh.Trimesh()
    triangles = vtk.vtkTriangleFilter()
    triangles.SetInputData(surface)
    triangles.Update()
    output = triangles.GetOutput()
    faces = vtk_to_numpy(output.GetPolys().GetConnectivityArray()).reshape(-1, 3)
    points = vtk_to_numpy(output.GetPoints().GetData())
    return trimesh.Trimesh(points, faces, process=False)

def measure_direction(support, target, locator, n, rng, sign=False):
    if not len(support.faces) or support.area <= 0:
        return dict(status="no_surface_to_sample", sample_area=0.0)
    points = sample(support, n, rng)
    distances = nearest_distance(points, locator)
    classification = inside(points, target) if sign else None
    return dict(status="sampled", sample_area=float(support.area), samples=n,
                **summarize_distance(distances, points, classification))


def compare(shape, source_mesh, src_name, scale, n, tolerance, regions=(), angular=.18):
    import trimesh
    verts, faces = shape.tessellate(tolerance, angular)
    cad = trimesh.Trimesh([v.toTuple() for v in verts], faces, process=True)
    cad.update_faces(cad.nondegenerate_faces() & cad.unique_faces())
    cad.remove_unreferenced_vertices()
    scan = trimesh.Trimesh(source_mesh.vertices * scale, source_mesh.faces, process=False)
    if not len(cad.faces) or not len(scan.faces) or min(cad.area, scan.area) <= 0:
        raise ValueError("Both surfaces must have positive area for comparison.")
    rng = np.random.default_rng(976)
    cad_data, scan_data = vtk_mesh(cad), vtk_mesh(scan)
    one_solid = len(shape.Solids()) == 1
    sign_cad = bool(cad.is_volume and one_solid)
    sign_scan = bool(scan.is_volume and one_solid)
    # Both global and local samples search the entire opposing surface.
    # Clipping the target would manufacture distances near the region boundary.
    cad_locator, scan_locator = closest_locator(cad_data), closest_locator(scan_data)
    forward = measure_direction(scan, cad_data, cad_locator, n, rng, sign_cad)
    backward = measure_direction(cad, scan_data, scan_locator, n, rng, sign_scan)
    result = dict(source=src_name, coordinate_units="STEP imported coordinates", source_scale=scale,
                  samples_per_direction=n, sampling_seed=976, cad_linear_deflection=tolerance, cad_angular_deflection_rad=angular,
                  sign="Inside the corresponding target material is negative." if sign_cad or sign_scan else None,
                  bounds_scan=scan.bounds.tolist(), bounds_cad_tessellation=cad.bounds.tolist(),
                  size_delta=(np.ptp(cad.bounds, axis=0) - np.ptp(scan.bounds, axis=0)).tolist(),
                  scan_to_cad=forward, cad_to_scan=backward,
                  source_mesh_is_volume=bool(scan.is_volume), cad_mesh_is_volume=bool(cad.is_volume))
    if sign_scan:
        result.update(scan_volume=float(scan.volume), cad_volume=float(shape.Volume()),
                      volume_delta=float(shape.Volume() - scan.volume))
    if regions:
        result["regions"] = []
        for bounds in regions:
            local_scan, local_cad = [clip_to_box(surface, bounds) for surface in (scan_data, cad_data)]
            result["regions"].append(dict(bounds=bounds,
                scan_to_cad=measure_direction(local_scan, cad_data, cad_locator, n, rng, sign_cad),
                cad_to_scan=measure_direction(local_cad, scan_data, scan_locator, n, rng, sign_scan)))
    return result

def cut_probe(shape, specification):
    x, y, z, dx, dy, dz, radius, length = specification
    bit = cq.Solid.makeCylinder(radius, length, cq.Vector(x, y, z), cq.Vector(dx, dy, dz))
    result = shape.cut(bit)
    original_volume = shape.Volume()
    removed = original_volume - result.Volume()
    valid = bool(len(result.Solids()) == 1 and BRepCheck_Analyzer(result.wrapped).IsValid())
    return dict(cylinder=specification, removed_volume=removed, result_is_valid_single_solid=valid,
                passed=bool(valid and removed > max(1e-12, 1e-8 * original_volume)))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("step", type=Path)
    ap.add_argument("--source", type=Path, help="Aligned STL, or ZIP with one named STL member.")
    ap.add_argument("--member", help="Exact STL member path in a ZIP.")
    ap.add_argument("--zip-encoding", help="Legacy ZIP filename encoding, for example gbk.")
    ap.add_argument("--source-scale", type=float, default=1.0, help="Multiply STL coordinates by this factor to match the STEP units.")
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--expected-solids", type=int, default=1)
    ap.add_argument("--samples", type=int, default=50000)
    ap.add_argument("--region", type=float, nargs=6, action="append", default=[],
                    metavar=("XMIN", "YMIN", "ZMIN", "XMAX", "YMAX", "ZMAX"),
                    help="Add a local area-sampled check in this box in STEP coordinates (repeatable).")
    ap.add_argument("--deflection", type=float, help="Linear CAD tessellation tolerance in STEP units.")
    ap.add_argument("--angular-deflection", type=float, default=.18, help="CAD tessellation angle in radians.")
    ap.add_argument("--short-edge", type=float, default=.05)
    ap.add_argument("--small-face", type=float, default=.01)
    ap.add_argument("--self-intersections", action="store_true")
    ap.add_argument("--cut-probe", nargs=8, type=float, metavar=("X", "Y", "Z", "DX", "DY", "DZ", "R", "L"),
                    help="Cut with a cylinder of radius R and length L along (DX,DY,DZ) from (X,Y,Z).")
    args = ap.parse_args()
    if args.expected_solids < 1 or args.samples < 1:
        ap.error("--expected-solids and --samples must be positive.")
    positive = (args.source_scale, args.short_edge, args.small_face, args.angular_deflection)
    if args.deflection is not None:
        positive += (args.deflection,)
    if not all(np.isfinite(x) and x > 0 for x in positive):
        ap.error("Scale, tolerance, and small-feature cutoffs must be positive and finite.")
    if args.source is None and (args.member is not None or args.zip_encoding is not None):
        ap.error("Archive options require --source.")
    if args.region and args.source is None:
        ap.error("--region requires --source.")
    for bounds in args.region:
        if not all(np.isfinite(bounds)) or np.any(np.asarray(bounds[:3]) >= bounds[3:]):
            ap.error("Every region needs finite bounds with minimum < maximum on each axis.")
    shape, audit = audit_step(args.step, args.expected_solids, args.short_edge, args.small_face,
                             args.self_intersections)
    audit["thresholds"] = dict(short_edge=args.short_edge, small_face=args.small_face)
    if args.cut_probe is not None:
        s = args.cut_probe
        if not all(np.isfinite(s)) or min(s[6:]) <= 0 or np.linalg.norm(s[3:6]) < 1e-10:
            ap.error("The cut probe needs a finite origin, nonzero direction, positive radius and positive length.")
        if len(shape.Solids()) != 1:
            ap.error("--cut-probe is only supported for a single solid.")
        audit["cut_probe"] = cut_probe(shape, s)
    if args.source:
        from scan_io import load_members
        with closing(load_members(args.source, args.member, args.zip_encoding)) as sources:
            source = next(sources, None)
            if source is None or next(sources, None) is not None:
                ap.error("Supply exactly one scan, using --member for a multi-STL ZIP.")
        name, mesh = source
        box = shape.BoundingBox()
        scale = max(box.xlen, box.ylen, box.zlen)
        deflection = args.deflection if args.deflection is not None else max(1e-7, scale / 2500)
        audit["deviation"] = compare(shape, mesh, name, args.source_scale, args.samples, deflection, args.region, args.angular_deflection)
        digest = hashlib.sha256()
        with args.source.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        audit["deviation"]["source_file_sha256"] = digest.hexdigest()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if audit["topology_screen_passed"] and audit.get("cut_probe", {}).get("passed", True) else 2


if __name__ == "__main__":
    raise SystemExit(main())





