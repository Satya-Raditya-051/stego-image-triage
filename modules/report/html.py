"""Menulis report.html: satu file, tanpa internet, bisa langsung dibuka di browser."""

import base64
import io
import json
import os
import tempfile
import warnings
from datetime import datetime, timezone
from html import escape

from PIL import Image

from modules.protect import verify_log

from .ranking import is_finding, rank

MAX_TIMELINE = 200

# Warna dan tata letak disimpan di HTML agar laporan bisa dibuka tanpa internet.
STYLE = """
:root{--accent:#35b6ff;--accent-dark:#1477b8;--ok:#55c98a;--bad:#ff6b7a;--warn:#f2c66d;
 --ink:#e8f1f7;--muted:#91a5b5;--line:rgba(167,205,226,.16);--panel:rgba(19,36,51,.82);
 --soft:rgba(255,255,255,.06);--shadow:0 18px 50px rgba(0,0,0,.28)}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0 auto;max-width:1180px;padding:28px 22px 72px;color:var(--ink);
 background:radial-gradient(circle at 10% 0%,#173d59 0,#0b1823 38%,#071018 100%);
 font:15px/1.6 Inter,ui-sans-serif,system-ui,"Segoe UI",sans-serif;min-height:100vh}
body:before{content:"";position:fixed;inset:0;pointer-events:none;opacity:.16;
 background-image:linear-gradient(rgba(255,255,255,.07) 1px,transparent 1px),
 linear-gradient(90deg,rgba(255,255,255,.07) 1px,transparent 1px);background-size:36px 36px}
h1{margin:0;font-size:clamp(28px,5vw,48px);line-height:1.08;letter-spacing:-.04em;
 background:linear-gradient(100deg,#fff,var(--accent));-webkit-background-clip:text;background-clip:text;color:transparent}
h2{margin:42px 0 14px;font-size:20px;letter-spacing:-.02em;color:#fff}
h3{margin:0 0 7px;font-size:16px;overflow-wrap:anywhere;color:#fff} p{margin:7px 0}.dim{color:var(--muted)}
code,.hash{font-family:ui-monospace,SFMono-Regular,Consolas,monospace;font-size:13px;overflow-wrap:anywhere;color:#b9d8e9}
.facts{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:12px;margin-top:22px}
.facts div{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:16px;
 box-shadow:var(--shadow);backdrop-filter:blur(12px);transition:transform .2s,border-color .2s}
.facts div:hover{transform:translateY(-3px);border-color:rgba(53,182,255,.55)}
.facts b{display:block;font-size:28px;line-height:1.1;color:#fff}
.card{display:flex;gap:18px;background:var(--panel);border:1px solid var(--line);border-radius:16px;padding:16px;
 margin:14px 0;break-inside:avoid;box-shadow:0 12px 30px rgba(0,0,0,.18);transition:transform .2s,box-shadow .2s}
.card:hover{transform:translateY(-2px);box-shadow:0 20px 44px rgba(0,0,0,.3)}
.card img{width:168px;height:168px;object-fit:contain;background:#071018;border:1px solid var(--line);border-radius:11px;flex:none}
.card>div{min-width:0;flex:1}.tag{display:inline-block;border:1px solid;border-radius:999px;padding:2px 9px;
 font-size:12px;letter-spacing:.06em;text-transform:uppercase;font-weight:700}
.ok{color:var(--ok)}.bad{color:var(--bad)}.warn{color:var(--warn)}
pre{margin:10px 0;padding:12px 14px;background:rgba(255,107,122,.08);border:1px solid rgba(255,107,122,.3);
 border-left:3px solid var(--bad);border-radius:8px;white-space:pre-wrap;overflow-wrap:anywhere;max-height:220px;overflow:auto;font-size:13px}
.scroll{overflow-x:auto;border:1px solid var(--line);border-radius:12px;background:var(--panel);box-shadow:var(--shadow)}
table{border-collapse:collapse;width:100%;font-size:14px}th,td{text-align:left;vertical-align:top;padding:11px 13px;border-bottom:1px solid var(--line)}
tr:last-child td{border-bottom:0}th{background:rgba(53,182,255,.12);color:#d9f1ff;white-space:nowrap}td{overflow-wrap:anywhere}.nowrap{white-space:nowrap}
summary{cursor:pointer;font-weight:700;margin-top:28px;padding:13px 15px;border:1px solid var(--line);border-radius:10px;background:var(--soft);color:#d9f1ff}
details[open] summary{border-radius:10px 10px 0 0}ul{padding-left:22px}.card p:last-child{margin-bottom:0}
@media(max-width:600px){body{padding:20px 14px 48px}.card{flex-direction:column}.card img{width:100%;height:210px}th,td{padding:9px}.facts{grid-template-columns:repeat(2,1fr)}}
@media print{body{background:#fff;color:#111}body:before{display:none}h1,h2,h3{color:#111;-webkit-text-fill-color:#111}.card,.facts div,.scroll{box-shadow:none;background:#fff;border-color:#bbb}.dim{color:#555}pre{max-height:none}}
"""


