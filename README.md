# Coffee Expert Agent

AI agent that answers coffee and tea questions from a local knowledge base, shows the source of every answer,
and only calls an AI model (Google Gemini, free tier) when the local data is not enough.
It also has visual learning tools: flavor wheel, roast levels, barista queue, 3D globe and step-by-step 3D brewers.

- Live web version: https://vanler01.github.io/coffee-expert-agent/
- UI languages: Thai, English, Chinese, Japanese, German, French, Italian

## Install on macOS

Needs Python 3.10 or newer (`python3 --version`). If it is older, install Python from
https://www.python.org/downloads/macos/ or run `brew install python`.

```bash
git clone https://github.com/Vanler01/CoffeeExpertAgent.git ~/CoffeeExpertAgent
bash ~/CoffeeExpertAgent/เริ่มโปรแกรม-macOS.command
```

The first run sets up everything (about 1–2 minutes, ~80 MB) and opens the app.
Next time, run only the second line. To update: `git -C ~/CoffeeExpertAgent pull`.
To use the AI, put your key in `~/CoffeeExpertAgent/.env` (copy `.env.example`).
Windows: double-click `เริ่มโปรแกรม-Windows.bat` instead.

## Run from source (developers)

Needs Python 3.13 and Node.js (for the web tests).

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env        # add your own GEMINI_API_KEY (free at https://aistudio.google.com/apikey)
.venv/bin/python server.py  # opens the app in your browser
.venv/bin/python check.py   # all tests, offline, no API calls (AI is mocked)
```

Without an API key the app still gives instant answers from the local knowledge base
(ratios, temperatures, roast levels, origins…). Questions that need the AI ask you for a key.
To try the AI flow without a key or quota, turn on **🧪 Test mode** in ⚙️ Settings (mock AI answers).
On macOS, `pywebview` opens the app in its own window; elsewhere it opens in your browser.

## Project layout

| Path | What |
|---|---|
| `agent.py`, `verdict.py`, `retrieval.py`, `quick_answers.py` | Answer pipeline: instant local answers → fact-checked verdict → RAG + Gemini |
| `data/` | Knowledge base (`data/coffee/*.md`) and structured data (JSON) |
| `ui/` | The whole interface (HTML/CSS/JS, no framework), shared by the desktop app and the web |
| `web/` | Web build (`build.py`), JS port of the engine + tests against Python, Cloudflare Worker proxy (`web/worker/`) |
| `android/` | Android app (WebView wrapper of the web version) |
| `tests/` | Unit tests |

## Images

Bean and menu photos are from Wikimedia Commons (credits per photo in `data/images_*.json`).
They are served from a Cloudflare Worker (`web/worker/public/img/`). Set `CEA_IMAGE_BASE` to your own Worker URL
to show them; without it, the photos are simply hidden.

## License

- Code: MIT — see `LICENSE`
- Knowledge base and data: CC BY-SA 4.0, with exceptions — see `LICENSE-DATA`
- Third-party software and data: see `THIRD_PARTY_NOTICES`

The coffee and tea information is for learning. Check important facts with a qualified source.
