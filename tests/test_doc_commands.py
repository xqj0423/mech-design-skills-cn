"""手工维护六个技能的主要文档命令；输出均写入 pytest 临时目录。"""

from pathlib import Path
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("skill", [
    "gb-calc-report", "build123d-gb-drawing", "calc-to-part",
    "gb-standard-parts", "reducer-course-design", "gb-fit-check",
])
def test_doc_commands(skill, tmp_path):
    # 与 SKILL.md 同目录运行，仅把输出路径改为 tmp_path。
    commands = {
        "gb-calc-report": [
            (["scripts/calc_report.py", "examples/reducer_example.json",
              "-o", str(tmp_path / "report.md"), "--json", str(tmp_path / "results.json")],
             ["report.md", "results.json"]),
        ],
        "build123d-gb-drawing": [
            (["scripts/gb_drawing.py", "examples/shaft.step", "-o", str(tmp_path / "零件"),
              "--sheet", "A4", "--name", "零件名", "--material", "待确认", "--drawing-no", "图号"],
             ["零件.dxf", "零件.svg"]),
        ],
        "calc-to-part": [
            (["../gb-calc-report/scripts/calc_report.py", "../gb-calc-report/examples/reducer_example.json",
              "-o", str(tmp_path / "reducer_calc_report.md"), "--json", str(tmp_path / "reducer_results.json")],
             ["reducer_calc_report.md", "reducer_results.json"]),
            (["scripts/calc_to_part.py", "examples/reducer_part.json",
              "--calc", str(tmp_path / "reducer_results.json"), "-o", str(tmp_path)],
             ["reducer_input_shaft.step", "reducer_input_shaft_key_1.step",
              "reducer_input_shaft.trace.json", "reducer_input_shaft_key_1.trace.json", "尺寸来源表.md"]),
            (["scripts/calc_to_part.py", "examples/reducer_pinion.json",
              "--calc", "examples/reducer_results.json", "-o", str(tmp_path / "pinion")],
             ["pinion/reducer_pinion.step", "pinion/reducer_pinion.trace.json", "pinion/尺寸来源表.md"]),
            (["scripts/calc_to_part.py", "examples/reducer_bearing_housing.json",
              "--calc", "examples/reducer_results.json", "-o", str(tmp_path / "bearing_housing")],
             ["bearing_housing/reducer_bearing_housing.step",
              "bearing_housing/reducer_bearing_housing.trace.json", "bearing_housing/尺寸来源表.md"]),
        ],
        "gb-standard-parts": [
            (["scripts/gbparts.py", "key", "--shaft-d", "38", "--length", "50", "--type", "A",
              "--step", str(tmp_path / "key_A_10x8x50.step")],
             ["key_A_10x8x50.step", "key_A_10x8x50.step.json"]),
            (["scripts/gbparts.py", "bearing", "6207", "--step", str(tmp_path / "6207.step")],
             ["6207.step", "6207.step.json"]),
        ],
        "reducer-course-design": [
            (["scripts/kinematics.py", "examples/single_stage_task.json",
              "-o", str(tmp_path / "kinematics.md"), "--json", str(tmp_path / "kinematics.json")],
             ["kinematics.md", "kinematics.json"]),
            (["scripts/kinematics.py", "examples/single_stage_task.json",
              "-o", str(tmp_path / "kinematics.md"), "--calc-skeleton", str(tmp_path / "calc-skeleton.json")],
             ["kinematics.md", "calc-skeleton.json"]),
        ],
        "gb-fit-check": [
            (["scripts/fit_check.py", "examples/fake_clearance.json",
              "-o", str(tmp_path / "report.md"), "--json", str(tmp_path / "result.json")],
             ["report.md", "result.json"]),
            (["scripts/fit_check.py", "lookup", "--csv", "data/user_deviations.csv",
              "--size", "30", "--hole", "DEMO", "--shaft", "DEMO",
              "-o", str(tmp_path / "lookup_report.md"), "--json", str(tmp_path / "lookup_result.json")],
             ["lookup_report.md", "lookup_result.json"]),
        ],
    }[skill]
    for args, outputs in commands:
        result = subprocess.run(
            [sys.executable, *args], cwd=ROOT / skill, capture_output=True, text=True,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        for output in outputs:
            assert (tmp_path / output).is_file(), output
