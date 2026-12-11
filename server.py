"""HR-Assist MCP server.

Exposes HRMS operations (employees, leave, meetings, tickets, email) as MCP
tools so an MCP client such as Claude Desktop can automate HR workflows.
"""

import os
from datetime import date, datetime
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP

from emails import EmailSender
from hrms import (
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

# Load credentials from a local .env file (if present). Values passed through
# the Claude Desktop config "env" block take precedence.
load_dotenv()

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

mcp = FastMCP("hr-assist")


def _require_employee(emp_id: str) -> None:
    if emp_id not in employee_manager.employees:
        raise ValueError(f"Employee ID '{emp_id}' not found.")


# --------------------------------------------------------------------------- #
# Employees
# --------------------------------------------------------------------------- #
@mcp.tool()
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


@mcp.tool()
def get_employee_details(name: str) -> Dict[str, Any]:
    """
    Get employee details by (fuzzy) name match.
    :param name: Name of the employee
    :return: Employee ID, name, email and manager ID of the best match
    """
    matches = employee_manager.search_employee_by_name(name)
    if not matches:
        raise ValueError(f"No employees found with name {name}.")
    return employee_manager.get_employee_details(matches[0])


@mcp.tool()
def list_employees() -> List[Dict[str, Any]]:
    """
    List every employee in the HRMS system.
    :return: List of employees with ID, name, email and manager ID
    """
    return list(employee_manager.employees.values())


# --------------------------------------------------------------------------- #
# Email
# --------------------------------------------------------------------------- #
@mcp.tool()
def send_email(to_emails: List[str], subject: str, body: str, html: bool = False) -> str:
    """
    Send an email via the configured SMTP account.
    :param to_emails: List of recipient email addresses
    :param subject: Email subject
    :param body: Email body (plain text, or HTML when html=True)
    :param html: Whether the body is HTML
    :return: Confirmation message
    """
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
@mcp.tool()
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


@mcp.tool()
def update_ticket_status(ticket_id: str, status: str) -> str:
    """
    Update the status of a ticket.
    :param ticket_id: Ticket ID, e.g. "T0001"
    :param status: New status (Open, In Progress, Closed, Rejected)
    """
    return ticket_manager.update_ticket_status(TicketStatusUpdate(status=status), ticket_id)


@mcp.tool()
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
@mcp.tool()
def schedule_meeting(employee_id: str, meeting_datetime: datetime, topic: str) -> str:
    """
    Schedule a meeting for an employee.
    :param employee_id: Employee ID
    :param meeting_datetime: Date and time of the meeting in ISO 8601 format, e.g. "2025-07-10T10:00:00"
    :param topic: Topic of the meeting
    :return: Confirmation message
    """
    _require_employee(employee_id)
    req = MeetingCreate(emp_id=employee_id, meeting_dt=meeting_datetime, topic=topic)
    return meeting_manager.schedule_meeting(req)


@mcp.tool()
def get_all_meetings_for_employee(employee_id: str) -> List[Dict[str, Any]]:
    """
    Get the list of meetings scheduled for an employee.
    :param employee_id: Employee ID
    :return: List of meetings, sorted by date
    """
    return meeting_manager.get_meetings(employee_id)


@mcp.tool()
def cancel_meeting(employee_id: str, meeting_datetime: datetime, topic: Optional[str] = None) -> str:
    """
    Cancel a scheduled meeting for an employee.
    :param employee_id: Employee ID
    :param meeting_datetime: Date and time of the meeting in ISO 8601 format, e.g. "2025-07-10T10:00:00"
    :param topic: Topic of the meeting (optional, used to disambiguate)
    :return: Confirmation message
    """
    req = MeetingCancelRequest(emp_id=employee_id, meeting_dt=meeting_datetime, topic=topic)
    return meeting_manager.cancel_meeting(req)


# --------------------------------------------------------------------------- #
# Leave
# --------------------------------------------------------------------------- #
@mcp.tool()
def get_employee_leave_balance(emp_id: str) -> str:
    """
    Get the leave balance of an employee.
    :param emp_id: Employee ID
    :return: Leave balance message
    """
    return leave_manager.get_leave_balance(emp_id)


@mcp.tool()
def apply_leave(emp_id: str, leave_dates: List[date]) -> str:
    """
    Apply for leave for an employee.
    :param emp_id: Employee ID
    :param leave_dates: List of leave dates in YYYY-MM-DD format
    :return: Leave application status message
    """
    return leave_manager.apply_leave(LeaveApplyRequest(emp_id=emp_id, leave_dates=leave_dates))


@mcp.tool()
def get_leave_history(emp_id: str) -> str:
    """
    Get the leave history of an employee.
    :param emp_id: Employee ID
    :return: Human-readable list of leave dates
    """
    return leave_manager.get_leave_history(emp_id)


# --------------------------------------------------------------------------- #
# Prompts
# --------------------------------------------------------------------------- #
@mcp.prompt("onboard_new_employee")
def onboard_new_employee(employee_name: str, manager_name: str) -> str:
    return f"""Onboard a new employee with the following details:
    - Name: {employee_name}
    - Manager Name: {manager_name}
    Steps to follow:
    - Add the employee to the HRMS system.
    - Send a welcome email to the employee with their login credentials. (Format: employee_name@atliq.com)
    - Notify the manager about the new employee's onboarding.
    - Raise tickets for a new laptop, id card, and other necessary equipment.
    - Schedule an introductory meeting between the employee and the manager.
    """


if __name__ == "__main__":
    mcp.run(transport="stdio")
