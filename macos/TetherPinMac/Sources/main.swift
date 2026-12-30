import SwiftUI
import MapKit
import AppKit

// MARK: - 配置

/// 后端仓库位置按以下顺序解析：环境变量 → 配置文件 → 默认位置。
/// 配置文件：~/Library/Application Support/TetherPinMac/config.json
/// {"backendRepo": "/path/to/accessory-location"}
func resolveRepoDir() -> String {
    if let v = ProcessInfo.processInfo.environment["TETHER_PIN_BACKEND"], !v.isEmpty { return v }
    let cfg = "\(NSHomeDirectory())/Library/Application Support/TetherPinMac/config.json"
    if let d = try? Data(contentsOf: URL(fileURLWithPath: cfg)),
       let o = try? JSONSerialization.jsonObject(with: d) as? [String: Any],
       let p = o["backendRepo"] as? String, !p.isEmpty {
        return p
    }
    return "\(NSHomeDirectory())/accessory-location"
}

func resolveUV() -> String {
    let candidates = [
        "/opt/homebrew/bin/uv",
        "/usr/local/bin/uv",
        "\(NSHomeDirectory())/.local/bin/uv",
    ]
    for c in candidates where FileManager.default.isExecutableFile(atPath: c) { return c }
    return candidates[0]
}

let REPO_DIR = resolveRepoDir()
let UV_PATH = resolveUV()
let IDENTITY_DIR = "\(NSHomeDirectory())/Library/Application Support/accessory-location/identity"
let AUTH_HELPER = "tools/local_mfi_v3_helper.py"

struct Preset: Identifiable, Hashable {
    let id = UUID()
    let name: String
    let lat: Double
    let lon: Double
    let span: Double
}

let Presets: [Preset] = [
    Preset(name: "香港 · 九龙旺角", lat: 22.3193, lon: 114.1694, span: 0.03),
    Preset(name: "香港 · 中环", lat: 22.2819, lon: 114.1588, span: 0.02),
    Preset(name: "香港 · 尖沙咀", lat: 22.2976, lon: 114.1722, span: 0.02),
    Preset(name: "东京 · 涩谷", lat: 35.6580, lon: 139.7016, span: 0.03),
    Preset(name: "新加坡 · 滨海湾", lat: 1.2834, lon: 103.8607, span: 0.03),
    Preset(name: "旧金山 · 联合广场", lat: 37.7880, lon: -122.4075, span: 0.03),
    Preset(name: "北京 · 天安门", lat: 39.9087, lon: 116.3975, span: 0.03),
    Preset(name: "上海 · 人民广场", lat: 31.2304, lon: 121.4737, span: 0.03),
]

// MARK: - 发送器（iAP2 配件通道）

@MainActor
final class Sender: ObservableObject {
    @Published var log: String = ""
    @Published var phase: Phase = .idle
    @Published var ackCount: Int = 0
    @Published var target: String = "—"
    @Published var deviceSeen: Bool = false
    @Published var authed: Bool = false

    enum Phase: String {
        case idle = "空闲"
        case starting = "启动中"
        case linked = "链路就绪"
        case identified = "身份已接受"
        case authenticated = "认证通过"
        case streaming = "正在发送"
        case error = "出错"
    }

    @Published var persist: Bool = true          // 持续发送：一段结束自动续接
    @Published var live: Bool = false            // 发送器进程是否存活
    @Published var sessions: Int = 0             // 已完成/正在进行的段数

    private var proc: Process?
    private var buffer = Data()
    private var lastLat: Double = 22.3193
    private var lastLon: Double = 114.1694
    private var userStopped = true
    private var pendingRestart: DispatchWorkItem?
    private var sessionStartedAt: Date?
    private var failStreak = 0

    var isRunning: Bool { live }

    func append(_ s: String) {
        log += s.hasSuffix("\n") ? s : s + "\n"
        if log.count > 60000 { log = String(log.suffix(30000)) }
    }

    func preflight() -> String? {
        let fm = FileManager.default
        guard fm.fileExists(atPath: "\(REPO_DIR)/pyproject.toml") else {
            return "找不到仓库：\(REPO_DIR)"
        }
        guard fm.isExecutableFile(atPath: UV_PATH) else { return "找不到 uv：\(UV_PATH)" }
        guard fm.fileExists(atPath: "\(IDENTITY_DIR)/certificate.p7b"),
              fm.fileExists(atPath: "\(IDENTITY_DIR)/identity.pk8") else {
            return "缺少认证材料：\(IDENTITY_DIR)（可执行 tools/import_diplay_identity.py --download 导入）"
        }
        return nil
    }

