import Foundation

struct ShareOwnership {
    let owned: Bool
    let conflict: Bool

    init(items: [String: [String: Any]], record: String, path: String) {
        let existing = items.filter { key, row in
            key.lowercased() == "tetherpin" || (row["smb_name"] as? String)?.lowercased() == "tetherpin"
        }
        owned = record.hasPrefix("TetherPin-") && UUID(uuidString: String(record.dropFirst(10))) != nil
            && existing.count == 1 && existing[record]?["path"] as? String == path
        conflict = !existing.isEmpty && !owned
    }
}
