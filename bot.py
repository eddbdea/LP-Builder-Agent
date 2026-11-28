import asyncio
import base64
import html
import json
import logging
import re
import subprocess
import mimetypes
import os
import time
from datetime import datetime
from pathlib import Path

import httpx
from dotenv import load_dotenv
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ForceReply
from telegram.constants import ChatAction
from telegram.ext import (ApplicationBuilder, MessageHandler, CommandHandler, CallbackQueryHandler,
                          ContextTypes, filters)
from claude_agent_sdk import (
    ClaudeSDKClient,      # conversație care ține minte mesajele
    ClaudeAgentOptions,
    AgentDefinition,
    AssistantMessage,
    TextBlock,
    ThinkingBlock,
    ToolResultBlock,      # NOU: rezultatul unei unelte (aici: copywriter-ul a terminat)
    UserMessage,        # NOU: Claude gândește
    ToolUseBlock,         # aflăm ce unealtă folosește Claude
    RateLimitEvent,
    tool,                 # ca să construim unealta Shopify
    create_sdk_mcp_server,
)

# Jurnalul din terminal: oră, nivel, mesaj
logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(levelname)s  %(message)s", datefmt="%H:%M:%S")
logging.getLogger("httpx").setLevel(logging.WARNING)   # fără zgomot de la cererile Telegram
log = logging.getLogger("onyx")

# 2. Cheile din .env
load_dotenv()
os.environ.pop("ANTHROPIC_API_KEY", None)   # folosim abonamentul Pro, nu API-ul
# NOU: oprim complet „fundalul” – subagenții (copywriter-ul) rulează mereu până la capăt, în același răspuns
os.environ["CLAUDE_CODE_DISABLE_BACKGROUND_TASKS"] = "1"
TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
ALLOWED_IDS = {int(x) for x in os.environ["TELEGRAM_ALLOWED_CHAT_ID"].split(",")}
FOLDER = Path(__file__).parent
POZE = FOLDER / "uploads"
POZE.mkdir(exist_ok=True)

SHOP = os.environ["SHOPIFY_STORE"]                       # b77w9x-rx.myshopify.com
SHOP_CLIENT_ID = os.environ["SHOPIFY_CLIENT_ID"]
SHOP_CLIENT_SECRET = os.environ["SHOPIFY_CLIENT_SECRET"]
API_VERSION = os.getenv("SHOPIFY_API_VERSION", "2026-10")

MODEL_RESEARCH = os.getenv("MODEL_RESEARCH", "sonnet")
EFFORT_RESEARCH = os.getenv("EFFORT_RESEARCH", "medium")
MODEL_COPY = os.getenv("MODEL_COPY", "sonnet")
EFFORT_COPY = os.getenv("EFFORT_COPY", "high")
NUME_MODEL_COPY = "Opus" if "opus" in MODEL_COPY.lower() else "Sonnet" if "sonnet" in MODEL_COPY.lower() else MODEL_COPY


# 3. Tokenul Shopify (expiră la 24h, îl cerem din nou singuri)
token_shopify = {"valoare": "", "expira": 0.0}


async def ia_token_shopify():
    if token_shopify["valoare"] and time.time() < token_shopify["expira"]:
        return token_shopify["valoare"]
    async with httpx.AsyncClient(timeout=30) as http:
        r = await http.post(
            f"https://{SHOP}/admin/oauth/access_token",
            data={
                "grant_type": "client_credentials",
                "client_id": SHOP_CLIENT_ID,
                "client_secret": SHOP_CLIENT_SECRET,
            },
        )
    r.raise_for_status()
    date = r.json()
    token_shopify["valoare"] = date["access_token"]
    token_shopify["expira"] = time.time() + date.get("expires_in", 86399) - 600
    return token_shopify["valoare"]


# 4. Unealta Shopify pe care o poate folosi Claude
@tool(
    "shopify_graphql",
    "Rulează o interogare sau o mutație GraphQL pe Shopify Admin API al magazinului SuperPractic. "
    "Primește 'query' (text GraphQL) și opțional 'variables' (obiect JSON). Întoarce răspunsul JSON.",
    {
        "type": "object",
        "properties": {"query": {"type": "string"}, "variables": {"type": "object"}},
        "required": ["query"],
    },
)
async def shopify_graphql(args):
    token = await ia_token_shopify()
    async with httpx.AsyncClient(timeout=90) as http:
        r = await http.post(
            f"https://{SHOP}/admin/api/{API_VERSION}/graphql.json",
            headers={"X-Shopify-Access-Token": token, "Content-Type": "application/json"},
            json={"query": args["query"], "variables": args.get("variables") or {}},
        )
    return {"content": [{"type": "text", "text": f"HTTP {r.status_code}\n{r.text[:120000]}"}]}


# 4b. NOU: încarcă o poză din folderul uploads în Shopify
async def graphql(query, variables=None):
    token = await ia_token_shopify()
    async with httpx.AsyncClient(timeout=90) as http:
        r = await http.post(
            f"https://{SHOP}/admin/api/{API_VERSION}/graphql.json",
            headers={"X-Shopify-Access-Token": token, "Content-Type": "application/json"},
            json={"query": query, "variables": variables or {}},
        )
    r.raise_for_status()
    return r.json()


def raspuns_unealta(text):
    return {"content": [{"type": "text", "text": text}]}


