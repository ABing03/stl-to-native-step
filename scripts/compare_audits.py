"""Compare two STEP audits measured against a fixed scan and fixed regions."""
import argparse
import json
from pathlib import Path

DIRECTIONS = ("scan_to_cad", "cad_to_scan")


def distance_changes(before, after):
    out = {}
    for direction in DIRECTIONS:
        old, new = before[direction], after[direction]
        out[direction] = dict(
            baseline_status=old["status"], candidate_status=new["status"],
            baseline_area=old["sample_area"], candidate_area=new["sample_area"],
            metrics={key: dict(baseline=old[key], candidate=new[key], delta=new[key] - old[key])
                     for key in ("mean_abs", "p95", "max_abs") if key in old and key in new})
    return out


def topology_summary(audit):
    info = audit["solids"]
    return {key: sum(s[key] for s in info)
            for key in ("faces", "short_edge_count", "small_face_count", "triangular_planar_face_count")}


def compare(baseline, candidate):
    before, after = [doc["deviation"] for doc in (baseline, candidate)]
    keys = ("source", "source_file_sha256", "coordinate_units", "source_scale", "bounds_scan",
            "samples_per_direction", "sampling_seed", "cad_linear_deflection", "cad_angular_deflection_rad")
    settings_mismatch = [key for key in keys if before.get(key) != after.get(key)]
    if baseline["thresholds"] != candidate["thresholds"]:
        settings_mismatch.append("topology size thresholds")
    if baseline["expected_solids"] != candidate["expected_solids"]:
        settings_mismatch.append("expected solid count")
    regions = [[r["bounds"] for r in doc.get("regions", [])] for doc in (before, after)]
    if regions[0] != regions[1]:
        settings_mismatch.append("region bounds or order")
    if settings_mismatch:
        raise ValueError("Re-run with matching settings: " + ", ".join(settings_mismatch))
    old_counts, new_counts = map(topology_summary, (baseline, candidate))
    regions_out = [
        dict(bounds=a["bounds"], **distance_changes(a, b))
        for a, b in zip(before.get("regions", []), after.get("regions", []))]
    chosen_cut = candidate.get("cut_probe")
    return dict(
        baseline_path=baseline["path"], candidate_path=candidate["path"],
        source_hash_checked=bool(before.get("source_file_sha256")),
        global_deviation=distance_changes(before, after), regions=regions_out,
        topology={key: dict(baseline=value, candidate=new_counts[key], delta=new_counts[key]-value)
                  for key, value in old_counts.items()},
        candidate_topology_passed=candidate["topology_screen_passed"],
        candidate_findings=candidate["findings"], candidate_cut_probe_passed=None if chosen_cut is None else chosen_cut["passed"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    baseline, candidate = [json.loads(p.read_text(encoding="utf-8")) for p in (args.baseline, args.candidate)]
    if not all("deviation" in record for record in (baseline, candidate)):
        parser.error("Both reports need a scan-to-CAD deviation audit.")
    try:
        report = compare(baseline, candidate)
    except ValueError as current:
        parser.error(str(current))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0 if report["candidate_topology_passed"] and report["candidate_cut_probe_passed"] is not False else 2


if __name__ == "__main__":
    raise SystemExit(main())
