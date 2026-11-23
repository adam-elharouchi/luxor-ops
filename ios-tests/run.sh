#!/bin/bash
# Run the Luxor Ops iPhone UI tests (XCTest) on the booted Simulator.
#   ios-tests/run.sh                 # against the local server, http://localhost:5055
#   LUXOR_URL=https://... ios-tests/run.sh
# Safari on the Simulator must already be signed in to that site.
set -euo pipefail
cd "$(dirname "$0")"
URL="${LUXOR_URL:-http://localhost:5055}"
DEVICE=$(xcrun simctl list devices booted | grep -Eo '[0-9A-F-]{36}' | head -1)
[ -n "$DEVICE" ] || { echo "Boot a Simulator first."; exit 1; }
python3 make_barcodes.py fixtures >/dev/null
xcrun simctl addmedia "$DEVICE" fixtures/diet_coke_upce.png      # newest photo = the one the test picks
TEST_RUNNER_LUXOR_URL="$URL" xcodebuild test \
  -project LuxorUITests.xcodeproj -scheme LuxorUITests \
  -destination "id=$DEVICE" -parallel-testing-enabled NO -resultBundlePath "build/results-$(date +%s).xcresult" \
  -derivedDataPath build/derived CODE_SIGNING_ALLOWED=YES 2>&1 | grep -E "Test Case|error:|failed|passed|TEST (SUCCEEDED|FAILED)|XCTAssert" || true
R=$(ls -td build/results-*.xcresult | head -1)
xcrun xcresulttool get test-results summary --path "$R" | python3 -c "
import json,sys; d=json.load(sys.stdin)
print('Result:', d['result'], '| passed', d['passedTests'], '| failed', d['failedTests'])
for f in d.get('testFailures', []): print(' -', f['testName'], ':', f['failureText'])"
