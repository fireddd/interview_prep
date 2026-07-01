"""
Exercise -- Day 69: PTP & Timestamps
======================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_69.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: What is the primary advantage of PTP (IEEE 1588) over NTP for HFT?
    A) PTP uses fewer network packets
    B) PTP achieves sub-microsecond synchronization vs NTP's 1-10ms
    C) PTP does not require any network communication
    D) PTP works only over InfiniBand, making it inherently faster

Q2: In the PTP message exchange, a master sends a Sync message at time T1
    and the slave receives it at T2. The slave sends a Delay_Req at T3 and
    the master timestamps its arrival as T4. What is the formula for clock
    offset?
    A) (T2 - T1 + T4 - T3) / 2
    B) ((T2 - T1) - (T4 - T3)) / 2
    C) (T4 - T1) - (T3 - T2)
    D) (T2 + T4) - (T1 + T3)

Q3: Why does hardware timestamping in the NIC PHY layer produce more
    accurate timestamps than software timestamping?
    A) Hardware timestamps use a higher-resolution clock crystal
    B) Hardware timestamping eliminates OS scheduling jitter, interrupt
       latency, and kernel stack delays by capturing the timestamp at
       the physical layer
    C) Software timestamps are always rounded to the nearest millisecond
    D) Hardware timestamps are encrypted and therefore more reliable

Q4: What does the Best Master Clock Algorithm (BMCA) determine?
    A) The optimal network path for Sync messages
    B) Which clock in the PTP domain should serve as the grandmaster
       based on priority, accuracy, and clock class
    C) The maximum number of slaves a master can synchronize
    D) The frequency at which Sync messages should be sent

Q5: A crystal oscillator with 1 ppm drift accumulates how much error
    per second?
    A) 1 nanosecond
    B) 1 microsecond
    C) 1 millisecond
    D) 10 microseconds

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  PTP (IEEE 1588) achieves sub-microsecond accuracy with hardware
        timestamping, while NTP typically achieves 1-10ms over the internet
        and ~100us on a LAN. For HFT where microseconds matter, PTP is
        essential.

Q2 = B  Clock offset = ((T2-T1) - (T4-T3)) / 2. This formula cancels out
        the symmetric path delay. (T2-T1) includes offset + delay, while
        (T4-T3) includes delay - offset. Subtracting eliminates delay.

Q3 = B  Hardware timestamping captures the precise moment a packet crosses
        the PHY layer, eliminating all OS jitter from interrupt handling,
        context switching, and kernel network stack processing. This can
        reduce timestamp uncertainty from microseconds to nanoseconds.

Q4 = B  The BMCA compares clock attributes -- priority1, clock class,
        accuracy, variance, priority2, and clock identity -- to elect
        the most accurate and stable clock as the grandmaster for the
        PTP domain.

Q5 = B  1 ppm (part per million) means 1 microsecond of drift per second.
        Over a trading day (6.5 hours), that is ~23.4 ms of accumulated
        error without periodic resynchronization. Atomic clocks have drift
        as low as 0.01 ppb.
"""

import struct
import time
import math
import random
from collections import namedtuple
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: PTP Clock Offset and Path Delay Calculator
# =============================================================================

def exercise_1_ptp_offset_delay():
    """
    Implement PTP clock offset and path delay calculation from timestamps.

    Given the four PTP timestamps:
        T1: Master sends Sync message
        T2: Slave receives Sync message
        T3: Slave sends Delay_Req message
        T4: Master receives Delay_Req message

    Calculate:
        clock_offset = ((T2 - T1) - (T4 - T3)) / 2
        path_delay   = ((T2 - T1) + (T4 - T3)) / 2

    Args:
        t1, t2, t3, t4: float timestamps in seconds (e.g., 1000.000001)

    Returns:
        dict with keys:
            "offset_ns": clock offset in nanoseconds (float)
            "delay_ns": path delay in nanoseconds (float)
            "offset_direction": "slave_ahead" if offset > 0 else "slave_behind"
    """

    def calculate_ptp(t1: float, t2: float, t3: float, t4: float) -> dict:
        # TODO: Implement this function
        pass

    print("Exercise 1: PTP Clock Offset and Path Delay Calculator")

    test_cases = [
        # (t1, t2, t3, t4, description)
        (1000.000000000, 1000.000000500, 1000.000001000, 1000.000001450,
         "Symmetric path, slave slightly ahead"),
        (1000.000000000, 1000.000000200, 1000.000001000, 1000.000001300,
         "Symmetric path, 100ns each way"),
        (1000.000000000, 1000.000005050, 1000.000010000, 1000.000014950,
         "Larger delay, slave ahead by 50ns"),
        (1000.000000000, 1000.000000100, 1000.000001000, 1000.000001200,
         "Slave behind master"),
    ]

    for t1, t2, t3, t4, desc in test_cases:
        result = calculate_ptp(t1, t2, t3, t4)
        if result:
            print(f"  {desc}")
            print(f"    Offset: {result['offset_ns']:.1f} ns "
                  f"({result['offset_direction']})")
            print(f"    Path delay: {result['delay_ns']:.1f} ns")


