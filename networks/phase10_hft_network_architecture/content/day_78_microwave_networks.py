"""
Day 78: Microwave Networks
==========================

Topics Covered:
    1. Why Microwave for HFT (speed-of-light advantage, latency arbitrage)
    2. Physics of Microwave Transmission (line-of-sight, Fresnel zones, link budget)
    3. Millimeter Wave (60 GHz, E-band 70-80 GHz, oxygen absorption)
    4. Network Architecture (tower placement, hop chains, redundant paths)
    5. Weather and Reliability (rain fade, availability targets, fiber failover)

=============================================================================
SECTION 1: WHY MICROWAVE FOR HFT
=============================================================================

The fundamental advantage of microwave for HFT is physics: electromagnetic
waves travel at the speed of light in a vacuum (~299,792 km/s). In fiber
optic cable, light is slowed by the refractive index of glass to roughly
0.67c (~200,861 km/s). Microwave through air travels at approximately
0.997c (~299,093 km/s) -- a 49% speed advantage over fiber.

    Speed-of-Light Comparison:
    ---------------------------------------------------------------
    | Medium          | Speed       | Fraction of c | Relative    |
    |-----------------|-------------|---------------|-------------|
    | Vacuum          | 299,792 km/s| 1.000c        | baseline    |
    | Air (microwave) | 299,093 km/s| 0.997c        | ~0.3% loss  |
    | Fiber optic     | 200,861 km/s| 0.670c        | ~33% loss   |
    ---------------------------------------------------------------

    But it gets worse for fiber: cables cannot follow straight-line paths.
    They follow roads, railways, and rights-of-way, adding 20-40% extra
    distance. Microwave links travel point-to-point in straight lines.

    Chicago (CME) to New Jersey (NYSE/NASDAQ) Latency Comparison:

        FIBER PATH (~1,350 km actual cable length):
        ============================================
        CME Aurora ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~> Mahwah/Carteret
              (follows I-80, curves around terrain)
              One-way latency: ~6.55 ms (fiber best case)

        MICROWAVE PATH (~1,180 km straight line):
        ============================================
        CME Aurora ---o---o---o---o---o---o---o---o---> Mahwah
                  tower tower tower tower tower tower
              One-way latency: ~3.94 ms (microwave)

        ADVANTAGE: ~2.61 ms one-way / ~5.22 ms round-trip

    [HFT Note] A 2.6 ms one-way advantage is enormous in HFT. At typical
    HFT order rates, this represents thousands of trading opportunities
    per day where the microwave-connected firm sees the price change first
    and can act before the fiber-connected competitor even receives the
    market data.

    The latency arbitrage opportunity between CME (Chicago) and
    NYSE/NASDAQ (New Jersey) drove the construction of multiple competing
    microwave networks starting around 2010. Firms like Jump Trading
    (World Class Wireless), Virtu Financial, and McKay Brothers built
    private microwave networks costing tens of millions of dollars.


=============================================================================
SECTION 2: PHYSICS OF MICROWAVE TRANSMISSION
=============================================================================

Line-of-Sight Requirement:
    Microwave links require an unobstructed straight-line path between
    transmitter and receiver. The Earth's curvature limits single-hop
    distances. At sea level, the radio horizon for a tower of height h
    (in meters) is approximately:

        d (km) = 4.12 * sqrt(h)

    For two towers of heights h1 and h2:

        max_distance = 4.12 * (sqrt(h1) + sqrt(h2))

    Example: Two 60-meter towers -> 4.12 * (7.75 + 7.75) = 63.8 km max

Fresnel Zone Clearance:
    Even with line-of-sight, the microwave beam spreads out and requires
    a clearance zone called the Fresnel zone. The first Fresnel zone
    radius at the midpoint of a link is:

        r1 = 17.32 * sqrt(d / (4 * f))

    where d = distance in km, f = frequency in GHz, r1 = radius in meters.

    At least 60% of the first Fresnel zone must be clear of obstacles
    for reliable transmission. At 100% clearance, the link behaves as
    if in free space (no additional diffraction loss).

    Fresnel Zone vs Frequency (at 50 km link distance):
    ---------------------------------------------------------------
    | Frequency | 1st Fresnel Radius | 60% Clearance Required     |
    |-----------|--------------------|-----------------------------|
    | 6 GHz     | 15.8 m             | 9.5 m                      |
    | 11 GHz    | 11.7 m             | 7.0 m                      |
    | 18 GHz    | 9.1 m              | 5.5 m                      |
    | 23 GHz    | 8.1 m              | 4.8 m                      |
    | 38 GHz    | 6.3 m              | 3.8 m                      |
    ---------------------------------------------------------------

    Higher frequencies have smaller Fresnel zones, meaning less tower
    height is needed, but they suffer more from rain attenuation.

Frequency Bands and Characteristics:
    ---------------------------------------------------------------
    | Band      | Freq Range | Typical Use    | Rain   | Bandwidth |
    |-----------|------------|----------------|--------|-----------|
    | C-band    | 4-8 GHz    | Long haul      | Low    | Moderate  |
    | X-band    | 8-12 GHz   | Medium haul    | Low    | Moderate  |
    | Ku-band   | 12-18 GHz  | Medium haul    | Medium | Good      |
    | K-band    | 18-27 GHz  | Short-medium   | High   | Good      |
    | Ka-band   | 27-40 GHz  | Short haul     | High   | High      |
    | V-band    | 40-75 GHz  | Very short     | V.High | V.High    |
    | E-band    | 60-90 GHz  | Urban/short    | V.High | V.High    |
    ---------------------------------------------------------------

Link Budget:
    A microwave link budget accounts for all gains and losses:

        Received Power = Tx Power + Tx Antenna Gain + Rx Antenna Gain
                         - Free Space Path Loss - Atmospheric Loss
                         - Rain Fade Margin - Equipment Losses

    Free Space Path Loss (dB):
        FSPL = 20*log10(d) + 20*log10(f) + 92.45
        where d = distance in km, f = frequency in GHz

    [HFT Note] HFT microwave systems optimize for minimum latency, not
    maximum throughput. They typically carry only market data and order
    messages (small payloads), so bandwidth is less critical than raw
    propagation speed. Equipment processing delay at each relay tower
    (typically 3-5 microseconds per hop for modern systems) is a key
    differentiator between competing networks.


=============================================================================
SECTION 3: MILLIMETER WAVE (60 GHz AND E-BAND 70-80 GHz)
=============================================================================

Millimeter wave (mmWave) refers to frequencies above 30 GHz, with two
bands of particular interest for HFT:

    60 GHz (V-band):
        - Unlicensed in many jurisdictions (easy deployment)
        - Severe oxygen absorption (~15 dB/km attenuation)
        - Limits practical range to 1-2 km
        - Very high bandwidth (up to 9 GHz channel width)
        - Used for short "last mile" links (e.g., datacenter-to-tower)

    70-80 GHz (E-band):
        - Licensed but with light-touch regime in most countries
        - Lower atmospheric absorption than 60 GHz (~0.5 dB/km clear air)
        - Practical range: 3-5 km (up to 10 km with large antennas)
        - Channel widths of 250 MHz to 5 GHz
        - Highly directional (pencil beam), low interference

    Atmospheric Absorption by Frequency:

        Attenuation
        (dB/km)
        20 |              *
           |             * *         <-- 60 GHz O2 peak
        15 |            *   *
           |           *     *
        10 |          *       *
           |         *         *
         5 |    *   *           *     *
           |   * * *             *   * *    <-- 120 GHz peak
         1 |--*---*---------*----*--*---*-------
           0  20  40  60  80  100  120  140  (GHz)

    Comparison for HFT Applications:
    ---------------------------------------------------------------
    | Parameter          | Traditional MW  | 60 GHz   | E-band     |
    |--------------------|-----------------|----------|------------|
    | Frequency          | 6-42 GHz        | 57-64 GHz| 71-86 GHz  |
    | Typical range      | 30-80 km        | 1-2 km   | 3-10 km    |
    | Bandwidth          | 7-56 MHz        | Up to 9G | 250M-5 GHz |
    | Rain sensitivity   | Low-High        | High     | Very High  |
    | Licensing          | Required        | Unlicensed| Light     |
    | Antenna size       | 0.3-3.6 m       | 0.1-0.3m | 0.15-0.6m |
    | Processing delay   | 3-5 us/hop      | 1-3 us   | 1-3 us    |
    | HFT use case       | Long-haul links | DC links | Urban hops |
    ---------------------------------------------------------------

    [HFT Note] E-band links are increasingly used for "last-mile"
    connections between colocation facilities and microwave tower sites.
    Their short range means more hops for a given route, but the very
    low processing delay of modern E-band radios (1-2 us) partially
    offsets this. The key advantage is massive bandwidth -- useful for
    carrying full market data feeds alongside low-latency order flow.


=============================================================================
SECTION 4: NETWORK ARCHITECTURE
=============================================================================

Tower Placement and Hop Design:
    A microwave network is a chain of relay towers, each receiving the
    signal from the previous tower, amplifying and retransmitting it to
    the next. The goal is to minimize total path length (and thus
    latency) while maintaining reliable links.

    Typical hop distances:
        - Long-haul (6-11 GHz): 50-80 km per hop
        - Medium-haul (18-23 GHz): 20-40 km per hop
        - Short-haul (38+ GHz): 5-15 km per hop

    Per-hop relay delay: 3-5 microseconds (modern digital regeneration)

    Chicago (Aurora, IL) to New Jersey (Mahwah, NJ) Route:

        CME            Tower    Tower    Tower    Tower
        Aurora    T1    T2       T3       T4       T5
        [====]---[||]--[||]----[||]----[||]----[||]
          |      65km   58km    72km    60km    55km
          |
          |   T6       T7       T8       T9       T10
          +--[||]----[||]----[||]----[||]----[||]
              48km    63km    70km    52km    45km
                                               |
              T11      T12      T13      T14   |   NYSE
              [||]----[||]----[||]----[||]------+  Mahwah
               40km    55km    68km    47km       [====]

        Total straight-line distance: ~1,180 km
        Total microwave path (sum of hops): ~1,210 km
        Number of hops: ~18-22 (varies by network)
        Per-hop relay delay: ~4 us
        Total relay delay: ~80 us (20 hops x 4 us)
        Propagation delay: ~4,043 us (1,210 km / 299,093 km/s)
        Total one-way latency: ~4,123 us (~4.12 ms)

    Redundant Path Design:
        +------ Primary Path (optimized for latency) ------+
        |                                                    |
      [CME] ---- A ---- B ---- C ---- D ---- E ---- F --- [NYSE]
        |                                                    |
        +- G -- H -- I -- J -- K -- L -- M -- N -- O -- P --+
        |                                                    |
        +========= Fiber Backup (higher latency) ===========+

    Three tiers of connectivity:
        1. Primary microwave: lowest latency, weather-dependent
        2. Secondary microwave: alternate tower path, slightly longer
        3. Fiber backup: always available, higher latency (~6.5 ms)

    [HFT Note] The most competitive HFT firms maintain at least two
    independent microwave paths plus fiber backup. The primary path is
    optimized for absolute minimum latency. The secondary path provides
    diversity against localized weather events. Fiber is the "carrier
    of last resort" used during severe widespread storms.


=============================================================================
SECTION 5: WEATHER AND RELIABILITY
=============================================================================

Rain Fade Modeling (ITU-R P.838):
    Rain is the primary cause of signal degradation for microwave links.
    The specific attenuation (dB/km) due to rain is modeled as:

        gamma_R = k * R^alpha

    where R = rain rate (mm/hr), and k, alpha are frequency-dependent
    coefficients defined in ITU-R P.838.

    Rain Attenuation by Frequency and Rain Rate:
    ---------------------------------------------------------------
    | Frequency | 5 mm/hr  | 25 mm/hr | 50 mm/hr  | 100 mm/hr   |
    |           | (light)  | (moderate)| (heavy)   | (downpour)  |
    |-----------|----------|----------|-----------|-------------|
    | 6 GHz     | 0.01     | 0.08     | 0.18      | 0.42 dB/km  |
    | 11 GHz    | 0.04     | 0.30     | 0.72      | 1.70 dB/km  |
    | 18 GHz    | 0.12     | 0.91     | 2.13      | 4.88 dB/km  |
    | 23 GHz    | 0.19     | 1.41     | 3.26      | 7.35 dB/km  |
    | 38 GHz    | 0.41     | 2.91     | 6.52      | 14.1 dB/km  |
    | 60 GHz    | 0.73     | 4.86     | 10.5      | 22.0 dB/km  |
    | 80 GHz    | 0.97     | 6.22     | 13.2      | 27.1 dB/km  |
    ---------------------------------------------------------------

    Values are approximate using ITU-R P.838-3 coefficients.

Availability Targets:
    Availability is the percentage of time the link is operational:
    ---------------------------------------------------------------
    | Availability | Downtime/year  | HFT Suitability              |
    |--------------|----------------|-------------------------------|
    | 99.9%        | 8.77 hours     | Unacceptable for primary      |
    | 99.99%       | 52.6 minutes   | Minimum for HFT               |
    | 99.999%      | 5.26 minutes   | Target for critical HFT       |
    | 99.9999%     | 31.5 seconds   | Achievable with full diversity |
    ---------------------------------------------------------------

    [HFT Note] A 99.99% availability link with fiber backup means the
    firm trades on microwave for ~99.99% of the time and falls back to
    fiber for ~53 minutes per year. During those 53 minutes, the firm
    loses its latency edge but remains connected. The critical metric
    is how FAST the failover happens -- target under 100 microseconds
    for the switch from microwave to fiber.

Automatic Failover Architecture:

        Microwave    +------------+    Microwave
        Primary  --->| SWITCH /   |<--- Secondary
                     | ARBITER    |
        Fiber    --->| (FPGA)     |---> To Trading Engine
                     +------------+
                       |
                       | Monitors:
                       |  - Signal strength (RSSI)
                       |  - Bit error rate (BER)
                       |  - Packet loss
                       |  - Latency deviation

    The arbiter continuously monitors link quality on all paths and
    switches to the best available path with sub-100-us latency. If
    primary microwave degrades (BER > threshold), it instantly
    switches to secondary microwave or fiber.

Signal Degradation Curve Example (23 GHz, 50 km link):

    Signal
    Margin (dB)
    40 |********
       |        ***
    30 |           ***
       |              **
    20 |                **        <-- Fade margin threshold
       |                  **
    10 |                    **
       |                      **
     0 |.........................**..  <-- Link failure
       +---+----+----+----+----+----
       0   10   20   30   50   100   Rain rate (mm/hr)


=============================================================================
SECTION 6: HFT INTERVIEW Q&A
=============================================================================

Q1: Why is microwave faster than fiber over the same route?

A1: Two compounding factors make microwave faster:

    (a) Speed of propagation: Light in fiber travels at ~0.67c due to
        the refractive index of glass (n ~ 1.49). Microwave in air
        travels at ~0.997c. This alone gives microwave a 49% speed
        advantage per kilometer of path.

    (b) Path geometry: Fiber cables must follow physical routes --
        roads, railways, underground conduits -- adding 15-40% extra
        distance compared to the straight-line path. Microwave links
        travel point-to-point between towers in nearly straight lines,
        with total path length only 2-5% longer than the geodesic
        distance.

    Combined, for the Chicago-NJ route: fiber takes ~6.55 ms (1,350 km
    at 0.67c), microwave takes ~3.94 ms (1,180 km at 0.997c plus relay
    delays). The ~2.6 ms advantage is worth hundreds of millions of
    dollars in annual trading profits for top HFT firms.


Q2: What is the Fresnel zone and why does it matter?

A2: The Fresnel zone is an ellipsoidal region around the direct line-of-
    sight path between transmitter and receiver. Radio waves do not
    travel in an infinitely thin beam -- they spread out, and reflections
    from objects within the Fresnel zone can constructively or
    destructively interfere with the direct signal.

    The first Fresnel zone radius at the midpoint is:
        r1 = 17.32 * sqrt(d / (4 * f))
    (d in km, f in GHz, r1 in meters)

    If obstacles penetrate more than 40% of the first Fresnel zone,
    diffraction losses become significant -- potentially 6-20 dB of
    additional loss. For HFT, this matters because:
    - Trees, buildings, terrain can encroach on the Fresnel zone
    - Tower heights must provide 60-100% first-zone clearance
    - Higher frequencies have smaller zones (easier to clear)
    - Earth curvature causes the zone to "sag" over long hops


Q3: How does rain affect microwave links and what is rain fade?

A3: Rain fade is signal attenuation caused by raindrops scattering and
    absorbing microwave energy. The effect depends on:

    - Frequency: Higher frequencies suffer more. At 6 GHz, heavy rain
      (50 mm/hr) causes ~0.18 dB/km loss. At 38 GHz, the same rain
      causes ~6.52 dB/km -- 36x worse.
    - Rain rate: Attenuation follows a power law (gamma = k * R^alpha).
      Doubling the rain rate more than doubles the attenuation.
    - Path length: Total fade = specific attenuation x link distance.
      A 50 km link at 23 GHz in heavy rain: 3.26 dB/km x 50 km = 163 dB
      -- far beyond any practical fade margin.

    In practice, heavy rain rarely affects the entire link simultaneously.
    The "effective path length" is shorter than the actual path, but the
    link budget must account for the worst-case rain cell. HFT operators
    design links with 30-40 dB fade margin and use path diversity
    (geographically separated towers) so that rain in one area does not
    take down all paths simultaneously.


Q4: Compare microwave vs millimeter wave for HFT.

A4: | Attribute          | Microwave (6-42 GHz) | mmWave (60-86 GHz)   |
    |--------------------|----------------------|----------------------|
    | Range per hop      | 30-80 km             | 1-10 km              |
    | Hops for Chi-NJ    | 18-22                | Impractical alone    |
    | Relay delay/hop    | 3-5 us               | 1-3 us               |
    | Bandwidth          | 7-56 MHz             | 250 MHz - 9 GHz      |
    | Rain resilience    | Good at low freq     | Poor                 |
    | Licensing          | Full license needed   | Light/unlicensed     |
    | Primary HFT use    | Long-haul backbone   | Last-mile DC links   |

    In practice, HFT networks use a hybrid: traditional microwave for
    the long-haul backbone (Chicago to New Jersey), with mmWave E-band
    links for the short connections between colocation facilities and
    the nearest backbone tower. This combines the reach of microwave
    with the bandwidth and low-delay advantages of mmWave.


Q5: What is latency arbitrage and how do microwave networks enable it?

A5: Latency arbitrage exploits the time difference between receiving
    market information at two venues. If a price change occurs at CME
    Chicago and NYSE New Jersey simultaneously, the firm that receives
    the CME data at its NJ trading engine first can trade on NYSE before
    competitors react.

    Microwave enables this by providing ~2.6 ms one-way advantage over
    fiber on the Chicago-NJ route. In round-trip terms, a microwave
    firm sees CME data and can send an NYSE order ~5.2 ms before a
    fiber-only competitor completes the same round trip.

    The arbitrage window:
        - Fiber RTT: ~13.1 ms (Chicago-NJ-Chicago)
        - Microwave RTT: ~7.9 ms
        - Window: ~5.2 ms = 5,200 microseconds

    During this window, the microwave-connected firm can:
    1. Receive CME market data update
    2. Compute trading signal
    3. Send order to NYSE/NASDAQ
    4. Receive confirmation
    All before the fiber-connected competitor even receives the original
    CME data at their NJ engine.


Q6: How do you design a microwave network for 99.999% availability?

A6: Achieving five-nines (5.26 min downtime/year) requires:

    1. Path diversity: At least two geographically separated microwave
       routes (50+ km apart at widest point) so that a single weather
       cell cannot take down both paths simultaneously.

    2. Frequency diversity: Use lower frequencies (6-11 GHz) on at
       least one path for rain resilience, even if it requires larger
       antennas and has slightly less bandwidth.

    3. Fiber backup: Maintain an always-hot fiber path with sub-100-us
       failover. This covers the (rare) scenario where both microwave
       paths fail simultaneously.

    4. Adaptive modulation: Links automatically reduce modulation order
       (e.g., 256-QAM to QPSK) during rain events, trading bandwidth
       for link margin. For HFT payloads (small messages), bandwidth
       reduction is acceptable.

    5. Generator-backed tower sites: Each tower needs uninterruptible
       power (battery + generator). A single unpowered tower breaks
       the entire chain.

    6. 24/7 NOC monitoring: Real-time link quality dashboards with
       automated failover and manual override capability. Pre-position
       spare equipment at strategic tower sites.

    The math: if each microwave path has 99.9% availability, two
    diverse paths have 1 - (0.001)^2 = 99.9999% combined availability.
    Adding fiber backup makes the overall availability essentially
    limited only by the switching infrastructure itself.
"""

