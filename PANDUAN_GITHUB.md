# Panduan GitHub: Tech Stack Otomatis di Profil

Panduan ini menambahkan pembaruan tech stack otomatis ke repository profil `muhamadivan1/muhamadivan1`. Setelah selesai, setiap kali kamu membuat repo baru dengan teknologi baru (misalnya ada `Cargo.toml` berarti Rust), badge-nya muncul sendiri di README profil paling lambat keesokan paginya. Teknologi yang baru dipakai dalam 60 hari terakhir juga ditandai di baris **Recently picked up**.

## Cara kerjanya

```mermaid
flowchart LR
    A["Jadwal harian 06.30 WIB<br/>atau Run workflow manual"] --> B["scripts/update_tech_stack.py"]
    B --> C["GitHub API: semua repo publik"]
    C --> D["Bahasa (/languages)<br/>Manifest: requirements, package.json,<br/>go.mod, composer.json, Cargo.toml<br/>File penanda: render.yaml, Dockerfile"]
    D --> E["Peta teknologi di<br/>.github/tech-stack.json"]
    E --> F{"Ada teknologi<br/>yang berubah?"}
    F -- "Ya" --> G["Tulis ulang bagian TECH-STACK<br/>di README lalu commit"]
    F -- "Tidak" --> H["Selesai tanpa commit"]
```

| File | Fungsi |
|---|---|
| `.github/tech-stack.json` | Daftar teknologi (warna dan logo badge), aturan deteksi paket, repo yang dikecualikan, dan tools yang selalu tampil walau tidak terlihat dari kode (Figma, Jira, Claude, dan lainnya) |
| `scripts/update_tech_stack.py` | Skrip pendeteksi. Hanya memakai pustaka standar Python |
| `scripts/test_update_tech_stack.py` | 13 test dengan data tiruan, termasuk skenario repo Rust baru |
| `.github/workflows/tech-stack.yml` | Menjalankan test, menjalankan skrip, lalu commit bila README berubah |
| `README.md` | Bagian tech stack kini diapit penanda `TECH-STACK:START` dan `TECH-STACK:END` |

## A. Siapkan folder

1. Buka folder repository profil di laptop (folder `muhamadivan1`), lalu tarik perubahan terbaru:

    ```bash
    git pull
    ```

2. Salin berkas dari zip ke folder itu dengan struktur yang sama:

    ```
    muhamadivan1/
      README.md                          (timpa yang lama)
      PANDUAN_GITHUB.md
      .gitignore
      .github/tech-stack.json
      .github/workflows/tech-stack.yml
      .github/workflows/snake.yml        (sudah ada sejak sebelumnya)
      scripts/update_tech_stack.py
      scripts/test_update_tech_stack.py
    ```

3. Pastikan test lulus (butuh Python 3.10 atau lebih baru):

    ```bash
    python -m unittest discover -s scripts
    ```

    Hasil yang benar diakhiri `OK`.

## B. Commit bertahap

**Commit 1. Konfigurasi**

```bash
git add .github/tech-stack.json .gitignore
git commit -m "feat: tambah konfigurasi pemetaan tech stack"
```

**Commit 2. Skrip pendeteksi**

```bash
git add scripts/update_tech_stack.py
git commit -m "feat: skrip deteksi tech stack dari repository publik"
```

**Commit 3. Test**

```bash
git add scripts/test_update_tech_stack.py
git commit -m "test: uji deteksi tech stack termasuk repo Rust baru"
```

**Commit 4. Penanda di README**

```bash
git add README.md
git commit -m "docs: tandai bagian tech stack agar diperbarui otomatis"
```

**Commit 5. Workflow**

```bash
git add .github/workflows/tech-stack.yml
git commit -m "ci: perbarui tech stack profil setiap hari"
```

**Commit 6. Panduan ini**

```bash
git add PANDUAN_GITHUB.md
git commit -m "docs: panduan tech stack otomatis"
```

Bila `snake.yml` dari pembaruan sebelumnya belum pernah di-commit, tambahkan juga:

```bash
git add .github/workflows/snake.yml
git commit -m "ci: animasi grafik kontribusi"
```

## C. Push dan jalankan pertama kali

```bash
git status        # harus: nothing to commit, working tree clean
git push
```

1. Buka tab **Actions** di repository profil.
2. Pilih **Update tech stack**, klik **Run workflow**, lalu **Run workflow** lagi.
3. Tunggu sekitar satu menit. Bila ada perubahan, muncul commit baru dari `github-actions[bot]` dengan pesan `chore: perbarui tech stack otomatis`.
4. Setelah itu, jalankan `git pull` di laptop supaya README lokal ikut terbaru.

Bila workflow gagal di langkah commit dengan pesan `Permission denied` atau `403`, buka **Settings > Actions > General > Workflow permissions**, pilih **Read and write permissions**, simpan, lalu jalankan ulang.

## D. Mengatur hasilnya

Semua pengaturan ada di `.github/tech-stack.json`.

| Ingin | Ubah |
|---|---|
| Repo tertentu tidak ikut dihitung | tambahkan namanya di `exclude_repos` |
| Teknologi baru punya badge berwarna dan berlogo | tambahkan di `technologies`. Nama logo diambil dari simpleicons.org. Teknologi yang belum terdaftar tetap muncul, tetapi di kategori **Other** dengan warna abu-abu |
| Paket tertentu dikenali | tambahkan di `manifest_rules`, contoh `"diesel": "Diesel"` di bagian Cargo.toml |
| Tools yang tidak terlihat dari kode tetap tampil | tambahkan di `always_show` |
| Bahasa dengan porsi kecil ikut dihitung | turunkan `min_language_share` (bawaan 0,05 atau 5%) |
| Masa tanda "Recently picked up" | ubah `recent_days` (bawaan 60 hari) |

Setiap perubahan pada file konfigurasi atau skrip yang di-push ke `main` langsung memicu workflow, jadi hasilnya terlihat tanpa menunggu jadwal harian.

Contoh pesan commit untuk perubahan berikutnya:

| Perubahan | Pesan commit |
|---|---|
| Menambah teknologi baru di peta | `feat: kenali Diesel dan SeaORM di tech stack` |
| Mengecualikan repo latihan | `chore: kecualikan repo latihan dari tech stack` |
| Mengubah tools yang selalu tampil | `chore: perbarui daftar tools tetap` |

## E. Batasan yang perlu diketahui

- Hanya repository **publik** yang dibaca. Repo privat tidak ikut terhitung.
- Pembaruan berjalan sekali sehari, bukan langsung setiap push ke repo lain. Kalau ingin segera, jalankan **Run workflow** manual.
- GitHub menonaktifkan workflow terjadwal di repository yang tidak ada aktivitas selama 60 hari. Bila itu terjadi, buka tab Actions lalu aktifkan lagi.
- Deteksi paket membaca file manifest sampai kedalaman dua folder (misalnya `backend/requirements.txt`) dan mengabaikan `node_modules`, `vendor`, serta folder build.
