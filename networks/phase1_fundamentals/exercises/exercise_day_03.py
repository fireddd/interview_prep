"""
Exercise Day 3: Physical Layer
================================

Computer Networks for HFT -- Phase 1 Fundamentals

Quiz Questions:

    1. What is the approximate speed of light in a vacuum?
       (a) 2.0 x 10^8 m/s
       (b) 3.0 x 10^8 m/s
       (c) 3.0 x 10^9 m/s
       (d) 1.0 x 10^8 m/s

    2. The refractive index of standard single-mode fiber optic cable
       is approximately 1.468. What is the speed of light in fiber?
       (a) ~1.0 x 10^8 m/s
       (b) ~2.04 x 10^8 m/s
       (c) ~3.0 x 10^8 m/s
       (d) ~2.5 x 10^8 m/s

    3. Why do some HFT firms use microwave or millimeter-wave links
       between exchange data centers instead of fiber?
       (a) Higher bandwidth capacity
       (b) Lower propagation delay (signal travels closer to c in air)
       (c) Better reliability in bad weather
       (d) Lower equipment cost

    4. What is the propagation delay for a 100 km fiber link
       (refractive index = 1.468)?
       (a) ~0.33 ms
       (b) ~0.49 ms
       (c) ~1.0 ms
       (d) ~3.3 ms

    5. Which physical medium offers the LOWEST latency per kilometer
       for point-to-point links?
       (a) Single-mode fiber
       (b) Multi-mode fiber
       (c) Microwave (line-of-sight through air)
       (d) Cat6 copper cable

    Answers: 1-b, 2-b, 3-b, 4-b, 5-c
"""
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Easy    Time limit: 10 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# Constants
# =============================================================================

SPEED_OF_LIGHT_VACUUM = 3.0e8   # meters per second
REFRACTIVE_INDEX_FIBER = 1.468  # standard single-mode fiber
REFRACTIVE_INDEX_AIR = 1.0003   # microwave/millimeter-wave in air
REFRACTIVE_INDEX_COPPER = 1.5   # approximate for Cat6 copper


# =============================================================================
# Exercise 1: Calculate Propagation Delay
# =============================================================================

def exercise_1_propagation_delay(distance_km: float, medium: str) -> dict:
    """
    Calculate the one-way propagation delay for a signal traveling
    through a given medium.

    Parameters:
        distance_km: distance in kilometers
        medium: one of "fiber", "microwave", "copper", "vacuum"

    Refractive indices:
        fiber:     1.468
        copper:    1.5
        microwave: 1.0003
        vacuum:    1.0

    Propagation speed = c / refractive_index
    Propagation delay = distance / speed

    Return a dict with:
        "medium": str                -- the medium name
        "distance_km": float         -- input distance
        "refractive_index": float    -- refractive index used
        "speed_m_per_s": float       -- signal speed in m/s
        "delay_seconds": float       -- one-way delay in seconds
        "delay_microseconds": float  -- one-way delay in microseconds,
                                        rounded to 2 decimal places

    Raise ValueError if medium is not recognized.
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 2: Compare Latency for Different Routes
# =============================================================================

def exercise_2_compare_routes(routes: list) -> list:
    """
    Compare the one-way propagation latency of multiple routes between
    two points. Each route may use a different medium and distance
    (e.g., fiber takes a longer path than microwave line-of-sight).

    This is the core HFT question: Chicago-to-New-Jersey, fiber follows
    roads (~1270 km) while microwave goes roughly straight (~1180 km).

    Parameters:
        routes: list of dicts, each with:
            "name": str          -- route name (e.g., "Fiber via I-80")
            "distance_km": float -- route distance
            "medium": str        -- "fiber", "microwave", or "copper"

    Return a list of dicts, sorted by delay (fastest first), each with:
        "name": str
        "distance_km": float
        "medium": str
        "delay_microseconds": float  -- rounded to 2 decimal places
        "rank": int                  -- 1 = fastest

    Also append to each dict:
        "delta_us": float  -- difference from the fastest route in
                              microseconds, rounded to 2 decimal places
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 3: Speed of Light in a Medium
# =============================================================================

