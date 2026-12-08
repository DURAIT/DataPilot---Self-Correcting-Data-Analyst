# DataPilot — Self-Correcting Data Analyst

A business owner uploads a sales file and asks a question in plain English. A small team of [Microsoft AutoGen](https://microsoft.github.io/autogen/) agents plans the work, writes pandas and matplotlib, runs that code in a sandbox, and checks the result. If the code throws, the coder reads the error and repairs it. Nobody has to debug it by hand.

The sample question, from the spec:

> Which category had the biggest revenue drop in September vs August, and which region caused most of it?

On `sales_2026.csv` the sandbox script's answer is: **Electronics** fell from **$44,229.20** in August to **$19,874.05** in September (down 55.1%). **South** caused most of that drop (87.6%).

## What you are looking at

If you know Java, this is the map:

| Java idea | DataPilot |
| --- | --- |
| Spring controller | FastAPI routes in `backend/app/api/routes.py` |
| A service class | `backend/app/services/orchestrator.py` |
| JPA entity | SQLAlchemy models in `backend/app/models.py` |
| A worker with one job | An AutoGen agent with one system message |
| A loop that calls those workers | `RoundRobinGroupChat`, or `SelectorGroupChat` for the stretch goal |
| A method the worker is allowed to call | An MCP tool (`inspect_dataset`, `execute_python`, …) |
| Not running untrusted code inside the app process | The sandbox |

Demo mode does not call OpenAI. It still uses the real AutoGen team classes, the real MCP server, and a real Python process in the sandbox. The first script has a bad column name (`unitprice`). The executor returns the `KeyError`. The coder sends a fixed script. The reviewer says `APPROVED` only after the files and the numbers check out.

## Agents

| Agent | Job |
| --- | --- |
| Planner | Reads the question and the real columns, then writes a short plan. |
| Coder | Writes pandas and matplotlib. Rewrites the script when it gets an error. |
| Executor | `CodeExecutorAgent`. Runs Python only, inside the sandbox. |
| Reviewer | Checks that the answer matches the question, the numbers came from the script, and the charts are labelled. Replies `APPROVED` or sends the work back. |
| User proxy | You. After the reviewer stops the team, you approve the answer or ask a follow-up. |

The team stops on this rule, from the spec:

```python
TextMentionTermination("APPROVED") | MaxMessageTermination(12)
```

Only the reviewer is supposed to write `APPROVED`. A code error does not wait for you.

## Layout

```
backend/app/agents/     AutoGen team, prompts, demo runner, live runner
backend/app/mcp_server.py
backend/app/sandbox.py  child process, secrets stripped, files cannot escape the run folder
backend/app/rag.py      optional FAISS + NetworkX memory (ENABLE_RAG)
sandbox/server.py       container watcher used when SANDBOX_MODE=docker
frontend/               React + Vite + TypeScript, Tailwind, shadcn/ui
backend/data/sales_2026.csv
backend/data/sales_2026.xlsx   Sales and Targets sheets
```

## VS Code

Supported Python is **3.12.x**. The dependency pins in `backend/requirements.txt` are resolved for that version, including Windows 64-bit wheels.

1. Install Python 3.12, Node.js 20 or newer, and the VS Code Python extension.
2. Open this folder. If you want the full stack, also install Docker Desktop.
3. Create the virtualenv (commands below) and choose it as the interpreter: `.venv` on macOS/Linux, `.venv\Scripts\python.exe` on Windows.
4. Copy `.env.example` to `.env`. Leave `OPENAI_API_KEY` empty to use demo mode.
5. Two terminals: one for the API, one for the website. In each terminal, activate the same venv before you start the API.

### macOS and Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
cd backend
pip install -r requirements.txt
python -m uvicorn app.main:app --reload --port 8000

# terminal 2, from the repo root, venv optional
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. Click **Use sales_2026.csv**, leave the sample question, and click **Run analysis**.

### Windows (PowerShell)

`python` in these commands must be Python 3.12. Check with `python --version` before you create the venv. If that prints another version, install 3.12 and open a new terminal, or create the venv with `py -3.12 -m venv .venv` instead.

```powershell
cd path\to\DataPilot
python -m venv .venv
.venv\Scripts\Activate.ps1
cd backend
pip install -r requirements.txt
python -m uvicorn app.main:app --reload --port 8000
```

Second terminal, for the website:

```powershell
cd path\to\DataPilot\frontend
npm install
npm run dev
```

If PowerShell refuses to run `Activate.ps1`, run this once in that window and then activate again:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

The prompt should show `(.venv)`. `python -m uvicorn` uses that venv's Python. A bare `uvicorn` command can come from a global install, which does not have these packages. The usual result is `ModuleNotFoundError: No module named 'autogen_agentchat'`.

`sqlite3.OperationalError: unable to open database file` on startup means the SQLite path could not be created. Copy `.env.example` to `.env` in the repo root. `DATABASE_URL=sqlite+aiosqlite:///./backend/datapilot.db` is relative to that repo root, so the file is `<repo>\backend\datapilot.db` whether you start the server in the repo root or in `backend\`. The same rule applies to `SANDBOX_ROOT` and `DATA_DIR`. From the repo root, point uvicorn at the package with `--app-dir backend`:

```powershell
python -m uvicorn --app-dir backend app.main:app --reload --port 8000
```

If the Executor says the script ran longer than 45 seconds, the child process did not exit. On Windows that usually means Matplotlib tried to open a window, or the script inherited the server's console pipe and waited on it. The sandbox now starts the script with `stdin` closed, `MPLBACKEND=Agg`, and `sys.executable` (the venv's Python). It uses `subprocess.run` on a worker thread, because `uvicorn --reload` installs the Selector event loop, and that loop cannot start asyncio subprocesses (`NotImplementedError`). A timeout stops the team with a plain error instead of looping until the 12-message limit. If a local sandbox run still fails, use Docker mode (`SANDBOX_MODE=docker` and `docker compose up --build`).

SQLite is the default database for this laptop path. You do not need PostgreSQL installed. Docker Compose switches the API to PostgreSQL.

## Environment

| Variable | Meaning |
| --- | --- |
| `OPENAI_API_KEY` | Required only for **Live model**. Demo ignores it. |
| `OPENAI_MODEL` | Default `gpt-4o-mini`. |
| `DATABASE_URL` | `sqlite+aiosqlite:///...` locally, `postgresql+asyncpg://...` in Compose. |
| `SANDBOX_MODE` | `local` or `docker`. |
| `SANDBOX_ROOT` | Folder whose children are the run directories. |
| `ENABLE_RAG` | `true` turns on the FAISS index and the NetworkX column graph. |
| `DEMO_MESSAGE_DELAY_MS` | Pause between demo messages so the page can stream them. |
| `MAX_MESSAGES` | Hard stop. Default 12. |
| `CORS_ORIGINS` | The website origins the API accepts. |

## Docker

```bash
docker compose up --build
```

- Website: http://localhost:8080
- API: http://localhost:8000/api/health
- Postgres: `localhost:5432`, database `datapilot`, user and password `datapilot`
- Sandbox: no published port and **no network**. The API drops `request.json` in a shared folder. The sandbox container runs the script and writes `result.json`.

Put a real key in `.env` before choosing **Live model**. Compose passes `OPENAI_API_KEY` through.

## Tests

From the repo root, with the virtualenv active:

```bash
cd backend
pytest
cd ../frontend
npm run typecheck
npm run build
cd ..
docker compose config
```

`pytest` does not call OpenAI and does not need Postgres. It checks the error-then-fix demo, the MCP tools, the sandbox folder, the Excel sheets, and the one-page PDF.

Screenshots from a demo run are in `docs/screenshots/`: the dashboard, the error then the fix, the answer with charts, and the approval.

## How a run moves

```
Ask → Plan → Code → Run → Review → Answer
         ^              |
         |              | error or a weak answer
         +---- Coder ---+
```

Round robin gives each agent a turn. Selector mode (the toggle, and `SelectorGroupChat` when the model is live) sends an error straight back to the coder.

Outputs:

- The transcript, including the error and the fix
- The reviewer's decision
- A short answer with the figures the script printed
- Chart PNGs, csv tables, and `analysis.py` (re-run that file in the same folder to get the same numbers)
- A one-page PDF

Excel uploads keep every sheet. A sheet named `Sales` is the one copied to `sales.csv` inside the sandbox. The Targets sheet stays in `sales.xlsx` for the planner to see.

## MCP tools

The stdio server is `python -m app.mcp_server`. AutoGen attaches to it with `McpWorkbench`.

| Tool | What it does |
| --- | --- |
| `inspect_dataset` | Columns, sheets, row count, three sample rows. Read only. |
| `execute_python` | Writes a `.py` file in the run folder and runs it in the sandbox. |
| `list_artifacts` / `read_artifact` | Charts and tables from that same folder. |
| `search_past_analyses` | Optional. Returns a disabled note unless `ENABLE_RAG=true`. |

`execute_python` and the local runner both refuse to `exec` the script inside the API. They start a separate Python process whose current directory is the run folder, with `OPENAI_API_KEY` and `DATABASE_URL` removed. A file written outside that folder is deleted and the run fails.

## RAG

Leave this off until you want it. With `ENABLE_RAG=true`, approving an answer stores the question in a FAISS index (a local word hash, so it does not call an embedding API) and links the dataset, columns, and run in a NetworkX graph. The planner can call `search_past_analyses`. The numbers still come from the script.

## Live mode

Choose **Live model** in the header area after `OPENAI_API_KEY` is set, and restart the API so it sees the variable. The planner, coder, and reviewer then use the OpenAI chat client. The executor is still the sandbox, reached through the MCP `execute_python` tool. This path is implemented and covered by a shape test that does not spend an API call. A full live conversation was not run in this environment because there is no key here.
