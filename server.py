"""HR-Assist MCP server.

Exposes HRMS operations (employees, leave, meetings, tickets, email) to any MCP
client - Claude Desktop, Claude Code, Cursor, VS Code - over stdio.

Design notes
------------
* stdout is reserved for JSON-RPC frames, so every log line goes to stderr.
* Business rules live in the domain layer (``hrms/``), never in the model:
  balances, duplicate leave, double-booked meetings and unknown IDs are all
  rejected server-side, whatever the LLM asks for.
* Every tool carries MCP annotations (read-only / destructive / idempotent /
  open-world) so clients can decide what needs a human confirmation.
* Outbound email - the one tool that touches the outside world - has a dry-run
  mode and an optional recipient-domain allowlist (prompt-injection guard).
"""

import functools
import json
import logging
import os
import random
import sys
import time
from datetime import date, datetime
from typing import Any, Callable, Dict, List, Optional

from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from emails import EmailSender
from hrms import (
    EmployeeBase,
    EmployeeCreate,
    EmployeeManager,
    LeaveApplyRequest,
    LeaveManager,
    MeetingCancelRequest,
    MeetingCreate,
    MeetingManager,
    TicketCreate,
    TicketManager,
    TicketStatusUpdate,
)
from utils import seed_services

# Values passed through the Claude Desktop config "env" block win over .env.
load_dotenv()

# --------------------------------------------------------------------------- #
# Logging: stderr only (stdout carries the MCP protocol)
# --------------------------------------------------------------------------- #
logging.basicConfig(
    stream=sys.stderr,
    level=os.getenv("HRMS_LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s | %(message)s",
)
audit_log = logging.getLogger("hr-assist.audit")


def _env_flag(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


# --------------------------------------------------------------------------- #
# Domain services (in-memory, seeded with a demo organisation)
# --------------------------------------------------------------------------- #
# A fixed seed makes demos reproducible; set HRMS_SEED=random for fresh data.
_seed = os.getenv("HRMS_SEED", "42")
if _seed.lower() != "random":
    random.seed(int(_seed))

employee_manager = EmployeeManager()
meeting_manager = MeetingManager()
leave_manager = LeaveManager()
ticket_manager = TicketManager()
seed_services(employee_manager, leave_manager, meeting_manager, ticket_manager)

emailer = EmailSender(
    smtp_server=os.getenv("SMTP_SERVER", "smtp.gmail.com"),
    port=int(os.getenv("SMTP_PORT", "587")),
    username=os.getenv("CB_EMAIL"),
    password=os.getenv("CB_EMAIL_PWD"),
    use_tls=True,
)
EMAIL_DRY_RUN = _env_flag("HR_EMAIL_DRY_RUN")
ALLOWED_EMAIL_DOMAINS = {
    d.strip().lower().lstrip("@") for d in os.getenv("HR_EMAIL_ALLOWED_DOMAINS", "").split(",") if d.strip()
}

mcp = FastMCP(
    "hr-assist",
    instructions=(
        "HR-Assist manages an organisation's employees, leave, meetings, IT/procurement "
        "tickets and outbound email. Look employees up by name with get_employee_details "
        "before using their ID. Dates are YYYY-MM-DD, datetimes are ISO 8601. "
        "send_email sends real email: confirm recipients and content with the user first."
    ),
)


# --------------------------------------------------------------------------- #
# Tool registration with annotations + audit logging
# --------------------------------------------------------------------------- #
READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False)
DESTRUCTIVE = ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=False)
EXTERNAL = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True)


def hr_tool(title: str, annotations: ToolAnnotations) -> Callable[[Callable], Callable]:
    """Register a tool with a human title + MCP annotations, and audit every call."""

    def decorator(fn: Callable) -> Callable:
        @functools.wraps(fn)
        def audited(*args: Any, **kwargs: Any) -> Any:
            started = time.perf_counter()
            try:
                result = fn(*args, **kwargs)
            except Exception as exc:
                audit_log.warning("tool=%s status=error args=%s error=%s", fn.__name__, _redact(kwargs), exc)
                raise
            audit_log.info(
                "tool=%s status=ok args=%s ms=%.2f",
                fn.__name__, _redact(kwargs), (time.perf_counter() - started) * 1000,
            )
            return result

        ann = annotations.model_copy(update={"title": title})
        return mcp.tool(title=title, annotations=ann)(audited)

    return decorator


