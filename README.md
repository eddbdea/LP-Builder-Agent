# 🤖 Onyx — agentul SuperPractic pe Telegram

Îi trimiți pe Telegram un link sau o poză cu un produs. Onyx face research, scrie textele pentru pagina de produs, iar după ce le aprobi, creează produsul și pagina în Shopify. Tot el scrie texte pentru reclame video (`/copy-ads`) și face poze de produs cu GPT pe șabloanele tale (`/poze`).

---

## Instalare în 3 pași

### 1. Pregătește 3 lucruri (10 minute)

| Ce | Cum |
|---|---|
| **Cont Claude Pro sau Max** | Pe [claude.ai](https://claude.ai). Planul gratuit nu merge. |
| **Un bot de Telegram** | În Telegram, scrie-i lui **@BotFather** `/newbot`, alege un nume și un username care se termină în `bot`. Păstrează **tokenul** primit. |
| **Cheile Shopify** | Pe [dev.shopify.com/dashboard](https://dev.shopify.com/dashboard): **Create app** → la **Versions** pui permisiunile de mai jos și apeși **Release** → **Install app** pe magazin → din **Settings** copiezi **Client ID** și **Client secret**. |

Opțional, pentru poze cu GPT (`/poze`): o **cheie API OpenAI** de pe [platform.openai.com/api-keys](https://platform.openai.com/api-keys), cu bani în cont. Se plătește separat de abonamentul ChatGPT.

Permisiunile Shopify (le lipești așa):
```
read_products,write_products,read_themes,write_themes,read_files,write_files
```

### 2. Lipește o comandă

**Mac:** deschide **Terminal** (Cmd + Spațiu → „Terminal”) și lipește:
```bash
curl -fsSL https://raw.githubusercontent.com/eddbdea/LP-Builder-Agent/main/instaleaza.sh | bash
```

**Windows:** deschide **PowerShell** (Start → „PowerShell”) și lipește:
```powershell
irm https://raw.githubusercontent.com/eddbdea/LP-Builder-Agent/main/instaleaza.ps1 | iex
```

### 3. Răspunde la întrebări

Instalarea face singură partea tehnică, apoi te întreabă pe rând:
- tokenul de la @BotFather;
- să-i scrii botului „salut” pe Telegram (așa îți află singur ID-ul);
- linkul magazinului din Shopify Admin, Client ID și Client secret;
- cheia OpenAI (opțional, o poți sări);
- să te loghezi în Claude, în browser.

Le verifică pe loc și îți spune dacă ceva e greșit.

**Gata.** Pe Desktop ai **„Pornește Onyx”**. Dublu-click și botul merge.

---

## Folosire

- **Pornești:** dublu-click pe **„Pornește Onyx”**. Lași fereastra deschisă; calculatorul nu adoarme, nici cu capacul închis.
- **Oprești:** **Ctrl + C** în fereastra botului.
- **Vorbești cu el:** pe Telegram, din contul tău.

| Pe Telegram | Ce face |
|---|---|
| Link sau poză cu un produs | Research + textele paginii, cu butoanele ✅ Aprob / ✏️ Modific |
| ✅ **Aprob** | Creează produsul (ciornă) și pagina în Shopify |
| `/copy-ads` | Texte pentru reclame video, cu taguri pentru ElevenLabs |
| `/poze` | Câte o poză cu GPT pe fiecare șablon al tău; după aprobare le urcă în Shopify ca WebP |
| Poză cu descrierea `/sablon Nume: ce e` | Salvează designul tău ca șablon pentru `/poze` |
| `/sabloane` · `/sterge_sablon nume` | Vezi șabloanele · șterge unul |
| 💾 **Salvează regula** | Când îl corectezi, ține minte corectura (pentru toți cei care folosesc botul) |
| `/reguli` · `/sterge 2` | Ce a învățat · șterge regula 2 |
| `/nou` | Conversație nouă |
| `/showusage` | Cât mai ai din limita Claude |

---

## Actualizare

Când apare o versiune nouă pe GitHub:
- **Simplu:** dublu-click pe **„Actualizează Onyx”** de pe Desktop. Merge pe Mac și pe Windows, cu sau fără Git.
- **Cu Git** (dacă ai instalat cu Git): în folderul botului rulezi `git pull`.

Cheile (`.env`), pozele și regulile tale rămân neatinse. După actualizare oprești botul (Ctrl + C) și îl pornești din nou.

---

## Ceva nu merge?

| Problema | Ce faci |
|---|---|
| Vrei să schimbi o cheie (sau să adaugi cheia OpenAI) | Rulezi din nou comanda de instalare: păstrează ce e bun și întreabă doar ce schimbi |
| `/poze` spune că OpenAI a refuzat | Verifică banii din contul OpenAI și dacă organizația e verificată (platform.openai.com → Settings) |
| Botul nu răspunde | Verifică dacă fereastra botului e deschisă și dacă îi scrii din contul tău |
| „Conflict: terminated by other getUpdates” | Același bot merge și pe alt calculator. Fiecare om își face botul lui la @BotFather |
| Comanda nu poate descărca botul | Proiectul e privat: cere folderul ca zip, dezarhivează-l și dă dublu-click pe `instaleaza.bat` (Windows) sau rulează `bash instaleaza.sh` (Mac) |
| Altceva | Trimite un screenshot cu fereastra botului lui Eduard |

Pașii detaliați, instalarea manuală și toate problemele cunoscute sunt în **[GHID-DETALIAT.md](GHID-DETALIAT.md)**.
