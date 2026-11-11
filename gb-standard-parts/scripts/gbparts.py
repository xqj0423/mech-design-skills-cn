#!/usr/bin/env python3
"""可追溯标准件查表与简化建模；尺寸单位为 mm。"""
from __future__ import annotations

import argparse
import csv
import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"
VERIFIED = "已核对（公开复现表）"
STATUSES = {VERIFIED, "未核对原文", "用户输入", "示例假设"}
FORMULA_SOURCE = "GB/T 196—2025 第5章公式及表1公开摘录；参数出处表§1.1、附录B3"
SCHEMAS = {
    "thread": ("pitch",),
    "key": ("d_min", "d_max", "b", "h", "t1", "t2"),
    "length": ("length",),
    "bearing": ("d", "D", "B"),
    "bolt": ("d", "s", "k"),
    "nut": ("d", "s", "m"),
    "washer": ("d1", "d2", "h"),
}


@dataclass(frozen=True)
class Dimension:
    value: float
    source: str
    status: str
    formula: str = ""
    formula_status: str = ""


@dataclass(frozen=True)
class DataRecord:
    size: str
    values: dict[str, float]
    source: str
    status: str


@dataclass(frozen=True)
class Part:
    kind: str
    size: str
    dimensions: dict[str, Dimension]
    notes: tuple[str, ...] = ()
    variant: str = ""

    @property
    def source(self) -> dict[str, str]:
        return {name: dim.source for name, dim in self.dimensions.items()}

    @property
    def status(self) -> dict[str, str]:
        return {name: dim.status for name, dim in self.dimensions.items()}


def load_records(path: str | Path, kind: str) -> list[DataRecord]:
    """CSV入口：一次校验所有行的来源、状态、数值和形状关系。"""
    if kind not in SCHEMAS:
        raise ValueError(f"未知数据类型：{kind}")
    fields = SCHEMAS[kind]
    required = {*fields, "source", "status"}
    if kind not in {"key", "length"}:
        required.add("size")
    records = []
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not required.issubset(reader.fieldnames or ()):
            raise ValueError(f"{path} 缺少CSV列：{sorted(required - set(reader.fieldnames or ())) }")
        for line, row in enumerate(reader, 2):
            location = f"{path}:{line}"
            if None in row or any(row.get(name) is None for name in required):
                raise ValueError(f"{location} CSV列数与表头不一致")
            source, status = row["source"].strip(), row["status"].strip()
            if not source or status not in STATUSES:
                raise ValueError(f"{location} source不能为空，status必须属于{sorted(STATUSES)}")
            values = {}
            for name in fields:
                try:
                    value = float(row[name])
                except ValueError as exc:
                    raise ValueError(f"{location} {name}必须为数值") from exc
                if not math.isfinite(value) or value <= 0:
                    raise ValueError(f"{location} {name}必须为有限正数")
                values[name] = value
            size = row.get("size", "").strip()
            if "size" in required and not size:
                raise ValueError(f"{location} size不能为空")
            if kind == "thread" and (not size.startswith("M") or not size[1:].isdigit()
                                     or int(size[1:]) <= 0):
                raise ValueError(f"{location} size应为M加公称直径，例如M16")
            if kind == "key" and values["d_min"] >= values["d_max"]:
                raise ValueError(f"{location} 轴径区间应为d_min < d_max")
            if kind == "bearing" and values["d"] >= values["D"]:
                raise ValueError(f"{location} 必须d < D")
            if kind in {"bolt", "nut"} and values["d"] >= values["s"]:
                raise ValueError(f"{location} 简化模型要求d < s")
            if kind == "washer" and values["d1"] >= values["d2"]:
                raise ValueError(f"{location} 必须d1 < d2")
            if size and any(record.size == size for record in records):
                raise ValueError(f"{location} 规格{size}重复")
            records.append(DataRecord(size, values, source, status))
    if not records:
        raise ValueError(f"{path} 没有数据行，请提供标准表并填写CSV")
    return records


def _dimensions(record: DataRecord) -> dict[str, Dimension]:
    return {name: Dimension(value, record.source, record.status)
            for name, value in record.values.items()}


def thread(size: str, csv_path: str | Path | None = None) -> Part:
    """螺纹基本尺寸，保留计算精度；显示时可圆整到三位小数。"""
    records = load_records(csv_path or DATA / "thread_coarse.csv", "thread")
    row = next((r for r in records if r.size == size), None)
    if row is None:
        raise ValueError(f"没有螺纹{size}；请提供GB/T 193的年版及螺距表，填写user_thread.csv")
    d, pitch = float(size[1:]), row.values["pitch"]
    dims = _dimensions(row)
    dims["d"] = Dimension(d, row.source, row.status)
    for name, coefficient in (("d2", 0.649519), ("D2", 0.649519),
                              ("D1", 1.082532), ("d3", 1.226869)):
        if d - coefficient * pitch <= 0:
            raise ValueError("螺距相对公称直径过大，基本尺寸不为正")
        dims[name] = Dimension(d - coefficient * pitch,
                               FORMULA_SOURCE + "；输入：" + row.source, row.status,
                               f"{name}=d−{coefficient}P", VERIFIED)
    return Part("thread", size, dims, ("2025版删除d1；D1为内螺纹小径，d3为外螺纹设计牙型小径。",
                                      "公式的核对状态不提升输入数据的核对状态；未建模真实螺纹。"))


