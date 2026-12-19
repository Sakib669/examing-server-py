"""Live API checks for the hybrid FastAPI server (mirrors fullstack verify-wave3)."""

import asyncio
import io
import os
import sys
import time
from pathlib import Path

import httpx
from PIL import Image
from sqlalchemy import delete, func, select, text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.redis import get_redis
from app.core.security import sign_payload
from app.db.session import SessionLocal, engine
from app.models.admin import AdminUser
from app.models.analytics import DailyStats
from app.models.exam import ExamPaper, ExamSection, ExamSectionGroup
from app.models.imports import ImportBatch, MediaAsset
from app.models.institution import Institution
from app.models.question import Question, QuestionRevision
from app.models.report import QuestionReport

BASE_URL = os.environ.get("VERIFY_BASE_URL", "http://127.0.0.1:8000")
ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "").lower()
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
CRON_SECRET = os.environ.get("CRON_SECRET", "")
EXAM_HMAC_SECRET = os.environ.get("EXAM_HMAC_SECRET", "")
if not all([ADMIN_EMAIL, ADMIN_PASSWORD, CRON_SECRET, EXAM_HMAC_SECRET]):
    print("Set ADMIN_EMAIL, ADMIN_PASSWORD, CRON_SECRET, EXAM_HMAC_SECRET in env")
    sys.exit(1)

passed = 0


def check(name: str, condition: object, detail: object = "") -> None:
    global passed
    if not condition:
        print(f"FAIL: {name}", detail)
        raise SystemExit(1)
    passed += 1
    print(f"ok {passed} - {name}")


stamp = int(time.time() * 1000)
RUN_IP = f"10.{(stamp >> 16) % 250 + 1}.{(stamp >> 8) % 250 + 1}.{stamp % 250 + 1}"
client = httpx.Client(
    base_url=BASE_URL,
    headers={"x-forwarded-for": RUN_IP, "user-agent": "VerifyBot/1.0 (Linux)"},
    timeout=20,
)
viewer_email = f"viewer-{stamp}@verify.local"
viewer_password = "ViewerPass#2026"
import_key_fail = f"verify-fail-retry-{stamp}"
import_key_denied = f"denied-import-{stamp}"
gst_paper_id = None
imported_paper_id = None
uploaded_storage_keys: list[str] = []
media_id = None
question_ids: dict[str, int] = {}


def call(method: str, path: str, **kwargs):
    client.cookies.clear()
    return client.request(method, path, **kwargs)


def extract_cookie(response: httpx.Response) -> str:
    set_cookie = response.headers.get("set-cookie")
    if not set_cookie:
        return ""
    return set_cookie.split(";")[0]


def login(email: str, password: str):
    res = call("POST", "/api/v1/admin/auth/login", json={"email": email, "password": password})
    return res, extract_cookie(res)


async def db_setup() -> None:
    global gst_paper_id
    async with SessionLocal() as db:
        gst = await db.scalar(select(Institution).where(Institution.slug == "gst"))
        assert gst is not None
        paper = ExamPaper(
            institution_id=gst.id,
            unit_or_group="Verify GST",
            session_label="2021-22",
            shift_label=f"V{stamp}",
            mcq_duration_minutes=30,
            total_printed_questions=1,
            max_answerable_questions=1,
            total_mcq_marks=1,
            status="PUBLISHED",
        )
        db.add(paper)
        await db.commit()
        gst_paper_id = paper.id
    await get_redis().delete(f"examing:rl:admin-login:{RUN_IP}")


def make_png() -> bytes:
    image = Image.new("RGB", (4, 4), (15, 118, 110))
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


