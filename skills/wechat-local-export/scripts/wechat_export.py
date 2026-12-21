#!/usr/bin/env python3
"""WeChat 4.x local group export -> Markdown + HTML (single-file, inline CSS).

This script reads the already-decrypted SQLite snapshot only. It never touches
the live WeChat container and never includes key material in the output.
"""
from __future__ import annotations

import argparse
import ctypes
import ctypes.util
import hashlib
import html as htmllib
import json
import re
import shutil
import sqlite3
import struct
import subprocess
import sys
import tempfile
import urllib.parse
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Shanghai")

# Verified against the live session/contact tables on 2026-12-15.
TARGETS = [
    {"name": "不要上头随意买！", "id": "57071701790@chatroom"},
    {"name": "育儿", "id": "57139516004@chatroom"},
    {"name": "主力让我极度乐观或悲观", "id": "57174309952@chatroom"},
    {"name": "不抗单！不逆势加仓！", "id": "58614387739@chatroom"},
    {"name": "AI", "id": "53483466549@chatroom"},
]

KIND_LABELS = {
    "text": "文本", "image": "图片", "system": "系统提示", "video": "视频",
    "sticker": "表情", "link": "链接", "quote": "引用回复",
    "record": "聊天记录", "voice": "语音", "file": "文件", "other": "其他",
}

# ---------------------------------------------------------------- zstd (WCDB_CT_* == 4)
_libzstd = None


def _zstd_lib():
    global _libzstd
    if _libzstd is None:
        lib = ctypes.CDLL("/opt/homebrew/lib/libzstd.1.dylib")
        lib.ZSTD_getFrameContentSize.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
        lib.ZSTD_getFrameContentSize.restype = ctypes.c_ulonglong
        lib.ZSTD_decompress.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t]
        lib.ZSTD_decompress.restype = ctypes.c_size_t
        lib.ZSTD_isError.argtypes = [ctypes.c_size_t]
        lib.ZSTD_isError.restype = ctypes.c_uint
        _libzstd = lib
    return _libzstd


def zstd_decompress(data: bytes) -> bytes:
    lib = _zstd_lib()
    n = lib.ZSTD_getFrameContentSize(data, len(data))
    if n >= (1 << 63):
        raise ValueError("zstd frame content size unknown")
    out = ctypes.create_string_buffer(n)
    r = lib.ZSTD_decompress(out, n, data, len(data))
    if lib.ZSTD_isError(r):
        raise ValueError("zstd decompress failed")
    return out.raw[:r]


def decode_field(value, ct):
    """Decode a WCDB message_content/source field to text."""
    if value is None:
        return ""
    if isinstance(value, bytes):
        if ct == 4:
            return zstd_decompress(value).decode("utf-8", "replace")
        return value.decode("utf-8", "replace")
    if isinstance(value, str):
        if ct == 4:
            return zstd_decompress(value.encode("utf-8", "surrogateescape")).decode("utf-8", "replace")
        return value
    return str(value)


# ---------------------------------------------------------------- inline formatting
_LINK_RE = re.compile(r'<_wc_custom_link_\s+([^>]*)>(.*?)</_wc_custom_link_>', re.S)
_SAFE_SCHEMES = ("http://", "https://", "wxwork://", "weixin://")


def segments(text):
    """Split WeChat inline custom-link markup into ('text', s) / ('link', label, href)."""
    out = []
    pos = 0
    for m in _LINK_RE.finditer(text or ""):
        if m.start() > pos:
            out.append(("text", text[pos:m.start()]))
        attrs, label = m.group(1), m.group(2)
        hm = re.search(r'href\s*=\s*"([^"]*)"', attrs)
        href = htmllib.unescape(hm.group(1)) if hm else ""
        if href and not href.lower().startswith(_SAFE_SCHEMES):
            href = ""
        out.append(("link", label, href))
        pos = m.end()
    if pos < len(text or ""):
        out.append(("text", text[pos:]))
    return out


def inline_html(text):
    parts = []
    for seg in segments(text):
        if seg[0] == "text":
            parts.append(htmllib.escape(seg[1], quote=True))
        else:
            _, label, href = seg
            lab = htmllib.escape(label, quote=True)
            if href:
                href_e = htmllib.escape(href, quote=True)
                parts.append('<a href="%s" rel="noreferrer noopener">%s</a>' % (href_e, lab))
            else:
                parts.append(lab)
    return "".join(parts)


def md_escape_text(s):
    s = s.replace("\\", "\\\\")
    s = re.sub(r'([*<>\[\]])', lambda m: "\\" + m.group(1), s)
    # Block syntax at the beginning of a line (headings, quotes, lists).
    s = re.sub(r'(?m)^([ \t]*)([#>]|[+-](?= )|\d+[.)](?= ))', lambda m: m.group(1) + "\\" + m.group(2), s)
    return s


def inline_md(text):
    parts = []
    for seg in segments(text):
        if seg[0] == "text":
            parts.append(md_escape_text(seg[1]))
        else:
            _, label, href = seg
            lab = md_escape_text(label).replace("\n", " ")
            if href:
                parts.append("[%s](<%s>)" % (lab, href.replace(">", "%3E")))
            else:
                parts.append(lab)
    return "".join(parts)


# ---------------------------------------------------------------- XML helpers
def parse_xml_lenient(text):
    try:
        return ET.fromstring(text)
    except ET.ParseError:
        # The top-message sysmsg contains an XML comment in an unexpected spot;
        # strip comments and try once more.
        cleaned = re.sub(r"<!--.*?-->", "", text, flags=re.S)
        try:
            return ET.fromstring(cleaned)
        except ET.ParseError:
            return None


def tag_text(root, path, default=""):
    el = root.find(path)
    if el is None:
        return default
    return "".join(el.itertext()) or default


def image_fields(text):
    """Return a few metadata fields from an <img> xml message if available."""
    m = re.search(r"<img\b([^>]*)>", text or "", re.S)
    if not m:
        return {}
    attrs = {}
    for am in re.finditer(r'([A-Za-z0-9_]+)\s*=\s*"([^"]*)"', m.group(1)):
        attrs[am.group(1)] = htmllib.unescape(am.group(2))
    return attrs


def appmsg_fields(text):
    """Parse an appmsg XML into a flat dict plus nested bits. None if not parseable."""
    root = parse_xml_lenient(text or "")
    if root is None:
        return None
    am = root.find(".//appmsg") if root.find(".//appmsg") is not None else root
    def field(name):
        el = am.find(name)
        if el is None:
            return ""
        return "".join(el.itertext())
    out = {k: field(k) for k in ("title", "des", "type", "url", "content", "appid")}
    refer = am.find("refermsg")
    if refer is not None:
        out["refer"] = {
            "type": tag_text(refer, "type"),
            "displayname": tag_text(refer, "displayname"),
            "content": tag_text(refer, "content"),
            "chatusr": tag_text(refer, "chatusr"),
            "svrid": tag_text(refer, "svrid"),
            "createtime": tag_text(refer, "createtime"),
        }
    return out


