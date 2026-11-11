import copy
import importlib.util
import json
import math
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("kinematics", ROOT / "scripts/kinematics.py")
kinematics = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(kinematics)


@pytest.fixture
def single():
    return json.loads((ROOT / "examples/single_stage_task.json").read_text(encoding="utf-8"))


@pytest.fixture
def two():
    return json.loads((ROOT / "examples/two_stage_task.json").read_text(encoding="utf-8"))


def test_single_stage_hand_calculation(single):
    result = kinematics.calculate(kinematics.validate(single))
    # Pw=2500*1.4/1000=3.5; nw=60000*1.4/(pi*400)=210/pi.
    # eta=.96*(.97*.99^2)*.99; Pd=3.5/eta; i=1440/(210/pi).
    eta = .96 * .97 * .99**3
    pd = 3.5 / eta
    assert result["Pw"] == pytest.approx(3.5)
    assert result["nw"] == pytest.approx(210 / math.pi)
    assert result["eta"] == pytest.approx(eta)
    assert result["Pd"] == pytest.approx(pd)
    assert result["i"] == pytest.approx(1440 * math.pi / 210)
    # min= nw*2*3; max= nw*4*8; last=(1440*pi/210)/3.
    assert result["motor_speed_range"] == pytest.approx([1260 / math.pi, 6720 / math.pi])
    assert result["ratios"] == pytest.approx([3, 480 * math.pi / 210])
    assert result["link_efficiencies"] == pytest.approx([.96, .97 * .99**2, .99])
    # Rounded ratios 3 and 7.18 => total=21.54; motor/I/II/work speeds below.
    # P rows: Pd, Pd*.96, Pd*.96*.97*.99^2=3.5/.99, 3.5.
    expected_n = [1440, 480, 480 / 7.18, 480 / 7.18]
    expected_p = [pd, pd * .96, 3.5 / .99, 3.5]
    for shaft, n, p in zip(result["shafts"], expected_n, expected_p):
        assert shaft["n"] == pytest.approx(n)
        assert shaft["P"] == pytest.approx(p)
        # Each hand-derived n/P pair gives T=9550*P/n in N*m.
        assert shaft["T"] == pytest.approx(9550 * p / n)
    # Ratio error=(21.54/(1440*pi/210)-1)*100; speed error is reciprocal.
    assert result["used_total_ratio"] == pytest.approx(21.54)
    assert result["ratio_error_percent"] == pytest.approx((21.54 * 210 / (1440 * math.pi) - 1) * 100)
    assert result["speed_error_percent"] == pytest.approx((1440 * math.pi / (210 * 21.54) - 1) * 100)
    assert all(c["pass"] for c in result["checks"])


def test_two_stage_hand_calculation(two):
    result = kinematics.calculate(kinematics.validate(two))
    # Pw=955*60/9550=6, nw=60, eta=.95*.96*.97*.99, Pd=6/eta.
    # i=1440/60=24; assigned ratios 2,3 => last=24/(2*3)=4.
    pd = 6 / (.95 * .96 * .97 * .99)
    assert result["Pw"] == pytest.approx(6)
    assert result["nw"] == pytest.approx(60)
    assert result["eta"] == pytest.approx(.95 * .96 * .97 * .99)
    assert result["Pd"] == pytest.approx(pd)
    assert result["i"] == pytest.approx(24)
    assert result["ratios"] == pytest.approx([2, 3, 4])
    # Range endpoints: 60*1*2*2=240; 60*3*5*5=4500.
    assert result["motor_speed_range"] == pytest.approx([240, 4500])
    # Adopted last ratio=4.05, so total=2*3*4.05=24.3, error=1.25%.
    assert result["used_total_ratio"] == pytest.approx(24.3)
    assert result["ratio_error_percent"] == pytest.approx(1.25)
    assert result["speed_error_percent"] == pytest.approx((24 / 24.3 - 1) * 100)
    # n=1440,720,240,240/4.05,240/4.05. Powers remove successive efficiencies.
    expected_n = [1440, 720, 240, 240 / 4.05, 240 / 4.05]
    expected_p = [pd, 6 / (.96 * .97 * .99), 6 / (.97 * .99), 6 / .99, 6]
    for shaft, n, p in zip(result["shafts"], expected_n, expected_p):
        assert shaft["n"] == pytest.approx(n)
        assert shaft["P"] == pytest.approx(p)
        assert shaft["T"] == pytest.approx(9550 * p / n)
    assert all(c["pass"] for c in result["checks"])


