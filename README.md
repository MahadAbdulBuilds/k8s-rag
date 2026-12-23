# k8s-rag

Ask a question about Kubernetes and get an answer taken from the official docs, with links to the pages it came from.

This is the first version: plain vector search over the Concepts section. Keyword search, a re-ranker and different chunk sizes come next, each scored against the same questions.

## Results

I wrote 50 questions, each with a phrase that answers it, and checked whether the top five chunks contain that phrase.

| Version | Right passage in top 5 | Right page in top 5 |
|---|---|---|
| Vector search, 1,500 character chunks | 44% (22/50) | 56% (28/50) |

That is a weak start. The questions avoid the docs' own wording on purpose, so "How do I run an agent on every node?" has to find DaemonSet without naming it. One flaw I already know about: a `#` comment inside a code block is treated as a heading, which cuts some examples in two.

Measured on 3,012 chunks from `kubernetes/website` at commit `1f2ee10`. Run it with `python rag.py eval`.

## How it works

1. Each docs page is split at its headings into chunks of about 1,500 characters.
2. `bge-small-en-v1.5` turns each chunk into a vector, on the CPU.
3. The vectors go into Postgres with pgvector.
4. A question gets the five closest chunks. If you point it at a chat model, the model answers from those chunks and cites them. If not, you see the chunks themselves.

## Run it

Needs Python 3.11 or newer, Docker and Git.

```bash
git clone --depth 1 --filter=blob:none --sparse https://github.com/kubernetes/website data/website
git -C data/website sparse-checkout set content/en/docs/concepts
pip install -r requirements.txt
docker compose up -d
python rag.py ingest
python rag.py ask "What is a StatefulSet for?"
```

For written answers, set `LLM_URL` (any OpenAI-style chat completions endpoint), `LLM_MODEL` and, if it needs one, `LLM_KEY`.

## Tests

```bash
python -m unittest discover -s tests -t .
```

## Docs licence

The documentation is by The Kubernetes Authors, under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). It is downloaded when you set the project up and is not stored in this repository.
