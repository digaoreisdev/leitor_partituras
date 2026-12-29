from typing import Dict, List, Optional, Set, Tuple

import librosa
import numpy as np

from .key_detection import PITCH_CLASSES
from .models import ChordSegment, KeyEstimation, StemAudio

# Templates relativos à tônica (intervalos em semitons)
CHORD_QUALITIES: List[Tuple[str, List[int], float]] = [
    ("", [0, 4, 7], 1.00),       # Maior
    ("m", [0, 3, 7], 1.00),      # Menor
    ("7", [0, 4, 7, 10], 0.94),  # Dominante com 7a
    ("maj7", [0, 4, 7, 11], 0.93),
    ("m7", [0, 3, 7, 10], 0.94),
    ("sus4", [0, 5, 7], 0.92),
    ("sus2", [0, 2, 7], 0.92),
    ("dim", [0, 3, 6], 0.90),
    ("aug", [0, 4, 8], 0.90),
]


def _build_chord_templates() -> Tuple[List[str], np.ndarray, List[int], List[List[int]]]:
    names: List[str] = []
    vectors: List[np.ndarray] = []
    roots: List[int] = []
    chord_tones: List[List[int]] = []

    for root_idx, root_name in enumerate(PITCH_CLASSES):
        for suffix, intervals, penalty in CHORD_QUALITIES:
            vec = np.zeros(12, dtype=np.float32)
            tones = []
            for i, interval in enumerate(intervals):
                pc = (root_idx + interval) % 12
                tones.append(pc)
                # Tônica tem peso levemente maior que terça/quinta/sétima
                vec[pc] = 1.2 if i == 0 else (1.0 if i in (1, 2) else 0.75)
            norm = np.linalg.norm(vec)
            if norm > 0:
                vec = (vec / norm) * penalty
            names.append(f"{root_name}{suffix}")
            vectors.append(vec)
            roots.append(root_idx)
            chord_tones.append(tones)

    return names, np.vstack(vectors), roots, chord_tones


CHORD_NAMES, CHORD_MATRIX, CHORD_ROOTS, CHORD_TONES = _build_chord_templates()


def _detect_bass_pc(bass_samples: np.ndarray, sr: int, hop_length: int) -> np.ndarray:
    """Extrai a classe de altura dominante por frame no stem de baixo."""
    chroma_bass = librosa.feature.chroma_cqt(
        y=bass_samples,
        sr=sr,
        hop_length=hop_length,
        fmin=librosa.note_to_hz("E1"),
        n_octaves=3,
    )
    return chroma_bass


def _diatonic_chords(key_estimation: Optional[KeyEstimation]) -> Set[str]:
    """Retorna o conjunto de acordes naturais do campo harmônico da tonalidade."""
    if not key_estimation:
        return set()
    root_name = key_estimation.key[:-1] if key_estimation.mode == "minor" else key_estimation.key
    if root_name not in PITCH_CLASSES:
        return set()
    r = PITCH_CLASSES.index(root_name)

    if key_estimation.mode == "major":
        specs = [(0, ["", "maj7"]), (2, ["m", "m7"]), (4, ["m", "m7"]), (5, ["", "maj7"]), (7, ["", "7"]), (9, ["m", "m7"]), (11, ["dim"])]
    else:
        specs = [(0, ["m", "m7"]), (2, ["dim"]), (3, ["", "maj7"]), (5, ["m", "m7"]), (7, ["m", "", "7"]), (8, ["", "maj7"]), (10, ["", "7"])]

    allowed: Set[str] = set()
    for interval, suffixes in specs:
        note = PITCH_CLASSES[(r + interval) % 12]
        for s in suffixes:
            allowed.add(f"{note}{s}")
    return allowed


def _extract_harmonic_boundaries(
    harmonic_samples: np.ndarray,
    sr: int,
    hop_length: int,
    duration_sec: float,
) -> np.ndarray:
    """Encontra os instantes exatos de mudança harmônica diretamente no áudio."""
    chroma_raw = librosa.feature.chroma_cqt(y=harmonic_samples, sr=sr, hop_length=hop_length)
    n_frames = chroma_raw.shape[1]
    width = min(9, max(3, n_frames if n_frames % 2 == 1 else n_frames - 1))
    if n_frames >= 5:
        chroma_sm = librosa.decompose.nn_filter(
            chroma_raw, aggregate=np.median, metric="cosine", width=width
        )
    else:
        chroma_sm = chroma_raw

    diff = np.linalg.norm(np.diff(chroma_sm, axis=1, prepend=chroma_sm[:, :1]), axis=0)
    if len(diff) < 35:
        return np.array([0.0, duration_sec], dtype=np.float32)

    peaks = librosa.util.peak_pick(
        diff,
        pre_max=12,
        post_max=12,
        pre_avg=20,
        post_avg=20,
        delta=0.18,
        wait=22,
    )
    peak_times = librosa.frames_to_time(peaks, sr=sr, hop_length=hop_length)

    boundaries = [0.0]
    for t in peak_times:
        tf = float(t)
        if tf - boundaries[-1] >= 0.50 and duration_sec - tf >= 0.30:
            boundaries.append(tf)
    if duration_sec - boundaries[-1] > 0.05:
        boundaries.append(duration_sec)
    return np.array(boundaries, dtype=np.float32)


