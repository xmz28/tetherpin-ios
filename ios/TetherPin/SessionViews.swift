import SwiftUI

struct DiagnosticsView: View {
    @ObservedObject var model: LocationModel
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            List {
                Section("系统实测") {
                    Text(model.status)
                    if let fix = model.phoneLocation {
                        LabeledContent("来源", value: fix.sourceInformation.map {
                            $0.isProducedByAccessory ? "外设" : ($0.isSimulatedBySoftware ? "软件模拟" : "手机")
                        } ?? "未知")
                        LabeledContent("水平精度", value: String(format: "±%.1f 米", fix.horizontalAccuracy))
                        LabeledContent("更新时间") { Text(fix.timestamp, style: .time) }
                    }
                    if let distance = model.targetDistance {
                        LabeledContent("目标误差", value: String(format: "%.2f 米", distance))
                    }
                }
                Section {
                    Stepper("基准海拔 \(Int(model.altitude)) 米", value: $model.altitude,
                            in: -500...9000, step: 1)
                        .disabled(model.running)
                    if let frame = model.frame {
                        Text(frame.summary).font(.footnote.monospacedDigit())
                    }
                } header: {
                    Text("模拟 GPS 参数")
                } footer: {
                    Text("开始前可调整基准海拔。定位生效后，海拔、卫星数和精度因子随时间变化。")
                }
                Section {
                    ForEach(model.events.reversed()) { event in
                        HStack(alignment: .top) {
                            Text(event.date, style: .time).foregroundStyle(.secondary)
                            Text(event.message)
                        }.font(.footnote.monospacedDigit())
                    }
                } header: {
                    HStack {
                        Text("协议日志")
                        Spacer()
                        Button("清空") { model.clearEvents() }
                    }
                }
            }
            .navigationTitle("实测与日志")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { Button("完成") { dismiss() } }
        }
    }
}

struct RefreshGuide: View {
    @ObservedObject var model: LocationModel
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            List {
                Section("当前状态") {
                    Text(model.status)
                    if let start = model.disabledAt {
                        TimelineView(.periodic(from: .now, by: 1)) { tick in
                            let seconds = max(0, 7 - Int(tick.date.timeIntervalSince(start)))
                            Text(seconds > 0 ? "若已关闭总开关，等待 \(seconds) 秒" : "请重新开启定位服务并检查 App 权限")
                        }
                    }
                    Button("重新请求定位") { model.refresh() }
                        .disabled(model.stopping)
                }
                Section("若位置仍未更新") {
                    Text("保持当前会话，前往「设置」→「隐私与安全性」→「定位服务」。")
                    Text("关闭定位服务总开关，等待约 7 秒后重新开启。期间其他 App 的定位也会暂停。")
                    Text("返回 TetherPin，查看定位来源和实测误差。")
                    Link("打开本 App 的设置", destination: URL(string: UIApplication.openSettingsURLString)!)
                }
            }
            .navigationTitle("刷新定位")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { Button("完成") { dismiss() } }
        }
    }
}
