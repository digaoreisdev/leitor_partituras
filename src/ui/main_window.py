from pathlib import Path
from typing import Dict, List, Optional

from PySide6.QtCore import Qt, QThread, QUrl, Signal
from PySide6.QtGui import QFont
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from src.analysis.engine import analyze_audio
from src.analysis.guitar_voicings import (
    build_chord_voicings_summary,
    convert_segments_to_power_chords,
)
from src.analysis.lyrics_sync import (
    AlignedLyricLine,
    align_chords_to_lyrics,
    export_inline_chord_lyrics,
    parse_clean_lyrics,
)
from src.analysis.models import AnalysisResult, ChordSegment
from src.analysis.stems_loader import export_full_mix_wav, load_stems
from src.ui.chord_diagram import ChordDiagramWidget
from src.ui.pdf_preview_dialog import PdfPreviewDialog


def _fmt_time(sec: float) -> str:
    m = int(max(0.0, sec) // 60)
    s = int(max(0.0, sec) % 60)
    return f"{m:02d}:{s:02d}"


class AnalysisWorker(QThread):
    """Executa a análise musical e gera o áudio mixado em segundo plano."""

    finished_ok = Signal(object, str)
    failed = Signal(str)

    def __init__(self, input_path: str) -> None:
        super().__init__()
        self.input_path = input_path

    def run(self) -> None:
        try:
            result = analyze_audio(self.input_path, beats_per_bar=4, step_beats=2)
            stems = load_stems(self.input_path, sr=22050)
            mix_path = export_full_mix_wav(stems, "output/playback_mix.wav")
            self.finished_ok.emit(result, mix_path)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))


class LyricRowWidget(QFrame):
    """Bloco visual de uma linha da cifra (acordes acima da letra)."""

    clicked = Signal(float)

    def __init__(self, item: AlignedLyricLine, parent=None) -> None:
        super().__init__(parent)
        self.time_sec = item.time_sec
        self._active = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 6, 12, 6)
        layout.setSpacing(2)

        mono = QFont("Consolas", 12)
        if item.chords_line:
            lbl_chords = QLabel(item.chords_line)
            lbl_chords.setFont(QFont("Consolas", 12, QFont.Bold))
            lbl_chords.setStyleSheet("color: #34d399; background: transparent;")
            layout.addWidget(lbl_chords)

        lbl_text = QLabel(item.text_line if item.text_line else " ")
        lbl_text.setFont(mono)
        lbl_text.setStyleSheet("color: #f4f4f5; background: transparent;")
        layout.addWidget(lbl_text)

        self.set_active(False)

    def set_active(self, active: bool) -> None:
        if self._active == active and self.styleSheet():
            return
        self._active = active
        if active:
            self.setStyleSheet(
                "QFrame { background-color: #1f2937; border-left: 3px solid #34d399; border-radius: 6px; }"
            )
        else:
            self.setStyleSheet(
                "QFrame { background-color: transparent; border-left: 3px solid transparent; border-radius: 6px; }"
            )

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if self.time_sec is not None:
            self.clicked.emit(self.time_sec)
        super().mousePressEvent(event)


