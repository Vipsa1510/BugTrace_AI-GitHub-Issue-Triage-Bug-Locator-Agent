
from __future__ import annotations

import asyncio
import json
import sys
import threading
import subprocess
import re
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import streamlit as st

from src.agent.graph import run_triage
from src.config import (
    OLLAMA_MODEL,
    REPO_DIR,
    ROOT,
    flush_langfuse,
    langfuse_enabled,
)


# ==================================================
# 1. EXISTING AGENT EXECUTION
# ==================================================

def run_in_thread(**kwargs):
    box = {}

    def work():
        factory = (
            asyncio.ProactorEventLoop
            if sys.platform == "win32"
            else None
        )

        try:
            with asyncio.Runner(loop_factory=factory) as runner:
                box["state"] = runner.run(run_triage(**kwargs))

        except BaseException as error:
            while isinstance(error, BaseExceptionGroup):
                error = error.exceptions[0]

            box["error"] = error

    thread = threading.Thread(target=work)
    thread.start()
    thread.join()

    if "error" in box:
        raise box["error"]

    return box["state"]


# ==================================================
# 2. GITHUB REPOSITORY HANDLING
# ==================================================

def get_repository(url):

    url = url.strip().rstrip("/")

    match = re.fullmatch(
        r"https://github\.com/([A-Za-z0-9_-]+)/"
        r"([A-Za-z0-9_.-]+)",
        url
    )

    if not match:
        raise ValueError(
            "Enter a valid public GitHub repository URL."
        )

    owner, repo_name = match.groups()
    repo_name = repo_name.removesuffix(".git")

    if repo_name in ("", ".", ".."):
        raise ValueError("Invalid repository name.")

    # Reuse the existing Click repository
    if owner.lower() == "pallets" and repo_name.lower() == "click":
        repo_path = REPO_DIR

    else:
        repo_path = (
            ROOT / "data" / "repos"
            / "custom" / owner.lower() / repo_name.lower()
        )

    # Avoid cloning repeatedly
    if (repo_path / ".git").exists():
        return repo_path

    repo_path.parent.mkdir(parents=True, exist_ok=True)

    clone_url = (
        f"https://github.com/{owner}/{repo_name}.git"
    )

    result = subprocess.run(
        ["git", "clone", "--", clone_url, str(repo_path)],
        capture_output=True,
        text=True,
        timeout=300
    )

    if result.returncode != 0:
        raise RuntimeError(
            "Repository cloning failed: " + result.stderr
        )

    return repo_path


# ==================================================
# 3. PAGE CONFIGURATION
# ==================================================

st.set_page_config(
    page_title="BugTrace AI",
    page_icon="🐞",
    layout="wide",
    initial_sidebar_state="expanded"
)


# ==================================================
# 4. CUSTOM UI STYLING
# ==================================================

st.markdown("""
<style>

.stApp {
    background-color: #0B1120;
    color: #E2E8F0;
}

[data-testid="stSidebar"] {
    background-color: #111827;
    border-right: 1px solid #263247;
}

.block-container {
    max-width: 1150px;
    padding-top: 2.5rem;
    padding-bottom: 3rem;
}

.hero {
    background: linear-gradient(
        120deg, #172554, #312E81, #581C87
    );
    padding: 35px;
    border-radius: 20px;
    border: 1px solid #6366F1;
    margin-bottom: 25px;
}

.hero h1 {
    color: #FFFFFF;
    font-size: 42px;
    margin: 0;
}

.hero p {
    color: #CBD5E1;
    font-size: 17px;
    margin-top: 12px;
}

.tech-card {
    background: #151F32;
    border: 1px solid #293548;
    padding: 20px;
    border-radius: 14px;
    text-align: center;
    margin-bottom: 15px;
}

.tech-card h3 {
    color: #A78BFA;
    font-size: 19px;
    margin: 0;
}

.tech-card p {
    color: #94A3B8;
    font-size: 13px;
    margin-bottom: 0;
}

.stTextInput input,
.stTextArea textarea {
    background-color: #151F32 !important;
    color: #F8FAFC !important;
    border: 1px solid #334155 !important;
    border-radius: 10px !important;
}

.stTextInput input:focus,
.stTextArea textarea:focus {
    border-color: #8B5CF6 !important;
}

.stButton > button[kind="primary"] {
    background: linear-gradient(
        90deg, #7C3AED, #4F46E5
    );
    color: white;
    border: none;
    border-radius: 10px;
    min-height: 48px;
    font-size: 16px;
    font-weight: 600;
}

.stButton > button[kind="primary"]:hover {
    background: linear-gradient(
        90deg, #8B5CF6, #6366F1
    );
    box-shadow: 0 4px 18px #7C3AED55;
}

[data-testid="stMetric"] {
    background-color: #151F32;
    border: 1px solid #334155;
    border-radius: 14px;
    padding: 20px;
}

[data-testid="stMetricValue"] {
    color: #A78BFA;
}

[data-testid="stExpander"] {
    background-color: #111827;
    border: 1px solid #293548;
    border-radius: 12px;
}

.footer {
    color: #64748B;
    text-align: center;
    padding: 25px;
    font-size: 13px;
}

</style>
""", unsafe_allow_html=True)


