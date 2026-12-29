# PDF drawing number extraction

An earlier version of the PDF measuring tool: select an area of a drawing and read the numbers in it with OCR, then export them.

## Setup (Python 3.11)
Needs Poppler for page rendering and Tesseract for reading numbers: `brew install poppler tesseract` (Linux: `apt install poppler-utils tesseract-ocr`).

    python3.11 -m venv .venv && source .venv/bin/activate
    pip install -r requirements.txt
    flask --app appupgrade run          # then open http://127.0.0.1:5000

## Usage
1. Upload a PDF drawing.
2. Select an area to read its numbers.
3. Export to Excel.

![Screenshot](docs/screenshot.png)

## Tests
    pip install pytest && pytest tests

## Limitations
- Superseded by MB_SCALING.
- OCR can misread digits; check every value. Its accuracy has not been measured.
- No sign-in. Run it on your own computer only.
