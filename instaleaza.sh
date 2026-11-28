#!/bin/bash
# Instalarea automată a botului Onyx pe macOS.
# Rulezi în Terminal:
#   curl -fsSL https://raw.githubusercontent.com/eddbdea/LP-Builder-Agent/main/instaleaza.sh | bash
# sau, dacă ai primit folderul (zip), dublu-click / ./instaleaza.sh din folder.

set -e
REPO="eddbdea/LP-Builder-Agent"
ZIP="https://github.com/$REPO/archive/refs/heads/main.zip"
DEST="$HOME/LP-Builder-Agent"
export PATH="$HOME/.local/bin:$PATH"

pas()  { printf "\n\033[1;34m▶ %s\033[0m\n" "$1"; }
ok()   { printf "  ✅ %s\n" "$1"; }
stop() { printf "\n\033[1;31m❌ %s\033[0m\n" "$1"; exit 1; }

echo ""
echo "🤖 Instalez botul Onyx. Durează câteva minute; la final îți pun câteva întrebări."

# 1. Proiectul: folosim folderul în care e scriptul (zip primit) sau îl descărcăm de pe GitHub
pas "1/6 Descarc botul"
AICI="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd || true)"
if [ -n "$AICI" ] && [ -f "$AICI/bot.py" ]; then
    DEST="$AICI"
    ok "Folosesc folderul primit: $DEST"
elif [ -d "$DEST/.git" ] && command -v git >/dev/null 2>&1; then
    git -C "$DEST" pull --ff-only || stop "Nu am putut actualiza cu git pull (ai modificări locale?)."
    ok "Am actualizat botul cu git pull: $DEST"
elif [ ! -e "$DEST" ] && command -v git >/dev/null 2>&1 && git --version >/dev/null 2>&1; then
    git clone "https://github.com/$REPO.git" "$DEST" || stop "Nu am putut descărca botul cu git.
   Dacă proiectul e privat, cere-i lui Eduard acces sau folderul (zip)."
    ok "Botul e în $DEST (cu git, se actualizează cu git pull)"
