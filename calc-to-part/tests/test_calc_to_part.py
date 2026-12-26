"""手算与真实 STEP 回读；只验证名义几何和可追溯链，不证明工程合规。"""
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import subprocess
import sys

import pytest
from build123d import import_step

ROOT = Path(__file__).resolve().parents[1]
module_spec = importlib.util.spec_from_file_location("calc_to_part", ROOT / "scripts/calc_to_part.py")
ctp = importlib.util.module_from_spec(module_spec)
sys.modules[module_spec.name] = ctp
module_spec.loader.exec_module(ctp)


@pytest.fixture
def data():
    return (json.loads((ROOT / "examples/reducer_part.json").read_text(encoding="utf-8")),
            json.loads((ROOT / "examples/reducer_results.json").read_text(encoding="utf-8")))


def dim(value):
    return dict(value=value, unit="mm", source="测试几何假设，非标准值", status="示例假设")


@pytest.mark.parametrize("kind", ["A", "B", "C"])
def test_shaft_and_key_volume(data, kind):
    spec, calc = data
    spec["chamfer"] = dim(0)
    spec["keyways"][0]["key_type"] = kind
    calc["input"]["checks"][2]["key_type"] = kind
    part = ctp.resolve(spec, calc)
    models = ctp.build_models(part)
    # 手算：三段圆柱体积 π·(12.5²·20 + 15²·60 + 12.5²·20) = 19750π。
    base = 19750 * math.pi
    # A 两圆头：(L-b)b+π(b/2)²；B：Lb；C：(L-b/2)b+π(b/2)²/2。
    area = {"A": 37 * 8 + 16 * math.pi, "B": 45 * 8,
            "C": 41 * 8 + 8 * math.pi}[kind]
    assert models[part.name + "_key_1"].volume == pytest.approx(area * 7, rel=1e-10)
    # 平底槽棱柱近似去除量 A·t1；圆柱顶面下沉至多 15-√(15²-4²)。
    nominal_removed = area * 4
    assert models[part.name].volume == pytest.approx(
        base - nominal_removed, abs=area * (15 - math.sqrt(209)))
    # 曲面修正手算积分：∫[-4,4] s(y)·[√(225-y²)-11]dy。
    # A: s(y)=37+2√(16-y²)，B:45，C:41+√(16-y²)。
    # 用中点算术求和复核此独立公式，无调用被测几何/体积函数。
    n = 20000
    removed = 0
    for i in range(n):
        y = -4 + (i + 0.5) * 8 / n
        span = {"A": 37 + 2 * math.sqrt(16 - y * y), "B": 45,
                "C": 41 + math.sqrt(16 - y * y)}[kind]
        removed += span * (math.sqrt(225 - y * y) - 11) * 8 / n
    # build123d 默认 OCCT 体积积分在圆柱/圆头交线上有数值误差；允许 0.03 mm³。
    assert models[part.name].volume == pytest.approx(base - removed, abs=0.03)
    assert all(m.is_valid and len(m.solids()) == 1 for m in models.values())


def test_chamfer_volume(data):
    spec, calc = data
    spec["keyways"] = []
    shaft = ctp.build_models(ctp.resolve(spec, calc))[spec["name"]]
    # 两端 c=1、r=12.5 的等边倒角：每端去掉 π(rc²-c³/3)。
    expected = 19750 * math.pi - 2 * math.pi * (12.5 - 1 / 3)
    assert shaft.volume == pytest.approx(expected, rel=1e-10)


