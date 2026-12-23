"""Base & keyword dinamis: Supabase + cache RAM + command Telegram + auto komen."""
import asyncio
import random
import re
import sys
import time

from telethon import events, utils, Button
from telethon.extensions import html
from telethon.tl.functions.channels import GetFullChannelRequest
from telethon.tl.types import PeerChannel, MessageMediaWebPage
from telethon.errors.rpcerrorlist import (
    FloodWaitError, SlowModeWaitError, ChatWriteForbiddenError,
    UserBannedInChannelError, FileReferenceExpiredError,
)

ADDON_DEFAULT = ("Sini nder, fast process lagi on (bisa liat last seen {username}). "
                 "Kalau ada kendala, fast fixing no cacicu.")
REFRESH_DETIK = 300

m = None            # modul script utama
BASES = {}          # base_id -> row
KEYWORDS = {}       # base_id (0 = global) -> {keyword: row}
NEGATIVES = []
TEMPLATES = {}      # (ubot_idx, link) -> pesan template
SUDAH = {}          # post yang sudah diproses (anti dobel)
TASKS = set()


def latar(coro):
    t = asyncio.create_task(coro)
    TASKS.add(t)
    t.add_done_callback(TASKS.discard)


def pola(kata):
    return re.compile(
        r'(?<!\w)' + re.escape(kata).replace(r'\ ', r'\W+(?:\w+\W+){0,3}') + r'(?!\w)',
        re.IGNORECASE)


async def db(fn):
    return await asyncio.to_thread(lambda: fn(m.supabase).execute())


async def muat():
    """Ambil semua data lalu tukar cache sekaligus. Kalau gagal, cache lama tetap dipakai."""
    b = (await db(lambda s: s.table("komen_bases").select("*"))).data
    k = (await db(lambda s: s.table("komen_keywords").select("*"))).data
    kw = {}
    for row in k:
        row["pola"] = pola(row["keyword"])
        kw.setdefault(row["base_id"], {})[row["keyword"]] = row
    BASES.clear()
    BASES.update({r["base_id"]: r for r in b})
    KEYWORDS.clear()
    KEYWORDS.update(kw)


async def daftar_comsect(base_id):
    """Daftarkan grup diskusi supaya notif reply tetap jalan setelah restart."""
    try:
        full = await m.listener(GetFullChannelRequest(base_id))
        linked = full.full_chat.linked_chat_id
        if linked:
            m.ALLOWED_COMSECT_GROUPS.add(utils.get_peer_id(PeerChannel(linked)))
    except Exception as e:
        print(f"[!] Gagal cek grup diskusi {base_id}: {e}")


async def refresh_berkala():
    while True:
        await asyncio.sleep(REFRESH_DETIK)
        try:
            await muat()
        except Exception as e:
            print(f"[Supabase] Refresh gagal, pakai cache lama: {e}")


async def mulai():
    # StringSession tidak menyimpan entity, jadi panaskan dulu
    for i, u in enumerate(m.ubots, 1):
        try:
            await u.get_dialogs()
        except Exception as e:
            print(f"[!] Userbot {i} gagal load dialog: {e}")
    try:
        await muat()
        print(f"✅ Cache: {len(BASES)} base, {sum(map(len, KEYWORDS.values()))} keyword.")
    except Exception as e:
        print(f"❌ Gagal load Supabase (dicoba lagi berkala): {e}")
    for base_id in list(BASES):
        await daftar_comsect(base_id)
    latar(refresh_berkala())


# ---------------- DETEKSI ----------------
def bersih(s):
    return s.replace("\ufe0f", "").lstrip(" \t\r\n\u200b\u200e\u2060")


def potong_prefix(text, prefixes):
    """Kembalikan isi pesan tanpa prefix, atau None kalau tidak cocok."""
    t = bersih(text)
    for raw in sorted(prefixes, key=len, reverse=True):
        if raw == "*":
            return t
        p = bersih(raw).rstrip(".! ") or bersih(raw)
        if not p or t[:len(p)].lower() != p.lower():
            continue
        sisa = t[len(p):]
        # "money" cocok dengan "money." / "money!" tapi tidak dengan "moneyfess"
        if (p[-1].isalnum() or p[-1] == "_") and re.match(r'\w', sisa):
            continue
        return sisa.lstrip(" .!,:;|-?\r\n")
    return None


