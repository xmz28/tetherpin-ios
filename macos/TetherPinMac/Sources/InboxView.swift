import AppKit
import CoreImage.CIFilterBuiltins
import ServiceManagement
import SwiftUI

private struct SharedItem: Codable, Identifiable {
    let id: String
    let path: String
}

private struct InboxState: Codable {
    let url: URL
    let invite: URL
    let drop: URL
    let folder: String
    let hasPassword: Bool
    let shares: [SharedItem]
}

private struct InboxReply: Decodable {
    let state: InboxState?
    let error: String?
}

@MainActor
final class InboxController: ObservableObject {
    @Published private(set) fileprivate var state: InboxState?
    @Published private(set) var running = false
    @Published private(set) var stopping = false
    @Published private(set) var waiting = false
    @Published private(set) var message = ""
    @Published private(set) var launchStatus = SMAppService.mainApp.status
    @Published private(set) var launchError = ""

    var startsOnLogin: Bool {
        launchStatus == .enabled || launchStatus == .requiresApproval
    }
    @Published private(set) var folder = UserDefaults.standard.string(forKey: "inboxFolder")
        ?? FileManager.default.urls(for: .downloadsDirectory, in: .userDomainMask)[0]
            .appendingPathComponent("TetherPin").path

    private var process: Process?
    private var input: FileHandle?
    private var buffer = Data()
    private var generation: UUID?

    func startIfRegistered() {
        launchStatus = SMAppService.mainApp.status
        if launchStatus == .enabled { start() }
    }

    func setStartsOnLogin(_ enabled: Bool) {
        do {
            if enabled {
                try SMAppService.mainApp.register()
            } else {
                try SMAppService.mainApp.unregister()
            }
            launchError = ""
        } catch {
            launchError = error.localizedDescription
        }
        launchStatus = SMAppService.mainApp.status
    }

    @Published var networks = LAN.available()
    @Published var selection = ""

    func start() {
        guard process == nil, !stopping else { return }
        guard let resources = Bundle.main.resourceURL else {
            message = "未找到应用资源。"
            return
        }

        networks = LAN.available()
        guard let network = selection.isEmpty ? networks.first : networks.first(where: { $0.id == selection }) else {
            selection = ""
            message = "所选网络不可用，请连接 Wi-Fi 或以太网后重新开启。"
            return
        }
        let p = Process()
        let commandPipe = Pipe()
        let responsePipe = Pipe()
        let id = UUID()
        p.executableURL = resources.appendingPathComponent("Inbox/tetherpin-inbox")
        p.arguments = [
            "--address", network.address, "--folder", folder,
            "--database", FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
                .appendingPathComponent("TetherPin Mac/inbox.sqlite3").path
        ]
        p.standardInput = commandPipe
        p.standardOutput = responsePipe
        p.standardError = FileHandle.nullDevice
        let response = responsePipe.fileHandleForReading
        response.readabilityHandler = { [weak self] handle in
            let data = handle.availableData
            if data.isEmpty { handle.readabilityHandler = nil }
            DispatchQueue.main.async { self?.receive(data, id: id) }
        }
        generation = id
        process = p
        input = commandPipe.fileHandleForWriting
        buffer.removeAll()
        message = ""
        running = true
        waiting = true
        do {
            try p.run()
        } catch {
            response.readabilityHandler = nil
            message = "无法启动收件箱。\(error.localizedDescription)"
            finish(id: id)
        }
    }

    func stop() {
        guard process != nil, !stopping else { return }
        stopping = true
        state = nil
        try? input?.close()
        input = nil
    }

    func chooseFolder(_ url: URL) {
        if process != nil {
            send(["action": "folder", "path": url.path])
        } else {
            saveFolder(url.path)
        }
    }

    func send(_ command: [String: Any]) {
        guard !stopping, !waiting, state != nil, let input else { return }
        do {
            var data = try JSONSerialization.data(withJSONObject: command)
            data.append(10)
            try input.write(contentsOf: data)
            waiting = true
            message = ""
        } catch {
            message = "收件箱连接中断。\(error.localizedDescription)"
            stop()
        }
    }

