# Metrics — v2-on-v2set-20261210-135914

Model `qwen2.5:7b` · 37 questions · labels sha256 `97c3d32d9cda`

| Metric | Value |
|---|---|
| Unanswerable questions refused | 5/7 (71%) |
| Answerable questions wrongly refused | 5/30 (17%) |
| Evidence phrases retrieved (recall@k) | 23/42 (55%) |
| Answers citing the evidence (proxy) | 9/25 (36%) |
| Citations containing evidence (proxy) | 10/33 (30%) |
| Answers fully supported (verifier's own labels) | 19/27 (70%) |
| Answers refused with verification on | 6/27 (22%) |
| Stance pairs exact | - |
| Stance wrong direction | - |
| False disagreement | - |

**Hand labels (blind)**

| Metric | Value |
|---|---|
| unsupported rate verification off | 10/34 (29%) |
| unsupported rate verification on | 5/26 (19%) |
| supported claims wrongly removed | 3/24 (12%) |
| verifier precision flagging unsupported | 5/8 (62%) |
| verifier recall flagging unsupported | 5/10 (50%) |
| answers correct | 10/30 (33%) |
| answers partially correct | 5/30 (17%) |
| answers wrong | 15/30 (50%) |
| answers given correct | 10/25 (40%) |
| answers given partially correct | 5/25 (20%) |
| answers given wrong | 10/25 (40%) |
| all evidence retrieved correct | 7/11 (64%) |
| all evidence retrieved refused | 1/11 (9%) |
| not all evidence retrieved correct | 3/19 (16%) |
| not all evidence retrieved refused | 4/19 (21%) |

Total run time: 161.4 min
