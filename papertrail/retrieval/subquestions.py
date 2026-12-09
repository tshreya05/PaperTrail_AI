"""One search query per named paper, written by the local model.

"How did models do on Long Range Arena's Path-X task, and which later model solved it?"
asks the benchmark paper one thing and the S4 paper another. Searching each paper with the
whole question matches neither half well (PLAN.md, named-paper diagnostic: only 19/40
evidence passages in their own paper's top 4). The prompt is fixed by the pre-registration
(PLAN.md, per-paper sub-questions, 9 Dec); change it only with a new one.
"""

from pydantic import RootModel

from papertrail import llm

SYSTEM = (
    "You turn a question about several research papers into one search query per paper. "
    "For each paper, write a short standalone search query (at most 20 words) that asks only for "
    "the part of the question that this paper should answer. Keep the method and dataset names "
    "used in the question. Do not answer the question."
)


class SubQueries(RootModel[dict[str, str]]):
    pass


def schema(labels: list[str]) -> dict:
    return {
        "type": "object",
        "properties": {label: {"type": "string"} for label in labels},
        "required": labels,
    }


def user_prompt(question: str, titles: list[str]) -> str:
    papers = "\n".join(f"P{i}: {t}" for i, t in enumerate(titles, 1))
    return f"Question: {question}\n\nPapers:\n{papers}"


def write_subqueries(question: str, titles: list[str]) -> list[str]:
    """One query per title, in order. Falls back to the question itself for any paper whose
    query is missing or empty, or for all of them if the model call fails."""
    labels = [f"P{i}" for i in range(1, len(titles) + 1)]
    try:
        out = llm.complete_json(SYSTEM, user_prompt(question, titles), SubQueries, schema=schema(labels)).root
    except llm.LLMError:
        return [question] * len(titles)
    return [(out.get(label) or "").strip() or question for label in labels]
