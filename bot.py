import asyncio
import base64
import html
import json
import logging
import re
import shutil
import subprocess
import unicodedata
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

# NOU: pozele făcute cu GPT, după șabloanele tale
OPENAI_KEY = os.getenv("OPENAI_API_KEY", "")
CODEX = shutil.which("codex") or ""
CODEX_EFFORT = os.getenv("CODEX_EFFORT", "medium")   # cât „gândește” Codex înainte de poză: low / medium / high / ultra
# „chatgpt” = prin Codex, pe abonamentul ChatGPT (Plus/Pro); „api” = cu cheia OpenAI, plătit pe poză
POZE_PRIN = os.getenv("POZE_PRIN", "chatgpt" if CODEX or not OPENAI_KEY else "api").lower()
OPENAI_MODEL_POZE = os.getenv("OPENAI_IMAGE_MODEL", "gpt-image-2.5-sunburst")
OPENAI_CALITATE = os.getenv("OPENAI_IMAGE_QUALITY", "high")
SABLOANE = FOLDER / "sabloane"
SABLOANE.mkdir(exist_ok=True)
GENERATE = POZE / "generate"
GENERATE.mkdir(exist_ok=True)
MARIMI = {"patrat": "1024x1024", "vertical": "1024x1536", "orizontal": "1536x1024"}          # cu cheie API
MARIMI_CHATGPT = {"patrat": "2048x2048", "vertical": "1536x2048", "orizontal": "2048x1536"}  # prin Codex (gpt-image-2)
WEBP_CALITATE = int(os.getenv("WEBP_CALITATE", "92"))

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


# 4d. NOU: șabloanele de poze și generarea cu GPT
def nume_simplu(text):
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:40] or "sablon"


def lista_sabloane():
    rezultat = []
    for dosar in sorted(d for d in SABLOANE.iterdir() if d.is_dir()):
        model = next((f for f in dosar.iterdir() if f.stem == "model"), None)
        info = (dosar / "sablon.md").read_text(encoding="utf-8") if (dosar / "sablon.md").exists() else ""
        if model:
            rezultat.append({"slug": dosar.name, "model": model, "info": info,
                             "nume": (info.splitlines() or [dosar.name])[0].lstrip("# ").strip() or dosar.name})
    return rezultat


def format_poza(cale):
    try:
        from PIL import Image
        with Image.open(cale) as img:
            l, h = img.size
    except Exception:
        return "patrat"
    if h > l * 1.15:
        return "vertical"
    if l > h * 1.15:
        return "orizontal"
    return "patrat"


async def citeste_poza_produs(sursa):
    if sursa.startswith("http"):
        async with httpx.AsyncClient(timeout=60, follow_redirects=True) as http:
            r = await http.get(sursa)
        r.raise_for_status()
        tip = r.headers.get("content-type", "image/png").split(";")[0]
        return r.content, tip
    cale = Path(sursa).resolve()
    if POZE.resolve() not in cale.parents or not cale.is_file():
        raise ValueError(f"{sursa} nu e un link și nici o poză din folderul uploads")
    return cale.read_bytes(), mimetypes.guess_type(cale.name)[0] or "image/jpeg"


async def poza_prin_api(sablon, produs, prompt, marime, png):
    """Cu cheia API OpenAI (plătit pe poză). Întoarce textul erorii sau None."""
    fisiere = [("image[]", (sablon["model"].name, sablon["model"].read_bytes(),
                            mimetypes.guess_type(sablon["model"].name)[0] or "image/png"))]
    fisiere += [("image[]", (f"produs{i}.{tip.split('/')[-1]}", date, tip)) for i, (date, tip) in enumerate(produs, 1)]
    try:
        async with httpx.AsyncClient(timeout=300) as http:
            r = await http.post("https://api.openai.com/v1/images/edits",
                                headers={"Authorization": f"Bearer {OPENAI_KEY}"},
                                data={"model": OPENAI_MODEL_POZE, "prompt": prompt, "size": marime,
                                      "quality": OPENAI_CALITATE, "n": "1"},
                                files=fisiere)
        date = r.json()
    except Exception as e:
        return f"N-am putut vorbi cu OpenAI: {e}"
    if r.status_code != 200 or not date.get("data"):
        return f"OpenAI a refuzat (HTTP {r.status_code}): {(date.get('error') or {}).get('message', str(date)[:400])}"
    png.write_bytes(base64.b64decode(date["data"][0]["b64_json"]))
    return None


