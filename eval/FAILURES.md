# Failure cases

Each entry: what was asked, what went wrong, the cause, and what (if anything) was done.
Run settings: `qwen2.5:7b` (Ollama, CPU), `bge-small-en-v1.5`, top_k 8, chunk 400/50, unless noted.

## F1 — Correct answer, wrong citation labels (26 Nov, Day 5)

- **Paper:** Attention Is All You Need (arXiv 1706.03762)
- **Question:** "How are positions encoded since there is no recurrence?"
- **Answer:** "Positions are encoded using sinusoidal functions in the positional encodings added to the input embeddings. [1][2]" (content correct)
- **Retrieval:** correct. S1 = p6 §3.5 Positional Encoding (score 0.801), ranked first.
- **Cited:** S2 (p2 §1 Introduction) and S7 (p3 §3.1 Encoder and Decoder Stacks); neither supports the claim. "Sinusoidal" appears only in S1.
- **Category:** citation labelling error by the LLM (not retrieval).
- **Action (Day 7):** prompt v2, quote-then-cite. The model first copies an exact phrase from the source it relies on, then writes the sentence, then names that source. Code locates the quote and repairs the label if the model's source does not contain it.
- **Result** (`eval/results/citation-fix-20261126-123446`, 8 questions with evidence strings written before the run, same paper and settings):

  | | v1 | v2 |
  |---|---|---|
  | cited passage contains the evidence | 6/8 | 8/8 |
  | mean citation precision | 0.75 | 1.00 |
  | answers in first person ("we") | 2/8 | 0/8 |
  | sentences repaired by code | – | 0 |
  | quotes not found in any source | – | 3 of 11 sentences |

  This question is now cited to p6 §3.5. **Day 10:** with verification on, the original v1 answer is labelled *unsupported* ("the passages do not mention sinusoidal functions or positional encodings"), so it is flagged, and the verified-only answer refuses. Both layers now catch this failure. The gain came from the prompt itself: the code repair did not trigger once, so it is untested on real output (unit-tested only). Small sample, one paper: re-measure on the full eval set in Week 3.

## F2 — Quotes paraphrased instead of copied (26 Nov, Day 7)

- **Where:** prompt v2, 3 of 11 sentences across 8 questions (e.g. the BLEU and hardware questions).
- **What:** the "quote" field held a paraphrase, so it matched no source. The citations were still correct in all 3 cases.
- **Effect:** the repair cannot act on these sentences; they are flagged `quote_found = false` for the Week 2 verifier.
- **Action:** none for now. The matcher is deliberately strict (a changed word mid-quote does not match), because a loose match risks repairing a correct citation into a wrong one.
- **Update (after Day 12):** the matcher now also accepts one changed word mid-quote (see F6 follow-up). Re-scored from cached replies: quotes not found 3/11 -> 2/11; citation results unchanged (8/8, precision 1.00; `eval/results/citation-fix-20261126-145859`).


## F3 — Verifier reasons quote irrelevant text (26 Nov, Day 9)

- **Where:** `eval/results/verifier-check-20261126-125403`, 4 of 12 verdicts (all of batch 1, and the label-smoothing claim).
- **What:** the label was right (or near-right), but the "reason" copied an unrelated sentence from the passage, e.g. "8 heads → supported" with the reason "Due to the reduced dimension of each head, the total computational cost is similar…".
- **Effect:** labels can be trusted more than reasons. Reasons must not be shown in the UI as the justification without the cited passage beside them.
- **Also:** "Label smoothing of value 0.3" (passage: 0.1) was labelled *unsupported*, not *contradicted*. Both count as "not supported", so the binary result holds; exact-label scores should be reported separately.
- **Action:** none yet. If it persists on the eval set, try asking for the reason as an exact quote (like answer prompt v2) and checking it with the quote matcher.

## F4 — Relevance threshold cannot tell "not addressing" papers within one field (26 Nov, Day 11)

