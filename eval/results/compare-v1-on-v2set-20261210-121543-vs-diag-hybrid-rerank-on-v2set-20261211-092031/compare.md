# v1 vs v2 on `eval\questions_v2.csv`

Runs: `v1-on-v2set-20261210-121543` (v1) and `diag-hybrid-rerank-on-v2set-20261211-092031` (v2). Labels sha256 `97c3d32d9cda…`.

| | v1 | v2 |
|---|---|---|
| **Correct (primary)** | **13/30** | **9/30** |
| Partial | 3 | 3 |
| Wrong, answer given | 1 | 7 |
| False refusals | 13 | 11 |
| Unanswerable answered | 0/7 | 0/7 |
| Median seconds per question | 160 | 210 |

**Pre-registered criterion**

- (a) v2 more correct answers: **no**
- (b) v2 wrong answers given ≤ v1 + 2: **no**
- (c) v2 answers no more unanswerable questions: yes
- **Met: **no****

**Per question:** better 3 · same 20 · worse 7

With about 30 answerable questions, a difference of 1-2 correct answers is within noise; read the per-question table, not only the totals.

| Question | Type | v1 | v2 | Change |
|---|---|---|---|---|
| M01 | multi | yes | yes | same |
| M02 | multi | no (refused) | no (refused) | same |
| M03 | multi | no (refused) | no (refused) | same |
| M04 | multi | no (refused) | no (refused) | same |
| M05 | multi | no (refused) | no (refused) | same |
| M06 | multi | no (refused) | no (refused) | same |
| M07 | multi | no (refused) | no (refused) | same |
| M08 | multi | no (refused) | yes | better |
| M09 | multi | partial | yes | better |
| M10 | multi | yes | yes | same |
| S01 | single | no (refused) | no (refused) | same |
| S02 | single | yes | yes | same |
| S03 | single | yes | no (refused) | worse |
| S04 | single | partial | partial | same |
| S05 | single | no (refused) | no | same |
| S06 | single | yes | no (refused) | worse |
| S07 | single | no (refused) | no | same |
| S08 | single | yes | yes | same |
| S09 | single | yes | no | worse |
| S10 | single | yes | yes | same |
| S11 | single | no (refused) | yes | better |
| S12 | single | no (refused) | no | same |
| S13 | single | no (refused) | no (refused) | same |
| S14 | single | yes | no | worse |
| S15 | single | yes | no | worse |
| S16 | single | yes | yes | same |
| S17 | single | no | no (refused) | same |
| S18 | single | yes | partial | worse |
| S19 | single | yes | no | worse |
| S20 | single | partial | partial | same |
