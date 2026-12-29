import math
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QMarginsF, QRect, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPageSize, QPainter, QPdfWriter, QPen

from src.analysis.guitar_voicings import PowerChordVoicing
from src.analysis.lyrics_sync import AlignedLyricLine
from src.ui.chord_diagram import draw_chord_diagram

LOGICAL_W = 1240
LOGICAL_H = 1754


def _pixel_font(family: str, pt_at_150dpi: float, bold: bool = False) -> QFont:
    """Cria fonte em pixels lógicos (150 DPI) para fidelidade absoluta entre Preview, PDF e Impressora."""
    f = QFont(family)
    f.setBold(bold)
    f.setPixelSize(max(6, int(round(pt_at_150dpi * (150.0 / 72.0)))))
    return f


def _measure_lyrics_block(
    lines: List[AlignedLyricLine],
    font_pt: float,
    col_width: int,
    max_height: int,
    num_cols: int,
) -> Tuple[bool, bool, float]:
    """Retorna (cabe_altura, cabe_largura, altura_usada) para `font_pt` e `num_cols`."""
    font = _pixel_font("Consolas", font_pt)
    fm = QFontMetrics(font)
    line_h = fm.height()
    chord_gap = max(1, int(line_h * 0.08))
    pair_gap = max(2, int(line_h * 0.30))

    sub_gap = int(col_width * 0.03)
    single_col_w = col_width if num_cols == 1 else (col_width - sub_gap) // 2

    def line_height(item: AlignedLyricLine) -> int:
        h = 0
        if item.chords_line.strip():
            h += line_h + chord_gap
        h += line_h + pair_gap
        return h

    def max_line_width(item: AlignedLyricLine) -> int:
        return max(fm.horizontalAdvance(item.chords_line), fm.horizontalAdvance(item.text_line))

    fits_width = all(max_line_width(it) <= single_col_w for it in lines)

    if num_cols == 1:
        total_h = sum(line_height(it) for it in lines)
        return total_h <= max_height, fits_width, float(total_h)

    mid = (len(lines) + 1) // 2
    h1 = sum(line_height(it) for it in lines[:mid])
    h2 = sum(line_height(it) for it in lines[mid:])
    max_h = max(h1, h2)
    return max_h <= max_height, fits_width, float(max_h)


