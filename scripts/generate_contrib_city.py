#!/usr/bin/env python3
"""Generate an animated 2D-Blue-Grid to 3D-Contribution-City SVG with live Radar & Language Donut."""

import datetime
import hashlib
import html
import json
import math
import os
import sys
import urllib.request

QUERY = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      totalCommitContributions
      restrictedContributionsCount
      totalIssueContributions
      totalPullRequestContributions
      totalPullRequestReviewContributions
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
    repositories(first: 50, ownerAffiliations: OWNER, orderBy: {field: UPDATED_AT, direction: DESC}) {
      totalCount
      nodes {
        isFork
        stargazerCount
        forkCount
        languages(first: 6, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node {
              name
              color
            }
          }
        }
      }
    }
  }
}
"""

FALLBACK_COLORS = ["#38BDF8", "#2563EB", "#2DD4BF", "#FBBF24", "#818CF8", "#64748B"]


def fetch_profile_data(username: str, token: str) -> dict:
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
    return data["data"]["user"]


def compute_languages(repo_nodes: list) -> list:
    """Aggregate normalized per-repo language weights so forks don't drown out flagship repos."""
    scores = {}
    colors = {}
    for repo in repo_nodes:
        edges = repo.get("languages", {}).get("edges", [])
        total_bytes = sum(e.get("size", 0) for e in edges)
        if total_bytes <= 0:
            continue
        repo_weight = 1.0 if repo.get("isFork") else 2.2
        for edge in edges:
            name = edge["node"]["name"]
            col = edge["node"].get("color") or ""
            frac = edge["size"] / total_bytes
            scores[name] = scores.get(name, 0.0) + frac * repo_weight
            if col and name not in colors:
                colors[name] = col

    if not scores:
        return [("Verilog", 45, "#38BDF8"), ("C++", 35, "#2563EB"), ("Python", 20, "#FBBF24")]

    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    top = ranked[:5]
    rest_sum = sum(v for _, v in ranked[5:])
    out = []
    for idx, (name, val) in enumerate(top):
        col = colors.get(name) or FALLBACK_COLORS[idx % len(FALLBACK_COLORS)]
        out.append((name, val, col))
    if rest_sum > 0:
        out.append(("Other", rest_sum, "#475569"))
    return out


