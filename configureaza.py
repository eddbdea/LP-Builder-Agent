# Asistentul de configurare pentru Onyx.
# Te întreabă pe rând cheile, le verifică pe loc și scrie fișierul .env.
# Îl poți rula oricând din nou:  python configureaza.py
# (valorile deja salvate rămân dacă apeși doar Enter)

import re
import sys
import time
from pathlib import Path

import httpx

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

FOLDER = Path(__file__).parent
ENV = FOLDER / ".env"
GHID = "https://github.com/eddbdea/LP-Builder-Agent#1-ce-pui-în-env-și-de-unde-iei-fiecare-valoare"

IMPLICITE = {
    "SHOPIFY_API_VERSION": "2026-10",
    "MODEL_RESEARCH": "sonnet",
    "EFFORT_RESEARCH": "medium",
    "MODEL_COPY": "sonnet",
    "EFFORT_COPY": "high",
}


def titlu(text):
    print("\n" + "=" * 60 + f"\n {text}\n" + "=" * 60)


def ok(text):
    print(f"  ✅ {text}")


def eroare(text):
    print(f"  ❌ {text}")


def intreaba(text, vechi=""):
    sufix = " (Enter = păstrez valoarea salvată)" if vechi else ""
    while True:
        r = input(f"\n👉 {text}{sufix}:\n   ").strip().strip('"').strip("'")
        if r:
            return r
        if vechi:
            return vechi
        print("   Nu ai scris nimic. Încearcă din nou.")


def citeste_env():
    valori = {}
    if ENV.exists():
        for linie in ENV.read_text(encoding="utf-8").splitlines():
            if "=" in linie and not linie.lstrip().startswith("#"):
                k, v = linie.split("=", 1)
                valori[k.strip()] = v.strip()
    return valori


def scrie_env(valori):
    ordine = ["TELEGRAM_BOT_TOKEN", "TELEGRAM_ALLOWED_CHAT_ID", "SHOPIFY_STORE", "SHOPIFY_CLIENT_ID",
              "SHOPIFY_CLIENT_SECRET", "SHOPIFY_API_VERSION", "MODEL_RESEARCH", "EFFORT_RESEARCH",
              "MODEL_COPY", "EFFORT_COPY"]
    chei = ordine + [k for k in valori if k not in ordine]
    text = "# Cheile botului Onyx. Nu trimite fișierul ăsta nimănui și nu-l urca pe GitHub.\n"
    text += "".join(f"{k}={valori[k]}\n" for k in chei if k in valori)
    ENV.write_text(text, encoding="utf-8")


# ---------- Telegram ----------

def telegram(token, metoda, **parametri):
    r = httpx.get(f"https://api.telegram.org/bot{token}/{metoda}", params=parametri, timeout=40)
    return r.json()


def pas_token(valori):
    titlu("Pasul 1 din 3: botul de Telegram")
    print("""
  1. În Telegram caută @BotFather și apasă Start.
  2. Scrie /newbot, apoi un nume (ex. Onyx) și un username care se termină în „bot”.
  3. BotFather îți trimite tokenul, de forma 123456789:AAH4k...
  (Ai deja un bot? La @BotFather scrie /mybots → botul tău → API Token.)""")
    while True:
        token = intreaba("Lipește aici tokenul de la BotFather", valori.get("TELEGRAM_BOT_TOKEN", ""))
        try:
            r = telegram(token, "getMe")
        except Exception as e:
            eroare(f"Nu m-am putut conecta la Telegram ({e}). Verifică internetul.")
            continue
        if r.get("ok"):
            nume = r["result"]["username"]
            ok(f"Tokenul merge. Botul tău este @{nume}")
            valori["TELEGRAM_BOT_TOKEN"] = token
            return nume
        eroare("Telegram nu recunoaște tokenul. Copiază-l din nou, tot (cu partea dinainte de „:”).")


def pas_id(valori, bot):
    titlu("Pasul 2 din 3: cine are voie să vorbească cu botul")
    vechi = valori.get("TELEGRAM_ALLOWED_CHAT_ID", "")
    if vechi:
        print(f"\n  ID-uri salvate: {vechi}")
        if input("  Le păstrez? (Enter = da, n = le schimb) ").strip().lower() != "n":
            return
    token = valori["TELEGRAM_BOT_TOKEN"]
    telegram(token, "deleteWebhook")
    print(f"""
  1. Deschide în Telegram: https://t.me/{bot}
  2. Apasă Start și scrie-i botului un mesaj, de exemplu „salut”.
  3. Revino aici și apasă Enter.""")
    while True:
        input("\n👉 Apasă Enter după ce i-ai scris botului... ")
        try:
            r = telegram(token, "getUpdates", timeout=5)
        except Exception as e:
            eroare(f"Nu m-am putut conecta la Telegram ({e}).")
            continue
        oameni, ultimul = {}, None
        for u in r.get("result", []):
            ultimul = u["update_id"]
            mesaj = u.get("message") or u.get("edited_message")
            if mesaj and mesaj.get("from"):
                f = mesaj["from"]
                oameni[str(f["id"])] = " ".join(x for x in [f.get("first_name"), f.get("last_name")] if x)
        if ultimul is not None:
            telegram(token, "getUpdates", offset=ultimul + 1, timeout=0)   # botul nu mai vede „salut” la pornire
        if not oameni:
            eroare("Încă nu văd niciun mesaj. Verifică că i-ai scris botului corect, apoi încearcă din nou.")
            manual = input("   Sau scrie direct ID-ul tău (de la @userinfobot), ori apasă Enter ca să mai încerc: ").strip()
            if manual.replace(",", "").isdigit():
                valori["TELEGRAM_ALLOWED_CHAT_ID"] = manual
                ok("Am salvat ID-ul.")
                return
            continue
        for id_, nume in oameni.items():
            ok(f"L-am găsit pe {nume or 'tine'} (ID {id_})")
        valori["TELEGRAM_ALLOWED_CHAT_ID"] = ",".join(oameni)
        print("  Doar acest cont (sau aceste conturi) va putea vorbi cu botul.")
        return


