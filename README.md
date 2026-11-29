# MAGI-AWS

Multi-Agent-Generation-IaC-for-AWS

`frontend/` contains the React and TypeScript workspace. `backend/` contains the FastAPI web app and the route for questions about generated artifacts. It installs `multi-agent-system/` as a package and shares its workflow, model adapters, run API and SQLite store. The web backend is the entry point for future app features such as user authentication.

## Run locally on one port

Use Node.js 20.19+ in the 20 series or 22.12+, and Python 3.12+.

```bash
# From app/frontend
npm ci
npm run build

# From app/backend
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e ../../multi-agent-system -e .
python -m iac_studio
```

Open `http://127.0.0.1:8000`. The default fixture provider runs offline. Type a request for a private S3 bucket with versioning, answer the region question, and inspect Architecture, Terraform, or Checklist. Click a diagram object to see its Terraform configuration, such as a security group's inbound and outbound rules. Select a resource, source file, or completed checklist item and use **Add to chat** to ask about it. The architecture preview reads the same Draw.io XML offered for download. Its resource images come from the [AWS Architecture Icons package](https://aws.amazon.com/architecture/icons/).

New diagrams follow the [MAGI-AWS architecture export standard](../docs/spec/05-architecture-export.md). The preview uses the official draw.io viewer hosted with the app, so it can render the generated XML without contacting a third-party diagram server.

From `backend/`, the app stores chat history, runs, and artifacts in `app/.iac-agent/runs.sqlite`. Override the database with `--db` or `IAC_DATABASE`. Recent chat IDs and titles are stored in the current browser.

## Develop the frontend

Run these commands in separate terminals.

```bash
# app/backend
IAC_ALLOWED_ORIGIN=http://127.0.0.1:5173 .venv/bin/python -m iac_studio --api-only

# app/frontend
npm run dev
```

Vite forwards `/api` and `/healthz` to `http://127.0.0.1:8000`. Set `IAC_BACKEND_URL` to change the target. If the development API requires `IAC_API_TOKEN`, set it in the environment of the Vite server so the proxy can send it.

Configure DeepSeek, Bedrock, or an OpenAI-compatible provider in the Python process. Live model runs require Terraform CLI, the provider mirror, and the lockfile for the `terraform` profile. [Provider and Terraform setup](../multi-agent-system/README.md#chọn-provider-và-workflow)

## Test the workflow

From `frontend/`, install Chromium for Playwright and run the browser suite. It starts a fixture backend on a temporary loopback port with its own SQLite database. Set `IAC_TEST_PYTHON` if you installed the backend in a different virtual environment.

```bash
npx playwright install chromium
npm run test:e2e
```

The suite checks the activity indicator, reload and resume, Draw.io XML, Terraform, the checklist, attachment-based chat, a ZIP download, mobile width, and an unsupported DynamoDB request.