async def main() -> None:
    global imported_paper_id, media_id

    # --- Health ---
    health = call("GET", "/api/v1/health")
    check("health 200 status ok", health.status_code == 200 and health.json().get("status") == "ok", health.text)

    # --- Institutions ---
    admission = call("GET", "/api/v1/institutions?category=ADMISSION")
    check(
        "admission institutions returned",
        admission.status_code == 200 and len(admission.json()["items"]) >= 16,
        admission.text[:400],
    )
    check(
        "institution card has shortCode and paperCount",
        any(i["slug"] == "du" and i["shortCode"] == "DU" and i["paperCount"] >= 1 for i in admission.json()["items"]),
    )
    hsc = call("GET", "/api/v1/institutions?category=HSC")
    check("HSC boards returned", hsc.status_code == 200 and len(hsc.json()["items"]) == 9, hsc.text[:300])
    bad_category = call("GET", "/api/v1/institutions?category=NOPE")
    check(
        "invalid category rejected",
        bad_category.status_code == 400 and bad_category.json()["error"]["code"] == "VALIDATION_ERROR",
    )

    # --- Timeline + cluster timeline ---
    ju_timeline = call("GET", "/api/v1/institutions/ju/papers?limit=1")
    check(
        "JU timeline returns own paper",
        ju_timeline.status_code == 200
        and len(ju_timeline.json()["papers"]) == 1
        and ju_timeline.json()["papers"][0]["id"] == 2,
        ju_timeline.text[:500],
    )
    jnu_timeline = call("GET", "/api/v1/institutions/jnu/papers")
    check(
        "JnU timeline includes GST cluster paper in membership range",
        jnu_timeline.status_code == 200
        and any(m["clusterSlug"] == "gst" for m in jnu_timeline.json()["memberships"])
        and any(
            p["id"] == gst_paper_id and (p.get("viaCluster") or {}).get("slug") == "gst"
            for p in jnu_timeline.json()["papers"]
        ),
        jnu_timeline.text[:500],
    )
    missing_inst = call("GET", "/api/v1/institutions/no-such/papers")
    check("unknown institution 404", missing_inst.status_code == 404)
    bad_cursor = call("GET", "/api/v1/institutions/ju/papers?cursor=not-a-cursor")
    check(
        "bad cursor rejected",
        bad_cursor.status_code == 400 and bad_cursor.json()["error"]["code"] == "INVALID_CURSOR",
    )

    # --- Stats daily ---
    stats = call("GET", "/api/v1/stats/daily")
    check(
        "daily stats counts visitor",
        stats.status_code == 200
        and len(stats.json()["date"]) == 10
        and stats.json()["date"][4] == "-"
        and stats.json()["uniqueVisitors"] >= 1,
        stats.text,
    )

    # --- Start & submit: selection rules ---
    missing_electives = call(
        "POST",
        "/api/v1/papers/1/start",
        json={"applicantStream": "SCIENCE", "selectedSectionIds": [19, 20, 21]},
    )
    check(
        "missing elective pick rejected",
        missing_electives.status_code == 400
        and missing_electives.json()["error"]["code"] == "INVALID_SELECTION",
        missing_electives.text,
    )
    too_many = call(
        "POST",
        "/api/v1/papers/1/start",
        json={"applicantStream": "SCIENCE", "selectedSectionIds": [19, 20, 21, 22, 23]},
    )
    check("too many electives rejected", too_many.status_code == 400)
    unknown_section = call(
        "POST",
        "/api/v1/papers/1/start",
        json={"applicantStream": "SCIENCE", "selectedSectionIds": [19, 20, 21, 999999]},
    )
    check(
        "unknown section rejected",
        unknown_section.status_code == 400
        and unknown_section.json()["error"]["code"] == "INVALID_SELECTION",
    )

    du_start = call(
        "POST",
        "/api/v1/papers/1/start",
        json={"applicantStream": "SCIENCE", "selectedSectionIds": [19, 20, 21, 22]},
    )
    check(
        "DU start returns selected sections without answer key",
        du_start.status_code == 200
        and len(du_start.json()["sections"]) == 4
        and any(s["id"] == 21 for s in du_start.json()["sections"])
        and "correctKey" not in du_start.text
        and "solutions" not in du_start.text,
        du_start.text[:500],
    )
    check(
        "start token is signed payload",
        len(du_start.json()["attempt"]["token"].split(".")) == 2,
    )

    # --- JU grading 1.125 / -0.200 ---
    ju_start = call(
        "POST",
        "/api/v1/papers/2/start",
        json={"applicantStream": "SCIENCE", "selectedSectionIds": [25, 26, 27, 28, 29, 30]},
    )
    check("JU start 200", ju_start.status_code == 200, ju_start.text[:300])
    check(
        "JU start has no correctKey",
        "correctKey" not in ju_start.text and "solutions" not in ju_start.text,
    )
    ju_token = ju_start.json()["attempt"]["token"]
    check(
        "JU start exposes 3 served questions",
        sum(len(s["questions"]) for s in ju_start.json()["sections"]) == 3,
    )
    ju_submit = call(
        "POST",
        "/api/v1/papers/2/submit",
        json={
            "token": ju_token,
            "answers": [
                {"questionId": 18, "selectedKey": "ক"},
                {"questionId": 19, "selectedKey": "গ"},
            ],
        },
    )
    check("JU submit 200", ju_submit.status_code == 200, ju_submit.text[:400])
    summary = ju_submit.json()["summary"]
    check(
        "JU correct=1 wrong=1 unanswered=1",
        summary["correct"] == 1 and summary["wrong"] == 1 and summary["unanswered"] == 1,
        summary,
    )
    check(
        "JU raw score 0.925 (integer thousandths)",
        summary["rawScore"] == 0.925 and summary["netScore"] == 0.925,
        summary,
    )
    check("JU percentage 1.03", summary["percentage"] == 1.03, summary)
    check(
        "JU submit returns correctKey and solutions",
        "correctKey" in ju_submit.text
        and isinstance(ju_submit.json()["sections"][0]["questions"][0]["solutions"], list),
    )
    resolved_q = next(
        q for s in ju_submit.json()["sections"] for q in s["questions"] if q["questionId"] == 18
    )
    check("JU question 18 solution present", len(resolved_q["solutions"]) >= 1, resolved_q)

    ju_replay = call("POST", "/api/v1/papers/2/submit", json={"token": ju_token, "answers": []})
    check(
        "replay blocked with 409",
        ju_replay.status_code == 409 and ju_replay.json()["error"]["code"] == "ALREADY_SUBMITTED",
        ju_replay.text,
    )

    bad_start = call(
        "POST",
        "/api/v1/papers/2/start",
        json={"applicantStream": "SCIENCE", "selectedSectionIds": [25, 26, 27, 28, 29, 30]},
    )
    bad_key_submit = call(
        "POST",
        "/api/v1/papers/2/submit",
        json={"token": bad_start.json()["attempt"]["token"], "answers": [{"questionId": 18, "selectedKey": "zz"}]},
    )
    check(
        "invalid option key rejected",
        bad_key_submit.status_code == 400 and bad_key_submit.json()["error"]["code"] == "INVALID_ANSWER",
        bad_key_submit.text,
    )
    outside_submit = call(
        "POST",
        "/api/v1/papers/2/submit",
        json={"token": bad_start.json()["attempt"]["token"], "answers": [{"questionId": 999999, "selectedKey": "ক"}]},
    )
    check(
        "answer outside attempt rejected",
        outside_submit.status_code == 400 and outside_submit.json()["error"]["code"] == "INVALID_ANSWER",
    )
    ju_token_real = ju_start.json()["attempt"]["token"]
    tampered = ju_token_real[:-2] + "xx"
    tampered_submit = call("POST", "/api/v1/papers/2/submit", json={"token": tampered, "answers": []})
    check(
        "tampered token rejected",
        tampered_submit.status_code == 400 and tampered_submit.json()["error"]["code"] == "INVALID_TOKEN",
    )

    expired_payload = {
        "v": 1,
        "paperId": 4,
        "startedAt": int(time.time() * 1000) - 10_000,
        "expiresAt": int(time.time() * 1000) - 5_000,
        "shuffleSeed": "abc",
        "applicantStream": "SCIENCE",
        "candidateType": "FIRST_TIMER",
        "lockedSections": [{"sectionId": 36, "questionIds": [25, 26]}],
    }
    expired_token = sign_payload(expired_payload, EXAM_HMAC_SECRET)
    expired_submit = call("POST", "/api/v1/papers/4/submit", json={"token": expired_token, "answers": []})
    check(
        "expired token rejected",
        expired_submit.status_code == 400 and expired_submit.json()["error"]["code"] == "TOKEN_EXPIRED",
        expired_submit.text,
    )

    # --- Medical penalties ---
    med_answers = [
        {"questionId": 21, "selectedKey": "ক"},
        {"questionId": 22, "selectedKey": "খ"},
        {"questionId": 24, "selectedKey": "ক"},
    ]
    for candidate_type, expected_penalty, expected_net in [
        ("FIRST_TIMER", 0, 1.75),
        ("SECOND_TIMER", 3, -1.25),
        ("ADMITTED_SECOND_TIMER", 5, -3.25),
    ]:
        start = call(
            "POST",
            "/api/v1/papers/3/start",
            json={
                "applicantStream": "SCIENCE",
                "candidateType": candidate_type,
                "selectedSectionIds": [31, 32, 33, 34, 35],
            },
        )
        submit = call(
            "POST",
            "/api/v1/papers/3/submit",
            json={"token": start.json()["attempt"]["token"], "answers": med_answers},
        )
        s = submit.json()["summary"]
        check(
            f"Medical {candidate_type}: raw 1.75 penalty {expected_penalty} net {expected_net}",
            submit.status_code == 200
            and s["rawScore"] == 1.75
            and s["penalty"] == expected_penalty
            and s["netScore"] == expected_net
            and s["passed"] is False,
            submit.text[:500],
        )

    # --- Practice ---
    practice1 = call("GET", "/api/v1/papers/2/practice?limit=2")
    check(
        "practice page returns answers and cursor",
        practice1.status_code == 200
        and len(practice1.json()["items"]) == 2
        and practice1.json()["nextCursor"]
        and "correctKey" in practice1.json()["items"][0],
        practice1.text[:400],
    )
    cursor = practice1.json()["nextCursor"]
    practice2 = call("GET", "/api/v1/papers/2/practice", params={"limit": 2, "cursor": cursor})
    check(
        "practice second page is different",
        practice2.status_code == 200
        and practice2.json()["items"][0]["id"] != practice1.json()["items"][0]["id"],
    )
    practice_missing = call("GET", "/api/v1/papers/99999/practice")
    check("practice unknown paper 404", practice_missing.status_code == 404)

    # --- Public report ---
    report = call(
        "POST",
        "/api/v1/reports",
        json={"questionId": 18, "issueType": "TYPO", "note": "verify report"},
    )
    check(
        "public report created",
        report.status_code == 201 and report.json()["status"] == "OPEN",
        report.text,
    )
    bad_report = call("POST", "/api/v1/reports", json={"questionId": 18, "issueType": "NOPE"})
    check("bad report rejected", bad_report.status_code == 400)

    # --- Cron auth & flush ---
    cron_no_auth = call("GET", "/api/v1/cron/cleanup-orphans")
    check("cron requires secret", cron_no_auth.status_code == 401)
    cron_cleanup = call(
        "GET", "/api/v1/cron/cleanup-orphans", headers={"authorization": f"Bearer {CRON_SECRET}"}
    )
    check(
        "cron cleanup works",
        cron_cleanup.status_code == 200 and isinstance(cron_cleanup.json().get("purged"), int),
        cron_cleanup.text,
    )
    cron_flush = call(
        "GET", "/api/v1/cron/flush-daily-stats", headers={"authorization": f"Bearer {CRON_SECRET}"}
    )
    check(
        "cron flush returns today row",
        cron_flush.status_code == 200
        and len(cron_flush.json()["items"]) >= 1
        and cron_flush.json()["items"][0]["uniqueVisitors"] >= 1,
        cron_flush.text,
    )
    async with SessionLocal() as db:
        from datetime import date

        stored_today = await db.get(DailyStats, date.fromisoformat(stats.json()["date"]))
        check(
            "daily_stats row persisted",
            stored_today is not None and stored_today.unique_visitors >= 1,
        )

    # --- Admin auth ---
    bad_login, _ = login(ADMIN_EMAIL, "wrong-password-123")
    check(
        "bad admin login 401",
        bad_login.status_code == 401 and bad_login.json()["error"]["code"] == "INVALID_CREDENTIALS",
        bad_login.text,
    )
    super_login, super_cookie = login(ADMIN_EMAIL, ADMIN_PASSWORD)
    set_cookie = super_login.headers.get("set-cookie", "")
    check(
        "super admin login sets HttpOnly SameSite=Strict cookie",
        super_login.status_code == 200
        and "HttpOnly" in set_cookie
        and "SameSite=Strict" in set_cookie
        and super_cookie.startswith("examing_admin="),
        set_cookie,
    )
    check(
        "login response hides passwordHash",
        "passwordHash" not in super_login.text and "argon2" not in super_login.text,
    )
    me = call("GET", "/api/v1/admin/auth/me", cookies={"examing_admin": super_cookie.split("=", 1)[1]})
    check(
        "me returns super admin",
        me.status_code == 200
        and me.json()["admin"]["role"] == "SUPER_ADMIN"
        and me.json()["admin"]["email"] == ADMIN_EMAIL,
        me.text,
    )
    me_no_cookie = call("GET", "/api/v1/admin/auth/me")
    check("me without cookie 401", me_no_cookie.status_code == 401)
    auth_cookies = {"examing_admin": super_cookie.split("=", 1)[1]}

    # --- Team & instant revocation ---
    team_create = call(
        "POST",
        "/api/v1/admin/team",
        cookies=auth_cookies,
        json={
            "email": viewer_email,
            "name": "Verify Viewer",
            "password": viewer_password,
            "role": "VIEWER",
            "canRead": True,
            "canWrite": False,
            "canDelete": False,
        },
    )
    check(
        "super admin creates viewer",
        team_create.status_code == 201 and team_create.json()["admin"]["role"] == "VIEWER",
        team_create.text,
    )
    viewer_id = team_create.json()["admin"]["id"]
    check("team create hides password", "passwordHash" not in team_create.text)
    viewer_login, viewer_cookie = login(viewer_email, viewer_password)
    check("viewer login works", viewer_login.status_code == 200, viewer_login.text)
    viewer_cookies = {"examing_admin": viewer_cookie.split("=", 1)[1]}
    viewer_team = call("GET", "/api/v1/admin/team", cookies=viewer_cookies)
    check("viewer can read team", viewer_team.status_code == 200)
    viewer_create = call(
        "POST",
        "/api/v1/admin/team",
        cookies=viewer_cookies,
        json={"email": f"x-{stamp}@verify.local", "name": "X", "password": "Password#123", "role": "EDITOR"},
    )
    check("viewer cannot create team member (403)", viewer_create.status_code == 403, viewer_create.text)
    viewer_write = call(
        "PATCH", "/api/v1/admin/reports/999999", cookies=viewer_cookies, json={"status": "RESOLVED"}
    )
    check("viewer without canWrite forbidden (403)", viewer_write.status_code == 403, viewer_write.text)
    viewer_import = call(
        "POST",
        "/api/v1/admin/imports",
        cookies=viewer_cookies,
        json={"idempotencyKey": import_key_denied},
    )
    check("viewer without canWrite cannot import (403)", viewer_import.status_code == 403, viewer_import.text)

    viewer_update = call(
        "PATCH", "/api/v1/admin/team", cookies=auth_cookies, json={"adminId": viewer_id, "canWrite": True}
    )
    check(
        "permission update bumps sessionVersion",
        viewer_update.status_code == 200
        and viewer_update.json()["admin"]["sessionVersion"] == 2
        and viewer_update.json()["admin"]["canWrite"] is True,
        viewer_update.text,
    )
    old_viewer_me = call("GET", "/api/v1/admin/auth/me", cookies=viewer_cookies)
    check("old viewer cookie revoked instantly", old_viewer_me.status_code == 401)
    viewer_login2, _ = login(viewer_email, viewer_password)
    check(
        "viewer re-login picks up new permission",
        viewer_login2.status_code == 200 and viewer_login2.json()["admin"]["canWrite"] is True,
    )
    self_suspend = call(
        "PATCH",
        "/api/v1/admin/team",
        cookies=auth_cookies,
        json={"adminId": me.json()["admin"]["id"], "isSuspended": True},
    )
    check(
        "super admin cannot self-suspend",
        self_suspend.status_code == 400 and self_suspend.json()["error"]["code"] == "SELF_LOCKOUT",
    )

    # --- Media upload & dedupe ---
    png_bytes = make_png()
    media1 = call(
        "POST",
        "/api/v1/admin/media",
        cookies=auth_cookies,
        files={"file": ("tiny.png", png_bytes, "image/png")},
    )
    check(
        "media upload compresses to webp and returns url",
        media1.status_code == 201
        and media1.json()["asset"]["url"].endswith(".webp")
        and media1.json()["asset"]["status"] == "PENDING",
        media1.text,
    )
    media2 = call(
        "POST",
        "/api/v1/admin/media",
        cookies=auth_cookies,
        files={"file": ("tiny.png", png_bytes, "image/png")},
    )
    check(
        "media dedupe returns same asset",
        media2.status_code == 201 and media2.json()["asset"]["id"] == media1.json()["asset"]["id"],
    )
    media_id = media1.json()["asset"]["id"]
    uploaded_storage_keys.append(media1.json()["asset"]["storageKey"])
    media_url = media1.json()["asset"]["url"]

    # --- Crash-safe import: fail then retry same idempotency key ---
    import_base = {
        "idempotencyKey": import_key_fail,
        "institutionSlug": "dhaka-board",
        "unitOrGroup": "Verify Import",
        "sessionLabel": "2099-00",
        "shiftLabel": "T1",
        "examStage": "TEST",
        "targetGroups": ["SCIENCE"],
        "language": "BN",
        "mcqDurationMinutes": 10,
        "totalPrintedQuestions": 2,
        "maxAnswerableQuestions": 2,
        "totalMcqMarks": 2,
        "overallPassMark": 1,
        "hasWrittenPartSkipped": False,
        "sourceNoteBn": "Verification import",
        "sectionGroups": [
            {
                "titleBn": "যাচাই অংশ",
                "applicantStream": None,
                "ruleType": "MANDATORY",
                "pickCount": None,
                "sections": [
                    {
                        "subjectSlug": "physics",
                        "titleBn": "যাচাই পদার্থবিজ্ঞান",
                        "questionCount": 2,
                        "maxAnswerableCount": 1,
                        "marksPerQuestion": 1,
                        "negativeMark": 0.25,
                        "questions": [
                            {
                                "questionNo": 1,
                                "bodyText": "যাচাই প্রশ্ন এক",
                                "imageUrl": media_url,
                                "options": [
                                    {"key": "ক", "text": "এক"},
                                    {"key": "খ", "text": "দুই"},
                                ],
                                "correctKey": "খ",
                                "solutions": [
                                    {"methodType": "STANDARD", "titleBn": "মূল পদ্ধতি", "contentText": "$1+1=2$"},
                                    {"methodType": "SHORTCUT", "titleBn": "শর্টকাট", "contentText": "$2-1=1$"},
                                ],
                            },
                            {
                                "questionNo": 2,
                                "bodyText": "যাচাই প্রশ্ন দুই",
                                "options": [
                                    {"key": "ক", "text": "এক"},
                                    {"key": "খ", "text": "দুই"},
                                ],
                                "correctKey": "ক",
                                "solutions": [
                                    {"methodType": "STANDARD", "titleBn": "মূল পদ্ধতি", "contentText": "ব্যাখ্যা"}
                                ],
                            },
                        ],
                    }
                ],
            }
        ],
    }

    broken = {
        **import_base,
        "sectionGroups": [
            {
                **import_base["sectionGroups"][0],
                "sections": [
                    {**import_base["sectionGroups"][0]["sections"][0], "subjectSlug": "no-such-subject"}
                ],
            }
        ],
    }
    failed_import = call("POST", "/api/v1/admin/imports", cookies=auth_cookies, json=broken)
    check(
        "broken import rejected",
        failed_import.status_code == 400 and failed_import.json()["error"]["code"] == "INVALID_IMPORT",
        failed_import.text,
    )
    async with SessionLocal() as db:
        from app.models.institution import Institution as Inst

        failed_batch = await db.scalar(
            select(ImportBatch).where(ImportBatch.idempotency_key == import_key_fail)
        )
        check(
            "failed import batch saved as FAILED",
            failed_batch is not None and failed_batch.status == "FAILED" and failed_batch.error_log is not None,
        )

    retry_import = call("POST", "/api/v1/admin/imports", cookies=auth_cookies, json=import_base)
    check(
        "retry with same idempotency key completes",
        retry_import.status_code == 201 and retry_import.json().get("status") == "COMPLETED",
        retry_import.text,
    )
    imported_paper_id = retry_import.json()["paperId"]
    async with SessionLocal() as db:
        retry_batch = await db.scalar(
            select(ImportBatch).where(ImportBatch.idempotency_key == import_key_fail)
        )
        check(
            "batch retryCount incremented",
            retry_batch is not None
            and retry_batch.status == "COMPLETED"
            and retry_batch.retry_count == 1
            and retry_batch.paper_id == imported_paper_id,
        )
    replay_import = call("POST", "/api/v1/admin/imports", cookies=auth_cookies, json=import_base)
    check(
        "completed import replays without duplicate",
        replay_import.status_code == 200
        and replay_import.json()["replayed"] is True
        and replay_import.json()["paperId"] == imported_paper_id,
        replay_import.text,
    )
    async with SessionLocal() as db:
        attached = await db.get(MediaAsset, media_id)
        check(
            "media asset attached to batch",
            attached is not None
            and attached.status == "ATTACHED"
            and attached.batch_id == retry_import.json()["batchId"],
        )
        imported_paper = await db.scalar(select(ExamPaper).where(ExamPaper.id == imported_paper_id))
        group_id = await db.scalar(
            select(ExamSectionGroup.id).where(ExamSectionGroup.paper_id == imported_paper_id)
        )
        section = await db.scalar(select(ExamSection).where(ExamSection.group_id == group_id))
        questions = (
            await db.scalars(
                select(Question).where(Question.section_id == section.id).order_by(Question.question_no)
            )
        ).all()
        check(
            "imported paper is DRAFT with 2 questions, 1 answerable cap",
            imported_paper is not None
            and imported_paper.status == "DRAFT"
            and len(questions) == 2
            and section.max_answerable_count == 1,
        )
        imported_question_ids = [q.id for q in questions]
        imported_correct_keys = [q.correct_key for q in questions]
        imported_section_id = section.id

    import_list = call("GET", "/api/v1/admin/imports", cookies=auth_cookies)
    check(
        "imports list includes batch",
        import_list.status_code == 200
        and any(
            b["id"] == retry_import.json()["batchId"] and b["status"] == "COMPLETED"
            for b in import_list.json()["items"]
        ),
    )

    # --- Publish ---
    unpublish_check = call("GET", f"/api/v1/papers/{imported_paper_id}/practice")
    check("draft paper hidden from public", unpublish_check.status_code == 404)
    published = call("PATCH", f"/api/v1/admin/papers/{imported_paper_id}/publish", cookies=auth_cookies)
    check(
        "draft published",
        published.status_code == 200
        and published.json()["status"] == "PUBLISHED"
        and published.json()["questionCount"] == 2,
        published.text,
    )
    cap_start = call(
        "POST",
        f"/api/v1/papers/{imported_paper_id}/start",
        json={"applicantStream": "SCIENCE", "selectedSectionIds": [imported_section_id]},
    )
    check("published paper start ok", cap_start.status_code == 200, cap_start.text[:400])
    q1_id, q2_id = imported_question_ids
    q1_key, q2_key = imported_correct_keys
    report_imported = call(
        "POST",
        "/api/v1/reports",
        json={"questionId": q1_id, "issueType": "WRONG_ANSWER", "note": "verify cap report"},
    )
    check("report on imported question created", report_imported.status_code == 201, report_imported.text)
    cap_submit = call(
        "POST",
        f"/api/v1/papers/{imported_paper_id}/submit",
        json={
            "token": cap_start.json()["attempt"]["token"],
            "answers": [
                {"questionId": q1_id, "selectedKey": q1_key},
                {"questionId": q2_id, "selectedKey": q2_key},
            ],
        },
    )
    cap_summary = cap_submit.json().get("summary", {})
    check(
        "maxAnswerableCount ignores extra answered question",
        cap_submit.status_code == 200
        and cap_summary.get("correct") == 1
        and cap_summary.get("ignored") == 1
        and cap_summary.get("rawScore") == 1
        and cap_summary.get("netScore") == 1
        and cap_summary.get("passed") is True,
        cap_submit.text[:600],
    )

    # --- Question edit + revision + report resolve + cache purge ---
    edit = call(
        "PATCH",
        f"/api/v1/admin/questions/{q1_id}",
        cookies=auth_cookies,
        json={
            "bodyText": "যাচাই প্রশ্ন এক (সম্পাদিত)",
            "imageUrl": media_url,
            "options": [
                {"key": "ক", "text": "এক"},
                {"key": "খ", "text": "দুই"},
                {"key": "গ", "text": "তিন"},
            ],
            "correctKey": "খ",
            "editReason": "verify edit",
            "solutions": [
                {"methodType": "STANDARD", "titleBn": "মূল পদ্ধতি", "contentText": "$1+1=2$", "isPrimary": True},
                {"methodType": "SHORTCUT", "titleBn": "শর্টকাট ট্রিক", "contentText": "$2-1=1$"},
            ],
        },
    )
    check(
        "question edit saves solution methods",
        edit.status_code == 200
        and edit.json()["question"]["bodyText"] == "যাচাই প্রশ্ন এক (সম্পাদিত)"
        and len(edit.json()["question"]["solutions"]) == 2
        and edit.json()["question"]["solutions"][1]["methodType"] == "SHORTCUT",
        edit.text,
    )
    async with SessionLocal() as db:
        revision_count = await db.scalar(
            select(func.count()).select_from(QuestionRevision).where(QuestionRevision.question_id == q1_id)
        )
        check("question revision saved", revision_count == 1)
        paper_row = await db.get(ExamPaper, imported_paper_id)
        check(
            "paper version bumped on edit",
            published.json()["version"] >= 2 and paper_row.version == published.json()["version"] + 1,
            {"published": published.json()["version"], "after": paper_row.version},
        )
    reports_list = call("GET", "/api/v1/admin/reports", cookies=auth_cookies)
    check(
        "report on edited question auto resolved",
        reports_list.status_code == 200
        and any(
            r["id"] == report_imported.json()["id"] and r["status"] == "RESOLVED"
            for r in reports_list.json()["items"]
        ),
        reports_list.text[:500],
    )
    report_patch = call(
        "PATCH",
        f"/api/v1/admin/reports/{report.json()['id']}",
        cookies=auth_cookies,
        json={"status": "DISMISSED"},
    )
    check(
        "report triage update works",
        report_patch.status_code == 200 and report_patch.json()["report"]["status"] == "DISMISSED",
        report_patch.text,
    )

    # --- Admin papers & audit logs ---
    admin_papers = call("GET", "/api/v1/admin/papers", cookies=auth_cookies)
    check(
        "admin papers list includes imported paper",
        admin_papers.status_code == 200
        and any(
            p["id"] == imported_paper_id and p["questionCount"] == 2
            for p in admin_papers.json()["items"]
        ),
        admin_papers.text[:400],
    )
    audit_logs = call("GET", "/api/v1/admin/audit-logs?limit=100", cookies=auth_cookies)
    actions = [a["action"] for a in audit_logs.json().get("items", [])]
    check(
        "audit log records login failure, success, permission change, import, edit",
        audit_logs.status_code == 200
        and all(
            action in actions
            for action in ("LOGIN_FAILED", "LOGIN_SUCCESS", "PERMISSION_CHANGED", "BULK_IMPORT", "UPDATE")
        ),
        list(set(actions)),
    )
    check(
        "audit log rows carry ip and device info",
        any(a.get("ipAddress") and a.get("deviceLabel") is not None for a in audit_logs.json()["items"]),
    )
    logout = call("POST", "/api/v1/admin/auth/logout", cookies=auth_cookies)
    check(
        "logout clears cookie",
        logout.status_code == 200 and "Max-Age=0" in logout.headers.get("set-cookie", ""),
    )
    old_cookie_me = call("GET", "/api/v1/admin/auth/me", cookies=auth_cookies)
    check("stateless cookie remains valid until client drops it (expected)", old_cookie_me.status_code == 200)

    print(f"\nAll {passed} checks passed.")


