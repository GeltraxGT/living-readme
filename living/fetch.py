"""Fetch real GitHub activity for the Living README panel.

Real data only (contract): network/HTTP/GraphQL errors raise
:class:`FetchError`; nothing is ever fabricated or defaulted on failure.

Sources, all bounded:

- GraphQL ``contributionsCollection`` for the last 7 days:
  ``totalCommitContributions`` -> ``commits_7d`` and the contribution
  calendar day-sum -> ``contributions_7d`` (the query also reads
  ``totalPullRequestContributions`` / ``totalIssueContributions``; those
  are exposed by :func:`parse_contributions` but are not part of the
  activity schema, so they are not echoed into the returned dict).
  Note the GraphQL API requires authentication in practice, so a token
  (argument or ``GITHUB_TOKEN`` env) is effectively required; without one
  GitHub returns 401 and this module raises rather than guessing.
- Search API: merged PRs in the last 7 days -> ``merged_prs_7d`` and
  currently open PRs -> ``open_prs`` (both ``author:<username>``).
- Failing CI: the user's public repos, most recently pushed first,
  bounded to 15; a repo counts when its latest workflow run has
  ``conclusion == "failure"`` -> ``failing_ci_repos``.
- ``hour_ist`` / ``minute_ist`` / ``month`` / ``day_of_month`` / ``year``
  from the current Asia/Kolkata time (the day and year feed the festival
  lookup in ``living.state``; hour + minute feed the clock).
- Language mix (GraphQL ``repositories`` with ``languages`` edges,
  paginated, bounded to 3 pages / 300 repos): total bytes per language
  across the user's public repos -> ``language_mix`` (name, GitHub
  colour, bytes, share of all language bytes, sorted by bytes desc)
  plus ``public_repos`` (public repos counted) and ``total_repos``
  (the account's owned-repo total, private included). This is the
  data the koi school is drawn from — never a hardcoded mix: the
  numbers move as the account's code does, and a re-fetch that
  disagrees with an older snapshot is expected, not a bug.

The HTTP layer is a small injectable ``transport`` callable so parsing is
testable offline::

    transport(method, url, headers, body) -> dict   # parsed JSON

``body`` is a JSON-serialisable dict for POST, ``None`` for GET.  The
default transport uses only the standard library (urllib).
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

API_BASE = "https://api.github.com"
GRAPHQL_URL = f"{API_BASE}/graphql"
# Contract bound: most recently pushed public repos checked for failing CI.
MAX_CI_REPOS = 15
WINDOW_DAYS = 7
# Language-mix bound: at most 3 GraphQL pages of 100 repos (300 repos).
MAX_LANGUAGE_PAGES = 3
_LANGUAGE_PAGE_SIZE = 100
_IST = ZoneInfo("Asia/Kolkata")

_CONTRIBUTIONS_QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            contributionCount
          }
        }
      }
    }
  }
}
""".strip()


_LANGUAGES_QUERY = """
query($login: String!, $after: String) {
  user(login: $login) {
    repositories(first: 100, after: $after, ownerAffiliations: OWNER,
                 orderBy: {field: PUSHED_AT, direction: DESC}) {
      totalCount
      pageInfo { hasNextPage endCursor }
      nodes {
        isPrivate
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name color } }
        }
      }
    }
  }
}
""".strip()


def parse_language_mix(payload: dict) -> dict:
    """Parse one page of a repositories+languages GraphQL response.

    Returns ``{"languages": {name: {"bytes": n, "color": "#..."}},
    "total_repos": int, "public_repos": int, "has_next_page": bool,
    "end_cursor": str|None}`` for that page only — callers aggregate
    pages. Raises FetchError on GraphQL errors or a missing user /
    repositories block instead of inventing an empty mix.
    """
    if not isinstance(payload, dict):
        raise FetchError("GraphQL response is not a JSON object")
    errors = payload.get("errors")
    if errors:
        messages = "; ".join(
            str(e.get("message", e)) if isinstance(e, dict) else str(e)
            for e in errors
        )
        raise FetchError(f"GraphQL error: {messages}")
    try:
        repos = payload["data"]["user"]["repositories"]
    except (KeyError, TypeError):
        raise FetchError("GraphQL response missing repositories") from None
    if not isinstance(repos, dict):
        raise FetchError("GraphQL repositories is not an object")
    page_info = repos.get("pageInfo") or {}
    languages: dict[str, dict] = {}
    public_repos = 0
    for node in repos.get("nodes") or []:
        if not isinstance(node, dict) or node.get("isPrivate"):
            continue
        public_repos += 1
        for edge in ((node.get("languages") or {}).get("edges") or []):
            if not isinstance(edge, dict):
                continue
            lang = edge.get("node") or {}
            name = lang.get("name")
            size = edge.get("size")
            if not isinstance(name, str) or not name:
                continue
            if isinstance(size, bool) or not isinstance(size, (int, float)):
                continue
            entry = languages.setdefault(
                name, {"bytes": 0, "color": lang.get("color")}
            )
            entry["bytes"] += int(size)
            if not entry["color"] and isinstance(lang.get("color"), str):
                entry["color"] = lang["color"]
    return {
        "languages": languages,
        "total_repos": int(repos.get("totalCount") or 0),
        "public_repos": public_repos,
        "has_next_page": bool(page_info.get("hasNextPage")),
        "end_cursor": page_info.get("endCursor"),
    }


