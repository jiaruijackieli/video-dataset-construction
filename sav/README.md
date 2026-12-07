# sav

Few-shot camera-motion classifiers built from **Sparse Attention Vectors**,
following Mitra et al., *Sparse Attention Vectors: Generative Multimodal
Model Features Are Discriminative Vision-Language Classifiers*
([arXiv:2412.00142](https://arxiv.org/abs/2412.00142), 2024). arXiv v3
retitled it *Enhancing Few-Shot Vision-Language Classification with Large
Multimodal Model Features*.

`vqascore/` asks the model a yes/no question and uses P("Yes") as the
score. That's zero-shot: it can't learn anything from the clips we've already
verified by hand. SAV uses those verified clips. It reads the model's
attention heads directly and picks the few heads that separate yes from no
for a given label.

## The method

The paper's idea is that a generative LMM already contains good
discriminative features. They're just spread across a small number of
attention heads, not in the text it generates. For each label:

1. **Extract.** Run the frozen model on each labeled clip with the label's
   question, and keep the output of every attention head at the last token,
   h<sub>l,m</sub>(x). For Qwen2.5-VL-7B that's 28 layers × 28 heads × 128 dims.
2. **Class means.** For each head, average the vectors of the "yes" clips and
   of the "no" clips: μ<sub>yes</sub><sup>l,m</sup>, μ<sub>no</sub><sup>l,m</sup>.
3. **Select heads.** Score each head by how many labeled clips it gets right
   on its own (nearest class mean, cosine similarity), and keep the top
   *k* (the paper uses *k* = 20). These are the sparse attention vectors.
4. **Classify.** For a new clip, each selected head votes for the closer
   class mean, and the majority wins.

Nothing gets trained or fine-tuned. A "model" is just the chosen head indices
plus two mean vectors per head, around 10 KB per label.

### Why it fits this dataset

- The labels are rare and need hand verification (9 dolly-zoom-in clips, 12
  dolly-zoom-out, 15/21 arc shots). SAV is built for exactly that. The
  paper's main results use about 20 examples per label.
- VQAScore's top-ranked clips still need review, because P("Yes") is poorly
  calibrated for rare motions. Each round of yes/no review in `scraping_vis/`
  gives SAV more examples to re-fit on.
- The prompts are the same `labels.json` definitions VQAScore uses, so the
  two methods can be compared on identical clips and questions.

### Implementation details

- **Where activations come from:** a forward pre-hook on each decoder
  layer's `self_attn.o_proj` captures that layer's concatenated head outputs
  at the last token and splits them into heads (`extract_heads.py`). The
  vision tower (`visual.blocks.*.attn.proj`) is deliberately not matched.
- **Last token:** with `add_generation_prompt=True`, that's the first token of
  the assistant turn, where the model is about to answer Yes or No.
- **Prompt:** `<definition> Please only answer Yes or No.`, matching
  `vqascore/score.py`.
- **Tie-breaking (my addition):** with two classes and few examples, many
  heads tie at 100% few-shot accuracy, and the paper doesn't say how to order
  them. By default (`--tie_break margin`), tied heads are ranked by their mean
  cosine margin between the true and the wrong class. The margin is scaled so
  it can never outrank a head with higher accuracy. `--tie_break none` keeps
  plain index order.
- **Ranking score:** `score` is the fraction of selected heads voting yes, so
  `scraping_vis/` can sort by it the same way as VQAScore. For AP, ties
  between equal vote counts are broken by the mean margin (`sav_margin`).
- **Default model:** `Qwen/Qwen2.5-VL-7B-Instruct`. `--model` takes any
  Qwen2.5-VL checkpoint, including a camera-motion fine-tune if you have one
  locally. The hook pattern also matches Qwen2-LM-based models like
  LLaVA-OneVision, but only the Qwen2.5-VL input builder is written.

## Usage

Labeled input is the vqascore input list plus an answer. Clips scored by
`vqascore/score.py` can keep their `score`, and `eval` will report VQAScore
next to SAV:

```json
[{"video": "clips/adobe_stock_14389228.mp4", "label": "cam_motion.has_motion_blur", "answer": "yes", "score": 0.988}]
```

```bash
pip install -r requirements.txt

# 1. activations for the labeled clips (GPU, all heads)
python extract_heads.py -i labeled.json -r ../vqascore/labels.json -o acts/labeled.pt

# 2. how well does it work? cross-validated, sweeping k, next to VQAScore
python run_sav.py eval -a acts/labeled.pt --folds 5 --k 1 5 10 20 50 -o sav_report.json

# 3. fit on all labeled clips
python run_sav.py fit -a acts/labeled.pt -o sav_model.pt --k 20

# 4. score the unlabeled pool. --sav_model keeps only the selected heads,
#    so 10k clips is a few MB of activations, not ~2 GB
python extract_heads.py -i input.json -r ../vqascore/labels.json -o acts/pool.pt --sav_model sav_model.pt
python run_sav.py predict -m sav_model.pt -a acts/pool.pt -o pool_sav_scored.json --wrap_results
```

`run_sav.py` accepts several activation files (`-a acts/chunk_*.pt`). That
lets you shard extraction across GPUs with `vqascore/file_management.py split`
and run one `extract_heads.py` per GPU with `CUDA_VISIBLE_DEVICES`.

`--wrap_results` writes `{"results": [...]}`, which is the shape
`scraping_vis/serve.py` looks for, so SAV rankings show up in the review
dashboard.

## Tests

```bash
python -m unittest discover -s tests -v
```

These run on CPU and download nothing. They cover:

- SAV picks the heads that carry a planted class signal and classifies
  held-out examples
- pure noise stays near chance
- tie-breaking never outranks a more accurate head
- predicting from head-restricted activations matches full activations
- save/load round trip
- `fit` → `predict` → `eval` through the CLI
- on a tiny random Qwen2.5-VL built from a config: the recorder hooks only
  the language-model layers, and `o_proj(recorded heads)` reproduces the
  attention output at the last token

**Not yet tested:** a real run of `extract_heads.py` on
Qwen2.5-VL-7B with video. That needs a CUDA machine, and the
`qwen_vl_utils` video path (frame sampling, `fps` kwargs) has only been
written against its documented API. There are no SAV results on this
dataset yet. Fill this in after the first `eval` run.

## Reference

```bibtex
@article{mitra2024sparse,
  title   = {Sparse Attention Vectors: Generative Multimodal Model Features Are Discriminative Vision-Language Classifiers},
  author  = {Mitra, Chancharik and Huang, Brandon and Chai, Tianning and Lin, Zhiqiu and Arbelle, Assaf and Feris, Rogerio and Karlinsky, Leonid and Darrell, Trevor and Ramanan, Deva and Herzig, Roei},
  journal = {arXiv preprint arXiv:2412.00142},
  year    = {2024}
}
```