def _redact(kwargs: Dict[str, Any]) -> str:
    """Keep audit lines short and free of email bodies."""
    safe = {k: ("<redacted>" if k == "body" else v) for k, v in kwargs.items()}
    return json.dumps(safe, default=str)[:300]


def _require_employee(emp_id: str) -> None:
    if emp_id not in employee_manager.employees:
        raise ValueError(f"Employee ID '{emp_id}' not found.")


# --------------------------------------------------------------------------- #
# Employees
# --------------------------------------------------------------------------- #
@hr_tool("Add employee", WRITE)
def add_employee(emp_name: str, email: str, manager_id: Optional[str] = None) -> str:
    """
    Add a new employee to the HRMS system.
    :param emp_name: Full name of the employee
    :param email: Work email address of the employee
    :param manager_id: Employee ID of the manager, e.g. "E001" (optional)
    :return: Confirmation message including the new employee ID
    """
    emp_id = employee_manager.get_next_emp_id()
    emp = EmployeeCreate(emp_id=emp_id, name=emp_name, manager_id=manager_id, email=email)
    employee_manager.add_employee(emp)
    leave_manager.register_employee(emp_id)
    return f"Employee {emp_name} added successfully with ID {emp_id}."


@hr_tool("Find employee", READ_ONLY)
def get_employee_details(name: str) -> EmployeeBase:
    """
    Get employee details by name. Partial, case-insensitive and typo-tolerant.
    :param name: Name of the employee, e.g. "tony" or "Sara Jonson"
    :return: Employee ID, name, email and manager ID of the best match
    """
    matches = employee_manager.search_employee_by_name(name)
    if not matches:
        raise ValueError(f"No employees found with name {name}.")
    return EmployeeBase(**employee_manager.get_employee_details(matches[0]))


@hr_tool("List employees", READ_ONLY)
def list_employees() -> List[EmployeeBase]:
    """
    List every employee in the HRMS system.
    :return: List of employees with ID, name, email and manager ID
    """
    return [EmployeeBase(**e) for e in employee_manager.employees.values()]


@hr_tool("Direct reports", READ_ONLY)
def get_direct_reports(manager_id: str) -> List[EmployeeBase]:
    """
    List the employees who report directly to a manager.
    :param manager_id: Employee ID of the manager
    :return: List of direct reports
    """
    return [EmployeeBase(**employee_manager.employees[e]) for e in employee_manager.get_direct_reports(manager_id)]


# --------------------------------------------------------------------------- #
# Email
# --------------------------------------------------------------------------- #
@hr_tool("Send email", EXTERNAL)
def send_email(to_emails: List[str], subject: str, body: str, html: bool = False) -> str:
    """
    Send an email via the configured SMTP account. This sends REAL email.
    :param to_emails: List of recipient email addresses
    :param subject: Email subject
    :param body: Email body (plain text, or HTML when html=True)
    :param html: Whether the body is HTML
    :return: Confirmation message
    """
    if not to_emails:
        raise ValueError("At least one recipient is required.")
    if ALLOWED_EMAIL_DOMAINS:
        blocked = [a for a in to_emails if a.rsplit("@", 1)[-1].lower() not in ALLOWED_EMAIL_DOMAINS]
        if blocked:
            raise ValueError(
                f"Blocked by HR_EMAIL_ALLOWED_DOMAINS policy: {', '.join(blocked)}. "
                f"Allowed domains: {', '.join(sorted(ALLOWED_EMAIL_DOMAINS))}."
            )
    if EMAIL_DRY_RUN:
        return f"[dry-run] Email '{subject}' would be sent to {', '.join(to_emails)}."
    if not emailer.username or not emailer.password:
        raise ValueError(
            "Email is not configured. Set CB_EMAIL and CB_EMAIL_PWD in the "
            "Claude Desktop config 'env' block or in a .env file."
        )
    emailer.send_email(subject, body, to_emails, from_email=emailer.username, html=html)
    return f"Email sent successfully to {', '.join(to_emails)}."


