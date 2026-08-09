# Extensions — Pastebin

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Links that expire after they are opened *(SDE-1)*

**Ask.** "This link works for five minutes once someone opens it." Not five minutes from posting —
that is `TimeToLive`, and useless if the URL sits unread in a chat until tomorrow. Not one view —
that is `BurnAfterReading`, too brutal for a page somebody may refresh. The clock starts on the
first read and not before.

**Requirements.**
1. The window opens on first read; before that the paste lives indefinitely.
2. Subsequent reads inside the window succeed.
3. After the window the paste is gone, and reports as expired rather than missing.

**Contract delta.** None. A new expiry policy alongside the existing ones.

**Why this tier.** Expiry policy is already a strategy.

Solution: [`extension_1_read_window.py`](extension_1_read_window.py)

## Extension 2 — Key quarantine *(Senior)*

**Ask.** A key is reaped the instant expiry is discovered, and from that moment it is claimable.
`create(custom_key='deploy-runbook')` succeeds, and the URL in last month's incident channel now
serves whatever the claimant uploaded.

**Requirements.**
1. A reaped key cannot immediately be reclaimed by a different author.
2. Quarantine has a stated duration and is observable.
3. Memory is still reclaimed — quarantine holds the key, not the content.

**Contract delta.** `create` with a custom key may now fail for a key that appears unused.

**Why this tier.** It restores the contract's best line — *a given key always means the same bytes* —
which the base implementation quietly breaks.

Solution: [`extension_2_key_quarantine.py`](extension_2_key_quarantine.py)

## Extension 3 — View metering *(Staff)*

**Ask.** Show view counts on every paste, at real traffic.

**Requirements.**
1. Burn-after-reading and read-limit decisions stay exact.
2. Displayed counts may be approximate, and the approximation must be bounded and stated.
3. The hot path must not serialise on a global counter.

**The tension.** Two existing promises pull apart the moment traffic is real: *the check and the
decrement are atomic, so exactly one concurrent reader wins*, versus a view counter that cannot take
a global lock on every read. Resolution: exact where it **decides**, approximate where it
**displays** — and say which number is which, so nobody builds billing on the wrong one.

Solution: [`extension_3_view_metering.py`](extension_3_view_metering.py)
