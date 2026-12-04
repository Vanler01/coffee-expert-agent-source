// ฉาก 3D ของ Moka pot — RealityKit (ARView บน macOS ไม่ใช้กล้อง AR)
// โมเดลสร้างจากโค้ดทั้งหมด: หมุนเส้นโปรไฟล์ (lathe) 8 ด้าน = ทรงแปดเหลี่ยม ไม่ใช้ไฟล์โมเดลภายนอก
import AppKit
import RealityKit
import simd

// MARK: - สร้างรูปทรง

enum Geo {
    /// หมุนเส้นโปรไฟล์ (r, y) รอบแกน y เป็น seg ด้าน · โปรไฟล์ต้องเดินทวนเข็ม (เนื้อวัสดุอยู่ทางซ้ายของทางเดิน)
    /// ใส่ normal แบบแบน (flat) ต่อหน้า ให้เห็นเหลี่ยมชัด
    static func lathe(_ prof: [SIMD2<Float>], seg: Int = 8, phase: Float = .pi / 8) -> MeshResource {
        var pos: [SIMD3<Float>] = [], nor: [SIMD3<Float>] = [], idx: [UInt32] = []
        func P(_ p: SIMD2<Float>, _ a: Float) -> SIMD3<Float> { SIMD3(p.x * cos(a), p.y, p.x * sin(a)) }
        for i in 0..<seg {
            let a0 = phase + 2 * .pi * Float(i) / Float(seg)
            let a1 = phase + 2 * .pi * Float(i + 1) / Float(seg)
            let am = (a0 + a1) / 2
            for j in 0..<(prof.count - 1) {
                let p0 = prof[j], p1 = prof[j + 1], d = p1 - p0
                let want = SIMD3<Float>(d.y * cos(am), -d.x, d.y * sin(am))   // ทิศออกจากเนื้อวัสดุ
                let q = [P(p0, a0), P(p0, a1), P(p1, a1), P(p1, a0)]
                for t in [[0, 1, 2], [0, 2, 3]] {
                    let a = q[t[0]]; var b = q[t[1]]; var c = q[t[2]]
                    var n = cross(b - a, c - a)
                    if length(n) < 1e-10 { continue }          // สามเหลี่ยมที่แกนกลาง (ยุบเป็นเส้น)
                    n = normalize(n)
                    if dot(n, want) < 0 { swap(&b, &c); n = -n }
                    let base = UInt32(pos.count)
                    pos += [a, b, c]; nor += [n, n, n]; idx += [base, base + 1, base + 2]
                }
            }
        }
        var md = MeshDescriptor(name: "lathe")
        md.positions = MeshBuffers.Positions(pos)
        md.normals = MeshBuffers.Normals(nor)
        md.primitives = .triangles(idx)
        return try! MeshResource.generate(from: [md])
    }

    static func mat(_ r: Double, _ g: Double, _ b: Double, metal: Float, rough: Float, opacity: Float = 1) -> PhysicallyBasedMaterial {
        var m = PhysicallyBasedMaterial()
        m.baseColor = .init(tint: NSColor(srgbRed: r, green: g, blue: b, alpha: 1))
        m.metallic = .init(floatLiteral: metal)
        m.roughness = .init(floatLiteral: rough)
        m.faceCulling = .none
        if opacity < 1 { m.blending = .transparent(opacity: .init(floatLiteral: opacity)) }
        return m
    }

    static let alu = mat(0.80, 0.81, 0.83, metal: 0.85, rough: 0.32)
    static let aluGhost = mat(0.80, 0.81, 0.83, metal: 0.4, rough: 0.3, opacity: 0.22)
    static let bakelite = mat(0.07, 0.07, 0.075, metal: 0, rough: 0.55)
    static let rubber = mat(0.12, 0.11, 0.10, metal: 0, rough: 0.9)
    static let brass = mat(0.78, 0.62, 0.30, metal: 0.9, rough: 0.35)
    static let water = mat(0.35, 0.62, 0.95, metal: 0, rough: 0.1, opacity: 0.75)
    static let grounds = mat(0.28, 0.17, 0.10, metal: 0, rough: 0.95)
    static let coffee = mat(0.32, 0.17, 0.07, metal: 0, rough: 0.15)
    static let iron = mat(0.16, 0.16, 0.17, metal: 0.6, rough: 0.6)
    static let counter = mat(0.30, 0.27, 0.25, metal: 0, rough: 0.85)

