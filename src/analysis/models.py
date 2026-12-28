from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass
class StemAudio:
    """Representa uma faixa de áudio carregada e classificada por instrumento."""

    role: str
    path: str
    samples: "object"  # np.ndarray
    sample_rate: int
    duration_sec: float


@dataclass
class ChordSegment:
    """Representa um acorde detectado em um intervalo de tempo e compasso."""

    start_sec: float
    end_sec: float
    bar: int
    beat: int
    chord: str
    bass_note: Optional[str]
    confidence: float


@dataclass
class KeyEstimation:
    """Resultado da estimativa de tonalidade."""

    key: str
    mode: str
    confidence: float
    relative_key: str


@dataclass
class AnalysisResult:
    """Resultado completo da análise musical de uma música."""

    source_path: str
    stems_used: Dict[str, str]
    duration_sec: float
    bpm: float
    time_signature: str
    key_estimation: KeyEstimation
    unique_chords: List[str] = field(default_factory=list)
    chords: List[ChordSegment] = field(default_factory=list)
