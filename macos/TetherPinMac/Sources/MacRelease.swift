import Foundation
import CryptoKit

struct MacRelease: Decodable, Identifiable {
    static let repo = "https://github.com/xmz28/tetherpin-ios"
    #if arch(arm64)
    static let arch = "arm64"
    #else
    static let arch = "x86_64"
    #endif
    let tag_name: String
    let name: String?
    let prerelease: Bool
    let draft: Bool
    let body: String?
    let assets: [Asset]
    var id: String { tag_name }
    var version: String { String(tag_name.dropFirst("macos-v".count)) }
    var title: String { name.flatMap { $0.isEmpty ? nil : $0 } ?? tag_name }
    var page: URL { URL(string: "\(Self.repo)/releases/tag/\(id)")! }
    var package: Asset? {
        let filename = "TetherPin-Mac-\(version)-\(Self.arch).zip"
        return assets.first {
            $0.name == filename && $0.browser_download_url.absoluteString == "\(Self.repo)/releases/download/\(id)/\(filename)"
            && $0.digest?.range(of: #"^sha256:[a-f0-9]{64}$"#, options: .regularExpression) != nil
            && (1...536870912).contains($0.size)
        }
    }

    struct Asset: Decodable {
        let name: String
        let size: Int
        let digest: String?
        let browser_download_url: URL

        func matches(_ data: Data) -> Bool {
            data.count == size && digest == "sha256:" + SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
        }

        func verified() async throws -> Data {
            let (file, response) = try await URLSession.shared.download(from: browser_download_url)
            defer { try? FileManager.default.removeItem(at: file) }
            let data = try Data(contentsOf: file, options: .mappedIfSafe)
            guard (response as? HTTPURLResponse)?.statusCode == 200, matches(data) else {
                throw URLError(.cannotDecodeContentData)
            }
            return data
        }
    }

    static func stable(_ all: [Self]) -> [Self] {
        all.filter {
            !$0.draft && !$0.prerelease && $0.id.range(of: #"^macos-v[0-9]+\.[0-9]+\.[0-9]+$"#, options: .regularExpression) != nil
        }.sorted { $0.version.compare($1.version, options: .numeric) == .orderedDescending }
    }

    static func load() async throws -> [Self] {
        var releases = [Self]()
        var page = 1
        while true {
            let url = URL(string: "https://api.github.com/repos/xmz28/tetherpin-ios/releases?per_page=100&page=\(page)")!
            let (data, response) = try await URLSession.shared.data(from: url)
            guard (response as? HTTPURLResponse)?.statusCode == 200 else { throw URLError(.badServerResponse) }
            let batch = try JSONDecoder().decode([Self].self, from: data)
            releases += batch
            if batch.count < 100 { return stable(releases) }
            page += 1
        }
    }
}
