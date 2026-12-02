"""Build the DaVinci engine guide PDF.

    python docs/engine-guide/build.py

Needs: markdown, pygments, pypdf (pip) and Playwright with Chromium. Steps:
  1. Markdown chapters in src/ -> HTML, with Appendix A (perft table, from
     reference/perft_table.txt) and Appendix E (reference/minichess.cpp and
     reference/see_test.cpp) generated from the tested files.
  2. Render to PDF with Chromium (page numbers in the footer, PDF outline).
  3. Find each chapter's page in the PDF and render again with page numbers in
     the table of contents.
"""

import html
import re
import subprocess
import sys
from pathlib import Path

import markdown
from pygments.formatters import HtmlFormatter

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
OUT_PDF = HERE / "DaVinci-Engine-Guide.pdf"
BUILD = HERE / "build"

PERFT_NAMES = {
    "start": ("Initial position", "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"),
    "kiwipete": ("Kiwipete", "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1"),
    "pos3": ("Position 3 (en passant pins)", "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1"),
    "pos4": ("Position 4 (promotions, castling)", "r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1"),
    "pos4m": ("Position 4, colour-mirrored", "r2q1rk1/pP1p2pp/Q4n2/bbp1p3/Np6/1B3NBn/pPPP1PPP/R3K2R b KQ - 0 1"),
    "pos5": ("Position 5 (promotion with check)", "rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8"),
    "pos6": ("A quiet middlegame", "r4rk1/1pp1qppp/p1np1n2/2b1p1B1/2B1P3/P1NP1N2/1PP1QPPP/R4RK1 w - - 0 10"),
}


def appendix_a() -> str:
    rows = {}
    for line in (HERE / "reference" / "perft_table.txt").read_text().splitlines():
        name, depth, mine, patricia = line.split("|")
        assert mine == patricia, f"perft mismatch in {line}"
        rows.setdefault(name, []).append((int(depth), int(mine)))
    out = ["# Appendix A: Perft reference", "",
           "Every count below was computed for this guide by **minichess** (Appendix E) and **Patricia 5.1**, "
           "and the two agree on all of them; depths 1 to 3 were also checked against python-chess. "
           "Positions 1 to 5 are the well-known test positions from the Chess Programming Wiki's *Perft Results* page "
           "(their values match the published ones); position 4m is position 4 with colours mirrored, which must give "
           "identical counts.", ""]
    for key, (title, fen) in PERFT_NAMES.items():
        out += [f"## {title}", "", f"`{fen}`", "", "| Depth | Nodes |", "|---:|---:|"]
        out += [f"| {d} | {n:,} |" for d, n in rows[key]]
        out.append("")
    out += ["A perft suite file for chapter 7's runner, one line per position (FEN; depth; nodes):", "", "```text"]
    for key, (title, fen) in PERFT_NAMES.items():
        d, n = rows[key][-1] if rows[key][-1][1] < 20_000_000 else [r for r in rows[key] if r[1] < 20_000_000][-1]
        out.append(f"{fen};{d};{n}")
    out += ["```", ""]
    return "\n".join(out)


def appendix_e() -> str:
    src = (HERE / "reference" / "minichess.cpp").read_text()
    see = (HERE / "reference" / "see_test.cpp").read_text()
    return "\n".join([
        "# Appendix E: minichess, the reference engine", "",
        "The complete, tested source (`docs/engine-guide/reference/minichess.cpp`). Build with "
        "`clang++ -O2 -std=c++20 -o minichess minichess.cpp`, or with sanitizers for debugging. "
        "Usage: `./minichess perft \"<FEN>\" <depth>`, or run it with no arguments for UCI. "
        "It is perft-correct on Appendix A, sanitizer-clean, and plays legal games under a referee; "
        "it is deliberately weak (no transposition table, no pruning, toy evaluation).", "",
        "```cpp", src.rstrip(), "```", "",
        "## The SEE test (chapter 11)", "",
        "`docs/engine-guide/reference/see_test.cpp` compiles chapter 11's SEE function against minichess and checks "
        "the six cases in chapter 11's table: `clang++ -O1 -std=c++20 -o see_test see_test.cpp && ./see_test`.", "",
        "```cpp", see.rstrip(), "```", "",
    ])


