import unittest

from nexa_code.direct_claims import direct_claim


class DirectClaimTests(unittest.TestCase):
    def test_same_claim_survives_different_request_frames(self):
        for frame in ("Which test checks that ", "Point me to the regression that confirms ", "Find the assertion that proves "):
            for claim, kind in (
                ("an override lacks an equals sign and fails", "missing_override_separator"),
                ("extra equals delimiters stay in the override value", "extra_equals_in_value"),
                ("insufficient free disk space raises a storage error", "low_destination_space"),
                ("a local input artifact with a different byte count is rejected", "changed_local_artifact_size"),
                ("the spectral loader rejects an unrecognized model architecture", "unknown_spectral_architecture"),
            ):
                with self.subTest(frame=frame, claim=claim):
                    self.assertEqual(direct_claim(frame + claim + "?"), kind)

    def test_unproven_details_and_inverted_claims_abstain(self):
        for claim in (
            "an override lacks an equals sign and fails only on Windows",
            "an override without a separator is accepted",
            "an override without a separator raises TypeError",
            "splitting an override twice preserves the value",
            "extra equals delimiters stay in the override key",
            "low free disk space raises a storage error after retrying",
            "a local manifest file with a changed size is rejected",
            "a local input artifact with a changed size is accepted",
            "the spectral loader falls back for an unknown model architecture",
        ):
            with self.subTest(claim=claim):
                self.assertIsNone(direct_claim("Which test checks that " + claim + "?"))
