---
name: stl-to-native-step
description: 从一个或多个 STL（含 ZIP 中的扫描件）逆向重建光滑、可编辑的工业 STEP/STP 实体。适用于扫描逆向建模、解析曲面与复杂自由曲面重建，以及验收 STEP 是否把 STL 三角面直接实体化。
---

# STL 逆向重建为原生 STEP

用扫描网格提取尺寸、轮廓和设计约束，再从草图、解析曲面、放样或 B-spline/NURBS 重建原生 B-Rep。原始三角面仅用于测量与验证。逐片变成 CAD Face、共面归并后保留曲面的三角片或用平滑显示隐藏分片，均不能作为最终 CAD。

## 执行

1. **清点输入。** 使用 [scan_inventory.py](scripts/scan_inventory.py) 读取 STL 或 ZIP。确认零件对应关系、尺度、坐标、分体、开放边与缺扫。保留原 STL 和已有交付。STL 无单位，优先用已知尺寸校准；缺少尺度依据时写明采用的单位假设，影响配合时请求基准尺寸。
2. **识别特征。** 从法向主方向和截面识别功能面。用独立截面或留出区域验证拟合。给每个主要特征记录来源、坐标、尺寸、残差及置信度。拟合路线和实例见 [几何重建方法](references/reconstruction.md)。对配合、孔径、壁厚和流道优先保留可测差异，几何越过缺扫范围时明确标记推断。
3. **建立原生 CAD。** 使用可用的 CadQuery/OCP 或 FreeCAD。先建主体和内腔，再做孔、槽、筋、折返和局部过渡。大型连续面用少量独立 CAD 面表达。主动执行建模与导出。把主要实测参数独立保存为 JSON/CSV，交付可重新生成的脚本或可编辑 CAD 工程。多个 STL 可逐件输出并保留原始姿态；总装按需要另交。
4. **复读实际 STEP。** 使用 [audit_step.py](scripts/audit_step.py) 逐件做拓扑筛查和同坐标双向距离；总装可单独给定实体数。核对实体、自由边、自干涉和面类型。检视可疑区域的 CAD 面分布。对关键孔、薄壁、槽和配合面加局部采样，避免小特征的误差被整体 P95 稀释。复杂项目再测功能尺寸、关键截面和布尔切除。查看 [验收与交付](references/acceptance.md) 解释符号、阈值和可疑结果。
5. **收敛与交付。** 先固定评分口径和关键检查区域。指定目标分、需比较候选或出现窄折缝及多分叉局部扣分时，按 [实测提分流程](references/score-improvement.md) 用截面重拟合并复验。缺证据的区域交付可验证部分，注明推断、偏差和所需补测。最终说明实际复读结果、未达指标和未测试软件或操作。有评分任务时报告逐件分数和批次均分。拓扑通过与达到尺寸公差分别判断。

## 本地工具

脚本从技能目录运行。清点需要 NumPy、SciPy、Trimesh。STEP 复读需要 CadQuery/OCP，表面距离还需要 Trimesh 和 VTK。使用本机可用依赖，先检查导入及脚本的 `--help`。

```text
python scripts/scan_inventory.py scan.zip --output work/inventory.json
python scripts/audit_step.py work/part.stp --source scan.stl --self-intersections --output work/audit.json
```

旧式 ZIP 文件名可加 `--zip-encoding gbk`。双向对比时如 ZIP 包含多件，加 `--member` 指定清点里显示的完整成员名。脚本提供清点和验收，建模步骤由各零件的特征决定。

修改流程或验收脚本时，运行 [合成案例与回归](references/examples.md)。


