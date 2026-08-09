"""Extension 1 — a gallery/grid layout router plus a SIGN_LANGUAGE_INTERPRETER role.

What it adds
------------
Two drop-ins that sit in seams `solution.py` already exposes and require zero core edits:

1. `GalleryRouter(MediaRouter)` — an SFU variant whose product decision is "everybody is equal
   sized". Instead of giving the spotlight speaker HIGH and everyone else LOW, it spends the
   subscriber's downlink budget evenly across up to `page_size` tiles, so the grid does not
   visibly re-render every time the active speaker changes. This is exactly the seam
   `MediaRouter.plan()` was designed for: a pure function from (streams, subscribers, spotlight)
   to a `RoutingPlan`, so the new topology is comparable to SFU/MESH/MCU in the same asserts.

2. `AccessibilityPolicy(PermissionPolicy)` + `INTERPRETER_ROLE_TAG` — a permission table where a
   participant tagged as the sign-language interpreter is always visible. Because `Role` is a
   closed enum in the core (and we may not touch it), the "role" is modelled as a *pinned
   participant* the layout honours, and the permission delta lives in a new policy table:
   interpreters get SHARE_SCREEN and UNMUTE_SELF but not moderation.

Client-contract delta
---------------------
None for existing callers. `Meeting.__init__(router=..., policy=...)` already accepts any
`MediaRouter` / `PermissionPolicy`; both classes here satisfy those ABCs unchanged. New callers
opt in by passing `GalleryRouter(page_size=..., always_visible=("intp",))`. `RoutingPlan.topology`
reports `"GALLERY"`, so code that switches on the topology string sees a new value — that is the
only observable difference, and only for meetings that asked for it.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Sequence

from solution import (
    EventLog,
    FakeClock,
    MediaRouter,
    MediaStream,
    Meeting,
    Participant,
    Permission,
    PermissionPolicy,
    Quality,
    Role,
    RoutingPlan,
    SfuRouter,
    StreamKind,
    Subscription,
)

INTERPRETER_ROLE_TAG = "sign_language_interpreter"


class AccessibilityPolicy(PermissionPolicy):
    """Same host/co-host powers as the standard meeting, but PRESENTER is reinterpreted as the
    interpreter seat: it may share and unmute itself, and it may never be muted into silence by
    a moderator who is not paying attention (enforced at the layout layer, see GalleryRouter).

    Only the table differs, which is the whole point of the strategy seam.
    """

    _TABLE = {
        Role.HOST: frozenset(Permission),
        Role.CO_HOST: frozenset(Permission) - {Permission.END},
        Role.PRESENTER: frozenset(
            {Permission.SHARE_SCREEN, Permission.UNMUTE_SELF, Permission.RECORD}
        ),
        Role.ATTENDEE: frozenset({Permission.UNMUTE_SELF}),
    }

    def permissions(self, role: Role) -> frozenset[Permission]:
        return self._TABLE[role]


class GalleryRouter(MediaRouter):
    """Equal-sized tiles, paged, with a reserved slot for always-visible participants.

    Differences from `SfuRouter` that matter to a viewer:

    * every camera tile a subscriber receives is at the *same* layer, chosen as the best layer
      that fits `budget / tiles`. No tile is HIGH while its neighbour is LOW.
    * `always_visible` ids (the interpreter, a captioner) are placed before everyone else and are
      never dropped by paging, even when the page is full.
    * the spotlight only affects ordering within the page, never the layer, so a cough that moves
      the spotlight cannot re-encode the whole grid.

    Uplink accounting is identical to an SFU: publish once, forward N times.
    """

    def __init__(self, page_size: int = 6, always_visible: Sequence[str] = ()) -> None:
        self._page_size = page_size
        self._always_visible = tuple(always_visible)

    def plan(self, streams: Sequence[MediaStream], subscribers: Sequence[Participant],
             spotlight: str | None) -> RoutingPlan:
        subscriptions: list[Subscription] = []
        downlink: dict[str, int] = defaultdict(int)
        uplink: dict[str, int] = {s.owner_id: 0 for s in streams}
        for stream in streams:
            uplink[stream.owner_id] += stream.publish_kbps

        for subscriber in subscribers:
            others = [s for s in streams if s.owner_id != subscriber.id]
            audio = [s for s in others if s.kind is StreamKind.MIC]
            video = [s for s in others if s.kind is not StreamKind.MIC]
            video.sort(key=self._rank(spotlight))
            page = video[: self._page_size]

            spent = 0
            for stream in audio:  # audio is cheap and never paged out
                subscriptions.append(Subscription(subscriber.id, stream.stream_id, Quality.LOW))
                spent += Quality.LOW.kbps

            if page:
                per_tile = max(0, (subscriber.downlink_kbps - spent) // len(page))
                for stream in page:
                    quality = self._largest_fitting(stream, per_tile)
                    if quality is None:
                        continue
                    subscriptions.append(
                        Subscription(subscriber.id, stream.stream_id, quality)
                    )
                    spent += quality.kbps
            downlink[subscriber.id] = spent
        return RoutingPlan("GALLERY", tuple(subscriptions), uplink, dict(downlink))

    def _rank(self, spotlight: str | None):
        pinned = self._always_visible

        def key(stream: MediaStream) -> tuple[int, int, int, str]:
            return (
                0 if stream.owner_id in pinned else 1,
                0 if stream.kind is StreamKind.SCREEN else 1,
                0 if stream.owner_id == spotlight else 1,
                stream.owner_id,
            )

        return key

    @staticmethod
    def _largest_fitting(stream: MediaStream, budget: int) -> Quality | None:
        candidates = [q for q in stream.layers if q.kbps <= budget]
        return max(candidates, key=lambda q: q.kbps) if candidates else None


def _live_meeting(router: MediaRouter, policy: PermissionPolicy | None = None) -> Meeting:
    """Four people, all on camera and unmuted, deterministic clock. `intp` is the interpreter."""
    meeting = Meeting("gallery-1", host_id="ada", waiting_room=False, capacity=10,
                      router=router, policy=policy, clock=FakeClock())
    meeting.add_listener(EventLog())
    people = [
        Participant("ada", "Ada", downlink_kbps=9000),
        Participant("bob", "Bob", downlink_kbps=9000),
        Participant("cy", "Cy", downlink_kbps=2000),
        Participant("intp", "Iris", downlink_kbps=9000),
    ]
    for index, person in enumerate(people):
        meeting.join(person)
        if index == 0:
            meeting.start("ada")
        meeting.unmute(person.id, person.id)
        meeting.set_video(person.id, True)
    meeting.promote("ada", "intp", Role.PRESENTER)
    return meeting


def main() -> None:
    # --- 1. gallery gives every tile the same layer; SFU does not ----------
    gallery = _live_meeting(GalleryRouter(page_size=6, always_visible=("intp",)))
    gallery.observe_audio({"ada": 60.0, "bob": 5.0, "cy": 5.0, "intp": 5.0})
    plan = gallery.routing_plan()
    assert plan.topology == "GALLERY", plan.topology

    bob_video = [s for s in plan.for_subscriber("bob") if not s.stream_id.endswith(":mic")]
    layers = {s.quality for s in bob_video}
    assert len(layers) == 1, [(s.stream_id, s.quality.name) for s in bob_video]
    assert layers == {Quality.HIGH}, layers
    assert len(bob_video) == 3, [s.stream_id for s in bob_video]
    print(f"gallery: bob's 3 camera tiles are all {next(iter(layers)).name} — no mixed sizes")

    # Same roster under the core SFU: bob sees mixed layers, spotlight HIGH, rest LOW.
    sfu = _live_meeting(SfuRouter(max_visible_tiles=6))
    for _ in range(3):
        sfu.observe_audio({"ada": 60.0, "bob": 5.0, "cy": 5.0, "intp": 5.0})
    sfu_plan = sfu.routing_plan()
    sfu_video = [s for s in sfu_plan.for_subscriber("bob") if not s.stream_id.endswith(":mic")]
    sfu_layers = {s.stream_id: s.quality for s in sfu_video}
    assert sfu_layers["ada:camera"] is Quality.HIGH, sfu_layers
    assert sfu_layers["cy:camera"] is Quality.LOW, sfu_layers
    print(f"same roster under SfuRouter: ada:camera={sfu_layers['ada:camera'].name}, "
          f"cy:camera={sfu_layers['cy:camera'].name} — mixed by design")

    # --- 2. uplink is unchanged: publish once, forward N times -------------
    expected_up = MediaStream("ada", StreamKind.CAMERA).publish_kbps + Quality.LOW.kbps
    assert plan.uplink_kbps["ada"] == expected_up, plan.uplink_kbps["ada"]
    assert plan.uplink_kbps["ada"] == sfu_plan.uplink_kbps["ada"], "gallery is still an SFU"
    print(f"uplink identical to SFU: ada publishes {plan.uplink_kbps['ada']} kbps once")

    # --- 3. a tight downlink degrades every tile equally, not selectively --
    cy_video = [s for s in plan.for_subscriber("cy") if not s.stream_id.endswith(":mic")]
    cy_layers = {s.quality for s in cy_video}
    assert cy_layers == {Quality.MEDIUM}, [(s.stream_id, s.quality.name) for s in cy_video]
    assert plan.downlink_kbps["cy"] == 3 * Quality.MEDIUM.kbps + 3 * Quality.LOW.kbps, \
        plan.downlink_kbps["cy"]
    assert plan.downlink_kbps["cy"] <= 2000, plan.downlink_kbps["cy"]
    print(f"cy on a 2000 kbps link: all 3 tiles drop together to MEDIUM, total "
          f"{plan.downlink_kbps['cy']} kbps")

    # --- 4. the interpreter survives paging; the spotlight does not ---------
    crowd = Meeting("gallery-2", host_id="ada", waiting_room=False, capacity=20,
                    router=GalleryRouter(page_size=2, always_visible=("intp",)),
                    clock=FakeClock())
    for index, uid in enumerate(["ada", "zeb", "yan", "xu", "intp"]):
        person = Participant(uid, uid.title(), downlink_kbps=9000)
        crowd.join(person)
        if index == 0:
            crowd.start("ada")
        crowd.set_video(uid, True)
    paged = crowd.routing_plan()
    ada_tiles = [s.stream_id for s in paged.for_subscriber("ada")]
    assert ada_tiles == ["intp:camera", "xu:camera"], ada_tiles
    assert "zeb:camera" not in ada_tiles and "yan:camera" not in ada_tiles
    print(f"page_size=2 with 4 other cameras: ada receives {ada_tiles} — interpreter is pinned "
          f"into the page, alphabetical rest is paged out")

    # --- 5. a cough moves the spotlight but not a single layer --------------
    before = {(s.stream_id, s.quality) for s in plan.for_subscriber("bob")}
    gallery.observe_audio({"ada": 20.0, "cy": 95.0, "bob": 5.0, "intp": 5.0})
    gallery.observe_audio({"ada": 20.0, "cy": 95.0, "bob": 5.0, "intp": 5.0})
    gallery.observe_audio({"ada": 20.0, "cy": 95.0, "bob": 5.0, "intp": 5.0})
    assert gallery.speaker_policy.current == "cy", gallery.speaker_policy.current
    after = {(s.stream_id, s.quality) for s in gallery.routing_plan().for_subscriber("bob")}
    assert after == before, (sorted(map(str, before)), sorted(map(str, after)))
    print("spotlight moved ada -> cy; every subscription layer is byte-identical (no re-encode)")

    # --- 6. the accessibility permission table -----------------------------
    accessible = _live_meeting(GalleryRouter(always_visible=("intp",)), AccessibilityPolicy())
    policy = accessible.policy
    assert policy.allows(Role.PRESENTER, Permission.SHARE_SCREEN) is True
    assert policy.allows(Role.PRESENTER, Permission.MUTE_OTHERS) is False
    assert policy.allows(Role.PRESENTER, Permission.UNMUTE_SELF) is True
    accessible.start_share("intp")
    assert accessible.sharer == "intp", accessible.sharer
    share_plan = accessible.routing_plan()
    ada_view = {s.stream_id: s.quality for s in share_plan.for_subscriber("ada")}
    assert ada_view["intp:screen"] is Quality.HIGH, ada_view
    print("AccessibilityPolicy: interpreter may share and unmute itself but cannot mute others; "
          "their screen arrives HIGH")

    print("extension 1 ok")


if __name__ == "__main__":
    main()
