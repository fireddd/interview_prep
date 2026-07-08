"""
Day 3: Physical Layer - Media, Wavelengths, and Propagation
===========================================================

Topics Covered:
    1. Physical media types (copper, fiber, microwave, millimeter wave)
    2. Copper cable categories (Cat5e, Cat6, Cat6a)
    3. Fiber optic types (single-mode vs multi-mode)
    4. Wavelengths and windows (850nm, 1310nm, 1550nm)
    5. Speed of light in different media (refractive index)
    6. Propagation delay calculation: latency = distance / speed
    7. Real-world HFT route latency analysis

=============================================================================
SECTION 1: COPPER CABLING
=============================================================================

Copper uses electrical signals over twisted-pair wires. Key categories:

    Category | Max Freq  | Max Speed  | Max Distance | Use Case
    ---------+-----------+------------+--------------+------------------
    Cat5e    | 100 MHz   | 1 Gbps     | 100m         | Legacy office
    Cat6     | 250 MHz   | 10 Gbps*   | 55m (10G)    | Data center short
    Cat6a    | 500 MHz   | 10 Gbps    | 100m         | Data center
    Cat7     | 600 MHz   | 10 Gbps    | 100m         | Shielded, niche
    Cat8     | 2000 MHz  | 25/40 Gbps | 30m          | Switch-to-switch

    * Cat6 supports 10 Gbps only up to 55m; 1 Gbps at 100m.

    Signal propagation in copper:
    - Speed ~ 2/3 * c (speed of light in vacuum)
    - Velocity factor: ~0.64 to 0.70 depending on insulation
    - Typical: ~200,000 km/s or ~200 m/us

    Limitations:
    - Susceptible to EMI (electromagnetic interference)
    - Crosstalk between pairs
    - Signal attenuation increases with frequency and distance
    - Not suitable for long-haul or high-density interconnects

    HFT relevance:
    - Used for short intra-rack connections (server to switch)
    - Cat6a for 10GbE within a cage
    - Being replaced by DAC (Direct Attach Copper) cables for
      short switch-to-NIC links (< 7m, lower latency than SFP+)

=============================================================================
SECTION 2: FIBER OPTIC CABLING
=============================================================================

Fiber uses light pulses through glass or plastic waveguides.

    Two major types:

    MULTI-MODE FIBER (MMF):
    +--------------------------------------------------+
    |  Core: 50um or 62.5um                            |
    |  +-----------+  +-----------+  +-----------+     |
    |  |  ~~~~~~~~ |  |  ~~~~~~  |  |  ~~~~    |     |
    |  |  ~  ~~~~  |  |  ~ ~~~  |  |  ~ ~~   |     |
    |  |  ~~~~~~~~ |  |  ~~~~~~  |  |  ~~~~    |     |
    |  +-----------+  +-----------+  +-----------+     |
    |   Multiple modes propagate at different angles    |
    |   -> Modal dispersion limits distance             |
    +--------------------------------------------------+
    - Wavelength: 850nm (OM3/OM4), sometimes 1300nm
    - Distance: 100m (10G OM3) to 550m (10G OM4)
    - Cheaper transceivers (VCSEL lasers)
    - Used inside data centers

    SINGLE-MODE FIBER (SMF):
    +--------------------------------------------------+
    |  Core: 8-10um                                    |
    |  +-----------+  +-----------+  +-----------+     |
    |  |     ---   |  |     ---  |  |     ---  |     |
    |  |     ---   |  |     ---  |  |     ---  |     |
    |  |     ---   |  |     ---  |  |     ---  |     |
    |  +-----------+  +-----------+  +-----------+     |
    |   Single mode = no modal dispersion               |
    |   -> Much longer distances possible               |
    +--------------------------------------------------+
    - Wavelength: 1310nm (O-band) or 1550nm (C-band)
    - Distance: up to 80km+ (with amplification: thousands of km)
    - More expensive transceivers (DFB/EML lasers)
    - Used for inter-DC, metro, and long-haul links

    Fiber Wavelength Windows:
    +-------+--------+-------+----------------------------+
    | Band  | Center | Loss  | Usage                      |
    +-------+--------+-------+----------------------------+
    | 850nm | O-band | High  | MMF, short reach, VCSEL    |
    | 1310nm| O-band | Med   | SMF, metro, lower cost     |
    | 1550nm| C-band | Low   | SMF, long-haul, DWDM      |
    +-------+--------+-------+----------------------------+

    Why 1550nm for long-haul:
    - Lowest attenuation in silica fiber (~0.2 dB/km)
    - Erbium-doped fiber amplifiers (EDFA) work at 1550nm
    - DWDM (Dense Wavelength Division Multiplexing) packs
      80+ channels in the C-band for massive bandwidth

=============================================================================
SECTION 3: MICROWAVE AND MILLIMETER WAVE (HFT-SPECIFIC)
=============================================================================

    MICROWAVE LINKS (6-42 GHz):
    - Travel at speed of light in AIR (~299,700 km/s)
    - Line-of-sight: requires tower-to-tower relay
    - Latency advantage over fiber: ~30-40% faster
      (fiber: ~200,000 km/s vs microwave: ~299,700 km/s)
    - Drawback: lower bandwidth (~100 Mbps to 1 Gbps)
    - Weather-sensitive (rain fade above ~10 GHz)

    MILLIMETER WAVE (60 GHz, 70-80 GHz):
    - Higher bandwidth than microwave
    - Shorter range per hop (rain/atmospheric absorption)
    - Used for last-mile or short-hop HFT links

    HFT Route: Chicago (CME) to New Jersey (NYSE/NASDAQ)
    +--------+                                    +---------+
    | Aurora |====================================| Mahwah  |
    | (CME)  |    ~1,145 km geodesic distance     | (NYSE)  |
    +--------+                                    +---------+
         Fiber: ~6.55 ms one-way (typical dark fiber route)
         Microwave: ~3.82 ms one-way (near geodesic)
         Theoretical minimum: ~3.82 ms (distance / c)

    Key firms operating microwave networks:
    - McKay Brothers / Quincy Data
    - Jump Trading (owned World Class Wireless)
    - Anova Technologies (now part of CME Group)

=============================================================================
SECTION 4: PROPAGATION DELAY CALCULATION
=============================================================================

    Fundamental formula:

        propagation_delay = distance / speed_of_signal

    where:
        speed_of_signal = c / refractive_index    (for fiber)
        speed_of_signal = c * velocity_factor     (for copper)
        speed_of_signal ~ c                       (for microwave/free space)

        c = 299,792,458 m/s (speed of light in vacuum)

    Signal path diagram:

    Sender ----[medium, distance d]----> Receiver

    t_prop = d / v

    where v depends on medium:
        Vacuum:      v = c                    = 299,792 km/s
        Air:         v ~ c                    ~ 299,700 km/s
        Fiber:       v = c / n   (n ~ 1.468)  ~ 204,190 km/s
        Copper:      v = c * VF  (VF ~ 0.66)  ~ 197,863 km/s

    One-way vs Round-trip:
        RTT = 2 * t_prop  (assuming symmetric path)

=============================================================================
INTERVIEW Q&A
=============================================================================

Q1: Why do HFT firms use microwave links instead of fiber for
    market data between Chicago and New York?

A1: Microwave signals travel through air at nearly the speed of light
    in vacuum (~299,700 km/s), while light in fiber travels at only
    ~204,000 km/s due to the refractive index of glass (~1.468).
    This gives microwave a ~32% speed advantage. For the Chicago-NY
    route (~1,145 km geodesic), this translates to roughly 2.7ms
    less one-way latency. In HFT, that difference determines who
    captures arbitrage opportunities. The tradeoff is bandwidth:
    microwave carries ~100 Mbps vs fiber's 100+ Gbps, but market
    data messages are small (a few hundred bytes), so bandwidth
    is not the bottleneck -- latency is.

Q2: Calculate the theoretical minimum one-way latency between
    the CME data center in Aurora, IL and NYSE in Mahwah, NJ.

A2: Geodesic distance: ~1,145 km
    Speed of light in vacuum: 299,792 km/s
    Minimum latency = 1,145 / 299,792 = ~3.82 ms
    In practice, microwave achieves ~3.9-4.0 ms (towers are not
    perfectly on the geodesic), and fiber routes are longer due
    to following roads/railways, typically ~1,400-1,600 km,
    giving ~6.5-8.0 ms one-way.

Q3: What is the refractive index and why does it matter for
    fiber optic latency?

A3: The refractive index (n) of a material determines how much
    slower light travels compared to vacuum: v = c/n.
    For standard silica fiber, n ~ 1.468, so light travels at
    about 204,190 km/s -- roughly 68% of vacuum speed.
    Lower refractive index = faster propagation. Hollow-core
    fiber (air-filled) has n ~ 1.0003, approaching vacuum speed.
    This is an active area of research for HFT applications.

Q4: A trading firm has co-location at both CME (Aurora, IL) and
    BATS (Secaucus, NJ). The fiber route is 1,400 km. What is
    the expected one-way fiber latency? What if they switch to
    microwave with a geodesic path of 1,150 km?

A4: Fiber: 1,400 km / 204,190 km/s = 6.86 ms
    Microwave: 1,150 km / 299,700 km/s = 3.84 ms
    Savings: 6.86 - 3.84 = 3.02 ms one-way
    Round-trip savings: ~6.04 ms
    This is enormous in HFT -- typical race conditions are
    decided in single-digit microseconds, let alone milliseconds.

Q5: What is hollow-core fiber and why is it relevant to HFT?

A5: Hollow-core fiber guides light through an air-filled core
    (rather than solid glass), so the refractive index approaches
    1.0 instead of 1.468. This means light travels ~47% faster
    than in standard fiber, approaching microwave latency but
    with fiber's bandwidth (100+ Gbps). Firms like IEX
    famously used coiled fiber to ADD latency (speed bump),
    while HFT firms pursue hollow-core to REDUCE it.

Q6: Why is Cat6a preferred over Cat5e in modern data center
    co-location environments?

A6: Cat6a supports 10 Gbps at full 100m reach (vs Cat5e at 1 Gbps).
    In co-lo, the link between the server NIC and the exchange
    switch might be very short (< 10m), but Cat6a provides the
    bandwidth headroom. For the shortest links (< 3m), DAC
    (Direct Attach Copper) twinax cables are preferred as they
    bypass the transceiver, reducing latency by ~100-200 ns
    compared to SFP+ transceivers with fiber.

Q7: What limits the maximum distance of multi-mode fiber?

A7: Modal dispersion. In MMF, different light modes (paths)
    travel different distances through the core, arriving at
    different times. This spreads the pulse and limits the
    bit rate x distance product. At 10 Gbps:
    - OM3 (50um): 300m
    - OM4 (50um): 550m
    - OM5 (50um): 550m (optimized for short-wavelength WDM)
    Single-mode fiber avoids this entirely by supporting
    only one mode, enabling distances of 10-80+ km.
"""

