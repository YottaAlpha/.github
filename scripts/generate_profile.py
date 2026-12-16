#!/usr/bin/env python3
"""Generate Moonshot-themed SVG assets and dynamic project cards for YottaAlpha.

Discovers all public repositories in the GitHub organization at runtime (zero
hardcoded repository names), enriches each repository with its latest GitHub
Release tag and PyPI package version when available, renders cohesive deep
ink-blue / twilight-violet SVG cards, and updates ``profile/README.md``.

Uses only the Python standard library so GitHub Actions executes in seconds
with no third-party installation step.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
import hashlib
import html
import json
import os
from pathlib import Path
import textwrap
from typing import Any, Dict, List, Optional
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
ASSETS_DIR = ROOT / "assets"
LOGO_TRANSPARENT = ASSETS_DIR / "logo-full-transparent.png"
PROFILE_DIR = ROOT / "profile"
GENERATED_DIR = PROFILE_DIR / "assets" / "generated"
README_PATH = PROFILE_DIR / "README.md"

ORG_NAME = os.environ.get("ORG_NAME", "YottaAlpha")
EXCLUDED_REPOS = {".github"}

# Moonshot-inspired 90/8/2 palette (deep ink blue + cool silver + twilight violet/cyan).
PALETTE = {
    "bg0": "#05070E",
    "bg1": "#0B1224",
    "bg2": "#101933",
    "card0": "#080D1B",
    "card1": "#0D1529",
    "border": "#22304D",
    "accent_cyan": "#38BDF8",
    "accent_blue": "#5B7CFA",
    "accent_violet": "#9B7BF7",
    "accent_glow": "#7C6CF6",
    "text_primary": "#EEF2FA",
    "text_secondary": "#94A3B8",
    "text_muted": "#64748B",
    "pill_bg": "#141D38",
    "pill_border": "#2E3F6B",
    "pill_text": "#C4B5FD",
}

LANG_COLORS = {
    "Python": "#38BDF8",
    "TypeScript": "#60A5FA",
    "JavaScript": "#FACC15",
    "Rust": "#FB923C",
    "Go": "#22D3EE",
    "C++": "#C084FC",
    "Jupyter Notebook": "#A78BFA",
}

AUTO_START = "<!-- AUTO-REPOS:START -->"
AUTO_END = "<!-- AUTO-REPOS:END -->"


@dataclass
class RepoInfo:
    """Normalized metadata for a public organization repository."""

    name: str
    html_url: str
    description: str
    language: str
    stars: int
    forks: int
    topics: List[str]
    pushed_at: str
    license_spdx: str
    latest_release: Optional[str] = None
    pypi_version: Optional[str] = None

    @property
    def status_badge(self) -> str:
        """Return a concise status pill derived from live release/PyPI signals."""
        if self.latest_release and self.pypi_version:
            return f"{self.latest_release} · PyPI"
        if self.latest_release:
            return self.latest_release
        if self.pypi_version:
            return f"v{self.pypi_version} · PyPI"
        return "Active"

    @property
    def updated_ym(self) -> str:
        """Format ISO timestamp as YYYY-MM."""
        return self.pushed_at[:7] if len(self.pushed_at) >= 7 else "Active"


def _fetch_json(url: str, *, github_auth: bool = False, timeout: int = 12) -> Optional[Any]:
    headers = {
        "User-Agent": f"{ORG_NAME}-Profile-Generator/1.0",
        "Accept": "application/vnd.github+json" if github_auth else "application/json",
    }
    if github_auth:
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        if token:
            headers["Authorization"] = f"Bearer {token}"

    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        return None


def _fetch_latest_release(org: str, repo: str) -> Optional[str]:
    data = _fetch_json(f"https://api.github.com/repos/{org}/{repo}/releases/latest", github_auth=True)
    if isinstance(data, dict) and data.get("tag_name"):
        return str(data["tag_name"]).strip()
    return None


def _fetch_pypi_version(package_name: str) -> Optional[str]:
    data = _fetch_json(f"https://pypi.org/pypi/{package_name.lower()}/json", github_auth=False, timeout=8)
    if isinstance(data, dict):
        info = data.get("info")
        if isinstance(info, dict) and info.get("version"):
            return str(info["version"]).strip()
    return None


def discover_org_repos(org: str) -> List[RepoInfo]:
    """Discover and enrich all active public repositories for *org*."""
    raw = _fetch_json(
        f"https://api.github.com/orgs/{org}/repos?type=public&per_page=100&sort=updated",
        github_auth=True,
    )
    if not isinstance(raw, list):
        raise RuntimeError(f"Failed to query GitHub API for organization '{org}'.")

    repos: List[RepoInfo] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name", ""))
        if not name or name in EXCLUDED_REPOS:
            continue
        if item.get("archived") or item.get("fork"):
            continue

        lic = item.get("license")
        lic_spdx = str(lic.get("spdx_id", "")).strip() if isinstance(lic, dict) else ""
        if lic_spdx in ("", "NOASSERTION"):
            lic_spdx = "Open Source"

        topics = [str(t).strip() for t in (item.get("topics") or []) if str(t).strip()]
        release_tag = _fetch_latest_release(org, name)
        pypi_ver = _fetch_pypi_version(name)

        repos.append(
            RepoInfo(
                name=name,
                html_url=str(item.get("html_url") or f"https://github.com/{org}/{name}"),
                description=str(item.get("description") or "Open-source project under YottaAlpha.").strip(),
                language=str(item.get("language") or "Python"),
                stars=int(item.get("stargazers_count") or 0),
                forks=int(item.get("forks_count") or 0),
                topics=topics,
                pushed_at=str(item.get("pushed_at") or item.get("updated_at") or ""),
                license_spdx=lic_spdx,
                latest_release=release_tag,
                pypi_version=pypi_ver,
            )
        )

    # Sort dynamically: repositories tagged `featured` first, then stars desc, then most recently pushed.
    repos.sort(
        key=lambda r: (
            0 if "featured" in {t.lower() for t in r.topics} else 1,
            -r.stars,
            r.pushed_at,
        ),
        reverse=False,
    )
    # Secondary fix: pushed_at should sort descending among equal priority & stars.
    repos.sort(key=lambda r: r.pushed_at, reverse=True)
    repos.sort(key=lambda r: (0 if "featured" in {t.lower() for t in r.topics} else 1, -r.stars))
    return repos


def _load_logo_data_uri() -> str:
    if not LOGO_TRANSPARENT.is_file():
        raise FileNotFoundError(f"Transparent logo asset missing: {LOGO_TRANSPARENT}")
    encoded = base64.b64encode(LOGO_TRANSPARENT.read_bytes()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def _wrap_description(text: str, width: int, max_lines: int = 2) -> List[str]:
    clean = " ".join(text.split())
    lines = textwrap.wrap(clean, width=width, break_long_words=False)
    if not lines:
        return ["Open-source research infrastructure."]
    if len(lines) > max_lines:
        trimmed = lines[max_lines - 1]
        max_len = width - 3
        if len(trimmed) > max_len:
            candidate = trimmed[:max_len].rstrip()
            if " " in candidate:
                candidate = candidate.rsplit(" ", 1)[0]
            trimmed = candidate.rstrip(".,;:/-")
        else:
            trimmed = trimmed.rstrip(".,;:/-")
        lines = lines[: max_lines - 1] + [f"{trimmed}..."]
    return lines


def _pick_latest_release_label(repos: List[RepoInfo]) -> str:
    for r in repos:
        if r.latest_release:
            return f"{r.name.lower()} {r.latest_release}"
    for r in repos:
        if r.pypi_version:
            return f"{r.name.lower()} v{r.pypi_version}"
    return "Active Dev"


def _pick_primary_license(repos: List[RepoInfo]) -> str:
    for r in repos:
        if r.license_spdx and r.license_spdx != "Open Source":
            return r.license_spdx
    return "Apache-2.0"


def render_hero_svg(repos: List[RepoInfo], logo_data_uri: str) -> str:
    """Render the centered Moonshot-inspired cosmic Hero Banner SVG."""
    p = PALETTE
    repo_count = len(repos)
    total_stars = sum(r.stars for r in repos)
    latest_label = html.escape(_pick_latest_release_label(repos))
    license_label = html.escape(_pick_primary_license(repos))

    return f"""<svg width="900" height="346" viewBox="0 0 900 346" fill="none" xmlns="http://www.w3.org/2000/svg">
  <defs>
    <radialGradient id="hVoid" cx="50%" cy="22%" r="78%">
      <stop offset="0%" stop-color="{p['bg2']}"/>
      <stop offset="56%" stop-color="{p['bg1']}"/>
      <stop offset="100%" stop-color="{p['bg0']}"/>
    </radialGradient>
    <radialGradient id="hHalo" cx="50%" cy="108%" r="66%">
      <stop offset="0%" stop-color="{p['accent_glow']}" stop-opacity="0.30"/>
      <stop offset="46%" stop-color="{p['accent_blue']}" stop-opacity="0.09"/>
      <stop offset="100%" stop-color="{p['bg0']}" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="hRim" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{p['accent_cyan']}" stop-opacity="0"/>
      <stop offset="28%" stop-color="{p['accent_cyan']}" stop-opacity="0.55"/>
      <stop offset="72%" stop-color="{p['accent_violet']}" stop-opacity="0.65"/>
      <stop offset="100%" stop-color="{p['accent_violet']}" stop-opacity="0"/>
    </linearGradient>
  </defs>

  <rect x="0.5" y="0.5" width="899" height="345" rx="14" fill="url(#hVoid)" stroke="{p['border']}"/>
  <rect x="0.5" y="0.5" width="899" height="345" rx="14" fill="url(#hHalo)"/>

  <!-- Subtle celestial horizon arcs -->
  <path d="M 36 330 Q 450 228 864 330" fill="none" stroke="url(#hRim)" stroke-width="1.2" opacity="0.65"/>
  <path d="M 110 334 Q 450 256 790 334" fill="none" stroke="{p['border']}" stroke-width="0.7" opacity="0.5"/>

  <!-- Minimalist star dust -->
  <circle cx="114" cy="62" r="1.1" fill="{p['text_primary']}" opacity="0.42"/>
  <circle cx="228" cy="104" r="0.9" fill="{p['accent_cyan']}" opacity="0.48"/>
  <circle cx="748" cy="56" r="1.2" fill="{p['accent_violet']}" opacity="0.52"/>
  <circle cx="812" cy="122" r="0.9" fill="{p['text_primary']}" opacity="0.35"/>
  <circle cx="158" cy="204" r="0.9" fill="{p['accent_violet']}" opacity="0.35"/>
  <circle cx="718" cy="196" r="1.0" fill="{p['accent_cyan']}" opacity="0.40"/>

  <!-- Micro lab label -->
  <text x="450" y="36" text-anchor="middle" fill="{p['text_muted']}" font-size="12" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" letter-spacing="3.5">
    YOTTAALPHA RESEARCH LAB
  </text>

  <!-- Embedded high-resolution transparent YottaAlpha brand logo -->
  <image href="{logo_data_uri}" x="320" y="48" width="260" height="175" preserveAspectRatio="xMidYMid meet"/>

  <!-- Calm one-line thesis -->
  <text x="450" y="250" text-anchor="middle" fill="{p['text_secondary']}" font-size="15" font-family="system-ui, -apple-system, Segoe UI, Helvetica, Arial, sans-serif">
    Open Infrastructure for Agentic Intelligence &amp; Quantitative Systems
  </text>

  <!-- Live auto-updated telemetry strip -->
  <line x1="84" y1="276" x2="816" y2="276" stroke="{p['border']}" stroke-opacity="0.8"/>
  <g font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="12" text-anchor="middle">
    <text x="182" y="302" fill="{p['text_muted']}">REPOSITORIES</text>
    <text x="182" y="322" fill="{p['text_primary']}" font-weight="600">{repo_count} Public</text>

    <text x="360" y="302" fill="{p['text_muted']}">TOTAL STARS</text>
    <text x="360" y="322" fill="{p['accent_cyan']}" font-weight="600">&#9733; {total_stars}</text>

    <text x="540" y="302" fill="{p['text_muted']}">LATEST RELEASE</text>
    <text x="540" y="322" fill="{p['accent_violet']}" font-weight="600">{latest_label}</text>

    <text x="718" y="302" fill="{p['text_muted']}">LICENSE</text>
    <text x="718" y="322" fill="{p['text_primary']}" font-weight="600">{license_label}</text>
  </g>
