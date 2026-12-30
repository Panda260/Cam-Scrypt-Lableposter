# Cam-Scrypt-Lableposter

A small Flask service that stamps a "cam" badge (`cam.png`) onto every poster in a Jellyfin and/or Silo library. A `POST` to `/webhook` starts a background job that downloads each poster, overlays the badge and uploads the result back.

## How it works

1. `POST /webhook` returns HTTP 200 immediately and starts the job in a background thread.
2. The job checks that `cam.png` exists, then **waits 900 seconds (15 minutes)** — giving the media server time to finish scanning and fetching metadata/artwork for newly added media.
3. Jellyfin and Silo are processed one after the other, each only if configured. A failure on one does not stop the other.
4. It verifies that the configured library exists and fetches its items: movies, series and box sets from Jellyfin, movies and series from Silo.
5. For each item it downloads the full-size poster, scales the badge to the full poster width, pastes it at the top edge, saves it as JPEG (quality 95, converting RGBA/LA/P posters to RGB) and uploads it back.
6. Progress is logged every 10 items, followed by a final summary.

> **Note:** Uploaded posters replace the originals. Every run processes the whole library again, so posters that already have a badge get another one on top. Because the badge sits at the same position, this usually looks the same, but keep it in mind if you use a semi-transparent badge.

## Configuration

Configure Jellyfin, Silo or both. A server is enabled when all three of its variables are set and skipped when none are; a partial setup stops the service at startup.

| Variable | Default | Description |
|---|---|---|
| `JELLYFIN_URL` | – | Jellyfin base URL, e.g. `http://jellyfin.local:8096` |
| `API_KEY` | – | Jellyfin API key (Dashboard → API Keys) |
| `LIBRARY_ID` | – | ID of the Jellyfin library to process |
| `SILO_URL` | – | Silo base URL, e.g. `http://silo.local:8080` (the native port, not the Jellyfin-compatible one) |
| `SILO_API_KEY` | – | Unscoped Silo API key of an admin account |
| `SILO_LIBRARY_ID` | – | ID of the Silo library to process, e.g. `4` |
| `WEBHOOK_PORT` | `5000` | Port the webhook server listens on |

Jellyfin authentication uses the `Authorization: MediaBrowser Token="<API_KEY>"` header, which Jellyfin 10.11+ requires (the old `X-Emby-Token` / `api_key` methods are disabled there by default).

To find the library ID, start a run with any value: the job lists all libraries with their IDs in the log before aborting because the target library was not found.

## Docker

Images are built by GitHub Actions and published to GHCR on every push:

- `ghcr.io/panda260/cam-scrypt-lableposter:latest` — `main` branch
- `ghcr.io/panda260/cam-scrypt-lableposter:<branch>` — any branch
- `ghcr.io/panda260/cam-scrypt-lableposter:sha-<commit>` — a specific build

`cam.png` is included in the image. Mount your own file over `/app/cam.png` to change the badge without rebuilding.

### Docker Compose

This example uses both servers; remove the three lines of the one you do not need.

```yaml
services:
  cam-poster:
    image: ghcr.io/panda260/cam-scrypt-lableposter:latest
    restart: unless-stopped
    environment:
      - JELLYFIN_URL=http://jellyfin.local:8096
      - API_KEY=your_api_key
      - LIBRARY_ID=your_library_id
      - SILO_URL=http://silo.local:8080
      - SILO_API_KEY=your_silo_api_key
      - SILO_LIBRARY_ID=your_silo_library_id
      - WEBHOOK_PORT=5000
    ports:
      - "5000:5000"
    volumes:
      - ./cam.png:/app/cam.png:ro   # optional: custom badge
```

### Build locally

```bash
docker build -t cam-poster .
docker run --rm -p 5000:5000 \
  -e JELLYFIN_URL=http://jellyfin.local:8096 \
  -e API_KEY=your_api_key \
  -e LIBRARY_ID=your_library_id \
  cam-poster
```

## Triggering

```bash
curl -X POST http://localhost:5000/webhook
```

Response:

```json
{"status": "success", "message": "Webhook received, timer started (300 seconds)", "timestamp": 1760000000.0}
```

The message text is outdated; the actual delay is 900 seconds. Each request starts its own job, so several triggers in quick succession run in parallel.

The endpoint fits well with the Jellyfin Webhook plugin (e.g. on "Item Added"), but any HTTP client works — the request body is ignored.

## Running without Docker

Requires Python 3 (the Docker image uses 3.11).

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

export JELLYFIN_URL="http://jellyfin.local:8096"
export API_KEY="your_api_key"
export LIBRARY_ID="your_library_id"
export WEBHOOK_PORT=5000
python main.py
```

Run it from the repository directory: `cam.png` is looked up relative to the current working directory.

## Troubleshooting

- Logs: `docker compose logs -f cam-poster` or `docker logs -f <container>`.
- Nothing happens after the trigger: the job is still in its 15-minute countdown (`Countdown N` lines in the log).
- `Badge file missing: cam.png`: the file is not in the working directory (`/app` in the container).
- `Target library ... not found` / `Silo library ... not found`: wrong `LIBRARY_ID` / `SILO_LIBRARY_ID`, or the API key lacks access. Compare with the library list printed just before.
- HTTP 401 errors: invalid `API_KEY` or `SILO_API_KEY`.
- HTTP 403 errors from Silo: the key is scoped, or its account is not an admin.
- `Incomplete configuration, missing: ...`: only some of a server's variables are set.
- `Error downloading image`: the item has no poster yet.
- The startup log mentions a `/status` endpoint; it is not implemented.

## Tests

```bash
uv run --with-requirements requirements-dev.txt python -m pytest
```

## Production notes

- The service uses Flask's development server and has no authentication on `/webhook`. Only expose it on a trusted network, or put it behind a reverse proxy that restricts access.
