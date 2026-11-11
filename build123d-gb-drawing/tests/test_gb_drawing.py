"""验证实际 DXF 实体、尺寸测量及 STEP 隐线，不依赖截图文字匹配。"""

from pathlib import Path
import sys
import xml.etree.ElementTree as ET

import ezdxf
from ezdxf import bbox
from build123d import Box, Cylinder, Pos, export_step
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from gb_drawing import draw, main, parse_args


@pytest.fixture(scope="module")
def box_drawing(tmp_path_factory):
    directory = tmp_path_factory.mktemp("box")
    step = directory / "box.step"
    export_step(Pos(330, -180, 90) * Box(200, 100, 60), step)
    output = directory / "drawing"
    argv = [str(step), "-o", str(output), "--name", "箱体", "--material", "示例材料",
            "--drawing-no", "TEST-001"]
    result = draw(parse_args(argv))
    return argv, result, ezdxf.readfile(str(output) + ".dxf")


def test_first_angle_from_exported_geometry(box_drawing):
    _, _, doc = box_drawing
    front, top, left = (bbox.extents(doc.groups.get(name))
                        for name in ("主视图", "俯视图", "左视图"))
    assert top.extmax.y < front.extmin.y
    assert top.extmin.x == pytest.approx(front.extmin.x)
    assert top.extmax.x == pytest.approx(front.extmax.x)
    assert left.extmin.x > front.extmax.x
    assert left.extmin.y == pytest.approx(front.extmin.y)
    assert left.extmax.y == pytest.approx(front.extmax.y)
    # 实长包围盒：X=200-0，Y=100-0，Z=60-0；左视宽与俯视高均为100。
    assert front.size.x == pytest.approx(200 - 0)
    assert front.size.y == pytest.approx(60 - 0)
    assert top.size.y == pytest.approx(100 - 0)
    assert left.size.x == pytest.approx(100 - 0)


def test_auto_scale_by_hand(box_drawing):
    _, result, _ = box_drawing
    # A4竖幅；宽限=(210-2*(10+18)-24)/(200+100)=130/300≈0.4333。
    # 高限=(297-2*(10+18)-40-24)/(60+100)=177/160≈1.106。
    # 支持序列中0.5过大，0.2可用，所以最大可用比例为1/5。
    assert result.scale == pytest.approx(1 / 5)
    assert result.sheet == (210, 297)
    root = ET.parse(str(Path(box_drawing[0][2])) + ".svg").getroot()
    assert root.attrib["width"] == "210mm"
    assert root.attrib["height"] == "297mm"


def test_dimensions_are_real_length_entities(box_drawing):
    _, _, doc = box_drawing
    dimensions = list(doc.modelspace().query("DIMENSION"))
    # 独立手算：长200-0，高60-0，宽100-0；不能变成纸面的40、12、20。
    assert [d.get_measurement() for d in dimensions] == pytest.approx([200 - 0, 60 - 0, 100 - 0])
    assert all(d.dxf.layer == "尺寸" for d in dimensions)
    assert all(d.dxf.text == "<>" for d in dimensions)
    assert not doc.audit().errors


def test_blind_hole_has_internal_hidden_edges(tmp_path):
    step = tmp_path / "blind.step"
    # 箱体顶面Z=20；孔从20钻到8，深度20-8=12；没有贯穿底面。
    export_step(Box(80, 60, 40) - Pos(10, 6, 14) * Cylinder(5, 12), step)
    output = tmp_path / "blind"
    result = draw(parse_args([str(step), "-o", str(output), "--name", "盲孔件",
                             "--material", "示例材料", "--drawing-no", "BLIND"]))
    doc = ezdxf.readfile(str(output) + ".dxf")
    hidden = [e for e in doc.groups.get("主视图") if e.dxf.layer == "虚线"]
    internal_sides = [e for e in hidden if e.dxftype() == "LINE"
                      and (e.dxf.end - e.dxf.start).magnitude == pytest.approx(20 - 8)]
    assert len(internal_sides) >= 2
    # 主视纸面右方是+X；孔轴距箱体左边40+10=50，半径5，孔边在45与55。
    x0 = result.views["主视图"][0]
    assert sorted({round(e.dxf.start.x - x0, 6) for e in internal_sides}) == [40 + 10 - 5, 40 + 10 + 5]
    # 俯视右方+X、上方+Y；左视右方-Y，孔轴距各自左下边界分别为(50,36)、24。
    circle = next(e for e in doc.groups.get("俯视图") if e.dxftype() == "CIRCLE")
    tx, ty, _, _ = result.views["俯视图"]
    assert (circle.dxf.center.x - tx, circle.dxf.center.y - ty) == pytest.approx((40 + 10, 30 + 6))
    lx = result.views["左视图"][0]
    left_internal = [e for e in doc.groups.get("左视图") if e.dxf.layer == "虚线"
                     and e.dxftype() == "LINE"
                     and (e.dxf.end - e.dxf.start).magnitude == pytest.approx(20 - 8)]
    assert sorted({round(e.dxf.start.x - lx, 6) for e in left_internal}) == [30 - 6 - 5, 30 - 6 + 5]


