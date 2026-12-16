import os
import pytsk3
from datetime import datetime, timezone

try:
    import pyewf
    HAS_PYEWF = True
except ImportError:
    HAS_PYEWF = False

IMAGE_EXTENSIONS = (
    '.png', '.bmp', '.dib', '.jpg', '.jpeg', '.jpe',
    '.gif', '.tif', '.tiff', '.webp', '.pbm', '.pgm', '.ppm', '.ico', '.cur'
)

MIN_IMAGE_SIZE_BYTES = 512

class EWFImgInfo(pytsk3.Img_Info):
    def __init__(self, ewf_handle):
        self._ewf_handle = ewf_handle
        super().__init__(url="", type=pytsk3.TSK_IMG_TYPE_EXTERNAL)

    def close(self):
        self._ewf_handle.close()
    def read(self, offset, size):
        self._ewf_handle.seek(offset)
        return self._ewf_handle.read(size)
    def get_size(self):
        return self._ewf_handle.get_media_size()

def open_disk_image(image_path):
    """Open the disk image in read-only mode."""
    if not os.path.exists(image_path):
        raise FileNotFoundError(f"Disk image not found: {image_path}")

    if image_path.lower().endswith('.e01'):
        if not HAS_PYEWF:
            raise RuntimeError("pyewf module is required to open EWF images.")
        filenames = pyewf.glob(image_path)
        ewf_handle = pyewf.handle()
        ewf_handle.open(filenames)
        return EWFImgInfo(ewf_handle)

    return pytsk3.Img_Info(image_path)

def format_utc(timestamp):
    """Convert a timestamp to UTC text."""
    if not timestamp or timestamp <= 0:
        return None
    return datetime.fromtimestamp(timestamp, tz=timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')

def detect_image_format(header_bytes):
    if len(header_bytes) < 4:
        return None
    if header_bytes.startswith(b'\x89PNG\r\n\x1a\n'):
        return "PNG"
    if header_bytes.startswith(b'BM'):
        return "BMP"
    if header_bytes.startswith(b'\xff\xd8\xff'):
        return "JPEG"
    if header_bytes.startswith((b'GIF87a', b'GIF89a')):
        return "GIF"
    if header_bytes.startswith((b'II*\x00', b'MM\x00*')):
        return "TIFF"
    if len(header_bytes) >= 12 and header_bytes[:4] == b'RIFF' and header_bytes[8:12] == b'WEBP':
        return "WEBP"
    if header_bytes[:2] in (b'P1', b'P2', b'P3', b'P4', b'P5', b'P6') and header_bytes[2:3] in (b'\n', b'\r', b' ', b'\t'):
        return "NETPBM"
    if header_bytes.startswith((b'\x00\x00\x01\x00', b'\x00\x00\x02\x00')):
        return "ICO"

    return None

def _walk_directory(fs_info, directory, part_index, current_path=""):
    """Menelusuri direktori secara rekursif dan melakukan yield gambar satu per satu."""
    for entry in directory:
        if not hasattr(entry, "info") or not hasattr(entry.info, "name") or entry.info.name is None:
            continue

        name = entry.info.name.name.decode("utf-8", errors="replace")
        # Lewati entri navigasi dan folder virtual sistem
        if name in (".", "..", "$OrphanFiles", "System Volume Information"):
            continue

        # Cek status alokasi pada level nama file (penting untuk FAT32)
        name_flags = getattr(entry.info.name, "flags", 0)
        if name_flags & pytsk3.TSK_FS_NAME_FLAG_UNALLOC:
            continue

        meta = entry.info.meta
        if meta is None:
            continue

        # Cek status alokasi pada level metadata
        if meta.flags & pytsk3.TSK_FS_META_FLAG_UNALLOC:
            continue

        full_path = f"{current_path}/{name}"

        # Jika direktori -> telusuri secara rekursif
        if meta.type == pytsk3.TSK_FS_META_TYPE_DIR:
            try:
                sub_dir = entry.as_directory()
                yield from _walk_directory(fs_info, sub_dir, part_index, full_path)
            except Exception as e:
                print(f"[DEBUG] Gagal masuk direktori {full_path}: {e}")
                continue

        # Jika file reguler -> cek magic bytes
        elif meta.type == pytsk3.TSK_FS_META_TYPE_REG and meta.size >= MIN_IMAGE_SIZE_BYTES:
            try:
                header = entry.read_random(0, 16)
                detected_fmt = detect_image_format(header)

                if detected_fmt is not None:
                    image_bytes = entry.read_random(0, meta.size)
                    ext_match = name.lower().endswith(IMAGE_EXTENSIONS)

                    yield {
                        "partition": part_index,
                        "file_name": name,
                        "file_path": full_path,
                        "detected_format": detected_fmt,
                        "extension_mismatch": not ext_match,
                        "inode": meta.addr,
                        "size_bytes": meta.size,
                        "mtime_utc": format_utc(meta.mtime),
                        "atime_utc": format_utc(meta.atime),
                        "ctime_utc": format_utc(meta.ctime),
                        "crtime_utc": format_utc(meta.crtime),
                        "image_bytes": image_bytes
                    }
            except Exception as e:
                print(f"[COLLECT][WARN] Gagal membaca {full_path}: {e}")
def stream_images_from_disk(image_path):
    """
    Generator utama Modul 1 (Collect).
    Membuka disk image secara read-only dan mengalirkan record gambar satu per satu.
    """
    img_info = open_disk_image(image_path)

    # 1. Coba baca tabel partisi (MBR / GPT)
    try:
        volume_info = pytsk3.Volume_Info(img_info)
        block_size = getattr(volume_info.info, "block_size", 512) or 512

        for part in volume_info:
            desc = part.desc.decode("utf-8", errors="replace")
            print(f"[DEBUG] Partisi {part.addr}: {desc} | Start: {part.start} | Len: {part.len} | Flags: {part.flags}")

            # Cek partisi yang dialokasikan (abaikan Unallocated / Meta / Primary Table)
            if (part.flags & pytsk3.TSK_VS_PART_FLAG_ALLOC) and part.len > 100:
                try:
                    offset = part.start * block_size
                    fs_info = pytsk3.FS_Info(img_info, offset=offset)
                    root_dir = fs_info.open_dir(path="/")
                    yield from _walk_directory(fs_info, root_dir, part.addr)
                except Exception as e:
                    print(f"[DEBUG] Partisi {part.addr} dilewati (bukan filesystem valid): {e}")
                    continue
        return  # Selesai membaca dari tabel partisi
    except Exception as e:
        print(f"[DEBUG] Tidak ada tabel partisi ({e}), mencoba mode single-partition...")

    # 2. Fallback: disk image berupa single partition tanpa tabel partisi
    fs_info = pytsk3.FS_Info(img_info)
    root_dir = fs_info.open_dir(path="/")
    yield from _walk_directory(fs_info, root_dir, part_index=0)

# uji coba
if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Penggunaan: python modules/collect.py <path_ke_disk_image.raw>")
        sys.exit(1)

    target_image = sys.argv[1]
    print(f"[*] Memindai disk image (read-only): {target_image}\n")

    total_found = 0
    for record in stream_images_from_disk(target_image):
        total_found += 1
        mismatch_flag = " [MISMATCH EXT!]" if record["extension_mismatch"] else ""
        print(
            f"[{total_found:03d}] {record['detected_format']:<6} | "
            f"{record['size_bytes']:>8} B | "
            f"mtime: {record['mtime_utc']} | "
            f"{record['file_path']}{mismatch_flag}"
        )

    print(f"\n[*] Selesai. Total gambar ditemukan: {total_found}")