---
name: calc-to-part
description: 已有计算结果（如 gb-calc-report 输出）需要直接生成对应参数化零件（阶梯轴、平键）STEP 并保持尺寸可追溯时使用
---

# 从计算结果到可追溯零件

将计算文件中的尺寸直接交给 build123d 建模，生成阶梯轴及每个键槽配套的 A/B/C 型平键。轴槽与键共用解析后的宽度、长度、端部轮廓，避免再次输入尺寸。需要 Python 3.13、build123d（测试版本 0.13.0）；测试另需 pytest。不得导入其他项目的建模实现。

## 工作流

1. 阅读兄弟技能 [gb-calc-report](../gb-calc-report/SKILL.md) 并运行计算，保留完整精度 JSON。以下命令从本技能目录执行；输出文件夹须事先存在：

   ```bash
   mkdir -p out
   python ../gb-calc-report/scripts/calc_report.py ../gb-calc-report/examples/reducer_example.json -o out/reducer_calc_report.md --json out/reducer_results.json
   ```

2. 写零件规格，通过 `from_calc` 引用校核 id 和输入/结果名。完整示例见 [reducer_part.json](examples/reducer_part.json)。已有计算尺寸禁止手工抄数；没有计算或表格依据的结构决定必须单独提供 `value/unit/source/status`，示例一律写「示例假设」。实际项目中先确认这些结构决定，缺少尺寸就索取用户输入。
3. 运行生成器，引用解析、单位和几何一致性检查均在入口完成；检查失败不会开始建模：

   ```bash
   python scripts/calc_to_part.py examples/reducer_part.json --calc out/reducer_results.json -o out
   ```

   `-o` 文件夹自动创建。全为显式尺寸/表格尺寸时可省略 `--calc`。只有用户明确接受关联校核失败并要求保留几何供诊断时才加 `--allow-fail`；该选项保留 FAIL 并在追溯单及表中标记，不豁免几何一致性检查，也不代表设计合格。
4. 核对本次输出的 `out/尺寸来源表.md`、每个 `out/<name>.trace.json`，检查出处、状态、关联校核及输入 SHA-256；随附的 [尺寸来源表示例](examples/尺寸来源表.md) 仅供对照。重新计算后重新生成整个输出目录中的对应产物，不手工修改尺寸表或 STEP。
5. 在 CAD 中打开 STEP，检查轴向、键槽位置、装配空间与端部形状。模型没有装配约束；平键单独输出在局部坐标原点附近，需在 CAD 中装配。

## 零件规格

顶层必需字段为 `name`、`segments`、`keyways`、`chamfer`；可选 `use_key_length_series`，默认 `true`。未知字段拒绝。`name` 只含文字、数字、下划线、连字符，用于文件命名。

| 字段 | 结构与含义 |
| --- | --- |
| `segments` | 非空数组，依次沿 +X 排列，从 X=0 起；每项有 `length`、`diameter_mm` 两个尺寸记录 |
| `keyways` | 数组，可为空；每项有 `segment_index`、`key_type`、`b`、`h`、`t1`、`length` |
| `segment_index` | 从 **0** 开始的轴段索引；每段最多一个键槽，沿轴向居中，从 +Z 顶面切入 |
| `key_type` | `A` 两端半圆、`B` 两端方头、`C` 左端方头/右端半圆；决定轴槽和平键的共同平面轮廓 |
| `b/h/t1/length` | 键宽、键高、轴槽深、总长；`h` 用于平键，`t1` 从圆柱最高点量到槽底平面 |
| `chamfer` | 轴的两端等边倒角边长；必填，允许为零表示无倒角；不倒轴肩和键的边 |
| `use_key_length_series` | `true` 时读取兄弟技能长度 CSV，长度不在表中即拒绝，不自动圆整；`false` 时在追溯单、来源表和控制台警告长度未核对 |

每个尺寸必须采用下列三种形式之一，全部使用精确单位 `mm`，不自动换算单位。索引、键型、布尔开关属于结构选择，无需尺寸记录封装。

```json
{"value": 60, "unit": "mm", "source": "教学算例：轴段长度假设，非标准值", "status": "示例假设"}
```

```json
{"from_calc": "shaft-input-estimate.d"}
```

```json
{"from_key_table": true}
```

