#!/usr/bin/env python3
"""
Perbarui bagian "Tech stack" di README profil GitHub secara otomatis.

Cara kerja singkat:
  1. Ambil semua repository publik milik akun (bukan fork, bukan arsip).
  2. Untuk setiap repo, kumpulkan teknologi dari tiga sumber:
     a. bahasa pemrograman yang dihitung GitHub (endpoint /languages),
     b. dependensi di file manifest (requirements.txt, package.json, go.mod,
        composer.json, Cargo.toml, dan lainnya),
     c. file penanda (misalnya render.yaml berarti Render, Dockerfile berarti Docker).
  3. Gabungkan dengan daftar "always_show" (tools yang tidak terlihat dari kode,
     misalnya Figma atau Jira), lalu kelompokkan per kategori.
  4. Tulis hasilnya di antara penanda TECH-STACK:START dan TECH-STACK:END di README.

Jadi kalau suatu hari ada repo baru berisi Cargo.toml, Rust (dan framework
seperti Axum) otomatis muncul, plus ditandai di baris "Recently picked up".

Skrip ini hanya memakai pustaka standar Python, jadi tidak perlu pip install.

Contoh menjalankan di laptop (token opsional, tetapi tanpa token batasnya
hanya 60 permintaan per jam):
    python scripts/update_tech_stack.py --user muhamadivan1 --dry-run
"""

from __future__ import annotations

import argparse
import base64
import fnmatch
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

START = "<!-- TECH-STACK:START -->"
END = "<!-- TECH-STACK:END -->"
API = "https://api.github.com"

# Folder yang isinya bukan kode milik kita sendiri, jadi manifest di dalamnya diabaikan.
SKIP_DIRS = ("node_modules/", "vendor/", ".venv/", "venv/", "dist/", "build/", "target/")
MAX_MANIFESTS_PER_REPO = 12
MAX_MANIFEST_DEPTH = 3  # contoh kedalaman 2: backend/requirements.txt


# ---------------------------------------------------------------------------
# Akses GitHub API
# ---------------------------------------------------------------------------
class GitHub:
    """Pembungkus kecil GitHub REST API memakai urllib (tanpa dependensi)."""

    def __init__(self, token: str | None = None):
        self.token = token

    def get(self, path: str):
        """GET ke API. Mengembalikan JSON, atau None bila 404/409 (repo kosong)."""
        req = urllib.request.Request(API + path)
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("X-GitHub-Api-Version", "2022-11-28")
        req.add_header("User-Agent", "profile-tech-stack-updater")
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            if err.code in (404, 409):  # 409 = repository kosong (belum ada commit)
                return None
            raise RuntimeError(f"GitHub API {err.code} untuk {path}: {err.read()[:200]!r}") from err

    def repos(self, user: str) -> list[dict]:
        """Semua repo publik milik user, maksimal 100 per halaman."""
        result, page = [], 1
        while True:
            batch = self.get(f"/users/{user}/repos?type=owner&per_page=100&page={page}") or []
            result.extend(batch)
            if len(batch) < 100:
                return result
            page += 1

    def languages(self, full_name: str) -> dict[str, int]:
        return self.get(f"/repos/{full_name}/languages") or {}

    def tree(self, full_name: str, branch: str) -> list[str]:
        """Daftar path semua file di branch utama."""
        ref = urllib.parse.quote(branch, safe="")
        data = self.get(f"/repos/{full_name}/git/trees/{ref}?recursive=1") or {}
        return [item["path"] for item in data.get("tree", []) if item.get("type") == "blob"]

    def file_text(self, full_name: str, path: str, branch: str) -> str:
        quoted = urllib.parse.quote(path)
        data = self.get(f"/repos/{full_name}/contents/{quoted}?ref={urllib.parse.quote(branch, safe='')}")
        if not data or data.get("encoding") != "base64":
            return ""
        return base64.b64decode(data["content"]).decode("utf-8", errors="replace")


