#!/usr/bin/env bash
# Render the project report to PDF with headless Chrome. Usage: docs/report/build.sh [demo_url]
set -euo pipefail
cd "$(dirname "$0")"
URL="${1:-https://claimlens-j64n.onrender.com}"
sed -e "s#{{DEMO_URL}}#${URL}#g" -e "s#{{DEMO_URL_HOST}}#${URL#https://}#g" report.html > .report.rendered.html
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new --disable-gpu --no-pdf-header-footer \
  --virtual-time-budget=6000 --print-to-pdf=../ClaimLens-Project-Report.pdf "file://$PWD/.report.rendered.html" 2>/dev/null
rm .report.rendered.html
echo "docs/ClaimLens-Project-Report.pdf ($URL)"
