# Blogs

Long-form technical posts written for publication.

These are *output*, not curriculum. Learning-track folders (`lld/`, `concurrency/`, …)
hold the study material; finished writing meant for an outside reader lives here.

## Posts

| Post | Topic | Status |
|---|---|---|
| [`yield`, all the way down](yield-and-generators-internals.md) | Generators from the iterator protocol down to CPython's `PyGenObject` internals | Draft — ready to publish |

## Planned

Same treatment as the generators post: start from the problem the feature solves,
then go down to the mechanism.

**Decorators.** A decorator is just a function that takes a function and returns a
replacement — the `@` is shorthand for `f = deco(f)`. Cover: why closures are the
enabling machinery, what `functools.wraps` is fixing (and what breaks without it),
decorators with arguments as a third layer of nesting, class-based decorators via
`__call__`, stacking order, and why `@staticmethod` / `@classmethod` are descriptors
rather than ordinary decorators.

**Properties and their three methods.** `@property` turns an attribute access into a
method call, so you can add validation without changing callers. The three pieces:

| Method | Triggered by | Underlying slot |
|---|---|---|
| `getter` | `obj.x` | `fget` |
| `setter` | `obj.x = v` | `fset` |
| `deleter` | `del obj.x` | `fdel` |

Cover: `property` as a **descriptor** (`__get__` / `__set__` / `__delete__`), which is
the real mechanism; why a plain attribute can be swapped for a property later without
breaking callers; read-only properties (getter with no setter); why properties must
live on the *class*, not the instance; and `__slots__` interaction.

**MRO — method resolution order.** Which class wins when a name exists in several
parents. Cover: `__mro__` and `type.mro()`, the C3 linearization rules and why they
exist, the diamond problem, why `super()` is not "call the parent" but "call the next
class in *this instance's* MRO", cooperative multiple inheritance, and the
`TypeError: Cannot create a consistent method resolution order` case.

```python
class A: pass
class B(A): pass
class D(A): pass
class E(B, D): pass

print([k.__name__ for k in E.__mro__])   # ['E', 'B', 'D', 'A', 'object']
```

## House rules for posts here

Conventions the first post established. Worth keeping.

**Assume no prior knowledge, and say what you assume.** State the baseline reader up
front ("writes Python comfortably, has never read CPython source, doesn't know C"),
then introduce every term past that baseline before using it.

**Every code block must run if pasted.** No `>>>` prompts — they break on paste. Each
block carries its own imports and definitions, even at the cost of repetition, with
expected output as trailing comments. Verify by extracting the blocks and executing
them; don't eyeball it:

```bash
python3 - <<'EOF'
import re, pathlib, io, contextlib
doc = pathlib.Path("yield-and-generators-internals.md").read_text()
for n, b in enumerate(re.findall(r"```python\n(.*?)```", doc, re.S), 1):
    if '>>>' in b:
        print(f"block {n}: REPL prompt — won't paste"); continue
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            exec(compile(b, f"block{n}", "exec"), {})
    except Exception as e:
        print(f"block {n} FAILS: {type(e).__name__}: {e}")
EOF
```

**Run every claim before writing it.** Numbers in the prose (object sizes, opcode
args, stack depths) are real output, not recollection. Several claims in the first
post were wrong on the first pass and only caught by measuring — say so in the post
when a result is inferred rather than sourced.

**Pin the version.** Internals drift. Note the exact interpreter tested
(`CPython 3.14.5`) and flag which details are version-specific versus stable.

**Plain words over precise-sounding ones.** The goal isn't to test the reader's
English. Keep real technical terms (`iterable`, `bytecode`, `reference counting`) and
define them; drop the fancy ones ("conflated" → "mixed up", "crux" → "key point").

**Name the thing.** No "that helper" or "the thing inside" when the type has a name —
say `list_iterator`, `PyFrameObject`, `_PyInterpreterFrame`.
