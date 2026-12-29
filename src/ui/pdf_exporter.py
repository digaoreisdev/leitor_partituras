import math
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPageSize, QPainter, QPdfWriter, QPen

from src.analysis.guitar_voicings import PowerChordVoicing
from src.analysis.lyrics_sync import AlignedLyricLine
from src.ui.chord_diagram import draw_chord_diagram

A4_150DPI_W = 1240
A4_150DPI_H = 1754


def _measure_lyrics_block(
    lines: List[AlignedLyricLine],
    font_pt: float,
    col_width: int,
    max_height: int,
    num_cols: int,
    painter: QPainter,
) -> Tuple[bool, bool, float]:
    """Retorna (cabe_altura, cabe_largura, altura_usada) para `font_pt` e `num_cols`."""
    font = QFont("Consolas")
    font.setPointSizeF(font_pt)
    fm = QFontMetrics(font, painter.device())
    line_h = fm.height()
    chord_gap = max(1, int(line_h * 0.1))
    pair_gap = max(2, int(line_h * 0.35))

    single_col_w = col_width if num_cols == 1 else (col_width - int(col_width * 0.05)) // 2

    def line_height(item: AlignedLyricLine) -> int:
        h = 0
        if item.chords_line.strip():
            h += line_h + chord_gap
        h += line_h + pair_gap
        return h

    def max_line_width(item: AlignedLyricLine) -> int:
        return max(fm.horizontalAdvance(item.chords_line), fm.horizontalAdvance(item.text_line))

    fits_width = all(max_line_width(it) <= single_col_w * 1.05 for it in lines)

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
    page_w: int,
    page_h: int,
    title: str,
    subtitle: str,
    aligned_lines: List[AlignedLyricLine],
    voicings: Dict[str, PowerChordVoicing],
    font_pt: Optional[float] = None,
    num_cols: Optional[int] = None,
) -> Tuple[float, int, bool]:
    """Desenha a folha A4 no `painter`. Retorna (fonte_usada, colunas_usadas, coube_em_1_pagina)."""
    painter.setRenderHint(QPainter.Antialiasing)
    painter.fillRect(0, 0, page_w, page_h, QColor("#ffffff"))

    margin_x = int(page_w * 0.055)
    margin_y = int(page_h * 0.045)
    content_w = page_w - 2 * margin_x
    y = margin_y

    # Faixa superior
    top_font = QFont("Segoe UI", 9, QFont.Bold)
    painter.setFont(top_font)
    painter.setPen(QColor("#d97706"))
    top_h = int(page_h * 0.022)
    painter.drawText(margin_x, y, content_w, top_h, Qt.AlignCenter, subtitle.upper())
    y += top_h + int(page_h * 0.006)

    painter.setPen(QPen(QColor("#d97706"), 2))
    painter.drawLine(margin_x, y, margin_x + content_w, y)
    y += int(page_h * 0.014)

    # Título da música
    title_font = QFont("Segoe UI", 18, QFont.Bold)
    painter.setFont(title_font)
    painter.setPen(QColor("#111827"))
    title_h = int(page_h * 0.036)
    painter.drawText(margin_x, y, content_w, title_h, Qt.AlignCenter, title.upper())
    y += title_h + int(page_h * 0.016)

    body_top = y
    body_h = page_h - margin_y - body_top

    has_diagrams = bool(voicings)
    if has_diagrams:
        lyrics_w = int(content_w * 0.64)
        diag_x = margin_x + lyrics_w + int(content_w * 0.03)
        diag_w = page_w - margin_x - diag_x
    else:
        lyrics_w = content_w
        diag_x = 0
        diag_w = 0

    chosen_cols = num_cols if num_cols in (1, 2) else 1
    chosen_pt = font_pt if font_pt is not None else 6.5
    fits_page = False

    if font_pt is None:
        # Auto-ajuste para caber em 1 única página com maior legibilidade possível
        col_candidates = [num_cols] if num_cols in (1, 2) else [1, 2]
        found = False
        for c_cand in col_candidates:
            pt_start = 28 if c_cand == 1 else 22
            pt_end = 15 if (c_cand == 1 and len(col_candidates) > 1) else 10
            for pt_step in range(pt_start, pt_end, -1):
                pt = pt_step * 0.5
                fits_h, fits_w, _ = _measure_lyrics_block(
                    aligned_lines, pt, lyrics_w, body_h, c_cand, painter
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
            # Fallback permitindo pequeno ajuste de largura
            for pt_step in range(15, 9, -1):
                pt = pt_step * 0.5
                fits_h, _, _ = _measure_lyrics_block(
                    aligned_lines, pt, lyrics_w, body_h, chosen_cols, painter
                )
                if fits_h:
                    chosen_pt = pt
                    fits_page = True
                    break
    else:
        fits_h, _, _ = _measure_lyrics_block(
            aligned_lines, chosen_pt, lyrics_w, body_h, chosen_cols, painter
        )
        fits_page = fits_h

    # Desenho das linhas de letra + cifras
    chord_font = QFont("Consolas")
    chord_font.setPointSizeF(chosen_pt)
    chord_font.setBold(True)

    lyric_font = QFont("Consolas")
    lyric_font.setPointSizeF(chosen_pt)

    fm = QFontMetrics(lyric_font, painter.device())
    line_h = fm.height()
    chord_gap = max(1, int(line_h * 0.1))
    pair_gap = max(2, int(line_h * 0.35))

    def draw_lyrics_column(items: List[AlignedLyricLine], col_x: int, col_w: int) -> None:
        cy = body_top
        for item in items:
            if cy + line_h > body_top + body_h:
                break
            if item.chords_line.strip():
                painter.setFont(chord_font)
                painter.setPen(QColor("#d97706"))
                painter.drawText(col_x, cy, col_w, line_h, Qt.AlignLeft | Qt.AlignVCenter, item.chords_line)
                cy += line_h + chord_gap
            if cy + line_h > body_top + body_h:
                break
            painter.setFont(lyric_font)
            painter.setPen(QColor("#111827"))
            painter.drawText(col_x, cy, col_w, line_h, Qt.AlignLeft | Qt.AlignVCenter, item.text_line)
            cy += line_h + pair_gap

    if chosen_cols == 1:
        draw_lyrics_column(aligned_lines, margin_x, lyrics_w)
    else:
        mid = (len(aligned_lines) + 1) // 2
        sub_gap = int(lyrics_w * 0.05)
        sub_w = (lyrics_w - sub_gap) // 2
        draw_lyrics_column(aligned_lines[:mid], margin_x, sub_w)
        draw_lyrics_column(aligned_lines[mid:], margin_x + sub_w + sub_gap, sub_w)

    # Desenho dos diagramas de violão à direita
    if has_diagrams:
        items = list(voicings.items())
        n_cards = len(items)
        cols = 2 if n_cards <= 10 else 3
        rows = math.ceil(n_cards / cols)
        h_gap = int(diag_w * 0.06)
        v_gap = int(body_h * 0.02)

        max_card_w = (diag_w - h_gap * (cols - 1)) // cols
        max_card_h = (body_h - v_gap * max(0, rows - 1)) // max(1, rows)

        card_w = min(max_card_w, int(max_card_h * (128.0 / 174.0)))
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
            )

    return chosen_pt, chosen_cols, fits_page


