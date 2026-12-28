# Engines.md — Leitor de Partituras e Cifras (Desktop Windows)

## Estado Atual
- **Fase:** Fase 1 implementada (Engine de análise local + Interface Desktop Windows `PySide6` com reprodução sincronizada).
- **Diretório:** `d:\ProjetosVS\leitor_partituras`
- **Python:** 3.12.4 (`.venv`)

## Estrutura Implementada
- `app.py`: Entrypoint da interface desktop Windows (`PySide6`).
- `validate.py`: CLI de validação e geração de cifra em texto/JSON.
- `src/analysis/`:
  - `stems_loader.py`: Carregamento, classificação de stems (voz, bateria, baixo, violão, guitarra, teclado) e exportação de mixagem para reprodução.
  - `rhythm.py`: Detecção de BPM e batidas priorizando bateria + baixo.
  - `key_detection.py`: Estimativa de tonalidade (`chroma_cens` + Krumhansl-Schmuckler + graus modais).
  - `chords.py`: Detecção de acordes com cruzamento harmônico, baixo e suavização temporal.
  - `guitar_voicings.py`: Modo Power Chords (`X5`) e diagramas em afinação `Drop D (D A D G B E)` e `Padrão`.
  - `lyrics_sync.py`: Parser de letra LRC que descarta acordes antigos e alinha os acordes detectados aos timestamps.
- `src/ui/`:
  - `chord_diagram.py`: Desenho vetorial (`QPainter`) dos diagramas de violão.
  - `main_window.py`: Interface escura estilo Cifra Club, análise em background (`QThread`) e player sincronizado (`QMediaPlayer`).

## Como Executar
```powershell
.\.venv\Scripts\python.exe app.py
```

## Próximas Fases
Consulte o detalhamento completo de todas as fases (1, 2 e 3) em [ROADMAP.md](ROADMAP.md).
