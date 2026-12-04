"""Main Types of AI Agents — สาธิต 5 ประเภทบนโลกเครื่องดูดฝุ่น 3 ห้อง (A, B, C)

รันได้โดยไม่ต้องใช้ API:  python3 agent_types.py
"""
import random
from collections import deque

ROOMS = ["A", "B", "C"]
MOVES = {"Left": -1, "Right": 1}


class VacuumWorld:
    """สภาพแวดล้อม: ห้องมีปริมาณฝุ่น (0 = สะอาด) และหุ่นยนต์อยู่ในห้องใดห้องหนึ่ง"""

    def __init__(self, dirt: dict[str, int], pos: int = 0):
        self.dirt = dict(dirt)
        self.pos = pos

    def percept(self) -> tuple[str, bool]:
        room = ROOMS[self.pos]
        return room, self.dirt[room] > 0

    def step(self, action: str) -> int:
        """ทำ action แล้วคืน reward: ดูดฝุ่นได้ +10, ดูดห้องสะอาด -1, เดิน -1"""
        if action == "Suck":
            room = ROOMS[self.pos]
            reward = 10 if self.dirt[room] else -1
            self.dirt[room] = 0
            return reward
        if action in MOVES:
            self.pos = max(0, min(len(ROOMS) - 1, self.pos + MOVES[action]))
            return -1
        return 0

    def all_clean(self) -> bool:
        return not any(self.dirt.values())


class SimpleReflexAgent:
    """1) Simple reflex: ใช้กฎ if-then กับสิ่งที่รับรู้ 'ตอนนี้' เท่านั้น ไม่มีความจำ จึงไม่รู้ว่าเมื่อไหร่ควรหยุด"""

    RULES = {"A": "Right", "B": "Right", "C": "Left"}

    def act(self, percept):
        room, dirty = percept
        return "Suck" if dirty else self.RULES[room]


class ModelBasedReflexAgent:
    """2) Model-based reflex: เก็บ internal state (แบบจำลองโลก) ว่าห้องไหนสะอาดแล้ว จึงหยุดได้เมื่องานเสร็จ"""

    def __init__(self):
        self.model = {room: None for room in ROOMS}   # None = ยังไม่รู้สถานะ

    def act(self, percept):
        room, dirty = percept
        self.model[room] = "clean"   # ถ้าสกปรกจะดูดทันที ห้องนี้จึงสะอาดหลังจาก action นี้
        if dirty:
            return "Suck"
        pending = [i for i, r in enumerate(ROOMS) if self.model[r] is None]
        if not pending:
            return "NoOp"
        here = ROOMS.index(room)
        target = min(pending, key=lambda i: abs(i - here))
        return "Right" if target > here else "Left"


class GoalBasedAgent:
    """3) Goal-based: มีเป้าหมาย (ทุกห้องสะอาด) แล้วค้นหาลำดับ action ที่สั้นที่สุดไปถึงเป้าหมาย (BFS)"""

    def plan(self, pos: int, dirty_rooms: set[str]) -> list[str]:
        start = (pos, frozenset(dirty_rooms))
        queue, seen = deque([(start, [])]), {start}
        while queue:
            (p, dirty), path = queue.popleft()
            if not dirty:
                return path
            for action in ("Suck", "Left", "Right"):
                if action == "Suck":
                    nxt = (p, dirty - {ROOMS[p]})
                else:
                    nxt = (max(0, min(len(ROOMS) - 1, p + MOVES[action])), dirty)
                if nxt not in seen:
                    seen.add(nxt)
                    queue.append((nxt, path + [action]))
        return []


class UtilityBasedAgent:
    """4) Utility-based: เลือกทางที่ 'คุ้มที่สุด' ด้วย utility = ประโยชน์ − ต้นทุน ห้องที่ไม่คุ้มจะข้ามไป"""

    def __init__(self, value_per_dirt: int = 3, cost_per_move: int = 4):
        self.value_per_dirt = value_per_dirt
        self.cost_per_move = cost_per_move

    def choose(self, pos: int, dirt: dict[str, int]) -> tuple[int, str | None]:
        options = [(dirt[r] * self.value_per_dirt - abs(i - pos) * self.cost_per_move, r)
                   for i, r in enumerate(ROOMS) if dirt[r]]
        best = max(options, default=(0, None))
        return best if best[0] > 0 else (best[0], None)