def detect_chords(
    harmonic_samples: np.ndarray,
    sr: int,
    beat_times: np.ndarray,
    beats_per_bar: int = 4,
    step_beats: int = 2,
    bass_stem: Optional[StemAudio] = None,
    key_estimation: Optional[KeyEstimation] = None,
) -> List[ChordSegment]:
    """Detecta progressão de acordes alinhada às mudanças harmônicas reais do áudio."""
    hop_length = 512
    chroma = librosa.feature.chroma_cens(y=harmonic_samples, sr=sr, hop_length=hop_length)
    bass_chroma = _detect_bass_pc(bass_stem.samples, sr, hop_length) if bass_stem else None
    diatonic = _diatonic_chords(key_estimation)
    diatonic_bonus = np.array([0.05 if name in diatonic else 0.0 for name in CHORD_NAMES], dtype=np.float32)

    duration_sec = len(harmonic_samples) / sr
    if len(beat_times) < 2:
        beat_times = np.arange(0.0, duration_sec, 0.5)

    boundaries = _extract_harmonic_boundaries(harmonic_samples, sr, hop_length, duration_sec)

    # Cria janelas de análise nos instantes exatos de mudança harmônica
    windows: List[Tuple[float, float, int, int]] = []
    for i in range(len(boundaries) - 1):
        t_start = float(boundaries[i])
        t_end = float(boundaries[i + 1])
        if t_end - t_start < 0.15:
            continue
        beat_idx = int(np.searchsorted(beat_times, t_start, side="right") - 1)
        beat_idx = max(0, beat_idx)
        bar = (beat_idx // beats_per_bar) + 1
        beat = (beat_idx % beats_per_bar) + 1
        windows.append((t_start, t_end, bar, beat))

    if not windows:
        return []

    raw_scores: List[np.ndarray] = []
    window_bass_pc: List[Optional[int]] = []

    for t_start, t_end, _, _ in windows:
        f_start = librosa.time_to_frames(t_start, sr=sr, hop_length=hop_length)
        f_end = max(f_start + 1, librosa.time_to_frames(t_end, sr=sr, hop_length=hop_length))

        seg_chroma = np.mean(chroma[:, f_start:f_end], axis=1)
        norm = np.linalg.norm(seg_chroma)
        if norm > 0:
            seg_chroma = seg_chroma / norm

        scores = (CHORD_MATRIX @ seg_chroma) + diatonic_bonus

        bass_pc: Optional[int] = None
        if bass_chroma is not None:
            seg_bass = np.mean(bass_chroma[:, f_start:f_end], axis=1)
            if np.max(seg_bass) > 0.15:
                bass_pc = int(np.argmax(seg_bass))
                for c_idx in range(len(CHORD_NAMES)):
                    if CHORD_ROOTS[c_idx] == bass_pc:
                        scores[c_idx] += 0.12
                    elif bass_pc in CHORD_TONES[c_idx]:
                        scores[c_idx] += 0.06

        raw_scores.append(scores)
        window_bass_pc.append(bass_pc)

    # Suavização temporal simples (Viterbi com penalidade de troca)
    n_win = len(windows)
    n_chords = len(CHORD_NAMES)
    switch_penalty = 0.11

    dp = np.zeros((n_win, n_chords), dtype=np.float32)
    back = np.zeros((n_win, n_chords), dtype=np.int32)
    dp[0] = raw_scores[0]

    for w in range(1, n_win):
        prev_best_idx = int(np.argmax(dp[w - 1]))
        prev_best_val = dp[w - 1, prev_best_idx]
        for c in range(n_chords):
            stay_val = dp[w - 1, c]
            switch_val = prev_best_val - switch_penalty
            if stay_val >= switch_val:
                dp[w, c] = stay_val + raw_scores[w][c]
                back[w, c] = c
            else:
                dp[w, c] = switch_val + raw_scores[w][c]
                back[w, c] = prev_best_idx

    best_path = [0] * n_win
    best_path[-1] = int(np.argmax(dp[-1]))
    for w in range(n_win - 2, -1, -1):
        best_path[w] = int(back[w + 1, best_path[w + 1]])

    segments: List[ChordSegment] = []
    for w, c_idx in enumerate(best_path):
        t_start, t_end, bar, beat = windows[w]
        chord_label = CHORD_NAMES[c_idx]
        bass_pc = window_bass_pc[w]
        bass_note = PITCH_CLASSES[bass_pc] if bass_pc is not None else None

        # Anota inversão somente quando o baixo não é a tônica nem a quinta (evita quebrar groove tônica-quinta)
        fifth_pc = (CHORD_ROOTS[c_idx] + 7) % 12
        if (
            bass_pc is not None
            and bass_pc != CHORD_ROOTS[c_idx]
            and bass_pc != fifth_pc
            and bass_pc in CHORD_TONES[c_idx]
        ):
            chord_label = f"{chord_label}/{bass_note}"

        conf = float(max(0.0, min(1.0, raw_scores[w][c_idx])))

        if segments and segments[-1].chord == chord_label:
            segments[-1].end_sec = round(t_end, 3)
            segments[-1].confidence = round((segments[-1].confidence + conf) / 2.0, 3)
        else:
            segments.append(
                ChordSegment(
                    start_sec=round(t_start, 3),
                    end_sec=round(t_end, 3),
                    bar=bar,
                    beat=beat,
                    chord=chord_label,
                    bass_note=bass_note,
                    confidence=round(conf, 3),
                )
            )

    return segments