def fetch_language_mix(username, token=None, transport=None) -> dict:
    """Fetch the live language mix for ``username`` (all owned repos).

    Returns ``{"languages": [{"language", "color", "bytes", "share"}],
    "total_bytes": int, "public_repos": int, "total_repos": int}`` with
    languages sorted by bytes descending and shares summing to 1. A
    language with no colour from GitHub gets ``None`` (the renderer
    falls back to a neutral). Raises FetchError on any failure; an
    account with no language bytes at all returns an empty list,
    which is real (an empty account), not an error.
    """
    if not username or not isinstance(username, str):
        raise FetchError("username must be a non-empty string")
    if token is None:
        token = os.environ.get("GITHUB_TOKEN") or None
    if transport is None:
        transport = _default_transport
    headers = _headers(token)
    aggregate: dict[str, dict] = {}
    total_repos = 0
    public_repos = 0
    after = None
    for _ in range(MAX_LANGUAGE_PAGES):
        payload = transport(
            "POST",
            GRAPHQL_URL,
            headers,
            {
                "query": _LANGUAGES_QUERY,
                "variables": {"login": username, "after": after},
            },
        )
        page = parse_language_mix(payload)
        total_repos = page["total_repos"]
        public_repos += page["public_repos"]
        for name, entry in page["languages"].items():
            merged = aggregate.setdefault(name, {"bytes": 0, "color": None})
            merged["bytes"] += entry["bytes"]
            if not merged["color"]:
                merged["color"] = entry["color"]
        if not page["has_next_page"]:
            break
        after = page["end_cursor"]
    total_bytes = sum(entry["bytes"] for entry in aggregate.values())
    languages = [
        {
            "language": name,
            "color": entry["color"],
            "bytes": entry["bytes"],
            "share": (entry["bytes"] / total_bytes) if total_bytes else 0.0,
        }
        for name, entry in sorted(
            aggregate.items(), key=lambda item: -item[1]["bytes"]
        )
    ]
    return {
        "languages": languages,
        "total_bytes": total_bytes,
        "public_repos": public_repos,
        "total_repos": total_repos,
    }


class FetchError(RuntimeError):
    """Raised on any network, HTTP, or malformed-response failure."""


# --------------------------------------------------------------------------
# Pure parsing helpers (offline-testable)
# --------------------------------------------------------------------------

def parse_contributions(payload: dict) -> dict:
    """Parse a GraphQL contributionsCollection response.

    Returns commits/contributions plus the PR/issue contribution counts
    the contract query reads.  Raises FetchError on GraphQL errors or a
    missing user/collection instead of inventing zeros.
    """
    if not isinstance(payload, dict):
        raise FetchError("GraphQL response is not a JSON object")
    errors = payload.get("errors")
    if errors:
        messages = "; ".join(
            str(e.get("message", e)) if isinstance(e, dict) else str(e)
            for e in errors
        )
        raise FetchError(f"GraphQL error: {messages}")
    try:
        collection = payload["data"]["user"]["contributionsCollection"]
    except (KeyError, TypeError):
        raise FetchError("GraphQL response missing contributionsCollection") from None
    if not isinstance(collection, dict):
        raise FetchError("GraphQL contributionsCollection is not an object")

    calendar = collection.get("contributionCalendar") or {}
    calendar_sum = 0
    for week in calendar.get("weeks") or []:
        for day in (week or {}).get("contributionDays") or []:
            calendar_sum += int((day or {}).get("contributionCount") or 0)

    return {
        "commits_7d": int(collection.get("totalCommitContributions") or 0),
        "contributions_7d": calendar_sum,
        "pull_request_contributions_7d": int(
            collection.get("totalPullRequestContributions") or 0
        ),
        "issue_contributions_7d": int(
            collection.get("totalIssueContributions") or 0
        ),
    }


def parse_search_count(payload: dict) -> int:
    """Parse ``total_count`` from a Search API response."""
    if not isinstance(payload, dict) or "total_count" not in payload:
        raise FetchError("Search response missing total_count")
    return int(payload["total_count"])


def latest_run_failed(payload: dict) -> bool:
    """True iff the newest workflow run in an Actions runs payload failed.

    A repo with no runs, or a latest run still in progress / cancelled /
    successful, does not count as failing.
    """
    if not isinstance(payload, dict):
        raise FetchError("Actions runs response is not a JSON object")
    runs = payload.get("workflow_runs")
    if not runs:
        return False
    return (runs[0] or {}).get("conclusion") == "failure"


