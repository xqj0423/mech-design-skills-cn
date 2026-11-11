---
name: gb-fit-check
description: 需要计算孔轴配合（间隙/过盈/过渡）、极限尺寸与配合公差，且偏差必须来自用户提供的标准表时使用
---

# 可追溯的公差与配合计算

只对用户给出的孔、轴极限偏差做计算，不附带 GB/T 1800.1/1800.2 数值表，不根据 H7、k6 等代号猜数。用于轴承座孔、齿轮孔与轴等尺寸配合的复算；键槽只有在用户明确提供相配内、外尺寸偏差时才能沿用尺寸差计算，不查询键槽专用标准。

## 工作流与红线

1. 先索取相应尺寸段和孔、轴代号的 **GB/T 1800.2 极限偏差表页**，或带书名、版次及章节的教材附录照片。照片须包含表题、尺寸段、代号、单位及偏差所在行列；不清楚的符号或数字请用户确认。无表页或明确偏差输入时停在收集数据阶段，绝不凭记忆复述 IT 值、基本偏差或补零。只获得 IT 值还不足以确定四个极限偏差。
2. 将 ES、EI、es、ei 分别录入 JSON，或填入 [data/user_deviations.csv](data/user_deviations.csv)。记录准确出处与实际核对状态。标准数值的 `source` 写“标准号—年份 + 表/条款 + 原件/图片标识”，教材数值写“书名 + 版次 + 章节”；只写实际见到的表号、页码、链接，不能杜撰。用户自己指定的偏差写可定位的用户输入记录。缺值必须向用户索取。
3. 在本技能目录运行随附的教学输入，先验证 JSON 和 CSV 两条路径：

   ```bash
   mkdir -p out
   python scripts/fit_check.py examples/fake_clearance.json -o out/report.md --json out/result.json
   python scripts/fit_check.py lookup --csv data/user_deviations.csv --size 30 --hole DEMO --shaft DEMO -o out/lookup_report.md --json out/lookup_result.json
   ```

   输出父目录须先创建，同名输出会覆盖。第一条生成 `out/report.md` 和 `out/result.json`；第二条生成 `out/lookup_report.md` 和 `out/lookup_result.json`。实际校核时替换为自己的 JSON 或 CSV 及孔轴代号；随附示例表只有 DEMO，没有 H7/k6 数据，查不到时必须补原表，不得回退到记忆或互联网零散数值。数字统一使用十进制数或十进制字符串；脚本仅依赖标准库，偏差只接受 `µm`，公称尺寸固定为 mm。
4. 交付原始记录、生成报告及可选结果 JSON。修改时改输入后重跑，不手改报告结果。报告列出四个偏差的出处、逐步代入、符号约定、配合类型、公差恒等检查及可选要求判定。相同输入与脚本重复运行，输出字节一致；报告不写运行时间或机器路径。

任务指定现行版本为 **GB/T 1800.1—2020、GB/T 1800.2—2020**；本仓库参数出处表未提供其原文核对记录，本技能对这两项版本信息均标记 **未核对原文**。应以用户提供的适用版本及原件为准，不能据此声称已核实标准原文或符合整套标准。离线执行，不自动检索或下载偏差表。

`status` 只能精确取以下四项：`已核对（公开复现表）`、`未核对原文`、`用户输入`、`示例假设`。不得把有出处等同于已核实；公开复现表的核对不等于标准原文核对。脚本验证来源字段非空与状态有效，不能验证引用内容真实。随附数字全部为 **示例假设，非标准值**，不得复用为工程数据。

## JSON 输入

完整可运行文件见 [examples/fake_clearance.json](examples/fake_clearance.json)，对应报告见 [examples/fake_clearance_report.md](examples/fake_clearance_report.md)。结构如下（示意字段名，数值需自行提供）：

| 字段 | 内容 |
| --- | --- |
| nominal_mm | 大于零的共同公称尺寸，单位 mm，作为用户输入记录 |
| unit | 必填 `µm`（微符号 U+00B5）；不自动换算其他单位 |
| hole_code / shaft_code | 非空孔/轴代号，只用于标识；不会用字母推导偏差 |
| ES / EI / es / ei | 各自为 `{ "value": 数值, "source": "出处", "status": "核对状态" }` |
| requirement | 可选对象，见下文 |

大写 ES/EI 是孔上/下偏差，小写 es/ei 是轴上/下偏差。每个偏差分别带来源及状态，允许四个来源不同，不能省略任何一个。ES ≥ EI、es ≥ ei；数值必须有限，不接受布尔值。顶层 `unit` 约束所有偏差和要求；若记录另带 `unit`，同样必须是 `µm`。