def test_without_rounding_uses_exact_target(single):
    del single["stages"][-1]["rounded_ratio"]
    result = kinematics.calculate(kinematics.validate(single))
    # Exact last ratio closes n to 210/pi and P to 3.5, T=9550*3.5/(210/pi).
    assert result["shafts"][-1]["n"] == pytest.approx(210 / math.pi)
    assert result["shafts"][-1]["T"] == pytest.approx(9550 * 3.5 * math.pi / 210)
    assert result["ratio_error_percent"] == pytest.approx(0, abs=1e-12)


def test_motor_power_fail(single):
    single["motor"]["Ped"]["value"] = 3
    result = kinematics.calculate(kinematics.validate(single))
    # eta<1 so Pd>Pw=3.5>Ped=3: first check must FAIL.
    assert result["checks"][0]["pass"] is False
    assert "FAIL：电动机额定功率" in kinematics.render(single, result)


def test_rounded_ratio_and_range_fail(two):
    two["stages"][-1]["rounded_ratio"]["value"] = 6
    result = kinematics.calculate(kinematics.validate(two))
    # Adopted total=2*3*6=36 versus 24 => 50%, outside tolerance 2%; 6>range max5.
    assert result["ratio_error_percent"] == pytest.approx(50)
    assert result["checks"][-1]["pass"] is False
    assert result["checks"][-2]["pass"] is False


def test_motor_speed_outside_range(two):
    two["motor"]["nm"]["value"] = 4800
    result = kinematics.calculate(kinematics.validate(two))
    # Upper speed=60*3*5*5=4500 < 4800; final ratio=(4800/60)/(2*3)=40/3>5.
    assert result["ratios"][-1] == pytest.approx(40 / 3)
    assert result["checks"][1]["pass"] is False


def test_preselection(single):
    del single["motor"]
    del single["stages"][0]["ratio"]
    result = kinematics.calculate(kinematics.validate(single))
    # Same working demand and efficiency chain before motor selection.
    assert result["Pd"] == pytest.approx(3.5 / (.96 * .97 * .99**3))
    assert result["shafts"] == []
    assert "尚无 PASS/FAIL 结论" in kinematics.render(single, result)


@pytest.mark.parametrize("field,value", [("eta", 1.01), ("eta", 0), ("eta", -.5), ("count", 0), ("count", 1.5)])
def test_bad_efficiency(single, field, value):
    single["stages"][0]["efficiencies"][0][field] = value
    with pytest.raises(ValueError):
        kinematics.validate(single)


@pytest.mark.parametrize("case", ["source", "negative_force", "range", "status", "nonfinite", "missing_ratio", "last_ratio", "bad_motor", "terminal_ratio", "working", "negative_tolerance"])
def test_invalid_input(single, case):
    task = copy.deepcopy(single)
    if case == "source":
        del task["working"]["F"]["source"]
    elif case == "negative_force":
        task["working"]["F"]["value"] = -1
    elif case == "range":
        task["stages"][0]["ratio_range"]["min"] = 5
    elif case == "status":
        task["motor"]["Ped"]["status"] = "已验证"
    elif case == "nonfinite":
        task["working"]["v"]["value"] = float("nan")
    elif case == "missing_ratio":
        del task["stages"][0]["ratio"]
    elif case == "last_ratio":
        task["stages"][-1]["ratio"] = task["stages"][0]["ratio"]
    elif case == "bad_motor":
        del task["motor"]["nm"]
    elif case == "terminal_ratio":
        task["terminal"]["ratio"] = 1
    elif case == "working":
        del task["working"]["D"]
    else:
        task["ratio_tolerance_percent"]["value"] = -1
    with pytest.raises(ValueError):
        kinematics.validate(task)


def test_cli_reports_and_exit_codes(single, tmp_path):
    task_path = tmp_path / "task.json"
    output = tmp_path / "report.md"
    result_path = tmp_path / "result.json"
    command = [sys.executable, str(ROOT / "scripts/kinematics.py"), str(task_path), "-o", str(output), "--json", str(result_path)]
    for power, code in [(4, 0), (3, 1)]:
        single["motor"]["Ped"]["value"] = power
        task_path.write_text(json.dumps(single, ensure_ascii=False), encoding="utf-8")
        process = subprocess.run(command, capture_output=True, text=True)
        assert process.returncode == code, process.stderr
        exported = json.loads(result_path.read_text(encoding="utf-8"))
        # Working demand is 2500*1.4/1000=3.5 independently of selected rating.
        assert exported["results"]["Pw"] == pytest.approx(3.5)
        assert exported["inputs"]["working"]["F"]["status"] == "示例假设"
        report = output.read_text(encoding="utf-8")
        assert "按电动机所需功率 Pd" in report
        assert "## 待核实数据" in report
        assert "任务.working.F" in report
    del single["working"]["F"]["source"]
    task_path.write_text(json.dumps(single), encoding="utf-8")
    process = subprocess.run(command, capture_output=True, text=True)
    assert process.returncode == 2
    assert "source" in process.stderr
