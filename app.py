# -*- coding: utf-8 -*-
"""Canon Alex — storefront + admin entry point.

Run locally:
    .venv/bin/python app.py
Then open http://127.0.0.1:5000
"""
from __future__ import annotations

import os

from canon import create_app

app = create_app()

if __name__ == "__main__":
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "5000"))
    app.run(host=host, port=port, debug=False, threaded=True)
