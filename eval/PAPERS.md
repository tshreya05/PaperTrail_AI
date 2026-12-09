# Evaluation papers (proposed)

One topic cluster — **attention and its alternatives in sequence models** — so the papers
actually disagree with each other, which the evidence map needs. All are public arXiv
papers, text-based PDFs. The 4 already downloaded are marked ✅.

| # | arXiv | Paper | Why it is here (likely disagreements) |
|---|---|---|---|
| 1 | 1706.03762 ✅ | Attention Is All You Need (Vaswani et al., 2017) | The anchor: self-attention only, sinusoidal positions, 8 heads |
| 2 | 1804.09849 ✅ | The Best of Both Worlds: RNMT+ (Chen et al., 2018) | An RNN that beats the Transformer on WMT'14 |
| 3 | 1901.10430 ✅ | Pay Less Attention with Lightweight and Dynamic Convolutions (Wu et al., 2019) | Self-attention not necessary for strong MT |
| 4 | 1905.10650 ✅ | Are Sixteen Heads Really Better than One? (Michel et al., 2019) | Most heads can be pruned |
| 5 | 1409.0473 | Neural Machine Translation by Jointly Learning to Align and Translate (Bahdanau et al., 2014) | Original attention for RNNs |
| 6 | 1508.04025 | Effective Approaches to Attention-based NMT (Luong et al., 2015) | Global vs local attention |
| 7 | 1705.03122 | Convolutional Sequence to Sequence Learning (Gehring et al., 2017) | Convolutions vs RNNs for MT |
| 8 | 1905.09418 | Analyzing Multi-Head Self-Attention: Specialized Heads Do the Heavy Lifting (Voita et al., 2019) | Heads pruning, with #4 |
| 9 | 1810.04805 | BERT (Devlin et al., 2018) | Encoder-only pretraining |
| 10 | 1906.04341 | What Does BERT Look At? (Clark et al., 2019) | What heads attend to |
| 11 | 1902.10186 | Attention is not Explanation (Jain & Wallace, 2019) | **Pairs with #12: direct disagreement** |
| 12 | 1908.04626 | Attention is not not Explanation (Wiegreffe & Pinter, 2019) | Rebuttal of #11 |
| 13 | 1901.02860 | Transformer-XL (Dai et al., 2019) | Long context, relative positions |
| 14 | 2108.12409 | Train Short, Test Long: ALiBi (Press et al., 2021) | **Sinusoidal positions fail to extrapolate** (vs #1's suggestion they might) |
| 15 | 2104.09864 | RoFormer: Rotary Position Embedding (Su et al., 2021) | Another position method |
| 16 | 2002.04745 | On Layer Normalization in the Transformer Architecture (Xiong et al., 2020) | Pre-LN vs post-LN (#1 uses post-LN) |
| 17 | 1904.10509 | Generating Long Sequences with Sparse Transformers (Child et al., 2019) | Sparse attention |
| 18 | 2004.05150 | Longformer (Beltagy et al., 2020) | Local + global attention |
| 19 | 2001.04451 | Reformer (Kitaev et al., 2020) | LSH attention |
| 20 | 2006.04768 | Linformer (Wang et al., 2020) | Linear attention claims |
| 21 | 2009.14794 | Rethinking Attention with Performers (Choromanski et al., 2020) | Linear attention claims |
| 22 | 2011.04006 | Long Range Arena (Tay et al., 2020) | **Benchmark that tests #17–#21's claims** |
| 23 | 2105.08050 | Pay Attention to MLPs: gMLP (Liu et al., 2021) | Attention not necessary (mostly) |
| 24 | 2111.00396 | Efficiently Modeling Long Sequences with Structured State Spaces: S4 (Gu et al., 2021) | Beats Transformers on Long Range Arena |
| 25 | 2312.00752 | Mamba (Gu & Dao, 2023) | Attention-free model matching Transformers |

Left out on purpose: very long papers (GPT-3, T5, the Efficient Transformers survey) —
they dominate retrieval and slow ingestion on CPU.

**Cost on this laptop (estimate):** ingestion ~30 s per paper (~15 min total). A full
evaluation run of ~75 questions plus ~10 evidence maps is roughly 6–8 hours, so it runs
overnight.
