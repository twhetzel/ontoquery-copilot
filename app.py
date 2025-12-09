import os
import re
import json
import time
import yaml
import requests
import streamlit as st

# Optional OpenAI (supports new SDK); degrade gracefully if missing
try:
    from openai import OpenAI
    _HAS_OPENAI = True
except Exception:
    _HAS_OPENAI = False

SPARQL_ENDPOINT = os.getenv("ONTOQUERY_SPARQL_ENDPOINT", "https://query.wikidata.org/sparql")
DEFAULT_MODEL = os.getenv("ONTOQUERY_MODEL", "gpt-4o-mini")
ROW_CAP = int(os.getenv("ONTOQUERY_ROW_CAP", "50"))
TIMEOUT_SEC = int(os.getenv("ONTOQUERY_TIMEOUT", "30"))

DEFAULT_PREFIXES = (
    "PREFIX wd: <http://www.wikidata.org/entity/>\n"
    "PREFIX wdt: <http://www.wikidata.org/prop/direct/>\n"
    "PREFIX wikibase: <http://wikiba.se/ontology#>\n"
    "PREFIX bd: <http://www.bigdata.com/rdf#>\n"
    "PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>\n"
)

@st.cache_resource(show_spinner=False)
def load_system_prompt() -> str:
    with open("prompts/system.txt", "r", encoding="utf-8") as f:
        return f.read()

