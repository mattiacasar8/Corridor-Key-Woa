# CorridorKey Woa

Keying in batch di clip green screen con [CorridorKey 2.0](https://github.com/nikopueringer/CorridorKey2.0),
per l'uso quotidiano in studio. Per ogni clip produce un **ProRes 4444 con canale alpha** alla
risoluzione nativa, nella sottocartella `CK_alpha` accanto al sorgente
(`clip.mov` → `CK_alpha/clip_alpha.mov`).

Il modello non è reimplementato: per ogni clip si esegue `infer.py` di CorridorKey 2.0
(commit fissato, vedi `app/ckwoa/config.py`) con `--outputs cutout`, che scrive ProRes 4444
con alpha (colore straight sRGB, despill 0.5).

## Per chi lo usa

1. Doppio clic su `CorridorKeyWoa_Setup_x.y.z.exe` → Avanti → Installa. Non servono permessi
   di amministratore.
2. Al primo avvio il programma scarica da solo i componenti (circa 9 GB: PyTorch, ffmpeg,
   CorridorKey e i pesi del modello). Se la connessione si interrompe, riprende dal punto in cui
   si era fermato.
3. Dall'icona **CorridorKey Woa** sul desktop: trascina file o cartelle nella finestra,
   premi **Avvia**. **Ferma** interrompe il clip in corso; **Apri cartella output** apre `CK_alpha`.

Se un clip non riesce, la coda passa al successivo; il motivo compare passando il mouse sullo
stato. Se la memoria della GPU si esaurisce, il clip viene ritentato automaticamente in
modalità risparmio memoria.

Requisiti: Windows 10/11 64 bit, NVIDIA RTX serie 30 o successiva con almeno 4 GB di VRAM,
driver NVIDIA 570 o successivo, circa 16 GB liberi su C:. All'avvio il programma controlla
GPU e driver e spiega cosa fare se qualcosa non va.

Log: `%LOCALAPPDATA%\CorridorKeyWoa\logs`.

## Per chi lo sviluppa

```
powershell -ExecutionPolicy Bypass -File build_installer.ps1
```

Scarica da solo Python 3.12 (python-build-standalone) e Inno Setup in `build/`, poi produce
`dist/CorridorKeyWoa_Setup_<versione>.exe`.

| Percorso | Contenuto |
|---|---|
| `app/launch.pyw` | punto di ingresso (icona desktop, `pythonw`, nessuna console) |
| `app/ckwoa/setup_runtime.py` | installazione al primo avvio, con ripresa |
| `app/ckwoa/gpucheck.py` | verifica GPU e driver |
| `app/ckwoa/runner.py` | esegue `infer.py` per ogni clip e controlla il risultato con ffprobe |
| `app/ckwoa/gui.py` | interfaccia PySide6 |
| `installer/CorridorKeyWoa.iss` | script Inno Setup |
| `tests/verify_outputs.py` | test: alpha, risoluzione e numero di frame uguali al sorgente |

Installato in `%LOCALAPPDATA%\Programs\CorridorKeyWoa` (`python/`, `app/`, `runtime/`).

## Licenza

Basato su CorridorKey 2.0 di Corridor Digital, distribuito con la stessa licenza (vedi `LICENSE`).
Le organizzazioni con un fatturato annuo superiore a 20 milioni di USD devono acquistare una licenza
per ogni utente: vedi [corridorkey.com](https://corridorkey.com).
