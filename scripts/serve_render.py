"""Start the synthetic-only Render service with a single application process."""

import os

import uvicorn

from app.main import create_synthetic_app


def main() -> None:
    hostname = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "")
    external_url = os.environ.get("RENDER_EXTERNAL_URL", "")
    if external_url != f"https://{hostname}":
        raise SystemExit("Render hostname and HTTPS URL must agree.")
    raw_port = os.environ.get("PORT", "")
    if not raw_port.isascii() or not raw_port.isdecimal() or len(raw_port) > 5 or not 1 <= int(raw_port) <= 65535:
        raise SystemExit("Render PORT must be a valid TCP port.")
    app = create_synthetic_app(render_hostname=hostname)
    uvicorn.run(app, host="0.0.0.0", port=int(raw_port), workers=1, proxy_headers=False,
                limit_concurrency=64, access_log=False, server_header=False, timeout_keep_alive=5)


if __name__ == "__main__":
    main()