- **Where:** `eval/results/per-paper-20261126-130907`, 4 papers on attention / translation, 4 questions.
- **What:** for each (question, paper) pair I expected *not* to address the question, the paper's best chunk still scored above the 0.61 threshold (4/4), because every paper is about attention. Only the off-topic question (sourdough) fell below it for all papers.
- **Effect:** "not addressing" cannot be decided by retrieval score inside a reading set on one topic. The threshold is only a filter for clearly off-topic questions.
- **Action:** Day 12 stance labeller decides supporting / contradicting / not addressing from the passages; papers below the threshold can still be labelled "not addressing" without an LLM call.

## F5 — Per-paper top chunk often not the most specific evidence (26 Nov, Day 11)

- **Where:** same run. Top chunk in the pre-written expected section: **3/8** (strict).
- **Misses, read by eye (post hoc, not used to change the score):**
  - Heads paper → "3 Are All Attention Heads Important?" — relevant; my label listed only its subsections (label too narrow).
  - Dynamic-conv paper → "6.1 Machine Translation" for "is self-attention necessary?" — relevant results section.
  - Transformer → "2 Background" for two questions — discusses self-attention vs. recurrence; plausible.
  - Transformer → "3.2.2 Multi-Head Attention" for "are all heads necessary?" — **real miss**: the evidence (Table 3, varying head count) is in §6.2.
- **Action:** use k = 4 per paper for stance labelling (not 2) so table/results chunks are in view; re-measure with properly broad labels in the Week 3 eval set.

## F6 — Stance labelling: polarity confusion and "citing others" (26 Nov, Day 12)

- **Where:** `eval/results/stance-check-20261126-133101`, 3 questions × 4 papers, stances written before the run.
- **Score:** exact 6/12; exact or pre-registered alternative 7/12; wrong direction (supporting ↔ contradicting) 1/12; quote rule downgrades 1/12.
- **Per question:** Q1 "Does self-attention outperform RNNs for MT?" 3/4 · Q2 "Is self-attention *necessary* for strong MT?" 0/4 exact (1 defensible) · Q3 "Can many heads be removed?" 3/4.
- **Patterns:**
  1. **Polarity on negatively framed questions (Q2).** "LightConv outperforms the self-attention baseline" was labelled *supporting* "self-attention is necessary" (should be contradicting). The heads paper ("reasonable translations with 20% of heads") was also labelled supporting.
  2. **Citing other work as the paper's own finding.** RNMT+ was labelled *supporting* on Q2 from its description of the Transformer ("The Transformer model (Vaswani et al., 2017), which is based solely on self-attention…") — the prompt forbids this, and the model did it anyway.
  3. **Key result not retrieved.** RNMT+ on Q1 → not addressing; its headline result (RNMT+ beats the Transformer) was not among the 4 passages. Conservative, safe direction.
  4. **Possible label error (post hoc, score unchanged):** RNMT+ on Q3 → contradicting from its ablation ("multi-head attention contributes significantly…"). That is real evidence; my expected "not addressing" may be wrong.
- **Ideas considered:** (a) ask the model "does this paper's evidence answer yes / no / unclear?" and map to stances in code, so it never has to reason about "supporting a negative"; (b) restate each question as a positive claim before labelling; (c) mark passages that describe other papers' work (e.g. a citation right after the quoted sentence) as weak evidence; (d) add the paper's abstract to its passages so headline results are always in view.

### F6 follow-up — stance prompt v2 (26 Nov, after Day 12)

- **Changes:** (1) the model answers *yes / no / unclear* and code maps it to a stance; (2) the model tags its quote as the paper's *own finding* or *other work*, and other work — or a quote containing a citation like "(Vaswani et al., 2017)" / "[12]" — cannot decide a stance; (3) each paper's abstract is always among its passages.
- **Held-out check:** 2 new questions (8 pairs) were written **before** any prompt change, so v2 is also measured on questions it was not tuned on.
- **Quote matcher fix found on the way:** the dynamic-conv paper's correct evidence was downgraded in 3 runs because the model wrote "Dynamic convolutions outperform…" for "DynamicConv outperforms…" (one word changed mid-quote). The matcher now also accepts ≥ 80% of the quote's words in order within a span about the quote's length; scattered common words still do not match (tested). This changes F2's strict-matching decision.
- **Result** (all model replies identical between runs; only the matcher changed; results in `eval/results/stance-*-matcher2-*`):

  | | v1 | v2 |
  |---|---|---|
  | tuning, 12 pairs, exact | 6/12 | 8/12 |
  | **held-out, 8 pairs, exact** | 4/8 | **7/8** |
  | all 20 pairs, exact | 10/20 | 15/20 |
  | wrong direction (supporting ↔ contradicting) | 3 | 0 |
  | disagreement where none was expected | 1 | 2 |

