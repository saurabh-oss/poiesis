"""Demonstration data: from a generator script to rows in db/init.sql.

A model asked to write 150 varied rows as SQL writes twenty-five copies of six
titles, and the reply is long enough to be cut off. Asked instead for a small
Python program — catalogues of realistic values, a seeded random generator,
loops that combine them — it produces more variety in a tenth of the tokens.
The platform runs that program in the sandbox, checks what came out (the
columns exist, required ones are filled, the text is varied, the counts meet
what the brief asked for), renders it as INSERT statements and keeps them in a
section of init.sql it owns. The deployed app, and the test database, open with
that data.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from typing import Any

from .checks import _AT_LEAST, _NOT_DATA, _table_columns
from .interface import _INSERT_HEAD, _LEADING_NOISE
from .repo import workspace_path
from .runner import ExecResult, run_in_sandbox

SEED_SCRIPT = "db/seed.py"
# A generator is a few hundred lines. Past that it is the rows written out as
# literals, which is what the reply budget cannot hold and the check refuses.
MAX_SEED_LINES = 700
MAX_SEED_CHARS = 60000
SEED_MARKER = "-- ==== DEMONSTRATION DATA — generated from db/seed.py by the platform; this section is rewritten ===="
MAX_ROWS_PER_TABLE = 5000
_CHUNK = 50

# What seed.py must look like, shown to the Data Designer and checked here.
SEED_CONTRACT = f"""\
THE CONTRACT FOR {SEED_SCRIPT}:
- A plain Python 3.12 module using only the standard library (random, datetime, itertools,
  math, string). No third-party packages: `faker` and friends are not installed.
- It defines `def rows() -> dict[str, list[dict]]` returning, for every table that needs
  data, its rows as dicts with one key per column. Tables in dependency order: a table
  comes after the tables its rows reference.
- Never include `id`. Ids are assigned 1, 2, 3 … in the order you return the rows, so refer
  to a row by its position: `"agent_id": 3` is the third agent you returned. Keep foreign
  keys inside that range.
- Dates and times are ISO-8601 strings (`"2024-03-14T09:30:00+00:00"`, `"2024-03-14"`), booleans
  are True/False, missing optional values are None. Fill every NOT NULL column.
- Deterministic: `rng = random.Random(42)`. Build the dates relative to `datetime.now()` so
  "the last 30 days" is still the last 30 days when the app is opened.
- Realistic and varied: catalogues of at least 30 distinct subjects/descriptions written like
  real customers and staff write, distinct person and company names, spread of statuses,
  priorities, plans and dates. Where the brief wants near-duplicates, write clusters of
  3–6 rows describing the same problem in different words. Never number the copies
  ("Payment failed #1", "#2"); never repeat one sentence 25 times.
- Every state represented, in believable proportions: a status column with 20+ rows has
  every allowed value, none above 70%; a nullable reference such as assignee_id or
  incident_id is left None on a real share of rows (10-40%), so a queue has untriaged
  tickets, an "assign" flow has unassigned ones, and a board has rows in every column.
- Fast: it runs in well under ten seconds and prints nothing.
- Every Python string literal is double-quoted. Customer text is full of apostrophes
  ("hasn't", "customer's"), and one apostrophe inside a single-quoted string is the syntax
  error that fails the whole file. No single-quoted strings anywhere.
- SHORT: at most 300 lines. That is the size of a generator. A file of literal rows is
  thousands of lines, is cut off before it ends, and is refused without being run. Write
  catalogues (lists of 30-40 subjects, of names, of companies) and loops that combine them.