# ---------------------------------------------------------------------------
# Deteksi teknologi
# ---------------------------------------------------------------------------
def packages_in_manifest(filename: str, text: str, wanted: dict[str, str]) -> set[str]:
    """Kembalikan nama teknologi yang paketnya ada di file manifest.

    package.json dan composer.json dibaca sebagai JSON supaya tepat.
    File lain dicocokkan per kata, cukup akurat untuk requirements, go.mod, dan Cargo.toml.
    """
    found: set[str] = set()
    base = filename.rsplit("/", 1)[-1]

    if base in ("package.json", "composer.json"):
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return found
        keys = ("dependencies", "devDependencies", "peerDependencies") if base == "package.json" else ("require", "require-dev")
        names = {name.lower() for key in keys for name in (data.get(key) or {})}
        return {tech for pkg, tech in wanted.items() if pkg.lower() in names}

    if base == "go.mod":
        # Path modul bisa diikuti /v5 dan seterusnya, jadi cukup cek awalannya.
        return {tech for pkg, tech in wanted.items() if re.search(rf"(^|\s){re.escape(pkg)}(/v\d+)?\s", text, re.M)}

    # requirements*.txt, pyproject.toml, Pipfile, Cargo.toml
    lowered = text.lower()
    for pkg, tech in wanted.items():
        pattern = rf"(?<![\w.\-/]){re.escape(pkg.lower())}(?![\w\-/])"
        if re.search(pattern, lowered):
            found.add(tech)
    return found


def signals_in_tree(paths: list[str], signals: dict[str, str]) -> set[str]:
    """Teknologi dari keberadaan file tertentu, misalnya render.yaml atau Dockerfile."""
    found = set()
    for key, tech in signals.items():
        for path in paths:
            base = path.rsplit("/", 1)[-1]
            if key.endswith("/"):
                hit = path.startswith(key)  # folder, contoh .github/workflows/
            elif key.startswith(".") and key.count(".") >= 1 and "/" not in key and base != key:
                hit = path.endswith(key)  # akhiran, contoh .bpmn atau .k6.js
            else:
                hit = base == key
            if hit:
                found.add(tech)
                break
    return found


def manifest_paths(paths: list[str], patterns: list[str]) -> list[str]:
    """Path manifest yang cocok pola, tidak di folder vendor, dan tidak terlalu dalam."""
    picked = []
    for path in paths:
        if any(skip in path for skip in SKIP_DIRS) or path.count("/") > MAX_MANIFEST_DEPTH - 1:
            continue
        if any(fnmatch.fnmatch(path.rsplit("/", 1)[-1], pat) for pat in patterns):
            picked.append(path)
    return picked


@dataclass
class Usage:
    """Riwayat pemakaian satu teknologi di seluruh repo."""

    repos: list[str] = field(default_factory=list)
    first_seen: datetime | None = None  # tanggal dibuatnya repo pertama yang memakai
    last_used: datetime | None = None  # push terakhir di repo yang memakai


def parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def scan_repo(gh: GitHub, repo: dict, cfg: dict) -> set[str]:
    """Semua teknologi yang terdeteksi di satu repo."""
    full, branch = repo["full_name"], repo.get("default_branch") or "main"
    techs: set[str] = set()

    # a. Bahasa: hanya yang porsinya cukup besar, supaya file kecil tidak ikut terhitung.
    langs = gh.languages(full)
    total = sum(langs.values()) or 1
    ignored = set(cfg.get("ignore_languages", []))
    for lang, size in langs.items():
        if lang not in ignored and size / total >= cfg.get("min_language_share", 0.05):
            techs.add(lang)

    # b dan c. Manifest dan file penanda.
    paths = gh.tree(full, branch)
    techs |= signals_in_tree(paths, cfg.get("file_signals", {}))
    budget = MAX_MANIFESTS_PER_REPO
    for rule in cfg.get("manifest_rules", []):
        for path in manifest_paths(paths, rule["files"]):
            if budget == 0:
                break
            budget -= 1
            techs |= packages_in_manifest(path, gh.file_text(full, path, branch), rule["packages"])

    if repo.get("has_pages") or repo["name"].lower().endswith(".github.io"):
        techs.add("GitHub Pages")
    return techs


def collect(gh: GitHub, user: str, cfg: dict) -> dict[str, Usage]:
    """Jalankan scan_repo untuk semua repo yang memenuhi syarat."""
    excluded = {name.lower() for name in cfg.get("exclude_repos", [])}
    usage: dict[str, Usage] = {}
    for repo in gh.repos(user):
        if repo.get("fork") or repo.get("archived") or repo.get("private"):
            continue
        if repo["name"].lower() in excluded or not repo.get("size"):
            continue
        created, pushed = parse_time(repo.get("created_at")), parse_time(repo.get("pushed_at"))
        for tech in scan_repo(gh, repo, cfg):
            u = usage.setdefault(tech, Usage())
            u.repos.append(repo["name"])
            if created and (u.first_seen is None or created < u.first_seen):
                u.first_seen = created
            if pushed and (u.last_used is None or pushed > u.last_used):
                u.last_used = pushed
        print(f"  dipindai: {repo['name']}", file=sys.stderr)
    return usage


