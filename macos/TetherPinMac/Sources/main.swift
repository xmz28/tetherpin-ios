import AppKit
import SwiftUI

@MainActor
final class AppDelegate: NSObject, NSApplicationDelegate {
    let inbox = InboxController()

    func applicationDidFinishLaunching(_ notification: Notification) {
        inbox.startIfRegistered()
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        true
    }

    func applicationWillTerminate(_ notification: Notification) {
        inbox.stop()
    }
}

@main
struct TetherPinMacApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var delegate

    var body: some Scene {
        Window("TetherPin Mac", id: "main") {
            TabView {
                LocationView()
                    .tabItem { Label("地图选点", systemImage: "map") }
                InboxView(controller: delegate.inbox)
                    .tabItem { Label("局域网收件箱", systemImage: "tray") }
            }
            .padding(12)
            .frame(minWidth: 760, minHeight: 560)
        }
        .defaultSize(width: 1000, height: 680)
        .windowResizability(.contentMinSize)
    }
}

func copyText(_ text: String) {
    NSPasteboard.general.clearContents()
    NSPasteboard.general.setString(text, forType: .string)
}
