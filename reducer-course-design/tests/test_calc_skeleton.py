import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
KINEMATICS = ROOT / "reducer-course-design/scripts/kinematics.py"
CALC = ROOT / "gb-calc-report/scripts/calc_report.py"


@pytest.fixture
def skeleton(tmp_path):
    output = tmp_path / "skeleton.json"
    process = subprocess.run(
        [sys.executable, str(KINEMATICS),
         str(ROOT / "reducer-course-design/examples/single_stage_task.json"),
         "-o", str(tmp_path / "kinematics.md"), "--calc-skeleton", str(output)],
        capture_output=True, text=True,
    )
    assert process.returncode == 0, process.stderr
    return output, json.loads(output.read_text(encoding="utf-8"))


def test_skeleton_hand_calculation_and_placeholders(skeleton):
    _, data = skeleton
    # Pw=2500*1.4/1000=3.5 kW, eta=.96*.97*.99^3, Pd=3.5/eta.
    # P=[Pd, Pd*.96, 3.5/.99, 3.5]; n=[1440, 1440/3, 480/7.18, 480/7.18].
    # Convert N*m to N*mm: T=9550*1000*P/n=9.55e6*P/n.
    pd = 3.5 / (.96 * .97 * .99**3)
    powers = [pd, pd * .96, 3.5 / .99, 3.5]
    speeds = [1440, 480, 480 / 7.18, 480 / 7.18]
    assert len(data["checks"]) == 8
    pending = []
    for index, (p, n) in enumerate(zip(powers, speeds)):
        torsion, key = data["checks"][2 * index:2 * index + 2]
        assert torsion["type"] == "shaft_torsion_estimate"
        assert key["type"] == "key_flat"
        for check, field, value, unit in (
            (torsion, "P", p, "kW"), (torsion, "n", n, "r/min"),
            (key, "T", 9.55e6 * p / n, "N·mm"),
        ):
            record = check["inputs"][field]
            assert record["value"] == pytest.approx(value)
            assert record["unit"] == unit
            assert record["source"] == f"reducer-course-design 运动学计算：single_stage_task.json 第{index}轴"
            assert record["status"] == "示例假设"
        for offset, check, fields in (
            (0, torsion, {"tau_allow": "MPa", "d": "mm"}),
            (1, key, {"d": "mm", "b": "mm", "h": "mm", "L": "mm", "sigma_p_allow": "MPa"}),
        ):
            for field, unit in fields.items():
                assert check["inputs"][field] == {"value": None, "unit": unit, "source": "", "status": ""}
                pending.append(f"checks[{2 * index + offset}].inputs.{field}")
        assert key["key_type"] == ""
        pending.append(f"checks[{2 * index + 1}].key_type")
    assert data["待填写"] == pending


def test_calc_rejects_unfilled_skeleton(skeleton, tmp_path):
    path, data = skeleton
    report = tmp_path / "rejected.md"
    process = subprocess.run(
        [sys.executable, str(CALC), str(path), "-o", str(report)],
        capture_output=True, text=True,
    )
    assert process.returncode != 0
    assert "输入问题" in process.stderr
    assert "Traceback" not in process.stderr
    for field in data["待填写"]:
        assert field in process.stderr
    assert not report.exists()


@pytest.mark.parametrize("allowable,expected", [(10, "FAIL"), (20, "PASS")])
def test_filled_skeleton_hand_calculation(skeleton, tmp_path, allowable, expected):
    path, data = skeleton
    values = {"tau_allow": 40, "d": 30, "b": 8, "h": 8, "L": 48, "sigma_p_allow": allowable}
    for check in data["checks"]:
        if check["type"] == "key_flat":
            check["key_type"] = "A"
        for field, record in check["inputs"].items():
            if record["value"] is None:
                record.update(value=values[field], source="测试自行假设，非标准值", status="示例假设")
    del data["待填写"]
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    result_path = tmp_path / "results.json"
    process = subprocess.run(
        [sys.executable, str(CALC), str(path), "-o", str(tmp_path / "filled.md"),
         "--json", str(result_path)], capture_output=True, text=True,
    )
    assert process.returncode == 0, process.stderr
    results = json.loads(result_path.read_text(encoding="utf-8"))["results"]
    # Motor: T=9.55e6*[3.5/(.96*.97*.99^3)]/1440 N*mm.
    # A key: l=48-8=40, k=.5*8=4; sigma_p=2*T/(4*40*30)=T/2400.
    # sigma_p ~= 10.70 MPa: FAIL for 10 MPa, PASS for 20 MPa (test assumptions).
    torque = 9.55e6 * (3.5 / (.96 * .97 * .99**3)) / 1440
    assert results[1]["criteria"][0]["value"] == pytest.approx(torque / 2400)
    assert results[1]["status"] == expected
    # d_min=cbrt(T/(.2*40)); chosen motor-shaft d=30 mm exceeds this bound.
    assert results[0]["criteria"][0]["allowable"] == pytest.approx((torque / 8)**(1 / 3))
    assert results[0]["status"] == "PASS"


@pytest.mark.parametrize("input_status,export_status", [
    ("示例假设", "示例假设"), ("用户输入", "用户输入"),
    ("未核对原文", "用户输入"), ("已核对（公开复现表）", "用户输入"),
    ("mixed", "示例假设"),
])
def test_skeleton_status_rule(tmp_path, input_status, export_status):
    task = json.loads((ROOT / "reducer-course-design/examples/single_stage_task.json").read_text(encoding="utf-8"))
    pending = [task]
    while pending:
        item = pending.pop()
        if isinstance(item, dict):
            if "status" in item:
                item["status"] = "用户输入" if input_status == "mixed" else input_status
            pending.extend(item.values())
        elif isinstance(item, list):
            pending.extend(item)
    if input_status == "mixed":
        task["working"]["F"]["status"] = "示例假设"
    path = tmp_path / "task.json"
    path.write_text(json.dumps(task, ensure_ascii=False), encoding="utf-8")
    output = tmp_path / "skeleton.json"
    process = subprocess.run(
        [sys.executable, str(KINEMATICS), str(path), "-o", str(tmp_path / "kinematics.md"),
         "--calc-skeleton", str(output)], capture_output=True, text=True,
    )
    assert process.returncode == 0, process.stderr
    data = json.loads(output.read_text(encoding="utf-8"))
    assert {record["status"] for check in data["checks"] for record in check["inputs"].values()
            if record["value"] is not None} == {export_status}


def test_skeleton_requires_motor(tmp_path):
    task = json.loads((ROOT / "reducer-course-design/examples/single_stage_task.json").read_text(encoding="utf-8"))
    del task["motor"]
    path = tmp_path / "task.json"
    path.write_text(json.dumps(task), encoding="utf-8")
    output = tmp_path / "skeleton.json"
    process = subprocess.run(
        [sys.executable, str(KINEMATICS), str(path), "-o", str(tmp_path / "kinematics.md"),
         "--calc-skeleton", str(output)], capture_output=True, text=True,
    )
    assert process.returncode == 2
    assert "motor" in process.stderr
    assert not output.exists()
