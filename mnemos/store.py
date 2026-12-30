"""SQLite is the authoritative, append-only memory history."""
import hashlib
import json
import math
import re
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

KINDS = ("note", "document", "conversation", "decision", "idea")
STOP = set("the a an and is are to in for of on with that this it from as was were be by or at my i we you have has will".split())
DIM = 384


def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def normalize_date(value):
    if not value:
        return now()
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat(timespec="microseconds")


def tokens(text):
    return [w for w in re.findall(r"[\w-]+", text.lower()) if len(w) > 1 and w not in STOP]


def vector(text):
    v = [0.0] * DIM
    for word in tokens(text):
        h = hashlib.blake2b(word.encode(), digest_size=8).digest()
        v[int.from_bytes(h, "big") % DIM] += 1 if h[0] % 2 else -1
    length = math.sqrt(sum(x*x for x in v)) or 1
    return [x / length for x in v]


def cosine(a, b):
    return sum(x*y for x, y in zip(a, b))


class Store:
    def __init__(self, path):
        self.path = str(path)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as c:
            c.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS memories (
              id TEXT PRIMARY KEY, root_id TEXT NOT NULL, parent_id TEXT,
              title TEXT NOT NULL, body TEXT NOT NULL, kind TEXT NOT NULL,
              tags TEXT NOT NULL, source TEXT NOT NULL, occurred_at TEXT NOT NULL,
              recorded_at TEXT NOT NULL, deleted INTEGER NOT NULL DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS history_idx ON memories(root_id, recorded_at);
            CREATE TABLE IF NOT EXISTS links (
              source_id TEXT NOT NULL, target_id TEXT NOT NULL, relation TEXT NOT NULL,
              recorded_at TEXT NOT NULL, PRIMARY KEY(source_id,target_id,relation)
            );
            """)

    @contextmanager
    def connect(self):
        c = sqlite3.connect(self.path, timeout=15)
        c.row_factory = sqlite3.Row
        try:
            with c:
                yield c
        finally:
            c.close()

    @staticmethod
    def decode(row):
        item = dict(row)
        item["tags"] = json.loads(item["tags"])
        return item

    def add(self, data, root=None, deleted=False):
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            parent = None
            if root:
                prev = c.execute("SELECT * FROM memories WHERE root_id=? ORDER BY recorded_at DESC, rowid DESC LIMIT 1", (root,)).fetchone()
                if not prev or prev["deleted"]:
                    raise KeyError(root)
                parent = prev["id"]
                data = {**self.decode(prev), **data}
            mid = str(uuid.uuid4())
            item = dict(id=mid, root_id=root or mid, parent_id=parent,
                        title=data["title"], body=data["body"], kind=data["kind"],
                        tags=list(dict.fromkeys(t.strip().lower() for t in data.get("tags", []) if t.strip())),
                        source=data.get("source", ""), occurred_at=normalize_date(data.get("occurred_at")),
                        recorded_at=now(), deleted=int(deleted))
            c.execute("INSERT INTO memories VALUES(:id,:root_id,:parent_id,:title,:body,:kind,:tags,:source,:occurred_at,:recorded_at,:deleted)",
                      {**item, "tags": json.dumps(item["tags"])})
        return item

    def list(self, as_of=None, kind=None):
        cutoff = normalize_date(as_of)
        with self.connect() as c:
            rows = c.execute("""SELECT * FROM (
               SELECT *, ROW_NUMBER() OVER(PARTITION BY root_id ORDER BY recorded_at DESC, rowid DESC) AS rank
               FROM memories WHERE recorded_at <= ?
            ) WHERE rank=1 AND deleted=0 AND (? IS NULL OR kind=?) ORDER BY occurred_at DESC""",
                             (cutoff, kind, kind)).fetchall()
        return [{k:v for k,v in self.decode(r).items() if k != "rank"} for r in rows]

    def history(self, root):
        with self.connect() as c:
            return [self.decode(r) for r in c.execute("SELECT * FROM memories WHERE root_id=? ORDER BY recorded_at", (root,))]

    def link(self, a, b, relation):
        if a == b:
            raise ValueError("A memory cannot link to itself.")
        active = {m["root_id"] for m in self.list()}
        if a not in active or b not in active:
            raise KeyError("Memory not found")
        with self.connect() as c:
            c.execute("INSERT OR IGNORE INTO links VALUES(?,?,?,?)", (a,b,relation,now()))

    def search(self, query, as_of=None, kind=None, limit=10):
        q = vector(query)
        qt = set(tokens(query))
        results = []
        for m in self.list(as_of, kind):
            whole = m["title"] + " " + m["body"] + " " + " ".join(m["tags"])
            lexical = len(qt & set(tokens(whole))) / max(1, len(qt))
            score = .65 * lexical + .35 * max(0, cosine(q, vector(whole)))
            if score > 0:
                results.append({**m, "score": round(score, 4)})
        return sorted(results, key=lambda x: x["score"], reverse=True)[:limit]

    def graph(self, as_of=None):
        memories = self.list(as_of)
        active = {m["root_id"] for m in memories}
        nodes = [{"id":m["root_id"], "label":m["title"], "type":m["kind"]} for m in memories]
        edges = []
        tags = set()
        for m in memories:
            for tag in m["tags"]:
                tid = "tag:" + tag
                if tid not in tags:
                    tags.add(tid)
                    nodes.append({"id":tid,"label":tag,"type":"topic"})
                edges.append({"source":m["root_id"],"target":tid,"relation":"ABOUT"})
        with self.connect() as c:
            for r in c.execute("SELECT * FROM links WHERE recorded_at <= ?", (normalize_date(as_of),)):
                if r["source_id"] in active and r["target_id"] in active:
                    edges.append({"source":r["source_id"],"target":r["target_id"],"relation":r["relation"]})
        return {"nodes":nodes,"edges":edges}