CSS = """
@page { size: A4; margin: 20mm 18mm 22mm 18mm; }
:root { --ink: #1d1a16; --muted: #6b6257; --accent: #7a4b25; --rule: #d9cfc2; --code-bg: #f7f3ec; }
html { font-family: "Charter", "Bitstream Charter", "Caladea", Georgia, serif; font-size: 10.4pt; color: var(--ink); line-height: 1.45; }
body { margin: 0; }
h1, h2, h3 { font-family: "Inter", "Liberation Sans", sans-serif; color: var(--ink); line-height: 1.2; font-feature-settings: "calt" 0, "liga" 0; }
th, .toc, .cover { font-feature-settings: "calt" 0, "liga" 0; }
h1 { font-size: 22pt; margin: 0 0 6mm; padding-top: 2mm; border-bottom: 2px solid var(--accent); padding-bottom: 3mm; break-before: page; }
h1 .chapno { display: block; font-size: 10pt; letter-spacing: 2px; text-transform: uppercase; color: var(--accent); margin-bottom: 2mm; }
h2 { font-size: 14pt; margin: 7mm 0 2mm; color: var(--accent); break-after: avoid; }
h3 { font-size: 11.5pt; margin: 5mm 0 2mm; break-after: avoid; }
p, li { orphans: 3; widows: 3; }
a { color: var(--accent); text-decoration: none; }
code, pre { font-variant-ligatures: none; font-feature-settings: "liga" 0, "calt" 0, "dlig" 0; }
code { font-family: "JetBrains Mono", "DejaVu Sans Mono", monospace; font-size: 8.6pt; background: var(--code-bg); padding: 0.5px 3px; border-radius: 3px; }
pre { background: var(--code-bg); border: 1px solid var(--rule); border-left: 3px solid var(--accent); border-radius: 4px; padding: 3mm 3.5mm; font-size: 8pt; line-height: 1.38; white-space: pre-wrap; word-break: break-word; }
pre code { background: none; padding: 0; font-size: inherit; }
.codehilite { background: none; }
table { border-collapse: collapse; margin: 3mm 0 4mm; width: 100%; font-size: 9.2pt; break-inside: auto; }
th, td { border-bottom: 1px solid var(--rule); padding: 1.6mm 2.2mm; text-align: left; vertical-align: top; }
th { font-family: "Inter", "Liberation Sans", sans-serif; font-size: 8.6pt; text-transform: uppercase; letter-spacing: 0.4px; color: var(--muted); border-bottom: 1.5px solid var(--accent); }
tr { break-inside: avoid; }
td:first-child { white-space: normal; }
blockquote { margin: 3mm 0; padding: 1mm 4mm; border-left: 3px solid var(--rule); color: var(--muted); }
.cover { height: 250mm; display: flex; flex-direction: column; align-items: center; justify-content: center; text-align: center; break-after: page; }
.cover img { width: 92mm; height: 92mm; border-radius: 4px; box-shadow: 0 2px 10px rgba(0,0,0,0.15); }
.cover .title { font-family: "Inter", "Liberation Sans", sans-serif; font-size: 30pt; font-weight: 700; margin-top: 12mm; color: var(--ink); }
.cover .subtitle { font-size: 14pt; color: var(--accent); margin-top: 3mm; font-style: italic; }
.cover .meta { margin-top: 16mm; color: var(--muted); font-size: 10pt; line-height: 1.7; }
.toc h1 { break-before: auto; }
.mk { font-size: 1px; color: transparent; font-family: "DejaVu Sans Mono", monospace; }
.toc ol { list-style: none; padding: 0; margin: 0; }
.toc li { display: flex; align-items: baseline; padding: 1.3mm 0; border-bottom: 1px dotted var(--rule); font-size: 10.4pt; }
.toc li .no { width: 22mm; color: var(--accent); font-family: "Inter", "Liberation Sans", sans-serif; font-size: 9pt; }
.toc li .t { flex: 1; }
.toc li .pg { width: 12mm; text-align: right; font-family: "Inter", "Liberation Sans", sans-serif; color: var(--muted); }
.toc li.part { border-bottom: none; padding-top: 4mm; font-family: "Inter", "Liberation Sans", sans-serif; font-weight: 700; font-size: 9pt; letter-spacing: 1px; text-transform: uppercase; color: var(--muted); }
"""

PARTS = {1: "Foundations", 4: "Move generation", 8: "Protocol", 9: "Search", 15: "Evaluation",
         17: "Engineering", 21: "Roadmap", 100: "Appendices"}


