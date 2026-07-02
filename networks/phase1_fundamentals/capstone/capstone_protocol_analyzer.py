"""
Phase 1 Capstone: Protocol Analyzer
====================================
A packet decoder that parses Ethernet/IP/TCP/UDP headers from raw bytes,
with hex dump display and Wireshark-style pretty printing.

Covers: struct unpacking, bitwise operations, network byte order,
protocol layering, checksum verification.

HFT relevance: Feed handlers must parse market data from raw UDP frames.
Understanding the full Ethernet -> IP -> TCP/UDP stack at the byte level
is table stakes for network engineering roles at trading firms.

Usage:
    python capstone_protocol_analyzer.py

Dependencies: Python stdlib only (struct, binascii, socket).
"""
import struct
import binascii
import socket

# ---------------------------------------------------------------------------
# Hex Dump
# ---------------------------------------------------------------------------

class HexDumper:
    """Produces a Wireshark-style hex + ASCII dump of raw bytes."""

    @staticmethod
    def dump(data: bytes, bytes_per_line: int = 16) -> str:
        lines = []
        for offset in range(0, len(data), bytes_per_line):
            chunk = data[offset:offset + bytes_per_line]
            hex_part = " ".join(f"{b:02x}" for b in chunk)
            ascii_part = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
            lines.append(f"{offset:08x}  {hex_part:<{bytes_per_line * 3 - 1}}  |{ascii_part}|")
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Ethernet
# ---------------------------------------------------------------------------

ETHERTYPES = {
    0x0800: "IPv4",
    0x0806: "ARP",
    0x86DD: "IPv6",
    0x8100: "802.1Q VLAN",
}

class EthernetParser:
    """Parse a 14-byte Ethernet II frame header."""

    HEADER_LEN = 14

    @staticmethod
    def format_mac(raw: bytes) -> str:
        return ":".join(f"{b:02x}" for b in raw)

    def parse(self, data: bytes) -> dict:
        if len(data) < self.HEADER_LEN:
            raise ValueError(f"Ethernet header requires {self.HEADER_LEN} bytes, got {len(data)}")
        dst, src, etype = struct.unpack("!6s6sH", data[:self.HEADER_LEN])
        return {
            "dst_mac": self.format_mac(dst),
            "src_mac": self.format_mac(src),
            "ethertype": etype,
            "ethertype_name": ETHERTYPES.get(etype, f"0x{etype:04x}"),
            "header_len": self.HEADER_LEN,
        }


# ---------------------------------------------------------------------------
# IPv4
# ---------------------------------------------------------------------------

IP_PROTOCOLS = {
    1: "ICMP",
    6: "TCP",
    17: "UDP",
}

class IPv4Parser:
    """Parse a 20+ byte IPv4 header (handles variable IHL)."""

    MIN_HEADER_LEN = 20

    @staticmethod
    def compute_checksum(header_bytes: bytes) -> int:
        """One's complement checksum per RFC 791."""
        if len(header_bytes) % 2:
            header_bytes += b"\x00"
        total = 0
        for i in range(0, len(header_bytes), 2):
            total += struct.unpack("!H", header_bytes[i:i + 2])[0]
        while total >> 16:
            total = (total & 0xFFFF) + (total >> 16)
        return (~total) & 0xFFFF

    def parse(self, data: bytes) -> dict:
        if len(data) < self.MIN_HEADER_LEN:
            raise ValueError(f"IPv4 header requires >= {self.MIN_HEADER_LEN} bytes, got {len(data)}")

        ver_ihl, dscp_ecn, total_len, ident, flags_frag, ttl, proto, checksum = \
            struct.unpack("!BBHHHBBH", data[:12])
        src_ip, dst_ip = struct.unpack("!4s4s", data[12:20])

        version = (ver_ihl >> 4) & 0x0F
        ihl = ver_ihl & 0x0F
        header_len = ihl * 4
        dscp = (dscp_ecn >> 2) & 0x3F
        ecn = dscp_ecn & 0x03
        flags = (flags_frag >> 13) & 0x07
        fragment_offset = flags_frag & 0x1FFF

        # Verify checksum: zero the checksum field and recompute.
        hdr_copy = bytearray(data[:header_len])
        hdr_copy[10:12] = b"\x00\x00"
        computed = self.compute_checksum(bytes(hdr_copy))
        checksum_valid = (computed == checksum)

        return {
            "version": version,
            "ihl": ihl,
            "header_len": header_len,
            "dscp": dscp,
            "ecn": ecn,
            "total_len": total_len,
            "identification": ident,
            "flags": flags,
            "flag_df": bool(flags & 0x02),
            "flag_mf": bool(flags & 0x01),
            "fragment_offset": fragment_offset,
            "ttl": ttl,
            "protocol": proto,
            "protocol_name": IP_PROTOCOLS.get(proto, str(proto)),
            "checksum": checksum,
            "checksum_valid": checksum_valid,
            "src_ip": socket.inet_ntoa(src_ip),
            "dst_ip": socket.inet_ntoa(dst_ip),
        }


