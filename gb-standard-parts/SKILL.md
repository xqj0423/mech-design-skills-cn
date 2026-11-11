---
name: gb-standard-parts
description: 需要国标标准件尺寸或三维模型（螺纹、平键、深沟球轴承、螺栓螺母垫圈）且必须可追溯出处时使用。
---

# 可追溯国标标准件

用 [scripts/gbparts.py](scripts/gbparts.py) 查尺寸和生成 build123d 0.13.0 简化实体。尺寸单位统一为 mm；只查表时不需要导入 build123d。模型用于教学与装配布置，交付 STEP 时必须同时交付紧邻的 `.step.json` 追溯单。

## 数据政策

先阅读 [数据出处与限制](references/data-provenance.md)。内置表只取自本项目《参数出处表》中的已核对条目：八组公制粗牙配对及公开摘录公式、十三档平键截面、键长系列、六种轴承外形尺寸。螺纹结果由公式计算，不保存预计算小径。

`source` 和 `status` 随每行、每个尺寸保留。状态只允许：`已核对（公开复现表）`、`未核对原文`、`用户输入`、`示例假设`。其中“已核对”仅表示对照过公开复现表/摘录，不表示取得官方原文、验证公差或符合现行标准全部要求。粗牙配对沿用出处表 §1.1 已核对条目的列值，GB/T 193 年版和表号未独立核对；轴承 GB/T 276 年版未重核。

螺栓头、螺母、垫圈尺寸没有内置标准值。`data/user_hex_bolt.csv`、`user_hex_nut.csv`、`user_washer.csv` 各含一行标为“示例假设，非标准值”的演示输入，必须替换后才可用于实际工程。脚本拒绝空来源、未知状态、非正数和不成立的基本几何关系，但不能验证用户声称的出处真实性。

## 工作流程

1. 用 CLI 查询规格，读取尺寸的来源和状态，检查覆盖范围、边界与简化说明。
2. 缺少规格或尺寸时，请用户提供标准表/照片，包含标准号、年份和表题/条款。按模板填写 `data/user_*.csv`，保留可定位的 `source`，如实填写 `status`。不根据相邻尺寸插值或凭经验补值。新增平键/轴承档位需核对后扩充相应表，本 CLI 没有通用用户平键/轴承表选项。
3. 根据实际要求指定长度和键型，生成 STEP。若键长不在系列内，程序只建议不小于请求值的最近档；得到用户确认后重跑，不自动采用建议值。键型圆头采用理想半圆，不添加未给定的倒角。
4. 随模型报告全部尺寸及来源、状态、简化假设，附上追溯单。不要把混有“示例假设”或“未核对原文”的模型标为完整国标产品。

## 命令

以下从本技能目录执行，`PY` 指向含 build123d 0.13.0 的 Python：

```bash
PY=python  # 需已安装 build123d（测试版本 0.13.0）
mkdir -p out
"$PY" scripts/gbparts.py thread M16
"$PY" scripts/gbparts.py key --shaft-d 38
"$PY" scripts/gbparts.py key --shaft-d 38 --length 50 --type A --step out/key_A_10x8x50.step
"$PY" scripts/gbparts.py bearing 6207 --step out/6207.step
"$PY" scripts/gbparts.py bolt --csv data/user_hex_bolt.csv --size M12 --length 50 --step out/示例假设_bolt_M12_L50.step
"$PY" scripts/gbparts.py nut --csv data/user_hex_nut.csv --size M12 --step out/示例假设_nut.step
"$PY" scripts/gbparts.py washer --csv data/user_washer.csv --size M12 --step out/示例假设_washer.step
```

输出父目录须先创建；每个 STEP 旁另写同名 `.step.json`（如 `out/6207.step.json`），同名文件会覆盖。`key --type` 可取 A（两端圆头）、B（方头）、C（一端圆头），默认 A。不指定 `--length` 时仅查截面；生成 STEP 必须指定长度。螺栓 `--length` 为头下长度，总高再加头高 k。螺母使用 CSV 的 d 建简化光孔，螺栓杆径也仅采用 CSV 的 d；规格名不会推导缺失尺寸。

显式指定螺距 CSV 的可运行示例（仍在本技能目录）：

```bash
"$PY" scripts/gbparts.py thread M16 --csv data/thread_coarse.csv
```

要覆盖螺距表，先自行建立用户 CSV，再替换 `--csv` 路径；仓库不提供 `data/user_thread.csv`。列为 `size,pitch,source,status`，结果保留该输入的出处/状态。GB/T 196—2025 删除 d1，输出 D1（内螺纹小径）与 d3（外螺纹设计牙型小径），两者不可混用。

库入口为 `thread()`、`key()`、`bearing()`、`user_part()`，返回 `Part`；`part.dimensions[name]` 的 `Dimension` 含 `.value/.source/.status/.formula`，螺纹公式另有 `.formula_status`，计算结果保留输入状态。`Part.source/status` 按尺寸名汇总。`load_records()` 校验外部 CSV 并返回带 `.source/.status` 的 `DataRecord`。将这些入口产生的 `Part` 交给 `generate_step(part, path)`；不要手工构造绕过输入校验的 `Part`。

## 红线

- 不猜测标准表号、年版、尺寸、圆角半径和公差；来源缺失就索取用户资料。
- 不把额定动/静载荷 Cr/C0r 当作 GB/T 276 外形标准数据；承载与寿命需制造商资料。
- 轴承仅有内外两个分离的环，其环厚与间隙为“示例假设”；没有滚珠与滚道。
- 不生成真实螺纹牙型；不校核配合、强度、键槽、紧固件性能等级或加工可行性。不要补入倒角和圆角的默认标准值。

## 验证

从仓库根目录执行（临时文件夹放在可写工作目录）：

```bash
mkdir -p .gbparts-tmp
TMPDIR="$PWD/.gbparts-tmp" python -m pytest -p no:cacheprovider -q gb-standard-parts/tests/test_gbparts.py
rm -rf .gbparts-tmp
```

测试包括手算基本尺寸、区间边界、键长建议、STEP 回读体积、包围盒和无效输入拒绝。

## 局限与免责声明

覆盖范围有限，公开复现表及摘录不替代标准原文；本次不在线确认标准现行状态。未提供标准公差、倒角、圆角、真实螺纹、轴承内部结构、热处理、材料与性能等级。键长系列不代表任意键截面都允许采用系列内任一长度。本技能不做工程选型、承载、寿命或制造合规判定。用户仍须核对原始标准、制造商资料及实际工况，并对工程结果负责。
