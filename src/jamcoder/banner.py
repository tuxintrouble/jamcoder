"""Code > Insert banner: a text in big letters, as comment lines, e.g. for the
sections of a set (no Tk).

The letters come from a small font of our own ("block" with █, "ascii" with
#), or from pyfiglet's fonts when it is installed ("slant" is the look of
the banner of a live set).
"""

from __future__ import annotations

_GLYPHS = {
    "A": (".###.", "#...#", "#####", "#...#", "#...#"),
    "B": ("####.", "#...#", "####.", "#...#", "####."),
    "C": (".####", "#....", "#....", "#....", ".####"),
    "D": ("####.", "#...#", "#...#", "#...#", "####."),
    "E": ("#####", "#....", "####.", "#....", "#####"),
    "F": ("#####", "#....", "####.", "#....", "#...."),
    "G": (".####", "#....", "#..##", "#...#", ".####"),
    "H": ("#...#", "#...#", "#####", "#...#", "#...#"),
    "I": ("###", ".#.", ".#.", ".#.", "###"),
    "J": ("....#", "....#", "....#", "#...#", ".###."),
    "K": ("#...#", "#..#.", "###..", "#..#.", "#...#"),
    "L": ("#....", "#....", "#....", "#....", "#####"),
    "M": ("#...#", "##.##", "#.#.#", "#...#", "#...#"),
    "N": ("#...#", "##..#", "#.#.#", "#..##", "#...#"),
    "O": (".###.", "#...#", "#...#", "#...#", ".###."),
    "P": ("####.", "#...#", "####.", "#....", "#...."),
    "Q": (".###.", "#...#", "#.#.#", "#..#.", ".##.#"),
    "R": ("####.", "#...#", "####.", "#..#.", "#...#"),
    "S": (".####", "#....", ".###.", "....#", "####."),
    "T": ("#####", "..#..", "..#..", "..#..", "..#.."),
    "U": ("#...#", "#...#", "#...#", "#...#", ".###."),
    "V": ("#...#", "#...#", "#...#", ".#.#.", "..#.."),
    "W": ("#...#", "#...#", "#.#.#", "##.##", "#...#"),
    "X": ("#...#", ".#.#.", "..#..", ".#.#.", "#...#"),
    "Y": ("#...#", ".#.#.", "..#..", "..#..", "..#.."),
    "Z": ("#####", "...#.", "..#..", ".#...", "#####"),
    "0": (".###.", "#..##", "#.#.#", "##..#", ".###."),
    "1": (".#.", "##.", ".#.", ".#.", "###"),
    "2": (".###.", "#...#", "..##.", ".#...", "#####"),
    "3": ("####.", "....#", ".###.", "....#", "####."),
    "4": ("#...#", "#...#", "#####", "....#", "....#"),
    "5": ("#####", "#....", "####.", "....#", "####."),
    "6": (".###.", "#....", "####.", "#...#", ".###."),
    "7": ("#####", "....#", "...#.", "..#..", "..#.."),
    "8": (".###.", "#...#", ".###.", "#...#", ".###."),
    "9": (".###.", "#...#", ".####", "....#", ".###."),
    " ": ("...", "...", "...", "...", "..."),
    "!": ("#", "#", "#", ".", "#"),
    "?": ("###.", "...#", ".##.", "....", ".#.."),
    ".": (".", ".", ".", ".", "#"),
    ",": ("..", "..", "..", ".#", "#."),
    "-": ("...", "...", "###", "...", "..."),
    ":": (".", "#", ".", "#", "."),
    "'": ("#", "#", ".", ".", "."),
    "+": ("...", ".#.", "###", ".#.", "..."),
    "/": ("....#", "...#.", "..#..", ".#...", "#...."),
    "&": (".##..", "#..#.", ".##.#", "#..#.", ".##.#"),
    "(": (".#", "#.", "#.", "#.", ".#"),
    ")": ("#.", ".#", ".#", ".#", "#."),
}
_SPELLED = {"Ä": "AE", "Ö": "OE", "Ü": "UE", "ß": "SS"}
OWN_FONTS = {"block": "█", "ascii": "#"}
FIGLET_FONTS = ("slant", "standard", "small", "big", "banner3")


def fonts() -> list[str]:
    """Our own fonts, then pyfiglet's if it is installed."""
    try:
        import pyfiglet  # noqa: F401
    except ImportError:
        return list(OWN_FONTS)
    return [*OWN_FONTS, *FIGLET_FONTS]


def render(text: str, font: str = "block") -> list[str]:
    """The text in big letters, one string per row, no blank rows around."""
    text = " ".join(text.split())
    if not text:
        return []
    if font in OWN_FONTS:
        pixel = OWN_FONTS[font]
        word = "".join(_SPELLED.get(c, c) for c in text.upper())
        glyphs = [_GLYPHS.get(c, _GLYPHS["?"]) for c in word]
        rows = [" ".join(glyph[row] for glyph in glyphs) for row in range(5)]
        lines = [row.replace("#", pixel).replace(".", " ") for row in rows]
    else:
        import pyfiglet

        lines = pyfiglet.figlet_format(text, font=font, width=1000).splitlines()
    lines = [line.rstrip() for line in lines]
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    return lines


def as_comment(lines: list[str], frame: bool = False) -> str:
    """Comment lines; with `frame` in a box:
    #=====#  /  #   art   #  /  #=====#"""
    if not lines:
        return ""
    if not frame:
        return "\n".join(f"# {line}".rstrip() for line in lines) + "\n"
    width = max(len(line) for line in lines) + 8
    rule = "#" + "=" * width + "#"
    body = [f"#    {line.ljust(width - 4)}#" for line in lines]
    return "\n".join([rule, *body, rule]) + "\n"


def banner(text: str, font: str = "block", frame: bool = False) -> str:
    return as_comment(render(text, font), frame)
