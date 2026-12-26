# mech-design-skills-cn

面向中文机械类学生（机械设计与制造等专业）的 Agent Skills 合集。相较于只处理单个机械元件的技能，本仓库补齐计算说明书、尺寸来源追踪、参数化零件和工程草图之间的文件衔接，帮助学生保留可复算、可追溯的设计过程。

**English summary.** A suite of six traceable mechanical design Agent Skills (`gb-calc-report`, `gb-fit-check`, `gb-standard-parts`, `calc-to-part`, `build123d-gb-drawing`, `reducer-course-design`) connecting verifiable engineering calculation reports, tolerance/fit checks, `build123d` parametric STEP generation with SHA-256 input traceability, and first-angle DXF/SVG engineering drawings.

每个技能采用标准目录格式：`SKILL.md` 含 `name`、`description` 的 YAML frontmatter，另按需提供 `scripts/`、`references/`、`examples/` 和 `tests/`。

## Try it · Verify the teaching example

Run from the repository root with Python 3.12. This calculation needs no AI service or CAD installation.

```bash
python gb-calc-report/scripts/calc_report.py gb-calc-report/examples/reducer_example.json -o report.md --json results.json
python -c "import hashlib,json,pathlib; p=pathlib.Path; d=json.loads(p('results.json').read_bytes()); print(d['input_sha256']==hashlib.sha256(p('gb-calc-report/examples/reducer_example.json').read_bytes()).hexdigest())"
```

Expect 8/8 numerical checks and `True` for input integrity. Review warnings before reusing the assumptions.

教学假设算例的数值通过不代表工程合规。Windows 跑完整测试时需将 Git Bash 的 bin 目录加入 PATH。跨盘输出时，calc-to-part 追溯单仅保留输入文件名及其哈希，核对时按哈希确认来源。

## 技能

| Skill | 用途 | 状态 |
| --- | --- | --- |
| [gb-calc-report](gb-calc-report/) | 可复核的机械计算说明书：螺栓、平键、轴、齿轮、轴承校核，逐项给出公式、代入、单位、出处与 PASS/FAIL | 可用，测试通过 |
| [build123d-gb-drawing](build123d-gb-drawing/) | 把 STEP / build123d 零件出成第一角画法三视图（DXF + SVG），带图框、标题栏、总体尺寸 | 可用，测试通过 |
| [reducer-course-design](reducer-course-design/) | 减速器课程设计分阶段流程、运动与动力参数计算脚本、说明书结构与检查清单 | 可用，测试通过 |
| [gb-standard-parts](gb-standard-parts/) | 国标标准件可追溯数据 + build123d 模型：粗牙螺纹基本尺寸、平键剖面与长度系列、深沟球轴承 6205–6210 外形；螺栓/螺母/垫圈 CSV 含非标准演示行，工程使用须按可靠资料替换 | 可用，测试通过 |
| [calc-to-part](calc-to-part/) | 计算结果直接驱动参数化零件：引用 gb-calc-report 的 `--json` 结果和标准件表生成阶梯轴及平键、简化直齿轮、轴承座 STEP，保留计算与查表来源，附尺寸来源追溯表（含输入 SHA-256） | 可用，测试通过 |
| [gb-fit-check](gb-fit-check/) | 孔轴公差与配合复算：极限尺寸、间隙/过盈/过渡判定、配合公差恒等检查；偏差须由用户按可靠资料提供（JSON 或 CSV），随附 CSV 仅有 DEMO 假设行，不内置 GB/T 1800 标准偏差表，不按 H7/k6 代号猜数 | 可用，测试通过 |

## 安装

按所用 Agent 的 skills 目录放置：把所需技能文件夹完整复制到例如 `~/.claude/skills/` 或 `~/.codex/skills/`，保留 `SKILL.md` 和附属目录。具体目录遵循所用 Agent 的配置。

