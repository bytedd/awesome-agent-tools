#!/usr/bin/env python3
"""CLI for the wechat-local-export skill.

Subcommands: snapshot -> decrypt -> list-chats -> export

This tool only reads the user-supplied local keys. It never prints them and
never modifies the original WeChat data or application.
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import hmac as hmac_mod
import json
import os
import plistlib
import re
import shutil
import sqlite3
import struct
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import wechat_export as wx

TZ = wx.TZ
APP = Path("/Applications/WeChat.app")
XWECHAT_ROOT = Path.home() / "Library/Containers/com.tencent.xinWeChat/Data/Documents/xwechat_files"
PAGE = 4096
SQLITE_HEADER = b"SQLite format 3\x00"
RESERVE = 80


def _now():
    return datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S")


def _emit(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def _fail(message):
    print("ERROR: " + message, file=sys.stderr)
    return 2


def _log(message):
    print("[snapshot] " + message, file=sys.stderr, flush=True)


def _resolve(p):
    return Path(p).expanduser().resolve()


# ------------------------------------------------------------------ snapshot
def find_db_storages():
    if not XWECHAT_ROOT.is_dir():
        return []
    out = []
    for p in sorted(XWECHAT_ROOT.glob("*/db_storage")):
        if p.is_dir() and any(p.rglob("*.db")):
            out.append(p)
    return out


def _wechat_running():
    return subprocess.run(["pgrep", "-x", "WeChat"], capture_output=True).returncode == 0


def _wechat_version():
    try:
        with (APP / "Contents" / "Info.plist").open("rb") as f:
            return plistlib.load(f).get("CFBundleShortVersionString", "")
    except Exception:
        return ""


def _wait_wechat_stopped(timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        if not _wechat_running():
            return True
        time.sleep(0.5)
    return not _wechat_running()


def cmd_snapshot(args):
    target = _resolve(args.target)
    if target.exists() and any(target.iterdir()):
        return _fail("target directory is not empty: %s (choose a fresh directory)" % target)
    src = _resolve(args.source) if args.source else None
    if src is None:
        cands = find_db_storages()
        if len(cands) != 1:
            return _fail("cannot uniquely detect db_storage (%d candidates); pass --source" % len(cands))
        src = cands[0]
    if not src.is_dir():
        return _fail("source db_storage not found: %s" % src)
    snap = target / "db_snapshot"
    if snap.exists():
        return _fail("snapshot already exists: %s" % snap)

    running = _wechat_running()
    _log("target=%s source=%s running=%s" % (target, src, running))
    if running and not args.quit_restart:
        return _fail("WeChat is running. Ask the user, then re-run with --quit-restart "
                     "(quits only the app; it does NOT log out the account).")
    restarted = False
    if running and args.quit_restart:
        _log("sending quit to WeChat")
        try:
            subprocess.run(["osascript", "-e", 'tell application id "com.tencent.xinWeChat" to quit'],
                           capture_output=True, timeout=30)
        except subprocess.TimeoutExpired:
            return _fail("osascript quit timed out after 30s; WeChat was not copied")
        _log("waiting for WeChat to exit")
        if not _wait_wechat_stopped(30):
            return _fail("WeChat did not exit; snapshot aborted, no files copied")
        _log("WeChat exited")
    target.mkdir(parents=True, exist_ok=True)
    _log("copying db_storage snapshot...")
    try:
        cp = subprocess.run(["/bin/cp", "-cR", str(src), str(snap)], capture_output=True)
        if cp.returncode != 0:
            if snap.exists():
                shutil.rmtree(snap)
            shutil.copytree(src, snap)
    except Exception as e:
        return _fail("snapshot copy failed: %s" % e)
    _log("snapshot copied: %d db files" % len(list(snap.rglob("*.db"))))

    meta = {
        "created_at": _now(),
        "source_db_storage": str(src),
        "account_dir": str(src.parent),
        "db_count": len(list(snap.rglob("*.db"))),
        "wechat_version": _wechat_version(),
        "quit_and_restart": bool(running and args.quit_restart),
    }
    (target / "snapshot-meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n",
                                               encoding="utf-8")

    if running and args.quit_restart:
        _log("reopening WeChat")
        subprocess.run(["open", "-na", str(APP)], capture_output=True)
        for _ in range(20):
            if _wechat_running():
                break
            time.sleep(0.5)
        restarted = True
        _log("WeChat relaunched; if it is at the login confirmation, click 进入微信")
    result = {
        "ok": True,
        "target": str(target),
        "snapshot": str(snap),
        "metadata": str(target / "snapshot-meta.json"),
        "db_count": meta["db_count"],
        "source_db_storage": str(src),
        "account_dir": str(src.parent),
        "wechat_version": meta["wechat_version"],
        "wechat_restarted": restarted,
    }
    if restarted:
        result["note"] = ("WeChat was reopened. If it stops at the login confirmation screen, "
                          "click 进入微信 (or ask the user to). Do NOT log out of the account.")
    _emit(result)
    return 0


# ------------------------------------------------------------------ decrypt
def _cbc_decrypt(data, key, iv):
    """AES-256-CBC decrypt with CommonCrypto; no padding (SQLCipher pages are block aligned)."""
    lib = wx._cc_lib()
    out = ctypes.create_string_buffer(len(data))
    moved = ctypes.c_size_t(0)
    st = lib.CCCrypt(1, 0, 0, key, len(key), iv, data, len(data), out, len(data),
                     ctypes.byref(moved))
    if st != 0 or moved.value != len(data):
        raise ValueError("CCCrypt failed with status %d" % st)
    return out.raw


def _decrypt_one(src, dst, info):
    enc_key_hex = info.get("enc_key")
    if not enc_key_hex:
        raise ValueError("key entry has no enc_key")
    enc_key = bytes.fromhex(enc_key_hex)
    if len(enc_key) != 32:
        raise ValueError("enc_key is not 32 bytes")
    size = os.path.getsize(src)
    if size < PAGE or size % PAGE != 0:
        raise ValueError("DB size is not a positive multiple of 4096")
    with open(src, "rb") as f:
        first = f.read(PAGE)
    salt = first[:16]
    if info.get("salt") and str(info["salt"]).lower() != salt.hex():
        raise ValueError("salt mismatch: key does not belong to this DB")
    mac_salt = bytes(b ^ 0x3A for b in salt)
    mac_key = hashlib.pbkdf2_hmac("sha512", enc_key, mac_salt, 2, dklen=32)
    total = size // PAGE
    tmp = dst.with_name(dst.name + ".part")
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(src, "rb") as fin, open(tmp, "wb") as fout:
            for pgno in range(1, total + 1):
                page = fin.read(PAGE)
                if len(page) != PAGE:
                    raise ValueError("short page %d" % pgno)
                start = 16 if pgno == 1 else 0
                payload = page[start:PAGE - RESERVE + 16] + struct.pack("<I", pgno)
                expected = hmac_mod.new(mac_key, payload, hashlib.sha512).digest()
                if not hmac_mod.compare_digest(expected, page[PAGE - 64:PAGE]):
                    raise ValueError("page HMAC verification failed at page %d" % pgno)
                iv = page[PAGE - RESERVE:PAGE - RESERVE + 16]
                if pgno == 1:
                    dec = _cbc_decrypt(page[16:PAGE - RESERVE], enc_key, iv)
                    plain = SQLITE_HEADER + dec + b"\x00" * RESERVE
                    if plain[:16] != SQLITE_HEADER:
                        raise ValueError("decrypted page 1 header is invalid")
                else:
                    dec = _cbc_decrypt(page[:PAGE - RESERVE], enc_key, iv)
                    plain = dec + b"\x00" * RESERVE
                fout.write(plain)
        os.replace(tmp, dst)
    except Exception:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
    # light SQLite sanity check
    con = sqlite3.connect(dst.as_uri() + "?mode=ro&immutable=1", uri=True)
    try:
        con.execute("SELECT count(*) FROM sqlite_master").fetchone()
    finally:
        con.close()
    return True


def cmd_decrypt(args):
    target = _resolve(args.target)
    key_dir = _resolve(args.key_dir)
    snap = _resolve(args.snapshot) if args.snapshot else target / "db_snapshot"
    out = _resolve(args.out) if args.out else target / "decrypted"
    key_file = key_dir / "all_keys.json"
    if not key_file.is_file():
        return _fail("all_keys.json not found in key directory: %s" % key_dir)
    if not snap.is_dir():
        return _fail("snapshot directory not found: %s" % snap)
    if out.exists() and any(out.iterdir()) and not args.force:
        return _fail("decrypted directory is not empty: %s (pass --force to overwrite)" % out)
    try:
        raw = json.loads(key_file.read_text(encoding="utf-8"))
    except Exception as e:
        return _fail("cannot read all_keys.json: %s" % e)
    entries = {k: v for k, v in raw.items()
               if not k.startswith("_") and isinstance(v, dict) and v.get("enc_key")}
    dbs = sorted(snap.rglob("*.db"))
    if not dbs:
        return _fail("no .db files in snapshot")
    out.mkdir(parents=True, exist_ok=True)
    good = 0
    failures = []
    for db in dbs:
        rel = db.relative_to(snap).as_posix()
        info = entries.get(rel)
        if not info:
            failures.append({"db": rel, "error": "no key entry"})
            continue
        try:
            _decrypt_one(db, out / rel, info)
            good += 1
        except Exception as e:
            failures.append({"db": rel, "error": str(e)})
    result = {"ok": not failures, "total": len(dbs), "decrypted": good,
              "failed": len(failures), "out": str(out), "failures": failures[:10]}
    _emit(result)
    return 0 if not failures else 1


# ------------------------------------------------------------------ list chats
def collect_conversations(decrypted):
    decrypted = Path(decrypted)
    contacts = wx.load_contacts(decrypted)
    sc = wx.open_ro(decrypted / "session" / "session.db")
    try:
        sessions = list(sc.execute("SELECT username, last_timestamp, summary, type FROM SessionTable"))
    except sqlite3.Error:
        sessions = list(sc.execute("SELECT username, last_timestamp, summary, 0 FROM SessionTable"))
    titles = {}
    try:
        titles = dict(sc.execute("SELECT username, session_title FROM SessionNoContactInfoTable"))
    except sqlite3.Error:
        pass
    sc.close()

    stats = {}
    for db in sorted((decrypted / "message").glob("message_[0-9]*.db")):
        mcon = wx.open_ro(db)
        try:
            tabs = [r[0] for r in mcon.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'Msg_%'")]
            for tab in tabs:
                h = tab[4:]
                try:
                    c, lo, hi = mcon.execute(
                        'SELECT count(*), min(create_time), max(create_time) FROM "%s"' % tab).fetchone()
                except sqlite3.Error:
                    continue
                if not c:
                    continue
                prev = stats.get(h)
                if prev:
                    prev[0] += c
                    prev[1] = min(prev[1], lo) if prev[1] else lo
                    prev[2] = max(prev[2], hi) if prev[2] else hi
                else:
                    stats[h] = [c, lo, hi]
        finally:
            mcon.close()

    out = []
    for username, last_ts, summary, typ in sessions:
        if not username:
            continue
        st = stats.get(hashlib.md5(username.encode()).hexdigest())
        if not st or not st[0]:
            continue
        name = contacts.get(username) or titles.get(username) or username
        if name == username and titles.get(username):
            name = titles[username]
        kind = "群聊" if username.endswith("@chatroom") else ("单聊" if username.startswith("wxid_") else "其他")
        first = datetime.fromtimestamp(st[1], TZ).strftime("%Y-%m-%d %H:%M:%S") if st[1] else ""
        last = datetime.fromtimestamp(st[2], TZ).strftime("%Y-%m-%d %H:%M:%S") if st[2] else ""
        out.append({
            "chat_id": username, "name": name, "kind": kind,
            "messages": st[0], "first": first, "last": last,
            "last_epoch": last_ts or st[2] or 0,
        })
    out.sort(key=lambda x: x["last_epoch"] or 0, reverse=True)
    for x in out:
        x.pop("last_epoch", None)
    return out


def cmd_list_chats(args):
    target = _resolve(args.target)
    dec = _resolve(args.decrypted) if args.decrypted else target / "decrypted"
    if not (dec / "session" / "session.db").is_file():
        return _fail("decrypted data not found: %s" % dec)
    convs = collect_conversations(dec)
    if args.query:
        q = args.query.casefold()
        convs = [c for c in convs if q in c["name"].casefold() or q in c["chat_id"].casefold()]
    total = len(convs)
    if args.limit and args.limit > 0:
        convs = convs[:args.limit]
    if args.json:
        _emit(convs)
    else:
        for idx, c in enumerate(convs, 1):
            print("%3d. [%s] %s | %d 条 | %s -> %s | %s" % (
                idx, c["kind"], c["name"], c["messages"], c["first"], c["last"], c["chat_id"]))
        print("total matched: %d (shown %d)" % (total, len(convs)))
    return 0


# ------------------------------------------------------------------ export
def _basic_validate(out_dir, infos):
    """Lightweight post-export validation; returns list of error strings."""
    errors = []
    for i in infos:
        ht = Path(i["html"]).read_text(encoding="utf-8")
        md = Path(i["md"]).read_text(encoding="utf-8")
        n_art = ht.count('<article class="message ')
        n_h3 = len(re.findall(r"^### \d+ · ", md, re.M))
        if n_art != i["total"]:
            errors.append("%s: HTML article count %d != %d" % (i["name"], n_art, i["total"]))
        if n_h3 != i["total"]:
            errors.append("%s: Markdown heading count %d != %d" % (i["name"], n_h3, i["total"]))
        ids = re.findall(r'<article class="message [^"]+" id="([^"]+)"', ht)
        hrefs = set(re.findall(r'href="#([^"]+)"', ht))
        if hrefs - set(ids):
            errors.append("%s: unresolved in-page anchors" % i["name"])
        for src in set(re.findall(r'<img src="(media/[^"]+)"', ht)):
            if not (out_dir / src).is_file():
                errors.append("%s: missing image %s" % (i["name"], src))
        for src in set(re.findall(r'<source src="(media/[^"]+\.mp4)"', ht)):
            if not (out_dir / src).is_file():
                errors.append("%s: missing video %s" % (i["name"], src))
        for src in set(re.findall(r'poster="(media/[^"]+)"', ht)):
            if not (out_dir / src).is_file():
                errors.append("%s: missing poster %s" % (i["name"], src))
        if re.search(r'<script[^>]+src=|<link[^>]+href=|<img[^>]+src="https?://', ht):
            errors.append("%s: remote resource reference" % i["name"])
    return errors


def cmd_export(args):
    target = _resolve(args.target)
    key_dir = _resolve(args.key_dir)
    dec = _resolve(args.decrypted) if args.decrypted else target / "decrypted"
    out = _resolve(args.out) if args.out else target / "export"
    if not (dec / "contact" / "contact.db").is_file():
        return _fail("decrypted data not found: %s" % dec)
    if out.exists() and any(out.iterdir()) and not args.force:
        return _fail("export directory is not empty: %s (pass --force after asking user)" % out)
    ids = [x.strip() for x in args.chat_ids.split(",") if x.strip()]
    if not ids:
        return _fail("no chat ids supplied")
    if args.order not in ("asc", "desc"):
        return _fail("--order must be asc or desc")
    try:
        image_key = wx.load_image_key_file(key_dir / "image-key.json")
    except Exception as e:
        print("WARNING: image-key.json unreadable (%s); will retry auto-derivation" % e, file=sys.stderr)
        image_key = None

    account = None
    if args.account_dir:
        account = _resolve(args.account_dir)
    else:
        meta_path = target / "snapshot-meta.json"
        if meta_path.is_file():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                account = Path(meta.get("account_dir", ""))
            except Exception:
                account = None
    if account is not None and not Path(account).is_dir():
        account = None

    contacts = wx.load_contacts(dec)
    exported_at = _now()
    infos = []
    used = set()
    missing = [cid for cid in ids if cid not in contacts]
    if missing:
        print("WARNING: no contact entry for: %s" % ", ".join(missing), file=sys.stderr)
    try:
        for cid in ids:
            nm = contacts.get(cid) or cid
            base = wx.safe_file_stem(nm)
            stem = base
            if stem in used:
                stem = base + "-" + hashlib.md5(cid.encode()).hexdigest()[:6]
            used.add(stem)
            group = {"name": nm, "id": cid, "file_stem": stem}
            info = wx.export_group(dec, out, group, contacts, exported_at,
                                   account_dir=account, order=args.order, image_key=image_key)
            infos.append(info)
        wx.write_index(out, infos, exported_at)
    except Exception as e:
        return _fail("export failed: %s" % e)

    errors = _basic_validate(out, infos)
    result = {
        "ok": not errors,
        "out": str(out),
        "order": args.order,
        "order_label": "最老→最新（正序）" if args.order == "asc" else "最新→最老（倒序）",
        "total_messages": sum(i["total"] for i in infos),
        "chats": [
            {"id": i["id"], "name": i["name"], "file_stem": i.get("file_stem"),
             "total": i["total"], "counts": i["counts"], "first": i["first"], "last": i["last"],
             "html": i["html"], "md": i["md"], "media_exported": i.get("media_exported", 0)}
            for i in infos
        ],
        "validation_errors": errors,
    }
    manifest = {
        "exported_at": exported_at, "order": args.order,
        "order_label": result["order_label"], "out": str(out),
        "total_messages": result["total_messages"], "chats": result["chats"],
    }
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                                       encoding="utf-8")
    _emit(result)
    return 0 if not errors else 1


# ------------------------------------------------------------------ CLI
def main(argv=None):
    ap = argparse.ArgumentParser(description="Local WeChat chat export (snapshot -> decrypt -> list -> export)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("snapshot", help="copy the WeChat db_storage snapshot to the chosen target dir")
    p.add_argument("--target", required=True)
    p.add_argument("--source", default="", help="db_storage path (default: auto-detect the current account)")
    p.add_argument("--quit-restart", action="store_true", dest="quit_restart",
                   help="briefly quit and reopen WeChat after the user agreed; never logs out")
    p.set_defaults(func=cmd_snapshot)

    p = sub.add_parser("decrypt", help="decrypt the snapshot using all_keys.json")
    p.add_argument("--target", required=True)
    p.add_argument("--key-dir", required=True, dest="key_dir")
    p.add_argument("--snapshot", default="")
    p.add_argument("--out", default="")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_decrypt)

    p = sub.add_parser("list-chats", help="list groups / direct chats available in the decrypted snapshot")
    p.add_argument("--target", required=True)
    p.add_argument("--decrypted", default="")
    p.add_argument("--query", default="")
    p.add_argument("--limit", type=int, default=0, help="0 = all matches")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_list_chats)

    p = sub.add_parser("export", help="export selected chats to Markdown + HTML")
    p.add_argument("--target", required=True)
    p.add_argument("--key-dir", required=True, dest="key_dir")
    p.add_argument("--chat-ids", required=True, dest="chat_ids")
    p.add_argument("--order", required=True, choices=["asc", "desc"],
                   help="asc = oldest first; desc = newest first (the user must choose)")
    p.add_argument("--decrypted", default="")
    p.add_argument("--out", default="")
    p.add_argument("--account-dir", default="", dest="account_dir")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_export)

    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