EXTENSII_TIP = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp", "image/gif": ".gif"}
INCEPUT_POZA = re.compile(r"(iVBORw0KGgo[A-Za-z0-9+/=]{2000,}|/9j/[A-Za-z0-9+/=]{2000,})")


def cauta_poza_noua(lucru, inceput):
    """Unde poate ajunge poza făcută de Codex: în folderul de lucru, în ~/.codex sau în jurnalul sesiunii."""
    if (lucru / "rezultat.png").is_file():
        return (lucru / "rezultat.png").read_bytes()
    for f in sorted(lucru.glob("*"), key=lambda x: x.stat().st_mtime, reverse=True):
        if f.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp") and not f.name.startswith(("sablon", "produs")):
            return f.read_bytes()
    acasa = Path.home() / ".codex"
    if acasa.exists():
        noi = [f for f in acasa.rglob("*") if f.is_file() and f.stat().st_mtime >= inceput]
        for f in sorted(noi, key=lambda x: x.stat().st_mtime, reverse=True):
            if f.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
                return f.read_bytes()
        for f in sorted(noi, key=lambda x: x.stat().st_mtime, reverse=True):
            if f.suffix == ".jsonl":
                bucati_b64 = INCEPUT_POZA.findall(f.read_text(encoding="utf-8", errors="ignore"))
                if bucati_b64:                          # ultima e poza făcută (primele sunt pozele trimise)
                    return base64.b64decode(bucati_b64[-1] + "=" * (-len(bucati_b64[-1]) % 4))
    return None


async def poza_prin_chatgpt(sablon, produs, prompt, marime, png):
    """Prin Codex, pe abonamentul ChatGPT (Plus/Pro), fără cheie API. Întoarce textul erorii sau None."""
    lucru = GENERATE / f"lucru-{png.stem}"
    lucru.mkdir(parents=True, exist_ok=True)
    try:
        model = lucru / f"sablon{sablon['model'].suffix.lower()}"
        shutil.copy(sablon["model"], model)
        intrari = [model]
        for i, (date, tip) in enumerate(produs, 1):
            f = lucru / f"produs{i}{EXTENSII_TIP.get(tip, '.png')}"
            f.write_bytes(date)
            intrari.append(f)
        latime, inaltime = (marime.split("x") + ["", ""])[:2] if "x" in marime else ("", "")
        cerere = (
            "Use $imagegen to create exactly ONE image (image edit with the attached reference images). "
            f"Input images: Image 1 = {model.name} (the design template); "
            + "; ".join(f"Image {i + 2} = {f.name} (the real product)" for i, f in enumerate(intrari[1:]))
            + ".\n\n" + prompt
            + (f"\n\nOutput size: {latime}x{inaltime} pixels, highest quality, sharp details, "
               "crisp readable text." if latime else "")
            + "\n\nSave the final image as ./rezultat.png in the current folder. Do nothing else."
        )
        # pozele toate după un singur -i (separate prin virgulă); cererea o trimitem pe stdin,
        # altfel Codex o ia drept încă o poză și răspunde „No prompt provided”
        comanda = [CODEX, "exec", "--skip-git-repo-check", "-C", str(lucru), "-s", "workspace-write",
                   "-c", f"model_reasoning_effort={CODEX_EFFORT}",
                   "-i", ",".join(str(f) for f in intrari)]
        inceput = time.time() - 2
        try:
            r = await asyncio.to_thread(subprocess.run, comanda, input=cerere, capture_output=True, text=True,
                                        encoding="utf-8", errors="ignore", timeout=900,
                                        env={**os.environ, "NO_COLOR": "1"})
        except subprocess.TimeoutExpired:
            return "Codex n-a terminat poza în 15 minute."
        date = cauta_poza_noua(lucru, inceput)
        if not date:
            log.warning("Codex n-a făcut poza (cod %s). Ultimele rânduri:\n%s", r.returncode,
                        ((r.stdout or "") + "\n" + (r.stderr or "")).strip()[-2000:])
            jurnal = (r.stderr or r.stdout or "").strip()[-600:]
            if "login" in jurnal.lower() or "auth" in jurnal.lower():
                return "Codex nu e logat în contul ChatGPT. Pe calculatorul botului rulează: codex login"
            return f"Codex n-a făcut poza (cod {r.returncode}). Ultimele mesaje:\n{jurnal}"
        png.write_bytes(date)
        return None
    finally:
        shutil.rmtree(lucru, ignore_errors=True)