@tool(
    "incarca_poza",
    "Încarcă în Shopify o poză primită pe Telegram (din folderul uploads). "
    "'cale' = calea fișierului. 'unde' = 'produs' (o adaugă la produsul 'product_id', ex. gid://shopify/Product/123) "
    "sau 'fisiere' (o pune în Content → Files și întoarce referința shopify://shop_images/... pentru secțiunile din pagină). "
    "'alt' = text alternativ, opțional. Nu șterge pozele vechi; pentru asta folosește shopify_graphql (productDeleteMedia).",
    {
        "type": "object",
        "properties": {
            "cale": {"type": "string"},
            "unde": {"type": "string", "enum": ["produs", "fisiere"]},
            "product_id": {"type": "string"},
            "alt": {"type": "string"},
        },
        "required": ["cale", "unde"],
    },
)
async def incarca_poza(args):
    cale = Path(args["cale"]).resolve()
    # siguranță: doar poze din folderul uploads al botului
    if POZE.resolve() not in cale.parents or not cale.is_file():
        return raspuns_unealta(f"Fișierul {cale} nu există sau nu e în folderul uploads.")
    tip = mimetypes.guess_type(cale.name)[0] or "image/jpeg"
    continut = cale.read_bytes()

    # Pasul 1: Shopify ne dă un loc unde să urcăm fișierul
    r = await graphql(
        """mutation($input: [StagedUploadInput!]!) {
             stagedUploadsCreate(input: $input) {
               stagedTargets { url resourceUrl parameters { name value } }
               userErrors { field message }
             }
           }""",
        {"input": [{"resource": "IMAGE", "filename": cale.name, "mimeType": tip,
                    "httpMethod": "POST", "fileSize": str(len(continut))}]},
    )
    date = (r.get("data") or {}).get("stagedUploadsCreate") or {}
    if not date.get("stagedTargets"):
        return raspuns_unealta(f"Shopify n-a dat loc de încărcare: {r}")
    tinta = date["stagedTargets"][0]

    # Pasul 2: urcăm fișierul acolo (parametrii întâi, fișierul la final)
    campuri = {p["name"]: p["value"] for p in tinta["parameters"]}
    async with httpx.AsyncClient(timeout=120) as http:
        up = await http.post(tinta["url"], data=campuri, files={"file": (cale.name, continut, tip)})
    if up.status_code >= 300:
        return raspuns_unealta(f"Încărcarea a eșuat: HTTP {up.status_code} {up.text[:500]}")

    # Pasul 3a: o atașăm la produs
    if args["unde"] == "produs":
        if not args.get("product_id"):
            return raspuns_unealta("Lipsește product_id.")
        r = await graphql(
            """mutation($product: ProductUpdateInput!, $media: [CreateMediaInput!]) {
                 productUpdate(product: $product, media: $media) {
                   product { id media(first: 20) { nodes { id alt mediaContentType status } } }
                   userErrors { field message }
                 }
               }""",
            {"product": {"id": args["product_id"]},
             "media": [{"originalSource": tinta["resourceUrl"], "mediaContentType": "IMAGE",
                        "alt": args.get("alt", "")}]},
        )
        return raspuns_unealta(f"Poza a fost adăugată la produs. Răspuns Shopify: {r}")

    # Pasul 3b: o punem în Content → Files
    r = await graphql(
        """mutation($files: [FileCreateInput!]!) {
             fileCreate(files: $files) {
               files { id fileStatus alt ... on MediaImage { image { url } } }
               userErrors { field message }
             }
           }""",
        {"files": [{"originalSource": tinta["resourceUrl"], "contentType": "IMAGE",
                    "filename": cale.name, "alt": args.get("alt", "")}]},
    )
    return raspuns_unealta(
        f"Poza a fost pusă în Content → Files. În secțiunile paginii o folosești ca "
        f"shopify://shop_images/{cale.name} . Răspuns Shopify: {r}"
    )


# 4c. NOU: creează pagina dintr-o singură mișcare
# Claude scrie doar textele; codul face restul: produsul, șablonul, urcarea în temă, atribuirea, verificarea.
SABLON_BAZA = "templates/product.landing-nou.json"


def paragraf(text):
    text = (text or "").strip()
    return text if text.startswith("<p>") else f"<p>{text}</p>"


def gros(text):
    text = (text or "").strip()
    return text if text.startswith("<strong>") else f"<strong>{text}</strong>"


def fara_comentariu(continut):
    return json.loads(re.sub(r"^\s*/\*.*?\*/", "", continut, flags=re.S))


async def tema_live():
    r = await graphql("{ themes(first: 20) { nodes { id name role } } }")
    for t in r["data"]["themes"]["nodes"]:
        if t["role"] == "MAIN":
            return t["id"], t["name"]
    raise RuntimeError("Nu am găsit tema live (MAIN).")


async def citeste_fisier_tema(theme_id, nume):
    r = await graphql(
        """query($id: ID!, $f: [String!]) { theme(id: $id) { files(filenames: $f, first: 1) {
             nodes { filename body { ... on OnlineStoreThemeFileBodyText { content } } } } } }""",
        {"id": theme_id, "f": [nume]},
    )
    noduri = (((r.get("data") or {}).get("theme") or {}).get("files") or {}).get("nodes") or []
    return noduri[0]["body"]["content"] if noduri else None


def completeaza_sablon(baza, a, handle, poze_vechi):
    S = baza["sections"]
    handle_vechi = S["comparison"]["settings"].get("atc_product", "")

    S["hero"]["settings"]["benefits"] = "\n".join(b.strip() for b in a["beneficii"])

    S["features"]["settings"]["title"] = a["cum_functioneaza"]["titlu"]
    S["features"]["settings"]["text"] = paragraf(a["cum_functioneaza"]["text"])
    for i, rand in enumerate(a["randuri"][:4], start=1):
        s = S["features"]["blocks"][f"r{i}"]["settings"]
        s["caption"] = rand["eticheta"]
        s["title"] = rand["titlu"]
        s["text"] = paragraf(rand["text"])
        s["chips"] = "\n".join(rand["chips"])
        s["image"] = poze_vechi.get(f"r{i}", "")

    pasi = S["steps"]
    model_pas = json.loads(json.dumps(pasi["blocks"]["s1"]))
    pasi["blocks"], pasi["block_order"] = {}, []
    for i, pas in enumerate(a["pasi"][:4], start=1):
        bloc = json.loads(json.dumps(model_pas))
        titlu = pas["titlu"].strip()
        bloc["settings"]["title"] = titlu if re.match(r"^\d+\.", titlu) else f"{i}. {titlu}"
        bloc["settings"]["text"] = paragraf(pas["text"])
        pasi["blocks"][f"s{i}"] = bloc
        pasi["block_order"].append(f"s{i}")
    pasi["settings"]["columns_desktop"] = len(pasi["block_order"])
    pasi["settings"]["title"] = f"Se folosește în {len(pasi['block_order'])} pași"

    c = a["comparatie"]
    cs = S["comparison"]["settings"]
    cs["title"], cs["text"] = c["titlu"], paragraf(c["text"])
    cs["us_label"], cs["others_label"] = c["eticheta_noi"], c["eticheta_ei"]
    for i, rand in enumerate(c["randuri"][:4], start=1):
        S["comparison"]["blocks"][f"r{i}"]["settings"]["benefit"] = gros(rand)

    faq = S["faq"]
    model_q = json.loads(json.dumps(next(iter(faq["blocks"].values()))))
    faq["blocks"], faq["block_order"] = {}, []
    for i, q in enumerate(a["faq"][:8], start=1):
        bloc = json.loads(json.dumps(model_q))
        bloc["settings"]["heading"], bloc["settings"]["row_content"] = q["intrebare"], paragraf(q["raspuns"])
        faq["blocks"][f"q{i}"] = bloc
        faq["block_order"].append(f"q{i}")

    # orice buton legat de produsul vechi (CurățăPVC) trece pe produsul nou
    for sectiune in S.values():
        for cheie, valoare in sectiune.get("settings", {}).items():
            if cheie in ("atc_product", "product") and valoare and valoare == handle_vechi:
                sectiune["settings"][cheie] = handle
    cs["atc_product"] = handle
    return baza


