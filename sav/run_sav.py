#!/usr/bin/env python3
"""
Fit, apply and evaluate SAV classifiers on extracted head activations.

  fit      one SAV classifier per label from yes/no-labeled clips
  predict  score clips with a fitted model (output matches vqascore/score.py)
  eval     held-out or cross-validated accuracy / AP, next to VQAScore when
           the entries carry a VQAScore "score"

Examples:
  python run_sav.py fit -a acts/labeled.pt -o sav_model.pt --k 20
  python run_sav.py predict -m sav_model.pt -a acts/all.pt -o all_sav_scored.json
  python run_sav.py eval -a acts/labeled.pt --folds 5 --k 1 5 10 20 50
  python run_sav.py eval -a acts/train.pt --test acts/test.pt --k 20
"""

from __future__ import annotations

import argparse
import json
import random
from collections import defaultdict
from typing import Dict, List, Optional, Sequence, Tuple

import torch

from sav import SAVClassifier, load_models, save_models

POS, NEG = "yes", "no"


# ------------------------------------------------------------------ data
def normalize_answer(a) -> Optional[str]:
    if a is None:
        return None
    if isinstance(a, bool):
        return POS if a else NEG
    s = str(a).strip().lower()
    if s in {"yes", "y", "true", "1", "positive", "pos"}:
        return POS
    if s in {"no", "n", "false", "0", "negative", "neg"}:
        return NEG
    return None


def load_acts(paths: Sequence[str]) -> Tuple[Dict, List[Dict], torch.Tensor, torch.Tensor]:
    """Concatenate activation files (e.g. one per GPU shard). They must hold the same heads."""
    meta, entries, heads, acts = None, [], None, []
    for p in paths:
        blob = torch.load(p, map_location="cpu", weights_only=False)
        if heads is None:
            meta, heads = blob["meta"], blob["heads"]
        elif not torch.equal(heads, blob["heads"]):
            raise ValueError(f"{p} holds different heads than {paths[0]}")
        entries.extend(blob["entries"])
        acts.append(blob["acts"])
    return meta, entries, heads, torch.cat(acts)


def by_label(entries: List[Dict], require_answer: bool) -> Dict[str, List[int]]:
    groups = defaultdict(list)
    for i, e in enumerate(entries):
        if require_answer and normalize_answer(e.get("answer")) is None:
            continue
        groups[e["label"]].append(i)
    return dict(groups)


# ---------------------------------------------------------------- metrics
def average_precision(scores: Sequence[float], positives: Sequence[bool]) -> float:
    order = sorted(range(len(scores)), key=lambda i: -scores[i])
    hits, total = 0, 0.0
    for rank, i in enumerate(order, 1):
        if positives[i]:
            hits += 1
            total += hits / rank
    return total / hits if hits else float("nan")


def binary_metrics(pred_pos: Sequence[bool], rank_scores: Sequence[float], truth: Sequence[bool]) -> Dict:
    tp = sum(p and t for p, t in zip(pred_pos, truth))
    tn = sum((not p) and (not t) for p, t in zip(pred_pos, truth))
    n_pos = sum(truth)
    n_neg = len(truth) - n_pos
    tpr = tp / n_pos if n_pos else float("nan")
    tnr = tn / n_neg if n_neg else float("nan")
    return {
        "acc": (tp + tn) / len(truth),
        "bal_acc": (tpr + tnr) / 2,
        "ap": average_precision(rank_scores, truth),
    }


def sav_rank_scores(clf: SAVClassifier, acts, heads) -> List[float]:
    """Yes-vote fraction, with the cosine margin breaking ties between equal vote counts."""
    frac = clf.vote_fraction(acts, heads, POS)
    margin = clf.margin(acts, heads, POS)
    return (frac + margin / (4.0 * len(clf.heads) + 4.0)).tolist()


# -------------------------------------------------------------- commands
def fit_label(acts, heads, answers, k, tie_break) -> SAVClassifier:
    return SAVClassifier(k=k, tie_break=tie_break).fit(acts, heads, answers)


