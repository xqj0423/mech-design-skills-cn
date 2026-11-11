# mech-design-skills-cn

面向中文机械类学生（机械设计与制造等专业）的 Agent Skills 合集。目标是让 AI 助手在机械设计计算、出图和课程设计中**每个数都有出处、每步都能复算**，而不是凭记忆编数。

> 本仓库正在建设中（2026-11-12 夜间批量编写），完整说明稍后更新。

| Skill | 用途 | 状态 |
| --- | --- | --- |
| [gb-calc-report](gb-calc-report/) | 可复核的机械计算说明书：螺栓、平键、轴、齿轮、轴承校核，逐项给出公式、代入、单位、出处与 PASS/FAIL | 可用，测试通过 |
| [build123d-gb-drawing](build123d-gb-drawing/) | 把 STEP / build123d 零件出成第一角画法三视图（DXF + SVG），带图框、标题栏、总体尺寸 | 可用，测试通过 |
| [reducer-course-design](reducer-course-design/) | 减速器课程设计分阶段流程、运动与动力参数计算脚本、说明书结构与检查清单 | 可用，测试通过 |
| [gb-standard-parts](gb-standard-parts/) | 国标标准件可追溯数据 + build123d 模型：粗牙螺纹基本尺寸、平键剖面与长度系列、深沟球轴承 6205–6210 外形；螺栓/螺母/垫圈尺寸须用户按标准表填 CSV，绝不内置未核对数值 | 可用，测试通过 |
| [calc-to-part](calc-to-part/) | 计算结果直接驱动参数化零件：引用 gb-calc-report 的 `--json` 结果和标准件表生成阶梯轴 + 平键 STEP，键槽与键尺寸一致，附尺寸来源追溯表（含输入 SHA-256） | 可用，测试通过 |

许可证：MIT。所有工程结果须由使用者自行核对并负责。
