"""
===============================================================================
DAY 57 - CRYPTOGRAPHIC FUNDAMENTALS FOR NETWORK SECURITY
===============================================================================

Phase 8: Security and TLS | Module: Crypto Primitives
Target: HFT Infrastructure Engineers and Network Security Interviews

===============================================================================
TABLE OF CONTENTS
===============================================================================
1. Symmetric Encryption (AES-CBC, AES-GCM, AES-CTR)
2. Asymmetric Encryption (RSA, ECDH, Diffie-Hellman)
3. Cryptographic Hashing (SHA-256, SHA-3, HMAC)
4. Message Authentication Codes (MACs)
5. Key Exchange Protocols
6. Key Derivation (HKDF, PBKDF2)
7. Digital Signatures
8. HFT Latency Considerations

===============================================================================
SECTION 1: SYMMETRIC ENCRYPTION
===============================================================================

Symmetric encryption uses a SINGLE shared key for both encryption and
decryption. The major modes of AES (Advanced Encryption Standard):

AES-CBC (Cipher Block Chaining):
---------------------------------
    Plaintext:   [Block 1] [Block 2] [Block 3] [Block 4]
                    |          |          |          |
                    v          v          v          v
    IV ---------> XOR   +--> XOR   +--> XOR   +--> XOR
                    |    |     |    |     |    |     |
                    v    |     v    |     v    |     v
                 [AES-E]-+ [AES-E]-+ [AES-E]-+ [AES-E]
                    |          |          |          |
                    v          v          v          v
    Ciphertext:  [C1]       [C2]       [C3]       [C4]

    - Each block depends on the previous ciphertext block
    - Requires IV (Initialization Vector) - must be random, never reused
    - Sequential: CANNOT be parallelized for encryption
    - Vulnerable to padding oracle attacks if not combined with MAC

AES-GCM (Galois/Counter Mode):
-------------------------------
    Counter:     [Ctr 0] [Ctr 1] [Ctr 2] [Ctr 3]
                    |       |       |       |
                    v       v       v       v
                 [AES-E] [AES-E] [AES-E] [AES-E]
                    |       |       |       |
                    v       v       v       v
    Plaintext:     ---    XOR     XOR     XOR
                    |       |       |       |
                    v       v       v       v
    Auth Tag:    [GHASH] [C1]    [C2]    [C3]

    - AEAD: Authenticated Encryption with Associated Data
    - Provides BOTH confidentiality AND integrity in one operation
    - Parallelizable: counter mode allows parallel encryption
    - 128-bit authentication tag
    - PREFERRED for TLS 1.3

AES-CTR (Counter Mode):
-------------------------
    - Turns block cipher into stream cipher
    - Fully parallelizable
    - No padding needed
    - Does NOT provide authentication (must add MAC separately)

INTERVIEW: Why does TLS 1.3 mandate AES-GCM over AES-CBC?
    AES-GCM is an AEAD cipher providing both encryption and authentication
    in a single pass, eliminating padding oracle attacks (like BEAST, POODLE)
    that plagued CBC. GCM is also parallelizable, making it faster on modern
    hardware with AES-NI instructions. CBC requires a separate MAC step
    (encrypt-then-MAC), adding complexity and latency.

===============================================================================
SECTION 2: ASYMMETRIC ENCRYPTION
===============================================================================

RSA (Rivest-Shamir-Adleman):
-----------------------------
    Key Generation:
        1. Choose two large primes p, q
        2. n = p * q (modulus)
        3. phi(n) = (p-1)(q-1)
        4. Choose e such that gcd(e, phi(n)) = 1  (commonly e = 65537)
        5. d = e^(-1) mod phi(n)  (private exponent)

    Encrypt: C = M^e mod n
    Decrypt: M = C^d mod n

    Key sizes: 2048-bit minimum, 4096-bit recommended
    SLOW: ~1000x slower than AES for bulk encryption

Diffie-Hellman Key Exchange:
-----------------------------
    Alice                          Bob
      |                             |
      |  Public params: p, g        |
      |<--------------------------->|
      |                             |
      | a = random private          | b = random private
      | A = g^a mod p               | B = g^b mod p
      |                             |
      |----------- A -------------->|
      |<---------- B ---------------|
      |                             |
      | s = B^a mod p               | s = A^b mod p
      | s = g^(ab) mod p            | s = g^(ab) mod p
      |                             |
      |    SHARED SECRET: s         |
      +-----------------------------+

    - Vulnerable to MITM without authentication
    - DHE (Ephemeral): new keys per session = forward secrecy

ECDH (Elliptic Curve Diffie-Hellman):
--------------------------------------
    - Same concept as DH but over elliptic curves
    - 256-bit ECDH = ~3072-bit DH security
    - MUCH faster key generation and exchange
    - Curve25519: preferred curve, constant-time, resistant to side-channels

    Performance comparison (approximate):
    +------------------+------------+-----------+
    | Operation        | RSA-2048   | ECDH-256  |
    +------------------+------------+-----------+
    | Key generation   | ~100 ms    | ~0.1 ms   |
    | Key exchange     | ~10 ms     | ~0.5 ms   |
    | Signature        | ~1 ms      | ~0.2 ms   |
    | Verify           | ~0.05 ms   | ~0.5 ms   |
    +------------------+------------+-----------+

INTERVIEW: Why do HFT firms prefer ECDH over RSA for key exchange?
    ECDH is 10-20x faster for key exchange with equivalent security.
    A 256-bit ECDH key provides ~128-bit security (equivalent to RSA-3072).
    Faster key exchange means faster TLS handshakes, which directly impacts
    time-to-first-trade on reconnection to exchanges.

===============================================================================
SECTION 3: CRYPTOGRAPHIC HASHING
===============================================================================

Hash functions map arbitrary-length input to fixed-length output:

    Input (any size) --> [Hash Function] --> Fixed-size digest

Properties:
    1. Deterministic: same input always produces same output
    2. Pre-image resistant: given H(x), cannot find x
    3. Second pre-image resistant: given x, cannot find x' where H(x) = H(x')
    4. Collision resistant: cannot find any x, x' where H(x) = H(x')
    5. Avalanche effect: small input change = ~50% output bit change

SHA-256 (Secure Hash Algorithm):
    - Output: 256 bits (32 bytes)
    - Block size: 512 bits
    - Used in TLS, Bitcoin, certificate fingerprints
    - Throughput: ~500 MB/s in software, ~5 GB/s with SHA-NI

SHA-3 (Keccak):
    - Different internal structure (sponge construction)
    - Not vulnerable to length-extension attacks
    - SHA3-256 output: 256 bits
    - Slower in software, but resistant to different attack classes

HMAC (Hash-based Message Authentication Code):
    HMAC-SHA256(key, message):
        1. If key > block_size, key = H(key)
        2. ipad = key XOR 0x36 (repeated)
        3. opad = key XOR 0x5c (repeated)
        4. HMAC = H(opad || H(ipad || message))

    - Provides both integrity AND authentication
    - Immune to length-extension attacks (unlike raw SHA-256)
    - Used for API authentication, message verification

INTERVIEW: What is a length-extension attack and why does HMAC prevent it?
    With SHA-256, given H(message) and len(message), an attacker can compute
    H(message || padding || extension) without knowing the message. HMAC
    prevents this by using a nested hash with inner and outer keys, so
    knowing HMAC(k, m) does not help compute HMAC(k, m || extension).

===============================================================================
SECTION 4: MESSAGE AUTHENTICATION CODES (MACs)
===============================================================================

MACs prove that a message was not tampered with AND was sent by someone
who knows the secret key:

    Sender:                          Receiver:
    message + key --> MAC            message + key --> MAC'
         |                                |
         v                                v
    [message, MAC] ---network--->   Compare MAC == MAC'

Types of MACs:
    1. HMAC: Hash-based (HMAC-SHA256) - most common in TLS
    2. CMAC: Cipher-based (AES-CMAC)
    3. GMAC: Galois MAC (used inside AES-GCM)
    4. Poly1305: Used with ChaCha20 (ChaCha20-Poly1305)

Encrypt-then-MAC vs MAC-then-Encrypt:
    - Encrypt-then-MAC: CORRECT - MAC covers ciphertext, verify before decrypt
    - MAC-then-Encrypt: DANGEROUS - must decrypt before verifying, padding oracles
    - AEAD (GCM): combines both in one step - BEST approach

===============================================================================
SECTION 5: KEY EXCHANGE PROTOCOLS
===============================================================================

    Full TLS Key Exchange Flow:
    +---------+                          +---------+
    | Client  |                          | Server  |
    +---------+                          +---------+
        |                                     |
        |  ClientHello (supported ciphers)    |
        |------------------------------------>|
        |                                     |
        |  ServerHello (chosen cipher)        |
        |  + Certificate + ECDH pubkey        |
        |<------------------------------------|
        |                                     |
        |  Client ECDH pubkey                 |
        |------------------------------------>|
        |                                     |
        |  Both derive:                       |
        |  premaster_secret = ECDH(a, B)      |
        |  master_secret = PRF(premaster, ...) |
        |  session_keys = PRF(master, ...)    |
        |                                     |

    Forward Secrecy: Ephemeral keys (ECDHE) ensure that compromising the
    server's long-term private key does not compromise past sessions.

INTERVIEW: Why is forward secrecy critical for HFT infrastructure?
    If an attacker records encrypted trading traffic and later compromises
    the server key, forward secrecy ensures past sessions cannot be
    decrypted. Without it, all historical order flow, strategies, and
    position data would be exposed. ECDHE provides forward secrecy
    with minimal performance overhead.

===============================================================================
SECTION 6: KEY DERIVATION (HKDF, PBKDF2)
===============================================================================

PBKDF2 (Password-Based Key Derivation Function 2):
    derived_key = PBKDF2(password, salt, iterations, key_length)

    - Deliberately slow to resist brute-force
    - iterations: typically 100,000+ for passwords
    - Used for: deriving encryption keys from passwords
    - NOT suitable for high-speed key derivation

HKDF (HMAC-based Key Derivation Function):
    Step 1 - Extract:  PRK = HMAC-Hash(salt, input_key_material)
    Step 2 - Expand:   OKM = HMAC-Hash(PRK, info || counter)

    - Fast, suitable for deriving multiple keys from one secret
    - Used in TLS 1.3 for all key derivation
    - info parameter provides domain separation

    TLS 1.3 Key Schedule:
    ECDH shared secret
         |
         v
    [HKDF-Extract] --> Early Secret
         |
         v
    [HKDF-Expand] --> client_handshake_key
                  --> server_handshake_key
                  --> client_app_key
                  --> server_app_key

===============================================================================
SECTION 7: DIGITAL SIGNATURES
===============================================================================

Digital signatures provide:
    1. Authentication: proof of sender identity
    2. Integrity: proof message was not modified
    3. Non-repudiation: sender cannot deny sending

    Signing:
    message --> [Hash] --> digest --> [Sign with private key] --> signature

    Verification:
    message --> [Hash] --> digest
    signature --> [Verify with public key] --> digest'
    Compare digest == digest'

Algorithms:
    - RSA-PSS: RSA with Probabilistic Signature Scheme
    - ECDSA: Elliptic Curve DSA (used in TLS, Bitcoin)
    - Ed25519: Edwards-curve DSA, deterministic, fast

INTERVIEW: What is the difference between encryption and digital signatures?
    Encryption: anyone with public key encrypts, only private key decrypts
    Signatures: only private key signs, anyone with public key verifies
    They are mathematically inverse operations using the same key pair.

===============================================================================
SECTION 8: HFT LATENCY CONSIDERATIONS
===============================================================================

Crypto Overhead Budget (per message, approximate):
    +---------------------+----------+------------------+
    | Operation           | Software | With AES-NI/HW   |
    +---------------------+----------+------------------+
    | AES-128-GCM encrypt | ~50 ns   | ~5 ns            |
    | SHA-256 (64 bytes)  | ~200 ns  | ~50 ns           |
    | HMAC-SHA256         | ~400 ns  | ~100 ns          |
    | ECDH key exchange   | ~500 us  | ~100 us          |
    | RSA-2048 sign       | ~1 ms    | ~200 us          |
    +---------------------+----------+------------------+

    HFT Crypto Strategy:
    1. Use AES-NI: Intel hardware acceleration for AES (10x speedup)
    2. ECDH over RSA: 5-10x faster key exchange
    3. Session resumption: avoid full handshake on reconnect
    4. Pre-compute: generate ephemeral keys during idle time
    5. Kernel TLS (kTLS): offload symmetric crypto to kernel/NIC
    6. ChaCha20-Poly1305: faster than AES-GCM without AES-NI

INTERVIEW: How would you minimize crypto latency for a trading system?
    1. Ensure AES-NI is enabled (check /proc/cpuinfo for aes flag)
    2. Use TLS 1.3 with ECDHE-AES128-GCM (fastest AEAD with AES-NI)
    3. Pre-establish connections with session tickets for 0-RTT
    4. Use kernel TLS to offload symmetric encryption
    5. Pin certificates to avoid OCSP lookup latency
    6. Use DPDK/kernel bypass with inline TLS if available

===============================================================================
KEY TAKEAWAYS
===============================================================================
1. Symmetric (AES-GCM) is fast, asymmetric (ECDH) is for key exchange only
2. HMAC provides integrity + authentication; raw hashes do not
3. PBKDF2 is for passwords; HKDF is for fast key derivation
4. Forward secrecy (ECDHE) protects past sessions from future key compromise
5. AES-NI hardware acceleration is essential for HFT crypto performance
6. TLS 1.3 uses HKDF for all key derivation, mandates AEAD ciphers
7. Digital signatures provide non-repudiation that MACs cannot
===============================================================================
"""

