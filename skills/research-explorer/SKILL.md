---
name: research-explorer
description: Find real research papers (and, for fast-moving topics, reputable news) related to a paper or article the user is reading, using free scholarly search APIs (arXiv, Semantic Scholar, OpenAlex) so every result exists. Use when the user asks for related work, similar papers, what to read next, or to explore a research topic further, including from their SelfOrg Feed.
---

# Research explorer

Find work related to one article. **Every paper you report must come from an API response in this
session.** Never name a paper from memory: titles, authors and years from memory are often wrong.
The SelfOrg app uses this skill's [rules.md](rules.md) and [queries.schema.json](queries.schema.json)
for its **Explore related** button, so results match.

## Steps

1. **Read the article** the user points to (a link, a DOI, an arXiv id, a title, or the open Feed item).
   Get its title and abstract from an API if you only have an id:
   - `https://api.semanticscholar.org/graph/v1/paper/DOI:<doi>?fields=title,abstract,externalIds`
     (or `ARXIV:<id>`).
2. **Plan the searches** following every rule in [rules.md](rules.md): a short `topic` and 3–5 `queries`.
3. **Run them** (plain GET requests, one at a time, about a second apart):
   - Recommendations: `https://api.semanticscholar.org/recommendations/v1/papers/forpaper/DOI:<doi>?limit=10&fields=title,abstract,authors,year,venue,url,externalIds`
   - arXiv: `https://export.arxiv.org/api/query?search_query=all:<word>+AND+all:<word>&max_results=5`
   - Semantic Scholar: `https://api.semanticscholar.org/graph/v1/paper/search?query=<query>&limit=5&fields=title,abstract,authors,year,venue,url,externalIds`
   - OpenAlex needs a free key (`&api_key=`); skip it if the user has none.
   A `429` means the service is busy: wait and retry once, or move on.
4. **Pick and summarize.** Drop duplicates (same DOI / arXiv id / title) and the starting article.
   Keep the ones whose abstracts are actually about the topic. Summarize each in one or two
   sentences from its own abstract only.
5. **Report** a list: title (linked to its URL), authors, venue and year, and the summary. Group by
   the angle that found it. Say which sources were searched and if any failed.
