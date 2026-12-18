# BugTrace AI — GitHub Issue Triage & Bug Locator Agent

**Author:** Badiyani Vipsa M.  
**Capstone:** Agent Track — Topic 2  
**Agent pattern:** Conditional Router + Retry Graph  
**Model:** Gemma 3 4B (Ollama)  


![Python](https://img.shields.io/badge/Python-3.11%2B-blue) ![LangGraph](https://img.shields.io/badge/Orchestration-LangGraph-purple) ![MCP](https://img.shields.io/badge/Tools-MCP-green) ![Langfuse](https://img.shields.io/badge/Observability-Langfuse-orange) ![Streamlit](https://img.shields.io/badge/UI-Streamlit-red)

## 1. Overview

BugTrace AI is an intelligent agent that automates the initial triage of GitHub bug reports. It analyzes a reported issue, classifies its category, severity and component, searches repository source code and relevant Git history, and produces a structured JSON report identifying a likely faulty file with supporting evidence.

The system combines local LLM reasoning with deterministic LangGraph orchestration, Model Context Protocol (MCP) tools, adaptive search and Langfuse observability. A Streamlit interface allows users to submit a public GitHub repository URL, issue title and bug description and inspect the resulting analysis.

## 2. Problem Statement

Software maintainers spend considerable time reading issue reports, assessing severity and manually locating relevant source files. Reports may be ambiguous, omit function names or contain incomplete stack traces. A single narrow search can therefore miss the relevant code.

BugTrace AI assists maintainers by automating this first pass. It is a triage assistant, not a system that proves root causes, fixes bugs or automatically publishes GitHub issues.

## 3. Key Features

- GitHub repository input and local repository inspection.
- LLM-based issue classification and file diagnosis.
- Conditional routing based on issue category.
- Symbol search, traceback-based search and helper function traversal.
- Adaptive broader search when the initial candidate set is insufficient.
- Git commit history inspection through the official Git MCP server.
- Pydantic-validated structured JSON report generation and download.
- Langfuse tracing of graph execution, model calls, tool calls, latency and tokens.
- Deterministic evaluation and feature ablation experiments.
- Rule-based baseline for comparison.

## 4. System Architecture

![LangGraph architecture](langgraph_structure.png)

```mermaid
flowchart TD
    S([Start]) --> A[classify]
    A -->|crash| B[crash_search]
    A -->|wrong_behavior or platform| C[symbol_search]
    A -->|not_a_bug| F[draft]
    B --> D{Retry enabled and fewer than 3 candidates?}
    C --> D
    D -->|Yes| E[broad_search]
    D -->|No| G[diagnose]
    E --> G
    G --> F
    F --> H([End])
```

### Graph nodes

| Node | Responsibility |
|---|---|
| `classify` | Extract category, severity, component, symbols and keywords. |
| `crash_search` | Search using traceback function names and extracted symbols. |
| `symbol_search` | Locate relevant source code using extracted symbols. |
| `broad_search` | Expand search using keywords and component information; merge candidates. |
| `diagnose` | Inspect candidate evidence and relevant Git history; select a likely target file. |
| `draft` | Construct and validate the structured issue report through MCP. |

The graph controls routing rather than allowing the LLM to select arbitrary tools. The retry is bounded: when enabled, fewer than three initial candidates trigger one broader search, after which execution proceeds to diagnosis. Non-bug reports can bypass code search. The longest normal route contains five executed nodes.

## 5. Technology Stack

| Technology | Purpose |
|---|---|
| Python | Backend implementation |
| LangGraph | State management, conditional routing and retry orchestration |
| LangChain / ChatOllama | Local LLM integration and structured responses |
| Gemma 3 4B | Classification and diagnosis |
| Ollama | Local model inference (configured context window: 8192) |
| MCP / FastMCP | Standardized tool interfaces |
| Git | Repository and commit history inspection |
| Pydantic | Typed classification, diagnosis and report validation |
| Langfuse | Tracing, observability and dataset evaluation |
| Streamlit | Interactive user interface |
| pytest | Automated tests |

## 6. MCP Tool Integration

| Tool | Server | Purpose |
|---|---|---|
| `git_log` | Official `mcp-server-git` | Retrieve recent repository commits. |
| `git_show` | Official `mcp-server-git` | Inspect selected commits and changes when relevant. |
| `search_code_symbol` | Custom FastMCP server | Find source definitions and optionally follow helper calls. |
| `draft_issue_json` | Custom FastMCP server | Validate and save the final JSON report. |

The agent searches recent Git history for evidence related to the candidate code. Relevant commits are optional: an empty commit list does not necessarily indicate a failed execution.

## 7. Project Structure

```text
vipsa-badiyani-agent-capstone/
├── src/
│   ├── app.py
│   ├── config.py
│   ├── prompts.py
│   └── agent/
│       ├── graph.py
│       ├── mcp_server.py
│       ├── rules.py
│       └── schemas.py
├── data/
│   ├── components.json
│   └── setup_repo.py
├── eval/
│   ├── dataset.json
│   ├── dataset_original.json
│   ├── fetch_original_issues.py
│   ├── run_eval.py
│   ├── failure_case.md
│   └── results/
├── tests/
│   └── test_agent.py
├── docs/
│   ├── ui_screenshots/
│   └── langfuse_traces/
├── langgraph_structure.png
├── requirements.txt
├── pyproject.toml
├── .env.example
└── README.md
```

The repository setup script creates local repository copies/worktrees. Reports are generated under `outputs/`. The screenshot directories above describe the intended submission layout.

## 8. Installation and Setup

### Prerequisites

- Python 3.11–3.13
- Git
- [Ollama](https://ollama.com/download)
- Internet access for initial model and repository downloads
- Optional Langfuse account for tracing

Open a terminal in the project root.

### Create a virtual environment

macOS / Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Windows PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

### Install dependencies and model

```bash
python -m pip install -r requirements.txt
ollama pull gemma3:4b
```

Ensure Ollama is running. If it is not already running, start it in a separate terminal with `ollama serve`.

### Configure environment variables

macOS / Linux:

```bash
cp .env.example .env
```

Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

Configure `.env`:

```dotenv
OLLAMA_MODEL=gemma3:4b
OLLAMA_BASE_URL=http://localhost:11434
LANGFUSE_PUBLIC_KEY=
LANGFUSE_SECRET_KEY=
LANGFUSE_HOST=https://cloud.langfuse.com
```

Langfuse credentials are optional for local execution. Never commit `.env` or actual API keys.

### Prepare the example repository and evaluation worktrees

```bash
python -m data.setup_repo
```

This clones [pallets/click](https://github.com/pallets/click) and creates historical worktrees for the evaluation cases.

## 9. Run the Application

```bash
streamlit run src/app.py
```

Open the local URL displayed in the terminal (typically `http://localhost:8501`).

1. Enter a public GitHub repository URL.
2. Enter the issue title and description.
3. Select the desired analysis configuration and enable retry if needed.
4. Start analysis.
5. Inspect the classification, likely target file, candidate files, evidence and execution path.
6. Download the generated JSON report.

### Example input

**Repository:** `https://github.com/pallets/click`

**Title:** AttributeError when generating documentation for a custom ParamType

**Description:** When I create a custom click.ParamType without defining a name attribute, calling to_info_dict() raises an AttributeError. The expected behaviour is that documentation should be generated successfully without crashing.

### Example structured output

The following is an illustrative report based on the demonstrated analysis; the generated reason and evidence may vary between runs.

```json
{
  "issue_id": "demo-example",
  "title": "AttributeError when generating documentation for a custom ParamType",
  "category": "wrong_behavior",
  "severity": "medium",
  "component": "param-types",
  "target_file": "src/click/core.py",
  "reason": "The retrieved code contains a relevant to_info_dict definition that warrants inspection.",
  "confidence": "high",
  "evidence": ["Relevant to_info_dict definition retrieved from source code."]
}
```

A predicted target file and confidence label are not proof of the underlying defect. A maintainer should verify the diagnosis.

## 10. UI Screenshots

### Home page

![Home page](docs/ui_screenshots/01_homepage.png)

### Bug report processing

![Bug report processing](docs/ui_screenshots/02_bug_input_processing.png)

### Analysis result

![Analysis result](docs/ui_screenshots/03_analysis_result.png)

### Agent execution path

![Execution path](docs/ui_screenshots/04_execution_path.png)

### Structured JSON output

![JSON output](docs/ui_screenshots/05_json_output.png)

## 11. Langfuse Observability

Create a Langfuse project, obtain its API keys, configure `.env`, and upload the prompts once:

```bash
python -m src.prompts
```

With Langfuse enabled, executions can be inspected by session, graph node, model call and MCP tool invocation. Evaluation runs also attach deterministic scores to Langfuse dataset experiments.

### Trace overview

![Trace overview](docs/langfuse_traces/01_Traces%20overview.png)

### Agent execution

![Agent execution](docs/langfuse_traces/02_agent_execution.png)

### Issue classification

![Classification](docs/langfuse_traces/03_langfuse_classification.png)

### MCP code search

![MCP search](docs/langfuse_traces/04_langfuse_mcp_code_search.png)

### Retry execution

![Retry execution](docs/langfuse_traces/05_langfuse_retry_execution.png)

A demonstrated crash report initially returned no candidates. The broader search recovered four candidates and execution continued to diagnosis and drafting. This illustrates recovery from insufficient retrieval, not independently verified localization accuracy.

### Structured output

![Structured output](docs/langfuse_traces/06_langfuse_structured_output.png)

### Agent execution timeline

![Execution timeline](docs/langfuse_traces/07_langfuse_execution_timeline.png)

## 12. Evaluation Methodology

The evaluation uses 15 fixed bugs from the Click repository. Each case runs on a historical worktree checked out before its fix commit, reducing leakage from the fixed source code and subsequent Git history. The expected target is the library file changed by the actual fix. Severity and component labels are manually defined.

Two report-text variants are maintained (only the default dataset is reported in the final comparison):

- `eval/dataset.json`: shortened, rewritten reports used during development and the final four-configuration ablation.
- `eval/dataset_original.json`: original GitHub issue descriptions for a separate evaluation.

The evaluator uses fixed rules rather than an LLM-as-a-judge. Each metric is averaged over the evaluated cases; an execution error counts as incorrect.

| Metric | Definition |
|---|---|
| JSON validity | Report passes Pydantic `IssueReport` validation. |
| Target file accuracy | Selected file exactly matches the expected file. |
| Candidate recall | Expected file appears anywhere in the retrieved candidate list. |
| Severity accuracy | Predicted severity matches the manual label. |
| Component accuracy | Predicted component matches the manual label. |
| Retry cases | Number of cases whose execution path contains `broad_search`. |
| Execution errors | Number of cases that raise an execution exception. |

### Reproduce the four-configuration evaluation

```bash
python -m eval.run_eval --mode rules
python -m eval.run_eval --mode llm --no-retry
python -m eval.run_eval --mode llm --no-follow-calls
python -m eval.run_eval --mode llm
```

All four commands use the default shortened-report dataset. Results are saved in `eval/results/`.

## 13. Final Evaluation Results — Shortened Reports

Four runs completed on December 18, 2026, each with 15 cases.

| Metric | Rule-based | LLM without retry | LLM without helper traversal | Complete LLM agent |
|---|---:|---:|---:|---:|
| Test cases | 15 | 15 | 15 | 15 |
| JSON validity | 100% | 100% | 100% | 100% |
| Target file accuracy | **60.0%** | 40.0% | 46.7% | 53.3% |
| Candidate recall | **100%** | 60.0% | 86.7% | 86.7% |
| Severity accuracy | **73.3%** | 53.3% | 53.3% | 53.3% |
| Component accuracy | **93.3%** | 66.7% | 66.7% | 66.7% |
| Retry cases | 7 | 0 | 14 | 9 |
| Execution errors | 0 | 0 | 0 | 0 |

The complete LLM agent generated 15 valid reports, retrieved the correct file in 13 cases and selected it in 8 cases. It correctly classified severity in 8 cases and component in 10 cases.

### Result artifacts

All detailed machine-readable results are retained in the [eval/results](eval/results/) directory. The comparison table above summarizes the final runs; separate evaluation screenshots are not included.

- [Rule-based baseline](eval/results/rules-20261218-225516.json)
- [LLM without retry](eval/results/llm-noretry-20261218-225701.json)
- [LLM without helper traversal](eval/results/llm-nofollow-20261218-232053.json)
- [Complete LLM agent](eval/results/llm-20261218-232446.json)

## 14. Ablation Study

### Impact of adaptive retry

| Metric | Without retry | Complete agent | Change |
|---|---:|---:|---:|
| Candidate recall | 60.0% | 86.7% | +26.7 percentage points |
| Target file accuracy | 40.0% | 53.3% | +13.3 percentage points |

Enabling retry was associated with four additional cases containing the correct candidate and two additional correct final file selections.

### Impact of helper function traversal

| Metric | Without traversal | Complete agent |
|---|---:|---:|
| Candidate recall | 86.7% | 86.7% |
| Target file accuracy | 46.7% | 53.3% |
| Retry cases | 14 | 9 |

Helper traversal was associated with one additional correct file selection and five fewer retries, with unchanged candidate recall.

These comparisons are based on one run per final configuration, not repeated controlled trials. Model variability and the small dataset limit causal and statistical conclusions.

### Rule-based comparison

The repository-specific rules outperformed the complete LLM agent on the shortened reports. The rules were developed alongside these reports, which may favor the baseline. The difference between candidate recall and target accuracy also indicates that retrieval alone is insufficient: the diagnosis must select the correct file from the candidates.

## 15. Testing and Failure Analysis

Run the automated tests:

```bash
python -m pytest
```

For a quick evaluation smoke test:

```bash
python -m eval.run_eval --limit 3
```

The smoke test is not a substitute for the full 15-case evaluation.

Typical failure modes include insufficient symbols, incorrect classification, incorrect ranking of relevant files, and selecting an incorrect candidate even when the expected file was retrieved. A report classified as `not_a_bug` may bypass search entirely. See [failure analysis](eval/failure_case.md) for additional details.

## 16. Limitations

- Evaluation covers only 15 fixed bugs from one Python repository; one case changes accuracy by approximately 6.7 percentage points.
- Component labels and some rules are tailored to Click, so support for other public repositories does not establish generalization.
- The agent predicts one target file; multi-file defects are not adequately covered by the benchmark.
- Model predictions may vary across executions and ambiguous reports can be misclassified.
- Broader search may introduce distracting candidates and does not guarantee correct diagnosis.
- Confidence labels are not calibrated probabilities.
- The system inspects source and history but does not reproduce the defect or verify a fix.

## 17. Future Work

- Evaluate on larger, independent datasets spanning multiple repositories.
- Improve candidate ranking and repository-specific component discovery.
- Compare stronger models and repeat evaluations under controlled settings.
- Add multi-file localization and dependency-aware code retrieval.
- Integrate test execution and evidence-based diagnosis verification in a safe sandbox.

## 18. Conclusion

BugTrace AI demonstrates an end-to-end issue triage workflow integrating LangGraph conditional routing, bounded adaptive search, official and custom MCP tools, local LLM inference, structured output and Langfuse observability. The final shortened-report evaluation achieved 100% schema validity and zero execution errors across all four configurations. The ablation results show the practical contribution of retry and helper traversal to the LLM-based workflow, while the stronger rule-based baseline highlights opportunities for improved classification and candidate selection.

## 19. References

- [LangGraph](https://github.com/langchain-ai/langgraph)
- [Official MCP servers](https://github.com/modelcontextprotocol/servers)
- [FastMCP](https://gofastmcp.com/)
- [Ollama Gemma 3](https://ollama.com/library/gemma3)
- [Langfuse](https://langfuse.com/docs)
- [Streamlit](https://docs.streamlit.io/)
- [Click repository](https://github.com/pallets/click)

---

**Developed by Badiyani Vipsa M.**  

