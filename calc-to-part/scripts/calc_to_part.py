#!/usr/bin/env python3
"""将计算引用解析为尺寸，生成阶梯轴、配套平键和来源记录。"""
import argparse
import csv
import hashlib
import json
import math
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

DATA = Path(__file__).resolve().parents[2] / "gb-standard-parts" / "data"
STATUSES = {"已核对（公开复现表）", "未核对原文", "用户输入", "示例假设"}
VERSION = "1.0.0"


@dataclass
class Dimension:
    value: float
    unit: str
    source: str
    status: str
    origin: dict
    length_series: dict | None = None


@dataclass
class Segment:
    length: Dimension
    diameter_mm: Dimension


@dataclass
class Keyway:
    segment_index: int
    key_type: str
    b: Dimension
    h: Dimension
    t1: Dimension
    length: Dimension


@dataclass
class Resolved:
    name: str
    segments: list[Segment]
    keyways: list[Keyway]
    chamfer: Dimension
    linked_checks: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)
    tables: dict = field(default_factory=dict)
    input_sha256: str | None = None
    calc_script_version: str | None = None


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fields(value, required, optional=()):
    require(isinstance(value, dict), "记录必须是 JSON 对象")
    require(set(required) <= value.keys() and value.keys() <= set(required) | set(optional),
            f"字段错误：必需 {', '.join(required)}；可选 {', '.join(optional)}")


def number(value, label, zero=False):
    require(type(value) in (int, float) and math.isfinite(value), f"{label} 必须为有限数值")
    require(value >= 0 if zero else value > 0, f"{label} 必须{'非负' if zero else '为正'}")
    return float(value)