def clean(value):
    """Nama file dan pesan ditentukan pembuat bukti, jadi tidak boleh menjadi kode HTML."""
    text = "-" if value is None or value == "" else str(value)
    return escape("".join(c if c.isprintable() or c in "\n\t" else "\N{REPLACEMENT CHARACTER}"
                          for c in text))


def make_thumbnail(image_bytes):
    """Gambar kecil dalam bentuk teks base64. None jika gambarnya tidak bisa dibuka."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(image_bytes)) as image:
                small = image.convert("RGB")
        small.thumbnail((300, 300))
        buffer = io.BytesIO()
        small.save(buffer, "JPEG", quality=80)
        return base64.b64encode(buffer.getvalue()).decode("ascii")
    except Exception:  # gambar bukti bisa rusak dengan banyak cara; laporan tetap dibuat
        return None


def _run_entries(log_path, run_id):
    """Entri awal dan akhir dari run ini. Laporan mengambil hash dari log, bukan dari RAM."""
    entries = {}
    # Baca hanya peristiwa milik pemeriksaan yang sedang dilaporkan.
    with open(log_path, encoding="utf-8") as log_file:
        for line in log_file:
            entry = json.loads(line)
            if entry.get("run_id") == run_id and entry["event"] != "image_hashed":
                entries[entry["event"]] = entry
    # Kedua peristiwa wajib ada; laporan parsial tidak boleh tampak sebagai laporan selesai.
    if "evidence_opened" not in entries or "evidence_verified" not in entries:
        raise ValueError(f"Custody log tidak lengkap untuk run {run_id}.")
    return entries["evidence_opened"], entries["evidence_verified"]


def _number(value, form):
    # Tanda hubung berarti pengukuran tidak tersedia, bukan nilai nol.
    return "-" if value is None else format(value, form)


def _cluster_label(record):
    """Bedakan status klaster valid dari gambar yang gagal diekstrak."""
    status = record.get("detection_status")
    if status == "skipped":
        return "tidak dikelompokkan"
    if record.get("is_outlier"):
        return "outlier"
    if status == "cluster_promoted":
        return "klaster baru"
    return "normal"


def _result_label(record):
    """Tampilkan hasil tanpa menyebut gambar yang belum diuji sebagai bersih."""
    # Pesan yang benar-benar terbaca mendapat label paling spesifik.
    if record.get("message_text"):
        return '<b class="bad">pesan terbaca</b>'
    # Indikator statistik tetap temuan meskipun isi pesannya tidak terbaca.
    if record.get("stego_suspected"):
        return '<b class="bad">indikasi stego</b>'
    # Hasil negatif hanya berlaku untuk gambar yang benar-benar telah diuji.
    if record.get("stego_test_supported") is True:
        return "tidak ada indikasi pada uji ini"
    # Gambar dengan format atau mode yang tidak didukung perlu alasan eksplisit.
    if record.get("stego_test_supported") is False:
        return "uji tidak didukung: " + clean(record.get("stego_test_error"))
    # Kegagalan ekstraksi fitur berbeda dari gambar normal yang sengaja tidak diuji.
    if record.get("detection_status") == "skipped":
        return "belum diuji: fitur tidak tersedia"
    return "belum diuji: bukan outlier"


def _reasons(record):
    """Alasan gambar masuk laporan, dalam kalimat biasa."""
    reasons = []
    if record.get("message_text"):
        reasons.append("pesan terbaca")
    if record.get("rs_flag"):
        reasons.append(f"RS memperkirakan {record['rs_rate']:.0%} LSB terisi")
    if record.get("chi_square_flag"):
        reasons.append(f"chi-square p = {record['chi_square_p_value']:.3f}")
    if record.get("is_outlier"):
        reasons.append("outlier DenStream")
    return ", ".join(reasons)


def _card(number, record):
    """Satu temuan: gambar, lokasi, alasan, dan pesannya."""
    thumbnail = record.get("thumbnail")
    picture = (f'<img alt="Pratinjau temuan {number}" src="data:image/jpeg;base64,{thumbnail}">'
               if thumbnail else "")
    if record.get("message_text"):
        tag = '<span class="tag bad">PESAN TERBACA</span>'
        more = " Hanya bagian awal yang ditampilkan." if record.get("message_truncated") else ""
        message = (f"<pre>{clean(record['message_text'])}</pre>"
                   f'<p class="dim">Dibaca dengan {clean(record["message_tool"])}: '
                   f"{clean(record['message_method'])}.{more}</p>")
    else:
        tag = '<span class="tag warn">INDIKASI</span>'
        message = ('<p class="dim">Isi pesan tidak berhasil dibaca. Bisa karena dienkripsi, '
                   "posisinya diacak, atau gambar ini salah tuduh.</p>")
    mismatch = (' <span class="warn">Ekstensi tidak cocok dengan isi.</span>'
                if record.get("extension_mismatch") else "")
    return f"""<div class="card">{picture}<div>
