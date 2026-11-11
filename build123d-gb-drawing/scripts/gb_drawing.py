#!/usr/bin/env python3
"""从 STEP 生成第一角三视图；DXF 为实长毫米坐标，SVG 为纸张尺寸。"""

import argparse
from dataclasses import dataclass
from datetime import date
from fractions import Fraction
from io import BytesIO, StringIO
import math
from pathlib import Path
import re
import xml.etree.ElementTree as ET

import ezdxf
from build123d import Edge, ExportDXF, GeomType, LineType, Plane, Vector, import_step
from ezdxf import bbox, zoom
from ezdxf.addons.drawing import Frontend, RenderContext, config, layout, svg
from ezdxf.math import BoundingBox2d

# GB/T 14689—2008 幅面尺寸（表号未核对）；已核对（公开复现表），任务提供。
SHEETS = {"A4": (210, 297), "A3": (297, 420), "A2": (420, 594)}
# GB/T 14690—1993 比例系列：未核对原文；仅选取本工具支持的有限子集。
PREFERRED_SCALES = (10, 5, 2, 1, 0.5, 0.2, 0.1, 0.05, 0.02, 0.01)
# GB/T 14689—2008 / GB/T 10609.1—2008：未核对原文。
# 以下均为本工具排版的示例假设，不声称是标准图框或标题栏尺寸。
MARGIN, TITLE_WIDTH, TITLE_HEIGHT = 10, 170, 40
PADDING, GAP, DIM_OFFSET = 18, 24, 8
# 纸面中心线超出轮廓的长度，状态：示例假设，不作为标准表值引用。
CENTER_OVERSHOOT = 3
FONT = "NotoSansCJK-Regular.ttc"
VIEW_DIRECTIONS = {
    "主视图": ((0, -1, 0), (0, 0, 1)),
    "俯视图": ((0, 0, 1), (0, 1, 0)),
    "左视图": ((-1, 0, 0), (0, 0, 1)),
}


@dataclass(frozen=True)
class DrawingLayout:
    scale: float
    sheet: tuple[float, float]  # paper mm
    frame: tuple[float, float, float, float]  # DXF real-length mm
    views: dict[str, tuple[float, float, float, float]]


