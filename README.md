# LP-Builder-Agent (Onyx)

Agent pe Telegram pentru magazinul SuperPractic (Shopify). Îi trimiți un link sau o poză cu un produs, iar el:

- face research despre produs pe internet;
- scrie copy-ul pentru landing page (prin agentul „copywriter”) și ți-l arată pentru aprobare, cu butoanele ✅ Aprob / ✏️ Modific;
- după aprobare creează produsul și pagina în Shopify;
- urcă în Shopify pozele trimise pe Telegram;
- scrie texte de reclamă video cu taguri pentru ElevenLabs (comanda `/copy-ads`).

Botul folosește abonamentul tău Claude (Pro sau Max) prin Claude Agent SDK, nu cheie API plătită separat.

---

## ⚡ Instalare rapidă (recomandat)

O singură comandă instalează tot: botul, Python, pachetele și Claude. Apoi un asistent te întreabă, pe rând, tokenul de Telegram și cheile Shopify, le verifică pe loc și pune pe Desktop scurtătura **„Pornește Onyx”**.

Înainte să începi, ai nevoie de:
- un cont Claude **Pro sau Max**;
- un bot creat la **@BotFather** pe Telegram (pasul 1.1 de mai jos, 2 minute);
- aplicația Shopify cu **Client ID** și **Client secret** (pasul 1.4 de mai jos).

ID-ul tău de Telegram nu trebuie să-l cauți: asistentul te roagă să-i scrii botului „salut” și îl află singur.

### Pe Mac

Deschide **Terminal** (Cmd + Spațiu → scrie „Terminal” → Enter), lipește rândul de mai jos și apasă Enter:

```bash
curl -fsSL https://raw.githubusercontent.com/eddbdea/LP-Builder-Agent/main/instaleaza.sh | bash
```

### Pe Windows

Deschide **PowerShell** (Start → scrie „PowerShell” → Enter), lipește rândul de mai jos și apasă Enter:

```powershell
irm https://raw.githubusercontent.com/eddbdea/LP-Builder-Agent/main/instaleaza.ps1 | iex
```

### Ai primit botul ca folder (zip)?

Dezarhivează-l, apoi:
- **Windows:** dublu-click pe **`instaleaza.bat`**.
- **Mac:** în Terminal scrii `bash ` (cu spațiu), tragi fișierul **`instaleaza.sh`** în fereastră și apeși Enter.

### După instalare

- Pornești botul cu dublu-click pe **„Pornește Onyx”** de pe Desktop. Lași fereastra deschisă cât vrei să meargă botul.
- Vrei să schimbi o cheie? Rulezi din nou comanda de instalare: păstrează ce e bun și te întreabă doar ce vrei să schimbi.
- Botul se instalează în folderul `LP-Builder-Agent` din folderul tău de utilizator.

Mai jos e instalarea manuală, pas cu pas, și de unde iei fiecare cheie.

---

## Ce îți trebuie

