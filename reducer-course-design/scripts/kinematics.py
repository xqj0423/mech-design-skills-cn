"""课程设计运动与动力参数；所有选表数据均来自带出处的任务输入。"""
import argparse
import json
import math
from pathlib import Path

STATUSES = {"已核对（公开复现表）", "未核对原文", "用户输入", "示例假设"}


def validate(task):
    """唯一输入验证边界；calculate/render 仅接受通过此函数的任务。"""
    if not isinstance(task, dict):
        raise ValueError("任务必须是 JSON 对象")
    # A local queue keeps all sourced numeric validation at this boundary.
    numbers = []
    working = task.get("working")
    if not isinstance(working, dict) or set(working) not in ({"F", "v", "D"}, {"T", "n"}):
        raise ValueError("working 必须恰为 F/v/D 或 T/n，单位分别为 N、m/s、mm 或 N·m、r/min")
    numbers.extend((f"working.{k}", v, False) for k, v in working.items())
    stages = task.get("stages")
    if not isinstance(stages, list) or len(stages) not in (2, 3):
        raise ValueError("stages 按顺序包含 V带及一或两级齿轮，共 2 或 3 项")
    terminal = task.get("terminal")
    if not isinstance(terminal, dict):
        raise ValueError("必须提供 terminal：末轴到工作机的效率段，传动比固定为 1")
    for index, stage in enumerate(stages + [terminal]):
        path = f"stages[{index}]" if index < len(stages) else "terminal"
        if not isinstance(stage, dict) or not isinstance(stage.get("name"), str) or not stage["name"].strip():
            raise ValueError(f"{path} 必须有非空 name")
        efficiencies = stage.get("efficiencies")
        if not isinstance(efficiencies, list) or not efficiencies:
            raise ValueError(f"{path}.efficiencies 必须为非空列表；理想段也须明确输入 eta=1 的来源")
        for j, element in enumerate(efficiencies):
            label = f"{path}.efficiencies[{j}]"
            if not isinstance(element, dict) or not isinstance(element.get("name"), str) or not element["name"].strip():
                raise ValueError(f"{label} 必须有非空 name")
            count = element.get("count")
            if type(count) is not int or count < 1:
                raise ValueError(f"{label}.count 必须为正整数")
            numbers.append((label, {**element, "value": element.get("eta")}, False))
        if index == len(stages):
            if any(k in stage for k in ("ratio", "ratio_range", "rounded_ratio")):
                raise ValueError("terminal 不接受传动比字段，其传动比固定为 1")
            continue
        interval = stage.get("ratio_range")
        if not isinstance(interval, dict):
            raise ValueError(f"{path}.ratio_range 必须有 min/max/source/status")
        for key in ("min", "max"):
            numbers.append((f"{path}.ratio_range.{key}", {**interval, "value": interval.get(key)}, False))
        if index == len(stages) - 1 and "ratio" in stage:
            raise ValueError("最后一级 ratio 由总传动比反算，请勿输入；可输入 rounded_ratio")
        if task.get("motor") is not None and index < len(stages) - 1 and "ratio" not in stage:
            raise ValueError(f"{path}.ratio 必须由用户给出")
        for key in ("ratio", "rounded_ratio"):
            if key in stage:
                numbers.append((f"{path}.{key}", stage[key], False))
    motor = task.get("motor")
    if motor is not None:
        if not isinstance(motor, dict) or set(motor) != {"Ped", "nm"}:
            raise ValueError("motor 必须恰含 Ped（kW）和 nm（满载 r/min）")
        numbers.extend((f"motor.{k}", v, False) for k, v in motor.items())
    numbers.append(("ratio_tolerance_percent", task.get("ratio_tolerance_percent"), True))
    for label, datum, zero_allowed in numbers:
        if not isinstance(datum, dict):
            raise ValueError(f"{label} 必须包含 value/source/status")
        value = datum.get("value")
        if type(value) not in (int, float) or not math.isfinite(value) or value < 0 or (value == 0 and not zero_allowed):
            raise ValueError(f"{label} 必须是有限{'非负' if zero_allowed else '正'}数")
        if ".efficiencies[" in label and value > 1:
            raise ValueError(f"{label}.eta 必须满足 0 < eta ≤ 1")
        if not isinstance(datum.get("source"), str) or not datum["source"].strip():
            raise ValueError(f"{label} 缺少非空 source")
        if datum.get("status") not in STATUSES:
            raise ValueError(f"{label}.status 必须为规定的四种状态之一")
    for stage in stages:
        if stage["ratio_range"]["min"] > stage["ratio_range"]["max"]:
            raise ValueError("ratio_range 必须满足 min ≤ max")
    return task


