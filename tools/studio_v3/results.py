"""지원 결과와 면접 날짜(DB 의 target_results 표). 단계(stage)의 뜻은 건드리지 않는다.

targets 에 칸을 더하지 않고 표를 따로 두는 까닭: 옛 판이 저장해도 지워지지 않고, 지원할 곳을 지우면
외래 키로 함께 지워지며, DB 판(user_version)을 올리지 않아도 된다."""
import datetime
import re

RESULTS = ("제출", "서류 합격", "면접", "최종 합격", "불합격")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS target_results (
    target_id TEXT PRIMARY KEY REFERENCES targets(id) ON DELETE CASCADE,
    result TEXT NOT NULL DEFAULT '',
    interview_date TEXT NOT NULL DEFAULT ''
);
"""


def clean(result, interview_date):
    result = str(result or "").strip()
    day = str(interview_date or "").strip()
    if result and result not in RESULTS:
        raise ValueError("지원 결과는 %s 가운데에서 골라 주세요." % " · ".join(RESULTS))
    if day:
        try:
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
                raise ValueError
            datetime.date.fromisoformat(day)
        except ValueError:
            raise ValueError("면접 날짜는 2026-03-05 같은 모양으로 넣어 주세요.")
    return result, day


def write(conn, target_id: str, result, interview_date) -> None:
    result, day = clean(result, interview_date)
    if not result and not day:
        conn.execute("DELETE FROM target_results WHERE target_id = ?", (target_id,))
        return
    conn.execute(
        "INSERT INTO target_results(target_id, result, interview_date) VALUES(?, ?, ?) "
        "ON CONFLICT(target_id) DO UPDATE SET result=excluded.result, interview_date=excluded.interview_date",
        (target_id, result, day),
    )


def read_all(conn) -> dict:
    return {
        r["target_id"]: {"result": r["result"], "interview_date": r["interview_date"]}
        for r in conn.execute("SELECT target_id, result, interview_date FROM target_results")
    }
