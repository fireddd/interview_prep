"""
=============================================================================
MODULE 4.3: Command Pattern
=============================================================================

INTENT: Encapsulate a request as an object, thereby letting you
        parameterize clients with different requests, queue requests,
        log requests, and support undo/redo operations.

ANALOGY: A restaurant order slip — the waiter writes down the order
         (command), the kitchen executes it, and the slip can be used
         to track, undo, or replay the order.

WHEN TO USE:
  - Undo/redo functionality
  - Queue and schedule operations
  - Log and replay operations
  - Decouple "what to do" from "when/who does it"

=============================================================================
1. CLASSIC COMMAND (GoF)
=============================================================================
"""

from abc import ABC, abstractmethod
from typing import Any


class Command(ABC):
    @abstractmethod
    def execute(self) -> Any: pass

    @abstractmethod
    def undo(self) -> Any: pass


class TextDocument:
    """Receiver — the object being acted upon."""
    def __init__(self):
        self.content = ""

    def insert(self, text, position):
        self.content = self.content[:position] + text + self.content[position:]

    def delete(self, position, length):
        deleted = self.content[position:position + length]
        self.content = self.content[:position] + self.content[position + length:]
        return deleted

    def __repr__(self):
        return f'"{self.content}"'


class InsertCommand(Command):
    def __init__(self, document: TextDocument, text: str, position: int):
        self._doc = document
        self._text = text
        self._position = position

    def execute(self):
        self._doc.insert(self._text, self._position)

    def undo(self):
        self._doc.delete(self._position, len(self._text))


class DeleteCommand(Command):
    def __init__(self, document: TextDocument, position: int, length: int):
        self._doc = document
        self._position = position
        self._length = length
        self._deleted_text = ""

    def execute(self):
        self._deleted_text = self._doc.delete(self._position, self._length)

    def undo(self):
        self._doc.insert(self._deleted_text, self._position)


class CommandHistory:
    """Invoker — manages and executes commands."""
    def __init__(self):
        self._history: list[Command] = []
        self._redo_stack: list[Command] = []

    def execute(self, command: Command):
        command.execute()
        self._history.append(command)
        self._redo_stack.clear()

    def undo(self):
        if not self._history:
            return
        command = self._history.pop()
        command.undo()
        self._redo_stack.append(command)

    def redo(self):
        if not self._redo_stack:
            return
        command = self._redo_stack.pop()
        command.execute()
        self._history.append(command)


"""
=============================================================================
2. PYTHONIC COMMAND — Closures as Commands
=============================================================================

For simple commands without undo, closures work great:
"""


def make_command(receiver, method_name, *args, **kwargs):
    """Creates a command as a closure."""
    def command():
        return getattr(receiver, method_name)(*args, **kwargs)
    return command


class Light:
    def __init__(self, name):
        self.name = name
        self.on = False

    def turn_on(self):
        self.on = True
        return f"{self.name}: ON"

    def turn_off(self):
        self.on = False
        return f"{self.name}: OFF"


"""
=============================================================================
3. MACRO COMMAND — Composite of Commands
=============================================================================

WHY DO WE NEED THIS?
Real actions are often GROUPS: "format paragraph" is really set-font +
set-size + set-color, and the transfer below is withdraw + deposit. You want
the group to behave as ONE command — execute all of it, and undo all of it in
a single step (in reverse order) so a half-applied batch never lingers.
Because MacroCommand implements the same execute()/undo() interface, the
invoker treats a bundle exactly like one command — that's the Composite
pattern riding on top of Command.
"""


class MacroCommand(Command):
    """Executes multiple commands as one."""
    def __init__(self, commands: list[Command]):
        self._commands = commands

    def execute(self):
        for cmd in self._commands:
            cmd.execute()

    def undo(self):
        for cmd in reversed(self._commands):
            cmd.undo()


"""
=============================================================================
4. REAL-WORLD: Transaction System
=============================================================================
"""


class BankAccount:
    def __init__(self, owner, balance=0):
        self.owner = owner
        self.balance = balance

    def __repr__(self):
        return f"Account({self.owner}: ${self.balance:.2f})"


class DepositCommand(Command):
    def __init__(self, account: BankAccount, amount: float):
        self._account = account
        self._amount = amount

    def execute(self):
        self._account.balance += self._amount

    def undo(self):
        self._account.balance -= self._amount


