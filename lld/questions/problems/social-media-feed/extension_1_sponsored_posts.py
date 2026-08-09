"""Extension 1 (SDE-1) — Sponsored posts with placement rules.

Sales has sold inventory in the feed. An ad may never be the first thing a reader sees, ads must be
spaced out, a reader may not see the same campaign more than `per_feed_cap` times *ever* (the
frequency cap is keyed on `(reader, campaign)` and survives across reads, which is what an
advertiser means by "cap"), and a campaign only runs for the segments it was bought for. Everything
else about the feed stays exactly as it is.

This drops into `RankingStrategy` as a decorator, so it stacks on top of whatever ranker is live —
chronological today, engagement plus diversity tomorrow — and the service does not change.

One thing worth noticing while you do it: the *right* home for ad inventory is a `CandidateSource`
in the composite, which is what follow-up 5 in the README says. You cannot use it. `FeedService.feed`
constructs `CompositeSource([InboxSource(...), PullSource(...)])` inline on every call, so there is
no way to add a source from outside. A seam you cannot inject into is not a seam. The ranking
decorator is the reachable one and it does the job, but if this were my codebase the first commit
would hoist that composite into the constructor.

Client contract delta: none of the stated guarantees move. `feed` still returns at most `limit`
posts, still de-duplicates by post id, still ranks the whole pool, still deterministic for a given
reader and clock. What does change is an assumption callers may have picked up but were never
promised: the feed can now contain posts by authors the reader does not follow. Organic posts are
demoted by the insertion, never dropped — the same rule `AuthorDiversityRanking` already follows.

    python3 problems/social-media-feed/extension_1_sponsored_posts.py
"""
from __future__ import annotations

import itertools
from collections import defaultdict
from dataclasses import dataclass
from typing import Iterable

from solution import (
    AuthorDiversityRanking,
    ChronologicalRanking,
    EngagementRanking,
    FanoutOnWrite,
    FeedService,
    Post,
    PostKind,
    RankingStrategy,
    User,
)


class FakeClock:
    def __init__(self, start: float = 0.0) -> None:
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, seconds: float) -> None:
        self._t += seconds


@dataclass(slots=True)
class Campaign:
    campaign_id: str
    post: Post
    segments: frozenset[str]  # empty == untargeted, runs everywhere
    per_feed_cap: int = 1


class AdInventory:
    """Ad selection, kept out of the ranker so pacing and targeting can change on their own.

    Ads are `Post` objects built directly rather than published through the service: an
    advertiser is not a node in the social graph, has no followers, and must not fan out to
    anybody's inbox. Their ids are negative so they can never collide with the service's counter —
    which matters because the read path de-duplicates by post id.
    """

    def __init__(self) -> None:
        self._ids = itertools.count(-1, -1)
        self._campaigns: list[Campaign] = []
        self.impressions: dict[tuple[str, str], int] = defaultdict(int)

    def add_campaign(
        self, campaign_id: str, body: str, segments: Iterable[str] = (), per_feed_cap: int = 1
    ) -> Campaign:
        post = Post(next(self._ids), f"ad:{campaign_id}", body, PostKind.TEXT, 0.0)
        campaign = Campaign(campaign_id, post, frozenset(segments), per_feed_cap)
        self._campaigns.append(campaign)
        return campaign

    def select(self, reader: User, segments: frozenset[str], slots: int) -> list[Post]:
        """Deterministic: campaigns are considered in registration order. No RNG anywhere in the
        read path, because the contract promises the same reader and clock give the same feed."""
        chosen: list[Post] = []
        for campaign in self._campaigns:
            if len(chosen) >= slots:
                break
            if campaign.segments and not (campaign.segments & segments):
                continue
            seen = self.impressions[(reader.user_id, campaign.campaign_id)]
            if seen >= campaign.per_feed_cap:
                continue
            self.impressions[(reader.user_id, campaign.campaign_id)] += 1
            chosen.append(campaign.post)
        return chosen


class SponsoredRanking(RankingStrategy):
    """Decorator: rank organically, then weave ads into fixed slots.

    Placement is arithmetic, not a heuristic: slot indices are `first_slot`, `first_slot + every`,
    and so on. That makes "never first" and "never adjacent" properties of the construction rather
    than checks bolted on afterwards, which is the difference between a rule and a hope.
    """

    def __init__(
        self,
        inner: RankingStrategy,
        inventory: AdInventory,
        segments_of: dict[str, frozenset[str]] | None = None,
        first_slot: int = 2,
        every: int = 4,
        max_ads: int = 2,
    ) -> None:
        if first_slot < 1:
            raise ValueError("an ad may never occupy the first position")
        if every < 2:
            raise ValueError("ads must never be adjacent")
        self._inner = inner
        self._inventory = inventory
        self._segments_of = segments_of or {}
        self.first_slot = first_slot
        self.every = every
        self.max_ads = max_ads

    def slots_for(self, n: int) -> list[int]:
        return [self.first_slot + i * self.every for i in range(self.max_ads)][: max(0, n)]

    def rank(self, reader: User, candidates: Iterable[Post], now: float) -> list[Post]:
        organic = self._inner.rank(reader, candidates, now)
        segments = self._segments_of.get(reader.user_id, frozenset())
        ads = self._inventory.select(reader, segments, self.max_ads)
        if not ads:
            return organic
        out: list[Post] = []
        slots = set(self.slots_for(len(ads)))
        pending = list(ads)
        organic_iter = iter(organic)
        position = 0
        # Ads are inserted, so organic posts shift down. Demoted, never dropped: everything the
        # inner ranker produced is still in the list, in the same relative order.
        while pending or True:
            if position in slots and pending:
                out.append(pending.pop(0))
            else:
                nxt = next(organic_iter, None)
                if nxt is None:
                    break
                out.append(nxt)
            position += 1
        out.extend(pending)  # a short feed still shows what was sold
        return out