def cmd_fit(args):
    meta, entries, heads, acts = load_acts(args.acts)
    models = {}
    for label, idx in sorted(by_label(entries, require_answer=True).items()):
        answers = [normalize_answer(entries[i]["answer"]) for i in idx]
        n_pos, n_neg = answers.count(POS), answers.count(NEG)
        if min(n_pos, n_neg) < args.min_per_class:
            print(f"[Skip] {label}: {n_pos} yes / {n_neg} no (need {args.min_per_class} of each)")
            continue
        clf = fit_label(acts[idx], heads, answers, args.k, args.tie_break)
        models[label] = clf
        top = ", ".join(f"L{l}H{m}({a:.2f})" for (l, m), a in
                        zip(clf.heads.tolist()[:5], clf.head_accuracy.tolist()[:5]))
        print(f"[Fit] {label}: {n_pos} yes / {n_neg} no, top heads {top}")
    if not models:
        raise SystemExit("No label had enough yes and no examples")
    save_models(args.output, models, {**meta, "k": args.k, "tie_break": args.tie_break})
    print(f"[Done] {len(models)} SAV classifier(s) -> {args.output}")


def cmd_predict(args):
    _, models = load_models(args.sav_model)
    _, entries, heads, acts = load_acts(args.acts)
    out = []
    for label, idx in sorted(by_label(entries, require_answer=False).items()):
        if label not in models:
            print(f"[Warning] No SAV model for '{label}', skipping {len(idx)} clips")
            continue
        clf = models[label]
        a = acts[idx]
        frac = clf.vote_fraction(a, heads, POS).tolist()
        margin = clf.margin(a, heads, POS).tolist()
        for i, f, m in zip(idx, frac, margin):
            e = entries[i]
            row = {"video": e["video"], "label": label, "question": e.get("question"), "score": f,
                   "sav_margin": m, "sav_prediction": POS if f > 0.5 else NEG}
            if "score" in e:
                row["vqascore"] = e["score"]
            out.append(row)
    with open(args.output, "w") as f:
        json.dump({"results": out} if args.wrap_results else out, f, indent=2)
    print(f"[Done] {len(out)} scored clips -> {args.output}")


def stratified_folds(answers: List[str], folds: int, seed: int) -> List[List[int]]:
    rng = random.Random(seed)
    out = [[] for _ in range(folds)]
    for cls in (POS, NEG):
        idx = [i for i, a in enumerate(answers) if a == cls]
        rng.shuffle(idx)
        for j, i in enumerate(idx):
            out[j % folds].append(i)
    return out


def evaluate_split(acts_tr, ans_tr, acts_te, ans_te, heads, ks, tie_break) -> Dict[int, Dict]:
    truth = [a == POS for a in ans_te]
    res = {}
    for k in ks:
        clf = fit_label(acts_tr, heads, ans_tr, k, tie_break)
        pred = [p == POS for p in clf.predict(acts_te, heads)]
        res[k] = binary_metrics(pred, sav_rank_scores(clf, acts_te, heads), truth)
    return res


def mean_metrics(rows: List[Dict]) -> Dict:
    return {m: sum(r[m] for r in rows) / len(rows) for m in rows[0]}


