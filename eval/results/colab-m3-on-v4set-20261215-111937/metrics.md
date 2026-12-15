# Metrics — colab-m3-on-v4set-20261215-111937

Model `qwen2.5:7b` · 35 questions · labels sha256 `88ee8673272c`

| Metric | Value |
|---|---|
| Unanswerable questions refused | 6/7 (86%) |
| Answerable questions wrongly refused | 9/28 (32%) |
| Evidence phrases retrieved (recall@k) | 22/37 (60%) |
| Answers citing the evidence (proxy) | 16/19 (84%) |
| Citations containing evidence (proxy) | 16/22 (73%) |
| Answers fully supported (verifier's own labels) | 16/20 (80%) |
| Answers refused with verification on | 3/20 (15%) |
| Stance pairs exact | - |
| Stance wrong direction | - |
| False disagreement | - |

**Hand labels (blind)**

| Metric | Value |
|---|---|
| unsupported rate verification off | 3/27 (11%) |
| unsupported rate verification on | 1/23 (4%) |
| supported claims wrongly removed | 2/24 (8%) |
| verifier precision flagging unsupported | 2/4 (50%) |
| verifier recall flagging unsupported | 2/3 (67%) |
| answers correct | 15/28 (54%) |
| answers partially correct | 0/28 (0%) |
| answers wrong | 13/28 (46%) |
| answers given correct | 15/19 (79%) |
| answers given partially correct | 0/19 (0%) |
| answers given wrong | 4/19 (21%) |
| all evidence retrieved correct | 13/15 (87%) |
| all evidence retrieved refused | 1/15 (7%) |
| not all evidence retrieved correct | 2/13 (15%) |
| not all evidence retrieved refused | 8/13 (62%) |

Total run time: 3.7 min
