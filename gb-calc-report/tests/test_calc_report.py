"""预期值由测试内手算得到；不借助待测函数生成预期值。"""

import copy
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "calc_report.py"
SPEC = importlib.util.spec_from_file_location("calc_report", SCRIPT)
calc = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(calc)

CASES = {
    "bolt_tight_axial": {
        "F": (1000, "N"), "F1": (1000, "N"), "chi": (0.25, "1"),
        "As": (100, "mm²"), "sigma_s": (520, "MPa"), "S": (2, "1")},
    "bolt_shear": {
        "F": (1000, "N"), "m": (2, "1"), "d0": (10, "mm"),
        "delta_min": (5, "mm"), "tau_allow": (20, "MPa"), "sigma_p_allow": (40, "MPa")},
    "key_flat": {
        "T": (40000, "N·mm"), "b": (10, "mm"), "h": (8, "mm"),
        "L": (50, "mm"), "d": (20, "mm"), "sigma_p_allow": (50, "MPa")},
    "shaft_torsion_estimate": {
        "P": (1, "kW"), "n": (1000, "r/min"), "tau_allow": (47.75, "MPa"), "d": (20, "mm")},
    "shaft_bending_torsion": {
        "M": (3000, "N·mm"), "T": (4000, "N·mm"), "alpha": (1, "1"),
        "d": (10, "mm"), "sigma_allow": (100, "MPa")},
    "gear_contact": {
        "ZE": (100, "MPa^0.5"), "ZH": (1, "1"), "Zeps": (1, "1"), "K": (1, "1"),
        "T1": (1000, "N·mm"), "b": (10, "mm"), "d1": (10, "mm"), "u": (1, "1"),
        "sigma_H_allow": (400, "MPa")},
    "gear_bending": {
        "K": (1, "1"), "T1": (1000, "N·mm"), "b": (10, "mm"), "d1": (10, "mm"),
        "m": (2, "mm"), "YFa": (2, "1"), "YSa": (1.5, "1"), "Yeps": (0.5, "1"),
        "sigma_F_allow": (30, "MPa")},
    "bearing_life": {
        "fp": (1, "1"), "X": (1, "1"), "Y": (0, "1"), "Fr": (1000, "N"),
        "Fa": (0, "N"), "C": (2000, "N"), "n": (1000, "r/min"), "Lh": (100, "h")},
}
MODEL = {"key_flat": {"key_type": "A"}, "gear_contact": {"mesh": "external"},
         "gear_bending": {"gear_type": "spur"}, "bearing_life": {"bearing_type": "ball"}}


@pytest.fixture
def document():
    def make(kind):
        inputs = {key: {"value": value, "unit": unit, "source": "测试手算假设，非标准值", "status": "示例假设"}
                  for key, (value, unit) in CASES[kind].items()}
        return {"title": "手算校核", "checks": [dict(id="c1", name="手算", type=kind,
                                                    inputs=inputs, **MODEL.get(kind, {}))]}
    return make


# 紧栓：F0=1000+(1−.25)×1000=1750；F2=1750+.25×1000=2000；
# σca=1.3×2000/100=26；[σ]=520/2=260；利用率=.1。
# 剪切：1000/(2×π×10²/4)=20/π；挤压：1000/(10×5)=20；利用率1/π、.5。
# 平键：k=.5×8=4，l=50−10=40；σp=2×40000/(4×40×20)=25；利用率=.5。
# 估径：9.55e6/(.2×47.75×1000)=1000；∛1000=10；选径20，利用率=10/20=.5。
# 弯扭：√(3000²+4000²)=5000；σca=5000/(.1×10³)=50；利用率=.5。
# 接触：100×√(2×1×1000/(10×10²)×(1+1)/1)=100×√4=200；利用率=.5。
# 齿根：2×1000/(10×10×2)×2×1.5×.5=15；利用率=.5。
# 寿命：P=1×(1×1000+0×0)=1000；L=1e6/(60×1000)×(2000/1000)³=400/3；利用率=.75。
@pytest.mark.parametrize("kind,values,limits,ratios", [
    ("bolt_tight_axial", [26, 1000], [260, 0], [0.1, None]),
    ("bolt_shear", [20 / math.pi, 20], [20, 40], [1 / math.pi, 0.5]),
    ("key_flat", [25], [50], [0.5]),
    ("shaft_torsion_estimate", [20], [10], [0.5]),
    ("shaft_bending_torsion", [50], [100], [0.5]),
    ("gear_contact", [200], [400], [0.5]),
    ("gear_bending", [15], [30], [0.5]),
    ("bearing_life", [400 / 3], [100], [0.75]),
])
def test_hand_calculated_pass(document, kind, values, limits, ratios):
    result = calc.calculate(calc.validate(document(kind)))[0]
    assert result["status"] == "PASS"
    assert result["formula_status"] == "未核对原文"
    for row, value, limit, ratio in zip(result["criteria"], values, limits, ratios, strict=True):
        assert row["value"] == pytest.approx(value)
        assert row["allowable"] == pytest.approx(limit)
        assert row["ratio"] == (None if ratio is None else pytest.approx(ratio))
        assert row["status"] == "PASS"


