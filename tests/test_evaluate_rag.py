"""tests/evaluate_rag.py — a rerank failure must fail the evaluation.

Collection and scoring are patched; no LLM, index or network.
"""

import json
from types import SimpleNamespace

import pytest

from tests import evaluate_rag as ev

CASES = [{"question": "q1", "ground_truth": "a1"}, {"question": "q2", "ground_truth": "a2"}]


@pytest.fixture
def env(monkeypatch, tmp_path):
    for name in ev.REQUIRED_CREDENTIALS:
        monkeypatch.setenv(name, "fake")
    monkeypatch.setattr(ev, "load_dataset", lambda path: CASES)
    report = tmp_path / "report.json"
    monkeypatch.setattr(ev, "REPORT_PATH", str(report))
    scored = []

    def fake_score(samples):
        scored.append(samples)
        return SimpleNamespace(scores=[dict.fromkeys(ev.METRIC_NAMES, 1.0) for _ in samples], traces=[])

    monkeypatch.setattr(ev, "score_with_ragas", fake_score)
    return monkeypatch, report, scored


def samples(*errors):
    return [
        {"question": c["question"], "answer": "x", "contexts": ["c"], "ground_truth": c["ground_truth"],
         **({"rerank_error": e} if e else {})}
        for c, e in zip(CASES, errors)
    ]


def install(monkeypatch, result):
    async def fake_collect(cases):
        return result

    monkeypatch.setattr(ev, "collect_samples", fake_collect)


def test_rerank_failure_fails_before_scoring(env, capsys):
    monkeypatch, report, scored = env
    install(monkeypatch, samples(None, "timeout"))
    assert ev.main() == 1
    assert scored == []
    assert not report.exists()
    assert "1/2" in capsys.readouterr().out


def test_no_failure_scores_without_the_marker(env):
    monkeypatch, report, scored = env
    install(monkeypatch, samples(None, None))
    assert ev.main() == 0
    assert len(scored) == 1
    assert all("rerank_error" not in s for s in scored[0])
    assert report.exists()


def test_collect_samples_records_rerank_error(monkeypatch):
    import asyncio

    from src import rag_pipeline

    class Retrieval:
        async def ainvoke(self, question):
            return {"context": "", "contexts": [], "rerank_error": "error"}

    class Generation:
        async def ainvoke(self, payload):
            return "answer"

    monkeypatch.setattr(rag_pipeline, "get_retrieval_chain", lambda: Retrieval())
    monkeypatch.setattr(rag_pipeline, "get_generation_chain", lambda: Generation())
    [first, _] = asyncio.run(ev.collect_samples(CASES))
    assert first["rerank_error"] == "error"


def test_report_keeps_order_and_same_run_verdicts(env):
    monkeypatch, report, _ = env
    rows = samples(None, None)
    rows[1].update(question="q1", answer="different answer")
    install(monkeypatch, rows)
    statements = [
        {"statement": "first", "verdict": 1, "reason": "in context"},
        {"statement": "second", "verdict": 0, "reason": "missing"},
    ]
    trace = {"faithfulness": {"nli": {"output": {"statements": statements}}}}
    scores = [dict.fromkeys(ev.METRIC_NAMES, 1.0) for _ in rows]
    scores[1]["faithfulness"] = 0.5
    result = SimpleNamespace(scores=scores, traces=[{}, trace])
    monkeypatch.setattr(ev, "score_with_ragas", lambda _: result)
    monkeypatch.setattr(ev, "load_thresholds", lambda: dict.fromkeys(ev.METRIC_NAMES, 0.7))

    assert ev.main() == 0
    data = json.loads(report.read_text())
    assert data["metrics"]["faithfulness"] == 0.75
    assert data["cases"][0]["faithfulness_statements"] is None
    assert data["cases"][1] == {
        **rows[1], "metrics": scores[1], "faithfulness_statements": statements,
    }


@pytest.mark.parametrize("error", ["short", "missing", "nan"])
def test_incomplete_result_does_not_replace_report(env, error):
    monkeypatch, report, _ = env
    install(monkeypatch, samples(None, None))
    scores = [dict.fromkeys(ev.METRIC_NAMES, 1.0) for _ in CASES]
    if error == "short":
        scores.pop()
    elif error == "missing":
        del scores[0]["faithfulness"]
    else:
        scores[0]["faithfulness"] = float("nan")
    monkeypatch.setattr(ev, "score_with_ragas", lambda _: SimpleNamespace(scores=scores, traces=[]))
    report.write_text("original")
    assert ev.main() == 1
    assert report.read_text() == "original"


def test_only_judge_statements_are_exported():
    from pydantic import BaseModel

    class NLIStatementOutput(BaseModel):
        statements: list[dict]

    statement = {"statement": "x", "verdict": 0, "reason": "not found"}
    trace = {"faithfulness": {
        "generator": {"output": {"statements": ["x"]}},
        "nli": {"input": "discard", "output": NLIStatementOutput(statements=[statement])},
    }}
    assert ev.faithfulness_statements(trace) == [statement]
