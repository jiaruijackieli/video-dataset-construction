# labeling

Scripts for getting clips into [Label Pizza](https://github.com/linzhiqiu/label_pizza),
the video annotation tool we used for verification. Label Pizza itself was
written by Zhiqiu Lin and Siyuan Cen and isn't included here. These are the
scripts I added on top of it.

- `create_annotation_project.py` takes a folder of clips and its
  `query_metadata.json` (from `scraping/`), uploads the clips to a Hugging
  Face dataset, and creates an annotation project with a single-choice
  question and whatever label options you pass. Projects go in the `adobe`
  group.
- `create_verification_project.py` does the same for clips that are already
  believed positive. It creates a Yes/No project with every answer pre-filled
  as "Yes", so reviewers only have to flip the wrong ones. Projects go in the
  `verification` group.
- `sync_from_folder.py` syncs a workspace folder of Label Pizza JSON into the
  database, and can upload local videos to Hugging Face first. It's adapted
  from Label Pizza's own sync script.
- `download_videos.py` downloads the videos from a ground-truth export,
  optionally only the ones with a given answer.

Both create scripts check the existing project group first and stop if
anything looks off, because re-syncing a group without its existing projects
moves them to "Unassigned".

## Usage

Install Label Pizza first and set the database URL in an env var (`DBURL`
below). Log in to Hugging Face with `huggingface-cli login` or pass `--hf-token`.

```bash
python create_annotation_project.py --video-dir /path/to/holy_videos \
    --database-url-name DBURL --labels "holy" "not_holy" "unsure"

python create_verification_project.py --video-dir /path/to/true_positive/dolly_zoom \
    --database-url-name DBURL

python download_videos.py "Ground Truth Export.json" -o downloads --skip-existing --label holy
```

Uploads go to the `jackieyayqli/vqascore` dataset on Hugging Face. To use
your own, change the `dataset_repo` default in the scripts.
