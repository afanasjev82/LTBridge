"""Checks of the GitHub workflow files: pinned actions, rights, triggers."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"
NAMES = ("checks.yml", "ci.yml", "release.yml")
LOCAL_CHECKS = "./.github/workflows/checks.yml"
PINNED = re.compile(r"^[\w.-]+/[\w.-]+@[0-9a-f]{40}$")


def _text(name: str) -> str:
    return (WORKFLOWS / name).read_text(encoding="utf-8")


def _load(name: str) -> dict[str, Any]:
    data = yaml.safe_load(_text(name))
    assert isinstance(data, dict)
    return data


def _triggers(doc: dict[str, Any]) -> dict[str, Any]:
    # PyYAML reads the key "on" as the boolean True.
    value = doc[True] if True in doc else doc["on"]
    assert isinstance(value, dict)
    return value


def _steps(doc: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    out: list[tuple[str, dict[str, Any]]] = []
    for job_name, job in doc.get("jobs", {}).items():
        for step in job.get("steps", []):
            out.append((job_name, step))
    return out


def _uses(doc: dict[str, Any]) -> list[str]:
    found = [s["uses"] for _, s in _steps(doc) if "uses" in s]
    found += [j["uses"] for j in doc.get("jobs", {}).values() if "uses" in j]
    return found


@pytest.mark.parametrize("name", NAMES)
def test_each_action_is_pinned_by_commit(name: str) -> None:
    doc = _load(name)
    lines = _text(name).splitlines()
    uses = _uses(doc)
    for value in uses:
        if value == LOCAL_CHECKS:
            continue
        assert PINNED.match(value), value
        line = next(ln for ln in lines if value in ln)
        assert re.search(r"# v\d+\.\d+\.\d+$", line), line


@pytest.mark.parametrize("name", NAMES)
def test_no_expression_in_a_shell_line(name: str) -> None:
    for _, step in _steps(_load(name)):
        assert "${{" not in step.get("run", ""), step


def test_only_publish_can_write() -> None:
    for name in NAMES:
        doc = _load(name)
        assert doc["permissions"] == {"contents": "read"}, name
        for job_name, job in doc.get("jobs", {}).items():
            if (name, job_name) == ("release.yml", "publish"):
                assert job["permissions"] == {"contents": "write"}
                assert job["environment"] == "release"
                needs = job["needs"]
                assert (needs if isinstance(needs, list) else [needs]) == ["checks"]
            else:
                assert "permissions" not in job, (name, job_name)
                assert "environment" not in job, (name, job_name)


def test_publish_runs_no_page_tools_and_no_tests() -> None:
    publish = _load("release.yml")["jobs"]["publish"]
    runs = " ".join(s.get("run", "") for s in publish["steps"])
    for word in ("npm", "uv ", "pytest", "docker"):
        assert word not in runs, word


def test_no_cache_no_secrets_no_kept_credentials() -> None:
    for name in NAMES:
        text = _text(name)
        for word in ("actions/cache", "secrets.", "pull_request_target"):
            assert word not in text, (name, word)
        for _, step in _steps(_load(name)):
            uses = step.get("uses", "")
            with_ = step.get("with", {})
            if uses.startswith("actions/checkout@"):
                assert with_.get("persist-credentials") is False, (name, step)
            if uses.startswith("astral-sh/setup-uv@"):
                assert with_.get("enable-cache") is False, (name, step)
            if uses.startswith("actions/setup-node@"):
                assert with_.get("package-manager-cache") is False, (name, step)


def test_triggers() -> None:
    release = _triggers(_load("release.yml"))
    assert set(release) == {"push"}
    assert release["push"] == {"tags": ["v*", "rehearsal-v*"]}
    ci = _triggers(_load("ci.yml"))
    assert set(ci) == {"push", "pull_request"}
    assert ci["push"] == {"branches": ["**"]}
    assert _triggers(_load("checks.yml")) == {"workflow_call": None}


def test_node_is_the_version_of_the_container() -> None:
    dockerfile = (ROOT / "frontend" / "web" / "release.Dockerfile").read_text(encoding="utf-8")
    match = re.search(r"^FROM node:(\d+\.\d+\.\d+)[-@]", dockerfile, re.MULTILINE)
    assert match, "no node FROM line"
    versions = [
        s["with"]["node-version"]
        for _, s in _steps(_load("checks.yml"))
        if str(s.get("uses", "")).startswith("actions/setup-node@")
    ]
    assert versions
    assert all(v == match.group(1) for v in versions), (versions, match.group(1))


def test_checks_has_the_three_jobs() -> None:
    assert set(_load("checks.yml")["jobs"]) == {"verify", "build", "page-browser"}


def test_page_browser_runs_the_browser_tests_with_the_pinned_actions() -> None:
    doc = _load("checks.yml")
    job = doc["jobs"]["page-browser"]
    runs = " ".join(s.get("run", "") for s in job["steps"])
    assert "pnpm e2e" in runs
    assert "pnpm exec playwright install --with-deps chromium" in runs
    assert "e2e:real" not in runs
    for step in job["steps"]:
        if "uses" in step:
            assert PINNED.match(step["uses"]), step
    verify_uses = {s["uses"] for s in doc["jobs"]["verify"]["steps"] if "uses" in s}
    for step in job["steps"]:
        if str(step.get("uses", "")).startswith(("actions/checkout@", "actions/setup-node@")):
            assert step["uses"] in verify_uses


def test_build_release_script_and_package_manager() -> None:
    import json

    package = json.loads((ROOT / "frontend" / "web" / "package.json").read_text(encoding="utf-8"))
    assert package["scripts"]["build:release"] == "python ../../scripts/build_page.py"
    assert "e2e:real" in package["scripts"]
    assert re.match(r"^pnpm@\d+\.\d+\.\d+(\+sha512\.[0-9a-f]+)?$", package["packageManager"])