import math


# =============================================================================
# DEMO FUNCTIONS
# =============================================================================

def demo_latency_comparison():
    """Compare fiber vs microwave vs mmWave latency for major HFT routes."""
    print("=" * 60)
    print("DEMO: Latency Comparison -- Fiber vs Microwave vs mmWave")
    print("=" * 60)

    c = 299_792.458          # speed of light in vacuum, km/s
    v_fiber = c * 0.670      # ~200,861 km/s
    v_microwave = c * 0.997  # ~299,093 km/s
    v_mmwave = c * 0.996     # slightly lower due to atmospheric effects

    relay_delay_us = 4.0     # microseconds per hop (microwave)
    mmwave_relay_us = 2.0    # microseconds per hop (mmWave)

    routes = [
        {
            "name": "Chicago (CME) - New Jersey (NYSE)",
            "fiber_km": 1350,
            "straight_km": 1180,
            "mw_hops": 20,
            "mmw_note": "Not practical (too many hops)",
        },
        {
            "name": "London (LSE) - Frankfurt (Eurex)",
            "fiber_km": 750,
            "straight_km": 636,
            "mw_hops": 11,
            "mmw_note": "Not practical for full route",
        },
        {
            "name": "Tokyo (TSE) - Osaka (OSE)",
            "fiber_km": 600,
            "straight_km": 497,
            "mw_hops": 9,
            "mmw_note": "Not practical for full route",
        },
    ]

    for route in routes:
        fiber_latency_us = (route["fiber_km"] / v_fiber) * 1e6
        mw_path_km = route["straight_km"] * 1.025  # 2.5% overhead for hop alignment
        mw_prop_us = (mw_path_km / v_microwave) * 1e6
        mw_relay_us = route["mw_hops"] * relay_delay_us
        mw_total_us = mw_prop_us + mw_relay_us

        advantage_us = fiber_latency_us - mw_total_us
        advantage_pct = (advantage_us / fiber_latency_us) * 100

        print(f"\n  Route: {route['name']}")
        print(f"  {'─' * 50}")
        print(f"  Fiber:     {route['fiber_km']:>6} km path  -> {fiber_latency_us:>8.1f} us "
              f"({fiber_latency_us / 1000:.2f} ms)")
        print(f"  Microwave: {mw_path_km:>6.0f} km path  -> {mw_total_us:>8.1f} us "
              f"({mw_total_us / 1000:.2f} ms)")
        print(f"    (propagation: {mw_prop_us:.1f} us + relay: {mw_relay_us:.0f} us "
              f"@ {route['mw_hops']} hops)")
        print(f"  Advantage: {advantage_us:>8.1f} us ({advantage_pct:.1f}%)")
        print(f"  Round-trip advantage: {2 * advantage_us:.1f} us "
              f"({2 * advantage_us / 1000:.2f} ms)")
        print(f"  mmWave:    {route['mmw_note']}")

    print()


