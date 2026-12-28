import MapKit
import SwiftUI
import UniformTypeIdentifiers

@main
struct TetherPinApp: App {
    var body: some Scene {
        WindowGroup {
            LocationView()
        }
    }
}

struct LocationView: View {
    @Environment(\.scenePhase) private var scenePhase
    @StateObject private var model = LocationModel()
    @State private var target: CLLocationCoordinate2D?
    @State private var position: MapCameraPosition = .region(
        .init(center: .init(latitude: 22.3193, longitude: 114.1694),
              latitudinalMeters: 8_000, longitudinalMeters: 8_000)
    )
    @State private var importing = false
    @State private var recenterOnNextFix = false

    var body: some View {
        NavigationStack {
            MapReader { proxy in
                Map(position: $position) {
                    if let target {
                        Marker("目标位置", coordinate: mapPoint(target))
                            .tint(.teal)
                    }
                    UserAnnotation()
                }
                .mapControls {
                    MapCompass()
                    MapScaleView()
                }
                .onTapGesture { point in
                    guard !model.running, !model.stopping,
                          let coordinate = proxy.convert(point, from: .local),
                          CLLocationCoordinate2DIsValid(coordinate) else { return }
                    target = CoordinateTransform.gcj02ToWGS84(lat: coordinate.latitude, lon: coordinate.longitude)
                }
                .safeAreaInset(edge: .bottom, spacing: 0) {
                    controls
                        .padding()
                        .background(.regularMaterial)
                }
            }
            .navigationTitle("TetherPin")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button {
                        if let fix = model.phoneLocation,
                           abs(fix.timestamp.timeIntervalSinceNow) < 30 {
                            center(on: fix)
                        } else {
                            recenterOnNextFix = true
                            model.requestPhoneLocation()
                        }
                    } label: {
                        Label("手机位置", systemImage: "location")
                    }
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Button {
                        importing = true
                    } label: {
                        Label("导入配件凭据", systemImage: model.hasIdentity ? "key.fill" : "key")
                    }
                    .disabled(model.running || model.stopping)
                }
            }
        }
        .fileImporter(isPresented: $importing, allowedContentTypes: [.data], allowsMultipleSelection: true) {
            model.loadIdentity($0)
        }
        .onChange(of: scenePhase, initial: true) { _, phase in
            traceLocation("scene=\(phase)")
        }
        .onReceive(model.$phoneLocation) { fix in
            guard recenterOnNextFix, let fix else { return }
            recenterOnNextFix = false
            center(on: fix)
        }
        .task {
            if ProcessInfo.processInfo.arguments.contains("--probe-accessory") {
                model.start(at: .init(latitude: 22.3193, longitude: 114.1694), probe: true)
            }
            #if DEBUG
            let arguments = ProcessInfo.processInfo.arguments
            if let index = arguments.firstIndex(of: "--test-location"),
               arguments.count > index + 2,
               let latitude = Double(arguments[index + 1]),
               let longitude = Double(arguments[index + 2]) {
                let coordinate = CLLocationCoordinate2D(latitude: latitude, longitude: longitude)
                guard CLLocationCoordinate2DIsValid(coordinate) else { return }
                target = coordinate
                position = .region(.init(center: mapPoint(coordinate), latitudinalMeters: 2_000, longitudinalMeters: 2_000))
                model.start(at: coordinate)
            }
            #endif
        }
    }

    private var controls: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(model.status)
                .font(.headline)
            if let target {
                Text(String(format: "WGS-84  %.5f, %.5f", target.latitude, target.longitude))
                    .font(.subheadline.monospacedDigit())
                    .accessibilityLabel("目标坐标")
                    .accessibilityValue(Text(String(format: "WGS-84  %.5f, %.5f", target.latitude, target.longitude)))
            }
            if let distance = model.targetDistance {
                Text(String(format: "实测误差 %.1f 米", distance))
                    .font(.subheadline.monospacedDigit())
            }
            if let endpointStatus = model.endpointStatus {
                Text(endpointStatus)
                    .font(.footnote)
                    .foregroundStyle(.secondary)
            }
            if let error = model.lastError {
                Text(error)
                    .font(.footnote)
                    .foregroundStyle(.red)
            }
            if !model.hasIdentity && !model.running {
                Text("导入配件证书和私钥后可开始定位")
                    .font(.footnote)
                    .foregroundStyle(.secondary)
            }
            HStack {
                Button(model.hasIdentity ? "开始定位" : "检测配件通道") {
                    if let target {
                        model.start(at: target)
                    } else if !model.hasIdentity {
                        model.start(at: .init(latitude: 0, longitude: 0), probe: true)
                    }
                }
                .buttonStyle(.borderedProminent)
                .tint(.teal)
                .disabled(model.running || (model.hasIdentity && target == nil))

                Button("停止并恢复", role: .destructive) {
                    model.stop()
                }
                .buttonStyle(.bordered)
                .disabled(!model.running || model.stopping)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func mapPoint(_ gps: CLLocationCoordinate2D) -> CLLocationCoordinate2D {
        CoordinateTransform.wgs84ToGCJ02(lat: gps.latitude, lon: gps.longitude)
    }

    private func center(on fix: CLLocation) {
        position = .region(.init(center: mapPoint(fix.coordinate), latitudinalMeters: 2_000, longitudinalMeters: 2_000))
    }
}
