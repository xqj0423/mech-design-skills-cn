"""只使用带出处的输入偏差计算配合；不内置标准表。"""

import argparse
import csv
import json
from decimal import Decimal, InvalidOperation
from pathlib import Path


STATUSES = {"已核对（公开复现表）", "未核对原文", "用户输入", "示例假设"}
SYMBOLS = ("ES", "EI", "es", "ei")
CSV_COLUMNS = ("nominal_min_exclusive", "nominal_max_inclusive", "code",
               "upper_um", "lower_um", "source", "status")


def number(value, label):
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise ValueError(f"{label} 必须是有限十进制数")
    try:
        result = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError(f"{label} 必须是有限十进制数") from exc
    if not result.is_finite():
        raise ValueError(f"{label} 必须是有限十进制数")
    return result


def metadata(record, label):
    if not isinstance(record, dict):
        raise ValueError(f"{label} 必须是包含 source/status 的记录")
    if not isinstance(record.get("source"), str) or not record["source"].strip():
        raise ValueError(f"{label} 缺少非空 source（标准号、年份及表/条款，或教材章节）")
    if not isinstance(record.get("status"), str) or record["status"] not in STATUSES:
        raise ValueError(f"{label} 缺少或使用未知 status；仅允许：{'、'.join(sorted(STATUSES))}")


def validate_input(raw):
    """JSON 入口验证一次，返回包含 Decimal 的计算输入。"""
    if not isinstance(raw, dict):
        raise ValueError("JSON 顶层必须是对象")
    if raw.get("unit") != "µm":
        raise ValueError("偏差单位 unit 必须为 µm；公称尺寸 nominal_mm 单独使用 mm")
    data = {"nominal_mm": number(raw["nominal_mm"], "nominal_mm"), "unit": "µm"}
    if data["nominal_mm"] <= 0:
        raise ValueError("公称尺寸 nominal_mm 必须 > 0")
    for key in ("hole_code", "shaft_code"):
        if not isinstance(raw.get(key), str) or not raw[key].strip():
            raise ValueError(f"缺少非空 {key}")
        data[key] = raw[key].strip()
    for symbol in SYMBOLS:
        record = raw[symbol]
        metadata(record, symbol)
        if "unit" in record and record["unit"] != "µm":
            raise ValueError(f"{symbol} 单位必须为 µm")
        data[symbol] = {**record, "value": number(record["value"], symbol)}
    if data["ES"]["value"] < data["EI"]["value"] or data["es"]["value"] < data["ei"]["value"]:
        raise ValueError("上偏差必须 ≥ 下偏差（ES ≥ EI，es ≥ ei）")
    if "requirement" in raw:
        req = raw["requirement"]
        metadata(req, "requirement")
        if req.get("type") not in ("clearance", "interference"):
            raise ValueError("requirement.type 必须为 clearance 或 interference")
        if "unit" in req and req["unit"] != "µm":
            raise ValueError("requirement 单位必须为 µm")
        low = number(req["min_um"], "requirement.min_um")
        high = number(req["max_um"], "requirement.max_um")
        if not 0 <= low <= high:
            raise ValueError("要求范围必须满足 0 ≤ min_um ≤ max_um")
        data["requirement"] = {**req, "min_um": low, "max_um": high}
    return data


def lookup_input(path, size, hole, shaft):
    """CSV 入口验证各行，返回已验证的查表输入。"""
    size = number(size, "size")
    if size <= 0:
        raise ValueError("公称尺寸 size 必须 > 0")
    matches = {code: [] for code in (hole, shaft)}
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if tuple(reader.fieldnames or ()) != CSV_COLUMNS:
            raise ValueError(f"CSV 表头必须为：{','.join(CSV_COLUMNS)}；偏差列单位为 µm")
        for index, row in enumerate(reader, 2):
            label = f"CSV 第 {index} 行"
            metadata(row, label)
            low = number(row["nominal_min_exclusive"], label + " 尺寸下界")
            high = number(row["nominal_max_inclusive"], label + " 尺寸上界")
            upper = number(row["upper_um"], label + " 上偏差")
            lower = number(row["lower_um"], label + " 下偏差")
            if not 0 <= low < high or upper < lower or not row["code"].strip():
                raise ValueError(f"{label} 需满足 0 ≤ 尺寸下界 < 上界、上偏差 ≥ 下偏差且 code 非空")
            code = row["code"].strip()
            if code in matches and low < size <= high:
                matches[code].append((upper, lower, row))
    raw = {"nominal_mm": size, "unit": "µm", "hole_code": hole, "shaft_code": shaft}
    for code, symbols in ((hole, ("ES", "EI")), (shaft, ("es", "ei"))):
        if not matches[code]:
            raise ValueError(f"未找到 Φ{fmt(size)} {code}；请提供 GB/T 1800.2 极限偏差表中该尺寸段、该代号的表页并填入 CSV")
        if len(matches[code]) != 1:
            raise ValueError(f"Φ{fmt(size)} {code} 命中多行，请修正重复或重叠尺寸段")
        upper, lower, row = matches[code][0]
        for symbol, value in zip(symbols, (upper, lower)):
            raw[symbol] = {"value": value, "source": row["source"], "status": row["status"]}
    # The selected records have already been validated at the CSV boundary.
    return raw


