"""Question answering over the Kubernetes docs, with sources."""
import json
import os
import re
import sys
import textwrap
import urllib.request
from pathlib import Path

DOCS = Path("data/website/content/en/docs/concepts")
DB = os.getenv("DATABASE_URL", "postgresql://rag:rag@localhost:5433/rag")
MODEL = "BAAI/bge-small-en-v1.5"
CHUNK_CHARS = 1500
MIN_CHARS = 200


def page_url(rel: str) -> str:
    """Map a path under docs/concepts to its kubernetes.io page."""
    path = rel.replace("\\", "/").removesuffix(".md").removesuffix("_index").rstrip("/")
    return "https://kubernetes.io/docs/concepts/" + (path + "/" if path else "")


def blocks(markdown: str):
    """Yield paragraphs, headings and fenced code blocks. A code block is never cut here."""
    lines, fence = [], None
    for line in markdown.split("\n"):
        mark = re.match(r"\s*(`{3,}|~{3,})", line)
        if fence:
            lines.append(line)
            if mark and mark[1].startswith(fence) and line.strip() == mark[1]:
                fence = None
                yield "\n".join(lines)
                lines = []
            continue
        if mark:
            fence = mark[1]
            if lines:
                yield "\n".join(lines)
            lines = []
        elif not line.strip() or re.match(r"#{1,4} ", line):
            if lines:
                yield "\n".join(lines)
            lines = []
            if not line.strip():
                continue
        lines.append(line)
    if lines:
        yield "\n".join(lines)


def split_block(block: str, limit: int) -> list[str]:
    """Cut a block longer than `limit` between lines, keeping code fenced."""
    if len(block) <= limit:
        return [block]
    lines = block.split("\n")
    opener = closer = ""
    fence = re.match(r"\s*(`{3,}|~{3,})", lines[0])
    if fence:
        opener, closer = lines[0] + "\n", "\n" + fence[1]
        lines = lines[1:-1]
    pieces, current = [], ""
    for line in lines:
        for part in textwrap.wrap(line, limit) if len(line) > limit else [line]:
            if current and len(current) + len(part) >= limit:
                pieces.append(current)
                current = ""
            current = f"{current}\n{part}" if current else part
    if current:
        pieces.append(current)
    return [f"{opener}{p}{closer}" for p in pieces]


def chunk(markdown: str, limit: int = CHUNK_CHARS, min_chars: int = MIN_CHARS) -> list[str]:
    """Start a new chunk at each heading, or when the next block would pass `limit`.
    """
    title = ""
    front = re.match(r"---\n(.*?)\n---\n", markdown, re.S)
    if front:
        found = re.search(r"^title:\s*(.+)$", front[1], re.M)
        title = found[1].strip().strip("\"'") if found else ""
        markdown = markdown[front.end():]
    markdown = re.sub(r"<!--.*?-->", "", markdown, flags=re.S)

    chunks, current = [], ""
    for block in (p for b in blocks(markdown) for p in split_block(b, limit)):
        heading = re.match(r"#{1,4} ", block)
        if current and (heading or len(current) + len(block) > limit):
            chunks.append(current)
            current = ""
        current = f"{current}\n\n{block}".strip("\n")
    if current:
        chunks.append(current)

    # A lone heading or one-liner says little on its own, so join it to a neighbour if it fits.
    merged = []
    for c in chunks:
        small = merged and min(len(merged[-1]), len(c)) < min_chars
        if small and len(merged[-1]) + len(c) + 2 <= limit:
            merged[-1] += "\n\n" + c
        else:
            merged.append(c)
    chunks = merged
    return [f"{title}\n\n{c}".strip() for c in chunks]


def embed(texts: list[str], query: bool = False) -> list[str]:
    """Return pgvector literals for the texts."""
    from fastembed import TextEmbedding

    global _model
    if "_model" not in globals():
        _model = TextEmbedding(MODEL)
    vectors = _model.query_embed(texts) if query else _model.embed(texts)
    return [json.dumps(v.tolist()) for v in vectors]


def connect():
    import psycopg

    return psycopg.connect(DB)


def ingest() -> None:
    rows = []
    for file in sorted(DOCS.rglob("*.md")):
        url = page_url(str(file.relative_to(DOCS)))
        rows += [(url, text) for text in chunk(file.read_text(encoding="utf-8"))]
    if not rows:
        sys.exit(f"No docs found in {DOCS}. See the README.")
    vectors = embed([text for _, text in rows])
    with connect() as db, db.cursor() as cur:
        cur.execute("CREATE EXTENSION IF NOT EXISTS vector")
        cur.execute("DROP TABLE IF EXISTS chunks")
        cur.execute("CREATE TABLE chunks (id serial, url text, body text, embedding vector(384))")
        cur.executemany(
            "INSERT INTO chunks (url, body, embedding) VALUES (%s, %s, %s::vector)",
            [(url, text, vector) for (url, text), vector in zip(rows, vectors)],
        )
    print(f"Stored {len(rows)} chunks")


def search(question: str, k: int = 5) -> list[tuple[str, str]]:
    # Exact search is fast enough for a few thousand chunks, so there is no index.
    with connect() as db:
        return db.execute(
            "SELECT url, body FROM chunks ORDER BY embedding <=> %s::vector LIMIT %s",
            (embed([question], query=True)[0], k),
        ).fetchall()


def answer(question: str) -> str:
    """Answer from the retrieved passages. Without LLM_URL, show the passages."""
    hits = search(question)
    sources = "\n".join(f"[{i}] {url}" for i, (url, _) in enumerate(hits, 1))
    passages = "\n\n".join(f"[{i}] {body}" for i, (_, body) in enumerate(hits, 1))
    if not os.getenv("LLM_URL"):
        return f"{passages}\n\nSources:\n{sources}"
    payload = {
        "model": os.environ["LLM_MODEL"],
        "messages": [
            {"role": "system", "content": "Answer only from the numbered passages and cite them "
             "like [1]. If they do not contain the answer, say you don't know."},
            {"role": "user", "content": f"{passages}\n\nQuestion: {question}"},
        ],
    }
    request = urllib.request.Request(
        os.environ["LLM_URL"],
        json.dumps(payload).encode(),
        {"Content-Type": "application/json", "Authorization": f"Bearer {os.getenv('LLM_KEY', '')}"},
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        text = json.load(response)["choices"][0]["message"]["content"]
    return f"{text}\n\nSources:\n{sources}"


def is_hit(results: list[tuple[str, str]], url: str, contains: str) -> bool:
    """True if a result is from the right page and holds the expected phrase."""
    want = " ".join(contains.split()).lower()
    return any(u == url and want in " ".join(body.split()).lower() for u, body in results)


def evaluate(path: str = "eval/questions.jsonl", k: int = 5) -> None:
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    cases = [json.loads(line) for line in lines if line.strip()]
    misses = [c["q"] for c in cases if not is_hit(search(c["q"], k), c["url"], c["contains"])]
    print(f"hit rate@{k}: {(len(cases) - len(misses)) / len(cases):.0%} ({len(cases)} questions)")
    for question in misses:
        print("  miss:", question)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # the docs have characters cp1252 lacks
    command, *args = sys.argv[1:] or ["help"]
    if command == "ingest":
        ingest()
    elif command == "ask" and args:
        print(answer(" ".join(args)))
    elif command == "eval":
        evaluate(*args[:1])
    else:
        sys.exit('usage: python rag.py ingest | ask "question" | eval')
