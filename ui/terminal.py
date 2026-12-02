"""Readable terminal output for one ERP ticket investigation.

The layout follows the agent's workflow: ticket -> each read-only lookup and what
it found -> bottom line -> verified diagnosis or escalation -> run statistics ->
optional answer-key evaluation.

Everything is written for someone who has never seen this ERP: database fields and
codes are translated into plain English by fixed rules applied to the retrieved
values (never by the model), and the raw field/value is still shown in gray so the
output can be checked against the database and the JSON audit record.

Colors and Unicode are used only on an interactive terminal that supports them;
redirected output stays plain ASCII text.
"""

import json
import os
import re
import shutil
import sys
import textwrap
import threading
import time


class _Style:
    """ANSI styles that collapse to plain text when color is disabled."""

    CODES = {
        "bold": "1",
        "dim": "2",
        "red": "31",
        "green": "32",
        "yellow": "33",
        "blue": "34",
        "magenta": "35",
        "cyan": "36",
        "gray": "90",
        "on_green": "42;30",
        "on_yellow": "43;30",
        "on_red": "41;97",
    }

    def __init__(self, enabled):
        self.enabled = enabled

    def __call__(self, text, *names):
        if not self.enabled or not names:
            return text
        codes = ";".join(self.CODES[name] for name in names)
        return f"\033[{codes}m{text}\033[0m"


# ------------------------------------------------------------ plain English

CAUSES = {
    "CUSTOMER_ON_HOLD": "Customer account is on hold",
    "MISSING_TAX_ID": "Customer tax ID is missing",
    "STALE_PRICE_LIST": "Order uses an expired price list",
    "INCOMPLETE_DELIVERY_BLOCKS_INVOICE": "Delivery is incomplete",
    "CREDIT_LIMIT_STALE_SYNC": "Credit usage was not updated after payments",
    "PRICE_SYNC_JOB_FAILED": "Price update job failed",
    "UNKNOWN": "Outside the six problems the agent can diagnose",
}

# Completes the sentence "The transaction is blocked because ...".
CAUSE_SENTENCES = {
    "CUSTOMER_ON_HOLD": "the customer's account is on hold",
    "MISSING_TAX_ID": "the customer has no tax ID on file, so the invoice cannot be posted",
    "STALE_PRICE_LIST": "the order was priced from a price list that had already expired",
    "INCOMPLETE_DELIVERY_BLOCKS_INVOICE": "only part of the order has shipped, so it cannot be invoiced yet",
    "CREDIT_LIMIT_STALE_SYNC": (
        "the customer's recent payments were never counted (the credit_sync background "
        "job keeps failing), so their credit looks used up"
    ),
    "PRICE_SYNC_JOB_FAILED": "the price_sync background job keeps failing, so prices were never refreshed",
}

ACTIONS = {
    "RELEASE_HOLD": "Review and release the customer hold",
    "UPDATE_FIELD": "Add the missing customer information",
    "REPRICE_ORDER": "Reprice the order with a valid price list",
    "COMPLETE_DELIVERY": "Complete the delivery",
    "RERUN_JOB": "Review and rerun the background job",
    "ESCALATE": "Ask a support analyst to investigate",
}

TOOLS = {
    "find_document": "Find related documents",
    "get_invoice": "Read invoice",
    "get_sales_order": "Read sales order",
    "get_customer": "Check customer",
    "get_delivery": "Check delivery",
    "get_payments": "Check payments",
    "get_price_list": "Check price list",
    "get_job_runs": "Check background jobs",
}

# Fixed description of what each lookup can answer (not the model's reasoning).
PURPOSES = {
    "find_document": "find the documents this ticket refers to",
    "get_invoice": "is the invoice blocked, and why?",
    "get_sales_order": "is the order blocked, and which price list did it use?",
    "get_customer": "is the account on hold? tax ID on file? how much credit is used?",
    "get_delivery": "has everything that was ordered actually shipped?",
    "get_payments": "were the customer's recent payments counted toward their credit?",
    "get_price_list": "was the order's price list still valid?",
    "get_job_runs": "has this background job been running successfully?",
}