def key(shaft_d: float, length: float | None = None, key_type: str = "A") -> Part:
    """按开左闭右区间选截面；非系列长度拒绝并建议向上档。"""
    if not math.isfinite(shaft_d) or shaft_d <= 0 or key_type not in {"A", "B", "C"}:
        raise ValueError("轴径必须为有限正数，键型必须为A/B/C")
    if length is not None and (not math.isfinite(length) or length <= 0):
        raise ValueError("键长必须为有限正数")
    sections = load_records(DATA / "keys_gbt1095.csv", "key")
    row = next((r for r in sections if r.values["d_min"] < shaft_d <= r.values["d_max"]), None)
    if row is None:
        raise ValueError("轴径超出内置(6,85] mm；请提供GB/T 1095—2003键槽剖面表")
    dims = _dimensions(row)
    dims["shaft_d"] = Dimension(shaft_d, "用户指定轴径", "用户输入")
    if key_type != "B":
        dims["end_radius"] = Dimension(row.values["b"] / 2,
                                        "A/C型理想半圆端部简化画法；非标准端部细节", "示例假设", "b/2")
    if length is not None:
        lengths = load_records(DATA / "key_lengths_gbt1096.csv", "length")
        chosen = next((r for r in lengths if r.values["length"] == length), None)
        if chosen is None:
            larger = sorted(r.values["length"] for r in lengths if r.values["length"] >= length)
            suggestion = f"建议不小于请求值的系列长度{larger[0]:g} mm" if larger else "已超出内置系列500 mm"
            raise ValueError(f"{length:g} mm不在键长系列；{suggestion}；请确认GB/T 1096原表")
        if length < row.values["b"]:
            raise ValueError("简化键模型要求总长不小于键宽；系列长度不代表任意截面均适用")
        dims["length"] = Dimension(length, chosen.source, chosen.status)
    return Part("key", f"{row.values['b']:g}x{row.values['h']:g}", dims,
                ("区间为(d_min,d_max]；原参考代码提示个别边界须最终核对标准原表。",
                 "未验证各截面可用长度组合；圆头半径b/2为A/C型理想几何，无倒角与公差。"), key_type)


def bearing(size: str) -> Part:
    row = next((r for r in load_records(DATA / "bearings_gbt276.csv", "bearing") if r.size == size), None)
    if row is None:
        raise ValueError(f"没有轴承{size}；请提供GB/T 276的年版及外形尺寸表")
    dims = _dimensions(row)
    d, outer = row.values["d"], row.values["D"]
    source = "简化画法：把总径向厚度均分为内环、间隙、外环；非标准内部尺寸"
    dims["inner_ring_D"] = Dimension(d + (outer - d) / 3, source, "示例假设", "d+(D−d)/3")
    dims["outer_ring_d"] = Dimension(d + 2 * (outer - d) / 3, source, "示例假设", "d+2(D−d)/3")
    return Part("bearing", size, dims, ("简化画法：两个分离的环，无滚珠、保持架、密封、沟道和圆角。",
                                        "仅d、D、B为外形数据；不含厂商相关的Cr/C0r。"))


def user_part(kind: str, csv_path: str | Path, size: str, length: float | None = None) -> Part:
    if kind not in {"bolt", "nut", "washer"}:
        raise ValueError("用户标准件只支持bolt/nut/washer")
    if kind == "bolt":
        if length is None or not math.isfinite(length) or length <= 0:
            raise ValueError("螺栓公称杆长必须为有限正数（头下长度）")
    elif length is not None:
        raise ValueError("螺母与垫圈不接受杆长")
    table = {"bolt": "GB/T 5782头部s/k及杆径d", "nut": "GB/T 6170对边s/高度m及孔径d",
             "washer": "GB/T 97.1内径d1/外径d2/厚度h"}[kind]
    row = next((r for r in load_records(csv_path, kind) if r.size == size), None)
    if row is None:
        raise ValueError(f"{csv_path}无规格{size}；请提供{table}的年版及表/条款并填入CSV")
    dims = _dimensions(row)
    if kind in {"bolt", "nut"}:
        dims["hex_radius"] = Dimension(row.values["s"] / math.sqrt(3),
                                       "正六边形几何换算；" + row.source, row.status, "s/√3")
    if kind == "bolt":
        dims["length"] = Dimension(length, "用户指定头下公称杆长--length", "用户输入")
    return Part(kind, size, dims, ("简化画法：无倒角、圆角与公差；螺纹仅名义表示，未建模牙型。",
                                   "CSV中的示例假设不是标准尺寸；螺母d是简化光孔直径。"))