# ---------------------------------------------------------------------------
# TCP
# ---------------------------------------------------------------------------

TCP_FLAG_NAMES = ["FIN", "SYN", "RST", "PSH", "ACK", "URG", "ECE", "CWR"]

class TCPParser:
    """Parse a 20+ byte TCP segment header."""

    MIN_HEADER_LEN = 20

    def parse(self, data: bytes) -> dict:
        if len(data) < self.MIN_HEADER_LEN:
            raise ValueError(f"TCP header requires >= {self.MIN_HEADER_LEN} bytes, got {len(data)}")

        src_port, dst_port, seq, ack, offset_flags, window, checksum, urg = \
            struct.unpack("!HHIIHHHH", data[:self.MIN_HEADER_LEN])

        data_offset = (offset_flags >> 12) & 0x0F
        header_len = data_offset * 4
        flags_raw = offset_flags & 0x00FF

        active_flags = [name for i, name in enumerate(TCP_FLAG_NAMES) if flags_raw & (1 << i)]

        return {
            "src_port": src_port,
            "dst_port": dst_port,
            "seq_num": seq,
            "ack_num": ack,
            "data_offset": data_offset,
            "header_len": header_len,
            "flags_raw": flags_raw,
            "flags": active_flags,
            "window": window,
            "checksum": checksum,
            "urgent_ptr": urg,
        }


# ---------------------------------------------------------------------------
# UDP
# ---------------------------------------------------------------------------

class UDPParser:
    """Parse an 8-byte UDP datagram header."""

    HEADER_LEN = 8

    def parse(self, data: bytes) -> dict:
        if len(data) < self.HEADER_LEN:
            raise ValueError(f"UDP header requires {self.HEADER_LEN} bytes, got {len(data)}")

        src_port, dst_port, length, checksum = struct.unpack("!HHHH", data[:self.HEADER_LEN])
        return {
            "src_port": src_port,
            "dst_port": dst_port,
            "length": length,
            "checksum": checksum,
            "header_len": self.HEADER_LEN,
        }


# ---------------------------------------------------------------------------
# Protocol Analyzer
# ---------------------------------------------------------------------------