# ==================================================
# 5. SIDEBAR
# ==================================================

with st.sidebar:

    st.title("⚙️ Agent Settings")

    st.caption("Configure the investigation engine.")

    st.divider()

    use_model = st.toggle(
        f"Enable {OLLAMA_MODEL}",
        value=True,
        help="Disable to use rule-based classification."
    )

    retry = st.toggle(
        "Enable Retry Mechanism",
        value=True,
        help="Search again when too few files are found."
    )

    st.divider()

    st.subheader("Observability")

    if langfuse_enabled():
        st.success("Langfuse tracing enabled")
    else:
        st.warning("Langfuse tracing disabled")

    st.divider()

    st.subheader("How it works")

    st.markdown("""
    1. Understand the bug report
    2. Classify severity and category
    3. Search relevant source files
    4. Retry with broader keywords
    5. Inspect Git commit history
    6. Generate structured issue report
    """)

    st.divider()

    st.caption(
        "Designed for Python repositories. "
        "Evaluated on pallets/click."
    )


# ==================================================
# 6. MAIN HEADER
# ==================================================

st.markdown("""
<div class="hero">
    <h1>🐞 BugTrace AI</h1>
    <p>
        GitHub Issue Triage & Bug Locator Agent
    </p>
    <p>
        Investigate bugs, discover relevant source files,
        and generate structured issue reports using
        Agentic AI.
    </p>
</div>
""", unsafe_allow_html=True)


# Technology cards
col1, col2, col3 = st.columns(3)

with col1:
    st.markdown("""
    <div class="tech-card">
        <h3>🔀 LangGraph</h3>
        <p>Conditional Routing & Retry</p>
    </div>
    """, unsafe_allow_html=True)

with col2:
    st.markdown("""
    <div class="tech-card">
        <h3>🔧 MCP Tools</h3>
        <p>Code Search & Git History</p>
    </div>
    """, unsafe_allow_html=True)

with col3:
    st.markdown("""
    <div class="tech-card">
        <h3>📊 Langfuse</h3>
        <p>Tracing & Observability</p>
    </div>
    """, unsafe_allow_html=True)


# ==================================================
# 7. BUG REPORT INPUT
# ==================================================

st.subheader("🔍 Investigate a Bug")

st.caption(
    "Provide a GitHub repository and describe "
    "the issue you are experiencing."
)

with st.form("bug_report_form"):

    github_url = st.text_input(
        "GitHub Repository URL",
        placeholder="https://github.com/pallets/click"
    )

    title = st.text_input(
        "Bug Title",
        placeholder="Enter a short title for the bug"
    )

    body = st.text_area(
        "Bug Description",
        placeholder=(
            "Describe the problem, expected behaviour, "
            "actual behaviour and steps to reproduce..."
        ),
        height=200
    )

    submitted = st.form_submit_button(
        "🔍 Analyze Bug Report",
        type="primary",
        use_container_width=True
    )


# ==================================================
# 8. RUN AGENT
# ==================================================