def resolve(spec, calc=None, allow_fail=False):
    """唯一输入边界；返回供建模和记录共用的已解析尺寸。"""
    fields(spec, ("name", "segments", "keyways", "chamfer"), ("use_key_length_series",))
    require(isinstance(spec["name"], str) and re.fullmatch(r"[\w-]+", spec["name"]),
            "name 只能含文字、数字、下划线和连字符")
    require(isinstance(spec["segments"], list) and spec["segments"], "segments 必须是非空数组")
    require(isinstance(spec["keyways"], list), "keyways 必须是数组")
    use_series = spec.get("use_key_length_series", True)
    require(type(use_series) is bool, "use_key_length_series 必须为布尔值")
    checks, results, linked, tables = {}, {}, {}, {}
    if calc is not None:
        fields(calc, ("script_version", "input_sha256", "input", "results"), ("date",))
        require(isinstance(calc["input_sha256"], str) and
                re.fullmatch(r"[0-9a-f]{64}", calc["input_sha256"]), "calc input_sha256 格式错误")
        require(isinstance(calc["script_version"], str), "calc script_version 必须为字符串")
        require(isinstance(calc["input"], dict) and isinstance(calc["input"].get("checks"), list)
                and isinstance(calc["results"], list), "calc 缺少 input.checks / results 数组")
        for rows, target in ((calc["input"]["checks"], checks), (calc["results"], results)):
            for row in rows:
                require(isinstance(row, dict) and isinstance(row.get("id"), str), "calc 校核缺少 id")
                require(row["id"] not in target, f"calc 重复 id：{row['id']}")
                target[row["id"]] = row

    def dimension(raw, label, table=None, column=None, zero=False):
        origin = {"kind": "user"}
        if isinstance(raw, dict) and "from_calc" in raw:
            fields(raw, ("from_calc",))
            ref = raw["from_calc"]
            require(isinstance(ref, str) and "." in ref, f"{label} 引用格式应为 id.name")
            check_id, name = ref.rsplit(".", 1)
            require(check_id in checks and check_id in results, f"{label} 缺少 calc id：{check_id}")
            check, result = checks[check_id], results[check_id]
            require(result.get("status") in ("PASS", "FAIL"), f"{check_id} 缺少 PASS/FAIL")
            require(result["status"] != "FAIL" or allow_fail, f"{check_id} 为 FAIL；需显式 --allow-fail")
            require(isinstance(check.get("inputs"), dict) and isinstance(result.get("steps"), list),
                    f"{check_id} 缺少 inputs / steps")
            candidates = [r for r in result["steps"] if isinstance(r, dict)
                          and str(r.get("formula", "")).split("=", 1)[0].strip() == name]
            if name in check["inputs"]:
                raw = check["inputs"][name]
            else:
                require(len(candidates) == 1, f"{label} 缺少或重名 calc result：{ref}")
                require(isinstance(result.get("source"), str) and result["source"].strip(),
                        f"{check_id} 缺少结果公式出处")
                raw = {"value": candidates[0].get("value"), "unit": candidates[0].get("unit"),
                       "source": result["source"] + "；" + candidates[0]["formula"],
                       "status": result.get("formula_status")}
            linked[check_id] = dict(status=result["status"], allow_fail=result["status"] == "FAIL",
                                    warnings=result.get("warnings", []))
            origin = dict(kind="calc", check_id=check_id, name=name)
        elif isinstance(raw, dict) and "from_key_table" in raw:
            fields(raw, ("from_key_table",))
            require(raw["from_key_table"] is True and table is not None and column in ("b", "h", "t1"),
                    f"{label} 不可使用 from_key_table")
            raw = dict(value=float(table[column]), unit="mm", source=table["source"], status=table["status"])
            origin = dict(kind="table", file="keys_gbt1095.csv", row=table["row"], column=column,
                          diameter_interval=f"({table['d_min']}, {table['d_max']}]")
        fields(raw, ("value", "unit", "source", "status"))
        require(raw["unit"] == "mm", f"{label} 单位不匹配：需要 mm，收到 {raw['unit']}")
        require(isinstance(raw["source"], str) and raw["source"].strip(), f"{label} source 不能为空")
        require(isinstance(raw["status"], str) and raw["status"] in STATUSES, f"{label} status 无效")
        return Dimension(number(raw["value"], label, zero), "mm", raw["source"], raw["status"], origin)

    segments = []
    for i, raw in enumerate(spec["segments"]):
        fields(raw, ("length", "diameter_mm"))
        segments.append(Segment(dimension(raw["length"], f"轴段{i}长度"),
                                dimension(raw["diameter_mm"], f"轴段{i}直径")))
    chamfer = dimension(spec["chamfer"], "chamfer", zero=True)
    require(chamfer.value < min(segments[0].diameter_mm.value / 2, segments[-1].diameter_mm.value / 2,
                                segments[0].length.value, segments[-1].length.value), "倒角超过端段半径或长度")
    if len(segments) == 1:
        require(2 * chamfer.value < segments[0].length.value, "两端倒角在单轴段内重叠")
    keyways, used, warnings, section_rows, length_rows = [], set(), [], None, None
    for i, raw in enumerate(spec["keyways"]):
        fields(raw, ("segment_index", "key_type", "b", "h", "t1", "length"))
        index = raw["segment_index"]
        require(type(index) is int and 0 <= index < len(segments), "segment_index 超出范围（从0开始）")
        require(index not in used, "每个轴段只支持一个居中键槽")
        used.add(index)
        require(isinstance(raw["key_type"], str) and raw["key_type"] in ("A", "B", "C"), "key_type 只能为 A/B/C")
        seg = segments[index]
        table = None
        if any(isinstance(raw[k], dict) and "from_key_table" in raw[k] for k in ("b", "h", "t1")):
            if section_rows is None:
                path = DATA / "keys_gbt1095.csv"
                with path.open(encoding="utf-8-sig", newline="") as f:
                    section_rows = [dict(row, row=n) for n, row in enumerate(csv.DictReader(f), 2)]
                tables[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
            table = next((r for r in section_rows if float(r["d_min"]) < seg.diameter_mm.value <= float(r["d_max"])), None)
            require(table is not None, f"轴径 {seg.diameter_mm.value} 不在键槽表范围内")
        kw = Keyway(index, raw["key_type"], *(dimension(raw[k], f"键槽{i}.{k}", table, k) for k in ("b", "h", "t1", "length")))
        require(kw.length.value <= seg.length.value, "键长不能超过轴段长度")
        require(kw.b.value < seg.diameter_mm.value, "键宽必须小于轴径")
        require(kw.t1.value < seg.diameter_mm.value / 2, "t1 必须小于轴段半径")
        require(kw.t1.value < kw.h.value, "t1 必须小于键高 h")
        require(kw.length.value > kw.b.value, "本工具要求键长大于键宽")
        # 保证平底确实覆盖全槽宽，而非与圆柱侧面穿透。
        require(kw.b.value / 2 < math.sqrt(seg.diameter_mm.value * kw.t1.value - kw.t1.value ** 2),
                "键槽底面未覆盖全槽宽，请检查 b/t1/轴径")
        refs = {d.origin["check_id"] for d in (kw.b, kw.h, kw.length, kw.t1, seg.diameter_mm)
                if d.origin["kind"] == "calc"}
        for check_id in refs:
            check = checks[check_id]
            if check.get("type") == "key_flat":
                require(check.get("key_type") == kw.key_type, f"{check_id} 键型与计算不一致")
                for k, actual in (("b", kw.b.value), ("h", kw.h.value), ("L", kw.length.value), ("d", seg.diameter_mm.value)):
                    expected = dimension({"from_calc": f"{check_id}.{k}"}, f"{check_id}.{k}")
                    require(actual == expected.value, f"{check_id}.{k} 与实际键/轴尺寸不一致，须重算")
        if use_series:
            if length_rows is None:
                path = DATA / "key_lengths_gbt1096.csv"
                with path.open(encoding="utf-8-sig", newline="") as f:
                    length_rows = [dict(row, row=n) for n, row in enumerate(csv.DictReader(f), 2)]
                tables[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
            row = next((r for r in length_rows if float(r["length"]) == kw.length.value), None)
            require(row is not None, "键长不在 GB/T 1096 CSV 系列内；不自动圆整")
            series = dimension({k: kw.length.value if k == "value" else "mm" if k == "unit" else row[k]
                                for k in ("value", "unit", "source", "status")}, "键长系列")
            kw.length.length_series = dict(file="key_lengths_gbt1096.csv", row=row["row"],
                                           source=series.source, status=series.status)
        else:
            warnings.append(f"键槽{i}：未使用 GB/T 1096 长度系列 CSV，键长未核对")
        keyways.append(kw)
    for seg in segments:
        if seg.diameter_mm.origin["kind"] == "calc":
            ref = seg.diameter_mm.origin["check_id"]
            if checks[ref].get("type") == "shaft_torsion_estimate":
                minimum = dimension({"from_calc": f"{ref}.d_min"}, "计算最小轴径")
                require(minimum.value <= seg.diameter_mm.value, "计算最小轴径大于实际轴段直径")
                linked[ref]["minimum_diameter"] = asdict(minimum)
    return Resolved(spec["name"], segments, keyways, chamfer, linked, warnings, tables,
                    calc["input_sha256"] if calc else None, calc["script_version"] if calc else None)


def profile(length, width, kind):
    """轴向 X、宽度 Y；轴槽与配套键共用同一轮廓。"""
    from build123d import Circle, Pos, Rectangle, SlotOverall
    if kind == "A":
        return SlotOverall(length, width)
    if kind == "B":
        return Rectangle(length, width)
    return (Pos(-width / 4, 0) * Rectangle(length - width / 2, width)
            + Pos((length - width) / 2, 0) * Circle(width / 2))


def build_models(part):
    """仅接收 resolve 的结果；不从 CAD 或其他项目导入实现。"""
    from build123d import Align, Axis, Cylinder, Pos, Rot, chamfer, extrude
    shaft, start, starts = None, 0, []
    for seg in part.segments:
        starts.append(start)
        cylinder = Pos(start, 0, 0) * Rot(0, 90, 0) * Cylinder(
            seg.diameter_mm.value / 2, seg.length.value, align=(Align.CENTER, Align.CENTER, Align.MIN))
        shaft = cylinder if shaft is None else shaft + cylinder
        start += seg.length.value
    if part.chamfer.value:
        # 旋转后的左端圆边坐标约为 ±2.8e-15，精确零区间会漏选。
        edges = (shaft.edges().filter_by_position(Axis.X, -1e-6, 1e-6)
                 + shaft.edges().filter_by_position(Axis.X, start - 1e-6, start + 1e-6))
        shaft = chamfer(edges, length=part.chamfer.value)
    models = {}
    for i, kw in enumerate(part.keyways):
        seg = part.segments[kw.segment_index]
        outline = profile(kw.length.value, kw.b.value, kw.key_type)
        # 从圆柱顶面量 t1，向上切穿；键在独立局部坐标中输出。
        shaft -= Pos(starts[kw.segment_index] + seg.length.value / 2, 0,
                     seg.diameter_mm.value / 2 - kw.t1.value) * extrude(outline, amount=seg.diameter_mm.value)
        models[f"{part.name}_key_{i + 1}"] = extrude(outline, amount=kw.h.value)
    return {part.name: shaft, **models}


def write_outputs(part, models, outdir, provenance):
    from build123d import export_step
    outdir.mkdir(parents=True, exist_ok=True)
    dims = {f"segments[{i}].{k}": asdict(getattr(seg, k)) for i, seg in enumerate(part.segments)
            for k in ("length", "diameter_mm")}
    dims["chamfer"] = asdict(part.chamfer)
    for i, kw in enumerate(part.keyways):
        dims.update({f"keyways[{i}].{k}": asdict(getattr(kw, k)) for k in ("b", "h", "t1", "length")})
    lines = ["# 尺寸来源表", "", f"计算输入 SHA-256：{part.input_sha256 or '未使用计算文件'}", "",
             "轴沿 +X，键槽沿 +Z 切入并在轴段居中；平键使用独立局部坐标。倒角只用于轴两端。",
             "", "| 零件 / 尺寸 | 值 | 单位 | 来源入口 | 出处 | 状态 |", "| --- | --- | --- | --- | --- | --- |"]
    for index, (name, model) in enumerate(models.items()):
        require(model.is_valid and len(model.solids()) == 1, f"{name} 未生成有效单实体")
        selected = dims if index == 0 else {k: v for k, v in dims.items() if k.startswith(f"keyways[{index - 1}].")}
        record = dict(script_version=VERSION, part=name, step=f"{name}.step", **provenance,
                      calc_input_sha256=part.input_sha256, calc_script_version=part.calc_script_version,
                      linked_checks=part.linked_checks, warnings=part.warnings, tables=part.tables,
                      keyways=[dict(segment_index=k.segment_index, key_type=k.key_type) for k in part.keyways],
                      dimensions=selected)
        require(export_step(model, outdir / f"{name}.step"), f"{name} STEP 导出失败")
        (outdir / f"{name}.trace.json").write_text(json.dumps(record, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        for key, dim in selected.items():
            cells = [f"{name} / {key}", str(dim["value"]), dim["unit"],
                     json.dumps(dim["origin"], ensure_ascii=False), dim["source"], dim["status"]]
            lines.append("| " + " | ".join(s.replace("|", "\\|").replace("\n", " ") for s in cells) + " |")
            if dim["length_series"]:
                series = dim["length_series"]
                cells = [f"{name} / {key} 系列核对", str(dim["value"]), "mm",
                         f"table / {series['file']} / row {series['row']}", series["source"], series["status"]]
                lines.append("| " + " | ".join(s.replace("|", "\\|").replace("\n", " ") for s in cells) + " |")
    lines += ["", "## 关联校核", "", *[f"- {k}：{v['status']}；允许失败：{'是' if v['allow_fail'] else '否'}" for k, v in part.linked_checks.items()],
              "", *[f"- WARN：{w}" for w in part.warnings], "", "仅为名义几何，用户仍对工程结果负责。", ""]
    (outdir / "尺寸来源表.md").write_text("\n".join(lines), encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", type=Path)
    parser.add_argument("--calc", type=Path)
    parser.add_argument("-o", required=True, type=Path)
    parser.add_argument("--allow-fail", action="store_true")
    args = parser.parse_args(argv)
    try:
        raw = args.spec.read_bytes()
        calc_raw = args.calc.read_bytes() if args.calc else None
        part = resolve(json.loads(raw), json.loads(calc_raw) if calc_raw is not None else None, args.allow_fail)
        provenance = dict(spec=os.path.relpath(args.spec, args.o), spec_sha256=hashlib.sha256(raw).hexdigest(),
                          calc=os.path.relpath(args.calc, args.o) if args.calc else None,
                          calc_results_sha256=hashlib.sha256(calc_raw).hexdigest() if calc_raw is not None else None)
        write_outputs(part, build_models(part), args.o, provenance)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        parser.exit(2, f"错误：{exc}\n")
    for warning in part.warnings:
        print(f"WARN：{warning}")
    print(f"已生成 {1 + len(part.keyways)} 个 STEP、追溯单和尺寸来源表。")


if __name__ == "__main__":
    main()