# =============================================================================
# EXERCISE 2: PTP Message Exchange Simulator
# =============================================================================

def exercise_2_ptp_message_exchange():
    """
    Simulate a PTP message exchange between a master and slave clock.

    Implement PTPClock and the message exchange protocol:

    PTPClock:
        - __init__(name, initial_offset_ns, drift_ppm):
            name: clock identifier
            initial_offset_ns: offset from true time in nanoseconds
            drift_ppm: clock drift in parts per million
        - get_time(true_time: float) -> float:
            Return this clock's view of time, incorporating offset and drift.
            clock_time = true_time + (initial_offset_ns / 1e9) + (true_time * drift_ppm / 1e6)
        - adjust(correction_ns: float):
            Adjust the clock's offset by correction_ns.

    ptp_sync_round(master, slave, true_time, path_delay_ns):
        Simulate one PTP sync exchange:
        1. T1 = master.get_time(true_time) -- master sends Sync
        2. T2 = slave.get_time(true_time + path_delay_ns/1e9) -- slave receives
        3. T3 = slave.get_time(true_time + 0.001) -- slave sends Delay_Req
        4. T4 = master.get_time(true_time + 0.001 + path_delay_ns/1e9)
        5. Calculate offset and apply correction to slave
        Return: measured offset in nanoseconds
    """

    class PTPClock:
        def __init__(self, name: str, initial_offset_ns: float, drift_ppm: float):
            # TODO: Implement this function
            pass

        def get_time(self, true_time: float) -> float:
            # TODO: Implement this function
            pass

        def adjust(self, correction_ns: float):
            # TODO: Implement this function
            pass

    def ptp_sync_round(master, slave, true_time: float,
                       path_delay_ns: float) -> float:
        # TODO: Implement this function
        pass

    print("\nExercise 2: PTP Message Exchange Simulator")

    master = PTPClock("Grandmaster", 0, 0.0)
    slave = PTPClock("Slave-1", 5000, 0.1)

    print(f"  Initial slave offset: 5000 ns, drift: 0.1 ppm")
    for i in range(5):
        true_time = 1000.0 + i * 1.0
        measured = ptp_sync_round(master, slave, true_time, 500.0)
        if measured is not None:
            print(f"  Round {i+1}: measured offset = {measured:.1f} ns, "
                  f"slave internal offset = {slave.initial_offset_ns:.1f} ns")


# =============================================================================
# EXERCISE 3: Hardware vs Software Timestamping Comparison
# =============================================================================

