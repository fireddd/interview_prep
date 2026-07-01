"""
Exercise -- Day 57: Cryptography Fundamentals
===============================================

Instructions:
    1. Answer the quiz (multiple choice) by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_57.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: Why is MD5 considered unsuitable for security-critical applications
    such as certificate verification or password hashing?

    A) It produces a 128-bit digest that is too short for any practical use
    B) Collision attacks have been demonstrated, meaning two distinct inputs
       can produce the same hash, undermining integrity guarantees
    C) MD5 is slower than SHA-256 on modern hardware
    D) MD5 requires a secret key, making it impractical

Q2: What advantage does HMAC-SHA256 provide over simply hashing a message
    with SHA-256 to verify integrity?

    A) HMAC produces a shorter digest, saving bandwidth
    B) HMAC incorporates a secret key, so only parties possessing the key
       can produce or verify the authentication tag
    C) HMAC is faster because it only hashes the message once
    D) HMAC eliminates the need for a shared secret between parties

Q3: In symmetric encryption (e.g., AES-GCM) used for encrypting trade
    messages on a private network, why must the nonce/IV never be reused
    with the same key?

    A) Reusing a nonce causes the ciphertext to exceed the maximum
       allowed packet size
    B) Nonce reuse can leak the XOR of two plaintexts and, in authenticated
       modes like GCM, can lead to complete forgery of messages
    C) Nonce reuse makes decryption slower by a factor of two
    D) The AES standard forbids it but there is no practical consequence

Q4: A trading firm needs to let clients verify that market data updates
    genuinely originated from the exchange. Which cryptographic mechanism
    is most appropriate?

    A) Encrypt every update with AES-CBC using a key shared with all clients
    B) Append the MD5 hash of each update so clients can check for corruption
    C) Use asymmetric digital signatures (e.g., ECDSA): the exchange signs
       with its private key and clients verify with the public key
    D) Send each update twice so clients can compare the two copies

Q5: Why do password hashing schemes like PBKDF2 apply many iterations of
    a hash function together with a random salt?

    A) To make the output longer than a single hash invocation
    B) Iterations increase computational cost, slowing brute-force attacks,
       while the salt ensures identical passwords produce different hashes
    C) PBKDF2 iterations compress the password to save storage
    D) The salt encrypts the password so it can be recovered later

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1: B -- MD5 is cryptographically broken. Researchers demonstrated
    practical collision attacks (e.g., Wang et al., 2004), meaning an
    attacker can craft two different inputs that hash to the same value.
    This defeats integrity checks in certificates and file verification.

Q2: B -- A plain hash proves nothing about origin because anyone can
    compute SHA-256(message). HMAC uses a secret key mixed into the
    hashing process via inner/outer padding, so only holders of the key
    can generate or verify the tag. This authenticates both integrity
    and origin.

Q3: B -- In counter-based modes (CTR, GCM), the keystream is derived
    from the key and nonce. Reusing a nonce produces the same keystream,
    so XORing two ciphertexts reveals the XOR of plaintexts. In GCM,
    nonce reuse additionally leaks the authentication key, enabling
    arbitrary forgery.

Q4: C -- Digital signatures provide non-repudiation: only the exchange
    (private key holder) can sign, but anyone with the public key can
    verify. Symmetric schemes (A) require sharing the secret with every
    client, which is fragile. MD5 hashes (B) provide no authentication
    of origin.

Q5: B -- The salt prevents rainbow-table attacks by ensuring the same
    password maps to different hashes for different users. The iteration
    count (work factor) makes each guess expensive, converting a fast
    hash into a deliberately slow key-derivation function that resists
    brute force.
"""

import hashlib
import hmac
import os
import secrets
import time
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# ============================================================================
# Exercise 1: Hashing with hashlib
# ============================================================================
# Implement three functions that compute SHA-256, SHA-512, and MD5 digests
# of a given message (bytes). Return the hex-encoded digest string.
# Then implement a comparison function that hashes the same message with
# all three algorithms and returns a dict mapping algorithm name to the
# time taken in seconds.

def sha256_hash(data: bytes) -> str:
    """Return the SHA-256 hex digest of data."""
    # TODO: implement using hashlib
    pass


def sha512_hash(data: bytes) -> str:
    """Return the SHA-512 hex digest of data."""
    # TODO: implement using hashlib
    pass


def md5_hash(data: bytes) -> str:
    """Return the MD5 hex digest of data."""
    # TODO: implement using hashlib
    pass


def compare_hash_outputs(data: bytes) -> dict:
    """
    Hash data with SHA-256, SHA-512, and MD5.
    Return a dict: {"sha256": hex_str, "sha512": hex_str, "md5": hex_str}.
    """
    # TODO: call the three functions above and collect results
    pass