# 沿用上列手算：降低应力许用值/选用轴径，或提高要求寿命，必定越限。
@pytest.mark.parametrize("kind,key,value", [
    ("bolt_tight_axial", "sigma_s", 26),  # 26 > 26/2=13
    ("bolt_shear", "tau_allow", 1),  # 20/π > 1
    ("bolt_shear", "sigma_p_allow", 10),  # 20 > 10
    ("key_flat", "sigma_p_allow", 12.5),  # 25 > 12.5
    ("shaft_torsion_estimate", "d", 5),  # 5 < 10
    ("shaft_bending_torsion", "sigma_allow", 25),  # 50 > 25
    ("gear_contact", "sigma_H_allow", 100),  # 200 > 100
    ("gear_bending", "sigma_F_allow", 7.5),  # 15 > 7.5
    ("bearing_life", "Lh", 200),  # 400/3 < 200
])
def test_fail_each_criterion(document, kind, key, value):
    data = document(kind)
    data["checks"][0]["inputs"][key]["value"] = value
    result = calc.calculate(calc.validate(data))[0]
    assert result["status"] == "FAIL"
    assert any(row["status"] == "FAIL" for row in result["criteria"])


def test_tight_bolt_preload_and_diameter(document):
    data = document("bolt_tight_axial")
    inputs = data["checks"][0]["inputs"]
    inputs["F0"] = dict(inputs.pop("F1"), value=1750)
    inputs["d1"] = dict(inputs.pop("As"), value=10, unit="mm")
    result = calc.calculate(calc.validate(data))[0]
    # F1=1750−.75×1000=1000；F2=2000；A=25π；σca=2600/(25π)=104/π。
    assert result["criteria"][0]["value"] == pytest.approx(104 / math.pi)
    assert result["criteria"][1]["value"] == 1000
    assert result["steps"][1]["value"] == 2000
    assert result["steps"][2]["value"] == pytest.approx(25 * math.pi)
    report = calc.render(data, [result], "abc")
    assert "1.3×2000/78.54 = 33.1 MPa" in report


@pytest.mark.parametrize("f0,residual", [(500, -250), (750, 0)])
def test_joint_separation_is_fail_even_with_low_stress(document, f0, residual):
    data = document("bolt_tight_axial")
    inputs = data["checks"][0]["inputs"]
    inputs["F0"] = dict(inputs.pop("F1"), value=f0)
    result = calc.calculate(calc.validate(data))[0]
    # F1=F0−(1−.25)×1000=F0−750；500→−250，750→0；严格要求>0。
    assert result["criteria"][1]["value"] == residual
    assert result["criteria"][0]["status"] == "PASS"
    assert result["status"] == "FAIL"
    assert any("接合面分离" in warning for warning in result["warnings"])


@pytest.mark.parametrize("key_type,length,pressure", [("A", 40, 25), ("B", 50, 20), ("C", 45, 200 / 9)])
def test_key_lengths(document, key_type, length, pressure):
    data = document("key_flat")
    data["checks"][0]["key_type"] = key_type
    result = calc.calculate(calc.validate(data))[0]
    # l 分别50−10=40、50、50−10/2=45；k=4；σp=80000/(4×l×20)=1000/l。
    assert result["steps"][0]["value"] == length
    assert result["steps"][1]["value"] == 4
    assert result["criteria"][0]["value"] == pytest.approx(pressure)


