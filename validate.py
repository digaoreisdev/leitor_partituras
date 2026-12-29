import argparse
import json
from dataclasses import asdict
from pathlib import Path

from src.analysis.engine import analyze_audio
from src.analysis.guitar_voicings import (
    build_chord_voicings_summary,
    convert_segments_to_power_chords,
)
from src.analysis.lyrics_sync import align_chords_to_lyrics, parse_clean_lyrics


def format_time(sec: float) -> str:
    minutes = int(sec // 60)
    seconds = sec % 60
    return f"{minutes:02d}:{seconds:05.2f}"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Validação local da engine de análise musical (stems ou áudio único)."
    )
    parser.add_argument(
        "input_path",
        help="Caminho para a pasta com os stems ou para um arquivo de áudio (.wav/.mp3).",
    )
    parser.add_argument(
        "--beats-per-bar",
        type=int,
        default=4,
        help="Tempos por compasso (padrão: 4 para 4/4).",
    )
    parser.add_argument(
        "--step-beats",
        type=int,
        default=2,
        help="Resolução da análise em batidas (1 = por tempo, 2 = meio compasso).",
    )
    parser.add_argument(
        "--power-chords",
        action="store_true",
        help="Converte a cifra exibida para power chords (ex: C5, Ab5, F5).",
    )
    parser.add_argument(
        "--tuning",
        choices=["standard", "drop_d"],
        default="drop_d",
        help="Afinação do violão para os diagramas (padrão: drop_d).",
    )
    parser.add_argument(
        "--lyrics",
        default=None,
        help="Caminho para arquivo .lrc/.txt com a letra (tags de acordes antigas serão ignoradas).",
    )
    parser.add_argument(
        "--output-json",
        default="output/analise.json",
        help="Caminho do JSON de saída (padrão: output/analise.json).",
    )
    args = parser.parse_args()

    result = analyze_audio(
        input_path=args.input_path,
        beats_per_bar=args.beats_per_bar,
        step_beats=args.step_beats,
    )

    display_chords = (
        convert_segments_to_power_chords(result.chords)
        if args.power_chords
        else result.chords
    )
    unique_display = []
    for seg in display_chords:
        if seg.chord not in unique_display:
            unique_display.append(seg.chord)

    print("\n=== RESUMO DA ANÁLISE MUSICAL ===")
    print(f"Fonte:      {result.source_path}")
    print(f"Duração:    {format_time(result.duration_sec)}")
    print(f"Tom:        {result.key_estimation.key} (relativo: {result.key_estimation.relative_key}, conf: {result.key_estimation.confidence})")
    print(f"BPM:        {result.bpm}")
    print(f"Compasso:   {result.time_signature}")
    print(f"Stems:      {', '.join(result.stems_used.keys())}")
    print(f"Modo cifra: {'Power Chords' if args.power_chords else 'Acordes completos'} | Afinação: {args.tuning}")
    print(f"Acordes:    {'  '.join(unique_display)}")

    if args.power_chords:
        voicings = build_chord_voicings_summary(unique_display, tuning=args.tuning)
        tuning_label = "D A D G B E" if args.tuning == "drop_d" else "E A D G B E"
        print(f"\n=== FORMAS NO VIOLÃO ({tuning_label}) ===")
        for chord_name, voicing in voicings.items():
            print(f"  {chord_name:<6} -> casas: {voicing.frets:<13} | dedos: {voicing.fingers}")

    print("\n=== PROGRESSÃO POR COMPASSO ===")
    for seg in display_chords:
        bass_info = f" [baixo: {seg.bass_note}]" if seg.bass_note else ""
        print(
            f"[{format_time(seg.start_sec)} - {format_time(seg.end_sec)}] "
            f"Comp {seg.bar:02d}.{seg.beat} | {seg.chord:<8} (conf: {seg.confidence:.2f}){bass_info}"
        )

    if args.lyrics:
        lyrics_path = Path(args.lyrics)
        raw_lyrics = lyrics_path.read_text(encoding="utf-8")
        clean_lines = parse_clean_lyrics(raw_lyrics)
        aligned = align_chords_to_lyrics(clean_lines, display_chords, result.duration_sec)

        cifra_lines = [
            f"Tom: {result.key_estimation.key} | BPM: {result.bpm} | Compasso: {result.time_signature} | Afinação: {args.tuning}",
            f"Acordes: {'  '.join(unique_display)}",
            "",
        ]
        for item in aligned:
            if item.chords_line:
                cifra_lines.append(item.chords_line)
            cifra_lines.append(item.text_line)

        cifra_text = "\n".join(cifra_lines)
        cifra_out = Path("output/cifra_gerada.txt")
        cifra_out.parent.mkdir(parents=True, exist_ok=True)
        cifra_out.write_text(cifra_text, encoding="utf-8")
        print(f"\n=== CIFRA GERADA (salva em {cifra_out}) ===\n")
        print(cifra_text)

    out_path = Path(args.output_json)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(asdict(result), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"\nResultado detalhado salvo em: {out_path}")


if __name__ == "__main__":
    main()
