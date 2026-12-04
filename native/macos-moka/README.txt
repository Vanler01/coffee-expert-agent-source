# Moka pot 3D — macOS prototype (v11 brewing animation, Moka pot only)

Native SwiftUI + RealityKit window app. No web view; the model is built in code (8-sided lathe shapes), no external model files.

- Build: `./build.sh` → `build/Moka3D.app` (`./build.sh run` to build and open). Needs Xcode (swiftc), macOS 26+ (Liquid Glass panels).
- Self-test: `build/Moka3D.app/Contents/MacOS/Moka3D --selftest <dir>` — snapshots each step, checks click picking, simulates trash-drag / slow-drag / flick / restore, then quits.
- Controls: drag empty space = orbit · two-finger scroll or right-drag or ⌥-drag = pan · pinch / mouse wheel = zoom · double-click empty = reset view ·
  drag a part = move it · flick hard (>1600 pt/s) or drop on the trash = remove · click trash or "ประกอบใหม่" = restore · ←/→ = steps.
- Step text/numbers come from `data/coffee/brewing.md` + `menus.md` (Wikipedia — Moka pot). No brew time is shown because the data has none.
