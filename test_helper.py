"""Independent small-board enumeration plus privacy/failure regressions."""
import itertools
import unittest
from reader import Cell, VisibleBoard
from engine import HintEngine, get_hint
import z3

P=list(itertools.product(range(3),repeat=2))

def neighbors(p,diag=False):
    return [q for q in P if q!=p and (max(abs(p[0]-q[0]),abs(p[1]-q[1]))==1 if diag else abs(p[0]-q[0])+abs(p[1]-q[1])==1)]

def components(cells,diag=False):
    todo=set(cells);groups=[]
    while todo:
        todo.remove(start:=min(todo));group={start};front=[start]
        while front:
            for q in neighbors(front.pop(),diag):
                if q in todo:todo.remove(q);group.add(q);front.append(q)
        groups.append(group)
    return groups

def valid(rule,mines):
    if rule=="V":return True
    if rule=="B":
        return len({sum((r,c) in mines for c in range(3)) for r in range(3)})==1 and len({sum((r,c) in mines for r in range(3)) for c in range(3)})==1
    if rule=="C":return len(components(mines,True))<=1
    if rule=="D":return all(sum(q in mines for q in neighbors(p))==1 for p in mines)
    if rule=="S":
        degrees=[sum(q in mines for q in neighbors(p)) for p in mines]
        return len(components(mines))==1 and all(d in (1,2) for d in degrees) and degrees.count(1)==2
    if rule=="Q":return all(any((r+a,c+b) in mines for a,b in itertools.product(range(2),repeat=2)) for r,c in itertools.product(range(2),repeat=2))
    if rule=="T":
        return not any(all((r+i*dr,c+i*dc) in mines for i in range(3)) for r,c in P for dr,dc in [(1,0),(0,1),(1,1),(1,-1)])
    if rule=="O":
        if len(components(set(P)-mines))>1:return False
        if any(not any(r in (0,2) or c in (0,2) for r,c in g) for g in components(mines)):return False
        for r,c in itertools.product(range(2),repeat=2):
            a,b,d,e=[p in mines for p in [(r,c),(r,c+1),(r+1,c),(r+1,c+1)]]
            if a==e and b==d and a!=b:return False
        return True
    raise ValueError(rule)

def blank(rule="V"):
    return VisibleBoard("test","test",3,3,[rule],None,[[Cell("hidden") for _ in range(3)] for _ in range(3)],{})

class HelperTests(unittest.TestCase):
    def test_readme_example(self):
        board = VisibleBoard("demo","V",1,2,["V"],1,
                             [[Cell("clue","O",1), Cell("hidden")]],{})
        result = get_hint(board,4)
        self.assertEqual(result["status"], "hint")
        self.assertTrue(result["target"]["mine"])
        self.assertEqual(result["target"]["col"],2)

    def test_all_global_rules_against_exhaustive_enumeration(self):
        for rule in ["V","B","C","D","S","Q","T","O"]:
            engine=HintEngine(blank(rule),seconds=60)
            for mask in range(512):
                mines={p for i,p in enumerate(P) if mask&(1<<i)}
                engine.solver.push()
                engine.solver.add(*[engine.vars[p]==(p in mines) for p in P])
                status=engine.check();engine.solver.pop()
                self.assertNotEqual(status,z3.unknown,(rule,mask))
                self.assertEqual(status==z3.sat,valid(rule,mines),(rule,mask))

    def test_visible_clues_and_hint_have_no_guess(self):
        for rule in ["V","B","C","D","S","Q","T","O"]:
            truths=[{p for i,p in enumerate(P) if m&(1<<i)} for m in range(1,511)]
            truth=next(t for t in truths if valid(rule,t) and len(t)<=6)
            safe=sorted(set(P)-truth)[:2]
            board=blank(rule);board.total_mines=len(truth)
            for r,c in safe:board.cells[r][c]=Cell("clue","O",sum(q in truth for q in neighbors((r,c),True)))
            admissible=[t for t in truths if len(t)==len(truth) and valid(rule,t) and not t.intersection(safe) and all(sum(q in t for q in neighbors(p,True))==board.cells[p[0]][p[1]].value for p in safe)]
            result=get_hint(board,4)
            if result["status"]=="hint":
                x=result["target"];pos=x["row"]-1,x["col"]-1
                self.assertTrue(admissible)
                self.assertTrue(all((pos in t)==x["mine"] for t in admissible),(rule,result))
            self.assertNotEqual(result["status"],"inconsistent")

    def test_ambiguous_board_not_presented_as_certain(self):
        board=VisibleBoard("test","test",1,2,["V"],1,[[Cell("hidden"),Cell("hidden")]],{})
        self.assertEqual(get_hint(board)["status"],"no_forced_move")

    def test_wrong_flags_are_reported(self):
        b=blank();b.cells[0][0]=Cell("clue","O",1);b.cells[0][1]=Cell("flag");b.cells[1][0]=Cell("flag")
        self.assertEqual(get_hint(b)["status"],"inconsistent")

    def test_zero_time_does_not_claim_proof(self):
        self.assertEqual(get_hint(blank(),0)["status"],"timeout")