def demo_fresnel_zone():
    """Calculate Fresnel zone radius for different frequencies and distances."""
    print("=" * 60)
    print("DEMO: Fresnel Zone Calculations")
    print("=" * 60)

    def fresnel_radius_m(distance_km, freq_ghz):
        """First Fresnel zone radius at midpoint (meters)."""
        return 17.32 * math.sqrt(distance_km / (4.0 * freq_ghz))

    frequencies_ghz = [6, 11, 18, 23, 38, 60, 80]
    distances_km = [10, 30, 50, 70]

    print("\n  First Fresnel Zone Radius (meters) at Link Midpoint:")
    print(f"  {'Freq (GHz)':>10}", end="")
    for d in distances_km:
        print(f" | {d:>5} km", end="")
    print()
    print(f"  {'─' * 10}", end="")
    for _ in distances_km:
        print(f"-+-{'─' * 7}", end="")
    print()

    for f in frequencies_ghz:
        print(f"  {f:>7} GHz", end="")
        for d in distances_km:
            r = fresnel_radius_m(d, f)
            print(f" | {r:>5.1f} m", end="")
        print()

    print("\n  60% Clearance Required (meters):")
    print(f"  {'Freq (GHz)':>10}", end="")
    for d in distances_km:
        print(f" | {d:>5} km", end="")
    print()
    print(f"  {'─' * 10}", end="")
    for _ in distances_km:
        print(f"-+-{'─' * 7}", end="")
    print()

    for f in frequencies_ghz:
        print(f"  {f:>7} GHz", end="")
        for d in distances_km:
            r = fresnel_radius_m(d, f) * 0.6
            print(f" | {r:>5.1f} m", end="")
        print()

    print("\n  Example: 23 GHz link over 50 km")
    r = fresnel_radius_m(50, 23)
    print(f"    Fresnel zone radius at midpoint: {r:.1f} m")
    print(f"    60% clearance needed: {r * 0.6:.1f} m")
    print(f"    Earth curvature bulge at 25 km: ~49 m")
    print(f"    Minimum tower height (sea level): ~{49 + r * 0.6:.0f} m")
    print()


