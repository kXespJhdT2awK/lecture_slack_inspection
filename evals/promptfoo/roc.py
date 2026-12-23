#!/usr/bin/env python3
"""Build vote and ROC CSVs from Promptfoo JSON exports, omitting all post text.

Usage: python roc.py --dataset provided=path/votes.json --dataset held-out=path/votes.json
  --previous provided:translate_or=path/earlier-translate-or.json

Each post contributes once to a score ROC. With repeats, rank by the mean of
the four-vote sum, or the mean of the individual vote. Count mode decisions
per post-repeat to match the estimand of the earlier mode evaluations.

Baseline is B. V2 is O or (changed and T). V3 is B or (V2 and (V or
invalid verification)), where V is the raw warn/safe verdict. The production
verifier fails open for a warning, so an invalid safe verdict cannot clear it.
V1 is B or its own translation's baseline judgment when recorded. The proxy
uses the changed-translation V2 vote in place of that V1 vote. The verifier
uses the original V2 reason when neither V2 judgment would raise a warning.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path

VOTES = ("vote_baseline", "vote_v2_orig", "vote_v2_trans", "vote_verifier")
VOTE_FIELDS = ("dataset", "id", "language", "expected_is_violation", "repeat", *VOTES)
POINT_FIELDS = ("dataset", "rule_or_threshold", "TPR", "FPR", "TP", "FP", "FN", "TN")
MODE_NAMES = ("baseline", "translate_or", "v2", "v3")


def read_results(path):
    items = json.loads(path.read_text(encoding="utf-8"))["results"]["results"]
    if not items:
        raise ValueError(f"{path}: empty export")
    for item in items:
        response = item.get("response") or {}
        output = response.get("output") or {}
        if isinstance(output, str):
            output = json.loads(output)
        variables = item["vars"]
        repeat = (response.get("metadata") or {}).get("repeat_index")
        label = variables["expected_is_violation"]
        if type(repeat) is not int or repeat < 0 or type(label) is not bool:
            raise ValueError(f"{path}: invalid repeat index or ground truth")
        yield (variables["id"], repeat), (variables["language"], label, variables["text"]), output


def read_votes(paths, allow_incomplete=False):
    rows = {}
    for path in paths:
        for key, meta, output in read_results(path):
            votes = output.get("votes") or {}
            fields = (*VOTES, "vote_baseline_trans") if "vote_baseline_trans" in votes else VOTES
            if any(name not in votes or votes[name] not in (0, 1, None) for name in fields):
                raise ValueError(f"{path}: invalid vote field for {key}")
            missing = [name for name in fields if votes[name] is None]
            if output.get("error") or (missing and not (allow_incomplete and votes.get("stage_errors"))):
                raise ValueError(f"{path}: incomplete votes for {key}: {output.get('error') or missing}")
            flags = ("translation_changed", "verification_valid")
            if any(flag not in votes or votes[flag] not in ((True, False, None) if missing else (True, False))
                   for flag in flags):
                raise ValueError(f"{path}: missing stage metadata for {key}")
            if key in rows:
                raise ValueError(f"{path}: duplicate post/repeat {key}")
            rows[key] = (meta, votes)
    return rows


def read_previous(entries, rows):
    previous = {}
    for mode, path in entries:
        predictions = {}
        for key, meta, output in read_results(path):
            if key in predictions or key not in rows or meta != rows[key][0]:
                raise ValueError(f"{path}: previous result does not match post/repeat {key}")
            decision = output.get("is_violation")
            if decision is not None and type(decision) is not bool:
                raise ValueError(f"{path}: invalid decision for {key}")
            # A failed inspection sent no warning. Keep the full class denominators.
            predictions[key] = bool(decision) and not output.get("error")
        if predictions.keys() != rows.keys():
            raise ValueError(f"{path}: previous result covers a different set of post/repeats")
        previous[mode] = predictions
    return previous


def counts_point(dataset, name, counts):
    tp, fp, fn, tn = (counts[True, True], counts[False, True], counts[True, False], counts[False, False])
    if not (tp + fn and fp + tn):
        raise ValueError(f"{dataset}: both classes are required")
    return dict(zip(POINT_FIELDS, (dataset, name, tp / (tp + fn), fp / (fp + tn), tp, fp, fn, tn)))


def operating_points(dataset, rows, previous):
    predictions = defaultdict(Counter)
    has_v1 = {"vote_baseline_trans" in votes for _, votes in rows.values()}
    if len(has_v1) != 1:
        raise ValueError(f"{dataset}: mixed V1 translation vote availability")
    for key, ((_, expected, _), votes) in rows.items():
        baseline, orig, trans, verifier = (votes[name] for name in VOTES)
        translated_warn = False if votes["translation_changed"] is False else trans
        v2 = None if orig is None else orig or translated_warn
        v3 = baseline or (v2 and (verifier or not votes["verification_valid"]))
        decisions = {
            "baseline": baseline, "v2": v2, "v3": v3,
            "translate_or_proxy": baseline or translated_warn,
        }
        if True in has_v1:
            decisions["translate_or"] = baseline or votes["vote_baseline_trans"]
        elif "translate_or" in previous:
            decisions["translate_or"] = previous["translate_or"][key]
        for mode, comparison in previous.items():
            decisions[f"previous:{mode}"] = comparison[key]
        for mode, decision in decisions.items():
            if decision is None:
                continue
            predictions[mode][expected, decision] += 1
            predictions[f"{mode}:repeat={key[1]}"][expected, decision] += 1
    single_repeat = len({repeat for _, repeat in rows}) == 1
    return [counts_point(dataset, mode, counts) for mode, counts in predictions.items()
            if not (single_repeat and ":repeat=" in mode)]


def post_scores(rows):
    posts = defaultdict(dict)
    repeats = set()
    for (post_id, repeat), record in rows.items():
        posts[post_id][repeat] = record
        repeats.add(repeat)
    if repeats != set(range(len(repeats))):
        raise ValueError("Repeat indices must be contiguous and start at zero")
    scores = defaultdict(list)
    for post_id, observations in posts.items():
        if observations.keys() != repeats:
            raise ValueError(f"{post_id}: incomplete repeats")
        metadata = {meta for meta, _ in observations.values()}
        if len(metadata) != 1:
            raise ValueError(f"{post_id}: inconsistent language or label")
        _, expected, _ = metadata.pop()
        if any(votes[name] is None for _, votes in observations.values() for name in VOTES):
            continue
        totals = {name: sum(votes[name] for _, votes in observations.values()) for name in VOTES}
        totals["sum"] = sum(totals.values())
        for name, total in totals.items():
            scores[name].append((Fraction(total, len(repeats)), expected))
    return scores


def roc_curve(dataset, name, scores):
    buckets = defaultdict(Counter)
    for score, expected in scores:
        buckets[score][expected] += 1
    counts = Counter({(label, False): sum(bucket[label] for bucket in buckets.values())
                      for label in (True, False)})
    points = [counts_point(dataset, f"{name}>=inf", counts)]
    for threshold in sorted(buckets, reverse=True):
        for expected, count in buckets[threshold].items():
            counts[expected, True] += count
            counts[expected, False] -= count
        points.append(counts_point(dataset, f"{name}>={threshold}", counts))
    auc = sum((b["FPR"] - a["FPR"]) * (a["TPR"] + b["TPR"]) / 2 for a, b in zip(points, points[1:]))
    return points, {"dataset": dataset, "score": name, "AUC": auc}


def write_csv(path, fields, rows):
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", action="append", required=True, metavar="NAME=JSON")
    parser.add_argument("--previous", action="append", default=[], metavar="NAME:MODE=JSON")
    parser.add_argument("--output", type=Path, default=Path(__file__).parent / "output" / "roc")
    parser.add_argument("--allow-incomplete", action="store_true",
                        help="Keep blank vote cells and use posts with every vote for the score ROC")
    args = parser.parse_args()
    datasets = defaultdict(list)
    comparisons = defaultdict(dict)
    for arg in args.dataset:
        name, path = arg.split("=", 1)
        datasets[name].append(Path(path))
    for arg in args.previous:
        name_mode, path = arg.split("=", 1)
        name, mode = name_mode.split(":", 1)
        if name not in datasets or mode not in MODE_NAMES or mode in comparisons[name]:
            parser.error(f"Invalid previous result name: {name_mode}")
        comparisons[name][mode] = Path(path)

    vote_rows, points, aucs = [], [], []
    for dataset, paths in datasets.items():
        rows = read_votes(paths, allow_incomplete=args.allow_incomplete)
        previous = read_previous(comparisons[dataset].items(), rows)
        scores = post_scores(rows)
        n_posts = len({post_id for post_id, _ in rows})
        if len(scores["sum"]) != n_posts:
            print(f"{dataset}: score ROC includes {len(scores['sum'])}/{n_posts} complete posts", file=sys.stderr)
        for (post_id, repeat), ((language, expected, _), votes) in sorted(rows.items()):
            fields = (dataset, post_id, language, int(expected), repeat, *(votes[name] for name in VOTES))
            vote_rows.append(dict(zip(VOTE_FIELDS, fields)))
        points.extend(operating_points(dataset, rows, previous))
        for name in ("sum", *VOTES):
            curve, auc = roc_curve(dataset, name, scores[name])
            points.extend(curve)
            aucs.append(auc)
    args.output.mkdir(parents=True, exist_ok=True)
    write_csv(args.output / "votes.csv", VOTE_FIELDS, vote_rows)
    write_csv(args.output / "roc_points.csv", POINT_FIELDS, points)
    write_csv(args.output / "auc.csv", ("dataset", "score", "AUC"), aucs)


if __name__ == "__main__":
    main()