- **Still wrong with v2:**
  - Dynamic-conv paper → *contradicting* on "Can many heads be removed?", from an unrelated ablation (removing softmax normalisation). A false disagreement.
  - Heads paper → *supporting* on "Is self-attention necessary?", from a heads-pruning result.
  - RNMT+ → *not addressing* on "Does multi-head attention beat single-head?", although its ablation reports exactly that (the passage was not used).
  - Some correct labels rest on weak quotes (RNMT+ on Q1/Q2 quotes its methods summary, not its headline result).
- **Caveat:** 20 pairs, one labeller, 4 papers. Treat as a direction, not a result; re-measure on the Week 3 set.

## F7 — Citation rule downgrades a benchmark paper's own measurements (26 Nov, smoke run)

- **Where:** `eval/results/smoke-20261126-161727` (unfrozen development run), question Q063 "Is Reformer faster than the standard Transformer?".
- **What:** Long Range Arena's own result — "the slowest model is the Reformer model (Kitaev et al., 2020) that is about 80% the speed of vanilla Transformer" — was downgraded to *not addressing* by `rule:other_work`, because the quote contains an author-year citation. In a benchmark or comparison paper, the systems under test are named with citations, but the measurements are the paper's own findings.
- **Effect:** the evidence map can hide exactly the disagreements that benchmark papers create (expected: LRA = contradicting).
- **Decision:** **not fixed before the official run.** The failure was seen on an evaluation question; changing the rule now would tune the system to the test set. It stays as a documented limitation; the official run measures how often it bites. A fix (e.g. only treat a citation as "other work" when the cited work is the sentence's grammatical subject *and* no measurement verb follows, or let the model's `evidence_type` decide alone) belongs to future work or a clearly labelled post-evaluation run.

---

# Official run analysis — `eval/results/eval-20261127-090733` (27 Nov)

75 questions, `qwen2.5:7b`, labels sha256 `82be474ff1ed`. Hand labels by the author (blind to verifier verdicts): 57 claims, 54 of 55 answers (Q019 left blank, excluded).

## Summary of failure categories

| Category | Count in this run | Entry |
|---|---|---|
| False refusal (evidence not retrieved) | 13 of 55 answerable | F8 |
| Multi-paper question missing one paper's passages | 75% paper coverage vs 94% for single; 8 of 19 multi answers wrong vs 7 of 35 single | F9 |
| Incomplete answer (right idea, missing numbers or parts) | 9 of 41 answers | F10 |
| Wrong answer given (hallucinated detail / wrong number) | 2 of 41 answers | F11 |
| Verifier calls a supported claim "contradicted" | 6 of 48 human-supported claims | F12 |
| Verifier misses an unsupported claim | 5 of 9 human-unsupported claims | F13 |
| Verifier returns no verdict (rule) | 2 claims, both human-supported | F12 |
| Stance over-commitment (stance given where none expected) | 9 of 13 stance errors | F14 |
| Missed genuine disagreement | 3 of 5 genuine-split questions incomplete | F15 |
| Citation rule wrongly downgrades own findings | 2 of 33 stance pairs (both rule firings) | F7 |

## F8 — False refusals come from retrieval, not the model

- **Questions:** Q002, Q003, Q010, Q016, Q017, Q028, Q032, Q033, Q047, Q049, Q051, Q052, Q060 (13 of 55 answerable).
- **Pattern:** in all 13, the evidence phrase was missing from the 8 retrieved passages (8 with none of the evidence, 5 with only part). Whenever all evidence was retrieved, the model never refused. The right *paper* was retrieved for 94% of single-paper questions, but not the right *passage* (evidence phrases retrieved overall: 31/77).
- **Example:** Q028 ("How was the final base Transformer obtained from its checkpoints?") — none of the 8 retrieved passages came from the Transformer paper at all (other papers that discuss the Transformer outranked it); refused.
- **Fixable:** yes, retrieval-side (more passages per question, per-paper retrieval for named papers, hybrid keyword + embedding search, title/author metadata). Not attempted before reporting.

