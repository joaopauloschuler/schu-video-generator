"""The file of an audio-only render: ``build/<render>/audio/mix.wav`` (48 kHz
stereo 24-bit) encoded by the ``ffmpeg`` executable as ``audio_output`` asks: WAV (16 or 24-bit
PCM), MP3 (LAME, constant bitrate), M4A (AAC) or Ogg Opus; mono (the channels' average) or
stereo; resampled to ``sample_rate``; tagged with ``metadata`` (the title, artist, album...).
An MP3 or M4A also carries the chapters and the picture ``cover``, copied unchanged.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from PIL import Image

from vidgen.chapter_export import ffmetadata
from vidgen.config import PLAYER_FORMATS, AudioOutputConfig
from vidgen.errors import Problem
from vidgen.fileio import remove_file, replace_file, write_text_atomic
from vidgen.project import Project
from vidgen.videoplan import Chapter

#: Per format: the file suffix, ffmpeg's muxer, its encoder and extra arguments.
FORMATS: dict[str, tuple[str, str, str, tuple[str, ...]]] = {
    "wav": (".wav", "wav", "pcm_s24le", ("-rf64", "auto")),
    "mp3": (".mp3", "mp3", "libmp3lame", ("-id3v2_version", "3")),
    "m4a": (".m4a", "ipod", "aac", ("-movflags", "+faststart")),
    "ogg": (".ogg", "ogg", "libopus", ()),
}
#: The encoders that are not in every ffmpeg build, for the error message.
EXTERNAL = {"mp3": "libmp3lame", "ogg": "libopus"}
#: Pillow's name of a cover's file format -> the ffmpeg demuxer that reads it. ffmpeg's own choice
#: for a file name takes a ``%`` in it for a frame number. ``MPO``: a phone's JPEG with extra pictures.
COVER_DEMUXERS = {"JPEG": "jpeg_pipe", "MPO": "jpeg_pipe", "PNG": "png_pipe"}


def suffix(out: AudioOutputConfig) -> str:
    """The file suffix of ``out``'s format (``.wav``, ``.mp3``, ``.m4a``, ``.ogg``)."""
    return FORMATS[out.format][0]


def cover_problems(project: Project) -> list[Problem]:
    """Why ``audio_output.cover`` cannot go into the file: missing, unreadable, or no JPEG or PNG
    (judged by its content, not its name)."""
    cover = project.config.audio_output.cover
    if cover is None:
        return []
    path = project.root / cover
    where = "audio_output.cover"
    if not path.is_file():
        return [Problem(where, f"file not found: {cover} (looked for {path})")]
    try:
        with Image.open(path) as picture:
            kind = picture.format
            if kind in COVER_DEMUXERS:
                picture.load()   # a file cut short opens without an error
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:   # what Pillow raises for broken files
        return [Problem(where, f"cannot read the picture {cover}: {exc}; save it as JPEG or PNG")]
    if kind not in COVER_DEMUXERS:
        return [Problem(where, f"{cover} is a {kind} picture; save it as JPEG or PNG")]
    return []


def cover_file(project: Project) -> Path | None:
    """The file of ``audio_output.cover``."""
    cover = project.config.audio_output.cover
    return None if cover is None else project.asset(cover)


def _cover_demuxer(cover: Path) -> str:
    with Image.open(cover) as picture:
        return COVER_DEMUXERS[str(picture.format)]


def encode_args(src: Path, dst: Path, out: AudioOutputConfig, tags: dict[str, str], chapter_list: Path | None = None,
                cover: tuple[str, Path] | None = None) -> list[str]:
    """ffmpeg's arguments (after ``ffmpeg -y -v error``) that encode ``src`` to ``dst``, with the
    chapters of the FFMETADATA file ``chapter_list`` and the picture ``cover`` (demuxer, file)."""
    _, muxer, codec, extra = FORMATS[out.format]
    if out.format == "wav" and out.bit_depth == 16:
        codec = "pcm_s16le"
    args = ["-i", str(src)]
    if chapter_list is not None:
        args += ["-f", "ffmetadata", "-i", str(chapter_list)]
    if cover is None:
        args.append("-vn")
    else:   # no -frames:v 1: it ends the sound with the picture
        demuxer, picture = cover
        args += ["-f", demuxer, "-i", str(picture), "-map", "0:a", "-map", f"{1 if chapter_list is None else 2}:v", "-c:v", "copy",
                 "-disposition:v:0", "attached_pic", "-metadata:s:v:0", "comment=Cover (front)"]
    if chapter_list is None:
        args += ["-map_metadata", "-1"]
    else:   # -map_metadata -1 would drop the chapters' titles
        args += ["-map_metadata", "1", "-map_chapters", "1"]
    filters = []
    if out.channels == "mono":
        filters.append("pan=mono|c0=0.5*c0+0.5*c1")
    if out.sample_rate != 48000:
        filters.append(f"aresample={out.sample_rate}")
    if filters:
        args += ["-af", ",".join(filters)]
    args += ["-c:a", codec]
    if out.effective_bitrate is not None:
        args += ["-b:a", out.effective_bitrate]
    for key, value in tags.items():
        args += ["-metadata", f"{key}={value}"]
    return [*args, *extra, "-f", muxer, str(dst)]


def encode(src: Path, dst: Path, out: AudioOutputConfig, tags: dict[str, str], chapters: Sequence[Chapter] = (),
           cover: Path | None = None) -> None:
    """Encode the mix ``src`` to ``dst`` (written whole or not at all), in the
    :data:`~vidgen.config.PLAYER_FORMATS` with ``chapters`` and the picture ``cover``
    (:func:`cover_problems` checks it)."""
    from vidgen.render.ffmpeg import find_ffmpeg, run_ffmpeg

    partial = dst.with_name(dst.name + ".part")
    dst.parent.mkdir(parents=True, exist_ok=True)
    has_player_data = out.format in PLAYER_FORMATS
    chapter_list = src.with_name(f"{src.stem}_chapters.txt") if chapters and has_player_data else None
    picture = (_cover_demuxer(cover), cover) if cover is not None and has_player_data else None
    needs = f" (needs an ffmpeg with {EXTERNAL[out.format]})" if out.format in EXTERNAL else ""
    try:
        if chapter_list is not None:
            write_text_atomic(chapter_list, ffmetadata({}, chapters))
        run_ffmpeg(find_ffmpeg(), encode_args(src, partial, out, tags, chapter_list, picture), f"encoding {dst.name}{needs}")
    except BaseException:
        remove_file(partial)
        raise
    finally:
        if chapter_list is not None:
            remove_file(chapter_list)
    replace_file(partial, dst)