def test_through_hole_top_center_cross(tmp_path):
    step = tmp_path / "hole.step"
    export_step(Box(80, 60, 40) - Pos(10, 6, 0) * Cylinder(5, 50), step)
    output = tmp_path / "hole"
    result = draw(parse_args([str(step), "-o", str(output), "--scale", "1:2",
                             "--name", "通孔件", "--material", "示例材料", "--drawing-no", "HOLE"]))
    doc = ezdxf.readfile(str(output) + ".dxf")
    lines = [e for e in doc.groups.get("俯视图") if e.dxf.layer == "细点画线"]
    assert len(lines) == 2
    x, y, _, _ = result.views["俯视图"]
    # 俯视纸面+X/+Y：孔中心=(80/2+10,60/2+6)=(50,36)。
    # 1:2时纸面3mm对应实长6mm；十字半长=半径5+3*2=11。
    expected = [(50 - 11, 36, 50 + 11, 36), (50, 36 - 11, 50, 36 + 11)]
    actual = sorted((e.dxf.start.x - x, e.dxf.start.y - y,
                     e.dxf.end.x - x, e.dxf.end.y - y) for e in lines)
    for measured, hand_computed in zip(actual, expected):
        assert measured == pytest.approx(hand_computed)
    assert all(e.dxftype() == "LINE" for e in lines)
    assert doc.layers.get("细点画线").dxf.lineweight == 25  # 0.25mm * 100
    assert doc.layers.get("细点画线").dxf.linetype == "DASHDOT"
    # Z向孔在主视图的轴线位于X=50，从Z=-20到20，各超出6mm。
    fx, fy, _, _ = result.views["主视图"]
    axis, = [e for e in doc.groups.get("主视图") if e.dxf.layer == "细点画线"]
    assert (axis.dxf.start.x - fx, axis.dxf.start.y - fy,
            axis.dxf.end.x - fx, axis.dxf.end.y - fy) == pytest.approx((50, -6, 50, 40 + 6))


def test_x_cylinder_front_axis(tmp_path):
    step = tmp_path / "cylinder.step"
    export_step(Pos(30, -12, 8) * Cylinder(10, 60, rotation=(0, 90, 0)), step)
    output = tmp_path / "cylinder"
    result = draw(parse_args([str(step), "-o", str(output), "--scale", "1:1",
                             "--name", "圆轴", "--material", "示例材料", "--drawing-no", "AXIS"]))
    doc = ezdxf.readfile(str(output) + ".dxf")
    axis, = [e for e in doc.groups.get("主视图") if e.dxf.layer == "细点画线"]
    x, y, _, _ = result.views["主视图"]
    # 圆柱X范围30±60/2=[0,60]；主视轴高=半径10，1:1两端各超出3。
    assert (axis.dxf.start.x - x, axis.dxf.start.y - y,
            axis.dxf.end.x - x, axis.dxf.end.y - y) == pytest.approx((-3, 10, 60 + 3, 10))


def test_concentric_circles_have_one_cross_and_one_side_axis(tmp_path):
    step = tmp_path / "ring.step"
    export_step(Cylinder(12, 20) - Cylinder(5, 30), step)
    output = tmp_path / "ring"
    result = draw(parse_args([str(step), "-o", str(output), "--scale", "1:1",
                             "--name", "圆环", "--material", "示例材料", "--drawing-no", "RING"]))
    doc = ezdxf.readfile(str(output) + ".dxf")
    lines = [e for e in doc.groups.get("俯视图") if e.dxf.layer == "细点画线"]
    assert len(lines) == 2  # 内外圆各上下两条圆边，最终只有一个十字。
    x, y, _, _ = result.views["俯视图"]
    # 包围盒24×24，中心(12,12)；采用外圆半径12，半长=12+3=15。
    actual = sorted((e.dxf.start.x - x, e.dxf.start.y - y,
                     e.dxf.end.x - x, e.dxf.end.y - y) for e in lines)
    for measured, expected in zip(actual, [(-3, 12, 27, 12), (12, -3, 12, 27)]):
        assert measured == pytest.approx(expected)
    # 内外圆柱面的侧向轴线完全重合；各侧向视图仅一条，长20+2*3=26。
    for name in ("主视图", "左视图"):
        axis, = [e for e in doc.groups.get(name) if e.dxf.layer == "细点画线"]
        assert (axis.dxf.end - axis.dxf.start).magnitude == pytest.approx(20 + 2 * 3)


