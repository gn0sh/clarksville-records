#!/usr/bin/env bash
# Throwaway: build the Nov 25 note from the data commit the Nov 25 clock run pushed (records-data e760809c),
# inside the review copy only; data/ is put back afterwards.
set -uo pipefail
cd /tmp/claude-0/review-fable || exit 1
rm -rf /tmp/claude-0/rf-out/data-e760 && mkdir -p /tmp/claude-0/rf-out/data-e760
git archive e760809c data | tar -x -C /tmp/claude-0/rf-out/data-e760 || exit 1
mv data /tmp/claude-0/rf-out/data-head || exit 1
mv /tmp/claude-0/rf-out/data-e760/data data
RECORDS_SITE_URL=https://daylight.gnoshcodes.com/ RECORDS_BUILD_TARGET=pages python3 -c "from sitegen import build; from datetime import date; build.build('data/facts.json','/tmp/claude-0/rf-out/y25',target='pages',today=date(2026,11,25))"
rc=$?
rm -rf /tmp/claude-0/rf-out/data-e760-used && mv data /tmp/claude-0/rf-out/data-e760-used
mv /tmp/claude-0/rf-out/data-head data
echo "build rc=$rc; data restored: $(git -C /tmp/claude-0/review-fable status --short | wc -l) changed files"
