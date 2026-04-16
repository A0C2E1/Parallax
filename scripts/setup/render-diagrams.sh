#!/bin/bash
# =============================================================================
# Render Mermaid diagrams to SVG/PNG
#
# Requires mermaid-cli:
#   npm install -g @mermaid-js/mermaid-cli
#
# Usage:
#   bash scripts/setup/render-diagrams.sh
#   FORMAT=png bash scripts/setup/render-diagrams.sh
# =============================================================================
set -euo pipefail

INPUT_DIR="docs/architecture/diagrams"
OUTPUT_DIR="docs/architecture/images"
FORMAT="${FORMAT:-svg}"

mkdir -p "$OUTPUT_DIR"

if ! command -v mmdc &>/dev/null; then
    echo "mmdc (mermaid-cli) not found."
    echo "Install: npm install -g @mermaid-js/mermaid-cli"
    echo ""
    echo "Diagrams can also be viewed directly on GitHub — .mmd files"
    echo "render natively in GitHub markdown with:"
    echo '  ```mermaid'
    echo '  <paste .mmd content>'
    echo '  ```'
    exit 0
fi

COUNT=0
for mmd in "$INPUT_DIR"/*.mmd; do
    [ -f "$mmd" ] || continue
    name=$(basename "$mmd" .mmd)
    output="$OUTPUT_DIR/${name}.${FORMAT}"
    echo "  Rendering ${name}.mmd → ${name}.${FORMAT}"
    mmdc -i "$mmd" -o "$output" -t dark -b transparent --width 1600 2>/dev/null
    ((COUNT++))
done

echo ""
echo "Rendered $COUNT diagram(s) to $OUTPUT_DIR/"
