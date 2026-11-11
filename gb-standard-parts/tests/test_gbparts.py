"""手算锚点、输入边界与STEP实体检查。"""
import csv
import importlib.util
import json
import math
from pathlib import Path
import sys

import pytest
from build123d import import_step

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("gbparts", ROOT / "scripts" / "gbparts.py")
gb = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = gb
spec.loader.exec_module(gb)


def test_thread_hand_computed():
    part = gb.thread("M16")
    # P=2：16−0.649519×2=14.700962；16−1.082532×2=13.834936；
    # 16−1.226869×2=13.546262，四舍五入到3位为14.701/13.835/13.546。
    expected = {"d": 16, "pitch": 2, "d2": 14.701, "D2": 14.701,
                "D1": 13.835, "d3": 13.546}
    for name, value in expected.items():
        assert round(part.dimensions[name].value, 3) == value
        assert part.dimensions[name].source
        assert part.dimensions[name].status in gb.STATUSES
    assert "d1" not in part.dimensions
    assert "0.649519" in part.dimensions["d2"].formula


@pytest.mark.parametrize("size,pitch", [("M6", 1), ("M8", 1.25), ("M10", 1.5),
    ("M12", 1.75), ("M16", 2), ("M20", 2.5), ("M24", 3), ("M30", 3.5)])
def test_thread_pairs(size, pitch):
    # 任务给定的配对；按公称直径减去1.082532倍螺距手算。
    part = gb.thread(size)
    assert part.dimensions["pitch"].value == pitch
    assert part.dimensions["D1"].value == pytest.approx(int(size[1:]) - 1.082532 * pitch)


@pytest.mark.parametrize("shaft,b,h", [(8,2,2),(10,3,3),(12,4,4),(17,5,5),
    (22,6,6),(30,8,7),(38,10,8),(44,12,8),(50,14,9),(58,16,10),
    (65,18,11),(75,20,12),(85,22,14),(38.001,12,8),(44.001,14,9)])
def test_key_boundaries(shaft, b, h):
    # 表的上界属于当前档；38取10×8，38.001取12×8，44同理。
    part = gb.key(shaft)
    assert part.dimensions["b"].value == b
    assert part.dimensions["h"].value == h


def test_key_depth_and_length():
    part = gb.key(38, 50)
    # (30,38]行：b=10,h=8,t1=5,t2=3.3；L=50在系列中。
    assert part.dimensions["t1"].value == 5
    assert part.dimensions["t2"].value == 3.3
    assert part.dimensions["length"].value == 50
    assert gb.key(38, 450).dimensions["length"].value == 450
    assert gb.key(38, 500).dimensions["length"].value == 500
    with pytest.raises(ValueError, match="56 mm"):
        gb.key(38, 51)
    with pytest.raises(ValueError, match="500 mm"):
        gb.key(38, 501)


@pytest.mark.parametrize("size,expected", [("6205",(25,52,15)), ("6206",(30,62,16)),
    ("6207",(35,72,17)), ("6208",(40,80,18)), ("6209",(45,85,19)), ("6210",(50,90,20))])
def test_bearing_dimensions(size, expected):
    # 出处表§3逐行列出的外形尺寸，未引入载荷额定值。
    part = gb.bearing(size)
    assert tuple(part.dimensions[n].value for n in ("d", "D", "B")) == expected
    assert "Cr" not in part.dimensions and "C0r" not in part.dimensions
    assert part.dimensions["inner_ring_D"].status == "示例假设"