def exercise_3_hw_vs_sw_timestamps():
    """
    Simulate and compare hardware vs software timestamping accuracy.

    Model the timestamp jitter sources:

    software_timestamp(true_time, rng):
        Adds jitter from multiple sources:
        - Interrupt latency: uniform 1-10 us
        - Kernel scheduling: uniform 0-5 us
        - Network stack processing: uniform 2-8 us
        Return: true_time + total_jitter_seconds

    hardware_timestamp(true_time, rng):
        Adds only PHY-level jitter:
        - PHY serialization jitter: uniform 0-50 ns
        Return: true_time + jitter_seconds

    Run N=1000 samples for each, then compute:
        - mean_error_ns: average absolute error from true_time
        - max_error_ns: worst case error
        - std_dev_ns: standard deviation of errors
        - p99_error_ns: 99th percentile error

    Return dict with keys: "hw" and "sw", each containing the stats above.
    """

    def software_timestamp(true_time: float, rng: random.Random) -> float:
        # TODO: Implement this function
        pass

    def hardware_timestamp(true_time: float, rng: random.Random) -> float:
        # TODO: Implement this function
        pass

    def compare_timestamping(n_samples: int = 1000, seed: int = 42) -> dict:
        # TODO: Implement this function
        pass

    print("\nExercise 3: Hardware vs Software Timestamping Comparison")
    result = compare_timestamping()
    if result:
        for mode in ["sw", "hw"]:
            stats = result[mode]
            print(f"  {mode.upper()} Timestamping:")
            print(f"    Mean error:  {stats['mean_error_ns']:.1f} ns")
            print(f"    Max error:   {stats['max_error_ns']:.1f} ns")
            print(f"    Std dev:     {stats['std_dev_ns']:.1f} ns")
            print(f"    P99 error:   {stats['p99_error_ns']:.1f} ns")


# =============================================================================
# EXERCISE 4: Best Master Clock Algorithm (BMCA)
# =============================================================================

def exercise_4_bmca():
    """
    Implement a simplified BMCA (Best Master Clock Algorithm) to elect
    a grandmaster clock from a set of candidate clocks.

    ClockProperties (use a dict or named tuple):
        - clock_id: str (unique identifier)
        - priority1: int (0-255, lower is better)
        - clock_class: int (6=primary, 7=primary-holdover, 52=degraded,
                           187=default, 255=slave-only)
        - accuracy: int (nanoseconds of accuracy, lower is better)
        - variance: int (stability measure, lower is better)
        - priority2: int (0-255, tiebreaker, lower is better)

    bmca_compare(clock_a, clock_b) -> str:
        Compare two clocks according to BMCA precedence:
        1. Lower priority1 wins
        2. Lower clock_class wins
        3. Lower accuracy wins
        4. Lower variance wins
        5. Lower priority2 wins
        6. Lower clock_id (lexicographic) wins
        Return the clock_id of the winner.

    elect_grandmaster(clocks: list) -> str:
        Run BMCA across all clocks, return the winning clock_id.
        Exclude any clock with clock_class == 255 (slave-only).
    """

    def bmca_compare(clock_a: dict, clock_b: dict) -> str:
        # TODO: Implement this function
        pass

    def elect_grandmaster(clocks: list) -> str:
        # TODO: Implement this function
        pass

    print("\nExercise 4: Best Master Clock Algorithm (BMCA)")

    clocks = [
        {"clock_id": "GPS-Primary", "priority1": 10, "clock_class": 6,
         "accuracy": 25, "variance": 100, "priority2": 128},
        {"clock_id": "Atomic-Backup", "priority1": 20, "clock_class": 6,
         "accuracy": 10, "variance": 50, "priority2": 128},
        {"clock_id": "Crystal-Local", "priority1": 128, "clock_class": 187,
         "accuracy": 1000, "variance": 5000, "priority2": 128},
        {"clock_id": "Slave-Only", "priority1": 255, "clock_class": 255,
         "accuracy": 10000, "variance": 10000, "priority2": 255},
        {"clock_id": "Holdover-DC2", "priority1": 10, "clock_class": 7,
         "accuracy": 50, "variance": 200, "priority2": 100},
    ]

    winner = elect_grandmaster(clocks)
    if winner:
        print(f"  Elected grandmaster: {winner}")

    pairs = [
        ("GPS-Primary", "Atomic-Backup"),
        ("GPS-Primary", "Holdover-DC2"),
        ("Crystal-Local", "Holdover-DC2"),
    ]
    clock_map = {c["clock_id"]: c for c in clocks}
    for id_a, id_b in pairs:
        result = bmca_compare(clock_map[id_a], clock_map[id_b])
        if result:
            print(f"  {id_a} vs {id_b} -> winner: {result}")


# =============================================================================
# EXERCISE 5: Clock Drift and MiFID II Compliance Checker
# =============================================================================

