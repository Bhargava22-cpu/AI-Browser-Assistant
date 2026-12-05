# Architecture

## Personal hosted extension

The React dashboard is built as a Chrome Manifest V3 side panel. The Python FastAPI backend hosts a single LangGraph model/tool loop, profile/task/draft storage and Google API integrations. It runs as one process/replica with a persistent SQLite volume. AGENT_MODE=extension requires an owner access key of at least 32 characters; the public service does not permit unauthenticated commands or profile access.

```text
Side panel → authenticated FastAPI → LangGraph → Gemini
     ↕                   ↕
Browser worker       async SQLite
     ↕                   ↕
Selected webpage     drafts + Google APIs
```

## Browser execution

Each command carries a random browser-session client ID. The extension records the selected tab against the task ID. Browser tools create durable BrowserAction rows; the panel polls for pending actions only while that browser session has active tasks. It claims an action atomically, asks its extension worker to execute a fixed packaged operation, caches the result in session storage and posts it back. The backend waits for the result or records a disconnect timeout. Claimed actions are not automatically re-executed after a reconnect.

The worker accepts commands only from the extension's own side-panel page and checks the selected tab. There is no remote JavaScript evaluator. Supported operations are same-origin navigation, visible-text reading, form inspection and filling registered field IDs. The content script keeps a revision token and live field registry to reject stale plans. Passwords, uploads, verification/payment fields and agreement controls are left for manual input. Browser cookies are not transferred to the server. Cross-origin iframes require manual handling.

Mapping, grounded answer generation and reply matching reuse the Python form services. The browser-facing layer uses serializable field descriptions rather than Playwright Frame objects. Missing values pause the graph; replying schedules continuation asynchronously so the panel can keep executing browser requests while it runs.

## Graph, events and recovery

The same graph handles single- and multi-tool commands:

```text
START → model → tools → model → ... → END
                 └─ missing information → awaiting_input
```

TaskEvent rows contain structured event types, payloads, IDs and timestamps. Each WebSocket subscriber reads its own database cursor; reconnects do not consume another client's events. An authenticated HTTP request obtains a short-lived ticket bound to a task; the ticket can authorize one WebSocket connection. The owner access key never goes into the WebSocket URL.

Profiles, tasks, events, drafts and browser requests persist in SQLite. Graph messages and active field context remain in memory. A backend restart marks interrupted tasks and browser requests failed while retaining pending approvals. A browser restart loses session keys/tab bindings; active work may need cancellation and a new command.

## Approvals and Google accounts

Only explicit approval endpoints can send an email or create an event. The agent has draft tools only. Atomic draft claims prevent duplicate concurrent execution. A task stays awaiting_confirmation until all its drafts are resolved; failures are recorded without automatically repeating uncertain external writes.

Hosted Google authorization uses a Web OAuth client, an HTTPS callback, expiring one-use state and PKCE. The owner starts consent from an authenticated endpoint. Token exchange and storage happen on the backend; separate Gmail and Calendar tokens are saved on the private volume. The extension does not receive Google refresh tokens or the Gemini key.

## Scope

This version serves one owner and one active workflow at a time. Sharing the access key shares access to the same profile and task history. Multi-user accounts, public Chrome Web Store distribution and billing are outside this version. Model-generated text and form output must be reviewed by the user. Live browser/provider verification is distinct from the offline regression suite.

The optional standalone local mode retains the original Playwright worker and development dashboard. The extension build reuses the React source, not a second interface implementation.
