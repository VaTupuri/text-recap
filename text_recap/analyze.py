"""Read the Messages and Contacts databases (read-only) and compute a year of texting stats.

Nothing here writes to disk or talks to the network.
"""
from __future__ import annotations

import glob
import os
import re
import sqlite3
import statistics
import subprocess
from collections import Counter, defaultdict
from datetime import datetime

HOME = os.path.expanduser("~")
CHAT_DB = os.path.join(HOME, "Library/Messages/chat.db")
AB_GLOBS = [
    os.path.join(HOME, "Library/Application Support/AddressBook/Sources/*/AddressBook-v22.abcddb"),
    os.path.join(HOME, "Library/Application Support/AddressBook/AddressBook-v22.abcddb"),
]
APPLE_EPOCH = 978307200  # 2001-01-01 in Unix time; Messages stores nanoseconds since then
DAY = 86400
MIN_SAMPLES = 25  # reply-time and ghosting stats need this many turns to count
REACT = {2000: "love", 2001: "like", 2002: "dislike", 2003: "haha", 2004: "emphasize", 2005: "question", 2006: "emoji"}


class AccessError(Exception):
    """The Messages database can't be opened, almost always missing Full Disk Access."""


def _ro(path: str) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)


def check_access() -> dict:
    """Report whether Messages and Contacts can be read, without loading anything heavy."""
    out = {"messages": False, "contacts": 0, "error": None}
    try:
        db = _ro(CHAT_DB)
        db.execute("select 1 from message limit 1").fetchall()
        out["messages"] = True
        out["years"] = [
            int(y) for (y,) in db.execute(
                "select distinct strftime('%Y', date/1000000000 + 978307200, 'unixepoch', 'localtime') "
                "from message where date > 0 order by 1 desc")
            if y
        ]
    except sqlite3.Error as e:
        out["error"] = str(e)
    out["contacts"] = len(load_contacts())
    out["icloud"] = icloud_sync()
    return out


def icloud_sync() -> dict:
    """Messages in iCloud state from Messages' own preferences. Best effort: keys can change between macOS versions."""
    def read(key):
        try:
            r = subprocess.run(["defaults", "read", "com.apple.madrid", key],
                               capture_output=True, text=True, timeout=3)
            return r.stdout.strip() if r.returncode == 0 else None
        except (OSError, subprocess.SubprocessError):
            return None
    enabled, more, progress = (read(k) for k in (
        "CloudKitSyncingEnabled", "CloudKitHasAvailableRecordsToDownload", "CloudKitLastDownloadProgress"))
    try:
        pct = round(float(progress) * 100) if progress else None
    except ValueError:
        pct = None
    # The "records available" flag can stay set after a finished sync, so trust the progress figure when there is one.
    downloading = more == "1" and (pct is None or pct < 100)
    return {"known": enabled is not None, "enabled": enabled == "1", "downloading": downloading, "progress": pct}