@tool(
    "genereaza_poza",
    "Face o poză cu GPT după unul dintre șabloanele lui Eduard (folderul sabloane). "
    "'sablon' = slug-ul șablonului (din sabloane/<slug>/sablon.md). "
    "'poze_produs' = 1–4 poze reale ale produsului: linkuri (ex. din Shopify) sau căi din uploads. "
    "'instructiuni' = ce să facă: ce produs pune în locul celui din șablon, textele EXACTE în română "
    "(cu diacritice) care apar în poză și orice detaliu de compoziție. "
    "Întoarce calea pozei pentru Telegram (PNG) și a variantei WebP pentru Shopify.",
    {
        "type": "object",
        "properties": {
            "sablon": {"type": "string"},
            "poze_produs": {"type": "array", "items": {"type": "string"}},
            "instructiuni": {"type": "string"},
        },
        "required": ["sablon", "poze_produs", "instructiuni"],
    },
)
async def genereaza_poza(args):
    if POZE_PRIN == "api" and not OPENAI_KEY:
        return raspuns_unealta("Lipsește OPENAI_API_KEY în .env. Spune-i lui Eduard să o adauge "
                               "(rulează din nou configureaza.py) și să repornească botul.")
    if POZE_PRIN == "chatgpt" and not CODEX:
        return raspuns_unealta("Codex nu e instalat, așa că nu pot folosi contul ChatGPT. Spune-i lui Eduard "
                               "să ruleze din nou instalarea (sau: npm install -g @openai/codex, apoi codex login).")
    sablon = next((x for x in lista_sabloane() if x["slug"] == args["sablon"]), None)
    if not sablon:
        return raspuns_unealta(f"Nu există șablonul „{args['sablon']}”. Șabloane: "
                               + ", ".join(x["slug"] for x in lista_sabloane()))
    try:
        produs = [await citeste_poza_produs(x) for x in args["poze_produs"][:4]]
    except Exception as e:
        return raspuns_unealta(f"N-am putut citi pozele produsului: {e}")
    if not produs:
        return raspuns_unealta("Am nevoie de cel puțin o poză reală a produsului.")

    prompt = (
        "Image 1 is a DESIGN TEMPLATE. Keep its layout, composition, background style, colors, typography style, "
        "graphic elements and proportions as close as possible. "
        f"Images 2 to {len(produs) + 1} show the REAL PRODUCT: reproduce it faithfully (shape, colors, labels, "
        "details) and put it in place of the product shown in the template. "
        "Replace every text in the template with the texts given below, written EXACTLY as given, in Romanian, "
        "with correct diacritics (ă, â, î, ș, ț). Do not add any other text, logos or watermarks. "
        "Photorealistic, sharp, e-commerce quality.\n\n"
        f"Template notes from the designer:\n{sablon['info']}\n\nInstructions for this image:\n{args['instructiuni']}"
    )
    forma = format_poza(sablon["model"])
    marime = (MARIMI_CHATGPT if POZE_PRIN == "chatgpt" else MARIMI).get(forma, "auto")
    nume = f"{datetime.now():%Y%m%d-%H%M%S}-{sablon['slug']}"
    png = GENERATE / f"{nume}.png"
    if POZE_PRIN == "chatgpt":
        eroare = await poza_prin_chatgpt(sablon, produs, prompt, marime, png)
    else:
        eroare = await poza_prin_api(sablon, produs, prompt, marime, png)
    if eroare:
        return raspuns_unealta(eroare)

    # NOU: micșorăm la „Mărime finală: 500x500” din sablon.md (GPT face minim 1024 px)
    finala = re.search(r"M[ăa]rime final[ăa]\s*:\s*(\d+)\s*[x×]\s*(\d+)", sablon["info"], re.I)
    if finala:
        try:
            from PIL import Image
            with Image.open(png) as img:
                tinta = (int(finala.group(1)), int(finala.group(2)))
                if img.width > tinta[0] or img.height > tinta[1]:      # doar micșorăm, nu mărim
                    img = img.convert("RGB").resize(tinta, Image.LANCZOS)
                    img.save(png, "PNG")
        except Exception as e:
            log.warning("N-am putut micșora poza: %s", e)

    webp = GENERATE / f"{nume}.webp"
    try:
        from PIL import Image
        with Image.open(png) as img:
            img.save(webp, "WEBP", quality=WEBP_CALITATE, method=6)
    except Exception as e:
        webp = None
        log.warning("N-am putut face WebP: %s", e)
    log.info("poză generată: %s (%s)", png.name, sablon["slug"])
    return raspuns_unealta(
        f"Gata, șablonul „{sablon['nume']}”.\nPNG (pentru Telegram): {png}\n"
        + (f"WebP (pentru Shopify, cu incarca_poza): {webp}\n" if webp else "WebP: n-a mers, urcă PNG-ul.\n")
        + f"Pune în răspuns, pe un rând separat: [POZA] {png} | {sablon['nume']}")