@tool(
    "creeaza_pagina",
    "Pasul 3 dintr-o singură mișcare, DOAR după aprobarea copy-ului. Primește textele aprobate exact cum sunt "
    "și face singur: produsul în ciornă (preț 0), șablonul templates/product.lp-<nume_scurt>.json din landing-nou, "
    "urcarea în tema live, atribuirea la produs și verificarea. Pentru corecturi la o pagină deja creată, "
    "trimite și product_id; pozele puse deja în rânduri se păstrează. Textele pot conține <strong>.",
    {
        "type": "object",
        "properties": {
            "titlu": {"type": "string"},
            "handle": {"type": "string", "description": "litere mici, fără diacritice, cu cratime"},
            "tip_produs": {"type": "string"},
            "nume_scurt": {"type": "string", "description": "ex. 'tableta' -> șablonul lp-tableta"},
            "product_id": {"type": "string", "description": "doar pentru corecturi la un produs existent"},
            "beneficii": {"type": "array", "items": {"type": "string"}, "minItems": 4, "maxItems": 4},
            "cum_functioneaza": {"type": "object", "properties": {"titlu": {"type": "string"}, "text": {"type": "string"}},
                                 "required": ["titlu", "text"]},
            "randuri": {"type": "array", "minItems": 4, "maxItems": 4, "items": {
                "type": "object",
                "properties": {"eticheta": {"type": "string"}, "titlu": {"type": "string"},
                               "text": {"type": "string"}, "chips": {"type": "array", "items": {"type": "string"}}},
                "required": ["eticheta", "titlu", "text", "chips"]}},
            "pasi": {"type": "array", "minItems": 3, "maxItems": 4, "items": {
                "type": "object", "properties": {"titlu": {"type": "string"}, "text": {"type": "string"}},
                "required": ["titlu", "text"]}},
            "comparatie": {"type": "object", "properties": {
                "titlu": {"type": "string"}, "text": {"type": "string"},
                "eticheta_noi": {"type": "string"}, "eticheta_ei": {"type": "string"},
                "randuri": {"type": "array", "items": {"type": "string"}, "minItems": 4, "maxItems": 4}},
                "required": ["titlu", "text", "eticheta_noi", "eticheta_ei", "randuri"]},
            "faq": {"type": "array", "minItems": 7, "maxItems": 8, "items": {
                "type": "object", "properties": {"intrebare": {"type": "string"}, "raspuns": {"type": "string"}},
                "required": ["intrebare", "raspuns"]}},
        },
        "required": ["titlu", "handle", "tip_produs", "nume_scurt", "beneficii", "cum_functioneaza",
                     "randuri", "pasi", "comparatie", "faq"],
    },
)
async def creeaza_pagina(a):
    pasi_facuti = []
    try:
        nume_scurt = re.sub(r"[^a-z0-9-]", "", a["nume_scurt"].lower().replace("lp-", "", 1))
        sufix = f"lp-{nume_scurt}"
        fisier = f"templates/product.{sufix}.json"
        handle = a["handle"]
        theme_id, theme_nume = await tema_live()
        pasi_facuti.append(f"Tema live: {theme_nume}")

        existent = await citeste_fisier_tema(theme_id, fisier)
        poze_vechi = {}
        if existent and not a.get("product_id"):
            return raspuns_unealta(f"OPRIT: șablonul {fisier} există deja și aparține altui produs. "
                                  "Alege alt nume_scurt sau trimite product_id dacă e o corectură.")
        if existent:
            vechi = fara_comentariu(existent)
            for k, b in vechi["sections"].get("features", {}).get("blocks", {}).items():
                if b.get("settings", {}).get("image"):
                    poze_vechi[k] = b["settings"]["image"]

        baza_text = await citeste_fisier_tema(theme_id, SABLON_BAZA)
        if not baza_text:
            return raspuns_unealta(f"Nu găsesc {SABLON_BAZA} în tema live.")
        sablon = completeaza_sablon(fara_comentariu(baza_text), a, handle, poze_vechi)
        json_min = json.dumps(sablon, ensure_ascii=False, separators=(",", ":"))

        # produsul
        product_id = a.get("product_id")
        if not product_id:
            r = await graphql(
                """mutation($p: ProductCreateInput!) { productCreate(product: $p) {
                     product { id handle } userErrors { field message } } }""",
                {"p": {"title": a["titlu"], "handle": handle, "status": "DRAFT",
                       "vendor": "SuperPractic", "productType": a["tip_produs"]}},
            )
            rez = r["data"]["productCreate"]
            if rez["userErrors"]:
                return raspuns_unealta(f"Shopify n-a creat produsul: {rez['userErrors']}")
            product_id, handle = rez["product"]["id"], rez["product"]["handle"]
            pasi_facuti.append(f"Produs creat în ciornă: {product_id} (handle {handle})")
            if handle != a["handle"]:
                sablon = completeaza_sablon(fara_comentariu(baza_text), a, handle, poze_vechi)
                json_min = json.dumps(sablon, ensure_ascii=False, separators=(",", ":"))

        # șablonul în temă
        r = await graphql(
            """mutation($t: ID!, $f: [OnlineStoreThemeFilesUpsertFileInput!]!) {
                 themeFilesUpsert(themeId: $t, files: $f) { upsertedThemeFiles { filename } userErrors { field message } } }""",
            {"t": theme_id, "f": [{"filename": fisier, "body": {"type": "TEXT", "value": json_min}}]},
        )
        rez = (r.get("data") or {}).get("themeFilesUpsert")
        if not rez or rez["userErrors"]:
            return raspuns_unealta(
                "\n".join(pasi_facuti) + f"\nSHOPIFY A REFUZAT ȘABLONUL: {rez['userErrors'] if rez else r.get('errors')}\n"
                f"Utilizatorul trebuie să creeze manual fișierul {fisier} din editorul de cod, cu acest conținut:\n{json_min}"
            )
        pasi_facuti.append(f"Șablon urcat: {fisier}")

        # atribuirea
        r = await graphql(
            """mutation($p: ProductUpdateInput!) { productUpdate(product: $p) {
                 product { id templateSuffix onlineStorePreviewUrl } userErrors { field message } } }""",
            {"p": {"id": product_id, "templateSuffix": sufix}},
        )
        rez = r["data"]["productUpdate"]
        if rez["userErrors"]:
            return raspuns_unealta("\n".join(pasi_facuti) + f"\nAtribuirea a eșuat: {rez['userErrors']}")
        pasi_facuti.append(f"Șablon atribuit produsului ({sufix})")

        # verificare: citim înapoi și comparăm
        inapoi = fara_comentariu(await citeste_fisier_tema(theme_id, fisier) or "{}")
        ok = (inapoi.get("sections", {}).get("comparison", {}).get("settings", {}).get("atc_product") == handle
              and inapoi["sections"]["hero"]["settings"]["benefits"] == sablon["sections"]["hero"]["settings"]["benefits"])
        pasi_facuti.append("Verificare: textele și butonul de comandă sunt corecte" if ok
                           else "ATENȚIE: verificarea a găsit diferențe, uită-te în editor")
        pasi_facuti.append(f"Previzualizare: {rez['product']['onlineStorePreviewUrl']}")
        pasi_facuti.append(f"Poze păstrate în rânduri: {len(poze_vechi)}" if poze_vechi
                           else "Pozele din rânduri sunt goale (le pune utilizatorul)")
        return raspuns_unealta("GATA\n" + "\n".join(pasi_facuti))
    except Exception as e:
        log.exception("creeaza_pagina")
        return raspuns_unealta("\n".join(pasi_facuti) + f"\nEROARE: {e}")


