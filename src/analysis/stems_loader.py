import os
import unicodedata
from pathlib import Path
from typing import Dict, List

import librosa
import numpy as np

from .models import StemAudio

SUPPORTED_EXTENSIONS = {".wav", ".mp3", ".flac", ".ogg", ".m4a", ".aac"}

ROLE_KEYWORDS = {
    "drums": ["bateria", "drum", "drums", "perc", "percussao"],
    "bass": ["baixo", "bass"],
    "acoustic": ["violao", "acoustic", "nylon", "steel"],
    "guitar": ["guitarra", "guitar", "gtr", "electric"],
    "keys": ["teclado", "keys", "keyboard", "piano", "synth", "orgao", "organ"],
    "vocals": ["voz", "vocal", "vocals", "lead", "cantor", "voice"],
}


def _normalize_name(name: str) -> str:
    nfkd = unicodedata.normalize("NFKD", name)
    ascii_str = "".join(c for c in nfkd if not unicodedata.combining(c))
    return ascii_str.lower()


def classify_stem_role(filename: str) -> str:
    """Classifica o papel musical do arquivo a partir do nome."""
    normalized = _normalize_name(Path(filename).stem)
    for role, keywords in ROLE_KEYWORDS.items():
        if any(kw in normalized for kw in keywords):
            return role
    return "other"


def load_stems(input_path: str, sr: int = 22050) -> Dict[str, StemAudio]:
    """Carrega um arquivo único ou todos os stems de uma pasta."""
    path = Path(input_path)
    if not path.exists():
        raise FileNotFoundError(f"Caminho não encontrado: {input_path}")

    files: List[Path] = []
    if path.is_file():
        files = [path]
    else:
        files = sorted(
            p for p in path.iterdir()
            if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS
        )

    if not files:
        raise ValueError(f"Nenhum arquivo de áudio suportado encontrado em: {input_path}")

    stems: Dict[str, StemAudio] = {}
    max_len = 0

    for file_path in files:
        role = "mix" if path.is_file() else classify_stem_role(file_path.name)
        samples, loaded_sr = librosa.load(str(file_path), sr=sr, mono=True)
        if role in stems:
            # Se houver mais de um arquivo do mesmo instrumento (ex: 2 guitarras), soma os sinais
            existing = stems[role]
            length = max(len(existing.samples), len(samples))
            merged = np.zeros(length, dtype=np.float32)
            merged[: len(existing.samples)] += existing.samples
            merged[: len(samples)] += samples
            existing.samples = merged
            existing.path = f"{existing.path}; {file_path}"
            existing.duration_sec = float(length / loaded_sr)
            max_len = max(max_len, length)
        else:
            stems[role] = StemAudio(
                role=role,
                path=str(file_path),
                samples=samples,
                sample_rate=loaded_sr,
                duration_sec=float(len(samples) / loaded_sr),
            )
            max_len = max(max_len, len(samples))

    # Alinha comprimentos com zero-padding no final para facilitar soma/cruzamento
    for stem in stems.values():
        if len(stem.samples) < max_len:
            padded = np.zeros(max_len, dtype=np.float32)
            padded[: len(stem.samples)] = stem.samples
            stem.samples = padded
            stem.duration_sec = float(max_len / stem.sample_rate)

    return stems


def build_harmonic_mix(stems: Dict[str, StemAudio]) -> np.ndarray:
    """Combina apenas os stems harmônicos (excluindo bateria e voz quando disponíveis)."""
    has_clean_harmonic = any(r in stems for r in ("acoustic", "keys"))
    weights = {
        "acoustic": 1.3,
        "keys": 1.3,
        "guitar": 0.7 if has_clean_harmonic else 1.0,
        "bass": 0.7,
        "other": 0.8,
        "mix": 1.0,
    }
    harmonic_roles = [r for r in stems if r in weights]
    if not harmonic_roles:
        harmonic_roles = list(stems.keys())

    first = stems[harmonic_roles[0]]
    mix = np.zeros_like(first.samples, dtype=np.float32)
    for role in harmonic_roles:
        w = weights.get(role, 0.5)
        mix += stems[role].samples * w

    peak = np.max(np.abs(mix))
    if peak > 0:
        mix = mix / peak
    return mix


def export_full_mix_wav(stems: Dict[str, StemAudio], output_wav_path: str) -> str:
    """Exporta a mixagem completa de todos os stems para reprodução sincronizada."""
    import soundfile as sf

    first = next(iter(stems.values()))
    mix = np.zeros_like(first.samples, dtype=np.float32)
    for stem in stems.values():
        mix += stem.samples

    peak = np.max(np.abs(mix))
    if peak > 0:
        mix = (mix / peak) * 0.92

    out = Path(output_wav_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(out), mix, first.sample_rate)
    return str(out)
