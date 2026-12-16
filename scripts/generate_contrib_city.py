#!/usr/bin/env python3
"""Generate an isometric 3D Contribution City SVG from GitHub GraphQL activity."""

import datetime
import hashlib
import json
import math
import os
import sys
import urllib.request

QUERY = """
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


def fetch_contributions(username: str, token: str) -> dict:
    payload = json.dumps({"query": QUERY, "variables": {"login": username}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "contribution-city-generator",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if "errors" in data:
        raise RuntimeError(f"GitHub GraphQL error: {data['errors']}")
    return data["data"]["user"]["contributionsCollection"]["contributionCalendar"]


def render_city_svg(username: str, calendar: dict) -> str:
    weeks = calendar.get("weeks", [])
    days = [d for w in weeks for d in w.get("contributionDays", [])]
    total_contribs = calendar.get("totalContributions", sum(d["contributionCount"] for d in days))
    active_days = sum(1 for d in days if d["contributionCount"] > 0)
    max_count = max((d["contributionCount"] for d in days), default=0)
    busiest = max(days, key=lambda d: d["contributionCount"], default={"date": "", "contributionCount": 0})

    busiest_label = "None yet"
    if busiest["contributionCount"] > 0 and busiest["date"]:
        dt = datetime.date.fromisoformat(busiest["date"])
        busiest_label = f"{dt.strftime('%b %d')} ({busiest['contributionCount']})"

    W, H = 1000, 480
    tw, th = 7.4, 3.85
    origin_x, origin_y = 148.0, 224.0
    num_w = max(len(weeks), 1)

    def iso(col: float, row: float):
        x = origin_x + col * (tw * 1.88) - row * (tw * 1.48)
        y = origin_y + col * (th * 0.62) + row * (th * 1.82)
        return x, y

    # Starry night sky
    stars = []
    for i in range(60):
        h = int(hashlib.md5(f"{username}-star-{i}".encode()).hexdigest()[:8], 16)
        sx = 32 + (h % 936)
        sy = 92 + ((h >> 10) % 190)
        sr = 0.7 + ((h >> 20) % 10) * 0.11
        op = 0.25 + ((h >> 24) % 55) / 100.0
        cls = f' class="twinkle-{(i % 3) + 1}"' if i % 4 == 0 else ""
        stars.append(f'<circle{cls} cx="{sx}" cy="{sy}" r="{sr:.2f}" fill="#BAE6FD" fill-opacity="{op:.2f}"/>')

    # Isometric ground slab
    p00 = iso(-0.8, -0.8)
    p10 = iso(num_w + 0.1, -0.8)
    p11 = iso(num_w + 0.1, 6.8)
    p01 = iso(-0.8, 6.8)
    slab_d = 10.0
    plate_top = f"{p00[0]:.1f},{p00[1]:.1f} {p10[0]:.1f},{p10[1]:.1f} {p11[0]:.1f},{p11[1]:.1f} {p01[0]:.1f},{p01[1]:.1f}"
    plate_left = f"{p00[0]:.1f},{p00[1]:.1f} {p01[0]:.1f},{p01[1]:.1f} {p01[0]:.1f},{p01[1]+slab_d:.1f} {p00[0]:.1f},{p00[1]+slab_d:.1f}"
    plate_front = f"{p01[0]:.1f},{p01[1]:.1f} {p11[0]:.1f},{p11[1]:.1f} {p11[0]:.1f},{p11[1]+slab_d:.1f} {p01[0]:.1f},{p01[1]+slab_d:.1f}"

    street_lines = []
    for r in range(8):
        a, b = iso(-0.5, r - 0.5), iso(num_w - 0.5, r - 0.5)
        street_lines.append(f'<line x1="{a[0]:.1f}" y1="{a[1]:.1f}" x2="{b[0]:.1f}" y2="{b[1]:.1f}" stroke="#1E293B" stroke-width="0.6" stroke-opacity="0.7"/>')
    for c in range(0, num_w + 1, 2):
        a, b = iso(c - 0.5, -0.5), iso(c - 0.5, 6.5)
        street_lines.append(f'<line x1="{a[0]:.1f}" y1="{a[1]:.1f}" x2="{b[0]:.1f}" y2="{b[1]:.1f}" stroke="#1E293B" stroke-width="0.6" stroke-opacity="0.7"/>')

    # Painter's algorithm sort (back-to-front by screen Y)
    cells = []
    for col, w in enumerate(weeks):
        for d in w.get("contributionDays", []):
            row = d.get("weekday", 0)
            cnt = d.get("contributionCount", 0)
            cx, cy = iso(col, row)
            cells.append((cy, col, row, cnt, d.get("date", ""), cx, cy))
    cells.sort(key=lambda item: item[0])

    dx_c, dy_c = tw * 0.78, th * 0.26
    dx_r, dy_r = -tw * 0.62, th * 0.76
    buildings = []

    for _, col, row, cnt, date_str, cx, cy in cells:
        if cnt <= 0:
            continue

        norm = (math.log1p(cnt) / math.log1p(max_count)) if max_count > 0 else 0.0
        bh = 10.0 + norm * 124.0

        if norm < 0.28:
            roof_c, left_c, right_c, win_c = "#1D4ED8", "#111C38", "#172554", "#60A5FA"
        elif norm < 0.55:
            roof_c, left_c, right_c, win_c = "#2563EB", "#132247", "#1E3A8A", "#93C5FD"
        elif norm < 0.80:
            roof_c, left_c, right_c, win_c = "#0EA5E9", "#152B52", "#1E40AF", "#BAE6FD"
        else:
            roof_c, left_c, right_c, win_c = "#22D3EE", "#16325C", "#1D4ED8", "#E0F2FE"

        bx, by = cx - dx_c - dx_r, cy - dy_c - dy_r
        rx, ry = cx + dx_c - dx_r, cy + dy_c - dy_r
        fx, fy = cx + dx_c + dx_r, cy + dy_c + dy_r
        lx, ly = cx - dx_c + dx_r, cy - dy_c + dy_r

        poly_left = f"{lx:.1f},{ly-bh:.1f} {fx:.1f},{fy-bh:.1f} {fx:.1f},{fy:.1f} {lx:.1f},{ly:.1f}"
        poly_right = f"{fx:.1f},{fy-bh:.1f} {rx:.1f},{ry-bh:.1f} {rx:.1f},{ry:.1f} {fx:.1f},{fy:.1f}"
        poly_roof = f"{bx:.1f},{by-bh:.1f} {rx:.1f},{ry-bh:.1f} {fx:.1f},{fy-bh:.1f} {lx:.1f},{ly-bh:.1f}"

        # Batch lit windows into compact SVG paths per building
        win_l, win_r = [], []
        floors = int((bh - 8) // 7.5)
        seed = int(hashlib.md5(f"{date_str}-{cnt}".encode()).hexdigest()[:8], 16)
        for fl in range(floors):
            z = bh - 6.0 - fl * 7.5
            for s_idx, u in enumerate((0.28, 0.68)):
                if (seed >> ((fl * 4 + s_idx) % 28)) & 1:
                    wx = lx + (fx - lx) * u - 1.1
                    wy = (ly + (fy - ly) * u) - z - 1.2
                    win_l.append(f"M{wx:.1f} {wy:.1f}h2.2v2.4h-2.2z")
            for s_idx, u in enumerate((0.30, 0.70)):
                if (seed >> ((fl * 4 + s_idx + 2) % 28)) & 1:
                    wx = fx + (rx - fx) * u - 1.0
                    wy = (fy + (ry - fy) * u) - z - 1.2
                    win_r.append(f"M{wx:.1f} {wy:.1f}h2.0v2.4h-2.0z")

        w_svg = ""
        if win_l:
            w_svg += f'<path d="{"".join(win_l)}" fill="{win_c}" fill-opacity="0.88"/>'
        if win_r:
            w_svg += f'<path d="{"".join(win_r)}" fill="{win_c}" fill-opacity="0.72"/>'

        buildings.append(
            f'<g>'
            f'<polygon points="{poly_left}" fill="{left_c}" stroke="#090D16" stroke-width="0.45"/>'
            f'<polygon points="{poly_right}" fill="{right_c}" stroke="#090D16" stroke-width="0.45"/>'
            f'<polygon points="{poly_roof}" fill="{roof_c}" stroke="#67E8F9" stroke-opacity="0.35" stroke-width="0.5"/>'
            f'{w_svg}'
            f'</g>'
        )

    return f'''<svg width="{W}" height="{H}" viewBox="0 0 {W} {H}" fill="none" xmlns="http://www.w3.org/2000/svg">
  <defs>
    <linearGradient id="skyBg" x1="0" y1="0" x2="0" y2="{H}" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#050811"/>
      <stop offset="55%" stop-color="#070C18"/>
      <stop offset="100%" stop-color="#090F1E"/>
    </linearGradient>
    <radialGradient id="cityGlow" cx="50%" cy="62%" r="48%">
      <stop offset="0%" stop-color="#0EA5E9" stop-opacity="0.16"/>
      <stop offset="60%" stop-color="#1D4ED8" stop-opacity="0.06"/>
      <stop offset="100%" stop-color="#050811" stop-opacity="0"/>
    </radialGradient>
    <pattern id="bgGrid" width="32" height="32" patternUnits="userSpaceOnUse">
      <path d="M 32 0 L 0 0 0 32" fill="none" stroke="#1E293B" stroke-width="0.55" stroke-opacity="0.32"/>
    </pattern>
    <linearGradient id="topRule" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#22D3EE"/>
      <stop offset="40%" stop-color="#0EA5E9" stop-opacity="0.55"/>
      <stop offset="100%" stop-color="#1E293B" stop-opacity="0.25"/>
    </linearGradient>
    <clipPath id="cardClip">
      <rect x="0.5" y="0.5" width="{W-1}" height="{H-1}" rx="16"/>
    </clipPath>
  </defs>

  <style>
    @keyframes twinkle {{
      0%, 100% {{ opacity: 0.2; }}
      50% {{ opacity: 0.95; }}
    }}
    .twinkle-1 {{ animation: twinkle 3.6s ease-in-out infinite; }}
    .twinkle-2 {{ animation: twinkle 4.8s ease-in-out infinite 1.1s; }}
    .twinkle-3 {{ animation: twinkle 5.4s ease-in-out infinite 2.2s; }}
  </style>

  <g clip-path="url(#cardClip)">
    <rect width="{W}" height="{H}" fill="url(#skyBg)"/>
    <rect width="{W}" height="{H}" fill="url(#bgGrid)"/>
    <ellipse cx="500" cy="310" rx="440" ry="170" fill="url(#cityGlow)"/>

    {''.join(stars)}

    <text x="28" y="42" fill="#F8FAFC" font-family="'JetBrains Mono', Consolas, monospace" font-size="20" font-weight="700" letter-spacing="0.4">contribution-city</text>
    <text x="972" y="40" text-anchor="end" fill="#64748B" font-family="'JetBrains Mono', Consolas, monospace" font-size="11.5">@{username}</text>
    <line x1="28" y1="54" x2="972" y2="54" stroke="url(#topRule)" stroke-width="1.2"/>
    <text x="28" y="78" fill="#64748B" font-family="'JetBrains Mono', Consolas, monospace" font-size="12.5"><tspan fill="#22D3EE">$</tspan> contrib-city --last 365d <tspan fill="#475569"># one building per day</tspan></text>

    <text x="968" y="124" text-anchor="end" font-family="'JetBrains Mono', Consolas, monospace" font-size="13.5">
      <tspan fill="#22D3EE" font-weight="700">{total_contribs:,}</tspan>
      <tspan fill="#94A3B8"> contributions · last 365d</tspan>
    </text>
    <text x="968" y="148" text-anchor="end" font-family="'JetBrains Mono', Consolas, monospace" font-size="12.5">
      <tspan fill="#64748B">busiest day </tspan>
      <tspan fill="#E2E8F0" font-weight="600">{busiest_label}</tspan>
    </text>
    <text x="968" y="170" text-anchor="end" font-family="'JetBrains Mono', Consolas, monospace" font-size="12">
      <tspan fill="#94A3B8">{active_days} active days</tspan>
    </text>

    <polygon points="{plate_left}" fill="#0A1020"/>
    <polygon points="{plate_front}" fill="#0F172A"/>
    <polygon points="{plate_top}" fill="#111827" stroke="#1E293B" stroke-width="0.9"/>
    {''.join(street_lines)}

    {''.join(buildings)}

    <g transform="translate(28, 444)">
      <rect x="0" y="0" width="11" height="11" rx="2" fill="#172554"/>
      <rect x="16" y="0" width="11" height="11" rx="2" fill="#1D4ED8"/>
      <rect x="32" y="0" width="11" height="11" rx="2" fill="#0EA5E9"/>
      <rect x="48" y="0" width="11" height="11" rx="2" fill="#22D3EE"/>
      <text x="68" y="9.5" fill="#64748B" font-family="'JetBrains Mono', Consolas, monospace" font-size="11.5">skyscraper</text>
    </g>
    <text x="972" y="453.5" text-anchor="end" fill="#475569" font-family="'JetBrains Mono', Consolas, monospace" font-size="10.5">auto-updated via GitHub Actions</text>
  </g>

  <rect x="0.75" y="0.75" width="{W-1.5}" height="{H-1.5}" rx="16" stroke="#1E293B" stroke-width="1.2"/>
</svg>
'''


def main():
    username = os.environ.get("GH_USERNAME", "Shubham-Gotawade")
    token = os.environ.get("GITHUB_TOKEN")
    out_path = sys.argv[1] if len(sys.argv) > 1 else "dist/contribution-city.svg"
    if not token:
        raise SystemExit("GITHUB_TOKEN environment variable is required.")

    calendar = fetch_contributions(username, token)
    svg = render_city_svg(username, calendar)
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(svg)
    print(f"Generated {out_path} ({len(svg)} bytes) for @{username}")


if __name__ == "__main__":
    main()