def exercise_3_speed_in_medium(refractive_index: float) -> dict:
    """
    Given a refractive index, calculate the speed of light in that medium
    and compare it to the speed in vacuum.

    Return a dict with:
        "refractive_index": float
        "speed_m_per_s": float       -- c / n
        "speed_km_per_s": float      -- speed in km/s
        "pct_of_c": float            -- percentage of vacuum speed,
                                        rounded to 2 decimal places
        "ns_per_meter": float        -- nanoseconds per meter,
                                        rounded to 4 decimal places

    The ns_per_meter metric is particularly useful in HFT -- engineers
    think in nanoseconds when comparing cable runs within a data center.
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 4: Optimal Medium for Given Constraints
# =============================================================================

def exercise_4_optimal_medium(
    distance_km: float,
    max_delay_us: float,
    require_all_weather: bool
) -> dict:
    """
    Determine the best physical medium for a link given constraints.

    Available media and their properties:
        "fiber":
            refractive_index = 1.468
            all_weather = True
            max_distance_km = 10000  (practically unlimited with repeaters)
            bandwidth_gbps = 100

        "microwave":
            refractive_index = 1.0003
            all_weather = False  (rain fade affects reliability)
            max_distance_km = 80  (per hop, line-of-sight)
            bandwidth_gbps = 1

        "copper":
            refractive_index = 1.5
            all_weather = True
            max_distance_km = 0.1  (100 meters for Cat6)
            bandwidth_gbps = 10

    For each medium, check:
        1. Does the distance fit within max_distance_km?
        2. Does the propagation delay fit within max_delay_us?
        3. If require_all_weather is True, is all_weather True?

    Return a dict with:
        "recommended": str or None     -- name of the best medium (lowest
                                          delay among valid options), or
                                          None if nothing qualifies
        "candidates": list of dicts    -- all valid options with details:
            {
                "medium": str,
                "delay_us": float,       -- rounded to 2 decimal places
                "bandwidth_gbps": float,
                "all_weather": bool,
                "feasible": bool
            }
        "all_evaluated": list of dicts -- all media evaluated (including
                                          infeasible ones)
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 5: Serialization Delay
# =============================================================================

def exercise_5_serialization_delay(
    frame_size_bytes: int,
    link_speeds_gbps: list
) -> list:
    """
    Calculate the serialization delay (also called transmission delay)
    for putting a frame onto a link at different speeds.

    Serialization delay = frame_size_bits / link_speed_bps

    This matters in HFT because at 10 Gbps, a 64-byte frame takes
    ~51 ns to serialize, but at 1 Gbps it takes ~512 ns.

    Parameters:
        frame_size_bytes: size of the frame in bytes
        link_speeds_gbps: list of link speeds in Gbps

    Return a list of dicts, one per link speed:
        {
            "link_speed_gbps": float,
            "frame_size_bytes": int,
            "frame_size_bits": int,
            "serialization_ns": float,   -- rounded to 2 decimal places
            "serialization_us": float,   -- rounded to 4 decimal places
        }
    """
    # TODO: Implement this function
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_propagation_delay(distance_km: float, medium: str) -> dict:
    """Solution for Exercise 1."""
    indices = {
        "fiber": REFRACTIVE_INDEX_FIBER,
        "microwave": REFRACTIVE_INDEX_AIR,
        "copper": REFRACTIVE_INDEX_COPPER,
        "vacuum": 1.0,
    }
    if medium not in indices:
        raise ValueError(f"Unknown medium: {medium}. "
                         f"Choose from: {list(indices.keys())}")

    n = indices[medium]
    speed = SPEED_OF_LIGHT_VACUUM / n
    distance_m = distance_km * 1000
    delay_s = distance_m / speed
    delay_us = round(delay_s * 1e6, 2)

    return {
        "medium": medium,
        "distance_km": distance_km,
        "refractive_index": n,
        "speed_m_per_s": speed,
        "delay_seconds": delay_s,
        "delay_microseconds": delay_us,
    }


def solution_2_compare_routes(routes: list) -> list:
    """Solution for Exercise 2."""
    results = []
    for route in routes:
        info = solution_1_propagation_delay(
            route["distance_km"], route["medium"]
        )
        results.append({
            "name": route["name"],
            "distance_km": route["distance_km"],
            "medium": route["medium"],
            "delay_microseconds": info["delay_microseconds"],
        })

    results.sort(key=lambda r: r["delay_microseconds"])

    fastest = results[0]["delay_microseconds"]
    for i, r in enumerate(results):
        r["rank"] = i + 1
        r["delta_us"] = round(r["delay_microseconds"] - fastest, 2)

    return results


def solution_3_speed_in_medium(refractive_index: float) -> dict:
    """Solution for Exercise 3."""
    speed = SPEED_OF_LIGHT_VACUUM / refractive_index
    speed_km = speed / 1000
    pct = round((speed / SPEED_OF_LIGHT_VACUUM) * 100, 2)
    ns_per_m = round((1.0 / speed) * 1e9, 4)

    return {
        "refractive_index": refractive_index,
        "speed_m_per_s": speed,
        "speed_km_per_s": speed_km,
        "pct_of_c": pct,
        "ns_per_meter": ns_per_m,
    }


