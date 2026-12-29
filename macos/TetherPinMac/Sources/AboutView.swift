import SwiftUI
import UniformTypeIdentifiers

struct AboutView: View {
    private let repo = "https://github.com/xmz28/tetherpin-ios"
    private let version = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? ""
    @State private var result = ""
    @State private var releases: [MacRelease] = []
    @State private var detail: MacRelease?
    @State private var history = false
    private let build = Bundle.main.object(forInfoDictionaryKey: "CFBundleVersion") as? String ?? ""
    @State private var checking = false

    var body: some View {
        Form {
            Section {
                HStack {
                    Image(nsImage: NSApp.applicationIconImage).resizable().frame(width: 76, height: 76)
                    VStack(alignment: .leading) {
                        Text("TetherPin Mac").font(.title.bold())
                        Text("版本 \(version)（\(build)） · USB 定位与局域网文件互传")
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
                Button("版本记录") { Task { await check(list: true) } }.disabled(checking)
                if !result.isEmpty { Text(result) }
                if history {
                    ForEach(releases) { release in
                        Button(release.title) { detail = release }
                    }
                }
                Link("GitHub 全部版本", destination: URL(string: repo + "/releases")!)
            }
        }.formStyle(.grouped)
        .sheet(item: $detail) { ReleaseDetail(release: $0, installed: version) }
    }

    private func check(list: Bool = false) async {
        checking = true
        history = false
        defer { checking = false }
        result = ""
        do {
            releases = try await MacRelease.load()
            guard let latest = releases.first else {
                result = "暂未找到 macOS 正式版。"
                return
            }
            history = list
            if !list { detail = latest }
        } catch { result = "检查失败：" + error.localizedDescription }
    }
}

private struct ReleaseDetail: View {
    let release: MacRelease
    let installed: String
    @Environment(\.dismiss) private var dismiss
    @State private var downloading = false
    @State private var message = ""
    @State private var saved: URL?

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text(release.title).font(.title2.bold())
            Text("当前 \(installed)  ·  公开版本 \(release.version)  ·  " +
                 (installed.compare(release.version, options: .numeric) == .orderedAscending ? "可更新" : "无需更新"))
                .foregroundStyle(.secondary)
            ScrollView {
                Text(.init(release.body ?? "暂无发布说明")).textSelection(.enabled)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            if !message.isEmpty { Text(message) }
            HStack {
                if let asset = release.package {
                    Button(downloading ? "下载与校验中…" : "下载 \(MacRelease.arch) 版") {
                        Task { await save(asset) }
                    }.disabled(downloading)
                } else { Text("暂无本架构可校验的安装包") }
                Link("发布页", destination: release.page)
                if let saved { ShareLink(item: saved) }
                Spacer()
                Button("完成") { dismiss() }.disabled(downloading)
            }
        }.padding(22).frame(width: 560, height: 400).interactiveDismissDisabled(downloading)
    }

    private func save(_ asset: MacRelease.Asset) async {
        let panel = NSSavePanel()
        panel.nameFieldStringValue = asset.name
        panel.allowedContentTypes = [.zip]
        guard panel.runModal() == .OK, let output = panel.url else { return }
        downloading = true
        saved = nil
        message = ""
        defer { downloading = false }
        do {
            let data = try await asset.verified()
            try data.write(to: output, options: .atomic)
            saved = output
            message = "SHA-256 校验通过。退出旧版后，解压并替换应用。"
            NSWorkspace.shared.activateFileViewerSelecting([output])
        } catch { message = "下载或校验失败，未保存安装包。" }
    }
}
