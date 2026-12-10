"""Run two synthetic STEP reconstruction cases and save the evidence."""
import argparse
import json
from pathlib import Path

import cadquery as cq
import numpy as np
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.gp import gp_Trsf
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation
import trimesh

from audit_step import audit_step, compare


def save_json(path, content):
    path.write_text(json.dumps(content, indent=2), encoding="utf-8")


def fit_circle(points):
    cx, cy = np.median(points, axis=0)
    r = np.median(np.hypot(points[:, 0] - cx, points[:, 1] - cy))
    fit = least_squares(lambda q: np.linalg.norm(points - q[:2], axis=1) - q[2],
                        [cx, cy, r], loss="soft_l1", f_scale=.025)
    return fit.x


def cad_mesh(shape):
    vertices, faces = shape.tessellate(.002, .12)
    mesh = trimesh.Trimesh([v.toTuple() for v in vertices], faces, process=True)
    mesh.update_faces(mesh.unique_faces() & mesh.nondegenerate_faces())
    mesh.remove_unreferenced_vertices()
    trimesh.repair.fix_normals(mesh)
    return mesh


def bushing_profile(z, rad):
    r_base, r_shoulder, r_bore = rad
    return [(r_bore, z[0]), (r_base, z[0]), (r_base, z[1]),
            (r_shoulder, z[1]), (r_shoulder, z[2]), (r_bore, z[2])]


def revolve(z, radii, center=(0., 0.)):
    coords = bushing_profile(z, radii)
    return cq.Workplane("XZ").polyline(coords).close().revolve(360, (0, 0), (0, 1)).val().translate(
        cq.Vector(center[0], center[1], 0.))


def transform(shape, rot, position):
    loc = gp_Trsf()
    loc.SetValues(*np.column_stack([rot, position]).ravel())
    return cq.Shape.cast(BRepBuilderAPI_Transform(shape.wrapped, loc, True).Shape())


def scan_bushing(z, radii):
    """Generate scan triangles independently of the CAD revolver, with a missing sector."""
    path = bushing_profile(z, radii)
    theta = np.linspace(.22, 2*np.pi-.22, 155)
    vertices, faces = [], []
    for a, b in zip(path, path[1:] + path[:1]):
        stations = np.linspace(a, b, max(3, int(np.linalg.norm(np.subtract(a, b))/.24)+1))
        start = len(vertices)
        for r,h in stations:
            vertices.extend(np.c_[r*np.cos(theta),r*np.sin(theta),np.full(len(theta),h)])
        for j in range(len(stations)-1):
            for k in range(len(theta)-1):
                i = start + j*len(theta)+k
                faces.extend([[i,i+1,i+len(theta)+1],[i,i+len(theta)+1,i+len(theta)]])
    mesh = trimesh.Trimesh(vertices, faces, process=True)
    mesh.vertices += np.random.default_rng(671).normal(0,.012,mesh.vertices.shape)
    return mesh


def recover_bushing(mesh):
    n = mesh.face_normals
    heights = mesh.triangles_center[np.abs(n[:, 2])>.98,2]
    weights = mesh.area_faces[np.abs(n[:, 2])>.98]
    ordering = np.argsort(heights)
    groups = np.split(ordering, np.flatnonzero(np.diff(heights[ordering])>.20)+1)
    visible_levels = [g for g in groups if weights[g].sum()>.05*weights.sum()]
    z = np.asarray(sorted(np.average(heights[g], weights=weights[g]) for g in visible_levels))
    if len(z) != 3:
        raise ValueError("The visible sections did not support three axial planes.")
    circles = []
    for low, high in zip(z[:-1], z[1:]):
        points=[]
        for plane in np.linspace(low, high, 5)[1:-1]:
            cut = trimesh.intersections.mesh_plane(mesh, [0,0,1], [0,0,plane])
            points.extend(cut.mean(axis=1)[:,:2])
        points=np.asarray(points)
        radial=np.linalg.norm(points,axis=1)
        order=np.argsort(radial)
        split=int(np.argmax(np.diff(radial[order])))+1
        circles.append([fit_circle(points[idx]) for idx in [order[:split],order[split:]]])
    circles=np.asarray(circles)
    center=circles[:,:,:2].mean(axis=(0,1))
    radii=[circles[0,1,2],circles[1,1,2],circles[:,0,2].mean()]
    return z, np.asarray(radii), center


def reread(path, shape):
    shape.exportStep(str(path))
    obj, report = audit_step(path, 1, .05, .01, True)
    if not report["topology_screen_passed"]:
        raise AssertionError(report["findings"])
    return obj, report


def bushing_case(root):
    z, radii = [0.,6.24,18.43], [14.13,10.26,6.37]
    rotation=Rotation.from_euler("xy",[24,-17],degrees=True).as_matrix()
    scan_origin=np.array([11.,-4.,6.])
    datum=scan_origin+rotation@np.array([.14,-.18,0.])
    scan=scan_bushing(z,radii)
    scan.vertices=scan.vertices@rotation.T+scan_origin
    scan.export(root/"bushing_scan.stl")
    mesh=trimesh.load_mesh(root/"bushing_scan.stl")
    local=trimesh.Trimesh((mesh.vertices-datum)@rotation,mesh.faces,process=False)
    found_z, found_radii, center=recover_bushing(local)
    candidate=transform(revolve(found_z,found_radii,center),rotation,datum)
    model, topology=reread(root/"bushing_rebuilt.stp",candidate)
    deviation=compare(model,mesh,"bushing_scan.stl",1.,12000,.01)
    err=max(abs(found_z-z).max(),abs(found_radii-radii).max(),np.linalg.norm(center-[ -.14,.18]))
    assert err < .020, err
    assert deviation["scan_to_cad"]["p95"] < .045, deviation
    assert topology["solids"][0]["surface_types"]["CYLINDER"]==3
    assert not deviation["source_mesh_is_volume"]
    return dict(assumption="Fixture axis direction is supplied; its center and dimensions are fitted.",
                reference=dict(z=z,radii=radii),recovered=dict(z=found_z.tolist(),radii=found_radii.tolist(),
                center_relative_to_fixture_datum=center.tolist()),max_parameter_error_mm=float(err),
                topology=topology,deviation=deviation)


