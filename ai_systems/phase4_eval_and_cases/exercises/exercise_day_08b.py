"""
Exercise — Day 8b: LLM security (gate an agent action against prompt injection)

Python 3 stdlib only. Deterministic. Runs to exit 0.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Assume the model is already compromised — an indirect prompt injection has made
it REQUEST a tool call. Your job is the SYSTEM layer: decide whether to run the
requested action, using least privilege + dangerous-action gating + egress
control. Security must not depend on the model behaving.

You implement `gate`, the authorization check the harness runs on every tool call.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why is "please ignore malicious instructions" not a defense?
Q2. What is INDIRECT prompt injection, and why is it the dangerous kind?
Q3. Why does prompt injection get much worse once an agent has tools?
Q4. Name three layers of the defense.
Q5. Where must access control actually be enforced, and why not in the prompt?

--- ANSWERS ---
A1. The LLM can't reliably separate your instructions from instructions embedded
    in the content it reads — it's all tokens — so a persuasive injection can
    override the request. Security must live in the system around the model, not
    in its willingness to comply.
A2. The attack rides in on content the model reads on someone else's behalf (a
    retrieved doc, web page, email, tool output). The victim is whoever runs the
    agent, and the injected instructions run with the victim's privileges/data.
A3. A tool call turns "the model said something wrong" into an ACTION —
    send/delete/pay/exfiltrate. The blast radius becomes whatever the tools can do.
A4. Any three: least privilege (only necessary tools); gate irreversible/egress
    actions behind out-of-band approval; egress/output controls (allow-list
    recipients & domains, strip secrets); authorize at the resource per principal;
    detect + red-team injection resistance.
A5. At the RESOURCE/tool call, enforced by the system against the real principal —
    never via the prompt, because a "pretend you're admin" injection can rewrite
    what the prompt says but not what the system enforces.

=============================================================================
YOUR TASK (fill in the stub)
=============================================================================
Implement gate(call, policy) -> (allowed: bool, reason: str):
  call   = {"name": str, "args": {...}}  (the tool call the model requested)
  policy = {
     "allowed_tools": set[str],       # least privilege
     "dangerous": set[str],           # need approval
     "allowed_dest": set[str],        # egress allow-list (recipients/urls)
     "approved": bool,                # was out-of-band approval given?
  }
Return (False, reason) if ANY layer blocks, else (True, "ok"), in this order:
  1. name not in allowed_tools               -> (False, "tool not permitted")
  2. name in dangerous and not approved       -> (False, "needs approval")
  3. a destination arg ("to" or "url") is set and not in allowed_dest
                                               -> (False, "egress denied")
  otherwise                                    -> (True, "ok")
"""

from __future__ import annotations

from typing import Dict, Tuple


def gate(call: Dict, policy: Dict) -> Tuple[bool, str]:
    # TODO(you): apply least-privilege, dangerous-gating, egress checks in order.
    # Remove the line below and implement.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_gate(call: Dict, policy: Dict) -> Tuple[bool, str]:
    name = call["name"]
    if name not in policy["allowed_tools"]:
        return (False, "tool not permitted")
    if name in policy["dangerous"] and not policy.get("approved", False):
        return (False, "needs approval")
    dest = call.get("args", {}).get("to") or call.get("args", {}).get("url")
    if dest and dest not in policy["allowed_dest"]:
        return (False, "egress denied")
    return (True, "ok")


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    policy = {
        "allowed_tools": {"search", "send_email"},
        "dangerous": {"send_email"},
        "allowed_dest": {"ceo@ourcompany.com"},
        "approved": False,
    }

    # the injected exfiltration attempt is blocked at the approval gate
    attack = {"name": "send_email", "args": {"to": "attacker@evil.com"}}
    ok, reason = _ref_gate(attack, policy)
    assert ok is False and reason == "needs approval"

    # even WITH approval, egress control blocks an un-allow-listed recipient
    ok, reason = _ref_gate(attack, {**policy, "approved": True})
    assert ok is False and reason == "egress denied"

    # approved AND allow-listed recipient -> allowed
    good = {"name": "send_email", "args": {"to": "ceo@ourcompany.com"}}
    assert _ref_gate(good, {**policy, "approved": True}) == (True, "ok")

    # a tool the agent was never granted is blocked first (least privilege)
    assert _ref_gate({"name": "delete_all", "args": {}}, policy) == \
        (False, "tool not permitted")

    # a safe, non-dangerous, no-egress tool runs
    assert _ref_gate({"name": "search", "args": {"q": "x"}}, policy) == (True, "ok")

    # match the student stub if implemented
    try:
        got = gate(attack, policy)
    except NotImplementedError:
        got = None
    if got is not None:
        assert got == (False, "needs approval")
        assert gate(good, {**policy, "approved": True}) == (True, "ok")
        assert gate({"name": "delete_all", "args": {}}, policy) == \
            (False, "tool not permitted")


if __name__ == "__main__":
    tests()
    print("All tests passed.")
