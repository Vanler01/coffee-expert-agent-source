// แอป macOS: หน้าต่างเดียว ฉาก 3D เต็มจอ + แผงขั้นตอนแบบ Liquid Glass ของระบบ
import SwiftUI
import RealityKit

final class AppModel: ObservableObject {
    @Published var step = 0
    @Published var hoverTrash = false
    @Published var trashedCount = 0
    @Published var xray = false
    weak var view: MokaView?

    func go(_ s: Int) {
        step = min(max(s, 0), MokaSteps.all.count - 1)
        view?.apply(step: step)
    }
}

struct SceneHost: NSViewRepresentable {
    let model: AppModel
    func makeNSView(context: Context) -> MokaView {
        let v = MokaView(frame: .zero)
        v.model = model
        model.view = v
        return v
    }
    func updateNSView(_ v: MokaView, context: Context) {}
}

struct ContentView: View {
    @ObservedObject var model: AppModel

    var body: some View {
        ZStack {
            SceneHost(model: model).ignoresSafeArea()
            VStack(spacing: 0) {
                HStack(alignment: .top) {
                    Text("ลากที่ว่าง = หมุน · สองนิ้ว/คลิกขวา = เลื่อน · บีบ/ล้อ = ซูม · ดับเบิลคลิก = มุมเดิม\nลากชิ้นส่วน = ย้าย · ปัดแรง ๆ หรือลากลงถัง = ทิ้ง")
                        .font(.callout).foregroundStyle(.secondary)
                        .padding(.horizontal, 14).padding(.vertical, 10)
                        .glassEffect(.regular, in: .rect(cornerRadius: 14))
                    Spacer()
                    GlassEffectContainer {
                        HStack(spacing: 8) {
                            Button { model.view?.setXray(!model.xray) } label: {
                                Label("มองทะลุ", systemImage: model.xray ? "eye.fill" : "eye")
                            }
                            Button { model.view?.restoreAll() } label: { Label("ประกอบใหม่", systemImage: "arrow.counterclockwise") }
                            Button { model.view?.resetView() } label: { Label("มุมเดิม", systemImage: "scope") }
                        }
                    }
                    .buttonStyle(.glass)
                }
                Spacer()
                HStack(alignment: .bottom) {
                    StepCard(model: model).frame(maxWidth: 620)
                    Spacer()
                    TrashView(model: model)
                }
            }
            .padding(20)
        }
    }
}

struct StepCard: View {
    @ObservedObject var model: AppModel
    var body: some View {
        let s = MokaSteps.all[model.step]
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text(s.title).font(.title2.bold())
                Spacer()
                Text("\(model.step + 1)/\(MokaSteps.all.count)").font(.callout.monospacedDigit()).foregroundStyle(.secondary)
            }
            Text(s.body).font(.body).fixedSize(horizontal: false, vertical: true)
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 6) {
                    ForEach(s.chips, id: \.self) { c in
                        Text(c).font(.callout).padding(.horizontal, 10).padding(.vertical, 5)
                            .background(.brown.opacity(0.14), in: Capsule())
                    }
                }
            }
            HStack {
                Button { model.go(model.step - 1) } label: { Label("ก่อนหน้า", systemImage: "chevron.left") }
                    .keyboardShortcut(.leftArrow, modifiers: [])
                    .disabled(model.step == 0)
                Spacer()
                HStack(spacing: 5) {
                    ForEach(0..<MokaSteps.all.count, id: \.self) { i in
                        Circle().fill(i == model.step ? Color.brown : Color.secondary.opacity(0.35))
                            .frame(width: 7, height: 7)
                            .onTapGesture { model.go(i) }
                    }
                }
                Spacer()
                Button { model.go(model.step + 1) } label: { Label("ถัดไป", systemImage: "chevron.right") }
                    .keyboardShortcut(.rightArrow, modifiers: [])
                    .disabled(model.step == MokaSteps.all.count - 1)
                    .buttonStyle(.glassProminent).tint(.brown)
            }
            .buttonStyle(.glass)
        }
        .padding(18)
        .glassEffect(.regular, in: .rect(cornerRadius: 22))
    }
}

struct TrashView: View {
    @ObservedObject var model: AppModel
    var body: some View {
        Button { model.view?.restoreAll() } label: {
            ZStack(alignment: .topTrailing) {
                Image(systemName: model.hoverTrash ? "trash.fill" : "trash")
                    .font(.system(size: 30, weight: .medium))
                    .foregroundStyle(model.hoverTrash ? Color.red : Color.primary)
                    .frame(width: 84, height: 84)
                    .scaleEffect(model.hoverTrash ? 1.15 : 1)
                    .animation(.spring(response: 0.25, dampingFraction: 0.6), value: model.hoverTrash)
                if model.trashedCount > 0 {
                    Text("\(model.trashedCount)").font(.caption.bold()).foregroundStyle(.white)
                        .padding(6).background(Color.red, in: Circle()).offset(x: -6, y: 6)
                }
            }
        }
        .buttonStyle(.plain)
        .glassEffect(.regular.interactive(), in: .circle)
        .help(model.trashedCount > 0 ? "คลิกเพื่อเอาชิ้นส่วนกลับ" : "ลากชิ้นส่วนมาทิ้งที่นี่")
    }
}