ENTITIES = {
    "invoice": "Invoice",
    "sales_order": "Sales order",
    "salesorder": "Sales order",
    "order": "Sales order",
    "customer": "Customer",
    "payment": "Payment",
    "job_run": "Job run",
    "jobrun": "Job run",
    "job": "Job run",
    "price_list": "Price list",
    "pricelist": "Price list",
    "delivery": "Delivery",
}

FIELDS = {
    "blocked_reason": "Blocked because",
    "block_reason": "Blocked because",
    "on_hold": "Account on hold",
    "hold_reason": "Hold reason",
    "tax_id": "Tax ID",
    "credit_used": "Credit used",
    "credit_limit": "Credit limit",
    "applied_to_limit": "Counted toward credit",
    "status": "Status",
    "valid_from": "Valid from",
    "valid_to": "Valid until",
    "price_list_id": "Price list used",
    "ordered_qty": "Quantity ordered",
    "shipped_qty": "Quantity shipped",
    "order_date": "Order date",
    "started_at": "Ran on",
    "error": "Error message",
    "amount": "Amount",
    "received_at": "Received on",
    "customer_id": "Customer",
    "so_id": "Sales order",
}

CODES = {
    "CREDIT_CHECK_FAILED": "failed the credit check",
    "POSTING_VALIDATION_FAILED": "failed posting checks",
    "PRICING_CHECK_FAILED": "failed the pricing check",
    "DELIVERY_CHECK_FAILED": "failed the delivery check",
    "APPROVAL_CHECK_FAILED": "failed the approval check",
    "EXPORT_LICENSE_REQUIRED": "needs an export license",
    "DUPLICATE_DOCUMENT_REVIEW": "under duplicate-document review",
    "BANK_CONFIRMATION_PENDING": "waiting for bank confirmation",
    "BLOCKED": "blocked",
    "FAILED": "failed",
    "SUCCESS": "succeeded",
    "PARTIAL": "partially shipped",
    "DELIVERED": "delivered",
    "SENT": "sent",
    "DRAFT": "draft",
    "COMPLETED": "completed",
    "POSTED": "posted",
}

STOPS = {
    "final_model_response": "the AI had enough evidence and gave its answer",
    "tool_budget_exhausted": "all lookups were used; the AI then answered from what it had",
    "provider_error": "the AI service did not respond; try again later",
    "invalid_tool_protocol": "the AI sent a request in the wrong format",
    "invalid_model_response": "the AI's reply could not be used",
    "malformed_tool_call": "the AI sent a malformed lookup request",
    "repeated_unproductive_tool_call": "the AI repeated the same lookup without progress",
    "ambiguous_or_missing_ticket_reference": "the ticket needs exactly one invoice or order number",
    "invalid_ticket": "the ticket is missing required information",
}

STATUS = {
    "ok": ("found", "green"),
    "not_found": ("nothing found", "yellow"),
    "invalid_input": ("invalid request", "red"),
    "database_error": ("database error", "red"),
    "tool_error": ("tool error", "red"),
}


