import os, json, io, re
from datetime import datetime
from pathlib import Path

import anthropic
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, StreamingResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi import Request
from pydantic import BaseModel
from sqlalchemy import create_engine, Column, Integer, String, Text, DateTime, func
from sqlalchemy.orm import DeclarativeBase, Session

# ── Database ─────────────────────────────────────────────────────────────────

engine = create_engine("sqlite:///stories.db", connect_args={"check_same_thread": False})


class Base(DeclarativeBase):
    pass


class Story(Base):
    __tablename__ = "stories"
    id           = Column(Integer, primary_key=True, index=True)
    title        = Column(String,  nullable=False)
    character    = Column(String,  nullable=False)   # nome personaggio pubblico
    content_md   = Column(Text,    nullable=False)
    language     = Column(String,  default="Italiano")
    age_group    = Column(String,  default="")       # "2-5 anni" | "6-10 anni"
    tags         = Column(String,  default="")       # comma-separated
    likes        = Column(Integer, default=0)
    created_at   = Column(DateTime, default=datetime.utcnow)


class MerchInterest(Base):
    """Raccoglie interesse per merchandising fisico (libro stampato, peluche)."""
    __tablename__ = "merch_interests"
    id          = Column(Integer, primary_key=True, index=True)
    email       = Column(String,  nullable=False)
    tipo        = Column(String,  nullable=False)   # "libro" | "peluche"
    character   = Column(String,  default="")       # personaggio della storia
    story_id    = Column(Integer, default=None)     # riferimento opzionale
    created_at  = Column(DateTime, default=datetime.utcnow)


Base.metadata.create_all(engine)

# ── App ───────────────────────────────────────────────────────────────────────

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

# ── Pydantic models ───────────────────────────────────────────────────────────

class StoryRequest(BaseModel):
    nome: str
    eta: int
    interessi: str
    lingua: str = "Italiano"
    richiesta_speciale: str = ""


class PublishRequest(BaseModel):
    content_md: str
    character: str
    tags: str
    language: str = "Italiano"
    age_group: str = ""


class InterestRequest(BaseModel):
    email: str
    tipo: str        # "libro" | "peluche"
    character: str = ""
    story_id: int | None = None

# ── Helpers ───────────────────────────────────────────────────────────────────

def build_prompt(req: StoryRequest) -> str:
    lines = [
        f"**Nome del bambino:** {req.nome}",
        f"**Età:** {req.eta} anni",
        f"**Interessi:** {req.interessi}",
        f"**Lingua della storia:** {req.lingua}",
    ]
    if req.richiesta_speciale.strip():
        lines.append(f"**Richiesta speciale del genitore:** {req.richiesta_speciale}")
    lines += ["", "Scrivi la storia della buonanotte."]
    return "\n".join(lines)


def extract_title(md: str) -> str:
    for line in md.splitlines():
        line = line.strip()
        if line.startswith("# "):
            return line[2:].strip()
    return "Storia senza titolo"


def story_to_dict(s: Story) -> dict:
    return {
        "id":         s.id,
        "title":      s.title,
        "character":  s.character,
        "language":   s.language,
        "age_group":  s.age_group,
        "tags":       [t.strip() for t in s.tags.split(",") if t.strip()],
        "likes":      s.likes,
        "created_at": s.created_at.isoformat() if s.created_at else "",
        "preview":    s.content_md[:300],
        "content_md": s.content_md,
    }

# ── PDF generation ────────────────────────────────────────────────────────────