@main
struct MokaApp: App {
    @StateObject private var model = AppModel()
    var body: some SwiftUI.Scene {
        WindowGroup("Moka pot 3D") {
            ContentView(model: model)
                .frame(minWidth: 900, minHeight: 640)
                .onAppear { SelfTest.runIfAsked(model) }
        }
        .defaultSize(width: 1180, height: 780)
    }
}

// MARK: - โหมดทดสอบ: --selftest <โฟลเดอร์>  เก็บภาพทุกขั้น + ตรวจการคลิก แล้วปิดแอป
enum SelfTest {
    static func runIfAsked(_ model: AppModel) {
        let args = CommandLine.arguments
        guard let i = args.firstIndex(of: "--selftest"), i + 1 < args.count else { return }
        let dir = URL(fileURLWithPath: args[i + 1])
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        NSApp.activate(ignoringOtherApps: true)
        NSApp.windows.first?.orderFrontRegardless()
        var t = 2.0
        func later(_ f: @escaping () -> Void) { DispatchQueue.main.asyncAfter(deadline: .now() + t, execute: f) }
        later { print(model.view?.selfTestReport() ?? "no view") }
        for s in [0, 2, 3, 4, 5, 6, 7, 8] {
            t += 0.3
            later { model.go(s) }
            t += s == 5 ? 2.4 : (s == 7 ? 4.6 : 1.6)
            later {
                model.view?.snapshot(saveToHDR: false) { img in
                    guard let img, let tiff = img.tiffRepresentation, let rep = NSBitmapImageRep(data: tiff),
                          let png = rep.representation(using: .png, properties: [:]) else { print("snap fail \(s)"); return }
                    try? png.write(to: dir.appendingPathComponent("step\(s).png"))
                    print("saved step\(s).png")
                }
            }
        }
        // ภาพหน้าต่างรวมแผงกระจก (ฉาก 3D จาก snapshot + ชั้น SwiftUI จาก cacheDisplay)
        t += 0.3
        later { model.go(4) }
        t += 1.8
        later {
            guard let v = model.view, let cv = NSApp.windows.first?.contentView else { return }
            v.snapshot(saveToHDR: false) { img in
                guard let img, let rep = cv.bitmapImageRepForCachingDisplay(in: cv.bounds) else { return }
                cv.cacheDisplay(in: cv.bounds, to: rep)
                let out = NSImage(size: cv.bounds.size)
                out.lockFocus()
                img.draw(in: CGRect(origin: .zero, size: cv.bounds.size))
                rep.draw(in: CGRect(origin: .zero, size: cv.bounds.size), from: .zero, operation: .sourceOver, fraction: 1, respectFlipped: true, hints: nil)
                out.unlockFocus()
                if let tiff = out.tiffRepresentation, let r2 = NSBitmapImageRep(data: tiff),
                   let png = r2.representation(using: .png, properties: [:]) { try? png.write(to: dir.appendingPathComponent("window.png")) }
                print("saved window.png")
            }
        }
        // ทดสอบลาก: (1) ลากหม้อบนลงถัง (2) ปัดหม้อล่างแรง ๆ (3) ลากช้า ๆ ต้องไม่หาย (4) ประกอบใหม่
        t += 0.5
        later { model.go(2) }
        t += 1.5
        later {
            guard let v = model.view else { return }
            let r = v.trashRect(), trash = CGPoint(x: r.midX, y: r.midY)
            if let a = v.screenCenter(of: v.parts.top) { v.simulateDrag(from: a, to: trash, steps: 20, dt: 0.03) }
            print("after trash drag: removed=\(model.trashedCount) (want 1)")
        }
        t += 1.0
        later {
            guard let v = model.view else { return }
            if let a = v.screenCenter(of: v.parts.funnel) {
                v.simulateDrag(from: a, to: CGPoint(x: a.x + 60, y: a.y + 20), steps: 20, dt: 0.03)
                print("after slow drag: removed=\(model.trashedCount) (want 1) funnel enabled=\(v.parts.funnel.isEnabled)")
            }
            if let a = v.screenCenter(of: v.parts.boiler) { v.simulateDrag(from: a, to: CGPoint(x: a.x - 300, y: a.y + 120), steps: 6, dt: 0.012) }
            print("after flick: removed=\(model.trashedCount) (want 2)")
        }
        t += 1.0
        later {
            model.view?.snapshot(saveToHDR: false) { img in
                if let img, let tiff = img.tiffRepresentation, let rep = NSBitmapImageRep(data: tiff),
                   let png = rep.representation(using: .png, properties: [:]) { try? png.write(to: dir.appendingPathComponent("drag.png")) }
            }
            print("enabled: boiler=\(model.view!.parts.boiler.isEnabled) top=\(model.view!.parts.top.isEnabled)")
            model.view?.restoreAll()
        }
        t += 1.2
        later {
            let v = model.view!
            print("after restore: removed=\(model.trashedCount) boiler=\(v.parts.boiler.isEnabled) top=\(v.parts.top.isEnabled) topPos=\(v.parts.top.position)")
        }
        t += 0.5
        later { NSApp.terminate(nil) }
    }
}
