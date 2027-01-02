#!/usr/bin/env python3
"""Sanitize n8n workflow exports before they go into the public repo.

What it does:
  * removes private fields: pinData (real executions), staticData, instance/version/share metadata,
    credential IDs (keeps credential names), node and webhook IDs, error/caller workflow IDs;
  * replaces the user/chat ID restriction of Telegram Trigger nodes with a placeholder. After importing
    the workflow into n8n, put the real ID back (until then the trigger accepts nobody);
  * scans every remaining value for secret-looking or private data (tokens, keys, passwords,
    e-mails, IPs, Telegram-like IDs) and fails if anything is found. Found values are never printed.

Usage:
  sanitize_n8n_workflow.py RAW.json -o n8n/workflows/NAME.json   # write a sanitized copy
  sanitize_n8n_workflow.py --in-place n8n/workflows/*.json        # sanitize files in place
  sanitize_n8n_workflow.py --check n8n/workflows/*.json           # CI / pre-commit: change nothing

Exit codes: 0 clean, 1 findings or not sanitized, 2 usage/input error.
Standard library only.
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from pathlib import Path
from typing import Any, Iterator

TOP_LEVEL_DROP = {
    "pinData",
    "staticData",
    "meta",
    "id",
    "versionId",
    "activeVersionId",
    "shared",
    "triggerCount",
    "homeProject",
    "sharedWithProjects",
}
NODE_DROP = {"id", "webhookId"}  # n8n assigns new ones on import
SETTINGS_DROP = {"errorWorkflow", "callerIds"}  # IDs of other workflows on the same instance

TELEGRAM_TRIGGER_TYPE = "n8n-nodes-base.telegramTrigger"
# Telegram Trigger "Restrict to ..." options -> placeholder. Replaced rather than removed: without the
# option an imported workflow would answer everyone.
TELEGRAM_RESTRICTIONS = {
    "userIds": "REPLACE_WITH_TELEGRAM_USER_ID",
    "chatIds": "REPLACE_WITH_TELEGRAM_CHAT_ID",
}

# (name, regex). Order matters only for readability of the report.
SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("telegram bot token", re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b")),
    ("anthropic api key", re.compile(r"sk-ant-[A-Za-z0-9_-]{10,}")),
    ("openai-style api key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,}")),
    ("bearer token", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{20,}")),
    ("password assignment", re.compile(r"(?i)\b(?:password|pwd)\s*[=:]\s*(?!\{\{)[^\s;'\"{,]{4,}")),
    ("azure sql host", re.compile(r"(?i)\b(?!<)[a-z0-9-]+\.database\.windows\.net\b")),
    ("e-mail address", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("ipv4 address", re.compile(r"\b(?!(?:0|127)\.0\.0\.[01]\b)(?:\d{1,3}\.){3}\d{1,3}\b")),
    ("long numeric id (chat/user id?)", re.compile(r"(?<![\w.:-])-?\d{7,}(?![\w.:-])")),
]
# Keys whose (small) numeric values are layout, not data.
NUMERIC_OK_KEYS = {"position", "typeVersion", "width", "height", "x", "y"}


class InputError(Exception):
    pass


def sanitize(workflow: Any) -> Any:
    if not isinstance(workflow, dict):
        raise InputError("top-level JSON is not an object (expected one n8n workflow)")
    wf = copy.deepcopy(workflow)
    for key in TOP_LEVEL_DROP:
        wf.pop(key, None)
    settings = wf.get("settings")
    if isinstance(settings, dict):
        for key in SETTINGS_DROP:
            settings.pop(key, None)
    for node in wf.get("nodes", []) or []:
        if not isinstance(node, dict):
            continue
        for key in NODE_DROP:
            node.pop(key, None)
        creds = node.get("credentials")
        if isinstance(creds, dict):
            for cred in creds.values():
                if isinstance(cred, dict):
                    cred.pop("id", None)
        if node.get("type") == TELEGRAM_TRIGGER_TYPE:
            _mask_telegram_restrictions(node)
    return wf


def _mask_telegram_restrictions(node: dict[str, Any]) -> None:
    parameters = node.get("parameters")
    options = parameters.get("additionalFields") if isinstance(parameters, dict) else None
    if not isinstance(options, dict):
        return
    for key, placeholder in TELEGRAM_RESTRICTIONS.items():
        if options.get(key):  # an empty restriction stays empty: there is nothing to hide
            options[key] = placeholder


def _walk(value: Any, path: str = "$") -> Iterator[tuple[str, str | None, Any]]:
    """Yield (json_path, parent_key, leaf_value) for every scalar."""
    if isinstance(value, dict):
        for k, v in value.items():
            yield from _walk(k, f"{path}.<key>")  # keys can hold data too
            yield from _walk(v, f"{path}.{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from _walk(v, f"{path}[{i}]")
    else:
        yield path, path.rsplit(".", 1)[-1].split("[", 1)[0], value


def find_secrets(workflow: Any) -> list[tuple[str, str]]:
    findings: list[tuple[str, str]] = []
    for path, key, leaf in _walk(workflow):
        if isinstance(leaf, bool) or leaf is None:
            continue
        if isinstance(leaf, (int, float)):
            if key in NUMERIC_OK_KEYS or ".position[" in path:
                continue
            if abs(leaf) >= 1_000_000:
                findings.append((path, "long numeric id (chat/user id?)"))
            continue
        text = str(leaf)
        for name, pattern in SECRET_PATTERNS:
            if pattern.search(text):
                findings.append((path, name))
    return findings


def load(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise InputError(f"{path}: cannot read JSON ({exc.__class__.__name__})") from exc


def dump(workflow: Any) -> str:
    return json.dumps(workflow, ensure_ascii=False, indent=2) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", nargs="+", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="report only, change nothing")
    mode.add_argument("--in-place", action="store_true", help="overwrite the input files")
    mode.add_argument("-o", "--output", type=Path, help="write the sanitized copy here (one input file)")
    args = parser.parse_args(argv)

    if args.output and len(args.files) != 1:
        parser.error("-o/--output takes exactly one input file")
    if not (args.check or args.in_place or args.output):
        parser.error("choose one of --check, --in-place, -o OUTPUT")

    failed = False
    for path in args.files:
        try:
            original = load(path)
            clean = sanitize(original)
        except InputError as exc:
            print(f"ERROR {exc}", file=sys.stderr)
            return 2

        findings = find_secrets(clean)
        for json_path, kind in findings:
            print(f"FOUND {path}: {kind} at {json_path} (value hidden)", file=sys.stderr)
        if findings:
            failed = True

        if args.check:
            if clean != original:
                print(f"NOT SANITIZED {path}: run with --in-place", file=sys.stderr)
                failed = True
            continue

        if findings:
            print(f"NOT WRITTEN {path}: remove the values above (use n8n credentials / $env) and retry",
                  file=sys.stderr)
            continue
        target = path if args.in_place else args.output
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(dump(clean), encoding="utf-8")
        print(f"OK {path} -> {target}")

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