# ---------- Shopify ----------

def curata_magazin(text):
    text = text.strip().lower()
    m = re.search(r"admin\.shopify\.com/store/([a-z0-9-]+)", text)
    if m:
        return f"{m.group(1)}.myshopify.com"
    m = re.search(r"([a-z0-9-]+)\.myshopify\.com", text)
    if m:
        return f"{m.group(1)}.myshopify.com"
    if re.fullmatch(r"[a-z0-9-]+", text):
        return f"{text}.myshopify.com"
    return ""


def pas_shopify(valori):
    titlu("Pasul 3 din 3: magazinul Shopify")
    print(f"""
  Ai nevoie de o aplicație creată pe https://dev.shopify.com/dashboard și instalată pe magazin.
  Pașii exacți, cu poze: {GHID}

  Pe scurt:
  1. dev.shopify.com/dashboard → Create app → dai un nume (ex. Onyx Bot).
  2. Versions → la Scopes pui:
     read_products,write_products,read_themes,write_themes,read_files,write_files
     → Release.
  3. Home → Install app → alegi magazinul → Install.
  4. Settings → copiezi Client ID și Client secret.""")
    while True:
        while True:
            magazin = curata_magazin(intreaba(
                "Adresa magazinului: lipește linkul din bara browserului când ești în Shopify Admin\n"
                "   (ex. https://admin.shopify.com/store/magazinul-tau) sau adresa .myshopify.com",
                valori.get("SHOPIFY_STORE", "")))
            if magazin:
                break
            eroare("Nu recunosc adresa. Lipește linkul din Shopify Admin sau adresa care se termină în .myshopify.com.")
        client_id = intreaba("Client ID (din Settings, în aplicație)", valori.get("SHOPIFY_CLIENT_ID", ""))
        secret = intreaba("Client secret (din Settings, în aplicație)", valori.get("SHOPIFY_CLIENT_SECRET", ""))
        print("\n  Verific cheile la Shopify...")
        try:
            r = httpx.post(f"https://{magazin}/admin/oauth/access_token", timeout=30, data={
                "grant_type": "client_credentials", "client_id": client_id, "client_secret": secret})
            if r.status_code == 200 and "access_token" in r.json():
                token = r.json()["access_token"]
                versiune = valori.get("SHOPIFY_API_VERSION", IMPLICITE["SHOPIFY_API_VERSION"])
                s = httpx.post(f"https://{magazin}/admin/api/{versiune}/graphql.json", timeout=30,
                               headers={"X-Shopify-Access-Token": token},
                               json={"query": "{ shop { name } }"})
                nume = s.json().get("data", {}).get("shop", {}).get("name", magazin)
                ok(f"Conectat la magazinul „{nume}”")
                valori.update(SHOPIFY_STORE=magazin, SHOPIFY_CLIENT_ID=client_id, SHOPIFY_CLIENT_SECRET=secret)
                return
            eroare(f"Shopify a refuzat cheile (cod {r.status_code}).")
            print("   Verifică: Client ID și secret copiate întregi, aplicația instalată pe ACEST magazin,\n"
                  "   iar aplicația și magazinul sunt în același cont Shopify.")
        except Exception as e:
            eroare(f"Nu m-am putut conecta la {magazin} ({e}). Verifică adresa și internetul.")
        if input("\n   Încerc din nou? (Enter = da, n = salvez oricum și repar mai târziu) ").strip().lower() == "n":
            valori.update(SHOPIFY_STORE=magazin, SHOPIFY_CLIENT_ID=client_id, SHOPIFY_CLIENT_SECRET=secret)
            return


def main():
    print("\n🤖 Configurarea botului Onyx. Durează cam 5 minute.")
    valori = citeste_env()
    for k, v in IMPLICITE.items():
        valori.setdefault(k, v)
    bot = pas_token(valori)
    scrie_env(valori)
    pas_id(valori, bot)
    scrie_env(valori)
    pas_shopify(valori)
    scrie_env(valori)
    titlu("Gata! Am salvat totul în fișierul .env")
    print(f"  Botul tău: https://t.me/{bot}\n")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\nOprit. Ce ai completat până acum e salvat; rulează din nou când vrei.")
        sys.exit(1)