def calculate(task):
    """使用已验证数据；全程保留浮点精度，显示时才舍入。"""
    w = task["working"]
    if "F" in w:
        pw = w["F"]["value"] * w["v"]["value"] / 1000
        nw = 60000 * w["v"]["value"] / (math.pi * w["D"]["value"])
    else:
        pw = w["T"]["value"] * w["n"]["value"] / 9550
        nw = w["n"]["value"]
    links = task["stages"] + [task["terminal"]]
    efficiencies = [math.prod(e["eta"] ** e["count"] for e in link["efficiencies"]) for link in links]
    eta = math.prod(efficiencies)
    pd = pw / eta
    speed_range = [nw * math.prod(s["ratio_range"][bound] for s in task["stages"]) for bound in ("min", "max")]
    result = {"Pw": pw, "nw": nw, "eta": eta, "Pd": pd, "motor_speed_range": speed_range,
              "link_efficiencies": efficiencies, "checks": [], "shafts": []}
    if task.get("motor") is None:
        return result
    motor = task["motor"]
    total = motor["nm"]["value"] / nw
    ratios = [s["ratio"]["value"] for s in task["stages"][:-1]]
    ratios.append(total / math.prod(ratios))
    used = [s["rounded_ratio"]["value"] if "rounded_ratio" in s else r for s, r in zip(task["stages"], ratios)]
    used_total = math.prod(used)
    ratio_error = (used_total / total - 1) * 100
    speed_error = (total / used_total - 1) * 100
    checks = result["checks"]
    checks.append({"name": "电动机额定功率 Ped ≥ Pd", "pass": motor["Ped"]["value"] >= pd})
    checks.append({"name": "满载转速处于候选范围", "pass": speed_range[0] <= motor["nm"]["value"] <= speed_range[1]})
    for stage, ratio in zip(task["stages"], used):
        interval = stage["ratio_range"]
        checks.append({"name": f"{stage['name']}采用传动比处于输入范围", "pass": interval["min"] <= ratio <= interval["max"]})
    checks.append({"name": "总传动比相对误差不超过任务容差", "pass": abs(ratio_error) <= task["ratio_tolerance_percent"]["value"] + 1e-12})
    n, power = motor["nm"]["value"], pd
    shafts = [{"name": "电动机轴", "n": n, "P": power, "T": 9550 * power / n}]
    names = ["I轴", "II轴", "III轴"][:len(task["stages"])] + ["工作机轴"]
    for name, ratio, efficiency in zip(names, used + [1.0], efficiencies):
        n /= ratio
        power *= efficiency
        shafts.append({"name": name, "n": n, "P": power, "T": 9550 * power / n})
    result.update(i=total, ratios=ratios, used_ratios=used, used_total_ratio=used_total,
                  ratio_error_percent=ratio_error, speed_error_percent=speed_error, shafts=shafts)
    return result