@pytest.mark.parametrize("kind,expected", [
    # A：直段(50−10)×10加一个直径10的整圆，乘高8。
    ("A", ((50 - 10) * 10 + math.pi * 10**2 / 4) * 8),
    # B：长方体50×10×8。
    ("B", 50 * 10 * 8),
    # C：直段(50−5)×10加半个直径10的圆，乘高8。
    ("C", ((50 - 5) * 10 + math.pi * 10**2 / 8) * 8),
])
def test_key_step_volume(tmp_path, kind, expected):
    path = tmp_path / f"key_{kind}.step"
    model = gb.generate_step(gb.key(38, 50, kind), path)
    assert model.volume == pytest.approx(expected)
    restored = import_step(path)
    assert restored.volume == pytest.approx(expected)
    assert restored.is_valid
    box = restored.bounding_box().size
    assert (box.X, box.Y, box.Z) == pytest.approx((50, 10, 8))
    report = json.loads(path.with_suffix(".step.json").read_text(encoding="utf-8"))
    assert report["dimensions"]["t1"]["value"] == 5
    assert all(d["source"] and d["status"] in gb.STATUSES for d in report["dimensions"].values())


def test_bearing_ring_step_volumes(tmp_path):
    path = tmp_path / "6207.step"
    model = gb.generate_step(gb.bearing("6207"), path)
    # 径差72−35=37，内环外径35+37/3，外环内径35+74/3。
    # 每环V=π/4×(外径²−内径²)×宽17。
    expected = sorted([math.pi / 4 * ((35 + 37 / 3)**2 - 35**2) * 17,
                       math.pi / 4 * (72**2 - (35 + 74 / 3)**2) * 17])
    assert sorted(s.volume for s in model.solids()) == pytest.approx(expected)
    restored = import_step(path)
    assert restored.is_valid
    assert sorted(s.volume for s in restored.solids()) == pytest.approx(expected)
    report = json.loads(path.with_suffix(".step.json").read_text(encoding="utf-8"))
    assert "简化画法" in report["notes"][0]
    assert report["dimensions"]["outer_ring_d"]["status"] == "示例假设"


def test_bolt_bbox_from_csv(tmp_path):
    part = gb.user_part("bolt", ROOT / "data/user_hex_bolt.csv", "M12", 50)
    model = gb.generate_step(part, tmp_path / "示例假设_bolt.step")
    box = model.bounding_box()
    # 正六边形旋转30°：X=对边19.1，Y=2×19.1/√3，Z=头高8.3+头下50。
    assert (box.size.X, box.size.Y, box.size.Z) == pytest.approx((19.1, 2 * 19.1 / math.sqrt(3), 58.3))
    assert box.min.Z == pytest.approx(-50)
    assert part.dimensions["s"].status == "示例假设"
    restored = import_step(tmp_path / "示例假设_bolt.step")
    assert restored.is_valid
    assert len(restored.solids()) == 1


@pytest.mark.parametrize("kind,name,expected", [
    # 六角面积√3/2×s²减去圆孔面积πd²/4，再乘m。
    ("nut", "user_hex_nut.csv", (math.sqrt(3) / 2 * 19.1**2 - math.pi * 12**2 / 4) * 9.3),
    # 垫圈V=π/4×(25.7²−13.2²)×2.3。
    ("washer", "user_washer.csv", math.pi / 4 * (25.7**2 - 13.2**2) * 2.3),
])
def test_user_nut_and_washer_step(tmp_path, kind, name, expected):
    part = gb.user_part(kind, ROOT / "data" / name, "M12")
    path = tmp_path / f"{kind}.step"
    model = gb.generate_step(part, path)
    assert model.volume == pytest.approx(expected)
    assert import_step(path).volume == pytest.approx(expected)


@pytest.mark.parametrize("changes,message", [({"source": ""}, "source"),
    ({"source": "   "}, "source"), ({"status": "已核实"}, "status"),
    ({"d": "-12"}, "有限正数"), ({"k": "0"}, "有限正数"),
    ({"s": "nan"}, "有限正数"), ({"k": "inf"}, "有限正数"),
    ({"s": "文字"}, "必须为数值"), ({"s": "10"}, "d < s"),
    ({"size": ""}, "size")])
def test_invalid_csv(tmp_path, changes, message):
    path = tmp_path / "user_bad.csv"
    row = dict(size="M12", d="12", s="19.1", k="8.3", source="用户输入尺寸表", status="用户输入")
    row.update(changes)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=row)
        writer.writeheader()
        writer.writerow(row)
    with pytest.raises(ValueError, match=message):
        gb.user_part("bolt", path, "M12", 50)


