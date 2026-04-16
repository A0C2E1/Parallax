#!/bin/bash
# =============================================================================
# Generate PDF one-pager from the HTML template
#
# Methods (in order of preference):
#   1. wkhtmltopdf — command-line HTML to PDF
#   2. Chrome headless — print to PDF
#   3. Manual — open in browser and print
#
# Install wkhtmltopdf:
#   macOS: brew install wkhtmltopdf
#   Linux: sudo apt install wkhtmltopdf
#   Windows: download from wkhtmltopdf.org
# =============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
INPUT="$SCRIPT_DIR/orbital-sigint-one-pager.html"
OUTPUT="$SCRIPT_DIR/orbital-sigint-one-pager.pdf"

if command -v wkhtmltopdf &>/dev/null; then
    echo "Generating PDF with wkhtmltopdf..."
    wkhtmltopdf \
        --page-size Letter \
        --margin-top 0 --margin-bottom 0 --margin-left 0 --margin-right 0 \
        --enable-local-file-access \
        --no-background \
        "$INPUT" "$OUTPUT"
    echo "PDF generated: $OUTPUT"

elif command -v google-chrome &>/dev/null || command -v chromium-browser &>/dev/null; then
    CHROME=$(command -v google-chrome || command -v chromium-browser)
    echo "Generating PDF with Chrome headless..."
    "$CHROME" \
        --headless --disable-gpu --no-sandbox \
        --print-to-pdf="$OUTPUT" \
        --print-to-pdf-no-header \
        "file://$INPUT"
    echo "PDF generated: $OUTPUT"

else
    echo "No PDF generator found."
    echo ""
    echo "Options:"
    echo "  1. Install wkhtmltopdf: brew install wkhtmltopdf (or apt install)"
    echo "  2. Open the HTML file in a browser and print to PDF:"
    echo "     $INPUT"
    echo ""
    echo "  Print settings: Letter size, no margins, background graphics ON"
fi