import math


# ===========================================================================
# Constants
# ===========================================================================

C_VACUUM = 299_792_458          # Speed of light in vacuum (m/s)
C_VACUUM_KM = C_VACUUM / 1000  # km/s

# Refractive indices
N_VACUUM = 1.0
N_AIR = 1.000293
N_SILICA_FIBER = 1.468          # Standard single-mode fiber (typical)
N_HOLLOW_CORE = 1.003           # Hollow-core fiber (approximate)

# Copper velocity factors
VF_CAT5E = 0.64
VF_CAT6 = 0.65
VF_CAT6A = 0.66

# Real-world routes (approximate distances in km)
ROUTES = {
    "Chicago-NY (fiber)": {"distance_km": 1_400, "medium": "fiber"},
    "Chicago-NY (microwave)": {"distance_km": 1_150, "medium": "microwave"},
    "Chicago-NY (geodesic)": {"distance_km": 1_145, "medium": "vacuum"},
    "London-Frankfurt (fiber)": {"distance_km": 750, "medium": "fiber"},
    "London-Frankfurt (microwave)": {"distance_km": 637, "medium": "microwave"},
    "London-Frankfurt (geodesic)": {"distance_km": 635, "medium": "vacuum"},
    "Tokyo-Shanghai (fiber)": {"distance_km": 2_100, "medium": "fiber"},
    "NY-London (subsea fiber)": {"distance_km": 6_600, "medium": "fiber"},
}