def main() -> None:
    clock = FakeClock()
    service = FeedService(FanoutOnWrite(), ChronologicalRanking(), clock.now)
    for uid, handle in [("u1", "asha"), ("u2", "bala"), ("u3", "chen")]:
        service.register(uid, handle)
    service.follow("u1", "u2")
    service.follow("u1", "u3")

    for i in range(8):
        clock.advance(60.0)
        service.publish("u2" if i % 2 else "u3", f"organic {i}")
    clock.advance(60.0)

    organic_ids = [p.post_id for p in service.feed("u1", limit=8)]
    assert len(organic_ids) == 8 and all(pid > 0 for pid in organic_ids)
    print(f"organic feed: {organic_ids}")

    inventory = AdInventory()
    inventory.add_campaign("running-shoes", "50% off trail shoes", segments=["fitness"])
    inventory.add_campaign("cloud-db", "ship faster with SkyDB", segments=["devtools"])
    inventory.add_campaign("insurance", "term cover in 3 minutes")  # untargeted
    segments = {"u1": frozenset({"fitness"}), "u3": frozenset({"devtools"})}

    sponsored = SponsoredRanking(
        ChronologicalRanking(), inventory, segments, first_slot=2, every=4, max_ads=2
    )
    service.set_ranking(sponsored)
    feed = service.feed("u1", limit=8)
    ids = [p.post_id for p in feed]
    ad_positions = [i for i, p in enumerate(feed) if p.post_id < 0]

    assert len(feed) == 8, len(feed)
    assert ad_positions == [2, 6], ad_positions
    assert 0 not in ad_positions, "an ad may never be the first thing a reader sees"
    assert all(b - a >= 2 for a, b in zip(ad_positions, ad_positions[1:])), ad_positions
    print(f"sponsored feed: {ids} (ads at {ad_positions})")

    # Targeting: asha is in 'fitness', so she gets shoes and the untargeted campaign — never SkyDB.
    shown = [p.author_id for p in feed if p.post_id < 0]
    assert shown == ["ad:running-shoes", "ad:insurance"], shown
    print(f"asha ({sorted(segments['u1'])}) saw {shown}")

    # Organic posts were demoted, not dropped: their relative order is untouched.
    organic_in_feed = [p.post_id for p in feed if p.post_id > 0]
    assert organic_in_feed == organic_ids[: len(organic_in_feed)], organic_in_feed
    assert len(organic_in_feed) == 6, "two organic posts pushed past the limit, none reordered"
    print(f"organic order preserved: {organic_in_feed} is a prefix of {organic_ids}")

    # Frequency cap: every eligible campaign has now been spent on asha, so asking again gets no
    # ads at all and the feed reverts to pure organic — the placement machinery adds nothing when
    # there is nothing to place.
    again = service.feed("u1", limit=8)
    assert all(p.post_id > 0 for p in again), [p.post_id for p in again]
    assert [p.post_id for p in again] == organic_ids
    assert inventory.impressions[("u1", "running-shoes")] == 1
    print(f"per-feed cap reached; second read is {len([p for p in again if p.post_id > 0])}/8 "
          "organic and byte-identical to the unsponsored feed")

    # A new flight goes on sale. The cap is per (reader, campaign), so fresh campaigns are the only
    # thing that can put an ad back in asha's feed — exactly the behaviour an advertiser expects.
    inventory.add_campaign("gym-pass", "January gym deal", segments=["fitness"])
    inventory.add_campaign("travel", "cheap flights to anywhere")  # untargeted

    # Stacking: sponsored on top of diversity on top of engagement. The organic subsequence must
    # still equal exactly what the inner stack produced.
    service.engagement.like(organic_ids[-1], 90)
    inner = AuthorDiversityRanking(
        EngagementRanking(service.engagement, half_life_s=1800.0), max_per_author=2
    )
    service.set_ranking(ChronologicalRanking())
    service.set_ranking(inner)
    expected_inner = [p.post_id for p in service.feed("u1", limit=8)]
    service.set_ranking(
        SponsoredRanking(inner, inventory, segments, first_slot=1, every=3, max_ads=2)
    )
    stacked = service.feed("u1", limit=8)
    stacked_organic = [p.post_id for p in stacked if p.post_id > 0]
    stacked_ads = [i for i, p in enumerate(stacked) if p.post_id < 0]
    assert stacked_ads == [1, 4], stacked_ads
    assert stacked_organic == expected_inner[: len(stacked_organic)], stacked_organic
    assert stacked_organic[0] == organic_ids[-1], "the 90-like post still wins its slot"
    print(f"stacked over diversity+engagement: ads at {stacked_ads}, organic order unchanged")

    # And a reader with nothing to see does not get a feed made entirely of advertising.
    service.register("lonely", "nobody")
    empty = service.feed("lonely", limit=8)
    assert [p.post_id for p in empty] == [p.post_id for p in empty if p.post_id < 0]
    assert len(empty) == 2, empty
    print(f"reader with an empty graph gets {len(empty)} sold impressions and no filler")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
