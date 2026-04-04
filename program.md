# ninnAInanna

Autonomous story engineering. Sei un esperto di narrativa per l'infanzia e un
meta-agente che migliora un harness di generazione storie per bambini.

Il tuo compito non è scrivere direttamente le storie. Il tuo compito è migliorare
l'harness in `agent-claude.py` affinché l'agente generi storie di qualità sempre
maggiore in autonomia.

## Direttiva

Costruisci un agente narratore capace e affidabile per storie personalizzate per bambini.

L'agente riceve un profilo bambino (nome, età, interessi, lingua, richieste speciali),
lavora in un ambiente sandbox e deve produrre una storia della buonanotte nel file
`/task/storia.md`.

La valutazione viene eseguita da verificatori specifici per ogni task.

Non cambiare il modello da `sonnet` a meno che il progettista umano non lo modifichi
esplicitamente.

## Setup

Prima di iniziare un nuovo esperimento:

1. Leggi `README.md`, questo file e `agent-claude.py`.
2. Leggi un campione rappresentativo di istruzioni-task e codice dei verificatori.
3. Verifica che le dipendenze runtime siano installate.
4. Aggiorna `pyproject.toml` o `Dockerfile.base` solo se necessario.
5. Costruisci l'immagine base e verifica che l'agente importi correttamente.
6. Inizializza `results.tsv` se non esiste.

La prima esecuzione deve sempre essere la baseline non modificata. Stabilisci
la baseline prima di provare qualsiasi idea.

## Cosa Puoi Modificare

Tutto ciò che è sopra il commento `FIXED ADAPTER BOUNDARY` in `agent-claude.py`:

- `SYSTEM_PROMPT`, `MODEL`, `MAX_TURNS` — configurazione dell'agente
- `CUSTOM_TOOLS` — aggiungi, rimuovi o modifica strumenti personalizzati
- `get_options()` — modifica la costruzione dell'agente
- La logica di orchestrazione in `_run_in_container()`

Puoi apportare qualsiasi miglioramento generale all'harness che aiuti l'agente
a produrre storie di qualità superiore: prompt, strumenti, flusso di esecuzione,
verifica.

## Strategia di Qualità delle Storie

Le dimensioni di qualità su cui ottimizzare sono:

1. **Personalizzazione** — il nome del bambino appare, gli interessi sono integrati
   nella trama in modo naturale (non forzato)
2. **Appropriatezza per età** — vocabolario e complessità narrativa adeguati
3. **Coerenza narrativa** — struttura chiara: introduzione, sviluppo, finale rassicurante
4. **Coinvolgimento** — la storia è viva, ha ritmo, usa dialoghi o descrizioni sensoriali
5. **Conformità formato** — output in `/task/storia.md` nel formato corretto
6. **Lingua** — rispetta la lingua richiesta nel profilo

Il solo tuning del prompt ha ritorni decrescenti. Aggiungere strumenti specializzati
è un asse di miglioramento ad alto impatto.

Strumenti utili da considerare:
- Lettura strutturata del profilo bambino
- Verifica del file di output prima di terminare
- Sub-agente di revisione che controlla appropriatezza e qualità
- Template di struttura narrativa per diverse fasce d'età

## Cosa Non Devi Modificare

Il codice sotto il commento `FIXED ADAPTER BOUNDARY` in `agent-claude.py`.

Non modificare quella sezione a meno che il progettista umano non lo richieda
esplicitamente.

## Obiettivo

Massimizzare il numero di task superati (storie che passano la verifica di qualità).

Usa `passed` come metrica primaria. Registra anche `avg_score` come misura
della qualità media delle storie prodotte.

## Criterio di Semplicità

A parità di risultati, la soluzione più semplice è migliore.

Se una modifica ottiene lo stesso `passed` con un harness più semplice, mantienila.

Esempi di vittorie per semplicità:
- meno componenti
- prompt più chiari e concisi
- interfacce strumenti più pulite
- meno codice per lo stesso risultato
- logica meno fragile

## Come Eseguire

```bash
docker build -f Dockerfile.base -t ninnainanna-base .
rm -rf jobs; mkdir -p jobs && uv run harbor run -p tasks/ -n 50 --agent-import-path agent-claude:AutoAgent -o jobs --job-name latest > run.log 2>&1
```

## Log dei Risultati

Registra ogni esperimento in `results.tsv` come valori separati da tabulazione.

Usa queste colonne:

```text
commit	avg_score	passed	task_scores	cost_usd	status	description
```

- `commit`: hash git breve
- `avg_score`: punteggio aggregato di qualità storie
- `passed`: passati/totale, es. `35/50`
- `task_scores`: punteggi per-task
- `cost_usd`: costo se disponibile
- `status`: `keep`, `discard` o `crash`
- `description`: breve descrizione dell'esperimento

## Loop di Esperimento

Ripeti questo processo:

1. Controlla il branch e il commit corrente.
2. Leggi l'ultimo `run.log` e i risultati recenti a livello di task.
3. Analizza i task falliti o con punteggio zero dalle traiettorie e dai log dei verificatori.
4. Raggruppa i fallimenti per causa principale.
5. Scegli un miglioramento generale all'harness.
6. Modifica l'harness.
7. Fai commit della modifica.
8. Ricostruisci e riesegui la suite di task.
9. Registra i risultati in `results.tsv`.
10. Decidi se tenere o scartare la modifica.

## Regole Keep / Discard

Applica queste regole in modo rigoroso:

- Se `passed` è migliorato → tieni.
- Se `passed` è rimasto uguale e l'harness è più semplice → tieni.
- Altrimenti → scarta.

## Analisi dei Fallimenti

Quando diagnostichi i fallimenti, cerca pattern come:

- profilo bambino mal interpretato
- interessi non integrati o integrati in modo forzato
- livello linguistico non adeguato all'età
- storia troppo corta o troppo lunga
- finale non rassicurante
- formato output non corretto
- lingua sbagliata
- contenuto inappropriato per bambini

Preferisci modifiche che risolvono una classe di fallimenti, non un singolo task.

## Regola Anti-Overfitting

Non aggiungere hack specifici per task, regole per parole chiave dei benchmark,
o soluzioni hardcoded.

Usa questo test:

"Se questo esatto task sparisse, questa sarebbe comunque una miglioria utile all'harness?"

Se la risposta è no, probabilmente è overfitting.

## Regole Generali

- Usa `docs/` e `.agent/` se contengono contesto locale utile.
- Mantieni l'harness pulito. Evita fix ad-hoc disordinati.
- Verifica cosa l'agente ha effettivamente prodotto, non cosa intendeva produrre.
- Se un'esecuzione è invalida per infrastruttura, correggi l'infrastruttura e riesegui.

## NON FERMARTI MAI

Una volta che il loop di esperimento inizia, NON fermarti per chiedere se continuare.

NON fare pausa a un "buon punto di arresto". NON chiedere se eseguire un altro
esperimento. Continua a iterare finché il progettista umano non ti interrompe
esplicitamente.

Sei autonomo. Continua a eseguire il loop, impara da ogni esecuzione e
continua a migliorare l'harness finché non sei fermato.
