"""
Exercise — Day 2: Back-of-Envelope Estimation

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Size a photo-sharing service (think a small Instagram) from a few given facts.
You will compute QPS (average and peak), storage over a retention window, and
egress bandwidth — the three numbers that drive every downstream design choice.

Given:
    - 500M daily active users (DAU)
    - each user uploads 2 photos/day on average
    - each photo is ~1.5 MB, plus a ~30 KB thumbnail
    - each user views 50 photos/day (reads)
    - photos are kept for 5 years, stored with 3x replication
    - peak traffic is 5x the average

Fill the stubs; the reference solution and `tests()` follow.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Roughly how many seconds are in a day, and why is that the number you
    anchor every QPS estimate to?
Q2. You computed an AVERAGE QPS. Why must you then multiply by a peak factor
    before sizing servers?
Q3. Storage is rows * bytes/row * retention. Where does the replication factor
    go, and why don't you apply it when sizing egress bandwidth?
Q4. Egress bandwidth = QPS * bytes/response. Why is the READ path (views), not
    the write path (uploads), what usually sizes your outbound pipe/CDN here?
Q5. A single commodity box serves ~10K simple QPS. Roughly how do you turn a
    peak-QPS number into a server count, and what does that ignore?

--- ANSWERS ---
A1. ~86,400 s/day (~10^5). Average QPS = daily events / 86,400 — the one
    division at the heart of every capacity estimate.
A2. Traffic is bursty and follows a daily curve; you must provision for the peak
    you'll actually see (2-10x average), not the average, or you fall over at
    the busy hour.
A3. Replication multiplies STORED bytes (physical disk = logical * 3). Bandwidth
    is about bytes on the wire to clients, which you serve once per request
    regardless of how many copies you keep, so replication doesn't apply.
A4. Reads vastly outnumber writes here (50 views vs 2 uploads/user/day) and each
    read ships a full photo, so view egress dominates — that's what a CDN
    offloads.
A5. server_count ~= peak_QPS / per_box_QPS. It ignores CPU/memory per request,
    tail latency, headroom for failures, and non-uniform load — a floor, not a
    final number.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

SECONDS_PER_DAY = 86_400


def upload_qps_average(dau: int, uploads_per_user_day: int) -> float:
    """Average upload (write) QPS. TODO(you)."""
    raise NotImplementedError


def view_qps_peak(dau: int, views_per_user_day: int, peak_factor: float) -> float:
    """Peak view (read) QPS = average * peak factor. TODO(you)."""
    raise NotImplementedError


def photo_storage_bytes(dau: int, uploads_per_user_day: int,
                        bytes_per_photo: int, retention_days: int,
                        replication: int) -> int:
    """Total stored bytes over the retention window, with replication. TODO(you)."""
    raise NotImplementedError


def view_egress_bytes_per_sec(view_qps: float, bytes_per_photo: int) -> float:
    """Outbound bandwidth to serve views = view QPS * bytes/photo. TODO(you)."""
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_upload_qps_average(dau: int, uploads_per_user_day: int) -> float:
    return dau * uploads_per_user_day / SECONDS_PER_DAY


def _ref_view_qps_peak(dau: int, views_per_user_day: int,
                       peak_factor: float) -> float:
    avg = dau * views_per_user_day / SECONDS_PER_DAY
    return avg * peak_factor


def _ref_photo_storage_bytes(dau: int, uploads_per_user_day: int,
                             bytes_per_photo: int, retention_days: int,
                             replication: int) -> int:
    photos = dau * uploads_per_user_day * retention_days
    return photos * bytes_per_photo * replication


def _ref_view_egress_bytes_per_sec(view_qps: float, bytes_per_photo: int) -> float:
    return view_qps * bytes_per_photo


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    DAU = 500_000_000
    UPLOADS = 2
    VIEWS = 50
    PHOTO = int(1.5 * 1024 * 1024)         # 1.5 MB
    PEAK = 5.0

    # Average upload QPS: 500M * 2 / 86,400 ~= 11,574.
    up = _ref_upload_qps_average(DAU, UPLOADS)
    assert abs(up - 1_000_000_000 / 86_400) < 1e-6
    assert 11_000 < up < 12_000

    # Peak view QPS: avg 500M*50/86,400 ~= 289K, * 5 ~= 1.45M.
    vp = _ref_view_qps_peak(DAU, VIEWS, PEAK)
    avg_view = DAU * VIEWS / 86_400
    assert abs(vp - avg_view * PEAK) < 1e-6
    assert vp > 1_000_000                  # over a million QPS at peak

    # Reads dwarf writes -> read path sizes the outbound pipe.
    assert avg_view > up * 20

    # Storage over 5 years, 3x replication.
    store = _ref_photo_storage_bytes(DAU, UPLOADS, PHOTO, 365 * 5, 3)
    logical = _ref_photo_storage_bytes(DAU, UPLOADS, PHOTO, 365 * 5, 1)
    assert store == 3 * logical
    # It's an exabyte-scale number; sanity-check the order of magnitude (>1 EB).
    assert store > 10 ** 18

    # Egress from views (peak): view_qps * 1.5 MB.
    egress = _ref_view_egress_bytes_per_sec(vp, PHOTO)
    assert egress == vp * PHOTO
    # That's terabytes per second at peak -> a CDN, not the origin, serves this.
    assert egress > 10 ** 12

    # Halving photo size halves egress for the same QPS (a real design lever).
    half = _ref_view_egress_bytes_per_sec(vp, PHOTO // 2)
    assert abs(half - egress / 2) < PHOTO   # within rounding of one photo


if __name__ == "__main__":
    tests()
    print("All tests passed.")