    static func model(_ mesh: MeshResource, _ m: Material, at p: SIMD3<Float> = .zero, name: String = "") -> ModelEntity {
        let e = ModelEntity(mesh: mesh, materials: [m])
        e.position = p
        e.name = name
        return e
    }

    static func v(_ pts: [(Float, Float)]) -> [SIMD2<Float>] { pts.map { SIMD2($0.0, $0.1) } }
}

// MARK: - ชิ้นส่วน (หน่วยเมตร ขนาดหม้อ 3 ถ้วยโดยประมาณ สูง ~19 ซม.)

struct MokaParts {
    let boiler = Entity(), funnel = Entity(), top = Entity()
    let boilerShell: ModelEntity, topShell: ModelEntity
    let water: ModelEntity, grounds: ModelEntity, coffee: ModelEntity, stream: ModelEntity
    let lid = Entity()
    let burner = Entity(), flames = Entity()

    init() {
        boiler.name = "part.boiler"; funnel.name = "part.funnel"; top.name = "part.top"

        // หม้อล่าง: ฐานกว้าง สอบเข้าหาเอว มีเกลียวด้านบน
        boilerShell = Geo.model(Geo.lathe(Geo.v([
            (0, 0), (0.052, 0), (0.052, 0.004), (0.044, 0.070), (0.046, 0.072), (0.046, 0.078),
            (0.042, 0.078), (0.040, 0.072), (0.048, 0.006), (0, 0.006)])), Geo.alu)
        boiler.addChild(boilerShell)
        // วาล์วนิรภัย (ทองเหลือง) ด้านหน้า +x
        let valve = Geo.model(Geo.lathe(Geo.v([(0, 0), (0.005, 0), (0.005, 0.009), (0.003, 0.012), (0, 0.012)]), seg: 12),
                              Geo.brass, at: [0.042, 0.045, 0])
        valve.orientation = simd_quatf(angle: -.pi / 2, axis: [0, 0, 1])
        boiler.addChild(valve)
        // น้ำ (สูงสุด y≈0.042 ต่ำกว่าวาล์ว 0.045)
        water = Geo.model(Geo.lathe(Geo.v([(0, 0), (0.046, 0), (0.041, 0.036), (0, 0.036)])), Geo.water,
                          at: [0, 0.0062, 0], name: "water")
        boiler.addChild(water)

        // กรวยกรอง: ถ้วย + ท่อยาวลงไปในน้ำ
        funnel.addChild(Geo.model(Geo.lathe(Geo.v([
            (0, 0.058), (0.036, 0.058), (0.038, 0.076), (0.045, 0.076), (0.045, 0.079),
            (0.035, 0.079), (0.034, 0.061), (0, 0.061)])), Geo.alu))
        funnel.addChild(Geo.model(Geo.lathe(Geo.v([(0.005, 0.012), (0.007, 0.012), (0.007, 0.058), (0.005, 0.058), (0.005, 0.012)]), seg: 12), Geo.alu))
        grounds = Geo.model(Geo.lathe(Geo.v([(0, 0), (0.034, 0), (0.035, 0.016), (0, 0.016)])), Geo.grounds,
                            at: [0, 0.0612, 0], name: "grounds")
        funnel.addChild(grounds)

        // หม้อบน: กระโปรงเกลียว + เอว + ตัวหม้อบานออก · พื้นอยู่ที่ y 0.094–0.098
        topShell = Geo.model(Geo.lathe(Geo.v([
            (0, 0.094), (0.041, 0.094), (0.047, 0.088), (0.047, 0.068), (0.049, 0.068), (0.049, 0.090),
            (0.044, 0.095), (0.050, 0.170), (0.051, 0.174), (0.047, 0.174), (0.046, 0.170), (0.040, 0.098), (0, 0.098)])), Geo.alu)
        top.addChild(topShell)
        // ยางซีล + แผ่นกรอง ใต้หม้อบน
        top.addChild(Geo.model(Geo.lathe(Geo.v([(0.024, 0.088), (0.045, 0.088), (0.045, 0.0915), (0.024, 0.0915), (0.024, 0.088)])), Geo.rubber))
        top.addChild(Geo.model(Geo.lathe(Geo.v([(0, 0.0885), (0.0245, 0.0885), (0.0245, 0.0905), (0, 0.0905)])), Geo.alu))
        // ท่อกลาง (กาแฟพุ่งออกตรงนี้)
        top.addChild(Geo.model(Geo.lathe(Geo.v([(0.005, 0.098), (0.007, 0.098), (0.007, 0.150), (0.005, 0.150), (0.005, 0.098)]), seg: 12), Geo.alu))
        coffee = Geo.model(Geo.lathe(Geo.v([(0, 0), (0.0395, 0), (0.043, 0.044), (0, 0.044)])), Geo.coffee,
                           at: [0, 0.0985, 0], name: "coffee")
        top.addChild(coffee)
        stream = Geo.model(Geo.lathe(Geo.v([(0, 0), (0.004, 0), (0.007, 0.009), (0.003, 0.013), (0, 0.014)]), seg: 12), Geo.coffee,
                           at: [0, 0.150, 0], name: "stream")
        top.addChild(stream)
        // ปากเท ด้าน +x
        let spout = Geo.model(.generateBox(width: 0.022, height: 0.006, depth: 0.018, cornerRadius: 0.002), Geo.alu, at: [0.055, 0.171, 0])
        spout.orientation = simd_quatf(angle: 0.35, axis: [0, 0, 1])
        top.addChild(spout)
        // ด้ามจับเบกาไลต์ ด้าน −x
        top.addChild(Geo.model(.generateBox(width: 0.026, height: 0.009, depth: 0.012, cornerRadius: 0.003), Geo.bakelite, at: [-0.060, 0.160, 0]))
        top.addChild(Geo.model(.generateBox(width: 0.022, height: 0.008, depth: 0.012, cornerRadius: 0.003), Geo.bakelite, at: [-0.056, 0.104, 0]))
        let grip = Geo.model(.generateBox(width: 0.013, height: 0.066, depth: 0.015, cornerRadius: 0.005), Geo.bakelite, at: [-0.073, 0.132, 0])
        grip.orientation = simd_quatf(angle: -0.08, axis: [0, 0, 1])
        top.addChild(grip)
        // ฝา: บานพับอยู่ฝั่งด้ามจับ
        lid.name = "lid"
        lid.position = [-0.050, 0.174, 0]
        lid.addChild(Geo.model(Geo.lathe(Geo.v([(0, 0), (0.051, 0), (0.051, 0.003), (0.030, 0.010), (0, 0.012)])), Geo.alu, at: [0.050, 0, 0]))
        lid.addChild(Geo.model(Geo.lathe(Geo.v([(0, 0), (0.007, 0), (0.007, 0.009), (0.009, 0.013), (0, 0.015)]), seg: 12), Geo.bakelite, at: [0.050, 0.011, 0]))
        top.addChild(lid)

        // เตาแก๊ส (ไม่ใช่ชิ้นที่ลากได้)
        burner.name = "burner"
        burner.addChild(Geo.model(Geo.lathe(Geo.v([(0.012, -0.030), (0.040, -0.030), (0.036, -0.012), (0.014, -0.012), (0.012, -0.030)]), seg: 16), Geo.iron))
        for k in 0..<4 {
            let bar = Geo.model(.generateBox(width: 0.060, height: 0.005, depth: 0.006), Geo.iron, at: .zero)
            let a = Float(k) * .pi / 2 + .pi / 4
            bar.position = [0.045 * cos(a), -0.0025, 0.045 * sin(a)]
            bar.orientation = simd_quatf(angle: -a, axis: [0, 1, 0])
            burner.addChild(bar)
        }
        flames.name = "flames"
        var flameMat = UnlitMaterial(color: NSColor(srgbRed: 0.25, green: 0.55, blue: 1.0, alpha: 1))
        flameMat.blending = .transparent(opacity: 0.85)
        let cone = Geo.lathe(Geo.v([(0, 0), (0.0035, 0), (0, 0.012)]), seg: 8)
        for k in 0..<14 {
            let a = Float(k) * 2 * .pi / 14
            let f = ModelEntity(mesh: cone, materials: [flameMat])
            f.position = [0.030 * cos(a), -0.012, 0.030 * sin(a)]
            f.orientation = simd_quatf(angle: 0.45, axis: [sin(a), 0, -cos(a)])   // เอียงออกนอกวง
            flames.addChild(f)
        }
        burner.addChild(flames)
    }
}

