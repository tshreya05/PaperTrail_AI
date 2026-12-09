# Metrics — eval-20261127-090733

Model `qwen2.5:7b` · 75 questions · labels sha256 `82be474ff1ed`

| Metric | Value |
|---|---|
| Unanswerable questions refused | 10/10 (100%) |
| Answerable questions wrongly refused | 13/55 (24%) |
| Evidence phrases retrieved (recall@k) | 31/77 (40%) |
| Answers citing the evidence (proxy) | 20/42 (48%) |
| Citations containing evidence (proxy) | 21/52 (40%) |
| Answers fully supported (verifier's own labels) | 29/42 (69%) |
| Answers refused with verification on | 5/42 (12%) |
| Stance pairs exact | 20/33 (61%) |
| Stance wrong direction | 1/33 (3%) |
| False disagreement | 4/33 (12%) |

**Hand labels (blind)**

| Metric | Value |
|---|---|
| unsupported rate verification off | 9/57 (16%) |
| unsupported rate verification on | 5/42 (12%) |
| supported claims wrongly removed | 11/48 (23%) |
| verifier precision flagging unsupported | 4/15 (27%) |
| verifier recall flagging unsupported | 4/9 (44%) |
| answers correct | 30/54 (56%) |
| answers partially correct | 9/54 (17%) |
| answers wrong | 15/54 (28%) |
| answers given correct | 30/41 (73%) |
| answers given partially correct | 9/41 (22%) |
| answers given wrong | 2/41 (5%) |
| all evidence retrieved correct | 17/19 (90%) |
| all evidence retrieved refused | 0/19 (0%) |
| not all evidence retrieved correct | 13/35 (37%) |
| not all evidence retrieved refused | 13/35 (37%) |

Total run time: 256.1 min
