# Roadmap — Leitor de Partituras e Cifras

Aplicativo desktop para Windows com processamento 100% local, voltado para análise automática de músicas (especialmente com faixas separadas / stems) e geração de cifras sincronizadas estilo Cifra Club.

---

## Fase 1 — Aplicativo Inicial (Concluída)

- [x] Importação de MP3, WAV e múltiplos stems separados (`voz`, `bateria`, `baixo`, `violão`, `guitarra`, `teclado`)
- [x] Detecção de tonalidade e BPM (priorizando bateria + baixo)
- [x] Identificação de notas/acordes com cruzamento harmônico e baixo
- [x] Geração automática de cifras com alinhamento por timestamp (`.lrc`/`.txt`), ignorando tags de acordes antigas
- [x] Modo **Power Chords (`X5`)** e suporte a **Afinação Drop D (`D A D G B E`)** e Padrão (`E A D G B E`)
- [x] Diagramas vetoriais de violão na interface `PySide6`
- [x] Reprodução sincronizada com destaque da frase atual e acorde ao vivo

---

## Fase 2 — Ferramentas para Músicos (Pendente)

- [ ] **Transcrição automática da letra** (usando `Whisper` local para músicas sem arquivo `.lrc`/`.txt`)
- [ ] **Diagramas completos de acordes para violão** (além dos power chords já implementados na Fase 1, incluir tríades, tétrades e inversões)
- [ ] **Alteração de tonalidade** (transposição instantânea de toda a cifra)
- [ ] **Simplificação de acordes difíceis** (conversão automática de pestanas/tétrades para formas acessíveis)
- [ ] **Sugestão de capotraste** (cálculo da melhor casa do capo para facilitar a execução)
- [ ] **Redução da velocidade sem alterar o tom** (time-stretching para estudo em `0.5x`, `0.75x`, etc.)
- [ ] **Editor manual de cifras** (edição de acordes, letras e timestamps direto na interface com salvamento)

---

## Fase 3 — Recursos Avançados (Pendente)

- [ ] Tablaturas de guitarra e violão
- [ ] Partitura tradicional
- [ ] Identificação de solos e riffs
- [ ] Exportação MIDI, PDF e MusicXML
- [ ] Reprodução individual dos instrumentos (mixer/mute/solo por stem)
