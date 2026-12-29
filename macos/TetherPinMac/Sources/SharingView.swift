import SwiftUI

struct SharingView: View {
    @State private var shares = ""
    @State private var error = ""
    @State private var pending: URL?
    @State private var remove = false
    @AppStorage("managedSMBRecord") private var record = ""
    @AppStorage("managedSMBPath") private var managedPath = ""
    @State private var owned = false
    @State private var conflict = false
    @State private var readOnly = true
    @State private var receiver: URL?
    @State private var running: NSRunningApplication?
    @State private var stopReceiver = false
    private let receiverID = "com.popyachsa.AirPlay"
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
                Toggle("仅允许读取", isOn: $readOnly).disabled(owned || conflict)
                if conflict { Text("系统已有同名共享，TetherPin 不会接管或删除。").foregroundStyle(.orange) }
                HStack {
                    Button("添加共享…") {
                        let panel = NSOpenPanel()
                        panel.canChooseDirectories = true
                        panel.canChooseFiles = false
                        if panel.runModal() == .OK { pending = panel.url }
                    }.disabled(owned || conflict)
                    Button("移除 TetherPin 共享…") { refresh(); if owned { remove = true } }.disabled(!owned)
                }
                Text("在系统设置中开启文件共享并配置账户。iPhone「文件」→「连接服务器」输入本机地址，使用注册用户登录后打开 TetherPin。共享禁止访客，切换权限请先移除再添加。")
                    .foregroundStyle(.secondary)
                if !error.isEmpty { Text(error).foregroundStyle(.red) }
            }
            Section("AirPlay 接收器") {
                Text("在「隔空投送与接力」中启用隔空播放接收器。让 iPhone 与 Mac 加入同一 Wi-Fi，然后从 iPhone 控制中心的「屏幕镜像」选择这台 Mac。")
                LabeledContent("Popyachsa AirPlay", value: running != nil ? "进程运行中" : (receiver == nil ? "未安装" : "未启动"))
                if running != nil {
                    Button("退出第三方接收器…") { stopReceiver = true }
                } else if let receiver {
                    Button("启动 Popyachsa AirPlay") {
                        if !NSWorkspace.shared.open(receiver) { error = "无法启动接收器" }
                    }
                }
                Text("进程状态仅代表第三方程序是否打开。系统接收器开关请在设置中查看，镜像连接以手机为准。")
                    .foregroundStyle(.secondary)
                Button("打开接收器设置") { settings("AirDrop-Handoff") }
            }
        }.formStyle(.grouped).onAppear { refresh() }
        .onReceive(NSWorkspace.shared.notificationCenter.publisher(for: NSWorkspace.didLaunchApplicationNotification)) { _ in checkReceiver() }
        .onReceive(NSWorkspace.shared.notificationCenter.publisher(for: NSWorkspace.didTerminateApplicationNotification)) { _ in checkReceiver() }
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)) { _ in refresh() }
        .alert("退出 Popyachsa AirPlay 将中断其投屏", isPresented: $stopReceiver) {
            Button("退出接收器", role: .destructive) {
                if running?.terminate() != true { error = "请在接收器中退出。" }
            }
            Button("取消", role: .cancel) {}
        }
        .alert("共享文件夹？", isPresented: Binding(get: { pending != nil }, set: { if !$0 { pending = nil } }), presenting: pending) { url in
            Button(readOnly ? "只读共享" : "允许账户写入") { change(url) }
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
        refresh()
        guard error.isEmpty else { return }
        let id = directory == nil ? record : "TetherPin-" + UUID().uuidString
        guard id.hasPrefix("TetherPin-"), UUID(uuidString: String(id.dropFirst(10))) != nil else { return }
        let command: String
        if let directory {
            guard !owned, !conflict, !directory.path.contains("\n"), !directory.path.contains("\r") else { return }
            let path = directory.path.replacingOccurrences(of: "'", with: "'\\''")
            command = "/usr/sbin/sharing -a '\(path)' -n \(id) -S TetherPin -s 001 -g 000 -R \(readOnly ? 1 : 0)"
        } else {
            guard owned else { return }
            command = "/usr/sbin/sharing -r \(id)"
        }
        let literal = command.replacingOccurrences(of: "\\", with: "\\\\").replacingOccurrences(of: "\"", with: "\\\"")
        var failure: NSDictionary?
        guard let script = NSAppleScript(source: "do shell script \"\(literal)\" with administrator privileges") else { return }
        script.executeAndReturnError(&failure)
        guard failure == nil else {
            error = failure?[NSAppleScript.errorMessage] as? String ?? "未完成共享操作"
            return
        }
        record = directory == nil ? "" : id
        managedPath = directory?.path ?? ""
        refresh()
        if directory != nil && !owned { error = "未能确认新共享，请在系统设置检查。" }
    }

    private func checkReceiver() {
        receiver = NSWorkspace.shared.urlForApplication(withBundleIdentifier: receiverID)
        running = NSRunningApplication.runningApplications(withBundleIdentifier: receiverID).first
    }

    private func refresh() {
        checkReceiver()
        error = ""
        owned = false
        conflict = true
        let child = Process(), pipe = Pipe()
        child.executableURL = URL(fileURLWithPath: "/usr/sbin/sharing")
        child.arguments = ["-l", "-f", "json"]
        child.standardOutput = pipe
        do {
            try child.run()
            let data = pipe.fileHandleForReading.readDataToEndOfFile()
            child.waitUntilExit()
            guard child.terminationStatus == 0,
                  let items = try JSONSerialization.jsonObject(with: data) as? [String: [String: Any]] else {
                error = "无法读取共享配置"; return
            }
            let state = ShareOwnership(items: items, record: record, path: managedPath)
            owned = state.owned
            conflict = state.conflict
            if owned { readOnly = existing[record]?["smb_read_only"] as? Int == 1 }
            let rows = items.compactMap { key, value -> String? in
                guard value["smb_shared"] as? Int == 1 else { return nil }
                let mode = value["smb_read_only"] as? Int == 1 ? "只读" : "按权限读写"
                return "\(value["smb_name"] as? String ?? key) · \(mode)\n\(value["path"] as? String ?? "")"
            }
            shares = rows.isEmpty ? "暂无共享目录" : rows.sorted().joined(separator: "\n")
        } catch { self.error = error.localizedDescription }
    }
}
