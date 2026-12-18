"""Build the fonts used by the PDF price list (developer tool, not needed to run the project).

reportlab cannot apply OpenType features, and in Fira Sans the default digits are proportional.
The design system asks for tabular figures in amounts (docs/design.md, section 4), so this script
takes the original TTF files of Fira Sans and points the characters 0-9 at the font's own tabular
glyphs (the ones the "tnum" feature selects). Nothing else is changed except that the digital
signature (DSIG), which a modification invalidates, is dropped.

Usage (needs `pip install fonttools`):

    python scripts/make_pdf_fonts.py <folder with FiraSans-Regular.ttf and FiraSans-SemiBold.ttf>

The originals come from https://github.com/google/fonts/tree/main/ofl/firasans (SIL OFL 1.1).
The result goes to static/fonts/pdf/.
"""

import sys
from pathlib import Path

from fontTools.ttLib import TTFont

WEIGHTS = ("Regular", "SemiBold")
OUT_DIR = Path(__file__).resolve().parent.parent / "static" / "fonts" / "pdf"


def tabular_digit_glyphs(font: TTFont) -> dict[int, str]:
    """Code point of each digit -> name of its tabular glyph, read from the "tnum" lookups."""
    gsub = font["GSUB"].table
    lookup_ids = {
        index
        for record in gsub.FeatureList.FeatureRecord
        if record.FeatureTag == "tnum"
        for index in record.Feature.LookupListIndex
    }
    substitutions: dict[str, str] = {}
    for index in lookup_ids:
        for subtable in gsub.LookupList.Lookup[index].SubTable:
            substitutions.update(getattr(subtable, "mapping", {}))
    cmap = font.getBestCmap()
    result = {}
    for code in range(ord("0"), ord("9") + 1):
        glyph = substitutions.get(cmap[code])
        if glyph is None:
            raise SystemExit(f"No tabular glyph for {chr(code)!r}")
        result[code] = glyph
    return result


def build(source: Path, target: Path) -> None:
    font = TTFont(source)
    digits = tabular_digit_glyphs(font)
    for table in font["cmap"].tables:
        for code, glyph in digits.items():
            if code in table.cmap:
                table.cmap[code] = glyph
    if "DSIG" in font:
        del font["DSIG"]
    font.save(target)


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    source_dir = Path(sys.argv[1])
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for weight in WEIGHTS:
        target = OUT_DIR / f"FiraSansTnum-{weight}.ttf"
        build(source_dir / f"FiraSans-{weight}.ttf", target)
        print("written", target)


if __name__ == "__main__":
    main()