def parse_args(argv=None):
    """唯一的 CLI 输入校验入口；后续函数接收已校验参数。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", type=Path)
    parser.add_argument("-o", "--output", type=Path, required=True)
    parser.add_argument("--sheet", choices=SHEETS, default="A4")
    parser.add_argument("--orientation", choices=("portrait", "landscape"))
    parser.add_argument("--scale", help="正数比例，例如 1:2 或 2:1")
    parser.add_argument("--name", required=True)
    parser.add_argument("--material", required=True)
    parser.add_argument("--drawing-no", required=True)
    parser.add_argument("--designer", default="")
    parser.add_argument("--date", help="YYYY-MM-DD；省略时日期留空")
    args = parser.parse_args(argv)
    if not args.part.is_file():
        parser.error(f"STEP 文件不存在：{args.part}")
    if args.part.suffix.lower() not in (".step", ".stp"):
        parser.error("输入文件必须为 .step 或 .stp")
    for field in ("name", "material", "drawing_no", "designer"):
        value = getattr(args, field).strip()
        if (not value and field != "designer") or len(value) > 24:
            parser.error(f"{field} 须为 1～24 个字符（designer 可留空）")
        if any(ord(c) < 32 or c in "\\{}" for c in value):
            parser.error(f"{field} 不得包含控制字符、反斜杠或花括号")
        setattr(args, field, value)
    if args.date is not None:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", args.date):
            parser.error("日期格式应为 YYYY-MM-DD")
        try:
            args.date = date.fromisoformat(args.date).isoformat()
        except ValueError as exc:
            parser.error(f"日期须为有效的 YYYY-MM-DD：{exc}")
    if args.scale is not None:
        if not re.fullmatch(r"\d+(?:\.\d+)?:\d+(?:\.\d+)?", args.scale):
            parser.error("比例格式应为正数:正数，例如 1:2")
        numerator, denominator = map(float, args.scale.split(":"))
        if not (math.isfinite(numerator) and math.isfinite(denominator)
                and numerator > 0 and denominator > 0):
            parser.error("比例两项必须为有限正数")
        args.scale = numerator / denominator
        if not math.isfinite(args.scale) or args.scale <= 0:
            parser.error("比例超出可表示范围")
    return args


def plan_layout(size, sheet, scale):
    """纯排版：在纸面预留标题栏、尺寸和间距，再转回 DXF 实长坐标。"""
    length, width, height = size
    paper_w, paper_h = sheet
    available_w = paper_w - 2 * (MARGIN + PADDING)
    available_h = paper_h - 2 * (MARGIN + PADDING) - TITLE_HEIGHT
    limit = min((available_w - GAP) / (length + width),
                (available_h - GAP) / (height + width))
    if scale is None:
        scale = next((s for s in PREFERRED_SCALES if s <= limit + 1e-12), None)
        if scale is None:
            raise ValueError("最小自动比例仍放不下；请增大图幅或显式指定更小比例")
    elif scale > limit + 1e-12:
        raise ValueError("指定比例放不下三视图及标注；请减小比例或增大图幅")
    total_w = length + width + GAP / scale
    total_h = height + width + GAP / scale
    x = (paper_w / scale - total_w) / 2
    y = ((MARGIN + TITLE_HEIGHT + PADDING) / scale
         + (available_h / scale - total_h) / 2)
    front_y = y + width + GAP / scale
    left_x = x + length + GAP / scale
    return DrawingLayout(scale, sheet,
                         (MARGIN / scale, MARGIN / scale,
                          (paper_w - MARGIN) / scale, (paper_h - MARGIN) / scale),
                         {"主视图": (x, front_y, x + length, front_y + height),
                          "俯视图": (x, y, x + length, y + width),
                          "左视图": (left_x, front_y, left_x + width, front_y + height)})


def draw(args):
    """读取 STEP，并在外部几何进入系统时检查其为非退化实体。"""
    part = import_step(args.part)
    bounds = part.bounding_box()
    size = tuple(bounds.size)
    if (not part.solids() or not part.is_valid
            or not all(math.isfinite(v) and v > 1e-6 for v in size)):
        raise ValueError("STEP 必须包含有效且三向尺寸非零的实体")
    orientation = args.orientation or ("portrait" if args.sheet == "A4" else "landscape")
    sheet = SHEETS[args.sheet]
    if orientation == "landscape":
        sheet = sheet[::-1]
    drawing = plan_layout(size, sheet, args.scale)
    scale = drawing.scale
    exporter = ExportDXF()
    # 0.5/0.25 mm 是任务指定线宽（用户输入），非标准表的自动选值。
    exporter.add_layer("粗实线", line_weight=0.5)
    exporter.add_layer("虚线", line_weight=0.25, line_type=LineType.DASHED)
    exporter.add_layer("细点画线", line_weight=0.25, line_type=LineType.DASHDOT)
    center = bounds.center()
    circles = [edge for edge in part.edges() if edge.geom_type == GeomType.CIRCLE]
    cylinders = []
    for face in part.faces():
        if face.geom_type == GeomType.CYLINDER:
            axis = face.axis_of_rotation
            axial_bounds = Plane(origin=axis.position, z_dir=axis.direction).to_local_coords(face).bounding_box()
            cylinders.append((axis, axial_bounds.min.Z, axial_bounds.max.Z))
    view_counts = []
    for name, (direction, up) in VIEW_DIRECTIONS.items():
        visible, hidden = part.project_to_viewport(
            center + Vector(direction) * (max(size) * 2), up, look_at=center)
        edges = [*hidden, *visible]
        projected = None
        # 使用实际投影包围盒定位，不以重心定位，避免非对称零件错位。
        for edge in edges:
            projected = edge.bounding_box() if projected is None else projected.add(edge.bounding_box())
        x, y, _, _ = drawing.views[name]
        offset = Vector(x - projected.min.X, y - projected.min.Y, 0)
        exporter.add_shape([edge.translate(offset) for edge in hidden], "虚线")
        exporter.add_shape([edge.translate(offset) for edge in visible], "粗实线")
        # 与 HLR 相同的纸面坐标基；观察点与包围盒中心只相差视向距离。
        normal, up_vector = Vector(direction), Vector(up)
        view_plane = Plane(origin=center, x_dir=up_vector.cross(normal), z_dir=normal)
        overshoot = CENTER_OVERSHOOT / scale
        candidates = []
        for edge in circles:
            if abs(abs(edge.normal().dot(normal)) - 1) < 1e-6:
                p = view_plane.to_local_coords(edge.arc_center)
                p = Vector(p.X, p.Y, 0) + offset
                for delta in (Vector(edge.radius + overshoot, 0, 0),
                              Vector(0, edge.radius + overshoot, 0)):
                    candidates.append((p - delta, p + delta))
        for axis, low, high in cylinders:
            if abs(axis.direction.dot(normal)) < 1e-6:
                points = [view_plane.to_local_coords(axis.position + axis.direction * t)
                          for t in (low - overshoot, high + overshoot)]
                candidates.append(tuple(Vector(p.X, p.Y, 0) + offset for p in points))
        # 按纸面直线归类并合并重叠区间：同心圆、同轴台阶和重复边只出一条线。
        spans = {}
        for p1, p2 in candidates:
            tangent = (p2 - p1).normalized()
            if tangent.X < -1e-6 or (abs(tangent.X) < 1e-6 and tangent.Y < 0):
                tangent = -tangent
            perpendicular = Vector(-tangent.Y, tangent.X, 0)
            distance = p1.dot(perpendicular)
            key = tuple(round(v, 6) for v in (tangent.X, tangent.Y, distance))
            _, _, intervals = spans.setdefault(key, (tangent, perpendicular * distance, []))
            intervals.append(sorted((p1.dot(tangent), p2.dot(tangent))))
        center_lines = []
        for tangent, origin, intervals in spans.values():
            merged = []
            for low, high in sorted(intervals):
                if merged and low <= merged[-1][1] + 1e-6:
                    merged[-1][1] = max(merged[-1][1], high)
                else:
                    merged.append([low, high])
            center_lines.extend(Edge.make_line(origin + tangent * low, origin + tangent * high)
                                for low, high in merged)
        exporter.add_shape(center_lines, "细点画线")
        view_counts.append((name, len(edges) + len(center_lines)))
    stream = BytesIO()
    exporter.write(stream)
    doc = ezdxf.read(StringIO(stream.getvalue().decode("utf-8")))
    msp = doc.modelspace()
    entities, start = list(msp), 0
    for name, count in view_counts:
        doc.groups.new(name).extend(entities[start:start + count])
        start += count
    for name, weight in (("裁切边", 18), ("图框", 50), ("标题栏", 25),
                         ("尺寸", 25), ("文字", 25)):
        doc.layers.add(name, lineweight=weight)
    # 示例假设：纸面实线段3mm、间隔1.5mm；避免内置长线段掩盖短隐藏边。
    doc.linetypes.get("DASHED").setup_pattern([4.5, 3, -1.5])
    # 纸面长划6mm、短划0.25mm、间隙各1mm，状态：示例假设。
    doc.linetypes.get("DASHDOT").setup_pattern([8.25, 6, -1, 0.25, -1])
    # 随打印比例反向缩放，纸面虚线节距保持不变。
    doc.header["$LTSCALE"] = 1 / scale
    doc.header["$LWDISPLAY"] = True
    doc.styles.new("中文", dxfattribs={"font": FONT})
    doc.styles.get("中文").set_extended_font_data("Noto Sans CJK SC")
    w, h = (v / scale for v in sheet)
    x1, y1, x2, y2 = drawing.frame
    for layer, rect in (("裁切边", (0, 0, w, h)), ("图框", drawing.frame)):
        a, b, c, d = rect
        msp.add_lwpolyline([(a, b), (c, b), (c, d), (a, d)], close=True,
                           dxfattribs={"layer": layer})
    tx = x2 - TITLE_WIDTH / scale
    row_h = TITLE_HEIGHT / 5 / scale
    for row in range(1, 6):
        yy = y1 + row * row_h
        msp.add_line((tx, yy), (x2, yy), dxfattribs={"layer": "标题栏"})
    msp.add_line((tx, y1), (tx, y1 + 5 * row_h), dxfattribs={"layer": "标题栏"})
    mid = (tx + x2) / 2
    msp.add_line((mid, y1 + row_h), (mid, y1 + 3 * row_h),
                 dxfattribs={"layer": "标题栏"})
    ratio = Fraction(scale).limit_denominator(1_000_000)
    ratio_text = f"{ratio.numerator}:{ratio.denominator}"
    texts = [(tx, 4, f"零件名：{args.name}"), (tx, 3, f"图号：{args.drawing_no}"),
             (tx, 2, f"材料：{args.material}"), (mid, 2, f"比例：{ratio_text}"),
             (tx, 1, f"设计：{args.designer}"), (mid, 1, f"日期：{args.date or ''}"),
             (tx, 0, "第一角画法  单位 mm  工程草图（图框未核对原文）")]
    for xx, row, text in texts:
        msp.add_text(text, dxfattribs={"layer": "文字", "style": "中文",
                     "height": 2.5 / scale, "insert": (xx + 2 / scale, y1 + (row + 0.3) * row_h)})
    for name, (a, b, c, d) in drawing.views.items():
        msp.add_text(name, dxfattribs={"layer": "文字", "style": "中文",
                     "height": 2.5 / scale, "insert": ((a + c) / 2 - 4 / scale, b - 6 / scale)})
    a, b, c, d = drawing.views["主视图"]
    e, f, _, j = drawing.views["俯视图"]
    offset = DIM_OFFSET / scale
    dimensions = [((a, d + offset), (a, d), (c, d), 0),
                  ((a - offset, b), (a, b), (a, d), 90),
                  ((e - offset, f), (e, f), (e, j), 90)]
    for base, p1, p2, angle in dimensions:
        dim = msp.add_linear_dim(base=base, p1=p1, p2=p2, angle=angle,
            dimstyle="Standard", override={"dimtxt": 2.5 / scale, "dimasz": 2.5 / scale,
                "dimgap": 0.8 / scale, "dimexo": 0.8 / scale, "dimexe": 1.5 / scale,
                "dimtad": 1, "dimdec": 3, "dimzin": 8, "dimtxsty": "中文",
                "dimclrd": 0, "dimclre": 0, "dimclrt": 0}, dxfattribs={"layer": "尺寸"})
        dim.render()
    # 含尺寸块、文字的实际实体范围；裁切边按定义在图框之外，单独排除。
    extent = bbox.extents([entity for entity in msp if entity.dxf.layer != "裁切边"])
    if (extent.extmin.x < x1 - 1e-5 or extent.extmin.y < y1 - 1e-5
            or extent.extmax.x > x2 + 1e-5 or extent.extmax.y > y2 + 1e-5):
        raise ValueError("几何或文字超出图框；请减小比例或增大图幅")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    dxf_path, svg_path = (Path(str(args.output) + ext) for ext in (".dxf", ".svg"))
    zoom.extents(msp)
    doc.saveas(dxf_path)
    backend = svg.SVGBackend()
    settings = config.Configuration(background_policy=config.BackgroundPolicy.WHITE,
        color_policy=config.ColorPolicy.MONOCHROME, lineweight_policy=config.LineweightPolicy.ABSOLUTE)
    Frontend(RenderContext(doc), backend, config=settings).draw_layout(msp, finalize=True)
    root = backend.get_xml_root_element(layout.Page(*sheet),
        settings=layout.Settings(fit_page=False, scale=scale),
        render_box=BoundingBox2d([(0, 0), (w, h)]))
    root.set("font-family", "Noto Sans CJK SC, Noto Sans CJK JP, Microsoft YaHei, SimSun, sans-serif")
    ET.SubElement(root, "title").text = f"{args.name} 第一角三视图 {ratio_text}"
    svg_path.write_text(ET.tostring(root, encoding="unicode"), encoding="utf-8")
    return drawing


def main(argv=None):
    args = parse_args(argv)
    try:
        drawing = draw(args)
    except (ValueError, OSError) as exc:
        raise SystemExit(f"出图失败：{exc}") from exc
    print(f"已生成 {args.output}.dxf 和 {args.output}.svg；比例 {drawing.scale:g}，第一角画法")


if __name__ == "__main__":
    main()
