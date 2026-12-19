"""UOK local term provenance, overlap warnings, and accounting audit."""
from __future__ import annotations

from dataclasses import FrozenInstanceError, replace

import pytest

from amr_sched.stage_j.term_registry import (
    REQUIRED_TERM_IDS,
    TERM_REGISTRY,
    TERM_SPECS,
    TermRegistryWarning,
    audit_duplicate_accounting,
    validate_term_registry,
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def test_registry_covers_exact_uok_components_and_real_coefficients() -> None:
    expected = {
        'tardiness', 'integrated', 'e_3h', 'pre_tard', 'join_residual',
        'corridor_delay', 'self_cost', 'hall_opp_cost',
    }
    require(set(TERM_REGISTRY) == expected == set(REQUIRED_TERM_IDS), 'UOK coverage mismatch')
    require(TERM_REGISTRY['integrated'].target_component == 'integrated_tardiness',
            'integrated target attribute was guessed incorrectly')
    require(TERM_REGISTRY['pre_tard'].target_component == 'pre_tard_slack',
            'pre_tard target attribute mismatch')
    require(TERM_REGISTRY['corridor_delay'].coefficient == 0.10, 'delay weight mismatch')
    require(TERM_REGISTRY['self_cost'].coefficient == 0.05, 'self-cost weight mismatch')
    require(TERM_REGISTRY['hall_opp_cost'].coefficient == 120.0, 'Hall gamma mismatch')
    service = TERM_REGISTRY['e_3h'].clock_basis
    require('SERVICE' in service and 'n_3h' in service, 'n_3h/e_3h must share SERVICE clock')
    hall = TERM_REGISTRY['hall_opp_cost']
    require('NOT_A_SHADOW_PRICE' in hall.calibration_source and not hall.eligible_for_global_accounting,
            'un calibrated Hall proxy was promoted to shadow price')
    require(all(not row.eligible_for_global_accounting for row in TERM_SPECS),
            'local UOK scalar terms must not silently enter global accounting')
    with pytest.raises(FrozenInstanceError):
        TERM_REGISTRY['e_3h'].coefficient = 2.0


def test_overlap_warns_but_default_registry_has_no_duplicate_global_loss() -> None:
    with pytest.warns(TermRegistryWarning, match='OVERLAPPING_LOCAL_PROXIES'):
        messages = validate_term_registry()
    require(any('order_completion_delay' in row for row in messages), 'completion overlap not reported')
    require(any('transport_delay' in row for row in messages), 'transport overlap not reported')
    require(audit_duplicate_accounting() == (), 'default local proxies falsely flagged as global billing')


def test_duplicate_ids_and_duplicate_global_accounting_fail_closed() -> None:
    with pytest.raises(ValueError, match='duplicate term_id'):
        validate_term_registry(TERM_SPECS + (TERM_SPECS[0],))
    duplicated_loss = tuple(
        replace(row, eligible_for_global_accounting=True)
        if row.term_id in {'tardiness', 'integrated'} else row
        for row in TERM_SPECS
    )
    errors = audit_duplicate_accounting(duplicated_loss)
    require(any('DUPLICATE_GLOBAL_LOSS' in row for row in errors), 'duplicate loss was not audited')
    with pytest.raises(ValueError, match='DUPLICATE_GLOBAL_LOSS'):
        validate_term_registry(duplicated_loss)
    same_component = (
        *(replace(row, eligible_for_global_accounting=True, overlap_group='independent')
          if row.term_id == 'tardiness' else row for row in TERM_SPECS),
        replace(TERM_REGISTRY['tardiness'], term_id='tardiness_copy',
                eligible_for_global_accounting=True, overlap_group='another_group'),
    )
    require(any('DUPLICATE_GLOBAL_COMPONENT' in row for row in audit_duplicate_accounting(same_component)),
            'same target component was double billed across groups')


def test_missing_term_and_invalid_hall_promotion_raise() -> None:
    with pytest.raises(ValueError, match='missing required'):
        validate_term_registry(TERM_SPECS[:-1])
    promoted = tuple(
        replace(row, eligible_for_global_accounting=True) if row.term_id == 'hall_opp_cost' else row
        for row in TERM_SPECS
    )
    with pytest.warns(TermRegistryWarning), pytest.raises(ValueError):
        validate_term_registry(promoted)