def coverage(year: int) -> dict:
    """Messages per month for one year, plus the oldest message on this Mac, to spot an incomplete sync."""
    db = _ro(CHAT_DB)
    lo = (datetime(year, 1, 1).timestamp() - APPLE_EPOCH) * 1e9
    hi = (datetime(year + 1, 1, 1).timestamp() - APPLE_EPOCH) * 1e9
    months = dict(db.execute(
        "select cast(strftime('%m', date/1000000000 + 978307200, 'unixepoch', 'localtime') as integer), count(*) "
        "from message where date >= ? and date < ? and associated_message_type = 0 group by 1", (lo, hi)))
    (oldest,) = db.execute("select min(date) from message where date > 0").fetchone()
    last_month = 12 if year < datetime.now().year else datetime.now().month
    counts = [months.get(m, 0) for m in range(1, last_month + 1)]
    typical = sorted(counts)[len(counts) // 2] if counts else 0
    thin = [m + 1 for m, c in enumerate(counts) if c < max(5, typical * 0.15)]
    return {"months": counts, "thin": thin, "total": sum(counts),
            "oldest": datetime.fromtimestamp(oldest / 1e9 + APPLE_EPOCH).strftime("%b %-d, %Y") if oldest else None}


# ---------- contacts ----------
def _digits(s: str | None) -> str:
    d = re.sub(r"\D", "", s or "")
    return d[-10:] if len(d) >= 10 else d


def load_contacts() -> dict:
    names = {}
    for pattern in AB_GLOBS:
        for path in glob.glob(pattern):
            try:
                c = _ro(path)
                people = {
                    pk: " ".join(x for x in (fn, ln) if x) or nick or org
                    for pk, fn, ln, nick, org in c.execute(
                        "select Z_PK, ZFIRSTNAME, ZLASTNAME, ZNICKNAME, ZORGANIZATION from ZABCDRECORD")
                }
                for owner, num in c.execute("select ZOWNER, ZFULLNUMBER from ZABCDPHONENUMBER"):
                    if people.get(owner) and _digits(num):
                        names.setdefault(_digits(num), people[owner])
                for owner, addr in c.execute("select ZOWNER, ZADDRESS from ZABCDEMAILADDRESS"):
                    if people.get(owner) and addr:
                        names.setdefault(addr.lower(), people[owner])
            except sqlite3.Error:
                continue
    return names


# ---------- message text ----------
def decode_body(blob: bytes | None) -> str | None:
    """Pull the plain text out of an `attributedBody` typedstream blob (newer macOS leaves `text` empty)."""
    if not blob:
        return None
    i = blob.find(b"NSString")
    if i < 0:
        return None
    j = blob.find(b"+", i + len("NSString"))
    if j < 0 or j > i + len("NSString") + 6:
        return None
    i = j + 1
    if i >= len(blob):
        return None
    n = blob[i]
    if n == 0x81:
        n = int.from_bytes(blob[i + 1:i + 3], "little"); i += 3
    elif n == 0x82:
        n = int.from_bytes(blob[i + 1:i + 5], "little"); i += 5
    else:
        i += 1
    return blob[i:i + n].decode("utf-8", "replace")


# ---------- analysis ----------
PLAN = re.compile(r"\b(we should|when are (you|u|y'?all) free|who'?s down|anyone down|are (you|u|y'?all) free|"
                  r"let'?s (get|grab|go|do)|wanna (get|grab|go|hang|do)|this weekend|tonight\?)", re.I)
CONFIRM = re.compile(r"\b(see (you|u|ya) (there|then|soon|tmrw|tomorrow)|omw|on my way|i'?m here|here!|pulling up|"
                     r"booked|reservation (is|for)|confirmed|bet see)", re.I)
FLAKE = re.compile(r"(can'?t make it|cant make it|rain ?check|something came up|have to (cancel|bail)|"
                   r"gonna (bail|have to bail)|running late|gonna be late|can'?t come|not gonna make it|next time\b)", re.I)
STOP = set("""i a the to and you u it is that of in for on me my so be just like im i'm its it's this we are was do have
yea yep not with at but if or what no yeah ya ok okay lol haha oh can get go your all up out about he she they them will he's
did dont don't when too how there one an as gonna now were her his then would know think yes ur by from be
i'll i'd i've that's can't didn't doesn't isn't won't we're you're they're let's there's what's
ill id ive thats cant didnt doesnt isnt wont youre theyre lets theres whats r need going got want
has had been am our us him their than also some any more much very really still even here should could""".split())
EMOJI = re.compile("[\U0001F300-\U0001F3FA\U0001F400-\U0001FAFF\u2600-\u27BF]")
URL = re.compile(r"https?://\S+|www\.\S+")


def _ngrams(text: str, n: int) -> set:
    w = re.findall(r"[a-z']+", URL.sub(" ", text.lower().replace("\u2019", "'")))
    return {" ".join(w[i:i + n]) for i in range(len(w) - n + 1)}


def _top(counter: Counter, n: int = 10, min_count: int = 1) -> list:
    return [[k, v] for k, v in counter.most_common() if v >= min_count][:n]


def _looks_unnamed(label: str) -> bool:
    return bool(re.fullmatch(r"[+\d() -]+|.+@.+", label))


def analyze(year: int, progress=lambda msg: None) -> dict:
    try:
        db = _ro(CHAT_DB)
        db.execute("select 1 from message limit 1")
    except sqlite3.Error as e:
        raise AccessError(str(e)) from e

    progress("Reading contacts")
    names = load_contacts()

    def handle_name(h):
        if not h:
            return "?"
        return names.get(h.lower()) or names.get(_digits(h)) or h

    lo = (datetime(year, 1, 1).timestamp() - APPLE_EPOCH) * 1e9
    hi = (datetime(year + 1, 1, 1).timestamp() - APPLE_EPOCH) * 1e9
    now = min(datetime.now().timestamp(), datetime(year + 1, 1, 1).timestamp())

    progress("Reading chats")
    handles = dict(db.execute("select ROWID, id from handle"))
    chats = {}
    for rid, ident, dname, style in db.execute("select ROWID, chat_identifier, display_name, style from chat"):
        chats[rid] = {"ident": ident, "name": dname or None, "group": style == 43, "members": set()}
    for cid, hid in db.execute("select chat_id, handle_id from chat_handle_join"):
        if cid in chats:
            chats[cid]["members"].add(hid)
    msg_chat = dict(db.execute("select message_id, chat_id from chat_message_join"))

    progress("Reading messages")
    rows = db.execute(
        """select ROWID, guid, text, attributedBody, handle_id, is_from_me, date, date_read,
                  associated_message_type, associated_message_guid, associated_message_emoji, item_type
           from message where date >= ? and date < ? order by date""", (lo, hi)).fetchall()

    msgs, reactions, by_guid = [], [], {}
    for rid, guid, text, body, hid, me, date, dread, atype, aguid, aemoji, itype in rows:
        ts = date / 1e9 + APPLE_EPOCH
        cid = msg_chat.get(rid)
        if atype in REACT:
            reactions.append({"type": REACT[atype], "me": bool(me), "hid": hid,
                              "target": re.sub(r"^(p:\d+/|bp:)", "", aguid or ""), "emoji": aemoji})
            continue
        if atype or itype:
            continue
        t = text if text else decode_body(body)
        m = {"guid": guid, "text": (t or "").replace("\ufffc", "").strip(), "hid": hid, "me": bool(me),
             "ts": ts, "cid": cid, "dt": datetime.fromtimestamp(ts)}
        msgs.append(m)
        by_guid[guid] = m

    def chat_label(cid):
        c = chats.get(cid)
        if not c:
            return "?"
        if c["name"]:
            return c["name"]
        if c["group"]:
            ms = sorted(handle_name(handles.get(h)) for h in c["members"])
            return ", ".join(ms[:3]) + (f" +{len(ms) - 3}" if len(ms) > 3 else "")
        return handle_name(c["ident"])

    def who(m):
        return "me" if m["me"] else handle_name(handles.get(m["hid"]))

    def is_group(cid):
        return chats.get(cid, {}).get("group", False)

    per_chat = defaultdict(list)
    for m in msgs:
        if m["cid"] is not None:
            per_chat[m["cid"]].append(m)

    progress("Crunching numbers")
    R = {"year": year, "generated": datetime.now().isoformat(timespec="minutes")}
    first, last = (msgs[0]["dt"], msgs[-1]["dt"]) if msgs else (None, None)
    days_covered = max(1, (last - datetime(year, 1, 1)).days + 1) if last else 1
    R["totals"] = {
        "messages": len(msgs), "sent": sum(m["me"] for m in msgs), "received": sum(not m["me"] for m in msgs),
        "reactions_given": sum(r["me"] for r in reactions), "chats_active": len(per_chat),
        "contacts": len(names), "per_day": round(len(msgs) / days_covered),
        "first": first.strftime("%b %-d") if first else None, "last": last.strftime("%b %-d") if last else None,
    }
    R["by_month"] = sorted(Counter(m["dt"].strftime("%m") for m in msgs).items())
    days = Counter(m["dt"].strftime("%Y-%m-%d") for m in msgs)
    R["busiest_days"] = [[datetime.strptime(d, "%Y-%m-%d").strftime("%b %-d"), n] for d, n in days.most_common(3)]

    dm = Counter({chat_label(c): len(v) for c, v in per_chat.items() if not is_group(c)})
    gc = Counter({chat_label(c): len(v) for c, v in per_chat.items() if is_group(c)})
    R["top_people"] = _top(dm, 5)
    R["top_group_chats"] = _top(gc, 5)
    monthly = defaultdict(Counter)
    for m in msgs:
        if m["cid"] is not None:
            monthly[m["dt"].month][chat_label(m["cid"])] += 1
    R["top_chat_months"] = {mo: c.most_common(1)[0][0] for mo, c in sorted(monthly.items())}

    # 1:1 reply times and ghosting, measured on turns (runs of consecutive messages from one side)
    my_reply, their_reply = defaultdict(list), defaultdict(list)
    ghosted_by_them, ghosted_by_me, turns_mine, turns_theirs = Counter(), Counter(), Counter(), Counter()
    for cid, ms in per_chat.items():
        if is_group(cid) or len(ms) < 2:
            continue
        name = chat_label(cid)
        runs = []
        for m in ms:
            if runs and runs[-1][0] == m["me"]:
                runs[-1][2] = m
            else:
                runs.append([m["me"], m, m])
        for i, (me, _first, last_m) in enumerate(runs):
            nxt = runs[i + 1] if i + 1 < len(runs) else None
            gap = (nxt[1]["ts"] - last_m["ts"]) if nxt else None
            unanswered = (gap is None or gap > DAY) and last_m["ts"] < now - DAY
            if me:
                turns_mine[name] += 1
                if nxt and gap < 7 * DAY:
                    their_reply[name].append(gap)
                ghosted_by_them[name] += unanswered
            else:
                turns_theirs[name] += 1
                if nxt and gap < 7 * DAY:
                    my_reply[name].append(gap)
                ghosted_by_me[name] += unanswered

    def medians(d):
        return sorted(([k, statistics.median(v)] for k, v in d.items() if len(v) >= MIN_SAMPLES), key=lambda x: x[1])

    def rates(num, den):
        return sorted(([k, num[k], round(num[k] / den[k], 3)] for k in den if den[k] >= MIN_SAMPLES),
                      key=lambda x: -x[2])

    they = medians(their_reply)
    R["fastest_repliers"] = they[:4]
    R["slowest_replier"] = they[-1] if len(they) > 1 else None
    all_mine = [g for v in my_reply.values() for g in v]
    R["my_median_reply_sec"] = statistics.median(all_mine) if all_mine else None
    R["ghosted_me_most"] = rates(ghosted_by_them, turns_mine)[:3]
    R["i_ghosted_most"] = rates(ghosted_by_me, turns_theirs)[:3]

    # reactions
    my_haha_to, hype, critic, my_types, my_emoji, react_count = (Counter() for _ in range(6))
    for r in reactions:
        tgt = by_guid.get(r["target"])
        react_count[r["target"]] += 1
        if r["me"]:
            my_types[r["type"]] += 1
            if r["emoji"]:
                my_emoji[r["emoji"]] += 1
            if r["type"] == "haha" and tgt and not tgt["me"]:
                my_haha_to[who(tgt)] += 1
        elif tgt and tgt["me"]:
            reactor = handle_name(handles.get(r["hid"]))
            if r["type"] in ("love", "emphasize"):
                hype[reactor] += 1
            if r["type"] in ("dislike", "question"):
                critic[reactor] += 1
    R["funniest_friend"] = _top(my_haha_to, 3)
    R["hype_person"] = _top(hype, 3)
    R["toughest_critic"] = _top(critic, 3)
    R["my_reactions"] = _top(my_types, 7)
    R["my_emoji_reaction"] = _top(my_emoji, 1)
    R["most_reacted"] = None
    for g, n in react_count.most_common(5):
        if g in by_guid and by_guid[g]["text"]:
            m = by_guid[g]
            R["most_reacted"] = {"from": who(m), "chat": chat_label(m["cid"]), "reactions": n,
                                 "date": m["dt"].strftime("%b %-d"), "text": m["text"][:160]}
            break

    R["late_night"] = _top(Counter(chat_label(m["cid"]) for m in msgs
                                   if m["cid"] is not None and m["dt"].hour < 5), 2)

    # group chats
    main_char, killer = [], Counter()
    plans = defaultdict(lambda: [0, 0])
    for cid, ms in per_chat.items():
        if not is_group(cid) or len(ms) < 100:
            continue
        senders = Counter(who(m) for m in ms)
        top_s, top_n = senders.most_common(1)[0]
        main_char.append([chat_label(cid), top_s, round(top_n / len(ms), 2), len(ms)])
        for a, b in zip(ms, ms[1:]):
            if b["ts"] - a["ts"] > DAY:
                killer[who(a)] += 1
    for m in msgs:
        if m["cid"] is None:
            continue
        if PLAN.search(m["text"]):
            plans[chat_label(m["cid"])][0] += 1
        if CONFIRM.search(m["text"]):
            plans[chat_label(m["cid"])][1] += 1
    R["main_characters"] = sorted(main_char, key=lambda x: -x[3])[:5]
    R["conversation_killer"] = _top(killer, 2)
    R["hardest_plans"] = sorted(([k, p, c] for k, (p, c) in plans.items() if p >= 25),
                                key=lambda x: -x[1] / (x[2] + 1))[:1]
    R["biggest_flake"] = _top(Counter(who(m) for m in msgs if FLAKE.search(m["text"])), 2)

    # words, emoji, longest message
    mine = [m for m in msgs if m["me"]]
    phrases, emo, vibe = Counter(), Counter(), Counter()
    for m in mine:
        grams = set()
        for n in (2, 3):
            grams |= {g for g in _ngrams(m["text"], n)
                      if sum(x not in STOP for x in g.split()) >= (1 if n == 2 else 2)}
        phrases.update(grams)
        emo.update(EMOJI.findall(m["text"]))
        for tok in re.findall(r"\b(lol|lmao|bruh|dude|bro|ngl|tbh|omg|fr)\b", m["text"], re.I):
            vibe[tok.lower()] += 1
    R["my_phrases"] = _top(phrases, 3)
    R["my_top_emoji"] = _top(emo, 3)
    R["my_words"] = _top(vibe, 3)
    R["lol_vs_LOL"] = [sum(len(re.findall(r"\blol\b", m["text"])) for m in mine),
                       sum(len(re.findall(r"\bLOL\b", m["text"])) for m in mine)]
    longest = max(mine, key=lambda m: len(m["text"]), default=None)
    R["longest"] = longest and {"chars": len(longest["text"]), "to": chat_label(longest["cid"]),
                                "date": longest["dt"].strftime("%b %-d"), "text": longest["text"][:120]}
    R["unnamed_in_top"] = sum(_looks_unnamed(k) for k, _ in R["top_people"])
    return R
