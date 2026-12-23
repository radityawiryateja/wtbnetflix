"""Menu tombol untuk mengatur base & keyword. Buka dengan /menu."""
from telethon import events, Button

d = None          # modul dinamis
AKSI = {}         # data tombol (maks 64 byte) -> (fungsi, argumen)
TUNGGU = {}       # id pesan pertanyaan -> (user_id, lanjutan)
nomor = 0
PER_HALAMAN = 20


def tombol(label, fungsi, *arg):
    global nomor
    nomor += 1
    if len(AKSI) > 3000:
        AKSI.pop(next(iter(AKSI)))
    data = f"m:{nomor}".encode()
    AKSI[data] = (fungsi, arg)
    return Button.inline(label, data)


def tanda(nilai):
    return "✅" if nilai else "❌"


async def tanya(event, teks, lanjut):
    pesan = await event.respond(f"✏️ {teks}\n\n**Balas (reply) pesan ini.** Ketik `batal` untuk membatalkan.")
    TUNGGU[pesan.id] = (event.sender_id, lanjut)


async def utama():
    return "⚙️ **Menu Auto Komen**", [
        [tombol("📍 Base", daftar_base), tombol("🔑 Keyword", pilih_lingkup)],
        [tombol("🔄 Reload", reload)]]


async def reload(event):
    await d.jalankan("reload", "")
    return await utama()


# ---------- BASE ----------
async def daftar_base(event=None):
    baris = [[tombol(f"{tanda(b['aktif'])} {b['nama'] or bid}", halaman_base, bid)]
             for bid, b in d.BASES.items()]
    baris.append([tombol("➕ Tambah base", tambah_base), tombol("⬅️ Kembali", home)])
    return "📍 **Pilih base**", baris


async def home(event):
    return await utama()


async def tambah_base(event):
    async def lanjut(ev, teks):
        await ev.reply(await d.jalankan("addbase", teks))
        return await daftar_base()
    await tanya(event, "Kirim ID atau @username base.", lanjut)


async def halaman_base(event, bid):
    b = d.BASES.get(bid)
    if not b:
        return await daftar_base()
    teks = (f"📍 **{b['nama'] or bid}** `{bid}`\n\n"
            f"Prefix: {' | '.join(b['prefixes']) or '⚠️ kosong (tidak komen)'}\n"
            f"Sign admin: {' | '.join(b['signs']) or '-'}\n"
            f"Maks karakter: {b['max_len']}\n"
            f"Teks addon: {b['teks_addon'] or '(default)'}")
    sakelar = [("Aktif", "aktif", "aktif"), ("Filter iklan", "iklan", "filter_iklan"),
               ("Mode ketat", "ketat", "ketat"), ("Tag @.", "titik", "titik"),
               ("Addon", "addon", "addon")]
    t = [tombol(f"{tanda(b[kolom])} {label}", ganti_base, bid, opsi, "off" if b[kolom] else "on")
         for label, opsi, kolom in sakelar]
    baris = [t[0:2], t[2:4], t[4:]]
    baris += [
        [tombol("Ubah prefix", isi_base, bid, "prefix", "Kirim prefix, pisahkan dengan |  contoh: money | 💰\n`*` = semua pesan, `off` = kosongkan"),
         tombol("Ubah sign", isi_base, bid, "sign", "Kirim sign, contoh: basewib | wtb  (atau `off`)")],
        [tombol("Teks addon", isi_base, bid, "teksaddon", "Kirim teks addon (boleh pakai {username}), atau `default`"),
         tombol("Maks karakter", isi_base, bid, "max", "Kirim angka, contoh: 200")],
        [tombol("🧪 Tes pesan", tes, bid), tombol("🗑 Hapus", yakin_base, bid)],
        [tombol("⬅️ Kembali", daftar_base)]]
    return teks, baris


async def ganti_base(event, bid, opsi, nilai):
    await d.jalankan("baseset", f"{bid} {opsi} {nilai}")
    return await halaman_base(event, bid)


async def isi_base(event, bid, opsi, pertanyaan):
    async def lanjut(ev, teks):
        await d.jalankan("baseset", f"{bid} {opsi} {teks}")
        return await halaman_base(ev, bid)
    await tanya(event, pertanyaan, lanjut)


async def tes(event, bid):
    async def lanjut(ev, teks):
        await ev.reply(await d.jalankan("tes", f"{bid} | {teks}"))
    await tanya(event, "Kirim contoh pesan menfess.", lanjut)


async def yakin_base(event, bid):
    return f"Hapus base `{bid}` beserta keyword khususnya?", [
        [tombol("Ya, hapus", hapus_base, bid), tombol("Batal", halaman_base, bid)]]


async def hapus_base(event, bid):
    await d.jalankan("delbase", str(bid))
    return await daftar_base()


# ---------- KEYWORD ----------
def nama_lingkup(bid):
    return "Global" if not bid else (d.BASES.get(bid, {}).get("nama") or str(bid))


async def pilih_lingkup(event):
    baris = [[tombol("🌐 Global (semua base)", daftar_kw, 0, 0)]]
    baris += [[tombol(nama_lingkup(bid), daftar_kw, bid, 0)] for bid in d.BASES]
    baris.append([tombol("⬅️ Kembali", home)])
    return "🔑 **Keyword untuk mana?**", baris