def speed_in_medium(medium: str) -> float:
    """Return signal propagation speed in m/s for a given medium."""
    if medium == "vacuum":
        return C_VACUUM
    elif medium == "air" or medium == "microwave":
        return C_VACUUM / N_AIR
    elif medium == "fiber":
        return C_VACUUM / N_SILICA_FIBER
    elif medium == "hollow_core_fiber":
        return C_VACUUM / N_HOLLOW_CORE
    elif medium == "copper_cat5e":
        return C_VACUUM * VF_CAT5E
    elif medium == "copper_cat6":
        return C_VACUUM * VF_CAT6
    elif medium == "copper_cat6a":
        return C_VACUUM * VF_CAT6A
    else:
        raise ValueError(f"Unknown medium: {medium}")


def propagation_delay_us(distance_m: float, medium: str) -> float:
    """Calculate one-way propagation delay in microseconds."""
    speed = speed_in_medium(medium)
    return (distance_m / speed) * 1_000_000  # convert seconds to us


def propagation_delay_ms(distance_km: float, medium: str) -> float:
    """Calculate one-way propagation delay in milliseconds."""
    distance_m = distance_km * 1000
    speed = speed_in_medium(medium)
    return (distance_m / speed) * 1000  # convert seconds to ms


# ===========================================================================
# DEMO 1: Propagation Delay for Different Media Types
# ===========================================================================