def demo_rain_fade_model():
    """Model signal attenuation at different rain rates and frequencies."""
    print("=" * 60)
    print("DEMO: Rain Fade Attenuation Model (ITU-R P.838)")
    print("=" * 60)

    # Simplified ITU-R P.838 coefficients (horizontal polarization)
    # Format: (k, alpha) for gamma_R = k * R^alpha
    itu_coeffs = {
        6:  (0.00175, 1.308),
        11: (0.0101,  1.276),
        18: (0.0367,  1.154),
        23: (0.0588,  1.128),
        38: (0.139,   1.075),
        60: (0.268,   1.044),
        80: (0.369,   1.027),
    }

    rain_rates = [2, 5, 10, 25, 50, 100]  # mm/hr

    print("\n  Specific Attenuation (dB/km) by Frequency and Rain Rate:")
    print(f"  {'Freq':>8}", end="")
    for r in rain_rates:
        print(f" | {r:>5} mm/h", end="")
    print()
    print(f"  {'─' * 8}", end="")
    for _ in rain_rates:
        print(f"-+-{'─' * 8}", end="")
    print()

    for freq, (k, alpha) in sorted(itu_coeffs.items()):
        print(f"  {freq:>5} GHz", end="")
        for r in rain_rates:
            gamma = k * (r ** alpha)
            print(f" | {gamma:>7.2f}", end="")
        print(" dB/km")

    # Link budget analysis
    print("\n  Link Budget Impact: 23 GHz, 50 km hop, 35 dB fade margin")
    print(f"  {'─' * 55}")
    freq = 23
    hop_km = 50
    fade_margin_db = 35
    k, alpha = itu_coeffs[freq]

    for r in rain_rates:
        gamma = k * (r ** alpha)
        # Effective path length (rain cell does not span entire hop)
        if r <= 10:
            effective_fraction = 0.8
        elif r <= 50:
            effective_fraction = 0.5
        else:
            effective_fraction = 0.3
        total_fade = gamma * hop_km * effective_fraction
        remaining_margin = fade_margin_db - total_fade
        status = "OK" if remaining_margin > 0 else "LINK DOWN"
        print(f"    Rain {r:>3} mm/hr: {gamma:.2f} dB/km x {hop_km * effective_fraction:.0f} km "
              f"effective = {total_fade:>6.1f} dB fade | "
              f"margin: {remaining_margin:>+6.1f} dB [{status}]")

    # Availability estimate
    print("\n  Availability Estimate (US Midwest, Rain Region K):")
    print(f"  {'─' * 50}")
    # Approximate percentage of time rain rate is exceeded (Rain Region K)
    exceedance = {
        2: 3.0,    # 3% of year
        5: 1.2,
        10: 0.38,
        25: 0.07,
        50: 0.012,
        100: 0.002,
    }
    for r in [5, 25, 50]:
        gamma = k * (r ** alpha)
        effective_km = hop_km * (0.8 if r <= 10 else 0.5 if r <= 50 else 0.3)
        total_fade = gamma * effective_km
        if total_fade > fade_margin_db:
            pct = exceedance[r]
            downtime_min = pct / 100.0 * 365.25 * 24 * 60
            print(f"    Link fails at {r} mm/hr (exceeded {pct}% of year "
                  f"= {downtime_min:.0f} min/yr)")

    print()


