import Foundation
import SystemConfiguration

struct LAN: Identifiable {
    let name: String
    let address: String
    let wifi: Bool
    var id: String { name + "/" + address }
    var label: String { "\(wifi ? "Wi-Fi" : "以太网") · \(name) · \(address)" }

    static func available() -> [LAN] {
        var interfaces = [String: Bool]()
        for interface in SCNetworkInterfaceCopyAll() as! [SCNetworkInterface] {
            guard let name = SCNetworkInterfaceGetBSDName(interface) as String?,
                  name.hasPrefix("en"), let kind = SCNetworkInterfaceGetInterfaceType(interface) else { continue }
            if kind == kSCNetworkInterfaceTypeIEEE80211 { interfaces[name] = true }
            if kind == kSCNetworkInterfaceTypeEthernet { interfaces[name] = false }
        }
        var first: UnsafeMutablePointer<ifaddrs>?
        guard getifaddrs(&first) == 0, let first else { return [] }
        defer { freeifaddrs(first) }
        var result = [LAN]()
        for item in sequence(first: first, next: { $0.pointee.ifa_next }) {
            let entry = item.pointee
            let name = String(cString: entry.ifa_name)
            let flags = Int32(entry.ifa_flags)
            guard let wifi = interfaces[name], flags & IFF_UP != 0, flags & IFF_RUNNING != 0,
                  let addr = entry.ifa_addr, Int32(addr.pointee.sa_family) == AF_INET else { continue }
            var host = [CChar](repeating: 0, count: Int(NI_MAXHOST))
            guard getnameinfo(addr, socklen_t(addr.pointee.sa_len), &host, socklen_t(host.count), nil, 0, NI_NUMERICHOST) == 0 else { continue }
            let ip = String(cString: host)
            guard !ip.hasPrefix("169.254."), !ip.hasPrefix("127."), ip != "0.0.0.0" else { continue }
            result.append(LAN(name: name, address: ip, wifi: wifi))
        }
        return result.sorted { $0.wifi != $1.wifi ? !$0.wifi : $0.id < $1.id }
    }
}
