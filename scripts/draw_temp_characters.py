import sys, pathlib
out = pathlib.Path(sys.argv[1])
INK = "#2B3247"; WHITE = "#FFFFFF"; ACC = "#FF8FAB"
BODY = ("M32 102 H98 C109 102 117 93 117 82 C117 72 110 64 101 62 C100 47 89 37 75 38 "
        "C69 29 59 25 50 28 C39 31 32 41 33 52 C21 53 11 62 11 76 C11 90 20 102 32 102 Z")
def svg(inner, vb="0 0 128 128", sw=5, title=""):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vb}" width="128" height="128">'
            f'<title>{title}</title>'
            f'<g stroke="{INK}" stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round">{inner}</g></svg>\n')
def arm(cx, cy, rot, rx=7, ry=5.5):
    return f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" transform="rotate({rot} {cx} {cy})" fill="{WHITE}"/>'
body = f'<path d="{BODY}" fill="{WHITE}"/>'
def eyes(y=74, r=4.2):
    return f'<circle cx="50" cy="{y}" r="{r}" fill="{INK}" stroke="none"/><circle cx="78" cy="{y}" r="{r}" fill="{INK}" stroke="none"/>'
def blush(y=84):
    return f'<ellipse cx="40" cy="{y}" rx="6" ry="3.6" fill="{ACC}" stroke="none"/><ellipse cx="88" cy="{y}" rx="6" ry="3.6" fill="{ACC}" stroke="none"/>'
smile = '<path d="M58 83 Q64 89 70 83" fill="none" stroke-width="4"/>'
def sparkle(x, y, s=7):
    return (f'<path d="M{x} {y-s} Q{x+1.2} {y-1.2} {x+s} {y} Q{x+1.2} {y+1.2} {x} {y+s} '
            f'Q{x-1.2} {y+1.2} {x-s} {y} Q{x-1.2} {y-1.2} {x} {y-s} Z" fill="{ACC}" stroke-width="2.5"/>')
imgs = {}
imgs["idle"] = svg(arm(10, 86, -25) + arm(118, 86, 25) + body + eyes() + blush() + smile, title="기본")
imgs["hello"] = svg(arm(10, 86, -25) + arm(112, 48, 30, 5.5, 8) + body + eyes() + blush()
                    + '<path d="M57 82 Q64 91 71 82" fill="none" stroke-width="4"/>'
                    + '<path d="M118 30 q4 -3 8 0" fill="none" stroke-width="3"/><path d="M121 40 q4 -2 6 1" fill="none" stroke-width="3"/>',
                    title="인사")
card = (f'<rect x="46" y="88" width="36" height="28" rx="5" fill="{ACC}"/>'
        f'<path d="M54 98 H74 M54 106 H68" fill="none" stroke-width="3.5"/>')
imgs["working"] = svg(body + eyes(76, 4) + blush(85)
                      + '<path d="M60 84 H68" fill="none" stroke-width="4"/>'
                      + card + arm(44, 100, -60, 6.5, 5) + arm(84, 100, 60, 6.5, 5),
                      title="작업 중")
happy_eyes = ('<path d="M44 76 Q50 68 56 76" fill="none" stroke-width="4.5"/>'
              '<path d="M72 76 Q78 68 84 76" fill="none" stroke-width="4.5"/>')
imgs["done"] = svg(arm(14, 66, -60, 5.5, 8) + arm(114, 66, 60, 5.5, 8) + body + happy_eyes + blush(84)
                   + f'<path d="M56 82 Q64 94 72 82 Z" fill="{INK}" stroke-width="3.5"/>'
                   + sparkle(112, 26) + sparkle(18, 36, 5.5) + sparkle(98, 14, 4.5),
                   title="완료")
imgs["fail"] = svg(arm(12, 92, -10) + arm(116, 92, 10) + body + eyes(78, 4) + blush(87)
                   + '<path d="M43 68 L55 71" fill="none" stroke-width="3.5"/><path d="M85 68 L73 71" fill="none" stroke-width="3.5"/>'
                   + '<path d="M58 91 Q64 85 70 91" fill="none" stroke-width="4"/>'
                   + f'<path d="M104 40 C99 48 98 52 102 55 C106 57 110 54 109 50 C108 47 106 44 104 40 Z" fill="{WHITE}" stroke-width="3"/>',
                   title="시무룩")
imgs["face"] = svg(body + eyes(74, 5.5) + blush(85) + '<path d="M57 83 Q64 90 71 83" fill="none" stroke-width="5"/>',
                   vb="6 10 116 116", sw=7, title="뭉개")
for k, v in imgs.items():
    (out / f"{k}.svg").write_text(v, encoding="utf-8")
print("ok", list(imgs))
