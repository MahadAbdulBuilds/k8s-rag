# k8s-rag

Ask a question about Kubernetes and get an answer taken from the official docs, with links to the pages it came from.

This is the first version: plain vector search over the Concepts section. I have not measured how often it finds the right passage yet. That comes next, followed by keyword search, a re-ranker and different chunk sizes, each scored against the same questions.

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