def test_reference_resolution_and_hash(data):
    spec, calc = data
    part = ctp.resolve(spec, calc)
    assert part.segments[1].diameter_mm.value == 30  # 原计算输入 d=30 mm。
    assert part.keyways[0].b.value == 8
    assert part.keyways[0].length.value == 45
    assert part.keyways[0].t1.value == 4  # CSV (22,30] 行 t1=4 mm。
    assert part.keyways[0].t1.origin["row"] == 7
    assert part.keyways[0].t1.status == "已核对（公开复现表）"
    assert part.input_sha256 == hashlib.sha256(
        (ROOT.parent / "gb-calc-report/examples/reducer_example.json").read_bytes()).hexdigest()
    # d_min=∛(9.55e6×5.5/(0.2×30×960))，独立手算原估径公式。
    minimum = (9.55e6 * 5.5 / (0.2 * 30 * 960)) ** (1 / 3)
    assert part.linked_checks["shaft-input-estimate"]["minimum_diameter"]["value"] == pytest.approx(minimum)
    spec["keyways"] = []
    spec["segments"][1]["diameter_mm"] = {"from_calc": "shaft-input-estimate.d_min"}
    resolved = ctp.resolve(spec, calc)
    assert resolved.segments[1].diameter_mm.value == pytest.approx(minimum)
    assert resolved.segments[1].diameter_mm.status == "未核对原文"
    assert "第 15 章" in resolved.segments[1].diameter_mm.source


@pytest.mark.parametrize("diameter,b,h,t1,row", [(30, 8, 7, 4, 7), (31, 10, 8, 5, 8)])
def test_table_interval(data, diameter, b, h, t1, row):
    spec, _ = data
    spec["segments"][1]["diameter_mm"] = dim(diameter)
    spec["keyways"][0].update(b={"from_key_table": True}, h={"from_key_table": True}, length=dim(45))
    part = ctp.resolve(spec)
    kw = part.keyways[0]
    # 来自 CSV 的两档端点；没有在实现内置任何标准数值。
    assert (kw.b.value, kw.h.value, kw.t1.value, kw.b.origin["row"]) == (b, h, t1, row)


@pytest.mark.parametrize("reference,message", [("missing.d", "缺少 calc id"),
                                                   ("key-input.missing", "缺少或重名 calc result"),
                                                   ("shaft-input-estimate.P", "单位不匹配")])
def test_bad_reference(data, reference, message):
    spec, calc = data
    spec["segments"][1]["diameter_mm"] = {"from_calc": reference}
    with pytest.raises(ValueError, match=message):
        ctp.resolve(spec, calc)


def test_calc_unit_mismatch(data):
    spec, calc = data
    calc["input"]["checks"][3]["inputs"]["d"]["unit"] = "cm"
    with pytest.raises(ValueError, match="单位不匹配"):
        ctp.resolve(spec, calc)


def test_fail_refusal_and_override(data):
    spec, calc = data
    calc["results"][2]["status"] = "FAIL"
    with pytest.raises(ValueError, match="key-input 为 FAIL"):
        ctp.resolve(spec, calc)
    resolved = ctp.resolve(spec, calc, allow_fail=True)
    assert resolved.linked_checks["key-input"]["allow_fail"] is True
    assert resolved.linked_checks["key-input"]["status"] == "FAIL"


def test_minimum_diameter_even_with_override(data):
    spec, calc = data
    calc["results"][3]["steps"][0]["value"] = 31
    with pytest.raises(ValueError, match="计算最小轴径大于实际"):
        ctp.resolve(spec, calc, allow_fail=True)


@pytest.mark.parametrize("field,value,message", [("t1", 15, "t1 必须小于轴段半径"),
                                                  ("length", 61, "键长不能超过"),
                                                  ("t1", -1, "必须为正"),
                                                  ("b", True, "有限数值"),
                                                  ("h", float("nan"), "有限数值")])
def test_invalid_geometry(data, field, value, message):
    spec, calc = data
    spec["keyways"][0][field] = dim(value)
    with pytest.raises(ValueError, match=message):
        ctp.resolve(spec, calc)


def test_length_series_and_warning(data):
    spec, calc = data
    spec["keyways"][0]["length"] = dim(44)
    calc["input"]["checks"][2]["inputs"]["L"] = dim(44)
    with pytest.raises(ValueError, match="键长不在 GB/T 1096"):
        ctp.resolve(spec, calc)
    spec["use_key_length_series"] = False
    part = ctp.resolve(spec, calc)
    assert part.keyways[0].length.value == 44
    assert "未使用" in part.warnings[0]
    assert part.keyways[0].length.length_series is None