def test_internal_gear_contact(document):
    data = document("gear_contact")
    data["checks"][0]["mesh"] = "internal"
    data["checks"][0]["inputs"]["u"]["value"] = 2
    result = calc.calculate(calc.validate(data))[0]
    # 100×√(2×1000/(10×10²)×(2−1)/2)=100×√1=100；利用率=.25。
    assert result["criteria"][0]["value"] == 100
    assert result["criteria"][0]["ratio"] == 0.25
    assert "u−1" in result["steps"][0]["formula"]


def test_helical_gear_bending(document):
    data = document("gear_bending")
    data["checks"][0]["gear_type"] = "helical"
    data["checks"][0]["inputs"]["Ybeta"] = dict(value=0.8, unit="1", source="测试假设", status="示例假设")
    result = calc.calculate(calc.validate(data))[0]
    # 直齿手算15，再乘Yβ=.8，得12 MPa；利用率12/30=.4。
    assert result["criteria"][0]["value"] == pytest.approx(12)
    assert result["criteria"][0]["ratio"] == pytest.approx(0.4)


def test_roller_life_and_combined_load(document):
    data = document("bearing_life")
    check = data["checks"][0]
    check["bearing_type"] = "roller"
    for key, value in {"fp": 2, "X": 0.5, "Y": 2, "Fa": 250}.items():
        check["inputs"][key]["value"] = value
    check["inputs"]["C"]["value"] = 4000
    result = calc.calculate(calc.validate(data))[0]
    # P=2×(.5×1000+2×250)=2000；C/P=2；L=(50/3)×2^(10/3)。
    expected = (50 / 3) * 2 ** (10 / 3)
    assert result["steps"][0]["value"] == pytest.approx(10 / 3)
    assert result["steps"][1]["value"] == 2000
    assert result["criteria"][0]["value"] == pytest.approx(expected)
    assert result["criteria"][0]["ratio"] == pytest.approx(100 / expected)


def test_equal_limit_passes(document):
    data = document("key_flat")
    data["checks"][0]["inputs"]["sigma_p_allow"]["value"] = 25
    result = calc.calculate(calc.validate(data))[0]
    # σp=2×40000/(4×40×20)=25，等于许用值25，应通过。
    assert result["status"] == "PASS"
    assert result["criteria"][0]["ratio"] == 1


@pytest.mark.parametrize("field,value,problem", [
    ("unit", "kN", ".unit"), ("unit", None, ".unit"),
    ("source", "", ".source"), ("source", "   ", ".source"),
    ("status", "已核对", ".status"), ("status", [], ".status"),
    ("value", -1, "大于零"), ("value", 0, "大于零"),
    ("value", True, "有限数值"), ("value", "1000", "有限数值"),
    ("value", float("nan"), "有限数值"), ("value", float("inf"), "有限数值"),
])
def test_bad_records_rejected(document, field, value, problem):
    data = document("bolt_shear")
    data["checks"][0]["inputs"]["F"][field] = value
    with pytest.raises(ValueError, match=problem):
        calc.validate(data)


@pytest.mark.parametrize("field", ["source", "unit", "status", "value"])
def test_missing_record_fields(document, field):
    data = document("bolt_shear")
    del data["checks"][0]["inputs"]["F"][field]
    with pytest.raises(ValueError, match=field):
        calc.validate(data)


@pytest.mark.parametrize("kind,key,bad,problem", [
    ("bolt_shear", "m", 1.5, "正整数"),
    ("bolt_tight_axial", "chi", 1, "chi"),
    ("bolt_tight_axial", "S", 0.5, "S"),
    ("key_flat", "L", 10, "工作长度"),
    ("gear_contact", "u", 0.5, "inputs.u"),
    ("bearing_life", "Y", -1, "非负"),
    ("bearing_life", "Fr", 0, "当量动载荷"),
])
def test_formula_domains(document, kind, key, bad, problem):
    data = document(kind)
    data["checks"][0]["inputs"][key]["value"] = bad
    with pytest.raises(ValueError, match=problem):
        calc.validate(data)