def test_exercise_1():
    msg = b"HFT latency matters"
    result = compare_hash_outputs(msg)
    assert result is not None, "compare_hash_outputs returned None"
    assert len(result) == 3, "Expected 3 entries in result dict"

    # Verify against known digests
    assert result["sha256"] == hashlib.sha256(msg).hexdigest()
    assert result["sha512"] == hashlib.sha512(msg).hexdigest()
    assert result["md5"] == hashlib.md5(msg).hexdigest()

    # SHA-256 produces 64 hex chars, SHA-512 produces 128, MD5 produces 32
    assert len(result["sha256"]) == 64
    assert len(result["sha512"]) == 128
    assert len(result["md5"]) == 32

    print("[PASS] Exercise 1: Hashing with hashlib")


# ============================================================================
# Exercise 2: HMAC creation and verification
# ============================================================================
# Implement functions to create and verify HMACs using the hmac module.
# The create function takes a key (bytes) and message (bytes) and returns
# the HMAC-SHA256 hex digest. The verify function takes a key, message,
# and expected tag, returning True if valid, False otherwise.

def create_hmac(key: bytes, message: bytes) -> str:
    """Create an HMAC-SHA256 tag for the message. Return hex digest."""
    # TODO: use hmac.new with hashlib.sha256
    pass


def verify_hmac(key: bytes, message: bytes, expected_tag: str) -> bool:
    """
    Verify that the HMAC-SHA256 tag matches the expected value.
    Use constant-time comparison to prevent timing attacks.
    """
    # TODO: recompute the HMAC and compare using hmac.compare_digest
    pass


def test_exercise_2():
    key = b"shared-trading-secret"
    msg = b"BUY AAPL 100 @ 150.25"

    tag = create_hmac(key, msg)
    assert tag is not None, "create_hmac returned None"
    assert len(tag) == 64, "HMAC-SHA256 hex digest should be 64 chars"

    # Valid verification
    assert verify_hmac(key, msg, tag) is True, "Valid HMAC should verify"

    # Tampered message must fail
    tampered = b"BUY AAPL 100 @ 999.99"
    assert verify_hmac(key, tampered, tag) is False, (
        "Tampered message should fail verification"
    )

    # Wrong key must fail
    wrong_key = b"wrong-key"
    assert verify_hmac(wrong_key, msg, tag) is False, (
        "Wrong key should fail verification"
    )

    print("[PASS] Exercise 2: HMAC creation and verification")


# ============================================================================
# Exercise 3: Key derivation with PBKDF2
# ============================================================================
# Implement a function that derives a cryptographic key from a password
# using PBKDF2-HMAC-SHA256. The function should accept a password string,
# an optional salt (bytes), iteration count, and desired key length.
# Return a tuple of (derived_key_hex, salt_hex).

def derive_key(
    password: str,
    salt: bytes = None,
    iterations: int = 100_000,
    key_length: int = 32,
) -> tuple:
    """
    Derive a key from password using PBKDF2-HMAC-SHA256.

    If salt is None, generate a 16-byte random salt using os.urandom.
    Return (derived_key_hex: str, salt_hex: str).
    """
    # TODO: generate salt if needed, then call hashlib.pbkdf2_hmac
    # Return hex-encoded key and hex-encoded salt
    pass


def test_exercise_3():
    password = "trading-platform-2024"

    # Derive a key
    result = derive_key(password)
    assert result is not None, "derive_key returned None"
    key_hex, salt_hex = result
    assert len(key_hex) == 64, "32-byte key should be 64 hex chars"
    assert len(salt_hex) == 32, "16-byte salt should be 32 hex chars"

    # Same password + same salt must produce the same key
    salt = bytes.fromhex(salt_hex)
    key_hex_2, _ = derive_key(password, salt=salt)
    assert key_hex == key_hex_2, "Same password and salt must yield same key"

    # Different salt must produce a different key
    other_salt = os.urandom(16)
    key_hex_3, _ = derive_key(password, salt=other_salt)
    assert key_hex != key_hex_3, "Different salt should yield different key"

    # Different password must produce a different key
    key_hex_4, _ = derive_key("wrong-password", salt=salt)
    assert key_hex != key_hex_4, "Different password should yield different key"

    print("[PASS] Exercise 3: Key derivation with PBKDF2")


# ============================================================================
# Exercise 4: Message signing and verification system
# ============================================================================
# Build a small system that signs structured trading messages and verifies
# them. A signed message bundles: the original message, a timestamp, a
# nonce, and an HMAC tag computed over (nonce + timestamp + message).
# Verification must check the tag and that the timestamp is within an
# acceptable window.

