# vqascore

Scores clips against camera-motion questions with VQAScore, using
[t2v_metrics](https://github.com/chancharikmitra/t2v_metrics) and the
`qwen2.5-vl-7b-cambench` model. Each clip/label pair gets a yes-probability
for that label's question, e.g. "Is there any camera movement?" for
`cam_motion.steadiness_and_movement.moving_camera`.

- `labels.json` has the 74 label definitions (key, display name, question).
  The full version also has positive/negative example lists, but scoring
  only needs the question.
- `video_dir_to_input.py` builds `input.json` from a local folder of videos.
- `hf_db_to_input.py` builds it from a Hugging Face dataset, or relabels an
  existing one with `--change_label`.
- `score.py` scores one input file on one GPU.
- `run_parallel_eval.sh` splits the input across GPUs, downloads the videos
  once, runs `score.py` per shard and merges everything back.
- `file_management.py` does the split, merge and download steps for the shell script.
- `results/` has the top 50 clips per label from a ~10k clip run.

## Setup

```bash
conda create -n t2v python=3.10 -y
conda activate t2v
conda install -c conda-forge ffmpeg
pip install git+https://github.com/chancharikmitra/t2v_metrics.git
pip install "huggingface_hub[cli]" datasets
```

You need a CUDA GPU. I ran it on an 8-GPU node.

## Usage

```bash
# input.json is a list of {"video": <path or url>, "label": <label key>}
python video_dir_to_input.py clips/ -l cam_motion.dolly_zoom_movement.has_dolly_in_zoom_out
python hf_db_to_input.py -database user/dataset -data-dir random -label cam_motion.has_motion_blur

# one GPU
python score.py -i input.json -r labels.json

# all GPUs (or a count, or a list like "0,1,2,3")
bash run_parallel_eval.sh input.json labels.json 8
```

Output goes to `input_scored.json`, the same list with `question` and
`score` added.

If `$SCRATCH` is set, the shell script puts the Hugging Face and Triton caches
there. Otherwise it uses `./scratch`. Shared home directories on clusters
fill up fast otherwise.

`score.py` patches `av.AVError` back in at the top. Newer PyAV removed it and
t2v_metrics still references it.
