#!/usr/bin/env python3
"""Combine the numbers and Claude's verdict into REPORT.md and result.json.

Inputs: --stats (trusted stats.json from stats.py), --explained-stats (stats.py without the
problems that Claude lists as explained), compare/meta.json (prepare job),
work/verdict.json and work/analysis.md (Claude), and the workflow env
(PREPARE_RESULT, PR_URL, PR_SHA, AUTHOR, ADAPTER, HARBOR_VERSION, RUN_URL, AGENT, AGENT_MODEL,
TIMEOUT_MULTIPLIER, VERIFIER_ENV).
result.json holds the text for the Verification cell:
  human: 66.67 ± 0.67
  auto: 66.33 ± 1.45
  without N explained problems: human 68.77 ± 0.93, auto 69.12 ± 0.70   (only then)
  match[: <summary>] | no match (<cause>): <summary> | failed: <cause>
If Claude's verdict is missing or invalid, the fixed rule from stats.json is used.
A match that rests on explained problems stays a match only if the kept ranges overlap
without them; otherwise it becomes "no match (unclear)".
"""
import argparse
import json
import os
import sys
from pathlib import Path

VERDICTS = {"match", "no match", "failed"}
CAUSES = {"infra", "auto adapter", "human adapter", "unclear"}
SIDES = {"auto", "human"}


