import Foundation

/// One accessory endpoint at a time. The worker owns the link and performs teardown.
final class AccessorySession: @unchecked Sendable {
    enum Stage: Sendable, Equatable {
        case endpoint
        case link
        case identified
        case authenticated
        case waitingForSubscription
        case subscribed([UInt16])
        case delivery(Int, Int, GPSFrame)
        case reconnecting(Int)
    }

    private let queue = DispatchQueue(label: "app.tetherpin.accessory", qos: .userInitiated)
    private let lock = NSLock()
    private var stopping = false

    private var currentTarget = TargetLocation(latitude: 0, longitude: 0)
    private var revision = 0
    private var lockedOn = false

    func update(_ target: TargetLocation) -> Int {
        lock.lock()
        defer { lock.unlock() }
        revision += 1
        currentTarget = target
        lockedOn = false
        return revision
    }

    func setConfirmed(_ confirmed: Bool) {
        lock.lock()
        lockedOn = confirmed
        lock.unlock()
    }

    private func snapshot() -> (TargetLocation, Int, Bool) {
        lock.lock()
        defer { lock.unlock() }
        return (currentTarget, revision, lockedOn)
    }

    func stop() {
        lock.lock()
        stopping = true
        lock.unlock()
    }

    private var isStopping: Bool {
        lock.lock()
        defer { lock.unlock() }
        return stopping
    }

    func start(
        signer: RLMFiSigner?,
        didAdvance: @escaping @Sendable (Stage) -> Void,
        didFinish: @escaping @Sendable (String?) -> Void
    ) {
        queue.async {
            var retries = 0
            while !self.isStopping {
                let started = ProcessInfo.processInfo.systemUptime
                do {
                    try self.run(signer: signer, didAdvance: didAdvance)
                    break
                } catch {
                    if self.isStopping { break }
                    if ProcessInfo.processInfo.systemUptime - started > 90 { retries = 0 }
                    let retryable = (error as? SessionError)?.retryable ?? true
                    guard signer != nil, retryable, retries < 3 else {
                        didFinish(error.localizedDescription)
                        return
                    }
                    retries += 1
                    didAdvance(.reconnecting(retries))
                    let deadline = ProcessInfo.processInfo.systemUptime + Double(1 << (retries - 1))
                    while !self.isStopping && ProcessInfo.processInfo.systemUptime < deadline {
                        Thread.sleep(forTimeInterval: 0.1)
                    }
                }
            }
            didFinish(nil)
        }
    }

