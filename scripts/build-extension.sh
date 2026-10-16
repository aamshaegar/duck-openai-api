#!/usr/bin/env bash
set -e

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$DIR"

echo "=== Validating & Packaging Chrome Extension ==="

MANIFEST="extension/manifest.json"
if [ ! -f "$MANIFEST" ]; then
    echo "Error: $MANIFEST not found!"
    exit 1
fi

# Basic JSON validation
python3 -c "import json; json.load(open('$MANIFEST'))" || {
    echo "Error: $MANIFEST is not valid JSON!"
    exit 1
}

# Verify required files exist
REQUIRED_FILES=(
    "extension/manifest.json"
    "extension/src/background/service-worker.js"
    "extension/src/content/duckai-automation.js"
    "extension/src/popup/popup.html"
    "extension/src/popup/popup.js"
    "extension/src/popup/popup.css"
    "extension/src/options/options.html"
    "extension/src/options/options.js"
    "extension/src/options/options.css"
    "extension/icons/icon16.png"
    "extension/icons/icon48.png"
    "extension/icons/icon128.png"
)

for file in "${REQUIRED_FILES[@]}"; do
    if [ ! -f "$file" ]; then
        echo "Error: Missing required file $file"
        exit 1
    fi
done

echo "Extension files verified successfully."
echo "Directory to load in Chrome: ${DIR}/extension"

# Create a zip package for distribution
mkdir -p dist
(cd extension && zip -r -FS "../dist/duckai-bridge-extension.zip" . -x "*.DS_Store*")
echo "Packaged extension artifact created at: dist/duckai-bridge-extension.zip"