## F9 — Multi-paper questions lose one paper

- One shared top-8 list lets one paper crowd out the other: average coverage of the needed papers is 75% for multi-paper questions. Answer correctness: multi 7 correct / 4 partial / 8 wrong (of 19); single 23 / 5 / 7 (of 35).
- **Fixable:** retrieve per named paper (the evidence map already does this) and merge.
- **Follow-up (post-evaluation, 9 Dec):** retrieving per named paper was tried and helped little (multi-paper evidence 12/40 → 15/40 under vector, single-paper 19/37 → 16/37; PLAN.md). The bigger cause is underneath: for the question as asked, only 19 of 40 evidence passages rank in their own paper's top 4. A combined question is a poor query for each paper's half; per-paper sub-questions are the next thing to try.
- **Follow-up 2 (9 Dec):** model-written per-paper sub-queries did not help on their own (multi 14/40, all evidence 2/20; within-paper top 4 fell from 19/40 to 14/40). A combined design is pre-registered in PLAN.md, to be judged on held-out questions.
- **Follow-up 3 (9 Dec):** the combined design (both queries, vector + BM25, 12 passages) reached multi 19/40 and 4/20 all evidence, single 21/37: the best so far, but one passage short of its pre-registered criterion. Awaiting the held-out test.

## F10 — Incomplete answers

- **Questions:** Q001, Q006, Q008, Q034, Q038, Q048, Q050, Q054, Q057 (author marked "partially correct"; notes such as "mention the numbers", "mention everything from the expected answer").
- **Pattern:** the prompt asks for 1–5 short sentences and the model often stops at the main point, dropping figures (e.g. Q008 omits the 5× throughput figure; Q048 omits layer counts).

## F11 — Wrong answers that were given

- **Q012** "What does FAVOR+ stand for?" → "FACTORized VON Neumann embeddings for RECURRENT and PERFORMant models" — an invented expansion (correct: Fast Attention Via positive Orthogonal Random features). The verifier labelled the claim *supported* (F13).
- **Q015** "Which uses more heads, BERT-base or the base Transformer?" → "The base Transformer uses 12 attention heads… BERT-base uses 12 as well" — wrong number (Transformer uses 8).
- Only 2 of 41 given answers were wrong; most errors are refusals (F8) or incompleteness (F10).

## F12 — Verifier calls supported claims "contradicted"

- **Claims:** Q030:c2, Q035:c1, Q053:c2, Q054:c2, Q055:c1, Q056:c2 (all marked supported by the author).
- **Pattern:** in Q030, Q055 and Q056 the verifier's own reason *supports* the claim ("Longformer achieved 1.00 BPC on Enwik8") while the label says contradicted. **Hypothesis (not verified):** verifying all claims of an answer in one call sometimes attaches labels to the wrong claim id, or the small model picks the wrong enum after a correct reason. Q035's reason is the garbled formula text ("21 , 1 22 , ..., 1 28").
- Also 2 claims got no verdict and were defaulted to unsupported by rule (both actually supported).
- **Effect:** with verification on, 11 of 48 supported claims are removed; precision of flagging is 4/15.

## F13 — Verifier misses unsupported claims

- **Claims:** Q007:c2, Q012:c2, Q038:c3, Q050:c1, Q054:c1 (author: not supported; verifier: supported). Includes the invented FAVOR+ expansion.
- Recall of flagging unsupported claims: 4/9.

## F14 — Stance labelling over-commits

- 9 of the 13 stance errors gave supporting/contradicting to papers expected "not addressing": Q020 (Clark → contradicting, Wiegreffe → supporting), Q021 (Transformer-XL → supporting), Q062 (Performer → supporting), Q064 (Clark → supporting), Q065 (Jain & Wallace, Michel → contradicting), Q066 (gMLP → contradicting), Q068 (Mamba → supporting).
- The conservative instructions ("if unsure, not addressing") are not followed reliably by the 7B model when a paper is topically close.

## F15 — Genuine disagreements partly missed