def test_calculated_key_must_match_geometry(data):
    spec, calc = data
    spec["keyways"][0]["h"] = dim(8)
    with pytest.raises(ValueError, match="key-input.h 与实际"):
        ctp.resolve(spec, calc)


@pytest.mark.parametrize("mutation,message", [("unit", "单位不匹配"), ("status", "status 无效"),
                                              ("index", "segment_index"), ("unknown", "字段错误")])
def test_schema(data, mutation, message):
    spec, calc = data
    if mutation == "unit":
        spec["chamfer"]["unit"] = "cm"
    elif mutation == "status":
        spec["chamfer"]["status"] = "已核对"
    elif mutation == "index":
        spec["keyways"][0]["segment_index"] = True
    else:
        spec["segments"][0]["diamter"] = dim(25)
    with pytest.raises(ValueError, match=message):
        ctp.resolve(spec, calc)


def test_multiple_keyways(data):
    spec, calc = data
    spec["segments"][0]["length"] = dim(60)
    spec["keyways"].append(dict(segment_index=0, key_type="B", b={"from_key_table": True},
                                h={"from_key_table": True}, t1={"from_key_table": True}, length=dim(45)))
    part = ctp.resolve(spec, calc)
    models = ctp.build_models(part)
    assert len(models) == 3
    # 第二个 B 型键 b=8,h=7,L=45，手算体积=8×7×45=2520 mm³。
    assert models[part.name + "_key_2"].volume == pytest.approx(2520)
    spec["keyways"][1]["segment_index"] = 1
    with pytest.raises(ValueError, match="每个轴段只支持一个"):
        ctp.resolve(spec, calc)


def test_cli_step_and_trace(data, tmp_path):
    spec, calc = data
    calc["results"][2]["status"] = "FAIL"
    spec_file, calc_file = tmp_path / "part.json", tmp_path / "calc.json"
    spec_file.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
    calc_file.write_text(json.dumps(calc, ensure_ascii=False), encoding="utf-8")
    outdir = tmp_path / "out"
    cmd = [sys.executable, str(ROOT / "scripts/calc_to_part.py"), str(spec_file),
           "--calc", str(calc_file), "-o", str(outdir)]
    refused = subprocess.run(cmd, capture_output=True, text=True)
    assert refused.returncode == 2 and "FAIL" in refused.stderr
    assert not outdir.exists()
    subprocess.run([*cmd, "--allow-fail"], check=True, capture_output=True, text=True)
    expected_models = ctp.build_models(ctp.resolve(spec, calc, allow_fail=True))
    for name, expected in expected_models.items():
        step = import_step(outdir / f"{name}.step")
        assert step.volume == pytest.approx(expected.volume, rel=1e-8)
        trace = json.loads((outdir / f"{name}.trace.json").read_text(encoding="utf-8"))
        assert trace["calc_input_sha256"] == calc["input_sha256"]
        assert trace["calc_results_sha256"] == hashlib.sha256(calc_file.read_bytes()).hexdigest()
        assert trace["spec_sha256"] == hashlib.sha256(spec_file.read_bytes()).hexdigest()
        assert trace["linked_checks"]["key-input"]["allow_fail"] is True
        assert trace["calc"] == "../calc.json" and trace["spec"] == "../part.json"
        assert trace["dimensions"]["keyways[0].b"]["origin"] == dict(kind="calc", check_id="key-input", name="b")
        assert trace["dimensions"]["keyways[0].t1"]["origin"]["kind"] == "table"
        assert trace["dimensions"]["keyways[0].length"]["length_series"]["row"] == 16
    text = (outdir / "尺寸来源表.md").read_text(encoding="utf-8")
    assert "FAIL" in text and calc["input_sha256"] in text and "GB/T 1095—2003" in text


@pytest.mark.skipif(sys.platform != "win32", reason="Windows drive paths")
def test_trace_across_drives_omits_local_directories():
    assert ctp.trace_path(Path("C:/private/part.json"), Path("D:/out")) == "part.json"
