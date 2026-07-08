"""
Day 69: Virtualization
======================

Topics Covered:
    - Type-1 (bare metal) vs Type-2 (hosted) hypervisors
    - Hardware virtualization: VMX (VT-x), EPT, VPID
    - SR-IOV: NIC virtualization, virtual functions, passthrough
    - Overhead sources: VM exits, EPT violations, interrupt virtualization
    - HFT implications: co-lo servers, VM overhead, SR-IOV for NIC sharing

=============================================================================
SECTION 1: HYPERVISOR TYPES -- TYPE-1 vs TYPE-2
=============================================================================

A hypervisor (Virtual Machine Monitor) is software that creates and runs
virtual machines. Each VM believes it has exclusive access to hardware,
but the hypervisor multiplexes physical resources across VMs.

TYPE-1 HYPERVISOR (Bare Metal):
    Runs directly on hardware -- there is NO host OS underneath.
    The hypervisor IS the OS (or a very thin layer on top of hardware).
    Examples: KVM (Linux kernel module), Xen, VMware ESXi, Hyper-V

    +--------------------------------------------------+
    |   VM 1 (Guest OS)   |   VM 2 (Guest OS)         |
    |   +--------------+  |   +--------------+         |
    |   | Application  |  |   | Application  |         |
    |   +--------------+  |   +--------------+         |
    |   | Guest Kernel |  |   | Guest Kernel |         |
    |   +--------------+  |   +--------------+         |
    +--------------------------------------------------+
    |        TYPE-1 HYPERVISOR (bare metal)             |
    +--------------------------------------------------+
    |              HARDWARE (CPU, RAM, NIC)             |
    +--------------------------------------------------+

    KVM (Kernel-based Virtual Machine) is technically a hybrid: Linux
    itself becomes the hypervisor by loading the kvm.ko kernel module.
    Each VM is a regular Linux process (QEMU) that enters a special
    "guest mode" using VT-x/VMX. The Linux scheduler manages VMs
    like ordinary processes.

    Xen uses a different model: a thin hypervisor sits below everything,
    and a privileged VM (Dom0) handles I/O on behalf of unprivileged
    guest VMs (DomU).

TYPE-2 HYPERVISOR (Hosted):
    Runs as an application on top of a conventional host OS.
    Examples: VirtualBox, VMware Workstation, Parallels, QEMU (without KVM)

    +--------------------------------------------------+
    |   VM 1 (Guest OS)   |   VM 2 (Guest OS)         |
    |   +--------------+  |   +--------------+         |
    |   | Application  |  |   | Application  |         |
    |   +--------------+  |   +--------------+         |
    |   | Guest Kernel |  |   | Guest Kernel |         |
    |   +--------------+  |   +--------------+         |
    +--------------------------------------------------+
    |     TYPE-2 HYPERVISOR (app on host OS)            |
    +--------------------------------------------------+
    |              HOST OS (Linux, macOS, Windows)      |
    +--------------------------------------------------+
    |              HARDWARE (CPU, RAM, NIC)             |
    +--------------------------------------------------+

    Extra layer = extra overhead: every privileged guest operation must
    traverse the host OS kernel before reaching hardware.

INTERVIEW: Q: Why do HFT firms avoid running trading systems inside VMs?
           A: VMs introduce non-deterministic latency from multiple sources:
              (1) VM exits -- when the guest executes a privileged instruction,
              control transfers to the hypervisor (~1-5 us each).
              (2) EPT violations -- nested page table walks add ~100-200 ns
              per TLB miss vs bare-metal single-level page walks.
              (3) Interrupt virtualization -- physical interrupts must be
              injected into the guest, adding latency to NIC interrupt
              handling on the critical market data path.
              (4) Shared resources -- the hypervisor schedules vCPUs; a
              noisy-neighbor VM can steal CPU cycles.
              Most HFT firms run bare-metal Linux with kernel bypass
              (DPDK/ef_vi) to eliminate every unnecessary layer.

INTERVIEW: Q: What is the difference between KVM and Xen architecturally?
           A: KVM turns the Linux kernel itself into a Type-1 hypervisor.
              Each VM is a userspace process (QEMU) that uses ioctl() on
              /dev/kvm to enter guest mode (VMX non-root). Linux's CFS
              scheduler manages vCPU threads like ordinary threads.
              Xen uses a microkernel approach: a thin hypervisor controls
              the hardware, Dom0 (a privileged Linux guest) handles device
              I/O via split drivers (frontend in DomU, backend in Dom0).
              KVM benefits from all Linux kernel improvements (scheduler,
              memory management, driver ecosystem). Xen's advantage is
              stronger isolation -- the hypervisor TCB is much smaller
              than the full Linux kernel.


=============================================================================
SECTION 2: HARDWARE VIRTUALIZATION -- VMX, EPT, VPID
=============================================================================

Modern CPUs have dedicated hardware support for virtualization, removing
the need for expensive software-based trap-and-emulate.

VMX (Virtual Machine Extensions) / Intel VT-x:
    Adds two new CPU operating modes:
    - VMX root mode: the hypervisor runs here (full privilege)
    - VMX non-root mode: guest VMs run here (restricted)

    Transitions between modes:
    - VM Entry (VMLAUNCH/VMRESUME): root -> non-root (enter guest)
    - VM Exit: non-root -> root (guest did something needing hypervisor)

    The VMCS (Virtual Machine Control Structure) is a per-vCPU data
    structure that stores guest/host state and controls which operations
    cause VM exits.

    VMCS Layout (simplified):
    +---------------------------------------------+
    | Guest State Area                            |
    |   - Guest RIP, RSP, RFLAGS, CR0, CR3, CR4  |
    |   - Guest segment registers, GDTR, IDTR    |
    |   - Guest MSRs (EFER, PAT, etc.)           |
    +---------------------------------------------+
    | Host State Area                             |
    |   - Host RIP, RSP, CR0, CR3, CR4            |
    |   - Host segment selectors                  |
    +---------------------------------------------+
    | VM-Execution Control Fields                 |
    |   - Pin-based controls (ext interrupts)     |
    |   - Processor-based controls (HLT, I/O)     |
    |   - Exception bitmap (which faults exit)     |
    |   - EPT pointer, VPID                       |
    +---------------------------------------------+
    | VM-Exit Information Fields                  |
    |   - Exit reason, exit qualification          |
    |   - Guest-linear/physical address            |
    +---------------------------------------------+

EPT (Extended Page Tables) / Intel / NPT (Nested Page Tables) on AMD:
    Without EPT, guest physical-to-host physical address translation
    required expensive shadow page tables maintained by the hypervisor.

    With EPT, the hardware walks TWO levels of page tables:
    1. Guest page tables: Guest Virtual -> Guest Physical (GVA -> GPA)
    2. EPT page tables:   Guest Physical -> Host Physical (GPA -> HPA)

    Guest Virtual Address (GVA)
         |
         v
    +-----------------+         +-----------------+
    | Guest Page      |  GPA    | EPT Page        |  HPA
    | Tables (CR3)    | ------> | Tables (EPTP)   | ------> Physical
    | (guest-managed) |         | (hypervisor-    |         Memory
    +-----------------+         |  managed)       |
                                +-----------------+

    Cost: A TLB miss now requires walking BOTH sets of page tables.
    A 4-level guest walk x 4-level EPT walk = up to 24 memory accesses
    in the worst case (each guest PTE lookup must itself walk the EPT).
    This is why large pages (2MB/1GB) are critical in virtualized HFT.

VPID (Virtual Processor Identifier):
    Without VPID, every VM exit/entry flushes the TLB (because guest
    and host use different address spaces). VPID tags TLB entries with
    a per-vCPU ID, so the TLB is not flushed on transitions.
    This is essential for performance -- TLB flushes are devastating
    for latency-sensitive workloads.

INTERVIEW: Q: What is a VM exit and why is it expensive?
           A: A VM exit occurs when the guest executes an instruction
              that the hypervisor must handle (e.g., accessing hardware,
              executing CPUID, modifying control registers). The CPU
              saves the entire guest state to the VMCS, loads host state,
              and transfers control to the hypervisor's exit handler.
              This costs ~1000-3000 cycles (~0.5-1.5 us at 2 GHz).
              Common exit causes: I/O port access, MSR read/write,
              EPT violation, external interrupts, HLT instruction.
              In HFT, minimizing VM exits is critical: kernel bypass
              (DPDK) avoids I/O-related exits entirely by mapping
              device memory directly into the guest via VFIO passthrough.

INTERVIEW: Q: How do EPT large pages reduce virtualization overhead?
           A: With 4KB pages, a TLB miss requires walking both the guest
              page tables (4 levels) and the EPT (4 levels per guest
              level), resulting in up to 24 memory accesses. With 2MB
              large pages, the guest walk is only 3 levels and the EPT
              walk is only 3 levels per guest level, reducing worst-case
              to ~12 accesses. With 1GB huge pages, it drops further.
              More importantly, fewer TLB entries are needed to cover
              the same memory, reducing TLB miss rate dramatically.
              HFT systems pre-allocate huge pages (hugetlbfs) and pin
              them to avoid both EPT overhead and page faults.


=============================================================================
SECTION 3: SR-IOV -- NIC VIRTUALIZATION
=============================================================================

SR-IOV (Single Root I/O Virtualization) is a PCI specification that
allows a single physical NIC to present itself as multiple independent
virtual NICs, each directly assignable to a VM.

    Physical NIC (e.g., Mellanox ConnectX-6, Intel E810)
    +---------------------------------------------------+
    |  PF (Physical Function)                           |
    |    - Full PCIe function with all config space      |
    |    - Managed by host/hypervisor driver              |
    |    - Creates and manages VFs                       |
    +---------------------------------------------------+
    |  VF 0        |  VF 1        |  VF 2        | ...  |
    |  (Virtual    |  (Virtual    |  (Virtual    |      |
    |   Function)  |   Function)  |   Function)  |      |
    |  Assigned    |  Assigned    |  Assigned    |      |
    |  to VM 1     |  to VM 2     |  to VM 3     |      |
    +--------------+--------------+--------------+------+
                   |
                   v
            Physical Network Port(s)

    Without SR-IOV (virtio/e1000 emulation):
    +-------+    +----------+    +--------+    +-----+
    | Guest | -> | virtio   | -> | Host   | -> | NIC |
    | App   |    | driver   |    | kernel |    |     |
    +-------+    +----------+    +--------+    +-----+
                    VM exit!        context switch!
    Latency: ~20-50 us per packet

    With SR-IOV (VF passthrough via VFIO):
    +-------+    +--------+    +-----+
    | Guest | -> | VF     | -> | NIC |
    | App   |    | driver |    |     |
    +-------+    +--------+    +-----+
                   DMA direct to guest memory -- no VM exits!
    Latency: ~1-3 us per packet (near bare-metal)

Key SR-IOV concepts:
    - PF (Physical Function): The real PCIe device, managed by host.
    - VF (Virtual Function): A lightweight PCIe function with its own
      BARs, MSI-X vectors, and DMA engine. Minimal config space.
    - VFIO (Virtual Function I/O): Linux framework to safely assign
      a VF (or any PCIe device) to a VM with IOMMU protection.
    - IOMMU (VT-d / AMD-Vi): Translates DMA addresses so each VF
      can only access the memory of its assigned VM. Without IOMMU,
      a rogue VF could DMA into any physical address -- security hole.

INTERVIEW: Q: Why is SR-IOV important for HFT co-location?
           A: In co-lo environments, multiple trading strategies or teams
              may share a single physical server to reduce costs and
              exchange port fees. SR-IOV allows each strategy to have
              its own dedicated VF with independent TX/RX queues, MAC
              address, and VLAN. Each VF gets near-bare-metal latency
              because packets DMA directly into the VM's memory without
              traversing the host network stack. This eliminates the
              ~20-50 us overhead of virtio emulation. Combined with DPDK
              in the guest, SR-IOV achieves wire-rate packet processing
              with sub-microsecond jitter -- critical for market data
              feeds where every nanosecond of added latency means
              lost alpha.

INTERVIEW: Q: What is the role of the IOMMU in device passthrough?
           A: The IOMMU (Intel VT-d / AMD-Vi) provides DMA remapping:
              it translates bus addresses used by PCIe devices to host
              physical addresses, with per-device page tables. This
              ensures a VF assigned to VM A can only DMA into VM A's
              memory, not VM B's. Without IOMMU, device passthrough is
              a security disaster -- any device could read/write
              arbitrary physical memory. The IOMMU also provides
              interrupt remapping, preventing a device from injecting
              interrupts to arbitrary CPUs. In HFT, IOMMU adds a small
              latency (~50-100 ns per DMA transaction) but is considered
              acceptable for the security guarantee it provides.


=============================================================================
SECTION 4: OVERHEAD SOURCES IN VIRTUALIZATION
=============================================================================

Understanding where virtualization overhead comes from is essential for
deciding when VMs are acceptable vs when bare-metal is required.

    Source of Overhead          Typical Cost         Mitigation
    =====================================================================
    VM Exit (trap to           ~1000-3000 cycles     Reduce exit-causing
    hypervisor)                (~0.5-1.5 us)         instructions; use
                                                      VFIO passthrough
    ---------------------------------------------------------------------
    EPT/NPT page walk         ~100-500 ns per       Use 2MB/1GB huge
    (nested translation)       TLB miss              pages; pin memory
    ---------------------------------------------------------------------
    vCPU scheduling            ~1-10 us              Pin vCPUs to pCPUs;
    (hypervisor scheduler)     jitter                use isolcpus
    ---------------------------------------------------------------------
    Interrupt virtualization   ~1-5 us per           Posted interrupts
    (inject virtual IRQ)       interrupt             (VT-d); SR-IOV
    ---------------------------------------------------------------------
    Memory overcommit          ~10-100 us            Don't overcommit;
    (ballooning, swap)         page faults           pre-allocate huge pages
    ---------------------------------------------------------------------
    I/O emulation              ~20-50 us per         SR-IOV / VFIO
    (virtio, trap-and-emulate) I/O operation         passthrough
    ---------------------------------------------------------------------

    VM Exit Flow (detailed):
    ========================

    Guest (VMX non-root)              Hypervisor (VMX root)
    --------------------              ---------------------
    1. Guest executes
       privileged insn
       (e.g., RDMSR,
       OUT, CPUID)

    2. CPU detects exit   -------->  3. Save guest state to VMCS
       condition                         (RIP, RSP, RFLAGS, segs...)

                                     4. Load host state from VMCS

                                     5. Execute exit handler:
                                        - Decode exit reason
                                        - Emulate instruction
                                        - Update VMCS if needed

                                     6. VMRESUME  -------->  Guest resumes

    Total: ~1-3 us round-trip

    Posted Interrupts (hardware optimization):
    Instead of causing a VM exit for every interrupt, the hardware can
    "post" an interrupt directly to a running vCPU by writing to a
    Posted Interrupt Descriptor (PID) in memory. The vCPU receives the
    interrupt without ever exiting to the hypervisor. This eliminates
    one of the largest sources of VM exit overhead for I/O-intensive
    workloads.

INTERVIEW: Q: If you must run a trading system in a VM, what
              optimizations would you apply?
           A: (1) Pin vCPUs 1:1 to physical cores with isolcpus to
              eliminate scheduler jitter. (2) Pre-allocate 1GB huge
              pages and pass them through to the guest to minimize EPT
              walks and avoid page faults. (3) Use SR-IOV with VFIO
              passthrough for the NIC to eliminate I/O emulation
              overhead. (4) Enable posted interrupts and APICv to
              reduce interrupt-related VM exits. (5) Minimize the
              VM exit surface by disabling unnecessary exit causes in
              the VMCS (e.g., don't trap on HLT, PAUSE, RDTSC).
              (6) Use CPU pinning and NUMA-aware memory allocation to
              keep data local. With all optimizations, overhead can be
              reduced to ~100-500 ns above bare-metal, which may be
              acceptable for strategies that are not the absolute
              fastest.


=============================================================================
SECTION 5: HFT CONTEXT -- CO-LOCATION AND BARE-METAL
=============================================================================

In exchange co-location (co-lo), HFT firms place servers physically
inside or adjacent to the exchange's data center to minimize network
propagation delay (speed of light in fiber: ~5 ns/meter).

    Exchange Co-Location Facility:
    ==============================

    +----------------------------------------------------+
    |  Exchange Matching Engine                          |
    |  (processes orders, generates market data)          |
    +----------------------------------------------------+
         | ~100-500 ns (cross-connect cable)
         v
    +----------------------------------------------------+
    |  Network Switch (Arista, Cisco)                    |
    |  ~50-100 ns switching latency                       |
    +----------------------------------------------------+
     |              |              |              |
     v              v              v              v
    +----------+ +----------+ +----------+ +----------+
    | Firm A   | | Firm B   | | Firm C   | | Firm D   |
    | Server   | | Server   | | Server   | | Server   |
    |          | |          | |          | |          |
    | Bare     | | Bare     | | SR-IOV   | | VM-based |
    | Metal +  | | Metal +  | | + DPDK   | | (virtio) |
    | Kernel   | | FPGA     | | in VMs   | |          |
    | Bypass   | |          | |          | |          |
    +----------+ +----------+ +----------+ +----------+
    ~1-3 us      ~0.5-1 us    ~2-5 us      ~20-50 us
    NIC-to-app   NIC-to-FPGA  NIC-to-VM    NIC-to-VM

    Firm A (HRT/Jump style): Bare-metal Linux, kernel bypass via
        DPDK/ef_vi/Solarflare OpenOnload. CPU cores isolated, huge
        pages pre-allocated, NIC IRQ affinity set. Latency: ~1-3 us.

    Firm B: FPGA on the NIC (Xilinx Alveo) processes market data in
        hardware before it even reaches the CPU. Sub-microsecond.

    Firm C: Multiple strategies share a server using SR-IOV. Each VM
        gets a VF with DPDK in the guest. Slight overhead vs bare-metal
        but cost-effective for less latency-sensitive strategies.

    Firm D: Legacy or cost-constrained setup using virtio networking.
        20-50 us overhead makes this non-competitive for ultra-low-latency.

INTERVIEW: Q: Why do some HFT firms use SR-IOV even when they could
              use bare-metal?
           A: Three main reasons: (1) Resource sharing -- a single
              40/100 Gbps NIC can serve multiple strategies via VFs,
              each with independent queues and traffic isolation.
              (2) Operational isolation -- a bug in strategy A's VM
              cannot crash strategy B's VM or the host. This is critical
              for risk management. (3) Exchange port costs -- exchanges
              charge per physical port/connection. Sharing a NIC via
              SR-IOV reduces the number of physical ports needed while
              maintaining near-bare-metal performance. The ~200-500 ns
              overhead of SR-IOV vs bare-metal is acceptable for all
              but the most latency-critical strategies.


=============================================================================
KEY TAKEAWAYS
=============================================================================

    1. TYPE-1 vs TYPE-2: Type-1 hypervisors (KVM, Xen, ESXi) run on
       bare metal and are used in production. Type-2 (VirtualBox) runs
       on a host OS and adds an extra layer of overhead. KVM blurs the
       line -- Linux itself is the hypervisor.

    2. HARDWARE VIRTUALIZATION: VMX/VT-x provides root/non-root CPU
       modes with VMCS-controlled transitions. EPT provides hardware
       nested page table walks (costly on TLB miss -- use huge pages).
       VPID avoids TLB flushes on VM entry/exit.

    3. VM EXITS ARE THE ENEMY: Each VM exit costs ~1000-3000 cycles.
       The goal is to minimize them: use VFIO passthrough for I/O,
       posted interrupts for IRQs, and disable unnecessary exit causes.

    4. SR-IOV IS THE BRIDGE: SR-IOV allows VMs to achieve near-bare-metal
       NIC performance by assigning virtual functions directly to VMs.
       Combined with IOMMU, it provides both performance and security.

    5. HFT DEMANDS BARE-METAL: The fastest trading systems eliminate
       every unnecessary layer: no hypervisor, no host network stack,
       no interrupts on the hot path. Kernel bypass + CPU pinning +
       huge pages + NIC passthrough = minimum latency.

    6. KNOW THE COSTS: VM exit ~1 us, EPT miss ~200 ns, interrupt
       virtualization ~2 us, virtio I/O ~30 us, SR-IOV ~2 us.
       These numbers define whether a virtualized deployment is
       acceptable for a given strategy's latency budget.
"""