def build_html(page_numbers: dict[str, int] | None) -> str:
    sources = sorted((HERE / "src").glob("*.md"))
    chunks = [p.read_text() for p in sources]
    # Front matter (00) stays unnumbered; chapters 01..21; appendices: A (generated), B-D (file), E (generated).
    front, chapters, bcd = chunks[0], chunks[1:-1], chunks[-1]
    md_text = "\n\n".join([front, *chapters, appendix_a(), bcd, appendix_e()])

    md = markdown.Markdown(extensions=["tables", "fenced_code", "codehilite", "sane_lists", "attr_list"],
                           extension_configs={"codehilite": {"guess_lang": False, "css_class": "codehilite"}})
    body = md.convert(md_text)

    # Number chapters and build the TOC.
    toc, chapter_no = [], 0
    def number(match):
        nonlocal chapter_no
        title = re.sub(r"<[^>]+>", "", match.group(1))
        if title.startswith("Appendix"):
            label, anchor = title.split(":")[0], "app-" + title.split(":")[0].split()[-1].lower()
            text = title.split(":", 1)[1].strip()
            kind = "appendix"
        elif title == "How to use this guide":
            label, anchor, text, kind = "", "front", title, "front"
        else:
            chapter_no += 1
            label, anchor, text, kind = f"Chapter {chapter_no}", f"ch{chapter_no}", title, "chapter"
        toc.append((label, text, anchor, kind, chapter_no))
        chapno = f'<span class="chapno">{label}</span>' if label else ""
        shown = html.escape(text) if kind == "appendix" else match.group(1)
        return f'<h1 id="{anchor}"><span class="mk">qqmark{anchor}qqend</span>{chapno}{shown}</h1>'
    body = re.sub(r"<h1>(.*?)</h1>", number, body)

    items, seen_parts = [], set()
    for label, text, anchor, kind, no in toc:
        part_key = 100 if kind == "appendix" else no
        if kind != "front" and part_key in PARTS and part_key not in seen_parts:
            seen_parts.add(part_key)
            items.append(f'<li class="part">{PARTS[part_key]}</li>')
        pg = "" if page_numbers is None else str(page_numbers.get(anchor, ""))
        items.append(f'<li><span class="no">{html.escape(label)}</span><span class="t"><a href="#{anchor}">'
                     f'{html.escape(text)}</a></span><span class="pg">{pg}</span></li>')

    cover_img = (REPO / "assets" / "davinci.png").as_uri()
    cover = f"""
<section class="cover">
  <img src="{cover_img}" alt="">
  <div class="title">Building Your Own Chess Engine</div>
  <div class="subtitle">The offline field manual for DaVinci, phase 2</div>
  <div class="meta">From an empty folder to an NNUE engine that plugs into DaVinci<br>
  Bitboards · Search · Evaluation · Testing · UCI<br>
  With minichess, a tested reference engine, and a verified perft table</div>
</section>"""
    toc_html = f'<section class="toc"><h1 id="contents">Contents</h1><ol>{"".join(items)}</ol></section>'
    pyg = HtmlFormatter(style="friendly").get_style_defs(".codehilite")
    return (f"<!doctype html><html><head><meta charset='utf-8'><title>Building Your Own Chess Engine</title>"
            f"<style>{CSS}\n{pyg}\n.codehilite pre {{ background: var(--code-bg); }}</style></head>"
            f"<body>{cover}{toc_html}{body}</body></html>")


def render(html_text: str, pdf_path: Path) -> None:
    BUILD.mkdir(exist_ok=True)
    html_path = BUILD / "guide.html"
    html_path.write_text(html_text, encoding="utf-8")
    script = BUILD / "render.js"
    script.write_text("""
const { chromium } = require('playwright');
(async () => {
  const [src, out] = process.argv.slice(2);
  const browser = await chromium.launch();
  const page = await browser.newPage();
  await page.goto('file://' + src, { waitUntil: 'load' });
  await page.pdf({
    path: out, format: 'A4', printBackground: true, outline: true, tagged: true,
    displayHeaderFooter: true,
    headerTemplate: '<div></div>',
    footerTemplate: '<div style="width:100%;font-size:8px;color:#8a7f72;font-family:Inter,sans-serif;padding:0 18mm;display:flex;justify-content:space-between;"><span>Building Your Own Chess Engine</span><span class="pageNumber"></span></div>',
    margin: { top: '18mm', bottom: '20mm', left: '18mm', right: '18mm' },
  });
  await browser.close();
})();
""")
    subprocess.run(["node", str(script), str(html_path), str(pdf_path)], check=True)


def find_pages(pdf_path: Path) -> dict[str, int]:
    from pypdf import PdfReader
    reader = PdfReader(str(pdf_path))
    texts = [page.extract_text() or "" for page in reader.pages]
    found = {}
    # Each chapter heading carries an invisible marker "qqmark<anchor>qqend" (see number() above).
    for i, text in enumerate(texts):
        for m in re.finditer(r"qqmark([a-z0-9-]+?)qqend", text):
            found.setdefault(m.group(1), i + 1)
    return found


def main() -> int:
    first = BUILD / "pass1.pdf"
    render(build_html(None), first)
    pages = find_pages(first)
    render(build_html(pages), OUT_PDF)
    final = find_pages(OUT_PDF)
    if final != pages:
        print("warning: page numbers shifted between passes", file=sys.stderr)
    from pypdf import PdfReader
    print(f"{OUT_PDF.relative_to(REPO)}: {len(PdfReader(str(OUT_PDF)).pages)} pages; "
          f"{len(pages)} chapters/appendices located")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
