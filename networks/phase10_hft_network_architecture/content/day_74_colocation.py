"""
================================================================================
  DAY 74 - COLOCATION: PHYSICAL INFRASTRUCTURE FOR NANOSECOND-SCALE TRADING
================================================================================

Colocation (colo) is the practice of placing trading servers in the same
data center as the exchange matching engine. This session covers the physical
infrastructure decisions that separate a 1-microsecond firm from a
10-microsecond firm: rack layout, switch topology, cable management,
distance equalization, power, cooling, and NIC placement.

================================================================================
  RACK LAYOUT OPTIMIZATION
================================================================================

A standard rack is 42U (rack units) tall. Each U is 1.75 inches (44.45 mm).
HFT firms typically lease 1-4 racks per exchange venue.

Optimal rack layout (single rack, HFT):

  +------------------------------------------+
  |  42U |  Cable management / patch panel   |  <-- Top: fiber entry
  |  41U |  Cable management / patch panel   |
  |  40U |  [empty - airflow]                |
  |  39U |  Top-of-Rack Switch (if used)     |
  |  38U |  [empty - airflow gap]            |
  |  37U |  PRIMARY TRADING SERVER           |  <-- Critical path server
  |  36U |  PRIMARY TRADING SERVER (cont.)   |      closest to switch
  |  35U |  [empty - airflow gap]            |
  |  34U |  SECONDARY TRADING SERVER         |  <-- Failover
  |  33U |  SECONDARY TRADING SERVER (cont.) |
  |  32U |  [empty - airflow gap]            |
  |  31U |  MARKET DATA SERVER               |  <-- Feed handler
  |  30U |  MARKET DATA SERVER (cont.)       |
  |  29U |  [empty - airflow gap]            |
  |  28U |  RISK / MONITORING SERVER         |
  |  27U |  RISK / MONITORING SERVER (cont.) |
  |  26U |  [empty - airflow gap]            |
  |  25U |  LOGGING / CAPTURE SERVER         |  <-- Packet capture, audit
  |  24U |  LOGGING / CAPTURE SERVER (cont.) |
  |  23U-8U  [available / future use]        |
  |   7U |  [empty - airflow gap]            |
  |   6U |  PDU (Power Distribution Unit)    |  <-- Bottom: power
  |   5U |  PDU (Power Distribution Unit)    |
  |   4U |  UPS / Battery Backup             |
  |   3U |  UPS / Battery Backup             |
  |   2U |  KVM / Console Switch             |
  |   1U |  Blank panel / cable management   |
  +------------------------------------------+

Layout principles:
  - Hottest components (servers) in the middle for optimal airflow
  - Most latency-sensitive server closest to the cross-connect entry
  - Airflow gaps (1U) between every server for thermal management
  - Power at the bottom (heavy equipment, gravity-assisted cable routing)
  - Patch panel at top (fiber enters from overhead cable trays)
  - Dual PDUs on separate power feeds (A+B power redundancy)

================================================================================
  SWITCH TOPOLOGY: LEAF-SPINE VS FAT-TREE
================================================================================

Within a colocation facility, firms with multiple racks need internal
switching. The two dominant topologies are:

LEAF-SPINE (most common in modern deployments):

  +--------+  +--------+
  | Spine  |  | Spine  |      Spine layer: every leaf connects
  | Switch |  | Switch |      to every spine switch
  |   S1   |  |   S2   |
  +---++---+  +---++---+
      ||          ||
  +---++---+  +---++---+  +---++---+
  | Leaf   |  | Leaf   |  | Leaf   |    Leaf layer: one per rack
  | Switch |  | Switch |  | Switch |    or per small group
  |   L1   |  |   L2   |  |   L3   |
  +---++---+  +---++---+  +---++---+
      ||          ||          ||
   Rack 1      Rack 2      Rack 3
   Servers     Servers     Servers

  Properties:
  - Exactly 2 hops between any two servers on different leaves
  - Predictable, uniform latency
  - East-west traffic scales well
  - Each leaf switch: 48-port 25G or 100G
  - Each spine switch: connects all leaves

FAT-TREE (traditional, used in larger deployments):

                +----------+
                | Core     |
                | Switch   |
                +----++----+
                     ||
           +---------++---------+
           |                    |
      +----++----+         +----++----+
      | Agg      |         | Agg      |     Aggregation layer
      | Switch   |         | Switch   |
      +----++----+         +----++----+
           ||                   ||
      +----++----+         +----++----+
      | Access   |         | Access   |     Access layer
      | Switch   |         | Switch   |     (Top-of-Rack)
      +----++----+         +----++----+
           ||                   ||
        Rack 1               Rack 2

  Properties:
  - 3+ hops between servers on different racks
  - More complex cabling
  - Good for north-south traffic patterns
  - Oversubscription at each tier

HFT preference: MINIMIZE HOPS
  Best case: No switch at all (direct NIC-to-NIC or cross-connect only)
  Next best: Single switch hop (all servers on one leaf switch)
  Acceptable: Leaf-spine (2 hops predictable)
  Avoid: Fat-tree (3+ hops, variable latency)

================================================================================
  CABLE MANAGEMENT AND FIBER ROUTING
================================================================================

Physical cable management is a real engineering discipline in colo:

  OVERHEAD CABLE TRAY (cross-section view):
  ============================================
  ||  Fiber trunk     | Fiber trunk         ||
  ||  (Feed A)        | (Feed B)            ||
  ||  [orange]        | [yellow]            ||
  ============================================
              |                    |
              |  fiber drops       |  fiber drops
              v                    v
  +------------------+    +------------------+
  |  Patch Panel     |    |  Patch Panel     |
  |  (top of rack)   |    |  (top of rack)   |
  |  LC/LC duplex    |    |  LC/LC duplex    |
  +------------------+    +------------------+

Key fiber routing rules:

  1. BEND RADIUS: Minimum bend radius for single-mode fiber is typically
     15-25mm (depending on cable type). Violating this causes signal loss
     (macro-bending loss) and can increase latency through multipath
     interference.

     CORRECT:                    INCORRECT:
       ___                         |
      /   \    r >= 25mm           |__  sharp bend
     |     |                          | causes signal
     |     |                          | degradation
      \___/

  2. SEPARATION: A and B feeds must be physically separated -- different
     cable trays, different conduits, different pathways through the
     facility. This ensures a single physical event (fire, water,
     construction accident) cannot take out both feeds.

  3. LABELING: Every cable must be labeled at both ends with:
     - Source rack/port
     - Destination rack/port
     - Cable type (SM/MM)
     - Feed designation (A or B)
     - Circuit ID

  4. STRAIN RELIEF: Cables must have proper strain relief at entry points
     to prevent connector damage from cable weight or vibration.

  5. CABLE LENGTH: Excess cable is coiled in service loops, NOT cut.
     Service loops allow rack repositioning without re-cabling.

================================================================================
  DISTANCE EQUALIZATION
================================================================================

Exchanges enforce equal cable lengths between all participant racks and
exchange infrastructure to prevent location-based advantages.

  EXCHANGE EQUIPMENT (center of facility)
         |
    +----+----+----+----+----+
    |    |    |    |    |    |
  Rack  Rack  Rack  Rack  Rack
   A     B     C     D     E
   8m   15m   22m   30m   40m   <-- actual distances

  Without equalization: Rack A has 32m (160 ns) advantage over Rack E

  With equalization: All cables are 40m (Rack A gets 32m of spool)

  Equalization spool (fiber wound on a bobbin):
    +--------+
    |  ////  |   Excess fiber wound here
    | / // / |   adds propagation delay
    |  ////  |   to match longest cable
    +--------+

  Some exchanges (e.g., CME) use zone-based equalization:
  - Facility divided into zones
  - All racks in a zone get the same cable length
  - Zone-to-zone differences may still exist but are documented

  Other exchanges (e.g., NYSE) use strict per-rack equalization:
  - Every single cross-connect is measured and equalized
  - Verified with optical time-domain reflectometer (OTDR)

================================================================================
  POWER AND COOLING CONSIDERATIONS
================================================================================

Power budget per rack (typical HFT):
  - Standard allocation: 5-8 kW per rack
  - High-density: 10-20 kW per rack (requires enhanced cooling)
  - FPGA-heavy racks: 15-25 kW (FPGAs are power-hungry)

Power redundancy:
  - A+B power feeds from independent utility sources
  - UPS (battery) for each rack: 10-15 minutes runtime
  - Generator backup: diesel generators on-site
  - Automatic transfer switch (ATS) for failover

  POWER PATH:

  Utility Feed A ----> ATS ----> UPS A ----> PDU A ----> Server PSU A
                        |                                      |
  Utility Feed B ----> ATS ----> UPS B ----> PDU B ----> Server PSU B
                        |                                      |
  Diesel Generator -----+  (activates on utility failure)

Cooling:
  - Hot-aisle / cold-aisle containment
  - Cold aisle: 18-27 C (64-80 F) per ASHRAE guidelines
  - Hot aisle: up to 45 C (113 F)
  - Precision cooling: CRAC/CRAH units maintain temperature
  - Airflow direction: Cold aisle -> through servers -> hot aisle

  COLD AISLE / HOT AISLE:

  [CRAC Unit]            [CRAC Unit]
       |                      |
       v  cold air            v  cold air
  ============ RAISED FLOOR =============
       |                      |
  +----v----+            +----v----+
  | Rack    |   HOT      | Rack    |
  | (front) |   AISLE    | (front) |
  | cold in |<---------->| cold in |
  +---------+   exhaust  +---------+
  | Rack    |   rises    | Rack    |
  | (back)  |     ^      | (back)  |
  | hot out |     |      | hot out |
  +---------+   [HOT]    +---------+
                [AIR]
              [RETURN]

================================================================================
  NIC PLACEMENT AND CONFIGURATION
================================================================================

Network Interface Card (NIC) selection and placement is critical:

  Server motherboard layout:

  +--------------------------------------------------+
  |  CPU 0 (Socket 0)        CPU 1 (Socket 1)        |
  |  +----------+            +----------+             |
  |  | 8+ cores |            | 8+ cores |             |
  |  +----------+            +----------+             |
  |       |                       |                   |
  |  +----v----+             +----v----+              |
  |  | PCIe    |             | PCIe    |              |
  |  | Root    |             | Root    |              |
  |  | Complex |             | Complex |              |
  |  +-+-+-+-+-+             +-+-+-+-+-+              |
  |    | | | |                 | | | |                |
  |  Slot Slot               Slot Slot                |
  |   0   1                   4   5                   |
  |                                                   |
  |  [NIC A: Feed A + Orders] [NIC B: Feed B]         |
  |  PCIe Slot 0 (CPU 0)      PCIe Slot 4 (CPU 1)    |
  +--------------------------------------------------+

NIC placement rules:

  1. NUMA AFFINITY: Place NIC in PCIe slot connected to the same CPU
     socket that runs the trading application. Cross-NUMA access adds
     ~100-300 ns per memory access.

     GOOD:  App on CPU0, NIC on CPU0's PCIe slot
     BAD:   App on CPU0, NIC on CPU1's PCIe slot (cross-NUMA penalty)

  2. SEPARATE NICs FOR A/B: Use physically separate NICs for Feed A
     and Feed B market data to eliminate single-NIC as a failure point.

  3. DEDICATED NIC FOR ORDERS: The order-entry NIC should NOT share
     with market data receive. Market data bursts can cause head-of-line
     blocking on the NIC's internal queues.

  4. NIC FEATURES FOR HFT:
     - Hardware timestamping (PTP/IEEE 1588)
     - Kernel bypass support (DPDK, Solarflare ef_vi, Mellanox VMA)
     - Receive-side scaling (RSS) with programmable hash
     - PCI Express Gen4/Gen5 x16 for minimum bus latency

================================================================================
  INTERVIEW Q&A
================================================================================

Q1: You have 4 racks at an exchange. How would you design the internal network?
A1: Single leaf switch per rack, with all four leaves connected to two spine
    switches for redundancy. The primary trading server should be in the same
    rack as the cross-connect patch panel to minimize internal cable distance.
    Better yet, if the trading application fits on one server, avoid internal
    switches entirely and use the server's NIC ports directly for cross-connects
    to the exchange. Every switch hop adds 300-500 ns that cannot be recovered.

Q2: Why does NUMA affinity matter for NIC placement?
A2: Modern x86 servers have Non-Uniform Memory Access architecture where each
    CPU socket has its own memory controller and PCIe root complex. When a NIC
    is on CPU1's PCIe bus but the application runs on CPU0, every DMA transfer
    and interrupt must cross the inter-socket link (QPI/UPI), adding 100-300 ns
    per access. For a market data feed handler processing millions of messages
    per second, this adds up to significant aggregate latency. Ensuring the NIC,
    application thread, and allocated memory are all on the same NUMA node
    eliminates this penalty.

Q3: How do you ensure A/B feed path independence?
A3: Physical independence at every layer:
    (1) Separate NICs (different PCIe slots, ideally different NUMA nodes).
    (2) Separate cross-connects (different physical fiber runs).
    (3) Separate cable trays (different overhead pathways).
    (4) Separate exchange source infrastructure (different feed servers).
    (5) Separate processing threads/cores (no shared failure domain).
    The goal is that no single physical failure can take out both feeds
    simultaneously.

Q4: What is hot-aisle / cold-aisle containment and why does it matter?
A4: Servers draw cool air from the front and exhaust hot air from the back.
    Racks are arranged so fronts face each other (cold aisle) and backs face
    each other (hot aisle). Containment panels seal each aisle to prevent
    hot/cold air mixing. This matters because overheating causes CPU thermal
    throttling, which directly increases processing latency -- a 200 MHz
    frequency reduction from throttling can add 50+ ns to critical-path
    operations.

Q5: How would you validate that distance equalization is actually working?
A5: Use an Optical Time-Domain Reflectometer (OTDR) to measure the actual
    fiber length of each cross-connect. Compare measured lengths across all
    participant connections. Additionally, measure one-way latency using
    hardware-timestamped packets (PTP-synchronized clocks at both ends) and
    verify that propagation delay is within the expected tolerance (typically
    +/- 1 ns). Exchanges publish their equalization specifications; verify
    your measurements match.

Q6: What is the power architecture for a mission-critical trading rack?
A6: Dual-path power: two independent utility feeds through separate automatic
    transfer switches, each feeding independent UPS systems, feeding separate
    PDUs in the rack. Every server has dual power supplies, each connected to
    a different PDU. If one entire power path fails (utility feed, UPS, PDU),
    the other sustains the full load. Diesel generators provide long-term
    backup. The UPS bridges the 10-15 second gap before generators reach
    full power.

Q7: Why would an HFT firm avoid using a Top-of-Rack switch?
A7: Every switch hop adds 300-500 ns of latency (cut-through switching) or
    1-5 us (store-and-forward). If the firm can achieve its connectivity with
    direct cross-connects from the server NICs to the exchange ports, the ToR
    switch is eliminated entirely. This is possible when the server has enough
    NIC ports (modern NICs have 2-4 ports) and the number of exchange
    connections is small (e.g., one order entry + two market data feeds). The
    tradeoff is less flexibility -- adding connections requires NIC hardware
    changes rather than simple switch port provisioning.
"""

