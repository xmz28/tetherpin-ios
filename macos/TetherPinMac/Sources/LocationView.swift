import AppKit
import CoreLocation
import MapKit
import SwiftUI
import UniformTypeIdentifiers

private struct Point: Codable, Equatable {
    var latitude: Double
    var longitude: Double

    var coordinate: CLLocationCoordinate2D {
        CLLocationCoordinate2D(latitude: latitude, longitude: longitude)
    }

    var display: CLLocationCoordinate2D {
        CoordinateTransform.wgs84ToGCJ02(lat: latitude, lon: longitude)
    }

    var isValid: Bool { CLLocationCoordinate2DIsValid(coordinate) }
    var text: String { "\(decimal(latitude)), \(decimal(longitude))" }

    static let kowloon = Point(latitude: 22.3193, longitude: 114.1694)
}

private struct SavedPlace: Codable {
    var name: String
    var point: Point
    var altitude: Double?
    var hdop: Double?
}

private struct LocationSettings: Codable {
    struct CameraRegion: Codable {
        let center: Point
        let latitudeDelta: Double
        let longitudeDelta: Double

        init(_ region: MKCoordinateRegion) {
            center = Point(latitude: region.center.latitude, longitude: region.center.longitude)
            latitudeDelta = region.span.latitudeDelta
            longitudeDelta = region.span.longitudeDelta
        }

        var region: MKCoordinateRegion {
            MKCoordinateRegion(center: center.coordinate, span: .init(
                latitudeDelta: latitudeDelta, longitudeDelta: longitudeDelta
            ))
        }
    }

    var camera: CameraRegion?
    var point = Point.kowloon
    var altitude: Double?
    var hdop: Double?
    var favorites = [SavedPlace?](repeating: nil, count: 3)

    static func load() -> Self {
        guard let data = UserDefaults.standard.data(forKey: "location"),
              let settings = try? JSONDecoder().decode(Self.self, from: data),
              settings.point.isValid, settings.favorites.count == 3 else { return Self() }
        return settings
    }
}

private func decimal(_ value: Double) -> String {
    String(format: "%.6f", locale: Locale(identifier: "en_US_POSIX"), value)
}

private let cities = [
    SavedPlace(name: "香港 · 九龙", point: .kowloon),
    SavedPlace(name: "东京", point: Point(latitude: 35.6580, longitude: 139.7016)),
    SavedPlace(name: "新加坡", point: Point(latitude: 1.2834, longitude: 103.8607)),
    SavedPlace(name: "旧金山", point: Point(latitude: 37.7749, longitude: -122.4194)),
]

@MainActor
private final class MacLocation: NSObject, ObservableObject, @preconcurrency CLLocationManagerDelegate {
    private let manager = CLLocationManager()
    @Published var outcome: Point?
    @Published var error: String?
    @Published var pending = false
    private var timeout: Task<Void, Never>?

    func locate() {
        error = nil
        outcome = nil
        pending = true
        manager.delegate = self
        manager.desiredAccuracy = kCLLocationAccuracyHundredMeters
        manager.requestLocation()
        timeout?.cancel()
        timeout = Task { @MainActor [weak self] in
            try? await Task.sleep(for: .seconds(25))
            guard !Task.isCancelled else { return }
            self?.finish(error: "暂未取得本机位置，可以继续在地图上选点。")
        }
    }

    func locationManager(_ manager: CLLocationManager, didUpdateLocations locations: [CLLocation]) {
        guard pending,
              let location = locations.last(where: { $0.horizontalAccuracy >= 0 }) else { return }
        outcome = Point(latitude: location.coordinate.latitude, longitude: location.coordinate.longitude)
        finish(error: nil)
    }

    func locationManager(_ manager: CLLocationManager, didFailWithError error: Error) {
        guard pending else { return }
        if (error as? CLError)?.code == .denied {
            finish(error: "请在系统设置的「隐私与安全性 → 定位服务」允许 TetherPin Mac 获取位置。")
        } else {
            finish(error: "暂未取得本机位置，可以继续在地图上选点。")
        }
    }

    private func finish(error: String?) {
        self.error = error
        pending = false
        timeout?.cancel()
        manager.stopUpdatingLocation()
    }
}

struct LocationView: View {
    @ObservedObject var usb: USBSession
    @State private var logs = false
    private let wuxi = Point(latitude: 31.5834765, longitude: 120.4660492)
    private var target: [Double] {
        [settings.point.latitude, settings.point.longitude, settings.altitude ?? 10, settings.hdop ?? 0.9]
    }
    @State private var settings = LocationSettings.load()
    @State private var camera: MapCameraPosition = .automatic
    @State private var latitude = ""
    @State private var longitude = ""
    @State private var altitude = ""
    @State private var hdop = ""
    @State private var status = ""
    @State private var favoriteName = ""
    @State private var favoriteSlot = 0
    @State private var renaming = false
    @State private var editingFavorite = false
    @State private var initialized = false
    @StateObject private var locator = MacLocation()

