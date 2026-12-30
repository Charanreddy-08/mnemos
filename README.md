# Mnemos

A private, temporal personal memory engine. Capture notes, documents, conversations,
decisions and ideas, connect them into a knowledge graph, and revisit the state of
your knowledge at a previous point in time.

## Run locally

Python 3.11+ is required. No cloud account is needed for the default mode.

```bash
python -m venv .venv
# Linux/macOS
source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -e .
uvicorn mnemos.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000 (API docs: http://127.0.0.1:8000/docs).

- Capture or import text files in five memory categories.
- Add topics and explicit links such as SUPPORTS or CONTRADICTS.
- Search by keywords and hashed token vectors.
- Revise memories without overwriting previous versions, or archive them.
- Set an **As of** date to view the memory state recorded at that time.
- Ask questions to retrieve relevant evidence. Optional LLM synthesis cites
  numbered source excerpts; verify its claims against the displayed sources.

## Optional graph and vector indexes

Copy `.env.example` to `.env` and set a strong Neo4j password. Add these values:

```dotenv
QDRANT_URL=http://127.0.0.1:6333
NEO4J_URI=bolt://127.0.0.1:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=your-local-password
```

```bash
docker compose up -d
pip install -e '.[graph]'
# Uvicorn's --env-file requires python-dotenv
pip install python-dotenv
uvicorn mnemos.main:app --env-file .env --host 127.0.0.1 --port 8000
```

Rebuild the optional indexes with:

```bash
curl -X POST http://127.0.0.1:8000/api/sync
```

Use dedicated Mnemos instances/collections. Neo4j synchronization replaces
only nodes labeled `MnemosNode` and their relationships. Qdrant retains indexed
revision points. This initial version uses SQLite for canonical reads and
search; Qdrant and Neo4j are optional projections, not required for local mode.
Sync is manual, not automatic. Neither projection should be treated as a
complete, authoritative history or as a secure deletion mechanism.

## Optional LLM

Set `LLM_BASE_URL` to the base URL of an OpenAI-compatible chat-completions API
(including its API version path, if required), `LLM_MODEL` to the model identifier,
and `LLM_API_KEY` if the endpoint requires authentication. Then restart Mnemos.
Without an LLM configuration, Ask returns excerpts from the local retrieval engine.

**Privacy:** LLM configuration sends the question and selected memory excerpts to
the configured endpoint. Qdrant and Neo4j configurations also send index data to
their specified endpoints. Use local services for private material. The default
application is single-user and has no authentication; do not expose it to the
internet or a shared network. Keep the SQLite database and .env out of Git.
Archiving preserves history rather than permanently erasing data.

## Architecture

```
Browser  ─── FastAPI  ─── SQLite (canonical history)
                 │
                 ├── Qdrant (optional vector projection)
                 ├── Neo4j (optional graph projection)
                 └── LLM provider (optional grounded answer)
```

Each memory has a stable root ID and an immutable revision ID, a previous
revision pointer, an event timestamp (`occurred_at`), and an ingestion timestamp
(`recorded_at`). As-of queries reconstruct the latest revision recorded before
the cutoff. The timeline sorts by event time. Graph relationships are filtered
by their recording timestamps and the active memory set. Time inputs are
normalized to UTC.

## Tests

```bash
python -m unittest discover -s tests -v
```

Tests cover capture, text search, graph links, evidence retrieval, revision
history, as-of queries, archiving, validation and serving the UI.

## Roadmap

1. Dense semantic embeddings and chunk-level retrieval through Qdrant.
2. Automatic entity and relationship extraction with human review.
3. PDF, DOCX, chat exports and source-specific connectors.
4. Continuous index sync and retries, graph traversal and hybrid ranking.
5. User authentication, permanent deletion, encryption and backups.
