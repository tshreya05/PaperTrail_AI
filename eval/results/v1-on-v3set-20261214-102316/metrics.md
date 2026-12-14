# Metrics — v1-on-v3set-20261214-102316

Model `qwen2.5:7b` · 35 questions · labels sha256 `e77018406528`

| Metric | Value |
|---|---|
| Unanswerable questions refused | 6/7 (86%) |
| Answerable questions wrongly refused | 9/28 (32%) |
| Evidence phrases retrieved (recall@k) | 13/37 (35%) |
| Answers citing the evidence (proxy) | 9/19 (47%) |
| Citations containing evidence (proxy) | 9/23 (39%) |
| Answers fully supported (verifier's own labels) | 14/20 (70%) |
| Answers refused with verification on | 3/20 (15%) |
| Stance pairs exact | - |
| Stance wrong direction | - |
| False disagreement | - |

**Hand labels (blind)**

| Metric | Value |
|---|---|
| unsupported rate verification off | 9/26 (35%) |
| unsupported rate verification on | 4/20 (20%) |
| supported claims wrongly removed | 1/17 (6%) |
| verifier precision flagging unsupported | 5/6 (83%) |
| verifier recall flagging unsupported | 5/9 (56%) |
| answers correct | 15/28 (54%) |
| answers partially correct | 1/28 (4%) |
| answers wrong | 12/28 (43%) |
| answers given correct | 15/19 (79%) |
| answers given partially correct | 1/19 (5%) |
| answers given wrong | 3/19 (16%) |
| all evidence retrieved correct | 8/9 (89%) |
| all evidence retrieved refused | 1/9 (11%) |
| not all evidence retrieved correct | 7/19 (37%) |
| not all evidence retrieved refused | 8/19 (42%) |

Total run time: 127.5 min