    func start(lat: Double, lon: Double) {
        userStopped = false
        pendingRestart?.cancel(); pendingRestart = nil
        failStreak = 0
        sessions = 0
        stop(quiet: true)
        lastLat = lat
        lastLon = lon
        launch(lat: lat, lon: lon)
    }

    private func launch(lat: Double, lon: Double) {
        if let problem = preflight() {
            append("✗ \(problem)")
            phase = .error
            return
        }

        ackCount = 0
        authed = false
        deviceSeen = false
        target = String(format: "%.6f, %.6f", lat, lon)
        phase = .starting
        sessions += 1
        sessionStartedAt = Date()
        append("▸ 第 \(sessions) 段会话启动 → \(target)")
        append("  依赖上游 accessory-location（GPL-3.0），证书与私钥仅存本机")

        let p = Process()
        p.executableURL = URL(fileURLWithPath: UV_PATH)
        p.arguments = ["run", "--no-sync", "accessory-location", "send",
                       "--transport", "usb",
                       "--auth-helper", AUTH_HELPER,
                       "--latitude", String(format: "%.6f", lat),
                       "--longitude", String(format: "%.6f", lon),
                       "--duration", "3600"]
        p.currentDirectoryURL = URL(fileURLWithPath: REPO_DIR)

        var env = ProcessInfo.processInfo.environment
        env["PATH"] = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:\(NSHomeDirectory())/.local/bin"
        env["ACCESSORY_MFI_CERT_FILE"] = "\(IDENTITY_DIR)/certificate.p7b"
        env["ACCESSORY_MFI_KEY_FILE"] = "\(IDENTITY_DIR)/identity.pk8"
        env["PYTHONUNBUFFERED"] = "1"
        env["LANG"] = "en_US.UTF-8"
        p.environment = env

        let outPipe = Pipe()
        p.standardOutput = outPipe
        p.standardError = outPipe
        outPipe.fileHandleForReading.readabilityHandler = { [weak self] h in
            let d = h.availableData
            guard !d.isEmpty else { return }
            Task { @MainActor in self?.consume(d) }
        }
        p.terminationHandler = { [weak self] proc in
            let code = proc.terminationStatus
            Task { @MainActor in
                guard let self else { return }
                outPipe.fileHandleForReading.readabilityHandler = nil
                self.proc = nil
                self.live = false
                self.append("■ 第 \(self.sessions) 段结束（code \(code)）")

                // 判断这一段是不是很快就挂了：短命会话计入失败退避
                if let t = self.sessionStartedAt, Date().timeIntervalSince(t) > 60 {
                    self.failStreak = 0
                } else {
                    self.failStreak += 1
                }

                if self.userStopped {
                    if self.phase != .error { self.phase = .idle }
                } else if self.persist {
                    self.scheduleRestart()
                } else {
                    if self.phase != .error { self.phase = .idle }
                    self.append("  未开启持续发送，会话到此为止")
                }
            }
        }

        do {
            try p.run()
            proc = p
            live = true
            append("  发送器 PID \(p.processIdentifier)，等待手机请求定位…（持续模式：\(persist ? "开" : "关")）")
        } catch {
            append("✗ 无法启动：\(error.localizedDescription)")
            phase = .error
            live = false
            failStreak += 1
            if !userStopped && persist { scheduleRestart() }
        }
    }

    private func scheduleRestart() {
        guard persist, !userStopped else { return }
        let delay = min(30.0, 2.0 * pow(2.0, Double(min(failStreak, 4))))
        append("↻ \(String(format: "%.0f", delay)) 秒后自动续接（连续失败 \(failStreak) 次）")
        let work = DispatchWorkItem { [weak self] in
            guard let self else { return }
            Task { @MainActor in
                guard self.persist, !self.userStopped, self.proc == nil else { return }
                self.launch(lat: self.lastLat, lon: self.lastLon)
            }
        }
        pendingRestart = work
        DispatchQueue.main.asyncAfter(deadline: .now() + delay, execute: work)
    }

