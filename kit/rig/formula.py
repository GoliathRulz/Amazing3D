import ast
import operator
import numpy as np

BINARY = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.BitAnd: operator.and_,
    ast.BitOr: operator.or_,
    ast.BitXor: operator.xor,
}
UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg, ast.Invert: operator.invert, ast.Not: operator.not_}
COMPARE = {
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.In: lambda a, b: a in b,
    ast.NotIn: lambda a, b: a not in b,
}
NUMPY_NAMES = {
    'abs',
    'all',
    'any',
    'clip',
    'e',
    'inf',
    'isin',
    'max',
    'mean',
    'median',
    'min',
    'ones_like',
    'percentile',
}
NUMPY_NAMES |= {'pi', 'round', 'sum', 'where', 'zeros_like', 'interp', 'float32', 'float64', 'linspace', 'array'}
METHODS = {'all', 'any', 'astype', 'clip', 'max', 'mean', 'min', 'round', 'sum'}


def attribute(value, name):
    """A name after a dot: an allowed numpy name, an array's method, or a plain value on a landmark record."""
    if name.startswith('_'):
        raise ValueError('a formula may not read %r' % name)
    if value is np:
        if name in NUMPY_NAMES or isinstance(getattr(np, name, None), np.ufunc):
            return getattr(np, name)
        raise ValueError('a formula may not use np.%s' % name)
    if isinstance(value, (np.ndarray, np.generic)):
        if name in METHODS or name in ('T', 'shape', 'size'):
            return getattr(value, name)
        raise ValueError("a formula may not use an array's .%s" % name)
    found = vars(value).get(name) if hasattr(value, '__dict__') and not callable(value) else None
    if found is None:
        raise ValueError('a formula found no %r there' % name)
    return found


def step_part(names, node):
    if isinstance(node, ast.IfExp):
        return step(node.body if step(node.test, names) else node.orelse, names)
    if isinstance(node, ast.Subscript):
        return step(node.value, names)[step(node.slice, names)]
    if isinstance(node, ast.Slice):
        return slice(*(None if part is None else step(part, names) for part in (node.lower, node.upper, node.step)))
    if isinstance(node, (ast.Tuple, ast.List)):
        values = [step(part, names) for part in node.elts]
        return tuple(values) if isinstance(node, ast.Tuple) else values
    if isinstance(node, ast.Attribute):
        return attribute(step(node.value, names), node.attr)
    if isinstance(node, ast.Call):
        given = {word.arg: step(word.value, names) for word in node.keywords if word.arg}
        return step(node.func, names)(*(step(part, names) for part in node.args), **given)
    raise ValueError('a formula may not hold %s' % type(node).__name__)


def step_compare(names, node):
    if isinstance(node, ast.Compare) and all(type(op) in COMPARE for op in node.ops):
        left, result = step(node.left, names), True
        for op, right in zip(node.ops, node.comparators, strict=True):
            right = step(right, names)
            result = COMPARE[type(op)](left, right)
            if len(node.ops) > 1 and not result:
                break
            left = right
        return result
    return step_part(names, node)


def step_name(names, node):
    if node.id in names:
        return names[node.id]
    if node.id in ('float', 'int', 'bool', 'len'):
        return {'float': float, 'int': int, 'bool': bool, 'len': len}[node.id]
    raise ValueError('a formula names %r, which is not one of %s' % (node.id, ', '.join(sorted(names))))


def step(node, names):
    """One step of the formula: works its parts out first, then joins them."""
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        return step_name(names, node)
    if isinstance(node, ast.BinOp) and type(node.op) in BINARY:
        return BINARY[type(node.op)](step(node.left, names), step(node.right, names))
    if isinstance(node, ast.UnaryOp):
        return UNARY[type(node.op)](step(node.operand, names))
    if isinstance(node, ast.BoolOp):
        stops = isinstance(node.op, ast.Or)
        for part in node.values:
            value = step(part, names)
            if bool(value) is stops:
                break
        return value
    return step_compare(names, node)


def formula(text, *names):
    """The value of a formula over the names given (one or more dicts; a later one wins)."""
    known = {}
    for some in names:
        known.update(some)
    return step(ast.parse(text.strip(), mode='eval').body, known)


def self_test():
    """Formulas that must work, and ones that must be stopped; exits 1 when either goes wrong."""
    x = np.linspace(-1, 1, 21)
    names = {'x': x, 'z': x * 2, 'abs': np.abs, 'np': np}
    wrong = []
    for text, want in (
        ('(abs(x) < 0.35) & ~(z > 0.1)', (np.abs(x) < 0.35) & ~(x * 2 > 0.1)),
        ('np.maximum(x, 0) ** 2 - 1', np.maximum(x, 0) ** 2 - 1),
        ('x[2:4]', x[2:4]),
        ('1 if 0 < 3 <= 2 else -5', -5),
    ):
        if not np.array_equal(formula(text, names), want):
            wrong.append(text)
    for text in ("__import__('os')", "np.load('a')", 'np.__dict__', "x.tofile('a')", '(lambda: 1)()', "open('a')"):
        try:
            formula(text, names)
        except ValueError:
            continue
        wrong.append('let through: ' + text)
    print('formula: ' + ('ok' if not wrong else 'WRONG ' + '; '.join(wrong)))
    return 1 if wrong else 0


if __name__ == '__main__':
    raise SystemExit(self_test())