</svg>
"""


def render_pillars_svg() -> str:
    """Render the minimalist 3-pillar research manifesto SVG (timeless directions)."""
    p = PALETTE
    pillars = [
        (
            "01",
            "Data Mining &amp; Signals",
            "Multi-source ingestion, SEC filings &amp;",
            "structured data pipelines with provenance.",
            "Data &#183; Mining &#183; Signals",
        ),
        (
            "02",
            "Quantitative Systems",
            "Algorithmic research, walk-forward tests,",
            "and deterministic risk engineering.",
            "Quant &#183; Backtesting &#183; Risk",
        ),
        (
            "03",
            "LLMs &amp; Agents",
            "Multi-agent workflows, MCP &amp; CLI tools,",
            "grounded reasoning &amp; verifiable evals.",
            "LLMs &#183; Agents &#183; Tooling",
        ),
    ]
    blocks = []
    for idx, (num, title, l1, l2, tag) in enumerate(pillars):
        x = idx * 306
        blocks.append(f"""  <g transform="translate({x}, 0)">
    <rect x="0.5" y="0.5" width="287" height="127" rx="12" fill="url(#pBg)" stroke="{p['border']}"/>
    <rect x="16" y="0.5" width="72" height="2" rx="1" fill="url(#pTop)"/>
    <text x="20" y="30" fill="{p['accent_violet']}" font-size="12" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-weight="600">{num} /</text>
    <text x="54" y="30" fill="{p['text_primary']}" font-size="14" font-family="system-ui, -apple-system, Segoe UI, Helvetica, Arial, sans-serif" font-weight="600">{title}</text>
    <text x="20" y="60" fill="{p['text_secondary']}" font-size="12" font-family="system-ui, -apple-system, Segoe UI, Helvetica, Arial, sans-serif">{l1}</text>
    <text x="20" y="79" fill="{p['text_secondary']}" font-size="12" font-family="system-ui, -apple-system, Segoe UI, Helvetica, Arial, sans-serif">{l2}</text>
    <text x="20" y="109" fill="{p['accent_cyan']}" font-size="12" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace">{tag}</text>
  </g>""")

    return f"""<svg width="900" height="128" viewBox="0 0 900 128" fill="none" xmlns="http://www.w3.org/2000/svg">
  <defs>
    <linearGradient id="pBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{p['card1']}"/>
      <stop offset="100%" stop-color="{p['card0']}"/>
    </linearGradient>
    <linearGradient id="pTop" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{p['accent_cyan']}" stop-opacity="0.7"/>
      <stop offset="100%" stop-color="{p['accent_violet']}" stop-opacity="0.7"/>
    </linearGradient>
  </defs>
{chr(10).join(blocks)}
</svg>
"""


def render_repo_card_svg(repo: RepoInfo, *, wide: bool = False) -> str:
    """Render a dynamic Moonshot-styled SVG card for a single repository."""
    p = PALETTE
    w = 900 if wide else 440
    h = 166 if wide else 174
    desc_wrap = 104 if wide else 50
    desc_lines = _wrap_description(repo.description, width=desc_wrap, max_lines=2)
    lang_color = LANG_COLORS.get(repo.language, p["accent_cyan"])

    badge_text = html.escape(repo.status_badge)
    badge_w = max(86, min(168, len(repo.status_badge) * 8 + 26))
    badge_x = w - 20 - badge_w

    # Build up to 3 topic pills without overlapping the right edge (skip internal sorting topic).
    display_topics = [t for t in repo.topics if t.lower() != "featured"]
    topic_chips: List[str] = []
    cur_x = 20
    chip_y = 100 if wide else 102
    for topic in display_topics[: (5 if wide else 3)]:
        safe_t = html.escape(topic)
        tw = max(56, len(topic) * 7.6 + 20)
        if cur_x + tw > w - 20:
            break
        topic_chips.append(
            f'  <rect x="{cur_x:.0f}" y="{chip_y}" width="{tw:.0f}" height="22" rx="6" fill="{p["bg0"]}" stroke="{p["border"]}"/>'
            f'\n  <text x="{cur_x + tw / 2:.1f}" y="{chip_y + 15}" text-anchor="middle" fill="{p["text_muted"]}" font-size="12" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace">{safe_t}</text>'
        )
        cur_x += tw + 8

    # If repository has no GitHub topics configured yet, show a subtle license chip.
    if not topic_chips:
        safe_l = html.escape(repo.license_spdx)
        lw = max(72, len(repo.license_spdx) * 8 + 22)
        topic_chips.append(
            f'  <rect x="20" y="{chip_y}" width="{lw}" height="22" rx="6" fill="{p["bg0"]}" stroke="{p["border"]}"/>'
            f'\n  <text x="{20 + lw / 2:.1f}" y="{chip_y + 15}" text-anchor="middle" fill="{p["text_muted"]}" font-size="12" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace">{safe_l}</text>'
        )

    line1 = html.escape(desc_lines[0])
    line2 = html.escape(desc_lines[1]) if len(desc_lines) > 1 else ""
    safe_org = html.escape(ORG_NAME)
    safe_name = html.escape(repo.name)
    safe_lang = html.escape(repo.language)
    safe_updated = html.escape(f"Updated {repo.updated_ym}")
    divider_y = h - 36
    footer_y = h - 15

    return f"""<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none" xmlns="http://www.w3.org/2000/svg">
  <defs>
    <linearGradient id="rcBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{p['card1']}"/>
      <stop offset="100%" stop-color="{p['card0']}"/>
    </linearGradient>
    <linearGradient id="rcAccent" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{p['accent_cyan']}"/>
      <stop offset="100%" stop-color="{p['accent_violet']}"/>
    </linearGradient>
  </defs>

  <rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="12" fill="url(#rcBg)" stroke="{p['border']}"/>
  <rect x="18" y="0.5" width="{140 if wide else 96}" height="2" rx="1" fill="url(#rcAccent)" opacity="0.88"/>

  <!-- Repo Title -->
  <text x="20" y="34" fill="{p['text_muted']}" font-size="12" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace">{safe_org} /</text>
  <text x="{28 + (len(ORG_NAME) + 2) * 7.4:.0f}" y="34" fill="{p['text_primary']}" font-size="16" font-weight="700" font-family="system-ui, -apple-system, Segoe UI, Helvetica, Arial, sans-serif">{safe_name}</text>

  <!-- Live Status Pill -->
  <rect x="{badge_x}" y="16" width="{badge_w}" height="24" rx="12" fill="{p['pill_bg']}" stroke="{p['pill_border']}"/>
  <text x="{badge_x + badge_w / 2:.1f}" y="32" text-anchor="middle" fill="{p['pill_text']}" font-size="12" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace">{badge_text}</text>

  <!-- Description -->
  <text x="20" y="64" fill="{p['text_secondary']}" font-size="13" font-family="system-ui, -apple-system, Segoe UI, Helvetica, Arial, sans-serif">{line1}</text>
  <text x="20" y="84" fill="{p['text_secondary']}" font-size="13" font-family="system-ui, -apple-system, Segoe UI, Helvetica, Arial, sans-serif">{line2}</text>

  <!-- Topics -->
{chr(10).join(topic_chips)}

  <!-- Footer Telemetry -->
  <line x1="20" y1="{divider_y}" x2="{w - 20}" y2="{divider_y}" stroke="{p['border']}" stroke-opacity="0.7"/>
  <circle cx="26" cy="{footer_y - 4}" r="4" fill="{lang_color}"/>
  <text x="37" y="{footer_y}" fill="{p['text_secondary']}" font-size="12" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace">{safe_lang}</text>
  <text x="142" y="{footer_y}" fill="{p['accent_cyan']}" font-size="12" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace">&#9733; {repo.stars}</text>
  <g transform="translate(202, {footer_y - 11})" stroke="{p['text_muted']}" stroke-width="1.4" fill="none" stroke-linecap="round" stroke-linejoin="round">
    <circle cx="3" cy="2.5" r="1.6"/>
    <circle cx="11" cy="2.5" r="1.6"/>
    <circle cx="7" cy="10.5" r="1.6"/>
    <path d="M3 4.2v1.5c0 1.4 1.2 2.2 4 2.2s4-.8 4-2.2V4.2M7 7.9v1"/>
  </g>
  <text x="220" y="{footer_y}" fill="{p['text_muted']}" font-size="12" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace">{repo.forks}</text>
  <text x="{w - 20}" y="{footer_y}" text-anchor="end" fill="{p['text_muted']}" font-size="12" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace">{safe_updated}</text>
