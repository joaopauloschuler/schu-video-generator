"""``render: {crf, max_mb}``: the quality or the size of the final MP4.

``crf`` encodes the pictures once in the join. ``max_mb`` keeps the ordinary join when it fits; else
the joined film is encoded again in two passes at the bit rate that the limit leaves for its
pictures. Only a final render does this, never a preview or a draft.
"""

from __future__ import annotations

import logging
import math
import os
import re
import shutil
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import av

from vidgen.config import RenderConfig
from vidgen.errors import VidgenError
from vidgen.fileio import remove_file
from vidgen.project import Project
from vidgen.render import ffmpeg as ff
from vidgen.render.encode_colors import BT601_MATRIX
from vidgen.video_length import planned_length
from vidgen.videoplan import beat_seconds

log = logging.getLogger("vidgen.render")

#: Bytes of a megabyte, as upload limits count them.
MEGABYTE = 1_000_000
#: The least a film can take, for the refusal before a render: bits per pixel and frame (a still
#: picture of one colour takes about 0.00025), and the part of the sound's bit rate that a narration
#: needs (AAC takes nearly nothing for silence, and no more than 128k for a quiet telephone voice).
LEAST_BITS_PER_PIXEL = 0.0002
LEAST_AUDIO_SHARE = 0.5
FULL_VOICE_KBPS = 192
#: The part of the pictures' bytes that the first try asks for: the encoder can miss its rate.
FIRST_SHARE = 0.97
#: The same for each try after a file over the limit.
RETRY_SHARE = 0.98
#: How often the second pass is repeated when the file is over the limit.
RETRIES = 3
#: How x264 refuses a second pass whose bit rate is below what its coarsest pictures take.
RATE_TOO_LOW = re.compile(r"bitrate is too low\. estimated minimum is (\d+) kbps")
#: What a size from that estimate is multiplied by: a limit at which the first try is not refused again.
ESTIMATE_MARGIN = 1.05


def limits_film(settings: RenderConfig, preview: bool) -> bool:
    """Whether a render with ``settings`` encodes its film with ``crf`` or checks it against ``max_mb``."""
    return not preview and (settings.crf is not None or settings.max_mb is not None)


def _rounded_up(size: float, decimals: int) -> str:
    """``size`` bytes in megabytes, rounded up: a limit at which the size fits."""
    return f"{math.ceil(round(size / MEGABYTE * 10**decimals, 6)) / 10**decimals:.{decimals}f}"


def _least_picture_bytes(width: int, height: int, frames: float) -> float:
    return LEAST_BITS_PER_PIXEL * width * height * frames / 8


def least_bytes(project: Project, no_audio: bool = False) -> float:
    """The bytes that ``project``'s final film needs at the very least (0 when its length cannot be
    planned): its pictures without any detail, and the narration there is."""
    config = project.config
    seconds = planned_length(project).seconds or 0.0
    least = _least_picture_bytes(config.format.width, config.format.height, config.format.fps * seconds)
    if seconds and not no_audio:
        spoken = sum(beat_seconds(project, beat.id, beat.text) for _, beat in project.beats() if (project.audio_dir / f"{beat.id}.mp3").is_file())
        least += LEAST_AUDIO_SHARE * min(int(config.audio.bitrate.removesuffix("k")), FULL_VOICE_KBPS) * 1000 / 8 * min(spoken, seconds)
    return least


def _too_small(max_mb: float, why: str) -> VidgenError:
    return VidgenError(f"render.max_mb: {max_mb:g} MB is too small: {why}, or make the film smaller with a smaller format: or a lower audio.bitrate")


def refuse_impossible_limit(project: Project, preview: bool, no_audio: bool) -> None:
    """Raise :class:`VidgenError` when no encode of the film can meet ``render.max_mb``. Before the
    scenes are drawn, inside the project's session."""
    max_mb = project.config.render.max_mb
    if preview or max_mb is None:
        return
    least = least_bytes(project, no_audio)
    if least > max_mb * MEGABYTE:
        raise _too_small(max_mb, f"this film needs at least {_rounded_up(least, 2)} MB; raise it")


def _video_bytes(film: Path) -> int:
    """The bytes of the pictures in ``film``, without the sound and the MP4's tables."""
    with av.open(str(film)) as container:
        return sum(packet.size for packet in container.demux(container.streams.video[0]))


def write_film(
    join: Callable[[Path, int | None], None], output: Path, work_dir: Path, settings: RenderConfig, frames: int, fps: int, keyframes: Sequence[int],
) -> dict[str, Any]:
    """Write the film ``output`` of ``frames`` pictures as ``settings.crf`` and ``settings.max_mb`` ask;
    returns what was done (``encode`` in ``timings.json``). ``join(path, crf)`` joins the scenes into
    ``path``, encoded with ``crf`` or as always; ``keyframes``: the first frames of scenes 2 and later.
    ``output`` is replaced at the end only, and stays as it is on a failure; other files go into
    ``work_dir`` and are deleted."""
    if settings.max_mb is None:
        join(output, settings.crf)
        return _record(settings, "crf", output.stat().st_size)
    limit = settings.max_mb * MEGABYTE
    joined = work_dir / "joined.mp4"
    try:
        for crf in dict.fromkeys((settings.crf, None)):   # two passes start from the join without the crf, which lost less
            join(joined, crf)
            size = joined.stat().st_size
            if size <= limit:
                with ff.replacing_video(output) as partial:
                    shutil.move(joined, partial)
                return _record(settings, "join" if crf is None else "crf", size)
        size, kbps = _encode_two_passes(joined, output, work_dir, settings, frames, fps, keyframes)
        return _record(settings, "two_pass", size, kbps)
    finally:
        remove_file(joined)