import os
import sys
import struct
import platform
import ctypes
import subprocess
import time

# ============================================================================
# PYTHON LIMITATION WARNING
# This demo simulates virtualization concepts (VM exits, EPT page walks,
# SR-IOV architecture) using Python classes and timing measurements.
# In production C/C++, you would use KVM ioctl() on /dev/kvm and VMX
# instructions (VMLAUNCH/VMRESUME) for actual VM management.
# The GIL serializes threads, masking real concurrency bugs.
# See the C/C++ pseudocode section at the end for the real implementation.
# ============================================================================


# =============================================================================
# DEMO 1: Detect Virtualization Support
# =============================================================================
def demo_1_detect_virtualization():
    """
    Check whether the current CPU supports hardware virtualization
    (Intel VT-x / AMD-V) by examining CPUID flags and system indicators.
    """
    print("=" * 70)
    print("DEMO 1: Detect Virtualization Support")
    print("=" * 70)

    system = platform.system()
    machine = platform.machine()
    print(f"\n  Platform       : {system} {platform.release()}")
    print(f"  Architecture   : {machine}")
    print(f"  Processor      : {platform.processor() or 'unknown'}")

    # --- Method 1: CPUID-based detection ---
    print(f"\n  --- CPUID Virtualization Flags ---")

    # On x86_64, CPUID leaf 1 ECX bit 5 = VMX (Intel), bit 2 = SVM (AMD)
    # We cannot call CPUID directly from Python portably, but we can
    # check system-level indicators.

    if system == "Darwin":
        # macOS: check sysctl for VMX support
        vmx_supported = False
        hypervisor_present = False
        try:
            result = subprocess.run(
                ["sysctl", "-n", "machdep.cpu.features"],
                capture_output=True, text=True, timeout=5
            )
            features = result.stdout.strip().upper()
            vmx_supported = "VMX" in features
            print(f"  CPU features   : {features[:80]}...")
            print(f"  VMX (VT-x)     : {'SUPPORTED' if vmx_supported else 'NOT FOUND'}")
        except (subprocess.SubprocessError, FileNotFoundError):
            print("  CPU features   : Could not query (sysctl unavailable)")

        # Check for Apple Silicon (ARM-based, different virt model)
        if machine == "arm64":
            print(f"  Apple Silicon  : Yes (uses Hypervisor.framework, not VMX)")
            print(f"  ARM VHE        : Hardware virtualization via EL2")
            vmx_supported = True  # ARM has its own virt support

        # Check if running inside a VM
        try:
            result = subprocess.run(
                ["sysctl", "-n", "kern.hv_vmm_present"],
                capture_output=True, text=True, timeout=5
            )
            hypervisor_present = result.stdout.strip() == "1"
        except (subprocess.SubprocessError, FileNotFoundError):
            pass
        print(f"  Running in VM  : {'YES' if hypervisor_present else 'No (bare metal)'}")

    elif system == "Linux":
        # Linux: check /proc/cpuinfo for vmx (Intel) or svm (AMD)
        vmx_supported = False
        svm_supported = False
        try:
            with open("/proc/cpuinfo", "r") as f:
                cpuinfo = f.read()
            vmx_supported = "vmx" in cpuinfo
            svm_supported = "svm" in cpuinfo
            print(f"  Intel VT-x     : {'SUPPORTED' if vmx_supported else 'NOT FOUND'}")
            print(f"  AMD-V (SVM)    : {'SUPPORTED' if svm_supported else 'NOT FOUND'}")
        except FileNotFoundError:
            print("  /proc/cpuinfo  : Not available")

        # Check if KVM module is loaded
        kvm_loaded = False
        try:
            with open("/proc/modules", "r") as f:
                modules = f.read()
            kvm_loaded = "kvm" in modules
            kvm_intel = "kvm_intel" in modules
            kvm_amd = "kvm_amd" in modules
            print(f"  KVM module     : {'LOADED' if kvm_loaded else 'NOT LOADED'}")
            if kvm_intel:
                print(f"  KVM Intel      : Loaded (kvm_intel)")
            if kvm_amd:
                print(f"  KVM AMD        : Loaded (kvm_amd)")
        except FileNotFoundError:
            print("  /proc/modules  : Not available")

        # Check if running inside a VM
        hypervisor_present = False
        try:
            result = subprocess.run(
                ["systemd-detect-virt"],
                capture_output=True, text=True, timeout=5
            )
            virt_type = result.stdout.strip()
            hypervisor_present = virt_type != "none"
            print(f"  Virt detected  : {virt_type}")
        except (subprocess.SubprocessError, FileNotFoundError):
            # Fallback: check /proc/cpuinfo for hypervisor flag
            try:
                with open("/proc/cpuinfo", "r") as f:
                    cpuinfo = f.read()
                hypervisor_present = "hypervisor" in cpuinfo
                print(f"  Hypervisor flag: {'PRESENT' if hypervisor_present else 'absent'}")
            except FileNotFoundError:
                pass

        print(f"  Running in VM  : {'YES' if hypervisor_present else 'No (bare metal)'}")

        # Check /dev/kvm availability
        kvm_dev = os.path.exists("/dev/kvm")
        print(f"  /dev/kvm       : {'EXISTS (can create VMs)' if kvm_dev else 'not found'}")

    else:
        print(f"  Platform {system} -- limited detection available")

    # --- Summary ---
    print(f"\n  --- Virtualization Summary ---")
    print(f"  Hardware virt support determines whether a machine can")
    print(f"  efficiently host VMs. Without VT-x/AMD-V, the hypervisor")
    print(f"  must use slow binary translation (trap every privileged")
    print(f"  instruction in software).")
    print(f"\n  HFT relevance: Co-lo servers always have VT-x enabled in")
    print(f"  BIOS, but the trading application itself runs bare-metal.")
    print(f"  VT-x is used for management VMs (monitoring, logging).")
    print()


