"""检查仓库随附 CSV 的出处状态，不判断数据是否符合标准原文。"""

import csv
from pathlib import Path


def test_all_data_csv_statuses():
    allowed = {"已核对（公开复现表）", "未核对原文", "用户输入", "示例假设"}
    root = Path(__file__).resolve().parents[1]
    paths = sorted(root.rglob("data/*.csv"))
    assert paths, "未找到数据 CSV"
    for path in paths:
        with path.open(encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream)
            assert reader.fieldnames and "status" in reader.fieldnames, (
                f"{path.relative_to(root)} 缺少 status 列"
            )
            for line, row in enumerate(reader, start=2):
                assert row["status"] in allowed, (
                    f"{path.relative_to(root)}:{line}：不允许的状态 {row['status']!r}"
                )