import struct
import time
import math
from typing import List, Dict, Tuple


# =============================================================================
# DEMO 1: Rack Layout Planner
# =============================================================================

def demo_rack_layout_planner():
    """
    Plan and visualize an optimal rack layout given a set of equipment
    with power, thermal, and latency-priority constraints.
    """
    print("=" * 70)
    print("DEMO 1: Rack Layout Planner")
    print("=" * 70)

    class Equipment:
        def __init__(self, name: str, units: int, power_watts: int,
                     heat_output: str, latency_priority: int):
            self.name = name
            self.units = units
            self.power_watts = power_watts
            self.heat_output = heat_output  # "low", "medium", "high"
            self.latency_priority = latency_priority  # 1=most critical

    equipment_list = [
        Equipment("Primary Trading Server",    2, 800,  "high",   1),
        Equipment("Secondary Trading Server",  2, 800,  "high",   2),
        Equipment("Market Data Feed Handler",  2, 600,  "medium", 3),
        Equipment("Risk/Monitoring Server",    2, 400,  "medium", 5),
        Equipment("Logging/Capture Server",    2, 300,  "low",    6),
        Equipment("Top-of-Rack Switch",        1, 150,  "low",    4),
        Equipment("PDU A (Power)",             2, 0,    "low",   99),
        Equipment("PDU B (Power)",             2, 0,    "low",   99),
        Equipment("Patch Panel (fiber entry)", 2, 0,    "low",   99),
    ]

    TOTAL_RU = 42
    AIRFLOW_GAP = 1  # 1U gap between equipment for airflow

    # Sort by placement strategy:
    # Infrastructure (patch panel) at top, power at bottom
    # Latency-critical equipment near the top (close to fiber entry)
    # High-heat equipment in the middle third for optimal airflow

    layout = [None] * (TOTAL_RU + 1)  # 1-indexed

    # Fixed positions
    fixed = {
        "Patch Panel (fiber entry)": (41, 42),
        "PDU A (Power)": (3, 4),
        "PDU B (Power)": (1, 2),
    }

    # Place fixed equipment
    for eq in equipment_list:
        if eq.name in fixed:
            start, end = fixed[eq.name]
            for u in range(start, end + 1):
                layout[u] = eq.name

    # Place remaining equipment by latency priority (highest priority = closest to top)
    remaining = sorted(
        [eq for eq in equipment_list if eq.name not in fixed],
        key=lambda e: e.latency_priority
    )

    current_u = 39  # Start below patch panel area
    for eq in remaining:
        # Place equipment
        for i in range(eq.units):
            if current_u >= 5 and layout[current_u] is None:
                layout[current_u] = eq.name
                current_u -= 1
        # Add airflow gap
        current_u -= AIRFLOW_GAP

    # Display layout
    total_power = sum(eq.power_watts for eq in equipment_list)
    print(f"\n  Rack Layout (42U) -- Total Power: {total_power}W")
    print(f"  {'':>4s}  +{'='*44}+")

    for u in range(TOTAL_RU, 0, -1):
        content = layout[u] if layout[u] else "[empty - airflow/future]"
        marker = ""
        if layout[u]:
            for eq in equipment_list:
                if eq.name == layout[u] and eq.latency_priority == 1:
                    marker = " <<< CRITICAL PATH"
                    break
        print(f"  {u:>3d}U | {content:<42s} |{marker}")

    print(f"  {'':>4s}  +{'='*44}+")

    # Power budget analysis
    print(f"\n  Power Budget Analysis:")
    print(f"  {'Equipment':<35s}  {'Power':>8s}  {'% of Total':>10s}")
    print(f"  {'-'*35}  {'-'*8}  {'-'*10}")
    for eq in sorted(equipment_list, key=lambda e: -e.power_watts):
        if eq.power_watts > 0:
            pct = eq.power_watts / total_power * 100
            print(f"  {eq.name:<35s}  {eq.power_watts:>6d} W  {pct:>8.1f}%")
    print(f"  {'TOTAL':<35s}  {total_power:>6d} W  {'100.0':>8s}%")
    print()