    func stop(quiet: Bool = false) {
        userStopped = true
        pendingRestart?.cancel()
        pendingRestart = nil
        guard let p = proc else {
            live = false
            if !quiet { append("■ 没有正在运行的发送器") }
            phase = .idle
            return
        }
        if p.isRunning {
            p.terminate()
            if !quiet { append("■ 已请求停止，配件断开后手机会回到真实定位") }
        }
        proc = nil
        live = false
        phase = .idle
        if !quiet {
            append("  若地图仍停在旧位置：拔线 → 关一次定位服务（约 10 秒）→ 再打开 → 地图重新请求位置")
        }
    }

    private func consume(_ data: Data) {
        buffer.append(data)
        while let nl = buffer.firstIndex(of: 0x0A) {
            let lineData = buffer[buffer.startIndex..<nl]
            buffer = buffer[buffer.index(after: nl)...]
            if let line = String(data: lineData, encoding: .utf8) {
                handle(line: line.trimmingCharacters(in: .whitespaces))
            }
        }
    }

    private func handle(line: String) {
        guard !line.isEmpty else { return }
        guard let data = line.data(using: .utf8),
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let event = obj["event"] as? String else {
            append("  \(line)")
            return
        }
        switch event {
        case "device_connected":
            deviceSeen = true
            phase = .starting
            append("✓ 检测到 USB 设备")
        case "link_ready":
            phase = .linked
            append("✓ iAP2 链路握手成功")
        case "identification_accepted":
            phase = .identified
            append("✓ 配件身份被设备接受")
        case "authentication_succeeded":
            authed = true
            phase = .authenticated
            append("✓ 配件认证通过（MFi-v3）")
        case "location_requested":
            append("✓ 手机请求定位，开始发送 GGA/RMC")
        case "location_link_acknowledged":
            ackCount = obj["count"] as? Int ?? ackCount + 1
            phase = .streaming
            if ackCount <= 3 || ackCount % 20 == 0 { append("· 已发送 \(ackCount) 帧，链路确认正常") }
        case "location_stopped":
            append("· 手机停止订阅定位数据")
        case "finished":
            let identified = obj["identified"] as? Bool ?? false
            let auth = obj["authenticated"] as? Bool ?? false
            append("■ 会话结束：识别 \(identified ? "成功" : "失败")，认证 \(auth ? "成功" : "失败")，确认帧 \(obj["location_packets_acknowledged"] ?? 0)")
        default:
            break // message 之类的协议细节不刷屏
        }
    }
}

// MARK: - 地图

final class MapCoordinator: NSObject, MKMapViewDelegate {
    let pin = MKPointAnnotation()
    var onPick: ((CLLocationCoordinate2D) -> Void)?
    var lastSpan: Double = 0

    @objc func handleClick(_ g: NSClickGestureRecognizer) {
        guard let mv = g.view as? MKMapView else { return }
        let c = mv.convert(g.location(in: mv), toCoordinateFrom: mv)
        onPick?(c)
    }

    func mapView(_ mapView: MKMapView, viewFor annotation: MKAnnotation) -> MKAnnotationView? {
        guard annotation is MKPointAnnotation else { return nil }
        let id = "pin"
        let v = mapView.dequeueReusableAnnotationView(withIdentifier: id) as? MKMarkerAnnotationView
            ?? MKMarkerAnnotationView(annotation: annotation, reuseIdentifier: id)
        v.annotation = annotation
        v.markerTintColor = .systemRed
        v.canShowCallout = false
        return v
    }
}

struct MapView: NSViewRepresentable {
    var center: CLLocationCoordinate2D
    var span: Double
    var pin: CLLocationCoordinate2D?
    var onPick: (CLLocationCoordinate2D) -> Void

    func makeCoordinator() -> MapCoordinator { MapCoordinator() }