// MARK: - มุมมองและการสัมผัส

final class MokaView: ARView {
    weak var model: AppModel?
    private(set) var parts = MokaParts()
    private let root = AnchorEntity(world: .zero)
    private let cam = PerspectiveCamera()
    private var yaw: Float = 0.55, pitch: Float = 0.30, dist: Float = 0.62
    private var target = SIMD3<Float>(-0.02, 0.035, 0)

    private enum Drag { case none, orbit, pan, part(Entity, planeP: SIMD3<Float>, planeN: SIMD3<Float>, offset: SIMD3<Float>) }
    private var drag = Drag.none
    private var last = CGPoint.zero
    private var samples: [(CGPoint, TimeInterval)] = []
    private(set) var removed: [Entity] = []
    private var xray = false
    var trashSize: CGFloat = 84, trashPad: CGFloat = 20

    required init(frame: CGRect) {
        super.init(frame: frame)
        setup()
    }
    @MainActor required dynamic init?(coder: NSCoder) { fatalError("ไม่ใช้ storyboard") }

    override var acceptsFirstResponder: Bool { true }
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }

    private func setup() {
        environment.background = .color(NSColor(srgbRed: 0.93, green: 0.90, blue: 0.86, alpha: 1))
        scene.addAnchor(root)
        cam.camera.fieldOfViewInDegrees = 32
        root.addChild(cam)

        let sun = DirectionalLight()
        sun.light.intensity = 2600
        sun.shadow = DirectionalLightComponent.Shadow(maximumDistance: 1.2, depthBias: 1.5)
        sun.look(at: [0, 0, 0], from: [0.35, 0.8, 0.45], relativeTo: nil)
        root.addChild(sun)
        let fill = PointLight()
        fill.light.intensity = 9000
        fill.light.attenuationRadius = 3
        fill.position = [-0.5, 0.35, 0.6]
        root.addChild(fill)

        let counter = ModelEntity(mesh: .generatePlane(width: 1.6, depth: 1.6), materials: [Geo.counter])
        counter.position = [0, -0.0301, 0]
        root.addChild(counter)

        root.addChild(parts.burner)
        for p in [parts.boiler, parts.funnel, parts.top] {
            root.addChild(p)
            p.generateCollisionShapes(recursive: true)
        }
        updateCamera()
    }

    // MARK: กล้อง
    private func updateCamera() {
        pitch = min(max(pitch, -0.15), 1.45)
        dist = min(max(dist, 0.22), 1.6)
        let off = SIMD3<Float>(cos(pitch) * sin(yaw), sin(pitch), cos(pitch) * cos(yaw)) * dist
        cam.look(at: target, from: target + off, relativeTo: nil)
    }
    func resetView() {
        yaw = 0.55; pitch = 0.30; dist = 0.62; target = [-0.02, 0.035, 0]
        updateCamera()
    }
    private var camRight: SIMD3<Float> { normalize(cam.convert(direction: [1, 0, 0], to: nil)) }
    private var camUp: SIMD3<Float> { normalize(cam.convert(direction: [0, 1, 0], to: nil)) }
    private func pan(dx: CGFloat, dyUp: CGFloat) {
        let k = dist * 0.0016
        target -= camRight * Float(dx) * k
        target -= camUp * Float(dyUp) * k
        updateCamera()
    }

    // MARK: จุด/ระนาบ
    private func dyUp(_ dy: CGFloat) -> CGFloat { isFlipped ? -dy : dy }
    func trashRect() -> CGRect {
        let y = isFlipped ? bounds.height - trashPad - trashSize : trashPad
        return CGRect(x: bounds.width - trashPad - trashSize, y: y, width: trashSize, height: trashSize)
    }
    private func partRoot(_ e: Entity?) -> Entity? {
        var cur = e
        while let c = cur { if c.name.hasPrefix("part.") { return c }; cur = c.parent }
        return nil
    }
    private func onPlane(_ p: CGPoint, _ pp: SIMD3<Float>, _ pn: SIMD3<Float>) -> SIMD3<Float>? {
        guard let r = ray(through: p) else { return nil }
        let den = dot(r.direction, pn)
        if abs(den) < 1e-6 { return nil }
        let t = dot(pp - r.origin, pn) / den
        return t > 0 ? r.origin + r.direction * t : nil
    }

    // MARK: เมาส์ / แทร็กแพด
    override func mouseDown(with e: NSEvent) {
        let p = convert(e.locationInWindow, from: nil)
        last = p; samples = [(p, e.timestamp)]
        let hit = hitTest(p).first
        let part = partRoot(hit?.entity)
        if e.clickCount == 2, part == nil { resetView(); drag = .none; return }
        if e.modifierFlags.contains(.option) { drag = .pan; return }
        if let part, let hit, part.isEnabled {
            part.stopAllAnimations()
            let n = normalize(cam.position(relativeTo: nil) - hit.position)
            drag = .part(part, planeP: hit.position, planeN: n, offset: part.position(relativeTo: nil) - hit.position)
            NSCursor.closedHand.set()
        } else {
            drag = .orbit
        }
    }

    override func mouseDragged(with e: NSEvent) {
        let p = convert(e.locationInWindow, from: nil)
        let dx = p.x - last.x, dy = p.y - last.y
        last = p
        samples.append((p, e.timestamp)); if samples.count > 8 { samples.removeFirst() }
        switch drag {
        case .orbit:
            yaw -= Float(dx) * 0.009
            pitch -= Float(dyUp(dy)) * 0.009
            updateCamera()
        case .pan:
            pan(dx: dx, dyUp: dyUp(dy))
        case let .part(ent, pp, pn, off):
            if let w = onPlane(p, pp, pn) { ent.setPosition(w + off, relativeTo: nil) }
            model?.hoverTrash = trashRect().contains(p)
        case .none: break
        }
    }

    override func mouseUp(with e: NSEvent) {
        let p = convert(e.locationInWindow, from: nil)
        defer { drag = .none; model?.hoverTrash = false; NSCursor.arrow.set() }
        guard case let .part(ent, pp, pn, _) = drag else { return }
        if trashRect().contains(p) {
            let c = CGPoint(x: trashRect().midX, y: trashRect().midY)
            remove(ent, to: onPlane(c, pp, pn) ?? ent.position(relativeTo: nil), scale: 0.05, duration: 0.35)
            return
        }
        // ปัดแรง = ทิ้ง: ความเร็วจากตำแหน่งเมาส์ช่วง ~0.1 วินาทีสุดท้าย
        let recent = samples.filter { e.timestamp - $0.1 < 0.1 }
        guard let first = recent.first, recent.count >= 2 else { return }
        let dt = max(e.timestamp - first.1, 1e-3)
        let vx = (p.x - first.0.x) / dt, vy = (p.y - first.0.y) / dt
        if hypot(vx, vy) > 1600 {
            let now = ent.position(relativeTo: nil)
            let p2 = CGPoint(x: p.x + vx * 0.25, y: p.y + vy * 0.25)
            let ahead = onPlane(p2, pp, pn) ?? now
            remove(ent, to: now + (ahead - now) * 2.5, scale: 0.3, duration: 0.45)
        }
    }

    override func rightMouseDown(with e: NSEvent) { last = convert(e.locationInWindow, from: nil) }
    override func rightMouseDragged(with e: NSEvent) {
        let p = convert(e.locationInWindow, from: nil)
        pan(dx: p.x - last.x, dyUp: dyUp(p.y - last.y)); last = p
    }
    override func scrollWheel(with e: NSEvent) {
        if e.hasPreciseScrollingDeltas {          // แทร็กแพดสองนิ้ว = เลื่อน
            pan(dx: -e.scrollingDeltaX, dyUp: e.scrollingDeltaY)
        } else {                                  // ล้อเมาส์ = ซูม
            dist *= Float(1 - e.scrollingDeltaY * 0.05); updateCamera()
        }
    }
    override func magnify(with e: NSEvent) { dist /= Float(1 + e.magnification); updateCamera() }

    // MARK: ทิ้ง / กู้คืน
    private func remove(_ ent: Entity, to dest: SIMD3<Float>, scale: Float, duration: TimeInterval) {
        var t = Transform(scale: SIMD3(repeating: scale),
                          rotation: simd_quatf(angle: .pi * 0.8, axis: normalize([0.3, 1, 0.2])),
                          translation: dest)
        t.rotation = t.rotation * ent.orientation
        ent.move(to: t, relativeTo: nil, duration: duration, timingFunction: .easeIn)
        removed.append(ent)
        model?.trashedCount = removed.count
        DispatchQueue.main.asyncAfter(deadline: .now() + duration) { ent.isEnabled = false }
    }

    func restoreAll() {
        for e in removed {
            e.stopAllAnimations()
            e.isEnabled = true
            e.scale = SIMD3(repeating: 0.01)
        }
        removed.removeAll()
        model?.trashedCount = 0
        layout(animated: true)
    }

    // MARK: ขั้นตอน
    /// ตำแหน่งชิ้นส่วนต่อขั้น: 0–1 ประกอบอยู่ · 2–4 แยกวางบนโต๊ะ · 5+ ประกอบบนเตา
    private func home(_ part: Entity, step: Int) -> SIMD3<Float> {
        guard (2...4).contains(step) else { return .zero }
        switch part.name {
        case "part.boiler": return [-0.13, -0.030, 0.03]
        case "part.funnel": return [0.0, -0.042, 0.13]
        default:            return [0.13, -0.098, 0.02]
        }
    }

    private func setLevel(_ e: ModelEntity, _ s: Float, _ dur: TimeInterval) {
        let target = max(s, 0.001)
        if s > 0 { e.isEnabled = true }
        e.stopAllAnimations()
        if dur == 0 { e.scale = [1, target, 1] }
        else { e.move(to: Transform(scale: [1, target, 1], rotation: e.orientation, translation: e.position),
                      relativeTo: e.parent, duration: dur, timingFunction: .easeInOut) }
        if s == 0 { DispatchQueue.main.asyncAfter(deadline: .now() + dur) { e.isEnabled = false } }
    }

    func setXray(_ on: Bool) {
        xray = on
        parts.boilerShell.model?.materials = [on ? Geo.aluGhost : Geo.alu]
        parts.topShell.model?.materials = [on ? Geo.aluGhost : Geo.alu]
        model?.xray = on
    }

    private var prevStep = 0
    func apply(step: Int) {
        let from = prevStep; prevStep = step
        if !removed.isEmpty {
            for e in removed { e.stopAllAnimations(); e.isEnabled = true }
            removed.removeAll(); model?.trashedCount = 0
        }
        layout(animated: true, twist: step == 5 && from != 5)

        let P = parts
        let water: Float = step >= 7 ? 0.15 : (step >= 3 ? 1 : 0)
        let grounds: Float = step >= 4 ? 1 : 0
        let coffee: Float = step >= 7 ? 1 : 0
        setLevel(P.water, water, step == 7 ? 4.0 : 1.2)
        setLevel(P.grounds, grounds, 1.0)
        setLevel(P.coffee, coffee, step == 7 ? 4.0 : 0.6)
        P.flames.isEnabled = (step == 6 || step == 7)
        P.stream.isEnabled = step == 7
        let lidOpen = step == 6 || step == 7
        P.lid.stopAllAnimations()
        P.lid.move(to: Transform(scale: .one, rotation: simd_quatf(angle: lidOpen ? 1.25 : 0, axis: [0, 0, 1]), translation: P.lid.position),
                   relativeTo: P.top, duration: 0.6, timingFunction: .easeInOut)
        setXray(step == 3 || step == 4 || step == 7)
        if step == 7 { pulseStream() }
    }

    private func pulseStream() {
        guard model?.step == 7 else { return }
        let s = parts.stream
        let up = s.scale.y > 1.1 ? Float(0.8) : Float(1.35)
        s.move(to: Transform(scale: [1, up, 1], rotation: s.orientation, translation: s.position), relativeTo: s.parent, duration: 0.25)
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.25) { [weak self] in self?.pulseStream() }
    }

    private func layout(animated: Bool, twist: Bool = false) {
        let step = model?.step ?? 0
        for p in [parts.boiler, parts.funnel, parts.top] {
            p.stopAllAnimations()
            let dest = Transform(scale: .one, rotation: simd_quatf(angle: 0, axis: [0, 1, 0]), translation: home(p, step: step))
            if twist && p === parts.top {
                // ขันเกลียว: ลอยเหนือหม้อล่างแล้วหมุนลง
                let hover = Transform(scale: .one, rotation: simd_quatf(angle: -.pi * 0.9, axis: [0, 1, 0]), translation: [0, 0.035, 0])
                p.move(to: hover, relativeTo: root, duration: 0.7, timingFunction: .easeInOut)
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.75) {
                    p.move(to: dest, relativeTo: self.root, duration: 0.9, timingFunction: .easeOut)
                }
            } else if animated {
                p.move(to: dest, relativeTo: root, duration: 0.8, timingFunction: .easeInOut)
            } else {
                p.transform = dest
            }
        }
    }

    /// จำลองการลากด้วยเมาส์จริง (ส่ง NSEvent เข้า mouseDown/Dragged/Up) ใช้ใน --selftest
    func simulateDrag(from a: CGPoint, to b: CGPoint, steps: Int, dt: TimeInterval) {
        let t0 = ProcessInfo.processInfo.systemUptime
        func ev(_ type: NSEvent.EventType, _ p: CGPoint, _ t: TimeInterval) -> NSEvent {
            NSEvent.mouseEvent(with: type, location: convert(p, to: nil), modifierFlags: [], timestamp: t,
                               windowNumber: window?.windowNumber ?? 0, context: nil, eventNumber: 0, clickCount: 1, pressure: 1)!
        }
        mouseDown(with: ev(.leftMouseDown, a, t0))
        for i in 1...steps {
            let f = CGFloat(i) / CGFloat(steps)
            mouseDragged(with: ev(.leftMouseDragged, CGPoint(x: a.x + (b.x - a.x) * f, y: a.y + (b.y - a.y) * f), t0 + dt * Double(i)))
        }
        mouseUp(with: ev(.leftMouseUp, b, t0 + dt * Double(steps)))
    }
    func screenCenter(of part: Entity) -> CGPoint? { project(part.visualBounds(relativeTo: nil).center) }

    // MARK: ทดสอบตัวเอง (--selftest): ตรวจระบบพิกัดการคลิก
    func selfTestReport() -> String {
        var out = ["isFlipped=\(isFlipped) bounds=\(bounds.size)"]
        for p in [parts.boiler, parts.funnel, parts.top] {
            let b = p.visualBounds(relativeTo: nil)
            if let sp = project(b.center) {
                let got = partRoot(hitTest(sp).first?.entity)?.name ?? "nil"
                out.append("\(p.name) center→screen \(Int(sp.x)),\(Int(sp.y)) pick=\(got)")
            }
        }
        if let hi = project([0, 0.17, 0]), let lo = project([0, 0, 0]) {
            out.append("top-of-pot y=\(Int(hi.y)) bottom y=\(Int(lo.y)) (y โตขึ้นด้านบน=\(hi.y > lo.y))")
        }
        out.append("trashRect=\(trashRect())")
        return out.joined(separator: "\n")
    }
}
