# Labelling guide — evaluation questions

The evaluation numbers in the README are only as trustworthy as these labels. Two rules
matter more than anything else:

1. **Write every label before the system answers that question.** Never look at a
   PaperTrail answer for a question and then write or edit its label.
2. **Copy evidence exactly from the PDF.** Scoring is automatic, and it works by finding
   your evidence phrase in the paper's text.

When the sheet is done, run the validator, fix what it reports, then freeze the labels
(see the end). After freezing, labels do not change; mistakes found later go in `notes`
and in `eval/FAILURES.md`, not into the label.

## How this set is made (decided 26 Nov)

Questions are **drafted by the AI assistant** from the PDFs (evidence copied from the parsed
text, never from PaperTrail output) and **reviewed by the author** against the papers. Draft
rows carry `AI DRAFT - review against the PDF` in `notes`. For each draft row:

1. Open the PDF at the page in `notes` and check the evidence phrase is there and proves the answer.
2. Check `expected_answer` is right and complete; for contradiction rows, check every stance (rows marked `REVIEW:` need a decision).
3. Edit anything wrong, or delete the row. Then replace `AI DRAFT - review against the PDF` with `reviewed` (keep the rest of the note).
4. Only freeze when every row says `reviewed`.

**What actually happened (26 Nov):** the author delegated the review. All 75 rows were
checked by a second AI pass (evidence found in the paper, page matches the note, every
number in the expected answer backed by the evidence, unanswerable questions re-checked
for absence); 6 fixes were made; 6 judgement rows (Q020, Q022, Q053, Q062, Q065, Q067)
were decided by the AI on the author's instruction. Rows say `checked (AI second pass ...;
not human-reviewed)`. **No independent human review has been done.**

The README must therefore say the set was **AI-drafted and AI-checked**. To be able to say
"author spot-checked", check this fixed random sample of 10 rows against the PDFs before
freezing and add `spot-checked by author` to their notes: Q001, Q002, Q014, Q037, Q039, Q047, Q054, Q066, Q070, Q075.

The original plan was: Questions used to tune
prompts during development (Days 7 and 12) are deliberately not in this set.

## The sheet: `eval/questions.csv`

Open it in Excel (or any spreadsheet). One row per question. Rows whose `id` starts with
`EX` are examples and are ignored. In list cells, separate items with ` | ` (space, bar, space).

| Column | What to write |
|---|---|
| `id` | `Q001`, `Q002`, … |
| `type` | `single`, `multi`, `contradiction`, or `unanswerable` (see below) |
| `question` | The question, as a user would type it |
| `papers` | arXiv IDs of the paper(s) the question is about, e.g. `1706.03762 \| 1804.09849` |
| `expected_answer` | A short correct answer in your own words |
| `evidence` | Phrase(s) **copied exactly** from the PDF that prove the answer, 5–25 words each. One per paper for multi-paper questions. Empty for `unanswerable`. |
| `evidence_paper` | The arXiv ID each evidence phrase comes from, in the same order |
| `expected_stances` | `contradiction` only: every paper's stance, e.g. `1706.03762=supporting \| 1804.09849=contradicting \| 1905.10650=not_addressing` |
| `notes` | Anything useful: page number, why it is tricky, an alternative answer you would also accept |

### Editing in Excel

- Excel reads arXiv IDs as numbers and drops trailing zeros when it saves (`1901.02860` becomes
  `1901.0286`). The validator and the evaluation tools repair this automatically, so you can ignore it.
- When saving, keep the format **CSV UTF-8** (Excel may ask); plain "CSV" can corrupt symbols such as `√`, `×` or `’` in evidence phrases. The validator will report any evidence it can no longer find.
- **Close Excel before running the validator or freezing**: an open sheet is locked, and saving after freezing changes the fingerprint, so the evaluation will refuse to run until you freeze again.

## Question types and target mix (about 75 in total)

| Type | Target | What it tests | Example |
|---|---|---|---|
| `single` | ~35 | One fact from one paper, with a page citation | "What dropout rate did the base Transformer use?" |
| `multi` | ~20 | Combining facts from 2+ papers | "Which uses more attention heads by default, BERT-base or the base Transformer?" |
| `contradiction` | ~10 | The evidence map: papers that take different positions | "Does self-attention outperform recurrent networks for translation?" |
| `unanswerable` | ~10 | Refusing when the papers do not say | "What GPU memory does the Transformer need at inference?" |

For `contradiction`, write a stance for **every paper in the evaluation set that you
think is relevant**, including `not_addressing` ones. Use the same definitions as the system:

- `supporting` — the paper's **own** results or conclusions answer the question **yes**
- `contradicting` — the paper's own results or conclusions answer it **no**
- `not_addressing` — the paper does not answer it, or the answer is unclear

Be conservative, like the system is told to be: different datasets or settings are not a
contradiction, and a paper describing someone else's result is not its own finding.

## Make it a fair test

- **Mix easy and hard.** Include questions whose answer sits in a table, a footnote, or a
  results section, not only in the abstract.
- **Vary the wording.** Do not copy the paper's sentence into the question; ask it the way a
  reader would.
- **Unanswerable questions should sound plausible.** "What batch size did BERT use for
  SQuAD fine-tuning?" is better than "What is the capital of France?". Check the paper
  really does not answer it.
- **Spread across papers.** Each paper should appear in at least 2 questions.
- **Include traps you expect the system to fail.** A fair evaluation shows weaknesses too.

## Check and freeze

```powershell
.\.venv\Scripts\python eval\validate_questions.py
```

It checks columns, types, paper IDs, that each evidence phrase is found in its paper, and
the stance format, and prints the type mix. When it reports no errors:

```powershell
.\.venv\Scripts\python eval\validate_questions.py --freeze
```

This writes `eval/questions.lock` with a fingerprint of the sheet and the time. The
evaluation harness refuses to run if the sheet no longer matches the lock, and every
result records the fingerprint, so anyone can see the labels were fixed before the run.
