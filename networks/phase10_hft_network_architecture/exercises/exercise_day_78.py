"""
Exercise -- Day 78: Microwave Networks
================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_78.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: Why do microwave networks provide lower latency than fiber optic
    for the same straight-line distance?
    A) Microwave transmitters have faster electronics than fiber transceivers
    B) Radio waves travel at the speed of light in air (~c), while light
       in fiber travels at roughly 0.67c due to the refractive index of glass
    C) Microwave towers are always closer together than fiber repeaters
    D) Microwave signals use higher frequencies than fiber optic light

Q2: What is the PRIMARY reliability concern for microwave links used
    in latency-sensitive trading?
    A) Electromagnetic interference from nearby cell towers
    B) Rain fade -- signal attenuation due to precipitation, especially
       at frequencies above 10 GHz
    C) Solar flares disrupting radio propagation
    D) Government regulation limiting transmission power

Q3: In the context of HFT latency arbitrage, a microwave network between
    Chicago (CME) and New Jersey (NYSE/NASDAQ) saves approximately how
    much one-way latency compared to the fastest fiber route?
    A) Less than 0.1 milliseconds
    B) Approximately 1-2 milliseconds
    C) Approximately 3-5 milliseconds
    D) More than 10 milliseconds

Q4: What is a key disadvantage of millimeter wave (30-300 GHz) links
    compared to lower-frequency microwave (6-18 GHz)?
    A) Millimeter wave cannot carry enough bandwidth for trading data
    B) Millimeter wave has much higher atmospheric absorption and is
       more severely affected by rain fade, reducing reliability
    C) Millimeter wave equipment is physically larger
    D) Millimeter wave signals travel slower through air

Q5: What technique do microwave network operators use to maintain
    availability during rain fade events?
    A) Switching to a backup fiber path when microwave is degraded
    B) Increasing tower height to avoid rain clouds
    C) Adaptive modulation -- reducing data rate to maintain link
       margin, or using lower-frequency backup channels
    D) Waiting for the rain to stop since events are typically short

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  Light in vacuum/air travels at c (299,792 km/s). In standard
        single-mode fiber, light travels at about 200,000 km/s (c/n where
        n ~ 1.47). This ~33% speed difference is the fundamental advantage.

Q2 = B  Rain fade is the dominant reliability concern. Water droplets
        absorb and scatter microwave energy, with severity increasing at
        higher frequencies. A heavy rainstorm can attenuate signals by
        10+ dB on an 18 GHz link.

Q3 = C  The fiber route Chicago-NJ is about 1,300 km (with bends), taking
        ~6.5 ms. A straight-line microwave path is about 1,150 km at c,
        taking ~3.8 ms. The saving is roughly 2.5-4.5 ms one-way depending
        on the fiber route used.

Q4 = B  Millimeter wave suffers significantly more from atmospheric gases
        (oxygen absorption peak at 60 GHz) and rain fade. A link that
        works at 99.999% at 11 GHz might only achieve 99.9% at 60 GHz
        in the same climate.

Q5 = C  Adaptive modulation (e.g., shifting from 256-QAM to QPSK) trades
        throughput for link margin. Some operators also maintain parallel
        lower-frequency links or fiber backup paths for severe events.
"""

import math
from typing import List, Tuple, Dict, Optional
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# ============================================================================
# Constants
# ============================================================================

SPEED_OF_LIGHT = 299_792_458  # m/s in vacuum/air
FIBER_REFRACTIVE_INDEX = 1.468  # typical single-mode fiber
SPEED_IN_FIBER = SPEED_OF_LIGHT / FIBER_REFRACTIVE_INDEX
EARTH_RADIUS_KM = 6_371.0


# ============================================================================
# Exercise 1: Microwave vs Fiber Latency Calculator
# ============================================================================
# Compare latency for microwave (line-of-sight) vs fiber (routed path).
# Account for the fact that fiber follows roads/rights-of-way, adding
# a "fiber path factor" (typically 1.2-1.5x straight-line distance).

