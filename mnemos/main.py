import os
from pathlib import Path
from typing import Literal
from fastapi import FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from .store import Store
from .integrations import answer, sync_qdrant, sync_neo4j

Kind = Literal["note","document","conversation","decision","idea"]


class Memory(BaseModel):
    title: str = Field(min_length=1,max_length=200)
    body: str = Field(min_length=1,max_length=200000)
    kind: Kind = "note"
    tags: list[str] = Field(default_factory=list,max_length=30)
    source: str = Field(default="",max_length=1000)
    occurred_at: str | None = None


class Link(BaseModel):
    source_id: str
    target_id: str
    relation: Literal["RELATED_TO","SUPPORTS","CONTRADICTS","DERIVED_FROM","DECIDED_BECAUSE_OF"] = "RELATED_TO"


def create_app(db=None):
    store = Store(db or os.getenv("MNEMOS_DB","data/mnemos.sqlite"))
    app = FastAPI(title="Mnemos",version="0.1.0")

    @app.exception_handler(ValueError)
    async def invalid(_, exc):
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=422,content={"detail":str(exc)})

    @app.get("/api/health")
    def health():
        return {"status":"ok","qdrant":bool(os.getenv("QDRANT_URL")),"neo4j":bool(os.getenv("NEO4J_URI")),"llm":bool(os.getenv("LLM_BASE_URL") and os.getenv("LLM_MODEL"))}

    @app.get("/api/memories")
    def memories(as_of: str | None = None, kind: Kind | None = None):
        return store.list(as_of,kind)

    @app.post("/api/memories",status_code=201)
    def capture(memory: Memory):
        return store.add(memory.model_dump())

    @app.put("/api/memories/{root}")
    def revise(root: str,memory: Memory):
        try:
            return store.add(memory.model_dump(),root)
        except KeyError:
            raise HTTPException(404,"Memory not found")

    @app.delete("/api/memories/{root}")
    def archive(root: str):
        try:
            return store.add({},root,deleted=True)
        except KeyError:
            raise HTTPException(404,"Memory not found")

    @app.get("/api/memories/{root}/history")
    def history(root: str):
        return store.history(root)

    @app.get("/api/search")
    def search(q: str = Query(min_length=1,max_length=1000),as_of: str | None = None,kind: Kind | None = None):
        return store.search(q,as_of,kind)

    @app.get("/api/ask")
    def ask(q: str = Query(min_length=1,max_length=1000),as_of: str | None = None):
        hits = store.search(q,as_of,limit=6)
        try:
            return {**answer(q,hits),"sources":hits}
        except Exception:
            raise HTTPException(502,"Configured LLM is unavailable. Search remains available.")

    @app.get("/api/graph")
    def graph(as_of: str | None = None):
        return store.graph(as_of)

    @app.post("/api/links",status_code=201)
    def link(data: Link):
        try:
            store.link(data.source_id,data.target_id,data.relation)
        except KeyError:
            raise HTTPException(404,"Memory not found")
        return {"ok":True}

    @app.post("/api/sync")
    def sync():
        result = {}
        jobs = {"qdrant":lambda:sync_qdrant([r for m in store.list() for r in store.history(m["root_id"]) if not r["deleted"]]),
                "neo4j":lambda:sync_neo4j(store.graph())}
        for name, job in jobs.items():
            try:
                result[name] = {"ok":True,"message":job()}
            except Exception:
                result[name] = {"ok":False,"message":"Index sync failed; check service configuration."}
        return result

    app.mount("/", StaticFiles(directory=Path(__file__).parent/"static",html=True),name="ui")
    return app

app = create_app()
