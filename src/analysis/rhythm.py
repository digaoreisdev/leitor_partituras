from typing import Dict, Tuple

import librosa
import numpy as np

from .models import StemAudio
from .stems_loader import build_harmonic_mix


def detect_rhythm(stems: Dict[str, StemAudio]) -> Tuple[float, np.ndarray]:
    """Detecta BPM e tempos de batida (em segundos), priorizando bateria + baixo."""
    if "drums" in stems and "bass" in stems:
        drums = stems["drums"]
        bass = stems["bass"]
        combined = drums.samples * 0.7 + bass.samples * 0.8
        ref = StemAudio(
            role="rhythm",
            path="",
            samples=combined,
            sample_rate=drums.sample_rate,
            duration_sec=drums.duration_sec,
        )
    elif "drums" in stems:
        ref = stems["drums"]
    else:
        any_stem = next(iter(stems.values()))
        ref = StemAudio(
            role="harmonic",
            path="",
            samples=build_harmonic_mix(stems),
            sample_rate=any_stem.sample_rate,
            duration_sec=any_stem.duration_sec,
        )

    onset_env = librosa.onset.onset_strength(y=ref.samples, sr=ref.sample_rate)
    tempo, beat_frames = librosa.beat.beat_track(
        onset_envelope=onset_env,
        sr=ref.sample_rate,
        start_bpm=95.0,
        units="frames",
    )

    bpm = float(np.atleast_1d(tempo)[0])
    beat_times = librosa.frames_to_time(beat_frames, sr=ref.sample_rate)

    if len(beat_times) < 2 and bpm > 0:
        step = 60.0 / bpm
        beat_times = np.arange(0.0, ref.duration_sec, step)

    return round(bpm, 1), beat_times
