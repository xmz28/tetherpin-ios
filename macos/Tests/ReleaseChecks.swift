import Foundation

@main
struct ReleaseChecks {
    static func main() async throws {
        let key = "TetherPin-" + UUID().uuidString
        let row = ["smb_name": "TetherPin", "path": "/tmp/one"]
        precondition(ShareOwnership(items: [key: row], record: key, path: "/tmp/one").owned)
        precondition(ShareOwnership(items: [key: row], record: key, path: "/tmp/two").conflict)
        precondition(ShareOwnership(items: ["TetherPin": row], record: key, path: "/tmp/one").conflict)
        precondition(ShareOwnership(items: [key: row, "other": row], record: key, path: "/tmp/one").conflict)
        precondition(!ShareOwnership(items: [:], record: key, path: "/tmp/one").conflict)
        print("Share ownership checks passed")
        let hash = "sha256:ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        let filename = "TetherPin-Mac-1.10.0-\(MacRelease.arch).zip"
        let path = "\(MacRelease.repo)/releases/download/macos-v1.10.0/\(filename)"
        let package = MacRelease.Asset(name: filename, size: 3, digest: hash, browser_download_url: URL(string: path)!)
        func fixture(_ tag: String, _ prerelease: Bool = false) -> MacRelease {
            MacRelease(tag_name: tag, name: nil, prerelease: prerelease, draft: false, body: nil, assets: [package])
        }
        let versions = MacRelease.stable([fixture("ios-v9.0.0"), fixture("v7.0.1"), fixture("macos-v1.9.0"),
                                          fixture("macos-v1.10.0"), fixture("macos-v2.0.0", true)])
        precondition(versions.map(\.version) == ["1.10.0", "1.9.0"])
        precondition(versions[0].package?.matches(Data("abc".utf8)) == true)
        precondition(!package.matches(Data("bad".utf8)))
        precondition(versions[1].package == nil)
        print("Release selection, asset matching and SHA-256 checks passed")
        if CommandLine.arguments.contains("--online") {
            let versions = try await MacRelease.load()
            print("macOS releases found: \(versions.count)")
        }
    }
}