def generate_pdf(story: Story) -> bytes:
    from reportlab.lib.pagesizes import A5
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.lib import colors
    from reportlab.platypus import (
        SimpleDocTemplate, Paragraph, Spacer, HRFlowable, PageBreak
    )
    from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A5,
        leftMargin=2.2*cm, rightMargin=2.2*cm,
        topMargin=2.5*cm,  bottomMargin=2.2*cm,
    )

    PURPLE  = colors.HexColor("#7c3aed")
    GOLD    = colors.HexColor("#b8860b")
    MUTED   = colors.HexColor("#555555")
    BLACK   = colors.HexColor("#1a1a1a")

    cover_title  = ParagraphStyle("CoverTitle",  fontName="Helvetica-Bold",
                                   fontSize=20, textColor=PURPLE,
                                   alignment=TA_CENTER, spaceAfter=8)
    cover_sub    = ParagraphStyle("CoverSub",    fontName="Helvetica",
                                   fontSize=11, textColor=MUTED,
                                   alignment=TA_CENTER, spaceAfter=4)
    brand_style  = ParagraphStyle("Brand",       fontName="Helvetica-Oblique",
                                   fontSize=9,  textColor=MUTED,
                                   alignment=TA_CENTER)
    body_style   = ParagraphStyle("Body",        fontName="Helvetica",
                                   fontSize=11, textColor=BLACK,
                                   leading=17,  alignment=TA_JUSTIFY,
                                   spaceAfter=8)
    italic_style = ParagraphStyle("Italic",      fontName="Helvetica-Oblique",
                                   fontSize=10, textColor=MUTED,
                                   alignment=TA_CENTER, spaceAfter=6)

    elements = []

    # Cover page
    elements.append(Spacer(1, 3*cm))
    elements.append(Paragraph("🌙 ninnAInanna", brand_style))
    elements.append(Spacer(1, 1*cm))
    elements.append(Paragraph(story.title, cover_title))
    elements.append(Spacer(1, 0.4*cm))
    elements.append(Paragraph(f"con {story.character}", cover_sub))
    if story.age_group:
        elements.append(Paragraph(story.age_group, cover_sub))
    elements.append(Spacer(1, 2*cm))
    elements.append(HRFlowable(width="60%", color=PURPLE, thickness=1))
    elements.append(PageBreak())

    # Story pages
    md = story.content_md
    for line in md.splitlines():
        line = line.strip()
        if not line:
            elements.append(Spacer(1, 0.25*cm))
        elif line.startswith("# "):
            elements.append(Paragraph(line[2:], cover_title))
            elements.append(Spacer(1, 0.3*cm))
        elif line == "---":
            elements.append(HRFlowable(width="50%", color=PURPLE, thickness=0.5))
            elements.append(Spacer(1, 0.2*cm))
        elif re.match(r"^\*[^*].*[^*]\*$", line):
            elements.append(Paragraph(line[1:-1], italic_style))
        else:
            # Strip inline markdown bold/italic
            clean = re.sub(r"\*\*(.+?)\*\*", r"\1", line)
            clean = re.sub(r"\*(.+?)\*", r"\1", clean)
            elements.append(Paragraph(clean, body_style))

    # Back cover
    elements.append(PageBreak())
    elements.append(Spacer(1, 5*cm))
    elements.append(HRFlowable(width="60%", color=PURPLE, thickness=1))
    elements.append(Spacer(1, 0.5*cm))
    elements.append(Paragraph("ninnAInanna", cover_title))
    elements.append(Paragraph("Storie personalizzate per bambini", cover_sub))

    doc.build(elements)
    return buf.getvalue()

# ── Routes ────────────────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


@app.get("/libreria", response_class=HTMLResponse)
async def libreria_page(request: Request):
    return templates.TemplateResponse("libreria.html", {"request": request})


@app.post("/genera")
async def genera(req: StoryRequest):
    def stream():
        with client.messages.stream(
            model="claude-sonnet-4-6",
            max_tokens=1024,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": build_prompt(req)}],
        ) as s:
            for text in s.text_stream:
                yield f"data: {json.dumps({'text': text})}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream")


@app.post("/pubblica")
async def pubblica(req: PublishRequest):
    title = extract_title(req.content_md)
    with Session(engine) as db:
        story = Story(
            title=title,
            character=req.character.strip(),
            content_md=req.content_md,
            language=req.language,
            age_group=req.age_group,
            tags=req.tags,
        )
        db.add(story)
        db.commit()
        db.refresh(story)
        return story_to_dict(story)


@app.get("/libreria/storie")
async def get_storie(sort: str = "likes", lang: str = "", tag: str = ""):
    with Session(engine) as db:
        q = db.query(Story)
        if lang:
            q = q.filter(Story.language == lang)
        if tag:
            q = q.filter(Story.tags.contains(tag))
        if sort == "recenti":
            q = q.order_by(Story.created_at.desc())
        else:
            q = q.order_by(Story.likes.desc(), Story.created_at.desc())
        stories = q.limit(100).all()
        return [story_to_dict(s) for s in stories]


@app.post("/libreria/{story_id}/like")
async def like_story(story_id: int):
    with Session(engine) as db:
        story = db.get(Story, story_id)
        if not story:
            raise HTTPException(404, "Storia non trovata")
        story.likes += 1
        db.commit()
        return {"likes": story.likes}


@app.get("/libreria/{story_id}/libro.pdf")
async def download_pdf(story_id: int):
    with Session(engine) as db:
        story = db.get(Story, story_id)
        if not story:
            raise HTTPException(404, "Storia non trovata")
        pdf = generate_pdf(story)
        filename = f"storia-{story.character.lower().replace(' ', '-')}.pdf"
        return Response(
            content=pdf,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )


@app.post("/interesse")
async def registra_interesse(req: InterestRequest):
    """Salva l'interesse per merchandising fisico (nessun dato del bambino)."""
    with Session(engine) as db:
        interest = MerchInterest(
            email=req.email.strip().lower(),
            tipo=req.tipo,
            character=req.character.strip(),
            story_id=req.story_id,
        )
        db.add(interest)
        db.commit()
        return {"ok": True}


@app.get("/libreria/stats")
async def stats():
    with Session(engine) as db:
        total = db.query(func.count(Story.id)).scalar()
        total_likes = db.query(func.sum(Story.likes)).scalar() or 0
        return {"total_stories": total, "total_likes": total_likes}
