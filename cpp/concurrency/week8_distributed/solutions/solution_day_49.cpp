#include <cassert>
#include <cstdio>
#include <functional>
#include <string>
#include <vector>

/*
Solution - Day 49: The Saga Pattern (Orchestration Style)
=========================================================

Reference implementation of run_saga() for exercise_day_49.cpp. This is an
in-process simulation: the "services" are fields of one Ledger struct and the
steps are lambdas. The algorithm is the real orchestration-style saga -- run
forward local transactions in order; on the first failure, compensate the
already-committed steps in strict reverse order.
*/


namespace curriculum {

struct Ledger {
    long cash_available   = 10'000;
    long cash_reserved    = 0;
    long shares_available = 500;
    long shares_reserved  = 0;
    bool order_confirmed  = false;

    bool operator==(const Ledger& o) const {
        return cash_available == o.cash_available &&
               cash_reserved == o.cash_reserved &&
               shares_available == o.shares_available &&
               shares_reserved == o.shares_reserved &&
               order_confirmed == o.order_confirmed;
    }
};

struct Step {
    std::string name;
    std::function<bool()> forward;
    std::function<void()> compensate;
};

inline std::vector<Step> make_trade_saga(Ledger& L, long funds, long units,
                                         bool funds_ok, bool inventory_ok,
                                         bool confirm_ok,
                                         std::vector<std::string>* log = nullptr) {
    return {
        Step{"reserve funds",
             [&L, funds, funds_ok] {
                 if (!funds_ok || L.cash_available < funds) return false;
                 L.cash_available -= funds; L.cash_reserved += funds; return true;
             },
             [&L, funds, log] {
                 L.cash_reserved -= funds; L.cash_available += funds;
                 if (log) log->push_back("reserve funds");
             }},
        Step{"reserve inventory",
             [&L, units, inventory_ok] {
                 if (!inventory_ok || L.shares_available < units) return false;
                 L.shares_available -= units; L.shares_reserved += units; return true;
             },
             [&L, units, log] {
                 L.shares_reserved -= units; L.shares_available += units;
                 if (log) log->push_back("reserve inventory");
             }},
        Step{"confirm order",
             [&L, confirm_ok] {
                 if (!confirm_ok) return false;
                 L.order_confirmed = true; return true;
             },
             [&L, log] {
                 L.order_confirmed = false;
                 if (log) log->push_back("confirm order");
             }},
    };
}

// Correct orchestration-style saga.
inline bool run_saga(std::vector<Step>& steps, Ledger& state) {
    (void)state;  // steps close over the state; nothing extra to touch here.
    for (std::size_t i = 0; i < steps.size(); ++i) {
        if (steps[i].forward()) {
            continue;  // this local transaction committed; go to the next leg.
        }
        // steps[i].forward() failed: it did NOT commit, so it needs no undo.
        // Compensate the committed prefix steps[0..i-1] in reverse order.
        for (std::size_t j = i; j-- > 0;) {
            steps[j].compensate();
        }
        return false;
    }
    return true;  // every leg committed.
}

}  // namespace curriculum


static void tests() {
    using namespace curriculum;

    // 1) Success path: all legs commit; ledger reflects a committed trade.
    {
        Ledger L;
        auto steps = make_trade_saga(L, 2'000, 100, true, true, true);
        bool ok = run_saga(steps, L);
        assert(ok == true);
        assert(L.cash_available == 8'000 && L.cash_reserved == 2'000);
        assert(L.shares_available == 400 && L.shares_reserved == 100);
        assert(L.order_confirmed == true);
    }

    // 2) Rollback path: last leg fails; ledger restored to initial state.
    {
        Ledger L;
        const Ledger before = L;
        std::vector<std::string> comp_log;
        auto steps = make_trade_saga(L, 2'000, 100, true, true, false, &comp_log);
        bool ok = run_saga(steps, L);
        assert(ok == false);
        assert(L == before);
        assert(comp_log.size() == 2);
        assert(comp_log[0] == "reserve inventory");
        assert(comp_log[1] == "reserve funds");
    }

    // 3) Middle failure: only the committed prefix is compensated.
    {
        Ledger L;
        const Ledger before = L;
        std::vector<std::string> comp_log;
        auto steps = make_trade_saga(L, 2'000, 100, true, false, true, &comp_log);
        bool ok = run_saga(steps, L);
        assert(ok == false);
        assert(L == before);
        assert(comp_log.size() == 1);
        assert(comp_log[0] == "reserve funds");
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
