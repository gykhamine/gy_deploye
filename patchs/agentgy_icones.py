#!/usr/bin/env python3
"""Régénère engine/static/engine/js/icones.js (table emoji → icône) et engine/static/engine/icons/icones.svg (sprite)
à partir du thème Adwaita symbolique (/usr/share/icons/Adwaita/symbolic). Usage : python patchs/agentgy_icones.py"""
import glob, json, os, re
RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JS = os.path.join(RACINE, "engine/static/engine/js/icones.js")
SVG = os.path.join(RACINE, "engine/static/engine/icons/icones.svg")
ADW = "/usr/share/icons/Adwaita/symbolic"

AJOUTS = {  # emojis jusque-là non couverts → icône symbolique (les emojis de réaction et de véhicule restent des emojis : ce sont des contenus, pas des icônes)
    "✔": "object-select-symbolic", "✘": "window-close-symbolic", "❌": "window-close-symbolic", "⛔": "action-unavailable-symbolic",
    "★": "starred-symbolic", "⭐": "starred-symbolic", "☆": "non-starred-symbolic", "👁": "view-reveal-symbolic", "✂": "edit-cut-symbolic",
    "⏱": "alarm-symbolic", "⏰": "alarm-symbolic", "🕘": "preferences-system-time-symbolic", "⏸": "media-playback-pause-symbolic",
    "⏵": "media-playback-start-symbolic", "⏷": "pan-down-symbolic", "🔇": "audio-volume-muted-symbolic", "🔊": "audio-volume-high-symbolic",
    "🧭": "find-location-symbolic", "📞": "call-start-symbolic", "🔧": "applications-engineering-symbolic", "⚡": "system-run-symbolic",
    "🌍": "web-browser-symbolic", "📉": "x-office-spreadsheet-symbolic", "📐": "applications-engineering-symbolic", "📏": "format-justify-fill-symbolic",
    "👛": "auth-smartcard-symbolic", "💰": "auth-smartcard-symbolic", "♻": "view-refresh-symbolic", "🌳": "view-list-bullet-symbolic",
    "🎥": "camera-video-symbolic", "📹": "camera-video-symbolic", "🚨": "dialog-warning-symbolic", "🛡": "security-high-symbolic",
    "💬": "chat-message-new-symbolic", "✍": "document-edit-symbolic", "🖋": "document-edit-symbolic", "🔀": "media-playlist-shuffle-symbolic",
    "➡": "go-next-symbolic", "⬅": "go-previous-symbolic", "➖": "list-remove-symbolic", "💡": "dialog-information-symbolic",
    "📅": "x-office-calendar-symbolic", "📢": "preferences-system-notifications-symbolic", "🏗": "applications-engineering-symbolic",
    "🖥": "computer-symbolic", "✉": "mail-unread-symbolic", "🧹": "edit-clear-symbolic", "📑": "text-x-generic-symbolic", "📚": "folder-symbolic",
}

def lire_carte():
    s = open(JS, encoding="utf8").read()
    return s, json.loads(re.search(r"const CARTE = (\{.*?\});", s).group(1))

def main():
    s, carte = lire_carte()
    carte.update(AJOUTS)
    carte = dict(sorted(carte.items()))
    s = re.sub(r"const CARTE = \{.*?\};", lambda m: "const CARTE = " + json.dumps(carte, ensure_ascii=False) + ";", s, count=1, flags=re.S)
    open(JS, "w", encoding="utf8").write(s)
    sym, manquants = [], []
    for nom in sorted(set(carte.values())):
        f = glob.glob(f"{ADW}/*/{nom}.svg")
        if not f:
            manquants.append(nom); continue
        inner = re.search(r"<svg[^>]*>(.*)</svg>", open(f[0], encoding="utf8").read(), re.S).group(1)
        inner = re.sub(r'\s(fill|color)="[^"]*"', "", inner)
        inner = re.sub(r"<(title|desc)>.*?</\1>", "", inner, flags=re.S).strip()
        sym.append(f'<symbol id="{nom}" viewBox="0 0 16 16">{inner}</symbol>')
    os.makedirs(os.path.dirname(SVG), exist_ok=True)
    open(SVG, "w", encoding="utf8").write('<svg xmlns="http://www.w3.org/2000/svg" style="display:none">\n' + "\n".join(sym) + "\n</svg>\n")
    print(len(carte), "emojis,", len(sym), "icônes, manquantes :", manquants)

if __name__ == "__main__":
    main()
