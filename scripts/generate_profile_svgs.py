#!/usr/bin/env python3
"""Generate earlier-design 3D Contribution City (slow one-shot rise) and minimal Telemetry SVGs."""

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
    busiest = max(
        days,
        key=lambda d: d["contributionCount"],
        default={"date": "-", "contributionCount": 0},
    )
    longest = 0
    cur = 0
    for d in days:
        if d["contributionCount"] > 0:
            cur += 1
            longest = max(longest, cur)
        else:
            cur = 0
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
    if ratio <= 0.22:
        return 1
    if ratio <= 0.50:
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
    tw, th = 12.8, 2.55
    origin_x, origin_y = 148.0, 196.0

    # Earlier midnight-blue -> sky -> ice-white skyscraper palette (top, left, right)
    palette = {
        1: ("#2563eb", "#132347", "#1d4ed8"),
        2: ("#38bdf8", "#0c3d5e", "#0284c7"),
        3: ("#7dd3fc", "#0b5482", "#0ea5e9"),
        4: ("#e0f2fe", "#0284c7", "#38bdf8"),
    }

    active_weeks = [
        wi for wi, wk in enumerate(weeks) if any(d["contributionCount"] > 0 for d in wk)
    ]
    w_min = min(active_weeks) if active_weeks else 0
    w_max = max(active_weeks) if active_weeks else max(1, w_count - 1)
    w_span = max(1, (w_max - w_min) + 6)

    # Subtle night starfield matching the earlier Contribution City scene
    stars = []
    for i in range(30):
        sx = 40 + ((i * 97 + 31) % 820)
        sy = 72 + ((i * 53 + 19) % 92)
        sr = 0.75 + (i % 3) * 0.35
        op = 0.22 + (i % 4) * 0.12
        dur = 4.2 + (i % 5) * 0.8
        stars.append(
            f'<circle cx="{sx}" cy="{sy}" r="{sr:.1f}" fill="#e2e8f0" opacity="{op:.2f}">'
            f'<animate attributeName="opacity" values="{op:.2f};{min(0.85, op + 0.35):.2f};{op:.2f}" '
            f'dur="{dur:.1f}s" begin="{(i % 7) * 0.45:.2f}s" repeatCount="indefinite"/>'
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
            by = cy + th

            base_pts = (
                f"{cx:.1f},{cy - th:.1f} {cx + tw:.1f},{cy:.1f} "
                f"{cx:.1f},{cy + th:.1f} {cx - tw:.1f},{cy:.1f}"
            )
            fill_base = "#0f1726" if cnt == 0 else "#132036"
            tiles.append(
                f'<polygon points="{base_pts}" fill="{fill_base}" stroke="#172235" stroke-width="0.65"/>'
            )

            if cnt <= 0:
                continue

            lvl = level_for(cnt, max_count)
            top_c, left_c, right_c = palette[lvl]
            norm = math.sqrt(cnt / max_count)
            h = 11.0 + norm * 96.0

            # Slower, cinematic ONE-SHOT wave rise: begins at 0.5s, lasts 3.8s total, freezes forever
            progress = max(0.0, min(1.0, ((wi - w_min) + di * 0.85) / w_span))
            t_start = 0.04 + 0.48 * progress
            t_end = min(0.96, t_start + 0.42)

            roof = (
                f"0,{-h - 2 * th:.1f} {tw:.1f},{-h - th:.1f} "
                f"0,{-h:.1f} {-tw:.1f},{-h - th:.1f}"
            )
            left_f = f"{-tw:.1f},{-h - th:.1f} 0,{-h:.1f} 0,0 {-tw:.1f},{-th:.1f}"
            right_f = f"0,{-h:.1f} {tw:.1f},{-h - th:.1f} {tw:.1f},{-th:.1f} 0,0"

            windows = []
            if h >= 26:
                win_c = "#bae6fd" if lvl < 4 else "#f0f9ff"
                rows = min(6, int((h - 12) // 11.5))
                for r in range(rows):
                    wy = -9.5 - r * 11.0
                    windows.append(
                        f'<line x1="2.4" y1="{wy:.1f}" x2="{tw - 2.8:.1f}" y2="{wy - th * 0.72:.1f}" '
                        f'stroke="{win_c}" stroke-width="1.0" stroke-opacity="0.52"/>'
                    )
                    windows.append(
                        f'<line x1="-2.4" y1="{wy:.1f}" x2="{-tw + 2.8:.1f}" y2="{wy - th * 0.72:.1f}" '
                        f'stroke="{win_c}" stroke-width="0.9" stroke-opacity="0.24"/>'
                    )

            spire = ""
            if lvl == 4 and h >= 72:
                peak_candidates.append((cnt, cx, by - h - 2 * th))
                spire = (
                    f'<line x1="0" y1="{-h - th:.1f}" x2="0" y2="{-h - th - 9:.1f}" '
                    f'stroke="#e0f2fe" stroke-width="1" opacity="0.8"/>'
                )

            anim = (
                '<animateTransform attributeName="transform" type="scale" '
                'values="1 0.01;1 0.01;1 1;1 1" '
                f'keyTimes="0;{t_start:.3f};{t_end:.3f};1" '
                'calcMode="spline" keySplines="0 0 1 1;0.22 1 0.36 1;0 0 1 1" '
                'dur="3.8s" begin="0.5s" repeatCount="1" fill="freeze"/>'
            )

            towers.append(
                f'<g transform="translate({cx:.1f},{by:.1f})"><g>'
                f'<polygon points="{left_f}" fill="{left_c}" stroke="#080d16" stroke-width="0.45"/>'
                f'<polygon points="{right_f}" fill="{right_c}" stroke="#080d16" stroke-width="0.45"/>'
                f'<polygon points="{roof}" fill="{top_c}" stroke="#f0f9ff" stroke-opacity="0.22" stroke-width="0.45"/>'
                f'{"".join(windows)}{spire}{anim}'
                f"</g></g>"
            )

    # Soft rooftop glints that appear only AFTER the 3.8s one-shot rise settles
    beacons = []
    for idx, (_, bx, top_y) in enumerate(sorted(peak_candidates, reverse=True)[:3]):
        beacons.append(
            f'<circle cx="{bx:.1f}" cy="{top_y - 6.5:.1f}" r="1.9" fill="#bae6fd" opacity="0">'
            f'<animate attributeName="opacity" values="0.2;0.9;0.2" '
            f'dur="3.6s" begin="{4.35 + idx * 0.45:.2f}s" repeatCount="indefinite"/>'
            f"</circle>"
        )

    p0 = (origin_x, origin_y - th - 6)
    p1 = (origin_x + (w_count - 1) * tw + tw + 8, origin_y + (w_count - 1) * th)
    p2 = (origin_x + (w_count - 1 - 6) * tw, origin_y + (w_count - 1 + 6) * th + th + 6)
    p3 = (origin_x - 6 * tw - tw - 8, origin_y + 6 * th)
    plate_pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in (p0, p1, p2, p3))

    busiest_str = f"{fmt_date(metrics['busiest_date'])} · {metrics['busiest_count']}"

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="900" height="404" viewBox="0 0 900 404" role="img" aria-label="Contribution City">
  <defs>
    <linearGradient id="sky" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#070a11"/>
      <stop offset="58%" stop-color="#0b101b"/>
      <stop offset="100%" stop-color="#0e1524"/>
    </linearGradient>
    <radialGradient id="cityGlow" cx="72%" cy="66%" r="48%">
      <stop offset="0%" stop-color="#38bdf8" stop-opacity="0.16"/>
      <stop offset="60%" stop-color="#1d4ed8" stop-opacity="0.06"/>
      <stop offset="100%" stop-color="#070a11" stop-opacity="0"/>
    </radialGradient>
  </defs>

  <rect x="0.5" y="0.5" width="899" height="403" rx="14" fill="url(#sky)" stroke="#1b2535"/>
  <rect x="1" y="1" width="898" height="402" rx="14" fill="url(#cityGlow)"/>

  <!-- Earlier Contribution-City Minimal Header -->
  <g font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace">
    <text x="28" y="34" font-size="14.5" font-weight="700">
      <tspan fill="#38bdf8">~/</tspan><tspan fill="#e6edf3">contribution-city</tspan>
    </text>
    <text x="872" y="34" text-anchor="end" fill="#475569" font-size="11.5">// 03</text>
    <line x1="28" y1="44" x2="188" y2="44" stroke="#38bdf8" stroke-width="1.4" opacity="0.8"/>
    <line x1="188" y1="44" x2="872" y2="44" stroke="#182234" stroke-width="1"/>
    <text x="28" y="64" font-size="11.5">
      <tspan fill="#94a3b8">$ render-city --last 365d</tspan>
      <tspan fill="#475569">  # one building per day</tspan>
    </text>
  </g>

  <!-- Starfield & Crescent Moon -->
  <g>{"".join(stars)}</g>
  <g transform="translate(838, 92)" opacity="0.88">
    <path d="M 0 -11 A 11 11 0 1 0 10 4 A 8.5 8.5 0 1 1 0 -11 Z" fill="#cbd5e1"/>
  </g>

  <!-- Right-Aligned Telemetry -->
  <g text-anchor="end" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace">
    <text x="872" y="136" fill="#e6edf3" font-size="12.5" font-weight="700">{total} contributions · last 365 days</text>
    <text x="872" y="155" fill="#7dd3fc" font-size="11.2">busiest day  {escape(busiest_str)}</text>
    <text x="872" y="172" fill="#64748b" font-size="11">{metrics['active_days']} active days</text>
  </g>

  <!-- Isometric Baseplate & One-Shot Rising Towers -->
  <polygon points="{plate_pts}" fill="#0a101b" stroke="#182336" stroke-width="1.1"/>
  <g>{"".join(tiles)}</g>
  <g>{"".join(towers)}</g>
  <g>{"".join(beacons)}</g>

  <!-- Earlier Bottom Legend -->
  <g font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10.8" fill="#64748b">
    <text x="28" y="384">quiet</text>
    <rect x="68" y="375" width="11" height="11" rx="2" fill="#0f1726" stroke="#1b2535"/>
    <rect x="83" y="375" width="11" height="11" rx="2" fill="#2563eb"/>
    <rect x="98" y="375" width="11" height="11" rx="2" fill="#38bdf8"/>
    <rect x="113" y="375" width="11" height="11" rx="2" fill="#7dd3fc"/>
    <rect x="128" y="375" width="11" height="11" rx="2" fill="#e0f2fe"/>
    <text x="147" y="384">skyscraper</text>
    <text x="872" y="384" text-anchor="end">synced {dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d UTC')}</text>
  </g>
</svg>
"""


def build_telemetry_svg(total: int, pr_stats: dict, metrics: dict) -> str:
    last30 = metrics["days"][-30:]
    max30 = max(1, max((d["contributionCount"] for d in last30), default=1))
    x0, y0, chart_w, chart_h = 604.0, 168.0, 270.0, 82.0
    pts = []
    for i, d in enumerate(last30):
        px = x0 + (i / max(1, len(last30) - 1)) * chart_w
        py = y0 - (d["contributionCount"] / max30) * chart_h
        pts.append((px, py))
    poly = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    area = f"{x0:.1f},{y0:.1f} {poly} {x0 + chart_w:.1f},{y0:.1f}"
    path_len = sum(math.hypot(bx - ax, by - ay) for (ax, ay), (bx, by) in zip(pts, pts[1:]))
    path_len = max(10.0, path_len)

    ranked = sorted(pr_stats["repo_counts"].items(), key=lambda kv: (-kv[1], kv[0]))[:4]
    repo_rows = []
    max_r = max(1, ranked[0][1]) if ranked else 1
    for i, (rname, rcnt) in enumerate(ranked):
        short = rname.split("/")[-1]
        ry = 112 + i * 22
        bw = max(16.0, (rcnt / max_r) * 102.0)
        bar_c = "#38bdf8" if i == 0 else "#7dd3fc" if i == 1 else "#2563eb"
        repo_rows.append(
            f'<text x="24" y="{ry}" fill="#cbd5e1" font-size="11">{escape(short)}</text>'
            f'<rect x="148" y="{ry - 8.5}" width="102" height="6.5" rx="3.2" fill="#131c2b"/>'
            f'<rect x="148" y="{ry - 8.5}" width="{bw:.1f}" height="6.5" rx="3.2" fill="{bar_c}">'
            f'<animate attributeName="width" from="0" to="{bw:.1f}" dur="1.7s" begin="{0.4 + i * 0.18:.2f}s" '
            f'fill="freeze" repeatCount="1" calcMode="spline" keySplines="0.22 1 0.36 1" keyTimes="0;1"/>'
            f"</rect>"
            f'<text x="270" y="{ry}" text-anchor="end" fill="#94a3b8" font-size="11">{rcnt}</text>'
        )
    if not repo_rows:
        repo_rows.append('<text x="24" y="124" fill="#64748b" font-size="11">Syncing upstream PRs...</text>')

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="900" height="202" viewBox="0 0 900 202" role="img" aria-label="Upstream EDA Telemetry">
  <defs>
    <linearGradient id="tBg" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#070a11"/>
      <stop offset="100%" stop-color="#0c111b"/>
    </linearGradient>
    <linearGradient id="sparkFill" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#38bdf8" stop-opacity="0.25"/>
      <stop offset="100%" stop-color="#38bdf8" stop-opacity="0"/>
    </linearGradient>
  </defs>

  <!-- Panel 1: Upstream PRs -->
  <rect x="0.5" y="0.5" width="290" height="201" rx="14" fill="url(#tBg)" stroke="#1b2535"/>
  <g font-family="-apple-system, BlinkMacSystemFont, 'SF Pro Text', 'Segoe UI', Helvetica, Arial, sans-serif">
    <text x="24" y="27" fill="#64748b" font-size="10.5" font-weight="600" letter-spacing="1.2">UPSTREAM PRs</text>
    <text x="24" y="64" fill="#f8fafc" font-size="31" font-weight="700">{pr_stats['ext_merged']}</text>
    <text x="80" y="53" fill="#cbd5e1" font-size="11.5">merged upstream</text>
    <text x="80" y="68" fill="#64748b" font-size="10.5">{pr_stats['ext_open']} open in review</text>
    <line x1="22" y1="84" x2="268" y2="84" stroke="#182234"/>
  </g>
  <g font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace">
    {"".join(repo_rows)}
  </g>

  <!-- Panel 2: 365-Day Activity -->
  <rect x="304.5" y="0.5" width="274" height="201" rx="14" fill="url(#tBg)" stroke="#1b2535"/>
  <g font-family="-apple-system, BlinkMacSystemFont, 'SF Pro Text', 'Segoe UI', Helvetica, Arial, sans-serif">
    <text x="326" y="27" fill="#64748b" font-size="10.5" font-weight="600" letter-spacing="1.2">ACTIVITY · 365D</text>

    <rect x="324" y="42" width="112" height="66" rx="9" fill="#0d1421" stroke="#182334"/>
    <text x="336" y="72" fill="#f8fafc" font-size="22" font-weight="700">{total}</text>
    <text x="336" y="92" fill="#64748b" font-size="10.5">contributions</text>

    <rect x="446" y="42" width="112" height="66" rx="9" fill="#0d1421" stroke="#182334"/>
    <text x="458" y="72" fill="#7dd3fc" font-size="22" font-weight="700">{metrics['active_days']}</text>
    <text x="458" y="92" fill="#64748b" font-size="10.5">active days</text>

    <rect x="324" y="118" width="112" height="66" rx="9" fill="#0d1421" stroke="#182334"/>
    <text x="336" y="148" fill="#38bdf8" font-size="22" font-weight="700">{metrics['current_streak']}d</text>
    <text x="336" y="168" fill="#64748b" font-size="10.5">current streak</text>

    <rect x="446" y="118" width="112" height="66" rx="9" fill="#0d1421" stroke="#182334"/>
    <text x="458" y="148" fill="#cbd5e1" font-size="22" font-weight="700">{metrics['longest_streak']}d</text>
    <text x="458" y="168" fill="#64748b" font-size="10.5">longest streak</text>
  </g>

  <!-- Panel 3: 30-Day Velocity Curve (Slower One-Shot Draw) -->
  <rect x="592.5" y="0.5" width="307" height="201" rx="14" fill="url(#tBg)" stroke="#1b2535"/>
  <g font-family="-apple-system, BlinkMacSystemFont, 'SF Pro Text', 'Segoe UI', Helvetica, Arial, sans-serif">
    <text x="612" y="27" fill="#64748b" font-size="10.5" font-weight="600" letter-spacing="1.2">VELOCITY · 30D</text>
    <text x="876" y="27" text-anchor="end" fill="#64748b" font-family="ui-monospace, monospace" font-size="10.5">peak {max30}/d</text>

    <line x1="604" y1="86" x2="874" y2="86" stroke="#151f2e" stroke-dasharray="3 3"/>
    <line x1="604" y1="127" x2="874" y2="127" stroke="#151f2e" stroke-dasharray="3 3"/>
    <line x1="604" y1="168" x2="874" y2="168" stroke="#1b2535"/>

    <polygon points="{area}" fill="url(#sparkFill)" opacity="0">
      <animate attributeName="opacity" from="0" to="1" dur="1.3s" begin="0.8s" fill="freeze" repeatCount="1"/>
    </polygon>
    <polyline points="{poly}" fill="none" stroke="#38bdf8" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"
              stroke-dasharray="{path_len:.1f}" stroke-dashoffset="{path_len:.1f}">
      <animate attributeName="stroke-dashoffset" from="{path_len:.1f}" to="0" dur="2.3s" begin="0.45s"
               fill="freeze" repeatCount="1" calcMode="spline" keySplines="0.22 1 0.36 1" keyTimes="0;1"/>
    </polyline>
    <circle cx="{pts[-1][0]:.1f}" cy="{pts[-1][1]:.1f}" r="3.4" fill="#e0f2fe" opacity="0">
      <animate attributeName="opacity" from="0" to="1" dur="0.4s" begin="2.6s" fill="freeze" repeatCount="1"/>
    </circle>

    <text x="604" y="186" fill="#64748b" font-family="ui-monospace, monospace" font-size="10">{escape(fmt_date(last30[0]['date']))}</text>
    <text x="874" y="186" text-anchor="end" fill="#64748b" font-family="ui-monospace, monospace" font-size="10">{escape(fmt_date(last30[-1]['date']))}</text>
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