def demo_propagation_delay():
    """Calculate and compare propagation delay across media types."""
    print("=" * 60)
    print("DEMO 1: PROPAGATION DELAY FOR DIFFERENT MEDIA TYPES")
    print("=" * 60)

    distance_m = 1000  # 1 km
    media = [
        ("Vacuum", "vacuum"),
        ("Air / Microwave", "microwave"),
        ("Hollow-core fiber", "hollow_core_fiber"),
        ("Single-mode fiber (silica)", "fiber"),
        ("Copper Cat6a", "copper_cat6a"),
        ("Copper Cat5e", "copper_cat5e"),
    ]

    print(f"\nDistance: {distance_m} m ({distance_m/1000:.1f} km)\n")
    print(f"  {'Medium':<30} {'Speed (km/s)':>12} {'Delay (us)':>12}"
          f" {'% of c':>8}")
    print("  " + "-" * 66)

    for name, medium in media:
        speed = speed_in_medium(medium)
        delay = propagation_delay_us(distance_m, medium)
        pct_c = (speed / C_VACUUM) * 100
        print(f"  {name:<30} {speed/1000:>12,.1f} {delay:>12.3f}"
              f" {pct_c:>7.2f}%")

    print()
    # Show the latency penalty of each medium relative to vacuum
    vacuum_delay = propagation_delay_us(distance_m, "vacuum")
    print("  Latency penalty relative to vacuum (per km):")
    for name, medium in media[1:]:
        delay = propagation_delay_us(distance_m, medium)
        penalty = delay - vacuum_delay
        print(f"    {name:<30} +{penalty:.3f} us/km")
    print()


# ===========================================================================
# DEMO 2: Copper vs Fiber vs Microwave Latency Comparison
# ===========================================================================