# =============================================================================
# DEMO 2: Switch Topology Latency Comparison
# =============================================================================

def demo_switch_topology_comparison():
    """
    Compare latency characteristics of different switch topologies:
    direct connect, single switch, leaf-spine, and fat-tree.
    """
    print("=" * 70)
    print("DEMO 2: Switch Topology Latency Comparison")
    print("=" * 70)

    # Switch latency models (nanoseconds)
    SWITCH_LATENCY_CUTTHROUGH = 350    # Cut-through switch (e.g., Arista 7130)
    SWITCH_LATENCY_STORE_FWD = 2500    # Store-and-forward
    FIBER_NS_PER_METER = 5.0

    class Topology:
        def __init__(self, name: str, switch_hops: int, cable_meters: float,
                     switch_type: str, description: str):
            self.name = name
            self.switch_hops = switch_hops
            self.cable_meters = cable_meters
            self.switch_type = switch_type
            self.description = description

        def total_latency_ns(self) -> float:
            sw_lat = (SWITCH_LATENCY_CUTTHROUGH if self.switch_type == "cutthrough"
                      else SWITCH_LATENCY_STORE_FWD)
            return (self.switch_hops * sw_lat) + (self.cable_meters * FIBER_NS_PER_METER)

    topologies = [
        Topology("Direct cross-connect", 0, 30, "cutthrough",
                 "NIC -> fiber -> Exchange gateway (no switch)"),
        Topology("Single ToR switch", 1, 35, "cutthrough",
                 "NIC -> ToR switch -> fiber -> Exchange"),
        Topology("Leaf-spine (same leaf)", 1, 35, "cutthrough",
                 "NIC -> leaf switch -> fiber -> Exchange"),
        Topology("Leaf-spine (diff leaf)", 3, 45, "cutthrough",
                 "NIC -> leaf -> spine -> leaf -> fiber -> Exchange"),
        Topology("Fat-tree (same rack)", 1, 35, "store_fwd",
                 "NIC -> access switch -> Exchange"),
        Topology("Fat-tree (diff rack)", 3, 55, "store_fwd",
                 "NIC -> access -> agg -> access -> Exchange"),
        Topology("Fat-tree (diff pod)", 5, 80, "store_fwd",
                 "NIC -> access -> agg -> core -> agg -> access"),
    ]

    print(f"\n  {'Topology':<28s}  {'Hops':>4s}  {'Cable':>6s}  {'Switch':>8s}  {'Prop':>8s}  {'Total':>10s}")
    print(f"  {'-'*28}  {'-'*4}  {'-'*6}  {'-'*8}  {'-'*8}  {'-'*10}")

    baseline = topologies[0].total_latency_ns()
    for topo in topologies:
        total = topo.total_latency_ns()
        sw_lat = (SWITCH_LATENCY_CUTTHROUGH if topo.switch_type == "cutthrough"
                  else SWITCH_LATENCY_STORE_FWD)
        switch_total = topo.switch_hops * sw_lat
        prop_total = topo.cable_meters * FIBER_NS_PER_METER
        delta = total - baseline
        delta_str = f"(+{delta:.0f} ns)" if delta > 0 else ""
        print(f"  {topo.name:<28s}  {topo.switch_hops:>4d}  {topo.cable_meters:>4.0f} m"
              f"  {switch_total:>6.0f} ns  {prop_total:>6.0f} ns  {total:>7.0f} ns {delta_str}")

    # Visual comparison
    print(f"\n  Latency comparison (each # = 100 ns):")
    for topo in topologies:
        total = topo.total_latency_ns()
        bar_len = max(1, int(total / 100))
        bar = "#" * min(bar_len, 50)
        print(f"    {topo.name:<28s} {bar} {total:.0f} ns")
    print()


