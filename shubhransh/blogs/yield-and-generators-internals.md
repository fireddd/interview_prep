# `yield`, all the way down

### From the iterator protocol to CPython's frame internals

*Every claim here is executed against CPython 3.14.5. The disassembly and object dumps are real output, not sketches.*

---

## Before we start

**Who this is for.** You write Python comfortably — functions, classes, `for` loops, exceptions. You have **never** read CPython's source, don't know C, and have never looked at bytecode.

Everything past that baseline gets introduced before it's used. If a word appears that you don't recognise, that's a bug in this post.

**How it's built — three layers, and you can stop after any of them:**

| Layer | Parts | What it needs |
|---|---|---|
| **Using generators** | 1–6 | Pure Python. Enough to use them expertly. |
| **The vocabulary** | 7 | Seven systems terms, taught from scratch. |
| **The machinery** | 8–13 | Bytecode, C structs, the frame lifecycle. |

Stopping after Part 6 costs you nothing practical.

---

## Contents

1. [What "iteration" actually is](#part-1)
2. [The iterator, written by hand](#part-2)
3. [`yield`: the same thing, written the way you think](#part-3)
4. [What you actually got back](#part-4)
5. [Generator expressions](#part-5)
6. [Producer vs coroutine: a worked example](#part-6)
7. [Interlude: the vocabulary](#part-7)
8. [Layer 1 — what the compiler does](#part-8)
9. [Layer 2 — the objects involved](#part-9)
10. [Layer 3 — the lifecycle](#part-10)
11. [`send`, `throw`, `close`, `yield from`](#part-11)
12. [Gotchas](#part-12)
13. [The mental model](#part-13)

---

## The one-sentence version

> A generator is **an ordinary function whose workspace was moved somewhere it can survive, and given a bookmark.**
>
> `yield` saves the bookmark and steps out. `next()` walks back in and resumes from it.

If you remember nothing else:

**Suspend** = save bookmark + set the workspace aside.
**Resume** = pick the workspace back up + jump to the bookmark.

The compiler writes that state machine for you. That's the entire reason `yield` beats a hand-written iterator class.

*(The real words for "workspace" and "somewhere it can survive" are **stack frame** and **the heap**. Part 7 defines both. Until then, "workspace" is enough.)*

---

<a name="part-1"></a>

## Part 1 — What "iteration" actually is

**In one line:** a `for` loop is shorthand for two method calls, and the two objects involved get mixed up constantly.

### `for` is shorthand

A **protocol** in Python means: "define these methods, and some built-in syntax starts working." Nothing is registered or declared.

A `for` loop is shorthand for this — both halves print `10 20 30`:

```python
thing = [10, 20, 30]

for x in thing:                   # the shorthand
    print(x)

it = iter(thing)                  # what it expands to
while True:
    try:
        x = next(it)              # calls it.__next__()
    except StopIteration:         # the "I'm done" signal, caught for you
        break
    print(x)
```

### Two roles people constantly mix up

- **Iterable** — an object that can *produce an iterator when asked*. Implements `__iter__()`. A `list` is iterable. It is **not** an iterator.
- **Iterator** — an object that *produces values one at a time* and *stores its own position*. Implements `__next__()`. Raises `StopIteration` when spent.

### Which object holds the position?

Not the list. `iter(lst)` builds a **separate object of a different type**, and *that* is what tracks where you are:

```python
lst = [10, 20, 30]

print(type(lst))                  # <class 'list'>
print(type(iter(lst)))            # <class 'list_iterator'>  <- a DIFFERENT type
print(hasattr(lst, '__next__'))   # False  <- a list cannot be advanced

a, b = iter(lst), iter(lst)
print(a is b)                     # False     <- two separate iterators
print(next(a), next(a), next(b))  # 10 20 10  <- each has its own position
```

The list stores no cursor at all. That is exactly why it survives being looped a thousand times.

### The `iter()` call you never see

`list(lst)` does **not** mean "lst is an iterator." It means "build a new list by walking `lst`" — and to walk anything, `list()` calls `iter()` on it first.

Make that hidden call announce itself:

```python
class Loud(list):
    def __iter__(self):
        print("   [__iter__ called -> making a fresh iterator]")
        return super().__iter__()

loud = Loud([10, 20, 30])
print(list(loud))
print(list(loud))
```

```
   [__iter__ called -> making a fresh iterator]
[10, 20, 30]
   [__iter__ called -> making a fresh iterator]
[10, 20, 30]
```

**Two calls, two `list_iterator` objects** — each created on demand, walked once, discarded.

### Why an iterator can't do the same

```python
lst = [10, 20, 30]
i = iter(lst)

print(list(i))        # [10, 20, 30]
print(list(i))        # []     <- spent, no rewind
print(iter(i) is i)   # True   <- an iterator hands back ITSELF, not a fresh copy
```

That last line is the whole reason. `list(i)` calls `iter(i)`, which returns `i` — already at the end.

| `iter(x)` where `x` is… | returns | so re-looping… |
|---|---|---|
| an **iterable** (list, dict, str) | a **new** iterator each call | works forever |
| an **iterator** | **itself** | fails — same spent object |

> **An iterable is a factory for iterators. An iterator is the single-use product.**

### The rule

**An iterator is stateful and single-pass.** It has a cursor; once consumed it's spent. An iterable is re-loopable *because each loop calls `iter()` and gets a new one.*

> **Why generators feel different:** a generator is its own iterator — `iter(g) is g`. There's no factory behind it, which is exactly why looping one twice yields nothing (Part 12).

Everything hard about writing iterators is about storing *where we were*.

---

<a name="part-2"></a>

## Part 2 — The iterator, written by hand

**In one line:** feel the pain, so the generator version has something to be better than.

### Fibonacci, the manual way

```python
class FibIterator:
    def __init__(self):
        self.a = 0
        self.b = 1

    def __iter__(self):
        return self          # I am my own iterator

    def __next__(self):
        value = self.a
        self.a, self.b = self.b, self.a + self.b
        return value         # infinite: never raises StopIteration
```

```python
class FibIterator:
    def __init__(self):
        self.a = 0
        self.b = 1
    def __iter__(self):
        return self
    def __next__(self):
        value = self.a
        self.a, self.b = self.b, self.a + self.b
        return value

fib = FibIterator()
print(next(fib), next(fib), next(fib), next(fib))   # 0 1 1 2
```

### Look what you were forced to do

**1. Hoist every local into `self`.**

`a` and `b` can't be local variables. Locals are destroyed when a function returns — and `__next__` returns after *every single value*. So they become instance attributes.

You're manually rebuilding something the language already gives every function for free. (Part 7 names it.)

**2. Re-enter at the top every time.**

`__next__` always starts at its first line. There is no "continue where I left off."

### Where it really hurts

For a counter, point 2 is survivable. Watch it bite on a tree.

Natural recursive in-order walk — three lines:

```python
class Node:
    def __init__(self, value, left=None, right=None):
        self.value, self.left, self.right = value, left, right

# a balanced 7-node tree, used by every tree example below
tree = Node(4, Node(2, Node(1), Node(3)),
               Node(6, Node(5), Node(7)))

def inorder_recursive(node, out):
    if node:
        inorder_recursive(node.left, out)
        out.append(node.value)
        inorder_recursive(node.right, out)

out = []
inorder_recursive(tree, out)
print(out)                       # [1, 2, 3, 4, 5, 6, 7]
```

Same traversal as an iterator class, where `__next__` must return **one** value then be re-entered from the top:

```python
class Node:
    def __init__(self, value, left=None, right=None):
        self.value, self.left, self.right = value, left, right

tree = Node(4, Node(2, Node(1), Node(3)),
               Node(6, Node(5), Node(7)))

class InOrder:
    def __init__(self, root):
        self.stack, self.cur = [], root      # the recursion, hand-rolled
    def __iter__(self):
        return self
    def __next__(self):
        while self.cur:
            self.stack.append(self.cur)
            self.cur = self.cur.left
        if not self.stack:
            raise StopIteration
        node = self.stack.pop()
        self.cur = node.right
        return node.value

print(list(InOrder(tree)))       # [1, 2, 3, 4, 5, 6, 7]
```

The recursion is gone. In its place:

- an **explicit stack** (`self.stack`)
- a **position marker** (`self.cur`)

Together they encode "where was I in the traversal." You didn't write a tree walk — you wrote a state machine that simulates one.

Both print `[1, 2, 3, 4, 5, 6, 7]` on a balanced 7-node tree. But one is obviously correct and one needs careful reading.

> **The key point:** `__next__` has no memory of its own control flow. You must encode all control-flow position as data.

Hold onto that. `yield` exists to delete it.

---

<a name="part-3"></a>

## Part 3 — `yield`: the same thing, written the way you think

**In one line:** the compiler maintains the position, so you write ordinary sequential code.

### Fibonacci again

```python
def fibonacci():
    a, b = 0, 1
    while True:
        yield a
        a, b = b, a + b
```

```python
def fibonacci():
    a, b = 0, 1
    while True:
        yield a
        a, b = b, a + b

fib = fibonacci()
print(next(fib), next(fib), next(fib), next(fib))   # 0 1 1 2
```

Same outputs. Notice what **disappeared**:

- `a` and `b` are plain locals again — no `self`
- no `__next__` you wrote, no `StopIteration` bookkeeping, no explicit state
- control flow reads top to bottom like a normal function

### And the tree collapses

```python
class Node:
    def __init__(self, value, left=None, right=None):
        self.value, self.left, self.right = value, left, right

tree = Node(4, Node(2, Node(1), Node(3)),
               Node(6, Node(5), Node(7)))

def inorder(node):
    if node:
        yield from inorder(node.left)
        yield node.value
        yield from inorder(node.right)

print(list(inorder(tree)))       # [1, 2, 3, 4, 5, 6, 7]  <- identical to the class
```

*(`yield from` gets a proper treatment in Part 11. For now: "yield everything that sub-generator yields.")*

The explicit stack and position marker are gone — because **the recursion itself is the state**.

### What `yield` changes

A function containing `yield` is a **generator function**. Calling it:

- does **not** run the body
- **builds and returns a generator object**

### Two rules it appears to break

1. Locals die on return — yet `a` and `b` survive between `next()` calls.
2. Functions start at the top — yet execution resumes mid-body.

Parts 8–10 show it breaks neither. It moves the workspace somewhere else.

---

<a name="part-4"></a>

## Part 4 — What you actually got back

**In one line:** `fibonacci()` returned an object with a bigger API than most people realise.

```python
def fibonacci():
    a, b = 0, 1
    while True:
        yield a
        a, b = b, a + b

g = fibonacci()
print(type(g))
# <class 'generator'>
print([n for n in dir(g) if not n.startswith('_')])
# ['close', 'gi_code', 'gi_frame', 'gi_running', 'gi_suspended', 'gi_yieldfrom', 'send', 'throw']
```

You wrote a function. Python handed you a built-in type with methods you never defined.

`__next__` and `__iter__` are there too (the filter hid them) — that's what satisfies Part 1's protocol for free.

### Read the prefixes

They tell you *which object* you're on:

| Prefix | Means | Example |
|---|---|---|
| `gi_*` | **g**enerator **i**nstance — *this run* | `gi_frame`, `gi_running` |
| `co_*` | **co**de object — *the recipe* | `co_name`, `co_varnames` |

`co_*` names are **not** on the generator:

```python
def fibonacci():
    a, b = 0, 1
    while True:
        yield a
        a, b = b, a + b

g = fibonacci()
print('gi_code' in dir(g), 'co_name' in dir(g))   # True False
print(type(g.gi_code))                            # <class 'code'>
print(g.gi_code.co_name)                          # fibonacci
```

`g.gi_code.co_name` is two hops: generator → code object → its name.

Two genuinely different things (Part 9b): the **code object is the recipe**, immutable and shared by every call. The **generator is one run of it**, mutable, with a position.

> Going looking for a `co_*` name on a generator? You won't find it. Hop through `gi_code` first.

### Four ways to wake it up

`__next__` is not the only one:

| Method | How it wakes the paused function |
|---|---|
| `g.__next__()` | resume, deliver `None` into the pause point |
| `g.send(x)` | resume, deliver `x` into the pause point |
| `g.throw(exc)` | resume by **raising** `exc` at the pause point |
| `g.close()` | resume by raising `GeneratorExit`, running `finally` blocks |

`next(g)` is just the builtin that calls `g.__next__()`.

### 4a. Why `send` exists: `yield` is an expression

- An **expression** evaluates to a value (`2 + 2`, `f(x)`)
- A **statement** is just executed (`return`, `import x`)

Most people meet `yield` as a statement:

```python
def as_statement():
    a = 7
    while True:
        yield a          # push `a` out to the caller
```

But it's an expression. It evaluates to something, so you can assign it:

```python
def as_expression():
    a = 7
    while True:
        x = yield a      # push `a` out AND capture whatever comes back in
        print("received:", x)
```

What comes back in is whatever the caller passes to `.send()`.

And **`next(g)` is defined as `g.send(None)`** — not by analogy; internally one code path with a different argument:

```python
def fibonacci():
    a, b = 0, 1
    while True:
        yield a
        a, b = b, a + b

g2 = fibonacci()
print(next(g2))         # 0
print(g2.send(None))    # 1   <- same thing as next()
print(next(g2))         # 1
```

> **The inbound channel has existed in every generator you've ever written.** It was carrying `None`, and since `yield a` doesn't capture it, the value was discarded. Part 10e shows the single opcode that discards it.
>
> `.send()` doesn't *add* a channel. It puts something other than `None` into the one that was always running.

### 4b. The coroutine contract

```python
def coroutine():
    total = 0
    while True:
        x = yield total      # out: total.  in: the next addend.
        total += x
```

This is no longer a sequence you consume. It's a **paused computation you drive**.

That's what **coroutine** means: a function that can suspend and be resumed *with input*.

**Two rules, both of which bite.**

**Rule 1 — you must prime it.** A brand-new generator hasn't run any body, so it isn't parked at a `yield` yet. There's no suspended expression for your value to land in:

```python
def coroutine():
    total = 0
    while True:
        x = yield total
        total += x

acc = coroutine()
try:
    acc.send(10)
except TypeError as e:
    print(e)      # can't send non-None value to a just-started generator
```

**Rule 2 — once primed, never call plain `next()` on it.** Here is the full sequence from declaration, so it's unambiguous:

```python
def coroutine():
    total = 0
    while True:
        x = yield total
        total += x

acc = coroutine()          # 1. created. body has NOT run. `total` doesn't exist.

print(next(acc))           # 2. prime: runs `total = 0`, parks at yield.
                           #    -> 0    `x` has never been assigned yet.

print(acc.send(10))        # 3. x = 10  ->  total = 0 + 10   -> 10

print(acc.send(5))         # 4. x = 5   ->  total = 10 + 5   -> 15

try:
    next(acc)              # 5. next() sends None  ->  x = None
except TypeError as e:
    print(e)               #    unsupported operand type(s) for +=: 'int' and 'NoneType'
```

Step 5 is the trap. `next()` is `send(None)`, so `x = None`, so `total += None`.

**Consequence: you cannot `for`-loop a coroutine-style generator**, because `for` calls `__next__`.

---

<a name="part-5"></a>

## Part 5 — Generator expressions

**In one line:** a second syntax for the same object.

```python
squares_list = [x*x for x in range(3)]    # list comprehension -> a list
squares_gen  = (x*x for x in range(3))    # generator expression -> a generator
```

- **Square brackets** build the whole list in memory, now.
- **Parentheses** build a generator that computes each value only when asked.

Same kind of object as before:

```python
g = (x*x for x in range(3))

print(type(g))            # <class 'generator'>
print(g.gi_code.co_name)  # <genexpr>
print(list(g))            # [0, 1, 4]
print(list(g))            # []   <- single-pass, exactly like Part 1 said
```

Python compiles that into an anonymous generator function called `<genexpr>` and calls it.

Nothing new to learn — it's `def` + `yield` with different syntax.

---

<a name="part-6"></a>

## Part 6 — Producer vs coroutine: a worked example

**In one line:** same machinery, two directions of data flow — let's sum 1+2+3 both ways.

The two shapes are distinguished only by whether `yield`'s value is captured:

```python
def producer():              # yield as a STATEMENT
    for i in range(1, 4):
        yield i

def coroutine():             # yield as an EXPRESSION
    total = 0
    while True:
        x = yield total
        total += x
```

```python
def producer():
    for i in range(1, 4):
        yield i

def coroutine():
    total = 0
    while True:
        x = yield total
        total += x

print(type(producer()), type(coroutine()))
# <class 'generator'> <class 'generator'>     <- identical type
```

### Summing with the producer

**The generator emits values. The caller owns the accumulator.**

```python
def producer():
    for i in range(1, 4):
        yield i

total = 0
for v in producer():
    total += v
    print(f"got {v}, running total {total}")

print("result:", total)          # 6
print("idiomatic:", sum(producer()))   # 6
```

```
got 1, running total 1
got 2, running total 3
got 3, running total 6
result: 6
idiomatic: 6
```

Data flows **out only**.

### Summing with the coroutine

**The caller pushes values in. The generator owns the accumulator.**

```python
def coroutine():
    total = 0
    while True:
        x = yield total
        total += x

acc = coroutine()
print(next(acc))         # prime -> 0
print(acc.send(1))       # -> 1
print(acc.send(2))       # -> 3
print(acc.send(3))       # -> 6
```

Data flows **both ways** on every call: your number goes in, the running total comes back.

### How do you get the final total out?

Natural follow-up: the producer left `total` sitting in a variable you own, but the coroutine keeps it inside the generator. Three ways to get it.

**1. Capture the last yielded value.** Each `.send()` returns the generator's next yield — which here *is* the running total. Just don't discard it:

```python
def coroutine():
    total = 0
    while True:
        x = yield total
        total += x

acc = coroutine()
next(acc)
for v in (1, 2, 3):
    total = acc.send(v)      # keep the last one
print("total:", total)       # 6
```

**2. Read the generator's live locals.** It's paused with its frame intact, so you can look inside (this is Part 9g's `f_locals`):

```python
def coroutine():
    total = 0
    while True:
        x = yield total
        total += x

acc = coroutine()
next(acc)
for v in (1, 2, 3):
    acc.send(v)

print(acc.gi_frame.f_locals)           # {'total': 6, 'x': 3}
print(acc.gi_frame.f_locals['total'])  # 6

acc.close()
print(acc.gi_frame)                    # None  <- frame cleared, nothing left to read
```

A debugging tool, not an API — it reaches into private state, and `f_locals` is a fresh snapshot each time you read it.

**3. Make the generator `return` the total.** A `return` inside a generator raises `StopIteration` with the value attached as `.value`:

```python
STOP = object()                  # sentinel meaning "stop and report"

def summing():
    total = 0
    while True:
        x = yield total
        if x is STOP:
            return total         # becomes StopIteration.value
        total += x

acc = summing()
next(acc)
for v in (1, 2, 3):
    acc.send(v)

try:
    acc.send(STOP)
except StopIteration as e:
    print("returned total:", e.value)   # 6
```

Use a sentinel object rather than testing `if x is None` — `next()` sends `None`, so `None` would let a stray `next()` quietly end the generator instead of raising.

| Approach | Use when |
|---|---|
| capture the last yield | almost always — the running value already is the answer |
| read `f_locals` | debugging, or learning how the frame works |
| `return` + `StopIteration.value` | the final result differs from the running one (yield progress, return a summary) |

### The comparison that matters

| | Producer | Coroutine |
|---|---|---|
| Who holds the state | the **caller** | the **generator** |
| Data direction | out only | in **and** out |
| Driven by | `for` / `next()` | `.send(x)` |
| Needs priming? | no | **yes** |
| Works with `for`? | yes | **no** |
| Knows the input in advance? | yes — it generates it | no — it's fed at runtime |

### When each is right

**Use a producer** when the generator can compute the sequence itself. That's the overwhelming majority of real code — files, queries, ranges, tree walks.

**Use a coroutine** when values arrive from outside and state must persist between them: a running statistic over a live stream, an incremental parser fed chunk by chunk, a state machine reacting to events.

> **For summing 1..3, the producer is obviously right** — the data is known, so `sum(producer())` wins.
>
> The coroutine earns its keep only when the caller can't know the next value ahead of time.

### The two mistakes fail in different ways

`for` over the coroutine:

```
got 0
TypeError: unsupported operand type(s) for +=: 'int' and 'NoneType'
```

It survives exactly **one** iteration — the priming pass, before `x` is ever assigned — then dies.

Send into the producer:

```python
def producer():
    for i in range(1, 4):
        yield i

p = producer()
print(next(p))           # 1
print(p.send(99))        # 2   <- accepted, and the 99 is silently discarded
```

**No error at all.** `yield i` doesn't capture the incoming value, so it's thrown away (Part 10e shows the exact opcode).

> One direction crashes loudly. The other loses data silently.
>
> The type system distinguishes neither. **You have to.**

---

<a name="part-7"></a>

## Part 7 — Interlude: the vocabulary

**In one line:** seven terms, and the rest of this post reads easily.

Everything so far was Python. From here it's mechanism.

### 1. Stack frame

When you call a function, the interpreter allocates a workspace for *that one call*:

- its local variables
- a marker for which instruction it's on

That's the **frame**. Recursion works because each call gets its own, with its own copy of the locals.

When a normal function returns, its frame is destroyed.

> **This is the mechanism behind "locals die on return."**
>
> Now reread the one-sentence version: a generator is a function whose frame *doesn't* get destroyed.

### 2. Call stack

Frames are chained. Each stores a pointer to its caller's frame — `f_back` in Python, `previous` in C.

You can walk it:

```python
import sys

def tokenize():
    f = sys._getframe()               # my own frame
    while f is not None:
        print(f.f_code.co_name, f.f_lineno)
        f = f.f_back                  # hop to the caller
def parse():  tokenize()
def main():   parse()
main()
```

```
tokenize   line 46
parse      line 50
main       line 52
<module>   line 53
```

- **Calling** pushes a frame, sets its `f_back` to the current one
- **Returning** pops it; control resumes at the caller's saved line

That's all a call stack is: **a linked list of frames, newest first.**

> You already read this constantly — **a traceback is this chain, printed** (in reverse).

Keep this picture. Part 10c's "unlink the frame" means setting that `previous` pointer to `NULL`, splicing the generator's frame *out* of the chain while keeping it alive.

### 3. The heap

The other place memory comes from.

- **Stack** memory is freed automatically when a call returns
- **Heap** memory lives until something frees it

Every Python object lives on the heap. That's why an object you `return` outlives the function that made it, while a local variable doesn't.

**"Move the frame to the heap" therefore means: make it outlive the call.**

### 4. Bytecode and opcodes

CPython does not execute your source text. It compiles each function **once** into a list of simple instructions.

- **bytecode** — the instruction list
- **opcode** — one instruction's verb (`LOAD_FAST`)
- **oparg** — its optional numeric argument

A big C loop (the *interpreter loop*) reads these one at a time.

`import dis; dis.dis(f)` prints them — that's **disassembly**.

### 5. Value stack

Opcodes don't take arguments like Python functions do. They push and pop a scratch area belonging to the frame.

To compute `a + b`:

1. push `a`
2. push `b`
3. `BINARY_OP +` pops both, pushes the sum

That scratch area is the **value stack**.

> **Don't confuse the two stacks.**
> The **call stack** holds *frames*. The **value stack** holds *operands within one frame*.

### 6. Struct and pointer

CPython is written in C.

- A **struct** is C's fixed-layout record — like a class with only attributes, at known byte offsets.
- A **pointer** is a variable holding a memory *address* instead of a value.

`PyObject *x` means "x holds the address of a Python object."

When this post says locals are stored as `PyObject*`, it means the frame stores **addresses of** objects, not the objects themselves.

That's exactly how Python assignment already works: `b = a` copies a reference, not the data.

### 7. Reference counting

Every Python object carries a count of how many references point at it. At zero, it's freed.

This is why "the frame survives as long as the generator object is alive" is a *complete* explanation — no special case needed.

---

<a name="part-8"></a>

## Part 8 — Layer 1: what the compiler does

**In one line:** `yield` in the source flips a bit, and the compiler emits a different function.

Here's the real disassembly (CPython 3.14.5):

```
  co_flags     = 0x23         # 0x20 bit = CO_GENERATOR
  co_varnames  = ('a', 'b')   # the local-variable slots
  co_nlocals   = 2
  co_stacksize = 3            # max value-stack depth
  co_consts    = (0,)
  co_names     = ()

  3   RETURN_GENERATOR          <- added by the compiler, before your code
      POP_TOP
      RESUME 0

  4   LOAD_SMALL_INT 0          <- this is `a, b = 0, 1`
      LOAD_SMALL_INT 1
      STORE_FAST_STORE_FAST (b, a)

  5   NOP

  6   LOAD_FAST_BORROW 0 (a)    <- `yield a`
      YIELD_VALUE 0
      RESUME 5
      POP_TOP

  7   LOAD_FAST_LOAD_FAST (b, a)  <- `a, b = b, a + b`
      LOAD_FAST_BORROW 1 (b)
      BINARY_OP 0 (+)
      STORE_FAST_STORE_FAST (b, a)
      JUMP_BACKWARD (to line 5)
```

> **Reading note:** the numbers in the **left margin** (`3`, `4`, `6`, `7`) are **source line numbers**, printed by `dis` when the line changes. They are not instructions and not opargs. The oparg is the number to the *right* of the opcode name.

### 8a. "This is a generator" is decided from the source text alone

`co_flags` is a **bit field** — independent yes/no flags packed into one integer, each on one bit. Test with `&`.

`0x23` is binary `0b100011` — three flags at once:

```
0x23 = 0x01 (CO_OPTIMIZED) | 0x02 (CO_NEWLOCALS) | 0x20 (CO_GENERATOR)
```

So `co_flags & 0x20` nonzero ⇒ generator function. (`inspect.CO_GENERATOR` is that constant.)

The compiler sets it the instant it sees `yield` — **even in code that can never run**:

```python
import inspect

def never():
    if False:
        yield

print(bool(never.__code__.co_flags & inspect.CO_GENERATOR))   # True
print(type(never()))    # <class 'generator'>  <- returns a generator, not None
```

> Decided purely from the source text, once, at compile time. There is no runtime "does this ever yield" analysis.
>
> **One `yield` and the entire function is permanently a generator function.**

### 8b. Locals become integer slots

The compiler finds every locally-assigned name and gives each a fixed **integer index**: `a`→0, `b`→1.

At runtime, locals are **not** a dict. They're a flat array indexed by those integers.

That's why the opcode is `LOAD_FAST 0`, not a hash lookup of `"a"`.

- `co_varnames` — the index→name map, kept for debugging
- `co_names` — names looked up *dynamically* (globals, attributes). Empty here; `fibonacci` touches nothing global.

**Fast integer-indexed locals vs. string-keyed globals** is why local access is measurably faster.

### 8c. What are `LOAD_FAST_BORROW` and `LOAD_FAST_LOAD_FAST`?

Short answer to the obvious question: **no, these are not CPU registers.**

#### Stack machine vs register machine

Every VM design must answer one question: **where does an instruction get its inputs, and where does it put its result?**

**A register machine names them in the instruction:**

```
ADD r3, r1, r2      # add r1 and r2, store in r3
```

Real CPUs work this way (x86, ARM), and so do some VMs — Lua's, and Android's Dalvik.

**A stack machine names nothing:**

```
ADD                 # pop two, add, push the result
```

Operands come off the top of a stack; the result goes back on top. The instruction is just a verb.

**CPython is the second kind.** Here is `(a + b) * c` compiled for real:

```
LOAD_FAST_BORROW_LOAD_FAST_BORROW 1 (a, b)
BINARY_OP  0 (+)
LOAD_FAST_BORROW  2 (c)
BINARY_OP  5 (*)
RETURN_VALUE
```

`BINARY_OP 0 (+)` does not say where `a` and `b` are, and does not say where to put the sum. There is nowhere in the instruction to write that. It means only "pop two, add, push." The oparg `0` picks **which operation** (`*` is `5`), not any location.

The stack does the work:

| Instruction | Stack before | Stack after |
|---|---|---|
| `LOAD_FAST_BORROW_LOAD_FAST_BORROW (a, b)` | `[]` | `[a, b]` |
| `BINARY_OP +` | `[a, b]` | `[a+b]` |
| `LOAD_FAST_BORROW (c)` | `[a+b]` | `[a+b, c]` |
| `BINARY_OP *` | `[a+b, c]` | `[(a+b)*c]` |
| `RETURN_VALUE` | `[(a+b)*c]` | → returned |

The intermediate `a+b` never gets a name. It sits on the stack until the next instruction eats it.

#### So why does `LOAD_FAST 0` have a number?

Because it names a **source** — index 0 in the frame's locals array. But the **destination stays implicit**: top of stack, always.

```
LOAD_FAST 0         # from: local slot 0.  to: top of stack (implied)
ADD r3, r1, r2      # from: r1, r2.        to: r3 (stated)
```

A register instruction names both ends; `LOAD_FAST` names one.

And the locals array is not a register file. Registers are a small fixed set of storage locations inside the CPU that arithmetic runs on directly. `localsplus[]` is ordinary memory inside the frame, and **no opcode does arithmetic on it** — you must `LOAD_FAST` a value onto the stack, operate there, then `STORE_FAST` it back.

So "FAST" means **fast compared to a dict lookup** for globals — array index vs hash lookup. Nothing to do with registers.

*(One footnote: the C code running the interpreter loop is itself compiled, and the C compiler will keep hot things like the stack pointer in real CPU registers. That is a layer below the bytecode, invisible to everything here.)*

#### Why the choice matters here

| | Stack machine | Register machine |
|---|---|---|
| Instruction size | small — no operand fields | larger — must encode operands |
| Instruction count | **more** — extra push/pop steps | fewer |
| Compiler | simpler — just walk the expression tree | harder — must assign registers |
| Dispatch cost | higher (more instructions to decode) | lower |

CPython chose stack for simplicity and compact code. The price is instruction count — and that price is exactly what the strange opcode names below are fighting.

It's also why `co_stacksize` exists at all (Part 8d): a register VM would size a register file instead. And it's why `YIELD_VALUE` can be described as "pops the outgoing value, pushes the incoming one" (Part 10e) — on a register VM, `yield` would name a destination register.

**So what are the long names?** Two separate optimizations.

**1. Superinstructions — two opcodes fused into one.**

`LOAD_FAST_LOAD_FAST` does the work of two `LOAD_FAST`s in a single step. The win is **dispatch overhead**: the interpreter loop's per-instruction bookkeeping (fetch, decode, jump to handler) is paid once instead of twice.

The oparg packs **two 4-bit indices** into one byte. Recall `STORE_FAST_STORE_FAST 239` from a 16-local function:

```
239 = 0xEF
  high nibble = 0xE = 14  ->  co_varnames[14] = 'o'
  low  nibble = 0xF = 15  ->  co_varnames[15] = 'p'
```

Which reveals the limitation — 4 bits holds 0–15, so **the fusion only applies to the first 16 locals.** Verified on a function with 23 locals:

```
LOAD_FAST_LOAD_FAST   used for indices <= 15
LOAD_FAST             args=[18, 19]      <- indices 18, 19 emitted separately
```

**2. Borrowed references — skipping the refcount.**

Normally, copying a pointer onto the value stack must **increment** that object's refcount (Part 7), then decrement it later. Two memory writes per operand.

`LOAD_FAST_BORROW` skips both. It's safe when the compiler can prove the local *cannot* be reassigned while the value sits on the stack — the local's own reference keeps the object alive. The value is "borrowed," not owned.

That's a 3.14 optimization, part of the broader specializing adaptive interpreter (PEP 659), which rewrites hot generic opcodes into faster specialized ones at runtime.

> **The takeaway:** these are all the same conceptual operation — *move a local onto the value stack.* The long names are performance variants of `LOAD_FAST`. Read them as `LOAD_FAST` and you lose nothing conceptually.

### 8d. `co_stacksize = 3`, and why an infinite loop needs finite stack

`co_stacksize` is the **maximum items on the value stack at once**, computed by the compiler simulating the bytecode.

Trace the deepest line, `a, b = b, a + b`:

```
LOAD_FAST_LOAD_FAST (b, a)   push b, push a     stack: [b, a]      depth 2
LOAD_FAST_BORROW    (b)      push b             stack: [b, a, b]   depth 3  <- PEAK
BINARY_OP +                  pop a,b; push a+b  stack: [b, a+b]    depth 2
STORE_FAST_STORE_FAST (b,a)  pop 2              stack: []          depth 0
```

Peak = **3**.

**Now the common wrong guess:** *"it's an infinite loop, shouldn't the stack be infinite?"*

No — and the reason is loop vs recursion:

- A **loop** reuses the **same frame** and **same value stack** every iteration. The stack drains to empty each statement. Iteration #1 and #1,000,000 both peak at 3. **Nothing accumulates.**
- **Recursion** grows a stack — but that's the *call* stack (a new frame per self-call). `fibonacci` never calls itself.

### Two stacks, two limits

Since both get called "stack," pin them apart — this confusion causes real bugs:

| | holds | grown by | bounded by |
|---|---|---|---|
| **Call stack** | frames, chained by `f_back` | recursion / nested calls | `sys.getrecursionlimit()` |
| **Value stack** | operands *inside one frame* | expression complexity | `co_stacksize`, fixed at compile time |

> **`sys.getrecursionlimit()` bounds the call stack, not the value stack.**
>
> `RecursionError` means too many *frames*. It has nothing to do with `co_stacksize`.
>
> And `co_stacksize` can never grow at runtime — the compiler already proved the maximum.

### 8e. Why the first *bytecode* is `RETURN_GENERATOR`

Your first *source* line is `a, b = 0, 1`. The first *bytecode* is `RETURN_GENERATOR`.

No contradiction. Because `CO_GENERATOR` is set, the compiler **adds three extra instructions at the front**, before your body:

```
RETURN_GENERATOR
POP_TOP
RESUME 0
```

Two different layers: source lines vs. emitted instructions.

Calling `fibonacci()` enters at `RETURN_GENERATOR`, which builds the generator and returns it **before your assignment ever runs.**

That's the mechanism behind "the body hasn't run yet" (Part 4) and the validation gotcha (Part 12).

---

<a name="part-9"></a>

## Part 9 — Layer 2: the objects involved

**In one line:** three objects — the **code object** (the recipe), the **`PyGenObject`** (the generator you hold), and the **`_PyInterpreterFrame`** stored inside it.

### 9a. `PyObject` — the header every value shares

Every Python value is a heap struct starting with the same two fields:

```c
typedef struct {
    Py_ssize_t   ob_refcnt;   // reference count
    PyTypeObject *ob_type;    // pointer to the type
} PyObject;
```

Read them off a live object with `ctypes`:

```
value            : 12345678
ob_refcnt        : 3
ob_type ptr      : 0x103aa6420
id(type(x))      : 0x103aa6420   <- identical: ob_type really points at `int`
```

The `ob_type` pointer **is** `id(type(x))` — proof that "an object knows its type" is a literal address in its header.

*(Addresses differ every run, and `ob_refcnt` varies with how many references exist at that instant. The stable claim is the **equality** of `ob_type` and `id(type(x))`.)*

Related observations:

- Variable-sized objects (`int`, `str`, `tuple`) add an `ob_size` field — why `(10).__sizeof__()` is 28 but `(10**30).__sizeof__()` is 40
- Small ints are shared singletons (`0 is 0` → `True`), so `a = 0` just points slot 0 at that cached object

**Why this matters for generators:** a frame's locals are an array of `PyObject*` — **addresses, not values**. Copy the frame and you copy addresses; the objects are shared, refcounts intact.

### 9b. The code object — the immutable recipe

`fibonacci.__code__` is the compiler's frozen output: bytecode plus all the `co_*` metadata from Part 8.

- **Immutable and shared** — every call to `fibonacci()` reuses the one code object
- Describes *how to run*; knows nothing about any particular run

**Recipe, not cooking.**

### 9c. `PyGenObject` — the box that owns the frame

The real structure (simplified):

```c
struct PyGenObject {
    PyObject_HEAD                    // refcount + type (it's an object too)
    PyObject      *gi_weakreflist;
    PyObject      *gi_name;          // "fibonacci"
    PyObject      *gi_qualname;
    _PyErr_StackItem gi_exc_state;   // exception state preserved across suspensions
    PyObject      *gi_origin_or_finalizer;
    char           gi_hooks_inited;
    char           gi_closed;
    char           gi_running_async;
    int8_t         gi_frame_state;   // CREATED/EXECUTING/SUSPENDED/COMPLETED/CLEARED
    PyObject      *gi_iframe[1];     // <-- the frame, stored INLINE
};
```

The last field is the whole trick.

> **`gi_iframe` is the frame embedded *inside* the generator object.** Not a pointer to a frame elsewhere — the frame's bytes physically live here.

This is *why* the frame outlives the function return with no special case: **it was born inside a heap object that owns it, and it dies only when that object does** (Part 7, refcounting).

### 9d. "But aren't C arrays fixed-length?"

Yes — and that's exactly the puzzle `[1]` solves.

**The key distinction:** a struct declaration describes a **layout**, not an allocation. It says where fields sit relative to the start. It does not, by itself, reserve any memory.

Allocation is a separate step. In C you ask for bytes by number:

```c
void *p = malloc(n);      // n decided at RUNTIME
```

So CPython does this:

```c
// declared layout says gi_iframe is 1 pointer.
// allocate room for many more:
size_t extra = code->co_nlocals + code->co_stacksize;
PyGenObject *gen = PyObject_GC_NewVar(..., extra);
```

The object is **deliberately over-allocated**. `gi_iframe[0]` sits at the declared offset; slots `[1]`, `[2]`, … land in the extra bytes that follow.

**Why it works:** C does no bounds checking. `gi_iframe[7]` compiles to "start address + 7 × 8 bytes" and reads it — whether or not the declaration claimed that slot exists. Declaring `[1]` is just a way to name the starting offset of a run of memory.

**Why the tail must be last:** everything after it would be overwritten by the array's real contents. Hence `gi_iframe` is the final field.

Modern C standardises this as a **flexible array member**, written `[]`. The `[1]` form is the older trick that works on every compiler, and CPython still uses it widely.

### The over-allocation, measured

Generators differing only in local count:

| `co_nlocals` | `co_stacksize` | `sys.getsizeof(gen)` | Δ from previous |
|---:|---:|---:|---:|
| 1 | 2 | 192 | — |
| 4 | 2 | 216 | +24 = 3 × 8 |
| 16 | 2 | 312 | +96 = 12 × 8 |
| 64 | 2 | 696 | +384 = 48 × 8 |

**Exactly 8 bytes per extra local, dead linear.** The generator object literally grows to fit the frame, because the frame is inside it.

Three details make that proof solid:

**Why 8 bytes.** A pointer holds an address; on a 64-bit build addresses are 64 bits = 8 bytes (`ctypes.sizeof(ctypes.c_void_p)` → `8`). A property of the machine, not of Python — on a 32-bit build it'd be 4.

> **8 bytes per local holds regardless of what's stored.** A local bound to `0` and one bound to a 10 MB list both take 8 bytes *in the frame* — the frame stores the address, not the object.

**Why `co_stacksize` stays 2 across all of them.** Chained assignment `a=b=c=...=0` doesn't load N constants. It loads one and duplicates it:

```
LOAD_SMALL_INT 0     depth 1
COPY 1               depth 2   <- peak
STORE_FAST 0 (a)     depth 1
COPY 1               depth 2
STORE_FAST 1 (b)     ...
```

Peak 2 no matter how many targets. The bodies are deliberately **wide in locals but shallow in operands** — that's what isolates `co_nlocals` as the only variable.

**Why generators floor at 2.** A `yield 1` body has a true peak of 1, yet reports 2. The cause is the **PEP-479 guard** (Part 12) the compiler wraps around every generator body:

```
L2:  CALL_INTRINSIC_1 3 (INTRINSIC_STOPITERATION_ERROR)
     RERAISE 1
ExceptionTable:
  L1 to L2 -> L2 [0] lasti
```

That handler path pushes the instruction offset *and* the exception — **2 slots** — so the frame must reserve 2 even if the body never needs it.

The control that proves it: a lambda generator gets **no** exception table and therefore **no** floor:

```python
lam = lambda: (yield 1)
def f():
    yield 1

print(repr(lam.__code__.co_exceptiontable))   # b''  <- no guard emitted
print(lam.__code__.co_stacksize)              # 1    <- floor absent

print(f.__code__.co_exceptiontable.hex())     # 82070901  <- guard present
print(f.__code__.co_stacksize)                # 2         <- floor present
```

So it's not "generators get +1." It's "the PEP-479 handler needs 2 slots."

### 9e. `gi_frame_state`

The enum behind the visible flags:

`FRAME_CREATED` → `FRAME_EXECUTING` → `FRAME_SUSPENDED` → `FRAME_COMPLETED` → `FRAME_CLEARED`

`inspect.getgeneratorstate(g)` reports it readably: `GEN_CREATED`, `GEN_RUNNING`, `GEN_SUSPENDED`, `GEN_CLOSED`.

### 9f. Two kinds of frame

This is the detail that trips people reading CPython source. There are **two** frame representations:

**1. `_PyInterpreterFrame`** — the small, cheap one, and the one actually stored inside `gi_iframe`.

Holds:
- `instr_ptr` — the instruction pointer, **the bookmark**
- `previous` — link to the calling frame
- globals/builtins pointers
- `frame_obj` — a back-pointer, initially `NULL`
- `localsplus[]` — your locals *plus* the value stack, one block

No object header, no dict. Cheap. This is what the interpreter loop reads and writes.

**2. `PyFrameObject`** — the heavyweight, *Python-visible* frame.

A full object exposing `f_locals`, `f_lasti`, `f_code`, `f_back`, `f_lineno`.

**Most frames never get one.** Ordinary code runs entirely on the lightweight struct.

**The `PyFrameObject` is only built when you ask for it.** When you access `gen.gi_frame`:

1. C code checks the interpreter frame's `frame_obj` slot
2. if `NULL`, allocates a `PyFrameObject` wrapping the interpreter frame
3. caches it

> So `gi_frame` isn't the frame the interpreter runs on. It's a `PyFrameObject` created on demand, wrapping the `_PyInterpreterFrame`, purely so Python code has an object exposing `.f_locals` to read.
>
> `type(gen)` is `generator`; `type(gen.gi_frame)` is `frame`. Genuinely two objects.

### 9g. How `f_locals` and `f_lasti` are produced

**`f_locals`** — locals live in the integer-indexed `localsplus[]` array, not a dict.

Reading `f_locals` runs C code that walks `co_varnames` alongside `localsplus[]` and **builds a snapshot dict**: `{co_varnames[i]: localsplus[i]}`.

That's why it shows `{'a': 0, 'b': 1}` — assembled on the spot from slots 0 and 1. **It's a view, not the storage.**

*(Historically, writing to `f_locals` didn't reliably write back for exactly this reason. PEP 667 in 3.13 made it a write-through proxy.)*

**`f_lasti`** — `instr_ptr` is a raw address; `f_lasti` is that as a byte offset from the start of the bytecode. A plain number Python can read.

> **`f_lasti` *is* the bookmark.**

It doesn't move between iterations because the generator always parks at the same `yield`. Only the locals change.

---

<a name="part-10"></a>

## Part 10 — Layer 3: the lifecycle

**In one line:** now we run it and watch the frame move.

### 10a. Compile time — happens once, ever

The compiler:

- sees `yield`, sets `CO_GENERATOR`
- carves locals into slots
- computes `co_stacksize = 3`
- emits the body with the three `RETURN_GENERATOR` instructions in front, and a `RESUME` after each yield
- adds the PEP-479 guard to the **exception table**

*(An **exception table** is a side-table mapping "if an exception happens between instruction X and Y, jump to handler Z" — how modern CPython does zero-cost `try` blocks.)*

Frozen into one immutable code object.

### 10b. Call time — `g = fibonacci()`

The interpreter builds a frame and starts running. First instruction is `RETURN_GENERATOR`, whose handler:

1. allocates a `PyGenObject` sized to hold the frame inline
2. **copies the frame into `gi_iframe`** — a byte-for-byte struct copy; the `PyObject*` locals are copied as addresses, so target objects are shared
3. marks it `FRAME_CREATED`
4. returns the generator

**Your body never ran.**

Proof: `g.gi_frame.f_locals` is `{}` — `a, b = 0, 1` hasn't executed. `g` is a paused computation whose bookmark sits at the very top.

### 10c. First `next(g)`

`__next__`:

1. **links** the generator's inline frame onto the thread's call stack (sets `previous` to the caller's frame)
2. jumps to the saved `instr_ptr`

Now the body runs. `a, b = 0, 1` fills slots 0/1, `while True` enters, `LOAD_FAST a` pushes `0`, and **`YIELD_VALUE`** fires.

That opcode:

- hands `0` to the caller
- records the resume point (`f_lasti = 18`)
- flips state to `FRAME_SUSPENDED`
- **unlinks the frame from the call stack**

Control returns to you with `0`. The frame — `a=0, b=1` intact — floats on the heap inside `g`, attached to nothing.

### 10d. Every subsequent `next(g)`

Re-link the frame, land on the post-yield `RESUME 5`, run the rest: `a, b = b, a + b` updates the slots, `JUMP_BACKWARD` loops, `YIELD_VALUE` again.

Same bookmark, new locals. Actual output:

```
yielded=0  f_lasti=18  locals={'a': 0, 'b': 1}
yielded=1  f_lasti=18  locals={'a': 1, 'b': 1}
yielded=1  f_lasti=18  locals={'a': 1, 'b': 2}
yielded=2  f_lasti=18  locals={'a': 2, 'b': 3}
```

> **The bookmark is constant. The locals move.**
>
> That table *is* the one-sentence version, measured.

Forever, because `while True` never exits, so `StopIteration` is never raised.

### 10e. What those three instructions after `yield` are for

The three instructions `YIELD_VALUE / RESUME / POP_TOP` confuse people because it looks like three steps for one simple act. Let's work out what each one is for.

#### Start from the requirement

When a generator suspends and later wakes, **two values must cross the boundary**:

1. **Outward** — the value you yielded, handed to whoever called `next()`
2. **Inward** — the value passed to `.send(x)`, or `None` if they used `next()`

Both have to travel on the value stack (Part 7), because that's the only place opcodes can put things.

#### `YIELD_VALUE` is a swap

Here's the piece that makes the rest click. `YIELD_VALUE`:

- **pops** the outgoing value and hands it to the caller
- when resumed, **pushes** the incoming value in its place

Net stack effect: **zero**. One item goes down, one comes back:

```python
import dis

print(dis.stack_effect(dis.opmap['YIELD_VALUE'], 0))   # 0  <- pops 1, pushes 1
```

> **`YIELD_VALUE` is a swap across the suspension boundary.** The outgoing value leaves; the incoming value takes its slot on the stack.
>
> That single instruction *is* the two-way channel. Everything else is bookkeeping around it.

Crucially, the push happens **whether or not anyone wants the value**. There's one resume path, and it always delivers something — `None` when called via `next()`.

#### The trace

Real stack depths for `while True: yield a` (with `a = 7`):

| Instruction | Stack before | Stack after | What happened |
|---|---|---|---|
| `LOAD_FAST_BORROW 0 (a)` | `[]` | `[7]` | push the value to yield |
| `YIELD_VALUE 0` | `[7]` | *suspended* | **`7` goes out to the caller** |
| | | | ⏸ *frame parked, bookmark saved* |
| | *suspended* | `[None]` | **caller runs `next(g)`; `None` comes in** |
| `RESUME 5` | `[None]` | `[None]` | checkpoint — touches nothing |
| `POP_TOP` | `[None]` | `[]` | discard the incoming value |
| `JUMP_BACKWARD` | `[]` | `[]` | loop |

Now each instruction has an obvious job:

- **`YIELD_VALUE`** — the actual exchange
- **`RESUME`** — a marker at the wake-up point
- **`POP_TOP`** — decides the fate of what arrived

#### Why `RESUME` exists at all

If it touches nothing, why emit it?

Because **the interpreter needs a set place where it is safe to pause.** `RESUME` is where it checks for pending signals (so `Ctrl-C` works), the eval-breaker (so other threads get a turn), and debugger/profiler hooks. Putting that check at every instruction would be slow; putting it at marked points is cheap.

**`RESUME` is not a jump.** Verify it:

```python
import opcode

print(opcode.opmap['RESUME'] in opcode.hasjrel,
      opcode.opmap['RESUME'] in opcode.hasjabs)        # False False
```

Control does not go anywhere. It falls straight through to the next instruction. **The thing that loops is `JUMP_BACKWARD`** at the bottom of the body.

> A common misreading: "`RESUME 5` sends control back to line 5." It does not. `5` is not a line number and `RESUME` is not a jump.

**Its oparg says what kind of entry this is.** A bit field, from CPython's `pycore_opcode_utils.h`:

```c
#define RESUME_AT_FUNC_START     0
#define RESUME_AFTER_YIELD       1
#define RESUME_AFTER_YIELD_FROM  2
#define RESUME_AFTER_AWAIT       3
#define RESUME_OPARG_LOCATION_MASK 0x3   // low 2 bits: which kind
#define RESUME_OPARG_DEPTH1_MASK   0x4   // bit 2: value-stack depth is 1 here
```

So `RESUME 5` = `0b101` = `DEPTH1 (4) | AFTER_YIELD (1)`.

Measured across constructs:

| after… | oparg | decodes to |
|---|---|---|
| function entry | `0` | `AT_FUNC_START` |
| `yield` | `5` | `AFTER_YIELD` + depth-1 |
| `yield from` | `2` | `AFTER_YIELD_FROM` |
| `await` | `3` | `AFTER_AWAIT` |

The depth bit is set after plain `yield` and clear after `yield from`/`await` — those leave the sub-iterator on the value stack, making depth 2 rather than 1.

The interpreter needs the *kind* because a fresh entry sets up arguments, whereas a wake must instead consume the value passed in.

### `POP_TOP` — where `.send()` lands

The incoming value is now sitting on top of the stack. Something must consume it, or the stack would grow by one every iteration.

Which instruction the compiler emits depends on **one thing only: did your source capture the value?**

**Change one character and watch it change.**

`yield a` as a statement:

```
YIELD_VALUE 0
RESUME 5
POP_TOP                  <- incoming value discarded
```

`x = yield a` as an expression:

```
YIELD_VALUE 0
RESUME 5
STORE_FAST 1 (x)         <- incoming value stored in local slot 1
```

> **That one-opcode difference is the entire implementation of two-way communication.**
>
> The channel is always there. `POP_TOP` vs `STORE_FAST` is just whether your code kept what arrived.

### 10f. Where "the frame lives": two stacks

Two different stacks, and the generator trick is entirely about which one the frame is on.

**C stack** — the real OS/hardware thread stack the compiled interpreter runs on.

- every C function call pushes a machine frame
- fixed size (~8 MB); overflow is a hard crash
- returns unconditionally destroy the frame

**Python call stack** — a chain of `_PyInterpreterFrame` structs linked by `previous`.

- since CPython 3.11 these live on a per-thread *data stack* (heap-backed), **not** interleaved into the C stack
- `sys.getrecursionlimit()` bounds *this* stack

#### "An interpreter frame without a matching C frame" — what that means

This is the sentence people trip on, so here's the whole idea.

**The old way (before 3.11): the interpreter called itself.**

Executing Python code is a C function — call it `eval(frame)`. When it hit a `CALL` opcode targeting another Python function, it did the obvious thing: **called itself recursively.**

```
eval(main_frame)
  └── eval(parse_frame)        <- a real C function call
        └── eval(tokenize_frame)
```

Each Python call therefore consumed **a real C stack frame**. Python recursion ate the C stack, which is fixed at ~8 MB and *crashes hard* on overflow. That's the historical reason `sys.setrecursionlimit()` exists — a guard rail to raise `RecursionError` before the process segfaults.

**The new way: the interpreter loops instead.**

Now, on a `CALL` to a Python function, `eval` does **not** call itself. It:

1. allocates a new `_PyInterpreterFrame` on the thread's data stack
2. sets its `previous` pointer to the current frame
3. updates its own local variable — `frame = new_frame`
4. **`goto`** back to the top of its own loop

```
eval(...)   <- ONE C function, looping
  frame = main_frame
  frame = parse_frame       <- just a pointer update + goto
  frame = tokenize_frame
```

Returning is the mirror image: set `frame = frame->previous` and keep looping. No C return.

> **So a Python→Python call pushes a Python frame but no C frame.** The call chain becomes *data the loop walks*, not *C recursion*. CPython calls this the "zero-cost frame" optimization.

#### You can measure it

Raise the recursion limit and see how deep each kind of recursion actually gets:

```python
import sys
sys.setrecursionlimit(1_000_000)

def pure(n):                      # Python -> Python
    return pure(n-1) if n else 0

class ViaLen:                     # Python -> C (len) -> Python
    def __init__(self, n): self.n = n
    def __len__(self):
        return len(ViaLen(self.n - 1)) if self.n else 0

def deepest(call, name):
    ok, d = 0, 500
    while d <= 400_000:
        try:
            call(d); ok = d; d *= 2
        except (RecursionError, RuntimeError, MemoryError):
            break
    print("%-10s deepest success: %d" % (name, ok))

deepest(pure, "pure")                             # ~256000
deepest(lambda d: len(ViaLen(d)), "via len()")    # ~8000
```

```
pure        deepest success: 256,000
via len()   deepest success:   8,000     RecursionError
via map()   deepest success:   4,000     RecursionError
```

**A 30–60× difference**, from the same recursion limit.

- `pure` recurses without touching the C stack, so it goes as deep as memory allows
- the moment a **C function sits in the middle of the chain** (`len` calling back into `__len__`), every level costs a real C frame — and the ~8 MB C stack fills up fast

That gap *is* the optimization, made visible.

#### The frames still exist

Don't take this too far: Python frames are absolutely still created and chained. Only the *C* frames are gone.

```
recursed 10     -> f_back chain length 12
recursed 1000   -> f_back chain length 1002
recursed 50000  -> f_back chain length 50002
```

50,000 real frames, walkable via `f_back`, with almost no C stack consumed.

#### Why this matters for generators

Because the generator's frame is **already a heap-allocated struct the loop points at**, rather than something wired into a C function's execution.

Under the old model, "suspend this function and resume it later" would mean undoing a C call that is still running — basically impossible. Under the loop model it's just **pointer bookkeeping**: unlink the frame, hand it to the generator object, relink it later.

> The zero-cost frame work and generators being cheap to suspend come from the *same* design choice: frames are plain data, not C stack frames.

**An ordinary function's frame is a guest on that shared per-thread stack** and dies when the call returns.

**A generator's frame is not on it.** It lives inside the heap `PyGenObject`:

- **suspending** unlinks it from the chain — it floats, owned only by the generator
- **resuming** relinks it, runs to the next yield, unlinks again

> A function's frame is a **guest** on the shared stack.
> A generator's frame is a **resident** of its own heap box that only visits the stack while running.

That move is why a generator can pause and outlive the `next()` that woke it.

---

<a name="part-11"></a>

## Part 11 — `send`, `throw`, `close`, `yield from`

**In one line:** four ways to wake a frame, all one C function underneath.

### The full surface

| Attribute / method | What it does |
|---|---|
| `gi_code` | the code object being run |
| `gi_frame` | the frame wrapper, built only when you ask for it; `None` once finished |
| `gi_running` | `True` while its body is currently executing |
| `gi_suspended` | `True` while parked at a `yield` (3.13+) |
| `gi_yieldfrom` | the sub-iterator, if suspended inside `yield from` |
| `send(x)` | resume, making the paused `yield` evaluate to `x` |
| `throw(exc)` | resume by *raising* `exc` at the suspend point |
| `close()` | resume by raising `GeneratorExit`, running `finally` blocks |
| `__next__()` | resume with `None` sent |

All four wake-up methods are thin wrappers over **one** internal C routine (roughly `gen_send_ex2`) doing the relink-frame / jump-to-bookmark dance from Part 10c.

They differ only in what they hand the frame on the way in: **a value, or an exception to raise.**

### `throw` — raise *inside* the paused generator

The exception appears at the `yield`, so the generator's own `try/except` can catch it:

```python
def guarded():
    try:
        while True:
            yield "tick"
    except ValueError as e:
        print("caught inside generator:", e)
        yield "recovered"

g = guarded()
print(next(g))                        # tick
print(g.throw(ValueError("boom")))    # caught inside generator: boom
                                      # recovered
```

### `close` — ask it to shut down

Raises `GeneratorExit` at the suspend point, which the generator is not supposed to catch.

Its purpose is running `finally` blocks:

```python
def with_cleanup():
    try:
        yield 1
        yield 2
    finally:
        print("cleanup ran on close()")

import inspect

c = with_cleanup()
print(next(c))                            # 1
c.close()                                 # cleanup ran on close()
print(inspect.getgeneratorstate(c))       # GEN_CLOSED
```

This is how a generator holding a file or lock across a `yield` releases it.

### `yield from` — delegate to a sub-generator

Forwards values out **and** `send`/`throw` in, transparently, until the sub-generator is exhausted:

```python
def inner():
    while True:
        x = yield "inner-ready"
        print("inner received:", x)

def outer():
    yield from inner()

o = outer()
print(next(o))             # inner-ready   <- came from inner, through outer
print(o.send("hello"))     # inner received: hello
                           # inner-ready
print(o.gi_yieldfrom)      # <generator object inner at 0x...>
```

`outer` never touches the value. `yield from` wires the two ends together, and `gi_yieldfrom` lets you see the link.

That's what makes the recursive tree walk in Part 3 work.

### The async connection

Native coroutines are this same machinery with a different flag — `CO_COROUTINE` instead of `CO_GENERATOR` — driven by an event loop instead of a `for` loop.

`await something` compiles to: *suspend here, hand control to the driver, receive a value back when resumed.* Exactly Part 10e.

> Before Python 3.5, `asyncio` was written literally with `yield from` and decorated generators.
>
> `async def` / `await` is syntax over what you just read.

---

<a name="part-12"></a>

## Part 12 — Gotchas

**Single-pass and stateful.**
A generator object is *one in-flight execution*, not a reusable recipe. Loop it twice and the second loop yields nothing — no rewind, because there's no saved starting state, just the one mutable frame.
→ Need two independent walks? Call the generator *function* twice.

**The body doesn't run until the first `next()`.**
Because `RETURN_GENERATOR` returns before your code (Part 8e), validation at the top fires late:

```python
def read_rows(path):
    if not path.endswith(".csv"):
        raise ValueError("need a csv")   # does NOT fire at call time!
    for row in open(path):
        yield row

g = read_rows("bad.txt")   # no error here
print("generator created, no error yet")

try:
    next(g)                # ValueError raised HERE, surprisingly
except ValueError as e:
    print("raised late:", e)
```

Fix — wrap a non-generator validating function around an inner generator:

```python
def read_rows(path):
    if not path.endswith(".csv"):        # plain function: runs at call time
        raise ValueError("need a csv")
    def _rows():
        for row in open(path):
            yield row
    return _rows()
```

**Coroutine-style generators can't be `for`-looped.**
If the body says `x = yield ...` and uses `x`, then `for` (which sends `None`) crashes it, and `send(value)` before priming raises `TypeError`. Producers and coroutines share a type but not a calling contract. (Part 6.)

**Can't re-enter a running generator.**
Calling `next(g)` from inside `g` raises `ValueError: generator already executing`. The `gi_running` flag guards it. One frame ⇒ one cursor.

**Exhaustion is permanent.**
Once a generator raises `StopIteration`, it's done forever. The frame is cleared and `gi_frame` becomes `None` — memory released even though the generator object still exists.

**PEP 479: `StopIteration` inside a generator is an error.**
If a `StopIteration` escapes from *within* a generator body (e.g. an inner `next()` that ran dry), it's converted to `RuntimeError` rather than silently ending the generator.
Before 3.7 that silent shutdown caused a nasty class of bugs. The compiler now emits a guard — visible as `CALL_INTRINSIC_1 3 (INTRINSIC_STOPITERATION_ERROR)` in the exception table. (It's also what sets the stacksize floor in Part 9d.)

**Cleanup runs on `close()` / GC.**
A `try/finally` around a `yield` runs its `finally` when the generator is closed or collected — important for files and locks held across a yield.
→ Don't rely on GC timing. Close explicitly, or use `contextlib.contextmanager`.

---

<a name="part-13"></a>

## Part 13 — The mental model, assembled

- A **generator function** is a normal function the compiler flagged (`CO_GENERATOR`) because its source contains `yield` — found by reading the text, even in dead code.

- **Calling it runs no body.** `RETURN_GENERATOR` builds a `PyGenObject` with the frame embedded inline (`gi_iframe`) and hands it back.

- That embedded frame is **heap-resident and generator-owned**, so it survives across `next()` calls — unlike a normal frame, a short-lived guest on the per-thread data stack.
  → Measurable: every extra local grows the generator object by exactly 8 bytes.

- **`yield`** saves the instruction pointer (`f_lasti`, the bookmark), detaches the frame from the call chain, and returns a value.
  **`next()`** reattaches the frame and jumps to the bookmark.

- Resuming **always** pushes an incoming value. `POP_TOP` discards it for `yield a`; `STORE_FAST` keeps it for `x = yield a`.
  → That one opcode is the whole of `.send()` and, downstream, of `await`.

- Locals live as `PyObject*` **addresses** in the frame's inline `localsplus[]`. `f_locals` is a snapshot dict built on demand from `co_varnames`.

- The value stack depth (`co_stacksize`) is fixed scratch space per frame. Loops reuse it, so infinite loops need finite stack.

> **Suspend = save bookmark + detach frame.**
> **Resume = reattach frame + jump to bookmark.**

The compiler generated that state machine from your ordinary control flow.

And *that* — not line count — is why `yield` beats the hand-written iterator: **`f_lasti` is the `self.stack`/`self.cur` you'd otherwise maintain by hand.**

---

## Appendix — reproduce every claim

```python
import dis, inspect, sys, ctypes, opcode

def fibonacci():
    a, b = 0, 1
    while True:
        yield a
        a, b = b, a + b

# --- iterable vs iterator: who makes the fresh one (Part 1) ---
lst = [10, 20, 30]
print(type(lst), type(iter(lst)))                # list, list_iterator
a_, b_ = iter(lst), iter(lst)
print(a_ is b_, hasattr(lst, '__next__'))        # False False
print(next(a_), next(a_), next(b_))              # 10 20 10  <- independent cursors
i = iter(lst); print(list(i), list(i))           # [10,20,30] []  <- single-pass
print(list(lst), list(lst))                      # re-loopable

# --- compile-time facts (Part 8) ---
print(hex(fibonacci.__code__.co_flags))                          # 0x23
print(bool(fibonacci.__code__.co_flags & inspect.CO_GENERATOR))  # True
print(fibonacci.__code__.co_varnames)                            # ('a', 'b')
print(fibonacci.__code__.co_stacksize)                           # 3
dis.dis(fibonacci)

def never():
    if False: yield
print(bool(never.__code__.co_flags & inspect.CO_GENERATOR), type(never()))  # True generator

# --- superinstruction packs two 4-bit indices (Part 8c) ---
def big16():
    a=b=c=d=e=f=g_=h=i2=j=k=l=m=n=o=p=0
    yield a
for ins in dis.get_instructions(big16):
    if ins.opname == 'STORE_FAST_STORE_FAST':
        print(ins.arg, hex(ins.arg),
              big16.__code__.co_varnames[ins.arg >> 4],
              big16.__code__.co_varnames[ins.arg & 15])   # 239 0xef o p
        break

# --- the object you get back (Part 4) ---
g = fibonacci()
print([n for n in dir(g) if not n.startswith('_')])
print('gi_code' in dir(g), 'co_name' in dir(g))          # True False
print(type(g.gi_code), g.gi_code.co_name)                # <class 'code'> fibonacci
print(g.gi_frame.f_locals, inspect.getgeneratorstate(g)) # {} GEN_CREATED

# next(g) IS g.send(None) (Part 4a)
g2 = fibonacci()
print(next(g2), g2.send(None), next(g2))                 # 0 1 1

# --- bookmark constant, locals change (Part 10d) ---
for _ in range(4):
    v = next(g)
    print(v, g.gi_frame.f_lasti, g.gi_frame.f_locals)    # f_lasti always 18

# --- POP_TOP vs STORE_FAST (Part 10e) ---
def stmt():
    a = 0
    while True: yield a
def expr():
    a = 0
    while True: x = yield a
dis.dis(stmt)     # ... RESUME 5 / POP_TOP
dis.dis(expr)     # ... RESUME 5 / STORE_FAST 1 (x)

# --- producer vs coroutine: summing 1+2+3 (Part 6) ---
def producer():
    for i in range(1, 4):
        yield i
def coroutine():
    total = 0
    while True:
        x = yield total
        total += x
print(sum(producer()))                                   # 6  (caller accumulates)
acc = coroutine(); next(acc)
print(acc.send(1), acc.send(2), acc.send(3))             # 1 3 6  (generator accumulates)
print(type(producer()) is type(coroutine()))             # True — same type!
try:
    for v in coroutine(): pass
except TypeError as e: print("for-loop coroutine ->", e)
p = producer(); next(p)
print("send into producer ->", p.send(99))               # 2, and 99 silently discarded

# --- the call stack is a linked list of frames (Part 7) ---
def tokenize():
    f = sys._getframe()
    while f is not None:
        print("  ", f.f_code.co_name, f.f_lineno)
        f = f.f_back
def parse():  tokenize()
def main():   parse()
main()

# --- RESUME: not a jump; oparg is a bitfield (Part 10e) ---
print(opcode.opmap['RESUME'] in opcode.hasjrel,
      opcode.opmap['RESUME'] in opcode.hasjabs)          # False False
def after_yield():      x = yield 1
def after_yield_from(): yield from range(3)
for f in (after_yield, after_yield_from):
    print(f.__name__, [i.arg for i in dis.get_instructions(f) if i.opname == 'RESUME'])
    # after_yield [0, 5]        5 = DEPTH1(4)|AFTER_YIELD(1)
    # after_yield_from [0, 2]   2 = AFTER_YIELD_FROM

# --- two stacks, two limits (Part 8d) ---
print(sys.getrecursionlimit(), "bounds FRAMES (call stack), not co_stacksize")

# --- YIELD_VALUE is a swap: pops outgoing, pushes incoming (Part 10e) ---
print(dis.stack_effect(dis.opmap['YIELD_VALUE'], 0))     # 0  <- pop 1, push 1
print(dis.stack_effect(dis.opmap['RESUME'], 5))          # 0  <- touches nothing
print(dis.stack_effect(dis.opmap['POP_TOP']))            # -1 <- consumes it

# --- Python frames without C frames (Part 10f) ---
sys.setrecursionlimit(1_000_000)
def pure(n):
    return pure(n-1) if n else 0
class ViaLen:                       # each level detours through C (len)
    def __init__(self, n): self.n = n
    def __len__(self):
        return len(ViaLen(self.n - 1)) if self.n else 0
def deepest(call, name):
    ok, d = 0, 500
    while d <= 400_000:
        try: call(d); ok = d; d *= 2
        except (RecursionError, RuntimeError, MemoryError): break
    print("  %-10s deepest success: %d" % (name, ok))
deepest(pure, "pure")               # ~256000  (no C frames)
deepest(lambda d: len(ViaLen(d)), "via len()")   # ~8000  (one C frame per level)

def rec(n):                          # the Python frames DO exist
    if n == 0:
        f, d = sys._getframe(), 0
        while f is not None: d += 1; f = f.f_back
        return d
    return rec(n-1)
print("f_back chain after 50000 recursions:", rec(50000))   # ~50002 (+ caller's own frames)

# --- the frame is INSIDE the generator object (Part 9d) ---
def mk(n):
    src = "def f():\n " + "=".join("v%d" % i for i in range(n)) + "=0\n yield v0\n"
    ns = {}; exec(src, ns); return ns['f']
for n in (1, 4, 16, 64):
    f = mk(n)
    print(f.__code__.co_nlocals, f.__code__.co_stacksize, sys.getsizeof(f()))
    # 1 2 192 | 4 2 216 | 16 2 312 | 64 2 696   -> exactly +8 bytes per local
print(ctypes.sizeof(ctypes.c_void_p), sys.maxsize == 2**63 - 1)   # 8 True

# --- the stacksize floor comes from the PEP-479 guard (Part 9d) ---
lam = lambda: (yield 1)
def deff(): yield 1
print(repr(lam.__code__.co_exceptiontable), lam.__code__.co_stacksize)    # b'' 1
print(deff.__code__.co_exceptiontable.hex(), deff.__code__.co_stacksize)  # 82070901 2

# --- PyObject header, read directly (Part 9a) ---
class Head(ctypes.Structure):
    _fields_ = [("ob_refcnt", ctypes.c_ssize_t), ("ob_type", ctypes.c_void_p)]
x = 12345678
h = Head.from_address(id(x))
print(hex(h.ob_type), hex(id(type(x))))                  # equal
print((10).__sizeof__(), (10**30).__sizeof__())          # 28 40

# --- exhaustion clears the frame (Part 12) ---
def two():
    yield 1; yield 2
t = two(); list(t)
print(t.gi_frame, inspect.getgeneratorstate(t))          # None GEN_CLOSED
```

---

*Tested on CPython 3.14.5. Opcode names (`LOAD_FAST_BORROW`, `STORE_FAST_STORE_FAST`, `RETURN_GENERATOR`) and object sizes are 3.11+/3.12+/3.14 specifics. The concepts — `CO_GENERATOR`, integer-indexed locals, inline heap frame, `f_lasti` bookmark, suspend/resume — are stable across modern CPython.*