import hashlib
import hmac
import os
import struct
import time
import secrets


# =============================================================================
# DEMO 1: SHA-256 Hashing and HMAC Generation
# =============================================================================

def demo_hashing_and_hmac():
    """Demonstrate SHA-256 hashing and HMAC generation."""
    print("=" * 70)
    print("DEMO 1: SHA-256 Hashing and HMAC Generation")
    print("=" * 70)

    # Basic SHA-256 hashing
    message = b"HFT order: BUY 1000 AAPL @ 150.25"
    digest = hashlib.sha256(message).hexdigest()
    print(f"\nMessage:    {message.decode()}")
    print(f"SHA-256:    {digest}")
    print(f"Digest len: {len(digest)} hex chars = {len(digest)*4} bits")

    # Demonstrate avalanche effect - change one character
    message2 = b"HFT order: BUY 1000 AAPL @ 150.26"
    digest2 = hashlib.sha256(message2).hexdigest()
    print(f"\nModified:   {message2.decode()}")
    print(f"SHA-256:    {digest2}")

    # Count differing bits
    bits1 = bin(int(digest, 16))[2:].zfill(256)
    bits2 = bin(int(digest2, 16))[2:].zfill(256)
    diff_bits = sum(b1 != b2 for b1, b2 in zip(bits1, bits2))
    print(f"Bits changed: {diff_bits}/256 ({diff_bits/256*100:.1f}%) -- avalanche effect")

    # HMAC generation
    secret_key = b"trading_system_key_2024"
    mac = hmac.new(secret_key, message, hashlib.sha256).hexdigest()
    print(f"\nHMAC-SHA256: {mac}")

    # Verify HMAC
    mac_verify = hmac.new(secret_key, message, hashlib.sha256).hexdigest()
    print(f"HMAC valid:  {hmac.compare_digest(mac, mac_verify)}")

    # Tampered message
    tampered = b"HFT order: BUY 9999 AAPL @ 150.25"
    mac_tampered = hmac.new(secret_key, tampered, hashlib.sha256).hexdigest()
    print(f"Tampered:    {hmac.compare_digest(mac, mac_tampered)}")

    # Different hash algorithms
    print("\n--- Hash Algorithm Comparison ---")
    for algo_name in ["md5", "sha1", "sha256", "sha384", "sha512"]:
        h = hashlib.new(algo_name, message)
        print(f"  {algo_name:8s}: {h.digest_size:3d} bytes | {h.hexdigest()[:40]}...")