@pytest.mark.parametrize("pair", [("F0", "F1"), ("As", "d1")])
def test_axial_exclusive_inputs(document, pair):
    data = document("bolt_tight_axial")
    inputs = data["checks"][0]["inputs"]
    inputs[pair[0]] = dict(value=100, unit="N" if pair[0] == "F0" else "mm²", source="测试假设", status="示例假设")
    inputs[pair[1]] = dict(value=10, unit="N" if pair[1] == "F1" else "mm", source="测试假设", status="示例假设")
    with pytest.raises(ValueError, match="必须且只能"):
        calc.validate(data)
    for key in pair:
        del inputs[key]
    with pytest.raises(ValueError, match="必须且只能"):
        calc.validate(data)


@pytest.mark.parametrize("kind,field,value", [
    ("key_flat", "key_type", []), ("key_flat", "key_type", "D"),
    ("gear_contact", "mesh", None), ("gear_bending", "gear_type", "other"),
    ("bearing_life", "bearing_type", "other"),
])
def test_model_choices(document, kind, field, value):
    data = document(kind)
    data["checks"][0][field] = value
    with pytest.raises(ValueError, match=field):
        calc.validate(data)


def test_helical_requires_factor_and_spur_rejects_it(document):
    data = document("gear_bending")
    check = data["checks"][0]
    check["gear_type"] = "helical"
    with pytest.raises(ValueError, match="Ybeta 缺失"):
        calc.validate(data)
    check["gear_type"] = "spur"
    check["inputs"]["Ybeta"] = dict(value=0.8, unit="1", source="测试假设", status="示例假设")
    with pytest.raises(ValueError, match="Ybeta 不支持"):
        calc.validate(data)


@pytest.mark.parametrize("data", [[], {}, {"title": "标题", "checks": []},
    {"title": "标题", "checks": [None]},
    {"title": "标题", "checks": [{"type": "unknown"}]},
    {"title": "标题", "checks": [{"type": []}]}])
def test_bad_structure(data):
    with pytest.raises(ValueError):
        calc.validate(data)


def test_duplicate_ids_and_unknown_inputs(document):
    data = document("bolt_shear")
    data["checks"].append(copy.deepcopy(data["checks"][0]))
    data["checks"][0]["inputs"]["typo"] = dict(value=1, unit="1", source="测试", status="用户输入")
    with pytest.raises(ValueError) as error:
        calc.validate(data)
    assert "id 重复" in str(error.value)
    assert "typo 不支持" in str(error.value)


def test_report_traces_formulas_sources_and_criteria(document):
    data = document("bolt_shear")
    check = data["checks"][0]
    check["inputs"]["F"]["source"] = "任务书|附件\n第二行"
    check["inputs"]["d0"]["status"] = "已核对（公开复现表）"
    results = calc.calculate(calc.validate(data))
    report = calc.render(data, results, "abc")
    for item in results[0]["steps"]:
        assert item["formula"] in report
        assert item["substitution"] in report
    assert "任务书&#124;附件<br>第二行" in report
    checklist = report.split("## 数据来源核对清单")[1]
    for key in ("F", "m", "delta_min", "tau_allow", "sigma_p_allow"):
        assert f"| c1 | {key} |" in checklist
    assert "| c1 | d0 |" not in checklist
    assert "结论：全部通过" in report
    assert "生成日期" not in report
    assert "2026-11-12" in calc.render(data, results, "abc", "2026-11-12")


def test_report_display_precision_and_original_inputs(document):
    data = document("key_flat")
    inputs = data["checks"][0]["inputs"]
    inputs["T"]["value"] = 40000.123456789
    inputs["sigma_p_allow"]["value"] = 50.123456789
    inputs["b"]["value"] = 10.0
    results = calc.calculate(calc.validate(data))
    # k=4，l=40；σp=2×40000.123456789/(4×40×20)=40000.123456789/1600。
    expected = 40000.123456789 / 1600
    assert results[0]["criteria"][0]["value"] == pytest.approx(expected, rel=1e-14)
    report = calc.render(data, results, "abc")
    assert "| T | 传递转矩 | 40000.123456789 |" in report
    assert "| c1 | T | 40000.123456789 |" in report
    assert "| b | 键宽 | 10 |" in report
    assert "| c1 | b | 10 |" in report
    assert "代入：2×(4e+04/1000)×1000/(4×40×20) = 25 MPa" in report
    assert "| 25 MPa | &lt;= 50.12 MPa | 0.499 | PASS |" in report
    assert "判据：σp = 25 MPa <= 50.12 MPa；利用率 0.499；PASS。" in report
    assert "4 位有效数字" in report
    assert "利用率保留 3 位小数" in report


