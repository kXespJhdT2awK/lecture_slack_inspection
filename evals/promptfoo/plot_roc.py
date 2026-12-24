"""ROC 曲線と各方式の動作点を 4 データセットの小さな図に並べる。

入力: evals/promptfoo/output/roc（roc.py の出力）/{roc_points,auc}.csv
出力: docs/figures/roc_4sets.png
"""
import csv
import pathlib

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
ROC = HERE / "output/roc"
OUT = HERE.parent.parent / "docs/figures/roc_4sets.png"

plt.rcParams["font.family"] = "Hiragino Sans"

rows = list(csv.DictReader(open(ROC / "roc_points.csv", encoding="utf-8")))
auc = {(r["dataset"], r["score"]): float(r["AUC"]) for r in csv.DictReader(open(ROC / "auc.csv", encoding="utf-8"))}

DATASETS = [
    ("provided", "配布データ 354件（3回平均）"),
    ("held-out", "未知データ 140件"),
    ("testset3", "第3の検証データ 200件"),
    ("testset4", "第4の検証データ 240件"),
]
MODES = [  # (rule, label, marker)  色は matplotlib の既定の順
    ("baseline", "改善前", "o"),
    ("translate_or", "改善案2", "s"),
    ("v2", "改善案3（最終）", "D"),
    ("v3", "改善案4", "^"),
]

fig, axes = plt.subplots(2, 2, figsize=(7.2, 7.0), dpi=200)
for ax, (ds, title) in zip(axes.flat, DATASETS):
    pts = {(0.0, 0.0), (1.0, 1.0)}
    for r in rows:
        name = r["rule_or_threshold"]
        if r["dataset"] == ds and name.startswith("sum>=") and ":" not in name:
            pts.add((float(r["FPR"]), float(r["TPR"])))
    pts = sorted(pts)
    ax.plot([p[0] for p in pts], [p[1] for p in pts], color="gray", label="4段の警告票の合計で線を引いた場合")
    ax.plot([0, 1], [0, 1], color="lightgray", ls="--")
    ax.text(0.97, 0.04, f"AUC = {auc[(ds, 'sum')]:.3f}", ha="right", va="bottom", transform=ax.transAxes)
    for i, (rule, label, marker) in enumerate(MODES):
        hit = [r for r in rows if r["dataset"] == ds and r["rule_or_threshold"] == rule]
        if hit:
            ax.scatter(float(hit[0]["FPR"]), float(hit[0]["TPR"]), color=f"C{i}", marker=marker, s=40, zorder=3, label=label)
    if ds == "provided":
        neg = sum(int(r["FP"]) + int(r["TN"]) for r in rows if r["dataset"] == ds and r["rule_or_threshold"] == "baseline:repeat=0")
        ax.scatter(48 / neg, 0.941, color="black", marker="x", s=40, zorder=3, label="OpenAI版（運営の参考値）")
    ax.set_title(title, fontsize=10, loc="left")
    ax.set_xlim(-0.01, 0.6)
    ax.set_ylim(0.5, 1.01)
    ax.grid(alpha=0.3)
    ax.set_xlabel("誤検知率（安全な投稿のうち警告した割合）", fontsize=8)
    ax.set_ylabel("検出率（違反のうち警告した割合）", fontsize=8)

handles, labels = [], []
for ax in axes.flat:
    for h, l in zip(*ax.get_legend_handles_labels()):
        if l not in labels:
            handles.append(h)
            labels.append(l)
fig.legend(handles, labels, loc="lower center", ncol=3, frameon=False, fontsize=8)
fig.tight_layout(rect=(0, 0.08, 1, 1))
OUT.parent.mkdir(parents=True, exist_ok=True)
fig.savefig(OUT, facecolor="white")
print(OUT)