def render_chord_sheet_page(
    painter: QPainter,
    device_w: int,
    device_h: int,
    title: str,
    subtitle: str,
    aligned_lines: List[AlignedLyricLine],
    voicings: Dict[str, PowerChordVoicing],
    font_pt: Optional[float] = None,
    num_cols: Optional[int] = None,
) -> Tuple[float, int, bool]:
    """Desenha a folha A4 no sistema lógico fixo (1240x1754) mapeado para `device_w x device_h`."""
    painter.save()
    try:
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setWindow(0, 0, LOGICAL_W, LOGICAL_H)
        painter.setViewport(0, 0, device_w, device_h)

        painter.fillRect(0, 0, LOGICAL_W, LOGICAL_H, QColor("#ffffff"))

        # Margem segura de impressão (~8mm em A4 150 DPI) nos 4 lados para não cortar na impressora
        pad_x = 48
        pad_y = 44
        content_w = LOGICAL_W - 2 * pad_x
        y = pad_y

        # Faixa superior
        painter.setFont(_pixel_font("Segoe UI", 8.5, bold=True))
        painter.setPen(QColor("#d97706"))
        top_h = 26
        painter.drawText(pad_x, y, content_w, top_h, Qt.AlignCenter, subtitle.upper())
        y += top_h + 4

        painter.setPen(QPen(QColor("#d97706"), 2))
        painter.drawLine(pad_x, y, pad_x + content_w, y)
        y += 10

        # Título da música
        painter.setFont(_pixel_font("Segoe UI", 16.0, bold=True))
        painter.setPen(QColor("#111827"))
        title_h = 44
        painter.drawText(pad_x, y, content_w, title_h, Qt.AlignCenter, title.upper())
        y += title_h + 12

        body_top = y
        body_h = LOGICAL_H - pad_y - body_top

        has_diagrams = bool(voicings)
        if has_diagrams:
            # Diagramas compactos (24% da largura) para dar mais espaço e legibilidade à letra
            n_cards = len(voicings)
            diag_ratio = 0.24 if n_cards <= 10 else 0.29
            lyrics_w = int(content_w * (1.0 - diag_ratio - 0.02))
            diag_x = pad_x + lyrics_w + int(content_w * 0.02)
            diag_w = LOGICAL_W - pad_x - diag_x
        else:
            lyrics_w = content_w
            diag_x = 0
            diag_w = 0

        chosen_cols = num_cols if num_cols in (1, 2) else 1
        chosen_pt = font_pt if font_pt is not None else 6.0
        fits_page = False

        if font_pt is None:
            col_candidates = [num_cols] if num_cols in (1, 2) else [1, 2]
            found = False
            for c_cand in col_candidates:
                pt_start = 32 if c_cand == 1 else 24  # 16.0pt / 12.0pt
                pt_end = 15 if (c_cand == 1 and len(col_candidates) > 1) else 9
                for pt_step in range(pt_start, pt_end, -1):
                    pt = pt_step * 0.5
                    fits_h, fits_w, _ = _measure_lyrics_block(
                        aligned_lines, pt, lyrics_w, body_h, c_cand
                    )
                    if fits_h and fits_w:
                        chosen_pt = pt
                        chosen_cols = c_cand
                        fits_page = True
                        found = True
                        break
                if found:
                    break

            if not found:
                # Tenta 1 coluna com fonte menor ainda para nunca cortar palavras na largura
                for pt_step in range(15, 7, -1):
                    pt = pt_step * 0.5
                    fits_h, fits_w, _ = _measure_lyrics_block(
                        aligned_lines, pt, lyrics_w, body_h, 1
                    )
                    if fits_h and fits_w:
                        chosen_pt = pt
                        chosen_cols = 1
                        fits_page = True
                        found = True
                        break

            if not found:
                chosen_cols = num_cols if num_cols in (1, 2) else 1
                chosen_pt = 5.5
                fits_h, fits_w, _ = _measure_lyrics_block(
                    aligned_lines, chosen_pt, lyrics_w, body_h, chosen_cols
                )
                fits_page = fits_h and fits_w
        else:
            fits_h, fits_w, _ = _measure_lyrics_block(
                aligned_lines, chosen_pt, lyrics_w, body_h, chosen_cols
            )
            fits_page = fits_h and fits_w

        # Desenho das linhas de letra + cifras (negrito forte nas cifras)
        chord_font = _pixel_font("Consolas", chosen_pt, bold=True)
        chord_font.setWeight(QFont.Weight.Black)
        lyric_font = _pixel_font("Consolas", chosen_pt, bold=False)

        fm = QFontMetrics(lyric_font)
        line_h = fm.height()
        chord_gap = max(1, int(line_h * 0.08))
        pair_gap = max(2, int(line_h * 0.30))

        def draw_lyrics_column(items: List[AlignedLyricLine], col_x: int, col_w: int) -> None:
            cy = body_top
            for item in items:
                if cy + line_h > body_top + body_h:
                    break
                if item.chords_line.strip():
                    painter.setFont(chord_font)
                    painter.setPen(QColor("#c2410c"))
                    painter.drawText(col_x, cy, col_w, line_h, Qt.AlignLeft | Qt.AlignVCenter, item.chords_line)
                    cy += line_h + chord_gap
                if cy + line_h > body_top + body_h:
                    break
                painter.setFont(lyric_font)
                painter.setPen(QColor("#111827"))
                painter.drawText(col_x, cy, col_w, line_h, Qt.AlignLeft | Qt.AlignVCenter, item.text_line)
                cy += line_h + pair_gap

        if chosen_cols == 1:
            draw_lyrics_column(aligned_lines, pad_x, lyrics_w)
        else:
            mid = (len(aligned_lines) + 1) // 2
            sub_gap = int(lyrics_w * 0.03)
            sub_w = (lyrics_w - sub_gap) // 2
            draw_lyrics_column(aligned_lines[:mid], pad_x, sub_w)
            draw_lyrics_column(aligned_lines[mid:], pad_x + sub_w + sub_gap, sub_w)

        # Desenho dos diagramas de violão à direita
        if has_diagrams:
            items = list(voicings.items())
            n_cards = len(items)
            cols = 2 if n_cards <= 10 else 3
            rows = math.ceil(n_cards / cols)
            h_gap = int(diag_w * 0.04)
            v_gap = int(body_h * 0.015)

            max_card_w = (diag_w - h_gap * (cols - 1)) // cols
            max_card_h = (body_h - v_gap * max(0, rows - 1)) // max(1, rows)

            card_w = min(max_card_w, 132, int(max_card_h * (128.0 / 174.0)))
            card_h = int(card_w * (174.0 / 128.0))

            grid_total_w = cols * card_w + (cols - 1) * h_gap
            start_x = diag_x + max(0, (diag_w - grid_total_w) // 2)

            for idx, (chord_name, voicing) in enumerate(items):
                r = idx // cols
                c = idx % cols
                cx = start_x + c * (card_w + h_gap)
                cy = body_top + r * (card_h + v_gap)
                draw_chord_diagram(
                    painter,
                    QRect(cx, cy, card_w, card_h),
                    chord_name,
                    voicing.frets,
                    voicing.fingers,
                    light_theme=True,
                    pixel_fonts=True,
                )

        return chosen_pt, chosen_cols, fits_page
    finally:
        painter.restore()


def render_chord_sheet_preview(
    title: str,
    subtitle: str,
    aligned_lines: List[AlignedLyricLine],
    voicings: Dict[str, PowerChordVoicing],
    font_pt: Optional[float] = None,
    num_cols: Optional[int] = None,
) -> Tuple[QImage, float, int, bool]:
    """Renderiza um preview em QImage idêntico ao PDF A4 (1240x1754)."""
    img = QImage(LOGICAL_W, LOGICAL_H, QImage.Format_ARGB32)
    painter = QPainter(img)
    try:
        used_pt, used_cols, fits = render_chord_sheet_page(
            painter=painter,
            device_w=LOGICAL_W,
            device_h=LOGICAL_H,
            title=title,
            subtitle=subtitle,
            aligned_lines=aligned_lines,
            voicings=voicings,
            font_pt=font_pt,
            num_cols=num_cols,
        )
    finally:
        painter.end()

    return img, used_pt, used_cols, fits


def export_chord_sheet_pdf(
    output_path: str,
    title: str,
    subtitle: str,
    aligned_lines: List[AlignedLyricLine],
    voicings: Dict[str, PowerChordVoicing],
    font_pt: Optional[float] = None,
    num_cols: Optional[int] = None,
) -> None:
    """Gera um PDF A4 sem margens, 100% fiel ao preview."""
    writer = QPdfWriter(output_path)
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setPageMargins(QMarginsF(0, 0, 0, 0))
    writer.setResolution(150)

    painter = QPainter(writer)
    try:
        render_chord_sheet_page(
            painter=painter,
            device_w=writer.width(),
            device_h=writer.height(),
            title=title,
            subtitle=subtitle,
            aligned_lines=aligned_lines,
            voicings=voicings,
            font_pt=font_pt,
            num_cols=num_cols,
        )
    finally:
        painter.end()