# =============================================================================
# DEMO 2: VM Exit Cost Analysis
# =============================================================================
def demo_2_vm_exit_costs():
    """
    Demonstrate the cost categories of VM exits by simulating the
    overhead of privileged operations that would cause exits.
    Shows why minimizing exits is critical for latency.
    """
    print("=" * 70)
    print("DEMO 2: VM Exit Cost Analysis")
    print("=" * 70)

    # We cannot create actual VM exits from userspace Python, but we can
    # illustrate the concept by measuring analogous kernel-crossing costs
    # (syscalls), which share the same overhead pattern.

    print("""
  VM exits are the primary source of virtualization overhead.
  Below we categorize exit causes and their typical costs, then
  measure analogous kernel-crossing overhead on this system.

  VM Exit Categories:
  ================================================================
  Category              Cause                    Typical Cost
  ----------------------------------------------------------------
  1. I/O Access         IN/OUT instructions,     ~2-5 us
                        MMIO read/write          (must emulate device)

  2. Control Register   MOV to/from CR0/CR3/CR4  ~0.5-1 us
                        (guest changing paging    (update shadow state)
                         or protection mode)

  3. MSR Access         RDMSR/WRMSR              ~0.5-1 us
                        (guest reading perf      (emulate or passthrough)
                         counters, TSC, etc.)

  4. Instruction        CPUID, HLT, INVLPG,     ~0.3-1 us
     Interception       VMCALL, PAUSE            (varies by instruction)

  5. EPT Violation      Guest accesses unmapped   ~1-5 us
                        GPA (like a page fault    (allocate + map memory)
                        in nested paging)

  6. External           Hardware interrupt        ~1-3 us
     Interrupt          arrives while guest       (exit, handle, re-enter)
                        is running

  7. APIC Access        Guest reads/writes local  ~0.5-2 us
                        APIC registers            (w/o APICv: emulated)
  ================================================================
    """)

    # Measure syscall overhead as an analogy for VM exit cost
    print("  Measuring kernel-crossing cost (syscall analogy)...")
    print("  (VM exits have similar overhead: save state, switch mode,")
    print("   execute handler, restore state, switch back)")
    print()

    iterations = 10000

    # Lightweight syscall: getpid() -- minimal kernel work
    start = time.perf_counter_ns()
    for _ in range(iterations):
        os.getpid()
    getpid_ns = (time.perf_counter_ns() - start) / iterations

    # Slightly heavier: time.time() -- reads clock
    start = time.perf_counter_ns()
    for _ in range(iterations):
        time.time()
    time_ns = (time.perf_counter_ns() - start) / iterations

    # File descriptor operation: os.fstat on stdin
    start = time.perf_counter_ns()
    for _ in range(iterations):
        os.fstat(0)
    fstat_ns = (time.perf_counter_ns() - start) / iterations

    # open/close cycle (heavier: involves file system)
    start = time.perf_counter_ns()
    devnull = "/dev/null"
    for _ in range(iterations):
        fd = os.open(devnull, os.O_RDONLY)
        os.close(fd)
    open_close_ns = (time.perf_counter_ns() - start) / iterations

    print(f"  {'Operation':<35} {'Avg Cost':>12} {'VM Exit Analogy'}")
    print(f"  {'-' * 70}")
    print(f"  {'getpid() syscall':<35} {getpid_ns:>9.0f} ns   "
          f"CPUID intercept (~300 ns)")
    print(f"  {'time.time() syscall':<35} {time_ns:>9.0f} ns   "
          f"RDTSC exit (~500 ns)")
    print(f"  {'fstat(stdin) syscall':<35} {fstat_ns:>9.0f} ns   "
          f"MSR access exit (~800 ns)")
    print(f"  {'open+close(/dev/null)':<35} {open_close_ns:>9.0f} ns   "
          f"I/O emulation exit (~3000 ns)")

    # Calculate impact on packet processing
    print(f"\n  --- Impact on Packet Processing Rate ---")
    exits_per_packet_virtio = 4   # Typical: doorbell, DMA setup, completion, IRQ
    exits_per_packet_sriov = 0    # SR-IOV: zero exits (DMA direct)
    exit_cost_ns = 1500           # Conservative average

    virtio_overhead = exits_per_packet_virtio * exit_cost_ns
    max_pps_virtio = 1e9 / (virtio_overhead + 200)  # +200 ns base processing
    max_pps_sriov = 1e9 / 200  # Just base processing

    print(f"  Assumed VM exit cost     : {exit_cost_ns} ns")
    print(f"  Exits per packet (virtio): {exits_per_packet_virtio}")
    print(f"  Exits per packet (SR-IOV): {exits_per_packet_sriov}")
    print(f"  Virtio overhead/packet   : {virtio_overhead} ns")
    print(f"  Max PPS (virtio)         : {max_pps_virtio/1e6:.1f} Mpps")
    print(f"  Max PPS (SR-IOV)         : {max_pps_sriov/1e6:.1f} Mpps")
    print(f"  SR-IOV advantage         : {max_pps_sriov/max_pps_virtio:.1f}x throughput")
    print()