要求对象包含 `type`（`clearance` 或 `interference`）、`min_um`、`max_um`、`source`、`status`，必须满足 `0 ≤ min_um ≤ max_um`。要求整个实际区间落在给定区间内（含端点），才判 PASS。过盈要求使用非负过盈量区间，不输入负的“间隙”。过渡配合的有符号区间跨零，因此不能通过纯间隙或纯过盈范围要求。没有要求时只输出计算结果，不作要求 PASS/FAIL；CSV 模式没有要求参数，需要校核时把查得的四个记录转成该 JSON 格式。

结果 JSON 包含 `input` 和 `result`；十进制数以字符串输出以保留精度。要把导出结果再次作为输入，取其中的 `input` 对象另存文件。

## CSV 查表

表头必须按以下顺序填写，偏差列单位固定为 µm，尺寸段单位固定为 mm：

```csv
nominal_min_exclusive,nominal_max_inclusive,code,upper_um,lower_um,source,status
```

每一行代表某代号在某尺寸段的上下偏差，一行的 `source/status` 同时归属于这两个偏差；来源不同则使用 JSON 分别记录。GB/T 1800 尺寸段为“大于…至…”形式，输入必须照原表写成 **(min, max]**：下界排除、上界包含，不能把边界尺寸误移到下一档。脚本不生成、不内插尺寸段；代号区分大小写。缺项、无来源、未知状态、上下偏差倒置均拒绝；同一尺寸和代号命中多行也会报错，请修正表格。

随附 [data/user_deviations.csv](data/user_deviations.csv) 只有一条人为假设行，代号 `DEMO`，来源明确注明“示例假设，非标准值”。它只演示存储格式；孔轴用同一条假设公差带是为了在一行数据下演示查表，并无配合选型含义。可运行的 CSV 示例及报告：

```bash
mkdir -p out
python scripts/fit_check.py lookup --csv data/user_deviations.csv --size 30 --hole DEMO --shaft DEMO -o out/lookup_report.md --json out/lookup_result.json
```

在本技能目录运行，结果写入 `out/`；随附报告见 [examples/lookup_report.md](examples/lookup_report.md)。实际使用请替换演示行或另建用户表；不能把演示行改成真实代号而保留假设数字。

## 计算约定

- 极限尺寸：Dmax = D + ES/1000，Dmin = D + EI/1000，dmax = d + es/1000，dmin = d + ei/1000，结果为 mm；1000 只为 µm 到 mm 的单位换算常数。
- 公差：Th = ES − EI，Ts = es − ei，Tf = Th + Ts。
- 全程保留有符号差 X=孔−轴：Xmax = ES − ei，Xmin = EI − es。X>0 是间隙，X<0 是过盈。Y=−X，Ymax = es − EI，Ymin = ei − ES；只有纯过盈时 `[Ymin,Ymax]` 是非负过盈量范围。
- 分类顺序：EI ≥ es 为间隙配合；否则 ES ≤ ei 为过盈配合；否则过渡配合。**EI == es 的零间隙计入间隙配合**。零过盈端点可归入过盈配合；两判据同时成立的零宽相接情形，按顺序归间隙配合。
- 恒等检查：Tf = |Xmax − Xmin|。纯过盈时也等于 Ymax − Ymin；过渡时等于最大间隙 Xmax + 最大过盈量 Ymax。
- 仅当 EI=0 时标记满足基孔制 H 的零下偏差条件；仅当 es=0 时标记满足基轴制 h 的零上偏差条件。报告写“候选”，识别依据是给定偏差，不按代号查表，不保证代号与偏差一致或整个设计采用该制度。

这些算式由上下极限尺寸及差值定义直接推导，分类边界按本技能上述约定执行，不引用未经核对的条款编号。

## 验证

在仓库根目录运行：

```bash
python -m pytest -q gb-fit-check/tests
```

覆盖三种配合的手算、零间隙边界、要求 PASS/FAIL、CSV 尺寸段边界、非法输入与输出字节复现。测试及示例偏差都为人为假设，不代表任何标准表值。

## 局限与免责声明

本技能不含 GB/T 偏差数值表，不校核引用真实性，不提供配合选型建议，不覆盖几何公差、表面粗糙度或温度影响，也不替代轴承和键槽等专用设计标准。脚本的数值 PASS 仅表示所给数据满足所选区间要求，不能证明来源已核实或工程方案合格。用户仍对数据出处、输入抄录、适用标准及最终工程结果负责。
