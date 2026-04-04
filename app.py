import os, json, io, re
from datetime import datetime
from pathlib import Path
from typing import Annotated

import anthropic
import stripe
from fastapi import FastAPI, HTTPException, Depends, Request
from fastapi.responses import HTMLResponse, StreamingResponse, Response, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import jwt, JWTError
from passlib.context import CryptContext
from pydantic import BaseModel, EmailStr
from sqlalchemy import create_engine, Column, Integer, String, Text, DateTime, Boolean, ForeignKey, func
from sqlalchemy.orm import DeclarativeBase, Session

# ── Config ────────────────────────────────────────────────────────────────────

SECRET_KEY        = os.environ.get("SECRET_KEY", "dev-secret-change-in-production")
ALGORITHM         = "HS256"
STRIPE_SECRET_KEY = os.environ.get("STRIPE_SECRET_KEY", "")
STRIPE_WEBHOOK_SECRET = os.environ.get("STRIPE_WEBHOOK_SECRET", "")
STRIPE_PRICE_ID         = os.environ.get("STRIPE_PRICE_ID", "")   # ID abbonamento Premium
CONTINUATION_PRICE_EUR  = int(os.environ.get("CONTINUATION_PRICE_CENTS", "200"))  # €2.00 default
APP_URL                 = os.environ.get("APP_URL", "http://localhost:8000")

stripe.api_key = STRIPE_SECRET_KEY

# ── Database ──────────────────────────────────────────────────────────────────

engine = create_engine("sqlite:///stories.db", connect_args={"check_same_thread": False})


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id            = Column(Integer,  primary_key=True, index=True)
    email         = Column(String,   unique=True, nullable=False, index=True)
    password_hash = Column(String,   nullable=False)
    display_name  = Column(String,   nullable=False)
    is_premium    = Column(Boolean,  default=False)
    stripe_customer_id = Column(String, nullable=True)
    created_at    = Column(DateTime, default=datetime.utcnow)


class Story(Base):
    __tablename__ = "stories"
    id          = Column(Integer,  primary_key=True, index=True)
    title       = Column(String,   nullable=False)
    character   = Column(String,   nullable=False)
    content_md  = Column(Text,     nullable=False)
    language    = Column(String,   default="Italiano")
    age_group   = Column(String,   default="")
    tags        = Column(String,   default="")
    likes       = Column(Integer,  default=0)
    is_public   = Column(Boolean,  default=False)
    user_id     = Column(Integer,  ForeignKey("users.id"), nullable=True)
    created_at  = Column(DateTime, default=datetime.utcnow)


class StoryPreview(Base):
    """Prima puntata gratuita — sblocco a pagamento one-shot."""
    __tablename__ = "story_previews"
    id                = Column(Integer,  primary_key=True, index=True)
    prompt_json       = Column(Text,     nullable=False)   # StoryRequest serializzata
    preview_md        = Column(Text,     nullable=False)   # ~200 parole, cliffhanger
    continuation_md   = Column(Text,     nullable=True)    # seguito (generato dopo pagamento)
    is_paid           = Column(Boolean,  default=False)
    stripe_session_id = Column(String,   nullable=True)
    user_id           = Column(Integer,  ForeignKey("users.id"), nullable=True)
    created_at        = Column(DateTime, default=datetime.utcnow)


class MerchInterest(Base):
    __tablename__ = "merch_interests"
    id         = Column(Integer,  primary_key=True, index=True)
    email      = Column(String,   nullable=False)
    tipo       = Column(String,   nullable=False)
    character  = Column(String,   default="")
    story_id   = Column(Integer,  default=None)
    created_at = Column(DateTime, default=datetime.utcnow)


Base.metadata.create_all(engine)

# Dev-safe migrations (add new columns to existing tables)
from sqlalchemy import text, inspect as sa_inspect

def run_migrations():
    with engine.connect() as conn:
        inspector = sa_inspect(engine)
        tables = inspector.get_table_names()

        if "stories" in tables:
            cols = {c["name"] for c in inspector.get_columns("stories")}
            if "is_public" not in cols:
                conn.execute(text("ALTER TABLE stories ADD COLUMN is_public BOOLEAN DEFAULT 0"))
            if "user_id" not in cols:
                conn.execute(text("ALTER TABLE stories ADD COLUMN user_id INTEGER REFERENCES users(id)"))
            conn.commit()

