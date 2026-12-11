# Text Recap

**[⬇ Download Text Recap for Mac](https://github.com/VaTupuri/text-recap/releases/latest/download/Text-Recap.zip)** (macOS 14 or newer). Open it, then double-click Text Recap. The first time, macOS blocks it: go to System Settings → Privacy & Security and click **Open Anyway**.

Your year in iMessages, made into a Wrapped-style slideshow you can share. It finds your top people and group chats, your funniest friend, who ghosted you, your busiest day, your top emoji and more.

**Everything runs on your Mac.** Text Recap reads your Messages and Contacts databases read-only, does the math locally and shows the result in your browser. Nothing is uploaded, and there's no account or server.

## Requirements

- A Mac with Messages signed in. For your full history, turn on **Messages in iCloud** (System Settings → your name → iCloud → Messages) and let it finish syncing.
- Python 3.9 or newer. The one that ships with macOS works.

## Install

```bash
pipx install git+https://github.com/VaTupuri/text-recap
```

Or run it straight from a checkout, with no install:

```bash
python3 -m text_recap
```

## Run

```bash
text-recap
```

Your browser opens the app. Pick a year and click **Make my recap**. Use the arrow keys or click to move between slides. **Save slide as image** downloads a 1080×1920 PNG sized for Instagram stories.

### First run: Full Disk Access

macOS protects Messages, so the terminal you run `text-recap` from needs **Full Disk Access**. The app walks you through it:

1. System Settings → Privacy & Security → Full Disk Access.
2. Turn on your terminal app (Terminal, iTerm, Warp…).
3. Quit the terminal with ⌘Q, reopen it and run `text-recap` again.

If friends show up as phone numbers, your contacts aren't on this Mac. Turn on **Contacts** in iCloud settings and wait for it to sync.

## Other options

```bash
text-recap --year 2025               # a different year
text-recap --export recap.html       # one standalone file you can open anywhere
text-recap --json                    # the raw stats
```

## Privacy and safety

- Messages and Contacts are opened read-only (`mode=ro`). Nothing is ever written to them.
- The local server only listens on `127.0.0.1` and requires a random per-run token, so other websites can't read your data.
- No network requests and no analytics. Fonts are the system's own.

## How it works

| File | What it does |
|---|---|
| `text_recap/analyze.py` | Reads `~/Library/Messages/chat.db` and the Contacts database, computes the stats |
| `text_recap/slides.py` | Turns stats into slide copy, skipping any slide without enough data |
| `text_recap/server.py` | The local server behind the UI |
| `text_recap/web/index.html` | Setup screen, slideshow and image export |

Some categories are approximate. Flakes and plans match keywords like "can't make it" and "who's down". Ghosting counts a turn as unanswered after 24 hours. Reply times and ghost rates only count people with at least 25 back-and-forths.

## Share it with friends as an app

```sh
sh packaging/build_app.sh
```

This builds `dist/Text-Recap.zip`. Send the zip (AirDrop, Messages, Drive). Your friend:

1. Unzips it and drags **Text Recap** into Applications.
2. Double-clicks it. The app isn't from the App Store, so macOS blocks the first launch: open
   **System Settings → Privacy & Security**, scroll down and click **Open Anyway**.
3. Follows the steps in the page that opens: Full Disk Access for Text Recap, then the
   "Get your full history" guide if older months are missing.

The app has no Dock icon. Quit it from the button in the page, or close the tab and it exits by itself.
The app is universal (Apple silicon and Intel) and needs macOS 14 Sonoma or newer.
