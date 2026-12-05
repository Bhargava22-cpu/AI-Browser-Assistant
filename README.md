# AI Browser Assistant

A **personal Chrome side-panel extension** connected to your hosted **FastAPI + LangGraph** backend. Read your current webpage, fill profile-based forms, and prepare email/calendar drafts using Gemini 3.5 Flash-Lite. The extension operates on the tab you select in your regular browser; the hosted server does not open a separate Chromium window.

Email sends and calendar writes require explicit review. Forms are filled for manual review and submission. This version is for **one owner**, protected by a private backend access key; it is not a public multi-user service.

## Free API setup

Create an API key in [Google AI Studio](https://aistudio.google.com/api-keys) for a project that shows **Free tier**. Keep Cloud Billing unlinked if you want free-tier-only usage. A key from a paid project still uses that project's billing even if you create a new key. The application does not activate billing, redeem AI Pro credits, or switch to another provider when quota runs out.

Set `GEMINI_API_KEY` privately on your backend. The default `GEMINI_MODEL` is `gemini-3.5-flash-lite`, which Google lists with free-tier access. Availability and quotas depend on your account and region; check AI Studio for your actual limits. [Model pricing](https://ai.google.dev/gemini-api/docs/pricing) and [rate limits](https://ai.google.dev/gemini-api/docs/rate-limits).

Quota exhaustion fails the current request with a clear message; retry when quota is available again. The app does not automatically upgrade or change billing. Google's free-tier data terms apply to the page/profile content you send.

## 1. Deploy your backend

The root Dockerfile runs Python 3.12 and one Uvicorn process. It is suitable for Railway or another Docker host with HTTPS, WebSocket support and a persistent volume. No Chromium download is needed for extension mode.

On Railway:

1. Push this source to a branch of your GitHub repository, then create a service from that branch. Railway detects the root Dockerfile. Alternatively, deploy this directory with your authenticated Railway CLI.
2. Attach a persistent volume at **`/app/data`**. This preserves profiles, task history, draft records and Google tokens. Use a single service replica.
3. Set these environment variables in the hosting dashboard:

| Variable | Value |
|---|---|
| `AGENT_MODE` | `extension` (also the Dockerfile default) |
| `AGENT_ACCESS_KEY` | A random private string with at least 32 characters |
| `GEMINI_API_KEY` | Your key from an AI Studio Free-tier project |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite`, or a tool-capable model available to your account |
| `AGENT_TIMEZONE` | Your timezone, e.g. `Asia/Kolkata` |
| `AGENT_DB_PATH` | `/app/data/agent.db` (Dockerfile default) |
| `GOOGLE_CREDENTIALS_DIR` | `/app/data/credentials` (Dockerfile default) |

You can generate an access key locally with `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`. Keep it private. Do not put secrets in Git, the extension source, or the extension ZIP.

4. Generate an HTTPS public domain for the service. Set **`PUBLIC_BASE_URL`** to that origin, such as `https://your-service.up.railway.app`, and redeploy. Set the service healthcheck to `/health`.
5. Open `https://your-service.up.railway.app/health`; it should return status `ok` and version `0.3.1`. All application endpoints require your access key. WebSocket streams use short-lived, one-use tickets rather than the key in a URL.

Hosting allowances and Gemini limits are separate. Free services can sleep or restart; interrupted execution needs a new command. A persistent volume keeps the saved data. Leaving an idle side panel open does not maintain a browser polling loop; it polls only while one of this session's tasks is active.

## 2. Build and load the extension

Requires Node.js 22.12+ (or another version supported by Vite 8).

```bash
cd frontend
npm ci
npm run build:extension
```

In Chrome, open `chrome://extensions`, enable **Developer mode**, choose **Load unpacked**, and select **`frontend/extension-dist`**. For a downloaded extension ZIP, extract it first and select the extracted folder containing `manifest.json`.

Open a normal HTTP(S) webpage and click the extension toolbar icon. The side panel will ask for:

- Your hosted backend URL.
- Your backend access key, not your Gemini key.

Approve access to your backend when Chrome asks. The URL is remembered locally; the access key is kept in browser-session storage, so enter it again after restarting Chrome. Save your actual details in the **Profile** tab. No sample identity is loaded automatically.

The extension uses `activeTab` access to the page selected with its toolbar icon. It requests optional network access only for the backend URL you configure. When you run a command, relevant page text, form labels and profile facts may be sent to your backend and Gemini. It does not send your browser cookies or passwords to the backend.

## 3. Connect Google services (optional)

Page reading, form filling, email drafting and calendar drafting work without Google OAuth. To actually send email or create calendar events:

1. In Google Cloud, enable Gmail API and Google Calendar API and configure the OAuth consent screen. Add your account as a test user while the app is in testing.
2. Create a **Web application** OAuth client, rather than a Desktop client.
3. Register the exact redirect URI: `https://your-service.up.railway.app/auth/google/callback`.
4. Set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` privately on the backend and redeploy.
5. In the extension's **Connection** tab, choose **Connect Gmail** and/or **Connect Google Calendar**. Complete consent in the new tab, then refresh connection status.

OAuth uses state validation and PKCE. Gmail and Calendar store separate token files on the volume. No browser is launched on the server. Sending uses `gmail.send`; calendar creation uses `calendar.events`. An approved event with attendees may send invitations.

## Usage and boundaries

Examples:

- `Summarise this page.`
- `Fill this form using my profile.`
- `Draft an email to mentor@example.com asking for a meeting and prepare a calendar event for tomorrow at 3pm.`

Keep the side panel open while a task runs. A task stays bound to the tab selected when it began. Click the toolbar icon on another page before starting a command there. Navigation tools stay on the selected page's origin; open other websites manually and select them with the toolbar icon.

Text, textarea, select, radio and checkbox fields are supported. File uploads, passwords, payment/verification fields and agreement fields need manual input. Browser file uploads cannot use a server-side resume path. Cross-origin frames and restricted browser pages are not supported. Some sites' custom controls may require manual edits. Review generated text before submitting.

The backend persists browser requests and reserves each action before execution. Reconnecting panels do not automatically repeat an already claimed write. Requests time out clearly if the panel disconnects. Unknown external write outcomes are never automatically retried.

## Structure

```text
backend/app/
  main.py, config.py, auth.py  Startup, settings and owner authentication
  agent/                      LangGraph loop, tools and workflow lifecycle
  api/                        Tasks, profiles, drafts, browser bridge, hosted OAuth
  services/                   Browser bridge, forms, email, calendar, model clients
  storage/                    Async SQLite tables and queries
frontend/
  public/manifest.json        Manifest V3 configuration
  public/background.js        Toolbar behavior and selected-tab action dispatcher
  public/page-tools.js        Fixed page-reading and form-filling operations
  src/                        Shared React dashboard and connection UI
  tests/                      DOM and extension-worker regression tests
scripts/package_extension.py  Creates a ZIP from the extension build
Dockerfile                   Hosted backend image
ARCHITECTURE.md               Application design
```

## Checks and packaging

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest -q
cd frontend
npm ci
npm run test:extension
npm run build:extension
npm run lint
cd ..
python scripts/package_extension.py extension.zip
```

Backend tests exercise the real LangGraph/API/SQLite flow with scripted model responses and mocked external services. Extension tests execute the packaged page script in a test DOM and verify the worker's tab/message boundaries. They do not replace a live test in Chrome with your hosted URL and real credentials. Docker build/deployment, real Google consent and real model quality need their own live verification.

For local development of the extension backend, set the same environment variables but use paths in your checkout and start `uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log`. The extension also accepts a loopback backend URL for testing. Google OAuth requires the configured HTTPS callback.

The earlier standalone local dashboard remains available with `AGENT_MODE=local`, no access key, and `npm run dev` in frontend/. Only that legacy mode uses Playwright; install Chromium with `playwright install chromium` if using it. The hosted extension path uses the user's existing tab.
