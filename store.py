"""One document per person. MongoDB when MONGODB_URI has a password, otherwise a local SQLite file.

{_id: "neha", name, first_at, last_at, cards: how many times they sent their card,
 tensions: [{text, at}],
 film:    {finished, seconds},
 game:    {plays, best, tries: [{score, cuts, broke, at}]},
 matki:   [{picks, at}],
 replies: [{text, at}],
 invited: time a personal link was made}

Everything here is what the person chose to send with "Bhej do"; nothing is saved before that.
"""
import json, os, pathlib, re, sqlite3, sys, time
from contextlib import closing
from urllib.parse import quote_plus, unquote

PLACEHOLDER = "<db_password>"
KEEP = 200  # newest entries kept in each list


def key(name):
    return name.casefold()


class People:
    """What can happen to a person. Subclasses only know how to save it."""

    def _seen(self, name, at=None, **ops):
        at = at or int(time.time())
        ops.setdefault("max", {})["last_at"] = at
        self._update(key(name), {"name": name}, {"first_at": at}, **ops)

    def card(self, name, tension="", film=None, tries=(), picks=None, text="", at=None, cards=1):
        at = at or int(time.time())
        tries = [{**t, "at": t.get("at") or at} for t in tries]
        inc, top, push = {"cards": cards}, {}, {}
        if tension:
            push["tensions"] = [{"text": tension, "at": at}]
        if film:
            top["film.seconds"], top["film.finished"] = film["seconds"], film["finished"]
        if tries:
            inc["game.plays"], top["game.best"], push["game.tries"] = len(tries), max(t["score"] for t in tries), tries
        if picks:
            push["matki"] = [{"picks": picks, "at": at}]
        if text:
            push["replies"] = [{"text": text, "at": at}]
        self._seen(name, at, inc=inc, max=top, push=push)

    def invite(self, name, at=None):
        self._update(key(name), {}, {"name": name}, max={"invited": at or int(time.time())})


class Mongo(People):
    def __init__(self, uri):
        from pymongo import MongoClient
        name = os.environ.get("MONGODB_COLLECTION") or "new-year"
        self.client = MongoClient(uri, serverSelectionTimeoutMS=8000, appname="new-year-2027")
        self.client.admin.command("ping")
        db = os.environ.get("MONGODB_DB") or self._find(name)
        self.c = self.client[db][name]
        self.label = f"MongoDB ({db} / {name})"
        self._upgrade()

    def _find(self, name):
        """The database that already has the collection; else a new one of the same name."""
        for db in self.client.list_database_names():
            if db not in ("admin", "local", "config") and name in self.client[db].list_collection_names():
                return db
        return "new-year"

    def _upgrade(self):
        """Fold the first version's documents (one per event, marked by "kind") into the people."""
        for d in list(self.c.find({"kind": {"$exists": True}}).sort("at", 1)):
            name, at = d.get("name") or "Bina naam", d.get("at")
            match d["kind"]:
                case "login": self.card(name, at=at, cards=0)
                case "score": self.card(name, tries=[{"score": d["score"]}], at=at, cards=0)
                case "visit": self.card(name, picks=d["picks"], at=at, cards=0)
                case "reply": self.card(name, text=d["text"], at=at, cards=0)
                case "invite": self.invite(name, at)
                case _: continue
            self.c.delete_one({"_id": d["_id"]})
        if "kind_1_picks_1" in self.c.index_information():
            self.c.drop_index("kind_1_picks_1")

    def _update(self, k, set, first, inc=None, max=None, push=None):
        ops = {"$set": set, "$setOnInsert": first, "$inc": inc, "$max": max,
               "$push": push and {f: {"$each": v, "$slice": -KEEP} for f, v in push.items()}}
        self.c.update_one({"_id": k}, {o: v for o, v in ops.items() if v}, upsert=True)

    def count(self):
        return self.c.count_documents({})

    def all(self):
        return list(self.c.find({"kind": {"$exists": False}}))

    def remove(self, k):
        self.c.delete_one({"_id": k})

    def uninvite(self, k):
        self.c.update_one({"_id": k}, {"$unset": {"invited": ""}})
        self.c.delete_one({"_id": k, "last_at": {"$exists": False}})


class Sqlite(People):
    def __init__(self, path):
        self.path, self.label = path, f"local file ({path})"
        with closing(self._con()) as con, con:
            con.execute("CREATE TABLE IF NOT EXISTS people(id TEXT PRIMARY KEY, doc TEXT)")

    def _con(self):
        return sqlite3.connect(self.path, timeout=10)

    def _change(self, k, change):
        with closing(self._con()) as con, con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT doc FROM people WHERE id=?", (k,)).fetchone()
            doc = change(json.loads(row[0]) if row else None)
            if doc:
                con.execute("REPLACE INTO people VALUES(?,?)", (k, json.dumps(doc)))
            else:
                con.execute("DELETE FROM people WHERE id=?", (k,))

    def _update(self, k, set, first, inc=None, max=None, push=None):
        def change(doc):
            doc = {**(doc or {"_id": k, **first}), **set}
            for op, fields in (("inc", inc), ("max", max), ("push", push)):
                for path, v in (fields or {}).items():
                    *up, last = path.split(".")
                    at = doc
                    for p in up:
                        at = at.setdefault(p, {})
                    if op == "inc":
                        at[last] = at.get(last, 0) + v
                    elif op == "max":
                        at[last] = v if at.get(last) is None or v > at[last] else at[last]
                    else:
                        at[last] = (at.get(last, []) + v)[-KEEP:]
            return doc
        self._change(k, change)

    def count(self):
        with closing(self._con()) as con:
            return con.execute("SELECT count(*) FROM people").fetchone()[0]

    def all(self):
        with closing(self._con()) as con:
            return [json.loads(d) for d, in con.execute("SELECT doc FROM people")]

    def remove(self, k):
        self._change(k, lambda doc: None)

    def uninvite(self, k):
        def change(doc):
            if doc:
                doc.pop("invited", None)
            return doc if doc and "last_at" in doc else None
        self._change(k, change)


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