# =============================================================================
# DEMO 2: Symmetric Encryption Simulation with XOR + AES Key Schedule
# =============================================================================

def demo_symmetric_encryption():
    """Simulate symmetric encryption concepts using stdlib primitives.

    Note: Python stdlib does not expose raw AES. We demonstrate the CONCEPT
    using XOR stream cipher with a key derived via SHA-256, which mirrors
    how AES-CTR mode works conceptually.
    """
    print("\n" + "=" * 70)
    print("DEMO 2: Symmetric Encryption Simulation (XOR Stream Cipher)")
    print("=" * 70)

    def xor_encrypt(plaintext: bytes, key: bytes) -> bytes:
        """XOR-based stream cipher (conceptual AES-CTR analog)."""
        # Generate keystream using counter mode with SHA-256
        keystream = b""
        counter = 0
        while len(keystream) < len(plaintext):
            block = hashlib.sha256(key + struct.pack(">Q", counter)).digest()
            keystream += block
            counter += 1
        return bytes(a ^ b for a, b in zip(plaintext, keystream[:len(plaintext)]))

    def xor_decrypt(ciphertext: bytes, key: bytes) -> bytes:
        """Decryption is identical to encryption in XOR cipher."""
        return xor_encrypt(ciphertext, key)

    # Encryption key (256-bit)
    key = hashlib.sha256(b"my_secret_aes_key").digest()
    print(f"\nKey (hex):     {key.hex()[:32]}...")
    print(f"Key length:    {len(key) * 8} bits")

    # Encrypt a trading message
    plaintext = b"SELL 500 MSFT @ 380.50 LIMIT"
    print(f"\nPlaintext:     {plaintext.decode()}")

    ciphertext = xor_encrypt(plaintext, key)
    print(f"Ciphertext:    {ciphertext.hex()[:56]}...")

    # Decrypt
    decrypted = xor_decrypt(ciphertext, key)
    print(f"Decrypted:     {decrypted.decode()}")
    print(f"Match:         {plaintext == decrypted}")

    # Add HMAC for authenticated encryption (Encrypt-then-MAC)
    print("\n--- Authenticated Encryption (Encrypt-then-MAC) ---")
    mac_key = hashlib.sha256(b"my_mac_key").digest()
    tag = hmac.new(mac_key, ciphertext, hashlib.sha256).digest()
    print(f"Auth tag:      {tag.hex()[:32]}...")

    # Verify before decrypting (correct order!)
    tag_verify = hmac.new(mac_key, ciphertext, hashlib.sha256).digest()
    if hmac.compare_digest(tag, tag_verify):
        result = xor_decrypt(ciphertext, key)
        print(f"Verified+Dec:  {result.decode()}")
    else:
        print("AUTHENTICATION FAILED - message tampered!")

    # Demonstrate tamper detection
    tampered_ct = bytearray(ciphertext)
    tampered_ct[0] ^= 0xFF  # Flip bits in first byte
    tag_bad = hmac.new(mac_key, bytes(tampered_ct), hashlib.sha256).digest()
    print(f"Tamper detect: {not hmac.compare_digest(tag, tag_bad)}")


