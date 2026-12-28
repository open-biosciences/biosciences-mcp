#!/usr/bin/env python3
"""Inspect, deploy and verify this gateway on FastMCP Cloud (Prefect Horizon).

Adapted from the maintainer's hci-canon deploy script. See docs/deploy-runbook.md.

Usage (reads HORIZON_API_KEY or FASTMCP_API_KEY from the environment; never printed):
    python scripts/horizon_deploy.py inspect
    python scripts/horizon_deploy.py deploy --sha <40-hex>          # dry run
    python scripts/horizon_deploy.py deploy --sha <40-hex> --yes    # builds and deploys
    python scripts/horizon_deploy.py status --version-id <uuid> --sha <40-hex>
    python scripts/horizon_deploy.py logs

`deploy` accepts only commits that are on origin/main. The repository is public, so
Horizon reads it without a GitHub token, and none is ever sent.

Standard library only. Read-only except `deploy --yes`. Writes are never retried.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://horizon.prefect.io/api/v0"
PROJECT = "biosciences-mcp"
REPOSITORY = "open-biosciences/biosciences-mcp"


def api(method: str, path: str, body: dict | None = None, query: dict | None = None):
    key = os.environ.get("HORIZON_API_KEY") or os.environ.get("FASTMCP_API_KEY")
    if not key:
        sys.exit("Neither HORIZON_API_KEY nor FASTMCP_API_KEY is set.")
    url = BASE + path
    if query:
        url += "?" + urllib.parse.urlencode({k: v for k, v in query.items() if v is not None})
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", f"Bearer {key}")
    req.add_header("Accept", "application/json")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=30) as r:
            raw = r.read()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        # Error bodies may echo source access tokens; never print them.
        sys.exit(f"{method} {path} -> HTTP {e.code}; response body withheld.")
    except (urllib.error.URLError, TimeoutError, ValueError):
        sys.exit(
            f"{method} {path} failed; no automatic retry. Inspect status before repeating a write."
        )


def items(resp) -> list:
    return resp.get("items", []) if isinstance(resp, dict) else (resp or [])


def all_items(path: str, query: dict | None = None) -> list:
    result, seen = [], set()
    params = {"limit": 100, **(query or {})}
    while True:
        page = api("GET", path, query=params)
        result.extend(items(page))
        cursor = (page.get("meta") or {}).get("nextCursor") if isinstance(page, dict) else None
        if not cursor:
            return result
        if cursor in seen:
            sys.exit("Repeated pagination cursor; target resolution is incomplete.")
        seen.add(cursor)
        params["cursor"] = cursor


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Do not forward authorization headers to a redirected host.
        return None


def redact(obj):
    """Redact credential-bearing keys and recognizable tokens in diagnostic text."""
    if isinstance(obj, dict):
        return {
            k: "<redacted>"
            if re.search(r"token|secret|password|authorization|api.?key", k, re.I)
            else redact(v)
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [redact(x) for x in obj]
    if isinstance(obj, str):
        for name in ("HORIZON_API_KEY", "FASTMCP_API_KEY"):
            secret = os.environ.get(name)
            if secret:
                obj = obj.replace(secret, "<redacted>")
        obj = re.sub(r"(?i)Bearer\s+[^\s\"']+", "Bearer <redacted>", obj)
        obj = re.sub(r"(?:github_pat_|gh[pousr]_)[A-Za-z0-9_]+", "<redacted>", obj)
    return obj


def resolve(project_slug: str, org_slug: str | None):
    orgs = all_items("/me/organizations", query={"slug": org_slug} if org_slug else None)
    if not orgs:
        sys.exit("No organizations visible to this key.")
    matches = []
    for org in orgs:
        for p in all_items(f"/organizations/{org['id']}/projects"):
            if project_slug in (p.get("slug"), p.get("name")):
                matches.append((org, p))
    if len(matches) == 1:
        return matches[0]
    if matches:
        sys.exit("Project name matches multiple organizations; select one with --org.")
    sys.exit(f"Project {project_slug!r} not found in: {[o.get('slug') for o in orgs]} (try --org).")


def prod_target(org_id: str, proj_id: str) -> dict:
    targets = all_items(f"/organizations/{org_id}/projects/{proj_id}/targets")
    prod = [t for t in targets if t.get("environment") == "production"]
    if len(prod) != 1:
        sys.exit(
            "Expected exactly one production target, found: "
            + json.dumps(
                [
                    {k: t.get(k) for k in ("id", "slug", "environment", "servingUrl")}
                    for t in targets
                ]
            )
        )
    return prod[0]


def rev_of(version: dict):
    for side in ("resolved", "requested"):
        src = (version.get(side) or {}).get("source") or {}
        if src.get("revision"):
            return side, src["revision"]
    return None, None


def cmd_inspect(a):
    org, proj = resolve(a.project, a.org)
    base = f"/organizations/{org['id']}/projects/{proj['id']}"
    print(f"org     {org.get('slug')}  {org['id']}")
    print(f"project {proj.get('slug')}  {proj['id']}")
    cfg = api("GET", base + "/configuration")
    print("defaultSource:", json.dumps(redact(cfg.get("defaultSource"))))
    print("defaultBuild: ", json.dumps(redact(cfg.get("defaultBuild"))))
    t = prod_target(org["id"], proj["id"])
    print(f"prod target  {t['id']}  {t.get('servingUrl')}  current={t.get('currentDeploymentId')}")
    tracking = api("GET", base + f"/targets/{t['id']}/tracking") or {}
    policy = cfg.get("pullRequestTargetPolicy") or {}
    on = bool(tracking.get("enabled") and tracking.get("deployOnSuccess"))
    print(
        f"auto-deploy on merge: {'ON' if on else 'off'}  {json.dumps(redact(tracking.get('selector')))}"
    )
    print(f"preview build per PR: {'ON' if policy.get('createAutomatically') else 'off'}")
    print("(as configured; neither runs while the Prefect GitHub app is suspended)")
    print("\nlast versions:")
    for v in items(api("GET", base + "/versions", query={"limit": a.limit})):
        side, rev = rev_of(v)
        print(
            f"  {v['id']}  {v.get('status'):<12} {v.get('createdAt', '')}  {side}:{json.dumps(rev)}"
        )
    print("\nlast prod deployments:")
    for d in items(
        api("GET", base + "/deployments", query={"limit": a.limit, "targetId": t["id"]})
    ):
        cur = " <- current" if d["id"] == t.get("currentDeploymentId") else ""
        print(
            f"  {d['id']}  {d.get('status'):<12} version={d.get('versionId')}  "
            f"{d.get('createdAt', '')}  error={redact(d.get('error'))!r}{cur}"
        )


def require_on_main(sha: str) -> None:
    """Exit unless ``sha`` is on origin/main, so unreviewed code cannot reach production."""
    fetch = subprocess.run(["git", "fetch", "-q", "origin", "main"], capture_output=True)
    if fetch.returncode != 0:
        sys.exit("Could not fetch origin/main, so the commit cannot be checked.")
    check = subprocess.run(
        ["git", "merge-base", "--is-ancestor", sha, "origin/main"], capture_output=True
    )
    if check.returncode != 0:
        sys.exit(f"{sha} is not on origin/main. Merge it first.")


def cmd_deploy(a):
    if not re.fullmatch(r"[0-9a-f]{40}", a.sha):
        sys.exit("--sha must be a full 40-character lowercase commit SHA.")
    require_on_main(a.sha)
    org, proj = resolve(a.project, a.org)
    base = f"/organizations/{org['id']}/projects/{proj['id']}"
    configured = (api("GET", base + "/configuration") or {}).get("defaultSource") or {}
    if configured.get("repository") != REPOSITORY:
        sys.exit(f"Project {a.project!r} does not build {REPOSITORY}; refusing to deploy.")
    source = {
        "kind": "github",
        "repository": REPOSITORY,
        "revision": {"kind": "commit", "sha": a.sha},
        "access": {"kind": "public"},
    }
    t = prod_target(org["id"], proj["id"])
    body = {"source": source, "deploy": {"targetIds": [t["id"]]}}
    print(f"POST {base}/versions")
    print(json.dumps(body, indent=2))
    print(f"-> builds {REPOSITORY}@{a.sha[:12]} and, on success, deploys to {t.get('servingUrl')}")
    if not a.yes:
        print("\nDry run. Re-run with --yes to start the build.")
        return
    v = api("POST", base + "/versions", body)
    if not isinstance(v, dict) or not v.get("id"):
        sys.exit(
            "No version ID came back. The build may have started: run inspect before retrying."
        )
    print(f"\nversion {v['id']}  status={v.get('status')}")
    print(f"next: python {sys.argv[0]} status --version-id {v['id']} --sha {a.sha}")


def cmd_status(a):
    if not re.fullmatch(r"[0-9a-f]{40}", a.sha):
        sys.exit("--sha must be the full 40-character lowercase submitted commit SHA.")
    org, proj = resolve(a.project, a.org)
    base = f"/organizations/{org['id']}/projects/{proj['id']}"
    v = api("GET", base + f"/versions/{a.version_id}")
    if not isinstance(v, dict) or v.get("id") != a.version_id:
        sys.exit("Version read-back does not match the requested version ID.")
    side, rev = rev_of(v)
    print(f"version {v['id']}  status={v.get('status')}  {side}:{json.dumps(rev)}")
    if a.build_logs:
        for line in items(
            api("GET", base + f"/versions/{a.version_id}/logs", query={"limit": 200})
        ):
            print(line.get("timestamp", ""), redact(line.get("message", "")))
    if v.get("status") != "ready":
        sys.exit(
            "Version is not ready; production is not verified. Inspect status before any write retry."
        )
    t = prod_target(org["id"], proj["id"])
    current_id = t.get("currentDeploymentId")
    if not current_id:
        sys.exit("Production target has no current deployment; production is not verified.")
    d = api("GET", base + f"/deployments/{current_id}")
    if not isinstance(d, dict) or d.get("id") != current_id:
        sys.exit("Deployment read-back does not match the production target's currentDeploymentId.")
    print(f"production target {t['id']}  current={current_id}  status={d.get('status')}")
    if d.get("targetId") != t["id"] or d.get("versionId") != a.version_id:
        sys.exit(
            "Current production deployment does not belong to the expected target and version."
        )
    if d.get("status") != "succeeded":
        sys.exit("Current production deployment has not succeeded; production is not verified.")
    resolved = ((v.get("resolved") or {}).get("source") or {}).get("revision")
    if (
        not isinstance(resolved, dict)
        or resolved.get("kind") != "commit"
        or resolved.get("sha") != a.sha
    ):
        sys.exit(
            "Resolved version commit does not match the submitted --sha; production is not verified."
        )
    print(
        f"Verified production: target={t['id']} deployment={current_id} version={a.version_id} sha={a.sha}"
    )


def cmd_logs(a):
    org, proj = resolve(a.project, a.org)
    base = f"/organizations/{org['id']}/projects/{proj['id']}"
    dep = a.deployment_id or prod_target(org["id"], proj["id"]).get("currentDeploymentId")
    print(f"runtime logs for deployment {dep}")
    for line in items(api("GET", base + f"/deployments/{dep}/logs", query={"limit": a.limit})):
        print(line.get("timestamp", ""), redact(line.get("message", "")))


def main():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--project", default=PROJECT, help=f"Horizon project (default: {PROJECT})")
    p.add_argument("--org", help="organization slug, if the key sees more than one")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("inspect", help="show auto-deploy settings, versions and deployments")
    s.add_argument("--limit", type=int, default=5)
    s.set_defaults(f=cmd_inspect)
    s = sub.add_parser("deploy", help="build a commit and deploy it; a dry run without --yes")
    s.add_argument("--sha", required=True)
    s.add_argument("--yes", action="store_true")
    s.set_defaults(f=cmd_deploy)
    s = sub.add_parser("status", help="exit 0 only if production runs this version and commit")
    s.add_argument("--version-id", required=True)
    s.add_argument("--sha", required=True)
    s.add_argument("--build-logs", action="store_true")
    s.set_defaults(f=cmd_status)
    s = sub.add_parser("logs", help="show runtime logs, for current production by default")
    s.add_argument("--deployment-id")
    s.add_argument("--limit", type=int, default=200)
    s.set_defaults(f=cmd_logs)
    a = p.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
