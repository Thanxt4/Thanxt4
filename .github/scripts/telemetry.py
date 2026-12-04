#!/usr/bin/env python3
"""Generate self-hosted telemetry cards (stats, top languages, activity graph).

Replaces the public github-readme-stats / activity-graph Vercel instances,
which are rate-limited and often return broken images.

Usage:  GITHUB_TOKEN=... python telemetry.py <username> <out_dir>
        python telemetry.py --demo <out_dir>      (render with sample data)
"""
import json
import os
import sys
import urllib.request
from datetime import date, datetime, timedelta, timezone
from html import escape

MONO = "Consolas, 'SF Mono', Menlo, 'DejaVu Sans Mono', 'Courier New', monospace"
SANS = "'Segoe UI', 'Helvetica Neue', Ubuntu, 'Noto Sans', Arial, sans-serif"

THEMES = {
    "dark": dict(bg="#0B1813", border="#1C3A2B", accent="#3DDC84", cyan="#22D3EE",
                 text="#E6F4EC", muted="#7FA392", track="#13281E"),
    "light": dict(bg="#FFFFFF", border="#CFE3D7", accent="#0E9F57", cyan="#0891B2",
                  text="#0B1F16", muted="#4E6E5E", track="#EEF6F1"),
}

STYLE = """<style>
@keyframes fade { from {opacity:0; transform:translateY(4px)} to {opacity:1; transform:none} }
@keyframes fill { from { transform: scaleX(0) } to { transform: scaleX(1) } }
@keyframes draw { from { stroke-dashoffset: 1 } to { stroke-dashoffset: 0 } }
@keyframes led { 0%,100% {opacity:1} 50% {opacity:.25} }
.row { opacity:0; animation: fade .5s ease-out forwards; }
.meter { transform-box: fill-box; transform-origin: left; animation: fill 1.4s cubic-bezier(.2,.8,.2,1) .2s both; }
.line { stroke-dasharray: 1; stroke-dashoffset: 1; animation: draw 2s ease-out .2s forwards; }
.led { animation: led 1.8s ease-in-out infinite; }
</style>"""


# --------------------------------------------------------------------------- data
def gql(token, query, variables):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Authorization": f"bearer {token}", "User-Agent": "readme-telemetry"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        payload = json.load(r)
    if payload.get("errors"):
        raise SystemExit(f"GraphQL error: {payload['errors']}")
    return payload["data"]


MAIN_Q = """
query($login: String!) {
  user(login: $login) {
    followers { totalCount }
    pullRequests { totalCount }
    issues { totalCount }
    repositoriesContributedTo(contributionTypes: [COMMIT, PULL_REQUEST, ISSUE, REPOSITORY]) { totalCount }
    repositories(ownerAffiliations: OWNER, isFork: false, first: 100) {
      totalCount
      nodes {
        stargazerCount
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name color } }
        }
      }
    }
    contributionsCollection {
      contributionYears
      contributionCalendar {
        totalContributions
        weeks { contributionDays { date contributionCount } }
      }
    }
  }
}"""