# 4e. NOU: pune pozele aprobate pe pagina produsului nou
async def urca_in_shopify(cale):
    """Urcă un fișier în spațiul temporar Shopify; întoarce resourceUrl sau ridică eroare."""
    tip = mimetypes.guess_type(cale.name)[0] or "image/png"
    continut = cale.read_bytes()
    r = await graphql(
        """mutation($input: [StagedUploadInput!]!) { stagedUploadsCreate(input: $input) {
             stagedTargets { url resourceUrl parameters { name value } } userErrors { field message } } }""",
        {"input": [{"resource": "IMAGE", "filename": cale.name, "mimeType": tip,
                    "httpMethod": "POST", "fileSize": str(len(continut))}]},
    )
    tinte = ((r.get("data") or {}).get("stagedUploadsCreate") or {}).get("stagedTargets")
    if not tinte:
        raise RuntimeError(f"Shopify n-a dat loc de încărcare: {r}")
    tinta = tinte[0]
    async with httpx.AsyncClient(timeout=120) as http:
        up = await http.post(tinta["url"], data={p["name"]: p["value"] for p in tinta["parameters"]},
                             files={"file": (cale.name, continut, tip)})
    if up.status_code >= 300:
        raise RuntimeError(f"Încărcarea a eșuat: HTTP {up.status_code}")
    return tinta["resourceUrl"]


def poza_buna(cale_png):
    """Pentru Shopify folosim WebP-ul de lângă PNG, dacă există."""
    cale = Path(cale_png).resolve()
    if GENERATE.resolve() not in cale.parents:
        raise ValueError(f"{cale_png} nu e o poză generată de bot")
    webp = cale.with_suffix(".webp")
    return webp if webp.is_file() else cale