def calculate_latencies(straight_line_km: float,
                        fiber_path_factor: float = 1.3,
                        num_microwave_hops: int = 20,
                        relay_delay_us: float = 5.0,
                        fiber_amplifier_spacing_km: float = 80.0,
                        amplifier_delay_us: float = 1.0) -> dict:
    """
    Calculate and compare microwave vs fiber one-way latencies.

    Args:
        straight_line_km: straight-line distance between endpoints
        fiber_path_factor: multiplier for fiber route distance vs straight line
        num_microwave_hops: number of microwave relay towers
        relay_delay_us: processing delay at each microwave relay (microseconds)
        fiber_amplifier_spacing_km: distance between EDFA amplifiers
        amplifier_delay_us: delay per amplifier (microseconds)

    Returns:
        {
            "microwave_propagation_us": float,  # pure propagation time
            "microwave_relay_us": float,        # total relay processing
            "microwave_total_us": float,        # propagation + relay
            "fiber_distance_km": float,         # actual fiber path length
            "fiber_propagation_us": float,      # pure propagation time
            "fiber_amplifier_us": float,        # total amplifier delays
            "fiber_total_us": float,            # propagation + amplifiers
            "advantage_us": float,              # fiber_total - microwave_total
            "advantage_pct": float,             # percentage faster
        }
    """
    # TODO: Implement latency comparison
    # 1. Microwave propagation = distance / speed_of_light
    # 2. Microwave total = propagation + (num_hops * relay_delay)
    # 3. Fiber distance = straight_line * fiber_path_factor
    # 4. Fiber propagation = fiber_distance / speed_in_fiber
    # 5. Fiber amplifiers = ceil(fiber_distance / spacing) * amplifier_delay
    # 6. Calculate advantage
    pass


# ============================================================================
# Exercise 2: Weather Impact on Availability
# ============================================================================
# Model how rain rate affects microwave link availability using the
# ITU-R P.838 rain attenuation model (simplified).

def rain_attenuation_db_per_km(rain_rate_mm_h: float,
                                frequency_ghz: float) -> float:
    """
    Calculate specific rain attenuation in dB/km using a simplified
    ITU-R model: attenuation = k * R^alpha

    Approximate coefficients (horizontal polarization):
        6 GHz:  k=0.00175, alpha=1.308
        11 GHz: k=0.0101,  alpha=1.276
        18 GHz: k=0.0367,  alpha=1.154
        38 GHz: k=0.1545,  alpha=1.099
        60 GHz: k=0.3871,  alpha=0.927

    Args:
        rain_rate_mm_h: rain intensity in mm/hour
        frequency_ghz: link frequency

    Returns:
        Specific attenuation in dB/km
    """
    # TODO: Implement rain attenuation calculation
    # Use the coefficient table above, selecting the closest frequency
    pass


def link_availability(path_length_km: float, frequency_ghz: float,
                      link_margin_db: float,
                      rain_climate: str = "moderate") -> dict:
    """
    Estimate link availability given rain climate statistics.

    Rain climate profiles (% of time rain rate is exceeded):
        "dry":      1mm/h: 5.0%, 5mm/h: 0.5%, 25mm/h: 0.01%, 50mm/h: 0.001%
        "moderate": 1mm/h: 8.0%, 5mm/h: 2.0%, 25mm/h: 0.1%,  50mm/h: 0.01%
        "tropical": 1mm/h: 15%,  5mm/h: 5.0%, 25mm/h: 1.0%,  50mm/h: 0.1%

    For each rain rate level, calculate total path attenuation.
    The link fails when attenuation exceeds link_margin_db.

    Returns:
        {
            "frequency_ghz": float,
            "path_length_km": float,
            "link_margin_db": float,
            "rain_levels": [
                {"rain_mm_h": int, "atten_db": float, "exceeds_margin": bool,
                 "time_pct": float},
                ...
            ],
            "estimated_availability_pct": float,  # 100 - worst exceeded time_pct
        }
    """
    # TODO: Implement availability estimation
    # 1. For each rain rate, compute total attenuation = rate_atten * path_length
    # 2. Check if total attenuation > link_margin
    # 3. Availability = 100% - (time % for lowest rain rate that exceeds margin)
    # 4. If no rate exceeds margin, availability = 100%
    pass


