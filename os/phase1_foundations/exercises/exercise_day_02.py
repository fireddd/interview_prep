"""
Exercise -- Day 2: CPU Architecture
======================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_02.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: How many general-purpose registers does x86-64 provide, and which of the
    following is NOT one of them?
    A) 16 registers: RAX, RBX, RCX, RDX, RSI, RDI, RBP, RSP, R8-R15
    B) 8 registers: RAX, RBX, RCX, RDX, RSI, RDI, RBP, RSP
    C) 16 registers: RAX, RBX, RCX, RDX, RSI, RDI, RBP, RSP, R8-R15, plus
       XMM0 is also a general-purpose register
    D) 32 registers: RAX-R31 like ARM's register file

Q2: What are the five stages of a classic RISC pipeline, in order?
    A) Fetch, Decode, Execute, Memory Access, Write Back
    B) Fetch, Allocate, Execute, Retire, Commit
    C) Fetch, Decode, Schedule, Execute, Store
    D) Load, Decode, Compute, Store, Flush

Q3: Which of the following best describes typical cache latencies on a modern
    x86-64 processor?
    A) L1: ~1ns (4 cycles), L2: ~3-4ns (12 cycles), L3: ~10-12ns (40 cycles)
    B) L1: ~10ns, L2: ~50ns, L3: ~200ns
    C) L1: ~0.1ns, L2: ~0.5ns, L3: ~1ns
    D) All cache levels have the same latency; only capacity differs

Q4: When a branch misprediction occurs in a deeply pipelined CPU, what
    happens?
    A) The CPU pauses for one cycle and resumes with the correct branch
    B) All speculatively executed instructions after the branch must be
       flushed from the pipeline, wasting 10-20+ cycles on modern CPUs
    C) The CPU switches to a different hardware thread to hide the latency
    D) The branch predictor is permanently disabled for that branch address

Q5: What is the width of an AVX-512 register, and why does this matter
    for HFT applications?
    A) 128 bits; allows processing 2 doubles per instruction
    B) 256 bits; allows processing 4 doubles per instruction
    C) 512 bits (64 bytes); allows processing 8 doubles simultaneously,
       enabling vectorized pricing, risk calculations, and signal processing
    D) 1024 bits; but only available on GPUs, not relevant to HFT

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = A  x86-64 extended the original 8 GPRs (RAX-RSP) with R8-R15, giving
        16 total general-purpose registers. XMM/YMM/ZMM are SIMD registers,
        not general-purpose. ARM AArch64 has 31 GPRs, but x86-64 has 16.

Q2 = A  The classic 5-stage RISC pipeline (from Patterson & Hennessy) is:
        IF (Instruction Fetch), ID (Instruction Decode / Register Read),
        EX (Execute / ALU), MEM (Memory Access), WB (Write Back).

Q3 = A  Typical modern latencies: L1d ~1ns (~4 cycles at 4GHz), L2 ~3-4ns
        (~12 cycles), L3 ~10-12ns (~40 cycles). Main memory is ~60-100ns.
        Typical sizes: L1d 32-48KB, L2 256KB-1MB, L3 8-64MB (shared).
        For HFT, L1 hits vs L3 misses can mean 100x latency difference.

Q4 = B  A misprediction flushes all instructions fetched down the wrong
        path. On modern CPUs with 15-20+ stage pipelines, this wastes
        10-20 cycles. HFT code minimizes branches or makes them highly
        predictable (e.g., branchless comparisons, likely/unlikely hints).

Q5 = C  AVX-512 registers (ZMM0-ZMM31) are 512 bits = 64 bytes wide.
        This processes 8 double-precision floats or 16 single-precision
        floats in one instruction. HFT uses this for vectorized Greeks
        calculations, options pricing, and real-time signal processing.
        Caveat: AVX-512 can cause frequency throttling on some CPUs.
"""
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Easy    Time limit: 10 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Simulate Instruction Pipeline
# =============================================================================
def simulate_pipeline(instructions):
    """
    TODO: Simulate a classic 5-stage pipeline (Fetch, Decode, Execute,
    Memory, WriteBack) and detect RAW (Read After Write) data hazards.

    Args:
        instructions: list of dicts, each with:
            - "name": str, instruction identifier (e.g., "ADD R1, R2, R3")
            - "dest": str, destination register (e.g., "R1")
            - "src": list[str], source registers (e.g., ["R2", "R3"])

    Returns:
        list of dicts, one per cycle, each containing:
            - "cycle": int, the cycle number (1-based)
            - "stages": dict mapping stage name to instruction name or None
            - "stall": bool, whether a stall was inserted this cycle
            - "hazard": str or None, description of the hazard if stall

    Notes:
        A RAW hazard occurs when an instruction in Decode needs a register
        that a prior instruction in Execute or Memory has not yet written
        back. Insert a 1-cycle stall (bubble) for each such hazard.

    Example:
        instructions = [
            {"name": "ADD R1, R2, R3", "dest": "R1", "src": ["R2", "R3"]},
            {"name": "SUB R4, R1, R5", "dest": "R4", "src": ["R1", "R5"]},
        ]
        # SUB depends on R1 from ADD -> RAW hazard -> stall inserted
    """
    pass