server_shopify = create_sdk_mcp_server(name="shopify", version="1.0.0",
                                       tools=[shopify_graphql, incarca_poza, creeaza_pagina])
UNEALTA_SHOPIFY = "mcp__shopify__shopify_graphql"
UNEALTA_POZA = "mcp__shopify__incarca_poza"
UNEALTA_PAGINA = "mcp__shopify__creeaza_pagina"

# 5. Al doilea agent: copywriter-ul – are și Shopify
copywriter = AgentDefinition(
    description="Scrie copy-ul paginii de produs (Pasul 2) și orice modificare de text, după CLAUDE.md.",
    prompt="Ești copywriter-ul SuperPractic. Scrii copy-ul în formatul fix din CLAUDE.md, "
           "pentru clientul român, fără să inventezi nimic din ce nu e în research-ul primit. "
           "Întorci doar copy-ul complet, gata de afișat. Pagina în Shopify o face agentul principal "
           "cu unealta creeaza_pagina. Răspunzi în română.",
    tools=["Read", UNEALTA_SHOPIFY, UNEALTA_POZA, UNEALTA_PAGINA],
    model=MODEL_COPY,
    effort=EFFORT_COPY,
    background=False,     # NOU: agentul principal îl așteaptă să termine (nu-l lasă în fundal)
)

# 6. Setările agentului principal
optiuni = ClaudeAgentOptions(
    cwd=str(FOLDER),
    setting_sources=["project"],
    mcp_servers={"shopify": server_shopify},
    allowed_tools=["WebSearch", "WebFetch", "Agent", "Read", "Skill", UNEALTA_SHOPIFY, UNEALTA_POZA, UNEALTA_PAGINA],
    disallowed_tools=["Bash", "Edit", "Write", "NotebookEdit", "TodoWrite"],
    agents={"copywriter": copywriter},
    max_turns=40,
    model=MODEL_RESEARCH,
    effort=EFFORT_RESEARCH,
    env={"CLAUDE_CODE_DISABLE_BACKGROUND_TASKS": "1"},   # NOU: același lucru, trimis direct lui Claude
)

# 7. Câte o conversație pentru fiecare om din echipă
conversatii = {}   # chat_id -> ClaudeSDKClient
lacate = {}        # chat_id -> asyncio.Lock (un singur mesaj procesat odată)
ultima_limita = {}


# NOU: regulile învățate din corecturile lui Eduard (salvate cu butonul „Salvează regula”)
REGULI = FOLDER / "invatat.md"
SEMN_REGULA = re.compile(r"^\s*\[REGULA\]\s*(.+?)\s*$", re.M)
conversatii_noi = set()
reguli_propuse = {}      # id scurt -> (tema, text), până apeși un buton
nr_propunere = 0


def citeste_reguli():
    if not REGULI.exists():
        return []
    return [l[2:].strip() for l in REGULI.read_text(encoding="utf-8").splitlines() if l.startswith("- ")]


def scrie_reguli(reguli):
    text = ("# Reguli învățate de la Eduard\n\n"
            "Le scrie botul când apeși „Salvează regula”. Le poți șterge cu /sterge sau direct din fișier.\n\n")
    REGULI.write_text(text + "".join(f"- {r}\n" for r in reguli), encoding="utf-8")


# NOU: regulile sunt comune: se urcă pe GitHub când le salvezi și se descarcă la pornirea botului
URL_REGULI = os.getenv("URL_REGULI", "https://raw.githubusercontent.com/eddbdea/LP-Builder-Agent/main/invatat.md")
STERSE = FOLDER / "reguli-sterse.txt"     # regulile șterse, ca să nu revină și să dispară la toți


def reguli_sterse():
    return set(STERSE.read_text(encoding="utf-8").splitlines()) if STERSE.exists() else set()


async def sincronizeaza_reguli(_app=None):
    try:
        async with httpx.AsyncClient(timeout=20) as http:
            r = await http.get(URL_REGULI)
        if r.status_code != 200:
            log.info("Reguli comune: nu le-am găsit pe GitHub (%s).", r.status_code)
            return
        de_pe_github = [l[2:].strip() for l in r.text.splitlines() if l.startswith("- ")]
        async with httpx.AsyncClient(timeout=20) as http:            # și regulile șterse de Eduard
            rs = await http.get(URL_REGULI.replace("invatat.md", "reguli-sterse.txt"))
        sterse_github = set(rs.text.splitlines()) if rs.status_code == 200 else set()
        if sterse_github - reguli_sterse():
            with STERSE.open("a", encoding="utf-8") as f:
                f.writelines(x + "\n" for x in sorted(sterse_github - reguli_sterse()) if x.strip())
        locale, sterse = citeste_reguli(), reguli_sterse()
        pastrate = [x for x in locale if x not in sterse]
        noi = [x for x in de_pe_github if x not in pastrate and x not in sterse]
        if noi or len(pastrate) != len(locale):
            scrie_reguli(pastrate + noi)
        log.info("Reguli comune: %s noi de pe GitHub, %s scoase.", len(noi), len(locale) - len(pastrate))
    except Exception as e:
        log.warning("Reguli comune: n-am putut verifica GitHub (%s).", e)


def publica_reguli(mesaj):
    """Urcă invatat.md pe GitHub. None = nu e proiect git, True = urcat, False = n-a mers."""
    if not (FOLDER / ".git").exists():
        return None
    mediu = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}      # să nu rămână blocat cerând parola
    try:
        fisiere = [f for f in ("invatat.md", "reguli-sterse.txt") if (FOLDER / f).exists()]
        for comanda in (["git", "add", *fisiere],
                        ["git", "commit", "-m", mesaj, "--", *fisiere],
                        ["git", "push"]):
            r = subprocess.run(comanda, cwd=FOLDER, env=mediu, capture_output=True, text=True, timeout=60)
            if r.returncode != 0 and "nothing to commit" not in (r.stdout + r.stderr):
                log.warning("Reguli: %s a eșuat: %s", " ".join(comanda), (r.stderr or r.stdout).strip()[:300])
                return False
        return True
    except Exception as e:
        log.warning("Reguli: n-am putut urca pe GitHub (%s)", e)
        return False


def text_publicare(rezultat):
    if rezultat is True:
        return "\n☁️ Am urcat-o pe GitHub, o primesc toți cei care folosesc botul."
    if rezultat is False:
        return "\n⚠️ N-am putut-o urca pe GitHub (detalii în terminal). Rămâne salvată la tine."
    return ""


def text_reguli():
    return "\n".join(f"- {r}" for r in citeste_reguli())


async def ia_conversatia(chat_id):
    if chat_id not in conversatii:
        client = ClaudeSDKClient(options=optiuni)
        await client.connect()
        conversatii[chat_id] = client
        conversatii_noi.add(chat_id)     # NOU: la primul mesaj îi dăm regulile învățate
    return conversatii[chat_id]