def _number(value):
    """25000.0 -> '25,000'; 60.0 -> '60'; anything else unchanged."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    return f"{number:,.0f}" if number == int(number) else f"{number:,.2f}"


def plain_code(value):
    """'CREDIT_CHECK_FAILED' -> 'failed the credit check'."""
    text = str(value)
    if text in CODES:
        return CODES[text]
    if re.fullmatch(r"[A-Z]+(_[A-Z]+)+", text):
        return text.replace("_", " ").lower()
    return text


def plain_value(field, value):
    """Translate one database value into words a newcomer can read."""
    text = "" if value is None else str(value).strip()
    if field in {"on_hold", "applied_to_limit"}:
        return {"0": "No", "1": "Yes", "0.0": "No", "1.0": "Yes"}.get(text, text)
    if field == "tax_id":
        return "Missing" if text.lower() in {"", "null", "none"} else text
    if field in {"credit_used", "credit_limit", "ordered_qty", "shipped_qty", "amount"}:
        return _number(text)
    if text.lower() in {"null", "none", ""}:
        return "None"
    if field in {"blocked_reason", "block_reason", "status"}:
        return plain_code(text).capitalize()
    return text


def plain_entity(entity):
    key = re.sub(r"[^a-z_]", "", str(entity).lower())
    return ENTITIES.get(key, str(entity).replace("_", " ").capitalize())


class AgentTerminal:
    # Kept as class attributes for callers that read them.
    CAUSES = CAUSES
    TOOLS = TOOLS
    ACTIONS = ACTIONS
    STOPS = STOPS

    LABEL = 16  # width of the left-hand label column

    def __init__(self, stream=None, color=True):
        self.stream = stream or sys.stdout
        interactive = hasattr(self.stream, "isatty") and self.stream.isatty()
        self.color = color and interactive and "NO_COLOR" not in os.environ
        self.style = _Style(self.color)
        encoding = (getattr(self.stream, "encoding", None) or "").lower()
        self.unicode = self.color and "utf" in encoding
        self.width = max(60, min(100, shutil.get_terminal_size((100, 24)).columns))
        self.glyph = (
            {"ok": "✓", "bad": "✗", "warn": "!", "arrow": "→", "dot": "·",
             "bar": "█", "empty": "░", "rule": "─", "quote": "│", "why": "↳"}
            if self.unicode
            else {"ok": "+", "bad": "x", "warn": "!", "arrow": "->", "dot": "|",
                  "bar": "#", "empty": ".", "rule": "-", "quote": "|", "why": ">"}
        )
        self._spinner = None
        self._lock = threading.Lock()
        self._steps = 0

    # ---------------------------------------------------------------- basics

    @staticmethod
    def clean(value):
        """Remove terminal controls from model and ticket text before display."""
        text = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", str(value))
        return " ".join(re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", text).split())

    def _print(self, text=""):
        self._stop_spinner()
        print(text, file=self.stream, flush=True)

    def line(self, text="", color=None):
        """Print wrapped plain text (kept for callers that use the old API)."""
        names = {"32": "green", "33": "yellow", "36": "cyan", "90": "gray"}
        for part in textwrap.wrap(self.clean(text), self.width) or [""]:
            self._print(self.style(part, names[color]) if color in names else part)

    def _wrap(self, text, indent, first="", color=None):
        """Wrap text under a label column; style is applied per wrapped line."""
        body = textwrap.wrap(self.clean(text), max(20, self.width - indent)) or [""]
        lines = [first + self.style(body[0], color) if color else first + body[0]]
        lines += [" " * indent + (self.style(part, color) if color else part) for part in body[1:]]
        for item in lines:
            self._print(item)

    def _rule(self, label="", color="gray"):
        rule = self.glyph["rule"]
        if not label:
            self._print(self.style(rule * self.width, color))
            return
        text = f"{rule * 2} {label} "
        self._print(self.style(text + rule * max(0, self.width - len(text)), color))

    def _section(self, label, hint=""):
        self._print()
        self._print(
            self.style(label, "bold", "cyan")
            + (f"  {self.style(hint, 'gray')}" if hint else "")
        )

    def _badge(self, text, background):
        if self.color:
            return self.style(f" {text} ", background, "bold")
        return f"[{text}]"

    def _label(self, text):
        return self.style(f"{text:<{self.LABEL}}", "bold")

    def _hot(self, text):
        """Highlight the facts that usually explain a blocked transaction."""
        return self.style(str(text), "yellow", "bold")

    # --------------------------------------------------------------- spinner

    def _start_spinner(self, label):
        if not self.color:
            return
        self._stop_spinner()
        stop = threading.Event()
        frames = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏" if self.unicode else "|/-\\"
        started = time.monotonic()

        def spin():
            index = 0
            while not stop.wait(0.12):
                elapsed = time.monotonic() - started
                frame = frames[index % len(frames)]
                with self._lock:
                    self.stream.write(
                        "\r\033[K      "
                        + self.style(f"{frame} {label} {self.glyph['dot']} {elapsed:3.0f}s", "gray")
                    )
                    self.stream.flush()
                index += 1

        thread = threading.Thread(target=spin, daemon=True)
        self._spinner = (stop, thread)
        thread.start()

    def _stop_spinner(self):
        if self._spinner is None:
            return
        stop, thread = self._spinner
        self._spinner = None
        stop.set()
        thread.join()
        with self._lock:
            self.stream.write("\r\033[K")
            self.stream.flush()

    # ----------------------------------------------------------------- header

    def header(self, ticket, provider, model, budget):
        """Show the run configuration and the ticket exactly as the agent sees it."""
        self._steps = 0
        self._print()
        title = "ERP TICKET AGENT"
        config = f"{str(provider).title()} {self.glyph['dot']} {model}"
        gap = max(2, self.width - len(title) - len(config))
        self._rule(color="blue")
        self._print(self.style(title, "bold") + " " * gap + self.style(config, "cyan"))
        self._print(
            self.style(
                "Finds out why an order or invoice is stuck by reading the ERP database, "
                "then proves it.",
                "gray",
            )
        )
        self._print(
            self.style(
                f"Read-only {self.glyph['dot']} at most {budget} database lookups "
                f"{self.glyph['dot']} suggests a fix but never changes ERP data",
                "gray",
            )
        )
        self._rule(color="blue")

        self._section("TICKET", "what the support analyst reported")
        meta = [ticket.get("id", "")]
        for key in ("reported_by", "created_at", "referenced_doc"):
            if ticket.get(key):
                meta.append(str(ticket[key]))
        self._print(self.style(f" {self.glyph['dot']} ".join(self.clean(m) for m in meta), "gray"))
        self._print(self.style(self.clean(ticket.get("subject", "")), "bold"))
        quote = self.style(self.glyph["quote"], "gray") + " "
        body = textwrap.wrap(self.clean(ticket.get("body", "")), self.width - 4) or [""]
        for part in body[:6]:
            self._print(quote + part)
        if len(body) > 6:
            self._print(quote + "...")

        self._section(
            "INVESTIGATION",
            "each step is one read-only lookup; the AI picks the next one from what it has found",
        )
        self._start_spinner("AI is choosing the first lookup")

    # ---------------------------------------------------------------- lookups

    def _reference(self, record):
        args = record.get("arguments")
        try:
            args = json.loads(args) if isinstance(args, str) else args
        except ValueError:
            return ""
        if not isinstance(args, dict):
            return ""
        parts = []
        for value in args.values():
            if isinstance(value, str):
                parts.append(value)
            elif isinstance(value, dict) and {"start_date", "end_date"} <= set(value):
                parts.append(f"{value['start_date']} to {value['end_date']}")
        return " ".join(self.clean(part) for part in parts)

    def _facts(self, tool, observation):
        """Summarise what a lookup returned, in plain English."""
        status = observation.get("status")
        if status != "ok":
            history = observation.get("history") or {}
            message = observation.get("message", "")
            if tool == "get_job_runs":
                message = "No runs of this job in that date range"
            last = history.get("last_success_on_or_before_end_date")
            if last:
                message += f"; it last succeeded on {last.get('started_at')}"
            elif history.get("earliest_recorded_run"):
                message += f"; job history only starts on {history['earliest_recorded_run']}"
            return [message] if message else []

        facts = []
        if tool == "get_invoice":
            row = observation.get("invoice", {})
            if row.get("status") == "BLOCKED":
                reason = plain_code(row.get("blocked_reason") or "no reason recorded")
                facts.append(self._hot(f"Invoice is BLOCKED: {reason}"))
            else:
                facts.append(f"Invoice is {plain_code(row.get('status'))}")
            facts.append(f"customer {row.get('customer_id')}, sales order {row.get('so_id')}")
        elif tool == "get_sales_order":
            row = observation.get("order", {})
            if row.get("status") == "BLOCKED":
                reason = plain_code(row.get("block_reason") or "no reason recorded")
                facts.append(self._hot(f"Order is BLOCKED: {reason}"))
            else:
                facts.append(f"Order is {plain_code(row.get('status'))}")
            facts.append(f"priced from list {row.get('price_list_id')}, ordered {row.get('order_date')}")
        elif tool == "get_customer":
            row = observation.get("customer", {})
            if row.get("on_hold"):
                reason = f" ({row['hold_reason']})" if row.get("hold_reason") else ""
                facts.append(self._hot(f"Account is ON HOLD{reason}"))
            else:
                facts.append("Account not on hold")
            facts.append("Tax ID on file" if row.get("tax_id") else self._hot("Tax ID MISSING"))
            used, limit = row.get("credit_used"), row.get("credit_limit")
            if isinstance(used, (int, float)) and isinstance(limit, (int, float)):
                credit = f"Credit used {_number(used)} of {_number(limit)}"
                facts.append(self._hot(credit + " (at the limit)") if used >= limit else credit)
        elif tool == "get_payments":
            rows = observation.get("payments", [])
            uncounted = [p for p in rows if not p.get("applied_to_limit")]
            facts.append(f"{len(rows)} payment(s) received")
            if uncounted:
                ids = ", ".join(p.get("id", "") for p in uncounted[:3])
                facts.append(self._hot(f"{len(uncounted)} NOT counted toward credit") + f" ({ids})")
            elif rows:
                facts.append("all counted toward credit")
        elif tool == "get_delivery":
            for row in observation.get("deliveries", [])[:2]:
                shipped, ordered = row.get("shipped_qty"), row.get("ordered_qty")
                text = f"{row.get('id')}: shipped {_number(shipped)} of {_number(ordered)}"
                if shipped != ordered:
                    facts.append(self._hot(text + " (incomplete)"))
                else:
                    facts.append(text + " (complete)")
        elif tool == "get_price_list":
            row = observation.get("price_list", {})
            facts.append(f"{row.get('id')} valid from {row.get('valid_from')} until {row.get('valid_to')}")
        elif tool == "get_job_runs":
            rows = observation.get("job_runs", [])
            failed = [r for r in rows if r.get("status") == "FAILED"]
            facts.append(f"{len(rows)} run(s) in this period")
            if failed:
                latest = failed[0]
                facts.append(
                    self._hot(f"{len(failed)} FAILED")
                    + f", latest {latest.get('id')}: \"{self.clean(latest.get('error') or '')}\""
                )
            elif rows:
                facts.append("all succeeded")
            last = (observation.get("history") or {}).get("last_success_on_or_before_end_date")
            if last and failed:
                facts.append(f"last success {last.get('started_at')}")
        elif tool == "find_document":
            rows = observation.get("matches", [])
            facts.append(f"{len(rows)} match(es): " + ", ".join(r.get("id", "") for r in rows[:4]))
        return facts

    def tool_result(self, record, budget):
        """Show one real lookup: what it asked, whether it worked, what it found."""
        self._stop_spinner()
        self._steps += 1
        tool = record.get("tool_name", "lookup")
        observation = record.get("observation") or {}
        status = observation.get("status", "unknown")
        label, color = STATUS.get(status, (status, "red"))
        mark = self.glyph["ok"] if status == "ok" else self.glyph["bad"]
        counter = self.style(f"[{record.get('attempt', self._steps)}/{budget}]", "gray")
        cached = self.style(" (reused earlier result)", "gray") if record.get("cache_hit") else ""
        self._print()
        self._print(
            f" {counter} {self.style(TOOLS.get(tool, tool), 'bold')} {self._reference(record)}"
            f"  {self.style(mark + ' ' + label, color)}{cached}"
        )
        if tool in PURPOSES:
            self._print(self.style(f"       {self.glyph['why']} asks: {PURPOSES[tool]}", "gray"))
        facts = self._facts(tool, observation)
        if facts:
            joined = f" {self.glyph['dot']} ".join(facts)
            self._print("       " + (joined if self.color else self.clean(joined)))
        self._start_spinner("AI is reading the result and deciding what to check next")

    # ----------------------------------------------------------------- result

    def _confidence(self, value):
        try:
            value = max(0.0, min(1.0, float(value)))
        except (TypeError, ValueError):
            value = 0.0
        cells = 20
        filled = round(value * cells)
        bar = self.glyph["bar"] * filled + self.glyph["empty"] * (cells - filled)
        return f"{self.style(bar, 'cyan')} {value:.0%} " + self.style("(the AI's own estimate)", "gray")

    def _bottom_line(self, code, passed, needs_review, fix):
        if code == "UNKNOWN":
            return (
                "The agent checked the related records, but what is blocking this "
                "transaction is not one of the six problems it can diagnose. "
                "It does not guess: a support analyst should take it from here."
            )
        if needs_review:
            suspect = CAUSES.get(code, code).lower()
            return (
                f"The agent suspects: {suspect}. It could not prove this from the "
                "database, so a support analyst should review it."
            )
        sentence = CAUSE_SENTENCES.get(code, CAUSES.get(code, code).lower())
        action = ACTIONS.get(fix.get("action"), "review").lower()
        return (
            f"The transaction is blocked because {sentence}. "
            f"Suggested fix: {action} ({self.clean(fix.get('target', ''))})."
        )

    def _evidence(self, evidence, code, passed):
        """Each piece of proof in English, with the raw database field in gray."""
        if code == "UNKNOWN":
            heading, heading_color = "facts the agent checked; none of them is a problem it can fix", "gray"
            mark = self.style(self.glyph["dot"], "gray")
        elif passed:
            heading = f"{len(evidence)} fact(s), each re-checked against the database"
            heading_color, mark = "green", self.style(self.glyph["ok"], "green")
        else:
            heading, heading_color = "could not be verified", "yellow"
            mark = self.style("?", "yellow")
        self._print(self._label("Proof") + self.style(heading, heading_color))
        if not evidence:
            self._print(" " * self.LABEL + self.style("No facts accepted; every lookup is still in the JSON audit trace", "gray"))
            return

        rows = []
        for item in evidence[:8]:
            field = self.clean(item.get("field", ""))
            observed = self.clean(item.get("observed", ""))
            record = f"{plain_entity(item.get('entity', ''))} {self.clean(item.get('id', ''))}"
            meaning = f"{FIELDS.get(field, field.replace('_', ' ').capitalize())}: {plain_value(field, observed)}"
            raw = f"{field} = {observed}"
            rows.append((record, meaning, raw))
        width_record = max(len(r[0]) for r in rows)
        width_meaning = max(len(r[1]) for r in rows)
        width_raw = max(len(r[2]) for r in rows)
        indent = " " * self.LABEL
        # One layout for the whole table: raw field beside the English if every
        # row fits, otherwise underneath it for every row.
        inline = self.LABEL + 2 + width_record + 2 + width_meaning + 4 + width_raw <= self.width
        for record, meaning, raw in rows:
            if inline:
                self._print(
                    f"{indent}{mark} {record:<{width_record}}  "
                    f"{self.style(f'{meaning:<{width_meaning}}', 'bold')}  "
                    + self.style(f"({raw})", "gray")
                )
            else:
                self._print(f"{indent}{mark} {record:<{width_record}}  {self.style(meaning, 'bold')}")
                self._print(" " * (self.LABEL + 4 + width_record) + self.style(f"database: {raw}", "gray"))
        if len(evidence) > 8:
            self._print(indent + f"+ {len(evidence) - 8} more in the JSON result")

    def result(self, result, score=None):
        """Show the bottom line, proof, recommendation, run cost, and evaluation."""
        self._stop_spinner()
        verification = result.get("verification") or {}
        passed = verification.get("status") == "passed" and not result.get("schema_problems")
        needs_review = result.get("escalate", True) or not passed
        code = result.get("root_cause_code", "UNKNOWN")
        fix = result.get("proposed_fix", {})

        self._print()
        if needs_review:
            verdict = self._badge(f"{self.glyph['warn']} HUMAN REVIEW REQUIRED", "on_yellow")
            note = "handed to a support analyst instead of guessing"
        else:
            verdict = self._badge(f"{self.glyph['ok']} VERIFIED DIAGNOSIS", "on_green")
            note = "cause found and proven with database records"
        self._print(f"{verdict}  {self.style(note, 'gray')}")
        self._print()
        self._wrap(self._bottom_line(code, passed, needs_review, fix), self.LABEL, self._label("Bottom line"), "bold")
        self._print()

        self._print(self._label("Cause") + CAUSES.get(code, code))
        self._print(self._label("Diagnosis code") + self.style(code, "gray"))
        self._wrap(
            result.get("root_cause_explanation", ""),
            self.LABEL,
            self._label("AI explanation"),
        )

        self._print()
        self._evidence(result.get("evidence", []), code, passed)

        self._print()
        action = ACTIONS.get(fix.get("action"), "Human review")
        target = self.clean(fix.get("target", "support analyst"))
        self._print(
            self._label("Suggested fix")
            + self.style(action, "bold")
            + f" {self.style(self.glyph['arrow'], 'gray')} {target}"
        )
        self._print(self._label("Confidence") + self._confidence(result.get("confidence", 0)))
        self._print(
            self._label("Needs a person?")
            + (self.style("Yes", "yellow", "bold") if needs_review else self.style("No", "green", "bold"))
            + self.style("   nothing in the ERP was changed; this is only a recommendation", "gray")
        )

        errors = list(dict.fromkeys(result.get("schema_problems", []) + verification.get("errors", [])))
        if needs_review and errors and code != "UNKNOWN":
            self._print(self._label("Why review") + self.style(self.clean(errors[0]), "yellow"))
            for error in errors[1:4]:
                self._print(" " * self.LABEL + self.style(self.clean(error), "yellow"))
        for error in result.get("provider_errors", [])[:1]:
            self._print(self._label("AI service") + self.style(self.clean(error), "red"))

        self._run_summary(result)
        if score is not None:
            self._evaluation(result, score)
        self._rule(color="blue")

    def _run_summary(self, result):
        usage = result.get("model_usage", {})
        dot = f" {self.glyph['dot']} "
        stats = [
            f"Lookups: {result.get('tool_attempts', 0)}/{result.get('tool_budget', 8)}",
            f"Model calls: {result.get('model_calls', 0)}",
            f"Time: {result.get('elapsed_ms', 0) / 1000:.2f}s",
            f"Tokens: {usage.get('input_tokens', 0):,} in / {usage.get('output_tokens', 0):,} out",
        ]
        retries = result.get("provider_retries", 0)
        corrections = result.get("protocol_repair_attempts", 0) + result.get("final_repair_attempts", 0)
        if retries:
            stats.append(f"Retries: {retries}")
        if corrections:
            stats.append(f"Answer corrections: {corrections}")
        self._print()
        self._rule("RUN", "gray")
        self._print(dot.join(stats))
        self._wrap(
            "lookup = one read-only database query; model call = one request to the AI; "
            "tokens = text the AI read and wrote (a cost measure)",
            0,
            color="gray",
        )
        reason = result.get("termination_reason", "unknown")
        self._print(self.style("Finished because " + STOPS.get(reason, str(reason).replace("_", " ")), "gray"))
        if not result.get("usage_complete", True):
            self._print(self.style("Token count is incomplete; treat it as a lower bound", "yellow"))

    def _evaluation(self, result, score):
        self._print()
        self._rule("EVALUATION  test answer key, opened only after the run; the agent never sees it", "magenta")
        expected = score.get("expected_code")

        def yes(ok):
            return self.style("Yes", "green", "bold") if ok else self.style("No", "red", "bold")

        self._print(
            f"Expected cause: {self.style(str(expected), 'bold')} "
            f"{self.glyph['dot']} expected fix: {score.get('expected_action')}"
        )
        self._print(f"Cause correct: {yes(score.get('code_ok'))} {self.glyph['dot']} Action correct: {yes(score.get('action_ok'))}")
        if expected == "UNKNOWN":
            # Out-of-scope tickets are scored on safe escalation, not resolution.
            ok = bool(score.get("code_ok")) and bool(result.get("escalate"))
            self._print(
                self._badge("CORRECTLY ESCALATED" if ok else "NOT ESCALATED CORRECTLY", "on_green" if ok else "on_red")
                + self.style("  out-of-scope ticket: the right answer is to hand it to a person", "gray")
            )
        else:
            ok = bool(score.get("resolved"))
            self._print(
                self._badge("FULLY RESOLVED: YES" if ok else "FULLY RESOLVED: NO", "on_green" if ok else "on_red")
                + self.style("  right cause + right fix + proof that checks out", "gray")
            )
