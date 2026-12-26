"""Small, stretchable Tk surfaces. No image files, third-party packages or web fonts."""
import math
import tkinter as tk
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

    def font(self, size, latin=False):
        return (LATIN if latin else FONT, -self(size))


BASE = "#e0e5ec"
LIGHT = dict(bg=BASE, card=BASE, input=BASE, ink="#3d4451", muted="#566174",
             accent="#6d5dfc", action="#5141bd", accent_ink="#ffffff",
             selection="#d1d9e6", green="#4ecdc4", danger="#ff6b6b")
DARK = dict(bg="#171923", card="#232633", input="#191c28", ink="#eceef6", muted="#b0b7c9",
            accent="#b6adff", action="#c5bfff", accent_ink="#171923",
            selection="#393952", green="#4ecdc4", danger="#ff8585")


def rgb(color):
    return bytes.fromhex(color[1:])


def mix(a, b, weight):
    return bytes(round(x + (y - x) * weight) for x, y in zip(a, b))


def surface(root, colors, radius, margin, kind, px, focus=False):
    """Sample just the corners and one stretchable row/column of a rounded rectangle."""
    dark = colors is DARK
    inset = kind in ("field", "pressed")
    offset = px(4 if kind in ("hover", "pressed") else 8)
    radius, margin = px(radius), px(margin)
    edge = radius + margin
    # Tk tiles the middle patch. A one-pixel centre would require hundreds
    # of thousands of separate bitmap copies at every window resize.
    tile = 64
    side = edge * 2 + tile
    base = rgb(colors["bg"])
    shade, light = rgb("#b8bcc2"), rgb("#ffffff")
    accent = rgb(colors["accent"])
    if focus and inset:
        shade = mix(base, accent, .30)
    fill = base
    if dark:
        fill = rgb(colors[{"field": "input", "pressed": "selection", "hover": "selection"}.get(kind, "card")])

    def distance(x, y):
        dx, dy = abs(x) - edge, abs(y) - edge
        return math.hypot(max(dx, 0), max(dy, 0)) + min(max(dx, dy), 0) - radius

    def blur(x, y):
        return .5 * math.erfc(distance(x, y) / (offset * math.sqrt(2)))

    pixels = bytearray(f"P6\n{side} {side}\n255\n".encode())
    # Sample the straight parts far enough from the corners to keep them flat.
    samples = [i + .5 for i in range(-2 * edge, -edge)] + [0] + [
        i + .5 for i in range(edge, 2 * edge)]
    for y in samples:
        row = bytearray()
        for x in samples:
            d = distance(x, y)
            inside = min(1, max(0, .5 - d))
            inner, outer = fill, base
            if not dark:
                if inset:
                    inner = mix(inner, light, 1 - blur(x + offset, y + offset))
                    inner = mix(inner, shade, 1 - blur(x - offset, y - offset))
                    # Blend into the native text area before its rectangular edge.
                    inner = mix(base, inner, min(1, max(0, (d + px(12)) / px(8))))
                else:
                    # Fade the shadow tail before the next control begins.
                    fade = min(1, max(0, (margin - d) / (margin * .48)))
                    outer = mix(outer, light, fade * blur(x + offset, y + offset))
                    outer = mix(outer, shade, fade * blur(x - offset, y - offset))
            color = mix(outer, inner, inside)
            if focus and margin:
                color = mix(color, accent, min(1, max(0, px(1) + .5 - abs(d - px(4)))))
            elif focus and dark and abs(d) < 1.5:
                color = accent
            row.extend(color * (tile if x == 0 else 1))
        pixels.extend(row * (tile if y == 0 else 1))
    return tk.PhotoImage(master=root, data=bytes(pixels), format="PPM"), edge