# =============================================================================
# DEMO 3: Fiber Bend Loss Calculator
# =============================================================================

def demo_fiber_bend_loss():
    """
    Calculate signal attenuation from fiber bending at various radii.
    Macro-bending loss increases exponentially as bend radius decreases
    below the minimum recommended value.

    The Marcuse formula approximates bend loss for single-mode fiber.
    """
    print("=" * 70)
    print("DEMO 3: Fiber Bend Loss Calculator")
    print("=" * 70)

    # Fiber parameters (typical SMF-28)
    CORE_RADIUS = 4.1e-6        # meters (8.2 um core diameter)
    CLADDING_RADIUS = 62.5e-6   # meters (125 um cladding diameter)
    WAVELENGTH = 1310e-9         # meters (1310 nm, common for short-reach)
    REFRACTIVE_INDEX_CORE = 1.4677
    REFRACTIVE_INDEX_CLAD = 1.4624
    MIN_BEND_RADIUS_MM = 25     # Manufacturer specified minimum

    # Simplified bend loss model (exponential increase below minimum radius)
    # Loss(dB) = A * exp(-R/Rc) where Rc is a characteristic radius
    # For demonstration, we use an empirical approximation

    def bend_loss_db(bend_radius_mm: float, num_turns: float = 1.0) -> float:
        """Estimate bend loss in dB for given radius and number of turns."""
        if bend_radius_mm >= MIN_BEND_RADIUS_MM:
            # Above minimum: negligible loss (~0.01 dB per turn)
            return 0.01 * num_turns
        elif bend_radius_mm >= 15:
            # Moderate bending: measurable loss
            ratio = MIN_BEND_RADIUS_MM / bend_radius_mm
            return 0.05 * (ratio ** 3) * num_turns
        elif bend_radius_mm >= 10:
            # Severe bending: significant loss
            ratio = MIN_BEND_RADIUS_MM / bend_radius_mm
            return 0.5 * (ratio ** 4) * num_turns
        else:
            # Extreme bending: very high loss, possible fiber damage
            ratio = MIN_BEND_RADIUS_MM / bend_radius_mm
            return 5.0 * (ratio ** 5) * num_turns

    def signal_quality(loss_db: float) -> str:
        """Characterize signal quality based on total loss."""
        if loss_db < 0.1:
            return "Excellent"
        elif loss_db < 0.5:
            return "Good"
        elif loss_db < 1.0:
            return "Acceptable"
        elif loss_db < 3.0:
            return "Degraded - monitor closely"
        else:
            return "CRITICAL - replace/re-route"

    print(f"\n  Fiber parameters:")
    print(f"    Core diameter:     {CORE_RADIUS*2*1e6:.1f} um")
    print(f"    Cladding diameter: {CLADDING_RADIUS*2*1e6:.1f} um")
    print(f"    Wavelength:        {WAVELENGTH*1e9:.0f} nm")
    print(f"    Min bend radius:   {MIN_BEND_RADIUS_MM} mm (manufacturer spec)")

    radii = [5, 8, 10, 12, 15, 18, 20, 25, 30, 40, 50]
    print(f"\n  Single turn bend loss analysis:")
    print(f"  {'Radius (mm)':>12s}  {'Loss (dB)':>10s}  {'vs Min':>8s}  {'Quality'}")
    print(f"  {'-'*12}  {'-'*10}  {'-'*8}  {'-'*25}")

    for r in radii:
        loss = bend_loss_db(r)
        vs_min = f"{r/MIN_BEND_RADIUS_MM:.2f}x"
        quality = signal_quality(loss)
        marker = " <<<" if r == MIN_BEND_RADIUS_MM else ""
        print(f"  {r:>10d} mm  {loss:>10.4f}  {vs_min:>8s}  {quality}{marker}")

    # Service loop analysis
    print(f"\n  Service loop impact (10 turns of excess cable):")
    print(f"  {'Spool Radius':>14s}  {'Loss/turn':>10s}  {'10 turns':>10s}  {'Quality'}")
    print(f"  {'-'*14}  {'-'*10}  {'-'*10}  {'-'*25}")

    spool_radii = [15, 20, 25, 30, 50, 75, 100]
    for r in spool_radii:
        loss_1 = bend_loss_db(r, 1.0)
        loss_10 = bend_loss_db(r, 10.0)
        quality = signal_quality(loss_10)
        print(f"  {r:>12d} mm  {loss_1:>10.4f}  {loss_10:>10.4f}  {quality}")

    print(f"\n  Key insight: Service loops (cable spools for distance equalization)")
    print(f"  must use radius >= {MIN_BEND_RADIUS_MM}mm to avoid signal degradation.")
    print(f"  A spool with 10 turns at 50mm radius adds only ~0.1 dB loss.")
    print()


