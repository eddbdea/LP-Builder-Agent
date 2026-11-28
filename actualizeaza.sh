#!/bin/bash
# Aduce ultima versiune a botului de pe GitHub (Mac). Cheile (.env), pozele și regulile tale rămân.
# Rulezi: ./actualizeaza.sh  sau dublu-click pe „Actualizează Onyx” de pe Desktop.
cd "$(dirname "$0")" || exit 1
export PATH="$HOME/.local/bin:$PATH"
ZIP="https://github.com/eddbdea/LP-Builder-Agent/archive/refs/heads/main.zip"

echo "🔄 Actualizez botul Onyx..."
if [ -d .git ] && git --version >/dev/null 2>&1; then
    git pull --ff-only || { echo "❌ git pull n-a mers. Dacă ai modificat fișiere de mână, spune-i lui Eduard."; read -r -p "Enter ca să închizi"; exit 1; }
else
    TMP="$(mktemp -d)"
    curl -fsSL "$ZIP" -o "$TMP/bot.zip" || { echo "❌ Nu am putut descărca de pe GitHub."; read -r -p "Enter ca să închizi"; exit 1; }
    unzip -q "$TMP/bot.zip" -d "$TMP"
    for f in invatat.md reguli-sterse.txt; do [ -f "$f" ] && cp "$f" "$TMP/pastrez-$f"; done
    cp -R "$TMP"/*-main/. ./
    for f in invatat.md reguli-sterse.txt; do [ -f "$TMP/pastrez-$f" ] && cp "$TMP/pastrez-$f" "$f"; done
    rm -rf "$TMP"
fi
command -v uv >/dev/null 2>&1 || curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null
export PATH="$HOME/.local/bin:$PATH"
[ -d .venv ] || uv venv --python 3.13 .venv >/dev/null
uv pip install --python .venv/bin/python -r requirements.txt >/dev/null
# Pillow (pozele) nu merge pe Python prea nou: refacem mediul pe 3.13
if ! .venv/bin/python -c "import PIL" >/dev/null 2>&1; then
    mv .venv ".venv-vechi-$(date +%s)"
    uv venv --python 3.13 .venv >/dev/null
    uv pip install --python .venv/bin/python -r requirements.txt >/dev/null
fi

chmod +x porneste.sh actualizeaza.sh instaleaza.sh 2>/dev/null
echo "✅ Gata. Dacă botul mergea, oprește-l (Control + C) și pornește-l din nou."
read -r -p "Enter ca să închizi " _
