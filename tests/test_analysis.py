from pathlib import Path

import numpy as np
import soundfile as sf

from src.analysis.engine import analyze_audio
from src.analysis.guitar_voicings import (
    convert_segments_to_power_chords,
    get_power_chord_diagram,
    get_power_chord_voicing,
    to_power_chord_name,
)
from src.analysis.lyrics_sync import (
    align_chords_to_lyrics,
    export_inline_chord_lyrics,
    parse_clean_lyrics,
)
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
    assert get_power_chord_diagram("C5", tuning="drop_d") == "x 3 5 x x x"

    v_d5 = get_power_chord_voicing("D5", tuning="drop_d")
    assert (v_d5.frets, v_d5.fingers) == ("0 0 0 x x x", "0 0 0 x x x")

    v_g5 = get_power_chord_voicing("G5", tuning="drop_d")
    assert (v_g5.frets, v_g5.fingers) == ("5 5 5 x x x", "1 1 1 x x x")

    v_c5 = get_power_chord_voicing("C5", tuning="drop_d")
    assert (v_c5.frets, v_c5.fingers) == ("x 3 5 x x x", "x 1 3 x x x")

    v_cs5 = get_power_chord_voicing("C#5", tuning="drop_d")
    assert (v_cs5.frets, v_cs5.fingers) == ("x 4 6 x x x", "x 1 3 x x x")

    segs = [
        ChordSegment(0.0, 2.0, 1, 1, "Cm", "C", 0.9),
        ChordSegment(2.0, 4.0, 1, 3, "Cmaj7", "C", 0.8),
        ChordSegment(4.0, 6.0, 2, 1, "Abmaj7", "Ab", 0.9),
    ]
    pc_segs = convert_segments_to_power_chords(segs)
    assert [s.chord for s in pc_segs] == ["C5", "Ab5"]
    assert pc_segs[0].end_sec == 4.0


def test_export_inline_chord_lyrics_preserves_timestamps_and_replaces_chords():
    raw_lrc = """AUTOR: Digo Reis
COMPOSITOR: Digo Reis
TOM: Cm
BPM: 87

[00:00.00][D9] [Bb] [G]

[00:29.28][D9]Sinto minha garganta ressecar
[00:32.72]Minha mãos estão f[Bb]rias, tão fria[G]s
"""
    detected = [
        ChordSegment(5.9, 11.6, 1, 1, "C5", "C", 0.9),
        ChordSegment(11.6, 14.5, 3, 1, "Ab5", "Ab", 0.9),
        ChordSegment(28.8, 34.5, 9, 1, "C5", "C", 0.95),
        ChordSegment(34.5, 37.4, 11, 1, "Ab5", "Ab", 0.92),
        ChordSegment(37.4, 40.2, 12, 1, "F5", "F", 0.94),
    ]
    exported = export_inline_chord_lyrics(raw_lrc, detected, key="Cm", bpm=83.4, total_duration_sec=45.0)
    assert "AUTOR: Digo Reis" in exported
    assert "TOM: Cm" in exported
    assert "BPM: 83" in exported
    assert "[00:00.00][C5] [Ab5]" in exported
    assert "[00:29.28][C5]Sinto minha garganta ressecar" in exported
    assert "[00:32.72]" in exported
    assert "[Ab5]" in exported
    assert "[F5]" in exported
    assert "[D9]" not in exported
    assert "[Bb]" not in exported
    assert "[G]" not in exported


def test_export_inline_repeats_chord_across_consecutive_lines():
    raw_lrc = """[02:11.91]Mas você distorce o que eu falo
[02:19.78]Não estou contra e nem a favor
[03:00.00]Não há segredo algum
[03:31.50]Só ouça o que eu digo
"""
    detected = [
        ChordSegment(131.0, 142.8, 1, 1, "G5", "G", 0.9),
        ChordSegment(142.8, 146.0, 2, 1, "Eb5", "Eb", 0.9),
        ChordSegment(180.0, 183.0, 3, 1, "Eb5", "Eb", 0.9),
        ChordSegment(183.0, 186.0, 4, 1, "C5", "C", 0.9),
        ChordSegment(188.0, 192.0, 5, 1, "G5", "G", 0.9),  # solo bem depois da frase 03:00.00
        ChordSegment(192.0, 195.0, 6, 1, "Eb5", "Eb", 0.9),
        ChordSegment(211.0, 215.0, 7, 1, "G5", "G", 0.9),
    ]
    exported = export_inline_chord_lyrics(raw_lrc, detected, key="Gm", bpm=76.0, total_duration_sec=220.0)
    lines = exported.splitlines()
    assert lines[0].startswith("[02:11.91][G5]")
    assert lines[1].startswith("[02:19.78][G5]")
    # Não deve espremer os acordes do solo (>6.5s depois) dentro de "Não há segredo algum"
    assert lines[2].count("[") == 3  # timestamp + Eb5 + C5
    assert lines[3].startswith("[03:31.50][G5]")


