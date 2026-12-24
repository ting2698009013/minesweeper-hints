"""Logical hints over visible cells only. No access to PCK files or game memory."""
from __future__ import annotations
from dataclasses import dataclass
import time
import z3
from reader import VisibleBoard, RING, ORTHO, RULES, clue_region, ring_runs

def label(r,c):
    return f"{chr(65+c)}{r+1}"

def count(xs):
    return z3.Sum([z3.If(x,1,0) for x in xs]) if xs else z3.IntVal(0)

@dataclass
class Fact:
    name: str
    expr: object
    text: str
    cells: list[tuple[int,int]]
    kind: str

class HintEngine:
    def __init__(self, board: VisibleBoard, seconds=12):
        self.board = board
        self.deadline = time.monotonic()+seconds
        self.positions = [(r,c) for r in range(board.rows) for c in range(board.cols)]
        self.vars = {(r,c):z3.Bool(f"mine_{r}_{c}") for r,c in self.positions}
        self.facts = []
        self.solver = z3.Solver()
        self.solver.set(random_seed=0)
        self._build()

    def add(self, expr, text, cells=(), kind="rule"):
        fact = Fact(f"fact_{len(self.facts)}",expr,text,list(cells),kind)
        self.facts.append(fact)
        self.solver.add(z3.Implies(z3.Bool(fact.name),expr))

    def check(self, assumptions=None):
        remaining = self.deadline-time.monotonic()
        if remaining <= 0:
            return z3.unknown
        self.solver.set(timeout=max(1,min(2000,int(remaining*1000))))
        return self.solver.check(*([z3.Bool(f.name) for f in self.facts] if assumptions is None else assumptions))

    def neighbors(self, r,c, diagonal=False):
        return [(r+a,c+b) for a,b in (RING if diagonal else ORTHO) if (r+a,c+b) in self.vars]

    def connection(self, active, adjacency, prefix, fixed_root=None):
        """A strictly descending rank path to one root encodes connectivity."""
        n = len(active)
        ranks = [z3.Int(f"rank_{prefix}_{i}") for i in range(n)]
        root = z3.Int(f"root_{prefix}") if fixed_root is None else z3.IntVal(fixed_root)
        exprs = [root >= 0, root < n]
        for i in range(n):
            exprs += [z3.Implies(root == i,active[i]),
                      z3.Implies(active[i],z3.And(ranks[i]>=0,ranks[i]<n)),
                      z3.Implies(z3.And(active[i],root != i),z3.Or([z3.And(active[j],ranks[j]<ranks[i]) for j in adjacency[i]]))]
        return z3.Or(z3.Not(z3.Or(active)),z3.And(exprs))

    def _build(self):
        b, v = self.board, self.vars
        for r,c in self.positions:
            cell = b.cells[r][c]
            if cell.kind == "flag":
                self.add(v[r,c], f"{label(r,c)} 已插旗，按雷处理。",[(r,c)],"flag")
            elif cell.kind != "hidden":
                self.add(z3.Not(v[r,c]),f"{label(r,c)} 已打开，是安全格。",[(r,c)],"open")
            if cell.kind != "clue":
                continue
            typ,n = cell.clue_type,cell.value
            region = clue_region(b.rows,b.cols,r,c,typ,b.rules)
            weights = lambda p: 1+(sum(p)%2 if "@c" in b.rules else 0)
            total = count([v[p] for p in region])
            weighted = z3.Sum([z3.If(v[p],weights(p),0) for p in region]) if region else z3.IntVal(0)
            text = f"{label(r,c)} 的线索为 {n}"
            if typ in "OXYZ":
                expr = total == n
                meaning = "对应范围内恰有这么多颗雷"
            elif typ in "BM":
                expr = weighted == n; meaning = "对应范围的加权雷数之和"
            elif typ in "ACN":
                factor = 3 if typ == "A" or "M" in b.rules else 2
                s = z3.Sum([z3.If(v[p],1-factor*(sum(p)%2 if "@c" in b.rules else 0),0) for p in region]) if region else z3.IntVal(0)
                expr = z3.Or(s==n,s==-n); meaning = "对应范围内两种底色雷数的差值绝对值"
            elif typ in "DEGL":
                s = weighted if typ in "DE" or "M" in b.rules else total
                expr = z3.Or(s==n-1,s==n+1); meaning = "真实计数只能比显示数字多 1 或少 1"
            elif typ == "W":
                expr = z3.Or(total==2*n,total==2*n+1); meaning = "真实计数除以 2 后向下取整"
            elif typ in "STR":
                terms = []
                for mask in range(256):
                    bits = [bool(mask&(1<<i)) for i in range(8)]
                    runs = ring_runs(bits)
                    value = (runs or [0]) if typ=="T" else len(runs) if typ=="S" else max(runs,default=0)
                    if value != n:
                        continue
                    exprs = []
                    for (dr,dc),bit in zip(RING,bits):
                        p = r+dr,c+dc
                        if p in v:
                            exprs.append(v[p] if bit else z3.Not(v[p]))
                        elif bit:
                            break
                    else:
                        terms.append(z3.And(exprs))
                expr = z3.Or(terms)
                meaning = "周围一圈的连续雷段长度" if typ=="T" else "周围一圈的雷段数" if typ=="S" else "周围最长雷段的长度"
            elif typ == "I":
                visible = []
                for dr,dc in ORTHO:
                    a,d = r+dr,c+dc
                    ray = []
                    while (a,d) in v:
                        ray.append(z3.Not(v[a,d]));visible.append(z3.And(ray));a+=dr;d+=dc
                expr = count(visible)==n-1; meaning = "包括自身、沿四方向遇雷前的安全格总数"
            else:
                raise ValueError(f"未支持的线索 {typ}，不会按标准数字误算。")
            self.add(expr,text+"："+meaning+"。",[(r,c)],"clue")
        if b.total_mines is not None:
            self.add(count(list(v.values()))==b.total_mines,f"全盘共有 {b.total_mines} 颗雷。",kind="total")
        if "B" in b.rules:
            # With hidden total, balance still means all rows/columns have equal sums.
            for r in range(b.rows):
                cells=[(r,c) for c in range(b.cols)]
                target = b.total_mines//b.rows if b.total_mines is not None else count([v[0,c] for c in range(b.cols)])
                self.add(count([v[p] for p in cells])==target,
                         f"平衡规则：第 {r+1} 行"+(f"恰有 {target} 颗雷。" if isinstance(target,int) else "与其他行雷数相同。"),cells,"balance")
            for c in range(b.cols):
                cells=[(r,c) for r in range(b.rows)]
                target = b.total_mines//b.cols if b.total_mines is not None else count([v[r,0] for r in range(b.rows)])
                self.add(count([v[p] for p in cells])==target,
                         f"平衡规则：{chr(65+c)} 列"+(f"恰有 {target} 颗雷。" if isinstance(target,int) else "与其他列雷数相同。"),cells,"balance")
        for r,c in self.positions:
            if "D" in b.rules:
                nb=self.neighbors(r,c)
                self.add(z3.Implies(v[r,c],count([v[p] for p in nb])==1),f"成对规则：{label(r,c)} 若是雷，上下左右必须恰有一颗雷。",[(r,c)]+nb)
            if "T" in b.rules:
                for dr,dc in ((1,0),(0,1),(1,1),(1,-1)):
                    group=[(r+i*dr,c+i*dc) for i in range(3)]
                    if all(p in v for p in group):
                        self.add(z3.Not(z3.And([v[p] for p in group])),"不三连规则："+"、".join(label(*p) for p in group)+" 不能全是雷。",group)
            if "Q" in b.rules and r+1<b.rows and c+1<b.cols:
                group=[(r,c),(r+1,c),(r,c+1),(r+1,c+1)]
                self.add(z3.Or([v[p] for p in group]),f"四格规则：以 {label(r,c)} 为左上角的 2×2 区域至少有一颗雷。",group)
        idx={p:i for i,p in enumerate(self.positions)}
        for rule in ("C","S","O"):
            if rule not in b.rules:
                continue
            active=[z3.Not(v[p]) if rule=="O" else v[p] for p in self.positions]
            adjacency=[[idx[q] for q in self.neighbors(*p,diagonal=rule=="C")] for p in self.positions]
            self.add(self.connection(active,adjacency,rule),
                     "连通规则：全部雷通过八邻接连通。" if rule=="C" else "蛇规则：全部雷通过上下左右连通。" if rule=="S" else "区域规则：全部安全格通过上下左右连通。")
            if rule=="S":
                ends=[]
                for r,c in self.positions:
                    s=count([v[p] for p in self.neighbors(r,c)])
                    self.add(z3.Implies(v[r,c],z3.And(s>=1,s<=2)),f"蛇规则：{label(r,c)} 若是雷，四邻接雷数只能为 1 或 2。",[(r,c)])
                    ends.append(z3.And(v[r,c],s==1))
                self.add(count(ends)==2,"蛇规则：整条蛇恰好有两个端点。")
            if rule=="O":
                n=len(self.positions)
                adjacency=[[idx[q] for q in self.neighbors(*p)] for p in self.positions]+[[]]
                for i,(r,c) in enumerate(self.positions):
                    if r in (0,b.rows-1) or c in (0,b.cols-1):
                        adjacency[i].append(n);adjacency[n].append(i)
                self.add(self.connection(list(v.values())+[z3.BoolVal(True)],adjacency,"outside",n),"区域规则：每片上下左右相连的雷区都必须接触棋盘边界。")
                for r in range(b.rows-1):
                    for c in range(b.cols-1):
                        a,d,e,f=v[r,c],v[r,c+1],v[r+1,c],v[r+1,c+1]
                        self.add(z3.Not(z3.And(a==f,d==e,a!=d)),f"区域规则：以 {label(r,c)} 为左上角的 2×2 区域，雷与安全格不能交叉相隔。",[(r,c),(r,c+1),(r+1,c),(r+1,c+1)])

    def hint(self):
        status=self.check()
        if status==z3.unsat:
            names={str(x) for x in self.solver.unsat_core()}
            return {"status":"inconsistent","message":"当前线索与插旗存在冲突，请检查旗子，或等待局面重新同步。", "premises":[f.text for f in self.facts if f.name in names]}
        if status==z3.unknown:
            return {"status":"timeout","message":"这一局的约束较复杂，限时内未完成验证；暂不给确定提示。"}
        unknown=[p for p in self.positions if self.board.cells[p[0]][p[1]].kind=="hidden"]
        if not unknown:
            return {"status":"complete","message":"当前棋盘已经没有未打开的格子。"}
        model=self.solver.model()
        direct=self._direct_hint(unknown)
        if direct:
            return direct
        arithmetic=self._arithmetic_hint(unknown)
        if arithmetic:
            return arithmetic
        candidates=sorted(unknown,key=lambda p:(-sum(self.board.cells[q[0]][q[1]].kind=="clue" for q in self.neighbors(*p,diagonal=True)),p))
        had_unknown=False
        for p in candidates:
            val=z3.is_true(model.eval(self.vars[p],model_completion=True))
            self.solver.push();self.solver.add(self.vars[p] != val)
            status=self.check()
            if status==z3.unsat:
                names={str(x) for x in self.solver.unsat_core()}
                core=[f for f in self.facts if f.name in names]
                # Delete unnecessary premises while retaining a valid proof.
                for f in list(core):
                    if time.monotonic()>self.deadline-.2:
                        break
                    trial=[q for q in core if q is not f]
                    if self.check([z3.Bool(q.name) for q in trial])==z3.unsat:
                        core=trial
                self.solver.pop()
                return self._result(p,val,core)
            self.solver.pop()
            if status==z3.unknown:
                had_unknown=True
                if time.monotonic()>=self.deadline:break
        incomplete=had_unknown or time.monotonic()>=self.deadline
        return {"status":"timeout" if incomplete else "no_forced_move",
                "message":"在本次限时内没有得到已验证的确定步骤。" if incomplete else "当前公开信息没有推出确定格子；请核对是否读到了最新局面。"}

    def _arithmetic_hint(self, unknown):
        """Small, explainable subset/subtraction proofs, including two disjoint sums."""
        b=self.board
        base=[]
        def region(cells,total,name,focus):
            hidden=frozenset(p for p in cells if p in unknown)
            flags=sum(b.cells[r][c].kind=="flag" for r,c in cells)
            if hidden:
                base.append((hidden,total-flags,[f"{name}：扣除已有 {flags} 面旗，这个未开范围还需要 {total-flags} 颗雷。"],set(focus),[name]))
        for r,c in self.positions:
            cell=b.cells[r][c]
            if cell.kind=="clue" and cell.clue_type in "OXYZ":
                region(clue_region(b.rows,b.cols,r,c,cell.clue_type,b.rules),cell.value,f"{label(r,c)} 的数字 {cell.value}",[(r,c)])
        if "B" in b.rules and b.total_mines is not None:
            for r in range(b.rows):
                cells=[(r,c) for c in range(b.cols)];region(cells,b.total_mines//b.rows,f"第 {r+1} 行",cells)
            for c in range(b.cols):
                cells=[(r,c) for r in range(b.rows)];region(cells,b.total_mines//b.cols,f"{chr(65+c)} 列",cells)
        if b.total_mines is not None:
            region(self.positions,b.total_mines,"全盘雷数",[])
        regions={ (x[0],x[1]):x for x in base }
        # Two disjoint counting regions can be added without double-counting.
        for i,a in enumerate(base):
            for d in base[i+1:]:
                if not a[0].isdisjoint(d[0]):continue
                merged=(a[0]|d[0],a[1]+d[1],a[2]+d[2],a[3]|d[3],a[4]+d[4])
                regions.setdefault((merged[0],merged[1]),merged)
        choices=[]
        sums=list(regions.values())
        for small in sums:
            if time.monotonic()>=self.deadline:return None
            for big in sums:
                if len(small[0])>=len(big[0]) or not small[0].issubset(big[0]):continue
                extra=big[0]-small[0];remaining=big[1]-small[1]
                if remaining not in (0,len(extra)):continue
                p=min(extra);val=remaining==len(extra)
                score=(len(small[2])+len(big[2]),val,len(big[0]),p)
                choices.append((score,p,val,small,big,extra,remaining))
        for _,p,val,small,big,extra,remaining in sorted(choices,key=lambda x:x[0])[:10]:
            self.solver.push();self.solver.add(self.vars[p]!=val);status=self.check();self.solver.pop()
            if status!=z3.unsat:continue
            def describe(group,name):
                text="\n".join("• "+s for s in group[2])
                if len(group[2])>1:text+=f"\n这两个未开范围不重叠，合起来是{name}，共需 {group[1]} 颗雷。"
                else:text+=f"\n把这个未开范围记为{name}，共需 {group[1]} 颗雷。"
                return text
            reason=describe(small,"小范围")+"\n\n"+describe(big,"大范围")
            reason+=f"\n\n小范围完全包含在大范围里。大范围减去小范围后，还剩 {len(extra)} 个未开格，雷数为 {big[1]} − {small[1]} = {remaining}。"
            reason+="因此这部分全部是雷。" if val else "因此这部分全部安全。"
            focus=sorted(small[3]|big[3])
            return {"status":"hint","method":"subtraction",
                    "direction":"比较“"+" + ".join(small[4])+"”与“"+" + ".join(big[4])+"”覆盖的未开范围。试着用大范围减去小范围。",
                    "reason":reason,"conclusion":f"{label(*p)}（第 {p[0]+1} 行、第 {p[1]+1} 列）确定"+("是雷，可以插旗。" if val else "安全，可以打开。"),
                    "target":{"row":p[0]+1,"col":p[1]+1,"mine":val},"focus":[[r+1,c+1] for r,c in focus],"premises":small[2]+big[2]}
        return None

    def _direct_hint(self, unknown):
        # Prefer simple local/counting explanations, then verify with the full model.
        b=self.board
        regions=[]
        for r,c in self.positions:
            cell=b.cells[r][c]
            if cell.kind=="clue" and cell.clue_type in "OXYZ":
                regions.append((clue_region(b.rows,b.cols,r,c,cell.clue_type,b.rules),cell.value,f"{label(r,c)} 的数字 {cell.value}",[(r,c)]))
        if "B" in b.rules and b.total_mines is not None:
            for r in range(b.rows): regions.append(([(r,c) for c in range(b.cols)],b.total_mines//b.rows,f"第 {r+1} 行的平衡规则",[(r,c) for c in range(b.cols)]))
            for c in range(b.cols): regions.append(([(r,c) for r in range(b.rows)],b.total_mines//b.cols,f"{chr(65+c)} 列的平衡规则",[(r,c) for r in range(b.rows)]))
        for region,total,source,focus in regions:
            flags=sum(b.cells[r][c].kind=="flag" for r,c in region)
            hidden=[p for p in region if p in unknown]
            remaining=total-flags
            if not hidden or remaining not in (0,len(hidden)):
                continue
            val=remaining==len(hidden)
            p=hidden[0]
            self.solver.push();self.solver.add(self.vars[p]!=val)
            status=self.check();self.solver.pop()
            if status!=z3.unsat:
                continue
            reason=f"根据{source}，这个范围需要 {total} 颗雷。已有 {flags} 面旗，剩下 {len(hidden)} 个未打开格，所以还需放 {remaining} 颗雷。"
            reason += "剩余格全部是雷。" if val else "所需雷数已经满足，剩余格全部安全。"
            return {"status":"hint","method":"direct","direction":f"先看{source}，比较已插旗数量和未打开格数量。",
                    "reason":reason,"conclusion":f"{label(*p)}（第 {p[0]+1} 行、第 {p[1]+1} 列）确定"+("是雷，可以插旗。" if val else "安全，可以打开。"),
                    "target":{"row":p[0]+1,"col":p[1]+1,"mine":val},"focus":[[r+1,c+1] for r,c in focus],"premises":[reason]}
        return None

    def _result(self,p,val,core):
        useful=[f for f in core if f.kind not in ("open","flag")]
        focus=sorted({q for f in useful for q in f.cells})
        descriptions=[f.text for f in core]
        summary="；".join(f.text.rstrip("。") for f in useful[:3])
        if len(useful)>3: summary += f"，以及另外 {len(useful)-3} 条约束"
        opposite="安全格" if val else "雷"
        conclusion=f"{label(*p)}（第 {p[0]+1} 行、第 {p[1]+1} 列）确定"+("是雷，可以插旗。" if val else "安全，可以打开。")
        reason="把下面这些公开条件放在一起比较：\n"+"\n".join("• "+x for x in descriptions)
        reason+="\n这些条件会排除至少一种格子状态。第 3 级提示可查看具体格子及反证结论。"
        return {"status":"hint","method":"contradiction","direction":"优先联立这些条件："+summary+"。",
                "reason":reason,"conclusion":conclusion+f"\n若假设 {label(*p)} 是{opposite}，上面的条件无法同时成立（约束求解已验证）。",
                "target":{"row":p[0]+1,"col":p[1]+1,"mine":val},"focus":[[r+1,c+1] for r,c in focus],"premises":descriptions}

def get_hint(board, seconds=12):
    start=time.monotonic()
    result=HintEngine(board,seconds).hint()
    result.update({"puzzle":board.puzzle,"elapsed_seconds":round(time.monotonic()-start,3),"source":board.source})
    return result