def _record(settings: RenderConfig, method: str, size: int, kbps: int | None = None) -> dict[str, Any]:
    return {"method": method, "crf": settings.crf if method == "crf" else None, "video_kbps": kbps, "bytes": size, "max_mb": settings.max_mb}


def _encode_two_passes(
    joined: Path, output: Path, work_dir: Path, settings: RenderConfig, frames: int, fps: int, keyframes: Sequence[int],
) -> tuple[int, int]:
    """Encode the pictures of ``joined`` into ``output`` so that the file fits ``settings.max_mb``, and
    copy everything else; returns its size and the pictures' bit rate in kbit/s."""
    assert settings.max_mb is not None
    limit, ffmpeg = settings.max_mb * MEGABYTE, ff.find_ffmpeg()
    print(f"encoding the video to fit {settings.max_mb:g} MB", flush=True)
    size, pictures = joined.stat().st_size, _video_bytes(joined)
    rest = size - pictures   # the sound and the tables, the same in every try
    room = limit - rest
    if room <= 0:
        raise _too_small(settings.max_mb, f"the sound and tables of this film alone take {_rounded_up(rest, 2)} MB; raise it")
    kbps = max(int(room * 8 / (frames / fps) * FIRST_SHARE / 1000), 1)
    statistics = work_dir / "two_pass"
    encode = [   # the same in both passes, or x264 refuses the statistics of the first
        "-i", str(joined), "-map", "0:v:0", "-vf", ff.constant_rate(frames, fps), "-c:v", "libx264", "-pix_fmt", "yuv420p",
        *ff.keyframe_options(keyframes, fps), "-passlogfile", str(statistics),
    ]
    rest_as_is = ["-map", "0:a:0", "-c:a", "copy", *ff.color_tags(ff.color_matrix(joined) or BT601_MATRIX), "-movflags", "+faststart"]
    try:
        with ff.replacing_video(output) as partial:
            ff.run_ffmpeg(ffmpeg, [*encode, "-b:v", f"{kbps}k", "-pass", "1", "-an", "-f", "null", os.devnull], f"measuring {output.name} for its size limit")
            sizes: list[int] = []
            while True:
                try:
                    ff.run_ffmpeg(ffmpeg, [*encode, "-b:v", f"{kbps}k", "-pass", "2", *rest_as_is, str(partial)], f"encoding {output.name} for its size limit")
                except VidgenError as exc:
                    too_low = RATE_TOO_LOW.search(str(exc))
                    if too_low is None:
                        raise
                    sizes = sizes or [math.ceil((rest + int(too_low[1]) * 1000 / 8 * frames / fps) * ESTIMATE_MARGIN)]
                    break
                sizes.append(partial.stat().st_size)
                if sizes[-1] <= limit:
                    return sizes[-1], kbps
                if len(sizes) > RETRIES or kbps == 1:
                    break
                kbps = max(min(int(kbps * room / (sizes[-1] - rest) * RETRY_SHARE), kbps - 1), 1)
            smallest = min(sizes)
            raise _too_small(settings.max_mb, f"the smallest file possible has about {_rounded_up(smallest, 2)} MB; set max_mb: {_rounded_up(smallest, 1)} or more")
    finally:
        for file in work_dir.glob(f"{statistics.name}*"):
            file.unlink(missing_ok=True)


def film_changed(encode: dict[str, Any], film: Path) -> None:
    """Correct the record of :func:`write_film` for a ``film`` that a ``post_render`` hook has rewritten,
    and warn when it is over the limit now."""
    encode["bytes"], max_mb = film.stat().st_size, encode["max_mb"]
    if max_mb is not None and encode["bytes"] > max_mb * MEGABYTE:
        size = _rounded_up(encode["bytes"], 2)
        log.warning("a post_render hook made %s larger than render.max_mb: %s MB, the limit is %g MB", film.name, size, max_mb)


def encode_text(encode: dict[str, Any]) -> str:
    """The line that ``vidgen render`` prints of the record of :func:`write_film`."""
    size, max_mb = f"{encode['bytes'] / MEGABYTE:.2f} MB", encode["max_mb"]
    if encode["method"] == "join":
        return f"{size}, within the limit of {max_mb:g} MB"
    how = f"CRF {encode['crf']}" if encode["method"] == "crf" else f"two passes at {encode['video_kbps']} kbit/s"
    return f"{how}, {size}" + ("" if max_mb is None else f" (limit {max_mb:g} MB)")
