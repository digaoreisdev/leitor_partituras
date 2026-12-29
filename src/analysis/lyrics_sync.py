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


def _estimate_proportional_windows(
    texts: List[str], total_duration_sec: float
) -> dict:
    """Distribui janelas [t_start, t_end) proporcionalmente quando a letra não tem timestamps reais."""
    weights: List[float] = []
    for t in texts:
        if not t.strip():
            weights.append(0.4)  # pequena pausa entre estrofes
        else:
            weights.append(max(1.0, len(t) / 12.0))

    total_w = sum(weights) or 1.0
    usable_dur = max(1.0, total_duration_sec)
    windows = {}
    cursor = 0.0
    for idx, (t, w) in enumerate(zip(texts, weights)):
        dur = usable_dur * (w / total_w)
        if t.strip():
            windows[idx] = (cursor, cursor + max(0.5, dur))
        cursor += dur
    return windows


def align_chords_to_lyrics(
    lyric_lines: List[LyricLine],
    chords: List[ChordSegment],
    total_duration_sec: float,
) -> List[AlignedLyricLine]:
    """Alinha os acordes detectados pela engine às linhas da letra pelos timestamps."""
    timed_indices = [i for i, l in enumerate(lyric_lines) if l.time_sec is not None]
    has_real_timestamps = (
        len(timed_indices) >= 2
        and any((lyric_lines[i].time_sec or 0.0) > 0.5 for i in timed_indices)
    )
    aligned: List[AlignedLyricLine] = []

    if not timed_indices or not has_real_timestamps:
        # Sem timestamps reais (ex: tudo [00:00.00] ou TXT puro): distribui proporcionalmente na música
        est_windows = _estimate_proportional_windows(
            [l.text for l in lyric_lines], total_duration_sec
        )
        for idx, line in enumerate(lyric_lines):
            if idx not in est_windows:
                aligned.append(AlignedLyricLine(time_sec=None, chords_line="", text_line=line.text))
                continue
            t_start, t_end = est_windows[idx]
            span = max(0.5, t_end - t_start)
            line_chords = [
                c for c in chords
                if (min(c.end_sec, t_end) - max(c.start_sec, t_start)) >= min(0.45, 0.5 * max(0.1, c.end_sec - c.start_sec))
                and (min(c.end_sec, t_end) - max(c.start_sec, t_start)) > 0.25
            ]
            text_len = max(len(line.text), 1)
            chord_chars = [" "] * (text_len + 12)
            for seg in line_chords:
                rel = max(0.0, min(0.95, (seg.start_sec - t_start) / span))
                col = int(round(rel * text_len))
                while col < len(chord_chars) and chord_chars[col] != " ":
                    col += 1
                if col > 0 and col - 1 < len(chord_chars) and chord_chars[col - 1] != " ":
                    col += 1
                for ch_i, ch in enumerate(seg.chord):
                    if col + ch_i >= len(chord_chars):
                        chord_chars.extend([" "] * (col + ch_i - len(chord_chars) + 4))
                    chord_chars[col + ch_i] = ch
            aligned.append(
                AlignedLyricLine(
                    time_sec=t_start,
                    chords_line="".join(chord_chars).rstrip(),
                    text_line=line.text,
                )
            )
        return aligned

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
        t_start = lyric_lines[idx].time_sec if lyric_lines[idx].time_sec is not None else 0.0
        next_val = lyric_lines[timed_indices[pos + 1]].time_sec if pos + 1 < len(timed_indices) else None
        next_t = next_val if next_val is not None else total_duration_sec
        max_span = 3.0 if len(lyric_lines[idx].text) <= 15 else 5.5
        t_end = min(next_t, t_start + max_span) if (next_t - t_start) > max_span else next_t
        next_time_map[idx] = (t_start, max(t_start + 0.5, t_end))

    for idx, line in enumerate(lyric_lines):
        if line.time_sec is None:
            aligned.append(AlignedLyricLine(time_sec=None, chords_line="", text_line=line.text))
            continue

        t_start, t_end = next_time_map[idx]
        span = max(0.5, t_end - t_start)

        line_chords = []
        for c in chords:
            overlap = min(c.end_sec, t_end) - max(c.start_sec, t_start)
            dur = max(0.1, c.end_sec - c.start_sec)
            if overlap >= min(0.45, 0.5 * dur) and overlap > 0.30:
                line_chords.append(c)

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


