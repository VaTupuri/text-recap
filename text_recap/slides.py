"""Turn the stats from analyze() into slide copy. Each slide is skipped when its data is too thin."""
from __future__ import annotations

import subprocess

THEMES = ["purple", "pink", "lime", "blue", "orange", "ink"]


def first_name() -> str:
    try:
        full = subprocess.run(["id", "-F"], capture_output=True, text=True, timeout=2).stdout.strip()
        return full.split()[0] if full else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _n(x) -> str:
    return f"{x:,}"


def _dur(sec: float) -> tuple:
    if sec < 90:
        return f"{round(sec)} sec", f"{round(sec)} seconds"
    if sec < 5400:
        return f"{round(sec / 60)} min", f"{round(sec / 60)} minutes"
    return f"{sec / 3600:.1f} hr", f"{sec / 3600:.1f} hours"


def _who(name: str, cap: bool = False) -> str:
    return ("You" if cap else "you") if name == "me" else name


def _times(a: int, b: int) -> str:
    r = a / b if b else 0
    return f"{r:.0f}x" if r >= 3 else f"{r:.1f}x"


def build(R: dict, name: str | None = None) -> list:
    name = first_name() if name is None else name
    T = R["totals"]
    year = R["year"]
    S = []

    def add(kind="stat", **kw):
        S.append({"kind": kind, **kw})

    add("title", kicker="YOUR YEAR IN TEXTS", big=f"{name + chr(39) + 's ' if name else 'Your '}{year}\nin texts",
        sub=f"{_n(T['messages'])} messages. {_n(T['chats_active'])} chats. Let's get into it.")

    if not T["messages"]:
        add(kicker="HMM", big="No texts yet", sub=f"There are no messages from {year} on this Mac.")
        return _theme(S)

    ratio = T["received"] / T["sent"] if T["sent"] else 0
    tail = (f"Your friends out-talked you {ratio:.1f} to 1." if ratio > 1.3 else
            "You out-talked your friends." if ratio < 0.77 else "A pretty even split.")
    add(kicker="This year you got through", big=f"{_n(T['messages'])} texts",
        sub=f"About {_n(T['per_day'])} a day. You sent {_n(T['sent'])} and got {_n(T['received'])} back. {tail}",
        detail=f"{T['first']} to {T['last']}, {year}")

    people = R["top_people"]
    if people:
        top, n = people[0]
        rest = sum(v for _, v in people[1:])
        sub = f"{_n(n)} messages."
        if len(people) > 2 and n > rest:
            sub += f" That's more than your next {len(people) - 1} DMs combined."
        months = [m for m, c in R["top_chat_months"].items() if c == top]
        add(kicker="Your #1 texting partner", big=top, sub=sub,
            detail=f"Your busiest chat in {len(months)} of 12 months." if len(months) >= 2 else None)
    if len(people) >= 3:
        add("list", title="Your top DMs", rows=[[p, _n(v)] for p, v in people])
    if len(R["top_group_chats"]) >= 3:
        add("list", title="Your top group chats", rows=[[p, _n(v)] for p, v in R["top_group_chats"]])
    if len(R["main_characters"]) >= 2:
        add("list", title="Group chat main characters",
            rows=[[f"{c}: {_who(p, True)}", f"{round(s * 100)}%"] for c, p, s, _ in R["main_characters"]],
            note="Share of each chat's messages sent by one person.")

    f = R["funniest_friend"]
    if f and f[0][1] >= 10:
        runner = f"Runners-up: " + " and ".join(f"{p} ({v})" for p, v in f[1:3]) + "." if len(f) > 1 else None
        more = f" That's {_times(f[0][1], f[1][1])} more than anyone else." if len(f) > 1 and f[0][1] >= 2 * f[1][1] else ""
        add(kicker="Funniest friend", big=f[0][0], sub=f"You hit Haha on their texts {_n(f[0][1])} times.{more}",
            detail=runner)

    h = R["hype_person"]
    if h and h[0][1] >= 10:
        add(kicker="Biggest hype person", big=h[0][0],
            sub=f"{_n(h[0][1])} hearts and !!s on your texts."
                + (f" {h[1][0]} came second with {_n(h[1][1])}." if len(h) > 1 else ""))

    c = R["toughest_critic"]
    if c and c[0][1] >= 5:
        tied = len(c) > 1 and c[1][1] == c[0][1]
        big = f"{c[0][0]} & {c[1][0]}" if tied else c[0][0]
        sub = (f"Tied at {c[0][1]} thumbs-downs and question marks each." if tied else
               f"{c[0][1]} thumbs-downs and question marks on your texts.")
        fan = h and h[0][0] in (c[0][0], c[1][0] if tied else None)
        add(kicker="Toughest critic" + ("s" if tied else ""), big=big, sub=sub,
            detail="Your biggest fan is also your harshest critic." if fan else None)

    g1, g2 = R["ghosted_me_most"], R["i_ghosted_most"]
    if g1 and g2:
        add("two", kicker="The ghost report",
            cols=[["Ghosted you most", g1[0][0], f"{round(g1[0][2] * 100)}% of the times you texted, no reply came for over a day."],
                  ["You ghosted most", g2[0][0], f"{round(g2[0][2] * 100)}% of the times they texted, you took over a day to reply, or never did."]])

    fr, sl = R["fastest_repliers"], R["slowest_replier"]
    if fr and sl:
        short, _ = _dur(fr[0][1])
        mine = _dur(R["my_median_reply_sec"])[1] if R["my_median_reply_sec"] else None
        names = ", ".join(p for p, _ in fr[:-1]) + (f" and {fr[-1][0]}" if len(fr) > 1 else fr[0][0])
        add("two", kicker="Reply speed",
            cols=[["Fastest friends" if len(fr) > 1 else "Fastest friend", short,
                   f"{names} typically answer{'s' if len(fr) == 1 else ''} in about that."],
                  ["Slowest friend", _dur(sl[1])[0],
                   f"{sl[0]}'s typical reply time." + (f" Yours: {mine}." if mine else "")]])

    fl = R["biggest_flake"]
    if fl and fl[0][1] >= 5:
        me = fl[0][0] == "me"
        add(kicker=f"Biggest flake of {year}", big="You." if me else fl[0][0],
            sub=f"{fl[0][1]} \"can't make it\", \"running late\" and \"rain check\" texts.",
            detail=(f"{_who(fl[1][0], True)} nearly took the title with {fl[1][1]}." if len(fl) > 1 else None))

    hp = R["hardest_plans"]
    if hp:
        chat, p, k = hp[0]
        add(kicker="Hardest chat to make plans in", big=chat,
            sub=f"{p} \"we should\" and \"who's down\" texts, but only {k} \"see you there\"s.")

    ck = R["conversation_killer"]
    if ck and ck[0][1] >= 10:
        me = ck[0][0] == "me"
        add(kicker="Conversation killer", big="You." if me else ck[0][0],
            sub=f"{ck[0][1]} times, {'your' if me else 'their'} text was the last one before a group chat went quiet for a full day.",
            detail=(f"{_who(ck[1][0], True)} came second with {ck[1][1]}." if len(ck) > 1 else None))

    ln = R["late_night"]
    if ln and ln[0][1] >= 50:
        add(kicker="After midnight", big=_n(ln[0][1]), sub=f"messages with {ln[0][0]} between midnight and 5 a.m.",
            detail=(f"{ln[1][0]} was second with {_n(ln[1][1])}." if len(ln) > 1 else None))

    if R["busiest_days"]:
        d, n = R["busiest_days"][0]
        add(kicker="Busiest day of the year", big=d,
            sub=f"{_n(n)} messages in one day, {_times(n, max(T['per_day'], 1))} your daily average.",
            detail=(f"Runner-up: {R['busiest_days'][1][0]}, with {_n(R['busiest_days'][1][1])}." if len(R["busiest_days"]) > 1 else None))

    lol, LOL = R["lol_vs_LOL"]
    lines = []
    if R["my_words"]:
        lines.append("Your words: " + ", ".join(f"\"{w}\" ({v})" for w, v in R["my_words"]))
    if R["my_phrases"]:
        lines.append("Go-to phrases: " + ", ".join(f"\"{p}\"" for p, _ in R["my_phrases"]))
    if R["my_reactions"]:
        r, v = R["my_reactions"][0]
        lines.append(f"Favorite tapback: {r} ({_n(v)} times)")
    if lol + LOL >= 20 or lines:
        add("bullets", kicker="How you text",
            big=f"lol {lol}, LOL {LOL}" if lol + LOL >= 20 else "Your style", lines=lines)

    em = R["my_top_emoji"]
    if em:
        add(kicker="Your top emoji", big="  ".join(e for e, _ in em),
            sub=", ".join(_n(v) for _, v in em) + " uses.",
            detail=(f"Favorite emoji reaction: {R['my_emoji_reaction'][0][0]}, {R['my_emoji_reaction'][0][1]} times."
                    if R["my_emoji_reaction"] else None))

    lg = R["longest"]
    if lg and lg["chars"] >= 300:
        add(kicker="Longest text you sent", big=f"{_n(lg['chars'])} characters",
            sub=f"To {lg['to']} on {lg['date']}. It opened with \"{_snip(lg['text'])}\"")

    mr = R["most_reacted"]
    if mr and mr["reactions"] >= 4:
        add(kicker="Most reacted text of the year", big=f"{mr['reactions']} reactions",
            sub=f"{_who(mr['from'], True)} in {mr['chat']}, {mr['date']}: \"{_snip(mr['text'], 90)}\"")

    add("end", big=f"That was your {year}.", sub=f"{_n(T['messages'])} texts later. See you next year.")
    return _theme(S)


def _snip(t: str, n: int = 60) -> str:
    t = " ".join(t.split())
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + "..."


def _theme(slides: list) -> list:
    for i, s in enumerate(slides):
        s["theme"] = "purple" if s["kind"] == "title" else "ink" if s["kind"] == "end" else THEMES[i % len(THEMES)]
    return slides
