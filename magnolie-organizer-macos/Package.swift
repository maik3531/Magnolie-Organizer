// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "magnolie-organizer-macos",
    platforms: [.macOS("12.7")],
    products: [.executable(name: "Magnolie Organizer macOS", targets: ["MacBeta"]),
               .executable(name: "TimezoneReferenceWorker", targets: ["TimezoneReferenceWorker"])],
    targets: [
        .target(name: "BetaCore", linkerSettings: [.linkedLibrary("sqlite3", .when(platforms: [.macOS]))]),
        .executableTarget(name: "MacBeta", dependencies: ["BetaCore"]),
        .executableTarget(name: "TimezoneReferenceWorker", dependencies: ["BetaCore"]),
        .executableTarget(name: "PrintNativeProbe", dependencies: ["BetaCore"]),
        .executableTarget(name: "DomainsNativeProbe", dependencies: ["BetaCore"]),
        .testTarget(name: "BetaCoreTests", dependencies: ["BetaCore", "PrintNativeProbe", "DomainsNativeProbe"],
                    resources: [.copy("Fixtures")])
    ]
)
