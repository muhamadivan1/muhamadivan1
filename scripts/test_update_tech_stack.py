"""Test untuk update_tech_stack.py. Tidak butuh internet: GitHub API diganti data tiruan.

Jalankan dari root repo:
    python -m unittest discover -s scripts -v
"""

import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import update_tech_stack as uts  # noqa: E402

CONFIG = json.loads((Path(__file__).parent.parent / ".github" / "tech-stack.json").read_text(encoding="utf-8"))
NOW = datetime(2026, 12, 7, tzinfo=timezone.utc)


class FakeGitHub:
    """Meniru GitHub API dengan data di memori."""

    def __init__(self, repos):
        self._repos = repos  # list of dict: meta, languages, files {path: text}

    def repos(self, user):
        return [r["meta"] for r in self._repos]

    def _find(self, full):
        return next(r for r in self._repos if r["meta"]["full_name"] == full)

    def languages(self, full):
        return self._find(full)["languages"]

    def tree(self, full, branch):
        return list(self._find(full)["files"])

    def file_text(self, full, path, branch):
        return self._find(full)["files"][path]


def repo(name, created, languages, files, **extra):
    meta = {"name": name, "full_name": f"muhamadivan1/{name}", "default_branch": "main", "size": 100,
            "created_at": created, "pushed_at": created, "fork": False, "archived": False, "private": False}
    meta.update(extra)
    return {"meta": meta, "languages": languages, "files": files}


FIXTURE = [
    repo(
        "pantau-distribusi", "2026-11-20T00:00:00Z", {"Python": 70000, "JavaScript": 30000, "CSS": 2000},
        {
            "backend/requirements.txt": "fastapi==0.165.0\nsqlalchemy==2.1.9\n",
            "backend/requirements-dev.txt": "pytest==9.1.1\n",
            "frontend/package.json": json.dumps({"dependencies": {"react": "19"}, "devDependencies": {"vite": "8", "vitest": "5"}}),
            "frontend/node_modules/leaflet/package.json": json.dumps({"dependencies": {"leaflet": "1"}}),
            "render.yaml": "services: []",
            ".github/workflows/ci.yml": "name: CI",
            "docs/bpmn/01.bpmn": "<xml/>",
        },
    ),
    repo(
        "flowbeat-tesis", "2026-03-01T00:00:00Z", {"PHP": 90000, "Blade": 10000},
        {"composer.json": json.dumps({"require": {"laravel/framework": "^11"}, "require-dev": {"phpunit/phpunit": "^11"}})},
    ),
    repo(
        "coba-rust", "2026-12-01T00:00:00Z", {"Rust": 50000},
        {"Cargo.toml": '[package]\nname = "coba"\n\n[dependencies]\naxum = "0.8"\ntokio = { version = "1", features = ["full"] }\n'},
    ),
    repo("gateway", "2026-11-25T00:00:00Z", {"Go": 40000},
         {"go.mod": "module x\n\nrequire (\n\tgithub.com/simonvetter/modbus v1.6.4\n\tgithub.com/go-chi/chi/v5 v5.5.0\n)\n"}),
    repo("fork-orang", "2026-12-01T00:00:00Z", {"Kotlin": 1000}, {}, fork=True),
    repo("devlearn", "2026-12-01T00:00:00Z", {"Dart": 1000}, {}),
]


class TestDeteksi(unittest.TestCase):
    def setUp(self):
        self.usage = uts.collect(FakeGitHub(FIXTURE), "muhamadivan1", CONFIG)

    def test_bahasa_dan_framework_terdeteksi(self):
        for tech in ["Python", "JavaScript", "PHP", "Rust", "Go", "FastAPI", "SQLAlchemy", "pytest",
                     "React", "Vite", "Vitest", "Laravel", "PHPUnit", "Axum", "Tokio", "Modbus TCP", "chi",
                     "Render", "GitHub Actions", "BPMN"]:
            self.assertIn(tech, self.usage, tech)

    def test_bahasa_porsi_kecil_dan_folder_vendor_diabaikan(self):
        self.assertNotIn("CSS", self.usage)  # 2% saja di pantau-distribusi
        self.assertNotIn("Leaflet", self.usage)  # hanya ada di node_modules

    def test_fork_dan_repo_dikecualikan_tidak_dihitung(self):
        self.assertNotIn("Kotlin", self.usage)
        self.assertNotIn("Dart", self.usage)

    def test_rust_baru_masuk_recently_picked_up(self):
        out = uts.render(self.usage, CONFIG, NOW)
        recent = next(line for line in out.splitlines() if "Recently picked up" in line)
        self.assertIn("Rust", recent)
        self.assertIn("Axum", recent)
        self.assertNotIn("Laravel", recent)  # sudah dipakai sejak Maret

    def test_rust_tampil_di_kategori_languages(self):
        out = uts.render(self.usage, CONFIG, NOW)
        lang_block = out.split("**Languages**<br>")[1].split("\n\n")[0]
        self.assertIn("![Rust]", lang_block)
        self.assertIn("logo=rust", lang_block)


class TestTampilan(unittest.TestCase):
    def test_badge_meloloskan_karakter_khusus(self):
        b = uts.badge("scikit-learn", CONFIG["technologies"]["scikit-learn"])
        self.assertIn("scikit--learn-F7931E", b)
        self.assertIn("![Actix Web](https://img.shields.io/badge/Actix_Web-", uts.badge("Actix Web", {"color": "000000"}))

    def test_teknologi_tak_terdaftar_masuk_other_abu_abu(self):
        usage = {"Zig": uts.Usage(repos=["x"], first_seen=NOW, last_used=NOW)}
        out = uts.render(usage, CONFIG, NOW)
        self.assertIn("**Other**<br>", out)
        self.assertIn("Zig-555555", out)

    def test_always_show_tetap_tampil(self):
        out = uts.render({}, CONFIG, NOW)
        for tech in ["Figma", "Jira", "Claude"]:
            self.assertIn(f"![{tech}]", out)


class TestReadme(unittest.TestCase):
    README = "awal\n<!-- TECH-STACK:START -->\nlama\n<!-- TECH-STACK:END -->\nakhir\n"

    def test_isi_diganti_dan_bagian_lain_utuh(self):
        new = uts.replace_block(self.README, "baru")
        self.assertTrue(new.startswith("awal\n") and new.endswith("akhir\n"))
        self.assertIn("baru", new)
        self.assertNotIn("lama", new)

    def test_hanya_tanggal_berubah_tidak_menulis_ulang(self):
        first = uts.replace_block(self.README, "isi\nLast change: 01 Dec 2026.")
        second = uts.replace_block(first, "isi\nLast change: 07 Dec 2026.")
        self.assertEqual(first, second)

    def test_tanpa_penanda_gagal_dengan_pesan_jelas(self):
        with self.assertRaises(SystemExit):
            uts.replace_block("README tanpa penanda", "x")


class TestManifest(unittest.TestCase):
    def test_requirements_tidak_salah_cocok_sebagian_nama(self):
        found = uts.packages_in_manifest("requirements.txt", "fastapi-utils==1\nflask-cors==4\n", {"fastapi": "FastAPI", "flask": "Flask"})
        self.assertEqual(found, set())

    def test_go_mod_dengan_akhiran_versi_mayor(self):
        found = uts.packages_in_manifest("go.mod", "require github.com/go-chi/chi/v5 v5.5.0\n", {"github.com/go-chi/chi": "chi"})
        self.assertEqual(found, {"chi"})


if __name__ == "__main__":
    unittest.main()
