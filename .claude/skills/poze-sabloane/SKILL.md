---
name: poze-sabloane
description: Face poze de produs cu GPT după șabloanele de design ale lui Eduard (folderul sabloane), umple spațiile goale din fiecare șablon cu imagini generate din pozele sau linkul produsului, i le arată pe Telegram și, după aprobare, le urcă în Shopify în format WebP. Folosește-l la /poze și oricând Eduard cere poze, creative sau imagini pe șabloanele lui.
---

# Poze pe șabloanele lui Eduard

Eduard are șabloane de poze desenate de el (folderul `sabloane/`). Fiecare are spații goale unde trebuie generate fotografii și texte-model între paranteze drepte („[PROBLEMA]”, „[AVANTAJ 1]”). Pentru un produs faci **câte o poză pe fiecare șablon**, cu unealta `genereaza_poza`: GPT păstrează designul, umple spațiile cu fotografii realiste ale produsului și pune textele scrise de tine. Apoi i le arăți și, după aprobare, le urci în Shopify ca WebP.

## 1. Produsul și pozele lui

Ai nevoie de **cel puțin o poză reală și clară** a produsului, ideal **pe fundal alb**. Dacă nu ai una, o ceri: „Trimite-mi o poză cu produsul pe fundal alb și linkul paginii din Shopify.” De unde o iei, în ordinea asta:
1. **Poze trimise pe Telegram:** folosești căile din uploads. Sunt cele mai sigure.
2. **Produs din magazinul nostru:** îl cauți cu `shopify_graphql` (după handle-ul din link sau după titlu) și iei `id`, `title`, `descriptionHtml` și linkurile pozelor (`media(first: 5) { nodes { ... on MediaImage { image { url } } } }`).
3. **Link de la furnizor** (AliExpress, Temu, 1688, alt magazin): îl citești cu WebFetch și ceri explicit „lista linkurilor directe către pozele produsului (.jpg/.png/.webp) și descrierea: ce face, cum se folosește, ce e în colet”. Iei 1–3 linkuri de poze în care produsul se vede clar, fără text mare sau colaje.
   - Dacă pagina nu se poate citi sau nu găsești linkuri de poze, îi ceri lui Eduard, într-o propoziție, să trimită 1–3 poze ale produsului pe Telegram. Nu inventezi cum arată produsul.

Din descriere (pagina noastră sau a furnizorului) notezi: **ce problemă rezolvă, ce rezultat dă, cum se folosește pas cu pas, ce alternative înlocuiește.** Textele din poze vin doar de aici.

## 2. Șabloanele

Le găsești în `sabloane/<slug>/`: `sablon.md` (instrucțiunile lui Eduard: spații, texte, paletă, mărime finală) și `model.png` (designul). Citește fiecare `sablon.md` cu Read; dacă ai nevoie, uită-te și la `model.png`.

Ce scrii pentru șabloanele actuale:

**Înainte–după (`inainte-dupa`)**
- Spațiul stânga: descrii exact problema, realist, fără produs (ex. „termopan alb îngălbenit, cu pete gri și praf întărit, fotografiat de aproape”).
- Spațiul dreapta: același obiect, din același unghi, după folosire (ex. „același termopan, alb curat, lucios”). Ca să arate credibil, nu exagera rezultatul.
- „[PROBLEMA]”: problema arzătoare, 2–4 cuvinte, emoțional (ex. „TERMOPANE ÎNGĂLBENITE?”).
- „[REZULTATUL IDEAL]”: 2–4 cuvinte (ex. „ALBE CA NOI”).

**Comparație (`comparatie`)**
- Spațiul stânga: produsul nostru, din pozele reale, mare, pe alb.
- Spațiul dreapta: numești 2–3 alternative pe care clientul le folosește de obicei, desenate ca pictograme gri, fără mărci (ex. naftalină, clește manual).
- 3 avantaje și 3 dezavantaje, 2–4 cuvinte fiecare, pe perechi despre același lucru (ex. „FĂRĂ MIROS” / „MIROS ÎNȚEPĂTOR”). Avantajele doar din descrierea produsului; dezavantajele generale și adevărate, fără mărci.

**Cum se folosește (`cum-se-foloseste`)**
- Alegi 3 pași dacă folosirea e simplă, 5 dacă are mai multe etape, doar din descrierea reală. Nu inventezi pași.
- Pentru fiecare pas: ce arată fotografia (ex. „mâna pulverizează sprayul pe rama termopanului”) și instrucțiunea, 2–5 cuvinte, care începe cu un verb (ex. „PULVERIZEAZĂ PE RAMĂ”).
- Spui explicit câți pași sunt: „Sunt 3 pași: rândurile devin mai înalte și pozele mai mari.”

Pentru un șablon nou, pe care nu-l găsești aici, urmezi doar ce scrie în `sablon.md`-ul lui.

## 3. Generarea

Pentru fiecare șablon chemi `genereaza_poza` cu:
- `sablon`: slug-ul folderului;
- `poze_produs`: 1–3 poze reale (linkuri sau căi din uploads), cea mai clară prima;
- `instructiuni`: cum arată produsul (formă, culoare, material, mărime față de mână), ce apare în **fiecare spațiu** („Spațiul stânga: …; Spațiul dreapta: …”) și **textele exacte**, fiecare cu locul lui („În locul [PROBLEMA]: «TERMOPANE ÎNGĂLBENITE?»”). Textele cu litere mari și diacritice.

Le faci pe rând. Fiecare durează 1–3 minute și consumă din limitele contului ChatGPT al lui Eduard, așa că nu faci variante în plus nechemate. Unealta micșorează singură poza la „Mărime finală” din `sablon.md` și face varianta WebP.

## 4. Le arăți

Pentru fiecare poză reușită pui în răspuns rândul primit de la unealtă:
`[POZA] <calea PNG> | <numele șablonului>`
Botul trimite pozele pe Telegram. Sub ele scrii scurt textele folosite și întrebi dacă le urci. Pe ultimul rând: `[APROBARE]`.
Dacă o poză a eșuat, spui scurt de ce.

## 5. După aprobare

**Produs cu pagină `lp-` în magazin** (cazul obișnuit, inclusiv Pasul 4 după o pagină nouă): chemi **`pune_pozele_pe_pagina`**:
- `product_id` al produsului, `titlu` = titlul lui;
- `principala` = calea PNG a pozei **Înainte–după** → devine prima poză a produsului, cea de lângă nume;
- `randuri` = [calea PNG a pozei **Comparație**, calea PNG a pozei **Cum se folosește**] → intră, în ordinea asta, în ultimele 2 rânduri de headline din pagină.
Unealta folosește singură varianta WebP.

**Altfel** (produsul nu e încă în magazin sau Eduard cere altceva): urci WebP-urile cu `incarca_poza` (`unde: "fisiere"`, sau `unde: "produs"` cu `product_id`) și îi spui unde le găsește.

La final îi spui ce ai urcat și unde.

**„Modific”:** refaci doar pozele cerute, cu instrucțiunile schimbate, și le arăți din nou.

## Reguli
- Produsul din poze trebuie să fie produsul real. Dacă GPT îl schimbă vizibil (altă formă, culoare, alt text pe ambalaj), îi spui lui Eduard și propui să refaci poza.
- Fără mărci, logo-uri sau texte care nu sunt ale noastre; fără prețuri.
- Fără promisiuni inventate în texte: nimic ce nu scrie în descrierea produsului (aceleași reguli ca la reclame: fără „100%”, „definitiv”, cifre inventate).
- Nu generezi persoane reale cunoscute.
