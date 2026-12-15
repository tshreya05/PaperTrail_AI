# Metrics — m3-on-v3set-20261215-134124

Model `qwen2.5:7b` · 35 questions · labels sha256 `e77018406528`

| Metric | Value |
|---|---|
| Unanswerable questions refused | 7/7 (100%) |
| Answerable questions wrongly refused | 6/28 (21%) |
| Evidence phrases retrieved (recall@k) | 20/37 (54%) |
| Answers citing the evidence (proxy) | 13/22 (59%) |
| Citations containing evidence (proxy) | 13/28 (46%) |
| Answers fully supported (verifier's own labels) | 19/22 (86%) |
| Answers refused with verification on | 1/22 (4%) |
| Stance pairs exact | - |
| Stance wrong direction | - |
| False disagreement | - |

**Hand labels (blind)**

| Metric | Value |
|---|---|
| unsupported rate verification off | 2/30 (7%) |
| unsupported rate verification on | 1/26 (4%) |
| supported claims wrongly removed | 3/28 (11%) |
| verifier precision flagging unsupported | 1/4 (25%) |
| verifier recall flagging unsupported | 1/2 (50%) |
| answers correct | 17/28 (61%) |
| answers partially correct | 2/28 (7%) |
| answers wrong | 9/28 (32%) |
| answers given correct | 17/22 (77%) |
| answers given partially correct | 2/22 (9%) |
| answers given wrong | 3/22 (14%) |
| all evidence retrieved correct | 13/13 (100%) |
| all evidence retrieved refused | 0/13 (0%) |
| not all evidence retrieved correct | 4/15 (27%) |
| not all evidence retrieved refused | 6/15 (40%) |

Total run time: 128.8 min
