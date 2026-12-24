"""Check the integer lemmas in VERIFICATION.md with Z3, independent of grid size."""
from z3 import And, Bool, If, Ints, Not, Or, Solver, sat, unsat


def prove(name, assumptions, claim):
    solver = Solver()
    solver.set(timeout=10000)
    solver.add(*assumptions)
    if solver.check() != sat:
        raise AssertionError(f"{name}: inconsistent or unknown premises")
    solver.add(Not(claim))
    result = solver.check()
    if result != unsat:
        raise AssertionError((name, result, solver.model() if result == sat else solver.reason_unknown()))
    print("proved", name)


def inside(x, y, left, bottom, right, top):
    return And(left <= x, x < right, bottom <= y, y < top)


x, y, l, b, r, t, cut = Ints("x y l b r t cut")
cell = inside(x, y, l, b, r, t)
positive = [l < r, b < t]
ox, oy, width, height = Ints("ox oy width height")
prove("mask slice preserves global membership",
      positive + [ox <= l, oy <= b, r <= ox + width, t <= oy + height],
      And(cell == inside(x - ox, y - oy, l - ox, b - oy, r - ox, t - oy),
          l - ox >= 0, b - oy >= 0, r - ox <= width, t - oy <= height))
required, visited = Bool("required"), Bool("visited")
remaining = And(required, Not(visited))
prove("clearing a checked slice preserves the unvisited set",
      [Or(Not(cell), remaining)],
      And(And(remaining, Not(cell)) == And(required, Not(Or(visited, cell))),
          Not(And(visited, cell)), Or(Not(cell), required)))
prove("transpose", positive, cell == inside(y, x, b, l, t, r))
left = inside(x, y, l, b, cut, t)
right = inside(x, y, cut, b, r, t)
prove("split", positive + [l < cut, cut < r],
      And(cell == Or(left, right), Not(And(left, right))))
run = inside(x, y, l, t, r, t + 1)
prove("extend matching run", positive,
      And(inside(x, y, l, b, r, t + 1) == Or(cell, run), Not(And(cell, run))))

# For adjacent left and right rectangles, measure missing rows at each end
# relative to their common bounding box. All four deficits are nonnegative.
a0, a1, b0, b1 = Ints("a0 a1 b0 b1")
area = (cut - l) * (t - b - a0 - a1) + (r - cut) * (t - b - b0 - b1)
prove("equal-area merge has no gaps",
      positive + [l < cut, cut < r, a0 >= 0, a1 >= 0, b0 >= 0, b1 >= 0,
                  area == (r - l) * (t - b)],
      And(a0 == 0, a1 == 0, b0 == 0, b1 == 0))

dx, dy, p, q = Ints("dx dy p q")
prove("inverse anchor test", [],
      And(x - dx == p, y - dy == q) == And(x == p + dx, y == q + dy))

best, current, trial = Ints("best current trial")
accepted = Bool("accepted")
next_best = If(And(accepted, trial < best), trial, best)
prove("incumbent update", [best <= current, Or(trial > current, accepted)],
      next_best == If(trial < best, trial, best))