@tool(
    "pune_pozele_pe_pagina",
    "DOAR după ce Eduard aprobă pozele. Pune pozele generate pe produsul nou: 'principala' (calea PNG a pozei "
    "Înainte–după) devine prima poză a produsului, cea de lângă nume; 'randuri' (2 căi PNG: Comparație, apoi "
    "Cum se folosește) intră în ultimele 2 rânduri de headline din pagină (secțiunea features). Folosește singur "
    "varianta WebP. 'product_id' = gid://shopify/Product/...; 'titlu' = titlul produsului, pentru textul alternativ.",
    {
        "type": "object",
        "properties": {
            "product_id": {"type": "string"},
            "titlu": {"type": "string"},
            "principala": {"type": "string"},
            "randuri": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 2},
        },
        "required": ["product_id", "principala", "randuri"],
    },
)
async def pune_pozele_pe_pagina(args):
    pasi_facuti, pid, titlu = [], args["product_id"], args.get("titlu", "")
    try:
        # 1. poza principală -> prima poză a produsului
        cale = poza_buna(args["principala"])
        r = await graphql("query($id: ID!) { product(id: $id) { title templateSuffix media(first: 50) { nodes { id } } } }",
                          {"id": pid})
        produs = (r.get("data") or {}).get("product")
        if not produs:
            return raspuns_unealta(f"Nu găsesc produsul {pid}.")
        titlu = titlu or produs["title"]
        vechi = {n["id"] for n in produs["media"]["nodes"]}
        sursa = await urca_in_shopify(cale)
        r = await graphql(
            """mutation($product: ProductUpdateInput!, $media: [CreateMediaInput!]) {
                 productUpdate(product: $product, media: $media) {
                   product { media(first: 50) { nodes { id } } } userErrors { field message } } }""",
            {"product": {"id": pid},
             "media": [{"originalSource": sursa, "mediaContentType": "IMAGE", "alt": f"{titlu} – înainte și după"}]},
        )
        rez = r["data"]["productUpdate"]
        if rez["userErrors"]:
            return raspuns_unealta(f"Shopify a refuzat poza principală: {rez['userErrors']}")
        noua = [n["id"] for n in rez["product"]["media"]["nodes"] if n["id"] not in vechi]
        if noua:
            r = await graphql(
                """mutation($id: ID!, $moves: [MoveInput!]!) { productReorderMedia(id: $id, moves: $moves) {
                     job { id } mediaUserErrors { field message } } }""",
                {"id": pid, "moves": [{"id": noua[0], "newPosition": "0"}]},
            )
        pasi_facuti.append(f"Poza principală ({cale.name}) e prima la produs")

        # 2. pozele pentru rânduri -> Content → Files, apoi în ultimele rânduri din pagină
        referinte = []
        for cale_png in args["randuri"]:
            cale = poza_buna(cale_png)
            sursa = await urca_in_shopify(cale)
            r = await graphql(
                """mutation($files: [FileCreateInput!]!) { fileCreate(files: $files) {
                     files { id } userErrors { field message } } }""",
                {"files": [{"originalSource": sursa, "contentType": "IMAGE", "filename": cale.name, "alt": titlu}]},
            )
            fisier = (r["data"]["fileCreate"]["files"] or [{}])[0].get("id")
            nume = cale.name
            for _ in range(15):                      # așteptăm să fie gata, ca să aflăm numele final
                await asyncio.sleep(2)
                q = await graphql("query($id: ID!) { node(id: $id) { ... on MediaImage { fileStatus image { url } } } }",
                                  {"id": fisier})
                nod = (q.get("data") or {}).get("node") or {}
                if nod.get("fileStatus") == "READY" and (nod.get("image") or {}).get("url"):
                    nume = nod["image"]["url"].split("?")[0].rsplit("/", 1)[-1]
                    break
            referinte.append(f"shopify://shop_images/{nume}")
        pasi_facuti.append("Pozele pentru rânduri sunt în Content → Files")

        sufix = produs.get("templateSuffix")
        if not sufix:
            return raspuns_unealta("\n".join(pasi_facuti) + "\nProdusul nu are șablon propriu (templateSuffix), "
                                   "așa că n-am pus pozele în rânduri. Referințe: " + ", ".join(referinte))
        theme_id, _ = await tema_live()
        nume_fisier = f"templates/product.{sufix}.json"
        continut = await citeste_fisier_tema(theme_id, nume_fisier)
        if not continut:
            return raspuns_unealta("\n".join(pasi_facuti) + f"\nNu găsesc {nume_fisier} în tema live.")
        sablon = fara_comentariu(continut)
        sectiune = sablon["sections"].get("features") or {}
        ordine = sectiune.get("block_order") or list((sectiune.get("blocks") or {}).keys())
        tinte = ordine[-len(referinte):]
        for cheie, ref in zip(tinte, referinte):
            sectiune["blocks"][cheie]["settings"]["image"] = ref
        json_min = json.dumps(sablon, ensure_ascii=False, separators=(",", ":"))
        r = await graphql(
            """mutation($t: ID!, $f: [OnlineStoreThemeFilesUpsertFileInput!]!) {
                 themeFilesUpsert(themeId: $t, files: $f) { upsertedThemeFiles { filename } userErrors { field message } } }""",
            {"t": theme_id, "f": [{"filename": nume_fisier, "body": {"type": "TEXT", "value": json_min}}]},
        )
        rez = (r.get("data") or {}).get("themeFilesUpsert")
        if not rez or rez["userErrors"]:
            return raspuns_unealta("\n".join(pasi_facuti) + f"\nShopify a refuzat șablonul: {rez['userErrors'] if rez else r}")
        inapoi = fara_comentariu(await citeste_fisier_tema(theme_id, nume_fisier) or "{}")
        puse = [inapoi["sections"]["features"]["blocks"][k]["settings"].get("image") for k in tinte]
        pasi_facuti.append(f"Rândurile {', '.join(tinte)} din pagină au pozele noi: {puse}")
        return raspuns_unealta("\n".join(pasi_facuti))
    except Exception as e:
        log.exception("pune_pozele_pe_pagina")
        return raspuns_unealta("\n".join(pasi_facuti) + f"\nEROARE: {e}")