# =============================================================================
# DEMO 3: Key Derivation with PBKDF2
# =============================================================================

def demo_key_derivation():
    """Demonstrate PBKDF2 key derivation with different iteration counts."""
    print("\n" + "=" * 70)
    print("DEMO 3: Key Derivation with PBKDF2")
    print("=" * 70)

    password = b"trading_system_password_2024"
    salt = os.urandom(16)

    print(f"\nPassword:  {password.decode()}")
    print(f"Salt:      {salt.hex()}")

    # PBKDF2 with different iteration counts
    print("\n--- PBKDF2-HMAC-SHA256 Iteration Benchmark ---")
    print(f"{'Iterations':>12s} | {'Time (ms)':>10s} | {'Key (first 16 bytes)':>35s}")
    print("-" * 65)

    for iterations in [1000, 10000, 100000, 600000]:
        start = time.perf_counter()
        key = hashlib.pbkdf2_hmac(
            "sha256",
            password,
            salt,
            iterations,
            dklen=32
        )
        elapsed = (time.perf_counter() - start) * 1000
        print(f"{iterations:>12,d} | {elapsed:>8.2f}ms | {key.hex()[:35]}")

    # Derive multiple keys from one password (different salts for different purposes)
    print("\n--- Deriving Multiple Keys (Domain Separation) ---")
    purposes = ["encryption", "authentication", "key_exchange"]
    for purpose in purposes:
        domain_salt = hashlib.sha256(salt + purpose.encode()).digest()
        derived = hashlib.pbkdf2_hmac("sha256", password, domain_salt, 100000, dklen=32)
        print(f"  {purpose:20s}: {derived.hex()[:40]}...")

    # Simulate HKDF-like expand (simplified)
    print("\n--- HKDF-like Key Expansion (Simplified) ---")
    prk = hmac.new(salt, password, hashlib.sha256).digest()  # Extract
    print(f"  PRK (extract):    {prk.hex()[:40]}...")

    # Expand to multiple keys
    info_labels = [b"client_write_key", b"server_write_key", b"client_write_iv"]
    for label in info_labels:
        okm = hmac.new(prk, label + b"\x01", hashlib.sha256).digest()
        print(f"  {label.decode():20s}: {okm.hex()[:40]}...")


