# STL to Native STEP

**Turn a scan into CAD you can edit, inspect, and verify.**

A Codex skill for reverse-engineering mechanical parts from STL scans. Rebuild holes, cavities, thin walls, and curved surfaces as native STEP geometry, then verify the exported solid against the original scan.

[简体中文](README.zh-CN.md) · [Quick start](#quick-start) · [Reproduce the demo](#reproduce-the-demo) · [Report an issue](https://github.com/ABing03/stl-to-native-step/issues)

[![GitHub stars](https://img.shields.io/github/stars/ABing03/stl-to-native-step?style=social)](https://github.com/ABing03/stl-to-native-step/stargazers)

![Section comparison of an omitted blind hole and the rebuilt hole](docs/blind-hole-demo.svg)

**A whole-part error metric can miss a missing hole.** In the reproducible blind-hole demo, omitting the hole leaves the whole-part P95 near zero. The hole-region P95 is **4.18 mm**. Rebuilding the hole brings the local P95 down to **0.0016 mm**. [See how the demo is generated](scripts/run_examples.py).

## Quick start

**1. Install the skill.** Clone it into your Codex skills directory.

<details>
<summary>Windows · PowerShell</summary>

```powershell
$skillsRoot = if ($env:CODEX_HOME) { Join-Path $env:CODEX_HOME 'skills' } else { Join-Path $HOME '.codex/skills' }
New-Item -ItemType Directory -Force $skillsRoot | Out-Null
git clone https://github.com/ABing03/stl-to-native-step.git (Join-Path $skillsRoot 'stl-to-native-step')
```

</details>
<details>
<summary>macOS / Linux · Bash</summary>

```bash
skills_root="${CODEX_HOME:-$HOME/.codex}/skills"
mkdir -p "$skills_root"
git clone https://github.com/ABing03/stl-to-native-step.git "$skills_root/stl-to-native-step"
```

</details>

**2. Attach an STL or a ZIP of scans in Codex.** Include known units, reference dimensions, or critical tolerances if available.

**3. Send this prompt.**

```text
Use $stl-to-native-step to rebuild the attached scans as editable STEP solids.
Preserve holes, cavities, slots, and thin walls. Use measured geometry to build
native CAD faces. Export one STEP per part, reopen it for a topology check,
and report bidirectional deviation globally and around critical features.
Mark missing scan coverage and state any inferred geometry.
```

## What you get

| Stage | Output |
|---|---|
| Inspect the scan | Part inventory, section contours, measured dimensions, and coverage gaps |
| Rebuild the CAD | Native B-Rep solids using analytic surfaces, extrusions, lofts, or B-splines as the geometry warrants |
| Verify the STEP | Solid validity, face types, short edges, and two-way deviation for the whole part and selected regions |
| Make it repeatable | Exported STEP plus fitted parameters and a rebuild script or editable CAD source |

Codex generates the reconstruction for each part. The included Python commands handle inspection, fitting, and verification. Manufacturing fits and poorly scanned internal geometry still require appropriate measurement and validation.

## Reproduce the demo

From a clone, use a Python virtual environment. The pinned dependencies were tested on Windows with Python 3.9.

```text
python -m pip install -r requirements.txt
python scripts/run_examples.py --output demo_output
```

The demo generates synthetic STL and STEP files plus `results.json`. It includes a noisy stepped bushing, an omitted blind hole, a rebuilt blind hole, and a scan with no coverage at the hole floor.

### Audit your own STEP

Use the same coordinate frame for the scan and the STEP. For a multi-part ZIP, use `--member` to select the matching scan. Add `--region XMIN YMIN ZMIN XMAX YMAX ZMAX` to measure a small feature separately.

```text
python scripts/scan_inventory.py scan.zip --output work/inventory.json
python scripts/section_profiles.py scan.stl --level 3.2 --fit-tolerance 0.02 --output work/profiles.json
python scripts/audit_step.py part.stp --source scan.stl --self-intersections --output work/audit.json
python scripts/compare_audits.py work/baseline.json work/audit.json --output work/changes.json
```

[Skill instructions](SKILL.md) · [Modeling methods (中文)](references/reconstruction.md) · [Acceptance checks (中文)](references/acceptance.md) · [Refinement workflow (中文)](references/score-improvement.md)

## Support the project

If this helps you turn a difficult scan into usable CAD, **star the repository** so you can find it again. [Open an issue](https://github.com/ABing03/stl-to-native-step/issues/new) with a shareable sample, the expected geometry, and the failed check if you find a case the workflow misses.

