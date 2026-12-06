# MIMI NI MKULIMA

**MIMI NI MKULIMA** (Swahili for “I am a farmer”) is a web platform for farmers,
livestock keepers, and agricultural experts. It brings practical learning,
community content, farm-management tools, AI assistance, and expert communication
into one place.

## Why this project matters

Farmers often need to look in several places for practical guidance, learning
materials, and people who can answer questions. This project aims to make those
resources easier to find and use: users can learn about crops and livestock,
share farming experiences, ask Agro AI agriculture-related questions, and
communicate with other users and experts. The interface supports English and
Kiswahili.

## Architecture at a glance

```mermaid
flowchart TD
    Browser["Browser"]
    UI["Frontend<br/>HTML, CSS, JavaScript"]
    API["FastAPI application<br/>Backend/main.py"]
    Local["Browser localStorage<br/>preferences and local app data"]
    SQLite["SQLite<br/>accounts, sessions, posts, messages"]
    Files["Assets<br/>images and uploaded videos"]
    Services["Optional external services<br/>Gemini, Brave, YouTube, email/SMS"]
    PgDB["Optional PostgreSQL schema<br/>posts, full-text and vector search"]

    Browser --> UI
    UI <-->|"HTTP / JSON"| API
    UI <-->|"WebSocket signaling and messages"| API
    UI <--> Local
    API <--> SQLite
    API --> Files
    API <-->|"when configured"| Services
    PgDB -. "separate migration/schema path" .- API
```

In the default local setup, FastAPI serves both the frontend and the API from
`http://127.0.0.1:8000`. The frontend stores some preferences and app data in
the browser's `localStorage`; account, post, and private-message features use
the backend. The communications database is SQLite and is created when the
backend starts.

The PostgreSQL scripts in `Database/` describe a separate schema for users,
posts, full-text search, and `pgvector` embeddings. The current API's
communications and posts routes use their own SQLite tables, so applying the
PostgreSQL migration is not required to run the app and does not switch the
running API to PostgreSQL.

## Project structure

```text
.
├── Backend/
│   ├── main.py                 # FastAPI app, route registration, static hosting
│   ├── api/
│   │   ├── ai.py               # Agro AI chat and post moderation
│   │   ├── communication.py   # Accounts, posts storage, messaging, WebSocket
│   │   ├── media.py            # Image search and media uploads
│   │   ├── posts.py            # Public post feed and post search
│   │   ├── user.py             # Account-related endpoints
│   │   └── websearch.py        # Web, video, and Wikipedia search
│   ├── core/                   # Settings and email helpers
│   ├── schemas/                # Pydantic data models
│   ├── requirements.txt
│   └── .env.example            # Backend environment-variable template
├── Frontend/
│   ├── MIMI NI MKULIMA.html    # Main page and navigation shell
│   ├── app.js                  # Main interface and application behavior
│   ├── styles.css              # Shared styles
│   └── pages/                  # Home, account, chat, stream, learn, etc.
├── Assets/
│   ├── images/                 # App artwork and illustrations
│   └── uploads/                # Sample and user-uploaded media
├── Database/
│   ├── 001_initial_schema.sql  # PostgreSQL/pgvector schema
│   ├── migrate.py              # PostgreSQL migration helper
│   ├── verify_schema.sql       # PostgreSQL schema checks
│   └── queries.sql            # Example PostgreSQL queries
└── README.md
```

## How the application works

1. The browser loads the main HTML page and JavaScript interface. Page-specific
   HTML, CSS, and JavaScript are organized under `Frontend/pages/`.
2. The frontend keeps selected local data and settings in browser storage, and
   calls the FastAPI backend for shared features.
3. FastAPI serves the UI and exposes JSON endpoints under `/api/v1`. It also
   serves files from `Assets/`.
4. On startup, the backend initializes its SQLite communications database and
   adds videos from `Assets/uploads/` to the public stream if they have not
   already been added.
5. Optional integrations provide AI, web/video search, and email or SMS
   delivery. The basic site can start without configuring every integration.

## Main features

- **Learning and discovery:** Browse farming and livestock information and
  search for web pages, videos, and images.
- **Community stream:** Browse, search, publish, update, and delete posts.
- **Agro AI:** Ask agriculture and livestock questions; AI requests require a
  configured Gemini API key.
- **Farm tools:** Use account and farm-management features in the app, with
  applicable local data saved in the browser.
- **Expert communication:** Register and sign in, find experts, exchange private
  messages, and start in-app audio/video calls using WebRTC.
- **Bilingual interface:** Switch between English and Kiswahili.

Expert roles are self-selected during signup and are not independently verified
by the application. Calls use in-app WebRTC rather than the phone dialer; both
participants need to be signed in and online.

## Run locally

### Requirements

