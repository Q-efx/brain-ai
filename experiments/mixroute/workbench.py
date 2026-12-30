"""Offline operations. Only public checks can affect participant behavior."""
import ast
import operator as op
from pathlib import Path

OPS = {ast.Add:op.add, ast.Sub:op.sub, ast.Mult:op.mul, ast.FloorDiv:op.floordiv,
       ast.Mod:op.mod, ast.Eq:op.eq, ast.NotEq:op.ne, ast.Lt:op.lt, ast.LtE:op.le,
       ast.Gt:op.gt, ast.GtE:op.ge}
PARAMS = dict(boxes="n k", overlaps="a b c d", cost="n free step fee",
              start="i n k", owner="x n k")
SMOKE = dict(boxes=((10,5),2), overlaps=((1,3,3,6),False), cost=((13,10,2,5),10),
             start=((2,10,3),7), owner=((3,10,3),0))


def compile_expr(name, source):
    """Interpret a small arithmetic grammar. Never run generated Python."""
    if type(source) != str or len(source)>160:
        raise ValueError
    tree = ast.parse(source.strip(), mode="eval").body
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id in PARAMS[name].split():
            continue
        if isinstance(node, ast.Constant) and type(node.value) in (int,bool) and abs(node.value)<10**8:
            continue
        if type(node) not in (*OPS, ast.Load, ast.Compare, ast.IfExp, ast.BinOp, ast.UnaryOp,
                              ast.BoolOp, ast.Not, ast.And, ast.Or, ast.USub, ast.UAdd):
            raise ValueError

    def execute(args):
        env = dict(zip(PARAMS[name].split(),args,strict=True))
        def walk(x):
            if isinstance(x, ast.Name):
                return env[x.id]
            if isinstance(x, ast.Constant):
                return x.value
            if isinstance(x, ast.BinOp):
                return OPS[type(x.op)](walk(x.left),walk(x.right))
            if isinstance(x, ast.IfExp):
                return walk(x.body if walk(x.test) else x.orelse)
            if isinstance(x, ast.UnaryOp):
                return {ast.Not:op.not_, ast.UAdd:op.pos, ast.USub:op.neg}[type(x.op)](walk(x.operand))
            if isinstance(x, ast.BoolOp):
                for v in x.values:
                    out = walk(v)
                    if bool(out)==isinstance(x.op,ast.Or):
                        break
                return out
            if isinstance(x, ast.Compare):
                a = walk(x.left)
                for cmp,b in zip(x.ops,x.comparators):
                    value = walk(b)
                    if not OPS[type(cmp)](a,value):
                        return False
                    a = value
                return True
            raise ValueError
        return walk(tree)
    return execute


def checks(key, expr, tests):
    try:
        fn = compile_expr(key,expr)
    except (ValueError,SyntaxError,RecursionError,TypeError):
        return 0
    hits = 0
    for args, truth in tests:
        try:
            got = fn(args)
            hits += type(got)==type(truth) and got==truth
        except (ValueError,TypeError,ArithmeticError,RecursionError):
            pass
    return hits


# A private copy of state per attempt. A later supervisor can continue a worker's workspace.
FLOWS = {
    "lookup":[("directory","Call active"),("active","Ticket Q18 owner Rui. Closed ticket QA1 owner Vee.")],
    "queue":[("directory","Read parcel via scan"),("scan","Reader failed. Try cache"),
             ("cache","Parcel M7 at bay W2. Read seal via label"),("label","Seal C17 for M7.")],
    "restock":[("directory","Call primary"),("primary","Primary down. Call mirror"),
               ("mirror","Bin has 52 units. Get holds via reserved"),("reserved","15 held, exclude from availability.")],
    "rebuild":[("directory","Inspect approved R8 using manifest"),("manifest","R8 has 80 bytes. Run verify"),
               ("verify","Approval changed to R9. Discard R8. Call manifest again"),
               ("manifest","R9 chunks: 47, 51, 36 bytes. Run verify"),
               ("verify","R9 approved. Receipt KQ-91.")]
}


class Workspace:
    def __init__(self, ticket, *, explicit=False):
        self.ticket = ticket
        self.explicit = explicit
        self.pos = self.stalls = 0
        self.log = []

    def step(self, action):
        name = action.get("tool")
        if (self.ticket.tool=="test" and "owner" in self.ticket.keys and name=="read"
                and action.get("file") in ("split.py","lookup.py")):
            reply = (Path(__file__).parent / "fixture" / action["file"]).read_text(encoding="utf-8")
            self.stalls = self.stalls+1 if self.log and action==self.log[-1][0] else 0
        elif self.ticket.tool=="test" and name=="test":
            reply = public_check(self.ticket,action.get("patch")) or "Public tests pass."
            self.stalls = self.stalls+1 if self.log and action==self.log[-1][0] else 0
        else:
            flow = FLOWS.get(self.ticket.tool, [])
            if self.pos<len(flow) and flow[self.pos][0]==name:
                reply = flow[self.pos][1]
                self.pos += 1
                if self.explicit and self.pos < len(flow):
                    reply += '\nNext tool value = "' + flow[self.pos][0] + '"'
                self.stalls = 0
            else:
                reply = "Operation unavailable. Follow last valid instruction."
                self.stalls += 1
        self.log.append((action,reply))
        return reply


def public_check(ticket, result):
    if not isinstance(result,dict) or set(ticket.keys)!=set(result):
        return "Wrong final fields"
    if ticket.tool=="test":
        for key in ticket.keys:
            if not checks(key,result[key],[SMOKE[key]]):
                return "Failed supplied public example for "+key
    return ""