def render_chord_sheet_preview(
    title: str,
    subtitle: str,
    aligned_lines: List[AlignedLyricLine],
    voicings: Dict[str, PowerChordVoicing],
    font_pt: Optional[float] = None,
    num_cols: Optional[int] = None,
) -> Tuple[QImage, float, int, bool]:
    """Renderiza um preview em QImage idêntico ao PDF A4 (150 DPI)."""
    img = QImage(A4_150DPI_W, A4_150DPI_H, QImage.Format_ARGB32)
    dpm = int(150 / 0.0254)
    img.setDotsPerMeterX(dpm)
    img.setDotsPerMeterY(dpm)

    painter = QPainter(img)
    try:
        used_pt, used_cols, fits = render_chord_sheet_page(
            painter=painter,
            page_w=A4_150DPI_W,
            page_h=A4_150DPI_H,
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
    """Gera um PDF A4 em página única com letra cifrada à esquerda e diagramas ao lado."""
    writer = QPdfWriter(output_path)
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setResolution(150)

    painter = QPainter(writer)
    try:
        render_chord_sheet_page(
            painter=painter,
            page_w=writer.width(),
            page_h=writer.height(),
            title=title,
            subtitle=subtitle,
            aligned_lines=aligned_lines,
            voicings=voicings,
            font_pt=font_pt,
            num_cols=num_cols,
        )
    finally:
        painter.end()
