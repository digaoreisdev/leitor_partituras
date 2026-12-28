from typing import Dict, List

from .chords import detect_chords
from .key_detection import detect_key
from .models import AnalysisResult
from .rhythm import detect_rhythm
from .stems_loader import build_harmonic_mix, load_stems


def analyze_audio(
    input_path: str,
    beats_per_bar: int = 4,
    step_beats: int = 2,
    sr: int = 22050,
) -> AnalysisResult:
    """Executa o pipeline completo de análise musical sobre um áudio ou pasta de stems."""
    stems = load_stems(input_path, sr=sr)
    harmonic_mix = build_harmonic_mix(stems)

    bpm, beat_times = detect_rhythm(stems)
    key_est = detect_key(harmonic_mix, sr=sr)
    bass_stem = stems.get("bass")

    chords = detect_chords(
        harmonic_samples=harmonic_mix,
        sr=sr,
        beat_times=beat_times,
        beats_per_bar=beats_per_bar,
        step_beats=step_beats,
        bass_stem=bass_stem,
        key_estimation=key_est,
    )

    unique_chords: List[str] = []
    for seg in chords:
        if seg.chord not in unique_chords:
            unique_chords.append(seg.chord)

    any_stem = next(iter(stems.values()))
    stems_used: Dict[str, str] = {role: s.path for role, s in stems.items()}

    return AnalysisResult(
        source_path=input_path,
        stems_used=stems_used,
        duration_sec=round(any_stem.duration_sec, 2),
        bpm=bpm,
        time_signature=f"{beats_per_bar}/4",
        key_estimation=key_est,
        unique_chords=unique_chords,
        chords=chords,
    )