    private func run(
        signer: RLMFiSigner?,
        didAdvance: (Stage) -> Void
    ) throws {
        guard !isStopping else { return }
        let transport = try RLVirtualAccessoryTransport(eventHandler: nil)
        defer { transport.close() }
        didAdvance(.endpoint)

        let link = IAP2Link(socket: transport.socket, shouldCancel: { self.isStopping })
        try link.handshake()
        didAdvance(.link)

        var identified = false
        var authenticated = false
        var lastReportAt: [UInt16: TimeInterval] = [:]
        var fastSendUntil: TimeInterval = 0
        var minimumInterval: [UInt16: TimeInterval] = [:]
        var acknowledgedReports = 0
        var waitingSince: TimeInterval?
        var activeRevision = 0
        var telemetry = GPSTelemetry()

        func nextReportTime(for kind: UInt16, at now: TimeInterval) -> TimeInterval {
            let interval = max(now < fastSendUntil ? 0.25 : 1, minimumInterval[kind, default: 0.25])
            return lastReportAt[kind, default: -.infinity] + interval
        }

        defer {
            if authenticated {
                let invalid = NMEAGenerator.voidLocationSentences()
                let sentences = lastReportAt.keys.sorted().compactMap { invalid[$0] }
                if !sentences.isEmpty,
                   let message = try? NMEAGenerator.locationMessage(sentences: sentences) {
                    link.sendBestEffort(message)
                }
            }
            link.sendReset()
        }

        // With no identity, the successful link handshake is the end of the diagnostic.
        guard let signer else { return }

        let handshakeDeadline = ProcessInfo.processInfo.systemUptime + 15
        while !isStopping {
            let now = ProcessInfo.processInfo.systemUptime
            if !(identified && authenticated), now >= handshakeDeadline {
                throw SessionError.authenticationTimeout
            }

            let nextDue = lastReportAt.keys.map { nextReportTime(for: $0, at: now) }.min()
            let receiveTimeout = nextDue.map { min(0.2, max(0.01, $0 - now)) } ?? 0.2
            if let message = try link.receive(timeout: receiveTimeout) {
                switch message.identifier {
                case 0x1D00:
                    try link.send(NMEAGenerator.identificationMessage(
                        name: "TetherPin", model: "TetherPin iOS", manufacturer: "xmz28",
                        serialNumber: "TETHERPIN-IOS"
                    ))
                case 0x1D02:
                    identified = true
                    didAdvance(.identified)
                case 0x1D03:
                    throw SessionError.identificationRejected
                case 0xAA00:
                    try link.send(RLIAP2Message(
                        identifier: 0xAA01,
                        body: RLIAP2Parameter.encode(0, data: signer.certificateContainerData)
                    ))
                case 0xAA02:
                    let fields = try RLIAP2Parameter.parseParameters(from: message.body)
                    let challenges = fields.filter { $0.identifier == 0 }
                    guard challenges.count == 1 else { throw SessionError.invalidChallenge }
                    let signature = try signer.signChallenge(challenges[0].data)
                    try link.send(RLIAP2Message(
                        identifier: 0xAA03,
                        body: RLIAP2Parameter.encode(0, data: signature)
                    ))
                case 0xAA04:
                    throw SessionError.authenticationRejected
                case 0xAA05:
                    authenticated = true
                    didAdvance(.authenticated)
                case 0xFFFA:
                    acknowledgedReports = 0
                    lastReportAt.removeAll()
                    minimumInterval.removeAll()
                    let fields = try RLIAP2Parameter.parseParameters(from: message.body)
                    for field in fields {
                        switch field.identifier {
                        case 1 where field.data.isEmpty, 2 where field.data.isEmpty:
                            lastReportAt[field.identifier] = -.infinity
                        case 0x8001 where field.data.count == 4, 0x8002 where field.data.count == 4:
                            let interval = field.data.reduce(UInt32(0)) { ($0 << 8) | UInt32($1) }
                            minimumInterval[field.identifier - 0x8000] = max(0.2, Double(interval) / 1_000)
                        default:
                            break
                        }
                    }
                    fastSendUntil = ProcessInfo.processInfo.systemUptime + 15
                    if !lastReportAt.isEmpty {
                        didAdvance(.subscribed(lastReportAt.keys.sorted()))
                    }
                    traceLocation("subscription=\(lastReportAt.keys.sorted())")
                case 0xFFFC:
                    traceLocation("subscription stopped")
                    acknowledgedReports = 0
                    lastReportAt.removeAll()
                default:
                    break
                }
            }

            guard identified, authenticated, !isStopping else { continue }
            let reportTime = ProcessInfo.processInfo.systemUptime
            if lastReportAt.isEmpty {
                if let waitingSince {
                    if reportTime - waitingSince >= 15 { throw SessionError.subscriptionTimeout }
                } else {
                    waitingSince = reportTime
                    didAdvance(.waitingForSubscription)
                }
                continue
            }
            waitingSince = nil
            let (target, version, confirmed) = snapshot()
            if version != activeRevision {
                activeRevision = version
                acknowledgedReports = 0
                fastSendUntil = reportTime + 15
                telemetry = GPSTelemetry()
            }
            let due = lastReportAt.keys.filter { nextReportTime(for: $0, at: reportTime) <= reportTime }.sorted()
            guard !due.isEmpty else { continue }
            let frame = telemetry.frame(for: target, confirmed: confirmed)
            var location = target
            location.altitude = frame.altitude
            let nmea = try NMEAGenerator.locationSentences(
                for: location, hdop: frame.hdop, satellites: frame.satellites,
                geoidSeparation: NMEAGenerator.estimatedGeoidSeparation(
                    latitude: target.latitude, longitude: target.longitude)
            )
            let sentences = due.compactMap { nmea[$0] }
            try link.send(NMEAGenerator.locationMessage(sentences: sentences))
            for kind in due {
                lastReportAt[kind] = reportTime
            }
            acknowledgedReports += 1
            traceLocation("ack=\(acknowledgedReports)")
            didAdvance(.delivery(version, acknowledgedReports, frame))
        }
    }
}

private enum SessionError: LocalizedError {
    case subscriptionTimeout
    case authenticationTimeout
    case identificationRejected
    case invalidChallenge
    case authenticationRejected

    var retryable: Bool {
        switch self {
        case .subscriptionTimeout, .authenticationTimeout: true
        default: false
        }
    }

    var errorDescription: String? {
        switch self {
        case .subscriptionTimeout: "未收到定位订阅，请检查定位权限后重试。"
        case .authenticationTimeout: "等待配件识别或 MFi 鉴权超时。"
        case .identificationRejected: "iOS 拒绝了定位配件描述。"
        case .invalidChallenge: "收到无效的 MFi 鉴权请求。"
        case .authenticationRejected: "iOS 拒绝了这套 MFi 凭据。"
        }
    }
}

func traceLocation(_ message: String) {
    #if DEBUG
    let seconds = Int(ProcessInfo.processInfo.systemUptime)
    try? FileHandle.standardOutput.write(contentsOf: Data("[TetherPin \(seconds)s] \(message)\n".utf8))
    #endif
}