async def inchide_conversatia(chat_id):
    client = conversatii.pop(chat_id, None)
    conversatii_noi.discard(chat_id)
    if client:
        await client.disconnect()


# 8. Textul cu limita (pentru /showusage)
def text_limita():
    if not ultima_limita:
        return ""
    info = ultima_limita["info"]
    rand = "Abonament"
    if info.utilization is not None:
        rand += f": {round(info.utilization * 100)}% folosit"
    if info.resets_at:
        ora = datetime.fromtimestamp(info.resets_at).strftime("%H:%M")
        minute = max(0, int((info.resets_at - time.time()) / 60))
        rand += f" · reset la {ora} (peste {minute // 60}h {minute % 60}min)"
    if info.status == "rejected":
        rand += " · LIMITĂ ATINSĂ"
    return rand


# 9. Transformă unealta folosită într-un text scurt pentru mesajul de stare
def descrie_pasul(bucata):
    nume, date = bucata.name, bucata.input or {}
    if nume == "WebSearch":
        return f"🔍 Caut: {date.get('query', '')}"
    if nume == "WebFetch":
        url = date.get("url", "")
        adresa = url.split("/")[2] if "//" in url else url
        return f"📄 Citesc: {adresa}"
    if nume in ("Agent", "Task"):
        return "✍️ Copywriter-ul scrie…"
    if nume == "Read":
        return "👀 Mă uit la poză…"
    if nume.endswith("creeaza_pagina"):
        return "🏗 Creez produsul și pagina în Shopify…"
    if nume.endswith("incarca_poza"):
        return "🖼 Încarc poza în Shopify…"
    if nume.endswith("shopify_graphql"):
        return "🛒 Lucrez în Shopify…"
    return f"⚙️ {nume}"


# 10. Trimite mesajul în conversație și adună răspunsul
def text_din_rezultat(continut):
    # rezultatul copywriter-ului poate veni ca text sau ca listă de bucăți {"type": "text", "text": ...}
    if isinstance(continut, str):
        return continut
    if isinstance(continut, list):
        return "\n".join(b.get("text", "") for b in continut if isinstance(b, dict))
    return ""


def bucata_poza(cale):
    # NOU: transformă o poză într-o „bucată” de mesaj pe care Claude o vede direct, ca în chat
    tip = mimetypes.guess_type(str(cale))[0] or "image/jpeg"
    if tip == "image/jpg":
        tip = "image/jpeg"
    date = base64.standard_b64encode(Path(cale).read_bytes()).decode()
    return {"type": "image", "source": {"type": "base64", "media_type": tip, "data": date}}


async def mesaj_cu_poze(text, poze):
    # Claude primește textul și pozele în același mesaj
    continut = [bucata_poza(c) for c in poze] + [{"type": "text", "text": text}]
    yield {"type": "user", "message": {"role": "user", "content": continut},
           "parent_tool_use_id": None, "session_id": "default"}


async def intreaba_claude(chat_id, text, progres, poze=None):
    client = await ia_conversatia(chat_id)
    if chat_id in conversatii_noi:                      # NOU: conversație nouă -> îi amintim regulile
        conversatii_noi.discard(chat_id)
        reguli = text_reguli()
        if reguli:
            text = ("[Reguli învățate de la Eduard. Le respecți mereu și le dai și copywriter-ului "
                    f"când sunt despre copy:]\n{reguli}\n\n[Mesajul lui Eduard:]\n{text}")
    text = text + "\n\n(Dacă folosești copywriter-ul, așteaptă-i rezultatul în acest răspuns; nu-l lăsa în fundal.)"
    if poze:
        await client.query(mesaj_cu_poze(text, poze))     # NOU: pozele merg direct la Claude
    else:
        await client.query(text)
    raspuns = await citeste_raspuns(client, chat_id, progres)

    # NOU: plasă de siguranță – dacă răspunsul s-a încheiat, dar copywriter-ul n-a terminat,
    # îl întrebăm singuri pe agent (de max. 3 ori), ca să nu mai fie nevoie să întrebi tu
    incercari = 0
    while progres.get("copy") and not progres["copy"]["gata"] and incercari < 3:
        incercari += 1
        log.info("chat %s · copywriter-ul n-a terminat încă, întreb automat (%s/3)", chat_id, incercari)
        progres["pas"] = "⏳ Aștept copywriter-ul…"
        await asyncio.sleep(20)
        await client.query("Așteaptă până termină copywriter-ul și apoi dă-mi rezultatul lui complet, "
                           "exact cum l-a scris. Nu-l lăsa în fundal.")
        raspuns_nou = await citeste_raspuns(client, chat_id, progres)
        if raspuns_nou:
            raspuns = raspuns_nou

    # dacă agentul principal n-a scris nimic, dar avem rezultatul copywriter-ului, îl trimitem pe acela
    copy = progres.get("copy")
    if not raspuns and copy and copy.get("rezultat"):
        raspuns = copy["rezultat"]
    return raspuns or "(n-am primit răspuns)"


async def citeste_raspuns(client, chat_id, progres):
    raspuns = ""
    async for mesaj in client.receive_response():
        din_copywriter = bool(getattr(mesaj, "parent_tool_use_id", None))

        if isinstance(mesaj, AssistantMessage):
            for bucata in mesaj.content:
                if din_copywriter:
                    # ce face copywriter-ul -> al doilea mesaj de stare
                    copy = progres.get("copy")
                    if copy and not copy["gata"]:
                        if isinstance(bucata, ThinkingBlock):
                            copy["pas"] = "🧠 Gândește…"
                        elif isinstance(bucata, ToolUseBlock):
                            copy["pas"] = descrie_pasul(bucata)
                            log.info("chat %s · copywriter · %s", chat_id, copy["pas"])
                        elif isinstance(bucata, TextBlock):
                            copy["pas"] = "📝 Scrie…"
                    continue
                # ce face agentul principal -> primul mesaj de stare
                if isinstance(bucata, ThinkingBlock):
                    progres["pas"] = "🧠 Gândește…"
                elif isinstance(bucata, ToolUseBlock):
                    progres["pas"] = descrie_pasul(bucata)
                    log.info("chat %s · %s", chat_id, progres["pas"])
                    if bucata.name in ("Agent", "Task"):
                        progres["copy"] = {"id": bucata.id, "start": time.time(),
                                           "pas": "⏳ Pornește…", "gata": False}
                elif isinstance(bucata, TextBlock):
                    progres["pas"] = "📝 Scrie răspunsul…"
                    raspuns += bucata.text + "\n"

        # copywriter-ul a terminat când vine rezultatul uneltei Agent
        if isinstance(mesaj, UserMessage) and isinstance(mesaj.content, list):
            copy = progres.get("copy")
            for bucata in mesaj.content:
                if copy and isinstance(bucata, ToolResultBlock) and bucata.tool_use_id == copy["id"]:
                    if "async_launched" not in str(bucata.content):
                        copy["gata"] = True
                        copy["durata"] = int(time.time() - copy["start"])
                        copy["rezultat"] = text_din_rezultat(bucata.content).strip()
                        log.info("chat %s · copywriter gata în %ss", chat_id, copy["durata"])
                    else:
                        log.warning("chat %s · copywriter-ul a pornit în fundal", chat_id)

        if isinstance(mesaj, RateLimitEvent):
            ultima_limita["info"] = mesaj.rate_limit_info
    return raspuns.strip()