</svg>
"""


def render_footer_svg() -> str:
    """Render the quiet minimalist Moonshot footer bar SVG."""
    p = PALETTE
    return f"""<svg width="900" height="44" viewBox="0 0 900 44" fill="none" xmlns="http://www.w3.org/2000/svg">
  <rect x="0.5" y="0.5" width="899" height="43" rx="10" fill="{p['card0']}" stroke="{p['border']}"/>
  <text x="20" y="26" fill="{p['text_secondary']}" font-size="12" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace">
    YottaAlpha &#183; Open Engine, Private Alpha
  </text>
  <text x="880" y="26" text-anchor="end" fill="{p['text_muted']}" font-size="12" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace">
    Apache-2.0 &#183; Auto-synced via GitHub Actions
  </text>
</svg>
"""


def _write_hashed_svg(prefix: str, svg_content: str) -> str:
    """Write *svg_content* with a short content hash to bust GitHub Camo/CDN caches."""
    digest = hashlib.sha256(svg_content.encode("utf-8")).hexdigest()[:8]
    filename = f"{prefix}-{digest}.svg"
    (GENERATED_DIR / filename).write_text(svg_content, encoding="utf-8", newline="\n")
    return filename


def build_repos_markdown(repos: List[RepoInfo], repo_files: Dict[str, str]) -> str:
    """Build Markdown/HTML image links for all dynamically discovered repos."""
    if not repos:
        return "_No public repositories discovered yet._"

    if len(repos) == 1:
        r = repos[0]
        return (
            '<p align="center">\n'
            f'  <a href="{r.html_url}">\n'
            f'    <img src="./assets/generated/{repo_files[r.name]}" alt="{r.name}" width="100%" />\n'
            "  </a>\n"
            "</p>"
        )

    lines: List[str] = ['<p align="center">']
    for idx, r in enumerate(repos):
        lines.append(
            f'  <a href="{r.html_url}">'
            f'<img src="./assets/generated/{repo_files[r.name]}" alt="{r.name}" width="49%" />'
            "</a>"
        )
        if idx % 2 == 1 and idx != len(repos) - 1:
            lines.append("  <br/>")
    lines.append("</p>")
    return "\n".join(lines)


def write_readme(hero_file: str, pillars_file: str, repos_md: str, footer_file: str) -> None:
    """Write ``profile/README.md`` referencing the latest content-hashed SVGs."""
    content = (
        '<p align="center">\n'
        f'  <img src="./assets/generated/{hero_file}" '
        'alt="YottaAlpha — Open Infrastructure for Agentic Intelligence &amp; Quantitative Systems" '
        'width="100%" />\n'
        "</p>\n\n"
        "### Research Focus\n\n"
        '<p align="center">\n'
        f'  <img src="./assets/generated/{pillars_file}" alt="YottaAlpha Research Pillars" width="100%" />\n'
        "</p>\n\n"
        "### Projects\n\n"
        f"{AUTO_START}\n"
        f"{repos_md}\n"
        f"{AUTO_END}\n\n"
        "<br/>\n\n"
        '<p align="center">\n'
        f'  <img src="./assets/generated/{footer_file}" alt="YottaAlpha Footer" width="100%" />\n'
        "</p>\n"
    )
    README_PATH.write_text(content, encoding="utf-8", newline="\n")


def main() -> None:
    """Run full dynamic discovery, SVG generation, and README sync."""
    GENERATED_DIR.mkdir(parents=True, exist_ok=True)
    repos = discover_org_repos(ORG_NAME)
    logo_uri = _load_logo_data_uri()

    # Remove previously generated SVGs so stale hashes or archived repos never linger.
    for old in GENERATED_DIR.glob("*.svg"):
        old.unlink()

    hero_file = _write_hashed_svg("hero", render_hero_svg(repos, logo_uri))
    pillars_file = _write_hashed_svg("pillars", render_pillars_svg())
    footer_file = _write_hashed_svg("footer", render_footer_svg())

    single_wide = len(repos) == 1
    repo_files: Dict[str, str] = {}
    for repo in repos:
        repo_files[repo.name] = _write_hashed_svg(
            f"repo-{repo.name}", render_repo_card_svg(repo, wide=single_wide)
        )

    write_readme(hero_file, pillars_file, build_repos_markdown(repos, repo_files), footer_file)
    print(f"Generated profile assets for {ORG_NAME}: {[r.name for r in repos]}")


if __name__ == "__main__":
    main()