"""


def syntax_issue(script: str) -> str:
    """The exact line a script fails to parse on, or '' — cheaper and clearer than the sandbox."""
    import ast
    try:
        ast.parse(script)
        return ""
    except SyntaxError as exc:
        line = (script.splitlines()[exc.lineno - 1] if exc.lineno and exc.lineno <= script.count("\n") + 1 else "").strip()
        hint = ""
        if "'" in line and line.count("'") % 2 == 1 or "unterminated" in str(exc.msg):
            hint = (" — an apostrophe inside a single-quoted string. Write every Python string with double "
                    "quotes (escaped as \\\" in the JSON), never single quotes.")
        return f"{SEED_SCRIPT} does not parse: line {exc.lineno}: {exc.msg}: {line[:160]}{hint}"


def size_issue(script: str) -> str:
    """Why a script is a dump of literals rather than a generator, or ''."""
    lines = script.count("\n") + 1
    if lines <= MAX_SEED_LINES and len(script) <= MAX_SEED_CHARS:
        return ""
    return (f"{SEED_SCRIPT} is {lines} lines / {len(script):,} characters: that is the rows written out as "
            f"literals, not a generator, and the reply was cut off before the file ended. Write at most "
            f"300 lines: catalogues of 30-40 distinct subjects, names and companies, "
            "a seeded random.Random, and loops that combine them into the counts the brief asks for.")


def _sql_value(value: Any) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, (dt.datetime, dt.date)):
        value = value.isoformat()
    if isinstance(value, (dict, list)):
        value = json.dumps(value)
    text = str(value).replace("\x00", "")
    return "'" + text.replace("'", "''") + "'"


def rows_to_sql(rows_by_table: dict[str, list[dict[str, Any]]], tables: dict[str, dict[str, bool]],
                ) -> tuple[str, list[str]]:
    """INSERT statements for the rows, and what is wrong with them.

    `tables` is checks._table_columns(init.sql): table -> {column: required}. A
    problem is reported, not repaired: the Data Designer gets the list back.
    """
    issues: list[str] = []
    out: list[str] = []
    for table, rows in rows_by_table.items():
        name = str(table).lower()
        if name not in tables:
            issues.append(f"`{table}` is not a table in db/init.sql (tables: {', '.join(sorted(tables)) or 'none'})")
            continue
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
            issues.append(f"{table}: rows() must return a list of dicts for it")
            continue
        if not rows:
            continue
        if len(rows) > MAX_ROWS_PER_TABLE:
            issues.append(f"{table}: {len(rows)} rows is more than the {MAX_ROWS_PER_TABLE} a demonstration needs")
            rows = rows[:MAX_ROWS_PER_TABLE]
        spec = tables[name]
        ids = [r.get("id") for r in rows if "id" in r]
        if ids and ids != list(range(1, len(rows) + 1)):
            issues.append(f"{table}: leave `id` out — ids are assigned 1..{len(rows)} in order, and the ids "
                          "returned do not match that")
        columns = [c for c in dict.fromkeys(k for r in rows for k in r) if c != "id"]
        unknown = [c for c in columns if c.lower() not in spec]
        if unknown:
            issues.append(f"{table}: column(s) {', '.join(unknown)} do not exist in its CREATE TABLE "
                          f"(columns: {', '.join(spec)})")
            columns = [c for c in columns if c.lower() in spec]
        missing = [c for c, required in spec.items() if required and c not in {x.lower() for x in columns}]
        if missing:
            issues.append(f"{table}: NOT NULL column(s) {', '.join(missing)} are never filled")
        holes = {c: sum(1 for r in rows if r.get(c) is None) for c in columns
                 if spec.get(c.lower()) and any(r.get(c) is None for r in rows)}
        for c, n in holes.items():
            issues.append(f"{table}.{c} is NOT NULL but {n} row(s) leave it None")
        if not columns:
            continue
        for start in range(0, len(rows), _CHUNK):
            chunk = rows[start:start + _CHUNK]
            tuples = ",\n".join("  (" + ", ".join(_sql_value(r.get(c)) for c in columns) + ")" for r in chunk)
            out.append(f"INSERT INTO {name} ({', '.join(c.lower() for c in columns)}) VALUES\n{tuples};")
    return "\n".join(out) + ("\n" if out else ""), issues


_ARRIVAL = re.compile(r"^(created|arriv|opened|submitted|received|started|reported|logged)|^date$|_date$", re.I)


_EVENT_TABLE = re.compile(r"(history|log|audit|entry|entries|event|events|transaction|movement)s?$", re.I)
_VOLUME_ROW = re.compile(r"(?m)^\s*([A-Za-z][A-Za-z ]{2,30}?)(?:\s*\([^)|]*\))?\s*\|\s*(?:at least|minimum|min\.?|>=|≥)\s*(\d+)", re.I)
_DATEISH = re.compile(r"^\d{4}-\d{2}-\d{2}")


def _texty(values: list[Any]) -> bool:
    """Prose, not timestamps: an ISO date is a 25-character string that repeats honestly."""
    strings = [v for v in values if isinstance(v, str)]
    if not strings or len(strings) < len(values) * 0.8:
        return False
    if sum(1 for v in strings if _DATEISH.match(v)) > len(strings) * 0.5:
        return False
    # Prose only: job titles, models and plan names repeat honestly; ticket
    # subjects and bodies copied five times do not.
    return sum(len(v) for v in strings) / len(strings) >= 30


def quality_issues(rows_by_table: dict[str, list[dict[str, Any]]], criteria: list[str],
                   tables: dict[str, dict[str, bool]] | None = None,
                   derived: set[tuple[str, str]] | None = None) -> list[str]:
    """Is this data a demonstration someone would believe?

    `tables` (checks._table_columns) says which columns are optional: an optional
    reference that every row fills leaves the flow that fills it nothing to do.
    """
    issues: list[str] = []
    counts = {str(t).lower(): len(r) for t, r in rows_by_table.items() if isinstance(r, list)}
    for table, rows in rows_by_table.items():
        if not isinstance(rows, list) or len(rows) < 12:
            continue
        keys = dict.fromkeys(k for r in rows if isinstance(r, dict) for k in r)
        spec = (tables or {}).get(str(table).lower(), {})
        if len(rows) >= 20:
            for key in keys:
                values = [r.get(key) for r in rows if isinstance(r, dict)]
                strings = [v for v in values if isinstance(v, str)]
                if len(strings) == len(values) and strings and sum(len(s) for s in strings) / len(strings) <= 20:
                    distinct = {s.strip().lower() for s in strings}
                    if 1 < len(distinct) <= 12:
                        top = max(sum(1 for s in strings if s.strip().lower() == d) for d in distinct)
                        # Two values split 80/20 is often the brief's own ask (48 Residential,
                        # 12 Business); only a lopsided binary column is suspicious.
                        if top > len(strings) * (0.9 if len(distinct) == 2 else 0.8):
                            issues.append(f"{table}.{key}: {top} of {len(strings)} rows share one value — "
                                          "give every state a believable share so each screen has rows to show")
                    elif len(distinct) == 1 and key.lower() in ("status", "state", "stage", "priority", "severity"):
                        issues.append(f"{table}.{key}: every row is '{strings[0]}' — represent every allowed value")
                # Only a live holder reference: a history, log or audit row always names its
                # employee, and a seat or ticket without one is the state a flow acts on.
                if (key.lower().endswith("_id") and key.lower() in spec and not spec[key.lower()]
                        and not _EVENT_TABLE.search(str(table))):
                    empty = sum(1 for v in values if v is None)
                    if empty == 0:
                        issues.append(f"{table}.{key} is optional but set on every row — leave it None on a real "
                                      "share (10-40%) so the flow that sets it has something to act on")
        for key in keys:
            if (str(table).lower(), key) in (derived or set()):
                continue  # a look-up or a generated name repeats honestly
            values = [r.get(key) for r in rows if isinstance(r, dict)]
            if not _texty(values):
                continue
            distinct = len({str(v).strip().lower() for v in values})
            # Thirty distinct subjects reused over 150 rows is what a catalogue produces
            # and what a real queue looks like; six copies of six titles is not.
            if distinct < max(6, min(30, len(values) * 0.35)):
                issues.append(f"{table}.{key}: only {distinct} distinct values across {len(values)} rows — "
                              "write a catalogue of 30+ distinct, realistic entries and vary the wording; "
                              "only deliberate near-duplicate clusters should share a subject")
            most = max((sum(1 for v in values if str(v).strip().lower() == x) for x in
                        {str(v).strip().lower() for v in values}), default=0)
            if most > max(6, len(values) * 0.2):
                issues.append(f"{table}.{key}: one value appears {most} times in {len(values)} rows")
        for key in keys:
            # Only the column that says when a row came into being: a triage or
            # resolution time clustering in the last few days is how real queues look.
            if not _ARRIVAL.search(key):
                continue
            days = {str(r.get(key))[:10] for r in rows if isinstance(r, dict) and r.get(key)}
            if len(rows) >= 20 and len(days) < 5:
                issues.append(f"{table}.{key}: {len(rows)} rows fall on only {len(days)} distinct day(s) — "
                              "spread them over the period the brief describes")
    wanted: list[tuple[str, str]] = []
    for crit in criteria:
        wanted += [(n, noun) for n, noun in _AT_LEAST.findall(str(crit))]
        # A volume table in a requirements document: "Employees | at least 120 | ..."
        wanted += [(n, noun) for noun, n in _VOLUME_ROW.findall(str(crit))]
    for n, noun in dict.fromkeys(wanted):
        if True:
            need = int(n)
            word = noun.strip().lower().replace("-", "_").replace(" ", "_")
            if need < 5 or word in _NOT_DATA:
                continue
            table = None
            for cand in dict.fromkeys([word, word.split("_")[-1]]):
                stems = {cand, cand.rstrip("s"), cand[:-3] + "y" if cand.endswith("ies") else cand,
                         cand[:-2] if cand.endswith("es") else cand}
                table = next((t for t in counts if t in stems or t.rstrip("s") in stems), None)
                if table is None:
                    table = next((t for t in counts if any(s and (s in t or t in s) for s in stems if len(s) > 3)), None)
                if table is not None:
                    break
            if table is None:
                continue
            if counts[table] < need:
                issues.append(f"the brief asks for at least {need} {noun.strip().lower()}; the spec produces "
                              f"{counts[table]} rows for `{table}` — raise its count to {need} or more")
    return list(dict.fromkeys(issues))


def fill_required(rows_by_table: dict[str, list[dict[str, Any]]],
                  tables: dict[str, dict[str, bool]]) -> list[str]:
    """Fill NOT NULL gaps in place, so a nearly-right data set still loads.

    Used only on the last attempt: 29 employees without an email once made
    Postgres reject the whole seed, and the app opened with no data at all.
    Returns notes on what was filled.
    """
    notes: list[str] = []
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    for table, rows in rows_by_table.items():
        spec = tables.get(str(table).lower(), {})
        if not isinstance(rows, list):
            continue
        for col, required in spec.items():
            if not required:
                continue
            holes = [r for r in rows if isinstance(r, dict) and r.get(col) is None]
            if not holes:
                continue
            for i, r in enumerate(holes):
                name = r.get("full_name") or r.get("name") or " ".join(
                    str(r.get(k)) for k in ("first_name", "last_name") if r.get(k)) or f"{table} {i + 1}"
                c = col.lower()
                if "email" in c:
                    local = re.sub(r"[^a-z]+", ".", str(name).lower()).strip(".") or f"user{i + 1}"
                    r[col] = f"{local}@example.com"
                elif c.endswith(("_at", "_date", "date")) or c in ("created", "updated"):
                    r[col] = now.isoformat()
                elif c.endswith(("_id", "count", "qty", "quantity", "seats", "cost", "price", "amount", "total")):
                    r[col] = 0 if not c.endswith("_id") else 1
                else:
                    r[col] = "Unspecified"
            notes.append(f"{table}.{col}: filled {len(holes)} empty required value(s)")
    return notes


def strip_seed_section(sql: str) -> str:
    i = sql.find(SEED_MARKER)
    return sql if i < 0 else sql[:i].rstrip() + "\n"


AS_OF = "-- demonstration data as of "
_AS_OF_LINE = re.compile(r"^-- demonstration data as of (\d{4}-\d{2}-\d{2})[ \t]*$", re.M)


def seed_as_of(run_id: str) -> dt.date | None:
    """The day this workspace's demonstration data is as of, or None when it has none.

    Every date in the data was written relative to the day it was generated: an invoice "due in
    nine days", a requisition "raised yesterday". That day is written at the head of the seed
    section, and an application is told it at every deployment (deployment.write_app_env) so its
    figures read the same next month. For a workspace seeded before the day was written down, it
    is the day the kept copy of the seed was last written, which only generating the data does.
    """
    root = workspace_path(run_id)
    path = root / "db" / "init.sql"
    if path.is_file():
        sql = path.read_text(encoding="utf-8", errors="replace")
        i = sql.find(SEED_MARKER)
        if i < 0:
            return None
        found = _AS_OF_LINE.search(sql, i)
        if found:
            try:
                return dt.date.fromisoformat(found.group(1))
            except ValueError:
                pass
    keep = root / SEED_SQL
    if keep.is_file() and keep.stat().st_size:
        return dt.datetime.fromtimestamp(keep.stat().st_mtime, dt.timezone.utc).date()
    return None


def stamp_as_of(run_id: str) -> str:
    """Write the day down in a seed section that lacks it. Returns the day written, or ''."""
    root = workspace_path(run_id)
    path = root / "db" / "init.sql"
    if not path.is_file():
        return ""
    sql = path.read_text(encoding="utf-8", errors="replace")
    i = sql.find(SEED_MARKER)
    day = seed_as_of(run_id)
    if i < 0 or day is None or _AS_OF_LINE.search(sql, i) or not sql[i + len(SEED_MARKER):].strip():
        return ""
    head = i + len(SEED_MARKER)
    line = AS_OF + day.isoformat()
    path.write_text(sql[:head] + "\n" + line + sql[head:], encoding="utf-8", newline="\n")
    keep = root / SEED_SQL
    if keep.is_file():
        keep.write_text(line + "\n" + keep.read_text(encoding="utf-8", errors="replace"), encoding="utf-8", newline="\n")
    return day.isoformat()


def write_seed_section(run_id: str, seed_sql: str, as_of: dt.date | None = None) -> None:
    """Replace the platform's section of db/init.sql with these statements, and keep them.

    `as_of` is the day the rows' dates were written relative to (today, when not given); it is
    written at the head of the section. Statements that already say their day keep it.
    """
    root = workspace_path(run_id)
    path = root / "db" / "init.sql"
    base = strip_seed_section(path.read_text(encoding="utf-8", errors="replace")) if path.is_file() else ""
    if seed_sql.strip() and (as_of is not None or not _AS_OF_LINE.search(seed_sql)):
        seed_sql = AS_OF + (as_of or dt.date.today()).isoformat() + "\n" + _AS_OF_LINE.sub("", seed_sql).lstrip("\n")
    path.write_text(base.rstrip() + "\n\n" + SEED_MARKER + "\n" + seed_sql, encoding="utf-8", newline="\n")
    keep = root / SEED_SQL
    keep.parent.mkdir(exist_ok=True)
    if seed_sql.strip():
        keep.write_text(seed_sql, encoding="utf-8", newline="\n")
    elif keep.exists():
        keep.unlink()


def kept_seed(run_id: str) -> str:
    """The platform's seed statements for this workspace, or '' when there are none."""
    keep = workspace_path(run_id) / SEED_SQL
    return keep.read_text(encoding="utf-8", errors="replace") if keep.is_file() else ""