def fmt(value):
    text = format(value, "f")
    return (text.rstrip("0").rstrip(".") if "." in text else text) if value else "0"


def calculate(data):
    """内部仅接收已经验证的输入。结果保留有符号孔减轴差。"""
    size = data["nominal_mm"]
    ES, EI, es, ei = (data[s]["value"] for s in SYMBOLS)
    th, ts = ES - EI, es - ei
    xmin, xmax = EI - es, ES - ei
    kind = "clearance" if EI >= es else "interference" if ES <= ei else "transition"
    bases = []
    if EI == 0:
        bases.append("基孔制候选（EI=0，对应 H 的零下偏差条件）")
    if es == 0:
        bases.append("基轴制候选（es=0，对应 h 的零上偏差条件）")
    result = {"Dmax_mm": size + ES / 1000, "Dmin_mm": size + EI / 1000,
              "dmax_mm": size + es / 1000, "dmin_mm": size + ei / 1000,
              "Th_um": th, "Ts_um": ts, "Tf_um": th + ts,
              "Xmin_um": xmin, "Xmax_um": xmax, "Ymin_um": -xmax, "Ymax_um": -xmin,
              "fit_type": kind, "basis": bases, "identity_ok": th + ts == abs(xmax - xmin)}
    if "requirement" in data:
        req = data["requirement"]
        low, high = (xmin, xmax) if req["type"] == "clearance" else (-xmax, -xmin)
        result["requirement_result"] = "PASS" if req["min_um"] <= low <= high <= req["max_um"] else "FAIL"
    return result