YEAR_Q = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      totalCommitContributions
      restrictedContributionsCount
      contributionCalendar { totalContributions }
    }
  }
}"""


def fetch(login, token):
    u = gql(token, MAIN_Q, {"login": login})["user"]
    cc = u["contributionsCollection"]

    commits = total = 0
    for y in cc["contributionYears"]:
        yc = gql(token, YEAR_Q, {"login": login, "from": f"{y}-01-01T00:00:00Z",
                                 "to": f"{y}-12-31T23:59:59Z"})["user"]["contributionsCollection"]
        commits += yc["totalCommitContributions"]
        total += yc["contributionCalendar"]["totalContributions"]

    langs = {}
    for repo in u["repositories"]["nodes"]:
        for e in repo["languages"]["edges"]:
            n = e["node"]["name"]
            langs.setdefault(n, {"size": 0, "color": e["node"]["color"] or "#7FA392"})
            langs[n]["size"] += e["size"]

    days = [d for w in cc["contributionCalendar"]["weeks"] for d in w["contributionDays"]]
    return {
        "stars": sum(r["stargazerCount"] for r in u["repositories"]["nodes"]),
        "repos": u["repositories"]["totalCount"],
        "followers": u["followers"]["totalCount"],
        "commits": commits,
        "prs": u["pullRequests"]["totalCount"],
        "issues": u["issues"]["totalCount"],
        "contributed": u["repositoriesContributedTo"]["totalCount"],
        "total": total,
        "year_total": cc["contributionCalendar"]["totalContributions"],
        "langs": langs,
        "days": [(d["date"], d["contributionCount"]) for d in days],
    }


def demo():
    import random
    random.seed(4)
    today = date.today()
    days = [((today - timedelta(days=i)).isoformat(), max(0, int(random.gauss(1.5, 2.5))))
            for i in range(364, -1, -1)]
    return {"stars": 12, "repos": 18, "followers": 9, "commits": 284, "prs": 21, "issues": 6,
            "contributed": 7, "total": 412, "year_total": 101, "days": days,
            "langs": {"Python": {"size": 520000, "color": "#3572A5"},
                      "JavaScript": {"size": 210000, "color": "#f1e05a"},
                      "HTML": {"size": 120000, "color": "#e34c26"},
                      "CSS": {"size": 60000, "color": "#563d7c"},
                      "C++": {"size": 40000, "color": "#f34b7d"},
                      "Jupyter Notebook": {"size": 30000, "color": "#DA5B0B"},
                      "Dockerfile": {"size": 3000, "color": "#384d54"}}}


# --------------------------------------------------------------------------- render
def t(x, y, s, size, fill, family=SANS, weight=400, anchor="start", extra=""):
    return (f'<text x="{x}" y="{y}" font-family="{family}" font-size="{size}" font-weight="{weight}" '
            f'fill="{fill}" text-anchor="{anchor}" {extra}>{escape(str(s))}</text>')


def frame(w, h, c, tag, title, right=""):
    out = [f'<rect x=".5" y=".5" width="{w-1}" height="{h-1}" rx="14" fill="{c["bg"]}" stroke="{c["border"]}"/>',
           f'<path d="M14 .5H{w-14}" stroke="{c["accent"]}" stroke-width="2.5" stroke-linecap="round"/>',
           t(20, 30, tag, 11, c["accent"], MONO, 700, extra='letter-spacing="2"'),
           t(20, 54, title, 16, c["text"], SANS, 800, extra='letter-spacing="1.5"'),
           f'<circle cx="{w-24}" cy="26" r="9" fill="{c["accent"]}" fill-opacity=".15"/>',
           f'<circle class="led" cx="{w-24}" cy="26" r="4" fill="{c["accent"]}"/>']
    if right:
        out.append(t(w - 42, 30, right, 10, c["muted"], MONO, 600, "end", 'letter-spacing="1"'))
    return out


def svg(w, h, body, label):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
            f'fill="none" role="img" aria-label="{escape(label)}">{STYLE}' + "".join(body) + "</svg>\n")


def fmt(n):
    return f"{n/1000:.1f}k" if n >= 1000 else str(n)


ICONS = {  # 16x16 octicon-ish paths
    "star": "M8 .25a.75.75 0 0 1 .673.418l1.882 3.815 4.21.612a.75.75 0 0 1 .416 1.279l-3.046 2.97.719 4.192a.75.75 0 0 1-1.088.791L8 12.347l-3.766 1.98a.75.75 0 0 1-1.088-.79l.72-4.194L.818 6.374a.75.75 0 0 1 .416-1.28l4.21-.611L7.327.668A.75.75 0 0 1 8 .25Z",
    "commit": "M11.93 8.5a4.002 4.002 0 0 1-7.86 0H.75a.75.75 0 0 1 0-1.5h3.32a4.002 4.002 0 0 1 7.86 0h3.32a.75.75 0 0 1 0 1.5Zm-1.43-.75a2.5 2.5 0 1 0-5 0 2.5 2.5 0 0 0 5 0Z",
    "pr": "M1.5 3.25a2.25 2.25 0 1 1 3 2.122v5.256a2.251 2.251 0 1 1-1.5 0V5.372A2.25 2.25 0 0 1 1.5 3.25Zm5.677-.177L9.573.677A.25.25 0 0 1 10 .854V2.5h1A2.5 2.5 0 0 1 13.5 5v5.628a2.251 2.251 0 1 1-1.5 0V5a1 1 0 0 0-1-1h-1v1.646a.25.25 0 0 1-.427.177L7.177 3.427a.25.25 0 0 1 0-.354Z",
    "issue": "M8 9.5a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3ZM8 0a8 8 0 1 1 0 16A8 8 0 0 1 8 0ZM1.5 8a6.5 6.5 0 1 0 13 0 6.5 6.5 0 0 0-13 0Z",
    "repo": "M2 2.5A2.5 2.5 0 0 1 4.5 0h8.75a.75.75 0 0 1 .75.75v12.5a.75.75 0 0 1-.75.75h-2.5a.75.75 0 0 1 0-1.5h1.75v-2h-8a1 1 0 0 0-.714 1.7.75.75 0 1 1-1.072 1.05A2.495 2.495 0 0 1 2 11.5Zm10.5-1h-8a1 1 0 0 0-1 1v6.708A2.486 2.486 0 0 1 4.5 9h8ZM5 12.25a.25.25 0 0 1 .25-.25h3.5a.25.25 0 0 1 .25.25v3.25a.25.25 0 0 1-.4.2l-1.45-1.087a.249.249 0 0 0-.3 0L5.4 15.7a.25.25 0 0 1-.4-.2Z",
    "pulse": "M6 2c.306 0 .582.187.696.471L10 10.731l1.304-3.26A.751.751 0 0 1 12 7h3.25a.75.75 0 0 1 0 1.5h-2.742l-1.812 4.528a.751.751 0 0 1-1.392 0L6 4.77 4.696 8.03A.75.75 0 0 1 4 8.5H.75a.75.75 0 0 1 0-1.5h2.742l1.812-4.529A.751.751 0 0 1 6 2Z",
}


def stats_card(d, c):
    w, h = 495, 210
    body = frame(w, h, c, "T-01", "GITHUB STATS", f"{d['repos']} REPOS")
    rows = [("star", "Stars earned", d["stars"]), ("commit", "Commits (all time)", d["commits"]),
            ("pr", "Pull requests", d["prs"]), ("issue", "Issues", d["issues"]),
            ("repo", "Contributed to", d["contributed"]), ("pulse", "Contributions", d["total"])]
    for i, (ic, label, val) in enumerate(rows):
        col, r = divmod(i, 3)
        x, y = 20 + col * 238, 88 + r * 38
        body.append(f'<g class="row" style="animation-delay:{0.1 + i * 0.08:.2f}s">'
                    f'<g transform="translate({x},{y - 12})"><path d="{ICONS[ic]}" fill="{c["cyan"]}"/></g>'
                    + t(x + 26, y, label, 13, c["muted"], SANS, 500)
                    + t(x + 218, y, fmt(val), 15, c["text"], MONO, 700, "end") + "</g>")
    body.append(f'<path d="M247.5 72V188" stroke="{c["border"]}"/>')
    return svg(w, h, body, "GitHub stats")


def langs_card(d, c, n=6):
    w, h = 495, 210
    items = sorted(d["langs"].items(), key=lambda kv: -kv[1]["size"])[:n]
    tot = sum(v["size"] for _, v in items) or 1
    body = frame(w, h, c, "T-02", "TOP LANGUAGES", f"{len(d['langs'])} DETECTED")
    # stacked bar
    x0, bw, x = 20, w - 40, 20.0
    body.append(f'<clipPath id="bar"><rect x="{x0}" y="70" width="{bw}" height="10" rx="5"/></clipPath>'
                f'<rect x="{x0}" y="70" width="{bw}" height="10" rx="5" fill="{c["track"]}"/>'
                f'<g clip-path="url(#bar)"><g class="meter">')
    for _, v in items:
        seg = bw * v["size"] / tot
        body.append(f'<rect x="{x:.2f}" y="70" width="{seg + 0.5:.2f}" height="10" fill="{v["color"]}"/>')
        x += seg
    body.append("</g></g>")
    for i, (name, v) in enumerate(items):
        col, r = divmod(i, 3)
        lx, ly = 20 + col * 238, 112 + r * 30
        body.append(f'<g class="row" style="animation-delay:{0.3 + i * 0.08:.2f}s">'
                    f'<circle cx="{lx + 5}" cy="{ly - 4}" r="5" fill="{v["color"]}"/>'
                    + t(lx + 18, ly, name, 13, c["text"], SANS, 600)
                    + t(lx + 218, ly, f"{100 * v['size'] / tot:.1f}%", 12, c["muted"], MONO, 600, "end") + "</g>")
    if not items:
        body.append(t(w / 2, 130, "no language data yet", 12, c["muted"], MONO, anchor="middle"))
    return svg(w, h, body, "Top languages")


def activity_card(d, c, span=31):
    w, h = 1000, 300
    days = d["days"][-span:]
    vals = [v for _, v in days] or [0]
    top = max(4, -(-max(vals) // 4) * 4)  # round up so grid labels are whole numbers
    left, right, ytop, ybot = 56, w - 28, 92, h - 46
    pw, ph = right - left, ybot - ytop
    sx = pw / max(len(vals) - 1, 1)
    pts = [(left + i * sx, ybot - ph * v / top) for i, v in enumerate(vals)]

    body = frame(w, h, c, "T-03", "CONTRIBUTION ACTIVITY",
                 f"LAST {span} DAYS · {sum(vals)} CONTRIBUTIONS")
    body.append(f'<defs><linearGradient id="area" x1="0" x2="0" y1="0" y2="1">'
                f'<stop offset="0" stop-color="{c["accent"]}" stop-opacity=".35"/>'
                f'<stop offset="1" stop-color="{c["accent"]}" stop-opacity="0"/></linearGradient></defs>')
    for k in range(5):  # grid + y labels
        y = ybot - ph * k / 4
        body.append(f'<path d="M{left} {y:.1f}H{right}" stroke="{c["border"]}" stroke-dasharray="3 5"/>')
        body.append(t(left - 12, y + 4, round(top * k / 4), 10, c["muted"], MONO, anchor="end"))
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    body.append(f'<polygon class="row" style="animation-delay:.6s" points="{left},{ybot} {line} {right},{ybot}" fill="url(#area)"/>')
    body.append(f'<polyline class="line" pathLength="1" points="{line}" stroke="{c["accent"]}" '
                f'stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>')
    for i, ((x, y), (ds, v)) in enumerate(zip(pts, days)):
        body.append(f'<circle class="row" style="animation-delay:{0.4 + i * 0.04:.2f}s" cx="{x:.1f}" cy="{y:.1f}" '
                    f'r="{3.5 if v else 2.5}" fill="{c["cyan"] if v else c["bg"]}" stroke="{c["cyan"]}" stroke-width="1.5">'
                    f'<title>{ds}: {v}</title></circle>')
        if i % 5 == 0 or i == len(days) - 1:
            label = datetime.strptime(ds, "%Y-%m-%d").strftime("%b %d")
            body.append(t(x, ybot + 22, label, 10, c["muted"], MONO, anchor="middle"))
    return svg(w, h, body, "Contribution activity")


def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    who, out = sys.argv[1], sys.argv[2]
    if who == "--demo":
        d = demo()
    else:
        token = os.environ.get("GITHUB_TOKEN") or raise_(SystemExit("GITHUB_TOKEN not set"))
        d = fetch(who, token)
    os.makedirs(out, exist_ok=True)
    for name, c in THEMES.items():
        for card, fn in (("stats", stats_card), ("langs", langs_card), ("activity", activity_card)):
            with open(os.path.join(out, f"{card}-{name}.svg"), "w", encoding="utf-8") as f:
                f.write(fn(d, c))
    print(f"wrote cards to {out} at {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC")


def raise_(e):
    raise e


if __name__ == "__main__":
    main()
