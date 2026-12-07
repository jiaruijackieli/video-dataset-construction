# sourcing

Download videos from YouTube and split them into one clip per shot.

- `youtube_channel_downloader.py` downloads a channel, playlist or single
  video with yt-dlp, with a quality setting and parallel downloads.
- `split_videos_to_clips.py` runs PySceneDetect on every video in a folder
  and writes each detected scene to its own file.

Cinematography channels and "best shots" playlists work well here because
they have far more interesting camera moves than random footage.

## Setup

```bash
python3 install.py                 # or: pip install -r requirements.txt
brew install ffmpeg                # PySceneDetect needs it to write clips
```

The downloader passes `--cookies-from-browser chrome`, so be logged in to
YouTube in Chrome. That gets around most age/region restrictions. macOS will
ask for keychain access the first time.

## Usage

```bash
# a playlist at 4K, 8 downloads at a time
python3 youtube_channel_downloader.py "https://www.youtube.com/playlist?list=PLAYLIST_ID" --quality 4k --threads 8

# a channel, first 20 videos starting from the 5th
python3 youtube_channel_downloader.py https://www.youtube.com/@channelname --limit 20 --start-from 5

# one video, or audio only
python3 youtube_channel_downloader.py https://www.youtube.com/watch?v=VIDEO_ID --single
python3 youtube_channel_downloader.py https://www.youtube.com/@channelname --audio-only

# split everything that was downloaded
python3 split_videos_to_clips.py "downloads/Some Playlist" --workers 8
python3 split_videos_to_clips.py "downloads/Some Playlist" --no-parallel   # easier to debug
```

Videos land in `downloads/<channel or playlist>/`. Splitting creates a folder
per video with its clips next to it. `commands.txt` has a couple of real runs.

Quality can be `best`, `worst`, `4k`, `1440p`, `1080p`, `720p`, `480p`,
`360p`, `240p` or `144p`.

## Gotchas

- Lots of threads gets you HTTP 429s. 4 to 8 is fine. Updating yt-dlp
  (`pip install -U yt-dlp`) fixes most other download errors.
- `--workers` is CPU processes. Scene detection doesn't use the GPU.
- 4K playlists get big fast.
- Very short or single-shot videos can come back with zero cuts.