# ============================================================================
# Exercise 3: Latency Arbitrage Opportunity
# ============================================================================
# Simulate a latency arbitrage scenario where a trader with microwave
# connectivity can act on price changes before fiber-connected traders.

class MarketEvent:
    def __init__(self, timestamp_us: float, venue: str, symbol: str,
                 price: float, event_type: str):
        self.timestamp_us = timestamp_us
        self.venue = venue
        self.symbol = symbol
        self.price = price
        self.event_type = event_type  # "TRADE" or "QUOTE"


def simulate_latency_arbitrage(events: List[MarketEvent],
                                microwave_latency_us: float,
                                fiber_latency_us: float,
                                execution_time_us: float = 5.0,
                                position_limit: int = 100) -> dict:
    """
    Simulate latency arbitrage between two venues.

    When a price change is detected at venue A, the microwave trader
    can reach venue B before the quote updates propagate via fiber.

    The opportunity exists when:
    - Price at venue A moves (trade/quote event)
    - Microwave trader sees it and can act at venue B within
      (fiber_latency - microwave_latency) window
    - The stale price at venue B is still available

    Simplified model:
    - Track last known price at each venue
    - When venue A price moves, check if venue B still has old price
    - If arb window > 0 and price difference > 0, record opportunity
    - Arb profit = abs(price_diff) * shares (up to position_limit)

    Args:
        events: time-ordered market events from both venues
        microwave_latency_us: one-way microwave latency between venues
        fiber_latency_us: one-way fiber latency between venues
        execution_time_us: time to execute an order at destination
        position_limit: max shares per arbitrage trade

    Returns:
        {
            "total_opportunities": int,
            "total_profit": float,
            "avg_profit_per_opp": float,
            "arb_window_us": float,  # fiber_latency - microwave_latency
            "max_single_profit": float,
            "opportunities": [{"time_us": float, "profit": float,
                                "price_diff": float}, ...]
        }
    """
    # TODO: Implement latency arbitrage simulation
    # 1. Maintain last known price per venue
    # 2. For each event, check if price changed at one venue
    # 3. Calculate if trader can reach other venue before fiber propagation
    # 4. If so, calculate profit from price discrepancy
    pass


# ============================================================================
# Exercise 4: Tower Placement Optimizer
# ============================================================================
# Given two endpoints, determine optimal relay tower placement
# considering Earth's curvature and line-of-sight requirements.

def earth_curvature_height_m(distance_km: float) -> float:
    """
    Calculate how much Earth's surface curves over a given distance.
    Used to determine minimum tower height for line-of-sight.

    Formula: h = d^2 / (2 * R)
    where d is the distance and R is Earth's radius.

    Args:
        distance_km: distance between two points along Earth's surface

    Returns:
        Height in meters that the surface drops due to curvature.
    """
    # TODO: Implement curvature calculation
    pass


def plan_tower_placement(total_distance_km: float,
                         max_hop_km: float = 80.0,
                         min_clearance_m: float = 10.0,
                         terrain_heights_m: Optional[List[float]] = None
                         ) -> dict:
    """
    Plan microwave relay tower placement between two endpoints.

    Args:
        total_distance_km: straight-line distance between endpoints
        max_hop_km: maximum distance between adjacent towers
        min_clearance_m: minimum height above curvature + terrain
        terrain_heights_m: optional terrain elevation at each km
                          (list of length ceil(total_distance_km))

    Returns:
        {
            "num_towers": int,         # relay towers (excluding endpoints)
            "hop_distance_km": float,  # actual distance between towers
            "towers": [
                {"position_km": float, "min_height_m": float,
                 "terrain_m": float, "curvature_m": float},
                ...
            ],
            "total_infrastructure_height_m": float,  # sum of all tower heights
        }
    """
    # TODO: Implement tower placement
    # 1. Calculate number of hops needed: ceil(total_distance / max_hop)
    # 2. Place towers evenly
    # 3. For each tower, calculate curvature drop from both adjacent towers
    #    The worst-case curvature for a mid-span tower at distance d from
    #    its nearest neighbor is: h = (hop_distance/2)^2 / (2*R)
    #    But from endpoint perspective, it is the curvature at that point
    #    relative to the line between neighbors.
    # 4. Add terrain height if provided
    # 5. Add minimum clearance
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

