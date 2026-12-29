import SwiftUI

struct SharingView: View {
    @State private var shares = ""
    @State private var error = ""
    @State private var pending: URL?
    @State private var remove = false
    private let name = "TetherPin"
    private var address: String { "smb://" + ProcessInfo.processInfo.hostName }

    var body: some View {
        Form {
            Section("SMB 文件共享") {
                LabeledContent("本机地址", value: address)
                HStack {
                    Button("复制地址") { copyText(address) }
                    Button("文件共享设置") { settings("Sharing") }
                    Button("刷新") { refresh() }
                }
                Text(shares).textSelection(.enabled)
                HStack {
                    Button("添加只读共享…") {
                        let panel = NSOpenPanel()
                        panel.canChooseDirectories = true
                        panel.canChooseFiles = false
                        if panel.runModal() == .OK { pending = panel.url }
                    }
                    Button("移除 TetherPin 共享…") { remove = true }
                }
                Text("共享名固定为 TetherPin，禁止访客。请在系统设置中开启文件共享并管理用户权限。")
                    .foregroundStyle(.secondary)
                if !error.isEmpty { Text(error).foregroundStyle(.red) }
            }
            Section("AirPlay 接收器") {
                Text("在「隔空投送与接力」中启用隔空播放接收器。让 iPhone 与 Mac 加入同一 Wi-Fi，然后从 iPhone 控制中心的「屏幕镜像」选择这台 Mac。")
                if let receiver = NSWorkspace.shared.urlForApplication(withBundleIdentifier: "com.popyachsa.AirPlay") {
                    Button("启动 Popyachsa AirPlay") { NSWorkspace.shared.open(receiver) }
                    Text("也可使用已安装的第三方接收器。请在接收器中管理连接与退出。")
                        .foregroundStyle(.secondary)
                }
                Button("打开接收器设置") { settings("AirDrop-Handoff") }
            }
        }.formStyle(.grouped).onAppear { refresh() }
        .alert("共享文件夹？", isPresented: Binding(get: { pending != nil }, set: { if !$0 { pending = nil } }), presenting: pending) { url in
            Button("只读共享") { change(url) }
            Button("取消", role: .cancel) {}
        } message: { Text($0.path) }
        .alert("从系统移除名为 TetherPin 的共享？文件会保留。", isPresented: $remove) {
            Button("移除", role: .destructive) { change(nil) }
            Button("取消", role: .cancel) {}
        }
    }

    private func settings(_ panel: String) {
        NSWorkspace.shared.open(URL(string: "x-apple.systempreferences:com.apple.\(panel)-Settings.extension")!)
    }

    private func change(_ directory: URL?) {
        var command = "/usr/sbin/sharing -r TetherPin"
        if let directory {
            let path = directory.path.replacingOccurrences(of: "'", with: "'\\''")
            command = "/usr/sbin/sharing -a '\(path)' -n TetherPin -S TetherPin -s 001 -g 000 -R 1"
        }
        let literal = command.replacingOccurrences(of: "\\", with: "\\\\").replacingOccurrences(of: "\"", with: "\\\"")
        var failure: NSDictionary?
        NSAppleScript(source: "do shell script \"\(literal)\" with administrator privileges")?.executeAndReturnError(&failure)
        error = failure?[NSAppleScript.errorMessage] as? String ?? ""
        refresh()
    }

    private func refresh() {
        let child = Process(), pipe = Pipe()
        child.executableURL = URL(fileURLWithPath: "/usr/sbin/sharing")
        child.arguments = ["-l", "-f", "json"]
        child.standardOutput = pipe
        do {
            try child.run()
            let data = pipe.fileHandleForReading.readDataToEndOfFile()
            let items = try JSONSerialization.jsonObject(with: data) as? [String: [String: Any]] ?? [:]
            let rows = items.compactMap { key, value -> String? in
                guard value["smb_shared"] as? Int == 1 else { return nil }
                let mode = value["smb_read_only"] as? Int == 1 ? "只读" : "按权限读写"
                return "\(key) · \(mode)\n\(value["path"] as? String ?? "")"
            }
            shares = rows.isEmpty ? "暂无共享目录" : rows.sorted().joined(separator: "\n")
        } catch { shares = error.localizedDescription }
    }
}