# =============================================================================
# DEMO 4: NUMA-Aware NIC Placement Analyzer
# =============================================================================

def demo_numa_nic_placement():
    """
    Analyze the latency impact of NIC placement relative to CPU NUMA
    topology. Cross-NUMA access is a common source of unexpected latency.
    """
    print("=" * 70)
    print("DEMO 4: NUMA-Aware NIC Placement Analyzer")
    print("=" * 70)

    # Model a dual-socket server
    class NUMANode:
        def __init__(self, node_id: int, cpu_socket: int,
                     pcie_slots: list, memory_gb: int):
            self.node_id = node_id
            self.cpu_socket = cpu_socket
            self.pcie_slots = pcie_slots
            self.memory_gb = memory_gb

    class NICConfig:
        def __init__(self, name: str, pcie_slot: int, function: str):
            self.name = name
            self.pcie_slot = pcie_slot
            self.function = function  # "orders", "feed_a", "feed_b", "logging"

    # Server topology
    numa_nodes = [
        NUMANode(0, 0, [0, 1, 2, 3], 256),
        NUMANode(1, 1, [4, 5, 6, 7], 256),
    ]

    # Latency model
    LOCAL_MEM_ACCESS_NS = 80     # Local NUMA node memory access
    REMOTE_MEM_ACCESS_NS = 180   # Cross-NUMA memory access
    LOCAL_PCIE_DMA_NS = 50       # DMA from local PCIe device
    REMOTE_PCIE_DMA_NS = 200     # DMA from remote PCIe device (cross-QPI/UPI)

    configs = {
        "Optimal (all on NUMA 0)": [
            NICConfig("Solarflare X2522", 0, "orders"),
            NICConfig("Solarflare X2522", 1, "feed_a"),
            NICConfig("Mellanox CX-6", 2, "feed_b"),
        ],
        "Suboptimal (orders cross-NUMA)": [
            NICConfig("Solarflare X2522", 5, "orders"),   # Wrong NUMA!
            NICConfig("Solarflare X2522", 1, "feed_a"),
            NICConfig("Mellanox CX-6", 2, "feed_b"),
        ],
        "Split (feeds on NUMA 1)": [
            NICConfig("Solarflare X2522", 0, "orders"),
            NICConfig("Solarflare X2522", 5, "feed_a"),   # Cross-NUMA
            NICConfig("Mellanox CX-6", 6, "feed_b"),      # Cross-NUMA
        ],
        "Worst case (all cross-NUMA)": [
            NICConfig("Solarflare X2522", 5, "orders"),
            NICConfig("Solarflare X2522", 6, "feed_a"),
            NICConfig("Mellanox CX-6", 7, "feed_b"),
        ],
    }

    # Assume trading app runs on NUMA node 0
    APP_NUMA_NODE = 0

    print(f"\n  Server: Dual-socket, trading application pinned to NUMA node {APP_NUMA_NODE}")
    print(f"  NUMA 0 PCIe slots: {numa_nodes[0].pcie_slots}")
    print(f"  NUMA 1 PCIe slots: {numa_nodes[1].pcie_slots}")
    print(f"\n  Access latencies:")
    print(f"    Local NUMA memory:  {LOCAL_MEM_ACCESS_NS} ns")
    print(f"    Remote NUMA memory: {REMOTE_MEM_ACCESS_NS} ns")
    print(f"    Local PCIe DMA:     {LOCAL_PCIE_DMA_NS} ns")
    print(f"    Remote PCIe DMA:    {REMOTE_PCIE_DMA_NS} ns")

    for config_name, nics in configs.items():
        print(f"\n  Configuration: {config_name}")
        print(f"  {'NIC':<25s}  {'Slot':>4s}  {'NUMA':>4s}  {'Local?':>6s}  {'DMA Cost':>10s}  {'Penalty':>10s}")
        print(f"  {'-'*25}  {'-'*4}  {'-'*4}  {'-'*6}  {'-'*10}  {'-'*10}")

        total_penalty = 0
        for nic in nics:
            nic_numa = 0 if nic.pcie_slot in numa_nodes[0].pcie_slots else 1
            is_local = nic_numa == APP_NUMA_NODE
            dma_cost = LOCAL_PCIE_DMA_NS if is_local else REMOTE_PCIE_DMA_NS
            penalty = 0 if is_local else (REMOTE_PCIE_DMA_NS - LOCAL_PCIE_DMA_NS)
            total_penalty += penalty

            label = f"{nic.name} ({nic.function})"
            local_str = "Yes" if is_local else "NO"
            penalty_str = f"+{penalty} ns" if penalty > 0 else "0 ns"
            print(f"  {label:<25s}  {nic.pcie_slot:>4d}  {nic_numa:>4d}  {local_str:>6s}  {dma_cost:>7d} ns  {penalty_str:>10s}")

        print(f"  Total cross-NUMA penalty: +{total_penalty} ns per message cycle")

    print()


