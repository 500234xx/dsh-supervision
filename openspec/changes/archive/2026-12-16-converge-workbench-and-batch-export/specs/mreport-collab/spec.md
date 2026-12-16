# Monthly Report & Collaboration Delta Specification

## MODIFIED Requirements

### Requirement: Template Launch with Automatic Non-Approval Fill Notifications
When an `inspector` uploads a monthly Word template and launches a period, the period SHALL open immediately for participating departments via the top-bar `月报` entry without any approval workflow or manual reminder button, and SHALL NOT push `mreport_fill` items into any user's `待我处理` (`GET /api/supervision/todos`) queue.

#### Scenario: Inspector launches a monthly report period
- **WHEN** an `inspector` uploads the monthly `.docx` template and clicks launch
- **THEN** participating departments can open and collaboratively edit the period directly from the top-bar `月报` entry without any approval step, and `GET /api/supervision/todos` returns zero `mreport_fill` items for all roles
