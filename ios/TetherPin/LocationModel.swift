import CoreLocation
import Combine
import Foundation

@MainActor
final class LocationModel: NSObject, ObservableObject, @preconcurrency CLLocationManagerDelegate {
    @Published private(set) var status = "在地图上选一个位置"
    @Published private(set) var running = false
    @Published private(set) var stopping = false
    @Published private(set) var hasIdentity = false
    @Published private(set) var phoneLocation: CLLocation?
    @Published private(set) var endpointStatus: String?
    @Published private(set) var lastError: String?

    @Published private(set) var targetDistance: CLLocationDistance?
    @Published private(set) var events: [SessionEvent] = []
    @Published private(set) var frame: GPSFrame?
    @Published private(set) var acknowledgements = 0
    @Published private(set) var confirmed = false
    @Published private(set) var disabledAt: Date?
    @Published var altitude = 10.0
    private var backgroundActivity: CLBackgroundActivitySession?
    private var monitor = FixMonitor()
    private(set) var sessionID = UUID()
    private var revision = 0
    private var lastMeasurement: Date?
    private var sentAt: Date?
    private var hadDelivery = false
    private var freshnessTask: Task<Void, Never>?

    private let manager = CLLocationManager()
    private var signer: RLMFiSigner?
    private var session: AccessorySession?
    private var target: CLLocation?
    private var restoreAfter: Date?
    private var restoreTask: Task<Void, Never>?
    private var handshakeStage: AccessorySession.Stage?
    private var isProbe = false

    override init() {
        super.init()
        manager.delegate = self
        manager.desiredAccuracy = kCLLocationAccuracyBest
        manager.pausesLocationUpdatesAutomatically = false
        manager.showsBackgroundLocationIndicator = true
        if let certificate = Bundle.main.url(forResource: "certificate", withExtension: "p7b"),
           let key = Bundle.main.url(forResource: "identity", withExtension: "pk8") {
            do {
                signer = try RLMFiSigner(certificateData: Data(contentsOf: certificate), privateKeyData: Data(contentsOf: key))
                hasIdentity = true
            } catch {
                lastError = "内置身份加载失败：\(error.localizedDescription)"
            }
        }
    }

    func log(_ message: String) {
        events.append(SessionEvent(message: message))
        if events.count > 250 { events.removeFirst(events.count - 250) }
        traceLocation(message)
    }

    func clearEvents() { events.removeAll() }

    func move(to coordinate: CLLocationCoordinate2D) {
        guard running, !stopping, !isProbe, let session,
              CLLocationCoordinate2DIsValid(coordinate) else { return }
        target = CLLocation(latitude: coordinate.latitude, longitude: coordinate.longitude)
        clearMeasurement()
        revision = session.update(TargetLocation(latitude: coordinate.latitude,
                                                 longitude: coordinate.longitude, altitude: altitude))
        log("已切换目标，等待新坐标确认")
        status = "正在切换目标"
        endpointStatus = nil
    }

    func refresh() {
        guard !stopping else { return }
        log("重新请求系统定位")
        if !running, restoreAfter != nil {
            waitForRestoration()
        } else {
            requestPhoneLocation()
        }
    }

    func requestPhoneLocation() {
        if manager.authorizationStatus == .notDetermined {
            manager.requestWhenInUseAuthorization()
        } else {
            updateLocationSubscription()
        }
    }

    func loadIdentity(_ result: Result<[URL], Error>) {
        do {
            let files = try result.get()
            guard files.count == 2,
                  let certificate = files.first(where: { $0.pathExtension.lowercased() == "p7b" }),
                  let key = files.first(where: {
                      ["pk8", "x963"].contains($0.pathExtension.lowercased())
                  }) else {
                lastError = "请选择一个 .p7b 证书和一个 .pk8 或 .x963 私钥。"
                return
            }
            signer = try RLMFiSigner(certificateData: readFile(certificate), privateKeyData: readFile(key))
            hasIdentity = true
            lastError = nil
        } catch {
            if (error as NSError).code != NSUserCancelledError {
                lastError = error.localizedDescription
            }
        }
    }