server_shopify = create_sdk_mcp_server(name="shopify", version="1.0.0",
                                       tools=[shopify_graphql, incarca_poza, creeaza_pagina, genereaza_poza,
                                              pune_pozele_pe_pagina])
UNEALTA_GPT = "mcp__shopify__genereaza_poza"
UNEALTA_PUNE_POZE = "mcp__shopify__pune_pozele_pe_pagina"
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
    allowed_tools=["WebSearch", "WebFetch", "Agent", "Read", "Skill", UNEALTA_SHOPIFY, UNEALTA_POZA, UNEALTA_PAGINA,
                   UNEALTA_GPT, UNEALTA_PUNE_POZE],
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
SEMN_POZA = re.compile(r"^\s*\[POZA\]\s*(\S+?)(?:\s*\|\s*(.*?))?\s*$", re.M)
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
    if nume == UNEALTA_GPT:
        return f"🎨 Fac poza pe șablonul „{date.get('sablon', '')}” (durează 1–2 minute)…"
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
    poze_noi = SEMN_POZA.findall(raspuns)                                 # NOU: pozele făcute cu GPT
    raspuns = SEMN_POZA.sub("", raspuns).strip()
    for cale, titlu_poza in poze_noi:
        cale = Path(cale).resolve()
        if GENERATE.resolve() in cale.parents and cale.is_file():
            try:
                with cale.open("rb") as f:
                    await update.effective_message.reply_photo(f, caption=titlu_poza.strip() or None)
            except Exception:
                log.exception("Nu am putut trimite poza %s", cale)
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
            await apasare.edit_message_text(f"✅ Am salvat regula ({tema}):\n{regula}\n"
                                            "O folosesc de la următoarea conversație (/nou).")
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

    # NOU: poză trimisă cu descrierea „/sablon Nume: ce e șablonul” -> o salvăm ca șablon
    if mesaj.caption and re.match(r"^\s*/?[sș]ablon\b", mesaj.caption, re.I):
        await salveaza_sablon(update, pentru_shopify, mesaj.caption)
        return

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
# NOU: șabloanele de poze
async def salveaza_sablon(update: Update, cale, text):
    rest = re.sub(r"^\s*/?[sș]ablon\b\s*", "", text, flags=re.I)
    nume, _, descriere = rest.partition(":")
    nume = nume.strip() or f"Șablon {len(lista_sabloane()) + 1}"
    dosar = SABLOANE / nume_simplu(nume)
    if dosar.exists():
        shutil.rmtree(dosar)                     # același nume = îl înlocuim
    dosar.mkdir(parents=True)
    shutil.copy(cale, dosar / f"model{Path(cale).suffix.lower()}")
    forma = format_poza(dosar / f"model{Path(cale).suffix.lower()}")
    (dosar / "sablon.md").write_text(f"# {nume}\nFormat: {forma}\n\n{descriere.strip()}\n", encoding="utf-8")
    toate = ", ".join(x["nume"] for x in lista_sabloane())
    await update.effective_message.reply_text(f"✅ Am salvat șablonul „{nume}” ({forma}).\nȘabloanele tale: {toate}")


