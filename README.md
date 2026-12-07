# Video Scraping and Dataset Construction

Tools I wrote for building a camera-motion video dataset: finding clips of
specific shot types (dolly zooms, arc shots, dolly-ins, motion blur, frame
freezes...), scoring them automatically, and getting humans to verify the
good ones.

The hard part of this kind of dataset is that the shots you want are rare.
A random stock clip almost never has a dolly zoom in it, so the pipeline is
built around casting a wide net cheaply and then narrowing down:

```
sourcing/      YouTube channels/playlists -> scene-split clips
scraping/      Adobe Stock search -> preview clips + metadata, CLIP filtering
vqascore/      score every clip against a camera-motion question on GPUs
sav/           few-shot Sparse Attention Vector classifiers from verified clips
scraping_vis/  local dashboard: browse clips, rank by score, label yes/no
labeling/      push the shortlisted clips into Label Pizza for verification
pizzadeck/     a ShotDeck-style browser for the final clip library
```

## How the pieces fit

1. **Collect.** `sourcing/` pulls whole videos from YouTube (cinematography
   channels, "amazing shots" playlists) with yt-dlp and cuts them into
   single-shot clips with PySceneDetect. `scraping/` searches Adobe Stock
   for a query like "dolly zoom" and downloads the watermarked previews,
   with a lot of duplicate tracking so repeated queries don't re-download
   the same clips. It can also skip Adobe's gen-AI clips.
2. **Filter.** `scraping/clipscore/` ranks clips by CLIP similarity to a
   text prompt. It's a cheap first pass for things you can see in a single
   frame, but a frame can't tell you anything about camera motion.
3. **Score.** For motion, `vqascore/` runs VQAScore (via
   [t2v_metrics](https://github.com/chancharikmitra/t2v_metrics)) with a
   question per label, e.g. "Does the shot feature a dolly zoom effect with
   the camera moving forward and zooming out?". Inputs are split across GPUs
   and merged back into one scored JSON.
   `sav/` is the few-shot alternative. Once a label has ~20 verified yes/no
   clips, it picks the handful of Qwen2.5-VL attention heads that separate
   them (Sparse Attention Vectors, Mitra et al. 2024) and ranks the rest of
   the pool by head votes. It can be compared against VQAScore on the same clips.
4. **Review.** `scraping_vis/` loads the scored JSON next to the clips,
   sorts them by score and lets you mark yes/no quickly. It also estimates
   the true-positive rate per score bucket, which helps when picking a cutoff.
5. **Verify.** `labeling/` uploads the shortlisted clips to a Hugging Face
   dataset and creates annotation or verification projects in
   [Label Pizza](https://github.com/linzhiqiu/label_pizza), so other
   annotators can check them.
6. **Browse.** `pizzadeck/` turns a folder of clips/GIFs into a searchable
   reference library.

## Some numbers

From one round on ~10k random Adobe Stock clips (`vqascore/results/` has
the top 50 for each label):

| label | clips scored | score > 0.5 |
|---|---|---|
| dolly zoom (in + zoom out) | 9,990 | 152 |
| motion blur | 9,566 | 1,029 |
| frame freezing | 9,564 | 1,100 |

Manually verified positives so far: 15 clockwise and 21 counter-clockwise
arc shots, 9 dolly-zoom-in and 12 dolly-zoom-out clips, and 156 dolly-ins.

## Setup

Each folder is self-contained and has its own `requirements.txt` and
README. Python 3.10 and ffmpeg cover almost everything:

```bash
conda create -n videodata python=3.10 -y
conda activate videodata
brew install ffmpeg          # or apt install ffmpeg
pip install -r scraping/requirements.txt
```

VQAScore needs a CUDA machine; see `vqascore/README.md`.

Downloaded videos, cookies and generated JSON are ignored by git. Only the
code, label definitions and a few small example outputs are checked in.

## Notes

- Scraping stock sites and YouTube is subject to their terms. The Adobe
  scraper only downloads watermarked previews, and no media is included in
  this repo.
- `labeling/` depends on Label Pizza, which was written by Zhiqiu Lin and
  Siyuan Cen. My part was the project-creation, upload and download scripts.
