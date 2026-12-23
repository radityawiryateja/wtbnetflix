"""Pakai: python patch.py nama_script_kamu.py"""
import re
import shutil
import sys

path = sys.argv[1]
src = open(path, encoding="utf-8").read().replace("\r\n", "\n")


def posisi(teks):
    i = src.find(teks)
    if i < 0:
        sys.exit(f"Gagal: bagian '{teks}' tidak ketemu. File tidak diubah.")
    return i


def awal_blok(judul):
    return src.rfind("# =====", 0, posisi(judul))


def potong(a, b, ganti=""):
    global src
    src = src[:a] + ganti + src[b:]


def tukar(lama, baru):
    global src
    posisi(lama)
    src = src.replace(lama, baru, 1)


potong(posisi("default_netflix ="), awal_blok("# 3a."))
potong(awal_blok("# 3b."), awal_blok("# 4. HELPER"))
potong(awal_blok("# 7. AUTO-COMMENT"), awal_blok("# 8. RUNNER"),
       "import dinamis\ndinamis.pasang(sys.modules[__name__])\n\n")
src = re.sub(r"(?m)^(TARGET_BASES_\w+|ALL_TARGET_BASES) = .*\n", "", src)
tukar("import asyncio\n", "import asyncio\nimport sys\n")
tukar("    tasks = [run_client_forever(u", "    await dinamis.mulai()\n\n    tasks = [run_client_forever(u")
# command jangan ikut diteruskan ke buyer
tukar("    if not event.is_reply: return\n",
      "    if not event.is_reply or (event.raw_text or '').startswith('/'): return\n")
# /grupid hanya untuk owner
tukar("pattern=r'^/grupid$'))", "pattern=r'^/grupid$', from_users=[5760818847, 6085456747]))")

compile(src, path, "exec")
shutil.copy(path, path + ".bak")
open(path, "w", encoding="utf-8").write(src)
print("Sukses. Backup:", path + ".bak")
