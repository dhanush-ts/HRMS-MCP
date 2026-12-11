<div align="center">

# 🧑‍💼 HR-Assist — Agentic HRMS over MCP

**Give Claude a seat in your HR team.**
An [MCP](https://modelcontextprotocol.io) server that lets Claude Desktop onboard employees, send emails, raise IT tickets, schedule meetings and manage leave. You just describe what you need.

![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-FastMCP-6E56CF)
![uv](https://img.shields.io/badge/packaged%20with-uv-DE5FE9)
![Claude Desktop](https://img.shields.io/badge/client-Claude%20Desktop-D97757)

</div>

---

## ✨ What it does

> *"Onboard Priya Nair, she reports to Tony Sharma."*

From that one sentence, Claude chains the tools on its own:

1. **Adds** Priya to the HRMS and gets her a new employee ID
2. **Emails** her a welcome message with her login details
3. **Notifies** Tony that a new team member is joining
4. **Raises tickets** for a laptop, ID card and other equipment
5. **Schedules** an intro 1:1 between Priya and Tony

No forms, no clicking through five different HR tools.

<p align="center">
  <img src="resources/image.jpg" alt="Claude Desktop showing the onboard_new_employee prompt form" width="600">
</p>

---

## 🏗️ Architecture

```mermaid
flowchart LR
    U([👤 HR user]) -->|natural language| C[Claude Desktop<br/>MCP client]
    C <-->|stdio · JSON-RPC| S[HR-Assist<br/>FastMCP server]
    S --> E[EmployeeManager]
    S --> L[LeaveManager]
    S --> M[MeetingManager]
    S --> T[TicketManager]
    S --> G[(SMTP / Gmail)]
```

| Layer | What it is |
|---|---|
| **Client** | Claude Desktop discovers the tools and decides which ones to call, in what order. |
| **Server** | `server.py` is a FastMCP server exposed over stdio. |
| **Domain** | `hrms/` holds plain Python managers with Pydantic schemas for validation. |
| **Data** | In-memory store seeded with a realistic demo org (8 employees, leave, meetings, tickets) by `utils.py`. |

> ℹ️ Data lives in memory and **resets each time the server restarts**. That's ideal for demos. To keep data, swap the managers for a database-backed store.

---

## 🧰 Tools & prompts

### Employees
| Tool | Description |
|---|---|
| `add_employee(emp_name, email, manager_id?)` | Create an employee; gets the next ID (`E009`, …) and a default 20-day leave balance |
| `get_employee_details(name)` | Look up an employee by name. Partial and typo-tolerant (`"tony"`, `"Sara Jonson"`) |
| `list_employees()` | The whole org chart |

### Leave
| Tool | Description |
|---|---|
| `get_employee_leave_balance(emp_id)` | Remaining leave days |
| `apply_leave(emp_id, leave_dates)` | Book leave (`YYYY-MM-DD`); checks the balance and rejects duplicate dates |
| `get_leave_history(emp_id)` | Every leave day taken, in date order |

### Meetings
| Tool | Description |
|---|---|
| `schedule_meeting(employee_id, meeting_datetime, topic)` | Book a meeting (ISO 8601); blocks double-booking |
| `get_all_meetings_for_employee(employee_id)` | Upcoming meetings, sorted |
| `cancel_meeting(employee_id, meeting_datetime, topic?)` | Cancel a meeting |

### Tickets
| Tool | Description |
|---|---|
| `create_ticket(emp_id, item, reason)` | Raise a procurement / IT ticket (`T0001`, …) |
| `update_ticket_status(ticket_id, status)` | `Open` · `In Progress` · `Closed` · `Rejected` |
| `list_tickets(employee_id?, status?)` | Filter by employee and/or status |

### Communication
| Tool | Description |
|---|---|
| `send_email(to_emails, subject, body, html?)` | Send real email through your SMTP account (Gmail by default) |

### Prompts
| Prompt | Description |
|---|---|
| `onboard_new_employee(employee_name, manager_name)` | A ready-made, end-to-end onboarding workflow |

---

## 🚀 Quick start

### 1. Prerequisites
- **Python 3.10+**
- **[uv](https://docs.astral.sh/uv/getting-started/installation/)**, a fast Python package manager
- **[Claude Desktop](https://claude.ai/download)**
- *(optional, for real emails)* a Gmail account with an **[App Password](https://myaccount.google.com/apppasswords)** (needs 2-Step Verification turned on)

### 2. Clone & install
```bash
git clone https://github.com/dhanush-ts/HRMS-MCP.git
cd HRMS-MCP
uv sync
```

### 3. Smoke-test the server *(optional but recommended)*
```bash
uv run mcp dev server.py
```
This opens the **MCP Inspector** in your browser, where you can call every tool by hand.

### 4. Connect to Claude Desktop
Open **Claude Desktop → Settings → Developer → Edit Config**, which opens `claude_desktop_config.json`:

| OS | Location |
|---|---|
| Windows | `%APPDATA%\Claude\claude_desktop_config.json` |
| macOS | `~/Library/Application Support/Claude/claude_desktop_config.json` |

Add the server (use **absolute paths**):

**Windows**
```json
{
  "mcpServers": {
    "HRMS": {
      "command": "C:\\Users\\<you>\\.local\\bin\\uv.exe",
      "args": ["--directory", "C:\\path\\to\\HRMS-MCP", "run", "server.py"],
      "env": {
        "CB_EMAIL": "you@gmail.com",
        "CB_EMAIL_PWD": "your-16-char-app-password"
      }
    }
  }
}
```

**macOS / Linux**
```json
{
  "mcpServers": {
    "HRMS": {
      "command": "/Users/<you>/.local/bin/uv",
      "args": ["--directory", "/path/to/HRMS-MCP", "run", "server.py"],
      "env": {
        "CB_EMAIL": "you@gmail.com",
        "CB_EMAIL_PWD": "your-16-char-app-password"
      }
    }
  }
}
```

> 💡 Find your `uv` path with `where uv` (Windows) or `which uv` (macOS/Linux).

**Fully quit** Claude Desktop (tray icon → Quit) and reopen it. The HR tools now appear under the 🔨 / connectors menu.

---

## 💬 Try it

Use the built-in prompt: click **`+` → Add from HRMS → `onboard_new_employee`**, fill in the form and send it.

Or just ask:

- *"Onboard Priya Nair as a new engineer under Tony Sharma."*
- *"How many leave days does Lisa Wong have left? Book her off for 24 and 26 December."*
- *"Show all open tickets, then close the ones for laptops."*
- *"What meetings does David Wilson have this week? Cancel his Planning meeting."*
- *"Who reports to Sarah Johnson?"*

---

## 🔐 Configuration

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `CB_EMAIL` | for email | — | Sender address / SMTP username |
| `CB_EMAIL_PWD` | for email | — | SMTP password (**use an App Password**, never your real password) |
| `SMTP_SERVER` | no | `smtp.gmail.com` | SMTP host |
| `SMTP_PORT` | no | `587` | SMTP port (STARTTLS) |

Variables go in the `env` block of the Claude Desktop config. To run outside Claude Desktop, copy `sample.env` to `.env` instead (it's git-ignored).
Every tool except `send_email` works **without** any credentials.

---

## 📁 Project structure

```
HRMS-MCP/
├── server.py              # FastMCP server: tool & prompt definitions
├── emails.py              # SMTP email sender (TLS / SSL, attachments)
├── utils.py               # Seeds a realistic demo organisation
├── hrms/
│   ├── schemas.py         # Pydantic models (validation)
│   ├── employee_manager.py
│   ├── leave_manager.py
│   ├── meeting_manager.py
│   └── ticket_manager.py
├── resources/             # README assets
├── sample.env             # Template for local credentials
├── pyproject.toml         # Dependencies (mcp[cli] < 2)
└── uv.lock                # Locked, reproducible environment
```

---

## 🩺 Troubleshooting

| Symptom | Fix |
|---|---|
| **Server disconnected** / tools don't show up | Check the log: `%APPDATA%\Claude\logs\mcp-server-HRMS.log` (Windows) or `~/Library/Logs/Claude/mcp-server-HRMS.log` (macOS). |
| `No module named 'mcp.server.fastmcp'` | You're running against **mcp 2.x**. Launch with `uv --directory <repo> run server.py` (as above) so the locked `mcp<2` from `uv.lock` is used, **not** `uv run --with mcp[cli] ...`. |
| `spawn uv ENOENT` | Claude Desktop can't find `uv`. Use the **absolute path** to `uv.exe` / `uv` in `"command"`. |
| `Email is not configured` | Add `CB_EMAIL` / `CB_EMAIL_PWD` to the config's `env` block, then restart Claude Desktop. |
| `Username and Password not accepted` | Gmail needs an **App Password** (with 2FA enabled), not your normal password. |
| Changes don't take effect | Fully quit Claude Desktop from the system tray; closing the window isn't enough. |

---

## 🛣️ Roadmap

- [ ] Persistent storage (SQLite / Postgres)
- [ ] Calendar integration (Google Calendar / Outlook) for real meeting invites
- [ ] Approval workflow for leave requests
- [ ] Offboarding prompt (revoke access, collect assets, exit interview)
- [ ] Remote (streamable HTTP) transport for team-wide deployment

---

## 🤝 Contributing

PRs are welcome. Fork the repo, create a branch, run `uv run mcp dev server.py` to test your changes in the Inspector, then open a pull request.

<div align="center">

Built with ❤️ using the <a href="https://github.com/modelcontextprotocol/python-sdk">MCP Python SDK</a>

</div>
