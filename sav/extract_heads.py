#!/usr/bin/env python3
"""
Extract last-token attention-head activations from Qwen2.5-VL for each
(video, label) pair, asking the label's camera-motion question.

The activation of head m in layer l is that head's slice of the attention
output right before the output projection (o_proj), at the last prompt token.
That token is the start of the assistant turn, i.e. the position where the
model is about to answer "Yes" or "No".

Input JSON is the same list vqascore/ uses, optionally with an "answer":
  [{"video": "<path or url>", "label": "<label key>", "answer": "yes"}, ...]
Entries that came out of vqascore/score.py keep their "score" field, which
run_sav.py uses to compare SAV against VQAScore.

Output is one .pt file:
  {"meta": {...}, "entries": [...], "heads": LongTensor (P, 2), "acts": HalfTensor (N, P, D)}

Usage:
  python extract_heads.py -i labeled.json -r ../vqascore/labels.json -o acts/labeled.pt
  # only keep the heads a fitted model needs (much smaller files for big runs):
  python extract_heads.py -i input.json -r ../vqascore/labels.json -o acts/all.pt --sav_model sav_model.pt
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import urllib.request
from contextlib import contextmanager
from pathlib import Path
from typing import Dict, List, Optional

import torch

DEFAULT_MODEL = "Qwen/Qwen2.5-VL-7B-Instruct"
PROMPT_SUFFIX = " Please only answer Yes or No."

# Decoder self-attention output projections. Matches Qwen2/2.5-VL, LLaVA-OneVision
# (Qwen2 LM) and Llama-style LMs; the Qwen vision tower uses "attn.proj" and is skipped.
O_PROJ_PATTERN = re.compile(r"(?:^|\.)layers\.(\d+)\.self_attn\.o_proj$")


def _num_heads(config) -> int:
    for cfg in (getattr(config, "text_config", None), config):
        if cfg is not None and getattr(cfg, "num_attention_heads", None):
            return cfg.num_attention_heads
    raise ValueError("Could not find num_attention_heads in the model config")


class HeadRecorder:
    """
    Forward pre-hooks on every decoder layer's o_proj. After a forward pass,
    `last_token()` returns (num_layers, num_heads, head_dim) for batch item 0.
    """

    def __init__(self, model, keep: Optional[torch.Tensor] = None):
        self.num_heads = _num_heads(model.config)
        self.o_projs: Dict[int, torch.nn.Module] = {}
        for name, module in model.named_modules():
            m = O_PROJ_PATTERN.search(name)
            if m:
                self.o_projs[int(m.group(1))] = module
        if not self.o_projs:
            raise ValueError("No '*.layers.N.self_attn.o_proj' modules found in this model")
        self.num_layers = len(self.o_projs)
        in_features = next(iter(self.o_projs.values())).in_features
        self.head_dim = in_features // self.num_heads

        if keep is None:
            keep = torch.tensor([(l, m) for l in range(self.num_layers) for m in range(self.num_heads)])
        self.heads = keep.long()
        self._captured: Dict[int, torch.Tensor] = {}
        self._handles = []

    def _hook(self, layer: int):
        def fn(_module, args):
            x = args[0]                                  # (B, T, num_heads * head_dim)
            self._captured[layer] = x[0, -1].detach().float().cpu()
        return fn

    @contextmanager
    def attached(self):
        layers_needed = sorted(set(self.heads[:, 0].tolist()))
        self._handles = [self.o_projs[l].register_forward_pre_hook(self._hook(l)) for l in layers_needed]
        try:
            yield self
        finally:
            for h in self._handles:
                h.remove()
            self._handles = []

    def last_token(self) -> torch.Tensor:
        """(P, head_dim) activations for self.heads from the last forward pass."""
        out = torch.empty(len(self.heads), self.head_dim)
        for i, (l, m) in enumerate(self.heads.tolist()):
            out[i] = self._captured[l].view(self.num_heads, self.head_dim)[m]
        self._captured.clear()
        return out


def build_question(label_key: str, label_defs: Dict) -> str:
    return label_defs[label_key]["definition"] + PROMPT_SUFFIX


def local_video(path_or_url: str, cache_dir: Path) -> str:
    if not path_or_url.startswith(("http://", "https://")):
        return path_or_url
    cache_dir.mkdir(parents=True, exist_ok=True)
    name = os.path.basename(path_or_url.split("?")[0]) or "video.mp4"
    digest = hashlib.sha1(path_or_url.encode()).hexdigest()[:10]
    dest = cache_dir / f"{digest}_{name}"
    if not dest.exists():
        tmp = dest.with_suffix(dest.suffix + ".part")
        urllib.request.urlretrieve(path_or_url, tmp)
        tmp.rename(dest)
    return str(dest)


class QwenVideoQA:
    """Builds Qwen2.5-VL chat inputs for (video, question) and runs one forward pass."""

    def __init__(self, model_name: str, fps: float, max_pixels: int, device: str, attn: str):
        from transformers import AutoProcessor, Qwen2_5_VLForConditionalGeneration

        self.model = Qwen2_5_VLForConditionalGeneration.from_pretrained(
            model_name, torch_dtype=torch.bfloat16, device_map=device, attn_implementation=attn
        ).eval()
        self.processor = AutoProcessor.from_pretrained(model_name)
        self.fps = fps
        self.max_pixels = max_pixels

    @torch.inference_mode()
    def forward(self, video_path: str, question: str) -> None:
        from qwen_vl_utils import process_vision_info

        messages = [{
            "role": "user",
            "content": [
                {"type": "video", "video": video_path, "fps": self.fps, "max_pixels": self.max_pixels},
                {"type": "text", "text": question},
            ],
        }]
        text = self.processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        images, videos, video_kwargs = process_vision_info(messages, return_video_kwargs=True)
        inputs = self.processor(
            text=[text], images=images, videos=videos, padding=True, return_tensors="pt", **video_kwargs
        ).to(self.model.device)
        # only the last position's logits are needed (and we don't even use those)
        self.model(**inputs, logits_to_keep=1)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("-i", "--input_file", required=True, help="JSON list of {video, label[, answer, score]}")
    p.add_argument("-r", "--ref_file", required=True, help="labels.json (label key -> definition)")
    p.add_argument("-o", "--output", required=True, help="Output .pt file")
    p.add_argument("--model", default=DEFAULT_MODEL, help=f"HF model id or path (default {DEFAULT_MODEL})")
    p.add_argument("--fps", type=float, default=2.0, help="Frames per second sampled from each clip")
    p.add_argument("--max_pixels", type=int, default=360 * 420, help="Max pixels per frame")
    p.add_argument("--device", default="cuda", help="device_map for from_pretrained")
    p.add_argument("--attn", default="sdpa", help="attn_implementation (sdpa, flash_attention_2, eager)")
    p.add_argument("--sav_model", help="Only keep the heads used by this fitted SAV model")
    p.add_argument("--cache_dir", default="scratch/videos", help="Where remote videos are downloaded")
    args = p.parse_args()

    with open(args.input_file) as f:
        entries = json.load(f)
    with open(args.ref_file) as f:
        label_defs = json.load(f)

    keep = None
    if args.sav_model:
        from sav import load_models, union_heads
        _, models = load_models(args.sav_model)
        keep = union_heads(models)
        print(f"[Info] Keeping {len(keep)} heads used by {len(models)} SAV model(s)")

    qa = QwenVideoQA(args.model, args.fps, args.max_pixels, args.device, args.attn)
    recorder = HeadRecorder(qa.model, keep=keep)
    print(f"[Info] {recorder.num_layers} layers x {recorder.num_heads} heads x {recorder.head_dim} dims, "
          f"recording {len(recorder.heads)} heads")

    from tqdm import tqdm

    kept_entries: List[Dict] = []
    acts: List[torch.Tensor] = []
    with recorder.attached():
        for entry in tqdm(entries):
            if entry["label"] not in label_defs:
                print(f"[Warning] Label '{entry['label']}' not in {args.ref_file}. Skipping.")
                continue
            question = build_question(entry["label"], label_defs)
            try:
                qa.forward(local_video(entry["video"], Path(args.cache_dir)), question)
            except Exception as e:  # bad/undecodable clips shouldn't kill a 10k-clip run
                print(f"[Error] {entry['video']}: {e}")
                continue
            acts.append(recorder.last_token().half())
            kept_entries.append({**entry, "question": question})

    if not acts:
        raise SystemExit("No activations extracted")

    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    torch.save({
        "meta": {
            "model": args.model,
            "fps": args.fps,
            "max_pixels": args.max_pixels,
            "num_layers": recorder.num_layers,
            "num_heads": recorder.num_heads,
            "head_dim": recorder.head_dim,
            "prompt_suffix": PROMPT_SUFFIX,
        },
        "entries": kept_entries,
        "heads": recorder.heads,
        "acts": torch.stack(acts),
    }, args.output)
    print(f"[Done] {len(acts)} activations -> {args.output}")


if __name__ == "__main__":
    main()
