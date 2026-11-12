---
name: calc-to-part
description: 已有计算结果（如 gb-calc-report 输出）需要直接生成对应参数化零件（阶梯轴、平键、直齿轮、轴承座）STEP 并保持尺寸可追溯时使用
---

# 从计算结果到可追溯零件

将计算文件中的尺寸直接交给 build123d 建模，生成阶梯轴及配套 A/B/C 型平键，或简化直齿轮、轴承座。版本为 1.1.0。轴槽与键共用解析后的宽度、长度、端部轮廓，避免再次输入尺寸。需要 Python 3.13、build123d（测试版本 0.13.0）；测试另需 pytest。不得导入其他项目的建模实现。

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

`part_type` 省略时为 `stepped_shaft`，保留原轴/键行为与输出文件名；也可显式填写。另支持 `spur_gear`、`bearing_housing`。所有类型的 `name` 规则相同。

### 阶梯轴与平键

本类型顶层必需字段为 `name`、`segments`、`keyways`、`chamfer`；可选 `part_type`、`use_key_length_series`，后者默认 `true`。未知字段拒绝。`name` 只含文字、数字、下划线、连字符，用于文件命名。

| 字段 | 结构与含义 |
| --- | --- |
| `segments` | 非空数组，依次沿 +X 排列，从 X=0 起；每项有 `length`、`diameter_mm` 两个尺寸记录 |
| `keyways` | 数组，可为空；每项有 `segment_index`、`key_type`、`b`、`h`、`t1`、`length` |
| `segment_index` | 从 **0** 开始的轴段索引；每段最多一个键槽，沿轴向居中，从 +Z 顶面切入 |
| `key_type` | `A` 两端半圆、`B` 两端方头、`C` 左端方头/右端半圆；决定轴槽和平键的共同平面轮廓 |
| `b/h/t1/length` | 键宽、键高、轴槽深、总长；`h` 用于平键，`t1` 从圆柱最高点量到槽底平面 |
| `chamfer` | 轴的两端等边倒角边长；必填，允许为零表示无倒角；不倒轴肩和键的边 |
| `use_key_length_series` | `true` 时读取兄弟技能长度 CSV，长度不在表中即拒绝，不自动圆整；`false` 时在追溯单、来源表和控制台警告长度未核对 |

尺寸采用下列形式，长度使用精确单位 `mm`，齿数记录用 `1`，压力角用 `deg`，不自动换算单位。索引、键型、布尔开关属于结构选择，无需尺寸记录封装。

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
- 阶梯轴的 `from_key_table` 可用于 `b/t1`，也可用于 `h`。按所在轴段直径在 `../gb-standard-parts/data/keys_gbt1095.csv` 的 `(d_min,d_max]` 查唯一行，保存文件名、CSV 行号（表头为第 1 行）、区间、列名、来源及状态。路径相对脚本定位，不依赖运行目录。超出表范围拒绝；不外推。不适用于轴径、轴段长、键长或倒角。
- 默认长度系列读取 `../gb-standard-parts/data/key_lengths_gbt1096.csv`。命中只表示该长度在系列内，**不表示该截面允许采用系列内任意长度**；原长度的计算/用户来源保留，另记系列核对行及其出处/状态。
- 所用 CSV 当前注明「表号未取得」，直接保留该限制及已有核对状态；没有取得标准原表，不补写表号，不宣称核对了标准原文。

### 直齿轮

`part_type: "spur_gear"`，必填 `name/module/face_width/bore`，可选字段如下。`teeth` 采用显式整数或显式尺寸记录，其余尺寸沿用上述记录及 `from_calc` 形式。

| 字段 | 含义与检查 |
| --- | --- |
| `module` | 模数，正数；例 `{"from_calc":"gear-bending-pinion.m"}` |
| `teeth` | 显式整数且不小于 6；也可用 value/unit/source/status 记录，单位 `1`、value 须为整数。直接整数按「用户输入」记录。省略时必须提供 `pitch_diameter`，`pitch_diameter/module` 距最近整数不超过 1e-9，否则拒绝 |
| `pitch_diameter` | 可选的分度圆直径输入；可引用接触或弯曲校核 `d1`。同时提供齿数时，必须与 `module*teeth` 一致（绝对容差为模数乘 1e-9）。追溯中保留为 `pitch_diameter_input`，并单列几何推得的分度圆 |
| `face_width` | 齿宽，可引用 `gear-bending-pinion.b` 或 `gear-contact.b` |
| `bore` | 内孔直径，可引用 `shaft-input-estimate.d` 或 `key-input.d`，必须小于齿根圆直径 |
| `pressure_angle_deg` | 压力角记录，单位 `deg`，正数且小于 45°。省略取 20°，状态「示例假设」，出处「教学常用压力角假设，未对照 GB/T 1356 原文」 |
| `keyway` | 可选轮毂键槽对象，必填 `key_type/b/t2`，可选 `h/length`；键型接受 A/B/C 并用于关联键校核一致性，贯通轮毂槽端面均为开口，不模拟端部圆头，也不输出散键 |

