"""Development entry point.

Production deployments should serve the WSGI app via gunicorn/waitress:

    gunicorn -w 2 -b 0.0.0.0:3000 "medivision:create_app()"

For local development:

    python app.py
"""

from __future__ import annotations

import os

from medivision import create_app

app = create_app()

if __name__ == "__main__":
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "3000"))
    debug = os.getenv("FLASK_ENV", "development") != "production"
    app.run(host=host, port=port, debug=debug, threaded=True)
