# v1 vs v2 on `eval\questions_v3.csv`

Runs: `v1-on-v3set-20261214-102316` (v1) and `m3-on-v3set-20261215-134124` (v2). Labels sha256 `e77018406528…`.

| | v1 | v2 |
|---|---|---|
| **Correct (primary)** | **15/28** | **17/28** |
| Partial | 1 | 2 |
| Wrong, answer given | 3 | 3 |
| False refusals | 9 | 6 |
| Unanswerable answered | 1/7 | 0/7 |
| Median seconds per question | 212 | 222 |

**Pre-registered criterion**

- (a) v2 more correct answers: yes
- (b) v2 wrong answers given ≤ v1 + 2: yes
- (c) v2 answers no more unanswerable questions: yes
- **Met: yes**

**Per question:** better 6 · same 19 · worse 3

With about 30 answerable questions, a difference of 1-2 correct answers is within noise; read the per-question table, not only the totals.

| Question | Type | v1 | v2 | Change |
|---|---|---|---|---|
| T01 | single | no | yes | better |
| T02 | single | yes | yes | same |
| T03 | single | no (refused) | yes | better |
| T04 | single | no | no | same |
| T05 | single | no (refused) | yes | better |
| T06 | single | yes | yes | same |
| T07 | single | yes | yes | same |
| T08 | single | no (refused) | no (refused) | same |
| T09 | single | no (refused) | no (refused) | same |
| T10 | single | yes | no (refused) | worse |
| T11 | single | yes | yes | same |
| T12 | single | yes | yes | same |
| T13 | single | yes | yes | same |
| T14 | single | yes | yes | same |
| T16 | single | yes | yes | same |
| T17 | single | yes | no | worse |
| T18 | single | yes | yes | same |
| T19 | single | no | no | same |
| T20 | single | yes | yes | same |
| T21 | multi | no (refused) | yes | better |
| T22 | multi | yes | partial | worse |
| T23 | multi | no (refused) | no (refused) | same |
| T25 | multi | yes | yes | same |
| T26 | multi | no (refused) | no (refused) | same |
| T27 | multi | no (refused) | no (refused) | same |
| T28 | multi | partial | yes | better |
| T29 | multi | yes | yes | same |
| T30 | multi | no (refused) | partial | better |