def system_display(text):
    """Human-readable text for local_type 10000 system messages."""
    s = (text or "").strip()
    if "<sysmsg" in s:
        root = parse_xml_lenient(s)
        if root is not None:
            typ = root.attrib.get("type", "")
            if typ == "revokemsg":
                c = tag_text(root, ".//revokemsg/content", "")
                return c or "撤回了一条消息"
            if typ == "mmchatroomtopmsg":
                nick = tag_text(root, ".//mmchatroomtopmsg/nickname", "")
                if nick:
                    return nick + " 置顶了一条群消息"
                return "群置顶消息已更新"
        # Fallback: strip tags, collapse whitespace.
        plain = re.sub(r"<[^>]+>", " ", s)
        plain = re.sub(r"\s+", " ", htmllib.unescape(plain)).strip()
        return plain or s
    return s


def refer_display(refer):
    typ = (refer.get("type") or "1").strip()
    content = refer.get("content") or ""
    if typ == "1":
        return content
    if typ == "3":
        return "[图片]"
    if typ == "43":
        return "[视频]"
    if typ == "47":
        return "[表情]"
    if typ == "49":
        app = appmsg_fields(content)
        if app:
            title = (app.get("title") or "").strip()
            if title:
                return title
            return "[应用消息]"
        return content if len(content) <= 200 else content[:200] + "…"
    return content


# ---------------------------------------------------------------- data loading
def open_ro(path):
    return sqlite3.connect(Path(path).as_uri() + "?mode=ro&immutable=1", uri=True)


def load_contacts(db_root):
    contacts = {}
    con = open_ro(db_root / "contact" / "contact.db")
    for username, remark, nick_name, alias in con.execute(
        "SELECT username, remark, nick_name, alias FROM contact"):
        contacts[username] = (remark or nick_name or alias or username)
    con.close()
    return contacts


def display_name(contacts, username):
    if not username:
        return ""
    return contacts.get(username) or username


# ---------------------------------------------------------------- media (V2 .dat)
_cc_cache = None


def _cc_lib():
    global _cc_cache
    if _cc_cache is None:
        lib = ctypes.CDLL(ctypes.util.find_library("System"))
        lib.CCCrypt.argtypes = [
            ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32,
            ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p,
            ctypes.c_char_p, ctypes.c_size_t,
            ctypes.c_char_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t),
        ]
        lib.CCCrypt.restype = ctypes.c_int32
        _cc_cache = lib
    return _cc_cache


def aes128_ecb_decrypt(data, key):
    if len(data) % 16:
        raise ValueError("AES-ECB data is not block aligned")
    out = ctypes.create_string_buffer(len(data))
    moved = ctypes.c_size_t(0)
    st = _cc_lib().CCCrypt(1, 0, 2, key, len(key), None, data, len(data),
                           out, len(data), ctypes.byref(moved))
    if st != 0 or moved.value != len(data):
        raise ValueError("CCCrypt failed: status %d" % st)
    return out.raw[:moved.value]


def _detect_image_type(blob):
    if blob[:3] == b"\xff\xd8\xff":
        return "jpg", "image/jpeg"
    if blob[:8] == b"\x89PNG\r\n\x1a\n":
        return "png", "image/png"
    if blob[:4] == b"GIF8":
        return "gif", "image/gif"
    if blob[:4] == b"RIFF" and blob[8:12] == b"WEBP":
        return "webp", "image/webp"
    if blob[:4] == b"wxgf":
        return "wxgf", "application/octet-stream"
    return None, None


def _image_size(blob):
    """Return (width, height) for JPEG/PNG, else (None, None)."""
    if blob[:8] == b"\x89PNG\r\n\x1a\n" and len(blob) >= 24:
        return struct.unpack(">II", blob[16:24])
    if blob[:3] == b"\xff\xd8\xff":
        i = 2
        n = len(blob)
        while i + 4 <= n:
            if blob[i] != 0xFF:
                i += 1
                continue
            marker = blob[i + 1]
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                i += 2
                continue
            seglen = struct.unpack(">H", blob[i + 2:i + 4])[0]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                          0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                if i + 9 <= n:
                    h, w = struct.unpack(">HH", blob[i + 5:i + 9])
                    return w, h
                break
            i += 2 + seglen
    return None, None


def derive_image_keys(account_dir):
    """Derive macOS WeChat 4.x V2 image keys from the kvcomm uin cache.

    uin -> aes_key = md5(str(uin) + wxid)[:16] (ASCII), xor_key = uin & 0xff.
    Validated against <md5>_t.dat and the four-hex wxid directory suffix.
    """
    account_dir = Path(account_dir)
    name = account_dir.name
    if "_" not in name:
        return None
    wxid, suffix = name.rsplit("_", 1)
    if not re.fullmatch(r"[0-9a-fA-F]{4}", suffix):
        return None
    docs = account_dir.parent.parent
    kv_dirs = [
        docs / "app_data" / "net" / "kvcomm",
        Path.home() / "Library/Containers/com.tencent.xinWeChat/Data/Documents/app_data/net/kvcomm",
        Path.home() / "Documents" / "app_data" / "net" / "kvcomm",
    ]
    candidates = set()
    for d in kv_dirs:
        try:
            for p in d.iterdir():
                mm = re.match(r"key_(\d+)_", p.name)
                if mm:
                    candidates.add(mm.group(1))
        except OSError:
            pass
    for uin in sorted(candidates, key=lambda x: (len(x), x)):
        if hashlib.md5(uin.encode()).hexdigest()[:4].lower() == suffix.lower():
            return {
                "uin": uin,
                "wxid": wxid,
                "aes_key": hashlib.md5((uin + wxid).encode()).hexdigest()[:16].encode("ascii"),
                "xor_key": int(uin) & 0xFF,
            }
    return None


