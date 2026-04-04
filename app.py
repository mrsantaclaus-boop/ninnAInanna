import os
import json
from pathlib import Path

import anthropic
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

app = FastAPI()
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

client = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY"))

SYSTEM_PROMPT = """Sei un narratore esperto e affettuoso specializzato in storie della buonanotte per bambini.
Scrivi storie personalizzate, magiche e appropriate all'età, usando il profilo del bambino fornito dal genitore.

Regole fondamentali:
- Il protagonista DEVE avere lo stesso nome del bambino.
- Integra naturalmente almeno 2-3 dei suoi interessi nella trama.
- Rispetta il livello linguistico: semplice e ritmato per 2-5 anni, più elaborato per 6-10 anni.
- Lunghezza: 300-450 parole per 2-5 anni, 450-700 parole per 6-10 anni.
- Il finale deve essere sereno e invitare al sonno (stelle, luna, occhi pesanti, sogni belli).
- Usa dialoghi brevi e descrizioni sensoriali per rendere la storia viva.
- Scrivi nella lingua richiesta dal genitore.
- NON includere contenuti spaventosi, violenti o inappropriati.
- Inizia direttamente con il titolo della storia (formato Markdown: # Titolo), senza preamboli."""


class StoryRequest(BaseModel):
    nome: str
    eta: int
    interessi: str
    lingua: str = "Italiano"
    richiesta_speciale: str = ""


def build_prompt(req: StoryRequest) -> str:
    lines = [
        f"**Nome del bambino:** {req.nome}",
        f"**Età:** {req.eta} anni",
        f"**Interessi:** {req.interessi}",
        f"**Lingua della storia:** {req.lingua}",
    ]
    if req.richiesta_speciale.strip():
        lines.append(f"**Richiesta speciale del genitore:** {req.richiesta_speciale}")
    lines.append("")
    lines.append("Scrivi la storia della buonanotte.")
    return "\n".join(lines)


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


@app.post("/genera")
async def genera(req: StoryRequest):
    def stream():
        with client.messages.stream(
            model="claude-sonnet-4-6",
            max_tokens=1024,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": build_prompt(req)}],
        ) as stream:
            for text in stream.text_stream:
                yield f"data: {json.dumps({'text': text})}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream")