单项计算、运动学或制图可独立使用；`calc-to-part` 会读取相邻 `gb-standard-parts/data/`，因此这两个技能须一起复制并保持同级目录。运行整条链时建议保留完整仓库，使用下述示例脚本。

## 依赖

- 脚本语言与标准库 API 要求 Python **3.11+**（校核脚本使用 `math.cbrt`）；完整链路及全部测试在 **Python 3.13** 环境验证，其他解释器与依赖组合未逐一验证。
- `gb-calc-report`、`reducer-course-design`、`gb-fit-check` 的运行脚本只需 Python 标准库。
- `calc-to-part` 和 `gb-standard-parts` 的 STEP 建模需 **build123d**，已测试版本 **0.13.0**；标准件只查表时不需要加载建模库。
- `build123d-gb-drawing` 需 **build123d 0.13.0** 和 **ezdxf**；全部测试另需 **pytest**。可通过根目录依赖文件一键安装：
  ```bash
  pip install -r requirements.txt
  ```

## 端到端用法

在仓库根目录、已具备上述依赖的环境运行：

```bash
bash examples/端到端_减速器高速轴/run.sh out/端到端_减速器高速轴
# 或指定已有解释器
PYTHON=python3.13 bash examples/端到端_减速器高速轴/run.sh out/端到端_减速器高速轴
```

以上命令自动创建 `out/端到端_减速器高速轴/` 并写入本次结果，同名文件会覆盖。详见 [端到端示例说明](examples/端到端_减速器高速轴/说明.md)；随仓库提供的 [示例产物](examples/端到端_减速器高速轴/out/) 位于另一目录，含运动学报告、校核 Markdown/JSON、轴与平键 STEP、尺寸追溯 JSON/表格、轴三视图 DXF/SVG。

运动学 CLI 的 `--calc-skeleton` 可生成校核输入骨架，填入各轴 P/n/T 并转换转矩单位；尺寸、许用值、出处及键型须按 `待填写` 清单补齐，删除该清单后再校核。以上命令将骨架保存为 `out/端到端_减速器高速轴/calc_skeleton.json`，后半段仍用独立的已填教学输入演示“校核 → 零件 → 出图”，两组载荷未自动同步，不能据此宣称完成同一减速器的全部设计。后半段引用完整精度尺寸，并保留输入及数据表的 SHA-256。

## 数据出处原则

每个工程数值须有数值、单位、可定位的出处和核对状态。标准数据应写标准号、年份及表/条款；教材数据应写书名、版次与章节。页码、表号、链接只在实际核对后填写；沿用数据中的定位缺口必须明确保留，不得编造。状态只用以下四种：

| 状态 | 含义 |
| --- | --- |
| 已核对（公开复现表） | 已对照公开复现表或摘录，仍不等于核对标准原文 |
| 未核对原文 | 尚未核对标准或教材原文，正式使用前须补核 |
| 用户输入 | 用户提供的任务书、图纸、试验或其他输入，保留原始来源 |
| 示例假设 | 仅用于演示的载荷、结构尺寸、许用值或其他假设，不是标准推荐值 |

优先沿用已有参数出处核对记录，如实保留证据限制；不因脚本运行成功或校核 PASS 提高核对状态。不确定的数值列为必需用户输入，不能凭记忆补值。报告显示值可舍入，后续计算和建模应使用完整精度 JSON。

逐项出处缺口、示例假设及已核对数据范围见 [需核实清单](docs/verification/需核实清单.md)。2026-11-12 白天对公开来源的实读结果、已更正项和仍须对照教材/标准原件的分组表见 [核对结果_2026-11-12.md](docs/verification/核对结果_2026-11-12.md)。清单中的状态字段未因本次核对整体升格；标准全文和教材原页仍须用户核对。

## 运行测试

在仓库根目录运行，覆盖六个技能及端到端集成测试：

```bash
python -m pytest -q
```

