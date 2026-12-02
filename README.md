# PDF Text Editor

Upload a PDF, click any line of text, change it, download the edited PDF.

There are two versions, and both make the same edits:

- **`web/index.html`: browser-only version (the one deployed to Netlify).** It runs PyMuPDF inside the browser (Pyodide/WebAssembly), so there's no server and PDFs never leave the device. Open the file directly, or deploy it: Netlify picks up `netlify.toml`, which publishes the `web/` folder with no build step. The first visit downloads the PDF engine (~20 MB, cached afterwards).
- **`app.py`: server version** (Flask), described below.

## Run the server version
Double-click `run.bat`, or:

```
pip install -r requirements.txt
python app.py
```
Then open http://127.0.0.1:5000

## How to use
- **Edit**: hover a page to see the editable lines, click one, type the new text, then click **Apply** (or press Ctrl+Enter).
- **Style**: change the font, size, colour, bold or italic in the editor. These start out matching the original text.
- **Shrink to fit**: if the new text is longer than the old line, the font gets smaller so it stays in the same space.
- **Delete line**: removes the text.
- **+ Add text**: click anywhere on a page to place new text.
- **Undo** (Ctrl+Z) steps back one edit at a time. **Download PDF** saves the result.

## How it works
Flask + PyMuPDF. An edit *redacts* the original text, which really removes it from the PDF. It fills that area with the page's background colour and writes the new text at the same baseline. Images and drawings are kept. Every edit is saved as a new version under `workspace/<id>/`, which makes undo possible. You can delete that folder whenever you like.

## Limitations
- New text uses standard PDF fonts (Helvetica / Times / Courier). This is because embedded fonts are usually subsets that lack the new letters. As a result the font may look slightly different from the original.
- Supports Latin characters, including French accents. Arabic or other scripts would need an extra font.
- Scanned PDFs (images of text) have no editable text. Run OCR on them first.
- Each line is edited on its own, so text does not reflow across a paragraph.