def demo_tower_chain_design():
    """Design a multi-hop microwave link chain with latency analysis."""
    print("=" * 60)
    print("DEMO: Tower Chain Design -- Chicago to New Jersey")
    print("=" * 60)

    c = 299_792.458
    v_microwave = c * 0.997
    relay_delay_us = 4.0  # per hop

    # Realistic hop chain (simplified, representative distances)
    hops = [
        ("CME Aurora, IL",      "Rochelle, IL",         65),
        ("Rochelle, IL",        "De Kalb, IL",          58),
        ("De Kalb, IL",         "South Bend, IN",       72),
        ("South Bend, IN",      "Elkhart, IN",          60),
        ("Elkhart, IN",         "Bryan, OH",            55),
        ("Bryan, OH",           "Mansfield, OH",        48),
        ("Mansfield, OH",       "Youngstown, OH",       63),
        ("Youngstown, OH",      "Meadville, PA",        70),
        ("Meadville, PA",       "Clearfield, PA",       52),
        ("Clearfield, PA",      "Lewisburg, PA",        45),
        ("Lewisburg, PA",       "Easton, PA",           68),
        ("Easton, PA",          "Mahwah, NJ",           47),
    ]

    total_distance = 0
    total_latency_us = 0
    num_hops = len(hops)

    print(f"\n  {'Hop':>4} | {'From':<22} | {'To':<22} | {'Dist':>6} | "
          f"{'Prop':>8} | {'Relay':>6} | {'Total':>8}")
    print(f"  {'─' * 4}-+-{'─' * 22}-+-{'─' * 22}-+-{'─' * 6}-+-"
          f"{'─' * 8}-+-{'─' * 6}-+-{'─' * 8}")

    for i, (src, dst, dist_km) in enumerate(hops, 1):
        prop_us = (dist_km / v_microwave) * 1e6
        hop_total = prop_us + relay_delay_us
        total_distance += dist_km
        total_latency_us += hop_total
        print(f"  {i:>4} | {src:<22} | {dst:<22} | {dist_km:>4} km | "
              f"{prop_us:>6.1f} us | {relay_delay_us:>4.0f} us | {hop_total:>6.1f} us")

    prop_total = total_latency_us - num_hops * relay_delay_us
    relay_total = num_hops * relay_delay_us

    print(f"\n  Summary:")
    print(f"    Total hops:              {num_hops}")
    print(f"    Total path distance:     {total_distance} km")
    print(f"    Total propagation delay: {prop_total:.1f} us ({prop_total / 1000:.2f} ms)")
    print(f"    Total relay delay:       {relay_total:.0f} us ({num_hops} x {relay_delay_us:.0f} us)")
    print(f"    Total one-way latency:   {total_latency_us:.1f} us ({total_latency_us / 1000:.2f} ms)")
    print(f"    Total round-trip:        {2 * total_latency_us:.1f} us "
          f"({2 * total_latency_us / 1000:.2f} ms)")

    # Compare with fiber
    fiber_km = 1350
    v_fiber = c * 0.670
    fiber_us = (fiber_km / v_fiber) * 1e6
    advantage = fiber_us - total_latency_us

    print(f"\n  Fiber comparison (1,350 km cable path):")
    print(f"    Fiber one-way:           {fiber_us:.1f} us ({fiber_us / 1000:.2f} ms)")
    print(f"    Microwave advantage:     {advantage:.1f} us ({advantage / 1000:.2f} ms)")
    print(f"    Round-trip advantage:    {2 * advantage:.1f} us ({2 * advantage / 1000:.2f} ms)")
    print()


