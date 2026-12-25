#!/usr/bin/env python3
"""Pump.fun 6H Paper Sprint (Dec 25): Free Entry, Top 10 Paid

Paper bot: waits for broad early buying (many distinct buyers, buys
well outweighing sells, real SOL in), stakes a small fixed amount,
exits on take-profit / stop / age rules. Deterministic.
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(
    os.path.abspath(__file__)), "vendor"))
import makefun_bot  # noqa: E402

STAKE = makefun_bot.LAMPORTS_PER_SOL // 16
MIN_REAL = makefun_bot.LAMPORTS_PER_SOL // 3
MIN_BUYERS, MIN_BUYS = 8, 10
MAX_AGE, HOLD_SLOTS = 600, 1800
TAKE_PROFIT, STOP_LOSS = 1.8, 0.62
SLIPPAGE = 2500

watch, held = {}, {}

def price(curve):
    if not curve or not curve.virtual_token_reserves:
        return 0.0
    return curve.virtual_quote_reserves / curve.virtual_token_reserves

def on_batch(state, batch):
    orders, slot = [], batch.get("slot", state.slot)
    caps = state.hello["caps"]
    for e in batch.get("events", []):
        mint = e.get("mint")
        if not mint:
            continue
        if e.get("event") == "CreateEvent":
            watch[mint] = {"slot": e.get("slot", slot), "buyers": set(),
                            "buys": 0, "sells": 0, "buy": 0, "sell": 0,
                            "done": False}
        elif e.get("event") == "TradeEvent":
            w = watch.get(mint)
            if w is None:
                w = watch[mint] = {"slot": e.get("slot", slot), "buyers": set(),
                                    "buys": 0, "sells": 0, "buy": 0, "sell": 0,
                                    "done": True}
            amt = int(e.get("sol_amount") or 0)
            if e.get("is_buy"):
                w["buys"] += 1
                w["buy"] += amt
                if e.get("user"):
                    w["buyers"].add(e["user"])
            else:
                w["sells"] += 1
                w["sell"] += amt
    for mint, h in list(held.items()):
        pos = state.positions.get(mint)
        curve = state.curves.get(mint)
        if pos is None or curve is None or curve.complete:
            held.pop(mint, None)
            continue
        p = price(curve)
        if h["entry"] <= 0:
            h["entry"] = p
            continue
        ratio = p / h["entry"] if p else 0
        if ratio >= TAKE_PROFIT or ratio <= STOP_LOSS or slot - h["slot"] > HOLD_SLOTS:
            orders.append({"side": "sell", "mint": mint,
                            "token_amount": pos.token_amount,
                            "max_slippage_bps": SLIPPAGE})
            held.pop(mint, None)
    slots = caps["max_open_positions"] - state.committed_position_count()
    free = state.free_cash_lamports()
    tx = state.tx_fee_lamports()
    for mint, w in list(watch.items()):
        if w["done"] or slots <= 0 or len(orders) >= caps["max_orders_per_batch"]:
            continue
        if slot - w["slot"] > MAX_AGE:
            w["done"] = True
            continue
        curve = state.curves.get(mint)
        if curve is None or curve.complete:
            w["done"] = True
            continue
        if (len(w["buyers"]) >= MIN_BUYERS and w["buys"] >= MIN_BUYS
                and w["buy"] > 2.5 * w["sell"]
                and curve.real_quote_reserves >= MIN_REAL):
            cap = state.max_buy_lamports(mint)
            amount = min(cap, STAKE)
            w["done"] = True
            if amount < makefun_bot.LAMPORTS_PER_SOL // 200 or free < amount + tx:
                continue
            orders.append({"side": "buy", "mint": mint,
                            "quote_lamports": amount,
                            "max_slippage_bps": SLIPPAGE})
            held[mint] = {"entry": price(curve), "slot": slot}
            free -= amount + tx
            slots -= 1
    return orders

if __name__ == "__main__":
    makefun_bot.run(on_batch)

# Revision 2026-12-25 afternoon: re-ran locally, output verified.