def cek(text, base):
    """-> (status, alasan, isi, row_keyword). status: diam / skip / ok"""
    if not text or len(text) > base["max_len"]:
        return "diam", "kosong / kepanjangan", "", None
    if re.search(r'@[a-zA-Z0-9_]+', text):
        return "diam", "ada @username", "", None
    isi = potong_prefix(text, base["prefixes"])
    if isi is None:
        return "diam", "prefix tidak cocok", "", None
    if base["filter_iklan"] and any(a in isi.lower() for a in m.ANTI_ADS_WORDS):
        return "diam", "iklan", isi, None
    rules = {**KEYWORDS.get(0, {}), **KEYWORDS.get(base["base_id"], {})}
    cocok = [r for r in rules.values() if r["pola"].search(isi)]
    if not cocok:
        return "diam", "tidak ada keyword", isi, None
    produk = sorted({r["produk"] for r in cocok})
    if len(produk) > 1:
        return "skip", f"lebih dari 1 produk: {', '.join(produk)}", isi, cocok[0]
    if base["ketat"]:
        for neg, p in NEGATIVES:
            if p.search(isi):
                return "skip", f"kata negatif `{neg}`", isi, cocok[0]
    return "ok", "", isi, cocok[0]


# ---------------- KIRIM ----------------
async def template(idx, link):
    key = (idx, link)
    if key not in TEMPLATES:
        chat_id, msg_id = m.parse_link(link)
        msg = await m.ubots[idx].get_messages(chat_id, ids=msg_id) if chat_id else None
        if not msg:
            return None
        TEMPLATES[key] = msg
    return TEMPLATES[key]


async def kirim(idx, link, base, post_id, emoji):
    sender = m.ubots[idx]
    for percobaan in (1, 2):
        src = await template(0, link)
        if not src:
            raise ValueError(f"template tidak ditemukan: {link}")
        media = src.media if not isinstance(src.media, MessageMediaWebPage) else None
        if media and idx:
            # file reference beda per akun: tiap ubot ambil medianya sendiri
            src = await template(idx, link)
            if not src:
                raise ValueError("ubot ini tidak bisa baca channel template")
            media = src.media
        teks = html.unparse(src.message, src.entities)
        for kunci, jenis in (("{username}", "username"), ("{bot}", "order"), ("{botdecav}", "botdecav")):
            teks = teks.replace(kunci, await m.get_manual_tag(sender, idx, not base["titik"], jenis))
        if emoji:
            teks += f" {emoji}"
        try:
            return await sender.send_message(
                base["base_id"], teks, file=media, comment_to=post_id,
                parse_mode="html", link_preview=False)
        except FileReferenceExpiredError:
            TEMPLATES.pop((idx, link), None)
            if percobaan == 2:
                raise


async def addon_reply(idx, base, comment):
    try:
        await asyncio.sleep(1.5)
        teks = base["teks_addon"] or ADDON_DEFAULT
        teks = teks.replace("{username}", await m.get_manual_tag(
            m.ubots[idx], idx, not base["titik"], "username"))
        pesan = await m.ubots[idx].send_message(
            comment.chat_id, teks, reply_to=comment.id, link_preview=False)
        if len(m.ADDON_MSG_MAP) > 5000:
            m.ADDON_MSG_MAP.clear()
        m.ADDON_MSG_MAP[comment.id] = pesan.id
    except Exception as e:
        print(f"[!] Gagal kirim add-on: {e}")


async def log(teks, simpan=None, data=None, **kw):
    try:
        pesan = await m.bot.send_message(
            m.LOG_GROUP_ID, teks, reply_to=m.LOG_TOPIC_ID, link_preview=False, **kw)
        if simpan is not None:
            if len(simpan) > 5000:
                simpan.clear()
            simpan[pesan.id] = data
    except Exception as e:
        print(f"[!] Gagal kirim log: {e}")


