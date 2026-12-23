r"""Replay only the speech pipeline from a local file. No microphone or desktop actions.

Run at project root using .venv\Scripts\python.exe -B -m review.replay_audio VIDEO FFMPEG
Use an installed FFmpeg executable. Nothing is downloaded or saved.
"""

import subprocess
import sys
from array import array
from pathlib import Path

from skyagent.ears import Ears
from skyagent.voice import BLOCK, SAMPLE_RATE, Segmenter


def main(video, ffmpeg):
    samples = array("h", subprocess.check_output([
        str(Path(ffmpeg).resolve(strict=True)), "-v", "error", "-nostdin",
        "-i", str(Path(video).resolve(strict=True)), "-vn", "-ac", "1",
        "-ar", str(SAMPLE_RATE), "-f", "s16le", "pipe:1"
    ]))
    ears, segmenter = Ears(), Segmenter()
    if not ears.load():
        raise RuntimeError(ears.problem or "Local speech models not installed")
    print(ears.model, "secondary loaded", ears._other is not None)
    # Keep the normal silence cutoff. Live UI callbacks can end speech earlier
    # or later. Neither recognition output should be mistaken for a live log.
    for i in range(0, len(samples), BLOCK):
        utterance = segmenter.feed(samples[i:i + BLOCK])
        if utterance:
            end = (i + BLOCK) / SAMPLE_RATE
            print(f"{end-len(utterance)/SAMPLE_RATE:6.2f}-{end:6.2f}", ears.readings(utterance))
    if tail := segmenter.finish():
        print("end", ears.readings(tail))
    # Contrast a continuous audio window with the pause-based segmentation.
    for start, end in [(70, 75.5), (77, 80.5), (112, 115), (117, 120)]:
        print("fixed", start, end, ears.readings(samples[int(start*SAMPLE_RATE):int(end*SAMPLE_RATE)]))


if __name__ == "__main__":
    main(*sys.argv[1:])
