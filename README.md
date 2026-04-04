# ninnAInanna

Storie per bambini personalizzate — powered by Claude + AutoAgent.

## Cos'è

ninnAInanna è un agente IA che genera storie della buonanotte personalizzate per
bambini. Dato un profilo (nome, età, interessi, lingua), produce una storia
narrativamente coerente, appropriata all'età e coinvolgente.

Il sistema usa il pattern [AutoAgent](https://github.com/kevinrgu/autoagent): un
harness agente in `agent-claude.py` che si ottimizza autonomamente nel tempo
attraverso un loop di benchmark → valutazione → miglioramento guidato da `program.md`.

## Struttura

```
ninnAInanna/
├── agent-claude.py     # Harness agente (Claude SDK) — modificabile sopra il boundary
├── program.md          # Direttive per il meta-agente ottimizzatore
├── pyproject.toml      # Dipendenze Python
├── Dockerfile.base     # Immagine container per esecuzione sandbox
├── tasks/              # Dataset di task benchmark (profili bambini)
│   └── esempio/
│       ├── instruction.md   # Profilo bambino
│       └── verifier.py      # Verificatore qualità storia
└── results.tsv         # Log degli esperimenti di ottimizzazione
```

## Come funziona un task

Ogni task è una cartella in `tasks/` con:

- `instruction.md` — profilo del bambino (nome, età, interessi, lingua, richieste)
- `verifier.py` — script che valuta la storia prodotta e assegna un punteggio 0-1

L'agente legge `instruction.md`, genera la storia in `/task/storia.md`,
e il verificatore la valuta su: personalizzazione, appropriatezza età,
coerenza narrativa, formato corretto.

## Esecuzione

```bash
# Build immagine base
docker build -f Dockerfile.base -t ninnainanna-base .

# Esegui benchmark su tutti i task
uv run harbor run -p tasks/ -n 50 \
  --agent-import-path agent-claude:AutoAgent \
  -o jobs --job-name latest > run.log 2>&1
```

## Ottimizzazione autonoma

Per avviare il loop di auto-miglioramento, passa `program.md` come contesto
iniziale al meta-agente. Il loop:

1. Esegue i task sulla baseline
2. Analizza i fallimenti
3. Modifica `agent-claude.py` (sopra il boundary)
4. Riesegue e confronta i punteggi
5. Tiene le modifiche che migliorano `passed`
6. Ripete finché non viene interrotto

## Requisiti

- Python 3.12+
- Docker
- `uv` package manager
- Anthropic API key (`ANTHROPIC_API_KEY` in `.env`)