def reapply_seed(run_id: str, proposed_sql: str) -> tuple[str, list[str]]:
    """A story's init.sql with the platform's seed section put back, whole.

    A story once returned init.sql with five tickets of its own where the
    foundation had seeded 150: its rewrite kept the tables and replaced the
    data. The seeded tables' rows are the platform's; a story's own INSERTs
    into them are dropped and the kept section appended. Returns the SQL and
    notes on what was dropped.
    """
    seed = kept_seed(run_id)
    if not seed.strip():
        return proposed_sql, []
    from .interface import _inserts_by_table, _sql_statements
    seeded = set(_inserts_by_table(seed))
    body = strip_seed_section(proposed_sql)
    kept: list[str] = []
    dropped: dict[str, int] = {}
    for statement in _sql_statements(body):
        head = _INSERT_HEAD.match(statement[_LEADING_NOISE.match(statement).end():])
        table = head.group(1).lower() if head else None
        if table in seeded:
            dropped[table] = dropped.get(table, 0) + 1
            continue
        kept.append(statement)
    notes = [f"db/init.sql: its {n} INSERT(s) into `{t}` were dropped; that table's rows are the platform's "
             "demonstration data, which was put back whole" for t, n in sorted(dropped.items())]
    return "\n".join(kept).rstrip() + "\n\n" + SEED_MARKER + "\n" + seed, notes