def render_svg(username: str, user_data: dict) -> str:
    cc = user_data["contributionsCollection"]
    cal = cc["contributionCalendar"]
    repos = user_data["repositories"]
    repo_nodes = repos.get("nodes", [])

    weeks = cal.get("weeks", [])
    days = [d for w in weeks for d in w.get("contributionDays", [])]
    total_contribs = cal.get("totalContributions", sum(d["contributionCount"] for d in days))
    active_days = sum(1 for d in days if d["contributionCount"] > 0)
    max_count = max((d["contributionCount"] for d in days), default=0)
    busiest = max(days, key=lambda d: d["contributionCount"], default={"date": "", "contributionCount": 0})

    stats = {
        "commits": cc.get("totalCommitContributions", 0) + cc.get("restrictedContributionsCount", 0),
        "issues": cc.get("totalIssueContributions", 0),
        "prs": cc.get("totalPullRequestContributions", 0),
        "reviews": cc.get("totalPullRequestReviewContributions", 0),
        "repos": repos.get("totalCount", len(repo_nodes)),
        "stars": sum(r.get("stargazerCount", 0) for r in repo_nodes),
        "forks": sum(r.get("forkCount", 0) for r in repo_nodes),
    }
    langs = compute_languages(repo_nodes)

    first_date = days[0]["date"] if days else ""
    last_date = days[-1]["date"] if days else ""
    date_range = f"{first_date} / {last_date}" if first_date and last_date else "Last 365 days"

    busiest_label = "—"
    if busiest["contributionCount"] > 0 and busiest["date"]:
        dt = datetime.date.fromisoformat(busiest["date"])
        busiest_label = f"{dt.strftime('%b %d')} ({busiest['contributionCount']})"

    W, H = 1000, 560
    num_w = max(len(weeks), 1)
    FONT_MONO = "'JetBrains Mono', 'SFMono-Regular', Consolas, Menlo, monospace"
    FONT_SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"

    def blue_level(cnt: int) -> int:
        if cnt <= 0 or max_count <= 0:
            return 0
        r = math.log1p(cnt) / math.log1p(max_count)
        if r < 0.25:
            return 1
        if r < 0.50:
            return 2
        if r < 0.78:
            return 3
        return 4

    BLUE_2D = ["#131B2E", "#172E6E", "#1D4ED8", "#0EA5E9", "#38BDF8"]
    BLUE_STROKE = ["#1E293B", "#1E40AF", "#3B82F6", "#38BDF8", "#BAE6FD"]

    # ---------------------------------------------------------
    # PHASE 1: DEFAULT 2D CONTRIBUTION GRID (ELECTRIC BLUE)
    # ---------------------------------------------------------
    cell, gap = 13.0, 3.2
    step = cell + gap
    grid_w = num_w * step - gap
    grid_h = 7 * step - gap
    gx0 = (W - grid_w) / 2.0 + 10.0
    gy0 = 198.0

    rects_2d, month_labels_2d = [], []
    seen_month, last_mx = None, -999.0
    for col, w in enumerate(weeks):
        wdays = w.get("contributionDays", [])
        if wdays:
            m_str = datetime.date.fromisoformat(wdays[0]["date"]).strftime("%b")
            mx = gx0 + col * step
            if m_str != seen_month and (mx - last_mx) >= 40.0:
                month_labels_2d.append(
                    f'<text x="{mx:.1f}" y="{gy0 - 11:.1f}" fill="#64748B" font-family="{FONT_MONO}" font-size="10">{m_str}</text>'
                )
                seen_month = m_str
                last_mx = mx
        for d in wdays:
            row, cnt = d["weekday"], d["contributionCount"]
            lvl = blue_level(cnt)
            rx, ry = gx0 + col * step, gy0 + row * step
            glow_attr = ' filter="url(#softGlow)"' if lvl == 4 else ""
            rects_2d.append(
                f'<rect x="{rx:.1f}" y="{ry:.1f}" width="{cell:.1f}" height="{cell:.1f}" rx="3" '
                f'fill="{BLUE_2D[lvl]}" stroke="{BLUE_STROKE[lvl]}" stroke-width="0.6" '
                f'stroke-opacity="{0.45 if lvl == 0 else 0.85}"{glow_attr}/>'
            )

    weekday_labels_2d = "".join(
        f'<text x="{gx0 - 10:.1f}" y="{gy0 + r * step + 10.0:.1f}" text-anchor="end" fill="#64748B" font-family="{FONT_MONO}" font-size="10">{lbl}</text>'
        for r, lbl in ((1, "Mon"), (3, "Wed"), (5, "Fri"))
    )

    legend_2d = f'''
      <g transform="translate({gx0 + grid_w - 156:.1f}, {gy0 + grid_h + 22:.1f})">
        <text x="0" y="9.5" fill="#64748B" font-family="{FONT_MONO}" font-size="10">Less</text>
        <rect x="34" y="0" width="11" height="11" rx="2.5" fill="{BLUE_2D[0]}" stroke="{BLUE_STROKE[0]}" stroke-width="0.6"/>
        <rect x="49" y="0" width="11" height="11" rx="2.5" fill="{BLUE_2D[1]}"/>
        <rect x="64" y="0" width="11" height="11" rx="2.5" fill="{BLUE_2D[2]}"/>
        <rect x="79" y="0" width="11" height="11" rx="2.5" fill="{BLUE_2D[3]}"/>
        <rect x="94" y="0" width="11" height="11" rx="2.5" fill="{BLUE_2D[4]}"/>
        <text x="113" y="9.5" fill="#64748B" font-family="{FONT_MONO}" font-size="10">More</text>
      </g>
    '''

    # ---------------------------------------------------------
    # PHASE 2 & 3: 3D ISOMETRIC CONTRIBUTION CITY
    # ---------------------------------------------------------
    origin_x, origin_y = 136.0, 154.0
    dx_c, dy_c = 13.0, 5.20
    dx_r, dy_r = -11.2, 5.60

    def iso(col: float, row: float):
        return origin_x + col * dx_c + row * dx_r, origin_y + col * dy_c + row * dy_r

    p00 = iso(-0.7, -0.7)
    p10 = iso(num_w - 0.3, -0.7)
    p11 = iso(num_w - 0.3, 6.7)
    p01 = iso(-0.7, 6.7)
    slab_d = 10.0

    plate_top = f"{p00[0]:.1f},{p00[1]:.1f} {p10[0]:.1f},{p10[1]:.1f} {p11[0]:.1f},{p11[1]:.1f} {p01[0]:.1f},{p01[1]:.1f}"
    plate_left = f"{p00[0]:.1f},{p00[1]:.1f} {p01[0]:.1f},{p01[1]:.1f} {p01[0]:.1f},{p01[1]+slab_d:.1f} {p00[0]:.1f},{p00[1]+slab_d:.1f}"
    plate_front = f"{p01[0]:.1f},{p01[1]:.1f} {p11[0]:.1f},{p11[1]:.1f} {p11[0]:.1f},{p11[1]+slab_d:.1f} {p01[0]:.1f},{p01[1]+slab_d:.1f}"

    grid_lines_3d = []
    for r in range(8):
        a, b = iso(-0.5, r - 0.5), iso(num_w - 0.5, r - 0.5)
        grid_lines_3d.append(f'<line x1="{a[0]:.1f}" y1="{a[1]:.1f}" x2="{b[0]:.1f}" y2="{b[1]:.1f}" stroke="#1E3A5F" stroke-width="0.65" stroke-opacity="0.72"/>')
    for c in range(0, num_w + 1):
        a, b = iso(c - 0.5, -0.5), iso(c - 0.5, 6.5)
        grid_lines_3d.append(f'<line x1="{a[0]:.1f}" y1="{a[1]:.1f}" x2="{b[0]:.1f}" y2="{b[1]:.1f}" stroke="#1E3A5F" stroke-width="0.55" stroke-opacity="0.6"/>')

    cells = []
    for col, w in enumerate(weeks):
        for d in w.get("contributionDays", []):
            row, cnt = d["weekday"], d["contributionCount"]
            cx, cy = iso(col, row)
            cells.append((cy, col, row, cnt, d["date"], cx, cy))
    cells.sort(key=lambda item: item[0])

    hc_x, hc_y = dx_c * 0.43, dy_c * 0.43
    hr_x, hr_y = dx_r * 0.43, dy_r * 0.43
    buildings_3d = []

    for _, col, row, cnt, date_str, cx, cy in cells:
        if cnt <= 0:
            continue
        lvl = blue_level(cnt)
        norm = (math.log1p(cnt) / math.log1p(max_count)) if max_count > 0 else 0.0
        bh = 12.0 + norm * 98.0

        if lvl == 1:
            roof_c, left_c, right_c, win_c = "#2563EB", "#132247", "#1D3B82", "#60A5FA"
        elif lvl == 2:
            roof_c, left_c, right_c, win_c = "#3B82F6", "#162B5C", "#1E40AF", "#93C5FD"
        elif lvl == 3:
            roof_c, left_c, right_c, win_c = "#0EA5E9", "#15325E", "#1D4ED8", "#BAE6FD"
        else:
            roof_c, left_c, right_c, win_c = "#38BDF8", "#163B6B", "#0284C7", "#E0F2FE"

        bx, by = cx - hc_x - hr_x, cy - hc_y - hr_y
        rx, ry = cx + hc_x - hr_x, cy + hc_y - hr_y
        fx, fy = cx + hc_x + hr_x, cy + hc_y + hr_y
        lx, ly = cx - hc_x + hr_x, cy - hc_y + hr_y

        poly_left = f"{lx:.1f},{ly-bh:.1f} {fx:.1f},{fy-bh:.1f} {fx:.1f},{fy:.1f} {lx:.1f},{ly:.1f}"
        poly_right = f"{fx:.1f},{fy-bh:.1f} {rx:.1f},{ry-bh:.1f} {rx:.1f},{ry:.1f} {fx:.1f},{fy:.1f}"
        poly_roof = f"{bx:.1f},{by-bh:.1f} {rx:.1f},{ry-bh:.1f} {fx:.1f},{fy-bh:.1f} {lx:.1f},{ly-bh:.1f}"

        win_l, win_r = [], []
        floors = int((bh - 8) // 7.5)
        seed = int(hashlib.md5(f"{date_str}-{cnt}".encode()).hexdigest()[:8], 16)
        for fl in range(floors):
            z = bh - 6.0 - fl * 7.5
            for s_idx, u in enumerate((0.28, 0.68)):
                if (seed >> ((fl * 4 + s_idx) % 28)) & 1:
                    wx = lx + (fx - lx) * u - 1.0
                    wy = (ly + (fy - ly) * u) - z - 1.1
                    win_l.append(f"M{wx:.1f} {wy:.1f}h2.0v2.2h-2.0z")
            for s_idx, u in enumerate((0.30, 0.70)):
                if (seed >> ((fl * 4 + s_idx + 2) % 28)) & 1:
                    wx = fx + (rx - fx) * u - 1.0
                    wy = (fy + (ry - fy) * u) - z - 1.1
                    win_r.append(f"M{wx:.1f} {wy:.1f}h2.0v2.2h-2.0z")

        w_svg = ""
        if win_l:
            w_svg += f'<path d="{"".join(win_l)}" fill="{win_c}" fill-opacity="0.9"/>'
        if win_r:
            w_svg += f'<path d="{"".join(win_r)}" fill="{win_c}" fill-opacity="0.72"/>'

        wave_idx = min(5, int((col / max(num_w, 1)) * 6))
        buildings_3d.append(
            f'<g class="bldg w{wave_idx}" style="transform-origin: {cx:.1f}px {fy:.1f}px;">'
            f'<polygon points="{poly_left}" fill="{left_c}" stroke="#070C18" stroke-width="0.45"/>'
            f'<polygon points="{poly_right}" fill="{right_c}" stroke="#070C18" stroke-width="0.45"/>'
            f'<polygon points="{poly_roof}" fill="{roof_c}" stroke="#BAE6FD" stroke-opacity="0.42" stroke-width="0.5"/>'
            f'{w_svg}'
            f'</g>'
        )

    # ---------------------------------------------------------
    # GOLDEN 5-AXIS RADAR CHART (Top-Right)
    # ---------------------------------------------------------
    rcx, rcy, rmax = 834.0, 186.0, 74.0
    axes = [
        ("Commit", stats["commits"]),
        ("Issue", stats["issues"]),
        ("PullReq", stats["prs"]),
        ("Review", stats["reviews"]),
        ("Repo", stats["repos"]),
    ]
    radar_rings = []
    for frac in (0.25, 0.50, 0.75, 1.0):
        r = rmax * frac
        pts = [
            f"{rcx + r * math.cos(-math.pi / 2 + k * 2 * math.pi / 5):.1f},{rcy + r * math.sin(-math.pi / 2 + k * 2 * math.pi / 5):.1f}"
            for k in range(5)
        ]
        radar_rings.append(f'<polygon points="{" ".join(pts)}" fill="none" stroke="#334155" stroke-width="0.85" stroke-dasharray="2.5 2.5"/>')

    radar_spokes, radar_labels, data_pts = [], [], []
    for k, (lbl, val) in enumerate(axes):
        ang = -math.pi / 2 + k * (2 * math.pi / 5)
        ex, ey = rcx + rmax * math.cos(ang), rcy + rmax * math.sin(ang)
        radar_spokes.append(f'<line x1="{rcx:.1f}" y1="{rcy:.1f}" x2="{ex:.1f}" y2="{ey:.1f}" stroke="#334155" stroke-width="0.75" stroke-dasharray="2.5 2.5"/>')

        norm_v = 0.14 if val <= 0 else min(1.0, 0.25 + (math.log10(max(val, 1)) / 3.0) * 0.75)
        px, py = rcx + rmax * norm_v * math.cos(ang), rcy + rmax * norm_v * math.sin(ang)
        data_pts.append((px, py))

        if k == 0:
            lx, ly, anchor = rcx, rcy - rmax - 24, "middle"
        elif k == 1:
            lx, ly, anchor = rcx + rmax + 14, rcy - 22, "start"
        elif k == 2:
            lx, ly, anchor = rcx + rmax * 0.70 + 8, rcy + rmax + 14, "start"
        elif k == 3:
            lx, ly, anchor = rcx - rmax * 0.70 - 8, rcy + rmax + 14, "end"
        else:
            lx, ly, anchor = rcx - rmax - 14, rcy - 22, "end"

        radar_labels.append(
            f'<text x="{lx:.1f}" y="{ly:.1f}" text-anchor="{anchor}" fill="#E2E8F0" font-family="{FONT_SANS}" font-size="11.5" font-weight="600">{lbl}</text>'
            f'<text x="{lx:.1f}" y="{ly+12.5:.1f}" text-anchor="{anchor}" fill="#94A3B8" font-family="{FONT_MONO}" font-size="9.5">{val}</text>'
        )

    radar_scale_ticks = "".join(
        f'<text x="{rcx + 5:.1f}" y="{rcy - rmax * frac + 3:.1f}" fill="#64748B" font-family="{FONT_MONO}" font-size="8.2">{txt}</text>'
        for frac, txt in ((0.25, "1"), (0.50, "10"), (0.75, "100"), (1.0, "1K"))
    )
    poly_radar = " ".join(f"{p[0]:.1f},{p[1]:.1f}" for p in data_pts)
    radar_dots = "".join(f'<circle cx="{p[0]:.1f}" cy="{p[1]:.1f}" r="3.2" fill="#FBBF24" stroke="#060A14" stroke-width="1"/>' for p in data_pts)

    # ---------------------------------------------------------
    # LANGUAGE DONUT CARD (Bottom-Left)
    # ---------------------------------------------------------
    dcx, dcy, dr_out, dr_in = 104.0, 412.0, 55.0, 31.0
    total_lang = sum(v for _, v, _ in langs) or 1.0
    donut_paths, lang_legend = [], []
    start_ang = -math.pi / 2

    for idx, (lname, lval, lcol) in enumerate(langs[:6]):
        frac = lval / total_lang
        sweep = frac * 2 * math.pi
        end_ang = start_ang + sweep
        if sweep > 0.02:
            large = 1 if sweep > math.pi else 0
            x1o, y1o = dcx + dr_out * math.cos(start_ang), dcy + dr_out * math.sin(start_ang)
            x2o, y2o = dcx + dr_out * math.cos(end_ang), dcy + dr_out * math.sin(end_ang)
            x1i, y1i = dcx + dr_in * math.cos(end_ang), dcy + dr_in * math.sin(end_ang)
            x2i, y2i = dcx + dr_in * math.cos(start_ang), dcy + dr_in * math.sin(start_ang)
            d_path = (
                f"M {x1o:.2f} {y1o:.2f} A {dr_out} {dr_out} 0 {large} 1 {x2o:.2f} {y2o:.2f} "
                f"L {x1i:.2f} {y1i:.2f} A {dr_in} {dr_in} 0 {large} 0 {x2i:.2f} {y2i:.2f} Z"
            )
            donut_paths.append(f'<path d="{d_path}" fill="{lcol}" stroke="#060A14" stroke-width="1.6"/>')
        start_ang = end_ang
        ly = 368 + idx * 19.5
        lang_legend.append(
            f'<rect x="180" y="{ly-8.5:.1f}" width="10" height="10" rx="2.5" fill="{lcol}"/>'
            f'<text x="197" y="{ly:.1f}" fill="#E2E8F0" font-family="{FONT_SANS}" font-size="11.5" font-weight="500">{html.escape(lname)}</text>'
            f'<text x="304" y="{ly:.1f}" text-anchor="end" fill="#64748B" font-family="{FONT_MONO}" font-size="10">{frac * 100.0:.0f}%</text>'
        )

    stars = []
    for i in range(65):
        h = int(hashlib.md5(f"{username}-sky-{i}".encode()).hexdigest()[:8], 16)
        sx = 28 + (h % 944)
        sy = 72 + ((h >> 10) % 240)
        sr = 0.65 + ((h >> 20) % 10) * 0.1
        op = 0.20 + ((h >> 24) % 50) / 100.0
        cls = f' class="twinkle-{(i % 3) + 1}"' if i % 4 == 0 else ""
        stars.append(f'<circle{cls} cx="{sx}" cy="{sy}" r="{sr:.2f}" fill="#BAE6FD" fill-opacity="{op:.2f}"/>')

    safe_user = html.escape(username)

    return f'''<svg width="{W}" height="{H}" viewBox="0 0 {W} {H}" fill="none" xmlns="http://www.w3.org/2000/svg">
  <defs>
    <linearGradient id="bgSky" x1="0" y1="0" x2="1000" y2="{H}" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#050812"/>
      <stop offset="50%" stop-color="#070C1A"/>
      <stop offset="100%" stop-color="#050914"/>
    </linearGradient>
    <radialGradient id="cityAura" cx="50%" cy="54%" r="48%">
      <stop offset="0%" stop-color="#0EA5E9" stop-opacity="0.16"/>
      <stop offset="55%" stop-color="#1D4ED8" stop-opacity="0.06"/>
      <stop offset="100%" stop-color="#050812" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="radarAura" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#FBBF24" stop-opacity="0.09"/>
      <stop offset="65%" stop-color="#F59E0B" stop-opacity="0.02"/>
      <stop offset="100%" stop-color="#050812" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="glassRim" x1="0" y1="0" x2="1000" y2="{H}" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.20"/>
      <stop offset="50%" stop-color="#38BDF8" stop-opacity="0.22"/>
      <stop offset="100%" stop-color="#FFFFFF" stop-opacity="0.07"/>
    </linearGradient>
    <linearGradient id="radarFill" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#FBBF24" stop-opacity="0.46"/>
      <stop offset="100%" stop-color="#F59E0B" stop-opacity="0.24"/>
    </linearGradient>
    <linearGradient id="topHairline" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#38BDF8"/>
      <stop offset="42%" stop-color="#2563EB" stop-opacity="0.5"/>
      <stop offset="100%" stop-color="#1E293B" stop-opacity="0.2"/>
    </linearGradient>
    <pattern id="microGrid" width="32" height="32" patternUnits="userSpaceOnUse">
      <path d="M 32 0 L 0 0 0 32" fill="none" stroke="#1E293B" stroke-width="0.5" stroke-opacity="0.30"/>
    </pattern>
    <filter id="softGlow" x="-40%" y="-40%" width="180%" height="180%">
      <feGaussianBlur stdDeviation="2.4" result="blur"/>
      <feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge>
    </filter>
    <clipPath id="frameClip"><rect x="0.5" y="0.5" width="{W-1}" height="{H-1}" rx="18"/></clipPath>
  </defs>

  <style>
    @keyframes twinkle {{ 0%, 100% {{ opacity: 0.18; }} 50% {{ opacity: 0.92; }} }}
    .twinkle-1 {{ animation: twinkle 3.8s ease-in-out infinite; }}
    .twinkle-2 {{ animation: twinkle 4.9s ease-in-out infinite 1.2s; }}
    .twinkle-3 {{ animation: twinkle 5.6s ease-in-out infinite 2.4s; }}

    @keyframes morph2D {{
      0%, 24% {{ opacity: 1; transform: translate(0px, 0px) rotate(0deg) skewX(0deg) scale(1, 1); }}
      36% {{ opacity: 0; transform: translate(-24px, 34px) rotate(18deg) skewX(-36deg) scale(0.92, 0.66); }}
      86% {{ opacity: 0; transform: translate(-24px, 34px) rotate(18deg) skewX(-36deg) scale(0.92, 0.66); }}
      95%, 100% {{ opacity: 1; transform: translate(0px, 0px) rotate(0deg) skewX(0deg) scale(1, 1); }}
    }}
    @keyframes morph3DBoard {{
      0%, 25% {{ opacity: 0; transform: scale(0.96); }}
      36%, 86% {{ opacity: 1; transform: scale(1); }}
      94%, 100% {{ opacity: 0; transform: scale(0.96); }}
    }}
    @keyframes morph3DHud {{
      0%, 34% {{ opacity: 0; transform: translateY(8px); }}
      44%, 84% {{ opacity: 1; transform: translateY(0px); }}
      92%, 100% {{ opacity: 0; transform: translateY(8px); }}
    }}
    @keyframes badge2D {{
      0%, 28% {{ opacity: 1; }}
      34%, 88% {{ opacity: 0; }}
      94%, 100% {{ opacity: 1; }}
    }}
    @keyframes badge3D {{
      0%, 30% {{ opacity: 0; }}
      36%, 86% {{ opacity: 1; }}
      92%, 100% {{ opacity: 0; }}
    }}

    @keyframes riseW0 {{ 0%, 34% {{ opacity: 0; transform: scaleY(0.02); }} 43%, 82% {{ opacity: 1; transform: scaleY(1); }} 88%, 100% {{ opacity: 0; transform: scaleY(0.02); }} }}
    @keyframes riseW1 {{ 0%, 36% {{ opacity: 0; transform: scaleY(0.02); }} 45%, 83% {{ opacity: 1; transform: scaleY(1); }} 89%, 100% {{ opacity: 0; transform: scaleY(0.02); }} }}
    @keyframes riseW2 {{ 0%, 38% {{ opacity: 0; transform: scaleY(0.02); }} 47%, 83% {{ opacity: 1; transform: scaleY(1); }} 89%, 100% {{ opacity: 0; transform: scaleY(0.02); }} }}
    @keyframes riseW3 {{ 0%, 40% {{ opacity: 0; transform: scaleY(0.02); }} 49%, 84% {{ opacity: 1; transform: scaleY(1); }} 90%, 100% {{ opacity: 0; transform: scaleY(0.02); }} }}
    @keyframes riseW4 {{ 0%, 42% {{ opacity: 0; transform: scaleY(0.02); }} 51%, 84% {{ opacity: 1; transform: scaleY(1); }} 90%, 100% {{ opacity: 0; transform: scaleY(0.02); }} }}
    @keyframes riseW5 {{ 0%, 44% {{ opacity: 0; transform: scaleY(0.02); }} 53%, 85% {{ opacity: 1; transform: scaleY(1); }} 91%, 100% {{ opacity: 0; transform: scaleY(0.02); }} }}

    .scene-2d {{ transform-origin: 500px 265px; animation: morph2D 14s cubic-bezier(0.45, 0, 0.25, 1) infinite; }}
    .scene-3d-board {{ transform-origin: 500px 300px; animation: morph3DBoard 14s cubic-bezier(0.45, 0, 0.25, 1) infinite; }}
    .scene-3d-hud {{ animation: morph3DHud 14s ease-in-out infinite; }}
    .badge-2d {{ animation: badge2D 14s ease-in-out infinite; }}
    .badge-3d {{ animation: badge3D 14s ease-in-out infinite; }}
    .bldg.w0 {{ animation: riseW0 14s cubic-bezier(0.22, 1, 0.36, 1) infinite; }}
    .bldg.w1 {{ animation: riseW1 14s cubic-bezier(0.22, 1, 0.36, 1) infinite; }}
    .bldg.w2 {{ animation: riseW2 14s cubic-bezier(0.22, 1, 0.36, 1) infinite; }}
    .bldg.w3 {{ animation: riseW3 14s cubic-bezier(0.22, 1, 0.36, 1) infinite; }}
    .bldg.w4 {{ animation: riseW4 14s cubic-bezier(0.22, 1, 0.36, 1) infinite; }}
    .bldg.w5 {{ animation: riseW5 14s cubic-bezier(0.22, 1, 0.36, 1) infinite; }}
  </style>

  <g clip-path="url(#frameClip)">
    <rect width="{W}" height="{H}" fill="url(#bgSky)"/>
    <rect width="{W}" height="{H}" fill="url(#microGrid)"/>
    <ellipse cx="485" cy="305" rx="430" ry="185" fill="url(#cityAura)"/>
    {''.join(stars)}
    <line x1="36" y1="1.5" x2="964" y2="1.5" stroke="#FFFFFF" stroke-opacity="0.20" stroke-width="1"/>

    <text x="32" y="39" fill="#F8FAFC" font-family="{FONT_MONO}" font-size="16.5" font-weight="700" letter-spacing="0.4">contribution-city</text>
    <text x="218" y="38.5" fill="#475569" font-family="{FONT_MONO}" font-size="11.5">@{safe_user}</text>

    <g class="badge-2d">
      <rect x="366" y="21" width="128" height="24" rx="12" fill="#1D4ED8" fill-opacity="0.22" stroke="#38BDF8" stroke-opacity="0.45"/>
      <circle cx="381" cy="33" r="3" fill="#38BDF8"/>
      <text x="391" y="37" fill="#BAE6FD" font-family="{FONT_MONO}" font-size="9.5" font-weight="600" letter-spacing="0.9">2D BLUE GRID</text>
    </g>
    <g class="badge-3d">
      <rect x="366" y="21" width="144" height="24" rx="12" fill="#0EA5E9" fill-opacity="0.22" stroke="#22D3EE" stroke-opacity="0.55"/>
      <circle cx="381" cy="33" r="3" fill="#22D3EE"/>
      <text x="391" y="37" fill="#E0F2FE" font-family="{FONT_MONO}" font-size="9.5" font-weight="600" letter-spacing="0.9">3D CITY SKYLINE</text>
    </g>

    <text x="968" y="38" text-anchor="end" fill="#64748B" font-family="{FONT_MONO}" font-size="11.5">{date_range}</text>
    <line x1="32" y1="54" x2="968" y2="54" stroke="url(#topHairline)" stroke-width="1.1"/>

    <g class="scene-2d">
      <rect x="32" y="142" width="936" height="224" rx="16" fill="#0B1222" fill-opacity="0.72" stroke="#1E3A5F" stroke-opacity="0.55" stroke-width="1"/>
      <text x="56" y="167" fill="#94A3B8" font-family="{FONT_MONO}" font-size="11"><tspan fill="#38BDF8" font-weight="700">{total_contribs:,}</tspan> contributions in the last year  ·  <tspan fill="#64748B">morphing to 3D city…</tspan></text>
      {''.join(month_labels_2d)}
      {weekday_labels_2d}
      {''.join(rects_2d)}
      {legend_2d}
    </g>

    <g class="scene-3d-board">
      <polygon points="{plate_left}" fill="#091124"/>
      <polygon points="{plate_front}" fill="#0F1C3A"/>
      <polygon points="{plate_top}" fill="#101D38" stroke="#1E3A5F" stroke-width="0.9"/>
      {''.join(grid_lines_3d)}
      {''.join(buildings_3d)}
    </g>

    <g class="scene-3d-hud">
      <circle cx="{rcx:.0f}" cy="{rcy:.0f}" r="145" fill="url(#radarAura)"/>
      {''.join(radar_rings)}
      {''.join(radar_spokes)}
      {radar_scale_ticks}
      <polygon points="{poly_radar}" fill="url(#radarFill)" stroke="#FBBF24" stroke-width="2" stroke-linejoin="round"/>
      {radar_dots}
      {''.join(radar_labels)}

      <rect x="32" y="336" width="292" height="150" rx="14" fill="#0A1020" fill-opacity="0.78" stroke="#1E293B" stroke-width="1"/>
      <line x1="52" y1="336.5" x2="304" y2="336.5" stroke="#FFFFFF" stroke-opacity="0.16" stroke-width="1"/>
      {''.join(donut_paths)}
      <text x="{dcx:.0f}" y="{dcy-2:.0f}" text-anchor="middle" fill="#94A3B8" font-family="{FONT_MONO}" font-size="8.5" letter-spacing="1">STACK</text>
      <text x="{dcx:.0f}" y="{dcy+11:.0f}" text-anchor="middle" fill="#F8FAFC" font-family="{FONT_MONO}" font-size="11" font-weight="700">{len(langs)}</text>
      {''.join(lang_legend)}
    </g>

    <line x1="32" y1="504" x2="968" y2="504" stroke="#1E293B" stroke-width="1"/>
    <text x="32" y="535" font-family="{FONT_SANS}" font-size="15">
      <tspan fill="#FBBF24" font-family="{FONT_MONO}" font-size="20" font-weight="700">{total_contribs:,}</tspan>
      <tspan fill="#CBD5E1" font-weight="500"> contributions</tspan>
    </text>
    <text x="242" y="534" font-family="{FONT_MONO}" font-size="12.5" fill="#94A3B8">
      <tspan fill="#38BDF8">★</tspan> <tspan fill="#F8FAFC" font-weight="600">{stats['stars']}</tspan>
      <tspan fill="#334155">   ·   </tspan>
      <tspan fill="#2DD4BF">⑂</tspan> <tspan fill="#F8FAFC" font-weight="600">{stats['forks']}</tspan>
      <tspan fill="#334155">   ·   </tspan>
      <tspan fill="#64748B">active </tspan><tspan fill="#E2E8F0" font-weight="600">{active_days}d</tspan>
      <tspan fill="#334155">   ·   </tspan>
      <tspan fill="#64748B">peak </tspan><tspan fill="#38BDF8" font-weight="600">{busiest_label}</tspan>
    </text>
    <g transform="translate(838, 524)">
      <rect x="0" y="0" width="10" height="10" rx="2" fill="#172E6E"/>
      <rect x="14" y="0" width="10" height="10" rx="2" fill="#1D4ED8"/>
      <rect x="28" y="0" width="10" height="10" rx="2" fill="#0EA5E9"/>
      <rect x="42" y="0" width="10" height="10" rx="2" fill="#38BDF8"/>
      <text x="60" y="9" fill="#64748B" font-family="{FONT_MONO}" font-size="10.5">skyline</text>
    </g>
  </g>

  <rect x="0.75" y="0.75" width="{W-1.5}" height="{H-1.5}" rx="18" stroke="url(#glassRim)" stroke-width="1.2"/>
</svg>
'''


def main():
    username = os.environ.get("GH_USERNAME", "Shubham-Gotawade")
    token = os.environ.get("GITHUB_TOKEN")
    out_path = sys.argv[1] if len(sys.argv) > 1 else "dist/contribution-city.svg"
    if not token:
        raise SystemExit("GITHUB_TOKEN environment variable is required.")

    user_data = fetch_profile_data(username, token)
    svg = render_svg(username, user_data)
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(svg)
    tot = user_data["contributionsCollection"]["contributionCalendar"]["totalContributions"]
    print(f"Generated {out_path} ({len(svg)} bytes) — {tot} contributions for @{username}")


if __name__ == "__main__":
    main()
