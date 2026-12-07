"""
Sparse Attention Vectors (SAVs) as a few-shot classifier.

Implements the method from Mitra et al., "Sparse Attention Vectors: Generative
Multimodal Model Features Are Discriminative Vision-Language Classifiers"
(arXiv:2412.00142, 2024):

  1. Run the frozen LMM on each labeled example and take the output of every
     attention head at the last token, h_{l,m}(x) (layer l, head m).
  2. For each class c and head (l,m), average those vectors over the class's
     few-shot examples: mu_c^{l,m}.
  3. Score each head by how many of the few-shot examples it classifies
     correctly on its own, using nearest class mean under cosine similarity.
     Keep the top-k heads. These are the sparse attention vectors.
  4. To classify a new example, every selected head votes for its nearest
     class mean, and the majority wins.

Everything here works on precomputed activations (see extract_heads.py), so
it runs on CPU and has no model dependency.

Activations come as a tensor of shape (N, P, D) together with a (P, 2) tensor
of (layer, head) pairs saying which head each of the P slots holds. A full
extraction has P = num_layers * num_heads; an extraction restricted to the
heads a fitted model uses has P = k.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

import torch
import torch.nn.functional as F


def _normalize(x: torch.Tensor) -> torch.Tensor:
    return F.normalize(x.float(), dim=-1)


def _positions(available: torch.Tensor, wanted: torch.Tensor) -> torch.Tensor:
    """Index of each wanted (layer, head) pair inside the available pairs."""
    lookup = {(int(l), int(m)): i for i, (l, m) in enumerate(available.tolist())}
    try:
        return torch.tensor([lookup[(int(l), int(m))] for l, m in wanted.tolist()], dtype=torch.long)
    except KeyError as e:
        raise ValueError(f"Activations do not contain head (layer, head)={e.args[0]}") from None


def head_similarities(acts: torch.Tensor, means: torch.Tensor) -> torch.Tensor:
    """
    Cosine similarity of every example's head vector to every class mean.

    acts:  (N, P, D)   activations
    means: (C, P, D)   class means for the same P heads
    returns (N, P, C)
    """
    return torch.einsum("npd,cpd->npc", _normalize(acts), _normalize(means))


@dataclass
class SAVClassifier:
    """One SAV classifier (one label / one set of classes)."""

    k: int = 20
    tie_break: str = "margin"  # "margin" or "none"; see fit()

    classes: List[str] = field(default_factory=list)
    heads: Optional[torch.Tensor] = None        # (k, 2) selected (layer, head)
    means: Optional[torch.Tensor] = None        # (C, k, D) class means for selected heads
    head_accuracy: Optional[torch.Tensor] = None  # (k,) few-shot accuracy of each selected head
    n_train: int = 0

    # ------------------------------------------------------------------ fit
    def fit(self, acts: torch.Tensor, head_index: torch.Tensor, labels: Sequence[str]) -> "SAVClassifier":
        """
        acts:       (N, P, D) last-token head activations of the few-shot examples
        head_index: (P, 2) (layer, head) of each activation slot
        labels:     N class names

        Head ranking follows the paper: r(l,m) = number of few-shot examples
        the head gets right with nearest-class-mean + cosine similarity. With
        only two classes and a few examples, many heads tie at 100%. The paper
        doesn't say how to break ties; with tie_break="margin" (my addition)
        tied heads are ordered by their mean cosine margin between the true
        class and the best wrong class. tie_break="none" keeps index order.
        """
        if acts.ndim != 3:
            raise ValueError(f"acts must be (N, P, D), got {tuple(acts.shape)}")
        if len(labels) != acts.shape[0]:
            raise ValueError("labels and acts disagree on N")

        self.classes = sorted(set(labels))
        if len(self.classes) < 2:
            raise ValueError(f"Need at least 2 classes to fit, got {self.classes}")
        y = torch.tensor([self.classes.index(c) for c in labels], dtype=torch.long)

        # Step 2: class means per head, (C, P, D)
        acts = acts.float()
        all_means = torch.stack([acts[y == c].mean(dim=0) for c in range(len(self.classes))])

        # Step 3: per-head nearest-class-mean accuracy on the few-shot set
        sims = head_similarities(acts, all_means)                    # (N, P, C)
        correct = (sims.argmax(dim=-1) == y[:, None]).float()        # (N, P)
        accuracy = correct.mean(dim=0)                               # (P,)

        if self.tie_break == "margin":
            true_sim = sims.gather(-1, y[:, None, None].expand(-1, sims.shape[1], 1)).squeeze(-1)
            wrong = sims.clone()
            wrong.scatter_(-1, y[:, None, None].expand(-1, sims.shape[1], 1), float("-inf"))
            margin = (true_sim - wrong.max(dim=-1).values).mean(dim=0)   # (P,)
            # accuracy is a multiple of 1/N, margin is in [-2, 2]; scaling the
            # margin well below 1/N makes it only reorder equal-accuracy heads
            key = accuracy + margin * (1.0 / (4.0 * len(labels) + 4.0))
        elif self.tie_break == "none":
            key = accuracy
        else:
            raise ValueError(f"unknown tie_break {self.tie_break!r}")

        k = min(self.k, acts.shape[1])
        top = torch.sort(key, descending=True, stable=True).indices[:k]

        self.heads = head_index[top].clone()
        self.means = all_means[:, top].clone()
        self.head_accuracy = accuracy[top].clone()
        self.n_train = len(labels)
        return self

    # ------------------------------------------------------------ inference
    def _selected(self, acts: torch.Tensor, head_index: torch.Tensor) -> torch.Tensor:
        return acts[:, _positions(head_index, self.heads)]

    def votes(self, acts: torch.Tensor, head_index: torch.Tensor) -> torch.Tensor:
        """(N, C) number of selected heads voting for each class."""
        sims = head_similarities(self._selected(acts, head_index), self.means)   # (N, k, C)
        picks = sims.argmax(dim=-1)                                              # (N, k)
        return F.one_hot(picks, num_classes=len(self.classes)).sum(dim=1)

    def predict(self, acts: torch.Tensor, head_index: torch.Tensor) -> List[str]:
        """Step 4: majority vote of the selected heads."""
        v = self.votes(acts, head_index)
        return [self.classes[i] for i in v.argmax(dim=-1).tolist()]

    def vote_fraction(self, acts: torch.Tensor, head_index: torch.Tensor, cls: str) -> torch.Tensor:
        """Fraction of selected heads voting for `cls`, in [0, 1]. Used as a ranking score."""
        v = self.votes(acts, head_index).float()
        return v[:, self.classes.index(cls)] / v.sum(dim=-1)

    def margin(self, acts: torch.Tensor, head_index: torch.Tensor, cls: str) -> torch.Tensor:
        """
        Mean over selected heads of sim(cls) - max sim(other classes).
        A continuous tiebreaker for ranking; not part of the paper's method.
        """
        sims = head_similarities(self._selected(acts, head_index), self.means)
        c = self.classes.index(cls)
        others = torch.cat([sims[..., :c], sims[..., c + 1:]], dim=-1).max(dim=-1).values
        return (sims[..., c] - others).mean(dim=-1)

    # ----------------------------------------------------------- save/load
    def state_dict(self) -> Dict:
        return {
            "k": self.k,
            "tie_break": self.tie_break,
            "classes": self.classes,
            "heads": self.heads,
            "means": self.means.half(),
            "head_accuracy": self.head_accuracy,
            "n_train": self.n_train,
        }

    @classmethod
    def from_state_dict(cls, d: Dict) -> "SAVClassifier":
        clf = cls(k=d["k"], tie_break=d["tie_break"])
        clf.classes = list(d["classes"])
        clf.heads = d["heads"]
        clf.means = d["means"].float()
        clf.head_accuracy = d["head_accuracy"]
        clf.n_train = d["n_train"]
        return clf


def save_models(path: str, models: Dict[str, SAVClassifier], meta: Dict) -> None:
    torch.save({"meta": meta, "models": {k: m.state_dict() for k, m in models.items()}}, path)


def load_models(path: str):
    blob = torch.load(path, map_location="cpu", weights_only=False)
    return blob["meta"], {k: SAVClassifier.from_state_dict(v) for k, v in blob["models"].items()}


def union_heads(models: Dict[str, SAVClassifier]) -> torch.Tensor:
    """All (layer, head) pairs used by any model, sorted. For restricted extraction."""
    pairs = sorted({(int(l), int(m)) for clf in models.values() for l, m in clf.heads.tolist()})
    return torch.tensor(pairs, dtype=torch.long)