    func start(at coordinate: CLLocationCoordinate2D, probe: Bool = false) {
        guard !running, !stopping, CLLocationCoordinate2DIsValid(coordinate) else { return }
        restoreTask?.cancel()
        restoreAfter = nil
        lastError = nil
        endpointStatus = nil
        handshakeStage = nil
        hadDelivery = false
        clearMeasurement()
        isProbe = probe || signer == nil
        target = isProbe ? nil : CLLocation(latitude: coordinate.latitude, longitude: coordinate.longitude)
        sessionID = UUID()
        let session = AccessorySession()
        self.session = session
        running = true
        status = isProbe ? "正在检测本机配件通道" : "正在连接本机定位配件"

        if !isProbe {
            requestPhoneLocation()
        }
        revision = session.update(TargetLocation(latitude: coordinate.latitude,
                                                 longitude: coordinate.longitude, altitude: altitude))
        log(isProbe ? "开始通道检测" : "开始定位")
        session.start(signer: isProbe ? nil : signer) { [weak self] stage in
            DispatchQueue.main.async { self?.advanced(to: stage) }
        } didFinish: { [weak self] error in
            DispatchQueue.main.async { self?.finished(error: error) }
        }
    }

    func stop() {
        guard running, !stopping else { return }
        stopping = true
        clearMeasurement()
        status = "正在断开配件"
        session?.stop()
    }

    func locationManagerDidChangeAuthorization(_ manager: CLLocationManager) {
        traceLocation("location authorization=\(manager.authorizationStatus.rawValue) accuracy=\(manager.accuracyAuthorization.rawValue)")
        if manager.authorizationStatus == .denied || manager.authorizationStatus == .restricted {
            if disabledAt == nil { disabledAt = Date() }
            log("定位不可用，请检查系统总开关和 App 权限")
            lastError = "定位不可用，请检查系统定位服务和 App 权限。"
        } else if disabledAt != nil {
            disabledAt = nil
            lastError = nil
            log("定位权限恢复")
        }
        updateLocationSubscription()
    }

    func locationManager(_ manager: CLLocationManager, didUpdateLocations locations: [CLLocation]) {
        guard let fix = locations.last, fix.horizontalAccuracy >= 0 else { return }
        phoneLocation = fix
        if running, !stopping { measure(fix) }
        guard let source = fix.sourceInformation else { return }
        if let restoreAfter,
           fix.timestamp >= restoreAfter,
           !source.isProducedByAccessory,
           !source.isSimulatedBySoftware {
            self.restoreAfter = nil
            restoreTask?.cancel()
            restoreTask = nil
            manager.stopUpdatingLocation()
            status = "已恢复手机定位"
            log(status)
            return
        }
    }

    private func clearMeasurement() {
        freshnessTask?.cancel()
        freshnessTask = nil
        confirmed = false
        session?.setConfirmed(false)
        monitor = FixMonitor()
        lastMeasurement = nil
        acknowledgements = 0
        frame = nil
        sentAt = nil
        targetDistance = nil
    }

    private func measure(_ fix: CLLocation) {
        guard let target, let sentAt, fix.timestamp >= sentAt,
              acknowledgements >= 2, fix.timestamp > (lastMeasurement ?? .distantPast),
              abs(fix.timestamp.timeIntervalSinceNow) < 10 else { return }
        lastMeasurement = fix.timestamp
        let distance = fix.distance(from: target)
        let accessory = fix.sourceInformation?.isProducedByAccessory == true
        targetDistance = distance
        let previousStatus = status
        let frozen = monitor.frozen(fix, accessory: accessory)
        confirmed = accessory && !frozen && distance < 80
        session?.setConfirmed(confirmed)
        if frozen {
            status = "疑似定位冻结，请刷新定位"
        } else if confirmed {
            status = "外设定位已生效"
        } else if accessory {
            status = "外设位置偏离目标"
        } else {
            status = "等待系统采用外设定位"
        }
        if previousStatus != status { log(status) }
        traceLocation("accessory=\(accessory) nearTarget=\(distance < 80)")
        if accessory {
            traceLocation(String(format: "distance=%.2f m", distance))
        }
        freshnessTask?.cancel()
        freshnessTask = Task { [weak self] in
            do {
                try await Task.sleep(for: .seconds(max(0, 10 + fix.timestamp.timeIntervalSinceNow)))
            } catch { return }
            guard let self else { return }
            self.targetDistance = nil
            self.confirmed = false
            self.session?.setConfirmed(false)
            self.status = "定位回报已过期，等待更新"
            self.log(self.status)
            self.updateLocationSubscription()
        }
    }

