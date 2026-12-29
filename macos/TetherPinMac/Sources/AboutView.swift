import SwiftUI

private struct Release: Decodable {
    let tag_name: String
    let prerelease: Bool
    let draft: Bool
    let body: String?
    let html_url: URL
    var version: String { String(tag_name.dropFirst("macos-v".count)) }
}

struct AboutView: View {
    private let repo = "https://github.com/xmz28/tetherpin-ios"
    private let version = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? ""
    @State private var result = ""
    @State private var release: Release?
    @State private var checking = false

    var body: some View {
        Form {
            Section {
                HStack {
                    Image(nsImage: NSApp.applicationIconImage).resizable().frame(width: 76, height: 76)
                    VStack(alignment: .leading) {
                        Text("TetherPin Mac").font(.title.bold())
                        Text("版本 \(version) · USB 定位与局域网文件互传")
                    }
                }
            }
            Section("使用与支持") {
                DisclosureGroup("使用说明") {
                    Text("通过 USB 连接并信任一台 iPhone，在地图上选点并开始定位。打开苹果地图，点「我的位置」核对蓝点。停止后拔线复核真实位置。")
                    Text("局域网互传时，打开收件箱，让手机连接同一网络并扫码配对。")
                }
                Link("GitHub 项目", destination: URL(string: repo)!)
                Link("关注作者 · 抖音", destination: URL(string: "https://v.douyin.com/x64M2NbYj0A/")!)
                Link("请我喝杯咖啡 · 支付宝", destination: URL(string: "https://qr.alipay.com/fkx16608y1puemmltuocze0")!)
            }
            Section("版本") {
                Button(checking ? "检查中…" : "检查更新") { Task { await check() } }.disabled(checking)
                Link("版本记录", destination: URL(string: repo + "/releases")!)
                if !result.isEmpty { Text(result) }
                if let release {
                    Text(.init(release.body ?? ""))
                    Link("查看下载", destination: release.html_url)
                }
            }
        }.formStyle(.grouped)
    }

    private func check() async {
        checking = true
        defer { checking = false }
        release = nil
        result = ""
        do {
            let url = URL(string: "https://api.github.com/repos/xmz28/tetherpin-ios/releases?per_page=100")!
            let (data, response) = try await URLSession.shared.data(from: url)
            guard (response as? HTTPURLResponse)?.statusCode == 200 else { throw URLError(.badServerResponse) }
            let versions = try JSONDecoder().decode([Release].self, from: data)
            guard let latest = versions.filter({
                !$0.draft && !$0.prerelease && $0.tag_name.range(of: #"^macos-v[0-9]+\.[0-9]+\.[0-9]+$"#, options: .regularExpression) != nil
            }).max(by: { $0.version.compare($1.version, options: .numeric) == .orderedAscending }) else {
                result = "暂未找到 macOS 正式版。"
                return
            }
            release = latest
            result = (version.compare(latest.version, options: .numeric) == .orderedAscending ? "有新版本" : "无需更新") + " · 公开版本 " + latest.version
        } catch { result = "检查失败：" + error.localizedDescription }
    }
}