# =============================================================================
# EXERCISE 2: Calculate Cache Hit Rates
# =============================================================================
def calculate_cache_hit_rate(accesses, cache_size, line_size, associativity):
    """
    TODO: Simulate a set-associative cache with LRU replacement policy.

    Args:
        accesses: list of int, memory addresses being accessed.
        cache_size: int, total cache size in bytes.
        line_size: int, size of each cache line in bytes.
        associativity: int, number of ways (1 = direct-mapped).

    Returns:
        dict with:
            - "hits": int, number of cache hits
            - "misses": int, number of cache misses
            - "hit_rate": float, hits / total accesses
            - "miss_rate": float, misses / total accesses

    Notes:
        - Number of sets = cache_size / (line_size * associativity)
        - Set index = (address // line_size) % num_sets
        - Tag = address // (line_size * num_sets)
        - On a miss with a full set, evict the LRU (least recently used) line.

    Example:
        accesses = [0, 64, 128, 0, 64, 256, 0]
        calculate_cache_hit_rate(accesses, 256, 64, 2)
        # -> {"hits": 3, "misses": 4, "hit_rate": 0.4286, "miss_rate": 0.5714}
    """
    pass


# =============================================================================
# EXERCISE 3: Branch Prediction Simulator
# =============================================================================
def branch_prediction_sim(branch_outcomes, predictor_type):
    """
    TODO: Simulate a 1-bit or 2-bit branch predictor.

    Args:
        branch_outcomes: list of bool, True = branch taken, False = not taken.
        predictor_type: str, either "1bit" or "2bit".

    Returns:
        dict with:
            - "predictions": list of bool, what the predictor predicted each time
            - "correct": int, number of correct predictions
            - "accuracy": float, correct / total predictions
            - "mispredictions": int, number of wrong predictions

    Notes:
        1-bit predictor:
            - State: last outcome. Start predicting Taken (True).
            - After each branch, update state to the actual outcome.
        2-bit saturating counter:
            - States: 0=Strongly Not Taken, 1=Weakly Not Taken,
                      2=Weakly Taken, 3=Strongly Taken
            - Start at state 2 (Weakly Taken).
            - Predict Taken if state >= 2, Not Taken if state < 2.
            - On taken: increment counter (saturate at 3).
            - On not taken: decrement counter (saturate at 0).

    Example:
        outcomes = [True, True, False, True, True, False, False, True]
        branch_prediction_sim(outcomes, "2bit")
        # -> accuracy around 0.625 depending on pattern
    """
    pass


# =============================================================================
# EXERCISE 4: Register Allocation Simulator
# =============================================================================
def allocate_registers(instructions, num_physical_regs):
    """
    TODO: Map virtual registers to physical registers using a simplified
    linear scan allocation strategy.

    Args:
        instructions: list of tuples (dest, sources) where:
            - dest: str, virtual register being written (e.g., "v1")
            - sources: list[str], virtual registers being read (e.g., ["v2", "v3"])
        num_physical_regs: int, number of available physical registers.

    Returns:
        dict with:
            - "mapping": dict mapping virtual register -> physical register
            - "spills": int, number of times a register had to be spilled
            - "allocation_log": list of str, log entries describing each
              allocation decision (assign, reuse, or spill)

    Notes:
        - Process instructions in order. For each instruction, allocate
          physical registers for any new virtual registers encountered.
        - When all physical registers are exhausted, spill the virtual
          register whose next use is furthest in the future (or never
          used again). Free that physical register for the new virtual reg.
        - Track liveness: a virtual register is live from its definition
          until its last use.

    Example:
        instructions = [("v1", []), ("v2", ["v1"]), ("v3", ["v1", "v2"])]
        allocate_registers(instructions, 2)
        # -> mapping with 2 physical regs, possible spills
    """
    pass


