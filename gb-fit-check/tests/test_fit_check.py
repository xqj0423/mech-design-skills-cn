"""全部偏差为人为假设；手算期望不来自标准表或被测函数。"""

import copy
import importlib.util
import json
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "fit_check.py"
SPEC = importlib.util.spec_from_file_location("gb_fit_check", SCRIPT)
FIT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(FIT)


def input_record(ES=2000, EI=0, es=-1000, ei=-2000):
    return {
        "nominal_mm": 30, "unit": "µm", "hole_code": "孔_演示", "shaft_code": "轴_演示",
        **{symbol: {"value": value, "source": "手算测试假设，非标准值", "status": "示例假设"}
           for symbol, value in zip(FIT.SYMBOLS, (ES, EI, es, ei))},
    }


def test_clearance_hand_calculation():
    # D=30; 孔[0,2000]µm→[30,32]mm; 轴[-2000,-1000]µm→[28,29]mm。
    # Th=2000-0=2000; Ts=-1000-(-2000)=1000; Tf=2000+1000=3000。
    # Xmin=0-(-1000)=1000; Xmax=2000-(-2000)=4000; Y=-X。
    data = FIT.validate_input(input_record())
    r = FIT.calculate(data)
    assert r == {
        "Dmax_mm": 32, "Dmin_mm": 30, "dmax_mm": 29, "dmin_mm": 28,
        "Th_um": 2000, "Ts_um": 1000, "Tf_um": 3000,
        "Xmin_um": 1000, "Xmax_um": 4000, "Ymin_um": -4000, "Ymax_um": -1000,
        "fit_type": "clearance", "basis": ["基孔制候选（EI=0，对应 H 的零下偏差条件）"],
        "identity_ok": True,
    }
    report = FIT.render(data, r)
    assert "32 mm" in report and "3000 µm" in report


def test_interference_hand_calculation():
    # 孔[-2000,-1000]→[28,29]mm；轴[0,1000]→[30,31]mm。
    # Th=-1000-(-2000)=1000; Ts=1000-0=1000; Tf=2000。
    # Xmin=-2000-1000=-3000; Xmax=-1000-0=-1000; Ymin=1000,Ymax=3000。
    r = FIT.calculate(FIT.validate_input(input_record(-1000, -2000, 1000, 0)))
    assert r["fit_type"] == "interference"
    assert [r[k] for k in ("Dmax_mm", "Dmin_mm", "dmax_mm", "dmin_mm")] == [29, 28, 31, 30]
    assert [r[k] for k in ("Th_um", "Ts_um", "Tf_um")] == [1000, 1000, 2000]
    assert [r[k] for k in ("Xmin_um", "Xmax_um", "Ymin_um", "Ymax_um")] == [-3000, -1000, 1000, 3000]
    assert r["identity_ok"] and r["basis"] == []


def test_transition_hand_calculation():
    # 孔[-1000,2000]→[29,32]mm；轴[0,1000]→[30,31]mm。
    # Th=2000-(-1000)=3000; Ts=1000-0=1000; Tf=4000。
    # Xmin=-1000-1000=-2000; Xmax=2000-0=2000; Ymax=2000; Tf=2000+2000。
    data = FIT.validate_input(input_record(2000, -1000, 1000, 0))
    r = FIT.calculate(data)
    assert r["fit_type"] == "transition"
    assert [r[k] for k in ("Dmax_mm", "Dmin_mm", "dmax_mm", "dmin_mm")] == [32, 29, 31, 30]
    assert [r[k] for k in ("Th_um", "Ts_um", "Tf_um")] == [3000, 1000, 4000]
    assert [r[k] for k in ("Xmin_um", "Xmax_um", "Ymin_um", "Ymax_um")] == [-2000, 2000, -2000, 2000]
    assert r["identity_ok"]
    assert "Tf=Xmax+Ymax=2000+2000=4000" in FIT.render(data, r)


@pytest.mark.parametrize("deviations,kind,xmin,xmax", [
    # EI=es=1000; Xmin=1000-1000=0; Xmax=2000-0=2000。
    ((2000, 1000, 1000, 0), "clearance", 0, 2000),
    # ES=ei=1000; Xmax=1000-1000=0; Xmin=0-2000=-2000。
    ((1000, 0, 2000, 1000), "interference", -2000, 0),
    # 四偏差均为0；两判据均真，按顺序判间隙，Tf=0+0=0。
    ((0, 0, 0, 0), "clearance", 0, 0),
])
def test_touching_boundaries(deviations, kind, xmin, xmax):
    r = FIT.calculate(FIT.validate_input(input_record(*deviations)))
    assert (r["fit_type"], r["Xmin_um"], r["Xmax_um"]) == (kind, xmin, xmax)
    assert r["identity_ok"]