- Python 3.10 or later
- `pip`
- A modern browser
- Optional: `ffmpeg` if you want to trim uploaded video

### Start the app

From the repository root:

```bash
cd Backend
python -m venv .venv
```

Activate the virtual environment:

```bash
# macOS / Linux
source .venv/bin/activate

# Windows PowerShell
.venv\Scripts\Activate.ps1
```

Install dependencies and run the development server:

```bash
python -m pip install -r requirements.txt
uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

Then open **http://127.0.0.1:8000/**. Interactive API documentation is
available at **http://127.0.0.1:8000/docs**, and the health endpoint is
**http://127.0.0.1:8000/health**.

For frontend-only work, you can serve `Frontend/` with a local static server
(for example, VS Code Live Server). The frontend expects the API at port 8000
when served on ports 5500 or 8765; allow the matching origin in `CORS_ORIGINS`
if you use another host or port.

## Configuration

The backend reads settings from environment variables and `Backend/.env`.
Start with the template:

```bash
cd Backend
cp .env.example .env
```

Set only the integrations you plan to use:

| Variable(s) | Used for |
| --- | --- |
| `GEMINI_API_KEY` | Agro AI and AI-assisted post moderation |
| `BRAVE_API_KEY` | Web and video search |
| `YOUTUBE_API_KEY` | YouTube video search |
| `BREVO_API_KEY`, `BREVO_SENDER_EMAIL`, `BREVO_SENDER_NAME` | Email delivery through Brevo |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, `SMTP_STARTTLS` | SMTP email delivery |
| `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER` | SMS delivery when configured |
| `COMMS_DB_PATH` | SQLite communications database file (defaults to `Backend/communications.sqlite3`) |
| `CORS_ORIGINS` | Comma-separated allowed browser origins |
| `COOKIE_SECURE` | Set to `true` when serving over HTTPS |
| `WEBRTC_ICE_SERVERS` | JSON array of WebRTC STUN/TURN server configuration |

`Backend/.env.example` lists SMTP, search, Twilio, communications, CORS, and
WebRTC settings. Add `GEMINI_API_KEY` or Brevo settings to your local `.env`
when using those integrations; never commit real API keys, passwords, or TURN
credentials.

## Using the app

1. Open the app and choose **Home**, **Learn**, or **Stream** to explore farming
   and livestock content.
2. Create an account from **Account** to publish posts and use shared account
   and communications features. Select the role that best describes you.
3. Create a text, image, or video post from the stream. Image/video files are
   uploaded to the backend and served from `Assets/uploads/`.
4. Use **Chat** to find experts and send a private message. For audio/video,
   both people must be signed in and online; network conditions may also require
   a configured TURN server.
5. Open **Settings** to adjust the interface, including language and appearance.

## API overview

The backend's interactive API page at `/docs` is the authoritative reference
for request and response schemas. Main route groups include:

| Route | Purpose |USB-to-serial adapter.
| --- | --- |
| `/api/v1/users` | User account operations |
| `/api/v1/ai` | AI chat and post moderation |
| `/api/v1/media` | Image search and uploads |
| `/api/v1/communications` | Accounts, experts, messages, and WebSocket signaling |
| `/api/v1/search` | Web, video, and Wikipedia searches |
| `/api/v1/posts` | Public feed, search, and post management |

The backend also exposes `/api/v1` user compatibility routes.

## Optional PostgreSQL schema

The database migration is not needed for the default application startup. To
apply it, use a PostgreSQL databaseBackend with the `pgvector` extension available.
From the repository root, set a connection string and run:

```bash
export DATABASE_URL="postgresql://USER:PASSWORD@HOST:5432/DB_NAME"
python Database/migrate.py
```

On Windows PowerShell, set the variable with
`$env:DATABASE_URL = "postgresql://USER:PASSWORD@HOST:5432/DB_NAME"`.
The helper requires `psql` or an available PostgreSQL Python driver. To validate
the schema file without connecting to a database, run:

```bash
python Database/migrate.py --dry-run
```

The schema and example queries are documented in [Database/README.md](Database/README.md).

## Deployment notes

- Use HTTPS in production and set `COOKIE_SECURE=true`.
- Restrict `CORS_ORIGINS` to the exact frontend origins you deploy.
- Configure real STUN and TURN services for reliable WebRTC calls; the example
  public STUN server alone cannot connect peers on every network.
- The default SQLite communications database and WebSocket presence are designed
  for a single API worker. Multi-worker or multi-instance deployments need
  shared storage and shared signaling/presence.
- Back up the SQLite database and uploaded media. Keep `Assets/uploads/`
  available to the backend so seeded video posts continue to resolve.
- Keep credentials in deployment secrets or an untracked `.env`, not in source
  control.

## License

No license file is currently included. Contact the repository owner before
redistributing or reusing this project.