def solution_4_optimal_medium(
    distance_km: float,
    max_delay_us: float,
    require_all_weather: bool
) -> dict:
    """Solution for Exercise 4."""
    media = {
        "fiber": {
            "refractive_index": REFRACTIVE_INDEX_FIBER,
            "all_weather": True,
            "max_distance_km": 10000,
            "bandwidth_gbps": 100,
        },
        "microwave": {
            "refractive_index": REFRACTIVE_INDEX_AIR,
            "all_weather": False,
            "max_distance_km": 80,
            "bandwidth_gbps": 1,
        },
        "copper": {
            "refractive_index": REFRACTIVE_INDEX_COPPER,
            "all_weather": True,
            "max_distance_km": 0.1,
            "bandwidth_gbps": 10,
        },
    }

    all_evaluated = []
    candidates = []

    for name, props in media.items():
        speed = SPEED_OF_LIGHT_VACUUM / props["refractive_index"]
        delay_s = (distance_km * 1000) / speed
        delay_us = round(delay_s * 1e6, 2)

        distance_ok = distance_km <= props["max_distance_km"]
        delay_ok = delay_us <= max_delay_us
        weather_ok = (not require_all_weather) or props["all_weather"]
        feasible = distance_ok and delay_ok and weather_ok

        entry = {
            "medium": name,
            "delay_us": delay_us,
            "bandwidth_gbps": props["bandwidth_gbps"],
            "all_weather": props["all_weather"],
            "feasible": feasible,
        }
        all_evaluated.append(entry)
        if feasible:
            candidates.append(entry)

    candidates.sort(key=lambda c: c["delay_us"])
    recommended = candidates[0]["medium"] if candidates else None

    return {
        "recommended": recommended,
        "candidates": candidates,
        "all_evaluated": all_evaluated,
    }


def solution_5_serialization_delay(
    frame_size_bytes: int,
    link_speeds_gbps: list
) -> list:
    """Solution for Exercise 5."""
    frame_bits = frame_size_bytes * 8
    results = []

    for speed_gbps in link_speeds_gbps:
        speed_bps = speed_gbps * 1e9
        delay_s = frame_bits / speed_bps
        delay_ns = round(delay_s * 1e9, 2)
        delay_us = round(delay_s * 1e6, 4)

        results.append({
            "link_speed_gbps": speed_gbps,
            "frame_size_bytes": frame_size_bytes,
            "frame_size_bits": frame_bits,
            "serialization_ns": delay_ns,
            "serialization_us": delay_us,
        })

    return results


# =============================================================================
# Main -- Run and verify all solutions
# =============================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 3 Solutions: Physical Layer")
    print("=" * 60)

    # Solution 1
    print("\n--- Solution 1: Propagation Delay ---")
    for medium in ["fiber", "microwave", "copper", "vacuum"]:
        r = solution_1_propagation_delay(100.0, medium)
        print(f"  {medium:>10s}: {r['delay_microseconds']:>10.2f} us "
              f"(speed = {r['speed_m_per_s']:.2e} m/s)")

    # Solution 2
    print("\n--- Solution 2: Route Comparison (Chicago to NJ) ---")
    routes = [
        {"name": "Fiber via I-80", "distance_km": 1270, "medium": "fiber"},
        {"name": "Microwave direct", "distance_km": 1180, "medium": "microwave"},
        {"name": "Fiber direct path", "distance_km": 1200, "medium": "fiber"},
    ]
    comparison = solution_2_compare_routes(routes)
    for r in comparison:
        print(f"  #{r['rank']} {r['name']:>20s}: {r['delay_microseconds']:>8.2f} us "
              f"(+{r['delta_us']:.2f} us)")

    # Solution 3
    print("\n--- Solution 3: Speed in Medium ---")
    for n in [1.0, 1.0003, 1.468, 1.5]:
        info = solution_3_speed_in_medium(n)
        print(f"  n={n:>6.4f}: {info['pct_of_c']:>6.2f}% of c, "
              f"{info['ns_per_meter']:.4f} ns/m")

    # Solution 4
    print("\n--- Solution 4: Optimal Medium ---")
    # Short data center link
    r1 = solution_4_optimal_medium(0.05, 1.0, True)
    print(f"  50m data center link: recommend = {r1['recommended']}")

    # Long-haul with weather requirement
    r2 = solution_4_optimal_medium(500, 5000, True)
    print(f"  500km all-weather:    recommend = {r2['recommended']}")

    # Short microwave-eligible link
    r3 = solution_4_optimal_medium(50, 200, False)
    print(f"  50km no weather req:  recommend = {r3['recommended']}")

    # Solution 5
    print("\n--- Solution 5: Serialization Delay ---")
    speeds = [1, 10, 25, 40, 100]
    results = solution_5_serialization_delay(64, speeds)
    print("  64-byte frame serialization:")
    for r in results:
        print(f"    {r['link_speed_gbps']:>5.0f} Gbps: "
              f"{r['serialization_ns']:>8.2f} ns")

    print()
    results_jumbo = solution_5_serialization_delay(9000, speeds)
    print("  9000-byte jumbo frame serialization:")
    for r in results_jumbo:
        print(f"    {r['link_speed_gbps']:>5.0f} Gbps: "
              f"{r['serialization_ns']:>8.2f} ns "
              f"({r['serialization_us']:.4f} us)")

    print("\nAll solutions executed successfully.")