def test_basis_from_deviations_not_letters():
    raw = input_record(1000, 0, 0, -1000)
    raw["hole_code"], raw["shaft_code"] = "任意孔代号", "任意轴代号"
    r = FIT.calculate(FIT.validate_input(raw))
    assert len(r["basis"]) == 2
    raw = input_record(2000, 1000, -1000, -2000)
    raw["hole_code"], raw["shaft_code"] = "H7", "h6"
    assert FIT.calculate(FIT.validate_input(raw))["basis"] == []


@pytest.mark.parametrize("deviations,kind,low,high,expected", [
    # 间隙[0-(-1000),2000-(-2000)]=[1000,4000]，要求整个区间包含。
    ((2000, 0, -1000, -2000), "clearance", 1000, 4000, "PASS"),
    ((2000, 0, -1000, -2000), "clearance", 1001, 4000, "FAIL"),
    ((2000, 0, -1000, -2000), "clearance", 0, 3999, "FAIL"),
    # 过盈[ei-ES,es-EI]=[0-(-1000),1000-(-2000)]=[1000,3000]。
    ((-1000, -2000, 1000, 0), "interference", 1000, 3000, "PASS"),
    ((-1000, -2000, 1000, 0), "interference", 0, 2999, "FAIL"),
    # 纯间隙的过盈区间[-4000,-1000]，不能落在非负要求区间。
    ((2000, 0, -1000, -2000), "interference", 0, 10000, "FAIL"),
    # 过渡X=[-2000,2000]，无论X还是Y均跨零，不能满足纯间隙/纯过盈要求。
    ((2000, -1000, 1000, 0), "clearance", 0, 10000, "FAIL"),
    ((2000, -1000, 1000, 0), "interference", 0, 10000, "FAIL"),
])
def test_requirement(deviations, kind, low, high, expected):
    raw = input_record(*deviations)
    raw["requirement"] = {"type": kind, "min_um": low, "max_um": high,
                          "source": "测试范围假设，非标准值", "status": "示例假设"}
    data = FIT.validate_input(raw)
    result = FIT.calculate(data)
    assert result["requirement_result"] == expected
    assert f"**{expected}**" in FIT.render(data, result)


def test_decimal_arithmetic():
    # Th=0.3-0.1=0.2; Ts=-0.1-(-0.2)=0.1; Tf=0.3。
    # Dmax=30+0.3/1000=30.0003，Xmin=0.1-(-0.1)=0.2。
    r = FIT.calculate(FIT.validate_input(input_record("0.3", "0.1", "-0.1", "-0.2")))
    assert r["Dmax_mm"] == Decimal("30.0003")
    assert r["Tf_um"] == Decimal("0.3") and r["Xmin_um"] == Decimal("0.2")
    assert r["identity_ok"]


@pytest.mark.parametrize("field,value", [
    ("unit", "mm"), ("unit", "μm"), ("unit", None),
    ("nominal_mm", 0), ("nominal_mm", -1), ("nominal_mm", True),
    ("nominal_mm", "NaN"), ("nominal_mm", "Infinity"),
    ("hole_code", ""), ("shaft_code", None),
])
def test_invalid_top_level(field, value):
    raw = input_record()
    raw[field] = value
    with pytest.raises(ValueError):
        FIT.validate_input(raw)


@pytest.mark.parametrize("symbol", FIT.SYMBOLS)
@pytest.mark.parametrize("field,value", [
    ("source", None), ("source", " "), ("status", None), ("status", "已核对"),
    ("value", True), ("value", "NaN"), ("value", float("inf")), ("value", "abc"),
    ("unit", "mm"),
])
def test_invalid_deviations(symbol, field, value):
    raw = input_record()
    if value is None:
        del raw[symbol][field]
    else:
        raw[symbol][field] = value
    with pytest.raises(ValueError):
        FIT.validate_input(raw)


@pytest.mark.parametrize("values", [(0, 1000, -1000, -2000), (2000, 0, -2000, -1000)])
def test_upper_less_than_lower(values):
    with pytest.raises(ValueError, match="上偏差"):
        FIT.validate_input(input_record(*values))


@pytest.mark.parametrize("changes", [
    {"min_um": -1}, {"min_um": 5000}, {"type": "transition"},
    {"source": ""}, {"status": "未知"}, {"unit": "mm"},
])
def test_invalid_requirement(changes):
    raw = input_record()
    raw["requirement"] = {"type": "clearance", "min_um": 0, "max_um": 4000,
                          "source": "手算假设", "status": "示例假设", **changes}
    with pytest.raises(ValueError):
        FIT.validate_input(raw)


@pytest.fixture
def csv_table(tmp_path):
    path = tmp_path / "deviations.csv"
    path.write_text(
        ",".join(FIT.CSV_COLUMNS) + "\n"
        "0,30,孔,2000,0,测试假设非标准值,示例假设\n"
        "30,60,孔,4000,1000,测试假设非标准值,示例假设\n"
        "0,60,轴,-1000,-2000,测试假设非标准值,示例假设\n", encoding="utf-8")
    return path


