from collections import defaultdict
from typing import Dict

from hrms.schemas import LeaveApplyRequest


class LeaveManager:
    def __init__(self):
        self.employee_leaves: Dict[str, Dict] = defaultdict(
            lambda: {"balance": 20, "history": []}
        )

    def register_employee(self, employee_id: str, balance: int = 20) -> None:
        """Give a newly added employee a default leave balance."""
        if employee_id not in self.employee_leaves:
            self.employee_leaves[employee_id] = {"balance": balance, "history": []}

    def get_leave_balance(self, employee_id: str) -> str:
        data = self.employee_leaves.get(employee_id)
        if data:
            return f"{employee_id} has {data['balance']} leave days remaining."
        return "Employee ID not found."

    def apply_leave(self, req: LeaveApplyRequest) -> str:
        employee_id = req.emp_id
        if employee_id not in self.employee_leaves:
            return "Employee ID not found."
        history = self.employee_leaves[employee_id]["history"]
        taken = {record["leave_date"] for record in history}
        leave_dates = sorted(set(req.leave_dates))
        already = [d for d in leave_dates if d in taken]
        if already:
            return "Leave already recorded for: " + ", ".join(d.isoformat() for d in already) + "."
        requested = len(leave_dates)
        available = self.employee_leaves[employee_id]["balance"]
        if available < requested:
            return f"Insufficient leave balance: requested {requested}, available {available}."
        self.employee_leaves[employee_id]["balance"] -= requested
        request_id = max((r["request_id"] for r in history), default=0) + 1
        for d in leave_dates:
            history.append({
                "history_id": len(history) + 1,
                "emp_id": employee_id,
                "leave_date": d,
                "request_id": request_id,
            })
        return (f"Leave applied for {requested} day(s). Remaining balance: "
                f"{self.employee_leaves[employee_id]['balance']}")

    def get_leave_history(self, employee_id: str) -> str:
        data = self.employee_leaves.get(employee_id)
        if data:
            hist = sorted(data['history'], key=lambda r: r['leave_date'])
            if not hist:
                return f"No leave taken yet by {employee_id}."
            dates = [record['leave_date'].strftime("%B %d, %Y") for record in hist]
            return f"Leave history for {employee_id}: {', '.join(dates)}."
        return "Employee ID not found."

if __name__ == "__main__":
    lm = LeaveManager()
    print(lm.get_leave_history("E004"))