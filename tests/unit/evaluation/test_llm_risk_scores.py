from __future__ import annotations

import pytest

from outlier_aware_rts.evaluation.local_llm import priority_score, prompt_digest, prompts
from outlier_aware_rts.features import MetadataFeatureMatrix


def test_prompt_masks_the_test_identity_and_binds_the_input_order() -> None:
    values = [[0.10, 0.20, 0.30], [0.20, 0.90, 0.10]]
    features = MetadataFeatureMatrix(test_ids=("secret_a", "secret_b"), values=values)
    masked = MetadataFeatureMatrix(test_ids=("x", "y"), values=values)

    rows = prompts(features)

    assert rows == prompts(masked)
    assert "secret_a" not in rows[0]
    assert "Relevance to changed code: 0.300000" in rows[0]
    assert prompt_digest(rows) != prompt_digest(rows[::-1])


def test_priority_score_conditions_on_the_two_labels() -> None:
    result = {
        "content": "1",
        "completion_probabilities": [
            {
                "top_probs": [
                    {"token": "1", "prob": 0.30},
                    {"token": "0", "prob": 0.10},
                    {"token": "explain", "prob": 0.20},
                ]
            }
        ],
    }

    assert priority_score(result, 6) == 0.75
    with pytest.raises(ValueError, match="untruncated model token"):
        priority_score(result | {"truncated": True}, 6)