def exercise_5_drift_compliance():
    """
    Model clock drift over time and check MiFID II compliance.

    MiFID II requires HFT timestamps to be within 1 microsecond of UTC.

    simulate_clock_drift(drift_ppm, sync_interval_s, duration_s):
        Simulate a clock that drifts at drift_ppm and is corrected by PTP
        every sync_interval_s seconds.

        At each second:
            - Drift accumulates: drift_ppm microseconds per second
            - Every sync_interval_s, the clock is corrected back to 0 offset
            - Record max drift between syncs

        Returns dict:
            "max_drift_us": maximum drift in microseconds seen at any point
            "mifid_compliant": True if max_drift_us < 1.0
            "time_to_breach_s": seconds until drift exceeds 1us (None if never)
            "drift_history": list of (time_s, drift_us) tuples sampled each second

    check_oscillator_compliance(oscillator_type):
        Given oscillator type, return drift info:
        - "crystal": 1.0 ppm
        - "tcxo": 0.1 ppm  (temperature-compensated)
        - "ocxo": 0.01 ppm (oven-controlled)
        - "atomic": 0.00001 ppm
        For each, calculate max sync interval (seconds) to stay MiFID II
        compliant (max drift < 1 us).
    """

    def simulate_clock_drift(drift_ppm: float, sync_interval_s: int,
                             duration_s: int) -> dict:
        # TODO: Implement this function
        pass

    def check_oscillator_compliance(oscillator_type: str) -> dict:
        # TODO: Implement this function
        pass

    print("\nExercise 5: Clock Drift and MiFID II Compliance Checker")

    configs = [
        (1.0, 1, 60),
        (1.0, 2, 60),
        (0.1, 10, 60),
        (0.01, 100, 600),
    ]

    for drift, interval, duration in configs:
        result = simulate_clock_drift(drift, interval, duration)
        if result:
            status = "PASS" if result["mifid_compliant"] else "FAIL"
            print(f"  Drift={drift} ppm, sync every {interval}s: "
                  f"max_drift={result['max_drift_us']:.3f} us [{status}]")

    print()
    for osc_type in ["crystal", "tcxo", "ocxo", "atomic"]:
        info = check_oscillator_compliance(osc_type)
        if info:
            print(f"  {osc_type:>10}: drift={info['drift_ppm']} ppm, "
                  f"max sync interval = {info['max_sync_interval_s']:.1f} s")


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_ptp_offset_delay():
    def calculate_ptp(t1: float, t2: float, t3: float, t4: float) -> dict:
        forward = t2 - t1
        reverse = t4 - t3
        offset_s = (forward - reverse) / 2
        delay_s = (forward + reverse) / 2
        offset_ns = offset_s * 1e9
        delay_ns = delay_s * 1e9
        return {
            "offset_ns": offset_ns,
            "delay_ns": delay_ns,
            "offset_direction": "slave_ahead" if offset_ns > 0 else "slave_behind",
        }

    print("Solution 1: PTP Clock Offset and Path Delay Calculator")

    test_cases = [
        (1000.000000000, 1000.000000500, 1000.000001000, 1000.000001450,
         "Symmetric path, slave slightly ahead"),
        (1000.000000000, 1000.000000200, 1000.000001000, 1000.000001300,
         "Symmetric path, 100ns each way"),
        (1000.000000000, 1000.000005050, 1000.000010000, 1000.000014950,
         "Larger delay, slave ahead by 50ns"),
        (1000.000000000, 1000.000000100, 1000.000001000, 1000.000001200,
         "Slave behind master"),
    ]

    for t1, t2, t3, t4, desc in test_cases:
        result = calculate_ptp(t1, t2, t3, t4)
        print(f"  {desc}")
        print(f"    Offset: {result['offset_ns']:.1f} ns "
              f"({result['offset_direction']})")
        print(f"    Path delay: {result['delay_ns']:.1f} ns")


