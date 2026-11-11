---
name: gb-calc-report
description: 在课程设计/毕业设计/工程校核需要可复核的计算说明书时使用。为螺栓、齿轮、轴、平键和轴承校核生成逐项包含公式、代入、单位、数据出处、利用率及 PASS/FAIL 的中文 Markdown 报告，并支持脚本复算和 JSON 结果导出。
---

# 可复核机械计算说明书

把输入、假设、公式和判定放在同一条可复现链路中。名称中的 GB 表示重视标准出处追踪，不表示本工具完成了现行 GB 系列的全部合规验算。公式范围和出处见 [references/formulas.md](references/formulas.md)，完整输入见 [examples/reducer_example.json](examples/reducer_example.json)。

## 执行工作流

1. 收集载荷、几何、材料、模型选择及许用值，保存为 JSON。每个数值必须有 `value/unit/source/status`。缺少决定性数据就向用户索取，不填猜测值。区分工作载荷、预紧力、残余预紧力，以及小轮参数和被校核轮参数。优先对照仓库外的 `/workspace/team/机械工具/参数出处表.md`（若可读）；该表不可用时不得声称已核对。
2. 运行脚本生成报告；需要继续处理结果时同时输出 JSON：

   ```bash
   python scripts/calc_report.py input.json -o report.md --json results.json
   ```

   在技能目录运行，或将脚本改为实际路径。可加 `--date 2026-11-12` 显示用户指定日期；默认不写时间和文件绝对路径，相同输入字节在相同脚本及运行环境下生成相同报告字节。输入 SHA-256 针对原始文件字节，空白变化也会改变哈希。
3. 逐项处理 FAIL、WARN 及「数据来源核对清单」。FAIL 不能通过删行、圆整或修改结论消除；公式状态也是待核对项。若紧螺栓残余预紧力不大于零，报告会判 FAIL，并声明闭合接合面模型失效。允许返回未通过的完整报告供改进设计；禁止把数值 PASS 解释为所有来源已核实。
4. 交付脚本生成的 Markdown、输入 JSON，按需附结果 JSON。**报告中的数值、公式代入、利用率和结论一律由脚本生成，禁止手工录入或修补。** 修改设计时改输入并重跑，更新公式时改脚本、公式表及相关测试后重跑。示例报告见 [examples/reducer_example_report.md](examples/reducer_example_report.md)。

## JSON 结构摘要

顶层仅包含 `title`（非空标题）和 `checks`（非空数组）。每项有唯一非空 `id`、非空 `name`、`type`、`inputs`；另按下表提供模型选择字段。未知字段、未知校核、缺项和不合单位均拒绝；验证一次后才计算，集中列出输入问题。

```json
{
  "title": "轴截面校核",
  "checks": [{
    "id": "shaft-1",
    "name": "低速轴危险截面",
    "type": "shaft_bending_torsion",
    "inputs": {
      "M": {"value": 300000, "unit": "N·mm", "source": "本算例载荷假设；非标准值", "status": "示例假设"},
      "T": {"value": 200000, "unit": "N·mm", "source": "本算例载荷假设；非标准值", "status": "示例假设"},
      "alpha": {"value": 0.6, "unit": "1", "source": "本算例折合系数假设；非标准值", "status": "示例假设"},
      "d": {"value": 40, "unit": "mm", "source": "本算例几何假设；非标准值", "status": "示例假设"},
      "sigma_allow": {"value": 60, "unit": "MPa", "source": "本算例许用值假设；非材料表值", "status": "示例假设"}
    }
  }]
}
```

所有 `value` 必须为有限 JSON 数值，拒绝布尔值；默认大于零。轴承 `X/Y/Fr/Fa` 和轴弯扭 `M/T/alpha` 允许零但不能为负；轴承当量载荷仍须大于零。`chi` 必须在开区间 `(0,1)`，`S≥1`，受剪面数 `m` 为正整数。键工作长度须为正。弯矩、转矩用幅值，不用正负号表达转向。

