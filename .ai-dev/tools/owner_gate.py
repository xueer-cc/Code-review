#!/usr/bin/env python3
"""Require every configured owner of every changed module to approve the exact PR head."""
import argparse
import fnmatch
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://api.github.com"


def api_get(url, token):
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.loads(response.read().decode("utf-8"))


def paginate(url, token):
    results = []
    page = 1
    while True:
        separator = "&" if "?" in url else "?"
        batch = api_get(f"{url}{separator}per_page=100&page={page}", token)
        if not isinstance(batch, list):
            raise ValueError(f"expected API list at {url}")
        results.extend(batch)
        if len(batch) < 100:
            return results
        page += 1


def affected_modules(files, modules):
    affected = []
    unmapped = []
    for file_name in files:
        matches = [module for module in modules if any(fnmatch.fnmatchcase(file_name, pattern) for pattern in module.get("paths", []))]
        if not matches:
            unmapped.append(file_name)
        affected.extend(matches)
    deduped = {module["name"]: module for module in affected}
    return list(deduped.values()), unmapped


def missing_approvals(modules, reviews, head_sha):
    latest = {}
    for review in sorted(reviews, key=lambda item: item.get("submitted_at") or ""):
        user = review.get("user")
        login = user.get("login") if isinstance(user, dict) else None
        if login:
            latest[login.casefold()] = review
    missing = []
    for module in modules:
        owners = module.get("owners", [])
        if not owners:
            missing.append(f"{module['name']}: no owners configured")
            continue
        for owner in owners:
            review = latest.get(owner.lstrip("@").casefold())
            if not review or review.get("state") != "APPROVED" or review.get("commit_id") != head_sha:
                missing.append(f"{module['name']}: @{owner.lstrip('@')} must approve head {head_sha}")
    return missing


def validate_modules(modules):
    if not isinstance(modules, list):
        raise ValueError("ownership config must contain a modules array")
    names = []
    for index, module in enumerate(modules):
        if not isinstance(module, dict):
            raise ValueError(f"modules[{index}] must be an object")
        name = module.get("name")
        paths = module.get("paths")
        owners = module.get("owners")
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"modules[{index}].name must be a non-empty string")
        if not isinstance(paths, list) or not paths or not all(isinstance(path, str) and path.strip() for path in paths):
            raise ValueError(f"module {name}: paths must be a non-empty string array")
        if not isinstance(owners, list) or not all(isinstance(owner, str) and owner.strip() for owner in owners):
            raise ValueError(f"module {name}: owners must be a string array")
        if len({owner.lstrip("@").casefold() for owner in owners}) != len(owners):
            raise ValueError(f"module {name}: owner names must be unique")
        names.append(name)
    if len(set(names)) != len(names):
        raise ValueError("module names must be unique")
    return modules


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, help="owner/repository")
    parser.add_argument("--pr", required=True, type=int, help="pull request number")
    parser.add_argument("--head", required=True, help="current PR head SHA")
    parser.add_argument("--ownership", default=str(Path(__file__).parents[1] / "ownership.json"))
    args = parser.parse_args(argv)
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        print("owner-gate: GITHUB_TOKEN is required", file=sys.stderr)
        return 2
    try:
        config = json.loads(Path(args.ownership).read_text(encoding="utf-8"))
        modules = validate_modules(config.get("modules"))
        repo = urllib.parse.quote(args.repo, safe="/")
        base = f"{API}/repos/{repo}/pulls/{args.pr}"
        pull_request = api_get(base, token)
        actual_head = (pull_request.get("head") or {}).get("sha")
        if actual_head != args.head:
            raise ValueError(f"PR head changed during owner check: expected {args.head}, got {actual_head}")
        changed = paginate(f"{base}/files", token)
        reviews = paginate(f"{base}/reviews", token)
        paths = [item["filename"] for item in changed]
        paths.extend(item["previous_filename"] for item in changed if item.get("previous_filename"))
        if not paths:
            raise ValueError("pull request has no changed files")
        modules, unmapped = affected_modules(paths, modules)
        if unmapped:
            raise ValueError("changed files have no module owner mapping: " + ", ".join(unmapped))
        user = pull_request.get("user")
        author = ((user.get("login") if isinstance(user, dict) else "") or "").casefold()
        eligible_modules = []
        for module in modules:
            owners = [owner for owner in module["owners"] if owner.lstrip("@").casefold() != author]
            eligible_modules.append({**module, "owners": owners})
        missing = missing_approvals(eligible_modules, reviews, args.head)
        if missing:
            print("owner-gate: BLOCKED\n- " + "\n- ".join(missing), file=sys.stderr)
            return 1
        print(f"owner-gate: all owners for {len(modules)} affected module(s) approved {args.head}")
        return 0
    except (OSError, ValueError, KeyError, urllib.error.URLError, json.JSONDecodeError) as exc:
        print(f"owner-gate: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
