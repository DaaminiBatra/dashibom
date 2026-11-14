---
title: Dashibom API
emoji: 🌸
colorFrom: pink
colorTo: green
sdk: docker
app_port: 7860
pinned: false
---

# Dashibom API (다시 봄)

FastAPI backend for Dashibom. See the main repository README and `docs/architecture.md`.

Run locally:

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
pytest -q
```
