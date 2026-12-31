"""Happy New Year 2027: the greeting page, plus an admin screen for the names."""
import os, pathlib, secrets

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel, Field

from store import connect

HERE = pathlib.Path(__file__).parent
USER = os.environ.get("ADMIN_USER", "admin")
PASSWORD = os.environ.get("ADMIN_PASSWORD")
if not PASSWORD:
    PASSWORD = secrets.token_urlsafe(9)
    print(f"\n  Admin login -> user: {USER}  password: {PASSWORD}\n", flush=True)
CARDS, MAX_PEOPLE = 15, 20000

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
basic = HTTPBasic()


store = connect()
print(f"  Data: {store.label}", flush=True)


def admin(who: HTTPBasicCredentials = Depends(basic)):
    ok = secrets.compare_digest(who.username.encode(), USER.encode())
    ok &= secrets.compare_digest(who.password.encode(), PASSWORD.encode())
    if not ok:
        raise HTTPException(401, "Galat login", {"WWW-Authenticate": "Basic"})


def from_admin_page(x_admin: str = Header("")):
    """Other sites cannot send this header, so they cannot change data with the admin's login."""
    if x_admin != "1":
        raise HTTPException(403)


def clean(name: str) -> str:
    return " ".join("".join(ch for ch in name if ch.isprintable()).split())[:28]


def person(who) -> str:
    """The cleaned name; refuses names without a letter, and new people once the store is full."""
    name = clean(who.name)
    if not any(ch.isalpha() for ch in name):
        raise HTTPException(422)
    if store.count() >= MAX_PEOPLE:
        raise HTTPException(503)
    return name


def words(text: str) -> str:
    return "".join(ch for ch in text if ch.isprintable() or ch == "\n").strip()


class Film(BaseModel):
    finished: bool = False
    seconds: int = Field(0, ge=0, le=60)


class Try(BaseModel):
    score: int = Field(ge=0, le=500)
    cuts: int = Field(0, ge=0, le=500)
    broke: int = Field(0, ge=0, le=500)
    at: int = Field(0, ge=0, le=4102444800)


class Card(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    text: str = Field("", max_length=300)
    tension: str = Field("", max_length=40)
    film: Film | None = None
    tries: list[Try] = Field([], max_length=100)
    picks: list[int] | None = Field(None, min_length=3, max_length=3)


class Invite(BaseModel):
    names: str = Field(max_length=20000)


@app.get("/", response_class=HTMLResponse)
def page():
    html = (HERE / "static" / "index.html").read_text("utf-8")
    html = html.replace("<head>", "<head><script>window.NY_ONLINE=true</script>", 1)
    return HTMLResponse(html, headers={"Cache-Control": "no-cache"})


@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.post("/api/card")
def card(c: Card):
    """Everything about one person, sent when they press "Bhej do"."""
    if c.picks and (len(set(c.picks)) != 3 or not all(0 <= n < CARDS for n in c.picks)):
        raise HTTPException(422)
    store.card(person(c), words(c.tension), c.film and c.film.model_dump(), [t.model_dump() for t in c.tries], c.picks, words(c.text))
    return {"ok": True}


@app.get("/admin", dependencies=[Depends(admin)])
def admin_page():
    return FileResponse(HERE / "static" / "admin.html", headers={"X-Frame-Options": "DENY", "Cache-Control": "no-store"})


@app.get("/api/admin/data", dependencies=[Depends(admin)])
def data():
    return {"people": store.all(), "where": store.label}


@app.post("/api/admin/invites", dependencies=[Depends(admin), Depends(from_admin_page)])
def add(i: Invite):
    names = [n for n in map(clean, i.names.replace(",", "\n").splitlines()) if n]
    for n in names[:500]:
        store.invite(n)
    return {"ok": True}


@app.delete("/api/admin/person", dependencies=[Depends(admin), Depends(from_admin_page)])
def remove(id: str):
    store.remove(id)
    return {"ok": True}


@app.delete("/api/admin/invites", dependencies=[Depends(admin), Depends(from_admin_page)])
def uninvite(id: str):
    store.uninvite(id)
    return {"ok": True}
