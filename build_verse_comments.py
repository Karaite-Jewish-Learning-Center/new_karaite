#!/usr/bin/env python3
"""Build data/verse-comments.json: which commentary entries comment on each Bible verse.

The Tanakh reader uses this index to mark verses that have comments and, on a click,
to show those comments in the side panel. It is separate from data/citations.json,
which lists every place a verse is cited; that file is not touched.

Every text in the catalog's "Commentary" category is read, in catalog order, from the
list the reader shows on its Text tab (sections.text.content, else content). An entry
is placed under a verse by, in this order:
  1. a header entry ({"is_header": true, "verse_ref": "Gen 42:11–13"}), which starts a
     block; the entries after it with the same verse_ref (or none) are its comments;
  2. a comment entry's own verse_ref, when it differs from the current block's;
  3. a section_id such as "deut-1-2" or "deut-1-2-3" (Deuteronomy - Keter Torah);
  4. otherwise the entry continues the previous block (e.g. "deut-x6", which carries
     on a comment that a parashah heading interrupted). Headings ({{h2:...}}) are skipped.

Output, keyed "book:chapter:verse" like citations.json:
  {"verses": {"genesis:42:11": [{"text_id": "genesis-keter-torah",
                                  "ref": "Gen 42:11–13", "header": 20, "entries": [21]}]}}
A block on a range of verses is listed under each verse of the range.

Usage: python3 build_verse_comments.py [--site DIR] [--out FILE] [--check]
  --site   site folder (default: the site/ folder next to this script)
  --out    output file (default SITE/data/verse-comments.json)
  --check  build and compare with the existing file; exit 1 if it differs
"""
import argparse
import json
import re
import sys
from pathlib import Path

BOOKS = [
    ("genesis", ["gen", "genesis"]),
    ("exodus", ["ex", "exod", "exodus"]),
    ("leviticus", ["lev", "leviticus"]),
    ("numbers", ["num", "numbers"]),
    ("deuteronomy", ["deut", "deuteronomy"]),
]
BOOK_ID = {alias: book for book, aliases in BOOKS for alias in aliases}
BOOK_ORDER = {book: n for n, (book, _) in enumerate(BOOKS)}
BOOK_ABBR = {"genesis": "Gen", "exodus": "Exod", "leviticus": "Lev", "numbers": "Num", "deuteronomy": "Deut"}

VERSE_REF = re.compile(r"^([A-Za-z]+)\.?\s+(\d+):(\d+)(?:\s*[-–]\s*(\d+))?$")
SECTION_ID = re.compile(r"^([a-z]+)-(\d+)-(\d+)(?:-(\d+))?$")
HEADING = re.compile(r"^\{\{h\d:")


def parse_ref(ref):
    """'Gen 42:11–13' -> ('genesis', 42, 11, 13); None if it is not a verse reference."""
    m = VERSE_REF.match((ref or "").strip())
    if not m or m.group(1).lower() not in BOOK_ID:
        return None
    first = int(m.group(3))
    return BOOK_ID[m.group(1).lower()], int(m.group(2)), first, int(m.group(4) or first)


def parse_section_id(section_id):
    m = SECTION_ID.match(section_id or "")
    if not m or m.group(1) not in BOOK_ID:
        return None
    first = int(m.group(3))
    return BOOK_ID[m.group(1)], int(m.group(2)), first, int(m.group(4) or first)


def ref_label(parsed):
    book, chapter, first, last = parsed
    verses = f"{first}–{last}" if last != first else f"{first}"
    return f"{BOOK_ABBR[book]} {chapter}:{verses}"


def text_tab_content(data):
    """The list renderText shows on the Text tab."""
    sections = data.get("sections") or {}
    if sections and sections.get("text"):
        return sections["text"].get("content") or []
    return data.get("content") or []


def blocks_of(content):
    """Yield (parsed_ref, label, header_index, [entry indices]) for each comment block."""
    block = None
    for i, entry in enumerate(content):
        english = entry.get("english") or ""
        if entry.get("is_header"):
            parsed = parse_ref(entry.get("verse_ref"))
            if block:
                yield block
            block = (parsed, entry.get("verse_ref"), i, []) if parsed else None
            continue
        if HEADING.match(english) and not (entry.get("hebrew") or "").strip():
            continue
        parsed = parse_ref(entry.get("verse_ref"))
        if parsed and block and parsed == block[0]:
            block[3].append(i)
            continue
        if parsed is None:
            parsed = parse_section_id(entry.get("section_id"))
        if parsed:
            if block:
                yield block
            block = (parsed, entry.get("verse_ref") or ref_label(parsed), None, [i])
            continue
        if block:
            block[3].append(i)
    if block:
        yield block


def build(site):
    catalog = json.loads((site / "data" / "catalog.json").read_text(encoding="utf-8"))
    verses = {}
    counts = {}
    for texts in (catalog.get("Commentary") or {}).values():
        for item in texts:
            path = site / "data" / "texts" / f"{item['id']}.json"
            if not path.exists():
                continue
            data = json.loads(path.read_text(encoding="utf-8"))
            n = 0
            for parsed, label, header, entries in blocks_of(text_tab_content(data)):
                if not entries:
                    continue
                book, chapter, first, last = parsed
                for verse in range(first, last + 1):
                    verses.setdefault(f"{book}:{chapter}:{verse}", []).append(
                        {"text_id": item["id"], "ref": label, "header": header, "entries": entries})
                n += len(entries)
            counts[item["id"]] = n

    def order(key):
        book, chapter, verse = key.split(":")
        return BOOK_ORDER.get(book, 99), int(chapter), int(verse)

    return {"verses": {k: verses[k] for k in sorted(verses, key=order)}}, counts


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--site", default=str(Path(__file__).resolve().parent / "site"))
    ap.add_argument("--out")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    site = Path(args.site)
    out = Path(args.out) if args.out else site / "data" / "verse-comments.json"
    index, counts = build(site)
    text = json.dumps(index, ensure_ascii=False, indent=2) + "\n"
    for text_id, n in counts.items():
        print(f"{text_id}: {n} comment entries")
    print(f"{len(index['verses'])} verses with comments")
    if args.check:
        same = out.exists() and out.read_text(encoding="utf-8") == text
        print("up to date" if same else f"{out} differs")
        sys.exit(0 if same else 1)
    out.write_text(text, encoding="utf-8")
    print(f"wrote {out} ({len(text.encode('utf-8')):,} bytes)")


if __name__ == "__main__":
    main()
