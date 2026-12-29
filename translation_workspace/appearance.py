"""DPI-aware, stretchable glass surfaces and line icons for the Windows UI."""
import math
import struct
import tkinter as tk
import zlib
from functools import lru_cache
from tkinter import ttk

FONT = "Microsoft YaHei UI"
LATIN = "Segoe UI"


class Metrics:
    """Scale distances from Windows logical pixels to whole physical pixels."""
    def __init__(self, dpi):
        self.dpi = dpi

    def __call__(self, value):
        if isinstance(value, tuple):
            return tuple(self(item) for item in value)
        return round(value * self.dpi / 96)

    def font(self, size, latin=False, bold=False):
        return (LATIN if latin else FONT, -self(size), "bold" if bold else "normal")


LIGHT = dict(bg="#E7EEF9", card="#FAFCFF", rail="#F1F6FE", input="#FFFFFF",
             ink="#172437", muted="#55667C", accent="#0076E9", action="#005EBE",
             accent_ink="#FFFFFF", selection="#E1EFFF", green="#138363", danger="#BA3447",
             line="#D9E4F2", hover="#EDF5FF", faint="#667A91", track="#CBD6E5")
DARK = dict(bg="#101A2A", card="#1C2A3D", rail="#182638", input="#142134",
            ink="#F2F7FF", muted="#B6C6DA", accent="#65B2FF", action="#87C5FF",
            accent_ink="#102239", selection="#213F61", green="#68DAB8", danger="#FF99A6",
            line="#374B64", hover="#263950", faint="#A7B9CF", track="#455A73")


def rgb(color):
    return bytes.fromhex(color[1:])


def mix(a, b, weight):
    return bytes(round(x + (y - x) * weight) for x, y in zip(a, b))


def bitmap(root, width, height, rows):
    """Keep corner transparency when the same pill is used on different surfaces."""
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">2I5B", width, height, 8, 6, 0, 0, 0))
    data += chunk(b"IDAT", zlib.compress(b"".join(b"\0" + row for row in rows), 2)) + chunk(b"IEND", b"")
    return tk.PhotoImage(master=root, data=data, format="png")


def surface(root, c, radius, margin, kind, px, focus=False):
    """Antialiased edges and a short, soft shadow, stretched by ttk at runtime."""
    dark = c is DARK
    blue = kind.startswith("blue")
    fill = rgb({"blue": "#066CD6", "blue_over": "#0878E8", "blue_down": "#0056B6",
                "field": c["input"], "rail": c["rail"], "selected": c["selection"],
                "hover": c["hover"], "off": c["rail"]}.get(kind, c["card"]))
    rim = rgb(c["accent"] if focus else "#065CBD" if blue else c["line"])
    top = rgb("#69B6FF" if blue else "#435773" if dark else "#FFFFFF")
    shade = rgb("#000C22" if dark else "#385782")
    r, m = px(radius), px(margin)
    border = r + m
    tile = 48
    if kind == "blank":
        return tk.PhotoImage(master=root, width=2*border+tile, height=2*border+tile), border
    samples = [i + .5 for i in range(-2 * border, -border)] + [0] + [
        i + .5 for i in range(border, 2 * border)]
    rows = []
    for y in samples:
        dy = max(0, abs(y) - border)
        upper = max(0, min(1, (-y - border) / r))
        tint = mix(fill, top, upper * upper * (.39 if kind in ("selected", "rail") else .19))
        row = bytearray()
        for x in samples:
            dx = max(0, abs(x) - border)
            d = math.hypot(dx, dy) - r
            if d > .5:
                opacity = 0 if not m or kind == "off" else max(0, 1 - d / m)**2 * (.24 if y > 0 else .10)
                pixel = shade + bytes([round(255 * opacity)])
            else:
                line = min(1, max(0, d + .5 + px(2 if focus else 1)))
                color = mix(tint, rim if focus else mix(rim, top, upper * .8), line) if line else tint
                if kind == "selected" and x < 0 and dx > r - px(2) and dy == 0:
                    color = rgb(c["accent"])
                pixel = color + bytes([round(255 * min(1, .5 - d))])
            row.extend(pixel * (tile if x == 0 else 1))
        rows.extend([bytes(row)] * (tile if y == 0 else 1))
    size = 2 * border + tile
    return bitmap(root, size, size, rows), border