def solution_2_ptp_message_exchange():
    class PTPClock:
        def __init__(self, name: str, initial_offset_ns: float, drift_ppm: float):
            self.name = name
            self.initial_offset_ns = initial_offset_ns
            self.drift_ppm = drift_ppm

        def get_time(self, true_time: float) -> float:
            return (true_time
                    + self.initial_offset_ns / 1e9
                    + true_time * self.drift_ppm / 1e6)

        def adjust(self, correction_ns: float):
            self.initial_offset_ns -= correction_ns

    def ptp_sync_round(master, slave, true_time: float,
                       path_delay_ns: float) -> float:
        t1 = master.get_time(true_time)
        t2 = slave.get_time(true_time + path_delay_ns / 1e9)
        t3 = slave.get_time(true_time + 0.001)
        t4 = master.get_time(true_time + 0.001 + path_delay_ns / 1e9)

        forward = t2 - t1
        reverse = t4 - t3
        offset_s = (forward - reverse) / 2
        offset_ns = offset_s * 1e9

        slave.adjust(offset_ns)
        return offset_ns

    print("\nSolution 2: PTP Message Exchange Simulator")

    master = PTPClock("Grandmaster", 0, 0.0)
    slave = PTPClock("Slave-1", 5000, 0.1)

    print(f"  Initial slave offset: 5000 ns, drift: 0.1 ppm")
    for i in range(5):
        true_time = 1000.0 + i * 1.0
        measured = ptp_sync_round(master, slave, true_time, 500.0)
        print(f"  Round {i+1}: measured offset = {measured:.1f} ns, "
              f"slave internal offset = {slave.initial_offset_ns:.1f} ns")


def solution_3_hw_vs_sw_timestamps():
    def software_timestamp(true_time: float, rng: random.Random) -> float:
        interrupt_jitter_us = rng.uniform(1, 10)
        scheduling_jitter_us = rng.uniform(0, 5)
        stack_jitter_us = rng.uniform(2, 8)
        total_jitter_s = (interrupt_jitter_us + scheduling_jitter_us
                          + stack_jitter_us) / 1e6
        return true_time + total_jitter_s

    def hardware_timestamp(true_time: float, rng: random.Random) -> float:
        phy_jitter_ns = rng.uniform(0, 50)
        return true_time + phy_jitter_ns / 1e9

    def compare_timestamping(n_samples: int = 1000, seed: int = 42) -> dict:
        rng = random.Random(seed)
        true_time = 1000.0

        sw_errors_ns = []
        hw_errors_ns = []

        for _ in range(n_samples):
            sw_ts = software_timestamp(true_time, rng)
            sw_errors_ns.append(abs(sw_ts - true_time) * 1e9)

            hw_ts = hardware_timestamp(true_time, rng)
            hw_errors_ns.append(abs(hw_ts - true_time) * 1e9)

        def compute_stats(errors):
            errors_sorted = sorted(errors)
            n = len(errors_sorted)
            mean_err = sum(errors) / n
            max_err = max(errors)
            variance = sum((e - mean_err) ** 2 for e in errors) / n
            std_dev = math.sqrt(variance)
            p99_idx = int(n * 0.99) - 1
            p99_err = errors_sorted[p99_idx]
            return {
                "mean_error_ns": mean_err,
                "max_error_ns": max_err,
                "std_dev_ns": std_dev,
                "p99_error_ns": p99_err,
            }

        return {
            "sw": compute_stats(sw_errors_ns),
            "hw": compute_stats(hw_errors_ns),
        }

    print("\nSolution 3: Hardware vs Software Timestamping Comparison")
    result = compare_timestamping()
    for mode in ["sw", "hw"]:
        stats = result[mode]
        print(f"  {mode.upper()} Timestamping:")
        print(f"    Mean error:  {stats['mean_error_ns']:.1f} ns")
        print(f"    Max error:   {stats['max_error_ns']:.1f} ns")
        print(f"    Std dev:     {stats['std_dev_ns']:.1f} ns")
        print(f"    P99 error:   {stats['p99_error_ns']:.1f} ns")


