#!/usr/bin/env python3
"""Generate one-shot rising 3D Contribution Skycity and live EDA Telemetry SVGs."""

import datetime as dt
import json
import math
import os
import subprocess
import sys
import urllib.parse
import urllib.request
from xml.sax.saxutils import escape

USER = os.environ.get("GH_USERNAME", "Shubham-Gotawade")
OUT_DIR = os.environ.get("OUT_DIR", "output")


def get_token() -> str:
    tok = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if tok:
        return tok.strip()
    try:
        return subprocess.check_output(["gh", "auth", "token"], text=True).strip()
    except Exception as exc:
        raise RuntimeError("Set GITHUB_TOKEN or login with gh auth login") from exc


def gh_request(url: str, token: str, payload: dict | None = None) -> dict:
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "Shubham-Gotawade-Profile-Generator",
    }
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_calendar(token: str) -> tuple[int, list[list[dict]]]:
    query = """
    query($login: String!) {
      user(login: $login) {
        contributionsCollection {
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
    """
    res = gh_request(
        "https://api.github.com/graphql",
        token,
        {"query": query, "variables": {"login": USER}},
    )
    cal = res["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    weeks = [w["contributionDays"] for w in cal["weeks"]]
    return int(cal["totalContributions"]), weeks


def fetch_pr_stats(token: str) -> dict:
    q_merged = urllib.parse.quote(f"is:pr author:{USER} -user:{USER} is:merged")
    q_open = urllib.parse.quote(f"is:pr author:{USER} -user:{USER} is:open")
    merged = gh_request(
        f"https://api.github.com/search/issues?q={q_merged}&per_page=100", token
    )
    opened = gh_request(
        f"https://api.github.com/search/issues?q={q_open}&per_page=100", token
    )
    repo_counts: dict[str, int] = {}
    for item in merged.get("items", []):
        repo = item["repository_url"].split("/repos/", 1)[-1]
        repo_counts[repo] = repo_counts.get(repo, 0) + 1
    return {
        "ext_merged": int(merged.get("total_count", 0)),
        "ext_open": int(opened.get("total_count", 0)),
        "repo_counts": repo_counts,
    }


def compute_metrics(weeks: list[list[dict]]) -> dict:
    days = [d for w in weeks for d in w]
    active_days = sum(1 for d in days if d["contributionCount"] > 0)
    busiest = max(days, key=lambda d: d["contributionCount"], default={"date": "-", "contributionCount": 0})
    longest = 0
    cur = 0
    for d in days:
        if d["contributionCount"] > 0:
            cur += 1
            longest = max(longest, cur)
        else:
            cur = 0
    # Current streak allowing today to still be in progress
    current = 0
    idx = len(days) - 1
    if idx >= 0 and days[idx]["contributionCount"] == 0:
        idx -= 1
    while idx >= 0 and days[idx]["contributionCount"] > 0:
        current += 1
        idx -= 1
    return {
        "days": days,
        "active_days": active_days,
        "busiest_date": busiest["date"],
        "busiest_count": int(busiest["contributionCount"]),
        "longest_streak": longest,
        "current_streak": current,
    }


def level_for(count: int, max_count: int) -> int:
    if count <= 0:
        return 0
    ratio = count / max(1, max_count)
    if ratio <= 0.20:
        return 1
    if ratio <= 0.48:
        return 2
    if ratio <= 0.78:
        return 3
    return 4


def fmt_date(iso_date: str) -> str:
    try:
        return dt.date.fromisoformat(iso_date).strftime("%b %d")
    except Exception:
        return iso_date


def build_skycity_svg(total: int, weeks: list[list[dict]], metrics: dict) -> str:
    w_count = len(weeks)
    max_count = max(1, metrics["busiest_count"])
    tw, th = 11.4, 2.55
    origin_x, origin_y = 172.0, 174.0

    # Obsidian Silicon / Cyan / Emerald palette
    palette = {
        1: ("#1d4e73", "#113048", "#163d5c"),  # top, left, right
        2: ("#0ea5e9", "#07527a", "#0284c7"),
        3: ("#22d3ee", "#0d6d85", "#06b6d4"),
        4: ("#34d399", "#046c4e", "#10b981"),
    }

    # Find active week span so the one-shot rising wave starts right away
    active_weeks = [
        wi for wi, wk in enumerate(weeks) if any(d["contributionCount"] > 0 for d in wk)
    ]
    w_min = min(active_weeks) if active_weeks else 0
    w_max = max(active_weeks) if active_weeks else max(1, w_count - 1)
    w_span = max(1, (w_max - w_min) + 6)

    # Subtle deterministic starfield
    stars = []
    for i in range(28):
        sx = 34 + ((i * 97 + 41) % 832)
        sy = 46 + ((i * 53 + 17) % 105)
        sr = 0.8 + (i % 3) * 0.4
        op = 0.22 + (i % 4) * 0.12
        dur = 3.6 + (i % 5) * 0.7
        stars.append(
            f'<circle cx="{sx}" cy="{sy}" r="{sr:.1f}" fill="#bae6fd" opacity="{op:.2f}">'
            f'<animate attributeName="opacity" values="{op:.2f};{min(0.85, op + 0.35):.2f};{op:.2f}" '
            f'dur="{dur:.1f}s" begin="{(i % 7) * 0.35:.2f}s" repeatCount="indefinite"/>'
            f"</circle>"
        )

    tiles = []
    towers = []
    peak_candidates = []

    for wi, wk in enumerate(weeks):
        for di, day in enumerate(wk):
            cnt = int(day["contributionCount"])
            cx = origin_x + (wi - di) * tw
            cy = origin_y + (wi + di) * th
            by = cy + th  # front-bottom anchor point

            # Static silicon base tile on the isometric plate
            base_pts = (
                f"{cx:.1f},{cy - th:.1f} {cx + tw:.1f},{cy:.1f} "
                f"{cx:.1f},{cy + th:.1f} {cx - tw:.1f},{cy:.1f}"
            )
            fill_base = "#101824" if cnt == 0 else "#132131"
            tiles.append(
                f'<polygon points="{base_pts}" fill="{fill_base}" stroke="#192637" stroke-width="0.65"/>'
            )

            if cnt <= 0:
                continue

            lvl = level_for(cnt, max_count)
            top_c, left_c, right_c = palette[lvl]
            # Smooth sublinear height curve so medium days look crisp and peaks tower cleanly
            norm = math.sqrt(cnt / max_count)
            h = 10.0 + norm * 92.0

            # One-shot wave timing (strictly 0 < t_start < t_end < 1)
            progress = max(0.0, min(1.0, ((wi - w_min) + di * 0.85) / w_span))
            t_start = 0.04 + 0.50 * progress
            t_end = min(0.96, t_start + 0.36)

            # Relative polygon points anchored at (0, 0) = front-bottom tip
            roof = (
                f"0,{-h - 2 * th:.1f} {tw:.1f},{-h - th:.1f} "
                f"0,{-h:.1f} {-tw:.1f},{-h - th:.1f}"
            )
            left_f = f"{-tw:.1f},{-h - th:.1f} 0,{-h:.1f} 0,0 {-tw:.1f},{-th:.1f}"
            right_f = f"0,{-h:.1f} {tw:.1f},{-h - th:.1f} {tw:.1f},{-th:.1f} 0,0"

            windows = []
            if h >= 26:
                win_c = "#a5f3fc" if lvl < 4 else "#d1fae5"
                rows = min(6, int((h - 12) // 11))
                for r in range(rows):
                    wy = -9.0 - r * 10.5
                    windows.append(
                        f'<line x1="2.2" y1="{wy:.1f}" x2="{tw - 2.6:.1f}" y2="{wy - th * 0.72:.1f}" '
                        f'stroke="{win_c}" stroke-width="1.05" stroke-opacity="0.55"/>'
                    )
                    windows.append(
                        f'<line x1="-2.2" y1="{wy:.1f}" x2="{-tw + 2.6:.1f}" y2="{wy - th * 0.72:.1f}" '
                        f'stroke="{win_c}" stroke-width="0.95" stroke-opacity="0.28"/>'
                    )

            spire = ""
            if lvl == 4 and h >= 68:
                peak_candidates.append((cnt, cx, by - h - 2 * th))
                spire = (
                    f'<line x1="0" y1="{-h - th:.1f}" x2="0" y2="{-h - th - 9:.1f}" '
                    f'stroke="#a7f3d0" stroke-width="1" opacity="0.85"/>'
                )

            # ONE-SHOT rise: stays flat until t_start, rises smoothly ONCE, freezes forever
            anim = (
                '<animateTransform attributeName="transform" type="scale" '
                'values="1 0.02;1 0.02;1 1;1 1" '
                f'keyTimes="0;{t_start:.3f};{t_end:.3f};1" '
                'calcMode="spline" keySplines="0 0 1 1;0.16 1 0.3 1;0 0 1 1" '
                'dur="2.4s" begin="0s" repeatCount="1" fill="freeze"/>'
            )

            towers.append(
                f'<g transform="translate({cx:.1f},{by:.1f})"><g>'
                f'<polygon points="{left_f}" fill="{left_c}" stroke="#0b111a" stroke-width="0.45"/>'
                f'<polygon points="{right_f}" fill="{right_c}" stroke="#0b111a" stroke-width="0.45"/>'
                f'<polygon points="{roof}" fill="{top_c}" stroke="#e0f2fe" stroke-opacity="0.22" stroke-width="0.45"/>'
                f'{"".join(windows)}{spire}{anim}'
                f"</g></g>"
            )

    # Gentle rooftop beacons on top 4 peaks (activate AFTER the one-shot rise completes)
    beacons = []
    for idx, (_, bx, top_y) in enumerate(sorted(peak_candidates, reverse=True)[:4]):
        beacons.append(
            f'<circle cx="{bx:.1f}" cy="{top_y - 6.5:.1f}" r="2.1" fill="#34d399" opacity="0">'
            f'<animate attributeName="opacity" values="0.25;0.95;0.25" '
            f'dur="3.0s" begin="{2.45 + idx * 0.35:.2f}s" repeatCount="indefinite"/>'
            f"</circle>"
        )

    # Isometric baseplate frame corners
    p0 = (origin_x, origin_y - th - 6)
    p1 = (origin_x + (w_count - 1) * tw + tw + 8, origin_y + (w_count - 1) * th)
    p2 = (origin_x + (w_count - 1 - 6) * tw, origin_y + (w_count - 1 + 6) * th + th + 6)
    p3 = (origin_x - 6 * tw - tw - 8, origin_y + 6 * th)
    plate_pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in (p0, p1, p2, p3))

    busiest_str = f"{fmt_date(metrics['busiest_date'])} · {metrics['busiest_count']}"

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="900" height="392" viewBox="0 0 900 392" role="img" aria-label="3D Contribution Skycity">
  <defs>
    <linearGradient id="sky" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#060a10"/>
      <stop offset="60%" stop-color="#0b111b"/>
      <stop offset="100%" stop-color="#0e1623"/>
    </linearGradient>
    <radialGradient id="horizonGlow" cx="68%" cy="62%" r="48%">
      <stop offset="0%" stop-color="#0ea5e9" stop-opacity="0.16"/>
      <stop offset="55%" stop-color="#10b981" stop-opacity="0.06"/>
      <stop offset="100%" stop-color="#060a10" stop-opacity="0"/>
    </radialGradient>
  </defs>

  <rect x="0.5" y="0.5" width="899" height="391" rx="12" fill="url(#sky)" stroke="#1f2d3d"/>
  <rect x="1" y="1" width="898" height="390" rx="12" fill="url(#horizonGlow)"/>

  <!-- Terminal Window Header -->
  <path d="M 1 12 Q 1 1 12 1 L 888 1 Q 899 1 899 12 L 899 35 L 1 35 Z" fill="#101722"/>
  <line x1="1" y1="35" x2="899" y2="35" stroke="#1f2d3d" stroke-width="1"/>
  <circle cx="20" cy="18" r="4.2" fill="#334155"/>
  <circle cx="34" cy="18" r="4.2" fill="#0ea5e9" opacity="0.8"/>
  <circle cx="48" cy="18" r="4.2" fill="#34d399" opacity="0.8"/>
  <text x="66" y="22" fill="#e6edf3" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="12" font-weight="600">~/contribution-city</text>
  <text x="220" y="22" fill="#64748b" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11">$ render-city --last-365d --rise=once</text>
  <text x="880" y="22" text-anchor="end" fill="#64748b" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11">// 3D SKYLINE</text>

  <!-- Subtle Starfield + Crescent Moon -->
  <g>{"".join(stars)}</g>
  <g transform="translate(836, 70)" opacity="0.85">
    <path d="M 0 -11 A 11 11 0 1 0 10 4 A 8.5 8.5 0 1 1 0 -11 Z" fill="#cbd5e1"/>
  </g>

  <!-- Right-Aligned Telemetry Overlay -->
  <g text-anchor="end" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace">
    <text x="876" y="114" fill="#e6edf3" font-size="12.5" font-weight="700">{total} contributions · 365d</text>
    <text x="876" y="132" fill="#7dd3fc" font-size="11">busiest day  {escape(busiest_str)}</text>
    <text x="876" y="148" fill="#8b949e" font-size="11">{metrics['active_days']} active days</text>
  </g>

  <!-- Silicon Isometric Baseplate -->
  <polygon points="{plate_pts}" fill="#0a1018" stroke="#1e2d3f" stroke-width="1.2"/>
  <g>{"".join(tiles)}</g>
  <g>{"".join(towers)}</g>
  <g>{"".join(beacons)}</g>

  <!-- Bottom Legend Bar -->
  <g font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10.5" fill="#64748b">
    <text x="24" y="374">quiet</text>
    <rect x="64" y="365" width="11" height="11" rx="2" fill="#101824" stroke="#1f2d3d"/>
    <rect x="79" y="365" width="11" height="11" rx="2" fill="#1d4e73"/>
    <rect x="94" y="365" width="11" height="11" rx="2" fill="#0ea5e9"/>
    <rect x="109" y="365" width="11" height="11" rx="2" fill="#22d3ee"/>
    <rect x="124" y="365" width="11" height="11" rx="2" fill="#34d399"/>
    <text x="143" y="374">peak skyscraper</text>
    <text x="876" y="374" text-anchor="end">synced {dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d UTC')}</text>
  </g>
</svg>
"""


def build_telemetry_svg(total: int, pr_stats: dict, metrics: dict) -> str:
    # Last 30 days sparkline
    last30 = metrics["days"][-30:]
    max30 = max(1, max((d["contributionCount"] for d in last30), default=1))
    x0, y0, chart_w, chart_h = 602.0, 186.0, 274.0, 92.0
    pts = []
    for i, d in enumerate(last30):
        px = x0 + (i / max(1, len(last30) - 1)) * chart_w
        py = y0 - (d["contributionCount"] / max30) * chart_h
        pts.append((px, py))
    poly = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    area = f"{x0:.1f},{y0:.1f} {poly} {x0 + chart_w:.1f},{y0:.1f}"
    # Approximate path length for one-shot draw-in
    path_len = 0.0
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        path_len += math.hypot(bx - ax, by - ay)
    path_len = max(10.0, path_len)

    # Top upstream repos from actual merged PRs
    ranked = sorted(pr_stats["repo_counts"].items(), key=lambda kv: (-kv[1], kv[0]))[:4]
    repo_rows = []
    max_r = max(1, ranked[0][1]) if ranked else 1
    for i, (rname, rcnt) in enumerate(ranked):
        short = rname.split("/")[-1]
        ry = 118 + i * 24
        bw = max(18.0, (rcnt / max_r) * 105.0)
        bar_c = "#22d3ee" if i % 2 == 0 else "#34d399"
        repo_rows.append(
            f'<text x="24" y="{ry}" fill="#cbd5e1" font-size="11">{escape(short)}</text>'
            f'<rect x="150" y="{ry - 9}" width="105" height="7" rx="3.5" fill="#131e2c"/>'
            f'<rect x="150" y="{ry - 9}" width="{bw:.1f}" height="7" rx="3.5" fill="{bar_c}">'
            f'<animate attributeName="width" from="0" to="{bw:.1f}" dur="1.0s" begin="{0.2 + i * 0.12:.2f}s" '
            f'fill="freeze" repeatCount="1" calcMode="spline" keySplines="0.16 1 0.3 1" keyTimes="0;1"/>'
            f"</rect>"
            f'<text x="272" y="{ry}" text-anchor="end" fill="#7dd3fc" font-size="11">{rcnt}</text>'
        )
    if not repo_rows:
        repo_rows.append('<text x="24" y="132" fill="#64748b" font-size="11">Syncing upstream PR breakdown...</text>')

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="900" height="222" viewBox="0 0 900 222" role="img" aria-label="Live Upstream EDA Telemetry">
  <defs>
    <linearGradient id="tBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#0b1018"/>
      <stop offset="100%" stop-color="#0f1722"/>
    </linearGradient>
    <linearGradient id="sparkFill" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#22d3ee" stop-opacity="0.28"/>
      <stop offset="100%" stop-color="#22d3ee" stop-opacity="0.0"/>
    </linearGradient>
  </defs>

  <!-- Panel 1: Upstream EDA PR Scorecard -->
  <rect x="0.5" y="0.5" width="290" height="221" rx="10" fill="url(#tBg)" stroke="#1f2d3d"/>
  <g font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace">
    <text x="24" y="27" fill="#7dd3fc" font-size="11" font-weight="600">// UPSTREAM EDA PRs</text>
    <text x="24" y="64" fill="#34d399" font-size="30" font-weight="700">{pr_stats['ext_merged']}</text>
    <text x="84" y="54" fill="#e6edf3" font-size="11.5">merged upstream</text>
    <text x="84" y="69" fill="#8b949e" font-size="10.5">{pr_stats['ext_open']} open in review</text>
    <line x1="20" y1="88" x2="270" y2="88" stroke="#1b2636"/>
    {"".join(repo_rows)}
  </g>

  <!-- Panel 2: 365-Day Activity Metrics -->
  <rect x="304.5" y="0.5" width="274" height="221" rx="10" fill="url(#tBg)" stroke="#1f2d3d"/>
  <g font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace">
    <text x="326" y="27" fill="#7dd3fc" font-size="11" font-weight="600">// 365D TELEMETRY</text>

    <rect x="324" y="42" width="112" height="72" rx="7" fill="#0d1622" stroke="#1b293b"/>
    <text x="336" y="75" fill="#e6edf3" font-size="24" font-weight="700">{total}</text>
    <text x="336" y="96" fill="#8b949e" font-size="10">contributions</text>

    <rect x="446" y="42" width="112" height="72" rx="7" fill="#0d1622" stroke="#1b293b"/>
    <text x="458" y="75" fill="#22d3ee" font-size="24" font-weight="700">{metrics['active_days']}</text>
    <text x="458" y="96" fill="#8b949e" font-size="10">active days</text>

    <rect x="324" y="126" width="112" height="72" rx="7" fill="#0d1622" stroke="#1b293b"/>
    <text x="336" y="159" fill="#34d399" font-size="24" font-weight="700">{metrics['current_streak']}d</text>
    <text x="336" y="180" fill="#8b949e" font-size="10">current streak</text>

    <rect x="446" y="126" width="112" height="72" rx="7" fill="#0d1622" stroke="#1b293b"/>
    <text x="458" y="159" fill="#7dd3fc" font-size="24" font-weight="700">{metrics['longest_streak']}d</text>
    <text x="458" y="180" fill="#8b949e" font-size="10">longest streak</text>
  </g>

  <!-- Panel 3: 30-Day Activity Wave (One-Shot Draw) -->
  <rect x="592.5" y="0.5" width="307" height="221" rx="10" fill="url(#tBg)" stroke="#1f2d3d"/>
  <g font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace">
    <text x="612" y="27" fill="#7dd3fc" font-size="11" font-weight="600">// 30-DAY VELOCITY</text>
    <text x="880" y="27" text-anchor="end" fill="#64748b" font-size="10">peak {max30}/d</text>

    <line x1="602" y1="94" x2="876" y2="94" stroke="#182230" stroke-dasharray="3 3"/>
    <line x1="602" y1="140" x2="876" y2="140" stroke="#182230" stroke-dasharray="3 3"/>
    <line x1="602" y1="186" x2="876" y2="186" stroke="#1f2d3d"/>

    <polygon points="{area}" fill="url(#sparkFill)" opacity="0">
      <animate attributeName="opacity" from="0" to="1" dur="0.9s" begin="0.5s" fill="freeze" repeatCount="1"/>
    </polygon>
    <polyline points="{poly}" fill="none" stroke="#22d3ee" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"
              stroke-dasharray="{path_len:.1f}" stroke-dashoffset="{path_len:.1f}">
      <animate attributeName="stroke-dashoffset" from="{path_len:.1f}" to="0" dur="1.4s" begin="0.15s"
               fill="freeze" repeatCount="1" calcMode="spline" keySplines="0.16 1 0.3 1" keyTimes="0;1"/>
    </polyline>
    <circle cx="{pts[-1][0]:.1f}" cy="{pts[-1][1]:.1f}" r="3.4" fill="#34d399" opacity="0">
      <animate attributeName="opacity" from="0" to="1" dur="0.3s" begin="1.45s" fill="freeze" repeatCount="1"/>
    </circle>

    <text x="602" y="205" fill="#64748b" font-size="10">{escape(fmt_date(last30[0]['date']))}</text>
    <text x="876" y="205" text-anchor="end" fill="#64748b" font-size="10">{escape(fmt_date(last30[-1]['date']))}</text>
  </g>
</svg>
"""


def main() -> int:
    token = get_token()
    total, weeks = fetch_calendar(token)
    pr_stats = fetch_pr_stats(token)
    metrics = compute_metrics(weeks)

    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, "contrib-city.svg"), "w", encoding="utf-8") as f:
        f.write(build_skycity_svg(total, weeks, metrics))
    with open(os.path.join(OUT_DIR, "telemetry-card.svg"), "w", encoding="utf-8") as f:
        f.write(build_telemetry_svg(total, pr_stats, metrics))

    print(
        f"Generated {OUT_DIR}/contrib-city.svg and {OUT_DIR}/telemetry-card.svg "
        f"(total_365d={total}, ext_merged={pr_stats['ext_merged']}, ext_open={pr_stats['ext_open']})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