# ============================================================================
# Solutions
# ============================================================================

def _solution_calculate_latencies(straight_line_km, fiber_path_factor=1.3,
                                   num_microwave_hops=20, relay_delay_us=5.0,
                                   fiber_amplifier_spacing_km=80.0,
                                   amplifier_delay_us=1.0):
    mw_dist_m = straight_line_km * 1000
    mw_prop_s = mw_dist_m / SPEED_OF_LIGHT
    mw_prop_us = mw_prop_s * 1_000_000
    mw_relay_us = num_microwave_hops * relay_delay_us
    mw_total_us = mw_prop_us + mw_relay_us

    fiber_dist_km = straight_line_km * fiber_path_factor
    fiber_dist_m = fiber_dist_km * 1000
    fiber_prop_s = fiber_dist_m / SPEED_IN_FIBER
    fiber_prop_us = fiber_prop_s * 1_000_000
    num_amps = math.ceil(fiber_dist_km / fiber_amplifier_spacing_km)
    fiber_amp_us = num_amps * amplifier_delay_us
    fiber_total_us = fiber_prop_us + fiber_amp_us

    advantage_us = fiber_total_us - mw_total_us
    advantage_pct = (advantage_us / fiber_total_us) * 100 if fiber_total_us > 0 else 0

    return {
        "microwave_propagation_us": round(mw_prop_us, 2),
        "microwave_relay_us": round(mw_relay_us, 2),
        "microwave_total_us": round(mw_total_us, 2),
        "fiber_distance_km": round(fiber_dist_km, 2),
        "fiber_propagation_us": round(fiber_prop_us, 2),
        "fiber_amplifier_us": round(fiber_amp_us, 2),
        "fiber_total_us": round(fiber_total_us, 2),
        "advantage_us": round(advantage_us, 2),
        "advantage_pct": round(advantage_pct, 2),
    }


def _solution_rain_attenuation(rain_rate_mm_h, frequency_ghz):
    coefficients = {
        6:  (0.00175, 1.308),
        11: (0.0101,  1.276),
        18: (0.0367,  1.154),
        38: (0.1545,  1.099),
        60: (0.3871,  0.927),
    }
    freqs = sorted(coefficients.keys())
    closest = min(freqs, key=lambda f: abs(f - frequency_ghz))
    k, alpha = coefficients[closest]
    if rain_rate_mm_h <= 0:
        return 0.0
    return k * (rain_rate_mm_h ** alpha)


def _solution_link_availability(path_length_km, frequency_ghz,
                                 link_margin_db, rain_climate="moderate"):
    climates = {
        "dry":      [(1, 5.0), (5, 0.5), (25, 0.01), (50, 0.001)],
        "moderate": [(1, 8.0), (5, 2.0), (25, 0.1),  (50, 0.01)],
        "tropical": [(1, 15.0), (5, 5.0), (25, 1.0),  (50, 0.1)],
    }
    profile = climates.get(rain_climate, climates["moderate"])
    rain_levels = []
    worst_exceeded_pct = 0.0
    for rain_mm_h, time_pct in profile:
        atten_per_km = _solution_rain_attenuation(rain_mm_h, frequency_ghz)
        total_atten = atten_per_km * path_length_km
        exceeds = total_atten > link_margin_db
        if exceeds:
            worst_exceeded_pct = max(worst_exceeded_pct, time_pct)
        rain_levels.append({
            "rain_mm_h": rain_mm_h,
            "atten_db": round(total_atten, 2),
            "exceeds_margin": exceeds,
            "time_pct": time_pct,
        })
    return {
        "frequency_ghz": frequency_ghz,
        "path_length_km": path_length_km,
        "link_margin_db": link_margin_db,
        "rain_levels": rain_levels,
        "estimated_availability_pct": round(100.0 - worst_exceeded_pct, 4),
    }