class MainWindow(QMainWindow):
    """Janela principal do Leitor de Partituras e Cifras (Fase 1)."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Leitor de Cifras & Partituras — Análise Local")
        self.resize(1180, 800)

        self._result: Optional[AnalysisResult] = None
        self._display_chords: List[ChordSegment] = []
        self._aligned_lines: List[AlignedLyricLine] = []
        self._row_widgets: List[LyricRowWidget] = []
        self._worker: Optional[AnalysisWorker] = None
        self._seeking = False

        self.player = QMediaPlayer(self)
        self.audio_output = QAudioOutput(self)
        self.audio_output.setVolume(0.85)
        self.player.setAudioOutput(self.audio_output)

        self.player.positionChanged.connect(self._on_position_changed)
        self.player.durationChanged.connect(self._on_duration_changed)

        self._build_ui()
        self._apply_theme()

    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        main_layout = QVBoxLayout(root)
        main_layout.setContentsMargins(16, 16, 16, 16)
        main_layout.setSpacing(12)

        # 1. Barra de importação e configurações
        top_card = QFrame()
        top_card.setObjectName("Card")
        top_layout = QVBoxLayout(top_card)
        top_layout.setSpacing(8)

        row1 = QHBoxLayout()
        self.txt_audio = QLineEdit()
        self.txt_audio.setPlaceholderText("Pasta com os stems (ou arquivo .wav/.mp3)...")
        btn_audio = QPushButton("Pasta de Stems")
        btn_audio.clicked.connect(self._pick_stems_folder)
        btn_audio_file = QPushButton("Arquivo Áudio")
        btn_audio_file.clicked.connect(self._pick_audio_file)

        self.txt_lyrics = QLineEdit()
        self.txt_lyrics.setPlaceholderText("Opcional: arquivo de letra (.lrc / .txt)...")
        btn_lyrics = QPushButton("Letra (.lrc/.txt)")
        btn_lyrics.clicked.connect(self._pick_lyrics_file)

        row1.addWidget(self.txt_audio, 3)
        row1.addWidget(btn_audio)
        row1.addWidget(btn_audio_file)
        row1.addWidget(self.txt_lyrics, 2)
        row1.addWidget(btn_lyrics)

        row2 = QHBoxLayout()
        self.chk_power_chords = QCheckBox("Modo Power Chords (X5)")
        self.chk_power_chords.setChecked(True)
        self.chk_power_chords.stateChanged.connect(self._refresh_display)

        self.cmb_tuning = QComboBox()
        self.cmb_tuning.addItem("Afinação: Drop D (D A D G B E)", "drop_d")
        self.cmb_tuning.addItem("Afinação: Padrão (E A D G B E)", "standard")
        self.cmb_tuning.currentIndexChanged.connect(self._refresh_display)

        self.btn_analyze = QPushButton("Analisar Música")
        self.btn_analyze.setObjectName("PrimaryBtn")
        self.btn_analyze.clicked.connect(self._start_analysis)

        self.btn_export = QPushButton("Exportar Letra Cifrada")
        self.btn_export.setEnabled(False)
        self.btn_export.clicked.connect(self._export_chord_lyrics)

        self.btn_export_pdf = QPushButton("Imprimir / PDF")
        self.btn_export_pdf.setEnabled(False)
        self.btn_export_pdf.clicked.connect(self._export_pdf)

        self.btn_clear = QPushButton("Limpar")
        self.btn_clear.clicked.connect(lambda: self._clear_analysis_view(clear_inputs=True))

        self.lbl_status = QLabel("Pronto para analisar.")
        self.lbl_status.setStyleSheet("color: #a1a1aa;")

        row2.addWidget(self.chk_power_chords)
        row2.addWidget(self.cmb_tuning)
        row2.addStretch()
        row2.addWidget(self.lbl_status)
        row2.addWidget(self.btn_clear)
        row2.addWidget(self.btn_export)
        row2.addWidget(self.btn_export_pdf)
        row2.addWidget(self.btn_analyze)

        top_layout.addLayout(row1)
        top_layout.addLayout(row2)
        main_layout.addWidget(top_card)

        # 2. Resumo musical (Tom, BPM, Compasso, Acorde Atual)
        meta_layout = QHBoxLayout()
        self.lbl_key = self._make_stat_card("Tom", "—")
        self.lbl_bpm = self._make_stat_card("BPM", "—")
        self.lbl_meter = self._make_stat_card("Compasso", "—")
        self.lbl_live_chord = self._make_stat_card("Acorde Atual", "—", accent=True)
        meta_layout.addWidget(self.lbl_key["card"])
        meta_layout.addWidget(self.lbl_bpm["card"])
        meta_layout.addWidget(self.lbl_meter["card"])
        meta_layout.addWidget(self.lbl_live_chord["card"])
        main_layout.addLayout(meta_layout)

        # 3. Área central: Cifra sincronizada + Diagramas de violão
        body_layout = QHBoxLayout()

        # Cifra scrollável
        self.cifra_scroll = QScrollArea()
        self.cifra_scroll.setWidgetResizable(True)
        self.cifra_scroll.setObjectName("Card")
        self.cifra_container = QWidget()
        self.cifra_layout = QVBoxLayout(self.cifra_container)
        self.cifra_layout.setAlignment(Qt.AlignTop)
        self.cifra_layout.setSpacing(4)
        self.cifra_scroll.setWidget(self.cifra_container)
        body_layout.addWidget(self.cifra_scroll, 3)

        # Painel de diagramas à direita
        diag_panel = QFrame()
        diag_panel.setObjectName("Card")
        diag_panel.setFixedWidth(300)
        diag_outer = QVBoxLayout(diag_panel)
        diag_title = QLabel("Acordes Utilizados")
        diag_title.setFont(QFont("Segoe UI", 11, QFont.Bold))
        diag_outer.addWidget(diag_title)

        self.diag_scroll = QScrollArea()
        self.diag_scroll.setWidgetResizable(True)
        self.diag_scroll.setFrameShape(QFrame.NoFrame)
        self.diag_container = QWidget()
        self.diag_layout = QVBoxLayout(self.diag_container)
        self.diag_layout.setAlignment(Qt.AlignTop | Qt.AlignHCenter)
        self.diag_layout.setSpacing(10)
        self.diag_scroll.setWidget(self.diag_container)
        diag_outer.addWidget(self.diag_scroll)

        body_layout.addWidget(diag_panel, 1)
        main_layout.addLayout(body_layout, 1)

        # 4. Barra inferior de reprodução sincronizada
        player_card = QFrame()
        player_card.setObjectName("Card")
        player_layout = QHBoxLayout(player_card)

        self.btn_play = QPushButton("▶ Tocar")
        self.btn_play.setObjectName("PrimaryBtn")
        self.btn_play.setEnabled(False)
        self.btn_play.clicked.connect(self._toggle_play)

        self.btn_stop = QPushButton("■ Parar")
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self._stop_play)

        self.lbl_time = QLabel("00:00 / 00:00")
        self.lbl_time.setFont(QFont("Consolas", 10))

        self.slider = QSlider(Qt.Horizontal)
        self.slider.sliderPressed.connect(lambda: setattr(self, "_seeking", True))
        self.slider.sliderReleased.connect(self._on_seek_released)

        player_layout.addWidget(self.btn_play)
        player_layout.addWidget(self.btn_stop)
        player_layout.addWidget(self.lbl_time)
        player_layout.addWidget(self.slider, 1)
        main_layout.addWidget(player_card)

    def _make_stat_card(self, title: str, value: str, accent: bool = False) -> Dict[str, object]:
        card = QFrame()
        card.setObjectName("Card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 10, 14, 10)
        lbl_t = QLabel(title)
        lbl_t.setStyleSheet("color: #a1a1aa; font-size: 11px;")
        lbl_v = QLabel(value)
        color = "#34d399" if accent else "#f4f4f5"
        lbl_v.setStyleSheet(f"color: {color}; font-size: 20px; font-weight: bold;")
        lay.addWidget(lbl_t)
        lay.addWidget(lbl_v)
        return {"card": card, "value": lbl_v}

    def _apply_theme(self) -> None:
        self.setStyleSheet("""
            QMainWindow, QWidget {
                background-color: #09090b;
                color: #f4f4f5;
                font-family: 'Segoe UI';
            }
            QFrame#Card {
                background-color: #18181b;
                border: 1px solid #27272a;
                border-radius: 10px;
            }
            QLineEdit, QComboBox {
                background-color: #09090b;
                border: 1px solid #3f3f46;
                border-radius: 6px;
                padding: 6px 10px;
                color: #f4f4f5;
            }
            QPushButton {
                background-color: #27272a;
                border: 1px solid #3f3f46;
                border-radius: 6px;
                padding: 6px 14px;
                color: #f4f4f5;
            }
            QPushButton:hover {
                background-color: #3f3f46;
            }
            QPushButton#PrimaryBtn {
                background-color: #10b981;
                border: none;
                color: #052e16;
                font-weight: bold;
            }
            QPushButton#PrimaryBtn:hover {
                background-color: #34d399;
            }
            QPushButton:disabled {
                background-color: #18181b;
                color: #52525b;
            }
        """)

    def _pick_stems_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Selecionar Pasta de Stems", "musicas")
        if folder:
            self.txt_audio.setText(folder)

    def _pick_audio_file(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Selecionar Áudio", "musicas", "Áudio (*.wav *.mp3 *.flac *.ogg *.m4a)"
        )
        if file_path:
            self.txt_audio.setText(file_path)

    def _pick_lyrics_file(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Selecionar Letra", "", "Letra (*.lrc *.txt)"
        )
        if file_path:
            self.txt_lyrics.setText(file_path)
            if self._result:
                self._refresh_display()

    def _clear_analysis_view(self, clear_inputs: bool = False) -> None:
        self.player.stop()
        self.player.setSource(QUrl())
        self.btn_play.setText("▶ Tocar")
        self.btn_play.setEnabled(False)
        self.btn_stop.setEnabled(False)
        self.btn_export.setEnabled(False)
        self.btn_export_pdf.setEnabled(False)
        self.slider.setRange(0, 0)
        self.slider.setValue(0)
        self.lbl_time.setText("00:00 / 00:00")

        self._result = None
        self._display_chords.clear()
        self._aligned_lines.clear()
        self._row_widgets.clear()

        self.lbl_key["value"].setText("—")
        self.lbl_bpm["value"].setText("—")
        self.lbl_meter["value"].setText("—")
        self.lbl_live_chord["value"].setText("—")

        while self.cifra_layout.count():
            child = self.cifra_layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()

        while self.diag_layout.count():
            child = self.diag_layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()

        if clear_inputs:
            self.txt_audio.clear()
            self.txt_lyrics.clear()
            self.lbl_status.setText("Pronto para analisar.")

    def _start_analysis(self) -> None:
        input_path = self.txt_audio.text().strip()
        if not input_path:
            QMessageBox.warning(self, "Atenção", "Selecione uma pasta de stems ou arquivo de áudio.")
            return

        self._clear_analysis_view(clear_inputs=False)
        self.btn_analyze.setEnabled(False)
        self.lbl_status.setText("Analisando áudio localmente (pode levar alguns segundos)...")
        self._worker = AnalysisWorker(input_path)
        self._worker.finished_ok.connect(self._on_analysis_done)
        self._worker.failed.connect(self._on_analysis_failed)
        self._worker.start()

    def _on_analysis_done(self, result: AnalysisResult, mix_wav_path: str) -> None:
        self._result = result
        self.btn_analyze.setEnabled(True)
        self.lbl_status.setText("Análise concluída.")

        self.lbl_key["value"].setText(result.key_estimation.key)
        self.lbl_bpm["value"].setText(str(result.bpm))
        self.lbl_meter["value"].setText(result.time_signature)

        self.player.setSource(QUrl.fromLocalFile(str(Path(mix_wav_path).resolve())))
        self.btn_play.setEnabled(True)
        self.btn_stop.setEnabled(True)
        self.btn_export.setEnabled(True)
        self.btn_export_pdf.setEnabled(True)
        self._refresh_display()

    def _on_analysis_failed(self, err: str) -> None:
        self.btn_analyze.setEnabled(True)
        self.lbl_status.setText("Erro na análise.")
        QMessageBox.critical(self, "Erro", f"Falha ao analisar áudio:\n{err}")

    def _refresh_display(self) -> None:
        if not self._result:
            return

        use_power = self.chk_power_chords.isChecked()
        tuning = self.cmb_tuning.currentData()

        self._display_chords = (
            convert_segments_to_power_chords(self._result.chords)
            if use_power
            else list(self._result.chords)
        )

        unique_chords: List[str] = []
        for seg in self._display_chords:
            if seg.chord not in unique_chords:
                unique_chords.append(seg.chord)

        # Atualiza cifra
        while self.cifra_layout.count():
            child = self.cifra_layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()
        self._row_widgets.clear()

        lyrics_path = self.txt_lyrics.text().strip()
        if lyrics_path and Path(lyrics_path).is_file():
            raw = Path(lyrics_path).read_text(encoding="utf-8")
            clean = parse_clean_lyrics(raw)
            aligned = align_chords_to_lyrics(clean, self._display_chords, self._result.duration_sec)
        else:
            aligned = [
                AlignedLyricLine(
                    time_sec=seg.start_sec,
                    chords_line=seg.chord,
                    text_line=f"Compasso {seg.bar:02d}.{seg.beat}  [{_fmt_time(seg.start_sec)} - {_fmt_time(seg.end_sec)}]",
                )
                for seg in self._display_chords
            ]
        self._aligned_lines = aligned

        for item in aligned:
            row_w = LyricRowWidget(item)
            row_w.clicked.connect(self._seek_to_sec)
            self._row_widgets.append(row_w)
            self.cifra_layout.addWidget(row_w)

        # Atualiza diagramas de violão
        while self.diag_layout.count():
            child = self.diag_layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()

        if use_power:
            voicings = build_chord_voicings_summary(unique_chords, tuning=tuning)
            for chord_name, voicing in voicings.items():
                self.diag_layout.addWidget(
                    ChordDiagramWidget(chord_name, voicing.frets, voicing.fingers)
                )
        else:
            info = QLabel("Ative 'Modo Power Chords'\npara ver os diagramas.")
            info.setStyleSheet("color: #a1a1aa;")
            info.setAlignment(Qt.AlignCenter)
            self.diag_layout.addWidget(info)

    def _toggle_play(self) -> None:
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
            self.btn_play.setText("▶ Tocar")
        else:
            self.player.play()
            self.btn_play.setText("❚❚ Pausar")

    def _stop_play(self) -> None:
        self.player.stop()
        self.btn_play.setText("▶ Tocar")

    def _seek_to_sec(self, sec: float) -> None:
        self.player.setPosition(int(sec * 1000))
        if self.player.playbackState() != QMediaPlayer.PlayingState:
            self.player.play()
            self.btn_play.setText("❚❚ Pausar")

    def _on_seek_released(self) -> None:
        self._seeking = False
        self.player.setPosition(self.slider.value())

    def _on_duration_changed(self, duration_ms: int) -> None:
        self.slider.setRange(0, duration_ms)

    def _on_position_changed(self, pos_ms: int) -> None:
        pos_sec = pos_ms / 1000.0
        total_sec = self.player.duration() / 1000.0
        self.lbl_time.setText(f"{_fmt_time(pos_sec)} / {_fmt_time(total_sec)}")

        if not self._seeking:
            self.slider.setValue(pos_ms)

        # Atualiza acorde ao vivo
        current_chord = "—"
        for seg in self._display_chords:
            if seg.start_sec <= pos_sec <= seg.end_sec:
                current_chord = seg.chord
                break
        self.lbl_live_chord["value"].setText(current_chord)

        # Destaca linha ativa da cifra
        active_row: Optional[LyricRowWidget] = None
        for row in self._row_widgets:
            if row.time_sec is not None and row.time_sec <= pos_sec:
                active_row = row
        for row in self._row_widgets:
            row.set_active(row is active_row)
        if active_row is not None:
            self.cifra_scroll.ensureWidgetVisible(active_row, 0, 80)

    def _export_chord_lyrics(self) -> None:
        if not self._result:
            return

        lyrics_path = self.txt_lyrics.text().strip()
        if lyrics_path and Path(lyrics_path).is_file():
            raw_lyrics = Path(lyrics_path).read_text(encoding="utf-8")
            content = export_inline_chord_lyrics(
                raw_text=raw_lyrics,
                chords=self._display_chords,
                key=self._result.key_estimation.key,
                bpm=self._result.bpm,
                total_duration_sec=self._result.duration_sec,
            )
            default_name = f"{Path(lyrics_path).stem}_cifrada.txt"
        else:
            lines = [
                f"TOM: {self._result.key_estimation.key}",
                f"BPM: {round(self._result.bpm)}",
                "",
            ]
            for seg in self._display_chords:
                m = int(seg.start_sec // 60)
                s = seg.start_sec % 60
                lines.append(f"[{m:02d}:{s:05.2f}][{seg.chord}]")
            content = "\n".join(lines) + "\n"
            default_name = "letra_cifrada.txt"

        save_path, _ = QFileDialog.getSaveFileName(
            self,
            "Exportar Letra Cifrada",
            str(Path("output") / default_name),
            "Texto (*.txt);;LRC (*.lrc)",
        )
        if not save_path:
            return

        Path(save_path).write_text(content, encoding="utf-8")

    def _export_pdf(self) -> None:
        if not self._result:
            return

        lyrics_path = self.txt_lyrics.text().strip()
        audio_path = self.txt_audio.text().strip()
        if lyrics_path and Path(lyrics_path).is_file():
            title = Path(lyrics_path).stem.replace("_", " ").strip()
            default_name = f"{Path(lyrics_path).stem}_cifra.pdf"
        elif audio_path:
            title = Path(audio_path).stem.replace("_", " ").strip()
            default_name = f"{Path(audio_path).stem}_cifra.pdf"
        else:
            title = "Cifra Musical"
            default_name = "cifra.pdf"

        use_power = self.chk_power_chords.isChecked()
        tuning = self.cmb_tuning.currentData()
        tuning_label = "Drop D (D A D G B E)" if tuning == "drop_d" else "Padrão (E A D G B E)"
        mode_label = "Power Chords" if use_power else "Acordes Completos"
        subtitle = (
            f"Tom: {self._result.key_estimation.key}  •  "
            f"BPM: {round(self._result.bpm)}  •  "
            f"{mode_label}  •  {tuning_label}"
        )

        unique_chords: List[str] = []
        for seg in self._display_chords:
            if seg.chord not in unique_chords:
                unique_chords.append(seg.chord)

        voicings = (
            build_chord_voicings_summary(unique_chords, tuning=tuning)
            if use_power
            else {}
        )

        dlg = PdfPreviewDialog(
            title=title,
            subtitle=subtitle,
            default_pdf_name=default_name,
            aligned_lines=self._aligned_lines,
            voicings=voicings,
            parent=self,
        )
        dlg.exec()
        self.lbl_status.setText(f"Exportado: {Path(save_path).name}")
        QMessageBox.information(self, "Exportação concluída", f"Letra cifrada salva em:\n{save_path}")
