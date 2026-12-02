import XCTest
XCTMain([testCase([
    ("testOriginalBytesAndValidReceipts", ArchiveImportProtocolTests.testOriginalBytesAndValidReceipts),
    ("testInvalidInput", ArchiveImportProtocolTests.testInvalidInput),
    ("testRejectForeignAndMalformedReceipts", ArchiveImportProtocolTests.testRejectForeignAndMalformedReceipts),
    ("testFramingErrorsAndClassicSeparation", ArchiveImportProtocolTests.testFramingErrorsAndClassicSeparation)
])])
