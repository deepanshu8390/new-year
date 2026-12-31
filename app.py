"""Happy New Year 2027: the greeting page, plus an admin screen for the names."""
import csv, io, os, pathlib, secrets, time

from fastapi import Depends, FastAPI, Header, HTTPException, Response
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel, Field

from store import KINDS, connect

HERE = pathlib.Path(__file__).parent
USER = os.environ.get("ADMIN_USER", "admin")
PASSWORD = os.environ.get("ADMIN_PASSWORD")
if not PASSWORD:
    PASSWORD = secrets.token_urlsafe(9)
    print(f"\n  Admin login -> user: {USER}  password: {PASSWORD}\n", flush=True)
CARDS, MAX_ROWS = 15, 20000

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


class Matki(BaseModel):
    name: str = Field("", max_length=60)
    picks: list[int] = Field(min_length=3, max_length=3)


class Login(BaseModel):
    name: str = Field(min_length=1, max_length=60)


class Score(Login):
    score: int = Field(ge=0, le=500)


class Reply(BaseModel):
    name: str = Field("", max_length=60)
    text: str = Field(min_length=1, max_length=300)


class Invite(BaseModel):
    names: str = Field(max_length=20000)


@app.get("/", response_class=HTMLResponse)
def page():
    html = (HERE / "static" / "index.html").read_text("utf-8")
    return html.replace("<head>", "<head><script>window.NY_ONLINE=true</script>", 1)


@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.post("/api/login")
def login(who: Login):
    name = clean(who.name)
    if not any(ch.isalpha() for ch in name):
        raise HTTPException(422)
    if store.count("login") < MAX_ROWS:
        store.login(name)
    return {"ok": True}


@app.post("/api/score")
def score(s: Score):
    name = clean(s.name)
    if not any(ch.isalpha() for ch in name):
        raise HTTPException(422)
    if store.count("score") < MAX_ROWS:
        store.score(name, s.score)
    return {"ok": True}


@app.post("/api/matki")
def matki(m: Matki):
    if len(set(m.picks)) != 3 or not all(0 <= p < CARDS for p in m.picks):
        raise HTTPException(422)
    if store.count("visit") < MAX_ROWS:
        store.add("visit", {"name": clean(m.name), "picks": m.picks})
    return {"ok": True}


@app.post("/api/reply")
def reply(r: Reply):
    text = "".join(ch for ch in r.text if ch.isprintable() or ch == "\n").strip()
    if not text:
        raise HTTPException(422)
    if store.count("reply") >= MAX_ROWS:
        raise HTTPException(503)
    store.add("reply", {"name": clean(r.name), "text": text})
    return {"ok": True}


@app.get("/admin", dependencies=[Depends(admin)])
def admin_page():
    return FileResponse(HERE / "static" / "admin.html", headers={"X-Frame-Options": "DENY", "Cache-Control": "no-store"})


@app.get("/api/admin/data", dependencies=[Depends(admin)])
def data():
    return {"logins": sorted(store.all("login"), key=lambda r: -r["at"]), "scores": sorted(store.all("score"), key=lambda r: (-r["score"], r["at"])),
            "visits": store.all("visit"), "invites": store.all("invite"), "replies": store.all("reply"), "where": store.label}


@app.post("/api/admin/invites", dependencies=[Depends(admin), Depends(from_admin_page)])
def add(i: Invite):
    names = [n for n in map(clean, i.names.replace(",", "\n").splitlines()) if n]
    for n in names[:500]:
        store.add_invite(n)
    return {"ok": True}


@app.delete("/api/admin/{kind}/{row}", dependencies=[Depends(admin), Depends(from_admin_page)])
def remove(kind: str, row: str):
    if kind not in KINDS:
        raise HTTPException(404)
    store.remove(kind, row)
    return {"ok": True}


@app.get("/api/admin/names.csv", dependencies=[Depends(admin)])
def export():
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["name", "last login", "times"])
    for r in sorted(store.all("login"), key=lambda r: r["at"]):
        n = r["name"]
        w.writerow(["'" + n if n[:1] in "=+-@" else n, time.strftime("%Y-%m-%d %H:%M", time.localtime(r["at"])), r["times"]])
    return Response("\ufeff" + out.getvalue(), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=names.csv"})
