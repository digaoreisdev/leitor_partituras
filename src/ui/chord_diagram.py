from typing import List

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget


class ChordDiagramWidget(QWidget):
    """Desenha um diagrama de violão de 6 cordas (estilo Cifra Club) para um acorde."""

    def __init__(self, chord_name: str, shape_str: str, parent=None) -> None:
        super().__init__(parent)
        self.chord_name = chord_name
        self.frets = self._parse_shape(shape_str)
        self.setFixedSize(128, 165)

    @staticmethod
    def _parse_shape(shape_str: str) -> List[int]:
        # -1 = abafada (x), 0 = solta, >0 = casa
        result: List[int] = []
        for token in shape_str.split():
            if token.lower() == "x":
                result.append(-1)
            else:
                try:
                    result.append(int(token))
                except ValueError:
                    result.append(-1)
        while len(result) < 6:
            result.append(-1)
        return result[:6]

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        # Fundo sutil do card
        painter.fillRect(self.rect(), QColor("#18181b"))

        # Nome do acorde no topo
        painter.setPen(QColor("#34d399"))
        painter.setFont(QFont("Segoe UI", 11, QFont.Bold))
        painter.drawText(0, 4, self.width(), 22, Qt.AlignCenter, self.chord_name)

        # Calcula casa inicial (pestana/região)
        positive_frets = [f for f in self.frets if f > 0]
        min_fret = min(positive_frets) if positive_frets else 1
        max_fret = max(positive_frets) if positive_frets else 1
        base_fret = 1 if max_fret <= 4 else min_fret

        grid_left = 24
        grid_top = 46
        grid_w = 82
        grid_h = 100
        num_frets = 4
        string_dx = grid_w / 5.0
        fret_dy = grid_h / float(num_frets)

        # Marcadores 'x' e 'o' acima da pestana
        painter.setFont(QFont("Segoe UI", 9, QFont.Bold))
        for s_idx, fret in enumerate(self.frets):
            x = int(grid_left + s_idx * string_dx)
            if fret < 0:
                painter.setPen(QColor("#a1a1aa"))
                painter.drawText(x - 6, grid_top - 20, 12, 16, Qt.AlignCenter, "×")
            elif fret == 0:
                painter.setPen(QColor("#e4e4e7"))
                painter.drawText(x - 6, grid_top - 20, 12, 16, Qt.AlignCenter, "○")

        # Indicação da casa base se for > 1
        if base_fret > 1:
            painter.setPen(QColor("#a1a1aa"))
            painter.setFont(QFont("Segoe UI", 8, QFont.Bold))
            painter.drawText(2, grid_top + 4, 20, 18, Qt.AlignCenter, f"{base_fret}ª")

        # Pestana (nut) mais grossa se base_fret == 1
        painter.setPen(QPen(QColor("#e4e4e7"), 3 if base_fret == 1 else 1.2))
        painter.drawLine(grid_left, grid_top, grid_left + grid_w, grid_top)

        # Trastes horizontais
        painter.setPen(QPen(QColor("#52525b"), 1.2))
        for f_idx in range(1, num_frets + 1):
            y = int(grid_top + f_idx * fret_dy)
            painter.drawLine(grid_left, y, grid_left + grid_w, y)

        # 6 cordas verticais
        for s_idx in range(6):
            x = int(grid_left + s_idx * string_dx)
            painter.drawLine(x, grid_top, x, grid_top + grid_h)

        # Bolinhas dos dedos
        painter.setBrush(QColor("#f4f4f5"))
        painter.setPen(QPen(QColor("#18181b"), 1.2))
        radius = 6
        for s_idx, fret in enumerate(self.frets):
            if fret > 0:
                rel_fret = fret - base_fret + 1
                if 1 <= rel_fret <= num_frets:
                    cx = int(grid_left + s_idx * string_dx)
                    cy = int(grid_top + (rel_fret - 0.5) * fret_dy)
                    painter.drawEllipse(cx - radius, cy - radius, radius * 2, radius * 2)
