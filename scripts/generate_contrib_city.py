#!/usr/bin/env python3
"""Generate ~/contribution-city isometric 3D skyline SVG (rises once and stays)."""

import datetime
import hashlib
import html
import json
import math
import os
import sys
import urllib.request

USER_QUERY = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            weekday
            contributionCount
          }
        }
      }
    }
  }
}
"""

VIEWER_QUERY = """
query {
  viewer {
    login
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            weekday
            contributionCount
          }
        }
      }
    }
  }
}
"""


def run_graphql(query: str, token: str, variables: dict | None = None) -> dict:
    body = {"query": query}
    if variables:
        body["variables"] = variables
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": f"bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "contribution-city-generator",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_calendar(username: str, token: str) -> dict:
    data = run_graphql(USER_QUERY, token, {"login": username})
    if "errors" in data:
        raise RuntimeError(f"GitHub GraphQL error: {data['errors']}")
    cal = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]

    # Fallback to viewer query if owner token can see activity hidden from public user()
    if cal.get("totalContributions", 0) == 0:
        try:
            vdata = run_graphql(VIEWER_QUERY, token)
            viewer = vdata.get("data", {}).get("viewer") or {}
            if viewer.get("login", "").lower() == username.lower():
                vcal = viewer["contributionsCollection"]["contributionCalendar"]
                if vcal.get("totalContributions", 0) > 0:
                    return vcal
        except Exception:
            pass
    return cal


def render_city_svg(username: str, calendar: dict) -> str:
    weeks = calendar.get("weeks", [])
    days = [d for w in weeks for d in w.get("contributionDays", [])]
    total_contribs = calendar.get("totalContributions", sum(d["contributionCount"] for d in days))
    active_days = sum(1 for d in days if d["contributionCount"] > 0)
    max_count = max((d["contributionCount"] for d in days), default=0)
    busiest = max(days, key=lambda d: d["contributionCount"], default={"date": "", "contributionCount": 0})

    busiest_date_str = "—"
    busiest_cnt_str = "0"
    if busiest["contributionCount"] > 0 and busiest["date"]:
        dt = datetime.date.fromisoformat(busiest["date"])
        busiest_date_str = f"{dt.strftime('%b')} {dt.day}"
        busiest_cnt_str = str(busiest["contributionCount"])

    W, H = 1000, 430
    FONT_MONO = "'JetBrains Mono', 'SFMono-Regular', Consolas, 'Liberation Mono', Menlo, monospace"
    num_w = max(len(weeks), 52)

    origin_x, origin_y = 176.0, 246.0
    dx_c, dy_c = 13.4, 2.05
    dx_r, dy_r = -9.4, 7.65

    def iso(col: float, row: float):
        return origin_x + col * dx_c + row * dx_r, origin_y + col * dy_c + row * dy_r

    p00 = iso(-0.85, -0.85)
    p10 = iso(num_w - 0.15, -0.85)
    p11 = iso(num_w - 0.15, 6.85)
    p01 = iso(-0.85, 6.85)
    slab_d = 8.0

    plate_top = f"{p00[0]:.1f},{p00[1]:.1f} {p10[0]:.1f},{p10[1]:.1f} {p11[0]:.1f},{p11[1]:.1f} {p01[0]:.1f},{p01[1]:.1f}"
    plate_left = f"{p00[0]:.1f},{p00[1]:.1f} {p01[0]:.1f},{p01[1]:.1f} {p01[0]:.1f},{p01[1]+slab_d:.1f} {p00[0]:.1f},{p00[1]+slab_d:.1f}"
    plate_front = f"{p01[0]:.1f},{p01[1]:.1f} {p11[0]:.1f},{p11[1]:.1f} {p11[0]:.1f},{p11[1]+slab_d:.1f} {p01[0]:.1f},{p01[1]+slab_d:.1f}"

    slab_grid = []
    for r in range(8):
        a, b = iso(-0.5, r - 0.5), iso(num_w - 0.5, r - 0.5)
        slab_grid.append(f'<line x1="{a[0]:.1f}" y1="{a[1]:.1f}" x2="{b[0]:.1f}" y2="{b[1]:.1f}" stroke="#1F2937" stroke-width="0.55" stroke-opacity="0.7"/>')
    for c in range(0, num_w + 1):
        a, b = iso(c - 0.5, -0.5), iso(c - 0.5, 6.5)
        slab_grid.append(f'<line x1="{a[0]:.1f}" y1="{a[1]:.1f}" x2="{b[0]:.1f}" y2="{b[1]:.1f}" stroke="#1F2937" stroke-width="0.5" stroke-opacity="0.55"/>')

    stars = []
    for i in range(44):
        h = int(hashlib.md5(f"{username}-city-star-{i}".encode()).hexdigest()[:8], 16)
        sx = 480 + (h % 485)
        sy = 58 + ((h >> 10) % 135)
        if math.hypot(sx - 940, sy - 102) < 34:
            continue
        sr = 0.65 + ((h >> 20) % 7) * 0.11
        op = 0.25 + ((h >> 24) % 58) / 100.0
        stars.append(f'<circle cx="{sx}" cy="{sy}" r="{sr:.2f}" fill="#E2E8F0" fill-opacity="{op:.2f}"/>')

    cells = []
    for col, w in enumerate(weeks):
        for d in w.get("contributionDays", []):
            row = d.get("weekday", 0)
            cnt = d.get("contributionCount", 0)
            cx, cy = iso(col, row)
            cells.append((cy, col, row, cnt, d.get("date", ""), cx, cy))
    cells.sort(key=lambda item: item[0])

    hc_x, hc_y = dx_c * 0.48, dy_c * 0.48
    hr_x, hr_y = dx_r * 0.48, dy_r * 0.48
    buildings = []

    for _, col, row, cnt, date_str, cx, cy in cells:
        if cnt <= 0:
            continue

        norm = (math.log1p(cnt) / math.log1p(max_count)) if max_count > 0 else 0.0
        bh = 13.0 + (norm ** 1.15) * 90.0

        if norm < 0.25:
            roof_c, left_c, right_c, win_c = "#1D4ED8", "#0C1830", "#122447", "#60A5FA"
        elif norm < 0.52:
            roof_c, left_c, right_c, win_c = "#2563EB", "#0E1E3D", "#152E5E", "#93C5FD"
        elif norm < 0.78:
            roof_c, left_c, right_c, win_c = "#0EA5E9", "#0F244A", "#18376E", "#BAE6FD"
        else:
            roof_c, left_c, right_c, win_c = "#22D3EE", "#112A54", "#1C407D", "#E0F2FE"

        bx, by = cx - hc_x - hr_x, cy - hc_y - hr_y
        rx, ry = cx + hc_x - hr_x, cy + hc_y - hr_y
        fx, fy = cx + hc_x + hr_x, cy + hc_y + hr_y
        lx, ly = cx - hc_x + hr_x, cy - hc_y + hr_y

        poly_left = f"{lx:.1f},{ly-bh:.1f} {fx:.1f},{fy-bh:.1f} {fx:.1f},{fy:.1f} {lx:.1f},{ly:.1f}"
        poly_right = f"{fx:.1f},{fy-bh:.1f} {rx:.1f},{ry-bh:.1f} {rx:.1f},{ry:.1f} {fx:.1f},{fy:.1f}"
        poly_roof = f"{bx:.1f},{by-bh:.1f} {rx:.1f},{ry-bh:.1f} {fx:.1f},{fy-bh:.1f} {lx:.1f},{ly-bh:.1f}"

        win_l, win_r = [], []
        floors = max(1, int((bh - 6.0) // 6.2))
        seed = int(hashlib.md5(f"{date_str}-{cnt}".encode()).hexdigest()[:12], 16)
        for fl in range(floors):
            z = bh - 5.2 - fl * 6.2
            if z < 2.8:
                break
            for s_idx, u in enumerate((0.26, 0.68)):
                if ((seed >> ((fl * 5 + s_idx) % 42)) & 3) != 0:
                    wx = lx + (fx - lx) * u - 1.3
                    wy = (ly + (fy - ly) * u) - z - 1.0
                    win_l.append(f"M{wx:.1f} {wy:.1f}h2.7v2.0h-2.7z")
            for s_idx, u in enumerate((0.28, 0.68)):
                if ((seed >> ((fl * 5 + s_idx + 2) % 42)) & 3) != 0:
                    wx = fx + (rx - fx) * u - 1.1
                    wy = (fy + (ry - fy) * u) - z - 1.0
                    win_r.append(f"M{wx:.1f} {wy:.1f}h2.2v2.0h-2.2z")

        w_svg = ""
        if win_l:
            w_svg += f'<path d="{"".join(win_l)}" fill="{win_c}" fill-opacity="0.93"/>'
        if win_r:
            w_svg += f'<path d="{"".join(win_r)}" fill="{win_c}" fill-opacity="0.65"/>'

        delay = 0.10 + (col / max(num_w, 1)) * 1.40 + row * 0.035
        buildings.append(
            f'<g style="transform-origin: {cx:.1f}px {fy:.1f}px; '
            f'animation: riseOnce 0.85s cubic-bezier(0.22, 1, 0.36, 1) {delay:.2f}s 1 both;">'
            f'<polygon points="{poly_left}" fill="{left_c}" stroke="#050811" stroke-width="0.32"/>'
            f'<polygon points="{poly_right}" fill="{right_c}" stroke="#050811" stroke-width="0.32"/>'
            f'<polygon points="{poly_roof}" fill="{roof_c}" stroke="#67E8F9" stroke-opacity="0.35" stroke-width="0.4"/>'
            f'{w_svg}'
            f'</g>'
        )

    crescent_path = "M 947 93.5 A 12.5 12.5 0 1 0 950.5 111.5 A 9.6 9.6 0 1 1 947 93.5 Z"

    return f'''<svg width="{W}" height="{H}" viewBox="0 0 {W} {H}" fill="none" xmlns="http://www.w3.org/2000/svg">
  <defs>
    <linearGradient id="bgSky" x1="0" y1="0" x2="0" y2="{H}" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#040710"/>
      <stop offset="55%" stop-color="#060A16"/>
      <stop offset="100%" stop-color="#040711"/>
    </linearGradient>
    <radialGradient id="moonHalo" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#F1F5F9" stop-opacity="0.30"/>
      <stop offset="45%" stop-color="#94A3B8" stop-opacity="0.11"/>
      <stop offset="100%" stop-color="#040710" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="cityUnderGlow" cx="50%" cy="68%" r="46%">
      <stop offset="0%" stop-color="#0EA5E9" stop-opacity="0.10"/>
      <stop offset="65%" stop-color="#1D4ED8" stop-opacity="0.04"/>
      <stop offset="100%" stop-color="#040710" stop-opacity="0"/>
    </radialGradient>
    <pattern id="bgGrid" width="32" height="32" patternUnits="userSpaceOnUse">
      <path d="M 32 0 L 0 0 0 32" fill="none" stroke="#172033" stroke-width="0.55" stroke-opacity="0.42"/>
    </pattern>
    <clipPath id="cardClip">
      <rect x="0.5" y="0.5" width="{W-1}" height="{H-1}" rx="12"/>
    </clipPath>
  </defs>

  <style>
    @keyframes riseOnce {{
      0% {{ opacity: 0; transform: scaleY(0.01); }}
      18% {{ opacity: 1; }}
      100% {{ opacity: 1; transform: scaleY(1); }}
    }}
  </style>

  <g clip-path="url(#cardClip)">
    <rect width="{W}" height="{H}" fill="url(#bgSky)"/>
    <rect width="{W}" height="{H}" fill="url(#bgGrid)"/>
    <ellipse cx="480" cy="316" rx="440" ry="130" fill="url(#cityUnderGlow)"/>

    {''.join(stars)}

    <circle cx="941" cy="103" r="38" fill="url(#moonHalo)"/>
    <path d="{crescent_path}" fill="#F8FAFC"/>

    <text x="24" y="40" font-family="{FONT_MONO}" font-size="22" font-weight="700" letter-spacing="0.2">
      <tspan fill="#22D3EE">~/</tspan><tspan fill="#F8FAFC">contribution-city</tspan>
    </text>
    <text x="974" y="40" text-anchor="end" fill="#4B5563" font-family="{FONT_MONO}" font-size="12.5" letter-spacing="1">// 03</text>

    <line x1="24" y1="51" x2="974" y2="51" stroke="#164E63" stroke-width="1"/>
    <line x1="24" y1="51" x2="132" y2="51" stroke="#22D3EE" stroke-width="2.4"/>

    <text x="24" y="85" font-family="{FONT_MONO}" font-size="13.5">
      <tspan fill="#4ADE80" font-weight="700">$</tspan>
      <tspan fill="#94A3B8"> render-city --last 365d </tspan>
      <tspan fill="#475569"># one building per day</tspan>
    </text>

    <text x="974" y="176" text-anchor="end" font-family="{FONT_MONO}" font-size="13.5">
      <tspan fill="#38BDF8" font-weight="700">{total_contribs:,}</tspan>
      <tspan fill="#94A3B8"> contributions · last 365 days</tspan>
    </text>
    <text x="974" y="198" text-anchor="end" font-family="{FONT_MONO}" font-size="13">
      <tspan fill="#64748B">busiest day </tspan>
      <tspan fill="#F8FAFC" font-weight="700">{html.escape(busiest_date_str)}</tspan>
      <tspan fill="#94A3B8"> · {busiest_cnt_str}</tspan>
    </text>
    <text x="974" y="219" text-anchor="end" fill="#94A3B8" font-family="{FONT_MONO}" font-size="13">{active_days} active days</text>

    <polygon points="{plate_left}" fill="#0D121D"/>
    <polygon points="{plate_front}" fill="#141B29"/>
    <polygon points="{plate_top}" fill="#171E2C" stroke="#1E293B" stroke-width="0.8"/>
    {''.join(slab_grid)}

    {''.join(buildings)}

    <g transform="translate(24, 396)">
      <text x="0" y="9.5" fill="#64748B" font-family="{FONT_MONO}" font-size="11.5">quiet</text>
      <rect x="48" y="0" width="10" height="10" rx="1.5" fill="#171E2C"/>
      <rect x="61" y="0" width="10" height="10" rx="1.5" fill="#1E3A8A"/>
      <rect x="74" y="0" width="10" height="10" rx="1.5" fill="#2563EB"/>
      <rect x="87" y="0" width="10" height="10" rx="1.5" fill="#0EA5E9"/>
      <rect x="100" y="0" width="10" height="10" rx="1.5" fill="#22D3EE"/>
      <text x="118" y="9.5" fill="#64748B" font-family="{FONT_MONO}" font-size="11.5">skyscraper</text>
    </g>
  </g>

  <rect x="0.6" y="0.6" width="{W-1.2}" height="{H-1.2}" rx="12" stroke="#1E293B" stroke-width="1"/>
</svg>
'''


def main():
    username = os.environ.get("GH_USERNAME", "Shubham-Gotawade")
    token = os.environ.get("GITHUB_TOKEN")
    out_path = sys.argv[1] if len(sys.argv) > 1 else "dist/contribution-city.svg"
    if not token:
        raise SystemExit("GITHUB_TOKEN environment variable is required.")

    calendar = fetch_calendar(username, token)
    svg = render_city_svg(username, calendar)
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(svg)
    print(f"Generated {out_path} ({len(svg)} bytes) — {calendar['totalContributions']} contributions for @{username}")


if __name__ == "__main__":
    main()
