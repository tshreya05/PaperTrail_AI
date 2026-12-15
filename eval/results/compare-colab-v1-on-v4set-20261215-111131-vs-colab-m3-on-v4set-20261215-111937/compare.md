# v1 vs v2 on `eval/questions_v4.csv`

Runs: `colab-v1-on-v4set-20261215-111131` (v1) and `colab-m3-on-v4set-20261215-111937` (v2). Labels sha256 `88ee8673272c…`.

| | v1 | v2 |
|---|---|---|
| **Correct (primary)** | **11/28** | **15/28** |
| Partial | 3 | 0 |
| Wrong, answer given | 4 | 4 |
| False refusals | 10 | 9 |
| Unanswerable answered | 1/7 | 1/7 |
| Median seconds per question | 6 | 6 |

**Pre-registered criterion**

- (a) v2 more correct answers: yes
- (b) v2 wrong answers given ≤ v1 + 2: yes
- (c) v2 answers no more unanswerable questions: yes
- **Met: yes**

**Per question:** better 4 · same 23 · worse 1

With about 30 answerable questions, a difference of 1-2 correct answers is within noise; read the per-question table, not only the totals.

| Question | Type | v1 | v2 | Change |
|---|---|---|---|---|
| M01 | multi | no (refused) | yes | better |
| M02 | multi | partial | no (refused) | worse |
| M03 | multi | no (refused) | no (refused) | same |
| M04 | multi | no (refused) | no (refused) | same |
| M05 | multi | no (refused) | no | same |
| M06 | multi | partial | yes | better |
| M07 | multi | no (refused) | no (refused) | same |
| M08 | multi | no (refused) | no (refused) | same |
| M10 | multi | no (refused) | no (refused) | same |
| S01 | single | yes | yes | same |
| S02 | single | partial | yes | better |
| S03 | single | yes | yes | same |
| S04 | single | yes | yes | same |
| S05 | single | no | no | same |
| S06 | single | yes | yes | same |
| S07 | single | no | no | same |
| S08 | single | no (refused) | no (refused) | same |
| S09 | single | yes | yes | same |
| S10 | single | yes | yes | same |
| S11 | single | yes | yes | same |
| S12 | single | yes | yes | same |
| S14 | single | yes | yes | same |
| S15 | single | no (refused) | yes | better |
| S16 | single | yes | yes | same |
| S17 | single | no (refused) | no (refused) | same |
| S18 | single | no | no | same |
| S19 | single | no | no (refused) | same |
| S20 | single | yes | yes | same |