def export_inline_chord_lyrics(
    raw_text: str,
    chords: List[ChordSegment],
    key: str,
    bpm: float,
    total_duration_sec: float,
) -> str:
    """Exporta a letra no formato [mm:ss.xx]texto com cifras detectadas inseridas em [Acorde]."""
    raw_lines = raw_text.splitlines()

    # Coleta timestamps das linhas que possuem texto cantado
    timed_line_info = []
    for line_idx, raw_line in enumerate(raw_lines):
        stripped = raw_line.strip()
        ts_match = TIMESTAMP_RE.search(stripped)
        clean_text = ANY_TAG_RE.sub("", stripped).strip()
        if ts_match and clean_text:
            t_sec = _parse_timestamp_sec(ts_match.group(1), ts_match.group(2))
            timed_line_info.append((line_idx, f"[{ts_match.group(1)}:{ts_match.group(2)}]", t_sec, clean_text))

    has_real_timestamps = (
        len(timed_line_info) >= 2
        and any(t > 0.5 for _, _, t, _ in timed_line_info)
    )

    # Mapeia intervalo [t_start, t_end) de cada linha cantada
    line_windows = {}
    if has_real_timestamps:
        for pos, (line_idx, ts_tag, t_sec, clean_text) in enumerate(timed_line_info):
            next_t = timed_line_info[pos + 1][2] if pos + 1 < len(timed_line_info) else total_duration_sec
            max_span = 3.0 if len(clean_text) <= 15 else 5.5
            t_end = min(next_t, t_sec + max_span) if (next_t - t_sec) > max_span else next_t
            line_windows[line_idx] = (ts_tag, t_sec, max(t_sec + 0.5, t_end), clean_text)
    else:
        # Todos os timestamps zerados: estima janelas proporcionais e preenche [mm:ss.xx] estimado
        est_windows = _estimate_proportional_windows(
            [ANY_TAG_RE.sub("", l.strip()).strip() for l in raw_lines],
            total_duration_sec,
        )
        for line_idx, _, _, clean_text in timed_line_info:
            if line_idx in est_windows:
                t_start, t_end = est_windows[line_idx]
                m = int(t_start // 60)
                s = t_start % 60
                line_windows[line_idx] = (f"[{m:02d}:{s:05.2f}]", t_start, t_end, clean_text)

    first_lyric_time = timed_line_info[0][2] if timed_line_info else total_duration_sec
    out_lines: List[str] = []

    for line_idx, raw_line in enumerate(raw_lines):
        stripped = raw_line.strip()
        upper = stripped.upper()

        if upper.startswith("TOM:"):
            out_lines.append(f"TOM: {key}")
            continue
        if upper.startswith("BPM:"):
            out_lines.append(f"BPM: {round(bpm)}")
            continue
        if upper.startswith("AUTOR:") or upper.startswith("COMPOSITOR:"):
            out_lines.append(stripped)
            continue

        if not stripped:
            out_lines.append("")
            continue

        ts_match = TIMESTAMP_RE.search(stripped)
        clean_text = ANY_TAG_RE.sub("", stripped).strip()

        # Linha apenas instrumental com timestamp (ex: [00:00.00][D9] [Bb] [G])
        if ts_match and not clean_text:
            ts_tag = f"[{ts_match.group(1)}:{ts_match.group(2)}]"
            prev_end = 0.0
            for prev_idx, _, prev_t, _ in timed_line_info:
                if prev_idx < line_idx:
                    prev_end = prev_t
            next_start = first_lyric_time
            for next_idx, _, next_t, _ in timed_line_info:
                if next_idx > line_idx:
                    next_start = next_t
                    break
            inst_chords = [
                f"[{c.chord}]"
                for c in chords
                if c.start_sec >= prev_end - 0.1 and c.start_sec < next_start - 0.2
            ]
            if not inst_chords:
                inst_chords = [f"[{c.chord}]" for c in chords[:3]]
            out_lines.append(f"{ts_tag}{' '.join(inst_chords)}")
            continue

        if line_idx in line_windows:
            ts_tag, t_start, t_end, text = line_windows[line_idx]
            span = max(0.5, t_end - t_start)

            # Acordes que ocorrem durante esta linha (exige sobreposição real >= 0.45s ou 50% do acorde)
            line_chords = []
            for c in chords:
                overlap = min(c.end_sec, t_end) - max(c.start_sec, t_start)
                dur = max(0.1, c.end_sec - c.start_sec)
                if overlap >= min(0.45, 0.5 * dur) and overlap > 0.30:
                    line_chords.append(c)

            insertions = []  # lista de (char_pos, chord_tag)
            last_in_line: Optional[str] = None
            for seg in line_chords:
                if seg.start_sec <= t_start + 0.25:
                    if seg.chord != last_in_line:
                        insertions.append((0, f"[{seg.chord}]"))
                        last_in_line = seg.chord
                else:
                    rel = max(0.05, min(0.95, (seg.start_sec - t_start) / span))
                    pos = int(round(rel * len(text)))
                    if seg.chord != last_in_line:
                        insertions.append((pos, f"[{seg.chord}]"))
                        last_in_line = seg.chord

            # Insere da direita para a esquerda para não deslocar índices anteriores
            result_text = text
            for pos, tag in sorted(insertions, key=lambda x: x[0], reverse=True):
                result_text = result_text[:pos] + tag + result_text[pos:]

            out_lines.append(f"{ts_tag}{result_text}")
            continue

        # Linha de texto sem timestamp (preserva sem tags antigas)
        out_lines.append(clean_text)

    return "\n".join(out_lines) + "\n"
