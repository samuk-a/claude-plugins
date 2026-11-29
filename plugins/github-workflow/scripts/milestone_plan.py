#!/usr/bin/env python3
"""Read-only planner for a GitHub milestone.

Lists open issues of a milestone and classifies each one as ready or blocked,
using (in order): blocking labels, GitHub native issue dependencies
("blocked by"), and textual references in the body such as "Blocked by #12" or
"Depende de #12". Never writes to GitHub.
"""

import argparse
import json
import re
import subprocess
import sys
from urllib.parse import urlparse

DEFAULT_BLOCKED_LABELS = ["blocked", "bloqueado", "bloqueada", "on hold", "on-hold",
                          "status: blocked", "needs-info", "wontfix"]

DEP_PATTERN = re.compile(
    r"(?:blocked\s+by|depends\s+on|depend(?:e|em)\s+de|bloquead[ao]\s+por|requires|requer)"
    r"\s*:?\s*((?:(?:[\w.-]+/[\w.-]+)?#\d+[\s,e&and]*)+)",
    re.IGNORECASE,
)
REF_PATTERN = re.compile(r"(?:([\w.-]+/[\w.-]+))?#(\d+)")


def run(cmd):
    p = subprocess.run(cmd, text=True, capture_output=True, encoding="utf-8")
    return p.returncode, p.stdout, p.stderr.strip()


def parse_milestone_url(url):
    u = urlparse(url)
    m = re.fullmatch(r"/([^/]+)/([^/]+)/milestone/([0-9]+)/?", u.path)
    if u.scheme != "https" or u.netloc != "github.com" or not m:
        raise ValueError("URL esperada: https://github.com/OWNER/REPO/milestone/NUMBER")
    owner, repo, number = m.groups()
    return f"{owner}/{repo}", number


def gh_json(path):
    rc, out, err = run(["gh", "api", path])
    if rc != 0:
        return None, err
    try:
        return json.loads(out), None
    except json.JSONDecodeError:
        return None, "invalid JSON"


def list_issues(repo, milestone):
    rc, out, err = run([
        "gh", "api", "--paginate",
        f"repos/{repo}/issues?milestone={milestone}&state=open&per_page=100",
        "--jq", ".[] | select(.pull_request == null) | "
                "{number, title, url: .html_url, body, labels: [.labels[].name], "
                "assignees: [.assignees[].login]}",
    ])
    if rc != 0:
        raise RuntimeError(err or "Falha ao listar issues da milestone")
    return [json.loads(line) for line in out.splitlines() if line.strip()]


_state_cache = {}


def issue_state(repo, number):
    key = (repo.lower(), int(number))
    if key not in _state_cache:
        data, err = gh_json(f"repos/{repo}/issues/{number}")
        _state_cache[key] = (data or {}).get("state", "unknown") if not err else "unknown"
    return _state_cache[key]


def native_blockers(repo, number):
    data, err = gh_json(f"repos/{repo}/issues/{number}/dependencies/blocked_by")
    if err or not isinstance(data, list):
        return None  # feature unavailable or no permission; caller falls back to text
    result = []
    for item in data:
        full = (item.get("repository_url") or "").split("/repos/")[-1] or repo
        result.append({"repo": full, "number": item.get("number"),
                       "state": item.get("state", "unknown"), "source": "native"})
    return result


def text_blockers(repo, body):
    result = []
    for match in DEP_PATTERN.finditer(body or ""):
        for ref_repo, ref_num in REF_PATTERN.findall(match.group(1)):
            result.append({"repo": ref_repo or repo, "number": int(ref_num), "source": "text"})
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("milestone_url")
    ap.add_argument("--blocked-label", action="append", default=None,
                    help="Label que marca issue bloqueada (repetível). Padrão: "
                         + ", ".join(DEFAULT_BLOCKED_LABELS))
    args = ap.parse_args()

    repo, milestone = parse_milestone_url(args.milestone_url)
    blocked_labels = {l.lower() for l in (args.blocked_label or DEFAULT_BLOCKED_LABELS)}

    meta, err = gh_json(f"repos/{repo}/milestones/{milestone}")
    if err:
        raise RuntimeError(f"Milestone inacessível: {err}")

    issues = list_issues(repo, milestone)
    milestone_numbers = {i["number"] for i in issues}
    ready, blocked = [], []

    for issue in sorted(issues, key=lambda i: i["number"]):
        reasons = []
        hit = [l for l in issue["labels"] if l.lower() in blocked_labels]
        if hit:
            reasons.append({"type": "label", "labels": hit})

        blockers = native_blockers(repo, issue["number"]) or []
        seen = {(b["repo"].lower(), b["number"]) for b in blockers}
        for b in text_blockers(repo, issue.get("body")):
            if (b["repo"].lower(), b["number"]) not in seen:
                seen.add((b["repo"].lower(), b["number"]))
                b["state"] = issue_state(b["repo"], b["number"])
                blockers.append(b)

        for b in blockers:
            if b["state"] != "closed":
                same = b["repo"].lower() == repo.lower()
                reasons.append({
                    "type": "dependency", "source": b["source"],
                    "issue": f"{b['repo']}#{b['number']}", "state": b["state"],
                    "in_milestone": same and b["number"] in milestone_numbers,
                })

        entry = {"number": issue["number"], "title": issue["title"], "url": issue["url"],
                 "labels": issue["labels"], "assignees": issue["assignees"]}
        if reasons:
            entry["blocked_reasons"] = reasons
            blocked.append(entry)
        else:
            ready.append(entry)

    print(json.dumps({
        "repository": repo,
        "milestone": {"number": int(milestone), "title": meta.get("title"),
                      "state": meta.get("state"), "due_on": meta.get("due_on")},
        "ready": ready,
        "blocked": blocked,
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (RuntimeError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
