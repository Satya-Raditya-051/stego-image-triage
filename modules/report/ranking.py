"""Urutan temuan. Dipakai bersama oleh suspects.csv, layar, dan report.html."""

from typing import Any, Mapping, Tuple


def is_finding(record):
    """Temuan = uji statistik mencurigakan, atau ada pesan yang benar-benar terbaca."""
    # Outlier saja belum cukup untuk mengklaim ada indikasi steganografi.
    return bool(record.get("stego_suspected") or record.get("message_text"))


def ranking_key(record: Mapping[str, Any]) -> Tuple[bool, bool, float]:
    """Buat kunci urutan yang eksplisit tanpa mengubah data temuan.

    Urutan tuple sengaja mempertahankan perilaku sebelumnya:
    pesan terbaca lebih dulu, kemudian indikasi statistik, lalu RS terbesar.
    Jika semua nilainya sama, ``sorted`` tetap mempertahankan urutan input.
    """
    # False diurutkan sebelum True, sehingga pesan terbaca berada di depan.
    has_no_message = not bool(record.get("message_text"))
    # Temuan statistik diprioritaskan setelah pesan yang berhasil dibaca.
    has_no_stego_flag = not bool(record.get("stego_suspected"))
    # Negasi membuat nilai RS terbesar muncul lebih dahulu.
    negative_rs_rate = -(record.get("rs_rate") or 0)
    return has_no_message, has_no_stego_flag, negative_rs_rate


def rank(records):
    """Pesan terbaca dulu, lalu indikasi statistik, lalu perkiraan isi (RS) terbesar."""
    # sorted() membuat salinan; urutan input asli tidak diubah.
    return sorted(records, key=ranking_key)