def _solution_latency_arbitrage(events, microwave_latency_us,
                                 fiber_latency_us, execution_time_us=5.0,
                                 position_limit=100):
    arb_window_us = fiber_latency_us - microwave_latency_us
    last_price = {}
    opportunities = []
    for ev in events:
        prev_price = last_price.get(ev.venue)
        last_price[ev.venue] = ev.price
        if prev_price is None or prev_price == ev.price:
            continue
        venues = set(last_price.keys())
        other_venues = venues - {ev.venue}
        for other in other_venues:
            other_price = last_price[other]
            price_diff = abs(ev.price - other_price)
            if price_diff > 0 and arb_window_us > execution_time_us:
                profit = price_diff * position_limit
                opportunities.append({
                    "time_us": ev.timestamp_us,
                    "profit": round(profit, 4),
                    "price_diff": round(price_diff, 4),
                })
    total_profit = sum(o["profit"] for o in opportunities)
    return {
        "total_opportunities": len(opportunities),
        "total_profit": round(total_profit, 4),
        "avg_profit_per_opp": round(total_profit / len(opportunities), 4) if opportunities else 0,
        "arb_window_us": arb_window_us,
        "max_single_profit": max((o["profit"] for o in opportunities), default=0),
        "opportunities": opportunities,
    }


def _solution_earth_curvature_height_m(distance_km):
    d_m = distance_km * 1000
    r_m = EARTH_RADIUS_KM * 1000
    return (d_m ** 2) / (2 * r_m)


def _solution_plan_tower_placement(total_distance_km, max_hop_km=80.0,
                                    min_clearance_m=10.0,
                                    terrain_heights_m=None):
    num_hops = math.ceil(total_distance_km / max_hop_km)
    num_towers = num_hops - 1
    if num_towers < 0:
        num_towers = 0
        num_hops = 1
    hop_distance_km = total_distance_km / num_hops

    towers = []
    total_height = 0.0
    for i in range(1, num_towers + 1):
        position_km = i * hop_distance_km
        # Curvature at midpoint of a hop relative to the line between neighbors
        half_hop_km = hop_distance_km / 2
        curvature_m = _solution_earth_curvature_height_m(half_hop_km)
        terrain_m = 0.0
        if terrain_heights_m is not None:
            idx = min(int(position_km), len(terrain_heights_m) - 1)
            terrain_m = terrain_heights_m[idx]
        min_height = curvature_m + terrain_m + min_clearance_m
        towers.append({
            "position_km": round(position_km, 2),
            "min_height_m": round(min_height, 2),
            "terrain_m": round(terrain_m, 2),
            "curvature_m": round(curvature_m, 2),
        })
        total_height += min_height

    return {
        "num_towers": num_towers,
        "hop_distance_km": round(hop_distance_km, 2),
        "towers": towers,
        "total_infrastructure_height_m": round(total_height, 2),
    }


# ============================================================================
# Test Harness
# ============================================================================

