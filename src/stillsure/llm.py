"""Optional reader that asks a language model to answer from the retrieved notes.

Works with any OpenAI compatible chat endpoint. A small open model in Ollama or the llama.cpp server works fine.
Nothing here runs unless you pass `--reader openai`. Set STILLSURE_API_KEY if the endpoint needs a key.
Answers are cached on disk by prompt, so a second run of the same tape makes no new calls.
"""

from __future__ import annotations

import hashlib
import json
import os
import urllib.request
from pathlib import Path

SYSTEM = (
    "You are a helpful assistant with a memory of past chats with the user. "
    "Answer the question in one short sentence using the notes. "
    "If the notes do not help, say you do not know."
)


def build_prompt(question: str, notes: list[str]) -> str:
    lines = [f"Note {i + 1}. {t}" for i, t in enumerate(notes)] or ["No notes."]
    return "Notes from earlier chats\n" + "\n".join(lines) + f"\n\nQuestion. {question}"


class OpenAIReader:
    def __init__(self, model: str, base_url: str, cache_dir: str | None = None, timeout: float = 120.0):
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.name = f"openai:{model}"
        self.timeout = timeout
        self.cache = Path(cache_dir or os.environ.get("STILLSURE_CACHE", ".stillsure-cache"))
        self.calls = 0

    def _post(self, payload: dict) -> dict:
        req = urllib.request.Request(
            self.base_url + "/chat/completions",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json",
                     "Authorization": "Bearer " + os.environ.get("STILLSURE_API_KEY", "none")},
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            return json.loads(resp.read())

    def answer(self, question: str, hits) -> str:
        prompt = build_prompt(question, [n.text for n, _ in hits])
        payload = {
            "model": self.model,
            "temperature": 0,
            "seed": 0,
            "max_tokens": 80,
            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}],
        }
        key = hashlib.sha1(json.dumps(payload, sort_keys=True).encode()).hexdigest()
        path = self.cache / f"{key}.json"
        if path.exists():
            return json.loads(path.read_text())["answer"]
        data = self._post(payload)
        self.calls += 1
        text = data["choices"][0]["message"]["content"].strip()
        self.cache.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"answer": text}))
        return text
