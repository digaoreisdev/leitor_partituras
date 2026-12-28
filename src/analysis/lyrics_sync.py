import re
from dataclasses import dataclass
from typing import List, Optional

from .models import ChordSegment

TIMESTAMP_RE = re.compile(r"\[(\d{2}):(\d{2}(?:\.\d{1,3})?)\]")
ANY_TAG_RE = re.compile(r"\[[^\]]+\]")


@dataclass
class LyricLine:
    """Representa uma linha de letra limpa (sem acordes pré-existentes) com timestamp."""

    time_sec: Optional[float]
    text: str


@dataclass
class AlignedLyricLine:
    """Linha de letra com a linha de acordes detectados posicionada acima."""

    time_sec: Optional[float]
    chords_line: str
    text_line: str


def _parse_timestamp_sec(minutes_str: str, seconds_str: str) -> float:
    return int(minutes_str) * 60.0 + float(seconds_str)


def parse_clean_lyrics(raw_text: str) -> List[LyricLine]:
    """Extrai timestamps e letra limpa, descartando quaisquer tags de acordes existentes."""
    lines: List[LyricLine] = []
    for raw_line in raw_text.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            if lines and lines[-1].text != "":
                lines.append(LyricLine(time_sec=None, text=""))
            continue

        # Ignora cabeçalhos de metadados como TOM:, BPM:, AUTOR:, COMPOSITOR:
        upper = stripped.upper()
        if any(upper.startswith(prefix) for prefix in ("AUTOR:", "COMPOSITOR:", "TOM:", "BPM:")):
            continue

        ts_match = TIMESTAMP_RE.search(stripped)
        time_sec: Optional[float] = None
        if ts_match:
            time_sec = _parse_timestamp_sec(ts_match.group(1), ts_match.group(2))

        # Remove todas as tags [..] (timestamps e acordes antigos) para obter apenas a letra
        clean_text = ANY_TAG_RE.sub("", stripped).strip()
        if not clean_text:
            continue

        lines.append(LyricLine(time_sec=time_sec, text=clean_text))

    return lines


def align_chords_to_lyrics(
    lyric_lines: List[LyricLine],
    chords: List[ChordSegment],
    total_duration_sec: float,
) -> List[AlignedLyricLine]:
    """Alinha os acordes detectados pela engine às linhas da letra pelos timestamps."""
    timed_indices = [i for i, l in enumerate(lyric_lines) if l.time_sec is not None]
    aligned: List[AlignedLyricLine] = []

    if not timed_indices:
        return [
            AlignedLyricLine(time_sec=None, chords_line="", text_line=l.text)
            for l in lyric_lines
        ]

    first_lyric_time = lyric_lines[timed_indices[0]].time_sec or 0.0
    intro_chords = [
        c.chord for c in chords if c.start_sec < first_lyric_time - 0.2
    ]
    if intro_chords:
        aligned.append(
            AlignedLyricLine(
                time_sec=0.0,
                chords_line="  ".join(intro_chords),
                text_line="[Intro]",
            )
        )
        aligned.append(AlignedLyricLine(time_sec=None, chords_line="", text_line=""))

    # Mapeia cada linha com timestamp para seu intervalo [t_start, t_end)
    next_time_map = {}
    for pos, idx in enumerate(timed_indices):
        t_start = lyric_lines[idx].time_sec or 0.0
        if pos + 1 < len(timed_indices):
            t_end = lyric_lines[timed_indices[pos + 1]].time_sec or total_duration_sec
        else:
            t_end = total_duration_sec
        next_time_map[idx] = (t_start, max(t_start + 0.5, t_end))

    for idx, line in enumerate(lyric_lines):
        if line.time_sec is None:
            aligned.append(AlignedLyricLine(time_sec=None, chords_line="", text_line=line.text))
            continue

        t_start, t_end = next_time_map[idx]
        span = max(0.5, t_end - t_start)

        line_chords = [
            c for c in chords
            if (c.end_sec > t_start + 0.15) and (c.start_sec < t_end - 0.15)
        ]

        text_len = max(len(line.text), 1)
        chord_chars = [" "] * (text_len + 12)

        for seg in line_chords:
            rel = max(0.0, min(0.95, (seg.start_sec - t_start) / span))
            col = int(round(rel * text_len))
            # Evita colisão direta com acorde anterior na mesma linha
            while col < len(chord_chars) and chord_chars[col] != " ":
                col += 1
            if col > 0 and col - 1 < len(chord_chars) and chord_chars[col - 1] != " ":
                col += 1
            for ch_i, ch in enumerate(seg.chord):
                if col + ch_i >= len(chord_chars):
                    chord_chars.extend([" "] * (col + ch_i - len(chord_chars) + 4))
                chord_chars[col + ch_i] = ch

        chords_str = "".join(chord_chars).rstrip()
        aligned.append(
            AlignedLyricLine(
                time_sec=line.time_sec,
                chords_line=chords_str,
                text_line=line.text,
            )
        )

    return aligned
