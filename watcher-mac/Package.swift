// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "ChloeWatcher",
    platforms: [.macOS(.v14)],
    products: [.executable(name: "chloe-watcher", targets: ["chloe-watcher"])],
    targets: [
        .target(name: "ChloeWatcherCore"),
        .executableTarget(name: "chloe-watcher", dependencies: ["ChloeWatcherCore"]),
        .testTarget(name: "ChloeWatcherCoreTests", dependencies: ["ChloeWatcherCore"]),
        .testTarget(name: "ChloeWatcherCaptureStatusTests", dependencies: ["ChloeWatcherCore"],
                    path: "CaptureStatusTests")
    ]
)