def decrypt_v2_dat(data, aes_key, xor_key):
    """Decrypt a WeChat V2 image .dat: AES-128-ECB prefix + plain + XOR tail."""
    if data[:6] != b"\x07\x08V2\x08\x07":
        raise ValueError("not a V2 .dat")
    aes_size, xor_size = struct.unpack_from("<LL", data, 6)
    aligned = ((aes_size // 16) + 1) * 16
    if 15 + aligned + xor_size > len(data):
        raise ValueError("V2 sizes exceed file length")
    raw = aes128_ecb_decrypt(data[15:15 + aligned], aes_key)
    pad = raw[-1]
    if pad < 1 or pad > 16 or raw[-pad:] != bytes([pad]) * pad:
        raise ValueError("bad PKCS7 padding")
    plain = raw[:-pad]
    body = data[15 + aligned:len(data) - xor_size]
    tail = data[len(data) - xor_size:]
    return plain + body + bytes(b ^ xor_key for b in tail)


def convert_wxgf_to_jpeg(blob, out_path):
    """Transcode the HEVC still inside a WeChat wxgf container to a JPEG."""
    start = blob.find(b"\x00\x00\x00\x01\x40\x01")
    if start < 0:
        start = blob.find(b"\x00\x00\x00\x01")
    if start < 0:
        raise ValueError("no Annex-B start code in wxgf")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        for cand in ("/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg", "/usr/bin/ffmpeg"):
            if Path(cand).is_file():
                ffmpeg = cand
                break
    if not ffmpeg:
        raise FileNotFoundError("ffmpeg not found; wxgf cannot be transcoded")
    with tempfile.TemporaryDirectory(prefix="wxgf_") as td:
        src = Path(td) / "image.h265"
        src.write_bytes(blob[start:])
        p = subprocess.run(
            [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-f", "hevc",
             "-i", str(src), "-frames:v", "1", "-q:v", "2", str(out_path)],
            capture_output=True, timeout=120)
    if p.returncode != 0 or not out_path.is_file() or out_path.stat().st_size == 0:
        raise RuntimeError("ffmpeg wxgf transcode failed")
    return out_path


def load_image_key_file(path):
    """Load the saved image-key.json schema written by this toolchain.

    Expected keys: aes_key_ascii (16 ASCII chars), xor_key, uin, wxid.
    Returns a dict compatible with MediaContext.keys, or None if file missing.
    """
    p = Path(path)
    if not p.is_file():
        return None
    d = json.loads(p.read_text(encoding="utf-8"))
    a = d.get("aes_key_ascii") or d.get("aes_key")
    if isinstance(a, str) and a.startswith("0x"):
        a = bytes.fromhex(a[2:])
    if isinstance(a, str):
        a = a.encode("ascii")
    if not isinstance(a, (bytes, bytearray)) or len(a) < 16:
        raise ValueError("image-key.json missing a valid 16-byte AES key")
    return {
        "uin": str(d.get("uin", "")),
        "wxid": d.get("wxid", ""),
        "aes_key": bytes(a[:16]),
        "xor_key": int(d.get("xor_key", 0)) & 0xFF,
    }


class MediaContext:
    """Resolve, decrypt and store V2 images for one group."""

    def __init__(self, decrypted, account_dir, out_dir, group, image_key=None):
        self.decrypted = Path(decrypted)
        self.account_dir = Path(account_dir)
        self.out_dir = Path(out_dir)
        self.group = group
        self.media_dir = self.out_dir / "media" / (group.get("file_stem") or group["name"])
        self.dat_by_stem = {}
        attach = self.account_dir / "msg" / "attach" / hashlib.md5(group["id"].encode()).hexdigest()
        if attach.is_dir():
            for p in attach.rglob("*.dat"):
                self.dat_by_stem[p.stem] = p
        self.mr = open_ro(self.decrypted / "message" / "message_resource.db")
        row = self.mr.execute("SELECT rowid FROM ChatName2Id WHERE user_name=?", (group["id"],)).fetchone()
        self.chat_id = row[0] if row else None
        self.keys = image_key if image_key is not None else derive_image_keys(self.account_dir)
        self.exported = 0
        self.video_index = {}
        vdir = self.account_dir / "msg" / "video"
        if vdir.is_dir():
            for p in vdir.rglob("*"):
                if p.is_file():
                    self.video_index[p.stem] = p

    def _resource_md5(self, r):
        if self.chat_id is None:
            return None
        row = self.mr.execute(
            "SELECT packed_info FROM MessageResourceInfo WHERE chat_id=? AND message_local_id=? "
            "AND message_create_time=? AND message_svr_id=?",
            (self.chat_id, r["local_id"], r["create_time"], r["server_id"])).fetchone()
        if not row or not row[0]:
            return None
        m = re.search(rb"[0-9a-fA-F]{32}", row[0])
        return m.group(0).decode().lower() if m else None

    def resolve(self, r):
        if not self.keys:
            return {"error": "本机未找到可匹配的 kvcomm uin，未尝试解密图片"}
        md5 = self._resource_md5(r)
        if not md5:
            return {"error": "资源索引缺失（message_resource.db），媒体未导出"}
        stems = [s for s in (md5, md5 + "_h", md5 + "_t") if s in self.dat_by_stem]
        if not stems:
            return {"error": "未找到加密媒体文件 .dat，媒体未导出"}
        self.media_dir.mkdir(parents=True, exist_ok=True)
        thumb = None
        full = None
        for stem in stems:
            try:
                blob = decrypt_v2_dat(self.dat_by_stem[stem].read_bytes(),
                                      self.keys["aes_key"], self.keys["xor_key"])
            except Exception as e:
                continue
            ext, mime = _detect_image_type(blob)
            if ext is None:
                continue
            if ext == "wxgf":
                dest = self.media_dir / (md5 + ".wxgf")
                dest.write_bytes(blob)
                if not stem.endswith("_t") and full is None:
                    full = {"ext": "wxgf", "path": dest}
                continue
            dest = self.media_dir / (md5 + ("_t" if stem.endswith("_t") else "") + "." + ext)
            dest.write_bytes(blob)
            info = {"ext": ext, "path": dest, "w": _image_size(blob)[0], "h": _image_size(blob)[1]}
            if stem.endswith("_t"):
                thumb = info
            elif full is None:
                full = info
        if full and full["ext"] == "wxgf":
            try:
                jpg = self.media_dir / (md5 + ".jpg")
                convert_wxgf_to_jpeg(full["path"].read_bytes(), jpg)
                jb = jpg.read_bytes()
                w, h = _image_size(jb)
                full = {"ext": "jpg", "path": jpg, "w": w, "h": h, "transcoded": True}
            except Exception:
                pass
        display = None
        if full and full["ext"] != "wxgf":
            display = full
        elif thumb:
            display = thumb
        if not display:
            if full and full["ext"] == "wxgf":
                return {"error": "原图为 wxgf (HEVC)，没有可显示的缩略图；已另存 wxgf 文件"}
            return {"error": "图片 .dat 解密失败或被裁剪，媒体未导出"}
        self.exported += 1
        rel = display["path"].relative_to(self.out_dir).as_posix()
        wh = (" %d×%d" % (display["w"], display["h"])) if display.get("w") else ""
        bits = ["图片"]
        if display is full:
            if full.get("transcoded"):
                bits.append("原图%s（由微信 wxgf/HEVC 转码为 JPEG）" % wh)
            else:
                bits.append("原图%s" % wh)
        else:
            bits.append("缩略图%s" % wh)
            if full and full["ext"] == "wxgf":
                bits.append("原图 wxgf 未能转码，已另存原始解密数据")
        return {"display_rel": rel, "caption": " · ".join(b for b in bits if b), "md5": md5}


    def resolve_video(self, r):
        if not self.video_index:
            return {"error": "视频文件目录不存在"}
        md5 = self._resource_md5(r)
        if not md5:
            return {"error": "资源索引缺失（message_resource.db），媒体未导出"}
        src = self.video_index.get(md5)
        if not src or not src.is_file():
            return {"error": "未找到视频文件 .mp4，媒体未导出"}
        self.media_dir.mkdir(parents=True, exist_ok=True)
        dst = self.media_dir / (md5 + ".mp4")
        if not dst.exists() or dst.stat().st_size != src.stat().st_size:
            shutil.copyfile(src, dst)
        thumb_rel = None
        thumb = self.video_index.get(md5 + "_thumb")
        if thumb and thumb.is_file():
            dst_t = self.media_dir / (md5 + "_thumb.jpg")
            if not dst_t.exists() or dst_t.stat().st_size != thumb.stat().st_size:
                shutil.copyfile(thumb, dst_t)
            thumb_rel = dst_t.relative_to(self.out_dir).as_posix()
        self.exported += 1
        dur = None
        mm = re.search(r'playlength\s*=\s*"(\d+)"', r.get("content") or "")
        if mm:
            dur = int(mm.group(1))
        caption = "视频"
        if dur:
            caption += " · %d:%02d" % (dur // 60, dur % 60)
        caption += " · %.1f MB" % (dst.stat().st_size / 1024 / 1024)
        return {
            "video_rel": dst.relative_to(self.out_dir).as_posix(),
            "thumb_rel": thumb_rel,
            "duration_s": dur,
            "size_bytes": dst.stat().st_size,
            "caption": caption,
        }


def load_group(decrypted, group, contacts):
    msg_dir = decrypted / "message"
    rows = []
    for db_path in sorted(msg_dir.glob("message_[0-9]*.db")):
        con = open_ro(db_path)
        try:
            tn = "Msg_" + hashlib.md5(group["id"].encode()).hexdigest()
            if not con.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tn,)
            ).fetchone():
                continue
            name2id = {r[0]: r[1] for r in con.execute("SELECT rowid, user_name FROM Name2Id")}
            cur = con.execute('SELECT * FROM "%s"' % tn)
            cols = [d[0] for d in cur.description]
            for raw in cur:
                d = dict(zip(cols, raw))
                base = (d.get("local_type") or 0) & 0xFFFFFFFF
                uname = name2id.get(d.get("real_sender_id"))
                if d.get("real_sender_id") is None or not uname:
                    sender = "系统提示"
                else:
                    sender = display_name(contacts, uname)
                content = decode_field(d.get("message_content"), d.get("WCDB_CT_message_content") or 0)
                rows.append({
                    "db": db_path.name,
                    "local_id": d.get("local_id"),
                    "server_id": d.get("server_id"),
                    "local_type": d.get("local_type"),
                    "base_type": base,
                    "sub_type": (d.get("local_type") or 0) >> 32,
                    "create_time": d.get("create_time"),
                    "sort_seq": d.get("sort_seq"),
                    "sender": sender,
                    "content": content,
                    "sender_username": uname or "",
                })
        finally:
            con.close()
    rows.sort(key=lambda r: (r["create_time"], r["sort_seq"] or 0, r["local_id"] or 0, r["db"]))
    return rows


def build_bodies(r, media=None):
    """Return (kind, html, md) for one message."""
    base = r["base_type"]
    sub = r["sub_type"]
    c = r["content"] or ""
    if base == 1:
        return "text", inline_html(c), inline_md(c)
    if base == 3:
        if media and media.get("display_rel"):
            rel = htmllib.escape(media["display_rel"], quote=True)
            caption = media.get("caption") or "图片"
            h = ('<figure class="msg-media"><img src="%s" alt="[图片]" title="双击放大查看" loading="lazy" decoding="async">'
                 '<figcaption>%s</figcaption></figure>'
                 % (rel, htmllib.escape(caption)))
            m = "![图片](<%s>)" % media["display_rel"]
            if caption:
                m += "\n\n*%s*" % md_escape_text(caption)
            return "image", h, m
        note = (media or {}).get("error") or "媒体文件未导出"
        h = ('<div class="placeholder" role="img" aria-label="图片（媒体未导出）">'
             '<span class="ph-icon" aria-hidden="true">▧</span>'
             '<span class="ph-label">[图片]</span>'
             '<span class="ph-note">%s</span></div>') % htmllib.escape(note)
        return "image", h, "> [图片] — " + note
    if base == 43:
        if media and media.get("video_rel"):
            vrel = htmllib.escape(media["video_rel"], quote=True)
            cap = htmllib.escape(media.get("caption") or "视频")
            poster = (' poster="%s"' % htmllib.escape(media["thumb_rel"], quote=True)) if media.get("thumb_rel") else ""
            h = ('<figure class="msg-media msg-video"><video controls preload="metadata" playsinline%s>'
                 '<source src="%s" type="video/mp4">你的浏览器不支持内嵌视频，<a href="%s">点此打开视频</a>。</video>'
                 '<figcaption>%s</figcaption></figure>' % (poster, vrel, vrel, cap))
            m = "[视频](<%s>)" % media["video_rel"]
            if media.get("thumb_rel"):
                m = "![视频封面](<%s>)\n\n" % media["thumb_rel"] + m
            m += "\n\n*%s*" % md_escape_text(media.get("caption") or "视频")
            return "video", h, m
        note = (media or {}).get("error") or "媒体文件未导出"
        return "video", '<div class="placeholder"><span class="ph-label">[视频]</span><span class="ph-note">%s</span></div>' % htmllib.escape(note), "> [视频] — " + note
    if base == 47:
        return "sticker", '<div class="placeholder"><span class="ph-label">[表情]</span><span class="ph-note">媒体文件未导出</span></div>', "> [表情] — 媒体文件未导出"
    if base == 34:
        return "voice", '<div class="placeholder"><span class="ph-label">[语音]</span><span class="ph-note">媒体文件未导出</span></div>', "> [语音] — 媒体文件未导出"
    if base == 49:
        app = appmsg_fields(c)
        if app is None:
            return "other", '<div class="placeholder"><span class="ph-label">[应用消息]</span><pre class="raw">%s</pre></div>' % htmllib.escape(c[:2000]), "> [应用消息（解析失败）]\n\n" + md_escape_text(c[:2000])
        typ = (app.get("type") or sub or "").strip()
        title = app.get("title") or ""
        des = app.get("des") or ""
        url = app.get("url") or ""
        if typ == "57" or app.get("refer"):
            kind = "quote"
            refer = app.get("refer") or {"displayname": "", "content": "", "type": "1"}
            rname = refer.get("displayname") or "未知"
            rcontent = refer_display(refer)
            h = '<div class="quote-main">%s</div>' % inline_html(title)
            h += ('<blockquote class="quote-ref"><span class="ref-label">引用 %s：</span>%s</blockquote>'
                  % (htmllib.escape(rname, quote=True), inline_html(rcontent)))
            m = inline_md(title) + "\n\n> 引用 %s：%s" % (rname.replace("\n", " "), rcontent.replace("\n", "\n> "))
            return kind, h, m
        if typ == "19":
            kind = "record"
            h = ('<div class="card"><div class="card-title">%s</div><div class="card-desc">%s</div></div>'
                 % (inline_html(title), inline_html(des)))
            m = "**%s**\n\n%s" % (inline_md(title), inline_md(des))
            return kind, h, m
        if typ == "5":
            kind = "link"
            h = '<div class="link-card"><div class="link-title">%s</div>' % inline_html(title)
            if des:
                h += '<div class="link-desc">%s</div>' % inline_html(des)
            if url:
                h += '<div class="link-url"><a href="%s" rel="noreferrer noopener">%s</a></div>' % (
                    htmllib.escape(url, quote=True), htmllib.escape(url, quote=True))
            h += '</div>'
            m = "**[%s](<%s>)**" % (md_escape_text(title).replace("\n", " "), url.replace(">", "%3E")) if url else "**%s**" % md_escape_text(title)
            if des:
                m += "\n\n" + inline_md(des)
            return kind, h, m
        # other appmsg: show title + description + url readably
        kind = "other"
        h = '<div class="card"><div class="card-title">%s</div>' % inline_html(title or "[应用消息]")
        if des:
            h += '<div class="card-desc">%s</div>' % inline_html(des)
        if url:
            h += '<div class="link-url"><a href="%s" rel="noreferrer noopener">%s</a></div>' % (
                htmllib.escape(url, quote=True), htmllib.escape(url, quote=True))
        h += '</div>'
        m = inline_md(title or "[应用消息]")
        if des:
            m += "\n\n" + inline_md(des)
        if url:
            m += "\n\n<%s>" % url
        return kind, h, m
    if base == 10000:
        s = system_display(c)
        return "system", inline_html(s), inline_md(s)
    # Unknown: preserve raw content and mark the original type.
    h = '<div class="placeholder"><span class="ph-label">[未识别消息类型 local_type=%s]</span><pre class="raw">%s</pre></div>' % (
        htmllib.escape(str(r["local_type"]), quote=True), htmllib.escape(c[:2000]))
    m = "> [未识别消息类型 local_type=%s]\n\n%s" % (str(r["local_type"]), md_escape_text(c[:2000]))
    return "other", h, m


def render_quote_with_target(title, target, refer):
    """Render a quote with the referenced (earlier) exported message embedded and linked."""
    tseq = target["seq"]
    link = "#m-%d" % tseq
    name = target.get("sender") or refer.get("displayname") or "未知"
    h = '<div class="quote-main">%s</div>' % inline_html(title)
    h += ('<blockquote class="quote-ref" data-ref-seq="%d">'
          '<div class="ref-head"><a href="%s">引用 %s · %s · 第 %d 条 ↗</a></div>'
          '<div class="ref-body">%s</div></blockquote>'
          % (tseq, link, htmllib.escape(name, quote=True),
             htmllib.escape(target["time"]), tseq, target["html"]))
    qlines = [("> " + line) if line else ">" for line in target["md"].split("\n")]
    m = (inline_md(title) + "\n\n> 引用 %s · %s · [第 %d 条](%s)\n>\n" %
         (name.replace("\n", " "), target["time"], tseq, link)) + "\n".join(qlines)
    return h, m


# ---------------------------------------------------------------- rendering
CSS = """
:root { color-scheme: light dark; --bg:#f4f1ea; --panel:#fffdf8; --ink:#24211b; --muted:#7a7468; --line:#e3ddd0; --accent:#2f7d4f; --sys:#787266; --quote:#f1ece1; }
@media (prefers-color-scheme: dark) { :root { --bg:#171614; --panel:#211f1c; --ink:#ece7dc; --muted:#a59d8f; --line:#38342e; --accent:#7cc79a; --sys:#b1a998; --quote:#2b2823; } }
* { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; }
body { margin: 0; background: var(--bg); color: var(--ink); font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif; line-height: 1.72; }
.page { max-width: 880px; margin: 0 auto; padding: 36px 18px 64px; }
.hero { background: var(--panel); border: 1px solid var(--line); border-radius: 16px; padding: 24px 26px 20px; margin-bottom: 24px; }
.eyebrow { margin: 0 0 4px; color: var(--accent); font-size: 12px; letter-spacing: .12em; text-transform: uppercase; font-weight: 700; }
h1 { margin: 0 0 14px; font-size: clamp(26px, 5vw, 36px); line-height: 1.25; word-break: break-word; }
.meta { margin: 0; display: grid; gap: 5px; font-size: 14px; color: var(--muted); }
.meta div { display: flex; gap: 10px; flex-wrap: wrap; }
.meta dt { min-width: 5.6em; color: var(--muted); }
.meta dd { margin: 0; color: var(--ink); overflow-wrap: anywhere; }
code { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: .92em; background: var(--quote); padding: .08em .32em; border-radius: 4px; }
.note { margin: 14px 0 0; padding-top: 12px; border-top: 1px dashed var(--line); font-size: 13px; color: var(--muted); }
.messages { display: flex; flex-direction: column; gap: 12px; }
.message { background: var(--panel); border: 1px solid var(--line); border-radius: 14px; padding: 14px 18px 16px; }
.message { scroll-margin-top: 16px; }
.message:target { outline: 2px solid var(--accent); outline-offset: 2px; }
.msg-head { display: flex; align-items: baseline; flex-wrap: wrap; gap: 8px 12px; margin-bottom: 6px; font-size: 13px; }
.sender { color: var(--accent); font-weight: 700; font-size: 15px; }
.time { color: var(--muted); font-variant-numeric: tabular-nums; }
.seq { color: var(--muted); margin-left: auto; font-variant-numeric: tabular-nums; }
.msg-body { white-space: pre-wrap; overflow-wrap: anywhere; font-size: 16px; }
.msg-body a, .link-url a { color: var(--accent); }
.msg-media { margin: 4px 0 0; }
.msg-media img { display: block; max-width: 100%; height: auto; border: 1px solid var(--line); border-radius: 10px; background: var(--quote); cursor: zoom-in; }
.msg-media figcaption { margin-top: 6px; font-size: 12px; color: var(--muted); }
.msg-video video { display: block; width: 100%; max-width: 100%; max-height: 72vh; border: 1px solid var(--line); border-radius: 10px; background: #000; }
dialog#lightbox { padding: 0; border: 0; background: transparent; max-width: 96vw; max-height: 96vh; overflow: auto; }
dialog#lightbox::backdrop { background: rgba(0, 0, 0, .84); }
dialog#lightbox img { display: block; width: auto; height: auto; max-width: 96vw; max-height: 96vh; border-radius: 10px; box-shadow: 0 18px 80px rgba(0, 0, 0, .55); }
.lightbox-close { position: fixed; top: 14px; right: 18px; width: 40px; height: 40px; border-radius: 999px; border: 1px solid rgba(255,255,255,.55); background: rgba(0,0,0,.55); color: #fff; font-size: 24px; line-height: 1; cursor: pointer; z-index: 2; }
.msg-system { background: transparent; border: 0; padding: 2px 8px; text-align: center; }
.msg-system .sys-line { color: var(--sys); font-size: 13px; line-height: 1.6; white-space: pre-wrap; overflow-wrap: anywhere; }
.msg-system .sys-label { display: inline-block; font-size: 11px; letter-spacing: .06em; border: 1px solid var(--line); border-radius: 999px; padding: 0 7px; margin-right: 7px; color: var(--muted); }
.msg-system .sys-time { margin-right: 7px; }
.msg-system a { color: var(--sys); }
.placeholder { display: flex; align-items: center; flex-wrap: wrap; gap: 6px 10px; border: 1px dashed var(--line); border-radius: 10px; padding: 12px 14px; color: var(--muted); background: var(--quote); }
.ph-label { font-weight: 700; color: var(--ink); }
.ph-icon { font-size: 18px; color: var(--muted); }
.ph-note { font-size: 12px; color: var(--muted); }
.quote-main { white-space: pre-wrap; overflow-wrap: anywhere; font-size: 16px; }
.quote-ref { margin: 10px 0 0; padding: 9px 13px; border-left: 3px solid var(--accent); background: var(--quote); border-radius: 0 8px 8px 0; white-space: pre-wrap; overflow-wrap: anywhere; color: var(--muted); font-size: 14px; }
.quote-ref a { color: var(--accent); }
.ref-head { font-weight: 700; font-size: 13px; margin-bottom: 4px; }
.ref-head a { color: var(--accent); text-decoration: underline dotted; text-underline-offset: 2px; }
.ref-head a:hover { text-decoration: underline; }
.ref-body { color: var(--ink); font-size: 14px; }
.ref-body .msg-media { margin: 6px 0 0; }
.ref-body .msg-media img { max-height: 260px; width: auto; }
.ref-body .msg-video video { width: auto; max-height: 260px; }
.ref-body .quote-ref { margin-top: 8px; }
.card, .link-card { border: 1px solid var(--line); border-radius: 10px; padding: 12px 14px; background: var(--quote); }
.card-title, .link-title { font-weight: 700; overflow-wrap: anywhere; }
.card-desc, .link-desc { color: var(--muted); margin-top: 4px; white-space: pre-wrap; overflow-wrap: anywhere; font-size: 14px; }
.link-url { margin-top: 6px; font-size: 12px; overflow-wrap: anywhere; }
.raw { white-space: pre-wrap; overflow-wrap: anywhere; font-size: 12px; }
footer { margin-top: 28px; color: var(--muted); font-size: 12px; text-align: center; }
@media print { body { background: #fff; } .page { max-width: none; padding: 0; } .message { break-inside: avoid; } }
""".strip()


def safe_file_stem(name):
    s = re.sub(r'[\\/:\x00-\x1f]', "_", name or "")
    s = s.replace("\r", " ").replace("\n", " ").strip().strip(".")
    return (s[:100] or "conversation")


def export_group(decrypted, out_dir, group, contacts, exported_at, account_dir=None, order="asc", image_key=None):
    if order not in ("asc", "desc"):
        raise ValueError("order must be 'asc' or 'desc'")
    rows = load_group(decrypted, group, contacts)
    if order == "desc":
        rows = list(reversed(rows))
    media_ctx = (MediaContext(decrypted, account_dir, out_dir, group, image_key=image_key)
                 if account_dir else None)
    seq_by_server = {str(r["server_id"]): i for i, r in enumerate(rows, 1)}
    memo = {}
    visiting = set()

    def compose(idx):
        if idx in memo:
            return memo[idx]
        if idx in visiting:
            raise ValueError("quote cycle detected")
        visiting.add(idx)
        r = rows[idx]
        i = idx + 1
        if media_ctx and r["base_type"] == 3:
            media = media_ctx.resolve(r)
        elif media_ctx and r["base_type"] == 43:
            media = media_ctx.resolve_video(r)
        else:
            media = None
        kind, body_html, body_md = build_bodies(r, media)
        quote_ref_seq = None
        if kind == "quote":
            app = appmsg_fields(r["content"]) or {}
            refer = app.get("refer") or {}
            tseq = seq_by_server.get(str(refer.get("svrid") or ""))
            if tseq and tseq != i:
                body_html, body_md = render_quote_with_target(
                    app.get("title") or "", compose(tseq - 1), refer)
                quote_ref_seq = tseq
        dt = datetime.fromtimestamp(r["create_time"], TZ)
        out = {
            "seq": i,
            "time": dt.strftime("%Y-%m-%d %H:%M:%S"),
            "iso": dt.isoformat(timespec="seconds"),
            "ts": r["create_time"],
            "sender": r["sender"],
            "kind": kind,
            "kind_label": KIND_LABELS.get(kind, kind),
            "html": body_html,
            "md": body_md,
            "local_id": r["local_id"],
            "server_id": r["server_id"],
            "db": r["db"],
            "base_type": r["base_type"],
            "sub_type": r["sub_type"],
            "quote_ref_seq": quote_ref_seq,
        }
        visiting.discard(idx)
        memo[idx] = out
        return out

    built = [compose(i) for i in range(len(rows))]
    counts = Counter(b["kind"] for b in built)
    total = len(built)
    counts_text = " · ".join("%s %d" % (KIND_LABELS.get(k, k), v) for k, v in counts.most_common())
    first = min((b["time"] for b in built), default="—")
    last = max((b["time"] for b in built), default="—")
    name = group["name"]
    gid = group["id"]
    stem = group.get("file_stem") or safe_file_stem(name)
    order_desc = "最老→最新（正序）" if order == "asc" else "最新→最老（倒序）"

    # ---------- Markdown ----------
    md = []
    md.append("# %s" % name)
    md.append("")
    md.append("> 微信聊天记录导出（本机数据库快照，只读生成）")
    md.append("")
    md.append("| 项目 | 内容 |")
    md.append("|---|---|")
    md.append("| 会话名 | %s |" % name.replace("|", "\\|"))
    md.append("| 会话 ID | <code>%s</code> |" % gid)
    md.append("| 消息条数 | %d（%s） |" % (total, counts_text))
    md.append("| 时间范围 | %s — %s（Asia/Shanghai） |" % (first, last))
    md.append("| 导出时间 | %s |" % exported_at)
    md.append("| 数据来源 | 本机微信 4.2.1 数据库快照；展示顺序：%s |" % order_desc)
    md.append("")
    md.append("**说明：** 按%s展示，共 %d 条。HTML 版与本文内容相同，HTML 为单文件内联样式、不依赖远程资源。"
              "媒体未导出的条目用 [图片] 等占位符明确标注，未伪造内容。"
              "为保持原文语义，Markdown 正文对可能被误解析的符号做了转义。" % (order_desc, total))
    md.append("")
    md.append("---")
    md.append("")
    for b in built:
        md.append('<a id="m-%d"></a>' % b["seq"])
        if b["kind"] == "system":
            md.append("### %d · 系统提示 · %s" % (b["seq"], b["time"]))
            md.append("")
            md.append(b["md"])
            md.append("")
            md.append("---")
            md.append("")
        else:
            md.append("### %d · %s · %s" % (b["seq"], b["sender"], b["time"]))
            md.append("")
            md.append(b["md"])
            md.append("")
            md.append("---")
            md.append("")
    md_text = "\n".join(md).rstrip() + "\n"

    # ---------- HTML ----------
    h = []
    h.append("<!doctype html>")
    h.append('<html lang="zh-CN">')
    h.append("<head>")
    h.append('<meta charset="utf-8">')
    h.append('<meta name="viewport" content="width=device-width, initial-scale=1">')
    h.append("<title>%s · 微信聊天记录</title>" % htmllib.escape(name, quote=True))
    h.append("<style>")
    h.append(CSS)
    h.append("</style>")
    h.append("</head>")
    h.append("<body>")
    h.append('<main class="page">')
    h.append('<header class="hero">')
    h.append('<p class="eyebrow">微信聊天记录导出 · 本地快照</p>')
    h.append("<h1>%s</h1>" % htmllib.escape(name))
    h.append('<dl class="meta">')
    h.append("<div><dt>会话 ID</dt><dd><code>%s</code></dd></div>" % htmllib.escape(gid))
    h.append("<div><dt>消息条数</dt><dd>%d（%s）</dd></div>" % (total, htmllib.escape(counts_text)))
    h.append("<div><dt>时间范围</dt><dd>%s — %s（Asia/Shanghai）</dd></div>" % (first, last))
    h.append("<div><dt>导出时间</dt><dd>%s（Asia/Shanghai）</dd></div>" % htmllib.escape(exported_at))
    h.append("<div><dt>数据来源</dt><dd>本机微信 4.2.1 数据库快照；展示顺序：%s</dd></div>" % order_desc)
    h.append("</dl>")
    img_hint = " 图片可双击放大查看。" if any("<img " in b["html"] for b in built) else ""
    quote_hint = " 引用消息内嵌被引用的原消息，点击引用标题可跳到原消息。" if counts.get("quote") else ""
    h.append('<p class="note">按%s展示，共 %d 条。媒体未导出的消息以 <code>[图片]</code> 等占位符明确标注，未伪造内容。本文件不依赖远程资源。%s%s</p>' % (order_desc, total, img_hint, quote_hint))
    h.append("</header>")
    h.append('<section class="messages" aria-label="消息列表">')
    for b in built:
        h.append('<article class="message msg-%s" id="m-%d" data-seq="%d" data-local-id="%s" data-server-id="%s">'
                 % (b["kind"], b["seq"], b["seq"], htmllib.escape(str(b["local_id"]), quote=True),
                    htmllib.escape(str(b["server_id"]), quote=True)))
        if b["kind"] == "system":
            h.append('<p class="sys-line"><span class="sys-label">系统提示</span><time class="sys-time" datetime="%s">%s</time>%s</p>'
                     % (b["iso"], b["time"], b["html"]))
        else:
            h.append('<header class="msg-head"><span class="sender">%s</span><time class="time" datetime="%s">%s</time><span class="seq">#%d / %d</span></header>'
                     % (htmllib.escape(b["sender"]), b["iso"], b["time"], b["seq"], total))
            h.append('<div class="msg-body">%s</div>' % b["html"])
        h.append("</article>")
    h.append("</section>")
    h.append('<dialog id="lightbox" aria-label="图片放大预览">')
    h.append('<form method="dialog"><button class="lightbox-close" aria-label="关闭放大预览">×</button></form>')
    h.append('<img id="lightbox-img" alt="">')
    h.append('</dialog>')
    h.append('<script>')
    h.append('(function () {')
    h.append('  var dlg = document.getElementById("lightbox");')
    h.append('  if (!dlg || typeof dlg.showModal !== "function") return;')
    h.append('  var big = document.getElementById("lightbox-img");')
    h.append('  document.querySelectorAll(".msg-media img").forEach(function (img) {')
    h.append('    img.setAttribute("tabindex", "0");')
    h.append('    img.setAttribute("role", "button");')
    h.append('    function open() {')
    h.append('      big.src = img.currentSrc || img.src;')
    h.append('      big.alt = img.alt || "";')
    h.append('      big.style.width = "";')
    h.append('      dlg.showModal();')
    h.append('      var w = img.naturalWidth || img.width || 600;')
    h.append('      var h = img.naturalHeight || img.height || 600;')
    h.append('      var s = Math.min((window.innerWidth - 24) / w, (window.innerHeight - 24) / h, 2);')
    h.append('      if (s > 1) s = Math.max(s, 1.25);')
    h.append('      big.style.width = Math.round(w * s) + "px";')
    h.append('    }')
    h.append('    img.addEventListener("dblclick", open);')
    h.append('    img.addEventListener("keydown", function (ev) { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); open(); } });')
    h.append('  });')
    h.append('  dlg.addEventListener("click", function (ev) { if (ev.target === dlg) dlg.close(); });')
    h.append('})();')
    h.append('</script>')
    h.append("<footer>由本机微信 4.2.1 数据库快照只读导出 · 不含密钥或凭据</footer>")
    h.append("</main>")
    h.append("</body>")
    h.append("</html>")
    html_text = "\n".join(h) + "\n"

    out_dir.mkdir(parents=True, exist_ok=True)
    md_path = out_dir / (stem + ".md")
    html_path = out_dir / (stem + ".html")
    md_path.write_text(md_text, encoding="utf-8")
    html_path.write_text(html_text, encoding="utf-8")
    return {
        "name": name, "id": gid, "total": total, "counts": dict(counts),
        "first": first, "last": last, "md": str(md_path), "html": str(html_path),
        "built": built, "media_exported": media_ctx.exported if media_ctx else 0,
        "file_stem": stem, "order": order,
    }


def _ordered_counts_text(counts):
    order = ["text", "image", "video", "quote", "link", "record", "sticker", "system", "voice", "file", "other"]
    return " · ".join("%s %d" % (KIND_LABELS.get(k, k), counts[k]) for k in order if counts.get(k))


def write_index(out_dir, infos, exported_at):
    out_dir = Path(out_dir)
    total = sum(i["total"] for i in infos)
    counts = Counter()
    for i in infos:
        counts.update(i["counts"])
    first = min((i["first"] for i in infos if i["total"]), default="—")
    last = max((i["last"] for i in infos if i["total"]), default="—")
    n_img = counts.get("image", 0)
    n_vid = counts.get("video", 0)
    n_sticker = counts.get("sticker", 0)
    counts_all = _ordered_counts_text(counts)

    md = []
    md.append("# 微信聊天记录导出")
    md.append("")
    md.append("> 本机微信 4.2.1 数据库快照 · 只读导出")
    md.append("")
    md.append("| 项目 | 内容 |")
    md.append("|---|---|")
    md.append("| 会话数量 | %d |" % len(infos))
    md.append("| 消息总数 | %d |" % total)
    md.append("| 类型构成 | %s |" % counts_all)
    md.append("| 时间范围 | %s — %s（Asia/Shanghai） |" % (first, last))
    md.append("| 导出时间 | %s（Asia/Shanghai） |" % exported_at)
    md.append("| 数据来源 | 本机微信 4.2.1 数据库快照；按会话 ID 过滤；展示顺序见各会话页 |")
    md.append("")
    md.append("## 会话列表")
    md.append("")
    md.append("| # | 会话名 | 消息数 | 类型构成 | 时间范围（Asia/Shanghai） | 文件 |")
    md.append("|---|---|---|---|---|---|")
    for idx, i in enumerate(infos, 1):
        nm = i["name"].replace("|", "\\|")
        stem = i.get("file_stem") or safe_file_stem(i["name"])
        links = "[HTML](<%s.html>) · [Markdown](<%s.md>)" % (stem, stem)
        md.append("| %d | %s | %d | %s | %s — %s | %s |" % (
            idx, nm, i["total"], _ordered_counts_text(i["counts"]), i["first"], i["last"], links))
    md.append("")
    md.append("## 媒体与说明")
    md.append("")
    md.append("- 图片 %d 张：微信 wxgf/HEVC 原图经 ffmpeg 转码为全分辨率 JPEG 后直接显示在 HTML 中；双击图片可弹出放大预览。媒体文件在 media/会话名/ 下。" % n_img)
    md.append("- 视频 %d 段：原 MP4 与封面已导出，HTML 内嵌 HTML5 播放器可播放。" % n_vid)
    if counts.get("quote"):
        md.append("- 引用回复 %d 条：每条引用内嵌被引用原消息的预览（文字/图片/视频等），并可点击跳到原消息。" % counts["quote"])
    if n_sticker:
        md.append("- 另有 %d 条自定义表情消息：原文件为加密格式，未导出，保留 [表情] 占位，未伪造。" % n_sticker)
    md.append("- 本导出仅包含选中的会话，不含其他会话。")
    md.append("- 隐私提示：文件中含聊天原文，请仅在本机保存；不含数据库密钥或口令。")
    md.append("")
    md_text = "\n".join(md) + "\n"
    (out_dir / "index.md").write_text(md_text, encoding="utf-8")

    index_css = """
.group-list { display: grid; gap: 14px; }
.group-card { background: var(--panel); border: 1px solid var(--line); border-radius: 14px; padding: 18px 22px; }
.group-card h2 { margin: 0 0 6px; font-size: 20px; line-height: 1.4; word-break: break-word; }
.group-card h2 a { color: var(--ink); text-decoration: none; }
.group-card h2 a:hover { color: var(--accent); }
.group-card .stats { margin: 4px 0; color: var(--muted); font-size: 13px; }
.group-card .range { margin: 4px 0; color: var(--muted); font-size: 13px; font-variant-numeric: tabular-nums; }
.group-card .links { margin: 8px 0 0; font-size: 14px; }
.group-card .links a { margin-right: 16px; color: var(--accent); }
.gid { color: var(--muted); font-size: 12px; }
"""
    h = []
    h.append("<!doctype html>")
    h.append('<html lang="zh-CN">')
    h.append("<head>")
    h.append('<meta charset="utf-8">')
    h.append('<meta name="viewport" content="width=device-width, initial-scale=1">')
    h.append("<title>微信聊天记录导出</title>")
    h.append("<style>")
    h.append(CSS)
    h.append(index_css)
    h.append("</style>")
    h.append("</head>")
    h.append("<body>")
    h.append('<main class="page">')
    h.append('<header class="hero">')
    h.append('<p class="eyebrow">微信聊天记录导出 · 本地快照</p>')
    h.append("<h1>微信聊天记录导出</h1>")
    h.append('<dl class="meta">')
    h.append("<div><dt>会话数量</dt><dd>%d</dd></div>" % len(infos))
    h.append("<div><dt>消息总数</dt><dd>%d（%s）</dd></div>" % (total, htmllib.escape(counts_all)))
    h.append("<div><dt>时间范围</dt><dd>%s — %s（Asia/Shanghai）</dd></div>" % (first, last))
    h.append("<div><dt>导出时间</dt><dd>%s（Asia/Shanghai）</dd></div>" % htmllib.escape(exported_at))
    h.append("<div><dt>数据来源</dt><dd>本机微信 4.2.1 数据库快照；按会话 ID 过滤；展示顺序见各会话页</dd></div>")
    h.append("</dl>")
    h.append('<p class="note">仅导出选中的会话，不含其他会话。图片为全分辨率原图（转码，双击可放大），视频可点击播放；引用消息内嵌被引用的原消息并链接到原消息。%s</p>'
             % ("另有 %d 条自定义表情未导出，保留占位。" % n_sticker if n_sticker else ""))
    h.append("</header>")
    h.append('<nav class="group-list" aria-label="会话列表">')
    for i in infos:
        stem = i.get("file_stem") or safe_file_stem(i["name"])
        href_html = urllib.parse.quote(stem + ".html")
        href_md = urllib.parse.quote(stem + ".md")
        nm = htmllib.escape(i["name"])
        h.append('<article class="group-card">')
        h.append('<h2><a href="%s">%s</a></h2>' % (href_html, nm))
        h.append('<p class="stats">%d 条 · %s</p>' % (i["total"], htmllib.escape(_ordered_counts_text(i["counts"]))))
        h.append('<p class="range">%s — %s（Asia/Shanghai）</p>' % (i["first"], i["last"]))
        h.append('<p class="links"><a href="%s">HTML 版（可双击放大图片 / 播放视频）</a><a href="%s">Markdown</a></p>' % (href_html, href_md))
        h.append('<p class="gid">会话 ID：%s</p>' % htmllib.escape(i["id"]))
        h.append("</article>")
    h.append("</nav>")
    h.append("<footer>由本机微信 4.2.1 数据库快照只读导出 · 不含密钥或凭据</footer>")
    h.append("</main>")
    h.append("</body>")
    h.append("</html>")
    (out_dir / "index.html").write_text("\n".join(h) + "\n", encoding="utf-8")
    return {"total": total, "counts": dict(counts)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--decrypted", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--groups", default="", help="逗号分隔的会话名，缺省为全部 5 个")
    ap.add_argument("--account-dir", default="", help="微信账号数据根目录（用于解密 V2 图片 .dat；缺省则不导出图片）")
    args = ap.parse_args()
    decrypted = Path(args.decrypted)
    out_dir = Path(args.out)
    contacts = load_contacts(decrypted)
    wanted = [x for x in args.groups.split(",") if x] if args.groups else None
    exported_at = datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S")
    infos = []
    for g in TARGETS:
        if wanted is not None and g["name"] not in wanted:
            continue
        con = open_ro(decrypted / "contact" / "contact.db")
        row = con.execute("SELECT remark, nick_name FROM contact WHERE username=?", (g["id"],)).fetchone()
        con.close()
        if row is None:
            raise SystemExit("contact missing for " + g["name"])
        nm = row[0] or row[1] or ""
        if nm != g["name"]:
            raise SystemExit("name mismatch for %s: %r" % (g["name"], nm))
        info = export_group(decrypted, out_dir, g, contacts, exported_at,
                            account_dir=Path(args.account_dir) if args.account_dir else None)
        infos.append(info)
        print("%s: %d messages (%s), media exported %d -> %s , %s" % (
            g["name"], info["total"],
            " · ".join("%s %d" % (KIND_LABELS.get(k, k), v) for k, v in info["counts"].items()),
            info["media_exported"], info["md"], info["html"]))
    if len(infos) == len(TARGETS):
        summary = write_index(out_dir, infos, exported_at)
        print("index: %d groups, %d messages -> %s , %s" % (
            len(infos), summary["total"], out_dir / "index.md", out_dir / "index.html"))


if __name__ == "__main__":
    main()
