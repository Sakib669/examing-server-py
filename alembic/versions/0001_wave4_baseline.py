"""Wave 4 baseline schema (mirrors Prisma migration 20261219085858_init).

Revision ID: 0001_wave4_baseline
Revises:
Create Date: 2026-12-19
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0001_wave4_baseline"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

STATEMENTS: list[str] = [
    'CREATE TYPE "AdminRole" AS ENUM (\'SUPER_ADMIN\', \'EDITOR\', \'VIEWER\')',
    'CREATE TYPE "AuditAction" AS ENUM (\'LOGIN_SUCCESS\', \'LOGIN_FAILED\', \'CREATE\', \'UPDATE\', \'SOFT_DELETE\', \'RESTORE\', \'BULK_IMPORT\', \'PERMISSION_CHANGED\', \'CACHE_PURGE\')',
    'CREATE TYPE "SectionRuleType" AS ENUM (\'MANDATORY\', \'ELECTIVE_PICK_N\')',
    'CREATE TYPE "PaperStatus" AS ENUM (\'DRAFT\', \'PUBLISHED\', \'ARCHIVED\')',
    'CREATE TYPE "ImportBatchStatus" AS ENUM (\'PENDING\', \'UPLOADING_ASSETS\', \'PROCESSING\', \'COMPLETED\', \'FAILED\')',
    'CREATE TYPE "MediaAssetStatus" AS ENUM (\'PENDING\', \'ATTACHED\', \'PURGED\')',
    'CREATE TYPE "ExamCategory" AS ENUM (\'ADMISSION\', \'HSC\')',
    'CREATE TYPE "InstitutionType" AS ENUM (\'UNIVERSITY\', \'CLUSTER\', \'EDUCATION_BOARD\', \'NATIONAL_AUTHORITY\')',
    'CREATE TYPE "SolutionMethodType" AS ENUM (\'STANDARD\', \'SHORTCUT\', \'ALTERNATIVE\', \'CONCEPTUAL\')',
    'CREATE TYPE "ReportIssueType" AS ENUM (\'WRONG_ANSWER\', \'TYPO\', \'BROKEN_IMAGE\', \'WRONG_CHAPTER\')',
    'CREATE TYPE "ReportStatus" AS ENUM (\'OPEN\', \'RESOLVED\', \'DISMISSED\')',
    'CREATE TYPE "AcademicGroup" AS ENUM (\'SCIENCE\', \'HUMANITIES\', \'BUSINESS_STUDIES\', \'INTERDISCIPLINARY\')',
    'CREATE TYPE "QuestionLanguage" AS ENUM (\'BN\', \'EN\')',
    'CREATE TABLE "admin_users" (\n    "id" SERIAL NOT NULL,\n    "email" TEXT NOT NULL,\n    "name" TEXT NOT NULL,\n    "password_hash" TEXT NOT NULL,\n    "role" "AdminRole" NOT NULL DEFAULT \'VIEWER\',\n    "can_read" BOOLEAN NOT NULL DEFAULT true,\n    "can_write" BOOLEAN NOT NULL DEFAULT false,\n    "can_delete" BOOLEAN NOT NULL DEFAULT false,\n    "is_suspended" BOOLEAN NOT NULL DEFAULT false,\n    "session_version" INTEGER NOT NULL DEFAULT 1,\n    "created_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,\n    "updated_at" TIMESTAMP(3) NOT NULL,\n\n    CONSTRAINT "admin_users_pkey" PRIMARY KEY ("id")\n)',
    'CREATE TABLE "admin_audit_logs" (\n    "id" SERIAL NOT NULL,\n    "admin_user_id" INTEGER,\n    "action" "AuditAction" NOT NULL,\n    "target_type" TEXT,\n    "target_id" INTEGER,\n    "before_json" JSONB,\n    "after_json" JSONB,\n    "ip_address" TEXT,\n    "approx_location" TEXT,\n    "user_agent" TEXT,\n    "device_label" TEXT,\n    "created_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,\n\n    CONSTRAINT "admin_audit_logs_pkey" PRIMARY KEY ("id")\n)',
    'CREATE TABLE "daily_stats" (\n    "date" DATE NOT NULL,\n    "unique_visitors" INTEGER NOT NULL DEFAULT 0,\n    "exams_completed" INTEGER NOT NULL DEFAULT 0,\n    "updated_at" TIMESTAMP(3) NOT NULL,\n\n    CONSTRAINT "daily_stats_pkey" PRIMARY KEY ("date")\n)',
    'CREATE TABLE "biology_atlas_models" (\n    "id" SERIAL NOT NULL,\n    "slug" TEXT NOT NULL,\n    "title_bn" TEXT NOT NULL,\n    "title_en" TEXT NOT NULL,\n    "subject_id" INTEGER NOT NULL,\n    "chapter_id" INTEGER,\n    "glb_url" TEXT NOT NULL,\n    "thumbnail_url" TEXT,\n    "file_size_mb" DECIMAL(6,2) NOT NULL,\n    "license_attribution" TEXT NOT NULL,\n    "hotspots_json" JSONB,\n    "is_published" BOOLEAN NOT NULL DEFAULT false,\n    "sort_order" INTEGER NOT NULL DEFAULT 0,\n    "created_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,\n    "updated_at" TIMESTAMP(3) NOT NULL,\n\n    CONSTRAINT "biology_atlas_models_pkey" PRIMARY KEY ("id")\n)',
    'CREATE TABLE "exam_papers" (\n    "id" SERIAL NOT NULL,\n    "institution_id" INTEGER NOT NULL,\n    "unit_or_group" TEXT NOT NULL,\n    "session_label" TEXT NOT NULL,\n    "shift_label" TEXT NOT NULL DEFAULT \'Main\',\n    "exam_stage" TEXT NOT NULL DEFAULT \'MAIN_MCQ\',\n    "target_groups" "AcademicGroup"[] DEFAULT ARRAY[\'SCIENCE\']::"AcademicGroup"[],\n    "language" "QuestionLanguage" NOT NULL DEFAULT \'BN\',\n    "mcq_duration_minutes" INTEGER NOT NULL,\n    "total_printed_questions" INTEGER NOT NULL,\n    "max_answerable_questions" INTEGER NOT NULL,\n    "total_mcq_marks" DECIMAL(6,3) NOT NULL,\n    "overall_pass_mark" DECIMAL(6,3),\n    "second_timer_penalty" DECIMAL(6,3),\n    "admitted_second_timer_penalty" DECIMAL(6,3),\n    "has_written_part_skipped" BOOLEAN NOT NULL DEFAULT false,\n    "source_note_bn" TEXT,\n    "status" "PaperStatus" NOT NULL DEFAULT \'DRAFT\',\n    "version" INTEGER NOT NULL DEFAULT 1,\n    "updated_at" TIMESTAMP(3) NOT NULL,\n\n    CONSTRAINT "exam_papers_pkey" PRIMARY KEY ("id")\n)',
    'CREATE TABLE "exam_section_groups" (\n    "id" SERIAL NOT NULL,\n    "paper_id" INTEGER NOT NULL,\n    "title_bn" TEXT NOT NULL,\n    "applicant_stream" "AcademicGroup",\n    "rule_type" "SectionRuleType" NOT NULL DEFAULT \'MANDATORY\',\n    "pick_count" INTEGER,\n    "sort_order" INTEGER NOT NULL DEFAULT 0,\n\n    CONSTRAINT "exam_section_groups_pkey" PRIMARY KEY ("id")\n)',
    'CREATE TABLE "exam_sections" (\n    "id" SERIAL NOT NULL,\n    "group_id" INTEGER NOT NULL,\n    "subject_id" INTEGER NOT NULL,\n    "title_bn" TEXT NOT NULL,\n    "question_count" INTEGER NOT NULL,\n    "max_answerable_count" INTEGER,\n    "marks_per_question" DECIMAL(6,3) NOT NULL DEFAULT 1.000,\n    "negative_mark" DECIMAL(6,3) NOT NULL DEFAULT 0.250,\n    "pass_mark" DECIMAL(6,3),\n    "sort_order" INTEGER NOT NULL DEFAULT 0,\n\n    CONSTRAINT "exam_sections_pkey" PRIMARY KEY ("id")\n)',
    'CREATE TABLE "import_batches" (\n    "id" SERIAL NOT NULL,\n    "idempotency_key" TEXT NOT NULL,\n    "admin_user_id" INTEGER NOT NULL,\n    "paper_id" INTEGER,\n    "status" "ImportBatchStatus" NOT NULL DEFAULT \'PENDING\',\n    "total_questions" INTEGER NOT NULL DEFAULT 0,\n    "retry_count" INTEGER NOT NULL DEFAULT 0,\n    "error_log" TEXT,\n    "created_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,\n    "updated_at" TIMESTAMP(3) NOT NULL,\n\n    CONSTRAINT "import_batches_pkey" PRIMARY KEY ("id")\n)',
    'CREATE TABLE "media_assets" (\n    "id" SERIAL NOT NULL,\n    "sha256_hash" TEXT NOT NULL,\n    "url" TEXT NOT NULL,\n    "storage_key" TEXT NOT NULL,\n    "batch_id" INTEGER,\n    "status" "MediaAssetStatus" NOT NULL DEFAULT \'PENDING\',\n    "created_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,\n    "attached_at" TIMESTAMP(3),\n\n    CONSTRAINT "media_assets_pkey" PRIMARY KEY ("id")\n)',
    'CREATE TABLE "institutions" (\n    "id" SERIAL NOT NULL,\n    "slug" TEXT NOT NULL,\n    "short_code" TEXT,\n    "logo_url" TEXT,\n    "name_bn" TEXT NOT NULL,\n    "name_en" TEXT NOT NULL,\n    "category" "ExamCategory" NOT NULL,\n    "institution_type" "InstitutionType" NOT NULL DEFAULT \'UNIVERSITY\',\n\n    CONSTRAINT "institutions_pkey" PRIMARY KEY ("id")\n)',
    'CREATE TABLE "cluster_memberships" (\n    "id" SERIAL NOT NULL,\n    "cluster_id" INTEGER NOT NULL,\n    "member_institution_id" INTEGER NOT NULL,\n    "from_session" TEXT NOT NULL,\n    "to_session" TEXT,\n\n    CONSTRAINT "cluster_memberships_pkey" PRIMARY KEY ("id")\n)',
    'CREATE TABLE "question_passages" (\n    "id" SERIAL NOT NULL,\n    "section_id" INTEGER NOT NULL,\n    "title_bn" TEXT,\n    "content_text" TEXT NOT NULL,\n    "image_url" TEXT,\n    "sort_order" INTEGER NOT NULL DEFAULT 0,\n\n    CONSTRAINT "question_passages_pkey" PRIMARY KEY ("id")\n)',
    'CREATE TABLE "questions" (\n    "id" SERIAL NOT NULL,\n    "section_id" INTEGER NOT NULL,\n    "passage_id" INTEGER,\n    "subject_id" INTEGER NOT NULL,\n    "chapter_id" INTEGER,\n    "question_no" INTEGER NOT NULL,\n    "body_text" TEXT NOT NULL,\n    "image_url" TEXT,\n    "options_json" JSONB NOT NULL,\n    "correct_key" TEXT NOT NULL,\n    "updated_at" TIMESTAMP(3) NOT NULL,\n\n    CONSTRAINT "questions_pkey" PRIMARY KEY ("id")\n)',
    'CREATE TABLE "question_solutions" (\n    "id" SERIAL NOT NULL,\n    "question_id" INTEGER NOT NULL,\n    "method_type" "SolutionMethodType" NOT NULL DEFAULT \'STANDARD\',\n    "title_bn" TEXT NOT NULL,\n    "content_text" TEXT NOT NULL,\n    "image_url" TEXT,\n    "sort_order" INTEGER NOT NULL DEFAULT 0,\n    "is_primary" BOOLEAN NOT NULL DEFAULT false,\n    "created_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,\n    "updated_at" TIMESTAMP(3) NOT NULL,\n\n    CONSTRAINT "question_solutions_pkey" PRIMARY KEY ("id")\n)',
    'CREATE TABLE "question_revisions" (\n    "id" SERIAL NOT NULL,\n    "question_id" INTEGER NOT NULL,\n    "prev_body_text" TEXT NOT NULL,\n    "prev_correct_key" TEXT NOT NULL,\n    "prev_solutions_json" JSONB,\n    "edit_reason" TEXT,\n    "edited_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,\n\n    CONSTRAINT "question_revisions_pkey" PRIMARY KEY ("id")\n)',
    'CREATE TABLE "question_reports" (\n    "id" SERIAL NOT NULL,\n    "question_id" INTEGER NOT NULL,\n    "issue_type" "ReportIssueType" NOT NULL,\n    "note" TEXT,\n    "status" "ReportStatus" NOT NULL DEFAULT \'OPEN\',\n    "created_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,\n\n    CONSTRAINT "question_reports_pkey" PRIMARY KEY ("id")\n)',
    'CREATE TABLE "subjects" (\n    "id" SERIAL NOT NULL,\n    "slug" TEXT NOT NULL,\n    "name_bn" TEXT NOT NULL,\n    "name_en" TEXT NOT NULL,\n    "applicable_groups" "AcademicGroup"[] DEFAULT ARRAY[\'SCIENCE\']::"AcademicGroup"[],\n\n    CONSTRAINT "subjects_pkey" PRIMARY KEY ("id")\n)',
    'CREATE TABLE "chapters" (\n    "id" SERIAL NOT NULL,\n    "subject_id" INTEGER NOT NULL,\n    "name_bn" TEXT NOT NULL,\n    "order_no" INTEGER NOT NULL DEFAULT 0,\n\n    CONSTRAINT "chapters_pkey" PRIMARY KEY ("id")\n)',
    'CREATE UNIQUE INDEX "admin_users_email_key" ON "admin_users"("email")',
    'CREATE INDEX "admin_users_role_is_suspended_idx" ON "admin_users"("role", "is_suspended")',
    'CREATE INDEX "admin_audit_logs_admin_user_id_created_at_idx" ON "admin_audit_logs"("admin_user_id", "created_at")',
    'CREATE INDEX "admin_audit_logs_target_type_target_id_idx" ON "admin_audit_logs"("target_type", "target_id")',
    'CREATE INDEX "admin_audit_logs_created_at_idx" ON "admin_audit_logs"("created_at")',
    'CREATE UNIQUE INDEX "biology_atlas_models_slug_key" ON "biology_atlas_models"("slug")',
    'CREATE INDEX "biology_atlas_models_subject_id_chapter_id_idx" ON "biology_atlas_models"("subject_id", "chapter_id")',
    'CREATE INDEX "exam_papers_institution_id_session_label_idx" ON "exam_papers"("institution_id", "session_label")',
    'CREATE INDEX "exam_papers_status_idx" ON "exam_papers"("status")',
    'CREATE INDEX "exam_papers_language_idx" ON "exam_papers"("language")',
    'CREATE UNIQUE INDEX "exam_papers_institution_id_unit_or_group_session_label_shif_key" ON "exam_papers"("institution_id", "unit_or_group", "session_label", "shift_label")',
    'CREATE INDEX "exam_section_groups_paper_id_sort_order_idx" ON "exam_section_groups"("paper_id", "sort_order")',
    'CREATE INDEX "exam_sections_group_id_sort_order_idx" ON "exam_sections"("group_id", "sort_order")',
    'CREATE UNIQUE INDEX "import_batches_idempotency_key_key" ON "import_batches"("idempotency_key")',
    'CREATE INDEX "import_batches_admin_user_id_created_at_idx" ON "import_batches"("admin_user_id", "created_at")',
    'CREATE INDEX "import_batches_status_updated_at_idx" ON "import_batches"("status", "updated_at")',
    'CREATE UNIQUE INDEX "media_assets_sha256_hash_key" ON "media_assets"("sha256_hash")',
    'CREATE INDEX "media_assets_status_created_at_idx" ON "media_assets"("status", "created_at")',
    'CREATE INDEX "media_assets_batch_id_idx" ON "media_assets"("batch_id")',
    'CREATE UNIQUE INDEX "institutions_slug_key" ON "institutions"("slug")',
    'CREATE INDEX "institutions_category_institution_type_idx" ON "institutions"("category", "institution_type")',
    'CREATE INDEX "cluster_memberships_member_institution_id_idx" ON "cluster_memberships"("member_institution_id")',
    'CREATE UNIQUE INDEX "cluster_memberships_cluster_id_member_institution_id_from_s_key" ON "cluster_memberships"("cluster_id", "member_institution_id", "from_session")',
    'CREATE INDEX "question_passages_section_id_sort_order_idx" ON "question_passages"("section_id", "sort_order")',
    'CREATE INDEX "questions_subject_id_chapter_id_idx" ON "questions"("subject_id", "chapter_id")',
    'CREATE INDEX "questions_passage_id_idx" ON "questions"("passage_id")',
    'CREATE UNIQUE INDEX "questions_section_id_question_no_key" ON "questions"("section_id", "question_no")',
    'CREATE INDEX "question_solutions_question_id_sort_order_idx" ON "question_solutions"("question_id", "sort_order")',
    'CREATE INDEX "question_revisions_question_id_edited_at_idx" ON "question_revisions"("question_id", "edited_at")',
    'CREATE INDEX "question_reports_status_created_at_idx" ON "question_reports"("status", "created_at")',
    'CREATE INDEX "question_reports_question_id_idx" ON "question_reports"("question_id")',
    'CREATE UNIQUE INDEX "subjects_slug_key" ON "subjects"("slug")',
    'CREATE UNIQUE INDEX "chapters_subject_id_order_no_key" ON "chapters"("subject_id", "order_no")',
    'ALTER TABLE "admin_audit_logs" ADD CONSTRAINT "admin_audit_logs_admin_user_id_fkey" FOREIGN KEY ("admin_user_id") REFERENCES "admin_users"("id") ON DELETE SET NULL ON UPDATE CASCADE',
    'ALTER TABLE "biology_atlas_models" ADD CONSTRAINT "biology_atlas_models_subject_id_fkey" FOREIGN KEY ("subject_id") REFERENCES "subjects"("id") ON DELETE RESTRICT ON UPDATE CASCADE',
    'ALTER TABLE "biology_atlas_models" ADD CONSTRAINT "biology_atlas_models_chapter_id_fkey" FOREIGN KEY ("chapter_id") REFERENCES "chapters"("id") ON DELETE SET NULL ON UPDATE CASCADE',
    'ALTER TABLE "exam_papers" ADD CONSTRAINT "exam_papers_institution_id_fkey" FOREIGN KEY ("institution_id") REFERENCES "institutions"("id") ON DELETE CASCADE ON UPDATE CASCADE',
    'ALTER TABLE "exam_section_groups" ADD CONSTRAINT "exam_section_groups_paper_id_fkey" FOREIGN KEY ("paper_id") REFERENCES "exam_papers"("id") ON DELETE CASCADE ON UPDATE CASCADE',
    'ALTER TABLE "exam_sections" ADD CONSTRAINT "exam_sections_group_id_fkey" FOREIGN KEY ("group_id") REFERENCES "exam_section_groups"("id") ON DELETE CASCADE ON UPDATE CASCADE',
    'ALTER TABLE "exam_sections" ADD CONSTRAINT "exam_sections_subject_id_fkey" FOREIGN KEY ("subject_id") REFERENCES "subjects"("id") ON DELETE RESTRICT ON UPDATE CASCADE',
    'ALTER TABLE "media_assets" ADD CONSTRAINT "media_assets_batch_id_fkey" FOREIGN KEY ("batch_id") REFERENCES "import_batches"("id") ON DELETE SET NULL ON UPDATE CASCADE',
    'ALTER TABLE "cluster_memberships" ADD CONSTRAINT "cluster_memberships_cluster_id_fkey" FOREIGN KEY ("cluster_id") REFERENCES "institutions"("id") ON DELETE CASCADE ON UPDATE CASCADE',
    'ALTER TABLE "cluster_memberships" ADD CONSTRAINT "cluster_memberships_member_institution_id_fkey" FOREIGN KEY ("member_institution_id") REFERENCES "institutions"("id") ON DELETE CASCADE ON UPDATE CASCADE',
    'ALTER TABLE "question_passages" ADD CONSTRAINT "question_passages_section_id_fkey" FOREIGN KEY ("section_id") REFERENCES "exam_sections"("id") ON DELETE CASCADE ON UPDATE CASCADE',
    'ALTER TABLE "questions" ADD CONSTRAINT "questions_section_id_fkey" FOREIGN KEY ("section_id") REFERENCES "exam_sections"("id") ON DELETE CASCADE ON UPDATE CASCADE',
    'ALTER TABLE "questions" ADD CONSTRAINT "questions_passage_id_fkey" FOREIGN KEY ("passage_id") REFERENCES "question_passages"("id") ON DELETE SET NULL ON UPDATE CASCADE',
    'ALTER TABLE "questions" ADD CONSTRAINT "questions_subject_id_fkey" FOREIGN KEY ("subject_id") REFERENCES "subjects"("id") ON DELETE RESTRICT ON UPDATE CASCADE',
    'ALTER TABLE "questions" ADD CONSTRAINT "questions_chapter_id_fkey" FOREIGN KEY ("chapter_id") REFERENCES "chapters"("id") ON DELETE SET NULL ON UPDATE CASCADE',
    'ALTER TABLE "question_solutions" ADD CONSTRAINT "question_solutions_question_id_fkey" FOREIGN KEY ("question_id") REFERENCES "questions"("id") ON DELETE CASCADE ON UPDATE CASCADE',
    'ALTER TABLE "question_revisions" ADD CONSTRAINT "question_revisions_question_id_fkey" FOREIGN KEY ("question_id") REFERENCES "questions"("id") ON DELETE CASCADE ON UPDATE CASCADE',
    'ALTER TABLE "question_reports" ADD CONSTRAINT "question_reports_question_id_fkey" FOREIGN KEY ("question_id") REFERENCES "questions"("id") ON DELETE CASCADE ON UPDATE CASCADE',
    'ALTER TABLE "chapters" ADD CONSTRAINT "chapters_subject_id_fkey" FOREIGN KEY ("subject_id") REFERENCES "subjects"("id") ON DELETE CASCADE ON UPDATE CASCADE',
]


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
