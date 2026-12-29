from typing import List

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget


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


def draw_chord_diagram(
    painter: QPainter,
    rect: QRect,
    chord_name: str,
    shape_str: str,
    fingers_str: str = "",
    light_theme: bool = False,
    pixel_fonts: bool = False,
) -> None:
    """Desenha um diagrama vetorial de violão de 6 cordas dentro de `rect`."""
    frets = _parse_shape(shape_str)
    fingers = _parse_shape(fingers_str) if fingers_str else [-1] * 6

    w = rect.width()
    h = rect.height()
    ox = rect.x()
    oy = rect.y()

    def _scaled_font(family: str, pt_base: float, bold: bool = False) -> QFont:
        f = QFont(family)
        f.setBold(bold)
        if pixel_fonts:
            px = max(6, int(round(pt_base * (150.0 / 72.0) * scale)))
            f.setPixelSize(px)
        else:
            f.setPointSizeF(max(5.5, pt_base * scale))
        return f

    if light_theme:
        bg_color = None
        title_color = QColor("#111827")
        muted_color = QColor("#6b7280")
        open_color = QColor("#111827")
        nut_color = QColor("#111827")
        grid_color = QColor("#6b7280")
        dot_fill = QColor("#111827")
        dot_border = QColor("#111827")
        finger_text_color = QColor("#ffffff")
        footer_color = QColor("#6b7280")
    else:
        bg_color = QColor("#18181b")
        title_color = QColor("#34d399")
        muted_color = QColor("#a1a1aa")
        open_color = QColor("#e4e4e7")
        nut_color = QColor("#e4e4e7")
        grid_color = QColor("#52525b")
        dot_fill = QColor("#f4f4f5")
        dot_border = QColor("#18181b")
        finger_text_color = QColor("#18181b")
        footer_color = QColor("#a1a1aa")

    if bg_color is not None:
        painter.fillRect(rect, bg_color)

    scale = min(w / 128.0, h / 174.0)

    # Nome do acorde no topo
    painter.setPen(title_color)
    painter.setFont(_scaled_font("Segoe UI", 11.0, bold=True))
    title_h = int(22 * scale)
    painter.drawText(ox, oy + int(4 * scale), w, title_h, Qt.AlignCenter, chord_name)

    positive_frets = [f for f in frets if f > 0]
    min_fret = min(positive_frets) if positive_frets else 1
    max_fret = max(positive_frets) if positive_frets else 1
    base_fret = 1 if max_fret <= 4 else min_fret

    grid_w = int(82 * scale)
    grid_h = int(100 * scale)
    grid_left = ox + (w - grid_w) // 2
    grid_top = oy + int(46 * scale)
    num_frets = 4
    string_dx = grid_w / 5.0
    fret_dy = grid_h / float(num_frets)

    # Marcadores '×' e '○' acima da pestana
    painter.setFont(_scaled_font("Segoe UI", 9.0, bold=True))
    xo_box = max(10, int(14 * scale))
    for s_idx, fret in enumerate(frets):
        x = int(grid_left + s_idx * string_dx)
        if fret < 0:
            painter.setPen(muted_color)
            painter.drawText(x - xo_box // 2, grid_top - int(19 * scale), xo_box, xo_box, Qt.AlignCenter, "×")
        elif fret == 0:
            painter.setPen(open_color)
            painter.drawText(x - xo_box // 2, grid_top - int(19 * scale), xo_box, xo_box, Qt.AlignCenter, "○")

    # Indicação da casa base se for > 1 (afastada da bolinha da 6ª corda)
    if base_fret > 1:
        painter.setPen(muted_color)
        painter.setFont(_scaled_font("Segoe UI", 8.0, bold=True))
        lbl_w = max(14, int(22 * scale))
        painter.drawText(
            grid_left - lbl_w - int(7 * scale),
            grid_top + int(2 * scale),
            lbl_w,
            int(18 * scale),
            Qt.AlignRight | Qt.AlignVCenter,
            f"{base_fret}ª",
        )

    # Pestana (nut) mais grossa se base_fret == 1
    painter.setPen(QPen(nut_color, max(1.0, (3.0 if base_fret == 1 else 1.2) * scale)))
    painter.drawLine(grid_left, grid_top, grid_left + grid_w, grid_top)

    # Trastes horizontais e 6 cordas verticais
    painter.setPen(QPen(grid_color, max(0.8, 1.2 * scale)))
    for f_idx in range(1, num_frets + 1):
        y = int(grid_top + f_idx * fret_dy)
        painter.drawLine(grid_left, y, grid_left + grid_w, y)

    for s_idx in range(6):
        x = int(grid_left + s_idx * string_dx)
        painter.drawLine(x, grid_top, x, grid_top + grid_h)

    # Bolinhas dos dedos (ou pestana única quando todas as cordas presas usam o mesmo dedo na mesma casa)
    pressed = [
        (s_idx, fret, fingers[s_idx])
        for s_idx, fret in enumerate(frets)
        if fret > 0
    ]
    is_single_barre = (
        len(pressed) >= 2
        and len({f for _, f, _ in pressed}) == 1
        and len({d for _, _, d in pressed}) == 1
        and pressed[0][2] > 0
    )

    radius = max(4, int(7 * scale))
    finger_font = _scaled_font("Segoe UI", 8.0, bold=True)

    if is_single_barre:
        fret = pressed[0][1]
        finger = pressed[0][2]
        rel_fret = fret - base_fret + 1
        if 1 <= rel_fret <= num_frets:
            x1 = int(grid_left + pressed[0][0] * string_dx)
            x2 = int(grid_left + pressed[-1][0] * string_dx)
            cy = int(grid_top + (rel_fret - 0.5) * fret_dy)
            painter.setBrush(dot_fill)
            painter.setPen(QPen(dot_border, max(0.8, 1.2 * scale)))
            painter.drawRoundedRect(
                x1 - radius, cy - radius, (x2 - x1) + radius * 2, radius * 2, radius, radius
            )
            painter.setPen(finger_text_color)
            painter.setFont(finger_font)
            painter.drawText(
                x1 - radius, cy - radius, (x2 - x1) + radius * 2, radius * 2, Qt.AlignCenter, str(finger)
            )
    else:
        for s_idx, fret, finger in pressed:
            rel_fret = fret - base_fret + 1
            if 1 <= rel_fret <= num_frets:
                cx = int(grid_left + s_idx * string_dx)
                cy = int(grid_top + (rel_fret - 0.5) * fret_dy)
                painter.setBrush(dot_fill)
                painter.setPen(QPen(dot_border, max(0.8, 1.2 * scale)))
                painter.drawEllipse(cx - radius, cy - radius, radius * 2, radius * 2)
                if finger > 0:
                    painter.setPen(finger_text_color)
                    painter.setFont(finger_font)
                    painter.drawText(
                        cx - radius, cy - radius, radius * 2, radius * 2, Qt.AlignCenter, str(finger)
                    )

    # Rodapé compacto com as casas por corda
    painter.setPen(footer_color)
    painter.setFont(_scaled_font("Consolas", 8.0))
    painter.drawText(ox, grid_top + grid_h + int(6 * scale), w, int(16 * scale), Qt.AlignCenter, shape_str)


class ChordDiagramWidget(QWidget):
    """Desenha um diagrama de violão de 6 cordas (estilo Cifra Club) para um acorde."""

    def __init__(self, chord_name: str, shape_str: str, fingers_str: str = "", parent=None) -> None:
        super().__init__(parent)
        self.chord_name = chord_name
        self.shape_str = shape_str
        self.fingers_str = fingers_str
        self.setFixedSize(128, 174)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        draw_chord_diagram(
            painter,
            self.rect(),
            self.chord_name,
            self.shape_str,
            self.fingers_str,
            light_theme=False,
        )
