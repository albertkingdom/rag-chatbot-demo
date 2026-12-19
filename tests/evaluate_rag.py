"""Offline, end-to-end RAG evaluation with RAGAS.

Runs every question in the golden set through the EXISTING retrieval and
generation chains, collects (question, contexts, answer, ground_truth) samples,
and scores them with RAGAS using the project's existing LLM and embeddings as
the judge. Prints a per-metric summary table, writes a JSON report, and exits
non-zero if any metric falls below its threshold so it can later gate CI.

Usage:
    python -m tests.evaluate_rag

Thresholds can be overridden per metric via env vars, e.g.
    RAG_EVAL_MIN_FAITHFULNESS=1.0 python -m tests.evaluate_rag
"""
import asyncio
import json
import math
import os
import sys
from statistics import fmean

from tabulate import tabulate

DATASET_PATH = "tests/rag_eval_data.json"
REPORT_PATH = "tests/rag_eval_report.json"

METRIC_NAMES = ["faithfulness", "answer_relevancy", "context_precision", "context_recall"]
DEFAULT_THRESHOLD = 0.70

# Credentials required by the RAGAS judge models (LLM + embeddings).
REQUIRED_CREDENTIALS = {
    "OPENROUTER_API_KEY": "LLM (OpenRouter / generation + RAGAS judge)",
    "OPENAI_API_KEY": "embeddings (OpenAI / RAGAS judge)",
}


def load_dataset(path: str) -> list[dict]:
    """Load the golden set. Returns [] if the file is missing or empty."""
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, list) else []


def missing_credentials() -> list[str]:
    """Return the names of required credentials that are not set."""
    return [name for name in REQUIRED_CREDENTIALS if not os.environ.get(name)]


def load_thresholds() -> dict:
    """Per-metric minimum thresholds, overridable via RAG_EVAL_MIN_<METRIC>."""
    thresholds = {}
    for name in METRIC_NAMES:
        override = os.environ.get(f"RAG_EVAL_MIN_{name.upper()}")
        thresholds[name] = float(override) if override is not None else DEFAULT_THRESHOLD
    return thresholds


async def collect_samples(cases: list[dict]) -> list[dict]:
    """Run each case through the existing retrieval + generation chains."""
    from src.rag_pipeline import _today_str, get_generation_chain, get_retrieval_chain

    retrieval_chain = get_retrieval_chain()
    generation_chain = get_generation_chain()

    samples = []
    for i, case in enumerate(cases, 1):
        question = case["question"]
        bundle = await retrieval_chain.ainvoke(question)
        contexts = bundle.get("contexts", []) or []
        context_text = bundle.get("context", "")
        answer = await generation_chain.ainvoke(
            {"context": context_text, "question": question, "history": "", "today": _today_str()}
        )
        sample = {
            "question": question,
            "answer": answer,
            "contexts": contexts,
            "ground_truth": case["ground_truth"],
        }
        if bundle.get("rerank_error"):
            # The chain fell back to fused order; main() refuses to score it.
            sample["rerank_error"] = bundle["rerank_error"]
        samples.append(sample)
        print(f"[evaluate] collected {i}/{len(cases)}: {question} ({len(contexts)} contexts)")
    return samples


def _build_judge_llm():
    """Derive a judge LLM from the project's existing LLM.

    Reuses the same model id and OpenRouter credentials as ``get_llm()`` (no new
    provider), but disables streaming and sets an explicit ``max_tokens`` so RAGAS
    receives complete, finished generations. The shared ``get_llm()`` is tuned for
    streamed chat and raises ``LLMDidNotFinishException`` inside RAGAS otherwise.
    """
    from langchain_openai import ChatOpenAI
    from src.services import get_llm

    base = get_llm()
    api_key = base.openai_api_key
    if hasattr(api_key, "get_secret_value"):
        api_key = api_key.get_secret_value()
    return ChatOpenAI(
        model=base.model_name,
        temperature=0,
        streaming=False,
        max_tokens=4096,
        openai_api_key=api_key,
        openai_api_base=base.openai_api_base,
    )


