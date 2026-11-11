#!/usr/bin/env python3
"""从带出处的输入生成可复算的机械计算说明书；仅使用标准库。"""

import argparse
import hashlib
import json
import math
from pathlib import Path

VERSION = "1.0.0"
VERIFIED = "已核对（公开复现表）"
UNVERIFIED = "未核对原文"
STATUSES = (VERIFIED, UNVERIFIED, "用户输入", "示例假设")
BOOK = "濮良贵、陈国定、吴立言《机械设计》第九版"
# 每项为单位、中文含义。所有工程系数及许用值均来自输入。
FIELDS = {
    "bolt_tight_axial": {
        "F": ("N", "单个螺栓轴向工作载荷"), "F0": ("N", "初始预紧力"),
        "F1": ("N", "残余预紧力"), "chi": ("1", "相对刚度 χ"),
        "d1": ("mm", "用户定义的强度计算直径"), "As": ("mm²", "有效承载面积"),
        "sigma_s": ("MPa", "屈服强度 σs"), "S": ("1", "安全系数"),
    },
    "bolt_shear": {
        "F": ("N", "单个螺栓横向载荷"), "m": ("1", "受剪面数"),
        "d0": ("mm", "受剪杆径"), "delta_min": ("mm", "最小挤压高度 δmin"),
        "tau_allow": ("MPa", "许用切应力 [τ]"),
        "sigma_p_allow": ("MPa", "较弱材料许用挤压应力 [σp]"),
    },
    "key_flat": {
        "T": ("N·mm", "传递转矩"), "b": ("mm", "键宽"), "h": ("mm", "键高"),
        "L": ("mm", "键总长"), "d": ("mm", "轴径"),
        "sigma_p_allow": ("MPa", "许用挤压应力 [σp]"),
    },
    "shaft_torsion_estimate": {
        "P": ("kW", "传递功率"), "n": ("r/min", "转速"),
        "tau_allow": ("MPa", "许用扭转切应力 [τ]"), "d": ("mm", "选用轴径"),
    },
    "shaft_bending_torsion": {
        "M": ("N·mm", "合成弯矩幅值"), "T": ("N·mm", "转矩幅值"),
        "alpha": ("1", "折合系数 α"), "d": ("mm", "实心圆轴直径"),
        "sigma_allow": ("MPa", "许用弯曲应力 [σ−1b]"),
    },
    "gear_contact": {
        "ZE": ("MPa^0.5", "弹性系数 ZE"), "ZH": ("1", "节点区域系数 ZH"),
        "Zeps": ("1", "重合度系数 Zε"), "K": ("1", "总载荷系数"),
        "T1": ("N·mm", "小轮转矩"), "b": ("mm", "有效齿宽"),
        "d1": ("mm", "小轮分度圆直径"), "u": ("1", "大轮/小轮齿数比"),
        "sigma_H_allow": ("MPa", "配对齿轮较小许用接触应力 [σH]"),
    },
    "gear_bending": {
        "K": ("1", "总载荷系数"), "T1": ("N·mm", "小轮转矩"),
        "b": ("mm", "被校核轮有效齿宽"), "d1": ("mm", "小轮分度圆直径"),
        "m": ("mm", "直齿模数或斜齿法向模数 mn"), "YFa": ("1", "齿形系数"),
        "YSa": ("1", "应力修正系数"), "Yeps": ("1", "重合度系数 Yε"),
        "Ybeta": ("1", "螺旋角系数 Yβ"),
        "sigma_F_allow": ("MPa", "被校核轮许用弯曲应力 [σF]"),
    },
    "bearing_life": {
        "fp": ("1", "载荷系数"), "X": ("1", "径向动载荷系数"),
        "Y": ("1", "轴向动载荷系数"), "Fr": ("N", "径向载荷"),
        "Fa": ("N", "轴向载荷"), "C": ("N", "基本额定动载荷"),
        "n": ("r/min", "转速"), "Lh": ("h", "要求寿命"),
    },
}
CHAPTERS = dict(zip(FIELDS, (5, 5, 6, 15, 15, 10, 10, 13)))
CONFIG = {"key_flat": ("key_type", ("A", "B", "C")),
          "gear_contact": ("mesh", ("external", "internal")),
          "gear_bending": ("gear_type", ("spur", "helical")),
          "bearing_life": ("bearing_type", ("ball", "roller"))}


