-- ============================================================================
-- RQ-01: Primary Research Question (DuckDB SQL — De-identified Researcher DB)
-- ============================================================================
-- Question:
--   How many patients were aged 18 or older when they started metformin,
--   had type 2 diabetes, and had at least one HbA1c result strictly greater
--   than 5.7% on a calendar day after their first metformin date?
--
-- Exact clinical definitions:
--   - Type 2 diabetes: conditions.code = '44054006'
--   - HbA1c:           observations.code = '4548-4', obs_type = 'numeric',
--                      unit_normalized = '%', value_numeric IS NOT NULL
--   - HbA1c threshold: value_numeric > 5.7 (strictly greater; 5.7 excluded)
--   - Metformin:       normalized generic ingredient match including
--                      combination medications:
--                      list_contains(string_split(lower(trim(generic_name)), ' / '), 'metformin')
--   - First metformin: MIN(start_date) across all valid metformin records
--   - Age eligibility: is_adult_at_start = TRUE on that exact first metformin
--                      start_date (precomputed from exact calendar math in Phase 5
--                      so clinical_research.duckdb stores zero birthdates)
--   - Timing rule:     obs_date > first_metformin_date (strictly later calendar
--                      day; same-day HbA1c observations do NOT qualify)
--   - Counting:        COUNT(DISTINCT patient_id)
-- ============================================================================

WITH
-- Stage 1: Patients with type 2 diabetes (exact SNOMED CT code 44054006)
diabetes_patients AS (
    SELECT DISTINCT patient_id
    FROM conditions
    WHERE code = '44054006'
      AND start_date IS NOT NULL
),

-- Stage 2: Metformin medication records (generic ingredient + combo matching)
metformin_records AS (
    SELECT
        patient_id,
        start_date,
        is_adult_at_start
    FROM medications
    WHERE start_date IS NOT NULL
      AND list_contains(
            list_transform(string_split(lower(trim(generic_name)), '/'), x -> trim(x)),
            'metformin'
          )
),

-- Stage 3: Earliest metformin start date per patient
--          (BOOL_AND / MIN preserves exact age eligibility on that earliest date)
first_metformin AS (
    SELECT
        patient_id,
        MIN(start_date) AS first_metformin_date
    FROM metformin_records
    GROUP BY patient_id
),

-- Stage 3b: Resolve age eligibility specifically at the patient's FIRST metformin date
first_metformin_with_age AS (
    SELECT
        fm.patient_id,
        fm.first_metformin_date,
        BOOL_OR(mr.is_adult_at_start) AS is_adult_at_first_start
    FROM first_metformin fm
    JOIN metformin_records mr
      ON mr.patient_id = fm.patient_id
     AND mr.start_date = fm.first_metformin_date
    GROUP BY fm.patient_id, fm.first_metformin_date
),

-- Stage 4: Patients with BOTH type 2 diabetes AND age >= 18 at first metformin
adult_t2d_metformin AS (
    SELECT
        fma.patient_id,
        fma.first_metformin_date
    FROM first_metformin_with_age fma
    JOIN diabetes_patients dp
      ON dp.patient_id = fma.patient_id
    WHERE fma.is_adult_at_first_start = TRUE
),

-- Stage 5: Valid HbA1c observations strictly greater than 5.7%
hba1c_gt_57 AS (
    SELECT
        patient_id,
        obs_date,
        value_numeric
    FROM observations
    WHERE code = '4548-4'
      AND obs_type = 'numeric'
      AND unit_normalized = '%'
      AND value_numeric IS NOT NULL
      AND value_numeric > 5.7
      AND obs_date IS NOT NULL
),

-- Stage 6: Match qualifying HbA1c strictly after first metformin calendar day
qualifying_pairs AS (
    SELECT
        atm.patient_id,
        h.obs_date,
        h.value_numeric
    FROM adult_t2d_metformin atm
    JOIN hba1c_gt_57 h
      ON h.patient_id = atm.patient_id
     AND h.obs_date > atm.first_metformin_date
),

-- Stage 7: Final distinct eligible patient count + intermediate cohort funnel
funnel AS (
    SELECT
        (SELECT COUNT(DISTINCT patient_id) FROM patients) AS total_patients,
        (SELECT COUNT(*) FROM diabetes_patients) AS t2d_patients,
        (SELECT COUNT(*) FROM first_metformin) AS metformin_patients,
        (SELECT COUNT(*) FROM first_metformin fm JOIN diabetes_patients dp ON dp.patient_id = fm.patient_id) AS t2d_and_metformin_patients,
        (SELECT COUNT(*) FROM adult_t2d_metformin) AS adult_t2d_metformin_patients,
        (SELECT COUNT(DISTINCT atm.patient_id)
         FROM adult_t2d_metformin atm
         JOIN observations o ON o.patient_id = atm.patient_id
         WHERE o.code = '4548-4'
           AND o.obs_type = 'numeric'
           AND o.unit_normalized = '%'
           AND o.value_numeric IS NOT NULL
           AND o.obs_date IS NOT NULL
           AND o.obs_date > atm.first_metformin_date) AS adult_t2d_metformin_any_hba1c_after,
        (SELECT COUNT(DISTINCT patient_id) FROM qualifying_pairs) AS final_eligible_patients,
        (SELECT COUNT(*) FROM qualifying_pairs) AS qualifying_hba1c_observations
)
SELECT * FROM funnel;