@pytest.mark.parametrize("call,message", [
    (lambda: gb.thread("M7"), "GB/T 193"),
    (lambda: gb.bearing("9999"), "GB/T 276"),
    (lambda: gb.key(6), "超出"), (lambda: gb.key(85.1), "超出"),
    (lambda: gb.key(-1), "有限正数"), (lambda: gb.key(float("nan")), "有限正数"),
    (lambda: gb.key(38, -50), "键长"), (lambda: gb.key(38, float("inf")), "键长"),
    (lambda: gb.key(38, 50, "D"), "键型"), (lambda: gb.key(38, 6), "不小于键宽"),
    (lambda: gb.user_part("bolt", ROOT / "data/user_hex_bolt.csv", "M6", 50), "GB/T 5782"),
    (lambda: gb.user_part("bolt", ROOT / "data/user_hex_bolt.csv", "M12", -50), "有限正数"),
    (lambda: gb.user_part("nut", ROOT / "data/user_hex_nut.csv", "M12", 50), "不接受杆长"),
])
def test_invalid_requests(call, message):
    with pytest.raises(ValueError, match=message):
        call()


def test_missing_length_and_thread_not_exported(tmp_path):
    with pytest.raises(ValueError, match="--length"):
        gb.generate_step(gb.key(38), tmp_path / "bad.step")
    with pytest.raises(ValueError, match="不生成"):
        gb.generate_step(gb.thread("M16"), tmp_path / "bad.step")


def test_cli_error_is_clear(capsys):
    with pytest.raises(SystemExit) as error:
        gb.main(["bearing", "9999"])
    assert error.value.code == 2
    assert "GB/T 276" in capsys.readouterr().err


@pytest.mark.parametrize("status", ["未核对原文", "用户输入", "示例假设", gb.VERIFIED])
def test_user_thread_preserves_provenance(tmp_path, status):
    path = tmp_path / "user_thread.csv"
    path.write_text(f"size,pitch,source,status\nM16,2,用户提供的螺距资料,{status}\n", encoding="utf-8")
    part = gb.thread("M16", path)
    # 16−1.226869×2=13.546262；公式已核对不能提升该输入的核对状态。
    assert part.dimensions["d3"].value == pytest.approx(13.546262)
    assert part.dimensions["d3"].status == status
    assert part.dimensions["d3"].formula_status == gb.VERIFIED
    assert "用户提供的螺距资料" in part.dimensions["d3"].source


def test_bad_thread_pitch(tmp_path):
    path = tmp_path / "user_thread.csv"
    path.write_text("size,pitch,source,status\nM16,20,示例假设，非标准值,示例假设\n", encoding="utf-8")
    with pytest.raises(ValueError, match="过大"):
        gb.thread("M16", path)


def test_bad_washer_geometry(tmp_path):
    path = tmp_path / "user_washer.csv"
    path.write_text("size,d1,d2,h,source,status\nM12,20,10,2,示例假设，非标准值,示例假设\n", encoding="utf-8")
    with pytest.raises(ValueError, match="d1 < d2"):
        gb.user_part("washer", path, "M12")


def test_cli_success_and_key_requires_length(tmp_path, capsys):
    assert gb.main(["thread", "M16"]) == 0
    assert "d2 = 14.701" in capsys.readouterr().out
    with pytest.raises(SystemExit) as error:
        gb.main(["key", "--shaft-d", "38", "--step", str(tmp_path / "bad.step")])
    assert error.value.code == 2
    assert "--length" in capsys.readouterr().err


def test_csv_header_required(tmp_path):
    path = tmp_path / "user_bad.csv"
    path.write_text("size,d,s,k,status\nM12,12,19.1,8.3,用户输入\n", encoding="utf-8")
    with pytest.raises(ValueError, match="缺少CSV列.*source"):
        gb.user_part("bolt", path, "M12", 50)
