"""Tests for the free public medical-source tools exposed through FastMCP."""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tools import open_medical_sources as sources


class TestOpenMedicalSources(unittest.TestCase):
    def test_clinical_trials_maps_study_metadata(self):
        response = SimpleNamespace(
            ok=True,
            status_code=200,
            json=lambda: {
                "studies": [{
                    "protocolSection": {
                        "identificationModule": {
                            "nctId": "NCT01234567",
                            "briefTitle": "Public trial",
                        },
                        "statusModule": {"overallStatus": "RECRUITING"},
                        "designModule": {"studyType": "INTERVENTIONAL"},
                        "conditionsModule": {"conditions": ["Asthma"]},
                        "descriptionModule": {"briefSummary": "A general study summary."},
                    },
                }],
            },
        )
        with patch.object(sources.requests, "get", return_value=response) as get:
            result = sources.search_clinical_trials("asthma inhaler", max_results=1)
        self.assertEqual(result["source"], "ClinicalTrials.gov")
        self.assertEqual(result["trials"][0]["nct_id"], "NCT01234567")
        self.assertEqual(result["trials"][0]["url"], "https://clinicaltrials.gov/study/NCT01234567")
        self.assertEqual(get.call_args.kwargs["params"]["pageSize"], 1)

    def test_rxnorm_returns_normalized_concepts(self):
        response = SimpleNamespace(
            ok=True,
            status_code=200,
            json=lambda: {
                "drugGroup": {
                    "conceptGroup": [{
                        "conceptProperties": [
                            {"rxcui": "860975", "name": "metformin 500 MG Oral Tablet", "tty": "SCD"},
                        ],
                    }],
                },
            },
        )
        with patch.object(sources.requests, "get", return_value=response) as get:
            result = sources.search_rxnorm_drugs("metformin", max_results=1)
        self.assertEqual(result["medications"][0]["rxcui"], "860975")
        self.assertEqual(result["medications"][0]["term_type"], "SCD")
        self.assertEqual(get.call_args.kwargs["params"], {"name": "metformin"})

    def test_fda_adverse_event_tool_returns_aggregates_not_patient_records(self):
        response = SimpleNamespace(
            ok=True,
            status_code=200,
            json=lambda: {"results": [{"term": "NAUSEA", "count": 42}]},
        )
        with patch.object(sources.requests, "get", return_value=response) as get:
            result = sources.search_fda_adverse_event_signals("metformin", max_results=1)
        self.assertEqual(result["reaction_report_counts"], [{"reaction": "NAUSEA", "report_count": 42}])
        self.assertNotIn("patient", result)
        self.assertIn("cannot establish causation", result["interpretation_note"])
        self.assertEqual(get.call_args.kwargs["params"]["count"], "patient.reaction.reactionmeddrapt.exact")

    def test_openfda_no_matches_returns_empty_result(self):
        response = SimpleNamespace(ok=False, status_code=404)
        with patch.object(sources.requests, "get", return_value=response) as get:
            result = sources.search_fda_drug_labels("unknown product")
        self.assertEqual(result["count"], 0)
        self.assertEqual(result["labels"], [])
        self.assertNotIn("fields", get.call_args.kwargs["params"])

    def test_invalid_queries_and_limits_are_rejected_before_network(self):
        with patch.object(sources.requests, "get") as get:
            with self.assertRaises(ValueError):
                sources.search_clinical_trials("", max_results=5)
            with self.assertRaises(ValueError):
                sources.search_rxnorm_drugs("metformin", max_results=100)
            with self.assertRaises(ValueError):
                sources.search_fda_drug_labels('drug" OR *:*')
        get.assert_not_called()


if __name__ == "__main__":
    unittest.main()