def test_boundary_chord_does_not_bleed_into_next_line():
    raw_lrc = """[01:05.91]Vou deixar você!
[01:11.12]Viver sua vida com razão
"""
    detected = [
        ChordSegment(62.39, 66.15, 1, 1, "G5", "G", 0.72),  # termina 0.24s após início da linha 1
        ChordSegment(66.15, 67.43, 2, 1, "A5", "A", 0.90),
        ChordSegment(67.43, 68.66, 3, 1, "C5", "C", 1.00),
        ChordSegment(68.66, 69.92, 4, 1, "F5", "F", 0.93),
        ChordSegment(71.17, 72.42, 5, 1, "A5", "A", 1.00),
    ]
    exported = export_inline_chord_lyrics(raw_lrc, detected, key="Am", bpm=96.0, total_duration_sec=80.0)
    first_line = exported.splitlines()[0]
    assert "[G5]" not in first_line
    assert "[A5]" in first_line and "[C5]" in first_line and "[F5]" in first_line







def test_export_chord_sheet_pdf_single_page(tmp_path: Path):
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from src.analysis.guitar_voicings import build_chord_voicings_summary
    from src.analysis.lyrics_sync import AlignedLyricLine
    from src.ui.pdf_exporter import export_chord_sheet_pdf, render_chord_sheet_preview
    from src.ui.pdf_preview_dialog import PdfPreviewDialog

    app = QApplication.instance() or QApplication([])
    assert app is not None

    lines = [
        AlignedLyricLine(
            i * 3.0,
            "G5          D5       E5" if i % 2 == 0 else "C5      A5      D5",
            f"Linha de exemplo {i + 1} da letra da musica",
        )
        for i in range(42)
    ]
    voicings = build_chord_voicings_summary(["G5", "D5", "E5", "C5", "A5"], tuning="drop_d")
    pdf_path = tmp_path / "cifra_teste.pdf"

    export_chord_sheet_pdf(
        output_path=str(pdf_path),
        title="Música de Teste",
        subtitle="Tom: G • BPM: 84 • Power Chords • Drop D",
        aligned_lines=lines,
        voicings=voicings,
    )

    data = pdf_path.read_bytes()
    assert data.startswith(b"%PDF-")
    assert len(data) > 2000

    img_auto, used_pt, _, fits_auto = render_chord_sheet_preview(
        title="Música de Teste",
        subtitle="Tom: G • BPM: 84 • Power Chords • Drop D",
        aligned_lines=lines,
        voicings=voicings,
    )
    assert not img_auto.isNull()
    assert fits_auto is True
    assert used_pt >= 4.0

    _, _, _, fits_huge = render_chord_sheet_preview(
        title="Música de Teste",
        subtitle="Tom: G • BPM: 84 • Power Chords • Drop D",
        aligned_lines=lines,
        voicings=voicings,
        font_pt=18.0,
        num_cols=1,
    )
    assert fits_huge is False

    dlg = PdfPreviewDialog(
        title="Música de Teste",
        subtitle="Tom: G • BPM: 84 • Power Chords • Drop D",
        default_pdf_name="teste.pdf",
        aligned_lines=lines,
        voicings=voicings,
    )
    assert dlg.spn_font.value() >= 4.0


def test_zeroed_timestamps_distribute_chords_across_song():
    raw_txt = """AUTOR: Digo Reis
TOM:
BPM:

[00:00.00] Eu já vivi muitos caminhos
[00:00.00] E me orgulho por onde andei

[00:00.00] Só se vive uma vez
[00:00.00] E o agora é o que temos
"""
    clean = parse_clean_lyrics(raw_txt)
    chords = [
        ChordSegment(0.0, 40.0, 1, 1, "C#5", "C#", 0.9),
        ChordSegment(40.0, 80.0, 10, 1, "B5", "B", 0.9),
        ChordSegment(80.0, 120.0, 20, 1, "A5", "A", 0.9),
    ]
    aligned = align_chords_to_lyrics(clean, chords, total_duration_sec=120.0)
    joined = "\n".join(a.chords_line for a in aligned)
    assert "C#5" in joined
    assert "B5" in joined
    assert "A5" in joined

    exported = export_inline_chord_lyrics(raw_txt, chords, key="F#", bpm=74.0, total_duration_sec=120.0)
    assert "[B5]" in exported
    assert "[A5]" in exported
