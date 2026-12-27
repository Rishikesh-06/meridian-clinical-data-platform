export interface OverviewData {
  pipeline_status: string;
  run_info: {
    run_id: string | null;
    run_timestamp_utc: string | null;
    reference_date: string | null;
    date_shifted: boolean;
    schema_version: string | null;
  };
  source_records_processed: number;
  source_records_rejected: number;
  source_records_deduplicated: number;
  curated_counts: {
    patients: number;
    conditions: number;
    medications: number;
    observations: number;
  };
  privacy_status: {
    leak_scan_passed: boolean;
    checks_passed: number;
    total_hits: number;
    k_threshold: number;
  };
  rq01_highlight: {
    final_eligible_patients: number | null;
    adult_t2d_metformin_patients: number;
    qualifying_hba1c_observations: number;
    dual_engine_match: boolean;
  };
  reconciliation_by_table: Array<{
    table_name: string;
    source_rows: number;
    valid_rows: number;
    rejected_rows: number;
    deduplicated_rows: number;
  }>;
}

export interface FunnelStage {
  id: string;
  label: string;
  description: string;
  rule: string;
  count: number | null;
  suppressed: boolean;
  reason: string | null;
  message: string | null;
}

export interface RQ01Data {
  research_question_id: string;
  question: string;
  final_eligible_patients: number | null;
  suppressed: boolean;
  funnel: Record<string, number>;
  stages: FunnelStage[];
  clinical_definitions: Record<string, string | number>;
  dual_engine_verification: {
    all_checks_match: boolean;
    final_count_matches: boolean;
    eligible_patient_set_matches: boolean;
    intermediate_funnel_matches: boolean;
    first_metformin_dates_match: boolean;
    age_eligibility_matches: boolean;
    set_symmetric_difference_size: number;
  };
  sensitivity_and_boundaries: Record<string, number>;
  runtimes: {
    duckdb_sql_seconds: number | null;
    pandas_independent_seconds: number | null;
  };
  limitations: string[];
}

export interface DataQualityData {
  ingestion_summary: {
    total_source_rows: number;
    total_valid_rows: number;
    total_rejected_rows: number;
    total_deduplicated_rows: number;
    all_tables_reconciled: boolean;
    tables: Record<
      string,
      {
        source_rows: number;
        valid_rows: number;
        rejected_rows: number;
        deduplicated_rows: number;
        rejection_counts_by_reason: Record<string, number>;
      }
    >;
  };
  data_quality: {
    missing_values?: Record<string, Record<string, number>>;
    drug_normalization?: {
      distinct_raw_descriptions: number;
      distinct_canonical_descriptions: number;
      distinct_generic_names: number;
      metformin_rows_matched: number;
    };
    laboratory_normalization?: {
      unit_status_counts: Record<string, number>;
      multi_description_codes_standardized: number;
      globulin_10834_0_anomaly: {
        note: string;
        breakdown: Array<{
          unit_raw: string;
          unit_normalized: string;
          unit_status: string;
          rows: number;
          min: number;
          median: number;
          max: number;
        }>;
      };
    };
    post_death_summary?: Record<string, Record<string, number>>;
  };
  rule_impact_summary: Array<{
    table_name: string;
    rule_id: string;
    category: string;
    affected_rows: number;
    description: string;
  }>;
}

export interface PrivacyReportData {
  run_id: string;
  reference_date: string;
  date_shifted: boolean;
  pseudonymization: {
    algorithm: string;
    digest_hex_length: number;
    domain_separation: string[];
    key_source: string;
    key_persisted_in_outputs: boolean;
    distinct_patients_tokenized: number;
    distinct_encounters_tokenized: number;
    distinct_payers_tokenized: number;
    collisions_detected: number;
  };
  dropped_direct_and_quasi_identifiers: {
    patients: string[];
    medications: string[];
  };
  rare_cell_summary: {
    k_threshold: number;
    distinct_condition_codes: number;
    rare_condition_codes_lt_10: number;
    distinct_medication_codes: number;
    rare_medication_codes_lt_10: number;
    race_group_patient_counts: Record<string, number>;
  };
  leak_scan: {
    passed: boolean;
    total_checks: number;
    failed_checks: number;
    total_hits: number;
    findings: Array<{
      check_name: string;
      target: string;
      hit_count: number;
      passed: boolean;
      detail: string;
    }>;
  };
  limitations: string[];
}

export interface MethodologyData {
  pipeline_stages: Array<{
    step: number;
    title: string;
    description: string;
  }>;
  clinical_definitions: Record<string, string | number>;
  limitations: string[];
  reproducibility: {
    run_id: string | null;
    reference_date: string | null;
    date_shifted: boolean;
    dual_engine_match: boolean;
  };
}

export interface CatalogOptions {
  k_threshold: number;
  diagnoses: Array<{ code: string; label: string; patient_count: number }>;
  drugs: Array<{ value: string; label: string; patient_count: number }>;
  labs: Array<{ code: string; label: string; unit: string; patient_count: number }>;
}

export interface AggregateQueryRequest {
  diagnosis_code?: string | null;
  drug_generic_name?: string | null;
  lab_code?: string | null;
  lab_operator?: '>' | '>=' | '<' | '<=' | '=' | null;
  lab_value?: number | null;
  lab_unit?: string | null;
  group_by: 'none' | 'gender' | 'age_band_at_cutoff' | 'ethnicity' | 'race_group';
}

export interface AggregateQueryResponse {
  suppressed: boolean;
  count: number | null;
  reason: string | null;
  message: string | null;
  group_by: string;
  groups: Array<{
    group: string;
    count: number | null;
    suppressed: boolean;
    suppression_type: 'PRIMARY' | 'COMPLEMENTARY' | null;
  }> | null;
  complementary_suppression_applied: boolean;
  k_threshold: number;
  query_echo: Record<string, unknown>;
}
