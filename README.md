# 🤖 Onyx — Agent Pagini Shopify & Texte Reclame

Îi trimiți pe Telegram linkul unui produs. Onyx:
1. face research și scrie textele paginii de produs;
2. după ce le aprobi, creează produsul și pagina în Shopify;
3. îți cere o poză cu produsul pe fundal alb și face 3 poze pe șabloanele tale (Înainte–după, Comparație, Cum se folosește);
4. după ce le aprobi, le pune singur pe pagină.

Mai scrie și texte pentru reclame video (`/copy-ads`) și ține minte corecturile tale.

Merge pe **Mac** și pe **Windows**.

---

## Vrei doar să folosești botul lui Eduard?

Nu instalezi nimic. Pe Telegram îi scrii lui **@userinfobot**, apeși START și îi trimiți lui Eduard numărul de la „Id”. După ce te adaugă, intri pe **https://t.me/lponyxbot**, apeși START și îi scrii.

Instalarea de mai jos e doar dacă vrei botul tău, pe calculatorul tău.

---

## Instalare

### 1. Ce îți trebuie

| | Unde îl faci |
|---|---|
| **Cont Claude Pro sau Max** | [claude.ai](https://claude.ai) |
| **Cont ChatGPT Plus sau Pro**, pentru poze | [chatgpt.com](https://chatgpt.com) |
| **Un bot de Telegram al tău** | În Telegram, scrie-i lui **@BotFather** `/newbot`, alege un nume și un username care se termină în `bot`. Păstrează **tokenul** primit. Nu folosi tokenul botului lui Eduard: același bot nu poate rula pe două calculatoare deodată. |
| **Cheile Shopify** | Aplicația botului e **deja creată și instalată** pe magazinul SuperPractic, deci nu creezi și nu instalezi alta. Iei doar cheile ei: intri pe [dev.shopify.com/dashboard](https://dev.shopify.com/dashboard) cu contul tău de Shopify → deschizi aplicația botului → **Settings** → copiezi **Client ID** și **Client secret**. Adresa magazinului (`....myshopify.com`) o vezi în Shopify Admin → Settings → Domains. Dacă nu vezi aplicația în Dev Dashboard, cere-i lui Eduard cheile pe privat. |

Doar pentru **alt magazin**, care nu are încă aplicația: pe [dev.shopify.com/dashboard](https://dev.shopify.com/dashboard) → **Create app** → **Versions**: pui permisiunile de mai jos și apeși **Release** → **Install app** pe magazin → din **Settings** copiezi **Client ID** și **Client secret**.

Permisiunile Shopify (le lipești așa):
```
read_products,write_products,read_themes,write_themes,read_files,write_files,read_content,write_content,read_publications,write_publications
```

### 2. Lipește o comandă

**Mac:** deschide **Terminal** (Cmd + Spațiu → scrii „Terminal” → Enter) și lipește:
```bash
curl -fsSL https://raw.githubusercontent.com/eddbdea/LP-Builder-Agent/main/instaleaza.sh | bash
```

**Windows:** deschide **PowerShell** (Start → scrii „PowerShell” → Enter) și lipește:
```powershell
irm https://raw.githubusercontent.com/eddbdea/LP-Builder-Agent/main/instaleaza.ps1 | iex
```

### 3. Răspunde la întrebări

Instalarea face singură partea tehnică, apoi te întreabă pe rând:
- tokenul de la @BotFather;
- să-i scrii botului „salut” pe Telegram (așa îți află singur ID-ul);
- linkul magazinului din Shopify Admin, Client ID și Client secret;
- dacă vrei poze cu contul ChatGPT (alegi **1**);
- să te loghezi în browser: o dată în **ChatGPT**, o dată în **Claude**.

Verifică totul pe loc și îți spune dacă ceva e greșit.

**Gata.** Pe Desktop ai două scurtături:
- **„Pornește Onyx”**: pornește botul;
- **„Actualizează Onyx”**: aduce ultima versiune.

---

## Folosire

- **Pornești:** dublu-click pe **„Pornește Onyx”** și lași fereastra deschisă. Calculatorul nu adoarme cât merge botul, nici cu capacul închis.
- **Oprești:** **Ctrl + C** în fereastra botului.
- **Vorbești cu el:** pe Telegram, din contul tău.

| Pe Telegram | Ce face |
|---|---|
| Link sau poză cu un produs | Research + textele paginii, cu ✅ Aprob / ✏️ Modific |
| ✅ **Aprob** (la texte) | Creează produsul (ciornă) și pagina, apoi îți cere poza pe fundal alb |
| ✅ **Aprob** (la poze) | Pune Înainte–după ca primă poză și celelalte 2 în ultimele rânduri ale paginii |
| `/poze` | Pozele pe șabloane, pentru orice produs |
| `/copy-ads` | Texte pentru reclame video, cu taguri pentru ElevenLabs |
| 💾 **Salvează regula** | Când îl corectezi „de acum înainte”, ține minte corectura |
| `/reguli` · `/sterge 2` | Ce a învățat · șterge regula 2 |
| `/sabloane` | Șabloanele de poze |
| `/nou` | Conversație nouă |

Regulile învățate stau doar pe calculatorul tău (fișierul `invatat.md`), nu se urcă pe GitHub.

---

## Actualizare

Dublu-click pe **„Actualizează Onyx”** de pe Desktop. Merge pe Mac și pe Windows. Cheile, pozele și regulile tale rămân. Apoi oprești botul (Ctrl + C) și îl pornești din nou.

---

## Ceva nu merge?

| Problema | Ce faci |
|---|---|
| Vrei să schimbi o cheie | Rulezi din nou comanda de instalare: păstrează ce e bun și întreabă doar ce schimbi |
| Botul nu răspunde | Verifică dacă fereastra botului e deschisă și dacă îi scrii din contul tău |
| „Conflict: terminated by other getUpdates” | Același bot merge pe alt calculator. Fiecare om își face botul lui la @BotFather |
| Pozele nu se fac | În Terminal / PowerShell rulezi `codex login status`; dacă nu ești logat: `codex login` |
| „Pillow nu e instalat” | Dublu-click pe **„Actualizează Onyx”**: repară singur |
| Altceva | Trimite un screenshot cu fereastra botului lui Eduard |

Pașii detaliați și instalarea manuală: **[GHID-DETALIAT.md](GHID-DETALIAT.md)**.