async def cleanup() -> None:
    async with SessionLocal() as db:
        if imported_paper_id:
            await db.execute(delete(ExamPaper).where(ExamPaper.id == imported_paper_id))
        if gst_paper_id:
            await db.execute(delete(ExamPaper).where(ExamPaper.id == gst_paper_id))
        await db.execute(
            delete(ImportBatch).where(ImportBatch.idempotency_key.in_([import_key_fail, import_key_denied]))
        )
        if uploaded_storage_keys:
            await db.execute(delete(MediaAsset).where(MediaAsset.storage_key.in_(uploaded_storage_keys)))
        await db.execute(delete(AdminUser).where(AdminUser.email == viewer_email))
        if ADMIN_EMAIL.endswith("@verify.local"):
            await db.execute(delete(AdminUser).where(AdminUser.email == ADMIN_EMAIL))
        await db.execute(
            delete(QuestionReport).where(
                QuestionReport.issue_type == "TYPO", QuestionReport.note == "verify report"
            )
        )
        await db.execute(
            delete(QuestionReport).where(
                QuestionReport.issue_type == "WRONG_ANSWER", QuestionReport.note == "verify cap report"
            )
        )
        await db.commit()
    for storage_key in uploaded_storage_keys:
        filename = storage_key.split("/")[-1]
        (Path(__file__).resolve().parents[1] / "public" / "uploads" / filename).unlink(missing_ok=True)
    redis = get_redis()
    for pattern in (
        f"examing:rl:*:{RUN_IP}",
        "examing:used:*",
    ):
        keys = [key async for key in redis._client.scan_iter(match=pattern)]
        if keys:
            await redis._client.delete(*keys)
    await engine.dispose()


if __name__ == "__main__":
    async def runner() -> None:
        await db_setup()
        try:
            await main()
        finally:
            client.close()
            await cleanup()

    asyncio.run(runner())
