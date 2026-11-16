#!/bin/zsh
set -euo pipefail
cd "${0:a:h}"
xcrun swiftc -parse-as-library -module-cache-path /private/tmp/homeview-swift-module-cache PNGEncoder.swift Tests/PNGEncoderTests.swift -o /private/tmp/homeview-png-tests
/private/tmp/homeview-png-tests