class ProtocolAnalyzer:
    """Chains Ethernet -> IP -> TCP/UDP parsers and pretty-prints results."""

    def __init__(self):
        self.ethernet = EthernetParser()
        self.ipv4 = IPv4Parser()
        self.tcp = TCPParser()
        self.udp = UDPParser()
        self.dumper = HexDumper()

    def _section(self, title: str) -> str:
        return f"\n--- {title} " + "-" * (54 - len(title))

    def _field(self, name: str, value, width: int = 24) -> str:
        return f"  {name:<{width}} {value}"

    def analyze(self, frame: bytes) -> None:
        print(self._section("Ethernet II"))
        eth = self.ethernet.parse(frame)
        print(self._field("Destination MAC:", eth["dst_mac"]))
        print(self._field("Source MAC:", eth["src_mac"]))
        print(self._field("EtherType:", f"0x{eth['ethertype']:04x} ({eth['ethertype_name']})"))

        offset = eth["header_len"]

        if eth["ethertype"] != 0x0800:
            print(f"\n  [Unsupported EtherType -- stopping here]")
            return

        print(self._section("IPv4"))
        ip = self.ipv4.parse(frame[offset:])
        print(self._field("Version:", ip["version"]))
        print(self._field("IHL:", f"{ip['ihl']} ({ip['header_len']} bytes)"))
        print(self._field("DSCP:", ip["dscp"]))
        print(self._field("ECN:", ip["ecn"]))
        print(self._field("Total Length:", f"{ip['total_len']} bytes"))
        print(self._field("Identification:", f"0x{ip['identification']:04x}"))
        df = "Set" if ip["flag_df"] else "Not set"
        mf = "Set" if ip["flag_mf"] else "Not set"
        print(self._field("Flags:", f"DF={df}, MF={mf}"))
        print(self._field("Fragment Offset:", ip["fragment_offset"]))
        print(self._field("TTL:", ip["ttl"]))
        print(self._field("Protocol:", f"{ip['protocol']} ({ip['protocol_name']})"))
        cksum_status = "OK" if ip["checksum_valid"] else "INVALID"
        print(self._field("Header Checksum:", f"0x{ip['checksum']:04x} [{cksum_status}]"))
        print(self._field("Source IP:", ip["src_ip"]))
        print(self._field("Destination IP:", ip["dst_ip"]))

        offset += ip["header_len"]
        transport_data = frame[offset:]

        if ip["protocol"] == 6:
            print(self._section("TCP"))
            tcp = self.tcp.parse(transport_data)
            print(self._field("Source Port:", tcp["src_port"]))
            print(self._field("Destination Port:", tcp["dst_port"]))
            print(self._field("Sequence Number:", tcp["seq_num"]))
            print(self._field("Acknowledgment Number:", tcp["ack_num"]))
            print(self._field("Data Offset:", f"{tcp['data_offset']} ({tcp['header_len']} bytes)"))
            print(self._field("Flags:", ", ".join(tcp["flags"]) if tcp["flags"] else "None"))
            print(self._field("Window Size:", tcp["window"]))
            print(self._field("Checksum:", f"0x{tcp['checksum']:04x}"))
            print(self._field("Urgent Pointer:", tcp["urgent_ptr"]))
            payload_offset = offset + tcp["header_len"]
            payload = frame[payload_offset:]
        elif ip["protocol"] == 17:
            print(self._section("UDP"))
            udp = self.udp.parse(transport_data)
            print(self._field("Source Port:", udp["src_port"]))
            print(self._field("Destination Port:", udp["dst_port"]))
            print(self._field("Length:", f"{udp['length']} bytes"))
            print(self._field("Checksum:", f"0x{udp['checksum']:04x}"))
            payload_offset = offset + udp["header_len"]
            payload = frame[payload_offset:]
        else:
            print(f"\n  [Unsupported IP protocol {ip['protocol']} -- stopping here]")
            return

        if payload:
            print(self._section("Payload"))
            print(self._field("Length:", f"{len(payload)} bytes"))
            print()
            print(self.dumper.dump(payload))

        print()


# ---------------------------------------------------------------------------
# Sample Packet Constructors
# ---------------------------------------------------------------------------

