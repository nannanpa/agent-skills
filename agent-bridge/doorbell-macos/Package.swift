// swift-tools-version:5.9
import PackageDescription

let package = Package(
    name: "bridge-doorbell",
    targets: [
        .executableTarget(
            name: "bridge-doorbell",
            path: "Sources/bridge-doorbell"
        )
    ]
)
