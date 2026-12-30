import SwiftUI

// Each long-lived pipe needs its own reader. A quiet device monitor must not
// hold up ACK delivery or a short-lived identity check.
private func linesFromPipe(_ pipe: Pipe) -> AsyncStream<String> {
    AsyncStream { continuation in
        DispatchQueue.global(qos: .utility).async {
            let handle = pipe.fileHandleForReading
            var buffer = Data()
            while true {
                let chunk = handle.availableData
                if chunk.isEmpty { break }
                buffer.append(chunk)
                while let end = buffer.firstIndex(of: 10) {
                    continuation.yield(String(decoding: buffer[..<end], as: UTF8.self))
                    buffer.removeSubrange(...end)
                }
            }
            if !buffer.isEmpty { continuation.yield(String(decoding: buffer, as: UTF8.self)) }
            continuation.finish()
        }
    }
}


@MainActor
final class USBSession: ObservableObject {
    @Published private(set) var active = false
    @Published private(set) var stopping = false
    @Published private(set) var status = "用数据线连接一台 iPhone，解锁并信任此 Mac。"
    @Published private(set) var history = [String]()
    @Published private(set) var device = "正在检测 USB…"
    @Published private(set) var identity = "检查中…"
    @Published private(set) var count = 0
    @Published private(set) var lastACK: Date?
    @Published private(set) var started: Date?
    @Published private(set) var retries = 0
    @Published private(set) var importing = false
    private var observer: Process?
    private var helper: URL { Bundle.main.resourceURL!.appendingPathComponent("Inbox/tetherpin-inbox") }

    func monitor() {
        inspect([])
        let child = Process(), pipe = Pipe()
        child.executableURL = helper
        child.arguments = ["--devices"]
        child.standardOutput = pipe
        child.standardError = FileHandle.nullDevice
        do { try child.run() } catch { device = "无法检测 USB"; return }
        observer = child
        Task {
            do {
                for await line in linesFromPipe(pipe) {
                    device = line
                }
            }
            device = "设备检测已停止"
        }
    }

    func shutdown() {
        stop()
        if observer?.isRunning == true { observer?.terminate() }
    }

    func chooseIdentity() {
        let panel = NSOpenPanel()
        panel.allowsMultipleSelection = true
        panel.message = "同时选择配件证书（.p7b）和匹配私钥（.pk8）。验证通过后替换本机导入的身份。"
        guard panel.runModal() == .OK else { return }
        guard panel.urls.count == 2, let cert = panel.urls.first(where: { $0.pathExtension.lowercased() == "p7b" }),
              let key = panel.urls.first(where: { $0.pathExtension.lowercased() == "pk8" }) else {
            status = "请同时选择 .p7b 和 .pk8。"; return
        }
        inspect([cert.path, key.path])
    }

    private func inspect(_ paths: [String]) {
        importing = true
        let child = Process(), pipe = Pipe()
        child.executableURL = helper
        child.arguments = paths.isEmpty ? ["--identity"] : ["--import"] + paths
        child.standardOutput = pipe
        child.standardError = FileHandle.nullDevice
        do { try child.run() } catch { identity = "助手不可用"; importing = false; return }
        Task {
            defer { importing = false }
            var source = ""
            do {
                for await line in linesFromPipe(pipe) { source = line }
            }
            if ["内置", "已导入", "本机"].contains(source) {
                identity = source + " · 已验证"
                if !paths.isEmpty { status = "已保存配件身份。" }
            } else if paths.isEmpty {
                identity = "不可用，请导入"
            } else {
                status = "导入失败，请检查文件格式和证书匹配情况。"
            }
        }
    }

    private var failure: String?
    private var input: FileHandle?
    private var process: Process?

    func start(_ target: [Double]) {
        guard !active, let resources = Bundle.main.resourceURL else { return }
        let child = Process(), stdin = Pipe(), stdout = Pipe()
        child.executableURL = resources.appendingPathComponent("Inbox/tetherpin-inbox")
        child.arguments = ["--usb"]
        child.standardInput = stdin
        child.standardOutput = stdout
        child.standardError = stdout
        do { try child.run() } catch { status = error.localizedDescription; return }
        process = child
        input = stdin.fileHandleForWriting
        active = true
        failure = nil
        history = []
        count = 0
        started = Date()
        lastACK = nil
        retries = 0
        record("正在连接 USB…")
        update(target)
        Task {
            do {
                for await line in linesFromPipe(stdout) {
                    receive(line)
                }
            }
            if stopping {
                record("已断开。请拔线后在苹果地图点「我的位置」确认恢复。")
            } else {
                record(failure ?? "USB 会话已结束，请检查连接及日志后重试。")
            }
            started = nil
            active = false
            stopping = false
            input = nil
            process = nil
        }
    }

    func update(_ target: [Double]) {
        guard active, !stopping else { return }
        do { try input?.write(contentsOf: JSONEncoder().encode(target) + Data([10])) }
        catch { record("写入失败，请重新连接。") }
    }

    func stop() {
        guard active, !stopping else { return }
        stopping = true
        try? input?.close()
        record("正在断开配件…")
        let child = process
        Task {
            try? await Task.sleep(for: .seconds(4))
            if child?.isRunning == true { child?.terminate() }
        }
    }

    private func receive(_ line: String) {
        let fields = line.split(separator: " ", maxSplits: 1)
        switch fields.first {
        case "error":
            failure = line.contains("ProviderError") ? "配件身份读取或验证失败，请检查本机证书和私钥。" : "连接中断，请解锁 iPhone 并检查数据线后重试。"
            record(line, show: false)
        case "subscription_timeout": record("等待超时，请在苹果地图点「我的位置」并检查定位权限。")
        case "retry":
            retries += 1
            record("请连接并解锁原手机，正在重连（第 \(retries)/3 次）")
        case "identity_valid": record("配件证书与私钥匹配")
        case "device_connected": record("USB 已连接")
        case "identification_accepted": record("配件识别成功")
        case "authentication_succeeded": record("MFi 鉴权通过，等待定位订阅")
        case "location_requested": record("收到定位订阅")
        case "location_stopped": record("iPhone 已暂停定位订阅")
        case "target_changed": record("目标已更新，等待下一次发送")
        case "location_link_acknowledged":
            count += 1
            lastACK = Date()
            status = "定位报文已获链路确认"
            if count == 1 || count % 10 == 0 { record("已确认 \(count) 包", show: false) }
        default: record(line, show: false)
        }
    }

    private func record(_ text: String, show: Bool = true) {
        if show { status = text }
        history.append(Date().formatted(date: .omitted, time: .standard) + "  " + text)
        if history.count > 200 { history.removeFirst() }
    }
}