def render(task, result):
    rows = []
    # Flatten only sourced data for the input register and unverified list.
    pending = [("任务", task)]
    while pending:
        label, item = pending.pop(0)
        if isinstance(item, dict) and "source" in item:
            value = item.get("value", item.get("eta", f"[{item.get('min')}, {item.get('max')}]"))
            if "eta" in item:
                value = f"η={value}, count={item['count']}"
            rows.append((label, str(value), item["source"], item["status"]))
        elif isinstance(item, dict):
            pending.extend((f"{label}.{key}", value) for key, value in item.items() if isinstance(value, (dict, list)))
        elif isinstance(item, list):
            pending.extend((f"{label}[{i}] {value.get('name', '')}", value) for i, value in enumerate(item))
    lines = ["# 减速器运动与动力参数计算", "", "按电动机所需功率 Pd 计算各轴功率；额定功率 Ped 仅用于选型检查。",
             "单位：F 为 N，v 为 m/s，D 为 mm，P 为 kW，n 为 r/min，T 为 N·m。",
             "9550 是本任务指定的近似换算系数（精确系数为 60000/(2π)）；π 为数学常数，非选表数据。",
             "本报告仅计算运动与动力参数；PASS 不表示完整工程设计合格。", "", "## 输入与出处", "",
             "| 输入 | 数值 | 出处 | 核对状态 |", "|---|---|---|---|"]
    for row in rows:
        lines.append("| " + " | ".join(cell.replace("|", "\\|").replace("\n", " ") for cell in row) + " |")
    lines.extend(["", "## 公式、代入与结果", ""])
    w = task["working"]
    if "F" in w:
        lines.extend([f"Pw = F·v/1000 = {w['F']['value']}×{w['v']['value']}/1000 = {result['Pw']:.9g} kW。",
                      f"nw = 60000·v/(π·D) = 60000×{w['v']['value']}/(π×{w['D']['value']}) = {result['nw']:.9g} r/min。"])
    else:
        lines.extend([f"Pw = T·n/9550 = {w['T']['value']}×{w['n']['value']}/9550 = {result['Pw']:.9g} kW。",
                      f"nw = 输入 n = {result['nw']:.9g} r/min。"])
    for link, efficiency in zip(task["stages"] + [task["terminal"]], result["link_efficiencies"]):
        factors = "×".join(f"{e['eta']}^{e['count']}" for e in link["efficiencies"])
        lines.append(f"{link['name']}段 η = {factors} = {efficiency:.9g}。")
    factors = "×".join(f"{e:.9g}" for e in result["link_efficiencies"])
    lines.extend([f"总效率 η = ∏η段 = {factors} = {result['eta']:.9g}。",
                  f"Pd = Pw/η = {result['Pw']:.9g}/{result['eta']:.9g} = {result['Pd']:.9g} kW。"])
    for bound, value in zip(("min", "max"), result["motor_speed_range"]):
        factors = "×".join(str(s["ratio_range"][bound]) for s in task["stages"])
        lines.append(f"电动机候选转速{bound} = nw·∏i_{bound} = {result['nw']:.9g}×{factors} = {value:.9g} r/min。")
    lines.extend(["", "| 初算结果 | 数值 | 单位 |", "|---|---:|---|"])
    for key, unit in (("Pw", "kW"), ("nw", "r/min"), ("eta", "1"), ("Pd", "kW")):
        lines.append(f"| {key} | {result[key]:.9g} | {unit} |")
    lines.append("")
    if task.get("motor") is not None:
        motor = task["motor"]
        lines.extend([f"功率选型：Ped = {motor['Ped']['value']:.9g} kW，与 Pd = {result['Pd']:.9g} kW 比较。",
                      f"目标总传动比 i = nm/nw = {motor['nm']['value']}/{result['nw']:.9g} = {result['i']:.9g}。"])
        factors = "×".join(f"{r:.9g}" for r in result["ratios"][:-1])
        lines.append(f"末级传动比 = i/∏前级i = {result['i']:.9g}/({factors}) = {result['ratios'][-1]:.9g}。")
        lines.extend(["", "| 传动级 | 分配值 | 采用值（可含用户圆整） |", "|---|---:|---:|"])
        for stage, ratio, used in zip(task["stages"], result["ratios"], result["used_ratios"]):
            lines.append(f"| {stage['name']} | {ratio:.9g} | {used:.9g} |")
        factors = "×".join(f"{r:.9g}" for r in result["used_ratios"])
        lines.extend(["", f"采用总传动比 i实际 = ∏采用i = {factors} = {result['used_total_ratio']:.9g}。",
                      f"传动比误差 = (i实际/i目标−1)×100% = ({result['used_total_ratio']:.9g}/{result['i']:.9g}−1)×100% = {result['ratio_error_percent']:.9g}%。",
                      f"工作机转速误差 = (i目标/i实际−1)×100% = ({result['i']:.9g}/{result['used_total_ratio']:.9g}−1)×100% = {result['speed_error_percent']:.9g}%。",
                      f"任务允许的总传动比误差绝对值：{task['ratio_tolerance_percent']['value']}%。如指导书规定的是转速容差，需单独据上式检查，二者不能直接混用。",
                      "", "各轴递推（末段传动比为 1）："])
        shafts = result["shafts"]
        lines.append(f"电动机轴：n = nm = {shafts[0]['n']:.9g}；P = Pd = {shafts[0]['P']:.9g}；T = 9550×{shafts[0]['P']:.9g}/{shafts[0]['n']:.9g} = {shafts[0]['T']:.9g} N·m。")
        for previous, shaft, ratio, eta in zip(shafts, shafts[1:], result["used_ratios"] + [1.0], result["link_efficiencies"]):
            lines.append(f"{shaft['name']}：n = {previous['n']:.9g}/{ratio:.9g} = {shaft['n']:.9g} r/min；P = {previous['P']:.9g}×{eta:.9g} = {shaft['P']:.9g} kW；T = 9550×{shaft['P']:.9g}/{shaft['n']:.9g} = {shaft['T']:.9g} N·m。")
        lines.extend(["", "## 各轴结果", "", "| 轴 | n / (r/min) | P / kW | T / (N·m) |", "|---|---:|---:|---:|"])
        for shaft in shafts:
            lines.append(f"| {shaft['name']} | {shaft['n']:.9g} | {shaft['P']:.9g} | {shaft['T']:.9g} |")
        lines.append("\n圆整后按采用传动比递推；输入工作机功率保持为设计需求，圆整后的输出转矩随实际转速变化。")
    else:
        lines.append("\n待选电动机：尚无 motor；补入样本额定功率、满载转速及前级传动比后重新运行，选型和各轴计算尚未完成。")
    lines.extend(["", "## 检查", ""])
    for check in result["checks"]:
        lines.append(f"- {'PASS' if check['pass'] else 'FAIL'}：{check['name']}。")
    if not result["checks"]:
        lines.append("待补选型数据，尚无 PASS/FAIL 结论。")
    lines.extend(["", "## 待核实数据", "", "以下列出除“已核对（公开复现表）”之外的全部输入；用户输入与示例假设不等于已核实的选表依据。", ""])
    lines.extend(f"- {label}：{value}；{status}；{source}" for label, value, source, status in rows if status != "已核对（公开复现表）")
    if all(row[3] == "已核对（公开复现表）" for row in rows):
        lines.append("无其他状态输入；仍须检查来源适用条件。")
    lines.extend(["", "## 局限与免责声明", "", "未覆盖启动、过载、带滑动、弹性滑动或元件强度与寿命；不自动检验出处真实性。课程设计须由学生理解并完成，遵守学校 AI 使用政策，用户仍对工程结果负责。", ""])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="减速器课程设计运动与动力参数计算")
    parser.add_argument("task", type=Path)
    parser.add_argument("-o", required=True, type=Path, help="中文 Markdown 输出")
    parser.add_argument("--json", type=Path, help="机器可读结果（含原始输入出处）")
    parser.add_argument("--calc-skeleton", type=Path, help="gb-calc-report 校核输入骨架（须补齐待填写项）")
    args = parser.parse_args()
    try:
        task = validate(json.loads(args.task.read_text(encoding="utf-8")))
        if args.calc_skeleton and task.get("motor") is None:
            raise ValueError("--calc-skeleton 需要 motor 及各级传动比，初算尚无各轴参数")
    except (ValueError, OSError) as exc:
        parser.exit(2, f"输入错误：{exc}\n")
    result = calculate(task)
    args.o.write_text(render(task, result), encoding="utf-8")
    if args.json:
        args.json.write_text(json.dumps({"inputs": task, "results": result}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.calc_skeleton:
        # Conservative task-wide provenance: any example assumption taints all exports.
        status = "用户输入"
        pending = [task]
        while pending:
            item = pending.pop()
            if isinstance(item, dict):
                if item.get("status") == "示例假设":
                    status = "示例假设"
                pending.extend(item.values())
            elif isinstance(item, list):
                pending.extend(item)
        skeleton = {"title": f"{args.task.name} 各轴初估与平键校核（待补齐）", "checks": [], "待填写": []}
        # 第0轴 is the motor, followed by I/II[/III] and the working-machine shaft.
        for index, shaft in enumerate(result["shafts"]):
            source = f"reducer-course-design 运动学计算：{args.task.name} 第{index}轴"
            for kind, supplied, missing in (
                ("shaft_torsion_estimate", {"P": (shaft["P"], "kW"), "n": (shaft["n"], "r/min")},
                 {"tau_allow": "MPa", "d": "mm"}),
                ("key_flat", {"T": (shaft["T"] * 1000, "N·mm")},
                 {"d": "mm", "b": "mm", "h": "mm", "L": "mm", "sigma_p_allow": "MPa"}),
            ):
                path = f"checks[{len(skeleton['checks'])}]"
                check = {"id": f"shaft-{index}-{kind}", "name": f"{shaft['name']} {kind}", "type": kind,
                         "inputs": {key: {"value": value, "unit": unit, "source": source, "status": status}
                                    for key, (value, unit) in supplied.items()}}
                for key, unit in missing.items():
                    check["inputs"][key] = {"value": None, "unit": unit, "source": "", "status": ""}
                    skeleton["待填写"].append(f"{path}.inputs.{key}")
                if kind == "key_flat":
                    check["key_type"] = ""
                    skeleton["待填写"].append(f"{path}.key_type")
                skeleton["checks"].append(check)
        args.calc_skeleton.write_text(json.dumps(skeleton, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    # Engineering FAIL still leaves an inspectable report, and signals the caller.
    return 1 if any(not check["pass"] for check in result["checks"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