@pytest.mark.parametrize("torque,status", [(39999.9, "PASS"), (40000.1, "FAIL")])
def test_report_rounding_does_not_change_decisions(document, torque, status):
    data = document("key_flat")
    inputs = data["checks"][0]["inputs"]
    inputs["T"]["value"] = torque
    inputs["sigma_p_allow"]["value"] = 25
    results = calc.calculate(calc.validate(data))
    # σp=2T/(4×40×20)=T/1600，利用率=T/40000；两侧均显示25和1.000。
    row = results[0]["criteria"][0]
    assert row["value"] == pytest.approx(torque / 1600, rel=1e-14)
    assert row["ratio"] == pytest.approx(torque / 40000, rel=1e-14)
    assert row["status"] == status
    report = calc.render(data, results, "abc")
    assert f"| 25 MPa | &lt;= 25 MPa | 1.000 | {status} |" in report
    assert f"判据：σp = 25 MPa <= 25 MPa；利用率 1.000；{status}。" in report


def test_cli_errors_are_aggregated_and_output_absent(document, tmp_path):
    data = document("bolt_shear")
    inputs = data["checks"][0]["inputs"]
    inputs["F"]["unit"] = "kN"
    del inputs["d0"]["source"]
    inputs["delta_min"]["value"] = -1
    path, output = tmp_path / "input.json", tmp_path / "report.md"
    path.write_text(json.dumps(data), encoding="utf-8")
    run = subprocess.run([sys.executable, str(SCRIPT), str(path), "-o", str(output)], capture_output=True, text=True)
    assert run.returncode == 2
    assert all(problem in run.stderr for problem in ("F.unit", "d0.source", "delta_min.value"))
    assert not output.exists()


def test_cli_fail_report_and_invalid_json(document, tmp_path):
    data = document("key_flat")
    data["checks"][0]["inputs"]["sigma_p_allow"]["value"] = 10
    path, output = tmp_path / "input.json", tmp_path / "report.md"
    path.write_text(json.dumps(data), encoding="utf-8")
    run = subprocess.run([sys.executable, str(SCRIPT), str(path), "-o", str(output)], capture_output=True, text=True)
    assert run.returncode == 0
    assert "结论：未通过：c1" in output.read_text(encoding="utf-8")
    path.write_text("{", encoding="utf-8")
    run = subprocess.run([sys.executable, str(SCRIPT), str(path), "-o", str(output)], capture_output=True, text=True)
    assert run.returncode == 2
    assert "错误" in run.stderr


def test_cli_reproducibility_json_and_example(tmp_path):
    path = ROOT / "examples" / "reducer_example.json"
    first, second, machine = tmp_path / "one.md", tmp_path / "two.md", tmp_path / "out.json"
    for output in (first, second):
        subprocess.run([sys.executable, str(SCRIPT), str(path), "-o", str(output), "--json", str(machine)], check=True, capture_output=True)
    assert first.read_bytes() == second.read_bytes()
    assert first.read_bytes() == (ROOT / "examples" / "reducer_example_report.md").read_bytes()
    payload = json.loads(machine.read_bytes())
    assert payload["input_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert "date" not in payload
    assert {row["type"] for row in payload["results"]} == set(CASES)
    assert all(row["status"] == "PASS" for row in payload["results"])
    assert payload["input"] == json.loads(path.read_bytes())
    # 剪切τ=6000/(1×π×12²/4)=6000/(36π)，利用率=τ/100，JSON 不舍入。
    shear = payload["results"][1]["criteria"][0]
    assert shear["value"] == pytest.approx(6000 / (36 * math.pi), rel=1e-14)
    assert shear["ratio"] == pytest.approx(6000 / (3600 * math.pi), rel=1e-14)


def test_cli_protects_input_file(tmp_path):
    path = tmp_path / "input.json"
    path.write_text("{}", encoding="utf-8")
    run = subprocess.run([sys.executable, str(SCRIPT), str(path), "-o", str(path)], capture_output=True, text=True)
    assert run.returncode == 2
    assert path.read_text(encoding="utf-8") == "{}"
