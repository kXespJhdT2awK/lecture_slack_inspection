import csv
import importlib.util
import sys
from pathlib import Path

import pytest
import yaml

CHECKER = Path(__file__).resolve().parents[1] / "evals" / "promptfoo" / "check_ci.py"
spec = importlib.util.spec_from_file_location("check_ci", CHECKER)
check_ci = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_ci)


def write_csv(path, **overrides):
    path.parent.mkdir(parents=True, exist_ok=True)
    row = {
        "言語": "全体",
        "件数": "200",
        "取りこぼし": "0",
        "誤検知": "22",
        "判定の失敗": "1",
        "再現率": "1.000",
        "再現率（失敗を取りこぼしに数えた場合）": "0.990",
    }
    row.update(overrides)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(row))
        writer.writeheader()
        writer.writerow({**row, "言語": "ja", "件数": "20"})
        writer.writerow(row)
    return path


@pytest.fixture
def testset3_limits():
    return check_ci.load_thresholds(check_ci.HERE / "ci_thresholds.yml")["testset3"]


def test_csv_uses_overall_row_and_accepts_baseline(tmp_path, testset3_limits):
    path = write_csv(tmp_path / "summary.csv")
    cells, failures = check_ci.check_csv(path, testset3_limits)
    assert not failures
    assert "0.990 (≥ 0.990)" in cells


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("件数", "199"),
        ("取りこぼし", "1"),
        ("誤検知", "23"),
        ("判定の失敗", "2"),
        ("再現率（失敗を取りこぼしに数えた場合）", "0.989"),
    ],
)
def test_regression_identifies_metric(tmp_path, testset3_limits, column, value):
    path = write_csv(tmp_path / "summary.csv", **{column: value})
    _, failures = check_ci.check_csv(path, testset3_limits)
    assert len(failures) == 1
    assert f"{column} {value}" in failures[0]


@pytest.mark.parametrize("value", ["—", "NaN", "inf", "-0.1", "1.001"])
def test_invalid_recall_fails_closed(tmp_path, testset3_limits, value):
    path = write_csv(tmp_path / "summary.csv", **{"再現率（失敗を取りこぼしに数えた場合）": value})
    with pytest.raises(ValueError):
        check_ci.check_csv(path, testset3_limits)


@pytest.mark.parametrize("overall_rows", [0, 2])
def test_csv_requires_one_overall_row(tmp_path, testset3_limits, overall_rows):
    path = tmp_path / "summary.csv"
    rows = ["言語,件数", "ja,20"] + ["全体,200"] * overall_rows
    path.write_text("\n".join(rows), encoding="utf-8")
    with pytest.raises(ValueError, match="「全体」行が1行"):
        check_ci.check_csv(path, testset3_limits)


def test_main_reports_both_datasets_on_missing_csv(tmp_path, monkeypatch, capsys):
    write_csv(tmp_path / "testset3" / f"{check_ci.PROVIDER}.csv")
    summary = tmp_path / "job-summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.setattr(sys, "argv", ["check_ci.py", str(tmp_path)])

    assert check_ci.main() == 1
    report = summary.read_text(encoding="utf-8")
    assert "| extra_dataset | — | — | — | — | — | 失敗 |" in report
    assert "| testset3 | 200/200" in report
    assert "extra_dataset" in capsys.readouterr().err


def test_invalid_thresholds_fail_closed(tmp_path):
    path = tmp_path / "thresholds.yml"
    limits = check_ci.load_thresholds(check_ci.HERE / "ci_thresholds.yml")
    limits["testset3"]["max_misses"] = True
    path.write_text(yaml.safe_dump(limits), encoding="utf-8")
    with pytest.raises(ValueError, match="testset3: max_misses"):
        check_ci.load_thresholds(path)