    func makeNSView(context: Context) -> MKMapView {
        let mv = MKMapView()
        mv.delegate = context.coordinator
        mv.showsCompass = true
        mv.showsZoomControls = true
        mv.isRotateEnabled = false
        mv.isPitchEnabled = false
        context.coordinator.onPick = onPick
        mv.addGestureRecognizer(NSClickGestureRecognizer(target: context.coordinator,
                                                         action: #selector(MapCoordinator.handleClick(_:))))
        mv.addAnnotation(context.coordinator.pin)
        mv.setRegion(MKCoordinateRegion(center: center,
                                        span: MKCoordinateSpan(latitudeDelta: span, longitudeDelta: span)),
                     animated: false)
        context.coordinator.lastSpan = span
        return mv
    }

    func updateNSView(_ mv: MKMapView, context: Context) {
        context.coordinator.onPick = onPick
        let cur = mv.region.center
        let moved = abs(cur.latitude - center.latitude) > 0.0005 || abs(cur.longitude - center.longitude) > 0.0005
        let zoomed = abs(span - context.coordinator.lastSpan) > 0.0001
        if moved || zoomed {
            mv.setRegion(MKCoordinateRegion(center: center,
                                            span: MKCoordinateSpan(latitudeDelta: span, longitudeDelta: span)),
                         animated: true)
            context.coordinator.lastSpan = span
        }
        if let p = pin { context.coordinator.pin.coordinate = p }
    }
}

// MARK: - 界面

struct ContentView: View {
    @ObservedObject var sender: Sender

    @State private var lat: Double = 22.3193
    @State private var lon: Double = 114.1694
    @State private var span: Double = 0.03
    @State private var mapCenter = CLLocationCoordinate2D(latitude: 22.3193, longitude: 114.1694)
    @State private var pin: CLLocationCoordinate2D? = CLLocationCoordinate2D(latitude: 22.3193, longitude: 114.1694)
    @State private var latText = "22.319300"
    @State private var lonText = "114.169400"
    @State private var presetID: UUID? = Presets.first?.id

    var body: some View {
        HStack(spacing: 0) {
            MapView(center: mapCenter, span: span, pin: pin) { c in
                lat = c.latitude; lon = c.longitude
                latText = String(format: "%.6f", c.latitude)
                lonText = String(format: "%.6f", c.longitude)
                pin = c
                presetID = nil
            }
            .frame(minWidth: 520)
            .overlay(alignment: .topLeading) {
                VStack(alignment: .leading, spacing: 3) {
                    Text("点地图任意位置取点")
                        .font(.system(size: 10, weight: .medium))
                        .foregroundStyle(.white.opacity(0.85))
                    Text(String(format: "%.6f, %.6f", lat, lon))
                        .font(.system(size: 13, weight: .semibold, design: .monospaced))
                        .foregroundStyle(.white)
                }
                .padding(.horizontal, 10)
                .padding(.vertical, 7)
                .background(.black.opacity(0.55), in: RoundedRectangle(cornerRadius: 8))
                .padding(12)
            }

            Divider()
            panel.frame(width: 350).background(Color(nsColor: .windowBackgroundColor))
        }
        .frame(minHeight: 640)
        .onAppear {
            sender.append("TetherPin Mac · iAP2 配件通道（GPL-3.0 上游 accessory-location）")
            sender.append("仓库：\(REPO_DIR)")
            if let problem = sender.preflight() { sender.append("⚠ \(problem)") }
            else { sender.append("✓ 运行环境就绪，可直接「开始发送」") }
        }
    }

    private var panel: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                // 状态
                box("链路状态") {
                    HStack(spacing: 8) {
                        Circle().fill(phaseColor).frame(width: 8, height: 8)
                        Text(sender.phase.rawValue).font(.system(size: 12, weight: .semibold))
                        Spacer()
                        Text("第 \(max(sender.sessions, 0)) 段 · 帧 \(sender.ackCount)")
                            .font(.system(size: 11, design: .monospaced))
                            .foregroundStyle(.secondary)
                    }
                    HStack(spacing: 10) {
                        tag("USB", sender.deviceSeen)
                        tag("识别", sender.phase == .identified || sender.authed || sender.phase == .streaming)
                        tag("认证", sender.authed)
                        tag("发送", sender.phase == .streaming)
                    }
                    Text("目标 \(sender.target)")
                        .font(.system(size: 11, design: .monospaced))
                        .foregroundStyle(.secondary)
                }

                // 预设
                box("城市预设") {
                    Picker("", selection: Binding(get: { presetID }, set: { id in
                        guard let p = Presets.first(where: { $0.id == id }) else { return }
                        presetID = id
                        lat = p.lat; lon = p.lon; span = p.span
                        latText = String(format: "%.6f", p.lat)
                        lonText = String(format: "%.6f", p.lon)
                        mapCenter = CLLocationCoordinate2D(latitude: p.lat, longitude: p.lon)
                        pin = mapCenter
                    })) {
                        Text("自定义 / 地图取点").tag(UUID?.none)
                        ForEach(Presets) { Text($0.name).tag(UUID?.some($0.id)) }
                    }
                    .labelsHidden().pickerStyle(.menu)
                }

                // 坐标
                box("坐标（十进制度）") {
                    HStack(spacing: 8) {
                        labeled("纬度", $latText)
                        labeled("经度", $lonText)
                    }
                    Button("应用到地图") {
                        guard let la = Double(latText), let lo = Double(lonText),
                              (-90...90).contains(la), (-180...180).contains(lo) else {
                            sender.append("✗ 坐标不合法")
                            return
                        }
                        lat = la; lon = lo
                        mapCenter = CLLocationCoordinate2D(latitude: la, longitude: lo)
                        pin = mapCenter
                        presetID = nil
                    }
                    .controlSize(.small)
                }

                // 操作
                VStack(spacing: 8) {
                    Toggle(isOn: $sender.persist) {
                        VStack(alignment: .leading, spacing: 1) {
                            Text("持续发送").font(.system(size: 12, weight: .medium))
                            Text("每段上限 1 小时，结束后自动续接，直到手动停止")
                                .font(.system(size: 9.5))
                                .foregroundStyle(.secondary)
                        }
                    }
                    .toggleStyle(.switch)
                    .controlSize(.mini)

                    Button {
                        sender.start(lat: lat, lon: lon)
                    } label: {
                        Label("开始发送定位", systemImage: "antenna.radiowaves.left.and.right")
                            .frame(maxWidth: .infinity)
                    }
                    .buttonStyle(.borderedProminent)
                    .controlSize(.large)
                    .disabled(sender.isRunning)

                    Button {
                        sender.stop()
                    } label: {
                        Label("停止并恢复真实定位", systemImage: "stop.circle")
                            .frame(maxWidth: .infinity)
                    }
                    .controlSize(.large)
                    .disabled(!sender.isRunning)
                }

                // 日志
                box("事件流") {
                    ScrollView {
                        Text(sender.log.isEmpty ? "…" : sender.log)
                            .font(.system(size: 10, design: .monospaced))
                            .textSelection(.enabled)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                    .frame(height: 210)
                    .padding(6)
                    .background(Color(nsColor: .textBackgroundColor), in: RoundedRectangle(cornerRadius: 6))
                }

                Text("说明：走 iAP2 配件认证（与 TetherPin 同源），需要一条支持数据传输的线，手机需解锁并信任本机。停止后若地图仍显示旧位置，关一次定位服务约 10 秒再打开。")
                    .font(.system(size: 10))
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(16)
        }
    }

    private var phaseColor: Color {
        switch sender.phase {
        case .idle: return .gray
        case .error: return .red
        case .streaming: return .green
        default: return .orange
        }
    }

    private func tag(_ t: String, _ on: Bool) -> some View {
        Text(t)
            .font(.system(size: 9, weight: .medium))
            .padding(.horizontal, 6).padding(.vertical, 2)
            .background(on ? Color.green.opacity(0.18) : Color.gray.opacity(0.12),
                        in: Capsule())
            .foregroundStyle(on ? .green : .secondary)
    }

    private func labeled(_ title: String, _ binding: Binding<String>) -> some View {
        VStack(alignment: .leading, spacing: 3) {
            Text(title).font(.system(size: 10)).foregroundStyle(.secondary)
            TextField("", text: binding)
                .textFieldStyle(.roundedBorder)
                .font(.system(size: 12, design: .monospaced))
        }
    }

    @ViewBuilder
    private func box<C: View>(_ title: String, @ViewBuilder content: () -> C) -> some View {
        VStack(alignment: .leading, spacing: 7) {
            Text(title.uppercased())
                .font(.system(size: 9.5, weight: .semibold))
                .foregroundStyle(.secondary)
                .tracking(0.5)
            content()
        }
    }
}

// MARK: - 入口

final class AppDelegate: NSObject, NSApplicationDelegate {
    weak var sender: Sender?
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
    func applicationWillTerminate(_ notification: Notification) {
        // 退出时连带结束子进程，避免留下占用配件通道的孤儿进程
        sender?.stop(quiet: true)
    }
}

@main
struct TetherPinMacApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var delegate
    @StateObject private var sender = Sender()

    var body: some Scene {
        WindowGroup("TetherPin Mac") {
            ContentView(sender: sender)
                .onAppear { delegate.sender = sender }
        }
        .windowResizability(.contentMinSize)
    }
}