async def sabloane(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id not in ALLOWED_IDS:
        return
    lista = lista_sabloane()
    if not lista:
        await update.effective_message.reply_text(
            "Nu ai încă șabloane.\nTrimite-mi designul ca poză, cu descrierea:\n"
            "/sablon Nume: ce e șablonul (unde stă produsul, ce texte are, pentru ce e)")
        return
    for x in lista:
        with x["model"].open("rb") as f:
            await update.effective_message.reply_photo(f, caption=f"{x['nume']}  (/sterge_sablon {x['slug']})")


async def sterge_sablon(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id not in ALLOWED_IDS:
        return
    slug = " ".join(context.args).strip()
    dosar = SABLOANE / nume_simplu(slug) if slug else None
    if not dosar or not dosar.is_dir():
        await update.effective_message.reply_text("Scrie /sterge_sablon și numele din /sabloane.")
        return
    shutil.rmtree(dosar)
    await update.effective_message.reply_text(f"🗑 Am șters șablonul {slug}.")


asteapta_poze = set()


async def poze(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id not in ALLOWED_IDS:
        return
    lista = lista_sabloane()
    if not lista:
        await sabloane(update, context)
        return
    if POZE_PRIN == "chatgpt" and not CODEX:
        await update.effective_message.reply_text(
            "Pentru poze pe contul ChatGPT trebuie instalat Codex: rulează din nou instalarea "
            "(sau: npm install -g @openai/codex, apoi codex login) și repornește botul.")
        return
    if POZE_PRIN == "api" and not OPENAI_KEY:
        await update.effective_message.reply_text("Lipsește cheia OpenAI. Rulează configureaza.py, pune cheia și repornește botul.")
        return
    asteapta_poze.add(update.effective_chat.id)
    asteapta_reclame.discard(update.effective_chat.id)
    await update.effective_message.reply_text(
        "🎨 Trimite-mi linkul sau numele produsului.\n\n"
        f"Fac câte o poză pe fiecare șablon: {', '.join(x['nume'] for x in lista)}.\n"
        "Ți le arăt aici, iar după ce le aprobi le urc în Shopify, în format WebP.")


# NOU: /copy-ads — botul întreabă, iar răspunsul tău merge la Claude cu skill-ul de reclame
INTREBARE_RECLAME = ("Salutare! Trimite-mi pagina produsului căruia vrei să-i facem texte pentru reclame.\n\n"
                     "Dorești să căutăm unghiuri noi, să facem pe un unghi prestabilit de tine "
                     "sau variații ale unui unghi deja câștigător?\n\n"
                     "🔍 Caut pe internet doar dacă îmi ceri: scrie „cu research” în mesaj "
                     "(ex. „unghiuri noi, cu research”). Altfel lucrez doar cu pagina produsului "
                     "și reclamele câștigătoare, ca să consum mai puțin.")
asteapta_reclame = set()   # chat-urile care tocmai au dat /copy-ads


def cu_mod_reclame(chat_id, text):
    if chat_id in asteapta_poze:                       # NOU: răspunsul după /poze
        asteapta_poze.discard(chat_id)
        return ("[/poze] Eduard vrea poze cu GPT după șabloanele lui. Folosește skill-ul poze-sabloane "
                f"și urmează-l întocmai.\nRăspunsul lui (produsul): {text}")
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
    asteapta_poze.discard(update.effective_chat.id)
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
    await update.effective_message.reply_text(f"🗑 Am șters: {scoasa}\nSe aplică de la următoarea conversație (/nou).")


async def showusage(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id not in ALLOWED_IDS:
        return
    text = text_limita() or ("Încă n-am primit de la Claude informații despre limită în această pornire a botului.\n"
                             "Le vezi oricând pe claude.ai → Settings → Usage.")
    await update.effective_message.reply_text(text)


# 16. Pornim botul
app = ApplicationBuilder().token(TOKEN).concurrent_updates(True).build()
app.add_handler(CommandHandler("nou", nou))
app.add_handler(CommandHandler("copy_ads", copy_ads))                                  # NOU
app.add_handler(MessageHandler(filters.Regex(r"^/copy[-_]?ads\b"), copy_ads))          # NOU: și /copy-ads
app.add_handler(CommandHandler("showusage", showusage))
app.add_handler(CommandHandler("reguli", reguli))     # NOU
app.add_handler(CommandHandler("poze", poze))                     # NOU
app.add_handler(CommandHandler("sabloane", sabloane))             # NOU
app.add_handler(CommandHandler("sterge_sablon", sterge_sablon))   # NOU
app.add_handler(CommandHandler("sterge", sterge))     # NOU
app.add_handler(CallbackQueryHandler(buton_apasat))
app.add_handler(MessageHandler(filters.PHOTO | filters.Document.ALL, primeste_poza))   # NOU: orice fișier
app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, raspunde))
log.info("Botul a pornit. Control+C ca să-l oprești.")
app.run_polling()