def demo_latency_arbitrage_window():
    """Calculate the arbitrage window between fiber and microwave connections."""
    print("=" * 60)
    print("DEMO: Latency Arbitrage Window Analysis")
    print("=" * 60)

    c = 299_792.458
    v_fiber = c * 0.670
    v_microwave = c * 0.997

    # Chicago-NJ parameters
    fiber_km = 1350
    mw_path_km = 1210  # total hop distance
    mw_hops = 20
    relay_us = 4.0
    processing_us = 5.0  # trading engine processing time

    fiber_ow_us = (fiber_km / v_fiber) * 1e6
    mw_prop_us = (mw_path_km / v_microwave) * 1e6
    mw_relay_us = mw_hops * relay_us
    mw_ow_us = mw_prop_us + mw_relay_us

    fiber_rtt_us = 2 * fiber_ow_us
    mw_rtt_us = 2 * mw_ow_us

    window_ow_us = fiber_ow_us - mw_ow_us
    window_rtt_us = fiber_rtt_us - mw_rtt_us

    print(f"\n  Chicago (CME) <-> New Jersey (NYSE/NASDAQ)")
    print(f"  {'─' * 50}")
    print(f"  Fiber one-way:              {fiber_ow_us:>8.1f} us  ({fiber_ow_us / 1000:.2f} ms)")
    print(f"  Microwave one-way:          {mw_ow_us:>8.1f} us  ({mw_ow_us / 1000:.2f} ms)")
    print(f"  One-way advantage:          {window_ow_us:>8.1f} us")
    print(f"  Fiber RTT:                  {fiber_rtt_us:>8.1f} us  ({fiber_rtt_us / 1000:.2f} ms)")
    print(f"  Microwave RTT:              {mw_rtt_us:>8.1f} us  ({mw_rtt_us / 1000:.2f} ms)")
    print(f"  RTT advantage:              {window_rtt_us:>8.1f} us  ({window_rtt_us / 1000:.2f} ms)")

    print(f"\n  Arbitrage Timeline (CME price change at T=0):")
    print(f"  {'─' * 58}")

    t_mw_arrive = mw_ow_us
    t_mw_process = t_mw_arrive + processing_us
    t_mw_order_arrive = t_mw_process + mw_ow_us
    t_fiber_arrive = fiber_ow_us
    t_fiber_process = t_fiber_arrive + processing_us
    t_fiber_order_arrive = t_fiber_process + fiber_ow_us

    events = [
        (0, "CME price change occurs"),
        (t_mw_arrive, "MW firm receives data in NJ"),
        (t_mw_process, "MW firm sends order to NYSE"),
        (t_fiber_arrive, "Fiber firm receives data in NJ"),
        (t_fiber_process, "Fiber firm sends order to NYSE"),
        (t_mw_order_arrive, "MW firm order CONFIRMED at CME"),
        (t_fiber_order_arrive, "Fiber firm order confirmed at CME"),
    ]
    events.sort(key=lambda x: x[0])

    for t, event in events:
        marker = " <<<" if "MW" in event and "receives" in event.lower() else ""
        marker = " <<<" if "CONFIRMED" in event else marker
        print(f"    T + {t:>8.1f} us | {event}{marker}")

    # Value calculation
    print(f"\n  Arbitrage Value Estimation:")
    print(f"  {'─' * 50}")
    opportunities_per_day = 500  # conservative estimate
    avg_profit_per_opp = 50.0   # dollars
    trading_days = 252

    daily_profit = opportunities_per_day * avg_profit_per_opp
    annual_profit = daily_profit * trading_days

    print(f"    Usable window:            {window_ow_us:.0f} us one-way")
    print(f"    Est. opportunities/day:   {opportunities_per_day}")
    print(f"    Est. avg profit/opp:      ${avg_profit_per_opp:.0f}")
    print(f"    Est. daily profit:        ${daily_profit:,.0f}")
    print(f"    Est. annual profit:       ${annual_profit:,.0f}")
    print(f"    Network build cost:       $20-50 million (one-time)")
    print(f"    Annual maintenance:       $2-5 million")
    print(f"    Payback period:           < 1 year (if alpha exists)")
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 78: MICROWAVE NETWORKS")
    print("=" * 60 + "\n")

    demo_latency_comparison()
    demo_fresnel_zone()
    demo_rain_fade_model()
    demo_tower_chain_design()
    demo_latency_arbitrage_window()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. Microwave in air travels at 0.997c vs fiber at 0.67c, giving
       a ~49% speed advantage per kilometer. Combined with shorter
       straight-line paths, microwave saves ~2.6 ms one-way on the
       Chicago-NJ route -- an enormous edge in HFT.

    2. Weather (especially rain) is the primary reliability challenge.
       Rain fade follows a power law that hits higher frequencies
       hardest: 38 GHz links suffer 36x more attenuation than 6 GHz
       at the same rain rate. Link budgets must include 30-40 dB of
       fade margin for target availability.

    3. Millimeter wave (60 GHz, E-band 70-80 GHz) offers massive
       bandwidth but very short range (1-10 km). It is used for
       last-mile links between colocation facilities and backbone
       towers, not for long-haul routes.

    4. Latency arbitrage between correlated venues (CME and NYSE) is
       the primary business case for HFT microwave networks. The
       ~5.2 ms round-trip advantage creates a window for thousands
       of profitable trading opportunities per day.

    5. Network design for 99.999% availability requires path diversity
       (geographically separated routes), frequency diversity, fiber
       backup with sub-100-us failover, and adaptive modulation to
       trade bandwidth for link margin during rain events.

    6. Each relay tower adds 3-5 microseconds of processing delay.
       Minimizing hop count is critical -- a 20-hop Chicago-NJ chain
       adds ~80 us of relay delay on top of propagation time. Tower
       placement optimization balances fewer hops against longer
       individual links that require more fade margin.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Laughlin, Aguirre & Grundfest — "Information Transmission Between
#   Financial Markets in Chicago and New York": measures the fiber->microwave
#   latency drop on the CME-NJ route — https://arxiv.org/abs/1302.5966
# - ITU-R P.838 — specific rain-attenuation model (the k, alpha coefficients
#   used in the rain-fade demo) — https://www.itu.int/rec/R-REC-P.838/en
# - ITU-R P.676 — attenuation by atmospheric gases (the 60 GHz oxygen
#   absorption peak) — https://www.itu.int/rec/R-REC-P.676/en
# =============================================================================