<h3>{number}. {clean(record['file_path'])}</h3>
<p>{tag} {clean(_reasons(record))}</p>{message}
<p>{clean(record.get('detected_format'))}, {record.get('size_bytes') or 0:,} byte,
partisi {clean(record.get('partition'))}, inode {clean(record.get('inode'))}.{mismatch}</p>
<p class="hash dim">SHA-256 {clean(record.get('sha256'))}</p></div></div>"""


def _table(headers, rows):
    """Tabel sederhana. Isi sel harus sudah berupa HTML yang aman."""
    head = "".join(f"<th>{name}</th>" for name in headers)
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    return f'<div class="scroll"><table><tr>{head}</tr>{body}</table></div>'


def _timeline(findings, opened, verified):
    """Waktu file temuan dan waktu pemeriksaan dalam satu urutan UTC."""
    events = [(opened["time_utc"][:19].replace("T", " "), "Pemeriksaan dimulai, hash awal"),
              (verified["time_utc"][:19].replace("T", " "), "Pemeriksaan selesai, hash akhir")]
    for record in findings:
        for field, label in (("crtime_utc", "dibuat"), ("mtime_utc", "terakhir diubah")):
            if record.get(field):
                events.append((record[field].replace(" UTC", ""),
                               f"{record['file_path']} {label}"))
    events.sort()
    # Kejadian pemeriksaan ada di akhir urutan, jadi yang dipotong adalah yang tertua.
    return events[-MAX_TIMELINE:], max(0, len(events) - MAX_TIMELINE)


def write_report(records, report_path, log_path, run_id, outliers_only=False):
    """Tulis laporan dari semua record (tanpa image_bytes) dan custody log."""
    # Pastikan sumber data utuh sebelum menyalin isinya ke laporan.
    log_check = verify_log(log_path)
    if not log_check.ok:
        raise ValueError(f"Custody log bermasalah: {log_check.error}")
    opened, verified = _run_entries(log_path, run_id)
    if not verified.get("completed") or not verified.get("unchanged"):
        raise ValueError("Pemeriksaan belum selesai atau bukti berubah; laporan ditolak.")
    # Hitung semua kategori dari seluruh gambar, bukan hanya dari temuan.
    findings = rank(record for record in records if is_finding(record))
    readable = sum(bool(record.get("message_text")) for record in findings)
    tested = sum(bool(record.get("stego_test_supported")) for record in records)
    outliers = sum(bool(record.get("is_outlier")) for record in records)
    unsupported = sum(record.get("stego_test_supported") is False for record in records)
    not_tested = len(records) - tested - unsupported

    # Kesimpulan harus menyebut cakupan; nol temuan tidak berarti semua gambar bersih.
    if findings:
        conclusion = (f"{len(findings)} dari {len(records)} gambar perlu diperiksa lebih lanjut. "
                      f"Pesan terbaca pada {readable} gambar.")
    elif tested == 0:
        conclusion = "Tidak ada gambar yang berhasil diuji stego; belum dapat disimpulkan ada atau tidaknya indikasi."
    else:
        conclusion = f"Tidak ada indikasi pesan pada {tested} gambar yang diuji."
    # Kartu ringkas memperlihatkan jumlah gambar yang tidak mendapatkan uji stego.
    facts = "".join(f"<div><b>{value}</b>{label}</div>" for value, label in (
        (len(records), "gambar ditemukan"), (tested, "diuji stego"), (outliers, "outlier"),
        (unsupported, "uji tidak didukung"), (not_tested, "belum diuji"),
        (len(findings), "temuan"), (readable, "pesan terbaca")))
    unchanged = verified["unchanged"]
    hashes = _table(("File bukti", "Ukuran", "SHA-256 sebelum", "SHA-256 sesudah"), [
        (clean(before["name"]), f"{before['size_bytes']:,} byte",
         f'<span class="hash">{before["sha256"]}</span>',
         f'<span class="hash">{after["sha256"]}</span>')
        for before, after in zip(opened["files"], verified["files"])])
    log_status = ('<span class="ok">utuh</span>' if log_check.ok
                  else f'<span class="bad">bermasalah: {clean(log_check.error)}</span>')

    events, hidden = _timeline(findings, opened, verified)
    timeline = _table(("Waktu (UTC)", "Kejadian"), [
        (f'<span class="nowrap">{clean(time)}</span>', clean(text)) for time, text in events])
    if hidden:
        timeline += f'<p class="dim">{hidden} kejadian yang lebih lama tidak ditampilkan.</p>'

    everything = _table(("File", "Format", "Klaster", "RS", "Chi² p", "Hasil"), [
        (clean(record["file_path"]), clean(record["detected_format"]),
         _cluster_label(record),
         _number(record.get("rs_rate"), ".0%"),
         _number(record.get("chi_square_p_value"), ".3f"),
         _result_label(record))
        for record in records])
    mode = ("hanya outlier DenStream" if outliers_only
            else "outlier DenStream, ditambah semua gambar lain sebagai pemeriksaan tambahan")
    cards = "".join(_card(n, record) for n, record in enumerate(findings, 1)) or "<p>Tidak ada.</p>"
    created = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    page = f"""<!DOCTYPE html>