    var body: some View {
        HStack(spacing: 0) {
            MapReader { proxy in
                Map(position: $camera, interactionModes: [.pan, .zoom]) {
                    Marker("当前选点", coordinate: settings.point.display)
                        .tint(.red)
                }
                .mapControls {
                    MapCompass()
                    MapZoomStepper()
                    MapScaleView()
                }
                .onMapCameraChange(frequency: .onEnd) { context in
                    settings.camera = LocationSettings.CameraRegion(context.region)
                    persist()
                }
                .onTapGesture { position in
                    guard let coordinate = proxy.convert(position, from: .local) else { return }
                    let wgs = CoordinateTransform.gcj02ToWGS84(lat: coordinate.latitude, lon: coordinate.longitude)
                    select(Point(latitude: wgs.latitude, longitude: wgs.longitude))
                }
            }
            .frame(minWidth: 415)
            .clipShape(RoundedRectangle(cornerRadius: 10))
            Divider().padding(.leading, 14)
            controls
        }
        .padding(.top, 10)
        .onAppear {
            guard !initialized else { return }
            initialized = true
            let savedCamera = settings.camera
            select(settings.point, recenter: savedCamera == nil)
            if let savedCamera { camera = .region(savedCamera.region) }
            showParameters()
            if CommandLine.arguments.contains("--test-wuxi") {
                select(wuxi, recenter: true)
                usb.start(target)
            }
        }
        .onReceive(locator.$outcome) { point in
            if let point { select(point, recenter: true) }
        }
        .alert(renaming ? "重命名常用地点" : "保存常用地点", isPresented: $editingFavorite) {
            TextField("地点名称", text: $favoriteName)
            Button("取消", role: .cancel) {}
            Button("保存") { saveFavorite() }
        }
    }

