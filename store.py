"""Where names, matki results, links and replies are kept.

MongoDB when MONGODB_URI and its password are set, otherwise a local SQLite file.
In MongoDB everything is in one collection; the "kind" field says what a document is.
"""
import json, os, pathlib, re, secrets, sqlite3, sys, time
from contextlib import closing
from urllib.parse import quote_plus, unquote

KINDS = ("login", "score", "visit", "invite", "reply")
PLACEHOLDER = "<db_password>"


class Mongo:
    def __init__(self, uri):
        from pymongo import MongoClient
        name = os.environ.get("MONGODB_COLLECTION") or "new-year"
        self.client = MongoClient(uri, serverSelectionTimeoutMS=8000, appname="new-year-2027")
        self.client.admin.command("ping")
        db = os.environ.get("MONGODB_DB") or self._find(name)
        self.c = self.client[db][name]
        self.c.create_index([("kind", 1), ("picks", 1)])
        self.label = f"MongoDB ({db} / {name})"

    def _find(self, name):
        """The database that already has the collection; else a new one of the same name."""
        for db in self.client.list_database_names():
            if db not in ("admin", "local", "config") and name in self.client[db].list_collection_names():
                return db
        return "new-year"

    def add(self, kind, doc):
        self.c.insert_one({"kind": kind, **doc, "at": int(time.time())})

    def add_invite(self, name):
        self.c.update_one({"kind": "invite", "name": name}, {"$setOnInsert": {"at": int(time.time())}}, upsert=True)

    def login(self, name):
        """One entry per person: the last time they came, and how many times."""
        self.c.update_one({"kind": "login", "key": name.casefold()},
                          {"$set": {"name": name, "at": int(time.time())}, "$inc": {"times": 1}}, upsert=True)

    def score(self, name, score):
        """One entry per person: their best score, and how many times they played."""
        self.c.update_one({"kind": "score", "key": name.casefold()},
                          {"$set": {"name": name, "at": int(time.time())}, "$max": {"score": score}, "$inc": {"plays": 1}}, upsert=True)

    def count(self, kind, pick=None):
        return self.c.count_documents({"kind": kind} if pick is None else {"kind": kind, "picks": pick})

    def all(self, kind):
        return [{"id": str(d.pop("_id")), **d} for d in self.c.find({"kind": kind}, {"kind": 0}).sort("_id", -1)]

    def remove(self, kind, row):
        from bson import ObjectId
        if ObjectId.is_valid(row):
            self.c.delete_one({"_id": ObjectId(row), "kind": kind})


class Sqlite:
    def __init__(self, path):
        self.path, self.label = path, f"local file ({path})"
        with closing(self._con()) as con, con:
            con.execute("CREATE TABLE IF NOT EXISTS entries(n INTEGER PRIMARY KEY, id TEXT UNIQUE, kind TEXT, doc TEXT)")

    def _con(self):
        return sqlite3.connect(self.path, timeout=10)

    def add(self, kind, doc):
        with closing(self._con()) as con, con:
            con.execute("INSERT INTO entries(id,kind,doc) VALUES(?,?,?)",
                        (secrets.token_hex(12), kind, json.dumps({**doc, "at": int(time.time())})))

    def add_invite(self, name):
        if name not in [i["name"] for i in self.all("invite")]:
            self.add("invite", {"name": name})

    def login(self, name):
        old = next((r for r in self.all("login") if r["key"] == name.casefold()), None)
        if old:
            self.remove("login", old["id"])
        self.add("login", {"key": name.casefold(), "name": name, "times": old["times"] + 1 if old else 1})

    def score(self, name, score):
        old = next((r for r in self.all("score") if r["key"] == name.casefold()), None)
        if old:
            self.remove("score", old["id"])
        self.add("score", {"key": name.casefold(), "name": name, "score": max(score, old["score"] if old else 0),
                           "plays": old["plays"] + 1 if old else 1})

    def count(self, kind, pick=None):
        rows = self.all(kind)
        return len(rows) if pick is None else sum(pick in r["picks"] for r in rows)

    def all(self, kind):
        with closing(self._con()) as con:
            return [{**json.loads(d), "id": i} for i, d in
                    con.execute("SELECT id,doc FROM entries WHERE kind=? ORDER BY n DESC", (kind,))]

    def remove(self, kind, row):
        with closing(self._con()) as con, con:
            con.execute("DELETE FROM entries WHERE id=? AND kind=?", (row, kind))


def tidy(uri):
    """Accept a password typed straight into the link: drop <>, escape characters like @ and #."""
    m = re.match(r"(mongodb(?:\+srv)?://[^:/@]+:)(.*)@([^@]+)$", uri.strip())
    if not m:
        return uri.strip()
    password = m[2][1:-1] if m[2][:1] == "<" and m[2][-1:] == ">" else m[2]
    return m[1] + quote_plus(unquote(password)) + "@" + m[3]


def connect():
    uri, password = os.environ.get("MONGODB_URI", ""), os.environ.get("MONGODB_PASSWORD", "")
    if PLACEHOLDER in uri:
        uri = uri.replace(PLACEHOLDER, quote_plus(password)) if password else ""
    uri = tidy(uri)
    if not uri:
        here = pathlib.Path(__file__).parent
        print("\n  .env mein Atlas ka password nahi mila, isliye data abhi local file mein save hoga.", flush=True)
        return Sqlite(os.environ.get("NY_DB") or str(here / "names.db"))
    from pymongo.errors import OperationFailure, PyMongoError
    try:
        return Mongo(uri)
    except OperationFailure as e:
        sys.exit(f"\n  MongoDB ne login nahi maana. .env mein password aur Atlas ka user check karo. (code {e.code})\n")
    except PyMongoError as e:
        sys.exit("\n  MongoDB tak nahi pahunch paaye. Atlas > Network Access mein apna IP add karo, aur internet check karo."
                 f" ({type(e).__name__})\n")