def public_repo_names(payload) -> list[str]:
    """Full names of public repos from a list-repos payload, bounded to 15."""
    if not isinstance(payload, list):
        raise FetchError("Repos response is not a JSON array")
    names = []
    for repo in payload:
        if not isinstance(repo, dict) or repo.get("private"):
            continue
        full_name = repo.get("full_name")
        if full_name:
            names.append(str(full_name))
        if len(names) >= MAX_CI_REPOS:
            break
    return names


# --------------------------------------------------------------------------
# Transport
# --------------------------------------------------------------------------

def _default_transport(method: str, url: str, headers: dict, body) -> dict:
    data = None
    req_headers = dict(headers)
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        req_headers["Content-Type"] = "application/json"
    request = urllib.request.Request(
        url, data=data, headers=req_headers, method=method
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        # Status only: never echo headers (they may carry the token).
        raise FetchError(f"GitHub API {method} {url} -> HTTP {exc.code}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise FetchError(f"GitHub API {method} {url} failed: {exc}") from None
    try:
        return json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise FetchError(f"GitHub API {method} {url} returned non-JSON") from None


def _headers(token) -> dict:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "living-readme",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _search_url(query: str) -> str:
    params = urllib.parse.urlencode({"q": query, "per_page": 1})
    return f"{API_BASE}/search/issues?{params}"


# --------------------------------------------------------------------------
# Main entry point
# --------------------------------------------------------------------------

def fetch_activity(username, token=None, transport=None, now=None) -> dict:
    """Fetch the activity dict for ``username`` from the real GitHub API.

    ``token`` falls back to the ``GITHUB_TOKEN`` environment variable.
    ``transport`` and ``now`` are injectable for offline tests; production
    callers pass neither.  Raises FetchError on any failure.
    """
    if not username or not isinstance(username, str):
        raise FetchError("username must be a non-empty string")
    if token is None:
        token = os.environ.get("GITHUB_TOKEN") or None
    if transport is None:
        transport = _default_transport
    if now is None:
        now = datetime.now(timezone.utc)
    elif now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    now_utc = now.astimezone(timezone.utc)
    since = now_utc - timedelta(days=WINDOW_DAYS)
    headers = _headers(token)
    quoted_user = urllib.parse.quote(username, safe="")

    # 1. Contributions (GraphQL, last 7 days).
    graphql_payload = transport(
        "POST",
        GRAPHQL_URL,
        headers,
        {
            "query": _CONTRIBUTIONS_QUERY,
            "variables": {
                "login": username,
                "from": since.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "to": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
            },
        },
    )
    contributions = parse_contributions(graphql_payload)

    # 2. Merged + open PRs (Search API).
    merged_query = (
        f"is:pr is:merged author:{username} "
        f"merged:>={since.strftime('%Y-%m-%d')}"
    )
    merged_prs = parse_search_count(
        transport("GET", _search_url(merged_query), headers, None)
    )
    open_query = f"is:pr is:open author:{username}"
    open_prs = parse_search_count(
        transport("GET", _search_url(open_query), headers, None)
    )

    # 3. Failing CI on the most recently pushed public repos (bounded 15).
    repos_url = (
        f"{API_BASE}/users/{quoted_user}/repos"
        f"?type=owner&sort=pushed&direction=desc&per_page={MAX_CI_REPOS}"
    )
    repo_names = public_repo_names(transport("GET", repos_url, headers, None))
    failing = 0
    for full_name in repo_names:
        owner, _, repo = full_name.partition("/")
        runs_url = (
            f"{API_BASE}/repos/{urllib.parse.quote(owner, safe='')}/"
            f"{urllib.parse.quote(repo, safe='')}/actions/runs?per_page=1"
        )
        if latest_run_failed(transport("GET", runs_url, headers, None)):
            failing += 1

    # 4. Live language mix + repo counts (what the koi school is
    # drawn from). A fetch failure here fails the whole generation —
    # the panel never falls back to a stale hardcoded mix.
    language_mix = fetch_language_mix(username, token, transport)

    ist_now = now_utc.astimezone(_IST)
    return {
        "commits_7d": contributions["commits_7d"],
        "contributions_7d": contributions["contributions_7d"],
        "merged_prs_7d": merged_prs,
        "open_prs": open_prs,
        "failing_ci_repos": failing,
        "language_mix": language_mix["languages"],
        "public_repos": language_mix["public_repos"],
        "total_repos": language_mix["total_repos"],
        "hour_ist": ist_now.hour,
        "minute_ist": ist_now.minute,
        "month": ist_now.month,
        "day_of_month": ist_now.day,
        "year": ist_now.year,
        "username": username,
        "simulated": False,
    }