| | De unde |
|---|---|
| Cont Claude **Pro, Max, Team sau Enterprise** | claude.ai (planul gratuit nu merge) |
| **Python 3.12** sau mai nou | [python.org/downloads](https://www.python.org/downloads/) |
| **Git** | macOS îl are; pe Windows [git-scm.com](https://git-scm.com/download/win) |
| **Claude Code**, doar ca să te loghezi o dată | [code.claude.com/docs/en/setup](https://code.claude.com/docs/en/setup) |
| Un **bot de Telegram** și ID-ul tău de Telegram | pasul 1 |
| O **aplicație Shopify** cu acces la Admin API | pasul 1 |

---

## 1. Ce pui în `.env` și de unde iei fiecare valoare

Toate cheile stau într-un singur fișier, `.env`, în folderul proiectului. Îl faci din model (`.env.example`) la pasul de instalare. Mai jos e exact de unde iei fiecare valoare.

| Variabila din `.env` | Ce e | De unde o iei |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | Cheia botului de Telegram | @BotFather, pasul 1.1 |
| `TELEGRAM_ALLOWED_CHAT_ID` | ID-ul tău de Telegram | @userinfobot, pasul 1.2 |
| `SHOPIFY_STORE` | Adresa `.myshopify.com` a magazinului | Shopify Admin, pasul 1.3 |
| `SHOPIFY_CLIENT_ID` | ID-ul aplicației Shopify | Shopify Dev Dashboard, pasul 1.4 |
| `SHOPIFY_CLIENT_SECRET` | Parola aplicației Shopify | Shopify Dev Dashboard, pasul 1.4 |
| `SHOPIFY_API_VERSION` | Versiunea API Shopify | Lași `2026-10` |
| `MODEL_RESEARCH`, `EFFORT_RESEARCH`, `MODEL_COPY`, `EFFORT_COPY` | Ce model Claude folosește botul | Opțional, lași cum sunt |

Nu ai nevoie de cheie API Anthropic: botul folosește abonamentul tău Claude, după ce te loghezi o dată cu comanda `claude` (pasul de instalare).

### 1.1 `TELEGRAM_BOT_TOKEN` — tokenul botului

1. Deschide Telegram (pe telefon sau calculator).
2. Caută **@BotFather** (are bifă albastră) și apasă **Start**.
3. Scrie `/newbot`.
4. Când te întreabă de **nume**, scrie numele afișat al botului, de exemplu `Onyx SuperPractic`.
5. Când te întreabă de **username**, scrie un nume unic care se termină în `bot`, de exemplu `onyx_superpractic_bot`.
6. BotFather îți răspunde cu un mesaj care conține tokenul, de forma:
   ```
   123456789:AAH4k...restul-tokenului
   ```
7. Copiază tot tokenul și pune-l în `.env`:
   ```
   TELEGRAM_BOT_TOKEN=123456789:AAH4k...restul-tokenului
   ```
8. Deschide botul nou (linkul `t.me/...` din mesajul lui BotFather) și apasă **Start**, ca să-ți poată scrie.

Ai pierdut tokenul? La @BotFather scrie `/mybots` → alegi botul → **API Token**.

Un bot poate rula pe **un singur calculator odată**. Dacă îl pornești în două locuri cu același token, Telegram dă eroare de conflict. Fiecare om care vrea botul lui își face propriul bot la @BotFather.

Opțional, meniul de comenzi: la @BotFather scrie `/setcommands`, alege botul și trimite:
```
copy_ads - Texte pentru reclame video
nou - Conversație nouă
showusage - Cât mai ai din limita Claude
```

### 1.2 `TELEGRAM_ALLOWED_CHAT_ID` — ID-ul tău de Telegram

1. În Telegram caută **@userinfobot** și apasă **Start**.
2. Îți răspunde cu datele tale. Copiază numărul de la **Id**, de exemplu `123456789`.
3. Pune-l în `.env`:
   ```
   TELEGRAM_ALLOWED_CHAT_ID=123456789
   ```
4. Pentru mai mulți oameni, pui ID-urile separate prin virgulă, fără spații: `123456789,987654321`.

Botul ignoră pe oricine nu e în lista asta.

### 1.3 `SHOPIFY_STORE` — adresa magazinului

1. Intră în **Shopify Admin** (admin.shopify.com).
2. **Settings** (Setări, stânga jos) → **Domains** (Domenii).
3. Copiază domeniul care se termină în **`.myshopify.com`**, de exemplu `magazinul-tau.myshopify.com`. Nu domeniul tău public (gen `superpractic.com`).
4. Pune-l în `.env`, fără `https://`:
   ```
   SHOPIFY_STORE=magazinul-tau.myshopify.com
   ```

### 1.4 `SHOPIFY_CLIENT_ID` și `SHOPIFY_CLIENT_SECRET` — aplicația Shopify

Botul vorbește cu magazinul printr-o aplicație creată de tine în **Shopify Dev Dashboard**. Aplicația și magazinul trebuie să fie în aceeași organizație Shopify (contul cu care deții magazinul).

**A. Creezi aplicația**
1. Intră pe **[dev.shopify.com/dashboard](https://dev.shopify.com/dashboard)** și loghează-te cu contul magazinului.
2. Apasă **Create app**.
3. Dă-i un nume, de exemplu `Onyx Bot`, și apasă **Create**.

**B. Alegi permisiunile și publici o versiune**
1. În aplicație, în meniul din stânga, apasă **Versions**.
2. La **App URL** poți lăsa `https://shopify.dev/apps/default-app-home` (botul nu are interfață în Shopify).
3. La **Access** → **Scopes**, adaugă:
   ```
   read_products,write_products,read_themes,write_themes,read_files,write_files
   ```
4. Apasă **Release**, apoi încă o dată **Release** în fereastra de confirmare.

**C. Instalezi aplicația pe magazin**
1. Mergi la **Home** (stânga sus, în aplicație).
2. Apasă **Install app**, alege magazinul tău și apasă **Install**.
3. Acceptă permisiunile cerute.

**D. Copiezi cheile**
1. În aplicație, apasă **Settings**.
2. La **Credentials** copiază **Client ID** și **Client secret** (apeși pe ochi sau pe copiere ca să vezi secretul).
3. Pune-le în `.env`:
   ```
   SHOPIFY_CLIENT_ID=a1b2c3...
   SHOPIFY_CLIENT_SECRET=shpss_...
   ```

Botul își cere singur tokenul de acces cu aceste chei și îl reînnoiește la 24 de ore. Nu trebuie să copiezi niciun alt token din Shopify.

Dacă adaugi mai târziu permisiuni noi, faci o versiune nouă (pasul B) și le aprobi în Shopify Admin → Apps.

### Exemplu de `.env` completat

```
TELEGRAM_BOT_TOKEN=123456789:AAH4k...
TELEGRAM_ALLOWED_CHAT_ID=123456789
SHOPIFY_STORE=magazinul-tau.myshopify.com
SHOPIFY_CLIENT_ID=a1b2c3...
SHOPIFY_CLIENT_SECRET=shpss_...
SHOPIFY_API_VERSION=2026-10
MODEL_RESEARCH=sonnet
EFFORT_RESEARCH=medium
MODEL_COPY=sonnet
EFFORT_COPY=high
```

Fără ghilimele și fără spații în jurul lui `=`. `.env` nu se urcă niciodată pe GitHub și nu se trimite pe grupuri: cine are cheile are acces la magazin.

---

## 2. Instalare pe macOS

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

## 3. Instalare pe Windows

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

## 4. Folosirea pe Telegram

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

## 5. Structura proiectului

```
LP-Builder-Agent/
├── bot.py                 # botul: Telegram + Claude + uneltele Shopify
├── CLAUDE.md              # instrucțiunile agentului (cum face research, copy, pagini)
├── .claude/skills/        # skill-uri pe care agentul le folosește singur
│   ├── frontend-design/   # design de pagini
│   └── reclame-video/     # texte de reclamă + exemple câștigătoare
├── instaleaza.sh          # instalare automată pe macOS
├── instaleaza.ps1         # instalare automată pe Windows
├── instaleaza.bat         # dublu-click pentru instaleaza.ps1 (Windows)
├── configureaza.py        # asistentul care completează .env și verifică cheile
├── porneste.sh            # pornire pe macOS (ține Mac-ul treaz)
├── porneste.bat           # pornire pe Windows
├── requirements.txt       # pachetele Python
├── .env.example           # model pentru .env
└── uploads/               # pozele primite pe Telegram (nu se urcă pe GitHub)
```

`.env`, `.venv/` și `uploads/` sunt în `.gitignore` și nu ajung niciodată pe GitHub.

---

## 6. Probleme frecvente

| Problema | Rezolvare |
|---|---|
| `KeyError: 'TELEGRAM_BOT_TOKEN'` (sau alt nume) | Lipsește valoarea din `.env`. Rulează asistentul: `.venv/bin/python configureaza.py` (Mac) sau `.venv\Scripts\python configureaza.py` (Windows) |
| Comanda rapidă spune că nu poate descărca botul | Proiectul e privat pe GitHub: cere folderul ca zip și folosește varianta „Ai primit botul ca folder” |
| Botul nu răspunde deloc | Verifică `TELEGRAM_ALLOWED_CHAT_ID`; botul ignoră pe oricine nu e în listă |
| Eroare de autentificare Claude | Rulează din nou `claude` și loghează-te cu contul Pro/Max |
| „Pillow nu e instalat” | `pip install -r requirements.txt` cu mediul `.venv` activat |
| Eroare 401/403 de la Shopify | Client ID / secret greșite, aplicația nu e instalată pe magazin sau lipsesc permisiuni (pasul 1.4) |
| `Conflict: terminated by other getUpdates request` | Același bot rulează și pe alt calculator; oprește-l acolo sau fă-ți bot propriu (pasul 1.1) |
| `/copy-ads` nu folosește formatul de reclame | Verifică dacă există `.claude/skills/reclame-video/SKILL.md` și repornește botul |
| Pe Mac: `permission denied: ./porneste.sh` | `chmod +x porneste.sh` |