@st.cache_resource(show_spinner=False)
def load_examples():
    try:
        with open("queries_examples.yaml", "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
            return data.get("examples", [])
    except Exception:
        return []


def guard_sparql(query: str) -> str:
    """Enforce SELECT-only, ensure LIMIT ≤ ROW_CAP, and whitelist prefixes."""
    q = query.strip()

    # Allow leading PREFIX declarations and comments before the SELECT
    body_wo_prefix = re.sub(r"(?is)^\s*(PREFIX\s+[^\n]+\n)+", "", q)
    # Strip leading comment lines (e.g., # comment) before validating
    body_wo_prefix = re.sub(r"(?m)^(?:\s*#.*\n)+", "", body_wo_prefix)

    # Only SELECT allowed
    if not re.match(r"^\s*SELECT\b", body_wo_prefix, flags=re.IGNORECASE):
        raise ValueError("Only SELECT queries are allowed.")

    # Disallow risky keywords
    banned = ["UPDATE", "DELETE", "INSERT", "CONSTRUCT", "DESCRIBE", "SERVICE", "LOAD", "CLEAR", "CREATE", "DROP"]
    if any(re.search(rf"\b{kw}\b", q, flags=re.IGNORECASE) for kw in banned):
        raise ValueError("Disallowed SPARQL operation detected.")

    # Ensure prefixes are limited to whitelist (replace or prepend ours)
    # Simple strategy: strip user prefixes and prepend our safe set
    q_no_prefix = re.sub(r"(?is)^\s*(PREFIX\s+[^\n]+\n)+", "", q)
    q = DEFAULT_PREFIXES + q_no_prefix.strip()

    # Normalize/add LIMIT
    if re.search(r"\bLIMIT\s+(\d+)", q, flags=re.IGNORECASE):
        def _cap_limit(m):
            val = int(m.group(1))
            return f"LIMIT {min(val, ROW_CAP)}"
        q = re.sub(r"\bLIMIT\s+(\d+)", _cap_limit, q, flags=re.IGNORECASE)
    else:
        q += f"\nLIMIT {ROW_CAP}\n"

    return q


def call_llm(system_prompt: str, user_question: str, examples: list) -> str:
    """Call LLM to generate a SPARQL SELECT query. Returns raw text (should be SPARQL)."""
    # Build messages with few-shot style: system + example pairs + user
    shots = []
    for ex in examples[:3]:  # keep prompt small
        shots.append({"role": "user", "content": ex["question"]})
        shots.append({"role": "assistant", "content": ex["sparql"]})

    messages = [{"role": "system", "content": system_prompt}] + shots + [
        {"role": "user", "content": user_question}
    ]

    if not _HAS_OPENAI:
        raise RuntimeError("openai package not available; install and set OPENAI_API_KEY.")

    client = OpenAI()
    model = DEFAULT_MODEL
    try:
        resp = client.chat.completions.create(model=model, messages=messages, temperature=0.2, max_tokens=800)
        text = resp.choices[0].message.content.strip()
        return text
    except Exception as e:
        raise RuntimeError(f"LLM call failed: {e}")


def run_sparql(query: str):
    headers = {"Accept": "application/sparql-results+json"}
    r = requests.get(SPARQL_ENDPOINT, params={"query": query}, headers=headers, timeout=TIMEOUT_SEC)
    r.raise_for_status()
    return r.json()


def render_results(json_result: dict):
    head = json_result.get("head", {})
    vars_ = head.get("vars", [])
    rows = json_result.get("results", {}).get("bindings", [])

    if not vars_:
        st.info("No columns returned.")
        return

    # Convert to simple table
    table = []
    for b in rows:
        row = {}
        for v in vars_:
            cell = b.get(v, {}).get("value", "")
            row[v] = cell
        table.append(row)

    if table:
        st.dataframe(table, use_container_width=True)
    else:
        st.info("No rows.")


# ----------------- UI -----------------
st.set_page_config(page_title="OntoQuery Copilot", page_icon="🧭", layout="wide")
st.title("🧭 OntoQuery Copilot — Text→SPARQL (Wikidata)")

with st.sidebar:
    st.markdown("### Settings")
    st.write("SPARQL endpoint:")
    st.code(SPARQL_ENDPOINT, language="text")
    st.write("Model:")
    st.code(DEFAULT_MODEL, language="text")
    st.caption("Set ONTOQUERY_SPARQL_ENDPOINT / ONTOQUERY_MODEL env vars to change.")

examples = load_examples()
system_prompt = load_system_prompt()

st.markdown(
    "Enter a natural-language question. The agent will propose a **SELECT-only** SPARQL query, which you can review and run."
)

colq, cole = st.columns([3, 2])
with colq:
    user_q = st.text_input("Your question", placeholder="List 10 diseases with an OMIM ID", label_visibility="visible")
with cole:
    ex_names = [ex["name"] for ex in examples]
    pick = st.selectbox("Or choose an example", ["—"] + ex_names)
    if pick != "—":
        for ex in examples:
            if ex["name"] == pick:
                user_q = ex["question"]
                st.session_state["_picked_ex"] = pick
                break
    else:
        # Clear any previous example selection when "—" is chosen
        if st.session_state.get("_picked_ex"):
            st.session_state.pop("_picked_ex", None)

if st.button("Generate SPARQL", type="primary"):
    if not user_q:
        st.warning("Please enter a question or pick an example.")
    else:
        try:
            # If the user picked an example (current pick), use its curated SPARQL directly
            if pick != "—":
                for ex in examples:
                    if ex["name"] == pick:
                        candidate = ex["sparql"].strip()
                        break
            else:
                # Otherwise, generate via LLM
                with st.spinner("Thinking..."):
                    ex_pairs = [{"question": ex["question"], "sparql": ex["sparql"]} for ex in examples]
                    raw = call_llm(system_prompt, user_q, ex_pairs)
                    m = re.search(r"```sparql(.*?)```", raw, flags=re.DOTALL|re.IGNORECASE)
                    candidate = m.group(1).strip() if m else raw.strip()

            # Apply guardrails and store
            try:
                safe_query = guard_sparql(candidate)
                st.session_state["_proposed_query"] = safe_query
            except Exception as ge:
                st.error(f"Query rejected by guardrails: {ge}")
                st.session_state["_proposed_query"] = None
        except Exception as e:
            st.error(str(e))

if st.session_state.get("_proposed_query"):
    st.markdown("### Proposed SPARQL query")
    st.code(st.session_state["_proposed_query"], language="sparql")
    run = st.button("Run against Wikidata", type="secondary")
    if run:
        with st.spinner("Querying Wikidata..."):
            try:
                res = run_sparql(st.session_state["_proposed_query"])
                render_results(res)
            except Exception as e:
                st.error(f"SPARQL execution failed: {e}")

st.markdown("---")
st.caption(
    "Tip: This demo constrains queries to SELECT-only and caps results. To target a private graph, set ONTOQUERY_SPARQL_ENDPOINT and adjust prefixes/examples."
)
