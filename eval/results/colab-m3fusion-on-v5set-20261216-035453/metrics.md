# Metrics — colab-m3fusion-on-v5set-20261216-035453

Model `qwen2.5:7b` · 33 questions · labels sha256 `d20bde29f4ce`

| Metric | Value |
|---|---|
| Unanswerable questions refused | 6/7 (86%) |
| Answerable questions wrongly refused | 7/26 (27%) |
| Evidence phrases retrieved (recall@k) | 18/38 (47%) |
| Answers citing the evidence (proxy) | 6/19 (32%) |
| Citations containing evidence (proxy) | 6/23 (26%) |
| Answers fully supported (verifier's own labels) | 11/20 (55%) |
| Answers refused with verification on | 6/20 (30%) |
| Stance pairs exact | - |
| Stance wrong direction | - |
| False disagreement | - |

**Hand labels (blind)**

| Metric | Value |
|---|---|
| unsupported rate verification off | 5/26 (19%) |
| unsupported rate verification on | 2/16 (12%) |
| supported claims wrongly removed | 7/21 (33%) |
| verifier precision flagging unsupported | 3/10 (30%) |
| verifier recall flagging unsupported | 3/5 (60%) |
| answers correct | 13/26 (50%) |
| answers partially correct | 2/26 (8%) |
| answers wrong | 11/26 (42%) |
| answers given correct | 13/19 (68%) |
| answers given partially correct | 2/19 (10%) |
| answers given wrong | 4/19 (21%) |
| all evidence retrieved correct | 9/11 (82%) |
| all evidence retrieved refused | 1/11 (9%) |
| not all evidence retrieved correct | 4/15 (27%) |
| not all evidence retrieved refused | 6/15 (40%) |

Total run time: 3.6 min
