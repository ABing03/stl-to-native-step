# STL 逆向重建为原生 STEP

面向 Codex 的 CAD 逆向工程技能。从 STL 或扫描件 ZIP 识别机械特征、拟合尺寸与截面，再用解析曲面、放样或 B-spline 重建可编辑的 STEP/STP 实体。

## 安装

PowerShell

```powershell
$skillsRoot = if ($env:CODEX_HOME) { Join-Path $env:CODEX_HOME 'skills' } else { Join-Path $HOME '.codex/skills' }
New-Item -ItemType Directory -Force $skillsRoot | Out-Null
git clone https://github.com/ABing03/stl-to-native-step.git (Join-Path $skillsRoot 'stl-to-native-step')
```

Bash

```bash
skills_root="${CODEX_HOME:-$HOME/.codex}/skills"
mkdir -p "$skills_root"
git clone https://github.com/ABing03/stl-to-native-step.git "$skills_root/stl-to-native-step"
```

已有同名技能时，可以先备份原目录，或克隆到临时目录后按文件核对更新。

## 在 Codex 中使用

上传 STL 或包含多个 STL 的 ZIP，然后发送：

```text
使用 $stl-to-native-step，把附件逐件逆向重建为光滑、可编辑的 STEP 实体。
保留孔、槽、内腔和薄壁，按实测特征构建原生 B-Rep。
逐件导出 STEP 并重新读入检查，同时交付建模参数和整体、关键区域的双向偏差报告。
缺扫区域请注明推断和复测位置。
```

已知单位、基准尺寸或配合公差时，可在提示词中一并提供。技能驱动 Codex 按零件特征编写和执行建模脚本。仓库中的 Python 工具用于扫描清点、截面拟合、STEP 验收和候选对比。

## 独立运行工具

用 Python 3.9 创建虚拟环境，然后在其中执行 `python -m pip install -r requirements.txt`。所列依赖版本在 Windows Python 3.9 上实测。使用 FreeCAD 构建几何时，仍可用这里的 CadQuery/OCP 脚本复读 STEP。

```text
python scripts/scan_inventory.py scan.zip --output work/inventory.json
python scripts/section_profiles.py scan.stl --level 3.2 --fit-tolerance 0.02 --output work/profiles.json
python scripts/audit_step.py work/part.stp --source scan.stl --self-intersections --output work/audit.json
python scripts/compare_audits.py work/baseline.json work/audit.json --output work/changes.json
python scripts/run_examples.py --output example_output
```

对 ZIP 内单个零件做偏差验收时，加 `--member` 选择成员。旧式中文文件名可加 `--zip-encoding gbk`。小孔、折缝或卡扣可用 `--region` 加测局部双向偏差。比较候选时，两份验收应使用相同扫描、检查区域、尺度和采样设置。

## 验证与适用范围

- 合成回归包含带噪声与缺扫的阶梯轴套，以及故意漏建盲孔的板件。遗漏盲孔时，整件 P95 仍可接近零，局部 P95 达到 4.18 mm。
- 在一组三件电极的实际扫描上，按相同内部评分表重新建模和验收，均分从 84.0 提高到 86.7。这个成绩对应当次数据和评分标准。新的工件应按自己的目标公差和缺扫条件验收。
- STEP 读回检查可确认实体、面类型和代表性布尔操作。涉及制造配合、偏移或流体域抽取时，结合实际软件和关键尺寸另行验证。

## 文档

- [技能入口](SKILL.md)
- [几何重建方法](references/reconstruction.md)
- [实测提分流程](references/score-improvement.md)
- [验收与交付](references/acceptance.md)
- [合成案例与回归](references/examples.md)