# =============================================================================
# DEMO 3: EPT / Nested Page Table Walk Simulator
# =============================================================================
def demo_3_ept_walk_simulator():
    """
    Simulate the nested page table walk that occurs in EPT/NPT
    virtualization. Shows why TLB misses are much more expensive
    in a virtualized environment.
    """
    print("=" * 70)
    print("DEMO 3: EPT / Nested Page Table Walk Simulator")
    print("=" * 70)

    print("""
  In bare-metal x86-64, a TLB miss triggers a 4-level page table walk:
    PML4 -> PDPT -> PD -> PT -> Physical Page
    = 4 memory accesses

  With EPT (nested paging), EACH of those 4 guest-level accesses must
  itself be translated through the EPT (another 4-level walk), PLUS
  the final guest physical address needs one more EPT walk.

  Total worst-case memory accesses: 4 guest levels x 4 EPT levels
  + 1 final EPT walk of 4 levels = 24 memory accesses!
    """)

    class PageTableWalkSimulator:
        """Simulate page table walk costs for different configurations."""

        def __init__(self, mem_access_ns=100):
            self.mem_access_ns = mem_access_ns  # DRAM latency
            self.walk_count = 0

        def bare_metal_walk(self, page_size="4KB"):
            """Simulate a bare-metal page table walk."""
            if page_size == "4KB":
                levels = 4  # PML4 -> PDPT -> PD -> PT
            elif page_size == "2MB":
                levels = 3  # PML4 -> PDPT -> PD (PD entry is large page)
            elif page_size == "1GB":
                levels = 2  # PML4 -> PDPT (PDPT entry is large page)
            else:
                levels = 4

            accesses = levels
            cost_ns = accesses * self.mem_access_ns
            self.walk_count += 1
            return accesses, cost_ns

        def ept_walk(self, guest_page_size="4KB", ept_page_size="4KB"):
            """Simulate an EPT nested page table walk."""
            # Guest walk levels
            if guest_page_size == "4KB":
                guest_levels = 4
            elif guest_page_size == "2MB":
                guest_levels = 3
            elif guest_page_size == "1GB":
                guest_levels = 2
            else:
                guest_levels = 4

            # EPT walk levels (for each guest PTE access)
            if ept_page_size == "4KB":
                ept_levels = 4
            elif ept_page_size == "2MB":
                ept_levels = 3
            elif ept_page_size == "1GB":
                ept_levels = 2
            else:
                ept_levels = 4

            # Each guest-level PTE read requires a full EPT walk,
            # plus one final EPT walk for the actual guest physical address
            accesses = guest_levels * ept_levels + ept_levels
            cost_ns = accesses * self.mem_access_ns
            self.walk_count += 1
            return accesses, cost_ns

    sim = PageTableWalkSimulator(mem_access_ns=100)

    # Compare different configurations
    configs = [
        ("Bare metal, 4KB pages", "bare_metal", "4KB", None),
        ("Bare metal, 2MB pages", "bare_metal", "2MB", None),
        ("Bare metal, 1GB pages", "bare_metal", "1GB", None),
        ("EPT, 4KB guest + 4KB EPT", "ept", "4KB", "4KB"),
        ("EPT, 2MB guest + 4KB EPT", "ept", "2MB", "4KB"),
        ("EPT, 2MB guest + 2MB EPT", "ept", "2MB", "2MB"),
        ("EPT, 1GB guest + 1GB EPT", "ept", "1GB", "1GB"),
    ]

    print(f"  {'Configuration':<35} {'Mem Accesses':>14} {'Cost (ns)':>10} {'Ratio':>7}")
    print(f"  {'-' * 70}")

    bare_metal_cost = None
    for label, mode, guest_ps, ept_ps in configs:
        if mode == "bare_metal":
            accesses, cost = sim.bare_metal_walk(guest_ps)
        else:
            accesses, cost = sim.ept_walk(guest_ps, ept_ps)

        if bare_metal_cost is None:
            bare_metal_cost = cost
        ratio = cost / bare_metal_cost

        print(f"  {label:<35} {accesses:>14} {cost:>10} {ratio:>6.1f}x")

    print(f"""
  Key observations:
  - EPT with 4KB pages: 24 memory accesses = 6x bare-metal cost!
  - Using 2MB large pages in both guest and EPT reduces to 12 accesses
  - Using 1GB huge pages brings it down to 6 accesses (1.5x bare-metal)
  - This is why HFT systems ALWAYS use huge pages in VMs

  Real-world mitigations:
  - TLB caches both guest and EPT translations (combined mappings)
  - VPID prevents TLB flush on VM entry/exit
  - Modern CPUs have larger TLBs to accommodate EPT entries
  - Huge pages (2MB/1GB) dramatically reduce TLB pressure
    """)


