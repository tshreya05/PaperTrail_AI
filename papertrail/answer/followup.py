"""Follow-up questions: rewrite "Who wrote it?" into a complete question before answering.

Each question is answered from a fresh search of the papers, so a follow-up that leans on the
conversation ("and the second paper?", "who wrote it?", "why?") would be searched as it is,
without knowing what "it" is. When the app sends the previous question and answer, and the new
question looks like it depends on them, the language model rewrites it into a question that
stands on its own. The rewritten question is what gets answered, and it is shown to the user,
so what was actually asked is never hidden.

Only follow-ups are touched: a question with no conversation before it (every evaluation
question) is answered exactly as before, and so is a question with no word that points back.
If the model fails, the question is answered as typed.
"""

import logging
import re

from pydantic import BaseModel

from papertrail import llm

log = logging.getLogger("papertrail.followup")

MAX_ANSWER_CHARS = 1500
MAX_QUESTION_CHARS = 400

# Words that point back at the conversation. A question with none of them, and of more than a
# few words, is taken to stand on its own and is not sent to the model.
_POINTS_BACK = re.compile(
    r"\b(it|its|it's|they|them|their|theirs|this|that|these|those|he|she|him|his|her|both|either|neither"
    r"|former|latter|same|other|another|above|previous|earlier|first one|second one|last one"
    r"|the (first|second|third|last|other) (one|paper|study|article|model|method)"
    r"|the (paper|study|article|authors|model|method|approach)"
    r"|also|too|instead|more|further|elaborate|again)\b"
    r"|^\s*(and|but|so|what about|how about|why|how come|what else)\b",
    re.IGNORECASE,
)
SHORT_WORDS = 4


class Turn(BaseModel):
    question: str
    answer: str = ""  # the answer's text, citation markers removed
    papers: list[str] = []  # titles of the papers the answer cited


class RewriteOut(BaseModel):
    question: str


SYSTEM = """You rewrite a follow-up question so it can be understood without the conversation.

You get the conversation so far (questions, answers and the papers they cited) and a new question.
If the new question refers to something in the conversation ("it", "they", "the second paper",
"why?", "and the other one?"), rewrite it as one complete question that names what it refers to,
using paper titles exactly as given. Keep the asker's meaning and wording otherwise; do not answer
it, add facts, or add papers the conversation did not mention.
If the new question already stands on its own, return it unchanged.
Return JSON: {"question": "..."}."""


def looks_like_follow_up(question: str) -> bool:
    return bool(_POINTS_BACK.search(question)) or len(question.split()) <= SHORT_WORDS


def _conversation(history: list[Turn]) -> str:
    parts = []
    for i, t in enumerate(history, 1):
        answer = " ".join(t.answer.split())[:MAX_ANSWER_CHARS] or "(no answer)"
        papers = "; ".join(f'"{p}"' for p in t.papers) or "(none)"
        parts.append(f"Question {i}: {t.question}\nAnswer {i}: {answer}\nPapers cited: {papers}")
    return "\n\n".join(parts)


def _same(a: str, b: str) -> bool:
    norm = lambda s: re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()  # noqa: E731
    return norm(a) == norm(b)


def standalone(question: str, history: list[Turn] | None) -> str | None:
    """The rewritten question, or None when the question is answered as typed (no conversation,
    nothing points back, the model returned it unchanged, or the model failed)."""
    if not history or not looks_like_follow_up(question):
        return None
    user = f"Conversation:\n\n{_conversation(history)}\n\nNew question: {question}"
    try:
        out = llm.complete_json(SYSTEM, user, RewriteOut)
    except llm.LLMError as e:
        log.warning("Could not rewrite the follow-up, answering it as typed: %s", e)
        return None
    rewritten = " ".join(out.question.split())
    if not rewritten or len(rewritten) > MAX_QUESTION_CHARS or _same(rewritten, question):
        return None
    return rewritten