run_migrations()

# ── Auth helpers ──────────────────────────────────────────────────────────────

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
bearer      = HTTPBearer(auto_error=False)


def hash_password(pw: str) -> str:
    return pwd_context.hash(pw)


def verify_password(pw: str, hashed: str) -> bool:
    return pwd_context.verify(pw, hashed)


def create_token(user_id: int) -> str:
    return jwt.encode({"sub": str(user_id)}, SECRET_KEY, algorithm=ALGORITHM)


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]
) -> User | None:
    if not credentials:
        return None
    try:
        payload = jwt.decode(credentials.credentials, SECRET_KEY, algorithms=[ALGORITHM])
        user_id = int(payload["sub"])
    except (JWTError, ValueError):
        return None
    with Session(engine) as db:
        return db.get(User, user_id)


def require_user(user: Annotated[User | None, Depends(get_current_user)]) -> User:
    if not user:
        raise HTTPException(401, "Autenticazione richiesta")
    return user


def require_premium(user: Annotated[User, Depends(require_user)]) -> User:
    if not user.is_premium:
        raise HTTPException(403, "Funzione riservata agli utenti Premium")
    return user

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
- Il finale deve essere sereno e invitare al sonno.
- Usa dialoghi brevi e descrizioni sensoriali per rendere la storia viva.
- Scrivi nella lingua richiesta dal genitore.
- NON includere contenuti spaventosi, violenti o inappropriati.
- Inizia direttamente con il titolo della storia (formato Markdown: # Titolo), senza preamboli."""

PREVIEW_SYSTEM_PROMPT = """Sei un narratore esperto specializzato in storie della buonanotte per bambini.
Scrivi SOLO il primo atto della storia (150-200 parole) — l'inizio coinvolgente.

Regole:
- Protagonista col nome del bambino, integra i suoi interessi, livello linguistico adeguato all'età.
- Termina BRUSCAMENTE al momento più emozionante, con "..." — lasciando tutto in sospeso.
- NON risolvere nulla. NON scrivere il finale. Chi legge deve voler sapere assolutamente cosa succede dopo.
- Inizia con # Titolo.

STOP entro 200 parole."""

CONTINUATION_SYSTEM_PROMPT = """Sei un narratore esperto. Stai completando una storia della buonanotte per bambini.
Riceverai l'inizio della storia — continua da dove si è interrotta e concludila.

Regole:
- Riprendi dal punto esatto di sospensione senza ripetere testo già scritto.
- Scrivi 200-350 parole per completare la storia.
- Risolvi l'avventura in modo caldo e soddisfacente.
- Termina con un finale sereno che invita al sonno (stelle, luna, occhi pesanti, sogni d'oro).
- Mantieni lo stesso stile, personaggi e tono dell'inizio.
- NON includere un nuovo titolo — scrivi solo la continuazione."""

# ── Pydantic models ───────────────────────────────────────────────────────────

class StoryRequest(BaseModel):
    nome: str
    eta: int
    interessi: str
    lingua: str = "Italiano"
    richiesta_speciale: str = ""


class SaveRequest(BaseModel):
    content_md: str
    character: str
    tags: str
    language: str = "Italiano"
    age_group: str = ""
    is_public: bool = False


class InterestRequest(BaseModel):
    email: str
    tipo: str
    character: str = ""
    story_id: int | None = None


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str
    display_name: str


class LoginRequest(BaseModel):
    email: EmailStr
    password: str

# ── Helpers ───────────────────────────────────────────────────────────────────

def extract_title(md: str) -> str:
    for line in md.splitlines():
        line = line.strip()
        if line.startswith("# "):
            return line[2:].strip()
    return "Storia senza titolo"


def story_to_dict(s: Story, include_content: bool = True) -> dict:
    d = {
        "id":        s.id,
        "title":     s.title,
        "character": s.character,
        "language":  s.language,
        "age_group": s.age_group,
        "tags":      [t.strip() for t in s.tags.split(",") if t.strip()],
        "likes":     s.likes,
        "is_public": s.is_public,
        "user_id":   s.user_id,
        "created_at": s.created_at.isoformat() if s.created_at else "",
        "preview":   s.content_md[:300],
    }
    if include_content:
        d["content_md"] = s.content_md
    return d


def user_to_dict(u: User) -> dict:
    return {
        "id":           u.id,
        "email":        u.email,
        "display_name": u.display_name,
        "is_premium":   u.is_premium,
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
    doc = SimpleDocTemplate(buf, pagesize=A5,
        leftMargin=2.2*cm, rightMargin=2.2*cm,
        topMargin=2.5*cm,  bottomMargin=2.2*cm)

    PURPLE = colors.HexColor("#7c3aed")
    MUTED  = colors.HexColor("#555555")
    BLACK  = colors.HexColor("#1a1a1a")

    cover_title  = ParagraphStyle("CT", fontName="Helvetica-Bold",   fontSize=20, textColor=PURPLE, alignment=TA_CENTER, spaceAfter=8)
    cover_sub    = ParagraphStyle("CS", fontName="Helvetica",         fontSize=11, textColor=MUTED,  alignment=TA_CENTER, spaceAfter=4)
    brand_style  = ParagraphStyle("BR", fontName="Helvetica-Oblique", fontSize=9,  textColor=MUTED,  alignment=TA_CENTER)
    body_style   = ParagraphStyle("BD", fontName="Helvetica",         fontSize=11, textColor=BLACK,  leading=17, alignment=TA_JUSTIFY, spaceAfter=8)
    italic_style = ParagraphStyle("IT", fontName="Helvetica-Oblique", fontSize=10, textColor=MUTED,  alignment=TA_CENTER, spaceAfter=6)

    els = []
    els += [Spacer(1, 3*cm), Paragraph("🌙 ninnAInanna", brand_style), Spacer(1, 1*cm),
            Paragraph(story.title, cover_title), Spacer(1, 0.4*cm),
            Paragraph(f"con {story.character}", cover_sub)]
    if story.age_group:
        els.append(Paragraph(story.age_group, cover_sub))
    els += [Spacer(1, 2*cm), HRFlowable(width="60%", color=PURPLE, thickness=1), PageBreak()]

    for line in story.content_md.splitlines():
        line = line.strip()
        if not line:                               els.append(Spacer(1, 0.25*cm))
        elif line.startswith("# "):               els.append(Paragraph(line[2:], cover_title))
        elif line == "---":                        els.append(HRFlowable(width="50%", color=PURPLE, thickness=0.5))
        elif re.match(r"^\*[^*].*[^*]\*$", line): els.append(Paragraph(line[1:-1], italic_style))
        else:
            clean = re.sub(r"\*\*(.+?)\*\*", r"\1", re.sub(r"\*(.+?)\*", r"\1", line))
            els.append(Paragraph(clean, body_style))

    els += [PageBreak(), Spacer(1, 5*cm), HRFlowable(width="60%", color=PURPLE, thickness=1),
            Spacer(1, 0.5*cm), Paragraph("ninnAInanna", cover_title),
            Paragraph("Storie personalizzate per bambini", cover_sub)]

    doc.build(els)
    return buf.getvalue()

# ── Auth routes ───────────────────────────────────────────────────────────────

@app.post("/auth/register")
async def register(req: RegisterRequest):
    with Session(engine) as db:
        if db.query(User).filter(User.email == req.email).first():
            raise HTTPException(400, "Email già registrata")
        user = User(email=req.email, password_hash=hash_password(req.password),
                    display_name=req.display_name)
        db.add(user)
        db.commit()
        db.refresh(user)
        return {"token": create_token(user.id), "user": user_to_dict(user)}


@app.post("/auth/login")
async def login(req: LoginRequest):
    with Session(engine) as db:
        user = db.query(User).filter(User.email == req.email).first()
        if not user or not verify_password(req.password, user.password_hash):
            raise HTTPException(401, "Email o password errati")
        return {"token": create_token(user.id), "user": user_to_dict(user)}


@app.get("/auth/me")
async def me(user: Annotated[User, Depends(require_user)]):
    return user_to_dict(user)

# ── Page routes ───────────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


@app.get("/libreria", response_class=HTMLResponse)
async def libreria_page(request: Request):
    return templates.TemplateResponse("libreria.html", {"request": request})


@app.get("/profilo", response_class=HTMLResponse)
async def profilo_page(request: Request):
    return templates.TemplateResponse("profilo.html", {"request": request})

# ── Story routes ──────────────────────────────────────────────────────────────

@app.post("/genera")
async def genera(req: StoryRequest):
    def stream():
        try:
            with client.messages.stream(
                model="claude-sonnet-4-6", max_tokens=1024, system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": _build_prompt(req)}],
            ) as s:
                for text in s.text_stream:
                    yield f"data: {json.dumps({'text': text})}\n\n"
            yield "data: [DONE]\n\n"
        except Exception as e:
            yield f"data: {json.dumps({'error': str(e)})}\n\n"
    return StreamingResponse(stream(), media_type="text/event-stream")


def _build_prompt(req: StoryRequest) -> str:
    lines = [f"**Nome del bambino:** {req.nome}", f"**Età:** {req.eta} anni",
             f"**Interessi:** {req.interessi}", f"**Lingua della storia:** {req.lingua}"]
    if req.richiesta_speciale.strip():
        lines.append(f"**Richiesta speciale del genitore:** {req.richiesta_speciale}")
    return "\n".join(lines + ["", "Scrivi la storia della buonanotte."])


@app.post("/genera/anteprima")
async def genera_anteprima(req: StoryRequest,
                           user: Annotated[User | None, Depends(get_current_user)]):
    """Genera la prima parte della storia (gratuita) e salva il preview nel DB."""
    prompt = _build_prompt(req)
    collected = []

    def stream():
        with client.messages.stream(
            model="claude-sonnet-4-6", max_tokens=512,
            system=PREVIEW_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": prompt}],
        ) as s:
            for text in s.text_stream:
                collected.append(text)
                yield f"data: {json.dumps({'text': text})}\n\n"

        # Salva il preview nel DB e restituisce l'ID come evento finale
        preview_md = "".join(collected)
        with Session(engine) as db:
            prev = StoryPreview(
                prompt_json=req.model_dump_json(),
                preview_md=preview_md,
                user_id=user.id if user else None,
            )
            db.add(prev); db.commit(); db.refresh(prev)
            preview_id = prev.id

        yield f"data: {json.dumps({'preview_id': preview_id})}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream")


@app.post("/pagamento/sblocca/{preview_id}")
async def sblocca_checkout(preview_id: int,
                           user: Annotated[User | None, Depends(get_current_user)]):
    """Crea una Stripe Checkout Session one-shot per sbloccare il seguito."""
    if not STRIPE_SECRET_KEY:
        raise HTTPException(503, "Pagamenti non configurati")

    with Session(engine) as db:
        prev = db.get(StoryPreview, preview_id)
        if not prev:
            raise HTTPException(404, "Anteprima non trovata")
        if prev.is_paid:
            raise HTTPException(400, "Già sbloccata")

    req_data = json.loads(prev.prompt_json) if isinstance(prev.prompt_json, str) else prev.prompt_json
    child_name = req_data.get("nome", "il tuo bambino")

    session = stripe.checkout.Session.create(
        payment_method_types=["card"],
        line_items=[{
            "price_data": {
                "currency": "eur",
                "product_data": {
                    "name": f"🌙 Continua la storia di {child_name}",
                    "description": "Sblocca il finale della storia personalizzata",
                },
                "unit_amount": CONTINUATION_PRICE_EUR,
            },
            "quantity": 1,
        }],
        mode="payment",
        success_url=f"{APP_URL}/?seguito={preview_id}&session={{CHECKOUT_SESSION_ID}}",
        cancel_url=f"{APP_URL}/",
        metadata={"preview_id": str(preview_id)},
    )
    return {"checkout_url": session.url}


@app.get("/genera/seguito/{preview_id}")
async def genera_seguito(preview_id: int, session_id: str):
    """Verifica il pagamento Stripe e genera + streamma il seguito della storia."""
    with Session(engine) as db:
        prev = db.get(StoryPreview, preview_id)
        if not prev:
            raise HTTPException(404, "Anteprima non trovata")

        # Verifica pagamento (evita di richiamare Stripe se già marcato)
        if not prev.is_paid:
            if not session_id or not STRIPE_SECRET_KEY:
                raise HTTPException(402, "Pagamento richiesto")
            try:
                stripe_session = stripe.checkout.Session.retrieve(session_id)
                if stripe_session.payment_status != "paid":
                    raise HTTPException(402, "Pagamento non completato")
                prev.is_paid = True
                prev.stripe_session_id = session_id
                db.commit()
            except stripe.StripeError:
                raise HTTPException(402, "Errore nella verifica del pagamento")

        # Se già generato in precedenza, restituisce il cached
        if prev.continuation_md:
            def stream_cached():
                chunk_size = 50
                text = prev.continuation_md
                for i in range(0, len(text), chunk_size):
                    yield f"data: {json.dumps({'text': text[i:i+chunk_size]})}\n\n"
                yield "data: [DONE]\n\n"
            return StreamingResponse(stream_cached(), media_type="text/event-stream")

        # Genera il seguito
        req_data = StoryRequest(**json.loads(prev.prompt_json))
        context_msg = f"Ecco l'inizio della storia:\n\n{prev.preview_md}\n\nContinua e concludi la storia."
        collected = []

        def stream():
            with client.messages.stream(
                model="claude-sonnet-4-6", max_tokens=700,
                system=CONTINUATION_SYSTEM_PROMPT,
                messages=[{"role": "user", "content": context_msg}],
            ) as s:
                for text in s.text_stream:
                    collected.append(text)
                    yield f"data: {json.dumps({'text': text})}\n\n"

            continuation = "".join(collected)
            with Session(engine) as db2:
                p = db2.get(StoryPreview, preview_id)
                if p:
                    p.continuation_md = continuation
                    db2.commit()

            yield "data: [DONE]\n\n"

        return StreamingResponse(stream(), media_type="text/event-stream")


@app.post("/salva")
async def salva(req: SaveRequest, user: Annotated[User, Depends(require_premium)]):
    """Salva una storia nel profilo (solo utenti Premium)."""
    with Session(engine) as db:
        story = Story(
            title=extract_title(req.content_md), character=req.character.strip(),
            content_md=req.content_md, language=req.language,
            age_group=req.age_group, tags=req.tags,
            is_public=req.is_public, user_id=user.id,
        )
        db.add(story); db.commit(); db.refresh(story)
        return story_to_dict(story)


@app.post("/pubblica")
async def pubblica(req: SaveRequest,
                   user: Annotated[User | None, Depends(get_current_user)]):
    """Pubblica una storia in libreria (gratuito, anche anonimo)."""
    with Session(engine) as db:
        story = Story(
            title=extract_title(req.content_md), character=req.character.strip(),
            content_md=req.content_md, language=req.language,
            age_group=req.age_group, tags=req.tags,
            is_public=True, user_id=user.id if user else None,
        )
        db.add(story); db.commit(); db.refresh(story)
        return story_to_dict(story)


@app.get("/profilo/storie")
async def profilo_storie(user: Annotated[User, Depends(require_user)]):
    with Session(engine) as db:
        stories = (db.query(Story).filter(Story.user_id == user.id)
                   .order_by(Story.created_at.desc()).all())
        return [story_to_dict(s) for s in stories]


@app.patch("/profilo/storie/{story_id}/visibilita")
async def toggle_visibilita(story_id: int, body: dict,
                             user: Annotated[User, Depends(require_user)]):
    with Session(engine) as db:
        story = db.get(Story, story_id)
        if not story or story.user_id != user.id:
            raise HTTPException(404, "Storia non trovata")
        story.is_public = body.get("is_public", story.is_public)
        db.commit()
        return {"is_public": story.is_public}


@app.delete("/profilo/storie/{story_id}")
async def delete_story(story_id: int, user: Annotated[User, Depends(require_user)]):
    with Session(engine) as db:
        story = db.get(Story, story_id)
        if not story or story.user_id != user.id:
            raise HTTPException(404, "Storia non trovata")
        db.delete(story); db.commit()
        return {"ok": True}


@app.get("/libreria/storie")
async def get_storie(sort: str = "likes", lang: str = "", tag: str = ""):
    with Session(engine) as db:
        q = db.query(Story).filter(Story.is_public == True)
        if lang: q = q.filter(Story.language == lang)
        if tag:  q = q.filter(Story.tags.contains(tag))
        q = q.order_by(Story.created_at.desc() if sort == "recenti"
                       else (Story.likes.desc(), Story.created_at.desc()))
        return [story_to_dict(s) for s in q.limit(100).all()]


@app.post("/libreria/{story_id}/like")
async def like_story(story_id: int):
    with Session(engine) as db:
        story = db.get(Story, story_id)
        if not story: raise HTTPException(404)
        story.likes += 1; db.commit()
        return {"likes": story.likes}


@app.get("/libreria/{story_id}/libro.pdf")
async def download_pdf(story_id: int):
    with Session(engine) as db:
        story = db.get(Story, story_id)
        if not story: raise HTTPException(404)
        pdf = generate_pdf(story)
        fn = f"storia-{story.character.lower().replace(' ', '-')}.pdf"
        return Response(content=pdf, media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="{fn}"'})


@app.get("/libreria/stats")
async def stats():
    with Session(engine) as db:
        return {
            "total_stories": db.query(func.count(Story.id)).filter(Story.is_public == True).scalar(),
            "total_likes":   db.query(func.sum(Story.likes)).scalar() or 0,
        }


@app.post("/interesse")
async def registra_interesse(req: InterestRequest):
    with Session(engine) as db:
        db.add(MerchInterest(email=req.email.strip().lower(), tipo=req.tipo,
                             character=req.character.strip(), story_id=req.story_id))
        db.commit()
        return {"ok": True}

# ── Stripe routes ─────────────────────────────────────────────────────────────

@app.post("/pagamento/checkout")
async def create_checkout(user: Annotated[User, Depends(require_user)]):
    if not STRIPE_SECRET_KEY:
        raise HTTPException(503, "Pagamenti non configurati")
    if user.is_premium:
        raise HTTPException(400, "Sei già Premium")

    with Session(engine) as db:
        u = db.get(User, user.id)
        # Crea o recupera customer Stripe
        if not u.stripe_customer_id:
            customer = stripe.Customer.create(email=u.email, name=u.display_name)
            u.stripe_customer_id = customer.id
            db.commit()
        customer_id = u.stripe_customer_id

    session = stripe.checkout.Session.create(
        customer=customer_id,
        payment_method_types=["card"],
        line_items=[{"price": STRIPE_PRICE_ID, "quantity": 1}],
        mode="subscription",
        success_url=f"{APP_URL}/profilo?premium=1",
        cancel_url=f"{APP_URL}/profilo?premium=0",
        metadata={"user_id": str(user.id)},
    )
    return {"checkout_url": session.url}


@app.post("/pagamento/webhook")
async def stripe_webhook(request: Request):
    payload = await request.body()
    sig = request.headers.get("stripe-signature", "")
    try:
        event = stripe.Webhook.construct_event(payload, sig, STRIPE_WEBHOOK_SECRET)
    except Exception:
        raise HTTPException(400, "Webhook non valido")

    if event["type"] in ("checkout.session.completed", "invoice.paid"):
        session = event["data"]["object"]
        meta = session.get("metadata", {})

        # Abbonamento Premium
        user_id = int(meta.get("user_id", 0))
        if user_id:
            with Session(engine) as db:
                user = db.get(User, user_id)
                if user:
                    user.is_premium = True
                    db.commit()

        # One-shot sblocco seguito
        preview_id = int(meta.get("preview_id", 0))
        if preview_id:
            with Session(engine) as db:
                prev = db.get(StoryPreview, preview_id)
                if prev:
                    prev.is_paid = True
                    prev.stripe_session_id = session.get("id")
                    db.commit()

    return {"ok": True}