# Icon coordinates are given on a 24-unit grid. A third component denotes a circle.
ICONS = {
    "translate": [((2,5),(14,5)), ((8,2),(8,5)), ((12,5),(10,10),(7,13),(2,16)),
                  ((5,8),(8,12),(11,14)), ((11,21),(16.5,8),(22,21)), ((13,17),(20,17))],
    "clock": [((12,12,9.5),), ((12,6),(12,12),(16,14))],
    "device": [((6,2),(18,2),(20,4),(20,20),(18,22),(6,22),(4,20),(4,4),(6,2)), ((10,19),(14,19))],
    "settings": [((3,6),(7,6)), ((12,6),(21,6)), ((3,17),(13,17)), ((18,17),(21,17)),
                 ((9.5,6,2.5),), ((15.5,17,2.5),)],
    "send": [((3,10),(21,3),(14,21),(10,14),(3,10)), ((10,14),(21,3))],
    "copy": [((9,8),(19,8),(21,10),(21,19),(19,21),(9,21),(7,19),(7,10),(9,8)),
             ((4,15),(3,14),(3,5),(5,3),(14,3),(15,4))],
    "reset": [((4,3),(4,9),(10,9)), ((4,9),(7,5),(12,3.5),(17,5),(20,9),(20,15),(17,19),(12,21),(7,19),(4,16))],
    "clear": [((3,6),(21,6)), ((9,6),(9,3),(15,3),(15,6)), ((5,6),(6.5,21),(17.5,21),(19,6)),
              ((10,10),(10,17)), ((14,10),(14,17))],
    "search": [((10,10,7),), ((15,15),(21,21))],
}


def icon(root, name, color, size, gap=0):
    """Cache small transparent icons per window, including their optical spacing."""
    if not hasattr(root, "icons"):
        root.icons = {}
    key = name, color, size, gap
    if key in root.icons:
        return root.icons[key]
    strokes = []
    circles = []
    for path in ICONS[name]:
        if len(path) == 1:
            circles.append(path[0])
        for (x, y), (u, v) in zip(path, path[1:]):
            strokes.append((x, y, u-x, v-y, (u-x)**2 + (v-y)**2))
    def pixel(x, y):
        dist = 24
        for a,b,r in circles:
            dist = min(dist, abs(math.hypot(x-a, y-b) - r))
        for a,b,dx,dy,k in strokes:
            ratio = max(0, min(1, ((x-a)*dx+(y-b)*dy)/k))
            dist = min(dist, math.hypot(x-a-dx*ratio, y-b-dy*ratio))
        alpha = min(1, max(0, (.92-dist)*size/24+.5))
        return rgb(color) + bytes([round(255*alpha)])
    rows = [b"".join(pixel((x+.5)*24/size, (y+.5)*24/size) for x in range(size))
            + bytes(gap*4) for y in range(size)]
    root.icons[key] = bitmap(root, size+gap, size, rows)
    return root.icons[key]


def switch_image(root, colors, px, on):
    width, height = px(46), px(26)
    radius = height / 2
    thumb_x = width - radius if on else radius
    fill = rgb("#0877E9" if on else colors["track"])
    rows = []
    for row in range(height):
        y = row + .5 - radius
        line = bytearray()
        for col in range(width):
            x = col + .5
            dx = x - min(max(x, radius), width - radius)
            alpha = min(1, max(0, .5 + radius - math.hypot(dx, y)))
            thumb = min(1, max(0, .5 + radius - px(2.5) - math.hypot(x - thumb_x, y)))
            line.extend(mix(fill, b"\xff\xff\xff", thumb) + bytes([round(255 * alpha)]))
        rows.append(line)
    return bitmap(root, width, height, rows)