def solution_4_bmca():
    def bmca_compare(clock_a: dict, clock_b: dict) -> str:
        criteria = ["priority1", "clock_class", "accuracy",
                    "variance", "priority2"]
        for key in criteria:
            if clock_a[key] < clock_b[key]:
                return clock_a["clock_id"]
            elif clock_a[key] > clock_b[key]:
                return clock_b["clock_id"]
        if clock_a["clock_id"] <= clock_b["clock_id"]:
            return clock_a["clock_id"]
        return clock_b["clock_id"]

    def elect_grandmaster(clocks: list) -> str:
        eligible = [c for c in clocks if c["clock_class"] != 255]
        if not eligible:
            return None
        best = eligible[0]
        for c in eligible[1:]:
            winner_id = bmca_compare(best, c)
            if winner_id == c["clock_id"]:
                best = c
        return best["clock_id"]

    print("\nSolution 4: Best Master Clock Algorithm (BMCA)")

    clocks = [
        {"clock_id": "GPS-Primary", "priority1": 10, "clock_class": 6,
         "accuracy": 25, "variance": 100, "priority2": 128},
        {"clock_id": "Atomic-Backup", "priority1": 20, "clock_class": 6,
         "accuracy": 10, "variance": 50, "priority2": 128},
        {"clock_id": "Crystal-Local", "priority1": 128, "clock_class": 187,
         "accuracy": 1000, "variance": 5000, "priority2": 128},
        {"clock_id": "Slave-Only", "priority1": 255, "clock_class": 255,
         "accuracy": 10000, "variance": 10000, "priority2": 255},
        {"clock_id": "Holdover-DC2", "priority1": 10, "clock_class": 7,
         "accuracy": 50, "variance": 200, "priority2": 100},
    ]

    winner = elect_grandmaster(clocks)
    print(f"  Elected grandmaster: {winner}")

    pairs = [
        ("GPS-Primary", "Atomic-Backup"),
        ("GPS-Primary", "Holdover-DC2"),
        ("Crystal-Local", "Holdover-DC2"),
    ]
    clock_map = {c["clock_id"]: c for c in clocks}
    for id_a, id_b in pairs:
        result = bmca_compare(clock_map[id_a], clock_map[id_b])
        print(f"  {id_a} vs {id_b} -> winner: {result}")


def solution_5_drift_compliance():
    def simulate_clock_drift(drift_ppm: float, sync_interval_s: int,
                             duration_s: int) -> dict:
        drift_history = []
        max_drift_us = 0.0
        time_to_breach_s = None
        current_drift_us = 0.0

        for t in range(duration_s):
            current_drift_us += drift_ppm
            if current_drift_us > max_drift_us:
                max_drift_us = current_drift_us
            if time_to_breach_s is None and current_drift_us >= 1.0:
                time_to_breach_s = t + 1
            drift_history.append((t + 1, current_drift_us))
            if (t + 1) % sync_interval_s == 0:
                current_drift_us = 0.0

        return {
            "max_drift_us": max_drift_us,
            "mifid_compliant": max_drift_us < 1.0,
            "time_to_breach_s": time_to_breach_s,
            "drift_history": drift_history,
        }

    def check_oscillator_compliance(oscillator_type: str) -> dict:
        drift_map = {
            "crystal": 1.0,
            "tcxo": 0.1,
            "ocxo": 0.01,
            "atomic": 0.00001,
        }
        drift_ppm = drift_map.get(oscillator_type)
        if drift_ppm is None:
            return None
        if drift_ppm == 0:
            max_interval = float("inf")
        else:
            max_interval = 1.0 / drift_ppm
        return {
            "oscillator_type": oscillator_type,
            "drift_ppm": drift_ppm,
            "max_sync_interval_s": max_interval,
        }

    print("\nSolution 5: Clock Drift and MiFID II Compliance Checker")

    configs = [
        (1.0, 1, 60),
        (1.0, 2, 60),
        (0.1, 10, 60),
        (0.01, 100, 600),
    ]

    for drift, interval, duration in configs:
        result = simulate_clock_drift(drift, interval, duration)
        status = "PASS" if result["mifid_compliant"] else "FAIL"
        print(f"  Drift={drift} ppm, sync every {interval}s: "
              f"max_drift={result['max_drift_us']:.3f} us [{status}]")

    print()
    for osc_type in ["crystal", "tcxo", "ocxo", "atomic"]:
        info = check_oscillator_compliance(osc_type)
        print(f"  {osc_type:>10}: drift={info['drift_ppm']} ppm, "
              f"max sync interval = {info['max_sync_interval_s']:.1f} s")


if __name__ == "__main__":
    exercise_1_ptp_offset_delay()
    exercise_2_ptp_message_exchange()
    exercise_3_hw_vs_sw_timestamps()
    exercise_4_bmca()
    exercise_5_drift_compliance()
    print("\n" + "=" * 60)
    print("SOLUTIONS")
    print("=" * 60)
    solution_1_ptp_offset_delay()
    solution_2_ptp_message_exchange()
    solution_3_hw_vs_sw_timestamps()
    solution_4_bmca()
    solution_5_drift_compliance()