@pytest.mark.parametrize("size,expected_ES,expected_EI", [
    # (0,30]命中30；(30,60]不含30，含30.001及60；上下偏差直接选该行。
    (30, 2000, 0), ("30.001", 4000, 1000), (60, 4000, 1000),
])
def test_csv_size_boundaries(csv_table, size, expected_ES, expected_EI):
    data = FIT.lookup_input(csv_table, size, "孔", "轴")
    assert data["ES"]["value"] == expected_ES
    assert data["EI"]["value"] == expected_EI
    assert data["es"]["status"] == "示例假设"
    assert data["ES"]["source"] == data["EI"]["source"] == "测试假设非标准值"


@pytest.mark.parametrize("size,code", [("60.001", "孔"), (30, "H7"), (30, "孔X")])
def test_csv_missing_code_or_size(csv_table, size, code):
    with pytest.raises(ValueError, match="GB/T 1800.2 极限偏差表"):
        FIT.lookup_input(csv_table, size, code, "轴")


@pytest.mark.parametrize("size", [0, -1, "NaN"])
def test_csv_invalid_size(csv_table, size):
    with pytest.raises(ValueError):
        FIT.lookup_input(csv_table, size, "孔", "轴")


@pytest.mark.parametrize("old,new", [
    ("2000,0", "0,2000"), ("0,30", "30,0"),
    ("测试假设非标准值", ""), ("示例假设", "未知"),
    ("upper_um", "upper_mm"),
])
def test_csv_invalid_rows(csv_table, old, new):
    csv_table.write_text(csv_table.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")
    with pytest.raises(ValueError):
        FIT.lookup_input(csv_table, 30, "孔", "轴")


def test_csv_overlapping_rows(csv_table):
    with csv_table.open("a", encoding="utf-8") as stream:
        stream.write("0,40,孔,2000,0,测试假设非标准值,示例假设\n")
    with pytest.raises(ValueError, match="命中多行"):
        FIT.lookup_input(csv_table, 30, "孔", "轴")


@pytest.mark.parametrize("mode", ["json", "csv"])
def test_cli_reproducibility_and_committed_examples(tmp_path, mode):
    if mode == "json":
        args = [str(ROOT / "examples" / "fake_clearance.json")]
        report_name = "fake_clearance_report.md"
    else:
        args = ["lookup", "--csv", str(ROOT / "data" / "user_deviations.csv"),
                "--size", "30", "--hole", "DEMO", "--shaft", "DEMO"]
        report_name = "lookup_report.md"
    outputs = []
    for index in range(2):
        report, output = tmp_path / f"report{index}.md", tmp_path / f"output{index}.json"
        subprocess.run([sys.executable, str(SCRIPT), *args, "-o", str(report), "--json", str(output)],
                       check=True, capture_output=True)
        outputs.append((report.read_bytes(), output.read_bytes()))
    assert outputs[0] == outputs[1]
    assert outputs[0][0] == (ROOT / "examples" / report_name).read_bytes()
    exported = json.loads(outputs[0][1])
    assert exported["result"]["identity_ok"] is True
    # 保存的 input 可重读；公差关系已经在三个手算测试中单独验证。
    data = FIT.validate_input(exported["input"])
    assert FIT.render(data, FIT.calculate(data)).encode("utf-8") == outputs[0][0]


@pytest.mark.parametrize("content", ["{}", "{bad json", "[]"])
def test_cli_clear_error(tmp_path, content):
    source, report = tmp_path / "bad.json", tmp_path / "report.md"
    source.write_text(content, encoding="utf-8")
    run = subprocess.run([sys.executable, str(SCRIPT), str(source), "-o", str(report)],
                         capture_output=True, text=True)
    assert run.returncode == 2
    assert "输入或输出错误" in run.stderr and "Traceback" not in run.stderr
    assert not report.exists()


def test_validation_does_not_modify_input():
    raw = input_record()
    previous = copy.deepcopy(raw)
    FIT.validate_input(raw)
    assert raw == previous


@pytest.mark.parametrize("collision", ["input-md", "input-json", "md-json", "csv-md"])
def test_cli_refuses_overlapping_paths(tmp_path, collision, capsys):
    src = tmp_path / "input.json"
    original = json.dumps(input_record()).encode()
    if collision == "csv-md":
        original = (ROOT / "data" / "user_deviations.csv").read_bytes()
    src.write_bytes(original)
    report = tmp_path / "report.md"
    output = tmp_path / "output.json"
    args = [str(src)]
    if collision == "csv-md":
        args = ["lookup", "--csv", str(src), "--hole", "DEMO", "--shaft", "DEMO", "--size", "30"]
    md = src if collision in ("input-md", "csv-md") else report
    dst = {"input-json": src, "md-json": report}.get(collision, output)
    with pytest.raises(SystemExit) as error:
        FIT.main([*args, "-o", str(md), "--json", str(dst)])
    assert error.value.code == 2
    assert "different files" in capsys.readouterr().err
    assert src.read_bytes() == original
    assert not report.exists() and not output.exists()