def validate(data):
    """唯一输入验证边界：汇总结构、出处、单位和公式定义域问题。"""
    errors = []
    if not isinstance(data, dict):
        raise ValueError("输入问题：\n- 根节点必须是对象")
    if set(data) - {"title", "checks"}:
        errors.append("根节点只允许 title、checks")
    if not isinstance(data.get("title"), str) or not data["title"].strip():
        errors.append("title 必须是非空字符串")
    checks = data.get("checks")
    if not isinstance(checks, list) or not checks:
        errors.append("checks 必须是非空数组")
        checks = []
    ids = set()
    for i, check in enumerate(checks):
        path = f"checks[{i}]"
        if not isinstance(check, dict):
            errors.append(f"{path} 必须是对象")
            continue
        for field in ("id", "name"):
            if not isinstance(check.get(field), str) or not check[field].strip():
                errors.append(f"{path}.{field} 必须是非空字符串")
        if isinstance(check.get("id"), str):
            if check["id"] in ids:
                errors.append(f"{path}.id 重复：{check['id']}")
            ids.add(check["id"])
        kind = check.get("type")
        if not isinstance(kind, str) or kind not in FIELDS:
            errors.append(f"{path}.type 未知；支持：{', '.join(FIELDS)}")
            continue
        allowed = {"id", "name", "type", "inputs"}
        if kind in CONFIG:
            field, choices = CONFIG[kind]
            allowed.add(field)
            if check.get(field) not in choices:
                errors.append(f"{path}.{field} 必须为 {' / '.join(choices)}")
        if set(check) - allowed:
            errors.append(f"{path} 不支持字段：{', '.join(sorted(set(check) - allowed))}")
        inputs = check.get("inputs")
        if not isinstance(inputs, dict):
            errors.append(f"{path}.inputs 必须是对象")
            continue
        expected = set(FIELDS[kind])
        required = expected.copy()
        if kind == "bolt_tight_axial":
            required -= {"F0", "F1", "d1", "As"}
            for pair in ({"F0", "F1"}, {"d1", "As"}):
                if len(pair & inputs.keys()) != 1:
                    errors.append(f"{path}.inputs 必须且只能提供 {' / '.join(sorted(pair))} 之一")
        if kind == "gear_bending" and check.get("gear_type") == "spur":
            expected.remove("Ybeta")
            required.remove("Ybeta")
        for key in sorted(required - inputs.keys()):
            errors.append(f"{path}.inputs.{key} 缺失")
        for key in sorted(inputs.keys() - expected):
            errors.append(f"{path}.inputs.{key} 不支持")
        valid = {}
        for key, record in inputs.items():
            item = f"{path}.inputs.{key}"
            if key not in expected:
                continue
            if not isinstance(record, dict):
                errors.append(f"{item} 必须包含 value/unit/source/status")
                continue
            if set(record) - {"value", "unit", "source", "status"}:
                errors.append(f"{item} 只允许 value/unit/source/status")
            if record.get("unit") != FIELDS[kind][key][0]:
                errors.append(f"{item}.unit 必须是 {FIELDS[kind][key][0]}，不自动换算")
            if not isinstance(record.get("source"), str) or not record["source"].strip():
                errors.append(f"{item}.source 必须是非空出处")
            if record.get("status") not in STATUSES:
                errors.append(f"{item}.status 必须是：{'、'.join(STATUSES)}")
            value = record.get("value")
            if type(value) not in (int, float) or not math.isfinite(value):
                errors.append(f"{item}.value 必须是有限数值（不接受布尔值）")
                continue
            nonnegative = ((kind == "bearing_life" and key in {"X", "Y", "Fr", "Fa"})
                           or (kind == "shaft_bending_torsion" and key in {"M", "T", "alpha"}))
            if value < 0 or (value == 0 and not nonnegative):
                errors.append(f"{item}.value 必须{'非负' if nonnegative else '大于零'}")
                continue
            valid[key] = value
        if "chi" in valid and not 0 < valid["chi"] < 1:
            errors.append(f"{path}.inputs.chi 必须在 (0, 1) 内")
        if "S" in valid and valid["S"] < 1:
            errors.append(f"{path}.inputs.S 不得小于 1")
        if kind == "bolt_shear" and "m" in valid and valid["m"] % 1:
            errors.append(f"{path}.inputs.m 受剪面数必须是正整数")
        if kind == "key_flat" and {"L", "b"} <= valid.keys():
            key_type = check.get("key_type")
            if key_type in ("A", "B", "C") and valid["L"] - {"A": 1, "B": 0, "C": 0.5}[key_type] * valid["b"] <= 0:
                errors.append(f"{path} 工作长度 l 必须大于零")
        if kind == "gear_contact" and "u" in valid:
            if valid["u"] < 1 or (check.get("mesh") == "internal" and valid["u"] <= 1):
                errors.append(f"{path}.inputs.u 外啮合须 ≥1，内啮合须 >1")
        if kind == "bearing_life" and {"X", "Y", "Fr", "Fa"} <= valid.keys():
            if valid["X"] * valid["Fr"] + valid["Y"] * valid["Fa"] <= 0:
                errors.append(f"{path} 当量动载荷 P 必须大于零")
    if errors:
        raise ValueError("输入问题：\n- " + "\n- ".join(errors))
    return data