轮毂槽的 `b/t2`（以及可选 `h`）可用 `from_key_table`，按 **bore** 落入 CSV 的 `(d_min,d_max]` 查表；轮毂深度用 **t2**，不能替换为轴槽的 t1。槽朝 +Y，槽底平面位于 `y=bore/2+t2`，宽度沿 X。采用一个简单规则：槽贯穿全齿宽，`length` 省略时取 `face_width`；若提供（含 `from_calc: "key-input.L"`）必须恰好等于齿宽。例中键总长与齿宽不同，因此不引用键长，不宣称槽长与散键总长相同。

入口要求 `b<bore`、`t2<bore/2`；给出 h 时还要求 `t2<h`；槽底两角必须在齿根圆内，避免切穿齿槽。不自动夹限或圆整。关联 `key_flat` 校核时，键型、b、孔径 d 必须与校核相同，给出 h 时也须一致；槽长是贯穿轮毂的长度，不强制等于未引用的散键长度。

简化几何定义：`d=m*z`、`da=d+2m`、`df=d-2.5m`、`db=d*cos(alpha)`；渐开线函数 `inv(x)=tan(x)-x`（x 为弧度），半齿角 `pi/(2z)+inv(alpha)-inv(acos(db/(2r)))`。基圆以下到齿根采用径向直线，每侧渐开线用 10 段折线，齿顶 6 段、齿根 8 段折线。齿顶及齿槽不得退化。它们是本教学模型的几何定义，不是从 GB 表取得的标准数值；推导尺寸标为「示例假设」，origin 指向实际输入，输入原有状态单独保留。模型沿 +Z 拉伸，z 从 0 至齿宽，齿 0 朝 +X。

已关联的 `gear_contact/gear_bending` 校核，其 d1、b 都会读取：d1 与给定的分度圆输入比较（无该输入时用 m*z），b 与齿宽比较（绝对容差 1e-9 mm），保存为 `checks.<id>.d1/b`。同时引用接触与弯曲时两者必须一致；未关联的其他齿轮校核不自动套入。引用的 FAIL 仍需 `--allow-fail`。

### 轴承座

`part_type: "bearing_housing"`，必填 `name/bearing` 及下列所有结构尺寸。`bearing` 可写 `{"from_bearing_table":"6206"}` 或字符串 `"6206"`；从相邻技能 `bearings_gbt276.csv` 查找，仅支持 CSV 已有型号，不外推。逐项保留 d、D、B 的出处、状态、行列和 CSV SHA-256；当前 CSV 的年版及表号未重核，照实保留，不补造定位。

可选 `shaft_d` 沿用尺寸记录或 `from_calc`，必须等于轴承内径 d。**座孔取外径 D**，沿 +Z 贯穿底板及凸台，不能误用 d。凸台高度不得小于轴承宽 B。

| 必填结构尺寸 | 含义 |
| --- | --- |
| `base_length/base_width/base_thickness` | 底板长、宽、厚；底板居中于 XY，z=0 至厚度 |
| `boss_od/boss_height` | 凸台外径、板面以上高度；外径大于轴承 D，且不超过底板短边 |
| `mount_hole_d/mount_inset` | 四安装孔直径、孔中心距相邻板边的距离；孔心在 `(±(L/2-inset), ±(W/2-inset))` |

结构尺寸全部要求显式 `value/unit/source/status` 记录，不借轴承表冒充标准座尺寸。均为有限正数；安装边距须大于孔半径且小于底板短边一半减孔半径，四孔留在板内且互不重叠；孔心到原点距离须大于凸台半径加孔半径，使安装孔避开凸台及座孔。四孔只贯穿底板，不添加法兰、润滑槽或配合要求。

### 两种新零件的示例工作流

从本技能目录执行，直接消费随附完整精度计算 JSON，输出到各自独立的 out 子目录：

