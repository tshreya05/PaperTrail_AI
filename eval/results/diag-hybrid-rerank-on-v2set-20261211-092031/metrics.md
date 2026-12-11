# Metrics — diag-hybrid-rerank-on-v2set-20261211-092031

Model `qwen2.5:7b` · 37 questions · labels sha256 `97c3d32d9cda`

| Metric | Value |
|---|---|
| Unanswerable questions refused | 7/7 (100%) |
| Answerable questions wrongly refused | 11/30 (37%) |
| Evidence phrases retrieved (recall@k) | 17/42 (40%) |
| Answers citing the evidence (proxy) | 2/19 (10%) |
| Citations containing evidence (proxy) | 2/24 (8%) |
| Answers fully supported (verifier's own labels) | 13/19 (68%) |
| Answers refused with verification on | 4/19 (21%) |
| Stance pairs exact | - |
| Stance wrong direction | - |
| False disagreement | - |

**Hand labels (blind)**

| Metric | Value |
|---|---|
| unsupported rate verification off | 4/26 (15%) |
| unsupported rate verification on | 2/20 (10%) |
| supported claims wrongly removed | 4/22 (18%) |
| verifier precision flagging unsupported | 2/6 (33%) |
| verifier recall flagging unsupported | 2/4 (50%) |
| answers correct | 9/30 (30%) |
| answers partially correct | 3/30 (10%) |
| answers wrong | 18/30 (60%) |
| answers given correct | 9/19 (47%) |
| answers given partially correct | 3/19 (16%) |
| answers given wrong | 7/19 (37%) |
| all evidence retrieved correct | 5/9 (56%) |
| all evidence retrieved refused | 2/9 (22%) |
| not all evidence retrieved correct | 4/21 (19%) |
| not all evidence retrieved refused | 9/21 (43%) |

Total run time: 128.5 min