# =============================================================================
# EXERCISE 5: Calculate Instruction Throughput
# =============================================================================
def calculate_throughput(instructions, pipeline_depth, hazards):
    """
    TODO: Calculate pipeline throughput metrics given instruction count,
    pipeline depth, and a list of hazard-induced stalls.

    Args:
        instructions: int, total number of instructions to execute.
        pipeline_depth: int, number of pipeline stages.
        hazards: list of tuples (cycle, stall_cycles), where:
            - cycle: int, the cycle at which the stall occurs
            - stall_cycles: int, how many cycles the stall lasts

    Returns:
        dict with:
            - "ideal_cpi": float, ideal cycles per instruction (always 1.0
              for a pipelined processor after fill)
            - "actual_cpi": float, total_cycles / instructions
            - "ipc": float, instructions per cycle (1 / actual_cpi)
            - "total_cycles": int, actual total cycles including stalls
            - "throughput_pct": float, (ideal_cpi / actual_cpi) * 100

    Notes:
        - Ideal total cycles = pipeline_depth + (instructions - 1)
          (pipeline fill + one instruction per cycle thereafter)
        - Actual total cycles = ideal + sum of all stall cycles
        - throughput_pct represents how close to ideal the pipeline runs

    Example:
        calculate_throughput(100, 5, [(10, 2), (30, 1), (55, 3)])
        # -> ideal_cpi=1.0, actual_cpi ~1.06, throughput_pct ~94.3%
    """
    pass


# ============================================================================
# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
# ============================================================================


def solution_simulate_pipeline(instructions):
    """Simulate a 5-stage pipeline with RAW hazard detection and stalls."""
    stages = ["Fetch", "Decode", "Execute", "Memory", "WriteBack"]
    pipeline = {stage: None for stage in stages}
    timeline = []
    idx = 0  # next instruction to fetch
    cycle = 0

    # Track which instruction is in which stage as (name, dest, src)
    pipe_contents = {stage: None for stage in stages}

    while idx < len(instructions) or any(v is not None for v in pipe_contents.values()):
        cycle += 1
        stall = False
        hazard_desc = None

        # Check for RAW hazard: instruction in Decode reads a register
        # that instruction in Execute or Memory is writing
        decode_instr = pipe_contents["Decode"]
        exe_instr = pipe_contents["Execute"]
        mem_instr = pipe_contents["Memory"]

        if decode_instr is not None:
            decode_sources = set(decode_instr["src"])
            producers = []
            if exe_instr is not None and exe_instr["dest"] in decode_sources:
                producers.append(("Execute", exe_instr))
            if mem_instr is not None and mem_instr["dest"] in decode_sources:
                producers.append(("Memory", mem_instr))

            if producers:
                stall = True
                stage_name, prod = producers[0]
                hazard_desc = (
                    f"RAW hazard: {decode_instr['name']} needs "
                    f"{prod['dest']} from {prod['name']} (in {stage_name})"
                )

        if stall:
            # Advance Memory -> WriteBack, Execute -> Memory
            # Decode stays, Fetch stays, insert bubble into Execute
            pipe_contents["WriteBack"] = pipe_contents["Memory"]
            pipe_contents["Memory"] = pipe_contents["Execute"]
            pipe_contents["Execute"] = None  # bubble
            # Decode and Fetch are frozen
        else:
            # Normal advance: shift everything forward
            pipe_contents["WriteBack"] = pipe_contents["Memory"]
            pipe_contents["Memory"] = pipe_contents["Execute"]
            pipe_contents["Execute"] = pipe_contents["Decode"]
            pipe_contents["Decode"] = pipe_contents["Fetch"]

            # Fetch next instruction
            if idx < len(instructions):
                pipe_contents["Fetch"] = instructions[idx]
                idx += 1
            else:
                pipe_contents["Fetch"] = None

        stage_snapshot = {}
        for stage in stages:
            instr = pipe_contents[stage]
            stage_snapshot[stage] = instr["name"] if instr else None

        timeline.append({
            "cycle": cycle,
            "stages": stage_snapshot,
            "stall": stall,
            "hazard": hazard_desc,
        })

    # Print results
    print(f"  Pipeline simulation: {len(instructions)} instructions, "
          f"{cycle} cycles")
    print(f"  {'Cycle':<6} {'Fetch':<18} {'Decode':<18} {'Execute':<18} "
          f"{'Memory':<18} {'WriteBack':<18} {'Hazard'}")
    print("  " + "-" * 115)
    for entry in timeline:
        s = entry["stages"]
        hz = entry["hazard"] or ""
        stall_marker = " [STALL]" if entry["stall"] else ""
        print(f"  {entry['cycle']:<6} {(s['Fetch'] or '-'):<18} "
              f"{(s['Decode'] or '-'):<18} {(s['Execute'] or '-'):<18} "
              f"{(s['Memory'] or '-'):<18} {(s['WriteBack'] or '-'):<18} "
              f"{hz}{stall_marker}")
    stall_count = sum(1 for e in timeline if e["stall"])
    print(f"\n  Total stalls: {stall_count}")
    print(f"  CPI: {cycle / len(instructions):.2f}")
    return timeline


