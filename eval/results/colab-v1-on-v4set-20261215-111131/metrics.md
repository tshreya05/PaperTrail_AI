# Metrics — colab-v1-on-v4set-20261215-111131

Model `qwen2.5:7b` · 35 questions · labels sha256 `88ee8673272c`

| Metric | Value |
|---|---|
| Unanswerable questions refused | 6/7 (86%) |
| Answerable questions wrongly refused | 10/28 (36%) |
| Evidence phrases retrieved (recall@k) | 17/37 (46%) |
| Answers citing the evidence (proxy) | 10/18 (56%) |
| Citations containing evidence (proxy) | 10/22 (46%) |
| Answers fully supported (verifier's own labels) | 17/19 (90%) |
| Answers refused with verification on | 1/19 (5%) |
| Stance pairs exact | - |
| Stance wrong direction | - |
| False disagreement | - |

**Hand labels (blind)**

| Metric | Value |
|---|---|
| unsupported rate verification off | 5/26 (19%) |
| unsupported rate verification on | 4/24 (17%) |
| supported claims wrongly removed | 1/21 (5%) |
| verifier precision flagging unsupported | 1/2 (50%) |
| verifier recall flagging unsupported | 1/5 (20%) |
| answers correct | 11/28 (39%) |
| answers partially correct | 3/28 (11%) |
| answers wrong | 14/28 (50%) |
| answers given correct | 11/18 (61%) |
| answers given partially correct | 3/18 (17%) |
| answers given wrong | 4/18 (22%) |
| all evidence retrieved correct | 11/13 (85%) |
| all evidence retrieved refused | 1/13 (8%) |
| not all evidence retrieved correct | 0/15 (0%) |
| not all evidence retrieved refused | 9/15 (60%) |

Total run time: 6.3 min