class LearningAgent:
    """5) Learning: เรียนรู้จาก reward (Q-learning) — Performance element เลือก action, Critic ให้ reward,
    Learning element ปรับตาราง Q, Problem generator สุ่มลองทางใหม่ (epsilon)"""

    ACTIONS = ("Suck", "Left", "Right")

    def __init__(self, seed: int = 42, alpha: float = 0.5, gamma: float = 0.9, epsilon: float = 0.2):
        self.rng = random.Random(seed)
        self.alpha, self.gamma, self.epsilon = alpha, gamma, epsilon
        self.q: dict[tuple, float] = {}

    def act(self, state, explore: bool = True) -> str:
        if explore and self.rng.random() < self.epsilon:            # problem generator
            return self.rng.choice(self.ACTIONS)
        return max(self.ACTIONS, key=lambda a: self.q.get((state, a), 0.0))  # performance element

    def learn(self, state, action, reward, next_state) -> None:      # learning element
        best_next = max(self.q.get((next_state, a), 0.0) for a in self.ACTIONS)
        old = self.q.get((state, action), 0.0)
        self.q[(state, action)] = old + self.alpha * (reward + self.gamma * best_next - old)

    def train(self, episodes: int = 300, steps: int = 6) -> None:
        for _ in range(episodes):
            world = VacuumWorld({r: self.rng.randint(0, 1) for r in ROOMS}, pos=self.rng.randrange(len(ROOMS)))
            for _ in range(steps):
                state = world.percept()
                action = self.act(state)
                reward = world.step(action)                           # critic (reward จากสภาพแวดล้อม)
                self.learn(state, action, reward, world.percept())


def _run_reflex(agent, world: VacuumWorld, max_steps: int = 8) -> list[str]:
    trace = []
    for _ in range(max_steps):
        room, dirty = world.percept()
        action = agent.act((room, dirty))
        trace.append(f"{room}{'*' if dirty else ''}→{action}")
        if action == "NoOp":
            break
        world.step(action)
    return trace


def demo() -> None:
    start = {"A": 1, "B": 0, "C": 1}
    print("โลกเริ่มต้น: A สกปรก, B สะอาด, C สกปรก (หุ่นยนต์อยู่ห้อง A)  * = ห้องสกปรก\n")

    print("1) Simple reflex agent")
    print("   " + "  ".join(_run_reflex(SimpleReflexAgent(), VacuumWorld(start))))
    print("   → ทำความสะอาดครบแต่ไม่หยุด เดินวน B↔C ไปเรื่อย ๆ เพราะไม่มีความจำ\n")

    print("2) Model-based reflex agent")
    print("   " + "  ".join(_run_reflex(ModelBasedReflexAgent(), VacuumWorld(start))))
    print("   → จำได้ว่าห้องไหนสะอาดแล้ว จึงหยุด (NoOp) เมื่อครบทุกห้อง\n")

    print("3) Goal-based agent")
    plan = GoalBasedAgent().plan(0, {r for r, d in start.items() if d})
    print(f"   แผนที่สั้นที่สุดสู่เป้าหมาย 'ทุกห้องสะอาด': {plan}\n")

    print("4) Utility-based agent (ฝุ่น A=0, B=5, C=1 | ได้ 3 แต้มต่อฝุ่น 1 หน่วย, เสีย 4 แต้มต่อการเดิน 1 ห้อง)")
    agent, dirt, pos = UtilityBasedAgent(), {"A": 0, "B": 5, "C": 1}, 0
    while True:
        score, room = agent.choose(pos, dirt)
        if room is None:
            print(f"   ห้องที่เหลือไม่คุ้ม (utility สูงสุด = {score}) → หยุด")
            break
        print(f"   ไปห้อง {room} (utility = {score}) แล้วดูดฝุ่น")
        pos, dirt[room] = ROOMS.index(room), 0
    print()

    print("5) Learning agent (Q-learning 300 รอบ)")
    learner = LearningAgent()
    learner.train()
    for room in ROOMS:
        for dirty in (True, False):
            state = (room, dirty)
            print(f"   ห้อง {room} {'สกปรก' if dirty else 'สะอาด'}: เรียนรู้ว่าควร {learner.act(state, explore=False)}")
    print("   → ไม่ได้เขียนกฎให้ แต่เรียนรู้เองจาก reward ว่าห้องสกปรกต้อง Suck")


if __name__ == "__main__":
    demo()
