from pathlib import Path

import numpy as np
import soundfile as sf

from src.analysis.engine import analyze_audio
from src.analysis.guitar_voicings import (
    convert_segments_to_power_chords,
    get_power_chord_diagram,
    to_power_chord_name,
)
from src.analysis.lyrics_sync import align_chords_to_lyrics, parse_clean_lyrics
from src.analysis.models import ChordSegment
from src.analysis.stems_loader import classify_stem_role


def _synth_chord(freqs, duration_sec: float, sr: int) -> np.ndarray:
    t = np.linspace(0, duration_sec, int(sr * duration_sec), endpoint=False)
    sig = np.zeros_like(t, dtype=np.float32)
    for f in freqs:
        sig += 0.3 * np.sin(2 * np.pi * f * t).astype(np.float32)
        sig += 0.1 * np.sin(2 * np.pi * (2 * f) * t).astype(np.float32)
    # Envelope suave
    fade = int(0.02 * sr)
    if fade > 0 and len(sig) > 2 * fade:
        sig[:fade] *= np.linspace(0, 1, fade, dtype=np.float32)
        sig[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)
    return sig


def _synth_drums(bpm: float, total_sec: float, sr: int) -> np.ndarray:
    sig = np.zeros(int(sr * total_sec), dtype=np.float32)
    step = 60.0 / bpm
    click_len = int(0.04 * sr)
    t_click = np.linspace(0, 0.04, click_len, endpoint=False)
    click = np.sin(2 * np.pi * 120 * t_click) * np.exp(-60 * t_click)
    t = 0.0
    while t + 0.04 < total_sec:
        idx = int(t * sr)
        sig[idx : idx + click_len] += click.astype(np.float32)
        t += step
    return sig


def test_classify_stem_role():
    assert classify_stem_role("01_Voz_Principal.wav") == "vocals"
    assert classify_stem_role("Bateria.mp3") == "drums"
    assert classify_stem_role("Baixo_Electric.wav") == "bass"
    assert classify_stem_role("Violão_Base.wav") == "acoustic"
    assert classify_stem_role("Guitarra_Solo.wav") == "guitar"
    assert classify_stem_role("Teclado_Pad.wav") == "keys"


def test_analyze_synthetic_stems_g_d_em_c(tmp_path: Path):
    sr = 22050
    bpm = 84.0
    bar_sec = (60.0 / bpm) * 4  # 1 compasso 4/4

    # Progressão clássica do exemplo: G -> D -> Em -> C (2x)
    chord_freqs = [
        ([196.00, 246.94, 293.66], 98.00),   # G (baixo G2)
        ([293.66, 369.99, 440.00], 146.83),  # D (baixo D3)
        ([164.81, 196.00, 246.94], 82.41),   # Em (baixo E2)
        ([261.63, 329.63, 392.00], 130.81),  # C (baixo C3)
    ] * 2

    acoustic_parts = []
    bass_parts = []
    for triads, bass_f in chord_freqs:
        acoustic_parts.append(_synth_chord(triads, bar_sec, sr))
        bass_parts.append(_synth_chord([bass_f], bar_sec, sr))

    acoustic = np.concatenate(acoustic_parts)
    bass = np.concatenate(bass_parts)
    drums = _synth_drums(bpm, len(acoustic) / sr, sr)

    sf.write(tmp_path / "violao.wav", acoustic, sr)
    sf.write(tmp_path / "baixo.wav", bass, sr)
    sf.write(tmp_path / "bateria.wav", drums, sr)

    result = analyze_audio(str(tmp_path), beats_per_bar=4, step_beats=2, sr=sr)

    assert set(result.stems_used.keys()) == {"acoustic", "bass", "drums"}
    assert 80.0 <= result.bpm <= 88.0
    assert result.key_estimation.key in {"G", "Em"}
    detected = [seg.chord for seg in result.chords]
    for expected in ["G", "D", "Em", "C"]:
        assert expected in detected, f"Esperado {expected} em {detected}"


def test_parse_clean_lyrics_discards_old_chords_and_aligns():
    raw_lrc = """AUTOR: Digo Reis
TOM: Cm
BPM: 87

[00:00.00][D9] [Bb] [G]

[00:29.28][D9]Sinto minha garganta ressecar
[00:32.72]Minha mãos estão f[Bb]rias, tão fria[G]s
"""
    clean = parse_clean_lyrics(raw_lrc)
    assert len(clean) == 2  # apenas as 2 linhas de letra limpa
    assert clean[0].text == "Sinto minha garganta ressecar"
    assert clean[0].time_sec == 29.28
    assert clean[1].text == "Minha mãos estão frias, tão frias"

    detected_chords = [
        ChordSegment(0.0, 29.0, 1, 1, "Cm", "C", 0.9),
        ChordSegment(29.2, 32.7, 9, 1, "Cm", "C", 0.92),
        ChordSegment(32.7, 36.0, 10, 1, "Ab", "Ab", 0.91),
        ChordSegment(36.0, 40.0, 11, 1, "Fm", "F", 0.90),
    ]
    aligned = align_chords_to_lyrics(clean, detected_chords, 45.0)
    joined = "\n".join(f"{a.chords_line}\n{a.text_line}" for a in aligned)
    assert "[D9]" not in joined
    assert "Cm" in joined
    assert "Ab" in joined
    assert "Fm" in joined


def test_power_chords_and_drop_d_diagrams():
    assert to_power_chord_name("Cm") == "C5"
    assert to_power_chord_name("Abmaj7") == "Ab5"
    assert to_power_chord_name("G/B") == "G5"

    assert get_power_chord_diagram("D5", tuning="drop_d") == "0 0 0 x x x"
    assert get_power_chord_diagram("F5", tuning="drop_d") == "3 3 3 x x x"
    assert get_power_chord_diagram("Ab5", tuning="drop_d") == "6 6 6 x x x"
    assert get_power_chord_diagram("C5", tuning="drop_d") == "x 3 5 5 x x"

    segs = [
        ChordSegment(0.0, 2.0, 1, 1, "Cm", "C", 0.9),
        ChordSegment(2.0, 4.0, 1, 3, "Cmaj7", "C", 0.8),
        ChordSegment(4.0, 6.0, 2, 1, "Abmaj7", "Ab", 0.9),
    ]
    pc_segs = convert_segments_to_power_chords(segs)
    assert [s.chord for s in pc_segs] == ["C5", "Ab5"]
    assert pc_segs[0].end_sec == 4.0


