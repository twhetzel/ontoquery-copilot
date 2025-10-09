# OntoQuery Copilot (Text-to-SPARQL Agent)
A tiny Streamlit app that converts natural language questions into **SPARQL** (SELECT-only) and runs them against the **Wikidata** public SPARQL endpoint. Built to be publicly shareable and easy to extend to private endpoints.


### Features
- Natural language → **SPARQL** via LLM with few-shot examples.
- **Safety guardrails**: SELECT-only, row caps, timeout, prefix whitelist.
- One-click **run query** against Wikidata; results shown as a table.
- **Examples menu** for fast demos; copyable queries.
- Small, readable codebase; ready to fork and point at private graphs later.


### Quickstart

#### 0) Prerequisites
- Python 3.10+ installed (`python3 --version`).
- Optional but recommended: `uv` or any virtual env tool.
  - Install `uv` on macOS: `brew install uv` or `curl -Ls https://astral.sh/uv/install.sh | sh`

#### 1) Create & activate a virtual environment
- Using uv:
  ```
  uv python install 3.10
  uv venv -p 3.10
  eval "$(uv venv activate)"
  ```
- Or using Python venv:
  ```
  python3 -m venv .venv
  source .venv/bin/activate
  ```

#### 2) Install dependencies
```
pip install -r requirements.txt
```

#### 3) Configure environment
```
export OPENAI_API_KEY=sk-...                     # required to call the LLM
export ONTOQUERY_MODEL=gpt-4o-mini               # optional (default: gpt-4o-mini)
export ONTOQUERY_SPARQL_ENDPOINT=https://query.wikidata.org/sparql  # optional
export ONTOQUERY_ROW_CAP=50                      # optional
export ONTOQUERY_TIMEOUT=30                      # optional
```

#### 4) Run the app
Use the module form to avoid PATH issues:
```
python -m streamlit run app.py
```
ls

### Notes
- Default endpoint: **Wikidata SPARQL** (`https://query.wikidata.org/sparql`).
- The app enforces **SELECT-only** queries and adds/normalizes `LIMIT`.
- To target a private graph: change `SPARQL_ENDPOINT`, `DEFAULT_PREFIXES`, and add examples in `queries_examples.yaml`.