def load_json(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return None


def one_line(text, limit=300):
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def claude_verdict(raw):
    """Return (verdict, cause, summary, explained) or None when Claude's file is not usable."""
    if not isinstance(raw, dict) or raw.get("verdict") not in VERDICTS:
        return None
    cause = raw.get("cause")
    if raw["verdict"] == "no match" and cause not in CAUSES:
        cause = "unclear"
    if raw["verdict"] != "no match":
        cause = None
    explained = []
    for item in raw.get("explained") if isinstance(raw.get("explained"), list) else []:
        if isinstance(item, dict) and item.get("problem") is not None and item.get("side") in SIDES:
            explained.append({"problem": one_line(item["problem"], 100), "side": item["side"],
                              "reason": one_line(item.get("reason"), 300)})
    return raw["verdict"], cause, one_line(raw.get("summary")), explained


def verdict_line(verdict, cause, summary):
    if verdict == "match":
        return f"match: {summary}" if summary else "match"
    if verdict == "no match":
        return f"no match ({cause}): {summary}" if summary else f"no match ({cause})"
    return f"failed: {summary}" if summary else "failed"


def score_lines(stats):
    lines = []
    for side in ("human", "auto"):
        s = (stats.get("sides") or {}).get(side) or {}
        if s.get("mean") is not None:
            lines.append(f"{side}: {s['mean']:.2f} ± {s['sem']:.2f}")
    return lines


def explained_line(explained_stats):
    s = explained_stats.get("sides") or {}
    parts = [f"{side} {s[side]['mean']:.2f} ± {s[side]['sem']:.2f}" for side in ("human", "auto")
             if (s.get(side) or {}).get("mean") is not None]
    return f"without {len(explained_stats.get('excluded') or [])} explained problems: " + ", ".join(parts)


def decide(meta, stats, claude, prepare_result, explained_stats=None):
    """Return (cell, verdict, source)."""
    status = meta.get("status")
    if status == "no_human_adapter":
        return "no human adapter", "no human adapter", "prepare"
    if status != "ok":
        reason = meta.get("reason") or f"the prepare job ended with {prepare_result or 'no result'}"
        return f"failed: {one_line(reason)}", "failed", "prepare"
    if not stats.get("available"):
        return f"failed: {one_line(stats.get('reason'))}", "failed", "stats"
    lines = score_lines(stats)
    if claude:
        verdict, cause, summary, explained = claude
        source = "claude"
        if verdict == "match" and explained and not stats.get("overlap"):
            closed = bool(explained_stats and explained_stats.get("available")
                          and explained_stats.get("overlap") and not explained_stats.get("problems"))
            if explained_stats and explained_stats.get("available"):
                lines.append(explained_line(explained_stats))
            if not closed:
                verdict, cause = "no match", "unclear"
                summary = "the gap remains without the problems that Claude explained; " + summary
    else:
        verdict, cause = stats["rule_verdict"], None
        summary = "; ".join(stats["problems"][:2]) if verdict == "failed" else ""
        if verdict == "no match":
            cause, summary = "unclear", "Claude's analysis is missing"
        source = "rule"
    return "\n".join(lines + [verdict_line(verdict, cause, summary)]), verdict, source


def fmt(value):
    return "–" if value is None else f"{value:.2f}"


def explained_md(claude, explained_stats):
    explained = claude[3] if claude else []
    if not explained:
        return []
    out = ["## Explained problems", "",
           "Problems where the two adapters differ and one of them keeps the original benchmark "
           "(side `human`: the human task departs from the original; side `auto`: the auto adapter "
           "fixes or excludes a defect of the original and its README states the fix with a source).", "",
           "| problem | side | reason |", "|---|---|---|"]
    out += [f"| {e['problem']} | {e['side']} | {e['reason'].replace('|', '/')} |" for e in explained]
    if explained_stats and explained_stats.get("available"):
        out += ["", f"Without them ({explained_stats['n_pairs']} pairs):", "",
                "| Side | kept mean ± SEM | kept range |", "|---|---|---|"]
        for side in ("human", "auto"):
            s = explained_stats["sides"][side]
            rng = f"{s['range'][0]:.2f} – {s['range'][1]:.2f}" if s["range"] else "–"
            ms = f"{s['mean']:.2f} ± {s['sem']:.2f}" if s["mean"] is not None else "–"
            out.append(f"| {side} | {ms} | {rng} |")
        out += ["", f"Kept ranges overlap without them: {explained_stats['overlap']}."]
        if explained_stats.get("excluded_not_paired"):
            out += ["", "Listed but not paired (ignored): " + ", ".join(explained_stats["excluded_not_paired"][:20])]
    elif explained_stats:
        out += ["", f"Not recomputed: {explained_stats.get('reason')}"]
    return out + [""]


def report_md(env, meta, stats, cell, verdict, source, analysis, extra=()):
    benchmark = meta.get("benchmark") or env.get("ADAPTER", "").removesuffix("-autoadapter")
    sha = (env.get("PR_SHA") or "")[:7]
    out = [f"# Comparison: {benchmark}", "",
           "| | |", "|---|---|",
           f"| Pull request | {env.get('PR_URL', '')} ({sha}) |",
           f"| Author | @{env.get('AUTHOR', '')} |",
           f"| Run | {env.get('RUN_URL', '')} |",
           f"| Harbor | {env.get('HARBOR_VERSION', '')} |",
           f"| Agent | {env.get('AGENT', '')} + {env.get('AGENT_MODEL', '')} |",
           f"| Time limits | task time limits x {env.get('TIMEOUT_MULTIPLIER', '')} |"]
    verifier_env = json.loads(env.get("VERIFIER_ENV") or "{}")
    if verifier_env:
        out.append("| Verifier env | " + ", ".join(f"{k}={v}" for k, v in verifier_env.items()) + " |")
    if meta.get("status") == "ok":
        out += [
            f"| Auto adapter | `{meta.get('auto_adapter')}`; dataset harbor-framework/harbor-datasets"
            f"#{meta.get('auto_dataset_pr')} `datasets/{meta.get('auto_dataset')}` at "
            f"{(meta.get('auto_dataset_commit') or '')[:12]} ({meta.get('auto_task_count')} tasks) |",
            f"| Human adapter | `{meta.get('human_adapter')}`; dataset `datasets/{meta.get('human_dataset')}` "
            f"at {(meta.get('human_dataset_commit') or '')[:12]} ({meta.get('human_task_count')} tasks) |",
            f"| Why this human adapter | {one_line(meta.get('human_adapter_reason'), 500)} |",
            f"| Compared problems | {meta.get('paired_count')} of {meta.get('paired_all_count')} paired: "
            f"human parity set from `{meta.get('parity_source')}` (human parity size {meta.get('parity_size')}) |",
            f"| Parity note | {one_line(meta.get('parity_note'), 500)} |",
        ]
    out += [f"| Verdict | {cell.splitlines()[-1]} (from {source}) |", ""]

    if stats.get("available"):
        runs = [f"run{i}" for i in range(1, stats["runs_expected"] + 1)]
        out += ["## Scores (percent of paired problems)", "",
                "| Side | " + " | ".join(runs) + " | kept mean ± SEM | kept range |",
                "|---|" + "---|" * (len(runs) + 2)]
        for side in ("human", "auto"):
            s = stats["sides"][side]
            cells = [fmt(s["runs"][r].get("score")) if s["runs"][r]["present"] else "missing" for r in runs]
            rng = f"{s['range'][0]:.2f} – {s['range'][1]:.2f}" if s["range"] else "–"
            ms = f"{s['mean']:.2f} ± {s['sem']:.2f}" if s["mean"] is not None else "–"
            out.append(f"| {side} | " + " | ".join(cells) + f" | {ms} | {rng} |")
        out += ["", f"Kept ranges overlap: {stats['overlap']}. Fixed rule says: {stats['rule_verdict']}.", ""]
        if stats["problems"]:
            out += ["Problems:", ""] + [f"- {p}" for p in stats["problems"]] + [""]
        errors = []
        for side in ("human", "auto"):
            for run, info in stats["sides"][side]["runs"].items():
                if info.get("exceptions"):
                    errors.append(f"- {side} {run}: " + ", ".join(
                        f"{k} x{v}" for k, v in sorted(info["exceptions"].items())))
        if errors:
            out += ["Exceptions per run:", ""] + errors + [""]
    elif meta.get("status") == "ok":
        out += [f"No scores: {stats.get('reason')}", ""]

    if meta.get("status") == "ok":
        out += ["## Pairing", "", f"Rule: {one_line(meta.get('pairing_rule'), 600)}", "",
                f"Notes: {one_line(meta.get('notes'), 1500)}", ""]
    elif meta.get("reason"):
        out += ["## Prepare", "", one_line(meta.get("reason"), 1500), ""]
    out += list(extra)
    if analysis:
        out += ["## Claude's analysis", "", analysis.strip(), ""]
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--stats", required=True)
    ap.add_argument("--explained-stats", help="stats.json of stats.py without the explained problems")
    ap.add_argument("--compare", default="compare")
    ap.add_argument("--work", default="work")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    env = os.environ
    meta = load_json(Path(args.compare) / "meta.json") or {}
    stats = load_json(args.stats) or {"available": False, "reason": "stats.json is missing"}
    claude = claude_verdict(load_json(Path(args.work) / "verdict.json"))
    analysis_path = Path(args.work) / "analysis.md"
    analysis = analysis_path.read_text()[:20000] if analysis_path.is_file() else ""

    explained_stats = load_json(args.explained_stats) if args.explained_stats else None
    cell, verdict, source = decide(meta, stats, claude, env.get("PREPARE_RESULT"), explained_stats)
    benchmark = meta.get("benchmark") or env.get("ADAPTER", "").removesuffix("-autoadapter")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    extra = explained_md(claude, explained_stats)
    (out / "REPORT.md").write_text(report_md(env, meta, stats, cell, verdict, source, analysis, extra) + "\n")
    result = {"benchmark": benchmark, "author": env.get("AUTHOR", ""), "pr_url": env.get("PR_URL", ""),
              "cell": cell, "verdict": verdict, "verdict_source": source}
    (out / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print(cell)
    return 0


if __name__ == "__main__":
    sys.exit(main())
