# STL 逆向重建为原生 STEP

**从三维扫描得到可编辑、可量测、可验收的 CAD 实体。**

这是一个用于机械零件逆向建模的 Codex 技能。输入 STL 或扫描件 ZIP，按实测截面和尺寸重建孔、槽、内腔、薄壁及自由曲面。导出 STEP 后，重新读入并对照原扫描验收。

[English](README.md) · [快速开始](#快速开始) · [复现案例](#复现案例) · [反馈问题](https://github.com/ABing03/stl-to-native-step/issues)

[![GitHub stars](https://img.shields.io/github/stars/ABing03/stl-to-native-step?style=social)](https://github.com/ABing03/stl-to-native-step/stargazers)

![漏建盲孔与重建盲孔的实测截面对比](docs/blind-hole-demo.svg)

**整件偏差很小，也可能漏掉一个关键孔。** 在可复现的盲孔案例中，漏建盲孔时整件 P95 仍接近零，但孔区 P95 达到 **4.18 mm**。按实测轮廓重建后，孔区 P95 降至 **0.0016 mm**。[查看生成案例的脚本](scripts/run_examples.py)

## 快速开始

**1. 安装技能。** 克隆到 Codex 的技能目录。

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

**2. 在 Codex 中上传 STL 或扫描件 ZIP。** 有单位、基准尺寸或关键配合公差时，可一起提供。

**3. 复制下面的提示词。**

```text
使用 $stl-to-native-step，把附件里的扫描件逐件重建为可编辑的 STEP 实体。
保留孔、槽、内腔和薄壁，按实测几何构建原生 CAD 面。
逐件导出 STEP，重新读入检查拓扑，并报告整件及关键部位的双向偏差。
请标明缺扫区域及相应的几何推断。
```

## 可以获得什么

| 阶段 | 交付 |
|---|---|
| 扫描分析 | 零件清单、实测截面、关键尺寸和缺扫位置 |
| 原生建模 | 根据零件特征使用解析曲面、拉伸、放样或 B-spline 构建 B-Rep 实体 |
| STEP 验收 | 实体有效性、面类型、短边，以及整件和指定区域的双向偏差 |
| 可复跑交付 | STEP、拟合参数、建模脚本或可编辑 CAD 工程 |

Codex 按零件特征制定建模方案。配套 Python 脚本用于清点、拟合和验收。制造配合尺寸及缺扫的内部结构仍需按实际用途复测。

## 复现案例

在仓库目录内使用 Python 虚拟环境。依赖版本已在 Windows Python 3.9 上实测。

```text
python -m pip install -r requirements.txt
python scripts/run_examples.py --output demo_output
```

脚本生成合成 STL、STEP 和 `results.json`。案例覆盖带噪阶梯轴套、漏建盲孔、重建盲孔及孔底缺扫。

### 验收自己的 STEP

扫描和 STEP 应使用同一坐标系。ZIP 含多个零件时，用 `--member` 指定对应扫描。小孔、卡扣和薄壁可用 `--region XMIN YMIN ZMIN XMAX YMAX ZMAX` 单独测量。

```text
python scripts/scan_inventory.py scan.zip --output work/inventory.json
python scripts/section_profiles.py scan.stl --level 3.2 --fit-tolerance 0.02 --output work/profiles.json
python scripts/audit_step.py part.stp --source scan.stl --self-intersections --output work/audit.json
python scripts/compare_audits.py work/baseline.json work/audit.json --output work/changes.json
```

[技能入口](SKILL.md) · [几何重建方法](references/reconstruction.md) · [验收与交付](references/acceptance.md) · [实测提分流程](references/score-improvement.md)

## 支持项目

如果这个技能帮你把难处理的扫描件变成可用的 CAD，欢迎 **点个 Star**，以后也方便找到。遇到处理失败的零件，可以[提交 Issue](https://github.com/ABing03/stl-to-native-step/issues/new)，附上可分享的样件、期望几何和失败的检查项。

