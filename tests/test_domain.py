"""Unit tests for the HRMS domain layer: the business rules the LLM cannot bypass."""
from datetime import date, datetime

import pytest

from hrms import (
    EmployeeCreate, EmployeeManager, LeaveApplyRequest, LeaveManager,
    MeetingCancelRequest, MeetingCreate, MeetingManager,
    TicketCreate, TicketManager, TicketStatusUpdate,
)


@pytest.fixture
def org():
    em = EmployeeManager()
    em.add_employee(EmployeeCreate(emp_id="E001", name="Sarah Johnson", email="s@x.com"))
    em.add_employee(EmployeeCreate(emp_id="E002", name="Tony Sharma", manager_id="E001", email="t@x.com"))
    return em


def test_next_employee_id_increments(org):
    assert org.get_next_emp_id() == "E003"


def test_unknown_manager_is_rejected(org):
    with pytest.raises(ValueError, match="does not exist"):
        org.add_employee(EmployeeCreate(emp_id="E003", name="Ghost", manager_id="E999"))


@pytest.mark.parametrize("query,expected", [("tony", "E002"), ("SARAH", "E001"), ("Sara Jonson", "E001")])
def test_name_search_is_partial_and_typo_tolerant(org, query, expected):
    assert org.search_employee_by_name(query)[0] == expected


def test_direct_reports(org):
    assert org.get_direct_reports("E001") == ["E002"]


def test_leave_balance_is_enforced():
    lm = LeaveManager()
    lm.register_employee("E001", balance=1)
    msg = lm.apply_leave(LeaveApplyRequest(emp_id="E001", leave_dates=[date(2026, 1, 1), date(2026, 1, 2)]))
    assert "Insufficient" in msg


def test_duplicate_leave_is_rejected_and_history_is_readable():
    lm = LeaveManager()
    lm.register_employee("E001")
    assert "applied" in lm.apply_leave(LeaveApplyRequest(emp_id="E001", leave_dates=[date(2026, 1, 1)]))
    assert "already recorded" in lm.apply_leave(LeaveApplyRequest(emp_id="E001", leave_dates=[date(2026, 1, 1)]))
    assert "January 01, 2026" in lm.get_leave_history("E001")
    assert "19 leave days" in lm.get_leave_balance("E001")


def test_meeting_double_booking_and_cancel():
    mm = MeetingManager()
    dt = datetime(2026, 1, 5, 10)
    mm.schedule_meeting(MeetingCreate(emp_id="E001", meeting_dt=dt, topic="Intro"))
    with pytest.raises(ValueError, match="Conflict"):
        mm.schedule_meeting(MeetingCreate(emp_id="E001", meeting_dt=dt, topic="Other"))
    assert "Canceled" in mm.cancel_meeting(MeetingCancelRequest(emp_id="E001", meeting_dt=dt))
    with pytest.raises(ValueError, match="No matching"):
        mm.cancel_meeting(MeetingCancelRequest(emp_id="E001", meeting_dt=dt))


def test_ticket_lifecycle_and_status_validation():
    tm = TicketManager()
    assert "T0001" in tm.create_ticket(TicketCreate(emp_id="E001", item="Laptop", reason="New hire"))
    tm.update_ticket_status(TicketStatusUpdate(status="Closed"), "T0001")
    assert tm.list_tickets(status="closed")[0]["ticket_id"] == "T0001"
    with pytest.raises(ValueError):
        TicketStatusUpdate(status="Exploded")