"""
-----------------------------------------------------------------------------
WHAT STATE MUST A COMMAND CAPTURE TO UNDO *SAFELY*?
-----------------------------------------------------------------------------

WHY THIS MATTERS —
`undo()` runs LATER, against an object whose world has moved on. So a command
cannot re-derive how to reverse itself at undo time — it must have SNAPSHOTTED,
back at execute() time, everything needed to reverse itself DETERMINISTICALLY.
Two distinct hazards, two distinct pieces of state:

  1. LOST INFORMATION — some effects destroy the data needed to reverse them.
     DeleteCommand above is the canonical case: once you delete "World", the
     text is gone, so `undo()` can't reconstruct it. The fix is to CAPTURE the
     destroyed data during execute() — `self._deleted_text = self._doc.delete(...)`
     — and re-insert exactly that. A command's job is to store enough that its
     inverse depends on NOTHING it can no longer see.

  2. PARTIAL FAILURE — the effect may NOT have happened at all. If execute()
     can fail (or be skipped), a blind `undo()` will reverse an effect that was
     never applied — here, refunding money that was never withdrawn, minting
     cash from nothing. So the command must also RECORD WHETHER IT ACTUALLY RAN.

That second hazard is what the `_succeeded` guard below solves. Walk it:

  - `_succeeded` starts False. execute() sets it True ONLY on the line AFTER
    the balance is actually debited. If the balance check fails, it stays
    False and we raise — the debit never happened.
  - undo() is GUARDED: `if self._succeeded:` — it refunds ONLY if the withdraw
    genuinely took money. A never-executed (or failed) withdraw is a no-op to
    undo, which is exactly correct: you cannot un-do what was never done.

This is why TransferCommand (withdraw + deposit) is safe to roll back: if the
withdraw raised, execute() never reached the deposit, and undoing the failed
withdraw is a guarded no-op. The rule: **an effect and the record that it
happened must be set together, and undo must never reverse an effect its own
bookkeeping doesn't confirm.**
-----------------------------------------------------------------------------
"""


class WithdrawCommand(Command):
    def __init__(self, account: BankAccount, amount: float):
        self._account = account
        self._amount = amount
        self._succeeded = False

    def execute(self):
        if self._account.balance >= self._amount:
            self._account.balance -= self._amount
            self._succeeded = True
        else:
            self._succeeded = False
            raise ValueError(f"Insufficient funds: {self._account.balance} < {self._amount}")

    def undo(self):
        if self._succeeded:
            self._account.balance += self._amount


class TransferCommand(Command):
    """Composite: withdraw from one, deposit to another."""
    def __init__(self, from_acc: BankAccount, to_acc: BankAccount, amount: float):
        self._withdraw = WithdrawCommand(from_acc, amount)
        self._deposit = DepositCommand(to_acc, amount)

    def execute(self):
        self._withdraw.execute()
        self._deposit.execute()

    def undo(self):
        self._deposit.undo()
        self._withdraw.undo()


"""
=============================================================================
5. COMMAND QUEUE — Deferred Execution
=============================================================================
"""


class CommandQueue:
    """Queues commands for batch/deferred execution."""
    def __init__(self):
        self._queue: list[Command] = []

    def add(self, command: Command):
        self._queue.append(command)

    def execute_all(self):
        results = []
        for cmd in self._queue:
            cmd.execute()
            results.append(cmd)
        self._queue.clear()
        return results

    def size(self):
        return len(self._queue)


"""
=============================================================================
6. WHEN TO USE COMMAND
=============================================================================

USE when:
  ✅ You need undo/redo (text editors, graphic apps)
  ✅ You need to queue/schedule/log operations
  ✅ You need transactions (execute, then rollback on failure)
  ✅ You need macro commands (batch operations)

USE CLOSURES when:
  ✅ No undo needed
  ✅ Simple one-shot operations
  ✅ No need to serialize/log commands


=============================================================================
KEY TAKEAWAYS
=============================================================================

1. Command encapsulates an action as an object
2. Enables undo/redo by storing execute + undo methods
3. Commands can be queued, logged, and serialized
4. Macro Command = composite of commands
5. Pythonic: closures/lambdas for simple commands without undo
6. Real-world: text editors, transactions, task queues, game actions
"""

if __name__ == "__main__":
    print("=== Text Editor with Undo/Redo ===")
    doc = TextDocument()
    history = CommandHistory()

    history.execute(InsertCommand(doc, "Hello", 0))
    print(f"  After insert 'Hello': {doc}")

    history.execute(InsertCommand(doc, " World", 5))
    print(f"  After insert ' World': {doc}")

    history.execute(InsertCommand(doc, " Beautiful", 5))
    print(f"  After insert ' Beautiful': {doc}")

    history.undo()
    print(f"  After undo: {doc}")

    history.redo()
    print(f"  After redo: {doc}")

    print("\n=== Bank Transactions ===")
    alice = BankAccount("Alice", 1000)
    bob = BankAccount("Bob", 500)
    bank_history = CommandHistory()

    bank_history.execute(TransferCommand(alice, bob, 200))
    print(f"  After transfer: {alice}, {bob}")

    bank_history.undo()
    print(f"  After undo:     {alice}, {bob}")

    print("\n=== Closures as Commands ===")
    light = Light("Living Room")
    on_cmd = make_command(light, "turn_on")
    off_cmd = make_command(light, "turn_off")
    print(f"  {on_cmd()}")
    print(f"  {off_cmd()}")


# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru -- Command: encapsulate a request as an object
#   for undo/redo, queues, and logging
#   https://refactoring.guru/design-patterns/command
# - SourceMaking -- Command: invoker/receiver decoupling and macros
#   https://sourcemaking.com/design_patterns/command
# - GoF, "Design Patterns" -- Command chapter (no stable URL)
# =============================================================================