# =============================================================================
# DEMO 5: Thermal Throttling Latency Impact Simulator
# =============================================================================

def demo_thermal_throttling():
    """
    Simulate how CPU thermal throttling affects trading latency.
    When cooling is insufficient, CPUs reduce frequency to prevent
    damage, directly increasing instruction execution time.
    """
    print("=" * 70)
    print("DEMO 5: Thermal Throttling Latency Impact Simulator")
    print("=" * 70)

    # CPU frequency model
    BASE_FREQ_GHZ = 3.8         # Base frequency
    TURBO_FREQ_GHZ = 5.0        # Maximum turbo frequency
    THROTTLE_FREQ_GHZ = 2.0     # Heavily throttled frequency

    # Temperature thresholds (Celsius)
    TEMP_NOMINAL = 55            # Normal operating temperature
    TEMP_TURBO_CUTOFF = 72       # Turbo boost disabled
    TEMP_THROTTLE_START = 85     # Thermal throttling begins
    TEMP_THROTTLE_SEVERE = 95    # Severe throttling
    TEMP_SHUTDOWN = 105          # Emergency shutdown

    def cpu_freq_at_temp(temp_c: float) -> float:
        """Model CPU frequency as a function of temperature."""
        if temp_c <= TEMP_TURBO_CUTOFF:
            return TURBO_FREQ_GHZ
        elif temp_c <= TEMP_THROTTLE_START:
            # Linear ramp from turbo to base
            ratio = (temp_c - TEMP_TURBO_CUTOFF) / (TEMP_THROTTLE_START - TEMP_TURBO_CUTOFF)
            return TURBO_FREQ_GHZ - ratio * (TURBO_FREQ_GHZ - BASE_FREQ_GHZ)
        elif temp_c <= TEMP_THROTTLE_SEVERE:
            # Linear ramp from base to throttled
            ratio = (temp_c - TEMP_THROTTLE_START) / (TEMP_THROTTLE_SEVERE - TEMP_THROTTLE_START)
            return BASE_FREQ_GHZ - ratio * (BASE_FREQ_GHZ - THROTTLE_FREQ_GHZ)
        else:
            return THROTTLE_FREQ_GHZ

    # A typical trading critical path: ~500 instructions
    CRITICAL_PATH_INSTRUCTIONS = 500

    def latency_at_freq(freq_ghz: float) -> float:
        """Calculate critical-path latency at a given CPU frequency."""
        cycles_per_ns = freq_ghz  # 1 GHz = 1 cycle/ns
        # Assume ~1 IPC (instructions per cycle) for this workload
        return CRITICAL_PATH_INSTRUCTIONS / cycles_per_ns

    print(f"\n  CPU: {BASE_FREQ_GHZ} GHz base / {TURBO_FREQ_GHZ} GHz turbo")
    print(f"  Critical path: {CRITICAL_PATH_INSTRUCTIONS} instructions")

    temps = list(range(40, 101, 5))
    print(f"\n  {'Temp (C)':>9s}  {'Freq (GHz)':>11s}  {'Latency (ns)':>13s}  {'vs Turbo':>10s}  {'Status'}")
    print(f"  {'-'*9}  {'-'*11}  {'-'*13}  {'-'*10}  {'-'*25}")

    turbo_latency = latency_at_freq(TURBO_FREQ_GHZ)

    for temp in temps:
        freq = cpu_freq_at_temp(temp)
        latency = latency_at_freq(freq)
        delta = latency - turbo_latency
        delta_pct = (delta / turbo_latency) * 100

        if temp <= TEMP_TURBO_CUTOFF:
            status = "Turbo active"
        elif temp <= TEMP_THROTTLE_START:
            status = "Turbo disabled"
        elif temp <= TEMP_THROTTLE_SEVERE:
            status = "THROTTLING"
        elif temp < TEMP_SHUTDOWN:
            status = "SEVERE THROTTLE"
        else:
            status = "SHUTDOWN IMMINENT"

        print(f"  {temp:>7d} C  {freq:>9.2f} GHz  {latency:>11.1f} ns  +{delta:>6.1f} ns  {status}")

    # Impact summary
    nominal_lat = latency_at_freq(cpu_freq_at_temp(TEMP_NOMINAL))
    throttled_lat = latency_at_freq(cpu_freq_at_temp(TEMP_THROTTLE_SEVERE))
    print(f"\n  Impact summary:")
    print(f"    Nominal ({TEMP_NOMINAL}C):  {nominal_lat:.1f} ns")
    print(f"    Throttled ({TEMP_THROTTLE_SEVERE}C): {throttled_lat:.1f} ns")
    print(f"    Difference:      +{throttled_lat - nominal_lat:.1f} ns ({(throttled_lat/nominal_lat - 1)*100:.0f}% slower)")
    print(f"\n  In a race measured in nanoseconds, a cooling failure that raises")
    print(f"  CPU temp from {TEMP_NOMINAL}C to {TEMP_THROTTLE_SEVERE}C costs +{throttled_lat - nominal_lat:.0f} ns on the critical path.")
    print()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================