if __name__ == "__main__":
    passed = 0
    failed = 0

    def check(name, got, expected):
        global passed, failed
        if got == expected:
            passed += 1
            print(f"  [PASS] {name}")
        else:
            failed += 1
            print(f"  [FAIL] {name}: expected {expected}, got {got}")

    def check_close(name, got, expected, tol=0.01):
        global passed, failed
        if got is not None and abs(got - expected) <= tol * abs(expected):
            passed += 1
            print(f"  [PASS] {name}")
        else:
            failed += 1
            print(f"  [FAIL] {name}: expected ~{expected}, got {got}")

    # -- Test Latency Calculator --
    print("=== Exercise 1: Microwave vs Fiber Latency ===")
    result = calculate_latencies(1150.0, fiber_path_factor=1.3,
                                  num_microwave_hops=20)
    sol = _solution_calculate_latencies(1150.0, fiber_path_factor=1.3,
                                         num_microwave_hops=20)
    if result is not None:
        check_close("MW propagation", result["microwave_propagation_us"],
                    sol["microwave_propagation_us"])
        check_close("MW total", result["microwave_total_us"],
                    sol["microwave_total_us"])
        check_close("Fiber total", result["fiber_total_us"],
                    sol["fiber_total_us"])
        check_close("Advantage", result["advantage_us"],
                    sol["advantage_us"])
    else:
        failed += 4
        print("  [FAIL] calculate_latencies returned None")

    # -- Test Rain Attenuation --
    print("\n=== Exercise 2: Weather Impact ===")
    atten = rain_attenuation_db_per_km(25.0, 18.0)
    sol_atten = _solution_rain_attenuation(25.0, 18.0)
    if atten is not None:
        check_close("Rain atten 18GHz 25mm/h", atten, sol_atten)
    else:
        failed += 1
        print("  [FAIL] rain_attenuation returned None")

    avail = link_availability(15.0, 18.0, 30.0, "moderate")
    sol_avail = _solution_link_availability(15.0, 18.0, 30.0, "moderate")
    if avail is not None:
        check("Availability rain levels count", len(avail["rain_levels"]), 4)
        check_close("Availability pct", avail["estimated_availability_pct"],
                    sol_avail["estimated_availability_pct"])
    else:
        failed += 2
        print("  [FAIL] link_availability returned None")

    # -- Test Latency Arbitrage --
    print("\n=== Exercise 3: Latency Arbitrage ===")
    events = [
        MarketEvent(0, "CME", "ES", 4500.00, "TRADE"),
        MarketEvent(0, "NYSE", "SPY", 450.00, "QUOTE"),
        MarketEvent(1000, "CME", "ES", 4501.00, "TRADE"),
        MarketEvent(2000, "CME", "ES", 4501.50, "TRADE"),
        MarketEvent(3000, "NYSE", "SPY", 450.10, "QUOTE"),
        MarketEvent(5000, "CME", "ES", 4502.00, "TRADE"),
        MarketEvent(5500, "NYSE", "SPY", 450.15, "QUOTE"),
    ]
    arb = simulate_latency_arbitrage(events, 3800, 6500,
                                      execution_time_us=5.0,
                                      position_limit=100)
    sol_arb = _solution_latency_arbitrage(events, 3800, 6500,
                                           execution_time_us=5.0,
                                           position_limit=100)
    if arb is not None:
        check("Arb window", arb["arb_window_us"], 2700)
        check("Arb opportunities", arb["total_opportunities"],
              sol_arb["total_opportunities"])
        check_close("Arb total profit", arb["total_profit"],
                    sol_arb["total_profit"])
    else:
        failed += 3
        print("  [FAIL] simulate_latency_arbitrage returned None")

    # -- Test Tower Placement --
    print("\n=== Exercise 4: Tower Placement ===")
    curv = earth_curvature_height_m(50.0)
    sol_curv = _solution_earth_curvature_height_m(50.0)
    if curv is not None:
        check_close("Earth curvature 50km", curv, sol_curv)
    else:
        failed += 1
        print("  [FAIL] earth_curvature_height_m returned None")

    tp = plan_tower_placement(300.0, max_hop_km=80.0, min_clearance_m=10.0)
    sol_tp = _solution_plan_tower_placement(300.0, max_hop_km=80.0,
                                             min_clearance_m=10.0)
    if tp is not None:
        check("Tower count", tp["num_towers"], sol_tp["num_towers"])
        check_close("Hop distance", tp["hop_distance_km"],
                    sol_tp["hop_distance_km"])
        if tp["towers"] and sol_tp["towers"]:
            check_close("First tower height",
                        tp["towers"][0]["min_height_m"],
                        sol_tp["towers"][0]["min_height_m"])
    else:
        failed += 2
        print("  [FAIL] plan_tower_placement returned None")

    print(f"\n{'='*50}")
    print(f"Results: {passed} passed, {failed} failed")