def tables_in(run_id: str) -> dict[str, dict[str, bool]]:
    path = workspace_path(run_id) / "db" / "init.sql"
    if not path.is_file():
        return {}
    return _table_columns(strip_seed_section(path.read_text(encoding="utf-8", errors="replace")))


SEED_OUTPUT = ".poiesis/seed.json"
# The rendered seed statements, kept beside the workspace so a story's rewrite
# of init.sql can never thin them: they are put back after every write.
SEED_SQL = ".poiesis/seed.sql"
# The rows go to a file, not stdout: the sandbox keeps only the tail of stdout,
# and 150 tickets of prose are longer than that.
_RUNNER = (
    "mkdir -p .poiesis && python - <<'PY'\n"
    "import json, sys\n"
    "sys.path.insert(0, 'db')\n"
    "import seed\n"
    "data = seed.rows()\n"
    f"json.dump(data, open('{SEED_OUTPUT}', 'w'), default=str)\n"
    "print('POIESIS_SEED_OK')\n"
    "PY"
)


async def run_seed_script(run_id: str, timeout: int = 120) -> tuple[dict[str, list[dict[str, Any]]] | None, str]:
    """Run db/seed.py in the sandbox. Returns (rows by table, error text)."""
    out_path = workspace_path(run_id) / SEED_OUTPUT
    if out_path.exists():
        out_path.unlink()
    result: ExecResult = await run_in_sandbox(run_id, _RUNNER, timeout=timeout, network=False)
    if result.timed_out:
        return None, f"{SEED_SCRIPT} did not finish within {timeout}s — it must run in seconds"
    if not result.ok or "POIESIS_SEED_OK" not in result.stdout or not out_path.is_file():
        err = (result.stderr or result.stdout).strip()
        lines = [l for l in err.splitlines() if l.strip()][-12:]
        return None, f"{SEED_SCRIPT} failed:\n" + "\n".join(lines)
    try:
        data = json.loads(out_path.read_text(encoding="utf-8", errors="replace"))
    except json.JSONDecodeError as exc:
        return None, f"{SEED_SCRIPT} produced something rows() could not be read from: {exc}"
    finally:
        out_path.unlink(missing_ok=True)
    if not isinstance(data, dict):
        return None, f"{SEED_SCRIPT}: rows() must return a dict of table -> list of rows"
    return data, ""


def summary(rows_by_table: dict[str, list[dict[str, Any]]]) -> str:
    parts = [f"{t} ({len(r)})" for t, r in rows_by_table.items() if isinstance(r, list) and r]
    return ", ".join(parts) or "no rows"


_TABLENAME = re.compile(r"__tablename__\s*=\s*['\"]([A-Za-z_]\w*)['\"]")


def model_tables(models_py: str) -> list[str]:
    return _TABLENAME.findall(models_py)