def fmt(value):
    return format(value, ".4g")


def fmt_input(value):
    return str(value).removesuffix(".0")


def cell(value):
    """转义 Markdown 单元格，保持出处全文可见。"""
    return str(value).replace("&", "&amp;").replace("<", "&lt;").replace(
        ">", "&gt;").replace("|", "&#124;").replace("\r", "").replace("\n", "<br>")


def step(formula, substitution, value, unit):
    return dict(formula=formula, substitution=substitution, value=value, unit=unit)


def criterion(label, value, unit, allowable, relation="<="):
    ratio = (allowable / value if relation == ">=" else value / allowable) if allowable else None
    ok = value <= allowable if relation == "<=" else value >= allowable
    if relation == ">":
        ok = value > allowable
    return dict(label=label, value=value, unit=unit, allowable=allowable,
                relation=relation, ratio=ratio, status="PASS" if ok else "FAIL")


def calculate(data):
    """仅接收 validate 返回的已验证输入，不重复验证。"""
    results = []
    for check in data["checks"]:
        kind = check["type"]
        v = {key: item["value"] for key, item in check["inputs"].items()}
        s = {key: fmt(value) for key, value in v.items()}
        steps, rows, warnings = [], [], []
        source = f"{BOOK}第 {CHAPTERS[kind]} 章"
        if kind == "bolt_tight_axial":
            if "F1" in v:
                f0 = v["F1"] + (1 - v["chi"]) * v["F"]
                steps.append(step("F0 = F1 + (1−χ)F", f"{s['F1']}+(1−{s['chi']})×{s['F']}", f0, "N"))
            else:
                f0 = v["F0"]
            f1, f2 = f0 - (1 - v["chi"]) * v["F"], f0 + v["chi"] * v["F"]
            steps.extend([
                step("F1 = F0 − (1−χ)F", f"{fmt(f0)}−(1−{s['chi']})×{s['F']}", f1, "N"),
                step("F2 = F0 + χF", f"{fmt(f0)}+{s['chi']}×{s['F']}", f2, "N")])
            if "d1" in v:
                area = math.pi * v["d1"] ** 2 / 4
                steps.append(step("A = π d1²/4", f"π×{s['d1']}²/4", area, "mm²"))
            else:
                area = v["As"]
                steps.append(step("A = As", s["As"], area, "mm²"))
            sigma, limit = 1.3 * f2 / area, v["sigma_s"] / v["S"]
            steps.extend([
                step("[σ] = σs/S", f"{s['sigma_s']}/{s['S']}", limit, "MPa"),
                step("σca = 1.3 F2/A", f"1.3×{fmt(f2)}/{fmt(area)}", sigma, "MPa")])
            rows = [criterion("σca", sigma, "MPa", limit), criterion("残余预紧力 F1", f1, "N", 0, ">")]
            warnings.append("GB/T 196—2025 已删除 d1；D1 为内螺纹小径，d3 为外螺纹设计牙型小径。此处 d1 仅为用户定义的计算直径，不自动按公称螺纹查值；As 也须核实面积定义及 1.3 近似的适用性。")
            if f1 <= 0:
                warnings.append("接合面分离：残余预紧力不大于零，总拉力线性分配模型已超出适用范围，不能使用本应力值作合格证明。")
        elif kind == "bolt_shear":
            tau = v["F"] / (v["m"] * math.pi * v["d0"] ** 2 / 4)
            pressure = v["F"] / (v["d0"] * v["delta_min"])
            steps = [step("τ = F/(m π d0²/4)", f"{s['F']}/({s['m']}×π×{s['d0']}²/4)", tau, "MPa"),
                     step("σp = F/(d0 δmin)", f"{s['F']}/({s['d0']}×{s['delta_min']})", pressure, "MPa")]
            rows = [criterion("τ", tau, "MPa", v["tau_allow"]),
                    criterion("σp", pressure, "MPa", v["sigma_p_allow"])]
        elif kind == "key_flat":
            key_type = check["key_type"]
            deduction = {"A": 1, "B": 0, "C": 0.5}[key_type]
            length, k = v["L"] - deduction * v["b"], 0.5 * v["h"]
            length_formula = {"A": "l = L−b", "B": "l = L", "C": "l = L−b/2"}[key_type]
            pressure = 2 * v["T"] / (k * length * v["d"])
            steps = [step(length_formula, f"{s['L']}−{deduction}×{s['b']}", length, "mm"),
                     step("k = 0.5 h", f"0.5×{s['h']}", k, "mm"),
                     step("σp = 2 T_Nm ×10³/(k l d) = 2 T_Nmm/(k l d)",
                          f"2×({s['T']}/1000)×1000/({fmt(k)}×{fmt(length)}×{s['d']})", pressure, "MPa")]
            rows = [criterion("σp", pressure, "MPa", v["sigma_p_allow"])]
            warnings.append("k=0.5h 是教材近似假设（未核对原文）；本工具不内置键尺寸表，b、h、L 均须输入。")
        elif kind == "shaft_torsion_estimate":
            diameter = math.cbrt(9.55e6 * v["P"] / (0.2 * v["tau_allow"] * v["n"]))
            steps = [step("d_min = ∛(9.55×10⁶ P/(0.2 [τ] n))",
                          f"∛(9.55×10⁶×{s['P']}/(0.2×{s['tau_allow']}×{s['n']}))", diameter, "mm")]
            rows = [criterion("选用轴径 d", v["d"], "mm", diameter, ">=")]
            warnings.append("采用 Wt≈0.2d³ 的教学估算，未自动计入键槽、弯矩和结构修正。")
        elif kind == "shaft_bending_torsion":
            sigma = math.hypot(v["M"], v["alpha"] * v["T"]) / (0.1 * v["d"] ** 3)
            steps = [step("σca = √(M²+(αT)²)/(0.1 d³)",
                          f"√({s['M']}²+({s['alpha']}×{s['T']})²)/(0.1×{s['d']}³)", sigma, "MPa")]
            rows = [criterion("σca", sigma, "MPa", v["sigma_allow"])]
        elif kind == "gear_contact":
            sign = "+" if check["mesh"] == "external" else "−"
            mesh_factor = (v["u"] + (1 if sign == "+" else -1)) / v["u"]
            sigma = v["ZE"] * v["ZH"] * v["Zeps"] * math.sqrt(
                2 * v["K"] * v["T1"] / (v["b"] * v["d1"] ** 2) * mesh_factor)
            steps = [step(f"σH = ZE ZH Zε √(2 K T1/(b d1²) · (u{sign}1)/u)",
                          f"{s['ZE']}×{s['ZH']}×{s['Zeps']}×√(2×{s['K']}×{s['T1']}/({s['b']}×{s['d1']}²)×({s['u']}{sign}1)/{s['u']})", sigma, "MPa")]
            rows = [criterion("σH", sigma, "MPa", v["sigma_H_allow"])]
        elif kind == "gear_bending":
            helical = check["gear_type"] == "helical"
            sigma = 2 * v["K"] * v["T1"] / (v["b"] * v["d1"] * v["m"]) * v["YFa"] * v["YSa"] * v["Yeps"]
            if helical:
                sigma *= v["Ybeta"]
            steps = [step("σF = 2 K T1/(b d1 m) · YFa YSa Yε" + (" Yβ" if helical else ""),
                          f"2×{s['K']}×{s['T1']}/({s['b']}×{s['d1']}×{s['m']})×{s['YFa']}×{s['YSa']}×{s['Yeps']}" + (f"×{s['Ybeta']}" if helical else ""), sigma, "MPa")]
            rows = [criterion("σF", sigma, "MPa", v["sigma_F_allow"])]
        elif kind == "bearing_life":
            epsilon = 3 if check["bearing_type"] == "ball" else 10 / 3
            load = v["fp"] * (v["X"] * v["Fr"] + v["Y"] * v["Fa"])
            life = 1e6 / (60 * v["n"]) * (v["C"] / load) ** epsilon
            steps = [step("ε = 3（球）或 10/3（滚子）", "3" if epsilon == 3 else "10/3", epsilon, "1"),
                     step("P = fp (X Fr + Y Fa)", f"{s['fp']}×({s['X']}×{s['Fr']}+{s['Y']}×{s['Fa']})", load, "N"),
                     step("L10h = 10⁶/(60 n) · (C/P)^ε",
                          f"10⁶/(60×{s['n']})×({s['C']}/{fmt(load)})^({fmt(epsilon)})", life, "h")]
            rows = [criterion("L10h", life, "h", v["Lh"], ">=")]
            warnings.append("基本额定寿命与指数参照 GB/T 6391—2010 / ISO 281:2007；条款原文未核对，教材依据为第 13 章。未计算润滑、污染、可靠度修正或静强度。")
        if kind.startswith("gear_"):
            warnings.append("GB/T 3480—1997 已废止；现行系列包括 GB/T 3480.1—2019 等，本教学基本式未经现行各分册逐式核对；系数不查内置表。")
        unverified = [key for key, record in check["inputs"].items() if record["status"] != VERIFIED]
        if unverified:
            warnings.append("输入来源待核对：" + "、".join(unverified))
        warnings.append(f"公式来源：{source}；{UNVERIFIED}。PASS 只表示给定输入下通过本项判据。")
        results.append(dict(id=check["id"], name=check["name"], type=kind, source=source,
                            formula_status=UNVERIFIED, steps=steps, criteria=rows,
                            status="PASS" if all(row["status"] == "PASS" for row in rows) else "FAIL",
                            warnings=warnings))
    return results