def score_with_ragas(samples: list[dict]):
    """Score collected samples with RAGAS, reusing the project's LLM/embeddings."""
    from tests import ragas_compat  # noqa: F401  (must run before importing ragas)
    from ragas import evaluate, EvaluationDataset, SingleTurnSample
    from ragas.metrics import (
        faithfulness,
        answer_relevancy,
        context_precision,
        context_recall,
    )
    from ragas.llms import LangchainLLMWrapper
    from ragas.embeddings import LangchainEmbeddingsWrapper
    from src.services import get_embeddings

    dataset = EvaluationDataset(
        samples=[
            SingleTurnSample(
                user_input=s["question"],
                retrieved_contexts=s["contexts"],
                response=s["answer"],
                reference=s["ground_truth"],
            )
            for s in samples
        ]
    )

    return evaluate(
        dataset=dataset,
        metrics=[faithfulness, answer_relevancy, context_precision, context_recall],
        llm=LangchainLLMWrapper(_build_judge_llm()),
        embeddings=LangchainEmbeddingsWrapper(get_embeddings()),
    )


def faithfulness_statements(trace: dict) -> list[dict] | None:
    """Keep only the NLI verdicts, not the statement generator or raw prompts."""
    for prompt in trace.get("faithfulness", {}).values():
        output = prompt.get("output")
        if hasattr(output, "model_dump"):
            output = output.model_dump()
        if not isinstance(output, dict):
            continue
        statements = output.get("statements")
        if statements and all(
            isinstance(item, dict) and {"statement", "verdict", "reason"} <= item.keys()
            for item in statements
        ):
            return [{key: item[key] for key in ("statement", "verdict", "reason")} for item in statements]
    return None


def build_report(samples: list[dict], result, thresholds: dict) -> dict:
    """RAGAS returns scores and traces in dataset order, even for repeated questions."""
    if len(result.scores) != len(samples):
        raise ValueError("RAGAS score count differs from the sample count")
    traces = result.traces if len(result.traces) == len(samples) else [{}] * len(samples)
    cases = []
    for i, (sample, scores, trace) in enumerate(zip(samples, result.scores, traces), 1):
        row = {}
        for name in METRIC_NAMES:
            value = scores.get(name)
            if value is None or not math.isfinite(value):
                raise ValueError(f"case {i} has no finite score for {name}")
            row[name] = float(value)
        cases.append({
            **sample,
            "metrics": row,
            "faithfulness_statements": faithfulness_statements(trace),
        })

    metrics = {
        name: round(fmean(case["metrics"][name] for case in cases), 4)
        for name in METRIC_NAMES
    }
    return {
        "metrics": metrics,
        "thresholds": thresholds,
        "passed": all(metrics[name] >= thresholds[name] for name in metrics),
        "num_cases": len(cases),
        "cases": cases,
    }


def print_summary(report: dict) -> None:
    """Print an aligned per-metric table marking any failing metric."""
    rows = []
    for name, score in report["metrics"].items():
        threshold = report["thresholds"][name]
        status = "PASS" if score >= threshold else "FAIL ✗"
        rows.append([name, f"{score:.4f}", f"{threshold:.2f}", status])
    print()
    print(tabulate(rows, headers=["metric", "score", "threshold", "status"], tablefmt="github"))
    print()
    print(f"Cases: {report['num_cases']} | Overall: {'PASS ✓' if report['passed'] else 'FAIL ✗'}")


def main() -> int:
    # Step 1: dataset must exist and be non-empty before touching the pipeline.
    cases = load_dataset(DATASET_PATH)
    if not cases:
        print(f"[evaluate] ERROR: dataset '{DATASET_PATH}' is missing or empty. Nothing to evaluate.")
        return 1

    # Step 2: required judge credentials must be present before any scoring.
    missing = missing_credentials()
    if missing:
        for name in missing:
            print(f"[evaluate] ERROR: missing credential {name} — required for {REQUIRED_CREDENTIALS[name]}.")
        return 1

    # Step 3: collect samples from the real pipeline.
    print(f"[evaluate] Collecting samples for {len(cases)} case(s)...")
    samples = asyncio.run(collect_samples(cases))

    # A rerank failure silently swaps in fused-order context; scoring that
    # would mix two different pipelines into one number, so stop here.
    failed = [s["question"] for s in samples if s.get("rerank_error")]
    if failed:
        print(f"[evaluate] ERROR: rerank failed for {len(failed)}/{len(samples)} case(s); not scoring.")
        for question in failed:
            print(f"[evaluate]   rerank failed: {question}")
        return 1

    # Step 4: score with RAGAS.
    print("[evaluate] Scoring with RAGAS...")
    result = score_with_ragas(samples)

    # Step 5: report + threshold gate.
    try:
        report = build_report(samples, result, load_thresholds())
    except ValueError as exc:
        print(f"[evaluate] ERROR: {exc}")
        return 1
    with open(REPORT_PATH, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print_summary(report)
    print(f"[evaluate] Report written to '{REPORT_PATH}'.")

    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