def solution_calculate_cache_hit_rate(accesses, cache_size, line_size, associativity):
    """Simulate a set-associative cache with LRU replacement."""
    num_lines = cache_size // line_size
    num_sets = num_lines // associativity

    # Each set is a list of (tag, access_time) tuples, ordered by use
    cache = [[] for _ in range(num_sets)]
    hits = 0
    misses = 0

    for time_step, addr in enumerate(accesses):
        set_index = (addr // line_size) % num_sets
        tag = addr // (line_size * num_sets)
        cache_set = cache[set_index]

        # Check for hit
        hit = False
        for i, (cached_tag, _) in enumerate(cache_set):
            if cached_tag == tag:
                hit = True
                # Update LRU: move to end (most recently used)
                cache_set.pop(i)
                cache_set.append((tag, time_step))
                hits += 1
                break

        if not hit:
            misses += 1
            if len(cache_set) >= associativity:
                # Evict LRU (first element)
                cache_set.pop(0)
            cache_set.append((tag, time_step))

    total = hits + misses
    hit_rate = hits / total if total > 0 else 0.0
    miss_rate = misses / total if total > 0 else 0.0

    result = {
        "hits": hits,
        "misses": misses,
        "hit_rate": round(hit_rate, 4),
        "miss_rate": round(miss_rate, 4),
    }

    print(f"  Cache configuration:")
    print(f"    Total size: {cache_size} bytes, Line size: {line_size} bytes")
    print(f"    Associativity: {associativity}-way, Sets: {num_sets}")
    print(f"  Results over {total} accesses:")
    print(f"    Hits:      {hits:>5}  ({hit_rate * 100:.1f}%)")
    print(f"    Misses:    {misses:>5}  ({miss_rate * 100:.1f}%)")
    return result


def solution_branch_prediction_sim(branch_outcomes, predictor_type):
    """Simulate 1-bit or 2-bit branch predictor."""
    predictions = []
    correct = 0

    if predictor_type == "1bit":
        state = True  # start predicting Taken
        for actual in branch_outcomes:
            prediction = state
            predictions.append(prediction)
            if prediction == actual:
                correct += 1
            state = actual  # update to last outcome

    elif predictor_type == "2bit":
        counter = 2  # start at Weakly Taken
        for actual in branch_outcomes:
            prediction = counter >= 2  # Taken if >= 2
            predictions.append(prediction)
            if prediction == actual:
                correct += 1
            # Update saturating counter
            if actual:
                counter = min(counter + 1, 3)
            else:
                counter = max(counter - 1, 0)
    else:
        raise ValueError(f"Unknown predictor type: {predictor_type}")

    total = len(branch_outcomes)
    accuracy = correct / total if total > 0 else 0.0
    mispredictions = total - correct

    result = {
        "predictions": predictions,
        "correct": correct,
        "accuracy": round(accuracy, 4),
        "mispredictions": mispredictions,
    }

    state_names_2bit = {0: "SN", 1: "WN", 2: "WT", 3: "ST"}
    print(f"  Predictor type: {predictor_type}")
    print(f"  Branch outcomes: {total} branches")
    print(f"  {'#':<4} {'Actual':<10} {'Predicted':<12} {'Correct'}")
    print("  " + "-" * 38)

    # Re-simulate for detailed trace
    if predictor_type == "1bit":
        state = True
        for i, actual in enumerate(branch_outcomes):
            pred = state
            mark = "Y" if pred == actual else "N  <-- MISS"
            a_str = "Taken" if actual else "NotTaken"
            p_str = "Taken" if pred else "NotTaken"
            print(f"  {i:<4} {a_str:<10} {p_str:<12} {mark}")
            state = actual
    else:
        counter = 2
        for i, actual in enumerate(branch_outcomes):
            pred = counter >= 2
            mark = "Y" if pred == actual else "N  <-- MISS"
            a_str = "Taken" if actual else "NotTaken"
            p_str = "Taken" if pred else "NotTaken"
            s_name = state_names_2bit[counter]
            print(f"  {i:<4} {a_str:<10} {p_str:<12} {mark}  (state={s_name})")
            if actual:
                counter = min(counter + 1, 3)
            else:
                counter = max(counter - 1, 0)

    print(f"\n  Accuracy: {correct}/{total} = {accuracy * 100:.1f}%")
    print(f"  Mispredictions: {mispredictions}")
    return result


def solution_allocate_registers(instructions, num_physical_regs):
    """Linear scan register allocation with spilling."""
    mapping = {}           # virtual -> physical
    phys_available = list(range(num_physical_regs))  # free physical regs
    phys_to_virtual = {}   # physical -> virtual (reverse mapping)
    spills = 0
    log = []

    # Precompute next-use for each virtual register at each instruction index
    # For spill heuristic: spill the register whose next use is furthest away
    all_vregs = set()
    for dest, sources in instructions:
        all_vregs.add(dest)
        all_vregs.update(sources)

    def next_use_after(vreg, after_idx):
        """Find the next instruction index where vreg is used after after_idx."""
        for i in range(after_idx + 1, len(instructions)):
            dest, sources = instructions[i]
            if vreg in sources or vreg == dest:
                return i
        return float("inf")  # never used again

    for idx, (dest, sources) in enumerate(instructions):
        # Allocate physical regs for source operands first
        for src in sources:
            if src not in mapping:
                # Source not yet allocated (should have been defined earlier)
                if phys_available:
                    preg = phys_available.pop(0)
                    mapping[src] = f"P{preg}"
                    phys_to_virtual[preg] = src
                    log.append(f"  Instr {idx}: Assign {src} -> P{preg} (source)")
                else:
                    # Need to spill
                    # Find the register with the furthest next use
                    farthest_preg = None
                    farthest_dist = -1
                    for preg, vreg in phys_to_virtual.items():
                        dist = next_use_after(vreg, idx)
                        if dist > farthest_dist:
                            farthest_dist = dist
                            farthest_preg = preg

                    evicted = phys_to_virtual[farthest_preg]
                    del mapping[evicted]
                    phys_to_virtual[farthest_preg] = src
                    mapping[src] = f"P{farthest_preg}"
                    spills += 1
                    log.append(
                        f"  Instr {idx}: SPILL {evicted} from P{farthest_preg}, "
                        f"assign {src} -> P{farthest_preg}"
                    )

        # Allocate physical reg for destination
        if dest not in mapping:
            if phys_available:
                preg = phys_available.pop(0)
                mapping[dest] = f"P{preg}"
                phys_to_virtual[preg] = dest
                log.append(f"  Instr {idx}: Assign {dest} -> P{preg} (dest)")
            else:
                # Spill
                farthest_preg = None
                farthest_dist = -1
                for preg, vreg in phys_to_virtual.items():
                    dist = next_use_after(vreg, idx)
                    if dist > farthest_dist:
                        farthest_dist = dist
                        farthest_preg = preg

                evicted = phys_to_virtual[farthest_preg]
                del mapping[evicted]
                phys_to_virtual[farthest_preg] = dest
                mapping[dest] = f"P{farthest_preg}"
                spills += 1
                log.append(
                    f"  Instr {idx}: SPILL {evicted} from P{farthest_preg}, "
                    f"assign {dest} -> P{farthest_preg}"
                )

    result = {
        "mapping": dict(mapping),
        "spills": spills,
        "allocation_log": log,
    }

    print(f"  Register allocation: {num_physical_regs} physical registers")
    print(f"  Instructions: {len(instructions)}")
    for entry in log:
        print(f"  {entry}")
    print(f"\n  Final mapping:")
    for vreg, preg in sorted(mapping.items()):
        print(f"    {vreg} -> {preg}")
    print(f"  Total spills: {spills}")
    return result


def solution_calculate_throughput(instructions, pipeline_depth, hazards):
    """Calculate pipeline throughput metrics with stalls."""
    ideal_total_cycles = pipeline_depth + (instructions - 1)
    total_stall_cycles = sum(stall for _, stall in hazards)
    actual_total_cycles = ideal_total_cycles + total_stall_cycles

    ideal_cpi = 1.0
    actual_cpi = actual_total_cycles / instructions
    ipc = 1.0 / actual_cpi
    throughput_pct = (ideal_cpi / actual_cpi) * 100

    result = {
        "ideal_cpi": ideal_cpi,
        "actual_cpi": round(actual_cpi, 4),
        "ipc": round(ipc, 4),
        "total_cycles": actual_total_cycles,
        "throughput_pct": round(throughput_pct, 2),
    }

    print(f"  Pipeline throughput analysis:")
    print(f"    Instructions:      {instructions}")
    print(f"    Pipeline depth:    {pipeline_depth} stages")
    print(f"    Hazard stalls:     {len(hazards)} events, "
          f"{total_stall_cycles} total stall cycles")
    print(f"  Metrics:")
    print(f"    Ideal total cycles:  {ideal_total_cycles}")
    print(f"    Actual total cycles: {actual_total_cycles}")
    print(f"    Ideal CPI:           {ideal_cpi:.4f}")
    print(f"    Actual CPI:          {actual_cpi:.4f}")
    print(f"    IPC:                 {ipc:.4f}")
    print(f"    Throughput:          {throughput_pct:.2f}% of ideal")
    return result


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 02: CPU ARCHITECTURE")
    print("=" * 60)

    # --- Solution 1: Pipeline Simulation ---
    print("\n--- Solution 1: Instruction Pipeline Simulation ---")
    test_instructions = [
        {"name": "ADD R1, R2, R3", "dest": "R1", "src": ["R2", "R3"]},
        {"name": "SUB R4, R1, R5", "dest": "R4", "src": ["R1", "R5"]},
        {"name": "MUL R6, R4, R7", "dest": "R6", "src": ["R4", "R7"]},
        {"name": "AND R8, R6, R9", "dest": "R8", "src": ["R6", "R9"]},
        {"name": "OR R10, R2, R3", "dest": "R10", "src": ["R2", "R3"]},
    ]
    solution_simulate_pipeline(test_instructions)

    # --- Solution 2: Cache Hit Rate ---
    print("\n--- Solution 2: Cache Hit Rate Simulation ---")
    # Simulate accessing addresses with spatial and temporal locality
    test_accesses = [0, 64, 128, 192, 0, 64, 256, 320, 0, 128, 64, 256,
                     0, 64, 128, 384, 0, 64, 128, 192]
    solution_calculate_cache_hit_rate(test_accesses, 256, 64, 2)

    # --- Solution 3: Branch Prediction ---
    print("\n--- Solution 3: Branch Prediction (1-bit) ---")
    # Pattern: mostly taken with occasional not-taken (like a loop)
    test_outcomes = [True, True, True, False, True, True, True, False,
                     True, True, True, False]
    solution_branch_prediction_sim(test_outcomes, "1bit")

    print("\n--- Solution 3b: Branch Prediction (2-bit) ---")
    solution_branch_prediction_sim(test_outcomes, "2bit")

    # --- Solution 4: Register Allocation ---
    print("\n--- Solution 4: Register Allocation ---")
    test_reg_instructions = [
        ("v1", []),             # v1 = immediate
        ("v2", []),             # v2 = immediate
        ("v3", ["v1", "v2"]),   # v3 = v1 + v2
        ("v4", ["v2", "v3"]),   # v4 = v2 + v3
        ("v5", ["v3", "v4"]),   # v5 = v3 + v4
        ("v6", ["v4", "v5"]),   # v6 = v4 + v5
    ]
    solution_allocate_registers(test_reg_instructions, 3)

    # --- Solution 5: Instruction Throughput ---
    print("\n--- Solution 5: Instruction Throughput ---")
    solution_calculate_throughput(
        instructions=1000,
        pipeline_depth=5,
        hazards=[(10, 2), (30, 1), (55, 3), (120, 2), (250, 1), (500, 2)],
    )

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
