"""PDF Text Editor - upload a PDF, click any line of text, change it, download.

Run:  python app.py   then open http://127.0.0.1:5000
"""
import os
import shutil
import uuid
from collections import Counter

import pymupdf as fitz  # PyMuPDF
from flask import Flask, jsonify, request, send_file, send_from_directory, abort

BASE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(BASE, "workspace")
os.makedirs(WORK, exist_ok=True)

app = Flask(__name__, static_folder=os.path.join(BASE, "static"))
app.config["MAX_CONTENT_LENGTH"] = 100 * 1024 * 1024  # 100 MB


# ---------------------------------------------------------------- helpers
def doc_dir(doc_id):
    if not doc_id or not all(c in "0123456789abcdef" for c in doc_id):
        abort(400)
    d = os.path.join(WORK, doc_id)
    if not os.path.isdir(d):
        abort(404)
    return d


def versions(doc_id):
    d = doc_dir(doc_id)
    files = sorted(f for f in os.listdir(d) if f.startswith("v") and f.endswith(".pdf"))
    return d, files


def current_path(doc_id):
    d, files = versions(doc_id)
    return os.path.join(d, files[-1])


def new_version_path(doc_id):
    d, files = versions(doc_id)
    n = int(files[-1][1:-4]) + 1
    return os.path.join(d, f"v{n:04d}.pdf")


def int_to_rgb(c):
    return ((c >> 16) & 255) / 255, ((c >> 8) & 255) / 255, (c & 255) / 255


def rgb_to_hex(rgb):
    return "#%02x%02x%02x" % tuple(int(round(v * 255)) for v in rgb)


def hex_to_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def pick_font(bold, italic, family):
    """Map to a PDF base-14 font (always available, supports Latin-1 / accents)."""
    table = {
        "sans": {(0, 0): "helv", (1, 0): "hebo", (0, 1): "heit", (1, 1): "hebi"},
        "serif": {(0, 0): "tiro", (1, 0): "tibo", (0, 1): "tiit", (1, 1): "tibi"},
        "mono": {(0, 0): "cour", (1, 0): "cobo", (0, 1): "coit", (1, 1): "cobi"},
    }
    return table.get(family, table["sans"])[(int(bool(bold)), int(bool(italic)))]


def guess_family(font_name, flags):
    n = font_name.lower()
    if flags & 8 or any(k in n for k in ("courier", "mono", "consol")):
        return "mono"
    if flags & 4 or any(k in n for k in ("times", "serif", "roman", "georgia", "garamond", "cambria")):
        if "sans" not in n:
            return "serif"
    return "sans"


def background_color(page, rect):
    """Most common colour on the border of the rect = the paper colour behind the text."""
    try:
        pix = page.get_pixmap(clip=rect, dpi=72, alpha=False)
        w, h = pix.width, pix.height
        if w < 2 or h < 2:
            return (1, 1, 1)
        pts = [(x, 0) for x in range(w)] + [(x, h - 1) for x in range(w)] + \
              [(0, y) for y in range(h)] + [(w - 1, y) for y in range(h)]
        col = Counter(pix.pixel(x, y) for x, y in pts).most_common(1)[0][0]
        return tuple(v / 255 for v in col[:3])
    except Exception:
        return (1, 1, 1)


def page_lines(page):
    """Return every text line on the page with position and style info."""
    out = []
    data = page.get_text("dict", flags=fitz.TEXT_PRESERVE_WHITESPACE)
    for b in data["blocks"]:
        if b.get("type") != 0:
            continue
        for l in b["lines"]:
            spans = [s for s in l["spans"] if s["text"].strip()]
            if not spans:
                continue
            if l["dir"] != (1.0, 0.0):  # skip rotated text
                continue
            text = "".join(s["text"] for s in l["spans"]).strip()
            s0 = max(spans, key=lambda s: len(s["text"]))
            r = fitz.Rect(spans[0]["bbox"])
            for s in spans[1:]:
                r |= fitz.Rect(s["bbox"])
            flags = s0["flags"]
            name = s0["font"]
            out.append({
                "id": len(out),
                "text": text,
                "bbox": [round(v, 2) for v in r],
                "origin": [round(spans[0]["origin"][0], 2), round(s0["origin"][1], 2)],
                "size": round(s0["size"], 2),
                "font": name,
                "family": guess_family(name, flags),
                "bold": bool(flags & 16) or "bold" in name.lower(),
                "italic": bool(flags & 2) or "italic" in name.lower() or "oblique" in name.lower(),
                "color": rgb_to_hex(int_to_rgb(s0["color"])),
            })
    return out


