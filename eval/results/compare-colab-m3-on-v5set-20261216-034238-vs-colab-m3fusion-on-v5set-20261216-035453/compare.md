# v1 vs v2 on `eval/questions_v5.csv`

Runs: `colab-m3-on-v5set-20261216-034238` (v1) and `colab-m3fusion-on-v5set-20261216-035453` (v2). Labels sha256 `d20bde29f4ce…`.

| | v1 | v2 |
|---|---|---|
| **Correct (primary)** | **11/26** | **13/26** |
| Partial | 4 | 2 |
| Wrong, answer given | 3 | 4 |
| False refusals | 8 | 7 |
| Unanswerable answered | 0/7 | 1/7 |
| Median seconds per question | 6 | 6 |

**Pre-registered criterion**

- (a) v2 more correct answers: yes
- (b) v2 wrong answers given ≤ v1 + 2: yes
- (c) v2 answers no more unanswerable questions: **no**
- **Met: **no****

**Per question:** better 3 · same 22 · worse 1

With about 30 answerable questions, a difference of 1-2 correct answers is within noise; read the per-question table, not only the totals.

| Question | Type | v1 | v2 | Change |
|---|---|---|---|---|
| M01 | multi | no (refused) | no (refused) | same |
| M02 | multi | no (refused) | no (refused) | same |
| M03 | multi | no (refused) | no (refused) | same |
| M04 | multi | no (refused) | no (refused) | same |
| M05 | multi | partial | partial | same |
| M06 | multi | no (refused) | no (refused) | same |
| M07 | multi | partial | partial | same |
| M08 | multi | no (refused) | yes | better |
| M09 | multi | no | no | same |
| M10 | multi | no (refused) | no (refused) | same |
| M11 | multi | yes | yes | same |
| M12 | multi | yes | no | worse |
| S01 | single | yes | yes | same |
| S02 | single | no | no | same |
| S03 | single | yes | yes | same |
| S04 | single | yes | yes | same |
| S05 | single | yes | yes | same |
| S06 | single | yes | yes | same |
| S07 | single | yes | yes | same |
| S08 | single | yes | yes | same |
| S10 | single | no | no | same |
| S11 | single | yes | yes | same |
| S12 | single | partial | yes | better |
| S13 | single | partial | yes | better |
| S14 | single | yes | yes | same |
| S15 | single | no (refused) | no (refused) | same |
