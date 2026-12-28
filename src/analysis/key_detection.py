from typing import Tuple

import librosa
import numpy as np

from .models import KeyEstimation

PITCH_CLASSES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]

# Perfis tonais de Krumhansl-Schmuckler
MAJOR_PROFILE = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR_PROFILE = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


def _corr(a: np.ndarray, b: np.ndarray) -> float:
    a_c = a - np.mean(a)
    b_c = b - np.mean(b)
    denom = np.linalg.norm(a_c) * np.linalg.norm(b_c)
    if denom == 0:
        return 0.0
    return float(np.dot(a_c, b_c) / denom)


def detect_key(harmonic_samples: np.ndarray, sr: int) -> KeyEstimation:
    """Estima a tonalidade principal da música usando chroma CENS, Krumhansl-Schmuckler e graus modais."""
    chroma = librosa.feature.chroma_cens(y=harmonic_samples, sr=sr)
    chroma_mean = np.mean(chroma, axis=1)

    best_score = -1.0
    best_root = 0
    best_mode = "major"

    for root in range(12):
        maj_rot = np.roll(MAJOR_PROFILE, root)
        min_rot = np.roll(MINOR_PROFILE, root)

        # Energia dos graus característicos (3ª, 6ª e 7ª) para desempatar modo maior vs menor em power chords
        maj_modal = float(chroma_mean[(root + 4) % 12] + chroma_mean[(root + 9) % 12] + chroma_mean[(root + 11) % 12])
        min_modal = float(chroma_mean[(root + 3) % 12] + chroma_mean[(root + 8) % 12] + chroma_mean[(root + 10) % 12])

        maj_score = _corr(chroma_mean, maj_rot) + 0.12 * (maj_modal - min_modal)
        if maj_score > best_score:
            best_score = maj_score
            best_root = root
            best_mode = "major"

        min_score = _corr(chroma_mean, min_rot) + 0.12 * (min_modal - maj_modal)
        if min_score > best_score:
            best_score = min_score
            best_root = root
            best_mode = "minor"

    key_name = PITCH_CLASSES[best_root]
    if best_mode == "minor":
        key_label = f"{key_name}m"
        rel_root = (best_root + 3) % 12
        rel_label = PITCH_CLASSES[rel_root]
    else:
        key_label = key_name
        rel_root = (best_root + 9) % 12
        rel_label = f"{PITCH_CLASSES[rel_root]}m"

    confidence = max(0.0, min(1.0, (best_score + 1.0) / 2.0))
    return KeyEstimation(
        key=key_label,
        mode=best_mode,
        confidence=round(confidence, 3),
        relative_key=rel_label,
    )
