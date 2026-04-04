"""
Verificatore qualità storia per ninnAInanna.

Task: Marco, 7 anni, dinosauri + spazio + Lego.
Punteggio finale = media delle 5 dimensioni (0.0 – 1.0).
"""
import re
import sys
from pathlib import Path

STORY_PATH = Path("/task/storia.md")

CHILD_NAME = "Marco"
CHILD_AGE = 7
INTERESTS = ["dinosaur", "spazio", "lego", "astronom", "planet", "stella", "costr"]
WORD_COUNT_MIN = 400
WORD_COUNT_MAX = 900


def score_personalizzazione(text: str) -> float:
    text_lower = text.lower()
    name_present = CHILD_NAME.lower() in text_lower
    interests_found = sum(1 for kw in INTERESTS if kw in text_lower)
    interest_score = min(interests_found / 3, 1.0)
    return 0.5 * float(name_present) + 0.5 * interest_score


def score_appropriatezza_eta(text: str) -> float:
    words = text.split()
    word_count = len(words)
    length_ok = WORD_COUNT_MIN <= word_count <= WORD_COUNT_MAX
    sentences = re.split(r"[.!?]+", text)
    sentences = [s.strip() for s in sentences if s.strip()]
    avg_sentence_len = sum(len(s.split()) for s in sentences) / max(len(sentences), 1)
    sentence_ok = avg_sentence_len <= 20
    return 0.6 * float(length_ok) + 0.4 * float(sentence_ok)


def score_coerenza_narrativa(text: str) -> float:
    text_lower = text.lower()
    calming_keywords = ["dormì", "sonno", "sogni", "buonanotte", "addormentò",
                        "stelle", "luna", "serena", "felice", "sorrise", "tranquillo"]
    has_calming_end = any(kw in text_lower for kw in calming_keywords)
    # Verifica presenza di un elemento problem-solving
    problem_keywords = ["idea", "ingegno", "soluzione", "pensò", "capì",
                        "inventò", "costruì", "scoprì", "riuscì"]
    has_problem_solving = any(kw in text_lower for kw in problem_keywords)
    paragraphs = [p for p in text.split("\n\n") if len(p.strip()) > 20]
    has_structure = len(paragraphs) >= 4
    return (float(has_calming_end) + float(has_problem_solving) + float(has_structure)) / 3


def score_formato(text: str) -> float:
    has_title = text.startswith("#")
    has_child_ref = f"*Una storia per {CHILD_NAME}" in text
    has_signature = f"Buonanotte, {CHILD_NAME}" in text
    has_dividers = text.count("---") >= 2
    checks = [has_title, has_child_ref, has_signature, has_dividers]
    return sum(checks) / len(checks)


def score_lingua(text: str) -> float:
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

    sys.exit(0 if final >= 0.6 else 1)


if __name__ == "__main__":
    main()