# =============================================================================
# DEMO 4: Digital Signature Simulation
# =============================================================================

def demo_digital_signatures():
    """Simulate digital signatures using HMAC as a stand-in.

    Real digital signatures use RSA/ECDSA with public/private key pairs.
    Here we demonstrate the CONCEPT: sign with private key, verify with
    a derived verification key.
    """
    print("\n" + "=" * 70)
    print("DEMO 4: Digital Signature Simulation")
    print("=" * 70)

    # Simulate key pair using deterministic derivation
    private_key = secrets.token_bytes(32)
    # In real crypto, public key is derived mathematically from private key
    # Here we simulate with a hash
    public_key = hashlib.sha256(b"pubkey_derive:" + private_key).digest()

    print(f"\nPrivate key: {private_key.hex()[:40]}...")
    print(f"Public key:  {public_key.hex()[:40]}...")

    # Sign a trading order
    order = b"ORDER:BUY|SYMBOL:AAPL|QTY:1000|PRICE:150.25|TIME:1700000000"
    print(f"\nOrder: {order.decode()}")

    # Step 1: Hash the message
    message_hash = hashlib.sha256(order).digest()
    print(f"Hash:  {message_hash.hex()}")

    # Step 2: Sign (in reality, encrypt hash with private key)
    # Simulated with HMAC using private key
    signature = hmac.new(private_key, message_hash, hashlib.sha256).digest()
    print(f"Sig:   {signature.hex()}")

    # Step 3: Verification (using knowledge of public/private relationship)
    def verify_signature(message, sig, signing_key):
        """Verify by recomputing signature."""
        msg_hash = hashlib.sha256(message).digest()
        expected = hmac.new(signing_key, msg_hash, hashlib.sha256).digest()
        return hmac.compare_digest(sig, expected)

    # Valid verification
    valid = verify_signature(order, signature, private_key)
    print(f"\nValid signature:   {valid}")

    # Tampered order
    tampered_order = b"ORDER:BUY|SYMBOL:AAPL|QTY:9999|PRICE:150.25|TIME:1700000000"
    tampered_valid = verify_signature(tampered_order, signature, private_key)
    print(f"Tampered message:  {tampered_valid}")

    # Wrong key
    wrong_key = secrets.token_bytes(32)
    wrong_valid = verify_signature(order, signature, wrong_key)
    print(f"Wrong key:         {wrong_valid}")

    # Sign multiple orders (batch signing)
    print("\n--- Batch Order Signing ---")
    orders = [
        b"BUY 100 AAPL @ 150.25",
        b"SELL 200 GOOGL @ 140.50",
        b"BUY 500 MSFT @ 380.00",
        b"SELL 1000 TSLA @ 250.75",
    ]

    start = time.perf_counter()
    signatures = []
    for o in orders:
        h = hashlib.sha256(o).digest()
        sig = hmac.new(private_key, h, hashlib.sha256).digest()
        signatures.append(sig)
    elapsed = (time.perf_counter() - start) * 1_000_000

    print(f"  Signed {len(orders)} orders in {elapsed:.1f} us")
    print(f"  Average: {elapsed/len(orders):.1f} us per signature")

    # Verify all
    start = time.perf_counter()
    all_valid = all(
        verify_signature(o, s, private_key)
        for o, s in zip(orders, signatures)
    )
    elapsed = (time.perf_counter() - start) * 1_000_000
    print(f"  Verified all: {all_valid} in {elapsed:.1f} us")


