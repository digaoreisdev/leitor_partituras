from pathlib import Path
from typing import Dict, List, Optional

from PySide6.QtCore import QMarginsF, Qt
from PySide6.QtGui import QPageSize, QPainter, QPixmap
from PySide6.QtPrintSupport import QPrintDialog, QPrinter
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
)

from src.analysis.guitar_voicings import PowerChordVoicing
from src.analysis.lyrics_sync import AlignedLyricLine
from src.ui.pdf_exporter import (
    export_chord_sheet_pdf,
    render_chord_sheet_page,
    render_chord_sheet_preview,
)


class PdfPreviewDialog(QDialog):
    """Preview da cifra A4 com ajuste de tamanho de fonte, colunas, impressão e PDF."""

    def __init__(
        self,
        title: str,
        subtitle: str,
        default_pdf_name: str,
        aligned_lines: List[AlignedLyricLine],
        voicings: Dict[str, PowerChordVoicing],
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Preview de Impressão / PDF (Página Única A4)")
        self.resize(960, 860)

        self._title = title
        self._subtitle = subtitle
        self._default_pdf_name = default_pdf_name
        self._aligned_lines = aligned_lines
        self._voicings = voicings
        self._auto_font = True
        self._updating_controls = False

        self._build_ui()
        self._render_preview()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)

        toolbar = QHBoxLayout()

        lbl_font = QLabel("Fonte:")
        self.btn_font_dec = QPushButton("A-")
        self.btn_font_dec.setFixedWidth(36)
        self.btn_font_dec.clicked.connect(lambda: self._step_font(-0.5))

        self.spn_font = QDoubleSpinBox()
        self.spn_font.setRange(4.0, 18.0)
        self.spn_font.setSingleStep(0.5)
        self.spn_font.setDecimals(1)
        self.spn_font.setSuffix(" pt")
        self.spn_font.valueChanged.connect(self._on_manual_font_changed)

        self.btn_font_inc = QPushButton("A+")
        self.btn_font_inc.setFixedWidth(36)
        self.btn_font_inc.clicked.connect(lambda: self._step_font(0.5))

        self.btn_auto = QPushButton("Auto (1 Página)")
        self.btn_auto.clicked.connect(self._reset_auto)

        self.cmb_cols = QComboBox()
        self.cmb_cols.addItem("Colunas: Auto", None)
        self.cmb_cols.addItem("1 Coluna", 1)
        self.cmb_cols.addItem("2 Colunas", 2)
        self.cmb_cols.currentIndexChanged.connect(self._render_preview)

        self.lbl_fit = QLabel("")
        self.lbl_fit.setStyleSheet("font-weight: 600;")

        self.btn_print = QPushButton("Imprimir...")
        self.btn_print.clicked.connect(self._on_print)

        self.btn_save = QPushButton("Salvar PDF...")
        self.btn_save.setObjectName("PrimaryBtn")
        self.btn_save.clicked.connect(self._on_save_pdf)

        toolbar.addWidget(lbl_font)
        toolbar.addWidget(self.btn_font_dec)
        toolbar.addWidget(self.spn_font)
        toolbar.addWidget(self.btn_font_inc)
        toolbar.addWidget(self.btn_auto)
        toolbar.addWidget(self.cmb_cols)
        toolbar.addSpacing(8)
        toolbar.addWidget(self.lbl_fit)
        toolbar.addStretch()
        toolbar.addWidget(self.btn_print)
        toolbar.addWidget(self.btn_save)
        root.addLayout(toolbar)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setAlignment(Qt.AlignCenter)

        self.preview_lbl = QLabel()
        self.preview_lbl.setAlignment(Qt.AlignCenter)
        self.preview_lbl.setStyleSheet("background-color: #27272a; padding: 14px;")
        self.scroll.setWidget(self.preview_lbl)
        root.addWidget(self.scroll, 1)

    def _step_font(self, delta: float) -> None:
        self._auto_font = False
        self.spn_font.setValue(max(4.0, min(18.0, self.spn_font.value() + delta)))

    def _on_manual_font_changed(self, _val: float) -> None:
        if self._updating_controls:
            return
        self._auto_font = False
        self._render_preview()

    def _reset_auto(self) -> None:
        self._auto_font = True
        self._render_preview()

    def _current_params(self):
        font_pt = None if self._auto_font else float(self.spn_font.value())
        num_cols = self.cmb_cols.currentData()
        return font_pt, num_cols

    def _render_preview(self) -> None:
        font_pt, num_cols = self._current_params()
        img, used_pt, used_cols, fits = render_chord_sheet_preview(
            title=self._title,
            subtitle=self._subtitle,
            aligned_lines=self._aligned_lines,
            voicings=self._voicings,
            font_pt=font_pt,
            num_cols=num_cols,
        )

        self._updating_controls = True
        self.spn_font.setValue(used_pt)
        self._updating_controls = False

        if fits:
            self.lbl_fit.setText(f"✓ Cabe em 1 página ({used_cols} col)")
            self.lbl_fit.setStyleSheet("color: #34d399; font-weight: 600;")
        else:
            self.lbl_fit.setText("⚠ Não coube / cortou texto (reduza a fonte ou use 1 coluna)")
            self.lbl_fit.setStyleSheet("color: #f59e0b; font-weight: 600;")

        pix = QPixmap.fromImage(img).scaledToWidth(760, Qt.SmoothTransformation)
        self.preview_lbl.setPixmap(pix)

    def _on_save_pdf(self) -> None:
        save_path, _ = QFileDialog.getSaveFileName(
            self,
            "Salvar Cifra em PDF",
            str(Path("output") / self._default_pdf_name),
            "PDF (*.pdf)",
        )
        if not save_path:
            return

        Path(save_path).parent.mkdir(parents=True, exist_ok=True)
        font_pt, num_cols = self._current_params()
        export_chord_sheet_pdf(
            output_path=save_path,
            title=self._title,
            subtitle=self._subtitle,
            aligned_lines=self._aligned_lines,
            voicings=self._voicings,
            font_pt=font_pt,
            num_cols=num_cols,
        )
        self.accept()

    def _on_print(self) -> None:
        printer = QPrinter(QPrinter.HighResolution)
        printer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
        printer.setFullPage(True)
        printer.setPageMargins(QMarginsF(0, 0, 0, 0))
        dlg = QPrintDialog(printer, self)
        if dlg.exec() != QDialog.Accepted:
            return

        font_pt, num_cols = self._current_params()
        painter = QPainter(printer)
        try:
            rect = printer.pageRect(QPrinter.DevicePixel)
            render_chord_sheet_page(
                painter=painter,
                device_w=int(rect.width()),
                device_h=int(rect.height()),
                title=self._title,
                subtitle=self._subtitle,
                aligned_lines=self._aligned_lines,
                voicings=self._voicings,
                font_pt=font_pt,
                num_cols=num_cols,
            )
        finally:
            painter.end()