else
    TMP="$(mktemp -d)"
    curl -fsSL "$ZIP" -o "$TMP/bot.zip" || stop "Nu am putut descărca botul de pe GitHub.
   Dacă proiectul e privat, cere-i lui Eduard folderul (zip), dezarhivează-l și rulează instaleaza.sh din el."
    unzip -q "$TMP/bot.zip" -d "$TMP"
    mkdir -p "$DEST"
    for f in invatat.md reguli-sterse.txt; do               # regulile tale rămân, cele noi vin la pornire
        [ -f "$DEST/$f" ] && cp "$DEST/$f" "$TMP/pastrez-$f"
    done
    cp -R "$TMP"/*-main/. "$DEST/"          # .env, .venv și uploads existente rămân neatinse
    for f in invatat.md reguli-sterse.txt; do
        [ -f "$TMP/pastrez-$f" ] && cp "$TMP/pastrez-$f" "$DEST/$f"
    done
    rm -rf "$TMP"
    ok "Botul e în $DEST"
fi
cd "$DEST"

# 2. uv: instalează Python și pachetele, fără parole și fără să atingă restul Mac-ului
pas "2/6 Pregătesc Python"
if ! command -v uv >/dev/null 2>&1; then
    curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null
    export PATH="$HOME/.local/bin:$PATH"
fi
command -v uv >/dev/null 2>&1 || stop "Nu am putut instala uv (instalatorul de Python)."
[ -d .venv ] || uv venv --python 3.13 .venv >/dev/null
ok "Python e gata"

pas "3/6 Instalez pachetele botului"
uv pip install --python .venv/bin/python -r requirements.txt >/dev/null
# Pillow (pozele) nu merge pe Python prea nou: refacem mediul pe 3.13
if ! .venv/bin/python -c "import PIL" >/dev/null 2>&1; then
    mv .venv ".venv-vechi-$(date +%s)"
    uv venv --python 3.13 .venv >/dev/null
    uv pip install --python .venv/bin/python -r requirements.txt >/dev/null
fi
.venv/bin/python -c "import PIL" >/dev/null 2>&1 || stop "Nu am putut instala Pillow (pentru poze)."
ok "Pachetele sunt instalate"

# 3. Claude Code: doar ca să te loghezi o dată cu abonamentul Claude
pas "4/6 Instalez Claude"
if ! command -v claude >/dev/null 2>&1; then
    curl -fsSL https://claude.ai/install.sh | bash >/dev/null
    export PATH="$HOME/.local/bin:$PATH"
fi
command -v claude >/dev/null 2>&1 || stop "Nu am putut instala Claude Code."
ok "Claude e instalat"

# 4. Asistentul: tokenuri, ID, Shopify → .env
pas "5/6 Configurez botul"
.venv/bin/python configureaza.py < /dev/tty || stop "Configurarea nu s-a terminat. Rulează din nou instalarea când ai cheile."

# 4b. Codex: pozele pe abonamentul ChatGPT (doar dacă ai ales asta)
if grep -q '^POZE_PRIN=chatgpt' .env 2>/dev/null; then
    pas "Pozele pe contul ChatGPT (Codex)"
    if ! command -v codex >/dev/null 2>&1; then
        if command -v brew >/dev/null 2>&1; then brew install codex >/dev/null
        elif command -v npm >/dev/null 2>&1; then npm install -g @openai/codex >/dev/null
        fi
    fi
    if command -v codex >/dev/null 2>&1; then
        if codex login status 2>/dev/null | grep -qi "chatgpt"; then
            ok "Codex e logat în contul ChatGPT"
        else
            echo "  Se deschide browserul: loghează-te cu contul ChatGPT (Plus sau Pro)."
            codex login < /dev/tty || true
            codex login status 2>/dev/null | grep -qi "chatgpt" && ok "Codex e logat în contul ChatGPT" \
                || echo "  ⚠️  Nu pare logat. Mai târziu, în Terminal: codex login"
        fi
    else
        echo "  ⚠️  N-am putut instala Codex (lipsește Node.js)."
        echo "     Instalează Node.js de pe https://nodejs.org (butonul LTS), apoi rulează din nou instalarea."
    fi
fi

# 5. Logarea în Claude
pas "6/6 Te loghezi în Claude"
if claude -p "Răspunde doar cu OK" < /dev/null >/dev/null 2>&1; then
    ok "Ești deja logat în Claude"
else
    echo "  Acum se deschide Claude. Alege logarea cu contul Claude (Pro sau Max),"
    echo "  termină în browser, iar când vezi ecranul Claude scrie /exit și apasă Enter."
    read -r -p "  Apasă Enter ca să continui... " _ < /dev/tty
    claude < /dev/tty || true
    if claude -p "Răspunde doar cu OK" < /dev/null >/dev/null 2>&1; then
        ok "Logat în Claude"
    else
        echo "  ⚠️  Nu pare să fii logat. Mai încearcă: deschide Terminal, scrie claude și urmează pașii."
    fi
fi

# 6. Scurtătura de pe Desktop
chmod +x porneste.sh
SCURT="$HOME/Desktop/Pornește Onyx.command"
cat > "$SCURT" <<EOF
#!/bin/bash
cd "$DEST" && ./porneste.sh
EOF
chmod +x "$SCURT"
chmod +x actualizeaza.sh 2>/dev/null || true
cat > "$HOME/Desktop/Actualizează Onyx.command" <<EOF
#!/bin/bash
cd "$DEST" && ./actualizeaza.sh
EOF
chmod +x "$HOME/Desktop/Actualizează Onyx.command"

echo ""
echo "🎉 Gata! Botul e instalat."
echo "   Ca să-l pornești: dublu-click pe „Pornește Onyx” de pe Desktop."
echo "   Lași fereastra deschisă cât vrei să meargă botul; îl oprești cu Control + C."
echo ""
read -r -p "Îl pornesc acum? (Enter = da, n = nu) " R < /dev/tty
if [ "$R" != "n" ]; then
    ./porneste.sh < /dev/tty
fi