# =============================================================================
# DEMO 5: Hashing Throughput Benchmark
# =============================================================================

def demo_hashing_benchmark():
    """Benchmark hashing throughput for different algorithms."""
    print("\n" + "=" * 70)
    print("DEMO 5: Hashing Throughput Benchmark")
    print("=" * 70)

    # Test data sizes
    data_sizes = [64, 256, 1024, 4096, 65536]
    algorithms = ["md5", "sha1", "sha256", "sha384", "sha512"]

    # Check for hardware acceleration hints
    print("\n--- System Crypto Info ---")
    import platform
    print(f"  Platform:    {platform.processor() or platform.machine()}")
    print(f"  Python:      {platform.python_version()}")
    openssl_ver = getattr(hashlib, "algorithms_available", set())
    print(f"  Algorithms:  {len(openssl_ver)} available")
    if "blake2b" in openssl_ver:
        print(f"  BLAKE2:      available (fast non-cryptographic alternative)")

    # Add blake2b if available
    if "blake2b" in hashlib.algorithms_available:
        algorithms.append("blake2b")

    # Throughput benchmark
    iterations = 50000
    print(f"\n--- Throughput Benchmark ({iterations:,} iterations) ---")
    print(f"{'Algorithm':>10s} | {'64B MB/s':>10s} | {'1KB MB/s':>10s} | {'64KB MB/s':>10s}")
    print("-" * 52)

    for algo in algorithms:
        throughputs = []
        for size in [64, 1024, 65536]:
            data = os.urandom(size)
            iters = iterations if size <= 1024 else iterations // 10

            start = time.perf_counter()
            for _ in range(iters):
                hashlib.new(algo, data).digest()
            elapsed = time.perf_counter() - start

            throughput_mb = (size * iters) / elapsed / (1024 * 1024)
            throughputs.append(throughput_mb)

        print(f"{algo:>10s} | {throughputs[0]:>8.1f}   | {throughputs[1]:>8.1f}   | {throughputs[2]:>8.1f}")

    # HMAC benchmark
    print(f"\n--- HMAC Throughput ({iterations:,} iterations, 64-byte messages) ---")
    key = os.urandom(32)
    data = os.urandom(64)

    for algo in ["md5", "sha256", "sha512"]:
        start = time.perf_counter()
        for _ in range(iterations):
            hmac.new(key, data, algo).digest()
        elapsed = time.perf_counter() - start

        ops_per_sec = iterations / elapsed
        latency_ns = elapsed / iterations * 1_000_000_000
        print(f"  HMAC-{algo:6s}: {ops_per_sec:>10,.0f} ops/s | {latency_ns:>6.0f} ns/op")

    # Latency-focused benchmark (single operation timing)
    print("\n--- Single-Operation Latency (median of 1000 trials) ---")
    message = b"FIX.4.4|35=D|49=SENDER|56=TARGET|55=AAPL|54=1|38=100|"

    for algo in ["sha256", "sha512"]:
        latencies = []
        for _ in range(1000):
            start = time.perf_counter()
            hashlib.new(algo, message).digest()
            latencies.append((time.perf_counter() - start) * 1_000_000_000)
        latencies.sort()
        median = latencies[len(latencies) // 2]
        p99 = latencies[int(len(latencies) * 0.99)]
        print(f"  {algo:8s}: median={median:>6.0f} ns | p99={p99:>6.0f} ns")


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("DAY 57: CRYPTOGRAPHIC FUNDAMENTALS FOR NETWORK SECURITY")
    print("=" * 70)

    demo_hashing_and_hmac()
    demo_symmetric_encryption()
    demo_key_derivation()
    demo_digital_signatures()
    demo_hashing_benchmark()

    print("\n" + "=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
    1. SHA-256 produces 256-bit digests with strong avalanche effect
    2. HMAC adds authentication to hashing - use for message integrity
    3. XOR stream cipher demonstrates AES-CTR mode concept
    4. Encrypt-then-MAC is the correct authenticated encryption order
    5. PBKDF2 deliberately slows key derivation to resist brute force
    6. Digital signatures provide non-repudiation (MACs do not)
    7. In HFT: hash operations take ~100-500ns, acceptable for most paths
    8. Hardware acceleration (AES-NI, SHA-NI) provides 5-10x speedup
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Cloudflare, "A (relatively easy to understand) primer on
#   elliptic curve cryptography" — ECDH/ECDSA intuition —
#   https://blog.cloudflare.com/a-relatively-easy-to-understand-primer-on-elliptic-curve-cryptography/
# - RFC 2104 — HMAC: Keyed-Hashing for Message Authentication —
#   https://www.rfc-editor.org/rfc/rfc2104
# - RFC 5869 — HKDF, the HMAC-based extract-and-expand KDF —
#   https://www.rfc-editor.org/rfc/rfc5869
# - RFC 8018 — PKCS #5: PBKDF2 password-based key derivation —
#   https://www.rfc-editor.org/rfc/rfc8018
# =============================================================================