# =============================================================================
# DEMO 4: SR-IOV Architecture Visualization
# =============================================================================
def demo_4_sriov_architecture():
    """
    Visualize SR-IOV NIC architecture and compare packet processing
    latency with different virtualization approaches.
    """
    print("=" * 70)
    print("DEMO 4: SR-IOV Architecture and Latency Comparison")
    print("=" * 70)

    print("""
  SR-IOV (Single Root I/O Virtualization) allows a physical NIC to
  present multiple Virtual Functions (VFs), each assignable to a VM.

  Physical NIC with SR-IOV (e.g., Mellanox ConnectX-6 Dx):
  ==========================================================

  +----------------------------------------------------------------+
  |  Physical NIC                                                   |
  |                                                                 |
  |  +-------------------+                                          |
  |  | Physical Function |  <-- Full PCIe config space              |
  |  | (PF)              |      Managed by host driver              |
  |  | - Port config     |      Creates/destroys VFs                |
  |  | - Switching       |      Sets MAC/VLAN filters               |
  |  | - QoS policies    |                                          |
  |  +-------------------+                                          |
  |                                                                 |
  |  +----------+  +----------+  +----------+  +----------+        |
  |  |   VF 0   |  |   VF 1   |  |   VF 2   |  |   VF 3   |       |
  |  |----------|  |----------|  |----------|  |----------|        |
  |  | TX Queue |  | TX Queue |  | TX Queue |  | TX Queue |        |
  |  | RX Queue |  | RX Queue |  | RX Queue |  | RX Queue |        |
  |  | DMA Eng  |  | DMA Eng  |  | DMA Eng  |  | DMA Eng  |        |
  |  | MSI-X    |  | MSI-X    |  | MSI-X    |  | MSI-X    |        |
  |  | BAR      |  | BAR      |  | BAR      |  | BAR      |        |
  |  +----------+  +----------+  +----------+  +----------+        |
  |       |              |             |             |              |
  +-------|--------------|-------------|-------------|------ -------+
          |              |             |             |
     +---------+    +---------+   +---------+   +---------+
     |  VM 1   |    |  VM 2   |   |  VM 3   |   |  VM 4   |
     | (VFIO)  |    | (VFIO)  |   | (VFIO)  |   | (VFIO)  |
     +---------+    +---------+   +---------+   +---------+
    """)

    # Compare packet processing latency across different approaches
    print("  Packet Processing Latency Comparison:")
    print("  " + "=" * 66)

    approaches = [
        {
            "name": "Bare Metal + Kernel",
            "path": "NIC -> IRQ -> Kernel -> Socket -> App",
            "latency_ns": 5000,
            "jitter_ns": 2000,
            "pps_mpps": 5.0,
            "hft_use": "Monitoring, non-critical",
        },
        {
            "name": "Bare Metal + DPDK",
            "path": "NIC -> DMA -> App (poll)",
            "latency_ns": 800,
            "jitter_ns": 100,
            "pps_mpps": 40.0,
            "hft_use": "Hot path (market data, orders)",
        },
        {
            "name": "VM + virtio",
            "path": "NIC -> Host -> virtio -> Guest -> App",
            "latency_ns": 30000,
            "jitter_ns": 15000,
            "pps_mpps": 1.0,
            "hft_use": "Never for trading",
        },
        {
            "name": "VM + vhost-net",
            "path": "NIC -> vhost -> Guest -> App",
            "latency_ns": 15000,
            "jitter_ns": 8000,
            "pps_mpps": 2.5,
            "hft_use": "Management VMs only",
        },
        {
            "name": "VM + SR-IOV (VF)",
            "path": "NIC VF -> DMA -> Guest -> App",
            "latency_ns": 2000,
            "jitter_ns": 500,
            "pps_mpps": 15.0,
            "hft_use": "Secondary strategies",
        },
        {
            "name": "VM + SR-IOV + DPDK",
            "path": "NIC VF -> DMA -> App (poll)",
            "latency_ns": 1200,
            "jitter_ns": 200,
            "pps_mpps": 35.0,
            "hft_use": "Near-hot-path in VMs",
        },
    ]

    print(f"\n  {'Approach':<25} {'Latency':>10} {'Jitter':>10} "
          f"{'Throughput':>12} {'HFT Use'}")
    print(f"  {'-' * 80}")
    for a in approaches:
        lat = f"{a['latency_ns']} ns" if a['latency_ns'] < 10000 \
            else f"{a['latency_ns']/1000:.0f} us"
        jit = f"{a['jitter_ns']} ns" if a['jitter_ns'] < 10000 \
            else f"{a['jitter_ns']/1000:.0f} us"
        print(f"  {a['name']:<25} {lat:>10} {jit:>10} "
              f"{a['pps_mpps']:>9.1f}Mpps   {a['hft_use']}")

    # Show SR-IOV setup on Linux
    print(f"""
  Linux SR-IOV Setup (for reference):
  ====================================
  # Enable SR-IOV on a NIC (e.g., enp3s0f0)
  echo 4 > /sys/class/net/enp3s0f0/device/sriov_numvfs

  # Verify VFs were created
  lspci | grep "Virtual Function"

  # Assign VF to VM via VFIO
  echo "0000:03:10.0" > /sys/bus/pci/devices/0000:03:10.0/driver/unbind
  echo "vfio-pci" > /sys/bus/pci/devices/0000:03:10.0/driver_override
  echo "0000:03:10.0" > /sys/bus/pci/drivers/vfio-pci/bind

  # Pass to QEMU/KVM VM
  qemu-system-x86_64 ... -device vfio-pci,host=03:10.0
    """)

    # Check for SR-IOV capable NICs on this system
    print("  Checking this system for SR-IOV capable NICs...")
    system = platform.system()

    if system == "Linux":
        try:
            result = subprocess.run(
                ["find", "/sys/class/net", "-name", "sriov_totalvfs"],
                capture_output=True, text=True, timeout=5
            )
            sriov_paths = [l for l in result.stdout.strip().split("\n") if l]
            if sriov_paths:
                for path in sriov_paths:
                    nic = path.split("/")[4]
                    with open(path) as f:
                        total_vfs = f.read().strip()
                    num_vfs_path = path.replace("totalvfs", "numvfs")
                    with open(num_vfs_path) as f:
                        active_vfs = f.read().strip()
                    print(f"  {nic}: {total_vfs} VFs supported, "
                          f"{active_vfs} active")
            else:
                print("  No SR-IOV capable NICs found")
        except (subprocess.SubprocessError, FileNotFoundError, OSError):
            print("  Could not query SR-IOV status")
    elif system == "Darwin":
        print("  macOS does not support SR-IOV (no VFIO/IOMMU framework)")
        print("  SR-IOV is a Linux/server technology for data center NICs")
    else:
        print(f"  SR-IOV detection not implemented for {system}")
    print()


