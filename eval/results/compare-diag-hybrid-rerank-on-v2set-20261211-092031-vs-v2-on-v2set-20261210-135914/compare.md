# v1 vs v2 on `eval\questions_v2.csv`

Runs: `diag-hybrid-rerank-on-v2set-20261211-092031` (v1) and `v2-on-v2set-20261210-135914` (v2). Labels sha256 `97c3d32d9cda…`.

| | v1 | v2 |
|---|---|---|
| **Correct (primary)** | **9/30** | **10/30** |
| Partial | 3 | 5 |
| Wrong, answer given | 7 | 10 |
| False refusals | 11 | 5 |
| Unanswerable answered | 0/7 | 2/7 |
| Median seconds per question | 210 | 238 |

**Pre-registered criterion**

- (a) v2 more correct answers: yes
- (b) v2 wrong answers given ≤ v1 + 2: **no**
- (c) v2 answers no more unanswerable questions: **no**
- **Met: **no****

**Per question:** better 6 · same 21 · worse 3

With about 30 answerable questions, a difference of 1-2 correct answers is within noise; read the per-question table, not only the totals.

| Question | Type | v1 | v2 | Change |
|---|---|---|---|---|
| M01 | multi | yes | no (refused) | worse |
| M02 | multi | no (refused) | no (refused) | same |
| M03 | multi | no (refused) | yes | better |
| M04 | multi | no (refused) | no (refused) | same |
| M05 | multi | no (refused) | no (refused) | same |
| M06 | multi | no (refused) | no (refused) | same |
| M07 | multi | no (refused) | no | same |
| M08 | multi | yes | yes | same |
| M09 | multi | yes | yes | same |
| M10 | multi | yes | partial | worse |
| S01 | single | no (refused) | partial | better |
| S02 | single | yes | yes | same |
| S03 | single | no (refused) | no | same |
| S04 | single | partial | yes | better |
| S05 | single | no | no | same |
| S06 | single | no (refused) | yes | better |
| S07 | single | no | no | same |
| S08 | single | yes | no | worse |
| S09 | single | no | no | same |
| S10 | single | yes | yes | same |
| S11 | single | yes | yes | same |
| S12 | single | no | no | same |
| S13 | single | no (refused) | yes | better |
| S14 | single | no | no | same |
| S15 | single | no | no | same |
| S16 | single | yes | yes | same |
| S17 | single | no (refused) | partial | better |
| S18 | single | partial | partial | same |
| S19 | single | no | no | same |
| S20 | single | partial | partial | same |
