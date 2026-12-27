#!/usr/bin/env python3
"""Quick sanity checks for the v1 formula."""

from model import estimate_absence, is_injury_illness_reason, is_out_status


def test_jokic_one_game():
    # +7.1 DPM × 34.1/48 × 2.7/82 ≈ 0.166 wins
    imp = estimate_absence(7.1, 34.1)
    assert abs(imp.wins_lost - (7.1 * (34.1 / 48) * (2.7 / 82))) < 1e-9
    assert imp.minutes_lost == 34.1
    assert imp.dollars_lost == 0.0


def test_negative_dpm():
    imp = estimate_absence(-1.0, 24.0)
    assert imp.wins_lost < 0


def test_salary_prorate():
    # $59M / 82 × 10 games
    imp = estimate_absence(0.0, 30.0, salary=59_000_000, games=10)
    assert abs(imp.dollars_lost - (59_000_000 / 82) * 10) < 1e-6
    assert imp.minutes_lost == 300.0


def test_filters():
    assert is_out_status("Out")
    assert not is_out_status("Questionable")
    assert is_injury_illness_reason("Injury/Illness - Right Knee; Sprain")
    assert is_injury_illness_reason("Arthroscopy")
    assert is_injury_illness_reason("Surgery")
    assert is_injury_illness_reason("Sprain")
    assert not is_injury_illness_reason("Rest - Injury Management")
    assert not is_injury_illness_reason("Management")
    assert not is_injury_illness_reason("GLeague-Two-Way")
    assert not is_injury_illness_reason("NotWithTeam")


def test_schedule_nets_sum_to_zero():
    import pandas as pd

    from standings import schedule_nets_for_mode

    payload = {
        "dates": ["2026-01-01"],
        "teams": [
            {"abbr": "MIN", "series": {"wins": [0.12]}},
            {"abbr": "OKC", "series": {"wins": [0.02]}},
        ],
    }
    games = pd.DataFrame(
        [{"game_date": "2026-01-01", "home_abbr": "MIN", "away_abbr": "OKC"}]
    )
    nets = schedule_nets_for_mode(payload, games)
    assert abs(nets["MIN"] - 0.10) < 1e-9
    assert abs(nets["OKC"] + 0.10) < 1e-9
    assert abs(sum(nets.values())) < 1e-9


if __name__ == "__main__":
    test_jokic_one_game()
    test_negative_dpm()
    test_salary_prorate()
    test_filters()
    test_schedule_nets_sum_to_zero()
    print("ok")