def render(data, results, sha256, date=None):
    lines = [f"# {cell(data['title'])}", "", f"脚本版本：{VERSION}", f"输入文件 SHA-256：{sha256}"]
    if date is not None:
        lines.append(f"生成日期（用户传入）：{cell(date)}")
    lines += ["", "结果、许用值及代入值显示保留 4 位有效数字，利用率保留 3 位小数；输入表保留输入数值并省略末尾 .0。判定使用未舍入值；完整数值可用 --json 导出。",
              "利用率：上限判据为结果/许用值，下限判据为要求值/实际值；≤1 通过。F1>0 的零阈值判据不定义利用率。",
              "WARN 与数值 PASS/FAIL 分列；存在待核对来源时，数值通过不代表工程合规。", "", "## 汇总表", "",
              "| 校核 | 结果 | 许用值/要求 | 利用率 | 判定 |", "| --- | --- | --- | --- | --- |"]
    for check, result in zip(data["checks"], results):
        for row in result["criteria"]:
            ratio = "—" if row["ratio"] is None else format(row["ratio"], ".3f")
            lines.append(f"| {cell(check['id'])} {cell(check['name'])} / {row['label']} | {fmt(row['value'])} {row['unit']} | {cell(row['relation'])} {fmt(row['allowable'])} {row['unit']} | {ratio} | {row['status']} |")
    for check, result in zip(data["checks"], results):
        lines += ["", f"## {cell(check['id'])} {cell(check['name'])}（{result['status']}）", "",
                  f"类型：{check['type']}；公式出处：{result['source']}；状态：{result['formula_status']}。"]
        if check["type"] in CONFIG:
            field, _ = CONFIG[check["type"]]
            lines.append(f"模型选择（用户输入）：{field} = {check[field]}")
        lines += ["", "| 符号 | 含义 | 值 | 单位 | 出处 | 状态 |", "| --- | --- | --- | --- | --- | --- |"]
        for key, record in check["inputs"].items():
            lines.append(f"| {key} | {FIELDS[check['type']][key][1]} | {fmt_input(record['value'])} | {record['unit']} | {cell(record['source'])} | {record['status']} |")
        lines += ["", "### 公式与代入", ""]
        for item in result["steps"]:
            lines += [f"公式：{item['formula']}", "",
                      f"代入：{item['substitution']} = {fmt(item['value'])} {item['unit']}", ""]
        for row in result["criteria"]:
            ratio = "不适用" if row["ratio"] is None else format(row["ratio"], ".3f")
            lines.append(f"判据：{row['label']} = {fmt(row['value'])} {row['unit']} {row['relation']} {fmt(row['allowable'])} {row['unit']}；利用率 {ratio}；{row['status']}。")
        lines += ["", *[f"- WARN：{cell(warning)}" for warning in result["warnings"]]]
    lines += ["", "## 数据来源核对清单", "", "以下逐项列出所有非“已核对（公开复现表）”输入；公式均为“未核对原文”，也须按各节出处核查。", "",
              "| 校核 | 输入 | 值 | 单位 | 出处 | 状态 |", "| --- | --- | --- | --- | --- | --- |"]
    for check in data["checks"]:
        for key, record in check["inputs"].items():
            if record["status"] != VERIFIED:
                lines.append(f"| {cell(check['id'])} | {key} | {fmt_input(record['value'])} | {record['unit']} | {cell(record['source'])} | {record['status']} |")
    failed = [result["id"] for result in results if result["status"] == "FAIL"]
    lines += ["", "结论：" + ("全部通过（仅指所列模型及输入下的数值判据，WARN 仍须处理）。" if not failed else "未通过：" + "、".join(map(cell, failed)) + "。"), ""]
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="生成带来源与逐式代入的机械计算说明书")
    parser.add_argument("input", type=Path, help="输入 JSON 文件")
    parser.add_argument("-o", required=True, type=Path, help="Markdown 输出文件")
    parser.add_argument("--json", type=Path, help="可选：机器可读结果文件")
    parser.add_argument("--date", help="可选：原样显示的生成日期；默认省略，便于复现")
    args = parser.parse_args(argv)
    paths = [args.input.resolve(), args.o.resolve()]
    if args.json:
        paths.append(args.json.resolve())
    if len(set(paths)) != len(paths):
        parser.error("输入、Markdown 输出、JSON 输出必须为不同文件")
    try:
        raw = args.input.read_bytes()
        data = validate(json.loads(raw))
        results = calculate(data)
        digest = hashlib.sha256(raw).hexdigest()
        report = render(data, results, digest, args.date)
        args.o.write_text(report, encoding="utf-8")
        if args.json:
            output = dict(script_version=VERSION, input_sha256=digest, input=data, results=results)
            if args.date is not None:
                output["date"] = args.date
            args.json.write_text(json.dumps(output, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    except (OSError, ValueError, ArithmeticError) as exc:
        parser.exit(2, f"错误：{exc}\n")
    print(f"已生成 {args.o}；PASS {sum(r['status'] == 'PASS' for r in results)}/{len(results)}；WARN 见报告。")


if __name__ == "__main__":
    main()