def cmd_eval(args):
    _, entries, heads, acts = load_acts(args.acts)
    test = load_acts(args.test) if args.test else None
    groups = by_label(entries, require_answer=True)
    test_groups = by_label(test[1], require_answer=True) if test else None
    report = {}

    for label, idx in sorted(groups.items()):
        ans = [normalize_answer(entries[i]["answer"]) for i in idx]
        if min(ans.count(POS), ans.count(NEG)) < 2:
            print(f"[Skip] {label}: needs at least 2 yes and 2 no")
            continue

        if test:
            t_idx = test_groups.get(label, [])
            if not t_idx:
                continue
            t_ans = [normalize_answer(test[1][i]["answer"]) for i in t_idx]
            sav_res = evaluate_split(acts[idx], ans, test[3][t_idx], t_ans, heads, args.k, args.tie_break)
            eval_entries, eval_ans = [test[1][i] for i in t_idx], t_ans
            n_desc = f"train {len(idx)} / test {len(t_idx)}"
        else:
            folds = min(args.folds, ans.count(POS), ans.count(NEG))
            per_k = defaultdict(list)
            for seed in range(args.repeats):
                for f in stratified_folds(ans, folds, seed):
                    held = set(f)
                    tr = [j for j in range(len(idx)) if j not in held]
                    split = evaluate_split(acts[[idx[j] for j in tr]], [ans[j] for j in tr],
                                           acts[[idx[j] for j in f]], [ans[j] for j in f],
                                           heads, args.k, args.tie_break)
                    for k, m in split.items():
                        per_k[k].append(m)
            sav_res = {k: mean_metrics(v) for k, v in per_k.items()}
            eval_entries, eval_ans = [entries[i] for i in idx], ans
            n_desc = f"{len(idx)} clips, {folds}-fold x{args.repeats}"

        row = {"n": n_desc, "sav": sav_res}
        # Zero-shot VQAScore on the same evaluated clips, if those entries were scored
        if all(e.get("score") is not None for e in eval_entries):
            vs = [float(e["score"]) for e in eval_entries]
            truth = [a == POS for a in eval_ans]
            row["vqascore"] = binary_metrics([s > 0.5 for s in vs], vs, truth)
        report[label] = row

        print(f"\n{label}  ({n_desc}, {eval_ans.count(POS)} yes / {eval_ans.count(NEG)} no)")
        print(f"  {'method':<14}{'acc':>8}{'bal_acc':>9}{'AP':>8}")
        for k, m in sav_res.items():
            print(f"  {'SAV k=' + str(k):<14}{m['acc']:>8.3f}{m['bal_acc']:>9.3f}{m['ap']:>8.3f}")
        if "vqascore" in row:
            m = row["vqascore"]
            print(f"  {'VQAScore':<14}{m['acc']:>8.3f}{m['bal_acc']:>9.3f}{m['ap']:>8.3f}")

    if args.output:
        with open(args.output, "w") as f:
            json.dump(report, f, indent=2)
        print(f"\n[Done] report -> {args.output}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    f = sub.add_parser("fit", help="fit one SAV classifier per label")
    f.add_argument("-a", "--acts", nargs="+", required=True, help="activation .pt file(s) with answers")
    f.add_argument("-o", "--output", default="sav_model.pt")
    f.add_argument("--k", type=int, default=20, help="number of heads to keep (paper uses 20)")
    f.add_argument("--tie_break", choices=["margin", "none"], default="margin")
    f.add_argument("--min_per_class", type=int, default=2)
    f.set_defaults(fn=cmd_fit)

    pr = sub.add_parser("predict", help="score clips with a fitted model")
    pr.add_argument("-m", "--sav_model", required=True)
    pr.add_argument("-a", "--acts", nargs="+", required=True)
    pr.add_argument("-o", "--output", required=True)
    pr.add_argument("--wrap_results", action="store_true",
                    help='write {"results": [...]} so scraping_vis/serve.py picks it up')
    pr.set_defaults(fn=cmd_predict)

    e = sub.add_parser("eval", help="held-out or cross-validated evaluation")
    e.add_argument("-a", "--acts", nargs="+", required=True, help="labeled activations (train, or all for CV)")
    e.add_argument("--test", nargs="+", help="labeled test activations; omit to cross-validate")
    e.add_argument("--folds", type=int, default=5)
    e.add_argument("--repeats", type=int, default=3, help="CV repeats with different shuffles")
    e.add_argument("--k", type=int, nargs="+", default=[20])
    e.add_argument("--tie_break", choices=["margin", "none"], default="margin")
    e.add_argument("-o", "--output", help="write the report as JSON")
    e.set_defaults(fn=cmd_eval)

    args = p.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