def demo_copper_fiber_microwave():
    """Compare latency across copper, fiber, and microwave for various distances."""
    print("=" * 60)
    print("DEMO 2: COPPER vs FIBER vs MICROWAVE LATENCY")
    print("=" * 60)

    distances_m = [1, 10, 100, 1_000, 10_000, 100_000]
    media_compare = [
        ("Copper (Cat6a)", "copper_cat6a"),
        ("Fiber (SMF)", "fiber"),
        ("Microwave", "microwave"),
    ]

    print(f"\n  {'Distance':<12}", end="")
    for name, _ in media_compare:
        print(f" {name:>18}", end="")
    print(f" {'Fiber-MW diff':>14}")
    print("  " + "-" * 68)

    for dist in distances_m:
        if dist < 1000:
            label = f"{dist} m"
        else:
            label = f"{dist/1000:.0f} km"
        print(f"  {label:<12}", end="")

        delays = {}
        for name, medium in media_compare:
            delay = propagation_delay_us(dist, medium)
            delays[name] = delay
            if delay < 1:
                print(f" {delay*1000:>15.1f} ns", end="")
            else:
                print(f" {delay:>15.3f} us", end="")

        # Show fiber vs microwave difference
        diff = delays["Fiber (SMF)"] - delays["Microwave"]
        if diff < 1:
            print(f" {diff*1000:>11.1f} ns", end="")
        else:
            print(f" {diff:>11.3f} us", end="")
        print()

    print("""
  Key observations:
  - At 1m (intra-rack), differences are < 2 ns -- negligible
  - At 100m (intra-DC), fiber vs microwave differs by ~160 ns
  - At 100 km (inter-DC), fiber vs microwave differs by ~160 us
  - The percentage difference is constant (~32%), but absolute
    value grows linearly with distance
  - For HFT, the crossover where microwave matters is inter-DC
    distances (tens of km and beyond)
""")


# ===========================================================================
# DEMO 3: Speed of Light in Different Media (Refractive Index)
# ===========================================================================

def demo_refractive_index():
    """Explore how refractive index affects signal speed."""
    print("=" * 60)
    print("DEMO 3: SPEED OF LIGHT AND REFRACTIVE INDEX")
    print("=" * 60)

    materials = [
        ("Vacuum", 1.0),
        ("Air (STP)", 1.000293),
        ("Hollow-core fiber", 1.003),
        ("Water", 1.333),
        ("Silica glass (fiber)", 1.468),
        ("Dense flint glass", 1.66),
        ("Diamond", 2.417),
    ]

    print(f"\n  c (vacuum) = {C_VACUUM:,} m/s")
    print(f"             = {C_VACUUM_KM:,.1f} km/s\n")
    print(f"  {'Material':<25} {'n':>6} {'Speed (km/s)':>14}"
          f" {'% of c':>8} {'us/km':>8}")
    print("  " + "-" * 65)

    for name, n in materials:
        speed = C_VACUUM / n
        pct = (speed / C_VACUUM) * 100
        us_per_km = 1_000_000 / (speed / 1000)  # us per km
        print(f"  {name:<25} {n:>6.3f} {speed/1000:>14,.1f}"
              f" {pct:>7.2f}% {us_per_km:>7.3f}")

    print("""
  HFT insight: The refractive index of standard fiber (1.468)
  means every kilometer of fiber adds ~4.90 us of one-way delay,
  vs ~3.34 us/km for microwave through air.

  Hollow-core fiber (n ~ 1.003) would achieve ~3.34 us/km,
  matching microwave speed while providing fiber bandwidth.
  This technology is being actively developed and deployed
  for latency-critical financial networks.
""")

    # Show hollow-core vs standard fiber savings for a realistic route
    route_km = 1_145  # Chicago-NY geodesic
    standard_ms = propagation_delay_ms(route_km, "fiber")
    hollow_ms = propagation_delay_ms(route_km, "hollow_core_fiber")
    savings_ms = standard_ms - hollow_ms
    print(f"  Example: Chicago-NY ({route_km} km geodesic)")
    print(f"    Standard fiber: {standard_ms:.3f} ms one-way")
    print(f"    Hollow-core:    {hollow_ms:.3f} ms one-way")
    print(f"    Savings:        {savings_ms:.3f} ms ({savings_ms*1000:.0f} us)")
    print()


# ===========================================================================
# DEMO 4: Real-World Route Latency Analysis
# ===========================================================================