def sign_message(key: bytes, message: str) -> dict:
    """
    Sign a trading message.

    Return a dict with keys:
        "message": the original message string
        "timestamp": current time as float (time.time())
        "nonce": 16-byte random hex string (use secrets.token_hex)
        "tag": HMAC-SHA256 hex digest over (nonce + str(timestamp) + message)
    """
    # TODO: build the signed message dict
    pass


def verify_signed_message(
    key: bytes,
    signed_msg: dict,
    max_age_seconds: float = 5.0,
) -> bool:
    """
    Verify a signed message.

    1. Check that the timestamp is within max_age_seconds of now.
    2. Recompute the HMAC over (nonce + str(timestamp) + message).
    3. Compare with the provided tag using hmac.compare_digest.
    Return True only if both checks pass.
    """
    # TODO: implement timestamp check and HMAC verification
    pass


def test_exercise_4():
    key = b"exchange-signing-key-2024"

    # Sign and immediately verify
    signed = sign_message(key, "SELL TSLA 50 @ 245.00")
    assert signed is not None, "sign_message returned None"
    assert "message" in signed
    assert "timestamp" in signed
    assert "nonce" in signed
    assert "tag" in signed

    assert verify_signed_message(key, signed) is True, (
        "Fresh signed message should verify"
    )

    # Tampered message must fail
    tampered = dict(signed)
    tampered["message"] = "SELL TSLA 50 @ 1.00"
    assert verify_signed_message(key, tampered) is False, (
        "Tampered message should fail"
    )

    # Expired message must fail
    expired = dict(signed)
    expired["timestamp"] = time.time() - 60
    # Recompute the tag with the old timestamp so only the time check fails
    payload = (expired["nonce"] + str(expired["timestamp"])
               + expired["message"])
    expired["tag"] = hmac.new(
        key, payload.encode(), hashlib.sha256
    ).hexdigest()
    assert verify_signed_message(key, expired, max_age_seconds=5.0) is False, (
        "Expired message should fail"
    )

    # Wrong key must fail
    assert verify_signed_message(b"wrong-key", signed) is False, (
        "Wrong key should fail verification"
    )

    print("[PASS] Exercise 4: Message signing and verification system")


# ============================================================================
# Exercise 5: Hash algorithm benchmarking
# ============================================================================
# Benchmark MD5, SHA-1, SHA-256, and SHA-512 on messages of varying sizes.
# For each (algorithm, size) pair, hash the message many times and record
# the average time per hash and throughput in MB/s.

def benchmark_hash(algorithm: str, data: bytes, iterations: int = 5000) -> dict:
    """
    Benchmark a single hash algorithm on the given data.

    Args:
        algorithm: one of "md5", "sha1", "sha256", "sha512"
        data: the message bytes to hash
        iterations: number of times to repeat the hash

    Return a dict:
        "algorithm": algorithm name
        "data_size": len(data)
        "iterations": iterations
        "total_seconds": total wall-clock time for all iterations
        "avg_seconds": average time per hash
        "throughput_mbps": throughput in megabytes per second
    """
    # TODO: time the hashing loop and compute stats
    pass


def run_benchmark_suite() -> list:
    """
    Run benchmarks for MD5, SHA-1, SHA-256, SHA-512 on message sizes
    of 64 bytes, 1 KB, 64 KB, and 1 MB.

    Return a list of result dicts from benchmark_hash.
    """
    # TODO: iterate over algorithms and sizes, collect results
    pass


def test_exercise_5():
    # Quick sanity check with small data and few iterations
    result = benchmark_hash("sha256", b"x" * 1024, iterations=100)
    assert result is not None, "benchmark_hash returned None"
    assert result["algorithm"] == "sha256"
    assert result["data_size"] == 1024
    assert result["iterations"] == 100
    assert result["total_seconds"] > 0
    assert result["avg_seconds"] > 0
    assert result["throughput_mbps"] > 0

    # Run the full suite with reduced iterations for testing
    suite = run_benchmark_suite()
    assert suite is not None, "run_benchmark_suite returned None"
    algorithms = {"md5", "sha1", "sha256", "sha512"}
    sizes = {64, 1024, 65536, 1048576}
    assert len(suite) == len(algorithms) * len(sizes), (
        f"Expected {len(algorithms) * len(sizes)} results, got {len(suite)}"
    )

    seen = set()
    for r in suite:
        seen.add((r["algorithm"], r["data_size"]))
    assert seen == {(a, s) for a in algorithms for s in sizes}

    print("[PASS] Exercise 5: Hash algorithm benchmarking")

    # Print a summary table
    print("\n  Benchmark results (reduced iterations for test):")
    print(f"  {'Algorithm':<10} {'Size':>10} {'Throughput':>14}")
    print("  " + "-" * 36)
    for r in sorted(suite, key=lambda x: (x["data_size"], x["algorithm"])):
        size_str = _format_size(r["data_size"])
        print(f"  {r['algorithm']:<10} {size_str:>10} "
              f"{r['throughput_mbps']:>10.2f} MB/s")


