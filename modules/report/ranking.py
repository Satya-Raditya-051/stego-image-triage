"""Urutan temuan. Dipakai bersama oleh suspects.csv, layar, dan report.html."""


def is_finding(record):
    """Temuan = uji statistik mencurigakan, atau ada pesan yang benar-benar terbaca."""
    # Outlier saja belum cukup untuk mengklaim ada indikasi steganografi.
    return bool(record.get("stego_suspected") or record.get("message_text"))


def rank(records):
    """Pesan terbaca dulu, lalu indikasi statistik, lalu perkiraan isi (RS) terbesar."""
    # sorted() membuat salinan; urutan input asli tidak diubah.
    return sorted(records, key=lambda record: (
        # False diurutkan sebelum True, maka pesan terbaca selalu di depan.
        not record.get("message_text"),
        # Setelah itu prioritaskan indikator statistik yang bernilai positif.
        not record.get("stego_suspected"),
        # Negasi mengurutkan estimasi RS dari terbesar ke terkecil.
        -(record.get("rs_rate") or 0),
    ))
