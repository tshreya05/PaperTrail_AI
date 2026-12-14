# Metrics — hybrid-on-v3set-20261214-123420

Model `qwen2.5:7b` · 35 questions · labels sha256 `e77018406528`

| Metric | Value |
|---|---|
| Unanswerable questions refused | 7/7 (100%) |
| Answerable questions wrongly refused | 8/28 (29%) |
| Evidence phrases retrieved (recall@k) | 15/37 (40%) |
| Answers citing the evidence (proxy) | 11/20 (55%) |
| Citations containing evidence (proxy) | 11/28 (39%) |
| Answers fully supported (verifier's own labels) | 16/20 (80%) |
| Answers refused with verification on | 3/20 (15%) |
| Stance pairs exact | - |
| Stance wrong direction | - |
| False disagreement | - |

**Hand labels (blind)**

| Metric | Value |
|---|---|
| unsupported rate verification off | 10/32 (31%) |
| unsupported rate verification on | 5/24 (21%) |
| supported claims wrongly removed | 3/22 (14%) |
| verifier precision flagging unsupported | 5/8 (62%) |
| verifier recall flagging unsupported | 5/10 (50%) |
| answers correct | 15/28 (54%) |
| answers partially correct | 3/28 (11%) |
| answers wrong | 10/28 (36%) |
| answers given correct | 15/20 (75%) |
| answers given partially correct | 3/20 (15%) |
| answers given wrong | 2/20 (10%) |
| all evidence retrieved correct | 9/12 (75%) |
| all evidence retrieved refused | 2/12 (17%) |
| not all evidence retrieved correct | 6/16 (38%) |
| not all evidence retrieved refused | 6/16 (38%) |

Total run time: 103.6 min
