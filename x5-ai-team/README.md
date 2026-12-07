# X-5 AI TEAM – autonomní jádro (MVP)

**Stav:** vývojový prototyp, nikoli veřejně nasazená služba.

## Co je implementováno

- Koordinátor, který předává práci vývojáři nebo nezávislému testerovi přes OpenAI Agents SDK.
- Dva samostatné odborné agenty: Agent 01 – Vývojář a Agent 04 – Tester.
- Trvalá fronta úkolů v SQLite, samostatný worker a HTTP API.
- Výstupy končí ve stavu `awaiting_approval`; vlastník je může schválit nebo odmítnout.
- Agenti nemají nástroje pro zápis do GitHubu, změnu produkce, mazání dat ani práci s tajnými údaji.
- Přístup k API vyžaduje vlastnický token. `/health` je jediný veřejný endpoint.

## Lokální spuštění

Vyžaduje Python 3.12+ a OpenAI API klíč.

```bash
cd x5-ai-team
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Nastav OPENAI_API_KEY a dlouhý náhodný X5_ADMIN_TOKEN v prostředí.
uvicorn api:app --host 127.0.0.1 --port 8000
```

V druhém procesu spusť worker:

```bash
python worker.py
```

Pro lokální test lze nastavit proměnné prostředí před spuštěním; soubor `.env`
se automaticky nenačítá.

## API

Všechny endpointy kromě `GET /health` vyžadují hlavičku
`X-X5-Admin-Token: <X5_ADMIN_TOKEN>`.

- `GET /agents` – seznam dostupných agentů a jejich oprávnění
- `POST /tasks` – vytvoření úkolu: `{"title":"Kontrola návrhu","prompt":"...","agent_id":"coordinator"}`
- `GET /tasks` – historie úkolů
- `GET /tasks/{id}` – detail a výsledek
- `POST /tasks/{id}/review` – `{"decision":"approved"|"rejected","note":"..."}`

Schválení v této verzi pouze zaznamená rozhodnutí vlastníka. Nespouští automaticky
žádný deploy ani zápis do repozitáře.

## Provozní omezení před nasazením

- SQLite je určeno pro první jednovláknový worker na persistentním disku.
- Před škálováním na více workerů nebo instancí přejít na spravovaný PostgreSQL
  a atomické claimování úloh.
- Nasazení vyžaduje cloudový hosting, persistentní disk/databázi, tajné proměnné
  `OPENAI_API_KEY` a `X5_ADMIN_TOKEN`, TLS a omezení síťového přístupu.
- Klíče nikdy nevkládat do HTML, GitHub Pages ani repozitáře.
- Zatím neexistuje přímé napojení na GitHub ani automatické spouštění kódu.
  Agent navrhuje; člověk kontroluje a rozhoduje.

## Ověření

```bash
python -m unittest discover -s tests -v
python -m compileall -q .
```

OpenAI Agents SDK: https://openai.github.io/openai-agents-python/