# =============================================================================
# DEMO 5: Virtualization Overhead Budget Calculator
# =============================================================================
def demo_5_overhead_budget():
    """
    Calculate a full virtualization overhead budget for an HFT system,
    showing where every microsecond goes and comparing VM vs bare-metal.
    """
    print("=" * 70)
    print("DEMO 5: Virtualization Overhead Budget Calculator")
    print("=" * 70)

    print("""
  An HFT system's latency budget is measured in microseconds. Every
  layer of virtualization adds overhead. This calculator shows the
  cumulative cost of virtualization decisions.

  Scenario: Market data packet arrives at NIC, must be processed
  and an order sent back. Total "tick-to-trade" budget.
    """)

    class LatencyBudget:
        """Model cumulative latency for different system configurations."""

        def __init__(self, name):
            self.name = name
            self.components = []

        def add(self, component, latency_ns, jitter_ns=0):
            self.components.append({
                "component": component,
                "latency_ns": latency_ns,
                "jitter_ns": jitter_ns,
            })

        def total_latency(self):
            return sum(c["latency_ns"] for c in self.components)

        def total_jitter(self):
            return sum(c["jitter_ns"] for c in self.components)

        def display(self):
            print(f"\n  Configuration: {self.name}")
            print(f"  {'Component':<35} {'Latency':>10} {'Jitter':>10}")
            print(f"  {'-' * 57}")
            for c in self.components:
                lat = f"{c['latency_ns']:,} ns"
                jit = f"+/-{c['jitter_ns']:,} ns" if c['jitter_ns'] else "---"
                print(f"  {c['component']:<35} {lat:>10} {jit:>10}")
            print(f"  {'-' * 57}")
            total = self.total_latency()
            total_jit = self.total_jitter()
            print(f"  {'TOTAL':<35} {total:>7,} ns {'+/-' + str(total_jit) + ' ns':>10}")
            print(f"  {'':35} = {total/1000:>5.1f} us")

    # Configuration 1: Bare Metal + Kernel Bypass (optimal HFT)
    bare_metal = LatencyBudget("Bare Metal + DPDK (Optimal HFT)")
    bare_metal.add("NIC wire-to-DMA", 200, 20)
    bare_metal.add("DMA to host memory", 100, 10)
    bare_metal.add("DPDK poll + parse", 300, 50)
    bare_metal.add("Strategy logic", 200, 30)
    bare_metal.add("Order construction", 100, 10)
    bare_metal.add("DPDK TX submit", 150, 20)
    bare_metal.add("NIC DMA-to-wire", 200, 20)

    # Configuration 2: VM + SR-IOV + DPDK (best VM option)
    sriov_vm = LatencyBudget("VM + SR-IOV + DPDK (Best VM Option)")
    sriov_vm.add("NIC wire-to-DMA (VF)", 200, 20)
    sriov_vm.add("DMA to guest memory (IOMMU)", 250, 50)
    sriov_vm.add("DPDK poll + parse (in guest)", 350, 80)
    sriov_vm.add("EPT translation overhead", 150, 100)
    sriov_vm.add("Strategy logic", 200, 30)
    sriov_vm.add("Order construction", 100, 10)
    sriov_vm.add("DPDK TX submit (in guest)", 200, 40)
    sriov_vm.add("NIC DMA-to-wire (VF)", 200, 20)

    # Configuration 3: VM + virtio (worst case)
    virtio_vm = LatencyBudget("VM + virtio Networking (Non-HFT)")
    virtio_vm.add("NIC wire-to-DMA (host)", 200, 20)
    virtio_vm.add("Host kernel network stack", 3000, 1000)
    virtio_vm.add("VM exit (virtio notify)", 1500, 500)
    virtio_vm.add("virtio ring processing", 2000, 800)
    virtio_vm.add("Guest kernel network stack", 3000, 1000)
    virtio_vm.add("Socket recv in application", 1000, 200)
    virtio_vm.add("Strategy logic", 200, 30)
    virtio_vm.add("Socket send + guest kernel", 2000, 500)
    virtio_vm.add("VM exit (virtio TX notify)", 1500, 500)
    virtio_vm.add("Host kernel TX path", 3000, 1000)
    virtio_vm.add("NIC DMA-to-wire (host)", 200, 20)

    # Configuration 4: VM + SR-IOV kernel (medium)
    sriov_kernel = LatencyBudget("VM + SR-IOV + Kernel Stack (Medium)")
    sriov_kernel.add("NIC wire-to-DMA (VF)", 200, 20)
    sriov_kernel.add("DMA to guest memory (IOMMU)", 250, 50)
    sriov_kernel.add("Guest kernel interrupt handling", 500, 200)
    sriov_kernel.add("Guest kernel network stack", 2500, 800)
    sriov_kernel.add("EPT translation overhead", 200, 100)
    sriov_kernel.add("Socket recv in application", 800, 150)
    sriov_kernel.add("Strategy logic", 200, 30)
    sriov_kernel.add("Socket send + guest kernel TX", 2000, 500)
    sriov_kernel.add("NIC DMA-to-wire (VF)", 200, 20)

    configs = [bare_metal, sriov_vm, sriov_kernel, virtio_vm]

    for config in configs:
        config.display()

    # Summary comparison
    print(f"\n  {'=' * 65}")
    print(f"  SUMMARY: Tick-to-Trade Latency Comparison")
    print(f"  {'=' * 65}")
    print(f"\n  {'Configuration':<40} {'Latency':>10} {'vs Bare Metal':>15}")
    print(f"  {'-' * 65}")

    base = bare_metal.total_latency()
    for config in configs:
        total = config.total_latency()
        overhead = total - base
        ratio = total / base
        lat_str = f"{total/1000:.1f} us"
        if overhead == 0:
            overhead_str = "baseline"
        else:
            overhead_str = f"+{overhead/1000:.1f} us ({ratio:.1f}x)"
        print(f"  {config.name:<40} {lat_str:>10} {overhead_str:>15}")

    print(f"""
  Key Insight:
  - Bare metal DPDK: ~{bare_metal.total_latency()/1000:.1f} us tick-to-trade
  - Best VM (SR-IOV+DPDK): ~{sriov_vm.total_latency()/1000:.1f} us (+{(sriov_vm.total_latency()-base)/1000:.1f} us overhead)
  - Worst VM (virtio): ~{virtio_vm.total_latency()/1000:.1f} us ({virtio_vm.total_latency()/base:.0f}x bare metal!)

  For top-tier HFT (HRT, Jump, Citadel Securities), even the
  {(sriov_vm.total_latency()-base)/1000:.1f} us SR-IOV overhead is unacceptable on the
  primary strategy. SR-IOV is used for secondary strategies or
  when multiple teams must share a co-lo server.
    """)


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 70)
    print("  DAY 69: VIRTUALIZATION")
    print("=" * 70 + "\n")

    demo_1_detect_virtualization()
    demo_2_vm_exit_costs()
    demo_3_ept_walk_simulator()
    demo_4_sriov_architecture()
    demo_5_overhead_budget()

    print("=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
    1. TYPE-1 vs TYPE-2: Type-1 hypervisors (KVM, Xen, ESXi) run on
       bare metal and dominate production. KVM is unique -- Linux itself
       becomes the hypervisor. Type-2 (VirtualBox) adds a host OS layer
       and is only for development/testing.

    2. HARDWARE ASSISTS ARE ESSENTIAL: VT-x (VMX root/non-root modes),
       EPT (hardware nested page tables), and VPID (TLB tagging) are
       what make modern virtualization practical. Without them, every
       privileged instruction requires expensive software emulation.

    3. VM EXITS DOMINATE OVERHEAD: Each VM exit costs ~1000-3000 CPU
       cycles. I/O operations, interrupt handling, and control register
       access are the main culprits. Minimizing exits via VFIO
       passthrough and posted interrupts is the key optimization.

    4. EPT AMPLIFIES TLB MISSES: A single TLB miss with 4KB pages
       requires up to 24 memory accesses (6x bare-metal). Always use
       2MB or 1GB huge pages in VMs to reduce EPT walk depth and
       TLB pressure.

    5. SR-IOV BRIDGES THE GAP: SR-IOV virtual functions give VMs
       near-bare-metal NIC performance by bypassing the host network
       stack entirely. Combined with IOMMU for security and DPDK for
       kernel bypass, SR-IOV enables ~1-2 us packet latency in VMs.

    6. HFT DEMANDS BARE METAL: The fastest trading systems eliminate
       every unnecessary layer. Co-lo servers run bare-metal Linux with
       isolated cores, huge pages, and kernel-bypass networking. VMs
       are used only for non-latency-critical workloads or when resource
       sharing justifies the ~0.5-1 us overhead penalty.
""")


# =============================================================================
# FURTHER READING
# =============================================================================
# - Popek & Goldberg, "Formal Requirements for Virtualizable Third
#   Generation Architectures" (1974, CACM 17(7)) — the classic proof of
#   what makes an ISA virtualizable (trap-and-emulate, sensitive vs.
#   privileged instructions).
#   https://www.princeton.edu/~rblee/ELE572Papers/Fall04Readings/secureOS/popek_virtualizable.pdf
# - Barham et al., "Xen and the Art of Virtualization" (2003, SOSP) —
#   paravirtualization, Dom0/DomU, and hypercalls.
#   https://www.cl.cam.ac.uk/research/srg/netos/papers/2003-xensosp.pdf
# - Intel 64 and IA-32 SDM, Vol. 3C — VMX (VT-x), EPT, VPID, and VM-exit
#   costs.
#   https://www.intel.com/content/www/us/en/developer/articles/technical/intel-sdm.html
# - Linux kernel docs, "PCI Express I/O Virtualization HOWTO" — SR-IOV
#   physical/virtual functions and NIC passthrough.
#   https://docs.kernel.org/PCI/pci-iov-howto.html
# =============================================================================
