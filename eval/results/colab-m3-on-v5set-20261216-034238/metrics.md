# Metrics — colab-m3-on-v5set-20261216-034238

Model `qwen2.5:7b` · 33 questions · labels sha256 `d20bde29f4ce`

| Metric | Value |
|---|---|
| Unanswerable questions refused | 7/7 (100%) |
| Answerable questions wrongly refused | 8/26 (31%) |
| Evidence phrases retrieved (recall@k) | 20/38 (53%) |
| Answers citing the evidence (proxy) | 7/18 (39%) |
| Citations containing evidence (proxy) | 7/21 (33%) |
| Answers fully supported (verifier's own labels) | 12/18 (67%) |
| Answers refused with verification on | 4/18 (22%) |
| Stance pairs exact | - |
| Stance wrong direction | - |
| False disagreement | - |

**Hand labels (blind)**

| Metric | Value |
|---|---|
| unsupported rate verification off | 7/28 (25%) |
| unsupported rate verification on | 2/22 (9%) |
| supported claims wrongly removed | 1/21 (5%) |
| verifier precision flagging unsupported | 5/6 (83%) |
| verifier recall flagging unsupported | 5/7 (71%) |
| answers correct | 11/26 (42%) |
| answers partially correct | 4/26 (15%) |
| answers wrong | 11/26 (42%) |
| answers given correct | 11/18 (61%) |
| answers given partially correct | 4/18 (22%) |
| answers given wrong | 3/18 (17%) |
| all evidence retrieved correct | 9/13 (69%) |
| all evidence retrieved refused | 1/13 (8%) |
| not all evidence retrieved correct | 2/13 (15%) |
| not all evidence retrieved refused | 7/13 (54%) |

Total run time: 6.8 min