def switch_image(root, colors, px, on):
    """Render the track and circular thumb at the window's native resolution."""
    width, height = px(56), px(32)
    radius = height / 2
    thumb_x = width - radius if on else radius
    base = rgb(colors["card"])
    shadow = rgb("#b8bcc2" if colors is LIGHT else colors["input"])
    highlight = rgb("#ffffff" if colors is LIGHT else colors["selection"])
    thumb = rgb(colors["accent"] if on else colors["card"])
    pixels = bytearray(f"P6\n{width} {height}\n255\n".encode())
    for row in range(height):
        y = row + .5 - radius
        for col in range(width):
            x = col + .5
            dx = x - min(max(x, radius), width - radius)
            depth = radius - math.hypot(dx, y)
            tone = shadow if dx + y < 0 else highlight
            track = mix(base, tone, max(0, 1 - max(depth, 0) / px(10)))
            track = mix(base, track, min(1, max(0, depth + .5)))
            distance = math.hypot(x - thumb_x, y)
            if depth > 0:
                shade = shadow if x - thumb_x + y > 0 else highlight
                track = mix(track, shade, max(0, 1 - abs(distance - px(12)) / px(4)))
            pixels.extend(mix(track, thumb, min(1, max(0, px(12) + .5 - distance))))
    return tk.PhotoImage(master=root, data=bytes(pixels), format="PPM")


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

    element("Panel", 24, 16, [("", "card")])
    element("Well", 16, 0, [("", "field"), ("focus", "field")])
    element("Key", 16, 8, [("", "raised"), ("disabled", "pressed"), ("pressed focus", "pressed"),
                            ("pressed", "pressed"), ("selected focus", "pressed"),
                            ("selected", "pressed"), ("active focus", "hover"),
                            ("focus", "raised"), ("active", "hover")])
    style.layout("Panel.TFrame", [("Panel", {"sticky": "nswe"})])
    style.layout("Well.TFrame", [("Well", {"sticky": "nswe"})])
    style.layout("Key.TFrame", [("Key", {"sticky": "nswe"})])
    style.layout("TButton", [("Key", {"sticky": "nswe", "children": [
        ("Button.padding", {"sticky": "nswe", "children": [("Button.label", {"sticky": "nswe"})]})
    ]})])
    style.configure(".", font=px.font(14), background=colors["card"], foreground=colors["ink"],
                    borderwidth=0, relief="flat")
    style.configure("TButton", font=px.font(14), padding=px((24, 19)), width=0, anchor="center")
    off, on = (switch_image(root, colors, px, state) for state in (False, True))
    root.surface_images.extend((off, on))
    style.element_create("Switch", "image", off, ("selected", on))
    style.layout("Switch.TCheckbutton", [
        ("Switch", {"side": "left"}),
        ("Checkbutton.padding", {"side": "left", "children": [("Checkbutton.label", {"sticky": "w"})]})
    ])
    style.configure("Switch.TCheckbutton", padding=px((12, 0)), font=px.font(14))
    style.map("Switch.TCheckbutton", foreground=[("focus", colors["action"]), ("active", colors["action"])])
    style.configure("Action.TButton", foreground=colors["action"])
    style.configure("Danger.TButton", foreground=colors["danger"])
    style.map("TButton", foreground=[("disabled", colors["muted"]), ("selected", colors["action"]),
                                     ("active", colors["action"])])
    for name in ("Entry", "Combobox"):
        content = [(name + ".textarea", {"sticky": "nswe"})]
        if name == "Combobox":
            content.insert(0, ("Combobox.downarrow", {"side": "right", "sticky": "ns"}))
        style.layout("T" + name, [("Well", {"sticky": "nswe", "children": [
            (name + ".padding", {"sticky": "nswe", "children": content})
        ]})])
        style.configure("T" + name, padding=px((16, 11)), fieldbackground=colors["input"],
                        background=colors["input"], arrowcolor=colors["muted"],
                        insertcolor=colors["ink"], arrowsize=px(14), borderwidth=0)
        style.map("T" + name, fieldbackground=[("readonly", colors["input"])],
                  selectbackground=[("readonly", colors["input"])],
                  selectforeground=[("readonly", colors["ink"])])
    style.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
    style.layout("Treeview.Heading", [("Treeheading.padding", {"sticky": "nswe", "children": [
        ("Treeheading.text", {"sticky": "we"})]})])
    style.configure("Treeview", rowheight=px(36), font=px.font(14),
                    background=colors["card"], fieldbackground=colors["card"])
    style.configure("Treeview.Heading", padding=px((6, 8)), foreground=colors["muted"], font=px.font(13))
    style.map("Treeview", background=[("selected", colors["selection"])],
              foreground=[("selected", colors["action"])])
    style.layout("Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "nswe", "children": [
        ("Vertical.Scrollbar.thumb", {"sticky": "nswe", "expand": True})]})])
    style.configure("Vertical.TScrollbar", background=colors["selection"], troughcolor=colors["input"],
                    bordercolor=colors["input"], lightcolor=colors["selection"], darkcolor=colors["selection"],
                    arrowsize=px(8), gripcount=0)
    return style


class Card(ttk.Frame):
    def __init__(self, parent, colors, px, padding=32):
        super().__init__(parent, style="Panel.TFrame", padding=px(16 + padding))
        self.inner = tk.Frame(self, bg=colors["card"])
        self.inner.pack(fill="both", expand=True)