def _format_size(n: int) -> str:
    if n >= 1048576:
        return f"{n // 1048576} MB"
    if n >= 1024:
        return f"{n // 1024} KB"
    return f"{n} B"


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def _solution_sha256_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _solution_sha512_hash(data: bytes) -> str:
    return hashlib.sha512(data).hexdigest()


def _solution_md5_hash(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


def _solution_compare_hash_outputs(data: bytes) -> dict:
    return {
        "sha256": _solution_sha256_hash(data),
        "sha512": _solution_sha512_hash(data),
        "md5": _solution_md5_hash(data),
    }


def _solution_create_hmac(key: bytes, message: bytes) -> str:
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def _solution_verify_hmac(key: bytes, message: bytes, expected_tag: str) -> bool:
    computed = hmac.new(key, message, hashlib.sha256).hexdigest()
    return hmac.compare_digest(computed, expected_tag)


def _solution_derive_key(
    password: str,
    salt: bytes = None,
    iterations: int = 100_000,
    key_length: int = 32,
) -> tuple:
    if salt is None:
        salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode(),
        salt,
        iterations,
        dklen=key_length,
    )
    return dk.hex(), salt.hex()


def _solution_sign_message(key: bytes, message: str) -> dict:
    timestamp = time.time()
    nonce = secrets.token_hex(16)
    payload = (nonce + str(timestamp) + message).encode()
    tag = hmac.new(key, payload, hashlib.sha256).hexdigest()
    return {
        "message": message,
        "timestamp": timestamp,
        "nonce": nonce,
        "tag": tag,
    }


def _solution_verify_signed_message(
    key: bytes,
    signed_msg: dict,
    max_age_seconds: float = 5.0,
) -> bool:
    age = time.time() - signed_msg["timestamp"]
    if age > max_age_seconds or age < 0:
        return False
    payload = (
        signed_msg["nonce"]
        + str(signed_msg["timestamp"])
        + signed_msg["message"]
    ).encode()
    computed = hmac.new(key, payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(computed, signed_msg["tag"])


def _solution_benchmark_hash(
    algorithm: str, data: bytes, iterations: int = 5000
) -> dict:
    hash_func = getattr(hashlib, algorithm)
    start = time.perf_counter()
    for _ in range(iterations):
        hash_func(data).digest()
    elapsed = time.perf_counter() - start
    avg = elapsed / iterations
    total_bytes = len(data) * iterations
    throughput = (total_bytes / elapsed) / (1024 * 1024) if elapsed > 0 else 0.0
    return {
        "algorithm": algorithm,
        "data_size": len(data),
        "iterations": iterations,
        "total_seconds": elapsed,
        "avg_seconds": avg,
        "throughput_mbps": throughput,
    }


def _solution_run_benchmark_suite() -> list:
    algorithms = ["md5", "sha1", "sha256", "sha512"]
    sizes = [64, 1024, 65536, 1048576]
    results = []
    for algo in algorithms:
        for size in sizes:
            data = os.urandom(size)
            # Use fewer iterations for large messages to keep runtime sane
            iters = max(100, 5000 // max(1, size // 1024))
            results.append(_solution_benchmark_hash(algo, data, iters))
    return results


# ============================================================================
# Main -- run all tests
# ============================================================================

if __name__ == "__main__":
    # Swap in solutions so tests pass out of the box when run as a demo.
    # Students should implement the TODO functions above and remove this block.
    sha256_hash = _solution_sha256_hash
    sha512_hash = _solution_sha512_hash
    md5_hash = _solution_md5_hash
    compare_hash_outputs = _solution_compare_hash_outputs
    create_hmac = _solution_create_hmac
    verify_hmac = _solution_verify_hmac
    derive_key = _solution_derive_key
    sign_message = _solution_sign_message
    verify_signed_message = _solution_verify_signed_message
    benchmark_hash = _solution_benchmark_hash
    run_benchmark_suite = _solution_run_benchmark_suite

    print("=" * 60)
    print("  Day 57: Cryptography Fundamentals")
    print("=" * 60)
    print()

    test_exercise_1()
    test_exercise_2()
    test_exercise_3()
    test_exercise_4()
    test_exercise_5()

    print()
    print("All exercises passed.")
