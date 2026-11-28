# LP-Builder-Agent (Onyx)

Agent pe Telegram pentru magazinul SuperPractic (Shopify). Îi trimiți un link sau o poză cu un produs, iar el:

- face research despre produs pe internet;
- scrie copy-ul pentru landing page (prin agentul „copywriter”) și ți-l arată pentru aprobare, cu butoanele ✅ Aprob / ✏️ Modific;
- după aprobare creează produsul și pagina în Shopify;
- urcă în Shopify pozele trimise pe Telegram;
- scrie texte de reclamă video cu taguri pentru ElevenLabs (comanda `/copy-ads`).

Botul folosește abonamentul tău Claude (Pro sau Max) prin Claude Agent SDK, nu cheie API plătită separat.

---

## Ce îți trebuie

| | De unde |
|---|---|
| Cont Claude **Pro, Max, Team sau Enterprise** | claude.ai (planul gratuit nu merge) |
| **Python 3.12** sau mai nou | [python.org/downloads](https://www.python.org/downloads/) |
| **Git** | macOS îl are; pe Windows [git-scm.com](https://git-scm.com/download/win) |
| **Claude Code**, doar ca să te loghezi o dată | [code.claude.com/docs/en/setup](https://code.claude.com/docs/en/setup) |
| Un **bot de Telegram** și ID-ul tău de Telegram | pașii de mai jos |
| O **aplicație Shopify** cu acces la Admin API | pașii de mai jos |

---

## 1. Botul de Telegram

1. În Telegram, deschide **@BotFather** și scrie `/newbot`.
2. Alege un nume și un username (trebuie să se termine în `bot`).
3. BotFather îți dă un **token** de forma `123456789:AA...`. Îl pui mai târziu în `.env` la `TELEGRAM_BOT_TOKEN`.
4. Află-ți **ID-ul de Telegram**: scrie-i lui **@userinfobot** și copiază numărul primit. Îl pui la `TELEGRAM_ALLOWED_CHAT_ID`. Doar ID-urile de acolo pot vorbi cu botul (mai multe, separate prin virgulă).
5. Opțional, meniul de comenzi: la @BotFather scrie `/setcommands`, alege botul și trimite:
   ```
   copy_ads - Texte pentru reclame video
   nou - Conversație nouă
   showusage - Cât mai ai din limita Claude
   ```

## 2. Aplicația Shopify

Botul se conectează la magazin cu o aplicație creată în **Shopify Dev Dashboard** și instalată pe magazinul tău.

1. Intră în [dev.shopify.com](https://dev.shopify.com) → **Apps** → **Create app**.
2. La **Access scopes** bifează cel puțin: `read_products`, `write_products`, `read_themes`, `write_themes`, `read_files`, `write_files`.
3. Instalează aplicația pe magazinul tău.
4. Din setările aplicației copiază **Client ID** și **Client secret**. Le pui în `.env` la `SHOPIFY_CLIENT_ID` și `SHOPIFY_CLIENT_SECRET`.
5. `SHOPIFY_STORE` e adresa `.myshopify.com` a magazinului (o vezi în Shopify Admin → Settings → Domains).

Botul își cere singur tokenul de acces și îl reînnoiește la 24 de ore.

---

## 3. Instalare pe macOS

Deschide Terminal (sau Ghostty) și rulează pe rând:

```bash
# 1. Descarci proiectul
cd ~/Desktop
git clone https://github.com/eddbdea/LP-Builder-Agent.git
cd LP-Builder-Agent

# 2. Mediul Python și pachetele
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 3. Fișierul cu chei
cp .env.example .env
open -e .env        # completezi valorile și salvezi

# 4. Te loghezi o dată în Claude cu abonamentul
curl -fsSL https://claude.ai/install.sh | bash
claude              # urmezi pașii din browser, apoi ieși cu /exit

# 5. Faci scriptul de pornire executabil (o singură dată)
chmod +x porneste.sh
```

### Pornire pe macOS

```bash
cd ~/Desktop/LP-Builder-Agent
./porneste.sh
```

- Îți cere parola Mac-ului, ca să-l țină treaz și cu capacul închis cât timp merge botul.
- Lași fereastra deschisă. Oprești botul cu **Control + C**; Mac-ul poate adormi din nou normal.

---

## 4. Instalare pe Windows

Deschide **PowerShell** (nu trebuie ca Administrator).

La instalarea Python, bifează **„Add python.exe to PATH”**.

```powershell
# 1. Descarci proiectul
cd $HOME\Desktop
git clone https://github.com/eddbdea/LP-Builder-Agent.git
cd LP-Builder-Agent

# 2. Mediul Python și pachetele
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 3. Fișierul cu chei
copy .env.example .env
notepad .env        # completezi valorile și salvezi

# 4. Te loghezi o dată în Claude cu abonamentul
irm https://claude.ai/install.ps1 | iex
claude              # urmezi pașii din browser, apoi ieși cu /exit
```

Dacă `Activate.ps1` dă eroare că „rularea scripturilor e dezactivată”, rulează o dată:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

### Pornire pe Windows

Dai dublu-click pe **`porneste.bat`** din folderul proiectului, sau din PowerShell:

```powershell
cd $HOME\Desktop\LP-Builder-Agent
.\porneste.bat
```

- Lași fereastra deschisă. Oprești botul cu **Ctrl + C**.
- Ca să nu adoarmă calculatorul cât merge botul: **Setări → Sistem → Alimentare → Ecran și repaus** → la „Repaus” alegi **Niciodată** (măcar când e la priză).

---

## 5. Folosirea pe Telegram

Scrie-i botului din contul al cărui ID l-ai pus în `.env`.

| Ce scrii | Ce face |
|---|---|
| Un link de produs (AliExpress, Temu, alt magazin) sau o poză | Research, apoi copy-ul pentru landing page, cu butoanele Aprob / Modific |
| ✅ **Aprob** | Creează produsul (ciornă, preț 0) și pagina în Shopify |
| ✏️ **Modific** | Îi scrii ce să schimbe în copy |
| Poze (una sau un album) | Le vede și le poate urca în Shopify |
| `/copy-ads` | Te întreabă de pagina produsului și dacă vrei unghiuri noi, un unghi dat de tine sau variații ale unui unghi câștigător, apoi scrie textele cu taguri pentru ElevenLabs |
| `/nou` | Începe o conversație nouă (uită ce ați vorbit) |
| `/showusage` | Cât ai folosit din limita abonamentului Claude |

În terminal vezi fiecare pas pe care îl face botul și erorile complete.

---

## 6. Structura proiectului

```
LP-Builder-Agent/
├── bot.py                 # botul: Telegram + Claude + uneltele Shopify
├── CLAUDE.md              # instrucțiunile agentului (cum face research, copy, pagini)
├── .claude/skills/        # skill-uri pe care agentul le folosește singur
│   ├── frontend-design/   # design de pagini
│   └── reclame-video/     # texte de reclamă + exemple câștigătoare
├── porneste.sh            # pornire pe macOS (ține Mac-ul treaz)
├── porneste.bat           # pornire pe Windows
├── requirements.txt       # pachetele Python
├── .env.example           # model pentru .env
└── uploads/               # pozele primite pe Telegram (nu se urcă pe GitHub)
```

`.env`, `.venv/` și `uploads/` sunt în `.gitignore` și nu ajung niciodată pe GitHub.

---

## 7. Probleme frecvente

| Problema | Rezolvare |
|---|---|
| `KeyError: 'TELEGRAM_BOT_TOKEN'` (sau alt nume) | Lipsește valoarea din `.env`, sau `.env` nu e în folderul proiectului |
| Botul nu răspunde deloc | Verifică `TELEGRAM_ALLOWED_CHAT_ID`; botul ignoră pe oricine nu e în listă |
| Eroare de autentificare Claude | Rulează din nou `claude` și loghează-te cu contul Pro/Max |
| „Pillow nu e instalat” | `pip install -r requirements.txt` cu mediul `.venv` activat |
| Eroare 401/403 de la Shopify | Client ID / secret greșite, aplicația nu e instalată pe magazin sau lipsesc permisiuni (pasul 2) |
| `/copy-ads` nu folosește formatul de reclame | Verifică dacă există `.claude/skills/reclame-video/SKILL.md` și repornește botul |
| Pe Mac: `permission denied: ./porneste.sh` | `chmod +x porneste.sh` |