def render(data, result):
    size = fmt(data["nominal_mm"])
    ES, EI, es, ei = (fmt(data[s]["value"]) for s in SYMBOLS)
    r = {key: fmt(value) if isinstance(value, Decimal) else value for key, value in result.items()}
    kind = {"clearance": "间隙配合", "interference": "过盈配合", "transition": "过渡配合"}[r["fit_type"]]
    lines = ["# 孔轴配合计算报告", "", f"公称尺寸：D=d={size} mm（用户输入）；孔代号：{data['hole_code']}；轴代号：{data['shaft_code']}。",
             "", "偏差及配合差单位为 µm，极限尺寸单位为 mm；1 mm = 1000 µm。",
             "X=孔−轴：正值为间隙，负值为过盈；Y=轴−孔=−X。Y 的负值表示间隙。",
             "零间隙计入间隙配合；若两判据同时成立（全为零宽公差带且相接），优先归间隙配合。",
             "", "## 偏差与出处", "", "| 符号 | 偏差 / µm | 来源 | 核对状态 |", "| --- | ---: | --- | --- |"]
    for symbol in SYMBOLS:
        rec = data[symbol]
        source = rec["source"].replace("|", "\\|").replace("\r", " ").replace("\n", " ")
        lines.append(f"| {symbol} | {fmt(rec['value'])} | {source} | {rec['status']} |")
    lines += ["", "仅做来源字段完整性检查，不鉴定原表真实性；示例假设不得用作工程标准值。",
              "", "## 极限尺寸与公差", "",
              f"- Dmax = D + ES/1000 = {size} + ({ES})/1000 = {r['Dmax_mm']} mm",
              f"- Dmin = D + EI/1000 = {size} + ({EI})/1000 = {r['Dmin_mm']} mm",
              f"- dmax = d + es/1000 = {size} + ({es})/1000 = {r['dmax_mm']} mm",
              f"- dmin = d + ei/1000 = {size} + ({ei})/1000 = {r['dmin_mm']} mm",
              f"- Th = ES − EI = ({ES}) − ({EI}) = {r['Th_um']} µm",
              f"- Ts = es − ei = ({es}) − ({ei}) = {r['Ts_um']} µm",
              "", "## 配合差与判定", "",
              f"- 有符号最大差 Xmax = ES − ei = ({ES}) − ({ei}) = {r['Xmax_um']} µm",
              f"- 有符号最小差 Xmin = EI − es = ({EI}) − ({es}) = {r['Xmin_um']} µm",
              f"- Ymax = es − EI = ({es}) − ({EI}) = {r['Ymax_um']} µm",
              f"- Ymin = ei − ES = ({ei}) − ({ES}) = {r['Ymin_um']} µm",
              f"- 判据：EI ≥ es，即 ({EI}) ≥ ({es})；否则 ES ≤ ei，即 ({ES}) ≤ ({ei})；否则为过渡配合。结果：**{kind}**。",
              f"- Tf = Th + Ts = {r['Th_um']} + {r['Ts_um']} = {r['Tf_um']} µm",
              f"- |Xmax − Xmin| = |({r['Xmax_um']}) − ({r['Xmin_um']})| = {fmt(abs(result['Xmax_um'] - result['Xmin_um']))} µm；Tf 恒等检查：{'PASS' if r['identity_ok'] else 'FAIL'}。"]
    if r["fit_type"] == "clearance":
        lines.append(f"- 实际间隙范围：[Xmin, Xmax] = [{r['Xmin_um']}, {r['Xmax_um']}] µm。")
    elif r["fit_type"] == "interference":
        lines.append(f"- 实际过盈量范围：[Ymin, Ymax] = [{r['Ymin_um']}, {r['Ymax_um']}] µm（过盈量取非负值）。")
    else:
        lines.append(f"- 可能最大间隙 Xmax={r['Xmax_um']} µm，最大过盈量 Ymax={r['Ymax_um']} µm；Tf=Xmax+Ymax={r['Xmax_um']}+{r['Ymax_um']}={r['Tf_um']} µm。")
    lines += ["", "## 基准制识别", "", "；".join(r["basis"]) if r["basis"] else "未检出 EI=0 或 es=0 的基准制条件。",
              "仅依据所给偏差识别候选，不按代号字母查表，也不确认整个设计采用的基准制。", "", "## 用户要求", ""]
    if "requirement" in data:
        req = data["requirement"]
        a, b = (r["Xmin_um"], r["Xmax_um"]) if req["type"] == "clearance" else (r["Ymin_um"], r["Ymax_um"])
        label = "间隙" if req["type"] == "clearance" else "过盈量"
        lines += [f"要求{label}范围：[{fmt(req['min_um'])}, {fmt(req['max_um'])}] µm；计算范围：[{a}, {b}] µm。",
                  f"检查整个计算区间包含于要求区间（含端点）：{fmt(req['min_um'])} ≤ {a} ≤ {b} ≤ {fmt(req['max_um'])}，**{r['requirement_result']}**。",
                  f"要求来源：{req['source']}；状态：{req['status']}。"]
    else:
        lines.append("未提供要求范围，不作要求 PASS/FAIL 判定。")
    lines += ["", "## 局限与免责声明", "", "仅计算所给孔轴偏差的尺寸配合；不含几何公差、表面粗糙度、温度影响及配合选型建议。数值 PASS 不代表来源已核实或工程合格，用户仍对输入、适用性和工程结果负责。", ""]
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="孔轴配合计算；偏差仅接受用户数据，单位 µm")
    parser.add_argument("input", help="JSON 文件或 lookup 子命令")
    parser.add_argument("--csv", help="lookup 的用户偏差表；*_um 列单位 µm")
    parser.add_argument("--size", help="lookup 公称尺寸，mm")
    parser.add_argument("--hole", help="lookup 孔代号（区分大小写）")
    parser.add_argument("--shaft", help="lookup 轴代号（区分大小写）")
    parser.add_argument("-o", required=True, help="输出中文 Markdown")
    parser.add_argument("--json", help="另存可复算 JSON（十进制数以字符串保存）")
    args = parser.parse_args(argv)
    source = args.csv if args.input == "lookup" else args.input
    paths = [Path(name) for name in (source, args.o, args.json) if name is not None]
    try:
        for i, path in enumerate(paths):
            for other in paths[:i]:
                if path.resolve() == other.resolve() or (
                    path.exists() and other.exists() and path.samefile(other)
                ):
                    parser.error("输入和输出须为不同文件 (use different files)")
        if args.input == "lookup":
            if not all((args.csv, args.size, args.hole, args.shaft)):
                raise ValueError("lookup 必须提供 --csv、--size、--hole、--shaft")
            data = lookup_input(args.csv, args.size, args.hole, args.shaft)
        else:
            if any((args.csv, args.size, args.hole, args.shaft)):
                raise ValueError("--csv、--size、--hole、--shaft 仅用于 lookup")
            with Path(args.input).open(encoding="utf-8") as stream:
                data = validate_input(json.load(stream, parse_float=Decimal, parse_int=Decimal))
        result = calculate(data)
        report = render(data, result)
        Path(args.o).write_text(report, encoding="utf-8", newline="\n")
        if args.json:
            output = json.dumps({"input": data, "result": result}, ensure_ascii=False,
                                indent=2, sort_keys=True, default=fmt) + "\n"
            Path(args.json).write_text(output, encoding="utf-8", newline="\n")
    except (ValueError, KeyError, OSError) as exc:
        parser.exit(2, f"输入或输出错误：{exc}\n")


if __name__ == "__main__":
    main()
