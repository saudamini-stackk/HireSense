from sqlalchemy import text
from sqlalchemy.engine import Engine


def ensure_schema_upgrades(engine: Engine) -> None:
    """
    Safely apply additive schema upgrades to an existing SQLite database
    without deleting users, jobs, applications, or audit history.
    """
    application_columns = {
        "submitted_name": "VARCHAR(160)",
        "submitted_email": "VARCHAR(255)",
        "submitted_phone": "VARCHAR(40)",
        "intake_source": "VARCHAR(32) NOT NULL DEFAULT 'job_upload'",
        "discrepancy_notes": "JSON NOT NULL DEFAULT '[]'",
        "original_parsing_confidence": "FLOAT",
        "original_parsing_status": "VARCHAR(32)",
        "manual_verified": "BOOLEAN NOT NULL DEFAULT 0",
    }
    candidate_columns = {
        "audit_attributes": "JSON NOT NULL DEFAULT '{}'",
    }
    criteria_columns = {
        "job_location": "VARCHAR(120)",
        "remote_eligible": "BOOLEAN",
    }

    with engine.begin() as conn:
        existing_app_cols = {
            row[1]
            for row in conn.execute(text("PRAGMA table_info(applications)")).fetchall()
        }
        if existing_app_cols:
            for col_name, col_def in application_columns.items():
                if col_name not in existing_app_cols:
                    conn.execute(
                        text(f"ALTER TABLE applications ADD COLUMN {col_name} {col_def}")
                    )

            # Preserve original automated parser metrics on existing rows without
            # counting manually verified applications as automated successes.
            conn.execute(
                text(
                    """
                    UPDATE applications
                    SET original_parsing_confidence = parsing_confidence,
                        original_parsing_status = parsing_status
                    WHERE original_parsing_confidence IS NULL
                      AND parsing_status != 'verified'
                    """
                )
            )
            conn.execute(
                text(
                    """
                    UPDATE applications
                    SET manual_verified = 1
                    WHERE manual_verified = 0
                      AND (
                        parsing_status = 'verified'
                        OR EXISTS (
                            SELECT 1 FROM manual_reviews mr
                            WHERE mr.application_id = applications.id
                        )
                      )
                    """
                )
            )

        existing_cand_cols = {
            row[1]
            for row in conn.execute(text("PRAGMA table_info(candidates)")).fetchall()
        }
        if existing_cand_cols:
            for col_name, col_def in candidate_columns.items():
                if col_name not in existing_cand_cols:
                    conn.execute(
                        text(f"ALTER TABLE candidates ADD COLUMN {col_name} {col_def}")
                    )

        existing_criteria_cols = {
            row[1]
            for row in conn.execute(text("PRAGMA table_info(job_criteria_versions)")).fetchall()
        }
        if existing_criteria_cols:
            for col_name, col_def in criteria_columns.items():
                if col_name not in existing_criteria_cols:
                    conn.execute(
                        text(
                            f"ALTER TABLE job_criteria_versions ADD COLUMN {col_name} {col_def}"
                        )
                    )

            # Backfill location and remote eligibility only for each job's active criteria
            # version where the live job row holds the authoritative values. Superseded
            # historical versions remain NULL rather than fabricating unrecorded values.
            conn.execute(
                text(
                    """
                    UPDATE job_criteria_versions
                    SET job_location = COALESCE(
                            job_location,
                            (SELECT j.location FROM jobs j WHERE j.id = job_criteria_versions.job_id)
                        ),
                        remote_eligible = COALESCE(
                            remote_eligible,
                            (SELECT j.remote_eligible FROM jobs j WHERE j.id = job_criteria_versions.job_id)
                        )
                    WHERE version_number = (
                        SELECT j.current_version FROM jobs j WHERE j.id = job_criteria_versions.job_id
                    )
                    AND (job_location IS NULL OR remote_eligible IS NULL)
                    """
                )
            )
