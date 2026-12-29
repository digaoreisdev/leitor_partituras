from dataclasses import dataclass
from typing import Dict, List

from .key_detection import PITCH_CLASSES
from .models import ChordSegment

# Afinação Drop D (da 6ª corda para a 1ª): D2, A2, D3, G3, B3, E4
# Classes de altura das cordas soltas: D=2, A=9, D=2, G=7, B=11, E=4
DROP_D_OPEN_PCS = [2, 9, 2, 7, 11, 4]
STANDARD_OPEN_PCS = [4, 9, 2, 7, 11, 4]


@dataclass(frozen=True)
class PowerChordVoicing:
    """Representa um power chord com posição de casas e dedilhado (6ª -> 1ª corda)."""

    chord: str
    frets: str
    fingers: str


def to_power_chord_name(chord: str) -> str:
    """Converte qualquer acorde (ex: Cm, Abmaj7, G/B) para sua forma de power chord (ex: C5, Ab5, G5)."""
    base = chord.split("/")[0].strip()
    if len(base) >= 2 and base[1] in ("#", "b"):
        root = base[:2]
    else:
        root = base[:1]
    return f"{root}5" if root else chord


def convert_segments_to_power_chords(segments: List[ChordSegment]) -> List[ChordSegment]:
    """Converte uma sequência de segmentos para power chords e agrupa repetições consecutivas."""
    converted: List[ChordSegment] = []
    for seg in segments:
        pc_chord = to_power_chord_name(seg.chord)
        if converted and converted[-1].chord == pc_chord:
            converted[-1].end_sec = seg.end_sec
            converted[-1].confidence = round((converted[-1].confidence + seg.confidence) / 2.0, 3)
        else:
            converted.append(
                ChordSegment(
                    start_sec=seg.start_sec,
                    end_sec=seg.end_sec,
                    bar=seg.bar,
                    beat=seg.beat,
                    chord=pc_chord,
                    bass_note=seg.bass_note,
                    confidence=seg.confidence,
                )
            )
    return converted


def get_power_chord_voicing(chord: str, tuning: str = "drop_d") -> PowerChordVoicing:
    """Retorna casas e dedos em 6 cordas (6ª->1ª) para o power chord na afinação escolhida."""
    base = chord.split("/")[0].strip()
    root_name = base[:2] if len(base) >= 2 and base[1] in ("#", "b") else base[:1]
    if root_name not in PITCH_CLASSES:
        return PowerChordVoicing(chord=chord, frets="x x x x x x", fingers="x x x x x x")

    root_pc = PITCH_CLASSES.index(root_name)

    if tuning == "drop_d":
        # Em Drop D clássico, até a casa 9 na 6ª corda usa-se pestana de 1 dedo (indicador).
        # Para notas na 5ª (A) e 4ª (D) cordas (C5, C#5), usa-se shape de 2 dedos (indicador + anelar).
        fret_6 = (root_pc - DROP_D_OPEN_PCS[0]) % 12
        fret_5 = (root_pc - DROP_D_OPEN_PCS[1]) % 12
        if fret_6 == 0:
            return PowerChordVoicing(chord=chord, frets="0 0 0 x x x", fingers="0 0 0 x x x")
        if fret_6 <= 9:
            return PowerChordVoicing(
                chord=chord,
                frets=f"{fret_6} {fret_6} {fret_6} x x x",
                fingers="1 1 1 x x x",
            )
        if fret_5 == 0:
            return PowerChordVoicing(chord=chord, frets="x 0 2 x x x", fingers="x 0 1 x x x")
        return PowerChordVoicing(
            chord=chord,
            frets=f"x {fret_5} {fret_5 + 2} x x x",
            fingers="x 1 3 x x x",
        )

    # Afinação padrão E A D G B E
    fret_6 = (root_pc - STANDARD_OPEN_PCS[0]) % 12
    fret_5 = (root_pc - STANDARD_OPEN_PCS[1]) % 12
    if fret_6 == 0:
        return PowerChordVoicing(chord=chord, frets="0 2 2 x x x", fingers="0 1 2 x x x")
    if fret_6 <= 5:
        return PowerChordVoicing(
            chord=chord,
            frets=f"{fret_6} {fret_6 + 2} {fret_6 + 2} x x x",
            fingers="1 3 4 x x x",
        )
    if fret_5 == 0:
        return PowerChordVoicing(chord=chord, frets="x 0 2 2 x x", fingers="x 0 1 2 x x")
    return PowerChordVoicing(
        chord=chord,
        frets=f"x {fret_5} {fret_5 + 2} {fret_5 + 2} x x",
        fingers="x 1 3 4 x x",
    )


def get_power_chord_diagram(chord: str, tuning: str = "drop_d") -> str:
    """Retorna a tablatura/forma em 6 cordas (6ª->1ª) para o power chord na afinação escolhida."""
    return get_power_chord_voicing(chord, tuning=tuning).frets


def build_chord_voicings_summary(chords: List[str], tuning: str = "drop_d") -> Dict[str, PowerChordVoicing]:
    """Gera o dicionário de voicings (casas + dedos) para todos os power chords usados."""
    return {chord: get_power_chord_voicing(chord, tuning=tuning) for chord in chords}


def build_chord_diagrams_summary(chords: List[str], tuning: str = "drop_d") -> Dict[str, str]:
    """Gera o dicionário de formas de acordes para todos os power chords usados."""
    return {chord: get_power_chord_diagram(chord, tuning=tuning) for chord in chords}