根目录 `pytest.ini` 使用 importlib 导入模式，避免不同技能中同名测试模块冲突。测试包含独立手算期望、无效输入拒绝、STEP 回读、计算文件哈希与 DXF 细点画线验证；`tests/test_doc_commands.py` 用手工维护的主要命令检查六个技能的退出码和输出文件。

受限环境可将临时目录放到仓库内并禁用缓存；集成测试自身也会在仓库内创建、清理临时目录：

```bash
mkdir -p .pytest-tmp
TMPDIR="$PWD/.pytest-tmp" PYTHONDONTWRITEBYTECODE=1 python -m pytest -p no:cacheprovider -q
rm -r .pytest-tmp
```

## 贡献与补充标准数据

补充标准数据时，在相应 CSV 或输入记录中添加数据行，并同时填写可定位的 `source` 和上述四种 `status` 之一。标准值必须有可核实依据，不能加入无法确认的数值；若原文待核但已有可核实的公开复现来源，应如实说明其证据范围。缺少可靠数据时先记录待补项或要求用户输入，不将假设值标成标准值。

保持输入验证集中在入口，补充与改动直接相关的手算和非法输入测试；更改公式、数据或几何后重新生成受影响的示例产物。请勿手工修补报告里的计算结果或 PASS/FAIL。

## 局限与免责声明

本仓库用于教学和设计辅助，模型与公式的适用范围以各技能说明为准。数值 PASS、名义几何模型和“国标风格工程草图”均不构成完整标准符合性或工程安全证明。自动图纸只有总体尺寸，制造前须补齐局部尺寸、公差、配合、粗糙度及技术要求；还须按工况补充疲劳、刚度、装配与制造检查。

- **gb-calc-report**：采用未核对原文的教材简式，不内置材料许用值或经验系数表；不覆盖螺栓组载荷分配、轴疲劳细节与刚度、完整齿轮标准评级、键剪切及轴承静强度和润滑污染修正，各项载荷不自动同步。
- **build123d-gb-drawing**：输出为国标风格工程草图，未按 GB/T 4458、GB/T 4457 等标准完成逐条合规验证；不自动生成局部尺寸、公差、粗糙度、剖视、螺纹表示、装配明细表或正式标准标题栏，也不自动选择最佳主视方向。
- **calc-to-part**：生成同轴实心阶梯轴及配套 A/B/C 平键、简化渐开线直齿轮（可带贯通轮毂槽）、教学轴承座；齿轮无齿根圆角、侧隙或鼓形修形，轴承座不是 GB 标准座。不覆盖配合公差、润滑槽、空心轴、偏置键槽、疲劳、刚度或装配干涉校核，扭转估径未计键槽修正，STEP 不含制造要求。
- **gb-standard-parts**：内置尺寸仅覆盖有限规格，公开复现表仍有年版或表号定位缺口；紧固件模板须替换演示值。模型无真实螺纹、标准公差及轴承内部结构，轴承环厚与间隙是假设，不做承载、寿命或制造合规判定；键长系列不保证任意截面与长度组合均适用。
- **reducer-course-design**：自动计算仅适用电动机经 V 带及单级/两级圆柱齿轮的定传动比单链路；不内置效率、电动机或材料数据库，不处理带滑动、启动瞬态、变载谱、热平衡及元件强度，完整设计仍需指导书及对应校核、制图流程。
- **gb-fit-check**：不内置 GB/T 1800.1/1800.2 偏差表，不按 H7/k6 代号推断数值，不提供配合选型建议或引用真实性鉴定；不覆盖几何公差、粗糙度和温度影响，也不替代轴承、键槽专用设计标准。

本仓库在 **OpenAI Codex** 的 AI 辅助下编写，并通过自动化测试检查计算及文件衔接。测试不能替代标准原文核对、教师指导或工程判断。学生应理解并复算结果，遵守学校 AI 使用与学术诚信要求；用户仍对数据、模型选择及最终工程结果负责。

## 许可证

[MIT](LICENSE)。
