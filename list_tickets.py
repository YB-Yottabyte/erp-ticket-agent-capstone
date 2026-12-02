"""Browse the support tickets in a generated ERP dataset.

By default this shows what a support analyst would actually see: the tickets,
with no answers. Add --answers to reveal the hidden answer key (fault_log), which
exists only because the faults were planted for evaluation; the agent's tools can
never read it.

Examples:
    python3 list_tickets.py                     # all tickets in data/erp.db
    python3 list_tickets.py 3                   # only the hardest (tier 3) tickets
    python3 list_tickets.py --answers           # include the answer key
    python3 list_tickets.py --ticket TKT-1011 --answers
    python3 list_tickets.py --db outputs/check/datasets/test/case-000.db --answers
"""

import argparse
import sqlite3
import sys
import textwrap
from collections import Counter
from pathlib import Path

from ui.terminal import CAUSES, _Style

TIERS = {
    1: "Tier 1 - one record explains it",
    2: "Tier 2 - two linked records",
    3: "Tier 3 - a failed background job, several records away",
}
FIX = {
    "CUSTOMER_ON_HOLD": "release the customer hold",
    "MISSING_TAX_ID": "add the customer's tax ID",
    "STALE_PRICE_LIST": "reprice the order",
    "INCOMPLETE_DELIVERY_BLOCKS_INVOICE": "complete the delivery",
    "CREDIT_LIMIT_STALE_SYNC": "rerun the credit_sync job",
    "PRICE_SYNC_JOB_FAILED": "rerun the price_sync job",
    "UNKNOWN": "hand to a support analyst",
}


def main():
    parser = argparse.ArgumentParser(description="Browse tickets in a generated ERP dataset.")
    parser.add_argument("tier", nargs="?", type=int, choices=[0, 1, 2, 3],
                        help="show only this difficulty tier (0 = out of scope)")
    parser.add_argument("--db", default="data/erp.db", help="dataset database (default: data/erp.db)")
    parser.add_argument("--ticket", help="show a single ticket, e.g. TKT-1011")
    parser.add_argument("--answers", action="store_true",
                        help="also show the hidden answer key (never visible to the agent)")
    parser.add_argument("--no-color", action="store_true", help="plain text output")
    args = parser.parse_args()

    if not Path(args.db).exists():
        sys.exit(f"{args.db} not found. Build it first:\n"
                 "  python3 -B -m erpsim.build_world --seed 42 --out data/erp.db")

    style = _Style(not args.no_color and sys.stdout.isatty())
    width = 96
    con = sqlite3.connect(Path(args.db).resolve().as_uri() + "?mode=ro", uri=True)
    con.row_factory = sqlite3.Row

    query = ("SELECT t.*, f.tier, f.fault_code, f.causal_path FROM tickets t "
             "JOIN fault_log f ON f.ticket_id = t.id")
    params = []
    conditions = []
    if args.tier is not None:
        conditions.append("f.tier = ?")
        params.append(args.tier)
    if args.ticket:
        conditions.append("t.id = ?")
        params.append(args.ticket)
    if conditions:
        query += " WHERE " + " AND ".join(conditions)
    rows = con.execute(query + " ORDER BY f.tier, t.id", params).fetchall()
    if not rows:
        sys.exit("No matching tickets.")

    print(style(f"{len(rows)} ticket(s) in {args.db}", "bold"))
    if args.answers:
        print(style("Answer key shown. The agent never sees this; it is used only to score answers.", "yellow"))
        counts = Counter(row["fault_code"] for row in rows)
        for code, count in sorted(counts.items(), key=lambda item: -item[1]):
            print(f"  {count:>3}  {CAUSES.get(code, code)}" + style(f"  ({code})", "gray"))
    else:
        print(style("Showing what the analyst sees. Add --answers to reveal the planted cause.", "gray"))

    current_tier = None
    for row in rows:
        if row["tier"] != current_tier:
            current_tier = row["tier"]
            print()
            print(style(TIERS.get(current_tier, "Out of scope (not one of the six causes)"), "bold", "cyan"))
        print()
        reference = row["referenced_doc"] or "none given (agent must find it in the text)"
        print(style(row["id"], "bold") + "  " + row["subject"])
        print(style(f"  from {row['reported_by']} on {row['created_at']} | reference: {reference}", "gray"))
        for line in textwrap.wrap(row["body"], width - 4):
            print(style("  | ", "gray") + line)
        if args.answers:
            code = row["fault_code"]
            print("  " + style("Answer: ", "green", "bold") + CAUSES.get(code, code)
                  + style(f"  ({code})", "gray"))
            print("  " + style("Fix:    ", "green", "bold") + FIX.get(code, "-"))
            chain = row["causal_path"].replace(" -> ", "  ->  ")
            for i, line in enumerate(textwrap.wrap(chain, width - 12)):
                print("  " + style("Proof:  " if i == 0 else "        ", "green", "bold") + style(line, "gray"))


if __name__ == "__main__":
    main()
