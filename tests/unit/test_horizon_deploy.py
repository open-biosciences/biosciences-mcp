"""Offline tests for scripts/horizon_deploy.py: what it writes, refuses and hides."""

import argparse
import importlib.util
import io
import subprocess
import urllib.error
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

PATH = Path(__file__).resolve().parents[2] / "scripts" / "horizon_deploy.py"
SPEC = importlib.util.spec_from_file_location("horizon_deploy", PATH)
assert SPEC and SPEC.loader
deploy = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(deploy)

SHA = "a" * 40
URL = "https://example.invalid/mcp"


def deploy_args(**updates):
    return argparse.Namespace(
        **{"project": deploy.PROJECT, "org": None, "sha": SHA, "yes": False, **updates}
    )


@pytest.fixture
def gateway(monkeypatch):
    """A fake Horizon that records calls. Edit ``state`` to change what it reports."""
    state = {
        "calls": [],
        "repository": deploy.REPOSITORY,
        "targets": [{"id": "prod", "environment": "production", "servingUrl": URL}],
        "created": {"id": "new-version", "status": "building"},
    }

    def api(method, path, body=None, query=None):
        state["calls"].append((method, path, body))
        if path == "/me/organizations":
            return {"items": [{"id": "org", "slug": "example"}]}
        if path.endswith("/projects"):
            return {"items": [{"id": "project", "name": deploy.PROJECT}]}
        if path.endswith("/configuration"):
            return {"defaultSource": {"kind": "github", "repository": state["repository"]}}
        if path.endswith("/targets"):
            return {"items": state["targets"]}
        if method == "POST" and path.endswith("/versions"):
            return state["created"]
        raise AssertionError((method, path))

    monkeypatch.setattr(deploy, "api", api)
    monkeypatch.setattr(deploy, "require_on_main", lambda sha: None)
    return state


def writes(state):
    return [c for c in state["calls"] if c[0] != "GET"]


def test_dry_run_writes_nothing(gateway, capsys):
    deploy.cmd_deploy(deploy_args())
    assert writes(gateway) == []
    out = capsys.readouterr().out
    assert "Dry run" in out
    assert SHA in out
    assert URL in out


def test_deploy_sends_one_pinned_build_and_no_token(gateway, monkeypatch):
    for name in ("HORIZON_GITHUB_TOKEN", "GITHUB_TOKEN", "GH_TOKEN"):
        monkeypatch.setenv(name, "example-token")
    deploy.cmd_deploy(deploy_args(yes=True))
    ((_, _, body),) = writes(gateway)
    assert body == {
        "source": {
            "kind": "github",
            "repository": deploy.REPOSITORY,
            "revision": {"kind": "commit", "sha": SHA},
            "access": {"kind": "public"},
        },
        "deploy": {"targetIds": ["prod"]},
    }


@pytest.mark.parametrize("sha", ["main", "a" * 39, "G" * 40])
def test_deploy_needs_a_full_commit(gateway, sha):
    with pytest.raises(SystemExit, match="40-character"):
        deploy.cmd_deploy(deploy_args(sha=sha, yes=True))
    assert gateway["calls"] == []


def test_deploy_checks_the_commit_is_merged_before_calling_horizon(gateway, monkeypatch):
    def refuse(sha):
        raise SystemExit(f"{sha} is not on origin/main")

    monkeypatch.setattr(deploy, "require_on_main", refuse)
    with pytest.raises(SystemExit, match="not on origin/main"):
        deploy.cmd_deploy(deploy_args(yes=True))
    assert gateway["calls"] == []


def test_deploy_refuses_a_project_that_builds_another_repository(gateway):
    gateway["repository"] = "someone/else"
    with pytest.raises(SystemExit, match="does not build"):
        deploy.cmd_deploy(deploy_args(yes=True))
    assert writes(gateway) == []


def test_deploy_refuses_more_than_one_production_target(gateway):
    gateway["targets"] = gateway["targets"] * 2
    with pytest.raises(SystemExit, match="exactly one"):
        deploy.cmd_deploy(deploy_args(yes=True))
    assert writes(gateway) == []