# ---------------------------------------------------------------------------
# Tampilan
# ---------------------------------------------------------------------------
def badge(name: str, spec: dict | None) -> str:
    """Badge shields.io. Teknologi yang belum terdaftar diberi warna abu-abu."""
    spec = spec or {"color": "555555"}
    label = name.replace("-", "--").replace("_", "__").replace(" ", "_")
    url = f"https://img.shields.io/badge/{urllib.parse.quote(label)}-{spec['color']}?style=flat-square"
    if spec.get("logo"):
        url += f"&logo={spec['logo']}&logoColor={spec.get('logo_color', 'white')}"
    return f"![{name}]({url})"


def render(usage: dict[str, Usage], cfg: dict, now: datetime) -> str:
    """Susun markdown untuk bagian tech stack (tanpa penanda START/END)."""
    known = cfg["technologies"]
    always = cfg.get("always_show", [])
    all_techs = set(usage) | set(always)

    def category_of(tech: str) -> str:
        return known.get(tech, {}).get("category", "Other")

    def sort_key(tech: str):
        u = usage.get(tech)
        # Yang terdeteksi di repo lebih dulu, diurutkan jumlah repo lalu tanggal terakhir dipakai.
        return (
            0 if u else 1,
            -(len(u.repos) if u else 0),
            -(u.last_used.timestamp() if u and u.last_used else 0),
            tech.lower(),
        )

    categories = list(cfg["categories"]) + ["Other"]
    lines: list[str] = []
    for cat in categories:
        techs = sorted((t for t in all_techs if category_of(t) == cat), key=sort_key)
        if not techs:
            continue
        lines.append(f"**{cat}**<br>")
        lines.extend(badge(t, known.get(t)) for t in techs)
        lines.append("")

    recent_cutoff = now - timedelta(days=cfg.get("recent_days", 60))
    fresh = sorted(
        (t for t, u in usage.items() if u.first_seen and u.first_seen >= recent_cutoff),
        key=lambda t: usage[t].first_seen,
        reverse=True,
    )
    if fresh:
        lines.append(f"🆕 **Recently picked up:** {', '.join(fresh)}")
        lines.append("")

    lines.append(
        f"<sub>Detected automatically from {count_repos(usage)} public repositories by a GitHub Action. "
        f"Last change: {now.strftime('%d %b %Y')}.</sub>"
    )
    return "\n".join(lines)


def count_repos(usage: dict[str, Usage]) -> int:
    return len({name for u in usage.values() for name in u.repos})


def replace_block(readme: str, block: str) -> str:
    """Ganti isi di antara penanda. Kalau isinya sama (selain tanggal), README tidak diubah."""
    if START not in readme or END not in readme:
        raise SystemExit(f"Penanda {START} dan {END} tidak ditemukan di README.")
    head, rest = readme.split(START, 1)
    old, tail = rest.split(END, 1)
    strip_date = lambda s: re.sub(r"Last change: [^.]+\.", "", s).strip()
    if strip_date(old) == strip_date(block):
        return readme  # tidak ada teknologi baru, jangan buat commit hanya karena tanggal
    return f"{head}{START}\n{block}\n{END}{tail}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--user", default=os.environ.get("GITHUB_REPOSITORY_OWNER"), help="username GitHub")
    parser.add_argument("--readme", default="README.md")
    parser.add_argument("--config", default=".github/tech-stack.json")
    parser.add_argument("--dry-run", action="store_true", help="tampilkan hasil tanpa mengubah README")
    args = parser.parse_args(argv)
    if not args.user:
        parser.error("--user wajib diisi (atau env GITHUB_REPOSITORY_OWNER)")

    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    gh = GitHub(os.environ.get("GITHUB_TOKEN"))
    usage = collect(gh, args.user, cfg)
    block = render(usage, cfg, datetime.now(timezone.utc))

    if args.dry_run:
        print(block)
        return 0
    readme_path = Path(args.readme)
    old = readme_path.read_text(encoding="utf-8")
    new = replace_block(old, block)
    if new == old:
        print("Tech stack tidak berubah.")
    else:
        readme_path.write_text(new, encoding="utf-8")
        print("README diperbarui.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