async def daftar_kw(event, bid, hal):
    rows = d.KEYWORDS.get(bid, {})
    kunci = sorted(rows, key=lambda k: (rows[k]["produk"], k))
    hal = max(0, min(hal, (len(kunci) - 1) // PER_HALAMAN))
    isi = [tombol(k, halaman_kw, bid, k) for k in kunci[hal * PER_HALAMAN:(hal + 1) * PER_HALAMAN]]
    baris = [isi[i:i + 2] for i in range(0, len(isi), 2)]
    nav = []
    if hal:
        nav.append(tombol("◀️", daftar_kw, bid, hal - 1))
    if (hal + 1) * PER_HALAMAN < len(kunci):
        nav.append(tombol("▶️", daftar_kw, bid, hal + 1))
    if nav:
        baris.append(nav)
    for produk in sorted({r["produk"] for r in rows.values()}):
        nyala = all(r["addon"] for r in rows.values() if r["produk"] == produk)
        baris.append([tombol(f"{tanda(nyala)} Addon semua {produk}", addon_produk, bid, produk, not nyala)])
    baris.append([tombol("➕ Tambah keyword", tambah_kw, bid), tombol("⬅️ Kembali", pilih_lingkup)])
    return f"🔑 **{nama_lingkup(bid)}**: {len(kunci)} keyword", baris


async def ubah_kw(bid, kolom, nilai, data):
    await d.db(lambda s: s.table("komen_keywords").update(data).eq(kolom, nilai).eq("base_id", bid))
    await d.muat()


async def addon_produk(event, bid, produk, nyala):
    await ubah_kw(bid, "produk", produk, {"addon": nyala})
    return await daftar_kw(event, bid, 0)


async def halaman_kw(event, bid, kw):
    r = d.KEYWORDS.get(bid, {}).get(kw)
    if not r:
        return await daftar_kw(event, bid, 0)
    teks = (f"🔑 `{kw}` ({nama_lingkup(bid)})\nProduk: {r['produk']}\n"
            f"Link: {r['link']}\nLink seller: {r['link_seller'] or '-'}")
    return teks, [
        [tombol(f"{tanda(r['addon'])} Addon", addon_kw, bid, kw, not r["addon"])],
        [tombol("Ubah link", isi_link, bid, kw, "link"),
         tombol("Link seller", isi_link, bid, kw, "link_seller")],
        [tombol("🗑 Hapus", yakin_kw, bid, kw), tombol("⬅️ Kembali", daftar_kw, bid, 0)]]


async def addon_kw(event, bid, kw, nyala):
    await ubah_kw(bid, "keyword", kw, {"addon": nyala})
    return await halaman_kw(event, bid, kw)


async def isi_link(event, bid, kw, kolom):
    async def lanjut(ev, teks):
        hapus = kolom == "link_seller" and teks.lower() == "off"
        await ubah_kw(bid, "keyword", kw, {kolom: None if hapus else d.cek_link(teks)})
        return await halaman_kw(ev, bid, kw)
    await tanya(event, "Kirim link template (https://t.me/c/...)"
                + (", atau `off`" if kolom == "link_seller" else ""), lanjut)


async def yakin_kw(event, bid, kw):
    return f"Hapus keyword `{kw}`?", [
        [tombol("Ya, hapus", hapus_kw, bid, kw), tombol("Batal", halaman_kw, bid, kw)]]


async def hapus_kw(event, bid, kw):
    await d.jalankan("delkw", f"{kw} | {bid or ''}")
    return await daftar_kw(event, bid, 0)


async def tambah_kw(event, bid):
    async def minta_kw(ev, kw):
        async def minta_produk(ev2, produk):
            async def minta_link(ev3, link):
                await ev3.reply(await d.jalankan("addkw", f"{kw} | {produk} | {link} | {bid or ''}"))
                return await daftar_kw(ev3, bid, 0)
            await tanya(ev2, "Kirim link template.", minta_link)
        await tanya(ev, "Nama produknya? (alias pakai nama yang sama, contoh: teleprem)", minta_produk)
    await tanya(event, "Kirim keyword barunya.", minta_kw)


# ---------- HANDLER ----------
async def buka(event):
    teks, baris = await utama()
    await event.reply(teks, buttons=baris)


async def diklik(event):
    if event.chat_id != d.m.ADMIN_GROUP_ID:
        return
    aksi = AKSI.get(event.data)
    if not aksi:
        return await event.answer("Menu kedaluwarsa, ketik /menu lagi.", alert=True)
    fungsi, arg = aksi
    try:
        await event.answer()
        hasil = await fungsi(event, *arg)
        if hasil:
            await event.edit(hasil[0], buttons=hasil[1], link_preview=False)
    except Exception as e:
        await event.respond(f"❌ {e}")


async def dijawab(event):
    item = TUNGGU.get(event.reply_to_msg_id)
    if not item or item[0] != event.sender_id:
        return
    del TUNGGU[event.reply_to_msg_id]
    teks = (event.raw_text or "").strip()
    if not teks or teks.lower() == "batal":
        return await event.reply("Dibatalkan.")
    try:
        hasil = await item[1](event, teks)
        if hasil:
            await event.reply(hasil[0], buttons=hasil[1], link_preview=False)
    except Exception as e:
        await event.reply(f"❌ {e}\nBuka /menu untuk coba lagi.")


def pasang(dinamis):
    global d
    d = dinamis
    bot, grup = d.m.bot, d.m.ADMIN_GROUP_ID
    bot.add_event_handler(buka, events.NewMessage(chats=grup, pattern=r'^/menu(?:@\w+)?$'))
    bot.add_event_handler(dijawab, events.NewMessage(chats=grup, func=lambda e: e.is_reply))
    bot.add_event_handler(diklik, events.CallbackQuery(pattern=b'^m:'))
