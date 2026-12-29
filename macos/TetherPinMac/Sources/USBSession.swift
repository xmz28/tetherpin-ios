import SwiftUI

@MainActor
final class USBSession: ObservableObject {
    @Published private(set) var active = false
    @Published private(set) var stopping = false
    @Published private(set) var status = "用数据线连接一台 iPhone，解锁并信任此 Mac。"
    @Published private(set) var history = [String]()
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
        record("正在连接 USB…")
        update(target)
        Task {
            do {
                for try await line in stdout.fileHandleForReading.bytes.lines {
                    receive(line)
                }
            } catch { record(error.localizedDescription) }
            if stopping {
                record("已断开。请拔线后在苹果地图点「我的位置」确认恢复。")
            } else {
                record(failure ?? "USB 会话已结束，请检查连接及日志后重试。")
            }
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
        case "identity_valid": record("配件证书与私钥匹配")
        case "device_connected": record("USB 已连接")
        case "identification_accepted": record("配件识别成功")
        case "authentication_succeeded": record("MFi 鉴权通过，等待定位订阅")
        case "location_requested": record("收到定位订阅")
        case "location_stopped": record("iPhone 已暂停定位订阅")
        case "target_changed": record("目标已更新，等待下一次发送")
        case "location_link_acknowledged": record("定位报文已确认 · 累计 \(fields.last ?? "0") 包")
        default: record(line, show: false)
        }
    }

    private func record(_ text: String, show: Bool = true) {
        if show { status = text }
        history.append(Date().formatted(date: .omitted, time: .standard) + "  " + text)
        if history.count > 200 { history.removeFirst() }
        if CommandLine.arguments.contains("--test-wuxi") { NSLog("%@", text) }
    }
}
