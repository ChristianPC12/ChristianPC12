"""Builds dist/activity.svg from the GitHub GraphQL API (run inside GitHub Actions)."""
import json, os, sys, urllib.request, datetime as dt
from collections import defaultdict
from html import escape

LOGIN = os.environ.get("GH_LOGIN", "ChristianPC12")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
OUT = sys.argv[1] if len(sys.argv) > 1 else "dist/activity.svg"


def gql(query, variables):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Authorization": f"bearer {TOKEN}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        res = json.load(r)
    if "errors" in res:
        raise SystemExit(json.dumps(res["errors"]))
    return res["data"]


Q_USER = """query($login:String!){ user(login:$login){ createdAt
  repositories(ownerAffiliations:OWNER, isFork:false, first:100, privacy:PUBLIC){ totalCount
    nodes{ languages(first:10, orderBy:{field:SIZE,direction:DESC}){ edges{ size node{ name color } } } } } } }"""
Q_CAL = """query($login:String!,$from:DateTime,$to:DateTime){ user(login:$login){
  contributionsCollection(from:$from,to:$to){ totalCommitContributions restrictedContributionsCount
    contributionCalendar{ totalContributions weeks{ contributionDays{ date contributionCount } } } } } }"""


def fetch():
    u = gql(Q_USER, {"login": LOGIN})["user"]
    created = dt.datetime.fromisoformat(u["createdAt"].replace("Z", "+00:00"))
    now = dt.datetime.now(dt.timezone.utc)
    days, commits = {}, 0
    start = dt.datetime(2024, 1, 1, tzinfo=dt.timezone.utc)  # include history imported from the old account
    start = min(start, created)
    cur = start
    while cur < now:
        end = min(cur + dt.timedelta(days=365), now)
        c = gql(Q_CAL, {"login": LOGIN, "from": cur.isoformat(), "to": end.isoformat()})["user"]["contributionsCollection"]
        commits += c["totalCommitContributions"]
        for w in c["contributionCalendar"]["weeks"]:
            for d in w["contributionDays"]:
                days[d["date"]] = d["contributionCount"]
        cur = end
    langs = defaultdict(lambda: [0, "#8b949e"])
    for n in u["repositories"]["nodes"]:
        for e in n["languages"]["edges"]:
            langs[e["node"]["name"]][0] += e["size"]
            langs[e["node"]["name"]][1] = e["node"]["color"] or "#8b949e"
    return {"repos": u["repositories"]["totalCount"], "days": days, "commits": commits, "langs": dict(langs),
            "today": now.date().isoformat()}


