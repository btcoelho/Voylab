#!/usr/bin/env python3
"""
Decode Rigsarkivet TKUA England A III 52, Image 573 (left page, 22 cipher lines, unread)
using A1 key entries extracted directly from glossed Images 377, 401, 477, and 561.
"""

KEY = {
    # Single letters & signs (A1)
    "14": "a", "ct": "a", "b": "i", "x": "l", "m": "s", "31": "s",
    "y": "e", "ψ": "n", "32": "t", "30": "r", "β": "r", "λ": "u",
    "33": "u", "g": "p", "p": "f", "ll": "en", "2": "t", "T": "y",
    "θ": "m", "q": "p", "H": "o",
    # Syllables & function words (A1)
    "18": "e", "22": "i", "24": "l", "26": "te", "28": "c", "38": "et",
    "40": "te", "51": "[le Roy]", "61": "[le Roy T.C.]", "74": "[l'Empereur]",
    "88": "[le Roy d'Espagne]", "92": "[le Roy d'Angl.]", "96": "[M. le Chancelier]",
    "100": "et", "107": "[M. les Estats]", "116": "[la France]", "117": "[l'Empire]",
    "118": "[l'Espagne]", "119": "[l'Angleterre]", "120": "[la Suede]", "145": "[la Haye]",
    "151": "[...151]", "165": "amb", "169": "auantage", "170": "ba", "171": "be",
    "182": "ca", "183": "ce", "184": "c", "185": "co", "186": "cu",
    "196": "contre", "200": "da", "201": "de", "202": "di", "203": "do",
    "204": "du", "207": "do", "212": "en", "215": "executer", "218": "fe",
    "219": "fi", "220": "fo", "222": "faire", "227": "fa", "230": "ge",
    "236": "garentye", "240": "guerre", "241": "ha", "242": "he", "252": "ja",
    "253": "je", "266": "la", "267": "le", "268": "li", "269": "lo",
    "270": "lu", "276": "ma", "277": "me", "278": "mi", "279": "mo",
    "280": "mu", "288": "[Majesté]", "298": "n'a", "299": "ne", "300": "ni",
    "313": "on", "316": "pa", "317": "pe", "318": "pi", "319": "po",
    "321": "paix", "335": "que", "336": "qui", "337": "qu'o", "339": "ra",
    "340": "re", "341": "ri", "342": "ro", "344": "ru", "351": "ru",
    "352": "sa", "353": "se", "354": "si", "355": "so", "356": "su",
    "364": "ta", "365": "te", "366": "ti", "367": "to", "373": "traitté",
    "380": "va", "381": "av", "383": "vo", "389": "votre",
}

LINES = [
    ("L01", "maintenant que 267.m . 165.λ.30.m . 151 . 353.ψ.383 ."),
    ("L02", "ψ.32 . H.ψ . 185.θ.277.ψ.183 . ct . 219.267.30.g.220.31.203 ."),
    ("L03", "λ.m . cela ce fait pourtant de telle façon qu'on ne"),
    ("L04", "veut pas 337.26.353.ψ . ct.g.317.β.185.b.381 . car on"),
    ("L05", "fait ainsi 267.31.161.m . comme si l'on 298.383 ."),
    ("L06", "b.32 . 316.m . 317.λ.β . 201 . 367.λ.32 . 267.279.ψ.201 ."),
    ("L07", "mais vous sçavez que ceux qui ont fait leur"),
    ("L08", "ct.g.28.339.ψ.366.m . 352.230 . 353.279.y.335.ψ.32 . 201 ."),
    ("L09", "183.355.β.365.m . 201 . 219.299.m . 353.31 . 253 . tiens"),
    ("L10", "pour certain 266.351.ll.ψ.2.340 . 116 . 100 . 119 . et que"),
    ("L11", "jusques a cet heure 119 . 298 . ct.λ.32.340 . ct.278 . 335 ."),
    ("L12", "267.381.m . 335 . 201.280.ψ.m . 365.β . Vous comprendrez"),
    ("L13", "doncq bien 335.x.267 . 344.H.ψ . 14.b.y.T . 201.222.227 ."),
    ("L14", "267.ψ.365.26.204 . encore que tout aille au suhait"),
    ("L15", "201.92 . 201.200.ψ.31 . 267.350 . ce qu'on peut esperer,"),
    ("L16", "mais si 267.m . 161.m . 14.x.269.b.32 . 226.x , 253.299 ."),
    ("L17", "31.y.ct.T . 354.λ.299 . 201.227.b.365 . 299.353.342.b.32 ."),
    ("L18", "182.316.g.267 . 14.277.2.32.340 . 267.m . 276.185.ψ.364 ."),
    ("L19", "ψ.32.m . 355.λ.g.m . 267.31 . 14.30.277.31 . principale"),
    ("L20", "ment 267.31 . ll.m . 185.31.355.b.m . 336 . generale"),
    ("L21", "ment 355.ψ.32 . 227.151 ."),
    ("L22", "on envoye desja plus de trouppes aux Isles de Garnsey et Garnsey qui sont plus proches de la France que de l'Angleterre."),
    ("L23", "Vous ne dites rien en la Vre du 28e du Voyage de Monsr le Grand Thresorier ce qui me fait craindre que quelque accident aura differé son Voyage,"),
    ("L24", "je m'imagine que 267.399.40.339.317.x . 201.m . 165.λ.β.31 . 201.61 . pourroit le retarder d'avantage si cela 299.267 . rompt ll.ψ.tiere"),
]

def decode_tok(chunk):
    if "." not in chunk and chunk not in KEY:
        return chunk
    parts = chunk.split(".")
    out = []
    for p in parts:
        if not p: continue
        out.append(KEY.get(p, f"[{p}]"))
    return "".join(out)

for ln, text in LINES:
    words = text.split()
    dec = " ".join(decode_tok(w) for w in words)
    print(f"{ln} | {dec}")