# 11. Cât lucrează: „scrie…” sus + mesajele de stare (agentul principal și copywriter-ul)
def ceas(start):
    secunde = int(time.time() - start)
    return f"{secunde // 60}m {secunde % 60:02d}s"


def text_stare(progres):
    return f"{progres['pas']}\n⏱ {ceas(progres['start'])} · botul merge, nicio eroare"


def text_copywriter(copy):
    if copy["gata"]:
        d = copy["durata"]
        return f"✅ Copywriter-ul ({NUME_MODEL_COPY}) a terminat în {d // 60}m {d % 60:02d}s"
    return f"✍️ Copywriter-ul ({NUME_MODEL_COPY}) lucrează\n{copy['pas']}\n⏱ {ceas(copy['start'])} · merge, nu s-a oprit"


async def arata_progres(chat, stare, progres, stop):
    ultimul_text, ultimul_copy = "", ""
    while not stop.is_set():
        try:
            await chat.send_action(ChatAction.TYPING)
            text = text_stare(progres)
            if text != ultimul_text:
                await stare.edit_text(text)
                ultimul_text = text
            copy = progres.get("copy")
            if copy:
                text_c = text_copywriter(copy)
                if "mesaj" not in copy:
                    copy["mesaj"] = await chat.send_message(text_c)
                    ultimul_copy = text_c
                elif text_c != ultimul_copy:
                    await copy["mesaj"].edit_text(text_c)
                    ultimul_copy = text_c
        except Exception:
            pass   # dacă Telegram refuză o editare, încercăm din nou la următorul pas
        try:
            await asyncio.wait_for(stop.wait(), timeout=5)
        except asyncio.TimeoutError:
            pass
    # la final: mesajul copywriter-ului rămâne cu ✅ (sau îl actualizăm o ultimă dată)
    copy = progres.get("copy")
    if copy and "mesaj" in copy:
        try:
            await copy["mesaj"].edit_text(text_copywriter(copy) if copy["gata"]
                                          else "⚠️ Copywriter-ul nu a trimis rezultatul în acest răspuns.")
        except Exception:
            pass


# 11b. NOU: transformă formatarea lui Claude (Markdown: **, `, #, -) în formatarea Telegram
def frumos(text):
    # NOU: blocurile ```...``` devin <pre>, pe care Telegram le copiază dintr-o atingere
    parti = re.split(r"```[a-zA-Z]*\n?(.*?)```", text, flags=re.S)
    if len(parti) > 1:
        rezultat = []
        for i, parte in enumerate(parti):
            if i % 2:
                rezultat.append("<pre>" + html.escape(parte.strip("\n"), quote=False) + "</pre>")
            elif parte.strip():
                spatiu = "\n" if i and parte.startswith("\n\n") else ""   # rând gol între reclame
                rezultat.append(spatiu + frumos_text(parte))
        return re.sub(r"\n{3,}", "\n\n", "\n".join(rezultat)).strip()
    return frumos_text(text)


def frumos_text(text):
    text = html.escape(text, quote=False)          # <strong> din copy apare ca text, nu strică mesajul
    linii = []
    for linie in text.split("\n"):
        m = re.match(r"^\s*#{1,6}\s+(.*)$", linie)        # # Titlu  ->  titlu îngroșat
        if m:
            linie = f"<b>{m.group(1).strip('* ')}</b>"
        linie = re.sub(r"^(\s*)[-*]\s+", r"\1• ", linie)   # - punct  ->  • punct
        if re.fullmatch(r"\s*(-{3,}|\*{3,}|_{3,})\s*", linie):
            linie = ""                                      # --- linii de separare -> rând gol
        linii.append(linie)
    text = "\n".join(linii)
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)     # **gros**
    text = re.sub(r"__(.+?)__", r"<b>\1</b>", text)
    text = re.sub(r"`([^`\n]+)`", r"<code>\1</code>", text) # `cod` -> text monospace
    text = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', text)  # [link](url)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def bucati(text, marime=3500):
    # împarte la paragrafe, ca să nu tăiem o formatare la jumătate
    parti, curent = [], ""
    for paragraf in text.split("\n\n"):
        if curent and len(curent) + len(paragraf) + 2 > marime:
            parti.append(curent)
            curent = ""
        while len(paragraf) > marime:
            parti.append(paragraf[:marime])
            paragraf = paragraf[marime:]
        curent = f"{curent}\n\n{paragraf}" if curent else paragraf
    if curent:
        parti.append(curent)
    return parti


BUTOANE = InlineKeyboardMarkup([[
    InlineKeyboardButton("✅ Aprob", callback_data="aprob"),
    InlineKeyboardButton("✏️ Modific", callback_data="modific"),
]])
SEMN_APROBARE = "[APROBARE]"


async def trimite_frumos(update: Update, text, butoane=False):
    parti = bucati(text)
    for i, parte in enumerate(parti):
        tastatura = BUTOANE if butoane and i == len(parti) - 1 else None   # butoanele sub ultimul mesaj
        try:
            await update.effective_message.reply_text(frumos(parte), parse_mode="HTML",
                                                      disable_web_page_preview=True, reply_markup=tastatura)
        except Exception:
            await update.effective_message.reply_text(parte, reply_markup=tastatura)  # text simplu dacă formatarea e refuzată


# 12. Partea comună: trimite un text la Claude și răspunde în Telegram
async def proceseaza(update: Update, text, poze=None):
    chat_id = update.effective_chat.id
    lacat = lacate.setdefault(chat_id, asyncio.Lock())
    async with lacat:
        progres = {"pas": "⏳ Pornesc…", "start": time.time()}
        stare = await update.effective_message.reply_text(text_stare(progres))
        stop = asyncio.Event()
        urmarire = asyncio.create_task(arata_progres(update.effective_chat, stare, progres, stop))
        log.info("chat %s · mesaj nou: %s", chat_id, text[:80].replace("\n", " "))
        try:
            raspuns = await intreaba_claude(chat_id, text, progres, poze)
            durata = int(time.time() - progres["start"])
            log.info("chat %s · gata în %ss", chat_id, durata)
            eroare_aparuta = False
        except Exception as eroare:
            log.exception("chat %s · EROARE", chat_id)   # scrie în terminal eroarea completă
            await inchide_conversatia(chat_id)
            raspuns = (f"❌ A apărut o eroare: {eroare}\n"
                       "Am pornit o conversație nouă, trimite din nou mesajul. "
                       "Detaliile complete sunt în terminal.")
            eroare_aparuta = True
        finally:
            stop.set()
            await urmarire
        try:
            if eroare_aparuta:
                await stare.edit_text("❌ S-a oprit cu o eroare (detalii mai jos).")
            else:
                await stare.delete()
        except Exception:
            pass
    # NOU: anunț clar, ca mesaj nou (cu notificare), că a terminat copywriter-ul
    copy = progres.get("copy")
    if copy and not eroare_aparuta:
        if copy["gata"]:
            d = copy["durata"]
            await update.effective_message.reply_text(
                f"✅ Copywriter-ul a terminat (în {d // 60}m {d % 60:02d}s). Rezultatul e mai jos 👇")
        else:
            await update.effective_message.reply_text(
                "⚠️ Copywriter-ul nu a terminat nici după 3 verificări. Scrie „gata?” și îl întreb din nou.")
    # NOU: dacă agentul cere aprobarea, punem butoanele „Aprob” și „Modific” sub mesaj
    cere_aprobare = SEMN_APROBARE in raspuns or "schimbăm ceva" in raspuns.lower()
    raspuns = raspuns.replace(SEMN_APROBARE, "").strip()
    propuneri = [] if eroare_aparuta else SEMN_REGULA.findall(raspuns)   # NOU: reguli de învățat
    raspuns = SEMN_REGULA.sub("", raspuns).strip()
    await trimite_frumos(update, raspuns, butoane=cere_aprobare and not eroare_aparuta)
    for propunere in propuneri:
        await propune_regula(update, propunere)