    private var controls: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 17) {
                Text("地图选点").font(.title2.bold())
                Text(settings.point.text)
                    .font(.system(.title3, design: .monospaced))
                    .textSelection(.enabled)
                    .accessibilityIdentifier("selected-coordinate")

                Text("WGS-84 · 中国大陆地图自动纠偏").foregroundStyle(.secondary)
                GroupBox("iPhone · USB") {
                    VStack(alignment: .leading, spacing: 8) {
                        Text(usb.status).fixedSize(horizontal: false, vertical: true)
                        HStack {
                            Button(usb.active ? "停止并恢复" : "开始定位") {
                                if usb.active { usb.stop() }
                                else if applyFields() { usb.start(target) }
                            }.disabled(usb.stopping).buttonStyle(.borderedProminent)
                            Button("诊断日志") { logs = true }
                        }
                        Text("链路确认仅表示已送达，请在 iPhone 地图核对。定位中选点会立即更新目标。")
                            .font(.caption).foregroundStyle(.secondary)
                    }.padding(5)
                }
                .sheet(isPresented: $logs) {
                    VStack {
                        ScrollView {
                            Text(usb.history.joined(separator: "\n"))
                                .font(.system(.body, design: .monospaced)).textSelection(.enabled)
                                .frame(maxWidth: .infinity, alignment: .leading)
                        }
                        HStack {
                            Button("复制日志") { copyText(usb.history.joined(separator: "\n")) }
                            Button("完成") { logs = false }.keyboardShortcut(.defaultAction)
                        }
                    }.padding().frame(width: 550, height: 380)
                }
                Menu("地点预设") {
                    Button("无锡学院") { select(wuxi, recenter: true) }
                    ForEach(cities, id: \.name) { place in
                        Button(place.name) { select(place.point, recenter: true) }
                    }
                }
                Grid(alignment: .leading) {
                    GridRow {
                        Text("纬度")
                        TextField("纬度", text: $latitude)
                    }
                    GridRow {
                        Text("经度")
                        TextField("经度", text: $longitude)
                    }
                    GridRow {
                        Text("海拔（米）")
                        TextField("可选", text: $altitude)
                    }
                    GridRow {
                        Text("HDOP")
                        TextField("可选", text: $hdop)
                    }
                }
                .textFieldStyle(.roundedBorder)
                .onSubmit { _ = applyFields() }
                HStack {
                    Button("应用坐标") { _ = applyFields() }
                    Button(locator.pending ? "正在定位…" : "使用本机位置") { locator.locate() }
                        .disabled(locator.pending)
                }
                if let error = locator.error {
                    Text(error).foregroundStyle(.secondary).font(.callout)
                }

                Divider()
                Text("常用地点").font(.headline)
                ForEach(settings.favorites.indices, id: \.self) { index in
                    favoriteRow(index)
                }

                Divider()
                Button {
                    guard applyFields() else { return }
                    copyText(settings.point.text)
                    status = "已复制坐标。"
                } label: {
                    Label("复制坐标", systemImage: "doc.on.doc")
                }
                Button {
                    if applyFields() { exportGPX() }
                } label: {
                    Label("导出 Xcode 测试用 GPX…", systemImage: "square.and.arrow.up")
                }
                Text("GPX 用于 Xcode 定位测试。")
                    .font(.callout).foregroundStyle(.secondary)
                if !status.isEmpty {
                    Text(status).font(.callout).foregroundStyle(.secondary)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(16)
        }
        .frame(width: 310)
    }

    private func favoriteRow(_ index: Int) -> some View {
        let favorite = settings.favorites[index]
        return HStack {
            Button(favorite?.name ?? "＋ 收藏 \(index + 1)") {
                if let favorite {
                    settings.altitude = favorite.altitude
                    settings.hdop = favorite.hdop
                    showParameters()
                    select(favorite.point, recenter: true)
                } else {
                    editFavorite(index, rename: false)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)

            Menu {
                Button("保存当前选点…") { editFavorite(index, rename: false) }
                Button("重命名…") { editFavorite(index, rename: true) }.disabled(favorite == nil)
                Button("清空收藏位", role: .destructive) {
                    settings.favorites[index] = nil
                    persist()
                }
                .disabled(favorite == nil)
            } label: {
                Image(systemName: "ellipsis.circle").accessibilityLabel("收藏 \(index + 1) 选项")
            }
            .menuStyle(.borderlessButton)
            .fixedSize()
        }
    }

    private func select(_ point: Point, recenter: Bool = false) {
        guard point.isValid else { return }
        settings.point = point
        usb.update(target)
        latitude = decimal(point.latitude)
        longitude = decimal(point.longitude)
        status = ""
        if recenter {
            camera = .region(MKCoordinateRegion(
                center: point.display,
                latitudinalMeters: 4500,
                longitudinalMeters: 4500
            ))
        }
        persist()
    }

    private func applyFields() -> Bool {
        let fields = [latitude, longitude, altitude, hdop].map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
        guard let lat = Double(fields[0]), let lon = Double(fields[1]) else {
            status = "请输入有效的十进制经纬度。"
            return false
        }
        let point = Point(latitude: lat, longitude: lon)
        guard point.isValid else {
            status = "纬度范围为 −90 到 90，经度范围为 −180 到 180。"
            return false
        }
        let height = Double(fields[2])
        guard fields[2].isEmpty || height.map({ (-12000...100000).contains($0) }) == true else {
            status = "海拔范围为 −12000 到 100000 米，也可留空。"
            return false
        }
        let dilution = Double(fields[3])
        guard fields[3].isEmpty || dilution.map({ (0.1...99.9).contains($0) }) == true else {
            status = "HDOP 范围为 0.1 到 99.9，也可留空。"
            return false
        }
        settings.altitude = height
        settings.hdop = dilution
        select(point, recenter: point.text != settings.point.text)
        return true
    }

    private func editFavorite(_ index: Int, rename: Bool) {
        guard rename || applyFields() else { return }
        favoriteSlot = index
        renaming = rename
        favoriteName = settings.favorites[index]?.name ?? "收藏 \(index + 1)"
        editingFavorite = true
    }

    private func saveFavorite() {
        let name = String(favoriteName.trimmingCharacters(in: .whitespacesAndNewlines).prefix(20))
        guard !name.isEmpty else {
            status = "请输入地点名称。"
            return
        }
        if renaming {
            settings.favorites[favoriteSlot]?.name = name
        } else {
            settings.favorites[favoriteSlot] = SavedPlace(
                name: name, point: settings.point, altitude: settings.altitude, hdop: settings.hdop
            )
        }
        persist()
    }

    private func showParameters() {
        altitude = settings.altitude.map { String($0) } ?? ""
        hdop = settings.hdop.map { String($0) } ?? ""
    }

    private func persist() {
        if let data = try? JSONEncoder().encode(settings) {
            UserDefaults.standard.set(data, forKey: "location")
        }
    }

    private func exportGPX() {
        let panel = NSSavePanel()
        panel.allowedContentTypes = [UTType(filenameExtension: "gpx") ?? .xml]
        panel.nameFieldStringValue = "TetherPin.gpx"
        let point = settings.point
        let elevation = settings.altitude.map { "<ele>\($0)</ele>" } ?? ""
        let dilution = settings.hdop.map { "<hdop>\($0)</hdop>" } ?? ""
        panel.begin { response in
            guard response == .OK, let url = panel.url else { return }
            do {
                let content = """
                <?xml version="1.0" encoding="UTF-8"?>
                <gpx version="1.1" creator="TetherPin Mac" xmlns="http://www.topografix.com/GPX/1/1">
                  <wpt lat="\(decimal(point.latitude))" lon="\(decimal(point.longitude))">\(elevation)\(dilution)</wpt>
                </gpx>
                """
                try content.write(to: url, atomically: true, encoding: .utf8)
                status = "已导出 \(url.lastPathComponent)。"
            } catch {
                status = "无法保存 GPX。\(error.localizedDescription)"
            }
        }
    }
}
