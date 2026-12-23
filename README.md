# k8s-rag

Ask a Kubernetes question in your own words, get the parts of the official docs that answer it, with a link to each page. If you connect a chat model, it writes an answer from those parts and cites them.

## Why I'm building it

I come at this from DevOps, and I'm moving toward AI engineering. I wanted a first project where I already know the subject, so I can tell when the system is wrong.

The method is called retrieval augmented generation (RAG): find the relevant text first, then let a model answer from it. A chat demo that looks right is easy to make. What I care about here is measuring whether the search finds the right text, changing one thing at a time, and seeing whether the number moves. If the passage with the answer is never retrieved, no model can answer from it, so search comes first.

This is the first of five projects that build toward an ops assistant. The later ones add evaluation, an agent, self-hosted serving and a fine-tuned model.

## Where it stands

I wrote 50 questions. Each one has the page that answers it and a phrase from that page. A question counts as a pass if one of the top five chunks comes from that page and contains the phrase.

| Version | Right passage in top 5 | Right page in top 5 |
|---|---|---|
| Vector search, 1,500 character chunks | 44% (22/50) | 56% (28/50) |
| Same, with the splitter fixed | 44% (22/50) | 58% (29/50) |

It misses more than it hits. The first row is the baseline, and it stays in the table so later changes have something honest to be compared with.

Written answers are coded but I haven't tried them with a model yet.

## How it works

1. Each docs page is split at its headings, and long sections are split again between paragraphs, up to 1,500 characters. Code blocks stay whole unless one is longer than that, and very small pieces are joined to a neighbour. The page title goes at the top of each chunk.
2. `bge-small-en-v1.5` turns each chunk into a vector.
3. The vectors are stored in Postgres with the pgvector extension.
4. Your question is turned into a vector too, and the five closest chunks come back.

That gives 2,794 chunks from the Concepts section of the docs.

## Choices, and what I passed over

**Kubernetes docs, Concepts section only.** It's public, licensed for reuse, and I can judge the answers. I left out the tasks and reference sections to keep the first version small. Some questions may be answered better there.

**Postgres with pgvector, instead of a dedicated vector database such as Qdrant.** It's one container and plain SQL, and Postgres also has full-text search, which I want for the keyword half of hybrid search. Qdrant would be a reasonable choice too; I haven't benchmarked them.

**A small embedding model on the CPU, instead of a paid embedding API.** It costs nothing, needs no key and keeps the project runnable by anyone. I haven't compared it with other models.

**No RAG framework.** The whole pipeline is one short Python file, and I can see what every step does. A framework would save code and hide the parts I'm trying to learn.

**No vector index.** At about 3,000 rows, comparing against every row is fast enough and gives exact results.

**Scoring by phrase, not by chunk ID.** Chunk IDs change every time I change the chunk size. A phrase from the page stays the same, so old and new scores can be compared. The catch is that it's strict: a chunk that answers in different words counts as a miss.

**1,500 characters** was a starting guess. I haven't tested other sizes yet.

## What went well

The pipeline runs end to end, and the test set is checked: every expected phrase exists on its page, so a miss is a search failure and not a typo in the test.

## What went wrong

**Docker wouldn't start.** Docker Desktop stopped on an error about a leftover socket file, and the start command just hung. The backend log pointed to it. Renaming Docker's `run` folder fixed it.

**Plain questions miss.** "How do I run an agent on every node?" should find DaemonSet. The top results were about device plugins and logging agents. "Where should API tokens and passwords be kept?" should find Secrets, and it went to the authentication pages because they say "token" a lot.

**The splitter was breaking the text.** Fixed, and written up below.

**Template tags are still in the text.** The docs are built with Hugo, and tags like `{{< glossary_tooltip >}}` are stored as they are. Sometimes the word a reader would see is buried inside the tag.

## Fixing the splitter

### What was wrong

I looked at the chunks themselves after the first score, and found three problems:

- A `#` comment inside a code block looks like a Markdown heading, so examples were cut apart. 60 chunks had an unclosed code fence.
- A single huge paragraph or block was never split. The longest chunk was 12,177 characters. The embedding model reads 512 tokens, so anything past that was invisible to search.
- 235 chunks were under 200 characters, often a heading with nothing under it.

### Why fix this first

Everything later works on these chunks. A re-ranker can't rescue a command that was cut in half, and a model answering from half an example can give a wrong command with a real link next to it. It also had to come before testing chunk sizes, because the size setting wasn't being respected.

### How

One change at a time, scored after each:

| Step | Chunks | Longest | Unclosed code fences | Right passage | Right page |
|---|---|---|---|---|---|
| Before | 3,012 | 12,177 | 60 | 22/50 | 28/50 |
| Treat code blocks as one unit | 2,953 | 12,177 | 0 | 22/50 | 30/50 |
| Cut anything over the limit between lines | 3,002 | 1,557 | 9 | 22/50 | 30/50 |
| Handle code that follows text with no blank line | 3,002 | 1,557 | 0 | 22/50 | 30/50 |
| Merge tiny chunks into a neighbour | 2,794 | 1,557 | 0 | 22/50 | 29/50 |

The second step brought 9 cut code blocks back. My first version only recognised a code block that started its own paragraph, and counting the unclosed fences after each run is what caught it.

A chunk can run slightly past 1,500 because the page title is added on top.

### What it changed

The passage score did not move. The same 22 questions pass. I expected some gain, and there wasn't one.

I'm keeping the fix anyway: the chunks are now whole and close to the size I set, which the later experiments depend on. But the splitter was not why plain questions miss. 24 chunks are also still over 512 tokens, because tables and code use more tokens per character than prose.


## What's next

Each item gets its own run against the same 50 questions:

1. Turn Hugo tags into the text they display.
2. Add keyword search alongside vector search.
3. Add a re-ranker over the top 20 or so.
4. Try other chunk sizes and another embedding model, sized in tokens rather than characters.

After that: an API in front of it, and written answers checked against their sources.

One limit of the test itself: 50 questions written by one person is small, and a change of one or two answers could be noise.

## Run it

Needs Python 3.11 or newer, Docker and Git.

```bash
git clone --depth 1 --filter=blob:none --sparse https://github.com/kubernetes/website data/website
git -C data/website sparse-checkout set content/en/docs/concepts
pip install -r requirements.txt
docker compose up -d
python rag.py ingest
python rag.py ask "What is a StatefulSet for?"
python rag.py eval
```

The scores above used docs commit `1f2ee10`. A newer copy of the docs can give slightly different numbers.

For written answers, set `LLM_URL` (any OpenAI-style chat completions endpoint), `LLM_MODEL` and, if it needs one, `LLM_KEY`.

## Tests

```bash
python -m unittest discover -s tests -t .
```

## Docs licence

The documentation is by The Kubernetes Authors, under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). It is downloaded when you set the project up and is not stored in this repository.
