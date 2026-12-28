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
        let session = AccessorySession()
        self.session = session
        running = true
        status = isProbe ? "正在检测本机配件通道" : "正在连接本机定位配件"

        if !isProbe {
            requestPhoneLocation()
        }
        let location = TargetLocation(latitude: coordinate.latitude, longitude: coordinate.longitude)
        session.start(target: location, signer: isProbe ? nil : signer) { [weak self] stage in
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
            manager.stopUpdatingLocation()
            status = "已恢复手机定位"
            traceLocation("phone location restored")
            return
        }
    }

    private func clearMeasurement() {
        freshnessTask?.cancel()
        freshnessTask = nil
        sentAt = nil
        targetDistance = nil
    }

    private func measure(_ fix: CLLocation) {
        guard let target, let sentAt, fix.timestamp >= sentAt,
              handshakeStage == .confirmedDelivery,
              abs(fix.timestamp.timeIntervalSinceNow) < 10 else { return }
        let distance = fix.distance(from: target)
        let accessory = fix.sourceInformation?.isProducedByAccessory == true
        targetDistance = distance
        if accessory && distance < 80 {
            status = "外设定位已生效"
        } else if accessory {
            status = "外设位置偏离目标"
        } else {
            status = "等待系统采用外设定位"
        }
        traceLocation("accessory=\(accessory) nearTarget=\(distance < 80)")
        if accessory {
            traceLocation(String(format: "distance=%.2f m", distance))
        }
        freshnessTask?.cancel()
        freshnessTask = Task { [weak self] in
            do {
                try await Task.sleep(for: .seconds(max(0, 10 + fix.timestamp.timeIntervalSinceNow)))
            } catch { return }
            self?.targetDistance = nil
            self?.status = "定位回报已过期，等待更新"
        }
    }

    private func advanced(to stage: AccessorySession.Stage) {
        if stage == .sent { hadDelivery = true }
        guard !stopping else { return }
        handshakeStage = stage
        traceLocation("stage=\(stage)")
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
        case .sent:
            clearMeasurement()
            sentAt = Date()
            endpointStatus = "坐标已发送并获链路确认"
            status = "坐标已发送，等待 iOS 采用"
        case .confirmedDelivery:
            if let phoneLocation { measure(phoneLocation) }
            freshnessTask = freshnessTask ?? Task { [weak self] in
                do { try await Task.sleep(for: .seconds(10)) } catch { return }
                self?.status = "尚未收到新位置，请检查定位权限"
            }
        }
        if isProbe, let endpointStatus {
            writeProbe(endpointStatus)
        }
    }

    private func finished(error: String?) {
        traceLocation("session ended, error=\(error != nil)")
        session = nil
        running = false
        stopping = false
        manager.allowsBackgroundLocationUpdates = false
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
            self.status = "尚未确认恢复，请点左上角重新定位。"
            traceLocation("phone location restore timeout")
        }
        updateLocationSubscription()
    }

    private func updateLocationSubscription() {
        guard manager.authorizationStatus == .authorizedWhenInUse
                || manager.authorizationStatus == .authorizedAlways else { return }
        if (running && !isProbe) || (restoreAfter != nil && restoreTask != nil) {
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
