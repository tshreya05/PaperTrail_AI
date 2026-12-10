# Metrics — v1-on-v2set-20261210-121543

Model `qwen2.5:7b` · 37 questions · labels sha256 `97c3d32d9cda`

| Metric | Value |
|---|---|
| Unanswerable questions refused | 7/7 (100%) |
| Answerable questions wrongly refused | 13/30 (43%) |
| Evidence phrases retrieved (recall@k) | 15/42 (36%) |
| Answers citing the evidence (proxy) | 4/17 (24%) |
| Citations containing evidence (proxy) | 4/19 (21%) |
| Answers fully supported (verifier's own labels) | 13/17 (76%) |
| Answers refused with verification on | 4/17 (24%) |
| Stance pairs exact | - |
| Stance wrong direction | - |
| False disagreement | - |

**Hand labels (blind)**

| Metric | Value |
|---|---|
| unsupported rate verification off | 4/19 (21%) |
| unsupported rate verification on | 2/15 (13%) |
| supported claims wrongly removed | 2/15 (13%) |
| verifier precision flagging unsupported | 2/4 (50%) |
| verifier recall flagging unsupported | 2/4 (50%) |
| answers correct | 13/30 (43%) |
| answers partially correct | 3/30 (10%) |
| answers wrong | 14/30 (47%) |
| answers given correct | 13/17 (76%) |
| answers given partially correct | 3/17 (18%) |
| answers given wrong | 1/17 (6%) |
| all evidence retrieved correct | 5/8 (62%) |
| all evidence retrieved refused | 2/8 (25%) |
| not all evidence retrieved correct | 8/22 (36%) |
| not all evidence retrieved refused | 11/22 (50%) |

Total run time: 103.4 min
