// End-to-end check of "Scan barcode" on the stock count page, in real iPhone
// Safari on the Simulator. The Simulator has no camera, so this covers the
// "Take a photo of the barcode instead" path with photos from the library
// (added by run.sh). The live camera still needs a real phone.
import XCTest

final class ScanBarcodeTests: XCTestCase {
    private let base = ProcessInfo.processInfo.environment["LUXOR_URL"] ?? "http://localhost:5055"
    private let safari = XCUIApplication(bundleIdentifier: "com.apple.mobilesafari")

    override func setUp() {
        continueAfterFailure = false
    }

    /// Diet Coke 12 oz can: a short 8-digit UPC-E (04965802), the case that failed.
    /// The page must write it out as the full UPC-A.
    func testPhotoOfDietCokeCanBarcode() throws {
        try readBarcodeFromNewestPhoto(expect: "049000006582")
    }

    // MARK: - steps

    private func readBarcodeFromNewestPhoto(expect code: String) throws {
        safari.launch()
        XCUIDevice.shared.system.open(URL(string: "\(base)/inventory/count?uitest=\(Int(Date().timeIntervalSince1970))")!)

        let web = safari.webViews.firstMatch
        XCTAssertTrue(web.waitForExistence(timeout: 30), "Safari didn't show the page")
        if web.staticTexts["Sign in to Luxor Ops"].waitForExistence(timeout: 3) {
            XCTFail("Safari on this Simulator isn't signed in to \(base). Sign in once, then run again.")
        }

        let scan = web.buttons["Scan barcode"]
        XCTAssertTrue(scan.waitForExistence(timeout: 30), "No Scan barcode button on the count page")
        scan.tap()

        // No camera on the Simulator: the sheet says so and offers the photo instead.
        let photo = web.descendants(matching: .any)
            .matching(NSPredicate(format: "label CONTAINS 'Take a photo of the barcode instead'")).firstMatch
        XCTAssertTrue(photo.waitForExistence(timeout: 20), "No 'Take a photo of the barcode instead' button")
        photo.tap()

        // Safari asks where the photo comes from; take it from the library.
        let library = safari.buttons.matching(NSPredicate(format: "label CONTAINS[c] 'Photo Library'")).firstMatch
        if library.waitForExistence(timeout: 10) { library.tap() }
        pickNewestPhoto()

        let read = web.staticTexts.matching(NSPredicate(format: "label CONTAINS %@", "Read barcode \(code)")).firstMatch
        let anyResult = web.staticTexts.matching(NSPredicate(format: "label BEGINSWITH 'Read barcode' OR label CONTAINS[c] 'couldn'")).firstMatch
        if !read.waitForExistence(timeout: 45) {
            let shown = anyResult.exists ? anyResult.label : "(no result message)"
            XCTFail("Expected 'Read barcode \(code)', page shows: \(shown)")
        }
        add(XCTAttachment(screenshot: safari.screenshot()))
    }

    /// iOS photo picker: newest photo is first (top left). The picker runs out of
    /// process, but its elements are reachable through Safari.
    private func pickNewestPhoto() {
        let photos = safari.images
        let deadline = Date().addingTimeInterval(20)
        var target: XCUIElement?
        while target == nil && Date() < deadline {
            target = photos.allElementsBoundByIndex
                .filter { $0.exists && $0.isHittable && $0.frame.width > 80 && $0.frame.height > 80 }
                .min { ($0.frame.minY, $0.frame.minX) < ($1.frame.minY, $1.frame.minX) }
            if target == nil { sleep(1) }
        }
        guard let photo = target else { return XCTFail("The photo picker didn't show any photos") }
        photo.tap()

        // Confirm the selection (the check button at the top right of the picker).
        let confirm = safari.buttons.matching(NSPredicate(
            format: "label IN[c] {'Add', 'Done', 'Choose', 'Select', 'Confirm'} OR identifier CONTAINS[c] 'done'")).firstMatch
        if confirm.waitForExistence(timeout: 5) {
            confirm.tap()
        } else {
            let labels = safari.buttons.allElementsBoundByIndex.prefix(30).map { "\($0.label)|\($0.identifier)" }
            XCTFail("Couldn't find the picker's confirm button. Buttons: \(labels)")
        }
    }
}