# NOU: botul propune o regulă; o salvezi doar dacă apeși „Salvează”
async def propune_regula(update: Update, propunere):
    global nr_propunere
    tema, _, regula = propunere.partition("|")
    if not regula.strip():
        tema, regula = "general", propunere
    tema, regula = tema.strip().lower() or "general", regula.strip()
    nr_propunere += 1
    cheie = str(nr_propunere)
    reguli_propuse[cheie] = (tema, regula)
    butoane = InlineKeyboardMarkup([[
        InlineKeyboardButton("💾 Salvează regula", callback_data=f"regula_da:{cheie}"),
        InlineKeyboardButton("Nu", callback_data=f"regula_nu:{cheie}"),
    ]])
    await update.effective_message.reply_text(f"💡 Regulă nouă ({tema}):\n{regula}\n\nO țin minte și data viitoare?",
                                              reply_markup=butoane)


# 12b. NOU: cineva a apăsat „Aprob” sau „Modific”
async def buton_apasat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    apasare = update.callback_query
    if update.effective_chat.id not in ALLOWED_IDS:
        await apasare.answer()
        return
    await apasare.answer()
    try:
        await apasare.edit_message_reply_markup(reply_markup=None)   # scoatem butoanele, să nu fie apăsate de 2 ori
    except Exception:
        pass
    if apasare.data.startswith("regula_"):            # NOU: „Salvează regula” / „Nu”
        actiune, _, cheie = apasare.data.partition(":")
        propunere = reguli_propuse.pop(cheie, None)
        if not propunere:
            await update.effective_message.reply_text("Propunerea asta a expirat (botul a fost repornit).")
            return
        tema, regula = propunere
        if actiune == "regula_da":
            reguli = citeste_reguli()
            reguli.append(f"[{tema}] {regula} ({datetime.now():%d.%m.%Y})")
            scrie_reguli(reguli)
            log.info("regulă salvată: [%s] %s", tema, regula)
            await apasare.edit_message_text(f"✅ Am salvat regula ({tema}):\n{regula}\n☁️ O urc pe GitHub…")
            urcat = await asyncio.to_thread(publica_reguli, f"Regulă nouă ({tema}): {regula[:60]}")
            await apasare.edit_message_text(f"✅ Am salvat regula ({tema}):\n{regula}" + text_publicare(urcat))
        else:
            await apasare.edit_message_text(f"Nu am salvat:\n{regula}")
        return
    if apasare.data == "aprob":
        await update.effective_message.reply_text("✅ Aprobat. Merg mai departe…")
        await proceseaza(update, "Aprob. Mergi mai departe cu pasul următor.")
    else:
        await update.effective_message.reply_text("✏️ Scrie-mi ce vrei să schimb.",
                                                  reply_markup=ForceReply(selective=True))


# 13. Mesaj text
async def raspunde(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id not in ALLOWED_IDS:
        return
    await proceseaza(update, cu_mod_reclame(update.effective_chat.id, update.message.text))


# 14. Poză (trimisă ca poză sau ca fișier)
# NOU: pozele trimise „ca fișier” vin în formatul original (HEIC de pe iPhone, PNG mare etc.),
# pe care Claude nu le poate deschide. Le facem o copie JPG, micșorată, doar pentru „ochii” lui Claude.
EXTENSII_POZA = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".heic", ".heif", ".bmp", ".tif", ".tiff", ".avif"}
FORMATE_SHOPIFY = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
LIMITA_TELEGRAM = 20 * 1024 * 1024    # un bot Telegram poate descărca fișiere de max. 20 MB


FORMATE_CLAUDE = {".jpg", ".jpeg", ".png", ".webp", ".gif"}   # ce poate vedea Claude direct
LIMITA_CLAUDE = 4 * 1024 * 1024                              # peste ~5 MB Claude refuză poza


def copie_pentru_claude(cale):
    try:
        from PIL import Image, ImageOps
    except ImportError:
        # Pillow nu e instalat: folosim poza așa cum e, dacă se poate
        log.warning("Pillow nu e instalat. Rulează: pip install -r requirements.txt")
        if cale.suffix.lower() in FORMATE_CLAUDE and cale.stat().st_size < LIMITA_CLAUDE:
            return cale
        raise
    try:
        from pillow_heif import register_heif_opener
        register_heif_opener()                      # ca Pillow să poată deschide HEIC de pe iPhone
    except ImportError:
        pass
    with Image.open(cale) as img:
        img = ImageOps.exif_transpose(img)          # rotită corect, ca în telefon
        img = img.convert("RGB")
        img.thumbnail((1600, 1600))                 # destul de mare ca să vadă detaliile
        copie = cale.with_name(cale.stem + "-vizualizare.jpg")
        img.save(copie, "JPEG", quality=85)
    return copie


# NOU: când trimiți mai multe poze deodată (album), Telegram le trimite pe rând.
# Le strângem 2 secunde și i le dăm lui Claude într-un singur mesaj.
albume = {}


async def trimite_albumul(cheie):
    await asyncio.sleep(2)
    album = albume.pop(cheie)
    text_insotitor = album["text"] or "Uită-te la poze și spune-mi ce produs e."
    poze, shopify = album["poze"], album["shopify"]
    prompt = (
        f"Utilizatorul a trimis {len(poze)} {'poză' if len(poze) == 1 else 'poze'} (le vezi în acest mesaj).\n"
        f"Dacă trebuie urcate în Shopify, folosește fișierele, în ordine: {', '.join(str(c) for c in shopify)}\n"
        f"Mesajul lui: {text_insotitor}"
    )
    prompt = cu_mod_reclame(album["update"].effective_chat.id, prompt)
    await proceseaza(album["update"], prompt, poze=poze)


