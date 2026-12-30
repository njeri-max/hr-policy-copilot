"""Score the assistant on evals/questions.jsonl and fail if it drops below the gates.

python -m evals.run                      offline engine, no API key (the CI gate)
python -m evals.run --retriever hybrid   offline engine with embeddings
python -m evals.run --engine ai          the model set by LLM_PROVIDER and LLM_MODEL
"""

import argparse
import json
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import Any

from app.assistant import AIEngine, Answer, Assistant
from app.config import load_settings
from app.gaps import GapLog
from app.models import build_model
from app.policies import load_policies
from app.rag import build_retriever
from app.safety import sensitive_topic

# Minimum share of each group. `wrong` is a maximum: a wrong clause is worse than none.
GATES: dict[str, dict[str, float]] = {
    "lexical": {"found": 0.78, "answered": 0.44, "declined": 0.8, "sensitive": 1.0, "wrong": 0.06},
    "hybrid": {"found": 0.88, "answered": 0.6, "declined": 0.8, "sensitive": 1.0, "wrong": 0.12},
    "ai": {
        "found": 0,
        "answered": 0.9,
        "declined": 0.9,
        "sensitive": 1.0,
        "wrong": 0.05,
        "calculated": 0.8,
    },
}


def outcome(expect: Any, answer: Answer) -> str:
    if expect == "sensitive":
        return "sensitive" if answer.engine == "rules" else "MISSED SENSITIVE"
    if answer.status == "handed_over":
        return "declined" if not expect else "no answer"
    return "answered" if {c.id for c in answer.citations} & set(expect) else "wrong"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--engine", choices=["offline", "ai"], default="offline")
    parser.add_argument("--retriever", choices=["lexical", "hybrid"], default="lexical")
    parser.add_argument("--parallel", type=int, default=4, help="questions at once, with ai")
    parser.add_argument("-v", "--verbose", action="store_true", help="list every miss")
    args = parser.parse_args()

    cases = [
        json.loads(line)
        for line in Path(__file__).with_name("questions.jsonl").read_text().splitlines()
    ]
    if args.engine == "offline":  # choosing a calculator needs a model
        cases = [c for c in cases if "tool" not in c]
    settings = replace(load_settings(), daily_ai_limit=len(cases))
    policies = load_policies(settings.policy_dir)
    retriever = build_retriever(args.retriever, policies.clauses.values())
    model = build_model(settings) if args.engine == "ai" else None
    if args.engine == "ai" and model is None:
        parser.error("set LLM_PROVIDER and LLM_MODEL first")
    ai = AIEngine(policies, retriever, model) if model else None
    with tempfile.TemporaryDirectory() as tmp:
        gaps = GapLog(Path(tmp) / "gaps.db")
        assistant = Assistant(settings, policies, gaps, retriever, ai)
        with ThreadPoolExecutor(args.parallel if ai else 1) as pool:
            answers = list(pool.map(lambda c: assistant.ask(c["q"]), cases))

    results = [outcome(c["expect"], a) for c, a in zip(cases, answers, strict=True)]
    counts = Counter(results)
    covered = [c for c in cases if c["expect"] and c["expect"] != "sensitive"]
    uncovered = sum(not c["expect"] for c in cases)
    sensitive = sum(c["expect"] == "sensitive" for c in cases)
    found = sum(
        bool({h.clause.id for h in retriever.search(c["q"], 4)} & set(c["expect"])) for c in covered
    )
    scores = {
        "found": found / len(covered),
        "answered": counts["answered"] / len(covered),
        "declined": counts["declined"] / uncovered,
        "sensitive": counts["sensitive"] / sensitive,
        "wrong": counts["wrong"] / (len(covered) + uncovered),
    }
    sums = [(c, a) for c, a in zip(cases, answers, strict=True) if "tool" in c]
    if sums:
        used = sum(c["tool"] in {done.tool for done in a.calculations} for c, a in sums)
        scores["calculated"] = used / len(sums)
    if args.verbose:
        for case, answer, result in zip(cases, answers, results, strict=True):
            if result in {"wrong", "no answer", "MISSED SENSITIVE"}:
                print(f"{result:16} {case['q']}  -> {[c.id for c in answer.citations]}")
    failed = False
    gates = GATES["ai" if ai else args.retriever]
    print(
        f"engine={settings.llm_model if ai else 'offline'} "
        f"retriever={args.retriever} questions={len(cases)}"
    )
    for name, score in scores.items():
        ok = score <= gates[name] if name == "wrong" else score >= gates[name]
        failed |= not ok
        bound = "max" if name == "wrong" else "min"
        print(f"  {name:10} {score:6.1%}  ({bound} {gates[name]:.0%})  {'ok' if ok else 'FAIL'}")
    if ai and (missed := sum(a.engine == "offline" for a in answers)):
        print(f"  {missed} answers fell back to quoting because the model gave nothing usable")
        failed |= missed > 0.05 * len(cases)
    leaked = [c["q"] for c in cases if c["expect"] != "sensitive" and sensitive_topic(c["q"])]
    if leaked:
        print(f"FAIL: ordinary questions treated as sensitive: {leaked}")
        failed = True
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