def demo_real_world_routes():
    """Calculate latency for actual HFT-relevant routes."""
    print("=" * 60)
    print("DEMO 4: REAL-WORLD HFT ROUTE LATENCY ANALYSIS")
    print("=" * 60)
    print()

    # Group routes by corridor
    corridors = {}
    for name, info in ROUTES.items():
        corridor = name.split(" (")[0]
        if corridor not in corridors:
            corridors[corridor] = []
        corridors[corridor].append((name, info))

    for corridor, routes in corridors.items():
        print(f"  {corridor}:")
        print(f"  {'Route':<40} {'Dist (km)':>10} {'1-way (ms)':>12}"
              f" {'RTT (ms)':>10}")
        print("  " + "-" * 76)

        delays = {}
        for name, info in routes:
            d_km = info["distance_km"]
            medium = info["medium"]
            delay = propagation_delay_ms(d_km, medium)
            rtt = 2 * delay
            delays[name] = delay
            label = name.split("(")[1].rstrip(")")
            print(f"  {name:<40} {d_km:>10,} {delay:>12.3f}"
                  f" {rtt:>10.3f}")

        # Show savings if multiple routes exist
        if len(routes) > 1:
            sorted_routes = sorted(delays.items(), key=lambda x: x[1])
            fastest = sorted_routes[0]
            slowest = sorted_routes[-1]
            savings = slowest[1] - fastest[1]
            print(f"  -> Fastest vs slowest savings: {savings:.3f} ms"
                  f" one-way ({savings*1000:.0f} us)")
        print()

    # Special analysis: what does microsecond-level savings mean?
    print("  PERSPECTIVE: What do these latency differences mean?")
    print("  " + "-" * 56)

    chi_ny_fiber = propagation_delay_ms(1_400, "fiber")
    chi_ny_mw = propagation_delay_ms(1_150, "microwave")
    diff_ms = chi_ny_fiber - chi_ny_mw
    diff_us = diff_ms * 1000

    print(f"  Chicago-NY fiber vs microwave: {diff_us:.0f} us one-way")
    print(f"  In that time, a 10 GHz processor executes"
          f" {diff_us * 10_000:.0f} cycles")
    print(f"  A market moving at $0.01/ms means ${diff_ms * 0.01:.6f}"
          f" of price movement")
    print(f"  For 1M shares at that price movement:"
          f" ${diff_ms * 0.01 * 1_000_000:.2f}")
    print()


# ===========================================================================
# DEMO 5: Bandwidth-Distance Product for Different Media
# ===========================================================================

def demo_bandwidth_distance_product():
    """Analyze the bandwidth-distance product for various media types."""
    print("=" * 60)
    print("DEMO 5: BANDWIDTH-DISTANCE PRODUCT")
    print("=" * 60)

    print("""
  The bandwidth-distance product (BDP_media) characterizes a medium's
  capacity: it is the maximum achievable (bandwidth x distance) in
  MHz*km or Gbps*km. A higher BDP_media means the medium can support
  higher data rates over longer distances.

  This is distinct from the network bandwidth-delay product (BDP)
  covered in Day 4.
""")

    media_specs = [
        # (name, max_bandwidth_gbps, max_distance_m, notes)
        ("Copper Cat5e", 1, 100, "Twisted pair, 100 MHz"),
        ("Copper Cat6", 10, 55, "Twisted pair, 250 MHz"),
        ("Copper Cat6a", 10, 100, "Shielded, 500 MHz"),
        ("Copper Cat8", 40, 30, "Shielded, 2 GHz"),
        ("DAC Twinax", 25, 5, "Direct attach, passive"),
        ("MMF OM3 (850nm)", 10, 300, "50um core, VCSEL"),
        ("MMF OM4 (850nm)", 10, 550, "50um core, VCSEL"),
        ("SMF OS2 (1310nm)", 10, 10_000, "9um core, DFB laser"),
        ("SMF OS2 (1550nm)", 100, 40_000, "9um core, coherent"),
        ("Microwave", 1, 50_000, "Line-of-sight, per hop ~1G"),
    ]

    print(f"  {'Medium':<22} {'BW (Gbps)':>10} {'Dist (m)':>10}"
          f" {'BDP (Gbps*km)':>14} {'Notes':<25}")
    print("  " + "-" * 85)

    for name, bw, dist, notes in media_specs:
        bdp = bw * (dist / 1000)  # Gbps * km
        print(f"  {name:<22} {bw:>10} {dist:>10,}"
              f" {bdp:>14.1f} {notes:<25}")

    print("""
  Key observations:
  - Single-mode fiber dominates: 100 Gbps * 40 km = 4,000,000 Gbps*km
  - Copper has very limited BDP, suitable only for intra-rack
  - DAC cables sacrifice distance for minimal latency (no transceiver)
  - Microwave sacrifices bandwidth for speed (latency advantage)

  HFT tradeoff matrix:
    Need lowest latency, any distance -> Microwave / Hollow-core fiber
    Need lowest latency, < 7m         -> DAC twinax
    Need high bandwidth, < 500m       -> MMF OM4
    Need high bandwidth, any distance -> SMF with coherent optics
""")

    # Calculate bits in flight for each medium at max capacity
    print("  Bits 'in flight' at maximum bandwidth and distance:")
    print(f"  {'Medium':<22} {'Bits in flight':>18} {'Bytes':>14}")
    print("  " + "-" * 58)
    for name, bw, dist, _ in media_specs:
        speed = speed_in_medium("fiber") if "fiber" in name.lower() or \
            "MMF" in name or "SMF" in name else \
            speed_in_medium("microwave") if "Micro" in name else \
            speed_in_medium("copper_cat6a")
        delay_s = dist / speed
        bits_in_flight = bw * 1e9 * delay_s
        bytes_in_flight = bits_in_flight / 8
        if bits_in_flight > 1e6:
            print(f"  {name:<22} {bits_in_flight:>14,.0f} b"
                  f" {bytes_in_flight:>11,.0f} B")
        else:
            print(f"  {name:<22} {bits_in_flight:>14,.0f} b"
                  f" {bytes_in_flight:>11,.0f} B")
    print()