async def primeste_poza(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id not in ALLOWED_IDS:
        return
    mesaj = update.message
    if mesaj.photo:
        fisier_tg = mesaj.photo[-1]                  # cea mai mare rezoluție
        extensie = ".jpg"
    else:
        fisier_tg = mesaj.document                   # poză trimisă ca fișier
        extensie = Path(fisier_tg.file_name or "").suffix.lower()
        este_poza = (fisier_tg.mime_type or "").startswith("image/") or extensie in EXTENSII_POZA
        if not este_poza:
            await mesaj.reply_text("Pot să mă uit doar la poze (JPG, PNG, HEIC, WEBP). "
                                   "Fișierul ăsta nu pare să fie o poză.")
            return
        extensie = extensie or ".jpg"
    if (fisier_tg.file_size or 0) > LIMITA_TELEGRAM:
        await mesaj.reply_text("Poza are peste 20 MB și Telegram nu mă lasă s-o descarc. "
                               "Trimite-o ca poză (nu ca fișier) sau micșoreaz-o puțin.")
        return

    fisier = await fisier_tg.get_file()
    cale = POZE / f"{fisier_tg.file_unique_id}{extensie}"
    await fisier.download_to_drive(cale)
    log.info("chat %s · poză primită: %s (%s KB)", mesaj.chat_id, cale.name, cale.stat().st_size // 1024)

    try:
        vizualizare = await asyncio.to_thread(copie_pentru_claude, cale)
    except Exception:
        log.exception("Nu am putut deschide poza %s", cale)
        await mesaj.reply_text("Nu am putut deschide poza asta. Dacă ai trimis-o ca fișier, încearcă s-o trimiți ca poză. "
                               "Dacă tot nu merge, în terminal rulează: pip install -r requirements.txt")
        return
    pentru_shopify = cale if extensie in FORMATE_SHOPIFY else vizualizare

    # una sau mai multe poze trimise împreună → un singur mesaj către Claude
    cheie = (mesaj.chat_id, mesaj.media_group_id or mesaj.message_id)
    album = albume.get(cheie)
    if album is None:
        album = albume[cheie] = {"update": update, "poze": [], "shopify": [], "text": ""}
        asyncio.create_task(trimite_albumul(cheie))
    album["poze"].append(vizualizare)
    album["shopify"].append(pentru_shopify)
    if mesaj.caption:
        album["text"] = mesaj.caption


# 15. Comenzi
# NOU: /copy-ads — botul întreabă, iar răspunsul tău merge la Claude cu skill-ul de reclame
INTREBARE_RECLAME = ("Salutare! Trimite-mi pagina produsului căruia vrei să-i facem texte pentru reclame.\n\n"
                     "Dorești să căutăm unghiuri noi, să facem pe un unghi prestabilit de tine "
                     "sau variații ale unui unghi deja câștigător?\n\n"
                     "🔍 Caut pe internet doar dacă îmi ceri: scrie „cu research” în mesaj "
                     "(ex. „unghiuri noi, cu research”). Altfel lucrez doar cu pagina produsului "
                     "și reclamele câștigătoare, ca să consum mai puțin.")
asteapta_reclame = set()   # chat-urile care tocmai au dat /copy-ads


def cu_mod_reclame(chat_id, text):
    if chat_id not in asteapta_reclame:
        return text
    asteapta_reclame.discard(chat_id)
    return ("[/copy-ads] Eduard vrea texte pentru reclame video. Folosește skill-ul reclame-video "
            "și urmează-l întocmai (fluxul /copy-ads, taguri ElevenLabs la fiecare text). "
            "Cauți pe internet DOAR dacă răspunsul lui cere asta (ex. „cu research”, „caută pe internet”).\n"
            f"L-am întrebat deja: „{INTREBARE_RECLAME}”\n"
            f"Răspunsul lui: {text}")


async def copy_ads(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id not in ALLOWED_IDS:
        return
    asteapta_reclame.add(update.effective_chat.id)
    await update.effective_message.reply_text(INTREBARE_RECLAME)


async def nou(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id not in ALLOWED_IDS:
        return
    await inchide_conversatia(update.effective_chat.id)
    await update.effective_message.reply_text("Gata, conversație nouă. Trimite produsul sau ce vrei să modific.")


async def reguli(update: Update, context: ContextTypes.DEFAULT_TYPE):     # NOU
    if update.effective_chat.id not in ALLOWED_IDS:
        return
    lista = citeste_reguli()
    if not lista:
        await update.effective_message.reply_text("Încă n-am învățat nicio regulă. Când mă corectezi, îți propun una.")
        return
    text = "📚 Ce am învățat de la tine:\n\n" + "\n".join(f"{i}. {r}" for i, r in enumerate(lista, 1))
    text += "\n\nCa să ștergi una, scrie /sterge și numărul ei (ex. /sterge 2)."
    for parte in bucati(text):
        await update.effective_message.reply_text(parte)


async def sterge(update: Update, context: ContextTypes.DEFAULT_TYPE):      # NOU
    if update.effective_chat.id not in ALLOWED_IDS:
        return
    lista = citeste_reguli()
    try:
        nr = int(context.args[0])
        scoasa = lista.pop(nr - 1)
    except (IndexError, ValueError):
        await update.effective_message.reply_text("Scrie /sterge și numărul regulii din /reguli (ex. /sterge 2).")
        return
    scrie_reguli(lista)
    with STERSE.open("a", encoding="utf-8") as f:         # nu o mai aducem înapoi de pe GitHub
        f.write(scoasa + "\n")
    urcat = await asyncio.to_thread(publica_reguli, f"Regulă ștearsă: {scoasa[:60]}")
    await update.effective_message.reply_text(f"🗑 Am șters: {scoasa}\nSe aplică de la următoarea conversație (/nou)."
                                              + text_publicare(urcat).replace("o primesc toți", "se șterge pentru toți"))


async def showusage(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id not in ALLOWED_IDS:
        return
    text = text_limita() or ("Încă n-am primit de la Claude informații despre limită în această pornire a botului.\n"
                             "Le vezi oricând pe claude.ai → Settings → Usage.")
    await update.effective_message.reply_text(text)


# 16. Pornim botul
app = ApplicationBuilder().token(TOKEN).concurrent_updates(True).post_init(sincronizeaza_reguli).build()   # NOU: reguli comune la pornire
app.add_handler(CommandHandler("nou", nou))
app.add_handler(CommandHandler("copy_ads", copy_ads))                                  # NOU
app.add_handler(MessageHandler(filters.Regex(r"^/copy[-_]?ads\b"), copy_ads))          # NOU: și /copy-ads
app.add_handler(CommandHandler("showusage", showusage))
app.add_handler(CommandHandler("reguli", reguli))     # NOU
app.add_handler(CommandHandler("sterge", sterge))     # NOU
app.add_handler(CallbackQueryHandler(buton_apasat))
app.add_handler(MessageHandler(filters.PHOTO | filters.Document.ALL, primeste_poza))   # NOU: orice fișier
app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, raspunde))
log.info("Botul a pornit. Control+C ca să-l oprești.")
app.run_polling()
