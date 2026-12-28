import CoreLocation
import Foundation

// Synthetic test data only. Never interpret these values as phone measurements.
struct GPSFrame: Equatable, Sendable {
    var altitude: Double
    var satellites: Int
    var hdop: Double

    var summary: String {
        String(format: "海拔 %.1f m · %d 星 · HDOP %.1f", altitude, satellites, hdop)
    }
}

struct GPSTelemetry {
    private var satellites = 10
    private var hdop = 0.7
    private var heightOffset = 0.0
    private var tick = 0

    mutating func frame(for target: TargetLocation, confirmed: Bool) -> GPSFrame {
        guard confirmed else {
            return GPSFrame(altitude: target.altitude, satellites: 8, hdop: 0.9)
        }
        tick += 1
        if tick.isMultiple(of: 12) {
            satellites = min(12, max(8, satellites + (Bool.random() ? 1 : -1)))
        }
        if tick.isMultiple(of: 6) {
            let step = satellites >= 11 ? -0.1 : 0.1
            hdop = min(0.9, max(0.5, hdop + (Bool.random() ? step : -step)))
            heightOffset = min(0.5, max(-0.5, heightOffset + (Bool.random() ? 0.1 : -0.1)))
        }
        return GPSFrame(altitude: target.altitude + heightOffset, satellites: satellites, hdop: hdop)
    }
}

// A fixed coordinate alone is normal. Look for sustained accuracy degradation.
struct FixMonitor {
    private var previous: CLLocation?
    private var deteriorating = 0

    mutating func frozen(_ fix: CLLocation, accessory: Bool) -> Bool {
        guard accessory else {
            self = FixMonitor()
            return false
        }
        defer { previous = fix }
        guard let previous, previous.verticalAccuracy >= 0, fix.verticalAccuracy >= 0,
              fix.distance(from: previous) < 1.5 else {
            deteriorating = 0
            return false
        }
        let change = fix.verticalAccuracy - previous.verticalAccuracy
        if change > 0.05 { deteriorating += 1 }
        if change < -0.1 { deteriorating = 0 }
        return deteriorating >= 6 && fix.verticalAccuracy >= 20
    }
}

struct SessionEvent: Identifiable {
    let id = UUID()
    let date = Date()
    let message: String
}
