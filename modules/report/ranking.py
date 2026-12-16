"""Urutan temuan. Dipakai bersama oleh suspects.csv, layar, dan report.html."""


def is_finding(record):
    """Temuan = uji statistik mencurigakan, atau ada pesan yang benar-benar terbaca."""
    return bool(record.get("stego_suspected") or record.get("message_text"))


def rank(records):
    """Pesan terbaca dulu, lalu indikasi statistik, lalu perkiraan isi (RS) terbesar."""
    return sorted(records, key=lambda record: (
        not record.get("message_text"),
        not record.get("stego_suspected"),
        -(record.get("rs_rate") or 0),
    ))