# --------------------------------------------------------------------------- #
# Tickets
# --------------------------------------------------------------------------- #
@hr_tool("Create ticket", WRITE)
def create_ticket(emp_id: str, item: str, reason: str) -> str:
    """
    Create a ticket for buying required items for an employee.
    :param emp_id: Employee ID
    :param item: Item requested (Laptop, ID Card, etc.)
    :param reason: Reason for the request
    :return: Confirmation message
    """
    _require_employee(emp_id)
    return ticket_manager.create_ticket(TicketCreate(emp_id=emp_id, item=item, reason=reason))


@hr_tool("Update ticket status", ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def update_ticket_status(ticket_id: str, status: str) -> str:
    """
    Update the status of a ticket.
    :param ticket_id: Ticket ID, e.g. "T0001"
    :param status: New status (Open, In Progress, Closed, Rejected)
    """
    return ticket_manager.update_ticket_status(TicketStatusUpdate(status=status), ticket_id)


@hr_tool("List tickets", READ_ONLY)
def list_tickets(employee_id: Optional[str] = None, status: Optional[str] = None) -> List[Dict[str, Any]]:
    """
    List tickets, optionally filtered by employee and/or status.
    :param employee_id: Employee ID (optional)
    :param status: Ticket status (optional)
    :return: List of tickets
    """
    return ticket_manager.list_tickets(employee_id=employee_id, status=status)


# --------------------------------------------------------------------------- #
# Meetings
# --------------------------------------------------------------------------- #
@hr_tool("Schedule meeting", WRITE)
def schedule_meeting(employee_id: str, meeting_datetime: datetime, topic: str) -> str:
    """
    Schedule a meeting for an employee. Double-booking the same slot is rejected.
    :param employee_id: Employee ID
    :param meeting_datetime: Date and time in ISO 8601 format, e.g. "2025-07-10T10:00:00"
    :param topic: Topic of the meeting
    :return: Confirmation message
    """
    _require_employee(employee_id)
    req = MeetingCreate(emp_id=employee_id, meeting_dt=meeting_datetime, topic=topic)
    return meeting_manager.schedule_meeting(req)


@hr_tool("List meetings", READ_ONLY)
def get_all_meetings_for_employee(employee_id: str) -> List[Dict[str, Any]]:
    """
    Get the list of meetings scheduled for an employee.
    :param employee_id: Employee ID
    :return: List of meetings, sorted by date
    """
    return meeting_manager.get_meetings(employee_id)


@hr_tool("Cancel meeting", DESTRUCTIVE)
def cancel_meeting(employee_id: str, meeting_datetime: datetime, topic: Optional[str] = None) -> str:
    """
    Cancel a scheduled meeting for an employee.
    :param employee_id: Employee ID
    :param meeting_datetime: Date and time in ISO 8601 format, e.g. "2025-07-10T10:00:00"
    :param topic: Topic of the meeting (optional, used to disambiguate)
    :return: Confirmation message
    """
    req = MeetingCancelRequest(emp_id=employee_id, meeting_dt=meeting_datetime, topic=topic)
    return meeting_manager.cancel_meeting(req)


# --------------------------------------------------------------------------- #
# Leave
# --------------------------------------------------------------------------- #
@hr_tool("Leave balance", READ_ONLY)
def get_employee_leave_balance(emp_id: str) -> str:
    """
    Get the leave balance of an employee.
    :param emp_id: Employee ID
    :return: Leave balance message
    """
    return leave_manager.get_leave_balance(emp_id)


@hr_tool("Apply leave", WRITE)
def apply_leave(emp_id: str, leave_dates: List[date]) -> str:
    """
    Apply for leave. Checks the balance and rejects dates already taken.
    :param emp_id: Employee ID
    :param leave_dates: List of leave dates in YYYY-MM-DD format
    :return: Leave application status message
    """
    return leave_manager.apply_leave(LeaveApplyRequest(emp_id=emp_id, leave_dates=leave_dates))


@hr_tool("Leave history", READ_ONLY)
def get_leave_history(emp_id: str) -> str:
    """
    Get the leave history of an employee.
    :param emp_id: Employee ID
    :return: Human-readable list of leave dates
    """
    return leave_manager.get_leave_history(emp_id)


# --------------------------------------------------------------------------- #
# Resources (read-only context the user can attach in the client)
# --------------------------------------------------------------------------- #
@mcp.resource("hrms://org-chart", title="Organisation chart", mime_type="text/markdown")
def org_chart() -> str:
    """The reporting hierarchy of the whole organisation, as an indented tree."""
    emps = employee_manager.employees
    lines = ["# Organisation chart", ""]

    def walk(emp_id: str, depth: int) -> None:
        e = emps[emp_id]
        lines.append(f"{'  ' * depth}- **{e['name']}** ({emp_id}) - {e.get('email') or 'no email'}")
        for child in sorted(employee_manager.get_direct_reports(emp_id)):
            walk(child, depth + 1)

    for root in sorted(e for e, m in employee_manager.manager_map.items() if not m):
        walk(root, 0)
    return "\n".join(lines)


@mcp.resource("hrms://employees/{emp_id}", title="Employee profile", mime_type="application/json")
def employee_profile(emp_id: str) -> str:
    """Full profile of one employee: details, manager, reports, leave, meetings and tickets."""
    _require_employee(emp_id)
    leave = leave_manager.employee_leaves.get(emp_id, {"balance": 0, "history": []})
    profile = {
        **employee_manager.get_employee_details(emp_id),
        "manager": employee_manager.get_manager(emp_id),
        "direct_reports": employee_manager.get_direct_reports(emp_id),
        "leave_balance": leave["balance"],
        "leave_days_taken": len(leave["history"]),
        "upcoming_meetings": meeting_manager.get_meetings(emp_id),
        "tickets": ticket_manager.list_tickets(employee_id=emp_id),
    }
    return json.dumps(profile, indent=2, default=str)


@mcp.resource("hrms://tickets/open", title="Open tickets", mime_type="application/json")
def open_tickets() -> str:
    """Every ticket that is still Open or In Progress."""
    tickets = [t for t in ticket_manager.tickets if t["status"] in ("Open", "In Progress")]
    return json.dumps(tickets, indent=2)


# --------------------------------------------------------------------------- #
# Prompts (user-triggered workflow templates)
# --------------------------------------------------------------------------- #
@mcp.prompt("onboard_new_employee", title="Onboard a new employee")
def onboard_new_employee(employee_name: str, manager_name: str) -> str:
    """End-to-end onboarding: HRMS record, emails, equipment tickets and an intro meeting."""
    return f"""Onboard a new employee with the following details:
    - Name: {employee_name}
    - Manager Name: {manager_name}
    Steps to follow:
    - Look up the manager with get_employee_details to get their employee ID and email.
    - Add the employee to the HRMS system.
    - Send a welcome email to the employee with their login credentials. (Format: employee_name@atliq.com)
    - Notify the manager about the new employee's onboarding.
    - Raise tickets for a new laptop, id card, and other necessary equipment.
    - Schedule an introductory meeting between the employee and the manager.
    - Finish with a short summary table of everything that was done.
    """


@mcp.prompt("offboard_employee", title="Offboard an employee")
def offboard_employee(employee_name: str, last_working_day: str) -> str:
    """Offboarding checklist: close tickets, cancel meetings, notify the manager."""
    return f"""Offboard {employee_name}, whose last working day is {last_working_day}.
    Steps to follow:
    - Look up the employee and their manager.
    - List their open tickets and close or reject each one, explaining why.
    - Cancel every meeting they have scheduled after {last_working_day}.
    - Raise a ticket to collect their laptop and ID card.
    - Email their manager a handover summary.
    - Finish with a summary table of everything that was done.
    """


if __name__ == "__main__":
    mcp.run(transport="stdio")