- 显式 `value` 必须是有限正数，倒角允许零，布尔值不是数值。`source` 非空；`status` 仅接受「已核对（公开复现表）」「未核对原文」「用户输入」「示例假设」。`source` 写可定位的任务书、计算文件、标准条款或教材章节，状态如实填写。
- `from_calc` 使用 `<check id>.<name>`。先找 `input.checks[].inputs[name]`，否则找对应 `results[].steps` 的公式等号左侧符号。例如 `shaft-input-estimate.d` 是选用直径，`shaft-input-estimate.d_min` 是计算下限，`key-input.b/h/L` 是键的输入。不是 JSONPath；不能引用报告里的舍入文本。输入尺寸继承原记录，计算结果继承公式出处与 `formula_status`，不升级核对状态。
- `from_key_table` 可用于 `b/t1`，也可用于 `h`。按所在轴段直径在 `../gb-standard-parts/data/keys_gbt1095.csv` 的 `(d_min,d_max]` 查唯一行，保存文件名、CSV 行号（表头为第 1 行）、区间、列名、来源及状态。路径相对脚本定位，不依赖运行目录。超出表范围拒绝；不外推。不适用于轴径、轴段长、键长或倒角。
- 默认长度系列读取 `../gb-standard-parts/data/key_lengths_gbt1096.csv`。命中只表示该长度在系列内，**不表示该截面允许采用系列内任意长度**；原长度的计算/用户来源保留，另记系列核对行及其出处/状态。
- 所用 CSV 当前注明「表号未取得」，直接保留该限制及已有核对状态；没有取得标准原表，不补写表号，不宣称核对了标准原文。

## 一致性与输出

入口检查：实际轴径不小于关联扭转估径校核的 `d_min`；键长不超过轴段长；`t1` 小于轴段半径且小于键高；键宽小于轴径。本工具要求键长大于键宽，槽底平面覆盖整个槽宽，端部倒角不超过端段半径/长度，两端倒角不重叠。它只支持平底贯深切槽，没有槽底圆角。

引用 `key_flat` 校核任一键尺寸时，同一键的 `b/h/L/d` 及键型必须全部与该校核一致；改几何后须重算。引用任何校核都检查其 PASS/FAIL；只检查实际关联的项目，不把计算文件内其他元件的结论套到本零件。已通过的校核仍有适用性和来源限制，追溯单保留其警告。本工具消费结果 JSON，不重新计算强度，也不鉴定文件内容真假。

每次输出：

- `<name>.step`：阶梯轴；`<name>_key_1.step` 等：配套平键。
- 各自的 `<name>.trace.json`：每个尺寸的值、单位、`origin`（`user` / `calc` 校核 id 和名称 / `table` 行列）、出处、状态及长度系列核对记录。轴的记录包含整个规格，键的记录包含自身配套槽的尺寸。
- `尺寸来源表.md`：各零件逐尺寸表、关联校核 PASS/FAIL、允许失败标记和长度系列警告。

追溯单同时保存规格原始字节 SHA-256、计算结果文件 SHA-256、所用 CSV SHA-256，以及从计算 JSON 继承的 `calc_input_sha256` 和计算脚本版本。所有生成的文件路径记录均为相对路径；计算输入哈希针对原始输入文件字节，不能靠重排 JSON 后比对，需保留原始文件才能验证。几何参数可由这些文件复现；STEP 导出器可能写入时间，不保证 STEP 文件逐字节相同。

## 验证

在仓库根目录、已具备 build123d 和 pytest 的 Python 环境执行：

```bash
python -m pytest -q calc-to-part/tests
```

受限环境可禁用字节码和缓存并把临时目录放在仓库内：

```bash
mkdir -p .calc-to-part-tmp
TMPDIR="$PWD/.calc-to-part-tmp" PYTHONDONTWRITEBYTECODE=1 python -m pytest -p no:cacheprovider -q calc-to-part/tests
rm -r .calc-to-part-tmp
```

体积用独立算术复核：圆柱体积之和减去平底槽体积；A 型槽平面面积为 `(L−b)b+π(b/2)²`，棱柱近似去除量为该面积乘 `t1`。实际圆柱表面低于顶部切平面，实际去除量略小，测试另用圆柱截面与圆头轮廓的积分核对。另测 A/B/C 键体积、两端倒角、多个键槽、引用解析、表格区间、无效输入、FAIL 拒绝及覆盖记录、STEP 回读与来源链。

## 红线

- 已有计算数字一律引用，不手工重录、圆整或修补报告结论；新增尺寸必须明确是用户决定或示例假设。
- 不编造标准数值、材料性能、教材页码、表号或链接。标准数据应附标准号、年份、已取得的表/条款定位及实际核对状态；缺少定位就保留待补限制，无法确定的数值必须向用户索取。
- 不因数值相同就把示例尺寸改标为标准查表值；不把公开复现表标为官方原文核对；不把名义几何配套解释为有公差的配合。

## 局限与免责声明

仅支持同轴实心阶梯轴、每段一个居中键槽及配套 A/B/C 平键名义几何，不覆盖轮毂键槽、空心轴、其他方位/偏置键槽、槽底圆角、完整标准尺寸组合及制造可行性。STEP 不是工程图，不含公差、配合、表面粗糙度、材料与热处理；不做疲劳、应力集中、刚度或装配干涉校核。扭转估径未计键槽修正，继承的 PASS 不代表开槽后的工程安全或符合现行标准全部要求。用户须核对标准原文、载荷及适用模型，并对最终工程结果负责。