<html lang="id"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Laporan Stego Image Triage</title><style>{STYLE}</style></head><body>
<h1>Laporan Stego Image Triage</h1>
<p class="dim">Bukti <code>{clean(opened['evidence_path'])}</code><br>
Pemeriksa {clean(opened['examiner'])}. Dibuat {created}. ID run <code>{clean(run_id)}</code></p>
<h2>Kesimpulan</h2><p><b>{conclusion}</b></p>
<div class="facts">{facts}</div>
<h2>Temuan</h2>
<p class="dim">Urutan: pesan yang terbaca, lalu perkiraan isi terbesar. "Indikasi" adalah hasil
statistik dan belum membuktikan adanya pesan.</p>{cards}
<h2>Keutuhan bukti</h2>
<p><b class="{'ok' if unchanged else 'bad'}">Disk image
{'tidak berubah' if unchanged else 'BERUBAH'} selama pemeriksaan.</b></p>{hashes}
<p>Custody log {log_status}, {log_check.entries} entri.<br>
Head hash <span class="hash">{clean(log_check.head_hash)}</span></p>
<h2>Linimasa</h2>{timeline}
<p class="dim">Disk FAT menyimpan jam lokal tanpa zona waktu, jadi waktunya bisa bergeser dari
UTC.</p>
<h2>Cara uji dan batasannya</h2><ul>
<li>Gambar yang diuji: {mode}.</li>
<li>Uji stego hanya untuk PNG, BMP, dan Netpbm. JPEG, GIF, TIFF, WEBP, dan ICO tidak diuji.</li>
<li>Pesan yang sangat pendek dapat lolos dari uji statistik. File terhapus tidak diperiksa.</li>
<li>Pesan hanya bisa dibaca jika tidak dienkripsi dan polanya dikenali.</li></ul>
<details><summary>Semua gambar ({len(records)})</summary>{everything}</details>
</body></html>
"""
    report_path = os.path.abspath(report_path)
    os.makedirs(os.path.dirname(report_path), exist_ok=True)
    # Tulis ke file sementara dahulu: laporan lama tetap utuh bila penulisan gagal.
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", errors="replace",
                                         dir=os.path.dirname(report_path), suffix=".tmp",
                                         delete=False) as file:
            temporary_path = file.name
            file.write(page)
        # Penggantian dalam folder yang sama bersifat atomik pada sistem berkas umum.
        os.replace(temporary_path, report_path)
    finally:
        if temporary_path and os.path.exists(temporary_path):
            os.unlink(temporary_path)
    return report_path