def install(root, colors, px):
    """Use native ttk state/keyboard handling with nine-slice image elements."""
    style = ttk.Style(root)
    theme = ("workspaceDark" if colors is DARK else "workspaceLight") + str(px.dpi)
    if theme in style.theme_names():
        style.theme_use(theme)
        return style
    style.theme_create(theme, parent="clam")
    style.theme_use(theme)
    if not hasattr(root, "surface_images"):
        root.surface_images = []

    @lru_cache(None)
    def render(radius, margin, kind, focus):
        return surface(root, colors, radius, margin, kind, px, focus)

    def element(name, radius, margin, kinds):
        images = []
        for states, kind in kinds:
            image, border = render(radius, margin, kind, "focus" in states)
            root.surface_images.append(image)
            images.append((*states.split(), image) if states else image)
        style.element_create(name, "image", *images, border=border, padding=0,
                             width=1, height=1, sticky="nsew")

    for name, radius, margin, kind in (("Panel",22,6,"card"), ("Rail",25,6,"rail"),
                                        ("Brand",12,3,"blue"), ("Badge",10,0,"hover")):
        element(name, radius, margin, [("", kind)])
        style.layout(name+".TFrame", [(name, {"sticky": "nswe"})])
    element("Well", 14, 0, [("", "field"), ("focus", "field")])
    style.layout("Well.TFrame", [("Well", {"sticky": "nswe"})])
    style.configure(".", font=px.font(14), background=colors["card"], foreground=colors["ink"],
                    borderwidth=0, relief="flat")
    for name, prefix, default, over, down, radius in (
            ("Key", "", "card", "hover", "selected", 19),
            ("Primary", "Action.", "blue", "blue_over", "blue_down", 19),
            ("Navigation", "Nav.", "blank", "hover", "selected", 14)):
        states = [("", default), ("disabled", "off"), ("selected focus", down),
                  ("selected", down), ("pressed", down), ("focus", over), ("active", over)]
        element(name, radius, 4, states)
        style.layout(prefix+"TButton", [(name, {"sticky": "nswe", "children": [
            ("Button.padding", {"sticky": "nswe", "children": [("Button.label", {"sticky": "nswe"})]})
        ]})])
    style.configure("TButton", font=px.font(14, bold=True), padding=px((18,14)), width=0, anchor="center")
    style.configure("Nav.TButton", foreground=colors["muted"], padding=px((16,16)), anchor="w")
    style.configure("Action.TButton", foreground="#FFFFFF")
    style.map("Action.TButton", foreground=[("disabled",colors["muted"]), ("!disabled","#FFFFFF")])
    style.configure("Danger.TButton", foreground=colors["danger"])
    style.map("Danger.TButton", foreground=[("disabled", colors["muted"]), ("!disabled",colors["danger"])])
    style.map("TButton", foreground=[("disabled", colors["muted"]), ("selected", colors["action"]),
                                     ("active", colors["action"])])
    # Ttk paints each element on an opaque backing, including transparent corners.
    for style_name in ("Rail.TFrame", "Panel.TFrame", "Header.TButton", "Header.Action.TButton",
                       "Header.Danger.TButton", "Search.TEntry"):
        style.configure(style_name, background=colors["bg"])
    for style_name in ("Brand.TFrame", "Nav.TButton", "Connection.Badge.TFrame"):
        style.configure(style_name, background=colors["rail"])
    off, on = (switch_image(root, colors, px, state) for state in (False, True))
    root.surface_images.extend((off, on))
    style.element_create("Switch", "image", off, ("selected", on))
    style.layout("Switch.TCheckbutton", [
        ("Switch", {"side": "left"}),
        ("Checkbutton.padding", {"side": "left", "children": [("Checkbutton.label", {"sticky": "w"})]})
    ])
    style.configure("Switch.TCheckbutton", padding=px((12, 0)), font=px.font(14))
    style.map("Switch.TCheckbutton", foreground=[("focus", colors["action"]), ("active", colors["action"])])
    for name in ("Entry", "Combobox"):
        content = [(name + ".textarea", {"sticky": "nswe"})]
        if name == "Combobox":
            content.insert(0, ("Combobox.downarrow", {"side": "right", "sticky": "ns"}))
        style.layout("T" + name, [("Well", {"sticky": "nswe", "children": [
            (name + ".padding", {"sticky": "nswe", "children": content})
        ]})])
        style.configure("T" + name, padding=px((16, 11)), fieldbackground=colors["input"],
                        background=colors["card"], arrowcolor=colors["muted"],
                        insertcolor=colors["ink"], arrowsize=px(14), borderwidth=0)
        style.map("T" + name, fieldbackground=[("readonly", colors["input"])],
                  selectbackground=[("readonly", colors["input"])],
                  selectforeground=[("readonly", colors["ink"])])
    style.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
    style.layout("Treeview.Heading", [("Treeheading.padding", {"sticky": "nswe", "children": [
        ("Treeheading.text", {"sticky": "we"})]})])
    style.configure("Treeview", rowheight=px(42), font=px.font(14),
                    background=colors["card"], fieldbackground=colors["card"])
    style.configure("Treeview.Heading", padding=px((6, 10)), foreground=colors["muted"], font=px.font(13, bold=True))
    style.map("Treeview", background=[("selected", colors["selection"])],
              foreground=[("selected", colors["action"])])
    style.layout("Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "nswe", "children": [
        ("Vertical.Scrollbar.thumb", {"sticky": "nswe", "expand": True})]})])
    style.configure("Vertical.TScrollbar", background=colors["selection"], troughcolor=colors["input"],
                    bordercolor=colors["input"], lightcolor=colors["selection"], darkcolor=colors["selection"],
                    arrowsize=px(8), gripcount=0)
    return style


class Card(ttk.Frame):
    def __init__(self, parent, colors, px, padding=22):
        super().__init__(parent, style="Panel.TFrame", padding=px(6 + padding))
        self.inner = tk.Frame(self, bg=colors["card"])
        self.inner.pack(fill="both", expand=True)