def test_deploy_does_not_retry_when_no_version_id_comes_back(gateway):
    gateway["created"] = {}
    with pytest.raises(SystemExit, match="may have started"):
        deploy.cmd_deploy(deploy_args(yes=True))
    assert len(writes(gateway)) == 1


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A clone whose origin/main has one commit, plus one unmerged local commit."""

    def git(where, *args):
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        done = subprocess.run(
            ["git", *identity, *args], cwd=where, check=True, capture_output=True, text=True
        )
        return done.stdout.strip()

    origin, clone = tmp_path / "origin", tmp_path / "clone"
    origin.mkdir()
    git(origin, "init", "-q", "-b", "main")
    git(origin, "commit", "-q", "--allow-empty", "-m", "merged")
    git(tmp_path, "clone", "-q", str(origin), str(clone))
    merged = git(clone, "rev-parse", "HEAD")
    git(clone, "commit", "-q", "--allow-empty", "-m", "unmerged")
    monkeypatch.chdir(clone)
    return merged, git(clone, "rev-parse", "HEAD")


def test_a_merged_commit_can_be_deployed(repo):
    deploy.require_on_main(repo[0])


def test_an_unmerged_commit_is_refused(repo):
    with pytest.raises(SystemExit, match="not on origin/main"):
        deploy.require_on_main(repo[1])


def test_an_unknown_commit_is_refused(repo):
    with pytest.raises(SystemExit, match="not on origin/main"):
        deploy.require_on_main(SHA)


@pytest.fixture
def production(monkeypatch):
    """Records that say production runs ``version`` at ``SHA``."""
    records = {
        "version": {
            "id": "version",
            "status": "ready",
            "resolved": {"source": {"revision": {"kind": "commit", "sha": SHA}}},
        },
        "target": {"id": "prod", "environment": "production", "currentDeploymentId": "current"},
        "current": {
            "id": "current",
            "targetId": "prod",
            "versionId": "version",
            "status": "succeeded",
        },
    }

    def api(method, path, **_):
        assert method == "GET"
        if path.endswith("/versions/version"):
            return records["version"]
        if path.endswith("/targets"):
            return {"items": [records["target"]]}
        if path.endswith("/deployments/current"):
            return records["current"]
        raise AssertionError(path)

    monkeypatch.setattr(deploy, "resolve", lambda *_: ({"id": "org"}, {"id": "project"}))
    monkeypatch.setattr(deploy, "api", api)
    return records


def status(sha=SHA):
    deploy.cmd_status(
        argparse.Namespace(
            project=deploy.PROJECT, org=None, version_id="version", sha=sha, build_logs=False
        )
    )


def test_status_confirms_the_live_commit(production, capsys):
    status()
    assert "Verified production" in capsys.readouterr().out


@pytest.mark.parametrize(
    "record,field,value",
    [
        ("target", "currentDeploymentId", None),
        ("current", "versionId", "another"),
        ("current", "targetId", "preview"),
        ("current", "status", "deploying"),
        ("current", "status", "failed"),
        ("version", "status", "building"),
        ("version", "status", "failed"),
        ("version", "resolved", None),
        ("version", "resolved", {"source": {"revision": {"kind": "commit", "sha": "b" * 40}}}),
        ("version", "resolved", {"source": {"revision": {"kind": "branch", "name": "main"}}}),
    ],
)
def test_status_fails_unless_production_is_proven(production, capsys, record, field, value):
    production[record][field] = value
    with pytest.raises(SystemExit) as exit_info:
        status()
    assert exit_info.value.code not in (None, 0)
    assert "Verified production" not in capsys.readouterr().out


def test_http_errors_hide_the_response_and_are_not_retried(monkeypatch):
    monkeypatch.setenv("HORIZON_API_KEY", "example-key")
    attempts = []

    class Opener:
        def open(self, request, **_):
            attempts.append(request)
            body = io.BytesIO(b"reflected-secret")
            raise urllib.error.HTTPError(request.full_url, 400, "bad", {}, body)  # type: ignore[arg-type]

    monkeypatch.setattr(deploy.urllib.request, "build_opener", lambda *_: Opener())
    with pytest.raises(SystemExit) as exit_info:
        deploy.api("POST", "/versions", {})
    assert "HTTP 400" in str(exit_info.value)
    assert "reflected-secret" not in str(exit_info.value)
    assert len(attempts) == 1


def test_the_key_is_not_sent_to_a_redirect():
    redirect = deploy.NoRedirect().redirect_request(
        None, None, 302, "", {}, "https://other.invalid"
    )
    assert redirect is None


def test_diagnostics_are_redacted(monkeypatch):
    monkeypatch.setenv("HORIZON_API_KEY", "example-key")
    text = str(deploy.redact({"token": "abc", "log": "example-key Bearer xyz ghp_example"}))
    for secret in ("abc", "example-key", "xyz", "ghp_example"):
        assert secret not in text