    private func advanced(to stage: AccessorySession.Stage) {
        if case .delivery = stage { hadDelivery = true }
        guard !stopping else { return }
        handshakeStage = stage

        switch stage {
        case .endpoint: endpointStatus = "本机 iAP2 端点已创建"
        case .link: endpointStatus = "iAP2 链路已握手"
        case .identified: endpointStatus = "定位配件已识别"
        case .authenticated: endpointStatus = "MFi 鉴权通过"
        case .waitingForSubscription:
            clearMeasurement()
            status = "等待系统重新请求定位"
            endpointStatus = "定位订阅未激活"
            updateLocationSubscription()
        case .reconnecting(let attempt):
            clearMeasurement()
            status = "正在重连配件（\(attempt)/3）"
            endpointStatus = nil
        case .subscribed(let kinds):
            clearMeasurement()
            endpointStatus = "收到定位订阅 " + kinds.map { $0 == 1 ? "GGA" : "RMC" }.joined(separator: " / ")
        case .delivery(let version, let count, let sample):
            guard version == revision else { return }
            frame = sample
            acknowledgements = count
            endpointStatus = "链路确认 · ACK \(count)"
            if count == 1 {
                sentAt = Date()
                status = "坐标已发送，等待 iOS 采用"
            } else if count == 2 {
                if let phoneLocation { measure(phoneLocation) }
                if freshnessTask == nil {
                    freshnessTask = Task { [weak self] in
                        do { try await Task.sleep(for: .seconds(10)) } catch { return }
                        guard let self else { return }
                        self.status = "尚未收到新位置，请检查定位权限"
                        self.log(self.status)
                    }
                }
            }
            if count == 1 || count.isMultiple(of: 10) {
                log("ACK \(count) · 模拟\(sample.summary)")
            }
            return
        }
        log(endpointStatus ?? status)
        if isProbe, let endpointStatus {
            writeProbe(endpointStatus)
        }
    }

    private func finished(error: String?) {
        traceLocation("session ended, error=\(error != nil)")
        session = nil
        running = false
        stopping = false
        backgroundActivity?.invalidate()
        backgroundActivity = nil
        manager.allowsBackgroundLocationUpdates = false
        log(error ?? "配件会话结束")
        if isProbe {
            status = handshakeStage == .link ? "本机配件通道检测通过" : "配件通道检测结束"
            lastError = handshakeStage == .link ? nil : error
            writeProbe(lastError ?? status)
            return
        }
        lastError = error
        target = nil
        clearMeasurement()
        endpointStatus = nil

        guard hadDelivery || handshakeStage == .authenticated else {
            manager.stopUpdatingLocation()
            status = error == nil ? "配件已断开" : "定位会话失败"
            return
        }

        waitForRestoration()
    }

    private func waitForRestoration() {
        restoreTask?.cancel()
        manager.stopUpdatingLocation()
        phoneLocation = nil
        restoreAfter = .now
        status = "配件已断开，等待手机定位"
        restoreTask = Task { [weak self] in
            do {
                try await Task.sleep(for: .seconds(15))
            } catch {
                return
            }
            guard let self, self.restoreAfter != nil else { return }
            self.manager.stopUpdatingLocation()
            self.restoreTask = nil
            self.status = "尚未确认恢复，请点刷新定位重试。"
            self.log(self.status)
        }
        updateLocationSubscription()
    }

    private func updateLocationSubscription() {
        guard manager.authorizationStatus == .authorizedWhenInUse
                || manager.authorizationStatus == .authorizedAlways else { return }
        if (running && !isProbe) || (restoreAfter != nil && restoreTask != nil) {
            if running && !isProbe && backgroundActivity == nil {
                backgroundActivity = CLBackgroundActivitySession()
            }
            manager.allowsBackgroundLocationUpdates = running && !isProbe
            manager.startUpdatingLocation()
        } else {
            manager.requestLocation()
        }
    }

    func locationManager(_ manager: CLLocationManager, didFailWithError error: Error) {
        if (error as? CLError)?.code != .locationUnknown {
            lastError = error.localizedDescription
        }
    }

    private func writeProbe(_ message: String) {
        let line = "[TetherPin] \(message)\n"
        try? FileHandle.standardOutput.write(contentsOf: Data(line.utf8))
    }

    private func readFile(_ url: URL) throws -> Data {
        let scoped = url.startAccessingSecurityScopedResource()
        defer { if scoped { url.stopAccessingSecurityScopedResource() } }
        let handle = try FileHandle(forReadingFrom: url)
        defer { try? handle.close() }
        let limit = 64 * 1024
        guard let data = try handle.read(upToCount: limit + 1), !data.isEmpty, data.count <= limit else {
            throw CocoaError(.fileReadCorruptFile)
        }
        return data
    }
}