if submitted:

    st.session_state.pop("triage_result", None)

    if not github_url.strip():
        st.warning("Please enter a GitHub repository URL.")

    elif not title.strip():
        st.warning("Please enter a bug title.")

    elif not body.strip():
        st.warning("Please enter a bug description.")

    else:

        try:

            with st.status(
                "Investigating your bug...",
                expanded=True
            ) as status:

                st.write("Validating GitHub repository...")

                repo_path = get_repository(github_url)

                st.write("Repository is ready.")
                st.write(f"Local path: {repo_path}")

                st.write(
                    "Running LangGraph investigation..."
                )

                state = run_in_thread(
                    title=title,
                    body=body,
                    repo=repo_path,
                    issue_id=f"demo-{uuid4().hex[:8]}",
                    mode="llm" if use_model else "rules",
                    enable_retry=retry,
                    session_id="streamlit-demo"
                )

                st.session_state["triage_result"] = state

                try:
                    flush_langfuse()
                except Exception as error:
                    st.warning(
                        f"Langfuse flush failed: {error}"
                    )

                status.update(
                    label="Investigation completed!",
                    state="complete",
                    expanded=False
                )

        except Exception as error:

            st.error(
                f"Investigation failed: {error}"
            )

            st.info(
                "Check the repository URL, internet connection, "
                "Ollama service and model availability."
            )


# ==================================================
# 9. DISPLAY INVESTIGATION RESULTS
# ==================================================

if "triage_result" in st.session_state:

    state = st.session_state["triage_result"]
    report = state["report"]

    st.divider()

    st.header("📋 Investigation Results")

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Severity",
        str(report["severity"]).title()
    )

    col2.metric(
        "Category",
        str(report["category"]).replace("_", " ").title()
    )

    col3.metric(
        "Component",
        report["component"]
    )

    col4.metric(
        "Confidence",
        str(report["confidence"]).title()
    )

    st.subheader("📂 Potential Bug Location")

    if report.get("target_file"):
        st.code(
            report["target_file"],
            language="text"
        )
    else:
        st.warning("No matching source file was found.")

    st.subheader("🧠 Agent Diagnosis")

    st.write(report["reason"])

    # Actual execution path
    st.subheader("🔀 LangGraph Execution Path")

    path = state.get("path", [])

    st.info(
        " → ".join(
            step.replace("_", " ").title()
            for step in path
        )
    )

    if "broad_search" in path:
        st.warning(
            "Retry triggered: broader symbol search was used."
        )
    else:
        st.caption("Broader search was not executed.")

    for warning in state.get("warnings", []):
        st.warning(warning)

    # Search results
    with st.expander("📁 Candidate Source Files", expanded=True):

        candidates = state.get("candidates", [])

        if not candidates:
            st.write("No candidate files found.")

        for candidate in candidates:

            st.markdown(
                f"**{candidate['file']}**"
            )

            st.caption(
                f"Search score: {candidate['score']}"
            )

            for hit in candidate["hits"][:3]:

                st.code(
                    f"Line {hit['line']}: {hit['text']}",
                    language="python"
                )

            st.divider()

    # Evidence
    with st.expander("🔎 Supporting Evidence"):

        evidence = report.get("evidence", [])

        if not evidence:
            st.write("No supporting evidence available.")

        for item in evidence:
            st.code(item, language="text")

    # Git history
    with st.expander("🕒 Related Git Commits"):

        commits = state.get("commits", [])

        if not commits:
            st.write("No related commits found.")

        for commit in commits:
            st.code(commit, language="text")

    # Structured output
    with st.expander("📄 Structured Issue Report"):

        st.json(report)

    st.download_button(
        label="⬇️ Download Issue Report",
        data=json.dumps(report, indent=2),
        file_name="issue_report.json",
        mime="application/json",
        use_container_width=True
    )


# ==================================================
# 10. LANGGRAPH ARCHITECTURE
# ==================================================

st.divider()

with st.expander("🔀 View LangGraph Architecture"):

    graph_path = ROOT / "langgraph_structure.png"

    if graph_path.exists():

        st.image(
            str(graph_path),
            caption="Conditional Router + Retry Graph",
            use_container_width=True
        )

    else:

        st.info(
            "Generate langgraph_structure.png "
            "in the project root to display the architecture."
        )


# ==================================================
# 11. FOOTER
# ==================================================

st.markdown("""
<div class="footer">
    BugTrace AI |
    Powered by LangGraph, MCP, Gemma & Langfuse
    <br>
    GitHub Issue Triage & Bug Locator Agent
</div>
""", unsafe_allow_html=True)