def test_entities_fit_frame_and_layers(box_drawing):
    _, result, doc = box_drawing
    # 裁切边是纸张外边界，按定义在内图框之外；其余包含尺寸块和标题文字。
    entities = [e for e in doc.modelspace() if e.dxf.layer != "裁切边"]
    extent = bbox.extents(entities)
    a, b, c, d = result.frame
    assert extent.extmin.x >= a - 1e-6
    assert extent.extmin.y >= b - 1e-6
    assert extent.extmax.x <= c + 1e-6
    assert extent.extmax.y <= d + 1e-6
    # 纸边210×297按1/5打印，DXF外边界为210*5、297*5。
    outer = bbox.extents(doc.modelspace().query('*[layer=="裁切边"]'))
    assert (outer.size.x, outer.size.y) == pytest.approx((210 * 5, 297 * 5))
    assert doc.layers.get("粗实线").dxf.lineweight == 50  # 0.5mm * 100
    assert doc.layers.get("虚线").dxf.lineweight == 25  # 0.25mm * 100
    assert doc.layers.get("虚线").dxf.linetype == "DASHED"
    texts = [e.dxf.text for e in doc.modelspace().query("TEXT")]
    assert "比例：1:5" in texts
    assert "日期：" in texts


@pytest.mark.parametrize("extra", [
    ["--sheet", "A0"], ["--orientation", "up"], ["--scale", "1/2"],
    ["--scale", "0:2"], ["--scale", "1:0"], ["--scale", "-1:2"],
    ["--scale", "nan:1"], ["--date", "2025-02-29"], ["--date", "20261112"], ["--name", ""],
    ["--name", "a\nb"], ["--material", "a\\P"],
])
def test_invalid_cli_arguments_rejected(box_drawing, extra, capsys):
    argv, _, _ = box_drawing
    with pytest.raises(SystemExit) as exc:
        parse_args(argv + extra)
    assert exc.value.code == 2
    assert "error:" in capsys.readouterr().err


def test_missing_file_rejected(tmp_path, capsys):
    with pytest.raises(SystemExit) as exc:
        main([str(tmp_path / "missing.step"), "-o", str(tmp_path / "out"),
              "--name", "零件", "--material", "材料", "--drawing-no", "A"])
    assert exc.value.code == 2
    assert "文件不存在" in capsys.readouterr().err


def test_scale_that_does_not_fit_rejected(box_drawing):
    argv, _, _ = box_drawing
    with pytest.raises(ValueError, match="放不下"):
        draw(parse_args(argv + ["--scale", "1:1"]))


def test_output_reproducible(box_drawing, tmp_path):
    argv, result1, first = box_drawing
    argv2 = argv.copy()
    argv2[2] = str(tmp_path / "repeat")
    result2 = draw(parse_args(argv2))
    second = ezdxf.readfile(str(tmp_path / "repeat.dxf"))
    assert result1 == result2
    assert len(first.modelspace()) == len(second.modelspace())
    assert [d.get_measurement() for d in first.modelspace().query("DIMENSION")] == [
        d.get_measurement() for d in second.modelspace().query("DIMENSION")]
    for name in ("主视图", "俯视图", "左视图"):
        a, b = (bbox.extents(doc.groups.get(name)) for doc in (first, second))
        assert tuple(a.extmin) == pytest.approx(tuple(b.extmin))
        assert tuple(a.extmax) == pytest.approx(tuple(b.extmax))


def test_explicit_enlargement_date_and_orientation(tmp_path):
    step = tmp_path / "small.step"
    export_step(Box(20, 10, 5), step)
    output = tmp_path / "small"
    main([str(step), "-o", str(output), "--sheet", "A3", "--orientation", "portrait",
          "--scale", "2:1", "--name", "小零件", "--material", "示例材料",
          "--drawing-no", "S-001", "--designer", "张三", "--date", "2026-11-12"])
    doc = ezdxf.readfile(str(output) + ".dxf")
    # 放大2倍仍保留实长：20-0，5-0，10-0。
    assert [d.get_measurement() for d in doc.modelspace().query("DIMENSION")] == pytest.approx([20 - 0, 5 - 0, 10 - 0])
    texts = [e.dxf.text for e in doc.modelspace().query("TEXT")]
    assert "比例：2:1" in texts
    assert "日期：2026-11-12" in texts
    assert "设计：张三" in texts
    root = ET.parse(str(output) + ".svg").getroot()
    assert (root.attrib["width"], root.attrib["height"]) == ("297mm", "420mm")