| type | inputs：符号与精确单位 | 同级模型字段及要求 |
| --- | --- | --- |
| bolt_tight_axial | F:N，F0 或 F1:N，chi:1，d1:mm 或 As:mm²，sigma_s:MPa，S:1 | F0/F1 恰选一项；d1/As 恰选一项 |
| bolt_shear | F:N，m:1，d0:mm，delta_min:mm，tau_allow:MPa，sigma_p_allow:MPa | 仅铰制孔杆部受剪/挤压 |
| key_flat | T:N·mm，b/h/L/d:mm，sigma_p_allow:MPa | key_type 为 A/B/C；不查内置表 |
| shaft_torsion_estimate | P:kW，n:r/min，tau_allow:MPa，d:mm | d 为用户选定轴径，与估算下限比较 |
| shaft_bending_torsion | M/T:N·mm，alpha:1，d:mm，sigma_allow:MPa | 实心圆轴，采用近似截面系数 |
| gear_contact | ZE:MPa^0.5，ZH/Zeps/K/u:1，T1:N·mm，b/d1:mm，sigma_H_allow:MPa | mesh 为 external/internal；外啮合 u≥1，内啮合 u>1 |
| gear_bending | K/YFa/YSa/Yeps:1，T1:N·mm，b/d1/m:mm，sigma_F_allow:MPa | gear_type 为 spur/helical；helical 必须输入 Ybeta:1；spur 不输入 Ybeta |
| bearing_life | fp/X/Y:1，Fr/Fa/C:N，n:r/min，Lh:h | bearing_type 为 ball/roller |

`source` 必须是非空字符串。`status` 只接受「已核对（公开复现表）」「未核对原文」「用户输入」「示例假设」，不加额外状态或括注；解释写入 source。分类字段是用户的模型选择，不是数值参数，不带数值记录封装。

不自动转换单位。转矩统一为 `N·mm`，轴承力和额定载荷统一为 `N`，教材平键公式的 `N·m` 写法在脚本中显式等价转换。面积 `As` 使用 `mm²`，弹性系数 `ZE` 使用 `MPa^0.5`（即 √MPa），这是基本单位集合外必需的两种导出单位。`N*m`、`rpm`、`kN` 等其他写法会被拒绝。

齿轮接触许用值输入配对两轮中的较小值；其确定过程应在 source 中说明。弯曲校核每项只覆盖一个轮；大小轮分别建项，`T1/d1` 仍使用小轮转矩/分度圆直径，`b/YFa/YSa/许用值` 使用被校核轮的数据，斜齿 `m` 为法向模数。全部修正系数、载荷和许用值均由用户提供出处，不自动查表或按材料名猜值。

## 出处写法与红线

- 标准数据写「标准号—年份 + 表/条款 + 公开复现来源或用户原件标识」，教材数据写「书名 + 版次 + 章节」，只有实际核实时才写准确页码、表号和链接。用户输入写载荷任务书、计算文件、图纸或试验记录的可定位标识；示例写清「算例假设，非标准值」。输入全为示例假设的报告只能用于演示。
- 「已核对（公开复现表）」仅表示确已对照公开复现表，不能升级为「已核对标准原文」。本脚本只检查记录结构，无法替用户鉴定引用真假。参数出处表中混合或非同名状态不要机械改成已核对；依据未核原文的教材数据保留「未核对原文」。
- 本技能公式统一保守标记「未核对原文」，均附教材章节；轴承另标关联标准号，未杜撰条款。数学常数和单位换算常数不作为材料/标准表值。固定近似系数见公式表，不得把它们包装成已核实国标系数。
- 不编造强度、系数、安全系数、标准尺寸、页码、表号或 URL；无法确定的工程参数必须成为用户输入。GB/T 196—2025 删除旧 d1 代号，D1 与 d3 不同；输入字段 d1 是用户负责说明来源的计算直径，不是查表入口。不得拿 D1 冒充外螺纹 d3，或把 As 与小径面积直接互换而不核对模型。
- GB/T 3480—1997 已废止，现行系列包含 GB/T 3480.1—2019 等；不得只替换年号就宣称本工具简式符合现行分册。若涉及静载轴承标准，出处表指出 GB/T 4662—2025；本技能不做静载校核。

## 验证

在仓库根目录运行，无需安装包或联网：

```bash
PYTHONDONTWRITEBYTECODE=1 /workspace/team/机械工具/cad_parts/.venv/bin/python -m pytest -p no:cacheprovider -q gb-calc-report/tests
```

测试覆盖逐类型手算、通过/失败、模型分支、输入问题和报告字节复现。只验证计算与输出行为，不证明来源真实或模型适用于具体结构。

## 局限与免责声明

仅覆盖上述教材层级静态/疲劳简式，不覆盖螺栓组载荷分配、连接密封设计、复杂接触、轴疲劳细节及刚度、齿轮完整标准评级、键剪切、轴承润滑污染修正及静强度。各项独立计算，不自动从减速器系统推导或同步载荷；工程师需确认载荷链和危险截面。未核对原文的公式及数据必须在正式使用前补核。用户仍对模型选择、输入出处、许用值和最终工程结果负责。
