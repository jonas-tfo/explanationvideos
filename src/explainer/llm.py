"""Pluggable LLM backends.

Two backends, same interface:

    ollama:<model>  — local, free, good enough for prose and for looking at frames
    claude          — headless `claude -p`, used where the output has to actually run

`complete()` returns text. `complete_json()` parses a JSON object out of it,
tolerating the fences and preamble models like to add.
"""

from __future__ import annotations

import base64
import json
import re
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

from .config import Config


class LLMError(RuntimeError):
    pass


# --------------------------------------------------------------------------- ollama


def _ollama_chat(cfg: Config, model: str, prompt: str, system: str | None = None,
                 images: list[Path] | None = None, timeout: float = 900,
                 json_mode: bool = False) -> str:
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    msg: dict = {"role": "user", "content": prompt}
    if images:
        msg["images"] = [base64.b64encode(p.read_bytes()).decode() for p in images]
    messages.append(msg)

    payload: dict = {"model": model, "messages": messages, "stream": False}
    if json_mode:
        payload["format"] = "json"

    req = urllib.request.Request(
        f"{cfg.ollama_host}/api/chat",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read())
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise LLMError(f"ollama unreachable at {cfg.ollama_host}: {exc}") from exc
    return body.get("message", {}).get("content", "")


# --------------------------------------------------------------------------- claude


def _claude(prompt: str, system: str | None = None, timeout: float = 1800) -> str:
    """Headless Claude Code. Inherits the user's existing auth; no API key handling here."""
    cmd = ["claude", "-p", prompt]
    if system:
        cmd += ["--append-system-prompt", system]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError as exc:
        raise LLMError("`claude` CLI not found on PATH") from exc
    except subprocess.TimeoutExpired as exc:
        raise LLMError(f"claude timed out after {timeout}s") from exc
    if proc.returncode != 0:
        raise LLMError(f"claude failed ({proc.returncode}): {proc.stderr[:500]}")
    return proc.stdout


# --------------------------------------------------------------------------- api


def complete(cfg: Config, spec: str, prompt: str, system: str | None = None,
             images: list[Path] | None = None, json_mode: bool = False) -> str:
    backend, name = cfg.model_parts(spec)
    if backend == "ollama":
        return _ollama_chat(cfg, name, prompt, system=system, images=images, json_mode=json_mode)
    if backend == "claude":
        if images:
            # Claude Code reads files from disk; point it at the frames instead of inlining them.
            listing = "\n".join(f"- {p.resolve()}" for p in images)
            prompt = f"{prompt}\n\nRead these image files before answering:\n{listing}"
        return _claude(prompt, system=system)
    raise LLMError(f"unknown model backend {backend!r} in {spec!r}")


_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


def extract_json(text: str) -> dict:
    """Pull the first JSON object out of a model response."""
    for candidate in [m.group(1) for m in _FENCE.finditer(text)] + [text]:
        candidate = candidate.strip()
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start == -1 or end <= start:
            continue
        try:
            return json.loads(candidate[start:end + 1])
        except json.JSONDecodeError:
            continue
    raise LLMError(f"no JSON object in model response: {text[:400]!r}")


_PY_FENCE = re.compile(r"```(?:python)?\s*(.*?)```", re.S)


def extract_python(text: str) -> str:
    """Pull a Python source block out of a model response."""
    blocks = [m.group(1) for m in _PY_FENCE.finditer(text)]
    if blocks:
        return max(blocks, key=len).strip() + "\n"
    if "from manim import" in text or "class " in text:
        return text.strip() + "\n"
    raise LLMError(f"no Python block in model response: {text[:400]!r}")


def complete_json(cfg: Config, spec: str, prompt: str, system: str | None = None,
                  images: list[Path] | None = None) -> dict:
    backend, _ = cfg.model_parts(spec)
    raw = complete(cfg, spec, prompt, system=system, images=images, json_mode=(backend == "ollama"))
    return extract_json(raw)
