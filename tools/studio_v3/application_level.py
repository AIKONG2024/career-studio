"""지원할 곳마다 사용자가 직접 고른 신입·경력 구분."""

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS target_application (
    target_id TEXT NOT NULL PRIMARY KEY REFERENCES targets(id) ON DELETE CASCADE,
    application_level TEXT NOT NULL CHECK (application_level IN ('entry', 'experienced'))
);
"""


def validate(value) -> str:
    if not isinstance(value, str) or value not in ("", "entry", "experienced"):
        raise ValueError("지원 구분은 미정, 신입, 경력 중 하나를 골라 주세요.")
    return value


def write(conn, target_id: str, level: str) -> None:
    level = validate(level)
    if not level:
        conn.execute("DELETE FROM target_application WHERE target_id = ?", (target_id,))
        return
    conn.execute(
        "INSERT INTO target_application(target_id, application_level) VALUES(?, ?) "
        "ON CONFLICT(target_id) DO UPDATE SET application_level=excluded.application_level",
        (target_id, level),
    )