    private func receive(_ data: Data, id: UUID) {
        guard generation == id else { return }
        if data.isEmpty {
            if !stopping && message.isEmpty { message = "收件箱已退出。" }
            finish(id: id)
            return
        }
        guard !stopping else { return }
        buffer.append(data)
        while let newline = buffer.firstIndex(of: 10) {
            let line = Data(buffer[..<newline])
            buffer.removeSubrange(...newline)
            guard let reply = try? JSONDecoder().decode(InboxReply.self, from: line) else {
                message = "收件箱返回了无法读取的状态。"
                stop()
                return
            }
            state = reply.state
            message = reply.error ?? ""
            if let state { saveFolder(state.folder) }
            waiting = false
        }
    }

    private func saveFolder(_ path: String) {
        folder = path
        UserDefaults.standard.set(path, forKey: "inboxFolder")
    }

    private func finish(id: UUID) {
        guard generation == id else { return }
        try? input?.close()
        input = nil
        process = nil
        generation = nil
        state = nil
        waiting = false
        running = false
        stopping = false
    }
}

struct InboxView: View {
    @ObservedObject var controller: InboxController
    @State private var password = ""
    @State private var editingPassword = false
    @State private var resetting = false
    @State private var receivingDrop = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 22) {
                HStack {
                    VStack(alignment: .leading, spacing: 5) {
                        Text("局域网收件箱").font(.title2.bold())
                        Text("手机扫码进入，可传文字、照片和文件。")
                            .foregroundStyle(.secondary)
                    }
                    Spacer()
                    if controller.running {
                        Button(controller.stopping ? "正在关闭…" : "关闭收件箱") { controller.stop() }
                            .disabled(controller.stopping)
                    } else {
                        Button("开启收件箱") { controller.start() }
                            .buttonStyle(.borderedProminent)
                            .accessibilityIdentifier("start-inbox")
                    }
                }

                if !controller.running {
                    HStack {
                        Picker("监听网络", selection: $controller.selection) {
                            Text("自动（优先以太网）").tag("")
                            ForEach(controller.networks) { network in
                                Text(network.label).tag(network.id)
                            }
                        }
                        Button("刷新网络") {
                            controller.selection = ""
                            controller.networks = LAN.available()
                        }
                    }.onAppear { controller.networks = LAN.available() }
                }
                if let state = controller.state {
                    connections(state)
                    shares(state)
                } else if controller.running && !controller.stopping {
                    ProgressView("正在开启收件箱…")
                }

                Divider()
                VStack(alignment: .leading, spacing: 8) {
                    Toggle("登录后自动开启收件箱", isOn: Binding(
                        get: { controller.startsOnLogin },
                        set: controller.setStartsOnLogin
                    ))
                    if controller.launchStatus == .requiresApproval {
                        Button("前往系统设置允许登录启动") { SMAppService.openSystemSettingsLoginItems() }
                    }
                    if !controller.launchError.isEmpty {
                        Text(controller.launchError).foregroundStyle(.secondary)
                    }
                }
                Divider()
                VStack(alignment: .leading, spacing: 8) {
                    Text("保存到").font(.headline)
                    Text(controller.folder)
                        .font(.callout).foregroundStyle(.secondary)
                        .textSelection(.enabled)
                    HStack {
                        Button("更改目录…") { chooseFiles(forFolder: true) }
                            .disabled((controller.running && controller.state == nil) || controller.waiting)
                        Button("在 Finder 显示") {
                            NSWorkspace.shared.open(URL(fileURLWithPath: controller.folder, isDirectory: true))
                        }
                        .disabled(!FileManager.default.fileExists(atPath: controller.folder))
                    }
                }
                if !controller.message.isEmpty {
                    Text(controller.message).foregroundStyle(.secondary)
                }
            }
            .frame(maxWidth: 780, alignment: .leading)
            .padding(24)
            .frame(maxWidth: .infinity)
        }
        .alert("收件箱访问密码", isPresented: $editingPassword) {
            SecureField("访问密码", text: $password)
            Button("取消", role: .cancel) { password = "" }
            Button("保存") {
                controller.send(["action": "password", "password": password])
                password = ""
            }
            .disabled(password.isEmpty || password.count > 128)
        }
        .confirmationDialog("重置设备配对？", isPresented: $resetting) {
            Button("重置设备配对", role: .destructive) {
                controller.send(["action": "reset"])
            }
        } message: {
            Text("已连接的设备需要重新扫码，消息和文件会保留。")
        }
    }

    private func connections(_ state: InboxState) -> some View {
        HStack(alignment: .top, spacing: 26) {
            if let qr = qrCode(state.invite.absoluteString) {
                Image(nsImage: qr)
                    .interpolation(.none)
                    .resizable()
                    .frame(width: 148, height: 148)
                    .padding(10)
                    .background(.white, in: RoundedRectangle(cornerRadius: 8))
                    .accessibilityLabel("收件箱配对二维码")
            }
            VStack(alignment: .leading, spacing: 10) {
                Text("手机和 Mac 连接同一个局域网").font(.headline)
                Text(state.url.absoluteString)
                    .font(.system(.body, design: .monospaced))
                    .textSelection(.enabled)
                HStack {
                    Button("在浏览器打开") { NSWorkspace.shared.open(state.invite) }
                    Menu("复制链接") {
                        Button("收件箱地址") { copyText(state.url.absoluteString) }
                        Button("设备配对链接") { copyText(state.invite.absoluteString) }
                        Button("仅上传文件链接") { copyText(state.drop.absoluteString) }
                    }
                    Menu("访问设置") {
                        Button(state.hasPassword ? "更改访问密码…" : "设置访问密码…") {
                            password = ""
                            editingPassword = true
                        }
                        if state.hasPassword {
                            Button("清除访问密码") {
                                controller.send(["action": "password", "password": ""])
                            }
                        }
                        Button("重置设备配对…", role: .destructive) { resetting = true }
                    }
                    .disabled(controller.waiting)
                }
                Text("连接使用局域网 HTTP，请在可信网络开启。持有配对链接的设备可以访问收件箱。")
                    .font(.callout).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    private func shares(_ state: InboxState) -> some View {
        VStack(alignment: .leading, spacing: 9) {
            HStack {
                Text("共享给已配对设备").font(.headline)
                Spacer()
                Button("添加文件或文件夹…") { chooseFiles(forFolder: false) }
            }
            Text("将文件或文件夹拖到这里")
                .font(.callout)
                .foregroundStyle(.secondary)
                .frame(maxWidth: .infinity, minHeight: 44)
                .background(
                    receivingDrop ? Color.accentColor.opacity(0.16) : Color.secondary.opacity(0.08),
                    in: RoundedRectangle(cornerRadius: 6)
                )
                .dropDestination(for: URL.self) { urls, _ in
                    let paths = urls.filter(\.isFileURL).map(\.path)
                    guard !paths.isEmpty, !controller.waiting else { return false }
                    controller.send(["action": "offer", "paths": paths])
                    return true
                } isTargeted: { receivingDrop = $0 }
            ForEach(state.shares) { item in
                HStack {
                    Image(systemName: "doc")
                    Text(URL(fileURLWithPath: item.path).lastPathComponent).lineLimit(1)
                        .help(item.path)
                    Spacer()
                    Button("移除") { controller.send(["action": "remove", "keys": [item.id]]) }
                }
                .padding(7)
                .background(.quaternary.opacity(0.5), in: RoundedRectangle(cornerRadius: 6))
            }
        }
        .disabled(controller.waiting)
    }

    private func chooseFiles(forFolder: Bool) {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = !forFolder
        panel.canCreateDirectories = forFolder
        panel.allowsMultipleSelection = !forFolder
        panel.begin { response in
            guard response == .OK, let url = panel.urls.first else { return }
            if forFolder {
                controller.chooseFolder(url)
            } else {
                controller.send(["action": "offer", "paths": panel.urls.map(\.path)])
            }
        }
    }

    private func qrCode(_ text: String) -> NSImage? {
        let filter = CIFilter.qrCodeGenerator()
        filter.message = Data(text.utf8)
        filter.correctionLevel = "M"
        guard let image = filter.outputImage?.transformed(by: CGAffineTransform(scaleX: 5, y: 5)),
              let rendered = CIContext().createCGImage(image, from: image.extent) else { return nil }
        return NSImage(cgImage: rendered, size: NSSize(width: rendered.width, height: rendered.height))
    }
}
