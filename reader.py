from __future__ import annotations
from dataclasses import asdict, dataclass

RING = ((-1,-1),(-1,0),(-1,1),(0,1),(1,1),(1,0),(1,-1),(0,-1))
ORTHO = ((-1,0),(1,0),(0,-1),(0,1))
SUPPORTED = {"V","B","Q","T","D","C","S","O","M","N","L","X","W","P","E","@c","#"}
RULES = {
    "V":"标准：数字表示周围八格的雷数。",
    "B":"平衡：每行雷数相同，每列雷数也相同。",
    "Q":"四格：每个 2×2 区域至少有一颗雷。",
    "T":"不三连：横、竖、斜方向都不能有连续三颗雷。",
    "D":"成对：每颗雷恰好有一颗上下左右相邻的雷。",
    "C":"连通：所有雷通过横、竖或斜相邻连成一片。",
    "S":"蛇：雷通过上下左右连成一条不分叉的链，恰有两个端点。",
    "O":"区域：安全格上下左右连通；每片雷区接触边界，2×2 内不能交叉相隔。",
    "M":"加权：棋盘两种底色上的雷，分别计为 1 和 2。",
    "N":"差值：数字表示两种底色上相邻雷数之差的绝对值。",
    "L":"谎言：显示数字与真正的邻域雷数相差 1。",
    "X":"十字：数字统计上下左右各延伸两格范围内的雷。",
    "W":"分组：数字列出周围一圈各段连续雷的长度，顺序不计。",
    "P":"分段：数字表示周围一圈连续雷段的数量。",
    "E":"视野：数字统计自身及上下左右方向遇雷之前可见的安全格。",
    "#":"混合线索：每个已打开格子的线索类型单独处理。",
}

class ReadError(ValueError):
    pass

@dataclass
class Cell:
    kind: str  # hidden, flag, question, clue
    clue_type: str | None = None
    value: int | list[int] | None = None

@dataclass
class VisibleBoard:
    puzzle: str
    set_id: str
    rows: int
    cols: int
    rules: list[str]
    total_mines: int | None
    cells: list[list[Cell]]
    source: dict

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, data):
        result = dict(data)
        result["cells"] = [[Cell(**c) for c in row] for row in data["cells"]]
        return cls(**result)

def ring_runs(bits):
    if all(bits):
        return [8]
    start = bits.index(False)
    runs, n = [], 0
    for k in range(1, 9):
        if bits[(start+k) % 8]:
            n += 1
        elif n:
            runs.append(n)
            n = 0
    return sorted(runs)

def clue_region(rows, cols, r, c, typ, rules):
    if typ == "X":
        offsets = [(a,b) for a,b in ((-2,-1),(-2,1),(-1,-2),(-1,2),(1,-2),(1,2),(2,-1),(2,1))]
    elif typ in "YZBC" or "X" in rules:
        offsets = [(d,0) for d in (-2,-1,1,2)] + [(0,d) for d in (-2,-1,1,2)]
        if typ == "Y":
            offsets = list(ORTHO)
    else:
        offsets = list(RING)
    return [(r+a,c+b) for a,b in offsets if 0 <= r+a < rows and 0 <= c+b < cols]