async def auto_komen(event):
    base = BASES.get(event.chat_id)
    if not base or not base["aktif"] or not await m.is_auto_komen_active():
        return
    if base["signs"]:
        sign = (event.message.post_author or "").lower()
        if not any(s.lower() in sign for s in base["signs"]):
            return
    text = event.message.message or ""
    status, alasan, isi, row = cek(text, base)
    if status == "diam":
        return
    key = (event.chat_id, event.message.id)
    if key in SUDAH:
        return
    if len(SUDAH) > 5000:
        SUDAH.clear()
    SUDAH[key] = True

    chat = await event.get_chat()
    slug = chat.username if getattr(chat, "username", None) else "c/" + str(event.chat_id).replace("-100", "")
    post_link = f"https://t.me/{slug}/{event.message.id}"

    if status == "skip":
        latar(log(
            f"⚠️ **SKIP MENFESS**\n📍 `{event.chat_id}`\n🔗 {post_link}\n🚫 {alasan}\n\n__{text}__",
            m.SKIP_LOG_MAP, {"base_chat_id": event.chat_id, "post_msg_id": event.message.id}))
        return

    link = row["link"]
    if row["link_seller"] and re.search(r'\b(as s|as seller|seller only)\b', isi, re.IGNORECASE):
        link = row["link_seller"]
    emojis = m.extract_emojis(isi)
    emoji = emojis[0] if len(emojis) == 1 else None
    await asyncio.sleep(random.uniform(0.5, 0.7))

    n = len(m.ubots)
    start = m.CURRENT_UBOT_INDEX % n
    m.CURRENT_UBOT_INDEX = (start + 1) % n   # pesan giliran sebelum await
    comment, gagal = None, ""
    for i in range(n):
        idx = (start + i) % n
        if m.is_ubot_muted_in_base(event.chat_id, idx):
            continue
        try:
            comment = await kirim(idx, link, base, event.message.id, emoji)
            if i:
                m.CURRENT_UBOT_INDEX = (idx + 1) % n
            break
        except (FloodWaitError, SlowModeWaitError) as e:
            m.mark_ubot_muted_in_base(event.chat_id, idx, duration=e.seconds)
        except (ChatWriteForbiddenError, UserBannedInChannelError):
            m.mark_ubot_muted_in_base(event.chat_id, idx)
            latar(log(f"🔇 **Userbot {idx+1} ke-mute/ban** di `{event.chat_id}`, di-skip 6 jam."))
        except Exception as e:
            gagal = f"Userbot {idx+1}: {e}"
            print(f"[❌ KIRIM] {gagal}")

    if not comment:
        latar(log(f"❌ **Komen gagal.** {post_link}\n{gagal or 'Semua userbot limit/mute.'}"))
        return

    m.ALLOWED_COMSECT_GROUPS.add(comment.chat_id)
    if row["addon"] and base["addon"]:
        latar(addon_reply(idx, base, comment))
    latar(log(
        f"✅ **BERHASIL KOMEN!**\n🤖 Userbot {idx+1}\n📍 `{event.chat_id}`\n"
        f"🔗 {post_link}?comment={comment.id}\n🔑 `{row['produk']}`\n\n__{text}__",
        m.COMMENT_LOG_MAP,
        {"ubot_idx": idx, "target_chat_id": comment.chat_id, "target_msg_id": comment.id},
        buttons=[Button.inline("🗑 Hapus Komen", data=f"del_{idx}_{comment.chat_id}_{comment.id}".encode())]))


# ---------------- COMMAND ----------------
BANTUAN = """**BASE**
`/base` daftar base
`/addbase <id|@username>`
`/delbase <id|@username>`
`/baseset <base> <opsi> <nilai>`
  aktif | iklan | ketat | titik | addon : `on/off`
  prefix : `money | 💰` (`*` semua, `off` kosongkan)
  sign : `basewib | wtb` atau `off`
  teksaddon : teks bebas, boleh `{username}`, atau `default`
  max : angka, nama : teks

**KEYWORD** (`base` opsional, kosong = global)
`/kw [base]`
`/addkw keyword | produk | link | base`
`/setseller keyword | link atau off | base`
`/delkw keyword | base`
`/kwaddon keyword/produk | on/off | base`

`/tes <base> | <pesan>` simulasi tanpa komen
`/reload` muat ulang cache & template"""


