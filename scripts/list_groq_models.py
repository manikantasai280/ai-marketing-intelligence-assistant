"""List the model ids your Groq key can use right now (model names change over time).

Usage:  python scripts/list_groq_models.py
Then put one id in .env, e.g.  GROQ_MODEL=openai/gpt-oss-120b
"""
import os
import sys

import httpx
from dotenv import load_dotenv

load_dotenv()
key = os.getenv("GROQ_API_KEY")
if not key:
    sys.exit("GROQ_API_KEY is not set in .env")
response = httpx.get("https://api.groq.com/openai/v1/models", headers={"Authorization": f"Bearer {key}"}, timeout=20)
if response.status_code != 200:
    sys.exit(f"Groq returned HTTP {response.status_code}: {response.text[:200]}")
for model in sorted(m["id"] for m in response.json()["data"]):
    print(model)