def _build_model(part: Part):
    from build123d import (Align, Box, Circle, Compound, Cylinder, Pos,
                          Rectangle, RegularPolygon, SlotOverall, extrude)
    v = {name: dim.value for name, dim in part.dimensions.items()}
    align = (Align.CENTER, Align.CENTER, Align.MIN)
    if part.kind == "key":
        b, h, length = v["b"], v["h"], v["length"]
        if part.variant == "B":
            return Box(length, b, h, align=align)
        if part.variant == "A":
            return extrude(SlotOverall(length, b), amount=h)
        profile = Pos(-b / 4, 0) * Rectangle(length - b / 2, b)
        profile += Pos((length - b) / 2, 0) * Circle(v["end_radius"])
        return extrude(profile, amount=h)
    if part.kind == "bearing":
        inner = extrude(Circle(v["inner_ring_D"] / 2) - Circle(v["d"] / 2), amount=v["B"])
        outer = extrude(Circle(v["D"] / 2) - Circle(v["outer_ring_d"] / 2), amount=v["B"])
        return Compound(children=[inner, outer])
    if part.kind == "washer":
        return extrude(Circle(v["d2"] / 2) - Circle(v["d1"] / 2), amount=v["h"])
    hexagon = RegularPolygon(v["hex_radius"], 6, rotation=30)
    if part.kind == "nut":
        return extrude(hexagon - Circle(v["d"] / 2), amount=v["m"])
    head = extrude(hexagon, amount=v["k"])
    return head + Pos(0, 0, -v["length"]) * Cylinder(v["d"] / 2, v["length"], align=align)


def generate_step(part: Part, path: str | Path):
    """导出已由工厂函数生成的Part；返回模型，写出.step.json追溯单。"""
    if part.kind == "thread":
        raise ValueError("thread只查基本尺寸，不生成实体螺纹")
    if part.kind == "key" and "length" not in part.dimensions:
        raise ValueError("生成平键必须提供--length")
    from build123d import export_step
    path = Path(path)
    model = _build_model(part)
    if not export_step(model, path):
        raise OSError(f"STEP导出失败：{path}")
    payload = {"kind": part.kind, "size": part.size, "variant": part.variant, "unit": "mm",
               "dimensions": {name: asdict(dim) for name, dim in part.dimensions.items()},
               "notes": part.notes, "step_file": path.name}
    path.with_suffix(path.suffix + ".json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return model


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("thread", help="螺纹基本尺寸")
    p.add_argument("size")
    p.add_argument("--csv", type=Path, help="用户螺距表，列size,pitch,source,status")
    p = commands.add_parser("key", help="平键截面与简化模型")
    p.add_argument("--shaft-d", required=True, type=float)
    p.add_argument("--length", type=float)
    p.add_argument("--type", choices=("A", "B", "C"), default="A")
    p.add_argument("--step", type=Path)
    p = commands.add_parser("bearing", help="轴承外形与简化双环")
    p.add_argument("size")
    p.add_argument("--step", type=Path)
    for kind in ("bolt", "nut", "washer"):
        p = commands.add_parser(kind, help="用户CSV尺寸")
        p.add_argument("--csv", type=Path, required=True)
        p.add_argument("--size", required=True)
        p.add_argument("--step", type=Path, required=True)
        if kind == "bolt":
            p.add_argument("--length", required=True, type=float)
    args = parser.parse_args(argv)
    try:
        if args.command == "thread":
            part = thread(args.size, args.csv)
        elif args.command == "key":
            part = key(args.shaft_d, args.length, args.type)
        elif args.command == "bearing":
            part = bearing(args.size)
        else:
            part = user_part(args.command, args.csv, args.size, getattr(args, "length", None))
        step_path = getattr(args, "step", None)
        if step_path is not None:
            generate_step(part, step_path)
    except (ValueError, OSError) as exc:
        parser.exit(2, f"错误：{exc}\n")
    print(f"{part.kind} {part.size} {part.variant}")
    for name, dim in part.dimensions.items():
        print(f"{name} = {dim.value:.3f} mm | {dim.source} | {dim.status}"
              + (f" | {dim.formula}" if dim.formula else "")
              + (f" | 公式：{dim.formula_status}" if dim.formula_status else ""))
    for note in part.notes:
        print(note)
    if step_path is not None:
        print(f"已输出：{step_path}；追溯单：{step_path}.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