def create_sample_tcp_packet() -> bytes:
    """Build a sample Ethernet/IP/TCP packet with a small payload.

    Simulates a SYN-ACK from 10.0.0.1:443 -> 192.168.1.100:54321.
    """
    payload = b"HFT-HEARTBEAT"

    # -- Ethernet --
    dst_mac = binascii.unhexlify("ffffffffffff")
    src_mac = binascii.unhexlify("001122334455")
    eth = struct.pack("!6s6sH", dst_mac, src_mac, 0x0800)

    # -- IPv4 --
    ip_header_len = 20
    tcp_header_len = 20
    total_len = ip_header_len + tcp_header_len + len(payload)
    ver_ihl = (4 << 4) | 5
    dscp_ecn = 0
    ident = 0xABCD
    flags_frag = (0x02 << 13)  # DF set
    ttl = 64
    proto = 6  # TCP

    ip_no_cksum = struct.pack("!BBHHHBBH4s4s",
        ver_ihl, dscp_ecn, total_len, ident, flags_frag,
        ttl, proto, 0,
        socket.inet_aton("10.0.0.1"),
        socket.inet_aton("192.168.1.100"),
    )
    checksum = IPv4Parser.compute_checksum(ip_no_cksum)
    ip_header = struct.pack("!BBHHHBBH4s4s",
        ver_ihl, dscp_ecn, total_len, ident, flags_frag,
        ttl, proto, checksum,
        socket.inet_aton("10.0.0.1"),
        socket.inet_aton("192.168.1.100"),
    )

    # -- TCP (SYN+ACK) --
    src_port = 443
    dst_port = 54321
    seq_num = 1000
    ack_num = 5001
    data_offset = 5
    flags = 0x12  # SYN + ACK
    window = 65535
    tcp_header = struct.pack("!HHIIHHHH",
        src_port, dst_port, seq_num, ack_num,
        (data_offset << 12) | flags,
        window, 0, 0,
    )

    return eth + ip_header + tcp_header + payload


def create_sample_udp_packet() -> bytes:
    """Build a sample Ethernet/IP/UDP packet with market-data-like payload.

    Simulates multicast market data on 239.1.1.1:14310 from 10.0.0.50:9000.
    """
    payload = b"SEQ=000042|SYM=AAPL|BID=189.52|ASK=189.53|TS=1719500000000"

    # -- Ethernet --
    dst_mac = binascii.unhexlify("01005e010101")  # multicast MAC
    src_mac = binascii.unhexlify("aabbccddeeff")
    eth = struct.pack("!6s6sH", dst_mac, src_mac, 0x0800)

    # -- IPv4 --
    ip_header_len = 20
    udp_header_len = 8
    total_len = ip_header_len + udp_header_len + len(payload)
    ver_ihl = (4 << 4) | 5
    dscp_ecn = 0b10111000  # DSCP=46 (EF), ECN=0 -- expedited forwarding
    ident = 0x0001
    flags_frag = 0
    ttl = 5  # low TTL typical for multicast
    proto = 17  # UDP

    ip_no_cksum = struct.pack("!BBHHHBBH4s4s",
        ver_ihl, dscp_ecn, total_len, ident, flags_frag,
        ttl, proto, 0,
        socket.inet_aton("10.0.0.50"),
        socket.inet_aton("239.1.1.1"),
    )
    checksum = IPv4Parser.compute_checksum(ip_no_cksum)
    ip_header = struct.pack("!BBHHHBBH4s4s",
        ver_ihl, dscp_ecn, total_len, ident, flags_frag,
        ttl, proto, checksum,
        socket.inet_aton("10.0.0.50"),
        socket.inet_aton("239.1.1.1"),
    )

    # -- UDP --
    udp_len = udp_header_len + len(payload)
    udp_header = struct.pack("!HHHH", 9000, 14310, udp_len, 0)

    return eth + ip_header + udp_header + payload


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("=" * 60)
    print("  PHASE 1 CAPSTONE: PROTOCOL ANALYZER")
    print("=" * 60)

    analyzer = ProtocolAnalyzer()

    # -- TCP packet --
    print("\n[1] TCP Packet (SYN-ACK, simulated TLS handshake reply)")
    print("=" * 60)
    tcp_packet = create_sample_tcp_packet()
    analyzer.analyze(tcp_packet)

    # -- UDP packet --
    print("[2] UDP Packet (Multicast market data feed)")
    print("=" * 60)
    udp_packet = create_sample_udp_packet()
    analyzer.analyze(udp_packet)

    # -- Full hex dumps --
    print("=" * 60)
    print("  FULL HEX DUMPS")
    print("=" * 60)

    dumper = HexDumper()

    print("\nTCP Packet ({} bytes):".format(len(tcp_packet)))
    print(dumper.dump(tcp_packet))

    print("\nUDP Packet ({} bytes):".format(len(udp_packet)))
    print(dumper.dump(udp_packet))
