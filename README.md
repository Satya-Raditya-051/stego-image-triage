# Stego Image Triage

**Stego Image Triage** adalah alat triase digital forensik untuk menemukan gambar di dalam disk image dan memprioritaskan gambar yang memiliki indikasi pesan tersembunyi. Aplikasi ini menggabungkan pengambilan artefak, perlindungan integritas bukti, ekstraksi fitur citra, deteksi outlier, uji steganalisis, pembacaan payload LSB, dan pembuatan laporan HTML.

> **Catatan penting:** hasil program adalah indikasi untuk triase, bukan bukti final bahwa sebuah gambar pasti mengandung pesan tersembunyi. Temuan tetap perlu diverifikasi oleh pemeriksa forensik.

## Anggota Kelompok

| No. | Nama | NRP |
|---:|---|---:|
| 1 | Aras Rizky Ananta | 5027221053 |
| 2 | Muhammad Khosyi Syebab | 5027241089 |
| 3 | Clarissa Aydin Rahmaeza | 5027241014 |
| 4 | I Dewa Made Satya Raditya | 5027231051 |

## Daftar Isi

- [Anggota Kelompok](#anggota-kelompok)
- [Tujuan](#tujuan)
- [Alur Sistem](#alur-sistem)
- [Struktur Proyek](#struktur-proyek)
- [Teknologi dan Dependensi](#teknologi-dan-dependensi)
- [Instalasi](#instalasi)
- [Penggunaan](#penggunaan)
- [Keluaran](#keluaran)
- [Penjelasan Modul](#penjelasan-modul)
- [Metode Analisis](#metode-analisis)
- [Pengujian](#pengujian)
- [Batasan](#batasan)
- [Troubleshooting](#troubleshooting)
- [Alur Demo/Presentasi](#alur-demopresentasi)

## Tujuan

Proyek ini dirancang untuk membantu pemeriksa:

1. Membaca disk image `.raw` atau `.E01` secara read-only.
2. Menemukan file gambar yang dialokasikan pada filesystem.
3. Mengidentifikasi format gambar berdasarkan file signature/magic bytes.
4. Mencatat hash SHA-256 dan custody log sebelum, selama, dan sesudah analisis.
5. Mengukur karakteristik tepi gambar yang sensitif terhadap perubahan LSB.
6. Menandai gambar yang berbeda dari pola mayoritas menggunakan DenStream-style clustering.
7. Menjalankan indikator chi-square dan RS analysis pada format lossless yang didukung.
8. Mencoba membaca teks atau file yang disisipkan secara berurutan pada LSB.
9. Menghasilkan `suspects.csv` dan laporan HTML mandiri untuk ditinjau.

## Alur Sistem

```mermaid
flowchart LR
    A[Disk image .raw/.E01] --> B[Collect\nSleuth Kit]
    B --> C[Protect\nSHA-256 + custody log]
    C --> D[Extract\ngrayscale, Sobel, residual]
    D --> E[Detect\nDenStream outlier]
    E --> F[Steganalysis\nChi-square + RS]
    F --> G[Report\nLSB reader + zsteg]
    G --> H[suspects.csv]
    G --> I[report.html]
```

Pipeline memproses record satu per satu. Gambar dicatat dan di-hash terlebih dahulu sebelum diteruskan ke tahap analisis. Hash disk image dihitung ulang setelah seluruh proses selesai.

## Struktur 

```text
.
├── main.py                         # Entry point CLI utama
├── pipeline.py                     # Penggabung Collect → Protect → Extract → Detect → Report
├── requirements.txt                # Dependensi Python
├── setup.sh                        # Pembuatan virtual environment
├── cli/
│   ├── menu.py                     # Menu interaktif
│   ├── screens.py                  # Tampilan hasil, verify, simulate, dan report
│   ├── explain.py                  # Peragaan langkah ekstraksi fitur
│   ├── theme.py                    # Tema Rich dan utilitas tampilan
│   └── test_cli.py                 # Test integrasi CLI
├── modules/
│   ├── collect/
│   │   ├── collect.py              # Pembacaan disk image dan pencarian gambar
│   │   └── test_collect.py
│   ├── protect/
│   │   ├── session.py              # Hash bukti dan lifecycle pemeriksaan
│   │   ├── custody_log.py          # JSONL append-only dengan hash chain
│   │   └── test_protect.py
│   ├── extract/
│   │   ├── features.py             # Grayscale, Sobel, residual, statistik
│   │   ├── __main__.py             # Analisis file gambar biasa
│   │   └── test_extract.py
│   ├── detect/
│   │   ├── detector.py             # DenStream-style online clustering
│   │   ├── stego.py                # Chi-square dan RS analysis
│   │   └── test_detect.py
│   └── report/
│       ├── message.py              # Pembaca pesan LSB dan integrasi zsteg
│       ├── ranking.py              # Klasifikasi dan ranking temuan
│       ├── html.py                 # Generator report.html
│       ├── __main__.py             # Pembaca satu gambar
│       └── test_report.py
└── test_data/                      # Disk image dan data latihan
```

## Teknologi dan Dependensi

- Python 3.8 atau lebih baru
- [pytsk3](https://github.com/py4n6/pytsk) untuk membaca filesystem melalui The Sleuth Kit
- `libewf-python` untuk disk image Expert Witness Format (`.E01`)
- NumPy untuk operasi array dan statistik citra
- Pillow untuk membaca dan membuat thumbnail gambar
- Rich untuk antarmuka terminal
- `zsteg` bersifat opsional dan hanya diperlukan untuk pola stego tambahan

## Instalasi

### Linux/WSL

```bash
git clone <URL-REPOSITORY>
cd stego-image-triage
bash setup.sh
source .venv/bin/activate
```

`setup.sh` membuat `.venv` dan memasang dependensi dari `requirements.txt`.

Jika menggunakan WSL dan bukti berada di folder Downloads Windows:

```bash
cp /mnt/c/Users/<USERNAME_WINDOWS>/Downloads/bukti.raw test_data/baru.raw
chmod 444 test_data/baru.raw
sha256sum test_data/baru.raw
```

Ganti `<USERNAME_WINDOWS>` dengan nama user Windows yang sebenarnya.

### Checking

```bash
python main.py check test_data/latihan.raw
```

Perintah ini memeriksa versi Python, `pytsk3`, `pyewf`, NumPy/Pillow, dan keberadaan file bukti.

## Penggunaan

### Menu interaktif

```bash
python main.py
```

Menu menyediakan pemeriksaan disk image, verifikasi custody log, simulasi gangguan, dan peragaan ekstraksi fitur.

### Pemeriksaan lengkap

```bash
python main.py run test_data/latihan.raw \
  --examiner "Nama Pemeriksa" \
  --log output/custody.jsonl \
  --suspects output/suspects.csv \
  --report output/report.html
```

Opsi utama:

- `evidence`: path disk image `.raw` atau `.E01`.
- `--examiner`: nama pemeriksa yang ditulis ke custody log.
- `--log`: lokasi custody log JSONL.
- `--suspects`: lokasi CSV temuan.
- `--report`: lokasi laporan HTML.
- `--outliers-only`: hanya menjalankan uji stego pada outlier DenStream.

### Laporan HTML

```bash
python main.py report --report output/report.html
```

Di WSL, aplikasi mencoba membuka browser Windows melalui `explorer.exe`. Pada Linux biasa, aplikasi menggunakan `xdg-open`. Jika browser tidak bisa dibuka otomatis, buka file berikut secara manual:

```text
output/report.html
```

### Verifikasi custody log

```bash
python main.py verify --log output/custody.jsonl
```

Verifikasi memastikan nomor urut, `prev_hash`, dan `entry_hash` seluruh entri masih konsisten.

### Simulasi 

```bash
python main.py simulate test_data/simulasi.raw
```

Simulasi memakai salinan sementara untuk menunjukkan bahwa perubahan pada log dan perubahan byte pada bukti dapat terdeteksi tanpa menyentuh bukti asli.

### Modul Extract

```bash
python main.py explain test_data/latihan.raw
```

Peragaan menampilkan contoh Sobel, lima langkah ekstraksi, perbandingan gambar bersih dan gambar dengan LSB acak, serta menyimpan gambar antara di `output/extract/`.

### Analisis satu file gambar

Untuk mencoba pembacaan pesan pada satu file gambar biasa:

```bash
python -m modules.report path/to/gambar.png
```

Perintah ini membaca payload LSB dan mencoba `zsteg` jika gambar ditandai mencurigakan. Ini bukan pengganti pipeline disk image lengkap karena tidak menjalankan custody log dan clustering kumpulan gambar.

Ekstraksi fitur satu atau beberapa gambar juga dapat dijalankan langsung:

```bash
python -m modules.extract foto1.png foto2.png
```

## Output

### `output/suspects.csv`

CSV berisi gambar yang merupakan outlier atau memiliki indikasi stego. Kolom penting meliputi:

- `file_path`, `partition`, `inode`: lokasi artefak di disk image.
- `detected_format`, `size_bytes`, timestamp: metadata hasil Collect.
- `sha256`: hash isi gambar.
- `stego_suspected`: indikasi gabungan dari uji stego.
- `rs_rate`, `chi_square_p_value`: indikator statistik.
- `is_outlier`, `cluster_id`, `anomaly_score`: hasil DenStream.
- `message_text`, `message_tool`, `message_method`: hasil pembacaan pesan jika tersedia.
- `feature_mean`, `feature_variance`, `feature_skewness`, `feature_kurtosis`: fitur residual.

Teks yang diawali `=`, `+`, `-`, atau `@` diberi awalan apostrof sebelum ditulis ke CSV untuk mencegah formula injection ketika dibuka di spreadsheet.

### `output/report.html`

Laporan HTML bersifat standalone dan tidak membutuhkan internet. Isinya mencakup:

- Kesimpulan dan kartu ringkasan.
- Temuan yang diurutkan berdasarkan pesan terbaca, indikasi statistik, lalu RS rate.
- Thumbnail untuk temuan yang tersedia.
- Status disk image dan perbandingan hash awal/akhir.
- Status custody log dan head hash.
- Linimasa timestamp artefak dan pemeriksaan.
- Tabel seluruh gambar yang ditemukan.
- Batasan uji dan format yang tidak didukung.

Nilai **belum diuji** tidak berarti gambar bersih. Report membedakan gambar yang bukan outlier, format yang tidak didukung, dan gambar yang gagal diekstrak.

### `output/custody.jsonl`

Setiap baris adalah entri JSON dengan:

- `seq`: nomor urut.
- `time_utc`: waktu UTC.
- `event`: `evidence_opened`, `image_hashed`, atau `evidence_verified`.
- `prev_hash`: hash entri sebelumnya.
- `entry_hash`: hash isi entri saat ini.
- detail pemeriksa, path bukti, ukuran, dan SHA-256.

## Penjelasan Modul

### Modul 1 — Collect

`modules/collect/collect.py` membuka image secara read-only, mencoba membaca tabel partisi MBR/GPT, lalu menelusuri filesystem secara rekursif. File yang diproses harus berupa file reguler teralokasi dengan ukuran minimal 512 byte. Folder navigasi dan folder sistem tertentu dilewati.

Format gambar dikenali melalui signature, termasuk PNG, BMP, JPEG, GIF, TIFF, WEBP, Netpbm, dan ICO. Ketidaksesuaian antara ekstensi dan isi dicatat sebagai `extension_mismatch`.

### Modul 2 — Protect

`ProtectSession` menghitung SHA-256 disk image sebelum analisis, hash setiap gambar saat dialirkan, lalu menghitung SHA-256 ulang setelah analisis. Jika bukti berubah saat pipeline berjalan, `EvidenceChangedError` akan dikeluarkan.

`CustodyLog` menggunakan hash chain append-only. Perubahan di tengah log, penyisipan, penghapusan entri tengah, dan isi yang diedit dapat terdeteksi melalui `verify_log()`.

### Modul 3 — Extract

`features.py` menjalankan langkah berikut:

1. Grayscale: `Y = 0.299R + 0.587G + 0.114B`.
2. Sobel: menghitung `G = sqrt(Gx² + Gy²)`.
3. Edge mask: mengambil sekitar 10% piksel dengan gradient terkuat.
4. High-pass residual: `r = 4p - (atas + bawah + kiri + kanan)`.
5. Statistik: mean, variance, skewness, dan kurtosis residual.

Gambar terlalu kecil, rusak, atau polos tidak menghentikan seluruh pipeline; record tersebut diberi `extract_error`.

### Modul 4 — Detect

`DenStream` adalah online micro-clustering yang menggunakan jendela warm-up, median/MAD untuk normalisasi fitur, radius `epsilon`, pembobotan decay, dan promosi klaster outlier jika cukup sering muncul.

`stego.py` menjalankan:

- **Chi-square Westfeld–Pfitzmann:** pesan LSB acak cenderung membuat frekuensi pasangan nilai genap/ganjil lebih seimbang.
- **RS analysis:** memperkirakan bagian LSB yang mungkin terisi pesan berdasarkan perubahan regular/singular group.

Format yang diuji oleh steganalisis pixel-domain adalah PNG, BMP, dan Netpbm. JPEG, GIF, TIFF, WEBP, dan ICO dapat ditemukan oleh Collect tetapi tidak otomatis diuji dengan indikator ini.

### Modul 5 — Report

`message.py` mencoba beberapa pola umum:

- LSB per baris dan per kolom.
- Urutan kanal RGB, BGR, kanal tunggal, dan alpha.
- Urutan bit big-endian dan little-endian.
- Header panjang pesan.
- Delimiter umum.
- Signature file tersembunyi seperti ZIP atau PDF.
- Pola 3 piksel per karakter.

`zsteg` hanya dipanggil jika tersedia, formatnya sesuai, pembaca LSB bawaan belum menemukan pesan, dan record sudah memiliki indikasi stego. Pesan yang terenkripsi, diacak, atau memakai pola yang tidak dikenali dapat tetap tidak terbaca.

`ranking.py` memprioritaskan pesan terbaca, lalu temuan statistik, lalu `rs_rate` terbesar. Outlier DenStream saja tidak otomatis dianggap sebagai temuan stego.

## Metode Analisis

Pipeline membedakan tiga konsep berikut:

| Status | Arti |
|---|---|
| Normal | Record cocok dengan klaster yang sudah terbentuk. |
| Outlier | Fitur record jauh dari pola normal dan perlu diprioritaskan. |
| Indikasi stego | Chi-square/RS atau pembacaan pesan memberikan sinyal. |
| Pesan terbaca | Payload dapat dibaca dengan pola yang dikenali. |
| Belum diuji | Uji tidak dijalankan, misalnya karena `--outliers-only`. |
| Uji tidak didukung | Format atau mode warna tidak cocok dengan uji pixel-domain. |

Outlier bukan bukti steganografi. Sebaliknya, gambar normal juga tidak menjamin bersih karena pesan pendek atau metode penyisipan tertentu dapat lolos dari indikator statistik.

## Pengujian

Jalankan seluruh test suite:

```bash
python -m unittest discover -v
```

Atau jalankan per modul:

```bash
python -m unittest modules.collect.test_collect
python -m unittest modules.protect.test_protect
python -m unittest modules.extract.test_extract
python -m unittest modules.detect.test_detect
python -m unittest modules.report.test_report
python -m unittest cli.test_cli
```

Test Modul Report mencakup pembacaan layout LSB, format PNG/BMP/Netpbm, pesan pendek, file tersembunyi, sanitasi HTML, ranking, status untested/unsupported, dan perlindungan terhadap laporan parsial.

## Batasan

- Disk image harus dapat dibaca oleh `pytsk3`; filesystem yang tidak didukung Sleuth Kit tidak akan diproses.
- File terhapus/unallocated sengaja tidak disertakan dalam pencarian saat ini.
- FAT menyimpan waktu lokal tanpa zona waktu; report mencatat konvensi UTC deterministik, tetapi timestamp dapat bergeser dari waktu sebenarnya.
- Uji stego pixel-domain tidak ditujukan untuk JPEG dan format lossy lainnya.
- Pesan terenkripsi atau disisipkan dengan urutan nonstandar dapat tidak terbaca.
- Chi-square dan RS adalah indikator probabilistik, bukan pembuktian.
- Hash chain tidak dapat membuktikan penghapusan entri terakhir atau penulisan ulang seluruh file log tanpa head hash yang disimpan di luar log.
- `zsteg` bersifat opsional dan tidak termasuk paket Python pada `requirements.txt`.
- Thumbnail hanya dibuat untuk temuan dan dibatasi maksimal 200 gambar agar ukuran report tetap wajar.

## Troubleshooting

### `Library 'pytsk3' belum terpasang`

Aktifkan virtual environment lalu pasang dependensi:

```bash
source .venv/bin/activate
python -m pip install -r requirements.txt
```

### `Disk image tidak ditemukan`

Periksa path dan gunakan path WSL yang benar, misalnya `/mnt/c/Users/...`. Jangan memakai teks placeholder `<USERNAME_WINDOWS>` secara literal.

### Browser tidak terbuka

Report tetap tersimpan sebagai file. Buka manual:

```bash
xdg-open output/report.html
```

Pada WSL, file juga dapat dibuka dari Windows Explorer melalui path hasil `wslpath -w output/report.html`.

### Report kosong atau belum ada

Report dibuat pada akhir pipeline, setelah hash akhir berhasil. Jalankan pemeriksaan lengkap terlebih dahulu:

```bash
python main.py run test_data/latihan.raw --report output/report.html
```

### Custody log ditolak

Jangan mengedit log lama. Simpan sebagai bukti, lalu gunakan path log baru jika log tersebut memang rusak atau berasal dari run yang berbeda.

## Alur Demo/Presentasi

Urutan demo yang disarankan:

```bash
# 1. Cek lingkungan dan bukti
python main.py check test_data/latihan.raw

# 2. Jalankan pipeline lengkap
python main.py run test_data/latihan.raw \
  --examiner "Nama Pemeriksa" \
  --log output/latihan.jsonl \
  --suspects output/latihan-suspects.csv \
  --report output/latihan-report.html

# 3. Verifikasi custody log
python main.py verify --log output/latihan.jsonl

# 4. Buka laporan
python main.py report --report output/latihan-report.html

# 5. Peragakan algoritma Extract
python main.py explain test_data/latihan.raw

# 6. Tunjukkan simulasi deteksi gangguan
python main.py simulate test_data/simulasi.raw
```

Selama presentasi, tekankan bahwa aplikasi memisahkan **integritas bukti** dari **indikasi steganalisis**: bukti harus tidak berubah, sedangkan hasil deteksi tetap harus ditinjau dan dikonfirmasi.

## Status Implementasi

- Collect disk image `.raw` dan `.E01`: tersedia.
- Protect SHA-256 dan custody log hash chain: tersedia.
- Extract Sobel/residual/statistik: tersedia.
- Detect DenStream-style outlier dan indikator chi-square/RS: tersedia.
- Report CSV, HTML, thumbnail, dan pembacaan LSB: tersedia.
- Integrasi `zsteg`: opsional jika binary tersedia di `PATH`.
- Dukungan satu gambar: tersedia untuk pembacaan pesan LSB melalui `python -m modules.report`; pipeline forensik penuh tetap menggunakan disk image.

## Hasil Report.html

<img width="1600" height="852" alt="WhatsApp Image 2026-12-16 at 15 29 59" src="https://github.com/user-attachments/assets/1dda5cfd-d418-4c23-a155-8aa6a6751a52" />

