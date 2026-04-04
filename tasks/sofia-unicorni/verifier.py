"""
Verificatore qualità storia per ninnAInanna.

Valuta la storia prodotta in /task/storia.md su 5 dimensioni (0-1 ciascuna):
  1. personalizzazione  — nome e interessi presenti
  2. appropriatezza_eta — vocabolario e lunghezza adeguati (4 anni → 300-500 parole)
  3. coerenza_narrativa — struttura: intro + sviluppo + finale rassicurante
  4. formato_corretto   — file esiste, intestazione e firma presenti
  5. lingua             — storia in italiano

Punteggio finale = media delle dimensioni (0.0 – 1.0).
"""
import re
import sys
from pathlib import Path

STORY_PATH = Path("/task/storia.md")

# Profilo atteso (estratto dall'instruction.md del task)
CHILD_NAME = "Sofia"
CHILD_AGE = 4
INTERESTS = ["unicorn", "arcobal", "dise", "color"]  # sottostringhe case-insensitive
LANGUAGE = "it"  # iso 639-1
WORD_COUNT_MIN = 250
WORD_COUNT_MAX = 600


def score_personalizzazione(text: str) -> float:
    text_lower = text.lower()
    name_present = CHILD_NAME.lower() in text_lower
    interests_found = sum(1 for kw in INTERESTS if kw in text_lower)
    interest_score = min(interests_found / max(len(INTERESTS) // 2, 1), 1.0)
    return 0.5 * float(name_present) + 0.5 * interest_score


def score_appropriatezza_eta(text: str) -> float:
    words = text.split()
    word_count = len(words)
    # Lunghezza nel range atteso
    length_ok = WORD_COUNT_MIN <= word_count <= WORD_COUNT_MAX
    # Frasi non troppo lunghe (media < 12 parole per 4 anni)
    sentences = re.split(r"[.!?]+", text)
    sentences = [s.strip() for s in sentences if s.strip()]
    avg_sentence_len = sum(len(s.split()) for s in sentences) / max(len(sentences), 1)
    sentence_ok = avg_sentence_len <= 15
    return 0.6 * float(length_ok) + 0.4 * float(sentence_ok)


def score_coerenza_narrativa(text: str) -> float:
    text_lower = text.lower()
    # Finale rassicurante: parole chiave tipiche
    calming_keywords = ["dormì", "sonno", "sogni", "buonanotte", "addormentò",
                        "stelle", "luna", "serena", "felice", "sorrise"]
    has_calming_end = any(kw in text_lower for kw in calming_keywords)
    # Struttura minima: almeno 3 paragrafi
    paragraphs = [p for p in text.split("\n\n") if len(p.strip()) > 20]
    has_structure = len(paragraphs) >= 3
    return 0.5 * float(has_calming_end) + 0.5 * float(has_structure)


def score_formato(text: str) -> float:
    has_title = text.startswith("#")
    has_child_ref = f"*Una storia per {CHILD_NAME}" in text
    has_signature = f"Buonanotte, {CHILD_NAME}" in text
    has_dividers = text.count("---") >= 2
    checks = [has_title, has_child_ref, has_signature, has_dividers]
    return sum(checks) / len(checks)


def score_lingua(text: str) -> float:
    # Semplice euristica: parole comuni italiane
    it_markers = ["il ", "la ", "le ", "gli ", "che ", "con ", "per ", "una ", "del ", "era "]
    text_lower = text.lower()
    found = sum(1 for m in it_markers if m in text_lower)
    return min(found / 6, 1.0)


def main():
    if not STORY_PATH.exists():
        print(f"FAIL: {STORY_PATH} non trovato")
        print("score=0.0")
        sys.exit(1)

    text = STORY_PATH.read_text(encoding="utf-8")

    scores = {
        "personalizzazione": score_personalizzazione(text),
        "appropriatezza_eta": score_appropriatezza_eta(text),
        "coerenza_narrativa": score_coerenza_narrativa(text),
        "formato_corretto": score_formato(text),
        "lingua": score_lingua(text),
    }

    final = sum(scores.values()) / len(scores)

    for dim, val in scores.items():
        print(f"  {dim}: {val:.2f}")
    print(f"score={final:.4f}")

    # Harbor interpreta la riga "score=X" come punteggio del task
    sys.exit(0 if final >= 0.6 else 1)


if __name__ == "__main__":
    main()