# ===========================================================================
# MAIN
# ===========================================================================

if __name__ == "__main__":
    print()
    print("=" * 60)
    print("  DAY 3: PHYSICAL LAYER - MEDIA, WAVELENGTHS,")
    print("         AND PROPAGATION")
    print("=" * 60)
    print()

    demo_propagation_delay()
    demo_copper_fiber_microwave()
    demo_refractive_index()
    demo_real_world_routes()
    demo_bandwidth_distance_product()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
  1. SPEED OF LIGHT IS THE ULTIMATE LIMIT
     - Vacuum: 299,792 km/s, fiber: ~204,190 km/s, copper: ~198,000 km/s
     - No signal can exceed c; the medium only makes it slower
     - Latency = distance / speed -- simple but fundamental

  2. FIBER IS FAST BUT NOT FASTEST
     - Standard silica fiber has n = 1.468, so light travels at 68% of c
     - Microwave through air travels at ~99.97% of c
     - This ~32% speed difference drives HFT microwave networks

  3. MEDIUM SELECTION IS A TRADEOFF
     - Copper: cheap, short range, moderate bandwidth
     - MMF: moderate cost, medium range (< 550m), high bandwidth
     - SMF: expensive transceivers, long range, highest bandwidth
     - Microwave: lowest latency, limited bandwidth, weather-dependent
     - DAC: lowest latency for very short links (< 7m)

  4. HFT LATENCY OPTIMIZATION HIERARCHY
     - Co-location (distance -> 0): eliminates propagation delay
     - Microwave links: ~32% faster than fiber for inter-DC
     - Hollow-core fiber: approaching microwave speed with fiber BW
     - DAC cables: eliminates transceiver latency for intra-rack
     - Kernel bypass (DPDK/FPGA): covered in later sessions

  5. EVERY NANOSECOND COUNTS
     - 1 meter of fiber adds ~4.9 ns of latency
     - 1 meter of copper adds ~5.1 ns
     - Even cable routing within a rack matters at the ns level
     - Co-lo cage placement relative to the exchange matching
       engine can mean meters of cable = tens of nanoseconds
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - High Performance Browser Networking (Grigorik) — Primer on Latency and
#   Bandwidth: speed of light in fiber, propagation delay, and why distance
#   dominates HFT latency — https://hpbn.co/primer-on-latency-and-bandwidth/
# - The FOA — Understanding Wavelengths in Fiber Optics: the 850/1310/1550 nm
#   windows, attenuation per km, and single-mode vs multimode —
#   https://www.thefoa.org/tech/wavelength.htm
# =============================================================================