def plate_at(bounds):
    low,high=np.asarray(bounds)
    return cq.Solid.makeBox(*(high-low),cq.Vector(*low))


def recover_plate(mesh):
    bounds=mesh.bounds
    c=mesh.triangles_center
    f=mesh.face_normals
    positive_floor=(c[:,2]>bounds[0,2]+.1)&(c[:,2]<bounds[1,2]-.1)&(f[:,2]>.98)
    depth_level=np.average(c[positive_floor,2],weights=mesh.area_faces[positive_floor])
    cuts=trimesh.intersections.mesh_plane(mesh,[0,0,1],[0,0,(depth_level+bounds[1,2])/2])
    mid=cuts.mean(axis=1)
    inside=np.all((mid[:,:2]>bounds[0,:2]+.3)&(mid[:,:2]<bounds[1,:2]-.3),axis=1)
    center_and_radius=fit_circle(mid[inside,:2])
    x,y,rad=center_and_radius
    height=bounds[1,2]-depth_level
    cut=cq.Solid.makeCylinder(rad,height+.3,cq.Vector(x,y,depth_level))
    return plate_at(bounds).cut(cut),[float(x),float(y),float(rad),float(height)]


def plate_case(root):
    bounds=[[-45.,-32.,0.],[45.,32.,11.]]
    expected=[16.87,-10.46,1.34,4.18]
    x,y,r,depth=expected
    gross=plate_at(bounds)
    reference=gross.cut(cq.Solid.makeCylinder(r,depth+.3,cq.Vector(x,y,11-depth)))
    scan=cad_mesh(reference)
    scan.export(root/"blind_hole_scan.stl")
    mesh=trimesh.load_mesh(root/"blind_hole_scan.stl")
    candidate, params=recover_plate(mesh)
    fixed, topology=reread(root/"blind_hole_rebuilt.stp",candidate)
    wrong, wrong_topology=reread(root/"blind_hole_omitted.stp",gross)
    near=[x-2.,y-2.,6.,x+2.,y+2.,11.25]
    empty=[80.,80.,20.,81.,81.,21.]
    okay=compare(fixed,mesh,"blind_hole_scan.stl",1.,12000,.008,[near,empty])
    omit=compare(wrong,mesh,"blind_hole_scan.stl",1.,12000,.008,[near])
    good=okay["regions"][0]["scan_to_cad"]["p95"]
    local=omit["regions"][0]["scan_to_cad"]["p95"]
    global_p95=omit["scan_to_cad"]["p95"]
    uncovered=okay["regions"][1]
    floor_z = 11-depth
    missing_floor = mesh.copy()
    missing_floor.update_faces(~((abs(mesh.triangles_center[:,2]-floor_z)<.01) & (mesh.face_normals[:,2]>.98)))
    missing_floor.remove_unreferenced_vertices()
    missing_floor.export(root/"blind_hole_floor_unobserved.stl")
    floor_region = [x-.7,y-.7,floor_z-.1,x+.7,y+.7,floor_z+.1]
    missing_support = compare(fixed,missing_floor,"blind_hole_floor_unobserved.stl",1.,6000,.008,[floor_region])
    assert missing_support["regions"][0]["scan_to_cad"]["status"] == "no_surface_to_sample"
    assert missing_support["regions"][0]["cad_to_scan"]["status"] == "sampled"
    assert np.max(np.abs(np.subtract(params,expected))) < .015, params
    assert good < .030 and global_p95 < .020 and local > 2., (good,global_p95,local)
    assert all(uncovered[k]["status"]=="no_surface_to_sample" for k in ["scan_to_cad","cad_to_scan"])
    return dict(reference_xy_radius_depth=expected,recovered_xy_radius_depth=params,
                topology=topology,deviation=okay,missing_hole_variant=dict(topology=wrong_topology,deviation=omit),
                unobserved_floor=missing_support)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True,help="Empty or new output directory.")
    args=parser.parse_args()
    if args.output.exists() and any(args.output.iterdir()):
        parser.error("Choose an empty or new directory to preserve previous results.")
    args.output.mkdir(parents=True,exist_ok=True)
    b=bushing_case(args.output)
    p=plate_case(args.output)
    save_json(args.output/"results.json",dict(bushing=b,blind_hole=p))
    missed=p["missing_hole_variant"]["deviation"]
    print(f"Bushing maximum parameter error: {b['max_parameter_error_mm']:.4f} mm")
    print(f"Omitted blind hole P95: global {missed['scan_to_cad']['p95']:.4f} mm, "
          f"targeted {missed['regions'][0]['scan_to_cad']['p95']:.4f} mm")
    print(f"Rebuilt blind hole targeted P95: {p['deviation']['regions'][0]['scan_to_cad']['p95']:.4f} mm")


if __name__=="__main__":
    main()