def write_text(page, origin, text, size, fontname, color, max_width=None):
    if max_width:
        width = fitz.get_text_length(text, fontname=fontname, fontsize=size)
        if width > max_width:
            size = max(size * max_width / width, 3)
    page.insert_text(origin, text, fontsize=size, fontname=fontname, color=color)


# ---------------------------------------------------------------- routes
@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.post("/api/upload")
def upload():
    f = request.files.get("file")
    if not f:
        return jsonify(error="No file sent"), 400
    doc_id = uuid.uuid4().hex
    d = os.path.join(WORK, doc_id)
    os.makedirs(d)
    path = os.path.join(d, "v0000.pdf")
    f.save(path)
    try:
        with fitz.open(path) as doc:
            if doc.needs_pass:
                raise ValueError("This PDF is password-protected.")
            pages = [{"w": p.rect.width, "h": p.rect.height} for p in doc]
    except Exception as e:
        shutil.rmtree(d, ignore_errors=True)
        return jsonify(error=f"Could not open PDF: {e}"), 400
    name = os.path.splitext(f.filename or "document")[0]
    with open(os.path.join(d, "name.txt"), "w", encoding="utf-8") as fh:
        fh.write(name)
    return jsonify(id=doc_id, name=name, pages=pages)


@app.get("/api/doc/<doc_id>/info")
def info(doc_id):
    d, files = versions(doc_id)
    with fitz.open(current_path(doc_id)) as doc:
        pages = [{"w": p.rect.width, "h": p.rect.height} for p in doc]
    return jsonify(pages=pages, version=len(files) - 1)


@app.get("/api/doc/<doc_id>/page/<int:pno>.png")
def page_image(doc_id, pno):
    zoom = min(max(float(request.args.get("zoom", 1.5)), 0.5), 4)
    with fitz.open(current_path(doc_id)) as doc:
        if not 0 <= pno < len(doc):
            abort(404)
        pix = doc[pno].get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        out = os.path.join(doc_dir(doc_id), f"render_{pno}.png")
        pix.save(out)
    resp = send_file(out, mimetype="image/png")
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.get("/api/doc/<doc_id>/page/<int:pno>/lines")
def lines(doc_id, pno):
    with fitz.open(current_path(doc_id)) as doc:
        if not 0 <= pno < len(doc):
            abort(404)
        return jsonify(page_lines(doc[pno]))


@app.post("/api/doc/<doc_id>/edit")
def edit(doc_id):
    """Body: {page, action: 'replace'|'add', bbox?, origin, text, size, color, family, bold, italic, fit}"""
    body = request.get_json(force=True)
    pno = int(body["page"])
    src = current_path(doc_id)
    doc = fitz.open(src)
    try:
        page = doc[pno]
        text = str(body.get("text", ""))
        size = float(body.get("size", 11))
        color = hex_to_rgb(body.get("color", "#000000"))
        font = pick_font(body.get("bold"), body.get("italic"), body.get("family", "sans"))
        origin = fitz.Point(*body["origin"])

        max_width = None
        if body.get("action") == "replace":
            rect = fitz.Rect(body["bbox"])
            max_width = rect.width if body.get("fit") else None
            bg = background_color(page, rect + (-1, -1, 1, 1))
            # shrink vertically a little so neighbouring lines are not touched
            pad = rect.height * 0.15
            red = fitz.Rect(rect.x0 - 0.5, rect.y0 + pad, rect.x1 + 0.5, rect.y1 - pad)
            page.add_redact_annot(red, fill=bg)
            page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE,
                                  graphics=getattr(fitz, "PDF_REDACT_LINE_ART_NONE", 0))

        if text.strip():
            write_text(page, origin, text, size, font, color, max_width)

        out = new_version_path(doc_id)
        doc.save(out, garbage=3, deflate=True)
    finally:
        doc.close()
    return jsonify(ok=True)


@app.post("/api/doc/<doc_id>/undo")
def undo(doc_id):
    d, files = versions(doc_id)
    if len(files) > 1:
        os.remove(os.path.join(d, files[-1]))
    return jsonify(version=max(len(files) - 2, 0))


@app.get("/api/doc/<doc_id>/download")
def download(doc_id):
    d = doc_dir(doc_id)
    try:
        with open(os.path.join(d, "name.txt"), encoding="utf-8") as fh:
            name = fh.read().strip() or "document"
    except OSError:
        name = "document"
    return send_file(current_path(doc_id), as_attachment=True,
                     download_name=f"{name}-edited.pdf", mimetype="application/pdf")


if __name__ == "__main__":
    print("PDF Text Editor running at http://127.0.0.1:5000")
    app.run(host="127.0.0.1", port=5000, debug=False)