KEY_TAKEAWAYS = """
================================================================================
  KEY TAKEAWAYS
================================================================================

  1. RACK LAYOUT directly impacts latency. Place the most critical server
     closest to the fiber entry point (cross-connect patch panel). Use
     1U airflow gaps between all servers to prevent thermal throttling.

  2. SWITCH TOPOLOGY matters: every switch hop adds 300-500 ns. The ideal
     HFT configuration eliminates switches entirely with direct cross-
     connects. When switches are needed, leaf-spine provides predictable
     2-hop latency.

  3. CABLE MANAGEMENT is engineering, not housekeeping. Fiber bend radius
     violations cause signal degradation. A/B feed physical separation
     prevents correlated failures. Service loops must maintain minimum
     bend radius.

  4. DISTANCE EQUALIZATION ensures fair access. Exchanges add fiber spools
     to shorter cross-connects so all participants have identical
     propagation delay. This is verified with OTDR measurements.

  5. NUMA AFFINITY for NIC placement eliminates 100-300 ns of cross-socket
     penalty per DMA operation. Always place the order-entry NIC on the
     same NUMA node as the trading application thread.
================================================================================
"""


if __name__ == "__main__":
    demo_rack_layout_planner()
    demo_switch_topology_comparison()
    demo_fiber_bend_loss()
    demo_numa_nic_placement()
    demo_thermal_throttling()
    print(KEY_TAKEAWAYS)

# =============================================================================
# FURTHER READING
# =============================================================================
# - CME Group — Co-Location Services overview: cabinet power tiers
#   (4.25/8.5/17 kW), cooling, equidistant cabling to the meet-me area —
#   https://www.cmegroup.com/globex/files/CME-Co-Location-Services-Overview.pdf
# - CME Group — Co-Location & Data Center Services (facility spec, GLink,
#   remote hands) — https://www.cmegroup.com/solutions/co-location.html
# - IEEE 1588 — Precision Time Protocol, used for hardware timestamping and
#   sub-microsecond clock sync in colo racks (cited by name; IEEE standard).
# =============================================================================