- Of the 5 questions with a genuine supporting-vs-contradicting split, Q064 recovered both sides correctly; Q020 recovered the contradicting side; Q022 missed S4 (labelled supporting; arguable), Q062 missed Long Range Arena (not addressing), Q063 missed Long Range Arena because of F7.

## F7 — confirmed in the official run

- The citation rule fired twice and was wrong both times: Q063 (LRA's own speed measurement, "(Kitaev et al., 2020)") and Q067 (the Transformer paper's own finding, which cites "[9]"). Still unfixed in this run by design.
- **F7 fix (merged into main 15 Dec; not measured by a new evaluation run):** with stance prompt v2, a citation alone no longer discards a quote the model labels `own_finding`. The quote is still discarded when the model says `other_work`, or when the quote credits the finding to the cited work (the citation is the subject of a reporting verb: "Kitaev et al. (2020) show that ...", or "according to ..."). When the model gives no usable label, a citation anywhere still discards, as before. Prompt v1 and the prompt texts are unchanged. Unit-tested on the two quotes above (LRA, and the Transformer's "[9]" finding); it has not been measured by a new evaluation run, only checked by replaying the official run's cached outputs (below); in particular, whether it lets through quotes that really describe other work is untested.
  Replayed on the official run (cached model outputs, no new calls): Q063 and Q067 now keep the model's stance (contradicting, supporting), both matching the expected labels; no other decision changes.

## F16 — Evaluation questions reuse the papers' wording (found 27 Nov)

- Keyword-only retrieval scores far higher on the eval set (46/77 evidence phrases) than on the development questions, where it is the worst of the three (5/8). The eval questions were AI-drafted from the paper text and often contain its exact terms ("FAVOR+", "warmup", "ListOps", paper names), which keyword search matches easily.
- **Effect:** the evaluation likely overstates how well keyword matching works and may understate the value of meaning-based search for real users who paraphrase. A limitation of the evaluation set, not of the system.
- **Action:** stated as a limitation; a person-written paraphrased question set would be needed to compare retrieval methods fairly.

## F17 — v2 configuration: more answers, mostly wrong (10 Dec, fresh question set)

- **Runs:** `v1-on-v2set-20261210-121543` vs `v2-on-v2set-20261210-135914` on `eval/questions_v2.csv` (37 new questions), author's blind labels.
- **Pattern:** v2 (hybrid + reranker + prompt v3 + multi-paper fusion) cut false refusals 13 → 5 and raised evidence retrieved 15/42 → 23/42, but correct answers fell 13 → 10 and wrong given answers rose 1 → 10; it also answered 2 of 7 unanswerable questions (U04, U05).
- **Likely cause (diagnostic, not proven):** retrieval surfaces passages that look relevant but are off-target, and the model answers confidently from them (S14, S15, S19). The refusal threshold, calibrated for vector retrieval, is passed more often.
- **Lesson:** retrieval recall alone is the wrong target for this system; a change must be judged on answer correctness and refusals. Candidate next steps (each needs its own pre-registration and fresh questions): ablate hybrid vs reranker; recalibrate the refusal threshold for the new retrieval; require the cited quote to contain the question's key term.

**F17 follow-up (11 Dec, diagnostic run v1 + hybrid + reranker, prompt v2, no fusion):** 7 wrong answers given (v1 1, v2 10), all 7 among v2's wrong answers; 0 of 7 unanswerable answered. Retrieval (hybrid + reranker) is the main cause of v2's wrong answers; prompt v3 and/or fusion add the rest and the answered unanswerable questions. Details in PLAN.md.

**F17 follow-up 2 (11 Dec, hybrid without reranker, 26 questions):** on the 19 answerable questions, 13 correct / 2 partly / 4 wrong (hybrid + reranker 9 / 3 / 7; v1 11 / 3 / 0 with 5 refused); 7/7 unanswerable refused. The reranker causes 3 of the 7 wrong answers; hybrid search causes the other 4. Details in PLAN.md.

**F17 follow-up 3 (14 Dec, pre-registered, fresh `questions_v3`):** hybrid without reranker vs vector: correct 15 vs 15, wrong given 2 vs 3, unanswerable answered 0 vs 1. Criterion (more correct answers) not met; vector stays the default. Hybrid is no worse here, unlike hybrid + reranker on `questions_v2`.
