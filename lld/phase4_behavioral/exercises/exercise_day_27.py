"""
Module 4.4: Template Method Pattern
Exercises & Solutions
"""

# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: What does the Template Method pattern define?
# A) A template for creating objects
# B) The skeleton of an algorithm, deferring some steps to subclasses
# C) A template string
# D) A factory method

# Q2: Which steps are overridden by subclasses?
# A) All steps
# B) Only the "hook" or abstract steps
# C) None
# D) The template method itself

# Q3: What's the Python alternative to class-based Template Method?
# A) Only metaclasses
# B) Higher-order functions or context managers
# C) Only decorators
# D) Only generators

# ============================================================================
# QUIZ ANSWERS
# ============================================================================
# Q1: B — Template Method defines algorithm skeleton
# Q2: B — Subclasses override specific steps
# Q3: B — Functions and context managers can replace it


# ============================================================================
# EXERCISE 1: Data Mining Framework
# ============================================================================
# Task: Build a data mining framework where:
#   - Base class DataMiner defines: mine(path) → open, extract, parse, analyze, report
#   - Subclasses implement: extract(), parse(), analyze()
#   - CSVMiner, JSONMiner, DatabaseMiner
#   - open and report are common (template method handles these)

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 1
# ============================================================================
from abc import ABC, abstractmethod


class DataMiner(ABC):
    def mine(self, source):
        raw_data = self.extract(source)
        parsed = self.parse(raw_data)
        analysis = self.analyze(parsed)
        self.report(analysis)
        return analysis

    @abstractmethod
    def extract(self, source):
        pass

    @abstractmethod
    def parse(self, raw_data):
        pass

    def analyze(self, data):
        return {
            "count": len(data),
            "summary": f"Analyzed {len(data)} records",
        }

    def report(self, analysis):
        print(f"[Report] {analysis['summary']}")


class CSVMiner(DataMiner):
    def extract(self, source):
        print(f"[CSV] Reading from {source}")
        return "name,age\nAlice,30\nBob,25\nCharlie,35"

    def parse(self, raw_data):
        lines = raw_data.strip().split("\n")
        headers = lines[0].split(",")
        return [dict(zip(headers, line.split(","))) for line in lines[1:]]


class JSONMiner(DataMiner):
    def extract(self, source):
        print(f"[JSON] Reading from {source}")
        return '[{"name": "Alice", "age": 30}, {"name": "Bob", "age": 25}]'

    def parse(self, raw_data):
        import json
        return json.loads(raw_data)


class DatabaseMiner(DataMiner):
    def extract(self, source):
        print(f"[DB] Querying {source}")
        return [("Alice", 30), ("Bob", 25), ("Charlie", 35)]

    def parse(self, raw_data):
        return [{"name": name, "age": age} for name, age in raw_data]

    def analyze(self, data):
        base = super().analyze(data)
        ages = [d["age"] for d in data]
        base["avg_age"] = sum(ages) / len(ages)
        base["summary"] += f", avg age: {base['avg_age']:.1f}"
        return base


# ============================================================================
# EXERCISE 2: Template Method with Functions (Pythonic)
# ============================================================================
# Task: Implement the same data mining concept using higher-order functions
#   instead of class inheritance.

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 2
# ============================================================================

def data_mining_pipeline(source, extractor, parser, analyzer=None, reporter=None):
    raw = extractor(source)
    parsed = parser(raw)

    if analyzer:
        analysis = analyzer(parsed)
    else:
        analysis = {"count": len(parsed), "summary": f"Processed {len(parsed)} records"}

    if reporter:
        reporter(analysis)
    else:
        print(f"[Report] {analysis['summary']}")

    return analysis


def csv_extractor(source):
    print(f"[CSV-fn] Extracting from {source}")
    return "name,age\nAlice,30\nBob,25"


def csv_parser(raw):
    lines = raw.strip().split("\n")
    headers = lines[0].split(",")
    return [dict(zip(headers, line.split(","))) for line in lines[1:]]


def _verify():
    # Template method fixes the skeleton; subclasses supply extract/parse
    csv_result = CSVMiner().mine("x")
    assert csv_result["count"] == 3  # Alice, Bob, Charlie
    assert csv_result["summary"] == "Analyzed 3 records"
    assert "avg_age" not in csv_result  # base analyze() has no avg_age

    json_result = JSONMiner().mine("x")
    assert json_result["count"] == 2  # Alice, Bob

    # DatabaseMiner overrides the analyze() hook -> extra avg_age field
    db_result = DatabaseMiner().mine("x")
    assert db_result["count"] == 3
    assert abs(db_result["avg_age"] - 30.0) < 1e-9  # (30+25+35)/3
    assert "avg age: 30.0" in db_result["summary"]

    # Functional pipeline mirrors the class-based extract/parse steps
    fn_result = data_mining_pipeline("x", csv_extractor, csv_parser)
    assert fn_result["count"] == 2  # csv_extractor yields Alice, Bob

    # Custom analyzer/reporter hooks are honored
    seen = {}
    out = data_mining_pipeline(
        "x", csv_extractor, csv_parser,
        analyzer=lambda parsed: {"count": len(parsed), "summary": "custom"},
        reporter=lambda a: seen.update(a),
    )
    assert out["summary"] == "custom"
    assert seen["summary"] == "custom"


if __name__ == "__main__":
    print("=== Exercise 1: Data Mining Framework ===")
    for miner in [CSVMiner(), JSONMiner(), DatabaseMiner()]:
        print(f"\n{miner.__class__.__name__}:")
        result = miner.mine("data_source")
        print(f"  Result: {result}")

    print("\n=== Exercise 2: Functional Template Method ===")
    result = data_mining_pipeline("data.csv", csv_extractor, csv_parser)
    print(f"  Result: {result}")

    _verify()
    print("[OK] exercise_day_27.py verification passed")