def cari_base(arg):
    a = arg.strip().lstrip("@").lower()
    for bid, b in BASES.items():
        if a == str(bid) or a == b["nama"].lstrip("@").lower():
            return bid
    raise ValueError(f"Base '{arg}' tidak ditemukan, cek /base")


def onoff(v):
    if v.lower() not in ("on", "off"):
        raise ValueError("Nilai harus on atau off")
    return v.lower() == "on"


def daftar(v):
    return [] if v.lower() == "off" else [x.strip() for x in v.split("|") if x.strip()]


def cek_link(link):
    if not m.parse_link(link)[0]:
        raise ValueError("Link harus seperti https://t.me/c/xxxx/12")
    return link


async def jalankan(cmd, arg):
    bagian = [x.strip() for x in arg.split("|")]

    def base_opsional(i):
        return cari_base(bagian[i]) if len(bagian) > i and bagian[i] else 0

    if cmd == "help":
        return BANTUAN
    if cmd == "reload":
        await muat()
        TEMPLATES.clear()
        return "✅ Cache dimuat ulang."
    if cmd == "base":
        out = []
        for bid, b in BASES.items():
            flag = " ".join(f"{k}:{'on' if b[c] else 'off'}" for k, c in (
                ("aktif", "aktif"), ("iklan", "filter_iklan"), ("ketat", "ketat"),
                ("titik", "titik"), ("addon", "addon")))
            out.append(f"📍 `{bid}` {b['nama']}\n{flag} max:{b['max_len']}\n"
                       f"prefix: {' | '.join(b['prefixes']) or '⚠️ KOSONG (tidak komen)'}\n"
                       f"sign: {' | '.join(b['signs']) or '-'}")
        return "\n\n".join(out) or "Belum ada base."
    if cmd == "addbase":
        a = arg.strip()
        ent = await m.listener.get_entity(int(a) if a.lstrip("-").isdigit() else a)
        bid = utils.get_peer_id(ent)
        nama = f"@{ent.username}" if getattr(ent, "username", None) else getattr(ent, "title", "")
        await db(lambda s: s.table("komen_bases").upsert({"base_id": bid, "nama": nama}))
        await muat()
        await daftar_comsect(bid)
        return (f"✅ Base `{bid}` ditambahkan.\nSet prefix dulu: `/baseset {bid} prefix money`\n"
                "Pastikan semua userbot sudah join base & grup diskusinya, lalu restart bot "
                "kalau ada userbot yang gagal kirim.")
    if cmd == "delbase":
        bid = cari_base(arg)
        await db(lambda s: s.table("komen_keywords").delete().eq("base_id", bid))
        await db(lambda s: s.table("komen_bases").delete().eq("base_id", bid))
        await muat()
        return f"✅ Base `{bid}` dihapus."
    if cmd == "baseset":
        p = arg.split(maxsplit=2)
        if len(p) < 3:
            raise ValueError("Format: /baseset <base> <opsi> <nilai>")
        bid, opsi, v = cari_base(p[0]), p[1].lower(), p[2].strip()
        kolom = {"aktif": "aktif", "iklan": "filter_iklan", "ketat": "ketat",
                 "titik": "titik", "addon": "addon"}
        if opsi in kolom:
            data = {kolom[opsi]: onoff(v)}
        elif opsi == "prefix":
            data = {"prefixes": daftar(v)}
        elif opsi == "sign":
            data = {"signs": daftar(v)}
        elif opsi == "teksaddon":
            data = {"teks_addon": None if v.lower() == "default" else v}
        elif opsi == "max":
            data = {"max_len": int(v)}
        elif opsi == "nama":
            data = {"nama": v}
        else:
            raise ValueError("Opsi tidak dikenal, cek /help")
        await db(lambda s: s.table("komen_bases").update(data).eq("base_id", bid))
        await muat()
        return f"✅ `{bid}` {opsi} diubah."
    if cmd == "kw":
        hanya = cari_base(arg) if arg.strip() else None
        grup = {}
        for bid, rows in KEYWORDS.items():
            if hanya is not None and bid not in (0, hanya):
                continue
            for r in rows.values():
                grup.setdefault((bid, r["produk"], r["link"], r["addon"]), []).append(r["keyword"])
        return "\n\n".join(
            f"**{p}** ({'global' if b == 0 else b}) addon:{'on' if a else 'off'}\n"
            f"`{', '.join(k)}`\n{l}" for (b, p, l, a), k in sorted(grup.items())
        ) or "Belum ada keyword."
    if cmd == "addkw":
        if len(bagian) < 3 or not all(bagian[:3]):
            raise ValueError("Format: /addkw keyword | produk | link | base(opsional)")
        row = {"keyword": bagian[0].lower(), "produk": bagian[1].lower(),
               "link": cek_link(bagian[2]), "base_id": base_opsional(3)}
        await db(lambda s: s.table("komen_keywords").upsert(row))
        await muat()
        bentrok = [n for n, p in NEGATIVES if p.search(row["keyword"])]
        warn = (f"\n⚠️ Mengandung kata negatif `{', '.join(bentrok)}`, akan selalu di-skip "
                "di base yang ketat:on." if bentrok else "")
        return f"✅ Keyword `{row['keyword']}` disimpan.{warn}"
    if cmd in ("setseller", "delkw", "kwaddon"):
        target = bagian[0].lower()
        if not target:
            raise ValueError("Keyword belum diisi")
        if cmd == "delkw":
            bid = base_opsional(1)
            res = await db(lambda s: s.table("komen_keywords").delete()
                           .eq("keyword", target).eq("base_id", bid))
        else:
            if len(bagian) < 2:
                raise ValueError("Format kurang, cek /help")
            bid = base_opsional(2)
            if cmd == "setseller":
                link = None if bagian[1].lower() == "off" else cek_link(bagian[1])
                res = await db(lambda s: s.table("komen_keywords").update({"link_seller": link})
                               .eq("keyword", target).eq("base_id", bid))
            else:
                nyala = onoff(bagian[1])
                kunci = [(b, k) for b, rows in KEYWORDS.items() for k, r in rows.items()
                         if target in (k, r["produk"]) and (not bid or b == bid)]
                for b, k in kunci:
                    await db(lambda s: s.table("komen_keywords").update({"addon": nyala})
                             .eq("keyword", k).eq("base_id", b))
                await muat()
                return f"✅ Addon diubah di {len(kunci)} keyword."
        await muat()
        return f"✅ Selesai ({len(res.data)} baris)."
    if cmd == "tes":
        p = arg.split("|", 1)
        if len(p) < 2:
            raise ValueError("Format: /tes <base> | <pesan>")
        base = BASES[cari_base(p[0])]
        status, alasan, isi, row = cek(p[1].strip(), base)
        hasil = f"Status: **{status}** {alasan}\nIsi setelah prefix: `{isi}`"
        if row:
            hasil += f"\nProduk: `{row['produk']}`\nAddon: {'ya' if row['addon'] and base['addon'] else 'tidak'}"
        return hasil + "\n_(sign, status aktif & /off tidak ikut dites)_"


async def perintah(event):
    try:
        hasil = await jalankan(event.pattern_match.group(1).lower(),
                               (event.pattern_match.group(2) or "").strip())
    except Exception as e:
        hasil = f"❌ {e}"
    while hasil:
        potong = len(hasil) if len(hasil) <= 3800 else (hasil.rfind("\n", 0, 3800) + 1 or 3800)
        await event.reply(hasil[:potong], link_preview=False)
        hasil = hasil[potong:]


def pasang(modul):
    global m
    m = modul
    NEGATIVES[:] = [(n, pola(n)) for n in m.NEGATIVE_PREFIXES]
    m.listener.add_event_handler(auto_komen, events.NewMessage(incoming=True))
    m.bot.add_event_handler(perintah, events.NewMessage(
        chats=m.ADMIN_GROUP_ID,
        pattern=r'(?s)^/(help|reload|base|addbase|delbase|baseset|kw|addkw|setseller|delkw|kwaddon|tes)'
                r'(?:@\w+)?(?:\s+(.*))?$'))
    import menu
    menu.pasang(sys.modules[__name__])