```bash
python scripts/calc_to_part.py examples/reducer_pinion.json --calc examples/reducer_results.json -o out/pinion
python scripts/calc_to_part.py examples/reducer_bearing_housing.json --calc examples/reducer_results.json -o out/bearing_housing
```

齿轮示例由分度圆与模数推得 24 齿；模数、齿宽、孔径及关联校核均保留计算来源。轴承座示例通过 6206 表行闭合轴颈与座孔尺寸，全部底板/凸台结构数值为「示例假设」，不是标准轴承座尺寸。随附可检查的已生成产物分别放在 [pinion/](examples/pinion/) 和 [bearing_housing/](examples/bearing_housing/)，两处各有 STEP、trace 与尺寸来源表；不覆盖原阶梯轴示例及其来源表。

## 一致性与输出

阶梯轴入口检查：实际轴径不小于关联扭转估径校核的 `d_min`；键长不超过轴段长；`t1` 小于轴段半径且小于键高；键宽小于轴径。本工具要求键长大于键宽，槽底平面覆盖整个槽宽，端部倒角不超过端段半径/长度，两端倒角不重叠。它只支持平底贯深切槽，没有槽底圆角。

阶梯轴引用 `key_flat` 校核任一键尺寸时，同一键的 `b/h/L/d` 及键型必须全部与该校核一致；改几何后须重算。引用任何校核都检查其 PASS/FAIL；只检查实际关联的项目，不把计算文件内其他元件的结论套到本零件。已通过的校核仍有适用性和来源限制，追溯单保留其警告。本工具消费结果 JSON，不重新计算强度，也不鉴定文件内容真假。

每次输出：

- `<name>.step`：所选类型的主零件；阶梯轴另有 `<name>_key_1.step` 等：配套平键。
- 各自的 `<name>.trace.json`：每个尺寸的值、单位、`origin`（`user` / `calc` 校核 id 和名称 / `table` 行列 / `derived` 输入尺寸名）、出处、状态及长度系列核对记录。轴的记录包含整个规格，键的记录包含自身配套槽的尺寸；新类型包含所有输入及推导尺寸，并记录轴向约定、轮毂键型或轴承型号。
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

体积用独立算术复核：圆柱体积之和减去平底槽体积；A 型槽平面面积为 `(L−b)b+π(b/2)²`，棱柱近似去除量为该面积乘 `t1`。实际圆柱表面低于顶部切平面，实际去除量略小，测试另用圆柱截面与圆头轮廓的积分核对。齿轮体积须严格位于去孔后的根圆柱与顶圆柱之间，偶数齿包围盒复核齿顶直径；轴承座体积用 `L*W*T + pi*(OD/2)^2*H - pi*(D/2)^2*(T+H) - 4*pi*(hole/2)^2*T` 手算，其中 H 只算板面以上高度，不重复计底板内体积。另测 A/B/C 键体积、两端倒角、多个键槽、引用解析、表格区间、无效输入、FAIL 拒绝及覆盖记录、STEP 回读与来源链。

## 红线

- 已有计算数字一律引用，不手工重录、圆整或修补报告结论；新增尺寸必须明确是用户决定或示例假设。
- 不编造标准数值、材料性能、教材页码、表号或链接。标准数据应附标准号、年份、已取得的表/条款定位及实际核对状态；缺少定位就保留待补限制，无法确定的数值必须向用户索取。
- 不因数值相同就把示例尺寸改标为标准查表值；不把公开复现表标为官方原文核对；不把名义几何配套解释为有公差的配合。

## 局限与免责声明

支持同轴实心阶梯轴、每段一个居中键槽及配套 A/B/C 平键、简化直齿圆柱齿轮与教学轴承座名义几何。齿轮无齿根圆角、侧隙或齿向鼓形修形，折线齿廓不用于加工；不做根切及啮合可行性判定。轮毂槽仅贯穿全齿宽，不额外输出散键。轴承座是教学实体，不是 GB 标准轴承座，不含轴承配合、公差、润滑槽、密封及轴向定位结构；其选型未与原轴示例的端段自动装配闭合。

不覆盖空心轴、其他方位/偏置键槽、完整标准尺寸组合及制造可行性。STEP 不是工程图，不含公差、配合、表面粗糙度、材料与热处理；不做疲劳、应力集中、刚度或装配干涉校核。扭转估径未计键槽修正，继承的 PASS 不代表开槽后的工程安全或符合现行标准全部要求。用户须核对标准原文、载荷及适用模型，并对最终工程结果负责。
