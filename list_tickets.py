import sqlite3
import sys

def print_tier(tier_number, tickets):
    """Print one compact catalog section for a fault-complexity tier."""
    print()
    print(f"TIER {tier_number} - {len(tickets)} ticket(s)")
    print("-" * 72)
    print(f"{'ID':<10} {'Reference':<14} {'Subject':<34} Fault code")
    print("-" * 72)

    for ticket in tickets:
        subject = ticket["subject"]
        if len(subject) > 33:
            subject = subject[:30] + "..."
        print(
            f"{ticket['id']:<10} {ticket['reference']:<14} "
            f"{subject:<34} {ticket['fault_code']}"
        )


def format_ticket_detail(ticket):
    """Return the readable, full detail card for one ticket."""
    return (
        f"{'-' * 72}\n"
        f"Ticket:    {ticket['id']}\n"
        f"Tier:      {ticket['tier']}\n"
        f"Reference: {ticket['reference']}\n"
        f"From:      {ticket['reported_by']}\n"
        f"Created:   {ticket['created_at']}\n"
        f"\n"
        f"Subject\n"
        f"{ticket['subject']}\n"
        f"\n"
        f"Description\n"
        f"{ticket['body']}\n"
        f"\n"
        f"Diagnostic metadata\n"
        f"Fault code:  {ticket['fault_code']}\n"
        f"Causal path: {ticket['causal_path']}\n"
        f"{'-' * 72}"
    )


requested_tier = int(sys.argv[1]) if len(sys.argv) > 1 else None

con = sqlite3.connect("data/erp.db")
con.row_factory = sqlite3.Row

query = """
    SELECT
        t.id,
        t.referenced_doc,
        t.subject,
        t.body,
        t.reported_by,
        t.created_at,
        f.tier,
        f.fault_code,
        f.causal_path
    FROM tickets AS t
    JOIN fault_log AS f ON f.ticket_id = t.id
"""
if requested_tier:
    query += f"WHERE f.tier = {requested_tier}"
query += " ORDER BY f.tier, t.id"

tier_1_tickets = []
tier_2_tickets = []
tier_3_tickets = []
ticket_details = []


rows = con.execute(query).fetchall()
con.close()

for row in rows:
    reference = "Not provided"
    if row["referenced_doc"]:
        reference = row["referenced_doc"]
    ticket = {
        "id": row["id"],
        "tier": row["tier"],
        "reference": reference,
        "subject": row["subject"],
        "body": row["body"],
        "reported_by": row["reported_by"],
        "created_at": row["created_at"],
        "fault_code": row["fault_code"],
        "causal_path": row["causal_path"],
    }

    if ticket["tier"] == 1:
        tier_1_tickets.append(ticket)
    elif ticket["tier"] == 2:
        tier_2_tickets.append(ticket)
    else:
        tier_3_tickets.append(ticket)

    ticket_details.append(format_ticket_detail(ticket))

total_tickets = len(rows)
print(f"ERP Ticket Catalog - {total_tickets} ticket(s)")

print_tier(1, tier_1_tickets)
print_tier(2, tier_2_tickets)
print_tier(3, tier_3_tickets)

print("\nDetailed ticket views")
for detail in ticket_details:
    print(detail)