def stats(data):
    days = sorted(data["days"].items())
    total = sum(v for _, v in days)
    today = dt.date.fromisoformat(data["today"])
    # streaks
    longest = cur = 0
    for _, v in days:
        cur = cur + 1 if v > 0 else 0
        longest = max(longest, cur)
    streak = 0
    dmap = dict(days)
    d = today if dmap.get(today.isoformat(), 0) > 0 else today - dt.timedelta(days=1)
    while dmap.get(d.isoformat(), 0) > 0:
        streak += 1
        d -= dt.timedelta(days=1)
    # last 52 weeks
    last = [(dt.date.fromisoformat(k), v) for k, v in days if dt.date.fromisoformat(k) > today - dt.timedelta(days=364)]
    year_total = sum(v for _, v in last)
    weeks = defaultdict(int)
    for k, v in last:
        weeks[(today - k).days // 7] += v
    weekly = [weeks.get(i, 0) for i in range(51, -1, -1)]
    wd = defaultdict(int)
    for k, v in last:
        wd[k.weekday()] += v
    names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    best_day = names[max(wd, key=wd.get)] if wd else "—"
    active_days = sum(1 for _, v in last if v > 0)
    best_week = max(weekly) if weekly else 0
    tot_l = sum(v[0] for v in data["langs"].values()) or 1
    top = sorted(data["langs"].items(), key=lambda kv: -kv[1][0])[:6]
    top = [(n, v[0] * 100 / tot_l, v[1]) for n, v in top]
    first = days[0][0] if days else data["today"]
    first_active = next((k for k, v in days if v > 0), first)
    return dict(total=total, year_total=year_total, longest=longest, streak=streak, weekly=weekly,
                best_day=best_day, active_days=active_days, best_week=best_week, top=top,
                repos=data["repos"], commits=data["commits"], since=first_active)


def render(s):
    W, H = 980, 330
    BG, CARD, LINE = "#0b1220", "#111a2e", "#26344d"
    F = '"Segoe UI",Helvetica,Arial,sans-serif'
    M = '"Cascadia Code",Consolas,Menlo,monospace'
    since = dt.date.fromisoformat(s["since"]).strftime("%b %Y")
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
         f'<style>.k{{font:700 30px {F};fill:#e6edf3}}.l{{font:600 11px {F};fill:#7dd3fc;letter-spacing:.08em}}'
         f'.s{{font:12px {F};fill:#94a3b8}}.m{{font:12px {M};fill:#cbd5e1}}.t{{font:600 13px {F};fill:#e6edf3}}</style>',
         f'<rect width="{W}" height="{H}" rx="12" fill="{BG}"/>']
    kpis = [("CONTRIBUTIONS", f'{s["total"]:,}', f"since {since}"),
            ("LAST 12 MONTHS", f'{s["year_total"]:,}', f'{s["active_days"]} active days'),
            ("CURRENT STREAK", f'{s["streak"]} days', f'longest: {s["longest"]} days'),
            ("PUBLIC REPOS", f'{s["repos"]}', f'most active on {s["best_day"]}s')]
    kw = (W - 40 - 3 * 14) / 4
    for i, (lab, val, sub) in enumerate(kpis):
        x = 20 + i * (kw + 14)
        o.append(f'<rect x="{x:.1f}" y="20" width="{kw:.1f}" height="92" rx="10" fill="{CARD}" stroke="{LINE}"/>')
        o.append(f'<text x="{x+18:.1f}" y="44" class="l">{lab}</text>')
        o.append(f'<text x="{x+18:.1f}" y="80" class="k">{escape(val)}</text>')
        o.append(f'<text x="{x+18:.1f}" y="100" class="s">{escape(sub)}</text>')
    # weekly bars
    cx, cy, cw, ch = 20, 128, 610, 182
    o.append(f'<rect x="{cx}" y="{cy}" width="{cw}" height="{ch}" rx="10" fill="{CARD}" stroke="{LINE}"/>')
    o.append(f'<text x="{cx+18}" y="{cy+26}" class="l">CONTRIBUTIONS PER WEEK · LAST 52 WEEKS</text>')
    o.append(f'<text x="{cx+cw-18}" y="{cy+26}" class="s" text-anchor="end">best week: {s["best_week"]}</text>')
    mx = max(s["weekly"]) or 1
    bx0, by0, bw_tot, bh = cx + 18, cy + ch - 22, cw - 36, ch - 62
    step = bw_tot / 52
    for i, v in enumerate(s["weekly"]):
        h = max(2, v / mx * bh)
        lvl = 0 if v == 0 else (1 if v < mx * .25 else 2 if v < mx * .5 else 3 if v < mx * .75 else 4)
        col = ["#1e293b", "#0e4429", "#006d32", "#26a641", "#39d353"][lvl]
        o.append(f'<rect x="{bx0 + i*step + 1:.1f}" y="{by0 - h:.1f}" width="{step-2:.1f}" height="{h:.1f}" rx="2" fill="{col}">'
                 f'<title>{v} contributions</title></rect>')
    o.append(f'<line x1="{bx0}" y1="{by0+0.5}" x2="{bx0+bw_tot}" y2="{by0+0.5}" stroke="{LINE}"/>')
    o.append(f'<text x="{bx0}" y="{by0+16}" class="s">12 months ago</text><text x="{bx0+bw_tot}" y="{by0+16}" class="s" text-anchor="end">this week</text>')
    # languages
    lx, lw = cx + cw + 14, W - (cx + cw + 14) - 20
    o.append(f'<rect x="{lx}" y="{cy}" width="{lw}" height="{ch}" rx="10" fill="{CARD}" stroke="{LINE}"/>')
    o.append(f'<text x="{lx+18}" y="{cy+26}" class="l">TOP LANGUAGES · PUBLIC REPOS</text>')
    # stacked bar
    bx, bwid = lx + 18, lw - 36
    acc = 0
    for n, p, c in s["top"]:
        o.append(f'<rect x="{bx + acc/100*bwid:.1f}" y="{cy+40}" width="{max(p/100*bwid,1):.1f}" height="9" fill="{c}"/>')
        acc += p
    for i, (n, p, c) in enumerate(s["top"]):
        col_i, row_i = i % 2, i // 2
        tx = bx + col_i * (bwid / 2)
        ty = cy + 78 + row_i * 30
        o.append(f'<circle cx="{tx+5}" cy="{ty-4}" r="5" fill="{c}"/>'
                 f'<text x="{tx+16}" y="{ty}" class="t">{escape(n)}</text>'
                 f'<text x="{tx+16}" y="{ty+14}" class="m">{p:.1f}%</text>')
    o.append("</svg>")
    return "".join(o)


if __name__ == "__main__":
    if os.environ.get("MOCK"):
        import random
        random.seed(3)
        today = dt.date(2026, 12, 9)
        days = {(today - dt.timedelta(days=i)).isoformat(): (random.choice([0, 0, 0, 1, 2, 4, 7]) if i < 600 else 0) for i in range(700)}
        data = {"repos": 46, "days": days, "commits": 900, "today": today.isoformat(),
                "langs": {"PHP": [900000, "#4F5D95"], "JavaScript": [700000, "#f1e05a"], "Java": [500000, "#b07219"],
                          "C#": [400000, "#178600"], "Python": [250000, "#3572A5"], "CSS": [200000, "#663399"], "HTML": [90000, "#e34c26"]}}
    else:
        data = fetch()
    os.makedirs(os.path.dirname(OUT) or ".", exist_ok=True)
    open(OUT, "w").write(render(stats(data)))
    print("wrote", OUT)
